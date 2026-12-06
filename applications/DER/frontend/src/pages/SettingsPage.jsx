// Settings (DER admin): who receives what and the Final Norms file.
import { useEffect, useState } from "react";
import { api } from "../api";
import { Alerts } from "../components/Alerts";
import { fmtDate } from "../format";

const GROUPS = [
    ["operator_to", "Report 1 – Operator-wise productivity: To"], ["operator_cc", "Report 1: Cc"],
    ["machine_to", "Report 2 – Machine-wise productivity: To"], ["machine_cc", "Report 2: Cc"],
    ["approver", "Approver – gets the [APPROVAL] mails; a reply 'ok' from these addresses sends the report"],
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
    useEffect(() => {
        api("/settings/recipients").then(setRc).catch((e) => setMsg({ err: e.message }));
        api("/settings/norms").then(setNorms).catch(() => {});
    }, []);
    const run = async (k, fn) => { setBusy(k); setMsg({}); try { setMsg({ ok: (await fn()).message }); } catch (e) { setMsg({ err: e.message }); } finally { setBusy(""); } };

    return (
        <div className="page">
            <div className="page-head"><div><h1>Settings</h1><div className="muted">Only DER admins see this page. Who may use DER is managed with the Admin button in the workspace.</div></div></div>
            <Alerts ok={msg.ok} err={msg.err} />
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
