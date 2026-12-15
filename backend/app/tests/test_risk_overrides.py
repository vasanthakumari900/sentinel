import asyncio
import secrets
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db
from app.api.v1 import risk_overrides as risk_overrides_module
from app.core.security import get_password_hash
from app.database.base import Base
from app.main import app as fastapi_app
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.audit import AuditLog
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.manual_risk_override import ManualRiskOverride
from app.models.user import User
from app.services.security.analysis_history_service import (
    latest_approved_manual_override,
    strongest_prior_assessment,
)
from app.services.security.audit_service import audit_service


async def _create_user(client, db_session, name, role):
    password = f"Risk!{secrets.token_hex(8)}9A"
    user = User(
        name=name,
        email=f"risk-{secrets.token_hex(6)}@example.com",
        role=role,
        password_hash=get_password_hash(password),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )
    assert login.status_code == 200
    return user, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _create_assessed_case(client, db_session, headers, assigned_to=None):
    response = await client.post(
        "/api/v1/cases",
        json={"title": "Override test case", "assigned_to": assigned_to},
        headers=headers,
    )
    assert response.status_code == 200
    case_id = response.json()["case_id"]
    case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        )
    ).scalar_one()
    case.status = "COMPLETED"
    case.final_risk_level = "HIGH_FRAUD_RISK"
    case.trust_score = 18.0
    analysis = CaseAnalysis(
        case_id=case_id,
        final_risk_level="HIGH_FRAUD_RISK",
        trust_score=18.0,
        risk_breakdown={
            "risk_level": "HIGH_FRAUD_RISK",
            "final_trust_score": 18.0,
            "candidate_assessment": {
                "risk_level": "HIGH_FRAUD_RISK",
                "trust_score": 18.0,
            },
        },
    )
    run = CaseAnalysisRun(
        case_id=case_id,
        run_number=1,
        risk_level="HIGH_FRAUD_RISK",
        trust_score=18.0,
        effective_risk_level="HIGH_FRAUD_RISK",
        effective_trust_score=18.0,
        evidence_manifest_json=[],
        document_ids_json=[],
        evidence_count=0,
    )
    db_session.add_all([analysis, run])
    await db_session.commit()
    return case_id, run.id


async def _request_override(client, case_id, headers, requested="LOW_RISK"):
    return await client.post(
        f"/api/v1/cases/{case_id}/risk-overrides",
        json={"requested_risk_level": requested, "reason": "Verified source records support correction."},
        headers=headers,
    )


@pytest_asyncio.fixture
async def isolated_override_app(tmp_path):
    database_file = tmp_path / "risk_override_concurrency.sqlite"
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

    users = []
    credentials = []
    for name, role in (
        ("Override Race Requester", "INVESTIGATOR"),
        ("Override Race Administrator One", "ADMINISTRATOR"),
        ("Override Race Administrator Two", "ADMINISTRATOR"),
    ):
        password = f"Race!{secrets.token_hex(8)}9A"
        user = User(
            name=name,
            email=f"risk-race-{secrets.token_hex(6)}@example.com",
            role=role,
            password_hash=get_password_hash(password),
            is_active=True,
        )
        users.append(user)
        credentials.append((user.email, password))

    async with session_factory() as session:
        session.add_all(users)
        await session.commit()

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
            headers = []
            for email, password in credentials:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": password},
                )
                assert login.status_code == 200
                headers.append(
                    {"Authorization": f"Bearer {login.json()['access_token']}"}
                )

            case_response = await client.post(
                "/api/v1/cases",
                json={
                    "title": "Concurrent override case",
                    "assigned_to": users[0].id,
                },
                headers=headers[0],
            )
            assert case_response.status_code == 200
            case_id = case_response.json()["case_id"]
            async with session_factory() as session:
                case = (
                    await session.execute(
                        select(ScreeningCase).where(ScreeningCase.case_id == case_id)
                    )
                ).scalar_one()
                case.status = "COMPLETED"
                case.final_risk_level = "HIGH_FRAUD_RISK"
                case.trust_score = 18.0
                session.add(
                    CaseAnalysis(
                        case_id=case_id,
                        final_risk_level="HIGH_FRAUD_RISK",
                        trust_score=18.0,
                        risk_breakdown={
                            "risk_level": "HIGH_FRAUD_RISK",
                            "final_trust_score": 18.0,
                        },
                    )
                )
                session.add(
                    CaseAnalysisRun(
                        case_id=case_id,
                        run_number=1,
                        risk_level="HIGH_FRAUD_RISK",
                        trust_score=18.0,
                        effective_risk_level="HIGH_FRAUD_RISK",
                        effective_trust_score=18.0,
                        evidence_manifest_json=[],
                        document_ids_json=[],
                        evidence_count=0,
                    )
                )
                await session.commit()

            request_response = await _request_override(client, case_id, headers[0])
            assert request_response.status_code == 201
            yield {
                "session_factory": session_factory,
                "headers": headers,
                "case_id": case_id,
                "override_id": request_response.json()["id"],
            }
    finally:
        if previous_override is not None:
            fastapi_app.dependency_overrides[get_db] = previous_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


