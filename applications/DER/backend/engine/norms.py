"""Load NIBL Final Norms and expand every machine x operation combination in a cell."""
from __future__ import annotations
import re
import numpy as np
import pandas as pd
from engine import config


def mkey(x) -> str:
    """Normalise a machine code for matching: 'MCH//0292 ' -> 'MCH/0292'."""
    return re.sub(r"/+", "/", re.sub(r"\s+", "", str(x).upper()))


def load(path=config.NORMS_FILE):
    n = pd.read_excel(path, "Final Norms", header=3).iloc[:, 1:]
    n.columns = [str(c).strip() for c in n.columns]
    ct_col = next(c for c in n.columns if c.lower().startswith("agreed ct"))   # "Agreed CT / CT ..." (header text may change)
    rows = []
    for i, r in n.iterrows():
        macs = [mkey(m) for m in re.split(r"[,;&]", str(r["Machine no"])) if m.strip() and m.strip().upper() not in ("NT", "NAN")]
        ops = [re.sub(r"\.0$", "", o.strip()) for o in re.split(r"[,;&/]", str(r["Operation no"])) if o.strip() and o.strip().upper() not in ("NT", "NAN")]
        item = str(r["Item code"]).strip().upper()
        ct = pd.to_numeric(r[ct_col], errors="coerce")
        q = pd.to_numeric(r["qty/shift"], errors="coerce")
        uom = " ".join(str(r["Unit of measurement"]).upper().split())
        qty8 = "QTY/8" in uom.replace(" ", "")
        if not macs or not ops or item in ("NT", "NAN", ""):
            continue
        if qty8:                                   # UOM "NOS qty/8": per hour = Qty/Shift / 8
            if pd.isna(q) or q <= 0:
                continue
            rate, basis = q / 8, "Qty/Shift ÷ 8"
        elif ct > 0:                               # UOM "NOS": per hour = 3600 / CT
            rate, basis = 3600 / ct, "3600 ÷ CT"
        elif q > 0:                                # NOS but cycle time blank -> Qty/Shift / 8
            rate, basis = q / 8, "Qty/Shift ÷ 8 (CT blank)"
        else:
            continue
        for m in macs:
            for o in ops:
                rows.append(dict(machine_key=m, op_no=o, item_no=item, rate_hr=rate, basis=basis, op_name=str(r["Operation name"]).strip(),
                                 dept=str(r["Department"]).strip(), norm_row=i + 5))
    a = pd.DataFrame(rows)
    # same combination listed twice with different rates -> most common, else lowest
    def pick(g):
        vc = g.rate_hr.round(4).value_counts()
        rate = vc.index[0] if (vc.iloc[0] > 1 or len(vc) == 1) else g.rate_hr.min()
        h = g.iloc[(g.rate_hr - rate).abs().argmin()]
        return pd.Series(dict(rate_hr=rate, basis=basis, op_name=h.op_name))
    N = a.groupby(["machine_key", "op_no", "item_no"]).apply(pick).reset_index()
    machine_dept = a.sort_values("norm_row").drop_duplicates("machine_key").set_index("machine_key").dept.to_dict()
    return N, machine_dept


def machine_names(path=config.NORMS_FILE) -> dict:
    """machine key -> machine name from Final Norms (first name listed for the machine)."""
    n = pd.read_excel(path, "Final Norms", header=3).iloc[:, 1:]
    n.columns = [str(c).strip() for c in n.columns]
    out = {}
    for m, nm in zip(n["Machine no"], n["Machine name"]):
        nm = str(nm).strip()
        if nm.upper() in ("", "NAN", "NT"):
            continue
        for k in re.split(r"[,;&]", str(m)):
            k = mkey(k)
            if k and k not in ("NT", "NAN"):
                out.setdefault(k, nm)
    return out
