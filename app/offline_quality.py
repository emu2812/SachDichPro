"""Cong kiem tra chat luong ban dich OFFLINE (v1.6.6).

Mo hinh offline (OPUS-MT / M2M100 ...) doi khi dich SAI ma nhin van tron
tru. Do that 22/11/2026 (ja->en->vi, vi->en->ja qua OPUS-MT):
  - "6400万人" -> "1.7 triệu"; "12時間ごと" -> "mỗi 22 giờ"
  - ma che lot ra ngoai: "... bệnh nhân ZQ trên toàn thế giới"
  - "250 mg" -> "250 インチ" (inch!), chen URL "http://www.oricon.co.jp/...",
    ngay thang bia "2018年3月25日", dau wiki '^ ""'.
Bo kiem cu chi so chuoi so -> 2 ban dich hong tren van bi bao "dat".

Module nay KHONG dich gi ca: chi so ban goc voi ban dich va tra ve danh
sach loi. Rong = dat. offline_mt.translate dung no lam CONG CUOI: ban
dich co loi -> dich lai che chat hon -> van loi thi RAISE (khong bao gio
tra ve ban dich sai) -> translator thu provider khac / giu block trong
hang doi dich lai, batch khong bao gio bao 100% khi con block nhu vay.

Cac kiem tra (moi kiem tra deu da co ca that tu ban dich hong o tren):
  1. so luong: gia tri so (chuan hoa so toan goc, 万/億/만/억, triệu/tỷ,
     million/billion, dau thap phan , va .) phai khop 1-1 ca 2 chieu;
  2. so + don vi: "250 mg" phai ra "250 mg" (khong ra inch / mat don vi);
  3. ma (ICD-10 I50.9, HbA1c...): giu nguyen tung ky tu;
  4. ma che / placeholder lot ra (ZQ3, ZQ, __SD0__);
  5. rac khong co trong ban goc: URL, ten mien, '^ "', [12], 閲覧, ISBN;
  6. dung he chu dich (dich ra tieng Viet ma con kana = chua dich);
  7. ty le do dai hop ly theo he chu;
  8. lap tu / lap cum (mo hinh bi lap);
  9. thuat ngu tu dien (khi ban goc la tieng Anh).
"""

from __future__ import annotations

import re
import unicodedata

# ------------------------------------------------------------------ he chu
_KANA = "\u3040-\u30ff\u31f0-\u31ff"
_HAN = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_HANGUL = "\uac00-\ud7af\u1100-\u11ff\u3130-\u318f"
_CJK_ALL = _KANA + _HAN + _HANGUL + "\u3000-\u303f\uff00-\uffef"
_KANA_RE = re.compile(f"[{_KANA}]")
_HAN_RE = re.compile(f"[{_HAN}]")
_HANGUL_RE = re.compile(f"[{_HANGUL}]")
_VI_MARK_RE = re.compile(
    "[ăâđêôơưĂÂĐÊÔƠƯàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]"
)

# Ky tu CHI tieng Viet co (khong co trong Phap/Tay Ban Nha/Bo Dao Nha/Y...).
_VI_STRICT_RE = re.compile(
    "[ăđơưĂĐƠƯảẻỉỏủỷạẹịọụỵẽĩũỹầấẩẫậằắẳẵặềếểễệồốổỗộờớởỡợừứửữự"
    "ẢẺỈỎỦỶẠẸỊỌỤỴẼĨŨỸẦẤẨẪẬẰẮẲẴẶỀẾỂỄỆỒỐỔỖỘỜỚỞỠỢỪỨỬỮỰ]"
)

# Ky tu chu "Latin" (khong CJK) dung lam ranh gioi so/ma.
_LW = f"[^\\W{_CJK_ALL}]"

# ------------------------------------------------------------------ don vi
# Don vi y khoa / do luong viet bang ky tu Latin - giong nhau o moi ngon
# ngu nen phai GIU NGUYEN canh so. (Thu tu: dai truoc.)
_UNITS = (
    "mmHg",
    "mmol",
    "µmol",
    "μmol",
    "mEq",
    "mcg",
    "µg",
    "μg",
    "mg",
    "ng",
    "kg",
    "g",
    "mL",
    "ml",
    "dL",
    "dl",
    "L",
    "IU",
    "UI",
    "kcal",
    "cm",
    "mm",
    "%",
)
_UNIT_RE_PART = "|".join(re.escape(u) for u in _UNITS)
# "phần trăm" / "percent" / "pour cent" / "パーセント" -> "%"
_PERCENT_WORDS = re.compile(
    r"\s*(?:phần\s+trăm|percent|per\s+cent|pour\s+cent|パーセント|퍼센트)", re.IGNORECASE
)
_UNIT_GLUE_RE = re.compile(rf"(\d)\s*({_UNIT_RE_PART})(?![A-Za-zÀ-ỹ])")

# ------------------------------------------------------------------ so
# Thang so (scale) theo ngon ngu - "6400万" = 64.000.000.
_SCALE_WORDS = {
    "万": 1e4,
    "萬": 1e4,
    "億": 1e8,
    "亿": 1e8,
    "千": 1e3,
    "만": 1e4,
    "억": 1e8,
    "천": 1e3,
    "nghìn": 1e3,
    "ngàn": 1e3,
    "triệu": 1e6,
    "tỷ": 1e9,
    "tỉ": 1e9,
    "thousand": 1e3,
    "thousands": 1e3,
    "million": 1e6,
    "millions": 1e6,
    "billion": 1e9,
    "billions": 1e9,
    "mille": 1e3,
    "milliard": 1e9,
    "milliards": 1e9,
}
# Ghep nhieu thang lien nhau: "千万" (10^7), "百万" (10^6)
_SCALE_COMBO = {"千万": 1e7, "百万": 1e6, "천만": 1e7, "백만": 1e6}
_CJK_SCALES = {"万", "萬", "億", "亿", "千", "만", "억", "천", "千万", "百万", "천만", "백만"}
_SCALE_CJK_ALT = "|".join(
    re.escape(w)
    for w in sorted(
        [w for w in list(_SCALE_COMBO) + list(_SCALE_WORDS) if w in _CJK_SCALES],
        key=len,
        reverse=True,
    )
)
_SCALE_LAT_ALT = "|".join(
    re.escape(w)
    for w in sorted([w for w in _SCALE_WORDS if w not in _CJK_SCALES], key=len, reverse=True)
)
# "triệu chứng" (trieu chung), "tỷ lệ" (ty le)... KHONG phai thang so.
_NOT_SCALE_AFTER = r"(?!\s*(?:chứng|hồi|tập|phú|gọi|vời|lệ|số|trọng|giá)(?![A-Za-zÀ-ỹ]))"
# Thang CJK phai dinh lien so ("6400万"); thang chu Latin co dau cach.
_SCALE_PART = rf"(?:[ ]?({_SCALE_CJK_ALT})|\s*({_SCALE_LAT_ALT})(?![A-Za-zÀ-ỹ]){_NOT_SCALE_AFTER})"
_NUMBER_RE = re.compile(rf"(?<!{_LW})(?<![\d.,])(\d+(?:[.,]\d+)*){_SCALE_PART}?")

# So viet bang chu (chi dung de KHOAN DUNG, khong bao gio de bat loi):
# "ngày uống ba lần" -> "1日3回" (so 3 xuat hien o ban dich) la dung.
_NUM_WORDS = {
    "en": {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
        "once": 1,
        "twice": 2,
        "single": 1,
        "double": 2,
    },
    "vi": {
        "một": 1,
        "hai": 2,
        "ba": 3,
        "bốn": 4,
        "tư": 4,
        "năm": 5,
        "lăm": 5,
        "sáu": 6,
        "bảy": 7,
        "tám": 8,
        "chín": 9,
        "mười": 10,
        "mười một": 11,
        "mười hai": 12,
    },
    "fr": {
        "un": 1,
        "une": 1,
        "deux": 2,
        "trois": 3,
        "quatre": 4,
        "cinq": 5,
        "six": 6,
        "sept": 7,
        "huit": 8,
        "neuf": 9,
        "dix": 10,
        "onze": 11,
        "douze": 12,
    },
    "cjk": {
        "一": 1,
        "二": 2,
        "両": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
        "十一": 11,
        "十二": 12,
        "하나": 1,
        "한": 1,
        "두": 2,
        "세": 3,
        "네": 4,
        "일": 1,
        "이": 2,
        "삼": 3,
        "사": 4,
        "오": 5,
        "육": 6,
        "칠": 7,
        "팔": 8,
        "구": 9,
        "십": 10,
    },
}
# Cum "moi ngay / 1 ngay" - "1日3回" <-> "ba lần mỗi ngày": so 1 co the
# hien ro (Nhat) hoac an (Viet/Anh) - khong phai mat so lieu.
_PER_DAY_RE = re.compile(
    r"(?:1\s*日|一日|毎日|每日|하루|1\s*일|mỗi\s+ngày|một\s+ngày|hằng\s+ngày|hàng\s+ngày|"
    r"ngày\s+(?:uống|dùng|tiêm)|\bdaily\b|a\s+day|per\s+day|each\s+day|every\s+day|"
    r"par\s+jour|chaque\s+jour|quotidien)",
    re.IGNORECASE,
)

# ------------------------------------------------------------------ ma
_CODE_RE = re.compile(
    rf"(?<!{_LW})(?<![.\-])(?=[A-Za-z0-9.\-]*\d)(?=[A-Za-z0-9.\-]*[A-Za-z])"
    rf"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*(?!{_LW})"
)

# ------------------------------------------------------------------ rac
_MASK_LEAK_RE = re.compile(
    r"(?<![A-Za-z])(?:ZQ|QZ|XQ|QX|ZX|XZ|JQ|QJ|ZQQ)\s?\d*(?![a-z])|__\s*S[A-Z]?\s*\d*\s*__|__S[A-Z]\d"
)
_ARTIFACT_RES = (
    ("URL", re.compile(r"https?://|www\.", re.IGNORECASE)),
    (
        "tên miền",
        re.compile(r"\b[\w-]+\.(?:com|org|net|jp|cn|vn|kr|fr|co\.jp|html?)\b", re.IGNORECASE),
    ),
    ("dấu trích dẫn wiki", re.compile(r"\^\s*[\"“]|\[\d{1,3}\]")),
    ("chú thích trang web", re.compile(r"閲覧|Retrieved|ISBN|アーカイブ|Archived", re.IGNORECASE)),
    ("ngoặc kép rỗng", re.compile(r"\"\s*\"|“\s*”")),
)


def _nfkc(s):
    return unicodedata.normalize("NFKC", s or "")


def _family(lang):
    lang = (lang or "").lower()
    if lang.startswith(("ja", "zh", "zt", "ko")):
        return "cjk"
    return lang.split("-")[0]


def _num_candidates(raw):
    """Chuoi so -> tap gia tri co the (dau , va . co the la thap phan hoac
    phan nghin tuy ngon ngu: "4,0" (Viet) = "4.0" (Anh); "1,000" = 1000)."""
    vals = set()
    for dec in (".", ","):
        other = "," if dec == "." else "."
        s = raw
        parts = s.split(dec)
        if len(parts) > 2:
            continue  # 2 dau thap phan -> khong hop le voi cach doc nay
        int_part = parts[0]
        # phan nghin: nhom 3 chu so sau dau 'other'
        groups = int_part.split(other)
        if len(groups) > 1 and not all(len(g) == 3 for g in groups[1:]):
            continue
        try:
            v = float("".join(groups) + ("." + parts[1] if len(parts) == 2 else ""))
        except ValueError:
            continue
        vals.add(round(v, 6))
    return frozenset(vals)


# Don vi viet bang chu Han/Han Quoc = CUNG don vi Latin ("500毫克" la cach
# viet chuan tieng Trung cua "500 mg") -> quy ve ky hieu Latin truoc khi so.
_CJK_UNITS = (
    ("毫米汞柱", "mmHg"),
    ("毫摩尔", "mmol"),
    ("微克", "µg"),
    ("毫克", "mg"),
    ("千克", "kg"),
    ("公斤", "kg"),
    ("毫升", "mL"),
    ("公升", "L"),
    ("밀리그램", "mg"),
    ("킬로그램", "kg"),
    ("밀리리터", "mL"),
    ("ミリグラム", "mg"),
    ("ミリリットル", "mL"),
    ("キログラム", "kg"),
)
_CJK_UNIT_RE = re.compile(r"(\d)\s*(" + "|".join(re.escape(a) for a, _ in _CJK_UNITS) + ")")
_CJK_UNIT_MAP = dict(_CJK_UNITS)


def _prep(text):
    """Chuan hoa de so sanh: NFKC (so/chu toan goc -> thuong), % chu -> %,
    don vi chu Han (毫克) -> ky hieu (mg)."""
    t = _nfkc(text)
    t = _PERCENT_WORDS.sub("%", t)
    t = _CJK_UNIT_RE.sub(lambda m: f"{m.group(1)} {_CJK_UNIT_MAP[m.group(2)]} ", t)
    return t


# So thu tu "1st", "2nd", "3e", "2ème" la SO, khong phai ma.
_ORDINAL_RE = re.compile(r"(?<![A-Za-z0-9])(\d+)(?:st|nd|rd|th|er|ère|ème|e)(?![A-Za-z])")


_NUM_WORD_HYPHEN_RE = re.compile(r"(?<![A-Za-z0-9.\-])(\d+)-([a-z]{3,})")


def _prep_codes(text):
    t = _UNIT_GLUE_RE.sub(r"\1 \2", _prep(text))
    t = _ORDINAL_RE.sub(r"\1", t)
    # "58-year-old", "7-day", "12-hour" la SO + chu, khong phai ma.
    return _NUM_WORD_HYPHEN_RE.sub(r"\1 \2", t)


def extract_codes(text):
    t = _prep_codes(text)
    return sorted(m.group(0) for m in _CODE_RE.finditer(t))


def _strip_codes(t):
    return _CODE_RE.sub(" ", t)


def extract_quantities(text):
    """[(tap_gia_tri, don_vi_or_None, chuoi_goc)] - ma (I50.9...) bi bo ra."""
    t = _strip_codes(_prep_codes(text))
    out = []
    for m in _NUMBER_RE.finditer(t):
        raw, scale = m.group(1), (m.group(2) or m.group(3))
        cands = _num_candidates(raw)
        if not cands:
            continue
        if scale:
            f = _SCALE_COMBO.get(scale) or _SCALE_WORDS.get(scale.lower(), 1.0)
            cands = frozenset(round(v * f, 6) for v in cands)
        um = re.match(rf"\s*({_UNIT_RE_PART})(?![A-Za-zÀ-ỹ])", t[m.end() :])
        unit = um.group(1) if um else None
        if unit:
            unit = {"ml": "mL", "dl": "dL", "μg": "µg", "μmol": "µmol", "UI": "IU"}.get(unit, unit)
        out.append((cands, unit, m.group(0)))
    return out


def _word_numbers(text, lang):
    fam = _family(lang)
    words = _NUM_WORDS.get(fam, {})
    if not words:
        return set()
    low = _nfkc(text).lower()
    found = set()
    for w, v in words.items():
        if fam == "cjk":
            if w in low:
                found.add(float(v))
        elif re.search(r"(?<![^\W\d_])" + re.escape(w) + r"(?![^\W\d_])", low):
            found.add(float(v))
    return found


def _match_multiset(src_items, out_items, key):
    """Ghep 1-1 (tham lam) - tra ve (thieu_o_ban_dich, thua_o_ban_dich)."""
    remaining = list(out_items)
    missing = []
    for s in src_items:
        hit = None
        for j, o in enumerate(remaining):
            if key(s, o):
                hit = j
                break
        if hit is None:
            missing.append(s)
        else:
            remaining.pop(hit)
    return missing, remaining


def _norm_len(s):
    s = _nfkc(s)
    cjk = len(_KANA_RE.findall(s)) + len(_HAN_RE.findall(s))
    hangul = len(_HANGUL_RE.findall(s))
    latin = len(re.findall(r"[^\W_]", s)) - cjk - hangul
    return latin + 2.6 * cjk + 2.2 * hangul


