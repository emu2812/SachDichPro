"""1.6.9.4 lane B - soat chat luong dung + nhanh (hang doi muc 4, phan B).

Ba viec, tat ca KHONG goi Google/Lens, khong tu sua chu nao:
1. Danh sach soat rieng thuoc/lieu: doan co ten thuoc, lieu/so do co
   don vi, duong dung, tan suat dung duoc xep rieng, lech (don vi de
   nham mg<->mcg, thieu lieu, mat ten thuoc, lech duong/tan suat) xep
   dau va danh dau vang trong danh sach soat; bam la nhay toi doan
   trong danh muc trinh sua (dung duong cu). Doan sach van co trong
   danh sach (soat nhanh ca cum), xep sau.
2. Goi y tu dien cuon tai cho vang: khi sua doan, thuat ngu tu dien
   cuon khop chu goc duoc goi y ngay duoi o sua; bam 1 lan moi chen/
   thay vao chu dang sua. Khong bam = khong doi gi; ban sua tay cua
   nguoi dung luon thang, app khong tu ap dung.
3. Don giao dien co bang chung (DECLUTTER_1694B o cuoi file).
"""
from __future__ import annotations

import re
import unicodedata

from . import dose_report as _dose
from .medical import COMMON_DRUGS, DRUG_SUFFIXES, _is_drug

YELLOW_STATUSES = {"yellow", "kept_original", "near_match", "not_fit",
                   "number_mismatch"}

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]{3,}")

# Duong dung: khoa chuan -> (mau goc Anh/Phap, mau dich Viet tuong duong).
# Chi bat cum chac chan la duong dung (khong bat "oral cavity" = khoang
# mieng, "topical" dung nghia chu de...): thieu mot cho con hon bao oan.
_ROUTES = (
    ("oral", r"\borally\b|\bby mouth\b|\boral(?:ly)? administration\b"
             r"|\bgiven oral\w*\b|\bP\.?O\.?\b(?=\s*(?:,|;|\.|\)|daily|twice|once|every|for|with))"
             r"|\bper os\b|\bvoie orale\b",
     r"đường uống|uống|qua đường miệng|dùng đường miệng"),
    ("iv", r"\bintravenous\w*\b|\bI\.?V\.?\b|\bvoie intraveineuse\b",
     r"tiêm tĩnh mạch|truyền tĩnh mạch|đường tĩnh mạch|\bIV\b"),
    ("im", r"\bintramuscular\w*\b|\bI\.?M\.?\b",
     r"tiêm bắp|đường tiêm bắp|\bIM\b"),
    ("sc", r"\bsubcutaneous\w*\b|\bS\.?C\.?\b|\bsubcut\b",
     r"tiêm dưới da|đường dưới da|\bSC\b"),
    ("inhaled", r"\binhalation\b|\binhaled\b|\bnebulis\w+\b|\bnebuliz\w+\b",
     r"đường hít|khí dung|hít vào|xông"),
    ("topical", r"\btopically\b|\btopical application\b",
     r"bôi ngoài da|dùng tại chỗ|bôi tại chỗ|đường bôi"),
    ("rectal", r"\brectally\b|\bper rectum\b|\bP\.?R\.?\b",
     r"đặt hậu môn|đường trực tràng|qua hậu môn"),
    ("sublingual", r"\bsublingual\w*\b", r"ngậm dưới lưỡi|dưới lưỡi"),
    ("intrathecal", r"\bintrathecal\w*\b", r"tiêm tủy sống|nội tủy|khoang dưới nhện"),
    ("intradermal", r"\bintradermal\w*\b", r"tiêm trong da|nội bì"),
)
_ROUTE_SRC = [(k, re.compile(p, re.IGNORECASE)) for k, p, _v in _ROUTES]
_ROUTE_DST = [(k, re.compile(p, re.IGNORECASE)) for k, _p, p in _ROUTES]
ROUTE_VI = {"oral": "đường uống", "iv": "tiêm/truyền tĩnh mạch",
            "im": "tiêm bắp", "sc": "tiêm dưới da", "inhaled": "đường hít",
            "topical": "bôi tại chỗ", "rectal": "đường trực tràng",
            "sublingual": "ngậm dưới lưỡi", "intrathecal": "tiêm tủy sống",
            "intradermal": "tiêm trong da"}

