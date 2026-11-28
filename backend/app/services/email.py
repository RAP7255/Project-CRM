"""SMTP-backed email provider with a swappable interface."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.core.config import get_settings


class EmailProvider:
    def send(self, recipients: list[str], subject: str, body: str, cc: list[str] | None = None) -> str:
        raise NotImplementedError


class SMTPEmailProvider(EmailProvider):
    def __init__(self):
        self.settings = get_settings()

    def send(self, recipients: list[str], subject: str, body: str, cc: list[str] | None = None) -> str:
        settings = self.settings
        if not settings.smtp_host or not settings.smtp_from:
            raise RuntimeError("SMTP is not configured")
        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = ", ".join(recipients)
        if cc:
            message["Cc"] = ", ".join(cc)
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as client:
            if settings.smtp_tls:
                client.starttls()
            if settings.smtp_user and settings.smtp_password:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)
        return f"smtp:{settings.smtp_host}:{id(message)}"


def get_provider() -> EmailProvider:
    return SMTPEmailProvider()
