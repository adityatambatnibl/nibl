"""
Folder upload: the drawing library folder IS the drop folder.

    applications/AI-Drawing-Control/data/drawings/
        GBD/SRB/NBD-NA-4905-02.pdf      <- drawing "NBD-NA-4905-02" in folder GBD > SRB
        _history/...                     <- every revision's own copy (the app's, do not touch)
        _deleted/...                     <- library copies of deleted drawings

You can also drop PDFs straight into data/ (or data/<product folders>/): they are moved into
the library for you (see _adopt_root_drops). Copy a PDF into a product folder (or replace one that is there) and refresh the
drawing list - it appears in Drawing Control, already APPROVED. Uploads and
revisions made on screen are written to the same place, so this folder always
shows the current revision of every drawing.

Rules (business owner, 12 Oct 2026):
  * drawing name = file name without ".pdf"; sub-folders = Product Tree
    (a PDF put directly in drawings/ is moved into drawings/Unsorted/)
  * new name                   -> new drawing, Original (no revision letter), APPROVED (no confirm / deny, no mail)
  * existing drawing, the file
    in its folder was replaced -> new revision, APPROVED; the previous one is LOCKED
  * content already known      -> nothing (e.g. the copy the app itself wrote)
  * same name in another folder, deleted drawing, not a real PDF -> skipped, written to the log
  * the audit trail records the actor as "Folder upload (automatic)"

Folders follow the disk too (Explorer is allowed):
  * a new folder (even empty) appears in the Product Tree
  * a PDF moved to another folder (it left the old one) moves the drawing in the app; a COPY of a
    PDF that is still in its old folder is skipped as a duplicate
  * a folder renamed / moved in Explorer: its PDFs relocate, the emptied old folder disappears from the app
  * deleting an EMPTY folder in Explorer does not remove it from the app - delete it there (Product Tree)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import and_, func, select, update

from database import repo
from database.connection import after_commit, db
from models.drawing import Decision, Drawing, DrawingFolder, DrawingReview, DrawingRevision, DrawingStatus
from services import audit_service, storage_service
from utils.constants import MAX_UPLOAD_BYTES

log = logging.getLogger("drawing.folder_sync")

MIN_GAP_SECONDS = 15          # at most one scan per 15 s, however many people refresh
MAX_HASH_PER_RUN = 300        # unknown / changed files read per scan; the rest next time
MAX_NEW_PER_RUN = 200

ACTOR = SimpleNamespace(id="folder-upload", name="Folder upload (automatic)")

_lock = asyncio.Lock()
_last_run = 0.0
_verified: dict[str, tuple[int, int]] = {}    # path -> (mtime_ns, size) already checked
_reported: dict[str, tuple[int, int]] = {}    # path -> (mtime_ns, size) already logged as skipped
_backfilled = False
_cache_loaded = False
_cache_saved: tuple[int, int] = (0, 0)       # sizes of _verified / _reported when last written
CACHE_NAME = ".library-scan-cache.json"     # in the data folder (outside drawings/): survives restarts
_purged = [0]                                  # deleted drawings erased by the last Sync
_emptied: set = set()                         # folders that lost drawings to a move in this run


def library_dir() -> Path | None:
    if not storage_service._use_local():
        return None
    from services.drawing_service import LIBRARY
    root = storage_service._root() / LIBRARY
    root.mkdir(parents=True, exist_ok=True)
    return root


def _cache_file() -> Path:
    return storage_service._root() / CACHE_NAME


def _load_cache() -> None:
    """Files already checked before a restart are not read again (same size + modified time = same file)."""
    global _cache_loaded, _cache_saved
    _cache_loaded = True
    try:
        raw = json.loads(_cache_file().read_text(encoding="utf-8"))
        for name, target in (("verified", _verified), ("reported", _reported)):
            for k, v in (raw.get(name) or {}).items():
                if isinstance(v, list) and len(v) == 2:
                    target.setdefault(k, (int(v[0]), int(v[1])))
    except FileNotFoundError:
        pass
    except Exception as e:  # noqa: BLE001 - a damaged cache only means files are checked again
        log.warning("drawing library: scan cache ignored (%s)", e)
    _cache_saved = (len(_verified), len(_reported))


def _save_cache() -> None:
    global _cache_saved
    state = (len(_verified), len(_reported))
    if state == _cache_saved:
        return
    try:
        f = _cache_file()
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"verified": _verified, "reported": _reported}), encoding="utf-8")
        os.replace(tmp, f)
        _cache_saved = state
    except Exception as e:  # noqa: BLE001
        log.warning("drawing library: could not save the scan cache (%s)", e)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _library_pdfs(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(("_", "."))]
        for name in filenames:
            if name.lower().endswith(".pdf") and not name.startswith(("~$", ".")):
                out.append(Path(dirpath) / name)
    out.sort(key=lambda p: str(p).lower())
    return out


async def _folder_for(names: list[str], cache: dict) -> DrawingFolder:
    parent = None
    for name in names:
        key = (parent.id if parent else None, name.lower())
        if key in cache:
            parent = cache[key]
            continue
        stmt = select(DrawingFolder).where(func.lower(DrawingFolder.name) == name.lower())
        stmt = stmt.where(DrawingFolder.parent_id.is_(None) if parent is None else DrawingFolder.parent_id == parent.id)
        folder = await repo.find_one(stmt)
        if folder is None:
            folder = DrawingFolder(name=name[:120], parent_id=parent.id if parent else None, created_by=ACTOR.name)
            await repo.add(folder)
            await audit_service.log("dc_folder_created", ACTOR, "drawing_folder", str(folder.id), name,
                                    note="Created by folder upload")
        cache[key] = folder
        parent = folder
    return parent


def _remove_later(key: str):
    async def job():
        try:
            await storage_service.delete([key])
        except Exception as e:  # noqa: BLE001
            log.warning("drawing library: old file %s not removed: %s", key, e)
    return job


class Skip(Exception):
    """A file that is not taken in - the reason is logged once."""


async def _take_in(p: Path, key: str, cache: dict) -> str:
    """Returns 'new', 'revised' or 'same'. Raises Skip(reason)."""
    from services.drawing_service import FIRST_REV, deleted_key, next_rev_unique, folder_map, history_key, library_key, now

    rel = key.split("/")[1:]                 # drop "drawings"

    # A file the app stored here before the library layout (drawings/<tree>/<name>_<rev>_<id>.pdf):
    # copy it into _history, point the revision at the copy, remove the old file after commit.
    legacy = await repo.find_one(select(DrawingRevision).where(func.lower(DrawingRevision.storage_path) == key.lower()))
    if legacy is not None:
        ld = await repo.get(Drawing, legacy.drawing_id)
        fm = await folder_map()
        hist = history_key(fm, ld, legacy.seq, legacy.rev_label)
        if storage_service.local_path(hist).exists():
            hist = hist[:-4] + f"__{str(legacy.id)[:8]}.pdf"
        await storage_service.copy_new(key, hist)
        db().info.setdefault("dc_uploaded", []).append(hist)
        legacy.storage_path = hist
        after_commit(_remove_later(key))
        return "moved"

    relocated = False
    name = _norm(p.stem)[:120]
    if not name:
        raise Skip("file name is empty")

    d = await repo.find_one(select(Drawing).where(func.lower(Drawing.drawing_no) == name.lower()))
    revived = False
    if d is not None and d.status == DrawingStatus.DELETED:
        # The PDF is back in the library folder: the folder is the truth, so the drawing comes back
        # in the folder where the PDF now is (the copy parked in _deleted is no longer needed).
        fm = await folder_map()
        gone = deleted_key(fm, d)
        target = await _folder_for([_norm(x) for x in rel[:-1]], cache) if len(rel) > 1 else None
        if target is None:
            raise Skip(f'drawing "{name}" is deleted - restore it in Drawing Control first')
        rv0 = await repo.get(DrawingRevision, d.current_revision_id) if d.current_revision_id else None
        before_folder = fm.path_str(d.folder_id)
        d.folder_id = target.id
        d.status = rv0.status if rv0 and rv0.status in DrawingStatus.ACTIVE else DrawingStatus.APPROVED
        d.updated_at = now()
        await repo.touch()
        after_commit(lambda: storage_service.delete([gone]))
        fm2 = await folder_map()
        await audit_service.log("dc_drawing_restored", ACTOR, "drawing", str(d.id), d.drawing_no,
                                before={"status": DrawingStatus.DELETED, "folder": before_folder},
                                after={"status": d.status, "folder": fm2.path_str(d.folder_id)},
                                note="The PDF was put back in the library folder (restored by sync)")
        revived = True
        relocated = True
    if d is not None and not revived:
        fm = await folder_map()
        expected = library_key(fm, d)
        if expected.lower() != key.lower():
            try:
                still_there = storage_service.local_path(expected).exists()
            except Exception:  # noqa: BLE001
                still_there = True
            if still_there:        # a copy, not a move
                raise Skip(f'a drawing named "{name}" already exists in {fm.path_str(d.folder_id)} - '
                           f"replace the file in that folder to make a new revision, or move (not copy) it")
            # The file left its old folder: the drawing was moved in Explorer - move it in the app too.
            target = await _folder_for([_norm(x) for x in rel[:-1]], cache)
            old_folder_id = d.folder_id
            d.folder_id, d.updated_at = target.id, now()
            await repo.touch()
            fm_new = await folder_map()
            await audit_service.log(
                "dc_drawing_moved", ACTOR, "drawing", str(d.id), d.drawing_no,
                before={"folder": fm.path_str(old_folder_id)}, after={"folder": fm_new.path_str(d.folder_id)},
                note="Moved in the library folder (Explorer)")
            _emptied.add(old_folder_id)
            relocated = True

    content = p.read_bytes()
    if not content:
        raise Skip("empty file")
    if len(content) > MAX_UPLOAD_BYTES:
        raise Skip(f"larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    if not content[:1024].lstrip().startswith(b"%PDF-"):
        raise Skip("not a real PDF")
    sha = hashlib.sha256(content).hexdigest()

    old = None
    if d is None:
        folder = await _folder_for([_norm(x) for x in rel[:-1]], cache)
        d = Drawing(folder_id=folder.id, drawing_no=name, item_code="", description="",
                    created_by=ACTOR.name, status=DrawingStatus.APPROVED)
        await repo.add(d)
        seq, label, kind = 1, FIRST_REV, "new"
    else:
        known = set((await db().execute(
            select(DrawingRevision.sha256).where(DrawingRevision.drawing_id == d.id)
        )).scalars().all())
        if sha in known:
            return "relocated" if relocated else "same"     # same = e.g. the library copy the app itself wrote
        old = await repo.get(DrawingRevision, d.current_revision_id) if d.current_revision_id else None
        seq, label = await next_rev_unique(d)
        kind = "revised"

    fm = await folder_map()
    hist = history_key(fm, d, seq, label)
    await storage_service.upload(hist, content, "application/pdf")
    db().info.setdefault("dc_uploaded", []).append(hist)

    ts = now()
    if old is not None and not old.locked:
        old.locked, old.locked_at, old.locked_by_name = True, ts, ACTOR.name
        await db().execute(
            update(DrawingReview)
            .where(DrawingReview.revision_id == old.id, DrawingReview.decision == Decision.PENDING)
            .values(decision=Decision.CANCELLED)
        )
    rv = DrawingRevision(
        drawing_id=d.id, seq=seq, rev_label=label,
        change_note="Added by folder upload" if kind == "new" else "New version added by folder upload",
        original_filename=p.name, storage_path=hist, size_bytes=len(content), sha256=sha,
        status=DrawingStatus.APPROVED, uploaded_by=ACTOR.id, uploaded_by_name=ACTOR.name, decided_at=ts,
    )
    await repo.add(rv)
    d.current_revision_id, d.current_rev_label, d.revision_count = rv.id, label, seq
    d.status, d.updated_at = DrawingStatus.APPROVED, ts
    await repo.touch()
    await audit_service.log(
        "dc_drawing_folder_upload", ACTOR, "drawing", str(d.id), d.drawing_no,
        before={"rev": old.rev_label} if old else None,
        after={"rev": label, "status": "approved", "folder": fm.path_str(d.folder_id)},
        note=key,
    )
    return kind


async def _backfill_library(budget: int = 500) -> int:
    """Drawings without a readable library copy (e.g. uploaded before this change) get one."""
    from services.drawing_service import folder_map, library_key

    fm = await folder_map()
    rows = (await db().execute(
        select(Drawing, DrawingRevision)
        .join(DrawingRevision, DrawingRevision.id == Drawing.current_revision_id)
        .where(Drawing.status != DrawingStatus.DELETED)
    )).all()
    done = 0
    for d, rv in rows:
        if done >= budget:
            break
        if rv.storage_path.startswith("drawings/_history/"):
            continue         # new layout: the library copy always exists unless someone deleted it on purpose
        lib = library_key(fm, d)
        try:
            if not storage_service.local_path(lib).exists() and storage_service.local_path(rv.storage_path).is_file():
                await storage_service.publish_copy(rv.storage_path, lib)
                _verified[str(storage_service.local_path(lib)).lower()] = _sig(storage_service.local_path(lib))
                done += 1
        except Exception as e:  # noqa: BLE001
            log.warning("library copy for %s failed: %s", d.drawing_no, e)
    return done


def _adopt_root_drops() -> tuple[int, list[dict]]:
    """Anything dropped in data/ (outside data/drawings/) is moved into the library:
         data/x.pdf               -> drawings/Unsorted/x.pdf
         data/GBD/SRB/x.pdf       -> drawings/GBD/SRB/x.pdf   (sub-folders = Product Tree)
       A PDF with the name of a file already there replaces it (= a new revision).
       Empty drop folders are removed afterwards. Never raises."""
    from services.drawing_service import LIBRARY, UNSORTED
    moved, skipped = 0, []
    try:
        data = storage_service._root()
        lib = data / LIBRARY
        for dirpath, dirnames, filenames in os.walk(data):
            dirnames[:] = [d for d in dirnames if d.lower() != LIBRARY.lower() and not d.startswith(("_", "."))]
            for name in filenames:
                if not name.lower().endswith(".pdf") or name.startswith(("~$", ".")):
                    continue
                src = Path(dirpath) / name
                rel = src.relative_to(data).parts
                if len(rel) > 1 and rel[0].lower() in ("import", "inbox"):      # old drop folders: not product folders
                    rel = rel[1:]
                target = lib / UNSORTED / name if len(rel) == 1 else lib.joinpath(*rel)
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(src, target)
                    moved += 1
                except OSError as e:
                    skipped.append({"file": str(src), "reason": f"could not move into the library: {e}"})
                    log.warning("drawing library: %s not moved - %s", src, e)
        for dirpath, dirnames, filenames in os.walk(data, topdown=False):      # tidy: remove emptied drop folders
            p = Path(dirpath)
            if p == data or p == lib or lib in p.parents:
                continue
            try:
                p.rmdir()
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001
        log.warning("drawing library: drop-folder check failed: %s", e)
    return moved, skipped


async def _mirror_folders(root: Path, cache: dict) -> int:
    """Every folder on disk (even an empty one) becomes a Product Tree folder."""
    from services.drawing_service import folder_map
    fm = await folder_map()
    known = {tuple(x.lower() for x in fm.path(fid)) for fid in fm.by_id}
    made = 0
    for dirpath, dirnames, _files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(("_", "."))]
        rel = Path(dirpath).relative_to(root).parts
        if not rel or tuple(x.lower() for x in rel) in known:
            continue
        if made >= 200:
            break
        await _folder_for([_norm(x) for x in rel], cache)
        known.add(tuple(x.lower() for x in rel))
        made += 1
    return made


async def _prune_emptied(keep_top: bool = False, archive_by: str | None = None) -> int:
    """Folders a move/rename in Explorer left empty (no drawings at all, no sub-folders, gone from disk).

    With archive_by (the Sync button) a folder that only holds DELETED drawings is removed too, and
    those deleted drawings are erased with it."""
    from services.drawing_service import folder_map, folder_key, purge_drawing, ARCHIVE_FOLDER
    removed = 0
    queue = list(_emptied)
    _emptied.clear()
    while queue:
        fid = queue.pop()
        f = await repo.get(DrawingFolder, fid)
        if f is None:
            continue
        fm = await folder_map()
        if keep_top and f.parent_id is None:
            continue
        if f.parent_id is None and f.name.lower() == ARCHIVE_FOLDER.lower():
            continue
        if fm.children.get(f.id):
            continue
        cond = Drawing.folder_id == f.id
        if archive_by:
            cond = and_(cond, Drawing.status != DrawingStatus.DELETED)
        if await repo.exists(select(Drawing.id).where(cond)):
            continue
        try:
            if storage_service.local_path(folder_key(fm, f.id)).exists():
                continue
        except Exception:  # noqa: BLE001
            continue
        parent, label = f.parent_id, fm.path_str(f.id)
        note = "Folder moved or renamed in the library folder (Explorer)"
        if archive_by:
            kept = list(await repo.find_all(select(Drawing).where(Drawing.folder_id == f.id)))
            for d in kept:
                await purge_drawing(d)
            _purged[0] += len(kept)
            note = "Folder removed in the library folder (Sync)" + (
                f"; {len(kept)} deleted drawing(s) erased with it" if kept else "")
        await repo.remove(f)
        await audit_service.log("dc_folder_deleted", ACTOR, "drawing_folder", str(f.id), label, note=note)
        removed += 1
        if parent:
            queue.append(parent)
    return removed


def _sig(p: Path) -> tuple[int, int]:
    st = p.stat()
    return st.st_mtime_ns, st.st_size


async def sync(force: bool = False) -> dict:
    """Take in what is new or replaced in data/drawings/. Never raises - the page must still load."""
    global _last_run, _backfilled
    result = {"new": 0, "revised": 0, "same": 0, "moved": 0, "relocated": 0, "folders": 0, "skipped": []}
    root = library_dir()
    if root is None or (_lock.locked() and not force) or (not force and time.monotonic() - _last_run < MIN_GAP_SECONDS):
        return result
    async with _lock:
        _last_run = time.monotonic()
        if not _cache_loaded:
            await asyncio.to_thread(_load_cache)
        try:
            n_drop, drop_skipped = await asyncio.to_thread(_adopt_root_drops)
            if n_drop:
                log.info("drawing library: %s file(s) moved in from data/", n_drop)
            result["skipped"].extend(drop_skipped)
            files = _library_pdfs(root)
        except Exception as e:  # noqa: BLE001
            log.warning("drawing library: cannot scan %s: %s", root, e)
            return result

        from services.drawing_service import UNSORTED
        cache: dict = {}
        hashed = 0
        for p in files:
            if hashed >= MAX_HASH_PER_RUN or result["new"] + result["revised"] >= MAX_NEW_PER_RUN:
                break
            try:
                sig = _sig(p)
            except OSError:
                continue
            path_id = str(p).lower()
            if _verified.get(path_id) == sig or _reported.get(path_id) == sig:
                continue
            # A PDF put directly in drawings/ goes into Unsorted.
            if p.parent == root:
                target = root / UNSORTED / p.name
                if target.exists():
                    _reported[path_id] = sig
                    result["skipped"].append({"file": p.name, "reason": "Unsorted already has a file with this name"})
                    log.warning("drawing library: %s skipped - Unsorted already has a file with this name", p.name)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(p, target)
                p, path_id = target, str(target).lower()
                sig = _sig(p)
            key = "/".join(p.relative_to(storage_service._root()).parts)
            hashed += 1
            written = db().info.setdefault("dc_uploaded", [])
            mark = len(written)
            try:
                async with repo.savepoint():
                    kind = await _take_in(p, key, cache)
                result[kind] += 1
                _verified[path_id] = sig
            except Skip as e:
                _reported[path_id] = sig
                result["skipped"].append({"file": key, "reason": str(e)})
                log.warning("drawing library: %s skipped - %s", key, e)
            except Exception as e:  # noqa: BLE001 - one bad file must not stop the rest
                cache.clear()       # folders made inside the rolled-back savepoint are gone
                orphans = written[mark:]
                del written[mark:]
                await storage_service.delete(orphans)
                result["skipped"].append({"file": key, "reason": f"{type(e).__name__}: {e}"})
                log.warning("drawing library: %s failed - %s: %s", key, type(e).__name__, e)
        # Folders that exist on disk but not in the app; folders a move left empty.
        try:
            async with repo.savepoint():
                result["folders"] = await _mirror_folders(root, cache)
        except Exception as e:  # noqa: BLE001
            cache.clear()
            log.warning("drawing library: folder check failed - %s: %s", type(e).__name__, e)
        try:
            if _emptied:
                async with repo.savepoint():
                    await _prune_emptied()
        except Exception as e:  # noqa: BLE001
            log.warning("drawing library: tidy-up of emptied folders failed - %s: %s", type(e).__name__, e)
        # Library copies are (re)written only AFTER moves are taken in, or a move made while the app
        # was stopped would be undone by recreating the file in the old folder.
        try:
            if not _backfilled:
                n = await _backfill_library()
                _backfilled = n < 500
                if n:
                    log.info("drawing library: %s missing copies written", n)
        except Exception as e:  # noqa: BLE001
            log.warning("drawing library: copy check failed - %s: %s", type(e).__name__, e)
        await asyncio.to_thread(_save_cache)
        if result["new"] or result["revised"] or result["relocated"] or result["folders"]:
            log.info("drawing library: %s new, %s revised, %s moved, %s folders added",
                     result["new"], result["revised"], result["relocated"], result["folders"])
        return result



async def full_sync(user, confirm: bool = False) -> dict:
    """The admin's Sync button: make the app match the library folder.

       * new / replaced / moved PDFs and new folders are taken in (same as the automatic scan)
       * a drawing whose PDF was deleted from the library folder is DELETED in the app - with the app's
         own Delete: it disappears for everyone, but nothing is erased (restorable under Drawings ->
         Deleted, audit record kept)
       * folders that are gone from the disk are removed from the Product Tree (a folder that still holds
         live drawings stays; deleted drawings that were in a removed folder are erased with it)
       * safety: if more than a quarter of the drawings (and more than 10) would be deleted, nothing is
         deleted until the admin confirms - e.g. the data folder was moved or is not connected."""
    from services import drawing_service as svc

    root = library_dir()
    if root is None:
        return {"ok": False, "message": "Files are not stored in a local folder on this server, so there is nothing to sync."}
    taken = await sync(force=True)

    fm = await svc.folder_map()
    rows = (await db().execute(
        select(Drawing, DrawingRevision)
        .join(DrawingRevision, DrawingRevision.id == Drawing.current_revision_id)
        .where(Drawing.status != DrawingStatus.DELETED)
    )).all()
    missing: list[Drawing] = []
    for d, rv in rows:
        if not rv.storage_path.startswith("drawings/_history/"):
            continue                       # stored before the library layout: its copy may not exist yet
        try:
            if not storage_service.local_path(svc.library_key(fm, d)).is_file():
                missing.append(d)
        except Exception:  # noqa: BLE001
            continue

    summary = {
        "ok": True, "new": taken["new"], "revised": taken["revised"], "relocated": taken["relocated"],
        "folders_added": taken["folders"], "deleted": 0, "folders_removed": 0, "purged": 0,
        "skipped": taken["skipped"][:10], "errors": [], "total": len(rows),
    }
    if missing and len(missing) > max(10, len(rows) // 4) and not confirm:
        summary.update(ok=False, needs_confirm=True, missing=len(missing),
                       sample=[d.drawing_no for d in missing[:8]])
        return summary

    for d in missing:
        try:
            async with repo.savepoint():
                await svc.delete_drawing(str(d.id), "The PDF was deleted from the library folder (Sync).", user)
            summary["deleted"] += 1
        except Exception as e:  # noqa: BLE001
            summary["errors"].append(f"{d.drawing_no}: {getattr(e, 'detail', None) or e}")
            log.warning("sync: could not delete %s: %s", d.drawing_no, e)

    try:
        fm2 = await svc.folder_map()
        _emptied.update(fm2.by_id.keys())
        _purged[0] = 0
        async with repo.savepoint():
            summary["folders_removed"] = await _prune_emptied(archive_by=getattr(user, "name", None) or "Sync")
        async with repo.savepoint():
            # The old "_Deleted archive" holding folder is not kept any more.
            arch = await repo.find_one(select(DrawingFolder).where(
                DrawingFolder.parent_id.is_(None), func.lower(DrawingFolder.name) == svc.ARCHIVE_FOLDER.lower()))
            if arch is not None:
                live = await repo.exists(select(Drawing.id).where(
                    Drawing.folder_id == arch.id, Drawing.status != DrawingStatus.DELETED))
                if not live:
                    for d in await repo.find_all(select(Drawing).where(Drawing.folder_id == arch.id)):
                        await svc.purge_drawing(d)
                        _purged[0] += 1
                    await repo.remove(arch)
        summary["purged"] = _purged[0]
    except Exception as e:  # noqa: BLE001
        summary["errors"].append(f"folders: {e}")
        log.warning("sync: folder tidy-up failed: %s", e)
    log.info("drawing library sync by %s: %s", getattr(user, "name", "?"), {k: v for k, v in summary.items() if k not in ("skipped", "errors")})
    return summary
