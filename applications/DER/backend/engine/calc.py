"""All calculations for Report 1 (operators) and Report 2 (machines)."""
from __future__ import annotations
import numpy as np
import pandas as pd
from engine import config
from engine.norms import mkey


def hrs_txt(h: float) -> str:
    return f"{h:.2f}".rstrip("0").rstrip(".") + " hrs"


def stop_text(st: pd.DataFrame) -> str:
    """'(2 hrs) 2509 – Unplanned; (0.5 hrs) 1102 – Setup & Adjustment Loss'"""
    if st.empty:
        return ""
    g = st.groupby(["stop_code", "stop_desc"], as_index=False).stop_min.sum().sort_values("stop_min", ascending=False)
    return "; ".join(f"({hrs_txt(r.stop_min / 60)}) {r.stop_code} – {r.stop_desc.title()}" for r in g.itertuples())


def manual_machines(dpr) -> set:
    """Machine Nos whose machine name is 'MANUAL' (hand work booked on a dummy machine) - not counted in any report."""
    if "machine_name" not in dpr.columns:
        return set()
    return set(dpr.loc[dpr["machine_name"].fillna("").astype(str).str.strip().str.upper() == "MANUAL", "machine_no"])


def prepare(dpr, stops, N, machine_dept, rd, label=lambda m: m):
    manual = manual_machines(dpr)
    dpr = dpr[~dpr["machine_no"].isin(manual)]
    stops = stops[~stops["machine_no"].isin(manual)]
    d = dpr[dpr["date"] == rd].copy()
    s = stops[(stops["date"] == rd) | stops.cap.isin(dpr.loc[dpr["date"] == rd, "entry_no"])].copy()   # + lines linked to today's entries
    d["machine_key"] = d.machine_no.map(mkey)
    d = d.merge(N, on=["machine_key", "op_no", "item_no"], how="left")
    d["section"] = [machine_dept.get(k) or (wc.title() if wc else "Unmapped") for k, wc in zip(d.machine_key, d.work_center)]
    d["machine_label"] = d.machine_no.map(label)
    d["emp_id"] = d.emp_id.replace("", "NO-ID")
    # NAV often books the stop codes on a separate zero entry (0 min, 0 qty) of the same shift + machine + part + operation +
    # employee. Keep every Entry No of that group with the production row, so its stop lines (CapLedgerEntry) are found.
    lk = ["shift", "machine_no", "item_no", "op_no", "emp_id"]
    links = d.groupby(lk, dropna=False).entry_no.agg(lambda x: set(x.dropna()))
    d = d[(d.good > 0) | (d.ng > 0) | (d.run_min > 0)].copy()
    d["link_entries"] = [links.get(k, set()) for k in zip(*[d[c] for c in lk])]
    d["hours"] = d.run_min / 60
    d["norm_qty"] = d.rate_hr * d.hours                    # (3600 / CT) x hours worked
    status, reason = [], []
    for r in d.itertuples():
        if pd.isna(r.rate_hr):
            status.append("NO NORM"); reason.append("No norm in Final Norms for this Machine + Operation + Part – productivity not calculated")
        elif r.run_min <= config.MIN_VALID_RUN_MIN:
            status.append("NOT COUNTED"); reason.append(f"Run time {r.run_min:.0f} min (≤{config.MIN_VALID_RUN_MIN} min) – NAV run time not entered properly")
        elif r.norm_qty > 0 and r.good / r.norm_qty * 100 > config.MAX_VALID_PRODUCTIVITY:
            status.append("NOT COUNTED"); reason.append(f"{r.good / r.norm_qty * 100:.0f}% is above {config.MAX_VALID_PRODUCTIVITY:.0f}% – check run time / norm in NAV")
        else:
            status.append("COUNTED"); reason.append("")
    d["status"], d["reason"] = status, reason
    d["earned_h"] = np.where(d.status == "COUNTED", d.good / d.rate_hr, 0.0)   # hours the OK qty is worth at norm
    d["count_h"] = np.where(d.status == "COUNTED", d.hours, 0.0)
    s["section"] = s.machine_no.map(lambda m: machine_dept.get(mkey(m)) or "Unmapped")
    s["machine_label"] = s.machine_no.map(label)
    return d, s


