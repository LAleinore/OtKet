"""Email provider adapters: simulated (default) or SMTP (STARTTLS) when configured and demo mode is off."""
from __future__ import annotations

import smtplib
import uuid
from email.message import EmailMessage

from app.core.config import get_settings
from app.notifications.sms_provider import SendResult


class SimulatedEmailProvider:
    name = "email-simulator"
    simulated = True

    def send(self, to: str, subject: str, body: str) -> SendResult:
        if to.endswith(".fail"):
            return SendResult("FAILED", self.name, None, "Simulated mailbox failure")
        return SendResult("SENT", self.name, f"SIM-{uuid.uuid4().hex[:12]}")


class SmtpEmailProvider:
    name = "email-smtp"
    simulated = False

    def send(self, to: str, subject: str, body: str) -> SendResult:
        s = get_settings()
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.smtp_from or s.smtp_user, to, subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
            return SendResult("SENT", self.name, None, simulated=False)
        except (smtplib.SMTPException, OSError) as exc:
            return SendResult("FAILED", self.name, None, f"SMTP error: {type(exc).__name__}", simulated=False)


def email_live() -> bool:
    s = get_settings()
    return bool(s.smtp_host) and not s.notifications_demo_mode


def get_email_provider(recipient_simulated: bool):
    return SmtpEmailProvider() if (email_live() and not recipient_simulated) else SimulatedEmailProvider()