# Ty le do dai ban dich / ban goc (sau quy doi he chu) - do tu ban dich
# dung (Google + nguoi dich) cua cac doan y khoa thu nghiem; bien rong
# gap ~2 lan de khong bat nham cau dung.
LEN_RATIO_MIN = 0.4
LEN_RATIO_MAX = 2.4


_MIXED_ACR_RE = re.compile(r"(?<![\w-])[A-Za-z]*[a-z][A-Z][A-Za-z0-9]*(?![\w])")
_CAPS_ACR_RE = re.compile(r"(?<![\w-])([A-Z]{2,6})s?(?![\w])")
_ROMAN_FULL_RE = re.compile(r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")
_CAPS_WORDS = frozenset(
    "NOT AND OR THE NO DO ALL FOR WITH NEVER ONLY MUST BUT YES OF TO IN ON AT IS BE IF AN AS BY "
    "IT WE US OK".split()
)


def acronyms(text):
    """Tu viet tat / ky hieu can giu nguyen: chu hoa-thuong tron (IgG, mRNA,
    HbA1c) va chu IN HOA 2-6 ky tu (CVID, BNP) - chi khi doan KHONG phai dong
    toan chu in hoa (tieu de \"CLINICAL MEDICINE\" la chu thuong viet hoa,
    duoc dich). Bo so La Ma va vai tu tieng Anh hay viet hoa nhan manh."""
    t = text or ""
    found = set(m.group(0) for m in _MIXED_ACR_RE.finditer(t))
    letters = [c for c in t if c.isalpha()]
    upper = sum(1 for c in letters if c.isupper())
    if letters and upper / len(letters) < 0.6:
        for m in _CAPS_ACR_RE.finditer(t):
            w = m.group(1)
            if w in _CAPS_WORDS or _ROMAN_FULL_RE.fullmatch(w):
                continue
            found.add(w)
    return sorted(found)


def missing_acronyms(src_text, out_text):
    # realfix G: ban tieng Nhat/Trung hay viet chu/so TOAN KHO ("ＨｂＡ１ｃ") va
    # dinh don vi vao so ("150/95mmHg") - van la giu nguyen ky hieu. NFKC truoc
    # khi so; chi chan chu cai (khong chan chu so) dung ngay truoc.
    o = unicodedata.normalize("NFKC", out_text or "")
    src = unicodedata.normalize("NFKC", src_text or "")
    return [a for a in acronyms(src) if not re.search(rf"(?<![A-Za-z]){re.escape(a)}(?![a-z0-9])", o)]


# fix45 p3d (do that wintest real_book_scan300, VinAI): "double every 2-4 weeks"
# -> "tăng gấp đôi mỗi tuần 2-4" (SAI nghia: phai la "mỗi 2-4 tuần") - so van du
# nen cong so cho qua. en->vi: "every <N> <don vi thoi gian>" phai thanh
# "mỗi/cứ <N> <don vi>" (N co the la so, khoang so hoac ma che __SD3__).
_EV_NUM = r"(\d+(?:[.,]\d+)?(?:\s*[-–—]\s*\d+(?:[.,]\d+)?)?|__[A-Z]{1,4}\d+__)"
_EV_UNITS = {"hour": "giờ", "day": "ngày", "week": "tuần", "month": "tháng", "year": "năm", "minute": "phút"}
_EV_SRC_RE = re.compile(r"\bevery\s+" + _EV_NUM + r"\s*(hour|day|week|month|year|minute)s?\b", re.IGNORECASE)


def every_interval_problems(src_text, out_text, src, dst):
    if _lang_key(src) != "en" or _lang_key(dst) != "vi":
        return []
    o = _nfkc(out_text or "").lower()
    bad = []
    for m in _EV_SRC_RE.finditer(_nfkc(src_text or "")):
        n, unit = m.group(1), _EV_UNITS[m.group(2).lower()]
        parts = [p.strip() for p in re.split(r"[-–—]", n)]
        n_re = r"\s*(?:[-–—]|đến)\s*".join(re.escape(p.lower()) for p in parts)
        ok = re.search(r"(?:mỗi|cứ)\s+(?:khoảng\s+|từ\s+)?" + n_re + r"\s*" + unit, o)
        # fix45 final S1 (do that VinAI, probe/ev.log): "every 3 months" -> "3 tháng
        # một lần" la DUNG nghia (cung dang cong lich lieu duoi day chap nhan).
        ok = ok or re.search(r"(?<![\d.,])" + n_re + r"\s*" + unit + r"\s+(?:một|1)\s+lần", o)
        if not ok:
            bad.append(m.group(0))
    return bad


def validate(src_text, out_text, src, dst, terms=None):
    """Tra ve danh sach loi (tieng Viet). Rong = ban dich dat."""
    problems = []
    if not out_text or not out_text.strip():
        return ["bản dịch trống"]
    s_raw, o_raw = src_text or "", out_text
    s, o = _prep(s_raw), _prep(o_raw)

    # 4. ma che / placeholder lot ra
    leaks = [m.group(0).strip() for m in _MASK_LEAK_RE.finditer(o) if m.group(0).strip()]
    src_leaks = {m.group(0).strip() for m in _MASK_LEAK_RE.finditer(s)}
    leaks = [x for x in leaks if x not in src_leaks]
    if leaks:
        problems.append("còn mã che lọt ra: " + ", ".join(sorted(set(leaks))[:5]))

    # 5. rac
    for name, rx in _ARTIFACT_RES:
        if rx.search(o) and not rx.search(s):
            problems.append(f"có {name} không có trong bản gốc: {rx.search(o).group(0)!r}")

    # 3. ma
    sc, oc = extract_codes(s_raw), extract_codes(o_raw)
    miss_c, extra_c = _match_multiset(sc, oc, lambda a, b: a == b)
    if miss_c:
        problems.append("mất/sai mã: " + ", ".join(miss_c[:6]))
    if extra_c:
        problems.append("thêm mã không có trong bản gốc: " + ", ".join(extra_c[:6]))
    # 3b. fix45 p3d (do that VinAI o bang scan: "IgG" -> "E-shop" qua cong vi
    # IgG khong phai "ma"): tu viet tat / ky hieu y khoa (IgG, mRNA, HbA1c,
    # CVID, BNP...) phai con NGUYEN trong ban dich.
    miss_a = missing_acronyms(s_raw, o_raw)
    if miss_a:
        problems.append("mất từ viết tắt/ký hiệu: " + ", ".join(miss_a[:6]))
    bad_ev = every_interval_problems(s_raw, o_raw, src, dst)
    if bad_ev:
        problems.append("sai khoảng cách liều ('every N weeks'): " + ", ".join(bad_ev[:4]))

    # 1-2. so luong + don vi
    sq, oq = extract_quantities(s_raw), extract_quantities(o_raw)
    miss_q, extra_q = _match_multiset(sq, oq, lambda a, b: bool(a[0] & b[0]))
    src_words = _word_numbers(s_raw, src)

    def _small(q):
        return min(q[0]) if q[0] else None

    _ds, _do = dosing(s_raw), dosing(o_raw)
    dose_ok = set(_ds["freq"]) & set(_do["freq"])
    real_missing = []
    for q in miss_q:
        v = _small(q)
        # "7" -> "seven"/"bảy": KHONG chap nhan - sach y khoa phai giu chu so.
        # Ngoai le DUY NHAT: tan suat lieu "1日3回" -> "three times a day" /
        # "ba lần mỗi ngày" (cach viet chuan) - va kiem lieu dung (muc 12)
        # xac nhan dung gia tri o dung vi tri.
        if v is not None and v <= 12 and v in dose_ok:
            continue
        if v == 1.0 and _PER_DAY_RE.search(o):
            continue  # "1日3回" -> "ba lần mỗi ngày"
        real_missing.append(q[2])
    real_extra = []
    for q in extra_q:
        v = _small(q)
        if v is not None and v <= 12 and float(v) in src_words:
            continue  # "ba lần" -> "3回"
        if v == 1.0 and _PER_DAY_RE.search(s):
            continue  # "ngày uống ba lần" -> "1日3回"
        real_extra.append(q[2])
    if real_missing:
        problems.append("mất/sai số: " + ", ".join(real_missing[:8]))
    if real_extra:
        problems.append("thêm số không có trong bản gốc: " + ", ".join(real_extra[:8]))
    # so + don vi: moi cap "250 mg" o ban goc phai co cap tuong ung
    su = [q for q in sq if q[1]]
    ou = [q for q in oq if q[1]]
    miss_u, _ = _match_multiset(su, ou, lambda a, b: bool(a[0] & b[0]) and a[1] == b[1])
    if miss_u:
        problems.append("mất/sai đơn vị: " + ", ".join(q[2] for q in miss_u[:6]))

    # 6. he chu
    fam_d = _family(dst)
    dl = (dst or "").lower()
    if fam_d != "cjk":
        bad = len(_KANA_RE.findall(o)) + len(_HANGUL_RE.findall(o)) + len(_HAN_RE.findall(o))
        if bad:
            problems.append(f"còn {bad} ký tự Nhật/Trung/Hàn chưa dịch")
    else:
        if dl.startswith("ja") and not (_KANA_RE.search(o) or _HAN_RE.search(o)):
            problems.append("bản dịch tiếng Nhật không có chữ Nhật")
        elif dl.startswith(("zh", "zt")) and not _HAN_RE.search(o):
            problems.append("bản dịch tiếng Trung không có chữ Hán")
        elif dl.startswith("ko") and not _HANGUL_RE.search(o):
            problems.append("bản dịch tiếng Hàn không có chữ Hàn")
        if _VI_MARK_RE.search(o) and not _VI_MARK_RE.search(s):
            problems.append("bản dịch tiếng Nhật/Trung/Hàn lẫn chữ tiếng Việt")
    # Chi ky tu RIENG tieng Viet (ă đ ơ ư, dau hoi/nang, dau mu + thanh...):
    # é è à ô ã... co trong tieng Phap/Bo Dao Nha - do that 22/11/2026 ban
    # dich tieng Phap DUNG (nguoi viet) bi tu choi oan vi 'é'.
    if not dl.startswith("vi") and _family(src) != "vi" and _VI_STRICT_RE.search(o):
        problems.append("bản dịch lẫn chữ tiếng Việt")

    # 7. ty le do dai
    ls, lo = _norm_len(s), _norm_len(o)
    if ls >= 20:
        r = lo / max(ls, 1.0)
        if r < LEN_RATIO_MIN or r > LEN_RATIO_MAX:
            problems.append(f"độ dài bất thường (tỷ lệ {r:.2f})")

    # 8. lap
    words = o.split()
    run = 1
    for i in range(1, len(words)):
        run = run + 1 if words[i].lower() == words[i - 1].lower() else 1
        if run > 3:
            problems.append(f"lặp từ: {words[i]!r}")
            break
    if re.search(r"(.{4,40}?)\1{2,}", o) and not re.search(r"(.{4,40}?)\1{2,}", s):
        problems.append("lặp cụm từ")
    else:
        grams = {}
        for i in range(len(words) - 2):
            g = " ".join(words[i : i + 3]).lower()
            grams[g] = grams.get(g, 0) + 1
        rep = [g for g, n in grams.items() if n >= 3]
        if rep:
            problems.append(f"lặp cụm từ: {rep[0]!r}")

    # 10. ten thuoc (chu Latin -> chu Latin): "metformin" khong duoc thanh
    # "methormone"/"méthformine"/bien mat (do that M2M100 22/11/2026). Tieng
    # Phap them -e ("metformine", "amoxicilline") -> so theo goc ten thuoc.
    # (Nguon/dich chu Han/kana: khong kiem tu dong duoc - xem bao cao.)
    if _family(src) != "cjk" and _family(dst) != "cjk":
        from .medical import _is_drug

        low_o = _nfkc(o_raw).lower()
        bad_drugs = []
        for w in dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z-]{3,}", _nfkc(s_raw))):
            if not _is_drug(w):
                continue
            stem = w.lower().rstrip("e")
            if stem not in low_o:
                bad_drugs.append(w)
        if bad_drugs:
            problems.append("mất/sai tên thuốc: " + ", ".join(bad_drugs[:5]))

    # 11. thuat ngu y khoa da ngon ngu (ca chang ja/zh/ko -> en, khong co tu dien)
    bad_t = med_term_problems(s_raw, o_raw, src, dst)
    if bad_t:
        problems.append("sai/mất thuật ngữ y khoa: " + "; ".join(bad_t[:5]))
    # 11a. fix45 final S1: nguon Nhat/Trung/Han -> Viet (bang thuat ngu + lap + chu Latin la)
    problems += cjk_vi_problems(s_raw, o_raw, src, dst)

    # 11b. nghia sai dac trung (ống kính / căng thẳng / lòng đất ...)
    if _family(src) != "cjk":
        bad_s = wrong_sense_problems(s_raw, o_raw, src, dst)
        if bad_s:
            problems.append("nghĩa sai (từ không khớp bản gốc): " + ", ".join(bad_s[:4]))
        bad_w = where_definition_problems(s_raw, o_raw, src, dst)
        if bad_w:
            problems.append("nghĩa sai ('where X is' = 'trong đó X là', không phải 'nơi'): " + ", ".join(bad_w[:3]))
        bad_r = repetition_problems(s_raw, o_raw, src, dst)
        if bad_r:
            problems.append("lặp từ không có trong bản gốc: " + ", ".join(repr(x) for x in bad_r[:4]))
        # fix45 p3b (do that interior_200: "immunoglobulins" -> "miễn
        # dịchglobulin"): chu Viet co dau DINH vao chu Latin (>= 9 chu cai,
        # am tiet Viet dai nhat 7) khong co trong ban goc = rac may dich.
        if _lang_key(dst) == "vi":
            _sw = set(_WORD_RE.findall(_nfkc(s_raw).lower()))
            glued = [w for w in _WORD_RE.findall(_SLOT_TOKEN_RE.sub(" ", _nfkc(o_raw)))
                     if len(w) >= 9 and w.isalpha() and _VI_MARK_RE.search(w)
                     and re.search(r"[a-zA-Z]{3,}", w) and w.lower() not in _sw]
            if glued:
                problems.append("dính chữ Việt vào chữ Latin: " + ", ".join(glued[:4]))
        bad_u = duration_problems(s_raw, o_raw, src, dst)
        if bad_u:
            problems.append("sai nghĩa thời lượng ('over N phút' = trong N phút): " + "; ".join(bad_u[:3]))
        bad_a = acronym_problems(s_raw, o_raw)
        if bad_a:
            problems.append("mất chữ viết tắt: " + ", ".join(bad_a[:5]))
        bad_i = interval_problems(s_raw, o_raw, src, dst)
        if bad_i:
            problems.append("sai khoảng cách liều/lịch: " + "; ".join(bad_i[:3]))
        bad_g = dangling_problems(s_raw, o_raw, src, dst)
        if bad_g:
            problems.append("câu dịch bị cụt (mất phần cuối câu): " + "; ".join(bad_g[:3]))
        bad_c = cell_order_problems(s_raw, o_raw, src, dst)
        if bad_c:
            problems.append("đảo nghĩa cụm 'mức độ + in': " + "; ".join(bad_c[:2]))

    # 12. lieu dung: tan suat / khoang cach / so ngay phai GAN dung so
    bad_d = dosing_problems(s_raw, o_raw)
    if bad_d:
        problems.append("sai liều dùng: " + "; ".join(bad_d[:4]))

    # 9. thuat ngu (tu dien viet theo tieng Anh)
    if terms and _family(src) == "en":
        low_s, low_o = s.lower(), o.lower()
        miss_t = []
        for term in sorted(terms, key=len, reverse=True):
            val = terms[term]
            if not val:
                continue
            pat = re.compile(r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)")
            if pat.search(low_s):
                low_s = pat.sub(" ", low_s)
                if val.lower() not in low_o:
                    miss_t.append(f"{term} → {val}")
        if miss_t:
            problems.append("thiếu thuật ngữ từ điển: " + "; ".join(miss_t[:5]))

    # 14. ky hieu so sanh / y khoa (n6 D6, realfix C): "HbA1c < 7,0%" ->
    # "HbA1c . 7,0%" truoc day VAN QUA cong (mo hinh thieu '<' trong tu vung).
    bad_sym = symbol_problems(s_raw, o_raw)
    if bad_sym:
        problems += bad_sym
    bad_exp = exponent_problems(s_raw, o_raw)
    if bad_exp:
        problems.append("mất/sai số mũ (lũy thừa): " + ", ".join(bad_exp[:4]))

    # 13. nghia: chu nguon con sot, y phu dinh them/mat, "type N", trat tu so
    problems += semantic_problems(s_raw, o_raw, src, dst, terms)
    return problems


