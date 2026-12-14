"""Report 1 – Operator-wise Productivity: day sheet (added to the all-days Excel file) + HTML mail body."""
from __future__ import annotations
from pathlib import Path
import pandas as pd
from engine import config
from engine.style import *
from engine import register

DEF = [
    ("Department", "First department of the machine in NIBL Final Norms; NAV work center when the machine has no norm."),
    ("Machine name", "Machine name from NAV (Final Norms when NAV has none). The machine no. is added only when two machines have the same name."),
    ("Hours worked", "Run Time posted in NAV for the entry, converted from minutes to hours."),
    ("Norm qty (as per hrs worked)", "(3600 ÷ cycle time in sec of the matching Machine + Operation + Part in Final Norms) × hours worked. "
     "Example: CT 30 sec, 2 hrs worked → 3600 ÷ 30 × 2 = 240. Where the Unit of measurement in Final Norms is 'NOS qty/8': Qty/Shift ÷ 8 × hours worked (e.g. 40,000 ÷ 8 = 5,000 per hr × 2 hrs = 10,000)."),
    ("Actual OK qty", "Good Quantity in NAV DPR (TH × 1000)."),
    ("Productivity %", "Actual OK qty ÷ Norm qty. Example: norm 500, OK 250 → 50%. Green ≥100%, Amber 85–99%, Red <85%."),
    ("Bottom 10 operators", "ONE line per operator: when an operator has several entries, his worst entry (lowest productivity %) is shown. The 10 operators with the lowest worst entry are listed, lowest first. All his entries are in 'Operator productivity' below."),
    ("Day productivity %", "In Bottom 10: the productivity % of the operator's worst entry of the day (the row shown). Department / plant averages use the operator's productivity for the whole day: Σ OK qty ÷ Σ norm qty over all his entries, weighted by hours worked."),
    ("Downtime during shift", "Stop code lines in the NAV stop code report whose CapLedgerEntry = the DPR Entry No of this row, in hours: (hours) code – reason. Blank = no stop line for this entry."),
    ("Remarks / Flag", "Below 85%; REPEAT = below 85% on 3 consecutive report days (the 3 daily % shown); or why productivity is not shown (run time ≤10 min / above 300%)."),
    ("Avg productivity (department / plant)", "Σ OK qty ÷ Σ norm qty, weighted by hours worked (each row counts by the hours it ran)."),
]

DETAIL = [("shift", "Shift", 7, "c"), ("section", "Department", 18, "t"), ("operator", "Operator name / ID", 24, "t"),
          ("machine_label", "Machine name", 26, "t"), ("item_name", "Part name", 34, "t"), ("operation", "Operation", 28, "t"),
          ("hours", "Hours worked", 9, "hrs"), ("norm_qty", "Norm qty (as per hrs worked)", 12, "num"), ("good", "Actual OK qty", 11, "num"),
          ("prod", "Productivity %", 11, "pct"), ("downtime", "Downtime during shift", 46, "t"), ("remark", "Remarks / Flag", 58, "flag")]
BOTTOM = [("operator", "Operator name / ID", 24, "t"), ("section", "Department", 18, "t"), ("shift", "Shift", 7, "c"),
          ("machine_label", "Machine name", 26, "t"), ("item_name", "Part name", 34, "t"), ("operation", "Operation", 28, "t"),
          ("hours", "Hours worked", 9, "hrs"), ("norm_qty", "Norm qty (as per hrs worked)", 12, "num"), ("good", "Actual OK qty", 11, "num"),
          ("downtime", "Downtime during shift", 46, "t"), ("day_prod", "Day productivity %", 12, "pct")]
FMT = {"hrs": "0.00", "num": "#,##0", "pct": "0%"}


def _repeat_msg(R):
    return ("No operator below 85% on the last 3 report days." if len(R["repeat_days"]) == config.REPEAT_DAYS
            else "Not enough history yet (needs 3 report days).")


