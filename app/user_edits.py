"""Lop sua ban dich cua nguoi dung (thiet ke EDIT_TRANSLATION_DESIGN.md).

File rieng ``user_edits.db`` canh ``translate_cache.db``: xoa bo nho dich
khong xoa cong sua. Ban sua thang TM / gan khop / Google o moi duong tra
dich; doan da sua khong vao danh sach gui Google, xuat lai / doi dinh
dang / resume deu 0 luot goi. Luu sua = het vang ngay (user chot 17/12).
Lich su giu toan bo theo cuon; sao luu xoay vong 3 ban.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid

from . import config

_PLACEHOLDER_RE = re.compile(r"__\s*(SD(?:F)?)\s*(\d+)\s*__", re.IGNORECASE)


def norm_text(text):
    """Dang chuan hoa phan doan (cung y nghia translator._near_cache_norm,
    viet lai o day de tranh vong import translator <-> user_edits)."""
    t = unicodedata.normalize("NFC", str(text or ""))
    for a, b in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"),
                 ("ﬄ", "ffl"), ("­", ""), ("‐", "-"), ("‑", "-"),
                 ("‒", "-"), ("–", "-"), ("—", "-"), ("‘", "'"),
                 ("’", "'"), ("“", '"'), ("”", '"')):
        t = t.replace(a, b)
    t = _PLACEHOLDER_RE.sub(lambda m: f"__{m.group(1).upper()}{int(m.group(2))}__", t)
    t = re.sub(r"(?<=[A-Za-zÀ-ỹ])-\s+(?=[a-zà-ỹ])", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;:!?%\)\]])", r"\1", t)
    t = re.sub(r"([\(\[])\s+", r"\1", t)
    t = re.sub(r"\s*/\s*", "/", t)
    t = re.sub(r"\s*-\s*", "-", t)
    t = re.sub(r"\s*([′])\s*", r"\1", t)
    t = re.sub(r"(?<=[α-ωΑ-Ω])\s+", "", t)
    t = re.sub(r"\s+(?=[α-ωΑ-Ω])", "", t)
    for _ in range(3):
        t = re.sub(r"(?<=[A-Za-z0-9α-ωΑ-Ω])\s+(?=[A-Za-z0-9](?:\s|[.,;:!?\)\]]|$))", "", t)
    return t

def _lev_le(a, b, limit=2):
    """Khoang cach sua <= limit (chi dung cho doan dai lech phan doan)."""
    if abs(len(a) - len(b)) > limit:
        return False
    if a == b:
        return True
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
            best = min(best, cur[j])
        if best > limit:
            return False
        prev = cur
    return prev[-1] <= limit


def book_id_for_file(path):
    """Dinh danh cuon theo noi dung: kich thuoc + bam dau/cuoi file +
    so trang PDF (neu doc duoc). Doi ten/di chuyen van cung cuon."""
    try:
        size = os.path.getsize(path)
        h = hashlib.sha256()
        h.update(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(262144))
            if size > 524288:
                f.seek(size - 262144)
                h.update(f.read(262144))
        if str(path).lower().endswith(".pdf"):
            try:
                import fitz
                with fitz.open(path) as d:
                    h.update(f"|pages={len(d)}".encode())
            except Exception:
                pass
        return "bk" + h.hexdigest()[:24]
    except Exception:
        return "bk" + hashlib.sha256(str(path or "").encode()).hexdigest()[:24]


def numbers_in(text):
    return re.findall(r"\d+(?:[.,]\d+)?", str(text or ""))


def number_mismatch(orig, edited):
    """Lec so giua ban sua va goc -> chuoi nhac thong tin (khong chan luu)."""
    a, b = numbers_in(orig), numbers_in(edited)
    if a == b:
        return ""
    return f"Số trong bản sửa khác bản gốc: {', '.join(a) or '(không có)'} → {', '.join(b) or '(không có)'}"


REASON_VI = {
    "E-TR-06": "Đã dùng bản dịch gần khớp lệch 1–2 ký tự do phân đoạn khác — đối chiếu bản gốc",
    "E-FIT-01": "Bản dịch không vừa khung",
    "E-NUM-01": "Số/liều trong bản dịch lệch bản gốc",
    "E-PLACE-01": "Ký tự giữ chỗ công thức hỏng",
    "cache_only": "Chưa có bản dịch đã lưu (xuất phần đã dịch) — giữ nguyên gốc",
    "kept": "Giữ nguyên bản gốc, chưa dịch được",
    "near_cache": "Đã dùng bản dịch gần khớp lệch 1–2 ký tự do phân đoạn khác — đối chiếu bản gốc",
    "review": "Cần kiểm tra ký hiệu/thuật ngữ",
    "num": "Số trong bản dịch lệch bản gốc",
    "style": "Kiểu chữ đậm/nghiêng/chỉ số có thể lệch",
    "overlap": "Chữ có thể chồng lấn",
    "ocr_failed": "OCR không đọc chắc đoạn này",
    "lone": "Cụm chữ ngắn đứng riêng (tiêu đề/nhãn) — dịch thiếu ngữ cảnh, cần kiểm tra",
    "term": "Thuật ngữ chuyên ngành có thể bị dịch sai nghĩa — đối chiếu bản gốc",
    "pic_kept": "Chữ trong hình chưa vẽ lại được (giữ hình gốc) — cần xem lại",
    "pic_doubt": "Chữ trong hình nghi ngờ (OCR/bản dịch) — cần xem lại",
    "pic_no_cache": "Chưa có bản đọc đã lưu cho hình này — giữ nguyên gốc, không gọi Lens",
    "kept_sent": "Câu này giữ nguyên bản gốc (chưa dịch)",
    "kept_part": "Một phần đoạn giữ nguyên bản gốc, phần còn lại đã dịch",
    "copy_lost": "Từ giữ nguyên bị máy dịch làm mất chữ so với bản gốc",
    "dup": "Bản dịch có câu bị máy dịch lặp lại",
    "xcol": "Câu vắt qua cột/khối — cần xem lại chỗ ngắt",
    "unread": "Vùng này có chữ mà OCR không đọc được (chưa dịch)",
    "unread_lens": "OCR bỏ sót vùng này, Lens đọc lại riêng (chưa dịch)",
    "figure": "Chữ trong hình giữ nguyên (không dịch để không phá hình)",
    "inv": "Bản dịch có thể thiếu chữ / lệch khung — đối chiếu bản gốc",
    "ocr_tone": "OCR có thể đọc sai dấu thanh / chữ hoa-thường",
    "ocr_low": "OCR không chắc chắn ở vài chữ của dòng này",
    "ocr_num": "OCR không chắc chắn ở số/đơn vị",
    "src_bad": "Chữ gốc có ký tự không giải mã được",
    "src_damaged": "Trang PDF gốc hỏng một phần — có thể thiếu chữ",
    "annot": "Chỗ vàng trong file đã xuất (chưa gắn được vào đoạn lớp chữ)",
    "fit_risk": "Bản dịch dài hơn khung nhiều — có thể không vừa khung",
    "missing_sentence": "Bản dịch ngắn bất thường so với gốc dài — nghi thiếu câu, đối chiếu bản gốc",
    "no_translate": "Đã đánh dấu không cần dịch (giữ nguyên, không tô vàng)",
}

# Phien ban danh muc: doi so nay -> danh muc cu bi coi la cu (stale) va
# dung lai cache-only, khong bao gio dung danh muc thieu lop vang cu.
CATALOG_VERSION = 2

# Co pha ghi -> trang thai danh muc. Moi co deu la cho vang tru khi da sua.
FLAG_STATUS = {
    "E-FIT-01": "not_fit", "fit_risk": "not_fit",
    "E-NUM-01": "number_mismatch", "E-PLACE-01": "number_mismatch",
    "num": "number_mismatch",
    "E-TR-06": "near_match", "near_cache": "near_match",
    "kept": "kept_original", "kept_sent": "kept_original",
    "kept_part": "kept_original", "cache_only": "kept_original",
    "pic_kept": "kept_original", "pic_no_cache": "kept_original",
    "unread": "kept_original", "unread_lens": "kept_original",
    "figure": "kept_original", "src_bad": "kept_original",
}
YELLOW_STATUSES = {"yellow", "kept_original", "near_match", "not_fit",
                   "number_mismatch"}


def status_for_flags(flags, base="translated"):
    """Trang thai tu danh sach co pha ghi (co nang nhat thang)."""
    order = ["not_fit", "kept_original", "number_mismatch", "near_match",
             "yellow"]
    got = {FLAG_STATUS.get(str(f), "yellow") for f in (flags or [])}
    for st in order:
        if st in got:
            return st
    return base


def is_short_label(text, role=""):
    """Nhan ngan (chu hinh/bang dung rieng): <=40 ky tu, <=5 tu, khong
    ket cau. Than bai that khong bao gio ngan vay."""
    t = " ".join(str(text or "").split())
    if role in ("header_footer", "caption", "heading", "table_cell"):
        return False
    return bool(t) and len(t) <= 40 and len(t.split()) <= 5 \
        and not t.endswith((".", "?", "!", ";", ":"))


def hf_pattern_key(text):
    """Khoa mau dau/chan trang: bo so trang (chu so -> #) de nhom cac
    dau trang chi khac so trang/chuong so."""
    return re.sub(r"\d+", "#", norm_text(text).lower())


def apply_hf_digits(edited, orig):
    """Thay cac cum so trong ban sua dau trang bang cum so cua goc trang
    nay (so trang dung tung trang khi ap theo mau)."""
    nums = numbers_in(orig)
    if not nums:
        return edited
    it = iter(nums)
    return re.sub(r"\d+(?:[.,]\d+)?",
                  lambda _m: next(it, _m.group(0)), str(edited or ""),
                  count=len(nums))


def reason_vi(code):
    return REASON_VI.get(str(code or ""), str(code or ""))


class EditStore:
    def __init__(self, db_path=None):
        self.db_path = db_path or os.path.join(config.BASE_DIR, "user_edits.db")
        self._lock = threading.RLock()
        self.conn = None
        self._init()

    def _init(self):
        d = os.path.dirname(self.db_path)
        if d:
            os.makedirs(d, exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS books(
              book_id TEXT PRIMARY KEY, path TEXT, name TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS edits(
              edit_id TEXT PRIMARY KEY, book_id TEXT, scope TEXT,
              orig_text TEXT, orig_norm TEXT, src TEXT, dst TEXT,
              edited_trans TEXT, prev_trans TEXT, reason_code TEXT,
              page INTEGER, seg_id TEXT, role TEXT, bbox TEXT,
              reviewed INTEGER DEFAULT 0, active INTEGER DEFAULT 1, ts REAL);
            CREATE INDEX IF NOT EXISTS idx_edits_book_orig
              ON edits(book_id, orig_text, active);
            CREATE INDEX IF NOT EXISTS idx_edits_book_norm
              ON edits(book_id, orig_norm, active);
            CREATE TABLE IF NOT EXISTS edit_history(
              id INTEGER PRIMARY KEY AUTOINCREMENT, edit_id TEXT, book_id TEXT,
              orig_text TEXT, edited_trans TEXT, prev_trans TEXT,
              action TEXT, meta TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS segment_reviewed(
              book_id TEXT, seg_key TEXT, reviewed INTEGER, ts REAL,
              PRIMARY KEY(book_id, seg_key));
            CREATE TABLE IF NOT EXISTS job_segments(
              book_id TEXT, page INTEGER, seg_id TEXT, role TEXT, bbox TEXT,
              orig TEXT, trans TEXT, status TEXT, reason_code TEXT,
              cache_hash TEXT, ts REAL,
              PRIMARY KEY(book_id, page, seg_id));
            CREATE INDEX IF NOT EXISTS idx_seg_book ON job_segments(book_id, page);
            CREATE TABLE IF NOT EXISTS drafts(
              book_id TEXT, seg_key TEXT, text TEXT, ts REAL,
              PRIMARY KEY(book_id, seg_key));
            CREATE TABLE IF NOT EXISTS catalog_meta(
              book_id TEXT PRIMARY KEY, fingerprint TEXT, version INTEGER,
              source TEXT, extra TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS segment_notes(
              book_id TEXT, seg_key TEXT, note TEXT, ts REAL,
              PRIMARY KEY(book_id, seg_key));
            CREATE TABLE IF NOT EXISTS bookmarks(
              book_id TEXT, seg_key TEXT, page INTEGER, title TEXT, ts REAL,
              PRIMARY KEY(book_id, seg_key));
            CREATE TABLE IF NOT EXISTS editor_state(
              book_id TEXT, key TEXT, value TEXT, ts REAL,
              PRIMARY KEY(book_id, key));
            CREATE TABLE IF NOT EXISTS no_translate(
              book_id TEXT, orig_norm TEXT, orig_text TEXT, ts REAL,
              PRIMARY KEY(book_id, orig_norm));
            CREATE TABLE IF NOT EXISTS chapter_locks(
              book_id TEXT, chapter_key TEXT, title TEXT,
              page_from INTEGER, page_to INTEGER, locked INTEGER, ts REAL,
              PRIMARY KEY(book_id, chapter_key));
            CREATE TABLE IF NOT EXISTS segment_ops(
              op_id TEXT PRIMARY KEY, book_id TEXT, kind TEXT, page INTEGER,
              payload TEXT, edit_ids TEXT, active INTEGER DEFAULT 1, ts REAL);
            CREATE TABLE IF NOT EXISTS shared_glossary(
              specialty TEXT, term TEXT, trans TEXT, ts REAL,
              PRIMARY KEY(specialty, term));
            """
        )
        # Danh muc v2: co pha ghi (flags JSON) + meta (nhom nhan, mau dau
        # trang, ghi chu chu thich vang...) tren tung doan.
        cols = {r[1] for r in conn.execute("PRAGMA table_info(job_segments)")}
        for col in ("flags", "meta"):
            if col not in cols:
                conn.execute(
                    f"ALTER TABLE job_segments ADD COLUMN {col} TEXT DEFAULT ''")
        conn.commit()
        self.conn = conn

    def _ensure(self):
        if self.conn is None:
            self._init()
        return self.conn

    def close(self):
        with self._lock:
            conn, self.conn = self.conn, None
            if conn is not None:
                try:
                    conn.commit()
                except Exception:
                    pass
                conn.close()

    # -- cuon ------------------------------------------------------------
    def register_book(self, book_id, path):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO books VALUES (?,?,?,?) ON CONFLICT(book_id) "
                "DO UPDATE SET path=excluded.path, name=excluded.name, ts=excluded.ts",
                (book_id, str(path or ""), os.path.basename(str(path or "")), time.time()))
            conn.commit()
        return book_id

    # -- ban sua ---------------------------------------------------------
    def save_edit(self, book_id, orig_text, edited_trans, scope="identical",
                  src="auto", dst="vi", prev_trans="", reason_code="",
                  page=None, seg_id="", role="", bbox=None):
        """Luu ban sua. scope: occurrence / identical / book.
        Ban cu cung khoa bi tat (active=0) + ghi lich su, khong mat."""
        orig_text = str(orig_text or "")
        if page is not None and self.page_locked(book_id, page):
            raise ValueError(
                "Chương chứa trang này đã khoá soát xong — mở khoá "
                "chương trước khi sửa tiếp.")
        edit_id = uuid.uuid4().hex
        now = time.time()
        with self._lock:
            conn = self._ensure()
            old = conn.execute(
                "SELECT edit_id, edited_trans, orig_text FROM edits WHERE book_id=? AND scope=? "
                "AND orig_text=? AND dst=? AND active=1 AND "
                "(scope!='occurrence' OR (page IS ? AND seg_id=?))",
                (book_id, scope, orig_text, dst, page, seg_id or "")).fetchall()
            if scope == "header_pattern":
                # Mau dau trang: ban cu cung mau (chi khac so trang) bi thay.
                key = hf_pattern_key(orig_text)
                old = [r for r in conn.execute(
                    "SELECT edit_id, edited_trans, orig_text FROM edits "
                    "WHERE book_id=? AND scope='header_pattern' AND dst=? "
                    "AND active=1", (book_id, dst)).fetchall()
                    if hf_pattern_key(r["orig_text"]) == key]
            for r in old:
                conn.execute("UPDATE edits SET active=0 WHERE edit_id=?", (r["edit_id"],))
                conn.execute(
                    "INSERT INTO edit_history(edit_id,book_id,orig_text,edited_trans,"
                    "prev_trans,action,meta,ts) VALUES (?,?,?,?,?,?,?,?)",
                    (r["edit_id"], book_id, orig_text, r["edited_trans"],
                     prev_trans, "supersede", "", now))
            conn.execute(
                "INSERT INTO edits VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,1,?)",
                (edit_id, book_id, scope, orig_text, norm_text(orig_text), src, dst,
                 str(edited_trans if edited_trans is not None else ""), prev_trans,
                 reason_code or "", page, seg_id or "", role or "",
                 json.dumps(bbox) if bbox else "", now))
            conn.execute(
                "INSERT INTO edit_history(edit_id,book_id,orig_text,edited_trans,"
                "prev_trans,action,meta,ts) VALUES (?,?,?,?,?,?,?,?)",
                (edit_id, book_id, orig_text, str(edited_trans or ""), prev_trans,
                 "save", json.dumps({"scope": scope, "page": page, "seg_id": seg_id}),
                 now))
            conn.commit()
        self._mark_dirty_pages(book_id, self._pages_for_edit(
            book_id, scope, orig_text, page))
        return edit_id

    # -- trang can xuat lai (ke ca sau hoan tac) ---------------------------
    def _pages_for_edit(self, book_id, scope, orig_text, page):
        """Trang bi anh huong boi 1 ban sua (occurrence/identical/mau
        dau trang) theo danh muc hien co."""
        if scope == "occurrence" and page:
            return [int(page)]
        pages = set()
        if page:
            pages.add(int(page))
        norm = norm_text(orig_text)
        with self._lock:
            rows = self._ensure().execute(
                "SELECT page, orig, role FROM job_segments "
                "WHERE book_id=?", (book_id,)).fetchall()
        for seg in ({"page": r[0], "orig": r[1], "role": r[2]}
                    for r in rows):
            if scope == "header_pattern":
                if seg.get("role") == "header_footer" and \
                        hf_pattern_key(seg["orig"]) == \
                        hf_pattern_key(orig_text):
                    pages.add(int(seg["page"]))
            elif seg["orig"] == orig_text or \
                    norm_text(seg["orig"]) == norm:
                pages.add(int(seg["page"]))
        return sorted(pages)

    def dirty_pages(self, book_id):
        """Trang da sua/hoan tac tu lan xuat cuoi: xuat lai phai dung
        lai cac trang nay du ban sua da bi hoan tac (A2: truoc day
        undo lam trang roi khoi edited_pages nen file xuat lai giu
        nguyen ban sua cu)."""
        return sorted({int(p) for p in
                       (self.editor_state(book_id, "dirty_pages", [])
                        or []) if int(p) >= 1})

    def _mark_dirty_pages(self, book_id, pages):
        pages = [int(p) for p in (pages or []) if int(p) >= 1]
        if not pages:
            return
        cur = set(self.dirty_pages(book_id)) | set(pages)
        self.set_editor_state(book_id, "dirty_pages", sorted(cur))

    def clear_dirty_pages(self, book_id, pages=None):
        if pages is None:
            self.set_editor_state(book_id, "dirty_pages", [])
            return
        drop = {int(p) for p in pages}
        self.set_editor_state(
            book_id, "dirty_pages",
            [p for p in self.dirty_pages(book_id) if p not in drop])

    def reexport_pages(self, book_id):
        """Trang xuat lai can dung: dang co sua + da hoan tac chua xuat."""
        return sorted(set(self.edited_pages(book_id))
                      | set(self.dirty_pages(book_id)))

    # -- khong can dich (ten rieng/cong thuc/ma) ----------------------------
    def mark_no_translate(self, book_id, orig_text):
        """Danh dau doan khong can dich: ap moi cho giong het toan
        sach, khong gui Google, xuat giu nguyen khong vang, dem rieng.
        Giao dien lane dich: list_no_translate()/is_no_translate()/
        no_translate_norms() o day + Translator.no_translate_texts()."""
        orig_text = str(orig_text or "")
        if not orig_text.strip():
            return False
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO no_translate VALUES (?,?,?,?) "
                "ON CONFLICT(book_id,orig_norm) DO UPDATE SET "
                "orig_text=excluded.orig_text, ts=excluded.ts",
                (book_id, norm_text(orig_text), orig_text, time.time()))
            conn.commit()
        self._mark_dirty_pages(
            book_id, self._pages_for_edit(book_id, "identical",
                                          orig_text, None))
        return True

    def unmark_no_translate(self, book_id, orig_text):
        with self._lock:
            conn = self._ensure()
            cur = conn.execute(
                "DELETE FROM no_translate WHERE book_id=? AND "
                "(orig_norm=? OR orig_text=?)",
                (book_id, norm_text(orig_text), str(orig_text or "")))
            conn.commit()
            gone = cur.rowcount > 0
        if gone:
            self._mark_dirty_pages(
                book_id, self._pages_for_edit(book_id, "identical",
                                              orig_text, None))
        return gone

    def list_no_translate(self, book_id):
        """Danh sach chu goc khong can dich cua cuon (lane dich loai
        khoi danh sach gui Google)."""
        with self._lock:
            rows = self._ensure().execute(
                "SELECT orig_text FROM no_translate WHERE book_id=? "
                "ORDER BY orig_text", (book_id,)).fetchall()
        return [r[0] for r in rows]

    def no_translate_norms(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT orig_norm FROM no_translate WHERE book_id=?",
                (book_id,)).fetchall()
        return {r[0] for r in rows}

    def is_no_translate(self, book_id, orig_text):
        if not book_id or not str(orig_text or "").strip():
            return False
        with self._lock:
            row = self._ensure().execute(
                "SELECT 1 FROM no_translate WHERE book_id=? AND "
                "orig_norm=?", (book_id, norm_text(orig_text))).fetchone()
        return row is not None

    def no_translate_count(self, segments):
        return sum(1 for s in segments or []
                   if s.get("status") == "no_translate")

    # -- khoa chuong da soát xong -------------------------------------------
    def set_chapter_lock(self, book_id, title, page_from, page_to,
                         locked=True):
        key = f"{int(page_from)}-{int(page_to)}"
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO chapter_locks VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(book_id,chapter_key) DO UPDATE SET "
                "title=excluded.title, locked=excluded.locked, "
                "ts=excluded.ts",
                (book_id, key, str(title or ""), int(page_from),
                 int(page_to), 1 if locked else 0, time.time()))
            conn.commit()
        return key

    def chapter_locks(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT * FROM chapter_locks WHERE book_id=? AND "
                "locked=1", (book_id,)).fetchall()
        return {r["chapter_key"]: dict(r) for r in rows}

    def page_locked(self, book_id, page):
        try:
            page = int(page)
        except (TypeError, ValueError):
            return False
        return any(int(r["page_from"]) <= page <= int(r["page_to"])
                   for r in self.chapter_locks(book_id).values())

    def lookup(self, book_id, orig_text, dst="vi", page=None, seg_id=None):
        """Ban sua thang moi thu. Uu tien: occurrence dung cho > identical/book
        khop het > occurrence chuan hoa > identical/book chuan hoa.
        Tra dict hoac None. edited_trans rong = user co y de trong."""
        if not book_id or not str(orig_text or "").strip():
            return None
        orig_text = str(orig_text)
        norm = norm_text(orig_text)
        with self._lock:
            rows = self._ensure().execute(
                "SELECT * FROM edits WHERE book_id=? AND dst=? AND active=1 "
                "AND (orig_text=? OR orig_norm=?)",
                (book_id, dst, orig_text, norm)).fetchall()
        if not rows and len(norm) >= 120:
            # Phan doan lech 1-2 ky tu (thieu dau cham, gach noi...): ban
            # sua van thang gan khop, khong vang lai.
            with self._lock:
                cand = self._ensure().execute(
                    "SELECT * FROM edits WHERE book_id=? AND dst=? AND active=1 "
                    "AND ABS(LENGTH(orig_norm)-?)<=2",
                    (book_id, dst, len(norm))).fetchall()
            rows = [r for r in cand if _lev_le(r["orig_norm"], norm, 2)]
        if not rows and len(norm) >= 20:
            # GATE 17/12 (Roitt trang 82): danh muc la KHOI chu (tieu de +
            # than gop mot khoi) con pha ghi tach tieu de/than thanh don vi
            # rieng -> ban sua ca khoi khong bao gio duoc tra nguyen khoi,
            # sua tay bien mat khoi file xuat. Don vi con nam trong khoi da
            # sua van phai nhan ban sua: danh dau containment + ti le de
            # Translator dat ban sua vao don vi chinh (>=40% khoi), don vi
            # phu (tieu de/nhan) de trong, khong lap ban sua nhieu lan.
            with self._lock:
                cand = self._ensure().execute(
                    "SELECT * FROM edits WHERE book_id=? AND dst=? "
                    "AND active=1 AND LENGTH(orig_norm)>=80",
                    (book_id, dst)).fetchall()
            contained = []
            for r in cand:
                if norm not in (r["orig_norm"] or ""):
                    continue
                if r["scope"] == "occurrence" and not (
                        (seg_id and r["seg_id"] == seg_id)
                        or (page is not None and r["page"] == page)):
                    continue  # sua mot cho: chi dung trang do
                contained.append(r)
            if contained:
                contained.sort(key=lambda r: (len(r["orig_norm"] or ""),
                                              -float(r["ts"] or 0)))
                r = dict(contained[0])
                r["norm_match"] = True
                r["containment"] = True
                r["containment_fraction"] = (
                    len(norm) / max(1, len(r["orig_norm"] or "")))
                return r
            # Chieu nguoc (1.6.8.7 MAJOR-2): don vi pha ghi GOP ca doan
            # da sua + phan ke (tieu de/than) -> ban sua nam trong don
            # vi. Ti le >=40% thi Translator dung ban sua cho ca don vi,
            # nho hon thi dich thuong (khong nuot phan ke, khong mat
            # ban dich da co).
            reverse = []
            for r in cand:
                enorm = r["orig_norm"] or ""
                if enorm not in norm:
                    continue
                if r["scope"] == "occurrence" and not (
                        (seg_id and r["seg_id"] == seg_id)
                        or (page is not None and r["page"] == page)):
                    continue
                reverse.append(r)
            if reverse:
                reverse.sort(key=lambda r: (-len(r["orig_norm"] or ""),
                                            -float(r["ts"] or 0)))
                r = dict(reverse[0])
                r["norm_match"] = True
                r["containment"] = True
                r["reverse_containment"] = True
                r["containment_fraction"] = (
                    len(r["orig_norm"] or "") / max(1, len(norm)))
                return r
            rows = []  # roi xuong mau dau trang o duoi
        if not rows:
            rows = []

        def rank(r):
            exact = r["orig_text"] == orig_text
            occ = r["scope"] == "occurrence"
            here = occ and ((seg_id and r["seg_id"] == seg_id)
                            or (page is not None and r["page"] == page))
            if occ and not here:
                return None  # sua mot cho khong ap sang cho khac
            if occ and exact:
                return 0
            if not occ and exact:
                return 1
            if occ:
                return 2
            return 3

        scored = [(rank(r), -float(r["ts"] or 0), r) for r in rows]
        scored = [s for s in scored if s[0] is not None]
        if not scored:
            # Mau dau/chan trang: chi khac so trang/chuong so van ap,
            # so trong ban sua duoc thay bang so cua trang nay.
            with self._lock:
                cand = self._ensure().execute(
                    "SELECT * FROM edits WHERE book_id=? AND dst=? "
                    "AND active=1 AND scope='header_pattern'",
                    (book_id, dst)).fetchall()
            key = hf_pattern_key(orig_text)
            for r in cand:
                if hf_pattern_key(r["orig_text"]) == key:
                    hit = dict(r)
                    hit["edited_trans"] = apply_hf_digits(
                        r["edited_trans"], orig_text)
                    hit["norm_match"] = True
                    hit["header_pattern"] = True
                    return hit
            return None
        scored.sort(key=lambda s: (s[0], s[1]))
        r = dict(scored[0][2])
        r["norm_match"] = r["orig_text"] != orig_text
        return r

    def has_edit_for_text(self, book_id, orig_text):
        """Co ban sua active nao cho dung chu goc nay khong (ke ca
        occurrence): dung de loai khoi danh sach gui Google khi chua
        biet trang/doan (prefetch), tranh gui lai doan da sua."""
        if not book_id or not str(orig_text or "").strip():
            return False
        with self._lock:
            row = self._ensure().execute(
                "SELECT 1 FROM edits WHERE book_id=? AND active=1 AND "
                "(orig_text=? OR orig_norm=?) LIMIT 1",
                (book_id, str(orig_text), norm_text(orig_text))).fetchone()
        return row is not None

    def list_edits(self, book_id, active_only=True):
        q = "SELECT * FROM edits WHERE book_id=?"
        if active_only:
            q += " AND active=1"
        q += " ORDER BY page, ts"
        with self._lock:
            return [dict(r) for r in self._ensure().execute(q, (book_id,)).fetchall()]

    def edited_pages(self, book_id):
        """Trang (1-based) co sua occurrence; sua identical/book -> moi trang
        co doan goc do trong danh muc."""
        pages = set()
        edits = self.list_edits(book_id)
        segs = self.list_segments(book_id)
        for e in edits:
            if e["scope"] == "occurrence" and e["page"]:
                pages.add(int(e["page"]))
            elif e["scope"] == "header_pattern":
                key = hf_pattern_key(e["orig_text"])
                for s in segs:
                    if s.get("role") == "header_footer" and \
                            hf_pattern_key(s["orig"]) == key:
                        pages.add(int(s["page"]))
            else:
                for s in segs:
                    if s["orig"] == e["orig_text"] or norm_text(s["orig"]) == e["orig_norm"]:
                        pages.add(int(s["page"]))
        return sorted(pages)

    def delete_edit(self, edit_id):
        with self._lock:
            conn = self._ensure()
            row = conn.execute("SELECT * FROM edits WHERE edit_id=?", (edit_id,)).fetchone()
            if not row:
                return False
            conn.execute("UPDATE edits SET active=0 WHERE edit_id=?", (edit_id,))
            conn.execute(
                "INSERT INTO edit_history(edit_id,book_id,orig_text,edited_trans,"
                "prev_trans,action,meta,ts) VALUES (?,?,?,?,?,?,?,?)",
                (edit_id, row["book_id"], row["orig_text"], row["edited_trans"],
                 row["prev_trans"], "delete", "", time.time()))
            conn.commit()
            book_id, scope = row["book_id"], row["scope"]
            orig_text, page = row["orig_text"], row["page"]
        # A2: hoan tac/xoa sua van phai dung lai trang khi xuat lai,
        # ke ca trang khong con ban sua active nao.
        self._mark_dirty_pages(book_id, self._pages_for_edit(
            book_id, scope, orig_text, page))
        return True

    def history(self, book_id, orig_text=None, limit=200):
        q = "SELECT * FROM edit_history WHERE book_id=?"
        args = [book_id]
        if orig_text is not None:
            q += " AND orig_text=?"
            args.append(orig_text)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(int(limit))
        with self._lock:
            return [dict(r) for r in self._ensure().execute(q, args).fetchall()]

    def restore_history(self, history_id):
        """Khoi phuc ban sua tu lich su (tao ban sua active moi)."""
        with self._lock:
            row = self._ensure().execute(
                "SELECT * FROM edit_history WHERE id=?", (history_id,)).fetchone()
        if not row:
            return None
        meta = {}
        try:
            meta = json.loads(row["meta"] or "{}")
        except Exception:
            pass
        return self.save_edit(
            row["book_id"], row["orig_text"], row["edited_trans"],
            scope=meta.get("scope") or "identical", prev_trans=row["prev_trans"] or "",
            page=meta.get("page"), seg_id=meta.get("seg_id") or "")

    def undo_last(self, book_id, orig_text=None):
        """Hoan tac lan sua gan nhat (tat ban active, lich su con nguyen)."""
        edits = [e for e in self.list_edits(book_id)
                 if orig_text is None or e["orig_text"] == orig_text]
        if not edits:
            return False
        edits.sort(key=lambda e: float(e["ts"] or 0))
        return self.delete_edit(edits[-1]["edit_id"])

    def backup_rotate(self, keep=3):
        """Sao luu xoay vong user_edits.db.bak1..bakN truoc sua hang loat."""
        with self._lock:
            if self.conn is not None:
                self.conn.commit()
            if not os.path.exists(self.db_path):
                return None
            for i in range(keep, 1, -1):
                src = f"{self.db_path}.bak{i - 1}"
                if os.path.exists(src):
                    shutil.copyfile(src, f"{self.db_path}.bak{i}")
            shutil.copyfile(self.db_path, f"{self.db_path}.bak1")
            return f"{self.db_path}.bak1"

    def export_json(self, book_id, path):
        data = {"book_id": book_id, "edits": self.list_edits(book_id, active_only=False),
                "history": self.history(book_id, limit=100000)}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        return path

    def import_json(self, path, book_id=None):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        n = 0
        self.backup_rotate()
        for e in data.get("edits") or []:
            if not e.get("active", 1):
                continue
            self.save_edit(book_id or e["book_id"], e["orig_text"], e["edited_trans"],
                           scope=e.get("scope") or "identical", src=e.get("src") or "auto",
                           dst=e.get("dst") or "vi", prev_trans=e.get("prev_trans") or "",
                           reason_code=e.get("reason_code") or "", page=e.get("page"),
                           seg_id=e.get("seg_id") or "", role=e.get("role") or "")
            n += 1
        return n

    # -- da soat / nhap ----------------------------------------------------
    def mark_reviewed(self, book_id, seg_key, reviewed=True):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO segment_reviewed VALUES (?,?,?,?) ON CONFLICT(book_id,seg_key) "
                "DO UPDATE SET reviewed=excluded.reviewed, ts=excluded.ts",
                (book_id, str(seg_key), 1 if reviewed else 0, time.time()))
            conn.commit()

    def reviewed_keys(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT seg_key FROM segment_reviewed WHERE book_id=? AND reviewed=1",
                (book_id,)).fetchall()
        return {r[0] for r in rows}

    def save_draft(self, book_id, seg_key, text):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO drafts VALUES (?,?,?,?) ON CONFLICT(book_id,seg_key) "
                "DO UPDATE SET text=excluded.text, ts=excluded.ts",
                (book_id, str(seg_key), str(text or ""), time.time()))
            conn.commit()

    def get_draft(self, book_id, seg_key):
        with self._lock:
            row = self._ensure().execute(
                "SELECT text FROM drafts WHERE book_id=? AND seg_key=?",
                (book_id, str(seg_key))).fetchone()
        return row[0] if row else None

    def clear_draft(self, book_id, seg_key):
        with self._lock:
            conn = self._ensure()
            conn.execute("DELETE FROM drafts WHERE book_id=? AND seg_key=?",
                         (book_id, str(seg_key)))
            conn.commit()

    # -- danh muc doan -----------------------------------------------------
    def replace_segments(self, book_id, rows, fingerprint=None, source=""):
        with self._lock:
            conn = self._ensure()
            conn.execute("DELETE FROM job_segments WHERE book_id=?", (book_id,))
            conn.commit()
        n = self.upsert_segments(book_id, rows)
        if fingerprint is not None:
            self.set_catalog_meta(book_id, fingerprint, source)
        return n

    def delete_segment_pages(self, book_id, pages):
        with self._lock:
            conn = self._ensure()
            for pg in pages or []:
                conn.execute(
                    "DELETE FROM job_segments WHERE book_id=? AND page=?",
                    (book_id, int(pg)))
            conn.commit()

    def upsert_segments(self, book_id, rows):
        now = time.time()
        vals = []
        for r in rows or []:
            flags = r.get("flags") or (
                [r["reason_code"]] if r.get("reason_code") else [])
            vals.append((book_id, int(r.get("page") or 1),
                         str(r.get("seg_id") or ""),
                         str(r.get("role") or "body"),
                         json.dumps(r.get("bbox")) if r.get("bbox") else "",
                         str(r.get("orig") or ""), str(r.get("trans") or ""),
                         str(r.get("status") or ""),
                         str(r.get("reason_code") or ""),
                         str(r.get("cache_hash") or ""), now,
                         json.dumps(list(flags), ensure_ascii=False),
                         json.dumps(r.get("meta") or {}, ensure_ascii=False)))
        with self._lock:
            conn = self._ensure()
            conn.executemany(
                "INSERT INTO job_segments(book_id,page,seg_id,role,bbox,orig,"
                "trans,status,reason_code,cache_hash,ts,flags,meta) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(book_id,page,seg_id) DO UPDATE SET role=excluded.role,"
                "bbox=excluded.bbox, orig=excluded.orig, trans=excluded.trans,"
                "status=excluded.status, reason_code=excluded.reason_code,"
                "cache_hash=excluded.cache_hash, ts=excluded.ts,"
                "flags=excluded.flags, meta=excluded.meta", vals)
            conn.commit()
        return len(vals)

    # -- sieu du lieu danh muc / trang thai trinh sua ----------------------
    def set_catalog_meta(self, book_id, fingerprint, source="", extra=None):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO catalog_meta VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(book_id) DO UPDATE SET "
                "fingerprint=excluded.fingerprint, version=excluded.version,"
                "source=excluded.source, extra=excluded.extra, ts=excluded.ts",
                (book_id, str(fingerprint or ""), CATALOG_VERSION,
                 str(source or ""),
                 json.dumps(extra or {}, ensure_ascii=False), time.time()))
            conn.commit()

    def catalog_meta(self, book_id):
        with self._lock:
            row = self._ensure().execute(
                "SELECT * FROM catalog_meta WHERE book_id=?",
                (book_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["extra"] = json.loads(d.get("extra") or "{}")
        except Exception:
            d["extra"] = {}
        return d

    def catalog_stale(self, book_id, fingerprint):
        """True khi chua co danh muc, danh muc phien ban cu, hoac dau van
        tay (file/cai dat/file xuat) da doi -> phai dung lai cache-only."""
        meta = self.catalog_meta(book_id)
        if not meta or int(meta.get("version") or 0) != CATALOG_VERSION:
            return True
        if fingerprint and meta.get("fingerprint") != fingerprint:
            return True
        with self._lock:
            n = self._ensure().execute(
                "SELECT COUNT(*) FROM job_segments WHERE book_id=?",
                (book_id,)).fetchone()[0]
        return not n

    def set_note(self, book_id, seg_key, note):
        with self._lock:
            conn = self._ensure()
            if str(note or "").strip():
                conn.execute(
                    "INSERT INTO segment_notes VALUES (?,?,?,?) "
                    "ON CONFLICT(book_id,seg_key) DO UPDATE SET "
                    "note=excluded.note, ts=excluded.ts",
                    (book_id, str(seg_key), str(note), time.time()))
            else:
                conn.execute(
                    "DELETE FROM segment_notes WHERE book_id=? AND seg_key=?",
                    (book_id, str(seg_key)))
            conn.commit()

    def notes(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT seg_key, note FROM segment_notes WHERE book_id=?",
                (book_id,)).fetchall()
        return {r[0]: r[1] for r in rows}

    def set_bookmark(self, book_id, seg_key, page, title="", on=True):
        with self._lock:
            conn = self._ensure()
            if on:
                conn.execute(
                    "INSERT INTO bookmarks VALUES (?,?,?,?,?) "
                    "ON CONFLICT(book_id,seg_key) DO UPDATE SET "
                    "page=excluded.page, title=excluded.title, ts=excluded.ts",
                    (book_id, str(seg_key), int(page or 1), str(title or ""),
                     time.time()))
            else:
                conn.execute(
                    "DELETE FROM bookmarks WHERE book_id=? AND seg_key=?",
                    (book_id, str(seg_key)))
            conn.commit()

    def bookmarks(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT * FROM bookmarks WHERE book_id=? ORDER BY page, ts",
                (book_id,)).fetchall()
        return [dict(r) for r in rows]

    def set_editor_state(self, book_id, key, value):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO editor_state VALUES (?,?,?,?) "
                "ON CONFLICT(book_id,key) DO UPDATE SET value=excluded.value,"
                "ts=excluded.ts",
                (book_id, str(key), json.dumps(value, ensure_ascii=False),
                 time.time()))
            conn.commit()

    def editor_state(self, book_id, key, default=None):
        with self._lock:
            row = self._ensure().execute(
                "SELECT value FROM editor_state WHERE book_id=? AND key=?",
                (book_id, str(key))).fetchone()
        if not row:
            return default
        try:
            return json.loads(row[0])
        except Exception:
            return default

    # -- tu dien dung chung cung chuyen nganh (theo lua chon) --------------
    def share_glossary(self, specialty, terms):
        n = 0
        with self._lock:
            conn = self._ensure()
            for term, trans in (terms or {}).items():
                if str(term).strip() and str(trans).strip():
                    conn.execute(
                        "INSERT INTO shared_glossary VALUES (?,?,?,?) "
                        "ON CONFLICT(specialty,term) DO UPDATE SET "
                        "trans=excluded.trans, ts=excluded.ts",
                        (str(specialty or "general"), str(term).strip(),
                         str(trans).strip(), time.time()))
                    n += 1
            conn.commit()
        return n

    def shared_glossary(self, specialty):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT term, trans FROM shared_glossary WHERE specialty=? "
                "ORDER BY term", (str(specialty or "general"),)).fetchall()
        return {r[0]: r[1] for r in rows}

    def list_segments(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT * FROM job_segments WHERE book_id=? ORDER BY page, seg_id",
                (book_id,)).fetchall()
        out = []
        reviewed = self.reviewed_keys(book_id)
        notes = self.notes(book_id)
        marks = {b["seg_key"] for b in self.bookmarks(book_id)}
        edits = self.list_edits(book_id)
        attached = set()
        by_exact, by_norm, by_hf = {}, {}, {}
        for e in edits:
            if e["scope"] == "occurrence":
                by_exact.setdefault(
                    (e["orig_text"], e["page"], e["seg_id"]), e)
                by_norm.setdefault((e["orig_norm"], e["page"]), e)
            elif e["scope"] == "header_pattern":
                by_hf[hf_pattern_key(e["orig_text"])] = e
            else:
                by_exact.setdefault((e["orig_text"], None, None), e)
                by_norm.setdefault((e["orig_norm"], None), e)
        for r in rows:
            d = dict(r)
            for col, default in (("bbox", None), ("flags", []), ("meta", {})):
                try:
                    d[col] = json.loads(d[col]) if d.get(col) else default
                except Exception:
                    d[col] = default
            d["seg_key"] = f"{d['page']}:{d['seg_id']}"
            d["reviewed"] = d["seg_key"] in reviewed
            d["note"] = notes.get(d["seg_key"], "")
            d["bookmarked"] = d["seg_key"] in marks
            d["is_label"] = bool((d.get("meta") or {}).get("label")) or \
                is_short_label(d["orig"], d.get("role") or "")
            hit = (by_exact.get((d["orig"], d["page"], d["seg_id"]))
                   or by_exact.get((d["orig"], d["page"], None))
                   or by_exact.get((d["orig"], None, None))
                   or by_norm.get((norm_text(d["orig"]), d["page"]))
                   or by_norm.get((norm_text(d["orig"]), None)))
            # occurrence dung trang nhung khac seg_id van ap (cung luat
            # lookup: page khop la du) - kiem tra bo sung khi chua co hit
            if hit is None:
                for (orig, pg, _sg), e in by_exact.items():
                    if pg == d["page"] and orig == d["orig"]:
                        hit = e
                        break
            d["edited"] = bool(hit)
            if hit:
                d["trans"] = hit["edited_trans"]
                d["status"] = "edited"
                d["reason_code"] = ""
                d["flags"] = []
                attached.add(hit["edit_id"])
            elif d.get("role") == "header_footer" and \
                    hf_pattern_key(d["orig"]) in by_hf:
                e = by_hf[hf_pattern_key(d["orig"])]
                d["edited"] = True
                d["trans"] = apply_hf_digits(e["edited_trans"], d["orig"])
                d["status"] = "edited"
                d["reason_code"] = ""
                d["flags"] = []
                attached.add(e["edit_id"])
            out.append(d)
        # 1.6.8.7 MAJOR-2: so pha ghi phan doan khac danh muc (khoi gop
        # nhieu gach dau dong -> tung gach rieng) lam ban sua mo coi:
        # edited 6->3 du ban sua con active. Ban sua chua gan duoc vao
        # doan nao thi gan vao doan chong van ban nhat (chua nhau theo
        # dang chuan hoa, occurrence dung trang) - chi 1 doan, khong
        # nhan edited ra moi don vi con.
        for e in edits:
            if e["edit_id"] in attached or e["scope"] == "header_pattern":
                continue
            enorm = e["orig_norm"] or ""
            if len(enorm) < 20:
                continue
            best, best_score = None, 0.0
            for d in out:
                if e["scope"] == "occurrence" and e["page"] is not None \
                        and int(e["page"]) != int(d["page"]):
                    continue
                dnorm = norm_text(d["orig"])
                if len(dnorm) < 20:
                    continue
                if dnorm in enorm or enorm in dnorm:
                    score = min(len(dnorm), len(enorm)) / \
                        max(len(dnorm), len(enorm))
                    if score > best_score:
                        best, best_score = d, score
            if best is not None and not best.get("edited"):
                best["edited"] = True
                best["trans"] = e["edited_trans"]
                best["status"] = "edited"
                best["reason_code"] = ""
                best["flags"] = []
                attached.add(e["edit_id"])
        # Khong can dich: giu nguyen, khong vang, dem rieng (thang ca
        # co vang cu; ban sua tay van thang neu user da sua).
        no_tr = self.no_translate_norms(book_id)
        if no_tr:
            for d in out:
                if not d.get("edited") and norm_text(d["orig"]) in no_tr:
                    d["trans"] = d["orig"]
                    d["status"] = "no_translate"
                    d["reason_code"] = "no_translate"
                    d["flags"] = []
                    d["no_translate"] = True
        # Nghi thieu cau (R3-3): chi gan co vang + vao danh sach soát.
        from .edit_review import missing_sentence as _missing
        for d in out:
            if d.get("edited") or d.get("status") == "no_translate":
                continue
            if _missing(d["orig"], d["trans"]) and \
                    "missing_sentence" not in (d.get("flags") or []):
                d["flags"] = list(d.get("flags") or []) + \
                    ["missing_sentence"]
                if d.get("status") == "translated":
                    d["status"] = "yellow"
                    d["reason_code"] = "missing_sentence"
        out = self._apply_segment_ops(book_id, out)
        return out

    # -- gop / tach / doi thu tu khoi --------------------------------------
    def _segment_ops(self, book_id):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT * FROM segment_ops WHERE book_id=? AND active=1 "
                "ORDER BY ts", (book_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d["payload"] or "{}")
            except Exception:
                d["payload"] = {}
            try:
                d["edit_ids"] = json.loads(d["edit_ids"] or "[]")
            except Exception:
                d["edit_ids"] = []
            out.append(d)
        return out

    def _apply_segment_ops(self, book_id, segments):
        """Ap thao tac gop/tach/doi thu tu len danh muc hien thi.
        Ban dich xuat file di qua ban sua occurrence kem theo (xem
        merge/split/reorder) nen thu tu/noi dung moi ra dung file."""
        ops = self._segment_ops(book_id)
        if not ops:
            return segments
        segs = list(segments)
        for op in ops:
            pay = op["payload"]
            if op["kind"] == "merge":
                keys = pay.get("seg_keys") or []
                members = [x for x in segs if x["seg_key"] in keys]
                if len(members) < 2:
                    continue
                members.sort(key=lambda x: keys.index(x["seg_key"]))
                head = dict(members[0])
                head["orig"] = pay.get("orig") or " ".join(
                    x["orig"] for x in members)
                head["trans"] = pay.get("trans") or head["trans"]
                head["status"] = "edited"
                head["edited"] = True
                head["flags"] = []
                head["reason_code"] = ""
                boxes = [x["bbox"] for x in members if x.get("bbox")]
                if boxes:
                    head["bbox"] = [min(b[0] for b in boxes),
                                    min(b[1] for b in boxes),
                                    max(b[2] for b in boxes),
                                    max(b[3] for b in boxes)]
                head.setdefault("meta", {})["merged_from"] = keys
                pos = min(segs.index(x) for x in members)
                segs = [x for x in segs if x["seg_key"] not in keys]
                segs.insert(pos, head)
            elif op["kind"] == "split":
                key = pay.get("seg_key")
                idx = next((i for i, x in enumerate(segs)
                            if x["seg_key"] == key), None)
                if idx is None:
                    continue
                base = segs[idx]
                parts = []
                for j, part in enumerate(pay.get("parts") or []):
                    row = dict(base)
                    row["seg_id"] = f"{base['seg_id']}-part{j + 1}"
                    row["seg_key"] = f"{base['page']}:{row['seg_id']}"
                    row["orig"] = part.get("orig") or ""
                    row["trans"] = part.get("trans") or ""
                    row["status"] = "edited"
                    row["edited"] = True
                    row["flags"] = []
                    row["reason_code"] = ""
                    parts.append(row)
                if parts:
                    segs = segs[:idx] + parts + segs[idx + 1:]
            elif op["kind"] == "reorder":
                ka, kb = pay.get("seg_key_a"), pay.get("seg_key_b")
                ia = next((i for i, x in enumerate(segs)
                           if x["seg_key"] == ka), None)
                ib = next((i for i, x in enumerate(segs)
                           if x["seg_key"] == kb), None)
                if ia is not None and ib is not None:
                    segs[ia], segs[ib] = segs[ib], segs[ia]
        return segs

    def _save_segment_op(self, book_id, kind, page, payload, edit_ids):
        op_id = uuid.uuid4().hex
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO segment_ops VALUES (?,?,?,?,?,?,1,?)",
                (op_id, book_id, kind, int(page or 1),
                 json.dumps(payload, ensure_ascii=False),
                 json.dumps(edit_ids), time.time()))
            conn.commit()
        self._mark_dirty_pages(book_id, [page])
        return op_id

    def merge_segments(self, book_id, seg_keys, merged_trans=None):
        """Gop cac doan bi tach sai (cung trang) thanh 1 doan. Ban
        dich gop luu thanh sua occurrence o doan dau (khung hop),
        cac doan con lai sua thanh rong de file khong lap chu.
        Hoan tac bang undo_segment_op."""
        segs = {x["seg_key"]: x for x in self.list_segments(book_id)}
        members = [segs[k] for k in seg_keys if k in segs]
        if len(members) < 2:
            raise ValueError("Cần chọn ít nhất 2 đoạn để gộp.")
        if len({int(x["page"]) for x in members}) != 1:
            raise ValueError("Chỉ gộp được các đoạn trên cùng một trang.")
        page = int(members[0]["page"])
        if self.page_locked(book_id, page):
            raise ValueError("Chương chứa trang này đã khoá soát xong.")
        orig = " ".join(" ".join(x["orig"].split()) for x in members)
        trans = merged_trans if merged_trans is not None else " ".join(
            " ".join(str(x["trans"] or "").split()) for x in members
            if str(x["trans"] or "").strip())
        boxes = [x["bbox"] for x in members if x.get("bbox")]
        bbox = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)] \
            if boxes else None
        edit_ids = [self.save_edit(
            book_id, members[0]["orig"], trans, scope="occurrence",
            prev_trans=members[0]["trans"], page=page,
            seg_id=members[0]["seg_id"], role=members[0].get("role") or "",
            bbox=bbox)]
        for x in members[1:]:
            edit_ids.append(self.save_edit(
                book_id, x["orig"], "", scope="occurrence",
                prev_trans=x["trans"], page=page, seg_id=x["seg_id"],
                role=x.get("role") or "", bbox=x.get("bbox")))
        return self._save_segment_op(
            book_id, "merge", page,
            {"seg_keys": list(seg_keys), "orig": orig, "trans": trans},
            edit_ids)

    def split_segment(self, book_id, seg_key, parts):
        """Tach 1 doan thanh nhieu phan [(orig, trans), ...]. File
        xuat nhan ban dich gop cac phan vao dung khung doan goc."""
        segs = {x["seg_key"]: x for x in self.list_segments(book_id)}
        seg = segs.get(seg_key)
        if seg is None or len(parts or []) < 2:
            raise ValueError("Cần một đoạn và ít nhất 2 phần để tách.")
        page = int(seg["page"])
        if self.page_locked(book_id, page):
            raise ValueError("Chương chứa trang này đã khoá soát xong.")
        clean = [{"orig": str(o or ""), "trans": str(t or "")}
                 for o, t in parts]
        joined = "\n".join(p["trans"] for p in clean if p["trans"])
        edit_ids = [self.save_edit(
            book_id, seg["orig"], joined, scope="occurrence",
            prev_trans=seg["trans"], page=page, seg_id=seg["seg_id"],
            role=seg.get("role") or "", bbox=seg.get("bbox"))]
        return self._save_segment_op(
            book_id, "split", page,
            {"seg_key": seg_key, "parts": clean}, edit_ids)

    def reorder_segments(self, book_id, seg_key_a, seg_key_b):
        """Doi thu tu 2 khoi (cot dao): ban dich cua khoi nay dat vao
        khung khoi kia bang sua occurrence, danh muc doi cho nhau.
        Khong gui Google; hoan tac bang undo_segment_op."""
        segs = {x["seg_key"]: x for x in self.list_segments(book_id)}
        a, b = segs.get(seg_key_a), segs.get(seg_key_b)
        if a is None or b is None or a is b:
            raise ValueError("Cần 2 đoạn khác nhau để đổi thứ tự.")
        if int(a["page"]) != int(b["page"]):
            raise ValueError("Chỉ đổi thứ tự các khối trên cùng một trang.")
        page = int(a["page"])
        if self.page_locked(book_id, page):
            raise ValueError("Chương chứa trang này đã khoá soát xong.")
        edit_ids = [
            self.save_edit(book_id, a["orig"], b["trans"],
                           scope="occurrence", prev_trans=a["trans"],
                           page=page, seg_id=a["seg_id"],
                           role=a.get("role") or "", bbox=a.get("bbox")),
            self.save_edit(book_id, b["orig"], a["trans"],
                           scope="occurrence", prev_trans=b["trans"],
                           page=page, seg_id=b["seg_id"],
                           role=b.get("role") or "", bbox=b.get("bbox")),
        ]
        return self._save_segment_op(
            book_id, "reorder", page,
            {"seg_key_a": seg_key_a, "seg_key_b": seg_key_b}, edit_ids)

    def undo_segment_op(self, book_id, op_id=None):
        """Hoan tac thao tac gop/tach/doi thu tu gan nhat (hoac theo
        ma): tat thao tac + tat cac ban sua kem theo, trang vao danh
        sach dung lai khi xuat."""
        ops = self._segment_ops(book_id)
        if op_id:
            ops = [o for o in ops if o["op_id"] == op_id]
        if not ops:
            return False
        op = ops[-1]
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "UPDATE segment_ops SET active=0 WHERE op_id=?",
                (op["op_id"],))
            conn.commit()
        for edit_id in op["edit_ids"]:
            self.delete_edit(edit_id)
        self._mark_dirty_pages(book_id, [op["page"]])
        return True

    def reconcile_annotations(self, book_id, prev_out):
        """Doi chieu danh muc dang luu voi chu thich vang file xuat:
        trang nao bao thieu vang thi bo sung doan du phong ngay.
        Tra stats (annots/matched/fallback/pages_fixed)."""
        if not prev_out or not os.path.exists(prev_out):
            return {"annots": 0, "matched": 0, "fallback": 0,
                    "pages_fixed": 0}
        rows = self.list_segments(book_id)
        # list_segments da ap sua tay/no_translate/ops: chi ghi lai
        # cac dong du phong moi + co vang bo sung, khong ghi de trang
        # thai da sua thanh vang.
        plain = []
        for r in rows:
            plain.append({
                "page": int(r["page"]), "seg_id": r["seg_id"],
                "role": r.get("role") or "body", "bbox": r.get("bbox"),
                "orig": r["orig"], "trans": r["trans"],
                "status": r.get("status") or "translated",
                "reason_code": r.get("reason_code") or "",
                "flags": list(r.get("flags") or []),
                "meta": dict(r.get("meta") or {})})
        merged, stats = reconcile_annotation_rows(
            plain, annotation_yellows(prev_out), prev_out)
        if stats["fallback"] or stats["pages_fixed"]:
            # Chi upsert dong thay doi/du phong de khong pha danh muc.
            before = {(r["page"], r["seg_id"]): r for r in plain}
            changed = [r for r in merged
                       if before.get((r["page"], r["seg_id"])) != r]
            if changed:
                self.upsert_segments(book_id, changed)
        return stats

    def unattached_edits(self, book_id):
        """Ban sua khong con khop doan nao trong danh muc (phan doan doi).
        Khop chua nhau (khoi gop <-> don vi con, dung trang voi
        occurrence) cung tinh la da gan - cung luat list_segments."""
        segs = self.list_segments(book_id)
        norms = {norm_text(s["orig"]) for s in segs}
        exact = {s["orig"] for s in segs}
        out = []
        for e in self.list_edits(book_id):
            if e["orig_text"] in exact or e["orig_norm"] in norms:
                continue
            if e["scope"] == "header_pattern" and any(
                    s.get("role") == "header_footer" and
                    hf_pattern_key(s["orig"]) ==
                    hf_pattern_key(e["orig_text"]) for s in segs):
                continue
            enorm = e["orig_norm"] or ""
            if len(enorm) >= 20 and any(
                    (e["scope"] != "occurrence" or e["page"] is None
                     or int(e["page"]) == int(s["page"]))
                    and len(norm_text(s["orig"])) >= 20
                    and (norm_text(s["orig"]) in enorm
                         or enorm in norm_text(s["orig"]))
                    for s in segs):
                continue
            out.append(e)
        return out


