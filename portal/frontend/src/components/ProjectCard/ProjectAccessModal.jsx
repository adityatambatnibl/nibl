import { useEffect, useState } from "react";
import "./ProjectAccessModal.css";

/**
 * Pop-up shown on the project launcher when a user cannot open a project
 * (not approved yet, rejected, inactive, or the project is unreachable).
 * Works for any project - pass its name and the message to show.
 */
export default function ProjectAccessModal({ project, message, tone = "pending", onClose, onRequest }) {
    // onRequest: only for applications whose access is given in the Admin hub (e.g. DER)
    const [state, setState] = useState({ busy: false, done: "", error: "" });
    async function ask() {
        setState({ busy: true, done: "", error: "" });
        try { const r = await onRequest(); setState({ busy: false, done: r?.message || "Request sent.", error: "" }); }
        catch (e) { setState({ busy: false, done: "", error: e.message || "Could not send the request." }); }
    }
    useEffect(() => {
        const onKey = (e) => e.key === "Escape" && onClose();
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [onClose]);

    return (
        <div className="pam-backdrop" onClick={onClose} role="presentation">
            <div
                className="pam-card"
                role="dialog"
                aria-modal="true"
                aria-labelledby="pam-title"
                onClick={(e) => e.stopPropagation()}
            >
                <div className={`pam-icon pam-icon-${tone}`}>
                    {tone === "error" ? "!" : (
                        <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2">
                            <circle cx="12" cy="12" r="9" />
                            <path d="M12 7v5l3 2" strokeLinecap="round" />
                        </svg>
                    )}
                </div>

                <h2 id="pam-title" className="pam-title">{project} access</h2>

                <p className="pam-message">{message}</p>

                {onRequest && !state.done && (
                    <button type="button" className="pam-button" onClick={ask} disabled={state.busy}>
                        {state.busy ? "Sending..." : "Request access"}
                    </button>
                )}
                {state.done && <p className="pam-hint" style={{ color: "#2a6e3a", fontWeight: 600 }}>{state.done}</p>}
                {state.error && <p className="pam-hint" style={{ color: "#c52c2c" }}>{state.error}</p>}

                {tone === "pending" && !onRequest && (
                    <p className="pam-hint">
                        You can open {project} as soon as an administrator approves your access.
                    </p>
                )}

                <button type="button" className={onRequest && !state.done ? "pam-button pam-button-light" : "pam-button"} onClick={onClose} autoFocus>
                    {onRequest && !state.done ? "Close" : "OK"}
                </button>
            </div>
        </div>
    );
}
