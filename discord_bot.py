import asyncio
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Guard against pythonw.exe (silent Windows startup) where stdout/stderr are None
if sys.stdout is None or sys.stderr is None:
    try:
        _log_fh = open(os.path.join(BASE_DIR, "discord_bot.log"), "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _log_fh
        if sys.stderr is None:
            sys.stderr = _log_fh
    except Exception:
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")

import discord
from discord import app_commands
from discord.ext import tasks
from werkzeug.security import check_password_hash

import discord_notify

DB_PATH = os.path.join(BASE_DIR, "shooting_club.db")
SLIP_DIR = os.path.join(BASE_DIR, "static", "slips")
DOCS_DIR = os.path.join(BASE_DIR, "static", "docs")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=25.0)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema():
    conn = get_db()
    c = conn.cursor()
    for stmt in (
        "ALTER TABLE users ADD COLUMN discord_id TEXT",
        "ALTER TABLE orders ADD COLUMN discord_posted INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN premium_discord_posted INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN op_discord_posted INTEGER DEFAULT 0",
    ):
        try:
            c.execute(stmt)
        except sqlite3.OperationalError:
            pass
    c.execute("""CREATE TABLE IF NOT EXISTS custom_faq (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        keywords TEXT,
        answer TEXT,
        taught_by TEXT,
        created_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS unknown_faq_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        username TEXT,
        created_at TEXT,
        discord_posted INTEGER DEFAULT 0,
        answered INTEGER DEFAULT 0
    )""")
    # Mark already-old pending orders? Leave pending orders posted=0 so they show up if needed,
    # or only post orders that haven't been posted yet.
    conn.commit()
    conn.close()


def find_linked_operator(discord_user_id: int):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "SELECT * FROM users WHERE discord_id = ? AND role IN ('operator', 'god', 'admin')",
        (str(discord_user_id),),
    )
    row = c.fetchone()
    conn.close()
    return row


def verify_and_link_operator(discord_user_id: int, username: str, password: str):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username = ?", (username.strip(),))
    user = c.fetchone()
    if not user:
        conn.close()
        return None, "ไม่พบบัญชีชื่อผู้ใช้นี้ในระบบ"

    valid = False
    if user["password"]:
        try:
            valid = check_password_hash(user["password"], password)
        except Exception:
            valid = (user["password"] == password)
    if not valid:
        conn.close()
        return None, "รหัสผ่านไม่ถูกต้อง กรุณาลองใหม่"

    if user["role"] not in ("operator", "god", "admin"):
        conn.close()
        return None, "บัญชีนี้ไม่มีสิทธิ์กรรมการ (ต้องเป็น Operator หรือ GOD เท่านั้น)"

    # ล้าง discord_id เดิมถ้าเคยผูกกับบัญชีอื่น แล้วผูกกับบัญชีนี้
    c.execute("UPDATE users SET discord_id = NULL WHERE discord_id = ?", (str(discord_user_id),))
    c.execute("UPDATE users SET discord_id = ? WHERE id = ?", (str(discord_user_id), user["id"]))
    conn.commit()
    c.execute("SELECT * FROM users WHERE id = ?", (user["id"],))
    updated = c.fetchone()
    conn.close()
    return updated, None


