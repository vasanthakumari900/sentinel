"""Phase B + B.1 tests: explainable decisions, MRZ/crypto safeguards, dual-control & audit."""
import io
import os
import sys

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["ENVIRONMENT"] = "test"
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.decision import CaseDecision, ImmutableDecisionError  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services.ai.decision_engine import POLICY_VERSION, decision_engine  # noqa: E402
from app.services.security.audit_service import audit_service  # noqa: E402


def _base_ocr(doc_id="DOC-1", *, name="AARAV KUMAR", doc_num="ABCDE1234F", conf=95.0, state="EXECUTED"):
    return {
        "document_id": doc_id,
        "analysis_state": state,
        "ocr_confidence": conf,
        "structured_fields": {"name": name, "document_number": doc_num},
    }


def _base_forensic(doc_id="DOC-1", *, ela="NO_ELA_ANOMALY_DETECTED", quality="GOOD"):
    return {
        "document_id": doc_id,
        "ela_anomaly_detected": ela,
        "analysis_executed": True,
        "quality_meta": {"quality_status": quality},
    }


def _passport_doc(doc_id="DOC-1"):
    return {"document_id": doc_id, "doc_type": "PASSPORT", "classification": {"classification_state": "PASSPORT"}}


def _national_id_doc(doc_id="DOC-1"):
    return {"document_id": doc_id, "doc_type": "NATIONAL_ID_AADHAAR", "classification": {"classification_state": "NATIONAL_ID"}}


# ---------------------------------------------------------------------------
# 1. Deterministic Decision Engine Policy, MRZ & Crypto Safeguards
# ---------------------------------------------------------------------------

def test_01_sufficient_verified_evidence_produces_pass():
    passport_res = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "mrz_format": "TD3",
                    "structure_valid": True,
                    "checksum_valid": True,
                    "ocr_consistency_status": "CONSISTENT",
                }
            ]
        },
        passive_auth_results=[
            {
                "document_id": "DOC-1",
                "status": "PASSIVE_AUTHENTICATION_VERIFIED",
                "verified": True,
                "trust_chain_established": True,
            }
        ],
        integrity_checks={"original_integrity_verified": True},
        decision_timestamp="2026-12-26T00:00:00+00:00",
    )
    assert passport_res["decision"] == "PASS"
    assert passport_res["decision_code"] == "DEC_PASS_VERIFIED_EVIDENCE"
    assert passport_res["policy_version"] == POLICY_VERSION
    assert passport_res["evidence_summary"]["pass_guarantees_authenticity"] is False
    assert passport_res["evidence_summary"]["human_generated"] is False
    assert any(r["rule_id"] == "PASS-001" and r["outcome"] == "SATISFIED" for r in passport_res["rule_results"])

    nid_res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr(doc_num="123456789012")],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_qr": [
                {
                    "document_id": "DOC-1",
                    "consistency_status": "CONSISTENT",
                    "cryptographic_verification": "VERIFIED",
                    "signing_key_verified": True,
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
        decision_timestamp="2026-12-26T00:00:00+00:00",
    )
    assert nid_res["decision"] == "PASS"
    assert nid_res["confidence_level"] == "HIGH"


def test_02_unknown_classification_produces_review():
    res = decision_engine.evaluate_case_decision(
        documents=[{"document_id": "DOC-1", "doc_type": "UNKNOWN / REQUIRES REVIEW", "classification": {"classification_state": "UNKNOWN"}}],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert any(m["rule_id"] == "REV-001" for m in res["mandatory_review_reasons"])


def test_03_non_id_unsupported_produces_review():
    res = decision_engine.evaluate_case_decision(
        documents=[{"document_id": "DOC-1", "doc_type": "UNKNOWN / REQUIRES REVIEW", "classification": {"classification_state": "NON_ID_UNSUPPORTED"}}],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert res["decision_code"] == "DEC_REVIEW_UNSUPPORTED_OR_UNKNOWN_DOCUMENT"


def test_04_missing_evidence_produces_review():
    res = decision_engine.evaluate_case_decision(documents=[])
    assert res["decision"] == "REVIEW"
    assert len(res["missing_evidence"]) >= 1
    assert len(res["negative_evidence"]) == 0


def test_05_unavailable_verification_service_produces_review():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr(state="NOT_CONFIGURED", conf=None)],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert any(m["rule_id"] == "REV-002" for m in res["mandatory_review_reasons"])


def test_06_inconclusive_biometric_evidence_produces_review():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        face_analysis={"match_status": "POSSIBLE_MATCH", "calibrated": False},
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert any(m["rule_id"] == "REV-006" for m in res["mandatory_review_reasons"])


def test_07_unavailable_passive_auth_produces_review():
    res = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "mrz_format": "TD3",
                    "structure_valid": True,
                    "checksum_valid": True,
                    "ocr_consistency_status": "CONSISTENT",
                }
            ]
        },
        passive_auth_results=[{"document_id": "DOC-1", "status": "UNTRUSTED_CSCA", "verified": False, "trust_chain_established": False}],
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert any(m["rule_id"] == "REV-004" for m in res["mandatory_review_reasons"])


