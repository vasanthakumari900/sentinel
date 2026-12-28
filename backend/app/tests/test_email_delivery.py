"""Tests for OTP email recipient authority, single-OTP HTML design, RFC 5322 headers, and SMTP error handling."""
import email
import email.policy
import logging
import secrets
import smtplib

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.customer_account import CustomerAccount
from app.models.login_challenge import LoginChallenge, LoginChallengeStatus
from app.services.security.email_service import (
    EmailDeliveryError,
    LOGO_CONTENT_ID,
    OTP_EMAIL_SUBJECT,
    email_service,
    load_official_logo_email_bytes,
    render_login_otp_html,
    render_login_otp_plain_text,
)
from app.tests.auth_test_helpers import SENT_TEST_EMAILS, get_latest_test_otp


def _pw() -> str:
    return f"Mail!{secrets.token_hex(8)}9Z"


def test_html_otp_appears_once_with_plain_fallback_and_rfc5322_headers(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "security@sentinel-test.org")
    monkeypatch.setattr(settings, "SMTP_FROM_NAME", "SENTINEL ID Security Team")
    otp = "739184"
    plain = render_login_otp_plain_text(otp, expires_minutes=5, recipient_name="Meera Iyer")
    html_body = render_login_otp_html(otp, expires_minutes=5, recipient_name="Meera Iyer", has_inline_logo=True)
    logo_bytes = load_official_logo_email_bytes()

    # OTP appears exactly once in HTML and once in plain-text fallback
    assert html_body.count(otp) == 1
    assert plain.count(otp) == 1
    assert "5 minutes" in html_body
    assert "once" in html_body.lower()
    assert "SENTINEL ID Security Team" in html_body
    assert f'src="cid:{LOGO_CONTENT_ID}"' in html_body
    assert "http://localhost" not in html_body.lower()
    assert "http://127.0.0.1" not in html_body.lower()

    msg = email_service.build_email_message(
        to_email="  MEERA@EXAMPLE.ORG ",
        subject=OTP_EMAIL_SUBJECT,
        plain_body=plain,
        html_body=html_body,
        logo_bytes=logo_bytes,
    )
    parsed = email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)
    assert parsed["To"] == "meera@example.org"
    assert parsed["Message-ID"].startswith("<") and parsed["Message-ID"].endswith(">")
    assert parsed["Date"] is not None
    assert parsed["Auto-Submitted"] == "auto-generated"
    assert parsed["X-Auto-Response-Suppress"] == "OOF, AutoReply"
    png_parts = [p for p in parsed.walk() if p.get_content_type() == "image/png"]
    assert len(png_parts) == 1
    assert png_parts[0].get("Content-ID") == f"<{LOGO_CONTENT_ID}>"


@pytest.mark.parametrize(
    "bad_recipient",
    [
        "",
        "no-at-sign.org",
        "bad@nodot",
        "a@b.org,c@d.org",
        "a@b.org;c@d.org",
        "evil@b.org\r\nBcc: spy@x.org",
        "has space@example.org",
    ],
)
def test_invalid_recipients_rejected(bad_recipient):
    with pytest.raises(EmailDeliveryError) as exc:
        email_service.build_email_message(
            to_email=bad_recipient,
            subject=OTP_EMAIL_SUBJECT,
            plain_body="code",
            html_body="<p>code</p>",
        )
    assert exc.value.failure_category == "INVALID_RECIPIENT"


