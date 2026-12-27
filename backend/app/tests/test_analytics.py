import secrets
from typing import Dict, Optional, Tuple

import pytest

from app.models.case import ScreeningCase


from app.tests.auth_test_helpers import login_with_email_otp

async def _create_scoped_investigator(client, admin_headers) -> Tuple[str, Dict[str, str]]:
    """Create an isolated investigator user so case_scope restricts analytics cleanly per test."""
    inv_email = f"anl_{secrets.token_hex(4)}@sentinel.gov.in"
    inv_pw = f"Anl!{secrets.token_hex(8)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Analytics Audit Tester", "email": inv_email, "password": inv_pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    assert reg.status_code == 200
    inv_id = reg.json()["id"]

    login = await login_with_email_otp(client, inv_email, inv_pw)
    assert login.status_code == 200
    return inv_id, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _seed_case(
    db_session,
    *,
    case_id: str,
    created_by: str,
    status: str,
    final_risk_level: str,
    trust_score: Optional[float],
) -> None:
    db_session.add(
        ScreeningCase(
            case_id=case_id,
            title=case_id,
            created_by=created_by,
            status=status,
            final_risk_level=final_risk_level,
            trust_score=trust_score,
        )
    )


@pytest.mark.asyncio
async def test_analytics_empty_database_returns_null_average_and_zero_counts(client, admin_headers):
    _, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["has_data"] is False
    assert body["total_cases"] == 0
    assert body["processed_cases"] == 0
    assert body["pending_cases"] == 0
    assert body["queued_pending_cases"] == 0
    assert body["processing_cases"] == 0
    assert body["failed_cases"] == 0
    assert body["inconclusive_cases"] == 0
    assert body["high_risk_cases"] == 0
    assert body["scored_cases"] == 0
    assert body["average_trust_score"] is None
    assert body["status_distribution"] == {
        "COMPLETED": 0,
        "PENDING": 0,
        "PROCESSING": 0,
        "FAILED": 0,
    }
    assert body["risk_distribution"] == {
        "LOW_RISK": 0,
        "REQUIRES_REVIEW": 0,
        "SUSPICIOUS": 0,
        "HIGH_FRAUD_RISK": 0,
        "INCONCLUSIVE": 0,
        "PENDING": 0,
    }


@pytest.mark.asyncio
async def test_analytics_completed_low_risk_and_inconclusive_cases(client, admin_headers, db_session):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    await _seed_case(
        db_session,
        case_id=f"CAS-LOW-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="LOW_RISK",
        trust_score=86.0,
    )
    await db_session.commit()
    res_low = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res_low.status_code == 200
    low_body = res_low.json()
    assert low_body["has_data"] is True
    assert low_body["total_cases"] == 1
    assert low_body["processed_cases"] == 1
    assert low_body["scored_cases"] == 1
    assert low_body["average_trust_score"] == 86.0
    assert low_body["risk_distribution"]["LOW_RISK"] == 1
    assert low_body["status_distribution"]["COMPLETED"] == 1

    await _seed_case(
        db_session,
        case_id=f"CAS-INC-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="INCONCLUSIVE",
        trust_score=40.0,
    )
    await db_session.commit()

    res_both = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res_both.status_code == 200
    both_body = res_both.json()
    assert both_body["total_cases"] == 2
    assert both_body["processed_cases"] == 2
    assert both_body["pending_cases"] == 0
    assert both_body["inconclusive_cases"] == 1
    assert both_body["scored_cases"] == 2
    assert both_body["average_trust_score"] == 63.0
    assert both_body["risk_distribution"] == {
        "LOW_RISK": 1,
        "REQUIRES_REVIEW": 0,
        "SUSPICIOUS": 0,
        "HIGH_FRAUD_RISK": 0,
        "INCONCLUSIVE": 1,
        "PENDING": 0,
    }


@pytest.mark.asyncio
async def test_analytics_excludes_failed_cases_with_stale_low_or_high_risk(client, admin_headers, db_session):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    # Failed re-runs retaining prior completed risk labels and scores
    await _seed_case(
        db_session,
        case_id=f"CAS-F-LOW-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="FAILED",
        final_risk_level="LOW_RISK",
        trust_score=91.0,
    )
    await _seed_case(
        db_session,
        case_id=f"CAS-F-HIGH-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="FAILED",
        final_risk_level="HIGH_FRAUD_RISK",
        trust_score=14.0,
    )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 2
    assert body["processed_cases"] == 0
    assert body["pending_cases"] == 0
    assert body["failed_cases"] == 2
    assert body["high_risk_cases"] == 0
    assert body["scored_cases"] == 0
    assert body["average_trust_score"] is None
    assert body["status_distribution"] == {
        "COMPLETED": 0,
        "PENDING": 0,
        "PROCESSING": 0,
        "FAILED": 2,
    }
    assert body["risk_distribution"] == {
        "LOW_RISK": 0,
        "REQUIRES_REVIEW": 0,
        "SUSPICIOUS": 0,
        "HIGH_FRAUD_RISK": 0,
        "INCONCLUSIVE": 0,
        "PENDING": 0,
    }