_FREQ_WORDS = {"once": 1, "twice": 2, "three": 3, "four": 4, "five": 5,
               "six": 6, "một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5,
               "sáu": 6}


def _freq_keys(text, lang_hint=""):
    """Khoa tan suat chuan hoa: ('day', n) / ('every_h', n) /
    ('week', n) / ('bedtime', 1). Anh + Viet (+ ma BID/TID/QID/QD)."""
    t = " " + unicodedata.normalize("NFC", str(text or "")).lower() + " "
    keys = set()
    for m in re.finditer(
            r"\b(once|twice|three|four|five|six|\d+)\s*(?:times?\s*)?"
            r"(?:a\s+|per\s+)?(?:day|daily)\b", t):
        w = m.group(1)
        keys.add(("day", _FREQ_WORDS.get(w, int(w) if w.isdigit() else 0)))
    for code, n in (("bid", 2), ("tid", 3), ("qid", 4), ("qd", 1),
                    ("od", 1)):
        if re.search(r"\b" + code + r"\b", t):
            keys.add(("day", n))
    for m in re.finditer(
            r"\b(\d+|một|hai|ba|bốn|năm|sáu)\s*(?:lần\s*)?/\s*ngày\b"
            r"|\b(một|hai|ba|bốn|năm|sáu|\d+)\s*lần\s*(?:mỗi\s*)?ngày\b"
            r"|\bngày\s*(\d+|một|hai|ba|bốn|năm|sáu)\s*lần\b", t):
        w = m.group(1) or m.group(2) or m.group(3)
        keys.add(("day", _FREQ_WORDS.get(w, int(w) if w.isdigit() else 0)))
    for m in re.finditer(
            r"\bevery\s+(\d+)\s*(?:h\b|hours?\b)|\bq\s?(\d+)\s?h\b"
            r"|\bmỗi\s+(\d+)\s*giờ\b|\bcách\s+(\d+)\s*giờ\b", t):
        n = next(g for g in m.groups() if g)
        keys.add(("every_h", int(n)))
    if re.search(r"\bonce\s+(?:a\s+)?week|\bweekly\b|"
                 r"\b(?:một|1)\s*lần\s*(?:mỗi\s*)?tuần\b|\bhàng tuần\b", t):
        keys.add(("week", 1))
    if re.search(r"\bat bedtime\b|\bqhs\b|trước khi đi ngủ|"
                 r"trước khi ngủ|lúc đi ngủ", t):
        keys.add(("bedtime", 1))
    return {k for k in keys if k[1]}


def _freq_vi(key):
    kind, n = key
    return {"day": f"{n} lần/ngày", "every_h": f"mỗi {n} giờ",
            "week": "1 lần/tuần", "bedtime": "trước khi ngủ"}.get(
                kind, f"{kind} {n}")


_FORM_RE = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*"
    r"(tablets?|capsules?|vials?|ampoules?|ampules?|drops?|puffs?|"
    r"viên|ống|lọ|giọt|nhát xịt)\b", re.IGNORECASE)
_FORM_KEY = {"tablet": "vien", "capsule": "vien", "viên": "vien",
             "vial": "lo", "lọ": "lo", "ampoule": "ong",
             "ampule": "ong", "ống": "ong", "drop": "giot",
             "giọt": "giot", "puff": "nhat", "nhát xịt": "nhat"}


def _forms(text):
    out = []
    for m in _FORM_RE.finditer(str(text or "")):
        unit = m.group(2).lower().rstrip("s")
        out.append(((m.group(1).replace(",", "."),
                     _FORM_KEY.get(unit, unit)), m.group(0).strip()))
    return out


def _drug_variants(word):
    """Cach viet Viet hoa le cua ten thuoc (amoxicillin -> amoxicilin,
    cephalexin -> cefalexin): chi de KHONG bao oan mat ten thuoc."""
    w = word.lower()
    out = {w, re.sub(r"(.)\1+", r"\1", w)}
    for a, b in (("ph", "f"), ("y", "i"), ("c", "k")):
        out.add(w.replace(a, b))
        out.add(re.sub(r"(.)\1+", r"\1", w.replace(a, b)))
    return out


