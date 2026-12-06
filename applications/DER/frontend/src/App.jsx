// DER - Employee & Machine Efficiency. Who may see which page comes from the DER roles in the portal Admin hub.
import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api";
import Layout from "./components/Layout";
import UploadPage from "./pages/UploadPage";
import WorkersPage from "./pages/WorkersPage";
import ReportsPage from "./pages/ReportsPage";
import SettingsPage from "./pages/SettingsPage";

export default function App() {
    const [me, setMe] = useState(null);
    const [error, setError] = useState("");
    useEffect(() => { api("/me").then(setMe).catch((e) => setError(e.message)); }, []);

    if (error) return (
        <div className="center">
            <img src="/der/nrb-logo.jpg" alt="NRB" style={{ height: 40 }} />
            <h2 style={{ margin: 0 }}>DER – Employee &amp; Machine Efficiency</h2>
            <div className="alert err" style={{ maxWidth: 520 }}>{error}</div>
            <button className="btn" onClick={() => window.location.assign("/")}>Back to the workspace</button>
        </div>
    );
    if (!me) return <div className="center"><div className="spinner" /><span className="muted">Opening DER…</span></div>;

    const can = (...r) => r.some((x) => me.roles.includes(x));
    const home = can("uploader") ? "/upload" : can("hr") ? "/workers" : "/reports";
    return (
        <BrowserRouter basename="/der">
            <Routes>
                <Route element={<Layout me={me} />}>
                    {can("uploader") && <Route path="/upload" element={<UploadPage me={me} />} />}
                    {can("hr", "uploader") && <Route path="/workers" element={<WorkersPage me={me} />} />}
                    {can("viewer", "uploader") && <Route path="/reports" element={<ReportsPage me={me} />} />}
                    {can("admin") && <Route path="/settings" element={<SettingsPage me={me} />} />}
                    <Route path="*" element={<Navigate to={home} replace />} />
                </Route>
            </Routes>
        </BrowserRouter>
    );
}