def process_order_decision(order_id: int, decision: str, reviewer_username: str, reject_reason: str = ""):
    """Execute exact stock deduction, user_ammo credit, and order status update."""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    order = c.fetchone()
    if not order:
        conn.close()
        return False, "ไม่พบคำสั่งซื้อนี้ในระบบ", None

    if order["status"] != "pending":
        conn.close()
        return False, f"คำสั่งซื้อนี้ถูกดำเนินการไปแล้ว ({order['status']}) โดย {order['reviewed_by']}", dict(order)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if decision == "approve":
        items = json.loads(order["items_json"])
        manual_stock_keys = {"Action Air (BB 6mm)", "BB 6mm"}
        needed_stock = {}
        for it in items:
            s_key = it["stockKey"]
            if s_key not in manual_stock_keys and it.get("bullets", 0) > 0:
                needed_stock[s_key] = needed_stock.get(s_key, 0) + it["bullets"]
            t_amount = it.get("targets", 0)
            if t_amount > 0:
                p_name = it.get("pkgName", "")
                t_type = it.get("targetType") or (
                    ("เป้าปืนสั้น (แข็ง)" if "แข็ง" in p_name else "เป้าปืนสั้น (อ่อน)")
                    if "ปืนสั้น" in p_name
                    else ("เป้า .22" if (".22" in p_name or "CZ 457" in p_name) else ("เป้าปืนยาว (แข็ง)" if "แข็ง" in p_name else "เป้าปืนยาว (อ่อน)"))
                )
                needed_stock[t_type] = needed_stock.get(t_type, 0) + t_amount

        insufficient = []
        for s_key, req_qty in needed_stock.items():
            c.execute("SELECT quantity FROM club_inventory WHERE ammo_type = ?", (s_key,))
            row = c.fetchone()
            avail = row["quantity"] if row else 0
            if avail < req_qty:
                insufficient.append(f"{s_key} (ต้องการ {req_qty}, คงเหลือ {avail})")

        if insufficient:
            conn.close()
            return False, f"สินค้าในคลังไม่เพียงพอ: {', '.join(insufficient)}", dict(order)

        for it in items:
            s_key = it["stockKey"]
            b_amount = it["bullets"]
            t_amount = it.get("targets", 0)
            u_wallet = it["walletType"]
            p_name = it.get("pkgName", "")
            t_type = it.get("targetType") or (
                ("เป้าปืนสั้น (แข็ง)" if "แข็ง" in p_name else "เป้าปืนสั้น (อ่อน)")
                if "ปืนสั้น" in p_name
                else ("เป้า .22" if (".22" in p_name or "CZ 457" in p_name) else ("เป้าปืนยาว (แข็ง)" if "แข็ง" in p_name else "เป้าปืนยาว (อ่อน)"))
            )
            price = it["price"]
            if b_amount > 0:
                if s_key not in manual_stock_keys:
                    c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (b_amount, s_key))
                c.execute(
                    """
                    INSERT INTO user_ammo (user_id, ammo_type, quantity)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, ammo_type)
                    DO UPDATE SET quantity = quantity + ?
                    """,
                    (order["user_id"], u_wallet, b_amount, b_amount),
                )
            if t_amount > 0:
                c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (t_amount, t_type))
                c.execute(
                    """
                    INSERT INTO user_ammo (user_id, ammo_type, quantity)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, ammo_type)
                    DO UPDATE SET quantity = quantity + ?
                    """,
                    (order["user_id"], t_type, t_amount, t_amount),
                )
            note_text = f"ยอด {price} ฿ | อนุมัติผ่าน Discord Bot โดย {reviewer_username} | ออเดอร์ #{order['order_no']}"
            log_label = f"{s_key} [{u_wallet}] + {t_type} {t_amount} แผ่น" if b_amount > 0 else f"{t_type} (ซื้อเฉพาะเป้า)"
            log_qty = b_amount if b_amount > 0 else t_amount
            c.execute(
                """
                INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note)
                VALUES (?, 'Buy', ?, ?, ?, ?)
                """,
                (order["user_id"], log_label, log_qty, now, note_text),
            )

        c.execute(
            "UPDATE orders SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?",
            (reviewer_username, now, order_id),
        )
        conn.commit()
        c.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        updated = dict(c.fetchone())
        conn.close()
        return True, f"อนุมัติคำสั่งซื้อ #{updated['order_no']} เรียบร้อยโดย {reviewer_username}", updated

    elif decision == "reject":
        reason = reject_reason.strip() or "สลิปไม่ถูกต้อง / ไม่พบยอดเงิน"
        c.execute(
            "UPDATE orders SET status='rejected', reviewed_by=?, reviewed_at=?, reject_reason=? WHERE id=?",
            (reviewer_username, now, reason, order_id),
        )
        conn.commit()
        c.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        updated = dict(c.fetchone())
        conn.close()
        return True, f"ปฏิเสธคำสั่งซื้อ #{updated['order_no']} แล้วโดย {reviewer_username}", updated

    conn.close()
    return False, "คำสั่งไม่ถูกต้อง", None


