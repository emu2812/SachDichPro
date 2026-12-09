"""Kiem tra chat luong dich - doc ky tung chi tiet nho nhat.

Kiem tra sau moi doan dich:
  - So / don vi co bi doi GIA TRI khong (0.62 -> 0,62 tieng Viet la dung;
    0.62 -> 6,2 hay 1.500 -> 1,500 la sai - realfix G)
  - Doan dich co bi bo trong / giong het ban goc khong
  - Dau ngoac, dau trich dan co can bang khong
  - Placeholder bao ve co con sot khong
  - Tu lap, khoang trang thua, thieu khoang trang sau dau cau
Bao cao tong ket cho ca cuon sach: do tin cay OCR, trang yeu,
doan chua dich, ti le bao phu.
"""

import re
import unicodedata
from collections import Counter

from .error_codes import FAILURE_REASONS
from .medical import SLOT_PREFIXES
from .warn_i18n import render, wmsg

# Bat placeholder chua khoi phuc, ke ca bi may dich lam lech
# ('__SD 3__', '__sd3__', '__SD1' mat '__' cuoi, '__SD' mat so).
# Khop moi tien to trong SLOT_PREFIXES (C-2: doan chua literal
# '__SD<n>__' se dung tien to khac nhu '__SX').
_SLOT_ALT = "|".join(p[2:] for p in SLOT_PREFIXES)
SLOT_RE = re.compile(r"__(?:" + _SLOT_ALT + r")\s*(?:\d+\s*__?|__)?", re.IGNORECASE)

# ------------------------------------------------------------------ ky tu dieu khien (A-18)
# Ky tu dieu khien trong ban dich lam hong file EPUB/PDF (loi that:
# EPUB chet vi control char trong XML). Giu \t \n \r; loai \x00-\x1f,
# DEL, C1, zero-width space, ky tu dieu khien bidi, BOM. CO TINH
# GIU \u200c (ZWNJ) va \u200d (ZWJ): 2 ky tu nay co nghia trong
# tieng Ba Tu/An Do va emoji ghep - xoa se lam hong chu.
CONTROL_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\ufeff]"
)


def find_control_chars(text):
    """Tra ve [(vi_tri, ky_tu)] cac ky tu dieu khien trong text."""
    return [(i, ch) for i, ch in enumerate(text or "") if CONTROL_CHARS_RE.match(ch)]


def strip_control_chars(text):
    """Loai ky tu dieu khien khoi text (giu \t \n \r, ZWNJ, ZWJ)."""
    return CONTROL_CHARS_RE.sub("", text or "")


# ------------------------------------------------------------------ mojibake (A-18)
# Chuoi dac trung cua UTF-8 bi doc nham thanh cp1252 (vd: dau gach ngang
# "–" (E2 80 93) bi doc thanh "â€“"). Phat hien bang mau dac trung +
# xac nhan bang vong lap ma hoa lai cp1252 -> giai UTF-8.
# Chu y tranh bao sai tieng Viet dung: "Â" trong "PHÂN"/"Âm" va "Ã"
# dung mot minh la chu Viet hop le - chi bao khi "Â"/"Ã" dung truoc
# ky tu khong bao gio xuat hien trong tieng Viet (© ® © é è...).
_MOJIBAKE_RES = [
    re.compile(r"â€."),  # â€" â€" â€™ â€œ â€˜ â€¢ â€¦
    re.compile(r"ã€."),  # CJK: ã€‚ ã€« ...
    re.compile(r"Â[©®°±²³´µ¶·¸¹º»¼½¾¿¡¢£¤¥¦§¨©ª«¬­®¯]"),
    re.compile(r"Ã[©ª«¬­®¯°±²³´µ¶·¸¹º»¼½¾¿¡¢£¤¥¦§¨©ª«¬­®¯àáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ]"),
    re.compile(r"â[‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ]"),
]


def _roundtrip_fix(snippet):
    """Doan ky tu goc: ma hoa lai cp1252 roi giai UTF-8.
    Tra ve chuoi da sua, hoac None neu khong giai duoc."""
    try:
        fixed = snippet.encode("cp1252").decode("utf-8")
    except (UnicodeError, ValueError):
        return None
    if fixed == snippet:
        return None
    return fixed


def find_mojibake(text):
    """Tra ve [{start, end, snippet, fixed}] cac doan nghi mojibake.
    'fixed' la ky tu goc doan duoc (co the None). CHI PHAT HIEN -
    khong tu y sua (doan nghi thi danh dau warning, giu nguyen goc)."""
    hits = []
    for pat in _MOJIBAKE_RES:
        for m in pat.finditer(text or ""):
            hits.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "snippet": m.group(0),
                    "fixed": _roundtrip_fix(m.group(0)),
                }
            )
    # Bo trung lap (2 mau an cung cho)
    hits.sort(key=lambda h: (h["start"], h["end"]))
    deduped = []
    for h in hits:
        if any(h["start"] >= d["start"] and h["end"] <= d["end"] for d in deduped):
            continue
        deduped.append(h)
    return deduped


def detect_mojibake(text):
    """True neu text co doan nghi mojibake."""
    return bool(find_mojibake(text))


# ------------------------------------------------------------------ phan loai ly do doan chua dich (A-07)
# Anh xa canh bao text sang (ly do, ma loi) theo bang co dinh 11 ly do.
# Canh bao khong phai loi doan chua dich (ngoac, tu lap, khoang trang)
# -> (None, None).
_WARNING_REASONS = [
    ("Còn sót ký tự giữ chỗ", "placeholder_hong"),
    ("Thiếu số trong bản dịch", "mat_so_tren_file"),
    ("Số có thể bị đổi giá trị", "mat_so_tren_file"),
    ("Đoạn dịch bị trống", "rong"),
    ("Đoạn dịch giống hệt bản gốc", "loi_dich"),
    ("Bản dịch quá ngắn", "loi_dich"),
    ("Nghi ngờ chữ trong bản dịch bị lỗi mã", "loi_dich"),
    # Fallback cho project .sach cu luu warning dang khong dau (v1.6.5
    # tro ve truoc): van phan loai duoc khi mo lai project cu.
    ("Con sot placeholder", "placeholder_hong"),
    ("Thieu so trong ban dich", "mat_so_tren_file"),
    ("Doan dich bi trong", "rong"),
    ("Doan dich giong het ban goc", "loi_dich"),
    ("Ban dich qua ngan", "loi_dich"),
    ("Nghi mojibake", "loi_dich"),
    # fix44: loi dich ca trang (provider/offline deu that bai) - truoc day
    # khong co tien to nay nen bao cao thieu han muc 'Ly do doan chua dich'.
    ("Lỗi dịch:", "loi_dich"),
    ("Translation error:", "loi_dich"),
    ("Erreur de traduction", "loi_dich"),
]


def classify_warning(warning):
    """Anh xa 1 canh bao text sang (ly do, ma loi)."""
    for prefix, reason in _WARNING_REASONS:
        if warning.startswith(prefix):
            return reason, FAILURE_REASONS[reason]
    return None, None


NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
# FIX-F9: token placeholder __SD<n>__ / __SDF<n>__ (va cac tien to du phong
# __SX/__SY/__SZ/__SQ/__SW/__SV/__SU, xem medical.SLOT_PREFIXES) - chu so
# trong token la chi so key, khong phai so that; khong duoc dem khi so sanh so.
_SLOT_NUM_RE = re.compile(r"__(?:SDF|SD|SX|SY|SZ|SQ|SW|SV|SU)\s*\d+\s*__", re.IGNORECASE)
BRACKETS = [("(", ")"), ("[", "]"), ("{", "}"), ("“", "”"), ('"', '"'), ("'", "'")]
URL_RE = re.compile(r"https?://\S+|www\.\S+")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# Ten file ('report.pdf', 'a@b.com'): dau cham trong ten file/email
# khong phai dau cau thieu khoang trang (m-8).
FILENAME_RE = re.compile(
    r"\w+\.(?:pdf|docx?|xlsx?|pptx?|txt|epub|png|jpg|jpeg|com|net|org|vn|edu)\b"
)
ABBR_DOTS_RE = re.compile(r"(?:[A-Z]\.){2,}")
# Tu lap HOP LE trong tieng Anh ('that that', 'had had', 'so so'):
# chi bao khi tu lap khong nam trong danh sach nay (m-8).
_LEGIT_DOUBLES = {
    "that",
    "had",
    "has",
    "is",
    "was",
    "were",
    "been",
    "will",
    "would",
    "can",
    "could",
    "may",
    "might",
    "must",
    "shall",
    "should",
    "do",
    "did",
    "does",
    "have",
    "so",
    "no",
    "ha",
    "yeah",
}


def _norm_num(n):
    """Chuan hoa so de so sanh ban goc - ban dich.
    - Dau phan cach hang nghin duoc bo: '1,000' (Anh) va '1.000'
      (Viet) deu la mot nghin -> '1000', khong phai mat so.
    - So co ca hai dau ('1,000.50' / '1.000,50'): dau phan cach CUOI
      la thap phan, cac dau truoc la hang nghin -> '1000.50'.
    - Dau thap phan DON: xem compare_numbers (realfix G - so sanh theo
      GIA TRI va quy uoc ngon ngu; ham nay giu lai cho tuong thich)."""
    if "." in n and "," in n:
        if n.rfind(".") > n.rfind(","):
            return n.replace(",", "")
        return n.replace(".", "").replace(",", ".", 1)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", n):
        return n.replace(".", "").replace(",", "")
    return n


_MONTHS = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
           "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
           "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
           "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
           "décembre": 12, "decembre": 12}
_MONTH_YEAR_RE = re.compile(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r"),?\s+((?:19|20)\d{2})\b",
                            re.IGNORECASE)


_FRAC_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4}
_FRAC_DEN = {"half": 2, "halves": 2, "third": 3, "thirds": 3, "quarter": 4, "quarters": 4,
             "fourth": 4, "fourths": 4, "fifth": 5, "fifths": 5}
_WORD_FRAC_RE = re.compile(r"\b(an?|one|two|three|four)[\s\-\u2010\u2011\u2012\u2013]+(" + "|".join(_FRAC_DEN) + r")\b(?![\s\-\u2010\u2011]*(?:li(?:fe|ves)|times?)\b)",
                           re.IGNORECASE)


def _word_frac(m):
    n, d = _FRAC_NUM[m.group(1).lower()], _FRAC_DEN[m.group(2).lower()]
    if n >= d:
        return m.group(0)
    return f"{n / d:.4f}".rstrip("0").rstrip(".")


_VI_FRAC_W = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8,
              "chín": 9, "mười": 10}
_VI_FRAC_RE = re.compile(r"(?<![\w])(một|hai|ba|bốn|năm|[1-9])\s+phần\s+(hai|ba|tư|bốn|năm|sáu|bảy|tám|chín|mười|[2-9]|10)(?![\w])",
                         re.IGNORECASE)
_FR_FRAC_RE = re.compile(r"\b(un|deux|trois)\s+(tiers|quarts?)\b", re.IGNORECASE)


def _frac_str(n, d):
    if not d or n >= d:
        return None
    return f"{n / d:.4f}".rstrip("0").rstrip(".")


def _vi_frac(m):
    a, b = m.group(1).lower(), m.group(2).lower()
    n = int(a) if a.isdigit() else _VI_FRAC_W[a]
    d = int(b) if b.isdigit() else _VI_FRAC_W[b]
    return _frac_str(n, d) or m.group(0)


def _fr_frac(m):
    n = {"un": 1, "deux": 2, "trois": 3}[m.group(1).lower()]
    d = 3 if m.group(2).lower() == "tiers" else 4
    return _frac_str(n, d) or m.group(0)


_SUP_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SUP_AFTER_DIGIT_RE = re.compile(r"(\d)([⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)")
# G-5: so AM (dau tru dinh lien chu so, dung sau khoang trang / dau dong / ( = : ;) - "−2.5 °C", "-20 °C". Khong
# tinh khoang "2-5", "0,7-1,2" (truoc dau la chu so) hay gach dau dong "- 5 mg" (co khoang trang sau dau).
_NEG_NUM_RE = re.compile(r"(?:(?<=[\s(=:;\[])|^)[\u2212\-\u2012\u2013](\d+(?:[.,]\d+)?)(?![\d.,]*[\-\u2013]\d)")


