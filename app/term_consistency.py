"""1.6.8: Kiểm tra thuật ngữ dịch có thống nhất trong cả sách (DEFERRED_vi mục 5).

CHỈ BÁO CÁO - không sửa chữ nào, không tô thêm vàng, không gửi mạng.

Hai loại kiểm (đối chiếu THEO TRANG: chữ gốc trang i <-> bản dịch trang i):
  1. Thuật ngữ có bản dịch đã chốt (bảng thuật ngữ của người dùng; tự điển y khoa của app
     khi dịch Anh -> Việt): trang có thuật ngữ gốc mà bản dịch KHÔNG có bản dịch đã chốt.
     - Bảng của người dùng: báo MỌI trang thiếu (người dùng đã chọn rõ).
     - Tự điển y khoa: chỉ báo khi KHÔNG thống nhất (có trang dùng đúng VÀ có trang thiếu),
       để không báo tràn những từ Google dịch cách khác ngay từ đầu.
  2. Ký hiệu/chữ viết tắt phải giữ nguyên (IL-2, TNF-α, CD4, HLA-DR...): xuất hiện ở chữ gốc
     của >= 2 trang, có trang bản dịch giữ nguyên VÀ có trang bản dịch mất/đổi.
Giới hạn (ghi trong báo cáo): đối chiếu theo trang, không theo câu; Google có thể dùng từ
đồng nghĩa đúng nghĩa -> có thể báo thừa; đây là danh sách để người dùng xem lại.
"""

from __future__ import annotations

import re
import unicodedata

MAX_LIST = 15
_SYM_RE = re.compile(r"(?<![\w\-])(?=[A-Za-z0-9α-ωΑ-Ω\-+/]*[A-Z])(?=[A-Za-z0-9α-ωΑ-Ω\-+/]*(?:\d|[α-ωΑ-Ω]|[A-Z].*[A-Z]))"
                     r"[A-Za-z0-9α-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω\-+/]*[A-Za-z0-9α-ωΑ-Ω](?![\w])")


def _n(s):
    return unicodedata.normalize("NFC", str(s or ""))


def _has(text_low, phrase_low):
    """phrase có trong text (không phân biệt hoa thường), ranh giới không phải chữ/số."""
    if not phrase_low:
        return False
    return re.search(r"(?<![\w])" + re.escape(phrase_low) + r"(?![\w])", text_low) is not None


def _symbols(text):
    out = set()
    for m in _SYM_RE.finditer(text):
        tok = m.group(0).strip("-+/")
        if len(tok) >= 2 and not tok.isdigit() and not re.search(r"[a-z]{3,}", tok):  # 'B-cell' = chu thuong, bo
            out.add(tok)
    return out


def check(pages, user_glossary=None, medical=False, src_lang="en", dst_lang="vi", all_terms=False):
    """pages: [{page_no, orig, trans}]. Trả {'terms': [...], 'symbols': [...], 'pages': n}.
    all_terms=True (Xuất Word 0b (k) bảng thuật ngữ): trả MỌI thuật ngữ có trong chữ gốc, kể cả thống nhất."""
    pg = []
    for i, p in enumerate(pages or []):
        o, t = _n(p.get("orig")), _n(p.get("trans"))
        if o.strip() and t.strip():
            pg.append((int(p.get("page_no", i)) + 1, o, o.lower(), t, t.lower()))
    rep = {"terms": [], "symbols": [], "pages": len(pg)}
    if not pg:
        return rep
    gl = []
    for k, v in (user_glossary or {}).items():
        if str(k).strip() and str(v).strip():
            gl.append((_n(k).strip().lower(), _n(v).strip().lower(), "user"))
    if medical and str(src_lang or "").startswith("en") and str(dst_lang or "").startswith("vi"):
        from .medical import MEDICAL_GLOSSARY

        have = {g[0] for g in gl}
        # cum dai truoc de 'small intestine' khong bi tinh vao 'intestine'
        for k, v in sorted(MEDICAL_GLOSSARY.items(), key=lambda kv: -len(kv[0])):
            kl = _n(k).lower()
            if kl not in have and str(v).strip():
                gl.append((kl, _n(v).strip().lower(), "medical"))
    longer = [g[0] for g in gl]
    for term, target, kind in gl:
        ok, miss = [], []
        sup = [x for x in longer if x != term and term in x]
        for no, _o, ol, _t, tl in pg:
            if not _has(ol, term):
                continue
            for x in sup:  # bo cum dai hon chua term (vd 'small intestine' khi kiem 'intestine')
                ol = re.sub(r"(?<![\w])" + re.escape(x) + r"(?![\w])", " ", ol)
            if not _has(ol, term):
                continue
            (ok if _has(tl, target) else miss).append(no)
        if (all_terms and (ok or miss)) or (miss and (kind == "user" or ok)):
            rep["terms"].append({"term": term, "target": target, "kind": kind, "ok_pages": ok, "miss_pages": miss})
    sym_src = {}
    for no, o, _ol, t, _tl in pg:
        for s in _symbols(o):
            sym_src.setdefault(s, []).append((no, s in t))
    for s, lst in sorted(sym_src.items()):
        kept = [no for no, k in lst if k]
        lost = [no for no, k in lst if not k]
        if len(lst) >= 2 and kept and lost:
            rep["symbols"].append({"sym": s, "kept_pages": kept, "lost_pages": lost})
    rep["terms"].sort(key=lambda d: (d["kind"] != "user", -len(d["miss_pages"])))
    rep["symbols"].sort(key=lambda d: -len(d["lost_pages"]))
    return rep


def _pages(lst):
    s = ", ".join(str(x) for x in lst[:12])
    return s + (" …" if len(lst) > 12 else "")


def format_lines(rep, t):
    """t(key, **kw) = hàm chuỗi theo ngôn ngữ giao diện. Trả (dòng tóm tắt | None, [dòng chi tiết])."""
    nt, ns = len(rep.get("terms") or []), len(rep.get("symbols") or [])
    if not nt and not ns:
        return None, []
    head = t("term_head", n=nt + ns)
    det = [t("term_detail_head")]
    for d in (rep.get("terms") or [])[:MAX_LIST]:
        det.append(t("term_line_user" if d["kind"] == "user" else "term_line_med", term=d["term"], target=d["target"],
                     ok=len(d["ok_pages"]), miss=_pages(d["miss_pages"])))
    for d in (rep.get("symbols") or [])[:MAX_LIST]:
        det.append(t("term_line_sym", sym=d["sym"], ok=len(d["kept_pages"]), miss=_pages(d["lost_pages"])))
    more = max(0, nt - MAX_LIST) + max(0, ns - MAX_LIST)
    if more:
        det.append(t("term_more", n=more))
    det.append(t("term_limit"))
    return head, det
