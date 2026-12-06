// /admin-hub - the Admin button next to Profile: one tile per project the person administers.
//   * projects whose permissions are kept here (DER): open the project's people & roles page
//   * projects with their own admin screen (OIPM): open that screen, unchanged
//   * portal admins also get "Portal users" (the existing /admin page)
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { getHubMe, getSupers, searchUsers, setSuper } from "../../services/adminHubService";
import Navbar from "../../components/Navbar/Navbar";
import BearingSpinner from "../../components/Loading/BearingSpinner";
import "./AdminHub.css";

export default function AdminHubPage() {
    const { token } = useAuth();
    const navigate = useNavigate();
    const [me, setMe] = useState(null);

    useEffect(() => { getHubMe(token, true).then(setMe); }, [token]);

    if (!me) return (<div className="module-page portal-page"><Navbar /><main className="portal-main"><BearingSpinner size={56} /></main></div>);
    const none = !me.is_super && !me.portal_users && me.projects.length === 0;

    return (
        <div className="module-page portal-page">
            <Navbar />
            <main className="portal-main" style={{ width: "min(1200px, calc(100% - 32px))" }}>
                <div className="hub-head">
                    <div>
                        <h1>Admin</h1>
                        <p className="portal-muted" style={{ margin: 0 }}>
                            Every project you administer. Pick a project to manage who can open it and what they may do.
                            {me.is_super && " You are a super admin: you see every project."}
                        </p>
                    </div>
                    <button className="hub-btn" type="button" onClick={() => navigate("/")}>← Back to applications</button>
                </div>

                {none && <div className="portal-panel">You are not an administrator of any project.</div>}

                <div className="hub-grid">
                    {me.projects.map((p, i) => (
                        <button key={p.id} type="button" className={`hub-tile${p.mode === "link" ? " link" : ""}`}
                            onClick={() => (p.mode === "link" ? window.location.assign(p.url) : navigate(`/admin-hub/${p.id}`))}>
                            <div>
                                <div className="hub-tile-top">PROJECT {String(i + 1).padStart(2, "0")} · {p.mode === "link" ? "OWN ADMIN SCREEN" : "PERMISSIONS"}</div>
                                <div className="hub-tile-name">{p.name}</div>
                                <div className="hub-tile-sub">{p.subtitle}</div>
                                {p.note && <div className="hub-note">{p.note}</div>}
                            </div>
                            <div className="hub-tile-foot">
                                {p.mode === "roles" ? (<>
                                    <span className="hub-chip">{p.members} with access</span>
                                    {p.pending > 0 && <span className="hub-chip alert">{p.pending} request{p.pending === 1 ? "" : "s"} waiting</span>}
                                    <span className="hub-chip">Manage people →</span>
                                </>) : <span className="hub-chip">{p.label} →</span>}
                            </div>
                        </button>
                    ))}
                    {me.portal_users && (
                        <button type="button" className="hub-tile users" onClick={() => navigate("/admin")}>
                            <div>
                                <div className="hub-tile-top">PORTAL</div>
                                <div className="hub-tile-name">Users</div>
                                <div className="hub-tile-sub">Sign-in accounts, passwords, activate / deactivate</div>
                            </div>
                            <div className="hub-tile-foot"><span className="hub-chip">Open →</span></div>
                        </button>
                    )}
                </div>

                {me.is_super && <SuperAdmins token={token} />}
            </main>
        </div>
    );
}

function SuperAdmins({ token }) {
    const [list, setList] = useState([]);
    const [q, setQ] = useState("");
    const [found, setFound] = useState([]);
    const [msg, setMsg] = useState("");
    const [err, setErr] = useState("");
    const load = () => getSupers(token).then(setList).catch((e) => setErr(e.message));
    useEffect(() => { load(); }, [token]);   // eslint-disable-line react-hooks/exhaustive-deps
    useEffect(() => {
        if (q.trim().length < 2) return undefined;
        const t = setTimeout(() => searchUsers(token, q).then(setFound).catch(() => setFound([])), 250);
        return () => clearTimeout(t);
    }, [q, token]);
    async function change(id, on) {
        setMsg(""); setErr("");
        try { const r = await setSuper(token, id, on); setMsg(r.message); setQ(""); load(); }
        catch (e) { setErr(e.message); }
    }
    const ids = new Set(list.map((u) => u.id));
    return (
        <div className="portal-panel">
            <h2>Super admins</h2>
            <p className="portal-muted">Super admins see every project in this Admin page and can give or take admin rights in any of them.</p>
            {err && <div className="hub-err">{err}</div>}
            {msg && <div className="portal-ok">{msg}</div>}
            <table className="portal-table" style={{ marginBottom: 14 }}>
                <thead><tr><th>Name</th><th>Email</th><th>Employee code</th><th></th></tr></thead>
                <tbody>{list.map((u) => (
                    <tr key={u.id}><td><b>{u.full_name}</b></td><td>{u.email}</td><td>{u.employee_code}</td>
                        <td className="portal-actions"><button onClick={() => change(u.id, false)} disabled={list.length <= 1}>Remove</button></td></tr>
                ))}</tbody>
            </table>
            <input className="portal-search" placeholder="Add a super admin: search name, email or employee code" value={q} onChange={(e) => setQ(e.target.value)} />
            {q.trim().length >= 2 && found.length > 0 && (
                <div className="hub-results">
                    {found.map((u) => (
                        <div className="hub-result" key={u.id}>
                            <span><b>{u.full_name}</b> · {u.email} · {u.employee_code}</span>
                            <button className="hub-btn red" disabled={ids.has(u.id)} onClick={() => change(u.id, true)}>{ids.has(u.id) ? "Already" : "Make super admin"}</button>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
