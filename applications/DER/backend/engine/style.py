"""Shared Excel / HTML formatting."""
import html
import numpy as np
import pandas as pd
from engine import config
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter as L
NAVY='1F3864'; G,A,R='C6EFCE','FFEB9C','F8CBAD'
thin=Side(style='thin',color='BFBFBF'); box=Border(left=thin,right=thin,top=thin,bottom=thin)
F=Font(name='Arial',size=10); FB=Font(name='Arial',size=10,bold=True); FI=Font(name='Arial',size=9,italic=True)
HF=Font(name='Arial',bold=True,color='FFFFFF',size=10); HFILL=PatternFill('solid',fgColor=NAVY); TFILL=PatternFill('solid',fgColor='D9E1F2')
FLAGF=Font(name='Arial',size=10,color='C00000',bold=True)
def title(ws,r,t,size=13): c=ws.cell(r,1,t); c.font=Font(name='Arial',bold=True,size=size,color=NAVY)
def hdr(ws,r,cols,c0=1):
    for i,(h,w) in enumerate(cols):
        x=ws.cell(r,c0+i,h); x.font=HF; x.fill=HFILL; x.border=box; x.alignment=Alignment(wrap_text=True,horizontal='center',vertical='center')
        if w: ws.column_dimensions[L(c0+i)].width=max(w,ws.column_dimensions[L(c0+i)].width or 0)
    ws.row_dimensions[r].height=34
def put(ws,r,c,v,fmt=None,font=F,center=False,fill=None):
    if isinstance(v,float) and np.isnan(v): v=None
    x=ws.cell(r,c,v); x.font=font; x.border=box
    if fmt: x.number_format=fmt
    if center: x.alignment=Alignment(horizontal='center')
    if fill: x.fill=PatternFill('solid',fgColor=fill)
    return x
def rag_cf(ws,rng,first):  # Green >= GREEN_MIN, Amber >= AMBER_MIN, Red below
    ws.conditional_formatting.add(rng,FormulaRule(formula=[f'AND(ISNUMBER({first}),{first}>={config.GREEN_MIN/100})'],fill=PatternFill('solid',fgColor=G)))
    ws.conditional_formatting.add(rng,FormulaRule(formula=[f'AND(ISNUMBER({first}),{first}>={config.AMBER_MIN/100},{first}<{config.GREEN_MIN/100})'],fill=PatternFill('solid',fgColor=A)))
    ws.conditional_formatting.add(rng,FormulaRule(formula=[f'AND(ISNUMBER({first}),{first}<{config.AMBER_MIN/100})'],fill=PatternFill('solid',fgColor=R)))
def rag_fill(p): return None if p is None or pd.isna(p) else (G if p>=config.GREEN_MIN else A if p>=config.AMBER_MIN else R)
def notes(ws,r,lines,width_col=1):
    for t in lines:
        x=ws.cell(r,width_col,t); x.font=FI if not t.endswith(':') else FB; r+=1
    return r
# ---------- HTML
CSS='''body{font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#1F1F1F}h2{color:#1F3864;font-size:18px;margin:16px 0 4px}
h3{color:#1F3864;font-size:14px;margin:16px 0 4px}p.n{font-size:11px;font-style:italic;margin:0 0 6px}table{border-collapse:collapse;margin-bottom:6px}
th{background:#1F3864;color:#fff;font-size:12px;padding:5px 8px;border:1px solid #BFBFBF}td{font-size:12px;padding:4px 8px;border:1px solid #BFBFBF}
td.num{text-align:right}td.c{text-align:center}td.g{background:#C6EFCE;text-align:center}td.a{background:#FFEB9C;text-align:center}td.r{background:#F8CBAD;text-align:center}
td.flag{color:#C00000;font-weight:bold;min-width:320px}tr.t td{background:#D9E1F2;font-weight:bold}ul.def{font-size:11px;margin:4px 0 10px 18px;padding:0}ul.def li{margin:1px 0}
p.ai{font-size:11.5px;color:#555;background:#F7F7F7;border-left:3px solid #C00000;padding:6px 10px;margin:4px 0 10px}
.k td{border:none;padding:2px 14px 2px 0;font-size:13px}.k td.v{font-weight:bold}.k td.m{font-size:11px;font-style:italic;color:#555}'''
def hcls(p): return '' if p is None or pd.isna(p) else ('g' if p>=config.GREEN_MIN else 'a' if p>=config.AMBER_MIN else 'r')
def htable(df,cols,total=None):
    h=''.join(f'<th>{html.escape(c)}</th>' for _,c,_ in cols); rows=[]
    for _,r in df.iterrows():
        tds=[]
        for f,_,kind in cols:
            v=r.get(f)
            if kind=='pct': tds.append(f'<td class="{hcls(v)}">{"-" if v is None or pd.isna(v) else f"{v:.0f}%"}</td>')
            elif kind=='pctplain': tds.append(f'<td class="c">{"-" if v is None or pd.isna(v) else f"{v:.0f}%"}</td>')
            elif kind=='num': tds.append(f'<td class="num">{"-" if v is None or pd.isna(v) or v==0 else f"{v:,.0f}"}</td>')
            elif kind=='hrs': tds.append(f'<td class="num">{"-" if v is None or pd.isna(v) or v==0 else f"{v:,.2f}"}</td>')
            elif kind=='flag': tds.append(f'<td class="flag">{html.escape("" if v is None or (isinstance(v,float) and pd.isna(v)) else str(v))}</td>')
            else: tds.append(f'<td{" class=c" if kind=="c" else ""}>{html.escape("" if v is None or (isinstance(v,float) and pd.isna(v)) else str(v))}</td>')
        rows.append('<tr>'+''.join(tds)+'</tr>')
    if total: rows.append(total)
    return f'<table><tr>{h}</tr>{"".join(rows)}</table>'
def kpis(items): return '<table class="k">'+''.join(f'<tr><td>{html.escape(a)}</td><td class="v">{html.escape(str(b))}</td><td class="m">{html.escape(m)}</td></tr>' for a,b,m in items)+'</table>'
def deflist(items): return '<ul class="def">'+''.join(f'<li><b>{html.escape(a)}</b> – {html.escape(b)}</li>' for a,b in items)+'</ul>'
def page(body): return f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>'

LOGO_CID = "nrblogo"          # kept for old saved mails; reports no longer show the logo
SIGNATURE = '<p>Thank you<br>AI Team – Production</p>'
AI_NOTE = ('<p class="ai">Please note: this is an AI-generated automated report, prepared from the daily NAV DPR and stop code reports. '
           'Minor data discrepancies may occasionally occur (for example, due to an incorrect or missing entry in the source data). '
           'If you notice any such issue, kindly discuss it with the AI Engineer – Production so that it can be corrected.</p>')
AI_NOTE_XL = ("AI-generated automated report from the daily NAV DPR and stop code reports. Minor data discrepancies may occasionally occur – "
              "if you notice one, please discuss it with the AI Engineer – Production.")
