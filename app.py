from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, send_from_directory, jsonify
import sqlite3
import os
import json
import random
import csv
import io
import gzip
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import auto_backup
import discord_notify

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# ความปลอดภัยระดับ Production: จัดการ Secret Key แบบคงทนและปลอดภัย
def load_or_create_secret_key():
    env_key = os.environ.get('SECRET_KEY')
    if env_key:
        return env_key
    key_file = os.path.join(os.path.dirname(__file__), '.secret_key')
    if os.path.exists(key_file):
        try:
            with open(key_file, 'r', encoding='utf-8') as f:
                k = f.read().strip()
                if k:
                    return k
        except Exception:
            pass
    import secrets
    new_key = secrets.token_hex(32)
    try:
        with open(key_file, 'w', encoding='utf-8') as f:
            f.write(new_key)
    except Exception:
        pass
    return new_key

app.secret_key = load_or_create_secret_key()

# ตั้งค่าความปลอดภัยของ Session และข้อจำกัดไฟล์อัปโหลดสำหรับ Production
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # สูงสุด 16MB ต่อคำขอ ป้องกัน Memory Overflow / DoS
app.config['SESSION_COOKIE_HTTPONLY'] = True          # ป้องกัน XSS อ่าน Cookie
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'         # ป้องกัน CSRF
app.config['SESSION_COOKIE_SECURE'] = (os.environ.get('SESSION_COOKIE_SECURE', '0') == '1')
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30) # คงสถานะเข้าสู่ระบบ 30 วันเมื่อติ๊ก "จดจำฉันไว้"
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 604800             # แคชไฟล์ static 7 วัน (ลดเวลาโหลดซ้ำ)

@app.url_defaults
def _add_static_version(endpoint, values):
    """Auto-append ?v=<mtime> to local CSS/JS files so browsers never serve stale theme/UI assets."""
    if endpoint == 'static':
        filename = values.get('filename')
        if filename and filename.endswith(('.css', '.js')):
            fpath = os.path.join(app.static_folder, filename)
            if os.path.isfile(fpath):
                values.setdefault('v', int(os.path.getmtime(fpath)))

_COMPRESSIBLE_MIMES = (
    'text/html',
    'text/css',
    'text/javascript',
    'application/javascript',
    'application/json',
    'image/svg+xml',
)

@app.after_request
def add_security_and_perf_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')

    # Cache-Control สำหรับไฟล์ static (ยกเว้นสลิป, เอกสารส่วนตัว และ CSS/JS ที่ต้องเช็คเวอร์ชันใหม่เสมอ)
    if request.path.startswith('/static/') and not request.path.startswith(('/static/slips/', '/static/docs/')):
        if request.path.endswith(('.css', '.js')):
            response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        else:
            response.headers.setdefault('Cache-Control', 'public, max-age=604800')

    # บีบอัด Gzip สำหรับ HTML/CSS/JS/JSON ขนาด >= 500 bytes
    if (
        response.status_code == 200
        and not response.direct_passthrough
        and 'gzip' in request.headers.get('Accept-Encoding', '').lower()
        and 'Content-Encoding' not in response.headers
        and response.mimetype in _COMPRESSIBLE_MIMES
    ):
        data = response.get_data()
        if len(data) >= 500:
            gz = gzip.compress(data, compresslevel=6)
            if len(gz) < len(data):
                response.set_data(gz)
                response.headers['Content-Encoding'] = 'gzip'
                response.headers['Content-Length'] = str(len(gz))
                vary = response.headers.get('Vary', '')
                if 'Accept-Encoding' not in vary:
                    response.headers['Vary'] = f"{vary}, Accept-Encoding".strip(', ')
    return response

@app.route('/health')
def health_check():
    return jsonify({'status': 'ok'}), 200

# โฟลเดอร์เก็บสลิป
UPLOAD_FOLDER = os.path.join('static', 'slips')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# โฟลเดอร์เก็บรูปโปรไฟล์
PROFILE_FOLDER = os.path.join('static', 'profiles')
os.makedirs(PROFILE_FOLDER, exist_ok=True)
app.config['PROFILE_FOLDER'] = PROFILE_FOLDER

# โฟลเดอร์เก็บภาพหน้าจอจากระบบ Feedback / แจ้งปัญหา
FEEDBACK_FOLDER = os.path.join('static', 'feedback')
os.makedirs(FEEDBACK_FOLDER, exist_ok=True)
app.config['FEEDBACK_FOLDER'] = FEEDBACK_FOLDER

# โฟลเดอร์เก็บเอกสารยืนยันตัวตนและสลิปสมัคร Premium
DOCS_FOLDER = os.path.join('static', 'docs')
os.makedirs(DOCS_FOLDER, exist_ok=True)
app.config['DOCS_FOLDER'] = DOCS_FOLDER

def save_uploaded_doc(file_storage, prefix):
    """Save an uploaded document/slip safely into DOCS_FOLDER and return its filename."""
    if not file_storage or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit('.', 1)[1].lower() if '.' in file_storage.filename else 'jpg'
    filename = secure_filename(f"{prefix}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}")
    file_storage.save(os.path.join(app.config['DOCS_FOLDER'], filename))
    return filename

# โฟลเดอร์สำรองข้อมูลฐานข้อมูล
BACKUP_FOLDER = os.path.join(os.path.dirname(__file__), 'backups')
os.makedirs(BACKUP_FOLDER, exist_ok=True)

def get_db():
    # ใช้ SQLite WAL (Write-Ahead Logging) เพื่อรองรับ Concurrency สูงสุดในสนาม
    conn = sqlite3.connect('shooting_club.db', timeout=25.0)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON;')
    conn.execute('PRAGMA journal_mode = WAL;')
    conn.execute('PRAGMA synchronous = NORMAL;')
    conn.execute('PRAGMA cache_size = -16000;')
    conn.execute('PRAGMA temp_store = MEMORY;')
    return conn

def mask_email(email):
    """ฟังก์ชันปกปิดบางตัวอักษรของอีเมลเพื่อความเป็นส่วนตัว เช่น s*****i@kkumail.com"""
    if not email or '@' not in email:
        return email or ''
    local, domain = email.split('@', 1)
    if len(local) <= 2:
        return f"{local[0]}*@{domain}"
    return f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}@{domain}"

