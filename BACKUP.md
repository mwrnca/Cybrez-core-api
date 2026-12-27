# Backup and restore

## What is saved where

| What | On GitHub? | In a backup? |
|---|---|---|
| Code, on every branch | Yes | Yes, as `.bundle` files |
| Database (people, bookings, messages...) | **No** | Yes, `database.dump` |
| Settings (`.env` files) | **No**, they hold secrets | Yes |
| Uploaded files | **No** | Yes, `uploads` (if there are any) |

Work you have not committed is not in a backup. The command warns you.

## Make a backup

Start PostgreSQL first, then:

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m scripts.backup
```

It makes a new folder in `C:\CYBREZ\backups` and changes nothing else.

**Then copy that folder to a USB drive or another computer.** A backup on the
same disk is lost if the disk breaks or the laptop is stolen.

The folder holds passwords and private data. Do not email it, and do not put it
in a Git repo. Keep it on an encrypted drive if you can.

Make one every week, and before each database update.

## Check that a backup is not damaged

In Git Bash, inside the backup folder:

```sh
sha256sum -c SHA256SUMS.txt
```

Every line must say `OK`.

## Restore

These steps use a **new** database, so nothing you have now is overwritten.
Replace `BACKUP` with your backup folder, such as `2026-12-27_124946`.

1. **Code.** GitHub is easiest. Without GitHub, in Git Bash:

   ```sh
   git clone -b feature/platform-blocks /c/CYBREZ/backups/BACKUP/Cybrez-core-api.bundle Cybrez-core-api
   git clone -b feature/platform-blocks /c/CYBREZ/backups/BACKUP/cybrez-web.bundle cybrez-web
   ```

2. **Settings.** Copy `Cybrez-core-api.env` into the backend folder and
   `cybrez-web.env` into the website folder. Rename each one to `.env`.

3. **Database.** In Ubuntu (WSL). Both commands ask for your database password:

   ```sh
   createdb -h localhost -U postgres cybrez_restored
   pg_restore --exit-on-error --no-owner -h localhost -U postgres -d cybrez_restored /mnt/c/CYBREZ/backups/BACKUP/database.dump
   ```

   Then change the database name at the end of `DATABASE_URL` in the backend's
   `.env` to `cybrez_restored`, and restart the backend.

4. **Uploads.** If the backup has an `uploads` folder, copy it into the backend
   folder and name it `.school-uploads`.

5. Follow `README.md` to install and start everything.

## On the live site

This command is for your own computer. On the live site, use your database
host's automatic backups and back up the uploads disk too. Test a restore
before real people use the site.
