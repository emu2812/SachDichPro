"""1.6.8.6 lane B: backend dung chung (uoc luong truoc dot, lich nhieu ngay,
kiem tra truoc, sao luu TM/user-edits, bao cao chat luong 1 trang, preset,
hang doi uu tien + nho cai dat theo file, changelog).

Chi logic thuan/file, khong GUI, khong mang. GUI goi cac ham nay va hien
thong bao tieng Viet; moi ham loi thi tra ket qua an toan, khong hong dot.
"""
import datetime
import hashlib
import json
import math
import os
import shutil
import sqlite3
import time
import zipfile

CHARS_PER_PAGE_EST = 3500
BATCH_CHARS_EST = 4400  # 1.6.8.8 lo day hon


# ---------------------------------------------------------------- uoc luong
def estimate_job(pages=0, chars=None, slow_pace=False, pace_level="careful",
                 session_budget=100000, day_budget=250000, day_used=0,
                 rest_min=45):
    """Uoc luong truoc dot: trang/ky tu/luot goi/thoi gian theo nhip +
    ngan sach ngay con lai + lich nhieu ngay. So uoc tinh, khong hua."""
    pages = max(0, int(pages or 0))
    chars = int(chars) if chars else pages * CHARS_PER_PAGE_EST
    chars = max(0, chars)
    calls = int(math.ceil(chars / BATCH_CHARS_EST)) if chars else 0
    if slow_pace:
        gap = 8.0 if pace_level == "faster" else 12.0
        rests = max(0, (pages - 1) // 20) if pages else 0
        rest_s = rests * 240.0
    else:
        gap, rest_s = 5.0, 0.0
    # Thoi gian dich = khoang cach giua cac luot + nghi nhip cham; chua ke
    # OCR/ghi file (noi ro la uoc luong phan goi Google).
    translate_s = max(0.0, (calls - 1) * gap) + rest_s if calls else 0.0
    day_remaining = max(0, int(day_budget) - int(day_used)) if day_budget else None
    sessions = int(math.ceil(chars / session_budget)) if chars and session_budget else 0
    days = int(math.ceil(chars / day_budget)) if chars and day_budget else 0
    return {
        "pages": pages, "chars": chars, "calls": calls, "gap_s": gap,
        "translate_s": translate_s, "sessions": sessions, "days": days,
        "day_used": int(day_used or 0), "day_budget": int(day_budget or 0),
        "day_remaining": day_remaining,
        "exceeds_day_remaining": bool(day_remaining is not None and chars > day_remaining),
        "rest_min": int(rest_min or 45),
        "schedule": multi_day_schedule(chars, session_budget, day_budget,
                                       day_used, rest_min),
    }


def multi_day_schedule(chars, session_budget=100000, day_budget=250000,
                       day_used=0, rest_min=45, start=None):
    """Lich sach dai nhieu ngay theo ngan sach ngay: moi ngay toi da
    day_budget ky tu (ngay dau tru phan da dung), trong ngay chia phien
    session_budget nghi rest_min phut. Tra danh sach phien du kien."""
    chars = max(0, int(chars or 0))
    if not chars or not session_budget or not day_budget:
        return []
    start = start or datetime.datetime.now()
    out, left, day_off = [], chars, 0
    while left > 0 and day_off < 60:
        cap = day_budget - (int(day_used or 0) if day_off == 0 else 0)
        if cap <= 0:
            day_off += 1
            continue
        today = min(left, cap)
        sess = int(math.ceil(today / session_budget))
        out.append({
            "day_offset": day_off,
            "date": (start + datetime.timedelta(days=day_off)).strftime("%Y-%m-%d"),
            "chars": today, "sessions": sess,
            "rest_min_between": int(rest_min or 45),
            "auto_continue": True,
        })
        left -= today
        day_off += 1
    return out


def session_report(est, done_pages=0, total_pages=0, chars_done=0,
                   calls_done=0, blocked=0, when=None):
    """Bao cao 1 phien (lich nhieu ngay): so that da lam + con lai uoc tinh."""
    when = when or datetime.datetime.now()
    return {
        "at": when.strftime("%Y-%m-%d %H:%M"),
        "done_pages": int(done_pages or 0), "total_pages": int(total_pages or 0),
        "chars_done": int(chars_done or 0), "calls_done": int(calls_done or 0),
        "blocked": int(blocked or 0),
        "estimate": {k: (est or {}).get(k) for k in
                     ("pages", "chars", "calls", "days", "day_remaining")},
    }


# ---------------------------------------------------------------- Office
def estimate_office_pages(path):
    """Uoc luong 'trang' file Office de tinh ngan sach/nhip (truoc day tinh
    1 trang cho ca file -> file 300 trang Word khong bao gio nghi/cham tran).
    docx: doan/40; xlsx: o co chu/800; pptx: so slide. Loi -> 1."""
    try:
        ext = os.path.splitext(str(path))[1].lower()
        if ext == ".pptx":
            with zipfile.ZipFile(path) as z:
                n = sum(1 for x in z.namelist()
                        if x.startswith("ppt/slides/slide") and x.endswith(".xml"))
            return max(1, n)
        if ext == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            paras = xml.count("<w:p ") + xml.count("<w:p>")
            return max(1, int(math.ceil(paras / 40.0)))
        if ext == ".xlsx":
            with zipfile.ZipFile(path) as z:
                cells = 0
                for name in z.namelist():
                    if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                        cells += z.read(name).decode("utf-8", "ignore").count("<c ")
            return max(1, int(math.ceil(cells / 800.0)))
    except Exception:  # noqa: BLE001
        pass
    return 1


def estimate_office_chars(path):
    """Ky tu chu trong file Office (uoc luong tu XML, khong mo Office)."""
    try:
        ext = os.path.splitext(str(path))[1].lower()
        total = 0
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if ext == ".docx" and name.startswith("word/") and name.endswith(".xml"):
                    total += len(z.read(name))
                elif ext == ".xlsx" and name in ("xl/sharedStrings.xml",):
                    total += len(z.read(name))
                elif ext == ".pptx" and name.startswith("ppt/slides/slide"):
                    total += len(z.read(name))
        # XML dai hon chu that ~3-5 lan; lay 1/4 lam uoc luong bao thu.
        return max(0, total // 4)
    except Exception:  # noqa: BLE001
        return 0


# ---------------------------------------------------------------- preflight
def preflight(path, max_pages=6):
    """Kiem tra truoc khi dich: file hong / co mat khau / xoay / mo /
    nguy co vang cao. Chi doc, khong sua file. Tra dict + warnings [ma]."""
    res = {"path": str(path), "ok": True, "warnings": [], "pages": 0,
           "password": False, "damaged": False, "rotated_pages": 0,
           "blurry_pages": 0, "scan_pages": 0, "yellow_risk": "low"}
    ext = os.path.splitext(str(path))[1].lower()
    if not os.path.exists(path):
        res.update(ok=False, damaged=True)
        res["warnings"].append("missing")
        return res
    if ext in (".docx", ".xlsx", ".pptx"):
        try:
            with zipfile.ZipFile(path) as z:
                bad = z.testzip()
            if bad:
                res.update(ok=False, damaged=True)
                res["warnings"].append("damaged")
        except Exception:  # noqa: BLE001
            res.update(ok=False, damaged=True)
            res["warnings"].append("damaged")
        return res
    if ext != ".pdf":
        return res
    try:
        import fitz
        doc = fitz.open(path)
    except Exception:  # noqa: BLE001
        res.update(ok=False, damaged=True)
        res["warnings"].append("damaged")
        return res
    try:
        res["pages"] = len(doc)
        if doc.needs_pass:
            res["password"] = True
            res["warnings"].append("password")
            return res
        n = min(len(doc), max(1, int(max_pages)))
        idx = sorted({0, len(doc) - 1} | {int(i * len(doc) / n) for i in range(n)})
        for i in idx:
            page = doc[i]
            if page.rotation:
                res["rotated_pages"] += 1
            text = page.get_text("text").strip()
            imgs = page.get_images(full=True)
            if len(text) < 40 and imgs:
                res["scan_pages"] += 1
                # Mo: do bien thien gradient cua anh trang thu nho.
                try:
                    pix = page.get_pixmap(dpi=60, colorspace=fitz.csGRAY)
                    w, h, s = pix.width, pix.height, pix.samples
                    diffs = [abs(s[y * w + x] - s[y * w + x - 1])
                             for y in range(0, h, 3) for x in range(1, w, 3)]
                    sharp = sum(diffs) / max(1, len(diffs))
                    if sharp < 2.0:
                        res["blurry_pages"] += 1
                except Exception:  # noqa: BLE001
                    pass
        if res["rotated_pages"]:
            res["warnings"].append("rotated")
        if res["blurry_pages"]:
            res["warnings"].append("blurry")
        frac = res["scan_pages"] / max(1, len(idx))
        if res["blurry_pages"] or frac >= 0.8:
            res["yellow_risk"] = "high"
            res["warnings"].append("high_yellow_risk")
        elif frac >= 0.4:
            res["yellow_risk"] = "medium"
    finally:
        doc.close()
    return res


# ---------------------------------------------------------------- sao luu
BACKUP_FILES = ("translate_cache.db", "user_edits.db")
# 1.6.8.8 A1: sao luu ca dot dang do + cai dat/tu dien + nhan dien sach,
# khoi phuc la tiep dung cho, khong mat tien do.
BACKUP_STATE_FILES = ("settings.json", "paused_job.json", "range_done.json",
                      "known_books.json", "history.json")


def _sqlite_ok(path):
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return False


def backup_databases(base_dir, backup_dir=None, keep=7, today=None):
    """Sao luu xoay vong hang ngay TM + user_edits (dinh dang thu muc:
    backup-YYYYMMDD/<file> + manifest.json). Cung ngay da co -> khong lam
    lai. Chi sao file ton tai va doc duoc; giu `keep` ban moi nhat."""
    backup_dir = backup_dir or os.path.join(base_dir, "backups")
    today = today or datetime.date.today().isoformat()
    dest = os.path.join(backup_dir, f"backup-{today.replace('-', '')}")
    if os.path.isdir(dest) and os.path.exists(os.path.join(dest, "manifest.json")):
        return {"dir": dest, "created": False, "files": []}
    os.makedirs(dest, exist_ok=True)
    files = []
    for name in BACKUP_FILES:
        src = os.path.join(base_dir, name)
        if os.path.exists(src) and _sqlite_ok(src):
            shutil.copy2(src, os.path.join(dest, name))
            files.append(name)
    for name in BACKUP_STATE_FILES:
        src = os.path.join(base_dir, name)
        if os.path.exists(src):
            try:
                with open(src, encoding="utf-8") as fh:
                    json.load(fh)
            except Exception:  # noqa: BLE001 - file hong khong sao luu
                continue
            shutil.copy2(src, os.path.join(dest, name))
            files.append(name)
    manifest = {"date": today, "files": files, "format": 1,
                "created_at": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    # Xoay vong: xoa ban cu hon keep.
    try:
        dirs = sorted(d for d in os.listdir(backup_dir)
                      if d.startswith("backup-") and
                      os.path.isdir(os.path.join(backup_dir, d)))
        for old in dirs[:-keep] if keep > 0 else []:
            shutil.rmtree(os.path.join(backup_dir, old), ignore_errors=True)
    except OSError:
        pass
    return {"dir": dest, "created": True, "files": files}


def list_backups(backup_dir):
    out = []
    try:
        for d in sorted(os.listdir(backup_dir), reverse=True):
            man = os.path.join(backup_dir, d, "manifest.json")
            if d.startswith("backup-") and os.path.exists(man):
                with open(man, encoding="utf-8") as fh:
                    m = json.load(fh)
                out.append({"dir": os.path.join(backup_dir, d), **m})
    except (OSError, ValueError):
        pass
    return out


def restore_backup(base_dir, backup_dir_path):
    """Khoi phuc mot cham: kiem tra sqlite ban sao luu truoc, sao luu ban
    hien tai vao pre-restore-<ts> roi moi ghi de. Tra danh sach file da
    khoi phuc; loi kiem tra -> khong dung gi, tra []."""
    restored = []
    for name in BACKUP_FILES:
        src = os.path.join(backup_dir_path, name)
        if os.path.exists(src) and not _sqlite_ok(src):
            return []
    for name in BACKUP_STATE_FILES:
        src = os.path.join(backup_dir_path, name)
        if os.path.exists(src):
            try:
                with open(src, encoding="utf-8") as fh:
                    json.load(fh)
            except Exception:  # noqa: BLE001
                return []
    pre = os.path.join(base_dir, "backups",
                       "pre-restore-" + time.strftime("%Y%m%d%H%M%S"))
    os.makedirs(pre, exist_ok=True)
    for name in BACKUP_FILES + BACKUP_STATE_FILES:
        src = os.path.join(backup_dir_path, name)
        if not os.path.exists(src):
            continue
        dst = os.path.join(base_dir, name)
        if os.path.exists(dst):
            shutil.copy2(dst, os.path.join(pre, name))
        tmp = dst + ".restore-tmp"
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        restored.append(name)
    return restored


# ---------------------------------------------------------------- bao cao
def quality_report(report=None, pages=None, calls=None, phase_times=None):
    """Bao cao chat luong 1 trang (backend): doan giu nguyen/gan khop/vang
    theo ly do, luot goi, thoi gian tung pha. Khong chua noi dung sach."""
    report = report or {}
    reasons = {}
    kept = near = yellow = 0
    for p in pages or []:
        kept += int(p.get("failed_paras") or 0)
        near += int(p.get("needs_review") or 0)
        for w in p.get("warnings") or []:
            reasons[str(w)[:80]] = reasons.get(str(w)[:80], 0) + 1
        yellow += len(p.get("low_words") or [])
    for k, v in (report.get("failure_reasons") or {}).items():
        reasons[str(k)] = reasons.get(str(k), 0) + int(v or 0)
    return {
        "pages": len(pages or []),
        "kept_original_segments": kept or int(report.get("failed_blocks") or 0),
        "near_match_segments": near,
        "yellow_spots": yellow or int(report.get("yellow_spots") or 0),
        "yellow_by_reason": reasons,
        "calls": dict(calls or {}),
        "phase_times_s": {k: round(float(v), 2)
                          for k, v in (phase_times or {}).items()},
        "pages_reused": int(report.get("pages_reused") or 0),
    }


def write_quality_report(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    return path


# ---------------------------------------------------------------- preset
PRESETS = {
    "medical": {"specialty": "medical", "medical_glossary": True,
                "slow_pace_long_book": True, "picture_text_redraw": True},
    "novel": {"specialty": "general", "medical_glossary": False,
              "slow_pace_long_book": False, "picture_text_redraw": False},
    "scan": {"specialty": "general", "ocr_careful": True,
             "slow_pace_long_book": True, "picture_text_redraw": True},
    "office": {"specialty": "general", "medical_glossary": False,
               "slow_pace_long_book": False, "picture_text_redraw": True},
}


def apply_preset(settings, name):
    """Ap preset theo loai sach len settings (chi khoa cua preset; cac lua
    chon khac cua user giu nguyen). Tra settings moi (khong sua ban goc)."""
    patch = PRESETS.get(name)
    if not patch:
        return dict(settings or {})
    out = dict(settings or {})
    out.update(patch)
    out["preset"] = name
    return out


# ---------------------------------------------------------------- hang doi
def file_key(path):
    try:
        st = os.stat(path)
        raw = f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        raw = os.path.abspath(str(path))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def order_queue(files, priorities=None):
    """Hang doi nhieu sach: uu tien cao truoc, cung uu tien giu thu tu
    user da xep (on dinh). priorities: {path: int}."""
    priorities = priorities or {}
    return [f for _i, f in sorted(
        enumerate(files or []),
        key=lambda t: (-int(priorities.get(t[1], 0) or 0), t[0]))]


def remember_file_settings(store, path, opts, keys=("src_lang", "dst_lang",
                                                   "specialty", "page_range")):
    store = dict(store or {})
    store[file_key(path)] = {k: (opts or {}).get(k) for k in keys
                             if (opts or {}).get(k) is not None}
    return store


def recall_file_settings(store, path):
    return dict((store or {}).get(file_key(path)) or {})


# ---------------------------------------------------------------- changelog
CHANGELOG = {
    "1.6.9.5": [
        "Nhận diện bìa/mục lục/chỉ mục/tài liệu tham khảo/thân sách: chưa chắc thì dịch như thân sách; tài liệu tham khảo chắc chắn giữ nguyên gốc, đếm rõ, không tô vàng lỗi, không gửi Google.",
        "Kiểm bảng nối trang, chú thích nối trang/cột, dấu chú thích mồ côi và hộp kiến thức: chỗ lệch tô vàng kèm lý do, liệt kê trong danh sách soát của trình sửa.",
        "Sau xuất kiểm đích link nội bộ và mục lục PDF: đích sai/mất sửa an toàn theo trang gốc, đích hỏng liệt kê để soát, không chặn file ra.",
        "Giao diện không thêm điều khiển mới; vẫn chỉ Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên.",
    ],
    "1.6.9.4": [
        "Phát hiện chữ Anh còn sót, kiểm phủ định/điều kiện/phạm vi, ngoặc và cặp số–đơn vị: chỗ lệch tô vàng kèm lý do tiếng Việt, không thêm lượt Google/Lens.",
        "Danh sách soát riêng thuốc/liều: lệch đơn vị/liều/đường dùng/tần suất xếp lên đầu kèm bản gốc và bản dịch, bấm nhảy tới đoạn.",
        "Tại chỗ vàng có gợi ý thuật ngữ từ từ điển cuốn, bấm để thay hoặc chèn; không bấm thì không đổi chữ, sửa tay luôn thắng.",
        "Giao diện bỏ nút trùng ở màn hình chính và trình sửa; vẫn chỉ Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên.",
    ],
    "1.6.9.3": [
        "Học ngưỡng chặn từ sổ số liệu và gợi ý ngân sách thận trọng (chỉ đổi khi bạn bấm Áp dụng gợi ý).",
        "Đoạn Google trả lời hỏng được chia riêng theo câu gửi lại, không gửi lại cả trang.",
        "Gom lô theo chương đầy hơn, ít lượt Google hơn; ảnh rất lớn gửi Lens thu nhỏ vừa rõ.",
        "Google chậm bất thường thì nghỉ ngắn 90 giây rồi tự dịch tiếp; nhịp gửi giữ nguyên.",
    ],
    "1.6.9.2": [
        "Office kiểm kỹ sau dịch: Word giữ đầu/chân trang, bảng, hình, phông và dấu tiếng Việt; Excel giữ nguyên công thức, số, ngày và tên sheet — chỗ lệch tô vàng và liệt kê Cần soát, không bao giờ chặn file ra.",
        "Ghi chú và bình luận trong Word/Excel/PowerPoint được dịch tại chỗ; chỗ chưa dịch được tô vàng và đếm rõ.",
        "PowerPoint chống tràn từng khung: chữ dài tự thu nhỏ/xuống dòng trong khung gốc, tràn hết mức thì tô vàng cả khung và liệt kê từng trang chiếu, kể cả ghi chú thuyết trình.",
        "Dịch ưu tiên một phần: chuột phải file Office chọn sheet/trang chiếu/chương dịch trước, phần còn lại giữ gốc tô vàng và đếm rõ; dịch tiếp sau lấy phần đã dịch từ bộ nhớ, không gọi Google lại. Tuỳ chọn kiểm tra bằng Word/Excel thật ở Cài đặt > Nâng cao (mặc định tắt).",
    ],
    "1.6.9.1": [
        "Kiểm bảng đúng ô, công thức/ký hiệu Hy Lạp/chỉ số và chú thích, số Hình/Bảng khớp toàn sách; chỗ lệch liệt kê để soát, bấm nhảy tới đoạn.",
        "Ảnh chụp hai trang sách được tách thành hai trang đọc và dịch riêng khi chắc chắn; ảnh gốc giữ nguyên.",
        "Trang trắng và trang trùng bỏ qua trước Lens/Google kèm lý do, vẫn giữ trong file kết quả, không tốn lượt gọi.",
        "Giao diện rà bỏ mục trùng lặp; vẫn chỉ Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên.",
    ],
    "1.6.9.0": [
        "Đoạn trùng lặp trong sách dùng lại bản dịch; sửa tay một chỗ áp cho mọi chỗ giống hệt, không gửi Google lại.",
        "Trang quét/Lens kém được xếp hạng kèm lý do để soát trước; câu cắt qua cột/trang được nối đúng thứ tự đọc, chỗ chưa chắc được báo soát.",
        "Nhãn chữ trong hình được đối chiếu đủ/thiếu kèm trang và khung; nhãn thiếu giữ gốc và tô vàng, không mất lặng lẽ.",
        "Trang/ảnh quét nghiêng được chỉnh thẳng trước khi Lens đọc khi góc chắc chắn, bản gốc giữ nguyên; giao diện bỏ mục trùng lặp, vẫn chỉ Lens đọc và Google dịch.",
    ],
    "1.6.8.9": [
        "Trình sửa học từ chỗ bạn sửa tay, kiểm nhất quán thuật ngữ, tìm–thay toàn cuốn, dọn dấu câu/khoảng trắng, danh sách viết tắt và tên riêng giữ nguyên.",
        "Đoạn khó, nhảy theo trang in/chương, phiên soát tiếp nối kèm ước lượng thời gian, kiểm dấu/phông/tràn khung trước xuất, sao lưu và hoàn tác cả phiên sửa.",
        "Gộp nhiều PDF chương thành một sách, tách sách theo mục lục hoặc khoảng trang, mẫu xuất đọc/in/học/chia sẻ nhẹ và nén ảnh quét PDF.",
        "Kiểm Hình/Bảng được nhắc, kiểm liên tục trang in/chương trước khi dịch, kiểm bản xuất so gốc, dấu trang chương; menu gọn hơn, vẫn chỉ Lens đọc và Google dịch.",
    ],
    "1.6.8.8": [
        "Sửa bản dịch ngay cả khi sách dịch dở: soát chỗ vàng bằng bàn phím, nhãn giống hệt soát một lần, báo cáo chất lượng bấm nhảy tới chỗ sửa, trang cần soát trước, khoá chương, dải trạng thái từng trang, gộp/tách/sắp lại khối và đánh dấu không cần dịch.",
        "Sao lưu/khôi phục, ưu tiên hàng đợi, dịch tiếp sách dở không dịch lại, ưu tiên/xuất một chương, lượng Google hôm nay và ngày dự kiến xong ngay trên màn hình chính.",
        "Nút Dịch tiếp hôm nay, cảnh báo ổ đĩa, dọn bộ nhớ đệm an toàn, sao lưu trước cập nhật và quay lại bản cũ, lịch nhiều ngày, bảng trạng thái Google chặn và kiểm tra nhanh trước khi dịch.",
        "Xuất file đã dịch tái dùng dòng chữ trong hình đã liệt kê, không đọc lại khi đã có bản lưu; nhịp gửi Google an toàn giữ nguyên.",
    ],
    "1.6.8.7": [
        "Sửa tay trong trình sửa không còn bị mất hay thoái lui khi xuất lại; đoạn đã sửa hết vàng thật trong file xuất.",
        "Lưu hoặc bấm trang trong trình sửa không còn xoá trạng thái tối/phông/song ngữ; điều hướng Alt+mũi tên chạy tiếp bình thường.",
        "Cửa sổ chính và trình sửa co giãn theo bề ngang màn hình, nút Chỗ vàng và các nút công cụ không còn bị cắt ở 125% hay màn hình hẹp.",
        "Xuất lại sau khi sửa vài chỗ và Xuất file đã dịch lần đầu nhanh hơn nhiều nhờ tái dùng trang đã kiểm, vẫn không gọi thêm Google/Lens.",
    ],
    "1.6.8.6": [
        "Xuất file đã dịch nhanh hơn: trang đã kiểm xong được dùng lại, tiến độ và thời gian còn lại đúng theo khoảng trang xuất.",
        "Bấm Tiếp tục khi chạm ngân sách không còn vượt trần ngày âm thầm; vượt trần được báo rõ số đã dùng và giới hạn của phiên đó.",
        "Ô xác minh Google hết giờ mà chưa được tích không còn bị tính như Google chặn vì khối lượng.",
        "Thêm lựa chọn nhịp chậm nhanh hơn một chút (mặc định vẫn giữ nhịp cũ), ước lượng trước đợt, kiểm tra file trước khi dịch, sao lưu tự động bộ nhớ dịch và bản sửa, báo cáo chất lượng, preset theo loại sách và hàng đợi ưu tiên.",
    ],
}


def changelog_for(version, last_seen):
    """Tra noi dung changelog neu version moi hon lan da xem, else []."""
    if not version or version == last_seen:
        return []
    return list(CHANGELOG.get(str(version)) or [])
