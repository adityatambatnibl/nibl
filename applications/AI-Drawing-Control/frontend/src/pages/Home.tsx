// Home: pending count → search → drawing list (10 / 50 / 100) with Open and Revise.
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiError } from "../apiClient";
import { dc, type DrawingRow, type Folder, type Page } from "../api";
import { useDc } from "../DrawingLayout";
import ReviseModal from "../ReviseModal";
import { btnPrimarySm, btnSm, card, CountUp, Empty, ErrorLine, field as fieldCls, fmtDate, input, revCell, nf, Pager, Pill, td, th, useDebounced } from "../ui";

const STATUSES = [["all", "All"], ["pending", "Needs attention"], ["under_review", "Under review"], ["denied", "Denied"], ["approved", "Released"]];

export default function Home() {
  const nav = useNavigate();
  const { isAdmin, counts, refresh } = useDc();
  const [q, setQ] = useState("");
  const field = "all";
  const [status, setStatus] = useState("all");
  const [division, setDivision] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [sort, setSort] = useState<[string, string]>(["updated", "desc"]);
  const [data, setData] = useState<Page<DrawingRow> | null>(null);
  const [tops, setTops] = useState<Folder[]>([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [revise, setRevise] = useState<string | null>(null);
  const dq = useDebounced(q);

  useEffect(() => { dc.folders().then((f) => setTops(f.filter((x) => !x.parent_id))).catch(() => {}); }, []);
  useEffect(() => { setPage(1); }, [dq, field, status, division, size, sort]);
  useEffect(() => {
    let live = true;
    setLoading(true);
    dc.search({ q: dq, field, status, folder_id: division || undefined, sort: sort[0], dir: sort[1], page, size })
      .then((r) => { if (live) { setData(r); setErr(""); } })
      .catch((e) => live && setErr(apiError(e, "Could not load drawings.")))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [dq, field, status, division, page, size, sort]);

  const tile = (key: string, n: number | undefined, label: string, color: string) => (
    <button onClick={() => setStatus(key)} aria-pressed={status === key}
      className={`dc-lift hm-tile rounded-xl border bg-white px-4 py-3 text-left transition hover:border-brand-200 ${status === key ? "border-brand-300 ring-2 ring-brand-100" : "border-line"}`}>
      <span className={`block text-[26px] font-bold leading-none ${color}`}><CountUp value={n ?? 0} format={nf} /></span>
      <span className="mt-1 block text-[12px] text-ink-500">{label}</span>
    </button>
  );
  const sortBtn = (k: string, label: string) => (
    <button onClick={() => setSort(([s, d]) => [k, s === k && d === "asc" ? "desc" : "asc"])} className="inline-flex items-center gap-1 uppercase hover:text-brand-600">
      {label}{sort[0] === k ? (sort[1] === "asc" ? " ↑" : " ↓") : ""}
    </button>
  );

  return (
    <div>
      <style>{HOME_CSS}</style>
      <div className={`mb-5 grid grid-cols-2 gap-3 ${isAdmin ? "lg:grid-cols-[1.4fr_repeat(4,1fr)]" : "lg:grid-cols-[1.4fr_repeat(3,1fr)]"}`}>
        {(() => {
          // The big tile shows what THIS person has to do: the admin - denied drawings; everyone else - drawings waiting for them.
          const hk = isAdmin ? "pending" : "mine";
          const n = isAdmin ? counts?.pending : counts?.mine;
          return (
        <button onClick={() => setStatus(hk)} aria-pressed={status === hk}
          className={`hm-hero col-span-2 rounded-xl px-5 py-4 text-left text-white shadow-card transition hover:brightness-110 lg:col-span-1 ${status === hk ? "ring-4 ring-brand-200" : ""}`}
          style={{ background: "linear-gradient(135deg,#C51818,#8F0B0B)" }}>
          <span className="block text-[10px] font-bold uppercase tracking-[1.4px] text-white/80">{isAdmin ? "Needs attention" : "Waiting for you"}</span>
          <span className="hm-hero-n mt-1 block text-[38px] font-extrabold leading-none">{nf(n ?? 0)}</span>
          <span className="mt-1 block text-[12px] text-white/85">{isAdmin ? "denied drawings waiting for your decision" : (n ?? 0) === 1 ? "drawing to confirm or deny" : "drawings to confirm or deny"}</span>
        </button>
          );
        })()}
        {tile("under_review", counts?.under_review, "Under review", "text-info")}
        {tile("denied", counts?.denied, "Denied — needs revision", "text-danger")}
        {isAdmin && tile("mine", counts?.mine, "Waiting for you", "text-alert")}
        {tile("approved", counts?.approved, "Released", "text-ok")}
      </div>

      <div className={card}>
        <div className="flex flex-wrap gap-2 border-b border-divider p-4">
          <div className="relative min-w-[260px] flex-1">
            <svg className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
            <input value={q} onChange={(e) => setQ(e.target.value)} className={`${input} pl-9`} autoComplete="off" aria-label="Search drawings"
              placeholder="Search by drawing name" />
          </div>
          <select value={division} onChange={(e) => setDivision(e.target.value)} className={fieldCls} aria-label="Division">
            <option value="">All divisions</option>
            {tops.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </div>
        <div className="flex flex-wrap gap-1.5 border-b border-divider px-4 py-2.5">
          {[...STATUSES, ...(isAdmin ? [["deleted", `Deleted${counts?.deleted ? ` (${counts.deleted})` : ""}`]] : [])].map(([k, l]) => (
            <button key={k} onClick={() => setStatus(k)} aria-pressed={status === k}
              className={`rounded-full border px-3 py-1 text-[12px] font-semibold ${status === k ? "border-brand-600 bg-brand-600 text-white" : "border-line bg-white text-ink-700 hover:border-brand-200"}`}>{l}</button>
          ))}
          {status === "mine" && <span className="rounded-full border border-alert/30 bg-alert-bg px-3 py-1 text-[12px] font-semibold text-alert">Waiting for you</span>}
        </div>
        <div className="p-4 pb-0"><ErrorLine>{err}</ErrorLine></div>
        <div className={`overflow-x-auto ${loading ? "opacity-60" : ""}`}>
          <table className="hm-table w-full min-w-[860px]">
            <thead className="border-b border-line bg-brand-50/60">
              <tr>
                <th className={th}>{sortBtn("drawing_no", "Drawing")}</th>
                <th className={th}>{sortBtn("drawing_number", "Drawing no.")}</th>
                <th className={th}>Folder</th>
                <th className={th}>Rev</th>
                <th className={th}>{sortBtn("status", "Status")}</th>
                <th className={`${th} hm-upd`}>{sortBtn("updated", "Updated")}</th>
                <th className={`${th} text-right`}>Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-divider">
              {data?.items.map((d) => (
                <tr key={d.id} tabIndex={0} title="Open this drawing"
                  onClick={(e) => { if (window.getSelection()?.toString()) return; if (e.ctrlKey || e.metaKey) window.open(`${import.meta.env.BASE_URL}view/${d.id}`, "_blank"); else nav(`/view/${d.id}`); }}
                  onKeyDown={(e) => { if (e.key === "Enter") nav(`/view/${d.id}`); }}
                  className="cursor-pointer transition-colors hover:bg-brand-50/50 focus:bg-brand-50/60 focus:outline-none">
                  <td className={`${td} min-w-[200px] max-w-[340px]`}>
                    <div className="font-semibold leading-snug text-ink-900 [overflow-wrap:anywhere]">{d.drawing_no}</div>
                    {d.awaiting_me && <span className="mt-1 inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-alert-bg px-2 py-0.5 text-[10.5px] font-semibold text-alert"><span className="h-1.5 w-1.5 rounded-full bg-alert" />Your review</span>}
                  </td>
                  <td className={`${td} whitespace-nowrap font-mono text-[12.5px]`}>{d.drawing_number || <span className="text-ink-300">—</span>}</td>
                  <td className={`${td} max-w-[200px]`} title={d.folder_path}>
                    <div className="truncate text-ink-700">{d.folder_path.split(" › ").slice(-1)[0]}</div>
                    {d.folder_path.includes(" › ") && <div className="truncate text-[11.5px] text-ink-400">{d.folder_path.split(" › ").slice(0, -1).join(" › ")}</div>}
                  </td>
                  <td className={`${td} whitespace-nowrap font-mono`}>{revCell(d.rev_label)}</td>
                  <td className={`${td} whitespace-nowrap`}><Pill s={d.status} /><div className="hm-upd-in mt-1 text-[11px] text-ink-400">{fmtDate(d.updated_at)}</div></td>
                  <td className={`${td} hm-upd whitespace-nowrap`}>{fmtDate(d.updated_at)}</td>
                  <td className={`${td} whitespace-nowrap text-right`}>
                    <div className="flex justify-end gap-1.5">
                      <button className={btnSm} onClick={(e) => { e.stopPropagation(); nav(`/view/${d.id}`); }}>Open</button>
                      {isAdmin && status !== "deleted" && <button className={btnPrimarySm} onClick={(e) => { e.stopPropagation(); setRevise(d.id); }}>Revise</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data && data.items.length === 0 && (
            <Empty title={counts?.total ? "No drawings match" : "No drawings yet"}>
              {counts?.total ? "Check the spelling, change “Search in”, or clear the filters." : isAdmin ? "Use Upload Drawing to add the first controlled PDF." : "Drawings appear here once the drawing admin uploads them."}
            </Empty>
          )}
        </div>
        {data && <Pager page={page} size={size} total={data.total} onPage={setPage} onSize={setSize} />}
      </div>

      {revise && <ReviseModal drawingId={revise} onClose={() => setRevise(null)} onDone={() => { setRevise(null); refresh(); setSort((s) => [...s] as [string, string]); }} />}
    </div>
  );
}

// Laptops with Windows display scaling (125-150 %) give the page only ~1280 x 620 px: the Updated date moves
// under the status, cells get tighter, and the count tiles get shorter so the list shows without scrolling.
const HOME_CSS = `
.hm-upd-in{display:none}
@media (max-width:1439px){.hm-upd{display:none}.hm-upd-in{display:block}.hm-table td,.hm-table th{padding-left:12px;padding-right:12px}}
@media (max-height:760px){.hm-tile{padding-top:10px;padding-bottom:10px}.hm-hero{padding-top:12px;padding-bottom:12px}.hm-hero-n{font-size:30px}}
`;