def drug_names(text):
    """Ten thuoc trong doan (theo _is_drug cua medical: danh sach +
    goc INN, da loai tu thuong trung goc). Loc nhanh bang endswith
    ca cum hau to roi moi kiem chat _is_drug cho ung vien (ket qua
    giong het, quet ca cuon nhanh hon nhieu)."""
    seen, out = set(), []
    for m in _WORD_RE.finditer(str(text or "")):
        w = m.group(0).strip("-")
        lw = w.lower()
        if lw in seen:
            continue
        if (lw in COMMON_DRUGS or lw.endswith(DRUG_SUFFIXES)) \
                and _is_drug(w):
            seen.add(lw)
            out.append(w)
    return out


_ROUTE_HINTS = ("orally", "mouth", "administration", "p.o", "per os",
                "intravenous", "intramuscular", "subcutaneous",
                "subcut", "inhal", "nebul", "topical", "rectal",
                "rectum", "sublingual", "intrathecal", "intradermal",
                "voie", " iv", " im", " sc", " po ")
_FREQ_HINTS = ("daily", "day", "bid", "tid", "qid", "qd", "weekly",
               "week", "bedtime", "qhs", "every", "lần", "ngày",
               "giờ", "tuần", "ngủ")


def analyse_segment(seg, src_lang="en", dst_lang="vi"):
    """Phan tich 1 doan. Tra None neu doan khong co thuoc/lieu/duong/
    tan suat; nguoc lai dict hang soat (issues = lech, rank nho truoc).
    Khong sua gi, khong goi mang."""
    orig = str(seg.get("orig") or "")
    trans = str(seg.get("trans") or "")
    if not orig.strip():
        return None
    drugs = drug_names(orig)
    low = orig.lower()
    has_digit = any(ch.isdigit() for ch in orig)
    co = ct = None
    src_doses, forms = [], []
    if has_digit:
        co = _dose._conv(src_lang, orig)
        ct = _dose._conv(dst_lang, trans, co)
        src_doses = _dose.doses(orig, co)
        forms = _forms(orig)
    routes = [k for k, pat in _ROUTE_SRC if pat.search(orig)] \
        if any(h in low for h in _ROUTE_HINTS) else []
    freqs = _freq_keys(orig) \
        if any(h in low for h in _FREQ_HINTS) else set()
    if not (drugs or src_doses or routes or freqs or forms):
        return None
    issues, kinds = [], []
    if drugs:
        kinds.append("thuốc")
    if src_doses or forms:
        kinds.append("liều/đơn vị")
    if routes:
        kinds.append("đường dùng")
    if freqs:
        kinds.append("tần suất")
    rank = 5
    # lieu/don vi: thieu o ban dich; doi sang don vi de nham = nang nhat
    dst_doses = _dose.doses(trans, ct) if src_doses else []
    left = [d[0] for d in dst_doses]
    for key, label, uk in src_doses:
        if key in left:
            left.remove(key)
            continue
        twin = next((k for k in left if k[0] == key[0] and k[2] == key[2]
                     and k[1] != uk and any(uk in g and k[1] in g
                                             for g in _dose.CONFUSABLE)),
                    None)
        if twin is not None:
            left.remove(twin)
            lab_t = next(d[1] for d in dst_doses if d[0] == twin)
            issues.append(f"đơn vị dễ nhầm: gốc “{label}” → dịch “{lab_t}”")
            rank = min(rank, 0)
        else:
            issues.append(f"liều/đơn vị “{label}” không thấy trong bản dịch")
            rank = min(rank, 1)
    dst_forms = [f[0] for f in _forms(trans)]
    for key, label in forms:
        if key in dst_forms:
            dst_forms.remove(key)
        else:
            issues.append(f"số dạng thuốc “{label}” không thấy trong bản dịch")
            rank = min(rank, 1)
    low_trans = unicodedata.normalize("NFC", trans).lower()
    for name in drugs:
        if not any(v in low_trans for v in _drug_variants(name)):
            issues.append(f"tên thuốc “{name}” không thấy trong bản dịch")
            rank = min(rank, 2)
    dst_routes = {k for k, pat in _ROUTE_DST if pat.search(trans)}
    # ban dich giu nguyen tieng Anh (chua dich) thi duong dung van con
    dst_routes |= {k for k, pat in _ROUTE_SRC if pat.search(trans)}
    for k in routes:
        if k not in dst_routes:
            issues.append(f"đường dùng {ROUTE_VI[k]} không thấy trong bản dịch")
            rank = min(rank, 3)
    dst_freqs = _freq_keys(trans)
    for key in sorted(freqs - dst_freqs):
        issues.append(f"tần suất {_freq_vi(key)} không thấy trong bản dịch")
        rank = min(rank, 3)
    if not issues and seg.get("status") in YELLOW_STATUSES:
        rank = 4
    return {"seg_key": seg.get("seg_key"), "page": int(seg.get("page") or 0),
            "seg_id": seg.get("seg_id"), "orig": orig, "trans": trans,
            "status": seg.get("status") or "", "edited": bool(seg.get("edited")),
            "kinds": kinds, "drugs": drugs, "issues": issues, "rank": rank,
            "mismatch": bool(issues)}


