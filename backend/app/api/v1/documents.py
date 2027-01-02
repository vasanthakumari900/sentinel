import os
from datetime import datetime, timezone
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.core.crypto import crypto_service
from app.database.session import get_db
from app.models.analysis import DocumentForensic
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User, UserRole
from app.schemas.case import DocumentResponse
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import consent_service
from app.services.security.file_validator import validate_ef_sod_upload, validate_uploaded_file
from app.services.security.retention_service import retention_service
from app.services.storage.storage_service import storage_service

router = APIRouter(prefix="/documents", tags=["Document Management"])

_ALLOWED_DOC_TYPES = {
    "UNKNOWN",
    "PRIMARY_IDENTITY",
    "SUPPORTING_DOCUMENT",
    "LIVE_SELFIE",
    "AADHAAR",
    "PAN",
    "PASSPORT",
    "DRIVING_LICENCE",
    "ICAO_EF_SOD",
    "OTHER",
}


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    request: Request,
    case_id: str = Form(...),
    doc_type: str = Form("UNKNOWN"),
    retention_days: Optional[int] = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    if retention_days is not None and (retention_days < 1 or retention_days > 3650):
        raise HTTPException(status_code=422, detail="retention_days must be between 1 and 3650.")

    result = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=True)
    if case.status == "CLOSED":
        raise HTTPException(
            status_code=409,
            detail="Cannot upload new documents to a closed case. Reopen the case first.",
        )

    normalized_type = doc_type.strip().upper()
    if normalized_type not in _ALLOWED_DOC_TYPES:
        normalized_type = "OTHER"

    if normalized_type == "LIVE_SELFIE":
        await consent_service.assert_biometric_upload_allowed(
            db, case, current_user, ip_address=get_client_ip(request)
        )

    if normalized_type == "ICAO_EF_SOD":
        content, mime_type, sha256_hash, file_size, safe_filename = await validate_ef_sod_upload(file)
    else:
        content, mime_type, sha256_hash, file_size, safe_filename = await validate_uploaded_file(file)
    active_key_id = crypto_service.active_key_id()
    expires_at = await retention_service.compute_document_expiry(db, retention_days=retention_days)
    storage_path, _ = storage_service.save_evidence(case_id, safe_filename, content)

    doc = Document(
        case_id=case_id,
        original_filename=safe_filename,
        storage_path=storage_path,
        mime_type=mime_type,
        file_size=file_size,
        sha256_hash=sha256_hash,
        encryption_key_id=active_key_id,
        doc_type=normalized_type,
        processing_status="UPLOADED",
        expires_at=expires_at,
    )
    if case.retention_expires_at is None:
        case.retention_expires_at = expires_at
    else:
        existing_exp = (
            case.retention_expires_at
            if case.retention_expires_at.tzinfo
            else case.retention_expires_at.replace(tzinfo=timezone.utc)
        )
        if expires_at > existing_exp:
            case.retention_expires_at = expires_at
    db.add(doc)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        try:
            storage_service.secure_delete_file(storage_path)
        except Exception:
            pass
        raise
    await db.refresh(doc)

    await audit_service.log_event(
        db,
        action="UPLOAD_DOCUMENT",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=doc.document_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Uploaded {safe_filename} ({round(file_size / 1024, 1)} KB, SHA-256: {sha256_hash[:12]}...)",
        commit=True,
    )
    return doc


