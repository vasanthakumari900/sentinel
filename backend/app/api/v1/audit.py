import csv
import io
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, require_role
from app.database.session import get_db
from app.models.audit import AuditLog
from app.models.user import User, UserRole
from app.schemas.audit import AuditChainVerificationResponse, AuditLogResponse
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/audit", tags=["Audit & Governance"])


def _csv_safe(value: object) -> str:
    """Neutralize spreadsheet formula injection while preserving plain text readability."""
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text_val
    return text_val


@router.get("", response_model=List[AuditLogResponse])
async def list_audit_logs(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    action: Optional[str] = Query(None, max_length=100),
    status_filter: Optional[str] = Query(None, alias="status", max_length=32),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog)
    if action and action.strip():
        stmt = stmt.where(AuditLog.action == action.strip().upper())
    if status_filter and status_filter.strip():
        stmt = stmt.where(AuditLog.status == status_filter.strip().upper())
    stmt = stmt.order_by(desc(AuditLog.sequence_num), desc(AuditLog.timestamp)).offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/export")
async def export_audit_logs(
    request: Request,
    export_format: str = Query("csv", alias="format", max_length=10),
    limit: int = Query(500, ge=1, le=5000),
    action: Optional[str] = Query(None, max_length=100),
    status_filter: Optional[str] = Query(None, alias="status", max_length=32),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    fmt = export_format.strip().lower()
    if fmt not in {"csv", "json"}:
        raise HTTPException(status_code=422, detail="format must be 'csv' or 'json'.")

    stmt = select(AuditLog)
    if action and action.strip():
        stmt = stmt.where(AuditLog.action == action.strip().upper())
    if status_filter and status_filter.strip():
        stmt = stmt.where(AuditLog.status == status_filter.strip().upper())
    stmt = stmt.order_by(desc(AuditLog.sequence_num), desc(AuditLog.timestamp)).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()

    await audit_service.log_event(
        db,
        action="AUDIT_EXPORTED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource="audit_logs",
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Exported {len(rows)} audit record(s) in {fmt.upper()} format.",
        commit=True,
    )

    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="sentinel_audit_export.{fmt}"',
    }
    if fmt == "json":
        payload = [
            {
                "id": r.id,
                "sequence_num": r.sequence_num,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "action": r.action,
                "user_id": r.user_id,
                "user_name": r.user_name,
                "user_role": r.user_role,
                "resource": r.resource,
                "status": r.status,
                "ip_address": r.ip_address,
                "details": r.details,
                "prev_hash": r.prev_hash,
                "entry_hash": r.entry_hash,
                "canonical_version": r.canonical_version,
            }
            for r in rows
        ]
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers=headers,
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "sequence_num",
            "timestamp",
            "action",
            "user_name",
            "user_role",
            "resource",
            "status",
            "ip_address",
            "details",
            "prev_hash",
            "entry_hash",
            "canonical_version",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                _csv_safe(r.sequence_num),
                _csv_safe(r.timestamp.isoformat() if r.timestamp else ""),
                _csv_safe(r.action),
                _csv_safe(r.user_name),
                _csv_safe(r.user_role),
                _csv_safe(r.resource),
                _csv_safe(r.status),
                _csv_safe(r.ip_address),
                _csv_safe(r.details),
                _csv_safe(r.prev_hash),
                _csv_safe(r.entry_hash),
                _csv_safe(r.canonical_version),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers=headers,
    )


@router.get("/verify-chain", response_model=AuditChainVerificationResponse)
async def verify_audit_log_chain(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.verify_audit_chain(db)
