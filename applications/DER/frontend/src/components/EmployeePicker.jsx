// Search an employee by ID or name (workers + NAV employees).
import { useMemo, useRef, useState } from "react";

export default function EmployeePicker({ options, value, onChange, placeholder = "Type Employee ID or name…" }) {
    const [q, setQ] = useState("");
    const [open, setOpen] = useState(false);
    const [hl, setHl] = useState(0);
    const box = useRef(null);
    const picked = options.find((o) => o.id === value);
    const list = useMemo(() => {
        const s = q.trim().toLowerCase();
        return (s ? options.filter((o) => o.label.toLowerCase().includes(s)) : options).slice(0, 60);
    }, [q, options]);
    const choose = (o) => { onChange(o.id); setQ(""); setOpen(false); };
    return (
        <div className="picker" ref={box} onBlur={(e) => { if (!box.current.contains(e.relatedTarget)) setOpen(false); }}>
            <input className="inp" value={open ? q : (picked?.label || "")} placeholder={placeholder}
                onFocus={() => { setOpen(true); setHl(0); }} onChange={(e) => { setQ(e.target.value); setOpen(true); setHl(0); }}
                onKeyDown={(e) => {
                    if (e.key === "ArrowDown") { setHl((h) => Math.min(h + 1, list.length - 1)); e.preventDefault(); }
                    if (e.key === "ArrowUp") { setHl((h) => Math.max(h - 1, 0)); e.preventDefault(); }
                    if (e.key === "Enter" && list[hl]) { choose(list[hl]); e.preventDefault(); }
                    if (e.key === "Escape") setOpen(false);
                }} />
            {open && (
                <div className="opts">
                    {list.map((o, i) => (
                        <div key={o.id} tabIndex={-1} className={`opt${i === hl ? " hl" : ""}`} onMouseDown={(e) => { e.preventDefault(); choose(o); }}>
                            <b>{o.id}</b> – {o.name}<small>{o.kind}</small>
                        </div>
                    ))}
                    {!list.length && <div className="opt">Nobody found. Add the worker in Worker master first.</div>}
                </div>
            )}
        </div>
    );
}
