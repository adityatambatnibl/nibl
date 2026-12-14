// Small shared pieces for Drawing Control screens (NPD look: Tailwind + brand tokens).
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { DcUser, DStatus, Folder } from "./api";

export const nf = (n: number) => n.toLocaleString("en-IN");

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// Revision "Nil" (stored as "0") = a drawing issued without a revision letter; then A, B ... Z.
export const isOriginal = (label?: string | null) => !label || label === "0";
/** "Rev Nil" or "Rev A" - for sentences, titles and drop-downs. */
export const revText = (label?: string | null) => (isOriginal(label) ? "Rev Nil" : `Rev ${label}`);
/** Short form for the "Rev" column of tables: "Nil" or "A". */
export const revCell = (label?: string | null) => (isOriginal(label) ? "Nil" : label);
/** Choices offered on upload / revise: Nil, A ... Z. */
export const REV_CHOICES = ["0", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
/** Order of a label: Nil 0, A 1 ... Z 26, AA 27; old numeric labels keep their number. */
export function revValue(label?: string | null) {
  if (isOriginal(label)) return 0;
  const l = String(label).trim().toUpperCase();
  if (/^\d+$/.test(l)) return Number(l);
  if (/^[A-Z]{1,3}$/.test(l)) return [...l].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
  return 0;
}
/** Today as yyyy-mm-dd in the computer's own time zone (for <input type="date">). */
export function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function fmtDate(v?: string | null, time = false) {
  if (!v) return "—";
  const d = new Date(v);
  if (isNaN(d.getTime())) return "—";
  const s = `${String(d.getDate()).padStart(2, "0")}-${MON[d.getMonth()]}-${d.getFullYear()}`;
  return time ? `${s} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` : s;
}

const PILL: Record<string, [string, string]> = {
  deleted: ["Deleted", "bg-page text-ink-500 border-line line-through"],
  under_review: ["Under review", "bg-info-bg text-info border-info/25"],
  approved: ["Released", "bg-ok-bg text-ok border-ok/25"],
  denied: ["Denied", "bg-danger-bg text-danger border-danger/25"],
  locked: ["Locked", "bg-page text-ink-500 border-line"],
  pending: ["Pending", "bg-alert-bg text-alert border-alert/25"],
  confirmed: ["Confirmed", "bg-ok-bg text-ok border-ok/25"],
  cancelled: ["Not needed", "bg-page text-ink-400 border-line"],
};
export function Pill({ s }: { s: DStatus | string }) {
  const [label, cls] = PILL[s] ?? [s, "bg-page text-ink-500 border-line"];
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${cls}`}>{label}</span>;
}

export const btn = "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-white px-3 py-2 text-[12px] font-semibold text-ink-700 transition-colors hover:border-brand-200 hover:bg-brand-50 hover:text-brand-600 disabled:cursor-not-allowed disabled:opacity-50";
export const btnSm = "inline-flex items-center justify-center rounded-md border border-line bg-white px-2.5 py-1 text-[12px] font-semibold text-ink-700 transition-colors hover:border-brand-200 hover:bg-brand-50 hover:text-brand-600 disabled:opacity-50";
export const btnPrimary = "inline-flex items-center justify-center gap-1.5 rounded-lg bg-gradient-to-b from-brand-500 to-brand-700 px-3.5 py-2 text-[12px] font-semibold text-white shadow-sm transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50";
export const btnPrimarySm = "inline-flex items-center justify-center rounded-md bg-brand-600 px-2.5 py-1 text-[12px] font-semibold text-white hover:bg-brand-700 disabled:opacity-50";
export const btnDanger = "inline-flex items-center justify-center gap-1.5 rounded-lg border border-danger/30 bg-white px-3 py-2 text-[12px] font-semibold text-danger hover:bg-danger-bg disabled:opacity-50";
export const field = "rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink-900 outline-none focus:border-brand-300 focus:ring-2 focus:ring-brand-100";
export const input = `${field} w-full`;
export const card = "rounded-xl border border-line bg-white shadow-card";
export const th = "whitespace-nowrap px-4 py-3 text-left text-[11px] font-semibold uppercase tracking-wide text-ink-500";
export const td = "px-4 py-2.5 text-[13px] text-ink-700";

export function PageHead({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[22px] font-bold text-ink-900">{title}</h1>
        {sub && <p className="mt-1 text-sm text-ink-500">{sub}</p>}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export function ErrorLine({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{children}</div>;
}

export function Pager({ page, size, total, onPage, onSize, sizes = [10, 50, 100] }: {
  page: number; size: number; total: number; onPage: (p: number) => void; onSize?: (s: number) => void; sizes?: number[];
}) {
  const pages = Math.max(1, Math.ceil(total / size));
  const a = total ? (page - 1) * size + 1 : 0, b = Math.min(total, page * size);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-divider px-4 py-3 text-[12px] text-ink-500">
      <div className="flex items-center gap-2">
        {onSize && (
          <>
            <span>Show</span>
            <select value={size} onChange={(e) => onSize(Number(e.target.value))} className="rounded-md border border-line bg-white px-2 py-1 text-ink-900" aria-label="Rows per page">
              {sizes.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
            <span>per page ·</span>
          </>
        )}
        <span><b className="text-ink-900">{nf(a)}–{nf(b)}</b> of <b className="text-ink-900">{nf(total)}</b></span>
      </div>
      <div className="flex items-center gap-1.5">
        <button className={btnSm} disabled={page <= 1} onClick={() => onPage(1)}>First</button>
        <button className={btnSm} disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="px-2">Page {nf(page)} of {nf(pages)}</span>
        <button className={btnSm} disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
        <button className={btnSm} disabled={page >= pages} onClick={() => onPage(pages)}>Last</button>
      </div>
    </div>
  );
}

/** Debounced value - search boxes query the server 300 ms after typing stops. */
export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

/** Folder helpers built once from the flat list. */
export function useFolderTree(folders: Folder[]) {
  return useMemo(() => {
    const byId = new Map(folders.map((f) => [f.id, f]));
    const kids = new Map<string | null, Folder[]>();
    folders.forEach((f) => { const k = kids.get(f.parent_id) ?? []; k.push(f); kids.set(f.parent_id, k); });
    kids.forEach((l) => l.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })));
    const total = new Map<string, number>();
    const walk = (f: Folder): number => { let c = f.direct_count; (kids.get(f.id) ?? []).forEach((k) => (c += walk(k))); total.set(f.id, c); return c; };
    (kids.get(null) ?? []).forEach(walk);
    const path = (id: string | null) => { const out: Folder[] = []; let cur = id ? byId.get(id) : undefined; while (cur) { out.unshift(cur); cur = cur.parent_id ? byId.get(cur.parent_id) : undefined; } return out; };
    const options: { id: string; label: string; depth: number }[] = [];
    const flat = (f: Folder, depth: number) => { options.push({ id: f.id, label: f.name, depth }); (kids.get(f.id) ?? []).forEach((k) => flat(k, depth + 1)); };
    (kids.get(null) ?? []).forEach((f) => flat(f, 0));
    return { byId, kids, total, path, options };
  }, [folders]);
}

function FolderIcon({ open, active }: { open?: boolean; active?: boolean }) {
  const c = active ? "#B91C1C" : "#D99A1E";
  return open ? (
    <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden className="shrink-0"><path fill={c} d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.6l1.8 2h8.6A1.5 1.5 0 0 1 21 8.5V9H6.2a1.5 1.5 0 0 0-1.4 1L3 15.5z" opacity=".55" /><path fill={c} d="M5.3 10h16.2a.8.8 0 0 1 .76 1.05l-2.2 7A1.5 1.5 0 0 1 18.6 19H4.5A1.5 1.5 0 0 1 3 17.5l1.9-6.9A.8.8 0 0 1 5.3 10" /></svg>
  ) : (
    <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden className="shrink-0"><path fill={c} d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.6l1.8 2h8.6A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z" /></svg>
  );
}

/** Folder picker that looks like a folder tree: click to open folders, click a name to choose it, or search. */
export function FolderSelect({ folders, value, onChange, id, inline = false, disabledIds, startOpenId }: {
  folders: Folder[]; value: string; onChange: (v: string) => void; id?: string;
  /** inline: the tree is always shown (inside a dialog), no drop-down button */
  inline?: boolean;
  /** folders that cannot be chosen (e.g. the folder being moved and its subfolders) */
  disabledIds?: Set<string>;
  /** open the tree down to this folder at the start (e.g. where the item is now) */
  startOpenId?: string | null;
}) {
  const t = useFolderTree(folders);
  const [openState, setOpen] = useState(false);
  const open = inline || openState;
  const [q, setQ] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const box = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const selPath = value ? t.path(value) : [];

  useEffect(() => {
    if (!open) return;
    // Open the tree down to the chosen folder; top folders are always open.
    setExpanded((s) => { const n = new Set(s); (t.kids.get(null) ?? []).forEach((f) => n.add(f.id)); selPath.forEach((f) => n.add(f.id)); if (startOpenId) t.path(startOpenId).forEach((f) => n.add(f.id)); return n; });
    setTimeout(() => search.current?.focus(), 0);
    if (inline) return;
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // A folder WITH subfolders: choose it and open it (the panel stays open, so a subfolder can be picked next).
  // A folder without subfolders (or a search result): choose it and close.
  const choose = (fid: string, fromSearch = false) => {
    if (disabledIds?.has(fid)) return;
    onChange(fid);
    const hasKids = (t.kids.get(fid) ?? []).length > 0;
    if (hasKids && !fromSearch) { setExpanded((s) => new Set(s).add(fid)); return; }
    if (!inline) { setOpen(false); setQ(""); }
  };
  const done = () => { setOpen(false); setQ(""); };
  const toggle = (fid: string) => setExpanded((s) => { const n = new Set(s); if (n.has(fid)) n.delete(fid); else n.add(fid); return n; });
  const ql = q.trim().toLowerCase();
  const matches = ql ? folders.filter((f) => f.name.toLowerCase().includes(ql) && !disabledIds?.has(f.id)).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })).slice(0, 60) : [];

  const row = (f: Folder, depth: number): ReactNode => {
    const kids = t.kids.get(f.id) ?? [];
    const isOpen = expanded.has(f.id);
    const active = f.id === value;
    const off = !!disabledIds?.has(f.id);
    return (
      <div key={f.id}>
        <div className={`group flex items-center rounded-md pr-2 ${active ? "bg-brand-50 text-brand-700" : "hover:bg-brand-50/60"}`} style={{ paddingLeft: 6 + depth * 18 }}>
          <button type="button" onClick={() => toggle(f.id)} tabIndex={-1} aria-label={isOpen ? `Close ${f.name}` : `Open ${f.name}`}
            className={`grid h-7 w-6 shrink-0 place-items-center text-ink-400 hover:text-ink-700 ${kids.length ? "" : "invisible"}`}>
            <svg width="12" height="12" viewBox="0 0 24 24" aria-hidden className={`transition-transform ${isOpen ? "rotate-90" : ""}`}><path fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" d="m9 6 6 6-6 6" /></svg>
          </button>
          <button type="button" onClick={() => choose(f.id)} disabled={off} title={off ? "Not possible here" : undefined} className={`flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left text-[13px] ${off ? "cursor-not-allowed opacity-40" : ""}`}>
            <FolderIcon open={isOpen && kids.length > 0} active={active} />
            <span className={`truncate ${active ? "font-semibold" : "text-ink-900"}`}>{f.name}</span>
            {active && <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden className="ml-auto shrink-0 text-brand-600"><path fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" d="m5 12.5 4.5 4.5L19 7.5" /></svg>}
            {!active && <span className="ml-auto shrink-0 text-[11px] text-ink-300">{t.total.get(f.id) ?? 0}</span>}
          </button>
        </div>
        {isOpen && kids.map((k) => row(k, depth + 1))}
      </div>
    );
  };

  return (
    <div ref={box} className="relative" onKeyDown={(e) => { if (!inline && e.key === "Escape") { e.stopPropagation(); setOpen(false); } }}>
      {!inline && <button type="button" id={id} onClick={() => setOpen((o) => !o)} aria-haspopup="tree" aria-expanded={open}
        className={`${input} flex items-center gap-2 text-left ${open ? "border-brand-600 ring-2 ring-brand-600/15" : ""}`}>
        <FolderIcon active={!!value} />
        {value && selPath.length ? (
          <span className="flex min-w-0 flex-1 items-center gap-1 truncate text-[13px]">
            {selPath.slice(0, -1).map((f) => <span key={f.id} className="shrink-0 text-ink-400">{f.name} ›</span>)}
            <span className="truncate font-semibold text-ink-900">{selPath[selPath.length - 1].name}</span>
          </span>
        ) : <span className="flex-1 text-[13px] text-ink-400">Choose a folder…</span>}
        <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden className={`shrink-0 text-ink-400 transition-transform ${open ? "rotate-180" : ""}`}><path fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" d="m6 9 6 6 6-6" /></svg>
      </button>}
      {open && (
        <div className={inline ? "overflow-hidden rounded-xl border border-line bg-white" : "dc-pop absolute left-0 right-0 z-40 mt-1.5 overflow-hidden rounded-xl border border-line bg-white shadow-xl"}>
          <div className="border-b border-divider p-2">
            <input ref={search} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search folders…" className={`${input} py-1.5 text-[13px]`}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (matches[0]) choose(matches[0].id, true); } }} />
          </div>
          <div className={`${inline ? "h-[300px]" : "max-h-[320px]"} overflow-y-auto p-1.5`} role="tree">
            {ql ? (
              matches.length ? matches.map((f) => {
                const p = t.path(f.id);
                return (
                  <button type="button" key={f.id} onClick={() => choose(f.id, true)}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] ${f.id === value ? "bg-brand-50 text-brand-700" : "hover:bg-brand-50/60"}`}>
                    <FolderIcon active={f.id === value} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold text-ink-900">{f.name}</span>
                      {p.length > 1 && <span className="block truncate text-[11px] text-ink-400">{p.slice(0, -1).map((x) => x.name).join(" › ")}</span>}
                    </span>
                  </button>
                );
              }) : <div className="px-3 py-6 text-center text-[13px] text-ink-400">No folder called “{q.trim()}”</div>
            ) : (t.kids.get(null) ?? []).map((f) => row(f, 0))}
          </div>
          {!inline && value && (
            <div className="flex items-center gap-2 border-t border-divider bg-page/60 px-3 py-2">
              <span className="min-w-0 flex-1 truncate text-[12px] text-ink-500">Selected: <b className="text-ink-900">{selPath.map((f) => f.name).join(" › ")}</b></span>
              <button type="button" onClick={done} className="rounded-md bg-brand-600 px-3 py-1 text-[12px] font-semibold text-white hover:bg-brand-700">Done</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Chips of the people who must confirm, with "add a user" search. Starts from the Email List. */
export function ReviewerPicker({ all, selected, onChange }: { all: DcUser[]; selected: string[]; onChange: (ids: string[]) => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h); return () => document.removeEventListener("mousedown", h);
  }, []);
  const byId = new Map(all.map((u) => [u.id, u]));
  const chosen = selected.map((id) => byId.get(id)).filter(Boolean) as DcUser[];
  const term = q.trim().toLowerCase();
  const others = all.filter((u) => u.is_active && !selected.includes(u.id) && (!term || `${u.name} ${u.email} ${u.department ?? ""}`.toLowerCase().includes(term))).slice(0, 8);
  return (
    <div>
      <div className="flex min-h-[44px] flex-wrap gap-1.5 rounded-lg border border-line bg-page/60 p-2">
        {chosen.length === 0 && <span className="px-1 py-1 text-[12px] text-ink-400">Nobody selected yet.</span>}
        {chosen.map((u) => (
          <span key={u.id} className="inline-flex items-center gap-1.5 rounded-full border border-brand-200 bg-white py-1 pl-3 pr-1 text-[12px] font-semibold text-ink-900">
            {u.name}{u.department && <small className="font-normal text-ink-400">{u.department}</small>}
            <button type="button" aria-label={`Remove ${u.name}`} onClick={() => onChange(selected.filter((x) => x !== u.id))} className="grid h-5 w-5 place-items-center rounded-full text-ink-400 hover:bg-brand-50 hover:text-brand-600">×</button>
          </span>
        ))}
      </div>
      <div ref={box} className="relative mt-2">
        <input className={input} placeholder="Add a user manually — type a name or email" value={q} onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true); }} />
        {open && others.length > 0 && (
          <div className="absolute z-20 mt-1 max-h-64 w-full overflow-auto rounded-lg border border-line bg-white py-1 shadow-lift">
            {others.map((u) => (
              <button type="button" key={u.id} onClick={() => { onChange([...selected, u.id]); setQ(""); }} className="flex w-full items-center justify-between px-3 py-2 text-left text-[13px] hover:bg-brand-50">
                <span><b className="text-ink-900">{u.name}</b> <span className="text-ink-400">{u.email}</span></span>
                <span className="text-[11px] text-ink-400">{u.department}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-6 py-14 text-center">
      <p className="text-sm font-semibold text-ink-700">{title}</p>
      {children && <p className="mt-1 text-sm text-ink-500">{children}</p>}
    </div>
  );
}


/** A number that counts up softly (0.5 s) when it appears or changes. Plain number when animations are off. */
export function CountUp({ value, format = (n: number) => String(n) }: { value: number; format?: (n: number) => string }) {
  const [shown, setShown] = useState(value);
  const from = useRef(0);
  useEffect(() => {
    const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce || value === from.current) { setShown(value); from.current = value; return undefined; }
    const start = performance.now(), a = from.current, b = value, dur = 500;
    let raf = 0;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3);
      setShown(Math.round(a + (b - a) * e));
      if (p < 1) raf = requestAnimationFrame(step); else from.current = b;
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); from.current = b; };
  }, [value]);
  return <>{format(shown)}</>;
}