def drug_dose_rows(segments, src_lang="en", dst_lang="vi"):
    """Danh sach soat rieng thuoc/lieu ca cuon: lech nang truoc, trong
    cung muc theo trang/thu tu doan. Doan khong lien quan bi loai."""
    rows = [r for r in (analyse_segment(s, src_lang, dst_lang)
                        for s in segments or []) if r]
    rows.sort(key=lambda r: (r["rank"], r["page"], str(r["seg_id"] or "")))
    return rows


def is_drug_dose_segment(seg, src_lang="en", dst_lang="vi"):
    return analyse_segment(seg, src_lang, dst_lang) is not None


def row_line(row):
    """1 dong tieng Viet cho hop danh sach: trang, loai, lech, goc/dich."""
    head = f"Trang {row['page']} · {' + '.join(row['kinds'])}"
    if row["issues"]:
        head += " · ⚠ VÀNG LỆCH: " + "; ".join(row["issues"])
    elif row["status"] in YELLOW_STATUSES:
        head += " · đang vàng (không lệch thuốc/liều)"
    else:
        head += " · khớp"
    if row.get("edited"):
        head += " · đã sửa tay"
    orig = " ".join(row["orig"].split())[:90]
    trans = " ".join(row["trans"].split())[:90]
    return f"{head} | Gốc: {orig} | Dịch: {trans}"


def summary_vi(rows):
    n_bad = sum(1 for r in rows if r["mismatch"])
    n_conf = sum(1 for r in rows if r["rank"] == 0)
    return (f"{len(rows)} đoạn thuốc/liều · {n_bad} đoạn lệch cần soát "
            f"trước" + (f" (trong đó {n_conf} chỗ đơn vị dễ nhầm "
                         "mg/mcg…)" if n_conf else "")
            + " · 0 lượt Google/Lens")


# ------------------------------------------------- goi y tu dien cuon
def _term_pat(term):
    parts = [re.escape(p) for p in re.split(r"[\s\-]+", term.strip()) if p]
    # so nhieu Anh (antibody -> antibodies, plasma cell -> cells)
    # van la cung thuat ngu de goi y/thay cho sot.
    low = term.strip().lower()
    if low.endswith("y") and len(parts[-1]) > 1:
        parts[-1] = parts[-1][:-1] + r"(?:y|ies)"
        plural = ""
    elif low.endswith("s"):
        plural = ""
    else:
        plural = r"(?:e?s)?"
    return re.compile(r"(?<![\w])" + r"[\s\-]+".join(parts)
                      + plural + r"(?![\w])", re.IGNORECASE)