def process_premium_decision(target_uid: int, decision: str, reviewer_username: str):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, username, first_name, last_name, user_type, premium_status FROM users WHERE id = ?", (target_uid,))
    u = c.fetchone()
    if not u:
        conn.close()
        return False, "ไม่พบบัญชีสมาชิกนี้ในระบบ"
    if u["premium_status"] != "pending":
        conn.close()
        return False, f"คำขอ Premium ของ {u['username']} ถูกดำเนินการไปแล้ว ({u['premium_status']})"

    if decision == "approve":
        exp = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d") if u["user_type"] == "external" else "ตลอดสถานภาพ มข."
        c.execute(
            "UPDATE users SET status='approved', is_premium=1, premium_status='approved', premium_expires_at=? WHERE id=?",
            (exp, target_uid),
        )
        conn.commit()
        conn.close()
        return True, f"อนุมัติสมาชิก Premium ของ {u['username']} เรียบร้อยโดย {reviewer_username} (สิทธิ์ถึง: {exp})"
    elif decision == "reject":
        c.execute("UPDATE users SET is_premium=0, premium_status='rejected' WHERE id=?", (target_uid,))
        conn.commit()
        conn.close()
        return True, f"ปฏิเสธคำขอ Premium ของ {u['username']} แล้วโดย {reviewer_username}"
    conn.close()
    return False, "คำสั่งไม่ถูกต้อง"


def process_operator_approval(target_uid: int, decision: str, reviewer_username: str):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, username, first_name, last_name, position, status FROM users WHERE id = ? AND role = 'operator'", (target_uid,))
    u = c.fetchone()
    if not u:
        conn.close()
        return False, "ไม่พบคำขอลงทะเบียนกรรมการนี้ (อาจถูกดำเนินการไปแล้ว)"
    if u["status"] != "pending":
        conn.close()
        return False, f"คำขอกรรมการของ {u['username']} ถูกดำเนินการไปแล้ว ({u['status']})"

    if decision == "approve":
        c.execute("UPDATE users SET status='approved' WHERE id=? AND role='operator'", (target_uid,))
        conn.commit()
        conn.close()
        return True, f"อนุมัติสิทธิ์กรรมการของ {u['username']} เรียบร้อยโดย GOD {reviewer_username}!"
    elif decision == "reject":
        c.execute("DELETE FROM users WHERE id=? AND role='operator' AND status='pending'", (target_uid,))
        conn.commit()
        conn.close()
        return True, f"ปฏิเสธและลบคำขอลงทะเบียนกรรมการของ {u['username']} แล้วโดย GOD {reviewer_username}"
    conn.close()
    return False, "คำสั่งไม่ถูกต้อง"


def build_faq_teach_view(queue_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="สอนคำตอบให้บอท",
            style=discord.ButtonStyle.primary,
            emoji="💡",
            custom_id=f"kku_faq_teach:{queue_id}",
        )
    )
    view.add_item(
        discord.ui.Button(
            label="ข้าม / ไม่ต้องตอบ",
            style=discord.ButtonStyle.secondary,
            emoji="🗑️",
            custom_id=f"kku_faq_dismiss:{queue_id}",
        )
    )
    return view


class TeachFaqModal(discord.ui.Modal, title="💡 สอนคำตอบให้ KKU Shoot AI"):
    keywords_input = discord.ui.TextInput(
        label="คำสำคัญ (คั่นด้วยลูกน้ำ ,)",
        placeholder="เช่น เปิดกี่โมง, เวลาเปิด, สนามเปิดวันไหน",
        required=True,
        max_length=250,
    )
    answer_input = discord.ui.TextInput(
        label="คำตอบที่จะให้บอทตอบบนหน้าเว็บ /faq",
        style=discord.TextStyle.paragraph,
        placeholder="พิมพ์คำตอบที่ต้องการให้บอทจำไว้ตอบสมาชิก...",
        required=True,
        max_length=1500,
    )

    def __init__(self, reviewer_username: str, queue_id: int | None = None, orig_question: str = "", source_message: discord.Message | None = None):
        super().__init__()
        self.reviewer_username = reviewer_username
        self.queue_id = queue_id
        self.orig_question = orig_question
        self.source_message = source_message
        if orig_question:
            self.keywords_input.default = orig_question[:200]

    async def on_submit(self, interaction: discord.Interaction):
        kws = self.keywords_input.value.strip()
        ans = self.answer_input.value.strip()
        q_text = self.orig_question or kws.split(",")[0].strip()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = get_db()
        conn.execute(
            "INSERT INTO custom_faq (question, keywords, answer, taught_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (q_text, kws, ans, self.reviewer_username, now),
        )
        if self.queue_id:
            conn.execute("UPDATE unknown_faq_queue SET answered = 1 WHERE id = ?", (self.queue_id,))
        conn.commit()
        conn.close()

        if self.source_message and self.source_message.embeds:
            new_embed = self.source_message.embeds[0].copy()
            new_embed.color = discord.Color.green()
            new_embed.title = "✅ สอนคำตอบให้ FAQ Bot แล้ว!"
            new_embed.add_field(name="คำสำคัญ (Keywords)", value=f"`{kws}`", inline=False)
            new_embed.add_field(name="คำตอบที่บอทจำไว้", value=ans[:900], inline=False)
            new_embed.add_field(name="สอนโดย", value=f"**{self.reviewer_username}**", inline=True)
            new_embed.set_footer(text=f"KKU Shoot AI • พร้อมตอบบนหน้าเว็บทันที ({now})")
            await self.source_message.edit(embed=new_embed, view=None)

        await interaction.response.send_message(
            f"✅ สอนบอทเรียบร้อยแล้วโดย **{self.reviewer_username}**!\nบอทบนหน้า `/faq` จำคำตอบนี้และพร้อมตอบสมาชิกทันทีครับ",
            ephemeral=True,
        )


