"""Settings changed on screen (recipients ...), stored in settings_kv."""
from sqlalchemy.orm import Session

from app.models import SettingKV

DEFAULT_RECIPIENTS = {
    "operator_to": ["yash.davkhar@nibl.in"], "operator_cc": [],
    "machine_to": ["yash.davkhar@nibl.in"], "machine_cc": [],
    "approver": ["yash.davkhar@nibl.in"],          # gets [APPROVAL] mails with the 3-choice checklist
    "dpr_filler": [],                              # "data issue" mails (+ the person who uploaded that DPR)
    "developer": ["yash.davkhar@nibl.in"],         # "formatting issue" mails
    "raw_files": ["yash.davkhar@nibl.in"],         # [RAW FILES] mail: the DPR + stop code files and the Employee ID changes
    "no_dpr": ["yash.davkhar@nibl.in"],            # "no DPR received today" mail after the mail check window
    "admin": ["yash.davkhar@nibl.in"],             # error alerts
    "hr_daily": ["yash.davkhar@nibl.in", "santosh.raut@nibl.in"],
}


def get(db: Session, key: str, default=None):
    row = db.get(SettingKV, key)
    return default if row is None else row.value


def put(db: Session, key: str, value) -> None:
    row = db.get(SettingKV, key)
    if row is None:
        db.add(SettingKV(key=key, value=value))
    else:
        row.value = value
    db.commit()


def recipients(db: Session) -> dict:
    r = dict(DEFAULT_RECIPIENTS)
    r.update(get(db, "recipients", {}) or {})
    return r


DEFAULT_INTAKE = {"enabled": True, "senders": ["jagdish.jadhav@nibl.in", "yash.davkhar@nibl.in"], "start": "09:00", "end": "17:30"}


def intake(db: Session) -> dict:
    r = dict(DEFAULT_INTAKE)
    saved = dict(get(db, "intake", {}) or {})
    if "sender" in saved and "senders" not in saved:          # saved before several senders were possible
        saved["senders"] = list(dict.fromkeys(([saved["sender"]] if saved["sender"] else []) + DEFAULT_INTAKE["senders"]))
    saved.pop("sender", None)
    r.update(saved)
    return r
