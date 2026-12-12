import glob
import os
import sqlite3
import threading
import time
from datetime import datetime

BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups")
MAX_BACKUPS = 14
BACKUP_INTERVAL_SEC = 24 * 60 * 60  # 24 hours


def run_db_backup(db_path: str) -> str | None:
    """Safely back up the SQLite database using the online backup API."""
    if not os.path.exists(db_path):
        return None
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    dst_path = os.path.join(BACKUP_DIR, f"shooting_club_{ts}.db")
    try:
        src = sqlite3.connect(db_path, timeout=15)
        dst = sqlite3.connect(dst_path)
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        prune_old_backups()
        return dst_path
    except Exception as e:
        print(f"[AUTO-BACKUP] Failed: {e}")
        return None


def prune_old_backups():
    files = sorted(glob.glob(os.path.join(BACKUP_DIR, "shooting_club_*.db")))
    if len(files) > MAX_BACKUPS:
        for old_file in files[:-MAX_BACKUPS]:
            try:
                os.remove(old_file)
            except OSError:
                pass


def _latest_backup_age_sec() -> float:
    files = sorted(glob.glob(os.path.join(BACKUP_DIR, "shooting_club_*.db")))
    if not files:
        return float("inf")
    return time.time() - os.path.getmtime(files[-1])


def start_auto_backup_scheduler(db_path: str):
    """Start a background daemon thread that backs up shooting_club.db daily."""
    def _loop():
        # Run on startup if latest backup is older than 12 hours
        if _latest_backup_age_sec() > 12 * 3600:
            path = run_db_backup(db_path)
            if path:
                print(f"[AUTO-BACKUP] Saved daily backup: {os.path.basename(path)}")
        while True:
            time.sleep(BACKUP_INTERVAL_SEC)
            path = run_db_backup(db_path)
            if path:
                print(f"[AUTO-BACKUP] Saved daily backup: {os.path.basename(path)}")

    t = threading.Thread(target=_loop, daemon=True, name="SQLiteAutoBackup")
    t.start()