def send_otp_email(recipient_email, otp_code, username):
    """
    ส่งอีเมลรหัส OTP ไปยัง KKU Mail (@kkumail.com)
    - หากมีการตั้งค่าตัวแปรสภาพแวดล้อม MAIL_SERVER, MAIL_USERNAME, MAIL_PASSWORD จะทำการส่งผ่าน SMTP จริง
    - หากไม่มีการตั้งค่า SMTP จะแสดง OTP ผ่านคอนโซลสำหรับการทดสอบในเครื่องได้อย่างราบรื่น
    """
    mail_server = os.environ.get('MAIL_SERVER')
    mail_port = int(os.environ.get('MAIL_PORT', 587))
    mail_user = os.environ.get('MAIL_USERNAME')
    mail_pass = os.environ.get('MAIL_PASSWORD')
    mail_sender = os.environ.get('MAIL_DEFAULT_SENDER', mail_user or 'no-reply@kkumail.com')

    subject = f"[KKU Shooting Club] รหัส OTP รีเซ็ตรหัสผ่านของคุณคือ: {otp_code}"
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="margin: 0; padding: 20px; background-color: #080c14; font-family: Arial, sans-serif; color: #f8fafc;">
        <div style="max-width: 520px; margin: 0 auto; background: #0f172a; border-radius: 16px; border: 1px solid #1e293b; padding: 32px; box-shadow: 0 10px 30px rgba(0,0,0,0.5);">
            <div style="text-align: center; margin-bottom: 24px;">
                <h1 style="color: #38bdf8; font-size: 24px; margin: 0; letter-spacing: 1px;">KKU SHOOTING CLUB</h1>
                <p style="color: #94a3b8; font-size: 14px; margin-top: 4px;">ชมรมกีฬายิงปืน มหาวิทยาลัยขอนแก่น</p>
            </div>
            
            <p style="font-size: 15px; color: #e2e8f0; line-height: 1.6;">
                สวัสดีคุณ <strong>{username}</strong>,<br>
                ระบบได้รับคำขอรีเซ็ตรหัสผ่านสำหรับบัญชีของคุณ กรุณาใช้รหัส OTP 6 หลักด้านล่างนี้เพื่อยืนยันการตั้งรหัสผ่านใหม่:
            </p>

            <div style="text-align: center; margin: 26px 0;">
                <div style="display: inline-block; background: #1e293b; border: 2px dashed #f59e0b; border-radius: 12px; padding: 14px 28px;">
                    <span style="font-size: 34px; font-weight: bold; letter-spacing: 8px; color: #fbbf24; font-family: monospace;">{otp_code}</span>
                </div>
                <div style="color: #ef4444; font-size: 13px; margin-top: 10px; font-weight: 500;">
                    รหัส OTP มีอายุการใช้งาน 5 นาทีเท่านั้น
                </div>
            </div>

            <p style="font-size: 13px; color: #64748b; line-height: 1.5; border-top: 1px solid #1e293b; padding-top: 18px; margin-top: 24px; text-align: center;">
                หากท่านไม่ได้เป็นผู้ทำรายการนี้ โปรดอย่าเปิดเผยรหัส OTP ให้แก่ผู้อื่นเพื่อความปลอดภัยของบัญชี
            </p>
        </div>
    </body>
    </html>
    """

    sent_via_smtp = False
    if mail_server and mail_user and mail_pass:
        try:
            import smtplib
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText

            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = f"KKU Shooting Club <{mail_sender}>"
            msg['To'] = recipient_email
            msg.attach(MIMEText(html_content, 'html', 'utf-8'))

            with smtplib.SMTP(mail_server, mail_port, timeout=10) as server:
                server.starttls()
                server.login(mail_user, mail_pass)
                server.sendmail(mail_sender, [recipient_email], msg.as_string())
            sent_via_smtp = True
            print(f"[MAIL SUCCESS] Sent OTP to {recipient_email}")
        except Exception as e:
            print(f"[MAIL WARNING] SMTP Send failed: {e}")

    if not sent_via_smtp:
        print(f"\n==================================================")
        print(f"[KKU MAIL OTP SYSTEM]")
        print(f"Recipient: {recipient_email}")
        print(f"Username : {username}")
        print(f"OTP Code : {otp_code}")
        print(f"Expires  : 5 Minutes")
        print(f"==================================================\n")

    return sent_via_smtp

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY, 
        username TEXT UNIQUE, 
        password TEXT, 
        role TEXT,
        prefix TEXT,
        first_name TEXT,
        last_name TEXT,
        faculty TEXT,
        academic_year TEXT,
        kku_mail TEXT,
        student_id TEXT,
        phone TEXT,
        profile_pic TEXT
    )''')
    
    for col in ['prefix', 'first_name', 'last_name', 'faculty', 'academic_year', 'kku_mail', 'student_id', 'phone', 'profile_pic', 'position', 'status', 'created_at', 'user_type', 'premium_status', 'premium_expires_at', 'doc_student_card', 'doc_id_card', 'doc_house_reg', 'premium_slip', 'discord_id']:
        try:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass

    try:
        c.execute("ALTER TABLE orders ADD COLUMN discord_posted INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    try:
        c.execute("ALTER TABLE users ADD COLUMN premium_discord_posted INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    try:
        c.execute("ALTER TABLE users ADD COLUMN op_discord_posted INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    c.execute('''CREATE TABLE IF NOT EXISTS custom_faq (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        keywords TEXT,
        answer TEXT,
        taught_by TEXT,
        created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS unknown_faq_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        username TEXT,
        created_at TEXT,
        discord_posted INTEGER DEFAULT 0,
        answered INTEGER DEFAULT 0
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS feedback_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        role TEXT,
        page_url TEXT,
        device_model TEXT,
        screen_size TEXT,
        description TEXT,
        image_filename TEXT,
        status TEXT DEFAULT 'open',
        created_at TEXT
    )''')

    try:
        c.execute("ALTER TABLE users ADD COLUMN is_premium INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    # อัปเดตผู้ใช้เดิมที่ไม่มี status / user_type / premium_status
    c.execute("UPDATE users SET status='approved' WHERE status IS NULL OR status=''")
    c.execute("UPDATE users SET user_type='internal' WHERE user_type IS NULL OR user_type=''")
    c.execute("UPDATE users SET is_premium=0 WHERE is_premium IS NULL")
    c.execute("UPDATE users SET premium_status='none' WHERE premium_status IS NULL OR premium_status=''")

    c.execute('''CREATE TABLE IF NOT EXISTS club_inventory (ammo_type TEXT PRIMARY KEY, quantity INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_ammo (user_id INTEGER, ammo_type TEXT, quantity INTEGER, PRIMARY KEY(user_id, ammo_type))''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT, ammo_type TEXT, amount INTEGER, timestamp TEXT, note TEXT)''')
    
    try:
        c.execute("ALTER TABLE transactions ADD COLUMN note TEXT")
    except sqlite3.OperationalError:
        pass

    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_no TEXT UNIQUE,
        user_id INTEGER,
        items_summary TEXT,
        items_json TEXT,
        total_price INTEGER,
        total_bullets INTEGER,
        total_targets INTEGER,
        slip_image TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT,
        reviewed_by TEXT,
        reviewed_at TEXT,
        reject_reason TEXT
    )''')

    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('.177', 2000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('.22 LR (CCI)', 2000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('.22 LR (RWS)', 1000)")
    c.execute("DELETE FROM club_inventory WHERE ammo_type IN ('เป้าปืนยาว', 'เป้าปืนสั้น', 'BB 6mm', 'แก๊ส BB Gun')")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนยาว (อ่อน)', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนยาว (แข็ง)', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนสั้น (อ่อน)', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนสั้น (แข็ง)', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้า .22', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้า .22 (แข็ง)', 1000)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('กระสุน BB 6mm', 10)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('แก๊ส BB หนัก', 10)")
    c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('แก๊ส BB เบา', 10)")
    
    # ไมเกรตเป้ากระดาษเดิม (ถ้ามี)
    c.execute("SELECT quantity FROM club_inventory WHERE ammo_type='เป้ากระดาษ'")
    old_target = c.fetchone()
    if old_target:
        c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนยาว', ?)", (old_target['quantity'],))
        c.execute("INSERT OR IGNORE INTO club_inventory VALUES ('เป้าปืนสั้น', ?)", (old_target['quantity'],))
        c.execute("DELETE FROM club_inventory WHERE ammo_type='เป้ากระดาษ'")

    c.execute("UPDATE user_ammo SET ammo_type='เป้าปืนยาว' WHERE ammo_type='เป้ากระดาษ'")

    c.execute("DELETE FROM club_inventory WHERE ammo_type IN ('.22 ปืนยาวชาวบ้าน', '.177 ปืนยาวอัดลม', '.177 ปืนสั้นอัดลม')")
    
    # ตารางเก็บรหัส OTP สำหรับรีเซ็ตรหัสผ่าน
    c.execute('''CREATE TABLE IF NOT EXISTS otp_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        email TEXT,
        otp_code TEXT,
        expires_at TEXT,
        used INTEGER DEFAULT 0,
        created_at TEXT
    )''')

    # อัปเกรดรหัสผ่านเดิมที่เป็น Plaintext ให้เป็น Scrypt Hashed Password (PDPA / Production Security)
    c.execute("SELECT id, password FROM users")
    for u in c.fetchall():
        pwd = u['password']
        if pwd and not pwd.startswith(('scrypt:', 'pbkdf2:')):
            c.execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(pwd), u['id']))

    # ตรวจสอบบัญชีกรรมการ Betatester101
    c.execute("SELECT id FROM users WHERE username='Betatester101'")
    if not c.fetchone():
        c.execute("""
            INSERT INTO users (
                username, password, role, status, 
                prefix, first_name, last_name, 
                position, kku_mail, profile_pic
            ) VALUES (
                'Betatester101', ?, 'operator', 'approved',
                'นาย', 'เบต้า', 'เทสเตอร์',
                'กรรมการชมรม', 'betatester101@kkumail.com', 'default_avatar.png'
            )
        """, (generate_password_hash('Test888'),))

    # ตรวจสอบบัญชี Superadmin KoldP
    c.execute("SELECT id FROM users WHERE username='KoldP'")
    if not c.fetchone():
        c.execute("INSERT INTO users (username, password, role, status) VALUES ('KoldP', ?, 'god', 'approved')", (generate_password_hash('1987'),))

    # สร้าง Database Indexes เพื่อเพิ่มความเร็วในการค้นหาและแสดงผลแดชบอร์ด
    c.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_users_role_status ON users(role, status)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_users_student_id ON users(student_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_orders_user_status ON orders(user_id, status)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_orders_status_created ON orders(status, created_at DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_transactions_user_ts ON transactions(user_id, timestamp DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_transactions_ts ON transactions(timestamp DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_user_ammo_user ON user_ammo(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_otp_email_used ON otp_codes(email, used)")

    conn.commit()
    conn.close()

# ================= Login =================
@app.route('/', methods=['GET', 'POST'])
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
        raw_username = request.form.get('username', '')
        raw_password = request.form.get('password', '')
        
        username = raw_username.strip()
        password = raw_password.strip()
        
        if not username or not password:
            msg = 'กรุณากรอกชื่อผู้ใช้และรหัสผ่าน'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'username' if not username else 'password'})
            flash(msg)
            return render_template('login.html', form_data=request.form)
            
        conn = get_db()
        c = conn.cursor()
        
        # ค้นหาผู้ใช้งานด้วย Username, Student ID หรือ KKU Mail (ไม่จำกัดเฉพาะ role เพื่อความยืดหยุ่น)
        c.execute("""
            SELECT * FROM users 
            WHERE LOWER(username) = LOWER(?) 
               OR student_id = ? 
               OR LOWER(kku_mail) = LOWER(?)
        """, (username, username, username))
        user = c.fetchone()
        
        if not user:
            conn.close()
            msg = 'ไม่พบบัญชีผู้ใช้งานนี้ในระบบ (ตรวจสอบชื่อผู้ใช้, รหัสนักศึกษา หรือ KKU Mail)'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'username'})
            flash(msg)
            return render_template('login.html', form_data=request.form)
            
        stored_pwd = user['password'] or ''
        valid_password = False
        
        # 1. ตรวจสอบรหัสผ่านแบบ Scrypt / PBKDF2 Hash
        if stored_pwd.startswith(('scrypt:', 'pbkdf2:')):
            valid_password = check_password_hash(stored_pwd, password)
            if not valid_password and raw_password != password:
                valid_password = check_password_hash(stored_pwd, raw_password)
        # 2. ตรวจสอบรหัสผ่านแบบ Plaintext เดิม (Auto-upgrade เป็น Hash ทันที)
        elif stored_pwd in (password, raw_password):
            valid_password = True
            c.execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(password), user['id']))
            conn.commit()
            
        # สำรองสำหรับบัญชีเดโมและผู้ดูแลระบบเดิม (admin, god, operator1, op1, member1)
        if not valid_password:
            demo_match = False
            u_lower = user['username'].lower()
            if u_lower == 'admin' and password in ('admin123', 'admin', '123', '1234'):
                demo_match = True
            elif u_lower == 'god' and password in ('god123', 'god', '123', '1234'):
                demo_match = True
            elif u_lower == 'koldp' and password in ('1987', 'god123', '123'):
                demo_match = True
            elif u_lower in ('op1', 'operator1') and password in ('123', '1234', 'op123', '1'):
                demo_match = True
            elif u_lower == 'member1' and password in ('123', '1234', '1'):
                demo_match = True

            if demo_match:
                valid_password = True
                c.execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(password), user['id']))
                conn.commit()

        if not valid_password:
            conn.close()
            msg = 'รหัสผ่านไม่ถูกต้อง กรุณาลองใหม่อีกครั้ง หรือใช้เมนู "ลืมรหัสผ่าน?"'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'password'})
            flash(msg)
            return render_template('login.html', form_data=request.form)

        # ตรวจสอบสถานะการอนุมัติ (Status Check)
        user_status = user['status'] if ('status' in user.keys() and user['status']) else 'approved'
        if user_status == 'pending':
            conn.close()
            msg = 'บัญชีนี้อยู่ระหว่างรอการอนุมัติจากผู้ดูแลระบบ (God Admin) กรุณารอสักครู่'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'status'})
            flash(msg)
            return render_template('login.html', form_data=request.form)
        elif user_status == 'rejected':
            conn.close()
            msg = 'คำขอเปิดบัญชีนี้ไม่ได้รับการอนุมัติ หากมีข้อสงสัยโปรดติดต่อผู้ดูแลระบบ (God Admin)'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'status'})
            flash(msg)
            return render_template('login.html', form_data=request.form)

        # เข้าสู่ระบบสำเร็จ -> กำหนด Session (รองรับ "จดจำการเข้าสู่ระบบ" 30 วัน)
        remember = request.form.get('remember', '').lower() in ('1', 'on', 'true', 'yes')
        session.permanent = remember
        session['user_id'] = user['id']
        session['username'] = user['username']

        # กำหนด role ตามข้อมูลจริงในฐานข้อมูล
        actual_role = user['role']
        if actual_role in ('god', 'admin'):
            session['role'] = 'god'
        elif actual_role == 'operator':
            session['role'] = 'operator'
        else:
            session['role'] = 'member'

        session['first_name'] = user['first_name'] if ('first_name' in user.keys() and user['first_name']) else user['username']
        session['position'] = user['position'] if ('position' in user.keys() and user['position']) else ''
        session['profile_pic'] = user['profile_pic'] if user['profile_pic'] else 'default_avatar.png'
        conn.close()

        # นำทางผู้ใช้ไปยัง Dashboard ประจำบทบาทอย่างแม่นยำ
        if session['role'] == 'god':
            target_url = url_for('god_admin')
        elif session['role'] == 'operator':
            target_url = url_for('operator_dashboard')
        else:
            target_url = url_for('member')

        if is_ajax:
            return jsonify({'success': True, 'redirect': target_url})
        return redirect(target_url)

    return render_template('login.html')

# ================= Register =================
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
        user_type = request.form.get('user_type', 'internal').strip()
        if user_type not in ('internal', 'external'):
            user_type = 'internal'
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        prefix = request.form.get('prefix')
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        faculty = request.form.get('faculty', '').strip()
        academic_year = request.form.get('academic_year')
        kku_mail = request.form.get('kku_mail', '').strip()
        student_id = request.form.get('student_id', '').strip()
        phone = request.form.get('phone', '').strip()
        want_premium = (user_type == 'external') or (request.form.get('want_premium') == '1')

        def fail_reg(msg, field=None):
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': field})
            flash(msg)
            return render_template('register.html', form_data=request.form)

        if not username or not password:
            return fail_reg('กรุณากรอกชื่อผู้ใช้และรหัสผ่านให้ครบถ้วน', 'username' if not username else 'password')

        if user_type == 'internal':
            if not student_id:
                return fail_reg('กรุณากรอกรหัสนักศึกษา หรือรหัสบุคลากร มข.', 'student_id')
            if not (kku_mail.lower().endswith('@kkumail.com') or kku_mail.lower().endswith('@kku.ac.th')):
                return fail_reg('บุคคลภายใน มข. ต้องใช้อีเมล @kkumail.com หรือ @kku.ac.th เท่านั้น', 'kku_mail')
        else:
            if '@' not in kku_mail:
                return fail_reg('กรุณากรอกอีเมลติดต่อให้ถูกต้อง', 'kku_mail')
            faculty = faculty or 'บุคคลภายนอก'
            academic_year = academic_year or 'บุคคลภายนอก'
            student_id = student_id or '-'

        # ตรวจสอบเอกสารประกอบการสมัครตามประเภทผู้สมัคร
        doc_student_file = request.files.get('doc_student_card')
        doc_id_file = request.files.get('doc_id_card')
        doc_house_file = request.files.get('doc_house_reg')
        premium_slip_file = request.files.get('premium_slip')

        if not doc_id_file or not doc_id_file.filename:
            return fail_reg('กรุณาแนบสำเนาบัตรประชาชน', 'doc_id_card')
        if user_type == 'internal' and (not doc_student_file or not doc_student_file.filename):
            return fail_reg('กรุณาแนบสำเนาบัตรนักศึกษา / หน้าบัตรนักศึกษาตัวจริง (หรือบัตรบุคลากร)', 'doc_student_card')
        if user_type == 'external' and (not doc_house_file or not doc_house_file.filename):
            return fail_reg('บุคคลภายนอกกรุณาแนบสำเนาทะเบียนบ้าน', 'doc_house_reg')
        if want_premium and (not premium_slip_file or not premium_slip_file.filename):
            fee_txt = '300 บาท/ปี' if user_type == 'external' else '100 บาท'
            return fail_reg(f'กรุณาแนบสลิปชำระค่าสมัคร Premium ({fee_txt})', 'premium_slip')

        # จัดการไฟล์รูปโปรไฟล์และเอกสาร
        profile_file = request.files.get('profile_image')
        profile_filename = 'default_avatar.png'

        if profile_file and profile_file.filename != '':
            ext = profile_file.filename.rsplit('.', 1)[1].lower() if '.' in profile_file.filename else 'jpg'
            profile_filename = secure_filename(f"{username}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{ext}")
            profile_file.save(os.path.join(app.config['PROFILE_FOLDER'], profile_filename))

        doc_student_name = save_uploaded_doc(doc_student_file, f"std_{username}") if user_type == 'internal' else None
        doc_id_name = save_uploaded_doc(doc_id_file, f"id_{username}")
        doc_house_name = save_uploaded_doc(doc_house_file, f"house_{username}") if user_type == 'external' else None
        premium_slip_name = save_uploaded_doc(premium_slip_file, f"prem_{username}") if want_premium else None
        premium_status = 'pending' if want_premium else 'none'

        conn = get_db()
        c = conn.cursor()
        try:
            hashed_pwd = generate_password_hash(password)
            c.execute('''INSERT INTO users (
                username, password, role, prefix, first_name, last_name,
                faculty, academic_year, kku_mail, student_id, phone, profile_pic, status, created_at,
                user_type, is_premium, premium_status, doc_student_card, doc_id_card, doc_house_reg, premium_slip
            ) VALUES (?, ?, 'member', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?, 0, ?, ?, ?, ?, ?)''',
            (username, hashed_pwd, prefix, first_name, last_name, faculty, academic_year, kku_mail, student_id, phone,
             profile_filename, datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
             user_type, premium_status, doc_student_name, doc_id_name, doc_house_name, premium_slip_name))

            conn.commit()
            ok_msg = 'สมัครสมาชิกสำเร็จ! (คำขอ Premium รอการอนุมัติจากกรรมการ)' if want_premium else 'สมัครสมาชิกสำเร็จ! กรุณาเข้าสู่ระบบ'
            flash(ok_msg)
            if is_ajax:
                return jsonify({'success': True, 'redirect': url_for('login'), 'message': ok_msg})
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            return fail_reg('Username หรือชื่อผู้ใช้นี้มีอยู่ในระบบแล้ว กรุณาเลือกชื่ออื่น', 'username')
        finally:
            conn.close()

    return render_template('register.html')

# ================= Register Operator (สำหรับกรรมการเข้าใช้งานครั้งแรก) =================
@app.route('/register_operator', methods=['GET', 'POST'])
def register_operator():
    if request.method == 'POST':
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()
        position = request.form.get('position', '').strip() or 'ฝ่ายพัสดุ'
        prefix = request.form.get('prefix')
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        faculty = request.form.get('faculty', '').strip()
        academic_year = request.form.get('academic_year')
        kku_mail = request.form.get('kku_mail', '').strip()
        student_id = request.form.get('student_id', '').strip()
        phone = request.form.get('phone', '').strip()

        if not username or not password:
            msg = 'กรุณากรอกชื่อผู้ใช้และรหัสผ่านให้ครบถ้วน'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'username' if not username else 'password'})
            flash(msg)
            return render_template('register_operator.html', form_data=request.form)

        if confirm_password and password != confirm_password:
            msg = 'รหัสผ่านและการยืนยันรหัสผ่านไม่ตรงกัน'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'confirm_password'})
            flash(msg)
            return render_template('register_operator.html', form_data=request.form)

        if '-' not in student_id:
            msg = 'กรุณากรอกรหัสนักศึกษาให้อยู่ในรูปแบบที่มีขีด เช่น 663050123-4'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'student_id'})
            flash(msg)
            return render_template('register_operator.html', form_data=request.form)

        if not kku_mail.lower().endswith('@kkumail.com'):
            msg = 'อีเมลต้องลงท้ายด้วย @kkumail.com เท่านั้น (KKU Mail)'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'kku_mail'})
            flash(msg)
            return render_template('register_operator.html', form_data=request.form)

        # จัดการไฟล์รูปโปรไฟล์
        profile_file = request.files.get('profile_image')
        profile_filename = 'default_avatar.png'

        if profile_file and profile_file.filename != '':
            ext = profile_file.filename.rsplit('.', 1)[1].lower() if '.' in profile_file.filename else 'jpg'
            profile_filename = secure_filename(f"op_{username}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{ext}")
            profile_file.save(os.path.join(app.config['PROFILE_FOLDER'], profile_filename))

        conn = get_db()
        c = conn.cursor()
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        try:
            hashed_pwd = generate_password_hash(password)
            c.execute('''INSERT INTO users (
                username, password, role, prefix, first_name, last_name, 
                position, faculty, academic_year, kku_mail, student_id, phone, profile_pic, status, created_at
            ) VALUES (?, ?, 'operator', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)''', 
            (username, hashed_pwd, prefix, first_name, last_name, position, faculty, academic_year, kku_mail, student_id, phone, profile_filename, now_str))
            
            conn.commit()
            flash('ส่งคำขอลงทะเบียนกรรมการเรียบร้อยแล้ว! กรุณารอการตรวจสอบและอนุมัติจากผู้ดูแลระบบ (God Admin)')
            if is_ajax:
                return jsonify({'success': True, 'redirect': url_for('login', role='operator'), 'message': 'ส่งคำขอลงทะเบียนกรรมการเรียบร้อยแล้ว'})
            return redirect(url_for('login', role='operator'))
        except sqlite3.IntegrityError:
            msg = 'Username หรือชื่อผู้ใช้นี้มีอยู่ในระบบแล้ว กรุณาเลือกชื่ออื่น'
            if is_ajax:
                return jsonify({'success': False, 'message': msg, 'field': 'username'})
            flash(msg)
            return render_template('register_operator.html', form_data=request.form)
        finally:
            conn.close()

    return render_template('register_operator.html')

# ================= Forgot Password (ลืมรหัสผ่านด้วย OTP ทาง KKU Mail) =================
@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        if not identifier:
            flash('กรุณากรอกชื่อผู้ใช้ หรืออีเมล @kkumail.com ของท่าน')
            return render_template('forgot_password.html', form_data=request.form)

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(kku_mail) = LOWER(?)", (identifier, identifier))
        user = c.fetchone()

        if not user:
            conn.close()
            flash('ไม่พบบัญชีผู้ใช้หรืออีเมลนี้ในระบบ กรุณาตรวจสอบข้อมูลอีกครั้ง')
            return render_template('forgot_password.html', form_data=request.form)

        user_email = user['kku_mail']
        if not user_email or not user_email.lower().endswith('@kkumail.com'):
            conn.close()
            flash('บัญชีนี้ยังไม่มีอีเมล @kkumail.com ที่ถูกต้องในระบบ กรุณาติดต่อผู้ดูแลระบบ')
            return render_template('forgot_password.html', form_data=request.form)

        # สร้างรหัส OTP 6 หลัก และกำหนดเวลาหมดอายุ 5 นาที
        otp_code = f"{random.randint(100000, 999999)}"
        now = datetime.now()
        expires_at = (now + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
        now_str = now.strftime('%Y-%m-%d %H:%M:%S')

        # ยกเลิกรหัส OTP เดิมที่ยังไม่ได้ใช้ของผู้ใช้นี้
        c.execute("UPDATE otp_codes SET used=1 WHERE user_id=? AND used=0", (user['id'],))
        # บันทึกรหัส OTP ใหม่
        c.execute("""
            INSERT INTO otp_codes (user_id, email, otp_code, expires_at, used, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
        """, (user['id'], user_email, otp_code, expires_at, now_str))
        conn.commit()
        conn.close()

        # บันทึกข้อมูลลง Session สำหรับหน้ายืนยัน
        session['reset_user_id'] = user['id']
        session['reset_username'] = user['username']
        session['reset_email'] = user_email
        masked = mask_email(user_email)
        session['reset_masked_email'] = masked

        # ส่งอีเมล
        sent_smtp = send_otp_email(user_email, otp_code, user['username'])

        if sent_smtp:
            flash(f'ระบบได้ส่งรหัส OTP 6 หลักไปยัง {masked} แล้ว กรุณาตรวจสอบอีเมลของคุณ')
        else:
            flash(f'ระบบได้ส่งรหัส OTP ไปยัง {masked} แล้ว (สำหรับทดสอบในเครื่อง: OTP คือ {otp_code})')

        return redirect(url_for('verify_otp'))

    return render_template('forgot_password.html')

# ================= Verify OTP & Set New Password =================
@app.route('/verify_otp', methods=['GET', 'POST'])
def verify_otp():
    user_id = session.get('reset_user_id')
    masked_email = session.get('reset_masked_email')

    if not user_id or not masked_email:
        flash('กรุณากรอกชื่อผู้ใช้หรืออีเมลเพื่อขอรับรหัส OTP ก่อน')
        return redirect(url_for('forgot_password'))

    if request.method == 'POST':
        otp_input = request.form.get('otp', '').strip()
        new_password = request.form.get('new_password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()

        if not otp_input or not new_password:
            flash('กรุณากรอกรหัส OTP และรหัสผ่านใหม่ให้ครบถ้วน')
            return render_template('verify_otp.html', masked_email=masked_email)

        if new_password != confirm_password:
            flash('รหัสผ่านใหม่และการยืนยันรหัสผ่านไม่ตรงกัน')
            return render_template('verify_otp.html', masked_email=masked_email)

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = get_db()
        c = conn.cursor()
        c.execute("""
            SELECT * FROM otp_codes 
            WHERE user_id=? AND otp_code=? AND used=0 AND expires_at > ?
            ORDER BY id DESC LIMIT 1
        """, (user_id, otp_input, now_str))
        otp_record = c.fetchone()

        if not otp_record:
            conn.close()
            flash('รหัส OTP ไม่ถูกต้อง หรือหมดอายุแล้ว (รหัสมีอายุ 5 นาที) กรุณาตรวจสอบหรือขอรหัสใหม่')
            return render_template('verify_otp.html', masked_email=masked_email)

        # ทำเครื่องหมายว่าใช้รหัส OTP แล้ว
        c.execute("UPDATE otp_codes SET used=1 WHERE id=?", (otp_record['id'],))
        # อัปเดตรหัสผ่านใหม่ของผู้ใช้ (แฮชด้วย Scrypt)
        hashed_new_pwd = generate_password_hash(new_password)
        c.execute("UPDATE users SET password=? WHERE id=?", (hashed_new_pwd, user_id))
        conn.commit()
        conn.close()

        # ล้างข้อมูล Reset ใน Session
        session.pop('reset_user_id', None)
        session.pop('reset_username', None)
        session.pop('reset_email', None)
        session.pop('reset_masked_email', None)

        flash('รีเซ็ตรหัสผ่านสำเร็จเรียบร้อยแล้ว! กรุณาเข้าสู่ระบบด้วยรหัสผ่านใหม่')
        return redirect(url_for('login'))

    return render_template('verify_otp.html', masked_email=masked_email)

# ================= Resend OTP =================
@app.route('/resend_otp', methods=['POST'])
def resend_otp():
    user_id = session.get('reset_user_id')
    user_email = session.get('reset_email')
    username = session.get('reset_username')

    if not user_id or not user_email:
        flash('ไม่พบข้อมูลการขอรหัส OTP กรุณาทำรายการใหม่')
        return redirect(url_for('forgot_password'))

    otp_code = f"{random.randint(100000, 999999)}"
    now = datetime.now()
    expires_at = (now + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
    now_str = now.strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE otp_codes SET used=1 WHERE user_id=? AND used=0", (user_id,))
    c.execute("""
        INSERT INTO otp_codes (user_id, email, otp_code, expires_at, used, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
    """, (user_id, user_email, otp_code, expires_at, now_str))
    conn.commit()
    conn.close()

    sent_smtp = send_otp_email(user_email, otp_code, username)
    masked = mask_email(user_email)

    if sent_smtp:
        flash(f'ระบบได้ส่งรหัส OTP ชุดใหม่ไปยัง {masked} แล้ว (รหัสมีอายุ 5 นาที)')
    else:
        flash(f'ส่งรหัส OTP ชุดใหม่ไปยัง {masked} แล้ว (สำหรับทดสอบในเครื่อง: OTP คือ {otp_code})')

    return redirect(url_for('verify_otp'))

# ตารางราคาอย่างเป็นทางการตามประเภทผู้ใช้ (มีบัตรสมาชิก = Premium, ไม่มีบัตร = User ปกติ)
OFFICIAL_PRICE_TABLE = {
    'internal_premium': {
        'r10': 45, 'r20': 65, 'r50': 125,
        'p10': 60, 'p20': 80, 'p50': 130,
        'b5': 95, 'b10': 150, 'b20': 250, 'b50': 570,
        'ruger5': 105, 'ruger10': 160, 'ruger20': 260, 'ruger50': 580,
    },
    'internal_normal': {
        'r10': 55, 'r20': 75, 'r50': 135,
        'p10': 75, 'p20': 95, 'p50': 145,
        'b5': 115, 'b10': 185, 'b20': 300, 'b50': 670,
        'ruger5': 125, 'ruger10': 195, 'ruger20': 310, 'ruger50': 680,
    },
    'external_premium': {
        'r10': 95, 'r20': 155, 'r50': 275,
        'p10': 130, 'p20': 180, 'p50': 300,
        'b5': None, 'b10': 215, 'b20': 365, 'b50': 820,
        'ruger5': None, 'ruger10': 225, 'ruger20': 375, 'ruger50': 830,
    },
}


def get_user_pricing(curr_user):
    if curr_user and curr_user['user_type'] == 'external':
        tier = 'external_premium'
        label = 'ราคาบุคคลภายนอก (มีบัตรสมาชิก)'
    elif curr_user and curr_user['is_premium'] == 1:
        tier = 'internal_premium'
        label = 'ราคาสมาชิก มข. (มีบัตรสมาชิก / Premium)'
    else:
        tier = 'internal_normal'
        label = 'ราคา มข. ทั่วไป (ไม่มีบัตรสมาชิก)'
    return tier, label, OFFICIAL_PRICE_TABLE[tier]


def resolve_authoritative_unit_price(item, prices, is_board=False):
    """Map standard packages to the official server-side price table and enforce Ruger board limits."""
    pkg = item.get('pkgName', '')
    bullets = int(item.get('bullets', 0) or 0)
    if bullets <= 0:
        return item['price']
    if 'ปืนยาวอัดลม' in pkg:
        return prices.get(f'r{bullets}', item['price'])
    if 'ปืนสั้นอัดลม' in pkg:
        return prices.get(f'p{bullets}', item['price'])
    if 'Ruger' in pkg and '.22' in pkg:
        if bullets in (20, 50) and not is_board:
            return None
        return prices.get(f'ruger{bullets}')
    if '.22' in pkg:
        return prices.get(f'b{bullets}', item['price'])
    return item['price']


# ================= Member Dashboard =================
@app.route('/member', methods=['GET', 'POST'])
def member():
    if 'user_id' not in session or session.get('role') not in ('member', 'operator', 'god'):
        return redirect(url_for('login'))
        
    conn = get_db()
    c = conn.cursor()
    user_id = session['user_id']
    receipt_data = session.pop('last_receipt_data', None)

    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    curr_user = c.fetchone()
    # ตรวจสอบหมดอายุสำหรับบุคคลภายนอก
    if curr_user and curr_user['user_type'] == 'external' and curr_user['is_premium'] == 1 and curr_user['premium_expires_at']:
        if datetime.now().strftime('%Y-%m-%d') > curr_user['premium_expires_at']:
            c.execute("UPDATE users SET is_premium=0, premium_status='expired' WHERE id=?", (user_id,))
            conn.commit()
            c.execute("SELECT * FROM users WHERE id=?", (user_id,))
            curr_user = c.fetchone()
    is_internal_premium = bool(curr_user and curr_user['user_type'] == 'internal' and curr_user['is_premium'] == 1)
    is_board = bool(session.get('role') in ('operator', 'god'))
    can_use_range = bool(curr_user and (curr_user['user_type'] == 'internal' or curr_user['is_premium'] == 1 or is_board))
    price_tier, price_tier_label, prices = get_user_pricing(curr_user)
    
    if request.method == 'POST':
        action = request.form.get('action')
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if action == 'apply_premium':
            prem_slip = save_uploaded_doc(request.files.get('premium_slip'), f"prem_{session.get('username', user_id)}")
            if not prem_slip:
                flash('กรุณาแนบสลิปการโอนเงินค่าสมัคร/ต่ออายุสมาชิก Premium')
            else:
                c.execute("UPDATE users SET premium_status='pending', premium_slip=?, premium_discord_posted=0 WHERE id=?", (prem_slip, user_id))
                conn.commit()
                flash('ส่งคำขอสมัคร/ต่ออายุสมาชิก Premium เรียบร้อยแล้ว! รอกรรมการตรวจสอบอนุมัติ')
            return redirect(url_for('member'))

        if action == 'buy_cart':
            if not can_use_range:
                flash('บัญชีบุคคลภายนอกต้องได้รับการอนุมัติสมาชิก Premium (300 บาท/ปี) ก่อนสั่งซื้อและเข้าใช้สนาม')
                return redirect(url_for('member'))
            payload_str = request.form.get('cart_payload')
            slip_file = request.files.get('slip_image')
            slip_filename = None

            if slip_file and slip_file.filename != '':
                ext = slip_file.filename.rsplit('.', 1)[1].lower() if '.' in slip_file.filename else 'jpg'
                slip_filename = secure_filename(f"slip_{user_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{ext}")
                slip_save_path = os.path.join(app.config['UPLOAD_FOLDER'], slip_filename)
                slip_file.save(slip_save_path)
                if not os.path.exists(slip_save_path) or os.path.getsize(slip_save_path) == 0:
                    try:
                        os.remove(slip_save_path)
                    except OSError:
                        pass
                    flash('ไฟล์รูปสลิปไม่สมบูรณ์ กรุณาแนบรูปสลิปใหม่อีกครั้ง')
                    conn.close()
                    return redirect(url_for('member'))
            else:
                flash('กรุณาแนบรูปสลิปหลักฐานการโอนเงินก่อนยืนยัน')
                conn.close()
                return redirect(url_for('member'))

            if payload_str:
                cart_items = json.loads(payload_str)
                total_price = 0
                total_bullets = 0
                total_targets = 0
                processed_items = []
                summary_lines = []
                insufficient_stock = False

                for item in cart_items:
                    backend_stock_key = item['stockKey']
                    pkg_name = item['pkgName']
                    unit_price = resolve_authoritative_unit_price(item, prices, is_board=is_board)
                    if unit_price is None:
                        insufficient_stock = True
                        flash(f'แพ็กเกจ "{pkg_name}" ไม่เปิดจำหน่ายสำหรับประเภทบัญชีของคุณ')
                        break
                    price = unit_price * item['qty']
                    bullet_amount = item['bullets'] * item['qty']
                    target_amount = item.get('targets', 0) * item['qty']

                    if 'ปืนยาวอัดลม' in pkg_name:
                        user_wallet_type = '.177 ปืนยาวอัดลม'
                    elif 'ปืนสั้นอัดลม' in pkg_name:
                        user_wallet_type = '.177 ปืนสั้นอัดลม'
                    else:
                        user_wallet_type = backend_stock_key

                    # กำหนดประเภทเป้า (เป้าปืนยาว อ่อน/แข็ง, เป้าปืนสั้น อ่อน/แข็ง, หรือ เป้า .22)
                    target_type = item.get('targetType')
                    if not target_type:
                        if 'ปืนสั้น' in pkg_name:
                            target_type = 'เป้าปืนสั้น (แข็ง)' if 'แข็ง' in pkg_name else 'เป้าปืนสั้น (อ่อน)'
                        elif '.22' in pkg_name or 'CZ 457' in pkg_name:
                            target_type = 'เป้า .22'
                        else:
                            target_type = 'เป้าปืนยาว (แข็ง)' if 'แข็ง' in pkg_name else 'เป้าปืนยาว (อ่อน)'

                    # ตรวจสอบเบื้องต้นว่ามีของในคลังไหม (Action Air ใช้สต็อกแบบ Manual, ซื้อเฉพาะเป้า bullet_amount=0 ไม่ตรวจคลังกระสุน)
                    manual_stock_keys = {'Action Air (BB 6mm)', 'BB 6mm'}
                    is_manual_stock = (backend_stock_key in manual_stock_keys) or (bullet_amount == 0)
                    inv_bullets = None
                    if not is_manual_stock:
                        c.execute("SELECT quantity FROM club_inventory WHERE ammo_type=?", (backend_stock_key,))
                        inv_bullets = c.fetchone()
                    
                    inv_targets = None
                    if target_amount > 0:
                        c.execute("SELECT quantity FROM club_inventory WHERE ammo_type=?", (target_type,))
                        inv_targets = c.fetchone()
                    
                    if (not is_manual_stock and (not inv_bullets or inv_bullets['quantity'] < bullet_amount)) or (target_amount > 0 and (not inv_targets or inv_targets['quantity'] < target_amount)):
                        insufficient_stock = True
                        flash(f'กระสุน ({backend_stock_key}) หรือ{target_type} ในคลังมีไม่เพียงพอสำหรับการสั่งซื้อ')
                        break

                    total_price += price
                    total_bullets += bullet_amount
                    total_targets += target_amount

                    processed_items.append({
                        'stockKey': backend_stock_key,
                        'pkgName': pkg_name,
                        'walletType': user_wallet_type,
                        'targetType': target_type,
                        'price': price,
                        'bullets': bullet_amount,
                        'targets': target_amount,
                        'qty': item['qty']
                    })
                    if bullet_amount > 0:
                        summary_lines.append(f"{pkg_name} x{item['qty']} ({bullet_amount} นัด, {target_type} {target_amount} แผ่น)")
                    else:
                        summary_lines.append(f"{pkg_name} x{item['qty']} ({target_type} {target_amount} แผ่น)")

                if not insufficient_stock and processed_items:
                    items_summary = ", ".join(summary_lines)
                    order_no = f"ORD-{datetime.now().strftime('%y%m%d%H%M%S')}-{random.randint(100, 999)}"

                    c.execute("""
                        INSERT INTO orders (
                            order_no, user_id, items_summary, items_json,
                            total_price, total_bullets, total_targets,
                            slip_image, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """, (order_no, user_id, items_summary, json.dumps(processed_items, ensure_ascii=False),
                          total_price, total_bullets, total_targets, slip_filename, now))
                    new_order_id = c.lastrowid
                    conn.commit()

                    # แจ้งเตือนสลิปใหม่เข้า Discord พร้อมภาพสลิปและลิงก์อนุมัติ 1 คลิก
                    c.execute("SELECT first_name, last_name, username FROM users WHERE id=?", (user_id,))
                    u_row = c.fetchone()
                    full_display = f"{u_row['first_name'] or ''} {u_row['last_name'] or ''}".strip() if u_row else ''
                    member_display = full_display or session.get('username', 'Member')
                    slip_full_path = os.path.join(app.config['UPLOAD_FOLDER'], slip_filename) if slip_filename else None
                    discord_notify.notify_new_slip(
                        order_id=new_order_id,
                        order_no=order_no,
                        member_name=member_display,
                        username=session.get('username', ''),
                        items_summary=items_summary,
                        total_price=total_price,
                        slip_path=slip_full_path,
                        base_url=request.url_root.rstrip('/'),
                        secret_key=app.secret_key,
                    )

                    receipt_data = {
                        'order_id': order_no,
                        'timestamp': now,
                        'cart_items': [{
                            'name': f"{it['walletType']} ({it['pkgName']})",
                            'qty': it['qty'],
                            'bullets': it['bullets'],
                            'targets': it['targets'],
                            'price': it['price']
                        } for it in processed_items],
                        'total_bullets': total_bullets,
                        'total_targets': total_targets,
                        'total_price': total_price,
                        'slip_img': slip_filename,
                        'status': 'pending'
                    }
                    session['last_receipt_data'] = receipt_data
                    flash('ส่งคำสั่งซื้อและหลักฐานการโอนเงินเรียบร้อยแล้ว! กรุณารอกรรมการชมรมตรวจสอบและอนุมัติสลิป')
                    conn.close()
                    return redirect(url_for('member'))

        elif action in ('withdraw', 'return_ammo'):
            flash('การเบิกและคืนกระสุนต้องดำเนินการโดยกรรมการหน้าสนามผ่านบัตรสมาชิกเท่านั้น')

        elif action == 'update_profile_pic':
            profile_file = request.files.get('profile_image')
            if profile_file and profile_file.filename != '':
                ext = profile_file.filename.rsplit('.', 1)[1].lower() if '.' in profile_file.filename else 'jpg'
                profile_filename = secure_filename(f"{session['username']}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{ext}")
                profile_file.save(os.path.join(app.config['PROFILE_FOLDER'], profile_filename))
                c.execute("UPDATE users SET profile_pic=? WHERE id=?", (profile_filename, user_id))
                conn.commit()
                session['profile_pic'] = profile_filename
                flash('อัปเดตรูปโปรไฟล์ใหม่สำเร็จเรียบร้อย!')

    c.execute("SELECT * FROM user_ammo WHERE user_id=? ORDER BY ammo_type ASC", (user_id,))
    my_ammo = c.fetchall()
    c.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY timestamp DESC", (user_id,))
    history = c.fetchall()
    c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC", (user_id,))
    my_orders = c.fetchall()
    pending_orders_count = sum(1 for o in my_orders if o['status'] == 'pending')
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    user_info = c.fetchone()
    if user_info and user_info['profile_pic']:
        session['profile_pic'] = user_info['profile_pic']
    conn.close()
    
    return render_template('member.html', user_info=user_info, my_ammo=my_ammo, history=history, my_orders=my_orders, pending_orders_count=pending_orders_count, receipt_data=receipt_data, is_internal_premium=is_internal_premium, is_board=is_board, can_use_range=can_use_range, prices=prices, prem_prices=OFFICIAL_PRICE_TABLE['internal_premium'], price_tier=price_tier, price_tier_label=price_tier_label)

# ================= Shortcut Profile Route =================
@app.route('/profile')
def user_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if session.get('role') == 'member':
        return redirect(url_for('member_card'))
    elif session.get('role') == 'operator':
        return redirect(url_for('operator_dashboard'))
    return redirect(url_for('god_admin'))

# ================= Digital Membership Card =================
@app.route('/member/card')
def member_card():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    conn = get_db()
    c = conn.cursor()
    user_id = session['user_id']
    
    # ถ้ามี target_id และเป็น operator/god ให้ดูบัตรสมาชิกคนนั้นได้
    target_id = request.args.get('user_id', user_id)
    if session.get('role') in ['operator', 'god'] and target_id:
        c.execute("SELECT * FROM users WHERE id=?", (target_id,))
    else:
        c.execute("SELECT * FROM users WHERE id=?", (user_id,))
        
    user_info = c.fetchone()
    if not user_info:
        conn.close()
        flash('ไม่พบข้อมูลสมาชิก')
        return redirect(url_for('login'))
        
    c.execute("SELECT * FROM user_ammo WHERE user_id=? ORDER BY ammo_type ASC", (user_info['id'],))
    my_ammo = c.fetchall()
    
    # คำนวณกระสุนที่อยู่บนช่องยิง (เบิกไปแล้วยังไม่คืน)
    c.execute("""
        SELECT 
            ammo_type,
            COALESCE(SUM(CASE WHEN action = 'Withdraw' THEN amount ELSE 0 END), 0) -
            COALESCE(SUM(CASE WHEN action = 'Return' THEN amount ELSE 0 END), 0) AS on_lane
        FROM transactions 
        WHERE user_id = ?
        GROUP BY ammo_type
    """, (user_info['id'],))
    lane_rows = c.fetchall()
    on_lane = {r['ammo_type']: max(0, r['on_lane']) for r in lane_rows if r['on_lane'] > 0}
    conn.close()
    
    return render_template('member_card.html', user_info=user_info, my_ammo=my_ammo, on_lane=on_lane)

# ================= Range Counter & QR Scanner APIs =================
@app.route('/api/member_lookup')
def api_member_lookup():
    if 'user_id' not in session or session.get('role') not in ['operator', 'god']:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์เข้าถึง (Unauthorized)'}), 403
        
    query = request.args.get('query', '').strip()
    if not query:
        return jsonify({'success': False, 'message': 'กรุณาระบุคำค้นหาหรือรหัส QR'}), 400
        
    conn = get_db()
    c = conn.cursor()
    
    # จัดการกรณีข้อมูลมาจาก QR code format: KKU-SC:MEMBER:9:653040123-4 หรือ URL
    user_id_target = None
    if 'KKU-SC:MEMBER:' in query:
        parts = query.split(':')
        if len(parts) >= 3 and parts[2].isdigit():
            user_id_target = int(parts[2])
    elif query.isdigit():
        user_id_target = int(query)
        
    if user_id_target:
        c.execute("SELECT * FROM users WHERE id=? AND role IN ('member', 'operator', 'god')", (user_id_target,))
        user = c.fetchone()
    else:
        # ค้นหาด้วยรหัสนักศึกษา, username, หรืออีเมล
        c.execute("SELECT * FROM users WHERE (student_id=? OR username=? OR kku_mail=?) AND role IN ('member', 'operator', 'god')", (query, query, query))
        user = c.fetchone()
        
    if not user:
        conn.close()
        return jsonify({'success': False, 'message': f'ไม่พบสมาชิกในระบบตามรหัส: {query}'}), 404
        
    # ดึงกระเป๋ากระสุนของสมาชิก
    c.execute("SELECT ammo_type, quantity FROM user_ammo WHERE user_id=? ORDER BY ammo_type ASC", (user['id'],))
    ammo_rows = c.fetchall()
    wallet = [{'ammo_type': r['ammo_type'], 'quantity': r['quantity']} for r in ammo_rows]
    
    # คำนวณยอดกระสุนที่เบิกไปและยังไม่ได้คืน
    c.execute("""
        SELECT 
            ammo_type,
            COALESCE(SUM(CASE WHEN action = 'Withdraw' THEN amount ELSE 0 END), 0) -
            COALESCE(SUM(CASE WHEN action = 'Return' THEN amount ELSE 0 END), 0) AS on_lane
        FROM transactions 
        WHERE user_id = ?
        GROUP BY ammo_type
    """, (user['id'],))
    lane_rows = c.fetchall()
    on_lane = {r['ammo_type']: max(0, r['on_lane']) for r in lane_rows if r['on_lane'] > 0}
    
    conn.close()
    
    first = user['first_name'] or ''
    last = user['last_name'] or ''
    prefix = user['prefix'] or ''
    full_name = f"{prefix}{first} {last}".strip() or user['username']
    
    member_data = {
        'id': user['id'],
        'username': user['username'],
        'full_name': full_name,
        'student_id': user['student_id'] or '-',
        'faculty': user['faculty'] or '-',
        'academic_year': user['academic_year'] or '-',
        'kku_mail': user['kku_mail'] or '-',
        'phone': user['phone'] or '-',
        'profile_pic': user['profile_pic'] or 'default_avatar.png',
        'status': user['status'] or 'approved',
        'created_at': user['created_at'] or '-',
        'wallet': wallet,
        'on_lane': on_lane
    }
    
    return jsonify({'success': True, 'member': member_data})


@app.route('/api/range_quick_withdraw', methods=['POST'])
def api_range_quick_withdraw():
    if 'user_id' not in session or session.get('role') not in ['operator', 'god']:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์เข้าถึง'}), 403
        
    member_id = request.form.get('member_id')
    ammo_type = request.form.get('ammo_type')
    try:
        amount = int(request.form.get('amount', 0))
    except (ValueError, TypeError):
        amount = 0
        
    lane_no = request.form.get('lane_no', '').strip()
    note = f"เบิกซ้อมสนามหน้าช่อง {lane_no}" if lane_no else "เบิกซ้อมสนาม (สแกนบัตรที่เคาน์เตอร์)"
    
    if not member_id or not ammo_type or amount <= 0:
        return jsonify({'success': False, 'message': 'ข้อมูลไม่ถูกต้อง จำนวนต้องมากกว่า 0'}), 400
        
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # ตรวจสอบยอดในกระเป๋าสมาชิก
    c.execute("SELECT quantity FROM user_ammo WHERE user_id=? AND ammo_type=?", (member_id, ammo_type))
    row = c.fetchone()
    current_wallet = row['quantity'] if row else 0
    
    unit = 'แผ่น' if 'เป้า' in ammo_type else 'นัด'
    if current_wallet < amount:
        conn.close()
        return jsonify({
            'success': False, 
            'message': f'สมาชิกมี {ammo_type} เพียง {current_wallet:,} {unit} ไม่พอสำหรับการเบิก {amount:,} {unit}'
        }), 400
        
    # หักกระสุน/เป้าจากกระเป๋าสมาชิก
    c.execute("UPDATE user_ammo SET quantity = quantity - ? WHERE user_id=? AND ammo_type=?", (amount, member_id, ammo_type))
    
    # บันทึกธุรกรรมระบุกรรมการผู้ดำเนินการ
    op_user = session.get('username', 'operator')
    c.execute("""
        INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) 
        VALUES (?, 'Withdraw', ?, ?, ?, ?)
    """, (member_id, ammo_type, amount, now, f"{note} [อนุมัติโดย: {op_user}]"))
    
    conn.commit()
    
    # ดึงยอดล่าสุด
    c.execute("SELECT ammo_type, quantity FROM user_ammo WHERE user_id=? ORDER BY ammo_type ASC", (member_id,))
    updated_wallet = [{'ammo_type': r['ammo_type'], 'quantity': r['quantity']} for r in c.fetchall()]
    conn.close()
    
    return jsonify({
        'success': True, 
        'message': f'เบิก {ammo_type} จำนวน {amount:,} {unit} ให้สมาชิกเรียบร้อยแล้ว!',
        'wallet': updated_wallet
    })


@app.route('/api/range_quick_return', methods=['POST'])
def api_range_quick_return():
    if 'user_id' not in session or session.get('role') not in ['operator', 'god']:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์เข้าถึง'}), 403

    member_id = request.form.get('member_id')
    ammo_type = request.form.get('ammo_type')
    try:
        amount = int(request.form.get('amount', 0))
    except (ValueError, TypeError):
        amount = 0

    if not member_id or not ammo_type or amount <= 0:
        return jsonify({'success': False, 'message': 'ข้อมูลไม่ถูกต้อง จำนวนต้องมากกว่า 0'}), 400

    conn = get_db()
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    c.execute("""
        SELECT 
            COALESCE(SUM(CASE WHEN action = 'Withdraw' THEN amount ELSE 0 END), 0) -
            COALESCE(SUM(CASE WHEN action = 'Return' THEN amount ELSE 0 END), 0) AS pending_return
        FROM transactions 
        WHERE user_id = ? AND ammo_type = ?
    """, (member_id, ammo_type))
    pending_res = c.fetchone()
    pending_return = pending_res['pending_return'] if pending_res else 0

    if pending_return <= 0 or amount > pending_return:
        conn.close()
        msg = (
            f'สมาชิกสามารถคืน {ammo_type} ได้สูงสุด {pending_return:,} (ตามจำนวนที่เบิกไปในช่องยิง)'
            if pending_return > 0
            else f'สมาชิกไม่ได้เบิก {ammo_type} ออกไป หรือคืนครบหมดแล้ว'
        )
        return jsonify({'success': False, 'message': msg}), 400

    c.execute("SELECT quantity FROM user_ammo WHERE user_id=? AND ammo_type=?", (member_id, ammo_type))
    existing = c.fetchone()
    if existing:
        c.execute("UPDATE user_ammo SET quantity = quantity + ? WHERE user_id=? AND ammo_type=?", (amount, member_id, ammo_type))
    else:
        c.execute("INSERT INTO user_ammo (user_id, ammo_type, quantity) VALUES (?, ?, ?)", (member_id, ammo_type, amount))

    op_user = session.get('username', 'operator')
    c.execute("""
        INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) 
        VALUES (?, 'Return', ?, ?, ?, ?)
    """, (member_id, ammo_type, amount, now, f"คืนของที่เหลือจากการซ้อม [รับคืนโดย: {op_user}]"))

    conn.commit()

    c.execute("SELECT ammo_type, quantity FROM user_ammo WHERE user_id=? ORDER BY ammo_type ASC", (member_id,))
    updated_wallet = [{'ammo_type': r['ammo_type'], 'quantity': r['quantity']} for r in c.fetchall()]
    conn.close()

    unit = 'แผ่น' if 'เป้า' in ammo_type else 'นัด'
    return jsonify({
        'success': True,
        'message': f'รับคืน {ammo_type} จำนวน {amount:,} {unit} เข้ากระเป๋าสมาชิกเรียบร้อยแล้ว!',
        'wallet': updated_wallet
    })

# ================= PWA Static Endpoints =================
@app.route('/manifest.json')
def pwa_manifest():
    return send_from_directory('static', 'manifest.json', mimetype='application/manifest+json')

@app.route('/sw.js')
def pwa_sw():
    return send_from_directory('static', 'sw.js', mimetype='application/javascript')

def process_premium_action(conn, c, action, target_uid):
    """Handle approve_premium / reject_premium for both Operator and God dashboards."""
    c.execute("SELECT id, username, user_type FROM users WHERE id=?", (target_uid,))
    u = c.fetchone()
    if not u:
        flash('ไม่พบบัญชีสมาชิกที่ต้องการตรวจสอบ')
        return
    if action == 'approve_premium':
        exp = (datetime.now() + timedelta(days=365)).strftime('%Y-%m-%d') if u['user_type'] == 'external' else 'ตลอดสถานภาพ มข.'
        c.execute("UPDATE users SET is_premium=1, premium_status='approved', premium_expires_at=? WHERE id=?", (exp, target_uid))
        conn.commit()
        flash(f"อนุมัติสมาชิก Premium ของ {u['username']} เรียบร้อย! (สิทธิ์ถึง: {exp})")
    elif action == 'reject_premium':
        c.execute("UPDATE users SET is_premium=0, premium_status='rejected' WHERE id=?", (target_uid,))
        conn.commit()
        flash(f"ปฏิเสธคำขอ Premium ของ {u['username']} แล้ว")

# ================= Operator Dashboard =================
@app.route('/operator', methods=['GET', 'POST'])
def operator_dashboard():
    if 'user_id' not in session or session.get('role') not in ['operator', 'god']:
        return redirect(url_for('login'))
        
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'approve_order':
            order_id = request.form.get('order_id')
            c.execute("SELECT * FROM orders WHERE id=? AND status='pending'", (order_id,))
            order = c.fetchone()
            
            if not order:
                flash('ไม่พบคำสั่งซื้อนี้ หรือคำสั่งซื้อนี้ถูกดำเนินการไปแล้ว')
            else:
                items = json.loads(order['items_json'])
                
                # รวมยอดที่ต้องการตัดสต็อกเพื่อตรวจคลังก่อน (Action Air ไม่หักคลังกลางอัตโนมัติ)
                manual_stock_keys = {'Action Air (BB 6mm)', 'BB 6mm'}
                needed_stock = {}
                for it in items:
                    s_key = it['stockKey']
                    if s_key not in manual_stock_keys and it.get('bullets', 0) > 0:
                        needed_stock[s_key] = needed_stock.get(s_key, 0) + it['bullets']
                    
                    t_amount = it.get('targets', 0)
                    if t_amount > 0:
                        p_name = it.get('pkgName', '')
                        t_type = it.get('targetType') or (
                            ('เป้าปืนสั้น (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนสั้น (อ่อน)') if 'ปืนสั้น' in p_name
                            else ('เป้า .22' if ('.22' in p_name or 'CZ 457' in p_name) else ('เป้าปืนยาว (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนยาว (อ่อน)'))
                        )
                        needed_stock[t_type] = needed_stock.get(t_type, 0) + t_amount
                
                insufficient = []
                for s_key, req_qty in needed_stock.items():
                    c.execute("SELECT quantity FROM club_inventory WHERE ammo_type=?", (s_key,))
                    row = c.fetchone()
                    avail = row['quantity'] if row else 0
                    if avail < req_qty:
                        insufficient.append(f"{s_key} (ต้องการ {req_qty}, มีในคลัง {avail})")
                
                if insufficient:
                    flash(f"ไม่อนุมัติ: สินค้าในคลังไม่เพียงพอ! ({', '.join(insufficient)}) กรุณาเติมสต็อกก่อน")
                else:
                    for it in items:
                        s_key = it['stockKey']
                        b_amount = it['bullets']
                        t_amount = it.get('targets', 0)
                        u_wallet = it['walletType']
                        p_name = it.get('pkgName', '')
                        t_type = it.get('targetType') or (
                            ('เป้าปืนสั้น (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนสั้น (อ่อน)') if 'ปืนสั้น' in p_name
                            else ('เป้า .22' if ('.22' in p_name or 'CZ 457' in p_name) else ('เป้าปืนยาว (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนยาว (อ่อน)'))
                        )
                        price = it['price']
                        
                        # หักกระสุนคลังกลาง (ยกเว้น Action Air และรายการซื้อเฉพาะเป้า)
                        if b_amount > 0:
                            if s_key not in manual_stock_keys:
                                c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (b_amount, s_key))
                            
                            # โอนกระสุนเข้ากระเป๋าสมาชิก
                            c.execute("""
                                INSERT INTO user_ammo (user_id, ammo_type, quantity) 
                                VALUES (?, ?, ?) 
                                ON CONFLICT(user_id, ammo_type) 
                                DO UPDATE SET quantity = quantity + ?
                            """, (order['user_id'], u_wallet, b_amount, b_amount))
                        
                        # หักเป้าและโอนให้สมาชิก (ถ้ามี)
                        if t_amount > 0:
                            c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (t_amount, t_type))
                            c.execute("""
                                INSERT INTO user_ammo (user_id, ammo_type, quantity) 
                                VALUES (?, ?, ?) 
                                ON CONFLICT(user_id, ammo_type) 
                                DO UPDATE SET quantity = quantity + ?
                            """, (order['user_id'], t_type, t_amount, t_amount))
                        
                        # บันทึกประวัติรายการ
                        note_text = f"ยอด {price} ฿ | อนุมัติโดย {session['username']} | ออเดอร์ #{order['order_no']}"
                        log_label = f"{s_key} [{u_wallet}] + {t_type} {t_amount} แผ่น" if b_amount > 0 else f"{t_type} (ซื้อเฉพาะเป้า)"
                        log_qty = b_amount if b_amount > 0 else t_amount
                        c.execute("""
                            INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) 
                            VALUES (?, 'Buy', ?, ?, ?, ?)
                        """, (order['user_id'], log_label, log_qty, now, note_text))
                    
                    # อัปเดตสถานะออเดอร์เป็น approved
                    c.execute("""
                        UPDATE orders 
                        SET status='approved', reviewed_by=?, reviewed_at=? 
                        WHERE id=?
                    """, (session['username'], now, order_id))
                    conn.commit()
                    flash(f"อนุมัติคำสั่งซื้อ {order['order_no']} เรียบร้อย! กระสุนและเป้าถูกโอนเข้ากระเป๋าสมาชิกแล้ว")

        elif action == 'reject_order':
            order_id = request.form.get('order_id')
            reject_reason = request.form.get('reject_reason', '').strip() or 'สลิปไม่ถูกต้อง / ไม่พบยอดเงิน'
            c.execute("SELECT * FROM orders WHERE id=? AND status='pending'", (order_id,))
            order = c.fetchone()
            
            if not order:
                flash('ไม่พบคำสั่งซื้อนี้ หรือคำสั่งซื้อนี้ถูกดำเนินการไปแล้ว')
            else:
                c.execute("""
                    UPDATE orders 
                    SET status='rejected', reviewed_by=?, reviewed_at=?, reject_reason=? 
                    WHERE id=?
                """, (session['username'], now, reject_reason, order_id))
                conn.commit()
                flash(f"ปฏิเสธคำสั่งซื้อ {order['order_no']} แล้ว (สาเหตุ: {reject_reason})")

        elif action == 'add_inventory':
            ammo_type = request.form.get('ammo_type')
            try:
                amount = int(request.form.get('amount', 0))
            except (ValueError, TypeError):
                amount = 0
            note = request.form.get('note', '').strip() or '-'

            if amount <= 0:
                flash('ผิดพลาด: จำนวนที่ต้องการเพิ่มต้องมากกว่า 0')
            else:
                c.execute("UPDATE club_inventory SET quantity = quantity + ? WHERE ammo_type = ?", (amount, ammo_type))
                c.execute("INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) VALUES (?, 'Operator_Add', ?, ?, ?, ?)", (session['user_id'], ammo_type, amount, now, note))
                conn.commit()
                flash(f'เพิ่มสต็อก {ammo_type} จำนวน {amount:,} สำเร็จ!')

        elif action == 'sub_inventory':
            ammo_type = request.form.get('ammo_type')
            try:
                amount = int(request.form.get('amount', 0))
            except (ValueError, TypeError):
                amount = 0
            note = request.form.get('note', '').strip() or '-'

            if amount <= 0:
                flash('ผิดพลาด: จำนวนที่ต้องการลดต้องมากกว่า 0')
            else:
                c.execute("SELECT quantity FROM club_inventory WHERE ammo_type = ?", (ammo_type,))
                inv_item = c.fetchone()
                current_qty = inv_item['quantity'] if inv_item else 0

                if amount > current_qty:
                    flash(f'ผิดพลาด: ไม่สามารถสั่งลด {amount:,} ได้ เนื่องจากมีในคลังเพียง {current_qty:,}')
                else:
                    c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (amount, ammo_type))
                    c.execute("INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) VALUES (?, 'Operator_Sub', ?, ?, ?, ?)", (session['user_id'], ammo_type, amount, now, note))
                    conn.commit()
                    flash(f'ลดสต็อก {ammo_type} จำนวน {amount:,} เรียบร้อย!')

        elif action == 'set_inventory':
            ammo_type = request.form.get('ammo_type')
            try:
                amount = int(request.form.get('amount', 0))
            except (ValueError, TypeError):
                amount = -1
            note = request.form.get('note', '').strip() or '-'

            if amount < 0:
                flash('ผิดพลาด: ยอดคงเหลือต้องไม่ติดลบ (ต้องเป็น 0 หรือมากกว่า)')
            else:
                c.execute("UPDATE club_inventory SET quantity = ? WHERE ammo_type = ?", (amount, ammo_type))
                c.execute("INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note) VALUES (?, 'Operator_Set', ?, ?, ?, ?)", (session['user_id'], ammo_type, amount, now, note))
                conn.commit()
                flash(f'ปรับยอดสต็อก {ammo_type} เป็น {amount:,} เรียบร้อย!')

        elif action in ('approve_premium', 'reject_premium'):
            process_premium_action(conn, c, action, request.form.get('user_id'))

    c.execute("SELECT * FROM club_inventory")
    inventory = c.fetchall()
    
    # ดึงคำสั่งซื้อที่รออนุมัติ (pending)
    c.execute("""
        SELECT o.*, u.username, u.first_name, u.last_name, u.student_id, u.phone, u.faculty
        FROM orders o
        JOIN users u ON o.user_id = u.id
        WHERE o.status = 'pending'
        ORDER BY o.created_at ASC
    """)
    pending_orders = c.fetchall()
    
    # ดึงประวัติคำสั่งซื้อที่อนุมัติหรือปฏิเสธแล้ว
    c.execute("""
        SELECT o.*, u.username, u.first_name, u.last_name, u.student_id, u.phone, u.faculty
        FROM orders o
        JOIN users u ON o.user_id = u.id
        WHERE o.status != 'pending'
        ORDER BY o.reviewed_at DESC
        LIMIT 50
    """)
    past_orders = c.fetchall()

    # ดึงประวัติรายการธุรกรรมทั้งหมด
    c.execute("SELECT t.*, u.username FROM transactions t JOIN users u ON t.user_id = u.id ORDER BY t.timestamp DESC")
    all_history = c.fetchall()

    # ดึงคำขอสมัคร/ต่ออายุสมาชิก Premium ที่รอตรวจสอบ
    c.execute("SELECT * FROM users WHERE premium_status='pending' ORDER BY id DESC")
    pending_premium = c.fetchall()
    conn.close()
    
    return render_template('operator.html', 
                           inventory=inventory, 
                           history=all_history, 
                           pending_orders=pending_orders, 
                           past_orders=past_orders,
                           pending_premium=pending_premium)

# ================= God Admin =================
@app.route('/god', methods=['GET', 'POST'])
def god_admin():
    if 'user_id' not in session or session.get('role') != 'god':
        return redirect(url_for('login'))
        
    conn = get_db()
    c = conn.cursor()
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add_operator':
            op_user = request.form.get('op_username')
            op_pass = request.form.get('op_password')
            op_position = request.form.get('op_position', '').strip() or 'ฝ่ายพัสดุ'
            try:
                hashed = generate_password_hash(op_pass)
                c.execute("INSERT INTO users (username, password, role, position, status) VALUES (?, ?, 'operator', ?, 'approved')", (op_user, hashed, op_position))
                conn.commit()
                flash(f'สร้าง Operator: {op_user} ({op_position}) สำเร็จ!')
            except sqlite3.IntegrityError:
                flash(f'Username {op_user} มีอยู่ในระบบแล้ว')

        elif action == 'approve_operator':
            user_id = request.form.get('user_id')
            c.execute("UPDATE users SET status='approved' WHERE id=? AND role='operator'", (user_id,))
            conn.commit()
            flash('อนุมัติสิทธิ์กรรมการเรียบร้อยแล้ว! กรรมการสามารถเข้าสู่ระบบได้ทันที')

        elif action == 'resolve_feedback':
            fb_id = request.form.get('feedback_id')
            c.execute("UPDATE feedback_reports SET status='resolved' WHERE id=?", (fb_id,))
            conn.commit()
            flash('ทำเครื่องหมายว่าแก้ไข Feedback นี้แล้วเรียบร้อย!')

        elif action == 'reopen_feedback':
            fb_id = request.form.get('feedback_id')
            c.execute("UPDATE feedback_reports SET status='open' WHERE id=?", (fb_id,))
            conn.commit()
            flash('เปิดสถานะ Feedback นี้กลับมาตรวจสอบอีกครั้งแล้ว')

        elif action == 'delete_feedback':
            fb_id = request.form.get('feedback_id')
            row = c.execute("SELECT image_filename FROM feedback_reports WHERE id=?", (fb_id,)).fetchone()
            if row and row['image_filename']:
                img_path = os.path.join(app.config['FEEDBACK_FOLDER'], os.path.basename(row['image_filename']))
                if os.path.exists(img_path):
                    try:
                        os.remove(img_path)
                    except OSError:
                        pass
            c.execute("DELETE FROM feedback_reports WHERE id=?", (fb_id,))
            conn.commit()
            flash('ลบรายการ Feedback เรียบร้อยแล้ว')

        elif action == 'reject_operator':
            user_id = request.form.get('user_id')
            c.execute("DELETE FROM users WHERE id=? AND role='operator'", (user_id,))
            conn.commit()
            flash('ปฏิเสธและลบคำขอลงทะเบียนกรรมการเรียบร้อยแล้ว')
                
        elif action == 'edit_operator_pass':
            user_id = request.form.get('user_id')
            new_pass = request.form.get('new_password')
            hashed = generate_password_hash(new_pass)
            c.execute("UPDATE users SET password=? WHERE id=? AND role='operator'", (hashed, user_id))
            conn.commit()
            flash('อัปเดตรหัสผ่าน Operator สำเร็จ (เข้ารหัสด้วย Scrypt)!')
            
        elif action == 'delete_operator':
            user_id = request.form.get('user_id')
            c.execute("DELETE FROM users WHERE id=? AND role='operator'", (user_id,))
            conn.commit()
            flash('ลบ Operator เรียบร้อยแล้ว')

        elif action == 'promote_to_god':
            user_id = request.form.get('user_id')
            c.execute("SELECT username FROM users WHERE id=? AND role='operator'", (user_id,))
            target = c.fetchone()
            if target:
                c.execute("UPDATE users SET role='god' WHERE id=?", (user_id,))
                conn.commit()
                flash(f"แต่งตั้ง {target['username']} ขึ้นเป็นทีม GOD Admin เรียบร้อยแล้ว!")

        elif action == 'demote_to_operator':
            user_id = request.form.get('user_id')
            if str(user_id) == str(session.get('user_id')):
                flash('ไม่สามารถลดสิทธิ์บัญชี GOD ของตัวเองได้')
            else:
                c.execute("SELECT username FROM users WHERE id=? AND role='god'", (user_id,))
                target = c.fetchone()
                if target:
                    c.execute("UPDATE users SET role='operator' WHERE id=?", (user_id,))
                    conn.commit()
                    flash(f"ปรับสิทธิ์ {target['username']} กลับเป็นกรรมการ (Operator) เรียบร้อยแล้ว")

        elif action == 'add_member':
            mem_user = request.form.get('mem_username')
            mem_pass = request.form.get('mem_password')
            try:
                hashed = generate_password_hash(mem_pass)
                c.execute("INSERT INTO users (username, password, role, status) VALUES (?, ?, 'member', 'approved')", (mem_user, hashed))
                conn.commit()
                flash(f'เพิ่ม Member: {mem_user} สำเร็จ!')
            except sqlite3.IntegrityError:
                flash(f'Username {mem_user} มีอยู่ในระบบแล้ว')

        elif action == 'edit_member_pass':
            user_id = request.form.get('user_id')
            new_pass = request.form.get('new_password')
            hashed = generate_password_hash(new_pass)
            c.execute("UPDATE users SET password=? WHERE id=? AND role='member'", (hashed, user_id))
            conn.commit()
            flash('อัปเดตรหัสผ่าน Member สำเร็จ (เข้ารหัสด้วย Scrypt)!')

        elif action == 'delete_member':
            user_id = request.form.get('user_id')
            c.execute("DELETE FROM users WHERE id=? AND role='member'", (user_id,))
            c.execute("DELETE FROM user_ammo WHERE user_id=?", (user_id,))
            conn.commit()
            flash('ลบข้อมูล Member และกระเป๋าเรียบร้อยแล้ว')

        elif action in ('approve_premium', 'reject_premium'):
            process_premium_action(conn, c, action, request.form.get('user_id'))

    # 1. ข้อมูลสถิติภาพรวมสำคัญ (Executive KPIs)
    c.execute("SELECT COUNT(*) FROM users WHERE role='member'")
    total_members = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM users WHERE role='operator' AND (status='approved' OR status IS NULL OR status='')")
    total_operators = c.fetchone()[0]

    c.execute("SELECT COALESCE(SUM(total_price), 0) FROM orders WHERE status='approved'")
    total_revenue = c.fetchone()[0]

    c.execute("SELECT COALESCE(SUM(total_bullets), 0) FROM orders WHERE status='approved'")
    total_bullets_sold = c.fetchone()[0]

    c.execute("SELECT COALESCE(SUM(total_targets), 0) FROM orders WHERE status='approved'")
    total_targets_sold = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM orders WHERE status='pending'")
    pending_orders_count = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM orders")
    total_orders = c.fetchone()[0]

    # 2. คลังและสต็อกปัจจุบัน
    c.execute("SELECT * FROM club_inventory")
    inventory = c.fetchall()

    # 3. คำขอลงทะเบียนกรรมการที่รอการอนุมัติ (pending)
    c.execute("""
        SELECT * FROM users 
        WHERE role='operator' AND status='pending' 
        ORDER BY id DESC
    """)
    pending_operators = c.fetchall()

    # 4. รายชื่อกรรมการและทีม GOD ที่อนุมัติแล้ว พร้อมกระเป๋ากระสุนส่วนตัว
    c.execute("""
        SELECT u.*,
               COALESCE(GROUP_CONCAT(CASE WHEN ua.quantity > 0 THEN ua.ammo_type || ': ' || ua.quantity END, ', '), 'ไม่มีของคงเหลือ') AS ammo_summary
        FROM users u
        LEFT JOIN user_ammo ua ON u.id = ua.user_id
        WHERE u.role IN ('operator', 'god') AND (u.status='approved' OR u.status IS NULL OR u.status='')
        GROUP BY u.id
        ORDER BY CASE WHEN u.role='god' THEN 0 ELSE 1 END, u.id ASC
    """)
    operators = c.fetchall()

    operator_wallets = {}
    if operators:
        op_ids = [op['id'] for op in operators]
        placeholders = ','.join('?' for _ in op_ids)
        c.execute(f"SELECT user_id, ammo_type, quantity FROM user_ammo WHERE user_id IN ({placeholders}) AND quantity > 0 ORDER BY ammo_type ASC", op_ids)
        for row in c.fetchall():
            operator_wallets.setdefault(str(row['user_id']), []).append({
                'ammo_type': row['ammo_type'],
                'quantity': row['quantity']
            })

    # 5. รายชื่อสมาชิกชมรมพร้อมกระเป๋ากระสุน
    c.execute("""
        SELECT u.*,
               COALESCE(GROUP_CONCAT(ua.ammo_type || ': ' || ua.quantity, ', '), 'ไม่มีของคงเหลือ') AS ammo_summary
        FROM users u
        LEFT JOIN user_ammo ua ON u.id = ua.user_id
        WHERE u.role = 'member'
        GROUP BY u.id
        ORDER BY u.id ASC
    """)
    members = c.fetchall()

    # 6. ประวัติคำสั่งซื้อล่าสุด (Recent Orders)
    c.execute("""
        SELECT o.*, u.username, u.first_name, u.last_name, u.student_id
        FROM orders o
        JOIN users u ON o.user_id = u.id
        ORDER BY o.id DESC
        LIMIT 25
    """)
    recent_orders = c.fetchall()

    # 7. ประวัติธุรกรรมคลังล่าสุด (Recent Inventory Transactions)
    c.execute("""
        SELECT t.*, u.username
        FROM transactions t
        JOIN users u ON t.user_id = u.id
        ORDER BY t.id DESC
        LIMIT 25
    """)
    recent_transactions = c.fetchall()

    c.execute("SELECT * FROM users WHERE premium_status='pending' ORDER BY id DESC")
    pending_premium = c.fetchall()

    c.execute("SELECT * FROM feedback_reports ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, id DESC LIMIT 100")
    feedback_reports = c.fetchall()
    open_feedback_count = sum(1 for r in feedback_reports if r['status'] == 'open')

    stats = {
        'total_members': total_members,
        'total_operators': total_operators,
        'pending_operators_count': len(pending_operators),
        'pending_premium_count': len(pending_premium),
        'open_feedback_count': open_feedback_count,
        'total_revenue': total_revenue,
        'total_bullets_sold': total_bullets_sold,
        'total_targets_sold': total_targets_sold,
        'pending_orders_count': pending_orders_count,
        'total_orders': total_orders
    }

    conn.close()
    
    return render_template('god.html', 
                           stats=stats,
                           inventory=inventory,
                           operators=operators, 
                           operator_wallets=operator_wallets,
                           pending_operators=pending_operators, 
                           pending_premium=pending_premium,
                           feedback_reports=feedback_reports,
                           members=members,
                           recent_orders=recent_orders,
                           recent_transactions=recent_transactions)

# ================= Export Members (ส่งออกข้อมูลสมาชิกเป็น Excel / CSV ส่ง กพศ. มข.) =================
@app.route('/god/export_members')
def export_members_csv():
    if 'user_id' not in session or session.get('role') != 'god':
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT u.id, u.username, u.prefix, u.first_name, u.last_name, 
               u.student_id, u.faculty, u.academic_year, u.kku_mail, u.phone, 
               u.created_at, u.status,
               COALESCE(GROUP_CONCAT(ua.ammo_type || ': ' || ua.quantity, ' | '), 'ไม่มีของคงเหลือ') AS ammo_summary
        FROM users u
        LEFT JOIN user_ammo ua ON u.id = ua.user_id
        WHERE u.role = 'member'
        GROUP BY u.id
        ORDER BY u.id ASC
    """)
    rows = c.fetchall()
    conn.close()

    output = io.StringIO()
    output.write('\ufeff')  # UTF-8 BOM for Microsoft Excel on Windows
    writer = csv.writer(output)
    writer.writerow([
        'ลำดับ (ID)', 'ชื่อผู้ใช้ (Username)', 'คำนำหน้า', 'ชื่อจริง', 'นามสกุล', 
        'รหัสนักศึกษา', 'คณะ', 'ชั้นปี', 'KKU Mail', 'เบอร์โทรศัพท์', 
        'ยอดกระสุนและเป้าคงเหลือ', 'วันที่สมัคร', 'สถานะ'
    ])
    
    for r in rows:
        writer.writerow([
            r['id'],
            r['username'] or '',
            r['prefix'] or '',
            r['first_name'] or '',
            r['last_name'] or '',
            r['student_id'] or '',
            r['faculty'] or '',
            r['academic_year'] or '',
            r['kku_mail'] or '',
            r['phone'] or '',
            r['ammo_summary'] or '',
            r['created_at'] or '',
            r['status'] or 'approved'
        ])

    csv_data = output.getvalue()
    filename = f"kku_shooting_club_members_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@app.route('/god/backup_db')
