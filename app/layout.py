"""Phan tich bo cuc trang sach: tach cot, thu tu doc, bo phan thua.

Sach thuong co 1-2 cot, header (ten sach/chuong), footer (so trang),
chu thich hinh, bang. Doc sai thu tu cot la loi pho bien nhat khi OCR
sach: cau cua cot trai bi noi vao cau cot phai. Module nay sua loi do
truoc khi dua chu cho may dich.
"""

import re

from .lazy_mod import lazy_module
from .lazy_mod import missing as _missing


# PERF (v1.6.7): numpy nap TRE (lan dung dau), khong lam cham luc mo app.
def _load_np():
    import numpy

    return numpy


np = lazy_module("numpy", _load_np)

PAGE_NUM_RE = re.compile(
    r"^\s*(page\s+|trang\s+)?\d{1,4}\s*(/\s*\d{1,4}|of\s+\d{1,4})?\s*$", re.IGNORECASE
)
PAGE_NUM2_RE = re.compile(r"^\s*\d{1,4}\s*[-–—]\s*\d{1,4}\s*$")
# Tieu de chuong khong bao gio la header thua ("CHAPTER 2...", "CHUONG 3...")
CHAPTER_RE = re.compile(r"^\s*(chapter|chương|chuong|part|phần|phan)\b", re.IGNORECASE)
# Viet tat hay gap: khong duoc tach cau sau dau cham cua chung.
# m-1: them gio/hoc vi/thang/tham chieu hay gap (a.m., Ph.D.,
# approx., Jan...., et al., cf., viz., ca., U.S.A.). THU TU QUAN
# TRONG: "U.S.A." phai dung TRUOC "U.S." vi protect_abbr_dots thay
# theo thu tu - neu "U.S." thay truoc thi "U.S.A." thanh
# "U\x00S\x00.A." (dau cham cuoi khong duoc an, van tach nham).
ABBR_DOT = (
    "Dr.",
    "Mr.",
    "Mrs.",
    "Ms.",
    "St.",
    "vs.",
    "etc.",
    "e.g.",
    "i.e.",
    "Prof.",
    "Sr.",
    "Jr.",
    "Fig.",
    "No.",
    "Vol.",
    "pp.",
    "U.S.A.",
    "U.S.",
    "U.K.",
    "a.m.",
    "p.m.",
    "Ph.D.",
    "M.D.",
    "D.D.S.",
    "Esq.",
    "Jan.",
    "Feb.",
    "Mar.",
    "Apr.",
    "Jun.",
    "Jul.",
    "Aug.",
    "Sep.",
    "Sept.",
    "Oct.",
    "Nov.",
    "Dec.",
    "et al.",
    "cf.",
    "viz.",
    "ca.",
    "approx.",
    "Dept.",
    "Inc.",
    "Ltd.",
    "Co.",
)
# Dau hieu chu thich cuoi trang ("Note:", "Chu thich:", "* ...").
FOOTNOTE_RE = re.compile(
    r"^\s*(note|notes|chú thích|chu thich|ghi chú|ghi chu|footnote|footnotes|\*)",
    re.IGNORECASE,
)


def is_footnote_block(text, y0, page_h):
    """Chu thich cuoi trang: ngan, o 1/3 duoi trang, bat dau bang dau
    hieu chu thich. Doc CUOI CUNG, khong chen giua 2 cot (loi that:
    'Note 1.' o cuoi trang bi xep giua cot trai va cot phai)."""
    if not page_h or y0 < page_h * 0.66:
        return False
    t = (text or "").strip()
    return 0 < len(t) < 120 and bool(FOOTNOTE_RE.match(t))


