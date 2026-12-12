// ==========================================
// 1. KNOWLEDGE BASE FOR AI CHATBOT
// ==========================================
const BASE_KNOWLEDGE = [
    {
        id: "register",
        title: "การสมัครสมาชิกชมรม & อีเมล @kkumail.com",
        keywords: ["สมัคร", "สมาชิก", "kkumail", "อีเมล", "email", "ลงทะเบียน", "register", "เงื่อนไข", "คณะ", "รหัสนักศึกษา"],
        answer: `การสมัครสมาชิกชมรมกีฬายิงปืน มข. มีเงื่อนไขดังนี้ครับ:<br>
            <ul>
                <li>ต้องใช้อีเมลสถาบัน <code>@kkumail.com</code> เท่านั้น</li>
                <li>กรอกข้อมูลนักศึกษา คณะ ชั้นปี และเบอร์โทรศัพท์</li>
                <li>อัปโหลดหรือครอปรูปโปรไฟล์ (สัดส่วน 1:1) หรือใช้รูปมาตรฐานของระบบ</li>
                <li>อ่านและยอมรับ <strong>กฎความปลอดภัย 4 ประการแห่งการใช้อาวุธปืน</strong> ก่อนยืนยัน</li>
            </ul>`,
        follow_ups: ["บัตรสมาชิกดิจิทัลใช้งานยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?"]
    },
    {
        id: "digital_card",
        title: "บัตรสมาชิกดิจิทัล & QR Code",
        keywords: ["บัตร", "การ์ด", "card", "qr", "คิวอาร์", "สแกน", "ยืนยันตัวตน", "หน้าสนาม"],
        answer: `สมาชิกทุกคนที่เข้าสู่ระบบแล้วจะได้รับ <strong>บัตรสมาชิกดิจิทัล (Digital Member Card)</strong> ที่มี Dynamic QR Code ประจำตัว:<br>
            <ul>
                <li>เข้าดูได้ที่เมนู <strong>บัตรสมาชิก</strong> หลังล็อกอิน</li>
                <li>ใช้แสดงให้คณะกรรมการสแกน ณ สนามยิงปืนเพื่อเบิกจ่ายกระสุนและเป้าซ้อมลงช่องยิงแบบเรียลไทม์</li>
                <li>หากไม่สะดวกสแกนกล้อง กรรมการสามารถค้นหาด้วยชื่อ นามสกุล หรือรหัสนักศึกษาแทนได้ครับ</li>
            </ul>`,
        follow_ups: ["เบิกกระสุนที่สนามยังไง?", "ติดตั้งเป็นแอปบนมือถือได้ไหม?"]
    },
    {
        id: "safety_rules",
        title: "กฎความปลอดภัย 4 ประการแห่งการใช้อาวุธปืน",
        keywords: ["กฎ", "ปลอดภัย", "ความปลอดภัย", "safety", "อันตราย", "ข้อห้าม", "ปืน", "นิ้ว", "ลำกล้อง", "ไกปืน"],
        answer: `สมาชิกทุกคนต้องปฏิบัติตาม <strong>กฎความปลอดภัย 4 ประการ (Four Universal Gun Safety Rules)</strong> อย่างเคร่งครัด:<br>
            <ol>
                <li><strong>คิดเสมอว่าปืนทุกกระบอกมีกระสุนบรรจุอยู่</strong></li>
                <li><strong>ห้ามหันปากลำกล้องไปในทิศทางที่ไม่อยากทำลาย</strong></li>
                <li><strong>อย่านำนิ้วเข้าโกร่งไกจนกว่าจะเล็งเป้าหมายพร้อมยิง</strong></li>
                <li><strong>ต้องมั่นใจในเป้าหมายและสิ่งที่อยู่ด้านหลังเป้าหมายเสมอ</strong></li>
            </ol>
            นอกจากนี้ ควรสวมแว่นตานิรภัยและที่ครอบหูทุกครั้งเมื่ออยู่ในแนวยิงครับ`,
        follow_ups: ["สมัครสมาชิกต้องทำยังไง?", "มีกระสุนชนิดไหนให้ซ้อมบ้าง?"]
    },
    {
        id: "ammo_targets",
        title: "ชนิดกระสุนและเป้าซ้อมที่มีให้บริการ",
        keywords: ["กระสุน", "ลูกปืน", "เป้า", "ammo", "target", ".177", "177", ".22", "22", "cci", "rws", "อัดลม", "ลูกกรด", "ราคา", "คลัง"],
        answer: `คลังพัสดุของชมรมรองรับกระสุนและเป้าซ้อมมาตรฐานดังนี้ครับ:<br>
            <ul>
                <li><strong>กระสุนขนาด .177 นิ้ว (ลูกเบอร์ 1)</strong> — สำหรับปืนสั้นและปืนยาวอัดลม</li>
                <li><strong>กระสุนขนาด .22 LR (CCI Standard Velocity)</strong> — ลูกกรดมาตรฐาน</li>
                <li><strong>กระสุนขนาด .22 LR (RWS Target Rifle)</strong> — ลูกกรดสำหรับฝึกซ้อม/แข่งขัน</li>
                <li><strong>เป้าปืนสั้นมาตรฐาน</strong> และ <strong>เป้าปืนยาวมาตรฐาน</strong></li>
            </ul>
            สามารถตรวจสอบราคาและยอดคงเหลือในคลังแบบเรียลไทม์ได้ในหน้าแดชบอร์ดสมาชิกหลังเข้าสู่ระบบครับ`,
        follow_ups: ["สั่งซื้อกระสุนและจ่ายเงินยังไง?", "เบิกกระสุนที่สนามยังไง?"]
    },
    {
        id: "order_payment",
        title: "การสั่งซื้อกระสุน ชำระเงิน PromptPay และแนบสลิป",
        keywords: ["ซื้อ", "สั่งซื้อ", "จ่าย", "โอน", "สลิป", "promptpay", "พร้อมเพย์", "ชำระเงิน", "อนุมัติ", "ครอป", "order", "slip"],
        answer: `ขั้นตอนการสั่งซื้อกระสุนและเป้าซ้อมผ่านระบบ:<br>
            <ol>
                <li>เข้าสู่ระบบสมาชิก แล้วเลือกชนิดและจำนวนกระสุน/เป้าที่ต้องการ</li>
                <li>ระบบจะคำนวณยอดรวมสุทธิและแสดง <strong>QR Code PromptPay</strong> ของชมรม</li>
                <li>โอนเงินแล้วอัปโหลดสลิป พร้อมใช้เครื่องมือครอปตัดภาพ (Cropper) ให้เห็นยอดและเวลาชัดเจน</li>
                <li>รอคณะกรรมการตรวจสอบและอนุมัติสลิป เมื่ออนุมัติแล้วยอดกระสุน/เป้าจะเข้ากระเป๋าของคุณทันที</li>
            </ol>`,
        follow_ups: ["เบิกกระสุนที่สนามยังไง?", "บัตรสมาชิกดิจิทัลใช้งานยังไง?"]
    },
    {
        id: "range_withdraw",
        title: "การเบิกจ่ายกระสุนและคืนอุปกรณ์ ณ สนามยิงปืน",
        keywords: ["เบิก", "คืน", "สนาม", "ช่องยิง", "กระเป๋า", "สแกนเนอร์", "withdraw", "return"],
        answer: `เมื่อมียอดกระสุน/เป้าอยู่ในกระเป๋าแล้ว การเบิกใช้งานที่สนามทำได้ง่ายมากครับ:<br>
            <ul>
                <li>เปิด <strong>บัตรสมาชิกดิจิทัล</strong> เพื่อแสดง QR Code ให้คณะกรรมการประจำสนามสแกน</li>
                <li>กรรมการจะตัดยอดเบิกจ่ายลงช่องยิงให้แบบเรียลไทม์ (ระบบป้องกันการเบิกเกินยอดคงเหลือ)</li>
                <li>สามารถดูประวัติการเบิกจ่ายย้อนหลังได้ในหน้าสมาชิกของคุณ</li>
            </ul>`,
        follow_ups: ["สั่งซื้อกระสุนและจ่ายเงินยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?"]
    },
    {
        id: "forgot_password",
        title: "ลืมรหัสผ่าน & การกู้คืนด้วยรหัส OTP",
        keywords: ["ลืม", "รหัสผ่าน", "password", "otp", "รีเซ็ต", "reset", "เปลี่ยนรหัส", "เข้าไม่ได้"],
        answer: `หากลืมรหัสผ่าน สามารถกู้คืนบัญชีได้ด้วยตนเองผ่านระบบ <strong>OTP</strong>:<br>
            <ol>
                <li>กดปุ่ม <strong>ลืมรหัสผ่าน?</strong> ที่หน้าเข้าสู่ระบบ</li>
                <li>กรอกอีเมล <code>@kkumail.com</code> ที่ใช้สมัคร</li>
                <li>นำรหัส OTP 6 หลักที่ส่งไปยังอีเมลมากรอกยืนยัน (รหัสมีอายุ <strong>5 นาที</strong>) แล้วตั้งรหัสผ่านใหม่ได้ทันที</li>
            </ol>`,
        follow_ups: ["สมัครสมาชิกต้องทำยังไง?"]
    },
    {
        id: "operator_role",
        title: "การสมัครและหน้าที่ของคณะกรรมการชมรม (Operator)",
        keywords: ["กรรมการ", "operator", "เจ้าหน้าที่", "ผู้ดูแล", "อนุมัติ", "admin", "god"],
        answer: `ระบบแบ่งสิทธิ์การใช้งานเป็น 3 ระดับ ได้แก่ สมาชิก (Member), คณะกรรมการชมรม (Operator) และผู้ดูแลระบบสูงสุด (God Admin):<br>
            <ul>
                <li>ผู้ที่จะเข้าใช้งานในฐานะ <strong>คณะกรรมการ (Operator)</strong> สามารถลงทะเบียนส่งคำขอได้ที่หน้าเข้าสู่ระบบ (โหมดกรรมการ)</li>
                <li>บัญชีกรรมการจะต้องผ่านการอนุมัติจากผู้ดูแลระบบสูงสุดก่อนจึงจะสามารถตรวจสลิป สแกนเบิกจ่าย และจัดการคลังพัสดุได้ครับ</li>
            </ul>`,
        follow_ups: ["สมัครสมาชิกต้องทำยังไง?", "ติดตั้งเป็นแอปบนมือถือได้ไหม?"]
    },
    {
        id: "pwa_install",
        title: "การติดตั้งเว็บเป็นแอปบนมือถือ (PWA)",
        keywords: ["แอป", "app", "pwa", "มือถือ", "ios", "android", "iphone", "ติดตั้ง", "หน้าจอ", "เพิ่มลง"],
        answer: `เว็บระบบชมรมรองรับ <strong>Progressive Web App (PWA)</strong> สามารถติดตั้งไว้บนหน้าจอมือถือเหมือนแอปทั่วไปได้ครับ:<br>
            <ul>
                <li><strong>iPhone / Safari:</strong> กดปุ่ม <em>แชร์ (Share)</em> ด้านล่าง แล้วเลือก <strong>เพิ่มไปยังหน้าจอโฮม (Add to Home Screen)</strong></li>
                <li><strong>Android / Chrome:</strong> กดเมนูจุดสามจุดมุมขวาบน แล้วเลือก <strong>ติดตั้งแอป (Install App)</strong> หรือ <em>เพิ่มลงในหน้าจอหลัก</em></li>
            </ul>`,
        follow_ups: ["บัตรสมาชิกดิจิทัลใช้งานยังไง?", "ลืมรหัสผ่านทำไง?"]
    },
    {
        id: "security_privacy",
        title: "ความปลอดภัยของข้อมูลส่วนตัวและรหัสผ่าน",
        keywords: ["ข้อมูล", "ความเป็นส่วนตัว", "แฮช", "scrypt", "privacy", "ปลอดภัยไหม", "session"],
        answer: `ระบบออกแบบโดยคำนึงถึงความปลอดภัยของข้อมูลสมาชิกเป็นหลัก:<br>
            <ul>
                <li>รหัสผ่านทั้งหมดถูกเข้ารหัสทางเดียวด้วยมาตรฐาน <strong>Scrypt</strong> ไม่มีการเก็บรหัสผ่านแบบข้อความปกติ</li>
                <li>จำกัดการสมัครเฉพาะอีเมล <code>@kkumail.com</code> และใช้ Session แบบ <code>HttpOnly</code></li>
                <li>ภาพสลิปและรูปโปรไฟล์ถูกประมวลผลและจัดเก็บอย่างเป็นระบบภายในเซิร์ฟเวอร์ของชมรม</li>
            </ul>`,
        follow_ups: ["ลืมรหัสผ่านทำไง?", "สมัครสมาชิกต้องทำยังไง?"]
    }
];

