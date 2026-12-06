// Header of every DER page (same look as the workspace header) + the page.
import { NavLink, Outlet } from "react-router-dom";

export default function Layout({ me }) {
    const can = (...r) => r.some((x) => me.roles.includes(x));
    const links = [
        can("uploader") && { to: "/upload", label: "DPR upload" },
        can("hr", "uploader") && { to: "/workers", label: "Worker master" },
        can("viewer", "uploader") && { to: "/reports", label: "Reports" },
        can("admin") && { to: "/settings", label: "Settings" },
    ].filter(Boolean);
    return (
        <>
            <header className="der-header">
                <div className="der-brand" onClick={() => window.location.assign("/")} title="Back to the workspace">
                    <img src="/der/nrb-logo.jpg" alt="NRB Industrial" />
                    <div className="t">DER<small>EMPLOYEE &amp; MACHINE EFFICIENCY</small></div>
                </div>
                <nav className="der-nav">{links.map((l) => <NavLink key={l.to} to={l.to}>{l.label}</NavLink>)}</nav>
                <div className="der-right">
                    <span className="der-user" title={me.role_labels.join(", ")}>Welcome <b>{me.name}</b></span>
                    <button className="btn" onClick={() => window.location.assign("/")}>Workspace</button>
                    <button className="btn" onClick={() => window.location.assign("/logout")}>Logout</button>
                </div>
            </header>
            <Outlet />
        </>
    );
}
