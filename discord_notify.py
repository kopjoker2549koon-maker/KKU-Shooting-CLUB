import hashlib
import hmac
import json
import mimetypes
import os
import threading
import urllib.request
import uuid
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "discord_config.json")


def load_discord_config() -> dict:
    default = {
        "slip_webhook_url": os.environ.get("DISCORD_SLIP_WEBHOOK", "").strip(),
        "faq_webhook_url": os.environ.get("DISCORD_FAQ_WEBHOOK", "").strip(),
        "public_base_url": os.environ.get("PUBLIC_BASE_URL", "").strip(),
        "bot_token": os.environ.get("DISCORD_BOT_TOKEN", "").strip(),
        "slip_channel_id": os.environ.get("DISCORD_SLIP_CHANNEL_ID", "").strip(),
        "god_channel_id": os.environ.get("DISCORD_GOD_CHANNEL_ID", "").strip(),
        "faq_channel_id": os.environ.get("DISCORD_FAQ_CHANNEL_ID", "").strip(),
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k in default:
                if data.get(k) is not None and str(data.get(k)).strip() != "":
                    default[k] = str(data[k]).strip()
        except Exception as e:
            print(f"[DISCORD] Failed reading discord_config.json: {e}")
    return default


def is_bot_mode_enabled() -> bool:
    cfg = load_discord_config()
    return bool(cfg.get("bot_token") and cfg.get("slip_channel_id"))


def make_order_review_token(secret_key: str, order_id: int, order_no: str) -> str:
    msg = f"kku-review:{order_id}:{order_no}".encode("utf-8")
    key = (secret_key or "fallback-secret").encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()[:32]


def verify_order_review_token(secret_key: str, order_id: int, order_no: str, token: str) -> bool:
    expected = make_order_review_token(secret_key, order_id, order_no)
    return bool(token) and hmac.compare_digest(expected, str(token))


def _post_webhook(webhook_url: str, payload: dict, file_path: str | None = None):
    if not webhook_url or not webhook_url.startswith("https://"):
        return
    try:
        headers = {"User-Agent": "KKU-Shooting-Club-Bot/1.0"}
        if file_path and os.path.isfile(file_path):
            boundary = f"----KKUBoundary{uuid.uuid4().hex}"
            body = bytearray()

            # payload_json part
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(b'Content-Disposition: form-data; name="payload_json"\r\n')
            body.extend(b"Content-Type: application/json; charset=utf-8\r\n\r\n")
            body.extend(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            body.extend(b"\r\n")

            # file part
            filename = os.path.basename(file_path)
            ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            with open(file_path, "rb") as f:
                file_bytes = f.read()
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(f'Content-Disposition: form-data; name="files[0]"; filename="{filename}"\r\n'.encode("utf-8"))
            body.extend(f"Content-Type: {ctype}\r\n\r\n".encode("utf-8"))
            body.extend(file_bytes)
            body.extend(f"\r\n--{boundary}--\r\n".encode())

            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            req = urllib.request.Request(webhook_url, data=bytes(body), headers=headers, method="POST")
        else:
            headers["Content-Type"] = "application/json; charset=utf-8"
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(webhook_url, data=data, headers=headers, method="POST")

        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except Exception as e:
        print(f"[DISCORD] Webhook send failed: {e}")


def notify_new_slip(
    *,
    order_id: int,
    order_no: str,
    member_name: str,
    username: str,
    items_summary: str,
    total_price: int,
    slip_path: str | None,
    base_url: str,
    secret_key: str,
):
    cfg = load_discord_config()
    # ถ้าเปิดโหมด Discord Bot ปุ่มกดอยู่แล้ว ให้บอทเป็นคนส่งการ์ดสลิป (ไม่ส่งซ้ำผ่าน Webhook)
    if cfg.get("bot_token") and cfg.get("slip_channel_id"):
        return
    webhook = cfg.get("slip_webhook_url")
    if not webhook:
        return

    effective_base = (cfg.get("public_base_url") or base_url or "").rstrip("/")
    token = make_order_review_token(secret_key, order_id, order_no)
    review_url = f"{effective_base}/discord/review/{order_id}?token={token}" if effective_base else ""

    fields = [
        {"name": "สมาชิก", "value": f"{member_name} (`{username}`)", "inline": True},
        {"name": "ยอดโอน", "value": f"**{total_price:,} บาท**", "inline": True},
        {"name": "รายการสั่งซื้อ", "value": items_summary or "-", "inline": False},
    ]
    if review_url:
        fields.append({
            "name": "ตรวจสอบ & อนุมัติจากมือถือ (1 คลิก)",
            "value": f"👉 **[คลิกเพื่อเปิดหน้าอนุมัติ / ปฏิเสธสลิป]({review_url})**",
            "inline": False,
        })

    embed = {
        "title": f"🧾 สลิปใหม่รออนุมัติ • #{order_no}",
        "color": 0xF59E0B,
        "fields": fields,
        "footer": {"text": f"KKU Shooting Club • {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"},
    }
    if slip_path and os.path.isfile(slip_path):
        embed["image"] = {"url": f"attachment://{os.path.basename(slip_path)}"}

    payload = {
        "username": "ราชาเงินโอน - KKU Shooting CLUB",
        "embeds": [embed],
    }
    threading.Thread(target=_post_webhook, args=(webhook, payload, slip_path), daemon=True).start()


def notify_slip_result(*, order_no: str, member_name: str, total_price: int, status: str, reviewer: str, reason: str = ""):
    cfg = load_discord_config()
    # ถ้าเปิดโหมด Discord Bot ปุ่มกดอยู่แล้ว ให้บอทเป็นคนส่งการ์ดสลิป (ไม่ส่งซ้ำผ่าน Webhook)
    if cfg.get("bot_token") and cfg.get("slip_channel_id"):
        return
    webhook = cfg.get("slip_webhook_url")
    if not webhook:
        return
    is_ok = status == "approved"
    embed = {
        "title": f"{'✅ อนุมัติสลิปแล้ว' if is_ok else '❌ ปฏิเสธสลิปแล้ว'} • #{order_no}",
        "color": 0x22C55E if is_ok else 0xEF4444,
        "fields": [
            {"name": "สมาชิก", "value": member_name, "inline": True},
            {"name": "ยอดเงิน", "value": f"{total_price:,} บาท", "inline": True},
            {"name": "ผู้ดำเนินการ", "value": reviewer, "inline": True},
        ],
        "footer": {"text": f"KKU Shooting Club • {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"},
    }
    if not is_ok and reason:
        embed["fields"].append({"name": "เหตุผล", "value": reason, "inline": False})

    payload = {"username": "ราชาเงินโอน - KKU Shooting CLUB", "embeds": [embed]}
    threading.Thread(target=_post_webhook, args=(webhook, payload, None), daemon=True).start()


def notify_unknown_faq(*, question: str, username: str = "Guest"):
    cfg = load_discord_config()
    # ถ้าเปิดโหมด Discord Bot สอน FAQ อยู่แล้ว ให้บอทส่งการ์ดพร้อมปุ่มสอนแทน (ไม่ส่งซ้ำผ่าน Webhook)
    if cfg.get("bot_token") and cfg.get("faq_channel_id"):
        return
    webhook = cfg.get("faq_webhook_url")
    if not webhook or not question.strip():
        return

    embed = {
        "title": "❓ คำถามใหม่ที่ FAQ Bot ยังไม่รู้จัก",
        "color": 0x38BDF8,
        "description": f"> {question.strip()[:1000]}",
        "fields": [
            {"name": "ผู้ถาม", "value": f"`{username or 'Guest'}`", "inline": True},
            {"name": "เวลา", "value": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "inline": True},
        ],
        "footer": {"text": "KKU Shoot AI • นำไปเพิ่มในฐานข้อมูล FAQ ได้เลย"},
    }
    payload = {"username": "งงหว่ะ?!? - KKU Shooting CLUB", "embeds": [embed]}
    threading.Thread(target=_post_webhook, args=(webhook, payload, None), daemon=True).start()
