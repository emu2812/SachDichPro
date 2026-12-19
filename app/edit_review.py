"""Ham thuan cho soát ban dich (1.6.8.8 lane A): trang thai tung trang,
trang can soát truoc, soát theo chuong, nhan ngan giong nhau, nghi
thieu cau. Khong giao dien, khong mang, khong doan chu: chi dem/nhom/
gan co tu danh muc da co."""
from __future__ import annotations

import re
import unicodedata

YELLOW_STATUSES = {"yellow", "kept_original", "near_match", "not_fit",
                   "number_mismatch"}

from .core1690_a import OCR_FLAG_WEIGHTS, rank_ocr_pages  # noqa: E402
from .core1691_a import collect_issues as _collect1691  # noqa: E402
from .core1694_a import collect_issues as _collect1694  # noqa: E402
from .core1695_a import check_doc_links as _check_doc_links  # noqa: E402
from .core1695_a import classify_segments as _classify1695  # noqa: E402
from .core1695_b import collect_issues as _collect1695b  # noqa: E402


def core1691_issues(segments):
    """1.6.9.1: bang dung o / cong thuc-Hy Lap-chi so / chu thich+
    so hinh. Bo qua formula_placeholder o giai doan danh muc (ban
    dich da khoi phuc cong thuc, thieu placeholder la dung)."""
    try:
        return [i for i in _collect1691(segments)
                if i.get("kind") != "formula_placeholder"]
    except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
        return []


def core1694_issues(segments):
    """1.6.9.4 lane A: chu Anh sot / phu dinh-dieu kien-pham vi /
    ngoac-don vi. Chi gan co vang + liet ke, 0 Google/Lens, khong
    tu sua ban dich."""
    try:
        return _collect1694(segments)
    except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
        return []


def core1695_issues(segments):
    """1.6.9.5 lane B: bang noi trang (tieu de lap/hang mat-trung) /
    chu thich noi trang-dau mo coi / hop kien thuc. Chi gan co vang
    + liet ke, 0 Google/Lens, khong tu sua ban dich. Danh sach
    soát liet ke CA cho da vang san (nhu 1.6.9.1/1.6.9.4) nen bo
    trang thai vang khi kiem; ban sua/duyet/khong-can-dich giu."""
    try:
        probe = []
        for seg in segments or []:
            if isinstance(seg, dict) and \
                    seg.get("status") in YELLOW_STATUSES and \
                    not seg.get("edited") and not seg.get("reviewed"):
                seg = dict(seg, status="translated")
            probe.append(seg)
        return _collect1695b(probe)
    except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
        return []


def page_type_report(segments, total_pages=None):
    """1.6.9.5 lane A: loai tung trang (bia/muc luc/chi muc/tai
    lieu tham khao/than sach) tu danh muc segment da co. Doan gop
    nhieu dong duoc tach dong de ty le mau dong dung; chua chac =
    than sach (dich binh thuong, khong bo noi dung vi doan)."""
    try:
        pseudo = []
        for seg in segments or []:
            if not isinstance(seg, dict):
                continue
            for line in str(seg.get("orig") or "").splitlines() or [""]:
                if line.strip():
                    pseudo.append({"page": seg.get("page") or 0,
                                   "orig": line,
                                   "role": seg.get("role") or ""})
        return _classify1695(pseudo, total_pages=total_pages)
    except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
        return {"rows": [], "counts": {}, "references_pages": [],
                "google_saved": {"pages": 0, "segments": 0,
                                 "chars": 0, "calls_est": 0},
                "summary_vi": ""}


def references_pages(segments, total_pages=None):
    """Trang tai lieu tham khao CHAC CHAN (chi loai nay duoc giu
    goc khong vang + bo qua Google); trang chua chac khong vao day."""
    return set(page_type_report(segments, total_pages)
               .get("references_pages") or [])


