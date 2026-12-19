"""1.6.9.0 Lane A - ba viec cot loi dich sach, ham thuan (khong giao dien,
khong mang, khong doan chu):

1. Doan giong het lap lai trong sach: chuan hoa HINH THUC phan doan
   (khoang trang, ligature, dau ngoac cong, gach noi cuoi dong) de nhan
   ra cung mot doan -> dich 1 lan, dung lai moi cho, nhat quan, tiet
   kiem luot Google. Khong chuan hoa noi dung: so/lieu/don vi/phu dinh/
   hoa-thuong giu nguyen trong khoa, khac 1 chu so la khac doan.
2. Trang OCR/Lens chat luong thap: cham diem + ly do tieng Viet de
   xep hang "soat truoc", dua tren tin hieu da co (dong tin cay thap,
   tu nghi ngo, vung khong doc duoc, Lens chua doc lai, co vang OCR
   trong danh muc). Chi xep hang, khong sua/doan chu.
3. Kiem tra noi cau qua cot / qua trang TRUOC khi dich: doan A ket
   thuc giua cau + doan B mo dau nhu phan tiep theo + hinh hoc cot/
   trang khop -> "noi" (dich chung 1 lan); khong chac -> "soat"
   (bao vang, khong doan noi); con lai -> khong noi.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

# ---------------------------------------------------------------- 1. trung lap

_PLACEHOLDER_RE = re.compile(r"__\s*(SD(?:F)?)\s*(\d+)\s*__", re.IGNORECASE)


def dup_norm(text):
    """Dang chuan hoa de nhan doan GIONG HET ve noi dung, chi khac hinh
    thuc phan doan. Giu nguyen hoa/thuong, so, dau cau co nghia."""
    t = unicodedata.normalize("NFC", str(text or ""))
    for a, b in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"),
                 ("ﬄ", "ffl"), ("­", ""), ("‐", "-"), ("‑", "-"),
                 ("‒", "-"), ("–", "-"), ("—", "-"), ("‘", "'"),
                 ("’", "'"), ("“", '"'), ("”", '"')):
        t = t.replace(a, b)
    t = _PLACEHOLDER_RE.sub(
        lambda m: f"__{m.group(1).upper()}{int(m.group(2))}__", t)
    # Tu bi cat bang gach noi cuoi dong: "polypep- tide" -> "polypeptide".
    # Chi khi sau gach la chu thuong (tu ghep "Insulin- dependent" thanh
    # "Insulindependent" la sai - mau do co khoang trang sau gach nhung
    # phan sau la tu doc lap; phan biet bang do dai manh truoc gach:
    # manh cat dong thuong khong phai tu tron ven... khong chac thi
    # KHONG noi: chi noi khi manh sau gach <= 4 chu cai (duoi tu) hoac
    # manh truoc <= 3 chu cai. Con lai giu "Insulin-dependent".
    def _hyph(m):
        a, b = m.group(1), m.group(2)
        if len(b) <= 4 or len(a) <= 3:
            return a + b
        return a + "-" + b
    t = re.sub(r"([A-Za-zÀ-ỹ]+)-\s+([a-zà-ỹ]+)", _hyph, t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;:!?%\)\]])", r"\1", t)
    t = re.sub(r"([\(\[])\s+", r"\1", t)
    t = re.sub(r"\s*/\s*", "/", t)
    return t


def dup_key(text, src="", dst="", specialty="", glossary=None,
            medical_glossary=False, provider=""):
    """Khoa doan trung: noi dung chuan hoa + cau hinh dich. Doi chuyen
    nganh/tu dien/ngon ngu -> khac khoa (ban dich co the khac dung)."""
    g = ""
    if glossary:
        g = hashlib.sha256(repr(sorted(
            (str(k).lower(), str(v)) for k, v in glossary.items()
        )).encode()).hexdigest()[:12]
    raw = "|".join((str(src or ""), str(dst or ""), str(specialty or ""),
                    g, "1" if medical_glossary else "0",
                    str(provider or ""), dup_norm(text)))
    return hashlib.sha256(raw.encode()).hexdigest()


def duplicate_groups(segments, min_count=2):
    """Nhom doan giong het trong danh muc: [{orig, norm, count, pages,
    seg_keys, trans_variants, inconsistent}]. inconsistent = cung goc
    ma ban dich khac nhau (can thong nhat). Sap theo so cho giam dan."""
    groups = {}
    for s in segments or []:
        orig = str(s.get("orig") or "")
        norm = dup_norm(orig)
        if not norm:
            continue
        g = groups.setdefault(norm, {
            "orig": orig, "norm": norm, "count": 0, "pages": [],
            "seg_keys": [], "trans_variants": {}, "edited": 0})
        g["count"] += 1
        page = int(s.get("page") or 0)
        if page and page not in g["pages"]:
            g["pages"].append(page)
        g["seg_keys"].append(s.get("seg_key") or "")
        trans = " ".join(str(s.get("trans") or "").split())
        if trans:
            g["trans_variants"][trans] = g["trans_variants"].get(trans, 0) + 1
        if s.get("edited"):
            g["edited"] += 1
    out = []
    for g in groups.values():
        if g["count"] < min_count:
            continue
        g["pages"].sort()
        g["inconsistent"] = len(g["trans_variants"]) > 1
        g["saved_calls"] = g["count"] - 1
        g["saved_chars"] = (g["count"] - 1) * len(g["norm"])
        out.append(g)
    out.sort(key=lambda g: (-g["count"], g["orig"]))
    return out


def duplicate_stats(segments):
    """Tong ket trung lap cua ca sach: so doan, so doan duy nhat, luot
    Google/ky tu tiet kiem neu dich 1 lan, so nhom dich khong nhat quan."""
    segs = [s for s in (segments or []) if dup_norm(s.get("orig"))]
    groups = duplicate_groups(segs)
    return {
        "segments": len(segs),
        "unique": len({dup_norm(s.get("orig")) for s in segs}),
        "groups": len(groups),
        "saved_calls": sum(g["saved_calls"] for g in groups),
        "saved_chars": sum(g["saved_chars"] for g in groups),
        "inconsistent_groups": sum(1 for g in groups if g["inconsistent"]),
    }


def apply_edit_to_duplicates(segments, orig, edited_trans, scope="identical",
                             page=None, seg_id=None):
    """Ap ban sua tay len danh muc (ban sao, khong sua danh sach goc).

    scope identical/all/book: moi cho giong het (theo dup_norm) nhan ban
    sua, het vang. scope occurrence: CHI dung cho user chon (trang +
    seg_id neu co) - sua mot cho la lua chon co chu dich, khong tu ap
    sang cho khac. Tra (segments_moi, so_cho_da_ap)."""
    norm = dup_norm(orig)
    out, applied = [], 0
    for s in segments or []:
        s = dict(s)
        same = bool(norm) and dup_norm(s.get("orig")) == norm
        if same and scope == "occurrence":
            same = (page is None or int(s.get("page") or 0) == int(page)) \
                and (not seg_id or s.get("seg_id") == seg_id
                     or s.get("seg_key") == f"{page}:{seg_id}")
        if same:
            s["trans"] = edited_trans
            s["edited"] = True
            s["status"] = "edited"
            s["flags"] = []
            s["reason_code"] = ""
            applied += 1
        out.append(s)
    return out, applied


# ------------------------------------------------------- 2. trang OCR kem

# Trong so theo muc anh huong noi dung: vung khong doc duoc / so nghi
# ngo nang nhat, dau thanh nhe nhat. Chi de XEP HANG soát, khong phai
# nguong chan dich.
OCR_FLAG_WEIGHTS = {
    "unread": 10, "unread_lens": 10, "ocr_failed": 10,
    "ocr_num": 8, "pic_doubt": 5, "ocr_low": 5, "ocr_tone": 3,
    "src_bad": 6, "src_damaged": 6,
}
OCR_FLAG_REASONS = {
    "unread": "có vùng chữ OCR không đọc được",
    "unread_lens": "có vùng OCR bỏ sót, Lens phải đọc lại riêng",
    "ocr_failed": "OCR không đọc chắc một số đoạn",
    "ocr_num": "số/đơn vị OCR không chắc chắn",
    "pic_doubt": "chữ trong hình nghi ngờ đọc sai",
    "ocr_low": "vài chữ OCR không chắc chắn",
    "ocr_tone": "có thể sai dấu thanh / hoa-thường",
    "src_bad": "chữ gốc có ký tự không giải mã được",
    "src_damaged": "trang PDF gốc hỏng một phần",
}


def ocr_page_quality(info=None, segments=None):
    """Diem + ly do tieng Viet cho 1 trang scan/Lens.

    info: dict tin hieu trang (blocks, low_conf, low_conf_words,
    failed_regions, lens_pending, ocr_by, budget_hit, error,
    mean_conf) - khoa nao thieu thi bo qua. segments: doan cua trang
    trong danh muc (co OCR trong flags). Tra {page, score, level,
    reasons, text}. score 0 = khong co tin hieu kem."""
    info = dict(info or {})
    reasons = []
    score = 0.0
    blocks = int(info.get("blocks") or 0)
    low = int(info.get("low_conf") or 0)
    if info.get("error"):
        score += 50
        reasons.append("OCR lỗi, trang giữ nguyên gốc")
    if blocks and low:
        ratio = low / blocks
        score += low * 2 + ratio * 30
        reasons.append(
            f"{low}/{blocks} dòng tin cậy thấp ({round(100 * ratio)}%)")
    low_words = info.get("low_conf_words")
    n_low_words = len(low_words) if isinstance(low_words, (list, tuple)) \
        else int(low_words or 0)
    if n_low_words:
        score += min(20, n_low_words)
        reasons.append(f"{n_low_words} từ nghi ngờ đọc sai")
    failed = info.get("failed_regions")
    n_failed = len(failed) if isinstance(failed, (list, tuple)) \
        else int(failed or 0)
    if n_failed:
        score += n_failed * 12
        reasons.append(f"{n_failed} vùng chữ không đọc được (giữ ảnh gốc, tô vàng)")
    if info.get("lens_pending"):
        score += 15
        reasons.append("Lens chưa đọc được, đang chờ đọc lại bằng Lens")
    if info.get("budget_hit"):
        score += 10
        reasons.append("hết ngân sách đọc trang, có thể còn chữ chưa đọc")
    mean_conf = info.get("mean_conf")
    if isinstance(mean_conf, (int, float)) and 0 <= mean_conf < 70:
        score += (70 - mean_conf) / 2
        reasons.append(f"độ tin cậy OCR trung bình thấp ({round(mean_conf)}%)")
    flag_counts = {}
    for s in segments or []:
        for f in (s.get("flags") or []):
            if f in OCR_FLAG_WEIGHTS:
                flag_counts[f] = flag_counts.get(f, 0) + 1
        rc = s.get("reason_code")
        if rc in OCR_FLAG_WEIGHTS and rc not in (s.get("flags") or []):
            flag_counts[rc] = flag_counts.get(rc, 0) + 1
    for flag, n in sorted(flag_counts.items(),
                          key=lambda kv: -OCR_FLAG_WEIGHTS[kv[0]]):
        score += OCR_FLAG_WEIGHTS[flag] * n
        reasons.append(f"{n} đoạn {OCR_FLAG_REASONS[flag]}")
    page = int(info.get("page") or 0)
    level = "cao" if score >= 30 else "trung bình" if score >= 10 \
        else "thấp" if score > 0 else "tốt"
    text = ""
    if page and reasons:
        text = f"Trang {page}: " + " · ".join(reasons)
    return {"page": page, "score": round(score, 1), "level": level,
            "reasons": reasons, "text": text,
            "ocr_by": info.get("ocr_by") or ""}


def rank_ocr_pages(pages_info=None, segments=None, limit=None):
    """Xep trang OCR/Lens kem nhat len dau de soát truoc. Gop tin hieu
    trang (scan_pages cua report) + co OCR trong danh muc theo trang.
    Trang chi co trong danh muc (khong co info) van duoc xep neu co
    co OCR. Chi tra trang score > 0."""
    by_page_seg = {}
    for s in segments or []:
        by_page_seg.setdefault(int(s.get("page") or 0), []).append(s)
    infos = {}
    for info in pages_info or []:
        if isinstance(info, dict) and info.get("page"):
            infos[int(info["page"])] = info
    rows = []
    for page in sorted(set(infos) | set(by_page_seg)):
        if page < 1:
            continue
        row = ocr_page_quality(
            dict(infos.get(page) or {}, page=page),
            by_page_seg.get(page) or [])
        if row["score"] > 0:
            rows.append(row)
    rows.sort(key=lambda r: (-r["score"], r["page"]))
    return rows[:limit] if limit else rows


def ocr_review_text(rows, limit=10):
    """Dong bao cao tieng Viet: trang OCR soát truoc kem ly do."""
    rows = list(rows or [])[:limit]
    if not rows:
        return ""
    parts = [r["text"] for r in rows if r.get("text")]
    return ("Trang quét/Lens nên soát trước (kém nhất trước): "
            + " | ".join(parts))


# ------------------------------------------------- 3. noi cau qua cot/trang

_OPEN_WORDS = frozenset((
    "and", "or", "but", "nor", "the", "a", "an", "of", "to", "in", "on",
    "at", "by", "for", "with", "from", "as", "than", "that", "which",
    "whose", "whereas", "while", "between", "into", "onto", "via",
    "such", "its", "their", "is", "are", "was", "were", "be", "been",
    "has", "have", "had", "not", "also", "both", "either", "neither",
    "và", "hoặc", "của", "các", "những", "là", "có", "được", "bị",
    "với", "trong", "cho", "từ", "theo", "do", "khi", "nhưng", "mà",
    "như", "để", "về", "tại", "bằng", "hay", "một", "này", "đó",
))
_END_SENT_RE = re.compile(r"[.!?…][\)\]\"”’']*\s*$")
_LIST_START_RE = re.compile(
    r"^\s*(?:[•·▪◦\-*+]|\d{1,3}[.)]|[A-Za-z][.)]|\(\d{1,3}\)|"
    r"(?:Fig|Figure|Table|Hình|Bảng)\.?\s*\d)", re.IGNORECASE)


def open_end(text):
    """Doan ket thuc giua cau? Tra (loai, manh): loai trong
    hyphen/comma/semicolon/colon/paren/open_word/no_punct/closed.
    manh=True: chac chan chua het cau (gach noi, dau phay, tu noi,
    ngoac mo). no_punct manh=False: co the la tieu de/nhan."""
    t = str(text or "").rstrip()
    if not t:
        return ("closed", False)
    if _END_SENT_RE.search(t):
        # "e.g." / "Fig." / chu cai viet tat khong phai het cau
        m = re.search(r"([A-Za-zÀ-ỹ]{1,4})[.!?][\)\]\"”’']*\s*$", t)
        if m and (len(m.group(1)) == 1 or m.group(1).lower() in
                  ("eg", "ie", "al", "fig", "figs", "vs", "cf", "approx",
                   "etc", "ref", "refs", "no", "vol", "dr", "mr", "mrs",
                   "st", "ca", "eq", "tab", "sp", "spp")):
            return ("open_word", True)
        return ("closed", False)
    last = t[-1]
    if last == "-":
        return ("hyphen", True)
    if last == ",":
        return ("comma", True)
    if last == ";":
        return ("semicolon", True)
    if last == ":":
        return ("colon", False)  # co the mo danh sach/bang
    if last in "([{":
        return ("paren", True)
    if last in ")]}":
        return ("closed", False)
    words = re.findall(r"[^\W\d_]+", t, re.UNICODE)
    if words and words[-1].lower() in _OPEN_WORDS:
        return ("open_word", True)
    if last.isalnum():
        return ("no_punct", False)
    return ("closed", False)


def continuation_start(text):
    """Doan mo dau nhu phan tiep cua cau truoc? Tra (loai, manh):
    lower/paren/digit/greek/quote/upper/list/empty."""
    t = str(text or "").lstrip()
    if not t:
        return ("empty", False)
    if _LIST_START_RE.match(t):
        return ("list", False)
    first = t[0]
    if first.islower():
        return ("lower", True)
    if first in "([{":
        return ("paren", True)
    if first.isdigit():
        return ("digit", False)  # so co the la muc moi / so trang
    if "α" <= first <= "ω" or "Α" <= first <= "Ω":
        return ("greek", False)
    if first in "\"“'‘":
        return ("quote", False)
    if first.isupper():
        return ("upper", False)
    return ("other", False)


def join_verdict(a_text, b_text, relation="cross_column",
                 size_diff=0.0, font_same=True, a_words=None,
                 b_words=None):
    """Quyet dinh noi cau A->B truoc khi dich.

    join: chac chan cung 1 cau bi cat (A mo manh + B tiep manh, hoac
    A mo manh + B tiep yeu nhung cung cot/trang ke tiep va cung co chu).
    review: co dau hieu cat cau nhung khong chac -> bao vang soát,
    KHONG doan noi. none: khong co dau hieu.
    relation: cross_column / cross_page / below (cung cot, khoi ke)."""
    a_kind, a_strong = open_end(a_text)
    b_kind, b_strong = continuation_start(b_text)
    if a_kind == "closed" or b_kind in ("empty", "list"):
        return {"verdict": "none", "reason": "", "a_end": a_kind,
                "b_start": b_kind, "relation": relation}
    aw = a_words if a_words is not None else len(str(a_text or "").split())
    bw = b_words if b_words is not None else len(str(b_text or "").split())
    if (aw < 3 and a_kind != "hyphen") or bw < 2:
        # Nhan/tieu de ngan: khong noi, cung khong bao (tranh bao sai).
        # Rieng gach noi cuoi dong la bang chung chac chan du manh ngan.
        return {"verdict": "none", "reason": "", "a_end": a_kind,
                "b_start": b_kind, "relation": relation}
    where = {"cross_column": "qua cột", "cross_page": "qua trang",
             "below": "qua khối kế tiếp"}.get(relation, relation)
    size_ok = abs(float(size_diff or 0)) <= 0.6
    if a_strong and b_strong and size_ok:
        return {"verdict": "join",
                "reason": f"câu bị cắt {where}: đoạn trước kết thúc "
                          f"giữa câu, đoạn sau mở đầu là phần tiếp theo",
                "a_end": a_kind, "b_start": b_kind, "relation": relation}
    if a_strong and b_kind in ("digit", "greek", "quote", "upper") \
            and size_ok and font_same:
        # A dung o tu noi/dau phay, B mo dau so/Hy Lap/ten rieng:
        # van la 1 cau (vd "...binds to" + "CD4 on T cells...")
        return {"verdict": "join",
                "reason": f"câu bị cắt {where}: đoạn trước dừng ở từ "
                          f"nối/dấu câu giữa câu, đoạn sau là phần tiếp",
                "a_end": a_kind, "b_start": b_kind, "relation": relation}
    if a_kind == "no_punct" and b_strong and size_ok and font_same:
        return {"verdict": "join",
                "reason": f"câu bị cắt {where}: đoạn trước chưa hết "
                          f"câu, đoạn sau mở đầu chữ thường",
                "a_end": a_kind, "b_start": b_kind, "relation": relation}
    if a_strong or (a_kind in ("no_punct", "colon") and b_strong):
        return {"verdict": "review",
                "reason": f"nghi câu bị cắt {where} nhưng chưa chắc "
                          f"— đối chiếu bản gốc chỗ ngắt này",
                "a_end": a_kind, "b_start": b_kind, "relation": relation}
    return {"verdict": "none", "reason": "", "a_end": a_kind,
            "b_start": b_kind, "relation": relation}


def _block_eligible(b):
    if not isinstance(b, dict):
        return False
    if b.get("running_hf") or b.get("list_seg") or b.get("_xcol_frag") \
            or b.get("_xcol_pid") is not None \
            or b.get("_xcol_head_of") is not None:
        return False
    if b.get("role") in ("header_footer", "caption", "table_cell",
                         "heading", "picture_text"):
        return False
    return bool(str(b.get("text") or "").strip()) and bool(b.get("bbox"))


def find_join_candidates(blocks):
    """Tim cap A->B nghi cat cau trong 1 trang (hinh hoc: B ngay duoi
    A cung cot, hoac B dau cot ben phai). Tra [{a, b, verdict, reason,
    relation}] theo chi so trong danh sach blocks truyen vao. Moi khoi
    chi tham gia toi da 1 cap join; cap review khong chiem khoi."""
    blocks = list(blocks or [])
    cand = []
    used = set()
    for i, a in enumerate(blocks):
        if i in used or not _block_eligible(a):
            continue
        ax0, ay0, ax1, ay1 = [float(v) for v in a["bbox"][:4]]
        aw = max(1.0, ax1 - ax0)
        below, right = [], []
        for j, c in enumerate(blocks):
            if j == i or j in used or not _block_eligible(c):
                continue
            cx0, cy0, cx1, cy1 = [float(v) for v in c["bbox"][:4]]
            overlap = min(ax1, cx1) - max(ax0, cx0)
            if cy0 >= ay1 - 1 and overlap > 0.5 * min(aw, cx1 - cx0):
                below.append((cy0, j))
            elif cx0 >= ax1 - 2 and cx0 - ax1 < 0.6 * aw and cy0 < ay1:
                right.append((cx0, cy0, j))
        picks = []
        if below:
            picks.append((min(below)[1], "below"))
        if right:
            bx = min(r[0] for r in right)
            col = [r for r in right if abs(r[0] - bx) < 3]
            picks.append((min(col, key=lambda r: r[1])[2], "cross_column"))
        for j, relation in picks:
            b = blocks[j]
            v = join_verdict(
                a.get("text"), b.get("text"), relation=relation,
                size_diff=float(a.get("size") or 0) - float(b.get("size") or 0),
                font_same=(a.get("font") == b.get("font")))
            if v["verdict"] == "none":
                continue
            cand.append(dict(v, a=i, b=j))
            if v["verdict"] == "join":
                used.add(i)
                used.add(j)
                break
    return cand


def cross_page_candidate(last_block, first_block):
    """Cap cuoi trang N -> dau trang N+1. Tra dict verdict nhu
    join_verdict (relation=cross_page) hoac none."""
    if not _block_eligible(last_block) or not _block_eligible(first_block):
        return {"verdict": "none", "reason": "", "relation": "cross_page"}
    return join_verdict(
        last_block.get("text"), first_block.get("text"),
        relation="cross_page",
        size_diff=float(last_block.get("size") or 0)
        - float(first_block.get("size") or 0),
        font_same=(last_block.get("font") == first_block.get("font")))