def test_08_crypto_failure_requires_established_trust_chain_and_distinguishes_internal_sha256():
    # Unanchored INVALID_CMS_SIGNATURE without trust_chain_established MUST route to REVIEW
    unanchored = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        passive_auth_results=[
            {
                "document_id": "DOC-1",
                "status": "INVALID_CMS_SIGNATURE",
                "verified": False,
                "trust_chain_established": False,
            }
        ],
        integrity_checks={"original_integrity_verified": True},
    )
    assert unanchored["decision"] == "REVIEW"
    assert any(e["reason_code"] == "PA_UNTRUSTED_CHAIN_INCONCLUSIVE" for e in unanchored["evidence_items"])

    # Anchored external cryptographic failure triggers FAIL-006 (distinct from internal SHA-256 FAIL-001)
    anchored = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        passive_auth_results=[
            {
                "document_id": "DOC-1",
                "status": "DATA_GROUP_HASH_MISMATCH",
                "verified": False,
                "trust_chain_established": True,
            }
        ],
        integrity_checks={"original_integrity_verified": True},
    )
    assert anchored["decision"] == "FAIL"
    assert anchored["decision_code"] == "DEC_FAIL_EXTERNAL_CRYPTO_AUTH_FAILURE"

    # Unverified QR signing key invalid signature MUST route to REVIEW
    qr_untrusted = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_qr": [
                {
                    "document_id": "DOC-1",
                    "consistency_status": "CONSISTENT",
                    "cryptographic_verification": "SIGNATURE_INVALID",
                    "signing_key_verified": False,
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
    )
    assert qr_untrusted["decision"] == "REVIEW"
    assert any(e["reason_code"] == "QR_SIGNING_KEY_UNVERIFIED" for e in qr_untrusted["evidence_items"])

    # Verified QR signing key invalid signature triggers FAIL-002
    qr_trusted_fail = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_qr": [
                {
                    "document_id": "DOC-1",
                    "consistency_status": "CONSISTENT",
                    "cryptographic_verification": "SIGNATURE_INVALID",
                    "signing_key_verified": True,
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
    )
    assert qr_trusted_fail["decision"] == "FAIL"
    assert qr_trusted_fail["decision_code"] == "DEC_FAIL_QR_CRYPTO_SIGNATURE_INVALID"


def test_08b_mrz_ocr_mismatch_is_review_and_only_independent_mrz_triggers_fail_004():
    # OCR-extracted MRZ check-digit failure MUST NOT produce FAIL
    ocr_mrz = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "mrz_format": "TD3",
                    "structure_valid": True,
                    "checksum_valid": False,
                    "mrz_source": "OCR",
                    "independently_verified": False,
                    "ocr_consistency_status": "MISMATCH",
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
    )
    assert ocr_mrz["decision"] == "REVIEW"
    assert any(e["reason_code"] == "MRZ_OCR_CHECKDIGIT_UNVERIFIED" for e in ocr_mrz["evidence_items"])

    # Independently verified EF.DG1 MRZ check-digit failure DOES trigger FAIL-004
    ind_mrz = decision_engine.evaluate_case_decision(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(doc_num="A1234567")],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "mrz_format": "TD3",
                    "structure_valid": True,
                    "checksum_valid": False,
                    "mrz_source": "EF_DG1",
                    "independently_verified": True,
                    "ocr_consistency_status": "MISMATCH",
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
    )
    assert ind_mrz["decision"] == "FAIL"
    assert ind_mrz["decision_code"] == "DEC_FAIL_MRZ_CONCL_CHECKDIGIT_FAILURE"


