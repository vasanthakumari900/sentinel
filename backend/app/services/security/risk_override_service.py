from datetime import datetime, timezone
from typing import Optional, Tuple
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.report import ReportArtifact


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def case_override_block(
    db: AsyncSession,
    case: ScreeningCase,
) -> Optional[Tuple[int, str]]:
    if case.is_deleted:
        return 410, "Deleted cases cannot receive manual risk overrides."

    documents = (
        await db.execute(
            select(Document.legal_hold, Document.expires_at, Document.is_deleted)
            .where(Document.case_id == case.case_id)
        )
    ).all()
    if case.legal_hold or any(held for held, _, _ in documents):
        return 423, "Manual risk overrides are blocked while a case or its evidence is under legal hold."

    reports = (
        await db.execute(
            select(ReportArtifact.expires_at, ReportArtifact.is_deleted)
            .where(ReportArtifact.case_id == case.case_id)
        )
    ).all()
    expiry_values = [
        _as_utc(expiry)
        for expiry in (
            case.retention_expires_at,
            *(expires_at for _, expires_at, is_deleted in documents if not is_deleted),
            *(expires_at for expires_at, is_deleted in reports if not is_deleted),
        )
        if expiry is not None
    ]
    latest_expiry = max(expiry_values) if expiry_values else None
    if latest_expiry is not None and latest_expiry > datetime.now(timezone.utc):
        return 409, f"Manual risk overrides are blocked until configured retention expires at {latest_expiry.isoformat()}."
    return None