const LS_KB_KEY = "kku_faq_custom_kb";
const LS_UNANSWERED_KEY = "kku_faq_unanswered";

let customKnowledge = [];
let unansweredItems = [];
let serverAvailable = false;

function getCombinedKnowledge() {
    return [...customKnowledge, ...BASE_KNOWLEDGE];
}

async function syncWithServerOrLocal() {
    try {
        const [kbRes, unRes] = await Promise.all([
            fetch("/api/knowledge"),
            fetch("/api/unanswered")
        ]);
        if (kbRes.ok && unRes.ok) {
            serverAvailable = true;
            customKnowledge = await kbRes.json();
            unansweredItems = await unRes.json();
            localStorage.setItem(LS_KB_KEY, JSON.stringify(customKnowledge));
            localStorage.setItem(LS_UNANSWERED_KEY, JSON.stringify(unansweredItems));
            renderAdminLists();
            return;
        }
    } catch (_) {
        serverAvailable = false;
    }

    // Fallback to localStorage when opened directly as static HTML
    try {
        customKnowledge = JSON.parse(localStorage.getItem(LS_KB_KEY) || "[]");
        unansweredItems = JSON.parse(localStorage.getItem(LS_UNANSWERED_KEY) || "[]");
    } catch (_) {
        customKnowledge = [];
        unansweredItems = [];
    }
    renderAdminLists();
}

