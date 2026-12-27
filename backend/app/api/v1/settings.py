from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, require_role
from app.core.config import settings
from app.core.rate_limiter import distributed_rate_limiter
from app.database.session import get_db
from app.models.system_setting import SystemSetting
from app.models.user import User, UserRole
from app.schemas.settings import SystemSettingsResponse, SystemSettingsUpdate
from app.services.ai.integration_interfaces import get_postponed_capabilities_report
from app.services.security.icao_trust_loader import get_capability_readiness_report
from app.services.ai.ocr_service import ocr_service
from app.services.security.audit_service import audit_service
from app.services.security.email_service import email_service

router = APIRouter(prefix="/settings", tags=["System Settings"])


async def _get_or_create_settings(db: AsyncSession) -> SystemSetting:
    res = await db.execute(select(SystemSetting).where(SystemSetting.key == "default"))
    cfg = res.scalars().first()
    if not cfg:
        cfg = SystemSetting(
            key="default",
            face_similarity_threshold=settings.FACE_SIMILARITY_THRESHOLD,
            ela_anomaly_threshold=settings.ELA_ANOMALY_THRESHOLD,
            noise_anomaly_threshold=settings.NOISE_ANOMALY_THRESHOLD,
            preferred_ocr_engine="AUTO_SELECT",
            blockchain_rpc_url=settings.BLOCKCHAIN_RPC_URL or "",
            evidence_retention_days=settings.EVIDENCE_RETENTION_DAYS,
            report_retention_days=settings.REPORT_RETENTION_DAYS,
            auto_purge_enabled=settings.RETENTION_JOB_ENABLED,
        )
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
    return cfg


@router.get("/runtime-health")
async def get_runtime_health(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
):
    """Administrator-only runtime readiness snapshot for OCR engines, rate limiter, and database dialect."""
    dialect = "postgresql" if "postgresql" in settings.DATABASE_URL.lower() else "sqlite"
    return {
        "database_dialect": dialect,
        "environment": settings.ENVIRONMENT,
        "rate_limiter": await distributed_rate_limiter.get_health(),
        "ocr_runtime": ocr_service.get_runtime_status(),
        "email_otp_smtp": email_service.get_smtp_config_status(),
        "advanced_verification": {
            "onnx_synthetic_media_inference": "NOT_IMPLEMENTED",
            "calibrated_biometric_verification": "NOT_IMPLEMENTED",
            "issuer_pki_passive_auth": "NOT_IMPLEMENTED",
            "external_blockchain_anchoring": "NOT_IMPLEMENTED",
        },
        "integration_prerequisites": get_postponed_capabilities_report(),
    }


@router.get("/smtp-readiness")
async def get_smtp_readiness(
    probe: bool = False,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
):
    """Administrator-only SMTP readiness check (never sends a test email or exposes credentials)."""
    return await email_service.check_smtp_readiness(verify_connection=probe)


@router.get("/capabilities")
async def get_capability_readiness(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.VERIFICATION_OFFICER.value])),
):
    """Read-only capability readiness statuses (never exposes filesystem paths, certs, or secrets)."""
    return get_capability_readiness_report()


@router.get("", response_model=SystemSettingsResponse)
async def get_system_settings(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    return await _get_or_create_settings(db)


@router.put("", response_model=SystemSettingsResponse)
async def update_system_settings(
    payload: SystemSettingsUpdate,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    cfg = await _get_or_create_settings(db)
    cfg.face_similarity_threshold = payload.face_similarity_threshold
    cfg.ela_anomaly_threshold = payload.ela_anomaly_threshold
    cfg.noise_anomaly_threshold = payload.noise_anomaly_threshold
    cfg.preferred_ocr_engine = payload.preferred_ocr_engine
    cfg.blockchain_rpc_url = (payload.blockchain_rpc_url or "").strip()
    if payload.evidence_retention_days is not None:
        cfg.evidence_retention_days = payload.evidence_retention_days
    if payload.report_retention_days is not None:
        cfg.report_retention_days = payload.report_retention_days
    if payload.auto_purge_enabled is not None:
        cfg.auto_purge_enabled = payload.auto_purge_enabled
    cfg.updated_by = current_user.id
    cfg.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(cfg)

    await audit_service.log_event(
        db,
        action="UPDATE_SETTINGS",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource="system_settings",
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=(
            f"Updated settings: face={cfg.face_similarity_threshold}, "
            f"ela={cfg.ela_anomaly_threshold}, noise={cfg.noise_anomaly_threshold}, "
            f"ocr={cfg.preferred_ocr_engine}, evidence_days={cfg.evidence_retention_days}, "
            f"report_days={cfg.report_retention_days}, auto_purge={cfg.auto_purge_enabled}"
        ),
        commit=True,
    )
    return cfg
