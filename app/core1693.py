"""1.6.9.3 - toc do/chan, giu nhip an toan (hang doi muc 3).

Nam viec, tat ca KHONG tang nhip/khoi luong Google, khong goi song song:
1. Hoc nguong chan tu so su kien chan (chi so lieu, khong noi dung sach)
   -> goi y ngan sach phien/ngay than trong hon, khong bao gio tu nang
   tran va khong tu ap dung (user bam ap dung moi doi cai dat).
2. Doan Google tra loi hong/rong sau cac lan thu lai thuong: chia rieng
   doan do theo ranh gioi cau va gui tung nua mot lan, khong gui lai ca
   trang/lo. Chan/CAPTCHA/mat mang KHONG chia (giu duong cho nhu cu).
3. Gom lo theo chuong: doan van xuoi cac trang ke tiep trong cung chuong
   duoc lay truoc chung de lo day hon; thu tu doan va kiem tra tung doan
   khong doi nen dau ra giong het, chi it luot hon.
4. Nen anh gui Lens vua ro: chi thu nho anh rat lon (canh dai > 3600 px
   hoac > 10 trieu diem anh) xuong tran do, khong phong to, khong doi
   toa do tuong doi nen khung chu anh xa ve anh goc nhu cu.
5. Nhan Google cham bat thuong (3 luot lien tiep cham hon han muc thuong
   cua chinh dot) -> nghi ngan 90 giay roi tu dich tiep, toi da 1 lan
   nghi moi 30 phut; khong doi nhip gui sau nghi.
"""
from __future__ import annotations

import math
import re
import statistics
import time
from urllib.parse import quote_plus

# ------------------------------------------------------------------ 1. hoc nguong
MIN_BLOCK_EVENTS = 2
SUGGEST_FACTOR = 0.7  # goi y = 70% muc thap nhat da tung bi chan
SESSION_FLOOR = 20_000
DAY_FLOOR = 50_000