function matchFaqBot(query) {
    const q = (query || "").trim().toLowerCase();
    if (!q) {
        return {
            reply: "สวัสดีครับ! พิมพ์คำถามเกี่ยวกับชมรมกีฬายิงปืน มข. ได้เลยนะครับ",
            source: "KKU Shoot AI",
            follow_ups: ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?"]
        };
    }

    const greetings = ["สวัสดี", "หวัดดี", "ดีครับ", "ดีค่ะ", "ทักทาย", "hello", "hi", "hey"];
    if (q.length <= 20 && greetings.some(g => q === g || q.startsWith(g + " "))) {
        return {
            reply: "สวัสดีครับ! ยินดีต้อนรับสู่ระบบผู้ช่วย AI ของ <strong>ชมรมกีฬายิงปืน มหาวิทยาลัยขอนแก่น</strong> 🎯<br>มีข้อสงสัยเรื่องการสมัครสมาชิก กฎสนาม กระสุน หรือการใช้งานระบบ สอบถามได้เลยครับ!",
            source: "KKU Shoot AI",
            follow_ups: ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "สั่งซื้อกระสุนและจ่ายเงินยังไง?"]
        };
    }

    const thanks = ["ขอบคุณ", "ขอบใจ", "thank", "thanks", "โอเค", "ok", "เข้าใจแล้ว"];
    if (q.length <= 25 && thanks.some(t => q.includes(t))) {
        return {
            reply: "ยินดีครับ! หากมีคำถามเพิ่มเติมเกี่ยวกับชมรมหรือการฝึกซ้อม ถามผมได้ตลอดเวลาเลยนะครับ 🎯",
            source: "KKU Shoot AI",
            follow_ups: ["กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "บัตรสมาชิกดิจิทัลใช้งานยังไง?"]
        };
    }

    let bestItem = null;
    let bestScore = 0;

    for (const item of getCombinedKnowledge()) {
        let score = 0;
        for (const kw of item.keywords || []) {
            if (q.includes(kw.toLowerCase())) {
                score += 2 + Math.min(Math.floor(kw.length / 3), 3);
            }
        }
        const titleLower = (item.title || "").toLowerCase();
        for (const word of q.split(/\s+/)) {
            if (word.length >= 2 && titleLower.includes(word)) {
                score += 2;
            }
        }
        if (score > bestScore) {
            bestScore = score;
            bestItem = item;
        }
    }

    if (bestItem && bestScore >= 2) {
        return {
            reply: bestItem.answer,
            source: `อ้างอิง: ${bestItem.title}`,
            follow_ups: bestItem.follow_ups || []
        };
    }

    return {
        unmatched: true,
        reply: `ขออภัยครับ ผมยังไม่พบคำสำคัญที่ตรงกับคำถามนี้ในระบบ <strong>แต่ระบบได้บันทึกและแจ้งเตือนคำถามนี้ไปยังผู้ดูแลชมรมแล้วครับ</strong> 🔔<br>เมื่อผู้ดูแลเพิ่มคำตอบและคำสำคัญเรียบร้อย AI จะสามารถตอบคำถามนี้ได้ทันทีครับ`,
        source: "แจ้งเตือนผู้ดูแลแล้ว (รอเพิ่มคำสำคัญ)",
        follow_ups: ["สมัครสมาชิกต้องทำยังไง?", "กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?", "สั่งซื้อกระสุนและจ่ายเงินยังไง?"]
    };
}