@pytest.mark.asyncio
async def test_analytics_pending_and_processing_remain_workflow_states(client, admin_headers, db_session):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    await _seed_case(
        db_session,
        case_id=f"CAS-P-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="PENDING",
        final_risk_level="LOW_RISK",
        trust_score=88.0,
    )
    await _seed_case(
        db_session,
        case_id=f"CAS-PR-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="PROCESSING",
        final_risk_level="HIGH_FRAUD_RISK",
        trust_score=12.0,
    )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 2
    assert body["processed_cases"] == 0
    assert body["pending_cases"] == 2
    assert body["queued_pending_cases"] == 1
    assert body["processing_cases"] == 1
    assert body["failed_cases"] == 0
    assert body["high_risk_cases"] == 0
    assert body["scored_cases"] == 0
    assert body["average_trust_score"] is None
    assert body["status_distribution"] == {
        "COMPLETED": 0,
        "PENDING": 1,
        "PROCESSING": 1,
        "FAILED": 0,
    }
    assert body["risk_distribution"] == {
        "LOW_RISK": 0,
        "REQUIRES_REVIEW": 0,
        "SUSPICIOUS": 0,
        "HIGH_FRAUD_RISK": 0,
        "INCONCLUSIVE": 0,
        "PENDING": 2,
    }


@pytest.mark.asyncio
async def test_analytics_mixed_completed_and_failed_reconciles_totals_without_double_counting(
    client, admin_headers, db_session
):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    rows = [
        ("COMPLETED", "LOW_RISK", 88.0),
        ("COMPLETED", "REQUIRES_REVIEW", 72.0),
        ("COMPLETED", "SUSPICIOUS", 48.0),
        ("COMPLETED", "HIGH_FRAUD_RISK", 24.0),
        ("COMPLETED", "INCONCLUSIVE", None),
        ("FAILED", "LOW_RISK", 95.0),
        ("FAILED", "HIGH_FRAUD_RISK", 10.0),
        ("PENDING", "REQUIRES_REVIEW", 70.0),
        ("PROCESSING", "INCONCLUSIVE", None),
    ]
    for idx, (st, risk, score) in enumerate(rows):
        await _seed_case(
            db_session,
            case_id=f"CAS-MIX-{idx}-{secrets.token_hex(2).upper()}",
            created_by=inv_id,
            status=st,
            final_risk_level=risk,
            trust_score=score,
        )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 9
    assert body["processed_cases"] == 5
    assert body["queued_pending_cases"] == 1
    assert body["processing_cases"] == 1
    assert body["pending_cases"] == 2
    assert body["failed_cases"] == 2
    assert (
        body["processed_cases"]
        + body["queued_pending_cases"]
        + body["processing_cases"]
        + body["failed_cases"]
        == body["total_cases"]
    )
    assert sum(body["status_distribution"].values()) == body["total_cases"]

    dist = body["risk_distribution"]
    assert dist == {
        "LOW_RISK": 1,
        "REQUIRES_REVIEW": 1,
        "SUSPICIOUS": 1,
        "HIGH_FRAUD_RISK": 1,
        "INCONCLUSIVE": 1,
        "PENDING": 2,
    }
    completed_outcomes_sum = (
        dist["LOW_RISK"]
        + dist["REQUIRES_REVIEW"]
        + dist["SUSPICIOUS"]
        + dist["HIGH_FRAUD_RISK"]
        + dist["INCONCLUSIVE"]
    )
    assert completed_outcomes_sum == body["processed_cases"] == 5
    assert body["high_risk_cases"] == 1
    assert body["inconclusive_cases"] == 1
    assert body["scored_cases"] == 4
    assert body["average_trust_score"] == 58.0


@pytest.mark.asyncio
async def test_analytics_all_completed_null_scores_returns_null_average(client, admin_headers, db_session):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    await _seed_case(
        db_session,
        case_id=f"CAS-NULL1-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="INCONCLUSIVE",
        trust_score=None,
    )
    await _seed_case(
        db_session,
        case_id=f"CAS-NULL2-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="REQUIRES_REVIEW",
        trust_score=None,
    )
    # Failed case carrying old score must not contaminate completed average
    await _seed_case(
        db_session,
        case_id=f"CAS-NULL-F-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="FAILED",
        final_risk_level="LOW_RISK",
        trust_score=93.0,
    )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 3
    assert body["processed_cases"] == 2
    assert body["failed_cases"] == 1
    assert body["scored_cases"] == 0
    assert body["average_trust_score"] is None


@pytest.mark.asyncio
async def test_analytics_preserves_genuine_zero_average_trust_score(client, admin_headers, db_session):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    await _seed_case(
        db_session,
        case_id=f"CAS-ZERO-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="INCONCLUSIVE",
        trust_score=0.0,
    )
    await _seed_case(
        db_session,
        case_id=f"CAS-NULL-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="INCONCLUSIVE",
        trust_score=None,
    )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 2
    assert body["processed_cases"] == 2
    assert body["scored_cases"] == 1
    assert body["average_trust_score"] == 0.0
    assert body["average_trust_score"] is not None


@pytest.mark.asyncio
async def test_analytics_tracks_unrecognized_completed_risk_classification_under_other(
    client, admin_headers, db_session
):
    inv_id, inv_hdr = await _create_scoped_investigator(client, admin_headers)

    await _seed_case(
        db_session,
        case_id=f"CAS-LEG-{secrets.token_hex(3).upper()}",
        created_by=inv_id,
        status="COMPLETED",
        final_risk_level="LEGACY_CUSTOM",
        trust_score=65.0,
    )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    body = res.json()

    assert body["total_cases"] == 1
    assert body["processed_cases"] == 1
    assert body["scored_cases"] == 1
    assert body["average_trust_score"] == 65.0
    assert body["risk_distribution"] == {
        "LOW_RISK": 0,
        "REQUIRES_REVIEW": 0,
        "SUSPICIOUS": 0,
        "HIGH_FRAUD_RISK": 0,
        "INCONCLUSIVE": 0,
        "PENDING": 0,
        "OTHER": 1,
    }
