import ctypes
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone

REPO_URL = "https://github.com/kopjoker2549koon-maker/KKU-Shooting-CLUB.git"
PERMANENT_URL = "https://kopjoker2549koon-maker.github.io/KKU-Shooting-CLUB/"
LOCAL_HOST = "127.0.0.1"
LOCAL_PORT = 5000
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, "online_gateway.log")
PID_FILE = os.path.join(BASE_DIR, "online_gateway.pid")
CLOUDFLARED_PATH = shutil.which("cloudflared") or r"C:\Program Files (x86)\cloudflared\cloudflared.exe"
SYNC_DIR = os.path.join(tempfile.gettempdir(), "kku_shooting_gh_pages_sync")

TUNNEL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
BACKGROUND_MODE = "--background" in sys.argv


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    if not BACKGROUND_MODE:
        try:
            print(line, flush=True)
        except Exception:
            pass
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def acquire_single_instance():
    """Prevent multiple copies of the launcher from running at the same time."""
    if os.name == "nt":
        mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\KKU_Shooting_Club_Online_Launcher")
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        return mutex
    return True


def is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex((host, port)) == 0


def is_server_healthy(timeout: float = 2.0) -> bool:
    """Verify Flask/Waitress actually responds 200 OK on /api/ping (prevents 502 Bad Gateway)."""
    if not is_port_open(LOCAL_HOST, LOCAL_PORT):
        return False
    try:
        req = urllib.request.Request(
            f"http://{LOCAL_HOST}:{LOCAL_PORT}/api/ping",
            headers={"Cache-Control": "no-cache"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def has_internet() -> bool:
    for host in ("github.com", "1.1.1.1"):
        try:
            with socket.create_connection((host, 443), timeout=3):
                return True
        except OSError:
            continue
    return False


def wait_for_internet(stop_flag):
    announced = False
    while not stop_flag["stop"]:
        if has_internet():
            if announced:
                log("[NET] เชื่อมต่ออินเทอร์เน็ตสำเร็จแล้ว!")
            return True
        if not announced:
            log("[NET] รอการเชื่อมต่ออินเทอร์เน็ต...")
            announced = True
        time.sleep(5)
    return False


def sync_tunnel_json(url: str, online: bool) -> bool:
    """Update tunnel.json on the gh-pages branch without touching the main working tree."""
    try:
        kw = {"capture_output": True, "text": True, "creationflags": CREATE_NO_WINDOW}
        if not os.path.isdir(os.path.join(SYNC_DIR, ".git")):
            if os.path.exists(SYNC_DIR):
                shutil.rmtree(SYNC_DIR, ignore_errors=True)
            res = subprocess.run(
                ["git", "clone", "--branch", "gh-pages", "--single-branch", "--depth", "1", REPO_URL, SYNC_DIR],
                **kw
            )
            if res.returncode != 0:
                log(f"[WARN] ซิงค์ branch gh-pages ไม่สำเร็จ: {res.stderr.strip()}")
                return False
        else:
            subprocess.run(["git", "-C", SYNC_DIR, "fetch", "origin", "gh-pages", "--depth", "1"], **kw)
            subprocess.run(["git", "-C", SYNC_DIR, "reset", "--hard", "origin/gh-pages"], **kw)

        payload = {
            "url": url if online else "",
            "online": online,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        tunnel_file = os.path.join(SYNC_DIR, "tunnel.json")
        with open(tunnel_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")

        subprocess.run(["git", "-C", SYNC_DIR, "add", "tunnel.json"], **kw)
        diff = subprocess.run(["git", "-C", SYNC_DIR, "diff", "--cached", "--quiet"], creationflags=CREATE_NO_WINDOW)
        if diff.returncode == 0:
            return True

        msg = "Set server ONLINE" if online else "Set server OFFLINE"
        subprocess.run(["git", "-C", SYNC_DIR, "commit", "-m", msg], **kw)
        push = subprocess.run(["git", "-C", SYNC_DIR, "push", "origin", "gh-pages"], **kw)
        if push.returncode != 0:
            log(f"[WARN] อัปเดตลิงก์ขึ้น GitHub ไม่สำเร็จ: {push.stderr.strip()}")
            return False
        return True
    except Exception as e:
        log(f"[WARN] เกิดข้อผิดพลาดในการซิงค์ลิงก์: {e}")
        return False


def ensure_local_server():
    if is_server_healthy():
        log(f"[SERVER] พบเซิร์ฟเวอร์ทำงานปกติที่ http://{LOCAL_HOST}:{LOCAL_PORT}")
        return None
    log("[SERVER] กำลังเริ่มต้นเซิร์ฟเวอร์เว็บ (run.py)...")
    py_exe = sys.executable
    if BACKGROUND_MODE and py_exe.lower().endswith("python.exe"):
        pyw = py_exe[:-10] + "pythonw.exe"
        if os.path.exists(pyw):
            py_exe = pyw
    proc = subprocess.Popen(
        [py_exe, "run.py"],
        cwd=BASE_DIR,
        creationflags=CREATE_NO_WINDOW if BACKGROUND_MODE else 0,
    )
    for _ in range(30):
        if is_server_healthy(timeout=1.5):
            break
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    if is_server_healthy(timeout=1.5):
        log(f"[SERVER] พร้อมใช้งาน (/api/ping 200 OK) ที่ http://{LOCAL_HOST}:{LOCAL_PORT}")
    else:
        log("[ERROR] เซิร์ฟเวอร์ยังไม่ตอบสนองบนพอร์ต 5000 (Watchdog จะลองชุบชีวิตให้อัตโนมัติ)")
    return proc


def main():
    if "--set-offline" in sys.argv:
        sync_tunnel_json("", False)
        return

    mutex = acquire_single_instance()
    if mutex is None:
        log("[INFO] ระบบ Online Gateway ทำงานอยู่แล้ว (ข้ามการเปิดซ้ำ)")
        return

    if not os.path.exists(CLOUDFLARED_PATH):
        log(f"[ERROR] ไม่พบ cloudflared ที่ {CLOUDFLARED_PATH}")
        sys.exit(1)

    with open(PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))

    log("================================================================")
    log("   KKU SHOOTING CLUB — ONLINE GATEWAY LAUNCHER (KoldP Edition)")
    log("================================================================")

    stop_flag = {"stop": False}
    procs = {"server": None, "tunnel": None, "bot": None}
    proc_lock = threading.Lock()

    def ensure_server_safe():
        with proc_lock:
            if is_server_healthy():
                return True
            old_srv = procs.get("server")
            if old_srv and old_srv.poll() is None:
                try:
                    old_srv.terminate()
                    old_srv.wait(timeout=3)
                except Exception:
                    try:
                        old_srv.kill()
                    except Exception:
                        pass
            procs["server"] = ensure_local_server()
            return is_server_healthy()

    def ensure_discord_bot():
        with proc_lock:
            try:
                import discord_notify as _dn
                if not _dn.is_bot_mode_enabled():
                    return None
            except Exception:
                return None
            if procs.get("bot") and procs["bot"].poll() is None:
                return procs["bot"]
            py_exe = sys.executable
            if BACKGROUND_MODE and py_exe.lower().endswith("python.exe"):
                pyw = py_exe[:-10] + "pythonw.exe"
                if os.path.exists(pyw):
                    py_exe = pyw
            log("[DISCORD-BOT] กำลังเริ่มต้นบอทปุ่มกดอนุมัติสลิป...")
            bot_proc = subprocess.Popen(
                [py_exe, "discord_bot.py"],
                cwd=BASE_DIR,
                creationflags=CREATE_NO_WINDOW if BACKGROUND_MODE else 0,
            )
            procs["bot"] = bot_proc
            return bot_proc

    def watchdog_loop():
        """Background health monitor: auto-heals run.py and discord_bot.py if either stops."""
        unhealthy_streak = 0
        last_bot_restart = 0.0
        log("[WATCHDOG] เปิดระบบเฝ้าระวังอัตโนมัติ (ตรวจเช็คทุก 5 วินาที)")
        while not stop_flag["stop"]:
            time.sleep(5)
            if stop_flag["stop"]:
                break

            # 1. Check Flask/Waitress web server health
            srv_proc = procs.get("server")
            srv_exited = srv_proc is not None and srv_proc.poll() is not None
            if is_server_healthy(timeout=2.0):
                unhealthy_streak = 0
            else:
                unhealthy_streak += 1
                if srv_exited or unhealthy_streak >= 2:
                    log("[WATCHDOG] เซิร์ฟเวอร์พอร์ต 5000 ไม่ตอบสนอง — กำลังชุบชีวิต run.py อัตโนมัติ...")
                    ensure_server_safe()
                    unhealthy_streak = 0

            # 2. Check Discord Bot liveness (with 10s cooldown to avoid crash-loops)
            bot_proc = procs.get("bot")
            bot_dead = bot_proc is None or bot_proc.poll() is not None
            if bot_dead and (time.time() - last_bot_restart >= 10) and has_internet():
                try:
                    import discord_notify as _dn
                    if _dn.is_bot_mode_enabled():
                        log("[WATCHDOG] Discord Bot หยุดทำงาน — กำลังรีสตาร์ตอัตโนมัติ...")
                        last_bot_restart = time.time()
                        ensure_discord_bot()
                except Exception:
                    pass

    def cleanup(*_):
        if stop_flag["stop"]:
            return
        stop_flag["stop"] = True
        log("[SHUTDOWN] กำลังปิดเซิร์ฟเวอร์และสลับสถานะเป็น OFFLINE...")
        if has_internet():
            sync_tunnel_json("", False)
        for key in ("bot", "tunnel", "server"):
            proc = procs.get(key)
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        try:
            if os.path.exists(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        log("[SHUTDOWN] เรียบร้อยครับ Sir")
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    # 1. Start local Flask/Waitress server immediately & launch Watchdog thread
    ensure_server_safe()
    watchdog_thread = threading.Thread(target=watchdog_loop, daemon=True)
    watchdog_thread.start()

    # 2. Persistent auto-reconnect loop for internet + Cloudflare Tunnel
    while not stop_flag["stop"]:
        if not wait_for_internet(stop_flag):
            break

        # Make sure local server is genuinely healthy BEFORE opening/advertising tunnel
        while not stop_flag["stop"] and not is_server_healthy():
            log("[SERVER] รอเซิร์ฟเวอร์พอร์ต 5000 พร้อมก่อนเปิด Cloudflare Tunnel...")
            ensure_server_safe()
            if not is_server_healthy():
                time.sleep(3)

        if stop_flag["stop"]:
            break

        ensure_discord_bot()

        log("[TUNNEL] กำลังเปิด Cloudflare Tunnel...")
        tunnel_proc = subprocess.Popen(
            [CLOUDFLARED_PATH, "tunnel", "--url", f"http://{LOCAL_HOST}:{LOCAL_PORT}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW if BACKGROUND_MODE else 0,
        )
        procs["tunnel"] = tunnel_proc

        tunnel_url = None
        assert tunnel_proc.stdout is not None
        for line in tunnel_proc.stdout:
            if stop_flag["stop"]:
                break
            match = TUNNEL_RE.search(line)
            if match and not tunnel_url:
                tunnel_url = match.group(0)
                log(f"[TUNNEL] ได้ลิงก์ชั่วคราวแล้ว: {tunnel_url}")
                # Verify local server is healthy before advertising ONLINE
                if not is_server_healthy():
                    ensure_server_safe()
                log("[SYNC]   กำลังอัปเดตลิงก์ถาวรบน GitHub Pages...")
                ok = sync_tunnel_json(tunnel_url, True)
                if ok:
                    log(f"[ONLINE] เว็บออนไลน์แล้ว! ลิงก์ถาวร: {PERMANENT_URL}")
                else:
                    log("[WARN]   ซิงค์ GitHub ไม่สำเร็จ จะลองใหม่เมื่อเชื่อมต่อรอบถัดไป")

        if stop_flag["stop"]:
            break

        log("[TUNNEL] การเชื่อมต่อหลุด — จะเชื่อมต่อใหม่อัตโนมัติใน 5 วินาที...")
        time.sleep(5)


if __name__ == "__main__":
    main()