// ==========================================
// 2. UNANSWERED NOTIFICATION & ADMIN LEARNING
// ==========================================
function triggerAdminNotification(question) {
    // 1. Toast UI
    const toastEl = document.getElementById("adminNotifyToast");
    const toastMsg = document.getElementById("toastMessage");
    if (toastEl && toastMsg) {
        toastMsg.textContent = `คำถามใหม่: "${question}"`;
        bootstrap.Toast.getOrCreateInstance(toastEl, { delay: 5000 }).show();
    }

    // 2. Browser Desktop Notification
    if ("Notification" in window && Notification.permission === "granted") {
        new Notification("KKU Shooting Club — คำถามใหม่ที่ AI ยังตอบไม่ได้", {
            body: `"${question}" (คลิกเพื่อเปิดหน้าแอดมินเพิ่มคำสำคัญ)`,
            icon: "club_logo.png"
        });
    }
}

async function reportUnansweredQuestion(question) {
    const cleanQ = question.trim();
    if (!cleanQ) return;

    if (serverAvailable) {
        try {
            await fetch("/api/unanswered", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question: cleanQ })
            });
            await syncWithServerOrLocal();
        } catch (_) {}
    } else {
        const exists = unansweredItems.some(i => i.question.toLowerCase() === cleanQ.toLowerCase());
        if (!exists) {
            unansweredItems.unshift({
                id: `q_${Date.now()}`,
                question: cleanQ,
                created_at: new Date().toLocaleString("th-TH"),
                status: "pending"
            });
            localStorage.setItem(LS_UNANSWERED_KEY, JSON.stringify(unansweredItems));
            renderAdminLists();
        }
    }

    triggerAdminNotification(cleanQ);
}

