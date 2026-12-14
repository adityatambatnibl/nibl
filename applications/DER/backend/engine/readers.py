"""Read the NAV (Jet Reports) DPR and stop code Excel files."""
from __future__ import annotations
import logging
from datetime import date, datetime
from pathlib import Path
import numpy as np
import pandas as pd
from engine import config

log = logging.getLogger(__name__)


def code(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = str(v).strip()
    return "" if t.lower() in ("nan", "none") else t


def to_date(v):
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not pd.isna(v) and 30000 < v < 60000:
        return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(v))).date()
    return None


def find_table(path: Path, required: list[str], prefer_sheet: str | None = None) -> pd.DataFrame:
    """Jet Reports sheets have hidden helper rows; find the header row that has all required columns."""
    xls = pd.ExcelFile(path)
    sheets = list(xls.sheet_names)
    if prefer_sheet in sheets:
        sheets.remove(prefer_sheet)
        sheets.insert(0, prefer_sheet)
    for sh in sheets:
        raw = pd.read_excel(xls, sh, header=None)
        for i in range(min(40, len(raw))):
            row = raw.iloc[i]
            if str(row.iloc[0]).strip().lower() == "hide":
                continue
            labels = {}
            for j, v in row.items():
                if pd.notna(v):
                    labels.setdefault(str(v).strip(), j)          # a repeated header keeps its first column
            if all(r in labels for r in required):
                t = raw.iloc[i + 1:, list(labels.values())].copy()
                t.columns = list(labels.keys())
                log.info("%s: table on sheet '%s' row %d", path.name, sh, i + 1)
                return t
    raise ValueError(f"{path.name}: no table with columns {required}")


def _col(t, name):
    return t[name] if name in t.columns else pd.Series(np.nan, index=t.index)


def remark_column(columns) -> str | None:
    """The DPR column with the casual worker IDs - found by its header wherever it is (first, middle or last column).
    'remarks', 'Remarks', 'REMARK', 'Remarks:', 'Remark (Worker ID)' all count."""
    for c in columns:
        if "".join(ch for ch in str(c).lower() if ch.isalpha()).startswith("remark"):
            return c
    return None


def read_dpr(path: Path) -> pd.DataFrame:
    t = find_table(path, ["Posting Date", "No.", "Operation No.", "Good Quantity"], "Details")
    d = pd.DataFrame({
        "entry_no": pd.to_numeric(_col(t, "Entry No."), errors="coerce"),
        "date": t["Posting Date"].map(to_date),
        "shift": _col(t, "Work Shift Code").map(code).str.upper(),
        "machine_no": t["No."].map(code),
        "machine_name": _col(t, "Machine Center - Name").map(code),
        "work_center": _col(t, "Work Center - Name").map(code),
        "op_no": t["Operation No."].map(code),
        "item_no": _col(t, "Item No.").map(code).str.upper(),
        "item_name": _col(t, "Item - Description").map(code),
        "good": pd.to_numeric(t["Good Quantity"], errors="coerce").fillna(0.0),
        "ng": pd.to_numeric(_col(t, "Not Good Quantity"), errors="coerce").fillna(0.0),
        "uom": _col(t, "Unit of Measure Code").map(code).str.upper(),
        "run_min": pd.to_numeric(_col(t, "Run Time"), errors="coerce").fillna(0.0),
        "emp_id": _col(t, "Employee ID").map(code),
        "emp_name": _col(t, "Employee Name").map(code).str.strip(),
        # new column (Dec 2026): the DPR filler writes the casual / contract Worker ID here (cv1, CV0001 ...)
        "remark": _col(t, remark_column(t.columns) or "Remarks").map(code).str.strip(),
    })
    d = d[d["date"].notna() & (d["machine_no"] != "")].copy()
    d["shift"] = d["shift"].where(d["shift"].isin(["A", "B", "C"]), "")
    d.loc[d["uom"] == "TH", ["good", "ng"]] *= config.TH_TO_NOS
    d = d.reset_index(drop=True)
    d.attrs["remark_column"] = remark_column(t.columns)      # None = the DPR has no Remarks column
    return d


def read_stops(path: Path) -> pd.DataFrame:
    t = find_table(path, ["Posting Date", "Machine Center No", "Stop Time(Min)", "Stop Code"], "Report")
    s = pd.DataFrame({
        "date": t["Posting Date"].map(to_date),
        "machine_no": t["Machine Center No"].map(code),
        "shift": _col(t, "Work Shift Code").map(code).str.upper(),
        "stop_min": pd.to_numeric(t["Stop Time(Min)"], errors="coerce").fillna(0.0),
        "stop_code": t["Stop Code"].map(code),
        "stop_desc": _col(t, "Stop - Description").map(code).str.strip(),
        "cap": pd.to_numeric(_col(t, "CapLedgerEntry"), errors="coerce"),   # = DPR Entry No.
    })
    s = s[s["date"].notna() & (s["machine_no"] != "") & (s["stop_min"] > 0)].copy()   # drops the "Total" line
    s["shift"] = s["shift"].where(s["shift"].isin(["A", "B", "C"]), "")
    s["category"] = s["stop_code"].map(config.STOP_CATEGORY).fillna("Others")
    s["stop_desc"] = s["stop_desc"].where(s["stop_desc"] != "", "Code " + s["stop_code"])
    return s.reset_index(drop=True)


def report_date(dpr: pd.DataFrame, stops: pd.DataFrame):
    """The report date is the posting date inside the files (e.g. 19112026 -> 19-11-2026)."""
    d = dpr["date"].mode().iloc[0]
    if len(stops) and stops["date"].mode().iloc[0] != d:
        log.warning("Stop code report date %s differs from DPR date %s", stops["date"].mode().iloc[0], d)
    return d
