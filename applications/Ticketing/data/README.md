# IT Support (Ticketing) data

Ticket attachments are stored in `tickets/` (setting `STORAGE_DIR`, default `../data`).
The database keeps only the file name. Back this folder up together with the database `nibl_ticketing`
(`scripts\backup.ps1` does both). Never commit these files.
