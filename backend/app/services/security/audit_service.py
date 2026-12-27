import asyncio
import hashlib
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
from app.models.audit_legacy_anchor import AuditLegacyAnchor
from app.services.security.pii_redactor import sanitize_audit_text

logger = logging.getLogger("sentinel.audit")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

_GENESIS_HASH = "0" * 64
_CHAIN_NAME = "audit"
_LEGACY_ANCHOR_KEY = "legacy-audit-v1"
_LEGACY_ANCHOR_VERSION = 1
_LEGACY_ANCHOR_STATUS = "ANCHORED_UNVERIFIED"
_LEGACY_ANCHOR_ACTION = "LEGACY_AUDIT_HISTORY_ANCHORED"
_CURRENT_CANONICAL_VERSION = 2
# These snapshot fingerprints are pinned to the verified pre-migration backup.
# They are not per-entry hashes and must not be changed to auto-accept a database.
_EXPECTED_LEGACY_AUDIT_RECORD_COUNT = 12
_EXPECTED_LEGACY_AUDIT_FINGERPRINT_SHA256 = (
    "65ea90c81f7b6b6b47c07e3ad74e83b8c899b21f19b922ae1c73b0661b248936"
)
_EXPECTED_AUDIT_CHAIN_PREFIX_COUNT = 94
_EXPECTED_AUDIT_CHAIN_PREFIX_FINGERPRINT_SHA256 = (
    "1396aaf8ed0f9b0157ee7f117cd4b7fde8fa2042ee342278738a5d6e0a837faa"
)
_SQLITE_RETRY_ATTEMPTS = 5
_AUDIT_CHAIN_STATE_KEY = "sentinel_audit_chain_state"
_AUDIT_SNAPSHOT_FIELDS = (
    "id",
    "sequence_num",
    "user_id",
    "user_name",
    "user_role",
    "action",
    "resource",
    "status",
    "ip_address",
    "details",
    "prev_hash",
    "entry_hash",
    "timestamp",
    "canonical_version",
)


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
    user_name: Optional[str] = None,
    user_role: Optional[str] = None,
    ip_address: Optional[str] = None,
    canonical_version: Optional[int] = 1,
) -> str:
    if canonical_version in (None, 1):
        return (
            f"{sequence_num}|{prev_hash}|{timestamp_iso}|{action}|"
            f"{user_id or ''}|{resource or ''}|{status}|{details or ''}"
        )
    if canonical_version != _CURRENT_CANONICAL_VERSION:
        raise ValueError(f"Unsupported audit canonicalization version {canonical_version}.")
    return json.dumps(
        {
            "version": _CURRENT_CANONICAL_VERSION,
            "sequence_num": sequence_num,
            "prev_hash": prev_hash,
            "timestamp": timestamp_iso,
            "action": action,
            "user_id": user_id,
            "user_name": user_name,
            "user_role": user_role,
            "ip_address": ip_address,
            "resource": resource,
            "status": status,
            "details": details,
        },
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )


def _snapshot_scalar(value: Any) -> Dict[str, Any]:
    if value is None:
        return {"type": "null", "value": None}
    if isinstance(value, datetime):
        return {"type": "datetime", "value": value.isoformat(timespec="microseconds")}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        return {"type": "int", "value": value}
    if isinstance(value, str):
        return {"type": "str", "value": value}
    raise TypeError(f"Unsupported audit snapshot value type: {type(value).__name__}")