def _synchronize_pending_decisions(monkeypatch):
    original_claim = risk_overrides_module._claim_pending_decision
    ready = asyncio.Event()
    lock = asyncio.Lock()
    arrivals = 0

    async def synchronized_claim(*args, **kwargs):
        nonlocal arrivals
        async with lock:
            arrivals += 1
            if arrivals == 2:
                ready.set()
        await asyncio.wait_for(ready.wait(), timeout=10)
        return await original_claim(*args, **kwargs)

    monkeypatch.setattr(
        risk_overrides_module,
        "_claim_pending_decision",
        synchronized_claim,
    )


async def _post_decision(override_id, decision, headers):
    async with AsyncClient(
        transport=ASGITransport(app=fastapi_app),
        base_url="http://testserver",
    ) as client:
        return await client.post(
            f"/api/v1/cases/risk-overrides/{override_id}/{decision}",
            json={},
            headers=headers,
        )


@pytest.mark.asyncio
async def test_simultaneous_approvals_allow_only_one_atomic_decision(
    isolated_override_app, monkeypatch
):
    _synchronize_pending_decisions(monkeypatch)
    state = isolated_override_app
    first, second = await asyncio.gather(
        *(
            _post_decision(state["override_id"], "approve", headers)
            for headers in state["headers"][1:]
        )
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    assert next(response for response in (first, second) if response.status_code == 200).json()[
        "status"
    ] == "APPROVED"

    async with state["session_factory"]() as session:
        override = (
            await session.execute(
                select(ManualRiskOverride).where(
                    ManualRiskOverride.id == state["override_id"]
                )
            )
        ).scalar_one()
        case = (
            await session.execute(
                select(ScreeningCase).where(
                    ScreeningCase.case_id == state["case_id"]
                )
            )
        ).scalar_one()
        actions = (
            await session.execute(
                select(AuditLog.action).where(
                    AuditLog.resource == state["case_id"]
                )
            )
        ).scalars().all()
        assert override.status == "APPROVED"
        assert case.final_risk_level == "LOW_RISK"
        assert actions.count("MANUAL_RISK_OVERRIDE_APPROVED") == 1
        assert actions.count("MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED") == 1
        assert (await audit_service.verify_audit_chain(session))["valid"] is True


@pytest.mark.asyncio
async def test_simultaneous_rejections_allow_only_one_atomic_decision(
    isolated_override_app, monkeypatch
):
    _synchronize_pending_decisions(monkeypatch)
    state = isolated_override_app
    first, second = await asyncio.gather(
        *(
            _post_decision(state["override_id"], "reject", headers)
            for headers in state["headers"][1:]
        )
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    assert next(response for response in (first, second) if response.status_code == 200).json()[
        "status"
    ] == "REJECTED"

    async with state["session_factory"]() as session:
        override = (
            await session.execute(
                select(ManualRiskOverride).where(
                    ManualRiskOverride.id == state["override_id"]
                )
            )
        ).scalar_one()
        case = (
            await session.execute(
                select(ScreeningCase).where(
                    ScreeningCase.case_id == state["case_id"]
                )
            )
        ).scalar_one()
        actions = (
            await session.execute(
                select(AuditLog.action).where(
                    AuditLog.resource == state["case_id"]
                )
            )
        ).scalars().all()
        assert override.status == "REJECTED"
        assert case.final_risk_level == "HIGH_FRAUD_RISK"
        assert actions.count("MANUAL_RISK_OVERRIDE_REJECTED") == 1
        assert actions.count("MANUAL_RISK_OVERRIDE_REJECTION_BLOCKED") == 1
        assert (await audit_service.verify_audit_chain(session))["valid"] is True


@pytest.mark.asyncio
async def test_approval_and_rejection_race_cannot_split_decision_from_case_risk(
    isolated_override_app, monkeypatch
):
    _synchronize_pending_decisions(monkeypatch)
    state = isolated_override_app
    first, second = await asyncio.gather(
        _post_decision(state["override_id"], "approve", state["headers"][1]),
        _post_decision(state["override_id"], "reject", state["headers"][2]),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    winner = next(response for response in (first, second) if response.status_code == 200)

    async with state["session_factory"]() as session:
        override = (
            await session.execute(
                select(ManualRiskOverride).where(
                    ManualRiskOverride.id == state["override_id"]
                )
            )
        ).scalar_one()
        case = (
            await session.execute(
                select(ScreeningCase).where(
                    ScreeningCase.case_id == state["case_id"]
                )
            )
        ).scalar_one()
        actions = (
            await session.execute(
                select(AuditLog.action).where(
                    AuditLog.resource == state["case_id"]
                )
            )
        ).scalars().all()
        assert override.status == winner.json()["status"]
        if override.status == "APPROVED":
            assert case.final_risk_level == "LOW_RISK"
            assert actions.count("MANUAL_RISK_OVERRIDE_APPROVED") == 1
        else:
            assert override.status == "REJECTED"
            assert case.final_risk_level == "HIGH_FRAUD_RISK"
            assert actions.count("MANUAL_RISK_OVERRIDE_REJECTED") == 1
        assert (
            actions.count("MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED")
            + actions.count("MANUAL_RISK_OVERRIDE_REJECTION_BLOCKED")
        ) == 1
        assert (await audit_service.verify_audit_chain(session))["valid"] is True


@pytest.mark.asyncio
async def test_assigned_investigator_can_request_override_without_changing_risk_history(
    client, admin_headers, db_session
):
    investigator, investigator_headers = await _create_user(
        client, db_session, "Assigned Investigator", "INVESTIGATOR"
    )
    case_id, run_id = await _create_assessed_case(
        client, db_session, admin_headers, assigned_to=investigator.id
    )

    response = await _request_override(client, case_id, investigator_headers)
    assert response.status_code == 201
    override = response.json()
    assert override["case_id"] == case_id
    assert override["original_risk_level"] == "HIGH_FRAUD_RISK"
    assert override["requested_risk_level"] == "LOW_RISK"
    assert override["requested_by"] == investigator.id
    assert override["status"] == "PENDING"
    assert override["requested_at"]

    pending = await client.get("/api/v1/cases/risk-overrides/pending", headers=admin_headers)
    assert pending.status_code == 200
    assert any(item["id"] == override["id"] for item in pending.json())

    db_session.expire_all()
    case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        )
    ).scalar_one()
    run = (
        await db_session.execute(
            select(CaseAnalysisRun).where(CaseAnalysisRun.id == run_id)
        )
    ).scalar_one()
    assert case.final_risk_level == "HIGH_FRAUD_RISK"
    assert case.trust_score == 18.0
    assert run.risk_level == "HIGH_FRAUD_RISK"
    assert run.effective_risk_level == "HIGH_FRAUD_RISK"
    actions = (
        await db_session.execute(
            select(AuditLog.action).where(AuditLog.resource == case_id)
        )
    ).scalars().all()
    assert "MANUAL_RISK_OVERRIDE_REQUESTED" in actions


@pytest.mark.asyncio
async def test_unassigned_investigator_and_unauthorized_role_cannot_request(
    client, admin_headers, db_session
):
    investigator, investigator_headers = await _create_user(
        client, db_session, "Unassigned Investigator", "INVESTIGATOR"
    )
    _officer, officer_headers = await _create_user(
        client, db_session, "Verification Officer", "VERIFICATION_OFFICER"
    )
    case_response = await client.post(
        "/api/v1/cases",
        json={"title": "Unassigned owner case"},
        headers=investigator_headers,
    )
    assert case_response.status_code == 200
    case_id = case_response.json()["case_id"]

    unassigned = await _request_override(client, case_id, investigator_headers)
    assert unassigned.status_code == 403
    wrong_role = await _request_override(client, case_id, officer_headers)
    assert wrong_role.status_code == 403
    count = (
        await db_session.execute(
            select(ManualRiskOverride.id).where(ManualRiskOverride.case_id == case_id)
        )
    ).scalars().all()
    assert count == []


@pytest.mark.asyncio
async def test_different_administrator_approves_and_self_approval_is_rejected(
    client, admin_headers, db_session
):
    case_id, run_id = await _create_assessed_case(client, db_session, admin_headers)
    requested = await _request_override(client, case_id, admin_headers)
    assert requested.status_code == 201
    override_id = requested.json()["id"]

    self_approval = await client.post(
        f"/api/v1/cases/risk-overrides/{override_id}/approve",
        json={},
        headers=admin_headers,
    )
    assert self_approval.status_code == 403

    reviewer, reviewer_headers = await _create_user(
        client, db_session, "Independent Administrator", "ADMINISTRATOR"
    )
    reviewer_id = reviewer.id
    approved = await client.post(
        f"/api/v1/cases/risk-overrides/{override_id}/approve",
        json={"decision_reason": "Independent review completed."},
        headers=reviewer_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approved_by"] == reviewer.id
    assert approved.json()["requested_by"] != approved.json()["approved_by"]
    assert approved.json()["decided_at"]

    db_session.expire_all()
    case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        )
    ).scalar_one()
    analysis = (
        await db_session.execute(
            select(CaseAnalysis).where(CaseAnalysis.case_id == case_id)
        )
    ).scalar_one()
    run = (
        await db_session.execute(
            select(CaseAnalysisRun).where(CaseAnalysisRun.id == run_id)
        )
    ).scalar_one()
    assert case.final_risk_level == "LOW_RISK"
    assert case.trust_score == 18.0
    assert analysis.final_risk_level == "LOW_RISK"
    assert analysis.trust_score == 18.0
    assert analysis.risk_breakdown["manual_override"]["override_id"] == override_id
    assert run.risk_level == "HIGH_FRAUD_RISK"
    assert run.effective_risk_level == "HIGH_FRAUD_RISK"

    accepted_override = await latest_approved_manual_override(db_session, case_id)
    assert accepted_override is not None
    assert accepted_override.approved_by == reviewer_id
    assert await strongest_prior_assessment(
        db_session, case_id, after=accepted_override.decided_at
    ) == (None, None)

    actions = (
        await db_session.execute(
            select(AuditLog.action).where(AuditLog.resource == case_id)
        )
    ).scalars().all()
    assert "MANUAL_RISK_OVERRIDE_SELF_APPROVAL_REJECTED" in actions
    assert "MANUAL_RISK_OVERRIDE_APPROVED" in actions


