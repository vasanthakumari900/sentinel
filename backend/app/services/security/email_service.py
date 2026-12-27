"""SMTP email delivery service for SENTINEL ID two-factor login OTP codes.

Security properties:
- Uses Python standard library only (`smtplib`, `ssl`, `email.message`).
- Never logs OTP values, SMTP passwords, or raw server error details.
- Never reports delivery success unless SMTP accepts the message.
- Test sender override is strictly forbidden outside `ENVIRONMENT=test`.
"""
import asyncio
import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any, Awaitable, Callable, Dict, List, Optional

from app.core.config import settings
from app.core.logging_utils import PIIRedactionFilter

logger = logging.getLogger("sentinel.email")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

OTP_EMAIL_SUBJECT = "Your SENTINEL ID Login Verification Code"

EmailSenderFn = Callable[[str, str, str, str], Awaitable[None]]


class EmailDeliveryError(RuntimeError):
    """Raised when an OTP verification email cannot be delivered securely."""


def mask_email(email: str) -> str:
    """Masks the local part of an email address (e.g., `vasanth@gmail.com` -> `va****@gmail.com`)."""
    raw = str(email or "").strip()
    if "@" not in raw:
        return "****"
    local, domain = raw.rsplit("@", 1)
    prefix = local[:2] if len(local) >= 3 else (local[:1] if local else "")
    return f"{prefix}****@{domain}"


def render_login_otp_plain_text(otp_code: str, expires_minutes: int = 5) -> str:
    return (
        "Hello,\n\n"
        "A sign-in attempt was made using your registered SENTINEL ID account.\n\n"
        "Your six-digit verification code is:\n\n"
        f"{otp_code}\n\n"
        "This code:\n"
        f"- Expires in {expires_minutes} minutes.\n"
        "- Can be used only once.\n"
        "- Must not be shared with anyone.\n\n"
        "If you did not attempt to sign in, please ignore this email and contact your "
        "system administrator if you suspect unauthorized access.\n\n"
        "Regards,\n"
        "SENTINEL ID Security Team\n"
        "Enterprise & Campus Identity Screening\n\n"
        "This is an automated security notification. Please do not reply to this email.\n"
    )


def render_login_otp_html(otp_code: str, expires_minutes: int = 5) -> str:
    safe_otp = html.escape(otp_code)
    safe_digits_html = "".join(
        f'<td style="padding:0 5px;">'
        f'<div style="width:42px;height:52px;line-height:52px;text-align:center;'
        f'background:#0B1220;border:1px solid #3B82F6;border-radius:10px;'
        f'font-family:JetBrains Mono,Consolas,Courier New,monospace;font-size:26px;'
        f'font-weight:700;color:#F8FAFC;letter-spacing:1px;">{html.escape(d)}</div>'
        f"</td>"
        for d in otp_code
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(OTP_EMAIL_SUBJECT)}</title>
</head>
<body style="margin:0;padding:0;background-color:#070D19;font-family:Inter,Segoe UI,Roboto,Arial,sans-serif;color:#F8FAFC;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#070D19;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#111C2E;border:1px solid #24354F;border-radius:16px;overflow:hidden;">
          <tr>
            <td style="background:linear-gradient(135deg,#0F1A2C 0%,#172947 100%);padding:24px 32px;border-bottom:1px solid #24354F;">
              <table role="presentation" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="width:36px;height:36px;background-color:#1D4ED8;border-radius:10px;text-align:center;vertical-align:middle;font-size:18px;font-weight:800;color:#FFFFFF;">S</td>
                  <td style="padding-left:12px;">
                    <div style="font-size:16px;font-weight:800;letter-spacing:2.5px;color:#F8FAFC;">SENTINEL ID</div>
                    <div style="font-size:10px;font-family:Consolas,monospace;letter-spacing:1.8px;text-transform:uppercase;color:#38BDF8;">Enterprise &amp; Campus Identity Screening</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <h1 style="margin:0 0 12px 0;font-size:20px;font-weight:700;color:#F8FAFC;">Login Verification Code</h1>
              <p style="margin:0 0 16px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">Hello,</p>
              <p style="margin:0 0 24px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">
                A sign-in attempt was made using your registered SENTINEL ID account.
                Enter the six-digit verification code below to complete authentication:
              </p>
              <table role="presentation" cellspacing="0" cellpadding="0" align="center" style="margin:0 auto 20px auto;background-color:#172438;border:1px solid #2D4468;border-radius:14px;padding:18px 20px;">
                <tr>{safe_digits_html}</tr>
              </table>
              <p style="margin:0 0 24px 0;text-align:center;font-family:Consolas,monospace;font-size:12px;color:#94A3B8;letter-spacing:3px;">{safe_otp}</p>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#0F1A2C;border-left:3px solid #3B82F6;border-radius:6px;margin-bottom:24px;">
                <tr>
                  <td style="padding:14px 18px;font-size:13px;line-height:1.6;color:#CBD5E1;">
                    <div style="font-weight:700;color:#F8FAFC;margin-bottom:6px;">Security Information</div>
                    <ul style="margin:0;padding-left:18px;color:#CBD5E1;">
                      <li>Expires in <strong>{expires_minutes} minutes</strong>.</li>
                      <li>Can be used <strong>only once</strong>.</li>
                      <li>Must <strong>not be shared</strong> with anyone.</li>
                    </ul>
                  </td>
                </tr>
              </table>
              <p style="margin:0 0 20px 0;font-size:13px;line-height:1.6;color:#94A3B8;">
                If you did not attempt to sign in, please ignore this email and contact your system administrator
                if you suspect unauthorized access.
              </p>
              <p style="margin:0;font-size:13px;line-height:1.6;color:#E2E8F0;">
                Regards,<br />
                <strong>SENTINEL ID Security Team</strong><br />
                <span style="color:#94A3B8;">Enterprise &amp; Campus Identity Screening</span>
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:16px 32px;background-color:#0B1220;border-top:1px solid #24354F;font-size:11px;line-height:1.5;color:#64748B;text-align:center;">
              This is an automated security notification. Please do not reply to this email.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _has_crlf(value: str) -> bool:
    return "\r" in value or "\n" in value