function escapeHtml(str) {
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

function renderAdminLists() {
    const badge = document.getElementById("unansweredBadge");
    const tabCount = document.getElementById("unansweredTabCount");
    const learnedCount = document.getElementById("learnedCount");
    const unansweredList = document.getElementById("unansweredList");
    const learnedList = document.getElementById("learnedList");

    const count = unansweredItems.length;
    if (badge) {
        badge.textContent = count;
        badge.classList.toggle("d-none", count === 0);
    }
    if (tabCount) tabCount.textContent = count;
    if (learnedCount) learnedCount.textContent = customKnowledge.length;

    if (unansweredList) {
        if (count === 0) {
            unansweredList.innerHTML = `<div class="text-center text-secondary py-4 small"><i class="bi bi-check-circle fs-3 d-block mb-2 text-success"></i>ยังไม่มีคำถามค้างตอบครับ</div>`;
        } else {
            unansweredList.innerHTML = unansweredItems.map(item => {
                const suggestedKeywords = item.question.split(/\s+/).filter(w => w.length >= 2).join(", ");
                return `
                <div class="p-3 rounded-3 border border-warning border-opacity-25 bg-black bg-opacity-25 mb-3">
                    <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                        <div>
                            <span class="badge bg-warning text-dark me-1">รอคำตอบ</span>
                            <strong class="text-white">"${escapeHtml(item.question)}"</strong>
                        </div>
                        <small class="text-secondary text-nowrap">${escapeHtml(item.created_at || "")}</small>
                    </div>
                    <form class="teach-ai-form" data-id="${escapeHtml(item.id)}">
                        <div class="row g-2 mb-2">
                            <div class="col-md-6">
                                <input type="text" class="form-control form-control-sm bg-dark text-light border-secondary" name="title" placeholder="หัวข้อคำถาม" value="${escapeHtml(item.question)}" required>
                            </div>
                            <div class="col-md-6">
                                <input type="text" class="form-control form-control-sm bg-dark text-light border-secondary" name="keywords" placeholder="คำสำคัญ คั่นด้วยลูกน้ำ (,)" value="${escapeHtml(suggestedKeywords)}" required>
                            </div>
                        </div>
                        <textarea class="form-control form-control-sm bg-dark text-light border-secondary mb-2" name="answer" rows="2" placeholder="พิมพ์คำตอบที่จะให้ AI ตอบ..." required></textarea>
                        <div class="d-flex gap-2">
                            <button type="submit" class="btn btn-sm btn-success"><i class="bi bi-check-lg me-1"></i>บันทึก &amp; สอน AI ทันที</button>
                            <button type="button" class="btn btn-sm btn-outline-secondary resolve-only-btn" data-id="${escapeHtml(item.id)}">ปิดรายการนี้</button>
                        </div>
                    </form>
                </div>`;
            }).join("");

            unansweredList.querySelectorAll(".teach-ai-form").forEach(form => {
                form.addEventListener("submit", async (e) => {
                    e.preventDefault();
                    const id = form.dataset.id;
                    const title = form.title.value.trim();
                    const keywords = form.keywords.value.split(",").map(k => k.trim().toLowerCase()).filter(Boolean);
                    const answer = form.answer.value.trim().replace(/\n/g, "<br>");
                    await teachAiAndResolve(id, { title, keywords, answer });
                });
            });

            unansweredList.querySelectorAll(".resolve-only-btn").forEach(btn => {
                btn.addEventListener("click", () => resolveUnansweredOnly(btn.dataset.id));
            });
        }
    }

    if (learnedList) {
        if (customKnowledge.length === 0) {
            learnedList.innerHTML = `<div class="text-center text-secondary py-4 small">ยังไม่มีคำสำคัญที่สอนเพิ่มเติม</div>`;
        } else {
            learnedList.innerHTML = customKnowledge.map(k => `
                <div class="p-3 rounded-3 border border-info border-opacity-25 bg-black bg-opacity-25 mb-2">
                    <div class="fw-medium text-info mb-1">${escapeHtml(k.title)}</div>
                    <div class="small text-secondary mb-1">คำสำคัญ: ${(k.keywords || []).map(w => `<code>${escapeHtml(w)}</code>`).join(" ")}</div>
                    <div class="small text-light">${k.answer}</div>
                </div>
            `).join("");
        }
    }
}

async function teachAiAndResolve(itemId, entry) {
    if (serverAvailable) {
        await fetch("/api/knowledge", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(entry)
        });
        await fetch(`/api/unanswered/${encodeURIComponent(itemId)}/resolve`, { method: "POST" });
        await syncWithServerOrLocal();
    } else {
        customKnowledge.unshift({
            id: `custom_${Date.now()}`,
            ...entry
        });
        unansweredItems = unansweredItems.filter(i => i.id !== itemId);
        localStorage.setItem(LS_KB_KEY, JSON.stringify(customKnowledge));
        localStorage.setItem(LS_UNANSWERED_KEY, JSON.stringify(unansweredItems));
        renderAdminLists();
    }
}