def detect_columns(binary_img, min_gap_ratio=0.012, min_col_width_ratio=0.12):
    """Tim cac cot van ban bang khoang trang doc dai.
    Tra ve list (x0, x1) theo pixel, sap xep tu trai sang phai.
    Trang 1 cot -> [(0, width)]. Khong co numpy -> 1 cot."""
    w, h = binary_img.size
    if _missing(np):
        return [(0, w)]
    min_gap = max(int(w * min_gap_ratio), 18)
    min_col_w = int(w * min_col_width_ratio)
    # Chi xet vung giua trang (bo le tren/duoi 8% de tranh header/footer)
    top, bottom = int(h * 0.08), int(h * 0.92)
    arr = np.array(binary_img.convert("L"))[top:bottom, :]
    ink_mid = (arr < 128).sum(axis=0)
    # Cot "trang" = cot co rat it muc so voi cot chu DIEN HINH.
    # Nguong TUYET DOI theo chieu cao vung (0.5%) sai tren trang it
    # chu (vd: trang cuoi chuong chi co 3 dong): 1 dong chu chi gop
    # ~20-30px muc, khe giua cac chu cung duoi nguong -> tach cot ao,
    # cat doi cau giua chung. Nguong TUONG DOI (8% cua muc trung vi
    # cot co chu) dung ca trang day chu lan trang thua.
    nonzero = ink_mid[ink_mid > 0]
    typical = float(np.median(nonzero)) if len(nonzero) else 0.0
    blank = ink_mid < max(3.0, 0.08 * typical)
    # Tim cac doan blank lien tuc dai
    gaps = []
    start = None
    for x, b in enumerate(blank):
        if b and start is None:
            start = x
        elif not b and start is not None:
            if x - start >= min_gap:
                gaps.append((start, x))
            start = None
    if start is not None and w - start >= min_gap:
        gaps.append((start, w))
    # Loai gap sat le trang (le giay, khong phai ranh giua cot)
    gaps = [(a, b) for a, b in gaps if a > w * 0.05 and b < w * 0.95]
    if not gaps:
        return [(0, w)]
    bounds = [0]
    for a, b in gaps:
        bounds.append((a + b) // 2)
    bounds.append(w)
    cols = [[bounds[i], bounds[i + 1]] for i in range(len(bounds) - 1)]
    # Do rong khe trang ngan cach cot i va cot i+1.
    seps = [b - a for a, b in gaps]
    # Cot HEP (< min_col_w) KHONG duoc vut bo: truoc day cot hep bi xoa
    # -> chu nam trong do MAT IM LANG (do that 2026-11-23, Courier New
    # 36 px tieng Viet: khe tu monospace thang hang qua 2 dong -> 9 "khe
    # cot", cac manh giua < 12% bi xoa -> mat "amoxicillin là", CER 10.6%).
    # Gop cot hep vao cot ke ben qua khe HEP HON (khe hep = cung khoi chu).
    while len(cols) > 1:
        narrow = [i for i, c in enumerate(cols) if c[1] - c[0] < min_col_w]
        if not narrow:
            break
        i = min(narrow, key=lambda k: cols[k][1] - cols[k][0])
        if i == 0:
            j = 1
        elif i == len(cols) - 1:
            j = i - 1
        else:
            j = i - 1 if seps[i - 1] <= seps[i] else i + 1
        a, b = min(i, j), max(i, j)
        cols[a] = [cols[a][0], cols[b][1]]
        del cols[b]
        del seps[a]
    return [(a, b) for a, b in cols]


def split_page_columns(img, cols, margin=6):
    """Cat anh trang thanh tung cot (kem le margin px de khong cat mat chu).

    Cot khong hop le (rong <= 0 sau khi kep vao anh) bi bo qua thay vi
    gay crash - trang scan lech DPI hay cot lech deu khong duoc phep
    lam hong ca cuon sach.
    """
    w, h = img.size
    out = []
    for x0, x1 in cols:
        a = max(0, int(x0) - margin)
        b = min(w, int(x1) + margin)
        if b <= a:
            continue
        out.append(img.crop((a, 0, b, h)))
    return out


def is_page_number(text):
    t = text.strip()
    return bool(t) and (PAGE_NUM_RE.match(t) or PAGE_NUM2_RE.match(t))


# fix45 S2b: so La Ma 1..99 (trang loi noi dau "iv", "xii", "XLIV"), cung 1 kieu
# chu (thuong HOAC hoa). Gioi han 99 (khong C/D/M) -> tu that "MIX", "DIV",
# "CIVIL", "MID" khong bao gio khop.
_ROMAN_RE = re.compile(r"^(?=[ivxl]+$|[IVXL]+$)(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$", re.IGNORECASE)
# trang tri quanh so trang: "- 12 -", "— xii —", "12 |", "| 12", "[12]", "(iv)", "· 7 ·"
_PN_DECOR = " \t-–—|·•()[]{}<>«»*~_."


def is_pure_page_number(text):
    """fix45 S2b: chi SO TRANG THUAN (khong co tu ngu nao) -> giu nguyen, khong
    dich. Arabic "287", "3/300", "12-13" va La Ma "xii", "IV"; ca khi co trang
    tri "- 12 -", "12 |", "(iv)". Nhan co CHU ("Page 1", "Page 3 of 300",
    "Trang 2") KHONG phai -> phai dich (user: header/footer PHAI dich)."""
    t = (text or "").strip().strip(_PN_DECOR).strip()
    if not t:
        return False
    if re.fullmatch(r"\d{1,4}(\s*/\s*\d{1,4})?", t) or PAGE_NUM2_RE.match(t):
        return True
    if len(t) <= 7 and t.isascii() and t.isalpha() and (t.islower() or t.isupper()):
        return bool(_ROMAN_RE.match(t))
    return False


def filter_header_footer(blocks, page_h, remove=True):
    """Loai SO TRANG o mep trang (header/footer chu van duoc dich).
    blocks: [{text, bbox:(x0,y0,x1,y1)}]. Giu lai neu tat tuy chon."""
    if not remove:
        return blocks, []
    kept, removed = [], []
    for b in blocks:
        t = b["text"].strip()
        yc = (b["bbox"][1] + b["bbox"][3]) / 2
        in_edge = yc < page_h * 0.07 or yc > page_h * 0.93
        if in_edge and (is_pure_page_number(t) or len(t) <= 2):
            # fix45 S2 (do that wintest real_book_scan300: chan trang "Page 1" bi
            # coi la so trang -> bo qua -> con tieng Anh tren trang dich): CHI so
            # trang THUAN ("287", "3/300", "12-13") giu nguyen; nhan co CHU
            # ("Page 1", "Page 3 of 300") la chan trang -> PHAI dich ("Trang 1").
            # fix45 S2b: ca so La Ma ("xii", "iv") va so co trang tri ("- 12 -",
            # "12 |") cung la so trang thuan (truoc: "xii" bi dua di dich).
            removed.append(b)
            continue
        # fix45 (user 2026-11-24 15:37 "Vẫn phải dịch tiêu đề đầu trang"):
        # header/footer chay (ten sach, ten chuong o mep trang) PHAI duoc dich
        # nhu chu thuong, giu nguyen vi tri/co chu. Chi so trang va ky hieu
        # <= 2 ky tu o mep trang moi bi bo qua (giu nguyen tren anh goc).
        kept.append(b)
    return kept, removed


def column_of(bbox, cols, page_w):
    """Cot cua mot block theo tam x."""
    cx = (bbox[0] + bbox[2]) / 2
    for i, (x0, x1) in enumerate(cols):
        if x0 <= cx <= x1:
            return i
    # Roi ngoai cac cot (chu thich le): gan cot gan nhat
    return min(range(len(cols)), key=lambda i: abs((cols[i][0] + cols[i][1]) / 2 - cx))


def _row_index(blocks):
    """Gom cac MANH cung 1 dong ngang thanh 1 hang.

    Hai block cung hang khi (a) chong lan theo chieu doc >= 50% chieu cao
    block thap hon (so voi block mo dau hang) VA (b) nam CANH nhau - chong
    lan ngang < 50% chieu rong block hep hon voi MOI block da trong hang
    (hop det cua 2 ky tu ke nhau chom nhau vai px). Dieu kien (b) giu
    nguyen cac dong lien tiep cua trang chup nghieng (bbox dong nghieng cao
    gap 3-4 lan dong, chong lan doc voi dong ke ben nhung lai chong lan
    ngang hoan toan). Truoc day xep theo y0 tho: cac manh cung 1 dong ma
    dinh lech vai px (o bieu mau, net chu Han/kana cao thap khac nhau) bi
    tron thu tu - do that tren scan XFUND: '窓口に来た人' doc thanh
    '窓に口来人た', '2020年5月13日' thanh '2020月135年日'.

    Tra ve {id(block): (y_hang, chi_so_hang)}: y_hang = y0 NHO NHAT trong
    hang, nen block khong gom voi ai giu dung khoa y0 nhu cu.
    """
    items = sorted(blocks, key=lambda b: ((b["bbox"][1] + b["bbox"][3]) / 2.0, b["bbox"][0]))
    rows = []  # moi hang: [seed_y0, seed_y1, [blocks]]
    for b in items:
        x0, y0, x1, y1 = b["bbox"][:4]
        placed = False
        for r in reversed(rows[-3:]):
            ov = min(y1, r[1]) - max(y0, r[0])
            h = max(1e-6, min(y1 - y0, r[1] - r[0]))
            if ov < 0.5 * h:
                continue
            if any(
                min(x1, m["bbox"][2]) - max(x0, m["bbox"][0])
                >= 0.5 * max(1e-6, min(x1 - x0, m["bbox"][2] - m["bbox"][0]))
                for m in r[2]
            ):
                continue
            r[2].append(b)
            placed = True
            break
        if not placed:
            rows.append([y0, y1, [b]])
    out = {}
    for i, r in enumerate(rows):
        top = min(m["bbox"][1] for m in r[2])
        for m in r[2]:
            out[id(m)] = (top, i)
    return out


def banded_reading_key(blocks, col_of, page_w, page_h=None, multi_col=True, y_round=1):
    """Ham key thu tu doc dung chung cho duong OCR va duong PDF chu.

    Trang 1 COT: tren xuong duoi THEO HANG (_row_index), trong hang trai
    -> phai (chu thich cuoi trang sau cung).
    Ban cu dua MOI dong rong >= 60% trang len dau vi tuong la "tieu de
    toan trang" -> tren trang 1 cot, moi dong day cua doan van bi doc
    truoc, dong cuoi ngan cua tung doan bi don xuong cuoi trang (do that
    v1.6.6: trang OCR 3 doan tieng Anh CER 31.9% chi vi sai thu tu).

    Trang NHIEU COT: block rong (tieu de, bang, hinh rong) chia trang
    thanh cac dai ngang. Trong moi dai: het cot trai roi cot phai, sau
    do moi den block rong ket thuc dai do. Tieu de o giua trang (giua
    2 phan 2 cot) vi vay van dung cho, khong bi keo len dau trang.
    """
    rows = _row_index(blocks)
    # Dai ngang chi tao boi block rong DUNG MOT MINH tren hang cua no (tieu
    # de/bang/hinh rong that). Block rong ma cung hang voi block khac (vd o
    # bieu mau "茅野市 | 金沢2丁目409番地") khong cat dai - truoc day no bi
    # day len truoc chu ben trai cung dong (do that tren scan XFUND).
    row_count = {}
    for b in blocks:
        r = rows[id(b)][1]
        row_count[r] = row_count.get(r, 0) + 1
    spans = sorted(
        b["bbox"][3]
        for b in blocks
        if (b["bbox"][2] - b["bbox"][0]) >= page_w * 0.6 and row_count[rows[id(b)][1]] == 1
    )

    def _r(v):
        return round(v / y_round) * y_round if y_round > 1 else v

    def key(b):
        x0, y0, x1, y1 = b["bbox"]
        top, ridx = rows.get(id(b), (y0, None))
        row = _r(top)
        if is_footnote_block(b.get("text", ""), y0, page_h):
            return (1, row, 0, 0, 0, x0)
        if not multi_col:
            return (0, row, 0, 0, 0, x0)
        wide = (x1 - x0) >= page_w * 0.6 and row_count.get(ridx, 1) == 1
        # So voi TAM block: block cung hang voi day block rong (lech vai
        # px) khong bi day sang dai sau.
        band = sum(1 for sy in spans if sy < (y0 + y1) / 2.0)
        if wide:
            return (0, band, 1, 0, row, x0)
        return (0, band, 0, col_of(b), row, x0)

    return key


def sort_reading_order(blocks, cols, page_w=None, page_h=None):
    """Sap xep block theo thu tu doc (xem banded_reading_key): 1 cot ->
    tren xuong duoi; nhieu cot -> theo dai ngang, cot trai truoc cot
    phai; chu thich cuoi trang doc sau cung."""
    if page_w is None:
        page_w = max((b["bbox"][2] for b in blocks), default=0)
    cols = list(cols or [])
    key = banded_reading_key(
        blocks,
        lambda b: column_of(b["bbox"], cols, page_w) if cols else 0,
        page_w,
        page_h,
        multi_col=len(cols) > 1,
    )
    return sorted(blocks, key=key)


# Phan dau cua tu ghep co gach noi that ("well-known", "state-of-the-art"):
# giu lai gach noi, dung xoa ("wellknown" la sai).
HYPHEN_KEEP_FIRST = {
    "well",
    "state",
    "self",
    "cross",
    "semi",
    "anti",
    "pre",
    "post",
    "co",
    "re",
    "non",
    "inter",
    "over",
    "under",
    "multi",
    "high",
    "long",
    "short",
    "full",
    "half",
    "mid",
    "out",
    "up",
    "down",
    "back",
    "fore",
    "counter",
    "extra",
    "super",
    "ultra",
    "mini",
    "micro",
    "macro",
    "pseudo",
    "quasi",
    "ever",
    "never",
    "all",
    "no",
    "on",
    "off",
    "two",
    "three",
}


# PMT-10 (1.6.8): MOT luat noi gach noi cuoi dong chung cho moi duong (chu so, scan, OCR).
# Loi 1.6.7 (tai hien tren may ao 02/12): chi giu gach khi phan truoc nam trong
# HYPHEN_KEEP_FIRST -> "IL-2"->"IL2", "HLA-DR"->"HLADR", "T-cell"->"Tcell",
# "antigen-presenting"->"antigenpresenting"; duong scan con bo ca danh sach.
_GREEK_RE = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")
_HYPH_LEFT_RE = re.compile(r"(\S+)-$")


class BookHyphenForms:
    """(b) Dang viet trong CHINH cuon sach: dem tu co gach ('antigen-presenting') va tu
    lien ('treatment') o GIUA dong (khong tinh manh cuoi dong co '-'). Xay luoi (lazy)
    tu 1 ham tra ve cac chuoi chu cua sach."""

    def __init__(self, text_source=None):
        self._src = text_source
        self._hy = None
        self._jo = None

    def _build(self):
        hy, jo = {}, {}
        try:
            texts = self._src() if callable(self._src) else (self._src or [])
        except Exception:  # noqa: BLE001 - khong co du lieu sach -> (b) khong quyet
            texts = []
        for t in texts:
            for w in str(t).split():
                # PREP-6b: gach Unicode U+2010/U+2011 ('anti‐self' Roitt) = gach thuong (truoc day dem thanh tu lien)
                w = w.strip(".,;:!?()[]{}\"'\u201c\u201d\u2018\u2019").replace("\u2010", "-").replace("\u2011", "-").lower()
                if not w or w.endswith("-") or w.endswith("\xad"):
                    continue
                if "-" in w:
                    hy[w] = hy.get(w, 0) + 1
                elif w.isalpha():
                    jo[w] = jo.get(w, 0) + 1
        self._hy, self._jo = hy, jo

    def decide(self, left, right):
        """True = giu gach, False = noi lien, None = sach khong co ca 2 dang."""
        if self._hy is None:
            self._build()
        a = f"{left}-{right}".lower()
        b = f"{left}{right}".lower()
        nh, nj = self._hy.get(a, 0), self._jo.get(b, 0)
        if nh == 0 and nj == 0:
            return None
        return nh >= nj  # hoa -> giu gach (khong chac thi giu)


def _in_lexicon(word):
    w = word.lower()
    try:
        from app.en_lexicon import EN_LOWER
        from app.word_lexicon import FR_WORDS
        from app.de_lexicon import DE_WORDS
    except Exception:  # noqa: BLE001
        return False
    return w in EN_LOWER or w in FR_WORDS or w in DE_WORDS


# PREP-6b (PC 19:45): 'homo-|dimerization' -> 1.6.8 giu gach (sai; 1.6.7 dung 'homodimerization') vi luat (c)
# "ca 2 nua la tu" ('homo' co trong tu dien). Tien to DINH (khong dung rieng trong van y khoa) -> NOI khi sach
# khong co dang gach; tru khi chu cuoi tien to = chu dau nua sau la nguyen am ('auto-oxidation', 'micro-organism').
BOUND_PREFIX_JOIN = frozenset((
    "homo", "hetero", "auto", "trans", "intra", "sub", "poly", "mono", "micro", "macro", "hyper", "hypo",
    "endo", "exo", "immuno", "cyto", "neuro", "glyco", "lipo", "phospho", "iso", "allo", "xeno", "oligo", "peri",
))
_SUFFIX_HALF = frozenset(("ingly", "ingness", "ness", "nesses", "ment", "ments", "tion", "tions", "sion", "sions",
                          "ation", "ations", "ity", "ities", "ally", "ously", "ingly", "edly", "ance", "ences",
                          "ence", "ances", "ible", "able", "ably", "ibly", "ism", "isms", "ist", "ists", "ize",
                          "ized", "izes", "izing", "ise", "ised", "ising", "ings", "ers"))


def hyphen_keep(stem, nxt, forms=None, scan=False):
    """PMT-10. stem = chu truoc (ket thuc bang '-'), nxt = chu dong sau.
    Tra True = GIU gach ("IL-2"), False = bo gach noi lien ("treat-ment"->"treatment").
    (a) giu khi: truoc '-' khong co chu cai ("5-"); manh truoc co chu so, IN HOA toan bo,
        hoac thuoc HYPHEN_KEEP_FIRST, hoac 1-2 chu co chu hoa ("T-", "B-"); hoac dong sau
        KHONG bat dau bang chu thuong (chu hoa, so, chu Hy Lap, ky hieu).
    (b) dang co trong chinh cuon sach.  (c) chi trang chu so: tu lien co trong tu dien
        (en/fr/de cua Tesseract) -> noi; khong -> giu.  Trang scan: chi (a)+(b), khong
        quyet duoc -> GIU gach (khong doan chu).  Gach mem U+00AD xu ly o noi goi (noi lien)."""
    s = stem.rstrip()
    m = _HYPH_LEFT_RE.search(s)
    if not m:
        return True
    tok = m.group(1)
    # PREP-6b: tach o MOI loai gach ('α‐galactosylcera-', 'IL‐13‐pro-' Roitt: U+2010) - truoc day seg = ca
    # 'α‐galactosylcera' (co chu Hy Lap -> giu gach sai) / 'IL‐13‐pro' (co so -> giu gach sai)
    seg = re.split(r"[-\u2010\u2011]", tok)[-1]
    seg = re.sub(r"^[^\w]+", "", seg)
    if not seg or not any(c.isalpha() for c in seg):
        return True
    if any(c.isdigit() for c in seg):
        return True
    letters = [c for c in seg if c.isalpha()]
    if all(c.isupper() for c in letters):
        return True
    if len(letters) <= 2 and any(c.isupper() for c in letters):
        return True
    if _GREEK_RE.search(seg):
        return True
    if seg.lower() in HYPHEN_KEEP_FIRST:
        if not scan:
            _rw0 = re.match(r"[^\W\d_]+", (nxt or "").lstrip())
            _r0 = _rw0.group(0) if _rw0 else ""
            # PREP-6b: 'pre-|vent' - tien to giu gach, NHUNG chinh cuon sach viet lien ('prevent') nhieu hon
            # dang gach -> noi (luat b dua len truoc cho tien to; khong co trong sach -> giu nhu cu)
            if _r0 and _r0[0].islower() and forms is not None and forms.decide(seg, _r0) is False:
                return False
        return True
    n = (nxt or "").lstrip()
    if not n:
        return True
    c0 = n[0]
    if not (c0.isalpha() and c0.islower()) or _GREEK_RE.match(c0):
        return True
    rw = re.match(r"[^\W\d_]+", n)
    right = rw.group(0) if rw else ""
    if not right:
        return True
    if forms is not None:
        d = forms.decide(seg, right)
        if d is not None:
            return d
    if scan:
        return True
    # (c) chi trang chu so, tu dien en/fr/de cua Tesseract (khong doan chu):
    #   tu lien co trong tu dien -> noi ("thrombocyto-penia" -> "thrombocytopenia");
    #   ca 2 nua deu la tu co nghia -> tu ghep that, giu gach ("antigen-presenting");
    #   con lai -> noi (do tren med5 Roitt that 02/12: "immunocom-promised",
    #   "dysgammaglobuline-mia" la ngat tu mem, ban dau giu gach se lam hong 2 cap nay).
    if _in_lexicon(seg + right):
        return False
    if right.lower() in _SUFFIX_HALF:
        return False  # PREP-6b: 'tell-|ingly' - nua sau la HAU TO (tu dien Tesseract co 'ingly') -> ngat tu, noi
    if seg.lower() in BOUND_PREFIX_JOIN and not (seg[-1].lower() in "aeiou" and seg[-1].lower() == right[0].lower()):
        return False  # PREP-6b: 'homo-|dimerization' -> 'homodimerization' (sach co dang gach -> (b) da quyet o tren)
    return _in_lexicon(seg) and _in_lexicon(right)


def merge_hyphenated(text, forms=None, scan=True):
    """Noi tu bi ngat dong bang gach noi theo PMT-10 (hyphen_keep).
    Duong OCR (blocks_to_text) = scan -> chi luat (a)+(b), khong quyet duoc thi giu gach."""

    def _rep(m):
        first, second = m.group(1), m.group(2)
        if hyphen_keep(first + "-", second, forms=forms, scan=scan):
            return f"{first}-{second}"
        return f"{first}{second}"

    return re.sub(r"(\S+)-\n(\S)", _rep, text)


def blocks_to_text(blocks, join_paragraphs=True):
    """Ghep block thanh van ban day du, giu doan van."""
    lines = []
    for b in blocks:
        t = b["text"].strip()
        if t:
            lines.append(t)
    text = "\n".join(lines)
    text = merge_hyphenated(text)
    if join_paragraphs:
        # Dong lien tiep thuoc cung doan: dong truoc khong ket thuc bang
        # dau cau va dong sau khong viet hoa dau doan thi noi bang khoang trang
        out, buf = [], ""
        for ln in text.split("\n"):
            if not buf:
                buf = ln
                continue
            if re.search(r"[.!?…:;]$", buf.strip()) or re.match(r"^\s*(•|\-|\d+[.)]|[A-ZÀ-Ỹ])", ln):
                out.append(buf)
                buf = ln
            else:
                buf += " " + ln.strip()
        if buf:
            out.append(buf)
        text = "\n\n".join(out)
    return text


def protect_abbr_dots(text):
    """An dau cham cua viet tat (Dr. -> Dr<0>) de tach cau/chunk khong
    cat nham. Khoi phuc bang unprotect_abbr_dots()."""
    for abbr in ABBR_DOT:
        text = text.replace(abbr, abbr.replace(".", "\x00"))
    return text


def unprotect_abbr_dots(text):
    return text.replace("\x00", ".")


def split_sentences(text):
    """Tach cau, ho tro ca dau cau CJK (。！？) va Latin (. ! ?).
    Viet tat (Dr., Mr., U.S.) khong bi tach nham."""
    if not text:
        return []
    guarded = protect_abbr_dots(text.strip())
    pat = re.compile(
        r"(?<=[.!?…。！？])\s+(?=[\"'“\(\[]?[A-ZÀ-Ỹ0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])"
    )
    parts = pat.split(guarded)
    return [unprotect_abbr_dots(p.strip()) for p in parts if p.strip()]


# ------------------------------------------------------------------ trang bao toan
# TOC / Index / References / Nomenclature: dich se lam vo cau truc
# (dot leader, so trang, danh muc) nen GIU NGUYEN ca trang (A-10).
# Diem TOC >= 8 (dot leader 1 diem/dong + tieu de 3 diem); Index/Ref/
# Nomenclature can ty le dong khop > 40% + so luong toi thieu, tranh
# nhan nham bang so lieu (doi chung: dong bang "San pham A 100 200"
# khong co dau phay sau thuat ngu nen khong khop mau Index).
DOT_LEADER_RE = re.compile(r"(\.{3,}|…)\s*\d{1,4}\s*$")
INDEX_LINE_RE = re.compile(r"^[^,\d]{1,60},\s*\d{1,4}(\s*,\s*\d{1,4})*\s*$")
REF_NUM_RE = re.compile(r"^\s*(\[\d+\]|\(\d+\)|\d+[.)])\s+")
REF_META_RE = re.compile(r"\b(doi\s*:|ISBN|https?://|pp\.\s*\d|Vol\.\s*\d)", re.IGNORECASE)
NOMEN_LINE_RE = re.compile(r"^[A-Za-zα-ωΑ-Ω_]{1,6}\s+[-–—]\s+.{10,}$")
TOC_TITLE_RE = re.compile(r"^\s*(contents|table of contents|mục lục|muc luc)\s*$", re.IGNORECASE)
INDEX_TITLE_RE = re.compile(r"^\s*(index|chỉ mục|chi muc)\s*$", re.IGNORECASE)
REF_TITLE_RE = re.compile(
    r"^\s*(references|bibliography|tài liệu tham khảo|tai lieu tham khao|references cited|works cited)\s*$",
    re.IGNORECASE,
)
NOMEN_TITLE_RE = re.compile(
    r"^\s*(nomenclature|glossary|thuật ngữ|thuat ngu|list of symbols|abbreviations)\s*$",
    re.IGNORECASE,
)


def classify_preserved_page(text):
    """Nhan dien trang TOC / Index / References / Nomenclature de giu
    nguyen ca trang (khong dich). Tra ve 'toc' | 'index' |
    'references' | 'nomenclature' hoac None."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return None
    head = lines[:5]
    # TOC: dot leader + so trang (diem >= 8)
    dot = sum(1 for ln in lines if DOT_LEADER_RE.search(ln))
    if dot + (3 if any(TOC_TITLE_RE.match(ln) for ln in head) else 0) >= 8:
        return "toc"
    # Index: tieu de hoac >40% dong dang "thuat ngu, so trang"
    idx = sum(1 for ln in lines if INDEX_LINE_RE.match(ln))
    if any(INDEX_TITLE_RE.match(ln) for ln in head) and idx >= 5:
        return "index"
    if len(lines) >= 10 and idx >= 5 and idx / len(lines) > 0.4:
        return "index"
    # References: tieu de hoac nhieu dong danh so / DOI / ISBN.
    # Rieng truong hop khong co tieu de: doi them >= 2 dong co dau hieu
    # trich dan (doi/ISBN/pp./Vol.) de danh sach danh so thong thuong
    # (vd: bai tap 1., 2., 3.) khong bi nhan nham thanh References.
    ref = sum(1 for ln in lines if REF_NUM_RE.match(ln) or REF_META_RE.search(ln))
    meta = sum(1 for ln in lines if REF_META_RE.search(ln))
    if any(REF_TITLE_RE.match(ln) for ln in head) and ref >= 3:
        return "references"
    if len(lines) >= 10 and ref >= 5 and ref / len(lines) > 0.4 and meta >= 2:
        return "references"
    # Nomenclature / Glossary: ky hieu ngan + dinh nghia dai
    nom = sum(1 for ln in lines if NOMEN_LINE_RE.match(ln))
    if any(NOMEN_TITLE_RE.match(ln) for ln in head) and nom >= 3:
        return "nomenclature"
    if len(lines) >= 10 and nom >= 5 and nom / len(lines) > 0.4:
        return "nomenclature"
    return None


# ------------------------------------------------------------------ FIXS-4 (luat user 21:46-21:57)
# Chi trang Tai lieu tham khao con giu nguyen CA TRANG (dich trich dan lam sai ten
# tac gia / ten bai / tap chi). Muc luc / Index / Bang ky hieu-viet tat: DICH nhu
# trang thuong, nhung moi dong tach thanh manh: so muc, dau cham dan + so trang,
# so trang cua Index, chu viet tat -> GIU NGUYEN dung cho (khong xoa, khong viet);
# chi phan chu (ten muc / thuat ngu / giai nghia) duoc dich trong dung dai dong cua
# no. Khoi nao dich ra chong/tran -> co che giu goc THEO KHOI san co (_dnh_page_gate).
PRESERVE_WHOLE_KINDS = frozenset({"references"})
LIST_SPLIT_KINDS = frozenset({"toc", "index", "nomenclature"})

_TOC_LEAD_RE = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})*\.?|[IVXLC]{1,6}\.|[A-Z]\.)(?=\s)")
_TOC_TAIL_RE = re.compile(r"(?:\s*(?:[.·•…_]\s*){3,})?\s*(?<![\w.,])(\d{1,4}|[ivxlc]{1,6})\s*$")
_TOC_DOTS_RE = re.compile(r"(?:\s*(?:[.·•…_]\s*){3,})\s*$")
_INDEX_TAIL_RE = re.compile(
    r",\s*(?:\d{1,4}(?:\s*[-–]\s*\d{1,4})?|[ivxlc]{1,6})(?:\s*,\s*(?:\d{1,4}(?:\s*[-–]\s*\d{1,4})?|[ivxlc]{1,6}))*\s*$"
)
_NOMEN_HEAD_RE = re.compile(r"^\s*([^\s]{1,10}\s+[-–—:=]\s+)")
_ABBR_TOKEN_RE = re.compile(r"^[^\s]{1,10}$")


def preserve_whole_page(text):
    """Loai trang con giu nguyen CA TRANG (chi 'references') hoac None."""
    kind = classify_preserved_page(text)
    return kind if kind in PRESERVE_WHOLE_KINDS else None


def _rect_union(rs):
    rs = [r for r in rs if r]
    if not rs:
        return None
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))


def _is_abbr_token(t):
    t = t.strip()
    if not _ABBR_TOKEN_RE.match(t):
        return False
    letters = [c for c in t if c.isalpha()]
    # Chu viet tat: co chu IN HOA / so / ky hieu, hoac 1-2 chu cai (ky hieu toan hoc)
    return bool(letters) and (sum(c.isupper() for c in letters) >= 1 or len(letters) <= 2
                              or any(not c.isalnum() for c in t))


def _right_number_column(vlines):
    """Muc luc KHONG co dau cham dan (so trang canh phai, cach xa ten muc).
    Gom MOI manh cua trang theo baseline (ke ca khi so trang da la block rieng):
    >= 6 dong va >= 50% so dong co manh cuoi la so 1-4 chu so / so La Ma thuong,
    cach manh truoc > 2x co chu, mep phai thang hang (+-3pt)."""
    rows = []
    for vl in vlines:
        for seg in vl["gsegs"]:
            if not seg:
                continue
            x0 = min(bb[0] for _c, bb, _sp in seg)
            x1 = max(bb[2] for _c, bb, _sp in seg)
            size = float(seg[0][2].get("size") or 10)
            t = "".join(c for c, _bb, _sp in seg).strip()
            for row in rows:
                if abs(row["y"] - vl["y"]) <= 0.35 * size:
                    row["segs"].append((x0, x1, t, size))
                    break
            else:
                rows.append({"y": vl["y"], "segs": [(x0, x1, t, size)]})
    rights = []
    for row in rows:
        segs = sorted(row["segs"])
        if len(segs) < 2:
            continue
        x0, x1, t, size = segs[-1]
        if re.fullmatch(r"\d{1,4}|[ivxlc]{1,6}", t) and x0 - segs[-2][1] > 2 * size:
            rights.append(x1)
    if len(rights) < 6 or len(rights) < 0.5 * len(rows):
        return False
    # bang so lieu khong ke (nhieu cot so) KHONG phai muc luc: dong muc luc chi co ten muc +
    # so trang (<= 2 manh); > 20% dong co >= 3 manh -> khong nhan
    if sum(1 for row in rows if len(row["segs"]) >= 3) > 0.2 * len(rows):
        return False
    rights.sort()
    med = rights[len(rights) // 2]
    return sum(1 for r in rights if abs(r - med) <= 3.0) >= 6


def _visual_line_chars(b, rawmap):
    """Chia block thanh dong nhin thay; moi dong = list ky tu (c, bbox, span)
    theo thu tu x + cac 'gseg' (manh cach nhau > 2x co chu). None neu thieu ky tu."""
    size = float(b.get("size") or 10)
    lines = []
    for ln in b.get("spans") or []:
        for sp in ln:
            if not sp.get("text"):
                continue
            o = sp.get("origin") or (0, 0)
            placed = None
            for vl in lines:
                if abs(vl["y"] - float(o[1])) <= 0.35 * size:
                    placed = vl
                    break
            if placed is None:
                placed = {"y": float(o[1]), "spans": []}
                lines.append(placed)
            placed["spans"].append(sp)
    out = []
    for vl in sorted(lines, key=lambda v: v["y"]):
        spans = sorted(vl["spans"], key=lambda s: s["bbox"][0])
        gsegs = []
        last_x1 = None
        for sp in spans:
            key = (round(float(sp["origin"][0]), 1), round(float(sp["origin"][1]), 1), sp["text"])
            chars = rawmap.get(key)
            if chars is None or "".join(c for c, _ in chars) != sp["text"]:
                return None
            if last_x1 is None or sp["bbox"][0] - last_x1 > 2 * size:
                gsegs.append([])
            gsegs[-1].extend((c, bb, sp) for c, bb in chars)
            last_x1 = sp["bbox"][2]
        out.append({"y": vl["y"], "gsegs": gsegs})
    return out


def _classify_chars(text, kind, first, last, nsegs):
    """Lop tung ky tu cua 1 manh: 'k' giu nguyen, 't' dich."""
    cls = ["t"] * len(text)

    def keep(a, z):
        for i in range(a, z):
            cls[i] = "k"

    if re.fullmatch(r"[\W\d_]*", text) or (kind == "toc" and not first and re.fullmatch(r"\s*(\d{1,4}|[ivxlc]{1,6})\s*", text)):
        keep(0, len(text))
        return cls
    if kind == "toc":
        if first:
            m = _TOC_LEAD_RE.match(text)
            if m:
                keep(0, m.end())
        if last:
            m = _TOC_TAIL_RE.search(text)
            if m and m.start() > 0:
                keep(m.start(), len(text))
            else:
                m = _TOC_DOTS_RE.search(text)
                if m and m.start() > 0:
                    keep(m.start(), len(text))
    elif kind == "index":
        if last:
            m = _INDEX_TAIL_RE.search(text)
            if m and m.start() > 0:
                keep(m.start(), len(text))
    elif kind == "nomenclature" and first:
        m = _NOMEN_HEAD_RE.match(text)
        if m and _is_abbr_token(m.group(1).split()[0]):
            keep(0, m.end())
        elif nsegs >= 2 and _is_abbr_token(text):
            keep(0, len(text))
    return cls


def _no_mid_string_removal(seg, cls):
    """MuPDF (PyMuPDF 2.1/2.2, do that 29/11): xoa (redact) mot doan chu NAM GIUA
    1 chuoi lam moi ky tu SAU doan xoa trong cung chuoi bi dich trai (~1 khoang
    trang) -> so trang/dau cham dan lech cho. Xoa tu DAU chuoi hoac toi HET chuoi
    thi khong lech. Vay trong 1 span: neu co mau giu-dich-giu, phan giu DAU span
    (vd so muc '1.1 ' cung chuoi voi ten muc) chuyen sang dich (viet lai cung ten
    muc, so van duoc kiem A-19); phan giu CUOI (dau cham + so trang) dung nguyen."""
    cls = list(cls)
    spans = {}
    for idx, (c, _bb, sp) in enumerate(seg):
        spans.setdefault(id(sp), []).append(idx)
    for idxs in spans.values():
        seq = [cls[i] for i in idxs if not seg[i][0].isspace()]
        if "t" not in seq:
            continue
        ft = seq.index("t")
        lt = len(seq) - 1 - seq[::-1].index("t")
        if "k" in seq[:ft] and "k" in seq[lt + 1:]:
            for i in idxs:
                if cls[i] == "t":
                    break
                cls[i] = "t"
    return cls


def _seg_block(b, items, keep):
    """Tao block con tu list ky tu (c, bbox, span) lien tiep cua 1 dong."""
    while items and items[0][0].isspace():
        items = items[1:]
    while items and items[-1][0].isspace():
        items = items[:-1]
    if not items:
        return None
    subs = []
    for c, bb, sp in items:
        if subs and subs[-1][0] is sp:
            subs[-1][1].append((c, bb))
        else:
            subs.append((sp, [(c, bb)]))
    spans = []
    for sp, chs in subs:
        ns = dict(sp)
        ns["text"] = "".join(c for c, _ in chs)
        ns["bbox"] = _rect_union([bb for _c, bb in chs])
        ns["origin"] = (chs[0][1][0], float(sp["origin"][1]))
        spans.append(ns)
    nb = dict(b)
    nb["spans"] = [spans]
    nb["bbox"] = _rect_union([s["bbox"] for s in spans])
    nb["text"] = re.sub(r"\s+", " ", "".join(s["text"] for s in spans)).strip()
    nb["list_seg"] = True
    if keep:
        nb["list_keep"] = True
    else:
        # Viet nhu manh header/footer (pdf_translate._hf_region): chi mo SANG PHAI trong
        # dung dai dong toi phan tu ke tiep (cach 2x co chu), khong xuong dong, khong gop
        # voi dong khac thanh doan (giu cau truc tung muc).
        nb["running_hf"] = True
    return nb


def _split_entries(b, num_ys):
    """Block nhieu dong cua muc luc: tach thanh tung MUC - dong moi bat dau 1 muc khi
    baseline cua no trung 1 so trang canh phai (+-0.35 co chu). Muc nhieu dong (ten muc
    xuong dong) giu chung 1 block (duoc xuong dong trong khung goc). 1 muc -> [b]."""
    lines = b.get("spans") or []
    if len(lines) < 2 or not num_ys:
        return [b]
    size = float(b.get("size") or 10)
    groups = []
    for ln in lines:
        sps = [sp for sp in ln if sp.get("text")]
        if not sps:
            continue
        y = float(sps[0]["origin"][1])
        if not groups or any(abs(y - ny) <= 0.35 * size for ny in num_ys):
            groups.append([])
        groups[-1].append(ln)
    if len(groups) < 2:
        return [b]
    out = []
    for g in groups:
        nb = dict(b)
        nb["spans"] = g
        nb["bbox"] = _rect_union([sp["bbox"] for ln in g for sp in ln if sp.get("text")])
        nb["text"] = re.sub(r"\s+", " ", " ".join("".join(sp["text"] for sp in ln) for ln in g)).strip()
        nb["list_seg"] = True
        out.append(nb)
    return out


def split_list_page_blocks(page, blocks, kind):
    """FIXS-4: tach block cua trang Muc luc / Index / Bang ky hieu thanh manh theo
    DONG va theo vai tro (so muc, dau cham dan + so trang, so trang Index, chu viet
    tat -> list_keep: giu nguyen goc dung cho; ten muc / thuat ngu / giai nghia ->
    dich). kind None: tu nhan muc luc kieu so trang canh phai (khong dau cham).
    Tra ve (blocks_moi, kind_da_dung). Moi loi -> (blocks, None) (hanh vi cu)."""
    try:
        cand = [i for i, b in enumerate(blocks)
                if not b.get("running_hf") and b.get("spans")
                and all(tuple(sp.get("dir") or (1, 0)) == (1, 0) for ln in b["spans"] for sp in ln)]
        if not cand:
            return blocks, None
        rawmap = {}
        for rb in page.get_text("rawdict")["blocks"]:
            for rl in rb.get("lines", ()):
                for rs in rl.get("spans", ()):
                    chs = [(ch["c"], tuple(ch["bbox"])) for ch in rs.get("chars", ())]
                    o = rs.get("origin") or (0, 0)
                    rawmap[(round(float(o[0]), 1), round(float(o[1]), 1), "".join(c for c, _ in chs))] = chs
        vls = {}
        for i in cand:
            v = _visual_line_chars(blocks[i], rawmap)
            if v is not None:
                vls[i] = v
        if kind is None:
            if not _right_number_column([vl for i in vls for vl in vls[i]]):
                return blocks, None
            kind = "toc"
        if kind not in LIST_SPLIT_KINDS or not vls:
            return blocks, None
        # baseline cac dong co so trang canh phai (manh cuoi la so, nam nua phai trang)
        num_ys = [vl["y"] for i in vls for vl in vls[i] if vl["gsegs"]
                  and re.fullmatch(r"\d{1,4}|[ivxlc]{1,6}", "".join(c for c, _b, _s in vl["gsegs"][-1]).strip())
                  and vl["gsegs"][-1][0][1][0] > page.rect.x0 + 0.6 * page.rect.width]
        num_x0 = min([vl["gsegs"][-1][0][1][0] for i in vls for vl in vls[i] if vl["gsegs"]
                      and any(abs(vl["y"] - ny) <= 0.5 for ny in num_ys)] or [page.rect.x1])
        out = []
        for i, b in enumerate(blocks):
            if i not in vls:
                out.append(b)
                continue
            plan = []
            for vi, vl in enumerate(vls[i]):
                gs = vl["gsegs"]
                for gi, seg in enumerate(gs):
                    text = "".join(c for c, _bb, _sp in seg)
                    cls = _classify_chars(text, kind, gi == 0, gi == len(gs) - 1, len(gs))
                    plan.append((seg, _no_mid_string_removal(seg, cls), vi, len(gs)))
            if not any("k" in c for _s, c, _v, _n in plan):
                # doan khong co so-ky hieu: giu block nguyen (dich ca doan) - tru khi PyMuPDF
                # gop nhieu MUC (moi muc bat dau o dong co so trang canh phai) vao 1 block
                out.extend(_split_entries(b, num_ys) if kind == "toc" else [b])
                continue
            prev_t = None  # (block, vi) manh dich dau dong cua dong truoc
            for seg, cls, vi, nseg in plan:
                y = vls[i][vi]["y"]
                if (kind == "toc" and prev_t is not None and prev_t[1] == vi - 1 and nseg == 1
                        and "k" not in cls and not any(abs(y - ny) <= 0.35 * float(b.get("size") or 10) for ny in num_ys)):
                    # dong NOI cua ten muc xuong dong (khong so trang) -> gop vao manh dich dong tren
                    # thanh 1 muc nhieu dong (dich ca cau, viet trong khung goc nhu doan thuong)
                    nb = _seg_block(b, list(seg), False)
                    p0 = prev_t[0]["bbox"]
                    # chi khi dong tren DAI (xuong dong vi het cho: >= 70% toi cot so trang);
                    # dong tren ngan + dong duoi khong so = tieu de phan rieng -> khong gop
                    if (nb is not None and nb["bbox"][0] >= p0[0] - 2
                            and p0[2] >= p0[0] + 0.7 * (num_x0 - p0[0])):
                        pb = prev_t[0]
                        pb["spans"] = pb["spans"] + nb["spans"]
                        pb["bbox"] = _rect_union([pb["bbox"], nb["bbox"]])
                        pb["text"] = (pb["text"] + " " + nb["text"]).strip()
                        pb.pop("running_hf", None)
                        prev_t = (pb, vi)
                        continue
                first_t = None
                run, cur = [], None
                for item, k in zip(seg, cls):
                    if cur is not None and k != cur and not item[0].isspace():
                        nb = _seg_block(b, run, cur == "k")
                        if nb is not None:
                            out.append(nb)
                        run = []
                    if not (item[0].isspace() and not run):
                        run.append(item)
                    if not item[0].isspace():
                        cur = k
                nb = _seg_block(b, run, cur == "k")
                if nb is not None:
                    out.append(nb)
                # manh dich dau tien cua dong (ten muc) - ung vien nhan dong noi ben duoi
                for ob in out[::-1]:
                    if not ob.get("list_seg") or ob["bbox"][1] < y - 2 * float(b.get("size") or 10):
                        break
                    if not ob.get("list_keep") and abs(ob["bbox"][3] - (y + 0)) < 2 * float(b.get("size") or 10):
                        first_t = ob
                prev_t = (first_t, vi) if first_t is not None else None
        return out, kind
    except Exception:  # noqa: BLE001 - lop tach la phu: loi -> hanh vi cu (dich nhu trang thuong)
        return blocks, None
