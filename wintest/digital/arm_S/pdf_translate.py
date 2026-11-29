"""Dich PDF GIU NGUYEN 100% BO CUC GOC - tinh nang cot loi cua SachDich Pro.

VI-Translate thang o cho nay: no khong tao trang moi ma dich DE LEN DUNG
VI TRI CU - doan van, tieu de, bang, cong thuc, hinh anh deu o nguyen cho.
Module nay lam dung nhu vay, ky hon nua:

  1. Trich tung block chu kem toa do, co chu, dam/nghieng, mau (PyMuPDF).
  2. Phat hien 2 cot tu toa do block, sap xep thu tu doc dung.
  3. Dich tung block (qua Translator: bao ve y khoa / so / lieu / ICD).
  4. Xoa chu goc bang redaction - CHI xoa chu, GIU NGUYEN hinh anh,
     duong ke bang va do hoa vector - roi viet ban dich vao dung o chu
     cu, tu co co chu vua khung (nho dan toi da 45%).
  5. Trang scan: render anh nen, OCR lay toa do tung dong, ve hop trang
     len dong goc roi viet ban dich vao dung vi tri do.

Luu y ve font: chu tieng Viet co dau khong nam trong font Helvetica
co san cua PDF, nen ban dich Latin dung font TrueType (Arial tren
Windows, DejaVu/Liberation tren Linux). Tieng Trung/Nhat/Han dung
font CJK tich hop san cua PyMuPDF.
"""

import io
import os
import re
import shutil
import time
from collections import Counter

try:
    import pymupdf as fitz  # PyMuPDF (ten moi, khong canh bao deprecated)
except ImportError:
    import fitz  # PyMuPDF (ten cu, van dung duoc)

from . import config
from .error_codes import classify_exception, light_save_options, log_event, probe_pdf_health
from .exporter import (
    ARIAL,
    ARIAL_BD,
    ARIAL_BI,
    ARIAL_I,
    _unrotate_link,
    bilingual_style_from_settings,
    export_bilingual_pdf_xobject,
    find_font_file,
    script_of_lang,
)
from .fontfix import clean_font_path
from .layout import (
    HYPHEN_KEEP_FIRST,
    banded_reading_key,
    classify_preserved_page,
)
from .output_audit import audit_layout_pdf
from .pdf_tools import PDFError
from .quality import check_numbers, check_paragraph
from .rtl import reshape_for_display, rtl_available
from .vi_formula_rules import block_is_formula_region, formula_regions, is_display_equation

# Nguong tin cay OCR toi thieu de dich 1 dong scan (0-100, theo VI:
# conf >= 0.55). Dong yeu hon thi GIU NGUYEN dong goc, khong che,
# khong dich (fail-closed, A-17).
OCR_MIN_CONF = 55.0

# San co chu (user 2026-11-22): ban dich duoc co toi da xuong 10% co goc
# (55% -> 30% luc 14:47 -> 10% luc 15:00). Uu tien dich het 100% hon chu to.
# Co chu tuyet doi khong duoi 1.0pt (san cuoi cung - duoi 1pt chu chi con
# la cham, PyMuPDF van viet duoc; chu 10% cua co 10-11pt ~1.0-1.1pt).
SHRINK_FLOOR = 0.10
MIN_FONT_SIZE = 1.0


def _min_size_for(base_size):
    """Co chu nho nhat duoc phep khi co de vua khung."""
    return max(MIN_FONT_SIZE, base_size * SHRINK_FLOOR)


MATH_FONT_HINTS = (
    "symbol",
    "math",
    "cmmi",
    "cmsy",
    "msbm",
    "msam",
    "euler",
    "stmary",
    "xyatip",
    "xycirc",
)
MATH_CHARS = set(
    "∑∏∫∮√∞±×÷≤≥≠≈≡→←↑↓↔∈∉⊂⊃∪∩∀∃∂∇∅∧∨¬°′″αβγδεζηθικλμνξπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΠΡΣΤΥΦΧΨΩ"
)
FORMULA_RE = re.compile(r"[=+\-*/^²³√∑∫]")

# ------------------------------------------------------------------ font
# San leading tieng Viet (A-25b): insert_textbox mac dinh dung leading
# tu nhien cua font - DejaVu 1.08x, Liberation 1.01x, deu DUOI 1.10em
# (do that bang baseline: pitch/size). lineheight o day la HE SO nhan
# voi fontsize (khong phai so pt); do that: he so 1.25 -> pitch thuc
# 1.13x (Liberation) - 1.16x (DejaVu), tren san 1.10 voi bien an toan.
# fit_font_size uoc luong 1.2x/dong nen van bao phu (bao thu).
VI_LEADING_MIN = 1.10
VI_LINEHEIGHT = 1.25


def _leading_for(lang, size):
    """He so lineheight cho insert_textbox: tieng Viet thi ep san 1.10em
    (VI_LINEHEIGHT), ngon ngu khac de mac dinh cua font (None)."""
    return VI_LINEHEIGHT if lang == "vi" else None


_DEJAVU = ""
_DEJAVU_B = ""
_DEJAVU_I = ""
_DEJAVU_BI = ""
_LIBER = ""
_LIBER_B = ""
_LIBER_I = ""
_LIBER_BI = ""
for _base in (
    r"C:\Windows\Fonts",
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/truetype/liberation",
    os.path.expanduser("~/.fonts"),
):
    for _name, _attr in (
        ("DejaVuSans.ttf", "_DEJAVU"),
        ("DejaVuSans-Bold.ttf", "_DEJAVU_B"),
        ("DejaVuSans-Oblique.ttf", "_DEJAVU_I"),
        ("DejaVuSans-BoldOblique.ttf", "_DEJAVU_BI"),
        ("LiberationSans-Regular.ttf", "_LIBER"),
        ("LiberationSans-Bold.ttf", "_LIBER_B"),
        ("LiberationSans-Italic.ttf", "_LIBER_I"),
        ("LiberationSans-BoldItalic.ttf", "_LIBER_BI"),
    ):
        _p = os.path.join(_base, _name)
        if os.path.isfile(_p):
            globals()[_attr] = _p
# Cung ly do nhu exporter.ARIAL: tach glyph dung chung de PDF trich xuat dung.
for _attr in ("_DEJAVU", "_DEJAVU_B", "_DEJAVU_I", "_DEJAVU_BI", "_LIBER", "_LIBER_B", "_LIBER_I", "_LIBER_BI"):
    globals()[_attr] = clean_font_path(globals()[_attr])


# fix45 (H2H trang co lop chu, y tuong VI high_level.output_style_font_paths:
# tieng Viet viet bang Times New Roman 4 kieu tren Windows): khoi goc la
# font CO CHAN (Times...) -> ban dich cung dung font co chan, khong doi
# sang Arial (Arial rong hon ~15% -> phai co nho hon, trang nhin khac
# sach goc). Khoi goc khong chan (Helvetica/Arial) van dung Arial nhu cu
# (VI ep Times cho moi khoi - ta khong lam vay). Thieu font/glyph -> chuoi
# cu (A-06), khong them diem loi moi.
_TIMES_SET = tuple(
    clean_font_path(find_font_file(names))
    for names in (
        ["times.ttf", "LiberationSerif-Regular.ttf"],
        ["timesbd.ttf", "LiberationSerif-Bold.ttf"],
        ["timesi.ttf", "LiberationSerif-Italic.ttf"],
        ["timesbi.ttf", "LiberationSerif-BoldItalic.ttf"],
    )
)
SERIF_FONT_HINTS = ("times", "serif", "roman", "georgia", "garamond", "minion",
                    "cambria", "palatino", "book antiqua", "century", "baskerville",
                    "tiro", "tiit", "tibo", "tibi", "cmr", "nimbusrom", "sabon")
SANS_FONT_HINTS = ("sans", "arial", "helvetica", "verdana", "tahoma", "calibri", "segoe")


def _is_serif_span(sp):
    name = (sp.get("font") or "").lower().replace("-", "").replace(" ", "")
    if any(h.replace(" ", "") in name for h in SANS_FONT_HINTS):
        return False
    return any(h.replace(" ", "") in name for h in SERIF_FONT_HINTS)


def _is_serif_block(block):
    """Phan lon ky tu cua khoi la font co chan (theo ten font)."""
    total = serif = 0
    for line in block.get("spans") or []:
        for sp in line:
            n = len((sp.get("text") or "").strip())
            total += n
            serif += n if _is_serif_span(sp) else 0
    for font, n in block.get("src_fonts") or []:  # o bang
        total += n
        serif += n if _is_serif_span({"font": font}) else 0
    return total > 0 and serif * 2 > total


def resolve_font(dst_lang, bold=False, italic=False, serif=False):
    """Chon font viet ban dich. Tra ve dict dung cho insert_textbox.
    A-25: them italic - uu tien font nghieng THAT (Arial Italic tren
    Windows, LiberationSans-Italic tren Linux; DejaVu Sans thuong
    KHONG co Oblique). May khong co font nghieng nao thi tra ve font
    thuong + spec['shear']=True de nguoi viet nghieng tong hop bang
    shear (morph) thay vi im lang mat chu nghieng; co chu nghieng
    that phu thuoc font tren may nguoi dung (ghi ro gioi han).
    CJK: khong co khai niem nghieng - bo qua italic, khong shear."""
    script = script_of_lang(dst_lang)
    if script == "cjk":
        name = {"zh-TW": "china-t", "ja": "japan", "ko": "korea"}.get(dst_lang, "china-s")
        return {"fontname": name, "fontfile": None}
    # Tieng A Rap: DejaVu Sans co day du glyph Arabic + Hebrew (font
    # Helvetica co san KHONG co). DejaVu khong co ban nghieng -> shear.
    if script == "arabic" and _DEJAVU:
        path = _DEJAVU_B if (bold and _DEJAVU_B) else _DEJAVU
        spec = {"fontname": "F-dejavu" + ("-b" if bold and _DEJAVU_B else ""), "fontfile": path}
        if italic:
            spec["shear"] = True
        return spec
    for regular, boldf, italicf, bif, tag in (
        *([(*_TIMES_SET, "times")] if serif and script == "latin" else []),
        (ARIAL, ARIAL_BD, ARIAL_I, ARIAL_BI, "arial"),
        (_DEJAVU, _DEJAVU_B, _DEJAVU_I, _DEJAVU_BI, "dejavu"),
        (_LIBER, _LIBER_B, _LIBER_I, _LIBER_BI, "liberation"),
    ):
        if not regular:
            continue
        if bold and italic:
            if bif:
                return {"fontname": "F-" + tag + "-bi", "fontfile": bif}
            if italicf:
                return {"fontname": "F-" + tag + "-i", "fontfile": italicf}
            if boldf:
                return {"fontname": "F-" + tag + "-b", "fontfile": boldf, "shear": True}
            return {"fontname": "F-" + tag, "fontfile": regular, "shear": True}
        if italic:
            if italicf:
                return {"fontname": "F-" + tag + "-i", "fontfile": italicf}
            return {"fontname": "F-" + tag, "fontfile": regular, "shear": True}
        if bold:
            if boldf:
                return {"fontname": "F-" + tag + "-b", "fontfile": boldf}
            return {"fontname": "F-" + tag, "fontfile": regular}
        return {"fontname": "F-" + tag, "fontfile": regular}
    spec = {"fontname": "hebo" if bold else "helv", "fontfile": None}
    if italic:
        spec["shear"] = True
    return spec


def make_font(spec):
    """Doi tuong fitz.Font de do chieu rong chu (phuc vu co vua khung)."""
    try:
        if spec.get("fontfile"):
            return fitz.Font(fontfile=spec["fontfile"])
        return fitz.Font(fontname=spec["fontname"])
    except Exception:
        return fitz.Font(fontname="helv")


def _missing_glyph_chars(font, text):
    """Cac ky tu RIENG BIET trong text ma font khong co glyph (A-06).
    Bo qua ky tu dieu khien / vo hinh (Cc, Cf, Zl, Zp, Cs, Cn) vi
    chung khong co glyph hien thi. RIENG Private Use (Co) TINH LA
    THIEU: may dich khong bao gio dich ra PUA hop le, ma font nao
    cung khong co glyph dang tin cho PUA (viet ra se thanh o vuong
    hoac mat chu khi trich xuat). Tra ve list ky tu (sap xep)."""
    import unicodedata

    missing = []
    for c in sorted(set(text)):
        if c in (" ", "\t", "\n"):
            continue
        cat = unicodedata.category(c)
        if cat in ("Cc", "Cf", "Zl", "Zp", "Cs", "Cn"):
            continue
        if cat == "Co":
            missing.append(c)
            continue
        try:
            if not font.has_glyph(ord(c)):
                missing.append(c)
        except Exception:
            continue
    return missing


def _fallback_font_for(text, dst_lang, bold=False, italic=False):
    """Tim font du glyph cho toan bo text (A-06): thu DejaVu roi
    Liberation. Tra ve (spec, font) hoac (None, None) neu khong font
    nao du - khi do phai GIU NGUYEN block goc, khong de tofu.
    italic: uu tien ban nghieng that; neu chi co ban thuong thi
    spec['shear']=True (nghieng tong hop o buoc viet)."""
    for path, tag, bold_path, ital_path, bi_path in (
        (_DEJAVU, "dejavu", _DEJAVU_B, _DEJAVU_I, _DEJAVU_BI),
        (_LIBER, "liberation", _LIBER_B, _LIBER_I, _LIBER_BI),
    ):
        if not path:
            continue
        if bold and italic:
            use, suffix, shear = (
                (bi_path, "-bi", False)
                if bi_path
                else (
                    (ital_path, "-i", False)
                    if ital_path
                    else ((bold_path, "-b", True) if bold_path else (path, "", True))
                )
            )
        elif italic:
            use, suffix, shear = (ital_path, "-i", False) if ital_path else (path, "", True)
        elif bold:
            use, suffix, shear = (bold_path, "-b", False) if bold_path else (path, "", False)
        else:
            use, suffix, shear = path, "", False
        spec = {"fontname": "F-" + tag + suffix, "fontfile": use}
        if shear:
            spec["shear"] = True
        font = make_font(spec)
        if not _missing_glyph_chars(font, text):
            return spec, font
    return None, None


# ------------------------------------------------------------------ trich block
def _is_bold(span):
    return bool(span["flags"] & 16)


def _is_italic(span):
    return bool(span["flags"] & 2)


def _dominant_style(block):
    """(dam, nghieng) cua PHAN LON ky tu trong khoi (fix45, y tuong VI
    Paragraph.graphic_ink: doan van lay thuoc tinh cua phan lon muc cua
    no). Truoc day: any() -> 1 bien nghieng 'k' trong doan lam CA doan
    dich bi viet nghieng (do H2H trang cong thuc). Khoi khong co span
    (o bang, test cu) -> giu nguyen co cu."""
    lines = block.get("spans") or []
    total = bold = ital = 0
    for line in lines:
        for sp in line:
            n = len((sp.get("text") or "").strip())
            total += n
            bold += n if sp.get("bold") else 0
            ital += n if sp.get("italic") else 0
    if total <= 0:
        return bool(block.get("bold")), bool(block.get("italic"))
    return bold * 2 > total, ital * 2 > total


def _color_tuple(color_int):
    return (
        ((color_int >> 16) & 255) / 255.0,
        ((color_int >> 8) & 255) / 255.0,
        (color_int & 255) / 255.0,
    )