async function resolveUnansweredOnly(itemId) {
    if (serverAvailable) {
        await fetch(`/api/unanswered/${encodeURIComponent(itemId)}/resolve`, { method: "POST" });
        await syncWithServerOrLocal();
    } else {
        unansweredItems = unansweredItems.filter(i => i.id !== itemId);
        localStorage.setItem(LS_UNANSWERED_KEY, JSON.stringify(unansweredItems));
        renderAdminLists();
    }
}

// Browser notification button & webhook config
const enableBrowserNotifyBtn = document.getElementById("enableBrowserNotifyBtn");
const browserNotifyStatus = document.getElementById("browserNotifyStatus");

function updateNotifyStatusText() {
    if (!browserNotifyStatus) return;
    if (!("Notification" in window)) {
        browserNotifyStatus.textContent = "เบราว์เซอร์นี้ไม่รองรับการแจ้งเตือน";
    } else if (Notification.permission === "granted") {
        browserNotifyStatus.textContent = "✅ เปิดการแจ้งเตือนบนเบราว์เซอร์เรียบร้อยแล้ว";
    } else if (Notification.permission === "denied") {
        browserNotifyStatus.textContent = "❌ การแจ้งเตือนถูกบล็อก (กรุณาอนุญาตในการตั้งค่าเบราว์เซอร์)";
    } else {
        browserNotifyStatus.textContent = "ยังไม่ได้เปิดใช้งาน (กดปุ่มด้านบนเพื่ออนุญาต)";
    }
}
updateNotifyStatusText();

