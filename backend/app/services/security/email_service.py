"""SMTP email delivery service for SENTINEL ID two-factor login OTP codes.

Security properties:
- Uses Python standard library only (`smtplib`, `ssl`, `email.message`).
- Never logs OTP values, SMTP passwords, or raw server error details.
- Never reports delivery success unless SMTP accepts the message.
- Test sender override is strictly forbidden outside `ENVIRONMENT=test`.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import html
import io
import logging
import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.logging_utils import PIIRedactionFilter

logger = logging.getLogger("sentinel.email")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

OTP_EMAIL_SUBJECT = "SENTINEL ID \u2013 Your Login Verification Code"
PASSWORD_RESET_EMAIL_SUBJECT = "SENTINEL ID \u2013 Password Reset Request"
LOGO_CONTENT_ID = "sentinel-logo@sentinel-id"
_OFFICIAL_LOGO_PATH = Path(__file__).resolve().parents[4] / "frontend" / "public" / "sentinel-logo.png"
_LOGO_BYTES_CACHE: Optional[bytes] = None
_LOGO_CACHE_LOADED = False


def get_official_logo_path() -> Path:
    return _OFFICIAL_LOGO_PATH


def load_official_logo_email_bytes(size: int = 160) -> Optional[bytes]:
    """Loads an email-sized copy of the official SENTINEL ID logo preserving proportions & colors."""
    global _LOGO_BYTES_CACHE, _LOGO_CACHE_LOADED
    if _LOGO_CACHE_LOADED and size == 160:
        return _LOGO_BYTES_CACHE
    if not _OFFICIAL_LOGO_PATH.is_file():
        logger.warning("Official SENTINEL ID logo file not found for inline email embedding.")
        if size == 160:
            _LOGO_CACHE_LOADED = True
            _LOGO_BYTES_CACHE = None
        return None
    try:
        from PIL import Image

        with Image.open(_OFFICIAL_LOGO_PATH) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail((size, size), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgba.save(buf, format="PNG", optimize=True)
            data = buf.getvalue()
    except Exception as exc:
        logger.warning("Failed to prepare official logo bytes (%s).", type(exc).__name__)
        return None
    if size == 160:
        _LOGO_CACHE_LOADED = True
        _LOGO_BYTES_CACHE = data
    return data

EmailSenderFn = Callable[[str, str, str, str], Awaitable[None]]


@dataclass(frozen=True)
class EmailDeliveryResult:
    """Structured non-sensitive SMTP transport outcome (never implies inbox placement)."""

    smtp_accepted: bool
    smtp_code: Optional[int]
    message_id: str
    masked_recipient: str
    attempt_timestamp: str
    failure_category: Optional[str] = None
    retryable: bool = False


class EmailDeliveryError(RuntimeError):
    """Raised when an OTP verification email cannot be submitted to SMTP safely."""

    def __init__(
        self,
        message: str,
        *,
        failure_category: str = "DELIVERY_ERROR",
        smtp_code: Optional[int] = None,
        message_id: Optional[str] = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.failure_category = failure_category
        self.smtp_code = smtp_code
        self.message_id = message_id
        self.retryable = retryable


def _normalize_and_validate_recipient(to_email: str) -> str:
    raw = str(to_email or "").strip().lower()
    if (
        not raw
        or _has_crlf(raw)
        or any(ch.isspace() for ch in raw)
        or any(sep in raw for sep in (",", ";", "<", ">"))
        or raw.count("@") != 1
    ):
        raise EmailDeliveryError(
            "Invalid recipient email address.",
            failure_category="INVALID_RECIPIENT",
            retryable=False,
        )
    local, domain = raw.split("@", 1)
    if not local or not domain or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise EmailDeliveryError(
            "Invalid recipient email address.",
            failure_category="INVALID_RECIPIENT",
            retryable=False,
        )
    return raw


def _classify_smtp_exception(exc: Exception) -> Tuple[str, Optional[int], bool]:
    """Classifies SMTP errors into safe categories without leaking raw server text."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "AUTHENTICATION_FAILED", int(exc.smtp_code) if exc.smtp_code else 535, False
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        first_code = None
        if exc.recipients:
            first_val = next(iter(exc.recipients.values()))
            if isinstance(first_val, tuple) and first_val and isinstance(first_val[0], int):
                first_code = first_val[0]
        retryable = bool(first_code is not None and 400 <= first_code < 500)
        return "RECIPIENT_REJECTED", first_code, retryable
    if isinstance(exc, smtplib.SMTPSenderRefused):
        code = int(exc.smtp_code) if exc.smtp_code else None
        return "SENDER_REJECTED", code, False
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "TIMEOUT", None, True
    if isinstance(exc, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)):
        code = int(exc.smtp_code) if getattr(exc, "smtp_code", None) else None
        return "CONNECTION_FAILED", code, True
    if isinstance(exc, (smtplib.SMTPDataError, smtplib.SMTPResponseException)):
        code = int(exc.smtp_code) if getattr(exc, "smtp_code", None) else None
        if code in (530, 534, 535):
            return "AUTHENTICATION_FAILED", code, False
        retryable = bool(code is not None and 400 <= code < 500)
        return "PROVIDER_REJECTED", code, retryable
    if isinstance(exc, (ssl.SSLError, OSError)):
        return "CONNECTION_FAILED", None, True
    return "DELIVERY_ERROR", None, False


