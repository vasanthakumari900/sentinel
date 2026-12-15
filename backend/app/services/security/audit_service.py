import asyncio
import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy import desc, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.crypto import crypto_service
from app.core.logging_utils import PIIRedactionFilter
from app.models.audit import AuditLog
from app.models.audit_chain_head import AuditChainHead
from app.services.security.pii_redactor import sanitize_audit_text

logger = logging.getLogger("sentinel.audit")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

_GENESIS_HASH = "0" * 64
_CHAIN_NAME = "audit"
_SQLITE_RETRY_ATTEMPTS = 5
_AUDIT_CHAIN_STATE_KEY = "sentinel_audit_chain_state"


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
    async def ensure_chain_head(db: AsyncSession) -> AuditChainHead:
        """Verify existing history and seed or validate its singleton chain head."""
        verification = await AuditService.verify_audit_chain(db)
        if not verification["valid"]:
            raise RuntimeError(
                f"Cannot initialize audit chain head: {verification['message']}"
            )

        latest_res = await db.execute(
            select(AuditLog.sequence_num, AuditLog.entry_hash)
            .order_by(desc(AuditLog.sequence_num), desc(AuditLog.timestamp))
            .limit(1)
        )
        latest = latest_res.first()
        expected_sequence = int(latest[0]) if latest and latest[0] is not None else 0
        expected_hash = str(latest[1]) if latest and latest[1] else _GENESIS_HASH

        head_res = await db.execute(
            select(AuditChainHead).where(AuditChainHead.chain_name == _CHAIN_NAME)
        )
        head = head_res.scalars().first()
        if head is not None:
            if head.last_sequence != expected_sequence or head.last_hash != expected_hash:
                raise RuntimeError(
                    "Audit chain head does not match the verified audit history."
                )
            return head

        head = AuditChainHead(
            chain_name=_CHAIN_NAME,
            last_sequence=expected_sequence,
            last_hash=expected_hash,
        )
        db.add(head)
        await db.flush()
        return head

    @staticmethod
    def _transaction_state(db: AsyncSession) -> Optional[Dict[str, Any]]:
        transaction = db.sync_session.get_transaction()
        state = db.info.get(_AUDIT_CHAIN_STATE_KEY)
        if transaction is None or state is None or state.get("transaction") is not transaction:
            return None
        return state

    @staticmethod
    async def _get_or_seed_chain_head(db: AsyncSession) -> AuditChainHead:
        head_res = await db.execute(
            select(AuditChainHead).where(AuditChainHead.chain_name == _CHAIN_NAME)
        )
        head = head_res.scalars().first()
        if head is not None:
            return head
        return await AuditService.ensure_chain_head(db)

    @staticmethod
    def _is_sqlite_busy(exc: OperationalError) -> bool:
        original = exc.orig
        error_code = getattr(original, "sqlite_errorcode", None)
        if isinstance(error_code, int):
            primary_code = error_code & 0xFF
            if primary_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                return True
        message = str(original).lower()
        return "database is locked" in message or "database is busy" in message

    @staticmethod
    async def reserve_chain_head(
        db: AsyncSession,
        *,
        retry_busy: bool = False,
    ) -> None:
        """Acquire the transaction's serialized append position before business writes."""
        if AuditService._transaction_state(db) is not None:
            return

        dialect_name = db.get_bind().dialect.name
        attempts = _SQLITE_RETRY_ATTEMPTS if retry_busy and dialect_name == "sqlite" else 1
        for attempt in range(attempts):
            try:
                head = await AuditService._get_or_seed_chain_head(db)
                if dialect_name == "sqlite":
                    await db.execute(
                        update(AuditChainHead)
                        .where(AuditChainHead.chain_name == _CHAIN_NAME)
                        .values(last_sequence=AuditChainHead.last_sequence + 1)
                    )
                    head = (
                        await db.execute(
                            select(AuditChainHead)
                            .where(AuditChainHead.chain_name == _CHAIN_NAME)
                            .execution_options(populate_existing=True)
                        )
                    ).scalars().one()
                    reserved_sequence = True
                elif dialect_name == "postgresql":
                    head = (
                        await db.execute(
                            select(AuditChainHead)
                            .where(AuditChainHead.chain_name == _CHAIN_NAME)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    ).scalars().one()
                    reserved_sequence = False
                else:
                    raise RuntimeError(
                        f"Audit chain serialization is unsupported for database dialect {dialect_name!r}."
                    )

                transaction = db.sync_session.get_transaction()
                db.info[_AUDIT_CHAIN_STATE_KEY] = {
                    "transaction": transaction,
                    "head": head,
                    "sqlite_sequence_reserved": reserved_sequence,
                }
                return
            except OperationalError as exc:
                if (
                    dialect_name != "sqlite"
                    or not retry_busy
                    or not AuditService._is_sqlite_busy(exc)
                    or attempt + 1 >= attempts
                ):
                    raise
                await db.rollback()
                db.info.pop(_AUDIT_CHAIN_STATE_KEY, None)
                await asyncio.sleep(min(0.01 * (2**attempt), 0.1))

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
        retry_busy: bool = False,
    ) -> AuditLog:
        clean_action = _sanitize_log_field(action, 100) or "UNKNOWN"
        clean_name = _sanitize_log_field(user_name, 100)
        clean_role = _sanitize_log_field(user_role, 50)
        clean_resource = _sanitize_log_field(resource, 100)
        clean_status = _sanitize_log_field(status, 30) or "SUCCESS"
        clean_ip = _sanitize_log_field(ip_address, 50)
        clean_details = _sanitize_log_field(details, 1000)

        state = AuditService._transaction_state(db)
        if state is None:
            await AuditService.reserve_chain_head(db, retry_busy=retry_busy)
            state = AuditService._transaction_state(db)
        if state is None:
            raise RuntimeError("Audit chain reservation was not retained in the active transaction.")

        head = state["head"]
        if db.get_bind().dialect.name == "sqlite" and state["sqlite_sequence_reserved"]:
            seq_num = int(head.last_sequence)
            state["sqlite_sequence_reserved"] = False
        else:
            seq_num = int(head.last_sequence) + 1
        prev_hash = str(head.last_hash)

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
        head.last_sequence = seq_num
        head.last_hash = entry_hash
        head.updated_at = now
        await db.flush()
        if commit:
            await db.commit()
            db.info.pop(_AUDIT_CHAIN_STATE_KEY, None)
            await db.refresh(audit_entry)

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
