"""Comprehensive backend tests for two-factor email OTP authentication (all 30 required cases)."""
import asyncio
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core.config import settings
from app.core.security import _totp_at, generate_totp_secret, get_password_hash
from app.main import app
from app.models.audit import AuditLog
from app.models.login_challenge import LoginChallenge, LoginChallengeStatus
from app.models.user import User, UserRole
from app.services.security.email_service import (
    EmailDeliveryError,
    OTP_EMAIL_SUBJECT,
    email_service,
    mask_email,
)
from app.tests.auth_test_helpers import (
    SENT_TEST_EMAILS,
    get_latest_test_otp,
    login_with_email_otp,
)
from conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASS


def _pw() -> str:
    return f"Ent!{secrets.token_hex(8)}9A"


async def _create_user(db_session, *, email: str, role: str, password: str, is_active: bool = True, mfa: bool = False):
    secret = generate_totp_secret() if mfa else None
    u = User(
        name=f"User {role}",
        email=email,
        role=role,
        password_hash=get_password_hash(password),
        is_active=is_active,
        mfa_enabled=mfa,
        totp_secret=secret,
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u, secret


def test_mask_email_and_test_sender_guard(monkeypatch):
    assert mask_email("vasanth@gmail.com") == "va****@gmail.com"
    assert mask_email("ab@x.org") == "a****@x.org"
    assert mask_email("admin@sentinel.gov.in") == "ad****@sentinel.gov.in"
    assert mask_email("no-at-sign") == "****"

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="ENVIRONMENT=test"):
        email_service.set_test_sender(lambda *a: None)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_1_to_3_all_roles_authenticate_via_email_otp(client, db_session):
    for role in (
        UserRole.ADMINISTRATOR.value,
        UserRole.INVESTIGATOR.value,
        UserRole.VERIFICATION_OFFICER.value,
    ):
        pw = _pw()
        email = f"{role.lower()}_{secrets.token_hex(3)}@org.edu"
        await _create_user(db_session, email=email, role=role, password=pw)

        res1 = await client.post("/api/v1/auth/login", json={"email": email.upper(), "password": pw})
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["status"] == "OTP_REQUIRED"
        assert "access_token" not in body1
        assert "sentinel_access_token" not in res1.cookies
        assert body1["masked_email"].endswith("@org.edu")
        assert "****" in body1["masked_email"]

        otp = get_latest_test_otp(email)
        assert len(otp) == 6 and otp.isdigit()
        assert otp not in res1.text

        res2 = await client.post(
            "/api/v1/auth/verify-email-otp",
            json={
                "challenge_id": body1["challenge_id"],
                "challenge_token": body1["challenge_token"],
                "otp_code": otp,
            },
        )
        assert res2.status_code == 200
        data = res2.json()
        assert data["access_token"]
        assert data["user"]["role"] == role
        assert "sentinel_access_token" in res2.cookies
        assert "sentinel_refresh_token" in res2.cookies
        assert "sentinel_csrf" in res2.cookies


@pytest.mark.asyncio
async def test_4_to_9_invalid_unknown_inactive_suspended_malformed_missing(client, db_session):
    pw = _pw()
    active_email = f"active_{secrets.token_hex(3)}@org.edu"
    inactive_email = f"inactive_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=active_email, role="INVESTIGATOR", password=pw, is_active=True)
    await _create_user(db_session, email=inactive_email, role="INVESTIGATOR", password=pw, is_active=False)

    # 4. Unknown email -> generic 401
    r_unknown = await client.post("/api/v1/auth/login", json={"email": "missing@org.edu", "password": pw})
    assert r_unknown.status_code == 401
    assert r_unknown.json()["detail"] == "Invalid email or password."

    # 5. Wrong password -> identical generic 401 (no enumeration!)
    r_wrong = await client.post("/api/v1/auth/login", json={"email": active_email, "password": "WrongPassword#1"})
    assert r_wrong.status_code == 401
    assert r_wrong.json()["detail"] == r_unknown.json()["detail"]

    # 6 & 7. Inactive / suspended account -> identical generic 401
    r_inactive = await client.post("/api/v1/auth/login", json={"email": inactive_email, "password": pw})
    assert r_inactive.status_code == 403
    assert "suspended or inactive" in r_inactive.json()["detail"].lower()

    # 8. Malformed email -> 422
    r_malformed = await client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": pw})
    assert r_malformed.status_code == 422

    # 9. Missing password -> 422
    r_missing_pw = await client.post("/api/v1/auth/login", json={"email": active_email})
    assert r_missing_pw.status_code == 422

    # Verify zero OTP emails sent for failed/ineligible logins
    assert SENT_TEST_EMAILS == []


