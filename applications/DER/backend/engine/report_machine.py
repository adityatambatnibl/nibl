"""Report 2 – Machine-wise Productivity with Downtime: day sheet (added to the all-days Excel file) + HTML mail body."""
from __future__ import annotations
from pathlib import Path
import pandas as pd
from engine import config
from engine.style import *
from engine import register

CATS = config.CATEGORIES
BD_FLAG = "Please discuss the issue in the daily meeting"
DEF = [
    ("Machine name", "Machine name from NAV (Final Norms when NAV has none). The machine no. is added only when two machines have the same name."),
    ("Department", "First department of the machine in NIBL Final Norms."),
    ("Shifts worked", "Shifts (A / B / C) in which the machine has a DPR entry or a stop code entry in NAV."),
    ("Running hrs", "Run Time posted in NAV DPR, in hours."),
    ("Downtime hrs", "Stop Time posted in NAV stop code report, in hours (sum of the 9 reason columns)."),
    ("Utilisation %", f"(Shifts worked × {config.SHIFT_HOURS} hrs − Downtime hrs) ÷ (Shifts worked × {config.SHIFT_HOURS} hrs). "
     "Example: worked A and B with no stop entry = 100%; worked A with 2 hrs downtime = 75%."),
    ("Main downtime reason", "The NAV stop code with the most hours on that machine that day (code – description)."),
] + [(c + " (hrs)", "Downtime hours under this reason – NAV stop codes: " + ", ".join(k for k, v in config.STOP_CATEGORY.items() if v == c))
     for c in CATS if c != "Others"] + [
    ("Others (hrs)", "All other NAV stop codes; the actual reasons are listed in 'Others – remarks'."),
    ("Remarks / Flag", "Zero production (no OK qty in NAV), utilisation below 85% with the main stop code, downtime more than shift hours."),
]
TOPM = [("machine_label", "Machine name", 28, "t"), ("section", "Department", 18, "t"), ("shifts", "Shifts worked", 10, "c"),
        ("down", "Downtime hrs", 10, "hrs"), ("main_code", "Main downtime reason", 34, "t")]
ZERO = [("machine_label", "Machine name", 28, "t"), ("section", "Department", 18, "t"), ("shifts", "Shifts worked", 10, "c"),
        ("down", "Downtime hrs", 10, "hrs"), ("flag", "Reason", 70, "flag")]
BIG = [("machine_label", "Machine name", 28, "t"), ("shift", "Shift", 7, "c"), ("hrs", "Breakdown hrs", 10, "hrs"),
       ("reason", "Reason", 30, "t"), ("bflag", "Flag", 44, "flag")]
DETAIL = ([("machine_label", "Machine name", 28, "t"), ("section", "Department", 18, "t"), ("shifts", "Shifts worked", 10, "c"),
           ("run", "Running hrs", 10, "hrs"), ("down", "Downtime hrs", 10, "hrs"), ("util", "Utilisation %", 11, "pct")] +
          [(c, c + " hrs", 10, "hrs") for c in CATS] + [("others", "Others – remarks", 42, "t"), ("flag", "Remarks / Flag", 60, "flag")])
FMT = {"hrs": "0.00", "num": "#,##0", "pct": "0%"}


def _topr_cols():
    c = [("category", "Reason", 28, "t"), ("hrs", "Downtime hrs", 10, "hrs"), ("share", "% of plant downtime", 12, "pctplain")]
    if config.SHOW_TOP_REASON_DEPT:
        c.append(("top_dept", "Department with highest of this downtime", 34, "t"))
    return c + [("codes", "NAV stop codes in this reason today", 70, "t")]


def _big(R):
    b = R["big"]
    return b.assign(hrs=b.stop_min / 60, reason=b.stop_code + " – " + b.stop_desc.str.title(), bflag=BD_FLAG)


def _largest_txt(R):
    lg = R["largest"]
    return "None on this day." + (f" Largest single breakdown: {lg.stop_min.iloc[0]/60:.2f} hrs on {lg.machine_label.iloc[0]} "
                                  f"(shift {lg['shift'].iloc[0] or '?'})." if len(lg) else "")


def _table(ws, r, cols, df):
    hdr(ws, r, [(h, w) for _, h, w, _ in cols]); r += 1
    for x in df.to_dict("records"):
        for j, (f, _, _, k) in enumerate(cols, 1):
            v = x.get(f)
            if k in ("pct", "pctplain") and v is not None: v = v / 100
            cell = put(ws, r, j, v, "0%" if k in ("pct", "pctplain") else FMT.get(k), center=k in ("c", "pct", "pctplain"))
            if k == "flag" and v: cell.font = FLAGF
        r += 1
    return r


