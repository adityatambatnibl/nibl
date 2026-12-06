"""Error alerts by mail to the DER admins (Settings -> Mail recipients -> "admin"), like the old EMP AND MAC
run_daily alert. The same problem is mailed at most once an hour, so a job that fails every minute
(e.g. the approval mail check when Gmail is down) does not flood the inbox. Never raises."""
from __future__ import annotations

import html
import logging
import socket
import threading
import time
import traceback
from datetime import datetime

log = logging.getLogger("der.alerts")
_last: dict[str, float] = {}
_lock = threading.Lock()
EVERY_SECONDS = 3600


def alert(subject: str, exc: BaseException | None = None, detail: str = "") -> bool:
    key = subject[:200]
    with _lock:
        if time.time() - _last.get(key, 0) < EVERY_SECONDS:
            return False
        _last[key] = time.time()
    try:
        from app.db import SessionLocal
        from app.services import kv, mailer
        with SessionLocal() as db:
            to = kv.recipients(db).get("admin") or []
        tb = "".join(traceback.format_exception(exc)) if exc else ""
        body = (f"<html><body style='font-family:Arial;font-size:13px;color:#333'>"
                f"<p style='color:#C8102E;font-size:15px'><b>DER - {html.escape(subject)}</b></p>"
                f"<p>{html.escape(detail) if detail else ''}</p>"
                + (f"<p><b>Error:</b> {html.escape(f'{type(exc).__name__}: {exc}')}</p>" if exc else "")
                + f"<p style='color:#6b6b6b'>Time: {datetime.now():%d-%b-%Y %H:%M:%S} &nbsp;|&nbsp; Server: {html.escape(socket.gethostname())}</p>"
                + (f"<pre style='background:#f6f6f6;border:1px solid #ddd;padding:10px;font-size:11px;white-space:pre-wrap'>{html.escape(tb[-6000:])}</pre>" if tb else "")
                + "<p>The same problem is mailed at most once an hour. Full log: applications\\DER\\backend\\logs\\stderr.log</p>"
                  "<p>- DER (Employee &amp; Machine Efficiency)</p></body></html>")
        mailer.send(to, [], f"[DER error] {subject}", body)
        return True
    except Exception:
        log.exception("Could not send the error alert '%s'", subject)
        return False
