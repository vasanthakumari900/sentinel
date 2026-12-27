"""Phase C tests: Evidence-Based Trust Assessment Engine, APIs, immutability, RBAC, and audit."""
import importlib.util
import io
import os
import sys
import types

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.dialects import sqlite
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
from app.models.trust_assessment import ImmutableTrustAssessmentError, TrustAssessment  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services.ai.evidence_trust_engine import (  # noqa: E402
    ALL_CATEGORIES,
    CAT_BIOMETRICS,
    CAT_CONSISTENCY,
    CAT_CRYPTO,
    CAT_EXTERNAL,
    CAT_FORENSICS,
    CAT_INTEGRITY,
    CAT_STRUCTURE,
    TRUST_ENGINE_VERSION,
    TRUST_POLICY_VERSION,
    evidence_trust_engine,
)
from app.services.security.audit_service import audit_service  # noqa: E402
from app.services.security.trust_assessment_service import trust_assessment_service  # noqa: E402


FIXED_TS = "2026-12-26T10:00:00+00:00"


def _passport_doc(doc_id="DOC-1"):
    return {"document_id": doc_id, "doc_type": "PASSPORT", "classification": {"classification_state": "PASSPORT"}}


def _aadhaar_doc(doc_id="DOC-1"):
    return {
        "document_id": doc_id,
        "doc_type": "NATIONAL_ID_AADHAAR",
        "classification": {"classification_state": "NATIONAL_ID"},
    }


def _ocr(doc_id="DOC-1", name="AARAV KUMAR", doc_num="A1234567", state="EXECUTED"):
    return {
        "document_id": doc_id,
        "analysis_state": state,
        "ocr_confidence": 92.0,
        "structured_fields": {"name": name, "document_number": doc_num},
    }


def _forensic(doc_id="DOC-1", ela="NO_ELA_ANOMALY_DETECTED", executed=True, orig_modified=False):
    return {
        "document_id": doc_id,
        "ela_anomaly_detected": ela,
        "analysis_executed": executed,
        "preprocessing_meta": {"original_bytes_modified": orig_modified},
    }


# ---------------------------------------------------------------------------
# 1–12. Pure Engine Rules (Determinism, Anti-Inflation, Safeguards, Policy)
# ---------------------------------------------------------------------------

def test_01_policy_weights_sum_to_one_and_no_single_category_dominates():
    meta = evidence_trust_engine.get_policy_metadata()
    assert meta["policy_version"] == TRUST_POLICY_VERSION
    assert meta["engine_version"] == TRUST_ENGINE_VERSION
    assert set(meta["categories"].keys()) == set(ALL_CATEGORIES)
    assert len(meta["categories"]) == 7
    total = sum(v["weight"] for v in meta["categories"].values())
    assert abs(total - 1.0) < 1e-6
    assert max(v["weight"] for v in meta["categories"].values()) <= 0.25
    assert all(v["provisional"] is True for v in meta["categories"].values())