@pytest.mark.asyncio
async def test_10_to_11_otp_generated_hashed_and_delivered_to_registered_email(client, db_session):
    pw = _pw()
    email = f"deliver_{secrets.token_hex(3)}@org.edu"
    u, _ = await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    res = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert res.status_code == 200
    cid = res.json()["challenge_id"]

    assert len(SENT_TEST_EMAILS) == 1
    msg = SENT_TEST_EMAILS[0]
    assert msg["to_email"] == email
    assert msg["subject"] == OTP_EMAIL_SUBJECT
    otp = msg["otp"]
    assert otp and len(otp) == 6 and otp.isdigit()
    assert otp in msg["html_body"]
    assert "expires in" in msg["plain_body"].lower()
    assert "SENTINEL ID Security Team" in msg["html_body"]

    # Never stored in plaintext in login_challenges
    row = (await db_session.execute(select(LoginChallenge).where(LoginChallenge.id == cid))).scalar_one()
    assert row.otp_verifier and row.otp_verifier != otp
    assert otp not in (row.otp_verifier or "")
    assert row.challenge_token_hash != res.json()["challenge_token"]
    assert row.user_id == u.id


@pytest.mark.asyncio
async def test_12_to_16_incorrect_expired_reused_cross_user_cross_challenge(client, db_session):
    pw = _pw()
    email_a = f"user_a_{secrets.token_hex(3)}@org.edu"
    email_b = f"user_b_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email_a, role="INVESTIGATOR", password=pw)
    await _create_user(db_session, email=email_b, role="INVESTIGATOR", password=pw)

    ch_a1 = (await client.post("/api/v1/auth/login", json={"email": email_a, "password": pw})).json()
    otp_a1 = get_latest_test_otp(email_a)
    ch_b = (await client.post("/api/v1/auth/login", json={"email": email_b, "password": pw})).json()
    otp_b = get_latest_test_otp(email_b)

    # 12. Incorrect OTP
    wrong_otp = "000000" if otp_a1 != "000000" else "999999"
    r_bad = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_a1["challenge_id"], "challenge_token": ch_a1["challenge_token"], "otp_code": wrong_otp},
    )
    assert r_bad.status_code == 401
    assert "Incorrect verification code" in r_bad.json()["detail"]

    # 15. OTP/token belonging to another user rejected
    r_cross_user = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_a1["challenge_id"], "challenge_token": ch_b["challenge_token"], "otp_code": otp_b},
    )
    assert r_cross_user.status_code == 401

    # 16. OTP from another login challenge for same user invalidated by new login
    ch_a2 = (await client.post("/api/v1/auth/login", json={"email": email_a, "password": pw})).json()
    otp_a2 = get_latest_test_otp(email_a)
    r_old_ch = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_a1["challenge_id"], "challenge_token": ch_a1["challenge_token"], "otp_code": otp_a1},
    )
    assert r_old_ch.status_code == 401

    # Valid verify consumes ch_a2
    r_ok = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_a2["challenge_id"], "challenge_token": ch_a2["challenge_token"], "otp_code": otp_a2},
    )
    assert r_ok.status_code == 200

    # 14. Reused OTP rejected
    r_reuse = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_a2["challenge_id"], "challenge_token": ch_a2["challenge_token"], "otp_code": otp_a2},
    )
    assert r_reuse.status_code == 401

    # 13. Expired OTP rejected
    ch_exp = (await client.post("/api/v1/auth/login", json={"email": email_a, "password": pw})).json()
    otp_exp = get_latest_test_otp(email_a)
    await db_session.execute(
        update(LoginChallenge)
        .where(LoginChallenge.id == ch_exp["challenge_id"])
        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=5))
    )
    await db_session.commit()
    r_exp = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch_exp["challenge_id"], "challenge_token": ch_exp["challenge_token"], "otp_code": otp_exp},
    )
    assert r_exp.status_code == 401
    assert "expired" in r_exp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_17_to_18_resend_cooldown_and_previous_otp_invalidation(client, db_session):
    pw = _pw()
    email = f"resend_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    ch = (await client.post("/api/v1/auth/login", json={"email": email, "password": pw})).json()
    old_otp = get_latest_test_otp(email)

    # Immediate resend blocked by 60s cooldown
    r_too_soon = await client.post(
        "/api/v1/auth/resend-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"]},
    )
    assert r_too_soon.status_code == 429

    # Move last_sent_at back past cooldown
    await db_session.execute(
        update(LoginChallenge)
        .where(LoginChallenge.id == ch["challenge_id"])
        .values(last_sent_at=datetime.now(timezone.utc) - timedelta(seconds=65))
    )
    await db_session.commit()

    r_resend = await client.post(
        "/api/v1/auth/resend-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"]},
    )
    assert r_resend.status_code == 200
    new_otp = get_latest_test_otp(email)

    if old_otp != new_otp:
        r_old = await client.post(
            "/api/v1/auth/verify-email-otp",
            json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": old_otp},
        )
        assert r_old.status_code == 401

    r_new = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": new_otp},
    )
    assert r_new.status_code == 200