@pytest.mark.asyncio
async def test_administrator_can_reject_request_and_audit_decision(
    client, admin_headers, db_session
):
    investigator, investigator_headers = await _create_user(
        client, db_session, "Rejection Requester", "INVESTIGATOR"
    )
    case_id, _run_id = await _create_assessed_case(
        client, db_session, admin_headers, assigned_to=investigator.id
    )
    requested = await _request_override(client, case_id, investigator_headers)
    override_id = requested.json()["id"]

    _officer, officer_headers = await _create_user(
        client, db_session, "Unauthorized Decision Maker", "VERIFICATION_OFFICER"
    )
    denied = await client.post(
        f"/api/v1/cases/risk-overrides/{override_id}/reject",
        json={"decision_reason": "Not authorized to decide."},
        headers=officer_headers,
    )
    assert denied.status_code == 403

    rejected = await client.post(
        f"/api/v1/cases/risk-overrides/{override_id}/reject",
        json={"decision_reason": "Evidence does not support the requested change."},
        headers=admin_headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["rejected_by"]
    assert rejected.json()["decided_at"]
    event = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "MANUAL_RISK_OVERRIDE_REJECTED",
                AuditLog.resource == case_id,
            )
        )
    ).scalars().first()
    assert event is not None
    assert event.status == "REJECTED"