def mask_email(email: str) -> str:
    """Masks the local part of an email address (e.g., `vasanth@gmail.com` -> `va****@gmail.com`)."""
    raw = str(email or "").strip()
    if "@" not in raw:
        return "****"
    local, domain = raw.rsplit("@", 1)
    prefix = local[:2] if len(local) >= 3 else (local[:1] if local else "")
    return f"{prefix}****@{domain}"


def _safe_greeting_name(recipient_name: Optional[str]) -> str:
    cleaned = " ".join(str(recipient_name or "").replace("\r", " ").replace("\n", " ").split()).strip()
    return cleaned[:100] if cleaned else "User"


def render_login_otp_plain_text(
    otp_code: str,
    expires_minutes: int = 5,
    recipient_name: Optional[str] = None,
) -> str:
    name = _safe_greeting_name(recipient_name)
    return (
        f"Hello {name},\n\n"
        "A login verification request was initiated for your registered SENTINEL ID account.\n\n"
        "Your six-digit verification code is:\n\n"
        f"{otp_code}\n\n"
        "Security Information:\n"
        f"- This OTP expires in {expires_minutes} minutes.\n"
        "- This OTP can only be used once.\n"
        "- Never share this OTP with anyone.\n"
        "- SENTINEL ID will never ask you to disclose your OTP.\n\n"
        "If you did not initiate this login request, you can safely ignore this email "
        "and consider updating your password if you suspect unauthorized access.\n\n"
        "Regards,\n"
        "SENTINEL ID Security Team\n"
        "Enterprise & Campus Identity Screening\n\n"
        "This is an automated security notification. Please do not reply to this email.\n"
    )


def _render_email_shell(
    *,
    subject: str,
    body_html: str,
    has_inline_logo: bool = True,
) -> str:
    if has_inline_logo:
        logo_cell = (
            f'<td style="width:52px;vertical-align:middle;">'
            f'<img src="cid:{LOGO_CONTENT_ID}" alt="SENTINEL ID Logo" width="48" height="48" '
            f'style="display:block;width:48px;height:48px;border-radius:10px;'
            f'border:1px solid #2D4468;background-color:#000000;" />'
            f"</td>"
        )
    else:
        logo_cell = ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(subject)}</title>
