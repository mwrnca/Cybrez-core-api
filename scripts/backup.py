"""Back up CYBREZ on this computer: code, database, settings and uploads.

    .\\.venv\\Scripts\\python.exe -m scripts.backup

It only reads. Each run makes a new folder in C:\\CYBREZ\\backups, outside both
Git repos. The folder holds secrets and private data, so keep it private.
See BACKUP.md for how to restore.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config.settings import settings

API = Path(__file__).resolve().parents[1]
ROOT = API.parent
REPOS = (API, ROOT / "cybrez-web")


def dump_database(target: Path) -> None:
    url = make_url(settings.DATABASE_URL)
    command = [
        "pg_dump", "--format=custom", "--no-owner", "--no-privileges",
        "--host", url.host or "localhost", "--port", str(url.port or 5432),
        "--username", url.username or "postgres", url.database,
    ]
    # Given as an environment value, so it never shows in a list of programs.
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    if shutil.which("pg_dump") is None:
        command = ["wsl", "-e", *command]
        env["WSLENV"] = f"{env.get('WSLENV', '')}:PGPASSWORD".strip(":")
    with target.open("wb") as file:
        subprocess.run(command, stdout=file, env=env, check=True)


def copy_uploads(target: Path) -> None:
    uploads = Path(settings.SCHOOL_UPLOAD_DIR)
    uploads = uploads if uploads.is_absolute() else API / uploads
    if uploads.is_dir():
        shutil.copytree(uploads, target)


def main() -> None:
    folder = ROOT / "backups" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder.mkdir(parents=True)
    try:
        for repo in REPOS:
            # One file with every branch and the whole history.
            subprocess.run(
                ["git", "-C", str(repo), "bundle", "create",
                 str(folder / f"{repo.name}.bundle"), "--all"],
                check=True, capture_output=True,
            )
            if (repo / ".env").is_file():
                shutil.copy2(repo / ".env", folder / f"{repo.name}.env")
        dump_database(folder / "database.dump")
        copy_uploads(folder / "uploads")
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"BACKUP FAILED, do not trust {folder}\n{error}")

    files = sorted(path for path in folder.rglob("*") if path.is_file())
    lines = [
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
        f"{path.relative_to(folder).as_posix()}"
        for path in files
    ]
    (folder / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Backup made: {folder}")
    for path in files:
        print(f"  {path.relative_to(folder)}  {path.stat().st_size:,} bytes")
    for repo in REPOS:
        changes = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain"],
            check=True, capture_output=True, text=True,
        ).stdout
        if changes:
            print(f"WARNING: {repo.name} has changes that are not committed. "
                  "They are NOT in this backup.")
    print("Now copy this folder to a USB drive or another computer.")


if __name__ == "__main__":
    main()
