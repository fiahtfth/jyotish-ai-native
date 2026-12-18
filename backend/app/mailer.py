"""Account messages via Resend HTTPS or SMTP with STARTTLS."""
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlsplit

import httpx

from .config import settings

log = logging.getLogger(__name__)


def configured() -> bool:
    if settings.RESEND_API_KEY or settings.RESEND_FROM:
        # The provider's shared test domain can only reach its owner.
        try:
            base = urlsplit(settings.PUBLIC_BASE_URL)
            address = parseaddr(settings.RESEND_FROM)[1].lower()
            return bool(settings.RESEND_API_KEY and "@" in address and not address.endswith("@resend.dev")
                        and base.scheme == "https" and base.hostname and not base.username
                        and not base.query and not base.fragment)
        except ValueError:
            return False
    return bool(settings.SMTP_HOST)


def send_email(to: str, subject: str, body: str) -> bool:
    """Best effort. Never log addresses, tokens or the provider's response body."""
    try:
        if not configured():
            log.warning("Email delivery is disabled")
            return False
        if settings.RESEND_API_KEY:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
                json={"from": settings.RESEND_FROM, "to": [to], "subject": subject, "text": body},
                timeout=15, follow_redirects=False)
            if not response.is_success:
                log.error("Email provider rejected request (HTTP %s)", response.status_code)
                return False
            return True
        msg = EmailMessage()
        msg["From"] = settings.SMTP_FROM
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
            s.starttls(context=ssl.create_default_context())
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as exc:  # network/auth errors must not break the request
        log.error("Email delivery failed (%s)", type(exc).__name__)
        return False