@pytest.mark.asyncio
async def test_override_request_requires_a_meaningful_reason(client, admin_headers, db_session):
    case_id, _run_id = await _create_assessed_case(client, db_session, admin_headers)
    for reason in ("", "      ", "....!!!!!!"):
        response = await client.post(
            f"/api/v1/cases/{case_id}/risk-overrides",
            json={"requested_risk_level": "LOW_RISK", "reason": reason},
            headers=admin_headers,
        )
        assert response.status_code == 422
    assert (
        await db_session.execute(
            select(ManualRiskOverride.id).where(ManualRiskOverride.case_id == case_id)
        )
    ).scalars().all() == []


@pytest.mark.asyncio
async def test_holds_retention_and_deleted_cases_block_override_requests_and_approval(
    client, admin_headers, db_session
):
    held_case_id, _ = await _create_assessed_case(client, db_session, admin_headers)
    held_case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == held_case_id)
        )
    ).scalar_one()
    held_case.legal_hold = True
    await db_session.commit()
    held_request = await _request_override(client, held_case_id, admin_headers)
    assert held_request.status_code == 423

    retained_case_id, _ = await _create_assessed_case(client, db_session, admin_headers)
    retained_case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == retained_case_id)
        )
    ).scalar_one()
    retained_case.retention_expires_at = datetime.now(timezone.utc) + timedelta(days=2)
    await db_session.commit()
    retained_request = await _request_override(client, retained_case_id, admin_headers)
    assert retained_request.status_code == 409

    deleted_case_id, _ = await _create_assessed_case(client, db_session, admin_headers)
    deleted_case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == deleted_case_id)
        )
    ).scalar_one()
    deleted_case.is_deleted = True
    deleted_case.deletion_status = "COMPLETE"
    await db_session.commit()
    deleted_request = await _request_override(client, deleted_case_id, admin_headers)
    assert deleted_request.status_code == 410

    pending_case_id, _ = await _create_assessed_case(client, db_session, admin_headers)
    pending_request = await _request_override(client, pending_case_id, admin_headers)
    assert pending_request.status_code == 201
    reviewer, reviewer_headers = await _create_user(
        client, db_session, "Hold Reviewer", "ADMINISTRATOR"
    )
    pending_case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == pending_case_id)
        )
    ).scalar_one()
    pending_case.legal_hold = True
    await db_session.commit()
    blocked_approval = await client.post(
        f"/api/v1/cases/risk-overrides/{pending_request.json()['id']}/approve",
        json={},
        headers=reviewer_headers,
    )
    assert blocked_approval.status_code == 423
    stored = (
        await db_session.execute(
            select(ManualRiskOverride).where(
                ManualRiskOverride.id == pending_request.json()["id"]
            )
        )
    ).scalar_one()
    assert stored.status == "PENDING"
    blocked_actions = (
        await db_session.execute(
            select(AuditLog.action).where(
                AuditLog.resource == pending_case_id
            )
        )
    ).scalars().all()
    assert "MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED" in blocked_actions

    evidence_held_case_id, _ = await _create_assessed_case(client, db_session, admin_headers)
    held_document = Document(
        case_id=evidence_held_case_id,
        original_filename="held-evidence.pdf",
        storage_path="test/held-evidence.pdf",
        mime_type="application/pdf",
        file_size=1,
        sha256_hash="a" * 64,
        legal_hold=True,
    )
    db_session.add(held_document)
    await db_session.commit()
    evidence_hold_request = await _request_override(
        client, evidence_held_case_id, admin_headers
    )
    assert evidence_hold_request.status_code == 423


