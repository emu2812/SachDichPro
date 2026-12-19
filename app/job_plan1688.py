"""1.6.8.8 lane B: ke hoach dot dich / sach dai (logic thuan + file).

Gom: nhan dien sach dich do theo noi dung (R2-1), chuong tu muc luc
(R2-2), ngan sach Google hom nay + ngay du kien xong (R2-3), uoc luong
dia/dung luong xuat (R2-4), "Dich tiep hom nay" (R3-1), don dem an toan
(R3-4), sao luu truoc cap nhat + quay lai (R3-5), lich nhieu ngay + bao
buoi sang (C4), tu sao luu ban sua/tu dien (C5).

Khong GUI, khong mang, khong goi Google/Lens. Moi ghi file deu nguyen tu
(file tam + fsync + os.replace) va giu ban .bak cua trang thai dot dich
de mat dien giua luc ghi van doc duoc ban truoc.
"""
import datetime
import hashlib
import json
import math
import os
import shutil
import sqlite3
import time

REGISTRY_NAME = "known_books.json"
CHARS_PER_PAGE = 3200
# Thu muc dem duoc phep don (du lieu dung lai duoc tu ban dich da luu).
SAFE_CACHE_SUBDIRS = ("lens_memo", "lens_raw", "page_build", "pic_redraw",
                      "img_pdf", "word_maps", "word_struct")
# Tuyet doi khong bao gio don: ban dich, ban sua, tu dien/cai dat, dot do.
PROTECTED_NAMES = {
    "translate_cache.db", "user_edits.db", "settings.json",
    "paused_job.json", "range_done.json", REGISTRY_NAME, "history.json",
    "google_volume.jsonl", "daily_stats.json",
}
BACKUP_STATE_FILES = ("settings.json", "paused_job.json", "range_done.json",
                      REGISTRY_NAME, "history.json", "user_fixes.json",
                      "word_corrections.json")
BACKUP_DB_FILES = ("translate_cache.db", "user_edits.db")