if (enableBrowserNotifyBtn) {
    enableBrowserNotifyBtn.addEventListener("click", async () => {
        if ("Notification" in window) {
            await Notification.requestPermission();
            updateNotifyStatusText();
        }
    });
}

const notifyConfigForm = document.getElementById("notifyConfigForm");
if (notifyConfigForm) {
    fetch("/api/notify_config").then(r => r.ok ? r.json() : {}).then(cfg => {
        if (cfg.discord_webhook) document.getElementById("discordWebhookInput").value = cfg.discord_webhook;
        if (cfg.telegram_bot_token) document.getElementById("tgTokenInput").value = cfg.telegram_bot_token;
        if (cfg.telegram_chat_id) document.getElementById("tgChatIdInput").value = cfg.telegram_chat_id;
    }).catch(() => {});

    notifyConfigForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const payload = {
            discord_webhook: document.getElementById("discordWebhookInput").value.trim(),
            telegram_bot_token: document.getElementById("tgTokenInput").value.trim(),
            telegram_chat_id: document.getElementById("tgChatIdInput").value.trim()
        };
        try {
            await fetch("/api/notify_config", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const msg = document.getElementById("notifySavedMsg");
            msg.classList.remove("d-none");
            setTimeout(() => msg.classList.add("d-none"), 3000);
        } catch (_) {}
    });
}

// ==========================================
// 3. FIXED FAQ FILTER & ACCORDION
// ==========================================
const faqCards = Array.from(document.querySelectorAll('.faq-card'));
const searchInput = document.getElementById('faqSearchInput');
const searchClear = document.getElementById('faqSearchClear');
const catPills = document.querySelectorAll('.cat-pill');
const faqEmptyState = document.getElementById('faqEmptyState');
const toggleAllBtn = document.getElementById('toggleAllBtn');
const faqCountBadge = document.getElementById('faqCountBadge');

let activeCategory = 'all';
let allExpanded = false;

faqCards.forEach(card => {
    const btn = card.querySelector('.faq-q-btn');
    btn.addEventListener('click', () => {
        card.classList.toggle('open');
    });
});

function filterFaqs() {
    const query = searchInput.value.trim().toLowerCase();
    searchClear.style.display = query ? 'block' : 'none';

    let visibleCount = 0;
    faqCards.forEach(card => {
        const cat = card.dataset.cat;
        const haystack = (card.innerText + ' ' + (card.dataset.search || '')).toLowerCase();
        const matchCat = (activeCategory === 'all' || cat === activeCategory);
        const matchQuery = (!query || haystack.includes(query));

        if (matchCat && matchQuery) {
            card.style.display = '';
            visibleCount++;
            if (query) card.classList.add('open');
        } else {
            card.style.display = 'none';
        }
    });

    faqCountBadge.textContent = visibleCount;
    faqEmptyState.classList.toggle('d-none', visibleCount > 0);
}

searchInput.addEventListener('input', filterFaqs);
searchClear.addEventListener('click', () => {
    searchInput.value = '';
    filterFaqs();
    searchInput.focus();
});

catPills.forEach(pill => {
    pill.addEventListener('click', () => {
        catPills.forEach(p => p.classList.remove('active'));
        pill.classList.add('active');
        activeCategory = pill.dataset.cat;
        filterFaqs();
    });
});

toggleAllBtn.addEventListener('click', () => {
    allExpanded = !allExpanded;
    faqCards.forEach(card => {
        if (card.style.display !== 'none') {
            card.classList.toggle('open', allExpanded);
        }
    });
    toggleAllBtn.innerHTML = allExpanded
        ? '<i class="bi bi-arrows-collapse me-1"></i>ย่อทั้งหมด'
        : '<i class="bi bi-arrows-expand me-1"></i>เปิดทั้งหมด';
});

document.getElementById('askAiFromEmptyBtn').addEventListener('click', () => {
    const q = searchInput.value.trim();
    if (q) askAiFromFaq(q);
});

