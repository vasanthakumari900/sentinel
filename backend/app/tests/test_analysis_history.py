import io
import secrets
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.case import ScreeningCase
from app.models.document import Document
from app.services.security.analysis_history_service import (
    build_evidence_fingerprint,
    case_has_prior_assessment,
    compare_evidence_manifests,
    evaluate_downgrade_block,
    risk_rank,
    strongest_assessment,
)

import app.api.v1.screening as screening_module
import app.services.security.consent_service as consent_module


def _make_sample_png_bytes(label: str) -> bytes:
    img = np.ones((220, 360, 3), dtype=np.uint8) * 245
    cv2.putText(img, label, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _doc(document_id: str, digest: str, doc_type: str = "SUPPORTING_DOCUMENT", is_deleted: bool = False):
    return {
        "document_id": document_id,
        "sha256_hash": digest,
        "doc_type": doc_type,
        "is_deleted": is_deleted,
    }


def test_evidence_manifest_tracks_identity_without_biometric_identifiers():
    doc_a = _doc("doc-a", "a" * 64)
    doc_b = _doc("doc-b", "b" * 64)
    selfie = _doc("selfie-secret-id", "c" * 64, "LIVE_SELFIE")

    fingerprint, manifest, doc_ids, count = build_evidence_fingerprint([doc_b, selfie, doc_a])
    reordered_fingerprint, reordered_manifest, _, _ = build_evidence_fingerprint([doc_a, doc_b])

    assert fingerprint == reordered_fingerprint
    assert manifest == reordered_manifest
    assert doc_ids == ["doc-a", "doc-b"]
    assert count == 2
    assert "selfie-secret-id" not in str(manifest)
    assert ("c" * 64) not in str(manifest)

    removed = compare_evidence_manifests(manifest, [doc_a])
    assert removed["removed"] == ["doc-b"]

    replacement_fingerprint, replacement, _, _ = build_evidence_fingerprint(
        [doc_a, _doc("doc-c", "d" * 64)]
    )
    assert replacement_fingerprint != fingerprint
    replacement_diff = compare_evidence_manifests(manifest, replacement)
    assert replacement_diff["added"] == ["doc-c"]
    assert replacement_diff["removed"] == ["doc-b"]

    _, added_manifest, _, _ = build_evidence_fingerprint([doc_a, doc_b, _doc("doc-c", "c" * 64)])
    added_diff = compare_evidence_manifests(manifest, added_manifest)
    assert added_diff["added"] == ["doc-c"]
    assert added_diff["removed"] == []

    changed_hash = [_doc("doc-a", "e" * 64), doc_b]
    _, changed_manifest, _, _ = build_evidence_fingerprint(changed_hash)
    changed_diff = compare_evidence_manifests(manifest, changed_manifest)
    assert changed_diff["changed"] == ["doc-a"]

    face_bearing_docs = [
        _doc("primary-id-secret", "f" * 64, "PRIMARY_IDENTITY"),
        _doc("passport-secret", "e" * 64, "PASSPORT"),
        _doc("aadhaar-secret", "d" * 64, "AADHAAR"),
        _doc("unknown-secret", "b" * 64, "UNKNOWN"),
        _doc("comparison-input-secret", "c" * 64),
    ]
    face_safe_fingerprint, face_safe_manifest, face_safe_ids, _ = build_evidence_fingerprint(
        face_bearing_docs,
        biometric_document_ids={"comparison-input-secret"},
    )
    empty_fingerprint, empty_manifest, _, _ = build_evidence_fingerprint([])
    assert face_safe_fingerprint == empty_fingerprint
    assert face_safe_manifest == empty_manifest == []
    assert face_safe_ids == []
    assert all(doc["document_id"] not in str(face_safe_manifest) for doc in face_bearing_docs)


@pytest.mark.parametrize(
    "doc_type",
    [
        "AADHAAR",
        "DRIVING_LICENCE",
        "LIVE_SELFIE",
        "NATIONAL_ID_AADHAAR",
        "OTHER",
        "PAN",
        "PASSPORT",
        "PRIMARY_IDENTITY",
        "TAX_IDENTITY_PAN",
        "UNKNOWN",
        "UNKNOWN / REQUIRES REVIEW",
    ],
)
def test_evidence_manifest_excludes_every_face_bearing_document_type_alias(doc_type):
    fingerprint, manifest, document_ids, evidence_count = build_evidence_fingerprint(
        [_doc("private-document", "a" * 64, f"  {doc_type.lower()}  ")]
    )
    empty_fingerprint, _, _, _ = build_evidence_fingerprint([])

    assert fingerprint == empty_fingerprint
    assert manifest == []
    assert document_ids == []
    assert evidence_count == 0


def test_evidence_manifest_skips_deleted_records_and_rejects_malformed_active_records():
    fingerprint, manifest, doc_ids, count = build_evidence_fingerprint(
        [
            _doc("", "not-a-digest", is_deleted=True),
            _doc("active-support", "a" * 64),
        ]
    )
    assert doc_ids == ["active-support"]
    assert count == 1
    assert manifest == [{"document_id": "active-support", "sha256_hash": "a" * 64}]
    assert fingerprint

    with pytest.raises(ValueError, match="missing its document identity"):
        build_evidence_fingerprint([_doc("", "a" * 64)])
    with pytest.raises(ValueError, match="invalid SHA-256 digest"):
        build_evidence_fingerprint([_doc("malformed", "bad")])
    with pytest.raises(ValueError, match="Duplicate document identity"):
        build_evidence_fingerprint([_doc("duplicate", "a" * 64), _doc("duplicate", "b" * 64)])

def test_downgrade_guard_is_sticky_and_inconclusive_is_not_low_risk():
    _, previous_manifest, _, _ = build_evidence_fingerprint(
        [_doc("doc-a", "a" * 64), _doc("doc-b", "b" * 64)]
    )
    _, same_count_replacement, _, _ = build_evidence_fingerprint(
        [_doc("doc-a", "a" * 64), _doc("doc-c", "c" * 64)]
    )
    blocked, reason, changes = evaluate_downgrade_block(
        previous_risk_level="HIGH_FRAUD_RISK",
        previous_evidence_manifest=previous_manifest,
        new_risk_level="LOW_RISK",
        new_evidence_manifest=same_count_replacement,
    )
    assert blocked is True
    assert "Risk downgrade blocked" in reason
    assert changes["added"] == ["doc-c"]
    assert changes["removed"] == ["doc-b"]

    # Even additional evidence cannot automatically erase a higher historical risk.
    _, more_evidence, _, _ = build_evidence_fingerprint(
        [_doc("doc-a", "a" * 64), _doc("doc-b", "b" * 64), _doc("doc-c", "c" * 64)]
    )
    assert evaluate_downgrade_block(
        previous_risk_level="HIGH_FRAUD_RISK",
        previous_evidence_manifest=previous_manifest,
        new_risk_level="LOW_RISK",
        new_evidence_manifest=more_evidence,
    )[0] is True

    assert risk_rank("INCONCLUSIVE") > risk_rank("LOW_RISK")
    assert risk_rank("REQUIRES_REVIEW") > risk_rank("LOW_RISK")
    with pytest.raises(ValueError, match="Unsupported risk level"):
        risk_rank("UNKNOWN_RISK")
    with pytest.raises(ValueError, match="Unsupported risk level"):
        evaluate_downgrade_block(
            previous_risk_level="HIGH_FRAUD_RISK",
            previous_evidence_manifest=previous_manifest,
            new_risk_level="UNKNOWN_RISK",
            new_evidence_manifest=previous_manifest,
        )

    assert evaluate_downgrade_block(
        previous_risk_level="REQUIRES_REVIEW",
        previous_evidence_manifest=previous_manifest,
        new_risk_level="INCONCLUSIVE",
        new_evidence_manifest=previous_manifest,
    )[0] is True

    # No previous assessment means this is an initial run.
    assert evaluate_downgrade_block(
        previous_risk_level=None,
        previous_evidence_manifest=None,
        new_risk_level="LOW_RISK",
        new_evidence_manifest=previous_manifest,
    )[0] is False

    # A missing legacy manifest never weakens sticky risk protection.
    assert evaluate_downgrade_block(
        previous_risk_level="HIGH_FRAUD_RISK",
        previous_evidence_manifest=None,
        new_risk_level="LOW_RISK",
        new_evidence_manifest=previous_manifest,
    )[0] is True


def test_existing_case_risk_is_not_treated_as_empty_without_run_history():
    assert case_has_prior_assessment(
        risk_level="HIGH_FRAUD_RISK",
        trust_score=18.0,
        case_status="COMPLETED",
        has_analysis_history=False,
    )
    previous_level, previous_score = strongest_assessment(
        [(None, None), ("HIGH_FRAUD_RISK", 18.0)]
    )
    blocked, _, _ = evaluate_downgrade_block(
        previous_risk_level=previous_level,
        previous_evidence_manifest=None,
        new_risk_level="LOW_RISK",
        new_evidence_manifest=[],
    )
    assert blocked is True
    assert previous_score == 18.0


@pytest.mark.asyncio
async def test_first_screening_preserves_existing_high_case_risk(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    case_id = None
    try:
        case_res = await client.post(
            "/api/v1/cases",
            json={"title": "First Screening Existing Risk", "biometric_consent_granted": False},
            headers=admin_headers,
        )
        assert case_res.status_code == 200
        case_id = case_res.json()["case_id"]

        upload = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "SUPPORTING_DOCUMENT"},
            files={"file": ("support.png", io.BytesIO(_make_sample_png_bytes("SUPPORTING")), "image/png")},
            headers=admin_headers,
        )
        assert upload.status_code == 200

        case_row = (
            await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
        ).scalars().one()
        case_row.status = "COMPLETED"
        case_row.final_risk_level = "HIGH_FRAUD_RISK"
        case_row.trust_score = 18.0
        await db_session.commit()
        assert (
            await db_session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().first() is None

        original_calculate = screening_module.risk_engine.calculate_trust_score

        def lower_risk_candidate(*args, **kwargs):
            result = original_calculate(*args, **kwargs)
            result["risk_level"] = "LOW_RISK"
            result["final_trust_score"] = 94.0
            result["identity_trust_score"] = 94.0
            result["score_dimensions"]["identity_trust_score"] = 94.0
            return result

        monkeypatch.setattr(
            screening_module.risk_engine,
            "calculate_trust_score",
            lower_risk_candidate,
        )

        screened = await client.post(
            f"/api/v1/screening/process/{case_id}",
            headers=admin_headers,
        )
        assert screened.status_code == 200
        screened_case = screened.json()

        run = (
            await db_session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().one()
        case_row = (
            await db_session.execute(
                select(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
        analysis_row = (
            await db_session.execute(
                select(CaseAnalysis).where(CaseAnalysis.case_id == case_id)
            )
        ).scalars().one()

        assert run.risk_level == "LOW_RISK"
        assert run.trust_score == 94.0
        assert run.effective_risk_level == "HIGH_FRAUD_RISK"
        assert run.effective_trust_score == 18.0
        assert run.downgrade_blocked is True
        assert case_row.final_risk_level == "HIGH_FRAUD_RISK"
        assert case_row.trust_score == 18.0
        assert case_row.risk_downgrade_blocked is True
        assert analysis_row.final_risk_level == "HIGH_FRAUD_RISK"
        assert analysis_row.trust_score == 18.0
        assert analysis_row.risk_breakdown["risk_level"] == "HIGH_FRAUD_RISK"
        assert analysis_row.risk_breakdown["final_trust_score"] == 18.0
        assert analysis_row.risk_breakdown["candidate_assessment"] == {
            "risk_level": "LOW_RISK",
            "trust_score": 94.0,
        }
        assert screened_case["final_risk_level"] == "HIGH_FRAUD_RISK"
        assert screened_case["trust_score"] == 18.0
        blocked_audit = (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        assert len(blocked_audit) == 1
    finally:
        if case_id:
            await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)


@pytest.mark.asyncio
async def test_analysis_run_history_is_append_only_and_preserves_risk(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    original_calculate = screening_module.risk_engine.calculate_trust_score
    risk_run = {"count": 0}

    def controlled_risk(*args, **kwargs):
        result = original_calculate(*args, **kwargs)
        risk_run["count"] += 1
        if risk_run["count"] == 1:
            level, score = "HIGH_FRAUD_RISK", 18.0
        else:
            level, score = "LOW_RISK", 94.0
        result["risk_level"] = level
        result["final_trust_score"] = score
        result["identity_trust_score"] = score
        result["score_dimensions"]["identity_trust_score"] = score
        return result

    monkeypatch.setattr(screening_module.risk_engine, "calculate_trust_score", controlled_risk)

    inv_pw = f"Hist4A!{secrets.token_hex(6)}9A"
    other_pw = f"Hist4B!{secrets.token_hex(6)}9A"
    vo_pw = f"Hist4C!{secrets.token_hex(6)}9A"
    for name, email, pw, role in (
        ("History Owner", "hist_owner_4a@example.com", inv_pw, "INVESTIGATOR"),
        ("History Other", "hist_other_4a@example.com", other_pw, "INVESTIGATOR"),
        ("History Verifier", "hist_vo_4a@example.com", vo_pw, "VERIFICATION_OFFICER"),
    ):
        reg = await client.post(
            "/api/v1/auth/register",
            json={"name": name, "email": email, "password": pw, "role": role},
            headers=admin_headers,
        )
        assert reg.status_code == 200

    inv_tok = (
        await client.post("/api/v1/auth/login", json={"email": "hist_owner_4a@example.com", "password": inv_pw})
    ).json()["access_token"]
    other_tok = (
        await client.post("/api/v1/auth/login", json={"email": "hist_other_4a@example.com", "password": other_pw})
    ).json()["access_token"]
    vo_tok = (
        await client.post("/api/v1/auth/login", json={"email": "hist_vo_4a@example.com", "password": vo_pw})
    ).json()["access_token"]
    inv_hdr = {"Authorization": f"Bearer {inv_tok}"}
    other_hdr = {"Authorization": f"Bearer {other_tok}"}
    vo_hdr = {"Authorization": f"Bearer {vo_tok}"}

    case_id = None
    try:
        case_res = await client.post(
            "/api/v1/cases",
            json={"title": "Analysis History Case", "biometric_consent_granted": False},
            headers=inv_hdr,
        )
        assert case_res.status_code == 200
        case_id = case_res.json()["case_id"]

        up1 = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("one.png", io.BytesIO(_make_sample_png_bytes("SYNTHETIC TEST ID")), "image/png")},
            headers=inv_hdr,
        )
        assert up1.status_code == 200
        primary_id = up1.json()
        up2 = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "SUPPORTING_DOCUMENT"},
            files={"file": ("two.png", io.BytesIO(_make_sample_png_bytes("DOC TWO SUPPORTING")), "image/png")},
            headers=inv_hdr,
        )
        assert up2.status_code == 200
        second_doc_id = up2.json()["document_id"]

        first = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
        assert first.status_code == 200
        first_case = first.json()

        runs_res = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=inv_hdr)
        assert runs_res.status_code == 200
        runs = runs_res.json()
        assert len(runs) == 1
        assert runs[0]["run_number"] == 1
        assert runs[0]["evidence_count"] == 1
        assert primary_id["document_id"] not in str(runs[0]["document_ids_json"])
        assert primary_id["sha256_hash"] not in str(runs[0]["evidence_manifest_json"])
        assert runs[0]["candidate_risk_level"] == "HIGH_FRAUD_RISK"
        assert runs[0]["effective_risk_level"] == first_case["final_risk_level"]
        assert runs[0]["effective_trust_score"] == first_case["trust_score"]
        assert runs[0]["document_ids_json"] == sorted(
            item["document_id"] for item in runs[0]["evidence_manifest_json"]
        )
        assert runs[0]["evidence_fingerprint"]
        assert runs[0]["downgrade_blocked"] is False
        run1_snapshot = dict(runs[0])
        assert first_case["analysis_run_count"] == 1
        assert first_case["risk_downgrade_blocked"] is False

        # Remove one evidence document, then reprocess. The prior run must not change.
        doc_row = (
            await db_session.execute(select(Document).where(Document.document_id == second_doc_id))
        ).scalars().first()
        doc_row.is_deleted = True
        doc_row.deleted_at = datetime.now(timezone.utc)
        doc_row.deletion_reason = "TEST_REDUCED_EVIDENCE"
        await db_session.commit()

        second = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
        assert second.status_code == 200
        second_case = second.json()
        assert second_case["active_document_count"] == 1

        runs_res2 = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=inv_hdr)
        assert runs_res2.status_code == 200
        runs2 = runs_res2.json()
        assert len(runs2) == 2
        assert runs2[0] == run1_snapshot  # run 1 is preserved byte-for-byte
        assert runs2[1]["run_number"] == 2
        assert runs2[1]["evidence_count"] == 0
        assert runs2[1]["supersedes_run_id"] == run1_snapshot["id"]
        assert second_case["analysis_run_count"] == 2

        # A lower candidate is always blocked, independent of evidence count.
        assert runs2[1]["candidate_risk_level"] == "LOW_RISK"
        assert runs2[1]["candidate_trust_score"] == 94.0
        assert runs2[1]["effective_risk_level"] == "HIGH_FRAUD_RISK"
        assert runs2[1]["effective_trust_score"] == 18.0
        assert runs2[1]["downgrade_blocked"] is True
        assert runs2[1]["blocked_reason"]
        assert second_case["risk_downgrade_blocked"] is True
        assert second_case["final_risk_level"] == "HIGH_FRAUD_RISK"
        assert second_case["trust_score"] == 18.0
        risk_breakdown = second_case["analysis"]["risk_breakdown"]
        assert risk_breakdown["risk_level"] == second_case["final_risk_level"]
        assert risk_breakdown["final_trust_score"] == second_case["trust_score"]
        assert risk_breakdown["identity_trust_score"] == second_case["trust_score"]
        assert risk_breakdown["score_dimensions"]["identity_trust_score"] == second_case["trust_score"]
        assert risk_breakdown["candidate_assessment"] == {
            "risk_level": "LOW_RISK",
            "trust_score": 94.0,
        }
        blocked_audit = (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        assert len(blocked_audit) == 1

        # RBAC: case read access rules apply to history.
        assert (await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=other_hdr)).status_code == 403
        assert (await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=vo_hdr)).status_code == 403
        assert (await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=admin_headers)).status_code == 200
    finally:
        if case_id:
            await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)