# ------------------------------------------------------------------ tien ich
def _atomic_write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return default


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sqlite_backup(src, dst):
    """Sao luu SQLite nhat quan ke ca khi dang mo (backup API), kiem tra
    quick_check ban sao. Tra True/False, khong raise."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        tmp = dst + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            out = sqlite3.connect(tmp)
            try:
                con.backup(out)
            finally:
                out.close()
        finally:
            con.close()
        chk = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        try:
            ok = chk.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            chk.close()
        if not ok:
            os.remove(tmp)
            return False
        os.replace(tmp, dst)
        return True
    except Exception:  # noqa: BLE001
        return False


def _sqlite_ok(path):
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return False


def fmt_bytes(n):
    n = max(0, int(n or 0))
    for unit, div in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= div:
            return f"{n / div:.1f} {unit}".replace(".", ",")
    return f"{n} B"


def fmt_chars(n):
    return f"{int(n or 0):,}".replace(",", ".")


# ------------------------------------------------------- R2-1 nhan dien sach
def file_identity(path):
    """Dinh danh theo NOI DUNG: kich thuoc + bam dau/giua/cuoi + so trang
    PDF. Doi ten/di chuyen van cung mot cuon; cung ten khac noi dung thi
    khac dinh danh. Tra dict (book_id rong neu khong doc duoc file)."""
    out = {"book_id": "", "path": os.path.abspath(str(path or "")),
           "name": os.path.basename(str(path or "")), "size": 0, "pages": 0}
    try:
        size = os.path.getsize(path)
        out["size"] = int(size)
        h = hashlib.sha256()
        h.update(str(size).encode())
        with open(path, "rb") as fh:
            h.update(fh.read(262144))
            if size > 524288:
                fh.seek(max(0, size // 2 - 131072))
                h.update(fh.read(262144))
                fh.seek(size - 262144)
                h.update(fh.read(262144))
        if str(path).lower().endswith(".pdf"):
            try:
                import fitz
                with fitz.open(path) as doc:
                    out["pages"] = len(doc)
                    h.update(f"|pages={len(doc)}".encode())
            except Exception:  # noqa: BLE001
                pass
        out["book_id"] = "bk" + h.hexdigest()[:24]
    except Exception:  # noqa: BLE001
        pass
    return out


def registry_path(base_dir):
    return os.path.join(base_dir, REGISTRY_NAME)


def load_registry(base_dir):
    data = _read_json(registry_path(base_dir), {})
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def register_partial(base_dir, path, done_pages=(), total=0, phase="",
                     opts_key="", extra=None):
    """Ghi nho sach dang dich do (chi so trang + dinh danh, khong chua
    chu sach). Goi o moi checkpoint; loi ghi khong hong dot."""
    ident = file_identity(path)
    if not ident["book_id"]:
        return None
    try:
        reg = load_registry(base_dir)
        old = reg.get(ident["book_id"]) or {}
        done = sorted({int(p) for p in (done_pages or [])
                       if isinstance(p, int) and p >= 0})
        if not done and old.get("done_pages"):
            done = [int(p) for p in old["done_pages"]]
        entry = {
            "book_id": ident["book_id"], "path": ident["path"],
            "name": ident["name"], "size": ident["size"],
            "pages": int(total or ident["pages"] or old.get("pages") or 0),
            "done_pages": done, "phase": str(phase or old.get("phase") or ""),
            "opts_key": str(opts_key or old.get("opts_key") or ""),
            "updated": time.time(),
        }
        if extra:
            entry.update({k: v for k, v in dict(extra).items()
                          if k not in entry})
        reg[ident["book_id"]] = entry
        # Giu 60 cuon moi nhat.
        if len(reg) > 60:
            keep = sorted(reg.items(),
                          key=lambda kv: -float(kv[1].get("updated") or 0))[:60]
            reg = dict(keep)
        _atomic_write_json(registry_path(base_dir), reg)
        return entry
    except Exception:  # noqa: BLE001
        return None


def recognise(base_dir, path):
    """Them lai file -> nhan dien:
    - kind='resume': cung noi dung voi sach dich do (ke ca doi ten/di
      chuyen) -> dich tiep, trang da xong dung lai, khong dich lai.
    - kind='same_name_different': cung ten file nhung noi dung KHAC sach
      da dich do -> canh bao, tuyet doi khong tron tien do.
    - kind='new': sach moi."""
    ident = file_identity(path)
    reg = load_registry(base_dir)
    if ident["book_id"] and ident["book_id"] in reg:
        entry = dict(reg[ident["book_id"]])
        return {"kind": "resume", "identity": ident, "entry": entry,
                "done_pages": [int(p) for p in entry.get("done_pages") or []],
                "total": int(entry.get("pages") or ident["pages"] or 0),
                "moved": os.path.normcase(entry.get("path") or "")
                != os.path.normcase(ident["path"])}
    name = ident["name"].lower()
    for entry in reg.values():
        if str(entry.get("name") or "").lower() == name and entry.get("done_pages"):
            return {"kind": "same_name_different", "identity": ident,
                    "entry": dict(entry), "done_pages": [],
                    "total": int(ident["pages"] or 0), "moved": False}
    return {"kind": "new", "identity": ident, "entry": None,
            "done_pages": [], "total": int(ident["pages"] or 0),
            "moved": False}


# ------------------------------------------------------------- R2-2 chuong
def chapters_from_toc(toc, total):
    """Muc luc/bookmark PDF -> [(ten, trang dau 1-based, trang cuoi)].
    Uu tien muc cap 1 khi du >=2 muc (chuong that); sach chi co muc cap 2
    thi dung cap <=2. Cung trang dau thi giu muc dau, khong trung lap."""
    total = max(0, int(total or 0))
    rows = []
    for item in toc or []:
        try:
            lvl, title, pg = int(item[0]), str(item[1]).strip(), int(item[2])
        except Exception:  # noqa: BLE001
            continue
        if title and 1 <= pg <= max(1, total):
            rows.append((lvl, title, pg))
    if not rows:
        return []
    lvl1 = [(t, pg) for lvl, t, pg in rows if lvl <= 1]
    lvl2 = [(t, pg) for lvl, t, pg in rows if lvl == 2]
    # Sach that (Roitt): cap 1 = Phan (Part), cap 2 = chuong that. Nhieu
    # muc cap 2 thi chuong la cap 2; it thi cap 1 la chuong.
    if len(lvl2) >= 5:
        tops = lvl2
    elif len(lvl1) >= 2:
        tops = lvl1
    else:
        tops = [(t, pg) for lvl, t, pg in rows if lvl <= 2]
    tops.sort(key=lambda x: x[1])
    dedup = []
    for title, pg in tops:
        if dedup and dedup[-1][1] == pg:
            continue
        dedup.append((title, pg))
    out = []
    for i, (title, pg) in enumerate(dedup):
        end = dedup[i + 1][1] - 1 if i + 1 < len(dedup) else total
        out.append((title, pg, max(pg, min(end, total or end))))
    return out


def chapters_for_pdf(path):
    try:
        import fitz
        with fitz.open(path) as doc:
            return chapters_from_toc(doc.get_toc(), len(doc)), len(doc)
    except Exception:  # noqa: BLE001
        return [], 0


def priority_page_order(total, done_pages=(), priority=None):
    """Thu tu trang con lai (0-based): chuong uu tien (a,b 1-based) truoc,
    roi cac trang con lai theo thu tu sach. Trang da xong bo qua."""
    total = max(0, int(total or 0))
    done = {int(p) for p in (done_pages or [])}
    rest = [p for p in range(total) if p not in done]
    if priority:
        try:
            a, b = int(priority[0]) - 1, int(priority[1]) - 1
        except Exception:  # noqa: BLE001
            return rest
        first = [p for p in rest if a <= p <= b]
        return first + [p for p in rest if p not in set(first)]
    return rest


# ------------------------------------------- R2-3 / R3-1 / C4 ke hoach ngay
def pace_chars_per_page(pages_done_today=0, chars_today=0,
                        default=CHARS_PER_PAGE):
    """Ky tu/trang tu nhip THAT hom nay (neu co), kep trong khoang hop ly;
    chua co so that thi dung uoc luong bao thu mac dinh."""
    try:
        pages, chars = int(pages_done_today or 0), int(chars_today or 0)
    except (TypeError, ValueError):
        return default
    if pages >= 3 and chars > 0:
        return max(800, min(8000, int(round(chars / pages))))
    return default


def plan_today(total, done_pages=(), day_remaining=0, chars_per_page=None,
               priority=None, session_remaining=None):
    """'Dich tiep hom nay': chon trang ke tiep (uu tien chuong truoc) vua
    phan ngan sach ngay con lai. Tra trang 0-based + uoc luong ky tu; cong
    ngan sach san co se dung em o ranh gioi trang khi cham tran that."""
    cpp = int(chars_per_page or CHARS_PER_PAGE)
    budget = max(0, int(day_remaining or 0))
    if session_remaining is not None:
        budget = min(budget, max(0, int(session_remaining)))
    order = priority_page_order(total, done_pages, priority)
    n = int(budget // cpp) if cpp > 0 else 0
    if n == 0 and order and budget >= 1000:
        n = 1  # con it nhat ~1/3 trang: dich 1 trang, cong dung o tran
    picked = order[:n]
    return {"pages": picked, "count": len(picked),
            "est_chars": len(picked) * cpp, "chars_per_page": cpp,
            "day_remaining": max(0, int(day_remaining or 0)),
            "remaining_after": max(0, int(day_remaining or 0)
                                   - len(picked) * cpp),
            "left_after": max(0, len(order) - len(picked)),
            "fits_today": len(picked) >= len(order)}


def eta_finish(remaining_pages, day_budget=250000, day_used=0,
               chars_per_page=None, today=None):
    """Ngay du kien xong ca sach theo tran ngay + nhip that."""
    cpp = int(chars_per_page or CHARS_PER_PAGE)
    remaining_chars = max(0, int(remaining_pages or 0)) * cpp
    day_budget = max(1, int(day_budget or 250000))
    today_left = max(0, day_budget - int(day_used or 0))
    today = today or datetime.date.today()
    if remaining_chars <= 0:
        days = 0
    elif remaining_chars <= today_left:
        days = 1
    else:
        days = 1 + int(math.ceil((remaining_chars - today_left) / day_budget))
    finish = today + datetime.timedelta(days=max(0, days - 1)) if days else today
    return {"remaining_pages": max(0, int(remaining_pages or 0)),
            "remaining_chars": remaining_chars, "days": days,
            "finish_date": finish.isoformat(),
            "finish_label": finish.strftime("%d/%m/%Y"),
            "today_remaining": today_left}


def multi_day_plan(total, done_pages=(), day_budget=250000, day_used=0,
                   chars_per_page=None, priority=None, today=None):
    """Lich nhieu ngay (C4 gop R3-1): ngay dau = phan hom nay (Dich tiep
    hom nay), cac ngay sau theo tran ngay; moi ngay ghi khoang trang."""
    cpp = int(chars_per_page or CHARS_PER_PAGE)
    order = priority_page_order(total, done_pages, priority)
    today = today or datetime.date.today()
    plan, idx, day_off = [], 0, 0
    while idx < len(order) and day_off < 90:
        cap = (max(0, int(day_budget) - int(day_used or 0))
               if day_off == 0 else int(day_budget))
        n = int(cap // cpp) if cpp > 0 else 0
        if n == 0 and day_off == 0 and cap >= 1000:
            n = 1
        if n == 0:
            day_off += 1
            continue
        chunk = order[idx:idx + n]
        idx += len(chunk)
        date = today + datetime.timedelta(days=day_off)
        plan.append({"date": date.isoformat(),
                     "label": date.strftime("%d/%m/%Y"),
                     "pages": chunk, "count": len(chunk),
                     "first": chunk[0] + 1, "last": chunk[-1] + 1,
                     "est_chars": len(chunk) * cpp,
                     "auto_resume": True})
        day_off += 1
    return plan


def morning_status(name="", done=0, total=0, day_used=0, day_budget=250000,
                   chars_per_page=None, today=None):
    """Bao trang thai buoi sang trong app (C4): da dich toi trang X, con
    bao nhieu, hom nay con bao nhieu, du kien xong ngay nao."""
    done, total = int(done or 0), int(total or 0)
    eta = eta_finish(max(0, total - done), day_budget, day_used,
                     chars_per_page, today)
    who = f"{name}: " if name else ""
    if total and done >= total:
        return f"{who}đã dịch xong {done}/{total} trang."
    return (f"{who}đã dịch tới trang {done}/{total or '?'} · "
            f"còn {max(0, total - done)} trang · hôm nay còn "
            f"{fmt_chars(eta['today_remaining'])} ký tự Google · "
            f"dự kiến xong {eta['finish_label']} "
            f"({eta['days']} ngày dịch).")


def budget_line(day_used=0, day_budget=250000, remaining_pages=0,
                chars_per_page=None, today=None):
    """Dong man hinh chinh R2-3: Google hom nay da dung/con + ngay xong."""
    eta = eta_finish(remaining_pages, day_budget, day_used,
                     chars_per_page, today)
    line = (f"Google hôm nay: đã dùng {fmt_chars(day_used)}/"
            f"{fmt_chars(day_budget)} ký tự · còn "
            f"{fmt_chars(eta['today_remaining'])}")
    if remaining_pages:
        line += (f" · còn {int(remaining_pages)} trang, dự kiến xong "
                 f"{eta['finish_label']}")
    return line


# ------------------------------------------------------------- R2-4 dia
def disk_estimate(files, dst_dir, data_dir, dual=False, free_fn=None):
    """Uoc luong dung luong xuat + cho trong dia truoc sach lon.
    files = [(duong dan, so trang)]. Tra export_bytes (ban dich giu lai),
    peak_bytes (dinh luc ghi), free, ok, level ok|low|blocked."""
    from . import disk_budget
    fp, export_bytes = [], 0
    for path, pages in files or []:
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        pages = max(1, int(pages or 1))
        fp.append((path, pages, None))
        e = disk_budget.estimate(pages, size, None, False, dual)
        out = int(size * disk_budget.OUT_RATIO) + pages * disk_budget.PER_PAGE_OUT
        export_bytes += int(out * (2 if dual else 1))
        _ = e
    chk = disk_budget.check_job(fp, dst_dir, data_dir, dual=dual)
    free = chk.get("free_dst")
    if free_fn is not None:
        free = free_fn(dst_dir)
    need = int(chk.get("need_dst") or 0) + int(chk.get("need_data") or 0)
    level = "ok"
    if not chk.get("ok"):
        level = "blocked"
    elif free is not None and need > 0 and free < need * 2:
        level = "low"
    return {"export_bytes": int(export_bytes), "peak_bytes": need,
            "free_bytes": free, "ok": bool(chk.get("ok")), "level": level,
            "short_bytes": int(chk.get("short") or 0),
            "msg": chk.get("msg")}


def disk_line(est):
    if not est:
        return ""
    free = est.get("free_bytes")
    free_txt = fmt_bytes(free) if free is not None else "không đo được"
    return (f"Dung lượng xuất ước tính {fmt_bytes(est['export_bytes'])} "
            f"(đỉnh lúc ghi ~{fmt_bytes(est['peak_bytes'])}) · "
            f"ổ còn trống {free_txt}")


# ------------------------------------------------------- R3-4 don dem an toan
def _dir_size(path):
    total = 0
    for root, _dirs, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def cache_cleanup_plan(base_dir, min_age_days=1, now=None):
    """Danh sach dem CO THE don (chi thu muc dem dung lai duoc + file tam
    cua app). Ban dich/ban sua/tu dien/dot do khong bao gio nam trong
    danh sach. User xem danh sach + xac nhan truoc khi xoa."""
    now = float(now if now is not None else time.time())
    cutoff = now - max(0, float(min_age_days)) * 86400
    items = []
    cache_root = os.path.join(base_dir, "cache")
    for sub in SAFE_CACHE_SUBDIRS:
        path = os.path.join(cache_root, sub)
        if not os.path.isdir(path) or os.path.islink(path):
            continue
        try:
            mtime = os.path.getmtime(path)
            size = _dir_size(path)
        except OSError:
            continue
        if size <= 0 or mtime > cutoff:
            continue
        items.append({"path": path, "bytes": int(size), "kind": "cache",
                      "label": f"Đệm {sub} (dựng lại được khi cần)"})
    try:
        from .disk_budget import is_app_temp
        for name in os.listdir(base_dir):
            path = os.path.join(base_dir, name)
            if name in PROTECTED_NAMES or not os.path.isfile(path):
                continue
            if not is_app_temp(name):
                continue
            st = os.stat(path)
            if st.st_mtime > cutoff:
                continue
            items.append({"path": path, "bytes": int(st.st_size),
                          "kind": "temp", "label": f"File tạm của app: {name}"})
    except OSError:
        pass
    items.sort(key=lambda x: -x["bytes"])
    return {"items": items, "total_bytes": sum(i["bytes"] for i in items),
            "count": len(items)}


def cache_cleanup_execute(base_dir, plan):
    """Xoa DUNG danh sach da xac nhan; kiem tra lai tung duong dan nam
    trong vung dem an toan truoc khi xoa. Tra byte da giai phong that."""
    base = os.path.abspath(base_dir)
    cache_root = os.path.join(base, "cache")
    freed, removed, skipped = 0, [], []
    for item in (plan or {}).get("items") or []:
        path = os.path.abspath(str(item.get("path") or ""))
        name = os.path.basename(path)
        in_cache = path.startswith(cache_root + os.sep) and \
            os.path.relpath(path, cache_root).split(os.sep)[0] in SAFE_CACHE_SUBDIRS
        is_temp = os.path.dirname(path) == base and name not in PROTECTED_NAMES
        if not (in_cache or is_temp) or os.path.islink(path):
            skipped.append(path)
            continue
        try:
            size = _dir_size(path) if os.path.isdir(path) else os.path.getsize(path)
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            freed += int(size)
            removed.append(path)
        except OSError:
            skipped.append(path)
    return {"freed_bytes": freed, "removed": removed, "skipped": skipped}


# ------------------------------------------- R3-5 / C5 sao luu + quay lai
def _snapshot_state_files(base_dir, dest, settings=None):
    os.makedirs(dest, exist_ok=True)
    files = []
    for name in BACKUP_DB_FILES:
        src = os.path.join(base_dir, name)
        if os.path.exists(src) and _sqlite_backup(src, os.path.join(dest, name)):
            files.append(name)
    for name in BACKUP_STATE_FILES:
        src = os.path.join(base_dir, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dest, name))
            files.append(name)
    if settings is not None:
        gloss = {"glossary": settings.get("glossary") or {},
                 "book_glossaries": settings.get("book_glossaries") or {},
                 "never_translate": settings.get("never_translate") or []}
        _atomic_write_json(os.path.join(dest, "glossary_backup.json"), gloss)
        files.append("glossary_backup.json")
    return files


def _write_manifest(dest, kind, files, version=""):
    manifest = {"kind": kind, "version": str(version or ""),
                "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "files": [{"name": n,
                           "bytes": os.path.getsize(os.path.join(dest, n)),
                           "sha256": _sha256(os.path.join(dest, n))}
                          for n in files if os.path.exists(os.path.join(dest, n))]}
    _atomic_write_json(os.path.join(dest, "manifest.json"), manifest)
    return manifest


def backup_before_update(base_dir, version="", settings=None, now=None):
    """Sao luu truoc cap nhat: ban dich (TM), ban sua, dot dang do, cai
    dat/tu dien. Thu muc backups/pre-update-<gio>/ + manifest bam."""
    stamp = time.strftime("%Y%m%d%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    dest = os.path.join(base_dir, "backups", f"pre-update-{stamp}")
    files = _snapshot_state_files(base_dir, dest, settings)
    manifest = _write_manifest(dest, "pre-update", files, version)
    return {"dir": dest, "files": files, "manifest": manifest}


def list_state_backups(base_dir):
    root = os.path.join(base_dir, "backups")
    out = []
    try:
        for name in sorted(os.listdir(root), reverse=True):
            man = _read_json(os.path.join(root, name, "manifest.json"))
            if isinstance(man, dict) and man.get("kind") in (
                    "pre-update", "auto-edits", "pre-rollback"):
                out.append({"dir": os.path.join(root, name), **man})
    except OSError:
        pass
    return out


def restore_state_backup(base_dir, backup_dir):
    """Quay lai mot cham: kiem tra bam + SQLite truoc, sao luu trang thai
    hien tai vao pre-rollback roi moi ghi de. Dot dang do + ban sua giu
    nguyen theo ban sao luu. Loi kiem tra -> khong dung gi, tra []."""
    manifest = _read_json(os.path.join(backup_dir, "manifest.json"))
    if not isinstance(manifest, dict):
        return []
    names = []
    for rec in manifest.get("files") or []:
        name = str(rec.get("name") or "")
        path = os.path.join(backup_dir, name)
        if not name or os.path.basename(name) != name or not os.path.exists(path):
            return []
        if rec.get("sha256") and _sha256(path) != rec["sha256"]:
            return []
        if name.endswith(".db") and not _sqlite_ok(path):
            return []
        names.append(name)
    stamp = time.strftime("%Y%m%d%H%M%S")
    pre = os.path.join(base_dir, "backups", f"pre-rollback-{stamp}")
    try:
        cur_files = _snapshot_state_files(base_dir, pre)
        _write_manifest(pre, "pre-rollback", cur_files)
    except Exception:  # noqa: BLE001
        pass
    restored = []
    for name in names:
        if name == "glossary_backup.json":
            continue  # tu dien nam trong settings.json da khoi phuc
        src = os.path.join(backup_dir, name)
        dst = os.path.join(base_dir, name)
        tmp = dst + ".restore-tmp"
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        restored.append(name)
    return restored


def auto_backup_edits(base_dir, dest_folder, settings=None, keep=7, now=None):
    """C5: tu sao luu ban sua + tu dien sang thu muc user chon (xoay vong
    keep ban). Tra dict hoac None neu chua chon thu muc."""
    if not dest_folder:
        return None
    stamp = time.strftime("%Y%m%d%H%M%S",
                          time.localtime(now if now is not None else time.time()))
    root = os.path.join(dest_folder, "SachDichPro-sao-luu")
    dest = os.path.join(root, f"backup-{stamp}")
    files = []
    src = os.path.join(base_dir, "user_edits.db")
    if os.path.exists(src) and _sqlite_backup(
            src, os.path.join(dest, "user_edits.db")):
        files.append("user_edits.db")
    gloss = {"glossary": (settings or {}).get("glossary") or {},
             "book_glossaries": (settings or {}).get("book_glossaries") or {},
             "never_translate": (settings or {}).get("never_translate") or []}
    os.makedirs(dest, exist_ok=True)
    _atomic_write_json(os.path.join(dest, "glossary_backup.json"), gloss)
    files.append("glossary_backup.json")
    # Dot dang do di kem de khoi phuc la tiep dung cho.
    for name in ("paused_job.json", REGISTRY_NAME):
        p = os.path.join(base_dir, name)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(dest, name))
            files.append(name)
    manifest = _write_manifest(dest, "auto-edits", files)
    try:
        dirs = sorted(d for d in os.listdir(root) if d.startswith("backup-"))
        for old in dirs[:-keep] if keep > 0 else []:
            shutil.rmtree(os.path.join(root, old), ignore_errors=True)
    except OSError:
        pass
    return {"dir": dest, "files": files, "manifest": manifest}


def latest_auto_backup(dest_folder):
    root = os.path.join(str(dest_folder or ""), "SachDichPro-sao-luu")
    try:
        dirs = sorted((d for d in os.listdir(root) if d.startswith("backup-")),
                      reverse=True)
    except OSError:
        return None
    for d in dirs:
        if os.path.exists(os.path.join(root, d, "manifest.json")):
            return os.path.join(root, d)
    return None


def restore_auto_backup(base_dir, dest_folder):
    """Khoi phuc mot cham ban sua/tu dien tu thu muc user chon. Tu dien
    tra ve de GUI ghi vao settings (khong ghi de cai dat khac)."""
    backup_dir = latest_auto_backup(dest_folder)
    if not backup_dir:
        return {"restored": [], "glossary": None, "dir": None}
    restored = restore_state_backup(base_dir, backup_dir)
    gloss = _read_json(os.path.join(backup_dir, "glossary_backup.json"))
    return {"restored": restored, "glossary": gloss, "dir": backup_dir}


# ------------------------------------------------- A1 uu tien hang doi
def set_queue_priority(settings, path, level):
    """Dat uu tien file trong hang doi (cao dich truoc). Tra settings."""
    prio = dict((settings or {}).get("file_priorities") or {})
    if int(level or 0):
        prio[os.path.abspath(str(path))] = int(level)
    else:
        prio.pop(os.path.abspath(str(path)), None)
    settings["file_priorities"] = prio
    return settings


def queue_priority_of(settings, path):
    return int(((settings or {}).get("file_priorities") or {}).get(
        os.path.abspath(str(path)), 0) or 0)


# ------------------------------------- (2) bang trang thai khi Google chan
def classify_wait(reason, has_verify_box=False):
    """Phan biet ro 3 trang thai cho: 'verify' (co o xac minh that, can
    user tich), 'blocked' (chan khoi luong, khong co o de tich, user
    khong can lam gi), 'network' (mat mang). Khong bao gio tu bam CAPTCHA."""
    r = str(reason or "").strip().lower()
    if has_verify_box or r in ("verification", "captcha", "verify"):
        return "verify"
    if r in ("blocked", "volume", "budget", "rate_limit", "429"):
        return "blocked"
    if r in ("network", "offline", "connect", "timeout", "dns"):
        return "network"
    if any(k in r for k in ("xác minh", "xac minh", "captcha", "verif")):
        return "verify"
    if any(k in r for k in ("429", "rate", "block", "chặn", "chan",
                            "quota", "hạn mức", "unusual", "sorry")):
        return "blocked"
    if any(k in r for k in ("connect", "network", "timeout", "dns",
                            "offline", "mạng", "kết nối")):
        return "network"
    return "blocked"


def wait_panel(kind, done=0, total=0, retry_at=None, now=None):
    """Noi dung bang trang thai: trang dung, gio thu lai, dem nguoc, mot
    dong ro viec user can/khong can lam. kind: verify|blocked|network."""
    now = float(now if now is not None else time.time())
    retry_at = float(retry_at) if retry_at else None
    left = max(0, int(retry_at - now)) if retry_at else None
    if left is None:
        countdown = "sẽ tự thử lại sớm"
        retry_label = "sớm"
    elif left <= 0:
        countdown = "đang thử lại…"
        retry_label = time.strftime("%H:%M", time.localtime(retry_at))
    else:
        h, rem = divmod(left, 3600)
        m, sec = divmod(rem, 60)
        countdown = (f"còn {h} giờ {m:02d} phút" if h else
                     f"còn {m} phút {sec:02d} giây" if m else
                     f"còn {sec} giây")
        retry_label = time.strftime("%H:%M %d/%m", time.localtime(retry_at))
    page = f"Đang dừng ở trang {int(done)}/{int(total)}" if total else \
        "Đang tạm dừng, tiến độ đã lưu"
    if kind == "verify":
        title = "Google cần bạn xác minh"
        action = ("Việc bạn cần làm: bấm “Mở cửa sổ xác minh” rồi tích ô "
                  "xác minh trong cửa sổ Google. App không tự tích thay bạn.")
    elif kind == "network":
        title = "Mất kết nối mạng"
        action = ("Bạn không cần làm gì: app tự thử lại khi có mạng; "
                  "tiến độ đã lưu, không mất trang đã dịch.")
    else:
        title = "Google tạm chặn vì khối lượng dịch"
        action = ("Bạn không cần làm gì và không có ô xác minh để tích: "
                  "app tự dịch tiếp đúng giờ thử lại.")
    return {"kind": kind, "title": title, "page": page,
            "retry_label": retry_label, "countdown": countdown,
            "action": action, "needs_user": kind == "verify",
            "text": f"{title} · {page} · thử lại lúc {retry_label} "
                    f"({countdown}). {action}"}


# ------------------------------------- (3) kiem tra nhanh truoc khi dich
def preflight_summary(files=(), page_range="", out_format="", save_dir="",
                      day_used=0, day_budget=250000, disk=None,
                      warnings=()):
    """Mot cho duy nhat truoc khi bam Dich: file, khoang trang, dinh dang
    xuat, thu muc luu, ngan sach hom nay, o dia con trong + canh bao ro
    muc nao co van de. Tra rows [(nhan, gia tri, muc ok|warn|bad)]."""
    rows = []
    names = [os.path.basename(str(f)) for f in files or []]
    rows.append(("File", ", ".join(names) if names else "Chưa chọn file",
                 "ok" if names else "bad"))
    rows.append(("Khoảng trang", str(page_range or "Tất cả"), "ok"))
    rows.append(("Định dạng xuất", str(out_format or "Như gốc"), "ok"))
    rows.append(("Thư mục lưu", str(save_dir or "Cạnh file gốc"),
                 "ok" if save_dir else "warn"))
    remaining = max(0, int(day_budget or 0) - int(day_used or 0))
    rows.append(("Ngân sách Google hôm nay",
                 f"đã dùng {fmt_chars(day_used)}/{fmt_chars(day_budget)} "
                 f"ký tự · còn {fmt_chars(remaining)}",
                 "ok" if remaining > 0 else "bad"))
    if disk:
        free = disk.get("free_bytes")
        rows.append(("Ổ đĩa còn trống",
                     (fmt_bytes(free) if free is not None else "không đo được")
                     + f" · xuất ước tính {fmt_bytes(disk.get('export_bytes'))}",
                     {"ok": "ok", "low": "warn", "blocked": "bad"}.get(
                         disk.get("level"), "warn")))
    else:
        rows.append(("Ổ đĩa còn trống", "không đo được", "warn"))
    warns = [str(w) for w in warnings or [] if str(w).strip()]
    if remaining <= 0:
        warns.append("Ngân sách Google hôm nay đã hết: nên chờ sang ngày "
                     "mai hoặc bấm Dịch tiếp hôm nay vào ngày mai.")
    if disk and disk.get("level") == "blocked":
        warns.append("Ổ đĩa không đủ chỗ cho bản dịch: hãy giải phóng "
                     "dung lượng (Dọn đệm an toàn) trước khi dịch.")
    elif disk and disk.get("level") == "low":
        warns.append("Ổ đĩa còn ít chỗ so với dung lượng xuất ước tính.")
    if not names:
        warns.append("Chưa chọn file nào để dịch.")
    return {"rows": rows, "warnings": warns,
            "can_start": bool(names) and not (
                disk and disk.get("level") == "blocked")}


# Diem loai tru lane A: doan/trang danh dau "khong can dich" khong bao gio
# vao danh sach gui Google. plan_today nhan excluded_pages (0-based) va coi
# nhu da xong khi chon trang; khi tich hop, parent noi danh sach doan danh
# dau cua lane A vao day (trang chua het doan can dich thi van dich phan
# con lai, doan danh dau giu nguyen + khong gui).
def plan_today_excluding(total, done_pages=(), excluded_pages=(), **kw):
    done = {int(p) for p in (done_pages or [])}
    done |= {int(p) for p in (excluded_pages or [])}
    return plan_today(total, done, **kw)


def excluded_pages_from_segments(segments):
    """Trang (0-based) ma MOI doan trong danh muc deu danh dau khong
    can dich -> khong chon gui trong 'Dich tiep hom nay'. Trang con
    doan can dich van duoc chon; doan danh dau giu nguyen + khong gui
    (Translator.is_no_translate chan o danh sach gui). Danh muc trang
    1-based."""
    by_page = {}
    for seg in segments or []:
        try:
            page = int(seg.get("page") or 0)
        except (TypeError, ValueError):
            continue
        if page >= 1:
            by_page.setdefault(page, []).append(seg)
    return sorted(page - 1 for page, segs in by_page.items()
                  if segs and all(s.get("status") == "no_translate"
                                  for s in segs))


# ------------------------------------- 1.6.9.2 dich uu tien mot phan
PARTIAL_PRIORITY_NAME = "partial_priority_1692.json"


def _partial_priority_path(base_dir):
    return os.path.join(base_dir, PARTIAL_PRIORITY_NAME)


def load_partial_priority(base_dir):
    """{book_id: {path, selected[], done[], updated}} - lua chon
    sheet/trang chieu/chuong dich truoc, nho theo noi dung file
    (doi ten/di chuyen van dung). Chi id don vi, khong chua chu sach."""
    data = _read_json(_partial_priority_path(base_dir), {})
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def set_partial_priority(base_dir, path, selected_ids, done_ids=None):
    """Dat/bo lua chon dich uu tien cho 1 file. selected rong = dich
    tiep phan con lai (ca file; phan da xong lay tu bo nho dich, 0
    lan goi Google cho phan do) -> xoa lua chon, giu danh sach da
    xong de bao cao. Tra entry hoac None."""
    ident = file_identity(path)
    if not ident["book_id"]:
        return None
    try:
        reg = load_partial_priority(base_dir)
        old = reg.get(ident["book_id"]) or {}
        done = sorted({str(x) for x in
                       (done_ids if done_ids is not None
                        else old.get("done") or [])})
        selected = [str(x) for x in (selected_ids or [])]
        if not selected and not done:
            reg.pop(ident["book_id"], None)
            _atomic_write_json(_partial_priority_path(base_dir), reg)
            return None
        entry = {"book_id": ident["book_id"], "path": ident["path"],
                 "name": ident["name"], "selected": selected,
                 "done": done, "updated": time.time()}
        reg[ident["book_id"]] = entry
        if len(reg) > 60:
            keep = sorted(reg.items(),
                          key=lambda kv: -float(kv[1].get("updated") or 0))[:60]
            reg = dict(keep)
        _atomic_write_json(_partial_priority_path(base_dir), reg)
        return entry
    except Exception:  # noqa: BLE001 - loi ghi khong hong dot dich
        return None


def partial_priority_for(base_dir, path):
    """Lua chon uu tien cua file nay (theo noi dung), None neu chua
    chon/dich ca file nhu thuong."""
    ident = file_identity(path)
    if not ident["book_id"]:
        return None
    entry = load_partial_priority(base_dir).get(ident["book_id"])
    if not entry or not entry.get("selected"):
        return None
    return entry


def mark_partial_done(base_dir, path, done_ids):
    """Ghi phan da dich xong (de dich tiep chi lam phan con lai,
    phan da xong khong dich lai). Giu nguyen lua chon hien tai."""
    entry = partial_priority_for(base_dir, path)
    selected = list(entry.get("selected") or []) if entry else []
    old_done = list(entry.get("done") or []) if entry else []
    return set_partial_priority(
        base_dir, path, selected,
        done_ids=sorted(set(old_done) | {str(x) for x in done_ids or []}))
