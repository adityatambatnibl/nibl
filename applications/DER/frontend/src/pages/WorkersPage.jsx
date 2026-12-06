// Worker master (HR): contract / casual workers incl. Aadhaar, company (NAV) employees, Department & Contractor lists, change log.
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, download } from "../api";
import DataGrid from "../components/DataGrid";
import Modal from "../components/Modal";
import { Alerts } from "../components/Alerts";
import { fmtDate } from "../format";
import Icon from "../components/Icon";

const TYPES = ["Contract", "Casual", "Trainee", "Apprentice"];
const errText = (e) => (e?.data?.detail?.errors ? e.data.detail.errors : [e.message]);

function Errors({ list }) {
    if (!list?.length) return null;
    return <div className="alert warn">{list.map((x) => <div key={x}>• {x}</div>)}</div>;
}

function WorkerModal({ rec, lists, onClose, onSaved }) {
    const isNew = !rec;
    const [v, setV] = useState(() => rec ? { worker_id: rec.worker_id, name: rec.name, type: rec.type || "Contract", contractor: rec.contractor,
        section: rec.section, mobile: rec.mobile, aadhaar: rec.aadhaar } : { worker_id: "", name: "", type: "Contract", contractor: "", section: "", mobile: "", aadhaar: "" });
    const [sug, setSug] = useState("");
    const [errs, setErrs] = useState([]);
    const [match, setMatch] = useState(null);
    const [reason, setReason] = useState("");
    const [busy, setBusy] = useState(false);
    const set = (k) => (e) => setV((x) => ({ ...x, [k]: e.target.value }));
    useEffect(() => {
        if (!isNew || !v.contractor) return undefined;
        let alive = true;
        api(`/workers/next-id?contractor=${encodeURIComponent(v.contractor)}`).then((r) => alive && setSug(r.id)).catch(() => {});
        return () => { alive = false; };
    }, [v.contractor, isNew]);
    const missing = [!v.contractor && "Contractor", !v.worker_id && "Worker ID", !v.name.trim() && "Name", !v.aadhaar && "Aadhaar No"].filter(Boolean);

    async function save(withReason) {
        setBusy(true); setErrs([]);
        try {
            const body = { ...v, aadhaar_reason: withReason ? reason : "" };
            const r = isNew ? await api("/workers", { method: "POST", body }) : await api(`/workers/${encodeURIComponent(rec.worker_id)}`, { method: "PUT", body });
            onSaved(r.message);
        } catch (e) {
            if (e.status === 409 && e.data?.detail?.aadhaar_match) setMatch(e.data.detail.aadhaar_match);
            else setErrs(errText(e));
        } finally { setBusy(false); }
    }

    if (match) return (
        <Modal title="Same Aadhaar No" onClose={onClose} sub={`Aadhaar No ${v.aadhaar} is already saved for another contractor's worker.`}
            footer={<><button className="btn ghost" onClick={() => setMatch(null)}>Back</button>
                <button className="btn primary" disabled={!reason.trim() || busy} onClick={() => save(true)}>Proceed</button></>}>
            <table className="plain"><thead><tr><th>Worker ID</th><th>Name</th><th>Contractor</th><th>Added</th></tr></thead>
                <tbody>{match.map((m) => <tr key={m.worker_id}><td><b>{m.worker_id}</b></td><td>{m.name}</td><td>{m.contractor}</td><td>{m.added_on}</td></tr>)}</tbody></table>
            <p className="muted">If this is the same person now coming from another contractor, give the reason and press Proceed. Both records are highlighted in the worker sheet with a remark.</p>
            <label className="fl">Reason *</label>
            <input className="inp" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. moved from ANMOL to VDM on 01-Dec" autoFocus />
            <Errors list={errs} />
        </Modal>
    );
    return (
        <Modal title={isNew ? "Add worker" : "Edit worker"} onClose={onClose}
            sub={isNew ? "Fields marked * are mandatory." : `Editing ${rec.worker_id} – ${rec.name}`}
            footer={<><button className="btn ghost" onClick={onClose}>Cancel</button>
                <button className="btn primary" disabled={busy || missing.length > 0} onClick={() => save(false)} title={missing.length ? "Missing: " + missing.join(", ") : ""}>
                    {isNew ? "Add" : "Save changes"}</button></>}>
            <div className="form-grid">
                <div><label className="fl">Contractor *</label>
                    <select className="inp" value={v.contractor} onChange={set("contractor")}>
                        <option value="">Select…</option>{lists.contractors.map((c) => <option key={c.value}>{c.value}</option>)}
                    </select></div>
                <div><label className="fl">Type *</label>
                    <select className="inp" value={v.type} onChange={set("type")}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></div>
                <div><label className="fl">Worker ID *</label>
                    <input className="inp" value={v.worker_id} onChange={(e) => setV((x) => ({ ...x, worker_id: e.target.value.toUpperCase() }))} placeholder={sug || "e.g. CV0016"} />
                    {isNew && sug && !v.worker_id && <div className="muted" style={{ marginTop: 4 }}>Next free ID for {v.contractor}: <a href="#" onClick={(e) => { e.preventDefault(); setV((x) => ({ ...x, worker_id: sug })); }}><b>{sug}</b></a></div>}
                    {!isNew && v.worker_id !== rec.worker_id && <div className="muted" style={{ marginTop: 4 }}><Icon name="alert" size={13} /> Old DPR history stays under the old ID.</div>}</div>
                <div><label className="fl">Full name *</label><input className="inp" value={v.name} onChange={set("name")} /></div>
                <div><label className="fl">Aadhaar No * (12 digits)</label><input className="inp" value={v.aadhaar} maxLength={14} onChange={(e) => setV((x) => ({ ...x, aadhaar: e.target.value.replace(/[^0-9 ]/g, "") }))} /></div>
                <div><label className="fl">Mobile (optional)</label><input className="inp" value={v.mobile} maxLength={10} onChange={(e) => setV((x) => ({ ...x, mobile: e.target.value.replace(/\D/g, "") }))} /></div>
                <div><label className="fl">Department</label>
                    <select className="inp" value={v.section} onChange={set("section")}>
                        <option value="">—</option>{lists.departments.map((c) => <option key={c.value}>{c.value}</option>)}
                    </select></div>
            </div>
            <Errors list={errs} />
        </Modal>
    );
}