# ---------------------------------------------------------------- Report 1
def operator_report(d, s, history_daily):
    keys = ["shift", "section", "emp_id", "emp_name", "machine_no", "machine_label", "item_no", "item_name", "op_no", "op_name", "status", "reason"]
    o = d.groupby(keys, as_index=False, dropna=False).agg(
        hours=("hours", "sum"), norm_qty=("norm_qty", "sum"), good=("good", "sum"), ng=("ng", "sum"),
        earned_h=("earned_h", "sum"), count_h=("count_h", "sum"), entries=("link_entries", lambda x: set().union(*x)))
    o["prod"] = np.where(o.status == "COUNTED", o.good / o.norm_qty * 100, np.nan)
    o["operator"] = o.emp_name.where(o.emp_name != "", "(no name)") + " (" + o.emp_id + ")"
    o["operation"] = o.op_no + np.where(o.op_name.fillna("") != "", " – " + o.op_name.fillna(""), "")
    # downtime of that machine during the operator's shift (or linked to his DPR entry when shift is blank)
    # downtime of a DPR row = stop code lines whose CapLedgerEntry is one of that row's DPR Entry Nos (nothing else)
    o["downtime"] = [stop_text(s[s.cap.isin(r.entries)]) for r in o.itertuples()]
    c = o[o.status == "COUNTED"]
    po = c.groupby(["emp_id", "operator"], as_index=False).agg(
        section=("section", lambda x: x.mode().iloc[0]), earned=("earned_h", "sum"), hours=("count_h", "sum"))
    po["prod"] = po.earned / po.hours * 100
    # repeat flag: below 85% on each of the last REPEAT_DAYS report days (today included)
    days = sorted(history_daily.columns)[-config.REPEAT_DAYS:] if history_daily is not None and len(history_daily.columns) else []
    repeat = {}
    if len(days) == config.REPEAT_DAYS:
        h = history_daily[days].dropna()
        for e, row in h[(h < config.AMBER_MIN).all(axis=1)].iterrows():
            repeat[e] = [(dd, row[dd]) for dd in days]
    def remark(r):
        out = []
        if r.status != "COUNTED":
            out.append(r.reason)
        elif r["prod"] < config.AMBER_MIN:
            out.append(f"Below {config.AMBER_MIN:.0f}%")
        if r.status == "COUNTED" and r.emp_id in repeat:
            out.append("REPEAT – below 85% on 3 consecutive days (" + ", ".join(f"{dd:%d-%b} {v:.0f}%" for dd, v in repeat[r.emp_id]) + ")")
        return "; ".join(out)
    o["remark"] = o.apply(remark, axis=1)
    o = o.sort_values(["section", "emp_name", "shift", "machine_no"]).reset_index(drop=True)
    sec = c.groupby("section").agg(earned=("earned_h", "sum"), hours=("count_h", "sum")).reset_index()
    sec["prod"] = sec.earned / sec.hours * 100
    below = po[po["prod"] < config.AMBER_MIN]
    ps = c.groupby(["section", "emp_id"])[["earned_h", "count_h"]].sum()          # operator productivity within each section
    ps = ps[ps.count_h > 0]
    sec["below"] = sec.section.map((ps.earned_h / ps.count_h * 100 < config.AMBER_MIN).groupby(level=0).sum()).fillna(0).astype(int)
    plant = c.earned_h.sum() / c.count_h.sum() * 100 if c.count_h.sum() else np.nan
    bottom_rows = bottom_summary(o)
    rep_rows = pd.DataFrame([{"operator": po.set_index("emp_id").operator.get(e, e), "section": po.set_index("emp_id").section.get(e, ""),
                              **{dd.strftime("%d-%b"): v for dd, v in vals}} for e, vals in repeat.items()])
    return dict(rows=o, per_op=po, sections=sec, plant=plant, below=below, bottom_rows=bottom_rows, repeat=rep_rows,
                repeat_days=days, no_norm=int((o.status == "NO NORM").sum()), not_counted=int((o.status == "NOT COUNTED").sum()))


def bottom_summary(o) -> pd.DataFrame:
    """Bottom 10 = one line per operator: his WORST entry of the day (lowest productivity %).
    The 10 operators with the lowest worst entry are shown, lowest first; 'Day productivity %' = that worst entry's %."""
    c = o[(o.status == "COUNTED") & o["prod"].notna()]
    if c.empty:
        return c.assign(day_prod=pd.Series(dtype=float))
    worst = c.loc[c.groupby("emp_id")["prod"].idxmin()].sort_values(["prod", "hours"], ascending=[True, False]).head(10)
    return worst.assign(day_prod=worst["prod"]).reset_index(drop=True)


def daily_operator_productivity(d) -> pd.DataFrame:
    c = d[d.status == "COUNTED"].groupby("emp_id")[["earned_h", "count_h"]].sum()
    return c.reset_index()