def _neg_values(text, conv):
    out = Counter()
    for m in _NEG_NUM_RE.finditer(unicodedata.normalize("NFC", text or "")):
        out[_num_key(m.group(1), conv)] += 1
    return out


def _prep_num_text(text, words=True):
    """Chuan hoa text de trich so so sanh ban goc - ban dich.
    - Dau thap phan/hang nghin KHONG xu ly o day: so sanh GIA TRI theo
      quy uoc tung ngon ngu nam o _num_key / compare_numbers (realfix G).
    - Ghep khoang trang phan cach hang nghin kieu Phap ('1 000' ->
      '1000'): ban dich Phap hay viet cach, khong phai mat so.
    - So viet bang chu -> chu so ('hai vien' -> '2 vien', 'two
      tablets' -> '2 tablets'): may dich viet so bang chu la binh
      thuong, khong phai mat so (M-5).
    - Phan so '1/2' va chu 'nua'/'half'/'quarter'/'ruoi' -> so thap
      phan de so sanh cung nhau ('1/2 tablet' dich 'nua vien' la dung).
    """
    t = text
    # G-5 (gop y #2/#4, an toan lieu): so mu NGAY SAU chu so ("10⁹", "2⁵") -> "10^9" TRUOC NFKC. Truoc day NFKC bien
    # "10⁹" thanh "109" -> ban dich "109 cells/L" (gia tri doi 10^9 -> 109) duoc coi la KHOP, khong vang.
    t = _SUP_AFTER_DIGIT_RE.sub(lambda m: m.group(1) + "^" + m.group(2).translate(_SUP_DIGITS), t)
    # realfix G: chu/so TOAN KHO (ban tieng Nhat/Trung: "８．２％", "ＨｂＡ１ｃ")
    # -> dang thuong truoc khi so (NFKC), khong thi "８．２" tach thanh 2 so.
    t = unicodedata.normalize("NFKC", t)
    # FIX-F9 (F8 G1 p8, goc that cua doan Regulatory-T giu goc): placeholder
    # __SD<n>__ / __SDF<n>__ (pdf_translate chen vao text khoi truoc khi dich:
    # "CD4+" -> __SDF0__, "CD25+" -> __SDF1__) co chu so la CHI SO key, khong
    # phai so that. Dem so ma khong loai chung -> ban dich dung (CD4+, CD25+)
    # bi loai nham E-NUM-01 ("Thieu so: goc 0"), doan giu goc tieng Anh + vang.
    # Loai token nay truoc khi dem so (ca 2 phia; ban dich da khoi phuc gia tri
    # that nen so that van duoc dem binh thuong).
    t = _SLOT_NUM_RE.sub(" ", t)
    # 1. Ghep khoang trang hang nghin ('1 000', '12 345 678').
    # fix44: chi ghep khi day so DUNG RIENG (khong dinh chu dang truoc): "CD4
    # 500-1500" la ma CD4 + so 500, KHONG phai 4500 (do that: bang xet
    # nghiem bi loai nham E-NUM-01 -> ca trang rong).
    # realfix G: ca khoang trang hep / khong ngat (Phap viet "1\u202f000").
    t = re.sub(
        r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f\u2009]\d{3})+(?!\d)",
        lambda m: re.sub(r"[ \u00a0\u202f\u2009]", "", m.group(0)),
        t,
    )

    # FIXT-5 (real PC 2026-11-30, lich .xlsx cua user): "THÁNG 12/2026" -> Google
    # "DECEMBER 2026" la DUNG. Thang/nam 'm/yyyy' -> "m yyyy" (KHONG phai phan so
    # 12/2026), ten thang Anh/Phap DUNG TRUOC nam 4 chu so -> so thang (2 ben).
    t = re.sub(r"(?<![\d/.,])(0?[1-9]|1[0-2])/((?:19|20)\d{2})(?![\d/])",
               lambda m: f"{int(m.group(1))} {m.group(2)}", t)
    t = _MONTH_YEAR_RE.sub(lambda m: f"{_MONTHS[m.group(1).lower()]} {m.group(2)}", t)

    # FIXT-5 (real Google, Roitt p.545: "two‐thirds" -> "2/3" bi coi la lech so ->
    # cau giu goc + to vang nham): phan so viet bang chu (Anh) -> so thap phan, cung
    # dang voi 'a/b' ben duoi (2 ben).
    t = _WORD_FRAC_RE.sub(_word_frac, t)
    # FIXT-5 (A4 Roitt p.545 doc lai bang code moi: "over one‐third" -> Google
    # "hơn một phần ba" bi coi la lech so): phan so viet chu tieng Viet
    # "<a> phần <b>" va tieng Phap "un tiers / deux tiers / un quart / trois quarts".
    t = _VI_FRAC_RE.sub(_vi_frac, t)
    t = _FR_FRAC_RE.sub(_fr_frac, t)

    # 2. Phan so 'a/b' -> so thap phan (lam tron 4 chu so).
    def _frac(m):
        try:
            from fractions import Fraction

            f = Fraction(int(m.group(1)), int(m.group(2)))
            return f"{f.numerator / f.denominator:.4f}".rstrip("0").rstrip(".")
        except Exception:
            return m.group(0)

    t = re.sub(r"(\d+)/(\d+)", _frac, t)
    if not words:
        # FIXEYE-5 (nhom 1): che do "chi chu so" - so viet bang CHU cua ban goc khong
        # duoc dem (xem number_words_only).
        return t
    # 3. 'mot nua' = 1/2 (lam TRUOC khi doi chu so, keo 'mot' thanh '1').
    t = re.sub(r"\bmột\s+nửa\b|\bmot\s+nua\b", "0.5", t, flags=re.IGNORECASE)
    # 4. So viet bang chu -> chu so.
    t = _words_to_digits(t)
    # 5. Phan so viet bang chu ('nua', 'half', 'quarter', 'ruoi').
    t = re.sub(r"\bnửa\b|\bnua\b", "0.5", t, flags=re.IGNORECASE)
    # fix45 p3d (do that wintest syn_table: o bang "Half-life (days)" -> "Thời gian
    # bán hủy (ngày)" bi loai E-NUM-01 vi 'half' = 0.5): 'half-life' / 'half-lives'
    # / 'half-time' la THUAT NGU, khong phai so.
    t = re.sub(r"\bhalf\b(?![\s-]*(?:li(?:fe|ves)|times?)\b)", "0.5", t, flags=re.IGNORECASE)
    t = re.sub(r"\bquarter\b", "0.25", t, flags=re.IGNORECASE)
    t = re.sub(
        r"(\d+(?:[.,]\d+)?)\s*(?:rưỡi|ruoi)\b",
        lambda m: _add_half(m.group(1)),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"\brưỡi\b", "0.5", t, flags=re.IGNORECASE)
    return t


def _numbers(text):
    """Danh sach so (chuoi) sau chuan hoa - xem _prep_num_text."""
    return [m.group(0) for m in NUMBER_RE.finditer(_prep_num_text(text))]


def _add_half(num_str):
    """'2 ruoi' -> '2.5' (so + nua)."""
    try:
        return f"{float(num_str.replace(',', '.')) + 0.5:g}"
    except Exception:
        return num_str