function DeleteModal({ title, items, onClose, onConfirm }) {
    const [reason, setReason] = useState("");
    const [err, setErr] = useState("");
    return (
        <Modal title={title} narrow onClose={onClose} sub={`Delete ${items.length} record(s): ${items.join(", ")}`}
            footer={<><button className="btn ghost" onClick={onClose}>Cancel</button>
                <button className="btn primary" disabled={!reason.trim()} onClick={() => onConfirm(reason).catch((e) => setErr(e.message))}>Yes, delete {items.length}</button></>}>
            <label className="fl">Reason * (saved in the change log)</label>
            <input className="inp" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. left the company / entered twice" autoFocus />
            {err && <div className="alert err" style={{ marginTop: 10 }}>{err}</div>}
        </Modal>
    );
}

function NavModal({ rec, lists, onClose, onSaved }) {
    const [v, setV] = useState(rec ? { emp_id: rec.emp_id, name: rec.name, section: rec.section } : { emp_id: "", name: "", section: "" });
    const [errs, setErrs] = useState([]);
    const save = async () => {
        try { const r = rec ? await api(`/nav-employees/${encodeURIComponent(rec.emp_id)}`, { method: "PUT", body: v }) : await api("/nav-employees", { method: "POST", body: v }); onSaved(r.message); }
        catch (e) { setErrs(errText(e)); }
    };
    return (
        <Modal title={rec ? "Edit employee" : "Add employee"} narrow onClose={onClose}
            footer={<><button className="btn ghost" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!v.emp_id || !v.name} onClick={save}>Save</button></>}>
            <label className="fl">Employee ID *</label><input className="inp" value={v.emp_id} onChange={(e) => setV({ ...v, emp_id: e.target.value.toUpperCase() })} />
            <label className="fl" style={{ marginTop: 10 }}>Name *</label><input className="inp" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} />
            <label className="fl" style={{ marginTop: 10 }}>Department</label>
            <select className="inp" value={v.section} onChange={(e) => setV({ ...v, section: e.target.value })}><option value="">—</option>{lists.departments.map((c) => <option key={c.value}>{c.value}</option>)}</select>
            <Errors list={errs} />
        </Modal>
    );
}