// ==========================================
// 4. MOBILE TAB SWITCHER
// ==========================================
function switchMobileTab(tab) {
    const faqCol = document.getElementById('faqColumn');
    const aiCol = document.getElementById('aiColumn');
    const tabFaqBtn = document.getElementById('tabFaqBtn');
    const tabAiBtn = document.getElementById('tabAiBtn');

    if (tab === 'ai') {
        faqCol.classList.add('mobile-hidden');
        aiCol.classList.remove('mobile-hidden');
        tabFaqBtn.classList.remove('active');
        tabAiBtn.classList.add('active');
    } else {
        aiCol.classList.add('mobile-hidden');
        faqCol.classList.remove('mobile-hidden');
        tabAiBtn.classList.remove('active');
        tabFaqBtn.classList.add('active');
    }
}
if (window.innerWidth < 992) {
    document.getElementById('aiColumn').classList.add('mobile-hidden');
}

// ==========================================
// 5. CHATBOT UI CONTROLLER
// ==========================================
const chatMessages = document.getElementById('chatMessages');
const chatForm = document.getElementById('chatForm');
const chatInput = document.getElementById('chatInput');
const chatSendBtn = document.getElementById('chatSendBtn');
const clearChatBtn = document.getElementById('clearChatBtn');

function appendMessage(role, htmlContent, meta = {}) {
    const row = document.createElement('div');
    row.className = `msg-row ${role}`;

    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    if (role === 'user') {
        bubble.textContent = htmlContent;
    } else {
        bubble.innerHTML = htmlContent;
    }
    row.appendChild(bubble);

    if (role === 'bot' && meta.source) {
        const src = document.createElement('div');
        src.className = 'msg-source';
        src.innerHTML = `<i class="bi bi-stars text-info me-1"></i>${meta.source}`;
        row.appendChild(src);
    }

    if (role === 'bot' && Array.isArray(meta.follow_ups) && meta.follow_ups.length > 0) {
        const chipRow = document.createElement('div');
        chipRow.className = 'chip-row';
        meta.follow_ups.forEach(text => {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'suggestion-chip';
            chip.textContent = text;
            chip.addEventListener('click', () => sendUserQuery(text));
            chipRow.appendChild(chip);
        });
        row.appendChild(chipRow);
    }

    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function showTypingIndicator() {
    const row = document.createElement('div');
    row.className = 'msg-row bot';
    row.id = 'typingRow';
    row.innerHTML = `
        <div class="msg-bubble py-2 px-3">
            <div class="typing-dots"><span></span><span></span><span></span></div>
        </div>
    `;
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function removeTypingIndicator() {
    const el = document.getElementById('typingRow');
    if (el) el.remove();
}

function initChat() {
    chatMessages.innerHTML = '';
    appendMessage(
        'bot',
        'สวัสดีครับ! ผมคือ <strong>KKU Shoot AI</strong> 🎯<br>ถามผมได้ทุกเรื่องเกี่ยวกับชมรมกีฬายิงปืน มข. ไม่ว่าจะเป็นการสมัครสมาชิก กฎความปลอดภัย กระสุน หรือการชำระเงินครับ',
        {
            source: 'พร้อมให้บริการ',
            follow_ups: [
                'สมัครสมาชิกต้องทำยังไง?',
                'กฎความปลอดภัย 4 ข้อมีอะไรบ้าง?',
                'มีกระสุนชนิดไหนให้ซ้อมบ้าง?',
                'สั่งซื้อกระสุนและจ่ายเงินยังไง?',
                'ลืมรหัสผ่านทำไง?'
            ]
        }
    );
}

function sendUserQuery(text) {
    const msg = (text || '').trim();
    if (!msg) return;

    appendMessage('user', msg);
    chatInput.value = '';
    chatSendBtn.disabled = true;
    showTypingIndicator();

    setTimeout(() => {
        const data = matchFaqBot(msg);
        removeTypingIndicator();
        appendMessage('bot', data.reply, {
            source: data.source,
            follow_ups: data.follow_ups
        });
        if (data.unmatched) {
            reportUnansweredQuestion(msg);
        }
        chatSendBtn.disabled = false;
    }, 320);
}

function askAiFromFaq(question) {
    if (window.innerWidth < 992) {
        switchMobileTab('ai');
    }
    sendUserQuery(question);
}

chatForm.addEventListener('submit', (e) => {
    e.preventDefault();
    sendUserQuery(chatInput.value);
});

clearChatBtn.addEventListener('click', initChat);

syncWithServerOrLocal();
initChat();
