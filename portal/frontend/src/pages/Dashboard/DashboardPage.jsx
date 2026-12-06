// / - the application cards for the signed-in user (same look as the old OIPM workspace).
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useAuth } from "../../context/AuthContext";
import { getProjects, openProject } from "../../services/projectService";
import { requestAccess } from "../../services/adminHubService";
import Navbar from "../../components/Navbar/Navbar";
import ProjectCard from "../../components/ProjectCard/ProjectCard";
import ProjectAccessModal from "../../components/ProjectCard/ProjectAccessModal";
import BearingBackground from "../../components/Brand/BearingBackground";
import BearingSpinner from "../../components/Loading/BearingSpinner";

const TONE = { pending: "pending", missing: "pending", coming_soon: "pending", request: "pending" };

export default function DashboardPage() {
    const { token, refresh } = useAuth();
    const [projects, setProjects] = useState(null);
    const [error, setError] = useState("");
    const [popup, setPopup] = useState(null);
    const [chatUnread, setChatUnread] = useState(0);

    useEffect(() => {
        let alive = true;
        (async () => {
            try {
                const list = await getProjects(token);
                if (alive) setProjects(list);
            } catch (err) {
                if (err.status === 401) {
                    const t = await refresh();
                    if (t && alive) { setProjects(await getProjects(t)); return; }
                }
                if (alive) setError(err.message || "Could not load your applications.");
            }
        })();
        return () => { alive = false; };
    }, [token, refresh]);

    // Unread IT Support chat messages for this user (badge on the IT Support card).
    // Any failure (no IT Support account yet, app stopped) simply shows no badge.
    const hasIt = !!projects?.some((p) => p.id === "ticketing" && p.can_open);
    useEffect(() => {
        if (!hasIt || !token) return undefined;
        let alive = true;
        const load = async () => {
            try {
                const r = await fetch("/ticketing/api/tickets/chat-unread", { headers: { Authorization: `Bearer ${token}` } });
                if (!r.ok) { if (alive) setChatUnread(0); return; }
                const j = await r.json();
                if (alive) setChatUnread(Number(j.count) || 0);
            } catch { if (alive) setChatUnread(0); }
        };
        load();
        const t = setInterval(load, 30000);
        const onFocus = () => load();
        window.addEventListener("focus", onFocus);
        return () => { alive = false; clearInterval(t); window.removeEventListener("focus", onFocus); };
    }, [hasIt, token]);

    async function open(project) {
        if (!project.can_open) {
            setPopup({ project: project.name, id: project.id, canRequest: !!project.can_request,
                       message: project.message, tone: TONE[project.access] || "error" });
            return;
        }
        // A fresh token, so the application receives at least a few minutes of validity.
        const fresh = (await refresh()) || token;
        openProject(project, fresh);
    }

    const count = projects?.length || 0;

    return (
        <div className="module-page">
            <BearingBackground variant="landing" />
            <Navbar />
            <main className="module-content">
                {error && <div className="error-message" style={{ maxWidth: 640 }}>{error}</div>}
                {!projects && !error && <BearingSpinner size={64} />}
                {projects && (
                    <div className={`project-cards${count >= 3 ? " has-three" : ""}${count >= 4 ? " has-four" : ""}${count >= 5 ? " has-five" : ""}`}>
                        {projects.map((p, i) => <ProjectCard key={p.id} project={p} index={i} onOpen={open} badge={p.id === "ticketing" ? chatUnread : 0} />)}
                    </div>
                )}
                {projects && projects.length === 0 && <p>No applications are registered yet.</p>}
            </main>
            {popup && createPortal(
                <ProjectAccessModal project={popup.project} message={popup.message} tone={popup.tone} onClose={() => setPopup(null)}
                    onRequest={popup.canRequest ? () => requestAccess(token, popup.id) : undefined} />,
                document.body,
            )}
        </div>
    );
}
