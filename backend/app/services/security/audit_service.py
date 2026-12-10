import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.crypto import crypto_service
from app.core.logging_utils import PIIRedactionFilter
from app.models.audit import AuditLog
from app.services.security.pii_redactor import sanitize_audit_text

logger = logging.getLogger("sentinel.audit")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

_GENESIS_HASH = "0" * 64


def _sanitize_log_field(value: Optional[str], max_len: int = 1000) -> Optional[str]:
    return sanitize_audit_text(value, max_len=max_len)


def _canonical_audit_payload(
    sequence_num: int,
    prev_hash: str,
    timestamp_iso: str,
    action: str,
    user_id: Optional[str],
    resource: Optional[str],
    status: str,
    details: Optional[str],
) -> str:
    return (
        f"{sequence_num}|{prev_hash}|{timestamp_iso}|{action}|"
        f"{user_id or ''}|{resource or ''}|{status}|{details or ''}"
    )


class AuditService:
    @staticmethod
    async def log_event(
        db: AsyncSession,
        action: str,
        user_id: Optional[str] = None,
        user_name: Optional[str] = None,
        user_role: Optional[str] = None,
        resource: Optional[str] = None,
        status: str = "SUCCESS",
        ip_address: Optional[str] = None,
        details: Optional[str] = None,
        commit: bool = True,
    ) -> AuditLog:
        clean_action = _sanitize_log_field(action, 100) or "UNKNOWN"
        clean_name = _sanitize_log_field(user_name, 100)
        clean_role = _sanitize_log_field(user_role, 50)
        clean_resource = _sanitize_log_field(resource, 100)
        clean_status = _sanitize_log_field(status, 30) or "SUCCESS"
        clean_ip = _sanitize_log_field(ip_address, 50)
        clean_details = _sanitize_log_field(details, 1000)

        latest_stmt = select(AuditLog).order_by(
            desc(AuditLog.sequence_num), desc(AuditLog.timestamp)
        ).limit(1)
        latest_res = await db.execute(latest_stmt)
        latest = latest_res.scalars().first()

        seq_num = (latest.sequence_num + 1) if (latest and latest.sequence_num is not None) else 1
        prev_hash = (latest.entry_hash if (latest and latest.entry_hash) else _GENESIS_HASH)

        now = datetime.now(timezone.utc)
        ts_iso = now.replace(microsecond=0).isoformat()
        payload = _canonical_audit_payload(
            seq_num, prev_hash, ts_iso, clean_action, user_id, clean_resource, clean_status, clean_details
        )
        entry_hash = crypto_service.compute_chain_hmac(payload)

        audit_entry = AuditLog(
            sequence_num=seq_num,
            user_id=user_id,
            user_name=clean_name,
            user_role=clean_role,
            action=clean_action,
            resource=clean_resource,
            status=clean_status,
            ip_address=clean_ip,
            details=clean_details,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            timestamp=now,
        )
        db.add(audit_entry)
        if commit:
            await db.commit()
            await db.refresh(audit_entry)
        else:
            await db.flush()

        logger.info(
            json.dumps(
                {
                    "event": "audit",
                    "seq": seq_num,
                    "action": clean_action,
                    "status": clean_status,
                    "user_id": user_id,
                    "role": clean_role,
                    "resource": clean_resource,
                    "ip": clean_ip,
                }
            )
        )
        return audit_entry

    @staticmethod
    async def verify_audit_chain(db: AsyncSession) -> Dict[str, Any]:
        stmt = select(AuditLog).order_by(AuditLog.sequence_num.asc(), AuditLog.timestamp.asc())
        res = await db.execute(stmt)
        rows = res.scalars().all()

        if not rows:
            return {"valid": True, "checked_entries": 0, "message": "Audit log is empty."}

        expected_prev = _GENESIS_HASH
        for idx, row in enumerate(rows, start=1):
            if row.entry_hash is None or row.prev_hash is None or row.sequence_num is None:
                return {
                    "valid": False,
                    "checked_entries": idx,
                    "broken_sequence": row.sequence_num or idx,
                    "message": "Legacy unchained audit record detected.",
                }
            if row.prev_hash != expected_prev:
                return {
                    "valid": False,
                    "checked_entries": idx,
                    "broken_sequence": row.sequence_num,
                    "message": f"Previous hash mismatch at sequence #{row.sequence_num}.",
                }
            ts = row.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            ts_iso = ts.replace(microsecond=0).isoformat()
            payload = _canonical_audit_payload(
                row.sequence_num,
                row.prev_hash,
                ts_iso,
                row.action,
                row.user_id,
                row.resource,
                row.status,
                row.details,
            )
            if not crypto_service.verify_chain_hmac(payload, row.entry_hash):
                return {
                    "valid": False,
                    "checked_entries": idx,
                    "broken_sequence": row.sequence_num,
                    "message": f"HMAC integrity mismatch at sequence #{row.sequence_num}.",
                }
            expected_prev = row.entry_hash

        return {
            "valid": True,
            "checked_entries": len(rows),
            "message": f"All {len(rows)} audit log entries passed HMAC chain verification.",
        }


audit_service = AuditService()
