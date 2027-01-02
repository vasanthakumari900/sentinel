"""Tests for public customer signup, email verification OTP, CID logo emails, password reset, and ownership RBAC."""
import asyncio
import email
import email.policy
import logging
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core.config import settings
from app.core.security import verify_password
from app.main import app
from app.models.audit import AuditLog
from app.models.customer_account import CustomerAccount, CustomerAccountStatus
from app.models.login_challenge import LoginChallenge
from app.models.password_reset_token import PasswordResetStatus, PasswordResetToken
from app.models.user import User, UserRole
from app.services.security.email_service import (
    LOGO_CONTENT_ID,
    OTP_EMAIL_SUBJECT,
    PASSWORD_RESET_EMAIL_SUBJECT,
    email_service,
    get_official_logo_path,
    load_official_logo_email_bytes,
    render_login_otp_html,
    render_login_otp_plain_text,
    render_password_reset_html,
    render_password_reset_plain_text,
)
from app.tests.auth_test_helpers import (
    SENT_TEST_EMAILS,
    get_latest_test_otp,
    login_with_email_otp,
)


def _pw() -> str:
    return f"Pub!{secrets.token_hex(8)}9Z"


def test_official_logo_exists_and_inline_cid_email_structure(monkeypatch):
    logo_path = get_official_logo_path()
    assert logo_path.is_file(), f"Official logo missing at {logo_path}"
    assert logo_path.name == "sentinel-logo.png"

    logo_bytes = load_official_logo_email_bytes()
    assert logo_bytes is not None
    assert logo_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(logo_bytes) < 200_000  # email-friendly resized copy

    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "security@sentinel-test.org")
    monkeypatch.setattr(settings, "SMTP_FROM_NAME", "SENTINEL ID Security Team")

    for subject, plain, html_body in (
        (
            OTP_EMAIL_SUBJECT,
            render_login_otp_plain_text("482910", expires_minutes=5, recipient_name="Aarav Kumar"),
            render_login_otp_html("482910", expires_minutes=5, recipient_name="Aarav Kumar", has_inline_logo=True),
        ),
        (
            PASSWORD_RESET_EMAIL_SUBJECT,
            render_password_reset_plain_text(
                "http://localhost:3000/reset-password?token=abc123", expires_minutes=15, recipient_name="Aarav Kumar"
            ),
            render_password_reset_html(
                "http://localhost:3000/reset-password?token=abc123",
                expires_minutes=15,
                recipient_name="Aarav Kumar",
                has_inline_logo=True,
            ),
        ),
    ):
        msg = email_service.build_email_message(
            to_email="aarav@example.org",
            subject=subject,
            plain_body=plain,
            html_body=html_body,
            logo_bytes=logo_bytes,
        )
        parsed = email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)
        assert parsed["Subject"] == subject
        assert "Hello Aarav Kumar" in plain
        assert "SENTINEL ID Security Team" in plain
        assert "SENTINEL ID Security Team" in html_body
        assert f'src="cid:{LOGO_CONTENT_ID}"' in html_body
        assert 'alt="SENTINEL ID Logo"' in html_body
        assert "src=\"http://localhost" not in html_body.lower()
        assert "src=\"http://127.0.0.1" not in html_body.lower()

        png_parts = [p for p in parsed.walk() if p.get_content_type() == "image/png"]
        assert len(png_parts) == 1
        assert png_parts[0].get("Content-ID") == f"<{LOGO_CONTENT_ID}>"
        assert "inline" in (png_parts[0].get("Content-Disposition") or "").lower()
        assert png_parts[0].get_payload(decode=True).startswith(b"\x89PNG\r\n\x1a\n")

    otp_plain = render_login_otp_plain_text("482910", expires_minutes=5, recipient_name="Aarav")
    assert "5 minutes" in otp_plain
    assert "once" in otp_plain.lower()
    assert "never share" in otp_plain.lower()
    assert "never ask you to disclose" in otp_plain.lower()
    assert "ignore this email" in otp_plain.lower()