# So viet bang chu (M-5): gioi han 0-999, khong 'nghin'/'thousand'
# (hiem trong lieu luong). 'mot'/'lam'/'tu' la bien the chi dung
# trong cum ('hai muoi mot', 'muoi lam'), khong dung doc lap.
_VI_UNITS = {
    "không": 0,
    "một": 1,
    "mot": 1,
    "hai": 2,
    "ba": 3,
    "bốn": 4,
    "bon": 4,
    "năm": 5,
    "nam": 5,
    "sáu": 6,
    "bảy": 7,
    "tám": 8,
    "tam": 8,
    "chín": 9,
    "chin": 9,
    "mốt": 1,
    "lăm": 5,
    "tư": 4,
}
_EN_UNITS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_EN_TEENS = {
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_EN_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_VI_NUM_WORDS = sorted(
    set(_VI_UNITS) | {"mười", "muoi", "mươi", "trăm", "tram", "linh", "lẻ", "le"},
    key=len,
    reverse=True,
)
_EN_NUM_WORDS = sorted(
    set(_EN_UNITS) | set(_EN_TEENS) | set(_EN_TENS) | {"hundred"},
    key=len,
    reverse=True,
)
_VI_RUN_RE = re.compile(
    r"\b(?:" + "|".join(_VI_NUM_WORDS) + r")(?:[\s-]+(?:" + "|".join(_VI_NUM_WORDS) + r"))*\b",
    re.IGNORECASE,
)
_EN_RUN_RE = re.compile(
    r"\b(?:" + "|".join(_EN_NUM_WORDS) + r")(?:[\s-]+(?:" + "|".join(_EN_NUM_WORDS) + r"))*\b",
    re.IGNORECASE,
)


_VI_DIACRITIC_RE = re.compile(r"[ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]")


def _vi_words_value(words):
    """Gia tri cua cum so tieng Viet (0-999): ['mot','tram','hai',
    'muoi','ba'] -> 123. Tra None neu cum khong co chu so nao
    (vd chi 'tram' dung mot minh) de giu nguyen text."""
    total = 0
    seen = False
    i = 0
    n = len(words)
    while i < n:
        w = words[i]
        if w in ("linh", "lẻ", "le"):
            i += 1
            continue
        if w in _VI_UNITS and i + 1 < n and words[i + 1] in ("trăm", "tram"):
            total += _VI_UNITS[w] * 100
            seen = True
            i += 2
            continue
        if w in _VI_UNITS and i + 1 < n and words[i + 1] in ("mươi", "muoi"):
            total += _VI_UNITS[w] * 10
            seen = True
            i += 2
            if i < n and words[i] in _VI_UNITS:
                total += _VI_UNITS[words[i]]
                i += 1
            continue
        if w in ("mười", "muoi"):
            total += 10
            seen = True
            i += 1
            if i < n and words[i] in _VI_UNITS:
                total += _VI_UNITS[words[i]]
                i += 1
            continue
        if w in _VI_UNITS:
            total += _VI_UNITS[w]
            seen = True
        i += 1
    return total if seen else None


def _en_words_value(words):
    """Gia tri cua cum so tieng Anh (0-999): ['one','hundred',
    'twenty','three'] -> 123. Tra None neu khong co chu so nao."""
    current = 0
    seen = False
    for w in words:
        if w in _EN_UNITS:
            current += _EN_UNITS[w]
            seen = True
        elif w in _EN_TEENS:
            current += _EN_TEENS[w]
            seen = True
        elif w in _EN_TENS:
            current += _EN_TENS[w]
            seen = True
        elif w == "hundred":
            current = (current if current else 1) * 100
            seen = True
    return current if seen else None


_WEEKDAYS = {"monday": "2", "tuesday": "3", "wednesday": "4", "thursday": "5", "friday": "6",
             "saturday": "7", "lundi": "2", "mardi": "3", "mercredi": "4", "jeudi": "5",
             "vendredi": "6", "samedi": "7"}
_WEEKDAY_RE = re.compile(r"\b(" + "|".join(_WEEKDAYS) + r")\b")


# MINORFIX-C A9: ngu canh 'năm' = nam (year) khi dung MOT MINH (xem _words_to_digits).
_VI_YEAR_PRE = frozenset("""mỗi moi hàng hang hằng các cac những nhung từng tung cả suốt suot quanh cuối cuoi
đầu dau giữa giua nhiều nhieu vài vai mấy nửa nua bao sang""".split())
_VI_YEAR_POST = frozenset("""nay ngoái ngoai trước truoc sau tới qua học hoc nhuận nhuan đó ấy này kia xưa xua
mới tài sinh gần dương duong âm am""".split())
# Sau 'năm' la don vi / danh tu dem -> 'năm' la so 5 (uu tien hon ngu canh nam).
_VI_COUNT_NOUNS = frozenset("""viên vien mg ml g kg mcg µg ug ui iu lít lit l cm mm m mmhg mmol % lần lan ngày ngay
giờ gio phút phut giây giay tuần tuan tháng thang tuổi tuoi người nguoi ca liều lieu giọt giot ống ong gói goi
đơn don bệnh benh loại loai bước buoc điểm diem nhóm nhom mũi mui đợt dot chu chiếc cái cai trẻ tre bé be
triệu nghìn ngàn trăm tram""".split())


def _words_to_digits(text):
    """Thay cum so viet bang chu (Viet/Anh, 0-999) bang chu so - chi
    phuc vu dem so trong check_numbers, khong sua text hien thi.
    'one hundred and twenty' -> 'one hundred twenty' truoc (tranh
    'and' noi hai so rieng biet thanh mot: 'two and three' phai la
    2, 3 chu khong phai 5)."""
    t = text.lower()
    # FIXT-5 (real PC 2026-11-30, lich lam viec .xlsx cua user): "Thứ 2" -> Google
    # "Monday" la DUNG (thu 2 = Monday) nhung truoc day bi coi la mat so 2 -> o giu
    # goc. Ten thu (Anh/Phap) = so thu kieu Viet (Mon=2 ... Sat=7) - ap ca 2 ben.
    t = _WEEKDAY_RE.sub(lambda m: _WEEKDAYS[m.group(1)], t)
    t = re.sub(r"\bhundred\s+and\s+", "hundred ", t)

    def _sub_vi(m):
        words = [w for w in re.split(r"[\s-]+", m.group(0)) if w]
        # 'nam' o cuoi cum thuong la 'nam' (year), khong phai so 5:
        # 'nam nam' = 5 nam, 'hai muoi nam' = 20 nam, 'mot tram nam'
        # = 100 nam. Chi giu khi truoc no la 'le'/'linh' ('mot tram
        # le nam' = 105 moi la so). Cum 1 chu 'nam' dung truoc nam
        # 4 chu so ('Nam 2024') cung la year, khong phai so 5.
        if len(words) > 1 and words[-1] in ("năm", "nam") and words[-2] not in ("lẻ", "le", "linh"):
            words = words[:-1]
        # FIXT-5 (real PC: "Ngày Văn hoá Việt Nam" bi doc thanh so 5 -> o giu goc):
        # 'nam' KHONG dau dung mot minh trong van ban tieng Viet CO DAU la "Nam"
        # (Viet Nam / mien Nam / nam gioi), khong phai so 5 ('năm' moi la so).
        if len(words) == 1 and words[0] == "nam" and _VI_DIACRITIC_RE.search(t):
            return m.group(0)
        # FIXT-5 (real PC, 15 cau de thi Word cua user giu goc): 'không' DUNG MOT
        # MINH la "khong/chua" (phu dinh - tu thuong gap nhat tieng Viet), khong
        # phai so 0 ("không đặc hiệu" -> "non-specific" la DUNG). Trong cum so
        # ("không phẩy năm", "một trăm không") van la 0.
        if len(words) == 1 and words[0] in ("không", "khong") and not re.match(
                r"\s*(?:phẩy|phay|chấm|cham|[.,]\s*\d)", t[m.end() : m.end() + 8]):
            return m.group(0)
        if len(words) == 1 and words[0] in ("năm", "nam"):
            after = t[m.end() : m.end() + 6]
            if re.match(r"\s*\d{4}\b", after):
                return m.group(0)
            # MINORFIX-C A9: 'năm' DUNG MOT MINH trong ngu canh "nam" (year) - "mỗi năm",
            # "hàng năm", "năm nay", "năm ngoái", "năm học" - KHONG phai so 5 (truoc day
            # -> bao lech so gia). Theo sau la don vi/danh tu dem ("năm viên", "năm mg",
            # "trong năm ngày") -> VAN la 5 (uu tien). Chi bo khi co tu ngu canh nam ro rang;
            # con lai giu 5 nhu cu (thieu -> bao lech, khong bao gio im lang).
            nxt = re.match(r"[\s-]*([^\W\d_]+|%)", t[m.end():])
            nxt = nxt.group(1) if nxt else ""
            if nxt not in _VI_COUNT_NOUNS:
                prv = re.search(r"([^\W\d_]+)[\s-]*$", t[:m.start()])
                prv = prv.group(1) if prv else ""
                if prv in _VI_YEAR_PRE or nxt in _VI_YEAR_POST:
                    return m.group(0)
        # 'ba' dung mot minh truoc tu than toc ('ba me', 'ba toi') la
        # 'ba' (cha), khong phai so 3.
        if len(words) == 1 and words[0] == "ba":
            after = t[m.end() : m.end() + 8]
            if re.match(r"\s*(mẹ|me|tôi|toi|con|em|anh|chị|chi|ông|ong|bà|ba|của|cua)\b", after):
                return m.group(0)
        v = _vi_words_value(words)
        return str(v) if v is not None else m.group(0)

    def _sub_en(m):
        words = [w for w in re.split(r"[\s-]+", m.group(0)) if w]
        v = _en_words_value(words)
        return str(v) if v is not None else m.group(0)

    t = _VI_RUN_RE.sub(_sub_vi, t)
    t = _EN_RUN_RE.sub(_sub_en, t)
    return t


# ------------------------------------------------------------------ realfix G (P-F3): so theo GIA TRI
# Truoc day check_numbers so CHUOI: "7.0" (Anh) dich thanh "7,0" (cach viet
# DUNG cua tieng Viet/Phap/Duc) bi coi la "thieu so" -> ban Google dung bi
# loai, doan roi xuong dich offline ma khong ai biet vi sao (do that F/
# decimal_comma_probe.log). Nay: 2 so BANG NHAU khi GIA TRI giong het theo
# quy uoc cua ngon ngu tung ben:
#   - Nhom "phay thap phan" (vi, fr, de, ...): ',' la thap phan, '.' / khoang
#     trang la hang nghin.  Nhom "cham thap phan" (en, zh, ja, ...): nguoc lai.
#   - "d,ddd" / "d.ddd" (1 dau + DUNG 3 chu so) la MO HO giua 2 quy uoc: dau
#     do la dau HANG NGHIN cua ngon ngu thi doc hang nghin; la dau THAP PHAN
#     cua ngon ngu thi MO HO -> chi chap nhan khi ban dich viet Y NGUYEN; viet
#     khac -> bao "so co the doi gia tri" (KHONG BAO GIO cho qua im lang).
#   - Ma dinh chu (ICD "I50.9", "HbA1c", "CD4") phai giu Y NGUYEN tung ky tu.
#   - Ngay/phien ban nhieu dau khong theo nhom 3 ("2.1.3", "25.11.2024") giu
#     Y NGUYEN.
# Khong biet ngon ngu -> doan quy uoc tu chu co dau trong text (tieng Viet/
# Phap/...: phay thap phan; ben kia khong dau: cham thap phan); van khong ro
# -> "d,ddd"/"d.ddd" doi dau = MO HO (bao, khong cho qua im lang).
_DEC_COMMA_LANGS = frozenset(
    "vi fr de es it pt nl ru uk pl cs sk sl hr sr bs ro bg tr id da no nb nn sv fi et lv lt "
    "hu el ca gl eu az kk uz be mk sq is af".split()
)
_DEC_DOT_LANGS = frozenset("en zh ja ko th hi he ms fil tl ar fa ur bn ta te my km lo".split())
_VI_LETTERS_RE = re.compile(
    r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE
)
_LATIN_ACCENT_RE = re.compile(r"[àáâäãåæçèéêëìíîïñòóôöõøœùúûüýÿß]", re.IGNORECASE)
NUM_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")


def num_convention(lang):
    """'comma' (dau phay thap phan), 'dot' (dau cham thap phan) hoac None."""
    code = re.split(r"[-_]", str(lang or "").strip().lower())[0]
    if code in _DEC_COMMA_LANGS:
        return "comma"
    if code in _DEC_DOT_LANGS:
        return "dot"
    return None


def _guess_convention(text, other=None):
    """Khong biet ngon ngu: chu tieng Viet / chu Latin co dau (Phap, Duc, Tay
    Ban Nha...) -> 'comma'; khong co dau ma ben kia la 'comma' -> 'dot' (gan
    nhu chac la tieng Anh); con lai None (-> so mo ho bi bao, xem _num_key)."""
    if _VI_LETTERS_RE.search(text or "") or _LATIN_ACCENT_RE.search(text or ""):
        return "comma"
    return "dot" if other == "comma" else None


def _num_tokens(text, words=True):
    """[(chuoi_so, la_ma)] - la_ma: so dinh ngay sau 1 chu cai (I50.9, CD4,
    HbA1c) -> phai giu y nguyen tung ky tu."""
    t = _prep_num_text(text or "", words)
    if words == "dst":
        t = _ORD_DIGIT_RE.sub(lambda m: _ORD_DIGIT[m.group(0).lower()], t)
    out = []
    for m in NUM_TOKEN_RE.finditer(t):
        prev = t[m.start() - 1] if m.start() > 0 else ""
        # Chi chu LATIN dinh lien moi la ma (I50.9); CJK/Han viet so dinh chu
        # ("给1.000毫克") la binh thuong, khong phai ma.
        out.append((m.group(0), prev.isalpha() and ord(prev) < 0x250))
    return out


def _num_key(raw, conv):
    """Khoa so sanh 1 so: ('v', gia_tri_chuan) | ('x', y_nguyen) | ('a', mo_ho).

    Gia tri chuan giu NGUYEN so chu so thap phan ("7.0" khac "7": doi do chinh
    xac cung la doi so lieu)."""
    seps = re.findall(r"[.,]", raw)
    if not seps:
        return ("v", raw)
    groups = re.split(r"[.,]", raw)
    if len(set(seps)) == 2:
        last = seps[-1]
        other = "," if last == "." else "."
        head = groups[:-1]
        if (
            all(sp == other for sp in seps[:-1])
            and 1 <= len(head[0]) <= 3
            and all(len(g) == 3 for g in head[1:])
        ):
            return ("v", "".join(head) + "." + groups[-1])
        return ("x", raw)
    if len(seps) >= 2:
        # Cung 1 dau lap lai: chi co the la hang nghin (thap phan khong lap).
        if 1 <= len(groups[0]) <= 3 and groups[0][0] != "0" and all(len(g) == 3 for g in groups[1:]):
            return ("v", "".join(groups))
        return ("x", raw)  # ngay / phien ban / danh sach: giu y nguyen
    a, b = groups
    if not (len(b) == 3 and 1 <= len(a) <= 3 and a[0] != "0"):
        return ("v", a + "." + b)  # chac chan la thap phan (7,0 = 7.0 = 7.0)
    if conv is None:
        # Khong biet quy uoc ca 2 ben (vd o bang chi co "1,500 mg"): 1,500 co
        # the la 1500 hoac 1,5 -> chi chap nhan khi viet y nguyen.
        return ("a", raw)
    group_sep = "," if conv == "dot" else "."
    if seps[0] == group_sep:
        return ("v", a + b)
    return ("a", raw)


# PREP-6b (1.6.8, BO SUNG parent 19:45 PMT-4): the kieu <bN>...</bN> (app/style_tags.py) co CHU SO. Google bo the ->
# truoc day check_numbers bao "thieu so 1, 1, 2, 2" (so cua THE, khong phai so cua sach) -> E-NUM-01 loai ban dich
# Google DUNG (do that VM: '<b1>Acute fulminant hepatitis</b1> ...' -> 'Thiếu số ... gốc 1, 1, 2, 2'). Chi go the khi ban
# goc CO cap the dung dang (style_tags.build khong bao gio gan the cho chu goc co '<') -> chu sach khong bi dong.
_STYLE_TAG_RE = re.compile(r"(?:<|&lt;)\s*/?\s*b\s*\d{1,2}\s*(?:>|&gt;)", re.IGNORECASE)
_STYLE_PAIR_RE = re.compile(r"<b(\d{1,2})>.+?</b\1>", re.DOTALL)


def _untag_numbers(src, dst):
    try:
        if src and _STYLE_PAIR_RE.search(str(src)):
            return _STYLE_TAG_RE.sub(" ", str(src)), _STYLE_TAG_RE.sub(" ", str(dst or ""))
    except Exception:  # noqa: BLE001
        pass
    return src, dst


def compare_numbers(src, dst, src_lang=None, dst_lang=None, src_words=True):
    """So sanh so ban goc - ban dich theo GIA TRI. Tra dict:
    missing: so cua ban goc khong con (hoac doi gia tri) trong ban dich;
    ambiguous: [(goc, dich)] so ma cach viet dau co the lam doi gia tri;
    src_numbers / dst_numbers: danh sach so (de bao cao).
    So THEM trong ban dich la binh thuong (khong bao)."""
    src, dst = _untag_numbers(src, dst)  # PREP-6b: so cua the <bN> khong phai so sach
    sc = num_convention(src_lang)
    dc = num_convention(dst_lang)
    if sc is None:
        sc = _guess_convention(src, dc or _guess_convention(dst))
    if dc is None:
        dc = _guess_convention(dst, sc)
    a = _num_tokens(src, src_words)
    b = _num_tokens(dst, True if src_words else "dst")
    common = Counter(r for r, _ in a) & Counter(r for r, _ in b)
    left = Counter(common)
    rest_a = []
    for r, code in a:
        if left[r] > 0:
            left[r] -= 1
        else:
            rest_a.append((r, code))
    left = Counter(common)
    rest_b = []
    for r, code in b:
        if left[r] > 0:
            left[r] -= 1
        else:
            rest_b.append((r, code))
    kb = Counter()
    amb_b = []
    for r, code in rest_b:
        k = ("x", r) if code else _num_key(r, dc)
        if k[0] == "a":
            amb_b.append(r)
        else:
            kb[k] += 1
    missing, ambiguous = [], []
    for r, code in rest_a:
        k = ("x", r) if code else _num_key(r, sc)
        if k[0] != "a" and kb[k] > 0:
            kb[k] -= 1
            continue
        digits = re.sub(r"\D", "", r)
        twin = next((x for x in amb_b if re.sub(r"\D", "", x) == digits), None)
        if k[0] == "a" or twin is not None:
            if twin is not None:
                amb_b.remove(twin)
            ambiguous.append((r, twin or ""))
        else:
            missing.append(r)
    # So giu Y NGUYEN cach viet nhung 2 ngon ngu doc khac nhau ("1,000" Anh =
    # mot nghin, tieng Viet doc 1,000 = mot): KHONG loai ban dich (chinh ban
    # goc viet vay) nhung check_paragraph bao "can kiem tra".
    # G-5: dau am bi mat ("−2.5 °C" -> "2.5 °C") = doi gia tri -> thieu so (gia tri van con nen phep dem tren khong thay).
    try:
        _nd = _neg_values(dst, dc)
        for m in _NEG_NUM_RE.finditer(unicodedata.normalize("NFC", src or "")):
            k = _num_key(m.group(1), sc)
            if k[0] != "a" and _nd[k] > 0:
                _nd[k] -= 1
            elif k[0] != "a":
                missing.append("-" + m.group(1))
    except Exception:  # noqa: BLE001
        pass
    kept = []
    if sc and dc and sc != dc:
        for r in (common & Counter(r for r, code in a if not code)).elements():
            if re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", r) and _num_key(r, sc) != _num_key(r, dc):
                kept.append(r)
    return {
        "missing": missing,
        "ambiguous": ambiguous,
        "kept_ambiguous": kept,
        "src_numbers": [r for r, _ in a],
        "dst_numbers": [r for r, _ in b],
    }


def _lang_or_none(lang):
    return None if not lang or str(lang).lower() == "auto" else lang


_VI_MOT_RE = re.compile(r"(?<![\w-])một(?![\w-])", re.IGNORECASE)
_EN_ARTICLE_RE = re.compile(r"\b(?:a|an)\b", re.IGNORECASE)


_VI_ORD = {"hai": 2, "ba": 3, "tư": 4, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10}
_VI_ORD_RE = re.compile(r"(?<![\w])thứ\s+(" + "|".join(_VI_ORD) + r")(?![\w])", re.IGNORECASE)
_EN_ORD = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "ninth": 9, "tenth": 10, "deuxième": 2, "troisième": 3, "quatrième": 4, "cinquième": 5}
_EN_ORD_RE = re.compile(r"\b(" + "|".join(_EN_ORD) + r")\b", re.IGNORECASE)


