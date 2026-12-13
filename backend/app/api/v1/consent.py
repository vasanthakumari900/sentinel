from typing import List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user, verify_case_access
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentEvent
from app.models.user import User
from app.schemas.consent import (
    BiometricConsentEventResponse,
    BiometricConsentStatusResponse,
    BiometricConsentWithdrawRequest,
    BiometricConsentWithdrawResponse,
    LegalHoldBiometricAccessRequest,
)
from app.services.security.consent_service import consent_service

router = APIRouter(prefix="/cases", tags=["Biometric Consent Lifecycle"])


@router.get("/{case_id}/biometric-consent", response_model=BiometricConsentStatusResponse)
async def get_case_biometric_consent_status(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)
    return await consent_service.get_status_overview(db, case)


@router.get("/{case_id}/biometric-consent/events", response_model=List[BiometricConsentEventResponse])
async def list_case_biometric_consent_events(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)

    events = (
        await db.execute(
            select(BiometricConsentEvent)
            .where(BiometricConsentEvent.case_id == case_id)
            .order_by(BiometricConsentEvent.consent_version.asc(), BiometricConsentEvent.created_at.asc())
        )
    ).scalars().all()
    return events


@router.post("/{case_id}/biometric-consent/withdraw", response_model=BiometricConsentWithdrawResponse)
async def withdraw_case_biometric_consent(
    case_id: str,
    request: Request,
    payload: Optional[BiometricConsentWithdrawRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reason = payload.reason if payload is not None else None
    result_model, http_status = await consent_service.withdraw_biometric_consent(
        db,
        case_id=case_id,
        actor_user=current_user,
        reason=reason,
        request=request,
    )
    if http_status != status.HTTP_200_OK:
        return JSONResponse(status_code=http_status, content=jsonable_encoder(result_model))
    return result_model


@router.post("/{case_id}/legal-hold/biometrics/documents/{document_id}/access")
async def access_legally_held_biometric_document(
    case_id: str,
    document_id: str,
    payload: LegalHoldBiometricAccessRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Separate administrator-only, explicitly justified, and audited access endpoint for
    withdrawn biometric documents preserved under an active legal hold.
    """
    doc, content = await consent_service.fetch_legal_hold_document_bytes(
        db,
        case_id=case_id,
        document_id=document_id,
        justification=payload.justification,
        derived=payload.derived,
        current_user=current_user,
        request=request,
    )
    media_type = "image/png" if payload.derived else doc.mime_type
    disp_name = f"legal_hold_heatmap_{doc.document_id}.png" if payload.derived else doc.original_filename
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{disp_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Legal-Hold-Disclosure": "AUDITED",
        },
    )


@router.post("/{case_id}/legal-hold/biometrics/reports/{report_id}/access")
async def access_legally_held_biometric_report(
    case_id: str,
    report_id: str,
    payload: LegalHoldBiometricAccessRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Separate administrator-only, explicitly justified, and audited access endpoint for
    pre-withdrawal historical PDF reports preserved under an active legal hold.
    """
    artifact, pdf_bytes = await consent_service.fetch_legal_hold_report_bytes(
        db,
        case_id=case_id,
        report_id=report_id,
        justification=payload.justification,
        current_user=current_user,
        request=request,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="LEGAL_HOLD_{artifact.case_id}_{artifact.id[:8]}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Legal-Hold-Disclosure": "AUDITED",
        },
    )