def classify_segment(orig, trans, reason_code="", needs_review=False):
    orig, trans = str(orig or ""), str(trans or "")
    if reason_code in FLAG_STATUS:
        return FLAG_STATUS[reason_code]
    if not trans.strip() or trans.strip() == orig.strip():
        return "kept_original"
    if needs_review or reason_code:
        return "yellow"
    return "translated"


def catalog_fingerprint(book_id, src_path, opts=None, prev_out=None):
    """Dau van tay danh muc: phien ban + file goc + file xuat truoc +
    cai dat anh huong ban dich. Doi bat ky -> danh muc cu, dung lai."""
    opts = opts or {}
    h = hashlib.sha256()
    h.update(f"v{CATALOG_VERSION}|{book_id}".encode())
    for p in (src_path, prev_out):
        try:
            st = os.stat(p) if p else None
            h.update(f"|{p}|{st.st_size if st else 0}|"
                     f"{int(st.st_mtime) if st else 0}".encode())
        except OSError:
            h.update(f"|{p}|missing".encode())
    h.update(json.dumps({
        "src": opts.get("src_lang", "auto"), "dst": opts.get("dst_lang", "vi"),
        "specialty": opts.get("specialty", "general"),
        "glossary": sorted((opts.get("glossary") or {}).items()),
        "picture": bool(opts.get("picture_text_redraw", True)),
    }, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:32]


def catalog_from_pages(store, book_id, pages, src_path=""):
    """Danh muc tu pages cua GUI/paused_job: orig/trans tach doan dong trong.
    Trang Office (orig la tom tat) bo qua - dung catalog_from_office."""
    rows = []
    for p in pages or []:
        if src_path and p.get("source") not in (None, src_path):
            continue
        if p.get("office"):
            continue
        page = int(p.get("page_in_file") or 0) + 1
        orig_paras = [x for x in re.split(r"\n\s*\n", p.get("orig") or "") if x.strip()]
        trans_paras = [x for x in re.split(r"\n\s*\n", p.get("trans") or "") if x.strip()]
        nrev = int(p.get("needs_review") or 0)
        for i, orig in enumerate(orig_paras):
            trans = trans_paras[i] if i < len(trans_paras) else ""
            status = classify_segment(orig, trans, needs_review=bool(nrev))
            flags = ["kept"] if status == "kept_original" else (
                ["review"] if nrev else [])
            rows.append({"page": page, "seg_id": f"p{page:04d}-s{i:03d}",
                         "role": "body", "orig": orig, "trans": trans,
                         "status": status, "flags": flags,
                         "reason_code": flags[0] if flags else "",
                         "meta": {"label": is_short_label(orig)}})
    if rows:
        store.replace_segments(book_id, rows, source="pages")
    return rows


_EN_LABEL_RE = re.compile(
    r"[A-Za-z][a-z]+(?:-[a-z]+)?(?:\s+[a-z][a-z]+(?:-[a-z]+)?)?")
_EN_LABEL5_RE = re.compile(
    r"(?=.*[a-z]{3})[A-Za-z0-9][\w'\u2019-]*(?:[ ,&/+]+[\w'\u2019-]+){0,4}\s*&?",
    re.UNICODE)


def _lone_flag(translator, text, src, dst):
    """Co 'lone' nhu pha ghi (_translate_one/_lone_short), viet lai tai
    day de danh muc khong phai nap pdf_translate (780 KB) trong luong
    dung danh muc - nap cham lam cua so sua treo vai giay tren PC tai."""
    try:
        if str(dst or "").lower().startswith("vi"):
            t = str(text or "").strip().rstrip(":.")
            if not t or len(t) > 45 or not (
                    _EN_LABEL_RE.fullmatch(t) or _EN_LABEL5_RE.fullmatch(t)):
                return False
            f = getattr(translator, "_vi_source", None)
            if callable(f) and f(src, text):
                return False
            from .medical import EN_VI_LABELS, MEDICAL_GLOSSARY, _is_drug
            k = " ".join(t.lower().split())
            if k in EN_VI_LABELS or k in MEDICAL_GLOSSARY:
                return False
            if " " not in t and _is_drug(t):
                return False
            return True
        from .vi_protect import heading_gloss, short_vi_segment
        f = getattr(translator, "_vi_source", None)
        if not (callable(f) and f(src, text)):
            return False
        return bool(short_vi_segment(text)
                    and heading_gloss(text, dst) is None)
    except Exception:
        t = " ".join(str(text or "").split())
        return is_short_label(t) and len(t.split()) <= 5 \
            and bool(re.search(r"[a-z]{3}", t))


def _cache_only_trans2(translator, text, src, dst, glossary, specialty,
                       page=None, seg_id=None):
    """Ban dich da co + TOAN BO co pha ghi cho doan (0 Google/Lens).

    Tra (trans, status, reason_code, flags). Co: near_cache/E-TR-06,
    review, term, lone, E-NUM-01/E-PLACE-01, kept. Nhan giu nguyen co
    chu dich (label_keep) khong phai vang ma. Sua tay thang het."""
    if translator is None:
        return text, "kept_original", "kept", ["kept"]
    try:
        co = getattr(translator, "cache_only", None)
        reuse = getattr(translator, "reuse_flagged", None)
        ctxs = []
        if co is not None:
            ctxs.append(co())
        if reuse is not None:
            ctxs.append(reuse())
        seg_ctx = None
        if hasattr(translator, "segment_context") and page is not None:
            seg_ctx = translator.segment_context(page, seg_id)
            ctxs.append(seg_ctx)
        for c in ctxs:
            c.__enter__()
        try:
            def cnt(name):
                return int(getattr(translator, name, 0) or 0)
            before = {k: cnt(k) for k in (
                "near_cache_count", "review_count", "term_flag_count",
                "num_reject_count")}
            before["_review_flags_len"] = len(
                getattr(translator, "review_flags", None) or [])
            before_stats = dict(getattr(translator, "stats", {}) or {})
            out = translator.translate_paragraph(text, src, dst, glossary,
                                                 specialty)
            delta = {k: cnt(k) - v for k, v in before.items()}
            stats_now = dict(getattr(translator, "stats", {}) or {})
            label_keep = (int(stats_now.get("label_keep", 0) or 0)
                          > int(before_stats.get("label_keep", 0) or 0))
            user_edit = bool(getattr(translator, "last_user_edit", False))
            review_flags = list(getattr(translator, "review_flags", None)
                                or [])
            review_flags_before = before.get("_review_flags_len", 0)
        finally:
            for c in reversed(ctxs):
                c.__exit__(None, None, None)
    except Exception:
        return text, "kept_original", "kept", ["kept"]
    if user_edit:
        return out, "edited", "", []
    if getattr(translator, "last_no_translate", False):
        return text, "no_translate", "no_translate", []
    status = classify_segment(text, out)
    flags = []
    if delta["near_cache_count"] > 0:
        flags.append("near_cache")
    # Co review/term/num chi gan cho doan DA DICH: doan giu goc da co
    # co kept, gan them E-NUM tu review_flags cu la vang sai ly do
    # (do Roitt 144: 678 E-NUM ma that chi 4 doan da dich co co).
    if status != "kept_original":
        if delta["term_flag_count"] > 0:
            flags.append("term")
        if delta["review_count"] > delta["near_cache_count"]:
            code = ""
            if len(review_flags) > review_flags_before:
                code = str((review_flags[-1] or {}).get("code") or "")
            flags.append(code if code in ("E-NUM-01", "E-PLACE-01")
                         else "review")
        if delta["num_reject_count"] > 0 and "E-NUM-01" not in flags:
            flags.append("num")
    if status == "kept_original":
        if label_keep and not flags:
            return out, "translated", "", []
        if "kept" not in flags:
            flags.append("kept")
    elif out and _lone_flag(translator, text, src, dst) \
            and "lone" not in flags and "term" not in flags:
        flags.append("lone")
    from .edit_review import missing_sentence as _missing
    if status == "translated" and _missing(text, out):
        flags = flags + ["missing_sentence"]
    status = status_for_flags(flags, base=status)
    if "missing_sentence" in flags and status == "translated":
        status = "yellow"
    reason = ""
    for f in flags:
        if FLAG_STATUS.get(f) == status or status == "yellow":
            reason = f
            break
    if status == "yellow" and "missing_sentence" in flags and \
            reason in ("", "review"):
        reason = "missing_sentence"
    return out, status, reason, flags


def _cache_only_trans(translator, text, src, dst, glossary, specialty):
    trans, status, reason, _flags = _cache_only_trans2(
        translator, text, src, dst, glossary, specialty)
    return trans, status, reason


def fit_risk(orig, trans, bbox, font_size):
    """Chay thu vua khung (dry-run bao thu): ban dich can chieu cao
    >1,6 lan khung o co chu goc thi co nguy co khong vua. Pha ghi co
    the thu nho sau hon nen chi danh dau khi lech rat lon; chu thich
    vang cua file xuat / so pha ghi van la bang chung chinh."""
    if not bbox or not font_size or not trans or trans.strip() == \
            str(orig or "").strip():
        return False
    w = max(10.0, float(bbox[2]) - float(bbox[0]))
    h = max(5.0, float(bbox[3]) - float(bbox[1]))
    size = float(font_size)
    try:
        import fitz
        text_w = fitz.get_text_length(str(trans), fontname="helv",
                                      fontsize=size)
    except Exception:
        text_w = len(str(trans)) * size * 0.48
    lines = max(1.0, text_w / w)
    return lines * size * 1.18 > h * 1.6 and size >= 7


# Ghi chu vang trong file PDF da xuat -> ma ly do (du phong khi danh muc
# dung lai dot cu khong co so pha ghi). Khop theo cum dac trung tieng Viet.
_ANNOT_WHY = [
    ("chữ trong hình chưa vẽ lại", "pic_kept"),
    ("vẽ lên hình", "pic_doubt"),
    ("gần khớp lệch", "near_cache"),
    ("cụm chữ ngắn đứng riêng", "lone"),
    ("thuật ngữ chuyên ngành", "term"),
    ("số/liều trong bản dịch", "num"),
    ("ký hiệu / số khác", "review"),
    ("một phần đoạn này giữ nguyên", "kept_part"),
    ("câu này giữ nguyên", "kept_sent"),
    ("giữ nguyên bản gốc", "kept"),
    ("mất chữ so với bản gốc", "copy_lost"),
    ("lặp lại (bản gốc không lặp)", "dup"),
    ("vắt qua cột", "xcol"),
    ("Lens đọc lại riêng", "unread_lens"),
    ("OCR không đọc được", "unread"),
    ("OCR không chắc chắn ở số", "ocr_num"),
    ("OCR không chắc chắn", "ocr_low"),
    ("đọc sai chữ này", "ocr_tone"),
    ("chữ trong hình giữ nguyên", "figure"),
    ("thiếu chữ / lệch khung", "inv"),
    ("đậm/nghiêng", "style"),
    ("ký tự không giải mã", "src_bad"),
    ("hỏng một phần", "src_damaged"),
    ("ô biểu mẫu", "kept"),
]


def annotation_yellows(prev_out, pages=None):
    """Cho vang trong file PDF da xuat: [{page,bbox,why,note,text}].
    Chi doc chu thich SachDich + chu duoi khung; khong sua file."""
    import fitz
    out = []
    if not prev_out or not os.path.exists(prev_out):
        return out
    want = set(pages) if pages else None
    with fitz.open(prev_out) as doc:
        for pno in range(len(doc)):
            if want is not None and pno + 1 not in want:
                continue
            page = doc[pno]
            for annot in page.annots() or []:
                try:
                    info = annot.info or {}
                    title = str(info.get("title") or "")
                    content = str(info.get("content") or "")
                    if "SachDich" not in title and "SachDich" not in content:
                        continue
                    why = "annot"
                    for needle, code in _ANNOT_WHY:
                        if needle in content:
                            why = code
                            break
                    rect = annot.rect
                    # Chu duoi khung chi lay khi khong gan duoc vao doan
                    # (get_textbox tung chu thich rat cham tren sach dai)
                    text = ""
                    out.append({"page": pno + 1,
                                "bbox": [round(float(v), 2) for v in
                                         (rect.x0, rect.y0, rect.x1, rect.y1)],
                                "why": why, "note": content,
                                "text": " ".join(text.split())})
                except Exception:
                    continue
    return out


def reconcile_annotation_rows(rows, annots, prev_out=None):
    """A3 goc loi: nhieu chu thich vang chong cung 1 doan danh muc bi
    gop thanh 1 co -> trang bao thieu vang (Roitt trang 2: 34 chu
    thich, danh muc 2 vang). Moi chu thich phai co 1 doan vang rieng:
    ghep tham lam theo do chong khung, moi doan chi nhan 1 chu thich;
    chu thich thua thanh doan du phong rieng (chu lay tu file xuat).
    Sua tay/khong-can-dich khong bi vang lai. Tra (rows, stats)."""
    rows = [dict(r) for r in rows or []]
    by_page = {}
    for r in rows:
        by_page.setdefault(int(r["page"]), []).append(r)
    annot_by_page = {}
    for a in annots or []:
        annot_by_page.setdefault(int(a["page"]), []).append(a)
    prev_doc = None
    if prev_out and os.path.exists(prev_out):
        try:
            import fitz
            prev_doc = fitz.open(prev_out)
        except Exception:
            prev_doc = None
    stats = {"annots": 0, "matched": 0, "fallback": 0, "pages_fixed": 0}
    try:
        for page_no, page_annots in annot_by_page.items():
            page_rows = by_page.get(page_no, [])
            used = set()
            fixed = False
            for ai, annot in enumerate(page_annots):
                stats["annots"] += 1
                best, best_ov = None, 0.0
                for r in page_rows:
                    if id(r) in used:
                        continue
                    ov = _bbox_overlap(annot["bbox"], r.get("bbox"))
                    if ov > best_ov:
                        best, best_ov = r, ov
                if best is not None and best_ov >= 0.3:
                    used.add(id(best))
                    stats["matched"] += 1
                    if best.get("status") not in ("edited",
                                                  "no_translate"):
                        flags = list(best.get("flags") or [])
                        if annot["why"] not in flags:
                            flags.append(annot["why"])
                        best["flags"] = flags
                        best["status"] = status_for_flags(
                            flags, base=best.get("status") or "yellow")
                        if best["status"] == "translated":
                            best["status"] = "yellow"
                        if not best.get("reason_code"):
                            best["reason_code"] = annot["why"]
                        meta = dict(best.get("meta") or {})
                        meta["annot_note"] = annot.get("note") or ""
                        best["meta"] = meta
                        fixed = True
                    continue
                text = annot.get("text") or ""
                if not text and prev_doc is not None and \
                        page_no - 1 < len(prev_doc):
                    try:
                        import fitz
                        text = " ".join(prev_doc[page_no - 1].get_textbox(
                            fitz.Rect(annot["bbox"])).split())
                    except Exception:
                        text = ""
                text = text or "(chỗ vàng trong file đã xuất)"
                row = {
                    "page": page_no,
                    "seg_id": f"p{page_no:04d}-annot{ai:03d}",
                    "role": "picture_text"
                    if annot["why"] in ("pic_kept", "pic_doubt",
                                        "figure") else "body",
                    "bbox": annot["bbox"], "orig": text, "trans": text,
                    "status": status_for_flags([annot["why"]],
                                               base="yellow"),
                    "reason_code": annot["why"],
                    "flags": [annot["why"]],
                    "meta": {"annot_fallback": True,
                             "annot_note": annot.get("note") or "",
                             "label": is_short_label(text)}}
                if row["status"] == "translated":
                    row["status"] = "yellow"
                rows.append(row)
                page_rows.append(row)
                used.add(id(row))
                stats["fallback"] += 1
                fixed = True
            if fixed:
                stats["pages_fixed"] += 1
    finally:
        if prev_doc is not None:
            try:
                prev_doc.close()
            except Exception:
                pass
    return rows, stats


def _bbox_overlap(a, b):
    if not a or not b:
        return 0.0
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    area = min(max(1e-6, (a[2] - a[0]) * (a[3] - a[1])),
               max(1e-6, (b[2] - b[0]) * (b[3] - b[1])))
    return (w * h) / area


def _picture_rows(page_no, page, translator, opts, src, dst, glossary,
                  specialty, cache=None):
    """Doan chu trong hinh cua 1 trang tu ban doc Lens da luu.

    Hinh co chu ma chua co ban doc da luu -> 1 doan giu goc ly do
    pic_no_cache (khong bia chu, 0 Lens/Google). Hinh khong chu /
    da la ngon ngu dich -> khong doan."""
    from . import picture_text as PX
    rows = []
    if not opts.get("picture_text_redraw", True):
        return rows
    doc = page.parent
    parea = max(1.0, page.rect.width * page.rect.height)
    seen = set()
    for info in page.get_images(full=True):
        xref = info[0]
        try:
            rects = page.get_image_rects(xref, transform=True)
        except Exception:
            rects = []
        if not rects:
            continue
        rect, matrix = rects[0]
        if min(rect.width, rect.height) < 24 or \
                (rect & page.rect).get_area() >= 0.85 * parea:
            continue
        if int(info[2] or 0) < 40 or int(info[3] or 0) < 40:
            continue
        try:
            pix = doc.extract_image(xref)
            raw = pix.get("image") or b""
        except Exception:
            raw = b""
        if not raw:
            continue
        dig = hashlib.md5(raw).hexdigest()
        if dig in seen:
            continue
        seen.add(dig)
        if cache is not None and dig in cache:
            lines, state = cache[dig]
        else:
            lines, state = PX.cached_picture_lines(
                raw, dst=dst, src=src, settings=opts)
            if cache is not None:
                cache[dig] = (lines, state)
        img_w = float(info[2] or 1)
        img_h = float(info[3] or 1)
        if state == "no_cache":
            rows.append({
                "page": page_no,
                "seg_id": f"p{page_no:04d}-pic{dig[:8]}",
                "role": "picture_text",
                "bbox": [round(float(v), 2) for v in
                         (rect.x0, rect.y0, rect.x1, rect.y1)],
                "orig": "(chữ trong hình — chưa có bản đọc đã lưu)",
                "trans": "(chữ trong hình — chưa có bản đọc đã lưu)",
                "status": "kept_original", "reason_code": "pic_no_cache",
                "flags": ["pic_no_cache"],
                "meta": {"picture": dig[:8], "no_cache": True,
                         "label": False}})
            continue
        for li, line in enumerate(lines):
            lb = line["bbox"]
            # px anh -> pt trang qua khung hinh tren trang
            bx0 = rect.x0 + lb[0] / img_w * rect.width
            by0 = rect.y0 + lb[1] / img_h * rect.height
            bx1 = rect.x0 + lb[2] / img_w * rect.width
            by1 = rect.y0 + lb[3] / img_h * rect.height
            seg_id = f"p{page_no:04d}-pic{dig[:6]}-l{li:02d}"
            if line.get("keep_orig"):
                trans, status, reason, flags = (
                    line["text"], "kept_original", "pic_kept", ["pic_kept"])
            else:
                trans, status, reason, flags = _cache_only_trans2(
                    translator, line["text"], src, dst, glossary, specialty,
                    page=page_no, seg_id=seg_id)
                if line.get("doubt") and status != "edited" \
                        and "pic_doubt" not in flags:
                    flags = flags + ["pic_doubt"]
                    if status == "translated":
                        status, reason = "yellow", "pic_doubt"
            rows.append({
                "page": page_no, "seg_id": seg_id, "role": "picture_text",
                "bbox": [round(v, 2) for v in (bx0, by0, bx1, by1)],
                "orig": line["text"], "trans": trans, "status": status,
                "reason_code": reason, "flags": flags,
                "meta": {"picture": dig[:8], "line": li,
                         "label": is_short_label(line["text"],
                                                 "picture_text")}})
    return rows


def catalog_from_pdf(store, book_id, path, translator=None, opts=None,
                     progress=None, prev_out=None, pages=None):
    """Dung danh muc dot cu cache-only 0 luot Google/Lens.

    Don vi = khoi lop chu (kem co pha ghi lone/term/review/near/num +
    chay thu vua khung) + dong chu trong hinh tu ban doc Lens da luu +
    cho vang chu thich cua file da xuat chua gan duoc vao doan nao
    (doan du phong, khong de trang nao co vang trong file ma danh muc
    bao 0). pages=[...] dung lai tung trang (luoi, co tien do);
    mac dinh ca file va thay toan bo danh muc + ghi dau van tay."""
    import fitz
    opts = opts or {}
    src = opts.get("src_lang", "auto")
    dst = opts.get("dst_lang", "vi")
    glossary = dict(opts.get("glossary") or {})
    specialty = opts.get("specialty", "general")
    prev_out = prev_out or opts.get("prev_out")
    rows = []
    with fitz.open(path) as doc:
        total = len(doc)
        want = sorted({int(p) for p in pages if 1 <= int(p) <= total}) \
            if pages else list(range(1, total + 1))
        annots = annotation_yellows(prev_out, want) if prev_out else []
        pic_cache = {}
        prev_doc = None
        if prev_out and os.path.exists(prev_out):
            try:
                prev_doc = fitz.open(prev_out)
            except Exception:
                prev_doc = None
        annot_by_page = {}
        for a in annots:
            annot_by_page.setdefault(a["page"], []).append(a)
        for done_i, page_no in enumerate(want):
            page = doc[page_no - 1]
            ph = float(page.rect.height) or 1.0
            blocks = []
            for b in page.get_text("dict").get("blocks", []):
                if b.get("type") != 0:
                    continue
                lines, sizes = [], []
                for ln in b.get("lines", []):
                    txt = "".join(sp.get("text", "")
                                  for sp in ln.get("spans", []))
                    if txt.strip():
                        lines.append(txt.strip())
                    sizes += [float(sp.get("size") or 0)
                              for sp in ln.get("spans", [])]
                text = " ".join(lines).strip()
                if not text or not re.search(r"[^\W\d_]", text):
                    continue
                blocks.append((b["bbox"], text, max(sizes) if sizes else 0))
            blocks.sort(key=lambda x: (round(x[0][1] / 3), x[0][0]))
            med = sorted(s for _b, _t, s in blocks if s)
            med = med[len(med) // 2] if med else 0
            page_rows = []
            for i, (bbox, text, size) in enumerate(blocks):
                role = "body"
                if bbox[3] <= 0.08 * ph or bbox[1] >= 0.92 * ph:
                    role = "header_footer"
                elif re.match(r"(?i)^(figure|fig\.|table|hình|bảng)\s*\d",
                              text):
                    role = "caption"
                elif med and size >= 1.25 * med and len(text.split()) <= 14:
                    role = "heading"
                seg_id = f"p{page_no:04d}-b{i:03d}"
                trans, status, reason, flags = _cache_only_trans2(
                    translator, text, src, dst, glossary, specialty,
                    page=page_no, seg_id=seg_id)
                if status not in ("edited", "kept_original") and \
                        fit_risk(text, trans, bbox, size):
                    flags = flags + ["E-FIT-01"]
                    status, reason = "not_fit", "E-FIT-01"
                page_rows.append({
                    "page": page_no, "seg_id": seg_id, "role": role,
                    "bbox": [round(float(v), 2) for v in bbox],
                    "orig": text, "trans": trans, "status": status,
                    "reason_code": reason, "flags": flags,
                    "meta": {"label": is_short_label(text, role),
                             "hf_key": hf_pattern_key(text)
                             if role == "header_footer" else "",
                             "font_size": size}})
            try:
                page_rows += _picture_rows(page_no, page, translator, opts,
                                           src, dst, glossary, specialty,
                                           cache=pic_cache)
            except Exception:
                pass  # chu hinh loi khong lam hong danh muc than bai
            # A3: moi chu thich vang = 1 doan vang rieng trong danh
            # muc (khong gop nhieu chu thich vao 1 doan lam bao thieu).
            page_rows, _astats = reconcile_annotation_rows(
                page_rows, annot_by_page.get(page_no, []), prev_out)
            rows += page_rows
            if progress:
                progress(done_i + 1, len(want))
    if prev_doc is not None:
        try:
            prev_doc.close()
        except Exception:
            pass
    fingerprint = catalog_fingerprint(book_id, path, opts, prev_out)
    if pages:
        store.delete_segment_pages(book_id, want)
        store.upsert_segments(book_id, rows)
        meta = store.catalog_meta(book_id) or {}
        extra = dict(meta.get("extra") or {})
        done_pages = sorted(set(extra.get("pages_done") or []) | set(want))
        extra["pages_done"] = done_pages
        store.set_catalog_meta(book_id, fingerprint, "pdf_lazy", extra)
    elif rows:
        store.replace_segments(book_id, rows, fingerprint=fingerprint,
                               source="pdf")
    return rows


def persist_write_ledger(store, book_id, report, src_path="", opts=None,
                         prev_out=None, merge=False):
    """Luu so doan pha ghi cua dot xuat MOI vao danh muc.

    Nguon: report['para_records'] (para_record: src_text/trans_text/
    flags/status/role/bbox) + report['_flag_marks'] + dong chu hinh
    report.get('pic_lines') neu pha ghi ghi. Day la danh muc chuan cho
    dot moi: du lop vang khong-vua/lone/term/review/chu hinh, khong
    phai dung lai tu lop chu. Tra so doan da luu.

    merge=True (xuat mot khoang trang / trang dung lai tu cache /
    trang scan chua co para_record): chi thay cac trang co trong so
    nay, giu nguyen danh muc cac trang con lai - khong bao gio xoa
    danh muc ca cuon vi mot dot xuat tung phan."""
    records = (report or {}).get("para_records") or {}
    if not records and not (report or {}).get("pic_lines"):
        return 0
    rows = []
    for page_key, recs in records.items():
        page_no = int(page_key)
        for i, rec in enumerate(recs or []):
            src_text = str(rec.get("src_text") or "")
            trans_text = str(rec.get("trans_text") or "")
            if not src_text.strip() and not trans_text.strip():
                continue
            flags = [str(f) for f in (rec.get("flags") or [])]
            status_raw = str(rec.get("status") or "")
            if status_raw == "kept_not_fit" and "E-FIT-01" not in flags:
                flags.append("E-FIT-01")
            elif status_raw in ("kept", "restored_original",
                                "preserved_page") and "kept" not in flags:
                flags.append("kept")
            base = classify_segment(src_text, trans_text)
            if "edited" in flags:
                status = "edited"  # sua tay = het vang
                flags = [f for f in flags if f != "edited"]
            else:
                status = status_for_flags(flags, base=base) if flags else base
            role = str(rec.get("role") or "body")
            if role in ("list_item", "in_table"):
                role = "body"
            rows.append({
                "page": page_no,
                "seg_id": str(rec.get("id") or f"p{page_no:04d}-w{i:03d}"),
                "role": role, "bbox": rec.get("bbox"),
                "orig": src_text, "trans": trans_text, "status": status,
                "reason_code": flags[0] if flags else "",
                "flags": flags,
                "meta": {"label": is_short_label(src_text, role),
                         "write_ledger": True,
                         "hf_key": hf_pattern_key(src_text)
                         if role == "header_footer" else ""}})
    for item in (report or {}).get("pic_lines") or []:
        flags = [str(f) for f in (item.get("flags") or [])]
        if "edited" in flags:
            _status = "edited"
            flags = [f for f in flags if f != "edited"]
        else:
            _status = status_for_flags(
                flags, base=classify_segment(item.get("orig"),
                                             item.get("trans")))
        rows.append({
            "page": int(item.get("page") or 1),
            "seg_id": str(item.get("seg_id") or
                          f"p{int(item.get('page') or 1):04d}-picw"),
            "role": "picture_text", "bbox": item.get("bbox"),
            "orig": str(item.get("orig") or ""),
            "trans": str(item.get("trans") or ""),
            "status": _status,
            "reason_code": flags[0] if flags else "", "flags": flags,
            "meta": {"write_ledger": True, "label": True}})
    if rows and prev_out:
        # A3: so pha ghi cung phai du vang nhu chu thich file xuat.
        try:
            rows, _astats = reconcile_annotation_rows(
                rows, annotation_yellows(prev_out), prev_out)
        except Exception:
            pass
    if rows:
        _ledger_pages = sorted({int(r["page"]) for r in rows})
        # 1.6.8.7 MAJOR-2: so pha ghi KHONG duoc lam mo coi ban sua tay.
        # Don vi pha ghi phan doan khac danh muc (khoi gop -> tung gach)
        # nen doan da sua cu khong con dong nao trung van ban: giu lai
        # dung dong doan da sua do (trang/ma/khung/van goc) ben canh so
        # moi, de edited/het vang va khung sua tren trang con nguyen.
        try:
            _represented = {norm_text(r["orig"]) for r in rows}
            _keys = {(int(r["page"]), str(r["seg_id"])) for r in rows}
            for _old in store.list_segments(book_id):
                if not _old.get("edited"):
                    continue
                if norm_text(_old["orig"]) in _represented:
                    continue
                _seg = str(_old["seg_id"])
                if (int(_old["page"]), _seg) in _keys:
                    _seg = _seg + "-edit"
                    while (int(_old["page"]), _seg) in _keys:
                        _seg += "x"
                _keys.add((int(_old["page"]), _seg))
                _meta = dict(_old.get("meta") or {})
                _meta["preserved_edit"] = True
                rows.append({
                    "page": int(_old["page"]), "seg_id": _seg,
                    "role": _old.get("role") or "body",
                    "bbox": _old.get("bbox"), "orig": _old["orig"],
                    "trans": _old["trans"], "status": "edited",
                    "reason_code": "", "flags": [], "meta": _meta})
        except Exception:
            pass  # bao toan la phu tro, khong lam hong ghi so
        fingerprint = catalog_fingerprint(book_id, src_path, opts, prev_out)
        if merge:
            # Chi thay trang co trong SO; dong bao toan ban sua o trang
            # ngoai so chi upsert lai dung dong cu, khong xoa ca trang.
            _pages = _ledger_pages
            store.delete_segment_pages(book_id, _pages)
            store.upsert_segments(book_id, rows)
            meta = store.catalog_meta(book_id) or {}
            extra = dict(meta.get("extra") or {})
            extra["pages_done"] = sorted(
                set(extra.get("pages_done") or []) | set(_pages))
            store.set_catalog_meta(book_id, fingerprint, "write_ledger",
                                   extra)
        else:
            store.replace_segments(book_id, rows, fingerprint=fingerprint,
                                   source="write_ledger")
    return len(rows)


def _office_picture_rows(path, translator, opts, src, dst, glossary,
                         specialty):
    """Doan chu trong hinh Office tu ban doc Lens da luu (0 Lens/Google).
    Hinh chua co ban doc -> doan giu goc pic_no_cache theo tung hinh."""
    import zipfile
    from . import picture_text as PX
    rows = []
    media_rx = re.compile(r"^(word|xl|ppt)/media/[^/]+\.(png|jpe?g|gif|bmp|tiff?)$",
                          re.I)
    if not opts.get("picture_text_redraw", True):
        return rows
    try:
        with zipfile.ZipFile(path) as z:
            names = [i.filename for i in z.infolist()
                     if media_rx.match(i.filename)]
            seen = set()
            for name in names:
                raw = z.read(name)
                dig = hashlib.md5(raw).hexdigest()
                if dig in seen:
                    continue
                seen.add(dig)
                lines, state = PX.cached_picture_lines(
                    raw, dst=dst, src=src, settings=opts)
                if state == "no_cache":
                    rows.append({
                        "page": 1, "seg_id": f"office-pic{dig[:8]}",
                        "role": "picture_text",
                        "orig": f"(chữ trong hình {name} — chưa có bản đọc đã lưu)",
                        "trans": f"(chữ trong hình {name} — chưa có bản đọc đã lưu)",
                        "status": "kept_original",
                        "reason_code": "pic_no_cache",
                        "flags": ["pic_no_cache"],
                        "meta": {"picture": name, "no_cache": True}})
                    continue
                for li, line in enumerate(lines):
                    seg_id = f"office-pic{dig[:6]}-l{li:02d}"
                    if line.get("keep_orig"):
                        trans, status, reason, flags = (
                            line["text"], "kept_original", "pic_kept",
                            ["pic_kept"])
                    else:
                        trans, status, reason, flags = _cache_only_trans2(
                            translator, line["text"], src, dst, glossary,
                            specialty, page=1, seg_id=seg_id)
                        if line.get("doubt") and status == "translated":
                            flags = flags + ["pic_doubt"]
                            status, reason = "yellow", "pic_doubt"
                    rows.append({
                        "page": 1, "seg_id": seg_id, "role": "picture_text",
                        "bbox": line["bbox"], "orig": line["text"],
                        "trans": trans, "status": status,
                        "reason_code": reason, "flags": flags,
                        "meta": {"picture": name, "line": li,
                                 "label": True}})
    except Exception:
        return rows
    return rows


_CAPTION_RX = re.compile(r"(?i)^(figure|fig\.|table|hình|bảng|ảnh)\s*\d")


def catalog_from_office(store, book_id, path, translator=None, opts=None):
    """Danh muc Office: docx doan/bang/dau-chan/chu thich hinh, xlsx o,
    pptx hinh khoi/ghi chu + chu trong hinh (ban doc da luu)."""
    opts = opts or {}
    src = opts.get("src_lang", "auto")
    dst = opts.get("dst_lang", "vi")
    glossary = dict(opts.get("glossary") or {})
    specialty = opts.get("specialty", "general")
    ext = os.path.splitext(path)[1].lower()
    raw = []  # (page, seg_id, role, text)

    def add(page, seg, role, text):
        text = str(text or "").strip()
        if text and re.search(r"[^\W\d_]", text):
            raw.append((page, seg, role, text))

    if ext == ".docx":
        import docx
        doc = docx.Document(path)
        # Duyet theo thu tu than tai lieu de doan ngay sau hinh nhan vai
        # chu thich; kieu Caption / mo dau Figure-Table cung la chu thich.
        prev_had_picture = False
        pi = ti = 0
        for child in doc.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                para = docx.text.paragraph.Paragraph(child, doc)
                style = ""
                try:
                    style = str(para.style.name or "")
                except Exception:
                    pass
                has_pic = child.find(
                    ".//{http://schemas.openxmlformats.org/drawingml/2006/"
                    "main}blip") is not None
                role = "body"
                if "caption" in style.lower() or \
                        _CAPTION_RX.match(para.text.strip()) or \
                        (prev_had_picture and para.text.strip()):
                    role = "caption"
                elif "heading" in style.lower() or \
                        style.lower().startswith("title"):
                    role = "heading"
                add(1, f"docx-p{pi:04d}", role, para.text)
                pi += 1
                prev_had_picture = has_pic
            elif tag == "tbl":
                table = docx.table.Table(child, doc)
                for ri, row in enumerate(table.rows):
                    for ci, cell in enumerate(row.cells):
                        add(1, f"docx-t{ti}-r{ri}-c{ci}", "table_cell",
                            cell.text)
                ti += 1
                prev_had_picture = False
        for si, sec in enumerate(doc.sections):
            for part, name in ((sec.header, "header"), (sec.footer, "footer")):
                for i, p in enumerate(part.paragraphs):
                    add(1, f"docx-{name}{si}-p{i}", "header_footer", p.text)
                for t_i, t in enumerate(part.tables):
                    for ri, row in enumerate(t.rows):
                        for ci, cell in enumerate(row.cells):
                            add(1, f"docx-{name}{si}-t{t_i}-r{ri}-c{ci}",
                                "header_footer", cell.text)
    elif ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
        for wi, ws in enumerate(wb.worksheets):
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and not cell.value.startswith("="):
                        add(wi + 1, f"xlsx-{ws.title}!{cell.coordinate}",
                            "table_cell", cell.value)
        wb.close()
    elif ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(path)
        for si, slide in enumerate(prs.slides):
            for hi, shape in enumerate(slide.shapes):
                if shape.has_text_frame:
                    role = "caption" if _CAPTION_RX.match(
                        shape.text.strip()) or "caption" in \
                        str(getattr(shape, "name", "")).lower() else "body"
                    add(si + 1, f"pptx-s{si}-h{hi}", role, shape.text)
                if shape.has_table:
                    for ri, row in enumerate(shape.table.rows):
                        for ci, cell in enumerate(row.cells):
                            add(si + 1, f"pptx-s{si}-t{hi}-r{ri}-c{ci}",
                                "table_cell", cell.text)
            if slide.has_notes_slide:
                add(si + 1, f"pptx-s{si}-notes", "caption",
                    slide.notes_slide.notes_text_frame.text)
    rows = []
    for page, seg, role, text in raw:
        trans, status, reason, flags = _cache_only_trans2(
            translator, text, src, dst, glossary, specialty,
            page=page, seg_id=seg)
        rows.append({"page": page, "seg_id": seg, "role": role, "orig": text,
                     "trans": trans, "status": status,
                     "reason_code": reason, "flags": flags,
                     "meta": {"label": is_short_label(text, role),
                              "hf_key": hf_pattern_key(text)
                              if role == "header_footer" else ""}})
    rows += _office_picture_rows(path, translator, opts, src, dst,
                                 glossary, specialty)
    if rows:
        store.replace_segments(
            book_id, rows,
            fingerprint=catalog_fingerprint(book_id, path, opts),
            source="office")
    return rows


def catalog_from_image(store, book_id, path, translator=None, opts=None):
    """Anh: danh muc tung dong chu hinh tu ban doc Lens da luu (0 Lens).
    Chua co ban doc -> 1 doan giu goc pic_no_cache, khong bia chu."""
    from . import picture_text as PX
    opts = opts or {}
    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    glossary = dict(opts.get("glossary") or {})
    specialty = opts.get("specialty", "general")
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception:
        raw = b""
    lines, state = PX.cached_picture_lines(raw, dst=dst, src=src,
                                           settings=opts) if raw \
        else ([], "no_cache")
    rows = []
    if state == "no_cache":
        rows.append({"page": 1, "seg_id": "img-pic", "role": "picture_text",
                     "orig": "(chữ trong ảnh — chưa có bản đọc đã lưu)",
                     "trans": "(chữ trong ảnh — chưa có bản đọc đã lưu)",
                     "status": "kept_original", "reason_code": "pic_no_cache",
                     "flags": ["pic_no_cache"], "meta": {"no_cache": True}})
    for i, line in enumerate(lines):
        seg_id = f"img-l{i:03d}"
        if line.get("keep_orig"):
            trans, status, reason, flags = (line["text"], "kept_original",
                                            "pic_kept", ["pic_kept"])
        else:
            trans, status, reason, flags = _cache_only_trans2(
                translator, line["text"], src, dst, glossary, specialty,
                page=1, seg_id=seg_id)
            if line.get("doubt") and status == "translated":
                flags = flags + ["pic_doubt"]
                status, reason = "yellow", "pic_doubt"
        rows.append({"page": 1, "seg_id": seg_id, "role": "picture_text",
                     "bbox": line["bbox"], "orig": line["text"],
                     "trans": trans, "status": status,
                     "reason_code": reason, "flags": flags,
                     "meta": {"line": i, "label": True}})
    if rows:
        store.replace_segments(
            book_id, rows,
            fingerprint=catalog_fingerprint(book_id, path, opts),
            source="image")
    return rows



def unique_da_sua_path(dst):
    stem, ext = os.path.splitext(dst)
    cand = f"{stem}-da-sua{ext}"
    n = 2
    while os.path.exists(cand):
        cand = f"{stem}-da-sua ({n}){ext}"
        n += 1
    return cand


def _patch_font_file(serif, bold, italic):
    """File font viet ban sua va tai cho (khong nap pdf_translate nang).
    Tra (fontname, fontfile) hoac (None, None)."""
    names = []
    if serif:
        names = ["timesbi.ttf", "timesbd.ttf", "timesi.ttf", "times.ttf"] \
            if bold and italic else \
            ["timesbd.ttf", "times.ttf"] if bold else \
            ["timesi.ttf", "times.ttf"] if italic else ["times.ttf"]
        names += ["LiberationSerif-Regular.ttf"]
    else:
        names = ["arialbi.ttf", "arialbd.ttf", "ariali.ttf", "arial.ttf"] \
            if bold and italic else \
            ["arialbd.ttf", "arial.ttf"] if bold else \
            ["ariali.ttf", "arial.ttf"] if italic else ["arial.ttf"]
        names += ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    for base in (r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu",
                 "/usr/share/fonts/truetype/liberation",
                 os.path.expanduser("~/.fonts")):
        for name in names:
            path = os.path.join(base, name)
            if os.path.isfile(path):
                try:
                    from .fontfix import clean_font_path
                    path = clean_font_path(path)
                except Exception:
                    pass
                tag = "F-patch-" + ("serif" if serif else "sans") + \
                    ("b" if bold else "") + ("i" if italic else "")
                return tag, path
    return None, None


def _patch_wrap_height(font, text, width, size, lineheight=1.1):
    """Chieu cao uoc tinh khi xuong dong text trong khung rong width."""
    lines = 0
    for para in str(text or "").split("\n"):
        words = para.split()
        if not words:
            lines += 1
            continue
        cur = ""
        for word in words:
            trial = (cur + " " + word).strip()
            if cur and font.text_length(trial, fontsize=size) > width:
                lines += 1
                cur = word
            else:
                cur = trial
            while font.text_length(cur, fontsize=size) > width \
                    and len(cur) > 1:
                # Tu dai hon khung: insert_textbox tu ngat ky tu.
                cut = max(1, int(len(cur) * width /
                                 max(1.0, font.text_length(
                                     cur, fontsize=size))))
                lines += 1
                cur = cur[cut:]
        lines += 1
    return lines * size * lineheight


def _subset_font_buffer(fontfile, text):
    """Cat font chi giu glyph ban sua dung (fontTools): nhung ~10-30 KB
    thay vi font day du ~0,5 MB moi lan va (B3). Loi -> None (nhung
    font day du nhu cu)."""
    try:
        import io
        from fontTools import subset as _subset
        from fontTools.ttLib import TTFont
        font = TTFont(fontfile)
        opts = _subset.Options()
        opts.layout_features = ["*"]
        opts.name_IDs = ["*"]
        opts.notdef_outline = True
        sub = _subset.Subsetter(options=opts)
        sub.populate(text="".join(sorted(set(str(text or "")))))
        sub.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()
    except Exception:
        return None


def _patch_edited_pdf(src_path, prev_out, dst_path, translator, opts,
                      edited, extra_targets=None):
    """Va tai cho dung doan da sua tren file DA GIAO (1.6.8.7
    MAJOR-2/3/5). Goc loi: dung lai ca trang tu file goc phan doan
    khac danh muc (khoi gop nhieu gach -> tung gach) nen ban sua mat,
    doan ke thoai lui ve tieng Anh, vang khong het, va ton ~800 s cho
    ca cuon (chep 576 trang + audit van tay + save garbage=3). Sua
    tay chi doi dung 1 doan: xoa chu cu trong khung doan do tren ban
    da giao, bo chu thich vang SachDich chong khung, viet ban sua
    vao dung khung, luu tang dan. Trang/doan khac nguyen ven theo
    byte, danh muc khong bi so pha ghi ghi de. 1.6.8.8 B1: chu trong
    hinh (phu nen trang + viet de dung dong), trang xoay (viet theo
    goc xoay trang) va ban sua dai (mo khung vao khoang trong ke +
    thu co toi 35%) cung va tai cho. Khong chac (khong khung, dai
    hon ca khung mo rong o co 35%, kiem chu sau va that bai) -> tra
    None, nguoi goi dung lai trang nhu cu. Tra report dict hoac None."""
    import fitz
    try:
        store = translator.edit_store()
        book_id = getattr(translator, "book_id", None) or \
            book_id_for_file(src_path)
        segs = store.list_segments(book_id)
    except Exception:
        return None
    edited_set = set(edited)
    targets = [s for s in segs if s.get("edited")
               and int(s.get("page") or 0) in edited_set]
    # A2: doan vua hoan tac va lai ban dich may cu tai cho (khong dung
    # lai ca trang/ca cuon): extra_targets la doan danh muc voi trans
    # = ban dich truoc khi sua.
    for _t in extra_targets or []:
        if int(_t.get("page") or 0) in edited_set and _t.get("bbox"):
            targets.append(dict(_t, edited=True, _restore=True))
    if not targets:
        return None
    if {int(s["page"]) for s in targets} != edited_set:
        return None  # trang co sua nhung khong gan duoc doan -> dung lai
    if any(not s.get("bbox") for s in targets):
        return None
    # Gop trung (identical nhieu dong danh muc cung khung/van sua).
    seen, uniq = set(), []
    for s in targets:
        key = (int(s["page"]), tuple(round(float(v), 1)
                                      for v in s["bbox"]), s["trans"])
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    targets = uniq
    # B3: subset font theo kieu chu + ky tu that cua cac ban sua.
    _subset_buffers = {}
    try:
        _by_style = {}
        for _s in targets:
            _by_style.setdefault(_s.get("role") == "picture_text",
                                 []).append(_s["trans"])
    except Exception:
        _by_style = {}
    tmp_dst = dst_path + ".patch.tmp.pdf"
    _dbg = os.environ.get("SACHDICH_PATCH_DEBUG") == "1"
    def _log(*a):
        if _dbg:
            print("[patch]", *a, flush=True)
    _patch_done = False
    try:
        _log('copy start')
        shutil.copyfile(prev_out, tmp_dst)
        _log('copy done')
        doc = fitz.open(tmp_dst)
        try:
            if doc.needs_pass or len(doc) < max(edited):
                return None
            dst_lang = str((opts or {}).get("dst_lang") or "vi")
            patched = 0
            removed_annots = 0
            _fonts_done = set()
            _derotated = {}
            for seg in targets:
                _log('seg', seg.get('page'), seg.get('role'))
                page = doc[int(seg["page"]) - 1]
                if page.rotation:
                    # B1 trang xoay: go xoay tam thoi de va theo toa
                    # do goc nhu trang thuong, xoay lai truoc khi luu.
                    _derotated[int(seg["page"])] = int(page.rotation)
                    page.set_rotation(0)
                rect = fitz.Rect(seg["bbox"])
                if rect.is_empty or rect.width < 4 or rect.height < 4:
                    return None
                is_pic = seg.get("role") == "picture_text"
                # Khung chu DA VE trong file giao co the rong hon khung
                # goc (xuong dong lai): hop voi khoi chu chong khung
                # danh muc >=30% dien tich nho hon, nhung khong nuot
                # tam cua doan danh muc khac tren cung trang.
                draw_rect = fitz.Rect(rect)
                spans = []
                # Hop theo DONG chu, khong theo khoi: get_text("dict")
                # gop dong hai cot cung cao do thanh mot khoi rong ca
                # trang (Roitt p88: khoi x=77..560 trong khi doan sua
                # chi cot phai x=323..559) -> hop khoi nuot cot ke va
                # va bi huy. Dong co tam trong khung danh muc (noi
                # 3pt) moi thuoc doan da ve.
                probe = rect + (-3, -3, 3, 3)
                for block in page.get_text("dict").get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        lb = fitz.Rect(line["bbox"])
                        center = fitz.Point((lb.x0 + lb.x1) / 2,
                                            (lb.y0 + lb.y1) / 2)
                        if center not in probe:
                            continue
                        draw_rect |= lb
                        spans.extend(line.get("spans", []))
                for other in segs:
                    if is_pic:
                        break  # dong chu hinh: khung dong la chuan
                    if other is seg or int(other.get("page") or 0) != \
                            int(seg["page"]) or not other.get("bbox") \
                            or other.get("edited"):
                        continue
                    ob = fitz.Rect(other["bbox"])
                    center = fitz.Point((ob.x0 + ob.x1) / 2,
                                        (ob.y0 + ob.y1) / 2)
                    if center in draw_rect and center not in rect:
                        return None  # hop khung nuot doan ke -> dung lai
                # Co/font/mau chu da ve trong khung (theo so ky tu).
                size, serif, bold, italic, color = (
                    max(5.0, min(11.0, rect.height * 0.8)), False,
                    False, False, (0, 0, 0)) if is_pic else (
                    10.0, True, False, False, (0, 0, 0))
                if spans:
                    by_size = {}
                    chars = serif_c = bold_c = italic_c = 0
                    colors = {}
                    for sp in spans:
                        n = len(str(sp.get("text") or "").strip())
                        if not n:
                            continue
                        chars += n
                        by_size[round(float(sp.get("size") or 10), 1)] = \
                            by_size.get(round(float(
                                sp.get("size") or 10), 1), 0) + n
                        fname = str(sp.get("font") or "").lower()
                        if any(h in fname for h in (
                                "times", "serif", "roman", "georgia",
                                "garamond", "cambria", "palatino")):
                            serif_c += n
                        if int(sp.get("flags") or 0) & 16 or \
                                "bold" in fname:
                            bold_c += n
                        if int(sp.get("flags") or 0) & 2 or \
                                "italic" in fname or "oblique" in fname:
                            italic_c += n
                        colors[int(sp.get("color") or 0)] = \
                            colors.get(int(sp.get("color") or 0), 0) + n
                    if by_size:
                        size = max(by_size.items(),
                                   key=lambda kv: kv[1])[0]
                    if chars:
                        serif = serif_c * 2 > chars
                        bold = bold_c * 2 > chars
                        italic = italic_c * 2 > chars
                    if colors:
                        c = max(colors.items(), key=lambda kv: kv[1])[0]
                        color = ((c >> 16 & 255) / 255,
                                 (c >> 8 & 255) / 255, (c & 255) / 255)
                # Luon nhung font tu file: font con F-times/F-arial da
                # nhung san tren trang la subset Identity-H, viet chu
                # moi bang ten resource do cho chu trich xuat thanh
                # ky tu thay the (do tren PC Roitt p36/p88) - kiem sau
                # va bat duoc va huy va. Nhung lai font day du chi
                # ~0,3 s/trang.
                fontname, fontfile = _patch_font_file(serif, bold, italic)
                if fontname is None and any(
                        ord(ch) > 127 for ch in seg["trans"]):
                    return None
                if fontname is None:
                    fontname = "hebo" if bold else "helv"
                # Co chu vua khung (B1 ban sua dai): thu nho toi 35%
                # co goc; van chua vua thi mo khung xuong/len vao
                # khoang trong ke (khong cham tam doan khac, khong
                # vuot mep trang) roi thu lai. Het cach moi dung lai.
                try:
                    measure = fitz.Font(fontfile=fontfile) if fontfile \
                        else fitz.Font(fontname="helv")
                except Exception:
                    measure = fitz.Font(fontname="helv")
                floor = max(3.5, size * 0.35)
                use_size = float(size)
                while use_size > floor and _patch_wrap_height(
                        measure, seg["trans"], draw_rect.width,
                        use_size) > draw_rect.height:
                    use_size -= 0.5
                if seg["trans"] and _patch_wrap_height(
                        measure, seg["trans"], draw_rect.width,
                        use_size) > draw_rect.height + 2:
                    need_h = _patch_wrap_height(
                        measure, seg["trans"], draw_rect.width, use_size)
                    grow = need_h - draw_rect.height + 2
                    limit_down = float(page.mediabox.height) - 18
                    limit_up = 18.0
                    for other in segs:
                        if other is seg or int(
                                other.get("page") or 0) != \
                                int(seg["page"]) or not other.get("bbox") \
                                or other.get("edited"):
                            continue
                        ob = fitz.Rect(other["bbox"])
                        if ob.x1 <= draw_rect.x0 or ob.x0 >= draw_rect.x1:
                            continue
                        if ob.y0 >= draw_rect.y1:
                            limit_down = min(limit_down, ob.y0 - 2)
                        if ob.y1 <= draw_rect.y0:
                            limit_up = max(limit_up, ob.y1 + 2)
                    down = min(grow, max(0.0, limit_down - draw_rect.y1))
                    draw_rect.y1 += down
                    grow -= down
                    if grow > 0:
                        up = min(grow, max(0.0, draw_rect.y0 - limit_up))
                        draw_rect.y0 -= up
                        grow -= up
                    if _patch_wrap_height(
                            measure, seg["trans"], draw_rect.width,
                            use_size) > draw_rect.height + 2:
                        return None
                # Bo chu thich vang SachDich chong khung doan da sua:
                # luu sua = het vang trong FILE, khong chi danh muc.
                for annot in list(page.annots() or []) \
                        if seg.get("edited") and not seg.get("_restore") \
                        else []:
                    info = annot.info or {}
                    if "SachDich" not in str(info.get("title") or "") + \
                            str(info.get("content") or ""):
                        continue
                    ar = annot.rect
                    inter = ar & draw_rect
                    center = fitz.Point((ar.x0 + ar.x1) / 2,
                                        (ar.y0 + ar.y1) / 2)
                    if center in draw_rect or (
                            not inter.is_empty and inter.get_area() >=
                            0.5 * max(1.0, ar.get_area())):
                        page.delete_annot(annot)
                        removed_annots += 1
                _log('redact', seg.get('page'))
                page.add_redact_annot(
                    draw_rect, fill=(1, 1, 1) if is_pic else False)
                _log('apply_redactions', seg.get('page'))
                try:
                    page.apply_redactions(
                        images=fitz.PDF_REDACT_IMAGE_NONE,
                        graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                        text=fitz.PDF_REDACT_TEXT_REMOVE)
                except Exception:
                    page.apply_redactions()
                _log('premeasure', seg.get('page'), len(str(seg.get('trans') or '')))
                if not str(seg["trans"] or "").strip():
                    patched += 1
                    continue  # gop doan: doan con xoa chu, khong lap
                if is_pic:
                    # Nen trang che chu goc trong hinh truoc khi viet.
                    page.draw_rect(draw_rect, color=(1, 1, 1),
                                   fill=(1, 1, 1), overlay=True)
                # B3: insert_font rieng lam MuPDF treo tren trang
                # that (do Roitt p2/p88) -> giu duong baseline
                # insert_textbox(fontfile=...) tung doan; phinh file
                # xu ly bang nen lai dinh ky o duoi.
                # MuPDF insert_textbox treo voi khung rat hep + chu
                # dai (do Roitt p88 khung 33pt): khong chac vua thi
                # dung lai trang, khong va.
                if _patch_wrap_height(measure, seg["trans"],
                                      draw_rect.width,
                                      use_size) > draw_rect.height:
                    return None
                _log('insert_textbox', seg.get('page'), draw_rect, use_size)
                if draw_rect.width < 45 and \
                        len(str(seg["trans"] or "")) > 12:
                    # Khung hep (nhan nho): viet 1 dong co chu vua
                    # khung thay insert_textbox (MuPDF treo o day).
                    _txt = " ".join(str(seg["trans"]).split())
                    _sz = use_size
                    _w = measure.text_length(_txt, fontsize=_sz)
                    if _w > draw_rect.width:
                        _sz = max(3.0, _sz * draw_rect.width / _w)
                    page.insert_text(
                        (draw_rect.x0, draw_rect.y1 - 1), _txt,
                        fontsize=_sz, fontname=fontname,
                        fontfile=fontfile, color=color, rotate=0)
                    rc = 0
                else:
                    rc = page.insert_textbox(
                        draw_rect, seg["trans"], fontsize=use_size,
                        fontname=fontname, fontfile=fontfile, color=color,
                        align=0, rotate=0,
                        lineheight=1.1 if dst_lang.startswith("vi") else None)
                    if rc < 0:
                        return None
                # Kiem chu sau va: ban sua phai trich xuat duoc trong
                # dung khung (bo dau cach/xuong dong khi so).
                _log('verify', seg.get('page'), rc)
                got = page.get_textbox(
                    draw_rect + (-2, -2, 2, 2))
                fold = lambda t: re.sub(r"[^\w]", "", str(t or ""),
                                        flags=re.UNICODE).casefold()
                if fold(seg["trans"]) not in fold(got):
                    return None
                patched += 1
            for _pg, _rot in _derotated.items():
                doc[_pg - 1].set_rotation(_rot)
            # B3: font da subset truoc khi nhung (xem _subset_buffers);
            # KHONG subset_fonts() ca cuon 578 trang (rat cham).
            _log('saveIncr start')
            try:
                doc.saveIncr()
                _log('saveIncr done')
            except Exception:
                tmp2 = dst_path + ".patch2.tmp.pdf"
                doc.save(tmp2, garbage=1, deflate=False)
                doc.close()
                os.replace(tmp2, tmp_dst)
                doc = fitz.open(tmp_dst)
            npages = len(doc)
        finally:
            try:
                doc.close()
            except Exception:
                pass
        # B3 nen lai khi phinh vuot nguong: luu sach garbage+deflate
        # chi khi tiet kiem ro (>1,5 MB va >3% file), khong thi giu
        # ban tang dan nhanh.
        try:
            _growth = os.path.getsize(tmp_dst) - os.path.getsize(prev_out)
            if _growth > 1500000 and _growth > 0.03 * \
                    os.path.getsize(prev_out):
                _compact = dst_path + ".compact.tmp.pdf"
                with fitz.open(tmp_dst) as _cd:
                    _cd.save(_compact, garbage=3, deflate=True,
                             deflate_images=True, deflate_fonts=True)
                if os.path.getsize(_compact) < os.path.getsize(tmp_dst):
                    os.replace(_compact, tmp_dst)
                else:
                    os.remove(_compact)
        except Exception:
            pass
        os.replace(tmp_dst, dst_path)
        _patch_done = True
    except Exception:
        return None
    finally:
        if not _patch_done:
            try:
                os.remove(tmp_dst)
            except OSError:
                pass
    return {"pages": npages, "edited_pages": edited,
            "rebuild_mode": "edited_pages_only",
            "patch_mode": "in_place", "patched_segments": patched,
            "removed_yellow_annots": removed_annots,
            "translated_blocks": patched, "skipped_blocks": 0,
            "flag_marks": 0, "warnings": [], "status": "ok",
            "output_path": dst_path}


def rebuild_pdf_edited(src_path, prev_out, dst_path, translator, opts,
                       edited_pages, tesseract_cmd=None, progress=None):
    """PDF: chi trang co sua/hoan tac dung lai (cache-only, ban sua
    thang), trang khac chep nguyen tu file da giao truoc. Khong co
    file truoc -> xuat cache-only ca file. Tra report dict.

    A2: trang vua hoan tac (khong con ban sua active) van phai dung
    lai tu ban dich da luu, khong giu ban sua cu trong file; trang
    con sua thi va tai cho nhanh, hai loai tron nhau van dung."""
    opts = dict(opts or {})
    edited = sorted({int(p) for p in (edited_pages or []) if int(p) >= 1})
    store = None
    book_id = None
    try:
        store = translator.edit_store()
        book_id = getattr(translator, "book_id", None) or \
            book_id_for_file(src_path)
        if not edited:
            edited = store.reexport_pages(book_id)
    except Exception:
        store = None
    from .pdf_translate import translate_pdf_layout
    from . import page_range as PR
    if not prev_out or not os.path.exists(prev_out) or not edited:
        with translator.cache_only():
            rep = translate_pdf_layout(src_path, dst_path, translator,
                                       dict(opts, overwrite=True),
                                       tesseract_cmd, progress)
        rep = dict(rep or {})
        rep["edited_pages"] = edited
        rep["rebuild_mode"] = "full_cache_only"
        if store is not None and book_id:
            store.clear_dirty_pages(book_id, edited)
        return rep
    # Phan loai trang: con doan da sua -> va; chi hoan tac -> dung lai.
    patch_pages, rebuild_pages = list(edited), []
    restore_targets = []
    if store is not None and book_id:
        try:
            _segs = store.list_segments(book_id)
            have = {int(x["page"]) for x in _segs if x.get("edited")}
            # Trang chi hoan tac: va lai ban dich may trong danh muc
            # tai cho neu doan co khung (nhanh nhu va sua), khong
            # dung lai trang. Khong khung -> dung lai nhu cu.
            # Chi dung doan vua hoan tac (lich su delete gan nhat),
            # khong va lai moi doan vang tren trang (mat chu thich).
            _undone = {}
            for _h in store.history(book_id, limit=50):
                if _h.get("action") == "delete":
                    _undone.setdefault(_h["orig_text"], _h)
            for _p in edited:
                if _p in have:
                    continue
                _cands = [x for x in _segs
                          if int(x["page"]) == _p and x.get("bbox")
                          and x["orig"] in _undone]
                if _cands:
                    restore_targets.extend(_cands)
                    have.add(_p)
            patch_pages = [p for p in edited if p in have]
            rebuild_pages = [p for p in edited if p not in have]
        except Exception:
            patch_pages, rebuild_pages = list(edited), []
    base_path = prev_out
    tmp_patch = None
    patch_rep = None
    if patch_pages and not opts.get("_no_patch_edited"):
        tmp_patch = dst_path + ".patchbase.tmp.pdf" if rebuild_pages \
            else dst_path
        patch_rep = _patch_edited_pdf(
            src_path, prev_out, tmp_patch, translator, opts, patch_pages,
            extra_targets=restore_targets)
        if patch_rep is not None:
            base_path = tmp_patch
            if not rebuild_pages:
                if progress:
                    progress(len(edited), len(edited))
                patch_rep["edited_pages"] = edited
                if store is not None and book_id:
                    store.clear_dirty_pages(book_id, edited)
                return patch_rep
        else:
            # Va khong chac: dung lai ca trang sua + trang hoan tac.
            rebuild_pages = sorted(set(rebuild_pages) | set(patch_pages))
            patch_pages = []
            base_path = prev_out
            tmp_patch = None
    elif patch_pages:
        rebuild_pages = sorted(set(rebuild_pages) | set(patch_pages))
        patch_pages = []
    import fitz
    spec = PR.to_spec({p - 1 for p in rebuild_pages})
    tmp_new = dst_path + ".edited-pages.tmp.pdf"
    try:
        with translator.cache_only():
            rep = translate_pdf_layout(
                src_path, tmp_new, translator,
                dict(opts, overwrite=True, page_range=spec),
                tesseract_cmd, progress)
        with fitz.open(base_path) as base, fitz.open(tmp_new) as new:
            toc = base.get_toc()
            for p in rebuild_pages:
                if p - 1 < len(base) and p - 1 < len(new):
                    base.delete_page(p - 1)
                    base.insert_pdf(new, from_page=p - 1, to_page=p - 1,
                                    start_at=p - 1)
            if toc:
                try:
                    base.set_toc(toc)
                except Exception:
                    pass
            tmp_out = dst_path + ".tmp.pdf"
            from .error_codes import light_save_options
            base.save(tmp_out, **light_save_options(
                len(base), os.path.getsize(base_path)))
        os.replace(tmp_out, dst_path)
    finally:
        for _tmp in (tmp_new, tmp_patch):
            if _tmp and _tmp != dst_path:
                try:
                    os.remove(_tmp)
                except OSError:
                    pass
    rep = dict(rep or {})
    rep["edited_pages"] = edited
    rep["rebuild_mode"] = "edited_pages_only"
    rep["patch_pages"] = patch_pages
    rep["rebuilt_pages"] = rebuild_pages
    if patch_rep:
        rep["patch_mode"] = patch_rep.get("patch_mode")
        rep["patched_segments"] = patch_rep.get("patched_segments")
    rep["output_path"] = dst_path
    if store is not None and book_id:
        store.clear_dirty_pages(book_id, edited)
    return rep


def attach_page_geometry(store, book_id, src_path, page_1based):
    """Gan khung (bbox) cho doan cua 1 trang PDF tu lop chu file goc.

    Danh muc dung tu pages cua dot dich khong co toa do; xem truoc bam
    sua can khung. Chi doc 1 trang, khop doan theo dang chuan hoa voi
    khoi chu tren trang, luu lai vao danh muc. Tra so doan gan duoc.
    Doan khong khop (chu trong hinh, scan khong lop chu) giu nguyen
    khong khung — giao dien bao ro sua o danh sach."""
    import fitz
    segs = [s for s in store.list_segments(book_id)
            if int(s.get("page") or 0) == int(page_1based)]
    if not segs or all(s.get("bbox") for s in segs):
        return sum(1 for s in segs if s.get("bbox"))
    blocks = []
    with fitz.open(src_path) as doc:
        if not (1 <= int(page_1based) <= len(doc)):
            return 0
        page = doc[int(page_1based) - 1]
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            lines = []
            for ln in b.get("lines", []):
                txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
                if txt.strip():
                    lines.append(txt.strip())
            text = " ".join(lines).strip()
            if text:
                blocks.append((norm_text(text),
                               [round(float(v), 2) for v in b["bbox"]]))
    if not blocks:
        return 0
    used = set()
    rows = []
    for s in segs:
        if s.get("bbox"):
            continue
        norm = norm_text(s.get("orig") or "")
        best = None
        for i, (bnorm, bbox) in enumerate(blocks):
            if i in used:
                continue
            if bnorm == norm:
                best = i
                break
            if norm and (norm in bnorm or bnorm in norm) and \
                    min(len(norm), len(bnorm)) >= 20:
                if best is None or len(bnorm) < len(blocks[best][0]):
                    best = i
        if best is not None:
            used.add(best)
            row = dict(s)
            row["bbox"] = blocks[best][1]
            rows.append(row)
    if rows:
        store.upsert_segments(book_id, rows)
    return sum(1 for s in segs if s.get("bbox")) + len(rows)


def render_edited_page_pdf(src_path, prev_out, dst_path, translator, opts,
                           page_1based, tesseract_cmd=None):
    """Dung lai dung 1 trang da sua de xem truoc chinh xac (cache-only,
    0 Google/Lens). Trich rieng trang goc, dich cache-only trang do voi
    dung book_id + lech so trang de sua mot cho ap dung dung cho; file
    ra chi 1 trang (cua so xem truoc thay rieng trang do)."""
    import fitz
    from .pdf_translate import translate_pdf_layout
    page_1based = int(page_1based)
    tmp_src = dst_path + ".src1.pdf"
    with fitz.open(src_path) as doc:
        one = fitz.open()
        one.insert_pdf(doc, from_page=page_1based - 1,
                       to_page=page_1based - 1)
        one.save(tmp_src)
        one.close()
    try:
        with translator.cache_only():
            rep = translate_pdf_layout(
                tmp_src, dst_path, translator,
                dict(opts or {}, overwrite=True,
                     _edit_book_id=book_id_for_file(src_path),
                     _page_offset=page_1based - 1), tesseract_cmd)
    finally:
        try:
            os.remove(tmp_src)
        except OSError:
            pass
    rep = dict(rep or {})
    rep["edited_pages"] = [page_1based]
    rep["rebuild_mode"] = "preview_page_only"
    rep["output_path"] = dst_path
    return rep


# -- cong cu trinh sua (ham thuan, kiem duoc khong can giao dien) ---------

def reviewed_stats(segments):
    from .edit_review import yellow_split
    total = len(segments or [])
    done = sum(1 for s in segments or []
               if s.get("reviewed") or s.get("edited"))
    split = yellow_split(segments)
    return {"total": total, "reviewed": done, "yellow": split["total"],
            "real_yellow": split["real"], "label_yellow": split["label"],
            "no_translate": sum(1 for s in segments or []
                                if s.get("status") == "no_translate"),
            "percent": round(100.0 * done / total, 1) if total else 100.0}


def search_segments(segments, query):
    """Tim toan cuon Anh/Viet (khong phan biet hoa thuong, co/khong dau
    deu tim thay ban co dau tuong ung khi go khong dau)."""
    q = str(query or "").strip().lower()
    if not q:
        return list(segments or [])

    def fold(t):
        t = unicodedata.normalize("NFD", str(t or "").lower())
        return "".join(c for c in t if unicodedata.category(c) != "Mn") \
            .replace("đ", "d")
    qf = fold(q)
    return [s for s in segments or []
            if q in (s.get("orig") or "").lower()
            or q in (s.get("trans") or "").lower()
            or qf in fold(s.get("orig"))
            or qf in fold(s.get("trans"))]


def bulk_replace_preview(segments, find, replace, field="trans"):
    """Xem truoc tim-thay thuat ngu toan cuon: so doan + so cho thay.
    Chi dem, khong sua gi."""
    find = str(find or "")
    if not find:
        return {"segments": 0, "occurrences": 0, "hits": []}
    hits = []
    total = 0
    for s in segments or []:
        text = str(s.get(field) or "")
        n = text.count(find)
        if n:
            total += n
            hits.append({"seg_key": s.get("seg_key"), "page": s.get("page"),
                         "count": n,
                         "before": text[:160],
                         "after": text.replace(find, str(replace))[:160]})
    return {"segments": len(hits), "occurrences": total, "hits": hits}


def bulk_replace_apply(store, book_id, segments, find, replace,
                       src="auto", dst="vi"):
    """Ap tim-thay: moi doan bi doi thanh 1 ban sua occurrence (lich su
    day du, hoan tac tung doan / ca lo qua undo_last nhieu lan).
    Tra (so doan, so cho thay, danh sach edit_id)."""
    preview = bulk_replace_preview(segments, find, replace)
    if not preview["segments"]:
        return 0, 0, []
    store.backup_rotate()
    by_key = {s.get("seg_key"): s for s in segments or []}
    edit_ids = []
    for hit in preview["hits"]:
        seg = by_key[hit["seg_key"]]
        if store.page_locked(book_id, seg.get("page")):
            continue  # chuong da khoa: khong sua hang loat vao do
        new_trans = str(seg.get("trans") or "").replace(
            str(find), str(replace))
        edit_ids.append(store.save_edit(
            book_id, seg["orig"], new_trans, scope="occurrence",
            src=src, dst=dst, prev_trans=seg.get("trans") or "",
            reason_code="bulk_replace", page=seg["page"],
            seg_id=seg["seg_id"], role=seg.get("role") or "",
            bbox=seg.get("bbox")))
    return preview["segments"], preview["occurrences"], edit_ids


def bulk_replace_undo(store, edit_ids):
    n = 0
    for edit_id in edit_ids or []:
        if store.delete_edit(edit_id):
            n += 1
    return n


def terminology_table(segments, glossary=None, max_words=8):
    """Bang thuat ngu Anh-Viet tu tu dien + doan ngan da dich/sua on dinh
    (cung goc luon cung dich). Tra [(goc, dich, so lan)] sap theo goc."""
    table = {}
    for term, trans in (glossary or {}).items():
        if str(term).strip() and str(trans).strip():
            table[" ".join(str(term).split())] = (
                " ".join(str(trans).split()), 0)
    counts = {}
    variants = {}
    for s in segments or []:
        orig = " ".join(str(s.get("orig") or "").split())
        trans = " ".join(str(s.get("trans") or "").split())
        if not orig or not trans or orig == trans:
            continue
        if len(orig.split()) > max_words or len(orig) > 80:
            continue
        if s.get("status") in YELLOW_STATUSES:
            continue
        counts[orig] = counts.get(orig, 0) + 1
        variants.setdefault(orig, set()).add(trans)
    for orig, trans_set in variants.items():
        if len(trans_set) == 1 and orig not in table:
            table[orig] = (next(iter(trans_set)), counts[orig])
        elif orig in table:
            table[orig] = (table[orig][0], counts[orig])
    return sorted((o, t, n) for o, (t, n) in table.items())


def consistency_issues(segments):
    """Kiem nhat quan: cung doan goc nhieu ban dich khac nhau; cung
    thuat ngu ngan dich khac nhau. Tra danh sach nhom can chot mot ban."""
    groups = {}
    for s in segments or []:
        orig = " ".join(str(s.get("orig") or "").split())
        trans = " ".join(str(s.get("trans") or "").split())
        if not orig or not trans or orig == trans:
            continue
        groups.setdefault(orig, {}).setdefault(trans, []).append(s)
    issues = []
    for orig, variants in groups.items():
        if len(variants) > 1:
            issues.append({
                "orig": orig,
                "variants": sorted(
                    ({"trans": t, "count": len(segs),
                      "pages": sorted({x["page"] for x in segs})}
                     for t, segs in variants.items()),
                    key=lambda v: -v["count"])})
    issues.sort(key=lambda i: -sum(v["count"] for v in i["variants"]))
    return issues


def consistency_resolve(store, book_id, segments, orig, chosen_trans,
                        src="auto", dst="vi"):
    """Chot mot ban dich cho moi cho giong het (scope identical)."""
    return store.save_edit(book_id, orig, chosen_trans, scope="identical",
                           src=src, dst=dst, reason_code="consistency")


def export_yellow_list(segments, path, fmt="txt"):
    """Xuat/in danh sach cho vang (txt/csv/html in duoc)."""
    yellows = [s for s in segments or []
               if s.get("status") in YELLOW_STATUSES]
    if fmt == "csv":
        import csv
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Trang", "Vai trò", "Lý do", "Bản gốc", "Bản dịch"])
            for s in yellows:
                w.writerow([s["page"], s.get("role") or "",
                            reason_vi(s.get("reason_code")),
                            s.get("orig") or "", s.get("trans") or ""])
    elif fmt == "html":
        import html as _html
        rows = "".join(
            f"<tr><td>{s['page']}</td><td>{_html.escape(reason_vi(s.get('reason_code')))}</td>"
            f"<td>{_html.escape(s.get('orig') or '')}</td>"
            f"<td>{_html.escape(s.get('trans') or '')}</td></tr>"
            for s in yellows)
        with open(path, "w", encoding="utf-8") as f:
            f.write("<!doctype html><html lang=\"vi\"><meta charset=\"utf-8\">"
                    "<title>Danh sách chỗ vàng</title>"
                    "<style>body{font-family:sans-serif}table{border-collapse:collapse}"
                    "td,th{border:1px solid #999;padding:6px;vertical-align:top}"
                    "@media print{button{display:none}}</style>"
                    f"<h1>Danh sách chỗ vàng ({len(yellows)} chỗ)</h1>"
                    "<button onclick=\"window.print()\">In</button>"
                    "<table><tr><th>Trang</th><th>Lý do</th><th>Bản gốc</th>"
                    f"<th>Bản dịch</th></tr>{rows}</table></html>")
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"Danh sách chỗ vàng ({len(yellows)} chỗ)\n\n")
            for s in yellows:
                f.write(f"Trang {s['page']} · "
                        f"{reason_vi(s.get('reason_code'))}\n"
                        f"  Gốc: {s.get('orig') or ''}\n"
                        f"  Dịch: {s.get('trans') or ''}\n\n")
    return len(yellows)


def export_notes(store, book_id, segments, path):
    """Ghi chu ca nhan theo doan, xuat rieng (khong vao file dich)."""
    notes = store.notes(book_id)
    by_key = {s.get("seg_key"): s for s in segments or []}
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"Ghi chú cá nhân ({len(notes)} ghi chú)\n\n")
        for seg_key in sorted(notes, key=lambda k: (
                int(k.split(":")[0]) if k.split(":")[0].isdigit() else 0, k)):
            seg = by_key.get(seg_key) or {}
            f.write(f"Trang {seg.get('page', '?')} · "
                    f"{' '.join(str(seg.get('orig') or '').split())[:80]}\n"
                    f"  {notes[seg_key]}\n\n")
    return len(notes)