def _only_ordinals(src, dst, missing):
    """FIXT-5 (real PC: "lần thứ nhất và thứ hai" -> "first and second" bi coi la
    mat so 2): moi so thieu deu den tu so THU TU viet bang chu ("thứ hai") trong ban
    goc VA ban dich co dung so thu tu do bang chu (second). Chu so that khong
    bao gio duoc bo qua."""
    try:
        from collections import Counter

        need = Counter(str(x) for x in missing)
        have_src = Counter(str(_VI_ORD[m.group(1).lower()]) for m in _VI_ORD_RE.finditer(src or ""))
        have_dst = Counter(str(_EN_ORD[m.group(1).lower()]) for m in _EN_ORD_RE.finditer(dst or ""))
        for k, n in need.items():
            if re.search(r"(?<![\d.,])" + re.escape(k) + r"(?![\d.,])", src or ""):
                return False
            if have_src[k] < n or have_dst[k] < n:
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


# GATEFIX-2 (cong PC that 2026-11-30 G2, scan tieng Viet -> en, Google that): 'một số'
# (some / a number of), 'một vài' (a few), 'một cách' (-ly) KHONG phai so 1 - 16/18 cau
# bi loai tren 10 trang la bao dong gia. Gom ca bien the OCR ('một sô', 'Một sÔ').
_VI_MOT_QUANT_RE = re.compile(r"(?<![\w-])một\s+(?:s[ốôóồổỗộo]|vài)(?![\w])", re.IGNORECASE)
_VI_MOT_CACH_RE = re.compile(r"(?<![\w-])một\s+cách(?![\w])", re.IGNORECASE)
_EN_QUANT_RE = re.compile(r"\b(?:some|several|few|certain|number\s+of|various|many|multiple)\b", re.IGNORECASE)


def _only_article_ones(src, dst, missing):
    """FIXT-5 (real PC: "cho một ví dụ" -> "give an example" bi coi la mat so 1):
    moi so thieu deu la '1' VA ban goc co it nhat bay nhieu chu 'một' DUNG RIENG
    (khong phai chu so 1) VA moi '1' thieu duoc giai thich boi: mao tu a/an trong ban
    dich, HOAC 'một số/một vài' trong goc + tu chi so luong (some/several/...) trong
    ban dich (GATEFIX-2), HOAC 'một cách' (trang tu). Chu so '1' that (1 mg) KHONG bao
    gio duoc bo qua; ban dich co so THEM ma goc khong co (vd 'một viên' -> 'two
    tablets') cung KHONG duoc bo qua (xem check_numbers)."""
    try:
        if not missing or any(str(x) != "1" for x in missing):
            return False
        n = len(missing)
        src_digit_ones = len(re.findall(r"(?<![\d.,])1(?![\d.,])", src or ""))
        if src_digit_ones:
            return False
        if len(_VI_MOT_RE.findall(src or "")) < n:
            return False
        explained = len(_EN_ARTICLE_RE.findall(dst or ""))
        explained += min(len(_VI_MOT_QUANT_RE.findall(src or "")), len(_EN_QUANT_RE.findall(dst or "")))
        explained += len(_VI_MOT_CACH_RE.findall(src or ""))
        return explained >= n
    except Exception:  # noqa: BLE001
        return False


def _ordinals_plus_article_ones(src, dst, missing):
    """1.6.8 MINOR-10 (cong PC that 2026-12-01, 1 doan G2): doan co CA so thu tu viet chu
    ("thứ hai" -> "second") LAN chu "một" ("một viên" -> "a pill") -> truoc day moi
    loi giai thich chi chap nhan khi MOI so thieu cung loai nen doan bi giu goc oan.
    Nay: tru phan so thieu duoc so thu tu giai thich (goc co "thứ N" VA dich co
    second/third...), phan con lai phai toan '1' va duoc _only_article_ones giai thich.
    Chu so that trong goc (2, 1 mg) KHONG bao gio duoc bo qua."""
    try:
        from collections import Counter

        need = Counter(str(x) for x in missing)
        for k in need:
            if re.search(r"(?<![\d.,])" + re.escape(k) + r"(?![\d.,])", src or ""):
                return False
        have_src = Counter(str(_VI_ORD[m.group(1).lower()]) for m in _VI_ORD_RE.finditer(src or ""))
        have_dst = Counter(str(_EN_ORD[m.group(1).lower()]) for m in _EN_ORD_RE.finditer(dst or ""))
        rest = []
        used = False
        for k, n in need.items():
            o = min(n, have_src[k], have_dst[k])
            used = used or o > 0
            rest += [k] * (n - o)
        if not used or not rest:
            return False  # khong phai truong hop lan (da co 2 loi giai thich rieng)
        return _only_article_ones(src, dst, rest)
    except Exception:  # noqa: BLE001
        return False


def _has_extra_numbers(r):
    """Ban dich co so ma ban goc KHONG co (dem so lan) - vd 'một viên' -> 'two tablets'."""
    try:
        from collections import Counter

        return bool(Counter(str(x) for x in r.get("dst_numbers") or []) - Counter(str(x) for x in r.get("src_numbers") or []))
    except Exception:  # noqa: BLE001
        return True


# FIXEYE-5 (nhom 1, G5/G2 that): so thu tu / so lan tieng Anh trong BAN DICH -> chu so, chi
# dung cho phep so "chi chu so" (number_words_only).
_ORD_DIGIT = {"first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5", "sixth": "6",
              "seventh": "7", "eighth": "8", "ninth": "9", "tenth": "10", "once": "1", "twice": "2",
              "thrice": "3", "both": "2", "premier": "1", "première": "1", "deuxième": "2", "troisième": "3", "quatrième": "4"}
_ORD_DIGIT_RE = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(_ORD_DIGIT, key=len, reverse=True)) + r")(?![\w-])",
                           re.IGNORECASE)


_VI_CA_HAI_RE = re.compile(r"(?<![\w-])cả\s+(?:2|hai)(?![\w.,])", re.IGNORECASE)
_EN_BOTH_RE = re.compile(r"\bboth\b", re.IGNORECASE)
# 'chín' = CHIN (nau chin / chua chin / chin muoi / chin chan), khong phai so 9
_VI_CHIN_COOK_RE = re.compile(r"(?<![\w-])(?:(?:nấu|chưa|luộc|hấp|rán|nướng)\s+chín|chín\s+(?:muồi|chắn|rục|mọng|kỹ|kĩ|đỏ))(?![\w-])",
                              re.IGNORECASE)
_VI_ORD_DIGIT_RE = re.compile(r"(?<![\w])thứ\s+(\d{1,2})(?![\d\w])(?![.,]\d)", re.IGNORECASE)
_EN_ORD_ALL = dict(_EN_ORD, first=1)
_EN_ORD_ALL_RE = re.compile(r"\b(" + "|".join(_EN_ORD_ALL) + r")\b", re.IGNORECASE)