def test_09_internal_file_integrity_failure_produces_distinct_fail_001():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        integrity_checks={
            "original_integrity_verified": False,
            "confirmed_tampering": True,
            "document_id": "DOC-1",
        },
    )
    assert res["decision"] == "FAIL"
    assert res["decision_code"] == "DEC_FAIL_INTERNAL_FILE_INTEGRITY_MISMATCH"
    assert res["confidence_level"] == "HIGH"


def test_10_conflicting_evidence_safe_vs_authoritative():
    ocr_conflict = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc("DOC-1"), _national_id_doc("DOC-2")],
        ocr_results=[_base_ocr("DOC-1"), _base_ocr("DOC-2")],
        forensics_results=[_base_forensic("DOC-1"), _base_forensic("DOC-2")],
        cross_doc_analysis={"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["DOB differs"]},
        integrity_checks={"original_integrity_verified": True},
    )
    assert ocr_conflict["decision"] == "REVIEW"
    assert len(ocr_conflict["conflicting_evidence"]) >= 1

    auth_conflict = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True, "authoritative_contradiction": True},
    )
    assert auth_conflict["decision"] == "FAIL"
    assert auth_conflict["decision_code"] == "DEC_FAIL_AUTHORITATIVE_ID_CONTRADICTION"


def test_11_low_ocr_confidence_never_produces_fail():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr(conf=18.5)],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"


def test_12_heuristic_image_anomalies_never_produce_fail():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic(ela="ANOMALOUS_TAMPERING_INDICATOR")],
        synthetic_analysis={"synthetic_risk": "HIGH_SYNTHETIC_RISK"},
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert any(m["rule_id"] == "REV-008" for m in res["mandatory_review_reasons"])


def test_13_missing_qr_data_never_produces_fail():
    res = decision_engine.evaluate_case_decision(
        documents=[_national_id_doc()],
        ocr_results=[_base_ocr()],
        forensics_results=[_base_forensic()],
        qr_mrz_analysis={"per_document_qr": [{"document_id": "DOC-1", "consistency_status": "NOT_PRESENT", "qr_required": False}]},
        integrity_checks={"original_integrity_verified": True},
    )
    assert res["decision"] == "REVIEW"
    assert len(res["negative_evidence"]) == 0