def check_export_links(src_path, out_path):
    """1.6.9.5 lane A: kiem dich link noi bo + muc luc PDF sau xuat.
    Cung so trang -> anh xa dong nhat, so ca dich sai/mat; khac so
    trang -> chi liet ke dich hong ngoai khoang cua ban xuat (khong
    doan anh xa). Khong sua file o day; sua an toan nam o kiem chung
    sau xuat (output_audit, chi tren file tam truoc khi giao)."""
    empty = {"issues": [], "checked": 0, "ok": 0, "summary_vi": ""}
    try:
        import os

        if not src_path or not out_path \
                or not str(src_path).lower().endswith(".pdf") \
                or not str(out_path).lower().endswith(".pdf") \
                or not os.path.isfile(src_path) \
                or not os.path.isfile(out_path):
            return empty
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        src = fitz.open(src_path)
        out = fitz.open(out_path)
        try:
            if len(src) == len(out):
                mapping = {i: i for i in range(1, len(src) + 1)}
                return _check_doc_links(src, out, mapping)
            rep = _check_doc_links(
                out, out, {i: i for i in range(1, len(out) + 1)})
            rep["summary_vi"] = (
                f"Link/mục lục: bản xuất {len(out)} trang khác gốc "
                f"{len(src)} trang nên chỉ kiểm đích hỏng ngoài "
                f"khoảng trang của bản xuất. " + rep["summary_vi"])
            return rep
        finally:
            src.close()
            out.close()
    except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
        return empty


def _fold(text):
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.replace("đ", "d").replace("Đ", "D").lower()


def is_label_segment(seg):
    return bool(seg.get("is_label")) or seg.get("role") == "picture_text" \
        and len(str(seg.get("orig") or "").split()) <= 5


def yellow_split(segments):
    """Tach vang that (than bai) khoi vang nhan ngan: dem rieng de user
    biet con bao nhieu cho can doc ky, bao nhieu chi la nhan lap."""
    real = label = 0
    for s in segments or []:
        if s.get("status") in YELLOW_STATUSES:
            if is_label_segment(s):
                label += 1
            else:
                real += 1
    return {"real": real, "label": label, "total": real + label}


def label_groups(segments):
    """Nhom nhan ngan giong het (cung chu goc chuan hoa): soát 1 lan,
    ap moi cho. Tra [{orig, count, pages, seg_keys, yellow, trans}]
    sap theo so cho giam dan."""
    groups = {}
    for s in segments or []:
        if not is_label_segment(s):
            continue
        key = " ".join(str(s.get("orig") or "").split()).casefold()
        if not key:
            continue
        g = groups.setdefault(key, {
            "orig": s.get("orig") or "", "count": 0, "pages": [],
            "seg_keys": [], "yellow": 0, "trans": s.get("trans") or "",
            "status": s.get("status") or ""})
        g["count"] += 1
        if int(s.get("page") or 0) not in g["pages"]:
            g["pages"].append(int(s.get("page") or 0))
        g["seg_keys"].append(s.get("seg_key") or "")
        if s.get("status") in YELLOW_STATUSES:
            g["yellow"] += 1
    return sorted(groups.values(), key=lambda g: (-g["count"], g["orig"]))


def missing_sentence(orig, trans):
    """Nghi thieu cau: goc dai nhieu cau ma ban dich ngan bat thuong.
    Chi gan co soát, khong sua/doan. Tra True/False.

    Dieu kien chat de it bao sai: goc >= 200 ky tu va >= 3 cau ket
    thuc; ban dich (khac goc, khong rong) ngan hon 45% so ky tu goc
    hoac it hon goc >= 2 cau. Nhan/tieu de ngan khong bao gio bi gan."""
    o = " ".join(str(orig or "").split())
    t = " ".join(str(trans or "").split())
    if len(o) < 200 or not t or t == o:
        return False
    o_sent = len(re.findall(r"[.!?](?:\s|$)", o))
    if o_sent < 3:
        return False
    t_sent = len(re.findall(r"[.!?](?:\s|$)", t))
    return len(t) < 0.45 * len(o) or t_sent <= o_sent - 2


def english_left(seg):
    """Doan con tieng Anh ro rang: giu goc hoac ban dich trung goc va
    goc co >= 4 tu chu cai Latinh khong dau tieng Viet."""
    o = " ".join(str(seg.get("orig") or "").split())
    t = " ".join(str(seg.get("trans") or "").split())
    if not o or (t and t != o):
        return False
    words = re.findall(r"[A-Za-z]{3,}", o)
    return len(words) >= 4


