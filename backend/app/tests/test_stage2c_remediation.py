"""Stage 2C remediation regression tests.

Covers:
1. Safe `points_earned` parsing so hostile or malformed values can never raise
   or add trust points.
2. Fail-closed database dialect resolution in `withdraw_biometric_consent`.
"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.schemas.consent import (
    _analysis_has_biometric_residuals,
    parse_safe_non_negative_float,
    parse_safe_points_earned,
    sanitize_risk_breakdown_for_withdrawn_read,
)
from app.services.security.consent_service import (
    ConsentService,
    _SUPPORTED_WITHDRAWAL_DIALECTS,
    resolve_session_dialect_name,
)


# ---------------------------------------------------------------------------
# 1. Safe numeric handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [None, "", "   ", "not-a-number", "NaN", "inf", "-inf", True, False, [], {}, object(), "-5", -5.0],
)
def test_parse_safe_points_earned_never_returns_positive_for_invalid_input(value):
    assert parse_safe_points_earned(value) == 0.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5, 5.0),
        (2.5, 2.5),
        ("12.5", 12.5),
        (" 4 ", 4.0),
        ("1e2", 100.0),
    ],
)
def test_parse_safe_points_earned_accepts_numeric_values(value, expected):
    assert parse_safe_points_earned(value) == expected


def test_invalid_points_earned_does_not_raise_or_mark_biometric_residuals():
    risk = {
        "evidence_checks": [
            {
                "check_id": "face_comparison",
                "availability": "NOT_APPLICABLE",
                "normalized_score": None,
                "points_earned": "not-a-number",
            }
        ]
    }
    assert _analysis_has_biometric_residuals({}, {}, risk) is False


def test_numeric_string_points_earned_still_detected_as_residual():
    risk = {"evidence_checks": [{"check_id": "synthetic_media_fft", "points_earned": "7.5"}]}
    assert _analysis_has_biometric_residuals({}, {}, risk) is True


def test_invalid_points_earned_does_not_strip_or_raise_on_read():
    risk = {
        "risk_level": "LOW_RISK",
        "final_trust_score": 88.0,
        "evidence_checks": [
            {
                "check_id": "face_comparison",
                "availability": "NOT_APPLICABLE",
                "normalized_score": None,
                "points_earned": "bogus",
            }
        ],
    }
    out = sanitize_risk_breakdown_for_withdrawn_read(risk)
    # Invalid input must not be read as positive evidence, and must not raise.
    assert out["risk_level"] == "LOW_RISK"
    assert out["final_trust_score"] == 88.0
    # Biometric checks are still neutralized on the withdrawn read path.
    assert out["evidence_checks"][0]["points_earned"] == 0.0


@pytest.mark.parametrize(
    "value",
    [None, "", "   ", "bogus", True, False, float("nan"), float("inf"), float("-inf"), -1, "-2.5", []],
)
def test_parse_safe_non_negative_float_normalizes_invalid_to_zero(value):
    assert parse_safe_non_negative_float(value) == 0.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0.0), (7.5, 7.5), ("3", 3.0), (" 2.25 ", 2.25), ("1e1", 10.0)],
)
def test_parse_safe_non_negative_float_accepts_valid_numbers(value, expected):
    assert parse_safe_non_negative_float(value) == expected


@pytest.mark.parametrize(
    "bad_score",
    [None, "", "bogus", True, float("nan"), float("inf"), -4.0, "-4"],
)
def test_invalid_pillar_score_does_not_strip_or_award(bad_score):
    risk = {
        "risk_level": "LOW_RISK",
        "final_trust_score": 91.0,
        "pillars": [
            {"name": "FACE_CONSISTENCY", "score": bad_score, "status": "NOT_APPLICABLE"},
        ],
    }
    out = sanitize_risk_breakdown_for_withdrawn_read(risk)
    assert out["final_trust_score"] == 91.0
    assert out["risk_level"] == "LOW_RISK"
    assert out["pillars"][0]["score"] == 0.0


def test_valid_pillar_score_string_still_detected_as_residual():
    risk = {
        "risk_level": "LOW_RISK",
        "final_trust_score": 91.0,
        "pillars": [
            {"name": "FACE_CONSISTENCY", "score": "12.5", "status": "NOT_APPLICABLE"},
        ],
    }
    out = sanitize_risk_breakdown_for_withdrawn_read(risk)
    assert out["risk_level"] == "REQUIRES_REVIEW"
    assert out["final_trust_score"] is None
    assert out["pillars"][0]["score"] == 0.0


def test_invalid_pillar_and_check_payloads_do_not_raise():
    risk = {
        "evidence_checks": [{"check_id": "ela_tampering", "points_earned": {"bad": "type"}}],
        "pillars": [{"name": "DOCUMENT_INTEGRITY", "score": "4.0", "status": "PASSED"}],
    }
    out = sanitize_risk_breakdown_for_withdrawn_read(risk)
    assert isinstance(out, dict)


# ---------------------------------------------------------------------------
# 2. Database bind handling
# ---------------------------------------------------------------------------


class _StubBind:
    def __init__(self, dialect_name):
        self.dialect = SimpleNamespace(name=dialect_name)


class _StubSession:
    """Minimal session double that records whether execute() was reached."""

    def __init__(self, dialect_name, *, use_get_bind=False):
        self.bind = None if use_get_bind else _StubBind(dialect_name)
        self._dialect_name = dialect_name
        self.execute_called = False

    def get_bind(self):
        return _StubBind(self._dialect_name)

    async def execute(self, *args, **kwargs):
        self.execute_called = True
        raise AssertionError("execute() must not run when the dialect is unresolved")


def test_supported_dialects_are_sqlite_and_postgresql():
    assert _SUPPORTED_WITHDRAWAL_DIALECTS == frozenset({"sqlite", "postgresql"})


def test_resolve_dialect_reads_bind():
    assert resolve_session_dialect_name(_StubSession("postgresql")) == "postgresql"


def test_resolve_dialect_falls_back_to_get_bind():
    stubbed = _StubSession("sqlite", use_get_bind=True)
    assert resolve_session_dialect_name(stubbed) == "sqlite"


def test_resolve_dialect_returns_none_when_unbound():
    class _Unbound:
        bind = None

    assert resolve_session_dialect_name(_Unbound()) is None


def test_resolve_dialect_returns_none_when_name_is_not_a_string():
    assert resolve_session_dialect_name(_StubSession(None)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("dialect_name", [None, "mysql", "oracle"])
async def test_withdraw_fails_closed_when_dialect_is_unsafe_or_unknown(dialect_name):
    db = _StubSession(dialect_name)
    with pytest.raises(HTTPException) as exc_info:
        await ConsentService.withdraw_biometric_consent(db, case_id="case-rem-1", actor_user=None)
    assert exc_info.value.status_code == 503
    assert db.execute_called is False


@pytest.mark.asyncio
async def test_withdraw_does_not_guess_sqlite_for_unbound_session():
    class _Unbound:
        bind = None
        execute_called = False

        async def execute(self, *args, **kwargs):
            self.execute_called = True
            raise AssertionError("execute() must not run for an unbound session")

    db = _Unbound()
    with pytest.raises(HTTPException) as exc_info:
        await ConsentService.withdraw_biometric_consent(db, case_id="case-rem-2", actor_user=None)
    assert exc_info.value.status_code == 503
    assert db.execute_called is False


@pytest.mark.asyncio
async def test_resolve_dialect_on_real_sqlite_session_is_sqlite(db_session):
    assert resolve_session_dialect_name(db_session) == "sqlite"


# ---------------------------------------------------------------------------
# 3. Post-pipeline lock validation must also fail closed
# ---------------------------------------------------------------------------


class _RecordingSession:
    def __init__(self, dialect_name):
        self.bind = _StubBind(dialect_name)
        self.rollback_called = False
        self.execute_called = False

    async def rollback(self):
        self.rollback_called = True

    async def execute(self, *args, **kwargs):
        self.execute_called = True
        raise AssertionError("execute() must not run when the dialect is unresolved")


def _snapshot_stub():
    return SimpleNamespace(
        biometric_processing_allowed=True,
        raw_consent_status="GRANTED",
        raw_consent_granted=True,
        biometric_consent_version=1,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("dialect_name", [None, "mysql", "oracle"])
async def test_lock_validate_fails_closed_on_unknown_dialect(dialect_name):
    db = _RecordingSession(dialect_name)
    with pytest.raises(HTTPException) as exc_info:
        await ConsentService.lock_and_validate_screening_consent(
            db, case_id="case-lock-1", snapshot=_snapshot_stub()
        )
    assert exc_info.value.status_code == 503
    assert db.rollback_called is False
    assert db.execute_called is False


@pytest.mark.asyncio
async def test_lock_validate_fails_closed_for_unbound_session():
    class _Unbound:
        bind = None
        rollback_called = False
        execute_called = False

        async def rollback(self):
            self.rollback_called = True

        async def execute(self, *args, **kwargs):
            self.execute_called = True
            raise AssertionError("execute() must not run for an unbound session")

    db = _Unbound()
    with pytest.raises(HTTPException) as exc_info:
        await ConsentService.lock_and_validate_screening_consent(
            db, case_id="case-lock-2", snapshot=_snapshot_stub()
        )
    assert exc_info.value.status_code == 503
    assert db.rollback_called is False
    assert db.execute_called is False