def write_sheet(ws, R: dict, rd):
    DS = rd.strftime("%d-%b-%Y"); M = R["rows"]
    title(ws, 1, f"Report 2 – Machine-wise Productivity with Downtime – {DS}", 14)
    ws["A2"] = (f"Utilisation % = (shifts worked × {config.SHIFT_HOURS} hrs − downtime) ÷ (shifts worked × {config.SHIFT_HOURS} hrs). "
                "Downtime from NAV stop code report. All times in hours."); ws["A2"].font = FI
    ws["A3"] = AI_NOTE_XL; ws["A3"].font = FI
    r = 5; title(ws, r, "Top 5 machines by downtime"); r = _table(ws, r + 1, TOPM, R["top_m"]) + 1
    title(ws, r, "Top 5 downtime reasons (plant total)"); r = _table(ws, r + 1, _topr_cols(), R["top_r"])
    ws.cell(r, 1, f"Plant total downtime: {R['total_down']:.1f} hrs.").font = FI; r += 2
    title(ws, r, "Machines with zero production"); r += 1
    if R["zero"].empty: ws.cell(r, 1, "None.").font = FB; r += 2
    else: r = _table(ws, r, ZERO, R["zero"]) + 1
    title(ws, r, "Single breakdowns above 2 hours"); r += 1
    if R["big"].empty: ws.cell(r, 1, _largest_txt(R)).font = FB; r += 2
    else: r = _table(ws, r, BIG, _big(R)) + 1
    title(ws, r, f"Machine-wise productivity with downtime – {DS}"); r += 1
    hdr(ws, r, [(h, w) for _, h, w, _ in DETAIL]); h0 = r; r += 1; d0 = r
    ix = {f: L(i + 1) for i, (f, _, _, _) in enumerate(DETAIL)}
    for x in M.to_dict("records"):
        for j, (f, _, _, k) in enumerate(DETAIL, 1):
            if f == "down": v = f'=SUM({ix["Breakdown"]}{r}:{ix["Others"]}{r})'
            elif f == "util": v = x["util"] / 100
            elif f in CATS: v = round(x[f], 2) if x[f] else None
            else: v = x[f]
            cell = put(ws, r, j, v, FMT.get(k), center=k in ("c", "pct"))
            if k == "flag" and v: cell.font = FLAGF
        r += 1
    last = r - 1
    if last >= d0:
        rag_cf(ws, f'{ix["util"]}{d0}:{ix["util"]}{last}', f'{ix["util"]}{d0}')
        ws.auto_filter.ref = f"A{h0}:{L(len(DETAIL))}{last}"
    put(ws, r, 1, "PLANT", font=FB, fill="D9E1F2")
    for f in ["run", "down"] + CATS:
        put(ws, r, list(ix).index(f) + 1, f"=SUM({ix[f]}{d0}:{ix[f]}{last})", "0.00", font=FB, fill="D9E1F2")
    put(ws, r, list(ix).index("util") + 1, R["plant_util"] / 100, "0%", font=FB, center=True, fill="D9E1F2"); r += 2
    title(ws, r, "What the columns mean"); r += 1
    for a, b in DEF:
        put(ws, r, 1, a, font=FB); put(ws, r, 2, b); ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=len(DETAIL)); r += 1


def build_excel(R: dict, rd, path: Path) -> bool:
    return register.add_day(config.REGISTER_R2, path, rd, lambda ws: write_sheet(ws, R, rd))


def build_html(R: dict, rd) -> str:
    DS = rd.strftime("%d-%b-%Y"); M = R["rows"].copy()
    for c in CATS: M[c] = M[c].where(M[c] > 0)
    h = lambda cols: [(f, t, k) for f, t, _, k in cols]
    bd_html = f"<p><b>{_largest_txt(R)}</b></p>" if R["big"].empty else htable(_big(R), h(BIG))
    tot = ('<tr class="t"><td>PLANT</td><td></td><td></td>' + "".join(f'<td class="num">{v:,.1f}</td>' for v in [M.run.sum(), M.down.sum()]) +
           f'<td class="{hcls(R["plant_util"])}">{R["plant_util"]:.0f}%</td>' + "".join(f'<td class="num">{M[c].sum():,.1f}</td>' for c in CATS) + "<td></td><td></td></tr>")
    body = f"""<p>Dear Sir,</p><p>Please find below <b>Report 2 – Machine-wise Productivity with Downtime</b> for <b>{DS}</b> (all shifts). Full detail is attached in Excel (one sheet per report day).</p>
{AI_NOTE}
<h2>Report 2 – Machine-wise Productivity with Downtime – {DS}</h2>
<p class="n">Utilisation % = (shifts worked × {config.SHIFT_HOURS} hrs − downtime) ÷ (shifts worked × {config.SHIFT_HOURS} hrs). Green ≥100%, Amber 85–99%, Red &lt;85%. Downtime from NAV stop code report. All times in hours.</p>
<h3>Top 5 machines by downtime</h3>{htable(R['top_m'], h(TOPM))}
<h3>Top 5 downtime reasons (plant total)</h3>{htable(R['top_r'], h(_topr_cols()))}
<p class="n">Plant total downtime: {R['total_down']:.1f} hrs.</p>
<h3>Machines with zero production</h3>{htable(R['zero'], h(ZERO)) if len(R['zero']) else '<p>None.</p>'}
<h3 style="color:#C00000">Single breakdowns above 2 hours</h3>{bd_html}
<h3>Machine-wise productivity with downtime</h3>
{htable(M, h(DETAIL), total=tot)}
<h3>What the columns mean</h3>{deflist(DEF)}{SIGNATURE}"""
    return page(body)