@pytest.mark.asyncio
async def test_public_signup_validation_role_block_and_email_otp_activation(client, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    pw = _pw()
    cust_email = f"cust_{secrets.token_hex(4)}@example.org"

    # Rejects privileged role injection outright (extra='forbid' -> 422)
    r_esc = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Evil Esc",
            "email": f"esc_{secrets.token_hex(3)}@example.org",
            "password": pw,
            "confirm_password": pw,
            "role": "ADMINISTRATOR",
        },
    )
    assert r_esc.status_code == 422

    # Invalid email, weak password, mismatched confirmation rejected
    assert (
        await client.post(
            "/api/v1/auth/signup",
            json={"full_name": "Bad Email", "email": "not-an-email", "password": pw, "confirm_password": pw},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/auth/signup",
            json={"full_name": "Weak PW", "email": cust_email, "password": "short", "confirm_password": "short"},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/auth/signup",
            json={"full_name": "Mismatch", "email": cust_email, "password": pw, "confirm_password": pw + "!"},
        )
    ).status_code == 422

    # Valid signup -> ACTIVE customer account with email_verified=False, NO OTP sent, NO session/JWT yet
    sent_before_signup = len(SENT_TEST_EMAILS)
    res = await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Priya Nair", "email": cust_email.upper(), "password": pw, "confirm_password": pw},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "REGISTERED"
    assert body["email_verified"] is False
    assert body["account_status"] == "ACTIVE"
    assert body["message"] == (
        "Registration successful. Please log in using your registered email address and password."
    )
    assert "access_token" not in body
    assert "challenge_id" not in body
    assert "challenge_token" not in body
    assert "sentinel_access_token" not in res.cookies
    assert "sentinel_refresh_token" not in res.cookies
    assert len(SENT_TEST_EMAILS) == sent_before_signup  # ZERO OTP sent during registration

    user_row = (await db_session.execute(select(User).where(User.email == cust_email))).scalars().one()
    acct_row = (await db_session.execute(select(CustomerAccount).where(CustomerAccount.email == cust_email))).scalars().one()
    assert user_row.role == UserRole.CUSTOMER.value
    assert acct_row.user_id == user_row.id
    assert acct_row.email_verified is False
    assert acct_row.account_status == CustomerAccountStatus.ACTIVE
    assert acct_row.password_hash == user_row.password_hash
    assert acct_row.password_hash != pw and verify_password(pw, acct_row.password_hash)
    challenges_after_signup = (
        await db_session.execute(select(LoginChallenge).where(LoginChallenge.user_id == user_row.id))
    ).scalars().all()
    assert challenges_after_signup == []

    # Duplicate email rejected generically (case-insensitive)
    from app.core.rate_limiter import rate_limiter

    rate_limiter._buckets.clear()
    r_dup = await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Dup User", "email": cust_email.lower(), "password": pw, "confirm_password": pw},
    )
    assert r_dup.status_code == 400
    assert r_dup.json()["detail"] == "This email address is already registered. Please sign in instead."

    # Wrong password on login must NOT send any OTP
    r_bad_pw = await client.post("/api/v1/auth/login", json={"email": cust_email, "password": "WrongPassword!999"})
    assert r_bad_pw.status_code == 401
    assert len(SENT_TEST_EMAILS) == sent_before_signup

    # Valid login sends 6-digit OTP with inline CID official logo (NO session/JWT yet)
    l_res = await client.post("/api/v1/auth/login", json={"email": cust_email, "password": pw})
    assert l_res.status_code == 200, l_res.text
    ch = l_res.json()
    assert ch["status"] == "OTP_REQUIRED"
    assert "access_token" not in ch
    assert "sentinel_access_token" not in l_res.cookies
    assert len(SENT_TEST_EMAILS) == sent_before_signup + 1

    otp = get_latest_test_otp(cust_email)
    assert otp not in l_res.text
    assert SENT_TEST_EMAILS[-1]["subject"] == OTP_EMAIL_SUBJECT
    assert "Hello Priya Nair" in SENT_TEST_EMAILS[-1]["plain_body"]
    assert f"cid:{LOGO_CONTENT_ID}" in SENT_TEST_EMAILS[-1]["html_body"]

    # Complete email OTP verification -> marks email_verified=True & issues session
    v_res = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": otp},
    )
    assert v_res.status_code == 200
    assert v_res.json()["user"]["role"] == UserRole.CUSTOMER.value
    assert "sentinel_access_token" in v_res.cookies

    # Reused OTP rejected (single-use enforcement)
    v_reuse = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={"challenge_id": ch["challenge_id"], "challenge_token": ch["challenge_token"], "otp_code": otp},
    )
    assert v_reuse.status_code == 401

    await db_session.refresh(acct_row)
    assert acct_row.email_verified is True
    assert acct_row.account_status == CustomerAccountStatus.ACTIVE
    assert acct_row.last_login_at is not None

    # Subsequent login after logout STILL requires a fresh OTP even though email_verified=True
    await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {v_res.json()['access_token']}"})
    l_subseq = await client.post("/api/v1/auth/login", json={"email": cust_email, "password": pw})
    assert l_subseq.status_code == 200
    assert l_subseq.json()["status"] == "OTP_REQUIRED"
    assert "access_token" not in l_subseq.json()
    assert len(SENT_TEST_EMAILS) == sent_before_signup + 2

    # Zero password or OTP leakage in logs or audit records
    assert pw not in caplog.text
    assert otp not in caplog.text
    audits = (await db_session.execute(select(AuditLog))).scalars().all()
    for a in audits:
        assert pw not in (a.details or "")
        assert otp not in (a.details or "")


