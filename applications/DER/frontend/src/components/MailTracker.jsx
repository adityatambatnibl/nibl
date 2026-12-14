// Mail tracker (Settings): live view of today's DPR mail check - a ticking watch from the start time to the end time,
// and the timeline of what happened (mail arrived, extracting, reports, approval, data issue -> watching again ...).
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api";

const PHASE = {
    watching: ["Watching the inbox", "amber", "No DPR mail received yet"],
    processing: ["DPR mail arrived – processing", "blue", "Extracting the files and making the reports"],
    approval: ["Reports sent for approval", "green", "DPR mail processed – waiting for the approval checklist"],
    approved: ["Approved and sent", "green", "Today's reports went to the HODs"],
    no_dpr: ["No DPR today", "red", "The end time passed without a DPR mail – 'No DPR' mail sent"],
    before: ["Not started yet", "grey", "The mail check starts at the start time"],
    after: ["Check window over", "grey", "The mail check ended for today"],
    off: ["Mail check switched off", "grey", "Switch it on below to read the DPR mails"],
};
const ICON = { watch: "◷", arrived: "✉", extract: "⇣", read: "▤", build: "⚙", rawmail: "➤", approval: "✔", decision: "☑",
    reopen: "↻", skipped: "–", datebad: "!", failed: "✖", no_dpr: "✖" };
const KIND_CLS = { arrived: "blue", extract: "blue", read: "blue", build: "blue", rawmail: "green", approval: "green", decision: "green",
    reopen: "amber", skipped: "grey", datebad: "red", failed: "red", no_dpr: "red", watch: "amber" };

const two = (n) => String(n).padStart(2, "0");
function dur(ms) {
    if (ms < 0) ms = 0;
    const s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return `${two(h)}:${two(m)}:${two(s % 60)}`;
}
const hm = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

export default function MailTracker({ reloadKey }) {
    const [st, setSt] = useState(null);
    const [now, setNow] = useState(0);
    const offset = useRef(0);
    const lineRef = useRef(null);
    const count = st?.events?.length || 0;
    useLayoutEffect(() => { if (lineRef.current) lineRef.current.scrollTop = lineRef.current.scrollHeight; }, [count]);                               // server clock - this PC's clock
    useEffect(() => {
        let alive = true;
        const load = () => api("/settings/intake").then((r) => {
            if (!alive) return;
            offset.current = new Date(r.now).getTime() - Date.now();
            setSt(r);
            setNow(Date.now() + offset.current);
        }).catch(() => {});
        load();
        const poll = setInterval(load, 5000);
        const tick = setInterval(() => setNow(Date.now() + offset.current), 1000);
        return () => { alive = false; clearInterval(poll); clearInterval(tick); };
    }, [reloadKey]);
    if (!st) return null;

    const start = new Date(st.start).getTime(), end = new Date(st.end).getTime();
    const since = new Date(st.watching_since).getTime();
    const [label, color, sub] = PHASE[st.phase] || PHASE.watching;
    const pct = Math.max(0, Math.min(100, ((now - start) / (end - start)) * 100));
    const lastCheck = st.last_check ? Math.round((now - new Date(st.last_check).getTime()) / 1000) : null;
    const senders = (st.config.senders || []).join(" / ");
    const events = st.events || [];               // oldest first: mail arrived -> extracting -> ...
    const paused = ["approval", "approved", "no_dpr", "off", "before", "after"].includes(st.phase);
    const arrivedAt = [...(st.events || [])].reverse().find((e) => e.kind === "arrived");

    return (
        <div className="panel tracker">
            <div className="panel-title"><h2>Mail tracker – today</h2>
                <span className={`tr-status ${color}`}><span className="dot" />{label}</span></div>

            <div className="tr-watch">
                <div className="tr-big">
                    {st.phase === "watching" && <><div className="l">No DPR mail from <b>{senders || "—"}</b> for</div><div className="clock">{dur(now - Math.max(since, start))}</div></>}
                    {st.phase === "processing" && <><div className="l">DPR mail arrived {arrivedAt ? `at ${hm(arrivedAt.at)}` : ""} – processing for</div><div className="clock blue">{dur(arrivedAt ? now - new Date(arrivedAt.at).getTime() : 0)}</div></>}
                    {(st.phase === "approval" || st.phase === "approved") && <><div className="l">DPR mail caught at</div><div className="clock green">{st.done_today ? hm(st.done_today.at) : "—"}</div></>}
                    {st.phase === "no_dpr" && <><div className="l">No DPR mail today</div><div className="clock red">{hm(st.end)}</div></>}
                    {st.phase === "before" && <><div className="l">Mail check starts in</div><div className="clock grey">{dur(start - now)}</div></>}
                    {(st.phase === "after" || st.phase === "off") && <><div className="l">{sub}</div><div className="clock grey">—</div></>}
                    <div className="s">{sub}</div>
                </div>
                <div className="tr-side">
                    <div><span>Window</span><b>{hm(st.start).slice(0, 5)} – {hm(st.end).slice(0, 5)}</b></div>
                    <div><span>Time left</span><b>{now < end ? dur(end - now) : "00:00:00"}</b></div>
                    <div><span>Last inbox check</span><b>{paused ? "paused" : lastCheck == null ? "—" : lastCheck <= 1 ? "just now" : `${lastCheck} s ago`}</b></div>
                    <div><span>Checks every</span><b>{st.check_every} s</b></div>
                </div>
            </div>

            <div className="tr-bar"><div className="fill" style={{ width: `${pct}%` }} /><div className="now" style={{ left: `${pct}%` }} /></div>
            <div className="tr-bar-l"><span>{hm(st.start).slice(0, 5)}</span><span>{hm(st.end).slice(0, 5)}</span></div>

            <h3 className="tr-h">Timeline</h3>
            {!events.length && <div className="muted">Nothing yet today.</div>}
            <ul className="tr-line" ref={lineRef}>
                {events.map((e, i) => (
                    <li key={i} className={e.kind === "decision" && e.text.includes("NOT OK") ? "red" : KIND_CLS[e.kind] || "grey"}>
                        <span className="ic">{ICON[e.kind] || "•"}</span>
                        <span className="t">{hm(e.at)}</span>
                        <span className="x">{e.text}</span>
                    </li>))}
            </ul>
        </div>
    );
}
