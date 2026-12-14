// Settings (DER admin): who receives what and the Final Norms file.
import { useEffect, useState } from "react";
import { api } from "../api";
import { Alerts } from "../components/Alerts";
import { fmtDate } from "../format";
import MailTracker from "../components/MailTracker";

const GROUPS = [
    ["operator_to", "Report 1 – Operator-wise productivity: To"], ["operator_cc", "Report 1: Cc"],
    ["machine_to", "Report 2 – Machine-wise productivity: To"], ["machine_cc", "Report 2: Cc"],
    ["approver", "Approver – gets the [APPROVAL] mails with the checklist (1. OK / 2. data issue / 3. formatting issue)"],
    ["dpr_filler", "DPR filler – gets the reason when a report is NOT OK due to a DATA issue (the person who uploaded also gets it)"],
    ["developer", "Developer – gets the reason when a report is NOT OK due to a FORMATTING issue"],
    ["raw_files", "Raw files mail – the DPR + stop code files, Employee ID changes and remark IDs not found"],
    ["no_dpr", "'No DPR received today' mail – sent just after the end of the mail check when no DPR mail came"],
    ["admin", "Error alerts"], ["hr_daily", "HR daily mail (09:30, yesterday's worker master changes)"],
];

function Emails({ value, onChange }) {
    const [t, setT] = useState("");
    const add = () => {
        const parts = t.split(/[\s,;]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);
        if (parts.length) onChange([...new Set([...value, ...parts])]);
        setT("");
    };
    return (
        <div className="chips">
            {value.map((e) => <span key={e} className="chip">{e}<button onClick={() => onChange(value.filter((x) => x !== e))} title="Remove">×</button></span>)}
            <input value={t} placeholder="type an e-mail and press Enter" onChange={(e) => setT(e.target.value)}
                onKeyDown={(e) => { if (["Enter", ",", ";"].includes(e.key)) { e.preventDefault(); add(); } }} onBlur={add} />
        </div>
    );
}

export default function SettingsPage() {
    const [rc, setRc] = useState(null);
    const [norms, setNorms] = useState(null);
    const [file, setFile] = useState(null);
    const [msg, setMsg] = useState({});
    const [busy, setBusy] = useState("");
    const [ik, setIk] = useState(null);          // DPR by mail: { config, status ... }
    const loadIk = () => api("/settings/intake").then(setIk).catch(() => {});
    useEffect(() => {
        loadIk();
        api("/settings/recipients").then(setRc).catch((e) => setMsg({ err: e.message }));
        api("/settings/norms").then(setNorms).catch(() => {});
    }, []);
    const run = async (k, fn) => { setBusy(k); setMsg({}); try { setMsg({ ok: (await fn()).message }); } catch (e) { setMsg({ err: e.message }); } finally { setBusy(""); } };

    return (
        <div className="page">
            <div className="page-head"><div><h1>Settings</h1><div className="muted">Only DER admins see this page. Who may use DER is managed with the Admin button in the workspace.</div></div></div>
            <Alerts ok={msg.ok} err={msg.err} />
            <MailTracker reloadKey={busy} />
            {ik && (
                <div className="panel">
                    <div className="panel-title"><h2>DPR by mail</h2>
                        <div className="row">
                            <button className="btn" disabled={!!busy} onClick={() => run("chk", async () => { const r = await api("/settings/intake/check", { method: "POST" }); loadIk(); return r; })}>
                                {busy === "chk" ? "Reading the mailbox…" : "Check mail now"}</button>
                            <button className="btn primary" disabled={!!busy} onClick={() => run("ik", async () => { const r = await api("/settings/intake", { method: "PUT", body: ik.config }); loadIk(); return r; })}>Save</button>
                        </div></div>
                    <p className="muted">Every day DER reads the mailbox <b>{ik.mailbox || "(MAIL_USER not set)"}</b> for a mail from one of the DPR senders with the DPR and the stop code report attached (both for the same date).
                        Only mails received <b>today</b> count (older mails of the same thread are ignored). After one is processed it stops checking for the day; if a report is
                        marked "data issue" it reads a corrected mail again. Nothing by the end time → the "No DPR received" mail.</p>
                    <div className="form-grid" style={{ gridTemplateColumns: "2fr 1fr 1fr 1fr" }}>
                        <div><label className="fl">DPR sender e-mails (a mail from any of them is read)</label>
                            <Emails value={ik.config.senders || []} onChange={(v) => setIk({ ...ik, config: { ...ik.config, senders: v } })} /></div>
                        <div><label className="fl">Check from</label><input className="inp" type="time" value={ik.config.start} onChange={(e) => setIk({ ...ik, config: { ...ik.config, start: e.target.value } })} /></div>
                        <div><label className="fl">Until</label><input className="inp" type="time" value={ik.config.end} onChange={(e) => setIk({ ...ik, config: { ...ik.config, end: e.target.value } })} /></div>
                        <div><label className="fl">Mail check</label>
                            <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}><input type="checkbox" checked={!!ik.config.enabled}
                                onChange={(e) => setIk({ ...ik, config: { ...ik.config, enabled: e.target.checked } })} /> switched on</label></div>
                    </div>
                    <div className={`alert ${ik.done_today ? "ok" : "info"}`} style={{ marginTop: 14, marginBottom: 0 }}>
                        <span><b>Today:</b> {ik.done_today ? <>processed "{ik.done_today.subject}" at {fmtDate(ik.done_today.at)} (report date {ik.done_today.report_date})</>
                            : ik.no_dpr_sent_today ? "no DPR mail came – 'No DPR received' mail was sent" : "waiting for the DPR mail"}
                            {ik.last?.at && <><br /><b>Last check:</b> {fmtDate(ik.last.at)} – {ik.last.result}</>}</span>
                    </div>
                </div>)}
            <div className="panel">
                <div className="panel-title"><h2>Mail recipients</h2>
                    <button className="btn primary" disabled={!rc || !!busy} onClick={() => run("rc", () => api("/settings/recipients", { method: "PUT", body: rc }))}>Save recipients</button></div>
                {rc && GROUPS.map(([k, l]) => (
                    <div key={k} style={{ marginBottom: 12 }}><label className="fl">{l}</label><Emails value={rc[k] || []} onChange={(v) => setRc({ ...rc, [k]: v })} /></div>
                ))}
            </div>
            <div className="panel">
                <h2>Final Norms</h2>
                <p className="muted">The norms every report is calculated with (sheet "Final Norms", header in row 4). The current file is kept as a backup when you upload a new one.</p>
                {norms && <p>{norms.exists ? <>Current file: <b>{norms.name}</b>, last changed {fmtDate(norms.modified)}</> : <b style={{ color: "#b51f18" }}>No norms file yet – reports cannot be made.</b>}</p>}
                <div className="row">
                    <input type="file" accept=".xlsx" onChange={(e) => setFile(e.target.files[0] || null)} />
                    <button className="btn primary" disabled={!file || !!busy} onClick={() => run("norms", async () => {
                        const form = new FormData(); form.append("file", file);
                        const r = await api("/settings/norms", { method: "POST", form }); setNorms(await api("/settings/norms")); return r;
                    })}>{busy === "norms" ? "Checking…" : "Upload new Final Norms"}</button>
                </div>
            </div>
        </div>
    );
}