@pytest.mark.asyncio
async def test_request_rolls_back_if_audit_recording_fails(
    client, admin_headers, db_session, monkeypatch
):
    case_id, _run_id = await _create_assessed_case(client, db_session, admin_headers)
    original_log_event = audit_service.log_event

    async def fail_request_audit(db, *args, **kwargs):
        if kwargs.get("action") == "MANUAL_RISK_OVERRIDE_REQUESTED":
            raise RuntimeError("Injected request audit failure")
        return await original_log_event(db, *args, **kwargs)

    monkeypatch.setattr(audit_service, "log_event", fail_request_audit)
    with pytest.raises(RuntimeError, match="Injected request audit failure"):
        await _request_override(client, case_id, admin_headers)

    db_session.expire_all()
    assert (
        await db_session.execute(
            select(ManualRiskOverride.id).where(ManualRiskOverride.case_id == case_id)
        )
    ).scalars().all() == []


@pytest.mark.asyncio
async def test_approval_rolls_back_case_and_request_when_audit_fails(
    client, admin_headers, db_session, monkeypatch
):
    case_id, run_id = await _create_assessed_case(client, db_session, admin_headers)
    requested = await _request_override(client, case_id, admin_headers)
    reviewer, reviewer_headers = await _create_user(
        client, db_session, "Rollback Reviewer", "ADMINISTRATOR"
    )
    original_log_event = audit_service.log_event

    async def fail_approval_audit(db, *args, **kwargs):
        if kwargs.get("action") == "MANUAL_RISK_OVERRIDE_APPROVED":
            raise RuntimeError("Injected approval audit failure")
        return await original_log_event(db, *args, **kwargs)

    monkeypatch.setattr(audit_service, "log_event", fail_approval_audit)
    with pytest.raises(RuntimeError, match="Injected approval audit failure"):
        await client.post(
            f"/api/v1/cases/risk-overrides/{requested.json()['id']}/approve",
            json={},
            headers=reviewer_headers,
        )

    db_session.expire_all()
    case = (
        await db_session.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        )
    ).scalar_one()
    override = (
        await db_session.execute(
            select(ManualRiskOverride).where(
                ManualRiskOverride.id == requested.json()["id"]
            )
        )
    ).scalar_one()
    run = (
        await db_session.execute(
            select(CaseAnalysisRun).where(CaseAnalysisRun.id == run_id)
        )
    ).scalar_one()
    assert case.final_risk_level == "HIGH_FRAUD_RISK"
    assert override.status == "PENDING"
    assert override.approved_by is None
    assert run.effective_risk_level == "HIGH_FRAUD_RISK"
