// Product tree: folders on the left (admin can add / rename / delete empty ones), drawings on the right.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiError } from "../apiClient";
import { dc, type DrawingRow, type Folder, type Page } from "../api";
import { useDc } from "../DrawingLayout";
import { btn, btnDanger, btnPrimary, btnSm, card, Empty, ErrorLine, fmtDate, input, nf, Pager, Pill, revCell, td, th, useDebounced, useFolderTree } from "../ui";

export default function Tree() {
  const nav = useNavigate();
  const { isAdmin } = useDc();
  const [folders, setFolders] = useState<Folder[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [openIds, setOpenIds] = useState<Set<string>>(new Set());
  const [edit, setEdit] = useState<null | { mode: "new" | "rename"; parent: string | null; name: string }>(null);
  const [del, setDel] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  // Cut / paste (14 Dec 2026): one drawing or one folder at a time, moved for real (no copies - names are unique).
  const [clip, setClip] = useState<null | { kind: "drawing" | "folder"; id: string; name: string; from: string }>(null);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const [sub, setSub] = useState(true);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<DrawingRow> | null>(null);
  const dq = useDebounced(q);
  const t = useFolderTree(folders);

  // Opened from a breadcrumb (/tree?folder=<id>): select that folder once the folders are loaded.
  const [params, setParams] = useSearchParams();
  const want = params.get("folder");
  useEffect(() => {
    if (!want || !folders.length) return;
    if (t.byId.has(want)) pick(want);
    setParams({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [want, folders.length]);

  const loadFolders = useCallback(() => dc.folders().then(setFolders).catch((e) => setErr(apiError(e))), []);
  useEffect(() => { loadFolders(); }, [loadFolders]);
  useEffect(() => { setPage(1); }, [sel, dq, status, sub]);
  useEffect(() => {
    if (!sel) { setData(null); return; }
    dc.search({ folder_id: sel, include_sub: sub, q: dq, status, sort: "drawing_no", dir: "asc", page, size: 25 })
      .then(setData).catch((e) => setErr(apiError(e)));
  }, [sel, dq, status, sub, page]);

  const mainRef = useRef<HTMLDivElement>(null);
  function pick(id: string) {
    setSel(id); setEdit(null); setDel(false); setErr("");
    // Small screens: the folder list sits above the drawings - jump down to them.
    if (window.innerWidth < 1024) setTimeout(() => mainRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    setOpenIds((s) => { const n = new Set(s); t.path(id).forEach((f) => n.add(f.id)); return n; });
  }
  function toggle(id: string) { setOpenIds((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; }); }

  async function saveFolder() {
    if (!edit) return;
    try {
      if (edit.mode === "new") await dc.createFolder(edit.name, edit.parent);
      else if (sel) await dc.renameFolder(sel, edit.name);
      setEdit(null); await loadFolders();
    } catch (e) { setErr(apiError(e, "Could not save the folder.")); }
  }
  async function deleteFolder() {
    if (!sel) return;
    try { const parent = t.byId.get(sel)?.parent_id ?? null; await dc.deleteFolder(sel); setDel(false); setSel(parent); await loadFolders(); }
    catch (e) { setErr(apiError(e, "Could not delete the folder.")); setDel(false); }
  }

  function cutFolder(f: Folder) {
    setClip({ kind: "folder", id: f.id, name: f.name, from: t.path(f.id).slice(0, -1).map((x) => x.name).join(" › ") || "Top level" });
    setMsg(""); setErr("");
  }
  function cutDrawing(d: DrawingRow) {
    setClip({ kind: "drawing", id: d.id, name: d.drawing_no, from: d.folder_path });
    setMsg(""); setErr("");
  }
  // Why pasting into `target` is not possible (null = fine). target null = top level (folders only).
  function pasteBlock(target: string | null): string | null {
    if (!clip) return "Nothing cut";
    if (clip.kind === "drawing") {
      if (!target) return "Choose a folder";
      const d = data?.items.find((x) => x.id === clip.id);
      if (d && d.folder_id === target) return "It is already in this folder";
      return null;
    }
    const f = t.byId.get(clip.id);
    if (!f) return "Folder not found";
    if ((f.parent_id ?? null) === target) return "It is already here";
    if (target && t.path(target).some((x) => x.id === clip.id)) return "A folder cannot go inside itself";
    return null;
  }
  async function paste(target: string | null) {
    if (!clip || busy) return;
    const why = pasteBlock(target);
    if (why) { setErr(why); return; }
    setBusy(true); setErr(""); setMsg("");
    const where = target ? t.path(target).map((x) => x.name).join(" › ") : "the top level";
    try {
      if (clip.kind === "drawing") await dc.moveDrawing(clip.id, target as string);
      else await dc.moveFolder(clip.id, target);
      setMsg(`Moved “${clip.name}” to ${where}.`);
      setClip(null);
      await loadFolders();
      if (target) { setOpenIds((s) => { const n = new Set(s); t.path(target).forEach((x) => n.add(x.id)); n.add(target); return n; }); }
      if (sel) dc.search({ folder_id: sel, include_sub: sub, q: dq, status, sort: "drawing_no", dir: "asc", page, size: 25 }).then(setData).catch(() => {});
    } catch (e) { setErr(apiError(e, "Could not move it.")); }
    finally { setBusy(false); }
  }
  // Ctrl+X cuts the open folder (or the focused drawing row), Ctrl+V pastes into the open folder, Esc cancels.
  useEffect(() => {
    if (!isAdmin) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable)) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === "x") {
        const rowId = el?.closest?.("tr[data-id]")?.getAttribute("data-id");
        const row = rowId ? data?.items.find((x) => x.id === rowId) : undefined;
        if (row) { e.preventDefault(); cutDrawing(row); }
        else if (sel && t.byId.get(sel)) { e.preventDefault(); cutFolder(t.byId.get(sel)!); }
      } else if ((e.ctrlKey || e.metaKey) && k === "v" && clip && sel) { e.preventDefault(); paste(sel); }
      else if (k === "escape" && clip) setClip(null);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const node = (f: Folder) => {
    const kids = t.kids.get(f.id) ?? [];
    const open = openIds.has(f.id);
    return (
      <div key={f.id}>
        <div className={`flex items-center rounded-md ${sel === f.id ? "bg-brand-50 text-brand-700" : "hover:bg-page"} ${clip?.kind === "folder" && clip.id === f.id ? "opacity-50 outline-1 outline-dashed outline-brand-300" : ""}`}>
          <button onClick={() => toggle(f.id)} className={`grid h-7 w-6 place-items-center text-ink-400 ${kids.length ? "" : "invisible"}`} aria-label={open ? "Collapse" : "Expand"}>
            <span style={{ transform: `rotate(${open ? 90 : 0}deg)` }} className="inline-block transition-transform">›</span>
          </button>
          <button onClick={() => pick(f.id)} className="flex flex-1 items-center justify-between gap-2 py-1.5 pr-2 text-left text-[13px] font-semibold">
            <span className="truncate">📁 {f.name}</span><span className="text-[11px] font-normal text-ink-400">{nf(t.total.get(f.id) ?? 0)}</span>
          </button>
        </div>
        {open && kids.length > 0 && <div className="ml-4 border-l border-divider pl-1">{kids.map(node)}</div>}
      </div>
    );
  };

  const cur = sel ? t.byId.get(sel) : undefined;
  const children = sel ? t.kids.get(sel) ?? [] : [];

  return (
    <div className="tr-grid">
      <style>{CSS}</style>
      <div className={`${card} tr-side`}>
        <div className="flex items-center justify-between border-b border-divider px-4 py-3">
          <span className="text-[13px] font-bold text-ink-900">NIBL Drawings</span>
          {isAdmin && <button className={btnSm} onClick={() => { setEdit({ mode: "new", parent: null, name: "" }); setDel(false); }}>+ Top folder</button>}
        </div>
        <div className="tr-tree overflow-y-auto p-2">{(t.kids.get(null) ?? []).map(node)}</div>
      </div>

      <div ref={mainRef} className={`${card} tr-main`} style={{ scrollMarginTop: 80 }}>
        <div className="tr-head border-b border-divider px-4 py-3">
          <div style={{ minWidth: 0 }}>
            <div className="text-[11px] text-ink-400">{cur ? t.path(cur.id).slice(0, -1).map((f) => f.name).join(" › ") || "Top level" : ""}</div>
            <div className="text-[18px] font-bold text-ink-900">{cur ? cur.name : "Select a folder"} {cur && <span className="text-[12px] font-normal text-ink-400">{nf(t.total.get(cur.id) ?? 0)} {(t.total.get(cur.id) ?? 0) === 1 ? "drawing" : "drawings"}</span>}</div>
          </div>
          {isAdmin && cur && (
            <div className="tr-actions">
              <button className={btnSm} onClick={() => { setEdit({ mode: "new", parent: cur.id, name: "" }); setDel(false); }}>+ Subfolder</button>
              <button className={btnSm} onClick={() => { setEdit({ mode: "rename", parent: cur.parent_id, name: cur.name }); setDel(false); }}>Rename</button>
              <button className={btnSm} onClick={() => cutFolder(cur)} title="Cut this folder (Ctrl+X), then open the new place and Paste (Ctrl+V)">✂ Cut</button>
              <button className={btnSm} onClick={() => { setDel(true); setEdit(null); }}>Delete</button>
              <button className={btnPrimary} onClick={() => nav(`/upload?folder=${cur.id}`)}>Upload drawing here</button>
            </div>
          )}
        </div>
        <div className="px-4 pt-3"><ErrorLine>{err}</ErrorLine></div>
        {msg && <div className="mx-4 mb-2 rounded-lg border border-ok/25 bg-ok-bg px-3 py-2 text-[13px] font-semibold text-ok">{msg}</div>}
        {isAdmin && clip && (() => {
          const why = pasteBlock(sel);
          return (
            <div className="dc-pop mx-4 mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-brand-300 bg-brand-50 px-3 py-2.5 text-[13px]">
              <span className="text-[16px]" aria-hidden>✂</span>
              <span className="min-w-0 flex-1">
                <b className="text-ink-900">{clip.kind === "folder" ? "Folder" : "Drawing"} “{clip.name}”</b> <span className="text-ink-500">is cut (from {clip.from}).</span>
                <span className="block text-[12px] text-ink-500">Open the folder where it should go, then press <b>Paste here</b> or Ctrl+V. Esc cancels. Nothing moves until you paste.</span>
              </span>
              <button className={btnPrimary} disabled={busy || !!why} title={why ?? ""} onClick={() => paste(sel)}>
                {busy ? "Moving…" : cur ? `Paste into “${cur.name}”` : "Paste here"}
              </button>
              {clip.kind === "folder" && <button className={btn} disabled={busy || !!pasteBlock(null)} title={pasteBlock(null) ?? ""} onClick={() => paste(null)}>Paste at top level</button>}
              <button className={btn} disabled={busy} onClick={() => setClip(null)}>Cancel</button>
            </div>
          );
        })()}
        {edit && (
          <div className="mx-4 mb-3 rounded-lg border border-line bg-page p-3">
            <p className="mb-2 text-[13px] font-semibold text-ink-900">{edit.mode === "new" ? `New folder ${edit.parent ? `inside ${t.path(edit.parent).map((f) => f.name).join(" › ")}` : "at the top level"}` : `Rename “${cur?.name}”`}</p>
            <div className="flex flex-wrap gap-2">
              <input autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} onKeyDown={(e) => e.key === "Enter" && saveFolder()} maxLength={60} placeholder="e.g. 22330 or Tapered Roller" className={`${input} flex-1`} />
              <button className={btnPrimary} onClick={saveFolder}>{edit.mode === "new" ? "Create folder" : "Save name"}</button>
              <button className={btn} onClick={() => setEdit(null)}>Cancel</button>
            </div>
          </div>
        )}
        {del && cur && (
          <div className="mx-4 mb-3 rounded-lg border border-danger/25 bg-danger-bg p-3 text-[13px] text-danger">
            <b>Delete folder “{cur.name}”?</b> Only empty folders can be deleted. This is recorded in the audit history.
            <div className="mt-2 flex gap-2"><button className={btnDanger} onClick={deleteFolder}>Delete folder</button><button className={btn} onClick={() => setDel(false)}>Cancel</button></div>
          </div>
        )}
        {!cur ? (
          <Empty title="Pick a folder on the left">Open GBD, NBD or Outsourced and choose a folder. To find a known drawing, use search on the Drawings page.</Empty>
        ) : (
          <>
            {children.length > 0 && (
              <div className="tr-chips border-b border-divider px-4 pb-4">
                {children.map((k) => (
                  <button key={k.id} onClick={() => pick(k.id)} className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-2.5 text-left text-[13px] font-semibold hover:border-brand-200 hover:bg-brand-50">
                    <span className="truncate">📁 {k.name}</span><span className="text-[11px] font-normal text-ink-400">{nf(t.total.get(k.id) ?? 0)}</span>
                  </button>
                ))}
              </div>
            )}
            <div className="tr-filters px-4 py-3">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by drawing name" className={`${input} tr-search`} />
              <div className="tr-pills">
              {["all", "approved", "under_review", "denied"].map((k) => (
                <button key={k} onClick={() => setStatus(k)} className={`rounded-full border px-3 py-1 text-[12px] font-semibold ${status === k ? "border-brand-600 bg-brand-600 text-white" : "border-line bg-white text-ink-700"}`}>{k === "all" ? "All" : k === "under_review" ? "Under review" : k === "approved" ? "Released" : k[0].toUpperCase() + k.slice(1)}</button>
              ))}
              </div>
              {children.length > 0 && <label className="tr-sub text-[12px] text-ink-700"><input type="checkbox" checked={sub} onChange={(e) => setSub(e.target.checked)} /> Include subfolders</label>}
            </div>
            <div className="overflow-x-auto">
              <table className="tr-table">
                <thead className="border-y border-line bg-brand-50/60"><tr><th className={th}>Drawing</th><th className={th}>Drawing no.</th>{sub && <th className={`${th} tr-c-folder`}>Folder</th>}<th className={th}>Rev</th><th className={th}>Status</th><th className={`${th} tr-c-upd`}>Updated</th>{isAdmin && <th className={th}><span className="sr-only">Cut</span></th>}</tr></thead>
                <tbody className="divide-y divide-divider">
                  {data?.items.map((d) => (
                    <tr key={d.id} data-id={d.id} tabIndex={0} onClick={() => nav(`/view/${d.id}`)} onKeyDown={(e) => { if (e.key === "Enter") nav(`/view/${d.id}`); }}
                      className={`cursor-pointer hover:bg-hover focus:bg-brand-50/60 focus:outline-none ${clip?.kind === "drawing" && clip.id === d.id ? "opacity-50" : ""}`}>
                      <td className={`${td} tr-name font-semibold leading-snug text-ink-900 [overflow-wrap:anywhere]`}>{d.drawing_no}</td><td className={`${td} whitespace-nowrap font-mono text-[12.5px]`}>{d.drawing_number || <span className="text-ink-300">—</span>}</td>
                      {sub && <td className={`${td} tr-c-folder whitespace-nowrap text-ink-400`}>{d.folder_path.split(" › ").slice(-1)[0]}</td>}
                      <td className={`${td} whitespace-nowrap font-mono`}>{revCell(d.rev_label)}</td><td className={`${td} whitespace-nowrap`}><Pill s={d.status} /></td><td className={`${td} tr-c-upd whitespace-nowrap`}>{fmtDate(d.updated_at)}</td>
                      {isAdmin && <td className={`${td} whitespace-nowrap text-right`}><button className={btnSm} title="Cut this drawing (or focus the row and press Ctrl+X)" onClick={(e) => { e.stopPropagation(); cutDrawing(d); }}>✂ Cut</button></td>}
                    </tr>
                  ))}
                </tbody>
              </table>
              {data && data.items.length === 0 && <Empty title="No drawings here">{dq || status !== "all" ? "No drawings match the filter." : "This folder has no drawings yet."}</Empty>}
            </div>
            {data && data.total > 25 && <Pager page={page} size={25} total={data.total} onPage={setPage} />}
          </>
        )}
      </div>
    </div>
  );
}

// Layout in plain CSS (works however the screens were built). Breakpoints:
//   >= 1400 px  folder tree 300 px | drawings      1024-1399  tree 250 px | drawings
//   <  1024 px  tree on top (short, scrolls) and drawings below; less important columns hide on small screens.
const CSS = `
.tr-grid{display:grid;gap:20px;grid-template-columns:minmax(0,1fr);align-items:start}
@media (min-width:1024px){.tr-grid{grid-template-columns:250px minmax(0,1fr)}}
@media (min-width:1400px){.tr-grid{grid-template-columns:300px minmax(0,1fr)}}
.tr-main{min-width:0}
.tr-tree{max-height:70vh}
@media (max-width:1023px){.tr-tree{max-height:34vh}}
.tr-head{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:12px}
.tr-actions{display:flex;flex-wrap:wrap;gap:6px}
.tr-chips{display:grid;gap:8px;grid-template-columns:repeat(auto-fill,minmax(130px,1fr))}
.tr-filters{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px}
.tr-search{flex:1 1 220px;max-width:380px;min-width:0}
.tr-pills{display:flex;gap:6px;overflow-x:auto;max-width:100%;padding-bottom:2px}
.tr-pills>button{white-space:nowrap;flex:0 0 auto}
.tr-sub{display:flex;align-items:center;gap:8px;margin-left:auto;white-space:nowrap}
.tr-table{width:100%;border-collapse:collapse}
.tr-name{overflow-wrap:anywhere;word-break:break-word;min-width:180px}
@media (max-width:1180px){.tr-c-upd{display:none}}
@media (max-width:640px){.tr-c-folder{display:none}.tr-sub{margin-left:0}.tr-actions>button{flex:1 1 auto}}
`;
