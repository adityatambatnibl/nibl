// Revise a drawing: the admin picks the new PDF and who gets the mail. The revision number
// counts on by itself; the new revision is released at once.
import { useEffect, useState } from "react";
import { Modal, ModalError } from "./components/Modal";
import { apiError } from "./apiClient";
import { dc, type DcUser, type Detail } from "./api";
import { btn, btnPrimary, input, Pill, REV_CHOICES, revText, ReviewerPicker, todayIso } from "./ui";
import MailPreviewModal from "./MailPreviewModal";

// Same rule as the server: A, B ... Z, AA, AB; an old numeric label n continues as letter n+1.
function letters(n: number) {
  let out = "";
  while (n > 0) { const r = (n - 1) % 26; out = String.fromCharCode(65 + r) + out; n = Math.floor((n - 1) / 26); }
  return out || "A";
}
function nextLabel(cur: string) {
  if (/^\d+$/.test(cur)) return letters(Number(cur) + 1);
  if (/^[A-Z]{1,3}$/i.test(cur)) return letters([...cur.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) + 1);
  return "";
}

export default function ReviseModal({ drawingId, onClose, onDone }: { drawingId: string; onClose: () => void; onDone: () => void }) {
  const [det, setDet] = useState<Detail | null>(null);
  const [users, setUsers] = useState<DcUser[]>([]);
  const [ids, setIds] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [rev, setRev] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(false);
  const [nameOk, setNameOk] = useState(false);
  const [revDate, setRevDate] = useState(todayIso());

  useEffect(() => {
    Promise.all([dc.detail(drawingId), dc.users(), dc.emailList()])
      .then(([d, u, list]) => {
        setDet(d); setUsers(u.filter((x) => x.is_active)); setIds(list.map((x) => x.id));
        // Pre-select the next letter; if this drawing already used it, the first unused one after it.
        const usedNow = new Set(d.revisions.map((r) => (r.rev_label || "0").toUpperCase()));
        const nxt = nextLabel(d.drawing.rev_label);
        const start = Math.max(0, REV_CHOICES.indexOf(nxt));
        const free = [...REV_CHOICES.slice(start), ...REV_CHOICES.slice(0, start)].find((r) => !usedNow.has(r));
        setRev(REV_CHOICES.includes(nxt) ? (free ?? nxt) : nxt);
      })
      .catch((e) => setErr(apiError(e, "Could not load the drawing.")));
  }, [drawingId]);

  const denies = det?.shown?.reviews?.filter((r) => r.decision === "denied") ?? [];
  // Any of Nil, A ... Z can be chosen; the next letter is pre-selected; letters this drawing already used are greyed out.
  const used = new Set((det?.revisions ?? []).map((r) => (r.rev_label || "0").toUpperCase()));
  const choices = rev && !REV_CHOICES.includes(rev) ? [...REV_CHOICES, rev] : REV_CHOICES;   // after Z: AA ...
  const later = choices;
  // Same rule as the server: the drawing's name is the PDF file name (without .pdf).
  const fileBase = file ? file.name.replace(/^.*[\\/]/, "").replace(/\.pdf$/i, "").replace(/\s+/g, " ").trim() : "";
  const nameDiffers = !!(file && det && fileBase.toLowerCase() !== det.drawing.drawing_no.toLowerCase());

  async function send() {
    setErr("");
    if (!file) return setErr("Choose the revised PDF.");
    if (!file.name.toLowerCase().endsWith(".pdf")) return setErr("Only controlled PDF copies can be uploaded.");
    if (!ids.length) return setErr("Choose at least one person to confirm the drawing.");
    if (used.has(rev)) return setErr(`${revText(rev)} is already used for this drawing. Choose another revision.`);
    if (!revDate) return setErr("Enter the revision date.");
    if (revDate > todayIso()) return setErr("The revision date cannot be in the future.");
    if (nameDiffers && !nameOk) return setErr(`The file name does not match ${det?.drawing.drawing_no}. Tick the confirmation if this really is its new revision.`);
    const f = new FormData();
    f.append("file", file); f.append("reviewer_ids", ids.join(","));
    if (nameDiffers && nameOk) f.append("confirm_name", "true");
    if (later.length) f.append("rev_label", rev);
    f.append("rev_date", revDate);
    setBusy(true);
    try { await dc.revise(drawingId, f); onDone(); }
    catch (e) { setErr(apiError(e, "Upload failed.")); }
    finally { setBusy(false); }
  }

  return (
    <Modal title={det ? `Revise ${det.drawing.drawing_no}` : "Revise drawing"} subtitle={det ? `${revText(det.drawing.rev_label)} → Rev ${rev || "?"}` : undefined} onClose={preview ? () => {} : onClose} width="max-w-2xl">
      {det && (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-[13px] text-ink-700">
            <Pill s={det.drawing.status} /><span className="text-ink-400">{det.drawing.folder_path}</span>
          </div>
          {denies.length > 0 && (
            <div className="rounded-lg border border-danger/25 bg-danger-bg px-3 py-2 text-[13px] text-danger">
              {denies.map((r) => <div key={r.user_id}><b>To fix — denied by {r.user_name}:</b> {r.reason}</div>)}
            </div>
          )}
          <label className="block text-[12px] font-semibold text-ink-700">Revised PDF (controlled copy)
            <input type="file" accept=".pdf,application/pdf" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setNameOk(false); }} className={`${input} mt-1`} />
          </label>
          {nameDiffers && (
            <div className="rounded-lg border border-danger/25 bg-danger-bg px-3 py-2 text-[13px] text-danger">
              <div><b>Check the file:</b> "{file?.name}" does not match drawing <b>{det?.drawing.drawing_no}</b>. Picking the wrong PDF would replace this drawing for everyone.</div>
              <label className="mt-2 flex items-center gap-2 font-semibold">
                <input type="checkbox" checked={nameOk} onChange={(e) => setNameOk(e.target.checked)} />
                Yes, this file is the new revision of {det?.drawing.drawing_no}
              </label>
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-[12px] font-semibold text-ink-700">New revision <span className="text-danger">*</span>
              {later.length ? (
                <select value={rev} onChange={(e) => setRev(e.target.value)} className={`${input} mt-1`}>
                  {later.map((r) => <option key={r} value={r} disabled={used.has(r)}>{r === "0" ? "Nil" : r}{used.has(r) ? " (already used)" : ""}</option>)}
                </select>
              ) : <div className={`${input} mt-1 font-mono`}>{rev || "?"} <span className="font-sans text-[11px] text-ink-400">(after Z it counts on automatically)</span></div>}
            </label>
            <label className="block text-[12px] font-semibold text-ink-700">Revision date <span className="text-danger">*</span>
              <input type="date" value={revDate} max={todayIso()} onChange={(e) => setRevDate(e.target.value)} className={`${input} mt-1`} />
            </label>
          </div>
          <div>
            <p className="mb-1 text-[12px] font-semibold text-ink-700">Mail for confirmation to <b>{ids.length}</b> person{ids.length === 1 ? "" : "s"}</p>
            <ReviewerPicker all={users} selected={ids} onChange={setIds} />
          </div>
          <div className="rounded-lg border border-alert/25 bg-alert-bg px-3 py-2 text-[12px] text-alert">
            {revText(det.drawing.rev_label)} will be <b>locked</b> — kept, visible to the drawing admin only. Users see only the new revision.
          </div>
        </div>
      )}
      <ModalError>{err}</ModalError>
      <div className="mt-5 flex justify-end gap-2">
        <button className={btn} onClick={onClose}>Cancel</button>
        <button className={btn} disabled={!det || !ids.length} onClick={() => setPreview(true)} title="See the mail and who gets it">Preview mail</button>
        <button className={btnPrimary} disabled={!det || busy} onClick={send}>{busy ? "Uploading…" : `Send Rev ${rev || ""} for confirmation`}</button>
      </div>
      {preview && <MailPreviewModal fileName={file?.name ?? ""} drawingId={drawingId} reviewerIds={ids} revLabel={rev} revDate={revDate} onClose={() => setPreview(false)} />}
    </Modal>
  );
}