def number_words_explained(src, dst, src_lang=None, dst_lang=None):
    """1.6.8.2 A6 (PC laneA d_old2, Google that da ghi): doan DA DICH, moi chu so con du (number_words_only) nhung van
    to vang 'num' vi so viet bang chu khong khop 1-1 - trong khi ban dich DUNG: "cả 2 nhóm" -> "both groups", "nhóm thứ 3"
    -> "the third group", "mỗi nhóm được ghép một loại ung thư (bước 1)" -> "a type of cancer (step 1)", "lợn không nấu
    chín" -> "undercooked pigs" (chin = chin, khong phai so 9). True = MOI so thieu deu duoc giai thich boi DUNG 1 cap
    hinh thuc tuong ung o 2 ben (dem so lan): 'thứ N' <-> so thu tu N; 'cả 2/cả hai' <-> 'both'; 'một' dung rieng <->
    mao tu a/an (CHI khi moi chu so '1' cua goc deu con la chu so trong ban dich); 'nấu/chưa ... chín' <-> (khong so).
    Chu so that bi mat KHONG BAO GIO duoc giai thich (number_words_only phai True truoc)."""
    try:
        from collections import Counter

        if not number_words_only(src, dst, src_lang, dst_lang):
            return False
        r = compare_numbers(src, dst, _lang_or_none(src_lang), _lang_or_none(dst_lang))
        if r["ambiguous"]:
            return False
        need = Counter(str(x) for x in r["missing"])
        if not need:
            return True
        s, d = str(src or ""), str(dst or "")
        have_d_ord = Counter(str(_EN_ORD_ALL[m.group(1).lower()]) for m in _EN_ORD_ALL_RE.finditer(d))
        src_ord = Counter(m.group(1) for m in _VI_ORD_DIGIT_RE.finditer(s))
        src_ord.update(str(_VI_ORD[m.group(1).lower()]) for m in _VI_ORD_RE.finditer(s))
        for k in list(need):
            o = min(need[k], src_ord[k], have_d_ord[k])
            need[k] -= o
        if need["2"] > 0:
            need["2"] -= min(need["2"], len(_VI_CA_HAI_RE.findall(s)), len(_EN_BOTH_RE.findall(d)))
        if need["9"] > 0 and not re.search(r"(?<![\d.,])9(?![\d.,])|\bnine\b", d, re.IGNORECASE):
            need["9"] -= min(need["9"], len(_VI_CHIN_COOK_RE.findall(s)))
        if need["1"] > 0:
            ones_s = len(re.findall(r"(?<![\d.,])1(?![\d.,])", s))
            ones_d = len(re.findall(r"(?<![\d.,])1(?![\d.,])", d)) + len(re.findall(r"\bone\b", d, re.IGNORECASE))
            if ones_d >= ones_s:
                ex = len(_EN_ARTICLE_RE.findall(d))
                ex += min(len(_VI_MOT_QUANT_RE.findall(s)), len(_EN_QUANT_RE.findall(d)))
                ex += len(_VI_MOT_CACH_RE.findall(s))
                need["1"] -= min(need["1"], len(_VI_MOT_RE.findall(s)), ex)
        return all(v <= 0 for v in need.values())
    except Exception:  # noqa: BLE001
        return False


def number_words_only(src, dst, src_lang=None, dst_lang=None):
    """FIXEYE-5 (nhom 1 - G5 that 24/133 doan bi giu goc, G2 11/357): check_numbers bao lech
    NHUNG moi CHU SO (0-9) cua ban goc deu con trong ban dich (ban dich duoc doi ca so viet chu,
    so thu tu first/second, once/twice) -> lech chi do SO VIET BANG CHU ("cùng một loại" ->
    "the same", "thứ hai" -> "second", "một tỷ lệ" -> "a percentage"). Khi do KHONG giu goc ca
    doan: lop tren dich binh thuong va TO VANG khoi (co "num") de user xem lai. Chu so that bi
    mat ("dẫn 1 lưu" -> "drained") van tra False -> van giu goc (do-no-harm)."""
    try:
        r = compare_numbers(src, dst, _lang_or_none(src_lang), _lang_or_none(dst_lang), src_words=False)
        return not r["missing"] and not r["ambiguous"]
    except Exception:  # noqa: BLE001
        return False


def check_numbers(src, dst, src_lang=None, dst_lang=None):
    """Moi so trong ban goc phai con trong ban dich voi GIA TRI giong het
    (DEM SO LAN XUAT HIEN: goc co '500' 2 lan ma dich chi con 1 lan cung la
    mat so). So THEM trong ban dich la binh thuong (vd: 'twice daily'
    dich thanh 'ngay 2 lan' them so 2) nen khong canh bao.
    So 1 chu so CUNG phai co mat: 'Give 5 mg' ma dich mat so 5 la
    mat lieu (M-5). May dich viet so bang chu ('2 tablets' -> 'hai
    vien') hoac phan so bang chu ('1/2' -> 'nua vien') duoc chap
    nhan nho chuan hoa trong _prep_num_text.
    realfix G (P-F3): dau thap phan theo quy uoc ngon ngu - "7.0" -> "7,0"
    (tieng Viet) DUNG; "1,000" -> "1.000" DUNG; "1.500" -> "1,500" (co the
    doi gia tri 1500 <-> 1,5) BAO LOI; ma "I50.9" phai y nguyen."""
    src, dst = _untag_numbers(src, dst)  # PREP-6b: so cua the <bN> khong phai so sach
    r = compare_numbers(src, dst, _lang_or_none(src_lang), _lang_or_none(dst_lang))
    if r["ambiguous"]:
        pairs = ", ".join(f"{s} → {d}" if d else s for s, d in r["ambiguous"][:4])
        return _num_ambiguous_msg(pairs)
    if r["missing"] and ((not _has_extra_numbers(r) and _only_article_ones(src, dst, r["missing"]))
                         or _only_ordinals(src, dst, r["missing"])
                         or (not _has_extra_numbers(r) and _ordinals_plus_article_ones(src, dst, r["missing"]))):
        return ""
    if r["missing"]:
        return wmsg(
            "qa_numbers",
            a=", ".join(r["missing"][:6]),
            b=", ".join(r["dst_numbers"][:8]) or "—",
        )
    return ""


NUM_AMBIGUOUS_PREFIX = "Số có thể bị đổi giá trị"


def symbol_diff(src, dst):
    """realfix G (P-F2): ky hieu y khoa (< > ≤ ≥ ± × µ ° %) cua ban goc bi
    MAT trong ban dich, va ky hieu so sanh (< > ≤ ≥ ±) bi THEM vao - dung de
    ghi ro "thieu ky hieu nao" o bao cao / bang kiem tra."""
    from .offline_quality import SYMBOLS_CHECKED, symbol_counts

    sc, oc = symbol_counts(src or ""), symbol_counts(dst or "")
    miss = [c for c in SYMBOLS_CHECKED if sc.get(c, 0) > oc.get(c, 0)]
    extra = [c for c in "<>≤≥±" if oc.get(c, 0) > sc.get(c, 0) and c not in miss]
    return miss + extra


def _num_ambiguous_msg(pairs, key="warn_num_ambiguous"):
    """Canh bao (tieng Viet, dang luu) - render() dich sang en/fr qua khoa
    i18n cung ten."""
    try:
        from . import i18n

        return i18n.STRINGS["vi"][key].format(p=pairs)
    except Exception:  # noqa: BLE001
        return f"{NUM_AMBIGUOUS_PREFIX}: {pairs}"


def _same_text(a, b):
    """So sanh 'giong het' bo qua hoa/thuong + dau cau cuoi: 'The heart
    pumps blood.' dich thanh 'the heart pumps blood..' van la chua
    dich (m-8)."""
    return a.strip().rstrip(".!?").lower() == b.strip().rstrip(".!?").lower()


def _kept_name(text):
    """fix44: doan giu nguyen la DUNG - danh sach ten tac gia ("JOHN A.
    SMITH | MARY P. JONES") hoac ten thuong hieu ngan khong IN HOA het
    ("ELSEVIER Saunders") - giong nhu translator chap nhan ban y nguyen."""
    from . import translator as _t

    t = (text or "").strip()
    if _t._is_person_name_list(t):
        return True
    return _t._looks_like_names(t) and len(t.split()) <= 3 and not _t._is_all_caps(t)