def personal_toc(store, book_id, segments):
    """Muc luc ca nhan tu dau trang + tieu de da danh dau."""
    by_key = {s.get("seg_key"): s for s in segments or []}
    out = []
    for b in store.bookmarks(book_id):
        seg = by_key.get(b["seg_key"]) or {}
        out.append({"page": b["page"], "seg_key": b["seg_key"],
                    "title": b.get("title") or
                    " ".join(str(seg.get("trans") or
                                 seg.get("orig") or "").split())[:90]})
    return out


def export_terminology(segments, path, glossary=None):
    rows = terminology_table(segments, glossary)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        import csv
        w = csv.writer(f)
        w.writerow(["Thuật ngữ gốc", "Bản dịch", "Số lần"])
        w.writerows(rows)
    return len(rows)


def export_glossary_json(glossary, path, specialty="general"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"specialty": specialty, "terms": dict(glossary or {})},
                  f, ensure_ascii=False, indent=1)
    return len(glossary or {})


def import_glossary_json(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("terms"), dict):
        return data.get("specialty") or "general", dict(data["terms"])
    if isinstance(data, dict):
        return "general", dict(data)
    return "general", {}


def compare_exports(path_a, path_b):
    """So hai ban xuat PDF theo trang/doan lop chu: doan chi co o A/B,
    doan doi chu. Tra dict thong ke + danh sach khac biet (gioi han
    500 dong dau, tong so van dem du)."""
    import fitz

    def page_texts(path):
        pages = []
        with fitz.open(path) as doc:
            for page in doc:
                blocks = []
                for b in page.get_text("blocks"):
                    if len(b) > 6 and b[6] == 0:
                        text = " ".join(str(b[4]).split())
                        if text:
                            blocks.append(text)
                pages.append(blocks)
        return pages

    a_pages, b_pages = page_texts(path_a), page_texts(path_b)
    diffs = []
    total_diff = 0
    for i in range(max(len(a_pages), len(b_pages))):
        a = a_pages[i] if i < len(a_pages) else []
        b = b_pages[i] if i < len(b_pages) else []
        if a == b:
            continue
        from collections import Counter
        ca, cb = Counter(a), Counter(b)
        for text in (ca - cb):
            total_diff += ca[text] - cb[text]
            if len(diffs) < 500:
                diffs.append({"page": i + 1, "side": "A", "text": text[:200]})
        for text in (cb - ca):
            total_diff += cb[text] - ca[text]
            if len(diffs) < 500:
                diffs.append({"page": i + 1, "side": "B", "text": text[:200]})
    return {"pages_a": len(a_pages), "pages_b": len(b_pages),
            "diff_blocks": total_diff, "diffs": diffs}