def test_02_deterministic_output_for_identical_inputs():
    kwargs = dict(
        documents=[_aadhaar_doc()],
        ocr_results=[_ocr(doc_num="123456789012")],
        forensics_results=[_forensic()],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    a = evidence_trust_engine.assess_case(**kwargs)
    b = evidence_trust_engine.assess_case(**kwargs)
    assert a == b
    assert a["policy_version"] == TRUST_POLICY_VERSION
    assert a["engine_version"] == TRUST_ENGINE_VERSION


def test_03_missing_evidence_never_counts_as_verified_coverage_or_fraud():
    unknown_doc = {"document_id": "DOC-1", "doc_type": "UNKNOWN", "classification": {"classification_state": "UNKNOWN"}}
    res = evidence_trust_engine.assess_case(
        documents=[unknown_doc],
        ocr_results=[_ocr(state="NOT_CONFIGURED")],
        forensics_results=[_forensic(executed=False, orig_modified=None)],
        integrity_checks={"original_integrity_verified": None},
        assessment_timestamp=FIXED_TS,
    )
    assert res["trust_score"] == 0.0
    assert res["verification_coverage"] == 0.0
    assert res["evidence_completeness"] == 0.0
    assert res["authenticity_verified"] is False
    assert res["score_interpretation"] == "INSUFFICIENT_EVIDENCE"
    assert res["coverage_summary"]["failed_count"] == 0
    assert res["coverage_summary"]["not_available_count"] >= 3
    assert CAT_EXTERNAL in res["coverage_summary"]["missing_categories"]


def test_04_not_applicable_items_do_not_inflate_score_or_coverage():
    unknown_doc = {"document_id": "DOC-1", "doc_type": "UNKNOWN", "classification": {"classification_state": "UNKNOWN"}}
    res = evidence_trust_engine.assess_case(
        documents=[unknown_doc],
        ocr_results=[],
        forensics_results=[],
        qr_mrz_analysis={
            "per_document_mrz": [{"document_id": "DOC-1", "mrz_detected": False, "mrz_required": False}]
        },
        integrity_checks={"original_integrity_verified": None},
        require_selfie=False,
        assessment_timestamp=FIXED_TS,
    )
    bio_cat = res["category_scores"][CAT_BIOMETRICS]
    assert bio_cat["status"] == "NOT_APPLICABLE"
    assert bio_cat["points_earned"] == 0.0
    assert res["coverage_summary"]["not_applicable_count"] >= 2
    assert res["verification_coverage"] == 0.0
    assert res["trust_score"] == 0.0


def test_05_inconclusive_never_counted_as_verified_coverage():
    unknown_doc = {"document_id": "DOC-1", "doc_type": "UNKNOWN", "classification": {"classification_state": "UNKNOWN"}}
    res = evidence_trust_engine.assess_case(
        documents=[unknown_doc],
        ocr_results=[{"document_id": "DOC-1", "analysis_state": "EXECUTED", "structured_fields": {}}],
        forensics_results=[_forensic(ela="ANOMALOUS_TAMPERING_INDICATOR", orig_modified=None)],
        integrity_checks={"original_integrity_verified": None},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_FORENSICS]["status"] == "INCONCLUSIVE"
    assert res["category_scores"][CAT_FORENSICS]["points_earned"] == 0.0
    assert res["verification_coverage"] == 0.0
    assert res["coverage_summary"]["inconclusive_count"] >= 3


def test_06_ocr_only_mrz_mismatch_is_inconclusive_not_failed():
    res = evidence_trust_engine.assess_case(
        documents=[_passport_doc()],
        ocr_results=[_ocr()],
        forensics_results=[_forensic()],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "structure_valid": True,
                    "checksum_valid": False,
                    "mrz_source": "OCR",
                    "independently_verified": False,
                }
            ]
        },
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    mrz_items = [e for e in res["evidence_items"] if e["verification_method"] == "MRZ_VALIDATION_AND_OCR_CONSISTENCY"]
    assert len(mrz_items) == 1
    assert mrz_items[0]["verification_status"] == "INCONCLUSIVE"
    assert res["category_scores"][CAT_CONSISTENCY]["failed_count"] == 0
    assert res["coverage_summary"]["authoritative_failure_detected"] is False


def test_07_missing_csca_and_unanchored_cms_failure_never_fail_crypto():
    missing_csca = evidence_trust_engine.assess_case(
        documents=[_passport_doc()],
        passive_auth_results=[{"document_id": "DOC-1", "status": "CSCA_NOT_CONFIGURED", "trust_chain_established": False}],
        assessment_timestamp=FIXED_TS,
    )
    pa_missing = [e for e in missing_csca["evidence_items"] if e["verification_method"] == "ICAO_EF_SOD_PASSIVE_AUTH"][0]
    assert pa_missing["verification_status"] == "NOT_AVAILABLE"
    assert missing_csca["category_scores"][CAT_CRYPTO]["failed_count"] == 0

    unanchored_fail = evidence_trust_engine.assess_case(
        documents=[_passport_doc()],
        passive_auth_results=[
            {
                "document_id": "DOC-1",
                "status": "INVALID_CMS_SIGNATURE",
                "verified": False,
                "trust_chain_established": False,
            }
        ],
        assessment_timestamp=FIXED_TS,
    )
    pa_unanchored = [e for e in unanchored_fail["evidence_items"] if e["verification_method"] == "ICAO_EF_SOD_PASSIVE_AUTH"][0]
    assert pa_unanchored["verification_status"] == "INCONCLUSIVE"
    assert unanchored_fail["coverage_summary"]["authoritative_failure_detected"] is False


