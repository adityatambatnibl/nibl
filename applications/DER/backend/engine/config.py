"""
Report engine constants (same values as the old EMP AND MAC config.py - the calculation is unchanged).
Paths point into applications/DER/data (STORAGE_DIR in backend/.env).
"""
import re
from pathlib import Path

from app.settings import settings

DATA = Path(settings.data_dir)
NORMS_FILE = DATA / "norms" / "NIBL_Final_Norms.xlsx"      # replace this file to use new norms (admin can upload it on screen)
OUTPUT_DIR = DATA / "reports"                                # <report date>/ mailed copies + the all-days Excel files
UPLOAD_DIR = DATA / "uploads"                                # every DPR + stop code upload, one folder each
LOGO_FILE = DATA / "assets" / "nrb_analytics_logo.png"
HEAD_LOGO = DATA / "assets" / "nrb_logo.png"
REGISTER_R1 = OUTPUT_DIR / "Report1_Operator_Productivity_ALL_DAYS.xlsx"
REGISTER_R2 = OUTPUT_DIR / "Report2_Machine_Productivity_Downtime_ALL_DAYS.xlsx"

SHIFT_HOURS = 8
GREEN_MIN = 100.0
AMBER_MIN = 85.0
MIN_VALID_RUN_MIN = 10
MAX_VALID_PRODUCTIVITY = 300.0
TH_TO_NOS = 1000
TH_NORM_LIMIT = 10000
REPEAT_DAYS = 3
LONG_BREAKDOWN_MIN = 120
STOP_CATEGORY = {
    "2201": "Breakdown",
    "1102": "Setup / Changeover", "1202": "Setup / Changeover", "3604": "Setup / Changeover",
    "1709": "No material", "3702": "No material", "3802": "No material",
    "1609": "No operator",
    "1803": "Tool change", "1909": "Tool change", "1313": "Tool change",
    "1409": "Quality hold", "1413": "Quality hold", "2007": "Quality hold",
    "2609": "Power",
    "2509": "No plan",
}
CATEGORIES = ["Breakdown", "Setup / Changeover", "No material", "No operator", "Tool change",
              "Quality hold", "Power", "No plan", "Others"]
SHOW_TOP_REASON_DEPT = False


def to_rel(p) -> str:
    """Store file paths in the database RELATIVE to the data folder, so the data folder can be moved
    (another drive, the server, a restored backup) without breaking links."""
    p = Path(p)
    try:
        return p.resolve().relative_to(DATA.resolve()).as_posix()
    except ValueError:
        return str(p)


def from_db(s: str) -> Path:
    """Path stored in the database -> real file. Accepts relative paths (new) and absolute ones
    (older rows); an absolute path from another folder/PC is re-anchored at its reports/ or uploads/ part."""
    s = str(s or "")
    p = Path(s)
    if not p.is_absolute() and not re.match(r"^[A-Za-z]:[\\/]", s):
        return DATA / p
    if p.exists():
        return p
    t = s.replace("\\", "/")
    for part in ("/reports/", "/uploads/", "/norms/", "/assets/"):
        i = t.lower().rfind(part)
        if i >= 0:
            return DATA / t[i + 1:]
    return p
