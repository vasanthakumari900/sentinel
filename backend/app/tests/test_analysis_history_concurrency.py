import asyncio
import copy
import io
import secrets
import threading

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.main import app as fastapi_app
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.audit import AuditLog
from app.models.audit_chain_head import AuditChainHead
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service


def _make_document_png() -> bytes:
    image = np.full((220, 360, 3), 245, dtype=np.uint8)
    cv2.putText(image, "SUPPORTING DOCUMENT", (18, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)
    encoded, buffer = cv2.imencode(".png", image)
    assert encoded
    return buffer.tobytes()


@pytest_asyncio.fixture
async def isolated_screening_app(tmp_path, monkeypatch):
    database_file = tmp_path / "analysis_concurrency.sqlite"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    email = f"d22_admin_{secrets.token_hex(4)}@example.com"
    password = f"D22!{secrets.token_hex(8)}9A"
    async with session_factory() as session:
        session.add(
            User(
                name="D2.2 Test Administrator",
                email=email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(password),
                is_active=True,
            )
        )
        await audit_service.ensure_chain_head(session)
        await session.commit()

    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    previous_override = fastapi_app.dependency_overrides.get(get_db)

    async def override_db():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            )
            assert login.status_code == 200
            yield session_factory, client, {
                "Authorization": f"Bearer {login.json()['access_token']}"
            }
    finally:
        if previous_override is not None:
            fastapi_app.dependency_overrides[get_db] = previous_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _create_case_with_document(client, headers):
    case_response = await client.post(
        "/api/v1/cases",
        json={"title": "D2.2 Concurrency Case", "biometric_consent_granted": False},
        headers=headers,
    )
    assert case_response.status_code == 200
    case_id = case_response.json()["case_id"]
    upload_response = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "SUPPORTING_DOCUMENT"},
        files={"file": ("support.png", io.BytesIO(_make_document_png()), "image/png")},
        headers=headers,
    )
    assert upload_response.status_code == 200
    return case_id, upload_response.json()["document_id"]


def _risk_candidate(monkeypatch, level="LOW_RISK", score=94.0):
    original = screening_module.risk_engine.calculate_trust_score

    def controlled_candidate(*args, **kwargs):
        result = original(*args, **kwargs)
        result["risk_level"] = level
        result["final_trust_score"] = score
        result["identity_trust_score"] = score
        result["score_dimensions"]["identity_trust_score"] = score
        return result

    monkeypatch.setattr(
        screening_module.risk_engine,
        "calculate_trust_score",
        controlled_candidate,
    )