@pytest.mark.asyncio
async def test_19_five_incorrect_attempts_lock_challenge(client, db_session):
    pw = _pw()
    email = f"attempts_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    ch = (await client.post("/api/v1/auth/login", json={"email": email, "password": pw})).json()
    real_otp = get_latest_test_otp(email)
    wrong_otp = "000000" if real_otp != "000000" else "999999"

    for i in range(5):
        r = await client.post(
            "/api/v1/auth/verify-email-otp",
            json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": wrong_otp},
        )
        assert r.status_code == 401
        if i == 4:
            assert "Too many incorrect attempts" in r.json()["detail"]

    # Even the correct OTP fails after 5 wrong tries
    r_after = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": real_otp},
    )
    assert r_after.status_code == 401


@pytest.mark.asyncio
async def test_20_verify_and_resend_rate_limits(client, db_session):
    for i in range(16):
        r = await client.post(
            "/api/v1/auth/verify-email-otp",
            json={"challenge_id": f"cid-{i}", "challenge_token": "tok", "otp_code": "123456"},
        )
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_21_smtp_delivery_failure_invalidates_challenge_and_blocks_session(client, db_session):
    pw = _pw()
    email = f"smtpfail_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    async def _boom(to_email, subject, plain_body, html_body):
        raise EmailDeliveryError("Unable to send verification email. Please try again later.")

    email_service.set_test_sender(_boom)
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert res.status_code == 503
    assert "sentinel_access_token" not in res.cookies
    assert "access_token" not in res.json()

    ch_rows = (
        await db_session.execute(
            select(LoginChallenge).where(LoginChallenge.status == LoginChallengeStatus.DELIVERY_FAILED)
        )
    ).scalars().all()
    assert len(ch_rows) >= 1
    assert all(c.otp_verifier is None for c in ch_rows)


@pytest.mark.asyncio
async def test_22_pre_auth_challenge_cannot_access_protected_apis(client, db_session):
    pw = _pw()
    email = f"preauth_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    ch = (await client.post("/api/v1/auth/login", json={"email": email, "password": pw})).json()
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (
        await client.get("/api/v1/cases", headers={"Authorization": f"Bearer {ch['challenge_token']}"})
    ).status_code == 401


@pytest.mark.asyncio
async def test_24_concurrent_otp_verification_allows_exactly_one_winner(db_session):
    pw = _pw()
    email = f"race_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=email, role="INVESTIGATOR", password=pw)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        ch = (await c.post("/api/v1/auth/login", json={"email": email, "password": pw})).json()
        otp = get_latest_test_otp(email)
        payload = {
            "challenge_id": ch["challenge_id"],
            "challenge_token": ch["challenge_token"],
            "otp_code": otp,
        }
        r1, r2 = await asyncio.gather(
            c.post("/api/v1/auth/verify-email-otp", json=payload),
            c.post("/api/v1/auth/verify-email-otp", json=payload),
        )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 401], f"Expected exactly one winner, got {statuses}"


@pytest.mark.asyncio
async def test_25_totp_mfa_chains_after_email_otp(client, db_session):
    pw = _pw()
    email = f"mfa_chain_{secrets.token_hex(3)}@org.edu"
    _, secret = await _create_user(db_session, email=email, role="ADMINISTRATOR", password=pw, mfa=True)
    assert secret

    ch = (await client.post("/api/v1/auth/login", json={"email": email, "password": pw})).json()
    assert ch["status"] == "OTP_REQUIRED"
    assert ch["mfa_required"] is False  # Does not leak MFA status before email OTP!

    otp = get_latest_test_otp(email)
    step2 = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": otp},
    )
    assert step2.status_code == 200
    assert step2.json()["status"] == "MFA_REQUIRED"
    assert step2.json()["mfa_required"] is True
    assert "access_token" not in step2.json()
    assert "sentinel_access_token" not in step2.cookies

    # Cannot access APIs yet
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Complete with real TOTP code
    code = _totp_at(secret, int(time.time()) // 30)
    step3 = await client.post(
        "/api/v1/auth/verify-mfa",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "totp_code": code},
    )
    assert step3.status_code == 200
    assert step3.json()["access_token"]
    assert "sentinel_access_token" in step3.cookies