def write_sheet(ws, R: dict, rd):
    DS = rd.strftime("%d-%b-%Y")
    title(ws, 1, f"Report 1 – Operator-wise Productivity (against new norms) – {DS}", 14)
    ws["A2"] = ("Productivity % = Actual OK qty ÷ Norm qty. Norm qty = (3600 ÷ cycle time) × hours worked, from NIBL Final Norms matched on "
                "Machine + Operation + Part. Green ≥100%, Amber 85–99%, Red <85%."); ws["A2"].font = FI
    ws["A3"] = AI_NOTE_XL; ws["A3"].font = FI
    # department table
    r = 5; title(ws, r, "Department-wise average productivity"); r += 1
    hdr(ws, r, [("Department", 18), ("Avg productivity %", 18), ("Operators below 85%", 24)]); r += 1; s0 = r
    for x in R["sections"].itertuples():
        put(ws, r, 1, x.section); put(ws, r, 2, x.prod / 100, "0%", center=True); put(ws, r, 3, x.below, "0", center=True); r += 1
    put(ws, r, 1, "PLANT", font=FB, fill="D9E1F2"); put(ws, r, 2, R["plant"] / 100, "0%", font=FB, center=True, fill="D9E1F2")
    put(ws, r, 3, len(R["below"]), "0", font=FB, center=True, fill="D9E1F2"); rag_cf(ws, f"B{s0}:B{r}", f"B{s0}"); r += 1
    ws.cell(r, 1, "Avg productivity = OK qty ÷ norm qty weighted by hours worked. Operators below 85% = whole-day productivity below 85%.").font = FI; r += 2
    # bottom 10
    title(ws, r, f"Bottom 10 operators – {DS}"); r += 1
    hdr(ws, r, [(h, w) for _, h, w, _ in BOTTOM]); r += 1; b0 = r
    for x in R["bottom_rows"].to_dict("records"):
        for j, (f, _, _, k) in enumerate(BOTTOM, 1):
            v = x[f] / 100 if k == "pct" else x[f]
            put(ws, r, j, v, FMT.get(k), center=k in ("c", "pct"), font=FB if f == "operator" else F)
        r += 1
    if r > b0: rag_cf(ws, f"{L(len(BOTTOM))}{b0}:{L(len(BOTTOM))}{r-1}", f"{L(len(BOTTOM))}{b0}")
    r += 1
    # repeat
    title(ws, r, f"REPEAT flag – below 85% on {config.REPEAT_DAYS} consecutive report days"); r += 1
    rep = R["repeat"]
    if rep.empty:
        ws.cell(r, 1, _repeat_msg(R)).font = FB; r += 2
    else:
        hdr(ws, r, [("Operator name / ID", 24), ("Department", 18)] + [(c + " %", 12) for c in rep.columns[2:]]); r += 1; p0 = r
        for x in rep.itertuples(index=False):
            put(ws, r, 1, x[0], font=FLAGF); put(ws, r, 2, x[1])
            for j, v in enumerate(x[2:]): put(ws, r, 3 + j, v / 100, "0%", center=True)
            r += 1
        rag_cf(ws, f"C{p0}:{L(2 + len(rep.columns[2:]))}{r-1}", f"C{p0}"); r += 1
    # operator productivity (rows without a norm are left out)
    o = R["rows"]; o = o[o.status != "NO NORM"]
    title(ws, r, f"Operator productivity – {DS}"); r += 1
    hdr(ws, r, [(h, w) for _, h, w, _ in DETAIL]); h0 = r; r += 1; d0 = r
    ix = {f: L(i + 1) for i, (f, _, _, _) in enumerate(DETAIL)}
    for x in o.to_dict("records"):
        counted = x["status"] == "COUNTED"
        for j, (f, _, _, k) in enumerate(DETAIL, 1):
            if f == "prod": v = f'={ix["good"]}{r}/{ix["norm_qty"]}{r}' if counted else "-"
            elif f == "norm_qty": v = round(x[f]) if counted else None
            else: v = x[f]
            cell = put(ws, r, j, v, FMT.get(k), center=k in ("c", "pct"))
            if f == "remark" and v: cell.font = FLAGF if ("REPEAT" in v or v.startswith("Below")) else FI
        r += 1
    if r > d0:
        rag_cf(ws, f'{ix["prod"]}{d0}:{ix["prod"]}{r-1}', f'{ix["prod"]}{d0}')
        ws.auto_filter.ref = f"A{h0}:{L(len(DETAIL))}{r-1}"
    r += 1
    title(ws, r, "What the columns mean"); r += 1
    for a, b in DEF:
        put(ws, r, 1, a, font=FB); c = put(ws, r, 2, b); ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=len(DETAIL)); r += 1


def build_excel(R: dict, rd, path: Path) -> bool:
    """Adds today's sheet to the all-days file and saves the mailed copy at path. False = all-days file was open in Excel."""
    return register.add_day(config.REGISTER_R1, path, rd, lambda ws: write_sheet(ws, R, rd))


def build_html(R: dict, rd) -> str:
    DS = rd.strftime("%d-%b-%Y")
    o = R["rows"]; rep = R["repeat"]
    rep_html = (htable(rep, [("operator", "Operator name / ID", "flag"), ("section", "Department", "t")] + [(c, c + " %", "pct") for c in rep.columns[2:]])
                if not rep.empty else f"<p><b>{_repeat_msg(R)}</b></p>")
    body = f"""<p>Dear Sir,</p><p>Please find below <b>Report 1 – Operator-wise Productivity (against new norms)</b> for <b>{DS}</b> (all shifts). Full detail is attached in Excel (one sheet per report day).</p>
{AI_NOTE}
<h2>Report 1 – Operator-wise Productivity – {DS}</h2>
<p class="n">Productivity % = Actual OK qty ÷ Norm qty. Norm qty = (3600 ÷ cycle time) × hours worked, from NIBL Final Norms matched on Machine + Operation + Part. Green ≥100%, Amber 85–99%, Red &lt;85%.</p>
<h3>Department-wise average productivity</h3>
{htable(R['sections'], [('section','Department','t'), ('prod','Avg productivity %','pct'), ('below','Operators below 85%','c')],
        total=f'<tr class="t"><td>PLANT</td><td class="{hcls(R["plant"])}">{R["plant"]:.0f}%</td><td class="c">{len(R["below"])}</td></tr>')}
<p class="n">Avg productivity = OK qty ÷ norm qty weighted by hours worked. Operators below 85% = whole-day productivity below 85%.</p>
<h3>Bottom 10 operators – {DS}</h3>
{htable(R['bottom_rows'], [(f, h, k) for f, h, _, k in BOTTOM])}
<h3 style="color:#C00000">REPEAT flag – below 85% on {config.REPEAT_DAYS} consecutive report days</h3>{rep_html}
<h3>Operator productivity</h3>
{htable(o[o.status=='COUNTED'], [(f, h, k) for f, h, _, k in DETAIL])}
<h3>What the columns mean</h3>{deflist(DEF)}{SIGNATURE}"""
    return page(body)