@pytest.mark.asyncio
async def test_consent_withdrawal_scrubs_runs_but_keeps_risk(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    pw = f"Scrub4A!{secrets.token_hex(6)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Scrub Owner", "email": "scrub_owner_4a@example.com", "password": pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    assert reg.status_code == 200
    tok = (
        await client.post("/api/v1/auth/login", json={"email": "scrub_owner_4a@example.com", "password": pw})
    ).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    case_id = None
    try:
        case_res = await client.post(
            "/api/v1/cases",
            json={"title": "Consent Scrub History", "biometric_consent_granted": True},
            headers=hdr,
        )
        assert case_res.status_code == 200
        case_id = case_res.json()["case_id"]

        up = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_sample_png_bytes("SYNTHETIC TEST ID")), "image/png")},
            headers=hdr,
        )
        assert up.status_code == 200
        primary_id = up.json()
        selfie = await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_sample_png_bytes("SELFIE")), "image/png")},
            headers=hdr,
        )
        assert selfie.status_code == 200

        proc = await client.post(f"/api/v1/screening/process/{case_id}", headers=hdr)
        assert proc.status_code == 200
        existing_run = (
            await db_session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().one()
        case_row = (
            await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
        ).scalars().one()
        analysis_row = (
            await db_session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
        ).scalars().one()
        existing_run.risk_level = "HIGH_FRAUD_RISK"
        existing_run.trust_score = 18.0
        existing_run.effective_risk_level = "HIGH_FRAUD_RISK"
        existing_run.effective_trust_score = 18.0
        case_row.final_risk_level = "HIGH_FRAUD_RISK"
        case_row.trust_score = 18.0
        analysis_row.final_risk_level = "HIGH_FRAUD_RISK"
        analysis_row.trust_score = 18.0
        analysis_row.risk_breakdown = {
            "risk_level": "HIGH_FRAUD_RISK",
            "final_trust_score": 18.0,
            "identity_trust_score": 18.0,
            "score_dimensions": {"identity_trust_score": 18.0},
        }
        await db_session.commit()

        def lower_withdrawal_risk(*args, **kwargs):
            return {
                "risk_level": "LOW_RISK",
                "final_trust_score": 94.0,
                "identity_trust_score": 94.0,
                "score_dimensions": {"identity_trust_score": 94.0},
                "authenticity_assurance_level": "UNVERIFIED_INSUFFICIENT",
                "evidence_sufficiency_state": "INSUFFICIENT_USABLE_EVIDENCE",
                "summary": "Test candidate after consent withdrawal.",
            }

        monkeypatch.setattr(consent_module.risk_engine, "calculate_trust_score", lower_withdrawal_risk)
        before = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=hdr)
        assert before.status_code == 200
        runs_before = before.json()
        assert len(runs_before) == 1
        risk_before = runs_before[0]["effective_risk_level"]
        score_before = runs_before[0]["effective_trust_score"]
        assert runs_before[0]["contains_biometric_reference"] is True
        assert selfie.json()["document_id"] not in str(runs_before[0]["evidence_manifest_json"])
        assert selfie.json()["document_id"] not in str(runs_before[0]["document_ids_json"])
        assert selfie.json()["sha256_hash"] not in str(runs_before[0]["evidence_manifest_json"])
        assert primary_id["document_id"] not in str(runs_before[0]["evidence_manifest_json"])
        assert primary_id["sha256_hash"] not in str(runs_before[0]["evidence_manifest_json"])

        wd = await client.post(
            f"/api/v1/cases/{case_id}/biometric-consent/withdraw",
            json={"reason": "Owner withdrawal for history test"},
            headers=hdr,
        )
        assert wd.status_code == 200

        after = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=hdr)
        assert after.status_code == 200
        runs_after = after.json()
        assert len(runs_after) == 2  # withdrawal recalculation is recorded as a new run
        assert runs_after[0]["effective_risk_level"] == risk_before == "HIGH_FRAUD_RISK"
        assert runs_after[0]["effective_trust_score"] == score_before == 18.0
        assert all(run["biometric_scrub_state"] == "BIOMETRIC_SCRUBBED" for run in runs_after)
        assert all(run["contains_biometric_reference"] is False for run in runs_after)
        withdrawal_run = runs_after[1]
        assert withdrawal_run["trigger"] == "CONSENT_WITHDRAWAL"
        assert withdrawal_run["candidate_risk_level"] == "LOW_RISK"
        assert withdrawal_run["candidate_trust_score"] == 94.0
        assert withdrawal_run["effective_risk_level"] == "HIGH_FRAUD_RISK"
        assert withdrawal_run["effective_trust_score"] == 18.0
        assert withdrawal_run["downgrade_blocked"] is True
        assert withdrawal_run["evidence_count"] == 0
        after_case = await client.get(f"/api/v1/cases/{case_id}", headers=hdr)
        assert after_case.status_code == 200
        assert after_case.json()["final_risk_level"] == "HIGH_FRAUD_RISK"
        assert after_case.json()["trust_score"] == 18.0
        assert after_case.json()["analysis"]["risk_breakdown"]["risk_level"] == "HIGH_FRAUD_RISK"
        assert after_case.json()["analysis"]["risk_breakdown"]["final_trust_score"] == 18.0
        blocked_audit = (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        assert len(blocked_audit) == 1
    finally:
        if case_id:
            await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