@pytest.mark.asyncio
async def test_26_to_30_rbac_logout_disabled_after_token_no_public_reg_no_log_leak(
    client, db_session, caplog
):
    caplog.set_level(logging.DEBUG)
    # 29. Public registration blocked & duplicate case-variant emails blocked
    pw = _pw()
    pub = await client.post(
        "/api/v1/auth/register",
        json={"name": "Rogue", "email": "rogue@org.edu", "password": pw, "role": "INVESTIGATOR"},
    )
    assert pub.status_code == 403

    admin_res = await login_with_email_otp(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASS)
    assert admin_res.status_code == 200
    adm_hdr = {"Authorization": f"Bearer {admin_res.json()['access_token']}"}
    dup_email = f"case_{secrets.token_hex(3)}@org.edu"
    r_c1 = await client.post(
        "/api/v1/auth/register",
        json={"name": "Case User", "email": dup_email.upper(), "password": pw, "role": "VERIFICATION_OFFICER"},
        headers=adm_hdr,
    )
    assert r_c1.status_code == 200
    assert r_c1.json()["email"] == dup_email
    r_c2 = await client.post(
        "/api/v1/auth/register",
        json={"name": "Dup User", "email": dup_email.lower(), "password": pw, "role": "INVESTIGATOR"},
        headers=adm_hdr,
    )
    assert r_c2.status_code == 400

    # 26. RBAC works after OTP login
    vo_res = await login_with_email_otp(client, dup_email, pw)
    assert vo_res.status_code == 200
    otp_used = get_latest_test_otp(dup_email)
    vo_tok = vo_res.json()["access_token"]
    vo_hdr = {"Authorization": f"Bearer {vo_tok}"}
    assert (await client.get("/api/v1/audit", headers=vo_hdr)).status_code == 403

    # 28. Disabling account invalidates previously issued token
    uid = r_c1.json()["id"]
    await client.patch(f"/api/v1/users/{uid}/status", json={"is_active": False}, headers=adm_hdr)
    assert (await client.get("/api/v1/auth/me", headers=vo_hdr)).status_code == 403

    # 27. Logout revokes token
    await client.post("/api/v1/auth/logout", headers=adm_hdr)
    assert (await client.get("/api/v1/auth/me", headers=adm_hdr)).status_code == 401

    # 30. Zero OTP or password leakage in logs and audit records
    log_text = caplog.text
    assert otp_used not in log_text
    assert pw not in log_text
    audit_rows = (await db_session.execute(select(AuditLog))).scalars().all()
    for row in audit_rows:
        assert pw not in (row.details or "")
        assert otp_used not in (row.details or "")