# ------------------------------------------------------------------ ky hieu (n6 D6)
# Moi ky hieu nay o ban goc PHAI con trong ban dich (dem so lan). Lech = loi
# y khoa nguy hiem: mat '<' bien "duoi 7%" thanh "7%"; '<' thanh '>' dao
# nghia; mat 'µ' bien µg thanh g/mg (x1000).
# Cach viet tuong duong DUOC chap nhan (chi cac cach CUNG nghia, khong mo ho):
#   <= / =< / ≦ / ⩽ -> ≤ ;  >= / => / ≧ / ⩾ -> ≥ ;  +/- / +- -> ± ;
#   so x so / so * so -> × ;  μ (Hy Lap) = µ (micro) ;  mcg / microgam /
#   microgram(me)(s) -> µg ;  "phần trăm"/percent/pour cent/Prozent -> % ;
#   so + "độ"/degrees/degrés/Grad -> ° ; ℃ -> °C (NFKC).
# KHONG chap nhan chu thay cho < > ≤ ≥ ± ("dưới", "less than"...): tu do
# co the da co san trong cau ("dưới da") -> se che mat loi that.
SYMBOLS_CHECKED = "<>≤≥±×µ°%"
_SYM_STRICT = "<>≤≥±"
_SYM_SUBS = (
    # mui ten ASCII khong phai ky hieu so sanh: "a -> b", "x => y", "<=>"
    (re.compile(r"<=>|<->"), "⇔"),
    (re.compile(r"-+>"), "→"),
    (re.compile(r"<-+(?!\s?\d)"), "←"),
    (re.compile(r"=>"), "⇒"),
    (re.compile(r"<=|=<|≦|⩽"), "≤"),
    (re.compile(r">=|≧|⩾"), "≥"),
    (re.compile(r"\+\s?/\s?-|\+-(?=\s?\d)"), "±"),
    (re.compile(r"(?<=\d)\s?[xX*]\s?(?=\d)"), " × "),
    (re.compile(r"μ"), "µ"),
    (re.compile(r"(?<![A-Za-z])mcg(?![A-Za-z])"), "µg"),
    (re.compile(r"(?<![A-Za-z])micro\s?(?:gam|grammes?|grams?)(?![A-Za-z])", re.IGNORECASE), "µg"),
    # (?![A-Za-z]): "percentile" KHONG phai "%" (do that: VinAI "99th percentile")
    (re.compile(r"\s*(?:phần\s+trăm|percent|per\s+cent|pour\s+cent|prozent|por\s+ciento)"
                r"(?![A-Za-z])|\s*(?:パーセント|퍼센트)", re.IGNORECASE), "%"),
    (re.compile(r"(?<=\d)\s?(?:độ|degrees?|degrés?|grad)(?![A-Za-zÀ-ỹ])", re.IGNORECASE), "°"),
)


def _sym_norm(text):
    t = unicodedata.normalize("NFKC", text or "")
    for rx, rep in _SYM_SUBS:
        t = rx.sub(rep, t)
    return t


def symbol_counts(text):
    t = _sym_norm(text)
    return {c: t.count(c) for c in SYMBOLS_CHECKED if c in t}


def symbol_problems(src_text, out_text):
    """Danh sach loi ky hieu (rong = khop). Ap cho MOI nguon dich (offline
    va online) - ham thuan, khong phu thuoc ngon ngu."""
    sc, oc = symbol_counts(src_text), symbol_counts(out_text)
    miss = [c for c in SYMBOLS_CHECKED if sc.get(c, 0) > oc.get(c, 0)]
    extra = [c for c in _SYM_STRICT if oc.get(c, 0) > sc.get(c, 0)]
    out = []
    if miss:
        out.append("mất/sai ký hiệu: " + " ".join(miss))
    if extra:
        out.append("thêm ký hiệu không có trong bản gốc: " + " ".join(extra))
    return out


# ------------------------------------------------------------------ thuat ngu y khoa da ngon ngu
# Khai niem -> cach viet DUNG o tung ngon ngu. Nguon co khai niem -> ban
# dich PHAI co 1 cach viet dung cua ngon ngu dich. Bat loi mo hinh THAT
# (22/11/2026): metformin -> 甲状腺素 (thyroxine!) / "methormone";
# amoxicillin -> "Amorim" / "amoxicin" / アモキシリン; creatinine ->
# "myeloma" / 肾上腺素 (adrenalin); suy tim -> "Thiếu tim" / 心脏病.
# Chi la danh sach NHO cac thuat ngu hay gap - khong thay duoc nguoi doc.
MED_TERMS = {
    "amoxicillin": {
        "en": ["amoxicillin"],
        "vi": ["amoxicillin", "amoxicilin"],
        "fr": ["amoxicilline"],
        "ja": ["アモキシシリン"],
        "zh": ["阿莫西林"],
        "ko": ["아목시실린"],
    },
    "metformin": {
        "en": ["metformin"],
        "vi": ["metformin"],
        "fr": ["metformine"],
        "ja": ["メトホルミン"],
        "zh": ["二甲双胍"],
        "ko": ["메트포르민", "메트포민"],
    },
    "creatinine": {
        "en": ["creatinine"],
        "vi": ["creatinin"],
        "fr": ["créatinine"],
        "ja": ["クレアチニン"],
        "zh": ["肌酐"],
        "ko": ["크레아티닌"],
    },
    "heart failure": {
        "en": ["heart failure", "cardiac failure"],
        "vi": ["suy tim"],
        "fr": ["insuffisance cardiaque"],
        "ja": ["心不全"],
        "zh": ["心力衰竭", "心衰"],
        "ko": ["심부전"],
    },
    "hypertension": {
        "en": ["hypertension", "high blood pressure"],
        "vi": ["tăng huyết áp", "huyết áp cao", "cao huyết áp"],
        "fr": ["hypertension", "pression artérielle élevée"],
        "ja": ["高血圧"],
        "zh": ["高血压"],
        "ko": ["고혈압"],
    },
    "diabetes": {
        "en": ["diabetes"],
        "vi": ["đái tháo đường", "tiểu đường"],
        "fr": ["diabète"],
        "ja": ["糖尿病"],
        "zh": ["糖尿病"],
        "ko": ["당뇨병"],
    },
    "stroke": {
        "en": ["stroke"],
        "vi": ["đột quỵ", "tai biến mạch máu não"],
        "fr": ["accident vasculaire cérébral", "avc"],
        "ja": ["脳卒中"],
        "zh": ["中风", "卒中"],
        "ko": ["뇌졸중"],
    },
}


def _lang_key(lang):
    d = (lang or "").lower()
    if d.startswith(("zh", "zt")):
        return "zh"
    return d.split("-")[0]


def _has_form(text_low, form):
    if re.search(f"[{_CJK_ALL}]", form):
        return form in text_low
    return re.search(r"(?<![^\W\d_])" + re.escape(form) + r"(?![^\W\d_])", text_low) is not None


def _without_longer(text_low, lang, concept, form):
    """Bo cac cach viet DAI HON cua khai niem KHAC co chua form nay
    ("tăng huyết áp" = hypertension chua "huyết áp" = blood pressure)."""
    for c2, f2 in MED_TERMS.items():
        if c2 == concept:
            continue
        for g in f2.get(lang, []):
            if len(g) > len(form) and form in g.lower() and _has_form(text_low, g.lower()):
                text_low = text_low.replace(g.lower(), " ")
    return text_low


# fix45 p3: NGHIA SAI dac trung cua may dich (do that): tu dich chi hop le
# khi ban goc co tu "bien minh" cho nghia do. Vd "objectif" -> "ống kính"
# (lens) chi dung khi ban goc noi ve kinh/may anh; "tensionnel" -> "căng
# thẳng" (stress); "CVID" -> "lòng đất"; "bid" -> "thầu"; labetalol ->
# "thí nghiệm". Ban dich bi tu choi -> giu doan de dich lai truc tuyen.
_WRONG_SENSE = {
    "vi": [
        ("ống kính/thấu kính", r"ống kính|thấu kính",
         r"\blens|lentille|optique|optic|caméra|camera|microscop|photograph|appareil photo"),
        ("căng thẳng", r"căng thẳng",
         r"stress|strain|tense\b|tension(?!nel|\s+art)|anxi|nerveu|nervous|surmenage"),
        ("lòng đất/mặt đất", r"lòng đất|mặt đất",
         r"ground|soil|earth|underground|\bsol\b|terre|souterrain|floor"),
        ("thầu", r"(?<![^\W\d_])thầu(?![^\W\d_])",
         r"tender|contract|procure|bidding|appel d'offres|marché public|soumission"),
        (r"thí nghiệm", r"thí nghiệm",
         r"experiment|\btests?\b|trial|essai|expérien|laborat|\blab\b|assay|study|étude"),
        # fix45 p3b (do that medical_p, offline en->vi): "Ambulatory monitoring"
        # -> "Phân tích theo dõi" - "phân tích" chi dung khi ban goc noi ve
        # phan tich / danh gia.
        ("phân tích", r"phân tích",
         r"analy|assay|\bpars(?:e|ing)\b|breakdown|decompos|interpret|evaluat|assess|examin"),
        # "labetalol 20 mg IV may be given over 2 minutes" -> "có thể được cung
        # cấp hơn 2 phút": "cung cấp" (provide/supply) cho thuoc "given".
        ("cung cấp (thuốc 'given')", r"cung cấp",
         r"provid|suppl|furnish|offer|deliver|fourni|approvision|source of|rich in|contain|yield"),
        # fix45 p3b (do that wintest interior_200 offline): "Primary
        # immunodeficiencies" -> "triệu chứng tự miễn dịch"; "pneumococcal" ->
        # "phế thải" (waste) - phai la "phế cầu".
        ("tự miễn", r"tự miễn",
         r"auto-?immun|self-?antigen|auto-?anticorps|auto-?immun"),
        ("phế thải", r"phế thải",
         r"waste|scrap|discard|refuse\b|junk|obsolete|déchet|rebut"),
        # fix45 p3d (do that wintest syn_figure, Argos): "Antigen" -> "kháng
        # sinh" (antibiotic) - phai la "kháng nguyên".
        ("kháng sinh", r"kháng sinh",
         r"antibiot|antimicrob|antibacter|antibiotique|antibactérien"),
        # "uncommon but important disorders" -> "những rối loạn phổ biến" (mat
        # phu dinh, do that p3b interior_200): "phổ biến" chi hop le khi ban
        # goc co common/prevalent... (\bcommon khong khop "uncommon").
        ("phổ biến (gốc: uncommon/rare?)", r"(?<!không )(?<!ít )phổ biến",
         r"\bcommon|prevalent|widespread|popular|frequent|general|universal|spread|disseminat|courant|répandu"),
        # fix45 p3c (do that OPUS interior_200): "strongly suggests antibody
        # deficiency" -> "cho thấy mạnh mẽ là bị thiếu kháng thể" - trang tu
        # "mạnh mẽ" dinh "là" = sai ngu phap/nghia (phai "gợi ý mạnh đến").
        ("mạnh mẽ là ('strongly suggests')", r"mạnh mẽ là", r"(?!x)x"),
        # fix45 p3c (do that OPUS syn_table): "Deficiency of antibody
        # production" -> "Sự thoái hóa của việc sản xuất kháng thể".
        ("thoái hóa", r"thoái hóa|thoái hoá",
         r"degenerat|deteriorat|regress|dégénér|arthros|spondylos|osteoarthr|involution|atroph"),
        # "more than two episodes of pneumonia" -> "hơn hai triệu chứng viêm phổi"
        ("triệu chứng ('episodes')", r"triệu chứng",
         r"symptom|sign|manifest|complain|syndrom|feature|present|signe|symptôm"),
        # fix45 final S4 (do that bia 1.pdf offline: "SEVENTH EDITION" -> "PHIÊN
        # BẢN THỨ BẢY"): "phiên bản" = version (phan mem). An ban SACH la "ấn
        # bản" - chi chan khi ban goc noi ve edition (khong co version/release...).
        ("phiên bản ('edition' = ấn bản)", r"phiên bản",
         r"(?s)^(?!.*(?:\bedition|\béd\.|édition|edici[oó]n|edizione|auflage|\bedn\b))|version|versión"
         r"|release|variant|\bbuild\b|software|firmware|\bupdate|\bapp\b|\bv\d"),
    ],
}


_WORD_RE = re.compile(r"[^\W_]+(?:[.,]\d+)?")
# Tu lay / lap HOP LE trong tieng Viet (khong phai loi may dich).
_VI_REDUP_OK = frozenset(
    "từ dần đều thường nhiều ngày năm tháng tuần người nhà mỗi khác vừa rất xa chầm lần hàng chút".split()
)


_SLOT_TOKEN_RE = re.compile(
    r"_{1,2}\s*S[DXYZQWVU]\s*\d+\s*_{0,2}|(?<![^\W_])S[DXYZQWVU]\d+(?![^\W_])", re.IGNORECASE
)


def _adjacent_repeats(toks):
    out = []
    for n in (4, 3, 2, 1):
        for i in range(0, len(toks) - 2 * n + 1):
            if toks[i:i + n] == toks[i + n:i + 2 * n]:
                r = " ".join(toks[i:i + n])
                if r not in out:
                    out.append(r)
    return out


def repetition_problems(src_text, out_text, src=None, dst=None):
    """fix45 p3b (do that medical_p: "trung bình trung bình"): cum 1-4 tu LAP
    LIEN NHAU trong ban dich ma ban goc KHONG co lap lien nhau cung do dai.
    Bo qua tu lay tieng Viet (từ từ, dần dần ...) va chu 1 ky tu. Tra list."""
    # Placeholder/ma che (__SD0__, "__SD 1__", "SD2"...) KHONG phai tu: bo truoc
    # khi so n-gram (loi that test_offline_mt: "lặp từ 'sd'" voi __SD0__ __SD1__).
    o = [w.lower() for w in _WORD_RE.findall(_SLOT_TOKEN_RE.sub(" ", _nfkc(out_text or "")))]
    s = [w.lower() for w in _WORD_RE.findall(_SLOT_TOKEN_RE.sub(" ", _nfkc(src_text or "")))]
    src_lens = {len(r.split()) for r in _adjacent_repeats(s)}
    bad = []
    for r in _adjacent_repeats(o):
        toks = r.split()
        if len(toks) == 1 and (toks[0] in _VI_REDUP_OK or len(toks[0]) <= 1):
            continue
        if len(toks) in src_lens:
            continue  # ban goc cung co lap cum cung do dai -> co the dung
        bad.append(r)
    return bad


# "given/infused over 2 minutes" = THOI LUONG (trong 2 phut), khong phai
# "hơn 2 phút" (more than). Do that medical_p labetalol.
_OVER_DUR_SRC = re.compile(
    r"\b(?:given|infused|administered|injected|pushed|delivered|run)\b[^.;]{0,30}?\bover\s+"
    r"(\d+(?:[.,]\d+)?)(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*(?:min(?:ute)?s?|hours?|hrs?|h|sec(?:ond)?s?)\b",
    re.IGNORECASE,
)
_OVER_DUR_BAD = re.compile(r"(?:hơn|trên|quá)\s+(\d+(?:[.,]\d+)?)\s*(?:phút|giờ|giây)")


