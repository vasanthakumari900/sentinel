import hashlib
import importlib.util
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.crypto import crypto_service
from app.models.blockchain import BlockchainRecord

_GENESIS_HASH = "0" * 64

EXACT_MATCH_MESSAGE = (
    "The uploaded file SHA-256 fingerprint matches a previously ingested file recorded "
    "in the internal integrity ledger. This does not establish document authenticity, "
    "issuer authenticity, or identity validity."
)
NO_RECORD_MESSAGE = (
    "No matching SHA-256 fingerprint was found in the internal integrity ledger. "
    "Absence of a prior ingestion record does not establish whether a document is genuine or altered."
)


def _canonical_block_payload(
    block_index: int,
    prev_hash: str,
    timestamp_iso: str,
    case_reference: str,
    document_id: str,
    document_hash: str,
) -> str:
    return f"{block_index}|{prev_hash}|{timestamp_iso}|{case_reference}|{document_id}|{document_hash}"


class BlockchainLedgerService:
    @staticmethod
    def generate_sha256(data: bytes) -> str:
        """Calculates cryptographic SHA-256 fingerprint."""
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def is_web3_ready() -> bool:
        """Reports whether external Web3 dependencies and config are present (external tx broadcast is not implemented)."""
        return bool(settings.BLOCKCHAIN_RPC_URL and settings.BLOCKCHAIN_PRIVATE_KEY and importlib.util.find_spec("web3"))

    @staticmethod
    def is_external_anchoring_implemented() -> bool:
        """External blockchain transaction broadcasting/anchoring is not implemented in this version."""
        return False

    @staticmethod
    async def record_document_hash(
        db: AsyncSession,
        document_id: str,
        document_hash: str,
        case_reference: str,
        commit: bool = True,
    ) -> BlockchainRecord:
        """
        Records an ingested document's SHA-256 fingerprint in an internal sequential database hash chain.

        Primitives:
        - `document_hash`: SHA-256 hex digest of raw uploaded file bytes.
        - `record_hash`: keyed HMAC-SHA256 sequential link (currently sharing `AUDIT_HMAC_KEY` V1 context for
          backward compatibility with historical records; see Stage 4B.5A migration plan for V2 separation).
        - `tx_hash`: SHA-256 hex digest of the canonical block payload formatted with `0x` prefix as an internal
          entry reference identifier (NOT an external blockchain transaction hash).
        """
        latest_stmt = select(BlockchainRecord).order_by(
            desc(BlockchainRecord.block_index), desc(BlockchainRecord.timestamp)
        ).limit(1)
        latest_res = await db.execute(latest_stmt)
        latest = latest_res.scalars().first()

        block_index = (latest.block_index + 1) if (latest and latest.block_index is not None) else 1
        prev_hash = latest.record_hash if (latest and latest.record_hash) else _GENESIS_HASH

        now = datetime.now(timezone.utc)
        ts_iso = now.replace(microsecond=0).isoformat()
        canonical = _canonical_block_payload(
            block_index, prev_hash, ts_iso, case_reference, document_id, document_hash
        )
        record_hash = crypto_service.compute_chain_hmac(canonical)
        # Internal SHA-256 canonical block reference identifier (not broadcast externally)
        tx_hash = f"0x{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"

        network = "SENTINEL_INTERNAL_HASH_CHAIN"
        record = BlockchainRecord(
            block_index=block_index,
            document_id=document_id,
            document_hash=document_hash,
            case_reference=case_reference,
            prev_hash=prev_hash,
            record_hash=record_hash,
            tx_hash=tx_hash,
            block_number=block_index,
            network=network,
            verification_result="RECORDED",
            integrity_status="VALID",
            timestamp=now,
        )
        db.add(record)
        if commit:
            await db.commit()
            await db.refresh(record)
        else:
            await db.flush()
        return record

    @staticmethod
    async def verify_hash_integrity(db: AsyncSession, sha256_hash: str) -> Dict[str, Any]:
        """Checks whether a file SHA-256 fingerprint matches a previously ingested internal ledger entry."""
        stmt = (
            select(BlockchainRecord)
            .where(BlockchainRecord.document_hash == sha256_hash.lower())
            .order_by(desc(BlockchainRecord.timestamp))
        )
        result = await db.execute(stmt)
        record = result.scalars().first()

        if record:
            return {
                "status": "EXACT_MATCH",
                "message": EXACT_MATCH_MESSAGE,
                "record": {
                    "id": record.id,
                    "block_index": record.block_index,
                    "document_id": record.document_id,
                    "document_hash": record.document_hash,
                    "case_reference": record.case_reference,
                    "prev_hash": record.prev_hash,
                    "record_hash": record.record_hash,
                    "tx_hash": record.tx_hash,
                    "block_number": record.block_number,
                    "network": record.network,
                    "verification_result": record.verification_result,
                    "timestamp": record.timestamp.isoformat(),
                    "integrity_status": record.integrity_status,
                },
            }

        return {
            "status": "NO_PREVIOUS_RECORD",
            "message": NO_RECORD_MESSAGE,
            "record": None,
        }

    @staticmethod
    async def verify_chain(db: AsyncSession) -> Dict[str, Any]:
        """Audits sequential hash-chain integrity across all ledger blocks."""
        stmt = select(BlockchainRecord).order_by(
            BlockchainRecord.block_index.asc(), BlockchainRecord.timestamp.asc()
        )
        res = await db.execute(stmt)
        records = res.scalars().all()

        if not records:
            return {"valid": True, "checked_blocks": 0, "message": "Ledger is empty."}

        expected_prev = _GENESIS_HASH
        for idx, rec in enumerate(records, start=1):
            if rec.block_index is None or rec.prev_hash is None or rec.record_hash is None:
                return {
                    "valid": False,
                    "checked_blocks": idx,
                    "broken_block": rec.block_index or idx,
                    "message": "Legacy unchained ledger entry detected.",
                }
            if rec.prev_hash != expected_prev:
                return {
                    "valid": False,
                    "checked_blocks": idx,
                    "broken_block": rec.block_index,
                    "message": f"Broken prev_hash link at block #{rec.block_index}.",
                }
            ts = rec.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            ts_iso = ts.replace(microsecond=0).isoformat()
            canonical = _canonical_block_payload(
                rec.block_index,
                rec.prev_hash,
                ts_iso,
                rec.case_reference,
                rec.document_id,
                rec.document_hash,
            )
            if not crypto_service.verify_chain_hmac(canonical, rec.record_hash):
                return {
                    "valid": False,
                    "checked_blocks": idx,
                    "broken_block": rec.block_index,
                    "message": f"Cryptographic HMAC mismatch at block #{rec.block_index}.",
                }
            expected_prev = rec.record_hash

        return {
            "valid": True,
            "checked_blocks": len(records),
            "message": (
                f"All {len(records)} internal ledger entries passed sequential HMAC-SHA256 "
                "chain verification (internal database integrity only; not externally anchored)."
            ),
        }


ledger_service = BlockchainLedgerService()