</head>
<body style="margin:0;padding:0;background-color:#070D19;font-family:Inter,Segoe UI,Roboto,Arial,sans-serif;color:#F8FAFC;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#070D19;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#111C2E;border:1px solid #24354F;border-radius:16px;overflow:hidden;">
          <tr>
            <td style="background:linear-gradient(135deg,#0B1220 0%,#172947 100%);padding:24px 32px;border-bottom:1px solid #24354F;">
              <table role="presentation" cellspacing="0" cellpadding="0">
                <tr>
                  {logo_cell}
                  <td style="padding-left:{'14px' if has_inline_logo else '0'};vertical-align:middle;">
                    <div style="font-size:18px;font-weight:800;letter-spacing:2.4px;color:#F8FAFC;">SENTINEL ID</div>
                    <div style="font-size:10px;font-family:Consolas,monospace;letter-spacing:1.8px;text-transform:uppercase;color:#38BDF8;margin-top:2px;">Enterprise &amp; Campus Identity Screening</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              {body_html}
              <p style="margin:24px 0 0 0;font-size:13px;line-height:1.6;color:#E2E8F0;">
                Regards,<br />
                <strong>SENTINEL ID Security Team</strong><br />
                <span style="color:#94A3B8;">Enterprise &amp; Campus Identity Screening</span>
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:16px 32px;background-color:#0B1220;border-top:1px solid #24354F;font-size:11px;line-height:1.5;color:#64748B;text-align:center;">
              SENTINEL ID Security Team &bull; This is an automated security notification. Please do not reply to this email.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def render_login_otp_html(
    otp_code: str,
    expires_minutes: int = 5,
    recipient_name: Optional[str] = None,
    has_inline_logo: bool = True,
) -> str:
    safe_name = html.escape(_safe_greeting_name(recipient_name))
    safe_otp = html.escape(otp_code)
    body = f"""<h1 style="margin:0 0 12px 0;font-size:21px;font-weight:700;color:#F8FAFC;letter-spacing:-0.2px;">Login Verification Code</h1>
<p style="margin:0 0 14px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">Hello {safe_name},</p>
<p style="margin:0 0 24px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">
  A login verification request was initiated for your registered SENTINEL ID account.
  Enter the six-digit code below on the login screen to finish signing in:
</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 24px auto;">
  <tr>
    <td align="center" style="background-color:#0B1220;border:2px solid #3B82F6;border-radius:14px;padding:22px 24px;">
      <div style="font-size:10px;font-family:Consolas,Courier New,monospace;letter-spacing:2px;text-transform:uppercase;color:#38BDF8;margin-bottom:8px;">One-Time Verification Code</div>
      <div style="font-family:'JetBrains Mono',Consolas,'Courier New',monospace;font-size:34px;font-weight:800;line-height:1.2;color:#F8FAFC;letter-spacing:10px;padding-left:10px;">{safe_otp}</div>
    </td>
  </tr>
</table>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#0F1A2C;border-left:3px solid #3B82F6;border-radius:6px;margin-bottom:20px;">
  <tr>
    <td style="padding:14px 18px;font-size:13px;line-height:1.6;color:#CBD5E1;">
      <div style="font-weight:700;color:#F8FAFC;margin-bottom:6px;">Security Information</div>
      <ul style="margin:0;padding-left:18px;color:#CBD5E1;">
        <li>This OTP expires in <strong>{expires_minutes} minutes</strong>.</li>
        <li>This OTP can only be used <strong>once</strong>.</li>
        <li><strong>Never share this OTP with anyone.</strong></li>
        <li>SENTINEL ID will <strong>never ask you to disclose your OTP</strong>.</li>
      </ul>
    </td>
  </tr>
</table>
<p style="margin:0;font-size:13px;line-height:1.6;color:#94A3B8;">
  If you did not initiate this login request, please ignore this email and consider updating your password
  if you suspect unauthorized access.
</p>"""
    return _render_email_shell(subject=OTP_EMAIL_SUBJECT, body_html=body, has_inline_logo=has_inline_logo)


def render_password_reset_plain_text(
    reset_url: str,
    expires_minutes: int = 15,
    recipient_name: Optional[str] = None,
) -> str:
    name = _safe_greeting_name(recipient_name)
    return (
        f"Hello {name},\n\n"
        "A password reset request was received for your SENTINEL ID account.\n\n"
        "Use the single-use link below to choose a new password:\n\n"
        f"{reset_url}\n\n"
        "Security Information:\n"
        f"- This link expires in {expires_minutes} minutes.\n"
        "- This link can only be used once.\n"
        "- Never share this link with anyone.\n"
        "- Resetting your password invalidates all existing active sessions.\n\n"
        "If you did not request a password reset, you can safely ignore this email.\n\n"
        "Regards,\n"
        "SENTINEL ID Security Team\n"
        "Enterprise & Campus Identity Screening\n\n"
        "This is an automated security notification. Please do not reply to this email.\n"
    )