def _audit_snapshot_fingerprint(rows: list[AuditLog]) -> str:
    snapshot = {
        "format": "sentinel-audit-row-snapshot-v2",
        "fields": list(_AUDIT_SNAPSHOT_FIELDS),
        "rows": [
            [
                [field, _snapshot_scalar(getattr(row, field))]
                for field in _AUDIT_SNAPSHOT_FIELDS
            ]
            for row in sorted(rows, key=lambda item: item.id)
        ],
    }
    encoded = json.dumps(
        snapshot,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _audit_attribution_fingerprint(rows: list[AuditLog]) -> str:
    snapshot = {
        "format": "sentinel-audit-attribution-snapshot-v1",
        "fields": ["id", "sequence_num", "user_name", "user_role", "ip_address"],
        "rows": [
            [
                ["id", _snapshot_scalar(row.id)],
                ["sequence_num", _snapshot_scalar(row.sequence_num)],
                ["user_name", _snapshot_scalar(row.user_name)],
                ["user_role", _snapshot_scalar(row.user_role)],
                ["ip_address", _snapshot_scalar(row.ip_address)],
            ]
            for row in sorted(rows, key=lambda item: item.id)
        ],
    }
    encoded = json.dumps(
        snapshot,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _classify_audit_rows(rows: list[AuditLog]) -> tuple[list[AuditLog], list[AuditLog]]:
    legacy_rows = []
    chained_rows = []
    for row in rows:
        chain_fields = (row.sequence_num, row.prev_hash, row.entry_hash)
        if all(value is None for value in chain_fields):
            legacy_rows.append(row)
        elif all(value is not None for value in chain_fields):
            chained_rows.append(row)
        else:
            raise RuntimeError(
                "Legacy unchained audit record detected: "
                f"audit record {row.id} has partially populated chain metadata."
            )
    return legacy_rows, chained_rows


def _is_legacy_canonical_entry(row: AuditLog) -> bool:
    return row.canonical_version in (None, 1)


def _verify_chained_rows(rows: list[AuditLog]) -> Dict[str, Any]:
    ordered_rows = sorted(rows, key=lambda row: row.sequence_num)
    if not ordered_rows:
        return {
            "valid": True,
            "checked_entries": 0,
            "rows": [],
            "tail_hash": _GENESIS_HASH,
            "prev_hash_continuity": "NONE",
            "hmac_verification": "NONE",
            "failure_classification": "NONE",
            "missing_historical_key_possible": False,
            "unverified_hmac_range": None,
            "broken_sequence": None,
            "message": "No chained audit entries recorded yet.",
        }

    # First evaluate structural sequence & prev_hash continuity independently from HMAC verification,
    # so a missing/rotated historical HMAC key is never misrepresented as a broken hash link.
    expected_prev = _GENESIS_HASH
    seq_gap_at: Optional[int] = None
    prev_broken_at: Optional[int] = None
    for expected_sequence, row in enumerate(ordered_rows, start=1):
        if row.sequence_num != expected_sequence and seq_gap_at is None:
            seq_gap_at = expected_sequence
        if row.prev_hash != expected_prev and prev_broken_at is None:
            prev_broken_at = row.sequence_num
        expected_prev = row.entry_hash or ""

    prev_hash_continuity = "BROKEN" if (prev_broken_at is not None or seq_gap_at is not None) else "INTACT"

    if seq_gap_at is not None:
        return {
            "valid": False,
            "checked_entries": seq_gap_at - 1,
            "prev_hash_continuity": "BROKEN",
            "hmac_verification": "NOT_COMPLETED",
            "failure_classification": "SEQUENCE_GAP",
            "missing_historical_key_possible": False,
            "unverified_hmac_range": None,
            "broken_sequence": seq_gap_at,
            "message": (
                f"Audit sequence gap or reordering at expected sequence "
                f"#{seq_gap_at}."
            ),
        }
    if prev_broken_at is not None:
        return {
            "valid": False,
            "checked_entries": prev_broken_at - 1,
            "prev_hash_continuity": "BROKEN",
            "hmac_verification": "NOT_COMPLETED",
            "failure_classification": "PREV_HASH_BROKEN",
            "missing_historical_key_possible": False,
            "unverified_hmac_range": None,
            "broken_sequence": prev_broken_at,
            "message": f"Previous hash mismatch at sequence #{prev_broken_at}.",
        }

    expected_prev = _GENESIS_HASH
    verified_count = 0
    hmac_failed_seqs: list[int] = []
    first_structural_err: Optional[Dict[str, Any]] = None
    for row in ordered_rows:
        if row.timestamp is None:
            first_structural_err = {
                "valid": False,
                "checked_entries": verified_count,
                "prev_hash_continuity": prev_hash_continuity,
                "hmac_verification": "FAILED",
                "failure_classification": "MISSING_TIMESTAMP",
                "missing_historical_key_possible": False,
                "unverified_hmac_range": None,
                "broken_sequence": row.sequence_num,
                "message": f"Missing timestamp at sequence #{row.sequence_num}.",
            }
            break
        ts = row.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts_iso = ts.replace(microsecond=0).isoformat()
        try:
            payload = _canonical_audit_payload(
                row.sequence_num,
                row.prev_hash,
                ts_iso,
                row.action,
                row.user_id,
                row.resource,
                row.status,
                row.details,
                user_name=row.user_name,
                user_role=row.user_role,
                ip_address=row.ip_address,
                canonical_version=row.canonical_version,
            )
        except ValueError as exc:
            first_structural_err = {
                "valid": False,
                "checked_entries": verified_count,
                "prev_hash_continuity": prev_hash_continuity,
                "hmac_verification": "FAILED",
                "failure_classification": "UNSUPPORTED_CANONICAL_VERSION",
                "missing_historical_key_possible": False,
                "unverified_hmac_range": None,
                "broken_sequence": row.sequence_num,
                "message": str(exc),
            }
            break
        if not crypto_service.verify_chain_hmac(payload, row.entry_hash):
            hmac_failed_seqs.append(int(row.sequence_num))
        elif not hmac_failed_seqs:
            verified_count += 1
        expected_prev = row.entry_hash

    if first_structural_err is not None:
        return first_structural_err

    if hmac_failed_seqs:
        first_bad = hmac_failed_seqs[0]
        last_bad = hmac_failed_seqs[-1]
        is_contiguous_suffix = (
            hmac_failed_seqs == list(range(first_bad, ordered_rows[-1].sequence_num + 1))
        )
        # Missing/rotated historical HMAC key is plausible when prev_hash linkage is intact
        # and every record from first_bad onward fails verification under the active keyset.
        missing_key_possible = is_contiguous_suffix
        diag_note = (
            f"Previous-hash continuity is INTACT across all {len(ordered_rows)} entries, "
            f"but HMAC verification failed for sequence #{first_bad}–#{last_bad} "
            f"({len(hmac_failed_seqs)} row(s)). A missing or rotated historical HMAC key cannot "
            "be ruled out; this diagnostic alone does not prove individual record tampering."
            if missing_key_possible
            else f"HMAC integrity mismatch at sequence #{first_bad} (isolated failure within intact hash links)."
        )
        return {
            "valid": False,
            "checked_entries": verified_count,
            "prev_hash_continuity": "INTACT",
            "hmac_verification": "KEY_MISMATCH_OR_MISSING_KEY" if missing_key_possible else "FAILED",
            "failure_classification": "HMAC_KEY_MISMATCH_OR_TAMPERING",
            "missing_historical_key_possible": missing_key_possible,
            "unverified_hmac_range": {
                "start_seq": first_bad,
                "end_seq": last_bad,
                "count": len(hmac_failed_seqs),
            },
            "broken_sequence": first_bad,
            "message": diag_note,
        }

    return {
        "valid": True,
        "checked_entries": len(ordered_rows),
        "rows": ordered_rows,
        "tail_hash": expected_prev,
        "prev_hash_continuity": "INTACT",
        "hmac_verification": "VERIFIED",
        "failure_classification": "NONE",
        "missing_historical_key_possible": False,
        "unverified_hmac_range": None,
        "broken_sequence": None,
        "message": (
            f"All {len(ordered_rows)} chained audit entries passed HMAC verification."
        ),
    }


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
    async def anchor_legacy_history(
        db: AsyncSession,
        *,
        expected_legacy_count: Optional[int] = None,
        expected_chained_count: Optional[int] = None,
        expected_legacy_fingerprint: Optional[str] = None,
        expected_chained_fingerprint: Optional[str] = None,
    ) -> Optional[AuditLegacyAnchor]:
        """Anchor an explicitly expected legacy snapshot without rewriting its rows."""
        expected_legacy_count = (
            _EXPECTED_LEGACY_AUDIT_RECORD_COUNT
            if expected_legacy_count is None
            else expected_legacy_count
        )
        expected_chained_count = (
            _EXPECTED_AUDIT_CHAIN_PREFIX_COUNT
            if expected_chained_count is None
            else expected_chained_count
        )
        expected_legacy_fingerprint = (
            _EXPECTED_LEGACY_AUDIT_FINGERPRINT_SHA256
            if expected_legacy_fingerprint is None
            else expected_legacy_fingerprint
        )
        expected_chained_fingerprint = (
            _EXPECTED_AUDIT_CHAIN_PREFIX_FINGERPRINT_SHA256
            if expected_chained_fingerprint is None
            else expected_chained_fingerprint
        )
        rows = (
            await db.execute(select(AuditLog).order_by(AuditLog.id.asc()))
        ).scalars().all()
        try:
            legacy_rows, chained_rows = _classify_audit_rows(rows)
        except RuntimeError as exc:
            raise RuntimeError(f"Cannot anchor legacy audit history: {exc}") from exc

        anchor_result = await db.execute(
            select(AuditLegacyAnchor).where(
                AuditLegacyAnchor.anchor_key == _LEGACY_ANCHOR_KEY
            )
        )
        anchor = anchor_result.scalars().first()
        chain_verification = _verify_chained_rows(chained_rows)
        if not chain_verification["valid"]:
            raise RuntimeError(
                "Cannot anchor legacy audit history because the existing chain is invalid: "
                f"{chain_verification['message']}"
            )
        chain_rows = chain_verification["rows"]
        if not legacy_rows:
            if anchor is not None:
                raise RuntimeError(
                    "Legacy audit anchor exists but its preserved source records are missing."
                )
            if any(
                row.action == _LEGACY_ANCHOR_ACTION
                and row.resource == _LEGACY_ANCHOR_KEY
                for row in chain_rows
            ):
                raise RuntimeError(
                    "Legacy audit anchor event exists without its anchor metadata."
                )
            expected_prefix = chain_rows[:expected_chained_count]
            if (
                len(expected_prefix) == expected_chained_count
                and _audit_snapshot_fingerprint(expected_prefix)
                == expected_chained_fingerprint
            ):
                raise RuntimeError(
                    "Approved legacy audit records are missing from the database."
                )
            return None

        legacy_fingerprint = _audit_snapshot_fingerprint(legacy_rows)
        if anchor is not None:
            prefix_rows = chain_rows[: anchor.chained_prefix_count]
            prefix_fingerprint = _audit_snapshot_fingerprint(prefix_rows)
            attribution_fingerprint = _audit_attribution_fingerprint(
                legacy_rows + prefix_rows
            )
            if (
                anchor.anchor_version != _LEGACY_ANCHOR_VERSION
                or anchor.record_count != expected_legacy_count
                or len(legacy_rows) != expected_legacy_count
                or anchor.snapshot_fingerprint_sha256 != expected_legacy_fingerprint
                or legacy_fingerprint != expected_legacy_fingerprint
                or anchor.status != _LEGACY_ANCHOR_STATUS
                or anchor.chained_prefix_count != expected_chained_count
                or anchor.chained_prefix_fingerprint_sha256
                != expected_chained_fingerprint
                or len(prefix_rows) != expected_chained_count
                or prefix_fingerprint != expected_chained_fingerprint
                or anchor.attribution_snapshot_fingerprint_sha256
                != attribution_fingerprint
                or anchor.audit_event_id is None
            ):
                raise RuntimeError("Stored legacy audit anchor differs from expectations.")
            verification = await AuditService.verify_audit_chain(db)
            if not verification["valid"]:
                raise RuntimeError(
                    "Stored legacy audit anchor failed verification: "
                    f"{verification['message']}"
                )
            return anchor

        chained_fingerprint = _audit_snapshot_fingerprint(chained_rows)
        if (
            len(legacy_rows) != expected_legacy_count
            or len(chained_rows) != expected_chained_count
            or legacy_fingerprint != expected_legacy_fingerprint
            or chained_fingerprint != expected_chained_fingerprint
        ):
            raise RuntimeError(
                "Legacy audit history differs from the approved migration snapshot."
            )

        if len(chain_rows) != expected_chained_count:
            raise RuntimeError("Verified audit-chain prefix differs from expectations.")
        if any(
            row.action == _LEGACY_ANCHOR_ACTION
            and row.resource == _LEGACY_ANCHOR_KEY
            for row in chain_rows
        ):
            raise RuntimeError(
                "Legacy audit anchor event exists without its anchor metadata."
            )

        tail = chain_rows[-1] if chain_rows else None
        head_result = await db.execute(
            select(AuditChainHead).where(AuditChainHead.chain_name == _CHAIN_NAME)
        )
        head = head_result.scalars().first()
        expected_sequence = tail.sequence_num if tail else 0
        expected_hash = tail.entry_hash if tail else _GENESIS_HASH
        if head is not None and (
            head.last_sequence != expected_sequence or head.last_hash != expected_hash
        ):
            raise RuntimeError(
                "Audit chain head does not match the approved pre-migration tail."
            )
        if head is None:
            head = AuditChainHead(
                chain_name=_CHAIN_NAME,
                last_sequence=expected_sequence,
                last_hash=expected_hash,
            )
            db.add(head)
            await db.flush()

        anchored_at = datetime.now(timezone.utc)
        attribution_fingerprint = _audit_attribution_fingerprint(
            legacy_rows + chain_rows
        )
        anchor = AuditLegacyAnchor(
            anchor_key=_LEGACY_ANCHOR_KEY,
            anchor_version=_LEGACY_ANCHOR_VERSION,
            record_count=len(legacy_rows),
            snapshot_fingerprint_sha256=legacy_fingerprint,
            status=_LEGACY_ANCHOR_STATUS,
            anchored_at=anchored_at,
            chained_prefix_count=len(chain_rows),
            chained_prefix_fingerprint_sha256=chained_fingerprint,
            attribution_snapshot_fingerprint_sha256=attribution_fingerprint,
        )
        db.add(anchor)
        await db.flush()

        event_details = {
            "anchor_key": _LEGACY_ANCHOR_KEY,
            "anchor_version": _LEGACY_ANCHOR_VERSION,
            "legacy_record_count": len(legacy_rows),
            "legacy_snapshot_fingerprint_sha256": legacy_fingerprint,
            "legacy_history_status": _LEGACY_ANCHOR_STATUS,
            "chained_prefix_count": len(chain_rows),
            "chained_prefix_fingerprint_sha256": chained_fingerprint,
            "attribution_snapshot_fingerprint_sha256": attribution_fingerprint,
            "anchored_at": anchored_at.isoformat(timespec="microseconds"),
        }
        event = await AuditService.log_event(
            db,
            action=_LEGACY_ANCHOR_ACTION,
            user_name="SYSTEM",
            user_role="SYSTEM",
            resource=_LEGACY_ANCHOR_KEY,
            status="SUCCESS",
            details=json.dumps(event_details, sort_keys=True, separators=(",", ":")),
            commit=False,
        )
        anchor.audit_event_id = event.id
        await db.flush()

        verification = await AuditService.verify_audit_chain(db)
        if not verification["valid"]:
            raise RuntimeError(
                "New legacy audit anchor failed verification: "
                f"{verification['message']}"
            )
        return anchor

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
            seq_num,
            prev_hash,
            ts_iso,
            clean_action,
            user_id,
            clean_resource,
            clean_status,
            clean_details,
            user_name=clean_name,
            user_role=clean_role,
            ip_address=clean_ip,
            canonical_version=_CURRENT_CANONICAL_VERSION,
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
            canonical_version=_CURRENT_CANONICAL_VERSION,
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
        rows = (
            await db.execute(select(AuditLog).order_by(AuditLog.id.asc()))
        ).scalars().all()
        try:
            legacy_rows, chained_rows = _classify_audit_rows(rows)
        except RuntimeError as exc:
            return {
                "valid": False,
                "checked_entries": 0,
                "cryptographically_verified_entries": 0,
                "chain_status": "FAILED",
                "legacy_history": {
                    "status": "UNVERIFIED",
                    "record_count": 0,
                    "cryptographically_verified": False,
                },
                "message": str(exc),
            }

        chain_verification = _verify_chained_rows(chained_rows)
        if not chain_verification["valid"]:
            return {
                "valid": False,
                "checked_entries": chain_verification["checked_entries"],
                "cryptographically_verified_entries": chain_verification["checked_entries"],
                "chain_status": "FAILED",
                "prev_hash_continuity": chain_verification.get("prev_hash_continuity"),
                "hmac_verification": chain_verification.get("hmac_verification"),
                "failure_classification": chain_verification.get("failure_classification"),
                "missing_historical_key_possible": bool(
                    chain_verification.get("missing_historical_key_possible", False)
                ),
                "broken_sequence": chain_verification.get("broken_sequence"),
                "unverified_hmac_range": chain_verification.get("unverified_hmac_range"),
                "legacy_history": {
                    "status": "UNVERIFIED" if legacy_rows else "NONE",
                    "record_count": len(legacy_rows),
                    "cryptographically_verified": False,
                },
                "message": chain_verification["message"],
            }

        anchor_result = await db.execute(
            select(AuditLegacyAnchor).where(
                AuditLegacyAnchor.anchor_key == _LEGACY_ANCHOR_KEY
            )
        )
        anchor = anchor_result.scalars().first()
        legacy_status = "NONE"
        if legacy_rows:
            if anchor is None:
                return {
                    "valid": False,
                    "checked_entries": chain_verification["checked_entries"],
                    "cryptographically_verified_entries": chain_verification["checked_entries"],
                    "chain_status": "VERIFIED",
                    "legacy_history": {
                        "status": "UNANCHORED",
                        "record_count": len(legacy_rows),
                        "cryptographically_verified": False,
                    },
                    "message": "Unanchored legacy audit records detected.",
                }
            prefix_rows = chain_verification["rows"][: anchor.chained_prefix_count]
            attribution_fingerprint = _audit_attribution_fingerprint(
                legacy_rows + prefix_rows
            )
            if (
                anchor.anchor_version != _LEGACY_ANCHOR_VERSION
                or anchor.record_count != len(legacy_rows)
                or anchor.snapshot_fingerprint_sha256
                != _audit_snapshot_fingerprint(legacy_rows)
                or anchor.status != _LEGACY_ANCHOR_STATUS
                or anchor.chained_prefix_count < 1
                or anchor.chained_prefix_count > len(chained_rows)
                or anchor.chained_prefix_fingerprint_sha256
                != _audit_snapshot_fingerprint(prefix_rows)
                or anchor.attribution_snapshot_fingerprint_sha256
                != attribution_fingerprint
            ):
                return {
                    "valid": False,
                    "checked_entries": chain_verification["checked_entries"],
                    "cryptographically_verified_entries": chain_verification["checked_entries"],
                    "chain_status": "VERIFIED",
                    "legacy_history": {
                        "status": "ANCHOR_MISMATCH",
                        "record_count": len(legacy_rows),
                        "cryptographically_verified": False,
                    },
                    "message": "Legacy audit snapshot does not match its anchor.",
                }

            anchor_events = [
                row
                for row in chain_verification["rows"]
                if row.action == _LEGACY_ANCHOR_ACTION
                and row.resource == _LEGACY_ANCHOR_KEY
            ]
            if (
                anchor.audit_event_id is None
                or len(anchor_events) != 1
                or anchor_events[0].id != anchor.audit_event_id
                or anchor_events[0].sequence_num != anchor.chained_prefix_count + 1
            ):
                return {
                    "valid": False,
                    "checked_entries": chain_verification["checked_entries"],
                    "cryptographically_verified_entries": chain_verification["checked_entries"],
                    "chain_status": "VERIFIED",
                    "legacy_history": {
                        "status": "ANCHOR_EVENT_MISMATCH",
                        "record_count": len(legacy_rows),
                        "cryptographically_verified": False,
                    },
                    "message": "Legacy audit anchor event is missing or inconsistent.",
                }
            try:
                event_details = json.loads(anchor_events[0].details or "")
            except (TypeError, ValueError):
                event_details = None
            expected_details = {
                "anchor_key": _LEGACY_ANCHOR_KEY,
                "anchor_version": anchor.anchor_version,
                "legacy_record_count": anchor.record_count,
                "legacy_snapshot_fingerprint_sha256": anchor.snapshot_fingerprint_sha256,
                "legacy_history_status": _LEGACY_ANCHOR_STATUS,
                "chained_prefix_count": anchor.chained_prefix_count,
                "chained_prefix_fingerprint_sha256": anchor.chained_prefix_fingerprint_sha256,
                "attribution_snapshot_fingerprint_sha256": (
                    anchor.attribution_snapshot_fingerprint_sha256
                ),
                "anchored_at": (
                    anchor.anchored_at.replace(tzinfo=timezone.utc)
                    if anchor.anchored_at.tzinfo is None
                    else anchor.anchored_at
                ).isoformat(timespec="microseconds"),
            }
            if (
                event_details != expected_details
                or anchor_events[0].status != "SUCCESS"
                or anchor_events[0].user_id is not None
                or anchor_events[0].user_name != "SYSTEM"
                or anchor_events[0].user_role != "SYSTEM"
            ):
                return {
                    "valid": False,
                    "checked_entries": chain_verification["checked_entries"],
                    "cryptographically_verified_entries": chain_verification["checked_entries"],
                    "chain_status": "VERIFIED",
                    "legacy_history": {
                        "status": "ANCHOR_EVENT_MISMATCH",
                        "record_count": len(legacy_rows),
                        "cryptographically_verified": False,
                    },
                    "message": "Legacy audit anchor event metadata does not match.",
                }
            legacy_status = _LEGACY_ANCHOR_STATUS
            prefix_ids = {row.id for row in prefix_rows}
            if any(
                _is_legacy_canonical_entry(row) and row.id not in prefix_ids
                for row in chained_rows
            ):
                return {
                    "valid": False,
                    "checked_entries": chain_verification["checked_entries"],
                    "cryptographically_verified_entries": chain_verification["checked_entries"],
                    "chain_status": "VERIFIED",
                    "legacy_history": {
                        "status": "UNANCHORED_ATTRIBUTION_HISTORY",
                        "record_count": len(legacy_rows),
                        "cryptographically_verified": False,
                    },
                    "message": "Legacy canonicalization records exist outside the attribution anchor.",
                }
        elif anchor is not None:
            return {
                "valid": False,
                "checked_entries": chain_verification["checked_entries"],
                "cryptographically_verified_entries": chain_verification["checked_entries"],
                "chain_status": "VERIFIED",
                "legacy_history": {
                    "status": "ANCHOR_SOURCE_MISSING",
                    "record_count": 0,
                    "cryptographically_verified": False,
                },
                "message": "Legacy audit anchor exists but its source records are missing.",
            }
        elif any(
            row.action == _LEGACY_ANCHOR_ACTION
            and row.resource == _LEGACY_ANCHOR_KEY
            for row in chain_verification["rows"]
        ):
            return {
                "valid": False,
                "checked_entries": chain_verification["checked_entries"],
                "cryptographically_verified_entries": chain_verification["checked_entries"],
                "chain_status": "VERIFIED",
                "legacy_history": {
                    "status": "ANCHOR_METADATA_MISSING",
                    "record_count": 0,
                    "cryptographically_verified": False,
                },
                "message": "Legacy audit anchor event exists without its metadata or source records.",
            }
        elif (
            len(chain_verification["rows"][:_EXPECTED_AUDIT_CHAIN_PREFIX_COUNT])
            == _EXPECTED_AUDIT_CHAIN_PREFIX_COUNT
            and _audit_snapshot_fingerprint(
                chain_verification["rows"][:_EXPECTED_AUDIT_CHAIN_PREFIX_COUNT]
            )
            == _EXPECTED_AUDIT_CHAIN_PREFIX_FINGERPRINT_SHA256
        ):
            return {
                "valid": False,
                "checked_entries": chain_verification["checked_entries"],
                "cryptographically_verified_entries": chain_verification["checked_entries"],
                "chain_status": "VERIFIED",
                "legacy_history": {
                    "status": "MISSING_EXPECTED_HISTORY",
                    "record_count": 0,
                    "cryptographically_verified": False,
                },
                "message": "The approved legacy audit records are missing.",
            }
        elif any(_is_legacy_canonical_entry(row) for row in chained_rows):
            return {
                "valid": False,
                "checked_entries": chain_verification["checked_entries"],
                "cryptographically_verified_entries": chain_verification["checked_entries"],
                "chain_status": "VERIFIED",
                "legacy_history": {
                    "status": "UNANCHORED_ATTRIBUTION_HISTORY",
                    "record_count": 0,
                    "cryptographically_verified": False,
                },
                "message": "Legacy canonicalization entries lack an attribution snapshot anchor.",
            }

        return {
            "valid": True,
            "checked_entries": chain_verification["checked_entries"],
            "cryptographically_verified_entries": chain_verification["checked_entries"],
            "chain_status": "VERIFIED",
            "prev_hash_continuity": chain_verification.get("prev_hash_continuity", "INTACT"),
            "hmac_verification": chain_verification.get("hmac_verification", "VERIFIED"),
            "failure_classification": "LEGACY_UNVERIFIED" if legacy_rows else "NONE",
            "missing_historical_key_possible": False,
            "broken_sequence": None,
            "unverified_hmac_range": None,
            "legacy_history": {
                "status": legacy_status,
                "record_count": len(legacy_rows),
                "cryptographically_verified": False,
            },
            "message": (
                f"All {chain_verification['checked_entries']} chained audit entries passed "
                "HMAC verification. Legacy records, if present, remain unverified."
            ),
        }


audit_service = AuditService()