def duration_problems(src_text, out_text, src, dst):
    if _lang_key(dst) != "vi" or _family(src) != "en":
        return []
    nums = {m.group(1).replace(",", ".") for m in _OVER_DUR_SRC.finditer(_nfkc(src_text or ""))}
    if not nums:
        return []
    return [mo.group(0) for mo in _OVER_DUR_BAD.finditer(_nfkc(out_text or "").lower())
            if mo.group(1).replace(",", ".") in nums]


# fix45 p3c (do that VinAI en->vi, interior_200): "every 3-4 weeks" -> "mỗi tuần
# 3-4" (= moi tuan 3-4 lan / 3-4 cai) - so van du nen kiem so cho qua. Lich
# "every N(-M) <don vi>" phai ra "mỗi/cứ N(-M) <don vi>" hoac "N(-M) <don vi>
# (một) lần", cung so, cung don vi.
_IV_NUM = r"(\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
_IV_SRC = re.compile(r"\b(?:every|each)\s+" + _IV_NUM + r"\s*(day|week|month|year|hour)s?\b", re.IGNORECASE)
_IV_VI_NUM = (r"(\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|"
              r"mười hai)")
_IV_UNIT_VI = {"day": "ngày", "week": "tuần", "month": "tháng", "year": "năm", "hour": "giờ"}
_IV_VI = (
    re.compile(r"(?:mỗi|cứ|sau mỗi|cách)\s+" + _IV_VI_NUM + r"\s*(ngày|tuần|tháng|năm|giờ)"),
    re.compile(_IV_VI_NUM + r"\s*(ngày|tuần|tháng|năm|giờ)\s*(?:một|1)?\s*lần"),
)
_IV_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
             "eight": "8", "nine": "9", "ten": "10", "twelve": "12", "một": "1", "hai": "2", "ba": "3",
             "bốn": "4", "năm": "5", "sáu": "6", "bảy": "7", "tám": "8", "chín": "9", "mười": "10",
             "mười hai": "12"}


def _iv_norm(n):
    n = n.lower().strip()
    n = _IV_WORDS.get(n, n)
    return re.sub(r"\s*[-–]\s*", "-", n).replace(",", ".")


def interval_problems(src_text, out_text, src, dst):
    if _lang_key(dst) != "vi" or _family(src) != "en":
        return []
    want = [(_iv_norm(m.group(1)), _IV_UNIT_VI[m.group(2).lower()])
            for m in _IV_SRC.finditer(_nfkc(src_text or ""))]
    if not want:
        return []
    o = _nfkc(out_text or "").lower()
    have = [(_iv_norm(m.group(1)), m.group(2)) for rx in _IV_VI for m in rx.finditer(o)]
    bad = []
    for w in want:
        if w in have:
            have.remove(w)
        else:
            bad.append(f"gốc 'every {w[0]} …' → không thấy 'mỗi {w[0]} {w[1]}'")
    return bad


# fix45 p3c (do that OPUS en->vi co tu dien): "...strongly suggests antibody
# deficiency." -> "... gợi ý mạnh đến." - mo hinh BO MAT tan ngu cuoi cau, moi
# kiem tra khac (so, ma, thuat ngu, dich nguoc chrF) deu cho qua. Cau tieng
# Viet KET THUC bang gioi tu / lien tu / dong tu can tan ngu = cau cut.
_DANGLING_VI = re.compile(
    r"(?<![^\W\d_])(?:của|với|bởi|rằng|là|và|hoặc|các|những|đối với|liên quan đến|dẫn đến|gợi ý(?:\s+(?:mạnh|nhiều|rõ))?"
    r"(?:\s+(?:đến|tới))?|cho thấy|bao gồm|như là|nhằm|để)\s*[.!?;:]\s*$"
)
_DANGLING_EN = re.compile(r"\b(?:of|to|with|by|for|that|and|or|the|a|an|is|are|suggests?|shows?|include)\s*[.!?;:]\s*$",
                          re.IGNORECASE)


def dangling_problems(src_text, out_text, src, dst):
    if _lang_key(dst) != "vi" or _family(src) != "en":
        return []
    srcs = split_sentences(_nfkc(src_text or ""))
    if any(_DANGLING_EN.search(s) for s in srcs):
        return []
    return [s[-40:] for s in split_sentences(_nfkc(out_text or "")) if _DANGLING_VI.search(s)]


# fix45 p3c (do that offline en->vi o bang xet nghiem): "Low in HIV infection"
# -> "Nhiễm trùng HIV thấp" (= nhiem trung HIV muc do thap: DAO NGHIA), dung
# phai la "Thấp khi nhiễm HIV". Cum ngan "<muc do> in X" ma ban dich lai dat
# tinh tu muc do o CUOI (sau X) = sai.
_CELL_SRC = re.compile(
    r"^\s*(?:low|high|raised|elevated|increased|reduced|decreased|absent|present|normal)\s+in\s+\S", re.IGNORECASE
)
_CELL_LEAD_VI = r"(?:thấp|cao|tăng|giảm|không có|có mặt|bình thường|vắng mặt)"


def cell_order_problems(src_text, out_text, src, dst):
    if _lang_key(dst) != "vi" or _family(src) != "en":
        return []
    s = _nfkc(src_text or "").strip()
    if len(s.split()) > 7 or not _CELL_SRC.match(s):
        return []
    o = re.sub(r"\s*\([^)]*\)", "", _nfkc(out_text or "").lower()).strip(" .")
    if re.search(_CELL_LEAD_VI + r"$", o) and not re.match(_CELL_LEAD_VI + r"\b", o):
        return [f"{s!r} → {out_text!r}"]
    return []


# fix45 final S1 (do that wintest real_book_scan300, VinAI ca doan): "Formula:
# CO = HR x SV, where CO is cardiac output" -> "nơi CO là cung lượng tim" -
# "where" dinh nghia KY HIEU (sau cong thuc) phai la "trong đó"/"với", "nơi"
# (= cho/dia diem) la sai nghia. Chi bat dung mau: where + ky hieu (chu Hoa
# dau, <= 7 ky tu) + is/are/=/denotes ... va ban dich co "nơi <ky hieu>".
_WHERE_DEF_RE = re.compile(
    r"\bwhere\s+([A-Z][A-Za-z0-9_]{0,6})\s+(?:is|are|=|denotes|represents|stands\s+for)\b"
)


def where_definition_problems(src_text, out_text, src, dst):
    if _lang_key(src) != "en" or _lang_key(dst) != "vi":
        return []
    bad = []
    for m in _WHERE_DEF_RE.finditer(_nfkc(src_text or "")):
        sym = m.group(1)
        if re.search(r"(?<![^\W\d_])nơi\s+" + re.escape(sym) + r"(?![^\W_])", _nfkc(out_text or "")):
            bad.append(f"nơi {sym}")
    return bad


def wrong_sense_problems(src_text, out_text, src, dst):
    rules = _WRONG_SENSE.get(_lang_key(dst))
    if not rules or _lang_key(src) == _lang_key(dst):
        return []
    s_low, o_low = _nfkc(src_text).lower(), _nfkc(out_text).lower()
    bad = []
    for name, out_re, src_ok in rules:
        if re.search(out_re, o_low) and not re.search(out_re, s_low) and not re.search(src_ok, s_low):
            bad.append(name)
    return bad


# Chu viet tat VIET HOA cua ban goc (CVID, eGFR la tron hoa thuong - chi bat
# tu >=3 chu HOA/so, co it nhat 2 chu hoa) phai con nguyen trong ban dich.
# Do that: "Low in CVID" -> "Thấp trong lòng đất". Ngoai le: ten to chuc
# hay duoc dich ra chu (WHO -> Tổ chức Y tế Thế giới).
_ACRO_RE = re.compile(r"(?<![^\W_])(?=(?:[A-Z0-9]*[A-Z]){2})[A-Z][A-Z0-9]{2,}(?![^\W_])")
_ACRO_OK_TRANSLATED = frozenset(
    {"WHO", "OMS", "USA", "UK", "EU", "UE", "UN", "ONU", "UNICEF", "NB", "PS", "OK", "AND", "OR", "NOT"}
)


def acronym_problems(src_text, out_text):
    s, o = _nfkc(src_text or ""), _nfkc(out_text or "")
    letters = [c for c in s if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.5 * len(letters):
        return []  # dong VIET HOA TOAN BO (tieu de) - khong ap dung
    miss = []
    for a in dict.fromkeys(_ACRO_RE.findall(s)):
        if a in _ACRO_OK_TRANSLATED or re.fullmatch(r"[IVXLCDM]+", a):
            continue
        if not re.search(r"(?<![^\W_])" + re.escape(a) + r"(?![^\W_])", o, re.IGNORECASE):
            miss.append(a)
    return miss


def med_term_problems(src_text, out_text, src, dst):
    a, b = _lang_key(src), _lang_key(dst)
    s_low, o_low = _nfkc(src_text).lower(), _nfkc(out_text).lower()
    bad = []
    for concept, forms in MED_TERMS.items():
        if a not in forms or b not in forms:
            continue
        if any(_has_form(_without_longer(s_low, a, concept, f), f) for f in forms[a]):
            if not any(_has_form(o_low, f) for f in forms[b]):
                bad.append(f"{concept} → {forms[b][0]}")
    return bad


# ------------------------------------------------------------------ lieu dung (so GAN voi nghia)
# "3 lan/ngay trong 7 ngay" khong duoc thanh "1 lan/ngay trong 3 va 7 ngay"
# (do that ko->en "500 mg once daily for 3 and 7 days" - so van du nen bo
# kiem so cu cho qua). Doc tan suat / khoang cach / thoi gian KEM so.
_N = (
    r"(\d+(?:[.,]\d+)?|một|hai|ba|bốn|năm|sáu|bảy|tám|mười|one|two|three|four|five|six|seven|eight|ten|"
    r"un|une|deux|trois|quatre|sept|huit|dix|一|二|两|兩|三|四|五|六|七|八|十|세|네|두|한)"
)
_FREQ_PATTERNS = (
    # (kieu, regex, nhom so) - kieu: 'freq' (lan/ngay), 'every' (moi N gio), 'for' (trong N ngay)
    (
        "freq",
        rf"{_N}\s*lần\s*(?:/\s*ngày|mỗi\s+ngày|một\s+ngày|trong\s+ngày|hằng\s+ngày|hàng\s+ngày|ngày)",
    ),
    ("freq", rf"ngày\s+(?:uống|dùng|tiêm)?\s*{_N}\s*lần"),
    ("freq", rf"{_N}\s*(?:times?|x)\s*(?:a|per|each)?\s*(?:day|daily)"),
    ("freq", r"(?:(once)|(twice))\s*(?:a|per)?\s*(?:day|daily)"),
    ("freq", rf"{_N}\s*fois\s*par\s*jour"),
    ("freq", rf"(?:1\s*日|一日|毎日)\s*{_N}\s*回"),
    ("freq", rf"(?:每日|每天|一天|一日)\s*(?:服用|给药)?\s*{_N}\s*次"),
    ("freq", rf"(?:하루|1\s*일|매일)\s*(?:에)?\s*{_N}\s*(?:회|번)"),
    ("every", rf"(?:mỗi|cứ)\s*{_N}\s*giờ"),
    ("every", rf"(?:every|each|per|q)\s*{_N}\s*-?\s*h(?:ours?|rs?)?\b"),
    ("every", rf"(?:toutes\s+les|chaque)\s*{_N}\s*h(?:eures?)?\b"),
    ("every", rf"{_N}\s*時間\s*(?:ごと|おき|毎)"),
    ("every", rf"每\s*{_N}\s*(?:个)?\s*小时"),
    ("every", rf"{_N}\s*시간\s*(?:마다|간격)"),
    ("for", rf"(?:trong|kéo\s+dài)\s*{_N}\s*ngày"),
    ("for", rf"{_N}\s*ngày\s+(?:liên\s+tiếp|liên\s+tục)"),
    ("for", rf"(?:for|over)\s*{_N}\s*days?"),
    ("for", rf"(?:pendant|durant)\s*{_N}\s*jours?"),
    ("for", rf"{_N}\s*日\s*間"),
    ("for", rf"(?:连用|连续|共)?\s*{_N}\s*天"),
    ("for", rf"{_N}\s*일\s*(?:간|동안)"),
)
_FREQ_RES = [(k, re.compile(p, re.IGNORECASE)) for k, p in _FREQ_PATTERNS]
_WORDVAL = {
    "một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4,
    "bảy": 7, "tám": 8, "mười": 10, "seven": 7, "eight": 8, "ten": 10,
    "sept": 7, "huit": 8, "dix": 10, "两": 2, "兩": 2, "七": 7, "八": 8, "十": 10,
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "한": 1, "두": 2, "세": 3, "네": 4,
    "once": 1, "twice": 2,
}  # fmt: skip


def _val(tok):
    if tok is None:
        return None
    t = tok.lower()
    if t in _WORDVAL:
        return float(_WORDVAL[t])
    c = _num_candidates(t)
    return min(c) if c else None


def dosing(text):
    """{'freq': [3.0], 'every': [12.0], 'for': [7.0]} - lieu dung co so gan
    voi nghia (tan suat / khoang cach / thoi gian)."""
    t = _nfkc(text)
    found = {"freq": [], "every": [], "for": []}
    spans = []
    for kind, rx in _FREQ_RES:
        for m in rx.finditer(t):
            if any(m.start() < e and m.end() > s0 for s0, e in spans):
                continue
            tok = next((g for g in m.groups() if g), None)
            v = _val(tok)
            if v is not None:
                found[kind].append(v)
                spans.append((m.start(), m.end()))
    return {k: sorted(v) for k, v in found.items()}


def dosing_problems(src_text, out_text):
    ds, do = dosing(src_text), dosing(out_text)
    names = {"freq": "số lần/ngày", "every": "khoảng cách giờ", "for": "số ngày dùng"}
    bad = []
    for k in ("freq", "every", "for"):
        if ds[k] and ds[k] != do[k]:
            src_v = ", ".join(f"{v:g}" for v in ds[k])
            out_v = ", ".join(f"{v:g}" for v in do[k]) or "không có"
            bad.append(f"{names[k]} gốc {src_v} → dịch {out_v}")
    return bad


# ------------------------------------------------------------------ hien so theo ngon ngu
def render_scaled(value, dst):
    """64000000 -> "64 triệu" (vi) / "64 million" (en) / "64 millions" (fr)
    / "6400万" (ja, zh) / "6400만" (ko). Dung khi CHE so co thang (万/triệu)
    truoc khi dich: mo hinh khong bao gio phai tu doi thang so."""
    d = (dst or "").lower()

    def fmt(v, dec):
        s = (f"{v:.4f}").rstrip("0").rstrip(".")
        return s.replace(".", dec)

    if d.startswith(("ja", "zh", "zt")):
        if value >= 1e8 and value % 1e4 == 0:
            return fmt(value / 1e8, ".") + ("億" if d.startswith("ja") else "亿")
        if value >= 1e4:
            return fmt(value / 1e4, ".") + "万"
        return fmt(value, ".")
    if d.startswith("ko"):
        if value >= 1e8:
            return fmt(value / 1e8, ".") + "억"
        if value >= 1e4:
            return fmt(value / 1e4, ".") + "만"
        return fmt(value, ".")
    table = {
        "vi": ((1e9, "tỷ"), (1e6, "triệu"), (1e3, "nghìn"), ","),
        "en": ((1e9, "billion"), (1e6, "million"), (1e3, "thousand"), "."),
        "fr": ((1e9, "milliards"), (1e6, "millions"), (1e3, "mille"), ","),
    }.get(d.split("-")[0])
    if not table:
        return fmt(value, ".")
    *scales, dec = table
    for f, w in scales:
        if value >= f:
            return f"{fmt(value / f, dec)} {w}"
    return fmt(value, dec)


SCALED_RE = re.compile(rf"(?<!{_LW})(?<![\d.,])\d+(?:[.,]\d+)?{_SCALE_PART}")


def scaled_value(raw):
    """ "6400万" -> 64000000.0 (None neu khong doc duoc)."""
    q = extract_quantities(raw)
    if len(q) != 1 or len(q[0][0]) != 1:
        return None
    return next(iter(q[0][0]))


# ================================================================== kiem NGHIA (v1.6.6, 22/11/2026)
# Cong o tren chi kiem so/ma/don vi/thuat ngu - do that M2M100 van lot:
#   fr->vi "Thiếu suy tim" (L'insuffisance cardiaque = suy tim, khong co "thieu")
#   en->vi "bệnh nhân nữ 58-year-old" (chu Anh con nguyen) + "loại 2 đái tháo đường"
#   en->vi (real_book tr.1) "hơn người 64 triệu" (dung la "hơn 64 triệu người")
#   vi->en/fr/ko "a 2 diabetes" / "diabète de 2" / "2 당뇨병" (mat chu "type")
#   ko/fr->vi "Áp suất máu" (huyet ap = blood pressure, dich tung chu)
# Cac kiem tra duoi day la QUY TAC CHUNG (khong va tung cum tu): chu nguon
# con sot, y phu dinh/thieu hut xuat hien hoac mat, chu "type" tach khoi so,
# trat tu so trong tieng Viet. Them 1 khai niem y khoa ("blood pressure").

MED_TERMS["blood pressure"] = {
    "en": ["blood pressure", "bp"],
    "vi": ["huyết áp"],
    # fix45 p3 (do that heavy/raw/mt_app.jsonl ocrbook3): "L'objectif
    # tensionnel" (= muc tieu huyet ap) -> "Ống kính căng thẳng" QUA cong kiem.
    "fr": [
        "pression artérielle", "tension artérielle", "tensionnel", "tensionnelle",
        "tensionnels", "tensionnelles",
    ],
    "ja": ["血圧"],
    "zh": ["血压"],
    "ko": ["혈압"],
}

# fix45 p3: "cible/objectif tensionnel" -> "Huyết áp thấp hơn 130/80" (mat
# "muc tieu" -> doi nghia: chi tieu dieu tri thanh so do) - do that p3/drug.
MED_TERMS["target"] = {
    "en": ["target", "targets"],
    "vi": ["mục tiêu", "đích", "chỉ tiêu"],
    "fr": ["cible", "cibles", "objectif", "objectifs"],
}

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])")


