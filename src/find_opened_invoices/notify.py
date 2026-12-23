"""Email the report to a fixed list of recipients over SMTP.

Settings come from the [email] and [smtp] sections of the settings file (see
examples/settings.example.ini). The SMTP password can come from the
FOI_SMTP_PASSWORD environment variable instead of the file.
"""

from __future__ import annotations

import configparser
import os
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

PASSWORD_ENV = "FOI_SMTP_PASSWORD"
XLSX = ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class SettingsError(ValueError):
    pass


@dataclass
class EmailConfig:
    host: str
    port: int
    security: str  # starttls | ssl | none
    user: str
    password: str
    sender: str
    to: list[str] = field(default_factory=list)
    subject_prefix: str = "דוח חשבוניות פתוחות"


def email_config(cp: configparser.ConfigParser) -> EmailConfig | None:
    """The email settings, or None if no recipients are configured."""
    mail = cp["email"] if cp.has_section("email") else {}
    to = [a for a in re.split(r"[,;\s]+", mail.get("to", "")) if a]
    if not to:
        return None
    if not cp.has_section("smtp") or not cp["smtp"].get("host"):
        raise SettingsError("[smtp] host is missing")
    smtp = cp["smtp"]
    security = smtp.get("security", "starttls").lower()
    if security not in ("starttls", "ssl", "none"):
        raise SettingsError("[smtp] security must be starttls, ssl or none")
    user = smtp.get("user", "")
    password = os.environ.get(PASSWORD_ENV) or smtp.get("password", "")
    if user and not password:
        raise SettingsError(f"[smtp] password is empty: fill it in (Gmail: an app password) or set {PASSWORD_ENV}")
    sender = mail.get("from", "") or user
    placeholders = [a for a in [*to, sender] if a.lower().endswith("@example.com")]
    if placeholders:
        raise SettingsError(f"replace the example addresses in [email]: {', '.join(placeholders)}")
    return EmailConfig(
        host=smtp["host"],
        port=smtp.getint("port", 465 if security == "ssl" else 587),
        security=security,
        user=user,
        password=password,
        sender=sender,
        to=to,
        subject_prefix=mail.get("subject_prefix", EmailConfig.subject_prefix),
    )


def send_email(cfg: EmailConfig, subject: str, body: str, attachments: list[Path] = ()) -> None:
    msg = EmailMessage()
    msg["From"] = cfg.sender
    msg["To"] = ", ".join(cfg.to)
    msg["Subject"] = f"{cfg.subject_prefix} – {subject}" if cfg.subject_prefix else subject
    msg.set_content(body)
    for attachment in attachments:
        msg.add_attachment(attachment.read_bytes(), maintype=XLSX[0], subtype=XLSX[1], filename=attachment.name)

    context = ssl.create_default_context()
    if cfg.security == "ssl":
        server = smtplib.SMTP_SSL(cfg.host, cfg.port, context=context, timeout=60)
    else:
        server = smtplib.SMTP(cfg.host, cfg.port, timeout=60)
    with server:
        if cfg.security == "starttls":
            server.starttls(context=context)
        if cfg.user:
            server.login(cfg.user, cfg.password)
        server.send_message(msg)
