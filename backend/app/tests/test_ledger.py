import importlib.util
import io
import secrets
from datetime import datetime, timezone
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from app.core.config import settings
from app.core.crypto import crypto_service
from app.database.base import Base
from app.models.blockchain import BlockchainRecord
from app.services.blockchain.ledger_service import (
    EXACT_MATCH_MESSAGE,
    NO_RECORD_MESSAGE,
    _GENESIS_HASH,
    _canonical_block_payload,
    ledger_service,
)
from app.services.security.audit_service import audit_service
from app.services.security.file_validator import calculate_sha256


from app.tests.auth_test_helpers import login_with_email_otp

async def _create_isolated_ledger_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, session_factory


def test_sha256_hashing_consistency():
    test_bytes = b"CONFIDENTIAL_GOVERNMENT_SCREENING_EVIDENCE"
    h1 = calculate_sha256(test_bytes)
    h2 = calculate_sha256(test_bytes)
    assert h1 == h2
    assert len(h1) == 64

    altered = b"CONFIDENTIAL_GOVERNMENT_SCREENING_EVIDENCF"
    h3 = calculate_sha256(altered)
    assert h1 != h3


@pytest.mark.asyncio
async def test_ledger_verification_flow_exact_match_and_mismatch(client, admin_headers, db_session):
    pw = f"Vo!{secrets.token_hex(8)}9A"
    reg = {
        "name": "Verification Officer",
        "email": "vo_ledger@sentinel.gov.in",
        "password": pw,
        "role": "VERIFICATION_OFFICER",
    }
    reg_res = await client.post("/api/v1/auth/register", json=reg, headers=admin_headers)
    assert reg_res.status_code == 200

    login_res = await login_with_email_otp(client, reg["email"], pw)
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Hash mismatch returns NO_PREVIOUS_RECORD with honest non-authenticity copy
    unmatched_hash = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    mismatch_res = await client.post(
        "/api/v1/blockchain/verify-hash", json={"sha256_hash": unmatched_hash}, headers=headers
    )
    assert mismatch_res.status_code == 200
    mismatch_data = mismatch_res.json()
    assert mismatch_data["status"] == "NO_PREVIOUS_RECORD"
    assert mismatch_data["record"] is None
    assert mismatch_data["message"] == NO_RECORD_MESSAGE
    assert "cryptographic record" not in mismatch_data["message"].lower()

    # 1. Record real ingested document bytes and test exact hash & file lookup
    sample_bytes = b"SENTINEL_SYNTHETIC_LEDGER_BYTES_" + secrets.token_bytes(16)
    sample_sha = calculate_sha256(sample_bytes)
    rec = await ledger_service.record_document_hash(
        db=db_session,
        document_id=f"doc-{secrets.token_hex(6)}",
        document_hash=sample_sha,
        case_reference="CAS-LEDGER01",
        commit=True,
    )
    assert rec.network == "SENTINEL_INTERNAL_HASH_CHAIN"
    assert rec.document_hash == sample_sha
    assert len(rec.record_hash) == 64
    assert rec.tx_hash.startswith("0x") and len(rec.tx_hash) == 66

    # Unassigned verification officer receives status match without cross-case metadata.
    unauth_match_res = await client.post(
        "/api/v1/blockchain/verify-hash",
        json={"sha256_hash": sample_sha.upper()},
        headers=headers,
    )
    assert unauth_match_res.status_code == 200
    unauth_match_data = unauth_match_res.json()
    assert unauth_match_data["status"] == "EXACT_MATCH"
    assert unauth_match_data["record"] is None
    assert "restricted" in unauth_match_data["message"].lower()

    # Authorized administrator sees the full ledger record and honest non-authenticity copy.
    match_res = await client.post(
        "/api/v1/blockchain/verify-hash",
        json={"sha256_hash": sample_sha.upper()},
        headers=admin_headers,
    )
    assert match_res.status_code == 200
    match_data = match_res.json()
    assert match_data["status"] == "EXACT_MATCH"
    assert match_data["message"] == EXACT_MATCH_MESSAGE
    assert "cryptographically confirmed" not in match_data["message"].lower()
    assert "does not establish document authenticity" in match_data["message"].lower()
    assert match_data["record"]["document_hash"] == sample_sha
    assert match_data["record"]["network"] == "SENTINEL_INTERNAL_HASH_CHAIN"

    # Also verify /verify-file endpoint matches the same bytes and rejects altered bytes
    file_match_res = await client.post(
        "/api/v1/blockchain/verify-file",
        files={"file": ("evidence.bin", io.BytesIO(sample_bytes), "application/octet-stream")},
        headers=admin_headers,
    )
    assert file_match_res.status_code == 200
    assert file_match_res.json()["status"] == "EXACT_MATCH"
    assert file_match_res.json()["message"] == EXACT_MATCH_MESSAGE

    file_mismatch_res = await client.post(
        "/api/v1/blockchain/verify-file",
        files={"file": ("altered.bin", io.BytesIO(sample_bytes + b"!"), "application/octet-stream")},
        headers=headers,
    )
    assert file_mismatch_res.status_code == 200
    assert file_mismatch_res.json()["status"] == "NO_PREVIOUS_RECORD"


