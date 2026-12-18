(function () {
    if (window.__kkuFeedbackWidgetLoaded) return;
    window.__kkuFeedbackWidgetLoaded = true;

    function detectDeviceHint() {
        const ua = navigator.userAgent || '';
        if (/iPad/i.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)) {
            return 'iPad (โปรดระบุรุ่น เช่น iPad Air 5)';
        }
        if (/iPhone/i.test(ua)) return 'iPhone (โปรดระบุรุ่น เช่น iPhone 13)';
        if (/SM-[A-Z0-9]+/i.test(ua)) {
            const m = ua.match(/SM-[A-Z0-9]+/i);
            return 'Samsung ' + m[0];
        }
        if (/Android/i.test(ua)) return 'Android (โปรดระบุรุ่นมือถือ)';
        if (/Windows/i.test(ua)) return 'Windows PC';
        if (/Macintosh/i.test(ua)) return 'Mac';
        return '';
    }

    function initWidget() {
        const hasMobileGunBar = !!document.querySelector('.mobile-gun-bar');

        const fab = document.createElement('button');
        fab.type = 'button';
        fab.className = 'kku-fb-fab' + (hasMobileGunBar ? ' above-mobile-bar' : '');
        fab.setAttribute('aria-label', 'แจ้งปัญหา / ส่ง Feedback');
        fab.innerHTML =
            '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
            '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>' +
            '</svg>' +
            '<span>แจ้งปัญหา</span>';

        const backdrop = document.createElement('div');
        backdrop.className = 'kku-fb-backdrop';
        backdrop.id = 'kkuFeedbackBackdrop';
        backdrop.innerHTML = `
            <div class="kku-fb-modal" role="dialog" aria-modal="true" aria-labelledby="kkuFbTitle">
                <div class="kku-fb-header">
                    <div>
                        <h3 class="kku-fb-title" id="kkuFbTitle">แจ้งปัญหา / ส่ง Feedback</h3>
                        <p class="kku-fb-sub">พบหน้าเว็บตกขอบ แสดงผลไม่ตรง หรือมีข้อเสนอแนะ แจ้งเราได้เลยครับ</p>
                    </div>
                    <button type="button" class="kku-fb-close" id="kkuFbCloseBtn" aria-label="ปิด">&times;</button>
                </div>

                <div class="kku-fb-meta" id="kkuFbMeta">-</div>
                <div class="kku-fb-msg" id="kkuFbMsg"></div>

                <form id="kkuFbForm">
                    <div class="kku-fb-field">
                        <label class="kku-fb-label" for="kkuFbDevice">
                            รุ่นโทรศัพท์ / อุปกรณ์ <span class="kku-fb-req">*</span>
                        </label>
                        <input type="text" id="kkuFbDevice" name="device_model" class="kku-fb-input"
                               placeholder="เช่น iPhone 13 mini, Samsung S23, iPad Air 5" required maxlength="120">
                    </div>

                    <div class="kku-fb-field">
                        <label class="kku-fb-label" for="kkuFbDesc">
                            รายละเอียดปัญหา / ข้อเสนอแนะ <span class="kku-fb-req">*</span>
                        </label>
                        <textarea id="kkuFbDesc" name="description" class="kku-fb-textarea"
                                  placeholder="เช่น ปุ่มชำระเงินตกขอบขวา, ตัวหนังสือซ้อนกัน, กดแล้วไม่ทำงาน..." required maxlength="2000"></textarea>
                    </div>

                    <div class="kku-fb-field">
                        <label class="kku-fb-label">แนบภาพหน้าจอ (ถ้ามี — ไม่เกิน 8 MB)</label>
                        <div class="kku-fb-drop" id="kkuFbDrop">
                            <span id="kkuFbDropText">คลิกเพื่อเลือกรูปภาพหน้าจอ (.png, .jpg, .webp)</span>
                            <input type="file" id="kkuFbImage" name="image" accept="image/png,image/jpeg,image/webp,image/gif">
                        </div>
                        <div class="kku-fb-preview-wrap" id="kkuFbPreviewWrap">
                            <img id="kkuFbPreviewImg" class="kku-fb-preview-img" src="" alt="Preview">
                            <div>
                                <button type="button" class="kku-fb-remove-img" id="kkuFbRemoveImg">ลบรูปที่แนบ</button>
                            </div>
                        </div>
                    </div>

                    <div class="kku-fb-actions">
                        <button type="button" class="kku-fb-btn-cancel" id="kkuFbCancelBtn">ยกเลิก</button>
                        <button type="submit" class="kku-fb-btn-submit" id="kkuFbSubmitBtn">ส่ง Feedback</button>
                    </div>
                </form>
            </div>
        `;

        document.body.appendChild(fab);
        document.body.appendChild(backdrop);

        const metaEl = document.getElementById('kkuFbMeta');
        const msgEl = document.getElementById('kkuFbMsg');
        const formEl = document.getElementById('kkuFbForm');
        const deviceEl = document.getElementById('kkuFbDevice');
        const descEl = document.getElementById('kkuFbDesc');
        const imgEl = document.getElementById('kkuFbImage');
        const dropText = document.getElementById('kkuFbDropText');
        const previewWrap = document.getElementById('kkuFbPreviewWrap');
        const previewImg = document.getElementById('kkuFbPreviewImg');
        const removeImgBtn = document.getElementById('kkuFbRemoveImg');
        const submitBtn = document.getElementById('kkuFbSubmitBtn');

        let previewUrl = null;

        function clearMsg() {
            msgEl.className = 'kku-fb-msg';
            msgEl.textContent = '';
        }

        function showMsg(type, text) {
            msgEl.className = 'kku-fb-msg ' + type;
            msgEl.textContent = text;
        }

        function clearImage() {
            imgEl.value = '';
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
                previewUrl = null;
            }
            previewImg.src = '';
            previewWrap.classList.remove('has-img');
            dropText.textContent = 'คลิกเพื่อเลือกรูปภาพหน้าจอ (.png, .jpg, .webp)';
        }

        function openModal() {
            clearMsg();
            const size = window.innerWidth + 'x' + window.innerHeight;
            metaEl.textContent = 'หน้า: ' + window.location.pathname + ' • ขนาดจอ: ' + size + ' px';
            if (!deviceEl.value.trim()) {
                const saved = (() => { try { return localStorage.getItem('kku_fb_device') || ''; } catch (_) { return ''; } })();
                deviceEl.value = saved || detectDeviceHint();
            }
            backdrop.classList.add('open');
        }

        function closeModal() {
            backdrop.classList.remove('open');
        }

        fab.addEventListener('click', openModal);
        document.getElementById('kkuFbCloseBtn').addEventListener('click', closeModal);
        document.getElementById('kkuFbCancelBtn').addEventListener('click', closeModal);
        backdrop.addEventListener('click', (e) => {
            if (e.target === backdrop) closeModal();
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && backdrop.classList.contains('open')) closeModal();
        });

        imgEl.addEventListener('change', () => {
            clearMsg();
            const f = imgEl.files && imgEl.files[0];
            if (!f) {
                clearImage();
                return;
            }
            if (f.size > 8 * 1024 * 1024) {
                clearImage();
                showMsg('err', 'ไฟล์ภาพต้องมีขนาดไม่เกิน 8 MB');
                return;
            }
            if (previewUrl) URL.revokeObjectURL(previewUrl);
            previewUrl = URL.createObjectURL(f);
            previewImg.src = previewUrl;
            previewWrap.classList.add('has-img');
            dropText.textContent = f.name;
        });

        removeImgBtn.addEventListener('click', clearImage);

        formEl.addEventListener('submit', async (e) => {
            e.preventDefault();
            clearMsg();
            const deviceVal = deviceEl.value.trim();
            const descVal = descEl.value.trim();
            if (!deviceVal || !descVal) {
                showMsg('err', 'กรุณากรอกรุ่นอุปกรณ์และรายละเอียดปัญหาให้ครบถ้วน');
                return;
            }

            try { localStorage.setItem('kku_fb_device', deviceVal); } catch (_) {}

            const fd = new FormData();
            fd.append('device_model', deviceVal);
            fd.append('description', descVal);
            fd.append('page_url', window.location.pathname + window.location.search);
            fd.append('screen_size', window.innerWidth + 'x' + window.innerHeight);
            if (imgEl.files && imgEl.files[0]) {
                fd.append('image', imgEl.files[0]);
            }

            submitBtn.disabled = true;
            submitBtn.textContent = 'กำลังส่ง...';
            try {
                const res = await fetch('/api/feedback', { method: 'POST', body: fd });
                const data = await res.json();
                if (data.success) {
                    showMsg('ok', data.message || 'ส่ง Feedback เรียบร้อยแล้ว!');
                    descEl.value = '';
                    clearImage();
                    setTimeout(closeModal, 1300);
                } else {
                    showMsg('err', data.message || 'ไม่สามารถส่งข้อมูลได้ กรุณาลองใหม่');
                }
            } catch (_) {
                showMsg('err', 'เกิดข้อผิดพลาดในการเชื่อมต่อ กรุณาลองใหม่อีกครั้ง');
            } finally {
                submitBtn.disabled = false;
                submitBtn.textContent = 'ส่ง Feedback';
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initWidget);
    } else {
        initWidget();
    }
})();