def test_14_and_15_reproducible_and_fail_safe_and_no_pii_leak(monkeypatch):
    kwargs = dict(
        documents=[_passport_doc()],
        ocr_results=[_base_ocr(name="CONFIDENTIAL CITIZEN", doc_num="9876 5432 1098")],
        forensics_results=[_base_forensic()],
        integrity_checks={"original_integrity_verified": True, "details": "Contact test@example.com at 9876 5432 1098"},
        decision_timestamp="2026-12-26T00:00:00+00:00",
    )
    out1 = decision_engine.evaluate_case_decision(**kwargs)
    out2 = decision_engine.evaluate_case_decision(**kwargs)
    assert out1 == out2

    blob = str(out1)
    assert "9876 5432 1098" not in blob
    assert "test@example.com" not in blob
    assert "CONFIDENTIAL CITIZEN" not in blob

    def _boom(**_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(type(decision_engine), "evaluate_case_decision", classmethod(lambda cls, **_kw: _boom()))
    safe_out = decision_engine.evaluate_case_decision_safe(**kwargs)
    assert safe_out["decision"] == "REVIEW"
    assert safe_out["decision_code"] == "DEC_REVIEW_ENGINE_ERROR"


# ---------------------------------------------------------------------------
# 2. API Lifecycle: Review, Dual-Control Adjudication, Override, Audit & Chain
# ---------------------------------------------------------------------------

def _make_sample_png() -> bytes:
    img = np.full((500, 800, 3), 240, dtype=np.uint8)
    cv2.putText(img, "SECONDARY SCHOOL 10TH MARKSHEET", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    cv2.putText(img, "MARKS OBTAINED 90 MAX 100", (40, 220), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest_asyncio.fixture
async def phase_b_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage" / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "storage" / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "storage" / "reports"))
    db_file = tmp_path / "phase_b_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_db():
        async with session_factory() as session:
            yield session

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    try:
        async with session_factory() as db:
            admin1 = User(
                name="Phase B Admin One",
                email="phaseb.admin1@sentinel.gov.in",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.ADMINISTRATOR.value,
                is_active=True,
                token_version=1,
            )
            admin2 = User(
                name="Phase B Admin Two",
                email="phaseb.admin2@sentinel.gov.in",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.ADMINISTRATOR.value,
                is_active=True,
                token_version=1,
            )
            inv = User(
                name="Phase B Investigator",
                email="phaseb.inv@sentinel.gov.in",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.INVESTIGATOR.value,
                is_active=True,
                token_version=1,
            )
            outsider = User(
                name="Phase B Outsider",
                email="phaseb.other@sentinel.gov.in",
                password_hash=get_password_hash("StrongTestPass!2026"),
                role=UserRole.VERIFICATION_OFFICER.value,
                is_active=True,
                token_version=1,
            )
            db.add_all([admin1, admin2, inv, outsider])
            await db.commit()
            for u in (admin1, admin2, inv, outsider):
                await db.refresh(u)
            yield {
                "session_factory": session_factory,
                "admin1_headers": {"Authorization": f"Bearer {create_access_token(admin1.id, admin1.role, 1)}"},
                "admin2_headers": {"Authorization": f"Bearer {create_access_token(admin2.id, admin2.role, 1)}"},
                "inv_headers": {"Authorization": f"Bearer {create_access_token(inv.id, inv.role, 1)}"},
                "outsider_headers": {"Authorization": f"Bearer {create_access_token(outsider.id, outsider.role, 1)}"},
            }
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_api_decision_lifecycle_dual_control_adjudication_override_and_audit(phase_b_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        c_res = await client.post("/api/v1/cases", json={"title": "Phase B.1 Lifecycle Test"}, headers=phase_b_env["inv_headers"])
        assert c_res.status_code == 200
        case_id = c_res.json()["case_id"]

        u_res = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("doc.png", io.BytesIO(_make_sample_png()), "image/png")},
            headers=phase_b_env["inv_headers"],
        )
        assert u_res.status_code == 200

        p_res = await client.post(f"/api/v1/screening/process/{case_id}", headers=phase_b_env["inv_headers"])
        assert p_res.status_code == 200

        # v1 automated REVIEW
        dec = (await client.get(f"/api/v1/cases/{case_id}/decision", headers=phase_b_env["inv_headers"])).json()
        assert dec["decision"] == "REVIEW"
        assert dec["version_number"] == 1
        assert dec["decision_type"] == "AUTOMATED"
        assert dec["human_generated"] is False
        assert dec["is_cryptographic_verification"] is False
        ev_id = dec["evidence_items"][0]["evidence_id"]

        # RBAC blocks unauthorized read & override
        assert (await client.get(f"/api/v1/cases/{case_id}/decision", headers=phase_b_env["outsider_headers"])).status_code == 403
        assert (
            await client.post(
                f"/api/v1/cases/{case_id}/decision/override",
                json={"new_decision": "PASS", "reason": "Investigator override forbidden"},
                headers=phase_b_env["inv_headers"],
            )
        ).status_code == 403

        # v2 human review comment preserves active REVIEW
        rev = await client.post(
            f"/api/v1/cases/{case_id}/decision/review",
            json={"comment": "Physical review awaits supported ID."},
            headers=phase_b_env["inv_headers"],
        )
        assert rev.status_code == 201
        assert rev.json()["decision_type"] == "HUMAN_REVIEW"
        assert rev.json()["human_generated"] is True
        assert rev.json()["is_cryptographic_verification"] is False

        # FAIL adjudication requires evidence refs & meaningful reason
        no_refs = await client.post(
            f"/api/v1/cases/{case_id}/decision/adjudicate",
            json={"decision": "FAIL", "reason": "Confirmed counterfeit physical document outside pipeline."},
            headers=phase_b_env["admin1_headers"],
        )
        assert no_refs.status_code == 422

        bad_ref = await client.post(
            f"/api/v1/cases/{case_id}/decision/adjudicate",
            json={
                "decision": "FAIL",
                "reason": "Confirmed counterfeit physical document outside pipeline.",
                "evidence_refs": ["NONEXISTENT-999"],
            },
            headers=phase_b_env["admin1_headers"],
        )
        assert bad_ref.status_code == 422

        # v3 pending FAIL adjudication proposed by admin1 (MUST NOT become active yet!)
        prop = await client.post(
            f"/api/v1/cases/{case_id}/decision/adjudicate",
            json={
                "decision": "FAIL",
                "reason": "Physical document seal failed forensic desk inspection.",
                "evidence_refs": [ev_id, "EXT:desk-report-42"],
            },
            headers=phase_b_env["admin1_headers"],
        )
        assert prop.status_code == 201
        prop_id = prop.json()["id"]
        assert prop.json()["approval_status"] == "PENDING_SECOND_REVIEW"
        assert prop.json()["human_generated"] is True
        assert prop.json()["is_cryptographic_verification"] is False

        # Active decision stays REVIEW with pending_adjudication attached
        mid = (await client.get(f"/api/v1/cases/{case_id}/decision", headers=phase_b_env["admin1_headers"])).json()
        assert mid["decision"] == "REVIEW"
        assert mid["pending_adjudication"]["id"] == prop_id

        # Self-confirmation by admin1 MUST be rejected with 403
        self_conf = await client.post(
            f"/api/v1/cases/{case_id}/decision/adjudicate/{prop_id}/confirm",
            json={"approved": True, "comment": "Attempting self confirmation."},
            headers=phase_b_env["admin1_headers"],
        )
        assert self_conf.status_code == 403

        # v4 second distinct administrator (admin2) confirms FAIL adjudication
        conf = await client.post(
            f"/api/v1/cases/{case_id}/decision/adjudicate/{prop_id}/confirm",
            json={"approved": True, "comment": "Concur with desk inspection findings."},
            headers=phase_b_env["admin2_headers"],
        )
        assert conf.status_code == 201
        assert conf.json()["decision"] == "FAIL"
        assert conf.json()["approval_status"] == "APPROVED"
        assert conf.json()["second_reviewer_id"] is not None
        assert conf.json()["human_generated"] is True
        assert conf.json()["is_cryptographic_verification"] is False

        # Admin override to FAIL without evidence_refs fails closed (422)
        ovr_no_refs = await client.post(
            f"/api/v1/cases/{case_id}/decision/override",
            json={"new_decision": "FAIL", "reason": "Admin override missing refs should fail closed."},
            headers=phase_b_env["admin1_headers"],
        )
        assert ovr_no_refs.status_code == 422

        # v5 admin override back to REVIEW preserves full history
        ovr_ok = await client.post(
            f"/api/v1/cases/{case_id}/decision/override",
            json={
                "new_decision": "REVIEW",
                "reason": "Reopened case pending additional certified issuer letter.",
                "evidence_refs": [ev_id],
            },
            headers=phase_b_env["admin1_headers"],
        )
        assert ovr_ok.status_code == 201
        assert ovr_ok.json()["previous_decision"] == "FAIL"
        assert ovr_ok.json()["decision"] == "REVIEW"

        hist = (await client.get(f"/api/v1/cases/{case_id}/decision/history", headers=phase_b_env["admin1_headers"])).json()
        assert [h["version_number"] for h in hist] == [5, 4, 3, 2, 1]
        assert hist[-1]["decision_type"] == "AUTOMATED"
        assert hist[-1]["decision"] == "REVIEW"
        assert hist[-1]["human_generated"] is False

    # Audit log completeness, chain integrity, and ORM immutability
    async with phase_b_env["session_factory"]() as db:
        actions = [
            row[0]
            for row in (
                await db.execute(select(AuditLog.action).where(AuditLog.resource == case_id))
            ).all()
        ]
        for expected_action in (
            "DECISION_RECORDED",
            "DECISION_HUMAN_REVIEWED",
            "DECISION_ADJUDICATION_PENDING_SECOND_REVIEW",
            "DECISION_ADJUDICATION_SELF_APPROVAL_REJECTED",
            "DECISION_ADJUDICATION_CONFIRMED",
            "DECISION_HUMAN_OVERRIDDEN",
        ):
            assert expected_action in actions

        chain_check = await audit_service.verify_audit_chain(db)
        assert chain_check["valid"] is True

        rec = (await db.execute(select(CaseDecision).where(CaseDecision.case_id == case_id))).scalars().first()
        assert rec is not None
        rec.decision = "PASS"
        with pytest.raises(ImmutableDecisionError):
            await db.flush()
        await db.rollback()
