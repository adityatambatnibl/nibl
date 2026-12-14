// Reports: every report sent for approval (3-choice checklist here or in the approval mail), the Excel files, and the uploads.
import { useCallback, useEffect, useState } from "react";
import { api, download, openHtml } from "../api";
import { Alerts } from "../components/Alerts";
import { fmtDate, fmtDay } from "../format";
import Icon from "../components/Icon";
import Modal from "../components/Modal";

const STATUS = { pending: "Waiting for approval", sent: "Sent to HODs", replaced: "Replaced by a newer version",
    data_issue: "Not OK – data issue (sent to DPR filler)", format_issue: "Not OK – formatting issue (sent to developer)" };
const CHOICES = [
    ["ok", "1. Report is OK", "Send it to the report recipients"],
    ["data", "2. Not OK – issue in the DATA", "The reason goes to the DPR filler (and the person who uploaded)"],
    ["format", "3. Not OK – issue in the FORMATTING", "The reason goes to the developer"],
];

export default function ReportsPage({ me }) {
    const [tab, setTab] = useState("approvals");
    const [list, setList] = useState(null);
    const [files, setFiles] = useState([]);
    const [ups, setUps] = useState([]);
    const [msg, setMsg] = useState({});
    const [busy, setBusy] = useState("");
    const [dec, setDec] = useState(null);           // { a, choice, reason }
    const admin = me.roles.includes("admin");

    const load = useCallback(() => {
        api("/approvals").then(setList).catch((e) => setMsg({ err: e.message }));
        api("/files").then(setFiles).catch(() => {});
        api("/uploads").then(setUps).catch(() => {});
    }, []);
    // data is loaded asynchronously (fetch), so the state is set after the effect, not during it
    useEffect(() => { load(); }, [load]);  

    async function decide() {
        const { a, choice, reason } = dec;
        setBusy(a.ref); setMsg({});
        try { const r = await api(`/approvals/${a.ref}/decide`, { method: "POST", body: { choice, reason } }); setMsg({ ok: r.message }); setDec(null); load(); }
        catch (e) { setMsg({ err: e.message }); setDec(null); } finally { setBusy(""); }
    }
    const waiting = (list || []).filter((a) => a.status === "pending");
    const allDays = files.filter((f) => f.all_days);
    const daily = files.filter((f) => !f.all_days);

    return (
        <div className="page">
            <div className="page-head">
                <div><h1>Reports</h1><div className="muted">Report 1 – Operator-wise productivity and Report 2 – Machine-wise productivity with downtime. The approver gets a mail with a checklist: <b>1. OK</b> → report to its recipients, <b>2. data issue</b> → reason to the DPR filler, <b>3. formatting issue</b> → reason to the developer{admin ? " (also with the Decide button here)" : ""}.</div></div>
                <button className="btn ghost" onClick={load}>Refresh</button>
            </div>
            <Alerts ok={msg.ok} err={msg.err} />
            <div className="tabs">
                <button className={`tab${tab === "approvals" ? " on" : ""}`} onClick={() => setTab("approvals")}>Reports &amp; approvals{waiting.length > 0 && <span className="badge">{waiting.length}</span>}</button>
                <button className={`tab${tab === "files" ? " on" : ""}`} onClick={() => setTab("files")}>Excel files</button>
                <button className={`tab${tab === "uploads" ? " on" : ""}`} onClick={() => setTab("uploads")}>Uploads</button>
            </div>

            {tab === "approvals" && (
                <div className="panel" style={{ padding: 0, overflow: "auto" }}>
                    {!list ? <div className="empty">Loading…</div> : (
                        <table className="plain">
                            <thead><tr><th>Report date</th><th>Report</th><th>Status</th><th>Result</th><th>Sent to</th><th>Requested</th><th>Decided</th><th></th></tr></thead>
                            <tbody>{list.map((a) => (
                                <tr key={a.ref}>
                                    <td><b>{fmtDay(a.report_date)}</b></td>
                                    <td>{a.kind === "R1" ? "Report 1 – Operator-wise" : "Report 2 – Machine-wise"}<div className="muted">{a.ref}</div></td>
                                    <td><span className={`pill ${a.status}`}>{STATUS[a.status] || a.status}</span></td>
                                    <td>{a.summary?.plant_productivity != null && <>Plant productivity <b>{Math.round(a.summary.plant_productivity)}%</b></>}
                                        {a.summary?.plant_utilisation != null && <>Plant utilisation <b>{Math.round(a.summary.plant_utilisation)}%</b></>}</td>
                                    <td style={{ maxWidth: 260 }}>{[...a.to, ...a.cc].join(", ")}</td>
                                    <td>{fmtDate(a.requested_at)}<div className="muted">{a.requested_by}</div></td>
                                    <td>{a.decided_at ? <>{fmtDate(a.decided_at)}<div className="muted">{a.decided_by} · {a.decided_via === "mail" ? "mail checklist" : "in DER"}</div>{a.reason && <div style={{ marginTop: 4 }}><b>Reason:</b> {a.reason}</div>}</> : "—"}</td>
                                    <td><div className="row" style={{ justifyContent: "flex-end" }}>
                                        <button className="btn ghost small" onClick={() => openHtml(`/approvals/${a.ref}/preview`)}>View</button>
                                        {admin && a.status === "pending" && <button className="btn primary small" disabled={!!busy} onClick={() => setDec({ a, choice: "", reason: "" })}>{busy === a.ref ? "Sending…" : "Decide"}</button>}
                                    </div></td>
                                </tr>))}
                            </tbody>
                        </table>)}
                    {list && !list.length && <div className="empty">No reports yet. They appear here after a DPR upload is submitted.</div>}
                </div>
            )}

            {dec && (
                <Modal title="Report approval" sub={dec.a.subject} onClose={() => !busy && setDec(null)}
                    footer={<><button className="btn ghost" disabled={!!busy} onClick={() => setDec(null)}>Cancel</button>
                        <button className="btn primary" disabled={!!busy || !dec.choice || (dec.choice !== "ok" && dec.reason.trim().length < 3)} onClick={decide}>
                            {busy ? "Sending…" : "Submit"}</button></>}>
                    {CHOICES.map(([k, t, h]) => (
                        <label key={k} className={`choice ${k}${dec.choice === k ? " on" : ""}`}>
                            <input type="radio" name="choice" checked={dec.choice === k} onChange={() => setDec({ ...dec, choice: k })} />
                            <span><b>{t}</b><small>{h}</small></span>
                        </label>))}
                    {dec.choice === "ok" && <div className="muted" style={{ margin: "6px 0" }}>Goes to: {[...dec.a.to, ...dec.a.cc].join(", ") || "—"}</div>}
                    {dec.choice && dec.choice !== "ok" && (<>
                        <label className="fl" style={{ marginTop: 10 }}>Reason (required)</label>
                        <textarea className="inp" rows={3} value={dec.reason} autoFocus onChange={(e) => setDec({ ...dec, reason: e.target.value })}
                            placeholder="e.g. Machine MAC-12 shows 0 production – stop codes missing in NAV" />
                    </>)}
                </Modal>)}

            {tab === "files" && (<>
                <div className="panel">
                    <h2>All-days Excel files</h2><p className="muted">One file per report, one sheet per report day (newest first).</p>
                    <div className="row">{allDays.map((f) => <button key={f.path} className="btn" onClick={() => download(`/files/download?path=${encodeURIComponent(f.path)}`, f.name)}><Icon name="download" /> {f.name}</button>)}
                        {!allDays.length && <span className="muted">Not created yet.</span>}</div>
                </div>
                <div className="panel" style={{ padding: 0, overflow: "auto", maxHeight: 520 }}>
                    <table className="plain"><thead><tr><th>Report day</th><th>File (as mailed)</th><th>Saved</th><th></th></tr></thead>
                        <tbody>{daily.map((f) => (
                            <tr key={f.path}><td><b>{f.path.split("/")[0]}</b></td><td>{f.name}</td><td>{fmtDate(f.modified)}</td>
                                <td><button className="btn ghost small" onClick={() => download(`/files/download?path=${encodeURIComponent(f.path)}`, f.name)}>Download</button></td></tr>))}
                        </tbody></table>
                </div>
            </>)}

            {tab === "uploads" && (
                <div className="panel" style={{ padding: 0, overflow: "auto" }}>
                    <table className="plain"><thead><tr><th>Uploaded</th><th>By</th><th>Report date</th><th>Files</th><th>Employee IDs changed</th><th>Status</th></tr></thead>
                        <tbody>{ups.map((u) => (
                            <tr key={u.id}><td>{fmtDate(u.at)}</td><td>{u.by}</td><td><b>{fmtDay(u.report_date)}</b></td>
                                <td>{u.dpr_file}<div className="muted">{u.stop_file}</div></td><td>{u.changed}</td>
                                <td><span className={`pill ${u.status}`}>{u.status === "open" ? "Not submitted" : "Submitted"}</span></td></tr>))}
                        </tbody></table>
                    {!ups.length && <div className="empty">No uploads yet.</div>}
                </div>
            )}
        </div>
    );
}
