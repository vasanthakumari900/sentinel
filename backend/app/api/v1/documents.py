import os
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.core.crypto import crypto_service
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User, UserRole
from app.schemas.case import DocumentResponse
from app.services.security.audit_service import audit_service
from app.services.security.file_validator import validate_uploaded_file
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
    "OTHER",
}


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    request: Request,
    case_id: str = Form(...),
    doc_type: str = Form("UNKNOWN"),
    retention_days: Optional[int] = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    if retention_days is not None and (retention_days < 1 or retention_days > 3650):
        raise HTTPException(status_code=422, detail="retention_days must be between 1 and 3650.")

    result = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=True)

    normalized_type = doc_type.strip().upper()
    if normalized_type not in _ALLOWED_DOC_TYPES:
        normalized_type = "OTHER"

    if normalized_type == "LIVE_SELFIE" and not bool(case.biometric_consent_granted):
        await audit_service.log_event(
            db,
            action="BIOMETRIC_UPLOAD_DENIED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Rejected LIVE_SELFIE upload for case {case.case_id}: explicit biometric consent not granted.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Biometric consent has not been granted for this screening case. Grant biometric consent before uploading a live selfie.",
        )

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
    await db.commit()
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Document).where(Document.document_id == document_id))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    case_res = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == doc.case_id))
    case = case_res.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Parent case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    if doc.is_deleted:
        await audit_service.log_event(
            db,
            action="ACCESS_DELETED_EVIDENCE_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=doc.document_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked download attempt on securely deleted document {doc.document_id}",
            commit=True,
        )
        raise HTTPException(status_code=410, detail="Document evidence has been permanently deleted per retention policy.")

    target_path = doc.derived_path if (derived and doc.derived_path) else doc.storage_path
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
        details=f"Viewed {'ELA heatmap' if derived else 'original evidence'} for case {doc.case_id}",
        commit=True,
    )

    media_type = "image/png" if derived else doc.mime_type
    disposition_name = f"heatmap_{doc.document_id}.png" if derived else doc.original_filename
    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{disposition_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