def _has_translatable_text(text):
    """Doan co con chu nao CAN dich khong, sau khi bo het phan duoc bao
    ve (ten thuoc, lieu luong, ma ICD, ma container...)? Doan chi gom
    phan bao ve ('Amoxicillin 500 mg') thi giong het ban goc la DUNG,
    khong phai chua dich."""
    from .logistics import protect_logistics_text
    from .medical import protect_medical_text

    prot, _ = protect_medical_text(text, {})
    prot, _ = protect_logistics_text(prot, {})
    prot = re.sub(r"__(?:" + _SLOT_ALT + r")\d+__", "", prot)
    # M-2: ca chu CJK (Trung/Nhat/Han) cung la chu can dich - truoc
    # day chi co Latin nen doan CJK giong het goc khong bao gio bi bat.
    return bool(re.search(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", prot))


def check_paragraph(src, dst, src_lang="en", dst_lang="vi"):
    """Tra ve list canh bao cho 1 cap doan goc/dich."""
    warns = []
    if not dst.strip():
        return [wmsg("qa_empty")]
    if SLOT_RE.search(dst):
        warns.append(wmsg("qa_placeholder"))
    # Ky tu dieu khien trong ban dich: bao truoc khi ghi (translator da
    # loai o dau ra, day la luoi an toan cho duong dich khac).
    if find_control_chars(dst):
        warns.append(wmsg("qa_control"))
    # Nghi loi ma: CHI danh dau warning, khong tu y sua/xoa (doan
    # nghi thi giu nguyen goc - quyet dinh thuoc ve nguoi dich lai).
    # v1.6.6 (Buoc 4, V-43): warning KHONG mang theo doan trich noi
    # dung sach (snippet/fixed) — doan trich chi hien trong tab Hieu
    # chinh tren man hinh, khong vao bao cao copy duoc.
    for hit in find_mojibake(dst):
        warns.append(wmsg("qa_mojibake"))
        break  # chi bao 1 lan cho moi doan
    # Doan dich giong het goc (chua dich) - tru doan chi gom phan duoc
    # bao ve (ten thuoc, lieu, ma): giong het la DUNG o truong hop do.
    # So sanh bo qua hoa/thuong + dau cau cuoi (m-8).
    if (
        _same_text(src, dst)
        and len(src.strip()) > 10
        and _has_translatable_text(src)
        and not _kept_name(src)
    ):
        warns.append(wmsg("qa_identical"))
    # Doan dich rut gon bat thuong (mat > 70% noi dung) ma khong co
    # canh bao nao khac: truoc day ban dich 300 ky tu -> 14 ky tu van qua.
    if len(src.strip()) > 100 and len(dst.strip()) < 0.3 * len(src.strip()):
        warns.append(wmsg("qa_too_short", a=len(dst.strip()), b=len(src.strip())))
    w = check_numbers(src, dst, src_lang, dst_lang)
    if w:
        warns.append(w)
    else:
        kept = compare_numbers(src, dst, _lang_or_none(src_lang), _lang_or_none(dst_lang))["kept_ambiguous"]
        if kept:
            warns.append(_num_ambiguous_msg(", ".join(kept[:4]), key="warn_num_kept_ambiguous"))
    # Chi kiem tra dau ngoac tron/vuong/nhon: dau trich dan ("...") trong
    # sach thuong mo o doan nay va dong o doan khac (hoi thoai keo dai)
    # nen khong the doi can bang trong tung doan.
    # fix45: chi bao khi BAN DICH lam lech ngoac - ban goc da lech san (vd
    # dong OCR "Y)" / "Li]" doc tu hinh ve) thi khong phai loi dich.
    for op, cl in BRACKETS[:3]:
        d_bal = dst.count(op) - dst.count(cl)
        if d_bal and d_bal != src.count(op) - src.count(cl):
            warns.append(wmsg("qa_brackets", br=op + cl, a=dst.count(op), b=dst.count(cl)))
            break
    # Tu lap: tieng Viet lap tu la dung ngu phap ("rat rat", "nhanh
    # nhanh") nen chi kiem tra khi dich khong phai tieng Viet. Tu lap
    # hop le trong tieng Anh ('that that', 'had had') duoc bo qua (m-8).
    if dst_lang != "vi":
        for m in re.finditer(r"\b(\w+)( \1\b)+", dst, re.IGNORECASE):
            if m.group(1).lower() not in _LEGIT_DOUBLES:
                warns.append(wmsg("qa_repeat"))
                break
    # Thieu khoang trang sau dau cau: loai tru URL, email, ten file,
    # dau "..." va viet tat kieu "U.S.A" truoc khi kiem tra (truoc day
    # bao sai ca 4: 'report.pdf' hay 'a@b.com' cung bi bao).
    check_text = ABBR_DOTS_RE.sub("", URL_RE.sub("", dst)).replace("...", "")
    check_text = EMAIL_RE.sub("", check_text)
    check_text = FILENAME_RE.sub("", check_text)
    if re.search(r"[.!?,;:]([A-Za-zÀ-ỹ])", check_text):
        warns.append(wmsg("qa_space_after"))
    if "  " in dst:
        warns.append(wmsg("qa_double_space"))
    return warns


# fix44: nhan muc do. KHOA noi bo giu nguyen (khong dau, de so sanh/luu
# project cu khong vo); CHU HIEN THI co dau day du theo ngon ngu giao dien.
LEVEL_KEYS = ("CAN HIEU CHINH", "TOT", "XUAT SAC")
LEVEL_TEXT = {
    "vi": {"CAN HIEU CHINH": "CẦN HIỆU CHỈNH", "TOT": "TỐT", "XUAT SAC": "XUẤT SẮC"},
    "en": {"CAN HIEU CHINH": "NEEDS REVIEW", "TOT": "GOOD", "XUAT SAC": "EXCELLENT"},
    "fr": {"CAN HIEU CHINH": "À RÉVISER", "TOT": "BON", "XUAT SAC": "EXCELLENT"},
}


def level_text(level, lang="vi"):
    """Chu hien thi cua muc do (co dau / dich EN-FR)."""
    table = LEVEL_TEXT.get(lang) or LEVEL_TEXT["vi"]
    return table.get(level, level)


def _translatable_paragraphs(orig):
    """So doan (cach nhau dong trong) THAT SU can dich trong 1 trang."""
    n = 0
    for para in (orig or "").split("\n\n"):
        para = para.strip()
        if para and len(para) > 10 and _has_translatable_text(para):
            n += 1
    return n


def quality_report(pages, ocr_lang=None, next_action=None):
    """pages: [{page_no, ocr_conf, orig, trans, warnings:[...]}]
    Tra ve bao cao tong ket.

    fix44: 'Doan chua dich' dem TRUNG THUC: ngoai doan dich giong het goc,
    con dem moi doan cua trang dich LOI (translate_error) hoac ban dich
    rong trong khi ban goc co chu can dich (truoc day trang loi co
    trans='' nen bi tinh 0 - mau thuan voi do bao phu 0%).
    ``ocr_lang``: ngon ngu OCR da dung (hien trong bao cao + loi khuyen).
    ``next_action``: cau mo ta viec app SE TU LAM tiep (vd tu thu lai luc
    23:40) - khong de bao cao la ngo cut."""
    total = len(pages)
    # FIXH-P (G3g G-6): trang KHONG qua OCR (PDF co lop chu, file Office) co
    # ocr_conf = None -> loai khoi trung binh do tin cay OCR (truoc day gan 100.0
    # -> "100% XUAT SAC" gia cho file chua tung OCR, keo trung binh file tron len).
    # File toan trang chu -> avg_ocr_conf = None ("không cần OCR").
    def _conf(p):
        c = p.get("ocr_conf")
        if isinstance(c, bool) or not isinstance(c, (int, float)):
            return None
        return float(c)

    _ocr_pages = [p for p in pages if _conf(p) is not None and not p.get("no_ocr")]
    # FIXI-P2 (G3h H-5): trang OCR LOI / khong doc ra chu (conf 0) PHAI tinh vao
    # trung binh (truoc day bi loai -> 1 trang 95% + 1 trang OCR loi = "95% TOT")
    # va duoc noi rieng o dong OCR chinh ("trang OCR that bai").
    confs = [_conf(p) for p in _ocr_pages]
    avg_conf = round(sum(confs) / len(confs), 1) if confs else None
    low_pages = [p["page_no"] + 1 for p in _ocr_pages if _conf(p) < 60]
    ocr_failed_pages = [p["page_no"] + 1 for p in _ocr_pages if p.get("ocr_error") or _conf(p) <= 0]
    # FIXI-P2 (G3h H-4): trang KHONG qua OCR la loai nao (de dong "không cần OCR"
    # noi dung: file Office khac PDF co lop chu).
    _ocr_ids = {id(p) for p in _ocr_pages}
    _no_ocr = [p for p in pages if id(p) not in _ocr_ids]
    _n_office = sum(1 for p in _no_ocr if p.get("office"))
    no_ocr_kind = ("office" if _n_office == len(_no_ocr) else "mixed" if _n_office else "pdf") if _no_ocr else ""
    untranslated = 0
    ocr_lost = 0  # FIXJ-P (I-7): trang OCR loi khong co chu
    whole_failed = set()  # FIXJ-P (I-7): trang chua dich TOAN BO (so trang 1-based)
    failed_chars = 0
    degraded = 0
    failed_pages = []
    all_warns = []
    ocr_langs = []
    # Gop ly do doan chua dich (A-07): trang nao co failure_reasons co
    # cau truc thi dung truc tiep; trang chi co warning text thi suy
    # ly do tu warning (khong cong don ca 2 cach tren cung 1 trang).
    failure_reasons = Counter()
    for p in pages:
        for w in p.get("warnings", []):
            all_warns.append(f"Trang {p['page_no'] + 1}: {w}")
        lang_used = p.get("ocr_lang")
        if lang_used and lang_used not in ocr_langs:
            ocr_langs.append(lang_used)
        orig = (p.get("orig") or "").strip()
        trans = (p.get("trans") or "").strip()
        part_failed = int(p.get("failed_paras") or 0) if trans else 0
        if p.get("ocr_error") and not orig and not p.get("office"):
            # FIXJ-P (G3i I-7): trang scan / anh OCR LOI (khong doc duoc chu) = trang
            # CHUA DICH (truoc day orig='' -> khong tinh gi: "21/21 trang xong",
            # do bao phu 100.0% gia). Ky tu goc uoc bang trung binh trang co chu.
            structured = p.get("failure_reasons") or {}
            if structured:
                for reason, n in structured.items():
                    failure_reasons[reason] += n
            else:
                failure_reasons["trang_scan_ocr_loi"] += 1
            failed_pages.append(p["page_no"] + 1)
            whole_failed.add(p["page_no"] + 1)
            untranslated += 1
            ocr_lost += 1
            continue
        if p.get("office") and not p.get("translate_error"):
            # FIXI-P2 (G3h H-3): trang Office: 'orig'/'trans' la NHAN/TOM TAT, khong
            # phai noi dung -> doan that bai lay tu failed_paras (khong suy tu chu).
            if p.get("failure_reasons"):
                for reason, n in (p.get("failure_reasons") or {}).items():
                    failure_reasons[reason] += n
            elif part_failed:
                failure_reasons["loi_dich"] += part_failed
            if part_failed:
                failed_pages.append(p["page_no"] + 1)
                untranslated += part_failed
                if "office_src_chars" in p and int(p.get("office_src_chars") or 0) > 0 and \
                        int(p.get("office_ok_chars") or 0) <= 0:
                    whole_failed.add(p["page_no"] + 1)
            continue
        page_failed = (bool(p.get("translate_error")) and not part_failed) or (
            orig and not trans and _translatable_paragraphs(orig) > 0
        )
        degraded += int(p.get("ocr_degraded") or 0)
        structured = p.get("failure_reasons") or {}
        if structured:
            for reason, n in structured.items():
                failure_reasons[reason] += n
        elif page_failed:
            failure_reasons["loi_dich"] += max(1, _translatable_paragraphs(orig))
        elif part_failed:
            failure_reasons["loi_dich"] += part_failed
        else:
            for w in p.get("warnings", []):
                reason, _code = classify_warning(w)
                if reason:
                    failure_reasons[reason] += 1
        if page_failed:
            failed_pages.append(p["page_no"] + 1)
            whole_failed.add(p["page_no"] + 1)
            untranslated += max(1, _translatable_paragraphs(orig))
            continue
        _rej = [r for r in (p.get("rejected") or []) if isinstance(r, dict)] if trans else []
        if _rej:
            # FIXT: cau GIU GOC (to vang) vi ban dich lech so/lieu/thuat ngu bao ve -
            # dem la chua dich + ly do that (khong 100% gia); khong phai trang loi.
            untranslated += len(_rej)
            failed_chars += sum(len(str(r.get("text") or "")) for r in _rej)
            if not structured:
                for r in _rej:
                    failure_reasons["mat_so_tren_file" if r.get("code") == "E-NUM-01" else "placeholder_hong"] += 1
        if part_failed:
            # fix44: trang dich 1 phan - doan loi dang giu ban goc tam thoi.
            failed_pages.append(p["page_no"] + 1)
            untranslated += part_failed
            failed_chars += int(p.get("failed_chars") or 0)
            continue
        if _rej:
            continue
        # Doan 'chua dich' chi tinh khi that su co chu can dich (doan
        # chi gom thuoc/lieu/ma giu nguyen la DUNG, nhu check_paragraph)
        # va so sanh bo qua hoa/thuong + dau cau cuoi (M-8).
        if orig and len(orig) > 10 and _has_translatable_text(orig) and _same_text(orig, trans):
            untranslated += 1
    # FIXI-P2 (G3h H-3): trang Office tinh theo KY TU GOC that cua file (da dich /
    # can dich), khong theo do dai cau tom tat; trang dich LOI toan trang khong
    # dong gop ky tu "da dich" (vd trang Office loi chi co cau bao loi).
    def _tchars(p):
        if p.get("office") and "office_src_chars" in p:
            return int(p.get("office_ok_chars") or 0)
        if p.get("translate_error") and not int(p.get("failed_paras") or 0):
            return 0
        return len(p.get("trans") or "")

    def _ochars(p):
        if p.get("office") and "office_src_chars" in p:
            return int(p.get("office_src_chars") or 0)
        return len(p.get("orig") or "")

    translated_chars = sum(_tchars(p) for p in pages) - failed_chars
    orig_chars = sum(_ochars(p) for p in pages)
    if ocr_lost:
        # FIXJ-P (I-7): trang OCR loi khong biet so ky tu -> uoc = trung binh cac
        # trang (khong phai Office) co chu; khong co trang nao co chu -> 0%.
        _txt = [len(p.get("orig") or "") for p in pages
                if (p.get("orig") or "").strip() and not p.get("office")]
        if _txt:
            orig_chars += ocr_lost * (sum(_txt) / len(_txt))
    # Tieng Viet thuong dai hon tieng Anh nen ti le co the > 100% -
    # gioi han o 100%.
    coverage = round(100 * translated_chars / orig_chars, 1) if orig_chars else 0.0
    coverage = min(coverage, 100.0)
    if untranslated > 0 and coverage >= 100.0:
        # FIXI-P2 (H-3): con doan chua dich -> KHONG BAO GIO hien 100%.
        coverage = 99.9
    # Muc do phai phan anh ca do bao phu + doan chua dich, khong chi
    # do tin cay OCR (M-7): truoc day 1 trang OCR 95% nhung ban dich
    # chi 20/1000 ky tu van duoc 'XUAT SAC'.
    # Do trung thuc (v1.6.6): doan dich bang mo hinh OFFLINE chua phai ban
    # cuoi (nen dich lai online) -> khong bao gio xep XUAT SAC.
    # FIXH-P (G3g G-3) / FIXM: doan dich offline theo che do (3) "Chỉ dịch offline"
    # la LUA CHON cua user -> dem rieng, KHONG ha muc chat luong vi ly do "offline",
    # khong hua tu dich lai online (khoi (3) khong tu nang cap).
    def _mode3(p):
        return bool(p.get("offline_only_mode"))

    # FIXN (G3l M-2): trang offline du phong (2) trong FILE co ca khoi (3) (GUI dat
    # ``offline_manual``) -> khong tu nang cap (PendingUpgrades ghi ca file (3)) -> dem rieng,
    # dong rieng KHONG hua tu dich lai (van ha muc chat luong nhu doan offline thuong).
    offline_paras = sum(int(p.get("offline") or 0) for p in pages if not _mode3(p) and not p.get("offline_manual"))
    offline_manual_paras = sum(int(p.get("offline") or 0) for p in pages
                               if not _mode3(p) and p.get("offline_manual"))
    mode3_offline_paras = sum(int(p.get("offline") or 0) for p in pages if _mode3(p))
    # realfix G (P-F2): doan "cần kiểm tra" (ky hieu y khoa lech ban goc) -
    # chua phai ban cuoi chac chan -> khong bao gio XUAT SAC.
    review_paras = 0
    review_pages = []
    for p in pages:
        try:
            n_rv = max(0, int(p.get("needs_review") or 0))
        except (TypeError, ValueError):
            n_rv = 0
        if n_rv:
            review_paras += n_rv
            review_pages.append(p["page_no"] + 1)
    coverage = max(coverage, 0.0)
    _c = 100.0 if avg_conf is None else avg_conf  # khong OCR -> khong ha/nang muc vi OCR
    if _c < 75 or coverage < 50 or untranslated > 0:
        level = "CAN HIEU CHINH"
    elif (
        _c >= 90
        and not low_pages
        and coverage >= 90
        and untranslated == 0
        and offline_paras == 0
        and offline_manual_paras == 0
        and review_paras == 0
    ):
        level = "XUAT SAC"
    else:
        level = "TOT"
    if ocr_lang and ocr_lang not in ocr_langs:
        ocr_langs.insert(0, ocr_lang)
    # FIXJ-P (G3i I-7): file LOI TOAN BO (moi trang cua file deu chua dich, vd
    # DOCX hong) -> ten file o dong chinh (300 trang OK + 1 DOCX loi = 99.9% nhung
    # truoc day khong noi file nao).
    _fset = whole_failed
    _by_file = {}
    for p in pages:
        _f = p.get("source") or p.get("file")
        if _f:
            _by_file.setdefault(_f, []).append(p["page_no"] + 1)
    failed_files = []
    for _f, _pn in _by_file.items():
        if _pn and all(x in _fset for x in _pn):
            _nm = str(_f).replace("\\", "/").rsplit("/", 1)[-1]
            if _nm not in failed_files:
                failed_files.append(_nm)
    if failed_files and coverage >= 100.0:
        coverage = 99.9
    return {
        "failed_files": failed_files,
        "pages": total,
        "avg_ocr_conf": avg_conf,
        "low_conf_pages": low_pages,
        "ocr_failed_pages": ocr_failed_pages,
        "no_ocr_kind": no_ocr_kind,
        "untranslated_paragraphs": untranslated,
        "failed_pages": failed_pages,
        "offline_paragraphs": offline_paras,
        "offline_manual_paragraphs": offline_manual_paras,
        "mode3_offline_paragraphs": mode3_offline_paras,
        "ocr_pages": len(_ocr_pages),
        "review_paragraphs": review_paras,
        "review_pages": review_pages,
        "coverage_pct": coverage,
        "warnings": all_warns[:100],
        "failure_reasons": dict(failure_reasons),
        "level": level,
        "ocr_langs": ocr_langs,
        "ocr_degraded": degraded,
        "next_action": next_action or "",
    }


# fix44: chu cua bao cao theo ngon ngu giao dien (truoc day chi co tieng
# Viet, va nhan muc do khong dau).
REPORT_TEXT = {
    "vi": {
        "title": "=== BÁO CÁO CHẤT LƯỢNG ===",
        "pages": "Số trang: {n}",
        "ocr": "Độ tin cậy OCR trung bình: {c}%  [{level}]",
        "ocr_none": "Độ tin cậy OCR: không cần OCR (PDF có lớp chữ)",
        "ocr_none_office": "Độ tin cậy OCR: không cần OCR (file Word/Excel/PowerPoint)",
        "ocr_none_mixed": "Độ tin cậy OCR: không cần OCR (PDF có lớp chữ, file Word/Excel/PowerPoint)",
        "ocr_failed": " — {k} trang OCR thất bại (không đọc được chữ, đã tính vào trung bình): {p}",
        "level_line": "Mức chất lượng bản dịch: [{level}]",
        "ocr_mixed": "Độ tin cậy OCR trung bình (chỉ {k} trang scan): {c}%  [{level}]",
        "offline_mode3": "Đoạn dịch offline theo chế độ Chỉ dịch offline: {n}",
        "ocr_lang": "Ngôn ngữ OCR đã dùng: {langs}",
        "coverage": "Độ bao phủ bản dịch: {c}%",
        "low": "Trang OCR yếu (<60%): {p}",
        "none": "không có",
        "untranslated": "Đoạn chưa dịch: {n}",
        "failed_pages": "Trang dịch lỗi (chưa có bản dịch): {p}",
        "offline": "Đoạn dịch offline — nên dịch lại online: {n} (sẽ tự động dịch lại khi dịch vụ trực tuyến hoạt động)",
        "offline_manual": "Đoạn dịch offline — nên dịch lại online: {n} (không tự dịch lại vì tệp có phần dịch ở chế độ Chỉ dịch offline; muốn bản Google thì bấm Dịch lại tệp đó)",
        "review": "⚑ Đoạn cần kiểm tra ký hiệu y khoa (< > ≤ ≥ ± ° %) — bản dịch lệch so với bản gốc: {n} (trang {p}). Hãy đối chiếu bản gốc trước khi dùng.",
        "pages_done": "Trang đã dịch xong: {d}/{n}",
        "failed_files": "⚠ File chưa dịch được (lỗi cả file): {f}",
        "attention_head": "Cần bạn chú ý:",
        "attention_none": "Cần bạn chú ý: không có — bản dịch đầy đủ.",
        "warn_head": "Cảnh báo chi tiết:",
        "no_warn": "Không có cảnh báo.",
        "reasons": "Lý do đoạn chưa dịch:",
        "para": "đoạn",
        "advice_head": "Gợi ý cải thiện OCR:",
        "advice_scan": "  - Quét/chụp lại trang ở 300 dpi, thẳng trang, đủ sáng, không nhòe.",
        "advice_lang": "  - Chọn đúng NGÔN NGỮ GỐC của sách (đang để Tự nhận diện → OCR đọc bằng {langs}; sách tiếng khác sẽ đọc sai).",
        "advice_lang2": "  - Kiểm tra ngôn ngữ gốc đã chọn đúng với chữ trên trang (OCR đang dùng: {langs}).",
        "next": "Việc ứng dụng sẽ tự làm tiếp: {a}",
        "degraded": "Một số bước tăng cường OCR bị lỗi ({n} lần) — ứng dụng đã tự thử cách khác rồi dùng cách đọc dự phòng; độ chính xác có thể thấp hơn bình thường. Chi tiết trong nhật ký (E-OCR-02).",
    },
    "en": {
        "title": "=== QUALITY REPORT ===",
        "pages": "Pages: {n}",
        "ocr": "Average OCR confidence: {c}%  [{level}]",
        "ocr_none": "OCR confidence: no OCR needed (PDF has a text layer)",
        "ocr_none_office": "OCR confidence: no OCR needed (Word/Excel/PowerPoint file)",
        "ocr_none_mixed": "OCR confidence: no OCR needed (PDF with a text layer, Word/Excel/PowerPoint files)",
        "ocr_failed": " — {k} page(s) where OCR failed (no text read, included in the average): {p}",
        "level_line": "Translation quality level: [{level}]",
        "ocr_mixed": "Average OCR confidence (only the {k} scanned page(s)): {c}%  [{level}]",
        "offline_mode3": "Paragraphs translated offline in “Offline only” mode: {n}",
        "ocr_lang": "OCR language used: {langs}",
        "coverage": "Translation coverage: {c}%",
        "low": "Weak OCR pages (<60%): {p}",
        "none": "none",
        "untranslated": "Untranslated paragraphs: {n}",
        "failed_pages": "Pages with translation errors (no translation yet): {p}",
        "offline": "Paragraphs translated offline — should be re-translated online: {n} (re-translated automatically when online services work)",
        "offline_manual": "Paragraphs translated offline — should be re-translated online: {n} (not re-translated automatically because the file has parts translated in “Offline only” mode; translate that file again to get the Google version)",
        "review": "⚑ Paragraphs to check for medical symbols (< > ≤ ≥ ± ° %) — the translation differs from the original: {n} (page {p}). Compare with the original before use.",
        "pages_done": "Pages fully translated: {d}/{n}",
        "failed_files": "⚠ Files that could not be translated (whole file failed): {f}",
        "attention_head": "Needs your attention:",
        "attention_none": "Needs your attention: nothing — the translation is complete.",
        "warn_head": "Detailed warnings:",
        "no_warn": "No warnings.",
        "reasons": "Why paragraphs are untranslated:",
        "para": "paragraph(s)",
        "advice_head": "How to improve OCR:",
        "advice_scan": "  - Rescan/re-photograph the page at 300 dpi, straight, well lit, not blurred.",
        "advice_lang": "  - Choose the book's real SOURCE LANGUAGE (currently Auto-detect → OCR reads with {langs}; other languages will be misread).",
        "advice_lang2": "  - Check that the selected source language matches the text on the page (OCR used: {langs}).",
        "next": "What the app will do next by itself: {a}",
        "degraded": "Some OCR enhancement steps failed ({n} times) — the app retried another way, then used the fallback reading; accuracy may be lower than usual. Details in the log (E-OCR-02).",
    },
    "fr": {
        "title": "=== RAPPORT DE QUALITÉ ===",
        "pages": "Pages : {n}",
        "ocr": "Confiance OCR moyenne : {c} %  [{level}]",
        "ocr_none": "Confiance OCR : OCR inutile (le PDF a une couche texte)",
        "ocr_none_office": "Confiance OCR : OCR inutile (fichier Word/Excel/PowerPoint)",
        "ocr_none_mixed": "Confiance OCR : OCR inutile (PDF avec couche texte, fichiers Word/Excel/PowerPoint)",
        "ocr_failed": " — {k} page(s) où l'OCR a échoué (aucun texte lu, comptée(s) dans la moyenne) : {p}",
        "level_line": "Niveau de qualité de la traduction : [{level}]",
        "ocr_mixed": "Confiance OCR moyenne (uniquement les {k} page(s) numérisée(s)) : {c} %  [{level}]",
        "offline_mode3": "Paragraphes traduits hors ligne en mode « Hors ligne uniquement » : {n}",
        "ocr_lang": "Langue OCR utilisée : {langs}",
        "coverage": "Couverture de la traduction : {c} %",
        "low": "Pages OCR faibles (<60 %) : {p}",
        "none": "aucune",
        "untranslated": "Paragraphes non traduits : {n}",
        "failed_pages": "Pages en erreur de traduction (pas encore traduites) : {p}",
        "offline": "Paragraphes traduits hors ligne — à retraduire en ligne : {n} (retraduits automatiquement dès que les services en ligne fonctionnent)",
        "offline_manual": "Paragraphes traduits hors ligne — à retraduire en ligne : {n} (pas de retraduction automatique car le fichier a des parties traduites en mode « Hors ligne uniquement » ; retraduisez ce fichier pour obtenir la version Google)",
        "review": "⚑ Paragraphes à vérifier pour les symboles médicaux (< > ≤ ≥ ± ° %) — la traduction diffère de l’original : {n} (page {p}). Comparez avec l’original avant utilisation.",
        "pages_done": "Pages entièrement traduites : {d}/{n}",
        "failed_files": "⚠ Fichiers non traduits (échec du fichier entier) : {f}",
        "attention_head": "À vérifier :",
        "attention_none": "À vérifier : rien — la traduction est complète.",
        "warn_head": "Avertissements détaillés :",
        "no_warn": "Aucun avertissement.",
        "reasons": "Raisons des paragraphes non traduits :",
        "para": "paragraphe(s)",
        "advice_head": "Pour améliorer l'OCR :",
        "advice_scan": "  - Numérisez/photographiez de nouveau la page à 300 dpi, droite, bien éclairée, nette.",
        "advice_lang": "  - Choisissez la vraie LANGUE SOURCE du livre (actuellement Détection auto → l'OCR lit avec {langs} ; les autres langues seront mal lues).",
        "advice_lang2": "  - Vérifiez que la langue source choisie correspond au texte de la page (OCR utilisé : {langs}).",
        "next": "Ce que l'application fera ensuite d'elle-même : {a}",
        "degraded": "Certaines étapes d'amélioration OCR ont échoué ({n} fois) — l'application a réessayé autrement puis utilisé la lecture de secours ; la précision peut être plus faible que d'habitude. Détails dans le journal (E-OCR-02).",
    },
}

FAILURE_REASON_TEXT_I18N = {
    "en": {
        "khong_vua_khung": "Translation does not fit the box, original kept",
        "cong_thuc": "Formula, kept as is",
        "chi_so": "Numbers only, kept as is",
        "loi_dich": "Translation error",
        "trang_scan_ocr_loi": "Scanned page OCR failed, page kept",
        "rong": "Empty translation",
        "thieu_glyph": "Character missing in target font, original kept",
        "o_khong_vua": "Table cell does not fit, cell kept",
        "placeholder_hong": "Translation lost/altered a protected term, dose or number - kept original there",
        "tran_khung_sau_xuat": "Overflow after export",
        "mat_so_tren_file": "Number lost/altered in the translation or output file - kept original there",
    },
    "fr": {
        "khong_vua_khung": "La traduction ne tient pas dans le cadre, original conservé",
        "cong_thuc": "Formule, conservée telle quelle",
        "chi_so": "Uniquement des nombres, conservé tel quel",
        "loi_dich": "Erreur de traduction",
        "trang_scan_ocr_loi": "Échec OCR de la page numérisée, page conservée",
        "rong": "Traduction vide",
        "thieu_glyph": "Caractère absent de la police cible, original conservé",
        "o_khong_vua": "La cellule de tableau ne tient pas, cellule conservée",
        "placeholder_hong": "La traduction a perdu/modifié un terme, une dose ou un nombre protégé - original conservé à cet endroit",
        "tran_khung_sau_xuat": "Débordement après l'export",
        "mat_so_tren_file": "Nombre perdu/modifié dans la traduction ou le fichier de sortie - original conservé à cet endroit",
    },
}


def format_report(rep, lang="vi", src_lang=None):
    """Bao cao chat luong dang chu, theo ngon ngu giao dien (vi/en/fr).
    ``src_lang``: ngon ngu goc user chon ('auto' -> loi khuyen chon dung
    ngon ngu goc khi OCR yeu).

    fix45 (user 07:27 "lam noi bat cac y trong tam"): TOM TAT len dau -
    do bao phu, so trang xong, muc do OCR, roi "Can ban chu y" (chi nhung
    viec can user: trang loi, doan chua dich, trang OCR yeu, doan offline,
    ly do) + viec app se tu lam tiep + goi y; CHI TIET canh bao tung trang
    nam SAU tieu de warn_head (scripts/ci_e2e_real.py tach theo tieu de nay).
    """
    from .error_codes import FAILURE_REASON_TEXT, FAILURE_REASONS

    T = REPORT_TEXT.get(lang) or REPORT_TEXT["vi"]
    langs = ", ".join(rep.get("ocr_langs") or [])
    n_pages = int(rep.get("pages") or 0)
    failed = rep.get("failed_pages") or []
    lines = [
        T["title"],
        T["coverage"].format(c=rep["coverage_pct"]),
        T["pages_done"].format(d=max(0, n_pages - len(failed)), n=n_pages),
    ]
    if rep.get("failed_files"):  # FIXJ-P (G3i I-7): file loi ca file - dong chinh
        lines.append(T["failed_files"].format(f=", ".join(rep["failed_files"])))
    # FIXH-P (G3g G-6): khong bao gio hien "100%" gia cho trang khong qua OCR.
    _lv = level_text(rep["level"], lang)
    _k = int(rep.get("ocr_pages") or 0) if "ocr_pages" in rep else n_pages
    if rep.get("avg_ocr_conf") is None:
        # FIXH-P2: khong trang nao qua OCR -> dong OCR KHONG mang nhan muc (muc la
        # cua ca ban dich, khong phai do tin cay OCR); muc tong o dong rieng ngay
        # tai cho tom tat (chi o day - file co OCR thi nhan muc di kem dong OCR).
        _kind = rep.get("no_ocr_kind") or "pdf"
        lines.append(T.get({"office": "ocr_none_office", "mixed": "ocr_none_mixed"}.get(_kind, "ocr_none"),
                           T["ocr_none"]))
        lines.append(T["level_line"].format(level=_lv))
    else:
        if 0 < _k < n_pages:
            _ol = T["ocr_mixed"].format(c=rep["avg_ocr_conf"], k=_k, level=_lv)
        else:
            _ol = T["ocr"].format(c=rep["avg_ocr_conf"], level=_lv)
        _of = rep.get("ocr_failed_pages") or []
        if _of:  # FIXI-P2 (H-5): trang OCR that bai noi NGAY o dong OCR chinh
            _ol += T["ocr_failed"].format(k=len(_of), p=_of)
        lines.append(_ol)
    if langs:
        lines.append(T["ocr_lang"].format(langs=langs))
    # --- Can ban chu y (chi dong nao that su co van de).
    att = []
    if failed:
        att.append(T["failed_pages"].format(p=failed))
    if rep.get("untranslated_paragraphs"):
        att.append(T["untranslated"].format(n=rep["untranslated_paragraphs"]))
    if rep.get("low_conf_pages"):
        att.append(T["low"].format(p=rep["low_conf_pages"]))
    if rep.get("offline_paragraphs"):
        att.append(T["offline"].format(n=rep["offline_paragraphs"]))
    if rep.get("offline_manual_paragraphs"):
        att.append(T["offline_manual"].format(n=rep["offline_manual_paragraphs"]))
    _m3_line = T["offline_mode3"].format(n=rep["mode3_offline_paragraphs"]) \
        if rep.get("mode3_offline_paragraphs") else None
    if rep.get("review_paragraphs"):
        att.append(
            T["review"].format(
                n=rep["review_paragraphs"], p=", ".join(str(x) for x in rep.get("review_pages") or []) or "?"
            )
        )
    if rep.get("ocr_degraded"):
        att.append(T["degraded"].format(n=rep["ocr_degraded"]))
    fr = rep.get("failure_reasons") or {}
    reason_lines = []
    if fr:
        table = FAILURE_REASON_TEXT_I18N.get(lang, FAILURE_REASON_TEXT)
        for reason, n in sorted(fr.items(), key=lambda kv: -kv[1]):
            reason_lines.append(
                f"    - {table.get(reason, FAILURE_REASON_TEXT.get(reason, reason))} "
                f"[{FAILURE_REASONS.get(reason, 'E-UNK-99')}]: {n} {T['para']}"
            )
    if _m3_line:
        # FIXH-P (G-3): thong tin (lua chon cua user), KHONG phai viec can chu y.
        lines.append(_m3_line)
    if att or reason_lines:
        lines.append("")
        lines.append(T["attention_head"])
        lines += ["  • " + a for a in att]
        if reason_lines:
            lines.append("  • " + T["reasons"])
            lines += reason_lines
    elif float(rep.get("coverage_pct") or 0) >= 99.9:
        # Chi noi "day du" khi that su day du (khong bao gio tran an sai).
        lines.append("")
        lines.append(T["attention_none"])
    if rep.get("next_action"):
        na = rep["next_action"]
        try:  # fix44: cau "viec app se lam" luon theo ngon ngu cua bao cao
            from . import i18n

            if na in {i18n.get(lg, "report_next_retry") for lg in ("vi", "en", "fr")}:
                na = i18n.get(lang, "report_next_retry")
        except Exception:  # noqa: BLE001
            pass
        lines.append(T["next"].format(a=na))
    if rep.get("low_conf_pages") or (rep.get("avg_ocr_conf") is not None and rep["avg_ocr_conf"] and rep["avg_ocr_conf"] < 75):
        lines.append(T["advice_head"])
        lines.append(T["advice_scan"])
        if langs:
            key = "advice_lang" if src_lang == "auto" else "advice_lang2"
            lines.append(T[key].format(langs=langs))
    # --- Chi tiet (sau tieu de co dinh).
    lines.append("")
    if rep["warnings"]:
        lines.append(T["warn_head"])
        pre = {"en": r"Page \1: ", "fr": r"Page \1 : "}.get(lang)
        for w in rep["warnings"][:30]:
            m = re.match(r"^Trang (\d+): (.*)$", w, re.S)
            if m and pre:
                w = pre.replace("\\1", m.group(1)) + render(m.group(2), lang)
            elif m:
                w = f"Trang {m.group(1)}: " + render(m.group(2), lang)
            else:
                w = render(w, lang)
            lines.append("  - " + w)
    else:
        lines.append(T["no_warn"])
    return "\n".join(lines)


# FIXEYE-5 (nhom 10): tu LAP lien tiep trong ban goc ("Hóa hóa trị", "the the") = thuong la loi go -> to vang
# de nguoi dung xem lai (khong sua). Tu lay tieng Viet hop le hay gap (từ từ, rất rất, ...) khong tinh.
_DUP_OK = {"từ", "rất", "dần", "đều", "xa", "lâu", "nhiều", "chậm", "mỗi", "có", "ha", "hi", "bye", "tom", "very",
           "that", "had", "ngày", "năm", "tháng", "lần", "người", "nhà", "nơi", "ai", "gì", "đâu", "sao"}
_DUP_RE = re.compile(r"(?<!\w)(\w{2,})\s+(\1)(?!\w)", re.I | re.UNICODE)


def source_dup_words(text):
    out = []
    for m in _DUP_RE.finditer(unicodedata.normalize("NFC", str(text or ""))):
        w = m.group(1)
        if w.lower() in _DUP_OK or w.isdigit() or any(ch.isdigit() for ch in w):
            continue
        out.append(m.group(0))
    return out


# V1682 lane D (G-6): CAU LAP do may dich. Do tren 956 cap doan Google THAT (fixeye runF8_G1/G2/G4/G5):
# luat duoi day 0 bao nham; pha hoai nhan doi 1 cau >=5 tu bat 190/221. Luat "rot cau" (so cau giam) 23 bao nham
# / 947 (Google gop cau dung nghia) -> KHONG dung (gioi han). Chi TO VANG + Can soat, khong sua chu.
_DUP_ABBR = r"(?:e\.g|i\.e|etc|vs|Fig|Figs|al|approx|ca|cf|Dr|Mr|Mrs|Ms|No|Vol|pp|St|TS|BS|PGS|GS|ThS|tr|v\.v)"


def _dup_sents(t):
    t = re.sub(r"__SDF?\d+__", "X", str(t or ""))
    t = re.sub(r"\b" + _DUP_ABBR + r"\.", lambda m: m.group(0).replace(".", "§"), t)
    t = re.sub(r"(\d)\.(\d)", r"\1§\2", t)
    t = re.sub(r"\b([A-Za-z])\.", r"\1§", t)
    parts = re.split(r"(?<=[.!?…])[\"”’)\]]*\s+(?=[\"“(\[]?[A-ZÀ-ỸĐ0-9])", t)
    return [p.strip() for p in parts if re.search(r"\w", p)]


def _dup_norm(s):
    import unicodedata

    s = unicodedata.normalize("NFC", s).lower()
    return re.sub(r"[^\w]+", " ", s).strip()


def dup_sentences(src, dst, minw=5):
    """Cac cau (>= minw tu) xuat hien >=2 lan trong ban dich ma ban goc KHONG lap cau nao (>= minw tu).
    [] = khong co. Ban goc tu lap cau -> [] (khong phai loi dich)."""
    try:
        sa = [_dup_norm(x) for x in _dup_sents(dst)]
        sq = [_dup_norm(x) for x in _dup_sents(src)]
        if any(len(x.split()) >= minw and sq.count(x) > 1 for x in sq):
            return []
        out = []
        for x in sa:
            if len(x.split()) >= minw and sa.count(x) > 1 and x not in out:
                out.append(x)
        return out
    except Exception:  # noqa: BLE001 - chi la co
        return []