def split_sentences(text):
    """Tach cau (giu ca cau cuoi khong co dau cham). Dung de doi chieu tung cau."""
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(_nfkc(text or "")) if p and p.strip()]
    return parts


def _aligned(src_text, out_text):
    """Cap (cau goc, cau dich) khi so cau bang nhau; khac -> ca doan."""
    a, b = split_sentences(src_text), split_sentences(out_text)
    if a and len(a) == len(b):
        return list(zip(a, b))
    return [(_nfkc(src_text or ""), _nfkc(out_text or ""))]


# ------------------------------------------------------------------ y phu dinh / thieu hut
# STRONG: tu phu dinh ro rang - ban dich them vao khi ban goc khong co (ke ca
# dang yeu) la SAI NGHIA; ban goc co ma ban dich mat ca dang manh lan yeu cung
# SAI NGHIA. WEAK: tien to/tu mang y thieu ("fails", "unspecified",
# "insufficient") - duoc phep dich thanh "không ..." nen chi dung de cho phep.
_NEG_STRONG = {
    "en": re.compile(
        r"(?<![\w'])(?:not|no|never|without|none|neither|nor|cannot|lack|lacks|lacking)(?!\w)|n't\b",
        re.IGNORECASE,
    ),
    "fr": re.compile(
        r"(?<!\w)(?:ne|pas|jamais|sans|aucun|aucune|rien|ni|manque|absence)(?!\w)|(?<!\w)n['’]",
        re.IGNORECASE,
    ),
    "vi": re.compile(r"(?<!\w)(?:không|chẳng|chưa|đừng|chớ|thiếu)(?!\w)", re.IGNORECASE),
}
_NEG_WEAK = {
    "en": re.compile(
        r"(?<!\w)(?:fail\w*|absent|absence|deficien\w*|insufficien\w*|unable|non-?\w+|"
        r"un(?!der|til|it|ivers|ited|ique|iform|ion|ilateral)\w{4,}|"
        r"in(?:adequat|complet|effective|tolera|activ|capab)\w*|less)(?!\w)",
        re.IGNORECASE,
    ),
    "fr": re.compile(
        r"(?<!\w)(?:insuffisan\w*|déficit\w*|carence\w*|incapable\w*|impossible\w*|"
        r"inefficace\w*|non-?\w*|indétermin\w*|inconnu\w*|absent\w*|défaillan\w*)(?!\w)",
        re.IGNORECASE,
    ),
    "vi": re.compile(r"(?<!\w)(?:mất|kém|ngừng|ngưng|hụt|vô)(?!\w)", re.IGNORECASE),
    # CJK: hinh vi phu dinh nam ca TRONG thuat ngu (心不全, 不整脈, 未満) nen
    # chi dung de CHO PHEP ban dich co "không" - khong dung de bat loi.
    "ja": re.compile(r"(?:ない|なく|ません|ず|無|不|非|未)"),
    "zh": re.compile(r"(?:不|没|無|无|非|未)"),
    "ko": re.compile(r"(?:않|없|못|아니|부족|결핍|불충분|불능|부전)"),
}
# Cum co chu phu dinh nhung KHONG mang nghia phu dinh.
_NEG_NOT = {
    "vi": re.compile(
        r"(?<!\w)(?:không khí|không gian|hàng không|không quân|không lưu|"
        r"thiếu máu|thiếu niên|thiếu nhi|thiếu oxy|thiếu ôxy|thiếu tá|thiếu úy|thiếu uý|"
        r"thiếu tướng|thiếu nữ|thiếu sinh quân)(?!\w)",
        re.IGNORECASE,
    ),
    "en": re.compile(r"(?<!\w)(?:no\.|nos\.)", re.IGNORECASE),
    "fr": re.compile(r"(?<!\w)(?:non loin)(?!\w)", re.IGNORECASE),
}


def _term_forms(lang):
    """Moi cach viet thuat ngu cua 1 ngon ngu (MED_TERMS + tu dien y khoa
    Anh-Viet) - thuat ngu chua chu phu dinh ("insuffisance cardiaque",
    "không dung nạp") la 1 KHOI, khong tinh la y phu dinh."""
    k = _lang_key(lang)
    forms = [f for v in MED_TERMS.values() for f in v.get(k, [])]
    try:
        from .medical import MEDICAL_GLOSSARY

        if k == "en":
            forms += list(MEDICAL_GLOSSARY.keys())
        elif k == "vi":
            forms += [v for v in MEDICAL_GLOSSARY.values() if v]
    except Exception:
        pass
    return sorted({f.lower() for f in forms if f}, key=len, reverse=True)


def _strip_terms(text, lang):
    low = _nfkc(text).lower()
    for f in _term_forms(lang):
        if re.search(f"[{_CJK_ALL}]", f):
            low = low.replace(f, " ")
        elif f in low:
            low = re.sub(r"(?<![^\W\d_])" + re.escape(f) + r"(?![^\W\d_])", " ", low)
    k = _lang_key(lang)
    if k in _NEG_NOT:
        low = _NEG_NOT[k].sub(" ", low)
    if k == "ja":
        low = low.replace("未満", " ")
    return low


def _neg(text, lang):
    """(co_manh, co_yeu) sau khi bo thuat ngu."""
    k = _lang_key(lang)
    t = _strip_terms(text, lang)
    strong = bool(_NEG_STRONG[k].search(t)) if k in _NEG_STRONG else False
    weak = bool(_NEG_WEAK[k].search(t)) if k in _NEG_WEAK else False
    return strong, weak


def negation_problems(src_text, out_text, src, dst):
    """Y phu dinh/thieu hut THEM vao hoac BI MAT (doi chieu tung cau)."""
    a, b = _lang_key(src), _lang_key(dst)
    if b not in _NEG_STRONG:  # dich SANG CJK: khong kiem duoc an toan (bao cao)
        return []
    bad = []
    for i, (s, o) in enumerate(_aligned(src_text, out_text), 1):
        s_strong, s_weak = _neg(s, a)
        o_strong, o_weak = _neg(o, b)
        if o_strong and not (s_strong or s_weak):
            bad.append(f"câu {i}: bản dịch thêm ý phủ định/thiếu hụt không có trong bản gốc")
        if a in _NEG_STRONG and s_strong and not (o_strong or o_weak):
            bad.append(f"câu {i}: bản dịch mất ý phủ định của bản gốc")
    return bad


# ------------------------------------------------------------------ chu nguon con sot (chua dich)
_VI_ONLY_RE = _VI_STRICT_RE
_VI_SYLL_RE = re.compile(
    r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?"
    r"(?:[aeiouy]{1,3})(?:ch|nh|ng|[cmnpt]|)$"
)
_EN_FUNC = frozenset(
    "the and of with is are was were for every daily times day days year years old should "
    "which that this these those from by after before has have had".split()
)
_FR_FUNC = frozenset(
    "le la les des du une est sont avec pour dans chez jours fois mais aussi qui que cette "
    "patiente".split()
)
# Chinh ta CHI tieng Anh (tu Anh chep sang ban Phap) / CHI tieng Phap.
_EN_ONLY_RE = re.compile(r"w|k|sh|ck|ee|oo|(?:ing|ly|ness|ful|ed)$")
_FR_ONLY_RE = re.compile(r"[éèêàâùûîïôçœ]|(?:eau|eux|aux)$")
_WORD_RE = re.compile(r"[^\W\d_](?:[^\W\d_]|['’-](?=[^\W\d_]))*")


def _fold(w):
    w = unicodedata.normalize("NFD", w.lower()).replace("đ", "d")
    return "".join(c for c in w if unicodedata.category(c) != "Mn")


def _is_vi_syllable(w):
    return bool(_VI_SYLL_RE.match(_fold(w)))


def _keep_words(dst, terms):
    keep = set()
    for v in MED_TERMS.values():
        for f in v.get(_lang_key(dst), []):
            keep.update(x.lower() for x in _WORD_RE.findall(f))
    for v in (terms or {}).values():
        if v:
            keep.update(x.lower() for x in _WORD_RE.findall(str(v)))
    try:
        from .medical import LATIN_KEEP, LATIN_SUBSTANCES, MEDICAL_GLOSSARY

        keep.update(LATIN_SUBSTANCES)
        if _lang_key(dst) == "vi":
            # fix45 p3 (do that h9a office): "container" bi bao "chưa dịch"
            # du tu dien logistics dich container -> container (dang VIET
            # dung). Moi tu dien chuyen nganh dong goi deu duoc tinh.
            try:
                from .logistics import LOGISTICS_GLOSSARY

                for v in LOGISTICS_GLOSSARY.values():
                    keep.update(x.lower() for x in _WORD_RE.findall(v or ""))
            except Exception:  # noqa: BLE001
                pass

        if _lang_key(dst) == "vi":
            for v in MEDICAL_GLOSSARY.values():
                keep.update(x.lower() for x in _WORD_RE.findall(v or ""))
        for p in LATIN_KEEP:
            keep.update(x.lower() for x in _WORD_RE.findall(p))
    except Exception:
        pass
    keep.update(u.lower() for u in _UNITS)
    keep.update(
        {"min", "type", "icd", "ph", "pg", "ng", "nmol", "pmol", "µl", "ul", "iu", "bpm", "hz"}
        | {"kpa", "mosm", "meq", "mu", "u", "kcal", "h"}
    )
    return keep


_EN_SUFFIXES = (
    ("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"),
    ("ly", ""), ("ical", ""), ("al", ""), ("ic", ""), ("ness", ""), ("ers", "er"), ("er", ""),
    ("ism", ""), ("ist", ""), ("ian", ""), ("an", ""),
)  # fmt: skip


def en_proper_name(w):
    """fix45 final S1: tu tieng Anh viet IN HOA / Viet Hoa (>= 4 chu cai) la
    TEN RIENG theo tu dien cua chinh Tesseract eng (app/en_lexicon.py): chi co
    dang Viet Hoa, KHONG co dang viet thuong, va goc tu (bo -s/-es/-ed/-ing...)
    cung khong phai tu thuong. Vd NORTHGATE/Elsevier/Lippincott -> True;
    HEART/FAILURE/MEDICAL/IMMUNOLOGY -> False; tu khong co trong tu dien (vun
    OCR \"FAILUBE\", thuat ngu la) -> False (khong mo lo hong: tu la KHONG duoc
    giu nguyen ma coi la da dich - van di dich / van bi cong bat)."""
    if not w or len(w) < 4 or not w.isascii() or not w.isalpha() or not w[:1].isupper():
        return False
    if not (w[1:].islower() or w.isupper()):
        return False
    try:
        from .en_lexicon import EN_CAP_ONLY, EN_LOWER
    except Exception:  # pragma: no cover - thieu file du lieu: an toan = khong phai ten
        return False
    low = w.lower()
    if low in EN_LOWER or low not in EN_CAP_ONLY:
        return False
    if low.endswith(("ian", "ean")) and len(low) >= 7:
        # fix45 final S4 (G3 m-9): tinh tu tu ten nguoi (Mendelian, Freudian,
        # Darwinian) KHONG giu nguyen - tieng Viet noi "theo Mendel"/"kiểu Freud".
        # Giu y nguyen = chua dich -> de MT dich + cong bat neu con sot.
        return False
    for suf, rep in _EN_SUFFIXES:
        if low.endswith(suf) and len(low) - len(suf) >= 4 and (low[: -len(suf)] + rep) in EN_LOWER:
            return False
    return True


def _title_case_line(src_text):
    """Dong kieu TIEU DE (>= 60% tu >= 4 chu cai viet hoa dau, >= 2 tu): o day
    chu hoa KHONG bao hieu ten rieng ("Heart Failure: A Clinical Review",
    "Northgate Medical" sau khi translator ha chu IN HOA)."""
    ws = [x for x in re.findall(r"[A-Za-z]{4,}", src_text or "")]
    return len(ws) >= 2 and sum(x[0].isupper() for x in ws) >= 0.6 * len(ws)


# Viet tat y khoa TRUNG voi tu thuong tieng Anh (CAD, ALL, ACE...) - luon la viet tat.
_WORDLIKE_ACRONYMS = frozenset(
    "ACE PET CAD PAD ALL SOB BID LAD MAP CAT MEN FAST ECHO RAS DOT TENS MAC ARB AIDS SARS LASER STAT ARDS GERD "
    "MRI CT ECG EKG COPD DNA RNA ICU ER OR IV IM SC PO PRN HIV HBV HCV TB UTI CABG SLE RA MS".split()
)


def _allcaps_line(text):
    ws = re.findall(r"[A-Za-z]{2,}", text or "")
    return len(ws) >= 2 and sum(x.isupper() for x in ws) >= 0.6 * len(ws)


def _caps_word_not_acronym(w, src_text):
    """fix45 final S4 (G3 m-7): trong dong IN HOA ("SEVERE ANEMIA"), chu hoa KHONG
    bao hieu viet tat: tu >= 3 chu co trong tu dien tu THUONG tieng Anh (Tesseract
    eng) ma khong phai viet tat y khoa da biet -> la tu thuong chua dich. Dong chu
    thuong ("patients with CAD") giu nguyen hanh vi cu (chu hoa = viet tat)."""
    if len(w) < 3 or not w.isalpha() or not _allcaps_line(src_text):
        return False
    if w in _WORDLIKE_ACRONYMS:
        return False
    try:
        from .en_lexicon import EN_LOWER
        from .medical import MEDICAL_ABBR
    except Exception:  # pragma: no cover
        return False
    return w.lower() in EN_LOWER and w not in MEDICAL_ABBR