def render_password_reset_html(
    reset_url: str,
    expires_minutes: int = 15,
    recipient_name: Optional[str] = None,
    has_inline_logo: bool = True,
) -> str:
    safe_name = html.escape(_safe_greeting_name(recipient_name))
    safe_url = html.escape(reset_url, quote=True)
    body = f"""<h1 style="margin:0 0 12px 0;font-size:20px;font-weight:700;color:#F8FAFC;">Reset Your Password</h1>
<p style="margin:0 0 14px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">Hello {safe_name},</p>
<p style="margin:0 0 24px 0;font-size:14px;line-height:1.6;color:#CBD5E1;">
  A password reset request was received for your SENTINEL ID account.
  Select the button below to create a new password:
</p>
<table role="presentation" cellspacing="0" cellpadding="0" align="center" style="margin:0 auto 20px auto;">
  <tr>
    <td style="background-color:#2563EB;border-radius:10px;">
      <a href="{safe_url}" style="display:inline-block;padding:13px 28px;font-family:Inter,Segoe UI,Arial,sans-serif;font-size:14px;font-weight:700;color:#FFFFFF;text-decoration:none;letter-spacing:0.3px;">Reset Password</a>
    </td>
  </tr>
</table>
<p style="margin:0 0 20px 0;font-size:12px;line-height:1.5;color:#94A3B8;word-break:break-all;">
  If the button does not open, copy and paste this link into your browser:<br />
  <span style="color:#60A5FA;font-family:Consolas,monospace;">{safe_url}</span>
</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#0F1A2C;border-left:3px solid #3B82F6;border-radius:6px;margin-bottom:20px;">
  <tr>
    <td style="padding:14px 18px;font-size:13px;line-height:1.6;color:#CBD5E1;">
      <div style="font-weight:700;color:#F8FAFC;margin-bottom:6px;">Security Information</div>
      <ul style="margin:0;padding-left:18px;color:#CBD5E1;">
        <li>This link expires in <strong>{expires_minutes} minutes</strong>.</li>
        <li>This link can only be used <strong>once</strong>.</li>
        <li><strong>Never share this link with anyone.</strong></li>
        <li>Resetting your password immediately signs out all active sessions.</li>
      </ul>
    </td>
  </tr>
</table>
<p style="margin:0;font-size:13px;line-height:1.6;color:#94A3B8;">
  If you did not request a password reset, please ignore this email; your current password remains unchanged.
</p>"""
    return _render_email_shell(subject=PASSWORD_RESET_EMAIL_SUBJECT, body_html=body, has_inline_logo=has_inline_logo)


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

    def _send_smtp_sync(self, msg: EmailMessage, *, envelope_sender: str, recipient: str) -> Optional[int]:
        server = self._open_smtp_session()
        try:
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            refused = server.send_message(msg, from_addr=envelope_sender, to_addrs=[recipient])
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
            return 250
        finally:
            try:
                server.quit()
            except Exception:
                try:
                    server.close()
                except Exception:
                    pass

    def build_email_message(
        self,
        *,
        to_email: str,
        subject: str,
        plain_body: str,
        html_body: str,
        logo_bytes: Optional[bytes] = None,
        message_id: Optional[str] = None,
    ) -> EmailMessage:
        """Builds an RFC 5322 multipart/alternative + multipart/related email with inline CID logo."""
        clean_to = _normalize_and_validate_recipient(to_email)
        from_email = str(settings.SMTP_FROM_EMAIL or "").strip()
        sender_domain = from_email.rsplit("@", 1)[1] if "@" in from_email else "sentinel-id.local"
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = formataddr((settings.SMTP_FROM_NAME or "SENTINEL ID Security Team", from_email))
        msg["To"] = clean_to
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = message_id or make_msgid(domain=sender_domain)
        msg["Auto-Submitted"] = "auto-generated"
        msg["X-Auto-Response-Suppress"] = "OOF, AutoReply"
        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype="html")
        if logo_bytes:
            payload = msg.get_payload()
            if isinstance(payload, list) and len(payload) >= 2:
                payload[1].add_related(
                    logo_bytes,
                    maintype="image",
                    subtype="png",
                    cid=f"<{LOGO_CONTENT_ID}>",
                    filename="sentinel-logo.png",
                    disposition="inline",
                )
        return msg

    async def _dispatch_email(
        self,
        *,
        to_email: str,
        subject: str,
        plain_body: str,
        html_body: str,
        logo_bytes: Optional[bytes],
    ) -> EmailDeliveryResult:
        attempt_ts = datetime.now(timezone.utc).isoformat()
        clean_to = _normalize_and_validate_recipient(to_email)
        masked_to = mask_email(clean_to)
        from_email = str(settings.SMTP_FROM_EMAIL or "").strip()
        sender_domain = from_email.rsplit("@", 1)[1] if "@" in from_email else "sentinel-id.local"
        msg_id = make_msgid(domain=sender_domain)

        if self._test_sender is not None:
            if (settings.ENVIRONMENT or "").lower() != "test":
                raise EmailDeliveryError(
                    "Email delivery configuration error.",
                    failure_category="CONFIGURATION_ERROR",
                    message_id=msg_id,
                    retryable=False,
                )
            await self._test_sender(clean_to, subject, plain_body, html_body)
            return EmailDeliveryResult(
                smtp_accepted=True,
                smtp_code=250,
                message_id=msg_id,
                masked_recipient=masked_to,
                attempt_timestamp=attempt_ts,
                failure_category=None,
                retryable=False,
            )

        if not self.is_smtp_configured():
            logger.error(
                "SMTP delivery skipped timestamp=%s recipient=%s message_id=%s failure_category=CONFIGURATION_MISSING retryable=False",
                attempt_ts,
                masked_to,
                msg_id,
            )
            raise EmailDeliveryError(
                "Email delivery service is not configured. Please contact support.",
                failure_category="CONFIGURATION_MISSING",
                message_id=msg_id,
                retryable=False,
            )

        msg = self.build_email_message(
            to_email=clean_to,
            subject=subject,
            plain_body=plain_body,
            html_body=html_body,
            logo_bytes=logo_bytes,
            message_id=msg_id,
        )

        try:
            smtp_code = await asyncio.to_thread(
                self._send_smtp_sync,
                msg,
                envelope_sender=from_email,
                recipient=clean_to,
            )
        except Exception as exc:
            category, code, retryable = _classify_smtp_exception(exc)
            # Log strictly safe diagnostic fields; never log credentials, OTPs, raw addresses, or raw SMTP responses.
            logger.error(
                "SMTP delivery failed timestamp=%s recipient=%s message_id=%s smtp_code=%s failure_category=%s retryable=%s",
                attempt_ts,
                masked_to,
                msg_id,
                code,
                category,
                retryable,
            )
            raise EmailDeliveryError(
                "Unable to submit verification email to the mail server.",
                failure_category=category,
                smtp_code=code,
                message_id=msg_id,
                retryable=retryable,
            ) from None

        logger.info(
            "SMTP accepted message timestamp=%s recipient=%s message_id=%s smtp_code=%s retryable=False inbox_confirmed=False",
            attempt_ts,
            masked_to,
            msg_id,
            smtp_code,
        )
        return EmailDeliveryResult(
            smtp_accepted=True,
            smtp_code=smtp_code,
            message_id=msg_id,
            masked_recipient=masked_to,
            attempt_timestamp=attempt_ts,
            failure_category=None,
            retryable=False,
        )

    async def send_login_otp_email(
        self,
        *,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 5,
        recipient_name: Optional[str] = None,
    ) -> EmailDeliveryResult:
        logo_bytes = load_official_logo_email_bytes()
        has_logo = logo_bytes is not None
        plain_body = render_login_otp_plain_text(
            otp_code,
            expires_minutes=expires_minutes,
            recipient_name=recipient_name,
        )
        html_body = render_login_otp_html(
            otp_code,
            expires_minutes=expires_minutes,
            recipient_name=recipient_name,
            has_inline_logo=has_logo,
        )
        return await self._dispatch_email(
            to_email=to_email,
            subject=OTP_EMAIL_SUBJECT,
            plain_body=plain_body,
            html_body=html_body,
            logo_bytes=logo_bytes,
        )

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        reset_url: str,
        expires_minutes: int = 15,
        recipient_name: Optional[str] = None,
    ) -> EmailDeliveryResult:
        logo_bytes = load_official_logo_email_bytes()
        has_logo = logo_bytes is not None
        plain_body = render_password_reset_plain_text(
            reset_url,
            expires_minutes=expires_minutes,
            recipient_name=recipient_name,
        )
        html_body = render_password_reset_html(
            reset_url,
            expires_minutes=expires_minutes,
            recipient_name=recipient_name,
            has_inline_logo=has_logo,
        )
        return await self._dispatch_email(
            to_email=to_email,
            subject=PASSWORD_RESET_EMAIL_SUBJECT,
            plain_body=plain_body,
            html_body=html_body,
            logo_bytes=logo_bytes,
        )


email_service = EmailService()