@pytest.mark.asyncio
async def test_suspended_customer_and_unverified_customer_login(client, db_session):
    from app.core.security import get_password_hash

    pw = _pw()
    em = f"unver_{secrets.token_hex(4)}@example.org"
    signup_res = await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Unverified User", "email": em, "password": pw, "confirm_password": pw},
    )
    assert signup_res.status_code == 200
    assert signup_res.json()["status"] == "REGISTERED"
    assert signup_res.json()["account_status"] == "ACTIVE"
    assert signup_res.json()["email_verified"] is False
    assert "registration successful" in signup_res.json()["message"].lower()

    # Wrong password on unverified customer must return generic 401 without leaking verification status or sending OTP
    sent_before_bad = len(SENT_TEST_EMAILS)
    bad_unver = await client.post("/api/v1/auth/login", json={"email": em, "password": "WrongPassword!999"})
    assert bad_unver.status_code == 401
    assert bad_unver.json()["detail"] == "Invalid email or password."
    assert len(SENT_TEST_EMAILS) == sent_before_bad

    # Customer account password hash is authoritative over users.password_hash
    await db_session.execute(
        update(User).where(User.email == em).values(password_hash=get_password_hash(_pw()))
    )
    await db_session.commit()

    # Login on unverified email triggers fresh OTP with explicit verification notice (no JWT before OTP)
    l_unver = await client.post("/api/v1/auth/login", json={"email": em, "password": pw})
    assert l_unver.status_code == 200
    l_body = l_unver.json()
    assert l_body["status"] == "OTP_REQUIRED"
    assert "verify your email" in l_body["message"].lower()
    assert "access_token" not in l_body
    assert "sentinel_access_token" not in l_unver.cookies

    # Protected endpoint blocked before OTP
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Expired OTP rejected for customer
    expired_otp = get_latest_test_otp(em)
    await db_session.execute(
        update(LoginChallenge)
        .where(LoginChallenge.id == l_body["challenge_id"])
        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=5))
    )
    await db_session.commit()
    exp_res = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": l_body["challenge_id"],
            "challenge_token": l_body["challenge_token"],
            "otp_code": expired_otp,
        },
    )
    assert exp_res.status_code == 401
    assert "expired" in exp_res.json()["detail"].lower()

    # Fresh login -> wrong OTP rejected -> resend OTP invalidates old OTP -> valid new OTP activates
    l_fresh = (await client.post("/api/v1/auth/login", json={"email": em, "password": pw})).json()
    old_otp = get_latest_test_otp(em)
    wrong_otp = "000000" if old_otp != "000000" else "999999"
    bad_otp_res = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": l_fresh["challenge_id"],
            "challenge_token": l_fresh["challenge_token"],
            "otp_code": wrong_otp,
        },
    )
    assert bad_otp_res.status_code == 401

    # Advance last_sent_at past cooldown so resend executes cleanly
    await db_session.execute(
        update(LoginChallenge)
        .where(LoginChallenge.id == l_fresh["challenge_id"])
        .values(last_sent_at=datetime.now(timezone.utc) - timedelta(seconds=settings.EMAIL_OTP_RESEND_COOLDOWN_SECONDS + 5))
    )
    await db_session.commit()
    resend_res = await client.post(
        "/api/v1/auth/resend-email-otp",
        json={"challenge_id": l_fresh["challenge_id"], "challenge_token": l_fresh["challenge_token"]},
    )
    assert resend_res.status_code == 200
    new_otp = get_latest_test_otp(em)
    if new_otp != old_otp:
        stale_res = await client.post(
            "/api/v1/auth/verify-email-otp",
            json={
                "challenge_id": l_fresh["challenge_id"],
                "challenge_token": l_fresh["challenge_token"],
                "otp_code": old_otp,
            },
        )
        assert stale_res.status_code == 401

    ok_verify = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": l_fresh["challenge_id"],
            "challenge_token": l_fresh["challenge_token"],
            "otp_code": new_otp,
        },
    )
    assert ok_verify.status_code == 200
    tok = ok_verify.json()["access_token"]
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 200

    # Logout revokes token immediately
    assert (await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {tok}"})).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401

    # Verified existing customer can log back in using customer_accounts.password_hash + fresh OTP
    relogin = await login_with_email_otp(client, em, pw)
    assert relogin.status_code == 200
    assert relogin.json()["user"]["role"] == UserRole.CUSTOMER.value

    # Suspend customer account -> cannot sign in (generic 401)
    await db_session.execute(
        update(CustomerAccount)
        .where(CustomerAccount.email == em)
        .values(account_status=CustomerAccountStatus.SUSPENDED)
    )
    await db_session.commit()
    l_susp = await client.post("/api/v1/auth/login", json={"email": em, "password": pw})
    assert l_susp.status_code == 403
    assert "suspended or inactive" in l_susp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_password_reset_flow_single_use_expiry_and_session_invalidation(client, db_session):
    import re

    pw1 = _pw()
    pw2 = _pw()
    em = f"reset_{secrets.token_hex(4)}@example.org"
    r_su = await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Reset Tester", "email": em, "password": pw1, "confirm_password": pw1},
    )
    assert r_su.status_code == 200
    login_res = await login_with_email_otp(client, em, pw1)
    assert login_res.status_code == 200
    old_tok = login_res.json()["access_token"]
    old_hdr = {"Authorization": f"Bearer {old_tok}"}
    assert (await client.get("/api/v1/auth/me", headers=old_hdr)).status_code == 200

    # Unknown email returns identical generic message without sending email
    sent_before = len(SENT_TEST_EMAILS)
    r_unk = await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.org"})
    assert r_unk.status_code == 200
    assert len(SENT_TEST_EMAILS) == sent_before

    # Known email returns identical generic message and sends CID-branded email
    r_known = await client.post("/api/v1/auth/forgot-password", json={"email": em})
    assert r_known.status_code == 200
    assert r_known.json()["message"] == r_unk.json()["message"]
    reset_mail = SENT_TEST_EMAILS[-1]
    assert reset_mail["subject"] == PASSWORD_RESET_EMAIL_SUBJECT
    assert f"cid:{LOGO_CONTENT_ID}" in reset_mail["html_body"]
    m = re.search(r"token=([A-Za-z0-9_\-]+)", reset_mail["plain_body"])
    assert m is not None
    raw_token = m.group(1)

    # Stored strictly hashed (never plaintext)
    tok_row = (await db_session.execute(select(PasswordResetToken))).scalars().one()
    assert tok_row.token_hash != raw_token
    assert raw_token not in tok_row.token_hash

    # Expired token rejected
    await db_session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.id == tok_row.id)
        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=5))
    )
    await db_session.commit()
    r_exp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": pw2, "confirm_password": pw2},
    )
    assert r_exp.status_code == 400

    # Request a fresh token and race two concurrent resets -> exactly one winner
    await client.post("/api/v1/auth/forgot-password", json={"email": em})
    m2 = re.search(r"token=([A-Za-z0-9_\-]+)", SENT_TEST_EMAILS[-1]["plain_body"])
    assert m2 is not None
    fresh_tok = m2.group(1)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        r1, r2 = await asyncio.gather(
            c.post("/api/v1/auth/reset-password", json={"token": fresh_tok, "new_password": pw2, "confirm_password": pw2}),
            c.post("/api/v1/auth/reset-password", json={"token": fresh_tok, "new_password": pw2, "confirm_password": pw2}),
        )
    assert sorted([r1.status_code, r2.status_code]) == [200, 400]

    # Token reuse rejected
    r_reuse = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": fresh_tok, "new_password": pw2, "confirm_password": pw2},
    )
    assert r_reuse.status_code == 400

    # Invalid token, confirmation mismatch, and weak password rejected cleanly
    r_invalid = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "invalid_nonexistent_token_0123456789", "new_password": pw2, "confirm_password": pw2},
    )
    assert r_invalid.status_code == 400
    r_mismatch = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "invalid_nonexistent_token_0123456789", "new_password": pw2, "confirm_password": pw1},
    )
    assert r_mismatch.status_code == 422
    r_weak = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "invalid_nonexistent_token_0123456789", "new_password": "short", "confirm_password": "short"},
    )
    assert r_weak.status_code == 422

    # Previous access token immediately invalidated (token_version incremented)
    assert (await client.get("/api/v1/auth/me", headers=old_hdr)).status_code == 401

    # Old password fails, new password requires fresh email OTP (no auto-session on reset)
    assert "sentinel_access_token" not in r1.cookies and "sentinel_access_token" not in r2.cookies
    assert (await client.post("/api/v1/auth/login", json={"email": em, "password": pw1})).status_code == 401
    ok_pw_only = await client.post("/api/v1/auth/login", json={"email": em, "password": pw2})
    assert ok_pw_only.status_code == 200 and ok_pw_only.json()["status"] == "OTP_REQUIRED"
    assert "access_token" not in ok_pw_only.json()
    ok_otp = get_latest_test_otp(em)
    ok_login = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": ok_pw_only.json()["challenge_id"],
            "challenge_token": ok_pw_only.json()["challenge_token"],
            "otp_code": ok_otp,
        },
    )
    assert ok_login.status_code == 200

    acct_row = (await db_session.execute(select(CustomerAccount).where(CustomerAccount.email == em))).scalars().one()
    assert verify_password(pw2, acct_row.password_hash)
    used_rows = (
        await db_session.execute(select(PasswordResetToken).where(PasswordResetToken.status == PasswordResetStatus.USED))
    ).scalars().all()
    assert len(used_rows) == 1


