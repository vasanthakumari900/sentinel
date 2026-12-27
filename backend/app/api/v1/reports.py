import asyncio
import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user, verify_case_access
from app.core.crypto import crypto_service
from app.database.session import get_db
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentEvent
from app.models.report import ReportArtifact
from app.models.user import User
from app.schemas.consent import (
    build_withdrawn_face_tombstone,
    build_withdrawn_synth_tombstone,
    sanitize_risk_breakdown_for_withdrawn_read,
)
from app.services.reports.pdf_generator import pdf_generator
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import consent_service
from app.services.security.decision_service import decision_service, serialize_decision
from app.services.security.retention_service import retention_service
from app.services.security.trust_assessment_service import (
    serialize_trust_assessment,
    trust_assessment_service,
)
from app.services.storage.storage_service import storage_service

router = APIRouter(prefix="/reports", tags=["Report Generation"])


@router.get("/{case_id}/download")
async def download_case_report(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    if not case.analysis:
        raise HTTPException(status_code=400, detail="Cannot generate report for an unprocessed case.")

    consent_withdrawn = (
        consent_service.is_consent_withdrawn(case)
        or consent_service.has_inconsistent_consent_state(case)
    )
    all_active_docs = [d for d in case.documents if not d.is_deleted]
    reportable_docs = [
        d
        for d in all_active_docs
        if not (consent_withdrawn and str(d.doc_type or "").strip().upper() == "LIVE_SELFIE")
    ]
    if case.documents and not all_active_docs:
        await audit_service.log_event(
            db,
            action="ACCESS_DELETED_EVIDENCE_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked report generation for case {case.case_id} whose evidence has expired or been deleted.",
            commit=True,
        )
        raise HTTPException(status_code=410, detail="Case evidence has expired and been permanently deleted.")
    if case.documents and all_active_docs and not reportable_docs and consent_withdrawn:
        await audit_service.log_event(
            db,
            action="ACCESS_WITHDRAWN_BIOMETRIC_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked new report generation for selfie-only withdrawn case {case.case_id}.",
            commit=True,
        )
        raise HTTPException(
            status_code=403,
            detail="Cannot generate biometric dossier after consent withdrawal when no non-biometric evidence remains.",
        )

    b_res = await db.execute(select(BlockchainRecord).where(BlockchainRecord.case_reference == case_id))
    blockchain_records = [
        {
            "tx_hash": r.tx_hash,
            "block_number": r.block_number,
            "network": r.network,
            "document_hash": r.document_hash,
        }
        for r in b_res.scalars().all()
    ]

    docs_data = [
        {
            "original_filename": d.original_filename,
            "doc_type": d.doc_type,
            "file_size": d.file_size,
            "sha256_hash": d.sha256_hash,
        }
        for d in reportable_docs
    ]

    face_payload = case.analysis.face_analysis or {}
    synth_payload = case.analysis.synthetic_media_analysis or {}
    risk_breakdown_payload = case.analysis.risk_breakdown or {}
    report_trust_score = case.trust_score
    report_risk_level = case.final_risk_level
    if consent_withdrawn:
        # Defense-in-depth: never render residual biometric values when consent is WITHDRAWN or inconsistent
        selfie_req = bool(
            (face_payload if isinstance(face_payload, dict) else {}).get("selfie_required")
            or (synth_payload if isinstance(synth_payload, dict) else {}).get("selfie_required")
        )
        face_payload = build_withdrawn_face_tombstone(selfie_required=selfie_req)
        synth_payload = build_withdrawn_synth_tombstone(selfie_required=selfie_req)
        risk_breakdown_payload = sanitize_risk_breakdown_for_withdrawn_read(risk_breakdown_payload)
        if "final_trust_score" in risk_breakdown_payload and risk_breakdown_payload.get("final_trust_score") is None:
            report_trust_score = None
        if risk_breakdown_payload.get("risk_level"):
            report_risk_level = risk_breakdown_payload["risk_level"]

    analysis_dict = {
        "trust_score": report_trust_score,
        "final_risk_level": report_risk_level,
        "face_analysis": face_payload,
        "qr_mrz_analysis": case.analysis.qr_mrz_analysis or {},
        "cross_document_analysis": case.analysis.cross_document_analysis or {},
        "synthetic_media_analysis": synth_payload,
        "risk_breakdown": risk_breakdown_payload,
    }

    consent_status_str = str(
        case.biometric_consent_status.value
        if hasattr(case.biometric_consent_status, "value")
        else (case.biometric_consent_status or "NOT_REQUESTED")
    )
    effective_consent_for_read = "WITHDRAWN" if consent_withdrawn else consent_status_str
    latest_decision_row = await decision_service.get_latest_decision(db, case.case_id)
    pending_adj_row = await decision_service.get_pending_adjudication(db, case.case_id)
    decision_hist_rows = await decision_service.get_decision_history(db, case.case_id)
    latest_trust_row = await trust_assessment_service.get_latest_assessment(db, case.case_id)

    phase_b_payload = (
        serialize_decision(
            latest_decision_row,
            consent_status=effective_consent_for_read,
            pending_adjudication=(
                serialize_decision(pending_adj_row, consent_status=effective_consent_for_read)
                if pending_adj_row is not None
                else None
            ),
        )
        if latest_decision_row is not None
        else None
    )
    phase_b_history = [
        serialize_decision(r, consent_status=effective_consent_for_read)
        for r in decision_hist_rows[:12]
    ]
    phase_c_payload = (
        serialize_trust_assessment(latest_trust_row, consent_status=effective_consent_for_read)
        if latest_trust_row is not None
        else None
    )

    report_id = str(uuid.uuid4())
    artifact_filename = f"SENTINEL_DOSSIER_{case.case_id}_{report_id[:8]}.pdf"
    pdf_path = await asyncio.to_thread(
        pdf_generator.generate_screening_report,
        case.case_id,
        {
            "status": case.status,
            "title": case.title,
            "created_at": case.created_at.isoformat() if case.created_at else None,
            "consent_status": effective_consent_for_read,
        },
        docs_data,
        analysis_dict,
        blockchain_records,
        artifact_filename,
        phase_b_payload,
        phase_b_history,
        phase_c_payload,
    )
    pdf_bytes = storage_service.read_decrypted_bytes(pdf_path)

    expires_at = await retention_service.compute_report_expiry(db)
    created_at_ts = datetime.now(timezone.utc)
    if case.biometric_consent_withdrawn_at is not None:
        w_ts = (
            case.biometric_consent_withdrawn_at
            if case.biometric_consent_withdrawn_at.tzinfo
            else case.biometric_consent_withdrawn_at.replace(tzinfo=timezone.utc)
        )
        created_at_ts = max(created_at_ts, w_ts + timedelta(microseconds=1000))

    artifact = ReportArtifact(
        id=report_id,
        case_id=case.case_id,
        filename=artifact_filename,
        file_path=pdf_path,
        sha256_hash=hashlib.sha256(pdf_bytes).hexdigest(),
        file_size=len(pdf_bytes),
        encryption_key_id=crypto_service.active_key_id(),
        created_by=current_user.id,
        created_at=created_at_ts,
        expires_at=expires_at,
    )
    db.add(artifact)
    await db.commit()

    await audit_service.log_event(
        db,
        action="EXPORT_REPORT",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Generated and downloaded encrypted PDF forensic dossier {report_id} for case {case.case_id}",
        commit=True,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="SENTINEL_DOSSIER_{case.case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Report-Artifact-Id": report_id,
        },
    )


