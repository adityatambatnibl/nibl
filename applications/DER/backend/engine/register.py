"""One Excel file per report that keeps every report day: one sheet per date ('24-Nov-2026'), newest first.
A new report adds (or replaces) its date's sheet; the copy saved in output/<date>/ is what gets mailed."""
from __future__ import annotations
import logging
import shutil
from datetime import datetime
from pathlib import Path
from openpyxl import Workbook, load_workbook

log = logging.getLogger(__name__)


def _key(name):
    try:
        return datetime.strptime(name, "%d-%b-%Y")
    except ValueError:
        return datetime.min


def add_day(register: Path, snapshot: Path, rd, write_sheet) -> bool:
    """write_sheet(ws) fills the day's sheet. Saves snapshot (always) and register (False if the file is open in Excel)."""
    name = rd.strftime("%d-%b-%Y")
    side = register.with_suffix(".latest.txt")          # newest mailed copy - used when the all-days file was open in Excel last time
    base = register if register.exists() else None
    if side.exists():
        cand = Path(side.read_text(encoding="utf-8").strip())
        if cand.exists() and cand != snapshot and (base is None or cand.stat().st_mtime > base.stat().st_mtime + 1):
            base = cand
    if base is not None:
        wb = load_workbook(base)
    else:
        wb = Workbook(); wb.remove(wb.active)
    if name in wb.sheetnames:
        del wb[name]
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    write_sheet(ws)
    wb._sheets.sort(key=lambda s: _key(s.title), reverse=True)
    wb.active = 0
    for s in wb.worksheets:
        s.sheet_view.tabSelected = s.title == name
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    wb.save(snapshot)
    side.write_text(str(snapshot), encoding="utf-8")
    try:
        register.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(snapshot, register)
        return True
    except PermissionError:
        log.warning("%s is open in Excel – not updated now; the mailed copy %s has today's sheet. Close the file; the next report adds it again.",
                    register.name, snapshot.name)
        return False
