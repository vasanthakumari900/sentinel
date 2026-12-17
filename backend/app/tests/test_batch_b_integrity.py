import io
import secrets
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.case import ScreeningCase
from app.models.document import Document


def _make_sample_png_bytes(label: str) -> bytes:
    import cv2
    import numpy as np

    img = np.ones((220, 360, 3), dtype=np.uint8) * 245
    cv2.putText(img, label, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


async def _setup_high_risk_case(client, admin_headers, db_session, monkeypatch, tmp_path):
    """Create a case, process it, then force the retained risk to HIGH_FRAUD_RISK."""
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Batch B Integrity", "biometric_consent_granted": False},
        headers=admin_headers,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    up1 = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("one.png", io.BytesIO(_make_sample_png_bytes("SYNTHETIC TEST ID")), "image/png")},
        headers=admin_headers,
    )
    assert up1.status_code == 200
    primary_id = up1.json()["document_id"]
    up2 = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "SUPPORTING_DOCUMENT"},
        files={"file": ("two.png", io.BytesIO(_make_sample_png_bytes("DOC TWO SUPPORTING")), "image/png")},
        headers=admin_headers,
    )
    assert up2.status_code == 200
    second_id = up2.json()["document_id"]

    # Force the retained risk to be HIGH while the true candidate is LOW on reprocess.
    proc = await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)
    assert proc.status_code == 200
    # Persist the retained assessment as HIGH_FRAUD_RISK using the ACTUAL retained score so the
    # downgrade guard retains exactly what the first run produced.
    case_row = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id).execution_options(populate_existing=True)
        )
    ).scalars().one()
    analysis_row = (
        await db_session.execute(
            select(CaseAnalysis).where(CaseAnalysis.case_id == case_id).execution_options(populate_existing=True)
        )
    ).scalars().one()
    run1 = (
        await db_session.execute(
            select(CaseAnalysisRun)
            .where(CaseAnalysisRun.case_id == case_id)
            .order_by(CaseAnalysisRun.run_number.desc())
        )
    ).scalars().first()
    retained_score = run1.effective_trust_score if run1 and run1.effective_trust_score is not None else case_row.trust_score
    case_row.final_risk_level = "HIGH_FRAUD_RISK"
    case_row.trust_score = retained_score
    analysis_row.final_risk_level = "HIGH_FRAUD_RISK"
    analysis_row.trust_score = retained_score
    analysis_row.risk_breakdown = {
        "risk_level": "HIGH_FRAUD_RISK",
        "final_trust_score": retained_score,
        "identity_trust_score": retained_score,
        "score_dimensions": {"identity_trust_score": retained_score},
    }
    await db_session.commit()
    return case_id, primary_id, second_id, retained_score


def _force_low_candidate(monkeypatch):
    import app.api.v1.screening as screening_module

    original = screening_module.risk_engine.calculate_trust_score

    def lower(*args, **kwargs):
        result = original(*args, **kwargs)
        result["risk_level"] = "LOW_RISK"
        result["final_trust_score"] = 94.0
        result["identity_trust_score"] = 94.0
        result["score_dimensions"]["identity_trust_score"] = 94.0
        return result

    monkeypatch.setattr(screening_module.risk_engine, "calculate_trust_score", lower)


@pytest.mark.asyncio
async def test_evidence_modification_blocks_downgrade_e2e(
    client, admin_headers, db_session, monkeypatch, tmp_path
):
    """Evidence replacement (same document_id, new hash) must block a downgrade."""
    case_id, primary_id, second_id, retained_score = await _setup_high_risk_case(client, admin_headers, db_session, monkeypatch, tmp_path)
    run1_before = (
        await db_session.execute(
            select(CaseAnalysisRun).where(
                CaseAnalysisRun.case_id == case_id,
                CaseAnalysisRun.run_number == 1,
            )
        )
    ).scalars().one()
    run1_original_level = run1_before.effective_risk_level
    run1_original_score = run1_before.effective_trust_score
    # Force retained risk HIGH, candidate LOW on reprocess.
    _force_low_candidate(monkeypatch)

    # Tamper with the second document: same identity, different content hash.
    doc_row = (
        await db_session.execute(select(Document).where(Document.document_id == second_id))
    ).scalars().one()
    doc_row.sha256_hash = "f" * 64
    doc_row.processing_status = "PROCESSED"
    await db_session.commit()

    reprocessed = await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)
    assert reprocessed.status_code == 200
    body = reprocessed.json()
    assert body["active_document_count"] == 2

    runs_res = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=admin_headers)
    assert runs_res.status_code == 200
    runs = runs_res.json()
    latest = runs[-1]
    assert latest["run_number"] == 2
    # The modification must be detected as a changed document and the downgrade blocked.
    assert latest["downgrade_blocked"] is True
    assert latest["effective_risk_level"] == "HIGH_FRAUD_RISK"
    assert latest["effective_trust_score"] == retained_score
    assert latest["candidate_risk_level"] == "LOW_RISK"

    # Risk breakdown must be consistent with the retained projection, not the candidate.
    assert body["analysis"]["risk_breakdown"]["risk_level"] == "HIGH_FRAUD_RISK"
    assert body["analysis"]["risk_breakdown"]["final_trust_score"] == retained_score
    assert body["analysis"]["risk_breakdown"]["candidate_assessment"]["risk_level"] == "LOW_RISK"

    # Audit event recorded exactly once for the blocked downgrade.
    blocked_audit = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                AuditLog.resource == case_id,
            )
        )
    ).scalars().all()
    assert len(blocked_audit) == 1

    # Prior run preserved immutable (append-only): must keep run 1's actual recorded outcome.
    assert runs[0]["run_number"] == 1
    assert runs[0]["effective_risk_level"] == run1_original_level
    assert runs[0]["effective_trust_score"] == run1_original_score


