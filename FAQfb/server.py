import json
import os
import urllib.request
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KB_FILE = os.path.join(BASE_DIR, "knowledge_base.json")
UNANSWERED_FILE = os.path.join(BASE_DIR, "unanswered.json")
CONFIG_FILE = os.path.join(BASE_DIR, "notify_config.json")

app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")


def _read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _send_webhook_notification(question: str):
    cfg = _read_json(CONFIG_FILE, {})
    discord_url = (cfg.get("discord_webhook") or "").strip()
    tg_token = (cfg.get("telegram_bot_token") or "").strip()
    tg_chat_id = (cfg.get("telegram_chat_id") or "").strip()

    text = f"🔔 [KKU Shooting Club FAQ]\nมีคำถามใหม่ที่ AI ยังตอบไม่ได้:\n❓ \"{question}\"\nกรุณาเข้าไปเพิ่มคำตอบและคำสำคัญในหน้าแอดมิน"

    if discord_url:
        try:
            payload = json.dumps({"content": text}).encode("utf-8")
            req = urllib.request.Request(
                discord_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "KKU-FAQ-Bot/1.0"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception:
            pass

    if tg_token and tg_chat_id:
        try:
            tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            payload = json.dumps({"chat_id": tg_chat_id, "text": text}).encode("utf-8")
            req = urllib.request.Request(
                tg_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception:
            pass


@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/api/knowledge", methods=["GET", "POST"])
def api_knowledge():
    if request.method == "GET":
        return jsonify(_read_json(KB_FILE, []))

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    keywords = data.get("keywords") or []
    answer = (data.get("answer") or "").strip()
    if not title or not keywords or not answer:
        return jsonify({"error": "กรุณากรอกข้อมูลให้ครบ"}), 400

    kb = _read_json(KB_FILE, [])
    new_entry = {
        "id": f"custom_{int(datetime.now().timestamp() * 1000)}",
        "title": title,
        "keywords": [k.strip().lower() for k in keywords if k.strip()],
        "answer": answer,
        "follow_ups": data.get("follow_ups") or [],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    kb.append(new_entry)
    _write_json(KB_FILE, kb)
    return jsonify({"ok": True, "entry": new_entry})


@app.route("/api/unanswered", methods=["GET", "POST"])
def api_unanswered():
    if request.method == "GET":
        items = _read_json(UNANSWERED_FILE, [])
        return jsonify([i for i in items if i.get("status") != "resolved"])

    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "empty question"}), 400

    items = _read_json(UNANSWERED_FILE, [])
    # Avoid duplicate pending entries for identical question
    if not any(i.get("question", "").lower() == question.lower() and i.get("status") != "resolved" for i in items):
        entry = {
            "id": f"q_{int(datetime.now().timestamp() * 1000)}",
            "question": question,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "pending",
        }
        items.insert(0, entry)
        _write_json(UNANSWERED_FILE, items)
        _send_webhook_notification(question)
    return jsonify({"ok": True})


@app.route("/api/unanswered/<item_id>/resolve", methods=["POST"])
def api_resolve_unanswered(item_id):
    items = _read_json(UNANSWERED_FILE, [])
    for item in items:
        if item.get("id") == item_id:
            item["status"] = "resolved"
    _write_json(UNANSWERED_FILE, items)
    return jsonify({"ok": True})


@app.route("/api/notify_config", methods=["GET", "POST"])
def api_notify_config():
    if request.method == "GET":
        return jsonify(_read_json(CONFIG_FILE, {}))
    data = request.get_json(silent=True) or {}
    cfg = {
        "discord_webhook": (data.get("discord_webhook") or "").strip(),
        "telegram_bot_token": (data.get("telegram_bot_token") or "").strip(),
        "telegram_chat_id": (data.get("telegram_chat_id") or "").strip(),
    }
    _write_json(CONFIG_FILE, cfg)
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    print(f"KKU Shooting Club FAQfb running at http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