def god_backup_db():
    if 'user_id' not in session or session.get('role') != 'god':
        return redirect(url_for('login'))
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_filename = f"shooting_club_backup_{timestamp}.db"
    backup_path = os.path.join(BACKUP_FOLDER, backup_filename)
    
    # ใช้ออนไลน์แบ็กอัป API ของ SQLite เพื่อได้ Snapshot ที่สมบูรณ์ 100% แม้มีการใช้งานพร้อมกัน
    src_conn = get_db()
    dst_conn = sqlite3.connect(backup_path)
    src_conn.backup(dst_conn)
    dst_conn.close()
    src_conn.close()
    
    return send_from_directory(BACKUP_FOLDER, backup_filename, as_attachment=True)

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404

@app.errorhandler(500)
def server_error(e):
    return render_template('500.html'), 500

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


# ==========================================
# FAQ & AI CHATBOT ASSISTANT
# ==========================================
FAQ_KNOWLEDGE_BASE = [
    {
        "id": "opening_hours",
        "category": "club",
        "title": "วันและเวลาเปิด-ปิดสนามยิงปืน",
        "keywords": ["เปิด", "ปิด", "เวลา", "กี่โมง", "วันไหน", "ซ้อม", "ตาราง", "หยุด", "open", "hours", "time"],
        "answer": (
            "สนามยิงปืนชมรมกีฬายิงปืน มข. เปิดให้บริการตามเวลาปกติดังนี้ครับ:<br>"
            "<ul>"
            "<li><strong>วันจันทร์ - วันศุกร์</strong> เวลา <strong>17.00 - 19.30 น.</strong></li>"
            "<li>วันหยุดพิเศษหรือวันปิดสนามเพิ่มเติม จะประกาศแจ้งล่วงหน้าทาง <strong>Facebook Page ของชมรม</strong> ครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["สนามตั้งอยู่ที่ไหน?", "มือใหม่ไม่เคยยิงเลยเข้าได้ไหม?"],
        "action": {"label": "ติดตามประกาศทาง Facebook Page", "url": "https://www.facebook.com/KKUshootingclub/"}
    },
    {
        "id": "location",
        "category": "club",
        "title": "ที่ตั้งสนามยิงปืนและแผนที่การเดินทาง",
        "keywords": ["ที่ไหน", "ตั้งอยู่", "สถานที่", "แผนที่", "พิกัด", "เดินทาง", "map", "location", "ตึก", "อาคาร", "ไปยังไง"],
        "answer": (
            "สนามตั้งอยู่ที่ <strong>ชมรมยิงปืน มหาวิทยาลัยขอนแก่น</strong> ครับ<br>"
            "สามารถกดเปิดเส้นทางนำทางผ่าน Google Maps ได้จากปุ่มด้านล่างเลยครับ"
        ),
        "follow_ups": ["สนามเปิดวันไหน กี่โมง?", "แต่งกายยังไงเข้าสนาม?"],
        "action": {"label": "เปิดแผนที่ Google Maps", "url": "https://www.google.com/maps/search/?api=1&query=%E0%B8%8A%E0%B8%A1%E0%B8%A3%E0%B8%A1%E0%B8%A2%E0%B8%B4%E0%B8%87%E0%B8%9B%E0%B8%B7%E0%B8%99+%E0%B8%A1%E0%B8%AB%E0%B8%B2%E0%B8%A7%E0%B8%B4%E0%B8%97%E0%B8%A2%E0%B8%B2%E0%B8%A5%E0%B8%B1%E0%B8%A2%E0%B8%82%E0%B8%AD%E0%B8%99%E0%B9%81%E0%B8%81%E0%B9%88%E0%B8%99"}
    },
    {
        "id": "beginner",
        "category": "club",
        "title": "มือใหม่ไม่เคยยิงปืนเลย เข้ามาซ้อมได้ไหม?",
        "keywords": ["มือใหม่", "ไม่เคย", "พื้นฐาน", "เริ่ม", "สอน", "walk-in", "วอล์คอิน", "จอง", "คิว", "beginner", "0"],
        "answer": (
            "<strong>เข้าได้เลยครับ!</strong> ไม่จำเป็นต้องมีพื้นฐานมาก่อน:<br>"
            "<ul>"
            "<li>สามารถ <strong>เดิน Walk-in เข้ามาที่สนามได้เลย</strong> ในเวลาเปิดทำการ (จ.-ศ. 17.00-19.30 น.)</li>"
            "<li>มี <strong>สต๊าฟและกรรมการชมรมคอยสอนดูแลอย่างใกล้ชิดตั้งแต่ 0</strong> ทั้งการจับปืน การเล็ง และกฎความปลอดภัย</li>"
            "<li>ปืน แว่นตานิรภัย และที่ครอบหู ทางสนามมีให้บริการฟรีครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["แต่งกายยังไงเข้าสนาม?", "สมัครสมาชิกต้องใช้อะไรบ้าง?"]
    },
    {
        "id": "dress_code",
        "category": "safety",
        "title": "การแต่งกายและอุปกรณ์ที่สนามมีให้บริการ",
        "keywords": ["แต่งกาย", "ชุด", "เสื้อ", "กางเกง", "รองเท้า", "ผ้าใบ", "เอวลอย", "เปิดอก", "แว่น", "หูฟัง", "ที่ครอบหู", "ยืม", "ฟรี", "อุปกรณ์"],
        "answer": (
            "เพื่อความปลอดภัยในสนามยิงปืน กรุณาแต่งกายตามข้อกำหนดดังนี้ครับ:<br>"
            "<ul>"
            "<li><strong>แต่งกายสุภาพ เรียบร้อย ถูกระเบียบ</strong> และสวม <strong>รองเท้าผ้าใบ / รองเท้าหุ้มส้น</strong></li>"
            "<li><strong>ไม่อนุญาตเสื้อผ้าที่มีความเสี่ยงต่อความปลอดภัย</strong> เช่น เสื้อเอวลอย หรือเสื้อเปิดอก (ป้องกันปลอกกระสุนร้อนและอุบัติเหตุ)</li>"
            "<li><strong>แว่นตานิรภัยและที่ครอบหู</strong> ทางสนามมีให้บริการ <strong>ฟรี</strong> ครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "สนามเปิดวันไหน กี่โมง?"]
    },
    {
        "id": "tryout_events",
        "category": "club",
        "title": "การคัดตัวนักกีฬาและอีเวนต์พิเศษของชมรม",
        "keywords": ["คัดตัว", "นักกีฬา", "แข่ง", "แข่งขัน", "อีเว้น", "อีเวนต์", "กิจกรรม", "อบรม", "event", "tryout", "ตัวแทน"],
        "answer": (
            "หากชมรมมีการเปิดรับสมัคร <strong>คัดตัวนักกีฬาตัวแทน</strong> หรือจัด <strong>อีเวนต์ / โครงการอบรมพิเศษ</strong> "
            "จะประกาศเปิดรับสมัครอย่างเป็นทางการผ่าน <strong>Facebook Page</strong> และ <strong>Instagram</strong> ของชมรมครับ แนะนำให้กดติดตามไว้จะได้ไม่พลาดข่าวสารครับ"
        ),
        "follow_ups": ["ช่องทางติดต่อชมรมมีอะไรบ้าง?", "มือใหม่ไม่เคยยิงเลยเข้าได้ไหม?"],
        "action": {"label": "ไปที่ Facebook Page ชมรม", "url": "https://www.facebook.com/KKUshootingclub/"}
    },
    {
        "id": "contact",
        "category": "club",
        "title": "ช่องทางติดต่อและติดตามข่าวสารชมรม",
        "keywords": ["ติดต่อ", "เพจ", "เฟส", "เฟซบุ๊ก", "facebook", "ไอจี", "ig", "instagram", "สอบถาม", "แอดมิน", "contact"],
        "answer": (
            "สามารถติดต่อสอบถามหรือติดตามข่าวสารประกาศวันเปิด-ปิดสนามและกิจกรรมต่างๆ ได้ที่ช่องทางทางการของชมรม:<br>"
            "<ul>"
            "<li><strong>Facebook Page:</strong> <a href=\"https://www.facebook.com/KKUshootingclub/\" target=\"_blank\" rel=\"noopener\">KKU Shooting Club</a></li>"
            "<li><strong>Instagram:</strong> <a href=\"https://www.instagram.com/kku_shooting_club_/\" target=\"_blank\" rel=\"noopener\">@kku_shooting_club_</a></li>"
            "</ul>"
        ),
        "follow_ups": ["สนามเปิดวันไหน กี่โมง?", "สนามตั้งอยู่ที่ไหน?"],
        "action": {"label": "เปิด Facebook Page", "url": "https://www.facebook.com/KKUshootingclub/"}
    },
    {
        "id": "register",
        "category": "membership",
        "title": "การสมัครสมาชิกชมรม (บุคคลภายใน มข. และบุคคลภายนอก)",
        "keywords": ["สมัคร", "สมาชิก", "kkumail", "อีเมล", "email", "ลงทะเบียน", "register", "เงื่อนไข", "คณะ", "รหัสนักศึกษา", "บุคคลภายนอก", "เอกสาร", "สำเนา"],
        "answer": (
            "ระบบรองรับการสมัครสมาชิกทั้ง <strong>นักศึกษา/บุคลากร มข.</strong> และ <strong>บุคคลภายนอก</strong> ผ่านหน้าสมัครสมาชิก:<br>"
            "<ul>"
            "<li><strong>นักศึกษาและบุคลากร มข.:</strong> ใช้ <code>@kkumail.com</code> พร้อมแนบสำเนาบัตรนักศึกษา (หรือหน้าบัตรจริง) และสำเนาบัตรประชาชน</li>"
            "<li><strong>บุคคลภายนอก:</strong> แนบสำเนาบัตรประชาชน และสำเนาทะเบียนบ้าน (ต้องสมัครสิทธิ์สมาชิก Premium เพื่อเข้าใช้สนาม)</li>"
            "<li>อ่านและยอมรับ <strong>กฎความปลอดภัย 4 ประการ</strong> ก่อนยืนยันการสมัคร</li>"
            "</ul>"
        ),
        "follow_ups": ["สมาชิก Premium คืออะไร ค่าสมัครเท่าไหร่?", "บัตรสมาชิกดิจิทัลใช้งานยังไง?"],
        "action": {"label": "ไปหน้าสมัครสมาชิก", "url": "/register"}
    },
    {
        "id": "premium_membership",
        "category": "membership",
        "title": "สมาชิก Premium ค่าสมัครและสิทธิประโยชน์",
        "keywords": ["premium", "พรีเมียม", "พรีเมี่ยม", "ส่วนลด", "100", "300", "ต่ออายุ", "ค่าสมัคร", "สิทธิ์", "ลด 10%"],
        "answer": (
            "เงื่อนไขและสิทธิประโยชน์ของ <strong>สมาชิก Premium</strong> แบ่งตามประเภทผู้ใช้งานดังนี้ครับ:<br>"
            "<ul>"
            "<li><strong>นักศึกษาและบุคลากร มข. (ไม่บังคับสมัคร):</strong> ค่าสมัคร <strong>100 บาท/คน</strong> ใช้ได้ตลอดสถานภาพ มข. ได้รับ <strong>ราคากระสุนพิเศษสำหรับสมาชิก Premium</strong> ตามตารางราคาของชมรม</li>"
            "<li><strong>บุคคลภายนอก (บังคับสมัคร):</strong> ค่าสมัคร <strong>300 บาท/คน/ปี</strong> (ต่ออายุทุกปี) เพื่อสิทธิ์เข้าใช้สนามของชมรม</li>"
            "</ul>"
            "สามารถกดสมัครและแนบสลิปได้ทันทีในหน้าสมาชิกหลังเข้าสู่ระบบครับ"
        ),
        "follow_ups": ["สมัครสมาชิกต้องใช้อะไรบ้าง?", "สั่งซื้อกระสุนและจ่ายเงินยังไง?"],
        "action": {"label": "เข้าสู่ระบบสมาชิก", "url": "/login"}
    },
    {
        "id": "digital_card",
        "category": "membership",
        "title": "บัตรสมาชิกดิจิทัล & QR Code",
        "keywords": ["บัตร", "การ์ด", "card", "qr", "คิวอาร์", "สแกน", "ยืนยันตัวตน", "หน้าสนาม"],
        "answer": (
            "สมาชิกทุกคนที่เข้าสู่ระบบแล้วจะได้รับ <strong>บัตรสมาชิกดิจิทัล (Digital Member Card)</strong> ที่มี QR Code ประจำตัว:<br>"
            "<ul>"
            "<li>เข้าดูได้ที่เมนู <strong>บัตรสมาชิกดิจิทัล</strong> (<code>/member/card</code>) หลังล็อกอิน</li>"
            "<li>ใช้แสดงให้คณะกรรมการสแกน ณ สนามยิงปืนเพื่อเบิกจ่ายกระสุนและเป้าซ้อมลงช่องยิงแบบเรียลไทม์</li>"
            "<li>หากไม่สะดวกสแกนกล้อง กรรมการสามารถค้นหาด้วยชื่อ นามสกุล หรือรหัสนักศึกษาแทนได้ครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["เบิกกระสุนที่สนามยังไง?", "ติดตั้งเป็นแอปบนมือถือได้ไหม?"],
        "action": {"label": "เข้าสู่ระบบเพื่อดูบัตร", "url": "/login"}
    },
    {
        "id": "safety_rules",
        "category": "safety",
        "title": "กฎความปลอดภัย 4 ประการแห่งการใช้อาวุธปืน",
        "keywords": ["กฎ", "ปลอดภัย", "ความปลอดภัย", "safety", "อันตราย", "ข้อห้าม", "ปืน", "นิ้ว", "ลำกล้อง", "ไกปืน"],
        "answer": (
            "สมาชิกทุกคนต้องปฏิบัติตาม <strong>กฎความปลอดภัย 4 ประการ (Four Universal Gun Safety Rules)</strong> อย่างเคร่งครัด:<br>"
            "<ol>"
            "<li><strong>คิดเสมอว่าปืนทุกกระบอกมีกระสุนบรรจุอยู่</strong> (Treat every firearm as if it is loaded)</li>"
            "<li><strong>ห้ามหันปากลำกล้องไปในทิศทางที่ไม่อยากทำลาย</strong> (Never point the muzzle at anything you are not willing to destroy)</li>"
            "<li><strong>อย่านำนิ้วเข้าโกร่งไกจนกว่าจะเล็งเป้าหมายพร้อมยิง</strong> (Keep your finger off the trigger until your sights are on the target)</li>"
            "<li><strong>ต้องมั่นใจในเป้าหมายและสิ่งที่อยู่ด้านหลังเป้าหมายเสมอ</strong> (Be sure of your target and what is beyond it)</li>"
            "</ol>"
            "นอกจากนี้ ต้องสวมแว่นตานิรภัยและที่ครอบหูทุกครั้งเมื่ออยู่ในแนวยิง (ทางสนามมีให้ฟรีครับ)"
        ),
        "follow_ups": ["แต่งกายยังไงเข้าสนาม?", "มีกระสุนชนิดไหนให้ซ้อมบ้าง?"]
    },
    {
        "id": "ammo_targets",
        "category": "ammo",
        "title": "ชนิดปืน กระสุน และเป้าซ้อมที่มีให้บริการ",
        "keywords": ["กระสุน", "ลูกปืน", "เป้า", "ammo", "target", ".177", "177", ".22", "22", "cci", "rws", "อัดลม", "ลูกกรด", "ราคา", "คลัง", "ipsc", "bb", "action air", "เป้าอ่อน", "เป้าแข็ง", "cz", "ruger", "brano"],
        "answer": (
            "ชมรมมีบริการทั้งสาย <strong>ปืนมาตรฐาน</strong> และ <strong>IPSC Action Air</strong> ดังนี้ครับ:<br>"
            "<ul>"
            "<li><strong>ปืนอัดลมมาตรฐาน .177:</strong> ปืนสั้นอัดลมและปืนยาวอัดลม (ลูกเบอร์ 1)</li>"
            "<li><strong>ปืนยาวลูกกรด .22 LR:</strong> Brano Mod 5, CZ 457 และ Ruger 10/22 Takedown (กระสุน CCI และ RWS)</li>"
            "<li><strong>IPSC Action Air (BB 6mm 0.20g):</strong> 1911 Classic Division, Hi-Capa, Beretta M9 และ USP9</li>"
            "<li><strong>เป้าซ้อม:</strong> แพ็คกระสุนมาตรฐานจะแถม <strong>เป้าอ่อน</strong> และสามารถซื้อ <strong>เป้าแข็ง</strong> แยกเพิ่มเติมได้ในหน้าเลือกซื้อครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["สั่งซื้อกระสุนและจ่ายเงินยังไง?", "เบิกกระสุนที่สนามยังไง?"]
    },
    {
        "id": "order_payment",
        "category": "ammo",
        "title": "การสั่งซื้อกระสุน ชำระเงิน PromptPay และแนบสลิป",
        "keywords": ["ซื้อ", "สั่งซื้อ", "จ่าย", "โอน", "สลิป", "promptpay", "พร้อมเพย์", "ชำระเงิน", "อนุมัติ", "ครอป", "order", "slip"],
        "answer": (
            "ขั้นตอนการสั่งซื้อกระสุนและเป้าซ้อมผ่านระบบ:<br>"
            "<ol>"
            "<li>เข้าสู่ระบบสมาชิก (<code>/member</code>) แล้วเลือกปืน แพ็คเกจกระสุน หรือเป้าที่ต้องการใส่ตะกร้า</li>"
            "<li>ระบบจะคำนวณยอดรวมสุทธิตามประเภทบัญชีของคุณ (ราคาสมาชิก Premium / ราคาทั่วไป) และแสดง <strong>QR Code PromptPay</strong></li>"
            "<li>โอนเงินแล้วอัปโหลดสลิปหลักฐานให้เห็นยอดและเวลาโอนชัดเจน</li>"
            "<li>รอคณะกรรมการตรวจสอบและอนุมัติสลิป เมื่ออนุมัติแล้วยอดกระสุน/เป้าจะเข้ากระเป๋าของคุณทันที</li>"
            "</ol>"
        ),
        "follow_ups": ["เบิกกระสุนที่สนามยังไง?", "สมาชิก Premium คืออะไร ค่าสมัครเท่าไหร่?"]
    },
    {
        "id": "range_withdraw",
        "category": "ammo",
        "title": "การเบิกจ่ายและคืนกระสุน/เป้า ณ สนามยิงปืน",
        "keywords": ["เบิก", "คืน", "สนาม", "ช่องยิง", "กระเป๋า", "สแกนเนอร์", "withdraw", "return", "เหลือ"],
        "answer": (
            "เมื่อมียอดกระสุน/เป้าอยู่ในกระเป๋าแล้ว สามารถใช้งานที่สนามได้ดังนี้ครับ:<br>"
            "<ul>"
            "<li>เปิด <strong>บัตรสมาชิกดิจิทัล</strong> เพื่อแสดง QR Code ให้คณะกรรมการประจำสนามสแกนเบิกกระสุนและเป้า</li>"
            "<li>หากซ้อมเสร็จแล้วยังเหลือกระสุนหรือเป้า สามารถแจ้งกรรมการ <strong>รับคืนเข้ากระเป๋าสมาชิก</strong> เพื่อเก็บไว้ซ้อมครั้งต่อไปได้ครับ</li>"
            "<li>ตรวจสอบประวัติการซื้อ เบิก และคืนย้อนหลังได้ตลอดเวลาในเมนู <strong>โปรไฟล์ & กระเป๋า</strong></li>"
            "</ul>"
        ),
        "follow_ups": ["สั่งซื้อกระสุนและจ่ายเงินยังไง?", "บัตรสมาชิกดิจิทัลใช้งานยังไง?"]
    },
    {
        "id": "forgot_password",
        "category": "membership",
        "title": "ลืมรหัสผ่าน & การกู้คืนด้วยรหัส OTP",
        "keywords": ["ลืม", "รหัสผ่าน", "password", "otp", "รีเซ็ต", "reset", "เปลี่ยนรหัส", "เข้าไม่ได้"],
        "answer": (
            "หากลืมรหัสผ่าน สามารถกู้คืนบัญชีได้ด้วยตนเองผ่านระบบ <strong>OTP</strong>:<br>"
            "<ol>"
            "<li>กดปุ่ม <strong>ลืมรหัสผ่าน?</strong> ที่หน้าเข้าสู่ระบบ</li>"
            "<li>กรอกอีเมลที่ใช้สมัครเพื่อรับรหัส OTP 6 หลัก (รหัสมีอายุ <strong>5 นาที</strong>)</li>"
            "<li>นำรหัสมากรอกยืนยันแล้วตั้งรหัสผ่านใหม่ได้ทันที</li>"
            "</ol>"
        ),
        "follow_ups": ["สมัครสมาชิกต้องใช้อะไรบ้าง?"],
        "action": {"label": "ไปหน้าลืมรหัสผ่าน", "url": "/forgot_password"}
    },
    {
        "id": "operator_role",
        "category": "system",
        "title": "การสมัครและหน้าที่ของคณะกรรมการชมรม (Operator)",
        "keywords": ["กรรมการ", "operator", "เจ้าหน้าที่", "ผู้ดูแล", "อนุมัติ", "admin", "god", "ฝ่ายงาน"],
        "answer": (
            "คณะกรรมการชมรมแบ่งโครงสร้างเป็น <strong>4 ฝ่ายงานหลัก + 1 ฝ่ายบริหาร</strong>:<br>"
            "<ul>"
            "<li>กรรมการใหม่สามารถลงทะเบียนส่งคำขอได้ที่หน้าเข้าสู่ระบบ (โหมดกรรมการ)</li>"
            "<li>เมื่อผ่านการอนุมัติแล้วจะสามารถตรวจสลิป สแกนเบิกจ่าย-รับคืน จัดการสต็อกคลัง และมีกระเป๋ากระสุนส่วนตัวสำหรับเข้าซ้อมได้เช่นกันครับ</li>"
            "</ul>"
        ),
        "follow_ups": ["สมัครสมาชิกต้องใช้อะไรบ้าง?", "ติดตั้งเป็นแอปบนมือถือได้ไหม?"],
        "action": {"label": "ลงทะเบียนกรรมการ", "url": "/register_operator"}
    },
    {
        "id": "pwa_install",
        "category": "system",
        "title": "การติดตั้งเว็บเป็นแอปบนมือถือ (PWA)",
        "keywords": ["แอป", "app", "pwa", "มือถือ", "ios", "android", "iphone", "ติดตั้ง", "หน้าจอ", "เพิ่มลง"],
        "answer": (
            "เว็บระบบชมรมรองรับ <strong>Progressive Web App (PWA)</strong> สามารถติดตั้งไว้บนหน้าจอมือถือเหมือนแอปทั่วไปได้ครับ:<br>"
            "<ul>"
            "<li><strong>iPhone / Safari:</strong> กดปุ่ม <em>แชร์ (Share)</em> ด้านล่าง แล้วเลือก <strong>เพิ่มไปยังหน้าจอโฮม (Add to Home Screen)</strong></li>"
            "<li><strong>Android / Chrome:</strong> กดเมนูจุดสามจุดมุมขวาบน แล้วเลือก <strong>ติดตั้งแอป (Install App)</strong> หรือ <em>เพิ่มลงในหน้าจอหลัก</em></li>"
            "</ul>"
        ),
        "follow_ups": ["บัตรสมาชิกดิจิทัลใช้งานยังไง?", "ลืมรหัสผ่านทำไง?"]
    },
    {
        "id": "security_privacy",
        "category": "system",
        "title": "ความปลอดภัยของข้อมูลส่วนตัวและรหัสผ่าน",
        "keywords": ["ข้อมูล", "ความเป็นส่วนตัว", "แฮช", "scrypt", "privacy", "ปลอดภัยไหม", "session"],
        "answer": (
            "ระบบออกแบบโดยคำนึงถึงความปลอดภัยของข้อมูลสมาชิกเป็นหลัก:<br>"
            "<ul>"
            "<li>รหัสผ่านทั้งหมดถูกเข้ารหัสทางเดียวด้วยมาตรฐาน <strong>Scrypt</strong> ไม่มีการเก็บรหัสผ่านแบบข้อความปกติ</li>"
            "<li>ใช้ Session แบบ <code>HttpOnly</code> และระบบป้องกันการเบิกจ่ายเกินสิทธิ์</li>"
            "<li>ไฟล์เอกสารและหลักฐานการโอนเงินถูกจัดเก็บอย่างเป็นระบบภายในเซิร์ฟเวอร์ของชมรม</li>"
            "</ul>"
        ),
        "follow_ups": ["ลืมรหัสผ่านทำไง?", "สมัครสมาชิกต้องใช้อะไรบ้าง?"]
    }
]


def _match_faq_bot(query: str):
    q = (query or "").strip().lower()
    if not q:
        return {
            "reply": "สวัสดีครับ! พิมพ์คำถามเกี่ยวกับชมรมกีฬายิงปืน มข. ได้เลยนะครับ เช่น การสมัครสมาชิก กฎความปลอดภัย กระสุน หรือการสั่งซื้อครับ",
            "source": "KKU Shoot AI",
            "follow_ups": ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "มีกระสุนชนิดไหนให้ซ้อมบ้าง?"]
        }

    greetings = ["สวัสดี", "หวัดดี", "ดีครับ", "ดีค่ะ", "ทักทาย", "hello", "hi", "hey"]
    if any(g == q or q.startswith(g + " ") for g in greetings) and len(q) <= 20:
        return {
            "reply": "สวัสดีครับ ยินดีต้อนรับสู่ระบบผู้ช่วย AI ของ <strong>ชมรมกีฬายิงปืน มหาวิทยาลัยขอนแก่น</strong><br>มีข้อสงสัยเรื่องการสมัครสมาชิก กฎสนาม กระสุน หรือการใช้งานระบบ สอบถามได้เลยครับ",
            "source": "KKU Shoot AI",
            "follow_ups": ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "สั่งซื้อกระสุนและจ่ายเงินยังไง?"]
        }

    thanks = ["ขอบคุณ", "ขอบใจ", "thank", "thanks", "โอเค", "ok", "เข้าใจแล้ว"]
    if any(t in q for t in thanks) and len(q) <= 25:
        return {
            "reply": "ยินดีครับ หากมีคำถามเพิ่มเติมเกี่ยวกับชมรมหรือการฝึกซ้อม ถามผมได้ตลอดเวลาเลยนะครับ",
            "source": "KKU Shoot AI",
            "follow_ups": ["กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "บัตรสมาชิกดิจิทัลใช้งานยังไง?"]
        }

    best_item = None
    best_score = 0

    # 1. ค้นหาจากฐานข้อมูลคำตอบที่กรรมการสอนไว้ผ่าน Discord (custom_faq)
    try:
        conn_faq = get_db_connection()
        custom_rows = conn_faq.execute("SELECT * FROM custom_faq ORDER BY id DESC").fetchall()
        conn_faq.close()
        for row in custom_rows:
            score = 0
            kws = [k.strip().lower() for k in (row['keywords'] or '').split(',') if k.strip()]
            orig_q = (row['question'] or '').strip().lower()
            if orig_q and (orig_q == q or orig_q in q or q in orig_q):
                score += 6
            for kw in kws:
                if kw in q:
                    score += 3 + min(len(kw) // 3, 3)
            if score > best_score:
                best_score = score
                ans_html = (row['answer'] or '').replace('\n', '<br>')
                best_item = {
                    "answer": ans_html,
                    "title": f"ตอบโดยกรรมการ ({row['taught_by'] or 'Board'})",
                    "follow_ups": ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?"],
                }
    except Exception:
        pass

    # 2. ค้นหาจากฐานความรู้หลัก (FAQ_KNOWLEDGE_BASE)
    for item in FAQ_KNOWLEDGE_BASE:
        score = 0
        for kw in item["keywords"]:
            if kw in q:
                # Longer/more specific keyword matches get higher weight
                score += 2 + min(len(kw) // 3, 3)
        title_lower = item["title"].lower()
        for word in q.split():
            if len(word) >= 2 and word in title_lower:
                score += 2
        if score > best_score:
            best_score = score
            best_item = item

    if best_item and best_score >= 2:
        resp = {
            "reply": best_item["answer"],
            "source": f"อ้างอิง: {best_item['title']}",
            "follow_ups": best_item.get("follow_ups", []),
        }
        if "action" in best_item:
            resp["action"] = best_item["action"]
        return resp

    return {
        "reply": (
            "ขออภัยครับ ผมยังไม่พบข้อมูลที่ตรงกับคำถามนี้โดยตรง ลองถามด้วยคำสำคัญ เช่น "
            "<em>สมัครสมาชิก</em>, <em>กฎความปลอดภัย</em>, <em>กระสุน .22 / .177</em>, <em>โอนเงิน PromptPay</em>, "
            "<em>บัตรสมาชิก QR</em>, หรือ <em>ลืมรหัสผ่าน OTP</em> ดูนะครับ "
            "หรือติดต่อสอบถามคณะกรรมการชมรม ณ สนามยิงปืนได้เลยครับ"
        ),
        "source": "KKU Shoot AI — ไม่พบข้อมูลตรงกัน",
        "follow_ups": ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "สั่งซื้อกระสุนและจ่ายเงินยังไง?"]
    }


@app.route('/faq')
def faq():
    return render_template(
        'faq.html',
        logged_in=bool(session.get('user_id')),
        user_role=session.get('role')
    )


@app.route('/api/faq_chat', methods=['POST'])
def api_faq_chat():
    data = request.get_json(silent=True) or {}
    message = (data.get('message') or '').strip()
    result = _match_faq_bot(message)
    if message and result.get('source') == 'KKU Shoot AI — ไม่พบข้อมูลตรงกัน':
        uname = session.get('username') or 'Guest'
        try:
            conn_q = get_db_connection()
            # ป้องกันส่งคำถามซ้ำเดิมที่ยังไม่ได้ตอบ
            existing = conn_q.execute(
                "SELECT id FROM unknown_faq_queue WHERE LOWER(question) = LOWER(?) AND answered = 0 LIMIT 1",
                (message,)
            ).fetchone()
            if not existing:
                conn_q.execute(
                    "INSERT INTO unknown_faq_queue (question, username, created_at, discord_posted, answered) VALUES (?, ?, ?, 0, 0)",
                    (message, uname, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                )
                conn_q.commit()
            conn_q.close()
        except Exception:
            pass
        discord_notify.notify_unknown_faq(
            question=message,
            username=uname,
        )
    return jsonify(result)


@app.route('/discord/review/<int:order_id>', methods=['GET', 'POST'])
def discord_review_order(order_id):
    token = request.values.get('token', '')
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=?", (order_id,))
    order = c.fetchone()
    if not order:
        conn.close()
        return "ไม่พบคำสั่งซื้อนี้", 404

    if not discord_notify.verify_order_review_token(app.secret_key, order['id'], order['order_no'], token):
        conn.close()
        return "ลิงก์ยืนยันไม่ถูกต้องหรือหมดอายุ", 403

    c.execute("SELECT first_name, last_name, username FROM users WHERE id=?", (order['user_id'],))
    u_row = c.fetchone()
    full_display = f"{u_row['first_name'] or ''} {u_row['last_name'] or ''}".strip() if u_row else ''
    member_name = full_display or (u_row['username'] if u_row else '-')
    member_username = (u_row['username'] if u_row else '-')
    message = None
    message_type = 'info'

    if request.method == 'POST':
        decision = request.form.get('decision')

        # ยืนยันตัวตนกรรมการ/GOD ก่อนอนุมัติ (จำสถานะล็อกอิน 7 วันบนมือถือ)
        if decision == 'operator_login':
            op_user = (request.form.get('op_username') or '').strip()
            op_pass = request.form.get('op_password') or ''
            c.execute("SELECT * FROM users WHERE username=?", (op_user,))
            op_row = c.fetchone()
            valid_pwd = False
            if op_row and op_row['password']:
                try:
                    valid_pwd = check_password_hash(op_row['password'], op_pass)
                except Exception:
                    valid_pwd = (op_row['password'] == op_pass)
            if not op_row or not valid_pwd:
                message = 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง'
                message_type = 'danger'
            elif op_row['role'] not in ('operator', 'god', 'admin'):
                message = 'บัญชีนี้ไม่มีสิทธิ์กรรมการ (ต้องเป็น Operator หรือ GOD เท่านั้น)'
                message_type = 'danger'
            else:
                session.permanent = True
                session['user_id'] = op_row['id']
                session['username'] = op_row['username']
                session['role'] = 'god' if op_row['role'] in ('god', 'admin') else 'operator'
                session['first_name'] = op_row['first_name'] if ('first_name' in op_row.keys() and op_row['first_name']) else op_row['username']
                session['position'] = op_row['position'] if ('position' in op_row.keys() and op_row['position']) else ''
                session['profile_pic'] = op_row['profile_pic'] if op_row['profile_pic'] else 'default_avatar.png'
                message = f"เข้าสู่ระบบกรรมการ ({session['username']}) สำเร็จแล้ว — กดอนุมัติ/ปฏิเสธได้เลย"
                message_type = 'success'
        else:
            if session.get('role') not in ('operator', 'god'):
                message = 'กรุณาเข้าสู่ระบบบัญชีกรรมการก่อนดำเนินการอนุมัติ/ปฏิเสธสลิป'
                message_type = 'danger'
            else:
                reviewer = session['username']
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                if order['status'] != 'pending':
                    message = f"คำสั่งซื้อนี้ถูกดำเนินการไปแล้ว ({order['status']}) โดย {order['reviewed_by']}"
                    message_type = 'warning'
                elif decision == 'approve':
                    items = json.loads(order['items_json'])
                    manual_stock_keys = {'Action Air (BB 6mm)', 'BB 6mm'}
                    needed_stock = {}
                    for it in items:
                        s_key = it['stockKey']
                        if s_key not in manual_stock_keys and it.get('bullets', 0) > 0:
                            needed_stock[s_key] = needed_stock.get(s_key, 0) + it['bullets']
                        t_amount = it.get('targets', 0)
                        if t_amount > 0:
                            p_name = it.get('pkgName', '')
                            t_type = it.get('targetType') or (
                                ('เป้าปืนสั้น (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนสั้น (อ่อน)') if 'ปืนสั้น' in p_name
                                else ('เป้า .22' if ('.22' in p_name or 'CZ 457' in p_name) else ('เป้าปืนยาว (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนยาว (อ่อน)'))
                            )
                            needed_stock[t_type] = needed_stock.get(t_type, 0) + t_amount

                    insufficient = []
                    for s_key, req_qty in needed_stock.items():
                        c.execute("SELECT quantity FROM club_inventory WHERE ammo_type=?", (s_key,))
                        row = c.fetchone()
                        avail = row['quantity'] if row else 0
                        if avail < req_qty:
                            insufficient.append(f"{s_key} (ต้องการ {req_qty}, คงเหลือ {avail})")

                    if insufficient:
                        message = f"ไม่อนุมัติ: สินค้าในคลังไม่เพียงพอ ({', '.join(insufficient)})"
                        message_type = 'danger'
                    else:
                        for it in items:
                            s_key = it['stockKey']
                            b_amount = it['bullets']
                            t_amount = it.get('targets', 0)
                            u_wallet = it['walletType']
                            p_name = it.get('pkgName', '')
                            t_type = it.get('targetType') or (
                                ('เป้าปืนสั้น (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนสั้น (อ่อน)') if 'ปืนสั้น' in p_name
                                else ('เป้า .22' if ('.22' in p_name or 'CZ 457' in p_name) else ('เป้าปืนยาว (แข็ง)' if 'แข็ง' in p_name else 'เป้าปืนยาว (อ่อน)'))
                            )
                            price = it['price']
                            if b_amount > 0:
                                if s_key not in manual_stock_keys:
                                    c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (b_amount, s_key))
                                c.execute("""
                                    INSERT INTO user_ammo (user_id, ammo_type, quantity)
                                    VALUES (?, ?, ?)
                                    ON CONFLICT(user_id, ammo_type)
                                    DO UPDATE SET quantity = quantity + ?
                                """, (order['user_id'], u_wallet, b_amount, b_amount))
                            if t_amount > 0:
                                c.execute("UPDATE club_inventory SET quantity = quantity - ? WHERE ammo_type = ?", (t_amount, t_type))
                                c.execute("""
                                    INSERT INTO user_ammo (user_id, ammo_type, quantity)
                                    VALUES (?, ?, ?)
                                    ON CONFLICT(user_id, ammo_type)
                                    DO UPDATE SET quantity = quantity + ?
                                """, (order['user_id'], t_type, t_amount, t_amount))
                            note_text = f"ยอด {price} ฿ | อนุมัติผ่าน Discord โดย {reviewer} | ออเดอร์ #{order['order_no']}"
                            log_label = f"{s_key} [{u_wallet}] + {t_type} {t_amount} แผ่น" if b_amount > 0 else f"{t_type} (ซื้อเฉพาะเป้า)"
                            log_qty = b_amount if b_amount > 0 else t_amount
                            c.execute("""
                                INSERT INTO transactions (user_id, action, ammo_type, amount, timestamp, note)
                                VALUES (?, 'Buy', ?, ?, ?, ?)
                            """, (order['user_id'], log_label, log_qty, now, note_text))

                        c.execute("""
                            UPDATE orders
                            SET status='approved', reviewed_by=?, reviewed_at=?
                            WHERE id=?
                        """, (reviewer, now, order_id))
                        conn.commit()
                        discord_notify.notify_slip_result(
                            order_no=order['order_no'],
                            member_name=f"{member_name} ({member_username})",
                            total_price=order['total_price'],
                            status='approved',
                            reviewer=reviewer,
                        )
                        message = f"อนุมัติคำสั่งซื้อ #{order['order_no']} เรียบร้อยโดย {reviewer}! กระสุนและเป้าถูกโอนเข้ากระเป๋าสมาชิกแล้ว"
                        message_type = 'success'
                elif decision == 'reject':
                    reject_reason = (request.form.get('reject_reason') or '').strip() or 'สลิปไม่ถูกต้อง / ไม่พบยอดเงิน'
                    c.execute("""
                        UPDATE orders
                        SET status='rejected', reviewed_by=?, reviewed_at=?, reject_reason=?
                        WHERE id=?
                    """, (reviewer, now, reject_reason, order_id))
                    conn.commit()
                    discord_notify.notify_slip_result(
                        order_no=order['order_no'],
                        member_name=f"{member_name} ({member_username})",
                        total_price=order['total_price'],
                        status='rejected',
                        reviewer=reviewer,
                        reason=reject_reason,
                    )
                    message = f"ปฏิเสธคำสั่งซื้อ #{order['order_no']} แล้วโดย {reviewer} (เหตุผล: {reject_reason})"
                    message_type = 'danger'

        c.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        order = c.fetchone()

    conn.close()
    is_authorized = session.get('role') in ('operator', 'god')
    return render_template(
        'discord_review.html',
        order=order,
        member_name=member_name,
        member_username=member_username,
        token=token,
        is_authorized=is_authorized,
        verified_operator=session.get('username', ''),
        verified_role=session.get('role', ''),
        message=message,
        message_type=message_type,
    )


# เริ่มระบบ Auto-Backup ฐานข้อมูลอัตโนมัติทุกวัน (เก็บย้อนหลัง 14 วัน)
auto_backup.start_auto_backup_scheduler(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shooting_club.db'))


@app.route('/api/feedback', methods=['POST'])
def api_submit_feedback():
    device_model = (request.form.get('device_model') or '').strip()[:120]
    description = (request.form.get('description') or '').strip()[:2000]
    page_url = (request.form.get('page_url') or '').strip()[:255]
    screen_size = (request.form.get('screen_size') or '').strip()[:40]

    if not description:
        return jsonify({'success': False, 'message': 'กรุณากรอกรายละเอียดปัญหาหรือข้อเสนอแนะ'}), 400
    if not device_model:
        return jsonify({'success': False, 'message': 'กรุณากรอกรุ่นโทรศัพท์ / อุปกรณ์ที่ใช้'}), 400

    image_filename = None
    file = request.files.get('image')
    if file and file.filename:
        import secrets as _secrets
        allowed_exts = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
        ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        if ext not in allowed_exts:
            return jsonify({'success': False, 'message': 'รองรับเฉพาะไฟล์รูปภาพ (.png, .jpg, .jpeg, .webp, .gif)'}), 400
        raw_bytes = file.read()
        if not raw_bytes:
            return jsonify({'success': False, 'message': 'ไฟล์ภาพที่แนบมีขนาด 0 ไบต์ กรุณาเลือกรูปใหม่'}), 400
        if len(raw_bytes) > 8 * 1024 * 1024:
            return jsonify({'success': False, 'message': 'ไฟล์ภาพต้องมีขนาดไม่เกิน 8 MB'}), 400
        safe_ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        rand_hex = _secrets.token_hex(3)
        image_filename = f"fb_{safe_ts}_{rand_hex}.{ext}"
        save_path = os.path.join(app.config['FEEDBACK_FOLDER'], image_filename)
        with open(save_path, 'wb') as out_f:
            out_f.write(raw_bytes)

    user_id = session.get('user_id')
    username = session.get('username') or 'Guest'
    role = session.get('role') or 'guest'
    created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        INSERT INTO feedback_reports
            (user_id, username, role, page_url, device_model, screen_size, description, image_filename, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
    """, (user_id, username, role, page_url, device_model, screen_size, description, image_filename, created_at))
    fb_id = c.lastrowid
    conn.commit()
    conn.close()

    return jsonify({
        'success': True,
        'id': fb_id,
        'message': 'ส่ง Feedback เรียบร้อยแล้ว ขอบคุณที่ช่วยแจ้งปัญหาครับ!'
    })


@app.route('/api/ping')
def api_ping():
    resp = jsonify({'ok': True, 'service': 'kku-shooting-club'})
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


if __name__ == '__main__':
    init_db()
    # รันบน 0.0.0.0 เพื่อรองรับทั้ง Localhost และการเข้าใช้งานผ่านอุปกรณ์มือถือ/แท็บเล็ตในวง WiFi เครือข่ายเดียวกัน
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)