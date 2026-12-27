"""Shared test-only email OTP adapter & helper (never imported by production code)."""
import re

from app.services.security.email_service import email_service

SENT_TEST_EMAILS: list[dict] = []


async def capture_test_email(to_email: str, subject: str, plain_body: str, html_body: str) -> None:
    otp_match = re.search(r"\b(\d{6})\b", plain_body)
    SENT_TEST_EMAILS.append(
        {
            "to_email": to_email,
            "subject": subject,
            "plain_body": plain_body,
            "html_body": html_body,
            "otp": otp_match.group(1) if otp_match else None,
        }
    )


def install_test_email_adapter() -> None:
    email_service.set_test_sender(capture_test_email)


def clear_test_email_adapter() -> None:
    email_service.set_test_sender(None)


def get_latest_test_otp(email: str) -> str:
    norm = email.strip().lower()
    for msg in reversed(SENT_TEST_EMAILS):
        if msg["to_email"].strip().lower() == norm and msg.get("otp"):
            return msg["otp"]
    raise AssertionError(f"No OTP email captured for {norm}")


async def login_with_email_otp(client, email: str, password: str, totp_code: str | None = None):
    """Executes the full password -> email OTP (and optional TOTP MFA) login flow in tests."""
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    if login_res.status_code != 200:
        return login_res
    challenge = login_res.json()
    otp = get_latest_test_otp(email)
    payload = {
        "challenge_id": challenge["challenge_id"],
        "challenge_token": challenge["challenge_token"],
        "otp_code": otp,
    }
    if totp_code is not None:
        payload["totp_code"] = totp_code
    return await client.post("/api/v1/auth/verify-email-otp", json=payload)
