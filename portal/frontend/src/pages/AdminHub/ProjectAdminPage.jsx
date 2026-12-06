// /admin-hub/:pid - people & roles of one project whose permissions are kept in the portal (e.g. DER).
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { getProjectAdmin, getProjectLog, rejectRequest, searchUsers, setRoles } from "../../services/adminHubService";
import Navbar from "../../components/Navbar/Navbar";
import BearingSpinner from "../../components/Loading/BearingSpinner";
import "./AdminHub.css";

function RolePicker({ defs, value, onChange }) {
    return (
        <div className="hub-roles">
            {defs.map((r) => {
                const on = value.includes(r.id);
                return (
                    <label key={r.id} className={`hub-role${on ? " on" : ""}`} title={r.help}>
                        <input type="checkbox" checked={on}
                            onChange={() => onChange(on ? value.filter((x) => x !== r.id) : [...value, r.id])} />
                        {r.label}
                    </label>
                );
            })}
        </div>
    );
}

export default function ProjectAdminPage() {
    const { pid } = useParams();
    const { token, user: me } = useAuth();
    const [data, setData] = useState(null);
    const [tab, setTab] = useState("people");
    const [draft, setDraft] = useState({});        // user id -> roles being edited
    const [msg, setMsg] = useState("");
    const [err, setErr] = useState("");
    const [log, setLog] = useState(null);
    const [q, setQ] = useState("");
    const [found, setFound] = useState([]);
    const [filter, setFilter] = useState("");

    const load = useCallback(() => getProjectAdmin(token, pid).then((d) => { setData(d); setDraft({}); }).catch((e) => setErr(e.message)), [token, pid]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { if (tab === "history") getProjectLog(token, pid).then(setLog).catch((e) => setErr(e.message)); }, [tab, token, pid, data]);
    useEffect(() => {
        if (q.trim().length < 2) return undefined;
        const t = setTimeout(() => searchUsers(token, q).then(setFound).catch(() => setFound([])), 250);
        return () => clearTimeout(t);
    }, [q, token]);

    async function save(userId, roles) {
        setMsg(""); setErr("");
        try { const r = await setRoles(token, pid, userId, roles); setMsg(r.message); setQ(""); load(); }
        catch (e) { setErr(e.message); }
    }
    async function reject(userId) {
        setMsg(""); setErr("");
        try { const r = await rejectRequest(token, pid, userId); setMsg(r.message); load(); } catch (e) { setErr(e.message); }
    }

    const members = useMemo(() => {
        const f = filter.trim().toLowerCase();
        return (data?.members || []).filter((m) => !f || `${m.full_name} ${m.email} ${m.employee_code}`.toLowerCase().includes(f));
    }, [data, filter]);

    if (!data) return (<div className="module-page portal-page"><Navbar /><main className="portal-main">{err ? <div className="hub-err">{err}</div> : <BearingSpinner size={56} />}</main></div>);
    const defs = data.roles;
    const label = Object.fromEntries(defs.map((r) => [r.id, r.label]));
    const memberIds = new Set(data.members.map((m) => m.id));
    const waiting = data.requests.filter((r) => r.status === "pending");

    return (
        <div className="module-page portal-page">
            <Navbar />
            <main className="portal-main" style={{ width: "min(1200px, calc(100% - 32px))" }}>
                <div className="hub-head">
                    <div>
                        <div className="hub-crumbs"><Link to="/admin-hub">Admin</Link> / {data.project.name}</div>
                        <h1>{data.project.name} – people &amp; permissions</h1>
                        <p className="portal-muted" style={{ margin: 0 }}>{data.project.subtitle}. Tick the roles a person needs; a person with no role cannot open {data.project.name}.</p>
                    </div>
                </div>

                <div className="portal-panel"><div className="hub-legend">
                    {defs.map((r) => <div key={r.id}><b>{r.label}</b>{r.help}</div>)}
                </div></div>

                {err && <div className="hub-err">{err}</div>}
                {msg && <div className="portal-ok">{msg}</div>}

                <div className="hub-tabs">
                    <button className={`hub-tab${tab === "people" ? " on" : ""}`} onClick={() => setTab("people")}>People with access<span className="hub-count">{data.members.length}</span></button>
                    <button className={`hub-tab${tab === "requests" ? " on" : ""}`} onClick={() => setTab("requests")}>Access requests{waiting.length > 0 && <span className="hub-count">{waiting.length}</span>}</button>
                    <button className={`hub-tab${tab === "add" ? " on" : ""}`} onClick={() => setTab("add")}>Give access to someone</button>
                    <button className={`hub-tab${tab === "history" ? " on" : ""}`} onClick={() => setTab("history")}>History</button>
                </div>

                {tab === "people" && (
                    <>
                        <input className="portal-search" placeholder="Search people with access" value={filter} onChange={(e) => setFilter(e.target.value)} />
                        <div className="portal-panel portal-table-wrap">
                            <table className="portal-table">
                                <thead><tr><th>Person</th><th>Employee code</th><th>Roles</th><th></th></tr></thead>
                                <tbody>
                                    {members.map((m) => {
                                        const cur = draft[m.id] ?? m.roles;
                                        const dirty = draft[m.id] && [...draft[m.id]].sort().join() !== [...m.roles].sort().join();
                                        return (
                                            <tr key={m.id} className={m.is_active ? "" : "portal-row-off"}>
                                                <td><b>{m.full_name}</b>{m.id === me?.id && <span className="portal-tag">You</span>}<div className="portal-muted" style={{ margin: 0 }}>{m.email}</div></td>
                                                <td>{m.employee_code}</td>
                                                <td><RolePicker defs={defs} value={cur} onChange={(v) => setDraft((d) => ({ ...d, [m.id]: v }))} /></td>
                                                <td className="portal-actions">
                                                    <button disabled={!dirty} onClick={() => save(m.id, cur)}>Save</button>
                                                    {dirty && <button onClick={() => setDraft((d) => { const x = { ...d }; delete x[m.id]; return x; })}>Undo</button>}
                                                    <button onClick={() => window.confirm(`Remove all ${data.project.name} access of ${m.full_name}?`) && save(m.id, [])}>Remove access</button>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                            {members.length === 0 && <div className="hub-empty">Nobody matches.</div>}
                        </div>
                    </>
                )}

                {tab === "requests" && (
                    <div className="portal-panel portal-table-wrap">
                        <table className="portal-table">
                            <thead><tr><th>Person</th><th>Requested</th><th>Status</th><th>Give roles</th><th></th></tr></thead>
                            <tbody>
                                {data.requests.map((r) => {
                                    const cur = draft[r.id] ?? [];
                                    return (
                                        <tr key={r.id}>
                                            <td><b>{r.full_name}</b><div className="portal-muted" style={{ margin: 0 }}>{r.email} · {r.employee_code}</div></td>
                                            <td>{new Date(r.requested_at).toLocaleString()}</td>
                                            <td><span className={`portal-pill ${r.status}`}>{r.status === "pending" ? "Waiting" : `Rejected${r.decided_by ? " by " + r.decided_by : ""}`}</span></td>
                                            <td><RolePicker defs={defs} value={cur} onChange={(v) => setDraft((d) => ({ ...d, [r.id]: v }))} /></td>
                                            <td className="portal-actions">
                                                <button disabled={!cur.length} onClick={() => save(r.id, cur)}>Approve</button>
                                                {r.status === "pending" && <button onClick={() => reject(r.id)}>Reject</button>}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                        {data.requests.length === 0 && <div className="hub-empty">No access requests. People ask for access with the Request access button on the {data.project.name} card.</div>}
                    </div>
                )}

                {tab === "add" && (
                    <div className="portal-panel">
                        <p className="portal-muted">Search anyone with a portal account. Choose the roles and press Give access.</p>
                        <input className="portal-search" placeholder="Name, email or employee code" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
                        {q.trim().length >= 2 && (
                            <div className="hub-results">
                                {found.map((u) => {
                                    const cur = draft[u.id] ?? [];
                                    return (
                                        <div className="hub-result" key={u.id}>
                                            <span><b>{u.full_name}</b> · {u.email} · {u.employee_code}{memberIds.has(u.id) && <span className="portal-tag">Has access</span>}</span>
                                            {memberIds.has(u.id) ? <button className="hub-btn" onClick={() => { setTab("people"); setFilter(u.email); }}>Edit roles</button> : (
                                                <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
                                                    <RolePicker defs={defs} value={cur} onChange={(v) => setDraft((d) => ({ ...d, [u.id]: v }))} />
                                                    <button className="hub-btn red" disabled={!cur.length} onClick={() => save(u.id, cur)}>Give access</button>
                                                </span>
                                            )}
                                        </div>
                                    );
                                })}
                                {found.length === 0 && <div className="hub-empty">Nobody found. The person must first sign up on the portal.</div>}
                            </div>
                        )}
                    </div>
                )}

                {tab === "history" && (
                    <div className="portal-panel portal-table-wrap">
                        <table className="portal-table">
                            <thead><tr><th>When</th><th>By</th><th>Person</th><th>Action</th><th>Change</th></tr></thead>
                            <tbody>
                                {(log || []).map((x, i) => (
                                    <tr key={i}><td>{new Date(x.at).toLocaleString()}</td><td>{x.by}</td><td>{x.user}</td>
                                        <td><span className={`hub-log-action ${x.action}`}>{x.action}</span></td>
                                        <td>{x.detail.replace(/\b(admin|uploader|hr|viewer)\b/g, (k) => label[k] || k)}</td></tr>
                                ))}
                            </tbody>
                        </table>
                        {log && log.length === 0 && <div className="hub-empty">No changes yet.</div>}
                    </div>
                )}
            </main>
        </div>
    );
}