@pytest.mark.asyncio
async def test_customer_ownership_isolation_and_admin_endpoint_denial(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    async def _signup_and_login(tag: str):
        pw = _pw()
        em = f"own_{tag}_{secrets.token_hex(3)}@example.org"
        r_s = await client.post(
            "/api/v1/auth/signup",
            json={"full_name": f"Owner {tag}", "email": em, "password": pw, "confirm_password": pw},
        )
        assert r_s.status_code == 200
        v = await login_with_email_otp(client, em, pw)
        assert v.status_code == 200
        return {"Authorization": f"Bearer {v.json()['access_token']}"}

    hdr_a = await _signup_and_login("a")
    hdr_b = await _signup_and_login("b")

    # Customer A creates own case & uploads synthetic PNG
    case_res = await client.post("/api/v1/cases", json={"title": "Customer A Case"}, headers=hdr_a)
    assert case_res.status_code == 200
    cid = case_res.json()["case_id"]
    png_bytes = get_official_logo_path().read_bytes()[:4096]
    # Use a tiny valid PNG generated via PIL
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (255, 255, 255)).save(buf, format="PNG")
    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "OTHER"},
        files={"file": ("sample.png", buf.getvalue(), "image/png")},
        headers=hdr_a,
    )
    assert up_res.status_code == 200
    doc_id = up_res.json()["document_id"]
    _ = png_bytes

    # Customer A can access own case & document
    assert (await client.get(f"/api/v1/cases/{cid}", headers=hdr_a)).status_code == 200
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=hdr_a)).status_code == 200

    # Customer B CANNOT view/modify/delete Customer A's case or document or see it in list/analytics
    assert (await client.get(f"/api/v1/cases/{cid}", headers=hdr_b)).status_code == 403
    assert (await client.patch(f"/api/v1/cases/{cid}", json={"title": "Hijack"}, headers=hdr_b)).status_code == 403
    assert (await client.post(f"/api/v1/cases/{cid}/close", headers=hdr_b)).status_code == 403
    assert (await client.delete(f"/api/v1/cases/{cid}", headers=hdr_b)).status_code == 403
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=hdr_b)).status_code == 403
    assert (await client.get(f"/api/v1/reports/{cid}/download", headers=hdr_b)).status_code == 403
    b_cases = (await client.get("/api/v1/cases", headers=hdr_b)).json()
    assert all(c["case_id"] != cid for c in b_cases)
    assert (await client.get("/api/v1/analytics/summary", headers=hdr_b)).json()["total_cases"] == 0

    # Customer A CANNOT access ANY privileged admin/internal endpoint
    for method, path in (
        ("GET", "/api/v1/users"),
        ("GET", "/api/v1/audit"),
        ("GET", "/api/v1/retention/status"),
        ("GET", "/api/v1/security/keys/status"),
        ("GET", "/api/v1/settings/runtime-health"),
        ("GET", "/api/v1/settings/smtp-readiness"),
        ("GET", "/api/v1/settings"),
        ("GET", "/api/v1/cases/risk-overrides/pending"),
        ("PATCH", f"/api/v1/cases/{cid}/assign"),
        ("POST", f"/api/v1/cases/{cid}/reopen"),
    ):
        resp = await client.request(method, path, headers=hdr_a, json={})
        assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"