def _proper_or_abbr(w, src_text, src_lang=None):
    """Ten rieng / viet tat: giu nguyen la DUNG (BNP, HbA1c, eGFR, Framingham)."""
    if w.isupper() and len(w) <= 6 and _caps_word_not_acronym(w, src_text):
        return False
    if any(c.isupper() for c in w[1:]) or (w.isupper() and len(w) <= 6):
        return True
    if (
        w[:1].isupper()
        and _lang_key(src_lang) == "en"
        and _title_case_line(src_text)
        and not en_proper_name(w)
        and len(w) >= 4
    ):
        # fix45 final S1: tieu de Viet Hoa tung tu - tu THUONG tieng Anh (co
        # dang viet thuong trong tu dien Tesseract eng: Medical, Clinical,
        # Review) con nguyen = CHUA DICH, khong phai ten rieng. (Truoc day:
        # "NORTHGATE Medical" -> "NORTHGATE Medical" qua cong.)
        try:
            from .en_lexicon import EN_LOWER
        except Exception:  # pragma: no cover
            EN_LOWER = frozenset()
        if w.lower() in EN_LOWER:
            return False
    if w[:1].isupper():
        # Viet hoa o GIUA cau trong ban goc -> ten rieng.
        for m in re.finditer(r"(?<![^\W\d_])" + re.escape(w) + r"(?![^\W\d_])", src_text):
            before = src_text[: m.start()].rstrip()
            if before and before[-1] not in '.!?:;("“':
                return True
    return False


def leftover_problems(src_text, out_text, src, dst, terms=None):
    """Chu cua ngon ngu NGUON con nguyen trong ban dich (khong phai thuat
    ngu/ten thuoc/ten rieng/ma/don vi) -> ban dich chua dich het."""
    a, b = _lang_key(src), _lang_key(dst)
    if a == b:
        return []
    s, o = _nfkc(src_text or ""), _nfkc(out_text or "")
    try:
        from .medical import _is_drug
    except Exception:  # pragma: no cover

        def _is_drug(w):
            return False

    keep = _keep_words(b, terms)
    src_words = {}
    for w in _WORD_RE.findall(s):
        for part in [w] + re.split(r"[-'’]", w):
            if part:
                src_words.setdefault(part.lower(), part)
    left = []
    for w in _WORD_RE.findall(o):
        parts = [p for p in re.split(r"[-'’]", w) if p] if "-" in w else [w]
        if len(parts) > 1 and (_is_drug(w) or any(_is_drug(x) for x in parts)):
            continue  # "sacubitril-valsartan": ten thuoc ghep
        for p in parts:
            low = p.lower()
            if low in keep or _is_drug(p) or _proper_or_abbr(p, s, a):
                continue
            if a == "vi" and b in ("en", "fr"):
                if _VI_ONLY_RE.search(p) and not p[:1].isupper():
                    left.append(p)
                continue
            if low not in src_words:
                continue
            if _proper_or_abbr(src_words[low], s, a):
                # fix44: ban goc la viet tat/ten ("IgA"), may dich doi hoa/
                # thuong ("Iga") - van la giu nguyen viet tat, khong phai sot.
                continue
            if b == "vi" and a in ("en", "fr"):
                # fix44: token 2 chu viet hoa (Fe, Na, ky hieu hoa hoc / chu
                # viet tat / vun OCR) khong phai "chu chua dich" - do that
                # tren bia sach o may user: "Fe" lam loai ca doan.
                if len(p) <= 2 and p[:1].isupper():
                    continue
                if len(low) >= 2 and not _is_vi_syllable(low):
                    left.append(p)
            elif b == "fr" and a == "en":
                if low in _EN_FUNC or _EN_ONLY_RE.search(low):
                    left.append(p)
            elif b == "en" and a == "fr":
                if low in _FR_FUNC or _FR_ONLY_RE.search(low):
                    left.append(p)
            elif b in ("ja", "zh", "ko") and a in ("en", "fr", "vi"):
                if len(low) >= 4 and p.islower():
                    left.append(p)
    if b == "vi" and a == "en":
        left += [w for w in copied_function_words(s, o) if w not in left]
    if left:
        return ["còn chữ chưa dịch: " + ", ".join(list(dict.fromkeys(left))[:6])]
    return []


# fix45 final S1 (do that wintest real_book_scan300, VinAI): "cardiac output in
# L/min" -> "cung lượng tim in L/min" QUA cong vi "in" trung am tiet Viet ("in"
# = in an). Tu chuc nang tieng Anh nam trong 1 cum 2 tu CHEP NGUYEN tu ban goc
# (canh don vi / ky hieu / tu Anh) = chua dich - du la am tiet Viet hop le.
_EN_FUNC_COPY = frozenset(
    "in on at to of for from with by per into onto than as or and the a an is are was be "
    "do can no so".split()
)
_TOK_STRIP = ".,;:!?()[]{}\"'“”‘’"


def _toks(text):
    return [t.strip(_TOK_STRIP) for t in (text or "").split() if t.strip(_TOK_STRIP)]


def copied_function_words(src_text, out_text):
    """Tu chuc nang tieng Anh trong ban dich tieng Viet ma CA CUM 2 tu (tu do +
    tu ke ben) giong het 1 cum trong ban goc tieng Anh -> danh sach tu do."""
    st = [t.lower() for t in _toks(src_text)]
    pairs = set(zip(st, st[1:]))
    ot = _toks(out_text)
    bad = []
    for i, t in enumerate(ot):
        lt = t.lower()
        if lt not in _EN_FUNC_COPY:
            continue
        prev_ = ot[i - 1].lower() if i else None
        next_ = ot[i + 1].lower() if i + 1 < len(ot) else None
        if (prev_ is not None and (prev_, lt) in pairs) or (next_ is not None and (lt, next_) in pairs):
            # Ca 2 tu deu la am tiet Viet ("to do", "an to") hiem khi trung cum
            # Anh; chi bat khi tu ke ben KHONG phai chu Viet thuan (don vi, ky
            # hieu, so, tu Anh) - tranh bao oan cau Viet hop le.
            nb = [x for x in (prev_ if prev_ is not None and (prev_, lt) in pairs else None,
                              next_ if next_ is not None and (lt, next_) in pairs else None) if x]
            if any(not _is_vi_word_token(x) for x in nb):
                bad.append(t)
    return bad


def _is_vi_word_token(tok):
    return bool(tok) and tok.isalpha() and _is_vi_syllable(tok)


# ------------------------------------------------------------------ "type N" phai di cung so
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
_TYPE_SRC = {
    "en": re.compile(r"(?<!\w)type\s*([0-9]+|i{1,3}|iv)(?!\w)", re.IGNORECASE),
    "fr": re.compile(r"(?<!\w)type\s*([0-9]+|i{1,3}|iv)(?!\w)", re.IGNORECASE),
    "vi": re.compile(
        r"(?<!\w)(?:típ|týp|tuýp|tip|type|loại|kiểu)\s*([0-9]+|i{1,3}|iv)(?!\w)", re.IGNORECASE
    ),
    "ja": re.compile(r"([0-9]+|[一二三])\s*型"),
    "zh": re.compile(r"([0-9]+|[一二三])\s*型"),
    "ko": re.compile(r"(?:제\s*)?([0-9]+)\s*형|유형\s*([0-9]+)"),
}
_CJK_NUM = {"一": 1, "二": 2, "三": 3}


def _type_numbers(text, lang):
    rx = _TYPE_SRC.get(_lang_key(lang))
    if not rx:
        return []
    out = []
    for m in rx.finditer(_nfkc(text or "")):
        g = next((x for x in m.groups() if x), "")
        g = g.lower()
        out.append(_ROMAN.get(g) or _CJK_NUM.get(g) or (int(g) if g.isdigit() else g))
    return out


def type_problems(src_text, out_text, src, dst):
    """'type 2 diabetes' -> ban dich PHAI giu chu 'type/típ/loại/型/형' canh so 2
    (do that: 'a 2 diabetes', 'diabète de 2', '2 당뇨병' - nghia doi han)."""
    want = _type_numbers(src_text, src)
    if not want:
        return []
    have = list(_type_numbers(out_text, dst))
    miss = []
    for n in want:
        if n in have:
            have.remove(n)
        else:
            miss.append(str(n))
    if miss:
        return ["mất chữ 'type/típ' đi cùng số: " + ", ".join(miss)]
    return []


# ------------------------------------------------------------------ trat tu so (tieng Viet)
_VI_SCALE = r"(?:triệu|tỷ|tỉ|nghìn|ngàn|trăm)"
_VI_ORDER_RES = (
    # "hơn người 64 triệu" (dung: "hơn 64 triệu người") - so dung NGAY sau
    # tu so sanh luong; danh tu chen giua la sai trat tu.
    re.compile(
        # tu chen giua la tu so sanh/muc khac ("tới trên 64 triệu", "hơn mức
        # 64 triệu") van DUNG tieng Viet - khong tinh (fix42: bao nham).
        r"(?<!\w)(?:hơn|trên|khoảng|gần|dưới|tới|chừng)\s+"
        r"(?!(?:hơn|trên|khoảng|gần|dưới|tới|đến|chừng|mức|xấp|ít|tối|là)(?!\w))"
        r"([^\s\d,.;:()]+)\s+\d[\d.,]*\s*" + _VI_SCALE + r"(?!\w)",
        re.IGNORECASE,
    ),
    # "64 triệu mọi người" (dung: "64 triệu người")
    re.compile(r"\d[\d.,]*(?:\s*" + _VI_SCALE + r")?\s+mọi(?!\w)", re.IGNORECASE),
)


# "more than 64 million people" -> M2M: "nhiều người hơn 64 triệu trên toàn
# thế giới" (do that 23/11/2026): danh tu bi day ra TRUOC so. Ban goc co
# "<so> million <danh tu>" thi ban Viet phai co "<so> triệu <danh tu>" - ngay
# sau "triệu" la gioi tu / dau cau / het cau la sai trat tu.
_EN_SCALE_NOUN_RE = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(million|billion|thousand|trillion)s?\s+([A-Za-z]+)",
    re.IGNORECASE,
)
_EN_NOT_NOUN = frozenset(
    "of in on at to for by with and or per a an the each every worldwide globally annually "
    "yearly daily nationwide overall total times than more less from since during among "
    "across around over under between into is are was were".split()
)
_VI_SCALE_NEXT_RE = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(triệu|tỷ|tỉ|nghìn|ngàn)(?!\w)\s*([^\W\d_]+|[^\w\s]|$)",
    re.IGNORECASE,
)
_VI_NOT_NOUN = frozenset(
    "trên ở tại trong của và mỗi khắp toàn với cho hoặc hay từ đến vào là hơn so khi "
    "nhưng thì mà nên".split()
)


def _scale_noun_problems(src_text, out_text, src):
    if _lang_key(src) != "en":
        return []
    want = set()
    for m in _EN_SCALE_NOUN_RE.finditer(_nfkc(src_text or "")):
        if m.group(3).lower() in _EN_NOT_NOUN:
            continue
        v = scaled_value(f"{m.group(1)} {m.group(2)}")
        if v is not None:
            want.add(round(v))
    if not want:
        return []
    bad = []
    for m in _VI_SCALE_NEXT_RE.finditer(_nfkc(out_text or "")):
        v = scaled_value(f"{m.group(1)} {m.group(2)}")
        if v is None or round(v) not in want:
            continue
        nxt = m.group(3)
        if not nxt or not nxt[0].isalpha() or nxt.lower() in _VI_NOT_NOUN:
            bad.append(
                f"sai trật tự số trong tiếng Việt: danh từ không đứng sau {m.group(0).strip()!r}"
            )
    return bad


def vi_order_problems(out_text, dst, src_text=None, src=None):
    if _lang_key(dst) != "vi":
        return []
    t = _nfkc(out_text or "")
    for rx in _VI_ORDER_RES:
        m = rx.search(t)
        if m:
            return [f"sai trật tự số trong tiếng Việt: {m.group(0)!r}"]
    if src_text is not None:
        return _scale_noun_problems(src_text, out_text, src)
    return []


def sentence_problems(src_text, out_text, src, dst):
    """Ban dich it cau hon ban goc = cau bi gop / mat dau ket cau / mat
    nguyen cau (do that M2M: "... đổ đầy thất Tăng huyết áp ..."). Chi xet
    ngon ngu co dau ket cau ro rang; ban goc 1 cau thi bo qua."""
    a, b = _count_sentences(src_text), _count_sentences(out_text)
    if a < 2 or b >= a:
        return []
    return [f"bản dịch có {b} câu, bản gốc {a} câu (gộp câu / mất câu / mất dấu kết câu)"]


# Chu viet tat co dau cham KHONG phai ket cau (Dr. Smith, e.g. aspirin, Fig. 2).
_ABBR = frozenset(
    "dr mr mrs ms prof st vs etc eg ie fig figs no nos approx ca cf al vol pp ed eds "
    "bs ths ts gs pgs tp ng tr sđd".split()
)


def _count_sentences(text):
    n = 0
    for p in split_sentences(text):
        tail = p.rstrip(")]}\"'’”» ")
        # fix44: chu ky ten viet tat "A.S.H." / "J.R.R." la ten nguoi, khong
        # phai ket cau (do that: tac gia "PETER A.S.H. BROWN" tren bia sach).
        if re.search(r"(?:^|\s)(?:[^\W\d_]\.){2,}$", tail):
            continue
        last = re.findall(r"(?:^|\s)([^\W\d_][\w.]*)\.$", tail)
        if last:
            w = last[-1].lower().replace(".", "")
            if w in _ABBR or (len(w) == 1 and last[-1][:1].isupper()):
                continue  # dinh voi cau sau, khong dem
        n += 1
    return n


# ------------------------------------------------------------------ sua TAT DINH (chi trat tu/dinh dang)
_VI_TYPE_MARK = r"(?:loại|kiểu|týp|típ|tuýp|type)"


def _vi_disease_forms():
    forms = set(MED_TERMS["diabetes"]["vi"])
    try:
        from .medical import MEDICAL_GLOSSARY

        forms.update(v for v in MEDICAL_GLOSSARY.values() if v and len(v.split()) >= 2)
    except Exception:
        pass
    return sorted(forms, key=len, reverse=True)


def repair(out_text, src_text, src, dst):
    """Sua chac chan dung, KHONG doi nghia:
    - tieng Viet: '<loại/típ> N <bệnh>' -> '<bệnh> típ N' (thuat ngu Viet:
      'đái tháo đường típ 2'; do that M2M: 'loại 2 đái tháo đường');
    - don vi ghep bi chen dau cach: 'pg / ml' -> 'pg/mL' (lay dung cach viet
      trong ban goc), 'L / phút' -> 'L/phút'."""
    if not out_text:
        return out_text
    o = out_text
    if _lang_key(dst) == "vi":
        alt = "|".join(re.escape(f) for f in _vi_disease_forms())
        rx = re.compile(
            rf"(?<!\w){_VI_TYPE_MARK}\s+([0-9]+|I{{1,3}}|IV)\s+({alt})(?!\w)", re.IGNORECASE
        )
        o = rx.sub(lambda m: f"{m.group(2)} típ {m.group(1).upper()}", o)
        # "đái tháo đường loại 2" / "kiểu 2" -> "típ 2" (thuat ngu chuan Bo Y te)
        rx2 = re.compile(
            rf"(?<!\w)({alt})\s+(?:loại|kiểu|tuýp|type|týp)\s+([0-9]+|I{{1,3}}|IV)(?!\w)",
            re.IGNORECASE,
        )
        o = rx2.sub(lambda m: f"{m.group(1)} típ {m.group(2).upper()}", o)
    src_units = {}
    for m in re.finditer(r"(?<![\w/])([A-Za-zµμ]{1,4})/([A-Za-zµμ]{1,5})(?![\w/])", src_text or ""):
        src_units[(m.group(1).lower(), m.group(2).lower())] = m.group(0)

    def _fix(m):
        key = (m.group(1).lower(), m.group(2).lower())
        if key in src_units:
            return src_units[key]
        if any(k[0] == key[0] for k in src_units):
            return f"{m.group(1)}/{m.group(2)}"
        return m.group(0)

    o = re.sub(r"(?<![\w/])([A-Za-zµμ]{1,4})\s+/\s+([^\W\d_]{1,6})(?![\w/])", _fix, o)
    return o