@pytest.mark.asyncio
async def test_two_customers_receive_otps_only_at_their_own_registered_emails(client, db_session):
    pw_a, pw_b = _pw(), _pw()
    em_a = f"alice_{secrets.token_hex(4)}@example.org"
    em_b = f"bob_{secrets.token_hex(4)}@outlook-test.org"

    assert (
        await client.post(
            "/api/v1/auth/signup",
            json={"full_name": "Alice One", "email": em_a, "password": pw_a, "confirm_password": pw_a},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/auth/signup",
            json={"full_name": "Bob Two", "email": em_b, "password": pw_b, "confirm_password": pw_b},
        )
    ).status_code == 200

    # No OTP sent on signup
    assert all(m["to_email"] not in (em_a, em_b) for m in SENT_TEST_EMAILS)

    sent_before = len(SENT_TEST_EMAILS)
    la = await client.post("/api/v1/auth/login", json={"email": em_a.upper(), "password": pw_a})
    lb = await client.post("/api/v1/auth/login", json={"email": em_b.upper(), "password": pw_b})
    assert la.status_code == 200 and lb.status_code == 200

    recent = SENT_TEST_EMAILS[sent_before:]
    assert len(recent) == 2
    assert recent[0]["to_email"] == em_a
    assert recent[1]["to_email"] == em_b
    otp_a = get_latest_test_otp(em_a)
    otp_b = get_latest_test_otp(em_b)

    # Alice's OTP cannot verify Bob's challenge
    cross = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": lb.json()["challenge_id"],
            "challenge_token": lb.json()["challenge_token"],
            "otp_code": otp_a,
        },
    )
    assert cross.status_code == 401
    # Each OTP verifies only its own account
    assert (
        await client.post(
            "/api/v1/auth/verify-email-otp",
            json={
                "challenge_id": lb.json()["challenge_id"],
                "challenge_token": lb.json()["challenge_token"],
                "otp_code": otp_b,
            },
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_email_mismatch_between_users_and_customer_accounts_fails_closed(client, db_session):
    pw = _pw()
    em = f"drift_{secrets.token_hex(4)}@example.org"
    await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Drift User", "email": em, "password": pw, "confirm_password": pw},
    )
    await db_session.execute(
        update(CustomerAccount)
        .where(CustomerAccount.email == em)
        .values(email=f"other_{secrets.token_hex(4)}@example.org")
    )
    await db_session.commit()

    sent_before = len(SENT_TEST_EMAILS)
    res = await client.post("/api/v1/auth/login", json={"email": em, "password": pw})
    assert res.status_code == 401
    assert len(SENT_TEST_EMAILS) == sent_before
    audits = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "LOGIN_RECIPIENT_MISMATCH"))
    ).scalars().all()
    assert len(audits) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc", "expected_cat", "expected_retry", "expected_http"),
    [
        (smtplib.SMTPAuthenticationError(535, b"Bad credentials"), "AUTHENTICATION_FAILED", False, 503),
        (smtplib.SMTPRecipientsRefused({"u@example.org": (550, b"User unknown")}), "RECIPIENT_REJECTED", False, 502),
        (TimeoutError("timed out"), "TIMEOUT", True, 504),
        (smtplib.SMTPConnectError(421, b"Busy"), "CONNECTION_FAILED", True, 503),
        (smtplib.SMTPDataError(550, b"Policy rejected"), "PROVIDER_REJECTED", False, 502),
        (smtplib.SMTPDataError(421, b"Try later"), "PROVIDER_REJECTED", True, 502),
    ],
)
async def test_smtp_error_categorization_invalidates_challenge_and_never_leaks(
    client, db_session, monkeypatch, caplog, exc, expected_cat, expected_retry, expected_http
):
    caplog.set_level(logging.INFO, logger="sentinel.email")
    pw = _pw()
    em = f"fail_{secrets.token_hex(4)}@example.org"
    secret_smtp_pw = "SuperSecretAppPass!99"
    await client.post(
        "/api/v1/auth/signup",
        json={"full_name": "Fail Case", "email": em, "password": pw, "confirm_password": pw},
    )

    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", secret_smtp_pw)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")
    monkeypatch.setattr(email_service, "_test_sender", None)

    def _boom(*args, **kwargs):
        raise exc

    monkeypatch.setattr(email_service, "_send_smtp_sync", _boom)

    res = await client.post("/api/v1/auth/login", json={"email": em, "password": pw})
    assert res.status_code == expected_http
    assert "sent successfully" not in res.text.lower()
    assert "submitted" not in res.text.lower()
    sentinel_logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("sentinel."))
    assert secret_smtp_pw not in sentinel_logs
    assert em not in sentinel_logs
    assert expected_cat in sentinel_logs
    assert f"retryable={expected_retry}" in sentinel_logs

    latest = (
        await db_session.execute(select(LoginChallenge).order_by(LoginChallenge.created_at.desc()))
    ).scalars().first()
    assert latest is not None and latest.status == LoginChallengeStatus.DELIVERY_FAILED
    assert latest.otp_verifier is None


def test_partial_send_message_refused_dict_raises_recipient_rejected(monkeypatch):
    class _FakeServer:
        def login(self, u, p):
            pass

        def send_message(self, msg, from_addr=None, to_addrs=None):
            return {to_addrs[0]: (550, b"Mailbox unavailable")}

        def quit(self):
            pass

    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "dummy-app-pass")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")
    monkeypatch.setattr(email_service, "_open_smtp_session", lambda: _FakeServer())

    msg = email_service.build_email_message(
        to_email="missing@example.org",
        subject=OTP_EMAIL_SUBJECT,
        plain_body="code",
        html_body="<p>code</p>",
    )
    with pytest.raises(smtplib.SMTPRecipientsRefused):
        email_service._send_smtp_sync(msg, envelope_sender="sender@gmail.com", recipient="missing@example.org")