def _line_reading_geom(direction, bbox, origins):
    """(baseline, r0, r1) cua 1 dong theo huong doc: baseline la toa
    do tren truc VUONG GOC huong doc (x neu doc doc, y neu doc ngang,
    lay trung vi diem goc cac span); [r0, r1] la khoang doc theo
    huong doc (tang dan theo chieu doc)."""
    d = tuple(direction or (1, 0))
    x0, y0, x1, y1 = bbox
    if d in ((0, -1), (0, 1)):
        if origins:
            ox = sorted(o[0] for o in origins)
            base = ox[len(ox) // 2]
        else:
            base = (x0 + x1) / 2
        if d == (0, -1):
            return base, -y1, -y0
        return base, y0, y1
    if origins:
        oy = sorted(o[1] for o in origins)
        base = oy[len(oy) // 2]
    else:
        base = (y0 + y1) / 2
    if d == (-1, 0):
        return base, -x1, -x0
    return base, x0, x1


def _group_block_lines(recs):
    """Chia cac dong cua 1 block PyMuPDF thanh nhom, moi nhom la 1
    block SDP. Block chi co dong ngang: 1 nhom duy nhat (giu nguyen
    thu tu va cach noi cu). Block co dong xoay (A-124, ap dung cac
    dieu kien cua rotated_run_stands_alone cua VI - 1 dong khong dut,
    khong co gi noi tiep tren cung baseline, khong co dong ke chay
    song song - viet lai cho dict cua SDP):
    - cung baseline, cach nhau doc theo huong doc <= 1.5*co chu thi
      la 1 dong lien tuc (noi lai; khe < 0.3*co thi noi sat khong
      khoang trang - do la manh cua 1 tu bi cat);
    - cung baseline ma khe > 1.5*co chu thi la 2 o khac nhau -> tach;
    - khac baseline nhung ke nhau (<= 1.6*co chu) va khoang doc chong
      len nhau thi la cac dong cua 1 doan/o -> chung nhom;
    - khac baseline xa nhau (> 1.6*co chu) thi la 2 cot/o rieng -> tach.
    Tra ve list nhom; moi nhom la list (rec, sep_truoc) voi sep_truoc
    la " " hoac "" (noi sat khi la manh cua 1 tu)."""
    if all(r["dir"] == (1, 0) for r in recs):
        return [[(r, " ") for r in recs]]
    groups = []
    horiz = [r for r in recs if r["dir"] == (1, 0)]
    if horiz:
        groups.append([(r, " ") for r in horiz])
    rot = [r for r in recs if r["dir"] != (1, 0)]
    # Cum baseline: dong xoay co baseline cach nhau <= 0.5*co chu thi
    # cung cum (1 dong vat ly).
    clusters = []
    for r in sorted(rot, key=lambda r: (r["dir"], r["baseline"], r["r0"])):
        placed = False
        for c in clusters:
            if c["dir"] == r["dir"] and abs(c["baseline"] - r["baseline"]) <= 0.5 * max(
                c["size"], r["size"]
            ):
                c["lines"].append(r)
                placed = True
                break
        if not placed:
            clusters.append(
                {"dir": r["dir"], "baseline": r["baseline"], "size": r["size"], "lines": [r]}
            )
    # Trong moi cum, sap theo huong doc, tach khi khe > 1.5*co chu.
    segments = []
    for c in clusters:
        ordered = sorted(c["lines"], key=lambda r: r["r0"])
        cur = [(ordered[0], " ")]
        seg_r0, seg_r1 = ordered[0]["r0"], ordered[0]["r1"]
        for prev, nxt in zip(ordered, ordered[1:]):
            gap = nxt["r0"] - prev["r1"]
            thr = 1.5 * max(prev["size"], nxt["size"])
            if gap > thr:
                segments.append(
                    {
                        "dir": c["dir"],
                        "baseline": c["baseline"],
                        "size": c["size"],
                        "lines": cur,
                        "r0": seg_r0,
                        "r1": seg_r1,
                    }
                )
                cur = [(nxt, " ")]
                seg_r0, seg_r1 = nxt["r0"], nxt["r1"]
            else:
                sep = "" if gap < 0.3 * max(prev["size"], nxt["size"]) else " "
                cur.append((nxt, sep))
                seg_r1 = max(seg_r1, nxt["r1"])
        segments.append(
            {
                "dir": c["dir"],
                "baseline": c["baseline"],
                "size": c["size"],
                "lines": cur,
                "r0": seg_r0,
                "r1": seg_r1,
            }
        )
    # Gop cac segment thanh block: 2 segment chung block khi baseline
    # ke nhau (<= 1.6*co chu) VA khoang doc chong len nhau (dong ke
    # cua 1 doan/o). Cung baseline da tach o buoc tren thi khoang doc
    # khong chong len nhau nen khong gop lai.
    used = [False] * len(segments)
    for i, s in enumerate(segments):
        if used[i]:
            continue
        used[i] = True
        members = [s]
        changed = True
        while changed:
            changed = False
            for j, t in enumerate(segments):
                if used[j]:
                    continue
                if any(
                    m["dir"] == t["dir"]
                    and abs(m["baseline"] - t["baseline"]) <= 1.6 * max(m["size"], t["size"])
                    and min(m["r1"], t["r1"]) > max(m["r0"], t["r0"])
                    for m in members
                ):
                    used[j] = True
                    members.append(t)
                    changed = True
        merged = []
        for m in members:
            merged.extend(m["lines"])
        merged.sort(key=lambda item: item[0]["idx"])
        groups.append(merged)
    return groups


def extract_blocks(page):
    """Trich cac block van ban cua trang kem day du thuoc tinh trinh bay."""
    d = page.get_text("dict")
    blocks = []
    for b in d["blocks"]:
        if b["type"] != 0:  # 0 = text, 1 = image
            continue
        recs = []
        for idx, line in enumerate(b["lines"]):
            lspans = [s for s in line["spans"]]
            if not lspans:
                continue
            direction = tuple(line.get("dir") or (1, 0))
            origins = [tuple(s.get("origin") or (0, 0)) for s in lspans]
            baseline, r0, r1 = _line_reading_geom(direction, tuple(line["bbox"]), origins)
            lsizes = sorted(s["size"] for s in lspans)
            recs.append(
                {
                    "idx": idx,
                    "dir": direction,
                    "baseline": baseline,
                    "r0": r0,
                    "r1": r1,
                    "size": lsizes[len(lsizes) // 2],
                    "bbox": tuple(line["bbox"]),
                    "text": "".join(s["text"] for s in lspans),
                    "spans": lspans,
                }
            )
        if not recs:
            continue
        for group in _group_block_lines(recs):
            gspans = [s for (rec, _sep) in group for s in rec["spans"]]
            if not gspans:
                continue
            # Ghep chu: trong dong noi lien, giua dong noi bang khoang
            # trang (tru dong ket thuc bang gach noi - tu dang bi ngat
            # doi; tru manh cua 1 tu xoay bi cat - sep "" - A-124).
            text = ""
            for j, (rec, sep) in enumerate(group):
                part = rec["text"]
                if j == 0:
                    text = part
                elif text.rstrip().endswith("-"):
                    # Gach noi cuoi dong: co 2 loai, xu ly khac nhau
                    # (loi that: "well-known" bi ghep thanh
                    # "wellknown" vi cu xoa gach noi).
                    # - Tu ghep that ("well-", "state-"): GIU gach noi.
                    # - Ngat tu mem ("treat-"): xoa gach noi, noi tu lai.
                    # - Khong phai chu cai truoc gach noi (vd: "5-"):
                    #   giu lai, khong duoc ghep "5-" + "3" thanh "53".
                    stem = text.rstrip()
                    m = re.search(r"([A-Za-zÀ-ỹ]+)-$", stem)
                    if m and m.group(1).lower() in HYPHEN_KEEP_FIRST:
                        text = stem + part.lstrip()
                    elif m:
                        text = stem[:-1] + part.lstrip()
                    else:
                        text = stem + part.lstrip()
                else:
                    text += sep + part.lstrip()
            text = re.sub(r"\s+", " ", text).strip()
            if not text:
                continue
            sizes = sorted(s["size"] for s in gspans)
            size = sizes[len(sizes) // 2]
            colors = {}
            for s in gspans:
                colors[s["color"]] = colors.get(s["color"], 0) + len(s["text"])
            color = max(colors, key=colors.get) if colors else 0
            fonts = {}
            for s in gspans:
                fonts[s["font"]] = fonts.get(s["font"], 0) + len(s["text"])
            font = max(fonts, key=fonts.get) if fonts else ""
            gx0 = min(rec["bbox"][0] for (rec, _sep) in group)
            gy0 = min(rec["bbox"][1] for (rec, _sep) in group)
            gx1 = max(rec["bbox"][2] for (rec, _sep) in group)
            gy1 = max(rec["bbox"][3] for (rec, _sep) in group)
            blocks.append(
                {
                    "bbox": (gx0, gy0, gx1, gy1),
                    "text": text,
                    "size": round(size, 1),
                    "bold": any(_is_bold(s) for s in gspans),
                    "italic": any(_is_italic(s) for s in gspans),
                    "color": _color_tuple(color),
                    "font": font,
                    # Span-level (A-16/A-25): giu tung span kem font/co/bbox/
                    # dam/nghieng/MAU de tach cong thuc noi dong va tach run
                    # kieu (A-25). Khoi nay them vao, code cu doc block van
                    # chay nhu cu (bo qua key).
                    # A-123/A-124: giu huong doc (dir) + diem goc (origin)
                    # cua tung span de duong viet hon hop kieu viet dung
                    # huong xoay (khong be ngang chu xoay) va de tach
                    # dung cac manh dong xoay. Them key, code cu bo qua.
                    "spans": [
                        [
                            {
                                "text": s["text"],
                                "font": s["font"],
                                "size": s["size"],
                                "bbox": tuple(s["bbox"]),
                                "bold": _is_bold(s),
                                "italic": _is_italic(s),
                                "color": s["color"],
                                "dir": tuple(rec["dir"]),
                                "origin": tuple(s.get("origin") or (0, 0)),
                            }
                            for s in rec["spans"]
                        ]
                        for (rec, _sep) in group
                    ],
                }
            )
    return blocks


def _column_split(blocks, page_w):
    """Tim ranh giua 2 cot tu toa do block (khoang trang doc dai o giua).
    Tra ve x cat doi, hoac None neu chi co 1 cot.

    CHI xet block hep (rong < 60% trang): tieu de toan trang cat ngang
    qua khoang giua 2 cot lam dieu kien "khong block nao cat ngang"
    luon sai -> khong bao gio tim duoc ranh cot.
    """
    blocks = [b for b in blocks if (b["bbox"][2] - b["bbox"][0]) < page_w * 0.6]
    if len(blocks) < 4:
        return None
    edges = sorted(
        {round(b["bbox"][0], 1) for b in blocks} | {round(b["bbox"][2], 1) for b in blocks}
    )
    best = None
    for a, c in zip(edges, edges[1:]):
        gap = c - a
        if gap < 20:
            continue
        if not (page_w * 0.2 < (a + c) / 2 < page_w * 0.8):
            continue
        # Khong block nao cat ngang qua khoang nay
        if any(b["bbox"][0] < a and b["bbox"][2] > c for b in blocks):
            continue
        left = sum(1 for b in blocks if b["bbox"][2] <= a + 1)
        right = sum(1 for b in blocks if b["bbox"][0] >= c - 1)
        if left >= 2 and right >= 2 and (best is None or gap > best[0]):
            best = (gap, (a + c) / 2)
    return best[1] if best else None


def sort_blocks(blocks, page_w, page_h=None):
    """Thu tu doc (xem layout.banded_reading_key): trang 1 cot -> tren
    xuong duoi; trang 2 cot -> tieu de/khoi rong chia trang thanh dai
    ngang, trong moi dai het cot trai roi cot phai; chu thich cuoi trang
    doc sau cung.

    Ban cu dua moi block rong > 60% trang len dau ke ca tren trang 1 cot
    -> doan van day bi doc truoc, doan/tieu muc hep bi don xuong cuoi.
    """
    split = _column_split(blocks, page_w)
    key = banded_reading_key(
        blocks,
        lambda b: 0 if (split is None or b["bbox"][0] < split) else 1,
        page_w,
        page_h,
        multi_col=split is not None,
        y_round=6,
    )
    return sorted(blocks, key=key)


def is_number_only(text):
    """Chi co so / ky hieu: khong gui dich (tranh 0.62 thanh 0,62)."""
    return not re.search(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text)


def is_math_block(block):
    """Block cong thuc / ky hieu: giu nguyen, khong dich."""
    text = block["text"].strip()
    if not text:
        return True
    fname = (block.get("font") or "").lower()
    if any(h in fname for h in MATH_FONT_HINTS):
        return True
    letters = sum(c.isalpha() for c in text)
    if letters == 0 and (any(c in MATH_CHARS for c in text) or any(c.isdigit() for c in text)):
        return True
    # Cong thuc ngan: it chu cai, co dau bang / toan tu
    if len(text) <= 40 and FORMULA_RE.search(text) and letters <= 3:
        return True
    return False


# ------------------------------------------------------------------ cong thuc noi dong (A-16)
FORMULA_PLACEHOLDER_RE = re.compile(r"__\s*SDF\s*(\d+)\s*__", re.IGNORECASE)


def _is_formula_span(span):
    """1 span co phai cong thuc khong (font goi y hoac toan ky tu
    toan/so, it chu cai)."""
    fname = (span.get("font") or "").lower()
    if any(h in fname for h in MATH_FONT_HINTS):
        return True
    text = span.get("text", "")
    letters = sum(c.isalpha() for c in text)
    if (
        len(text) <= 40
        and letters <= 3
        and (any(c in MATH_CHARS for c in text) or FORMULA_RE.search(text))
    ):
        return True
    return False


def _formula_segments(block):
    """Tach block hon hop (prose + cong thuc noi dong) thanh doan.
    Tra ve (send_text, formulas) hoac None neu khong phai block hon hop
    (toan prose hoac toan cong thuc). send_text: prose + placeholder
    __SDFn__ dung cho cong thuc; formulas: text goc cua tung cong thuc
    theo thu tu placeholder."""
    spans = block.get("spans")
    if not spans:
        return None
    formulas = []
    parts = []
    has_formula = False
    has_prose = False
    for li, line in enumerate(spans):
        for si, sp in enumerate(line):
            txt = sp.get("text", "")
            if not txt:
                continue
            if _is_formula_span(sp):
                has_formula = True
                key = f"__SDF{len(formulas)}__"
                formulas.append(txt)
                parts.append((key, True))
            else:
                if any(c.isalpha() for c in txt):
                    has_prose = True
                parts.append((txt, False))
            # Giua 2 dong thi noi bang khoang trang (nhu block text).
            if si == len(line) - 1 and li < len(spans) - 1:
                parts.append((" ", False))
    if not has_formula or not has_prose:
        return None
    send = ""
    for txt, _is_ph in parts:
        if _is_ph:
            send += f" {txt} "
        else:
            send += txt
    send = re.sub(r"\s+", " ", send).strip()
    return send, formulas


def _restore_formula_placeholders(trans, formulas):
    """Khoi phuc placeholder __SDFn__ ve text cong thuc goc.
    Tra ve (text_da_khoi_phuc, ok). ok=False neu thieu/lech placeholder
    (may dich xoa hoac nhan doi) - khi do phai giu nguyen ca block."""
    seen = set()

    def _rep(m):
        idx = int(m.group(1))
        if idx < 0 or idx >= len(formulas):
            return m.group(0)
        seen.add(idx)
        return formulas[idx]

    out = FORMULA_PLACEHOLDER_RE.sub(_rep, trans)
    ok = len(seen) == len(formulas) and not FORMULA_PLACEHOLDER_RE.search(out)
    return out, ok


# ------------------------------------------------------------------ co chu vua khung
def wrap_text(font, text, max_w, fontsize, script):
    """Xuong dong theo chieu rong khung. CJK/Thai/Arabic: cat theo ky tu.

    Do rong theo CACH CONG DON (do moi tu/ky tu 1 lan roi cong lai)
    thay vi do lai ca dong sau moi tu them vao: cach cu la O(n^2) lan
    goi font.text_length - profile that cho thay day la 89% thoi gian
    dich PDF giu bo cuc (sach 100 trang mat 110s). Do lech do kerning
    giua cac tu la khong dang ke so voi dung sai 2% o fit_font_size.
    """
    if script in ("cjk", "thai", "arabic"):
        units, joiner = list(text), ""
    else:
        units, joiner = text.split(" "), " "
    widths = [font.text_length(u, fontsize) for u in units]
    sep_w = font.text_length(joiner, fontsize) if joiner else 0.0
    lines, cur, cur_w = [], "", 0.0
    for u, w in zip(units, widths):
        add = w if not cur else sep_w + w
        if cur_w + add <= max_w or not cur:
            cur = (cur + joiner + u) if cur else u
            cur_w += add
        else:
            lines.append(cur)
            cur, cur_w = u, w
    if cur:
        lines.append(cur)
    return lines


def fit_font_size(font, text, rect_w, rect_h, base_size, script, extra_h=8.0, min_size=None):
    """Giam dan co chu toi khi ban dich vua khung.
    Tra ve (co_chu, so_dong, chieu_cao_can).

    Luu y do duoc tu PyMuPDF: insert_textbox can them ~6pt tren 1 dong
    (dong 11pt can ~19pt chieu cao o). Nen chieu cao can tinh la
    so_dong * co_chu * 1.2 + 6, va khung viet duoc mo rong xuong duoi
    them extra_h pt (khoang cach giua cac block trong sach thuong du).
    Giam toi da 90% (xuong san 10% co goc) - nho hon nua thi doc khong noi, bao canh bao.
    min_size: gioi han duoi tuy chon (vd: 5.0 khi can chen vua khoang
    trong toi block ke duoi)."""
    size = base_size
    if min_size is None:
        min_size = _min_size_for(base_size)
    while size >= min_size:
        lines = wrap_text(font, text, rect_w, size, script)
        height = len(lines) * size * 1.2 + 6
        # Chieu cao da vuot thi khoi do rong tung dong (tien 1 luot do).
        if height > rect_h + extra_h:
            size -= 0.5
            continue
        widest = max((font.text_length(ln, size) for ln in lines), default=0)
        if widest <= rect_w * 1.02:
            return round(size, 1), lines, round(height, 1)
        size -= 0.5
    lines = wrap_text(font, text, rect_w, min_size, script)
    height = len(lines) * min_size * 1.2 + 6
    return round(min_size, 1), lines, round(height, 1)


# ------------------------------------------------------------------ tach run
# kieu theo span (A-25): block cu gop co dam/nghieng/mau cua CA BLOCK
# (any bold / any italic / mau da so) roi viet ca block bang 1 font -
# tu nghieng va tu do trong cau den deu mat. O day tach theo tung run
# (span lien tiep cung bold/italic/mau) va viet tung tu bang font cua
# run no. Ban dich duoc dich NGUYEN BLOCK 1 lan (giu ngu canh) roi
# chia tu cho cac run theo TY LE so tu goc - phan bo gan dung khi so
# tu 2 ngon ngu lech nhau (ghi ro gioi han, khong gia vo chinh xac).
MIXED_PITCH = 1.2  # khoang cach dong cua writer hon hop (don vi em, >= san 1.10)
# Shear nghieng tong hop khi khong co font nghieng that: tan(12 deg).
_SHEAR = -0.2126


def _orientation_matrix(direction):
    """Ma tran xoay (a, b, c, d) kieu PDF cho 1 huong doc.
    (1, 0) doc ngang; (0, -1) doc len (xoay 90 do, text chay nguoc
    truc y); (0, 1) doc xuong; (-1, 0) doc nguoc. Huong la khong
    biet thi ve ngang (khong doan)."""
    d = tuple(direction or (1, 0))
    return {
        (1, 0): (1, 0, 0, 1),
        (0, -1): (0, 1, -1, 0),
        (0, 1): (0, -1, 1, 0),
        (-1, 0): (-1, 0, 0, -1),
    }.get(d, (1, 0, 0, 1))


def _shear_matrix(orientation):
    """Ghep shear nghieng tong hop VAO TRONG ma tran xoay (A-123).
    Quy tac: shear s cong vao c, d theo a, b: c' = c + a*s,
    d' = d + b*s (cung quy tac voi styled_text_matrix cua VI, viet
    lai theo code SDP; s o day la _SHEAR). Text thang (1, 0, 0, 1)
    cho ra (1, 0, _SHEAR, 1) - dung ma tran cu, khong doi hanh vi.
    Text xoay 90 do (0, 1, -1, 0) cho ra (0, 1, -1, _SHEAR): do
    nghieng nam trong he xoay, huong doc khong doi."""
    a, b, c, d = orientation
    return (a, b, c + a * _SHEAR, d + b * _SHEAR)


def _reading_unit(direction):
    """Vector don vi theo huong doc tren trang (toa do hien thi)."""
    d = tuple(direction or (1, 0))
    return {(1, 0): (1, 0), (0, -1): (0, -1), (0, 1): (0, 1), (-1, 0): (-1, 0)}.get(d, (1, 0))


def _count_units(text):
    """So don vi cua 1 doan text goc (de tinh ty le run): chu Latin /
    Thai / A Rap dem theo tu (tach khoang trang - 1 tu = 1 don vi du
    khong co khoang trang trong span); CJK dem theo ky tu (khong co
    khoang trang phan cach tu)."""
    t = (text or "").strip()
    if not t:
        return 0
    if any(
        "\u2e80" <= c <= "\u9fff" or "\u3040" <= c <= "\u30ff" or "\uac00" <= c <= "\ud7af"
        for c in t
    ):
        return len(t)
    return len(t.split())


def _split_units(text, script):
    """Chia text dich thanh don vi de phan bo cho run: CJK/Thai theo
    ky tu, con lai theo tu."""
    if script in ("cjk", "thai"):
        return list(text or "")
    return (text or "").split(" ")


def _style_runs(block):
    """Gom span lien tiep cung (bold, italic, color, dir) thanh run.
    Tra ve list {units, bold, italic, color, size, dir} theo thu tu doc.
    Span chi co khoang trang khong dem (khoang trang viet kem tu ke
    truoc khi wrap). A-123: dir nam trong key - span xoay va span
    ngang khong bao gio gop chung 1 run (viet sai huong)."""
    runs = []
    for line in block.get("spans", []):
        for sp in line:
            n = _count_units(sp.get("text", ""))
            if n == 0:
                continue
            key = (
                bool(sp.get("bold")),
                bool(sp.get("italic")),
                sp.get("color", 0),
                tuple(sp.get("dir") or (1, 0)),
            )
            size = float(sp.get("size") or block.get("size") or 11)
            if runs and runs[-1]["key"] == key:
                runs[-1]["units"] += n
                runs[-1]["size"] = max(runs[-1]["size"], size)
            else:
                runs.append(
                    {
                        "key": key,
                        "units": n,
                        "bold": key[0],
                        "italic": key[1],
                        "color": key[2],
                        "dir": key[3],
                        "size": size,
                    }
                )
    return runs


def _is_mixed_style(block):
    """Block co >1 kieu trinh bay khac nhau (dam/nghieng/mau) khong?"""
    runs = _style_runs(block)
    keys = {(r["bold"], r["italic"], r["color"]) for r in runs}
    return len(keys) > 1


def _block_direction(block):
    """Huong doc chung cua block (A-24 buoc 2): tra ve dir khac ngang
    neu TAT CA span co chu cung 1 huong doc khac ngang, neu khong tra
    None. Block xoay don-font di duong mixed (viet xoay bang morph)
    thay vi insert_textbox ngang vao o doc hep — duong ngang viet moi
    tu thanh 1 dong ngang chong len nhau trong o doc (do duoc: "Hello
    world" xoay ra 4 dong ngang "Xin/chao/the/gioi")."""
    dirs = set()
    for line in block.get("spans", []):
        for sp in line:
            if (sp.get("text") or "").strip():
                dirs.add(tuple(sp.get("dir") or (1, 0)))
    if len(dirs) == 1:
        d = dirs.pop()
        return d if d != (1, 0) else None
    return None


def _allocate_units(total, counts):
    """Chia total don vi cho cac run theo ty le counts (largest
    remainder de tong dung bang total). Run co noi dung nhung bi chia
    0 (ban dich ngan hon goc nhieu) thi lay 1 don vi tu run lon nhat
    neu du don vi."""
    n = len(counts)
    if n == 0:
        return []
    if total <= 0:
        return [0] * n
    s = sum(counts) or 1
    raw = [total * c / s for c in counts]
    base = [int(x) for x in raw]
    rem = total - sum(base)
    for i in sorted(range(n), key=lambda i: raw[i] - base[i], reverse=True)[:rem]:
        base[i] += 1
    for i in range(n):
        if counts[i] > 0 and base[i] == 0 and total >= n:
            j = max(range(n), key=lambda k: base[k])
            if base[j] > 1:
                base[j] -= 1
                base[i] += 1
    return base


def _layout_mixed_runs(runs, alloc, units, fonts, rect_w, size, script, base_size):
    """Wrap cac don vi theo chieu rong rect, moi don vi do bang font
    cua run no. Co chu moi run = run['size'] * (size / base_size)
    (giu ty le co chu goc giua cac run). Run shear duoc cong them
    0.25*size vao rong de tru hao do nghieng lech sang phai.
    Tra ve (lines, height): lines = [[(text, run_idx, x0), ...], ...],
    height = so_dong * size * MIXED_PITCH + 6 (giong fit_font_size).
    rect_w o day la rong WRAP DOC THEO HUONG DOC (x0 la khoang cach
    doc theo huong doc tu dau dong): block ngang thi bang rong rect,
    block xoay (A-123) thi bang cao rect - nguoi goi truyen dung gia
    tri, ham nay khong tu doi truc."""
    scale = size / base_size if base_size > 0 else 1.0
    run_sizes = [max(1.0, r["size"] * scale) for r in runs]
    tagged = []
    pos = 0
    for ri, cnt in enumerate(alloc):
        for _ in range(cnt):
            if pos < len(units):
                tagged.append((units[pos], ri))
                pos += 1
    sep = "" if script in ("cjk", "thai") else " "
    lines, cur, cur_w = [], [], 0.0
    for u, ri in tagged:
        w = fonts[ri].text_length(u, run_sizes[ri])
        if runs[ri].get("shear"):
            w += 0.25 * run_sizes[ri]
        sw = 0.0
        if cur and sep:
            prev_ri = cur[-1][1]
            sw = fonts[prev_ri].text_length(sep, run_sizes[prev_ri])
        if cur and cur_w + sw + w > rect_w * 1.02:
            lines.append(cur)
            cur, cur_w, sw = [], 0.0, 0.0
        x0 = cur_w + sw
        cur.append((u, ri, x0))
        cur_w = x0 + w
    if cur:
        lines.append(cur)
    height = len(lines) * size * MIXED_PITCH + 6
    return lines, height


def _fit_mixed_runs(
    runs,
    alloc,
    units,
    fonts,
    rect_w,
    rect_h,
    base_size,
    script,
    extra_h=8.0,
    min_size=None,
    vertical=False,
):
    """Nhu fit_font_size nhung cho nhieu run: giam dong loat cac run
    toi khi vua khung. Tra ve (co_chu, lines, chieu_cao_can).
    vertical=True (A-123): block xoay - rong wrap doc theo huong doc
    la rect_h (chieu cao rect), chieu cao chong dong do theo rect_w
    (chieu rong rect); height tra ve van la do chong dong."""
    if min_size is None:
        min_size = _min_size_for(base_size)
    wrap_w = rect_h if vertical else rect_w
    stack_h = rect_w if vertical else rect_h
    size = base_size
    while size >= min_size:
        lines, height = _layout_mixed_runs(
            runs, alloc, units, fonts, wrap_w, size, script, base_size
        )
        if height <= stack_h + extra_h:
            return round(size, 1), lines, round(height, 1)
        size -= 0.5
    lines, height = _layout_mixed_runs(
        runs, alloc, units, fonts, wrap_w, min_size, script, base_size
    )
    return round(min_size, 1), lines, round(height, 1)


def _write_mixed_words(page, entry):
    """Viet cac tu cua block hon hop len trang (khong kiem tra gioi
    han). Tra ve True neu viet het, False neu co loi.

    A-123: block xoay (entry["vertical"] = dir chung cua cac run)
    thi moi tu viet bang morph gom ca xoay + shear (neu co): diem
    viet = diem goc dong goc + x0 doc theo huong doc; dong ke lay
    diem goc dong goc ke tiep. Block ngang giu nguyen nhu cu (chi
    shear khi spec co shear, khong morph khi khong can)."""
    rect = entry["rect"]
    size = entry["size"]
    lines = entry["lines"]
    run_specs = entry["run_specs"]
    runs = entry["runs"]
    base_size = entry["block"]["size"]
    scale = size / base_size if base_size > 0 else 1.0
    asc = 0.93
    for spec in run_specs:
        try:
            asc = max(asc, make_font(spec).ascender)
        except Exception:
            pass
    vertical = entry.get("vertical")
    starts = entry.get("line_starts") or []
    # Buoc chong dong goc (vector tu dong nay sang dong ke) de noi
    # suy diem goc khi ban dich wrap nhieu dong hon ban goc; chi
    # dung khi co >= 2 dong goc.
    step = None
    if len(starts) >= 2:
        step = (
            starts[1][0].x - starts[0][0].x,
            starts[1][0].y - starts[0][0].y,
        )
    y = rect.y0 + asc * size
    try:
        for li, line in enumerate(lines):
            _prev = None  # (tu truoc, run truoc, x0 truoc) trong dong
            for word, ri, x0 in line:
                spec = run_specs[ri]
                run_size = max(1.0, runs[ri]["size"] * scale)
                kwargs = {
                    "fontsize": run_size,
                    "fontname": spec["fontname"],
                    "fontfile": spec["fontfile"],
                    "color": _color_tuple(runs[ri]["color"]),
                }
                # Viet glyph khoang trang THAT kem theo tu (A-24 buoc 2):
                # truoc day writer chi viet tu roi, khoang trang chi la
                # khe ho — PyMuPDF doan khoang trang theo khe, khe hep
                # (chu co dau chong nhu 'ế' o co nho, text xoay) bi gop
                # mat ("thếgiới" khi trich xuat/sao chep). Viet " "+tu
                # tai (x0 - khe) thi tu van bat dau dung x0, khoang trang
                # co glyph that nen trich xuat luon dung; hinh anh khong
                # doi (khoang trang khong co muc). Chi khi khe > 0.5pt
                # (tuc layout co tinh khoang trang) — CJK/Thai khong
                # co sep thi khe = 0, khong doi gi.
                _write_word = word
                _write_x0 = x0
                if _prev is not None:
                    _pw, _pri, _px0 = _prev
                    _psize = max(1.0, runs[_pri]["size"] * scale)
                    try:
                        _pw_w = make_font(run_specs[_pri]).text_length(_pw, _psize)
                    except Exception:
                        _pw_w = 0.0
                    _gap = x0 - (_px0 + _pw_w)
                    if _gap > 0.5:
                        _write_word = " " + word
                        _write_x0 = x0 - _gap
                if vertical:
                    if li < len(starts):
                        start = starts[li][0]
                    elif starts:
                        start = starts[-1][0]
                        if step is not None:
                            extra = li - (len(starts) - 1)
                            start = fitz.Point(start.x + step[0] * extra, start.y + step[1] * extra)
                    else:
                        start = fitz.Point(rect.x0, rect.y1)
                    ux, uy = _reading_unit(vertical)
                    point = fitz.Point(start.x + ux * _write_x0, start.y + uy * _write_x0)
                    orient = _orientation_matrix(vertical)
                    if spec.get("shear"):
                        mat = _shear_matrix(orient)
                    else:
                        mat = orient
                    kwargs["morph"] = (point, fitz.Matrix(mat[0], mat[1], mat[2], mat[3], 0, 0))
                elif spec.get("shear"):
                    point = fitz.Point(rect.x0 + _write_x0, y)
                    mat = _shear_matrix((1, 0, 0, 1))
                    kwargs["morph"] = (point, fitz.Matrix(mat[0], mat[1], mat[2], mat[3], 0, 0))
                    # (1, 0, _SHEAR, 1) nhu cu - chi viet lai qua helper.
                else:
                    point = fitz.Point(rect.x0 + _write_x0, y)
                page.insert_text(point, _write_word, **kwargs)
                _prev = (word, ri, x0)
            y += size * MIXED_PITCH
        return True
    except Exception:
        return False


def _write_mixed_entry(page, entry):
    """Viet block hon hop kieu: tung tu bang font/mau cua run no,
    baseline cach nhau size*MIXED_PITCH. Run nghieng khong co font
    that thi shear (morph) quanh diem bat dau tu. Tra ve True neu
    viet duoc het (loi thi False de lop goi khoi phuc text goc).

    B-14: ban cu viet thang len trang that khong kiem tra - tu dai
    hon rect (layout uoc luong lech voi font that, shear lech phai)
    van viet tran ra ngoai cot, tham chi qua mep trang, van tra True.
    Ban moi dry-run tren trang nhap nhu duong don-font (A-04): do
    lai span that, tu nao vuot rect (ngang qua rect.x1 + 2% rong -
    dung sai layout cho phep; doc qua rect.y1 + 2) thi that bai de
    lop goi giu nguyen goc thay vi viet tran."""
    rect = entry["rect"]
    sdoc = fitz.open()
    try:
        spage = sdoc.new_page(width=page.rect.width, height=page.rect.height)
        if not _write_mixed_words(spage, entry):
            return False
        # B-14 (sua hoi quy I3b): run shear (nghieng tong hop) lech
        # trai o dinh chu ~0.21*co chu - span bbox vuot rect.x0 - 2
        # du chi 0.2pt, lam moi block nghieng shear bi loai oan.
        # Layout da tru hao 0.25*size cho shear (_layout_mixed_runs)
        # nen dry-run cho phep cung muc lech ngang do (2 chieu:
        # dinh lech trai, chan lech phai).
        _scale = entry["size"] / entry["block"]["size"] if entry["block"]["size"] > 0 else 1.0
        _shear_lean = 0.0
        for _ri, _spec in enumerate(entry["run_specs"]):
            if _spec.get("shear"):
                _shear_lean = max(_shear_lean, 0.25 * max(1.0, entry["runs"][_ri]["size"] * _scale))
        tol_x = max(2.0, 0.02 * rect.width)
        # A-123: block xoay thi shear lech doc theo HUONG DOC (truc y),
        # khong phai truc x - cho phep lean tren sy0/sy1 thay vi sx0/sx1.
        _vertical = entry.get("vertical") is not None
        for b in spage.get_text("dict")["blocks"]:
            if b["type"] != 0:
                continue
            for ln in b["lines"]:
                for s in ln["spans"]:
                    sx0, sy0, sx1, sy1 = s["bbox"]
                    if _vertical:
                        if (
                            sx0 < rect.x0 - 2
                            or sx1 > rect.x1 + tol_x
                            or sy0 < rect.y0 - 2 - _shear_lean
                            or sy1 > rect.y1 + 2 + _shear_lean
                        ):
                            return False
                    elif (
                        sx0 < rect.x0 - 2 - _shear_lean
                        or sx1 > rect.x1 + tol_x + _shear_lean
                        or sy0 < rect.y0 - 2
                        or sy1 > rect.y1 + 2
                    ):
                        return False
    finally:
        try:
            sdoc.close()
        except Exception:
            pass
    return _write_mixed_words(page, entry)


def _next_block_top(blocks, blk):
    """y0 cua block nam ngay DUOI blk trong cung cot (co giao nhau theo
    truc x). Tra ve None neu blk la block cuoi cung tren trang.
    Dung de chan ban dich tran xuong block ke duoi (loi that: dich dai
    lam 2 dong chu chong len nhau). Chi xet block co giao nhau theo
    truc x nen block cot ben kia khong anh huong."""
    x0, y0, x1, y1 = blk["bbox"]
    best = None
    for o in blocks:
        if o is blk:
            continue
        ox0, oy0, ox1, oy1 = o["bbox"]
        if oy0 < y1 - 1:
            continue
        if min(x1, ox1) - max(x0, ox0) <= 0:
            continue
        if best is None or oy0 < best:
            best = oy0
    return best


def _spill_budget(y0, own_h, gap_top, base_size, page_h):
    """Ngan sach chieu cao toi da (tinh tu y0) khi muon khoang trong
    duoi de fit ban dich (A-125, theo quy tac "One line of the gap is
    never spent" cua VI): phan muon chi duoc tieu toi khi con chừa
    dung 1 dong gap. gap_top = y0 cua block ke duoi (None neu khong
    co block duoi); own_h = chieu cao o goc; 1 dong = base_size*1.2
    (pitch dong cua SDP, nhu fit_font_size). Khong co block duoi thi
    ngan sach toi day trang (khong tru du phong - day trang khong
    phai ranh giua 2 doan)."""
    if gap_top is None:
        return page_h - y0 - 2
    gap = gap_top - (y0 + own_h)
    spill = max(0.0, gap - 2 - base_size * 1.2)
    return own_h + spill


def _fit_within_gap(font, trans, rect_w, need_h, base_size, script, gap_top, y0, own_h=None):
    """Thu co nho ban dich de vua khoang trong toi block ke duoi.
    Tra ve (co_chu, dong, chieu_cao) neu vua, None neu du co toi san 10%
    van khong vua - khi do giu cach cu (tran + canh bao) chu khong
    cat mat chu (insert_textbox khong viet gi neu khong vua het).
    A-125: khi biet own_h (chieu cao o goc), khoang trong chi duoc
    tieu toi khi con chừa 1 dong (xem _spill_budget) - ban dich
    khong bao gio an het gap duoi. Khong truyen own_h thi giu cach
    cu (khong du phong) de khong doi hanh vi nguoi goi khac."""
    if own_h is not None:
        avail = _spill_budget(y0, own_h, gap_top, base_size, float("inf"))
    else:
        avail = gap_top - y0 - 2
    if need_h <= avail:
        return None
    size2, lines2, need_h2 = fit_font_size(
        font, trans, rect_w, avail, base_size, script, extra_h=0.0
    )
    if need_h2 <= avail + 0.5:
        return size2, lines2, need_h2
    return None


def _fit_to_budget(font, trans, rect_w, need_h, base_size, script, budget_h, min_size=None):
    """Co ban dich vua ngan sach chieu cao (khoang toi block ke duoi
    hoac toi day trang / day o bang). Tra ve ("ok", size, lines,
    need_h) hoac ("keep", None, None, None) neu du co toi min_size
    van khong vua - khi do GIU NGUYEN block goc thay vi viet de len
    block duoi (A-04). Khac _fit_within_gap: phan biet ro 'da vua'
    voi 'khong vua duoc'. min_size mac dinh la san 10% co goc
    (B-07: truoc day mac dinh 5.0 tuyet doi nen block 20pt bi co
    xuong toi 5pt - chu li ti doc khong duoc; user 2026-11-22 ha san
    55% -> 30% luc 14:47 roi 10% luc 15:00 de dich het 100%)."""
    if min_size is None:
        min_size = _min_size_for(base_size)
    if need_h <= budget_h:
        return "ok", None, None, None
    size2, lines2, need_h2 = fit_font_size(
        font, trans, rect_w, budget_h, base_size, script, extra_h=0.0, min_size=min_size
    )
    if need_h2 <= budget_h + 0.5:
        return "ok", size2, lines2, need_h2
    return "keep", None, None, None


def _dry_run_insert(
    sdoc, page_w, page_h, rect, text, fontsize, fontname, fontfile, lineheight=None
):
    """Thu viet len trang nhap (scratch) truoc khi redact that (A-04).
    insert_textbox la tinh toan thuan tuy theo (rect, font, text) nen
    rc tren trang nhap == rc tren trang that (da do: bang nhau tuyet
    doi). Tra ve rc (>= 0: viet duoc; < 0: khong vua het -> viet that
    se khong viet gi, phai giu goc). Trang nhap lay lai qua sdoc[0]
    moi lan (PyMuPDF vo hieu hoa Page cu khi them trang moi).
    lineheight PHAI giong het buoc viet that (cung he so) neu khong
    rc dry-run va rc that se lech nhau."""
    try:
        spage = sdoc[0]
    except Exception:
        return -1.0
    try:
        return spage.insert_textbox(
            rect,
            text,
            fontsize=fontsize,
            fontname=fontname,
            fontfile=fontfile,
            lineheight=lineheight,
        )
    except Exception:
        return -1.0


def _restore_original_text(page, entry):
    """Viet lai text GOC vao dung o cu khi viet ban dich that bai du
    da preflight (luoi an toan cuoi cung, hiem khi xay ra). Tra ve
    True neu viet duoc.

    B-02 (sua tan goc): ban cu dung font helv/hebo/heit (WinAnsi,
    khong co dau tieng Viet/CJK) + rect vua khit be ngang muc goc
    (insert_textbox can them chut rong de xuong dong) nen block 1
    dong nao cung tra rc am -> trong vinh vien. Ban moi: (1) chon
    font theo SCRIPT cua text goc (CJK -> china-s/japan/korea,
    Arabic -> DejaVu, Latin -> DejaVu/Liberation/Arial - deu co dau
    tieng Viet); (2) thu co nho dan 100% -> 10% neu chu khong vua
    be ngang - chu goc nho hon van tot hon de trang."""
    b = entry["block"]
    x0, y0, x1, y1 = entry.get("orig_rect", entry["bbox"])
    text = entry["orig_text"]
    lang = _script_lang_of_text(text)
    spec = resolve_font(lang, b.get("bold"), b.get("italic"), _is_serif_block(b))
    # A-123: block xoay thi khoi phuc goc cung phai viet xoay (viet
    # ngang vao o doc hep se cat text goc thanh nhieu manh "He/llo").
    # Viet lai tung span tai dung diem goc da ghi, morph xoay theo
    # dir cua span; chi ap dung khi tat ca span cung 1 huong xoay.
    _vdirs = {
        tuple(_sp.get("dir") or (1, 0))
        for _ln in b.get("spans", [])
        for _sp in _ln
        if _sp.get("text", "").strip()
    }
    if len(_vdirs) == 1 and _vdirs != {(1, 0)}:
        _vdir = _vdirs.pop()
        _mat = _orientation_matrix(_vdir)
        try:
            for _ln in b.get("spans", []):
                for _sp in _ln:
                    _t = _sp.get("text", "")
                    if not _t.strip():
                        continue
                    _o = _sp.get("origin") or (0, 0)
                    _pt = fitz.Point(_o[0], _o[1])
                    page.insert_text(
                        _pt,
                        _t,
                        fontsize=float(_sp.get("size") or b["size"]),
                        fontname=spec["fontname"],
                        fontfile=spec["fontfile"],
                        color=_color_tuple(_sp.get("color", 0)),
                        morph=(_pt, fitz.Matrix(_mat[0], _mat[1], _mat[2], _mat[3], 0, 0)),
                    )
            return True
        except Exception:
            return False
    rect = fitz.Rect(x0, y0 - 1, x1, y1 + 2)
    size = b["size"]
    for factor in (
        1.0,
        0.9,
        0.8,
        0.7,
        0.6,
        0.55,
        0.5,
        0.45,
        0.4,
        0.35,
        0.3,
        0.25,
        0.2,
        0.15,
        SHRINK_FLOOR,
    ):
        try:
            rc = page.insert_textbox(
                rect,
                text,
                fontsize=size * factor,
                fontname=spec["fontname"],
                fontfile=spec["fontfile"],
                color=b.get("color", (0, 0, 0)),
            )
        except Exception:
            return False
        if rc >= 0:
            return True
    return False


def _block_ref(pno, idx, kind="block"):
    """Ma dinh danh doan cho bao cao (v1.6.6 Buoc 4, V-43): bao cao
    copy duoc chi ghi MA DOAN (p0001-b002), khong ghi trich doan noi
    dung sach. User tim doan theo ma trong tab Hieu chinh. 'b' = doan
    thuong, 'c' = o bang, 's' = dong scan (OCR)."""
    tag = {"block": "b", "cell": "c", "scan": "s"}.get(kind, "b")
    return f"p{pno + 1:04d}-{tag}{idx + 1:03d}"


def _check_written_overflow(page, planned, blocks, report, pno):
    """Sau khi viet, doc lai span vua viet va do bang toa do that
    (A-19): span vuot bbox goc +2pt hoac de len block ke duoi thi bao
    'tran_khung_sau_xuat'. Day la luoi cuoi - preflight (A-04) da chan
    hau het, nhung van kiem tra vi insert that co the lech voi uoc luong."""
    try:
        out_blocks = extract_blocks(page)
    except Exception:
        return
    for entry in planned:
        # bbox goc: block thuong = bbox block; o bang = rect o (gioi
        # han tran). Khoi phuc goc dung orig_rect (vi tri text goc).
        x0, y0, x1, y1 = entry["bbox"]
        pseudo = {"bbox": entry["bbox"]}
        nxt = _next_block_top(blocks, pseudo)
        if entry["kind"] == "cell":
            # O bang: khong duoc tran xuong hang duoi du block ke co
            # xa den dau - day o la gioi han cung.
            limit_bottom = y1
        else:
            limit_bottom = (nxt - 1) if nxt is not None else page.rect.height
        # B-12 (sua tan goc): ban cu chi nhan block co DINH trung dinh
        # goc ±4pt va giao > 25% DIEN TICH BLOCK GOC - block viet bi
        # tach thanh 2 (dong tiep theo o duoi) hoac block goc cao (dien
        # tich lon) deu bi bo qua -> tran khong duoc phat hien. Ban moi
        # nhan block neu (a) giao >= 25% dien tich cua chinh no voi
        # rect da lap ke hoach (dong tiep theo trong ke hoach; block ke
        # duoi chi cham rect ~1pt o mep nen khong bi nham) hoac (b)
        # dinh nam trong/tiep giap bbox goc va giao >= 25% voi vung mo
        # rong xuong toi gioi han tran + 40pt (dong tran ra ngoai ke
        # hoach nhung bat dau trong block goc).
        _rect = entry.get("check_rect") or entry.get("rect")
        if _rect is not None:
            prx0, pry0, prx1, pry1 = _rect.x0, _rect.y0, _rect.x1, _rect.y1
        else:
            # Khong co rect ke hoach: dung chinh bbox goc (chu viet
            # phai nam trong do); vung rong y1+40 se nuot ca block ke
            # duoi vao nhan (a) -> bao tran oan.
            prx0, pry0, prx1, pry1 = x0, y0 - 1, x1, y1 + 2
        search_bottom = limit_bottom + 40
        entry_area = max((x1 - x0) * (y1 - y0), 1)
        ux1, uy1 = x0, y0
        found = False
        for ob in out_blocks:
            ox0, oy0, ox1, oy1 = ob["bbox"]
            ob_area = max((ox1 - ox0) * (oy1 - oy0), 1)
            in_plan = False
            ix0, iy0 = max(ox0, prx0), max(oy0, pry0)
            ix1, iy1 = min(ox1, prx1), min(oy1, pry1)
            if ix1 - ix0 > 0 and iy1 - iy0 > 0:
                inter = (ix1 - ix0) * (iy1 - iy0)
                if inter / ob_area >= 0.25 or inter / entry_area >= 0.25:
                    in_plan = True
            in_overflow = False
            top_ok = oy0 < y1 if entry["kind"] == "cell" else oy0 <= y1 + 2
            if top_ok:
                jx0, jy0 = max(ox0, x0 - 2), max(oy0, y0 - 2)
                jx1, jy1 = min(ox1, x1 + 2), min(oy1, search_bottom)
                if jx1 - jx0 > 0 and jy1 - jy0 > 0:
                    inter = (jx1 - jx0) * (jy1 - jy0)
                    if inter / ob_area >= 0.25 or inter / entry_area >= 0.25:
                        in_overflow = True
            if in_plan or in_overflow:
                found = True
                ux1 = max(ux1, ox1)
                uy1 = max(uy1, oy1)
        if not found:
            continue
        if ux1 > x1 + 2 or uy1 > limit_bottom + 2:
            report["failure_reasons"]["tran_khung_sau_xuat"] += 1
            report["warnings"].append(
                f"Trang {pno + 1}: bản dịch tràn sau khi viết (vượt khung gốc/khối bên dưới): "
                f"{entry.get('ref', '?')}"
            )


# ------------------------------------------------------------------ bang (A-09)
def _grid_lines(page):
    """Toa do cac duong ke doc/ngang tu drawings (de snap o bang ve
    luoi that - find_tables() tra ve o bi cat theo muc)."""
    v, h = set(), set()
    try:
        drawings = page.get_drawings()
    except Exception:
        return [], []
    for d in drawings:
        for item in d["items"]:
            if item[0] == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.x - p2.x) < 0.5 and abs(p1.y - p2.y) >= 8:
                    v.add(round(p1.x, 1))
                elif abs(p1.y - p2.y) < 0.5 and abs(p1.x - p2.x) >= 8:
                    h.add(round(p1.y, 1))
            elif item[0] == "re":
                rr = item[1]
                v.add(round(rr.x0, 1))
                v.add(round(rr.x1, 1))
                h.add(round(rr.y0, 1))
                h.add(round(rr.y1, 1))
    return sorted(v), sorted(h)


def _snap_cell(rect, vlines, hlines):
    """Snap o (bi cat theo muc) ve duong luoi that gan nhat."""
    x0, y0, x1, y1 = rect
    lx = [v for v in vlines if v <= x0 + 2]
    rx = [v for v in vlines if v >= x1 - 2]
    ty = [h for h in hlines if h <= y0 + 2]
    by = [h for h in hlines if h >= y1 - 2]
    return (
        lx[-1] if lx else x0,
        ty[-1] if ty else y0,
        rx[0] if rx else x1,
        by[0] if by else y1,
    )


def _detect_table_cells(src_page, blocks):
    """Phat hien bang co luoi bang find_tables() (A-09).
    Tra ve (cells, handled_idx):
    - cells: [{rect, text, text_bbox, redact_rects, size, bold, color,
      src_indices}] - rect la o that (snap ve luoi), text lay tu cac
      SPAN nam trong o (khong dung extract() vi no tach sai dau cham
      va co cot ao 2pt; cung khong dung block vi 1 block dict co the
      gom 2 o - vd: 'Metformin' + '850 mg' chung 1 block, tam block
      roi vao o trai).
    - handled_idx: chi so cac block co it nhat 1 span trong bang
      (khong dich rieng nua - tranh dich trung / gop 2 o thanh 1
      block; span ngoai bang cua block do (hiem) giu nguyen goc).
    Bang khong luoi: find_tables() khong tim thay -> di duong block
    thuong (buoc 2 chia theo khe trang chua lam, xem U-05)."""
    try:
        if len(src_page.get_drawings()) < 4:
            return [], set()
        tables = src_page.find_tables().tables
    except Exception:
        return [], set()
    if not tables:
        return [], set()
    vlines, hlines = _grid_lines(src_page)
    # Danh sach span phang: (span, block_idx, block) - dung chi so
    # lam dinh danh on dinh (khong dung id()).
    flat = []
    for i, b in enumerate(blocks):
        for line in b.get("spans", []):
            for sp in line:
                flat.append((sp, i, b))
    if not flat:
        return [], set()
    cells, consumed = [], set()
    for t in tables:
        try:
            rows = t.extract()
        except Exception:
            continue
        if len(rows) < 2:
            continue
        ncols = len(rows[0]) if rows else 0
        if ncols < 2 or len(t.cells) != len(rows) * ncols:
            continue
        for ri, row in enumerate(rows):
            for ci in range(len(row)):
                crect = t.cells[ri * ncols + ci]
                srect = _snap_cell(crect, vlines, hlines)
                if srect[2] - srect[0] < 4 or srect[3] - srect[1] < 4:
                    continue  # cot ao 2pt hoac o suy bien
                inside = []
                for si, (sp, _bi, _b) in enumerate(flat):
                    sx0, sy0, sx1, sy1 = sp["bbox"]
                    cx, cy = (sx0 + sx1) / 2, (sy0 + sy1) / 2
                    if srect[0] - 1 <= cx <= srect[2] + 1 and srect[1] - 1 <= cy <= srect[3] + 1:
                        inside.append(si)
                if not inside:
                    continue
                inside.sort(key=lambda si: (flat[si][0]["bbox"][1], flat[si][0]["bbox"][0]))
                text = " ".join(flat[si][0]["text"] for si in inside)
                if not text.strip():
                    continue
                sizes = sorted(flat[si][0]["size"] for si in inside)
                size = sizes[len(sizes) // 2]
                bold = any(flat[si][0]["bold"] for si in inside)
                longest = max(inside, key=lambda si: len(flat[si][0]["text"]))
                color = flat[longest][2]["color"]
                tb = (
                    min(flat[si][0]["bbox"][0] for si in inside),
                    min(flat[si][0]["bbox"][1] for si in inside),
                    max(flat[si][0]["bbox"][2] for si in inside),
                    max(flat[si][0]["bbox"][3] for si in inside),
                )
                cells.append(
                    {
                        "rect": srect,
                        "text": text,
                        "text_bbox": tb,
                        "redact_rects": [tuple(flat[si][0]["bbox"]) for si in inside],
                        "size": size,
                        "bold": bold,
                        "color": color,
                        "src_indices": sorted({flat[si][1] for si in inside}),
                        # fix45: font goc (so ky tu) de chon font co chan
                        "src_fonts": [
                            (flat[si][0]["font"], len(flat[si][0]["text"].strip())) for si in inside
                        ],
                    }
                )
                consumed.update(inside)
    handled = set()
    for i, b in enumerate(blocks):
        spans_i = [si for si, (_sp, bi, _b) in enumerate(flat) if bi == i]
        if spans_i and any(si in consumed for si in spans_i):
            handled.add(i)
    return cells, handled


# ------------------------------------------------------------------ dich trang text
# Do trung thuc (v1.6.6): moi khoi dich bang mo hinh OFFLINE deu ghi canh bao
# nay vao bao cao QA / hop xem loi -> trang KHONG duoc tinh "xong 100%" va
# GUI tu dich lai online khi dich vu tro lai. Offline khong bao gio la ban
# cuoi am tham.
OFFLINE_MARK = "dịch offline — nên dịch lại online"


def offline_count(translator):
    """Tong so doan da tra ve ban dich offline (ca translator boc ngoai
    nhu handoff: dem them o .fallback)."""
    n = getattr(translator, "offline_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "offline_count", 0) or 0
    return n if isinstance(n, int) else 0


def _translate_one(translator, text, src, dst, glossary, specialty, report=None, where=None):
    before = offline_count(translator)
    if hasattr(translator, "translate_paragraph"):
        out = translator.translate_paragraph(text, src, dst, glossary, specialty)
    else:
        out = translator.translate_text(text, src, dst, glossary, specialty)
    if report is not None and offline_count(translator) > before:
        report["offline_blocks"] = report.get("offline_blocks", 0) + 1
        report["warnings"].append(f"{where or 'Đoạn'}: {OFFLINE_MARK}")
    return out


def _prefetch_page(translator, texts, src, dst, glossary, specialty):
    """fix45 (port VI translate_many): lay truoc ban dich Google cho CA TRANG
    trong it request nhat. Chi la toi uu - loi bat ky -> bo qua im (duong
    tung dong xu ly va bao loi day du nhu cu)."""
    fn = getattr(translator, "prefetch_google", None)
    if fn is None:
        return 0
    try:
        return fn([t for t in texts if t and t.strip()], src, dst, glossary, specialty)
    except Exception as e:  # noqa: BLE001
        log_event("INFO", "E-TR-01", f"Lay truoc ca trang loi - dich tung dong: {type(e).__name__}")
        return 0


# ------------------------------------------------------------------ fix45 digital_b
# Bo cuc "giong goc nhat" cho trang co lop chu (user 2026-11-24 14:37:
# "chon cach giong ban goc nhat" + "Dung de pha vo bo cuc"). Ba phan, moi
# phan loi -> quay ve hanh vi cu (A: co chu trong khung goc):
#  1) Header/footer chay (ten chuong/tap chi + so trang o dai tren/duoi
#     trang) GIU NGUYEN nhu VI-Translate (VI dung lop "abandon" cua mo hinh
#     DocLayout; ta dung luat hinh hoc, khong can mo hinh).
#  2) Gop cac dong cua 1 doan bi PyMuPDF tach thanh tung block 1 dong
#     (cung font/co/mau/le trai, buoc dong deu) - ban dich chay lai trong
#     ca vung doan thay vi moi dong phai vua 1 dong goc.
#  3) Arm M: vua ban dich bang do THAT (dry-run insert_textbox + doc lai
#     bbox), giu buoc dong goc va baseline dong dau goc; chi duoc mo rong
#     sang phai trong cot (dai trong) va xuong duoi khi BEN DUOI TRONG COT
#     KHONG CON PHAN TU NAO (khong an vao khoang cach giua 2 doan / doan
#     va hinh / bang / cong thuc), toi da toi day vung chu cua trang
#     (header/footer la gioi han). Khong vua -> A nhu cu.
_PAGE_NUM_RE = re.compile(r"(^|\s)(\d{1,4}|[ivxlcdm]{1,7})(\s|$)", re.I)
_LIST_START_RE = re.compile(r"^\s*([•\u2022\u25cf\u25aa\-–—*]|\(?\d{1,3}[.)]|\(?[a-z][.)])\s")
HF_BAND = 0.10  # dai tren/duoi trang (ty le chieu cao) cho header/footer chay


def _norm_hf(text):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text or "").strip().lower())


def _body_size(blocks):
    """Co chu than bai: trung vi co chu theo so ky tu."""
    acc = []
    for b in blocks:
        acc.extend([b["size"]] * max(1, min(len(b["text"]), 2000) // 20))
    acc.sort()
    return acc[len(acc) // 2] if acc else 10.0


def _hf_candidate(bbox, text, size, nlines, page_h, body):
    x0, y0, x1, y1 = bbox
    if nlines > 1 or len(text) > 100 or len(text.split()) > 15:
        return False
    if not (y1 <= page_h * HF_BAND or y0 >= page_h * (1 - HF_BAND)):
        return False
    return size <= body * 1.15


def _neighbour_band_texts(src_page, span=2):
    """Text dai tren/duoi cua cac trang lan can (chuan hoa so -> #)."""
    out = set()
    doc = src_page.parent
    pno = src_page.number
    for q in range(max(0, pno - span), min(len(doc), pno + span + 1)):
        if q == pno:
            continue
        pg = doc[q]
        h = pg.rect.height
        for x in pg.get_text("blocks"):
            if x[6] != 0 or not x[4].strip():
                continue
            if x[3] <= h * HF_BAND or x[1] >= h * (1 - HF_BAND):
                out.add(_norm_hf(x[4]))
    return out


def _running_header_idx(src_page, blocks):
    """Chi so cac block la header/footer chay. Van DICH (user 15:37) - chi
    dung de: tach manh (so trang dung nguyen), viet trong dung dai header,
    va loai khoi ranh cot / day vung chu cua arm M.
    Dieu kien: 1 dong ngan o dai 10% tren/duoi trang, co chu khong lon hon
    than bai 15%, VA (co so trang o dau/cuoi HOAC lap lai o trang lan can
    HOAC co chu nho hon than bai)."""
    page_h = src_page.rect.height
    body = _body_size(blocks)
    cands = [
        i
        for i, b in enumerate(blocks)
        if _hf_candidate(b["bbox"], b["text"], b["size"], _visual_lines(b), page_h, body)
    ]
    if not cands:
        return set()
    near = None
    res = set()
    for i in cands:
        b = blocks[i]
        t = b["text"].strip()
        words = t.split()
        if words and (
            _PAGE_NUM_RE.fullmatch(" " + words[0] + " ") or _PAGE_NUM_RE.fullmatch(" " + words[-1] + " ")
        ):
            res.add(i)
            continue
        if b["size"] <= body * 0.9:
            res.add(i)
            continue
        if near is None:
            near = _neighbour_band_texts(src_page)
        if _norm_hf(t) in near:
            res.add(i)
    return res


def _visual_lines(b):
    """So dong NHIN THAY (baseline khac nhau > 1pt); PyMuPDF co the tach 1
    dong thanh nhieu 'line' (vd: ten chuong ... so trang)."""
    ys = sorted(_line_baselines(b))
    n = 0
    last = None
    for y in ys:
        if last is None or y - last > 1.0:
            n += 1
            last = y
    return max(n, 1)


def _line_baselines(b):
    out = []
    for ln in b.get("spans") or []:
        if ln:
            o = ln[0].get("origin") or (0, 0)
            out.append(float(o[1]))
    return out


def _block_pitch(b):
    """Buoc dong goc (pt) cua block nhieu dong, None neu 1 dong."""
    ys = _line_baselines(b)
    d = sorted(y2 - y1 for y1, y2 in zip(ys, ys[1:]) if y2 - y1 > 0)
    return d[len(d) // 2] if d else None


def _join_line_text(text, part):
    """Noi text dong ke (giong extract_blocks: xu ly gach noi cuoi dong)."""
    stem = text.rstrip()
    part = part.lstrip()
    if stem.endswith("-"):
        m = re.search(r"([A-Za-zÀ-ỹ]+)-$", stem)
        if m and m.group(1).lower() not in HYPHEN_KEEP_FIRST:
            return stem[:-1] + part
        return stem + part
    return stem + " " + part


def _page_obstacles(src_page, blocks, table_cells, f_regions):
    """Moi phan tu KHONG duoc de len: block chu, o bang, hinh ve vector,
    anh, vung cong thuc. Tra ve list (rect, kind, ref)."""
    obs = [(fitz.Rect(b["bbox"]), "text", id(b)) for b in blocks]
    for c in table_cells:
        obs.append((fitz.Rect(c["rect"]), "cell", None))
    try:
        for d in src_page.get_drawings():
            r = fitz.Rect(d["rect"])
            if r.width < 1:
                r.x0, r.x1 = r.x0 - 0.5, r.x1 + 0.5
            if r.height < 1:
                r.y0, r.y1 = r.y0 - 0.5, r.y1 + 0.5
            obs.append((r, "drawing", None))
    except Exception:
        pass
    try:
        for im in src_page.get_image_info():
            obs.append((fitz.Rect(im["bbox"]), "image", None))
    except Exception:
        pass
    for r in f_regions or []:
        obs.append((fitz.Rect(r), "formula", None))
    return obs


def _merge_paragraph_lines(blocks, skip_idx, obstacles):
    """Gop cac block 1-dong lien tiep cua CUNG 1 doan (PyMuPDF tach doan
    leading rong thanh tung block 1 dong). Tra ve (blocks_moi, map_cu_moi).
    Chi gop khi: cung font/co/mau, le trai lech <= 1.5pt, chi dong ngang,
    buoc baseline deu (+-0.6pt, <= 1.8x co chu), khe giua 2 dong < 0.5x co
    chu, dong truoc khong ket thuc cau ngan (<75% rong doan), dong sau
    khong bat dau bang dau dong liet ke, va KHONG co phan tu nao khac nam
    trong vung gop."""

    def _ok(i, b):
        if i in skip_idx or not b.get("spans"):
            return False
        if any(tuple(sp.get("dir") or (1, 0)) != (1, 0) for ln in b["spans"] for sp in ln):
            return False
        return not (is_number_only(b["text"]) or is_math_block(b))

    groups = []  # list of list of old idx
    for i, b in enumerate(blocks):
        if groups and _ok(i, b) and _ok(groups[-1][-1], blocks[groups[-1][-1]]):
            g = groups[-1]
            p = blocks[g[-1]]
            first = blocks[g[0]]
            ok = (
                b["font"] == first["font"]
                and abs(b["size"] - first["size"]) <= 0.1
                and tuple(b["color"]) == tuple(first["color"])
                and abs(b["bbox"][0] - first["bbox"][0]) <= 1.5
            )
            if ok:
                yb, yp = _line_baselines(b), _line_baselines(p)
                ok = bool(yb and yp)
            if ok:
                delta = yb[0] - yp[-1]
                pitch = _block_pitch({"spans": sum((blocks[k]["spans"] for k in g), [])})
                if pitch is None:
                    pitch = _block_pitch(b)
                size = first["size"]
                gap = b["bbox"][1] - p["bbox"][3]
                ok = 0 < delta <= 1.8 * size and gap < 0.5 * size
                if ok and pitch is not None:
                    ok = abs(delta - pitch) <= 0.6
            if ok:
                widths = [blocks[k]["bbox"][2] - blocks[k]["bbox"][0] for k in g]
                pw = p["bbox"][2] - p["bbox"][0]
                if re.search(r"[.!?:]['\")\]]?$", p["text"].strip()) and pw < 0.75 * max(widths):
                    ok = False
                if _LIST_START_RE.match(b["text"]):
                    ok = False
            if ok:
                u = fitz.Rect(first["bbox"]) | fitz.Rect(b["bbox"])
                for k in g:
                    u |= fitz.Rect(blocks[k]["bbox"])
                members = {id(blocks[k]) for k in g} | {id(b)}
                for r, kind, ref in obstacles:
                    if kind == "text" and ref in members:
                        continue
                    if (r & u).get_area() > 0.5:
                        ok = False
                        break
            if ok:
                g.append(i)
                continue
        groups.append([i])
    new_blocks, mapping = [], {}
    for g in groups:
        for k in g:
            mapping[k] = len(new_blocks)
        if len(g) == 1:
            new_blocks.append(blocks[g[0]])
            continue
        parts = [blocks[k] for k in g]
        text = parts[0]["text"]
        for q in parts[1:]:
            text = _join_line_text(text, q["text"])
        nb = dict(parts[0])
        nb["text"] = re.sub(r"\s+", " ", text).strip()
        nb["bbox"] = (
            min(q["bbox"][0] for q in parts),
            min(q["bbox"][1] for q in parts),
            max(q["bbox"][2] for q in parts),
            max(q["bbox"][3] for q in parts),
        )
        nb["spans"] = [ln for q in parts for ln in q["spans"]]
        nb["bold"] = any(q["bold"] for q in parts)
        nb["italic"] = any(q["italic"] for q in parts)
        nb["merged_lines"] = len(g)
        new_blocks.append(nb)
    return new_blocks, mapping


def _column_right(b, blocks, split, skip=()):
    """Mep phai cot cua block: max x1 cac doan NHIEU DONG cung le trai
    (+-2pt). Block rong hon moi doan cung le (tieu de trai 2 cot) thi lay
    mep phai vung chu cua trang. Trang 2 cot thi khong vuot ranh cot."""
    x0 = b["bbox"][0]
    body = [o for i, o in enumerate(blocks) if i not in skip]
    cands = [o["bbox"][2] for o in body if _visual_lines(o) >= 2 and abs(o["bbox"][0] - x0) <= 2]
    if cands and b["bbox"][2] > max(cands) + 2:
        cands = [o["bbox"][2] for o in body]
    right = max(cands + [b["bbox"][2]])
    if split is not None and x0 < split and b["bbox"][2] <= split:
        right = min(right, max(b["bbox"][2], split - 6))
    return right


# Arm M cho doan NHIEU DONG (mo rong phai trong cot + xuong khoang trong
# duoi cung cot). Tat mac dinh: do 2026-11-24 cho thay giu khung goc giong
# ban goc hon (IoU, SSIM, muc ngoai khung); dong don (tieu de, nhan) van
# duoc mo rong khi A phai co < 60%.
M_EXPAND_PARAGRAPHS = False
# S-consistent: 1 co chu chung cho moi nhom kieu tren 1 trang (co nho
# nhat vua trong nhom). Mac dinh True - ship trong arm S.
SHARED_SIZE = True


def _split_hf_segments(b):
    """Tach block header/footer 1 dong thanh cac manh cach nhau > 2x co
    chu (vd 'Antimicrobial Therapy' ...... '287'). Khong tach -> [b]."""
    lines = [ln for ln in (b.get("spans") or []) if ln and any(s.get("text", "").strip() for s in ln)]
    if len(lines) < 2 or not all(s.get("bbox") for ln in lines for s in ln):
        return [b]

    def lb(ln):
        r = fitz.Rect()
        for sp in ln:
            r |= fitz.Rect(sp["bbox"])
        return r

    lines.sort(key=lambda ln: lb(ln).x0)
    segs = [[lines[0]]]
    for ln in lines[1:]:
        if lb(ln).x0 - lb(segs[-1][-1]).x1 > 2 * float(b.get("size") or 10):
            segs.append([ln])
        else:
            segs[-1].append(ln)
    if len(segs) < 2:
        return [b]
    out = []
    for sg in segs:
        r = fitz.Rect()
        for ln in sg:
            r |= lb(ln)
        nb = dict(b)
        nb["bbox"] = (r.x0, r.y0, r.x1, r.y1)
        nb["spans"] = sg
        nb["text"] = " ".join("".join(sp.get("text", "") for sp in ln).strip() for ln in sg)
        out.append(nb)
    return out


def _hf_region(b, obstacles, text_right):
    """Mep phai duoc phep cua 1 manh header/footer: toi phan tu ke tiep
    trong cung dai (tru 2x co chu), khong qua mep phai vung chu."""
    x0, y0, x1, y1 = b["bbox"]
    gap = 2 * float(b.get("size") or 10)
    right = max(x1, text_right)
    for r, _k, ref in obstacles:
        if ref == id(b):
            continue
        if r.y1 > y0 + 0.5 and r.y0 < y1 - 0.5 and r.x0 >= x1 - 0.5:
            right = min(right, r.x0 - gap)
    return max(x1, right)


def _m_region(b, blocks, obstacles, split, bottom_limit, hf_rects):
    """Vung duoc phep viet cua arm M cho block b: (x1_cho_phep, day_cho_phep).
    - Mo rong phai toi mep cot chi khi dai [x1, mep cot] x [y0, y1] trong.
    - Mo rong xuong chi khi duoi block TRONG COT khong co phan tu nao
      (strict: khong an vao khoang giua 2 phan tu); gioi han = day vung chu
      cua trang (bottom_limit) va tren header/footer 2 dong.
    - Block nam trong 1 khung/nen vector: khong vuot khung (giu le trong).
    Moi ngoai le -> nguoi goi dung A."""
    x0, y0, x1, y1 = b["bbox"]
    me = id(b)
    others = [(r, k) for r, k, ref in obstacles if not (k == "text" and ref == me)]
    # khung/nen chua block
    box = None
    for r, k in others:
        if k in ("drawing", "image", "cell") and r.x0 <= x0 + 0.5 and r.y0 <= y0 + 0.5 and r.x1 >= x1 - 0.5 and r.y1 >= y1 - 0.5:
            if box is None or r.get_area() < box.get_area():
                box = r
    xr = x1
    hf_i = {i for i, o in enumerate(blocks) if fitz.Rect(o["bbox"]) in hf_rects}
    cr = _column_right(b, blocks, split, hf_i)
    if box is not None:
        cr = min(cr, box.x1 - max(1.0, x0 - box.x0))
    if cr > x1 + 1:
        strip = fitz.Rect(x1 + 0.5, y0, cr, y1)
        if not any((r & strip).get_area() > 0 for r, k in others if r != box):
            xr = cr
    # day
    bottom = y1
    below = [
        r for r, k in others
        if r != box and min(xr, r.x1) - max(x0, r.x0) > 0 and r.y1 > y1 - 0.5
        and not any((r & h).get_area() > 0 for h in hf_rects)
    ]
    if not below:
        lim = bottom_limit
        for h in hf_rects:  # header/footer phia duoi: chua 2 dong
            if h.y0 > y1:
                lim = min(lim, h.y0 - 2 * b["size"])
        if box is not None:
            lim = min(lim, box.y1 - max(1.0, y0 - box.y0))
        bottom = max(y1, lim)
    return xr, bottom


def _body_bottom_limit(src_page, blocks, hf_idx):
    """Day vung chu cua trang: max day than bai o cac trang lan can (sach
    that co vung chu co dinh); khong co trang lan can co chu thi lay le
    duoi = le tren (doi xung)."""
    page_h = src_page.rect.height
    own = [b["bbox"][3] for i, b in enumerate(blocks) if i not in hf_idx]
    best = max(own) if own else 0.0
    doc = src_page.parent
    pno = src_page.number
    seen = False
    for q in range(max(0, pno - 3), min(len(doc), pno + 4)):
        if q == pno:
            continue
        pg = doc[q]
        h = pg.rect.height
        ys = [
            x[3]
            for x in pg.get_text("blocks")
            if x[6] == 0 and x[4].strip() and not (x[1] >= h * (1 - HF_BAND) and len(x[4]) <= 100)
            and not (x[3] <= h * HF_BAND and len(x[4]) <= 100)
        ]
        if ys:
            seen = True
            best = max(best, max(ys))
    if not seen:
        tops = [b["bbox"][1] for b in blocks]
        if tops:
            best = max(best, page_h - min(tops))
    return min(best, page_h - 2)


def _fit_exact(font, spec, trans, x0, x1, baseline0, bottom, base_size, ratio, script,
               min_size, top_min):
    """Co chu LON NHAT (<= co goc, buoc 0.25pt) ma ban dich vua vung
    [x0,x1] x [baseline0 - asc*s, bottom] voi buoc dong ratio*s, kiem bang
    insert_textbox THAT tren trang nhap rieng + doc lai bbox chu da viet.
    Tra ve (size, rect, lineheight) hoac None."""
    asc = font.ascender or 0.9
    desc = abs(font.descender or 0.2)
    lh = ratio / asc
    s = base_size
    while s >= min_size - 1e-6:
        if script == "latin" and max(
            (font.text_length(w, s) for w in trans.split()), default=0
        ) > x1 - x0:
            s -= 0.25  # 1 tu rong hon cot: khong cat doi tu (B-04) -> nho hon / A
            continue
        lines = wrap_text(font, trans, x1 - x0, s, script)
        # Mep tren chu = mep tren block goc - 1pt (cung quy uoc voi A, khoa
        # boi test_export_layout B2/E6-E8); baseline0 chi con dung cho M
        # vung hon hop.
        top = top_min
        need = top + (asc + (len(lines) - 1) * ratio + desc) * s
        if need <= bottom + 0.5:
            # Rect cao du (insert_textbox doi lineheight*co cho dong dau);
            # gioi han that la bbox chu DO LAI ben duoi (<= bottom).
            rect = fitz.Rect(x0, top, x1 + 0.5, bottom + 1 + 2 * s)
            sd = fitz.open()
            try:
                sp = sd.new_page(width=max(x1 + 50, 600), height=max(bottom + 50, 900))
                rc = sp.insert_textbox(rect, trans, fontsize=s, fontname=spec["fontname"],
                                       fontfile=spec["fontfile"], lineheight=lh)
                if rc >= 0:
                    u = fitz.Rect()
                    first = None
                    for blk in sp.get_text("dict")["blocks"]:
                        for ln in blk.get("lines", []):
                            u |= fitz.Rect(ln["bbox"])
                            if first is None and ln["spans"]:
                                first = ln["spans"][0]["origin"][1]
                    # insert_textbox dat baseline dau o lineheight*asc*co duoi
                    # mep rect: keo rect len de baseline dau = baseline goc
                    # (khong de dong dau tut xuong khi lineheight > 1).
                    dy = (first - (top + asc * s)) if first is not None else 0.0
                    if dy > 0.05:
                        rect = fitz.Rect(rect.x0, rect.y0 - dy, rect.x1, rect.y1 - dy)
                        u = fitz.Rect(u.x0, u.y0 - dy, u.x1, u.y1 - dy)
                    if (not u.is_empty and u.x0 >= x0 - 1 and u.x1 <= x1 + 1.5
                            and u.y1 <= bottom + 1.5):
                        return round(s, 2), rect, lh, fitz.Rect(x0, top, x1, u.y1 + 1)
            finally:
                sd.close()
        s -= 0.25
    return None


def _plan_m(font, spec, trans, b, a_size, script, lang, ctx):
    """Arm M cho 1 block thuong (don font): tra ve (size, rect, lineheight,
    x1_moi, rect_kiem_tra) neu co chu >= co chu cua A, nguoc lai None (giu A).
    rect_kiem_tra = vung chu DO DUOC (rect viet cao hon de insert_textbox du
    cho dong dau) - dung cho kiem tra tran sau khi viet."""
    x0, y0, x1, y1 = b["bbox"]
    base_size = b["size"]
    ys = _line_baselines(b)
    if not ys:
        return None
    # Dong don (tieu de, nhan, cau ngan): giu 1 dong nhu goc neu A con
    # >= 60% co goc (giu so dong + vi tri; font du phong rong hon lam A
    # ~73% o test E6-E8); chi khi A co manh (vd tieu de bang con 45%) moi
    # mo rong / xuong dong.
    if b.get("running_hf"):
        # Header/footer: chi mo sang phai trong dung dai header toi phan tu
        # ke tiep (vd so trang) - cach 2x co chu; KHONG xuong dong duoi dai.
        xr, bottom = _hf_region(b, ctx["obstacles"], ctx.get("text_right", x1)), y1
    elif _visual_lines(b) == 1 and a_size >= 0.6 * base_size:
        return None
    elif _visual_lines(b) > 1 and not M_EXPAND_PARAGRAPHS:
        # Doan nhieu dong: giu dung khung goc (do that + buoc dong goc) -
        # do do 2026-11-24: mo rong doan xuong khoang trong lam IoU/SSIM
        # kem hon (raw/table_all.md), chi tang co chu ~2-3%.
        xr, bottom = x1, y1
    else:
        xr, bottom = _m_region(b, ctx["blocks"], ctx["obstacles"], ctx["split"], ctx["bottom"],
                               ctx["hf_rects"])
    asc = font.ascender or 0.9
    desc = abs(font.descender or 0.2)
    rmin = asc * VI_LINEHEIGHT if lang == "vi" else asc + desc
    pitch = _block_pitch(b)
    ratios = [max(rmin, pitch / base_size)] if pitch else [rmin]
    if ratios[0] > rmin + 1e-6:
        ratios.append(rmin)
    fits = []
    for r in ratios:
        # baseline dong dau = baseline goc; khong de dinh chu vuot y0 goc.
        f = _fit_exact(font, spec, trans, x0, xr, ys[0], bottom, base_size, r, script, a_size,
                       top_min=y0 - 1)
        if f is not None:
            fits.append(f)
            if f[0] >= base_size:
                break
    if not fits:
        return None
    best = fits[0]
    # Buoc dong goc la uu tien; chi dung buoc dong chat khi chu to hon >5%.
    if len(fits) > 1 and fits[1][0] > best[0] * 1.05:
        best = fits[1]
    if best[0] < a_size:
        return None
    return best[0], best[1], best[2], xr, best[3]

# ------------------------------------------------------------------ fix45 digital_b
# Cong thuc noi dong "phat lai glyph" (y tuong tu VI-Translate converter:
# cong thuc noi dong -> {vN}, ve lai glyph goc dung vi tri tuong doi; ta
# KHONG port pdfinterp/receive_layout ~3000 dong ma ve lai bang font cua
# app). Nguyen tu (atom) = bien nghieng ngan (C, k, CL), ky hieu toan/Hy
# Lap, va chi so tren/duoi (span co nho + lech baseline) gan vao ky tu
# truoc. Moi atom -> __SDFn__ khi dich; khi viet, ve lai tung manh cua
# atom voi CO va DO LECH BASELINE TUONG DOI cua ban goc (giu C₀, t½, V_d,
# λz). Loi o bat ky buoc nao -> duong cu (khoi phuc cong thuc dang chu
# thuong), khong bao gio de trang.
_ATOM_TOKEN_RE = re.compile(r"__SDF(\d+)__")


def _inline_atoms(block):
    """Tach block thanh prose + atom. Tra ve (send_text, atoms) hoac None
    neu block khong co atom co chi so/bien nghieng (de duong cu xu ly).
    atoms[i] = {"text": chu thuong, "parts": [(text, italic, bold, size_rel, dy_rel)]}."""
    spans = block.get("spans")
    if not spans:
        return None
    base = float(block.get("size") or 0) or 10.0
    if _dominant_style(block)[1]:
        return None  # doan nghieng ca doan: bien nghieng khong phan biet duoc
    items = []  # (kind, text|atom)
    atoms = []
    has_script = False
    has_prose = False

    def _new_atom(text, sp, dy):
        atoms.append(
            {
                "text": text,
                "parts": [(text, bool(sp.get("italic")), bool(sp.get("bold")),
                           float(sp.get("size") or base) / base, dy / base)],
                "y": dy,
            }
        )
        items.append(("a", len(atoms) - 1))

    for li, line in enumerate(spans):
        if not line:
            continue
        line_base = None
        for sp in line:
            if float(sp.get("size") or base) >= base * 0.85:
                line_base = float((sp.get("origin") or (0, 0))[1])
                break
        if line_base is None:
            return None
        for sp in line:
            txt = sp.get("text", "")
            if not txt:
                continue
            core = txt.strip()
            size = float(sp.get("size") or base)
            dy = float((sp.get("origin") or (0, line_base))[1]) - line_base
            lead = txt[: len(txt) - len(txt.lstrip())]
            script = size <= base * 0.85 and core and len(core) <= 4 and " " not in core
            if script and items:
                # chi so tren/duoi: gan vao atom truoc, hoac tach tu cuoi cua prose truoc
                if items[-1][0] == "a" and not lead:
                    a = atoms[items[-1][1]]
                    a["text"] += core
                    a["parts"].append((core, bool(sp.get("italic")), bool(sp.get("bold")),
                                       size / base, (dy - a["y"]) / base))
                    has_script = True
                    continue
                if items[-1][0] == "p" and not lead:
                    # chi lay ca TU ngan (<= 4 ky tu) lam goc; khong cat doi
                    # 1 tu dai (vd: chu thich "studies¹") -> duong cu.
                    m = re.search(r"(?:^|[^A-Za-z0-9\u0370-\u03ff])([A-Za-z0-9\u0370-\u03ff]{1,4})$",
                                  items[-1][1])
                    if m:
                        stem = items[-1][1][: m.start(1)]
                        items[-1] = ("p", stem)
                        _new_atom(m.group(1), {"italic": False, "bold": False, "size": base}, 0.0)
                        a = atoms[-1]
                        a["parts"].append((core, bool(sp.get("italic")), bool(sp.get("bold")),
                                           size / base, dy / base))
                        has_script = True
                        continue
                return None
            is_var = bool(
                sp.get("italic")
                and core
                and " " not in core
                and (
                    (len(core) == 1 and core.isalpha())
                    or (len(core) <= 3 and core.isalpha() and core[0].isupper())
                )
            )
            if core and (is_var or _is_formula_span(sp)):
                if lead or (items and items[-1][0] == "p" and items[-1][1].endswith(" ")):
                    items.append(("p", " "))
                _new_atom(core, sp, dy)
                tail = txt[len(lead) + len(core):]
                if tail:
                    items.append(("p", tail))
                continue
            if any(c.isalpha() for c in txt):
                has_prose = True
            items.append(("p", txt))
        if li < len(spans) - 1:
            items.append(("p", " "))
    if not atoms or not has_prose or not has_script:
        return None
    send = ""
    for kind, v in items:
        send += f" __SDF{v}__ " if kind == "a" else v
    send = re.sub(r"\s+", " ", send).strip()
    return send, atoms


def _atom_tokens(trans_ph, atoms):
    """Tach ban dich (con placeholder) thanh tu; moi tu = list manh
    ("w", chu) / ("a", chi_so). None neu placeholder hong (thieu/thua/lap)."""
    seen = []
    words = []
    for w in trans_ph.split():
        parts = []
        pos = 0
        for m in _ATOM_TOKEN_RE.finditer(w):
            if m.start() > pos:
                parts.append(("w", w[pos:m.start()]))
            k = int(m.group(1))
            if k >= len(atoms):
                return None
            seen.append(k)
            parts.append(("a", k))
            pos = m.end()
        if pos < len(w):
            parts.append(("w", w[pos:]))
        words.append(parts)
    if sorted(seen) != list(range(len(atoms))):
        return None
    return words


def _atom_fonts(atoms, dst, serif, fallback_text_font):
    """Font cho tung manh atom (nghieng/dam theo goc). Thieu glyph -> font
    du phong; khong co -> None (bo duong atom)."""
    res = []
    for a in atoms:
        fl = []
        for text, ital, bold, _sr, _dy in a["parts"]:
            spec = resolve_font(dst, bold, ital, serif)
            font = make_font(spec)
            if _missing_glyph_chars(font, text):
                spec, font = _fallback_font_for(text, dst, bold, ital)
                if spec is None:
                    return None
            if spec.get("shear"):
                return None
            fl.append((spec, font))
        res.append(fl)
    return res


def _layout_atoms(words, atoms, afonts, font, size, width):
    """Xep tu vao dong theo be rong. Tra ve list dong; dong = list
    (x, kind, payload) voi payload = chu (w) hoac chi so atom (a)."""
    sp_w = font.text_length(" ", size)

    def part_w(kind, v):
        if kind == "w":
            return font.text_length(v, size)
        return sum(f.text_length(p[0], size * p[3]) for p, (_s, f) in zip(atoms[v]["parts"], afonts[v]))

    lines, cur, x = [], [], 0.0
    for parts in words:
        ww = sum(part_w(k, v) for k, v in parts)
        if cur and x + sp_w + ww > width:
            lines.append(cur)
            cur, x = [], 0.0
        if cur:
            x += sp_w
        for k, v in parts:
            cur.append((x, k, v))
            x += part_w(k, v)
    if cur:
        lines.append(cur)
    return lines


def _draw_atoms(page, entry):
    """Viet ban dich co atom (tung tu + tung manh atom). True neu viet het."""
    spec, size, x0 = entry["spec"], entry["size"], entry["rect"].x0
    color = entry["block"].get("color", (0, 0, 0))
    y = entry["baseline0"]
    try:
        for line in entry["atom_lines"]:
            prev_end = None
            for x, kind, v in line:
                if kind == "w":
                    t = v
                    px = x0 + x
                    if prev_end is not None and x - prev_end > 0.5:
                        t, px = " " + v, x0 + prev_end
                    page.insert_text((px, y), t, fontsize=size, fontname=spec["fontname"],
                                     fontfile=spec["fontfile"], color=color)
                    prev_end = x + make_font(spec).text_length(v, size)
                else:
                    cx = x0 + x
                    for (t, _i, _b, sr, dyr), (aspec, afont) in zip(
                        entry["atoms"][v]["parts"], entry["atom_fonts"][v]
                    ):
                        page.insert_text((cx, y + dyr * size), t, fontsize=size * sr,
                                         fontname=aspec["fontname"], fontfile=aspec["fontfile"],
                                         color=color)
                        cx += afont.text_length(t, size * sr)
                    prev_end = cx - x0
            y += entry["pitch"]
        return True
    except Exception:
        return False


def _shrink_entry(entry, s):
    """Thu nho entry da lap ke hoach xuong co s (co chung cua nhom kieu
    tren trang). Baseline dau + le trai khong doi; rect giu nguyen
    (noi dung chi chiem it cho hon - kiem tra tran ben duoi van dung).
    Tra ve True neu xong (False -> giu nguyen entry)."""
    try:
        if s >= entry["size"] - 1e-6 or s < 1.0:
            return True
        if entry.get("atoms"):
            words = _atom_tokens(entry.get("trans_ph", ""), entry["atoms"])
            font = make_font(entry["spec"])
            entry["atom_lines"] = _layout_atoms(
                words, entry["atoms"], entry["atom_fonts"], font, s,
                entry["rect"].x1 - entry["rect"].x0,
            )
            entry["baseline0"] = entry["rect"].y0 + 1 + (font.ascender or 0.9) * s
            entry["pitch"] = (entry["pitch"] / entry["size"]) * s
        elif entry.get("mixed"):
            # Block hon hop kieu: _fit_mixed_runs da dua tren tung run;
            # thu nho sau khi lap se lech layout -> khong thu nho o pass
            # nay (giu co rieng). Hiem gap trong fixture (chu yeu prose
            # don kieu) nen nhom van deu.
            return False
        entry["size"] = s
        return True
    except Exception:
        return False


def _plan_atoms(item, b, dst, script, m_ctx, pno):
    """Lap ke hoach viet block co atom: co LON NHAT (<= co goc, >= san
    10%) vua vung (khung goc hoac vung M), kiem bang viet that tren trang
    nhap + do bbox. Tra ve entry hoac None (-> duong cu)."""
    if script != "latin":
        return None
    words = _atom_tokens(item["trans_ph"], item["atoms"])
    if not words:
        return None
    x0, y0, x1, y1 = b["bbox"]
    base = b["size"]
    bold, ital = _dominant_style(b)
    serif = _is_serif_block(b)
    spec = resolve_font(dst, bold, ital, serif)
    font = make_font(spec)
    plain = " ".join(
        "".join(v if k == "w" else item["atoms"][v]["text"] for k, v in parts) for parts in words
    )
    if spec.get("shear") or _missing_glyph_chars(font, re.sub(r"\s", "", plain)):
        return None
    afonts = _atom_fonts(item["atoms"], dst, serif, font)
    if afonts is None:
        return None
    xr, bottom = x1, y1
    if m_ctx is not None and (M_EXPAND_PARAGRAPHS or _visual_lines(b) == 1):
        xr, bottom = _m_region(b, m_ctx["blocks"], m_ctx["obstacles"], m_ctx["split"],
                               m_ctx["bottom"], m_ctx["hf_rects"])
    ys = _line_baselines(b)
    if not ys:
        return None
    asc = font.ascender or 0.9
    desc = abs(font.descender or 0.2)
    rmin = asc * VI_LINEHEIGHT if dst == "vi" else asc + desc
    pitch = _block_pitch(b)
    ratio = max(rmin, pitch / base) if pitch else rmin
    min_size = _min_size_for(base)
    s = base
    while s >= min_size - 1e-6:
        lines = _layout_atoms(words, item["atoms"], afonts, font, s, xr - x0)
        b0 = max(ys[0], y0 - 1 + asc * s)
        need = b0 + ((len(lines) - 1) * ratio + desc) * s
        widest = max((ln[-1][0] for ln in lines), default=0)
        if need <= bottom + 0.5 and widest <= xr - x0:
            entry = {
                "block": b, "trans": item["trans"], "spec": spec, "size": s,
                "rect": fitz.Rect(x0, b0 - asc * s, xr, need + 1),
                "redact_rects": [(x0 - 1, y0 - 1, x1 + 1, y1 + 1)], "kind": "block",
                "bbox": (x0, y0, xr, y1), "orig_rect": (x0, y0, x1, y1),
                "orig_text": b["text"], "ref": _block_ref(pno, item.get("idx", 0)),
                "atoms": item["atoms"], "atom_fonts": afonts, "atom_lines": lines,
                "baseline0": b0, "pitch": ratio * s,
            }
            entry["check_rect"] = entry["rect"]
            sd = fitz.open()
            try:
                sp = sd.new_page(width=max(xr + 50, 600), height=max(bottom + 50, 900))
                ok = _draw_atoms(sp, entry)
                u = fitz.Rect()
                for blk in sp.get_text("dict")["blocks"]:
                    for ln in blk.get("lines", []):
                        u |= fitz.Rect(ln["bbox"])
            finally:
                sd.close()
            if ok and not u.is_empty and u.x0 >= x0 - 1 and u.x1 <= xr + 1.5 and u.y1 <= bottom + 1.5 and u.y0 >= y0 - 2:
                return entry
        s -= 0.25
    return None


def translate_text_page(page, src_page, translator, opts, report, pno):
    """Dich 1 trang co lop chu, de len dung vi tri cu.

    THU TU MOI (A-04, sua loi B-04): do/vua/khong-vua TRUOC khi redact.
    1) Dich tung block (chua viet gi). 2) Do tung ban dich trong khung
    + dry-run tren trang nhap; block nao khong vua du co toi 5pt thi
    GIU NGUYEN text goc (khong redact, khong viet). 3) Chi redact cac
    block se viet that. 4) Viet; neu insert that van rc < 0 thi viet
    lai text goc vao o cu (luoi cuoi). 5) Do lai span vua viet bang toa
    do that (A-19). Khong bao gio de block trang vi redact truoc.
    """
    src = opts["src_lang"]
    dst = opts["dst_lang"]
    specialty = opts.get("specialty", "general")
    glossary = dict(opts.get("glossary", {}))
    script = script_of_lang(dst)
    rtl = bool(config.LANGS.get(dst, {}).get("rtl"))
    page_w, page_h = src_page.rect.width, src_page.rect.height
    blocks = sort_blocks(extract_blocks(src_page), page_w, page_h)
    # fix45 digital_b: so trang/footer nam giua khe 2 cot lam _column_split
    # khong thay 2 cot -> thu tu doc (va thu tu viet) xen ke 2 cot. Bo
    # header/footer chay khi tim ranh cot. Loi -> giu thu tu cu.
    # Header/footer chay VAN DUOC DICH (quyet dinh user 15:37); chi tach
    # thanh tung manh theo khoang trong ngang (ten chuong | so trang) de so
    # trang dung nguyen cho cu, va danh dau de viet trong dung dai header.
    try:
        _hf0 = _running_header_idx(src_page, blocks)
        if _hf0:
            _seg = []
            for i, b in enumerate(blocks):
                if i in _hf0:
                    for sb in _split_hf_segments(b):
                        sb["running_hf"] = True
                        _seg.append(sb)
                else:
                    _seg.append(b)
            blocks = _seg
            _hf0 = {i for i, b in enumerate(blocks) if b.get("running_hf")}
        if _hf0 and _column_split(blocks, page_w) is None:
            _body = [b for i, b in enumerate(blocks) if i not in _hf0]
            if _column_split(_body, page_w) is not None:
                blocks = sort_blocks(_body, page_w, page_h) + [blocks[i] for i in sorted(_hf0)]
    except Exception:
        pass
    # Bao cao ad-hoc (vd: test cu) co the thieu khoa moi - bo sung de
    # khong KeyError khi ghi ly do giu nguyen.
    report.setdefault("failure_reasons", Counter())
    report.setdefault("preserved_pages", [])
    # A-10: trang TOC/Index/References/Nomenclature giu nguyen ca trang
    preserved = classify_preserved_page(src_page.get_text("text"))
    if preserved:
        report["skipped_blocks"] += len(blocks)
        report["failure_reasons"]["trang_bao_toan"] += 1
        report["preserved_pages"].append((pno + 1, preserved))
        report["warnings"].append(
            f"Trang {pno + 1}: giữ nguyên cả trang ({preserved}) - không dịch"
        )
        return
    # A-09: bang co luoi -> dich theo o (block trong o khong dich rieng)
    table_cells, handled_idx = _detect_table_cells(src_page, blocks)
    # fix45 (port VI rules.formula_regions + luat phuong trinh hien thi):
    # cong thuc dung font van xuoi -> giu nguyen. Loi -> bo qua (nhu cu).
    try:
        f_regions = formula_regions(
            src_page.get_text("blocks", sort=True),
            src_page.get_text("words", sort=True),
            stacked_exclusions=[c["rect"] for c in table_cells],
        )
        text_left = min(b["bbox"][0] for b in blocks) if blocks else 0.0
        text_right = max(b["bbox"][2] for b in blocks) if blocks else page_w
    except Exception as e:  # pragma: no cover - chi la lop bao ve them
        report["warnings"].append(f"Trang {pno + 1}: bỏ qua bước nhận diện công thức: {e}")
        f_regions, text_left, text_right = [], 0.0, page_w
    # fix45 digital_b: header/footer chay (van dich, viet trong dai) + gop dong cua 1 doan +
    # vung viet arm M. Loi -> bo qua (hanh vi cu, arm A).
    hf_idx, m_ctx = set(), None
    try:
        hf_idx = {i for i, b in enumerate(blocks) if b.get("running_hf")}
        _skip = set(handled_idx) | hf_idx | {
            i
            for i, b in enumerate(blocks)
            if block_is_formula_region(b["bbox"], f_regions)
            or is_display_equation(b, text_left, text_right)
        }
        _nb, _map = _merge_paragraph_lines(
            blocks, _skip, _page_obstacles(src_page, blocks, table_cells, f_regions)
        )
        if len(_nb) != len(blocks):
            handled_idx = {_map[i] for i in handled_idx}
            hf_idx = {_map[i] for i in hf_idx}
            blocks = _nb
        m_ctx = {
            "blocks": blocks,
            "obstacles": _page_obstacles(src_page, blocks, table_cells, f_regions),
            "split": _column_split([b for i, b in enumerate(blocks) if i not in hf_idx], page_w),
            "bottom": _body_bottom_limit(src_page, blocks, hf_idx),
            "hf_rects": [fitz.Rect(blocks[i]["bbox"]) for i in hf_idx],
            # mep phai vung chu (than bai) - gioi han cho manh header/footer
            "text_right": max(
                (b["bbox"][2] for i, b in enumerate(blocks) if i not in hf_idx), default=page_w
            ),
        }
    except Exception as e:  # pragma: no cover - lop bao ve
        report["warnings"].append(
            f"Trang {pno + 1}: bỏ qua bước bố cục giống gốc (dùng cách co chữ trong khung): {e}"
        )
        m_ctx = None
    to_write = []
    rtl_warned = False

    def _note_skip(reason):
        report["failure_reasons"][reason] += 1

    _pf = []
    for i, b in enumerate(blocks):
        if i in handled_idx or is_number_only(b["text"]) or is_math_block(b):
            continue
        try:
            _at = None if rtl else _inline_atoms(b)
        except Exception:
            _at = None
        if _at is not None:
            _pf.append(_at[0])
            continue
        _segs = _formula_segments(b)
        _pf.append(_segs[0] if _segs is not None else b["text"])
    _pf.extend(
        c["text"] for c in table_cells
        if not is_number_only(c["text"]) and not is_math_block({"text": c["text"], "font": ""})
    )
    _prefetch_page(translator, _pf, src, dst, glossary, specialty)
    for i, b in enumerate(blocks):
        bref = _block_ref(pno, i)
        if i in handled_idx:
            continue
        if is_number_only(b["text"]):
            report["skipped_blocks"] += 1
            _note_skip("chi_so")
            continue
        if (
            is_math_block(b)
            or block_is_formula_region(b["bbox"], f_regions)
            or is_display_equation(b, text_left, text_right)
        ):
            report["skipped_blocks"] += 1
            _note_skip("cong_thuc")
            continue
        # fix45 digital_b: cong thuc noi dong co chi so/bien nghieng ->
        # atom (ve lai glyph). Placeholder hong / loi -> duong cu ben duoi.
        try:
            _at = None if rtl else _inline_atoms(b)
        except Exception:
            _at = None
        if _at is not None:
            try:
                _tph = _translate_one(
                    translator, _at[0], src, dst, glossary, specialty, report,
                    f"Trang {pno + 1}: {bref}",
                )
            except Exception:
                _tph = None
            if _tph and _atom_tokens(_tph, _at[1]) is not None:
                trans = _ATOM_TOKEN_RE.sub(lambda m: _at[1][int(m.group(1))]["text"], _tph)
                for w in check_paragraph(b["text"], trans, src, dst):
                    report["warnings"].append(f"Trang {pno + 1}: {w} | {bref}")
                to_write.append(
                    {"block": b, "trans": trans, "kind": "block", "formula": True, "idx": i,
                     "atoms": _at[1], "trans_ph": _tph}
                )
                continue
        # A-16: block hon hop prose + cong thuc noi dong: dich prose,
        # giu cong thuc bang placeholder, khoi phuc sau khi dich.
        segs = _formula_segments(b)
        if segs is not None:
            send_text, formulas = segs
            try:
                trans = _translate_one(
                    translator,
                    send_text,
                    src,
                    dst,
                    glossary,
                    specialty,
                    report,
                    f"Trang {pno + 1}: {bref}",
                )
            except Exception as e:
                report["warnings"].append(f"Trang {pno + 1}: lỗi dịch đoạn {bref}: {e}")
                _note_skip("loi_dich")
                continue
            if not trans or not trans.strip():
                report["warnings"].append(f"Trang {pno + 1}: đoạn dịch ra trống: {bref}")
                continue
            trans, ok = _restore_formula_placeholders(trans, formulas)
            if not ok:
                report["warnings"].append(
                    f"Trang {pno + 1}: ký tự giữ chỗ công thức hỏng - giữ nguyên đoạn: {bref}"
                )
                _note_skip("placeholder_hong")
                continue
        else:
            try:
                trans = _translate_one(
                    translator,
                    b["text"],
                    src,
                    dst,
                    glossary,
                    specialty,
                    report,
                    f"Trang {pno + 1}: {bref}",
                )
            except Exception as e:
                report["warnings"].append(f"Trang {pno + 1}: lỗi dịch đoạn {bref}: {e}")
                _note_skip("loi_dich")
                continue
            if not trans or not trans.strip():
                report["warnings"].append(f"Trang {pno + 1}: đoạn dịch ra trống: {bref}")
                continue
        for w in check_paragraph(b["text"], trans, src, dst):
            report["warnings"].append(f"Trang {pno + 1}: {w} | {bref}")
        # "formula": block da tach placeholder cong thuc - duong viet
        # hon hop kieu (A-25) khong ap dung cho no (word-count cua run
        # khong khop voi text da khoi phuc placeholder).
        to_write.append(
            {"block": b, "trans": trans, "kind": "block", "formula": segs is not None, "idx": i}
        )
    for ci, cell in enumerate(table_cells):
        cref = _block_ref(pno, ci, "cell")
        if is_number_only(cell["text"]) or is_math_block({"text": cell["text"], "font": ""}):
            report["skipped_blocks"] += 1
            _note_skip("chi_so" if is_number_only(cell["text"]) else "cong_thuc")
            continue
        try:
            trans = _translate_one(
                translator,
                cell["text"],
                src,
                dst,
                glossary,
                specialty,
                report,
                f"Trang {pno + 1}: ô bảng {cref}",
            )
        except Exception as e:
            report["warnings"].append(f"Trang {pno + 1}: lỗi dịch ô bảng {cref}: {e}")
            _note_skip("loi_dich")
            continue
        if not trans or not trans.strip():
            continue
        for w in check_paragraph(cell["text"], trans, src, dst):
            report["warnings"].append(f"Trang {pno + 1}: {w} | ô bảng {cref}")
        to_write.append({"block": cell, "trans": trans, "kind": "cell", "idx": ci})
    if not to_write:
        return
    # --- Do + preflight (A-04, A-06) truoc khi redact bat cu chu nao ---
    sdoc = fitz.open()
    sdoc.new_page(width=page_w, height=page_h)
    planned = []
    try:
        for item in to_write:
            b = item["block"]
            trans = item["trans"]
            kind = item["kind"]
            bref = _block_ref(pno, item.get("idx", 0), kind)
            if item.get("atoms"):
                try:
                    _ae = _plan_atoms(item, b, dst, script, m_ctx, pno)
                except Exception:
                    _ae = None
                if _ae is not None:
                    planned.append(_ae)
                    continue
            if kind == "cell":
                # Viet tai vi tri text goc (text_bbox) trong o, mo rong
                # sang phai toi bien o de co cho xuong dong; ngan sach
                # cao tu dinh text toi day o.
                x0, y0 = b["text_bbox"][0], b["text_bbox"][1]
                x1, y1 = b["rect"][2], b["rect"][3]
                base_size = b["size"]
                # O bang: ngan sach cung la o (khong muon khoang duoi
                # vi ke duoi la duong ke ngang cua o ke) - cung san 10%
                # nhu block thuong.
                cell_min = _min_size_for(base_size)
            else:
                x0, y0, x1, y1 = b["bbox"]
                base_size = b["size"]
                cell_min = None
            # Ngon ngu RTL: reshape + dao thu tu HIEN THI truoc khi do
            # khung (ky tu trinh bay co chieu rong khac ky tu goc).
            if rtl:
                trans = reshape_for_display(trans, dst)
                if not rtl_available() and not rtl_warned:
                    rtl_warned = True
                    report["warnings"].append(
                        "Chưa cài thư viện hiển thị chữ Ả Rập nên chữ có thể hiển thị rời - xem hướng dẫn cài đặt trong README"
                    )
            # A-25: block hon hop kieu (dam/nghieng/mau) -> viet theo run.
            # Chi block thuong, khong RTL, khong cong thuc noi dong
            # (placeholder da thay doi word-count cua run). O bang di
            # duong don font (hiem khi hon hop kieu).
            # A-24 buoc 2: block xoay don-font cung di duong mixed (viet
            # xoay) — duong don-font viet ngang vao o doc hep lam vo
            # bo cuc (xem _block_direction).
            if (
                kind == "block"
                and not rtl
                and not item.get("formula")
                and (_is_mixed_style(b) or _block_direction(b))
            ):
                runs = _style_runs(b)
                units = _split_units(trans, script)
                alloc = _allocate_units(len(units), [r["units"] for r in runs])
                run_specs, run_fonts = [], []
                run_texts, _pos = [], 0
                for cnt in alloc:
                    chunk = units[_pos : _pos + cnt]
                    run_texts.append(
                        " ".join(chunk) if script not in ("cjk", "thai") else "".join(chunk)
                    )
                    _pos += cnt
                _mixed_ok = True
                for r, rtext in zip(runs, run_texts):
                    _spec = resolve_font(dst, r["bold"], r["italic"], _is_serif_block(b))
                    _font = make_font(_spec)
                    if rtext.strip() and _missing_glyph_chars(_font, rtext):
                        _spec2, _font2 = _fallback_font_for(rtext, dst, r["bold"], r["italic"])
                        if _spec2 is not None:
                            _spec, _font = _spec2, _font2
                        else:
                            report["warnings"].append(
                                f"Trang {pno + 1}: font dịch thiếu ký tự - giữ nguyên đoạn: {bref}"
                            )
                            _note_skip("thieu_glyph")
                            _mixed_ok = False
                            break
                    r["shear"] = bool(_spec.get("shear"))
                    run_specs.append(_spec)
                    run_fonts.append(_font)
                if not _mixed_ok:
                    continue
                if any(_s.get("shear") for _s in run_specs):
                    report["warnings"].append(
                        f"Trang {pno + 1}: không có font nghiêng thật - đã nghiêng tổng hợp: {bref}"
                    )
                rect_w, rect_h = x1 - x0, y1 - y0
                min_size = _min_size_for(base_size)
                # A-123: block xoay - chi viet xoay khi TAT CA run cung
                # 1 huong doc khac ngang (neu lan lon huong thi giu
                # duong ngang cu, khong doan). Huong doc lay tu run.
                _dirs = {r.get("dir", (1, 0)) for r in runs}
                _vertical = _dirs.pop() if len(_dirs) == 1 and _dirs != {(1, 0)} else None
                # Diem goc tung dong goc (de viet xoay: moi dong dich
                # bat dau tai diem goc dong goc tuong ung).
                _line_starts = []
                if _vertical:
                    for _ln in b.get("spans", []):
                        if not _ln:
                            continue
                        _o = _ln[0].get("origin") or (0, 0)
                        _line_starts.append((fitz.Point(_o[0], _o[1]), _vertical))
                size, lines, need_h = _fit_mixed_runs(
                    runs,
                    alloc,
                    units,
                    run_fonts,
                    rect_w,
                    rect_h,
                    base_size,
                    script,
                    min_size=min_size,
                    vertical=bool(_vertical),
                    extra_h=0.0 if _vertical else 8.0,
                )
                nxt = _next_block_top(blocks, b)
                # A-125: ngan sach muon gap luon chừa 1 dong (xem
                # _spill_budget). Block xoay khong muon gap duoi theo
                # truc y - ngan sach chong dong chi bang rong rect.
                if _vertical:
                    budget_h = rect_w
                else:
                    budget_h = _spill_budget(y0, rect_h, nxt, base_size, page_h)
                if need_h > budget_h:
                    if _vertical:
                        # Block xoay khong muon gap, khong refit them:
                        # co toi san ma van khong vua rong rect thi
                        # giu goc (an toan hon viet tran sang cot ben).
                        report["warnings"].append(
                            f"Trang {pno + 1}: bản dịch không vừa khung - giữ nguyên gốc: {bref}"
                        )
                        _note_skip("khong_vua_khung")
                        continue
                    size2, lines2, need_h2 = _fit_mixed_runs(
                        runs,
                        alloc,
                        units,
                        run_fonts,
                        rect_w,
                        budget_h,
                        base_size,
                        script,
                        extra_h=0.0,
                        min_size=min_size,
                    )
                    if need_h2 > budget_h + 0.5:
                        report["warnings"].append(
                            f"Trang {pno + 1}: bản dịch không vừa khung - giữ nguyên gốc: {bref}"
                        )
                        _note_skip("khong_vua_khung")
                        continue
                    size, lines, need_h = size2, lines2, need_h2
                if size <= base_size * 0.56:
                    report["warnings"].append(
                        f"Trang {pno + 1}: bản dịch dài hơn khung gốc, đã co nhỏ tối đa: {bref}"
                    )
                # fix45 digital_b arm M (block hon hop kieu): them vung trong
                # cung cot neu co; chi nhan khi chu to hon A.
                _xr = x1
                if not _vertical and m_ctx is not None:
                    try:
                        _mx, _mb = _m_region(
                            b, m_ctx["blocks"], m_ctx["obstacles"], m_ctx["split"],
                            m_ctx["bottom"], m_ctx["hf_rects"],
                        )
                        _avail = _mb - (y0 - 1) - 2
                        if _mx > x1 + 0.5 or _mb > y1 + 0.5:
                            _s2, _l2, _h2 = _fit_mixed_runs(
                                runs, alloc, units, run_fonts, _mx - x0, _avail, base_size,
                                script, extra_h=0.0, min_size=size,
                            )
                            if _h2 <= _avail + 0.5 and _s2 > size:
                                size, lines, need_h, _xr = _s2, _l2, _h2, _mx
                    except Exception:
                        pass
                if _vertical:
                    # Ban dich xoay phai nam trong o goc (khong mo
                    # rong xuong duoi theo truc y nhu block ngang).
                    rect = fitz.Rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1)
                else:
                    rect = fitz.Rect(x0, y0 - 1, _xr, y0 - 1 + need_h + 2)
                planned.append(
                    {
                        "block": b,
                        "trans": trans,
                        "spec": run_specs[0],
                        "size": size,
                        "rect": rect,
                        "redact_rects": [(x0 - 1, y0 - 1, x1 + 1, y1 + 1)],
                        "kind": "block",
                        "bbox": (x0, y0, _xr, y1),
                        "orig_rect": (x0, y0, x1, y1),
                        "orig_text": b["text"],
                        "ref": bref,
                        "vertical": _vertical,
                        "line_starts": _line_starts,
                        "mixed": True,
                        "lines": lines,
                        "runs": runs,
                        "run_specs": run_specs,
                    }
                )
                continue
            _bold, _ital = _dominant_style(b)
            spec = resolve_font(dst, _bold, _ital, _is_serif_block(b))
            font = make_font(spec)
            # A-06: glyph thieu -> thu font du phong, con thieu thi giu goc
            if _missing_glyph_chars(font, trans):
                spec2, font2 = _fallback_font_for(trans, dst, _bold, _ital)
                if spec2 is not None:
                    spec, font = spec2, font2
                else:
                    report["warnings"].append(
                        f"Trang {pno + 1}: font dịch thiếu ký tự - giữ nguyên đoạn: {bref}"
                    )
                    _note_skip("thieu_glyph")
                    continue
            rect_w, rect_h = x1 - x0, y1 - y0
            min_size = cell_min if cell_min is not None else _min_size_for(base_size)
            size, _lines, need_h = fit_font_size(
                font, trans, rect_w, rect_h, base_size, script, min_size=min_size
            )
            # Ngan sach chieu cao: toi block ke duoi (cung cot) hoac day
            # trang neu khong co block duoi. O bang: toi day o.
            # A-125: ngan sach muon gap luon chừa 1 dong (xem
            # _spill_budget) - ban dich khong bao gio an het gap.
            if kind == "cell":
                budget_h = (y1 - y0) + 2
            else:
                nxt = _next_block_top(blocks, b)
                budget_h = _spill_budget(y0, rect_h, nxt, base_size, page_h)
            if need_h > budget_h:
                # O bang: cung san 10% nhu block thuong.
                # B-07: block thuong dung san 10% (min_size da tinh o
                # tren), khong dung 5.0 tuyet doi.
                refit_min = cell_min if kind == "cell" else min_size
                status, size2, _l2, need_h2 = _fit_to_budget(
                    font, trans, rect_w, need_h, base_size, script, budget_h, refit_min
                )
                if status != "ok":
                    report["warnings"].append(
                        f"Trang {pno + 1}: bản dịch không vừa khung - giữ nguyên gốc: {bref}"
                    )
                    _note_skip("o_khong_vua" if kind == "cell" else "khong_vua_khung")
                    continue
                if size2 is not None:
                    size, need_h = size2, need_h2
            rect = fitz.Rect(x0, y0 - 1, x1, y0 - 1 + need_h + 2)
            # Dry-run tren trang nhap: rc < 0 nghia la viet that se
            # khong viet gi -> giu goc ngay, dung redact. lineheight
            # phai giong het buoc viet that (A-25b: san leading TV).
            rc = _dry_run_insert(
                sdoc,
                page_w,
                page_h,
                rect,
                trans,
                size,
                spec["fontname"],
                spec["fontfile"],
                lineheight=_leading_for(dst, size),
            )
            # fix45 digital_b arm M: do that + buoc dong goc + vung trong
            # cung cot (khong de len phan tu nao). Khong to hon A -> giu A.
            # Thu ca khi dry-run cua A that bai (uoc luong cua A lech).
            _lh, _xr, _crect = None, x1, None
            if kind == "block" and not rtl and m_ctx is not None:
                try:
                    _m = _plan_m(
                        font, spec, trans, b,
                        # A that bai: chi cuu khi M dat co doc duoc (>= 50% goc),
                        # neu khong giu chu goc nhu cu (B-04/A-04a).
                        size if rc >= 0 else max(_min_size_for(base_size), 0.5 * base_size),
                        script, dst, m_ctx,
                    )
                except Exception:
                    _m = None
                if _m is not None:
                    size, rect, _lh, _xr, _crect = _m
                    rc = 0.0
            if rc < 0:
                report["warnings"].append(
                    f"Trang {pno + 1}: bản dịch tràn khỏi khung - giữ nguyên gốc: {bref}"
                )
                _note_skip("o_khong_vua" if kind == "cell" else "khong_vua_khung")
                continue
            if size <= base_size * 0.56:
                report["warnings"].append(
                    f"Trang {pno + 1}: bản dịch dài hơn khung gốc, đã co nhỏ tối đa: {bref}"
                )
            if kind == "cell":
                redact_rects = [tuple(r) for r in b["redact_rects"]]
                # bbox = rect o (gioi han tran); orig_rect = vi tri text
                # goc (de khoi phuc neu viet that bai).
                entry_bbox = tuple(b["rect"])
                orig_rect = tuple(b["text_bbox"])
                orig_text = b["text"]
            else:
                redact_rects = [(x0 - 1, y0 - 1, x1 + 1, y1 + 1)]
                entry_bbox = (x0, y0, _xr, y1)
                orig_rect = (x0, y0, x1, y1)
                orig_text = b["text"]
            planned.append(
                {
                    "block": b,
                    "trans": trans,
                    "spec": spec,
                    "size": size,
                    "rect": rect,
                    "redact_rects": redact_rects,
                    "kind": kind,
                    "bbox": entry_bbox,
                    "orig_rect": orig_rect,
                    "orig_text": orig_text,
                    "ref": bref,
                    "lineheight": _lh,
                    "check_rect": _crect,
                }
            )
    finally:
        try:
            sdoc.close()
        except Exception:
            pass
    if not planned:
        return
    # S-consistent: 1 co chu chung cho moi nhom kieu (co goc, dam/nghieng,
    # co chan, header) tren 1 trang = co nho nhat vua trong nhom. Chi ap
    # dung khi co chung >= 70% co goc; thap hon thi giu co rieng tung
    # block (khong lam ca nhom nho theo block kho nhat).
    try:
        if not SHARED_SIZE:
            raise ValueError("shared-size off")
        if src_page.rotation not in (0, None):
            # Trang xoay: toa do block da xoay, chia nhom theo co goc
            # lam sai phu block goc (E6-E8) -> giu co rieng tung block.
            raise ValueError("rotated page")
        _groups = {}
        for _e in planned:
            _bb = _e["block"]
            _bold, _ital = _dominant_style(_bb)
            _key = (
                round(float(_bb.get("size") or 0) * 2) / 2,
                _bold, _ital, _is_serif_block(_bb),
                bool(_bb.get("running_hf")), _e.get("kind", "block"),
                # 1 nhom = 1 kieu tren 1 trang (khong tach theo cot/dai):
                # 2 cot cung kieu phai chung 1 co (real_book: cot trai
                # 9.25 / cot phai 10.0 -> 9.25); o bang thi moi cot la
                # 1 nhom rieng vi co chu goc cua o khac nhau theo cot.
                round(float(_bb["bbox"][0]) / 5) * 5 if _e.get("kind") == "cell" else 0,
            )
            _groups.setdefault(_key, []).append(_e)
        _n_consistent = 0
        for _key, _es in _groups.items():
            if len(_es) < 2:
                continue
            _shared = min(_e["size"] for _e in _es)
            if _shared < 0.70 * _key[0] or _shared < 1.0:
                continue
            for _e in _es:
                if _shrink_entry(_e, _shared):
                    _n_consistent += 1
        report["consistent_groups"] = len(_groups)
        report["consistent_blocks"] = _n_consistent
    except Exception:
        pass
    # Chi redact cac block SE VIET THAT (A-04) - giu hinh anh + ke bang.
    for entry in planned:
        for r in entry["redact_rects"]:
            page.add_redact_annot(fitz.Rect(r[0], r[1], r[2], r[3]), fill=(1, 1, 1))
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    # Viet ban dich vao dung o cu; neu that bai du da preflight thi
    # viet lai text goc (khong de trang).
    written = []
    for entry in planned:
        if entry.get("atoms"):
            if _draw_atoms(page, entry):
                report["translated_blocks"] += 1
                written.append(entry)
            else:
                _restore_original_text(page, entry)
                report["warnings"].append(
                    f"Trang {pno + 1}: viết công thức nội dòng thất bại - đã khôi phục chữ gốc: "
                    f"{entry.get('ref', '?')}"
                )
                report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        # A-25: block hon hop kieu viet tung tu bang font cua run no.
        if entry.get("mixed"):
            if _write_mixed_entry(page, entry):
                report["translated_blocks"] += 1
                written.append(entry)
            else:
                if _restore_original_text(page, entry):
                    report["warnings"].append(
                        f"Trang {pno + 1}: viết bản dịch hỗn hợp kiểu thất bại - "
                        f"đã khôi phục chữ gốc: {entry.get('ref', '?')}"
                    )
                else:
                    report["warnings"].append(
                        f"Trang {pno + 1}: viết bản dịch hỗn hợp kiểu thất bại và không "
                        f"khôi phục được gốc: {entry.get('ref', '?')}"
                    )
                report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        spec = entry["spec"]
        rc = page.insert_textbox(
            entry["rect"],
            entry["trans"],
            fontsize=entry["size"],
            fontname=spec["fontname"],
            fontfile=spec["fontfile"],
            color=entry["block"].get("color", (0, 0, 0)),
            align=2 if rtl else 0,
            lineheight=entry.get("lineheight") or _leading_for(dst, entry["size"]),
        )
        if rc < 0:
            if _restore_original_text(page, entry):
                report["warnings"].append(
                    f"Trang {pno + 1}: viết bản dịch thất bại dù đã kiểm tra - "
                    f"đã khôi phục chữ gốc: {entry.get('ref', '?')}"
                )
            else:
                report["warnings"].append(
                    f"Trang {pno + 1}: viết bản dịch thất bại và không khôi phục được gốc: "
                    f"{entry.get('ref', '?')}"
                )
            report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        report["translated_blocks"] += 1
        written.append(entry)
    # A-19: do lai span vua viet bang toa do that (tran sau khi viet).
    _check_written_overflow(page, written, blocks, report, pno)


def _script_lang_of_text(text):
    """Ngon ngu de chon font theo SCRIPT cua text (B-02): CJK ->
    china-s/japan/korea, Arabic -> ar, con lai -> vi (DejaVu co dau
    tieng Viet). Dung cho ca khoi phuc text goc va dong OCR."""
    if any("\u4e00" <= ch <= "\u9fff" for ch in text):
        return "zh-CN"
    if any("\u3040" <= ch <= "\u30ff" for ch in text):
        return "ja"
    if any("\uac00" <= ch <= "\ud7af" for ch in text):
        return "ko"
    if any("\u0600" <= ch <= "\u06ff" for ch in text):
        return "ar"
    return "vi"


def _text_color_for_bg(bg):
    """Mau chu tuong phan tot nhat tren nen bg (B-11): chu den tren
    nen toi (vd: panel xanh navy) doc khong duoc. Chon theo ty so
    tuong phan WCAG - trang thang den khi do sang tuong doi L < 0.179
    (nguong ma tai do trang bat dau tuong phan hon den), con lai den."""
    # fix45: do sang WCAG phai tinh tren gia tri TUYEN TINH (bo gamma sRGB).
    # Truoc day tinh tren gia tri sRGB tho -> nen hong dam cua bia that
    # (0.55, 0.15, 0.35) ra 0.25 > 0.179 -> chu DEN tren nen toi.
    def _lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (_lin(float(c)) for c in bg)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (1.0, 1.0, 1.0) if lum < 0.179 else (0.0, 0.0, 0.0)


def _sample_bg_color(img, bbox_px, margin=6):
    """Mau nen xung quanh 1 vung chu (trung vi theo tung kenh mau cua
    vong vien) de che dong OCR bang dung mau giay/panel thay vi trang
    tinh (A-17). Trang trang -> trang; panel mau -> mau panel (do that
    cua VI: che trang lam mat mau trung binh 58,6%). Khong co numpy:
    dung PIL + sap xep thuan (vong vien chi vai nghin diem)."""
    w, h = img.size
    x0, y0, x1, y1 = [int(round(v)) for v in bbox_px]
    ox0, oy0 = max(0, x0 - margin), max(0, y0 - margin)
    ox1, oy1 = min(w, x1 + margin), min(h, y1 + margin)
    if ox1 - ox0 < 3 or oy1 - oy0 < 3:
        return (1.0, 1.0, 1.0)
    crop = img.crop((ox0, oy0, ox1, oy1))
    px = list(crop.getdata())
    cw = crop.size[0]
    ring = []
    for yy in range(crop.size[1]):
        for xx in range(cw):
            gx, gy = ox0 + xx, oy0 + yy
            if x0 <= gx < x1 and y0 <= gy < y1:
                continue
            ring.append(px[yy * cw + xx])
    if not ring:
        return (1.0, 1.0, 1.0)
    n = len(ring)
    rs = sorted(p[0] for p in ring)
    gs = sorted(p[1] for p in ring)
    bs = sorted(p[2] for p in ring)
    return (rs[n // 2] / 255.0, gs[n // 2] / 255.0, bs[n // 2] / 255.0)


def _ocr_conf_ok(block):
    """Dong OCR co du tin cay de dich khong (A-17, fail-closed).
    conf 0-100; < 55 -> bo qua dong (giu nguyen dong goc). conf am
    hoac khong co / khong doc duoc -> KHONG danh gia duoc -> cung bo
    qua (B-16: truoc day None/am tra True nen dong khong danh gia
    duoc van bi dich). Moi engine OCR deu set 'conf' nen None chi
    xay ra voi block loi - fail-closed la dung."""
    c = block.get("conf")
    if c is None:
        return False
    try:
        c = float(c)
    except (TypeError, ValueError):
        return False
    if c < 0:
        return False
    if c >= OCR_MIN_CONF:
        return True
    # fix45: conf trung binh thap vi tu bi "to vang de kiem tra" (bi ep ve
    # 40 khi 2 mo hinh doc khac nhau / co net muc sat ben) nhung MOI tu deu
    # la chu that ro rang (vd tieu de bia "CLINICAL") -> van dich. Dong co
    # bat ky manh nao khong chac (rac, ky hieu) -> giu nguyen hinh goc.
    words = block.get("words") or []
    if not words:
        return False
    try:
        from .ocr_engine import is_strong_token

        return all(is_strong_token(w.get("text", ""), float(w.get("conf", -1))) for w in words)
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ mo hinh bo cuc (lai)
def _layout_note_once(report, msg):
    """Bao 1 lan / ban dich (khong lap lai moi trang)."""
    if not report.get("_layout_told"):
        report["_layout_told"] = True
        report["warnings"].append(msg)


def _apply_layout_model(img, blocks, opts, report, pno):
    """Chay mo hinh bo cuc DocLayout-YOLO tren anh trang scan va gan nhan cho
    tung dong OCR (app/layout_hybrid.annotate_blocks). Tat (setting
    ocr_layout_model=False), thieu onnxruntime/mo hinh, loi nap/chay -> tra
    False, dong OCR giu nguyen y nhu truoc (duong cu) va nguoi dung duoc bao
    1 lan, khong bao gio lam hong trang. Tra True neu da gan nhan."""
    lay = report.setdefault("layout", {"pages": 0, "protected": {}, "status": None})
    if not opts.get("ocr_layout_model", True) or not blocks:
        if not opts.get("ocr_layout_model", True):
            lay["status"] = "off"
        return False
    try:
        from .doclayout import get_layout_model, get_layout_status

        model = get_layout_model()
        if model is None:
            reason = get_layout_status()[1] or "off"
            lay["status"] = f"unavailable: {reason}"
            if reason != "off":
                log_event("WARNING", "E-OCR-02", f"Mo hinh bo cuc khong dung duoc: {reason}")
                _layout_note_once(
                    report,
                    "Mô hình bố cục trang (bảo vệ hình/bảng/công thức) không dùng được "
                    f"({reason}) - trang scan vẫn dịch theo cách thường, không có lớp bảo vệ "
                    "vùng hình theo mô hình. Cài lại ứng dụng để khôi phục.",
                )
            return False
        from .layout_hybrid import annotate_blocks, layout_regions

        regions = layout_regions(model, img)
        st = annotate_blocks(blocks, regions, float(img.size[0]))
    except Exception as e:  # noqa: BLE001
        for b in blocks:
            for k in ("layout_class", "layout_region", "layout_protected", "layout_order"):
                b.pop(k, None)
        lay["status"] = f"error: {type(e).__name__}"
        log_event("WARNING", "E-OCR-02", f"Mo hinh bo cuc loi trang {pno + 1}: {e}", {"page": pno + 1})
        _layout_note_once(
            report,
            f"Trang {pno + 1} (scan): mô hình bố cục trang bị lỗi - trang này dịch theo cách "
            "thường (không có lớp bảo vệ vùng hình theo mô hình); các trang sau vẫn thử lại.",
        )
        return False
    lay["status"] = "ok"
    lay["pages"] += 1
    prot = st["protected"]
    for k, v in prot.items():
        lay["protected"][k] = lay["protected"].get(k, 0) + v
    lay.setdefault("by_page", {})[pno + 1] = {"regions": dict(st["classes"]), "protected": dict(prot)}
    n = sum(prot.values())
    if n:
        why = []
        if prot.get("figure"):
            why.append(f"{prot['figure']} dòng nằm trong hình/ảnh minh hoạ")
        if prot.get("formula"):
            why.append(f"{prot['formula']} dòng công thức")
        if n == len([b for b in blocks if (b.get("text") or "").strip()]):
            report["warnings"].append(
                f"Trang {pno + 1} (scan): giữ nguyên cả trang - mọi dòng chữ đều nằm trong "
                f"vùng hình/công thức ({'; '.join(why)}); không dịch, không viết đè"
            )
        else:
            report["warnings"].append(
                f"Trang {pno + 1} (scan): Giữ nguyên vùng hình/công thức theo mô hình "
                f"bố cục: {'; '.join(why)} (không dịch, không viết đè lên hình)"
            )
    return True


def _invisible_text(page, b, text, sx, sy):
    """Lop chu VO HINH (render_mode 3) cho dong giu nguyen tren anh."""
    try:
        x0, y0, x1, y1 = b["bbox"]
        cover = fitz.Rect(x0 * sx - 2, y0 * sy - 2, x1 * sx + 2, y1 * sy + 2)
        spec = resolve_font(_script_lang_of_text(text), False)
        fs = max(4.0, min(28.0, cover.height * 0.7))
        try:
            w = make_font(spec).text_length(text, fontsize=fs)
            room = max(1.0, min(cover.x1, page.rect.x1) - cover.x0 - 2)
            if w > room:
                fs = max(1.0, fs * room / w)
        except Exception:  # noqa: BLE001
            pass
        page.insert_text(
            fitz.Point(cover.x0 + 2, cover.y1 - max(1.0, cover.height * 0.25)),
            text, fontsize=fs, fontname=spec["fontname"], fontfile=spec["fontfile"], render_mode=3,
        )
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ dich trang scan (OCR-overlay)
def overlay_ocr_page(page, img, ocr_blocks, translator, opts, report, pno):
    """Ve ban dich len dung vi tri tung dong OCR cua trang scan.
    img: anh PIL cua trang. ocr_blocks: [{text, bbox (pixel), conf}].

    A-17: (1) dong OCR yeu (conf < 55) thi KHONG che, KHONG dich -
    giu nguyen dong goc; (2) che dong bang mau nen lay mau that xung
    quanh (trung vi vong vien) thay vi hinh chu nhat trang - giu mau
    panel/anh duoi dong dich."""
    from PIL import Image as _PILImage  # noqa

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pix = fitz.Pixmap(buf.getvalue())
    page_w, page_h = page.rect.width, page.rect.height
    page.insert_image(page.rect, pixmap=pix)
    sx, sy = page_w / img.size[0], page_h / img.size[1]
    src = opts["src_lang"]
    dst = opts["dst_lang"]
    specialty = opts.get("specialty", "general")
    glossary = dict(opts.get("glossary", {}))
    script = script_of_lang(dst)
    rtl = bool(config.LANGS.get(dst, {}).get("rtl"))
    report.setdefault("failure_reasons", Counter())
    if ocr_blocks and all(isinstance(b.get("layout_order"), int) for b in ocr_blocks):
        # Mo hinh bo cuc da cho thu tu doc (cot trai het roi moi cot phai) -
        # lop chu sao chep/tim kiem dung thu tu, tieu de khong gop qua cot.
        blocks = sorted(ocr_blocks, key=lambda b: b["layout_order"])
    else:
        blocks = sorted(ocr_blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    # Trang nhap de dry-run truoc khi che dong that (A-04/A-17):
    # chi che dong nao chac chan viet duoc.
    sdoc = fitz.open()
    sdoc.new_page(width=page_w, height=page_h)
    try:
        _overlay_ocr_blocks(
            page,
            img,
            blocks,
            translator,
            opts,
            report,
            pno,
            src,
            dst,
            specialty,
            glossary,
            script,
            rtl,
            sx,
            sy,
            sdoc,
        )
    finally:
        try:
            sdoc.close()
        except Exception:
            pass


def _is_caps_title(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and all(c.isupper() for c in letters)


def ocr_title_groups(blocks, max_lines=4):
    """fix45: cac dong OCR LIEN TIEP cua CUNG 1 tieu de (chu IN HOA, cung co
    chu +-10%, sat nhau theo chieu doc, chong nhau theo chieu ngang, dong tren
    khong ket thuc cau) -> 1 nhom de dich CA CUM 1 lan (bia that: "CLINICAL"
    / "IMMUNOLOGY" dich rieng -> "Y TE" / "MIEN DICH", sai nghia va thu tu;
    dich ca cum -> "MIEN DICH HOC LAM SANG"). Giong VI-Translate dich theo
    doan chu khong theo dong; o day chi gop dong tieu de IN HOA - dong van
    xuoi giu dich tung dong nhu cu (doi he so vua khung tung dong).
    Tra list cac nhom chi so (>= 2 dong); blocks da sap xep tren -> duoi."""
    groups, cur = [], []
    hs = sorted(max(1.0, b["bbox"][3] - b["bbox"][1]) for b in blocks if b.get("bbox"))
    # Chi dong CO CHU LON hon han chu thuong cua trang (>= 1.3 x trung vi):
    # tieu de lon. Dong tac gia / "SEVENTH EDITION" / tieu de muc nho van
    # dich tung dong nhu cu (tranh gop nham dong ten nguoi voi dong khac).
    big = 1.3 * hs[(len(hs) - 1) // 2] if hs else 0.0

    def ok_line(b):
        t = (b.get("text") or "").strip()
        return (
            bool(t)
            and not b.get("layout_protected")
            and _is_caps_title(t)
            and _ocr_conf_ok(b)
            and "|" not in t
            and (b["bbox"][3] - b["bbox"][1]) >= big
        )

    for i, b in enumerate(blocks):
        if cur and ok_line(b) and len(cur) < max_lines:
            p = blocks[cur[-1]]
            px0, py0, px1, py1 = p["bbox"]
            x0, y0, x1, y1 = b["bbox"]
            ph, h = max(1.0, py1 - py0), max(1.0, y1 - y0)
            gap = y0 - py1
            if (
                0.9 <= h / ph <= 1.11  # cung co chu = cung kieu tieu de
                and -0.1 * ph <= gap <= 1.6 * max(ph, h)
                and min(px1, x1) - max(px0, x0) > 0.5 * min(px1 - px0, x1 - x0)
                and not re.search(r"[.!?:;]$", (p.get("text") or "").strip())
            ):
                cur.append(i)
                continue
        if len(cur) >= 2:
            groups.append(cur)
        cur = [i] if ok_line(b) else []
    if len(cur) >= 2:
        groups.append(cur)
    return groups


def split_by_weights(text, weights):
    """Chia ban dich (theo tu) thanh len(weights) dong, can theo ty le do dai
    cac dong goc. Tra None neu so tu it hon so dong."""
    words = text.split()
    n = len(weights)
    if len(words) < n:
        return None
    total = float(sum(weights)) or 1.0
    tlen = float(sum(len(w) + 1 for w in words))
    out, start, acc_t, acc_w = [], 0, 0.0, 0.0
    for k in range(n - 1):
        acc_t += weights[k] / total * tlen
        end = start + 1
        acc_w = sum(len(w) + 1 for w in words[:end])
        while end < len(words) - (n - 1 - k) and abs(acc_w + len(words[end]) + 1 - acc_t) < abs(acc_w - acc_t):
            acc_w += len(words[end]) + 1
            end += 1
        out.append(" ".join(words[start:end]))
        start = end
    out.append(" ".join(words[start:]))
    return out


def _translate_title_groups(blocks, translator, src, dst, glossary, specialty, report, pno):
    """Dich ca cum tung tieu de nhieu dong roi chia lai vao dung cac dong goc.
    Loi / khong chia duoc -> {} cho nhom do (dich tung dong nhu cu)."""
    pre = {}
    for g in ocr_title_groups(blocks):
        texts = [(blocks[i].get("text") or "").strip() for i in g]
        joined = " ".join(texts)
        try:
            tr = _translate_one(
                translator, joined, src, dst, glossary, specialty, report,
                f"Trang {pno + 1}: {_block_ref(pno, g[0], 'scan')}",
            )
        except Exception as e:  # noqa: BLE001
            log_event("INFO", "E-TR-01", f"Dich ca cum tieu de loi - dich tung dong: {e}")
            continue
        if not tr or not tr.strip():
            continue
        if _is_caps_title(joined):
            tr = tr.upper()
        parts = split_by_weights(tr.strip(), [len(t) for t in texts])
        if not parts:
            continue
        for i, part in zip(g, parts):
            pre[i] = part
        report["title_groups"] = report.get("title_groups", 0) + 1
    return pre


def _overlay_ocr_blocks(
    page,
    img,
    blocks,
    translator,
    opts,
    report,
    pno,
    src,
    dst,
    specialty,
    glossary,
    script,
    rtl,
    sx,
    sy,
    sdoc,
):
    """Viet tung dong OCR da dich. Thu tu an toan: dich -> kiem glyph
    -> do vua -> dry-run -> MOI che dong -> viet that. Dong nao khong
    qua duoc buoc kiem tra thi giu nguyen dong goc (khong che)."""
    _in_group = {i for g in ocr_title_groups(blocks) for i in g}
    _pf = [
        " ".join((blocks[i].get("text") or "").strip() for i in g) for g in ocr_title_groups(blocks)
    ] + [
        (b.get("text") or "").strip()
        for li, b in enumerate(blocks)
        if li not in _in_group
        and (b.get("text") or "").strip()
        and not is_number_only((b.get("text") or "").strip())
        and _ocr_conf_ok(b)
    ]
    _prefetch_page(translator, _pf, src, dst, glossary, specialty)
    pre_trans = _translate_title_groups(
        blocks, translator, src, dst, glossary, specialty, report, pno
    )
    _rules_cache = {}  # duong ke bang theo vung (chi trong trang nay)
    for li, b in enumerate(blocks):
        sref = _block_ref(pno, li, "scan")
        text = (b.get("text") or "").strip()
        if text and b.get("layout_protected"):
            # Vung hinh / cong thuc / trang tri (mo hinh bo cuc): KHONG xoa,
            # KHONG viet de - giu nguyen anh goc, chi them lop chu VO HINH
            # (tim kiem/sao chep van duoc). Cong thuc tinh nhu duong trang
            # text (cong_thuc); hinh/trang tri nhu bo loc net ve (bao rieng).
            if b["layout_protected"] == "formula":
                report["skipped_blocks"] += 1
                report["failure_reasons"]["cong_thuc"] += 1
            _invisible_text(page, b, text, sx, sy)
            continue
        if not text or is_number_only(text):
            report["skipped_blocks"] += 1
            continue
        if not _ocr_conf_ok(b):
            report["skipped_blocks"] += 1
            report["failure_reasons"]["trang_scan_ocr_loi"] += 1
            # V-42: conf None/am khong duoc in thanh "(None)"/"(-5)" -
            # user khong hieu None la gi; hien "khong ro".
            _conf = b.get("conf")
            _conf_txt = "khong ro" if _conf is None else f"{_conf:.0f}"
            report["warnings"].append(
                f"Trang {pno + 1} (scan): dòng scan tin cậy thấp ({_conf_txt}) - "
                f"giữ nguyên dòng gốc: {sref}"
            )
            continue
        # Dich that bai / tra ve trong (vd: provider bi chan): KHONG
        # de dong trang - viet lai TEXT GOC len trang (A-04, ap dung
        # cho trang scan). Trang van co lop chu de tim kiem/doc, va
        # test e2e/real_world co chu de kiem (loi that: sandbox chan
        # het provider -> dong OCR khong dich duoc, trang scan xuat ra
        # khong co lop chu nao). Ghi ro ly do loi_dich.
        trans = None
        failed = False
        try:
            if li in pre_trans:
                trans = pre_trans[li]  # fix45: phan cua 1 tieu de nhieu dong
            else:
                trans = _translate_one(
                    translator, text, src, dst, glossary, specialty, report, f"Trang {pno + 1}: {sref}"
                )
        except Exception as e:
            failed = True
            # V-raw: warning cho user chi mang MA LOI (classify_exception),
            # KHONG nhung raw exception (traceback/duong dan) ra hop
            # loi/bao cao. Chi tiet day du ghi vao log de chan doan.
            _code = classify_exception(e)[0]
            log_event(
                "WARNING",
                _code,
                f"Loi dich dong OCR trang {pno + 1}: {e}",
                {"page": pno + 1},
            )
            report["warnings"].append(
                f"Trang {pno + 1} (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc "
                f"({_code}): {sref}"
            )
            report["failure_reasons"]["loi_dich"] += 1
        if not failed and (not trans or not trans.strip()):
            failed = True
            report["warnings"].append(
                f"Trang {pno + 1} (scan): bản dịch trống - giữ nguyên dòng gốc: {sref}"
            )
            report["failure_reasons"]["loi_dich"] += 1
        is_fallback = failed
        x0, y0, x1, y1 = b["bbox"]
        cover = fitz.Rect(x0 * sx - 2, y0 * sy - 2, x1 * sx + 2, y1 * sy + 2)
        _same = not is_fallback and re.sub(r"\s+", " ", trans).strip() == re.sub(r"\s+", " ", text)
        if is_fallback or _same:
            # fix45 ("do no harm", hoc tu VI-Translate): dich chua duoc thi
            # KHONG che hinh va KHONG go lai chu OCR len trang (chu OCR co the
            # sai) - giu nguyen anh goc, chi them lop chu VO HINH de van tim
            # kiem/sao chep duoc. Doan nay duoc dem la chua dich + tu dich lai.
            # Ban dich giong het goc (ten nguoi, nha xuat ban): khong can ve
            # lai - anh goc da dung, chi them lop chu vo hinh, tinh la DA DICH.
            report["translated_blocks" if _same else "skipped_blocks"] += 1
            try:
                _ispec = resolve_font(_script_lang_of_text(text), False)
                _ifs = max(4.0, min(28.0, cover.height * 0.7))
                # Lop chu vo hinh phai nam TRONG khung dong (va trong trang):
                # dong dai co chu cao -> co chu theo chieu cao lam chu tran ra
                # ngoai le phai (kiem chung sau xuat bao E-OUT-CANVAS).
                try:
                    _iw = make_font(_ispec).text_length(text, fontsize=_ifs)
                    _room = max(1.0, min(cover.x1, page.rect.x1) - cover.x0 - 2)
                    if _iw > _room:
                        _ifs = max(1.0, _ifs * _room / _iw)
                except Exception:  # noqa: BLE001
                    pass
                page.insert_text(
                    fitz.Point(cover.x0 + 2, cover.y1 - max(1.0, cover.height * 0.25)),
                    text,
                    fontsize=_ifs,
                    fontname=_ispec["fontname"],
                    fontfile=_ispec["fontfile"],
                    render_mode=3,
                )
            except Exception:  # noqa: BLE001
                pass
            continue
        x0, y0, x1, y1 = b["bbox"]
        base = max(8.0, min(28.0, cover.height * 0.85))
        if rtl and not is_fallback:
            trans = reshape_for_display(trans, dst)
        # Font: ban dich dung font dich; fallback (text goc) dung font
        # cua ngon ngu GOC.
        spec = resolve_font(dst if not is_fallback else src, False)
        font = make_font(spec)
        # A-06: kiem glyph TRUOC khi che (che roi moi phat hien thieu
        # glyph thi dong goc da bi che mat).
        if _missing_glyph_chars(font, trans):
            spec2, font2 = _fallback_font_for(trans, dst if not is_fallback else src, False)
            if spec2 is not None:
                spec, font = spec2, font2
            else:
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): font dịch thiếu ký tự - giữ nguyên dòng: {sref}"
                )
                report["failure_reasons"]["thieu_glyph"] += 1
                continue
        size, _lines, need_h = fit_font_size(font, trans, cover.width, cover.height, base, script)
        # Nhu trang text: khong de ban dich tran xuong dong OCR ke duoi.
        # (bbox OCR tinh theo pixel, doi sang diem PDF qua ty le sy.)
        nxt = _next_block_top(blocks, b)
        if nxt is not None:
            fitted = _fit_within_gap(
                font,
                trans,
                cover.width,
                need_h,
                base,
                script,
                nxt * sy,
                cover.y0,
                own_h=cover.height,
            )
            if fitted is not None:
                size, _lines, need_h = fitted
            elif need_h > nxt * sy - cover.y0 - 2:
                # B-03: _fit_within_gap tra None ca khi khong the co
                # vua du san - truoc day van viet voi need_h cu, tran
                # xuong dong ke duoi (dry-run khong phat hien vi rect
                # cao theo need_h). Giu nguyen dong goc nhu duong text.
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): bản dịch tràn xuống dòng kế dưới - "
                    f"giữ nguyên dòng gốc: {sref}"
                )
                report["failure_reasons"]["khong_vua_khung"] += 1
                continue
        # fix45: +3 (khong phai +2): dong tieu de 1 dong co lon (28pt, leading
        # 1.25) thieu 0.0035pt -> rc<0 -> bia that "CLINICAL"/"IMMUNOLOGY"
        # khong duoc dich du ban dich vua (do that 2026-11-24).
        rect = fitz.Rect(cover.x0, cover.y0 - 1, cover.x1, cover.y0 - 1 + need_h + 3)
        # Dry-run: chi che dong nao chac chan viet duoc. lineheight
        # phai giong het buoc viet that (A-25b: san leading TV).
        _lh = _leading_for(src if is_fallback else dst, size)
        rc = _dry_run_insert(
            sdoc,
            page.rect.width,
            page.rect.height,
            rect,
            trans,
            size,
            spec["fontname"],
            spec["fontfile"],
            lineheight=_lh,
        )
        if rc < 0:
            report["warnings"].append(
                f"Trang {pno + 1} (scan): bản dịch tràn khỏi dòng - giữ nguyên dòng gốc: {sref}"
            )
            report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        # A-17: che bang mau nen that (lay mau vong vien anh goc),
        # khong dung trang tinh lam mat mau panel/anh.
        # fix45 (port VI-Translate pdf2zh/ocr.py): xoa DUNG NET CHU bang
        # inpaint (nen chuyen mau/anh bia khong hien o chu nhat); khong tach
        # duoc net chu an toan -> che 1 mau nhu cu.
        _patch = None
        if opts.get("ocr_inpaint", True):
            from .ocr_inpaint import clean_line_patch

            _patch = clean_line_patch(
                img, (x0, y0, x1, y1),
                (cover.x0 / sx, cover.y0 / sy, cover.x1 / sx, cover.y1 / sy),
            )
        _flat_table = False
        if b.get("layout_class") == "table" and b.get("layout_bbox"):
            # (c) Vung bang (mo hinh bo cuc): xoa chu trong o xong thi VE LAI
            # duong ke bang tu anh goc (inpaint / che 1 mau an mat duong ke
            # sat chu). Khong lam duoc -> giu cach cu (khong te hon).
            try:
                from .layout_hybrid import restore_rules, table_rules_mask

                _rk = tuple(b["layout_bbox"])
                _rc = _rules_cache
                if (pno, _rk) not in _rc:
                    _rc[(pno, _rk)] = table_rules_mask(img, _rk)
                if _rc[(pno, _rk)] is not None:
                    _cpx = (cover.x0 / sx, cover.y0 / sy, cover.x1 / sx, cover.y1 / sy)
                    # vung ban dich se chiem (1 dong: dung be rong chu that)
                    _nl = len(_lines) if isinstance(_lines, (list, tuple)) else int(_lines or 1)
                    try:
                        _tw = font.text_length(trans, fontsize=size) if _nl <= 1 else rect.width
                    except Exception:  # noqa: BLE001
                        _tw = rect.width
                    _tw = min(rect.width, _tw) + 3
                    _ex0 = rect.x1 - _tw if rtl else rect.x0 - 2
                    _exp = (_ex0 / sx, (rect.y0 + 1) / sy, (_ex0 + _tw + 2) / sx,
                            (rect.y0 + 1 + max(1, _nl) * size * (_lh or 1.25) + 1) / sy)
                    if _patch is None:
                        _bg0 = _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
                        _rr = restore_rules(img, _cpx, _rc[(pno, _rk)], None, _bg0, _exp)
                        if _rr is not None:
                            _patch = (_rr[0], _bg0)
                            _flat_table = True
                    else:
                        _rr = restore_rules(img, _cpx, _rc[(pno, _rk)], _patch[0], exclude_px=_exp)
                        if _rr is not None:
                            _patch = (_rr[0], _patch[1])
                    if _rr is not None:
                        report["table_rule_px_restored"] = report.get("table_rule_px_restored", 0) + _rr[1]
            except Exception:  # noqa: BLE001 - khong ve lai duoc -> giu cach cu, ghi log
                import logging

                logging.getLogger(__name__).warning("ve lai duong ke bang that bai", exc_info=True)
                report["table_rule_errors"] = report.get("table_rule_errors", 0) + 1
        if _patch is not None:
            bg = _patch[1]
            page.insert_image(cover, stream=_patch[0], overlay=True)
            if not _flat_table:
                report["inpainted_lines"] = report.get("inpainted_lines", 0) + 1
            # moi anh va chen vao trang deu phai dem (kiem chung sau xuat
            # so so anh: thieu dem -> bao nham E-IMAGE-COUNT).
            _ipp = report.setdefault("inpainted_by_page", {})
            _ipp[pno] = _ipp.get(pno, 0) + 1
        else:
            bg = _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
            page.draw_rect(cover, color=bg, fill=bg, overlay=True)
        rc = page.insert_textbox(
            rect,
            trans,
            fontsize=size,
            fontname=spec["fontname"],
            fontfile=spec["fontfile"],
            color=_text_color_for_bg(bg),
            align=2 if rtl else 0,
            lineheight=_lh,
        )
        if rc < 0:
            # Hiem: viet that that bai du da dry-run - viet lai dong goc.
            # B-02/B-11: dung font theo script cua dong goc (helv lam
            # mat dau tieng Viet) va mau tuong phan voi nen.
            _rspec = resolve_font(_script_lang_of_text(text), False)
            page.insert_textbox(
                fitz.Rect(cover.x0, cover.y0 - 1, cover.x1, cover.y0 - 1 + cover.height + 2),
                text,
                fontsize=base,
                fontname=_rspec["fontname"],
                fontfile=_rspec["fontfile"],
                color=_text_color_for_bg(bg),
                lineheight=_leading_for(src, base),
            )
            report["warnings"].append(
                f"Trang {pno + 1} (scan): viết bản dịch thất bại - đã khôi phục dòng gốc: {sref}"
            )
            report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        if not is_fallback:
            report["translated_blocks"] += 1


# ------------------------------------------------------------------ dieu phoi
def layout_output_path(src_path, lang, dual=False):
    """Ten file dau ra theo quy uoc giong VI (A-11):
    translated/<ten>-<ngon_ngu>.pdf, song ngu them -dual.
    vd: Sach.pdf -> translated/Sach-vi.pdf (dual: Sach-vi-dual.pdf)."""
    stem = os.path.splitext(os.path.basename(src_path))[0]
    suffix = f"-{lang}-dual.pdf" if dual else f"-{lang}.pdf"
    return os.path.join(os.path.dirname(src_path), "translated", stem + suffix)


def safe_publish(tmp_path, dst_path, overwrite=False, retries=9):
    """Publish file tam thanh file dich (A-11, y tuong lop 2 cua VI):
    os.replace (nguyen tu tren cung o dia) voi 9 lan thu lai + backoff
    (Windows hay khoa file tam thoi), neu van that bai thi copyfile.
    Tra ve ("ok", dst) | ("skipped", dst) | ("error", ly_do).
    File dich da ton tai + khong cho ghi de -> 'skipped' (khong xoa
    file cu, khong ghi de lang)."""
    if os.path.exists(dst_path) and not overwrite:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
        return "skipped", dst_path
    os.makedirs(os.path.dirname(dst_path) or ".", exist_ok=True)
    last_err = None
    delay = 0.1
    for _attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return "ok", dst_path
        except OSError as e:
            last_err = e
            time.sleep(delay)
            delay = min(delay * 2, 2.0)
    try:
        shutil.copyfile(tmp_path, dst_path)
        os.remove(tmp_path)
        return "ok", dst_path
    except OSError as e:
        return "error", str(e or last_err)


def _new_report(src_path, n_pages):
    return {
        "pages": n_pages,
        "translated_blocks": 0,
        "skipped_blocks": 0,
        "warnings": [],
        "src": os.path.basename(src_path),
        "status": "ok",
        "failure_reasons": Counter(),
        "preserved_pages": [],
        "scan_pages": [],
        "audit": None,
        "offline_blocks": 0,
    }


def _refuse_empty(report):
    """A-11: tu choi giao file khi 0 block dich duoc MA KHONG CO LY
    DO nao duoc ghi lai. Co ly do = trang bao toan / trang scan giu
    lai / block co y giu nguyen / loi da ghi vao failure_reasons -
    khi do file giao la ban sao goc kem canh bao ro rang, khong phai
    file rong."""
    if report["translated_blocks"] > 0:
        return False
    if report["preserved_pages"] or report["scan_pages"]:
        return False
    if report["skipped_blocks"] > 0:
        return False
    if report["failure_reasons"]:
        return False
    return True


def _dual_output_path(mono_path):
    """Duong dan ban song ngu canh ban don ngu: <ten>-vi.pdf ->
    <ten>-vi-dual.pdf (khop layout_output_path(dual=True))."""
    return os.path.splitext(mono_path)[0] + "-dual.pdf"


def _build_dual_pdf(src_path, mono_path, opts, report, force=False):
    """Xuat them ban song ngu (A-23) tu file goc + file mono vua dich.
    Loi song ngu KHONG lam hong ban mono (chi ghi warning) - ban don
    ngu la san pham chinh. force=True: mono moi dich thi song ngu cung
    lam moi; force=False: chi lam khi file dual chua co."""
    if not opts.get("bilingual"):
        return
    style = bilingual_style_from_settings(opts)
    dual_path = _dual_output_path(mono_path)
    if os.path.exists(dual_path) and not force and not opts.get("overwrite", False):
        report.setdefault("bilingual", {"path": dual_path, "style": style, "skipped": True})
        return
    # v1.6.6 (failover tu dong): kieu song ngu nay loi -> TU THU kieu
    # khac (side-by-side -> alternating -> layers), khong de job mat
    # ban song ngu chi vi 1 kieu loi. Chi khi tat ca kieu deu loi moi
    # ghi warning + tra mono (ban don ngu la san pham chinh).
    styles = [style] + [s for s in ("side-by-side", "alternating", "layers") if s != style]
    dual_rep = None
    used_style = None
    last_exc = None
    for try_style in styles:
        try:
            _out, dual_rep = export_bilingual_pdf_xobject(
                src_path, mono_path, dual_path, style=try_style
            )
            used_style = try_style
            break
        except Exception as e:  # noqa
            last_exc = e
            continue
    if used_style is None:
        # V-raw: warning + truong "error" (hien trong bao cao chat luong)
        # chi mang MA LOI, khong nhung raw exception (duong dan file,
        # traceback). Chi tiet day du ghi vao log.
        _code = classify_exception(last_exc)[0]
        log_event("WARNING", _code, f"Khong xuat duoc ban song ngu: {last_exc}")
        report["warnings"].append(
            f"Không xuất được bản song ngữ ({_code}) - bản đơn ngữ vẫn được giao"
        )
        report["bilingual"] = {"path": None, "style": style, "error": _code}
        return
    if used_style != style:
        report["warnings"].append(
            f"Bản song ngữ kiểu {style} lỗi - đã tự xuất kiểu {used_style} thay thế"
        )
        log_event(
            "WARNING",
            "E-OUT-01",
            f"Ban song ngu kieu {style} loi, tu doi sang {used_style}: {last_exc}",
        )
    report["bilingual"] = {
        "path": dual_path,
        "style": used_style,
        "links_kept": dual_rep.get("links_kept"),
        "links_total": dual_rep.get("links_total"),
        "toc_entries": dual_rep.get("toc_entries"),
        "warnings": dual_rep.get("warnings", []),
    }
    for w in dual_rep.get("warnings", []):
        report["warnings"].append(f"Song ngữ: {w}")


def translate_pdf_layout(src_path, dst_path, translator, opts, tesseract_cmd=None, progress=None):
    """Dich toan bo PDF giu nguyen bo cuc. Tra ve bao cao.

    Luong an toan (A-11, A-05): ton tai? -> bo qua (khong dich lai);
    dich vao file .tmp -> audit -> publish (rename). File rong (0
    block dich duoc, khong co ly do) -> raise, khong tao file.
    dst_path None -> tu tinh theo quy uoc translated/<ten>-<lang>.pdf.
    Ghi de: opts['overwrite'] neu co; mac dinh: dst TRUYEN RO (Save-As,
    test, script - nguoi goi da chon file dich) thi ghi de (dich moi);
    dst TU TINH (batch, translated/<ten>-<lang>.pdf) thi KHONG ghi de
    (bo qua file da co de khoi dich lai ca lo). Ly do: file dich cu co
    the do code cu tao ra (vd: /tmp/real_book_vi.pdf tu truoc khi co
    fallback A-17) - bo qua no se giao file cu, sai. GUI batch muon
    bo qua thi truyen overwrite=False (checkbox 'Ghi de')."""
    explicit_dst = dst_path is not None
    if dst_path is None:
        dst_path = layout_output_path(src_path, opts.get("dst_lang", "vi"), opts.get("dual", False))
    # B-10: dich de ra trung file goc se ghi de mat ban goc (publish
    # rename .tmp -> dst khong phan biet) - tu choi ngay tu dau, truoc
    # khi mo/dich bat ky gi. So sanh theo duong dan tuyet doi + chuan
    # hoa (Windows khong phan biet hoa/thuong).
    if os.path.normcase(os.path.abspath(dst_path)) == os.path.normcase(os.path.abspath(src_path)):
        raise PDFError("File dịch trùng file gốc - chọn tên file dịch khác để không mất bản gốc")
    # B-09: probe suc khoe file TRUOC khi dich (A-27 viet san nhung
    # chua ai goi - file hong truoc day crash giua chung bang
    # FileDataError tho). Probe that bai -> tu choi ngay voi ma loi
    # E-PDF ro rang thay vi dich nua chung moi hong.
    _ok, _code, _detail = probe_pdf_health(src_path)
    if not _ok:
        raise PDFError(f"{_code}: {_detail}")
    overwrite = bool(opts.get("overwrite", explicit_dst))
    if os.path.exists(dst_path) and not overwrite:
        _rep = {
            **_new_report(src_path, 0),
            "status": "skipped",
            "warnings": [f"File dich da ton tai, bo qua (bat 'Ghi de' de dich lai): {dst_path}"],
        }
        # V1 (A-23): mono da co tu truoc, tick song ngu sau thi van lam
        # ban dual neu chua co (khong can dich lai - chi ghep XObject).
        _build_dual_pdf(src_path, dst_path, opts, _rep, force=False)
        return _rep
    doc = fitz.open(src_path)
    # PDF ma hoa: truoc day roi thang vao ham dich roi crash giua chung
    # bang "ValueError: document closed or encrypted", lam hong ca dot
    # xuat bo cuc. Bao ro ngay tu dau de giao dien bo qua file nay.
    if doc.needs_pass:
        doc.close()
        raise PDFError("PDF bi khoa bang mat khau - hay mo khoa truoc khi dich")
    out = fitz.open()
    tmp_path = None
    try:
        dst_dir = os.path.dirname(dst_path) or "."
        os.makedirs(dst_dir, exist_ok=True)
        tmp_path = os.path.join(dst_dir, "." + os.path.basename(dst_path) + ".tmp")
        report = _translate_pdf_layout_inner(
            doc, out, src_path, tmp_path, translator, opts, tesseract_cmd, progress
        )
        # A-11: tu choi giao file rong (khong co ly do) - khong tao file.
        if _refuse_empty(report):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
            raise PDFError(
                "Không dịch được đoạn nào và không có lý do ghi lại - "
                "không giao file (kiểm tra lại nhà cung cấp / file gốc)"
            )
        # A-05: audit file tam truoc khi publish.
        audit = audit_layout_pdf(src_path, tmp_path, report.get("inpainted_by_page"))
        report["audit"] = audit
        if audit["errors"]:
            report["status"] = "loi_kiem_chung"
            report["warnings"].append(
                f"Kiểm chứng sau xuất phát hiện {len(audit['errors'])} lỗi "
                f"(mã: {', '.join(sorted({e['code'] for e in audit['errors']}))}) - "
                "file vẫn được giao, hãy kiểm tra lại"
            )
        status, info = safe_publish(tmp_path, dst_path, overwrite=overwrite)
        tmp_path = None  # da publish hoac da xoa tmp
        if status == "error":
            raise PDFError(f"Không ghi được file dịch: {info}")
        if status == "skipped":
            report["status"] = "skipped"
            report["warnings"].append(f"File dịch đã tồn tại, bỏ qua: {os.path.basename(dst_path)}")
            # Mono cu van nam do: chi lam dual neu chua co.
            _build_dual_pdf(src_path, dst_path, opts, report, force=False)
        elif status == "ok":
            # V1 (A-23): mono moi xuat xong -> xuat them ban song ngu neu tick.
            _build_dual_pdf(src_path, dst_path, opts, report, force=True)
        return report
    finally:
        # Loi giua chung cung phai dong file (khong ro handle, khong
        # khoa file dich do tren Windows) va don file tam.
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        try:
            out.close()
        except Exception:
            pass
        try:
            doc.close()
        except Exception:
            pass


def _translate_pdf_layout_inner(
    doc, out, src_path, dst_path, translator, opts, tesseract_cmd=None, progress=None
):
    """Phan chinh cua translate_pdf_layout (da co try/finally o ngoai).
    dst_path o day la file .tmp - publish o lop ngoai (A-11)."""
    from .ocr_engine import SCAN_IMAGE_MIN_COVERAGE, decide_page_ocr, ocr_page, page_scan_coverage
    from .pdf_tools import pdf_render_page

    report = _new_report(src_path, len(doc))
    # A-23: giu link cua file goc trong file mono. insert_pdf copy
    # tung trang rieng le nen link GOTO tro toi trang chua co trong
    # file dich bi roi mat (do that bang probe). Thu thap link goc
    # truoc, gan lai sau khi dich xong ca cuon (so trang va toa do
    # trang giong het goc). Chi GOTO + URI; loai khac bo qua.
    # B-06: insert_pdf mac dinh copy luon link URI -> link URI nao
    # nam ngoai vung redact se bi nhan doi (copy 1 lan + gan lai 1
    # lan). Nen khi thu thap link thanh cong thi insert_pdf(links=0)
    # de vong gan lai la nguon duy nhat (dong thoi sua luon GOTO tren
    # trang xoay nhung _unrotate_link); chi khi thu thap that bai moi
    # de insert_pdf copy nhu cu de khoi mat link.
    _links_ok = True
    try:
        _src_links = [doc[pno].get_links() for pno in range(len(doc))]
    except Exception:
        _src_links = []
        _links_ok = False
    for pno in range(len(doc)):
        src_page = doc[pno]
        # Copy trang goc thanh trang that (khong phai XObject) de redaction
        # va chen chu hoat dong duoc.
        out.insert_pdf(doc, from_page=pno, to_page=pno, links=0 if _links_ok else 1)
        page = out[pno]
        # A-08: dung chung decide_page_ocr() voi GUI xem truoc (khong
        # tu so nguong rieng): "off" thi khong OCR trang nao, "auto"
        # thi OCR khi trang co it hon 40 ky tu VA co anh scan phu kin
        # trang, "forced" thi OCR ca trang da co text. Chi tinh anh
        # theo DIEN TICH PHU (page_scan_coverage): trang text co hinh
        # minh hoa nho (vd: 1% dien tich) van di duong text, khong bi
        # day nham sang duong OCR lam lop chu OCR chong len lop text
        # goc (A5) va lam mat bao ve cong thuc (A-16).
        _needs_ocr, _ocr_reason = decide_page_ocr(
            src_page.get_text("text"),
            opts,
            has_scan_image=page_scan_coverage(src_page) >= SCAN_IMAGE_MIN_COVERAGE,
        )
        if not _needs_ocr:
            translate_text_page(page, src_page, translator, opts, report, pno)
        else:
            # Trang scan: OCR loi (vd: chua cai Tesseract) thi GIU NGUYEN
            # trang goc va ghi canh bao - khong duoc lam hong ca cuon sach.
            try:
                img = pdf_render_page(src_path, pno, dpi=int(opts.get("ocr_dpi", 300)))
                res = ocr_page(img, opts["src_lang"], opts, tesseract_cmd)
                blocks = res["blocks"]
                low = sum(
                    1
                    for b in blocks
                    if isinstance(b.get("conf"), (int, float)) and 0 <= b["conf"] and not _ocr_conf_ok(b)
                )
                report["scan_pages"].append(
                    {"page": pno + 1, "blocks": len(blocks), "low_conf": low}
                )
                # A-17: trang scan fail-closed theo muc trang: khong co
                # dong OCR nao -> giu nguyen trang; >50% dong tin cay
                # thap -> giu nguyen ca trang (khong dich nua trang,
                # nua trang goc - nguoi doc khong biet dau la dich).
                if not blocks:
                    report["warnings"].append(
                        f"Trang {pno + 1} (scan): OCR không tìm được dòng chữ nào - "
                        "giữ nguyên trang gốc"
                    )
                    report["failure_reasons"]["trang_scan_ocr_loi"] += 1
                elif low * 2 > len(blocks):
                    report["warnings"].append(
                        f"Trang {pno + 1} (scan): {low}/{len(blocks)} dòng scan tin cậy thấp "
                        f"(< {OCR_MIN_CONF}) - giữ nguyên cả trang gốc"
                    )
                    report["failure_reasons"]["trang_scan_ocr_loi"] += 1
                else:
                    # fix45: ngon ngu OCR da nhan dien (bia "Tu nhan dien" ->
                    # en) dung lam ngon ngu GOC khi dich tung dong - dong
                    # ngan ("CLINICAL") khong tu doan duoc, offline can biet.
                    _o = opts
                    if opts.get("src_lang") == "auto" and res.get("ocr_lang_detected"):
                        _o = dict(opts, src_lang=res["ocr_lang_detected"])
                    # Mo hinh bo cuc (lai): bao ve vung hinh/cong thuc/trang
                    # tri + thu tu doc. Loi/khong co -> duong cu (da bao).
                    _apply_layout_model(img, blocks, _o, report, pno)
                    overlay_ocr_page(page, img, blocks, translator, _o, report, pno)
                report["warnings"].extend(f"Trang {pno + 1} (scan): {w}" for w in res["warnings"])
            except Exception as e:
                # V-raw: warning chi mang ma E-OCR-02 (khop anh xa
                # failure_reasons "trang_scan_ocr_loi" -> E-OCR-02),
                # khong nhung raw exception (duong dan tessdata,
                # traceback) ra user. Chi tiet day du ghi vao log.
                log_event(
                    "WARNING",
                    "E-OCR-02",
                    f"OCR trang {pno + 1} loi: {e}",
                    {"page": pno + 1},
                )
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): không OCR được - giữ nguyên trang gốc (E-OCR-02)"
                )
                report["failure_reasons"]["trang_scan_ocr_loi"] += 1
                if not any(s["page"] == pno + 1 for s in report["scan_pages"]):
                    report["scan_pages"].append(
                        {"page": pno + 1, "blocks": 0, "low_conf": 0, "error": str(e)}
                    )
        if progress:
            progress(pno + 1, len(doc))
    # A-19: kiem tra so/lieu tren file DICH (chi trang text - trang
    # scan so lay tu OCR nen khong so duoc voi goc).
    for pno in range(len(doc)):
        if src_page_is_text(doc, pno):
            src_text = doc[pno].get_text("text")
            dst_text = out[pno].get_text("text")
            msg = check_numbers(src_text, dst_text)
            if msg:
                report["warnings"].append(f"Trang {pno + 1}: {msg}")
                report["failure_reasons"]["mat_so_tren_file"] += 1
    # A-23 (tiep): gan lai link goc vao file mono truoc khi save.
    # get_links tra ve toa do HIEN THI (sau /Rotate), con insert_link
    # yeu cau toa do GOC cua trang - phai doi ve toa do goc truoc
    # (xem exporter._unrotate_link) neu khong link tren/trang xoay
    # se bi xoay doi 2 lan (vd: 'to' (40,80) -> (802,762)).
    for pno, links in enumerate(_src_links):
        if pno >= len(out):
            continue
        for link in links:
            try:
                kind = link.get("kind")
                tgt = None
                if kind == 1 and link.get("page") is not None:
                    tgt = doc[link["page"]]
                ulink = _unrotate_link(link, doc[pno], tgt)
                if kind == 1 and link.get("page") is not None:
                    d = {
                        "kind": 1,
                        "from": fitz.Rect(ulink["from"]),
                        "page": link["page"],
                    }
                    if ulink.get("to") is not None:
                        d["to"] = fitz.Point(ulink["to"])
                    if link.get("zoom"):
                        d["zoom"] = link["zoom"]
                    out[pno].insert_link(d)
                elif kind == 2 and link.get("uri"):
                    out[pno].insert_link(
                        {"kind": 2, "from": fitz.Rect(ulink["from"]), "uri": link["uri"]}
                    )
            except Exception:
                continue
    # A-27 (nhom 2): sach day (>= 200 trang) hoac file lon (>= 50 MB)
    # luu nhe (garbage=1, khong nen) de buoc save cuoi khong ket RAM;
    # sach thuong luu day du (garbage=3, deflate).
    try:
        src_size = os.path.getsize(src_path)
    except Exception:
        src_size = 0
    out.save(dst_path, **light_save_options(len(doc), src_size))
    return report


def src_page_is_text(doc, pno):
    """Trang co lop chu khong (de A-19 chi kiem so tren trang text)."""
    try:
        return bool(doc[pno].get_text("text").strip())
    except Exception:
        return False


def format_layout_report(report):
    # v1.6.6 (Buoc 4, V-43): bao cao copy duoc chi ghi TEN FILE, khong
    # ghi full path (lo duong dan cua user).
    lines = [
        f"File: {os.path.basename(report['src'])}",
        f"Số trang: {report['pages']}",
        f"Trạng thái: {report.get('status', 'ok')}",
        f"Đoạn đã dịch: {report['translated_blocks']} | "
        f"Đoạn giữ nguyên (số/công thức): {report['skipped_blocks']}",
    ]
    if report.get("offline_blocks"):
        lines.append(
            f"Đoạn {OFFLINE_MARK}: {report['offline_blocks']}"
            " (sẽ tự động dịch lại khi dịch vụ trực tuyến hoạt động)"
        )
    reasons = report.get("failure_reasons") or {}
    if reasons:
        lines.append("Lý do giữ nguyên/thất bại:")
        for k in sorted(reasons):
            lines.append(f"  - {k}: {reasons[k]}")
    preserved = report.get("preserved_pages") or []
    if preserved:
        lines.append("Trang giữ nguyên cả trang: " + ", ".join(f"{p} ({k})" for p, k in preserved))
    scan = report.get("scan_pages") or []
    if scan:
        lines.append(
            "Trang scan: "
            + ", ".join(f"{s['page']} ({s['blocks']} dòng, {s['low_conf']} yếu)" for s in scan)
        )
    audit = report.get("audit")
    if audit:
        lines.append(
            f"Kiểm chứng sau xuất: {len(audit['errors'])} lỗi, {len(audit['warnings'])} cảnh báo"
        )
        for e in audit["errors"][:10]:
            # B-01: audit error chi co key code/page/detail (xem
            # output_audit.py) - doc e['message'] crash KeyError
            # ngay luc user can bao cao nhat.
            pg = f"trang {e.get('page')}" if e.get("page") else "không rõ trang"
            lines.append(f"  - [{e['code']}] {pg}: {e.get('detail', '')}")
    bil = report.get("bilingual")
    if bil and bil.get("path"):
        # Duong dan file song ngu GIU NGUYEN full path: user can mo
        # thang file tu bao cao (khac voi dong "File:" o tren chi ghi
        # ten file goc de khong lo duong dan).
        _bil_line = f"Bản song ngữ ({bil.get('style', 'side-by-side')}): {bil['path']}"
        if bil.get("links_total") is not None:
            _bil_line += f" | link giữ {bil.get('links_kept')}/{bil.get('links_total')}"
        if bil.get("skipped"):
            _bil_line += " (đã có từ trước)"
        lines.append(_bil_line)
    elif bil and bil.get("error"):
        lines.append(f"Bản song ngữ: lỗi ({bil['error']}) - bản đơn ngữ vẫn được giao")
    if report["warnings"]:
        lines.append(f"Cảnh báo ({len(report['warnings'])}):")
        lines += [f"  - {w}" for w in report["warnings"][:25]]
    else:
        lines.append("Không có cảnh báo - bố cục giữ nguyên.")
    return "\n".join(lines)