def build_operator_approval_view(user_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="อนุมัติเป็นกรรมการ (GOD)",
            style=discord.ButtonStyle.success,
            emoji="✅",
            custom_id=f"kku_op_approve:{user_id}",
        )
    )
    view.add_item(
        discord.ui.Button(
            label="ปฏิเสธคำขอ",
            style=discord.ButtonStyle.danger,
            emoji="❌",
            custom_id=f"kku_op_reject:{user_id}",
        )
    )
    return view


def build_premium_view(user_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="อนุมัติ Premium",
            style=discord.ButtonStyle.success,
            emoji="👑",
            custom_id=f"kku_prem_approve:{user_id}",
        )
    )
    view.add_item(
        discord.ui.Button(
            label="ปฏิเสธ Premium",
            style=discord.ButtonStyle.danger,
            emoji="❌",
            custom_id=f"kku_prem_reject:{user_id}",
        )
    )
    return view


def build_slip_view(order_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="อนุมัติสลิป & โอนกระสุน",
            style=discord.ButtonStyle.success,
            emoji="✅",
            custom_id=f"kku_approve:{order_id}",
        )
    )
    view.add_item(
        discord.ui.Button(
            label="ปฏิเสธสลิป",
            style=discord.ButtonStyle.danger,
            emoji="❌",
            custom_id=f"kku_reject:{order_id}",
        )
    )
    return view


