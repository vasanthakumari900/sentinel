import secrets
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.audit import AuditLog
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User
from app.services.security.audit_service import audit_service
from app.services.storage.storage_service import storage_service


from app.tests.auth_test_helpers import login_with_email_otp

async def _create_case(client, headers, title="Case to delete"):
    response = await client.post("/api/v1/cases", json={"title": title}, headers=headers)
    assert response.status_code == 200
    return response.json()["case_id"]


@pytest.mark.asyncio
async def test_case_deletion_is_blocked_by_case_and_document_legal_holds(
    client, admin_headers, db_session
):
    case_id = await _create_case(client, admin_headers)
    hold_response = await client.post(
        f"/api/v1/retention/cases/{case_id}/legal-hold",
        json={"hold": True, "reason": "Preserve case for review"},
        headers=admin_headers,
    )
    assert hold_response.status_code == 200

    response = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert response.status_code == 423
    assert "legal hold" in response.json()["detail"].lower()
    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    assert case.is_deleted is False
    actions = (
        await db_session.execute(
            select(AuditLog.action).where(AuditLog.resource == case_id)
        )
    ).scalars().all()
    assert "CASE_DELETION_REQUESTED" in actions
    assert "LEGAL_HOLD_BLOCKED_DELETION" in actions


@pytest.mark.asyncio
async def test_case_deletion_is_blocked_by_document_legal_hold(client, admin_headers, db_session):
    case_id = await _create_case(client, admin_headers)
    doc = Document(
        case_id=case_id,
        original_filename="held-evidence.pdf",
        storage_path="",
        mime_type="application/pdf",
        file_size=0,
        sha256_hash="e" * 64,
        doc_type="SUPPORTING_DOCUMENT",
    )
    db_session.add(doc)
    await db_session.commit()

    hold_response = await client.post(
        f"/api/v1/retention/documents/{doc.document_id}/legal-hold",
        json={"hold": True, "reason": "Preserve evidence for review"},
        headers=admin_headers,
    )
    assert hold_response.status_code == 200
    response = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert response.status_code == 423
    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    assert case.is_deleted is False


@pytest.mark.asyncio
async def test_case_deletion_tombstones_and_erases_evidence_preserving_audit(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    evidence_dir = tmp_path / "evidence"
    derived_dir = tmp_path / "derived"
    reports_dir = tmp_path / "reports"
    for path in (evidence_dir, derived_dir, reports_dir):
        path.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(evidence_dir))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(derived_dir))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(reports_dir))

    case_id = await _create_case(client, admin_headers, "Sensitive title")
    evidence_path = evidence_dir / "evidence.enc"
    report_path = reports_dir / "report.enc"
    evidence_path.write_bytes(b"encrypted evidence")
    report_path.write_bytes(b"encrypted report")

    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    case.summary_notes = "Sensitive case notes"
    case.retention_expires_at = None
    doc = Document(
        case_id=case_id,
        original_filename="passport.pdf",
        storage_path=str(evidence_path),
        derived_path=None,
        mime_type="application/pdf",
        file_size=18,
        sha256_hash="a" * 64,
        doc_type="PASSPORT",
    )
    report = ReportArtifact(
        case_id=case_id,
        filename="dossier.pdf",
        file_path=str(report_path),
    )
    analysis = CaseAnalysis(
        case_id=case_id,
        face_analysis={"name": "Sensitive identity"},
        qr_mrz_analysis={"document_number": "123456"},
        risk_breakdown={"risk": "HIGH_FRAUD_RISK"},
    )
    run = CaseAnalysisRun(
        case_id=case_id,
        run_number=1,
        risk_level="HIGH_FRAUD_RISK",
        evidence_fingerprint="b" * 64,
        evidence_manifest_json=[{"document_id": "doc-id", "sha256_hash": "c" * 64}],
        document_ids_json=["doc-id"],
        evidence_count=1,
        summary="Sensitive analysis summary",
    )
    db_session.add_all([doc, report, analysis, run])
    await db_session.commit()
    document_id = doc.document_id

    prior_audit_ids = set((await db_session.execute(select(AuditLog.id))).scalars().all())
    case_count_before = (
        await client.get("/api/v1/analytics/summary", headers=admin_headers)
    ).json()["total_cases"]
    response = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert response.status_code == 200
    assert not evidence_path.exists()
    assert not report_path.exists()

    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    doc = (await db_session.execute(select(Document).where(Document.document_id == document_id))).scalar_one()
    report = (await db_session.execute(select(ReportArtifact).where(ReportArtifact.case_id == case_id))).scalar_one()
    analysis = (await db_session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))).scalar_one()
    run = (await db_session.execute(select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id))).scalar_one()

    assert case.is_deleted is True
    assert case.deletion_status == "COMPLETE"
    assert case.title == "[DELETED]"
    assert case.summary_notes is None
    assert doc.is_deleted is True
    assert doc.original_filename == "[DELETED]"
    assert doc.sha256_hash == ""
    assert doc.storage_path == ""
    assert report.is_deleted is True
    assert report.file_path == ""
    assert analysis.face_analysis == {}
    assert analysis.qr_mrz_analysis == {}
    assert run.evidence_fingerprint is None
    assert run.evidence_manifest_json is None
    assert run.document_ids_json == []
    assert run.summary is None
    assert prior_audit_ids.issubset(set((await db_session.execute(select(AuditLog.id))).scalars().all()))
    assert (await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)).status_code == 404
    case_count_after = (
        await client.get("/api/v1/analytics/summary", headers=admin_headers)
    ).json()["total_cases"]
    assert case_count_after == case_count_before - 1


