"""Settings changed on screen (recipients ...), stored in settings_kv."""
from sqlalchemy.orm import Session

from app.models import SettingKV

DEFAULT_RECIPIENTS = {
    "operator_to": ["yash.davkhar@nibl.in"], "operator_cc": [],
    "machine_to": ["yash.davkhar@nibl.in"], "machine_cc": [],
    "approver": ["yash.davkhar@nibl.in"],          # gets [APPROVAL] mails; a reply "ok" from these addresses sends the report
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