@pytest.mark.asyncio
async def test_ledger_status_rpc_unavailable_and_rpc_configured_without_external_anchoring(
    client, admin_headers, db_session, monkeypatch
):
    # 4 & 5. RPC unavailable: honest internal status & algorithm breakdown
    monkeypatch.setattr(settings, "BLOCKCHAIN_RPC_URL", None)
    monkeypatch.setattr(settings, "BLOCKCHAIN_PRIVATE_KEY", None)
    monkeypatch.setattr(settings, "BLOCKCHAIN_CONTRACT_ADDRESS", None)

    res_no_rpc = await client.get("/api/v1/blockchain/status", headers=admin_headers)
    assert res_no_rpc.status_code == 200
    no_rpc = res_no_rpc.json()
    assert no_rpc["status"] == "ONLINE"
    assert no_rpc["rpc_configured"] is False
    assert no_rpc["rpc_endpoint"] == "INTERNAL_DB_ONLY"
    assert no_rpc["ledger_type"] == "SENTINEL_INTERNAL_HASH_CHAIN"
    assert no_rpc["external_anchoring_implemented"] is False
    assert no_rpc["external_anchoring_status"] == "NOT_IMPLEMENTED"
    assert no_rpc["external_tx_created"] is False
    assert no_rpc["anchoring_mode"] == "INTERNAL_DB_HASH_CHAIN_ONLY"
    assert "SHA-256" in no_rpc["fingerprint_algorithm"]
    assert "HMAC-SHA256" in no_rpc["record_chain_algorithm"]
    assert "not external tx" in no_rpc["tx_reference_algorithm"].lower()
    assert "AUDIT_HMAC_KEY" in no_rpc["audit_chain_separation"]
    assert "NOT IMPLEMENTED" in no_rpc["notes"]

    # 3. RPC configured + web3 driver mocked ready: NEVER claim ETHEREUM_COMPATIBLE_RPC or external anchoring
    monkeypatch.setattr(settings, "BLOCKCHAIN_RPC_URL", "https://operator:TopSecretPass@rpc.example.invalid/v1")
    monkeypatch.setattr(settings, "BLOCKCHAIN_PRIVATE_KEY", "0x" + "a" * 64)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if name == "web3" else None)

    res_with_rpc = await client.get("/api/v1/blockchain/status", headers=admin_headers)
    assert res_with_rpc.status_code == 200
    with_rpc = res_with_rpc.json()
    assert with_rpc["rpc_configured"] is True
    assert with_rpc["ledger_type"] == "SENTINEL_INTERNAL_HASH_CHAIN"
    assert "ETHEREUM" not in with_rpc["ledger_type"]
    assert with_rpc["external_anchoring_implemented"] is False
    assert with_rpc["external_anchoring_status"] == "NOT_IMPLEMENTED"
    assert with_rpc["external_tx_created"] is False
    assert with_rpc["anchoring_mode"] == "INTERNAL_DB_HASH_CHAIN_ONLY"
    assert "NOT IMPLEMENTED" in with_rpc["notes"] and "NOT ANCHORED" in with_rpc["notes"]
    assert "TopSecretPass" not in str(with_rpc["rpc_endpoint"])

    # Recording a hash even with RPC settings populated writes internally only
    rec = await ledger_service.record_document_hash(
        db=db_session,
        document_id=f"doc-rpc-{secrets.token_hex(4)}",
        document_hash="b" * 64,
        case_reference="CAS-RPC01",
        commit=True,
    )
    assert rec.network == "SENTINEL_INTERNAL_HASH_CHAIN"


