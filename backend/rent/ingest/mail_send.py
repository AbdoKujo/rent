"""Send an answer by e-mail from the user's OWN mailbox (same login as the IMAP settings)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

KNOWN_SMTP = {
    "imap.gmail.com": ("smtp.gmail.com", 465),
    "imap.googlemail.com": ("smtp.gmail.com", 465),
    "outlook.office365.com": ("smtp.office365.com", 587),
    "imap-mail.outlook.com": ("smtp-mail.outlook.com", 587),
    "imap.mail.yahoo.com": ("smtp.mail.yahoo.com", 465),
    "imap.orange.fr": ("smtp.orange.fr", 465),
    "imap.free.fr": ("smtp.free.fr", 465),
    "imap.sfr.fr": ("smtp.sfr.fr", 465),
    "imap.laposte.net": ("smtp.laposte.net", 465),
    "imap.mail.me.com": ("smtp.mail.me.com", 587),
}


def smtp_server(config: dict) -> tuple[str, int]:
    if config.get("smtp_host"):
        return config["smtp_host"], int(config.get("smtp_port") or 465)
    host = (config.get("host") or "").lower()
    if host in KNOWN_SMTP:
        return KNOWN_SMTP[host]
    return (host.replace("imap.", "smtp.", 1) if host.startswith("imap.") else host), 465


def send_reply(config: dict, *, to: str, subject: str, body: str, from_name: str = "", in_reply_to: str = "",
               references: str = "") -> str:
    """Returns the Message-ID of what was sent."""
    host, port = smtp_server(config)
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, config["user"])) if from_name else config["user"]
    msg["To"] = to
    msg["Subject"] = subject if subject.lower().startswith(("re:", "ré:")) else f"Re: {subject}"
    msg["Message-ID"] = make_msgid(domain=config["user"].split("@")[-1] or None)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = f"{references} {in_reply_to}".strip()
    msg.set_content(body)
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
    with server:
        if port != 465:
            server.starttls()
        server.login(config["user"], config["password"])
        server.send_message(msg)
    return msg["Message-ID"]
