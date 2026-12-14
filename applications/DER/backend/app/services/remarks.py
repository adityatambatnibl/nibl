"""Remark column of the DPR -> Worker ID of the casual / contract worker master.

The DPR filler types the Worker ID in the 'remarks' column. cv1, CV1, cv0001, CV0001, "CV 1", "cv-01" are all the
same worker CV0001: letters (upper case) + the number without leading zeros are compared."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.models import Worker

_ID = re.compile(r"^\s*([A-Za-z]{1,6})\s*[-_/.]?\s*0*(\d{1,7})\s*$")


def key(value) -> tuple[str, int] | None:
    m = _ID.match(str(value or ""))
    return (m.group(1).upper(), int(m.group(2))) if m else None


def worker_index(db: Session) -> dict:
    """key -> (worker_id, name); exact upper-case Worker ID also works for IDs that do not look like letters+number."""
    idx = {}
    for w in db.query(Worker).all():
        k = key(w.worker_id)
        idx[k or w.worker_id.strip().upper()] = (w.worker_id, w.name)
    return idx


def match(idx: dict, remark: str):
    """(worker_id, name) or None."""
    r = str(remark or "").strip()
    if not r:
        return None
    return idx.get(key(r)) or idx.get(r.upper())