def export_phone_html(segments, path, title="Bản dịch"):
    """Xuat doc dien thoai man hinh nho: HTML mot cot, chu to, cho vang
    to vang, ghi chu/dau trang hien ro. Mo bang trinh duyet dien thoai."""
    import html as _html
    parts = ["<!doctype html><html lang=\"vi\"><head><meta charset=\"utf-8\">"
             "<meta name=\"viewport\" content=\"width=device-width,"
             "initial-scale=1\">"
             f"<title>{_html.escape(title)}</title><style>"
             "body{font-family:sans-serif;margin:0 auto;max-width:42em;"
             "padding:1em;line-height:1.65;font-size:19px}"
             "h2{font-size:1.05em;color:#555;margin:1.4em 0 .4em}"
             ".y{background:#fff3a0}.note{color:#555;font-style:italic}"
             ".orig{color:#666;font-size:.88em}img{max-width:100%}"
             "@media(prefers-color-scheme:dark){body{background:#111;"
             "color:#eee}.y{background:#665c00;color:#fff}}"
             "</style></head><body>"
             f"<h1>{_html.escape(title)}</h1>"]
    cur_page = None
    for s in segments or []:
        if s["page"] != cur_page:
            cur_page = s["page"]
            parts.append(f"<h2>Trang {cur_page}</h2>")
        cls = " class=\"y\"" if s.get("status") in YELLOW_STATUSES else ""
        mark = "🔖 " if s.get("bookmarked") else ""
        parts.append(f"<p{cls}>{mark}{_html.escape(s.get('trans') or '')}</p>")
        if s.get("status") in YELLOW_STATUSES:
            parts.append(
                f"<p class=\"orig\">Gốc: {_html.escape(s.get('orig') or '')}"
                f" · {_html.escape(reason_vi(s.get('reason_code')))}</p>")
        if s.get("note"):
            parts.append(
                f"<p class=\"note\">Ghi chú: {_html.escape(s['note'])}</p>")
    parts.append("</body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    return len(segments or [])


def compress_pdf(src_path, dst_path, garbage=3, deflate=True,
                 deflate_images=False, check_pages=5):
    """Nen PDF dung lai khong mat chat luong: garbage/deflate cua MuPDF
    (khong doi noi dung/anh). Do kich thuoc + thoi gian + kiem render
    giong het tren mau trang. Tra dict so do."""
    import fitz
    t0 = time.time()
    size_before = os.path.getsize(src_path)
    with fitz.open(src_path) as doc:
        total = len(doc)
        sample = sorted({0, total // 2, total - 1} |
                        set(range(min(check_pages, total))))
        hashes_before = {}
        for pno in sample:
            pix = doc[pno].get_pixmap(matrix=fitz.Matrix(0.7, 0.7),
                                      alpha=False)
            hashes_before[pno] = hashlib.md5(pix.tobytes("png")).hexdigest()
        doc.save(dst_path, garbage=int(garbage), deflate=bool(deflate),
                 deflate_images=bool(deflate_images))
    identical = True
    with fitz.open(dst_path) as doc:
        if len(doc) != total:
            identical = False
        else:
            for pno, h in hashes_before.items():
                pix = doc[pno].get_pixmap(matrix=fitz.Matrix(0.7, 0.7),
                                          alpha=False)
                if hashlib.md5(pix.tobytes("png")).hexdigest() != h:
                    identical = False
                    break
    size_after = os.path.getsize(dst_path)
    return {"size_before": size_before, "size_after": size_after,
            "saved_percent": round(100.0 * (1 - size_after /
                                            max(1, size_before)), 1),
            "seconds": round(time.time() - t0, 2), "pages": total,
            "render_identical_sample": identical,
            "garbage": int(garbage), "deflate": bool(deflate),
            "deflate_images": bool(deflate_images)}