@pytest.mark.asyncio
async def test_evidence_removal_blocks_downgrade_e2e(
    client, admin_headers, db_session, monkeypatch, tmp_path
):
    """Removing an evidence document (count decreases) must block a downgrade."""
    case_id, primary_id, second_id, retained_score = await _setup_high_risk_case(client, admin_headers, db_session, monkeypatch, tmp_path)
    _force_low_candidate(monkeypatch)

    doc_row = (
        await db_session.execute(select(Document).where(Document.document_id == second_id))
    ).scalars().one()
    doc_row.is_deleted = True
    doc_row.deleted_at = datetime.now(timezone.utc)
    doc_row.deletion_reason = "TEST_REMOVED_EVIDENCE"
    await db_session.commit()

    reprocessed = await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)
    assert reprocessed.status_code == 200
    body = reprocessed.json()
    assert body["active_document_count"] == 1

    runs_res = await client.get(f"/api/v1/cases/{case_id}/analysis-runs", headers=admin_headers)
    runs = runs_res.json()
    latest = runs[-1]
    assert latest["downgrade_blocked"] is True
    assert latest["effective_risk_level"] == "HIGH_FRAUD_RISK"
    assert latest["effective_trust_score"] == retained_score
    assert latest["candidate_risk_level"] == "LOW_RISK"
    assert body["analysis"]["risk_breakdown"]["risk_level"] == "HIGH_FRAUD_RISK"
    assert len(
        (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RISK_DOWNGRADE_BLOCKED", AuditLog.resource == case_id
                )
            )
        ).scalars().all()
    ) == 1


@pytest.mark.asyncio
async def test_blocked_downgrade_keeps_case_analysis_and_run_consistent(
    client, admin_headers, db_session, monkeypatch, tmp_path
):
    """When a downgrade is blocked, case, analysis, run, and breakdown all agree."""
    case_id, primary_id, second_id, retained_score = await _setup_high_risk_case(client, admin_headers, db_session, monkeypatch, tmp_path)
    _force_low_candidate(monkeypatch)

    # Tamper with a document (modification) to force the blocked path.
    doc_row = (
        await db_session.execute(select(Document).where(Document.document_id == second_id))
    ).scalars().one()
    doc_row.sha256_hash = "0" * 64
    await db_session.commit()

    body = (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).json()

    case_row = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id).execution_options(populate_existing=True)
        )
    ).scalars().one()
    analysis_row = (
        await db_session.execute(
            select(CaseAnalysis).where(CaseAnalysis.case_id == case_id).execution_options(populate_existing=True)
        )
    ).scalars().one()
    run = (
        await db_session.execute(
            select(CaseAnalysisRun)
            .where(CaseAnalysisRun.case_id == case_id)
            .order_by(CaseAnalysisRun.run_number.desc())
        )
    ).scalars().first()

    # All retained projections must agree.
    assert case_row.final_risk_level == run.effective_risk_level == "HIGH_FRAUD_RISK"
    assert case_row.trust_score == run.effective_trust_score == retained_score
    assert analysis_row.final_risk_level == "HIGH_FRAUD_RISK"
    assert analysis_row.trust_score == retained_score
    assert analysis_row.risk_breakdown["risk_level"] == "HIGH_FRAUD_RISK"
    assert analysis_row.risk_breakdown["final_trust_score"] == retained_score
    assert run.downgrade_blocked is True
    assert run.blocked_reason
    # The candidate is preserved separately for auditability.
    assert run.risk_level == "LOW_RISK"
    assert run.trust_score == 94.0
    assert run.effective_risk_level == "HIGH_FRAUD_RISK"