class EmailService:
    def __init__(self) -> None:
        self._test_sender: Optional[EmailSenderFn] = None

    def set_test_sender(self, sender: Optional[EmailSenderFn]) -> None:
        """Installs an isolated email adapter strictly in ENVIRONMENT=test."""
        if sender is not None and (settings.ENVIRONMENT or "").lower() != "test":
            raise RuntimeError("Test email sender override is permitted only when ENVIRONMENT=test.")
        self._test_sender = sender

    def get_smtp_config_status(self) -> Dict[str, Any]:
        """Static, non-network SMTP readiness inspection (never exposes credentials or addresses)."""
        host = (settings.SMTP_HOST or "").strip()
        port_raw = settings.SMTP_PORT
        username = (settings.SMTP_USERNAME or "").strip()
        password = settings.SMTP_PASSWORD or ""
        from_email = (settings.SMTP_FROM_EMAIL or "").strip()
        from_name = (settings.SMTP_FROM_NAME or "").strip()
        use_tls = bool(settings.SMTP_USE_TLS)

        missing_or_invalid: List[str] = []
        host_configured = bool(host and not _has_crlf(host) and not any(ch.isspace() for ch in host))
        if not host_configured:
            missing_or_invalid.append("SMTP_HOST")

        try:
            port = int(port_raw)
            port_valid = 1 <= port <= 65535
        except (TypeError, ValueError):
            port = 0
            port_valid = False
        if not port_valid:
            missing_or_invalid.append("SMTP_PORT")

        is_loopback = host.lower() in _LOOPBACK_HOSTS
        is_gmail = host.lower() == "smtp.gmail.com"
        auth_required = not is_loopback

        username_configured = bool(username and not _has_crlf(username))
        password_configured = bool(password and not _has_crlf(password))
        if auth_required:
            if not username_configured:
                missing_or_invalid.append("SMTP_USERNAME")
            if not password_configured:
                missing_or_invalid.append("SMTP_PASSWORD")
        elif username_configured != password_configured:
            missing_or_invalid.append("SMTP_USERNAME" if not username_configured else "SMTP_PASSWORD")

        sender_configured = bool(
            from_email
            and "@" in from_email
            and not _has_crlf(from_email)
            and not any(ch.isspace() for ch in from_email)
            and not _has_crlf(from_name)
        )
        if not sender_configured:
            missing_or_invalid.append("SMTP_FROM_EMAIL")

        if port == 465:
            tls_mode = "SSL_465"
            tls_valid = True
        elif use_tls:
            tls_mode = "STARTTLS"
            tls_valid = True
        else:
            tls_mode = "DISABLED"
            tls_valid = is_loopback and not is_gmail

        if not tls_valid:
            missing_or_invalid.append("SMTP_USE_TLS")

        configured = len(missing_or_invalid) == 0
        return {
            "status": "CONFIGURED" if configured else "CONFIGURATION_MISSING",
            "host_configured": host_configured,
            "port_valid": port_valid,
            "username_configured": username_configured,
            "password_configured": password_configured,
            "sender_configured": sender_configured,
            "tls_mode": tls_mode,
            "tls_valid": tls_valid,
            "auth_required": auth_required,
            "missing_or_invalid": missing_or_invalid,
        }

    def is_smtp_configured(self) -> bool:
        return self.get_smtp_config_status()["status"] == "CONFIGURED"

    def _open_smtp_session(self) -> smtplib.SMTP:
        host = str(settings.SMTP_HOST).strip()
        port = int(settings.SMTP_PORT)
        timeout = max(3.0, float(settings.SMTP_TIMEOUT_SECONDS))
        use_tls = bool(settings.SMTP_USE_TLS)
        context = ssl.create_default_context()

        if port == 465:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
            server.ehlo()
            return server
        server = smtplib.SMTP(host, port, timeout=timeout)
        try:
            server.ehlo()
            if use_tls:
                server.starttls(context=context)
                server.ehlo()
            return server
        except Exception:
            try:
                server.close()
            except Exception:
                pass
            raise

    def _probe_smtp_sync(self) -> str:
        """Connects, negotiates TLS, authenticates, and runs NOOP — never sends an email."""
        server = None
        try:
            try:
                server = self._open_smtp_session()
            except Exception:
                return "CONNECTION_FAILED"
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                try:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                except smtplib.SMTPAuthenticationError:
                    return "AUTHENTICATION_FAILED"
                except smtplib.SMTPResponseException as exc:
                    if exc.smtp_code in (530, 534, 535):
                        return "AUTHENTICATION_FAILED"
                    return "CONNECTION_FAILED"
                except Exception:
                    return "CONNECTION_FAILED"
            try:
                code, _ = server.noop()
                if code != 250:
                    return "CONNECTION_FAILED"
            except Exception:
                return "CONNECTION_FAILED"
            return "READY"
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass

    async def check_smtp_readiness(self, *, verify_connection: bool = False) -> Dict[str, Any]:
        """Safe SMTP readiness check (never sends a test email or exposes secrets/raw responses)."""
        cfg = self.get_smtp_config_status()
        if cfg["status"] != "CONFIGURED":
            return {
                **cfg,
                "connection_checked": False,
                "connection_ok": False,
                "auth_ok": False,
                "test_email_sent": False,
                "message": "SMTP configuration is incomplete or invalid.",
            }
        if not verify_connection:
            return {
                **cfg,
                "connection_checked": False,
                "connection_ok": None,
                "auth_ok": None,
                "test_email_sent": False,
                "message": "SMTP settings are present. Connection and authentication were not probed.",
            }
        probe_status = await asyncio.to_thread(self._probe_smtp_sync)
        if probe_status == "READY":
            return {
                **cfg,
                "status": "READY",
                "connection_checked": True,
                "connection_ok": True,
                "auth_ok": True if cfg["username_configured"] else None,
                "test_email_sent": False,
                "message": "SMTP connection, TLS verification, and authentication succeeded. No email was sent.",
            }
        if probe_status == "AUTHENTICATION_FAILED":
            return {
                **cfg,
                "status": "AUTHENTICATION_FAILED",
                "connection_checked": True,
                "connection_ok": True,
                "auth_ok": False,
                "test_email_sent": False,
                "message": "SMTP authentication failed. Verify SMTP_USERNAME and the Google App Password.",
            }
        return {
            **cfg,
            "status": "CONNECTION_FAILED",
            "connection_checked": True,
            "connection_ok": False,
            "auth_ok": False,
            "test_email_sent": False,
            "message": "Unable to establish a verified TLS connection to the configured SMTP server.",
        }

    def _send_smtp_sync(self, msg: EmailMessage) -> None:
        server = self._open_smtp_session()
        try:
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        finally:
            try:
                server.quit()
            except Exception:
                try:
                    server.close()
                except Exception:
                    pass

    async def send_login_otp_email(self, *, to_email: str, otp_code: str, expires_minutes: int = 5) -> None:
        if not to_email or "@" not in to_email:
            raise EmailDeliveryError("Invalid recipient address.")
        plain_body = render_login_otp_plain_text(otp_code, expires_minutes=expires_minutes)
        html_body = render_login_otp_html(otp_code, expires_minutes=expires_minutes)

        if self._test_sender is not None:
            if (settings.ENVIRONMENT or "").lower() != "test":
                raise EmailDeliveryError("Email delivery configuration error.")
            await self._test_sender(to_email, OTP_EMAIL_SUBJECT, plain_body, html_body)
            return

        if not self.is_smtp_configured():
            logger.error("SMTP delivery skipped: required SMTP environment settings are not configured.")
            raise EmailDeliveryError("Unable to send verification email. Please try again later.")

        msg = EmailMessage()
        msg["Subject"] = OTP_EMAIL_SUBJECT
        msg["From"] = formataddr((settings.SMTP_FROM_NAME or "SENTINEL ID Security Team", str(settings.SMTP_FROM_EMAIL)))
        msg["To"] = to_email
        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            await asyncio.to_thread(self._send_smtp_sync, msg)
        except Exception as exc:
            # Never log raw SMTP exception text (could contain addresses, responses, or auth context).
            logger.error("SMTP OTP delivery failed (%s).", type(exc).__name__)
            raise EmailDeliveryError("Unable to send verification email. Please try again later.") from None


email_service = EmailService()