def _round_down(n, step=5_000):
    return int(n // step) * step


def suggest_budget(history, current_session, current_day):
    """Goi y ngan sach tu lich su chan. Tra dict hoac None.

    Chi goi y khi co >= 2 su kien chan co so lieu va muc goi y THAP hon
    tran hien tai (khong bao gio goi y nang tran: chua bi chan o muc cao
    hon khong chung minh muc do an toan). So lieu dung: ky tu phien va
    ky tu 24 gio tai thoi diem chan; lay muc THAP NHAT da quan sat.
    """
    rows = []
    for e in history or []:
        if not isinstance(e, dict):
            continue
        try:
            sess = int(e.get("session_chars") or 0)
            day = int(((e.get("windows") or {}).get("24h") or {}).get("chars") or 0)
        except (TypeError, ValueError):
            continue
        if sess > 0 or day > 0:
            rows.append((sess, day))
    if len(rows) < MIN_BLOCK_EVENTS:
        return None
    sess_vals = [s for s, _d in rows if s > 0]
    day_vals = [d for _s, d in rows if d > 0]
    out = {"events": len(rows)}
    if sess_vals:
        low = min(sess_vals)
        sug = max(SESSION_FLOOR, _round_down(low * SUGGEST_FACTOR))
        out["observed_session_min"] = low
        out["session_chars"] = min(int(current_session), sug)
    if day_vals:
        low = min(day_vals)
        sug = max(DAY_FLOOR, _round_down(low * SUGGEST_FACTOR))
        out["observed_day_min"] = low
        out["day_chars"] = min(int(current_day), sug)
    # Chi dang goi y khi it nhat mot tran thap hon hien tai ro rang.
    if (out.get("session_chars", current_session) >= current_session
            and out.get("day_chars", current_day) >= current_day):
        return None
    out["line"] = (
        "Từ %d lần Google chặn đã ghi (chỉ số liệu, không nội dung sách): "
        "mức thấp nhất từng bị chặn là %s ký tự/phiên, %s ký tự/24 giờ. "
        "Gợi ý ngân sách thận trọng: %s ký tự/phiên, %s ký tự/ngày. "
        "Bấm “Áp dụng gợi ý” mới đổi, app không tự đổi."
        % (out["events"],
           _fmt(out.get("observed_session_min", 0)),
           _fmt(out.get("observed_day_min", 0)),
           _fmt(out.get("session_chars", current_session)),
           _fmt(out.get("day_chars", current_day))))
    return out


def _fmt(n):
    return f"{int(n or 0):,}".replace(",", ".")


# ------------------------------------------------------------------ 5. Google cham
SLOW_MIN_S = 25.0        # luot cham hon muc nay moi xet
SLOW_FACTOR = 2.5        # va cham hon 2,5 lan muc thuong cua dot
SLOW_STREAK = 3          # 3 luot lien tiep
SLOW_REST_S = 90.0       # nghi ngan roi tu dich tiep
SLOW_REST_COOLDOWN_S = 1800.0  # toi da 1 lan nghi / 30 phut
_BASELINE_KEEP = 30


class SlowGoogleMonitor:
    """Nhan Google cham bat thuong tu thoi gian dap cua chinh dot dich.

    Muc thuong = trung vi cac luot truoc (can >= 5 luot). 3 luot lien
    tiep vua > 25 giay vua > 2,5 lan muc thuong -> nghi 90 giay mot lan.
    Luot nhanh xen giua pha chuoi. Sau nghi, muc thuong tinh lai tu cac
    luot sau nghi de khong nghi lap vo han.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._durations = []
        self._streak = 0
        self._last_rest_at = None
        self.rests = 0
        self.last_rest_line = ""

    def record(self, duration_s):
        """Ghi 1 luot Google dap. Tra so giay can nghi (0 = khong nghi)."""
        try:
            d = float(duration_s)
        except (TypeError, ValueError):
            return 0.0
        if not math.isfinite(d) or d < 0:
            return 0.0
        baseline = (statistics.median(self._durations)
                    if len(self._durations) >= 5 else None)
        slow = (baseline is not None and d >= SLOW_MIN_S
                and d >= SLOW_FACTOR * max(baseline, 1.0))
        self._durations.append(d)
        self._durations = self._durations[-_BASELINE_KEEP:]
        if not slow:
            self._streak = 0
            return 0.0
        self._streak += 1
        if self._streak < SLOW_STREAK:
            return 0.0
        now = self._clock()
        if (self._last_rest_at is not None
                and now - self._last_rest_at < SLOW_REST_COOLDOWN_S):
            self._streak = 0
            return 0.0
        self._last_rest_at = now
        self._streak = 0
        self._durations = []
        self.rests += 1
        self.last_rest_line = (
            "Google đang trả lời chậm bất thường (3 lượt liên tiếp chậm "
            "hơn hẳn mức thường của đợt này). App nghỉ ngắn %d giây rồi "
            "tự dịch tiếp, không cần bấm gì; nhịp gửi giữ nguyên."
            % int(SLOW_REST_S))
        return SLOW_REST_S


# ------------------------------------------------------------------ 2. chia doan loi
_SENT_SPLIT = re.compile(r"(?<=[.!?;:])\s+(?=[A-ZÀ-Ỹ0-9\"'(\[])")
_PLACEHOLDER = re.compile(r"__S[A-Z]\d+__")


def split_failed_segment(text, min_chars=240):
    """Chia doan dai thanh 2 nua tai ranh gioi cau gan giua nhat.

    Tra [nua1, nua2] hoac None (doan ngan / khong co ranh gioi cau /
    mot nua qua ngan). Khong cat giua placeholder bao ve, khong doi
    thu tu, ghep hai nua bang 1 dau cach = doan goc (tru khoang trang
    o diem cat).
    """
    t = str(text or "")
    if len(t) < min_chars:
        return None
    best = None
    for m in _SENT_SPLIT.finditer(t):
        cut = m.start()
        # Khong cat ngay sau placeholder (mat gan ket thuat ngu).
        if _PLACEHOLDER.search(t[max(0, cut - 12):cut]):
            continue
        score = abs(cut - len(t) / 2)
        if best is None or score < best[0]:
            best = (score, cut, m.end())
    if best is None:
        return None
    _score, cut, nxt = best
    a, b = t[:cut].strip(), t[nxt:].strip()
    if len(a) < 60 or len(b) < 60:
        return None
    return [a, b]


# ------------------------------------------------------------------ 3. gom lo chuong
def chapter_batches(pages, byte_cap=4800, seg_cap=160):
    """Gom doan cua cac trang trong cung chuong thanh lo day.

    pages: danh sach trang, moi trang la danh sach doan (thu tu doc).
    Tra (batches, stats): batches giu nguyen thu tu doan toan chuong,
    moi lo <= byte_cap byte da encode va <= seg_cap doan (cung tran lo
    Google hien tai). stats so sanh so lo neu gom tung trang rieng.
    """
    sep = len(quote_plus("\n\n"))
    batches, batch, used = [], [], 0

    def flush():
        nonlocal batch, used
        if batch:
            batches.append(batch)
            batch, used = [], 0

    per_page = 0
    for page in pages or []:
        page_batches, pb, pu = 0, [], 0
        for text in page or []:
            if not text or not str(text).strip():
                continue
            size = len(quote_plus(str(text)))
            if size > byte_cap:
                flush()
                batches.append([text])
                if pb:
                    page_batches += 1
                    pb, pu = [], 0
                page_batches += 1
                continue
            if batch and (used + sep + size > byte_cap
                          or len(batch) >= seg_cap):
                flush()
            used = size if not batch else used + sep + size
            batch.append(text)
            if pb and (pu + sep + size > byte_cap or len(pb) >= seg_cap):
                page_batches += 1
                pb, pu = [], 0
            pu = size if not pb else pu + sep + size
            pb.append(text)
        if pb:
            page_batches += 1
        per_page += page_batches
    flush()
    return batches, {"chapter_requests": len(batches),
                     "per_page_requests": per_page,
                     "saved_requests": max(0, per_page - len(batches))}


# ------------------------------------------------------------------ 4. nen anh Lens
LENS_MAX_SIDE = 3600
LENS_MAX_PIXELS = 10_000_000


def lens_image_plan(width, height):
    """(w2, h2, scale) anh gui Lens: chi thu nho anh rat lon."""
    w, h = max(1, int(width)), max(1, int(height))
    scale = min(1.0, LENS_MAX_SIDE / max(w, h),
                math.sqrt(LENS_MAX_PIXELS / float(w * h)))
    if scale >= 0.999:
        return w, h, 1.0
    return max(1, int(w * scale)), max(1, int(h * scale)), scale


def prepare_lens_image(img):
    """Anh gui Lens: xam + thu nho neu rat lon. Tra (anh, thong tin)."""
    w, h = img.size
    w2, h2, scale = lens_image_plan(w, h)
    out = img.convert("L")
    if scale < 1.0:
        from PIL import Image

        out = out.resize((w2, h2), Image.LANCZOS)
    return out, {"from": [w, h], "to": [w2, h2], "scale": round(scale, 4),
                 "pixels_saved_pct": round(
                     100.0 * (1 - (w2 * h2) / float(w * h)), 1)}


DECLUTTER_1693 = (
    "Bo muc menu 'Nhan hinh con thieu...' o menu chinh: cung hop thoai "
    "da co trong trinh sua (Danh sach -> Nhan hinh con thieu) va trong "
    "bao cao chat luong; menu 14 -> 13 muc, khong mat duong nao. "
    "Them 1 nut 'Ap dung goi y' trong Nang cao canh ngan sach (chi hien "
    "khi co goi y tu so chan) - tong dieu khien khong tang."
)