def page_status(segments, total_pages=None, done_pages=None):
    """Trang thai tung trang: [{page, state, yellow, real_yellow,
    label_yellow, english, num_mismatch, missing, edited, reviewed,
    total, no_translate}]. state: done (da dich, khong vang) /
    yellow (con vang) / todo (chua dich: chua co doan hoac toan giu
    goc) / empty. done_pages: tap trang da dich xong cua dot dang
    chay (trang ngoai tap = todo du danh muc co doan cu)."""
    by_page = {}
    for s in segments or []:
        by_page.setdefault(int(s.get("page") or 0), []).append(s)
    pages = set(by_page)
    if total_pages:
        pages |= set(range(1, int(total_pages) + 1))
    done = None if done_pages is None else {int(p) for p in done_pages}
    out = []
    for page in sorted(p for p in pages if p >= 1):
        segs = by_page.get(page, [])
        split = yellow_split(segs)
        english = sum(1 for s in segs if english_left(s))
        num = sum(1 for s in segs
                  if s.get("status") == "number_mismatch")
        missing = sum(1 for s in segs
                      if "missing_sentence" in (s.get("flags") or [])
                      or missing_sentence(s.get("orig"), s.get("trans")))
        edited = sum(1 for s in segs if s.get("edited"))
        reviewed = sum(1 for s in segs
                       if s.get("reviewed") or s.get("edited"))
        no_tr = sum(1 for s in segs if s.get("status") == "no_translate")
        # 1.6.9.0 Lane A: tin hieu OCR kem tren trang (co trong danh muc)
        ocr_flags = {}
        for s in segs:
            for f in (s.get("flags") or []):
                if f in OCR_FLAG_WEIGHTS:
                    ocr_flags[f] = ocr_flags.get(f, 0) + 1
        ocr_score = sum(OCR_FLAG_WEIGHTS[f] * n
                        for f, n in ocr_flags.items())
        if done is not None and page not in done:
            state = "todo"
        elif not segs:
            state = "todo" if done is not None else "empty"
        elif split["total"]:
            state = "yellow"
        elif all(s.get("status") in ("kept_original", "no_translate")
                 for s in segs) and english:
            state = "todo"
        else:
            state = "done"
        out.append({"page": page, "state": state,
                    "yellow": split["total"],
                    "real_yellow": split["real"],
                    "label_yellow": split["label"],
                    "english": english, "num_mismatch": num,
                    "missing": missing, "edited": edited,
                    "reviewed": reviewed, "total": len(segs),
                    "no_translate": no_tr,
                    "ocr_flags": ocr_flags, "ocr_score": ocr_score})
    return out


def review_first_pages(segments, total_pages=None, done_pages=None,
                       limit=None, ocr_pages=None):
    """Trang can soát truoc: nhieu vang that / con tieng Anh / lech so
    / nghi thieu cau / OCR kem len dau. Diem: vang that x3 + tieng Anh
    x4 + lech so x5 + thieu cau x5 + vang nhan x1 + diem OCR kem
    (1.6.9.0: co OCR trong danh muc + tin hieu trang scan/Lens neu
    ocr_pages duoc truyen - scan_pages cua report). Chi trang diem > 0.
    Moi dong kem ocr_reasons tieng Viet khi co."""
    ocr_rank = {r["page"]: r for r in rank_ocr_pages(ocr_pages, segments)}
    _iss1691 = {}
    for _i in core1691_issues(segments):
        _iss1691.setdefault(int(_i.get("page") or 0), []).append(_i)
    _iss1694 = {}
    for _i in core1694_issues(segments):
        _iss1694.setdefault(int(_i.get("page") or 0), []).append(_i)
    rows = []
    seen = set()
    for r in page_status(segments, total_pages, done_pages):
        seen.add(r["page"])
        ocr = ocr_rank.get(r["page"])
        _n1691 = len(_iss1691.get(r["page"]) or [])
        _n1694 = len(_iss1694.get(r["page"]) or [])
        score = (r["real_yellow"] * 3 + r["english"] * 4
                 + r["num_mismatch"] * 5 + r["missing"] * 5
                 + r["label_yellow"] + _n1691 * 4 + _n1694 * 5
                 + (ocr["score"] if ocr else r.get("ocr_score", 0)))
        if score > 0:
            rows.append(dict(r, score=round(score, 1),
                             core1691=_n1691, core1694=_n1694,
                             ocr_reasons=(ocr["reasons"] if ocr else []),
                             ocr_level=(ocr["level"] if ocr else "")))
    # Trang scan kem ma danh muc chua co doan (OCR loi / giu nguyen):
    # van phai len danh sach soát truoc.
    for page, ocr in ocr_rank.items():
        if page not in seen and ocr["score"] > 0:
            rows.append({"page": page, "state": "yellow", "yellow": 0,
                         "real_yellow": 0, "label_yellow": 0,
                         "english": 0, "num_mismatch": 0, "missing": 0,
                         "edited": 0, "reviewed": 0, "total": 0,
                         "no_translate": 0, "ocr_flags": {},
                         "ocr_score": ocr["score"],
                         "score": ocr["score"],
                         "ocr_reasons": ocr["reasons"],
                         "ocr_level": ocr["level"]})
    rows.sort(key=lambda r: (-r["score"], r["page"]))
    return rows[:limit] if limit else rows