# ---------------------------------------------------------------- Report 2
def machine_report(d, s):
    is_mac = lambda m: str(m).upper().startswith(("MAC", "MCH"))
    # .astype(bool): with 0 rows the mask is an empty object Series and pandas would pick COLUMNS (no columns left)
    t = d[d.machine_no.map(is_mac).astype(bool)]
    s = s[s.machine_no.map(is_mac).astype(bool)]
    rows = []
    for m in sorted(set(t.machine_no) | set(s.machine_no)):
        tm, sm = t[t.machine_no == m], s[s.machine_no == m]
        shifts = sorted((set(tm["shift"]) | set(sm["shift"])) - {""})
        nsh = len(shifts) or 1
        cnt = tm[tm.status == "COUNTED"]
        down = sm.stop_min.sum() / 60
        shift_h = config.SHIFT_HOURS * nsh
        lab = tm.machine_label.iloc[0] if len(tm) else (sm.machine_label.iloc[0] if len(sm) else m)
        r = dict(machine_no=m, machine_label=lab, section=(tm.section.iloc[0] if len(tm) else (sm.section.iloc[0] if len(sm) else "Unmapped")),
                 shifts=", ".join(shifts) if shifts else "? (shift blank in NAV)", nshifts=nsh, run=tm.run_min.sum() / 60, down=down,
                 norm=cnt.norm_qty.sum(), good=tm.good.sum(), earned=cnt.earned_h.sum(), counted=cnt.count_h.sum(),
                 nonorm=int((tm.status == "NO NORM").sum()), notcnt=int((tm.status == "NOT COUNTED").sum()),
                 util=max(shift_h - down, 0) / shift_h * 100, shift_h=shift_h)
        for c in config.CATEGORIES:
            r[c] = sm[sm.category == c].stop_min.sum() / 60
        oth = sm[sm.category == "Others"].groupby(["stop_code", "stop_desc"]).stop_min.sum().sort_values(ascending=False)
        r["others"] = "; ".join(f"({hrs_txt(v / 60)}) {k[0]} – {k[1].title()}" for k, v in oth.items())
        r["main"] = max(config.CATEGORIES, key=lambda c: r[c]) if down > 0 else ""
        mc = sm.groupby(["stop_code", "stop_desc"]).stop_min.sum().sort_values(ascending=False)
        r["main_code"] = f"{mc.index[0][0]} – {mc.index[0][1].title()}" if len(mc) and down > 0 else ""
        rows.append(r)
    M = pd.DataFrame(rows)
    M["prod"] = np.where(M.counted > 0, M.earned / M.counted * 100, np.nan)

    def flag(r):
        f = []
        if r.good == 0 and r.down > 0:
            f.append(f"ZERO PRODUCTION – {r.down:.1f} hrs downtime in shift(s) {r.shifts}, main reason: {r.main_code}")
        elif r.good == 0:
            f.append(f"ZERO PRODUCTION – no OK qty posted in shift(s) {r.shifts}")
        if r.down > r.shift_h:
            f.append(f"Downtime {r.down:.1f} hrs is more than {r.shift_h:.0f} shift hrs – check stop entries / shift codes in NAV")
        elif r.util < config.AMBER_MIN and r.down > 0 and r.good > 0:
            f.append(f"Utilisation {r.util:.0f}% – {r.down:.1f} of {r.shift_h:.0f} shift hrs lost, main reason: {r.main_code}")
        return "; ".join(f)
    M["flag"] = M.apply(flag, axis=1)
    M = M.sort_values(["section", "machine_no"]).reset_index(drop=True)
    top_m = M[M.down > 0].nlargest(5, "down")
    reas = s.groupby("category").stop_min.sum().div(60).reindex(config.CATEGORIES).fillna(0).sort_values(ascending=False)
    tot = s.stop_min.sum() / 60
    top_r = pd.DataFrame({"category": reas.index[:5], "hrs": reas.values[:5]})
    top_r = top_r[top_r.hrs > 0]
    top_r["share"] = top_r.hrs / tot * 100 if tot else 0
    codes = s.groupby(["category", "stop_code", "stop_desc"]).stop_min.sum().reset_index()
    top_r["codes"] = [", ".join(f"{x.stop_code} {x.stop_desc.title()}" for x in codes[codes.category == c].sort_values("stop_min", ascending=False).itertuples())
                      for c in top_r.category]
    # department with the most hours of each reason (raw hours; see config.SHOW_TOP_REASON_DEPT)
    def top_dept(c):
        g = s[s.category == c].groupby("section").stop_min.sum().div(60).sort_values(ascending=False)
        return f"{g.index[0]} ({g.iloc[0]:.1f} hrs, {g.iloc[0] / g.sum() * 100:.0f}% of this reason)" if len(g) and g.sum() else ""
    top_r["top_dept"] = [top_dept(c) for c in top_r.category]
    zero = M[M.good == 0]
    bd = s[s.category == "Breakdown"].sort_values("stop_min", ascending=False)
    big = bd[bd.stop_min > config.LONG_BREAKDOWN_MIN]
    largest = bd.head(1)
    plant_prod = M.earned.sum() / M.counted.sum() * 100 if M.counted.sum() else np.nan
    plant_util = max(M.shift_h.sum() - M.down.sum(), 0) / M.shift_h.sum() * 100 if M.shift_h.sum() else np.nan
    return dict(rows=M, top_m=top_m, top_r=top_r, total_down=tot, zero=zero, big=big, largest=largest,
                plant_prod=plant_prod, plant_util=plant_util)
