// Excel-style table: ⋮ on every column = sort + list of values with tick boxes (like an Excel filter),
// a fixed Select column (and fixed first column) that never scrolls away, ticks kept while filtering / scrolling.
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

const BLANK = "(Blanks)";
const disp = (v) => (v === null || v === undefined || v === "" ? BLANK : String(v));

function FilterPop({ col, values, numeric, active, anchor, onApply, onSort, onClear, onClose }) {
    const [q, setQ] = useState("");
    const [on, setOn] = useState(() => new Set(active || values));
    const ref = useRef(null);
    useEffect(() => {
        const away = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose(); };
        setTimeout(() => document.addEventListener("mousedown", away), 0);
        return () => document.removeEventListener("mousedown", away);
    }, [onClose]);
    const shown = values.filter((v) => v.toLowerCase().includes(q.toLowerCase()));
    const allOn = shown.length > 0 && shown.every((v) => on.has(v));
    const r = anchor.getBoundingClientRect();
    const style = { left: Math.max(8, Math.min(r.right - 280, window.innerWidth - 290)), top: Math.min(r.bottom + 4, window.innerHeight - 420) };
    return createPortal(
        <div className="pop" ref={ref} style={style}>
            <div className="it" onClick={() => onSort(1)}>↑ Sort {numeric ? "smallest to largest" : "A to Z"}</div>
            <div className="it" onClick={() => onSort(-1)}>↓ Sort {numeric ? "largest to smallest" : "Z to A"}</div>
            <hr />
            <div className="it" onClick={onClear}>✕ Clear filter from “{col.label}”</div>
            <input className="inp" style={{ marginTop: 6, padding: "6px 9px" }} placeholder="Search values…" value={q} autoFocus
                onChange={(e) => setQ(e.target.value)} />
            <div className="list">
                <label><input type="checkbox" checked={allOn} onChange={() => {
                    const n = new Set(on); shown.forEach((v) => (allOn ? n.delete(v) : n.add(v))); setOn(n);
                }} /><b>(Select All)</b></label>
                {shown.map((v) => (
                    <label key={v}><input type="checkbox" checked={on.has(v)} onChange={() => {
                        const n = new Set(on); n.has(v) ? n.delete(v) : n.add(v); setOn(n);
                    }} />{v}</label>
                ))}
            </div>
            <div className="ft">
                <button className="btn primary small" onClick={() => {
                    const picked = values.filter((v) => on.has(v) && (!q || v.toLowerCase().includes(q.toLowerCase())));
                    onApply(picked.length === values.length ? null : picked);
                }}>OK</button>
                <button className="btn ghost small" onClick={onClose}>Cancel</button>
            </div>
        </div>, document.body);
}