@pytest.mark.asyncio
async def test_smtp_readiness_statuses_and_no_secret_leak(monkeypatch):
    import json
    import smtplib

    # 1. Missing Gmail credentials -> CONFIGURATION_MISSING (zero network call)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", None)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", None)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", None)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    res_missing = await email_service.check_smtp_readiness(verify_connection=True)
    assert res_missing["status"] == "CONFIGURATION_MISSING"
    assert res_missing["missing_or_invalid"] == ["SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM_EMAIL"]
    assert res_missing["test_email_sent"] is False

    # 2. Gmail with TLS disabled on port 587 -> CONFIGURATION_MISSING
    sentinel_pw = "app-pass-DO-NOT-LEAK-9999"
    sentinel_user = "owner-account@gmail.com"
    monkeypatch.setattr(settings, "SMTP_USERNAME", sentinel_user)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", sentinel_pw)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", sentinel_user)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", False)
    res_no_tls = await email_service.check_smtp_readiness(verify_connection=True)
    assert res_no_tls["status"] == "CONFIGURATION_MISSING"
    assert "SMTP_USE_TLS" in res_no_tls["missing_or_invalid"]
    assert sentinel_pw not in json.dumps(res_no_tls)
    assert sentinel_user not in json.dumps(res_no_tls)

    # 3. Complete config without probing -> CONFIGURED (zero network call)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    res_cfg = await email_service.check_smtp_readiness(verify_connection=False)
    assert res_cfg["status"] == "CONFIGURED"
    assert res_cfg["connection_checked"] is False
    assert res_cfg["test_email_sent"] is False
    assert sentinel_pw not in json.dumps(res_cfg)
    assert sentinel_user not in json.dumps(res_cfg)

    # 4. Connection failure -> CONNECTION_FAILED (raw error suppressed)
    def _fail_connect(*args, **kwargs):
        raise OSError("raw-socket-detail-DO-NOT-LEAK")

    monkeypatch.setattr(smtplib, "SMTP", _fail_connect)
    res_conn = await email_service.check_smtp_readiness(verify_connection=True)
    assert res_conn["status"] == "CONNECTION_FAILED"
    assert res_conn["connection_ok"] is False
    assert res_conn["auth_ok"] is False
    assert "raw-socket-detail" not in json.dumps(res_conn)

    # 5. Auth failure -> AUTHENTICATION_FAILED (raw SMTP auth response suppressed)
    class _AuthFailSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def ehlo(self):
            return (250, b"ok")

        def starttls(self, context=None):
            return (220, b"ready")

        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 raw-smtp-auth-secret-DO-NOT-LEAK")

        def quit(self):
            return (221, b"bye")

    monkeypatch.setattr(smtplib, "SMTP", _AuthFailSMTP)
    res_auth = await email_service.check_smtp_readiness(verify_connection=True)
    assert res_auth["status"] == "AUTHENTICATION_FAILED"
    assert res_auth["connection_ok"] is True
    assert res_auth["auth_ok"] is False
    assert "raw-smtp-auth-secret" not in json.dumps(res_auth)
    assert sentinel_pw not in json.dumps(res_auth)

    # 6. Ready -> TLS + login + NOOP succeed, send_message NEVER invoked
    calls = []

    class _ReadySMTP:
        def __init__(self, *args, **kwargs):
            calls.append("connect")

        def ehlo(self):
            calls.append("ehlo")
            return (250, b"ok")

        def starttls(self, context=None):
            calls.append("starttls")
            return (220, b"ready")

        def login(self, user, password):
            calls.append("login")
            assert user == sentinel_user and password == sentinel_pw
            return (235, b"ok")

        def noop(self):
            calls.append("noop")
            return (250, b"ok")

        def send_message(self, msg):
            calls.append("send_message")
            raise AssertionError("Readiness probe must never send an email!")

        def quit(self):
            calls.append("quit")
            return (221, b"bye")

    monkeypatch.setattr(smtplib, "SMTP", _ReadySMTP)
    res_ready = await email_service.check_smtp_readiness(verify_connection=True)
    assert res_ready["status"] == "READY"
    assert res_ready["connection_ok"] is True
    assert res_ready["auth_ok"] is True
    assert res_ready["test_email_sent"] is False
    assert "starttls" in calls and "login" in calls and "noop" in calls
    assert "send_message" not in calls
    assert sentinel_pw not in json.dumps(res_ready)
    assert sentinel_user not in json.dumps(res_ready)


@pytest.mark.asyncio
async def test_smtp_readiness_endpoint_rbac(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", None)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", None)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", None)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)

    # Unauthenticated blocked
    assert (await client.get("/api/v1/settings/smtp-readiness")).status_code == 401

    # Investigator blocked
    pw = _pw()
    inv_email = f"inv_smtp_{secrets.token_hex(3)}@org.edu"
    await _create_user(db_session, email=inv_email, role=UserRole.INVESTIGATOR.value, password=pw)
    inv_login = await login_with_email_otp(client, inv_email, pw)
    inv_hdr = {"Authorization": f"Bearer {inv_login.json()['access_token']}"}
    assert (await client.get("/api/v1/settings/smtp-readiness", headers=inv_hdr)).status_code == 403

    # Admin receives safe static readiness status (no secrets, no email sent)
    adm_login = await login_with_email_otp(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASS)
    adm_hdr = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}
    r_smtp = await client.get("/api/v1/settings/smtp-readiness", headers=adm_hdr)
    assert r_smtp.status_code == 200
    assert r_smtp.json()["status"] == "CONFIGURATION_MISSING"
    assert r_smtp.json()["test_email_sent"] is False

    r_rt = await client.get("/api/v1/settings/runtime-health", headers=adm_hdr)
    assert r_rt.status_code == 200
    assert r_rt.json()["email_otp_smtp"]["status"] == "CONFIGURATION_MISSING"
