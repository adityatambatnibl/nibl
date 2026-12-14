"""SMTP sending (reports, approval, HR mail) - same behaviour as the old EMP AND MAC mailer."""
from __future__ import annotations

import base64
import mimetypes
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from app.settings import settings

log = logging.getLogger("der.mail")


def send(to, cc, subject, html_body, attachments=(), save_copy_dir: Path | None = None, inline: dict | None = None) -> None:
    to, cc = [x for x in to if x], [x for x in (cc or []) if x and x not in to]
    if settings.DEV_REDIRECT_MAIL_TO.strip() and settings.ENVIRONMENT.lower() != "production":   # test PC only - never on the server
        subject = f"[TEST - real: {', '.join(to + cc) or '-'}] {subject}"
        to, cc = [settings.DEV_REDIRECT_MAIL_TO.strip()], []
    msg = EmailMessage()
    msg["From"] = formataddr((settings.MAIL_SENDER_NAME, settings.MAIL_USER))
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg["X-NIBL-DER"] = "1"          # marks DER's own mails, so the DPR mail check never reads them as a DPR mail
    msg.set_content("Please open this mail in an HTML-capable mail client.")
    msg.add_alternative(html_body, subtype="html")
    for cid, path in (inline or {}).items():
        path = Path(path)
        if f"cid:{cid}" in html_body and path.exists():
            msg.get_payload()[1].add_related(path.read_bytes(), maintype="image", subtype=path.suffix.lstrip(".").replace("jpg", "jpeg"),
                                             cid=f"<{cid}>", filename=path.name, disposition="inline")
    for p in attachments:
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        if str(p).lower().endswith(".xlsx"):
            ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        main, sub = ctype.split("/", 1)
        msg.add_attachment(Path(p).read_bytes(), maintype=main, subtype=sub, filename=Path(p).name)
    if save_copy_dir:
        save_copy_dir.mkdir(parents=True, exist_ok=True)
        copy = html_body
        for cid, path in (inline or {}).items():
            if Path(path).exists():
                copy = copy.replace(f"cid:{cid}", "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode())
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in subject)[:100]
        (save_copy_dir / f"{safe}.html").write_text(copy, encoding="utf-8")
    if settings.DRY_RUN or not settings.EMAIL_ENABLED or not settings.MAIL_USER:
        log.info("[not sent - DRY_RUN / EMAIL_ENABLED=false] %s -> %s", subject, ", ".join(to + cc))
        return
    if not to:
        log.warning("No recipient for %s - not sent", subject)
        return
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=60) as s:
        s.starttls()
        s.login(settings.MAIL_USER, settings.MAIL_PASSWORD.replace(" ", ""))
        s.send_message(msg)
    log.info("Sent: %s -> %s", subject, ", ".join(to + cc))