@router.get("/{case_id}/artifacts")
async def list_case_report_artifacts(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)

    rows = (
        await db.execute(
            select(ReportArtifact)
            .where(ReportArtifact.case_id == case_id)
            .order_by(desc(ReportArtifact.created_at))
        )
    ).scalars().all()
    consent_events = (
        await db.execute(select(BiometricConsentEvent).where(BiometricConsentEvent.case_id == case_id))
    ).scalars().all()
    case_docs = list(case.documents or [])
    return [
        {
            "id": r.id,
            "case_id": r.case_id,
            "filename": r.filename,
            "file_size": r.file_size,
            "sha256_hash": r.sha256_hash,
            "encryption_key_id": r.encryption_key_id,
            "created_at": r.created_at,
            "expires_at": r.expires_at,
            "is_deleted": r.is_deleted,
            "deleted_at": r.deleted_at,
            "deletion_reason": r.deletion_reason,
            "biometric_restricted": consent_service.is_report_biometric_restricted(
                case, r, case_docs, list(consent_events)
            ),
        }
        for r in rows
    ]


@router.get("/artifacts/{report_id}/download")
async def download_report_artifact(
    report_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    artifact = (await db.execute(select(ReportArtifact).where(ReportArtifact.id == report_id))).scalars().first()
    if not artifact:
        raise HTTPException(status_code=404, detail="Report artifact not found.")

    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == artifact.case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Parent case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    consent_events = (
        await db.execute(select(BiometricConsentEvent).where(BiometricConsentEvent.case_id == case.case_id))
    ).scalars().all()
    await consent_service.assert_report_download_allowed(
        db,
        case,
        artifact,
        list(case.documents or []),
        list(consent_events),
        current_user,
        ip_address=get_client_ip(request),
    )

    if not artifact.file_path or not os.path.exists(artifact.file_path):
        raise HTTPException(status_code=404, detail="Report file not found on disk.")

    pdf_bytes = storage_service.read_decrypted_bytes(artifact.file_path)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="SENTINEL_DOSSIER_{artifact.case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