function ListBox({ kind, label, items, onDone }) {
    const [sel, setSel] = useState(new Set());
    const [modal, setModal] = useState(null);
    const [val, setVal] = useState("");
    const [err, setErr] = useState("");
    const ids = [...sel];
    const close = () => { setModal(null); setErr(""); };
    const act = async (fn) => { try { const r = await fn(); setSel(new Set()); close(); onDone(r.message); } catch (e) { setErr(e.message); } };
    return (
        <div className="panel">
            <div className="panel-title"><h2>{label}s ({items.length})</h2>
                <div className="row">
                    <button className="btn small add" onClick={() => { setVal(""); setModal("add"); }}><Icon name="plus" /> Add</button>
                    <button className="btn small edit" disabled={ids.length !== 1} onClick={() => { setVal(ids[0]); setModal("rename"); }}><Icon name="edit" /> Rename</button>
                    <button className="btn small danger" disabled={!ids.length} onClick={() => setModal("delete")}><Icon name="trash" /> Delete ({ids.length})</button>
                </div></div>
            <DataGrid columns={[{ key: "value", label }, { key: "used", label: "Used by (records)", num: true }]} rows={items} idKey="value"
                selected={sel} onSelect={setSel} height={340} />
            {modal === "add" && <Modal title={`Add ${label.toLowerCase()}`} narrow onClose={close}
                footer={<><button className="btn ghost" onClick={close}>Cancel</button><button className="btn primary" disabled={!val.trim()} onClick={() => act(() => api(`/lists/${kind}`, { method: "POST", body: { value: val } }))}>Add</button></>}>
                <label className="fl">Name *</label><input className="inp" value={val} onChange={(e) => setVal(e.target.value)} autoFocus />
                {err && <div className="alert err" style={{ marginTop: 10 }}>{err}</div>}</Modal>}
            {modal === "rename" && <Modal title="Rename / merge" narrow onClose={close}
                sub={`Every record using '${ids[0]}' is updated. Renaming to a name that already exists merges the two.`}
                footer={<><button className="btn ghost" onClick={close}>Cancel</button><button className="btn primary" disabled={!val.trim() || val === ids[0]} onClick={() => act(() => api(`/lists/${kind}`, { method: "PUT", body: { value: ids[0], new_value: val } }))}>Save</button></>}>
                <label className="fl">New name *</label><input className="inp" value={val} onChange={(e) => setVal(e.target.value)} autoFocus />
                {err && <div className="alert err" style={{ marginTop: 10 }}>{err}</div>}</Modal>}
            {modal === "delete" && <Modal title={`Delete ${label.toLowerCase()}(s)`} narrow onClose={close} sub={ids.join(", ")}
                footer={<><button className="btn ghost" onClick={close}>Cancel</button><button className="btn primary" onClick={() => act(() => api(`/lists/${kind}/delete`, { method: "POST", body: { values: ids } }))}>Yes, delete</button></>}>
                <p className="muted">A name still used by a record cannot be deleted – rename / merge it first.</p>
                {err && <div className="alert err">{err}</div>}</Modal>}
        </div>
    );
}

