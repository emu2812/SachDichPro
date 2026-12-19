"""1.6.9.5 Lane A — loại trang sách + đích link/mục lục PDF
(đúng + nhanh, 0 lượt Google/Lens thêm): hàm thuần trên danh mục
segment/trang đã có và dict ánh xạ trang, không giao diện, không
mạng, không đoán chữ:

1. Phân loại trang (classify_pages / classify_segments): bìa
   (cover) / mục lục (toc, gồm bảng ký hiệu/viết tắt/hình/bảng) /
   chỉ mục (index) / tài liệu tham khảo (references) / thân sách
   (body). Tín hiệu: tiêu đề đầu trang (Anh/Việt), mẫu dòng
   (chấm dẫn + số trang, mục + số trang, trích dẫn năm/et al./DOI),
   vị trí trang trong sách, và trang tiếp nối cùng loại ngay sau.
   THẬN TRỌNG TUYỆT ĐỐI: chưa chắc = body (dịch bình thường) —
   không bao giờ bỏ dịch nội dung vì đoán. Chỉ references chắc
   chắn (tiêu đề rõ + mật độ trích dẫn cao, hoặc trang nối tiếp
   sau references với mật độ trích dẫn rất cao) mới được giữ gốc.
2. Quy tắc xử lý theo quyết định của user: mục lục/chỉ mục/bảng
   ký hiệu dịch như trang thường; references GIỮ NGUYÊN GỐC —
   đếm rõ + ghi lý do tiếng Việt, KHÔNG tô vàng lỗi (đây là giữ
   gốc có chủ đích, không phải lỗi chưa dịch; trong code hiện
   chưa có xử lý references riêng nên module này chốt quy ước:
   yellow=False, severity="info", kept_original=True); bìa dịch
   chữ tiêu đề. Trang references chắc chắn được bỏ qua khi gửi
   Google — báo cáo đếm số segment/ký tự/lượt gọi ước tính tiết
   kiệm được (ước tính theo lô ~3.700 ký tự/lượt như hiện tại).
3. Đích link nội bộ + mục lục (bookmarks) PDF: đối chiếu link/
   outline của file xuất với file gốc qua ánh xạ trang gốc->xuất
   (bỏ trang trắng/trùng, tách trang đôi, chèn trang): đích hỏng
   (ngoài khoảng trang), đích sai trang (không khớp ánh xạ),
   link/mục bị mất đều liệt kê kèm trang nguồn + đích. Kế hoạch
   sửa thuần (remap_plan): đích trỏ tới trang đã bỏ thì chuyển
   sang trang còn giữ gần nhất phía sau (không có thì phía
   trước) và gắn cờ cảnh báo để soát — không tự ý bỏ link, không
   đoán đích khác. check_doc_links đọc doc kiểu PyMuPDF (duck-
   typing: get_toc/get_links/len) nên test được bằng doc giả và
   không kéo thêm phụ thuộc vào module.

Quy ước số trang của module này: MỌI số trang vào/ra đều là
1-based (trang đầu = 1, như mục lục get_toc). Riêng link kiểu
PyMuPDF (page 0-based) chỉ xuất hiện trong check_doc_links và
được đổi sang 1-based ngay tại đó.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

PAGE_TYPES_VI = {
    "cover": "bìa/trang tựa",
    "toc": "mục lục/bảng ký hiệu",
    "index": "chỉ mục",
    "references": "tài liệu tham khảo",
    "body": "thân sách",
}

# Quy tắc xử lý từng loại (quyết định của user, xem docstring).
HANDLING = {
    "cover": {"translate": True, "yellow": False,
              "action_vi": "dịch chữ tiêu đề trên bìa"},
    "toc": {"translate": True, "yellow": False,
            "action_vi": "dịch như trang thường"},
    "index": {"translate": True, "yellow": False,
              "action_vi": "dịch như trang thường"},
    "references": {"translate": False, "yellow": False,
                   "kept_original": True,
                   "action_vi": "giữ nguyên gốc theo quy định, "
                                "đếm rõ, không tô vàng lỗi"},
    "body": {"translate": True, "yellow": False,
             "action_vi": "dịch như trang thường"},
}

# Bằng chứng dọn giao diện 1.6.9.5 lane A: không thêm điều khiển.
# Kết quả phân loại + link hỏng đi vào hộp thoại danh sách soát
# sẵn có của trình sửa (cùng đường liệt kê chỗ cần soát); số nhóm
# menu và số mục giữ nguyên (integration lane nối, đo ở cổng PC).
DECLUTTER_1695 = [
    {"where": "Trình sửa > Danh sách",
     "removed": "(không bỏ mục nào)",
     "merged_into": "hộp thoại danh sách soát sẵn có (thêm dòng "
                    "loại trang/link hỏng, không thêm mục menu)",
     "evidence": "cùng một việc liệt kê chỗ cần soát bấm nhảy tới "
                 "trang; thêm mục riêng là trùng đường"},
]

_GOOGLE_BATCH_CHARS = 3700  # lô hiện tại ~3.700 ký tự/lượt gọi


def _norm(text):
    return " ".join(unicodedata.normalize(
        "NFC", str(text or "")).split())


def _fold(text):
    """Bỏ dấu + thường hoá để khớp tiêu đề Anh/Việt."""
    s = unicodedata.normalize("NFD", _norm(text).casefold())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").strip(" .:;—-")


_HEADINGS = {
    "toc": {"contents", "table of contents", "muc luc",
            "list of figures", "list of tables",
            "list of abbreviations", "abbreviations",
            "list of symbols", "symbols", "notation",
            "bang ky hieu", "ky hieu", "viet tat",
            "danh muc hinh", "danh muc bang",
            "danh muc viet tat", "danh muc ky hieu"},
    "index": {"index", "subject index", "author index",
              "name index", "chi muc", "muc luc tra cuu",
              "bang tra cuu"},
    "references": {"references", "bibliography",
                   "selected references", "further reading",
                   "tai lieu tham khao", "tham khao"},
}


def _heading_type(line):
    """Tiêu đề đầu trang khớp đúng một loại đã biết, hoặc None.
    Chấp nhận tiền tố số chương ('12 References', 'Chương 3. Mục
    lục' không khớp vì còn chữ sau — cố ý thận trọng)."""
    f = _fold(line)
    f = re.sub(r"^(chapter|chuong|phan|part)?\s*\d{1,3}\s*[.:]?\s+",
               "", f)
    for kind, names in _HEADINGS.items():
        if f in names:
            return kind
    return None


_DOT_LEADER = re.compile(r"(\.\s*){3,}\s*\d{1,4}\s*$")
_TOC_LINE = re.compile(r"^.{2,90}?\s{2,}\d{1,4}\s*$")
_INDEX_LINE = re.compile(
    r"^[^.!?]{2,70}?,\s*\d{1,4}(\s*[-–,]\s*\d{1,4})*\s*$")
_YEAR = re.compile(r"\b(1[89]|20)\d{2}[a-z]?\b")
_CITATION = re.compile(
    r"(\bet al\.?\b|\bdoi\s*:|10\.\d{4,}/|\bvol\.?\s*\d|"
    r"\bpp?\.\s*\d+\s*[-–]\s*\d+|\(\d{4}\)|\b\d{4}\s*;\s*\d+\s*:)",
    re.IGNORECASE)
_NUMBERED_REF = re.compile(r"^\[?\d{1,3}[\].)]\s+[A-ZÀ-Ỹ]")


def _lines_of(page):
    """Các dòng chữ của 1 trang từ segments (orig/text) hoặc text."""
    lines = []
    for seg in page.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        if str(seg.get("role") or "") == "header_footer":
            continue
        text = _norm(seg.get("orig") or seg.get("text") or "")
        if text:
            lines.append((text, seg))
    if not lines and page.get("text"):
        lines = [(_norm(t), {}) for t in
                 str(page["text"]).splitlines() if _norm(t)]
    return lines


def _ratios(lines):
    n = max(1, len(lines))
    dot = sum(1 for t, _ in lines if _DOT_LEADER.search(t))
    toc = sum(1 for t, _ in lines
              if _DOT_LEADER.search(t) or _TOC_LINE.match(t))
    idx = sum(1 for t, _ in lines if _INDEX_LINE.match(t))
    cit = sum(1 for t, _ in lines
              if _YEAR.search(t) and (_CITATION.search(t)
                                      or _NUMBERED_REF.match(t)
                                      or len(t) <= 220))
    numbered = sum(1 for t, _ in lines if _NUMBERED_REF.match(t))
    return {"n": len(lines), "dot": dot / n, "toc": toc / n,
            "index": idx / n, "citation": cit / n,
            "numbered_ref": numbered / n}


def _classify_one(page, total, prev_type):
    """(loại, độ chắc 'high'/'medium', lý do tiếng Việt)."""
    pno = int(page.get("page") or 0)
    lines = _lines_of(page)
    texts = [t for t, _ in lines]
    chars = sum(len(t) for t in texts)
    r = _ratios(lines)
    pos = (pno / total) if total else 0.0
    head = None
    for t in texts[:3]:
        head = _heading_type(t)
        if head:
            break

    # --- references: loại DUY NHẤT được bỏ dịch nên siết nhất.
    if head == "references" and r["n"] >= 3 \
            and r["citation"] >= 0.4:
        return ("references", "high",
                f"tiêu đề tài liệu tham khảo + {r['citation']:.0%} "
                f"dòng dạng trích dẫn ({r['n']} dòng)")
    if prev_type == "references" and r["n"] >= 4 \
            and r["citation"] >= 0.65:
        return ("references", "high",
                f"trang nối tiếp tài liệu tham khảo, "
                f"{r['citation']:.0%} dòng dạng trích dẫn")
    if head == "references":
        # Có tiêu đề nhưng nội dung không giống trích dẫn: chưa
        # chắc -> dịch như thân sách, không bỏ nội dung vì đoán.
        return ("body", "medium",
                "có tiêu đề tài liệu tham khảo nhưng ít dòng "
                "trích dẫn — chưa chắc, dịch như thân sách")

    # --- mục lục / bảng ký hiệu: dịch như thường, sai cũng chỉ
    # sai nhãn, không mất nội dung.
    if head == "toc":
        return ("toc", "high", "tiêu đề mục lục/bảng ký hiệu rõ")
    if prev_type == "toc" and r["n"] >= 4 and r["toc"] >= 0.5:
        return ("toc", "high",
                f"trang nối tiếp mục lục, {r['toc']:.0%} dòng "
                f"mục + số trang")
    if r["n"] >= 5 and r["dot"] >= 0.5 and (
            pos <= 0.25 or (total <= 30 and pno <= 12
                            and pos <= 0.5)):
        return ("toc", "high",
                f"{r['dot']:.0%} dòng chấm dẫn + số trang ở đầu sách")

    # --- chỉ mục: dịch như thường.
    if head == "index" and (r["index"] >= 0.3 or r["n"] <= 3):
        return ("index", "high", "tiêu đề chỉ mục rõ")
    if prev_type == "index" and r["n"] >= 5 and r["index"] >= 0.5:
        return ("index", "high",
                f"trang nối tiếp chỉ mục, {r['index']:.0%} dòng "
                f"mục + số trang")
    if r["n"] >= 8 and r["index"] >= 0.65 and pos >= 0.6 \
            and r["dot"] < 0.2:
        return ("index", "high",
                f"{r['index']:.0%} dòng mục + số trang ở cuối sách")

    # --- bìa/trang tựa: chỉ 2 trang đầu, ít chữ, không đoạn dài.
    if pno <= 2 and 1 <= len(lines) <= 10 and chars <= 700 \
            and all(len(t) <= 160 for t in texts) \
            and not any(_YEAR.search(t) and _CITATION.search(t)
                        for t in texts):
        return ("cover", "high",
                f"trang {pno}, {len(lines)} dòng ngắn "
                f"({chars} ký tự), không có đoạn văn dài")

    return ("body", "medium",
            "không đủ dấu hiệu chắc của loại khác — dịch như "
            "thân sách (không bỏ nội dung vì đoán)")


def classify_pages(pages, total_pages=None):
    """Phân loại từng trang. pages: [{page, segments:[{orig,role}]
    hoặc text}]. Trả báo cáo dict: rows từng trang (loại, nhãn
    Việt, độ chắc, lý do, quy tắc xử lý, số segment/ký tự), đếm
    theo loại, và phần tiết kiệm Google nhờ references giữ gốc."""
    pages = [p for p in (pages or []) if isinstance(p, dict)]
    pages = sorted(pages, key=lambda p: int(p.get("page") or 0))
    total = int(total_pages or 0) or (
        max((int(p.get("page") or 0) for p in pages), default=0))
    rows, prev = [], None
    for page in pages:
        kind, conf, reason = _classify_one(page, total, prev)
        lines = _lines_of(page)
        segs = [s for s in (page.get("segments") or [])
                if isinstance(s, dict)]
        rule = HANDLING[kind]
        rows.append({
            "page": int(page.get("page") or 0), "type": kind,
            "type_vi": PAGE_TYPES_VI[kind], "confidence": conf,
            "reason_vi": reason, "translate": rule["translate"],
            "yellow": rule["yellow"],
            "kept_original": bool(rule.get("kept_original")),
            "action_vi": rule["action_vi"],
            "segments": len(segs) or len(lines),
            "chars": sum(len(t) for t, _ in lines)})
        prev = kind
    counts = Counter(r["type"] for r in rows)
    ref = [r for r in rows if r["type"] == "references"]
    saved_chars = sum(r["chars"] for r in ref)
    return {
        "rows": rows, "total_pages": total,
        "counts": {k: counts.get(k, 0) for k in PAGE_TYPES_VI},
        "references_pages": [r["page"] for r in ref],
        "google_saved": {
            "pages": len(ref),
            "segments": sum(r["segments"] for r in ref),
            "chars": saved_chars,
            "calls_est": int(math.ceil(
                saved_chars / _GOOGLE_BATCH_CHARS)) if saved_chars
            else 0},
        "summary_vi": _summary_vi(counts, ref, saved_chars)}


def _summary_vi(counts, ref, saved_chars):
    parts = [f"{PAGE_TYPES_VI[k]} {counts.get(k, 0)} trang"
             for k in PAGE_TYPES_VI if counts.get(k)]
    s = "Loại trang: " + (", ".join(parts) or "không có trang")
    if ref:
        calls = int(math.ceil(saved_chars / _GOOGLE_BATCH_CHARS))
        s += (f". Tài liệu tham khảo giữ nguyên gốc "
              f"{len(ref)} trang (trang "
              f"{', '.join(str(r['page']) for r in ref)}), "
              f"không tô vàng lỗi, tiết kiệm khoảng "
              f"{saved_chars} ký tự / {calls} lượt gọi Google "
              f"(ước tính lô {_GOOGLE_BATCH_CHARS} ký tự).")
    return s


def classify_segments(segments, total_pages=None):
    """Như classify_pages nhưng nhận danh mục segment phẳng của
    cả sách (mỗi segment có page + orig)."""
    by_page = {}
    for seg in segments or []:
        if isinstance(seg, dict):
            by_page.setdefault(int(seg.get("page") or 0),
                               []).append(seg)
    pages = [{"page": p, "segments": s}
             for p, s in sorted(by_page.items())]
    return classify_pages(pages, total_pages=total_pages)


# ------------------------------------------- link/mục lục PDF

def _norm_mapping(mapping):
    """Ánh xạ trang gốc (1-based) -> trang xuất (1-based) hoặc
    None (trang bị bỏ: trắng/trùng). Nhận dict {gốc: xuất/None}
    (khoá int hoặc str) hoặc list (phần tử i = trang gốc i+1)."""
    out = {}
    if isinstance(mapping, (list, tuple)):
        items = enumerate(mapping, start=1)
    elif isinstance(mapping, dict):
        items = mapping.items()
    else:
        return out
    for src, dst in items:
        try:
            src_i = int(src)
        except (TypeError, ValueError):
            continue
        try:
            out[src_i] = int(dst) if dst is not None else None
        except (TypeError, ValueError):
            out[src_i] = None
    return out


def remap_destination(src_page, mapping, out_pages=None):
    """Đích đúng trong file xuất cho 1 trang gốc. Trả dict:
    page (1-based/None), action: keep|remapped|next_surviving|
    prev_surviving|dropped|unknown, reason_vi. Trang đích bị bỏ
    -> trang còn giữ gần nhất phía sau (trước nếu không có sau),
    gắn cờ để soát; không trang nào còn giữ -> dropped."""
    m = _norm_mapping(mapping)
    try:
        src = int(src_page)
    except (TypeError, ValueError):
        return {"page": None, "action": "unknown",
                "reason_vi": f"đích trang không đọc được: "
                             f"{src_page!r}"}
    if src not in m:
        if not m:
            return {"page": src, "action": "keep",
                    "reason_vi": "không có ánh xạ trang, giữ nguyên"}
        return {"page": None, "action": "unknown",
                "reason_vi": f"trang gốc {src} không có trong "
                             f"ánh xạ trang"}
    dst = m[src]
    if dst is not None:
        if out_pages and not (1 <= dst <= int(out_pages)):
            return {"page": None, "action": "dropped",
                    "reason_vi": f"ánh xạ trỏ tới trang xuất {dst} "
                                 f"ngoài khoảng 1–{out_pages}"}
        return {"page": dst,
                "action": "keep" if dst == src else "remapped",
                "reason_vi": (f"trang gốc {src} -> trang xuất {dst}"
                              if dst != src else
                              f"trang {src} giữ nguyên vị trí")}
    for cand in range(src + 1, max(m) + 1):
        if m.get(cand) is not None:
            return {"page": m[cand], "action": "next_surviving",
                    "reason_vi": f"trang gốc {src} đã bị bỏ "
                                 f"(trắng/trùng), chuyển đích sang "
                                 f"trang còn giữ kế tiếp (gốc {cand} "
                                 f"-> xuất {m[cand]}) — cần soát"}
    for cand in range(src - 1, 0, -1):
        if m.get(cand) is not None:
            return {"page": m[cand], "action": "prev_surviving",
                    "reason_vi": f"trang gốc {src} đã bị bỏ và "
                                 f"không còn trang sau, chuyển đích "
                                 f"sang trang còn giữ trước đó (gốc "
                                 f"{cand} -> xuất {m[cand]}) — cần soát"}
    return {"page": None, "action": "dropped",
            "reason_vi": f"trang gốc {src} đã bị bỏ và không còn "
                         f"trang nào được giữ"}


def _issue(kind, from_page, target, expected, reason, title=""):
    return {"kind": kind, "from_page": from_page,
            "target_page": target, "expected_page": expected,
            "title": title, "reason_vi": reason,
            "severity": "yellow", "yellow": True}


LINK_KINDS_VI = {
    "link_broken": "link nội bộ trỏ tới trang không tồn tại",
    "link_wrong_page": "link nội bộ trỏ sai trang",
    "link_missing": "link nội bộ của bản gốc bị mất ở bản xuất",
    "link_target_removed": "link trỏ tới trang đã bị bỏ",
    "outline_broken": "mục lục trỏ tới trang không tồn tại",
    "outline_wrong_page": "mục lục trỏ sai trang",
    "outline_missing": "mục lục của bản gốc bị mất ở bản xuất",
    "outline_target_removed": "mục lục trỏ tới trang đã bị bỏ",
}


def check_links(src_links, out_links, mapping, out_pages,
                src_pages=None):
    """Đối chiếu link nội bộ gốc/xuất. Mỗi link: {from_page,
    target_page (1-based), kind ('goto'/'uri'/...), title?}.
    Link ngoài (uri) bỏ qua. Ghép theo thứ tự trong từng trang
    nguồn đã ánh xạ. Trả {issues, checked, ok, summary_vi}."""
    m = _norm_mapping(mapping)
    out_pages = int(out_pages or 0)
    src_links = [l for l in (src_links or [])
                 if isinstance(l, dict)
                 and str(l.get("kind") or "goto") in
                 ("goto", "named", "1", "4")]
    out_by_from = {}
    for l in out_links or []:
        if isinstance(l, dict) and str(l.get("kind") or "goto") \
                in ("goto", "named", "1", "4"):
            out_by_from.setdefault(
                int(l.get("from_page") or 0), []).append(l)
    issues, checked, used = [], 0, Counter()
    for link in src_links:
        checked += 1
        frm = int(link.get("from_page") or 0)
        tgt = link.get("target_page")
        title = str(link.get("title") or "")
        try:
            tgt_i = int(tgt)
        except (TypeError, ValueError):
            issues.append(_issue(
                "link_broken", frm, tgt, None,
                f"trang {frm}: link đích không đọc được ({tgt!r})",
                title))
            continue
        if src_pages and not (1 <= tgt_i <= int(src_pages)):
            issues.append(_issue(
                "link_broken", frm, tgt_i, None,
                f"trang {frm}: link gốc đã trỏ tới trang {tgt_i} "
                f"ngoài khoảng 1–{src_pages} của bản gốc", title))
            continue
        exp = remap_destination(tgt_i, m, out_pages)
        frm_out = remap_destination(frm, m, out_pages)["page"] \
            if m else frm
        cands = out_by_from.get(frm_out, [])
        idx = used[frm_out]
        used[frm_out] += 1
        actual = cands[idx] if idx < len(cands) else None
        if exp["action"] in ("next_surviving", "prev_surviving"):
            issues.append(_issue(
                "link_target_removed", frm, tgt_i, exp["page"],
                f"trang {frm}: {exp['reason_vi']}", title))
        if actual is None:
            if exp["page"] is not None:
                issues.append(_issue(
                    "link_missing", frm, tgt_i, exp["page"],
                    f"trang {frm}: link tới trang gốc {tgt_i} "
                    f"(xuất {exp['page']}) không còn ở bản xuất",
                    title))
            continue
        try:
            act_i = int(actual.get("target_page"))
        except (TypeError, ValueError):
            act_i = None
        if act_i is None or not (1 <= act_i <= out_pages):
            issues.append(_issue(
                "link_broken", frm, act_i, exp["page"],
                f"trang {frm}: link ở bản xuất trỏ tới trang "
                f"{act_i} ngoài khoảng 1–{out_pages}", title))
        elif exp["page"] is not None and act_i != exp["page"]:
            issues.append(_issue(
                "link_wrong_page", frm, act_i, exp["page"],
                f"trang {frm}: link trỏ tới trang xuất {act_i}, "
                f"đúng ra phải là {exp['page']} (trang gốc "
                f"{tgt_i})", title))
    return {"issues": issues, "checked": checked,
            "ok": checked - len({(i["from_page"], i["target_page"])
                                 for i in issues}),
            "summary_vi": _link_summary_vi("Link nội bộ", checked,
                                           issues)}


def _toc_rows(toc):
    rows = []
    for e in toc or []:
        try:
            rows.append((int(e[0]), str(e[1]), int(e[2])))
        except (TypeError, ValueError, IndexError):
            continue
    return rows


def check_outline(src_toc, out_toc, mapping, out_pages,
                  src_pages=None):
    """Đối chiếu mục lục (bookmarks) gốc/xuất: [(cấp, tiêu đề,
    trang 1-based)]. Tiêu đề khác nhau là bình thường (đã dịch)
    nên chỉ so cấp + thứ tự + trang đích theo ánh xạ. Mục không
    đích (trang <= 0 ở cả hai bên) là hợp lệ."""
    m = _norm_mapping(mapping)
    out_pages = int(out_pages or 0)
    src_rows, out_rows = _toc_rows(src_toc), _toc_rows(out_toc)
    issues = []
    for i, (lvl, title, pg) in enumerate(src_rows):
        if i >= len(out_rows):
            issues.append(_issue(
                "outline_missing", pg, pg, None,
                f"mục lục «{title}» (trang gốc {pg}) không còn "
                f"ở bản xuất", title))
            continue
        o_lvl, _o_title, o_pg = out_rows[i]
        if pg <= 0:
            if o_pg > 0:
                issues.append(_issue(
                    "outline_wrong_page", pg, o_pg, None,
                    f"mục lục «{title}» gốc không có đích nhưng "
                    f"bản xuất trỏ tới trang {o_pg}", title))
            continue
        if src_pages and pg > int(src_pages):
            issues.append(_issue(
                "outline_broken", pg, o_pg, None,
                f"mục lục «{title}» gốc đã trỏ tới trang {pg} "
                f"ngoài khoảng 1–{src_pages}", title))
            continue
        exp = remap_destination(pg, m, out_pages)
        if exp["action"] in ("next_surviving", "prev_surviving"):
            issues.append(_issue(
                "outline_target_removed", pg, o_pg, exp["page"],
                f"mục lục «{title}»: {exp['reason_vi']}", title))
        if o_pg <= 0:
            if exp["page"] is not None:
                issues.append(_issue(
                    "outline_broken", pg, o_pg, exp["page"],
                    f"mục lục «{title}» mất đích ở bản xuất, đúng "
                    f"ra trang {exp['page']}", title))
        elif o_pg > out_pages:
            issues.append(_issue(
                "outline_broken", pg, o_pg, exp["page"],
                f"mục lục «{title}» trỏ tới trang {o_pg} ngoài "
                f"khoảng 1–{out_pages}", title))
        elif exp["page"] is not None and o_pg != exp["page"]:
            issues.append(_issue(
                "outline_wrong_page", pg, o_pg, exp["page"],
                f"mục lục «{title}» trỏ tới trang xuất {o_pg}, "
                f"đúng ra phải là {exp['page']} (trang gốc {pg})",
                title))
        if o_lvl != lvl:
            issues.append(_issue(
                "outline_wrong_page", pg, o_pg, exp["page"],
                f"mục lục «{title}» lệch cấp {lvl} -> {o_lvl}",
                title))
    for lvl, title, pg in out_rows[len(src_rows):]:
        if pg > out_pages:
            issues.append(_issue(
                "outline_broken", pg, pg, None,
                f"mục lục thừa «{title}» trỏ tới trang {pg} "
                f"ngoài khoảng 1–{out_pages}", title))
    return {"issues": issues, "checked": len(src_rows),
            "ok": len(src_rows) - len(issues),
            "summary_vi": _link_summary_vi("Mục lục",
                                           len(src_rows), issues)}


def _link_summary_vi(what, checked, issues):
    if not issues:
        return f"{what}: {checked} đích đều đúng trang."
    kinds = Counter(i["kind"] for i in issues)
    detail = ", ".join(f"{LINK_KINDS_VI.get(k, k)}: {n}"
                       for k, n in sorted(kinds.items()))
    return (f"{what}: kiểm {checked} đích, {len(issues)} vấn đề "
            f"({detail}).")


def remap_plan(src_links, src_toc, mapping, out_pages):
    """Kế hoạch sửa đích an toàn (thuần, chưa chạm file): mỗi
    dòng {what: link|outline, from_page/title, src_target,
    new_target, action, reason_vi}. Integration lane áp bằng
    update_link/set_toc của PyMuPDF; dòng dropped/unknown phải
    báo user, không tự bỏ im lặng."""
    plan = []
    for link in src_links or []:
        if not isinstance(link, dict) or str(
                link.get("kind") or "goto") not in \
                ("goto", "named", "1", "4"):
            continue
        r = remap_destination(link.get("target_page"), mapping,
                              out_pages)
        plan.append({"what": "link",
                     "from_page": link.get("from_page"),
                     "title": str(link.get("title") or ""),
                     "src_target": link.get("target_page"),
                     "new_target": r["page"],
                     "action": r["action"],
                     "reason_vi": r["reason_vi"]})
    for lvl, title, pg in _toc_rows(src_toc):
        if pg <= 0:
            plan.append({"what": "outline", "level": lvl,
                         "title": title, "src_target": pg,
                         "new_target": pg, "action": "keep",
                         "reason_vi": "mục không đích, giữ nguyên"})
            continue
        r = remap_destination(pg, mapping, out_pages)
        plan.append({"what": "outline", "level": lvl,
                     "title": title, "src_target": pg,
                     "new_target": r["page"], "action": r["action"],
                     "reason_vi": r["reason_vi"]})
    return plan


def _doc_links(doc):
    """Link nội bộ của doc kiểu PyMuPDF -> dạng 1-based của
    module. kind 1=GOTO, 4=NAMED (đã được MuPDF giải ra trang);
    link ngoài (2=URI...) bỏ qua."""
    links = []
    for pno in range(len(doc)):
        for lk in doc[pno].get_links() or []:
            if lk.get("kind") not in (1, 4):
                continue
            tgt = lk.get("page")
            links.append({
                "from_page": pno + 1, "kind": "goto",
                "target_page": (int(tgt) + 1
                                if isinstance(tgt, int) else None),
                "xref": lk.get("xref")})
    return links


def check_doc_links(src_doc, out_doc, mapping):
    """Kiểm link + mục lục trên doc thật (PyMuPDF hoặc giả lập
    cùng giao diện). Không bao giờ ném lỗi vì doc lạ: trả
    issues rỗng + ghi chú nếu không đọc được."""
    try:
        src_links, out_links = _doc_links(src_doc), \
            _doc_links(out_doc)
        src_toc = src_doc.get_toc() or []
        out_toc = out_doc.get_toc() or []
        out_pages, src_pages = len(out_doc), len(src_doc)
    except Exception as e:  # noqa: BLE001
        return {"issues": [], "checked": 0, "ok": 0,
                "summary_vi": f"Không đọc được link/mục lục để "
                              f"kiểm ({type(e).__name__})."}
    links = check_links(src_links, out_links, mapping, out_pages,
                        src_pages)
    outline = check_outline(src_toc, out_toc, mapping, out_pages,
                            src_pages)
    issues = links["issues"] + outline["issues"]
    return {"issues": issues,
            "checked": links["checked"] + outline["checked"],
            "ok": links["ok"] + outline["ok"],
            "links": links, "outline": outline,
            "summary_vi": links["summary_vi"] + " "
            + outline["summary_vi"]}