def update_embed_status(embed: discord.Embed, *, approved: bool, reviewer: str, reason: str = "") -> discord.Embed:
    new_embed = embed.copy()
    if approved:
        new_embed.color = discord.Color.green()
        new_embed.title = (
            new_embed.title
            .replace("🧾 สลิปใหม่รออนุมัติ", "✅ อนุมัติสลิปแล้ว")
            .replace("👑 คำขอสมัคร / ต่ออายุ PREMIUM", "✅ อนุมัติ PREMIUM แล้ว")
            .replace("🛡️ คำขอลงทะเบียนกรรมการใหม่", "✅ อนุมัติกรรมการแล้ว")
        )
        new_embed.add_field(name="สถานะ", value=f"✅ อนุมัติแล้วโดย **{reviewer}**", inline=False)
    else:
        new_embed.color = discord.Color.red()
        new_embed.title = (
            new_embed.title
            .replace("🧾 สลิปใหม่รออนุมัติ", "❌ ปฏิเสธสลิปแล้ว")
            .replace("👑 คำขอสมัคร / ต่ออายุ PREMIUM", "❌ ปฏิเสธ PREMIUM แล้ว")
            .replace("🛡️ คำขอลงทะเบียนกรรมการใหม่", "❌ ปฏิเสธคำขอกรรมการแล้ว")
        )
        status_val = f"❌ ปฏิเสธแล้วโดย **{reviewer}**"
        if reason:
            status_val += f"\nเหตุผล: {reason}"
        new_embed.add_field(name="สถานะ", value=status_val, inline=False)
    new_embed.set_footer(text=f"KKU Shooting Club • อัปเดตเมื่อ {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    return new_embed


class OperatorLinkModal(discord.ui.Modal, title="🔐 ผูกบัญชีกรรมการ (ครั้งแรกครั้งเดียว)"):
    op_username = discord.ui.TextInput(label="Username กรรมการ / GOD", placeholder="กรอก Username ที่ใช้ในเว็บชมรม", required=True)
    op_password = discord.ui.TextInput(label="Password", placeholder="กรอกรหัสผ่าน (เห็นเฉพาะคุณคนเดียว)", required=True)

    def __init__(self, pending_action: str | None = None, order_id: int | None = None, source_message: discord.Message | None = None):
        super().__init__()
        self.pending_action = pending_action
        self.order_id = order_id
        self.source_message = source_message

    async def on_submit(self, interaction: discord.Interaction):
        op, err = verify_and_link_operator(interaction.user.id, self.op_username.value, self.op_password.value)
        if err:
            await interaction.response.send_message(f"❌ ผูกบัญชีไม่สำเร็จ: {err}", ephemeral=True)
            return

        op_name = op["username"]
        if self.pending_action == "approve" and self.order_id:
            ok, msg, _ = process_order_decision(self.order_id, "approve", op_name)
            if ok and self.source_message and self.source_message.embeds:
                updated_embed = update_embed_status(self.source_message.embeds[0], approved=True, reviewer=op_name)
                await self.source_message.edit(embed=updated_embed, view=None)
            await interaction.response.send_message(
                f"🔗 ผูกบัญชี Discord กับกรรมการ **{op_name}** สำเร็จแล้ว!\n{'✅ ' if ok else '⚠️ '}{msg}",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"🔗 ผูกบัญชี Discord กับกรรมการ **{op_name}** สำเร็จแล้ว! กดปุ่มอนุมัติ/ปฏิเสธได้ทันทีเลยครับ",
                ephemeral=True,
            )


class RejectReasonModal(discord.ui.Modal, title="❌ ระบุเหตุผลที่ปฏิเสธสลิป"):
    reason = discord.ui.TextInput(
        label="เหตุผลที่ปฏิเสธ",
        placeholder="เช่น ยอดโอนไม่ตรง / สลิปไม่ชัด / ไม่พบยอดเงิน",
        default="สลิปไม่ถูกต้อง / ไม่พบยอดเงิน",
        required=True,
        max_length=200,
    )

    def __init__(self, order_id: int, reviewer_username: str, source_message: discord.Message):
        super().__init__()
        self.order_id = order_id
        self.reviewer_username = reviewer_username
        self.source_message = source_message

    async def on_submit(self, interaction: discord.Interaction):
        ok, msg, _ = process_order_decision(self.order_id, "reject", self.reviewer_username, self.reason.value)
        if ok and self.source_message and self.source_message.embeds:
            updated_embed = update_embed_status(
                self.source_message.embeds[0],
                approved=False,
                reviewer=self.reviewer_username,
                reason=self.reason.value,
            )
            await self.source_message.edit(embed=updated_embed, view=None)
        await interaction.response.send_message(f"{'✅ ' if ok else '⚠️ '}{msg}", ephemeral=True)


class ShootingClubBot(discord.Client):
    def __init__(self, slip_channel_id: int, god_channel_id: int | None = None, faq_channel_id: int | None = None):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.slip_channel_id = slip_channel_id
        self.god_channel_id = god_channel_id or slip_channel_id
        self.faq_channel_id = faq_channel_id

    async def setup_hook(self):
        @self.tree.command(name="link", description="ผูกบัญชี Discord ของคุณกับบัญชีกรรมการชมรม")
        async def link_cmd(interaction: discord.Interaction):
            await interaction.response.send_modal(OperatorLinkModal())

        @self.tree.command(name="unlink", description="ยกเลิกการผูกบัญชี Discord กับบัญชีกรรมการ")
        async def unlink_cmd(interaction: discord.Interaction):
            conn = get_db()
            c = conn.cursor()
            c.execute("UPDATE users SET discord_id = NULL WHERE discord_id = ?", (str(interaction.user.id),))
            changed = c.rowcount
            conn.commit()
            conn.close()
            if changed:
                await interaction.response.send_message("🔓 ยกเลิกการผูกบัญชีกรรมการเรียบร้อยแล้วครับ", ephemeral=True)
            else:
                await interaction.response.send_message("ℹ️ บัญชี Discord นี้ยังไม่ได้ผูกกับบัญชีกรรมการครับ", ephemeral=True)

        @self.tree.command(name="teach", description="สอนคำถาม-คำตอบใหม่ให้ KKU Shoot AI (FAQ Bot) จำไปตอบบนหน้าเว็บ")
        async def teach_cmd(interaction: discord.Interaction):
            op = find_linked_operator(interaction.user.id)
            if not op:
                await interaction.response.send_modal(OperatorLinkModal())
                return
            await interaction.response.send_modal(TeachFaqModal(reviewer_username=op["username"]))

        await self.tree.sync()
        self.poll_new_slips.start()

    async def on_ready(self):
        print(f"[DISCORD-BOT] Logged in as {self.user} (Slip Channel: {self.slip_channel_id})")

    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        data = interaction.data or {}
        cid = data.get("custom_id", "")
        action_prefixes = (
            "kku_approve:", "kku_reject:",
            "kku_prem_approve:", "kku_prem_reject:",
            "kku_op_approve:", "kku_op_reject:",
            "kku_faq_teach:", "kku_faq_dismiss:",
        )
        if not cid.startswith(action_prefixes):
            return

        action, id_str = cid.split(":", 1)
        try:
            target_id = int(id_str)
        except ValueError:
            return

        op = find_linked_operator(interaction.user.id)
        if not op:
            pending_act = "approve" if action == "kku_approve" else None
            await interaction.response.send_modal(
                OperatorLinkModal(pending_action=pending_act, order_id=target_id if pending_act else None, source_message=interaction.message)
            )
            return

        op_name = op["username"]
        if action == "kku_faq_teach":
            conn_f = get_db()
            qrow = conn_f.execute("SELECT question FROM unknown_faq_queue WHERE id = ?", (target_id,)).fetchone()
            conn_f.close()
            orig_q = qrow["question"] if qrow else ""
            await interaction.response.send_modal(
                TeachFaqModal(reviewer_username=op_name, queue_id=target_id, orig_question=orig_q, source_message=interaction.message)
            )
            return
        if action == "kku_faq_dismiss":
            conn_f = get_db()
            conn_f.execute("UPDATE unknown_faq_queue SET answered = 1 WHERE id = ?", (target_id,))
            conn_f.commit()
            conn_f.close()
            if interaction.message and interaction.message.embeds:
                new_embed = interaction.message.embeds[0].copy()
                new_embed.color = discord.Color.dark_gray()
                new_embed.title = "🗑️ ข้ามคำถามนี้แล้ว"
                new_embed.set_footer(text=f"ข้ามโดย {op_name}")
                await interaction.message.edit(embed=new_embed, view=None)
            await interaction.response.send_message("🗑️ ข้ามคำถามนี้เรียบร้อยครับ", ephemeral=True)
            return
        if action in ("kku_op_approve", "kku_op_reject"):
            if op["role"] not in ("god", "admin"):
                await interaction.response.send_message(
                    "🔒 เฉพาะทีม **GOD Admin** เท่านั้นที่สามารถอนุมัติหรือปฏิเสธคำขอกรรมการใหม่ได้ครับ",
                    ephemeral=True,
                )
                return
            dec = "approve" if action == "kku_op_approve" else "reject"
            ok, msg = process_operator_approval(target_id, dec, op_name)
            if ok and interaction.message and interaction.message.embeds:
                updated_embed = update_embed_status(interaction.message.embeds[0], approved=(dec == "approve"), reviewer=f"{op_name} (GOD)")
                await interaction.message.edit(embed=updated_embed, view=None)
            await interaction.response.send_message(f"{'✅ ' if ok else '⚠️ '}{msg}", ephemeral=True)
            return

        if action == "kku_approve":
            ok, msg, _ = process_order_decision(target_id, "approve", op_name)
            if ok and interaction.message and interaction.message.embeds:
                updated_embed = update_embed_status(interaction.message.embeds[0], approved=True, reviewer=op_name)
                await interaction.message.edit(embed=updated_embed, view=None)
            await interaction.response.send_message(f"{'✅ ' if ok else '⚠️ '}{msg}", ephemeral=True)
        elif action == "kku_reject":
            await interaction.response.send_modal(
                RejectReasonModal(order_id=target_id, reviewer_username=op_name, source_message=interaction.message)
            )
        elif action in ("kku_prem_approve", "kku_prem_reject"):
            dec = "approve" if action == "kku_prem_approve" else "reject"
            ok, msg = process_premium_decision(target_id, dec, op_name)
            if ok and interaction.message and interaction.message.embeds:
                updated_embed = update_embed_status(interaction.message.embeds[0], approved=(dec == "approve"), reviewer=op_name)
                await interaction.message.edit(embed=updated_embed, view=None)
            await interaction.response.send_message(f"{'✅ ' if ok else '⚠️ '}{msg}", ephemeral=True)

    @tasks.loop(seconds=2.5)
    async def poll_new_slips(self):
        await self.wait_until_ready()
        channel = self.get_channel(self.slip_channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(self.slip_channel_id)
            except Exception:
                return

        conn = get_db()
        c = conn.cursor()
        c.execute(
            """
            SELECT o.*, u.first_name, u.last_name, u.username
            FROM orders o
            LEFT JOIN users u ON u.id = o.user_id
            WHERE o.status = 'pending' AND COALESCE(o.discord_posted, 0) = 0
            ORDER BY o.id ASC
            LIMIT 10
            """
        )
        rows = c.fetchall()
        conn.close()

        for r in rows:
            full_name = f"{r['first_name'] or ''} {r['last_name'] or ''}".strip() or (r["username"] or "Member")
            embed = discord.Embed(
                title=f"🧾 สลิปใหม่รออนุมัติ • #{r['order_no']}",
                color=discord.Color.gold(),
            )
            embed.add_field(name="สมาชิก", value=f"{full_name} (`{r['username'] or '-'}`)", inline=True)
            embed.add_field(name="ยอดโอน", value=f"**{r['total_price']:,} บาท**", inline=True)
            embed.add_field(name="รายการสั่งซื้อ", value=r["items_summary"] or "-", inline=False)
            embed.set_footer(text=f"KKU Shooting Club • {r['created_at']}")

            files = []
            if r["slip_image"]:
                slip_path = os.path.join(SLIP_DIR, r["slip_image"])
                if os.path.isfile(slip_path):
                    files.append(discord.File(slip_path, filename=r["slip_image"]))
                    embed.set_image(url=f"attachment://{r['slip_image']}")

            try:
                await channel.send(embed=embed, files=files, view=build_slip_view(r["id"]))
                conn2 = get_db()
                conn2.execute("UPDATE orders SET discord_posted = 1 WHERE id = ?", (r["id"],))
                conn2.commit()
                conn2.close()
            except Exception as e:
                print(f"[DISCORD-BOT] Failed sending order #{r['order_no']}: {e}")

        # ตรวจสอบคำขอสมัคร / ต่ออายุ Premium ใหม่และส่งเข้าห้องเดียวกัน
        conn_p = get_db()
        cp = conn_p.cursor()
        cp.execute(
            """
            SELECT * FROM users
            WHERE premium_status = 'pending' AND COALESCE(premium_discord_posted, 0) = 0
            ORDER BY id ASC
            LIMIT 10
            """
        )
        prem_rows = cp.fetchall()
        conn_p.close()

        for u in prem_rows:
            full_name = f"{u['prefix'] or ''}{u['first_name'] or ''} {u['last_name'] or ''}".strip() or u["username"]
            is_ext = (u["user_type"] == "external")
            fee_label = "บุคคลภายนอก • **300 บาท / ปี**" if is_ext else "นักศึกษา / บุคลากร มข. • **100 บาท**"
            embed = discord.Embed(
                title=f"👑 คำขอสมัคร / ต่ออายุ PREMIUM • @{u['username']}",
                color=discord.Color.from_rgb(251, 191, 36),
            )
            embed.add_field(name="สมาชิก", value=f"{full_name} (`{u['username']}`)", inline=True)
            embed.add_field(name="ประเภท & ค่าสมัคร", value=fee_label, inline=True)
            contact = f"โทร: {u['phone'] or '-'} | อีเมล: {u['kku_mail'] or '-'}"
            embed.add_field(name="ข้อมูลติดต่อ", value=contact, inline=False)
            embed.set_footer(text=f"KKU Shooting Club • {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")

            files = []
            if u["premium_slip"]:
                pslip = os.path.join(DOCS_DIR, u["premium_slip"])
                if os.path.isfile(pslip):
                    files.append(discord.File(pslip, filename=u["premium_slip"]))
                    embed.set_image(url=f"attachment://{u['premium_slip']}")

            try:
                await channel.send(embed=embed, files=files, view=build_premium_view(u["id"]))
                conn2 = get_db()
                conn2.execute("UPDATE users SET premium_discord_posted = 1 WHERE id = ?", (u["id"],))
                conn2.commit()
                conn2.close()
            except Exception as e:
                print(f"[DISCORD-BOT] Failed sending premium request @{u['username']}: {e}")

        # ตรวจสอบคำขอลงทะเบียนกรรมการใหม่ (อนุมัติได้เฉพาะทีม GOD)
        god_channel = self.get_channel(self.god_channel_id)
        if god_channel is None:
            try:
                god_channel = await self.fetch_channel(self.god_channel_id)
            except Exception:
                god_channel = channel

        conn_o = get_db()
        co = conn_o.cursor()
        co.execute(
            """
            SELECT * FROM users
            WHERE role = 'operator' AND status = 'pending' AND COALESCE(op_discord_posted, 0) = 0
            ORDER BY id ASC
            LIMIT 10
            """
        )
        op_rows = co.fetchall()
        conn_o.close()

        for op_u in op_rows:
            full_name = f"{op_u['prefix'] or ''}{op_u['first_name'] or ''} {op_u['last_name'] or ''}".strip() or op_u["username"]
            embed = discord.Embed(
                title=f"🛡️ คำขอลงทะเบียนกรรมการใหม่ • @{op_u['username']}",
                color=discord.Color.from_rgb(168, 85, 247),
                description="*อนุมัติหรือปฏิเสธได้เฉพาะบัญชีทีม **GOD Admin** เท่านั้น*",
            )
            embed.add_field(name="ชื่อ-นามสกุล", value=f"{full_name} (`{op_u['username']}`)", inline=True)
            embed.add_field(name="ตำแหน่ง / ฝ่าย", value=op_u["position"] or "-", inline=True)
            embed.add_field(name="รหัสนักศึกษา / คณะ", value=f"{op_u['student_id'] or '-'} • {op_u['faculty'] or '-'}", inline=True)
            embed.add_field(name="ติดต่อ", value=f"โทร: {op_u['phone'] or '-'} | อีเมล: {op_u['kku_mail'] or '-'}", inline=False)
            embed.set_footer(text=f"KKU Shooting Club • {op_u['created_at'] or datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")

            try:
                await god_channel.send(embed=embed, view=build_operator_approval_view(op_u["id"]))
                conn2 = get_db()
                conn2.execute("UPDATE users SET op_discord_posted = 1 WHERE id = ?", (op_u["id"],))
                conn2.commit()
                conn2.close()
            except Exception as e:
                print(f"[DISCORD-BOT] Failed sending operator request @{op_u['username']}: {e}")

        # ตรวจสอบคำถาม FAQ ที่บอทไม่รู้จัก -> ส่งเข้าห้อง 'งงหว่ะ?!?' พร้อมปุ่มสอนบอท
        if self.faq_channel_id:
            faq_channel = self.get_channel(self.faq_channel_id)
            if faq_channel is None:
                try:
                    faq_channel = await self.fetch_channel(self.faq_channel_id)
                except Exception:
                    faq_channel = None
            if faq_channel is not None:
                conn_q = get_db()
                q_rows = conn_q.execute(
                    "SELECT * FROM unknown_faq_queue WHERE COALESCE(discord_posted, 0) = 0 ORDER BY id ASC LIMIT 10"
                ).fetchall()
                conn_q.close()
                for qr in q_rows:
                    embed = discord.Embed(
                        title="❓ คำถามใหม่ที่ FAQ Bot ยังไม่รู้จัก",
                        color=discord.Color.from_rgb(56, 189, 248),
                        description=f"> **{qr['question']}**",
                    )
                    embed.add_field(name="ผู้ถาม", value=f"`{qr['username'] or 'Guest'}`", inline=True)
                    embed.add_field(name="เวลา", value=qr["created_at"] or "-", inline=True)
                    embed.set_footer(text="กดปุ่มด้านล่างเพื่อสอนคำตอบให้บอทจำไปตอบบนหน้าเว็บทันที!")
                    try:
                        await faq_channel.send(embed=embed, view=build_faq_teach_view(qr["id"]))
                        conn2 = get_db()
                        conn2.execute("UPDATE unknown_faq_queue SET discord_posted = 1 WHERE id = ?", (qr["id"],))
                        conn2.commit()
                        conn2.close()
                    except Exception as e:
                        print(f"[DISCORD-BOT] Failed sending unknown FAQ #{qr['id']}: {e}")


def main():
    ensure_schema()
    cfg = discord_notify.load_discord_config()
    token = cfg.get("bot_token", "").strip()
    channel_id_str = cfg.get("slip_channel_id", "").strip()
    god_channel_str = cfg.get("god_channel_id", "").strip()
    faq_channel_str = cfg.get("faq_channel_id", "").strip()
    if not token or not channel_id_str:
        print("[DISCORD-BOT] ยังไม่ได้ใส่ bot_token หรือ slip_channel_id ใน discord_config.json")
        return
    god_cid = int(god_channel_str) if god_channel_str.isdigit() else None
    faq_cid = int(faq_channel_str) if faq_channel_str.isdigit() else None
    bot = ShootingClubBot(int(channel_id_str), god_channel_id=god_cid, faq_channel_id=faq_cid)
    bot.run(token)


if __name__ == "__main__":
    main()