export default function DataGrid({ columns, rows, idKey, selected, onSelect, height = 480, rowClass, emptyText = "No rows match the filters.",
                                   toolbar = null, selectable = true }) {
    const [filters, setFilters] = useState({});
    const [q, setQ] = useState("");
    const [sort, setSort] = useState(null);
    const [pop, setPop] = useState(null);       // {key, anchor}
    const numeric = useMemo(() => Object.fromEntries(columns.map((c) => [c.key, c.num ?? rows.every((r) => r[c.key] === null || r[c.key] === "" || typeof r[c.key] === "number")])), [columns, rows]);

    const passes = (r, skip) => {
        for (const [k, allowed] of Object.entries(filters)) {
            if (k === skip || !allowed) continue;
            if (!allowed.includes(disp(r[k]))) return false;
        }
        if (q) {
            const s = q.toLowerCase();
            if (!columns.some((c) => String(r[c.key] ?? "").toLowerCase().includes(s))) return false;
        }
        return true;
    };
    const visible = useMemo(() => {
        let v = rows.filter((r) => passes(r, null));
        if (sort) {
            const [k, dir] = sort;
            v = [...v].sort((a, b) => dir * (numeric[k] ? (Number(a[k]) || 0) - (Number(b[k]) || 0)
                : String(a[k] ?? "").localeCompare(String(b[k] ?? ""), undefined, { numeric: true })));
        }
        return v;
    }, [rows, filters, q, sort, numeric]);   // eslint-disable-line react-hooks/exhaustive-deps

    const ids = visible.map((r) => r[idKey]);
    const sel = selected || new Set();
    const allShown = ids.length > 0 && ids.every((i) => sel.has(i));
    const hidden = [...sel].filter((i) => !ids.includes(i)).length;
    const nFilters = Object.values(filters).filter(Boolean).length;
    const toggle = (id) => { const n = new Set(sel); n.has(id) ? n.delete(id) : n.add(id); onSelect(n); };
    const setMany = (list, on) => { const n = new Set(sel); list.forEach((i) => (on ? n.add(i) : n.delete(i))); onSelect(n); };

    const popValues = pop ? [...new Set(rows.filter((r) => passes(r, pop.key)).map((r) => disp(r[pop.key])))].sort((a, b) =>
        a === BLANK ? 1 : b === BLANK ? -1 : numeric[pop.key] ? Number(a) - Number(b) : a.localeCompare(b, undefined, { numeric: true })) : [];
    const cols = columns;

    return (
        <div>
            <div className="grid-bar">
                <input className="inp" placeholder="Search in all columns…" value={q} onChange={(e) => setQ(e.target.value)} />
                {selectable && <>
                    <button className="btn ghost small" disabled={!ids.length} onClick={() => setMany(ids, true)}>Select all {ids.length} shown</button>
                    <button className="btn ghost small" disabled={!ids.length} onClick={() => setMany(ids, false)}>Unselect shown</button>
                    <button className="btn ghost small" disabled={!sel.size} onClick={() => onSelect(new Set())}>Clear all ticks</button>
                </>}
                <button className="btn ghost small" disabled={!nFilters && !q && !sort} onClick={() => { setFilters({}); setQ(""); setSort(null); }}>Clear filters</button>
                {toolbar}
                <span className="info">Showing <b>{visible.length}</b> of {rows.length}
                    {selectable && <> · <b>{sel.size}</b> ticked{hidden ? ` · ${hidden} ticked hidden by filter` : ""}</>}
                    {nFilters ? ` · ${nFilters} column filter(s)` : ""}</span>
            </div>
            <div className="grid-wrap" style={{ maxHeight: height }}>
                <table className="grid">
                    <thead><tr>
                        {selectable && <th className="c0"><input type="checkbox" checked={allShown} onChange={() => setMany(ids, !allShown)} title="Tick / untick all shown rows" /></th>}
                        {cols.map((c, i) => (
                            <th key={c.key} className={i === 0 && selectable ? "c1" : ""} style={c.width ? { minWidth: c.width } : undefined}>
                                <div className="th">{c.label}{sort?.[0] === c.key ? (sort[1] > 0 ? " ▲" : " ▼") : ""}
                                    <span className={`menu${filters[c.key] ? " on" : ""}`} title="Filter / sort"
                                        onClick={(e) => setPop({ key: c.key, anchor: e.currentTarget })}>⋮</span></div>
                            </th>
                        ))}
                    </tr></thead>
                    <tbody>
                        {visible.map((r) => {
                            const id = r[idKey]; const on = sel.has(id);
                            return (
                                <tr key={id} className={`${on ? "sel " : ""}${rowClass ? rowClass(r) : ""}`}>
                                    {selectable && <td className="c0"><input type="checkbox" checked={on} onChange={() => toggle(id)} /></td>}
                                    {cols.map((c, i) => (
                                        <td key={c.key} className={`${i === 0 && selectable ? "c1 " : ""}${numeric[c.key] ? "num" : ""}`}>
                                            {c.render ? c.render(r) : (r[c.key] ?? "")}
                                        </td>
                                    ))}
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
                {!visible.length && <div className="empty">{emptyText}</div>}
            </div>
            {pop && <FilterPop col={cols.find((c) => c.key === pop.key)} values={popValues} numeric={numeric[pop.key]} anchor={pop.anchor}
                active={filters[pop.key]} onClose={() => setPop(null)}
                onSort={(d) => { setSort([pop.key, d]); setPop(null); }}
                onClear={() => { setFilters((f) => ({ ...f, [pop.key]: null })); setPop(null); }}
                onApply={(picked) => { setFilters((f) => ({ ...f, [pop.key]: picked })); setPop(null); }} />}
        </div>
    );
}