export default function WorkersPage({ me }) {
    const isHr = me.roles.includes("hr");
    const [tab, setTab] = useState("workers");
    const [data, setData] = useState({ workers: [], nav: [], lists: { departments: [], contractors: [] }, log: [] });
    const [sel, setSel] = useState(new Set());
    const [nsel, setNsel] = useState(new Set());
    const [modal, setModal] = useState(null);
    const [msg, setMsg] = useState({});

    const load = useCallback(async () => {
        try {
            const [workers, lists] = await Promise.all([api("/workers"), api("/lists")]);
            const [nav, log] = isHr ? await Promise.all([api("/nav-employees"), api("/log")]) : [[], []];
            setData({ workers, lists, nav, log });
        } catch (e) { setMsg({ err: e.message }); }
    }, [isHr]);
    // data is loaded asynchronously (fetch), so the state is set after the effect, not during it
    useEffect(() => { load(); }, [load]); // eslint-disable-line react-hooks/set-state-in-effect
    const saved = (m) => { setModal(null); setSel(new Set()); setNsel(new Set()); setMsg({ ok: m }); load(); };

    const w = data.workers;
    const bad = w.filter((x) => x.details !== "Complete").length;
    const shared = w.filter((x) => x.shared_aadhaar).length;
    const wcols = useMemo(() => [
        { key: "worker_id", label: "Worker ID" }, { key: "name", label: "Name" }, { key: "type", label: "Type" }, { key: "contractor", label: "Contractor" },
        { key: "section", label: "Department" }, { key: "aadhaar", label: "Aadhaar No", num: false }, { key: "mobile", label: "Mobile", num: false },
        { key: "details", label: "Details", render: (r) => r.details === "Complete" ? "Complete" : <b style={{ color: "#a76400" }}>{r.details}</b> },
        { key: "remark_full", label: "Remark" }, { key: "added_by", label: "Added by" },
        { key: "added_on_t", label: "Added on" }, { key: "updated_on_t", label: "Updated on" }], []);
    const wrows = useMemo(() => w.map((x) => ({ ...x, added_on_t: fmtDate(x.added_on), updated_on_t: fmtDate(x.updated_on) })), [w]);
    const ids = [...sel];

    return (
        <div className="page">
            <div className="page-head">
                <div><h1>Worker master</h1><div className="muted">Contract &amp; casual workers have no ERP code – the Worker ID here is what the DPR uploader picks. Every change is saved in the change log and in the 09:30 HR mail.</div></div>
            </div>
            <Alerts ok={msg.ok} err={msg.err} />
            {isHr && <div className="tabs">
                {[["workers", "Contract / casual workers"], ["nav", "Company employees – NAV"], ["lists", "Departments & Contractors"], ["log", "Change log"]].map(([k, l]) =>
                    <button key={k} className={`tab${tab === k ? " on" : ""}`} onClick={() => setTab(k)}>{l}</button>)}
            </div>}

            {tab === "workers" && (<>
                <div className="kpis">
                    <div className="kpi"><div className="l">Workers</div><div className="v">{w.length}</div></div>
                    <div className="kpi grey"><div className="l">Contractors</div><div className="v">{new Set(w.map((x) => x.contractor).filter(Boolean)).size}</div></div>
                    <div className="kpi"><div className="l">Missing mandatory details</div><div className="v">{bad}</div></div>
                    <div className="kpi grey"><div className="l">Same Aadhaar No (flagged)</div><div className="v">{shared}</div></div>
                </div>
                {bad > 0 && <div className="alert warn">{bad} worker(s) have missing mandatory details (Worker ID, Name, Contractor, Aadhaar No). Filter the Details column with ⋮ and edit them.</div>}
                <DataGrid columns={wcols} rows={wrows} idKey="worker_id" selected={sel} onSelect={setSel} height={500}
                    rowClass={(r) => (r.shared_aadhaar ? "orange" : "")}
                    toolbar={<>
                        <button className="btn small add" onClick={() => setModal({ t: "w" })}><Icon name="plus" /> Add new</button>
                        {isHr && <button className="btn small edit" disabled={ids.length !== 1} onClick={() => setModal({ t: "w", rec: w.find((x) => x.worker_id === ids[0]) })}><Icon name="edit" /> Edit</button>}
                        {isHr && <button className="btn small danger" disabled={!ids.length} onClick={() => setModal({ t: "wd" })}><Icon name="trash" /> Delete ({ids.length})</button>}
                        {isHr && <button className="btn ghost small" onClick={() => download("/workers/export", "workers.xlsx")}><Icon name="download" /> Excel</button>}
                    </>} />
                <div className="muted" style={{ marginTop: 6 }}>Orange rows = same Aadhaar No as another worker (see Remark).</div>
            </>)}

            {tab === "nav" && isHr && (<>
                <p className="muted">New Employee IDs found in a DPR are added automatically. An ID deleted here is not added back.</p>
                <DataGrid columns={[{ key: "emp_id", label: "Employee ID", num: false }, { key: "name", label: "Name" }, { key: "section", label: "Department" }]}
                    rows={data.nav} idKey="emp_id" selected={nsel} onSelect={setNsel} height={520}
                    toolbar={<>
                        <button className="btn small add" onClick={() => setModal({ t: "n" })}><Icon name="plus" /> Add</button>
                        <button className="btn small edit" disabled={nsel.size !== 1} onClick={() => setModal({ t: "n", rec: data.nav.find((x) => x.emp_id === [...nsel][0]) })}><Icon name="edit" /> Edit</button>
                        <button className="btn small danger" disabled={!nsel.size} onClick={() => setModal({ t: "nd" })}><Icon name="trash" /> Delete ({nsel.size})</button>
                    </>} />
            </>)}

            {tab === "lists" && isHr && (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))", gap: 16 }}>
                    <ListBox kind="departments" label="Department" items={data.lists.departments} onDone={saved} />
                    <ListBox kind="contractors" label="Contractor" items={data.lists.contractors} onDone={saved} />
                </div>
            )}

            {tab === "log" && isHr && (
                <DataGrid selectable={false} idKey="id" height={560}
                    columns={[{ key: "at_t", label: "When" }, { key: "who", label: "Who" }, { key: "area", label: "Area" }, { key: "action", label: "Action" },
                        { key: "rec_id", label: "ID / Name", num: false }, { key: "detail", label: "What changed" }]}
                    rows={data.log.map((l) => ({ ...l, at_t: fmtDate(l.at) }))} />
            )}

            {modal?.t === "w" && <WorkerModal rec={modal.rec} lists={data.lists} onClose={() => setModal(null)} onSaved={saved} />}
            {modal?.t === "wd" && <DeleteModal title="Delete workers" items={ids} onClose={() => setModal(null)}
                onConfirm={async (reason) => saved((await api("/workers/delete", { method: "POST", body: { ids, reason } })).message)} />}
            {modal?.t === "n" && <NavModal rec={modal.rec} lists={data.lists} onClose={() => setModal(null)} onSaved={saved} />}
            {modal?.t === "nd" && <DeleteModal title="Delete employees" items={[...nsel]} onClose={() => setModal(null)}
                onConfirm={async (reason) => saved((await api("/nav-employees/delete", { method: "POST", body: { ids: [...nsel], reason } })).message)} />}
        </div>
    );
}