def chapters_from_toc(toc, total_pages):
    """[(tieu de, trang dau, trang cuoi)] tu muc luc PDF (lvl,title,pg).
    Khong co muc luc -> chia khoi 50 trang de soát theo phan."""
    total = max(1, int(total_pages or 1))
    tops = [(str(t), int(pg)) for lvl, t, pg in (toc or [])
            if int(lvl or 1) <= 2 and 1 <= int(pg or 0) <= total]
    tops.sort(key=lambda x: x[1])
    # bo trung trang dau (giu muc dau tien)
    seen, uniq = set(), []
    for title, pg in tops:
        if pg not in seen:
            seen.add(pg)
            uniq.append((title, pg))
    if not uniq:
        return [(f"Phần {i // 50 + 1}", i + 1, min(total, i + 50))
                for i in range(0, total, 50)]
    out = []
    if uniq[0][1] > 1:
        out.append(("Đầu sách", 1, uniq[0][1] - 1))
    for i, (title, pg) in enumerate(uniq):
        end = uniq[i + 1][1] - 1 if i + 1 < len(uniq) else total
        out.append((title, pg, max(pg, end)))
    return out


def chapter_stats(segments, chapters, locked=None):
    """So lieu soát tung chuong + trang thai khoa."""
    locked = locked or {}
    status = {r["page"]: r for r in page_status(segments)}
    out = []
    for title, a, b in chapters or []:
        rows = [status[p] for p in range(a, b + 1) if p in status]
        total = sum(r["total"] for r in rows)
        reviewed = sum(r["reviewed"] for r in rows)
        yellow = sum(r["yellow"] for r in rows)
        key = f"{a}-{b}"
        out.append({
            "title": title, "page_from": a, "page_to": b, "key": key,
            "total": total, "reviewed": reviewed, "yellow": yellow,
            "real_yellow": sum(r["real_yellow"] for r in rows),
            "english": sum(r["english"] for r in rows),
            "percent": round(100.0 * reviewed / total, 1) if total else 100.0,
            "locked": bool(locked.get(key)),
            "finished": bool(total) and reviewed >= total and not yellow,
        })
    return out


def quality_rows(segments, total_pages=None, done_pages=None, limit=60,
                 ocr_pages=None):
    """Dong bao cao chat luong bam duoc: moi dong gan trang + seg_key
    doan vang dau tien cua trang de nhay thang vao trinh sua."""
    first_yellow = {}
    for s in segments or []:
        if s.get("status") in YELLOW_STATUSES:
            first_yellow.setdefault(int(s.get("page") or 0),
                                    s.get("seg_key") or "")
    rows = []
    for r in review_first_pages(segments, total_pages, done_pages,
                                limit=limit, ocr_pages=ocr_pages):
        parts = []
        if r["real_yellow"]:
            parts.append(f"{r['real_yellow']} chỗ vàng thân bài")
        if r["label_yellow"]:
            parts.append(f"{r['label_yellow']} nhãn ngắn vàng")
        if r["english"]:
            parts.append(f"{r['english']} đoạn còn nguyên gốc")
        if r["num_mismatch"]:
            parts.append(f"{r['num_mismatch']} lệch số/liều")
        if r["missing"]:
            parts.append(f"{r['missing']} nghi thiếu câu")
        if r.get("core1691"):
            parts.append(f"{r['core1691']} lỗi bảng/công thức/chú thích hình")
        if r.get("core1694"):
            parts.append(f"{r['core1694']} lỗi Anh sót/phủ định/"
                         f"ngoặc-đơn vị")
        for reason in (r.get("ocr_reasons") or [])[:2]:
            parts.append("OCR: " + reason)
        rows.append({"page": r["page"],
                     "seg_key": first_yellow.get(r["page"], ""),
                     "score": r["score"],
                     "text": f"Trang {r['page']}: " + " · ".join(parts)})
    return rows
