// DPR upload: 1. files  2. Employee IDs (Excel-style grid)  3. check & submit -> reports go for approval.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import DataGrid from "../components/DataGrid";
import EmployeePicker from "../components/EmployeePicker";
import { Alerts } from "../components/Alerts";
import { fmtDate, fmtDay } from "../format";
import Icon from "../components/Icon";

const LABEL = { row: "Row", entry_no: "Entry No.", shift: "Shift", section: "Department", machine_no: "Machine", machine_name: "Machine name",
    item_no: "Part No.", item_name: "Part name", op_no: "Operation", good: "OK Qty", ng: "Rejection", run_min: "Run (min)",
    emp_id: "Employee ID", emp_name: "Employee name", remark: "Remark (Worker ID)", changed: "Changed" };

function Drop({ label, file, onFile }) {
    const [over, setOver] = useState(false);
    const id = `f_${label.replace(/\W/g, "")}`;
    return (
        <label htmlFor={id} className={`drop${over ? " over" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]); }}>
            <b>{label}</b>
            <span className="muted">Drop the Excel file from NAV here, or click to choose</span>
            {file && <div className="f"><Icon name="file" /> {file.name}</div>}
            <input id={id} type="file" accept=".xlsx,.xls,.xlsm" hidden onChange={(e) => e.target.files[0] && onFile(e.target.files[0])} />
        </label>
    );
}

export default function UploadPage({ me }) {
    const [files, setFiles] = useState({ dpr: null, stop: null });
    const [up, setUp] = useState(null);
    const [open, setOpen] = useState([]);
    const [ticks, setTicks] = useState(new Set());
    const [opts, setOpts] = useState([]);
    const [pick, setPick] = useState("");
    const [busy, setBusy] = useState("");
    const [msg, setMsg] = useState({});
    const [confirm, setConfirm] = useState(false);
    const [done, setDone] = useState(null);

    const loadOpen = useCallback(() => api("/uploads").then((l) => setOpen(l.filter((x) => x.status === "open"))).catch(() => {}), []);
     
    useEffect(() => { loadOpen(); api("/employees/options").then(setOpts).catch(() => {}); }, [loadOpen]);

    const rows = useMemo(() => (up ? up.rows.map((r) => Object.fromEntries(up.columns.map((c, i) => [c, r[i]]))) : []), [up]);
    const columns = useMemo(() => (up ? up.columns.map((c) => ({ key: c, label: LABEL[c] || c,
        render: c === "changed" ? (r) => (r.changed ? <b style={{ color: "#b51f18" }}>Yes</b> : "") : undefined })) : []), [up]);
    const changed = rows.filter((r) => r.changed);

    async function run(label, fn) {
        setBusy(label); setMsg({});
        try { await fn(); } catch (e) { setMsg({ err: e.message }); } finally { setBusy(""); }
    }
    const doUpload = () => run("upload", async () => {
        const form = new FormData(); form.append("dpr", files.dpr); form.append("stop", files.stop);
        const v = await api("/uploads", { method: "POST", form });
        setUp(v); setTicks(new Set()); setDone(null); setConfirm(false); setFiles({ dpr: null, stop: null }); loadOpen();
        setMsg({ ok: `Files read: ${v.kpi.rows} DPR rows, ${v.kpi.stops} stop code entries, report date ${fmtDay(v.report_date)}.` });
        api("/employees/options").then(setOpts);
    });
    const resume = (id) => run("resume", async () => { setUp(await api(`/uploads/${id}`)); setTicks(new Set()); setDone(null); });
    const assign = (empId) => run("assign", async () => {
        const r = await api(`/uploads/${up.id}/assign`, { method: "POST", body: { rows: [...ticks], emp_id: empId } });
        setUp(r.upload); setTicks(new Set()); setMsg({ ok: r.message });
    });
    const undo = () => run("undo", async () => { const r = await api(`/uploads/${up.id}/undo`, { method: "POST" }); setUp(r.upload); setMsg({ ok: r.message }); });
    const submit = () => run("submit", async () => {
        const r = await api(`/uploads/${up.id}/submit`, { method: "POST" });
        setDone(r.message); setUp({ ...up, status: "submitted" }); loadOpen();
    });

    return (
        <div className="page">
            <div className="page-head">
                <div><h1>DPR upload</h1><div className="muted">Upload the day's DPR and stop code report from NAV, give every row its Employee ID, then submit. Both reports go for approval, then to the HODs.</div></div>
            </div>
            <Alerts ok={msg.ok} err={msg.err} />

            <div className="panel">
                <div className="step"><div className="n">1</div><div className="t">Upload files<small>DPR + stop code report (Excel from NAV)</small></div></div>
                <div className="drops">
                    <Drop label="Daily Production Report (DPR)" file={files.dpr} onFile={(f) => setFiles((x) => ({ ...x, dpr: f }))} />
                    <Drop label="Stop code report" file={files.stop} onFile={(f) => setFiles((x) => ({ ...x, stop: f }))} />
                </div>
                <div className="row" style={{ marginTop: 12 }}>
                    <button className="btn primary" disabled={!files.dpr || !files.stop || !!busy} onClick={doUpload}>
                        {busy === "upload" ? "Reading the files…" : "Upload and read files"}</button>
                    {open.length > 0 && <span className="muted">or continue an upload that was not submitted yet:</span>}
                    {open.slice(0, 4).map((o) => (
                        <button key={o.id} className="btn ghost small" disabled={!!busy || up?.id === o.id} onClick={() => resume(o.id)}>
                            {fmtDay(o.report_date)} · {o.by} · {fmtDate(o.at)}{o.changed ? ` · ${o.changed} changed` : ""}</button>
                    ))}
                </div>
            </div>

            {up && (<>
                <div className="kpis">
                    <div className="kpi"><div className="l">Report date</div><div className="v">{fmtDay(up.report_date)}</div></div>
                    <div className="kpi grey"><div className="l">DPR rows</div><div className="v">{up.kpi.rows.toLocaleString()}</div></div>
                    <div className="kpi"><div className="l">Rows without Employee ID</div><div className="v">{up.kpi.without_id}</div></div>
                    <div className="kpi grey"><div className="l">Stop code entries</div><div className="v">{up.kpi.stops.toLocaleString()}</div></div>
                    <div className="kpi grey"><div className="l">Changed on screen</div><div className="v">{up.kpi.changed}</div></div>
                </div>
                {up.note && <div className="alert warn" style={{ whiteSpace: "pre-line" }}><Icon name="alert" /> {up.note}</div>}
                {up.already_sent && <div className="alert warn">Reports for {fmtDay(up.report_date)} were already sent once. Submitting again sends a new version for approval.</div>}

                <div className="panel">
                    <div className="step"><div className="n">2</div><div className="t">Set Employee ID<small>filter with ⋮, tick rows, pick the employee, Apply</small></div></div>
                    <DataGrid columns={columns} rows={rows} idKey="row" selected={ticks} onSelect={setTicks} height={520} />
                    <div className="panel" style={{ marginTop: 14, marginBottom: 0, background: "#fffafa" }}>
                        <div className="row">
                            <div className="grow" style={{ minWidth: 320 }}>
                                <label className="fl">Employee for the ticked rows</label>
                                <EmployeePicker options={opts} value={pick} onChange={setPick} />
                            </div>
                            <div style={{ alignSelf: "flex-end" }} className="row">
                                <b>{ticks.size}</b><span className="muted">row(s) ticked</span>
                                <button className="btn primary" disabled={up.status !== "open" || !pick || !ticks.size || !!busy} onClick={() => assign(pick)}>Apply</button>
                                <button className="btn" disabled={up.status !== "open" || !up.undo.length || !!busy} onClick={undo}
                                    title={up.undo[0] ? `Undo: ${up.undo[0]}` : "Nothing to undo"}>Undo last change</button>
                                <button className="btn ghost" disabled={up.status !== "open" || !ticks.size || !!busy} onClick={() => assign(null)}>Restore NAV ID on ticked</button>
                            </div>
                        </div>
                        <div className="muted" style={{ marginTop: 8 }}>
                            {up.undo[0] ? <>Next undo: {up.undo[0]} ({up.undo.length} step{up.undo.length === 1 ? "" : "s"}). </> : null}
                            Contract worker not in the list? {me.roles.includes("hr") || me.roles.includes("uploader") ? <Link to="/workers">Add them in Worker master</Link> : "Ask HR to add them in Worker master"}.
                        </div>
                    </div>
                </div>

                <div className="panel">
                    <div className="step"><div className="n">3</div><div className="t">Check &amp; submit<small>raw files + both reports go to the approver</small></div></div>
                    {done ? <div className="alert ok"><Icon name="check" /> {done} <Link to="/reports">Open Reports</Link></div> : (<>
                        <p style={{ margin: "0 0 10px" }}><b>{changed.length}</b> row(s) changed. <b>{up.kpi.without_id}</b> row(s) still without Employee ID
                            {up.kpi.without_id ? " – they are shown as 'NO-ID' in the operator report." : "."}</p>
                        {changed.length > 0 && (
                            <div className="grid-wrap" style={{ maxHeight: 260, borderRadius: 12, marginBottom: 12 }}>
                                <table className="plain"><thead><tr><th>Row</th><th>Entry No.</th><th>Shift</th><th>Machine</th><th>Part No.</th><th>Employee</th></tr></thead>
                                    <tbody>{changed.map((r) => <tr key={r.row}><td>{r.row}</td><td>{r.entry_no}</td><td>{r.shift}</td><td>{r.machine_no}</td><td>{r.item_no}</td><td><b>{r.emp_id}</b> – {r.emp_name}</td></tr>)}</tbody></table>
                            </div>
                        )}
                        {up.status === "open" ? (<>
                            <label className="row" style={{ marginBottom: 12 }}><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> I have checked the Employee IDs – OK to submit</label>
                            <button className="btn primary" disabled={!confirm || !!busy} onClick={submit}>{busy === "submit" ? "Calculating and mailing…" : "Submit – send raw files and both reports for approval"}</button>
                        </>) : <div className="alert info">This upload was submitted. Upload the files again to send a corrected version.</div>}
                    </>)}
                </div>
            </>)}
        </div>
    );
}
