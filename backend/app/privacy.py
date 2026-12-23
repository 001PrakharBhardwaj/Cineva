"""Phase 6: what is kept on this computer, for how long, and deleting it.

Nothing here sends anything anywhere: the editor never uploads files. These are tools to keep the disk tidy
and to remove private footage once a video is finished.
"""
import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, db

log = logging.getLogger(__name__)
KEEP_CHOICES = (0, 7, 30, 90)  # days a project is kept; 0 keeps it until deleted


def keep_days() -> int:
    try:
        days = int(db.setting("keep_days", "0"))
    except ValueError:
        return 0
    return days if days in KEEP_CHOICES else 0


def size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def remove_folder(folder: Path) -> bool:
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def delete_old() -> int:
    """Delete projects made longer ago than the chosen number of days. Returns how many went."""
    days = keep_days()
    if not days:
        return 0
    limit = datetime.now(timezone.utc) - timedelta(days=days)
    gone = 0
    for p in db.projects():
        made = datetime.strptime(p["created"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if made < limit and p["status"] != "working" and remove_folder(config.PROJECTS / p["id"]):
            db.delete(p["id"])
            gone += 1
    if gone:
        log.info("Deleted %d project(s) older than %d days", gone, days)
    return gone


def delete_originals(p: dict) -> None:
    """Remove the uploaded files and everything learnt from them. The finished video and exports stay."""
    folder = config.PROJECTS / p["id"]
    for item in folder.iterdir():
        if item.name in ("result.mp4", "exports"):
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    db.update(p["id"], originals_deleted=1, reply=None)


def storage() -> dict:
    sizes = {p["id"]: size_of(config.PROJECTS / p["id"]) for p in db.projects()}
    return {"projects": sizes, "total": sum(sizes.values()), "keep_days": keep_days(), "choices": list(KEEP_CHOICES),
            "folder": str(config.PROJECTS)}