@pytest.mark.asyncio
async def test_unauthorized_case_deletion_is_rejected(client, admin_headers, db_session):
    case_id = await _create_case(client, admin_headers)
    password = f"Inv!{secrets.token_hex(8)}9A"
    user = User(
        name="Unrelated Investigator",
        email=f"delete-{secrets.token_hex(6)}@example.com",
        role="INVESTIGATOR",
        password_hash=get_password_hash(password),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    login = await login_with_email_otp(client, user.email, password)
    assert login.status_code == 200
    investigator_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = await client.delete(f"/api/v1/cases/{case_id}", headers=investigator_headers)
    assert response.status_code == 403
    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    assert case.is_deleted is False


@pytest.mark.asyncio
async def test_case_deletion_rolls_back_when_success_audit_fails(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(evidence_dir))
    case_id = await _create_case(client, admin_headers)
    file_path = evidence_dir / "still-present.enc"
    file_path.write_bytes(b"encrypted evidence")
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    doc = Document(
        case_id=case_id,
        original_filename="identity.pdf",
        storage_path=str(file_path),
        mime_type="application/pdf",
        file_size=18,
        sha256_hash="d" * 64,
        doc_type="PRIMARY_IDENTITY",
    )
    db_session.add(doc)
    await db_session.commit()

    original_log_event = audit_service.log_event

    async def fail_tombstone_audit(db, *args, **kwargs):
        if kwargs.get("action") == "CASE_DELETION_TOMBSTONED":
            raise RuntimeError("Injected audit write failure")
        return await original_log_event(db, *args, **kwargs)

    monkeypatch.setattr(audit_service, "log_event", fail_tombstone_audit)
    with pytest.raises(RuntimeError, match="Injected audit write failure"):
        await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)

    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    doc = (await db_session.execute(select(Document).where(Document.case_id == case_id))).scalar_one()
    assert case.is_deleted is False
    assert doc.is_deleted is False
    assert file_path.exists()


@pytest.mark.asyncio
async def test_pending_case_erasure_can_be_retried(client, admin_headers, db_session, tmp_path, monkeypatch):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(evidence_dir))
    case_id = await _create_case(client, admin_headers)
    file_path = evidence_dir / "retry-evidence.enc"
    file_path.write_bytes(b"encrypted evidence")
    db_session.add(
        Document(
            case_id=case_id,
            original_filename="identity.pdf",
            storage_path=str(file_path),
            mime_type="application/pdf",
            file_size=18,
            sha256_hash="f" * 64,
            doc_type="PRIMARY_IDENTITY",
        )
    )
    await db_session.commit()

    original_delete = storage_service.verify_and_secure_delete

    def fail_one_file(path, passes=None):
        if path == str(file_path):
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": "Injected file erasure failure",
            }
        return original_delete(path, passes=passes)

    monkeypatch.setattr(storage_service, "verify_and_secure_delete", fail_one_file)
    first = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert first.status_code == 500
    assert file_path.exists()

    monkeypatch.setattr(storage_service, "verify_and_secure_delete", original_delete)
    retry = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert retry.status_code == 200
    assert not file_path.exists()
    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    assert case.deletion_status == "COMPLETE"


@pytest.mark.asyncio
async def test_case_deletion_respects_explicit_retention_expiry(client, admin_headers, db_session):
    case_id = await _create_case(client, admin_headers)
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    case.retention_expires_at = None
    db_session.add(
        ReportArtifact(
            case_id=case_id,
            filename="retained-report.pdf",
            file_path="",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
    )
    await db_session.commit()

    response = await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert response.status_code == 409
    assert "configured retention" in response.json()["detail"]
    db_session.expire_all()
    case = (await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
    assert case.is_deleted is False