def glossary_suggestions(orig, current_trans, glossary, limit=6):
    """Thuat ngu tu dien cuon khop chu goc cua doan dang sua.

    Tra [{term, trans, state}] state: 'leftover' (chu goc con sot trong
    ban dich -> bam thay dung cho do), 'missing' (cach dich tu dien
    chua co trong ban dich -> bam chen tai con tro), 'present' (da co,
    khong can lam gi). Thu tu: sot goc truoc, thieu sau, da co cuoi;
    trong cung nhom thuat ngu dai truoc. Chi goi y - khong tu sua."""
    orig = str(orig or "")
    cur = unicodedata.normalize("NFC", str(current_trans or ""))
    out, seen = [], set()
    for term, trans in (glossary or {}).items():
        term = " ".join(str(term or "").split())
        trans = " ".join(str(trans or "").split())
        if not term or not trans or term.lower() in seen:
            continue
        if term.lower() == trans.lower():
            continue  # giu nguyen: khong co gi de goi y
        if not _term_pat(term).search(orig):
            continue
        seen.add(term.lower())
        if _term_pat(term).search(cur):
            state = "leftover"
        elif trans.lower() in cur.lower():
            state = "present"
        else:
            state = "missing"
        out.append({"term": term, "trans": trans, "state": state})
    order = {"leftover": 0, "missing": 1, "present": 2}
    out.sort(key=lambda s: (order[s["state"]], -len(s["term"]),
                            s["term"].lower()))
    return out[:limit]


def apply_suggestion(current_text, term, trans, cursor=None):
    """Ap 1 goi y vao chu dang sua - CHI khi nguoi dung bam.

    Chu goc con sot -> thay dung cho sot dau tien. Cach dich da co ->
    giu nguyen (ban sua tay thang, khong chen trung). Chua co -> chen
    tai con tro (cursor = vi tri ky tu) hoac cuoi chu, tu them khoang
    trang can thiet. Tra chu moi; khong luu, khong goi mang."""
    text = str(current_text or "")
    trans = str(trans or "").strip()
    if not trans:
        return text
    m = _term_pat(str(term or "")).search(text) if term else None
    if m:
        return text[:m.start()] + trans + text[m.end():]
    if trans.lower() in text.lower():
        return text
    if cursor is None or not (0 <= int(cursor) <= len(text)):
        cursor = len(text)
    cursor = int(cursor)
    before, after = text[:cursor], text[cursor:]
    if before and not before[-1].isspace() and before[-1] not in "([“\"'":
        before += " "
    if after and not after[0].isspace() and after[0] not in ".,;:!?%)]”\"'":
        trans += " "
    return before + trans + after


# ------------------------------------------------------- don giao dien
# Bang chung gon giao dien 1.6.9.4 lane B: moi muc bo/gop co duong con
# lai (khong mat tinh nang). So dieu khien truoc/sau do tren PC that o
# cong gate (125%), khong ghi so doan vao day.
DECLUTTER_1694B = (
    {"where": "Màn hình chính, hàng đợi trống",
     "removed": "2 nút “Chọn file” / “Chọn thư mục” trong khung trống",
     "evidence": "cùng lệnh _add_any_file/_add_folder với 2 nút "
                 "“Thêm file” / “Thêm thư mục” ở thanh hàng đợi; "
                 "thanh này trước bị ẩn khi trống vì khung trống có "
                 "nút riêng, nay luôn hiện",
     "kept_at": "2 nút Thêm file/Thêm thư mục ở thanh hàng đợi "
                "(luôn hiện) + kéo-thả vào khung trống"},
    {"where": "Trình sửa, hàng ghi chú",
     "removed": "nút “Lưu chú”",
     "evidence": "Enter trong ô ghi chú đã lưu; nay rời ô/đổi đoạn "
                 "cũng tự lưu nếu ghi chú đổi",
     "kept_at": "Enter hoặc rời ô ghi chú (tự lưu, không mất chú)"},
    {"where": "Trình sửa (thêm có điều kiện)",
     "removed": "không thêm hàng nút cố định",
     "evidence": "gợi ý từ điển chỉ hiện khi thuật ngữ khớp đoạn "
                 "đang sửa; danh sách thuốc/liều là 1 mục trong menu "
                 "Danh sách sẵn có + 1 bộ lọc trong hộp lọc sẵn có",
     "kept_at": "menu Danh sách ▾ và bộ lọc đoạn"},
)