def test_08_anchored_crypto_failure_sets_failed_and_authoritative_flag():
    res = evidence_trust_engine.assess_case(
        documents=[_passport_doc()],
        ocr_results=[_ocr()],
        forensics_results=[_forensic()],
        passive_auth_results=[
            {
                "document_id": "DOC-1",
                "status": "INVALID_CMS_SIGNATURE",
                "verified": False,
                "trust_chain_established": True,
            }
        ],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_CRYPTO]["status"] == "FAILED"
    assert res["category_scores"][CAT_CRYPTO]["points_earned"] == 0.0
    assert res["coverage_summary"]["authoritative_failure_detected"] is True
    assert res["authenticity_verified"] is False
    assert res["score_interpretation"] == "INSUFFICIENT_EVIDENCE"


def test_09_heuristics_cannot_prove_fraud_or_reach_high_evidence_support():
    anomalous = evidence_trust_engine.assess_case(
        documents=[_aadhaar_doc()],
        ocr_results=[_ocr(doc_num="123456789012")],
        forensics_results=[_forensic(ela="ANOMALOUS_TAMPERING_INDICATOR")],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert anomalous["category_scores"][CAT_FORENSICS]["failed_count"] == 0
    assert anomalous["coverage_summary"]["authoritative_failure_detected"] is False

    clean = evidence_trust_engine.assess_case(
        documents=[_aadhaar_doc()],
        ocr_results=[_ocr(doc_num="123456789012")],
        forensics_results=[_forensic(ela="NO_ELA_ANOMALY_DETECTED")],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    # Clean uncalibrated ELA + structural checks alone MUST NOT verify authenticity or hit HIGH_EVIDENCE_SUPPORT
    assert clean["authenticity_verified"] is False
    assert clean["score_interpretation"] != "HIGH_EVIDENCE_SUPPORT"
    # Reliability cap on heuristic ELA (0.40) divided by 3 forensic items = 0.1333 * 10 = 1.33
    assert clean["category_scores"][CAT_FORENSICS]["points_earned"] <= 2.0


def test_10_uncalibrated_biometrics_cannot_establish_identity_and_liveness_honest():
    res = evidence_trust_engine.assess_case(
        documents=[_aadhaar_doc()],
        face_analysis={"match_status": "MATCH", "calibrated": False, "selfie_uploaded": True},
        require_selfie=True,
        assessment_timestamp=FIXED_TS,
    )
    face_ev = [e for e in res["evidence_items"] if e["verification_method"] == "FACE_MATCHING"][0]
    live_ev = [e for e in res["evidence_items"] if e["verification_method"] == "LIVENESS_PAD"][0]
    assert face_ev["verification_status"] == "INCONCLUSIVE"
    assert live_ev["verification_status"] == "NOT_AVAILABLE"
    assert res["category_scores"][CAT_BIOMETRICS]["points_earned"] == 0.0
    assert res["authenticity_verified"] is False


def test_11_duplicate_evidence_never_inflates_score():
    single = evidence_trust_engine.assess_case(
        documents=[_passport_doc("DOC-1")],
        ocr_results=[_ocr("DOC-1")],
        forensics_results=[_forensic("DOC-1")],
        passive_auth_results=[
            {"document_id": "DOC-1", "status": "PASSIVE_AUTHENTICATION_VERIFIED", "verified": True, "trust_chain_established": True}
        ],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    duplicated = evidence_trust_engine.assess_case(
        documents=[_passport_doc("DOC-1"), _passport_doc("DOC-1")],
        ocr_results=[_ocr("DOC-1"), _ocr("DOC-1"), _ocr("DOC-1")],
        forensics_results=[_forensic("DOC-1"), _forensic("DOC-1")],
        passive_auth_results=[
            {"document_id": "DOC-1", "status": "PASSIVE_AUTHENTICATION_VERIFIED", "verified": True, "trust_chain_established": True},
            {"document_id": "DOC-1", "status": "PASSIVE_AUTHENTICATION_VERIFIED", "verified": True, "trust_chain_established": True},
        ],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert duplicated["trust_score"] == single["trust_score"]
    assert duplicated["verification_coverage"] == single["verification_coverage"]
    assert len(duplicated["evidence_items"]) == len(single["evidence_items"])


def test_12_category_points_sum_equals_trust_score_and_explanations_match():
    res = evidence_trust_engine.assess_case(
        documents=[_passport_doc("DOC-1")],
        ocr_results=[_ocr("DOC-1")],
        forensics_results=[_forensic("DOC-1")],
        qr_mrz_analysis={
            "per_document_mrz": [
                {
                    "document_id": "DOC-1",
                    "mrz_detected": True,
                    "mrz_required": True,
                    "structure_valid": True,
                    "checksum_valid": True,
                    "ocr_consistency_status": "CONSISTENT",
                }
            ]
        },
        passive_auth_results=[
            {"document_id": "DOC-1", "status": "PASSIVE_AUTHENTICATION_VERIFIED", "verified": True, "trust_chain_established": True}
        ],
        external_verification_results=[
            {
                "status": "VERIFIED",
                "authoritative": True,
                "response_integrity_verified": True,
                "source_identity": "test-issuer",
                "reference": "EXT-1",
            }
        ],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    summed = round(sum(c["points_earned"] for c in res["category_scores"].values()), 1)
    assert abs(res["trust_score"] - summed) <= 0.1
    assert res["authenticity_verified"] is True
    for cat_data in res["category_scores"].values():
        assert str(cat_data["points_earned"]) in cat_data["explanation"] or f"{cat_data['points_earned']:.1f}" in cat_data["explanation"]
        assert cat_data["explanation"]
        assert cat_data["what_remains_unverified"]


def test_13_consent_withdrawal_excludes_biometrics_and_redacts_pii():
    res = evidence_trust_engine.assess_case(
        documents=[_aadhaar_doc()],
        ocr_results=[_ocr(name="AARAV KUMAR", doc_num="1234 5678 9012")],
        face_analysis={"match_status": "MATCH", "calibrated": True, "similarity_score": 0.99, "selfie_uploaded": True},
        external_verification_results=[
            {"status": "NOT_AVAILABLE", "reason": "Called C:\\secret\\id_file.png for aadhaar 1234 5678 9012"}
        ],
        consent_status="WITHDRAWN",
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_BIOMETRICS]["status"] == "NOT_APPLICABLE"
    assert res["category_scores"][CAT_BIOMETRICS]["points_earned"] == 0.0
    serialized_str = str(res)
    assert "0.99" not in serialized_str
    assert "1234 5678 9012" not in serialized_str
    assert "C:\\secret" not in serialized_str


def test_14_alembic_0001_to_0004_upgrade_and_downgrade_preserve_schema():
    mig_dir = os.path.join(BACKEND_DIR, "alembic", "versions")
    mig_files = sorted(f for f in os.listdir(mig_dir) if f.endswith(".py"))
    assert "0004_phase_c_trust_assessments.py" in mig_files

    meta = sa.MetaData()
    dropped_tables = []
    dropped_indexes = []
    fake_alembic = types.ModuleType("alembic")

    class _FakeBatchOp:
        @staticmethod
        def drop_constraint(*args, **kwargs):
            return None

        @staticmethod
        def create_check_constraint(*args, **kwargs):
            return None

    class _FakeBatchCtx:
        def __enter__(self):
            return _FakeBatchOp

        def __exit__(self, *args):
            return False

    class _FakeOp:
        @staticmethod
        def create_table(name, *args):
            return sa.Table(name, meta, *args)

        @staticmethod
        def create_index(iname, tname, cols, unique=False):
            return sa.Index(iname, *[meta.tables[tname].c[c] for c in cols], unique=unique)

        @staticmethod
        def add_column(tname, col):
            meta.tables[tname].append_column(col)
            return col

        @staticmethod
        def batch_alter_table(*args, **kwargs):
            return _FakeBatchCtx()

        @staticmethod
        def drop_index(iname, table_name=None):
            dropped_indexes.append((table_name, iname))

        @staticmethod
        def drop_table(tname):
            dropped_tables.append(tname)

        @staticmethod
        def drop_column(*args, **kwargs):
            return None

        @staticmethod
        def get_bind():
            return types.SimpleNamespace(dialect=sqlite.dialect())

        @staticmethod
        def execute(*args, **kwargs):
            return None

    fake_alembic.op = _FakeOp
    prev = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    loaded_by_name = {}
    try:
        for fname in mig_files:
            spec = importlib.util.spec_from_file_location(f"mig_c_{fname[:-3]}", os.path.join(mig_dir, fname))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.upgrade()
            loaded_by_name[fname] = mod

        assert set(meta.tables.keys()) == set(Base.metadata.tables.keys())
        ta_cols = {c.name for c in meta.tables["trust_assessments"].columns}
        orm_cols = {c.name for c in Base.metadata.tables["trust_assessments"].columns}
        assert ta_cols == orm_cols
        assert "case_decisions" in meta.tables

        for fname in ("0005_phase_d_immutability_and_pages.py", "0004_phase_c_trust_assessments.py"):
            if fname in loaded_by_name:
                loaded_by_name[fname].downgrade()
        assert dropped_tables == ["trust_assessments"]
        assert len(dropped_indexes) == 5
        assert all(tname == "trust_assessments" for tname, _ in dropped_indexes)
    finally:
        if prev is not None:
            sys.modules["alembic"] = prev
        else:
            sys.modules.pop("alembic", None)


# ---------------------------------------------------------------------------
# 15–20. Full API, Immutability, History, Human Adjudication, RBAC & Audit
# ---------------------------------------------------------------------------

def _make_sample_png() -> bytes:
    canvas = np.full((600, 900, 3), 245, dtype=np.uint8)
    cv2.rectangle(canvas, (30, 30), (870, 570), (20, 40, 80), 4)
    cv2.putText(canvas, "INCOME TAX DEPARTMENT", (120, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 2)
    cv2.putText(canvas, "PERMANENT ACCOUNT NUMBER", (120, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (10, 10, 10), 2)
    cv2.putText(canvas, "ABCDE1234F", (120, 290), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (10, 10, 10), 3)
    ok, buf = cv2.imencode(".png", canvas)
    assert ok
    return buf.tobytes()


@pytest_asyncio.fixture
async def phase_c_env(tmp_path, monkeypatch):
    storage_root = tmp_path / "storage"
    derived_root = tmp_path / "derived"
    reports_root = tmp_path / "reports"
    storage_root.mkdir()
    derived_root.mkdir()
    reports_root.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_root))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(derived_root))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(reports_root))

    db_path = tmp_path / "phase_c_test.sqlite"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}", future=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    users = {}
    async with session_factory() as db:
        for key, email, role, name in (
            ("admin", "admin-c@sentinel.local", UserRole.ADMINISTRATOR.value, "Admin C"),
            ("inv", "inv-c@sentinel.local", UserRole.INVESTIGATOR.value, "Investigator C"),
            ("officer", "off-c@sentinel.local", UserRole.VERIFICATION_OFFICER.value, "Officer C"),
        ):
            u = User(
                name=name,
                email=email,
                password_hash=get_password_hash("StrongTestPass#2026"),
                role=role,
                is_active=True,
                must_change_password=False,
            )
            db.add(u)
            await db.flush()
            users[key] = {"id": u.id, "email": email, "role": role, "token": create_access_token(subject=u.id, role=role)}
        await db.commit()

    prev_override = app.dependency_overrides.get(get_db)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield {"client": client, "session_factory": session_factory, "users": users}
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


def _hdr(user_info: dict) -> dict:
    return {"Authorization": f"Bearer {user_info['token']}"}


@pytest.mark.asyncio
async def test_15_to_20_full_lifecycle_immutability_rbac_adjudication_fallback_and_audit(phase_c_env, monkeypatch):
    client: AsyncClient = phase_c_env["client"]
    sf = phase_c_env["session_factory"]
    users = phase_c_env["users"]

    # Policy endpoint requires auth
    assert (await client.get("/api/v1/trust-assessment/policy")).status_code == 401
    pol = await client.get("/api/v1/trust-assessment/policy", headers=_hdr(users["inv"]))
    assert pol.status_code == 200
    assert pol.json()["policy_version"] == TRUST_POLICY_VERSION

    # Create case & upload synthetic doc
    create_resp = await client.post(
        "/api/v1/cases",
        json={"title": "Phase C Lifecycle Test", "biometric_consent_granted": False},
        headers=_hdr(users["inv"]),
    )
    assert create_resp.status_code in (200, 201)
    case_id = create_resp.json()["case_id"]

    up_resp = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("pan_fixture.png", io.BytesIO(_make_sample_png()), "image/png")},
        data={"case_id": case_id, "doc_type": "UNKNOWN"},
        headers=_hdr(users["inv"]),
    )
    assert up_resp.status_code in (200, 201)

    # First screening generates TrustAssessment v1 + TRUST_ASSESSMENT_GENERATED audit
    scr1 = await client.post(f"/api/v1/screening/process/{case_id}", headers=_hdr(users["inv"]))
    assert scr1.status_code == 200

    ta1_resp = await client.get(f"/api/v1/cases/{case_id}/trust-assessment", headers=_hdr(users["inv"]))
    assert ta1_resp.status_code == 200
    ta1 = ta1_resp.json()
    assert ta1["version_number"] == 1
    assert ta1["policy_version"] == TRUST_POLICY_VERSION
    assert ta1["engine_version"] == TRUST_ENGINE_VERSION
    assert ta1["authenticity_verified"] is False
    assert set(ta1["category_scores"].keys()) == set(ALL_CATEGORIES)

    ev_resp = await client.get(f"/api/v1/cases/{case_id}/trust-assessment/evidence", headers=_hdr(users["inv"]))
    assert ev_resp.status_code == 200
    assert ev_resp.json()["assessment_id"] == ta1["id"]
    assert len(ev_resp.json()["evidence_items"]) >= 4

    # RBAC isolation: unassigned officer gets 403 on all trust assessment case routes
    for path in (
        f"/api/v1/cases/{case_id}/trust-assessment",
        f"/api/v1/cases/{case_id}/trust-assessment/history",
        f"/api/v1/cases/{case_id}/trust-assessment/evidence",
    ):
        assert (await client.get(path, headers=_hdr(users["officer"]))).status_code == 403

    # Human review / adjudication NEVER alters immutable automated TrustAssessment
    rev = await client.post(
        f"/api/v1/cases/{case_id}/decision/review",
        json={"comment": "Human review note must leave Phase C automated assessment untouched."},
        headers=_hdr(users["inv"]),
    )
    assert rev.status_code == 201
    ta_after_review = (
        await client.get(f"/api/v1/cases/{case_id}/trust-assessment", headers=_hdr(users["admin"]))
    ).json()
    assert ta_after_review["id"] == ta1["id"]
    assert ta_after_review["trust_score"] == ta1["trust_score"]

    # Second screening appends v2 and preserves v1 verbatim (TRUST_ASSESSMENT_RECALCULATED)
    scr2 = await client.post(f"/api/v1/screening/process/{case_id}", headers=_hdr(users["inv"]))
    assert scr2.status_code == 200
    hist_resp = await client.get(f"/api/v1/cases/{case_id}/trust-assessment/history", headers=_hdr(users["admin"]))
    assert hist_resp.status_code == 200
    hist = hist_resp.json()
    assert len(hist) == 2
    assert [h["version_number"] for h in hist] == [2, 1]
    assert hist[0]["previous_assessment_id"] == ta1["id"]
    assert hist[1]["id"] == ta1["id"]
    assert hist[1]["trust_score"] == ta1["trust_score"]

    # ORM immutability enforcement
    async with sf() as db:
        row = (
            await db.execute(select(TrustAssessment).where(TrustAssessment.id == ta1["id"]))
        ).scalars().first()
        row.trust_score = 99.0
        with pytest.raises(ImmutableTrustAssessmentError):
            await db.flush()
        await db.rollback()

    async with sf() as db:
        row = (
            await db.execute(select(TrustAssessment).where(TrustAssessment.id == ta1["id"]))
        ).scalars().first()
        await db.delete(row)
        with pytest.raises(ImmutableTrustAssessmentError):
            await db.flush()
        await db.rollback()

    # Engine failure fallback logs TRUST_ASSESSMENT_FAILED and never fabricates HIGH_EVIDENCE_SUPPORT
    def _boom(**kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(type(evidence_trust_engine), "assess_case", classmethod(lambda cls, **kw: _boom(**kw)))
    async with sf() as db:
        from app.models.case import ScreeningCase

        case_row = (
            await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
        ).scalars().first()
        fallback = await trust_assessment_service.record_trust_assessment(
            db,
            case=case_row,
            assessment_inputs={"documents": []},
            actor_id=users["admin"]["id"],
            actor_name="Admin C",
            actor_role=UserRole.ADMINISTRATOR.value,
        )
        await db.commit()
        assert fallback.trust_score is None
        assert fallback.score_interpretation == "INSUFFICIENT_EVIDENCE"
        assert fallback.authenticity_verified is False

    # Audit events present and HMAC audit chain 100% valid
    async with sf() as db:
        actions = {
            r[0]
            for r in (
                await db.execute(select(AuditLog.action).where(AuditLog.resource == case_id))
            ).all()
        }
        assert "TRUST_ASSESSMENT_GENERATED" in actions
        assert "TRUST_ASSESSMENT_RECALCULATED" in actions
        assert "TRUST_ASSESSMENT_ACCESSED" in actions
        assert "TRUST_ASSESSMENT_FAILED" in actions
        chain_check = await audit_service.verify_audit_chain(db)
        assert chain_check["valid"] is True