@router.get("/{document_id}/file")
async def get_document_file(
    document_id: str,
    request: Request,
    derived: bool = False,
    artifact: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if artifact is not None and artifact not in ("heatmap", "preprocessed"):
        raise HTTPException(status_code=400, detail="Unsupported artifact type. Expected 'heatmap' or 'preprocessed'.")

    result = await db.execute(select(Document).where(Document.document_id == document_id))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    case_res = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == doc.case_id))
    case = case_res.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Parent case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    await consent_service.assert_document_download_allowed(
        db, case, doc, current_user, ip_address=get_client_ip(request)
    )

    is_preprocessed = artifact == "preprocessed"
    if is_preprocessed:
        forensic_res = await db.execute(
            select(DocumentForensic).where(DocumentForensic.document_id == doc.document_id)
        )
        forensic_row = forensic_res.scalars().first()
        preproc_info = (
            (forensic_row.compression_artifacts or {}).get("preprocessing")
            if forensic_row and isinstance(forensic_row.compression_artifacts, dict)
            else None
        )
        target_path = preproc_info.get("preprocessed_image_path") if isinstance(preproc_info, dict) else None
        if not target_path or not os.path.exists(str(target_path)):
            raise HTTPException(status_code=404, detail="Preprocessed document preview not found on disk.")
        target_path = str(target_path)
    else:
        if derived:
            if not doc.derived_path or not os.path.exists(doc.derived_path):
                raise HTTPException(status_code=404, detail="Derived forensic heatmap not available for this document.")
            target_path = doc.derived_path
        else:
            target_path = doc.storage_path
            if not target_path or not os.path.exists(target_path):
                raise HTTPException(status_code=404, detail="Physical evidence file not found on disk.")

    try:
        file_bytes = storage_service.read_decrypted_bytes(target_path)
    except Exception:
        raise HTTPException(status_code=500, detail="Unable to decrypt or read evidence artifact.")

    await audit_service.log_event(
        db,
        action="ACCESS_EVIDENCE_FILE",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=doc.document_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=(
            f"Viewed preprocessed document preview for case {doc.case_id}"
            if is_preprocessed
            else f"Viewed {'ELA heatmap' if derived else 'original evidence'} for case {doc.case_id}"
        ),
        commit=True,
    )

    media_type = "image/png" if (derived or is_preprocessed) else doc.mime_type
    disposition_name = (
        f"preprocessed_{doc.document_id}.png"
        if is_preprocessed
        else (f"heatmap_{doc.document_id}.png" if derived else doc.original_filename)
    )
    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{disposition_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/{document_id}/duplicates")
async def check_cross_case_duplicates(
    document_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Detect exact SHA-256 duplicate documents across cases without leaking unauthorized metadata."""
    result = await db.execute(select(Document).where(Document.document_id == document_id))
    doc = result.scalars().first()
    if not doc or doc.is_deleted:
        raise HTTPException(status_code=404, detail="Document not found.")

    parent_case = (
        await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == doc.case_id))
    ).scalars().first()
    if not parent_case:
        raise HTTPException(status_code=404, detail="Parent case not found.")

    await verify_case_access(parent_case, current_user, db, request=request, require_write=False)

    if not doc.sha256_hash:
        return {
            "document_id": doc.document_id,
            "case_id": doc.case_id,
            "sha256_hash": None,
            "duplicate_detected_other_cases": False,
            "authorized_match_count": 0,
            "restricted_match_count": 0,
            "authorized_matches": [],
            "note": "No SHA-256 fingerprint recorded for this document.",
        }

    is_admin = current_user.role == UserRole.ADMINISTRATOR.value
    is_customer = current_user.role == UserRole.CUSTOMER.value
    matches_rows = (
        await db.execute(
            select(
                Document.document_id,
                Document.case_id,
                Document.doc_type,
                Document.upload_timestamp,
                ScreeningCase.created_by,
                ScreeningCase.assigned_to,
            )
            .join(ScreeningCase, ScreeningCase.case_id == Document.case_id)
            .where(
                Document.sha256_hash == doc.sha256_hash,
                Document.document_id != doc.document_id,
                Document.case_id != doc.case_id,
                Document.is_deleted.is_(False),
                ScreeningCase.is_deleted.is_(False),
            )
        )
    ).all()

    authorized_matches: List[Dict[str, Optional[str]]] = []
    restricted_match_count = 0
    for m_doc_id, m_case_id, m_doc_type, m_ts, m_owner, m_assignee in matches_rows:
        if is_admin or m_owner == current_user.id or (not is_customer and m_assignee == current_user.id):
            authorized_matches.append(
                {
                    "document_id": m_doc_id,
                    "case_id": m_case_id,
                    "doc_type": m_doc_type,
                    "upload_timestamp": m_ts.isoformat() if m_ts else None,
                }
            )
        else:
            restricted_match_count += 1

    await audit_service.log_event(
        db,
        action="CHECK_DOCUMENT_DUPLICATES",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=doc.document_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=(
            f"Cross-case SHA-256 duplicate check for {doc.document_id}: "
            f"authorized={len(authorized_matches)}, restricted={restricted_match_count}"
        ),
        commit=True,
    )

    return {
        "document_id": doc.document_id,
        "case_id": doc.case_id,
        "sha256_hash": doc.sha256_hash,
        "duplicate_detected_other_cases": bool(authorized_matches or restricted_match_count),
        "authorized_match_count": len(authorized_matches),
        "restricted_match_count": restricted_match_count,
        "authorized_matches": authorized_matches,
        "note": (
            "Exact file-byte SHA-256 match only; does not establish document authenticity or "
            "detect re-scanned/re-compressed visual duplicates. Unauthorized cross-case details are redacted."
        ),
    }