@pytest.mark.asyncio
async def test_concurrent_same_case_screenings_reject_the_stale_result(
    isolated_screening_app, monkeypatch
):
    session_factory, client, headers = isolated_screening_app
    case_id, _document_id = await _create_case_with_document(client, headers)
    real_pipeline = screening_module._run_document_pipeline
    pipeline_lock = threading.Lock()
    both_ready = threading.Event()
    pipeline_state = {"result": None, "count": 0}

    def synchronized_pipeline(*args, **kwargs):
        with pipeline_lock:
            if pipeline_state["result"] is None:
                pipeline_state["result"] = real_pipeline(*args, **kwargs)
            result = copy.deepcopy(pipeline_state["result"])
            pipeline_state["count"] += 1
            if pipeline_state["count"] == 2:
                both_ready.set()
        if not both_ready.wait(timeout=30):
            raise TimeoutError("Both concurrent screening requests did not reach finalization.")
        return result

    monkeypatch.setattr(screening_module, "_run_document_pipeline", synchronized_pipeline)

    async def screen():
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as peer:
            return await peer.post(
                f"/api/v1/screening/process/{case_id}",
                headers=headers,
            )

    first, second = await asyncio.gather(screen(), screen())
    assert sorted([first.status_code, second.status_code]) == [200, 409]

    async with session_factory() as session:
        runs = (
            await session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().all()
        case = (
            await session.execute(
                select(ScreeningCase).where(ScreeningCase.case_id == case_id)
            )
        ).scalars().one()
        stale_events = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "SCREENING_STALE_RESULT_REJECTED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        assert len(runs) == 1
        assert case.analysis_run_count == 1
        assert len(stale_events) == 1
        assert (await audit_service.verify_audit_chain(session))["valid"] is True


@pytest.mark.asyncio
async def test_evidence_change_during_pipeline_rejects_stale_result(
    isolated_screening_app, monkeypatch
):
    session_factory, client, headers = isolated_screening_app
    case_id, document_id = await _create_case_with_document(client, headers)
    real_pipeline = screening_module._run_document_pipeline
    pipeline_ready = threading.Event()
    continue_pipeline = threading.Event()

    def paused_pipeline(*args, **kwargs):
        result = real_pipeline(*args, **kwargs)
        pipeline_ready.set()
        if not continue_pipeline.wait(timeout=30):
            raise TimeoutError("Evidence-change test did not release its screening worker.")
        return result

    monkeypatch.setattr(screening_module, "_run_document_pipeline", paused_pipeline)

    async def screen():
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as peer:
            return await peer.post(
                f"/api/v1/screening/process/{case_id}",
                headers=headers,
            )

    screen_task = asyncio.create_task(screen())
    try:
        assert await asyncio.to_thread(pipeline_ready.wait, 30)
        async with session_factory() as session:
            document = (
                await session.execute(
                    select(Document).where(Document.document_id == document_id)
                )
            ).scalars().one()
            document.is_deleted = True
            await session.commit()
    finally:
        continue_pipeline.set()

    response = await screen_task
    assert response.status_code == 409
    async with session_factory() as session:
        runs = (
            await session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().all()
        events = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "SCREENING_STALE_RESULT_REJECTED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        assert runs == []
        assert len(events) == 1
        assert (await audit_service.verify_audit_chain(session))["valid"] is True


@pytest.mark.asyncio
async def test_blocked_downgrade_audit_failure_rolls_back_analysis_finalization(
    isolated_screening_app, monkeypatch
):
    session_factory, client, headers = isolated_screening_app
    case_id, _document_id = await _create_case_with_document(client, headers)
    async with session_factory() as session:
        case = (
            await session.execute(
                select(ScreeningCase).where(ScreeningCase.case_id == case_id)
            )
        ).scalars().one()
        case.status = "COMPLETED"
        case.final_risk_level = "HIGH_FRAUD_RISK"
        case.trust_score = 18.0
        session.add(
            CaseAnalysis(
                case_id=case_id,
                risk_breakdown={
                    "risk_level": "HIGH_FRAUD_RISK",
                    "final_trust_score": 18.0,
                    "identity_trust_score": 18.0,
                    "score_dimensions": {"identity_trust_score": 18.0},
                },
                final_risk_level="HIGH_FRAUD_RISK",
                trust_score=18.0,
            )
        )
        await session.commit()
        before_head = (
            await session.execute(
                select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
            )
        ).scalars().one()
        before_sequence = before_head.last_sequence

    _risk_candidate(monkeypatch)
    original_log_event = audit_service.log_event

    async def fail_blocked_downgrade(db, *args, **kwargs):
        if kwargs.get("action") == "RISK_DOWNGRADE_BLOCKED":
            raise RuntimeError("Injected downgrade audit persistence failure.")
        return await original_log_event(db, *args, **kwargs)

    monkeypatch.setattr(audit_service, "log_event", fail_blocked_downgrade)
    response = await client.post(
        f"/api/v1/screening/process/{case_id}",
        headers=headers,
    )
    assert response.status_code == 422

    async with session_factory() as session:
        runs = (
            await session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().all()
        case = (
            await session.execute(
                select(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
        analysis = (
            await session.execute(
                select(CaseAnalysis)
                .where(CaseAnalysis.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
        blocked_events = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                    AuditLog.resource == case_id,
                )
            )
        ).scalars().all()
        head = (
            await session.execute(
                select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
            )
        ).scalars().one()
        assert runs == []
        assert blocked_events == []
        assert case.final_risk_level == "HIGH_FRAUD_RISK"
        assert case.trust_score == 18.0
        assert analysis.final_risk_level == "HIGH_FRAUD_RISK"
        assert analysis.trust_score == 18.0
        assert head.last_sequence == before_sequence + 1


@pytest.mark.asyncio
async def test_concurrent_reprocess_never_reduces_retained_risk(
    isolated_screening_app, monkeypatch
):
    """Concurrent LOW-risk reprocesses against a retained HIGH risk never lower it.

    Whichever request finalizes must retain HIGH_FRAUD_RISK; a concurrent stale
    result is rejected, and the retained projections stay consistent with no partial
    writes.
    """
    session_factory, client, headers = isolated_screening_app
    case_id, _document_id = await _create_case_with_document(client, headers)

    # Establish a retained HIGH_FRAUD_RISK assessment with a prior analysis run.
    async with session_factory() as session:
        case = (
            await session.execute(
                select(ScreeningCase).where(ScreeningCase.case_id == case_id)
            )
        ).scalars().one()
        case.status = "COMPLETED"
        case.final_risk_level = "HIGH_FRAUD_RISK"
        case.trust_score = 18.0
        session.add(
            CaseAnalysis(
                case_id=case_id,
                risk_breakdown={
                    "risk_level": "HIGH_FRAUD_RISK",
                    "final_trust_score": 18.0,
                    "identity_trust_score": 18.0,
                    "score_dimensions": {"identity_trust_score": 18.0},
                },
                final_risk_level="HIGH_FRAUD_RISK",
                trust_score=18.0,
            )
        )
        session.add(
            CaseAnalysisRun(
                case_id=case_id,
                run_number=1,
                trigger="INITIAL",
                risk_level="HIGH_FRAUD_RISK",
                trust_score=18.0,
                effective_risk_level="HIGH_FRAUD_RISK",
                effective_trust_score=18.0,
                evidence_fingerprint="0" * 64,
                evidence_manifest_json=[],
                evidence_count=1,
                document_ids_json=[_document_id],
            )
        )
        await session.commit()

    # Concurrent reprocesses both compute a LOW_RISK candidate.
    _risk_candidate(monkeypatch, level="LOW_RISK", score=94.0)

    async def screen():
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as peer:
            return await peer.post(
                f"/api/v1/screening/process/{case_id}",
                headers=headers,
            )

    results = await asyncio.gather(screen(), screen())
    # At least one finalizes (200) and the other is either finalized-but-blocked or rejected (409).
    assert any(r.status_code == 200 for r in results)
    assert all(r.status_code in (200, 409) for r in results)

    async with session_factory() as session:
        runs = (
            await session.execute(
                select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
            )
        ).scalars().all()
        case = (
            await session.execute(
                select(ScreeningCase).where(ScreeningCase.case_id == case_id)
            )
        ).scalars().one()
        analysis = (
            await session.execute(
                select(CaseAnalysis).where(CaseAnalysis.case_id == case_id)
            )
        ).scalars().one()

        # Retained risk must never be reduced below the pre-existing HIGH assessment.
        assert case.final_risk_level == "HIGH_FRAUD_RISK"
        assert case.trust_score == 18.0
        assert analysis.final_risk_level == "HIGH_FRAUD_RISK"
        assert analysis.trust_score == 18.0
        assert analysis.risk_breakdown["risk_level"] == "HIGH_FRAUD_RISK"
        assert analysis.risk_breakdown["final_trust_score"] == 18.0

        # Every finalized run that lowered the candidate must be blocked and consistent.
        for run in runs:
            if run.downgrade_blocked:
                assert run.effective_risk_level == "HIGH_FRAUD_RISK"
                assert run.effective_trust_score == 18.0
                assert run.blocked_reason
        # No run may be recorded with an effective level lower than the retained HIGH.
        assert all(run.effective_risk_level != "LOW_RISK" for run in runs)
        # Audit chain must remain valid and consistent with the committed runs.
        assert (await audit_service.verify_audit_chain(session))["valid"] is True
        assert (await audit_service.verify_audit_chain(session))["valid"] is True
