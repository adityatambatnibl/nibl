// Product tree: folders on the left (admin can add / rename / delete empty ones), drawings on the right.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiError } from "../apiClient";
import { dc, type DrawingRow, type Folder, type Page } from "../api";
import { useDc } from "../DrawingLayout";
import { btn, btnDanger, btnPrimary, btnSm, card, Empty, ErrorLine, FolderSelect, fmtDate, input, nf, Pager, Pill, revCell, td, th, useDebounced, useFolderTree } from "../ui";
import { Modal } from "../components/Modal";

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
  const [clip, setClip] = useState<null | { kind: "drawing" | "folder"; ids: string[]; name: string; from: string }>(null);
  const [busy, setBusy] = useState(false);
  // Easy moving (14 Dec 2026): tick drawings, "Move to…" dialog, drag & drop onto a folder, Undo.
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [moveDlg, setMoveDlg] = useState<null | { kind: "drawing" | "folder"; ids: string[]; label: string }>(null);
  const [moveTo, setMoveTo] = useState("");
  const [overId, setOverId] = useState<string | null>(null);
  const [undo, setUndo] = useState<null | { items: { kind: "drawing" | "folder"; id: string; back: string | null }[] }>(null);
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
  useEffect(() => { setPicked(new Set()); }, [sel, dq, status, sub, page]);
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

  // Several drawings in one .zip (current revision of each; every file is written to the Download Log).
  const [zipping, setZipping] = useState(false);
  async function downloadPicked() {
    if (!picked.size || zipping) return;
    setZipping(true); setErr(""); setMsg("");
    try {
      const r = await dc.downloadZip([...picked]);
      const cd = String(r.headers["content-disposition"] ?? "");
      const m = /filename\*=UTF-8''([^;]+)/i.exec(cd);
      const name = m ? decodeURIComponent(m[1]) : `Drawings_${picked.size}.zip`;
      const url = URL.createObjectURL(r.data as Blob);
      const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 3000);
      setMsg(`Downloaded ${picked.size} ${picked.size === 1 ? "drawing" : "drawings"} as ${name}.`); setUndo(null);
    } catch (e) {
      let text = "Could not download the drawings.";
      const blob = (e as { response?: { data?: Blob } })?.response?.data;
      if (blob instanceof Blob) { try { const j = JSON.parse(await blob.text()); if (typeof j.detail === "string") text = j.detail; } catch { /* keep default */ } }
      setErr(text);
    } finally { setZipping(false); }
  }
  const folderLabel = (id: string | null) => (id ? t.path(id).map((x) => x.name).join(" › ") : "the top level");
  const rowOf = (id: string) => data?.items.find((x) => x.id === id);
  // Folders a folder cannot go into: itself and everything below it.
  function blockedFor(folderId: string): Set<string> {
    const out = new Set<string>(); const walk = (id: string) => { out.add(id); (t.kids.get(id) ?? []).forEach((k) => walk(k.id)); }; walk(folderId); return out;
  }
  function cutFolder(f: Folder) {
    setClip({ kind: "folder", ids: [f.id], name: f.name, from: folderLabel(f.parent_id) }); setMsg(""); setErr("");
  }
  function cutDrawings(ids: string[]) {
    const first = rowOf(ids[0]);
    setClip({ kind: "drawing", ids, name: ids.length === 1 ? first?.drawing_no ?? "drawing" : `${ids.length} drawings`, from: first?.folder_path ?? "" });
    setMsg(""); setErr("");
  }
  // Why moving these items into `target` is not possible (null = fine). target null = top level (folders only).
  function blockReason(kind: "drawing" | "folder", ids: string[], target: string | null): string | null {
    if (!ids.length) return "Nothing chosen";
    if (kind === "drawing") {
      if (!target) return "Choose a folder";
      if (ids.every((id) => rowOf(id)?.folder_id === target)) return "Already in this folder";
      return null;
    }
    const f = t.byId.get(ids[0]);
    if (!f) return "Folder not found";
    if ((f.parent_id ?? null) === target) return "It is already here";
    if (target && blockedFor(f.id).has(target)) return "A folder cannot go inside itself";
    return null;
  }
  async function refreshList() {
    if (sel) dc.search({ folder_id: sel, include_sub: sub, q: dq, status, sort: "drawing_no", dir: "asc", page, size: 25 }).then(setData).catch(() => {});
  }
  // Moves drawings (one call each) or one folder, then offers Undo.
  async function moveItems(kind: "drawing" | "folder", ids: string[], target: string | null, label?: string) {
    const what0 = label ?? (kind === "folder" ? `folder “${t.byId.get(ids[0])?.name ?? ""}”` : ids.length === 1 ? `“${rowOf(ids[0])?.drawing_no ?? "drawing"}”` : `${ids.length} drawings`);
    const why = blockReason(kind, ids, target);
    if (why) { setErr(why); return; }
    setBusy(true); setErr(""); setMsg("");
    const done: { kind: "drawing" | "folder"; id: string; back: string | null }[] = [];
    const failed: string[] = [];
    for (const id of ids) {
      try {
        if (kind === "drawing") {
          const back = rowOf(id)?.folder_id ?? null;
          if (back === target) continue;
          await dc.moveDrawing(id, target as string); done.push({ kind, id, back });
        } else {
          const back = t.byId.get(id)?.parent_id ?? null;
          await dc.moveFolder(id, target); done.push({ kind, id, back });
        }
      } catch (e) { failed.push(apiError(e, "Could not move it.")); }
    }
    setBusy(false); setClip(null); setMoveDlg(null); setPicked(new Set());
    if (done.length) {
      const what = done.length === ids.length ? what0 : `${done.length} of ${ids.length} drawings`;
      setMsg(`Moved ${what} to ${folderLabel(target)}.`);
      setUndo({ items: done });
      if (target) setOpenIds((st) => { const n = new Set(st); t.path(target).forEach((x) => n.add(x.id)); return n; });
    }
    if (failed.length) setErr(failed.length === 1 ? failed[0] : `${failed.length} could not be moved: ${failed[0]}`);
    await loadFolders(); await refreshList();
  }
  async function undoMove() {
    if (!undo) return;
    const items = undo.items; setUndo(null);
    setBusy(true); setErr("");
    try {
      for (const it of items) {
        if (it.kind === "drawing" && it.back) await dc.moveDrawing(it.id, it.back);
        if (it.kind === "folder") await dc.moveFolder(it.id, it.back);
      }
      setMsg("Move undone - everything is back where it was.");
    } catch (e) { setErr(apiError(e, "Could not undo the move.")); }
    finally { setBusy(false); await loadFolders(); await refreshList(); }
  }
  useEffect(() => { if (!undo) return; const tm = setTimeout(() => setUndo(null), 30000); return () => clearTimeout(tm); }, [undo]);
  function paste(target: string | null) { if (clip) moveItems(clip.kind, clip.ids, target, clip.kind === "folder" ? `folder “${clip.name}”` : clip.ids.length === 1 ? `“${clip.name}”` : clip.name); }
  function openMoveDialog(kind: "drawing" | "folder", ids: string[]) {
    const label = kind === "folder" ? `folder “${t.byId.get(ids[0])?.name ?? ""}”` : ids.length === 1 ? `“${rowOf(ids[0])?.drawing_no ?? ""}”` : `${ids.length} drawings`;
    setMoveTo(""); setErr(""); setMsg(""); setMoveDlg({ kind, ids, label });
  }
  // Drag & drop: a drawing row (or all ticked rows) or a folder dropped on a folder.
  const DND = "application/x-nibl-dc";
  function dragStart(e: React.DragEvent, kind: "drawing" | "folder", id: string) {
    const ids = kind === "drawing" && picked.has(id) ? [...picked] : [id];
    const label = kind === "folder" ? `folder “${t.byId.get(id)?.name ?? ""}”` : ids.length === 1 ? `“${rowOf(id)?.drawing_no ?? "drawing"}”` : `${ids.length} drawings`;
    e.dataTransfer.setData(DND, JSON.stringify({ kind, ids, label }));
    e.dataTransfer.effectAllowed = "move";
  }
  function dropProps(target: string) {
    if (!isAdmin) return {};
    return {
      onDragOver: (e: React.DragEvent) => { if (e.dataTransfer.types.includes(DND)) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; if (overId !== target) setOverId(target); } },
      onDragLeave: () => setOverId((o) => (o === target ? null : o)),
      onDrop: (e: React.DragEvent) => {
        e.preventDefault(); setOverId(null);
        try { const p = JSON.parse(e.dataTransfer.getData(DND)); moveItems(p.kind, p.ids, target, p.label); } catch { /* not ours */ }
      },
    };
  }
  // Ctrl+X cuts the ticked / focused drawings or the open folder, Ctrl+V pastes into the open folder, Esc cancels.
  useEffect(() => {
    if (!isAdmin) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (moveDlg || (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable))) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === "x") {
        const rowId = el?.closest?.("tr[data-id]")?.getAttribute("data-id");
        if (picked.size) { e.preventDefault(); cutDrawings([...picked]); }
        else if (rowId && rowOf(rowId)) { e.preventDefault(); cutDrawings([rowId]); }
        else if (sel && t.byId.get(sel)) { e.preventDefault(); cutFolder(t.byId.get(sel)!); }
      } else if ((e.ctrlKey || e.metaKey) && k === "v" && clip && sel) { e.preventDefault(); paste(sel); }
      else if (k === "escape" && clip) { e.preventDefault(); setClip(null); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const node = (f: Folder) => {
    const kids = t.kids.get(f.id) ?? [];
    const open = openIds.has(f.id);
    return (
      <div key={f.id}>
        <div {...dropProps(f.id)} draggable={isAdmin} onDragStart={(e) => dragStart(e, "folder", f.id)} onDragEnd={() => setOverId(null)}
          className={`flex items-center rounded-md ${overId === f.id ? "bg-brand-100 ring-2 ring-brand-400" : sel === f.id ? "bg-brand-50 text-brand-700" : "hover:bg-page"} ${clip?.kind === "folder" && clip.ids[0] === f.id ? "opacity-50 outline-1 outline-dashed outline-brand-300" : ""}`}>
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
  const showFolder = sub && children.length > 0;          // the Folder column only matters when subfolders are included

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
              <button className={btnSm} onClick={() => openMoveDialog("folder", [cur.id])} title="Move this folder somewhere else (or drag it in the tree on the left)">Move to…</button>
              <button className={btnSm} onClick={() => { setDel(true); setEdit(null); }}>Delete</button>
              <button className={btnPrimary} onClick={() => nav(`/upload?folder=${cur.id}`)}>Upload drawing here</button>
            </div>
          )}
        </div>
        <div className="px-4 pt-3"><ErrorLine>{err}</ErrorLine></div>
        {msg && (
          <div className="dc-pop mx-4 mb-2 flex flex-wrap items-center gap-2 rounded-lg border border-ok/25 bg-ok-bg px-3 py-2 text-[13px] font-semibold text-ok">
            <span className="flex-1">✓ {msg}</span>
            {undo && <button className={btnSm} disabled={busy} onClick={undoMove}>↶ Undo</button>}
            <button className="px-1 text-ok/70 hover:text-ok" aria-label="Close" onClick={() => { setMsg(""); setUndo(null); }}>✕</button>
          </div>
        )}
        {isAdmin && clip && (() => {
          const why = blockReason(clip.kind, clip.ids, sel);
          return (
            <div className="dc-pop mx-4 mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-brand-300 bg-brand-50 px-3 py-2.5 text-[13px]">
              <span className="text-[16px]" aria-hidden>✂</span>
              <span className="min-w-0 flex-1">
                <b className="text-ink-900">{clip.kind === "folder" ? `Folder “${clip.name}”` : clip.ids.length === 1 ? `Drawing “${clip.name}”` : clip.name}</b> <span className="text-ink-500">is cut (from {clip.from}).</span>
                <span className="block text-[12px] text-ink-500">Open the folder where it should go, then press <b>Paste here</b> or Ctrl+V. Esc cancels. Nothing moves until you paste.</span>
              </span>
              <button className={btnPrimary} disabled={busy || !!why} title={why ?? ""} onClick={() => paste(sel)}>
                {busy ? "Moving…" : cur ? `Paste into “${cur.name}”` : "Paste here"}
              </button>
              {clip.kind === "folder" && <button className={btn} disabled={busy || !!blockReason("folder", clip.ids, null)} title={blockReason("folder", clip.ids, null) ?? ""} onClick={() => paste(null)}>Paste at top level</button>}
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
                  <button key={k.id} onClick={() => pick(k.id)} {...dropProps(k.id)} className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2.5 text-left text-[13px] font-semibold hover:border-brand-200 hover:bg-brand-50 ${overId === k.id ? "border-brand-400 bg-brand-100 ring-2 ring-brand-400" : "border-line"}`}>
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
            {picked.size > 0 && (
              <div className="dc-pop mx-4 mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-brand-200 bg-brand-50 px-3 py-2 text-[13px]">
                <b className="flex-1 text-ink-900">{picked.size} {picked.size === 1 ? "drawing" : "drawings"} selected</b>
                <button className={isAdmin ? btn : btnPrimary} disabled={zipping} onClick={downloadPicked} title="One .zip file with the current revision of each selected drawing">
                  {zipping ? "Preparing…" : <><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden><path fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" d="M12 4v11m-5-5 5 5 5-5M5 20h14" /></svg>Download{picked.size > 1 ? ` (${picked.size})` : ""}</>}
                </button>
                {isAdmin && <button className={btnPrimary} onClick={() => openMoveDialog("drawing", [...picked])}>Move to…</button>}
                <button className={btn} onClick={() => setPicked(new Set())}>Clear</button>
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="tr-table">
                <thead className="border-y border-line bg-brand-50/60"><tr>{<th className={`${th} w-8 pr-0`}><input type="checkbox" aria-label="Select all drawings on this page" className="h-4 w-4 accent-brand-600"
                  checked={!!data?.items.length && data.items.every((x) => picked.has(x.id))}
                  onChange={(e) => setPicked(e.target.checked ? new Set(data?.items.map((x) => x.id)) : new Set())} /></th>}<th className={th}>Drawing</th><th className={th}>Drawing no.</th>{showFolder && <th className={`${th} tr-c-folder`}>Folder</th>}<th className={th}>Rev</th><th className={th}>Status</th><th className={`${th} tr-c-upd`}>Updated</th>{isAdmin && <th className={th}><span className="sr-only">Move</span></th>}</tr></thead>
                <tbody className="divide-y divide-divider">
                  {data?.items.map((d) => (
                    <tr key={d.id} data-id={d.id} tabIndex={0} onClick={() => nav(`/view/${d.id}`)} onKeyDown={(e) => { if (e.key === "Enter") nav(`/view/${d.id}`); }}
                      draggable={isAdmin} onDragStart={(e) => dragStart(e, "drawing", d.id)} onDragEnd={() => setOverId(null)}
                      className={`cursor-pointer hover:bg-hover focus:bg-brand-50/60 focus:outline-none ${picked.has(d.id) ? "bg-brand-50/70" : ""} ${clip?.kind === "drawing" && clip.ids.includes(d.id) ? "opacity-50" : ""}`}>
                      {<td className={`${td} w-8 pr-0`} onClick={(e) => e.stopPropagation()}><input type="checkbox" aria-label={`Select ${d.drawing_no}`} className="h-4 w-4 accent-brand-600" checked={picked.has(d.id)}
                        onChange={(e) => setPicked((st) => { const n = new Set(st); if (e.target.checked) n.add(d.id); else n.delete(d.id); return n; })} /></td>}
                      <td className={`${td} tr-name font-semibold leading-snug text-ink-900 [overflow-wrap:anywhere]`}>{d.drawing_no}</td><td className={`${td} whitespace-nowrap font-mono text-[12.5px]`}>{d.drawing_number || <span className="text-ink-300">—</span>}</td>
                      {showFolder && <td className={`${td} tr-c-folder whitespace-nowrap text-ink-400`}>{d.folder_path.split(" › ").slice(-1)[0]}</td>}
                      <td className={`${td} whitespace-nowrap font-mono`}>{revCell(d.rev_label)}</td><td className={`${td} whitespace-nowrap`}><Pill s={d.status} /></td><td className={`${td} tr-c-upd whitespace-nowrap`}>{fmtDate(d.updated_at)}</td>
                      {isAdmin && <td className={`${td} whitespace-nowrap text-right`}><div className="flex justify-end gap-1.5">
                        <button className={btnSm} title="Move this drawing to another folder (or drag the row onto a folder on the left)" onClick={(e) => { e.stopPropagation(); openMoveDialog("drawing", [d.id]); }}>Move</button>
                      </div></td>}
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
      {moveDlg && (() => {
        const off = moveDlg.kind === "folder" ? blockedFor(moveDlg.ids[0]) : undefined;
        const why = moveTo ? blockReason(moveDlg.kind, moveDlg.ids, moveTo) : null;
        return (
          <Modal title={`Move ${moveDlg.label}`} subtitle="Choose the folder it should go into. Revisions, history and reviews move with it." onClose={() => !busy && setMoveDlg(null)} width="max-w-lg">
            <FolderSelect inline folders={folders} value={moveTo} onChange={setMoveTo} disabledIds={off} startOpenId={moveDlg.kind === "folder" ? t.byId.get(moveDlg.ids[0])?.parent_id ?? null : sel} />
            <p className="mt-2 min-h-[20px] text-[12px] text-ink-500">{moveTo ? <>Move to <b className="text-ink-900">{folderLabel(moveTo)}</b>{why && <span className="text-danger"> - {why}</span>}</> : "Click a folder above, or search for it."}</p>
            <div className="mt-3 flex flex-wrap justify-end gap-2">
              {moveDlg.kind === "folder" && <button className={btn} disabled={busy || !!blockReason("folder", moveDlg.ids, null)} onClick={() => moveItems("folder", moveDlg.ids, null, moveDlg.label)}>Move to top level</button>}
              <button className={btn} disabled={busy} onClick={() => setMoveDlg(null)}>Cancel</button>
              <button className={btnPrimary} disabled={busy || !moveTo || !!why} onClick={() => moveItems(moveDlg.kind, moveDlg.ids, moveTo, moveDlg.label)}>{busy ? "Moving…" : "Move here"}</button>
            </div>
          </Modal>
        );
      })()}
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