def semantic_problems(src_text, out_text, src, dst, terms=None):
    """Cac kiem tra nghia RE (khong can mo hinh): goi tu validate()."""
    p = []
    p += leftover_problems(src_text, out_text, src, dst, terms)
    p += negation_problems(src_text, out_text, src, dst)
    p += type_problems(src_text, out_text, src, dst)
    p += vi_order_problems(out_text, dst, src_text, src)
    p += sentence_problems(src_text, out_text, src, dst)
    return p


# ------------------------------------------------------------------ dich nguoc (round-trip)
def chrf(hyp, ref, n=6, beta=2.0):
    """chrF (Popovic 2015): F-beta cua n-gram ky tu 1..6, bo khoang trang,
    chu thuong. 0..100."""
    h = re.sub(r"\s+", "", _nfkc(hyp or "").lower())
    r = re.sub(r"\s+", "", _nfkc(ref or "").lower())
    if not h or not r:
        return 0.0
    precs, recs = [], []
    for k in range(1, n + 1):
        hg, rg = {}, {}
        for i in range(len(h) - k + 1):
            hg[h[i : i + k]] = hg.get(h[i : i + k], 0) + 1
        for i in range(len(r) - k + 1):
            rg[r[i : i + k]] = rg.get(r[i : i + k], 0) + 1
        if not hg or not rg:
            continue
        m = sum(min(c, rg.get(g, 0)) for g, c in hg.items())
        precs.append(m / sum(hg.values()))
        recs.append(m / sum(rg.values()))
    if not precs:
        return 0.0
    p, rc = sum(precs) / len(precs), sum(recs) / len(recs)
    if p + rc == 0:
        return 0.0
    b2 = beta * beta
    return 100.0 * (1 + b2) * p * rc / (b2 * p + rc)


# Nguong chot tu do that 22/11/2026 (raw: ~/workspace/offline-mt-work/semantic/
# rt_raw.jsonl + rt_human.json, bao cao SachDichPro-offline-semantic-report.md):
# nguon Latin/Viet - chrF dich nguoc cua ban DUNG thap nhat 31.0 (14 ban may
# dich dung + 30 cap van ban nguoi viet: thap nhat 34.2),
# cua 8 ban SAI NGHIA 41.8-91.1 - chrF KHONG tach duoc loi nghia tinh vi (mo
# hinh dich nguoc "sua" luon loi). Vi vay dich nguoc chi la LUOI CHAN RAC
# (ban dich lac de / bia cau / lap vo nghia), dat duoi moi ban dung da do; loi
# nghia tinh vi do semantic_problems() o tren bat. Muc tung cau KHONG dung:
# ban dung co cau chi 6.7 (ko->vi).
ROUNDTRIP_MIN_CHRF = 25.0
ROUNDTRIP_MIN_SENTENCES = 4


def roundtrip_applies(src):
    """Dich nguoc co y nghia khi ngon ngu GOC la chu Latin/Viet (do that:
    nguon CJK - chrF ban dung 20.6-55, ban sai 41.8-45.5 -> khong tach duoc)."""
    return _lang_key(src) not in ("ja", "zh", "ko")


def roundtrip_problems(src_text, back_text, src):
    """So ban DICH NGUOC (ve ngon ngu goc) voi ban goc: chrF ca doan (chan
    rac) + y phu dinh/thieu hut them vao (cung ngon ngu - so truc tiep)."""
    if not back_text or not back_text.strip():
        return ["dịch ngược ra trống"]
    bad = []
    score = chrf(back_text, src_text)
    # chrF chi duoc hieu chinh tren doan >= 4 cau. Cau ngan: ban dich DUNG
    # van lech chu khi dich nguoc (do that: "Bệnh nhân bị phù." -> "He's got a
    # swelling.", chrF 10 voi "The patient has edema.") -> khong dung chrF.
    # Nguon Nhat/Trung/Han: chrF ky tu cua ban DUNG xuong toi 20.6 (do that
    # 60 cap van ban nguoi viet, raw rt_human.json) - khong co nguong an toan.
    if (
        roundtrip_applies(src)
        and len(split_sentences(src_text)) >= ROUNDTRIP_MIN_SENTENCES
        and score < ROUNDTRIP_MIN_CHRF
    ):
        bad.append(f"dịch ngược lệch nghĩa (chrF {score:.1f} < {ROUNDTRIP_MIN_CHRF:.0f})")
    pairs = _aligned(src_text, back_text)
    a = _lang_key(src)
    if a in _NEG_STRONG:
        for i, (s, b) in enumerate(pairs, 1):
            s_strong, s_weak = _neg(s, a)
            b_strong, _bw = _neg(b, a)
            if b_strong and not (s_strong or s_weak):
                bad.append(f"câu {i}: dịch ngược có ý phủ định/thiếu hụt mà bản gốc không có")
    return bad


# ------------------------------------------------------------------ CJK -> vi (fix45 final S1)
# Do that wintest syn_cjk_zh (M2M100 zh->vi, raw final/S1/probe/zh_before.log): ca
# 6 dong QUA cong cu nhung sai thuat ngu: 浆细胞 (tuong bao) -> "tế bào bột"/
# "tế bào bọ chét", 糖蛋白 (glycoprotein) -> "protein đường", 免疫球蛋白 ->
# "tế bào cầu miễn dịch"/"Protein miễn dịch", 二硫键 -> "dây đai lưu huỳnh",
# 特异性 (dac hieu) -> "đặc biệt", 示意图 (so do) -> "Biểu tượng", 分泌 (tiet)
# -> "phân tách", 重链 1 lan -> "chuỗi nặng" 2 lan, chen chu Anh "serum".
# Cong chu Latin (dich nguoc, nghia sai...) KHONG dung duoc cho nguon CJK (do
# that: chrF cua ban dung 20.6-55) -> kiem bang BANG THUAT NGU co dinh:
#  1) thuat ngu nguon co mat -> ban dich PHAI co 1 cach viet dung;
#  2) thuat ngu RIENG (khong chung chung) xuat hien trong ban dich NHIEU HON
#     ban goc -> dich lap/bia (vd "hai chuỗi nặng ... và hai chuỗi nặng");
#  3) chu Latin la (khong co trong ban goc / tu dien / ten thuoc) -> chen chu
#     tieng Anh chua dich ("Nồng độ serum immunoglobulin").
# Bang chi la LUOI CHAN loi da biet - KHONG chung minh ban dich dung: ban CJK ->
# vi offline van co the sai o tu ngoai bang (xem final/S1/REPORT_S1.md) - nen
# app luon bao "dịch offline — nên dịch lại online" cho moi doan nay.
# (khai niem, {ngon_ngu: [cach viet]}, rieng?) - rieng=True: ap kiem tra (2).
CJK_VI_TERMS = (
    ("immunoglobulin", {"zh": ["免疫球蛋白"], "ja": ["免疫グロブリン"], "ko": ["면역글로불린"],
                        "vi": ["immunoglobulin", "globulin miễn dịch"]}, True),
    ("antibody", {"zh": ["抗体", "抗體"], "ja": ["抗体"], "ko": ["항체"], "vi": ["kháng thể"]}, True),
    ("antigen", {"zh": ["抗原"], "ja": ["抗原"], "ko": ["항원"], "vi": ["kháng nguyên"]}, True),
    ("plasma cell", {"zh": ["浆细胞", "漿細胞"], "ja": ["形質細胞"], "ko": ["형질세포", "형질 세포"],
                     "vi": ["tương bào", "tế bào plasma"]}, True),
    ("glycoprotein", {"zh": ["糖蛋白"], "ja": ["糖タンパク質", "糖蛋白"], "ko": ["당단백질", "당단백"],
                      "vi": ["glycoprotein", "glycoprotéin"]}, True),
    ("heavy chain", {"zh": ["重链", "重鏈"], "ja": ["重鎖"], "ko": ["중쇄"], "vi": ["chuỗi nặng"]}, True),
    ("light chain", {"zh": ["轻链", "輕鏈"], "ja": ["軽鎖"], "ko": ["경쇄"], "vi": ["chuỗi nhẹ"]}, True),
    ("disulfide bond", {"zh": ["二硫键", "二硫鍵"], "ja": ["ジスルフィド結合"], "ko": ["이황화 결합", "이황화결합"],
                        "vi": ["disulfide", "disulfua", "disulfid", "đisunfua", "disunfua"]}, True),
    ("variable region", {"zh": ["可变区", "可變區"], "ja": ["可変領域", "可変部"], "ko": ["가변 영역", "가변영역", "가변부"],
                         "vi": ["vùng biến đổi", "vùng thay đổi", "vùng biến thiên", "vùng khả biến"]}, True),
    ("constant region", {"zh": ["恒定区", "恆定區"], "ja": ["定常領域", "定常部"], "ko": ["불변 영역", "불변영역", "불변부"],
                         "vi": ["vùng hằng định", "vùng cố định", "vùng không đổi", "vùng ổn định"]}, True),
    ("effector function", {"zh": ["效应功能", "效應功能"], "ja": ["エフェクター機能"], "ko": ["효과기 기능", "이펙터 기능"],
                           "vi": ["chức năng hiệu ứng", "chức năng tác động", "chức năng effector",
                                  "chức năng hiệu quả"]}, True),
    ("specific", {"zh": ["特异性", "特異性"], "ja": ["特異的", "特異性"], "ko": ["특이적", "특이성"],
                  "vi": ["đặc hiệu"]}, True),
    ("vaccination", {"zh": ["疫苗接种", "疫苗接種"], "ja": ["ワクチン接種", "予防接種"], "ko": ["예방접종", "백신 접종"],
                     "vi": ["tiêm chủng", "tiêm vắc-xin", "tiêm vắc xin", "tiêm vaccine", "chủng ngừa",
                            "tiêm phòng"]}, False),
    ("vaccine", {"zh": ["疫苗"], "ja": ["ワクチン"], "ko": ["백신"],
                 "vi": ["vắc-xin", "vắc xin", "vaccine", "vacxin"]}, False),
    ("pneumonia", {"zh": ["肺炎"], "ja": ["肺炎"], "ko": ["폐렴"], "vi": ["viêm phổi"]}, True),
    ("serum", {"zh": ["血清"], "ja": ["血清"], "ko": ["혈청"], "vi": ["huyết thanh"]}, True),
    ("replacement therapy", {"zh": ["替代治疗", "替代療法", "替代疗法"], "ja": ["補充療法"], "ko": ["대체 요법", "대체요법"],
                             "vi": ["điều trị thay thế", "liệu pháp thay thế"]}, True),
    ("secrete", {"zh": ["分泌"], "ja": ["分泌"], "ko": ["분비"], "vi": ["tiết", "bài tiết", "chế tiết"]}, False),
    ("schematic", {"zh": ["示意图", "示意圖"], "ja": ["模式図"], "ko": ["모식도"],
                   "vi": ["sơ đồ", "minh họa", "minh hoạ", "giản đồ"]}, True),
    ("patient", {"zh": ["患者", "病人"], "ja": ["患者"], "ko": ["환자"], "vi": ["bệnh nhân", "người bệnh"]}, False),
    ("lymphocyte", {"zh": ["淋巴细胞", "淋巴細胞"], "ja": ["リンパ球"], "ko": ["림프구"],
                    "vi": ["lympho", "limpho"]}, True),
    ("red blood cell", {"zh": ["红细胞", "紅細胞"], "ja": ["赤血球"], "ko": ["적혈구"], "vi": ["hồng cầu"]}, True),
    ("white blood cell", {"zh": ["白细胞", "白細胞"], "ja": ["白血球"], "ko": ["백혈구"], "vi": ["bạch cầu"]}, True),
    ("platelet", {"zh": ["血小板"], "ja": ["血小板"], "ko": ["혈소판"], "vi": ["tiểu cầu"]}, True),
    ("neutrophil", {"zh": ["中性粒细胞", "中性粒細胞"], "ja": ["好中球"], "ko": ["호중구"],
                    "vi": ["bạch cầu trung tính", "neutrophil"]}, True),
    ("macrophage", {"zh": ["巨噬细胞", "巨噬細胞"], "ja": ["マクロファージ"], "ko": ["대식세포"],
                    "vi": ["đại thực bào"]}, True),
    ("complement", {"zh": ["补体", "補體"], "ja": ["補体"], "ko": ["보체"], "vi": ["bổ thể"]}, True),
    ("immunodeficiency", {"zh": ["免疫缺陷"], "ja": ["免疫不全"], "ko": ["면역결핍"],
                          "vi": ["suy giảm miễn dịch", "thiếu hụt miễn dịch"]}, True),
    ("antibiotic", {"zh": ["抗生素"], "ja": ["抗生物質"], "ko": ["항생제"], "vi": ["kháng sinh"]}, True),
    ("insulin", {"zh": ["胰岛素", "胰島素"], "ja": ["インスリン"], "ko": ["인슐린"], "vi": ["insulin"]}, True),
    ("blood glucose", {"zh": ["血糖"], "ja": ["血糖"], "ko": ["혈당"],
                       "vi": ["đường huyết", "glucose máu", "đường máu", "glucose huyết", "đường trong máu"]}, True),
    # (them SAU lan do held-out final/S1/probe/zh_heldout.jsonl #23: 心悸 -> "nhịp tim")
    ("palpitations", {"zh": ["心悸"], "ja": ["動悸"], "ko": ["심계항진", "두근거림"],
                      "vi": ["đánh trống ngực", "hồi hộp"]}, True),
    ("renal function", {"zh": ["肾功能", "腎功能"], "ja": ["腎機能"], "ko": ["신기능", "신장 기능"],
                        "vi": ["chức năng thận"]}, True),
    ("liver function", {"zh": ["肝功能"], "ja": ["肝機能"], "ko": ["간기능", "간 기능"], "vi": ["chức năng gan"]}, True),
    ("echocardiography", {"zh": ["超声心动图", "超聲心動圖"], "ja": ["心エコー", "心臓超音波"], "ko": ["심초음파"],
                          "vi": ["siêu âm tim"]}, True),
    ("ejection fraction", {"zh": ["射血分数", "射血分數"], "ja": ["駆出率"], "ko": ["박출률", "구혈률"],
                           "vi": ["phân suất tống máu"]}, True),
    ("dyspnea", {"zh": ["呼吸困难", "呼吸困難"], "ja": ["呼吸困難"], "ko": ["호흡곤란", "호흡 곤란"], "vi": ["khó thở"]}, True),
    ("edema", {"zh": ["水肿", "水腫"], "ja": ["浮腫", "むくみ"], "ko": ["부종"], "vi": ["phù"]}, True),
    ("myocardial infarction", {"zh": ["心肌梗死", "心肌梗塞"], "ja": ["心筋梗塞"], "ko": ["심근경색"],
                               "vi": ["nhồi máu cơ tim"]}, True),
    ("bacteria", {"zh": ["细菌", "細菌"], "ja": ["細菌"], "ko": ["세균"], "vi": ["vi khuẩn"]}, True),
    ("virus", {"zh": ["病毒"], "ja": ["ウイルス"], "ko": ["바이러스"], "vi": ["virus", "vi rút", "vi-rút"]}, True),
    ("allergy", {"zh": ["过敏", "過敏"], "ja": ["アレルギー"], "ko": ["알레르기"], "vi": ["dị ứng"]}, True),
    ("asthma", {"zh": ["哮喘"], "ja": ["喘息"], "ko": ["천식"], "vi": ["hen"]}, True),
    ("adverse reaction", {"zh": ["不良反应", "不良反應"], "ja": ["副作用", "有害事象"], "ko": ["부작용", "이상반응"],
                          "vi": ["tác dụng phụ", "phản ứng có hại", "phản ứng bất lợi", "tác dụng không mong muốn"]}, True),
    ("fever", {"zh": ["发热", "發熱", "发烧", "發燒"], "ja": ["発熱"], "ko": ["발열"], "vi": ["sốt"]}, True),
    ("molecule", {"zh": ["分子"], "ja": ["分子"], "ko": ["분자"], "vi": ["phân tử"]}, False),
    ("protein", {"zh": ["蛋白质", "蛋白質", "蛋白"], "ja": ["タンパク質", "蛋白質"], "ko": ["단백질"],
                 "vi": ["protein", "đạm"]}, False),
    ("cell", {"zh": ["细胞", "細胞"], "ja": ["細胞"], "ko": ["세포"], "vi": ["tế bào"]}, False),
    ("immune", {"zh": ["免疫"], "ja": ["免疫"], "ko": ["면역"], "vi": ["miễn dịch"]}, False),
    ("diagnosis", {"zh": ["诊断", "診斷"], "ja": ["診断"], "ko": ["진단"], "vi": ["chẩn đoán"]}, False),
)  # fmt: skip