@pytest.mark.asyncio
async def test_existing_ledger_chain_and_audit_chain_integrity(client, admin_headers, db_session):
    # 6 & 7. API-level ledger & audit chain verification remain valid and independent
    await audit_service.log_event(
        db_session,
        action="LEDGER_INTEGRITY_TEST",
        resource="CAS-CHAIN01",
        details="Verifying separate audit and internal ledger chains",
        commit=True,
    )
    await ledger_service.record_document_hash(
        db=db_session,
        document_id=f"doc-chain-{secrets.token_hex(4)}",
        document_hash="c" * 64,
        case_reference="CAS-CHAIN01",
        commit=True,
    )

    ledger_verify_res = await client.get("/api/v1/blockchain/verify-chain", headers=admin_headers)
    assert ledger_verify_res.status_code == 200
    ledger_body = ledger_verify_res.json()
    assert ledger_body["valid"] is True
    assert ledger_body["checked_blocks"] >= 1
    assert "not externally anchored" in ledger_body["message"].lower()

    audit_verify_res = await client.get("/api/v1/audit/verify-chain", headers=admin_headers)
    assert audit_verify_res.status_code == 200
    audit_body = audit_verify_res.json()
    assert audit_body["valid"] is True
    assert audit_body["checked_entries"] >= 1

    # Isolated chain tamper detection + multi-block link integrity
    iso_engine, IsoSession = await _create_isolated_ledger_session()
    try:
        async with IsoSession() as iso_db:
            r1 = await ledger_service.record_document_hash(
                iso_db, document_id="doc-iso-1", document_hash="1" * 64, case_reference="CAS-ISO1"
            )
            r2 = await ledger_service.record_document_hash(
                iso_db, document_id="doc-iso-2", document_hash="2" * 64, case_reference="CAS-ISO1"
            )
            assert r2.block_index == 2
            assert r2.prev_hash == r1.record_hash

            ok = await ledger_service.verify_chain(iso_db)
            assert ok["valid"] is True
            assert ok["checked_blocks"] == 2

            # Tampering stored document_hash breaks HMAC chain verification
            r1.document_hash = "9" * 64
            await iso_db.commit()
            broken = await ledger_service.verify_chain(iso_db)
            assert broken["valid"] is False
            assert broken["broken_block"] == 1
    finally:
        await iso_engine.dispose()


@pytest.mark.asyncio
async def test_historical_ledger_record_backward_compatibility():
    # 8. Historical record seeded with legacy SENTINEL_INTERNAL_CRYPTO_LEDGER & V1 HMAC validates cleanly
    iso_engine, IsoSession = await _create_isolated_ledger_session()
    try:
        async with IsoSession() as iso_db:
            ts = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
            legacy_doc_hash = "d" * 64
            canonical = _canonical_block_payload(
                block_index=1,
                prev_hash=_GENESIS_HASH,
                timestamp_iso=ts.replace(microsecond=0).isoformat(),
                case_reference="CAS-LEGACY01",
                document_id="doc-legacy-1",
                document_hash=legacy_doc_hash,
            )
            legacy_hmac = crypto_service.compute_chain_hmac(canonical)
            legacy_row = BlockchainRecord(
                block_index=1,
                document_id="doc-legacy-1",
                document_hash=legacy_doc_hash,
                case_reference="CAS-LEGACY01",
                prev_hash=_GENESIS_HASH,
                record_hash=legacy_hmac,
                tx_hash=f"0x{'e' * 64}",
                block_number=1,
                network="SENTINEL_INTERNAL_CRYPTO_LEDGER",
                verification_result="RECORDED",
                integrity_status="VALID",
                timestamp=ts,
            )
            iso_db.add(legacy_row)
            await iso_db.commit()

            # Legacy chain validates cleanly
            v1 = await ledger_service.verify_chain(iso_db)
            assert v1["valid"] is True and v1["checked_blocks"] == 1

            # New record links seamlessly onto historical record hash
            new_row = await ledger_service.record_document_hash(
                iso_db,
                document_id="doc-new-2",
                document_hash="f" * 64,
                case_reference="CAS-NEW02",
            )
            assert new_row.block_index == 2
            assert new_row.prev_hash == legacy_hmac
            v2 = await ledger_service.verify_chain(iso_db)
            assert v2["valid"] is True and v2["checked_blocks"] == 2

            # Hash lookup against historical record returns corrected honest message
            lookup = await ledger_service.verify_hash_integrity(iso_db, legacy_doc_hash)
            assert lookup["status"] == "EXACT_MATCH"
            assert lookup["message"] == EXACT_MATCH_MESSAGE
            assert lookup["record"]["network"] == "SENTINEL_INTERNAL_CRYPTO_LEDGER"
    finally:
        await iso_engine.dispose()
