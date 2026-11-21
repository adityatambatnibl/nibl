# Drawing Control data

Everything Drawing Control stores lives here. Back this folder up together with the `nibl_drawing`
database, and never commit it (it is in `.gitignore`). Set by `STORAGE_DIR=../data` in the backend `.env`.

## The simple way: drop PDFs straight into this folder

* Copy a PDF into `data\` (or into `data\GBD\SRB\...` - sub-folders become the Product Tree).
* Open or refresh the Drawing Control drawing list: within ~15 seconds the file is moved into the
  library and appears in the app, already **released**, no e-mails.
* A loose PDF in `data\` goes to the **Unsorted** folder; move it on screen later.
* The same file name again = a **new revision** (the old one is locked, kept in `_history`).
* Not taken in (reason in the backend log, search for `drawing library`): not a real PDF, a deleted
  drawing (restore it first), the same drawing name already in another folder.

## Folders follow what you do in Explorer

* **New folder** (even empty) inside `drawings\` -> appears in the Product Tree.
* **Move a PDF** to another folder (cut and paste) -> the drawing moves in the app. A **copy** is skipped
  as a duplicate (the original stays where it was).
* **Rename or move a folder** -> its drawings follow, and the old emptied folder disappears from the app.
* **Delete an empty folder** in Explorer -> it stays in the app until you delete it there (Product Tree).
  (Deleting a folder that holds PDFs is not mirrored - use Delete on screen.)
* Changes show when you open or refresh the drawing list (within ~15 seconds).
* **Sync button (admin, top bar):** applies everything at once, including **deleted PDFs**: a drawing whose PDF is
  gone from the folder is deleted in the app (restorable under Drawings -> Deleted, audit kept). If more than a quarter
  of the drawings (and over 10) would be deleted it asks first - e.g. the folder was moved. Empty folders gone from the
  disk are removed too (top-level folders stay).

## drawings/ - the library (the app's own tidy copy)

    drawings/
        GBD/SRB/22205/NBD-NA-4905.pdf   <- the current revision of every drawing
        Unsorted/
        _history/                        <- every revision ever made  (do not touch)
        _deleted/                        <- copies of deleted drawings (do not touch)

Renaming a folder or moving a drawing: do it **on screen**, not in Explorer (Explorer makes a new folder
whose files are skipped as duplicates). Each computer (laptop, server) has its own `data\` and its own
database - files copied to one do not appear on the other.