def _cjk_strip_longer(text_low, lang, concept, form, table):
    """Bo cac cach viet DAI HON cua khai niem KHAC chua form nay (免疫 trong
    免疫球蛋白, "tế bào" trong "tế bào lympho")."""
    for c2, f2, _r in table:
        if c2 == concept:
            continue
        for g in f2.get(lang, []):
            g = g.lower()
            if len(g) > len(form) and form in g:
                text_low = text_low.replace(g, " ")
    return text_low


def _form_count(text_low, form):
    if re.search(f"[{_CJK_ALL}]", form):
        return text_low.count(form)
    return len(re.findall(r"(?<![^\W\d_])" + re.escape(form) + r"(?![^\W\d_])", text_low))


def _cjk_concept_counts(text_low, lang, table):
    out = {}
    for concept, forms, _r in table:
        n = 0
        for f in forms.get(lang, []):
            f = f.lower()
            n += _form_count(_cjk_strip_longer(text_low, lang, concept, f, table), f)
        out[concept] = n
    return out


# fix45 final S4 (G3 BLOCKER-1, do that S2b out_final syn_twocol/syn_figure/syn_table:
# VinAI/M2M en->vi in "chuỗi ánh sáng" (light chain), "liên kết di tích" (disulfide),
# "khu vực liên tục" (constant region), "kích hoạt bổ sung" (complement), "ràng buộc
# với thụ thể Fc" (binding), "phân tử miễn dịch" (immunoglobulin mat globulin),
# "phân biệt thành" (differentiate into), "kháng thể cụ thể" (specific antibody),
# "thay thế liệu pháp" - validate() cho qua het vi cong thuat ngu chi chay cho
# ja/zh/ko). Nguon TIENG ANH: chi nhan CUM CHUYEN MON khong mo ho (complement
# activation chu khong phai "complement" dong tu; differentiate INTO; specific
# ANTIBODY) -> (a) ban dich PHAI co dang vi dung (CJK_VI_TERMS / vi rieng);
# (b) ban dich KHONG duoc co nghia sai da biet (tru khi ban goc co tu bien minh).
# Khong dat -> giu ban goc, cho Google (dem chua dich).
_EN_CPLX = (r"\bcomplement(?:-mediated)?\s+(?:activation|system|cascade|fixation|proteins?|components?|levels?"
            r"|deficienc\w*|receptors?|factors?|C\d\w*|consumption|pathways?)\b"
            r"|\b(?:classical|alternative|lectin)\s+(?:complement\s+)?pathways?\b"
            r"|\bactivat\w*\s+(?:of\s+)?(?:the\s+)?complement\b|\bcomplement\s+(?:is|are|was)\s+activat")
EN_VI_TERMS = (
    # (khai_niem, regex nguon EN, dang vi DUNG, [(regex vi SAI, regex nguon bien minh | None)])
    ("immunoglobulin", r"\bimmunoglobulins?\b", ["immunoglobulin", "globulin miễn dịch", "ig"], []),
    ("light chain", r"\blight\s+chains?\b", ["chuỗi nhẹ"], [(r"chuỗi ánh sáng|ánh sáng", r"\b(?:lights?|bright|illuminat|lamp|optic)\b(?!\s+chain)")]),
    ("heavy chain", r"\bheavy\s+chains?\b", ["chuỗi nặng"], []),
    ("disulfide", r"\bdisul(?:f|ph)ides?\b", ["disulfide", "disulfua", "disulfid", "đisunfua", "disunfua", "disulphide",
                                                 "disulfit"], [(r"di tích", r"\b(?:relic|ruin|heritage|vestige|remains)\b")]),
    ("variable region", r"\bvariable\s+(?:regions?|domains?)\b",
     ["vùng biến đổi", "vùng thay đổi", "vùng biến thiên", "vùng khả biến", "vùng biến", "vùng v"], []),
    ("constant region", r"\bconstant\s+(?:regions?|domains?)\b",
     ["vùng hằng định", "vùng cố định", "vùng không đổi", "vùng ổn định", "vùng hằng", "vùng c"],
     [(r"khu vực liên tục|vùng liên tục", None)]),
    ("complement", _EN_CPLX, ["bổ thể"], [(r"bổ sung", r"\b(?:supplement\w*|add(?:ed|ing|ition\w*|s)?|complementary|extra|plus)\b")]),
    ("binding", r"\bbind(?:s|ing)?\s+(?:to|of)\b|\bbinding\s+(?:sites?|proteins?|affinity|domains?|pockets?)\b",
     ["gắn", "liên kết", "kết hợp", "bám", "kết nối", "bắt cặp", "gắn kết"],
     [(r"ràng buộc", r"\b(?:contract|legal|obligat|constrain|agreement|law|binding\s+(?:on|upon))\w*")]),
    ("differentiate into", r"\bdifferentiat(?:e|es|ed|ing|ion)\s+into\b", ["biệt hóa", "biệt hoá"], [(r"phân biệt", None)]),
    ("specific antibody", r"\bspecific\s+(?:antibod(?:y|ies)|ig[aegmd]\b|immune\s+responses?|t[- ]cells?)",
     ["đặc hiệu"], [(r"cụ thể", None)]),
    ("replacement therapy", r"\breplacement\s+(?:therapy|treatment)\b", ["điều trị thay thế", "liệu pháp thay thế"],
     [(r"thay thế liệu pháp|thay thế điều trị", None)]),
    ("antibody", r"\bantibod(?:y|ies)\b", ["kháng thể"], []),
    ("antigen", r"\bantigens?\b", ["kháng nguyên"], []),
    ("macrophage", r"\bmacrophages?\b", ["đại thực bào"], []),
    ("neutrophil", r"\bneutrophils?\b", ["bạch cầu trung tính", "neutrophil", "bạch cầu đa nhân trung tính"], []),
    ("platelet", r"\bplatelets?\b", ["tiểu cầu"], []),
    ("ejection fraction", r"\bejection\s+fractions?\b", ["phân suất tống máu"], []),
    ("myocardial infarction", r"\bmyocardial\s+infarctions?\b", ["nhồi máu cơ tim"], []),
    ("Fc receptor", r"\bFc\s*(?:gamma\s*|γ\s*)?receptors?\b", ["thụ thể fc", "receptor fc", "fc receptor",
                                                                  "thụ thể fcγ", "thụ thể fcgamma"], []),
)  # fmt: skip
_EN_VI_RX = [(c, re.compile(rx, re.IGNORECASE), vi, [(re.compile(w), re.compile(j, re.IGNORECASE) if j else None)
                                                      for w, j in wrong])
             for c, rx, vi, wrong in EN_VI_TERMS]


def en_vi_term_problems(src_text, out_text, src="en", dst="vi"):
    """fix45 final S4: cong thuat ngu y khoa en->vi (xem EN_VI_TERMS). Tra list loi."""
    if _lang_key(src) != "en" or _lang_key(dst) != "vi":
        return []
    s = _nfkc(src_text or "")
    o_low = _nfkc(out_text or "").lower()
    miss, wrong = [], []
    for concept, rx, vi, bads in _EN_VI_RX:
        if not rx.search(s):
            continue
        if not any(_form_count(o_low, f.lower()) for f in vi):
            miss.append(f"{concept} → {vi[0]}")
        for w_rx, just in bads:
            m = w_rx.search(o_low)
            if m and not w_rx.search(s.lower()) and not (just and just.search(s)):
                wrong.append(f"'{m.group(0)}' ({concept})")
    probs = []
    if miss:
        probs.append("sai/mất thuật ngữ y khoa (Anh → Việt): " + "; ".join(miss[:5]))
    if wrong:
        probs.append("nghĩa sai thuật ngữ (Anh → Việt): " + ", ".join(dict.fromkeys(wrong)))
    return probs


def cjk_vi_problems(src_text, out_text, src, dst):
    """Cong rieng cho ban dich OFFLINE Nhat/Trung/Han -> Viet (xem CJK_VI_TERMS).
    fix45 final S4: nguon tieng Anh -> en_vi_term_problems (bang EN_VI_TERMS)."""
    a, b = _lang_key(src), _lang_key(dst)
    if a == "en" and b == "vi":
        return en_vi_term_problems(src_text, out_text, src, dst)
    if a not in ("ja", "zh", "ko") or b != "vi":
        return []
    s_low, o_low = _nfkc(src_text or "").lower(), _nfkc(out_text or "").lower()
    sc = _cjk_concept_counts(s_low, a, CJK_VI_TERMS)
    oc = _cjk_concept_counts(o_low, "vi", CJK_VI_TERMS)
    probs = []
    # Chi thuat ngu RIENG (rieng=True) bat buoc phai co; tu chung (患者 -> "bệnh
    # nhân"/"phụ nữ 58 tuổi", 分子, 细胞...) co nhieu cach dich dung - chi dung
    # de bo cum dai (do that heavy corpus #28 ko->vi: ban DUNG bi chan oan).
    miss = [f"{c} → {forms['vi'][0]}" for c, forms, rare in CJK_VI_TERMS if rare and sc[c] and not oc[c]]
    if miss:
        probs.append("sai/mất thuật ngữ (Nhật/Trung/Hàn → Việt): " + "; ".join(miss[:5]))
    extra = [f"{forms['vi'][0]} ×{oc[c]} (gốc ×{sc[c]})" for c, forms, rare in CJK_VI_TERMS
             if rare and oc[c] > sc[c]]
    if extra:
        probs.append("thuật ngữ thừa/lặp so với bản gốc: " + "; ".join(extra[:4]))
    # 3) chu Latin la chen vao ban Viet
    try:
        from .medical import _is_drug
    except Exception:  # pragma: no cover

        def _is_drug(w):
            return False

    keep = _keep_words("vi", None)
    for _c, forms, _r in CJK_VI_TERMS:
        for f in forms["vi"]:
            keep.update(x.lower() for x in _WORD_RE.findall(f))
    src_latin = {w.lower() for w in re.findall(r"[A-Za-z]+", _nfkc(src_text or ""))}
    stray = []
    for w in re.findall(r"(?<![^\W\d_])[A-Za-z]{3,}(?![^\W\d_])", _SLOT_TOKEN_RE.sub(" ", _nfkc(out_text or ""))):
        lw = w.lower()
        if lw in src_latin or lw in keep or _is_drug(w) or _is_vi_syllable(lw):
            continue
        if sum(c.isupper() for c in w) >= 2:
            continue  # viet tat (DNA, HbA1c)
        stray.append(w)
    if stray:
        probs.append("còn chữ Latin/tiếng Anh lạ (bản gốc không có): " + ", ".join(list(dict.fromkeys(stray))[:6]))
    return probs


# ------------------------------------------------------------------ so mu (fix45 final S1)
# Do that (final/S1/probe/zh_heldout.jsonl #14, M2M100 zh->vi): "20×10⁹/L" ->
# "20 x 109/L" QUA cong - NFKC bien "⁹" thanh "9" nen ban goc va ban dich deu la
# "109" (sai 10 trieu lan). So mu phai doc TRUOC NFKC: co so + chu so mu (⁰-⁹,
# ⁻) hoac "^"/"E" -> (co so, so mu); ban dich phai giu dung tung cap.
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_EXP_RE = re.compile(r"(\d+)\s*(?:([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|\^\s*([-+]?\d+)|\*\*\s*([-+]?\d+))")
_EXP_WORD_RE = re.compile(r"(\d+)\s*(?:mũ|lũy thừa|luỹ thừa|to the power of|puissance)\s*([-+]?\d+)", re.IGNORECASE)


def exponents(text):
    out = []
    t = text or ""
    for m in _EXP_RE.finditer(t):
        e = m.group(2).translate(_SUP) if m.group(2) else (m.group(3) or m.group(4))
        out.append((m.group(1), e.lstrip("+")))
    for m in _EXP_WORD_RE.finditer(t):
        out.append((m.group(1), m.group(2).lstrip("+")))
    return out


def exponent_problems(src_text, out_text):
    se, oe = exponents(src_text), exponents(out_text)
    miss = list(oe)
    bad = []
    for x in se:
        if x in miss:
            miss.remove(x)
        else:
            bad.append(f"{x[0]}^{x[1]}")
    return bad


# V168-NEXT-7 (d, G2 p6 that: Lens doc DUNG 'neuramini-dase', app gui NGUYEN 'neuramini-dase' (ban ghi request
# runG2r_io.jsonl), Google tra 'neuramin-dase.' = MAT CHU 'i' khong ai bao): tu GIU NGUYEN (Latin, >= 6 ky tu, khong
# dau tieng Viet) cua ban goc ma ban dich KHONG co nguyen tu nhung co 1 tu NGAN HON 1-2 chu, la day con cua tu goc,
# cung 3 chu dau -> may dich lam rung chu. Chi PHAT HIEN (to vang), khong sua chu.
_COPY_TOK = re.compile(r"^[A-Za-z][A-Za-z0-9-]{5,}$")
_COPY_STRIP = "\"'“”‘’()[]{}.,;:!?…·*•"


def _subseq(short, long_):
    it = iter(long_)
    return all(ch in it for ch in short)


_VI_MARK_RE = re.compile(r"[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.IGNORECASE)


def copy_damage(src_text, out_text):
    """[(tu_goc, tu_trong_ban_dich)] cho tu giu nguyen bi mat 1-2 ky tu. Khong co -> []."""
    try:
        st = [w.strip(_COPY_STRIP) for w in str(src_text or "").split()]
        ot = [w.strip(_COPY_STRIP) for w in str(out_text or "").split()]
        oset = {w.casefold() for w in ot if w}
        # V168-NEXT-8b (rx8n10c G5 p2 that: vi->en, nguon OCR 'late-oncet' -> Google 'late-once', truoc B2 to vang, sau B2
        # mat vang): ban dich KHONG phai tieng Viet (vd vi->en) -> tu tieng Anh giu nguyen phai CHEP NGUYEN; chi bo qua
        # so nhieu (-s/-es) va bo gach noi. Phien am cat duoi (enzyme -> enzym, monomer -> monome) chi xay ra khi dich SANG
        # tieng Viet.
        _out_vi = bool(_VI_MARK_RE.search(str(out_text or "")))
        out = []
        for s in st:
            if not _COPY_TOK.match(s) or s.casefold() in oset:
                continue
            sf = s.casefold()
            for t in ot:
                tf = t.casefold()
                if (sf.replace("-", "") == tf.replace("-", "")
                        or (sf.startswith(tf) and (_out_vi or sf[len(tf):] in ("s", "es", "-")))):
                    # V168-NEXT-8 B2: chi cat DUOI tu = phien am / so it (enzyme -> enzym, glycoproteins -> glycoprotein,
                    # bacteria -> bacteri) hoac chi bo gach noi -> KHONG phai mat chu. Mat chu GIUA tu moi to vang.
                    continue
                if (5 <= len(tf) < len(sf) and len(sf) - len(tf) <= 2 and tf[:3] == sf[:3] and _subseq(tf, sf)
                        and (s, t) not in out):
                    out.append((s, t))
        return out
    except Exception:  # noqa: BLE001
        return []
