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

import contextlib
import io
import itertools
import os
import re
import shutil
import threading
import time
import uuid
from collections import Counter

try:
    import pymupdf as fitz  # PyMuPDF (ten moi, khong canh bao deprecated)
except ImportError:
    import fitz  # PyMuPDF (ten cu, van dung duoc)


# CHAPEL FIX (15/12, trang mo chuong treo >10 phut/trang): PyMuPDF
# JM_add_annot_id cap ten /NM bang cach quet danh sach ten cua trang
# (`stem_id not in names`, list) trong vong i=0..n cho MOI chu thich
# them -> O(N^3) khi trang co nhieu khung redact/vang. Cap ten O(1):
# counter toan tien trinh + token phien ngau nhien -> duy nhat tren moi
# trang (ke ca file mo lai tu phien truoc, token khac), dung ngu nghia
# /NM nhu ban goc. Thu vien doi API/khong co ham nay -> giu nguyen ban
# goc (khong bao gio lam hong duong dich vi toi uu toc do).
_ANNOT_ID_COUNTER = itertools.count()
_ANNOT_ID_TOKEN = uuid.uuid4().hex[:8]


def _install_fast_annot_id():
    try:
        from pymupdf import mupdf as _mupdf

        _orig = fitz.JM_add_annot_id
        if getattr(_orig, "_sachdich_fast", False):
            return

        def _fast_annot_id(annot, stem):
            annot_obj = _mupdf.pdf_annot_obj(annot)
            sid = f"sd-{_ANNOT_ID_TOKEN}-{stem}{next(_ANNOT_ID_COUNTER)}"
            name = _mupdf.pdf_new_string(sid, len(sid))
            _mupdf.pdf_dict_puts(annot_obj, "NM", name)
            try:
                fitz._pdf_annot_page(annot).doc().m_internal.resynth_required = 0
            except Exception:  # noqa: BLE001 - chi la co bao MuPDF, nhu ban goc
                pass

        _fast_annot_id._sachdich_fast = True
        fitz.JM_add_annot_id = _fast_annot_id
    except Exception:  # noqa: BLE001 - PyMuPDF ban khac: giu cach cap ten goc
        pass


_install_fast_annot_id()


def _redact_apply(page, rect_fills):
    """CHAPEL FIX (15/12): xoa chu bang khung redact, khong treo trang
    mo chuong. Ba lop:
    1) Khu trung khung giong het (cung toa do + cung mau to): trang
       mo chuong Chapel co 5.702 khung nhung chi 97 khung duy nhat
       (bang gia nhan ban o) -> them 5.702 chu thich redact lam
       PyMuPDF cham bac hai/ba, treo >5 phut/trang.
    2) Goi thang MuPDF C `page._apply_redactions` thay vo Python
       `apply_redactions`: vo Python liet ke `page.annots()` (moi chu
       thich quet lai danh sach) -> 3.000 khung mat 43,9 s tren PC
       nguoi dung, duong thang mat 1,3 s. Khong co ham thang (ban
       PyMuPDF khac) -> quay ve vo Python nhu cu.
    3) Mau to khung ve lai sau khi xoa, dung ngu nghia vo Python
       (fill=(1,1,1) to trang, fill=False khong to).
    Tra ve so khung that da them (sau khu trung)."""
    seen, uniq = set(), []
    for rect, fill in rect_fills:
        r = fitz.Rect(rect)
        key = (round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2),
               tuple(fill) if fill else False)
        if key in seen or r.is_empty or r.is_infinite:
            continue
        seen.add(key)
        uniq.append((r, fill))
    if not uniq:
        return 0
    for r, fill in uniq:
        page.add_redact_annot(r, fill=fill)
    direct = getattr(page, "_apply_redactions", None)
    if callable(direct):
        # text=0 xoa chu, images=0 giu anh, graphics=0 giu ke bang
        # (= PDF_REDACT_IMAGE_NONE / PDF_REDACT_LINE_ART_NONE).
        if not direct(0, 0, 0):
            raise ValueError("Error applying redactions.")
        shape = page.new_shape()
        for r, fill in uniq:
            if fill:
                shape.draw_rect(r)
                shape.finish(fill=fill, color=fill)
        shape.commit()
    else:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                              graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    return len(uniq)


from . import config
from . import para_record as _para_record  # PMT-2 (1.6.8): ho so doan, chi ghi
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
from .exporter import subset_fonts_file as _subset_fonts_file  # MEM (G10)
from .fontfix import clean_font_path
from .layout import (
    HYPHEN_KEEP_FIRST,  # noqa: F401 - giu ten cu cho test/code ngoai
    BookHyphenForms,
    hyphen_keep,
    banded_reading_key,
    classify_preserved_page,
    split_list_page_blocks,
)
from .output_audit import audit_layout_pdf
from .pdf_outline import carry_outline as _carry_outline  # AE
from .pdf_outline import named_link_to_goto as _named_link_to_goto  # AE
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


# FIXS-2 (do that tren Windows 29/11/2026: 16 khoi / 7 trang sach that bi giu goc vi
# "font dich thieu ky tu"): sach in dung KY TU TRINH BAY (EN/EM SPACE U+2002/U+2003,
# HYPHEN U+2010...) ma Times New Roman/Arial cua Windows khong co glyph, va Windows
# khong co DejaVu/Liberation de du phong. Cac ky tu nay co ban tuong duong HIEN THI
# Y HET trong moi font -> thay bang ban tuong duong (chi khi font THIEU va font CO ky
# tu thay the) thay vi bo ca khoi. Khong dung toi chu/so/dau cau co nghia.
_TYPO_EQUIV = {
    **{chr(c): " " for c in range(0x2000, 0x200B)},  # cac loai khoang trang co do rong
    "\u202f": " ",  # NARROW NO-BREAK SPACE
    "\u205f": " ",  # MEDIUM MATHEMATICAL SPACE
    "\u2010": "-",  # HYPHEN
    "\u2011": "-",  # NON-BREAKING HYPHEN
    "\u2043": "-",  # HYPHEN BULLET
    "\u00a0": " ",  # NO-BREAK SPACE (font cu co the thieu)
    # TILDE OPERATOR "∼12 mg/mL" (= xap xi): Times/Arial Windows thieu (do that b01_p098,
    # bang Ig) -> "~" cung nghia, co trong moi font Latin.
    "\u223c": "~",
}


def _typo_fix(font, text):
    """Thay ky tu trinh bay font THIEU bang ban tuong duong font CO (FIXS-2).
    Ky tu khong co tuong duong giu nguyen -> buoc kiem glyph phia sau van giu goc + bao."""
    if not text:
        return text
    miss = [c for c in _missing_glyph_chars(font, text) if c in _TYPO_EQUIV]
    for c in miss:
        sub = _TYPO_EQUIV[c]
        try:
            if sub == " " or font.has_glyph(ord(sub)):
                text = text.replace(c, sub)
        except Exception:  # noqa: BLE001
            continue
    return text


# FIXS-2: font du phong co san tren Windows (Segoe UI co day du tieng Viet + nhieu ky
# hieu; Segoe UI Symbol cho ky hieu toan/mui ten). Linux van dung DejaVu/Liberation.
_WIN_FALLBACKS = tuple(
    (clean_font_path(find_font_file([r])), tag, clean_font_path(find_font_file([b])) if b else "",
     clean_font_path(find_font_file([i])) if i else "", clean_font_path(find_font_file([bi])) if bi else "")
    for r, tag, b, i, bi in (
        ("segoeui.ttf", "segoeui", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
        ("tahoma.ttf", "tahoma", "tahomabd.ttf", "", ""),
        ("seguisym.ttf", "seguisym", "", "", ""),
    )
)


def _fallback_font_for(text, dst_lang, bold=False, italic=False):
    """Tim font du glyph cho toan bo text (A-06): thu DejaVu roi
    Liberation. Tra ve (spec, font) hoac (None, None) neu khong font
    nao du - khi do phai GIU NGUYEN block goc, khong de tofu.
    italic: uu tien ban nghieng that; neu chi co ban thuong thi
    spec['shear']=True (nghieng tong hop o buoc viet)."""
    for path, tag, bold_path, ital_path, bi_path in (
        (_DEJAVU, "dejavu", _DEJAVU_B, _DEJAVU_I, _DEJAVU_BI),
        (_LIBER, "liberation", _LIBER_B, _LIBER_I, _LIBER_BI),
        *_WIN_FALLBACKS,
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


def _group_horiz_lines(recs):
    """FIXS-6 (dem Windows 29/11, sach that b02_p291/b01_p545): chia cac dong NGANG cua 1
    block PyMuPDF thanh nhom (moi nhom = 1 block SDP). Truoc day moi dong ngang cua 1 block
    gop thanh 1 khoi -> nhan truc '0'..'9' + tieu de truc, nhan hang bang 'alone' + o so
    '205', '0' thanh 1 doan dich, nen trang phu ca vung -> so bi che/mat, khong to vang.
    - cung baseline (<= 0.5*co chu) ma khe ngang > 1.5*co chu = o/nhan rieng -> tach;
    - khac baseline: chung nhom khi ke nhau (<= 1.9*co chu, du cho buoc dong rong ma
      _merge_paragraph_lines nhan) VA khoang ngang chong len nhau (dong cua 1 doan);
      xa hon / khong chong ngang (nhan ben trai + chu ben phai) -> tach;
    - dong CHI SO/ky hieu (khong co chu cai: nhan truc, o so) chi gop doc vao doan chu khi
      la dong cuoi/dau thang le trai cua doan (vd '2010.') va hang cua no khong bi tach o;
    - chi so tren/duoi dung thanh dong rieng (baseline lech < 0.9*co, sat ngang <= 0.3*co)
      -> gop vao dong chua no.
    Block 1 nhom tra ve dung nhu cu (thu tu dong + noi bang khoang trang)."""
    if len(recs) <= 1:
        return [[(r, " ") for r in recs]]
    clusters = []
    for r in sorted(recs, key=lambda r: (r["baseline"], r["r0"])):
        for c in clusters:
            if abs(c["baseline"] - r["baseline"]) <= 0.5 * max(c["size"], r["size"]):
                c["lines"].append(r)
                break
        else:
            clusters.append({"baseline": r["baseline"], "size": r["size"], "lines": [r]})
    segs = []
    for ci, c in enumerate(clusters):
        ordered = sorted(c["lines"], key=lambda r: r["r0"])
        cur, s_r0, s_r1 = [ordered[0]], ordered[0]["r0"], ordered[0]["r1"]
        cl_segs = []
        for nxt in ordered[1:]:
            size = max(max(x["size"] for x in cur), nxt["size"])
            # Khoang trang ASCII o mep (" in this system.", "The energy is ") = noi tiep 1 cau
            # (cong thuc noi dong / doi kieu chu) -> khong tach; o bang that khong co (do 10 trang
            # that: 37/37 khe chu|chu lon deu khong co). O chi-so luon tach (nhan truc, o so).
            _cont = (cur[-1]["text"].endswith(" ") or nxt["text"].startswith(" ")) and not (
                is_number_only(cur[-1]["text"]) or is_number_only(nxt["text"]))
            # FIXEYE-5 (nhom 8, G4 p2 that: 3 o "Hypoxia | Cytotoxins | γ-irradiation" khe 10 pt o co 7.5 pt
            # = 1.33 em bi gop 1 khoi -> dich gop + ve de 3 o): khe > 1.0 em giua 2 DONG rieng = o rieng.
            if nxt["r0"] - s_r1 > 1.0 * size and not _cont:
                cl_segs.append((cur, s_r0, s_r1))
                cur, s_r0, s_r1 = [nxt], nxt["r0"], nxt["r1"]
            else:
                cur.append(nxt)
                s_r1 = max(s_r1, nxt["r1"])
        cl_segs.append((cur, s_r0, s_r1))
        for lines, r0, r1 in cl_segs:
            segs.append({
                "lines": lines, "r0": r0, "r1": r1, "ci": ci, "n_in_row": len(cl_segs),
                "baseline": sorted(x["baseline"] for x in lines)[len(lines) // 2],
                "size": max(x["size"] for x in lines),
                "num": all(is_number_only(x["text"]) for x in lines),
            })
    if len(segs) == 1:
        return [[(r, " ") for r in sorted(recs, key=lambda r: r["idx"])]]

    def _can_join(s, t):
        if s["ci"] == t["ci"]:
            return False  # cung hang da tach vi khe ngang lon
        sz = max(s["size"], t["size"])
        bd = abs(s["baseline"] - t["baseline"])
        hgap = max(s["r0"], t["r0"]) - min(s["r1"], t["r1"])  # < 0: chong ngang
        if (s["num"] or t["num"]) and bd <= 0.9 * sz and hgap <= 0.3 * sz and min(s["size"], t["size"]) < sz:
            return True  # chi so tren/duoi (co nho hon) dung thanh dong rieng sat chu
        if bd > 1.9 * sz or hgap >= 0:
            return False
        if s["num"] == t["num"]:
            return True
        n = s if s["num"] else t
        o = t if s["num"] else s
        return n["n_in_row"] == 1 and abs(n["r0"] - o["r0"]) <= sz

    parent = list(range(len(segs)))

    def _find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            if _find(i) != _find(j) and _can_join(segs[i], segs[j]):
                parent[_find(j)] = _find(i)
    byroot = {}
    for i, s in enumerate(segs):
        byroot.setdefault(_find(i), []).extend(s["lines"])
    groups = [sorted(v, key=lambda r: r["idx"]) for v in byroot.values()]
    groups.sort(key=lambda g: g[0]["idx"])
    return [[(r, " ") for r in g] for g in groups]


def _table_row_text(t):
    """FIX-F9b (a): dong OCR la 1 HANG BANG bi gop (bat dau bang 2 gia tri so lien tiep: '200.000 160 Hai...',
    '117.000 25 Hai chuỗi')."""
    toks = str(t or "").split()
    return len(toks) >= 2 and all(re.fullmatch(r"[\d.,]+[%]?", x) and re.search(r"\d", x) for x in toks[:2])


_BULLET_START_RE = re.compile(r"^\s*[\u2022\u25aa\u25cf\u25e6\u25a0\u25ab\u2023\u2043\u00b7]\s*\S")

_RUNIN_LABEL_RE = re.compile(r"^\s*[A-Z][A-Za-z\u00C0-\u024F\-]{2,}(?: [A-Za-z\u00C0-\u024F\-]+){0,2}:\s+\S")
_PCT_ITEM_RE = re.compile(r"^\s*\d{1,3}(?:[.,]\d+)?\s?%\s+\S")


_HEAVY_FONT_RE = re.compile(r"bold|black|heavy|semibold|demi", re.I)


def _line_heavy(rec):
    """FIX-F10 (1): dong DAM TOAN BO (moi span co chu deu dam theo co flags hoac ten font)."""
    sp = [s for s in (rec.get("spans") or []) if str(s.get("text") or "").strip()]
    if not sp:
        return False
    return all(bool(int(s.get("flags") or 0) & 16) or bool(_HEAVY_FONT_RE.search(str(s.get("font") or "")))
               for s in sp)


def _heading_break(prev, r, g):
    """FIX-F10 (1, R3): co tach giua dong `prev` va dong `r` trong 1 nhom dong ngang vi 1 trong 2 la TIEU DE
    (dam/co lon hon) khong? Chi tach khi kieu chu khac nhau that (dam toan dong vs thuong, hoac co >= 1.15x)
    va tieu de dung rieng: dong truoc khong ket thuc bang dau noi (- , ; –, gach mem), dong sau khong mo dau
    chu thuong (cau dang chay tiep), va dong truoc KET THUC SOM (ngan hon mep phai nhom > 2 co chu) hoac ket
    thuc bang dau ket cau. Dong tron bang chu dam o giua (run-in cung dong) khong phai dong dam toan bo ->
    khong tach."""
    try:
        pt = str(prev.get("text") or "").rstrip()
        rt = str(r.get("text") or "").lstrip()
        if not pt or not rt:
            return False
        hp, hr = _line_heavy(prev), _line_heavy(r)
        sp_, sr = float(prev.get("size") or 0), float(r.get("size") or 0)
        big_p = sp_ >= 1.15 * sr > 0
        big_r = sr >= 1.15 * sp_ > 0
        if not ((hp != hr) or big_p or big_r):
            return False
        if re.search(r"[,;\-–\xad]$", pt):
            return False
        if rt[:1].islower():
            return False
        size = max(sp_, sr) or 1.0
        rmax = max(float(it[0]["r1"]) for it in g)
        short = float(prev["r1"]) < rmax - 2.0 * size
        final = bool(re.search(r"[.:!?]['\")\]]?$", pt))
        if (hp and not hr) or (big_p and not hr):
            return short or final  # tieu de -> than
        if (hr and not hp) or big_r:
            return short or final  # than ket doan -> tieu de moi
        return False
    except Exception:  # noqa: BLE001 - du lieu dong thieu -> khong tach (nhu cu)
        return False


def _split_bullet_groups(groups):
    """FIXEYE-5 (bo cuc: giu gach dau dong, G1 v3 Box 1.6 that: 5 muc '•' trong 1 block PyMuPDF ->
    gop 1 doan dich, cac muc dinh lien nhau 'IPEX ... • Tế bào T ... • Cải thiện'). Moi dong BAT DAU bang
    ky hieu dau dong (khong phai dong dau nhom) mo 1 nhom moi -> moi muc dich + ve rieng o dung vi tri."""
    out = []
    for g in groups:
        cur = []
        # FIX-F9b (b/c, F8 G4 p4 Fig 9.17 that: hop '90% Minimal change nephritis / 5% Focal ... / 5% Membrano...'
        # gop 1 doan -> ban dich chay lien, mat xuong dong tung muc): >= 2 dong bat dau 'NN%' trong nhom = DANH
        # SACH -> moi dong 'NN%' mo 1 muc moi (dong tiep 'nephritis' van theo muc tren).
        _pct = sum(1 for it in g if _PCT_ITEM_RE.match(it[0].get("text") or "")) >= 2
        _colon_list = False
        try:
            _ci = next((k for k, it in enumerate(g[:-1]) if str(it[0].get("text") or "").rstrip().endswith(":")), None)
            if _ci is not None and len(g) - _ci >= 3:
                _rmax = max(float(it[0]["r1"]) for it in g)
                _l0 = min(float(it[0]["r0"]) for it in g)
                _short = [it for it in g[_ci + 1:-1] if float(it[0]["r1"]) < _rmax - 0.25 * (_rmax - _l0)]
                _colon_list = len(_short) >= 1 and all(
                    abs(float(it[0]["r0"]) - float(g[_ci][0]["r0"])) <= 0.6 * float(it[0]["size"]) for it in g[_ci:])

                def _list_break(prev, r, _rmax=_rmax, _l0=_l0):
                    pt = str(prev.get("text") or "").rstrip()
                    return pt.endswith(":") or float(prev["r1"]) < _rmax - 0.25 * (_rmax - _l0)
        except Exception:  # noqa: BLE001 - du lieu dong thieu -> nhu cu
            _colon_list = False
        for _gi, item in enumerate(g):
            r = item[0]
            if cur and _BULLET_START_RE.match(r.get("text") or "") and r["r0"] <= cur[-1][0]["r0"] + 0.5 * r["size"]:
                out.append(cur)
                cur = []
            elif cur and _pct and _PCT_ITEM_RE.match(r.get("text") or "") and r["r0"] <= cur[0][0]["r0"] + 1.2 * r["size"]:
                out.append(cur)
                cur = []
            elif (cur and _RUNIN_LABEL_RE.match(r.get("text") or "")
                  and abs(float(r["r0"]) - float(cur[0][0]["r0"])) <= 0.6 * float(r["size"])
                  and not re.search(r"[,;\-–]$", str(cur[-1][0].get("text") or "").rstrip())
                  and float(cur[-1][0]["r1"]) < max(float(it[0]["r1"]) for it in g) - 2.0 * float(r["size"])):
                # FIX-F9b (c, F8 G4 p3 Bang 3.8 that: 'Negative for bacterial culture' / 'Pneumocystis: PCR
                # positive...' gop 1 doan -> 'Âm tính với nuôi cấy vi khuẩn Pneumocystis:' (doc nhu Pneumocystis
                # la ket qua cay)): dong truoc NGAN (ket thuc som) + dong sau mo dau 'Nhan:' = muc moi.
                out.append(cur)
                cur = []
                r["_list_item"] = True
            elif cur and _heading_break(cur[-1][0], r, g):
                # FIX-F10 (1, REPLAY-F10 G1 p6 that: hop 'Antibody production according to Ehrlich' / 'Template
                # theories' / 'Selection theories' (dong DAM rieng) nam chung 1 block PyMuPDF voi doan than ->
                # gop 1 doan dich 'Template theories Ehrlich's hypothesis...', mat xuong dong + mat dam, khong
                # vang). Quy tac R3: dong co DO DAM/CO CHU khac dong than ngay sau va ket thuc truoc khi than bat
                # dau = don vi rieng (tieu de). Danh dau de _merge_paragraph_lines / o bang khong gop lai.
                out.append(cur)
                cur = []
                r["_list_item"] = True
                r["_after_heading"] = True
            elif cur and _colon_list and _gi > _ci and _list_break(cur[-1][0], r):
                # FIX-F9b (c, F8 G1 p5 Bang 12.2 o Efficacy that: 'Must evoke ...immunity:' / 'at the appropriate
                # site' / 'of relevant nature (...CD8' / 'T-cell)' / 'of adequate duration' gop 1 doan -> mat xuong
                # dong tung muc): sau dong ket thuc ':' moi dong NGAN (ket thuc som) = het 1 muc -> muc moi.
                # Danh dau de _merge_paragraph_lines khong gop lai.
                out.append(cur)
                cur = []
                r["_list_item"] = True
            cur.append(item)
        if cur:
            out.append(cur)
    return out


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
        return _split_bullet_groups(_group_horiz_lines(recs))
    groups = []
    horiz = [r for r in recs if r["dir"] == (1, 0)]
    if horiz:
        groups.extend(_split_bullet_groups(_group_horiz_lines(horiz)))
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


# PMT-10: dang gach noi trong chinh cuon sach (luat b). Gan theo tai lieu dang doc
# (extract_blocks dat lai moi khi doc 1 trang); cac ham noi dong dung chung.
_CUR_HYPH_FORMS = None


def _doc_hyph_forms(doc):
    f = getattr(doc, "_sd_hyph_forms", None)
    if f is None:
        def _src(doc=doc):
            out = []
            for _pg in doc:
                try:
                    out.append(_pg.get_text())
                except Exception:  # noqa: BLE001 - trang loi: bo qua cho luat (b)
                    continue
            return out

        f = BookHyphenForms(_src)
        try:
            doc._sd_hyph_forms = f
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "_src", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
    return f


def _hyph_join(stem, part, scan=False, forms=None):
    """PMT-10: noi 'stem' (ket thuc bang '-') voi dong sau 'part' (da lstrip)."""
    stem = stem.rstrip()
    if hyphen_keep(stem, part, forms=forms if forms is not None else _CUR_HYPH_FORMS, scan=scan):
        return stem + part
    return stem[:-1] + part


# PMT-8a / PMT-9 (1.6.8): so lieu cua lan extract_blocks gan nhat (core doc ngay sau khi goi).
_PMT8_LAST = {"dup_dropped": 0, "pua_chars": 0}

# G2/N15 (1.6.8): cac cho "except: pass" cu -> GHI LOG + DEM (khong doi cach xu ly). quiet=True: buoc don dep
# (dong file tam, xoa file tam, bo nho dem) chi ghi log, khong tinh la loi noi dung. Con lai: dem theo luot dich ->
# report["internal_errors"] + 1 dong canh bao "App gap N loi nho, da xu ly an toan, trang ...".
_SIL_TL = threading.local()
_SIL_LOG_MAX = 3  # moi cho chi ghi log toi da 3 lan / luot dich (cho trong vong lap)


def _silent(report, where, err, pno=None, quiet=False):
    try:
        items = getattr(_SIL_TL, "items", None)
        logged = getattr(_SIL_TL, "logged", None)
        if logged is None:
            logged = _SIL_TL.logged = Counter()
        logged[where] += 1
        if logged[where] <= _SIL_LOG_MAX:
            log_event("WARNING" if not quiet else "INFO", "E-INT-01",
                      f"G2: loi nho da xu ly an toan o {where}: {type(err).__name__}: {err}")
        if quiet:
            return
        pg = pno + 1 if isinstance(pno, int) else getattr(_SIL_TL, "page", None)
        rec = {"where": where, "page": pg, "error": f"{type(err).__name__}: {str(err)[:120]}"}
        if report is not None:
            report.setdefault("internal_errors", []).append(rec)
        elif items is not None:
            items.append(rec)
    except Exception:  # noqa: BLE001 - bo dem khong bao gio lam hong luot dich
        return


def _silent_begin():
    _SIL_TL.items, _SIL_TL.logged, _SIL_TL.page = [], Counter(), None
    try:  # PREP-6 E3: loi nho o ocr_engine/translator/office trong luot nay cung duoc dem
        from . import silent_log as _sl

        _sl.begin_job()
    except Exception as _e_sl:  # noqa: BLE001
        _silent(None, "silent_log.begin_job", _e_sl, quiet=True)


def _silent_collect(report):
    items = getattr(_SIL_TL, "items", None) or []
    _SIL_TL.items = None
    if items:
        report.setdefault("internal_errors", []).extend(items)
    try:  # PREP-6 E3
        from . import silent_log as _sl

        _ext = _sl.end_job()
        if _ext:
            report.setdefault("internal_errors", []).extend(_ext)
    except Exception as _e_sl:  # noqa: BLE001
        _silent(None, "silent_log.end_job", _e_sl, quiet=True)
    allr = report.get("internal_errors") or []
    if allr:
        from .warn_i18n import wmsg as _w

        pages = sorted({r["page"] for r in allr if r.get("page")})
        report["warnings"].append(_w("g2_internal_errors", n=len(allr),
                                     p=", ".join(str(x) for x in pages[:20]) or "-"))
_WHITE_RGB = 0xFFFFFF


_DAMAGE_PATTERNS = ("premature end of data", "syntax error in content stream", "page may not be correct",
                    "non-page object")


def _page_src_damage(src_page):
    """PMT-2: doc lai lop chu cua trang voi danh sach canh bao MuPDF sach -> tra chuoi canh
    bao lien quan mat chu (rut gon) hoac ''. Chi cac mau da chung minh gan voi mat chu
    (De_xuat_lay_tu_PDFMathTranslate 7b.1). Loi -> '' (khong ket luan)."""
    # Do tren VM 03/12: trang DA doc 1 lan (khong xoa canh bao truoc) thi lan doc sau MuPDF
    # khong bao lai -> doc trang tren 1 ban mo RIENG cua file (moi trang chi doc 1 lan o day).
    try:
        doc = src_page.parent
        fresh = getattr(doc, "_sd_dmg_doc", None)
        if fresh is None:
            fresh = fitz.open(doc.name) if doc.name else None
            try:
                doc._sd_dmg_doc = fresh
            except Exception as _e_sil:  # noqa: BLE001
                _silent(None, "_page_src_damage", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        pg = fresh[src_page.number] if fresh is not None else src_page
        # MuPDF gop canh bao GIONG HET lien tiep (trang truoc cung loi -> trang nay bi nuot):
        # day het canh bao dang treo + 1 canh bao moc rieng de cat chuoi lap.
        try:
            from pymupdf import mupdf as _mu

            _mu.fz_flush_warnings()
            _mu.fz_warn(f"sachdich page mark {src_page.number}")
            _mu.fz_flush_warnings()
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "_page_src_damage", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        fitz.TOOLS.reset_mupdf_warnings()
        pg.get_text("text")
        w = fitz.TOOLS.mupdf_warnings() or ""
        fitz.TOOLS.reset_mupdf_warnings()
    except Exception:  # noqa: BLE001
        return ""
    hits = []
    for ln in str(w).splitlines():
        ll = ln.lower()
        if any(k in ll for k in _DAMAGE_PATTERNS) and ln.strip() not in hits:
            hits.append(ln.strip())
    return "; ".join(hits[:3])


def _wmsg_pt(key, **kw):
    from .warn_i18n import wmsg

    return wmsg(key, **kw)
_C0_BAD_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _src_bad_chars(text):
    """PMT-9/KS-5: so ky tu goc KHONG giai ma duoc trong 1 manh chu tho (truoc khi gop
    khoang trang): U+FFFD, '(cid:N)', ky tu dieu khien C0 (phong khong co ToUnicode/
    Encoding -> MuPDF tra ma glyph tho, vd 'Mi\\x01n' cho 'Mien'). Tab chi tinh khi cung
    manh da co ky tu dieu khien khac (mu -> Tab trong ca thu KS-5). Ky tu vung rieng
    (U+E000-F8FF) KHONG tinh (bullet Symbol/Wingdings that) - chi dem rieng de do tren PC."""
    if not text:
        return 0
    n = text.count("\ufffd") + text.count("(cid:")
    c0 = len(_C0_BAD_RE.findall(text))
    if c0:
        n += c0 + text.count("\t")
    return n


_NC_DPI = 400


def _nc_reread_blocks(src_page, bad_blocks, opts, report, pno):
    """PREP-8 N-C (muc 12d, MAC DINH TAT - cai dat "nc_reread_bad_font"): doan co ky tu goc KHONG giai ma duoc
    (phong thieu bang ma, PMT-9) -> doc lai CHU tu HINH trang (render vung doan _NC_DPI dpi + OCR that ocr_page)
    va dich theo chu doc duoc. Khong doan chu: dung nguyen chu OCR doc. Vet vang 'src_bad' GIU NGUYEN (da them
    truoc) -> nguoi dung van so ban goc. OCR loi / rong / van con ky tu hong -> giu doan nhu cu (cach 1.6.7)."""
    from PIL import Image

    from .ocr_engine import ocr_page

    done = 0
    for b in bad_blocks:
        try:
            r = fitz.Rect(b["bbox"]) + (-2, -2, 2, 2)
            r &= src_page.rect
            if r.is_empty or r.width < 4 or r.height < 4:
                continue
            pix = src_page.get_pixmap(dpi=_NC_DPI, clip=r, alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            res = ocr_page(img, opts.get("src_lang") or "auto", opts, opts.get("tesseract_cmd"))
            txt = (res or {}).get("text") or ""
            olines = [re.sub(r"\s+", " ", x).strip() for x in txt.splitlines()]
            olines = [x for x in olines if x]
            if not olines or not any(c.isalpha() for c in "".join(olines)) or _src_bad_chars("\n".join(olines)):
                continue
            lines = [ln for ln in (b.get("spans") or []) if ln]
            if not lines:
                continue
            if len(olines) == len(lines):
                for ln, t in zip(lines, olines):
                    ln[0]["text"] = t
                    for sp in ln[1:]:
                        sp["text"] = ""
            else:
                lines[0][0]["text"] = " ".join(olines)
                for sp in lines[0][1:]:
                    sp["text"] = ""
                for ln in lines[1:]:
                    for sp in ln:
                        sp["text"] = ""
            b["text"] = " ".join(olines)
            b["src_bad_orig"] = b.get("src_bad")
            b["src_bad"] = 0
            b["nc_reread"] = True
            report.setdefault("_nc_text", {}).setdefault(pno, []).append((tuple(b["bbox"]), b["text"]))
            done += 1
        except Exception as _e:  # noqa: BLE001 - doc lai la phan them; loi -> giu nhu cu, KHONG im lang
            log_event("WARNING", "E-LAY-01", f"N-C doc lai doan phong hong loi: {type(_e).__name__}: {_e}")
    if done:
        report.setdefault("nc_reread", {})[pno + 1] = done
        report.setdefault("warnings", []).append(f"Trang {pno + 1}: " + _wmsg_pt("nc_reread", n=done))
    return done


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _pmt8_drop_dups(d):
    """PMT-8a: bo ban chu AN (che do ve 3/7, alpha 0) hoac TRANG trung CA chu LAN cho
    (IoU >= 0.7) voi 1 chu nhin thay khong trang. KHONG BAO GIO bo chu chi vi no trang
    (nhan trang tren nen toi that, med5 co 63 ky tu) hay chi vi no an (lop tim kiem rieng).
    Sua d tai cho (span/dong/khoi rong bi bo). Tra so manh da bo."""
    def _norm(t):
        return re.sub(r"\s+", " ", t or "").strip()

    def _weak(sp):
        return sp.get("alpha", 255) == 0 or sp.get("color") == _WHITE_RGB

    strong = {}
    strong_lines = {}
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            sps = ln.get("spans", [])
            for sp in sps:
                t = _norm(sp.get("text"))
                if t and not _weak(sp):
                    strong.setdefault(t, []).append(tuple(sp["bbox"]))
            lt = _norm("".join(sp.get("text") or "" for sp in sps))
            if lt and sps and not any(_weak(sp) for sp in sps):
                strong_lines.setdefault(lt, []).append(tuple(ln["bbox"]))
    if not strong:
        return 0
    dropped = 0
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        new_lines = []
        for ln in b.get("lines", []):
            sps = ln.get("spans", [])
            lt = _norm("".join(sp.get("text") or "" for sp in sps))
            if sps and all(_weak(sp) for sp in sps) and lt and any(
                _iou(tuple(ln["bbox"]), r) >= 0.7 for r in strong_lines.get(lt, ())
            ):
                dropped += 1
                continue
            keep = []
            for sp in sps:
                t = _norm(sp.get("text"))
                if t and _weak(sp) and any(_iou(tuple(sp["bbox"]), r) >= 0.7 for r in strong.get(t, ())):
                    dropped += 1
                    continue
                keep.append(sp)
            if keep:
                ln["spans"] = keep
                new_lines.append(ln)
        b["lines"] = new_lines
    return dropped


# KS-6 (1.6.8): bieu mau. XFA dong: noi dung that nam trong bieu mau, trang chi co cau giu cho (app dich dung cau do
# ma khong bao). AcroForm: gia tri o nam trong widget, KHONG nam trong luong noi dung -> khong duoc dich, phai bao + vang.
_XFA_PLACEHOLDER_RE = re.compile(r"(?i)(adobe\s+reader|acrobat|please\s+wait|upgrade|pdf\s+viewer|"
                                 r"cannot\s+be\s+displayed|not\s+be\s+displayed|xfa)")


def _doc_has_xfa(doc):
    try:
        cat = doc.pdf_catalog()
        t, v = doc.xref_get_key(cat, "AcroForm/XFA")
        return t not in ("null", None) and bool(v)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"KS-6: doc /XFA loi: {type(e).__name__}: {e}")
        return False


def _xfa_placeholder_page(src_page):
    """Trang cua PDF XFA ma chi co cau giu cho (it chu, co tu khoa 'Adobe Reader' / 'Please wait' ...)."""
    try:
        t = src_page.get_text("text") or ""
        return len(t.strip()) < 600 and bool(_XFA_PLACEHOLDER_RE.search(t))
    except Exception:  # noqa: BLE001
        return False


def _page_form_values(src_page):
    """[(rect, ten o, gia tri)] cac o AcroForm co CHU (bo o tick/chon: gia tri 'Off'/'Yes'/so)."""
    out = []
    try:
        for w in src_page.widgets() or ():
            if w.field_type in (fitz.PDF_WIDGET_TYPE_CHECKBOX, fitz.PDF_WIDGET_TYPE_RADIOBUTTON,
                                fitz.PDF_WIDGET_TYPE_BUTTON, fitz.PDF_WIDGET_TYPE_SIGNATURE):
                continue
            v = w.field_value
            if isinstance(v, (list, tuple)):
                v = " ".join(str(x) for x in v)
            v = str(v or "").strip()
            if v and re.search(r"[^\W\d_]{2,}", v):
                out.append((tuple(w.rect), str(w.field_name or ""), v))
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"KS-6: doc o bieu mau loi: {type(e).__name__}: {e}")
    return out


# PMT-7 LIG-1 (1.6.8; that: b02_p291 / G1 p10 "inﬂuencing"): get_text mac dinh GIU chu ghep ﬁ/ﬂ (U+FB00-FB06)
# -> bang thuat ngu / Google nhan "inﬂuencing" khac "influencing". Tach bang BANG CO DINH (KHONG NFKC: NFKC lam
# phang ²/⁺/µ). Chi doi chu cua span (vi tri/khung giu nguyen).
_LIG_MAP = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
                          "\ufb05": "st", "\ufb06": "st"})
_LIG_RE = re.compile("[\ufb00-\ufb06]")


def _lig_split_dict(d):
    n = 0
    try:
        for b in d.get("blocks") or ():
            for ln in b.get("lines") or ():
                for sp in ln.get("spans") or ():
                    t = sp.get("text") or ""
                    k = len(_LIG_RE.findall(t))
                    if k:
                        sp["text"] = t.translate(_LIG_MAP)
                        n += k
    except Exception as e:  # noqa: BLE001 - loi -> giu chu nhu 1.6.7, ghi log
        log_event("WARNING", "E-LAY-01", f"LIG-1: tach chu ghep loi: {type(e).__name__}: {e}")
    return n


def extract_blocks(page):
    """Trich cac block van ban cua trang kem day du thuoc tinh trinh bay."""
    global _CUR_HYPH_FORMS
    try:
        _CUR_HYPH_FORMS = _doc_hyph_forms(page.parent)
    except Exception:  # noqa: BLE001
        _CUR_HYPH_FORMS = None
    d = page.get_text("dict")
    _PMT8_LAST["dup_dropped"] = 0
    _PMT8_LAST["pua_chars"] = 0
    try:
        _PMT8_LAST["dup_dropped"] = _pmt8_drop_dups(d)  # PMT-8a
    except Exception as _e:  # noqa: BLE001 - loi -> giu nguyen nhu 1.6.7, ghi log
        log_event("WARNING", "E-LAY-01", f"PMT-8a: loc chu trung loi: {type(_e).__name__}: {_e}")
    _PMT8_LAST["lig_split"] = _lig_split_dict(d)  # PMT-7 LIG-1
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
                elif text.rstrip().endswith("\xad"):
                    # FIX-F9 (F8 G1 p2 "polypep\xad tide"): soft hyphen U+00AD cuoi dong =
                    # ngat tu mem -> noi lien, KHONG chen cach, bo ky tu \xad.
                    text = text.rstrip()[:-1] + part.lstrip()
                elif text.rstrip().endswith("-"):
                    # Gach noi cuoi dong: co 2 loai, xu ly khac nhau
                    # (loi that: "well-known" bi ghep thanh
                    # "wellknown" vi cu xoa gach noi).
                    # - Tu ghep that ("well-", "state-"): GIU gach noi.
                    # - Ngat tu mem ("treat-"): xoa gach noi, noi tu lai.
                    # - Khong phai chu cai truoc gach noi (vd: "5-"):
                    #   giu lai, khong duoc ghep "5-" + "3" thanh "53".
                    # PMT-10 (1.6.8): luat chung hyphen_keep - "IL-2", "HLA-DR", "T-cell"
                    # giu gach; "treat-ment" -> "treatment".
                    text = _hyph_join(text, part.lstrip())
                else:
                    text += sep + part.lstrip()
            _bad = sum(_src_bad_chars(s.get("text")) for s in gspans)  # PMT-9
            _PMT8_LAST["pua_chars"] += sum(
                1 for s in gspans for ch in (s.get("text") or "") if "\ue000" <= ch <= "\uf8ff"
            )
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
                    "_list_item": bool(group[0][0].get("_list_item")),
                    "_after_heading": bool(group[0][0].get("_after_heading")),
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
                    "src_bad": _bad,  # PMT-9: so ky tu goc khong giai ma duoc (0 = binh thuong)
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


# PMT-1 (1.6.8, De_xuat_lay_tu_PDFMathTranslate 5.3-1, MAC DINH TAT - cai dat "pmt1_symbol_glue"): loi that G1_p2
# (REPLAYF10): span ky hieu "μ" (phong STIX) + "g/mL)" -> gui "0.05 __SDF0__ __SDF1__" -> ban dich "0.05 μ g/mL";
# "α2" -> "α 2". Bat: ky hieu DINH SAT chu ben canh (khe do duoc <= _PMT1_GAP_PT va khong co dau cach) -> gop
# thanh MOT don vi giu nguyen (vd "μg/mL)", "α2,", "IL-1β") -> khong chen cach; khe that (>= khe, hoac co dau
# cach/U+2009 trong sach) -> giu cach. Tat (mac dinh) -> dung 100% nhu 1.6.7. Dat o dau moi trang (_PMT1_ON).
_PMT1_ON = False
_PMT4_ON = False  # PMT-4 (1.6.8): dam/nghieng qua ban dich bang the <bN> (app/style_tags.py); MAC DINH TAT
_PMT1_GAP_PT = 1.0
_PMT1_MAX_ABSORB = 16  # chu ben canh dai hon -> khong gop (khong giu nguyen ca tu dai chua dich)


def _pmt1_gap(prev_sp, sp):
    """Khe ngang (pt) giua 2 span lien nhau cung dong; None khi khong do duoc."""
    try:
        a, b = prev_sp.get("bbox"), sp.get("bbox")
        if not a or not b:
            return None
        return float(b[0]) - float(a[2])
    except Exception:  # noqa: BLE001
        return None


def _pmt1_glued(prev_sp, sp):
    if prev_sp is None:
        return False
    pt, t = str(prev_sp.get("text") or ""), str(sp.get("text") or "")
    if not pt or not t or pt[-1].isspace() or t[0].isspace() or pt[-1] in "\u2009\u202f\u00a0":
        return False
    g = _pmt1_gap(prev_sp, sp)
    return g is not None and g <= _PMT1_GAP_PT


_PMT1_WORDISH = re.compile(r"[^\W\d_]{3,}")


def _pmt1_absorbable(piece):
    """Manh chu thuong dinh sat ky hieu duoc gop vao don vi giu nguyen CHI khi KHONG co tu thuong 3+ chu cai
    (vd "IL-1", "TGF", "CD4", "2,", "g/mL)", "(A"); "factor-", "anti-", "-irradiation" van gui dich (cach 1.6.7)."""
    if not piece or len(piece) > _PMT1_MAX_ABSORB:
        return False
    return not any(m.group(0).islower() for m in _PMT1_WORDISH.finditer(piece))


def _formula_segments_glued(spans):
    """PMT-1: nhu _formula_segments nhung ky hieu dinh sat chu ben canh thanh 1 don vi giu nguyen."""
    units = []  # [text, is_formula, sep_before]  sep_before: None = dau dong moi (noi dong)
    for li, line in enumerate(spans):
        prev = None
        for sp in line:
            txt = sp.get("text", "")
            if not txt:
                continue
            isf = _is_formula_span(sp)
            glued = _pmt1_glued(prev, sp)
            units.append([txt, isf, None if prev is None and li > 0 else ("" if glued else "sep"), glued])
            prev = sp
    if not any(u[1] for u in units) or not any(not u[1] and any(c.isalpha() for c in u[0]) for u in units):
        return None
    # gop: cong thuc + manh dinh sat (truoc/sau) -> 1 don vi. Chu thuong dinh sat: chi lay PHAN KHONG CACH sat mep.
    out = []  # (text, is_ph, sep_before)
    for txt, isf, sep, glued in units:
        if glued and out and not isf and not out[-1][1]:
            out[-1] = (out[-1][0] + txt, False, out[-1][2])  # 2 manh chu thuong dinh nhau (vd "x10"+"3") -> 1 manh
            continue
        if glued and out and (isf or out[-1][1]):
            ptxt, pph, psep = out[-1]
            if isf and not pph:
                # chu thuong truoc + cong thuc: tach phan cuoi (khong cach) cua chu thuong vao don vi
                m = re.search(r"\S+$", ptxt)
                tail = m.group(0) if m else ""
                if tail and _pmt1_absorbable(tail):
                    head = ptxt[: len(ptxt) - len(tail)]
                    if head:
                        out[-1] = (head, False, psep)
                        out.append((tail + txt, True, ""))
                    else:
                        out[-1] = (tail + txt, True, psep)
                    continue
                out.append((txt, True, "sep"))  # khong gop duoc -> khe nhu 1.6.7
                continue
            if not isf and pph:
                m = re.match(r"\S+", txt)
                head = m.group(0) if m else ""
                head = head.rstrip(".,;:!?")  # dau cau cuoi giu o phan gui dich (Google can ranh gioi cau)
                if head and _pmt1_absorbable(head):
                    out[-1] = (ptxt + head, True, psep)
                    rest = txt[len(head):]
                    if rest:
                        out.append((rest, False, ""))
                    continue
                out.append((txt, False, "sep"))  # khong gop duoc -> khe nhu 1.6.7
                continue
            out[-1] = (ptxt + txt, True, psep)  # 2 cong thuc dinh nhau
            continue
        out.append((txt, isf, sep))
    if not any(not ph and any(c.isalpha() for c in t) for t, ph, _s in out):
        return _formula_segments_old(spans)  # gop xong khong con chu de dich -> cach 1.6.7 cho khoi nay
    formulas, send, prev_ph = [], "", False
    for txt, isph, sep in out:
        if sep is None:  # noi dong: giong 1.6.7 (gach noi cuoi dong / soft hyphen)
            stem = send.rstrip()
            if stem.endswith("\xad"):
                send = stem[:-1]
            elif stem.endswith("-") and not isph and hyphen_keep(stem, txt.lstrip() or "X", forms=_CUR_HYPH_FORMS):
                send = stem
            elif stem.endswith("-") and not isph:
                send = stem[:-1]
            else:
                send = stem + " "
            if not isph:
                txt = txt.lstrip()
        # khe that (sep "sep") ben canh placeholder -> 1 dau cach (giong 1.6.7); dinh sat (sep "") -> khong cach
        need_sp = sep == "sep" and (isph or prev_ph) and send and not send[-1].isspace() and not txt[:1].isspace()
        if need_sp:
            send += " "
        if isph:
            key = f"__SDF{len(formulas)}__"
            formulas.append(txt)
            send += key
        else:
            send += txt
        prev_ph = isph
    return re.sub(r"\s+", " ", send).strip(), formulas


def _formula_segments(block):
    """Tach block hon hop (prose + cong thuc noi dong) thanh doan.
    Tra ve (send_text, formulas) hoac None neu khong phai block hon hop
    (toan prose hoac toan cong thuc). send_text: prose + placeholder
    __SDFn__ dung cho cong thuc; formulas: text goc cua tung cong thuc
    theo thu tu placeholder."""
    spans = block.get("spans")
    if not spans:
        return None
    if _PMT1_ON:
        try:
            return _formula_segments_glued(spans)
        except Exception as _e:  # noqa: BLE001 - loi -> dung cach 1.6.7
            _silent(None, "pmt1_glue", _e, quiet=True)
    return _formula_segments_old(spans)


def _formula_segments_old(spans):
    """Cach tach cua 1.6.7 (nguyen van)."""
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
                parts.append((" ", None))  # None = cho noi dong
    if not has_formula or not has_prose:
        return None
    return _join_marked_parts(parts), formulas


def _join_marked_parts(parts):
    """Noi (text, is_ph) cua _formula_segments; is_ph None = cho noi 2 dong.

    MINORFIX-C F1 (PC that B5/A4, Roitt tr.545): truoc day cho noi dong luon chen " "
    -> gui Google "alemtu- zumab", "thrombocyto- penia" (tu bi cat doi); Google noi lai
    tu -> kiem tra gia tri bao ve dem thua -> E-PLACE-01 nham, ca doan giu goc. Noi dong
    GIONG extract_blocks/_join_line_text: tu ghep that (HYPHEN_KEEP_FIRST) giu gach, ngat
    tu mem bo gach, gach sau khong-phai-chu (vd "5-") giu nguyen; khong chen cach."""
    send = ""
    glue = False
    for txt, is_ph in parts:
        if is_ph is None:
            stem = send.rstrip()
            if stem.endswith("\xad"):  # FIX-F9: soft hyphen = ngat tu mem
                send = stem[:-1]
                glue = True
            elif stem.endswith("-"):
                send = stem  # PMT-10: quyet dinh khi biet chu dong sau (xem duoi)
                glue = "hy"
            else:
                send += " "
            continue
        if glue:
            if glue == "hy":
                _nx = "" if is_ph else txt.lstrip()
                if not hyphen_keep(send, _nx or "X", forms=_CUR_HYPH_FORMS):
                    send = send[:-1]
            glue = False
            if not is_ph:
                txt = txt.lstrip()
        if is_ph:
            send += f" {txt} "
        else:
            send += txt
    return re.sub(r"\s+", " ", send).strip()


def _restore_formula_placeholders(trans, formulas):
    """Khoi phuc placeholder __SDFn__ ve text cong thuc goc.
    Tra ve (text_da_khoi_phuc, ok). ok=False neu thieu/lech placeholder
    (may dich xoa hoac nhan doi) - khi do phai giu nguyen ca block.
    """
    seen = set()
    if _PMT1_ON and trans:
        # V168-NEXT-4 (LIVE-1 do that, PMT-1 BAT: "IFN‐β .", "CD3+ .", "Fcγ ."): Google tra "__SDF0__ ." (them cach
        # truoc dau cham/phay/ngoac dong sau o giu cho). Tieng Viet/Anh/Phap deu KHONG cach truoc . , ) ->
        # dinh lai (chi sau o giu cho; khong dong vao chu thuong; khong dong vao "; : ! ?" - tieng Phap co cach).
        trans = re.sub(r"(__\s*SDF\s*\d+\s*__)[ \t\u00a0]+([.,)])(?![\w.])", r"\1\2", trans, flags=re.IGNORECASE)

    def _rep(m):
        idx = int(m.group(1))
        if idx < 0 or idx >= len(formulas):
            return m.group(0)
        seen.add(idx)
        return formulas[idx]

    out = FORMULA_PLACEHOLDER_RE.sub(_rep, trans)
    ok = len(seen) == len(formulas) and not FORMULA_PLACEHOLDER_RE.search(out)
    if not ok and formulas:
        # FIX-F9 (F8 G1 p8): dich vu doi khi KHONG sao chep placeholder ma de
        # NGUYEN gia tri cong thuc trong ban dich ("CD4 __SDF0__" -> "CD4+").
        # Neu moi cong thuc thieu token deu co gia tri literal trong ban dich
        # (moi gia tri dem 1 lan xuat hien) thi ban dich da day du - khong
        # giu ca khoi chi vi thieu token. Khong ap dung khi ban dich NHAN
        # DOI token (loi that: 1 token xuat hien > 1 lan) hoac con token la.
        _counts = {}
        for _m in FORMULA_PLACEHOLDER_RE.finditer(trans):
            _counts[int(_m.group(1))] = _counts.get(int(_m.group(1)), 0) + 1
        if not any(v > 1 for v in _counts.values()) and not FORMULA_PLACEHOLDER_RE.search(out):
            missing = [i for i in range(len(formulas)) if i not in seen]
            _rest, _ok2 = out, True
            for i in missing:
                v = formulas[i]
                if v and v in _rest:
                    _rest = _rest.replace(v, "\x00", 1)
                else:
                    _ok2 = False
                    break
            if _ok2:
                return out, True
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
                runs[-1]["text"] = runs[-1].get("text", "") + sp.get("text", "")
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
                        "text": sp.get("text", ""),
                    }
                )
    return runs


_STYLE_TRIM = ".,;:()[]{}\"'“”‘’«»"
_CAPTION_LABEL_RE = re.compile(r"^\s*\S{1,12}\s*\d[\w.\-]*[.:]?\s*$")


def _place_styles(runs, units, script):
    """FIX-F9 (F8 G1 p1/p2/p6/p9/p10 that: nghieng/dam roi vao \"kèm với\", \"chuỗi (Hình\", \"đặc\"... thay vi
    RAG/IgG/JAK-3 - quy tac nguoi dung 18:17 \"dam/nghieng dung chu\"): KHONG chia kieu theo ty le so tu nua.
    Run kieu khac kieu nen (run nhieu don vi nhat) chi duoc ap DUNG vao chu cua no xuat hien NGUYEN VAN trong
    ban dich (ten gen/protein, viet tat, chu Hy Lap/Latin giu nguyen); nhan dau doan ngan co so (\"Table 5.7\",
    \"Box 1.6\") -> cac tu dau ban dich toi tu co CUNG so. Con lai viet kieu nen (khong bao gio dat nham kieu).
    Tra ve (runs_moi, alloc_moi) - moi phan tu runs_moi la ban sao run goc, alloc_moi = so don vi lien tiep."""
    if not runs or not units or script in ("cjk", "thai"):
        return None
    if any(tuple(r.get("dir") or (1, 0)) != (1, 0) for r in runs):
        return None
    base_i = max(range(len(runs)), key=lambda i: runs[i]["units"])
    base_key = runs[base_i]["key"]
    tag = [base_i] * len(units)
    norm = [u.strip(_STYLE_TRIM) for u in units]
    used = [False] * len(units)

    def _find(seq, start=0):
        n = len(seq)
        for k in range(start, len(norm) - n + 1):
            if not any(used[k:k + n]) and all(norm[k + j] == seq[j] for j in range(n)):
                return k
        return -1

    for ri, r in enumerate(runs):
        if r["key"] == base_key:
            continue
        toks = [t.strip(_STYLE_TRIM) for t in str(r.get("text") or "").split()]
        toks = [t for t in toks if t]
        if not toks:
            continue
        if ri == 0 and len(toks) <= 3 and _CAPTION_LABEL_RE.match(str(r.get("text") or "")):
            num = re.search(r"\d[\w.\-]*\d|\d", r["text"]).group(0)
            for k in range(min(len(units), 4)):
                if num in units[k]:
                    for j in range(k + 1):
                        tag[j], used[j] = ri, True
                    break
            else:
                k = -1
            if k >= 0:
                continue
        if ri == 0 and re.search(r"[.:]\s*$", str(r.get("text") or "")):
            # tieu de chen dau doan ("Symptomatic infection." dam): kieu cho cac tu dau ban dich toi
            # tu dau tien ket thuc bang "."/":" (neu trong gioi han do dai hop ly).
            lim = min(len(units), 2 * len(toks) + 3)
            k = next((j for j in range(lim) if re.search(r"[.:]$", units[j])), -1)
            if k >= 0 and k < len(units) - 1:
                for j in range(k + 1):
                    tag[j], used[j] = ri, True
                continue
        k = _find(toks)
        if k >= 0:
            for j in range(k, k + len(toks)):
                tag[j], used[j] = ri, True
            continue
        # tung tu kieu "ten rieng" (co chu hoa / so / ky tu ngoai ASCII / gach noi) giu nguyen van
        for t in toks:
            if re.fullmatch(r"[a-z]+", t):
                continue
            k = _find([t])
            if k >= 0:
                tag[k], used[k] = ri, True
    new_runs, alloc = [], []
    for ri in tag:
        if new_runs and new_runs[-1] is runs[ri]:
            alloc[-1] += 1
        else:
            new_runs.append(runs[ri])
            alloc.append(1)
    return [dict(r) for r in new_runs], alloc


def _pmt4_build(block):
    """PMT-4: chu gui dich co the <bN> cho khoi hon hop kieu ngang, hoac None (cach 1.6.7)."""
    try:
        if not _is_mixed_style(block) or _block_direction(block):
            return None
        from .style_tags import build

        runs = _style_runs(block)
        if not runs:
            return None
        base_i = max(range(len(runs)), key=lambda i: runs[i]["units"])
        return build(block.get("text"), runs, runs[base_i]["key"])
    except Exception as _e:  # noqa: BLE001
        _silent(None, "pmt4_build", _e, quiet=True)
        return None


def _pmt4_build_formula(block, send_text):
    """PREP-8 PMT-4b: khoi HON HOP chu + cong thuc noi dong (send_text co __SDFn__) VA nhieu kieu chu ->
    (chu_gan_the, tmap) + runs (bo span cong thuc) hoac None (cach 1.6.7: khong the, kieu nen 1 font).
    Chi gan the khi moi doan kieu khac nen tim thay NGUYEN VAN trong send_text (doan kieu vat qua cong thuc
    -> khong thay -> None)."""
    try:
        if not _is_mixed_style(block) or _block_direction(block):
            return None
        from .style_tags import build

        fb = {"spans": [[sp for sp in line if not _is_formula_span(sp)] for line in block.get("spans") or []]}
        runs = _style_runs(fb)
        if len({r["key"] for r in runs}) < 2:
            return None
        base_i = max(range(len(runs)), key=lambda i: runs[i]["units"])
        tg = build(send_text, runs, runs[base_i]["key"])
        if tg is None:
            return None
        return tg, runs
    except Exception as _e:  # noqa: BLE001
        _silent(None, "pmt4_build_formula", _e, quiet=True)
        return None


def _restore_formula_spans(clean, formulas, spans):
    """PREP-8 PMT-4b: khoi phuc __SDFn__ -> cong thuc goc VA doi vi tri the theo. Moi placeholder phai co DUNG 1 lan
    (khong -> None: bo the, dung cach khoi phuc 1.6.7). -> (chu, spans_moi) hoac None."""
    out, mp, pos, seen = [], [], 0, []
    at = 0
    for m in FORMULA_PLACEHOLDER_RE.finditer(clean):
        k = int(m.group(1))
        if k < 0 or k >= len(formulas) or k in seen:
            return None
        seen.append(k)
        seg = clean[pos:m.start()]
        out.append(seg)
        mp.append((pos, m.start(), at))
        at += len(seg)
        out.append(formulas[k])
        mp.append((m.start(), m.end(), at, len(formulas[k])))
        at += len(formulas[k])
        pos = m.end()
    if len(seen) != len(formulas):
        return None
    out.append(clean[pos:])
    mp.append((pos, len(clean), at))

    def _map(x, end):
        for e in mp:  # doan chu thuong (ca 2 dau): vi tri giu nguyen tuong doi
            if len(e) == 3 and e[0] <= x <= e[1]:
                return e[2] + (x - e[0])
        for e in mp:  # vi tri nam TRONG placeholder: dau the -> dau cong thuc, cuoi the -> cuoi cong thuc
            if len(e) == 4 and e[0] < x < e[1]:
                return e[2] + (e[3] if end else 0)
        return None

    new = []
    for n, a, b in spans:
        na, nb = _map(a, False), _map(b, True)
        if na is None or nb is None or nb <= na:
            return None
        new.append((n, na, nb))
    return "".join(out), new


def _pmt4_translate(translator, block, tagged, src, dst, glossary, specialty, report, where, pno, fl_rect, plain=None):
    """Dich chu co the. The ve du + dung thu tu -> (chu sach, (tmap, spans)). Khong -> go the: chu dung, kieu
    quay ve 1.6.7 + TO VANG 'style'; neu go the con dau '<' '>' la (Google lam hong) -> dich lai chu goc (cach
    1.6.7), cung to vang. Moi truong hop dem vao report['pmt4']."""
    from .style_tags import _ANY_TAG, parse, strip

    st = report.setdefault("pmt4", {"tagged": 0, "ok": 0, "stripped": 0, "retrans": 0})
    st["tagged"] += 1
    text_t, tmap = tagged
    out = _translate_one(translator, text_t, src, dst, glossary, specialty, report, where)
    p = parse(out, len(tmap))
    if p is not None:
        st["ok"] += 1
        return p[0], (tmap, p[1])
    clean = strip(out)
    if fl_rect is not None:
        _flag_add(report, pno, fl_rect, "style")
    _src_t = block.get("text", "") or ""
    if _ANY_TAG.search(clean) or (("<" in clean or ">" in clean) and "<" not in _src_t) or (
            ("&lt;" in clean or "&gt;" in clean) and "&lt;" not in _src_t):
        st["retrans"] += 1
        return _translate_one(translator, plain if plain is not None else block["text"], src, dst, glossary,
                              specialty, report, where), None
    st["stripped"] += 1
    return clean, None


def _pmt4_place(runs, trans, style_tags, script, cur=None):
    """(runs_moi, alloc) theo the: don vi nam trong the N -> run tmap[N]; con lai -> run kieu nen.
    trans = ban dich luc parse; cur = ban dich luc ve (sau _typo_fix...) - so don vi phai bang nhau."""
    from .style_tags import unit_tags

    if not runs or script in ("cjk", "thai"):
        return None
    tmap, spans = style_tags
    units, tags = unit_tags(trans, spans, script)
    if len(units) != len(_split_units(cur if cur is not None else trans, script)):
        return None
    base_i = max(range(len(runs)), key=lambda i: runs[i]["units"])
    seq = [tmap.get(n, base_i) if n else base_i for n in tags]
    new_runs, alloc = [], []
    for ri in seq:
        if new_runs and new_runs[-1] is runs[ri]:
            alloc[-1] += 1
        else:
            new_runs.append(runs[ri])
            alloc.append(1)
    return [dict(r) for r in new_runs], alloc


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


def _rot_has_script(block):
    """FIX-GREAL B: khoi XOAY co chi so tren/duoi (span co chu nho hon < 85 % span lon nhat cung dong, vd '10' + '7' =
    10^7, 'FcγRI' + 'a') -> viet xoay khong giu duoc chi so (10^7 thanh '107' = sai so) -> nguoi goi giu goc + vang."""
    for line in block.get("spans", []):
        sz = [float(sp.get("size") or 0) for sp in line if (sp.get("text") or "").strip()]
        if len(sz) < 2:
            continue
        big = max(sz)
        if any(v < 0.85 * big for v in sz):
            return True
    return False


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


def _layout_mixed_runs(runs, alloc, units, fonts, rect_w, size, script, base_size, vertical=False):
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
        # MINORFIX-C A2 (loai 2, do that 10 trang FINDING_OVF + font Windows): truoc day cho
        # dong dai toi 102% rong khung -> chu cuoi dong vuot mep phai 4-5pt (khoi 470pt: 9,5pt)
        # vao le giua 2 cot, kiem tra sau viet bao "tran". Do bang DUNG font viet cua run (run_fonts
        # = font viet, ke ca font du phong Windows) nen ngat dong DUNG rong khung (sai so 0,01pt).
        # MINORFIX-C A2 bo sung (test_layout A-24b): block XOAY (nhan doc) khong co le giua
        # 2 cot o huong wrap -> giu dung sai cu 102% nhu truoc A2; neu ngat dung rong, nhan
        # "Xin chao the gioi" bi tach 2 dong roi co toi thieu + canh bao (hoi quy do that).
        _wrap_lim = rect_w * 1.02 if vertical else rect_w + 0.01
        if cur and cur_w + sw + w > _wrap_lim:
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
            runs, alloc, units, fonts, wrap_w, size, script, base_size, vertical=vertical
        )
        if height <= stack_h + extra_h:
            return round(size, 1), lines, round(height, 1)
        size -= 0.5
    lines, height = _layout_mixed_runs(
        runs, alloc, units, fonts, wrap_w, min_size, script, base_size, vertical=vertical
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
        except Exception as _e_sil:
            _silent(None, "_write_mixed_words", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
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
        except Exception as _e_sil:
            _silent(None, "_write_mixed_entry", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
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


def _img_limit(img_rects, blk, nxt):
    """FIXP (DO NO HARM): gioi han tran xuong cua blk theo HINH ANH (truoc day
    _next_block_top chi xet block chu -> doan tren hinh / nhan trong hinh tran de
    len hinh: do that probe inside2 630 pt2 hinh bi che). blk nam trong 1 hinh ->
    khong tran (ngan sach = khung goc); hinh nam ngay duoi blk (cung cot) -> mep
    tren hinh la ranh. img_rects: hinh khong phu ca trang (fitz.Rect)."""
    try:
        x0, y0, x1, y1 = blk["bbox"]
        for r in img_rects or ():
            if r.x0 <= x0 + 0.5 and r.y0 <= y0 + 0.5 and r.x1 >= x1 - 0.5 and r.y1 >= y1 - 0.5:
                return y1
            if r.y0 >= y1 - 1 and min(x1, r.x1) - max(x0, r.x0) > 0 and (nxt is None or r.y0 < nxt):
                nxt = r.y0
    except Exception as _e_sil:  # noqa: BLE001 - du lieu la -> nhu cu
        _silent(None, "_img_limit", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    return nxt


def _page_img_rects(src_page):
    """Hinh anh khong phu ca trang (>= 95% dien tich = nen scan) cua trang goc."""
    out = []
    try:
        pa = max(src_page.rect.width * src_page.rect.height, 1.0)
        for im in src_page.get_image_info():
            r = fitz.Rect(im["bbox"]) & src_page.rect
            if not r.is_empty and r.get_area() / pa < 0.95:
                out.append(r)
    except Exception as _e_sil:  # noqa: BLE001
        _silent(None, "_page_img_rects", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    return out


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
    # FIXS-4: manh GIU GOC cua muc luc/index (so muc, so trang - list_keep) van nam tren
    # trang xuat; PyMuPDF gom chung voi chu goc cung dong thanh 1 block rong ca dong ->
    # bao tran oan. Bo cac span goc do khi do (chi trang co list_keep moi doi).
    _lk = [fitz.Rect(b["bbox"]) for b in blocks if b.get("list_keep")]
    # Moi DONG xuat do rieng (PyMuPDF gom cac dong muc ke nhau thanh 1 block cao nhieu dong).
    if _lk:
        _ob2 = []
        for ob in out_blocks:
            for ln in ob.get("spans") or []:
                _sp = [sp for sp in ln
                       if sp.get("bbox") and not any(fitz.Rect(sp["bbox"]).intersect(r).get_area()
                                                     >= 0.8 * max(fitz.Rect(sp["bbox"]).get_area(), 1e-6) for r in _lk)]
                if _sp:
                    _ob2.append(dict(ob, spans=[_sp], bbox=(
                        min(sp["bbox"][0] for sp in _sp), min(sp["bbox"][1] for sp in _sp),
                        max(sp["bbox"][2] for sp in _sp), max(sp["bbox"][3] for sp in _sp))))
        out_blocks = _ob2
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
        if _lk and (entry.get("block") or {}).get("running_hf") and (entry.get("block") or {}).get("list_seg"):
            # FIXS-4: manh 1 dong muc luc viet tren baseline goc - rect ke hoach cao them
            # (need_h + 2) cham dong muc ke duoi -> chi do trong dai dong (bbox, da mo phai).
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
                # MINORFIX-C A2 (loai 1, ~60% canh bao gia FINDING_OVF): khoi NGAY DUOI (cach <=2pt,
                # vd nhan hinh 2 dong tach 2 khoi, "(100)" duoi nhan) bi gop vao vung tim -> chu cua
                # KHOI KHAC bi tinh la tran. Gan chu theo DONG: dong bat dau tu dinh khoi ke duoi
                # tro xuong la cua khoi do (neu that la chu cua khoi nay de len khoi duoi thi
                # chot do-no-harm E-OVERLAP bat). O bang giu nguyen cach cu.
                # Dong cua chinh khoi nay (chu dong nam trong ban dich cua no) luon tinh - tran xuong
                # that van bi bat.
                if entry["kind"] != "cell" and nxt is not None:
                    _lb = []
                    _mine = "".join(str(entry.get("trans") or "").split())
                    for _ln in ob.get("spans") or []:
                        _sps = [sp for sp in _ln if sp.get("bbox") and (sp.get("text") or "").strip()]
                        if _sps:
                            _bbs = [sp["bbox"] for sp in _sps]
                            _t = "".join("".join(sp["text"] for sp in _sps).split())
                            _lb.append((min(b_[0] for b_ in _bbs), min(b_[1] for b_ in _bbs),
                                        max(b_[2] for b_ in _bbs), max(b_[3] for b_ in _bbs),
                                        len(_t) >= 3 and _t in _mine))
                    if _lb:
                        # (do 10 trang sau sua: 3/7 canh bao con lai = nhan so do NGAY TREN, vd
                        # "T - B + NK +" tren "SCID") -> dong nam han TREN dinh khoi nay cung khong tinh.
                        _own = [lb for lb in _lb if (lb[1] < nxt - 1.5 and lb[3] > y0 + 1.5) or lb[4]]
                        if not _own:
                            continue
                        ox1 = max(lb[2] for lb in _own)
                        oy1 = max(lb[3] for lb in _own)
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
    """Snap o (bi cat theo muc) ve duong luoi that gan nhat.

    CHAPEL FIX (15/12, trang mo chuong): duong ke lay tu moi hinh chu
    nhat tren trang, ke ca thanh mau thiet ke. Snap khong gioi han
    gian o dong "Key topics" thanh o khong lo chua ca trang (92 span,
    cao 489 pt) -> ban dich khong vua/hong hinh -> giu goc ca trang.
    Luoi bang that nam sat o (chi lech theo muc); chi snap khi duong
    ke cach canh o <= 15 pt, xa hon thi giu khung o goc."""
    x0, y0, x1, y1 = rect
    lx = [v for v in vlines if x0 - 15 <= v <= x0 + 2]
    rx = [v for v in vlines if x1 - 2 <= v <= x1 + 15]
    ty = [h for h in hlines if y0 - 15 <= h <= y0 + 2]
    by = [h for h in hlines if y1 - 2 <= h <= y1 + 15]
    return (
        lx[-1] if lx else x0,
        ty[-1] if ty else y0,
        rx[0] if rx else x1,
        by[0] if by else y1,
    )


def _cell_lines(flat, inside):
    """FIX-PC3: chia cac span cua 1 o thanh DONG thi giac. Span cung dong khi baseline (origin y) lech
    <= 0.6 * co lon nhat - chi so tren/duoi (co nho, baseline lech ~0.35 em) va chu Hy Lap font Symbol
    (dinh glyph cao hon chu thuong) thuoc DUNG dong chua no. Trong dong: theo x. Dong: theo baseline."""
    def _bl(si):
        sp = flat[si][0]
        o = sp.get("origin")
        return float(o[1]) if o else float(sp["bbox"][3])
    lines = []
    for si in sorted(inside, key=lambda k: (-float(flat[k][0]["size"]), k)):
        sz = float(flat[si][0]["size"])
        b = _bl(si)
        for ln in lines:
            if abs(ln["bl"] - b) <= 0.6 * max(ln["size"], sz):
                ln["sis"].append(si)
                break
        else:
            lines.append({"bl": b, "size": sz, "sis": [si]})
    lines.sort(key=lambda ln: ln["bl"])
    for ln in lines:
        ln["sis"].sort(key=lambda k: (float(flat[k][0]["bbox"][0]), k))
    return [ln["sis"] for ln in lines]


def _cell_order(flat, inside):
    return [si for ln in _cell_lines(flat, inside) for si in ln]


def _cell_join(flat, inside):
    """FIX-PC3: chu o bang = cung luat ghep nhu khoi (extract_blocks): span trong dong noi LIEN (span PyMuPDF
    da mang khoang trang cua no; chen 1 cach chi khi co khe ngang > 0.25 em), dong noi bang cach / gach noi
    (_hyph_join), soft hyphen noi lien; roi gom khoang trang. Truoc (FIX-PC2): ' '.join theo dinh span ->
    'IgG (γ)' thanh 'γ IgG ( )', '0.5 × 10⁹/l' thanh '9 0.5 × 10 /l'."""
    text = ""
    for k, ln in enumerate(_cell_lines(flat, inside)):
        part, prev = "", None
        for si in ln:
            sp = flat[si][0]
            t = str(sp.get("text") or "")
            if prev is not None:
                gap = float(sp["bbox"][0]) - float(prev["bbox"][2])
                if gap > 0.25 * max(float(sp["size"]), float(prev["size"])) and not part.endswith(" ") \
                        and not t.startswith(" "):
                    part += " "
            part += t
            prev = sp
        if k == 0:
            text = part
        elif text.rstrip().endswith("\xad"):
            text = text.rstrip()[:-1] + part.lstrip()
        elif text.rstrip().endswith("-"):
            text = _hyph_join(text, part.lstrip())
        else:
            text += " " + part.lstrip()
    # chi gom khoang trang THUONG (cach/tab/xuong dong); giu \xa0 / \u2009 / \u202f DUNG nhu ban goc (FIX-PC2 giu,
    # PC 05/12: gom \xa0 'Coxsackie B4\xa0nuclear protein' -> doi co 'lone' -> vang moi G1 p9)
    return re.sub(r"[ \t\r\n]+", " ", text).strip(" \t\r\n")


def _cell_entry(flat, inside, srect):
    """FIX-F9b: 1 o (con) bang tu cac span 'inside' - cung cau truc voi o thuong cua _detect_table_cells."""
    text = _cell_join(flat, inside)
    if not text.strip():
        return None
    sizes = sorted(flat[si][0]["size"] for si in inside)
    longest = max(inside, key=lambda si: len(flat[si][0]["text"]))
    return {
        "rect": tuple(srect),
        "text": text,
        "text_bbox": (
            min(flat[si][0]["bbox"][0] for si in inside),
            min(flat[si][0]["bbox"][1] for si in inside),
            max(flat[si][0]["bbox"][2] for si in inside),
            max(flat[si][0]["bbox"][3] for si in inside),
        ),
        "redact_rects": [tuple(flat[si][0]["bbox"]) for si in inside],
        "size": sizes[len(sizes) // 2],
        "bold": any(flat[si][0]["bold"] for si in inside),
        "color": flat[longest][2]["color"],
        "src_indices": sorted({flat[si][1] for si in inside}),
        "src_fonts": [(flat[si][0]["font"], len(flat[si][0]["text"].strip())) for si in inside],
    }


def _detect_table_cells(src_page, blocks, orphans=None):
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
    _seen_cells = set()  # CHAPEL FIX: find_tables tra nhieu bang chong nhau
    for t in tables:
        try:
            rows = t.extract()
        except Exception:
            continue
        if len(rows) < 2:
            continue
        ncols = len(rows[0]) if rows else 0
        if ncols < 2:
            continue
        # FIX-PC2: bang co o GOP (merged cells: vd Bang 3.1 G1 p2, Bang 3.8 G4 p3) co
        # len(t.cells) < rows*ncols -> luat cu loai CA bang, chu trong bang roi ve doan
        # roi theo cot (Word mat hang/cot). Dung t.rows (o=None = vi tri bi o khac
        # chiem) de lay dung cac o that; chi dung chi so phang cu khi luoi chu nhat.
        grid_rects = None
        _grid_only = False  # FIX-PC3: bang chi nhan ra nho o GOP -> chi ghi luoi cho Word, PDF di duong khoi (nhu fp1b)
        try:
            _trows = list(t.rows)
        except Exception:  # noqa: BLE001 - PyMuPDF cu khong co .rows
            _trows = None
        if _trows and len(_trows) == len(rows) and all(len(r.cells) == ncols for r in _trows):
            grid_rects = []
            for _ri, _rr in enumerate(_trows):
                for _ci, _cr in enumerate(_rr.cells):
                    if _cr is None:
                        continue
                    grid_rects.append((_ri, _ci, tuple(_cr)))
            # FIX-PC3 (hoi quy FIX-PC2, do PC 04/12: Bang 3.1 G1 p2 / Bang 3.8 G4 p3): bang co o GOP truoc FIX-PC2
            # bi luat cu loai -> chu trong bang di DUONG KHOI (atom chi so tren/duoi, chu Hy Lap dung cho, giu glyph
            # goc khi ban dich = goc, thuat ngu) va da duoc do dung nhieu vong. Duong o bang (don font, ghep span)
            # lam lech chu Hy Lap/chi so, bo sot thuat ngu, co nho chu. => bang nay CHI cung cap LUOI (grid_only)
            # cho ban ghi Word; ban dich PDF giu nguyen duong khoi (khong doi so voi fp1b).
            _grid_only = len(t.cells) != len(rows) * ncols
        if not grid_rects:
            if len(t.cells) != len(rows) * ncols:
                continue
            grid_rects = []
            for _ri, _row in enumerate(rows):
                for _ci in range(len(_row)):
                    grid_rects.append((_ri, _ci, t.cells[_ri * ncols + _ci]))
        for _ri, _ci, crect in grid_rects:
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
            inside = _cell_order(flat, inside)  # FIX-PC3: thu tu doc theo dong (baseline) roi x, khong theo dinh span
            # CHAPEL FIX (15/12, trang mo chuong): find_tables tra ~60
            # bang chong nhau tren cung thiet ke trang -> cung 1 o
            # (cung khung + cung tap span) bi nhan 60 lan, planned
            # 122 muc chi 4 muc duy nhat, 5.702 khung redact cho 97
            # khung that -> treo trang. O trung het thi bo ban sao.
            _cell_key = (tuple(round(float(v), 1) for v in srect), tuple(sorted(inside)))
            if _cell_key in _seen_cells:
                continue
            _seen_cells.add(_cell_key)
            if _grid_only:
                cells.append({"rect": srect, "grid_only": True, "grid_pos": (_ri, _ci),
                              "text": _cell_join(flat, inside)})
                continue  # KHONG consume: cac khoi trong o van dich/ve bang duong khoi
            # FIX-F9b (c, F8 G1 p5 Bang 12.2 o 'Efficacy' that: 'Must evoke ...immunity:' + 3 muc danh sach
            # gop 1 doan dich -> mat xuong dong tung muc): block nguon co co _list_item (muc sau ':' do
            # _split_bullet_groups danh dau) mo 1 O CON rieng - dich + ve rieng tu dong cua muc do.
            _parts, _seen_b = [[]], set()
            for si in inside:
                _bi = flat[si][1]
                if _parts[-1] and _bi not in _seen_b and blocks[_bi].get("_list_item"):
                    _parts.append([])
                _seen_b.add(_bi)
                _parts[-1].append(si)
            if len(_parts) > 1:
                _tops = [min(flat[si][0]["bbox"][1] for si in pp) for pp in _parts]
                for _k, pp in enumerate(_parts):
                    _y0 = srect[1] if _k == 0 else _tops[_k] - 0.5
                    _y1 = srect[3] if _k == len(_parts) - 1 else _tops[_k + 1] - 0.5
                    _sub = _cell_entry(flat, pp, (srect[0], _y0, srect[2], _y1))
                    if _sub is not None:
                        _sub["list_item"] = _k > 0
                        _sub["list_part"] = True
                        cells.append(_sub)
                consumed.update(inside)
                continue
            text = _cell_join(flat, inside)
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
            if orphans is not None:  # KS-7 (1.6.8): span co chu cua khoi bang KHONG vao o nao -> bao + vang
                for si in spans_i:
                    if si not in consumed and str(flat[si][0].get("text", "")).strip():
                        orphans.append((i, tuple(flat[si][0]["bbox"]), str(flat[si][0]["text"]).strip()))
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


def _tr_counter(translator, name):
    """realfix G: bo dem tren translator (+ .fallback nhu handoff) - 0 neu chua co."""
    n = getattr(translator, name, 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, name, 0) or 0
    return n if isinstance(n, int) else 0


def _num_reject_detail(translator):
    for t in (translator, getattr(translator, "fallback", None)):
        d = getattr(t, "last_num_reject", None) if t is not None else None
        if isinstance(d, str) and d:
            return d
    return ""


def _strip_err_code(msg):
    """Bo ma loi ky thuat cuoi cau ("... (E-NUM-01)") cho chu hien thi."""
    return re.sub(r"\s*\((?:E-[A-Z]+-\d+)\)\s*$", "", str(msg or "")).strip()


def _num_detail_text(msg):
    m = _strip_err_code(msg)
    return re.sub(r"^Thiếu số trong bản dịch:\s*", "", m) or m


def _note_online_rejected(report, exc):
    """FIXT-5: khoi giu goc vi Google tra loi nhung bi kiem tra loai -> dem rieng
    (van la loi_dich trong bao cao, nhung KHONG phai viec cho Google nang cap)."""
    try:
        from .translator import is_online_rejection

        if is_online_rejection(exc):
            report["online_rejected_blocks"] = int(report.get("online_rejected_blocks") or 0) + 1
    except Exception as _e_sil:  # noqa: BLE001 - chi la dem
        _silent(None, "_note_online_rejected", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang


def _group_rejected(exc):
    """GATEFIX: ca doan / ca cum tieu de scan loi vi Google DA tra loi nhung bi kiem tra
    loai -> ghi co (bool, an toan khi block duoc luu/sao chep) cho tung dong cua nhom."""
    try:
        from .translator import is_online_rejection

        return bool(is_online_rejection(exc))
    except Exception:  # noqa: BLE001
        return False


def _raise_kept(e, report, where):
    """Doan bi giu goc (loi da raise) -> bao ro ly do so lech roi raise lai."""
    if report is not None and "E-NUM-01" in str(e):
        from . import i18n

        report["num_kept_blocks"] = report.get("num_kept_blocks", 0) + 1
        log_event(
            "WARNING",
            "E-NUM-01",
            "Giữ nguyên bản gốc: số trong bản dịch không khớp bản gốc",
            {"where": str(where or "")},
        )
        raise RuntimeError(
            i18n.STRINGS["vi"]["warn_num_kept_original"].format(a=_num_detail_text(e))
        ) from e
    raise e


def _split_reject(translator, text, src, dst, glossary, specialty, e, report, where):
    """FIXEYE-5 (nhom 1/2, luat don vi nho nhat): doan PDF (trang text / scan / o bang) bi KIEM TRA
    loai (chu so / gia tri bao ve lech) -> TACH CAU nhu translate_text, chi giu goc + to vang DUNG
    cau loi; cac cau khac dich binh thuong. Tra ban dich hoac None (=giu goc ca doan nhu cu)."""
    try:
        if not (hasattr(translator, "_translate_rejected_split") and translator._is_content_reject(e)
                and translator._split_allowed()):
            return None
        pg = str(where or "").partition(": ")[0]
        bud = report.setdefault("_split_budget", {}) if report is not None else {}
        b = bud.setdefault(pg, [getattr(translator, "SPLIT_EXTRA_REQUESTS", 3)])
        old = getattr(translator, "_split_budget_page", None)
        translator._split_budget_page = b
        try:
            out_p, kept_p = translator._translate_rejected_split(text, src, dst, glossary, specialty, e)
        finally:
            translator._split_budget_page = old
        if not kept_p:
            return out_p
        if len(kept_p) == 1 and kept_p[0][0] == text:
            return None
        if report is not None:
            report["split_kept_units"] = report.get("split_kept_units", 0) + len(kept_p)
            if where:
                # 1.6.8 A5/N9 (G4 p3: ~181 tu mang ghi chu "chua dich" trong khi chu ben duoi DA dich):
                # chi MOT SO CAU giu goc -> danh dau DUNG cau do (kept_part, tim tren trang da ve), khong
                # danh ca doan la "giu nguyen ban goc"; tim khong ra -> ca khoi voi ghi chu "mot phan".
                report.setdefault("_flag_where", []).append((str(where), "kept_part"))
                report.setdefault("_split_kept_where", {}).setdefault(str(where), []).extend(k[0] for k in kept_p)
            report.setdefault("_split_kept_txt", {}).update({" ".join(k[0].split()): 1 for k in kept_p})
        return out_p
    except RuntimeError:
        return None
    except Exception:  # noqa: BLE001 - loi mang/xac minh di theo duong cu
        raise


# FIX-F9: "tu" that (>= 4 chu cai lien) - ban dich giong goc ma KHONG co tu nao = ky hieu/cong thuc/so.
_WORDISH_RE = re.compile(r"[^\W\d_]{4,}")


def _same_as_src(text, trans):
    """Ban dich giong het ban goc (bo khoang trang)."""
    a = re.sub(r"\s+", "", str(text or ""))
    return bool(a) and a == re.sub(r"\s+", "", str(trans or ""))


_C2_SRC_HINT = [None]  # FIX-PC1: ngon ngu goc da nhan dien cua trang so (src_lang "auto" = mac dinh that cua app)


def _glossary_keeps_source(text, src, dst, glossary=None):
    """PREP-8 C2 (PC-2 2026-12-03 21:55, G1 p2: 6 nhan Monomer/Dimer/Pentamer vang 'chua dich' sau quyet dinh
    user 16:42 giu nguyen cac thuat ngu nay): CA KHOI dung bang 1 thuat ngu ma tu dien CO Y giu nguyen
    (gia tri == khoa, khong phan biet hoa) -> ban dich == goc la DUNG, khong phai 'chua dich'.
    Chi khop NGUYEN KHOI (bo dau cau 2 dau); khoi co them chu/so/ky hieu -> False (luat cu giu nguyen)."""
    try:
        t = " ".join(str(text or "").split()).strip(" .,:;()[]")
        if not t or len(t) > 45:
            return False
        k = t.lower()
        dicts = [dict(glossary or {})]
        # FIX-PC1 (PC 2026-12-04 pc_prep8: C2 KHONG hieu luc tren G1 p2 vi app chay src_lang="auto" -> dieu kien
        # 'en' khong bao gio dung): "auto" -> dung ngon ngu da nhan dien cua trang (translate_text_page)
        if str(src or "").lower() in ("", "auto"):
            src = _C2_SRC_HINT[0] or src
        if str(src or "").lower().startswith("en") and str(dst or "").lower().startswith("vi"):
            from .medical import EN_VI_LABELS, MEDICAL_GLOSSARY

            dicts += [EN_VI_LABELS, MEDICAL_GLOSSARY]
        for d in dicts:
            for kk in (t, k):
                v = d.get(kk)
                if isinstance(v, str) and v.strip() and " ".join(v.split()).lower() == k:
                    return True
    except Exception as _e:  # noqa: BLE001 - loi -> luat cu (van to vang)
        log_event("WARNING", "E-LAY-01", f"C2: kiem tu dien giu nguyen loi: {type(_e).__name__}: {_e}")
    return False


def _same_block_has_word(text, src):
    """FIX-F9 (ROOTCAUSE-2b item 5 / C6): khoi dich giong het goc (<= 4 tu) co chua TU THAT
    cua ngon ngu goc khong? "DD", "UV", so, ky hieu, viet tat in hoa <= 4 ky tu thi KHONG
    phai tu that. Tu dien: tieng Viet -> VI_WORDS; tieng Anh -> EN_LOWER / EN_CAP_ONLY
    (chi co tu >= 4 chu cai); tu >= 4 chu cai (khong viet hoa toan bo) khong co trong tu
    dien van tinh la tu that (co the la tu doc sai - vang de xem lai)."""
    try:
        toks = re.findall(r"[^\W\d_]+", str(text or ""), flags=re.UNICODE)
    except Exception:  # noqa: BLE001
        return False
    sl = str(src or "").lower()
    both = False
    if sl in ("", "auto"):
        # 1.6.8.3 M3 (AUDIT 3, 2pdf "CLINICAL IMMUNOLOGY" / "SEVENTH EDITION" giu goc KHONG vang): src "auto" (mac dinh
        # that cua app) -> truoc day khong nap tu dien nao -> chu IN HOA khong bao gio la "tu that" -> khong vang.
        # Trang tron ngon ngu (bia 2pdf: dong dau tieng Viet, con lai tieng Anh) -> ngon ngu nhan dien cua trang khong
        # du: tra CA tu dien Viet va Anh (tu co trong 1 trong 2 = tu that -> giu goc phai vang).
        sl = str(_C2_SRC_HINT[0] or "").lower()
        both = True
    vi_words = en_lower = en_cap = None
    if sl.startswith("vi") or both:
        try:
            from .vi_lexicon import VI_WORDS as vi_words
        except Exception:  # noqa: BLE001
            vi_words = None
    if sl.startswith("en") or both:
        try:
            from .en_lexicon import EN_CAP_ONLY as en_cap
            from .en_lexicon import EN_LOWER as en_lower
        except Exception:  # noqa: BLE001
            en_lower = en_cap = None
    for tok in toks:
        core = tok.strip()
        if len(core) < 2:
            continue
        if core.isupper() and len(core) <= 4:
            continue  # viet tat / ky hieu (DD, UV, DNA)
        low = core.lower()
        if vi_words is not None and low in vi_words:
            return True
        if en_lower is not None and (low in en_lower or core in (en_cap or ())):
            return True
        if len(core) >= 4 and not core.isupper():
            return True
    return False


def _translator_vi_src(translator, src, text):
    """Ban goc tieng Viet? (viet tat KN/KT/TB tieng Viet duoc mo rong o translator, khong giu nguyen)."""
    try:
        f = getattr(translator, "_vi_source", None)
        if callable(f):
            return bool(f(src, text))
    except Exception as _e_sil:  # noqa: BLE001
        _silent(None, "_translator_vi_src", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
    return str(src or "").lower().startswith("vi")


def _num_words_differ(text, out, src=None, dst=None):
    """FIXEYE-5 (nhom 1): ban dich DA chap nhan nhung so viet bang chu khong khop (moi chu so
    van con) -> True de lop tren to vang khoi. Doc lap voi TM/memo (khong dua vao bo dem)."""
    try:
        from .quality import number_words_explained, number_words_only

        # 1.6.8.2 A6: lech chi do hinh thuc so viet chu tuong ung DUNG (both / third / a / nau chin) -> khong vang
        return (bool(check_numbers(text, out, src, dst)) and number_words_only(text, out, src, dst)
                and not number_words_explained(text, out, src, dst))
    except Exception:  # noqa: BLE001
        return False


def _translate_one(translator, text, src, dst, glossary, specialty, report=None, where=None):
    if _caps_abbr(text) and not _translator_vi_src(translator, src, text):
        # FIXEYE-5 (nhom 5): viet tat in hoa dung 1 minh (DISC, DD, TNF) -> giu nguyen, khong gui Google
        return (text or "").strip()
    before = offline_count(translator)
    rv0 = _tr_counter(translator, "review_count")
    nr0 = _tr_counter(translator, "num_reject_count")
    tf0 = _tr_counter(translator, "term_flag_count")
    nc0 = _tr_counter(translator, "near_cache_count")
    # FIXP (luat user 21:54): chot giu-goc dung lai trang nhieu lan -> dung lai DUNG ban dich
    # da co cua doan (ket qua + co offline/kiem tra/so lech), KHONG goi bo dich lan nua.
    _rt = getattr(_DNH_TL, "rt", None)
    _key = (text, src, dst, specialty, str(where or ""))
    _hit = _rt["memo"].get(_key) if _rt is not None else None
    _flags = None
    _ue = False
    try:
        if _hit is not None:
            if _hit[0] == "exc":
                raise _hit[1]
            out, _flags = _hit[1], _hit[2]
            # 1.6.8.7 MAJOR-3: memo phai nho ca co sua tay; truoc day
            # doc last_user_edit cua doan khac sau memo hit nen doan
            # da sua van vang (Roitt p36 review) hoac doan chua sua
            # mat vang.
            _ue = bool(_hit[3]) if len(_hit) > 3 else False
        else:
            if _rt is not None and _rt.get("retry"):
                _rt["miss"] = _rt.get("miss", 0) + 1
            try:
                _pgm = re.match(r"Trang (\d+):\s*(.*)", str(where or ""))
                _seg_ctx = translator.segment_context(
                    int(_pgm.group(1)) if _pgm else None,
                    _pgm.group(2) if _pgm else None) \
                    if hasattr(translator, "segment_context") else None
                if _seg_ctx is not None:
                    _seg_ctx.__enter__()
                try:
                    translator.last_user_edit = False
                    translator.last_no_translate = False
                    if hasattr(translator, "translate_paragraph"):
                        out = translator.translate_paragraph(text, src, dst, glossary, specialty)
                    else:
                        out = translator.translate_text(text, src, dst, glossary, specialty)
                    _ue = bool(getattr(translator, "last_user_edit", False)
                               or getattr(translator,
                                          "last_no_translate", False))
                finally:
                    if _seg_ctx is not None:
                        _seg_ctx.__exit__(None, None, None)
            except Exception as _e:
                if _rt is not None:
                    _rt["memo"][_key] = ("exc", _e, None)
                raise
            _flags = (
                _tr_counter(translator, "num_reject_count") > nr0,
                _tr_counter(translator, "review_count") - rv0,
                offline_count(translator) > before,
                _num_reject_detail(translator) if _tr_counter(translator, "num_reject_count") > nr0 else None,
                _tr_counter(translator, "term_flag_count") > tf0,
                _tr_counter(translator, "near_cache_count") - nc0,
            )
            if _rt is not None:
                _rt["memo"][_key] = ("ok", out, _flags, _ue)
    except RuntimeError as e:
        _sp = _split_reject(translator, text, src, dst, glossary, specialty, e, report, where)
        if _sp is None:
            _raise_kept(e, report, where)
        out, _flags = _sp, (False, 0, False, None, False, 0)
        _ue = False
    if _ue:
        _flags = (False, 0, False, None, False, 0)  # sua tay = het vang, khong co phu
        if report is not None:
            # GATE 17/12: ban sua tay thang cong so lieu DNH (lech so chi
            # nhac, khong chan/giữ goc ban sua cua user).
            report.setdefault("_user_edit_texts", set()).add(
                " ".join(str(text or "").split()))
    _term_bad = bool(_flags and len(_flags) > 4 and _flags[4])
    if report is not None and not _ue and out and (_term_bad or _lone_short(translator, text, src, dst)):
        # FIXEYE-3 (G2 v2 that: "5. DỰ PHÒNG" -> "5. BACKUP", "Phân tử lượng" -> "Quantum fraction",
        # khong co co): cum tieng Viet NGAN dung 1 minh (tieu de / nhan / tieu de cot) khong co trong
        # tu dien tieu de -> Google dich thieu ngu canh -> TO VANG dung khoi do de xem lai.
        _why = "term" if _term_bad else "lone"
        report[_why + "_blocks"] = report.get(_why + "_blocks", 0) + 1
        report.setdefault("_lone_txt", {})[" ".join(str(text).split())] = 1
        if where:
            report.setdefault("_flag_where", []).append((str(where), _why))
    if report is not None and not _ue and out and _num_words_differ(text, out, src, dst):
        # FIXEYE-5 (nhom 1): so viet bang CHU lech ("thứ hai" -> "second", "cùng một loại" ->
        # "the same") - chu so van du -> doan DUOC DICH (khong giu goc) nhung TO VANG khoi "num".
        report["num_word_blocks"] = report.get("num_word_blocks", 0) + 1
        if where:
            report.setdefault("_flag_where", []).append((str(where), "num"))
    if (report is not None and not _ue and out and isinstance(where, str) and where
            and getattr(_SIL_TL, "copy_chk", False)):
        # V168-NEXT-8 B2: tu GIU NGUYEN bi may dich lam mat 1-2 chu ('neuramini-dase' -> 'neuramin-dase') - truoc chi trang
        # scan co (NEXT-7 d). Trang PDF chu: to vang CA KHOI (ly do 'copy_lost'), khong sua chu.
        try:
            from .offline_quality import copy_damage

            _cd = copy_damage(FORMULA_PLACEHOLDER_RE.sub(" ", str(text)), str(out))
            if _cd:
                report["copy_lost_flagged"] = report.get("copy_lost_flagged", 0) + len(_cd)
                report.setdefault("_flag_where", []).append((str(where), "copy_lost"))
                report.setdefault("copy_lost_items", []).extend(f"{a} → {b}" for a, b in _cd)
                # 1.6.8.2 A6 (PC laneA d_old2 G4 p2: 1 tu 'endonuclease' -> 'endnuclease' to vang CA chu thich 13 dong = 37%
                # dien tich chu trang): ghi tu BI HONG de to vang DUNG tu do tren trang da ve; khong tim chac -> ca khoi nhu cu.
                report.setdefault("_copy_lost_words", {}).setdefault(str(where), []).extend(str(b) for a, b in _cd)
        except Exception as _e_cd:  # noqa: BLE001 - chi la co, khong chan ban dich
            _silent(report, "copy_lost_text", _e_cd)
    if report is not None and not _ue and out:
        # V1682 lane D (G-6): may dich LAP 1 cau (>=5 tu) ma ban goc khong lap -> TO VANG ca khoi 'dup' + Can soat
        # (khong sua chu; do tren 956 cap that: 0 bao nham).
        try:
            from .quality import dup_sentences

            _ds = dup_sentences(text, out)
            if _ds:
                report["dup_sent_blocks"] = report.get("dup_sent_blocks", 0) + 1
                if isinstance(where, str) and where:
                    report.setdefault("_flag_where", []).append((str(where), "dup"))
                report["warnings"].append(f"{where if isinstance(where, str) and where else 'Đoạn'}: "
                                          f"bản dịch có câu bị lặp lại (bản gốc không lặp): \"{_ds[0][:60]}\"")
        except Exception as _e_ds:  # noqa: BLE001 - chi la co, khong chan ban dich
            _silent(report, "dup_sentence", _e_ds)
    if report is not None and _flags[0]:
        # realfix G: ban online bi loai vi so lech, doan da duoc dich bang dich
        # vu sau (thuong la offline) -> bao ro, khong roi xuong im lang.
        from . import i18n

        report["num_fallback_blocks"] = report.get("num_fallback_blocks", 0) + 1
        report.setdefault("_flag_where", []).append((str(where or ""), "num"))  # FIXEYE F2
        report["warnings"].append(
            f"{where or 'Đoạn'}: "
            + i18n.STRINGS["vi"]["warn_num_fallback"].format(
                a=_num_detail_text(_flags[3]) or "?"
            )
        )
    _review_n = _flags[1] if isinstance(_flags[1], int) else int(bool(_flags[1]))
    _near_n = _flags[5] if len(_flags) > 5 and isinstance(_flags[5], int) else 0
    if report is not None and (_review_n or _near_n):
        from . import i18n
        from .quality import symbol_diff

        report["review_blocks"] = report.get("review_blocks", 0) + 1
        _pg = str(where or "").partition(": ")[0].split()
        _page = int(_pg[-1]) if _pg and _pg[-1].isdigit() else None
        _block = str(where or "").partition(": ")[2] or str(where or "")
        if _near_n:
            # User 17/12: ban gan khop lech 1-2 ky tu van dung + TO VANG.
            _reason = "bản dịch gần khớp lệch 1–2 ký tự do phân đoạn khác"
            report["near_cache_blocks"] = report.get("near_cache_blocks", 0) + _near_n
            report.setdefault("_flag_where", []).append((str(where or ""), "near_cache"))
            report["warnings"].append(f"{where or 'Đoạn'}: đã dùng {_reason}, tô vàng để soát")
            report.setdefault("review_items", []).append(
                {"page": _page, "block": _block, "src": text,
                 "dst": out or "", "symbols": _reason})
        if _review_n > _near_n:
            # realfix G (P-F2): doan online "cần kiểm tra" (ky hieu y khoa lech).
            syms = " ".join(symbol_diff(text, out or "")) or "?"
            report.setdefault("_flag_where", []).append((str(where or ""), "review"))
            report["warnings"].append(
                f"{where or 'Đoạn'}: " + i18n.STRINGS["vi"]["warn_symbol_item"].format(s=syms))
            report.setdefault("review_items", []).append(
                {"page": _page, "block": _block, "src": text,
                 "dst": out or "", "symbols": syms})
    if report is not None and _flags[2]:
        report["offline_blocks"] = report.get("offline_blocks", 0) + 1
        if _translator_mode3(translator):
            # FIXH-P (G3g G-3): doan dich offline theo che do (3) -> KHONG hua
            # "nen dich lai online" / "se tu dich lai bang Google".
            from . import i18n

            report["mode3_offline_blocks"] = report.get("mode3_offline_blocks", 0) + 1
            report["warnings"].append(i18n.STRINGS["vi"]["warn_pt_mode3_offline"].format(ref=where or "Đoạn"))
        else:
            report["warnings"].append(f"{where or 'Đoạn'}: {OFFLINE_MARK}")
        # N3: danh dau tung doan offline (khoi, trang, provider) de tu nang
        # cap len ban online khi Google dung lai (online_policy).
        _pg, _, _ref = str(where or "").partition(": ")
        report.setdefault("offline_block_list", []).append(
            {
                "page": int(_pg.split()[-1]) if _pg.split() and _pg.split()[-1].isdigit() else None,
                "block": _ref or str(where or ""),
                "provider": "argos",
            }
        )
    return out


def _lone_short(translator, text, src, dst):
    """FIXEYE-3: doan tieng Viet ngan dung 1 minh, dich sang ngon ngu khac, KHONG co trong tu dien
    tieu de (vi_protect.VI_EN_HEADINGS) -> True (can to vang)."""
    try:
        if str(dst or "").lower().startswith("vi"):
            return _short_en_label(translator, text, src)
        from .vi_protect import heading_gloss, short_vi_segment

        f = getattr(translator, "_vi_source", None)
        if not (callable(f) and f(src, text)):
            return False
        return short_vi_segment(text) and heading_gloss(text, dst) is None
    except Exception:  # noqa: BLE001 - co phu tro
        return False


_EN_LABEL_RE = re.compile(r"[A-Za-z][a-z]+(?:-[a-z]+)?(?:\s+[a-z][a-z]+(?:-[a-z]+)?)?")
# FIXEYE-5 (nhom 5, G1/G4 that: "MHC class I-bound peptide", "Normal carrier", "Chemotaxis &" dich 1 minh
# sai nghia, KHONG co co): nhan ngan toi 5 tu (chu/so/gach noi/&/dau phay), khong ket cau -> to vang 'lone'.
_EN_LABEL5_RE = re.compile(r"(?=.*[a-z]{3})[A-Za-z0-9][\w'’-]*(?:[ ,&/+]+[\w'’-]+){0,4}\s*&?", re.UNICODE)
# FIXEYE-5 (nhom 5, G4 that: DISC -> "ĐĨA", DD -> "ĐĐ"): viet tat IN HOA 2-5 ky tu dung 1 minh -> GIU NGUYEN.
_CAPS_ABBR_RE = re.compile(r"[A-ZĐ][A-ZĐ0-9]{1,4}(?:[-/][A-Z0-9]{1,4})?")


def _caps_abbr(text):
    """'DISC', 'DD', 'DD DD DD', 'TNF-R1', '9 DED' -> True (moi manh la viet tat in hoa / so)."""
    toks = (text or "").split()
    if not toks or len(toks) > 6:
        return False
    if not all(_CAPS_ABBR_RE.fullmatch(x) or x.isdigit() for x in toks):
        return False
    return any(_CAPS_ABBR_RE.fullmatch(x) and sum(c.isalpha() for c in x) >= 2 for x in toks)


def _short_en_label(translator, text, src):
    """FIXEYE-4 (G1 v2 that: "Bid" -> "Giá thầu", "Healing" -> "Chữa bệnh", "Host factors" -> "Yếu tố
    chủ nhà" - KHONG co co): nhan tieng Anh 1-2 tu (chu thuong / Viet hoa dau, khong so, khong viet
    tat) dung 1 minh, khong co trong tu dien nhan / thuat ngu -> Google dich tu don thieu ngu canh ->
    TO VANG de xem lai."""
    t = (text or "").strip().rstrip(":.")
    if not t or len(t) > 45 or not (_EN_LABEL_RE.fullmatch(t) or _EN_LABEL5_RE.fullmatch(t)):
        return False
    try:
        f = getattr(translator, "_vi_source", None)
        if callable(f) and f(src, text):
            return False
        from .medical import EN_VI_LABELS, MEDICAL_GLOSSARY

        k = " ".join(t.lower().split())
        if k in EN_VI_LABELS or k in MEDICAL_GLOSSARY:
            return False
        from .medical import _is_drug

        if " " not in t and _is_drug(t):
            return False  # ten thuoc: duoc bao ve, giu nguyen
    except Exception:  # noqa: BLE001
        return False
    return True


def _translator_mode3(translator):
    """FIXH-P (G-3) / FIXM: che do hien tai cua translator la (3) "Chỉ dịch offline"?"""
    try:
        from .config import translate_mode_of

        return translate_mode_of(getattr(translator, "settings", None) or {}) == "offline_only"
    except Exception:  # noqa: BLE001
        return False


def _prefetch_page(translator, texts, src, dst, glossary, specialty):
    """fix45 (port VI translate_many): lay truoc ban dich Google cho CA TRANG
    trong it request nhat. Chi la toi uu - loi bat ky -> bo qua im (duong
    tung dong xu ly va bao loi day du nhu cu)."""
    fn = getattr(translator, "prefetch_google", None)
    _rt = getattr(_DNH_TL, "rt", None)
    if fn is None or (_rt is not None and _rt.get("retry")):
        return 0  # FIXP: dung lai trang (chot giu-goc) -> khong gui gi di dich lai
    try:
        return fn([t for t in texts if t and t.strip() and not (_caps_abbr(t) and not _translator_vi_src(
            translator, src, t))], src, dst, glossary, specialty)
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
    cset = set(cands)
    for i in cands:
        b = blocks[i]
        t = b["text"].strip()
        words = t.split()
        # FIX-PC1 (1.6.8, do that tren PC 2026-12-04): dau/chan trang chay THAT luon la dong NGOAI CUNG - giua no
        # va mep trang khong co chu nao khac (tru ung vien dau/chan trang khac, vd 2 dong dau trang). Truoc day
        # "chu nho hon than bai" mot minh du -> hang cuoi bang Ig (G1 p2 y~704), tieu de bieu do (G1 p3 y=67),
        # nhan bieu do (G1 p5/p10, G4 p4) bi coi la dau/chan trang -> Word bo mat chu.
        outer, gap_in = _hf_outer_gap(blocks, i, page_h)
        outer_ok = all(j in cset for j in outer)
        if words and (
            _PAGE_NUM_RE.fullmatch(" " + words[0] + " ") or _PAGE_NUM_RE.fullmatch(" " + words[-1] + " ")
        ):
            if outer_ok:
                res.add(i)
            continue
        if b["size"] <= body * 0.9:
            # chi co bang chung "chu nho": phai la dong ngoai cung THAT (khong co chu nao phia ngoai) VA tach khoi
            # phan noi dung ben trong >= 10 pt (hang bang / nhan hinh sat noi dung -> khong phai dau/chan trang)
            if not outer and gap_in >= max(10.0, body):
                res.add(i)
                continue
        if not outer_ok:
            continue
        if near is None:
            near = _neighbour_band_texts(src_page)
        if _norm_hf(t) in near:
            res.add(i)
    return res


def _hf_outer_gap(blocks, i, page_h):
    """FIX-PC1: (chi so cac block co chu nam GIUA block i va mep trang gan nhat, khe doc toi chu gan nhat phia
    trong). Mep: tren neu block o nua tren trang."""
    x0, y0, x1, y1 = blocks[i]["bbox"]
    top = (y0 + y1) / 2 < page_h / 2
    outer, gaps = [], []
    for j, o in enumerate(blocks):
        if j == i or not str(o.get("text") or "").strip():
            continue
        oy0, oy1 = o["bbox"][1], o["bbox"][3]
        if top:
            if oy1 <= y0 + 1:
                outer.append(j)
            elif oy0 >= y1 - 1:
                gaps.append(oy0 - y1)
        else:
            if oy0 >= y1 - 1:
                outer.append(j)
            elif oy1 <= y0 + 1:
                gaps.append(y0 - oy1)
    return outer, (min(gaps) if gaps else 1e9)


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
    if stem.endswith("\xad"):  # FIX-F9: soft hyphen cuoi dong = ngat tu mem
        return stem[:-1] + part
    if stem.endswith("-"):
        return _hyph_join(stem, part)  # PMT-10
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
    except Exception as _e_sil:
        _silent(None, "_page_obstacles", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    try:
        for im in src_page.get_image_info():
            obs.append((fitz.Rect(im["bbox"]), "image", None))
    except Exception as _e_sil:
        _silent(None, "_page_obstacles", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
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
                if b.get("_list_item"):  # FIX-F9b (c): muc danh sach sau ':' (Bang 12.2) -> giu xuong dong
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


_LEADER_RE = re.compile(r"^\s*([.\u00b7\u2024\u2026](?:[ .\u00b7\u2024\u2026]*[.\u00b7\u2024\u2026])?)\s*(\d{1,4}|[ivxlcdm]{1,7})\s*$", re.I)


def _list_leader_reclaim(src_page, blocks, page_w):
    """MINORFIX-C A10: muc luc co DAU CHAM DAN cung dong voi ten muc. Truoc day manh giu
    goc (list_keep) = "....... 15" (cham + so trang) lam vat can -> ten muc dich dai hon
    chi duoc viet toi dau cham dau tien -> co con 7-8pt (fixture: 7.25-8.5pt/11pt, khong
    deu). Nay: manh giu goc thu lai CHI CON SO TRANG (vi tri do that bang search_for);
    vung cham thanh vung viet cua ten muc (xoa cung ten muc, xoa tu DAU chuoi -> khong lech
    so trang, xem layout._no_mid_string_removal / MuPDF R3), cham duoc VE LAI sau ban dich
    toi sat so trang (_draw_list_leaders). Ten muc / index / giai nghia (list_seg) duoc
    mo sang phai toi le phai doi xung trang (list_right) neu dai dong trong.
    Moi loi -> khong doi gi (hanh vi cu)."""
    try:
        body = [b for b in blocks if not b.get("running_hf") or b.get("list_seg")]
        left = min((b["bbox"][0] for b in body), default=None)
        lr = (page_w - left) if left is not None and left < page_w / 2 else None
        segs = [b for b in blocks if b.get("list_seg") and not b.get("list_keep")]
        if lr is not None:
            for b in segs:
                b["list_right"] = lr
        for k in blocks:
            if not k.get("list_keep"):
                continue
            m = _LEADER_RE.match(k.get("text") or "")
            if not m or len(m.group(1).replace(" ", "")) < 3:
                continue
            lines = k.get("spans") or []
            if len(lines) != 1 or not lines[0]:
                continue
            kx0, ky0, kx1, ky1 = k["bbox"]
            kh = ky1 - ky0
            left_n = [b for b in segs if b["bbox"][2] <= kx0 + 1.0 and kx0 - b["bbox"][2] < 3 * float(b.get("size") or 10)
                      and min(b["bbox"][3], ky1) - max(b["bbox"][1], ky0) > 0.5 * kh]
            if not left_n:
                continue
            t = max(left_n, key=lambda b: b["bbox"][2])
            if t.get("leader"):
                continue
            num = m.group(2)
            hits = [r for r in src_page.search_for(num, clip=fitz.Rect(kx0 - 0.5, ky0 - 0.5, kx1 + 0.5, ky1 + 0.5))
                    if r.x1 >= kx1 - 2.0]
            if not hits:
                continue
            nr = max(hits, key=lambda r: r.x1)
            sp0 = lines[0][-1]
            dch = m.group(1).replace(" ", "")[0]
            t["leader"] = {
                "x0": kx0, "num_x0": nr.x0, "y0": ky0, "y1": ky1,
                "size": float(sp0.get("size") or k.get("size") or 10),
                "color": k.get("color", (0, 0, 0)), "baseline": float((sp0.get("origin") or (0, ky1))[1]),
                "ch": dch, "n_orig": len(m.group(1).replace(" ", "")),
            }
            nsp = dict(sp0)
            nsp["text"] = num
            nsp["bbox"] = (nr.x0, nr.y0, nr.x1, nr.y1)
            nsp["origin"] = (nr.x0, float((sp0.get("origin") or (0, ky1))[1]))
            k["spans"] = [[nsp]]
            k["bbox"] = (nr.x0, ky0, kx1, ky1)
            k["text"] = num
    except Exception:  # noqa: BLE001 - lop toi uu bo cuc: loi -> hanh vi cu
        for b in blocks:
            b.pop("leader", None)


def _draw_list_leaders(page, planned, report, pno):
    """Ve lai dau cham dan cho manh ten muc co 'leader' (xem _list_leader_reclaim): tu
    sau chu VIET THAT (do lai tren trang) toi sat so trang. Ten muc da viet hoac da khoi
    phuc goc deu duoc ve (vung cham da xoa cung ten muc)."""
    for e in planned:
        L = (e.get("block") or {}).get("leader")
        if not L:
            continue
        try:
            band = fitz.Rect(e["bbox"][0] - 1, L["y0"] - 1, L["num_x0"] - 0.3, L["y1"] + 1)
            xe = band.x0 + 1
            for b in page.get_text("dict", clip=band)["blocks"]:
                for ln in b.get("lines", []):
                    for sp in ln.get("spans", []):
                        if sp["text"].strip() and sp["bbox"][1] < L["y1"] and sp["bbox"][3] > L["y0"]:
                            xe = max(xe, sp["bbox"][2])
            spec = e.get("spec") or {}
            font = make_font(spec) if spec else fitz.Font("helv")
            dw = font.text_length(L["ch"], L["size"]) or 1.0
            sw = font.text_length(" ", L["size"]) or dw
            end = L["num_x0"] - sw
            n = int((end - (xe + sw)) / dw)
            if n < 2:
                report.setdefault("leader_short", []).append((pno + 1, e.get("ref")))
                continue
            kw = {"fontsize": L["size"], "color": L["color"]}
            if spec.get("fontfile"):
                kw.update(fontname=spec["fontname"], fontfile=spec["fontfile"])
            else:
                kw.update(fontname=spec.get("fontname") or "helv")
            page.insert_text((end - n * dw, L["baseline"]), L["ch"] * n, **kw)
            report["leaders_drawn"] = report.get("leaders_drawn", 0) + 1
        except Exception:  # noqa: BLE001
            report.setdefault("leader_short", []).append((pno + 1, e.get("ref")))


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
    if b.get("list_seg") and b.get("running_hf"):
        # FIXS-4: manh ten muc muc luc/index (block hon hop kieu, vd ten benh co chu nghieng)
        # viet nhu _plan_m running_hf: chi mo SANG PHAI toi phan tu ke tiep cung dong.
        _tr = max([r.x1 for r, k, _ref in obstacles if k == "text"] + [x1, b.get("list_right") or 0])
        return _hf_region(b, obstacles, _tr), y1
    others = [(r, k) for r, k, ref in obstacles if not (k == "text" and ref == me)]
    # khung/nen chua block
    box = None
    box_kind = None
    for r, k in others:
        if k in ("drawing", "image", "cell") and r.x0 <= x0 + 0.5 and r.y0 <= y0 + 0.5 and r.x1 >= x1 - 0.5 and r.y1 >= y1 - 0.5:
            if box is None or r.get_area() < box.get_area():
                box = r
                box_kind = k
    # FIXP (DO NO HARM): nhan chu nam TREN 1 hinh anh (khong phai anh nen chua ca
    # trang: anh do khong nam trong obstacles khi la nen scan) -> KHONG mo rong
    # (mo rong = chu de len hinh, do that probe inside2: 607 pt2 hinh bi che).
    # Giu khung goc, chu co nho lai (khong vua o co toi thieu -> giu goc nhu cu).
    if box_kind == "image":
        return x1, y1
    xr = x1
    hf_i = {i for i, o in enumerate(blocks) if fitz.Rect(o["bbox"]) in hf_rects}
    cr = _column_right(b, blocks, split, hf_i)
    # fix45 realfix D4: trang chi co tieu de + bang (khong doan nhieu dong cung
    # le) -> _column_right khong biet rong cot = mep phai tieu de -> khong mo
    # duoc. Bang/khung NGAY BEN DUOI cung le trai (+-12pt, trong 6x co chu)
    # cho biet rong cot that (ke bang, o bang). Van khong vuot ranh cot.
    try:
        _fs = float(b.get("size") or 10)
        _tbl = [r.x1 for r, k in others if k in ("drawing", "cell") and abs(r.x0 - x0) <= 12
                and r.y0 >= y1 - 0.5 and r.y0 - y1 <= 6 * _fs and r.width > (x1 - x0)]
        if _tbl:
            _tr = max(_tbl)
            if split is not None and x0 < split and x1 <= split:
                _tr = min(_tr, max(x1, split - 6))
            cr = max(cr, _tr)
    except Exception as _e_sil:
        _silent(None, "_m_region", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    if box is not None:
        cr = min(cr, box.x1 - max(1.0, x0 - box.x0))
    if cr > x1 + 1:
        strip = fitz.Rect(x1 + 0.5, y0, cr, y1)
        hits = [r for r, k in others if r != box and (r & strip).get_area() > 0]
        if not hits:
            xr = cr
        else:
            # fix45 realfix D4: co vat can ben phai (o mau, bieu tuong, chu
            # khac) -> van mo toi TRUOC vat can gan nhat, chua 1x co chu
            # (truoc day: bo han -> tieu de bi co con 64%).
            lim = min(r.x0 for r in hits) - float(b.get("size") or 10)
            if lim > x1 + 1:
                xr = lim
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
    right_only = False  # D4: dong don chi mo sang phai, chi nhan khi TO HON A
    # Dong don (tieu de, nhan, cau ngan): A con >= 60% co goc -> giu 1 dong
    # nhu goc, chi mo SANG PHAI vao dai trong (D4); A co manh (< 60%, vd
    # tieu de bang con 45%) moi mo rong ca xuong duoi / xuong dong.
    if b.get("running_hf"):
        # Header/footer: chi mo sang phai trong dung dai header toi phan tu
        # ke tiep (vd so trang) - cach 2x co chu; KHONG xuong dong duoi dai.
        xr, bottom = _hf_region(b, ctx["obstacles"], max(ctx.get("text_right", x1), b.get("list_right") or 0)), y1
    elif _visual_lines(b) == 1 and a_size >= 0.6 * base_size:
        # fix45 realfix D4 (may that, font Windows): truoc day A >= 60% ->
        # tra ve A ngay. Arial Bold hep hon DejaVu Bold ~14% nen A dat 68%
        # (7.5/11pt) va tieu de bang bi co nho du ben phai con trong; tren
        # Linux (DejaVu) A = 59% < 60% nen M chay -> 10pt (lech ket qua theo
        # font). Nay: dong don LUON thu mo SANG PHAI vao dai trong that
        # (_m_region), van GIU 1 DONG o dung dai goc (day = y1, khong xuong
        # dong) -> chi to hon A, khong bao gio de len phan tu khac. Cung
        # cach duong hon hop/atom von da lam (luon thu M cho dong don).
        if a_size >= base_size - 1e-6:
            return None
        xr, bottom = _m_region(b, ctx["blocks"], ctx["obstacles"], ctx["split"], ctx["bottom"],
                               ctx["hf_rects"])[0], y1
        if xr <= x1 + 0.5:
            return None
        right_only = True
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
    if right_only and best[0] < base_size - 1e-6:
        # D4: mo sang phai van chua du co goc -> thu them vung trong THAT
        # ben duoi (cung _m_region nhu A < 60%: duoi block trong cot khong
        # co gi). Chi nhan khi to hon ro (>= 5%): dong don (vd cau ngan
        # cung kieu than bai) xuong dong vao cho trong thay vi bi co nho,
        # de co chung cua nhom kieu khong bi keo xuong theo no.
        try:
            xr2, bottom2 = _m_region(b, ctx["blocks"], ctx["obstacles"], ctx["split"],
                                     ctx["bottom"], ctx["hf_rects"])
            if bottom2 > y1 + 0.5:
                f2 = None
                for r in ratios:
                    f2 = _fit_exact(font, spec, trans, x0, xr2, ys[0], bottom2, base_size, r,
                                    script, best[0] * 1.05, top_min=y0 - 1)
                    if f2 is not None:
                        break
                if f2 is not None and f2[0] >= best[0] * 1.05 - 1e-6:
                    best, xr = f2, xr2
        except Exception as _e_sil:
            _silent(None, "_plan_m", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    if best[0] < a_size or (right_only and best[0] <= a_size + 1e-6):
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
    # fix45 digital_c: doan nghieng CA DOAN van giu chi so (C_max, T_max) -
    # chi so phan biet bang CO + baseline, khong can nghieng; chi tat nhan
    # dien "bien nghieng" (moi chu deu nghieng).
    all_ital = _dominant_style(block)[1]
    items = []  # (kind, text|atom)
    atoms = []
    has_script = False
    has_prose = False
    last_sp = None  # span prose gan nhat (kieu chu cho goc cua chi so)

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
                        _new_atom(m.group(1), {"italic": bool(last_sp and last_sp.get("italic")),
                                               "bold": bool(last_sp and last_sp.get("bold")),
                                               "size": base}, 0.0)
                        a = atoms[-1]
                        # "mg/m²": goc dinh lien chu truoc -> ve lien (khong chen khoang trang)
                        a["glue"] = bool(stem) and not stem[-1].isspace()
                        a["parts"].append((core, bool(sp.get("italic")), bool(sp.get("bold")),
                                           size / base, dy / base))
                        has_script = True
                        continue
                    if not items[-1][1][-1:].isspace():
                        # fix45 digital_c: chu thich/so mu tren TU DAI ("studies¹",
                        # "trials²"): khong cat doi tu - atom CHI gom chi so, ve
                        # dinh sat tu dung truoc no trong ban dich (truoc day: ca
                        # doan ve duong cu -> mat MOI chi so trong doan).
                        atoms.append({"text": core, "glue": True, "y": 0.0,
                                      "parts": [(core, bool(sp.get("italic")), bool(sp.get("bold")),
                                                 size / base, dy / base)]})
                        items.append(("a", len(atoms) - 1))
                        has_script = True
                        continue
                return None
            is_var = bool(
                sp.get("italic")
                and not all_ital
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
            last_sp = sp
        if li < len(spans) - 1:
            items.append(("j", " "))
    if not atoms or not has_prose or not has_script:
        return None
    send = ""
    for kind, v in items:
        if kind == "j":
            # MINORFIX-C F1 (PC that B5/A4, Roitt tr.545): noi dong GIONG extract_blocks /
            # _join_line_text - truoc day chen " " -> gui Google "alemtu- zumab",
            # "thrombocyto- penia" (tu bi cat doi) va kiem tra gia tri bao ve loai nham
            # E-PLACE-01 khi Google noi lai tu. Gach noi cuoi dong: tu ghep that giu gach,
            # ngat tu mem bo gach, khong phai chu (vd "5-") giu nguyen, khong chen cach.
            stem = send.rstrip()
            if stem.endswith("\xad"):  # FIX-F9: soft hyphen = ngat tu mem
                send = stem[:-1] + "\x00"
            elif stem.endswith("-"):
                send = stem + "\x01"  # PMT-10: quyet dinh khi biet chu dong sau (xem duoi)
            else:
                send += " "
            continue
        if send.endswith("\x01"):
            # PMT-10: gach noi cuoi dong - giu/bo theo luat chung (chi so tren/duoi sau gach -> giu)
            send = send[:-1]
            _nx = v.lstrip() if kind == "p" else "0"
            if not hyphen_keep(send, _nx, forms=_CUR_HYPH_FORMS):
                send = send[:-1]
            send += "\x00"
        if send.endswith("\x00"):
            send = send[:-1]
            if kind == "p":
                v = v.lstrip()
        send += f" __SDF{v}__ " if kind == "a" else v
    send = send.replace("\x00", "").replace("\x01", "")
    send = re.sub(r"\s+", " ", send).strip()
    return send, atoms


def _atom_tokens(trans_ph, atoms, styles=None):
    """Tach ban dich (con placeholder) thanh tu; moi tu = list manh
    ("w", chu) / ("a", chi_so). None neu placeholder hong (thieu/thua/lap).
    PREP-8 PMT-4c: styles = list (moi tu tach boi split()) chi so run kieu (hoac None) -> tra ve (words, wruns)
    voi wruns song song words (moi manh: run kieu cua manh "w", None = kieu nen / atom)."""
    seen = []
    words = []
    wruns = []
    # fix45 digital_c: may dich hay doi dang placeholder ("__ SDF0 __",
    # "__sdf0__") -> chuan hoa truoc (cung khoan dung nhu
    # FORMULA_PLACEHOLDER_RE cua duong cu), tranh roi ve duong cu mat chi so.
    trans_ph = FORMULA_PLACEHOLDER_RE.sub(lambda m: f"__SDF{int(m.group(1))}__", trans_ph or "")
    _toks = trans_ph.split()
    if styles is not None and len(styles) != len(_toks):
        return None
    for _ti, w in enumerate(_toks):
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
        if words and (
            # atom "dinh" (chi so tren tu dai, "mg/m²"): ve sat tu truoc
            (len(parts) == 1 and parts[0][0] == "a" and atoms[parts[0][1]].get("glue"))
            # dau cau dung rieng ngay sau atom ("Ca²⁺ ,") -> dinh vao
            or (len(parts) == 1 and parts[0][0] == "w" and words[-1][-1][0] == "a"
                and re.fullmatch(r"[,.;:!?)\]%]+", parts[0][1]))
        ):
            words[-1].extend(parts)
            if styles is not None:
                wruns[-1].extend(styles[_ti] if k == "w" else None for k, _v in parts)
            continue
        words.append(parts)
        if styles is not None:
            wruns.append([styles[_ti] if k == "w" else None for k, _v in parts])
    if sorted(seen) != list(range(len(atoms))):
        return None
    return (words, wruns) if styles is not None else words


def _plain_cache_fallback_ph(translator, plain, variant_groups, src, dst,
                             glossary, specialty, report=None, where=None):
    """Loi that 17/12 (Roitt ca quyen, xuat phan da dich trang 1-144):
    pha dich luu ban dich doan THUONG ("... 4 x 1011 leukocytes ..."),
    pha ghi bien doan co chi so tren thanh placeholder ("... 4 x
    __SDF0__ leukocytes ...") -> khoa cache/ctx lech, cache-only giu
    nguyen ca doan tieng Anh + vang du ban dich da co (686 doan).
    Thu ban THUONG tu cache/ctx (cache-only, 0 Google) roi gan
    placeholder tro lai dung cho atom/cong thuc trong ban dich.
    Khong trung/khong gan duoc -> None (duong cu nhu truoc)."""
    if not plain or not variant_groups or not hasattr(translator, "cache_only"):
        return None
    try:
        with translator.cache_only():
            trans = _translate_one(translator, plain, src, dst, glossary,
                                   specialty, report, where)
    except Exception:
        return None
    if not trans or trans.strip() == plain.strip():
        return None
    out = trans
    for i, variants in enumerate(variant_groups):
        ph = f"__SDF{i}__"
        if ph in out:
            continue
        done = False
        for v in sorted({str(x) for x in variants if str(x).strip()},
                        key=len, reverse=True):
            # Bien the chi so: "1011" / "10 11" / "10^11" deu chap nhan.
            # 1.6.8.6 C (do that Roitt trang 46): cong thuc "IL-1β" trong
            # ban dich da luu viet "IL-1 β" / gach khac dang -> khop mem
            # khoang trang/gach quanh dau phan cach va chu Hy Lap, van
            # phai du moi ky tu cua bien the theo dung thu tu (khong doan
            # chu, khong bo so/ky hieu).
            pat = ""
            for _ch in v:
                if _ch in " \t-‐‑–—":
                    pat += r"[\s\-‐‑–—]*"
                elif "Ͱ" <= _ch <= "Ͽ":
                    pat += r"\s*" + re.escape(_ch) + r"\s*"
                else:
                    pat += re.escape(_ch)
            m = re.search(pat, out)
            if m and m.end() > m.start():
                out = out[:m.start()] + ph + out[m.end():]
                done = True
                break
        if not done:
            return None
    if report is not None:
        report["plain_cache_fallback"] = report.get("plain_cache_fallback", 0) + 1
    return out


def _atom_variant_groups(atoms):
    groups = []
    for a in atoms or []:
        parts = [str(p[0]) for p in (a.get("parts") or [])]
        joined = "".join(parts)
        groups.append([joined, a.get("text", ""),
                       " ".join(parts), "^".join(parts)])
    return groups


def _pmt4_atom_styles(clean, natoms, style_tags):
    """PREP-8 PMT-4c: ban dich co atom (con __SDFn__) + (tmap, spans) the kieu -> (chu_chuan_hoa, styles) voi
    styles = run kieu cho moi tu split() (tu nam trong the N -> tmap[N]; tu vat qua bien the -> None = kieu nen),
    hoac None (placeholder thieu/thua -> bo kieu, cach 1.6.7)."""
    tmap, spans = style_tags
    r = _restore_formula_spans(clean, [f"__SDF{k}__" for k in range(natoms)], spans)
    if r is None:
        return None
    txt, sp2 = r
    styles = []
    for m in re.finditer(r"\S+", txt):
        hit = None
        for n, a, b in sp2:
            if a <= m.start() and m.end() <= b:
                hit = tmap.get(n)
                break
        styles.append(hit)
    return txt, styles


def _atoms_plain(words, atoms):
    """Chu thuong (khong placeholder) dung thu tu/khoang trang nhu khi ve."""
    return " ".join(
        "".join(v if k == "w" else atoms[v]["text"] for k, v in parts) for parts in words
    )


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


def _layout_atoms(words, atoms, afonts, font, size, width, wruns=None, run_fonts=None):
    """Xep tu vao dong theo be rong. Tra ve list dong; dong = list
    (x, kind, payload) voi payload = chu (w) hoac chi so atom (a).
    PREP-8 PMT-4c: wruns/run_fonts (khi co) -> manh chu co kieu rieng = ("ws", (chu, run)) do bang font cua run."""
    sp_w = font.text_length(" ", size)

    def part_w(kind, v):
        if kind == "w":
            return font.text_length(v, size)
        if kind == "ws":
            return run_fonts[v[1]][1].text_length(v[0], size)
        return sum(f.text_length(p[0], size * p[3]) for p, (_s, f) in zip(atoms[v]["parts"], afonts[v]))

    lines, cur, x = [], [], 0.0
    for wi, parts in enumerate(words):
        if wruns is not None and run_fonts:
            parts = [("ws", (v, r)) if k == "w" and r is not None and r in run_fonts else (k, v)
                     for (k, v), r in zip(parts, wruns[wi])]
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
                elif kind == "ws":  # PREP-8 PMT-4c: tu co kieu rieng (dam/nghieng/mau) theo the
                    t, ri = v
                    rspec, rfont, rcol = entry["run_fonts"][ri]
                    px = x0 + x
                    if prev_end is not None and x - prev_end > 0.5:
                        t, px = " " + t, x0 + prev_end
                    page.insert_text((px, y), t, fontsize=size, fontname=rspec["fontname"],
                                     fontfile=rspec["fontfile"], color=rcol)
                    prev_end = x + rfont.text_length(v[0], size)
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
                entry["rect"].x1 - entry["rect"].x0, entry.get("atom_wruns"), entry.get("run_fonts"),
            )
            entry["baseline0"] = entry["rect"].y0 + 1 + (font.ascender or 0.9) * s
            entry["pitch"] = (entry["pitch"] / entry["size"]) * s
        elif entry.get("mixed"):
            # fix45 digital_c: block hon hop kieu (vd khung "Clinical note"
            # dam + thuong) truoc day KHONG thu nho -> bi tach le co to hon
            # than bai cung kieu (do that dense_book p1: 9.5 vs 8.25pt).
            # Nay xep lai tu dau o co chung bang chinh _layout_mixed_runs
            # (cung rong wrap); block xoay giu co rieng.
            if entry.get("vertical") or not entry.get("mix_args"):
                return False
            _al, _un, _fo, _sc, _bs = entry["mix_args"]
            _lines, _h = _layout_mixed_runs(
                entry["runs"], _al, _un, _fo, entry["rect"].x1 - entry["rect"].x0, s, _sc, _bs
            )
            if _h > entry["rect"].height + 0.5:
                return False
            entry["lines"] = _lines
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
    wruns, run_fonts = item.get("atom_wruns"), None
    if wruns is not None and len(wruns) == len(words) and item.get("style_runs"):
        # PREP-8 PMT-4c: font cho tung run kieu co trong ban dich; thieu glyph -> bo kieu run do (kieu nen)
        run_fonts = {}
        for _parts, _wr in zip(words, wruns):
            for (k, v), r in zip(_parts, _wr):
                if k != "w" or r is None or r in run_fonts or r >= len(item["style_runs"]):
                    continue
                _ru = item["style_runs"][r]
                _rs = resolve_font(dst, _ru["bold"], _ru["italic"], serif)
                _rf = make_font(_rs)
                if _rs.get("shear"):
                    continue
                run_fonts[r] = (_rs, _rf, _color_tuple(_ru["color"]))
        for _parts, _wr in zip(words, wruns):
            for (k, v), r in zip(_parts, _wr):
                if k == "w" and r in run_fonts and _missing_glyph_chars(run_fonts[r][1], v):
                    run_fonts.pop(r)
    else:
        wruns = None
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
        lines = _layout_atoms(words, item["atoms"], afonts, font, s, xr - x0, wruns, run_fonts)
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
                # fix45 digital_c: _shrink_entry (co chung) can trans_ph de xep
                # lai dong; thieu -> doan co atom KHONG BAO GIO thu ve co chung
                # (bi "tach le" co to hon cac doan cung kieu).
                "trans_ph": item["trans_ph"],
                "baseline0": b0, "pitch": ratio * s,
                "atom_wruns": wruns, "run_fonts": run_fonts,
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


_DIGITAL_KEPT_REASONS = ("loi_dich", "placeholder_hong", "thieu_glyph", "khong_vua_khung", "o_khong_vua")
_DIGITAL_SKIP_REASONS = ("chi_so", "cong_thuc")


def translate_text_page(page, src_page, translator, opts, report, pno):
    """fix45 final S4 (G3 MAJOR-4): vo boc _translate_text_page_core.

    1) "Tu dong": nhan dien ngon ngu cua TRANG (ca trang, du dai) -> goi y cho khoi
       ngan khong tu doan duoc (footer "Page 1" truoc day -> offline raise E-UNK-99,
       footer giu tieng Anh, bao cao van "ok"). Trang khong doan duoc -> giu ngon
       ngu da doan cua trang truoc trong CUNG tai lieu (report["detected_src_lang"]).
    2) page_coverage cho trang SO (truoc chi co trang scan): dem trung thuc tu
       bo dem cua chinh trang -> khoi nao giu goc (loi dich / khong vua / thieu
       glyph) thi trang "CHUA dich 100%" + pages_not_full.
    """
    report.setdefault("failure_reasons", Counter())
    report.setdefault("translated_blocks", 0)
    report.setdefault("skipped_blocks", 0)
    _fr0 = Counter(report["failure_reasons"])
    _tb0, _sb0, _nw0 = report["translated_blocks"], report["skipped_blocks"], len(report.get("warnings", []))
    _em0 = report.get("empty_translations", 0)
    _prev_hint = getattr(translator, "src_lang_hint", None)
    _SIL_TL.copy_chk = True  # V168-NEXT-8 B2: kiem 'tu giu nguyen bi mat chu' cho doan cua trang PDF chu
    try:
        if opts.get("src_lang") == "auto":
            try:
                from .translator import detect_language

                _lang = detect_language(src_page.get_text("text") or "")
            except Exception:  # noqa: BLE001 - chi la goi y
                _lang = None
            if _lang:
                report["detected_src_lang"] = _lang
            _C2_SRC_HINT[0] = report.get("detected_src_lang")
            translator.src_lang_hint = report.get("detected_src_lang")
    except Exception as _e_sil:  # noqa: BLE001 - translator gia (test) khong co thuoc tinh
        _silent(None, "translate_text_page", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
    try:
        _translate_text_page_core(page, src_page, translator, opts, report, pno)
        _flag_where_to_marks(report, pno, page)  # FIXEYE F2 (+A5: cau giu goc tim tren trang da ve)
        try:  # PMT-2 (1.6.8): ho so doan + so ky hieu + so ky tu goc - CHI GHI
            _para_record.build_page(report, pno, src_page, {
                "block_ref": _block_ref, "is_number_only": is_number_only,
                "is_math_block": is_math_block, "dominant_style": _dominant_style}, out_page=page)
        except Exception as _e_p2:  # noqa: BLE001 - ho so khong bao gio lam hong trang
            log_event("WARNING", "E-LAY-01", f"PMT-2: ho so doan trang {pno + 1} loi: {type(_e_p2).__name__}: {_e_p2}")
            report.setdefault("para_record_errors", []).append(pno + 1)
    finally:
        _SIL_TL.copy_chk = False  # V168-NEXT-8 B2: chi trong trang PDF chu
        try:
            translator.src_lang_hint = _prev_hint
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "translate_text_page", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        try:
            _digital_page_coverage(report, pno, _fr0, _tb0, _sb0, _nw0, _em0)
        except Exception as _e_sil:  # noqa: BLE001 - bao cao khong bao gio lam hong trang
            _silent(None, "translate_text_page", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang


def _digital_page_coverage(report, pno, fr0, tb0, sb0, nw0, em0=0):
    fr = report["failure_reasons"]
    d = {k: fr.get(k, 0) - fr0.get(k, 0) for k in set(fr) | set(fr0)}
    kept = sum(max(0, d.get(k, 0)) for k in _DIGITAL_KEPT_REASONS)
    kept += max(0, report.get("empty_translations", 0) - em0)
    translated = report["translated_blocks"] - tb0
    numbers = sum(max(0, d.get(k, 0)) for k in _DIGITAL_SKIP_REASONS)
    whole = d.get("trang_bao_toan", 0) > 0
    new_w = report.get("warnings", [])[nw0:]
    kept_refs = [w for w in new_w if re.search(r"lỗi dịch|dịch ra trống|giữ nguyên đoạn|khôi phục chữ gốc|thiếu glyph|không vừa", w)]
    _pc = report.setdefault("page_coverage", {})
    if (pno + 1) in _pc:
        return
    _pc[pno + 1] = {
        "digital": True,
        "total": translated + kept + numbers + (report["skipped_blocks"] - sb0 if whole else 0),
        "translated": translated, "same_as_source": 0, "numbers": numbers,
        "kept": kept, "kept_lines": kept_refs[:20], "protected_untranslated": 0, "protected_lines": [],
        "figure_junk": 0, "figure_junk_lines": [],
        "complete": kept == 0 and not whole,
    }
    if whole:
        _pc[pno + 1]["whole_page_kept"] = "preserved_page"
    if kept:
        report.setdefault("pages_not_full", []).append(pno + 1)
        report.setdefault("warnings", []).append(
            f"Trang {pno + 1}: {kept} đoạn CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%"
        )


def _protect_neighbor_text(page, planned):
    """FIXS-6 (sach that b01_p545: 'x10³/ml' xuat thanh 'x10 /ml'): khung xoa (redact) cua
    khoi se viet = bbox +1pt; MuPDF xoa MOI ky tu cham khung -> so mu '3' cua khoi GIU GOC
    ngay duoi nhan "(anti-CD19) count" bi xoa (sai don vi, khong to vang). Truoc khi xoa:
    ky tu KHONG thuoc khoi nao se viet ma cham khung xoa -> thu nho canh khung ve sat ky tu
    do. Khong thu duoc ma van xoa sach chu goc cua chinh khoi (moi ky tu cua khoi con bi
    khung phu >= 1/2 chieu cao va chieu rong) -> tra entry do ve danh sach GIU GOC (khong
    xoa, khong viet - "tha giu goc con hon lam mat"). Tra ve list entry phai giu goc; sua
    entry["redact_rects"] tai cho. Loi bat ky -> khong doi gi (hanh vi cu)."""
    def _inside(cx, cy, rs):
        for r in rs:
            if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]:
                return True
        return False

    def _ov(a, b):
        return min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])

    try:
        chars = []
        for b in page.get_text("rawdict")["blocks"]:
            for ln in b.get("lines", ()):
                for sp in ln.get("spans", ()):
                    for ch in sp.get("chars", ()):
                        if ch.get("c", " ").strip():
                            x0, y0, x1, y1 = ch["bbox"]
                            chars.append((x0, y0, x1, y1, (x0 + x1) / 2, (y0 + y1) / 2))
        if not chars:
            return []
        own_by_entry = []
        # FIX-F9: manh cau da chuyen sang khoi B (cot ke) - chu goc thuoc A neu B cung se duoc viet
        _heads = {e["block"].get("_xcol_head_of") for e in planned
                  if isinstance(e.get("block"), dict) and e["block"].get("_xcol_head_of") is not None}
        for e in planned:
            if e.get("kind") == "cell":
                own = [tuple(r) for r in e["redact_rects"]]
            else:
                own = [tuple(sp["bbox"]) for ln in (e["block"].get("spans") or ()) for sp in ln
                       if sp.get("bbox")] or [tuple(e["orig_rect"])]
                if e["block"].get("_xcol_pair") is not None and e["block"]["_xcol_pair"] in _heads:
                    own = own + [tuple(r) for r in e["block"].get("_xcol_tail_bbs") or ()]
            own_by_entry.append(own)
        all_own = [r for own in own_by_entry for r in own]
        prot = [c for c in chars if not _inside(c[4], c[5], all_own)]
        if not prot:
            return []
        unsafe = []
        for e, own in zip(planned, own_by_entry):
            new_rects, bad = [], False
            for r0 in e["redact_rects"]:
                r = list(r0)
                hits = [c for c in prot if min(_ov(r, c)) > 0.05]
                if not hits:
                    new_rects.append(tuple(r0))
                    continue
                for c in hits:
                    if min(_ov(r, c)) <= 0.05:
                        continue
                    cands = [[r[0], max(r[1], c[3]), r[2], r[3]], [r[0], r[1], r[2], min(r[3], c[1])],
                             [max(r[0], c[2]), r[1], r[2], r[3]], [r[0], r[1], min(r[2], c[0]), r[3]]]
                    cands = [q for q in cands if q[2] - q[0] > 0.5 and q[3] - q[1] > 0.5]
                    if not cands:
                        bad = True
                        break
                    r = max(cands, key=lambda q: (q[2] - q[0]) * (q[3] - q[1]))
                if bad:
                    break
                # chu goc cua chinh khoi trong khung cu phai van bi xoa sach
                for c in chars:
                    if min(_ov(r0, c)) <= 0 or not _inside(c[4], c[5], own) or not _inside(c[4], c[5], [r0]):
                        continue
                    w, h = _ov(r, c)
                    if h < 0.5 * (c[3] - c[1]) or w < 0.5 * (c[2] - c[0]):
                        bad = True
                        break
                if bad:
                    break
                new_rects.append(tuple(r))
            if bad:
                unsafe.append(e)
            else:
                e["redact_rects"] = new_rects
        return unsafe
    except Exception:  # noqa: BLE001 - lop bao ve: loi -> giu hanh vi cu
        return []


def _protect_neighbor_text_all(page, planned):
    """1.6.8.2: _protect_neighbor_text lap den khi on dinh. Khoi bi tra ve GIU GOC bi bo khoi `planned` (tai cho) va
    chu goc cua no tro thanh chu PHAI BAO VE o vong sau (truoc: chi 1 vong -> khung xoa cua khoi ben canh van xoa
    dong chu cua khoi giu goc = mat chu, PC Roitt tr.79). Tra danh sach moi khoi giu goc."""
    unsafe = []
    for _round in range(8):
        u = _protect_neighbor_text(page, planned)
        if not u:
            break
        for e in u:
            planned.remove(e)
        unsafe.extend(u)
    return unsafe


_XCOL_END_RE = re.compile(r"[.!?:;)\]\"”’]\s*$")

# D4 (1.6.8.2, PC 2026-12-09 12:31-12:37, Google that 30/30 cap giu dung 1 "|||"): cau vat qua cot gui Google
# kem dau tach "|||" giua 2 nua goc; Google giu dau tach -> tach ban dich DUNG cho ngat goc, moi nua ve cot cua
# no, khong vang xcol. Chi tach khi DUNG 1 "|||" va khong dinh trong tu; moi truong hop khac -> duong cu
# (_xcol_split_trans + vang xcol), dau tach bi luoc sach, khong bao gio lot vao ban dich.
_XCOL_SEP = "|||"


_XCOL_PAIR_IDS = __import__("itertools").count(1)  # FIX-F9: ma cap khoi A (manh cuoi) <-> B (nhan manh)


def _xcol_move_spans(a, b, frag):
    """Chuyen cac span chua manh cau `frag` (nam tron trong DONG CUOI cua A) sang dau dong dau cua B
    (chu de dich = span: _inline_atoms). Cat span o giua theo ti le ky tu. Khong tim thay -> False."""
    sa, sb = a.get("spans") or [], b.get("spans") or []
    if not sa or not sb or not sa[-1] or not sb[0]:
        return False
    last = sa[-1]
    lt = "".join(sp.get("text", "") for sp in last)
    k = lt.rfind(frag)
    if k <= 0 or lt[k + len(frag):].strip():
        return False
    keep, move, pos = [], [], 0
    for sp in last:
        t = sp.get("text", "")
        e = pos + len(t)
        if e <= k:
            keep.append(sp)
        elif pos >= k:
            move.append(dict(sp))
        else:
            c = k - pos
            x0, y0, x1, y1 = sp["bbox"]
            xm = x0 + (x1 - x0) * c / max(1, len(t))
            sp1 = dict(sp, text=t[:c], bbox=(x0, y0, xm, y1))
            sp2 = dict(sp, text=t[c:], bbox=(xm, y0, x1, y1))
            o = sp.get("origin") or (x0, y1)
            sp2["origin"] = (xm, o[1])
            keep.append(sp1)
            move.append(sp2)
        pos = e
    if not move or not "".join(sp["text"] for sp in move).strip():
        return False
    f0 = sb[0][0]
    bx0, by0, _bx1, by1 = f0["bbox"]
    oy = (f0.get("origin") or (bx0, by1))[1]
    # FIX-F9 (PC F8 G1 tr.8 that: ca doan "After initial scepticism..." GIU TIENG ANH, khong vang): chu goc cua
    # manh chuyen cot VAN nam cuoi doan A tren trang -> khung GOC cua no ghi lai (A so huu khi B cung duoc viet ->
    # A xoa no; B khong viet -> A khong so huu -> giu goc A, manh khong mat). Cap A<->B qua _xcol_pair.
    _pair = next(_XCOL_PAIR_IDS)
    a["_xcol_tail_bbs"] = list(a.get("_xcol_tail_bbs") or ()) + [tuple(sp["bbox"]) for sp in move]
    a["_xcol_pair"] = _pair
    b["_xcol_head_of"] = _pair
    out = []
    for sp in move:
        w = sp["bbox"][2] - sp["bbox"][0]
        out.append(dict(sp, bbox=(bx0, by0, bx0 + 0.0 * w, by1), origin=(bx0, oy)))
    if out and not out[-1]["text"].endswith(" "):
        out[-1]["text"] = out[-1]["text"] + " "
    out[0]["text"] = out[0]["text"].lstrip()
    sa[-1] = keep
    sb[0] = out + list(sb[0])
    return True


def _xcol_join_fragments(blocks, report):
    """FIXEYE-5 (nhom 4, G1 v3 hang 46 that: cau "These natural regulatory // T cells (natural Tregs)..."
    bi cat o CUOI COT TRAI / DAU COT PHAI -> gui Google 2 manh -> "Những quy định tự nhiên này // Tế bào T").
    Doan A (nhieu dong, ket thuc GIUA CAU - khong dau cham cau) la khoi THAP NHAT cua cot; doan B la khoi
    CAO NHAT cua cot ngay ben phai; cung font chinh + co chu: MANH CAU cuoi cua A (<= 15 tu, sau dau cham
    cuoi cung) chuyen sang dau B -> ca cau dich chung 1 lan, ve trong khung B. A giu phan cau tron."""
    tb_ = [b for b in blocks if str(b.get("text") or "").strip() and not b.get("running_hf") and not b.get("list_seg")]

    def _col(x, y):
        return [c for c in tb_ if c["bbox"][0] < y and c["bbox"][2] > x]

    for a in tb_:
        ta = str(a["text"])
        if _XCOL_END_RE.search(ta) or not ta[-1:].isalpha() or len(a.get("spans") or []) < 2:
            continue
        ax0, ay0, ax1, ay1 = a["bbox"][:4]
        if any(c is not a and c["bbox"][1] >= ay1 - 1 for c in _col(ax0, ax1)):
            continue  # A khong phai khoi cuoi cot
        cands = [b for b in tb_ if b is not a and b["bbox"][0] >= ax1 - 2 and b["bbox"][1] < ay0
                 and b["bbox"][0] - ax1 < 0.6 * (ax1 - ax0)]
        if not cands:
            continue
        bx = min(c["bbox"][0] for c in cands)
        col_b = [c for c in cands if abs(c["bbox"][0] - bx) < 3]
        b = min(col_b, key=lambda c: c["bbox"][1])
        if any(c is not b and c["bbox"][3] <= b["bbox"][1] + 1 for c in _col(b["bbox"][0], b["bbox"][2])):
            continue  # B khong phai khoi dau cot
        tb = str(b["text"])
        if not tb[:1].isalpha() or len(b.get("spans") or []) < 2:
            continue
        if abs(float(a.get("size") or 0) - float(b.get("size") or 0)) > 0.3 or a.get("font") != b.get("font"):
            continue
        cut = max(ta.rfind(". "), ta.rfind("? "), ta.rfind("! "))
        frag = ta[cut + 2:].strip() if cut >= 0 else ""
        if not frag or len(frag.split()) > 15:
            continue
        if not _xcol_move_spans(a, b, frag):
            continue
        a["text"] = ta[:cut + 1].rstrip()
        b["text"] = frag + " " + tb
        a["_xcol_frag"] = frag
        report["xcol_join"] = report.get("xcol_join", 0) + 1
    _xcol_pair_blocks(tb_, report)


_XCOL_OPEN_WORDS = frozenset((
    "and", "or", "but", "nor", "the", "a", "an", "of", "to", "in", "on", "at", "by", "for", "with", "from", "as",
    "than", "that", "which", "whose", "whereas", "while", "between", "into", "onto", "via", "such", "its", "their",
    "is", "are", "was", "were", "be", "been", "has", "have", "had", "not", "also", "both", "either", "neither",
    "và", "hoặc", "của", "các", "những", "là", "có", "được", "bị", "với", "trong", "cho", "từ", "theo", "do", "khi",
    "nhưng", "mà", "như", "để", "về", "tại", "bằng", "hay", "một", "này", "đó",
))


def _xcol_pair_blocks(tb_, report):
    """FIX-F10 (3, REPLAY-F10: 8/9 doan cat qua cot van GUI 2 MANH giua cau - G1 p2/p4/p6 hop/p9/p10, G4 p1-p3;
    G1 p2 ghep hong mat 'trong'). Luat chung (R-xcol cua READING_PROFILE): khoi A ket thuc GIUA CAU (khong dau
    ket cau) va khoi B la khoi THAN BAI KE TIEP theo thu tu doc - cung font + co chu than (hinh, chu thich, hop,
    header khac font/co nen tu bo qua) - B mo dau chu thuong / '(' (hoac A dung o tu noi 'and', 'the', 'của'...)
    -> A+B la 1 CAU: danh dau cap (_xcol_pid); khi dich gui CA A+B 1 lan, ban dich tach lai theo ti le do dai o
    ranh gioi tu (moi nua ve trong cot/khung cua no - khong lap, khong mat). Ke tiep theo thu tu doc:
    (1) khoi cung font ngay DUOI A trong cung cot (bo qua hinh/chu thich chen giua), khong co -> (2) khoi cung
    font CAO NHAT cua cot ngay ben phai (B bat dau tren day A)."""
    def _sz(o):
        return float(o.get("size") or 0)

    def _same_font(x, y):
        return x.get("font") == y.get("font") and abs(_sz(x) - _sz(y)) <= 0.3

    def _free(o):
        return (o.get("_xcol_pid") is None and not o.get("_xcol_frag") and o.get("_xcol_head_of") is None
                and (not o.get("_list_item") or o.get("_after_heading"))  # than ngay sau tieu de (R3) van la doan van
                and not o.get("list_seg") and not o.get("running_hf"))

    def _hd(o):
        return all(tuple(sp.get("dir") or (1, 0)) == (1, 0) for ln in (o.get("spans") or []) for sp in ln)

    for a in tb_:
        ta = str(a.get("text") or "").rstrip()
        if not ta or _XCOL_END_RE.search(ta) or not ta[-1:].isalnum() or not _free(a) or not _hd(a):
            continue
        if len(ta.split()) < 4:
            continue  # nhan/tieu de ngan - khong phai doan than
        ax0, ay0, ax1, ay1 = [float(v) for v in a["bbox"][:4]]
        aw = max(1.0, ax1 - ax0)
        below = [c for c in tb_ if c is not a and _same_font(a, c) and float(c["bbox"][1]) >= ay1 - 1
                 and min(ax1, float(c["bbox"][2])) - max(ax0, float(c["bbox"][0])) > 0.5 * min(aw, float(c["bbox"][2]) - float(c["bbox"][0]))]
        cands = []
        if below:
            cands.append(min(below, key=lambda c: float(c["bbox"][1])))
        right = [c for c in tb_ if c is not a and _same_font(a, c) and float(c["bbox"][0]) >= ax1 - 2
                 and float(c["bbox"][0]) - ax1 < 0.6 * aw and float(c["bbox"][1]) < ay1]
        if right:
            bx = min(float(c["bbox"][0]) for c in right)
            col_b = [c for c in right if abs(float(c["bbox"][0]) - bx) < 3]
            cands.append(min(col_b, key=lambda c: float(c["bbox"][1])))
        _last = re.sub(r"[^\w]", "", ta.split()[-1].lower())
        b = None
        for c in cands:
            tb = str(c.get("text") or "").lstrip()
            if not tb or not _free(c) or not _hd(c) or _LIST_START_RE.match(tb) or _BULLET_START_RE.match(tb):
                continue
            if tb[:1].islower() or tb[:1] == "(" or _last in _XCOL_OPEN_WORDS:
                b = c
                break
        if b is None:
            continue
        pid = next(_XCOL_PAIR_IDS)
        a["_xcol_pid"], a["_xcol_role"] = pid, "a"
        b["_xcol_pid"], b["_xcol_role"] = pid, "b"
        report["xcol_pair"] = report.get("xcol_pair", 0) + 1


def _join_check_1690(blocks, report, pno=None):
    """1.6.9.0 Lane A: kiem tra noi cau qua cot/khoi TRUOC khi dich,
    bo sung cho _xcol_join_fragments/_xcol_pair_blocks (2 duong cu chi
    bat A ket thuc chu/so khong dau cau + B chu thuong cung font).
    Cap chac chan con sot (A dung o dau phay/cham phay/tu noi/gach
    noi, B mo dau so/Hy Lap/ten rieng/quote) -> danh dau cap
    _xcol_pid de dich CA CAU 1 lan bang co che san co. Nghi ngo chua
    chac -> dem + canh bao tieng Viet de soát, KHONG doan noi.
    Tra (so cap noi, so cap nghi)."""
    from .core1690_a import find_join_candidates

    joined = review = 0
    for cand in find_join_candidates(blocks):
        a, b = blocks[cand["a"]], blocks[cand["b"]]
        if cand["verdict"] == "join":
            if a.get("_xcol_pid") is not None or b.get("_xcol_pid") is not None:
                continue
            pid = next(_XCOL_PAIR_IDS)
            a["_xcol_pid"], a["_xcol_role"] = pid, "a"
            b["_xcol_pid"], b["_xcol_role"] = pid, "b"
            joined += 1
            report["join1690_pair"] = report.get("join1690_pair", 0) + 1
        elif cand["verdict"] == "review":
            review += 1
            report["join1690_review"] = report.get("join1690_review", 0) + 1
            if pno is not None:
                report.setdefault("join_review_pages", []).append(pno + 1)
                report["warnings"].append(
                    f"Trang {pno + 1}: {cand['reason']} "
                    f"(đoạn kết thúc “…{str(a.get('text') or '')[-40:]}” → "
                    f"đoạn sau “{str(b.get('text') or '')[:40]}…”)")
    return joined, review


_XPAGE_ABBR = frozenset(("e.g", "i.e", "al", "fig", "figs", "vs", "cf", "approx", "etc", "ref", "refs", "no", "vol",
                         "dr", "mr", "mrs", "st", "ca", "resp", "eq", "tab", "sp", "spp"))


def _xpage_head(tb):
    """V168-NEXT-8 B1: phan dau khoi B (trang sau) toi HET CAU dau tien (. ! ? roi cach + chu hoa/so hoac het khoi).
    Bo qua viet tat (e.g. / et al. / Fig. / 1 chu cai). Qua 60 tu hoac khong co -> None (khong noi - cach 1.6.7)."""
    tb = re.sub(r"\s+", " ", str(tb or "")).strip()
    for m in re.finditer(r"[.!?](?:[)\]\"”’]*)(?= [A-Z0-9(“\"]|$)", tb):
        k = m.end()
        w = re.findall(r"[\w.]+$", tb[:m.start()])
        tok = (w[0] if w else "").lower().rstrip(".")
        if tok in _XPAGE_ABBR or (len(tok) == 1 and tok.isalpha()):
            continue
        head = tb[:k].strip()
        return head if len(head.split()) <= 60 else None
    return None


def _xpage_peek_next(src_page, a):
    """V168-NEXT-8 B1 (do that Chapel & Haeney tr.121-136: 7/15 lan sang trang cat giua cau, 3 trang sau mo dau chu
    thuong, 4 co BANG o dau trang roi cau moi tiep): khoi than dau tien cua trang sau = cung font/co chu voi A, >=4 tu,
    rong >=60% A (o bang hep tu bi bo qua), khong phai header/footer chay. Tra phan dau toi het cau, hoac None."""
    doc = getattr(src_page, "parent", None)
    pno = int(src_page.number)
    if doc is None or pno + 1 >= len(doc):
        return None
    np_ = doc[pno + 1]
    if len(np_.get_text("text").strip()) < 40:
        return None  # trang sau la trang scan / trang hinh -> khong noi
    _sv = dict(_PMT8_LAST)
    try:
        nb = sort_blocks(extract_blocks(np_), np_.rect.width, np_.rect.height)
        hf = _running_header_idx(np_, nb)
    finally:
        _PMT8_LAST.clear()
        _PMT8_LAST.update(_sv)
    aw = float(a["bbox"][2]) - float(a["bbox"][0])
    for i, b in enumerate(nb):
        if i in hf or b.get("font") != a.get("font") or abs(float(b.get("size") or 0) - float(a.get("size") or 0)) > 0.3:
            continue
        tb = str(b.get("text") or "").strip()
        if len(tb.split()) < 4 or float(b["bbox"][2]) - float(b["bbox"][0]) < 0.6 * aw:
            continue
        if _LIST_START_RE.match(tb) or _BULLET_START_RE.match(tb):
            return None
        _last = re.sub(r"[^\w]", "", str(a["text"]).split()[-1].lower())
        if not (tb[:1].islower() or tb[:1] == "(" or _last in _XCOL_OPEN_WORDS):
            # 1.6.9.0: A dung o dau phay/cham phay/gach noi + B mo dau
            # so/Hy Lap/quote/ten rieng van la 1 cau qua trang.
            from .core1690_a import join_verdict as _jv1690
            _v = _jv1690(a.get("text"), tb, relation="cross_page",
                         size_diff=float(a.get("size") or 0)
                         - float(b.get("size") or 0),
                         font_same=(b.get("font") == a.get("font")))
            if _v["verdict"] != "join":
                return None  # khoi than dau trang sau la cau MOI -> khong noi
        head = _xpage_head(tb)
        # V168-NEXT-8b: khoi B CHI gom phan dau (khong con gi sau het cau) -> khong noi (B se trong)
        if head and len(head) >= len(re.sub(r"\s+", " ", tb).strip()) - 2:
            return None
        return head
    return None


def _xcol_pair_send(A, B):
    """FIX-F10 (3): chu gui dich cho CA CAU A+B (placeholder cong thuc cua B danh so tiep sau A).
    D4: 2 nua noi bang " ||| " - Google giu dau tach de tach lai dung cho ngat (xem _xcol_split_sep).
    Tra (send, formulas, co_cong_thuc)."""
    sa, sb = _formula_segments(A), _formula_segments(B)
    ta_s, fa = sa if sa is not None else (A["text"], [])
    tb_s, fb = sb if sb is not None else (B["text"], [])
    tb_s = FORMULA_PLACEHOLDER_RE.sub(lambda m: f"__SDF{int(m.group(1)) + len(fa)}__", tb_s)
    return str(ta_s).rstrip() + " " + _XCOL_SEP + " " + str(tb_s).lstrip(), list(fa) + list(fb), (sa is not None or sb is not None)


def _xcol_split_sep(trans, ta=None, tb=None):
    """D4: tach ban dich cau vat cot tai dau tach "|||" Google giu lai. Tra (nua1, nua2) hoac None (= khong
    tach duoc -> duong cu). Dieu kien chat, theo dung quyet dinh PC: DUNG 1 lan xuat hien; 2 nua deu khong
    rong sau khi strip; dau tach khong dinh trong tu (ky tu lien truoc / lien sau no khong phai chu/so -
    "tu|||nay" hay "|||" dinh dau/cuoi tu la Google dan nham / ghep tu, cat o do se lam mat/ghep chu).
    Khong kiem so theo ti le hay chu so: ranh gioi la chinh Google danh dau (PC 30/30 dung cho), 2 nua
    cong lai = toan bo ban dich tru dau tach nen khong mat chu nao. `ta`/`tb` chi de giu chu ky giong
    _xcol_split_trans, khong dung de quyet dinh."""
    trans = re.sub(r"\s+", " ", str(trans or "")).strip()
    if trans.count(_XCOL_SEP) != 1:
        return None
    k = trans.find(_XCOL_SEP)
    before = trans[k - 1] if k > 0 else ""
    after = trans[k + len(_XCOL_SEP)] if k + len(_XCOL_SEP) < len(trans) else ""
    if (before and (before.isalnum() or before == "_")) or (after and (after.isalnum() or after == "_")):
        return None  # dau tach dinh trong tu -> khong cat trong tu
    p1, p2 = trans[:k].strip(), trans[k + len(_XCOL_SEP):].strip()
    if not p1 or not p2:
        return None  # 1 nua rong -> khong tach
    return p1, p2


def _xcol_strip_sep(trans):
    """D4: luoc sach moi "|||" con sot trong ban dich (duong fallback) - dau tach khong bao gio lot vao file
    dich. Tra chuoi da chuan hoa khoang trang."""
    return re.sub(r"\s+", " ", str(trans or "").replace(_XCOL_SEP, " ")).strip()


def _xcol_split_trans(trans, ta, tb, with_flag=False):
    """FIX-F10 (3) + V168-NEXT-5c G-2 (gop y 21:47, parent chap nhan): tach ban dich CA CAU A+B (cau vat cot) lai 2
    nua. KHONG chia theo ti le ky tu tai 1 ranh gioi tu bat ky (cu: cat giua menh de -> moi nua 1 khuc vo nghia).
    Chi cat tai RANH GIOI AN TOAN: het cau (. ! ? + cach) hoac ranh gioi menh de / dau cau (, ; : – — ngoac).
    Uu tien ranh gioi gan diem ti le nhat (chi de chon giua cac ranh gioi an toan, sai <= 35 %); moi nua phai giu du
    CHU SO cua khoi goc. Khong co ranh gioi an toan gan -> dat ca cau vat o MOT vung (cat o het cau gan nhat truoc/sau,
    moi nua van giu du so cua khoi minh) va bao co vang (with_flag -> (p1, p2, True)). Khong co -> cach 1.6.7 (ranh gioi
    tu gan ti le, giu du so) + vang. Khong co ca diem do -> None (dich rieng tung khoi nhu cu)."""
    trans = re.sub(r"\s+", " ", str(trans or "")).strip()
    la, lb = len(str(ta or "")), len(str(tb or ""))
    if not trans or la <= 0 or lb <= 0:
        return None
    target = len(trans) * la / float(la + lb)
    da = Counter(ch for ch in str(ta) if ch.isdigit())
    db = Counter(ch for ch in str(tb) if ch.isdigit())

    def _ok(k):
        p1, p2 = trans[:k].strip(), trans[k:].strip()
        if not p1 or not p2:
            return None
        if da - Counter(ch for ch in p1 if ch.isdigit()) or db - Counter(ch for ch in p2 if ch.isdigit()):
            return None
        return p1, p2
    sent = [m.end() for m in re.finditer(r"[.!?…](?:[)\]\"”’]*)\s", trans)]
    clause = [m.end() for m in re.finditer(r"[,;:](?:[)\]\"”’]*)\s|\s[–—]\s|\)\s", trans)]
    clause += [m.start() for m in re.finditer(r"\s\(", trans)]
    # ranh gioi NEO: Google giu nguyen token cuoi cua A va token dau cua B (ma, so, ky hieu - vd o bang '(α2, L2)2, J,
    # SC' / 'ε2, L2') -> cat dung giua 2 token do = dung ranh gioi goc (an toan, uu tien truoc het)
    _ta, _tb = str(ta).split(), str(tb).split()
    anchor = []
    if _ta and _tb:
        for m in re.finditer(r" ", trans):
            k = m.start()
            if trans[:k].endswith(_ta[-1]) and trans[k + 1:].startswith(_tb[0]):
                anchor.append(k)
    for k in sorted(anchor, key=lambda k: abs(k - target)):
        r = _ok(k)
        if r is not None:
            return (r[0], r[1], False) if with_flag else r
    safe = sorted(set(sent) | set(clause))
    for k in sorted(safe, key=lambda k: abs(k - target)):
        if abs(k - target) > 0.35 * len(trans):
            break
        r = _ok(k)
        if r is not None:
            return (r[0], r[1], False) if with_flag else r
    # G-2: khong co ranh gioi an toan gan -> ca cau vat o 1 vung (het cau gan nhat), to vang ca 2 nua de soat
    # (chu so cua cau vat di CUNG cau sang vung kia - khong mat so nao; chi bat buoc 2 nua khong rong)
    # (PC rp20r5e G4 p2 that: dua ca cau sang 1 vung lam CD80/CD86/PD-L2 cua khoi B sang khoi A -> kiem so theo khoi
    # cua B hong -> CA doan B giu nguyen tieng Anh. Nen: chi nhan diem het cau khi MOI nua van giu du so cua khoi minh.)
    for k in sorted(sent, key=lambda k: abs(k - target)):
        r = _ok(k)
        if r is not None:
            return (r[0], r[1], True) if with_flag else r
    # khong co ca diem het cau giu du so -> cach 1.6.7 (ranh gioi tu gan ti le, giu du so, sai <= 35 %) + VANG soat
    for k in sorted((m.start() for m in re.finditer(r" ", trans)), key=lambda k: abs(k - target)):
        if abs(k - target) > 0.35 * len(trans):
            break
        r = _ok(k)
        if r is not None:
            return (r[0], r[1], True) if with_flag else r
    return None


def _join_stacked_labels(blocks, report):
    """FIXEYE-5 (nhom 5, G4 p2 that: nhan hinh "Cell" / "membrane" 2 dong chong nhau la 2 block rieng ->
    dich rieng -> "tế bào" (chu ti hon) tren "màng" = sai thu tu nghia; G1 "Normal carrier" / "liver
    histology"): 2 khoi 1 dong, ngan (<= 3 tu), cung font/co/mau, CHONG DOC sat nhau (khe <= 0.4 co),
    can giua/chong ngang, dong tren khong ket thuc bang dau cau, dong duoi bat dau CHU THUONG, khong
    phai viet tat in hoa -> 1 nhan (dich chung, ve trong khung hop nhat)."""
    def _one(b):
        t = str(b.get("text") or "").strip()
        return (len(b.get("spans") or []) == 1 and t and len(t.split()) <= 3 and not _caps_abbr(t)
                and not b.get("running_hf") and not b.get("list_seg")
                and all(tuple(sp.get("dir") or (1, 0)) == (1, 0) for sp in b["spans"][0]))

    used = set()
    out = []
    for i, a in enumerate(blocks):
        if i in used:
            continue
        if _one(a) and not re.search(r"[.!?:;,]$", a["text"].strip()):
            for j, b in enumerate(blocks):
                if j == i or j in used or not _one(b):
                    continue
                tb = b["text"].strip()
                if not tb[:1].islower():
                    continue
                if (a.get("font") != b.get("font") or abs(float(a["size"]) - float(b["size"])) > 0.3
                        or tuple(a.get("color") or ()) != tuple(b.get("color") or ())):
                    continue
                ax0, ay0, ax1, ay1 = a["bbox"][:4]
                bx0, by0, bx1, by1 = b["bbox"][:4]
                sz = float(a["size"])
                if not (-0.5 * sz <= by0 - ay1 <= 0.4 * sz):
                    continue
                if min(ax1, bx1) - max(ax0, bx0) < 0.5 * min(ax1 - ax0, bx1 - bx0):
                    continue
                u = fitz.Rect(a["bbox"]) | fitz.Rect(b["bbox"])
                if any(k not in (i, j) and k not in used and (fitz.Rect(o["bbox"]) & u).get_area() > 0.5
                       for k, o in enumerate(blocks)):
                    continue
                nb = dict(a)
                nb["text"] = a["text"].strip() + " " + tb
                nb["bbox"] = (u.x0, u.y0, u.x1, u.y1)
                nb["spans"] = list(a["spans"]) + list(b["spans"])
                nb["merged_lines"] = 2
                used.add(j)
                a = nb
                report["stacked_labels"] = report.get("stacked_labels", 0) + 1
                break
        out.append(a)
    return out


def _translate_text_page_core(page, src_page, translator, opts, report, pno):
    """Dich 1 trang co lop chu, de len dung vi tri cu.

    THU TU MOI (A-04, sua loi B-04): do/vua/khong-vua TRUOC khi redact.
    1) Dich tung block (chua viet gi). 2) Do tung ban dich trong khung
    + dry-run tren trang nhap; block nao khong vua du co toi 5pt thi
    GIU NGUYEN text goc (khong redact, khong viet). 3) Chi redact cac
    block se viet that. 4) Viet; neu insert that van rc < 0 thi viet
    lai text goc vao o cu (luoi cuoi). 5) Do lai span vua viet bang toa
    do that (A-19). Khong bao gio de block trang vi redact truoc.
    """
    global _PMT1_ON
    _PMT1_ON = bool(opts.get("pmt1_symbol_glue", True))  # PMT-1 (1.6.8): mac dinh BAT tu V168-NEXT-4
    global _PMT4_ON
    _PMT4_ON = bool(opts.get("pmt4_style_tags", False))  # PMT-4 (1.6.8): mac dinh tat = nhu 1.6.7
    src = opts["src_lang"]
    dst = opts["dst_lang"]
    specialty = opts.get("specialty", "general")
    glossary = dict(opts.get("glossary", {}))
    script = script_of_lang(dst)
    # FIXEYE F2: khoi dang xu ly (khung goc) -> moi duong giu goc danh dau dung khoi do
    _flag_reset(report, pno)
    _fl_cur = [None]
    _fl_bb = report.setdefault("_flag_bb", {}).setdefault(pno, {})
    _fl_bb.clear()
    _P2C = _para_record.begin(report, pno)  # PMT-2: ngu canh ho so doan (chi ghi, khong doi xu ly)
    rtl = bool(config.LANGS.get(dst, {}).get("rtl"))
    page_w, page_h = src_page.rect.width, src_page.rect.height
    blocks = sort_blocks(extract_blocks(src_page), page_w, page_h)
    # PMT-8a / PMT-9 (1.6.8): bao chu trung da bo; doan co ky tu goc khong giai ma duoc -> vang dam
    if _PMT8_LAST.get("dup_dropped"):
        report.setdefault("warnings", []).append(
            f"Trang {pno + 1}: " + _wmsg_pt("pmt8_dup_dropped", n=_PMT8_LAST["dup_dropped"]))
        report.setdefault("pmt8_dup_dropped", {})[pno + 1] = _PMT8_LAST["dup_dropped"]
    if _PMT8_LAST.get("pua_chars"):
        report.setdefault("pmt9_pua_chars", {})[pno + 1] = _PMT8_LAST["pua_chars"]
    _bad_bl = [b for b in blocks if b.get("src_bad")]
    if _bad_bl:
        for _b in _bad_bl:
            _flag_add(report, pno, _b["bbox"], "src_bad")
        report.setdefault("warnings", []).append(
            f"Trang {pno + 1}: " + _wmsg_pt("pmt9_undecodable", n=len(_bad_bl)))
        report.setdefault("pmt9_src_bad", {})[pno + 1] = sum(b["src_bad"] for b in _bad_bl)
        if opts.get("nc_reread_bad_font", False):
            _nc_reread_blocks(src_page, _bad_bl, opts, report, pno)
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
    except Exception as _e_sw:
        log_event("WARNING", "E-LAY-01", f"FIX-F9d: sap cot header/footer loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
        pass
    try:
        blocks = _join_stacked_labels(blocks, report)
    except Exception as e:  # noqa: BLE001 - FIX-F9 (ROOTCAUSE-2b item 7): lop doi chu that bai
        # KHONG duoc im lang - ghi log + canh bao de trang duoc xem lai (giu nguyen cac khoi).
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: gop nhan xep chong loi: {e}")
        report["warnings"].append(
            f"Trang {pno + 1}: gộp nhãn xếp chồng lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này"
        )
    # Bao cao ad-hoc (vd: test cu) co the thieu khoa moi - bo sung de
    # khong KeyError khi ghi ly do giu nguyen.
    report.setdefault("failure_reasons", Counter())
    report.setdefault("preserved_pages", [])
    # A-10 / FIXS-4 (luat user 21:46-21:57): CHI trang Tai lieu tham khao giu nguyen ca
    # trang (dich trich dan lam sai ten tac gia / ten bai / tap chi). Muc luc / Index /
    # Bang ky hieu: dich nhu trang thuong, so muc / dau cham dan / so trang / chu viet
    # tat tach thanh manh GIU NGUYEN dung cho (layout.split_list_page_blocks).
    # FIX-F9 (ROOTCAUSE-2b item 7): lop tach manh that bai KHONG duoc giet ca cuon sach
    # trong im lang - ghi log + canh bao, giu nguyen cac khoi (fail-soft).
    preserved = classify_preserved_page(src_page.get_text("text"))
    # 1.6.9.5 lane A: phan loai trang (bia/muc luc/chi muc/tai lieu
    # tham khao/than sach) dem vao bao cao; CHI trang tham khao
    # CHAC CHAN (tieu de ro + mat do trich dan cao, hoac trang noi
    # tiep sau trang tham khao) moi giu goc them ngoai luat cu -
    # bo qua Google, dem ro ly do, khong vang loi. Trang chua chac
    # dich nhu cu; trang cu da giu goc khong bi mo lai.
    _type1695 = None
    try:
        from .core1695_a import classify_pages as _classify1695

        _lines1695 = [ln.strip() for ln in
                      (src_page.get_text("text") or "").splitlines()
                      if ln.strip()]
        _cur1695 = {"page": pno + 1, "segments": [
            {"orig": ln} for ln in _lines1695]}
        _prev1695 = report.get("_page1695_prev")
        _pair1695 = [_prev1695, _cur1695] if _prev1695 and \
            _prev1695.get("page") == pno else [_cur1695]
        try:
            _total1695 = len(src_page.parent)
        except Exception:  # noqa: BLE001
            _total1695 = None
        _row1695 = _classify1695(
            _pair1695, total_pages=_total1695)["rows"][-1]
        _type1695 = _row1695["type"]
        report["_page1695_prev"] = _cur1695
        _counts1695 = report.setdefault("page_types1695", {})
        _counts1695[_type1695] = _counts1695.get(_type1695, 0) + 1
        if _type1695 == "references" and not preserved:
            preserved = "references"
            report.setdefault("references_kept1695", []).append({
                "page": pno + 1, "chars": _row1695["chars"],
                "segments": _row1695["segments"],
                "reason_vi": _row1695["reason_vi"]})
            report["warnings"].append(
                f"Trang {pno + 1}: tài liệu tham khảo chắc chắn "
                f"({_row1695['reason_vi']}) - giữ nguyên gốc theo "
                f"quy định, không tô vàng lỗi, không gửi Google "
                f"({_row1695['chars']} ký tự)")
    except Exception as _e1695:  # noqa: BLE001 - phan loai khong hong trang
        log_event("WARNING", "E-LAY-01",
                  f"Trang {pno + 1}: phan loai trang 1.6.9.5 loi: "
                  f"{type(_e1695).__name__}: {_e1695}")
    try:
        if preserved and preserved != "references":
            blocks, _lk = split_list_page_blocks(src_page, blocks, preserved)
            preserved = None
        elif not preserved:
            blocks, _lk = split_list_page_blocks(src_page, blocks, None)  # muc luc so trang canh phai
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: tach manh muc luc/index loi: {e}")
        report["warnings"].append(
            f"Trang {pno + 1}: tách mảnh mục lục/index lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này"
        )
    if not preserved and any(b.get("list_seg") for b in blocks):
        _list_leader_reclaim(src_page, blocks, page_w)  # MINORFIX-C A10
    if preserved:
        _P2C["preserved"], _P2C["blocks"] = preserved, blocks  # PMT-2
        report["skipped_blocks"] += len(blocks)
        report["failure_reasons"]["trang_bao_toan"] += 1
        report["preserved_pages"].append((pno + 1, preserved))
        report["warnings"].append(
            f"Trang {pno + 1}: giữ nguyên cả trang ({preserved}) - không dịch"
        )
        return
    # A-09: bang co luoi -> dich theo o (block trong o khong dich rieng)
    _ks7_orph = []
    table_cells, handled_idx = _detect_table_cells(src_page, blocks, _ks7_orph)
    # FIX-PC3: o 'grid_only' (bang co o gop) chi cho ban ghi Word - khong dich/ve/che theo o
    grid_cells = [c for c in table_cells if c.get("grid_only")]
    table_cells = [c for c in table_cells if not c.get("grid_only")]
    for _oi, _obb, _otx in _ks7_orph:  # KS-7: chu vao vung bang = chu ra o + chu ngoai o (giu goc + VANG, khong bo)
        _flag_add(report, pno, _obb, "kept")
        report["table_orphan_spans"] = report.get("table_orphan_spans", 0) + 1
        report["warnings"].append(f"Trang {pno + 1}: " + _wmsg_pt("ks7_table_orphan", t=_otx[:40]))
    # FIXS-4: manh so muc / so trang / chu viet tat cua muc luc-index-ky hieu: giu goc dung cho
    _lkeep = {i for i, b in enumerate(blocks) if b.get("list_keep") and i not in handled_idx}
    if _lkeep:
        # dem nhu doan chi-so thuong (chi_so) - chu viet tat/so La Ma: chi dem da bo qua
        report["skipped_blocks"] += len(_lkeep)
        _nnum = sum(1 for i in _lkeep if is_number_only(blocks[i]["text"]))
        if _nnum:
            report["failure_reasons"]["chi_so"] += _nnum
        handled_idx = set(handled_idx) | _lkeep
    _img_rects = _page_img_rects(src_page)  # FIXP: hinh anh = ranh tran (khong de chu len hinh)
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
        try:
            _sk2 = {_map[i] for i in _skip} if len(_nb) != len(blocks) or blocks is _nb else set(_skip)
            _xcol_join_fragments([b for i, b in enumerate(blocks) if i not in _sk2 and i not in hf_idx], report)
            # 1.6.9.0 Lane A: kiem tra noi cau con sot truoc khi dich
            _join_check_1690([b for i, b in enumerate(blocks) if i not in _sk2 and i not in hf_idx],
                             report, pno=pno)
        except Exception as e:  # noqa: BLE001 - FIX-F9 (ROOTCAUSE-2b item 7): lop noi manh cau
            # qua cot that bai KHONG duoc im lang - ghi log + canh bao (giu nguyen cac khoi).
            log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: noi manh cau qua cot loi: {e}")
            report["warnings"].append(
                f"Trang {pno + 1}: nối mảnh câu qua cột lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này"
            )
        m_ctx = {
            "blocks": blocks,
            "obstacles": _page_obstacles(src_page, blocks, table_cells, f_regions),
            "split": _column_split([b for i, b in enumerate(blocks) if i not in hf_idx], page_w),
            "bottom": _body_bottom_limit(src_page, blocks, hf_idx),
            "hf_rects": [fitz.Rect(blocks[i]["bbox"]) for i in hf_idx],
            # mep phai vung chu (than bai) - gioi han cho manh header/footer
            # FIXS-4: manh dong muc luc/index (list_seg, viet nhu dai header) tinh ca vao le phai
            "text_right": max(
                (b["bbox"][2] for i, b in enumerate(blocks) if i not in hf_idx or b.get("list_seg")),
                default=page_w,
            ),
        }
    except Exception as e:  # pragma: no cover - lop bao ve
        report["warnings"].append(
            f"Trang {pno + 1}: bỏ qua bước bố cục giống gốc (dùng cách co chữ trong khung): {e}"
        )
        m_ctx = None
    to_write = []
    _P2C.update(blocks=blocks, cells=table_cells, grid_cells=grid_cells, handled=set(handled_idx), hf=set(hf_idx),
                to_write=to_write)  # PMT-2 (+FIX-PC3 grid_cells: luoi bang cho Word)
    rtl_warned = False

    def _note_skip(reason):
        report["failure_reasons"][reason] += 1
        if reason not in ("chi_so", "cong_thuc") and _fl_cur[0] is not None:
            _flag_add(report, pno, _fl_cur[0], "kept")  # FIXEYE F2

    def _fl_set(x, ref=None):
        try:
            _fl_cur[0] = _dnh_bb(x)
        except Exception:  # noqa: BLE001
            _fl_cur[0] = None
        if ref is not None and _fl_cur[0] is not None:
            _fl_bb[ref] = _fl_cur[0]

    # FIXP (do no harm THEO KHOI): chot cuoi trang thay ban dich cua cac khoi nay se
    # chong/tran -> dich lai trang, cac khoi nay GIU NGUYEN chu goc (khong redact, khong
    # viet), phan con lai van dich. Khop theo TAM block nam trong khung khoi da danh dau.
    _keep = [(fitz.Rect(r[:4]), (r[4] if len(r) > 4 else "overlap"), (r[5] if len(r) > 5 else ""))
             for r in (opts.get("_dnh_keep") or ())]

    def _dnh_kept(bb, ref):
        if not _keep:
            return False
        c = fitz.Point((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        hit = next(((w, n) for r, w, n in _keep if c in r), None)
        if hit is None:
            return False
        why, _nums = hit
        _fl_cur[0] = tuple(bb)  # FIXEYE F2
        from .warn_i18n import wmsg

        report["skipped_blocks"] += 1
        _note_skip("khong_vua_khung")  # ly do co dinh (E-FIT-01); canh bao noi ro ly do tung khoi
        # MINORFIX-C A8: giu goc vi mat so -> neu ro so nao (vi/en/fr qua warn_i18n)
        _wt = wmsg("pt_dnh_why_number_n", nums=_nums) if (why == "number" and _nums) else wmsg("pt_dnh_why_" + why)
        report["warnings"].append(f"Trang {pno + 1}: " + wmsg("pt_dnh_block", why=_wt, ref=ref))
        return True

    _pf = []
    _pf_pairs = {}
    for i, b in enumerate(blocks):
        if i in handled_idx or is_number_only(b["text"]) or is_math_block(b):
            continue
        if b.get("_xcol_pid") is not None:
            # FIX-F10 (3): cap cat qua cot -> lay truoc CA CAU A+B (khong gui manh A / B rieng)
            _pf_pairs.setdefault(b["_xcol_pid"], {})[b.get("_xcol_role")] = b
            continue
        try:
            _at = None if rtl else _inline_atoms(b)
        except Exception as _e_sw:
            log_event("WARNING", "E-LAY-01", f"FIX-F9d: inline atoms (lay truoc) loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
            _at = None
        if _at is not None:
            _pf.append(_at[0])
            continue
        _segs = _formula_segments(b)
        _pf.append(_segs[0] if _segs is not None else b["text"])
    for _pp in _pf_pairs.values():
        if "a" in _pp and "b" in _pp:
            try:
                _pf.append(_xcol_pair_send(_pp["a"], _pp["b"])[0])
            except Exception as _e_sil:  # noqa: BLE001 - lay truoc chi la toi uu; dich van chay o vong duoi
                _silent(None, "_dnh_kept", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    _pf.extend(
        c["text"] for c in table_cells
        if not is_number_only(c["text"]) and not is_math_block({"text": c["text"], "font": ""})
    )
    _prefetch_page(translator, _pf, src, dst, glossary, specialty)
    _xp_parts, _xp_done = {}, set()

    def _xp_plain(k):
        o = blocks[k]
        if k in handled_idx or is_number_only(o["text"]) or is_math_block(o):
            return False
        if block_is_formula_region(o["bbox"], f_regions) or is_display_equation(o, text_left, text_right):
            return False
        if _keep:
            c = fitz.Point((o["bbox"][0] + o["bbox"][2]) / 2, (o["bbox"][1] + o["bbox"][3]) / 2)
            if any(c in r for r, _w, _n in _keep):
                return False
        if not rtl and _inline_atoms(o) is not None:
            return False
        return True

    def _xcol_pair_trans(i):
        """FIX-F10 (3): cap A/B cat qua cot (_xcol_pair_blocks) -> dich CA CAU 1 lan, tach lai 2 nua. Moi loi /
        dieu kien khong du -> None: moi khoi dich rieng nhu cu (khong mat chu)."""
        pid = blocks[i].get("_xcol_pid")
        if pid is None:
            return None
        if pid not in _xp_done:
            _xp_done.add(pid)
            try:
                mem = [k for k, o in enumerate(blocks) if o.get("_xcol_pid") == pid]
                ia = next(k for k in mem if blocks[k].get("_xcol_role") == "a")
                ib = next(k for k in mem if blocks[k].get("_xcol_role") == "b")
                if not (_xp_plain(ia) and _xp_plain(ib)):
                    return None
                A, B = blocks[ia], blocks[ib]
                send, fab, _has_f = _xcol_pair_send(A, B)
                wa = f"Trang {pno + 1}: {_block_ref(pno, ia)}"
                wb = f"Trang {pno + 1}: {_block_ref(pno, ib)}"
                n0 = len(report.get("_flag_where") or [])
                # 1.6.8.2 §10c: ca 2 nua da bi bo offline tu choi -> ca cau khong gui bo offline lan nua
                with _offline_scope(translator, "pair_scope", [A["text"], B["text"]]):
                    trans = _translate_one(translator, send, src, dst, glossary, specialty, report, wa)
                if not trans or not trans.strip():
                    return None
                if fab:
                    trans, ok = _restore_formula_placeholders(trans, fab)
                    if not ok:
                        return None
                src_plain = str(A["text"]).rstrip() + " " + str(B["text"]).lstrip()
                # D4: Google giu dung 1 "|||" o dung cho ngat -> tach 2 nua, moi nua ve cot cua no, KHONG vang
                # xcol. Moi truong hop khac -> duong cu ben duoi (tach theo ranh gioi an toan + vang xcol khi
                # can), ban dich da luoc sach "|||" truoc khi tach/kiem tra.
                _sep = _xcol_split_sep(trans, A["text"], B["text"])
                if _sep is not None:
                    if _same_as_src(src_plain, _sep[0] + " " + _sep[1]):
                        return None  # Google tra nguyen goc (kem dau tach) -> dich rieng tung khoi nhu cu
                    report["xcol_pair_sep"] = report.get("xcol_pair_sep", 0) + 1
                    trans = _sep[0] + " " + _sep[1]
                    parts = (_sep[0], _sep[1], False)
                else:
                    trans = _xcol_strip_sep(trans)
                    if _same_as_src(src_plain, trans):
                        return None
                    parts = _xcol_split_trans(trans, A["text"], B["text"], with_flag=True)
                    if parts is None:
                        return None
                if parts[2]:  # G-2: khong cat duoc o ranh gioi menh de -> ca cau o 1 vung + VANG ca 2 nua
                    report.setdefault("_flag_where", []).extend([(wa, "xcol"), (wb, "xcol")])  # NEXT-6: nhan ly do dung
                    report["xcol_pair_whole"] = report.get("xcol_pair_whole", 0) + 1
                    # 1.6.8.2 A6 (gui9 G4 p2 that: vang CA 2 doan cot 12 + 14 dong cho 1 cau vat): ghi DUNG cau vat (duoi
                    # nua 1 tu het cau cuoi, dau nua 2 toi het cau dau) -> to vang dung cau do; khong tim chac -> ca khoi.
                    _xs = report.setdefault("_xcol_sent", {})
                    _m1 = list(re.finditer(r"[.!?…](?:[)\]\"”’]*)\s", parts[0] + " "))
                    _t1 = (parts[0][_m1[-1].end():] if _m1 else "").strip()
                    _m2 = re.search(r"[.!?…](?:[)\]\"”’]*)(?:\s|$)", parts[1])
                    _t2 = (parts[1][:_m2.end()] if _m2 else "").strip()
                    if _t1 and _t2:
                        _xs[wa], _xs[wb] = _t1, _t2
                parts = parts[:2]
                # co vang (offline / so lech / thuat ngu...) cua CA CAU -> ap cho CA 2 nua
                fw = report.setdefault("_flag_where", [])
                for w_, why in list(fw[n0:]):
                    if w_ == wa:
                        fw.append((wb, why))
                for w in check_paragraph(src_plain, trans, src, dst):
                    report["warnings"].append(f"Trang {pno + 1}: {w} | {_block_ref(pno, ia)}+{_block_ref(pno, ib)}")
                _xp_parts[ia] = (parts[0], _has_f)
                _xp_parts[ib] = (parts[1], _has_f)
                report["xcol_pair_sent"] = report.get("xcol_pair_sent", 0) + 1
            except Exception as _e_xp:  # noqa: BLE001 - dich rieng tung khoi nhu cu, KHONG im lang
                log_event("WARNING", "E-LAY-01", f"FIX-F10: dich cap cat qua cot loi: {type(_e_xp).__name__}: {_e_xp}")
                return None
        return _xp_parts.get(i)

    # V168-NEXT-8 B1: cau CAT QUA TRANG (cuoi trang N giua cau -> dau trang N+1 chu thuong). Trang N: gui A + phan dau B
    # (toi het cau) 1 lan, tach o ranh gioi an toan (_xcol_split_trans: so cua moi nua o lai trang cua no), A nhan nua 1;
    # nua 2 gui sang trang N+1 (report['_xpage_carry']). Trang N+1: khoi bat dau DUNG phan dau do = nua 2 + dich phan con
    # lai. Moi dieu kien khong du / khong khop -> moi khoi dich rieng nhu 1.6.7 (A chi nhan nua cua A: khong lap, khong mat).
    _xpg_carry = report.setdefault("_xpage_carry", {})
    _xpg_parts = {}
    _xpg_bhead = {}  # V168-NEXT-8b: khoi B -> phan dau da dich o trang truoc (kiem so theo khoi bo qua phan do)
    _xpg_ia = None
    if opts.get("xpage_join", True) and not rtl:
        try:
            _dom = Counter()
            for _k, _o in enumerate(blocks):
                if _k not in hf_idx:
                    _dom[(_o.get("font"), round(float(_o.get("size") or 0), 1))] += len(str(_o.get("text") or ""))
            _df = _dom.most_common(1)[0][0] if _dom else None
            for _k in range(len(blocks) - 1, -1, -1):
                _o = blocks[_k]
                if _k in hf_idx or (_o.get("font"), round(float(_o.get("size") or 0), 1)) != _df:
                    continue
                _ta = str(_o.get("text") or "").rstrip()
                if (len(_ta.split()) >= 4 and not _XCOL_END_RE.search(_ta)
                        and (_ta[-1:].isalnum() or _ta[-1:] in ",;-(")
                        and _o.get("_xcol_pid") is None and not _o.get("_xcol_frag") and _xp_plain(_k)
                        and _formula_segments(_o) is None):
                    _xpg_ia = _k
                break  # chi khoi THAN CUOI CUNG cua trang
        except Exception as _e_xg:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"V168-NEXT-8 B1: chon khoi cuoi trang loi: {type(_e_xg).__name__}: {_e_xg}")
            _xpg_ia = None

    def _xpage_trans(i):
        """V168-NEXT-8 B1: (ban dich, False) cho khoi A cuoi trang / khoi B dau trang; None = dich nhu cu."""
        if i in _xpg_parts:
            return _xpg_parts[i]
        _xpg_parts[i] = None
        try:
            b = blocks[i]
            if i == _xpg_ia:
                head = _xpage_peek_next(src_page, b)
                if not head:
                    return None
                wa = f"Trang {pno + 1}: {_block_ref(pno, i)}"
                _bt = str(b["text"]).rstrip()
                send = _bt + head if _bt.endswith("-") else _bt + " " + head
                n0 = len(report.get("_flag_where") or [])
                trans = _translate_one(translator, send, src, dst, glossary, specialty, report, wa)
                if not trans or not trans.strip() or _same_as_src(send, trans):
                    return None
                # V168-NEXT-8b (B1 PC Chapel tr.129/131 offline 06/12: cach cu tach ban dich o het cau gan ti le -> NUA
                # CUOI cua A ("A self-peptide ... with no access to") sang trang sau; khoi B trang sau KHONG dich duoc
                # (giu goc) -> nua do MAT HAN, khong vang). Nay: CA CAU VAT o khoi A (trang N, khong phu thuoc trang sau);
                # trang N+1 khoi B chi dich PHAN CON LAI sau het cau. B hong -> B giu goc + vang (lap y, khong mat).
                for w in check_paragraph(send, trans, src, dst):
                    report["warnings"].append(f"Trang {pno + 1}: {w} | {_block_ref(pno, i)} + p{pno + 2:04d}")
                _xpg_carry[pno + 1] = {"head": head}
                report["xpage_join"] = report.get("xpage_join", 0) + 1
                _xpg_parts[i] = (trans.strip(), False)
                return _xpg_parts[i]
            c = _xpg_carry.get(pno)
            if not c:
                return None
            bt = re.sub(r"\s+", " ", str(b["text"])).strip()
            if not bt.startswith(c["head"]):
                return None
            rest = bt[len(c["head"]):].strip()
            wb = f"Trang {pno + 1}: {_block_ref(pno, i)}"
            _xpg_carry.pop(pno, None)
            if b.get("_xcol_pid") is not None or not _xp_plain(i) or _formula_segments(b) is not None:
                report.setdefault("_flag_where", []).append((wb, "xcol"))  # dich ca khoi theo duong khac: phan dau lap -> vang
                report["xpage_rest_failed"] = report.get("xpage_rest_failed", 0) + 1
                return None
            try:
                tr = _translate_one(translator, rest, src, dst, glossary, specialty, report, wb) if rest else ""
            except Exception:
                tr = ""
            if not tr or not tr.strip() or _same_as_src(rest, tr):
                # phan dau da dich o trang truoc; B dich lai CA khoi (hoac giu goc) -> phan dau co 2 lan: TO VANG
                report.setdefault("_flag_where", []).append((wb, "xcol"))
                report["xpage_rest_failed"] = report.get("xpage_rest_failed", 0) + 1
                return None
            report["xpage_used"] = report.get("xpage_used", 0) + 1
            _xpg_bhead[i] = c["head"]
            _xpg_parts[i] = (tr.strip(), False)
            return _xpg_parts[i]
        except Exception as _e_xg:  # noqa: BLE001 - dich rieng nhu cu, KHONG im lang
            log_event("WARNING", "E-LAY-01", f"V168-NEXT-8 B1: cau qua trang loi: {type(_e_xg).__name__}: {_e_xg}")
            _xpg_parts[i] = None
            return None

    for i, b in enumerate(blocks):
        bref = _block_ref(pno, i)
        if i in handled_idx:
            continue
        _fl_set(b, bref)
        if _dnh_kept(_dnh_bb(b), bref):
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
        _xpt = _xcol_pair_trans(i)
        if _xpt is None and (i == _xpg_ia or _xpg_carry.get(pno)):
            _xpt = _xpage_trans(i)  # V168-NEXT-8 B1
        if _xpt is not None:
            to_write.append({"block": b, "trans": _xpt[0], "kind": "block", "formula": _xpt[1], "idx": i,
                             "xcol_pair": b.get("_xcol_pid"), **({"xpage_head": _xpg_bhead[i]} if i in _xpg_bhead else {})})
            continue
        # FIX-GREAL B (G-REAL 12/12 Roitt tr.102 Bang 3.2 in XOAY: khoi xoay co chu Hy Lap / chi so di duong ATOM /
        # GIU CHO CONG THUC - 2 duong nay chi viet NGANG -> 48 cum dich viet ngang trong cot doc hep, 0,7-8 pt).
        # Khoi xoay: chi so tren/duoi (khong viet xoay dung duoc) -> GIU GOC + vang; con lai -> duong chu thuong
        # (viet XOAY theo huong dong goc, A-123), khong qua atom / giu cho cong thuc.
        _rot_plain = False
        if not rtl and _block_direction(b) is not None:
            if _rot_has_script(b):
                report["skipped_blocks"] += 1
                _note_skip("khong_vua_khung")
                report["warnings"].append(
                    f"Trang {pno + 1}: khối chữ xoay có chỉ số trên/dưới - giữ nguyên bản gốc (tô vàng): {bref}")
                if _fl_cur[0] is not None:
                    _flag_add(report, pno, _fl_cur[0], "kept")
                continue
            _rot_plain = True
        # fix45 digital_b: cong thuc noi dong co chi so/bien nghieng ->
        # atom (ve lai glyph). Placeholder hong / loi -> duong cu ben duoi.
        try:
            _at = None if (rtl or _rot_plain) else _inline_atoms(b)
        except Exception as _e_sw:
            log_event("WARNING", "E-LAY-01", f"FIX-F9d: inline atoms loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
            _at = None
        if _at is not None:
            _a_wruns = None
            _a_runs = None
            try:
                _tga = _pmt4_build_formula(b, _at[0]) if _PMT4_ON else None
                if _tga is not None:  # PREP-8 PMT-4c: the kieu + giu cho atom cung luc
                    _tph, _ast = _pmt4_translate(translator, b, _tga[0], src, dst, glossary, specialty, report,
                                                 f"Trang {pno + 1}: {bref}", pno, _fl_cur[0], plain=_at[0])
                    _pst = report["pmt4"]
                    _asy = _pmt4_atom_styles(_tph, len(_at[1]), _ast) if (_ast and _tph) else None
                    if _ast and _asy is None:
                        # Google lam hong giu cho atom trong ban co the: bo the -> chu sach, kieu nen + TO VANG
                        from .style_tags import strip as _sstrip

                        _tph = _sstrip(_tph)
                        _pst["atom_untag"] = _pst.get("atom_untag", 0) + 1
                        if _fl_cur[0] is not None:
                            _flag_add(report, pno, _fl_cur[0], "style")
                    elif _asy is not None:
                        _tph = _asy[0]
                        _a_wruns = _asy[1]
                        _a_runs = _tga[1]
                else:
                    # 1.6.8.2 §10b: bien the o giu cho cua khoi - chu thuong da bi bo offline tu
                    # choi trong phien -> bo offline KHONG chay lai (Google van nhan binh thuong).
                    with _offline_scope(translator, "variant_scope", b["text"]):
                        # 17/12: ban dich doan thuong da luu o pha dich ->
                        # dung lai + gan placeholder, khoi giu goc ca doan
                        # khi xuat cache-only (0 Google them).
                        _tph = _plain_cache_fallback_ph(
                            translator, b["text"], _atom_variant_groups(_at[1]),
                            src, dst, glossary, specialty, report,
                            f"Trang {pno + 1}: {bref}")
                        if _tph is None:
                            _tph = _translate_one(
                                translator, _at[0], src, dst, glossary, specialty, report,
                                f"Trang {pno + 1}: {bref}",
                            )
            except Exception as _e_sw:
                log_event("WARNING", "E-LAY-01", f"FIX-F9d: dich khoi cong thuc noi dong loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
                _tph = None
            if _a_wruns is not None:
                _awr = _atom_tokens(_tph, _at[1], _a_wruns) if _tph else None
                _aw = _awr[0] if _awr else None
                _a_wruns = _awr[1] if _awr else None
                if _aw is not None:
                    report["pmt4"]["atom_ok"] = report["pmt4"].get("atom_ok", 0) + 1
            else:
                _aw = _atom_tokens(_tph, _at[1]) if _tph else None
            if _aw is not None:
                trans = _atoms_plain(_aw, _at[1])
                # so sanh so/lieu tren CUNG cach ghep atom ("mg/m2", "CO2"):
                # b["text"] tach chi so thanh tu rieng ("mg/m 2") -> bao nham
                # "thieu so" (do that digital_c inline_scripts).
                _src_aw = _atom_tokens(_at[0], _at[1])
                _src_plain = _atoms_plain(_src_aw, _at[1]) if _src_aw is not None else b["text"]
                if _same_as_src(_src_plain, trans) and not _WORDISH_RE.search(trans):
                    # FIX-F9 (F8 G1 p2 Bang 3.1: khoi 2 hang "(μ2, L2)5, J" + "ε2, L2" ve lai -> "J"
                    # xuong dong sang hang IgE): ban dich GIONG HET goc, chi ky hieu/chi so (khong tu
                    # >= 4 chu cai) -> KHONG xoa, KHONG ve lai; giu nguyen glyph goc (da dich = giu nguyen).
                    report["translated_blocks"] += 1
                    report["same_kept_blocks"] = report.get("same_kept_blocks", 0) + 1
                    if _same_block_has_word(_src_plain, src) and not _glossary_keeps_source(_src_plain, src, dst, glossary):
                        # FIX-F9 (ROOTCAUSE-2b item 5 / C6): giong het goc NHUNG co tu that
                        # (vd "Titre") -> giu glyph goc nhung TO VANG + canh bao (truoc: im lang).
                        report["warnings"].append(
                            f"Trang {pno + 1}: đoạn giữ nguyên gốc (chưa dịch, có từ thật): {bref} - {_src_plain[:60]}"
                        )
                        if _fl_cur[0] is not None:
                            _flag_add(report, pno, _fl_cur[0], "kept")
                    continue
                for w in check_paragraph(_src_plain, trans, src, dst):
                    report["warnings"].append(f"Trang {pno + 1}: {w} | {bref}")
                to_write.append(
                    {"block": b, "trans": trans, "kind": "block", "formula": True, "idx": i,
                     "atoms": _at[1], "trans_ph": _tph, "atom_wruns": _a_wruns, "style_runs": _a_runs}
                )
                continue
        # A-16: block hon hop prose + cong thuc noi dong: dich prose,
        # giu cong thuc bang placeholder, khoi phuc sau khi dich.
        segs = None if _rot_plain else _formula_segments(b)  # FIX-GREAL B: khoi xoay -> chu thuong
        _st_tags = None
        _st_runs = None
        if segs is not None:
            send_text, formulas = segs
            try:
                _tgf = _pmt4_build_formula(b, send_text) if (_PMT4_ON and not rtl) else None
                if _tgf is not None:  # PREP-8 PMT-4b: the kieu + giu cho cong thuc cung luc
                    _st_runs = _tgf[1]
                    trans, _st_tags = _pmt4_translate(translator, b, _tgf[0], src, dst, glossary, specialty, report,
                                                      f"Trang {pno + 1}: {bref}", pno, _fl_cur[0], plain=send_text)
                else:
                    trans = _plain_cache_fallback_ph(
                        translator, b["text"], [[f] for f in formulas],
                        src, dst, glossary, specialty, report,
                        f"Trang {pno + 1}: {bref}")
                    if trans is None:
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
                # fix45 final S4 (G3 MAJOR-4): khoi giu goc PHAI duoc dem (nhu 2840/2848)
                report["skipped_blocks"] += 1
                _note_skip("loi_dich")
                _note_online_rejected(report, e)
                continue
            if not trans or not trans.strip():
                report["warnings"].append(f"Trang {pno + 1}: đoạn dịch ra trống: {bref}")
                # fix45 final S4: giu goc -> dem cho page_coverage (KHONG vao
                # failure_reasons/skipped: A-11 van tu choi file khi 0 dich, 0 ly do)
                report["empty_translations"] = report.get("empty_translations", 0) + 1
                if _fl_cur[0] is not None:
                    _flag_add(report, pno, _fl_cur[0], "kept")  # FIXEYE F2
                continue
            _rfs = None
            if _st_tags is not None:
                _rfs = _restore_formula_spans(trans, formulas, _st_tags[1])
                if _rfs is None:  # the dat nhung giu cho cong thuc lech -> bo the, khoi phuc kieu 1.6.7 + vang 'style'
                    _st_tags = None
                    report.setdefault("pmt4", {}).setdefault("formula_untag", 0)
                    report["pmt4"]["formula_untag"] += 1
                    if _fl_cur[0] is not None:
                        _flag_add(report, pno, _fl_cur[0], "style")
            if _rfs is not None:
                trans, ok = _rfs[0], True
                _st_tags = (_st_tags[0], _rfs[1])
                report.setdefault("pmt4", {}).setdefault("formula_ok", 0)
                report["pmt4"]["formula_ok"] += 1
            else:
                trans, ok = _restore_formula_placeholders(trans, formulas)
            if not ok:
                report["warnings"].append(
                    f"Trang {pno + 1}: ký tự giữ chỗ công thức hỏng - giữ nguyên đoạn: {bref}"
                )
                _note_skip("placeholder_hong")
                continue
        else:
            try:
                _tagged = _pmt4_build(b) if (_PMT4_ON and not rtl) else None
                if _tagged is not None:
                    trans, _st_tags = _pmt4_translate(translator, b, _tagged, src, dst, glossary, specialty,
                                                      report, f"Trang {pno + 1}: {bref}", pno, _fl_cur[0])
                else:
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
                # fix45 final S4 (G3 MAJOR-4): khoi giu goc PHAI duoc dem (nhu 2840/2848)
                report["skipped_blocks"] += 1
                _note_skip("loi_dich")
                _note_online_rejected(report, e)
                continue
            if not trans or not trans.strip():
                report["warnings"].append(f"Trang {pno + 1}: đoạn dịch ra trống: {bref}")
                # fix45 final S4: giu goc -> dem cho page_coverage (KHONG vao
                # failure_reasons/skipped: A-11 van tu choi file khi 0 dich, 0 ly do)
                report["empty_translations"] = report.get("empty_translations", 0) + 1
                if _fl_cur[0] is not None:
                    _flag_add(report, pno, _fl_cur[0], "kept")  # FIXEYE F2
                continue
        if _same_as_src(b["text"], trans) and (len(str(b["text"]).split()) <= 4 or not _WORDISH_RE.search(trans)):
            # FIXEYE-5 (nhom 8, G4 p2 that: nhan hinh "DD DD DD" / "9 Cyt c" / "UV" ban dich = ban goc
            # -> van xoa + ve lai GOP 1 dong -> o den, mat chu, gop o): ban dich GIONG HET goc -> KHONG
            # xoa, KHONG ve lai: giu NGUYEN chu goc dung vi tri, mau, khoang cach (da dich = giu nguyen).
            report["translated_blocks"] += 1
            report["same_kept_blocks"] = report.get("same_kept_blocks", 0) + 1
            if _same_block_has_word(b["text"], src) and not _glossary_keeps_source(b["text"], src, dst, glossary):
                # FIX-F9 (ROOTCAUSE-2b item 5 / C6): giong het goc NHUNG co tu that (vd "Hen",
                # "Titre") -> giu chu goc nhung TO VANG + canh bao (truoc: im lang, L3954 cu).
                report["warnings"].append(
                    f"Trang {pno + 1}: đoạn giữ nguyên gốc (chưa dịch, có từ thật): {bref} - {str(b['text'])[:60]}"
                )
                if _fl_cur[0] is not None:
                    _flag_add(report, pno, _fl_cur[0], "kept")
            continue
        for w in check_paragraph(b["text"], trans, src, dst):
            report["warnings"].append(f"Trang {pno + 1}: {w} | {bref}")
        if _same_as_src(b["text"], trans) and _fl_cur[0] is not None:
            # FIX-F9b (e/g): doan DAI ban dich giong het goc (chua dich) -> to vang (truoc: chi canh bao)
            _flag_add(report, pno, _fl_cur[0], "kept")
        # "formula": block da tach placeholder cong thuc - duong viet
        # hon hop kieu (A-25) khong ap dung cho no (word-count cua run
        # khong khop voi text da khoi phuc placeholder).
        _tw = {"block": b, "trans": trans, "kind": "block", "formula": segs is not None, "idx": i}
        if _st_tags is not None:
            _tw["style_tags"] = _st_tags  # PMT-4: kieu dat theo the (chi khi the ve du + dung thu tu)
            if segs is not None:
                _tw["style_runs"] = _st_runs  # PREP-8 PMT-4b: runs bo span cong thuc (cung chi so voi the)
        to_write.append(_tw)
    for ci, cell in enumerate(table_cells):
        cref = _block_ref(pno, ci, "cell")
        _fl_set(cell, cref)
        if _dnh_kept(_dnh_bb(cell), cref):
            continue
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
            report["skipped_blocks"] += 1
            _note_skip("loi_dich")
            _note_online_rejected(report, e)
            continue
        if not trans or not trans.strip():
            # fix45 final S4: o giu goc (ban dich trong) -> dem cho page_coverage
            report["empty_translations"] = report.get("empty_translations", 0) + 1
            if _fl_cur[0] is not None:
                _flag_add(report, pno, _fl_cur[0], "kept")  # FIXEYE F2
            continue
        for w in check_paragraph(cell["text"], trans, src, dst):
            report["warnings"].append(f"Trang {pno + 1}: {w} | ô bảng {cref}")
        if _same_as_src(cell["text"], trans) and _fl_cur[0] is not None and _same_block_has_word(cell["text"], src) \
                and not _glossary_keeps_source(cell["text"], src, dst, glossary):
            # FIX-F9b (e/g): o bang ban dich giong het goc co tu that (chua dich) -> to vang
            _flag_add(report, pno, _fl_cur[0], "kept")
        to_write.append({"block": cell, "trans": trans, "kind": "cell", "idx": ci})
    if not to_write:
        return
    # --- Do + preflight (A-04, A-06) truoc khi redact bat cu chu nao ---
    sdoc = fitz.open()
    sdoc.new_page(width=page_w, height=page_h)
    planned = []
    _P2C["planned"] = planned  # PMT-2
    try:
        for item in to_write:
            b = item["block"]
            trans = item["trans"]
            kind = item["kind"]
            bref = _block_ref(pno, item.get("idx", 0), kind)
            _fl_set(b)
            if item.get("atoms"):
                try:
                    _ae = _plan_atoms(item, b, dst, script, m_ctx, pno)
                except Exception as _e_sw:
                    log_event("WARNING", "E-LAY-01", f"FIX-F9d: ve atom cong thuc loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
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
                # fix45 digital_c: chua le phai = le trai goc (toi da 4pt) -
                # truoc day chu dich cham sat duong ke doc ben phai (khe
                # 0.2pt, do that table_page cot 1). Khong hep hon chu goc.
                _pad = min(max(x0 - b["rect"][0], 0.0), 4.0)
                x1 = max(b["text_bbox"][2], x1 - _pad)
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
            else:
                # FIXS-2: ky tu trinh bay font dich khong co (EN SPACE, HYPHEN U+2010...) ->
                # ban tuong duong hien thi y het, de khoi van duoc DICH thay vi giu goc ca khoi.
                trans = _typo_fix(make_font(resolve_font(dst, *_dominant_style(b), _is_serif_block(b))), trans)
            # A-25: block hon hop kieu (dam/nghieng/mau) -> viet theo run.
            # Chi block thuong, khong RTL, khong cong thuc noi dong
            # (placeholder da thay doi word-count cua run). O bang di
            # duong don font (hiem khi hon hop kieu).
            # A-24 buoc 2: block xoay don-font cung di duong mixed (viet
            # xoay) — duong don-font viet ngang vao o doc hep lam vo
            # bo cuc (xem _block_direction).
            _ptf = None
            if kind == "block" and not rtl and item.get("formula") and item.get("style_runs") and item.get("style_tags"):
                try:  # PREP-8 PMT-4b: khoi co cong thuc chi viet theo run khi the dat DUNG tung don vi
                    _ptf = _pmt4_place(item["style_runs"], item["trans"], item["style_tags"], script, cur=trans)
                except Exception as _e_p4f:  # noqa: BLE001 - loi -> cach 1.6.7 (1 font)
                    _silent(report, "pmt4_place_formula", _e_p4f, pno)
                    _ptf = None
            if (
                kind == "block"
                and not rtl
                and (not item.get("formula") or _ptf is not None)
                and (_is_mixed_style(b) or _block_direction(b))
            ):
                runs = _style_runs(b)
                units = _split_units(trans, script)
                alloc = _allocate_units(len(units), [r["units"] for r in runs])
                try:
                    _ps = _place_styles(runs, units, script)  # FIX-F9: kieu dung chu, khong chia ty le
                except Exception:  # noqa: BLE001 - loi -> kieu nen cho ca doan (khong dat nham)
                    _ps = None
                if _ps is not None:
                    runs, alloc = _ps
                if _ptf is not None:
                    runs, alloc = _ptf
                elif item.get("style_tags"):
                    try:  # PMT-4: kieu dat DUNG chu theo the Google tra ve (bo qua _place_styles)
                        _pt = _pmt4_place(_style_runs(b), item["trans"], item["style_tags"], script, cur=trans)
                        if _pt is not None:
                            runs, alloc = _pt
                    except Exception as _e_p4:  # noqa: BLE001 - loi -> giu cach 1.6.7 o tren
                        _silent(report, "pmt4_place", _e_p4, pno)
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
                nxt = _img_limit(_img_rects, b, _next_block_top(blocks, b))  # FIXP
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
                        _one = bool(b.get("list_seg"))
                        _nl_seg = max(1, len([_l for _l in (b.get("spans") or []) if _l]))
                        if _one:
                            # FIXS-4: manh ten muc muc luc (1 dong): _layout_mixed_runs do 1 dong =
                            # co*MIXED_PITCH + 6 > chieu cao bbox -> cho dung 1 dong co goc, va chi
                            # nhan khi ban dich nam tren 1 DONG (khong xuong dong de len muc duoi).
                            # MINORFIX-C A10: muc nhieu dong (ten muc dai xuong dong) -> cho dung SO DONG
                            # GOC o co goc (truoc day chi 1 dong -> muc 2 dong b03_p009 co con 8pt/12pt).
                            _avail = max(_avail, _nl_seg * base_size * MIXED_PITCH + 6)
                        if _mx > x1 + 0.5 or _mb > y1 + 0.5 or _one:
                            _s2, _l2, _h2 = _fit_mixed_runs(
                                runs, alloc, units, run_fonts, _mx - x0, _avail, base_size,
                                script, extra_h=0.0, min_size=size,
                            )
                            if _h2 <= _avail + 0.5 and _s2 > size and (not _one or len(_l2) <= _nl_seg):
                                size, lines, need_h, _xr = _s2, _l2, _h2, _mx
                    except Exception as _e_sil:
                        _silent(None, "_xcol_pair_trans", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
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
                        # fix45 digital_c: de _shrink_entry xep lai o co chung
                        "mix_args": (alloc, units, run_fonts, script, base_size),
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
                if b.get("list_part"):
                    # FIX-F9b (c): o con 1 muc danh sach cao dung 1 buoc dong; need_h cua fit_font_size co
                    # ~8pt du phong ngoai dong -> cho them phan du phong do (chu van nam trong buoc dong goc).
                    budget_h += 8.0
            else:
                nxt = _img_limit(_img_rects, b, _next_block_top(blocks, b))  # FIXP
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
                except Exception as _e_sw:
                    log_event("WARNING", "E-LAY-01", f"FIX-F9d: vua ban dich (arm M) loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
                    _m = None
                if _m is not None:
                    size, rect, _lh, _xr, _crect = _m
                    rc = 0.0
            if rc < 0:
                report["warnings"].append(
                    f"Trang {pno + 1}: bản dịch tràn khỏi khung - giữ nguyên gốc: {bref}"
                )
                _note_skip("o_khong_vua" if kind == "cell" else "khong_vua_khung")
                log_event("WARNING", "E-FIT-01", f"Trang {pno + 1}: khoi giu nguyen ban goc (ban dich khong vua "
                          f"khung): {bref}", {"page": pno + 1})  # FIX-F9: khoi giu goc luon co dong log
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
                    **({"xpage_head": item["xpage_head"]} if item.get("xpage_head") else {}),
                }
            )
    finally:
        try:
            sdoc.close()
        except Exception as _e_sil:
            _silent(None, "_xcol_pair_trans", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
    if not planned:
        return
    # FIXP: chot cuoi trang can biet khoi nao viet vao dau (khung goc + khung viet that)
    report.setdefault("_dnh_plan", {})[pno] = planned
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
                # fix45 digital_c: KHONG tach theo nghieng - doan nghieng ca
                # doan cung co goc phai cung co voi than bai (do that
                # inline_scripts: doan nghieng 9.5pt giua than bai 7.75pt,
                # max/min 1.226). Dam van tach (tieu de dam duoc mo rong).
                _bold, _is_serif_block(_bb),
                bool(_bb.get("running_hf")), _e.get("kind", "block"),
                bool(_bb.get("list_seg")),
                # 1 nhom = 1 kieu tren 1 trang (khong tach theo cot/dai):
                # 2 cot cung kieu phai chung 1 co (real_book: cot trai
                # 9.25 / cot phai 10.0 -> 9.25); o bang thi moi cot la
                # 1 nhom rieng vi co chu goc cua o khac nhau theo cot.
                # fix45 digital_c: o bang (kind=cell) KHONG co khoa "bbox"
                # trong block (chi rect/text_bbox) -> KeyError lam CA pass co
                # chung bi bo qua tren moi trang co bang (do that table_page:
                # consistent_groups=None). Lay mep trai cot tu rect o.
                round(float((_bb.get("rect") or _e.get("bbox") or (0,))[0]) / 5) * 5
                if _e.get("kind") == "cell" else 0,
            )
            _groups.setdefault(_key, []).append(_e)
        _n_consistent = 0
        for _key, _es in _groups.items():
            if len(_es) < 2:
                continue
            _shared = min(_e["size"] for _e in _es)
            # MINORFIX-C A10: muc 1 DONG cua muc luc / index / bang viet tat (list_seg viet nhu
            # dai header) -> MOT co chung cho ca danh sach (truoc day duoi 70% thi moi dong 1 co
            # -> 7.25..9.5pt lon xon). Co chung = co nho nhat da vua (chi nho lai, khong tran).
            # Muc NHIEU dong (ten muc dai xuong dong) giu luat 70% cu: do that b03_p009 - ep
            # chung lam 4 muc 2 dong 12pt nho xuong 8pt theo 1 muc kho (xau hon, khong loi gi).
            if (_shared < 0.70 * _key[0] and not (_key[-2] and _key[3])) or _shared < 1.0:
                continue
            for _e in _es:
                if _shrink_entry(_e, _shared):
                    _n_consistent += 1
        report["consistent_groups"] = len(_groups)
        report["consistent_blocks"] = _n_consistent
    except Exception as _e_cs:
        # fix45 digital_c: khong nuot im lang (loi KeyError o bang tung an
        # suot) - ghi log; tat co chung/xoay thi bo qua binh thuong.
        if not isinstance(_e_cs, ValueError):
            import logging

            logging.getLogger(__name__).warning("co chu chung bi bo qua: %r", _e_cs, exc_info=True)
            report["consistent_error"] = repr(_e_cs)
    # FIXS-6: khung xoa khong duoc cham chu cua khoi GIU GOC ben canh (so mu, o so, nhan
    # truc); khoi khong thu nho khung duoc -> giu goc khoi do (bao ro, khong tinh da dich).
    # 1.6.8.2 (PC 12-08 Roitt tr.79 that: dong cuoi "abolish antibody production to a given antigen stimulus." MAT
    # khoi PDF): khoi A bi tra ve GIU GOC o vong nay, nhung chu goc cua A da duoc tinh la 'se viet lai' khi thu nho
    # khung xoa cua khoi B ben canh -> khung xoa cua B van xoa dong cuoi cua A = MAT CHU. Lap lai den khi on dinh:
    # chu cua khoi vua giu goc tro thanh chu PHAI BAO VE cho cac khoi con lai.
    _unsafe = _protect_neighbor_text_all(page, planned)
    if _unsafe:
        from .warn_i18n import wmsg

        for _e in _unsafe:
            report["skipped_blocks"] += 1
            # FIX-F9: vet vang DUNG khoi bi giu goc (truoc: _fl_cur = khoi xu ly CUOI -> vang nham cho khac,
            # khoi giu goc khong vang) + dong log (truoc: chi co canh bao trong bao cao)
            _fl_cur[0] = tuple(_e["orig_rect"][:4]) if _e.get("orig_rect") else _fl_cur[0]
            _note_skip("khong_vua_khung")
            report["warnings"].append(f"Trang {pno + 1}: " + wmsg(
                "pt_dnh_block", why=wmsg("pt_dnh_why_lost"), ref=_e.get("ref", "?")))
            log_event("WARNING", "E-FIT-01", f"Trang {pno + 1}: khoi giu nguyen ban goc (khung xoa cham chu ben "
                      f"canh): {_e.get('ref', '?')}", {"page": pno + 1})
    # MINORFIX-C A10: vung dau cham dan cua ten muc se viet -> xoa cung ten muc (ve lai sau)
    for entry in planned:
        _L = (entry.get("block") or {}).get("leader")
        if _L:
            entry["redact_rects"] = list(entry["redact_rects"]) + [
                (_L["x0"] - 0.5, _L["y0"] - 1, _L["num_x0"] - 0.3, _L["y1"] + 1)]
    # Chi redact cac block SE VIET THAT (A-04) - giu hinh anh + ke bang.
    # FIXEYE-1 (EYEBALL 01/12: tieu de bang/hop ca benh/nhan hinh CHU TRANG tren thanh MAU
    # -> o xoa TRANG che mat thanh mau, ban dich viet chu trang = vo hinh, 16 cho / 5 trang):
    # nen THAT duoi moi o xoa (anh trang da go het chu) - nen trang -> to trang nhu cu;
    # nen co mau -> KHONG to (chu cu van bi go, giu nguyen thanh mau/anh/shading).
    _bgs = _redact_backgrounds(page, [r for e in planned for r in e["redact_rects"]])
    _rect_fills = []
    for entry in planned:
        for r in entry["redact_rects"]:
            _bg = _bgs.get(tuple(r))
            _fill = (1, 1, 1) if _bg is None or _bg[1] else False
            _rect_fills.append((fitz.Rect(r[0], r[1], r[2], r[3]), _fill))
        _fix_text_contrast(entry, [_bgs.get(tuple(r)) for r in entry["redact_rects"]])
    _redact_apply(page, _rect_fills)
    # FIX-F9c (ROOTCAUSE2 A4, PC G4 p2 Hinh 9.8 that: nhan 2 dong "Cell / membrane" dich 1 dong
    # "Màng tế bào" ve SAT DINH khung -> lech len ~6-10 pt so voi nhan goc): nhan NGAN -> can GIUA THEO CHIEU DOC
    # trong khung nhan goc (chi dich xuong, khong bao gio ra ngoai khung goc, khong doi co chu).
    for entry in planned:
        try:
            _label_vcenter(page, entry, dst, rtl)
        except Exception as _e_vc:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: can giua nhan loi: {type(_e_vc).__name__}: {_e_vc}")
    # Viet ban dich vao dung o cu; neu that bai du da preflight thi
    # viet lai text goc (khong de trang).
    written = []
    _P2C["written"] = written  # PMT-2
    for entry in planned:
        if entry.get("atoms"):
            if _draw_atoms(page, entry):
                report["translated_blocks"] += 1
                written.append(entry)
            else:
                _restore_original_text(page, entry)
                _flag_add(report, pno, entry.get("orig_rect", entry["bbox"]), "kept")  # FIXEYE F2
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
                _flag_add(report, pno, entry.get("orig_rect", entry["bbox"]), "kept")  # FIXEYE F2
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
            _flag_add(report, pno, entry.get("orig_rect", entry["bbox"]), "kept")  # FIXEYE F2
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
    _draw_list_leaders(page, planned, report, pno)  # MINORFIX-C A10


def _stacked_label_geometry(span_lines):
    """FIX-F9d (item 3, user 07:11 'nhom dong nhan theo hinh hoc + font'): cac dong la 1 NHAN XEP CHONG khi
    CUNG co chu (+-12 %), CUNG font (khi biet), CHONG nhau theo x (xep doc, khong phai 2 nhan canh nhau) va
    khoang dong <= 1.6 x co chu (khong phai 2 nhan cach xa). Thieu du lieu hinh hoc -> chi dung so tu (nhu cu)."""
    try:
        info = []
        for ln in span_lines:
            sps = [sp for sp in ln if str(sp.get("text") or "").strip()]
            if not sps:
                continue
            sz = max(float(sp.get("size") or 0) for sp in sps)
            fonts = {str(sp.get("font") or "") for sp in sps}
            bbs = [sp.get("bbox") for sp in sps if sp.get("bbox")]
            r = None
            for bb in bbs:
                r = fitz.Rect(bb) if r is None else r | fitz.Rect(bb)
            info.append((sz, fonts, r))
        if len(info) < 2:
            return False
        szs = [i[0] for i in info if i[0] > 0]
        if szs and max(szs) > 1.12 * min(szs):
            return False
        fs = [i[1] - {""} for i in info]
        if all(fs) and not set.intersection(*fs):
            return False
        rs = [i[2] for i in info]
        if all(r is not None for r in rs):
            sz = max(szs) if szs else 10.0
            for a, b in zip(rs, rs[1:]):
                if min(a.x1, b.x1) - max(a.x0, b.x0) <= 0:
                    return False
                if b.y0 - a.y0 > 1.6 * sz or b.y0 < a.y0:
                    return False
        return True
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"FIX-F9d: kiem hinh hoc nhan xep chong loi (khong im lang): {type(e).__name__}: {e}")
        return False


def _label_vcenter(page, entry, dst, rtl=False):
    """FIX-F9c: khoi NHAN NGAN (<= 6 tu goc, duong viet don font, ngang, khong phai o bang) ma chu dich
    THAP hon khung nhan goc -> dich rect xuong de tam doc chu dich = tam doc khung goc. Do chu dich bang
    viet that tren trang nhap (cung font/co/leading). Tra so pt da dich (0 = khong doi)."""
    if entry.get("atoms") or entry.get("mixed") or entry.get("vertical") or entry.get("kind") != "block":
        return 0.0
    b = entry.get("block") or {}
    if len(str(b.get("text") or "").split()) > 6 or len(str(entry.get("trans") or "").split()) > 8:
        return 0.0
    # FIX-F9d: CHI nhan XEP CHONG (>= 2 dong goc, moi dong <= 3 tu - 'Cell' / 'membrane') ma ban dich ve 1 DONG.
    # Doan van ngan 2 dong binh thuong (test_export_layout B2: cot trai/phai) giu nguyen vi tri tren.
    _sl = b.get("spans")
    if _sl is not None:
        _lines = [" ".join(str(sp.get("text") or "") for sp in ln).split() for ln in _sl]
        _lines = [ln for ln in _lines if ln]
        if len(_lines) < 2 or any(len(ln) > 3 for ln in _lines):
            return 0.0
        if not _stacked_label_geometry(_sl):
            return 0.0
    o = fitz.Rect(entry.get("orig_rect") or entry["bbox"])
    rect = fitz.Rect(entry["rect"])
    if o.height < 1 or rect.width < 1:
        return 0.0
    spec = entry["spec"]
    sdoc = fitz.open()
    try:
        sp = sdoc.new_page(width=page.rect.width, height=page.rect.height)
        rc = sp.insert_textbox(rect, entry["trans"], fontsize=entry["size"], fontname=spec["fontname"],
                               fontfile=spec["fontfile"], align=2 if rtl else 0,
                               lineheight=entry.get("lineheight") or _leading_for(dst, entry["size"]))
        if rc < 0:
            return 0.0
        ws = [fitz.Rect(w[:4]) for w in sp.get_text("words")]
    finally:
        sdoc.close()
    if not ws:
        return 0.0
    t = ws[0]
    for w in ws[1:]:
        t |= w
    if t.height > o.height + 0.5 or t.height > 1.6 * float(entry.get("size") or 10.0):
        return 0.0  # ban dich > 1 dong -> khong phai nhan gop thanh 1 dong
    dy = (o.y0 + o.y1) / 2.0 - (t.y0 + t.y1) / 2.0
    dy = min(dy, o.y1 - t.y1)  # khong bao gio xuong duoi day khung goc
    if dy < 0.75:
        return 0.0
    entry["rect"] = fitz.Rect(rect.x0, rect.y0 + dy, rect.x1, rect.y1 + dy)
    if entry.get("check_rect") is not None:
        cr = fitz.Rect(entry["check_rect"])
        entry["check_rect"] = fitz.Rect(cr.x0, cr.y0 + dy, cr.x1, cr.y1 + dy)
    entry["vcenter_dy"] = round(dy, 2)
    return dy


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


def _redact_backgrounds(page, rects, dpi=60):
    """FIXEYE-1: nen THAT duoi tung o se xoa chu = anh cua trang da go HET chu (giu
    hinh, ve vector, shading). Tra {tuple(rect): ((r,g,b) trung vi 0..1, la_nen_trang)}.
    Loi / o qua nho -> khong co muc (nguoi goi to trang nhu cu)."""
    out = {}
    if not rects:
        return out
    try:
        import numpy as np

        tmp = fitz.open()
        tmp.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
        tp = tmp[0]
        tp.add_redact_annot(tp.rect, fill=False)
        tp.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        pm = tp.get_pixmap(dpi=dpi, alpha=False, annots=False)
        arr = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, pm.n)[:, :, :3]
        mat = tp.rotation_matrix * fitz.Matrix(dpi / 72.0, dpi / 72.0)
        tmp.close()
    except Exception:  # noqa: BLE001 - khong do duoc -> hanh vi cu (to trang)
        return out
    for r in rects:
        try:
            rr = fitz.Rect(r[0], r[1], r[2], r[3]) * mat
            x0, y0 = max(0, int(rr.x0)), max(0, int(rr.y0))
            x1, y1 = min(pm.width, int(round(rr.x1))), min(pm.height, int(round(rr.y1)))
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            px = arr[y0:y1, x0:x1].reshape(-1, 3)
            white = float((px.min(axis=1) >= 240).mean())
            med = tuple(float(v) / 255.0 for v in np.median(px, axis=0))
            out[tuple(r)] = (med, white >= 0.85)
        except Exception:  # noqa: BLE001
            continue
    return out


def _fix_text_contrast(entry, bgs):
    """FIXEYE-1 luoi an toan: chu dich phai doc duoc tren nen THAT (chi khi nen co mau;
    chu trang tren nen trang goc = chu an co y, khong dong vao)."""
    cols = [b[0] for b in bgs if b is not None and not b[1]]
    if not cols:
        return
    bg = tuple(sorted(c[k] for c in cols)[len(cols) // 2] for k in range(3))
    blk = entry.get("block") or {}
    col = blk.get("color", (0, 0, 0))
    if isinstance(col, int):
        col = _color_tuple(col)
    if _wcag_contrast(col, bg) < 2.0:
        blk["color"] = _text_color_for_bg(bg)
    for run in entry.get("runs") or []:
        rc = run.get("color", 0)
        rct = _color_tuple(rc) if isinstance(rc, int) else rc
        if _wcag_contrast(rct, bg) < 2.0:
            nc = _text_color_for_bg(bg)
            run["color"] = (int(nc[0] * 255) << 16) | (int(nc[1] * 255) << 8) | int(nc[2] * 255)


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


def _wcag_lum(c):
    def _lin(v):
        v = float(v)
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (_lin(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _wcag_contrast(a, b):
    la, lb = _wcag_lum(a), _wcag_lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


SCAN_MIN_CONTRAST = 4.5  # WCAG AA chu thuong


def _src_ink_color(img, bbox_px, bg):
    """fix45 final S4 (bia cover_300: chu goc xanh navy, ban dich ve DEN): mau
    MUC THAT cua dong goc. Mat na muc = diem anh khac nen `bg` (khoang cach RGB
    > max(0.18, 0.4 x phan vi 99) - khong phu thuoc chu toi/nen sang hay chu
    sang/nen toi); loi muc = 35% diem khac nen NHAT (bo vien khu rang cua net
    chu pha mau nen); mau = trung vi tung kenh cua loi. KHONG tin (tra None) khi:
    < 12 diem muc, muc > 60% hop (anh/nen hoa van), hoac loi muc loang mau
    (MAD kenh > 0.12 - chu tren anh chup / nhieu mau)."""
    try:
        import numpy as np

        w, h = img.size
        x0, y0, x1, y1 = [int(round(v)) for v in bbox_px]
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            return None
        a = np.asarray(img.crop((x0, y0, x1, y1)).convert("RGB"), dtype=np.float32) / 255.0
        bgv = np.asarray([float(c) for c in bg], dtype=np.float32)
        d = np.sqrt(((a - bgv) ** 2).sum(axis=2))
        thr = max(0.18, 0.4 * float(np.percentile(d, 99)))
        ink = d > thr
        n = int(ink.sum())
        if n < 12 or n > 0.6 * ink.size:
            return None
        dv = d[ink]
        core = a[ink][dv >= np.percentile(dv, 65)]
        if len(core) < 6:
            return None
        med = np.median(core, axis=0)
        mad = np.median(np.abs(core - med), axis=0)
        if float(mad.max()) > 0.12:
            return None
        # Muc TRUNG TINH sat den/trang tuyet doi (lech <= 16/255): ban in la den /
        # chu trang khoet nen; anh scan + khu rang keo net manh ve phia nen
        # (do that test B-11: chu trang 10 px tren navy do ra 241) -> lay dung
        # den/trang. Mau co sac do (navy, do) KHONG bi lam tron.
        if float(med.max() - med.min()) <= 6 / 255:
            if float(med.min()) >= 1 - 16 / 255:
                return (1.0, 1.0, 1.0)
            if float(med.max()) <= 16 / 255:
                return (0.0, 0.0, 0.0)
        return tuple(float(v) for v in med)
    except Exception:  # noqa: BLE001 - khong do duoc -> None (dung den/trang theo nen)
        return None


def _scan_text_color(img, bbox_px, bg, report=None):
    """fix45 final S4: mau chu dich tren trang scan = mau muc goc (_src_ink_color)
    neu do duoc va tuong phan voi nen cuc bo >= 4.5:1 (WCAG); tuong phan thieu
    -> day mau goc ve phia den/trang (giu sac do) toi khi du 4.5:1; khong do
    duoc -> den/trang theo nen nhu cu (_text_color_for_bg). KHONG BAO GIO tra
    mau tuong phan < 4.5:1 neu den/trang dat duoc."""
    fb = _text_color_for_bg(bg)
    col = _src_ink_color(img, bbox_px, bg)

    def _cnt(k):
        if report is not None:
            report[k] = report.get(k, 0) + 1

    if col is None:
        _cnt("ink_color_fallback")
        return fb
    if _wcag_contrast(col, bg) >= SCAN_MIN_CONTRAST:
        _cnt("ink_color_source")
        return col
    for i in range(1, 21):
        t = i / 20.0
        c = tuple(col[k] * (1 - t) + fb[k] * t for k in range(3))
        if _wcag_contrast(c, bg) >= SCAN_MIN_CONTRAST:
            _cnt("ink_color_boosted")
            return c
    _cnt("ink_color_fallback")
    return fb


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


# FIXEYE-5 (nhom 10): ten te bao/phan tu + 1 chu Hy Lap/chi so (Bα, Bγ, Bμ, T_H, MC₁, IFN-γ) - OCR tieng Viet hay
# doc thanh nguyen am co dau ("Bơ"), dau ":" ("MC:") hoac chu thuong ("Tn", "Th") -> danh dau de xem lai.
_CELL_NAME_DOUBT_RE = re.compile(
    r"(?<![\w])(?:(?:B|T|MC|NK|Tc|Ts)[αβγδεμθλ₀-₉¹²³]"
    r"|(?<=bào )(?:B|T)[ơờớợởỡôồốộổỗăằắặẳẵâầấậẩẫ]|(?<=lympho )(?:B|T)[ơờớợởỡôồốộổỗăằắặẳẵâầấậẩẫ]"
    r"|(?:MC|Th?)[:;](?=[\s)]|$)|\(T[nh]\)|T[nh](?=\s+(?:cells?|helper|tế bào|hỗ trợ)))(?!\w)",
    re.UNICODE)


# FIX-F9d (goc re, ROOTCAUSE.md muc 1): Tesseract 'vie'/'eng' KHONG co ky tu Hy Lap -> chu Hy Lap luon bi
# doc thanh chu Latin GIONG HINH voi tin cay CAO. Tap chu Latin giong hinh chu Hy Lap lay tu bang confusables
# Unicode (hinh dang chu, khong phai tu trang thu): A/α B/β E/ε Z H/η I/ι K/κ M/μ N/ν O/ο P/ρ T/τ X/χ Y/γ
# a/α d/δ e/ε i/ι k/κ n/η o/ο,σ p/ρ t/τ u/μ,υ v/ν w/ω x/χ y/γ.
_GREEK_LOOK = frozenset("ABEZHIKMNOPTXYadeiknoptuvwxy")
# Chu cai Latin co trong tieng Viet; chu cai Latin KHAC (œ, æ, ø, ß, ü, ñ, ç...) tren dong tieng Viet = OCR doc nham.
_VI_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzàáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
                        "ùúủũụưừứửữựỳýỷỹỵ")


def _vi_script_anomaly(text):
    """FIX-F9d (goc re muc 1): dong OCR tieng Viet co DI THUONG CHU VIET -> True (chi de TO VANG):
    (a) chu cai khong thuoc bang chu tieng Viet (khong tinh chu Hy Lap/µ that - do la chu dung);
    (b) chu Latin DUNG 1 MINH giong hinh chu Hy Lap, sat dau gach / chu so (_lone_greek_confusable)."""
    try:
        import unicodedata as _ud

        t = _ud.normalize("NFC", str(text or ""))
        for ch in t:
            if ch.isalpha() and ch.lower() not in _VI_LETTERS:
                n = _ud.name(ch, "")
                if n.startswith("GREEK") or ch in "\u00b5":
                    continue
                if n.startswith("LATIN"):
                    return True
        return _lone_greek_confusable(t)
    except Exception:  # noqa: BLE001
        return False


def _lone_greek_confusable(text):
    """FIX-F9c: dong OCR tieng Viet co CHU LATIN DUNG 1 MINH ma OCR hay doc nham tu chu Hy Lap
    (beta->B, gamma->y, alpha->a, nu/upsilon->v, rho->P) dung SAT dau gach '-' hoac mot tu co chu so
    ('-5,', '2s', '2') -> True. Chi dung de TO VANG, khong bao gio thay chu."""
    try:
        toks = str(text or "").split()
    except Exception:  # noqa: BLE001
        return False

    def _core(t):
        return t.strip(".,;:()[]{}")

    def _gl(c):
        return len(c or "") >= 1 and (c or "")[0] in _GREEK_LOOK and bool(re.fullmatch(r"[A-Za-z]\d{0,2}", c or ""))

    def _numdash(t):
        c = t.strip(".,;:()[]{}")
        return c in ("-", "\u2013", "\u2014", "\u2212") or bool(re.search(r"\d", c)) or c[:1] in ("-", "\u2013")

    for i, t in enumerate(toks):
        if not _gl(_core(t)):
            continue
        # chu don (co the kem chi so 'B2', 'y1') sat dau gach / tu co so; hoac sat 1 chu don khac
        # ('B, y') ma chu do sat dau gach / so
        for j in (i - 1, i + 1):
            if not 0 <= j < len(toks):
                continue
            if _numdash(toks[j]) and not _gl(_core(toks[j])):
                return True
            if _gl(_core(toks[j])):
                if any(_numdash(toks[k]) and not _gl(_core(toks[k])) for k in (j - 1, j + 1)
                       if 0 <= k < len(toks) and k != i):
                    return True
    return False


# V168-NEXT-8b Q1 (G5 p2 that, Chi Lens): 'Bγ'/'Bα'/'Bμ' Lens doc thanh 'By'/'Ba'/'Bu' - chu Latin co hinh chu Hy Lap,
# khong co may doc de so -> TO VANG dong (CHI trang nguon tieng Viet: 'By' la tu tieng Anh that). 14 trang scan that
# (pc5 Chi Lens): 5/5 lan 'B'+[ayuß] dung rieng la loi Hy Lap, 0 bao gia; T+c/s/h (Tc, Ts, Th) la ten that -> khong.
_VI_GREEK_B_RE = re.compile(r"(?<![\w])B[ayu\u00df](?=[\s.,;:)]|$)")


def _vi_greek_b(text):
    return bool(_VI_GREEK_B_RE.search(str(text or "")))


def _cell_name_doubt(text):
    import unicodedata

    t = unicodedata.normalize("NFC", str(text or ""))
    return bool(_CELL_NAME_DOUBT_RE.search(t)) or bool(re.search(r"[αβγδεμθλ₀-₉]", t))


def _ocr_lowconf_joinable(block):
    """FIXEYE-5: dong OCR tin cay thap nhung la CHU THAT (>= 2 tu chu cai, >= 60% manh la tu chu) ->
    duoc dich cung doan/o cua no (to vang dam ca dong); rac/ky hieu (khong phai chu) -> khong."""
    try:
        c = float(block.get("conf"))
    except (TypeError, ValueError):
        return False
    if c != c or c < 0:
        return False
    toks = (block.get("text") or "").split()
    wl = [t for t in toks if sum(ch.isalpha() for ch in t) >= max(1, (len(t.strip(".,;:()")) + 1) // 2)]
    return len(wl) >= 2 and len(wl) >= 0.6 * len(toks)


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
        from .layout_hybrid import annotate_blocks, layout_regions, release_figure_labels

        regions = layout_regions(model, img)
        try:  # V168-NEXT-6 (G-10): vung hinh/bang/cong thuc cho kiem muc con sot
            report.setdefault("_lo_regions", {})[pno] = [
                (n_, tuple(bx_)) for n_, bx_, _c in regions if n_ in ("figure", "isolate_formula")]  # bang: KHONG loai (o bang mat = loi that, G2 p7 'O')
        except Exception:  # noqa: BLE001
            pass
        st = annotate_blocks(blocks, regions, float(img.size[0]))
        # fix45 S2: nhan chu that trong hinh (an toan) -> dich; net ve van bao ve
        _rel = release_figure_labels(blocks, img)
        if _rel:
            st["protected"]["figure"] -= _rel
            if st["protected"]["figure"] <= 0:
                del st["protected"]["figure"]
            report["figure_labels_translated"] = report.get("figure_labels_translated", 0) + _rel
    except Exception as e:  # noqa: BLE001
        for b in blocks:
            for k in ("layout_class", "layout_region", "layout_protected", "layout_order", "figure_label"):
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


def _invisible_fs(text, spec, fs, room):
    """FIXP-FIN: co chu lop chu VO HINH vua 'room' pt. Do bang CHINH font PyMuPDF se ghi (trang nhap):
    font CJK dung san (china-s/japan/korea...) make_font do bang font khac (Droid Fallback) hep hon
    ~15% -> chu vo hinh tran ra ngoai trang -> E-OUT-CANVAS -> chot DNH giu goc CA trang (do that:
    ocr_vlm book_ja_blur_heavy_200). Loi do -> giu cach cu (make_font)."""
    w = None
    try:
        _d = fitz.open()
        _p = _d.new_page(width=max(2000.0, room * 4), height=200)
        _p.insert_text(fitz.Point(0, 100), text, fontsize=fs, fontname=spec["fontname"],
                       fontfile=spec["fontfile"], render_mode=3)
        _x1 = [sp["bbox"][2] for bl in _p.get_text("rawdict")["blocks"] for ln in bl.get("lines", [])
               for sp in ln["spans"]]
        _d.close()
        if _x1:
            w = max(_x1)
    except Exception:  # noqa: BLE001
        w = None
    if not w:
        try:
            w = make_font(spec).text_length(text, fontsize=fs)
        except Exception:  # noqa: BLE001
            return fs
    if w > room:
        fs = max(1.0, fs * room / w * 0.98)
    return fs


def _marks_outside(marks, cover, sx, sy):
    """1.6.8.2 A5: net dau (px) ma vung xoa (pt, da cat theo dong ke ben - PREP-8 N20) KHONG phu het."""
    out = []
    for m in marks or ():
        r = fitz.Rect(m[0] * sx, m[1] * sy, m[2] * sx, m[3] * sy)
        if not fitz.Rect(cover).contains(r):
            out.append(m)
    return out


def _erase_marks(page, img, marks, sx, sy, rules, report, cov=None, pno=None):
    """1.6.8.2 A5 (PC laneA d_old2 G2 p3 that: dau 'ế' cua "huyết" con tren chu dich "shock"): dau thanh cua dong da dich
    nam TREN hop OCR (diacritic_marks_above: net nho, KHONG cham hop OCR nao khac) nhung vung xoa bi cat o mep hop dong
    tren (chong doc) -> dau goc con lai. Xoa RIENG tung net dau (inpaint trong o nho quanh net, khong cham dong khac)."""
    if not marks or img is None:
        return
    from .ocr_inpaint import clean_line_patch

    for m in marks:
        x0, y0, x1, y1 = m
        pad = 2.0
        out_px = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        r = fitz.Rect(out_px[0] * sx, out_px[1] * sy, out_px[2] * sx, out_px[3] * sy)
        try:
            p = clean_line_patch(img, m, out_px, protect=rules)
            if p is not None:
                page.insert_image(r, stream=_transparent_unchanged(img, p[0], out_px, rules), overlay=True)
                # moi anh chen vao trang deu phai dem (kiem chung so anh sau xuat - E-IMAGE-COUNT)
                _ipp = report.setdefault("inpainted_by_page", {})
                _ipp[pno] = _ipp.get(pno, 0) + 1
            else:
                bg = _sample_bg_color(img, (x0 - 3, y0 - 3, x1 + 3, y1 + 3))
                page.draw_rect(r, color=bg, fill=bg, overlay=True)
            report["diacritic_marks_erased"] = report.get("diacritic_marks_erased", 0) + 1
            if cov is not None:
                cov.append(fitz.Rect(r))
        except Exception as _e_m:  # noqa: BLE001 - khong xoa duoc -> giu nhu cu (khong bao gio mat chu)
            _silent(report, "_erase_marks", _e_m)


def _clamp_cover_to_neighbours(cover, own_px, others_px, sx, sy, report=None):
    """PREP-8 N20: vung che/vá cua 1 dong scan = khung OCR + le 2 pt. Le nay (o 600-700 dpi ~ 18 px) co the
    lan vao khung chu cua dong ke ben (hang bang sat duoi tieu de cot) -> net chu goc cua dong do bi xoa (dong
    do giu anh goc vi ban dich = goc). Cat LE (khong bao gio cat vao khung chu cua chinh dong) tai mep khung
    dong ke ben: tren/duoi khi 2 khung chong theo chieu ngang; trai/phai khi chong >= 50% chieu cao."""
    ox0, oy0, ox1, oy1 = (float(v) for v in own_px[:4])
    r = fitz.Rect(cover)
    hit = False
    for nb in others_px or ():
        if not nb:
            continue
        nx0, ny0, nx1, ny1 = (float(v) for v in nb[:4])
        if nx1 <= nx0 or ny1 <= ny0:
            continue
        xo = min(ox1, nx1) - max(ox0, nx0)
        yo = min(oy1, ny1) - max(oy0, ny0)
        ncy, ocy, ncx, ocx = (ny0 + ny1) / 2, (oy0 + oy1) / 2, (nx0 + nx1) / 2, (ox0 + ox1) / 2
        if xo > 0 and yo < 0.5 * min(oy1 - oy0, ny1 - ny0):
            if ncy > ocy:  # dong ke DUOI
                lim = max(oy1, ny0) * sy
                if lim < r.y1:
                    r.y1, hit = lim, True
            else:  # dong ke TREN
                lim = min(oy0, ny1) * sy
                if lim > r.y0:
                    r.y0, hit = lim, True
        elif yo >= 0.5 * min(oy1 - oy0, ny1 - ny0) and xo <= 0:
            if ncx > ocx:
                lim = max(ox1, nx0) * sx
                if lim < r.x1:
                    r.x1, hit = lim, True
            else:
                lim = min(ox0, nx1) * sx
                if lim > r.x0:
                    r.x0, hit = lim, True
    if hit and report is not None:
        report["cover_clamped_lines"] = report.get("cover_clamped_lines", 0) + 1
    return r


def _invisible_text(page, b, text, sx, sy):
    """Lop chu VO HINH (render_mode 3) cho dong giu nguyen tren anh."""
    try:
        x0, y0, x1, y1 = b["bbox"]
        cover = fitz.Rect(x0 * sx - 2, y0 * sy - 2, x1 * sx + 2, y1 * sy + 2)
        spec = resolve_font(_script_lang_of_text(text), False)
        fs = max(4.0, min(28.0, cover.height * 0.7))
        fs = _invisible_fs(text, spec, fs, max(1.0, min(cover.x1, page.rect.x1) - cover.x0 - 2))
        page.insert_text(
            fitz.Point(cover.x0 + 2, cover.y1 - max(1.0, cover.height * 0.25)),
            text, fontsize=fs, fontname=spec["fontname"], fontfile=spec["fontfile"], render_mode=3,
        )
    except Exception as _e_sil:  # noqa: BLE001
        _silent(None, "_invisible_text", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang


# ------------------------------------------------------------------ dich trang scan (OCR-overlay)
def _page_is_pure_scan(page):
    """fix45 p3: trang CHI co 1 anh scan phu kin trang (khong lop chu, khong
    xoay) -> GIU NGUYEN anh goc lam nen, khong chen de ban render lai 300 dpi
    (do that interior_200: chen lai anh render lam mo/nhat duong ke 1 px -
    24.6% pixel duong ke qua nguong 128 du khong xoa gi; trang 200 dpi bi
    lay mau lai 2 lan). Cac mieng va da xoa chu van dat len tren nhu cu."""
    try:
        if page.rotation or page.get_text("text").strip():
            return False
        infos = page.get_image_info()
        if len(infos) == 1:
            r = fitz.Rect(infos[0]["bbox"]) & page.rect
            return r.get_area() >= 0.98 * page.rect.get_area()
        # MEM (G10): may scan hay ghep trang tu NHIEU dai anh (strip/tile). Do that
        # bia that cua user (1.pdf: 20 dai JPEG 1871x186, 320 KB): bi coi la "khong
        # thuan scan" -> chen anh render 300 dpi PNG len tren = 6,7 MB/trang (file
        # dich 7,15 MB, x22). Trang CHI gom anh thang truc (khong xoay/nghieng),
        # khong net ve, ghep phu >= 98% trang -> giu nguyen anh goc lam nen nhu 1 anh.
        if len(infos) < 2 or page.get_drawings():
            return False
        W, H, N = page.rect.width, page.rect.height, 64
        cov = [[False] * N for _ in range(N)]
        for info in infos:
            t = info.get("transform") or (1, 0, 0, 1, 0, 0)
            if abs(t[1]) > 1e-6 or abs(t[2]) > 1e-6:
                return False
            r = fitz.Rect(info["bbox"]) & page.rect
            if r.is_empty:
                continue
            for gy in range(int(r.y0 / H * N), min(N, int(r.y1 / H * N + 0.999))):
                for gx in range(int(r.x0 / W * N), min(N, int(r.x1 / W * N + 0.999))):
                    cov[gy][gx] = True
        return sum(map(sum, cov)) >= 0.98 * N * N
    except Exception:  # noqa: BLE001
        return False


def _ink_tail_x1(img, bbox, others):
    """FIXEYE-5 (bo cuc, G2 v3 tr.3 that: hop Tesseract dong "...thở máy, thông" ket thuc TRUOC net cuoi
    cua chu -> phan chu goc ngoai hop KHONG duoc xoa, con mo ben phai chu dich = chong chu). Tra x1 (px)
    noi toi het NET CHU LIEN TIEP ben phai hop (khe < 0.6 chieu cao dong), khong vuot hop OCR khac
    cung hang, toi da 3 lan chieu cao dong. Khong co net -> x1 cu."""
    import numpy as np

    x0, y0, x1, y1 = (float(v) for v in bbox)
    h = max(1.0, y1 - y0)
    W, H = img.size
    lim = min(W - 1, x1 + 3 * h)
    for o in others:
        if not o:
            continue
        if o[0] >= x1 - 1 and min(o[3], y1) - max(o[1], y0) > 0.3 * h:
            lim = min(lim, o[0] - 1)
    if lim <= x1 + 1:
        return x1
    ya, yb = int(y0 + 0.15 * h), int(y1 - 0.15 * h)
    if yb <= ya:
        return x1
    band = np.asarray(img.crop((int(x1), ya, int(lim) + 1, yb)).convert("L"), dtype=np.int16)
    if band.size == 0:
        return x1
    bg = int(np.median(np.asarray(img.crop((int(x0), ya, int(x1), yb)).convert("L"))))
    ink = (band < bg - 60).any(axis=0)
    end, gap = 0, 0
    for i, v in enumerate(ink):
        if v:
            end, gap = i + 1, 0
        else:
            gap += 1
            if gap > 0.6 * h:
                break
    return x1 + end if end > 0 else x1


def overlay_ocr_page(page, img, ocr_blocks, translator, opts, report, pno):
    """Ve ban dich len dung vi tri tung dong OCR cua trang scan.
    img: anh PIL cua trang. ocr_blocks: [{text, bbox (pixel), conf}].

    A-17: (1) dong OCR yeu (conf < 55) thi KHONG che, KHONG dich -
    giu nguyen dong goc; (2) che dong bang mau nen lay mau that xung
    quanh (trung vi vong vien) thay vi hinh chu nhat trang - giu mau
    panel/anh duoi dong dich."""
    from PIL import Image as _PILImage  # noqa
    _flag_reset(report, pno)  # FIXEYE F2

    page_w, page_h = page.rect.width, page.rect.height
    if not _page_is_pure_scan(page):
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        pix = fitz.Pixmap(buf.getvalue())
        page.insert_image(page.rect, pixmap=pix)
    else:
        report["scan_background_native"] = report.get("scan_background_native", 0) + 1
    sx, sy = page_w / img.size[0], page_h / img.size[1]
    src = opts["src_lang"]
    dst = opts["dst_lang"]
    specialty = opts.get("specialty", "general")
    glossary = dict(opts.get("glossary", {}))
    script = script_of_lang(dst)
    rtl = bool(config.LANGS.get(dst, {}).get("rtl"))
    report.setdefault("failure_reasons", Counter())
    # fix45 p3: duong ke bang CA TRANG (khong can mo hinh bo cuc) - giu
    # nguyen pixel goc khi xoa chu moi dong; dong OCR gop ca hang bang
    # (khoang trong rong / duong ke doc) -> tach thanh tung o de dich + dat
    # dung o (do that wintest interior_200/syn_table, app/scan_rules.py).
    _page_rules = None
    if opts.get("ocr_inpaint", True) and ocr_blocks:
        try:
            from .scan_rules import page_rule_mask, split_table_cells

            _page_rules = page_rule_mask(img, ocr_blocks)
            ocr_blocks, _ns, _nu = split_table_cells(img, ocr_blocks, _page_rules, rtl)
            if _ns:
                report["table_rows_split"] = report.get("table_rows_split", 0) + _ns
            if _nu:
                report["table_rows_unsure"] = report.get("table_rows_unsure", 0) + _nu
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): {_nu} hàng bảng không tách chắc chắn được thành từng ô "
                    f"- dịch cả hàng như cũ, nên kiểm tra"
                )
        except Exception:  # noqa: BLE001 - loi -> nhu cu
            import logging

            logging.getLogger(__name__).warning("duong ke / tach o bang loi", exc_info=True)
            _page_rules = None
    # fix45 p3c: kieu chu trang scan (co chan / dam) -> ban dich cung kieu chu
    # voi ban goc (do that interior_200/syn_table: chu goc Times, ban dich
    # DejaVu Sans; tieu de/tieu de cot dam -> viet thuong).
    _style = {"serif": None, "stem": None}
    if opts.get("ocr_match_font_style", True) and ocr_blocks:
        try:
            from .scan_rules import page_font_style

            _style = page_font_style(img)
        except Exception:  # noqa: BLE001
            _style = {"serif": None, "stem": None}
    opts = dict(opts, _page_rules=_page_rules, _scan_serif=bool(_style.get("serif")),
                _scan_stem=_style.get("stem"), _scan_glyph_h=_style.get("glyph_h"))
    if ocr_blocks and all(isinstance(b.get("layout_order"), int) for b in ocr_blocks):
        # Mo hinh bo cuc da cho thu tu doc (cot trai het roi moi cot phai) -
        # lop chu sao chep/tim kiem dung thu tu, tieu de khong gop qua cot.
        blocks = sorted(ocr_blocks, key=lambda b: b["layout_order"])
    else:
        blocks = sorted(ocr_blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    if opts.get("ocr_snap_glyphs", True) and blocks:
        try:
            _ns = _snap_glyph_edges(img, blocks, _page_rules)
            if _ns:
                report["ocr_boxes_snapped"] = report.get("ocr_boxes_snapped", 0) + _ns
        except Exception as e:  # noqa: BLE001 - khong noi duoc -> hop OCR nhu cu
            log_event("WARNING", "E-TR-01", f"Noi hop OCR toi net chu loi: {type(e).__name__}: {e}")
    if opts.get("scan_leftover_ink", True) and blocks:
        try:  # V168-NEXT-6 (G-10): gach dau dong Lens bo -> giu pixel goc
            from .leftover_ink import lead_dashes

            for _i, _r in lead_dashes(img, blocks, _page_rules).items():
                if len(_r) > 4:
                    # V168-NEXT-8b: khoi NHIEU dong - dong 2 nam duoi/trai dau gach -> khong the chua pixel gach ma
                    # van xoa du dong 2. Them '– ' vao DAU chu OCR: Google thay muc liet ke (khong gop voi doan than),
                    # ban dich tu mang dau gach; vung xoa xoa ca gach goc (khong 2 gach, khong mat gach).
                    _t0 = str(blocks[_i].get("text") or "")
                    blocks[_i]["text"] = "\u2013 " + _t0.lstrip()
                    report["lead_dash_text"] = report.get("lead_dash_text", 0) + 1
                    continue
                _bb = [float(v) for v in blocks[_i]["bbox"]]  # bbox co the la TUPLE (PC G2 p2: loi giua vong -> mat 4/5 gach)
                blocks[_i]["bbox"] = _bb
                blocks[_i]["_lead_dash_px"] = _r
                if _r[2] >= float(_bb[0]):
                    _bb[0] = _r[2] + 0.12 * (float(_bb[3]) - float(_bb[1]))
                report["lead_dash_kept"] = report.get("lead_dash_kept", 0) + 1
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-TR-01", f"Do gach dau dong loi: {type(e).__name__}: {e}")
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
        except Exception as _e_sil:
            _silent(None, "overlay_ocr_page", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
    if opts.get("scan_leftover_ink", True):
        _scan_leftover_ink(page, img, blocks, opts, report, pno, sx, sy)
    if opts.get("scan_showthrough", True):
        _scan_showthrough(page, img, report, pno, sx, sy)


def _scan_showthrough(page, img, report, pno, sx, sy):
    """V1682 lan D (G-18 / D10): CHU GOC CON HIEN duoi dong DA DICH chua vang (che/ve khong an) -> TO VANG 'inv' +
    INV-08 + Can soat. So net muc anh goc vs trang da ve cung khung (scan_showthrough). Chi them danh dau."""
    try:
        from .scan_showthrough import showthrough

        def _nz(t):
            return " ".join(str(t or "").split()).casefold()

        # ban dich GIONG HET goc (so, ten, ky hieu) ve lai dung cho -> net trung la DUNG, khong phai lo chu goc
        ents = [e for e in ((report.get("_inv") or {}).get(pno) or ())
                if str(e.get("trans") or "").strip() and _nz(e.get("trans")) != _nz(e.get("src"))]
        if not ents:
            return
        marks = [fitz.Rect(m[0]) if not isinstance(m[0], list) else _rect_union(m[0])
                 for m in ((report.get("_flag_marks") or {}).get(pno) or [])]
        k = min(1.0, 1600.0 / max(1, img.width))
        W, H = max(1, int(img.width * k)), max(1, int(img.height * k))
        pix = page.get_pixmap(matrix=fitz.Matrix(W / page.rect.width, H / page.rect.height), annots=False,
                              colorspace=fitz.csGRAY, alpha=False)
        import numpy as np

        out = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        src = np.asarray(img.convert("L").resize((pix.width, pix.height)))
        fx, fy = pix.width / page.rect.width, pix.height / page.rect.height
        boxes = []
        for i, e in enumerate(ents):
            r = fitz.Rect(e["region"])
            if any((m & r).get_area() >= 0.3 * max(0.01, r.get_area()) for m in marks):
                continue  # da vang
            boxes.append((i, (r.x0 * fx, r.y0 * fy, r.x1 * fx, r.y1 * fy)))
        hits = showthrough(src, out, boxes)
    except Exception as e:  # noqa: BLE001 - chi la kiem tra, khong bao gio lam hong trang
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem chu goc con hien loi: {type(e).__name__}: {e}")
        return
    done = set()
    for i, (x0, y0, x1, y1), p1, p2 in hits:
        r = fitz.Rect(x0 / fx, y0 / fy, x1 / fx, y1 / fy)
        _flag_add(report, pno, tuple(r), "inv")
        if i in done:
            continue
        done.add(i)
        log_event("WARNING", "INV-08", f"Trang {pno + 1}: {ents[i].get('id')}: chu goc con hien duoi ban dich "
                  f"({p1}/{p2})", {"page": pno + 1})
        report.setdefault("inv_violations", []).append({"page": pno + 1, "code": "INV-08", "ref": ents[i].get("id"),
                                                       "msg": "chu goc con hien duoi ban dich"})
    if done:
        report["showthrough_lines"] = report.get("showthrough_lines", 0) + len(done)
        report["inv_pages"] = sorted(set(report.get("inv_pages") or []) | {pno + 1})
        report.setdefault("warnings", []).append(
            f"Trang {pno + 1}: {len(done)} dòng đã dịch nhưng chữ gốc vẫn còn hiện bên dưới (chưa che được) - "
            f"đã tô vàng, cần xem lại")


# 1.6.8.3 (user 21:41, vi du "Lens re-reads of regions already read"): Lens DA doc ca trang; doc lai vung sot = cung
# may doc doc lai (do PC: G5 6 vung 20 s -> 1 chu 'Phát do'; Roitt bia 8 vung 28 s -> 1 chu 'A') - vung sot VAN to
# vang + Can soat nhu cu, chi bo phan chu Lens doc lai trong ghi chu. Bat lai = 1 hang so.
LEFTOVER_LENS_REREAD = False


def _scan_leftover_ink(page, img, blocks, opts, report, pno, sx, sy):
    """V168-NEXT-6 (G-10, gop y AI #2): kiem MUC CON SOT sau khi ve trang scan (khong phu thuoc trinh doc).
    'frag' (manh dau thanh / chan chu cua dong DA xoa nam ngoai vung xoa, vd 'ẩ' tren \"Diagnosis:\") -> xoa not
    bang inpaint nhu dong (khong cham chu dich); 'text' (cum giong chu ma OCR KHONG doc) -> TO VANG 'unread'
    + Can soat + trang chua tinh la dich du. Trang co muc chu ma OCR tra 0 dong -> canh bao rieng."""
    try:
        from .leftover_ink import leftover

        cov = [(r[0] / sx, r[1] / sy, r[2] / sx, r[3] / sy) for r in (report.get("_lo_cov") or {}).get(pno, ())]
        acc = [tuple(float(v) for v in b["bbox"]) for b in blocks if b.get("bbox")]
        acc += [b["_lead_dash_px"] for b in blocks if b.get("_lead_dash_px")]
        acc += [tuple(r) for r in opts.get("_page_num_boxes") or ()]
        for r in _ocr_failed_rects_pt(opts, sx, sy, page.rect.width, page.rect.height, margin=0.0):
            acc.append((r.x0 / sx, r.y0 / sy, r.x1 / sx, r.y1 / sy))
        regs = [tuple(bx) for (nm, bx) in (report.get("_lo_regions") or {}).get(pno, ())]
        regs += [tuple(b["layout_bbox"]) for b in blocks if b.get("layout_protected") and b.get("layout_bbox")]
        found = leftover(img, cov, acc, opts.get("_page_rules"), regs)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem muc con sot loi: {type(e).__name__}: {e}")
        return
    drawn = [fitz.Rect(r) for r in (report.get("_lo_drawn") or {}).get(pno, ())]
    nfr = ntx = nrr = 0
    try:
        from .ocr_lens import REREAD_MAX_PER_PAGE as _REREAD_MAX
    except Exception:  # noqa: BLE001
        _REREAD_MAX = 0
    for o in found:
        x0, y0, x1, y1 = o["bbox"]
        rpt = fitz.Rect(x0 * sx, y0 * sy, x1 * sx, y1 * sy)
        if o["kind"] == "frag":
            if any(not (fitz.Rect(d) & rpt).is_empty for d in drawn):
                continue  # khong bao gio xoa de len chu dich
            try:
                from .ocr_inpaint import clean_line_patch

                _p = clean_line_patch(img, (x0, y0, x1, y1), (x0 - 2, y0 - 2, x1 + 2, y1 + 2),
                                      protect=opts.get("_page_rules"))
                _ro = fitz.Rect((x0 - 2) * sx, (y0 - 2) * sy, (x1 + 2) * sx, (y1 + 2) * sy)
                if _p is not None:
                    page.insert_image(_ro, stream=_p[0], overlay=True)
                    _ipp = report.setdefault("inpainted_by_page", {})
                    _ipp[pno] = _ipp.get(pno, 0) + 1
                else:
                    _bg = _sample_bg_color(img, (x0 - 3, y0 - 3, x1 + 3, y1 + 3))
                    page.draw_rect(_ro, color=_bg, fill=_bg, overlay=True)
                nfr += 1
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: xoa manh net loi: {type(e).__name__}: {e}")
        else:
            # L-A (V168-NEXT-8b): Lens doc lai RIENG vung sot (cat + le) - doc duoc thi ghi chu Lens doc vao ghi chu,
            # van GIU net chu goc + TO VANG (khong doan, khong doi trang); khong doc duoc -> 'khong doc duoc' nhu cu.
            _rr = None
            if LEFTOVER_LENS_REREAD and nrr < _REREAD_MAX:
                try:
                    from .ocr_lens import reread_region

                    nrr += 1
                    # 1.6.8.3 (do PC roitt p1: 40 lan Lens doc lai = 140 s, cung 8 vung x 5 lan dung lai): cung anh + cung
                    # vung -> Lens tra cung chu -> hoi 1 LAN / vung / trang, cac lan dung lai dung lai ket qua.
                    _rrc = report.setdefault("_reread_cache", {})
                    _rk = f"{pno}:{id(img)}:{round(x0)},{round(y0)},{round(x1)},{round(y1)}"
                    if _rk in _rrc:
                        _rr = _rrc[_rk]
                    else:
                        _rr = _rrc[_rk] = reread_region(img, (x0, y0, x1, y1), opts.get("src_lang") or "auto", opts)
                except Exception:  # noqa: BLE001
                    _rr = None
            _rb = (rpt.x0 - 1, rpt.y0 - 1, rpt.x1 + 1, rpt.y1 + 1)
            if _rr:
                _flag_add(report, pno, _rb, "unread_lens", detail=_rr)
            else:
                _flag_add(report, pno, _rb, "unread")
            _lo = {"page": pno + 1, "bbox_pt": [round(v, 1) for v in rpt]}
            if _rr:
                _lo["lens_reread"] = _rr
            if _lo not in report.setdefault("leftover_ink", []):  # 1.6.8.3: dung lai trang khong nhan doi danh sach
                report["leftover_ink"].append(_lo)
            ntx += 1
    if nfr:
        report["leftover_frag_cleaned"] = report.get("leftover_frag_cleaned", 0) + nfr
    if ntx:
        _pc = report.setdefault("page_coverage", {}).setdefault(pno + 1, {})
        _pc["unread_regions"] = ntx
        _pc["complete"] = False
        if pno + 1 not in report.setdefault("pages_not_full", []):
            report["pages_not_full"].append(pno + 1)
        _nb = sum(1 for b in blocks if (b.get("text") or "").strip())
        report["warnings"].append(
            f"Trang {pno + 1} (scan): {ntx} vùng có chữ/nét mực mà OCR không đọc được (chưa dịch, đã tô vàng)"
            + (" - OCR trả về 0 dòng cho trang có chữ" if _nb == 0 else "")
            + " - đối chiếu bản gốc"
        )


def _is_caps_title(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and all(c.isupper() for c in letters)


_TITLE_DANGLE_RE = re.compile(r"(?:^|\s)(OF|AND|THE|FOR|IN|TO|ON|WITH|AT|BY|FROM|INTO|A|AN|&)$")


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
            and not b.get("figure_label")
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
            # fix45 S2b (bia that cover_300: "ESSENTIALS OF" (co 15 pt) /
            # "CLINICAL" / "IMMUNOLOGY" (19 pt) -> 2 nhom -> "ESSENTIALS OF" dich
            # 1 minh = "CẦN THIẾT CỦA" (cut nghia)): dong tren KET THUC bang tu
            # noi (OF/AND/THE/FOR...) thi cum tieu de CHUA HET -> gop qua dong
            # co chu khac (<= 2x); moi co chu van giu co rieng khi ve.
            _dangle = bool(_TITLE_DANGLE_RE.search((p.get("text") or "").strip()))
            if (
                (0.9 <= h / ph <= 1.11  # cung co chu = cung kieu tieu de
                 or (_dangle and 0.5 <= h / ph <= 2.0))
                and -0.1 * ph <= gap <= 1.6 * max(ph, h)
                and min(px1, x1) - max(px0, x0) > 0.5 * min(px1 - px0, x1 - x0)
                and not re.search(r"[.!?:;]$", (p.get("text") or "").strip())
            ):
                if not (0.9 <= h / ph <= 1.11) and _title_template_vi(
                        " ".join((blocks[j].get("text") or "").strip() for j in cur)):
                    # cum tren (cung co) da la 1 TEN SACH tron ven theo mau
                    # ("X AND Y'S ESSENTIALS OF") -> giu cum rieng, khong gop.
                    if len(cur) >= 2:
                        groups.append(cur)
                    cur = [i]
                    continue
                if not (0.9 <= h / ph <= 1.11) and len(cur) > 1:
                    # gop qua co chu khac: CHI dong co tu noi di cung cum moi; cac
                    # dong truoc (cung co voi dong tu noi) la cum rieng. Do that
                    # (VinAI, probe/title_tr.log): ca 4 dong -> "CHAPMAN VÀ HOLLIS
                    # CỦA YẾU / TỐ CẦN THIẾT..." (cat doi tu "YẾU TỐ"); 3 dong ->
                    # "YẾU TỐ CẦN THIẾT / CỦA MIỄN DỊCH / HỌC LÂM SÀNG".
                    if len(cur) - 1 >= 2:
                        groups.append(cur[:-1])
                    cur = cur[-1:]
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


_VI_TITLE_COMPOUNDS_EXTRA = (
    "miễn dịch học", "lâm sàng", "huyết học", "sinh lý học", "giải phẫu học", "dược lý học", "bệnh học",
    "vi sinh học", "di truyền học", "nội khoa", "ngoại khoa", "nhi khoa", "sản khoa", "y học", "y khoa",
    "cốt yếu", "cơ bản", "nguyên lý", "điều trị", "chẩn đoán", "ấn bản", "tái bản", "xuất bản", "giáo trình",
    "những điều cốt yếu", "điều cốt yếu", "thực hành", "hướng dẫn", "cẩm nang", "miễn dịch", "tim mạch", "thần kinh", "hô hấp", "tiêu hóa", "tiêu hoá",
)
_VI_COMPOUNDS = None


def _vi_compounds():
    """Cum tu ghep tieng Viet 2-4 am tiet (tu dien y khoa + bang thuat ngu cong offline
    + danh sach tieu de) - KHONG duoc ngat dong o giua (G3 m-10)."""
    global _VI_COMPOUNDS
    if _VI_COMPOUNDS is None:
        forms = set(_VI_TITLE_COMPOUNDS_EXTRA)
        try:
            from .medical import MEDICAL_GLOSSARY
            from .offline_quality import CJK_VI_TERMS, EN_VI_TERMS

            forms.update(v for v in MEDICAL_GLOSSARY.values() if v)
            for _c, f, _r in CJK_VI_TERMS:
                forms.update(f.get("vi", []))
            for _c, _rx, vi, _w in EN_VI_TERMS:
                forms.update(vi)
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "_vi_compounds", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        _VI_COMPOUNDS = sorted(
            {" ".join(f.lower().split()) for f in forms if 2 <= len(f.split()) <= 4},
            key=lambda f: -len(f.split()),
        )
    return _VI_COMPOUNDS


def split_by_weights_vi(text, weights):
    """fix45 final S4 (G3 m-10, bia that: "CLINICAL / IMMUNOLOGY" -> "MIỄN DỊCH / HỌC LÂM
    SÀNG"): nhu split_by_weights nhung tu ghep tieng Viet ("miễn dịch học", "lâm sàng")
    la 1 don vi khong ngat (noi bang U+E000 - str.split() KHONG tach, khac NBSP). Gop lam it don vi hon so dong -> chia theo tu nhu cu."""
    words = text.split()
    low = [w.lower() for w in words]
    comps = _vi_compounds()
    units, i = [], 0
    while i < len(words):
        for c in comps:
            k = len(c.split())
            if i + k <= len(words) and " ".join(low[i:i + k]) == c:
                units.append("\ue000".join(words[i:i + k]))
                i += k
                break
        else:
            units.append(words[i])
            i += 1
    if len(units) >= len(weights) and len(units) != len(words):
        parts = split_by_weights(" ".join(units), weights)
        if parts:
            return [p.replace("\ue000", " ") for p in parts]
    return split_by_weights(text, weights)


def _title_template_vi(text, src=None, dst="vi"):
    """Mau ten sach bia (medical.book_title_eponym_vi: "X AND Y'S ESSENTIALS OF"
    -> "X VÀ Y – NHỮNG ĐIỀU CỐT YẾU VỀ") cho en -> vi; None neu khong khop/loi."""
    if not str(dst or "").lower().startswith("vi") or str(src or "en").lower()[:2] not in ("en", "au", ""):
        return None
    try:
        from .medical import book_title_eponym_vi

        return book_title_eponym_vi(text)
    except Exception:  # noqa: BLE001
        return None


def _translate_title_groups(blocks, translator, src, dst, glossary, specialty, report, pno):
    """Dich ca cum tung tieu de nhieu dong roi chia lai vao dung cac dong goc.
    Loi / khong chia duoc -> {} cho nhom do (dich tung dong nhu cu)."""
    pre = {}
    for g in ocr_title_groups(blocks):
        texts = [(blocks[i].get("text") or "").strip() for i in g]
        joined = " ".join(texts)
        try:
            tr = _title_template_vi(joined, src, dst)
            if tr:
                # fix45 S2b (bia cover_300: "CHAPMAN AND HOLLIS'S" / "ESSENTIALS OF"
                # tren 2 dong OCR -> mau ten sach p3c chi khop khi CA cum o 1 dong
                # (1.pdf) -> may dich "CHAPMAN VÀ HOLLIS CẦN THIẾT CỦA"): ap mau
                # ten sach cho CA CUM nhieu dong -> giong het bia that 1.pdf.
                report["cover_title_template"] = report.get("cover_title_template", 0) + 1
            else:
                tr = _translate_one(
                    translator, joined, src, dst, glossary, specialty, report,
                    f"Trang {pno + 1}: {_block_ref(pno, g[0], 'scan')}",
                )
        except Exception as e:  # noqa: BLE001
            # fix45 p3b: nhu doan van - khong dich manh tung dong cua tieu de
            _code = classify_exception(e)[0]
            log_event("INFO", _code, f"Dich ca cum tieu de loi - giu ca cum goc: {e}")
            for i in g:
                blocks[i]["_group_failed"] = _code
                # GATEFIX (PC gate G2): giu loi goc -> dong cua cum van mang dau
                # online_rejected (Google DA tra loi, bi kiem tra loai) -> khong cho nang cap
                blocks[i]["_group_online_rejected"] = _group_rejected(e)
            if report is not None:
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): tiêu đề {_block_ref(pno, g[0], 'scan')} ({len(g)} dòng) dịch không đạt "
                    f"({_code}) - giữ NGUYÊN tiêu đề gốc, CHƯA DỊCH"
                )
            continue
        if not tr or not tr.strip():
            continue
        if _is_caps_title(joined):
            tr = tr.upper()
        if str(dst or "").lower().startswith("vi"):
            parts = split_by_weights_vi(tr.strip(), [len(t) for t in texts])
        else:
            parts = split_by_weights(tr.strip(), [len(t) for t in texts])
        if not parts:
            continue
        for i, part in zip(g, parts):
            pre[i] = part
        report["title_groups"] = report.get("title_groups", 0) + 1
    return pre


_NO_SPACE_DST = ("zh", "zt", "ja", "th", "lo", "km", "my")


def _rule_between(rules, a, b):
    """Co duong ke ngang (mat na app/scan_rules) nam giua 2 dong a (tren),
    b (duoi) trong phan chong nhau theo chieu ngang -> la 2 hang bang."""
    if rules is None:
        return False
    try:
        x0 = int(max(a[0], b[0]))
        x1 = int(min(a[2], b[2]))
        y0 = int(a[1] + 0.5 * (a[3] - a[1]))
        y1 = int(b[1] + 0.5 * (b[3] - b[1]))
        if x1 - x0 < 4 or y1 <= y0:
            return False
        band = rules[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
        if band.size == 0:
            return False
        cols = (band > 0).any(axis=0)
        return float(cols.mean()) >= 0.5
    except Exception:  # noqa: BLE001
        return True  # khong chac -> coi nhu co ke (khong gop)


def _cell_span(rules, bbox):
    """FIXEYE F3: o bang chua dong OCR = (x duong ke DOC gan nhat ben trai, ben phai) cat
    qua giua dong (>= 80% chieu cao dai giua dong). Khong co du 2 ke -> None."""
    import numpy as np

    if rules is None:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox)
        h = max(2.0, y1 - y0)
        a, b = int(y0 + 0.2 * h), int(y1 - 0.2 * h)
        if b - a < 2:
            return None
        band = rules[max(0, a):max(0, b), :]
        if band.size == 0:
            return None
        cols = np.where((band > 0).mean(axis=0) >= 0.8)[0]
        if cols.size == 0:
            return None
        left = cols[cols <= x0 + 2]
        right = cols[cols >= x1 - 2]
        if left.size == 0 or right.size == 0:
            return None
        return float(left.max()), float(right.min())
    except Exception:  # noqa: BLE001
        return None


OCR_MARK_HARD_CONF = 25.0  # FIXEYE-3: duoi muc nay Tesseract that su khong doc ra -> luon danh dau


def _ocr_word_doubt(w, text, conf):
    """FIXEYE-3 (G: G2 v2 that 84 % dong bi gach song -> co vo dung): tu chu (khong so) trong danh
    sach vang co THAT SU dang ngo tren file khong? Do that trang 9: 57/69 tu vang co conf < 60, phan
    lon = 40 (2 lan doc OCR khong khop, CROSSCHECK_FLAG_CONF) nhung tu doc ra la TU TIENG VIET CO THAT
    ("chống", "tiểu", "huyết"). Giu danh dau khi: conf <= 0 / < 25 (khong doc duoc), tu da bi SUA hay
    gan co (tone_*, flag_*, case_fix, ink_gap), hoac tu doc ra KHONG co trong tu dien tieng Viet
    (vi_lexicon.VI_WORDS: "gôm" (gồm), "Nưế", rac ky hieu) -> loi OCR that van bi danh dau.
    FIX-F9 (ROOTCAUSE-2b item 1 / C3): NGOAI LE tren KHONG ap dung cho tu cac cach doc BAT DONG
    nhau (vote/kiem cheo doi chu: de->de, lan->lan, Hen...): tu do LUON vang o muc tu, BAT KE
    tu doc ra co that trong tu dien (truoc day: de, he, Hen... thoat vang - chi 0-2% dien tich
    vang trong file v4 - duong ro ri vang chinh). "crosscheck" la tuple cac ban doc hoac True."""
    core = re.sub(r"^[\W_]+|[\W_]+$", "", text).lower()
    if not core:
        return False  # chi dau cau / gach dau dong ("-_", "—_"): khong co chu de doc sai
    if conf <= 0 or conf < OCR_MARK_HARD_CONF:
        return True
    if any(str(k).startswith(("tone_", "flag_")) or k in ("case_fix", "ink_gap", "fixed") for k in w):
        return True
    # FIX-F9 (ROOTCAUSE-2b item 1): cac cach doc khong thong nhat ve tu nay -> vang.
    # vote_words: phan tu CUOI cua tuple = ban doc chinh; crosscheck_words / fix_merged_words:
    # phan tu DAU = ban doc chinh. Quy tac chung: tap cac ban doc khac nhau co > 1 phan tu,
    # hoac chi 1 phan tu nhung khac chinh tu nay (vd "(canh cho bi sot)" - tu lay lai tu cho
    # bi sot) -> bat dong that su -> vang. Truong hop duy nhat KHONG vang: tuple chi lap
    # lai dung tu nay (vd (t, t) cua flag_tone_alternatives - tu do da co co tone_ rieng).
    # Ca truong hop GIU ban doc chinh (cac view bat dong nhung vote giu ban goc) cung vang:
    # bat dong = nghi ngo, theo luat user "co sao dung do / khong duoc thi boi vang".
    cc = w.get("crosscheck")
    if cc:
        try:
            if cc is True:
                return True
            vals = {str(x) for x in cc if x}
            if len(vals) > 1 or vals != {str(text)}:
                return True
        except TypeError:  # noqa: BLE001 - crosscheck khong lap duoc -> vang cho an toan
            return True
    try:
        from .vi_lexicon import VI_WORDS
    except Exception:  # noqa: BLE001
        return True
    parts = [x for x in re.split(r"[-–/]", core) if x]
    return not parts or not all(x in VI_WORDS for x in parts)


_TERM_BASE = None


def _term_confusable(words, k):
    """FIXEYE-3: tu thu k cung tu ben canh, sau khi BO DAU THANH, trung 1 thuat ngu tieng Viet trong
    tu dien y khoa (vi_protect.VI_EN_MEDICAL / VI_EN_HEADINGS) nhung CHINH XAC thi khong -> OCR co the
    doc sai dau ("Chồng A" thay "chống A")."""
    global _TERM_BASE
    try:
        from .vi_syllable import _strip_tone

        if _TERM_BASE is None:
            from .vi_protect import VI_EN_HEADINGS, VI_EN_MEDICAL

            base = {}
            for t in list(VI_EN_MEDICAL) + list(VI_EN_HEADINGS):
                ws = t.lower().split()
                for a, b in zip(ws, ws[1:]):
                    base.setdefault((_strip_tone(a)[0], _strip_tone(b)[0]), set()).add((a, b))
            _TERM_BASE = base

        def _c(i):
            return re.sub(r"^[^\w]+|[^\w]+$", "", str(words[i].get("text") or "")).lower()

        me = _c(k)
        for a, b in ((k - 1, k), (k, k + 1)):
            if a < 0 or b >= len(words):
                continue
            pa, pb = _c(a), _c(b)
            hit = _TERM_BASE.get((_strip_tone(pa)[0], _strip_tone(pb)[0]))
            if hit and (pa, pb) not in hit and me:
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def ocr_row_anchored(blocks, exclude=()):
    """FIXEYE-3 (G2 v2 that, Google that): dong chu co 1 o SO (chi so: so trang muc luc "17",
    so lieu bang "410.000") NAM CUNG HANG, tach rieng ben trai/phai = dong THEO HANG (muc luc,
    cot ten / cot mo ta cua bang so lieu). Gop cac dong nay thanh doan / o roi rai lai -> muc lech
    hang voi so cua no ("2 Infectious meningitis. Chickenpox" nam canh so 17, "Clq Clr C1s C2" chung
    1 o lech hang so lieu) - KHONG co co. Tra tap chi so dong phai dich TUNG DONG (giu dung hang)."""
    ex = set(exclude)
    nums = []
    for j, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if t and b.get("bbox") and is_number_only(t):
            nums.append(tuple(float(v) for v in b["bbox"][:4]))
    if len(nums) < 3:
        return set()
    out = set()
    for i, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if i in ex or not t or not b.get("bbox") or is_number_only(t) or b.get("layout_protected"):
            continue
        x0, y0, x1, y1 = (float(v) for v in b["bbox"][:4])
        h = max(1.0, y1 - y0)
        for nx0, ny0, nx1, ny1 in nums:
            nh = max(1.0, ny1 - ny0)
            if not (0.5 <= nh / h <= 2.0):
                continue
            ov = min(y1, ny1) - max(y0, ny0)
            if ov < 0.6 * min(h, nh):
                continue
            if nx0 >= x1 + 0.5 * h or nx1 <= x0 - 0.5 * h:  # so tach rieng (khong phai so trong dong)
                out.add(i)
                break
    # chi la cau truc HANG khi >= 3 dong co so cung hang (muc luc / bang) - 1-2 dong le: nhu cu
    return out if len(out) >= 3 else set()


def ocr_row_table(blocks, exclude=(), rules=None):
    """FIXEYE-4 (ROOTCAUSE RC10: bang KHONG co cot so - VI.2 cot "Tên gọi", bang ABO tr.7 - van bi gop vao
    doan van roi rai lai -> lech hang / gop o). Dong OCR NGAN (<= 35 % be ngang vung chu) co it nhat 1 dong
    khac CUNG HANG cach mot khoang trong lon (>= 2 lan chieu cao dong) = o bang; >= 3 hang nhu vay -> cac dong
    do dich TUNG DONG (giu dung hang, o ngan van to vang 'lone' nhu cu). Dong nam trong o co ke doc (FIXEYE F3
    gop ca o) va 2 cot van xuoi (dong dai) KHONG thuoc luat nay."""
    ex = set(exclude)
    box = []
    for i, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if not t or not b.get("bbox") or b.get("layout_protected"):
            continue
        box.append((i, tuple(float(v) for v in b["bbox"][:4])))
    if len(box) < 6:
        return set()
    X0 = min(bb[0] for _i, bb in box)
    X1 = max(bb[2] for _i, bb in box)
    W = max(1.0, X1 - X0)
    short = [(i, bb) for i, bb in box if (bb[2] - bb[0]) <= 0.35 * W and i not in ex
             and not is_number_only((blocks[i].get("text") or "").strip())]
    cand, rows = set(), []
    for i, (x0, y0, x1, y1) in short:
        h = max(1.0, y1 - y0)
        mates = []
        for j, (a0, b0, a1, b1) in box:
            if j == i:
                continue
            hh = max(1.0, b1 - b0)
            if not (0.4 <= hh / h <= 2.5):
                continue
            if min(y1, b1) - max(y0, b0) < 0.5 * min(h, hh):
                continue
            gap = a0 - x1 if a0 >= x1 else x0 - a1
            if gap >= 2.0 * h:
                mates.append(j)
        if mates:
            cand.add(i)
            rows.append(round((y0 + y1) / 2 / h))
    if rules is not None:
        try:
            cand = {i for i in cand if _cell_span(rules, blocks[i]["bbox"]) is None}
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "ocr_row_table", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    if len(set(rows)) < 3 or len(cand) < 4:
        return set()
    # vung bang = khoang doc cua cac o tim duoc; moi dong NGAN khac nam trong vung (ke ca o chi co so,
    # o ten "C7", "A/O") cung dich tung dong -> khong bi gop vao doan.
    ya = min(blocks[i]["bbox"][1] for i in cand)
    yb = max(blocks[i]["bbox"][3] for i in cand)
    for i, (x0, y0, x1, y1) in box:
        if i in ex or i in cand or (x1 - x0) > 0.35 * W:
            continue
        if ya - 2 <= (y0 + y1) / 2 <= yb + 2:
            cand.add(i)
    # o da duoc OCR noi bang " | " (bang co ke) -> de nhanh o-ke xu ly, khong dung luat nay
    if any(" | " in (blocks[i].get("text") or "") for i in cand):
        return set()
    return cand


def _cell_value_line(b):
    """FIX-F9b (a): dong o bang chi la GIA TRI (so, khoang so, so + don vi) -> 1 o rieng."""
    t = (b.get("text") or "").strip()
    if not t:
        return False
    try:
        return bool(re.search(r"\d", t) and is_number_only(t))  # don vi tran ('mg/kg/ngày.') = dong cuoi o; 'so + don vi' ('6-12 giờ/lần.') co the la dong cuoi cua o -> khong tinh
    except Exception:  # noqa: BLE001
        return False


def _cell_row_partners(blocks, i):
    """FIX-F9b (a): khoi CUNG HANG voi dong i o cot khac (khong chong theo x, chong theo y >= 50 %)."""
    x0, y0, x1, y1 = blocks[i]["bbox"][:4]
    h = max(1.0, y1 - y0)
    out = []
    for k, o in enumerate(blocks):
        if k == i or not o.get("bbox") or not (o.get("text") or "").strip():
            continue
        a0, b0, a1, b1 = o["bbox"][:4]
        if a1 > x0 and a0 < x1:
            continue  # cung cot
        if min(y1, b1) - max(y0, b0) >= 0.5 * min(h, max(1.0, b1 - b0)):
            out.append(k)
    return out


def _loose_value_partners(blocks, k, frac=0.15):
    """FIX-F9b (a): cac dong GIA TRI (so / '(chưa rõ)') o cot khac (khong chong x) chong y >= frac chieu cao."""
    x0, y0, x1, y1 = [float(v) for v in blocks[k]["bbox"][:4]]
    out = set()
    for q, b in enumerate(blocks):
        if q == k or not _cell_value_line(b):
            continue
        a0, b0, a1, b1 = [float(v) for v in b["bbox"][:4]]
        if a0 < x1 and a1 > x0:
            continue
        ov = min(y1, b1) - max(y0, b0)
        if ov >= frac * max(1.0, min(y1 - y0, b1 - b0)):
            out.add(q)
    return out


def _value_columns(blocks, min_cells=3):
    """FIX-F9d (ROOTCAUSE item 2, user 07:11: bang phai duoc hieu theo CAU TRUC, khong va tung trang): mo hinh
    COT cua bang scan dung toa do x cua cac o GIA TRI (so / khoang so / '(chưa rõ)'). Cac o gia tri chong nhau
    theo x (>= 50 % be ngang o hep hon) = 1 cot; chi la cot that khi co >= min_cells o. Tra list tap chi so."""
    vals = [q for q, b in enumerate(blocks) if b.get("bbox") and _cell_value_line(b)]
    cols = []
    for q in sorted(vals, key=lambda q: float(blocks[q]["bbox"][0])):
        a0, _b0, a1, _b1 = [float(v) for v in blocks[q]["bbox"][:4]]
        for col in cols:
            c0, c1 = col["x"]
            if min(a1, c1) - max(a0, c0) >= 0.5 * max(1.0, min(a1 - a0, c1 - c0)):
                col["m"].add(q)
                col["x"] = (min(c0, a0), max(c1, a1))
                break
        else:
            cols.append({"x": (a0, a1), "m": {q}})
    return [c["m"] for c in cols if len(c["m"]) >= min_cells]


def _value_row_owners(blocks, idx, vcols):
    """FIX-F9d: voi chuoi dong idx (1 cot ten), moi o gia tri cua cac cot gia tri (khac cot, cung khoang y cua
    chuoi) thuoc ve DONG chong y nhieu nhat voi no. Tra {dong: tap o gia tri no so huu}."""
    own = {}
    if not vcols or not idx:
        return own
    xs0 = min(float(blocks[k]["bbox"][0]) for k in idx)
    xs1 = max(float(blocks[k]["bbox"][2]) for k in idx)
    for col in vcols:
        for q in col:
            a0, b0, a1, b1 = [float(v) for v in blocks[q]["bbox"][:4]]
            if a0 < xs1 and a1 > xs0:
                continue  # cung cot voi chuoi -> khong phai o cua cot ben
            best, bo = None, 0.0
            for k in idx:
                y0, y1 = float(blocks[k]["bbox"][1]), float(blocks[k]["bbox"][3])
                ov = min(y1, b1) - max(y0, b0)
                if ov > bo:
                    best, bo = k, ov
            if best is not None:
                own.setdefault(best, set()).add(q)
    return own


def _touching(blocks, k, qs):
    """FIX-F9d: cac o gia tri trong qs cham (chong y > 0) dong k - o canh giua 2 dong cua 1 o -> khong cat."""
    y0, y1 = float(blocks[k]["bbox"][1]), float(blocks[k]["bbox"][3])
    return {q for q in qs if min(y1, float(blocks[q]["bbox"][3])) - max(y0, float(blocks[q]["bbox"][1])) > 0}


def ocr_cell_groups(blocks, rules, exclude=(), max_lines=14):
    """FIXEYE F3 (PC gate G2 trang 3, bang thuoc: chu 1 o bang xuong 2-6 dong OCR -> dich
    TUNG DONG: "6-12 giờ/lần" -> "6-12 now..", "nấu chín" -> "nine", "Trẻ em" -> "Young I";
    dong tin cay thap giu goc nua xoa): cac dong LIEN TIEP trong CUNG 1 O BANG (cung cap
    duong ke doc trai/phai, khong co ke ngang giua, khoang cach dong <= 1 dong) -> 1 nhom,
    dich ca o 1 lan. Tra list nhom (>= 2 dong). Dong khong nam giua 2 ke doc -> khong gop."""
    if rules is None:
        return []
    ex = set(exclude)
    cand = []
    for i, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if i in ex or not t or not b.get("bbox") or b.get("layout_protected") or b.get("figure_label"):
            continue
        sp = _cell_span(rules, b["bbox"])
        # o bang that hep hon nua trang; khung/hop van ban rong ca trang -> de doan van xu ly
        if sp is None or sp[1] - sp[0] < 4 or sp[1] - sp[0] > 0.5 * rules.shape[1]:
            continue
        cand.append((i, sp))
    cand.sort(key=lambda c: (float(blocks[c[0]]["bbox"][1]), float(blocks[c[0]]["bbox"][0])))
    chains = []  # [ [idx...], span ]
    for i, sp in cand:
        x0, y0, x1, y1 = blocks[i]["bbox"]
        h = max(1.0, y1 - y0)
        # chi xet chuoi CUNG O co dong cuoi GAN NHAT phia tren (khong nhay qua dong khac cua o)
        same = [c for c in chains if abs(c[1][0] - sp[0]) <= 0.6 * h and abs(c[1][1] - sp[1]) <= 0.6 * h]
        hit = None
        if same:
            c = max(same, key=lambda cc: float(blocks[cc[0][-1]]["bbox"][3]))
            j = c[0][-1]
            px0, py0, px1, py1 = blocks[j]["bbox"]
            ph = max(1.0, py1 - py0)
            hh = max(h, ph)
            # hop OCR dong co dau tieng Viet / chu xuong chong nhau toi ~ 0.45 dong
            if (len(c[0]) < max_lines
                    and 0.4 <= h / ph <= 2.5  # dong cuoi o chi chu thap ("chín.") hop thap
                    and -0.45 * hh <= y0 - py1 <= 1.0 * hh
                    and y0 > py0
                    and not _rule_between(rules, blocks[j]["bbox"], blocks[i]["bbox"])
                    # FIX-F9b (a, F8 G2 p4 Bang VI.1: cot so 340/72/330/.../(chưa rõ) gop thanh 1 'o' -> dich
                    # 1 lan, rai lai -> 80/88 sai hang, mat '(chưa rõ)'): 1 GIA TRI (so / so+don vi) luon la
                    # 1 o rieng - khong bao gio gop voi dong tren/duoi.
                    and not _cell_value_line(blocks[i]) and not _cell_value_line(blocks[j])):
                hit = c
        if hit is not None:
            hit[0].append(i)
            continue
        chains.append([[i], sp])
    # FIX-F9b (a, F8 G2 p4: 'Tiền thromboplastin (XI) huyết / tương / Yếu tố Hageman (XII) / Prekallicrein'
    # gop thanh 1 o -> ten yeu to dinh nhau, gia tri lech hang): bang KHONG co ke ngang giua cac hang -> dong
    # co 'ban cung hang' (khoi o cot khac, cung dai y) KHAC han ban cung hang cua cac dong tren trong chuoi,
    # va cac ban do KHONG cung 1 o (chuoi) o cot ben -> la HANG MOI, cat chuoi tai do.
    _cid = {}
    for _n, c in enumerate(chains):
        for k in c[0]:
            _cid[k] = _n
    _cid_of = lambda k: _cid.get(k, ("solo", k))  # noqa: E731
    _vcols = _value_columns(blocks)  # FIX-F9d: mo hinh COT tu toa do x cua cac o gia tri
    _rc = []
    for c in chains:
        idx = c[0]
        if len(idx) < 2:
            _rc.append(c)
            continue
        _own = _value_row_owners(blocks, idx, _vcols)
        cur = [idx[0]]
        pcur = set(_cell_row_partners(blocks, idx[0]))
        for k in idx[1:]:
            pk = set(_cell_row_partners(blocks, k))
            _plast = set(_cell_row_partners(blocks, cur[-1])) if cur else set()
            _new_row = (pk and pcur and any(_cell_value_line(blocks[q]) for q in pk)
                        and not ({_cid_of(q) for q in pk} & {_cid_of(q) for q in pcur}))
            # dong khong co ban cung hang nhung dong tren co GIA TRI cung hang va dong nay bat dau CHU HOA
            # ('Calci (Ca++) (IV)' sau 'Yếu tố ổn định fibrin (XIII) | 320 | 1-2') -> hang moi; 'tương' (chu
            # thuong, dong tiep cua o 'Tiền thromboplastin (XI) huyết') -> van cung o.
            _new_row = _new_row or (not pk and any(_cell_value_line(blocks[q]) for q in _plast)
                                    and (blocks[k].get("text") or "").strip()[:1].isupper())
            # FIX-F9b (a, PC G2 p4 that: OCR that ve gia tri '80' lech nua dong so voi 'Yếu tố Hageman (XII)'
            # (ty le chong y < 50% -> khong la 'ban cung hang') -> ca cot ten gop 1 o): gia tri cot ben chong y
            # LONG (>= 15%) voi dong nay ma KHONG chong voi dong tren (hoac dong tren co, dong nay khong) +
            # dong bat dau CHU HOA -> hang moi.
            if not _new_row and cur and (blocks[k].get("text") or "").strip()[:1].isupper():
                _lk, _lp = _loose_value_partners(blocks, k), _loose_value_partners(blocks, cur[-1])
                _new_row = bool((_lk and not (_lk & _lp)) or (not _lk and _lp))
            # FIX-F9d (cau truc bang, user 07:11 "hieu cach sach doc"): QUY TAC CHUNG - dong nay SO HUU 1 o gia
            # tri cua 1 cot gia tri (cot >= 3 o so cung x) ma o do KHONG cham dong tren -> dong bat dau HANG MOI.
            _new_row = _new_row or (cur and k in _own and not (_own[k] & _touching(blocks, cur[-1], _own[k])))
            if _new_row:
                _rc.append([cur, c[1]])
                cur, pcur = [], set()
            cur.append(k)
            pcur |= pk
        _rc.append([cur, c[1]])
    chains = _rc
    # khoang trong LON HON han khoang dong thuong cua chinh o do = DOAN MOI trong cung o (vd 2 thuoc
    # Penicillin / Metronidazol) -> don vi rieng (don vi nho nhat: 1 doan loi khong keo ca o)
    split = []
    for c in chains:
        idx = c[0]
        if len(idx) < 3:
            split.append(c)
            continue
        gaps = [float(blocks[b]["bbox"][1]) - float(blocks[a]["bbox"][3]) for a, b in zip(idx, idx[1:])]
        hs = sorted(float(blocks[k]["bbox"][3]) - float(blocks[k]["bbox"][1]) for k in idx)
        med_g = sorted(gaps)[len(gaps) // 2]
        thr = med_g + 0.35 * hs[len(hs) // 2]
        cur = [idx[0]]
        for k, g in zip(idx[1:], gaps):
            # FIX-F9b: hop OCR chong nhau (khoang am) lam nguong thap -> dong cuoi o 'mg/kg/ngày.' (chu thuong,
            # cach 8 px) bi tach khoi o Ceftriaxon. Doan moi trong o = bat dau CHU HOA (ten thuoc) hoac cach xa that.
            if g > thr and ((blocks[k].get("text") or "").strip()[:1].isupper() or g > 0.6 * hs[len(hs) // 2]):
                split.append([cur, c[1]])
                cur = []
            cur.append(k)
        split.append([cur, c[1]])
    out = []
    for c in split:
        if len(c[0]) >= 2:
            for k in c[0]:
                blocks[k]["_cell_r_px"] = c[1][1]
                blocks[k]["_cell_group"] = True
            out.append(c[0])
    return out


_SCAN_HEADING_RE = re.compile(r"\s*(?:(?:\d{1,2}\.)+|[a-zđA-ZĐ]\.|[IVXLC]{1,5}\.)\s+\S")
_SCAN_BULLET_RE = re.compile(r"\s*(?:[—–\-+•*▪●○■]\s|[a-zđ]\.\s|\d{1,2}[.)]\s)")


def _col_right(blocks, cur, i):
    """FIX-F9b (c): mep phai cot cua doan dang gop = x1 lon nhat cua cac dong CUNG LE TRAI (dong dau / dong
    tren / dong dang xet, +-1.5 dong) trong +-6 dong quanh do. Dong tieu de/ban rong khac le khong tinh."""
    px0, py0, px1, py1 = blocks[cur[-1]]["bbox"][:4]
    hh = max(1.0, py1 - py0)
    lefts = {float(blocks[cur[0]]["bbox"][0]), float(px0), float(blocks[i]["bbox"][0])}
    r = float(px1)
    near = []
    for o in blocks:
        bb = o.get("bbox")
        if not bb or not (o.get("text") or "").strip():
            continue
        if abs(float(bb[1]) - float(py0)) > 10 * hh:
            continue
        if not any(abs(float(bb[0]) - L) <= 1.5 * hh for L in lefts):
            continue
        near.append((float(bb[2]) - float(bb[0]), float(bb[2])))
    if not near:
        return r
    # FIX-F10 (2, REPLAY-F10 G2 p2 that: tieu de ngan 'c. Kiểm soát co giật và co cứng cơ' + 'Nguyên tắc:' gop 1
    # doan): truoc day loc 'dong rong bat thuong' so voi be rong CAC DONG DANG GOP -> khi ca 2 dong deu ngan
    # (tieu de, nhan) moi dong than that (rong 1650 px) bi loai, mep cot sup ve mep phai tieu de -> tieu de ngan
    # trong nhu dong day -> gop. Nay so voi TRUNG VI be rong cac dong cung le trai quanh do (than doan cua cot),
    # chi loai dong rong hon 1.6x trung vi (tieu de trai 2 cot).
    ws = sorted(w for w, _x1 in near)
    med = max(1.0, ws[len(ws) // 2])
    for w, x1 in near:
        if w > 1.6 * med:
            continue  # dong rong bat thuong (tieu de 2 cot) - khong phai cot nay
        r = max(r, x1)
    return r


def ocr_stacked_label_groups(blocks, exclude=()):
    """FIX-F9b (b, F8 G5 p3 Hinh XVIII.1 that: nhan truc 'Tiêm' / 'lần 1' xep 2 dong dich RIENG -> 'Injection'
    + 'unicorn 2'): 2 dong NGAN (<= 3 tu, khong ket thuc cau) xep chong sat nhau (khe <= 0.8 dong), tam ngang
    lech < 0.5 be rong nho, cung co chu (+-35 %) -> 1 nhan dich ca cum. Moi dong vao toi da 1 cap (cap sat
    nhat), khong noi chuoi dai."""
    ex = set(exclude)
    cand = []
    for i, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if i in ex or not t or not b.get("bbox") or b.get("layout_protected") or "|" in t:
            continue
        if len(t.split()) > 3 or re.search(r"[.!?:;]$", t) or not re.search(r"[^\W\d_]{2,}", t):
            continue
        cand.append(i)

    def _pair(a, c):
        ax0, ay0, ax1, ay1 = [float(v) for v in blocks[a]["bbox"][:4]]
        cx0, cy0, cx1, cy1 = [float(v) for v in blocks[c]["bbox"][:4]]
        ha, hc = max(1.0, ay1 - ay0), max(1.0, cy1 - cy0)
        if not (0.65 <= hc / ha <= 1.55) or cy0 <= ay0:
            return False
        # dong duoi la PHAN TIEP cua cum (bat dau chu thuong: 'lần 1', 'membrane'); 2 hang bang ten rieng
        # ('Nhóm A' / 'Nhóm B') bat dau chu hoa -> khong ghep
        if not (blocks[c].get("text") or "").strip()[:1].islower():
            return False
        gap = cy0 - ay1
        if not (-0.45 * max(ha, hc) <= gap <= 0.8 * max(ha, hc)):
            return False
        wmin = max(1.0, min(ax1 - ax0, cx1 - cx0))
        return abs((ax0 + ax1) / 2 - (cx0 + cx1) / 2) < 0.5 * wmin + 0.25 * max(ha, hc)

    pairs = [(a, c) for a in cand for c in cand if a != c and _pair(a, c)]
    # ghep tham lam theo khe doc nho nhat (nhan 'Ngày' cua truc nam tren 'Tiêm' xa hon 'lần 4' -> khong ghep)
    pairs.sort(key=lambda p: float(blocks[p[1]]["bbox"][1]) - float(blocks[p[0]]["bbox"][3]))
    used, out = set(), []
    for a, c in pairs:
        if a in used or c in used:
            continue
        used.update((a, c))
        out.append([a, c])
    out.sort(key=lambda g: (float(blocks[g[0]]["bbox"][1]), float(blocks[g[0]]["bbox"][0])))
    for g in out:
        for k in g:
            blocks[k]["_stacked_label"] = True
    return out


SCAN_REGION_TYPES = ("BODY_TEXT", "HEADING", "LIST", "TABLE_CELL", "FIGURE_LABEL", "CAPTION", "HEADER", "FOOTER")
_SCAN_CAPTION_RE = re.compile(r"\s*(?:Hình|HÌNH|Bảng|BẢNG|Sơ đồ|Biểu đồ|Ảnh|Figure|FIGURE|Fig\.|Table|TABLE|Box|Hộp|"
                              r"Khung)\s*(?:\d+|[IVXLC]+)\b")
# vung KHONG BAO GIO gop doan (gop cua chung = don vi rieng): chi BODY_TEXT / LIST / CAPTION (cau dai xuong dong) gop
# G-12: "." cua chu viet tat KHONG phai het cau (Fig. 3, et al., TS., vs., e.g., Tr. ...)
_SCAN_ABBR_END_RE = re.compile(r"(?:^|[\s(])(?:Fig|Figs|al|vs|cf|e\.g|i\.e|etc|TS|ThS|BS|PGS|GS|Dr|Mr|Mrs|Ms|Prof|"
                               r"No|Vol|tr|Tr|St|approx|resp|ca|tk|Tp|TP|Q)\.\s*$")
_SCAN_NOGROUP = frozenset({"HEADING", "TABLE_CELL", "FIGURE_LABEL", "HEADER", "FOOTER"})
SCAN_HF_FRAC = 0.06  # dau/chan trang: dong ngan nam trong 6 % tren/duoi trang, khong dong nao nam giua no va mep


def classify_scan_regions(blocks, title_idx=(), table_idx=(), page_h=None):
    """V168-NEXT-5c G-1 (gop y AI khac 21:47, parent chap nhan): PHAN LOAI VUNG cho tung dong OCR trang scan TRUOC khi
    gom doan; gan b["region_type"] (SCAN_REGION_TYPES). Chi dua tren tin hieu DA CO (khong doan chu, khong doi chu):
    - FIGURE_LABEL: dong layout model dat trong hinh (layout_protected='figure') hoac nhan hinh da mo (figure_label).
      Dong NGAN DON THUAN khong du de ket luan nhan hinh (G-1) -> o day khong dung do dai dong.
    - HEADING: nhom tieu de (ocr_title_groups) / dong chu HOA tieu de.
    - TABLE_CELL: hang bang / o bang (ocr_row_anchored, ocr_row_table, ocr_cell_groups) / o tach.
    - HEADER/FOOTER: dong ngan (<= 8 tu, hoac chu HOA <= 16 tu) trong 6 % tren/duoi trang va khong co dong nao giua no
      va mep trang (can page_h; khong co -> khong gan).
    - CAPTION: dong bat dau 'Hình/Bảng/Figure/Table <so>'. LIST: dong bat dau dau muc. Con lai BODY_TEXT.
    Tra list region_type theo chi so dong. Loi -> tat ca BODY_TEXT (nhu cu, khong bao gio te hon)."""
    out = []
    try:
        ti, tb = set(title_idx), set(table_idx)
        boxes = [tuple(float(v) for v in b["bbox"][:4]) if b.get("bbox") else None for b in blocks]
        for i, b in enumerate(blocks):
            t = (b.get("text") or "").strip()
            bb = boxes[i]
            if b.get("layout_protected") == "figure" or b.get("figure_label"):
                rt = "FIGURE_LABEL"
            elif i in tb or b.get("cell_split") or b.get("cell_room_x1"):
                rt = "TABLE_CELL"
            else:
                rt = "BODY_TEXT"
                if bb and page_h and t and i not in ti:  # dau/chan trang xet TRUOC tieu de HOA (chan trang chay HOA)
                    nw = len(t.split())
                    letters = [c for c in t if c.isalpha()]
                    caps = len(letters) >= 10 and sum(1 for c in letters if c.isupper()) >= 0.8 * len(letters)
                    if nw <= 8 or (caps and nw <= 16):
                        top = bb[3] <= SCAN_HF_FRAC * page_h
                        bot = bb[1] >= (1 - SCAN_HF_FRAC) * page_h
                        if top or bot:
                            between = any(
                                o is not None and j != i and min(o[2], bb[2]) - max(o[0], bb[0]) > 0
                                and ((top and o[3] <= bb[1]) or (bot and o[1] >= bb[3]))
                                for j, o in enumerate(boxes))
                            if not between:
                                rt = "HEADER" if top else "FOOTER"
                if rt == "BODY_TEXT" and (i in ti or (t and _is_caps_title(t))):
                    rt = "HEADING"
                elif rt == "BODY_TEXT" and t:
                    # G-12: vung chu thich cua mo hinh bo cuc (DocLayout chay tren anh scan TRUOC khi gom) -> CAPTION
                    if _SCAN_CAPTION_RE.match(t) or b.get("layout_class") in ("figure_caption", "table_caption"):
                        rt = "CAPTION"
                    elif _SCAN_BULLET_RE.match(t):
                        rt = "LIST"
            b["region_type"] = rt
            out.append(rt)
    except Exception:  # noqa: BLE001 - phan loai loi -> nhu cu
        out = []
        for b in blocks:
            b["region_type"] = "BODY_TEXT"
            out.append("BODY_TEXT")
    return out


def ocr_prose_groups(blocks, exclude=(), max_lines=14, rules=None, cjk=False):
    """fix45 p3 (do that h6h9 medical_p: dich TUNG DONG cat cau giua nghia -
    "...Nếu" / "be given over 2 minutes" -> "được cho hơn 2 phút"): cac dong
    van xuoi LIEN TIEP cua CUNG 1 doan -> 1 nhom, dich CA DOAN 1 lan roi rai
    lai vao dung cac dong goc. Dieu kien CHAT (nghi ngo -> khong gop, dich
    tung dong nhu cu): cung co chu (+-25%), khoang cach dong nho, chong nhau
    theo chieu ngang, le trai gan nhau, dong TREN chay gan het be rong (dong
    ngan = het doan), khong phai o bang / tieu de / vung bao ve / tin cay thap.
    Tra list cac nhom chi so (>= 2 dong).
    fix45 S2 (do that syn_cjk_zh: 6 dong Trung dich TUNG DONG -> dong 1 = 4.5 pt,
    dong 5 = 6.2 pt, cau bi cat giua): cjk=True (ban goc Trung/Nhat, khong co dau
    cach) -> dem KY TU thay cho tu (>= 4 ky tu / dong, dong tren >= 10 ky tu)."""
    ex = set(exclude)

    def _nw(t):
        t = (t or "").strip()
        return len(re.sub(r"\s+", "", t)) // 2 if cjk else len(t.split())

    def ok(i, cont=False):
        b = blocks[i]
        t = (b.get("text") or "").strip()
        return (
            i not in ex
            and bool(t)
            and b.get("bbox")
            # G-1: chi gom dong BODY_TEXT / LIST / CAPTION (vung da phan loai TRUOC khi gom; chua phan loai -> nhu cu)
            and b.get("region_type") not in _SCAN_NOGROUP
            and not b.get("layout_protected")
            and not b.get("figure_label")  # fix45 S2: nhan trong hinh dich rieng
            and not b.get("cell_split")
            and not b.get("cell_room_x1")
            and "|" not in t
            and not is_number_only(t)
            and not _is_caps_title(t)
            # FIX-F9b (a, F8 G2 p5 Bang VI.2: '200.000 160 Hai chuỗi -8, 7s - B1' (OCR gop 3 o 1 hang) bi gop
            # thanh DOAN -> rai lai -> hang D/P dinh nhau, so lech hang): dong bat dau bang >= 2 so = HANG BANG
            and not _table_row_text(t)
            # FIXEYE-5 (nhom 3/4, G5 p3 that: dong "giá kháng thê cao..." tin cay thap bi loai khoi doan ->
            # doan cat doi o ngat dong, gui Google tung khuc -> "many sugars", dong do giu goc): dong chu
            # that tin cay thap VAN thuoc doan (dich ca doan) - chi TO VANG DAM dong do.
            and (_ocr_conf_ok(b) or _ocr_lowconf_joinable(b))
            # dong CUOI doan co the chi 1 tu ("receptors." - do that syn_twocol)
            and (_nw(t) >= 2 or (cont and len(t) >= 3 and (t[:1].islower() or cjk)))
        )

    def joins(cur, i):
        """V168-NEXT-5b (USER 19:48 'cac dau hieu nhan biet cac khoi khac nhau la khoang cach giua cac dong, co cac
        o hay duong ke ngan cach, co thut dau dong, co viet hoa chu dau cau va cuoi cau co dau . ? de ket thuc
        cau'): RANH GIOI KHOI chi theo cac dau hieu do - KHONG con dung co chu uoc tu chieu cao muc (hop OCR) de
        tach. (1) khoang cach dong RO lon hon khoang dong thuong cua doan -> khoi moi; (2) o bang / duong ke /
        khung giua 2 dong -> khong bao gio gop; (3) dong duoi THUT DAU DONG so voi le doan -> doan moi; (4) dong tren
        het cau (. ? ! ...) + dong duoi CHU HOA / so / dau muc -> duoc tach; dong tren CHUA het cau + dong duoi
        CHU THUONG -> KHONG BAO GIO tach (chi con chan boi (1) (2), dau muc, hoac 2 dong khong cung cot)."""
        px0, py0, px1, py1 = blocks[cur[-1]]["bbox"]
        x0, y0, x1, y1 = blocks[i]["bbox"]
        ph, h = max(1.0, py1 - py0), max(1.0, y1 - y0)
        gap = y0 - py1
        hh = max(ph, h)  # thuoc do khoang cach (khong dung de uoc co chu)
        first = len(cur) == 1
        tp = (blocks[cur[-1]].get("text") or "").strip()
        ti = (blocks[i].get("text") or "").strip()
        if len(cur) >= max_lines:
            return False
        # (2) duong ke / o bang / hang bang moi
        if _rule_between(rules, blocks[cur[-1]]["bbox"], blocks[i]["bbox"]) or _new_table_row(cur[-1], i):
            return False
        # cung cot: chong nhau theo chieu ngang (B4 / NEXT-8b: tru dong CUOI NGAN tiep cau duoi dong dau THUT LE)
        if not min(px1, x1) - max(px0, x0) > 0.5 * min(px1 - px0, x1 - x0) and not _cont_tail(cur[-1], i):
            return False
        # dau muc ('—', '-', '+', '•', 'a.', '1.') = muc moi
        if _SCAN_BULLET_RE.match(ti):
            return False
        # dong duoi phai la dong MOI ben duoi (hop tieng Viet co dau chong nhau duoc toi ~0.25 dong)
        # NEXT-5c (PC G2 p6 that: hop Lens dong tren cao 93 px (gap -25, dong duoi chi thap hon 18 px) -> "(xem chương
        # VI)." bi tach): dong duoi cung la dong MOI khi TAM no thap hon tam dong tren >= nua chieu cao dong NHO hon.
        _cdy = (y0 + y1) / 2 - (py0 + py1) / 2
        if not ((-0.25 * hh <= gap or (y1 - py1) >= 0.3 * hh or _cdy >= 0.5 * min(ph, h)) and gap <= 1.0 * hh):
            return False
        # (1) B-1/B-2: buoc dong (tam dong -> tam dong) >= SCAN_BLOCK_GAP_L x L (L = trung vi buoc dong than bai CUA
        # TRANG) -> khoi moi. Chua do duoc L (trang it dong) -> so voi khoang dong thuong cua chinh doan.
        _pitch = (y0 + y1) / 2 - (py0 + py1) / 2
        if _L_PAGE[0]:
            if _pitch >= _GAP_L * _L_PAGE[0]:
                return False
        elif len(cur) >= 2:
            _gs = sorted(float(blocks[b2]["bbox"][1]) - float(blocks[a2]["bbox"][3]) for a2, b2 in zip(cur, cur[1:]))
            if gap > _gs[len(_gs) // 2] + 0.5 * hh:
                return False
        _left = min(float(blocks[k]["bbox"][0]) for k in cur)
        _ends = bool(re.search(r"[.!?…]\s*$", tp)) and not _SCAN_ABBR_END_RE.search(tp)
        # NEXT-5c (PC G2 p6 that: "...Đó là tác dụng chuẩn bị của bổ thể" / "(xem chương VI)." bi tach): dong duoi mo
        # ngoac roi CHU THUONG ("(xem", "(theo") cung la cau dang chay; "(a) ", "(1) " = dau muc -> khong.
        # G-31 (gop y #4 06/12): ';' giua cau KHONG ket thuc cau (chi ':' moi la mo dau danh sach); dong tren ket
        # thuc bang TU NOI / GIOI TU / MAO TU ("của", "và", "với", "the", "of") hoac gach noi cuoi dong ("neuramini-")
        # = cau chua xong -> dong duoi la phan tiep, ke ca khi bat dau CHU HOA / so ("của" / "IgG", "of" / "T cells").
        _open_end = bool(_SCAN_OPEN_END_RE.search(tp)) and not _SCAN_BULLET_RE.match(ti)
        _cont = (not _ends and not re.search(r":\s*$", tp)
                 and (ti[:1].islower() or _open_end
                      or (re.match(r"\((?!\w{1,3}\)\s)[^\W\d_]", ti) is not None and ti[1:2].islower())))
        _centred = abs((x0 + x1) / 2 - (px0 + px1) / 2) <= 1.0 * hh
        if _cont:
            # (4) cau dang chay tiep sang dong duoi -> cung khoi (dong duoi ve le doan, tiep muc treo, hoac can giua
            # cung truc voi dong tren)
            return (abs(x0 - px0) <= 1.2 * hh or abs(x0 - _left) <= 1.2 * hh
                    or ((first or re.match(r"\s*[+*•\-–]\s", tp)) and 0 < px0 - x0 <= 4.0 * hh)
                    or _centred)
        # (4) het cau + dong duoi chu hoa / so -> CHI tach khi co THEM 1 tin hieu hinh hoc (G-12, gop y #2 22:07):
        # dong tren NGAN ro so voi mep phai cot (van can deu: dong cuoi doan ngan) / dong duoi THUT vao / buoc dong
        # lon hon thuong (>= SCAN_SPLIT_GAP_L x L). Khong co tin hieu nao -> phan van -> NGHIENG VE GOP (dich ca doan
        # 1 lan, ban dich rai lai vao khung doan) - khong tach doan giua 2 cau cua CUNG 1 doan.
        if _ends and ti[:1] and not ti[:1].islower():
            _short_prev = px1 < _col_right(blocks, cur, i) - _SHORT * hh
            _indent = x0 - _left > _IND * hh
            _biggap = bool(_L_PAGE[0]) and _pitch >= _SPLIT_GAP_L * _L_PAGE[0]
            # dong duoi cung NGAN (cau 1 dong: muc liet ke mat dau gach, tieu de) -> khong phai than doan dang chay
            _short_next = x1 < px1 - _SHORT * hh
            # co khoi khac CUNG HANG ben trai dong duoi (dau muc 'c.' / '-' OCR tach rieng) -> muc / tieu de moi
            _marker = any(k != i and blocks[k].get("bbox") and float(blocks[k]["bbox"][2]) <= x0 + 0.5 * hh
                          and float(blocks[k]["bbox"][0]) >= _left - 3.0 * hh
                          and min(float(blocks[k]["bbox"][3]), y1) - max(float(blocks[k]["bbox"][1]), y0) > 0.5 * h
                          for k in range(len(blocks)))
            if _short_prev or _indent or _biggap or _short_next or _marker or not _L_PAGE[0]:
                return False
        # (3) thut dau dong: dong duoi lui vao so voi le doan -> doan moi
        if x0 - _left > _IND * hh:
            return False
        return (
            (abs(x0 - px0) <= 1.2 * hh
             or ((first or re.match(r"\s*[+*•\-–]\s", tp)) and 0 < px0 - x0 <= 4.0 * hh))
            # dong tren NGAN (khong chay toi mep phai cot) + dong duoi khong phai chu thuong tiep cau -> het doan
            and px1 >= x1 - _SHORT * hh
            and px1 >= _col_right(blocks, cur, i) - _SHORT * hh
            # tieu de danh so/chu ('c. Kiểm soát...', '4.2. ...') + dong duoi CHU HOA -> than/muc moi
            and not (_SCAN_HEADING_RE.match(tp) and len(cur) == 1 and ti[:1].isupper()
                     and not re.search(r"[,;\-–]\s*$", tp))
            # dong tren la van xuoi DAI (o bang xep doc cung le trai khong gop)
            and (_nw(tp) >= 5
                 or (_nw(tp) >= 3
                     and px1 - px0 >= 0.85 * max(blocks[k]["bbox"][2] - blocks[k]["bbox"][0] for k in cur)
                     and len(cur) >= 2))
        )

    def _cont_tail(a, i):
        """V168-NEXT-8b B4 (G5 p4 that, Lens: 'Các ung thư do một virus ... có kháng nguyên' (dong dau doan THUT LE,
        x 76-433) / 'chung.' (x 50-78) bi tach -> Google dich 2 khuc, sai nghia 'kháng nguyên chung'): dong duoi NGAN
        bat dau CHU THUONG, dong tren CHUA het cau, dong duoi nam o LE TRAI ngay duoi (lui trai <= 4 dong so voi dong
        tren, khong thut vao) -> van la phan cuoi cua cung cau du chong ngang it (dong dau doan thut le)."""
        ta = (blocks[a].get("text") or "").strip()
        ti = (blocks[i].get("text") or "").strip()
        if not ta or not ti or not ti[:1].islower() or re.search(r"[.!?…:]\s*$", ta):
            return False
        ax0, ay0, ax1, ay1 = [float(v) for v in blocks[a]["bbox"][:4]]
        bx0, by0, bx1, by1 = [float(v) for v in blocks[i]["bbox"][:4]]
        hh = max(1.0, ay1 - ay0, by1 - by0)
        d = (by0 + by1) / 2 - (ay0 + ay1) / 2
        return (0.5 * min(ay1 - ay0, by1 - by0) <= d <= 1.8 * hh
                and -4.0 * hh <= bx0 - ax0 <= 1.2 * hh
                and bx1 > ax0 - 1.0 * hh  # cham toi duoi dong tren (khong phai cot ben trai)
                and ax1 - ax0 >= 8.0 * hh)  # dong tren DAI (than doan), khong phai o bang / nhan

    def _new_table_row(a, i):
        # FIX-F9b (a, PC G2 p4 Bang VI.1 that: 'Kininogen cao phân tử (HMW)' / 'Yếu tố ổn định íibrin (XIII)' /
        # 'Calci (Ca++) (IV)' gop 1 doan van -> dich lien, ve tran 3 hang): dong duoi bat dau CHU HOA va
        # tap o GIA TRI cung hang (so o cot khac) khac dong tren = HANG BANG MOI.
        if not (blocks[i].get("text") or "").strip()[:1].isupper():
            return False
        pa, pi = _loose_value_partners(blocks, a), _loose_value_partners(blocks, i)
        return bool(pa or pi) and pa != pi

    # fix45 p3c (do that wintest syn_twocol: OCR tra dong 2 COT XEN KE theo y
    # - 0 cot trai, 1 cot phai, 2 cot trai... - nen dieu kien "dong lien ke
    # chi so" khong bao gio dung -> 31 dong dich TUNG DONG, sai nghia, nua
    # Anh nua Viet). Gop theo HINH HOC: moi cot 1 chuoi mo; dong moi noi vao
    # chuoi co dong cuoi ngay tren no (chong ngang); dong khac cung cot chen
    # giua (vd tieu de, o bang) dong chuoi do lai.
    _GAP_L = float(getattr(config, "SCAN_BLOCK_GAP_L", 1.4))
    _IND = float(getattr(config, "SCAN_BLOCK_INDENT_LINES", 1.2))
    _SHORT = float(getattr(config, "SCAN_BLOCK_SHORT_LINES", 2.5))
    _SPLIT_GAP_L = float(getattr(config, "SCAN_SPLIT_GAP_L", 1.2))
    # B-1: L = trung vi buoc dong (tam -> tam) giua 2 dong van xuoi LIEN KE cung cot (chong ngang > 50 %, dong duoi
    # cach 0.6-2.5 dong) tren trang; can >= 4 cap moi tin.
    _L_PAGE = [None]
    try:
        _cand = [k2 for k2 in range(len(blocks)) if blocks[k2].get("bbox") and ok(k2)]
        _ps = []
        for a2 in _cand:
            ax0, ay0, ax1, ay1 = [float(v) for v in blocks[a2]["bbox"][:4]]
            ah = max(1.0, ay1 - ay0)
            best = None
            for b2 in _cand:
                if b2 == a2:
                    continue
                bx0, by0, bx1, by1 = [float(v) for v in blocks[b2]["bbox"][:4]]
                d = (by0 + by1) / 2 - (ay0 + ay1) / 2
                if 0.6 * ah <= d <= 2.5 * ah and min(ax1, bx1) - max(ax0, bx0) > 0.5 * min(ax1 - ax0, bx1 - bx0):
                    best = d if best is None else min(best, d)
            if best is not None:
                _ps.append(best)
        if len(_ps) >= 4:
            _ps.sort()
            _L_PAGE[0] = _ps[len(_ps) // 2]
    except Exception:  # noqa: BLE001
        _L_PAGE[0] = None
    order = sorted((i for i in range(len(blocks)) if blocks[i].get("bbox")),
                   key=lambda i: (float(blocks[i]["bbox"][1]), float(blocks[i]["bbox"][0])))
    groups, chains = [], []

    def _hover(a, b):
        ax0, _a1, ax1, _a3 = blocks[a]["bbox"]
        bx0, _b1, bx1, _b3 = blocks[b]["bbox"]
        return min(ax1, bx1) - max(ax0, bx0) > 0.3 * min(ax1 - ax0, bx1 - bx0)

    for i in order:
        good = ok(i)
        hit = None
        # V168-NEXT-4 (LIVE-1 G2 p6 that: "...acid béo của mồ hôi và" / "tuyến mỡ dưới da..." tach giua cau,
        # gui Google 2 nua): truoc day lay chuoi DAU TIEN chong ngang -> dong cuoi NGAN cua doan TRUOC
        # ("hóa học.", x 203-352) van mo, cuop dong 2 cua doan sau (chong ngang 148 px) -> joins() hong (cach xa)
        # -> dong dau doan sau (thut le, x 312) bi bo roi. Dung y goc ("noi vao chuoi co dong cuoi NGAY TREN no"):
        # chon chuoi chong ngang co dong cuoi THAP NHAT (gan nhat) nam tren dong nay.
        _cands = [c for c in chains if _hover(c[-1], i)]
        if not _cands:
            _cands = [c for c in chains if _cont_tail(c[-1], i)]  # B4: dong cuoi ngan duoi dong dau thut le
        if _cands:
            hit = max(_cands, key=lambda c: (float(blocks[c[-1]]["bbox"][3]), float(blocks[c[-1]]["bbox"][1])))
        if hit is not None and (good or ok(i, cont=True)) and joins(hit, i):
            hit.append(i)
            continue
        # dong chuoi nao chong ngang voi dong nay (cung cot)
        keep = []
        for c in chains:
            if _hover(c[-1], i):
                if len(c) >= 2:
                    groups.append(c)
            else:
                keep.append(c)
        chains = keep
        if good:
            chains.append([i])
    groups.extend(c for c in chains if len(c) >= 2)
    groups.sort(key=lambda g: g[0])
    return groups


# G-31: tu cuoi dong cho thay cau CHUA XONG (vi/en/fr) hoac gach noi cuoi dong (chu bi ngat dong).
_SCAN_OPEN_END_RE = re.compile(
    r"(?:(?<![\w-])(?:của|và|với|cho|trong|các|những|một|do|bởi|từ|theo|tại|về|như|hoặc|hay|là|ở|được|bị|khi|"
    r"nhưng|mà|thì|nên|vì|để|gồm|giữa|trên|dưới|sau|trước|"
    r"of|the|a|an|and|or|to|in|with|for|by|from|on|at|as|than|into|that|which|"
    r"de|la|le|les|des|du|et|ou|à|au|aux|en|par|pour|avec|dans|sur)|[^\W\d_]-)\s*$",
    re.IGNORECASE)


_DESC_RE = re.compile(r"[gjpqyµ,;()\[\]{}|/çşţ]")
_ASC_RE = re.compile(r"[A-Zbdfhklt0-9ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐƠƯ(){}\[\]|/!?%&#@$]")


def _scan_line_metrics(text, h_pt):
    """Uoc co chu GOC + phan duoi baseline tu chieu cao hop OCR (pt) cua dong.
    Hop OCR = tu dinh chu cao nhat toi chan chu thap nhat CUA DONG DO: dong
    co chu xuong (g p y ,) cao ~0.93 em, dong chi chu hoa/chu cao ~0.72 em,
    dong chi chu thap (x-height) ~0.53 em. (Do that interior_200: lay co
    chu = 0.95 x hop lam dong co chu xuong bi viet qua lon, de len duong ke.)
    Tra (co_chu_goc, khoang_duoi_baseline_pt)."""
    t = text or ""
    desc = bool(_DESC_RE.search(t))
    asc = bool(_ASC_RE.search(t))
    top = 0.72 if asc else 0.53
    ratio = top + (0.21 if desc else 0.0)
    if _CJK_CHAR_RE.search(t):
        # fix45 S2b: chu Han/Kana cao ~0.92 em (do that syn_cjk_zh, YaHei 11 pt) -
        # truoc day dong thuan Han bi coi la "chu thap" 0.53 -> co uoc x1.66
        ratio = max(ratio, 0.92)
    size = max(MIN_FONT_SIZE, min(28.0, float(h_pt) / ratio))
    return size, (0.21 * size if desc else 0.0)


_CJK_CHAR_RE = re.compile(r"[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]")


# fix45 S2b: san co chu khi thong nhat co theo kieu tren trang scan (= 70% co goc,
# nhu tieu chi nguoi dung "khong chu nao nho hon 70%")
SCAN_STYLE_FLOOR = 0.70


class _ScanForms:
    """PMT-10 luat (b) cho trang scan: dang viet trong chinh doan/trang (chu OCR) + lop chu
    cua tai lieu dang doc (neu co)."""

    def __init__(self, texts, extra=None):
        self._own = BookHyphenForms(list(texts) + list(extra or []))

    def decide(self, left, right):
        d = self._own.decide(left, right)
        if d is None and _CUR_HYPH_FORMS is not None:
            d = _CUR_HYPH_FORMS.decide(left, right)
        return d


def _join_prose(texts, forms=None):
    """Noi cac dong cua 1 doan: bo gach noi cuoi dong ("treat-" + "ment").
    fix45 S2: giua 2 ky tu Trung/Nhat (cuoi dong / dau dong sau) KHONG chen dau
    cach ("...相同的" + "轻链..." -> 1 cau lien).
    PMT-10 (1.6.8): gach noi cuoi dong theo luat chung, duong scan = chi luat (a)+(b)
    (dang co trong chinh trang/sach), khong quyet duoc -> GIU gach, khong chen cach
    ("IL-" + "2" -> "IL-2", "well-" + "known" -> "well-known"; khong doan chu)."""
    if forms is None:
        forms = _ScanForms(texts)
    out = ""
    for t in texts:
        t = t.strip()
        if out.endswith("\xad"):  # FIX-F9: soft hyphen = ngat tu mem
            out = out[:-1] + t
        elif out.endswith("-") and len(out) > 1 and not out[-2].isspace() and t:
            out = _hyph_join(out, t, scan=True, forms=forms)
        elif out and t and _CJK_CHAR_RE.match(out[-1]) and _CJK_CHAR_RE.match(t[0]):
            out = out + t
        else:
            out = (out + " " + t) if out else t
    return out


def _wrap_into_lines(font, text, widths, size):
    """Rai chu (theo tu) vao dung len(widths) dong, moi dong <= be rong cua
    no o co chu size. Tra list dong (co the "" o cuoi) hoac None neu khong vua."""
    words = text.split()
    out, k = [], 0
    for w_max in widths:
        cur = []
        while k < len(words):
            cand = " ".join(cur + [words[k]])
            if font.text_length(cand, fontsize=size) <= w_max:
                cur.append(words[k])
                k += 1
            else:
                break
        if not cur and k < len(words):
            return None  # 1 tu dai hon ca dong
        out.append(" ".join(cur))
    return out if k >= len(words) else None


def _layout_prose_groups(blocks, groups, translator, src, dst, glossary, specialty, report, pno, sx, sy, page_w,
                         img=None, serif=False, rules=None):
    """Dich ca doan + chon 1 CO CHU CHUNG cho ca doan (het chenh co chu giua
    dong dai / dong cuoi ngan) roi chia chu vao cac dong goc. Ghi vao block:
    _para_text (chu cua dong, co the rong = chi xoa), _para_size, _para_x1.
    Nhom nao loi / khong vua -> khong ghi gi (dich tung dong nhu cu)."""
    _fonts = {}  # fix45 S5: font theo kieu (dam, nghieng) cua TUNG doan

    def _style_font(bi):
        if bi not in _fonts:
            _sp = resolve_font(dst, bi[0], bi[1], serif=serif)
            if _sp.get("shear"):  # khong co ban nghieng that -> chu dung (khong gia lap)
                _sp = resolve_font(dst, bi[0], False, serif=serif)
            _fonts[bi] = make_font(_sp)
        return _fonts[bi]

    plans = []
    _pg_forms = _ScanForms([(b.get("text") or "") for b in blocks])  # PMT-10
    for g in groups:
        font = _style_font(tuple(blocks[g[0]].get("_scan_bi") or (False, False)))
        texts = [(blocks[i].get("text") or "").strip() for i in g]
        joined = _join_prose(texts, forms=_pg_forms)  # PMT-10: luat (b) theo ca trang
        try:
            tr = _translate_one(
                translator, joined, src, dst, glossary, specialty, report,
                f"Trang {pno + 1}: {_block_ref(pno, g[0], 'scan')}",
            )
        except Exception as e:  # noqa: BLE001
            # fix45 p3b (do that wintest interior_200): doan bi tu choi roi dich
            # TUNG DONG -> dong dau giu tieng Anh, dong cuoi dich manh vo sai
            # nghia ("pneumococcal vaccines." -> "vắc xin phế thải.") = nua Anh
            # nua Viet trinh bay nhu da xong. Doan loi -> GIU CA DOAN goc (khong
            # dich manh), bao ro CHUA DICH; chuoi dich vu da thu online truoc.
            _code = classify_exception(e)[0]
            log_event("INFO", _code, f"Dich ca doan scan loi - giu ca doan goc: {e}")
            for i in g:
                blocks[i]["_group_failed"] = _code
                # GATEFIX (PC gate G2 22:26: 48 doan bi loai -> pending 48 -> app tu OCR +
                # xuat lai CA FILE o nen): giu loi goc de dong cua doan mang dau online_rejected
                blocks[i]["_group_online_rejected"] = _group_rejected(e)
            report["warnings"].append(
                f"Trang {pno + 1} (scan): đoạn {_block_ref(pno, g[0], 'scan')} ({len(g)} dòng) dịch không đạt "
                f"({_code}) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)"
            )
            continue
        tr = re.sub(r"\s+", " ", tr or "").strip()
        _cellg = all(blocks[i].get("_cell_group") for i in g)

        def _cell_keep(code):
            # FIXEYE F3: o bang KHONG dat (trong / thieu glyph / khong vua o) -> GIU CA O goc +
            # to vang; KHONG roi ve dich tung dong (chinh la loi manh vo "6-12 now..")
            for i in g:
                blocks[i]["_group_failed"] = code
                # FIXEYE-5 (RC-PENDING): o giu goc vi thieu glyph / khong vua o = KET QUA CO DINH (thu lai cung
                # ket qua) -> KHONG phai viec cho Google nang cap o nen (khong dem pending_blocks)
                blocks[i]["_group_online_rejected"] = True
            report["warnings"].append(
                f"Trang {pno + 1} (scan): ô bảng {_block_ref(pno, g[0], 'scan')} ({len(g)} dòng) bản dịch không "
                f"vừa ô ({code}) - giữ NGUYÊN CẢ Ô gốc, tô vàng để xem lại")

        if not tr or _missing_glyph_chars(font, tr):
            if _cellg:
                _cell_keep("E-GLYPH-01" if tr else "E-TR-02")
            continue
        r_px = max(blocks[i]["bbox"][2] for i in g)
        if _cellg:
            # chu dich duoc dung tron be ngang o (toi duong ke phai, tru le = le trai thuc te)
            _rp = float(blocks[g[0]]["_cell_r_px"])
            _h = sorted(blocks[i]["bbox"][3] - blocks[i]["bbox"][1] for i in g)[len(g) // 2]
            r_px = max(r_px, _rp - max(4.0, 0.25 * _h))
        hs = sorted((blocks[i]["bbox"][3] - blocks[i]["bbox"][1]) * sy for i in g)
        # Hop OCR 1 dong ~ tu dinh chu hoa toi chan chu -> co chu goc ~ chieu cao
        # hop. Khong lon hon co goc (khong pha bo cuc), san = SHRINK_FLOOR.
        s_max = max(MIN_FONT_SIZE, min(28.0, hs[len(hs) // 2] * 0.95))
        # fix45 S2b (do that interior_300: than bai 9.97 pt, goc 8.64 pt = 1.15x):
        # hop OCR co dem + nghieng trang -> 0.95 x hop lon hon chu goc. Tran co =
        # CO CHU GOC uoc tu muc that cua cac dong (trung vi), khong qua 0.95 x hop.
        _src_med = None
        if img is not None:
            _src = sorted(_src_line_pt(blocks[i], img, sy, rules) for i in g)
            _src_med = _src[len(_src) // 2] if _src else None
            # fix45 S5 (do that syn_twocol: goc 10.5 pt, ra 9.12 pt = 0.868; cung loi o
            # real_book_scan300 0.912, syn_table/formula/figure 0.89): hop RapidOCR SAT
            # muc (dinh chu cao -> chan chu xuong ~ 0.94 em) -> 0.95 x hop = 0.9 em lam
            # tran thap hon co goc da do tu muc (10.33 pt). Tran = co goc do tu muc,
            # chi gioi han <= 1.05 x hop (hop sat muc nhat ~ 0.95 em; tranh uoc qua to:
            # real_book_scan300 muc cho 10.66 pt, hop 9.6 pt, goc that 10 pt).
            s_max = max(MIN_FONT_SIZE, min(28.0, _src[len(_src) // 2], hs[len(hs) // 2] * 1.05))
        s_min = max(MIN_FONT_SIZE, s_max * SHRINK_FLOOR)
        geo = _prose_geometry(blocks, g, r_px, sx, sy, img, font)
        size, fit = s_max, None
        while size >= s_min:
            fit = _fit_prose(font, tr, geo, size)
            if fit is not None:
                break
            size = round(size - 0.25, 2)
        if fit is None:
            if _cellg:
                _cell_keep("E-FIT-01")
            continue
        plans.append({"g": g, "tr": tr, "size": size, "s_max": s_max, "fit": fit, "r_px": r_px, "geo": geo,
                      "font": font, "size0": size, "src_pt": _src_med,
                      "cell": all(blocks[i].get("_cell_group") for i in g)})
    # fix45 p3b (do that h6 medical_p: doan 2 = 7.55pt, cac doan khac 9.8pt):
    # CUNG CO CHU GOC -> CUNG CO CHU DICH. Gom cac doan co co goc chenh
    # <= 12% thanh 1 nhom co; ca nhom dung co NHO NHAT ma moi doan vua (doan
    # dai duoc phep them dong vao khoang trong that ben duoi - _fit_prose).
    # Chi 1 doan ngoai le qua nho (< 75% co nhom) moi giu co rieng + bao.
    if plans:
        order = sorted(range(len(plans)), key=lambda k: -plans[k]["s_max"])
        buckets = []
        for k in order:
            for bk in buckets:
                # 1.6.8.3 (PC G5 p4 2026-12-11: hop dong Lens cao hon hop Tesseract -> nhan 2 dong TRONG HINH / o bang
                # co s_max ~10 pt roi vao CUNG nhom co voi than bai, co rieng 8.58 cua nhan keo ca than bai xuong 8.58
                # trong khi 1 doan khac giu 13 pt): CUNG VAI TRO moi chung nhom co - o bang/nhan o rieng, van xuoi rieng.
                if plans[k]["cell"] != plans[bk[0]]["cell"]:
                    continue
                if plans[k]["s_max"] >= 0.88 * plans[bk[0]]["s_max"]:
                    bk.append(k)
                    break
            else:
                buckets.append([k])
        for bk in buckets:
            sizes = sorted(plans[k]["size"] for k in bk)
            # fix45 S2b (do that syn_cjk_zh: 2 doan cung kieu goc 11 pt ra 8.35 va
            # 11.85 pt): nhu trang so (S) - ca nhom kieu dung co NHO NHAT vua cua
            # nhom, san = 70% CO GOC cua kieu (truoc: 75% co LON NHAT da vua ->
            # doan bi ep boi hinh ben duoi giu co rieng, lech 1.42x).
            top = max(plans[k]["s_max"] for k in bk)
            floor = SCAN_STYLE_FLOOR * top
            body = min((s for s in sizes if s >= floor), default=sizes[-1])
            for k in bk:
                p = plans[k]
                if p["size"] < floor:
                    report["warnings"].append(
                        f"Trang {pno + 1} (scan): đoạn {_block_ref(pno, p['g'][0], 'scan')} dịch dài hơn nhiều - "
                        f"chữ nhỏ hơn các đoạn khác ({p['size']:.1f} so với {body:.1f} pt) để không đè bố cục"
                    )
                    continue
                if p["size"] > body:
                    f2 = _fit_prose(p["font"], p["tr"], p["geo"], body)
                    if f2 is not None:
                        p["size"], p["fit"] = body, f2
        # V168-NEXT-4 (LIVE-1 G2 p10 that: doan "Cơ chế:..." 11.3 pt giua cac doan than bai 9.9 pt - ban goc CUNG co
        # chu). s_max moi doan uoc tu muc dong (nhieu, hay cham tran 13 pt) -> nhom co theo s_max (0.88) tach doan nay
        # ra nhom rieng va giu co to hon. Luat chung, SAU buoc nhom: CO THAN BAI = trung vi (theo so dong) co CUOI cua
        # cac doan >= 2 dong; doan >= 2 dong nao co cuoi trong (than bai, 1.18 x than bai] = cung kieu than bai ->
        # HA ve co than bai (chi ha, khong bao gio nang; dong le / tieu de khong dong toi).
        _ws = sorted((p["size"], len(p["g"])) for p in plans if len(p["g"]) >= 2)
        _tot, _acc, _body = sum(n for _s, n in _ws), 0, None
        for _s, n in _ws:
            _acc += n
            if _acc * 2 >= _tot:
                _body = _s
                break
        # 1.6.8.3: co CHU GOC do tu MUC (src_pt) cua cac doan than bai -> doan >= 2 dong co muc goc CUNG co (<= +12%)
        # cung la than bai du s_max uoc tu hop lon hon (hop Lens cao hon chu that: PC G5 p4 doan cuoi 13 pt / than 10.7).
        _bsrc = sorted(p["src_pt"] for p in plans if len(p["g"]) >= 2 and not p["cell"] and p.get("src_pt")
                       and _body and abs(p["size"] - _body) < 0.01)
        _bsrc = _bsrc[len(_bsrc) // 2] if _bsrc else None

        # BUOC DONG (tam -> tam) cua doan = thuoc do co chu on dinh hon muc 2 dong (PC G5 p4: than bai buoc 55 px, doan
        # cuoi 57 px nhung muc do 13 pt vs 11 pt) -> doan van xuoi cung buoc dong than bai (+-10%) = cung co than bai.
        def _pitch_of(g):
            cy = sorted((float(blocks[i]["bbox"][1]) + float(blocks[i]["bbox"][3])) / 2 for i in g)
            d = sorted(b - a for a, b in zip(cy, cy[1:]) if b - a > 0)
            return d[len(d) // 2] if d else None

        _bp = sorted(x for x in (_pitch_of(p["g"]) for p in plans if len(p["g"]) >= 2 and not p["cell"]
                                 and _body and abs(p["size"] - _body) < 0.01) if x)
        _bp = _bp[len(_bp) // 2] if _bp else None
        if _body:
            for p in plans:
                _pp = _pitch_of(p["g"]) if (_bp and not p["cell"]) else None
                _same_ink = bool((_bsrc and p.get("src_pt") and not p["cell"] and p["src_pt"] <= 1.12 * _bsrc)
                                 or (_pp and 0.9 * _bp <= _pp <= 1.1 * _bp))
                if len(p["g"]) >= 2 and _body < p["size"] and (p["size"] <= 1.18 * _body or _same_ink):
                    _f = _fit_prose(p["font"], p["tr"], p["geo"], _body)
                    if _f is not None:
                        p["size"], p["fit"] = _body, _f
                        report["prose_body_clamped"] = report.get("prose_body_clamped", 0) + 1
            report["prose_body_pt"] = round(_body, 2)
        # 1.6.8.2 A1 (PC laneA d_old2 G2 p3 that: o bang cung co goc ra 12.13 / 9.5 / 8.83 pt - o o cot 1 cua bang
        # roi vao nhom co cua doan than bai nen giu 12.13): CUNG VAI TRO o bang -> cung co. Co o bang = trung vi (theo so
        # dong) co cac o bang nhieu dong; o nao LON hon thi HA ve co do neu vua (chi ha, khong bao gio nang; o qua dai can
        # nho hon giu co rieng - co chu nho hon chi khi that su tran).
        _cw = sorted((p["size"], len(p["g"])) for p in plans if all(blocks[i].get("_cell_group") for i in p["g"]))
        if len(_cw) >= 3:
            _ctot, _cacc, _cmed = sum(n for _s, n in _cw), 0, None
            for _s, n in _cw:
                _cacc += n
                if _cacc * 2 >= _ctot:
                    _cmed = _s
                    break
            for p in plans:
                if _cmed and all(blocks[i].get("_cell_group") for i in p["g"]) and p["size"] > _cmed + 0.01:
                    _f = _fit_prose(p["font"], p["tr"], p["geo"], _cmed)
                    if _f is not None:
                        p["size"], p["fit"] = _cmed, _f
                        report["prose_cell_clamped"] = report.get("prose_cell_clamped", 0) + 1
    for p in plans:
        g, size, (lines, bases, extra) = p["g"], p["size"], p["fit"]
        # fix45 S5: chan doan co chu doan (tran goc / tu vua rieng / co chung nhom)
        report.setdefault("prose_plan", []).append(
            {"page": pno + 1, "lines": len(g), "s_max": round(p["s_max"], 2), "own": round(p["size0"], 2),
             "final": round(size, 2), "extra": len(extra or []),
             "src_pt": round(p["src_pt"], 2) if p.get("src_pt") else None, "cell": p.get("cell")})
        if len(g) >= 2 and all(by is None for by in bases):
            # FIXEYE-5 (nhom 9, G5 p3: 2 dong dich de nhau): baseline tung dong uoc RIENG (do tu muc / dinh
            # hop + ascender) - hop OCR tieng Viet cao lech -> 2 dong ke nhau chi cach 7 pt voi chu 12 pt.
            # Khong tang dan du (< 1.08 x co) -> rai DEU giua baseline dong dau va dong cuoi.
            try:
                _asc = min(1.0, float(getattr(p["font"], "ascender", 0.9) or 0.9))
                cand = []
                for i in g:
                    _x0, _y0, _x1, _y1 = blocks[i]["bbox"]
                    _m = _src_baseline_px(blocks[i], img, rules) if img is not None else None
                    cand.append(_m * sy if _m is not None else min(_y0 * sy + _asc * size, _y1 * sy))
                if any(b2 - b1 < 1.08 * size for b1, b2 in zip(cand, cand[1:])):
                    _pt = (cand[-1] - cand[0]) / (len(cand) - 1)
                    if _pt >= 1.08 * size:
                        bases = [cand[0] + k * _pt for k in range(len(g))]
                        report["prose_rebased"] = report.get("prose_rebased", 0) + 1
            except Exception as _e_sil:  # noqa: BLE001 - giu cach cu
                _silent(None, "_cell_keep", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        for i, ln, by in zip(g, lines, bases):
            blocks[i]["_para_text"] = ln
            blocks[i]["_para_size"] = size
            blocks[i]["_para_x1"] = p["r_px"]
            if by is not None:
                blocks[i]["_para_base_y"] = by
        if extra:
            blocks[g[-1]]["_para_extra"] = extra
            report["prose_extra_lines"] = report.get("prose_extra_lines", 0) + len(extra)
        report["prose_groups"] = report.get("prose_groups", 0) + 1
        report.setdefault("prose_sizes", []).append(round(size, 2))
    return {i: blocks[i]["_para_text"] for p in plans for i in p["g"]}


def _ink_free(img, box_px):
    """Vung anh scan (px) KHONG co muc (khong chu / hinh / duong ke): diem toi
    hon nen > 48 muc chiem <= 0.05% va khong cot nao co muc lien 3 diem.
    Nghi ngo / loi -> False (khong dung vung do)."""
    try:
        w, h = img.size
        x0, y0, x1, y1 = (int(round(v)) for v in box_px)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 4 or y1 - y0 < 2:
            return False
        g = img.crop((x0, y0, x1, y1)).convert("L")
        hist = g.histogram()
        n = sum(hist)
        acc, med = 0, 255
        for v in range(256):
            acc += hist[v]
            if acc * 2 >= n:
                med = v
                break
        dark = sum(hist[: max(0, med - 48)])
        if dark <= 0.0005 * n:
            return True
        # fix45 S2 (do that interior_300/interior_200: nhieu hat tieu cua anh
        # scan - diem toi 1-2 px rai rac, 0.16% dien tich vung TRANG - lam MOI
        # vung bi coi la "co muc" -> o bang/dong le/doan khong bao gio duoc
        # viet rong ra cho trong that: "Xét nghiệm" 2.8 pt trong hop chu
        # "Test"). Bo cac hat le (<= 2 px, <= 2x2, khong cat ngang ca vung -
        # net doc/duong ke 1 px cat qua vung van tinh la muc) roi dem lai.
        import numpy as np

        try:
            import cv2
        except Exception:  # noqa: BLE001
            return False
        a = np.asarray(g, dtype=np.int16)
        ink = ((med - a) > 48).astype(np.uint8)
        nlab, _lab, st, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
        hh, ww = ink.shape
        real = 0
        for k in range(1, nlab):
            cx, cy, cw, ch, area = (int(v) for v in st[k])
            speck = area <= 2 and cw <= 2 and ch <= 2 and not (cy == 0 and cy + ch >= hh) \
                and not (cx == 0 and cx + cw >= ww)
            if not speck:
                real += area
        return real <= 0.0005 * n
    except Exception:  # noqa: BLE001
        return False


def _prose_geometry(blocks, g, r_px, sx, sy, img, font):
    """Hinh hoc 1 doan scan (pt): le trai/be rong tung dong goc, buoc dong goc,
    va GIOI HAN DUOI dung duoc cho dong them = dinh vat can gan nhat ben duoi
    (dong OCR khac cot chong nhau, hoac muc tren anh) tru khoang cach doan."""
    lefts = [blocks[i]["bbox"][0] * sx for i in g]
    widths = [max(1.0, (r_px - blocks[i]["bbox"][0]) * sx - 1.0) for i in g]
    tops = [blocks[i]["bbox"][1] * sy for i in g]
    bots = [blocks[i]["bbox"][3] * sy for i in g]
    diffs = sorted(b - a for a, b in zip(tops, tops[1:]))
    pitch = diffs[len(diffs) // 2] if diffs else max(1.0, bots[0] - tops[0]) * 1.3
    gx0 = min(blocks[i]["bbox"][0] for i in g)
    gy1 = max(blocks[i]["bbox"][3] for i in g)
    gs = set(g)
    nxt = None
    for j, o in enumerate(blocks):
        if j in gs or not o.get("bbox"):
            continue
        ox0, oy0, ox1, oy1 = o["bbox"]
        if oy0 < gy1 - 1 or min(r_px, ox1) - max(gx0, ox0) <= 0:
            continue
        nxt = oy0 if nxt is None else min(nxt, oy0)
    page_bot_px = img.size[1] if img is not None else None
    lim_px = nxt if nxt is not None else (page_bot_px * 0.94 if page_bot_px else None)
    room = None
    if lim_px is not None and img is not None:
        # vat can that = dong OCR ben duoi HOAC muc dau tien tren anh (hinh,
        # duong ke, chu OCR bo sot) trong dai ngay duoi doan
        clean_px = _ink_free_bottom(img, gx0, gy1, r_px, lim_px)
        obst = min(lim_px, clean_px) * sy
        # giu >= 60% khoang cach goc toi vat can (va >= buoc-dong-tru-chu,
        # >= 3pt) -> doan khong dinh vao doan duoi, khong cham mieng va cua no
        line_h = sorted(b - a for a, b in zip(tops, bots))[len(g) // 2]
        gap_orig = max(0.0, obst - bots[-1])
        keep = max(0.6 * gap_orig, pitch - line_h, 3.0)
        if obst - keep > bots[-1]:
            room = obst - keep
    return {"lefts": lefts, "widths": widths, "tops": tops, "bots": bots, "pitch": pitch,
            "room": room, "body_left": (lefts[1] if len(lefts) > 1 else lefts[0]),
            "body_w": max(widths[1:] or widths), "asc": min(1.0, float(getattr(font, "ascender", 0.9) or 0.9)),
            "desc": abs(float(getattr(font, "descender", -0.25) or -0.25))}


def _ink_free_bottom(img, x0, y0, x1, y_max):
    """Mep duoi (px) xa nhat ma dai [y0, mep] duoi doan van trang muc."""
    lo, hi = float(y0), float(y_max)
    if not _ink_free(img, (x0, y0 + 1, x1, y0 + 3)):
        return y0
    for _ in range(12):
        mid = (lo + hi) / 2
        if _ink_free(img, (x0, y0 + 1, x1, mid)):
            lo = mid
        else:
            hi = mid
    return lo


def _snap_glyph_edges(img, blocks, rules=None):
    """fix45 S2 (do that cover_300: hop OCR "IMMUNOLOGY" bat dau SAU chu "I" dau
    tien 1 px -> mat na xoa khong phu chu "I" -> con vet doc "|" truoc ban dich,
    truoc va sau S2 deu co). Noi rong hop dong sang trai/phai toi net chu NAM
    SAT mep hop (khe <= 0.12 x cao dong - nho hon dau cach) neu net do: nam gon trong dai dong
    (+-20%), cao >= 40% dong, rong <= 0.8 x cao dong, khong thuoc duong ke bang,
    khong cham hop OCR khac. Toi da 2 net / phia. Tra so hop da noi."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return 0
    try:
        g = np.asarray(img.convert("L"), dtype=np.int16)
    except Exception:  # noqa: BLE001
        return 0
    H, W = g.shape
    boxes = [tuple(float(v) for v in b["bbox"]) for b in blocks]
    n_snap = 0
    for bi, b in enumerate(blocks):
        if b.get("layout_protected") or not (b.get("text") or "").strip():
            continue
        x0, y0, x1, y1 = boxes[bi]
        h = y1 - y0
        if h < 10:
            continue
        gap = 0.12 * h  # khe giua 2 chu cai; dau cach (~0.3 h) -> khong noi (dau dong/bullet)
        band0, band1 = y0 - 0.2 * h, y1 + 0.2 * h
        changed = False
        _txt = (b.get("text") or "").strip()
        for side in (-1, 1):
            # FIXR (R2a muc luc that b03_p009): chi noi sang phia chu dau/cuoi la CHU/SO
            # (net chu bi hop OCR cat 1-2 px). Dong OCR bat dau/ket thuc bang DAU CAU
            # ('. Benh' khi so muc '2' bi bo sot) -> net sat mep la KY TU KHAC chua doc ->
            # KHONG noi (noi vao thi bi xoa nen + viet de => mat so muc khoi trang xuat).
            if not _txt or not (_txt[0] if side < 0 else _txt[-1]).isalnum():
                continue
            for _ in range(2):
                ex = x0 if side < 0 else x1
                cx0 = int(max(0, ex - 1.2 * h)) if side < 0 else int(max(0, ex - 2))
                cx1 = int(min(W, ex + 2)) if side < 0 else int(min(W, ex + 1.2 * h))
                cy0, cy1 = int(max(0, band0 - 2)), int(min(H, band1 + 2))
                if cx1 - cx0 < 3 or cy1 - cy0 < 3:
                    break
                crop = g[cy0:cy1, cx0:cx1]
                med = float(np.median(g[int(y0):int(y1), int(max(0, x0)):int(min(W, x1))])) \
                    if x1 > x0 else float(np.median(crop))
                med = max(med, float(np.percentile(crop, 90)))
                ink = ((med - crop) > 48).astype(np.uint8)
                if rules is not None:
                    try:
                        ink[rules[cy0:cy1, cx0:cx1] > 0] = 0
                    except Exception as _e_sil:  # noqa: BLE001
                        _silent(None, "_snap_glyph_edges", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
                nl, _lab, st, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
                best = None
                for k in range(1, nl):
                    sx0, sy0, sw, sh, area = (int(v) for v in st[k])
                    gx0, gx1 = cx0 + sx0, cx0 + sx0 + sw
                    gy0, gy1 = cy0 + sy0, cy0 + sy0 + sh
                    if area < 6 or sh < 0.4 * h or sw > 0.8 * h:
                        continue
                    if gy0 < band0 or gy1 > band1:
                        continue
                    if side < 0:
                        if not (gx1 <= ex + 1 and ex - gx1 <= gap and gx0 < ex - 1):
                            continue
                    elif not (gx0 >= ex - 1 and gx0 - ex <= gap and gx1 > ex + 1):
                        continue
                    nb = (min(x0, gx0), y0, max(x1, gx1), y1)
                    if any(j != bi and nb[0] < o[2] and o[0] < nb[2] and nb[1] < o[3] and o[1] < nb[3]
                           and not (x0 < o[2] and o[0] < x1 and y0 < o[3] and o[1] < y1)
                           for j, o in enumerate(boxes)):
                        continue
                    if best is None or (gx0 < best[0] if side < 0 else gx1 > best[1]):
                        best = (gx0, gx1)
                if best is None:
                    break
                if side < 0:
                    x0 = float(best[0])
                else:
                    x1 = float(best[1])
                changed = True
        if changed:
            b.setdefault("bbox_ocr", list(b["bbox"]))
            ob = b["bbox"]
            nbx = [x0, y0, x1, y1]
            nbx = [int(round(v)) for v in nbx] if all(isinstance(v, int) for v in ob) else nbx
            b["bbox"] = tuple(nbx) if isinstance(ob, tuple) else list(nbx)
            boxes[bi] = (x0, y0, x1, y1)
            n_snap += 1
    return n_snap


def _fit_prose(font, tr, geo, size):
    """Rai ban dich vao doan o co `size`. Uu tien: (1) dung so dong + baseline
    goc; (2) THEM 1-2 dong vao khoang TRANG that ben duoi (geo['room'], da
    tru khoang cach doan) voi buoc dong = buoc goc, neu khong du thi nen buoc
    dong nhung >= 1.15 x co chu (van doc tot). Tra (lines, baselines|None,
    extra[(text, x_pt, base_y_pt)]) hoac None."""
    n0 = len(geo["widths"])
    lines = _wrap_into_lines(font, tr, geo["widths"], size)
    if lines is not None:
        return lines, [None] * n0, []
    room = geo.get("room")
    if room is None:
        return None
    asc, desc = geo["asc"] * size, geo["desc"] * size
    base0 = geo["tops"][0] + asc
    for add in (1, 2):
        n = n0 + add
        p_need = (room - desc - base0) / (n - 1)
        p = min(geo["pitch"], p_need)
        if p < 1.15 * size:
            continue
        widths = geo["widths"] + [geo["body_w"]] * add
        ls = _wrap_into_lines(font, tr, widths, size)
        if ls is None:
            continue
        bases = [base0 + k * p for k in range(n)]
        extra = [(t, geo["body_left"], by) for t, by in zip(ls[n0:], bases[n0:]) if t]
        return ls[:n0], bases[:n0], extra
    return None


def _cell_rule_sides(rules, bbox_px):
    """1.6.8.2 A1: (co ke ngang ngay TREN, co ke ngang ngay DUOI) cua dong OCR - cung phep do nhu _cell_in_table."""
    if rules is None:
        return False, False
    try:
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox_px)
        h = max(2, y1 - y0)
        H = rules.shape[0]

        def has(a, b_):
            band = rules[max(0, a):max(0, min(H, b_)), max(0, x0):max(0, x1)]
            return band.size > 0 and float((band > 0).any(axis=0).mean()) >= 0.5

        return has(y0 - int(1.2 * h), y0 + 1), has(y1 - 1, y1 + int(1.2 * h))
    except Exception:  # noqa: BLE001
        return False, False


def _vrule_cross(rules, ya, yb):
    """1.6.8.2 A1: co DUONG KE DOC nao cat ngang tron dai hang [ya, yb) (px) o bat ky dau tren trang khong (cot mat na
    co muc >= 90% so hang - ke ngang chi day vai px nen khong bao gio du)."""
    if rules is None:
        return False
    try:
        H = rules.shape[0]
        a, b_ = max(0, int(ya)), min(H, int(yb))
        if b_ - a < 4:
            return False
        band = rules[a:b_, :] > 0
        return bool((band.mean(axis=0) >= 0.9).any())
    except Exception:  # noqa: BLE001
        return False


def _below_table_line(rules, bbox_px):
    """1.6.8.2 A1: dong NGAY DUOI day bang (ke ngang o tren, khong ke ngay duoi), hang cua no KHONG co ke doc nao cat
    qua, con ngay phia tren (hang cuoi cua bang) CO ke doc -> ke doc cua bang dung lai o tren dong -> dong ngoai bang.
    Bang khong ke doc / o bang co ke doc cat qua -> False (giu la o bang nhu cu)."""
    if rules is None:
        return False
    _up, _dn = _cell_rule_sides(rules, bbox_px)
    if not _up or _dn:
        return False
    y0, y1 = float(bbox_px[1]), float(bbox_px[3])
    h = max(2.0, y1 - y0)
    return (not _vrule_cross(rules, y0 + 0.15 * h, y1 - 0.15 * h)) and _vrule_cross(rules, y0 - 2.2 * h, y0 - 1.3 * h)


def _cell_in_table(rules, bbox_px, either=False):
    """Dong OCR nam GIUA 2 duong ke ngang (mat na scan_rules) gan tren va gan
    duoi (<= 1.2 x chieu cao dong) -> la chu trong o bang."""
    if rules is None:
        return False
    try:
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox_px)
        h = max(2, y1 - y0)
        H = rules.shape[0]

        def has(a, b_):
            band = rules[max(0, a):max(0, min(H, b_)), max(0, x0):max(0, x1)]
            return band.size > 0 and float((band > 0).any(axis=0).mean()) >= 0.5

        up, down = has(y0 - int(1.2 * h), y0 + 1), has(y1 - 1, y1 + int(1.2 * h))
        # hang tieu de bang thuong chi co ke DUOI (khong co ke tren)
        return (up or down) if either else (up and down)
    except Exception:  # noqa: BLE001
        return False


# fix45 p3c: chu thich bang/hinh tren trang scan ("Table 4.2 ...", "Figure 3 ...")
_CAPTION_RE = re.compile(r"^(Table|Figure|Fig\.|Box)\s+(\d+(?:[.\-]\d+)*[a-z]?)[.:]?\s+(\S.{2,})$")
_CAPTION_VI = {"table": "Bảng", "figure": "Hình", "fig.": "Hình", "box": "Khung"}
# fix45 S2: nhan chan/dau trang "Page 1", "Page 3 of 300", "p. 12" (en) -> "Trang 1",
# "Trang 3/300" (khuon co dinh, khong qua may dich - so trang khong bao gio sai)
_PAGE_LABEL_RE = re.compile(r"^(?:page|p\.|pg\.?)\s*(\d{1,4})(?:\s*(?:of|/)\s*(\d{1,4}))?$", re.I)


def page_label_vi(text):
    m = _PAGE_LABEL_RE.match((text or "").strip())
    if not m:
        return None
    return f"Trang {m.group(1)}" + (f"/{m.group(2)}" if m.group(2) else "")


def _scan_ref_blocks(blocks):
    """Dong tham chieu co chu cua trang scan: co >= 2 chu cai, khong phai o
    bang doc lai rieng (table_reread). Khong con dong nao -> moi dong."""
    out = [
        bb
        for bb in blocks
        if bb.get("bbox")
        and not bb.get("table_reread")
        and sum(ch.isalpha() for ch in str(bb.get("text") or "")) >= 2
    ]
    return out or [bb for bb in blocks if bb.get("bbox")]


def _cell_room_right(blocks, b, rules, img):
    """Mep phai (px) duoc phep viet cua 1 o bang: truoc o ke ben cung hang
    (0.5 x chieu cao dong) hoac mep phai duong ke ngang; vung mo rong phai
    TRANG muc tren anh goc, khong thi giu hop goc."""
    x0, y0, x1, y1 = b["bbox"]
    h = max(1.0, y1 - y0)
    right = None
    for o in blocks:
        if o is b or not o.get("bbox"):
            continue
        ox0, oy0, ox1, oy1 = o["bbox"]
        if ox0 >= x1 and min(oy1, y1) - max(oy0, y0) > 0.4 * h:
            right = ox0 - 0.5 * h if right is None else min(right, ox0 - 0.5 * h)
    if right is None and rules is not None:
        try:
            yb = int(min(rules.shape[0] - 1, y1 + 0.6 * h))
            row = (rules[max(0, int(y0 - 0.6 * h)):yb + 1, :] > 0).any(axis=0)
            xs = [i for i in range(int(x1), row.shape[0]) if row[i]]
            if xs:
                right = xs[-1] - 0.25 * h
        except Exception:  # noqa: BLE001
            right = None
    if right is None or right <= x1:
        return x1
    if rules is not None:
        # fix45 S2 (do that syn_table: o tieu de "Range (g/L)" -> "Khoảng giá trị
        # (g/L)" 6.1 pt): o ke ben cung hang nam SAU duong ke DOC cua o -> vung
        # mo rong gom ca duong ke -> _ink_free = False -> chu bi ep vao hop chu
        # goc. Chan mep phai tai duong ke doc DAU TIEN ben phai (cot co mat na ke
        # phu >= 60% chieu cao dong) - KHONG bao gio viet qua ke doc.
        try:
            band = rules[max(0, int(y0 + 0.15 * h)):max(0, int(y1 - 0.15 * h)), int(x1) + 1:int(right) + 1] > 0
            if band.size and band.shape[0] >= 2:
                cols = band.mean(axis=0) >= 0.6
                hit = [i for i in range(cols.shape[0]) if cols[i]]
                if hit:
                    right = min(right, int(x1) + 1 + hit[0] - 0.25 * h)
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "_cell_room_right", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        if right <= x1:
            return x1
    if not _ink_free(img, (x1 + 2, y0 + 0.15 * h, right, y1 - 0.15 * h)):
        return x1
    return right


def _ink_rows_height(img, bbox_px, rules=None):
    """(chieu cao, y dinh) px cua dai hang co MUC CHU trong hop OCR (bo diem
    duong ke bang). None neu khong do duoc."""
    try:
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox_px)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        g = np.asarray(img.crop((x0, y0, x1, y1)).convert("L")).astype(np.int16)
        bg = int(np.median(g))
        ink = (bg - g) >= 60
        if rules is not None:
            rm = rules[y0:y1, x0:x1] > 0
            if rm.shape == ink.shape:
                ink &= ~rm
        rows = np.nonzero(ink.sum(axis=1) >= 2)[0]
        if rows.size < 3:
            return None
        return float(rows[-1] - rows[0] + 1), float(y0 + rows[0])
    except Exception:  # noqa: BLE001
        return None


def _drop_specks(ink):
    """fix45 S2b: bo hat nhieu scan (thanh phan lien thong <= 4 px, <= 3x3) khoi
    mat na muc - hat le noi dai chuoi hang muc (do that: dong 33 px -> 36 px)."""
    try:
        import cv2
        import numpy as np

        n, lab, st, _c = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
        if n <= 1:
            return ink
        small = (st[:, cv2.CC_STAT_AREA] <= 4) & (st[:, cv2.CC_STAT_WIDTH] <= 3) & (st[:, cv2.CC_STAT_HEIGHT] <= 3)
        small[0] = False
        return ink & ~small[lab]
    except Exception:  # noqa: BLE001
        return ink


def _rule_rows(s):
    """fix45 S2b: hang (bool) cua dai muc `s` thuoc DUONG KE ngang: co doan muc
    LIEN >= 60% be rong dai (chu luon co khe giua cac net; ke mo/nghieng van
    lien). Them 1 hang ke tren/duoi (vien mo cua ke)."""
    import numpy as np

    w = s.shape[1]
    out = np.zeros(s.shape[0], dtype=bool)
    for r in range(s.shape[0]):
        row = s[r]
        if row.sum() < 0.6 * w:
            continue
        run = best = 0
        for v in row:
            run = run + 1 if v else 0
            best = max(best, run)
        out[r] = best >= 0.6 * w
    grow = out.copy()
    grow[1:] |= out[:-1]
    grow[:-1] |= out[1:]
    return grow


def _line_strips(img, bbox_px, rules=None, max_strips=None):
    """fix45 S2b: do muc 1 dong scan theo DAI DOC hep (rong ~2.5 x cao hop ->
    trang nghieng 0.4 do chi lech ~1 px/dai). Moi dai: bo hat nhieu, bo hang
    duong ke, lay chuoi hang co muc lien (khe <= 3 px) quanh hang dam nhat
    (khong lan sang chu dong ke ben); tra list (dinh_px, baseline_px,
    chan_px, mat_do_max) theo toa do anh. baseline = hang cuoi co mat do
    >= 35% hang dam nhat (chan chu xuong thua khong tinh). [] neu loi."""
    try:
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox_px)
        h = y1 - y0
        if x1 - x0 < 4 or h < 4:
            return []
        pad = int(0.3 * h)
        ya, yb = max(0, y0 - pad), min(H, y1 + pad)
        x0, x1 = max(0, x0), min(W, x1)
        w = max(8, int(2.5 * h))
        if max_strips:
            x1 = min(x1, x0 + max_strips * w)
        g = np.asarray(img.crop((x0, ya, x1, yb)).convert("L")).astype(np.int16)
        ink = (int(np.median(g)) - g) >= 60
        if rules is not None:
            rm = rules[ya:yb, x0:x1] > 0
            if rm.shape == ink.shape:
                ink &= ~rm
        ink = _drop_specks(ink)
        out = []
        for sx0 in range(0, max(1, ink.shape[1] - w // 3), w):
            s = ink[:, sx0:sx0 + w]
            if s.shape[1] < 3:
                continue
            dens = s.sum(axis=1).astype(np.int32)
            dens[_rule_rows(s)] = 0  # hang duong ke (ke ngang, ca vien mo)
            mx = int(dens.max())
            if mx < 3:
                continue
            c = int(np.argmax(dens))
            a = b_ = c
            n = dens.shape[0]
            while any(b_ + k < n and dens[b_ + k] > 0 for k in (1, 2, 3)):
                b_ = max(b_ + k for k in (1, 2, 3) if b_ + k < n and dens[b_ + k] > 0)
            while any(a - k >= 0 and dens[a - k] > 0 for k in (1, 2, 3)):
                a = min(a - k for k in (1, 2, 3) if a - k >= 0 and dens[a - k] > 0)
            core = [r for r in range(c, b_ + 1) if dens[r] >= 0.35 * mx]
            out.append((ya + a, ya + core[-1] + 1, ya + b_ + 1, mx))
        return out
    except Exception:  # noqa: BLE001
        return []


def _line_ink_height(img, bbox_px, rules=None):
    """fix45 S2b: chieu cao (px) tu DINH chu cao/chu hoa toi BASELINE that cua
    dong (phan vi 75 cac dai - chu cao/hoa co o hau het cac dai; chu xuong
    g/p/y chi o vai dai nen KHONG dung chan chu). Truoc day co chu goc = 0.95
    x hop OCR - hop co dem + nghieng trang (interior_300: hop 47 px, chu 34 px
    -> chu dich 1.15x ban goc). None neu khong do duoc."""
    st = _line_strips(img, bbox_px, rules)
    hs = sorted(bs - tp for tp, bs, _bt, _m in st if bs - tp >= 2)
    if not hs:
        return None
    return float(hs[min(len(hs) - 1, int(0.75 * len(hs)))])


def _line_baseline_px(img, bbox_px, rules=None):
    """fix45 S2b: y (px, toa do anh) DUONG CHAN CHU (baseline) that cua dong
    scan, do o phan DAU dong (toi da 3 dai - noi chu dich bat dau viet; trang
    nghieng khong lam lech). Dai co chu xuong dam co the keo baseline xuong,
    khong gi keo len -> lay dai CAO NHAT trong cac dai du muc. Truoc day
    baseline = dinh hop OCR + ascender x co -> hop co dem lam chu dich tut
    xuong, chan chu xuong cham duong ke duoi o bang (interior_200 \"Xét
    nghiệm\"). None neu khong do duoc."""
    st = _line_strips(img, bbox_px, rules, max_strips=3)
    if not st:
        return None
    top = max(m for *_r, m in st)
    return float(min(bs for _tp, bs, _bt, m in st if m >= 0.5 * top))


def _label_row_groups(blocks, exclude=(), rules=None):
    """fix45 S2b: NHOM NHAN CUNG HANG (nhan trong hinh, o bang khong ke...):
    dong ngan (1-5 tu, >= 2 chu cai), khong thuoc doan/tieu de/o bang co ke,
    nam CUNG HANG (chong doc >= 60%), cao hop chenh <= 30%, cach nhau ngang
    >= 1.5 x cao dong -> cung 1 kieu chu goc. Tra {chi_so_dong: id_nhom} (chi
    nhom >= 2 dong). Do that syn_figure: 3 nhan \"Antigen\"/\"B cell\"/\"Plasma
    cell\" ra 2 font + 3 co khac nhau (0.622-0.682)."""
    cand = []
    for i, b in enumerate(blocks):
        t = (b.get("text") or "").strip()
        if i in exclude or not b.get("bbox") or b.get("layout_protected") or not t:
            continue
        if not 1 <= len(t.split()) <= 5 or sum(ch.isalpha() for ch in t) < 2:
            continue
        if _cell_in_table(rules, b["bbox"], either=True):
            continue
        cand.append(i)
    par = {i: i for i in cand}

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    for a_i, i in enumerate(cand):
        ax0, ay0, ax1, ay1 = blocks[i]["bbox"]
        for j in cand[a_i + 1:]:
            bx0, by0, bx1, by1 = blocks[j]["bbox"]
            ha, hb = max(1.0, ay1 - ay0), max(1.0, by1 - by0)
            if max(ha, hb) > 1.3 * min(ha, hb):  # ("Antigen" co chu xuong, "B cell" khong)
                continue
            if min(ay1, by1) - max(ay0, by0) < 0.6 * min(ha, hb):
                continue
            gap = max(bx0 - ax1, ax0 - bx1)
            if gap < 1.5 * max(ha, hb):
                continue
            par[find(i)] = find(j)
    comp = {}
    for i in cand:
        comp.setdefault(find(i), []).append(i)
    out = {}
    for k, mem in comp.items():
        if len(mem) >= 2:
            for i in mem:
                out[i] = min(mem)
    return out


def _free_room_right(img, blocks, b):
    """fix45 S2b: mep phai (px) duoc phep viet cua 1 nhan: chi vao NEN TRONG
    THAT ben phai (khong muc, khong net ve/khung hinh), toi da nua khoang cach
    toi dong ke ben cung hang; dung truoc muc dau tien 0.3 x cao dong. Khong
    co cho trong -> giu mep hop goc."""
    try:
        x0, y0, x1, y1 = b["bbox"]
        h = max(1.0, y1 - y0)
        W = img.size[0]
        nxt = None
        for o in blocks:
            if o is b or not o.get("bbox"):
                continue
            ox0, oy0, ox1, oy1 = o["bbox"]
            if ox0 >= x1 and min(oy1, y1) - max(oy0, y0) > 0.3 * h:
                nxt = ox0 if nxt is None else min(nxt, ox0)
        lim = (x1 + 0.5 * (nxt - x1)) if nxt is not None else W * 0.97
        b0, b1 = y0 + 0.1 * h, y1 - 0.1 * h
        if lim <= x1 + 0.6 * h or not _ink_free(img, (x1 + 2, b0, x1 + 2 + 0.5 * h, b1)):
            return x1
        lo, hi = x1 + 2 + 0.5 * h, float(lim)
        if _ink_free(img, (x1 + 2, b0, hi, b1)):
            lo = hi
        else:
            for _ in range(12):
                mid = (lo + hi) / 2
                if _ink_free(img, (x1 + 2, b0, mid, b1)):
                    lo = mid
                else:
                    hi = mid
        return max(float(x1), lo - (0.3 * h if lo < lim else 0.0))
    except Exception:  # noqa: BLE001
        return b["bbox"][2]


def _free_room_left(img, blocks, b):
    """fix45 S2b: nhu _free_room_right nhung sang TRAI: mep trai (px) xa nhat
    ma vung [mep, x0) la NEN TRONG THAT (dung truoc muc 0.3 x cao dong, toi da
    nua khoang cach toi dong ke ben trai cung hang / le 3% trang)."""
    try:
        x0, y0, x1, y1 = b["bbox"]
        h = max(1.0, y1 - y0)
        W = img.size[0]
        prv = None
        for o in blocks:
            if o is b or not o.get("bbox"):
                continue
            ox0, oy0, ox1, oy1 = o["bbox"]
            if ox1 <= x0 and min(oy1, y1) - max(oy0, y0) > 0.3 * h:
                prv = ox1 if prv is None else max(prv, ox1)
        lim = (x0 - 0.5 * (x0 - prv)) if prv is not None else W * 0.03
        b0, b1 = y0 + 0.1 * h, y1 - 0.1 * h
        if lim >= x0 - 0.6 * h or not _ink_free(img, (x0 - 2 - 0.5 * h, b0, x0 - 2, b1)):
            return x0
        lo, hi = x0 - 2 - 0.5 * h, float(lim)  # lo = da biet trong; hi = muc tieu
        if _ink_free(img, (hi, b0, x0 - 2, b1)):
            lo = hi
        else:
            for _ in range(12):
                mid = (lo + hi) / 2
                if _ink_free(img, (mid, b0, x0 - 2, b1)):
                    lo = mid
                else:
                    hi = mid
        return min(float(x0), lo + (0.3 * h if lo > lim else 0.0))
    except Exception:  # noqa: BLE001
        return b["bbox"][0]


def _line_bold_normalized(img, bbox, rules, page_stem, page_gh):
    """fix45 S2b: xac nhan dong IN DAM theo than doc CHIA CHIEU CAO CHU (khong
    tuyet doi): nhan sans thuong 11 pt tren trang serif 10.5 pt co than doc
    5.5 px vs 4.1 px (line_is_bold -> \"dam\") nhung ty le than/cao chu 0.219 =
    than bai 0.196 x 1.12 -> KHONG dam; tieu de dam that 1.46. True/False,
    None neu khong do duoc (giu ket qua cu)."""
    try:
        import cv2
        import numpy as np

        from .scan_rules import BOLD_STEM_RATIO, _stroke_runs

        if not page_stem or not page_gh:
            return None
        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 10 or y1 - y0 < 6:
            return None
        gray = np.asarray(img.crop((x0, y0, x1, y1)).convert("L")).copy()
        if rules is not None:
            gray[rules[y0:y1, x0:x1] > 0] = 255
        _mode = cv2.THRESH_BINARY if float(np.median(gray)) < 110 else cv2.THRESH_BINARY_INV
        _t, ink = cv2.threshold(gray, 0, 255, _mode + cv2.THRESH_OTSU)
        hr, _vr = _stroke_runs(ink > 0, y1 - y0)
        if hr.size < 30:
            return None
        _n, _lab, st, _c = cv2.connectedComponentsWithStats((ink > 0).astype(np.uint8), 8)
        hh = st[1:, 3][st[1:, 3] >= 0.3 * (y1 - y0)]
        if hh.size < 2:
            return None
        rel = (float(hr.mean()) / float(np.median(hh))) / (float(page_stem) / float(page_gh))
        return rel >= 0.92 * BOLD_STEM_RATIO
    except Exception:  # noqa: BLE001
        return None


def _vertical_room_pt(blocks, b, text, img, sy, rules=None):
    """fix45 S2b: co chu LON NHAT (pt) de chu dich `text` dat tai baseline that
    cua dong `b` ma dinh dau (mu chu hoa co dau) khong cham dong ben tren va
    chan chu (chu xuong / dau nang) khong cham dong ben duoi (chong ngang)."""
    x0, y0, x1, y1 = b["bbox"]
    h = max(1.0, y1 - y0)
    base = _src_baseline_px(b, img, rules) or y1
    above = below = None
    for o in blocks:
        if o is b or not o.get("bbox"):
            continue
        ox0, oy0, ox1, oy1 = o["bbox"]
        if min(ox1, x1 + 2 * h) - max(ox0, x0 - 2 * h) <= 0:
            continue
        if oy1 <= y0 + 0.2 * h:
            above = oy1 if above is None else max(above, oy1)
        elif oy0 >= y1 - 0.2 * h:
            below = oy0 if below is None else min(below, oy0)
    et, eb = _text_ink_extent(text)
    lim = 28.0
    top_px = above if above is not None else 0
    lim = min(lim, (base - top_px - 2) * sy / max(et, 0.3))
    if eb > 0.05:
        bot_px = below if below is not None else (img.size[1] if img is not None else base + 4 * h)
        lim = min(lim, (bot_px - base - 2) * sy / eb)
    return max(MIN_FONT_SIZE, lim)


def _label_group_style(img, blocks, members, opts, page_serif):
    """fix45 S2b: (dam, chan) CHUNG cua 1 nhom nhan cung hang - da so phieu cac
    dong do duoc (line_is_bold + xac nhan theo co / line_is_serif); khong do
    duoc -> kieu mac dinh cua trang."""
    bolds, serifs = [], []
    try:
        from .scan_rules import line_is_bold, line_is_serif

        rm = opts.get("_page_rules")
        for k in members:
            bb = blocks[k]["bbox"]
            if opts.get("_scan_stem"):
                v = bool(line_is_bold(img, bb, opts["_scan_stem"], rm, opts.get("_scan_glyph_h")))
                if v and _line_bold_normalized(img, bb, rm, opts["_scan_stem"], opts.get("_scan_glyph_h")) is False:
                    v = False
                bolds.append(v)
            s_ = line_is_serif(img, bb, rm)
            if s_ is not None:
                serifs.append(bool(s_))
    except Exception as _e_sil:  # noqa: BLE001
        _silent(None, "_label_group_style", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    bold = bool(bolds) and sum(bolds) * 2 > len(bolds)
    serif = (sum(serifs) * 2 > len(serifs)) if serifs else bool(page_serif)
    return bold, serif


# ------------------------------------------------------------------ fix45 S5: dam / nghieng trang scan
# Do that (S5, GT tu bo sinh trang bench + bo kiem chung 7 ho font x 2 dpi, 418
# dong): (1) DAM = be rong net doc theo KHOI LUONG MUC (tong do toi / so doan cat,
# chi doan <= 0.3 em - bat bien voi mo 200/300 dpi, khac than doc dem pixel cu bi
# mo lam day 1-2 px) chia CO CHU GOC (em): chu thuong 0.062-0.097 em, chu dam
# 0.097-0.149 em -> nguong 0.098; them chan tuong doi >= 1.2 x net than bai cua
# trang (trang scan dam/muc loe: than bai khong bao gio thanh dam). (2) NGHIENG =
# do xien lam cac cot muc sac nhat (chu dung 0 +-0.025, nghieng that 0.175-0.25) +
# do loi sac net >= 1.05. (3) Co chan / khong chan tung dong KHONG du tin cay
# (line_is_serif dung 140/322 dong kiem chung) -> giu cach cu (theo trang).
SCAN_BOLD_WH_EM = 0.098
SCAN_BOLD_REL = 1.2
SCAN_ITALIC_SLANT = 0.12
SCAN_ITALIC_GAIN = 1.05


def _line_style_features(img, b, sy, rules=None, page_fg=None):
    """fix45 S5: dac trung kieu chu 1 dong scan (luu b['_sty_f']): wh = be rong net
    doc / em, slant = do xien tot nhat, gain = do sac cot o do xien do / o 0,
    w = trong so (so doan cat). None neu dong qua nho / khong do duoc."""
    if "_sty_f" in b:
        return b["_sty_f"]
    f = None
    try:
        import cv2
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in b["bbox"])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 >= 10 and y1 - y0 >= 6:
            g8 = np.asarray(img.crop((x0, y0, x1, y1)).convert("L")).copy()
            if rules is not None:
                g8[rules[y0:y1, x0:x1] > 0] = 255
            inv = float(np.median(g8)) < 110
            _mode = cv2.THRESH_BINARY if inv else cv2.THRESH_BINARY_INV
            _t, ink = cv2.threshold(g8, 0, 255, _mode + cv2.THRESH_OTSU)
            n, lab, st, _c = cv2.connectedComponentsWithStats((ink > 0).astype(np.uint8), 8)
            keep = np.zeros(n, bool)
            keep[1:] = st[1:, 4] > 4  # bo hat nhieu
            ink = keep[lab]
            gray = g8.astype(np.float64)
            if inv:
                gray = 255.0 - gray
            bg, fg = float(np.percentile(gray, 90)), float(np.percentile(gray, 3))
            if page_fg is not None:
                fg = min(fg, (255.0 - page_fg) if inv else page_fg)
            em_px = max(1.0, _src_line_pt(b, img, sy, rules) / sy)
            if bg - fg >= 40 and int(ink.sum()) >= 60:
                d = np.clip((bg - gray) / (bg - fg), 0, 1)
                ml = max(2, int(round(0.3 * em_px)))
                a = np.pad(ink.astype(np.int8), ((0, 0), (1, 1)))
                df = np.diff(a, axis=1)
                rs, cs = np.nonzero(df == 1)
                _re, ce = np.nonzero(df == -1)
                L = ce - cs
                ok = (L >= 1) & (L <= ml)
                if int(ok.sum()) >= 10:
                    cd = np.cumsum(np.pad(d, ((0, 0), (1, 0))), axis=1)
                    mass = float((cd[rs[ok], ce[ok]] - cd[rs[ok], cs[ok]]).sum())
                    wh = mass / int(ok.sum()) / em_px
                    # do xien: cot muc sac nhat khi bu xien (x' = x - s*(baseline - y))
                    ys, xs = np.nonzero(ink)
                    hh = ink.shape[0]
                    base = _src_baseline_px(b, img, rules)
                    by = (hh - 1) if base is None else max(0, min(hh - 1, int(round(base - y0))))
                    best_s, best_v, v0 = 0.0, -1.0, None
                    for s_ in np.round(np.arange(-0.40, 0.4001, 0.025), 3):
                        xp = np.round(xs - s_ * (by - ys)).astype(np.int64)
                        c = np.bincount(xp - xp.min()).astype(np.float64)
                        v = float((c * c).sum())
                        if s_ == 0.0:
                            v0 = v
                        if v > best_v:
                            best_s, best_v = float(s_), v
                    f = {"wh": wh, "slant": best_s, "gain": best_v / max(v0 or best_v, 1e-9), "w": float(ok.sum()),
                         # 1.6.8.2 A2: be day NET (px) = trung vi do dai doan cat ngang (chu dam ~2x chu thuong cung trang)
                         "run": float(np.median(L[ok]))}
    except Exception:  # noqa: BLE001 - khong do duoc -> None (kieu thuong)
        f = None
    b["_sty_f"] = f
    return f


SCAN_BOLD_RUN_WH_REL = 1.1  # 1.6.8.3: kem dieu kien net (run) - wh chi can ro hon than bai
SCAN_BOLD_RUN_REL = 1.6  # 1.6.8.2 A2: net (px) >= 1.6 x net than bai cung trang (+ wh >= 1.2 x) -> dam


def _style_decide(feats, body_wh=None, body_run=None):
    """fix45 S5: (dam, nghieng) CHUNG cho 1 nhom dong (doan / hang tieu de bang /
    tieu de / nhom nhan) - gop dac trung co trong so (khong bo phieu tung dong:
    1 o nhieu do lech khong lam ca hang lech). (None, None) neu khong do duoc."""
    fs = [f for f in feats if f]
    if not fs:
        return None, None
    w = sum(f["w"] for f in fs) or 1.0
    wh = sum(f["wh"] * f["w"] for f in fs) / w
    sl = sum(f["slant"] * f["w"] for f in fs) / w
    gn = sum(f["gain"] * f["w"] for f in fs) / w
    thr = SCAN_BOLD_WH_EM
    if body_wh:
        thr = max(thr, SCAN_BOLD_REL * float(body_wh))
    bold = wh >= thr
    if not bold and body_wh and body_run:
        # 1.6.8.2 A2 (PC laneA d_old2 G2 p3 that: tieu de muc so 4 (chu HOA, dam) dam trong ban goc ra chu thuong - wh 0.088 <
        # nguong tuyet doi 0.098 vi em uoc tu muc bi phong to boi dau chu HOA; net ngang 8 px vs than bai 4 px; dong thuong
        # nhieu nhat (1 dong than bai) wh 0.080 net 4 px): them bang chung NET TUONG DOI cua chinh trang - CHI them dam.
        rs = [f for f in fs if f.get("run")]
        if rs:
            wr = sum(f["w"] for f in rs) or 1.0
            run = sum(f["run"] * f["w"] for f in rs) / wr
            # 1.6.8.3 (PC G2_p3, Lens: tieu de so 4 mat dam): wh 0.0879 vs 1.2 x than bai 0.0733 = 0.0880 - le 0.0001;
            # khung dong Lens lam than bai wh nhich 1 % la lat ket qua. Net doc la bang chung chinh (8 px vs 4.5 px);
            # wh chi can ro hon than bai (>= 1.1 x) de khong bat nham dong than bai net day (than bai wh ~1.0 x).
            bold = run >= SCAN_BOLD_RUN_REL * float(body_run) and wh >= SCAN_BOLD_RUN_WH_REL * float(body_wh)
    return bold, (sl >= SCAN_ITALIC_SLANT and gn >= SCAN_ITALIC_GAIN)


def _assign_scan_styles(img, blocks, prose, title_groups, rules, sy, report=None):
    """fix45 S5 (MAJOR-6): gan b['_scan_bi'] = (dam, nghieng) cho moi dong scan, MOT
    quyet dinh cho ca khoi: doan van (prose), tieu de nhieu dong (cung co), hang
    o bang (cung dai doc), nhom nhan cung hang; con lai tung dong. Net than bai
    tham chieu = trung vi cac dong doan van (>= 3 dong), khong co -> chi nguong
    tuyet doi (bia sach: da so dong la dam)."""
    import numpy as np

    g = np.asarray(img.convert("L"))
    dark = g[g < 128]
    page_fg = float(np.percentile(dark, 5)) if dark.size > 1000 else None
    pw = [i for grp in prose for i in grp]
    body = sorted(f["wh"] for f in (_line_style_features(img, blocks[i], sy, rules, page_fg) for i in pw) if f)
    body_wh = body[len(body) // 2] if len(body) >= 3 else None
    _bruns = sorted(f["run"] for f in (_line_style_features(img, blocks[i], sy, rules, page_fg) for i in pw) if f and f.get("run"))
    body_run = _bruns[len(_bruns) // 2] if len(_bruns) >= 3 else None
    units, used = [], set()
    for grp in prose:
        units.append(list(grp))
    for grp in title_groups:
        sub, ph = [], None
        for i in grp:
            if i in used:
                continue
            h = max(1.0, blocks[i]["bbox"][3] - blocks[i]["bbox"][1])
            if ph is not None and not (0.9 <= h / ph <= 1.11) and sub:
                units.append(sub)
                sub = []
            sub.append(i)
            ph = h
        if sub:
            units.append(sub)
    for u in units:
        used.update(u)
    try:
        lab = _label_row_groups(blocks, used, rules)
    except Exception:  # noqa: BLE001
        lab = {}
    bylab = {}
    for i, k in lab.items():
        bylab.setdefault(k, []).append(i)
    for u in bylab.values():
        units.append(u)
        used.update(u)
    rest = [i for i, b in enumerate(blocks) if i not in used and b.get("bbox") and (b.get("text") or "").strip()]
    cells = [i for i in rest if _cell_in_table(rules, blocks[i]["bbox"], either=True)]
    rows = []
    for i in sorted(cells, key=lambda k: blocks[k]["bbox"][1]):
        y0, y1 = blocks[i]["bbox"][1], blocks[i]["bbox"][3]
        for r in rows:
            ry0, ry1 = r[1], r[2]
            if min(y1, ry1) - max(y0, ry0) > 0.5 * min(y1 - y0, ry1 - ry0):
                r[0].append(i)
                break
        else:
            rows.append([[i], y0, y1])
    for r in rows:
        units.append(r[0])
        used.update(r[0])
    units += [[i] for i in rest if i not in used]
    nb = ni = 0
    for u in units:
        bold, ital = _style_decide([_line_style_features(img, blocks[i], sy, rules, page_fg) for i in u], body_wh, body_run)
        if bold is None:
            continue
        for i in u:
            blocks[i]["_scan_bi"] = (bool(bold), bool(ital))
        nb += len(u) if bold else 0
        ni += len(u) if ital else 0
    if report is not None:
        s = report.setdefault("scan_style", {"bold_lines": 0, "italic_lines": 0, "units": 0})
        s["bold_lines"] += nb
        s["italic_lines"] += ni
        s["units"] += len(units)
    return body_wh


def _src_baseline_px(b, img, rules=None):
    """fix45 S2b: baseline that (px) cua dong `b` (_line_baseline_px), chi nhan
    khi nam trong nua duoi hop OCR; luu b['_src_base_px'] (0 = khong do duoc)."""
    if "_src_base_px" in b:
        return b["_src_base_px"] or None
    v = None
    try:
        x0, y0, x1, y1 = b["bbox"]
        if img is not None:
            m = _line_baseline_px(img, b["bbox"], rules)
            if m is not None and y0 + 0.45 * (y1 - y0) <= m <= y1 + 0.1 * (y1 - y0):
                v = float(m)
    except Exception:  # noqa: BLE001
        v = None
    b["_src_base_px"] = v or 0
    return v


def _src_line_pt(b, img, sy, rules=None):
    """fix45 S2b: CO CHU GOC (pt) cua 1 dong scan uoc tu chieu cao MUC that
    (_line_ink_height + mat chu cua dong: chu hoa/chu cao/chu xuong/CJK), khong
    tu hop OCR (hop co dem + nghieng). Khong do duoc -> uoc tu hop nhu cu.
    Ket qua luu vao b['_src_pt'] (moi dong do 1 lan)."""
    if b.get("_src_pt"):
        return float(b["_src_pt"])
    x0, y0, x1, y1 = b["bbox"]
    box_pt = (y1 - y0) * sy
    est = None
    if img is not None:
        ih = _line_ink_height(img, b["bbox"], rules)
        # muc hop le: >= 25% hop (khong phai vet) va khong cao hon hop qua 10%
        if ih is not None and 0.25 * (y1 - y0) <= ih <= 1.1 * (y1 - y0):
            # dinh->baseline = 0.72 em (co chu hoa/chu cao), 0.53 em (chi chu
            # thap), chu Han 0.92 em (chu Han dung tren baseline)
            t = b.get("text") or ""
            r = 0.92 if _CJK_CHAR_RE.search(t) else (0.72 if _ASC_RE.search(t) else 0.53)
            # 1.6.8.6 (do lai font doan 2 dong nhieu dau): dong chu thuong
            # nhieu dau tieng Viet co muc cao hon han (dinh dau ~0.80 em +
            # dau nang ~0.14 em) - dung ty le 0.53/0.72 cu uoc co chu to
            # hon that ~1,3 lan. Chi ap khi dong co chu co dau va khong co
            # chu hoa/chu cao (tranh doi cac dong thuong da dung).
            import unicodedata as _ud

            if (not _CJK_CHAR_RE.search(t) and not _ASC_RE.search(t)
                    and any(ch.isalpha() and _ud.decomposition(ch) for ch in t)):
                _top, _bot = _text_ink_extent(t)
                r = max(r, _top + _bot)
            est = max(MIN_FONT_SIZE, min(28.0, ih * sy / r))
    if est is None:
        est = _scan_line_metrics(b.get("text"), box_pt)[0]
    b["_src_pt"] = round(float(est), 3)
    return float(est)


_INK_DESC = set("gjpqyQ,;()[]{}|/µçşţ")
_INK_DOT = set("ạặậẹệịọộợụựỵẠẶẬẸỆỊỌỘỢỤỰỴ")
_INK_CAPACC = set("ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐƠƯẢẤẦẨẪẮẰẲẴẺẼẾỀỂỄỈỎỐỒỔỖỚỜỞỠỦỨỪỬỮỲỶỸ")


def _text_ink_extent(text):
    """(dinh, chan) muc cua chuoi theo em (DejaVu Sans, uoc tu nhom chu):
    chu hoa co dau ~0.93, chu cao/hoa/so ~0.73, chu thap co dau ~0.78, chi
    chu thap ~0.55; chan: chu xuong ~0.24, dau nang ~0.14, con lai ~0.02."""
    t = text or ""
    import unicodedata

    top, bot = 0.55, 0.02
    for ch in t:
        if ch in _INK_CAPACC:
            top = max(top, 0.93)
        elif ch.isupper() or ch.isdigit() or ch in "bdfhklt'\"!?%&#@$()[]{}/|":
            top = max(top, 0.76)
        elif ch.isalpha() and unicodedata.decomposition(ch):
            top = max(top, 0.80)
        if ch in _INK_DESC:
            bot = max(bot, 0.24)
        elif ch in _INK_DOT:
            bot = max(bot, 0.14)
    return top, bot


def _transparent_unchanged(img, patch_png, rect_px, rules=None):
    """fix45 p3b: mieng va (PNG) -> RGBA, TRONG SUOT o diem duong ke bang
    (mat na scan_rules) da ve lai = pixel goc. Do that wintest interior_200: duong ke ve lai tu anh OCR
    (phong 1.5x) roi in lai o 200 dpi bi nhat 133-198 muc (>=128 = "mat");
    Trong suot -> hien DUNG pixel duong ke cua anh nen goc (do phan giai
    goc). Loi -> PNG cu."""
    try:
        import cv2
        import numpy as np

        pt = cv2.imdecode(np.frombuffer(patch_png, np.uint8), cv2.IMREAD_COLOR)
        if pt is None:
            return patch_png
        W, H = img.size
        ox0, oy0, ox1, oy1 = (int(round(float(v))) for v in rect_px)
        ox0, oy0, ox1, oy1 = max(0, ox0), max(0, oy0), min(W, ox1), min(H, oy1)
        if (oy1 - oy0, ox1 - ox0) != pt.shape[:2]:
            return patch_png
        orig = cv2.cvtColor(np.asarray(img.crop((ox0, oy0, ox1, oy1)).convert("RGB")), cv2.COLOR_RGB2BGR)
        # CHI diem duong ke: trong suot o diem "khong doi" (ngoai net chu) da
        # thu va HONG - anh nen goc (200 dpi) co vien chu rong hon mat na
        # tinh tren anh OCR phong 1.5x -> vien den bao quanh moi chu (do that
        # p3b/scan/t3/interior_200_out_100.png).
        keep = np.zeros(pt.shape[:2], bool)
        if rules is not None:
            rm = rules[oy0:oy1, ox0:ox1] > 0
            if rm.shape == keep.shape:
                # diem duong ke da ve lai = pixel goc (+-2 do ma hoa) -> trong suot
                keep |= rm & (np.abs(pt.astype(np.int16) - orig).max(axis=2) <= 2)
        if not keep.any():
            return patch_png
        a = np.where(keep, 0, 255).astype(np.uint8)
        ok, enc = cv2.imencode(".png", np.dstack([pt, a]))
        return enc.tobytes() if ok else patch_png
    except Exception:  # noqa: BLE001
        return patch_png


def _progress_detail(progress, done, total, step, i=0, n=0):
    """1.6.8.3 N4a (giao dien lane A <-> lane B, UNDERSTAND_1683 muc 1): tien do CHI TIET khi xuat.
    Goi progress(done, total, detail={"step", "i", "n"}); cb cu chi nhan 2 doi so (TypeError) -> progress(done, total).
    step: "pic" (chu trong hinh i/n tren trang), "ocr" (Lens doc trang), "page" (dung trang), "save" (kiem + ghi file).
    Ngoai le khac tu cb (LayoutExportCancelled, cong tam dung) NOI LEN - khong nuot. Goi o ranh gioi hinh/trang (khong giu
    khoa / tai nguyen ngoai)."""
    try:  # 1.6.8.3: vi tri hien tai cho su kien mat mang (engine_plan.emit: net_paused / net_retry / offline_backup)
        from . import engine_plan as _ep

        if step == "pic":
            _ep.set_context(page=int(done) + 1, pages=int(total), picture=int(i), pictures=int(n))
        elif step in ("ocr", "page"):
            _ep.set_context(page=int(i or done + 1), pages=int(n or total), picture=None, pictures=None)
    except Exception:  # noqa: BLE001
        pass
    if not progress:
        return
    try:
        progress(done, total, detail={"step": step, "i": int(i), "n": int(n)})
    except TypeError as e:
        if "detail" not in str(e) and "argument" not in str(e):
            raise
        progress(done, total)


def _offline_scope(translator, name, arg):
    """1.6.8.3 R6 (user 2026-12-11 10:08 "chỉ google dịch là mỗi google dịch thôi"): Chi online -> KHONG import / mo
    pham vi bo dich offline (offline_mt.pair_scope / variant_scope); che do khac -> nhu cu."""
    import contextlib

    try:
        if config.offline_disabled(getattr(translator, "settings", None) or {}):
            return contextlib.nullcontext()
        from . import offline_mt as _om

        return getattr(_om, name)(arg)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-INT-02", f"offline scope {name}: {type(e).__name__}: {e}")
        return contextlib.nullcontext()


def _ocr_failed_rects_pt(opts, sx, sy, page_w=None, page_h=None, margin=2.0):
    """FIXP-FIN: vung OCR hong (bbox pixel anh) -> khung pt tren trang (+ le an toan). Loi -> []."""
    out = []
    for r in opts.get("_ocr_failed_regions") or ():
        try:
            bb = r.get("bbox") if isinstance(r, dict) else r
            x0, y0, x1, y1 = (float(v) for v in bb[:4])
            rc = fitz.Rect(x0 * sx - margin, y0 * sy - margin, x1 * sx + margin, y1 * sy + margin)
            if page_w is not None:
                rc &= fitz.Rect(0, 0, page_w, page_h)
            if not rc.is_empty:
                out.append(rc)
        except Exception:  # noqa: BLE001
            continue
    return out


def _figure_code_label(text):
    try:
        from .layout_hybrid import figure_code_label

        return figure_code_label(text)
    except Exception:  # noqa: BLE001
        return False


def _scan_figure_kept_translations(blocks, outcome, translator, src, dst, glossary, specialty, report, pno):
    """V168-NEXT-7 (b): nhan chu trong hinh scan KHONG ve lai an toan duoc (giu anh goc) -> van DICH (user 2026-12-04
    07:42) va tra {li: ['<goc> → <dich>']} de ghi vao ghi chu vang cua nhan. 2 dong cua 1 nhan xep chong dich CA CUM 1
    lan (ghi o ca 2 dong). Bo qua: so, ma (MC1), rac net ve, cong thuc. Khong doi chu OCR."""
    from .layout_hybrid import _stacked_pair

    kept = [i for i, b in enumerate(blocks)
            if outcome.get(i) == "protected" and b.get("layout_protected") == "figure" and b.get("bbox")
            and (b.get("text") or "").strip() and not is_number_only((b.get("text") or "").strip())
            and not _figure_code_label(b.get("text")) and not _ocr_figure_junk((b.get("text") or "").strip(), b.get("conf"))]
    units, used = [], set()
    for i in sorted(kept, key=lambda k: (float(blocks[k]["bbox"][1]), float(blocks[k]["bbox"][0]))):
        if i in used:
            continue
        u = [i]
        while True:
            nxt = [k for k in kept if k not in used and k not in u and _stacked_pair(blocks[u[-1]], blocks[k])]
            if not nxt or len(u) >= 3:
                break
            u.append(min(nxt, key=lambda k: float(blocks[k]["bbox"][1])))
        used.update(u)
        units.append(u)
    out = {}
    for u in units:
        st = " ".join((blocks[k].get("text") or "").strip() for k in u)
        tr = _translate_one(translator, st, src, dst, glossary, specialty, report, f"Trang {pno + 1}: nhan hinh")
        tr = " ".join(str(tr or "").split())
        if not tr:
            continue
        for k in u:
            out[k] = [f"{st} → {tr}"]
        report["figure_labels_note_tr"] = report.get("figure_labels_note_tr", 0) + 1
    return out


SCAN_ROT90_TOL = 12.0  # do: dong Lens lech <= 12 do so voi doc dung (+-90) -> viet xoay 90


def _scan_rot90(b):
    """1.6.8.3: dong Lens doc dung (angle ~ -90 = chu chay tu duoi len; ~ +90 = tu tren xuong) va khung cao > 1,5 rong
    -> goc xoay cho insert_textbox (90 / 270); khong -> 0."""
    try:
        a = float(b.get("lens_angle") or 0.0)
        x0, y0, x1, y1 = b["bbox"][:4]
        if (y1 - y0) < 1.5 * max(1.0, x1 - x0):
            return 0
        if abs(a + 90.0) <= SCAN_ROT90_TOL:
            return 90
        if abs(a - 90.0) <= SCAN_ROT90_TOL:
            return 270
    except Exception:  # noqa: BLE001
        return 0
    return 0


def _clean_rot_patch(clean, img, bb, out, rules):
    """1.6.8.3 (profile PC P6 bia Roitt: xoa net 1 dong chu DOC mat 40 s - lam mo Gauss voi sigma theo CHIEU DAI dong):
    xoay vung dong 90 do thanh dong NGANG, xoa net bang dung ham cua dong thuong (sigma theo be day chu), xoay lai."""
    import io

    import numpy as np
    from PIL import Image as _Im

    W, H = img.size
    th = max(1.0, min(bb[2] - bb[0], bb[3] - bb[1]))
    m = int(th * 0.6) + 16
    L, T = max(0, int(min(bb[0], out[0])) - m), max(0, int(min(bb[1], out[1])) - m)
    R, B = min(W, int(max(bb[2], out[2])) + m + 1), min(H, int(max(bb[3], out[3])) + m + 1)
    if R <= L or B <= T:
        return None
    sub = img.crop((L, T, R, B))
    w = R - L

    def _r(q):  # toa do trong sub -> sau khi xoay nguoc chieu kim dong ho 90 do (PIL rotate(90, expand))
        a0, b0, a1, b1 = q[0] - L, q[1] - T, q[2] - L, q[3] - T
        return (b0, w - a1, b1, w - a0)

    prot = None
    if rules is not None:
        try:
            prot = np.ascontiguousarray(np.rot90(np.asarray(rules)[T:B, L:R]))
        except Exception:  # noqa: BLE001
            prot = None
    res = clean(sub.rotate(90, expand=True), _r(bb), _r(out), protect=prot)
    if res is None:
        return None
    pim = _Im.open(io.BytesIO(res[0])).rotate(-90, expand=True)
    buf = io.BytesIO()
    pim.save(buf, "PNG")
    return buf.getvalue(), res[1]


def _scan_draw_rot90(page, img, b, trans, sx, sy, dst, opts, report, pno, rot):
    """Viet ban dich XOAY trong dung dai goc cua dong doc dung (trang scan). Xoa net chu goc (inpaint nhu dong thuong),
    co chu vua dai (be dai dai = chieu dai dong chu). Tra khung pt da xoa/ve hoac None (khong vua -> KHONG xoa gi)."""
    x0, y0, x1, y1 = [float(v) for v in b["bbox"][:4]]
    cover = fitz.Rect(x0 * sx - 1, y0 * sy - 1, x1 * sx + 1, y1 * sy + 1) & page.rect
    if cover.is_empty or cover.width < 4 or cover.height < 8:
        log_event("INFO", "E-LAY-01", f"Trang {pno + 1}: dong xoay khung qua nho {tuple(round(v) for v in cover)}",
                  {"page": pno + 1})
        return None
    spec = resolve_font(dst, True, False, False)
    font = make_font(spec)
    run_len, thick = cover.height, cover.width
    base = max(6.0, min(72.0, thick * 0.78))
    # 1 dong chu chay doc: co = min(78 % be day dai, vua chieu dai dai); thu viet nhap (dry-run) la thuoc do cuoi.
    try:
        _tl = max(1e-3, font.text_length(trans, fontsize=1.0))
    except Exception:  # noqa: BLE001
        _tl = max(1e-3, 0.6 * len(trans))
    size = min(base, (run_len - 4) / _tl)
    _lh = None
    rc = -1.0
    r = None

    def _rect_for(sz):
        # chu xoay: be rong o chu (theo chieu chay chu) = chieu cao dai; can giua 2 chieu.
        # rotate=90: chu chay tu duoi len, "dau dong" (mep tren o chu) ben TRAI -> dem le trai; rotate=270: nguoc lai
        pad = max(0.0, (thick - sz * 1.2) / 2)
        return fitz.Rect(cover.x0 + (pad if rot == 90 else 0), cover.y0, cover.x1 - (pad if rot == 270 else 0), cover.y1)

    # 1.6.8.3 (PC P4 bia Roitt: thu nhap tren khung KHAC khung that (+2 pt) -> thu nhap vua, viet that KHONG vua ->
    # dai goc da xoa ma khong co chu = MAT CHU): thu nhap DUNG khung, DUNG goc xoay, tren trang nhap cung kich thuoc.
    sdoc = fitz.open()
    spg = sdoc.new_page(width=page.rect.width, height=page.rect.height)
    try:
        while size >= max(4.0, SHRINK_FLOOR * base):
            _lh = _leading_for(dst, size)
            for _cand in (_rect_for(size), cover):
                try:
                    rc = spg.insert_textbox(_cand, trans, fontsize=size, fontname=spec["fontname"],
                                            fontfile=spec["fontfile"], align=1, rotate=rot, lineheight=_lh)
                except Exception:  # noqa: BLE001
                    rc = -1.0
                if rc >= 0:
                    r = _cand
                    break
            if rc >= 0:
                break
            size *= 0.9
    finally:
        sdoc.close()
    if rc < 0:
        log_event("INFO", "E-LAY-01", f"Trang {pno + 1}: dong xoay khong vua (dai {run_len:.0f}x{thick:.0f} pt, co cuoi "
                  f"{size:.1f}): {trans[:40]!r}", {"page": pno + 1})
        return None
    _patch = None
    if opts.get("ocr_inpaint", True):
        from .ocr_inpaint import clean_line_patch

        _patch = _clean_rot_patch(clean_line_patch, img, (x0, y0, x1, y1),
                                  (cover.x0 / sx, cover.y0 / sy, cover.x1 / sx, cover.y1 / sy), opts.get("_page_rules"))
    if _patch is not None:
        bg = _patch[1]
        page.insert_image(cover, stream=_transparent_unchanged(
            img, _patch[0], (cover.x0 / sx, cover.y0 / sy, cover.x1 / sx, cover.y1 / sy), opts.get("_page_rules")),
            overlay=True)
        _ipp = report.setdefault("inpainted_by_page", {})
        _ipp[pno] = _ipp.get(pno, 0) + 1
        report["inpainted_lines"] = report.get("inpainted_lines", 0) + 1
    else:
        bg = _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
        page.draw_rect(cover, color=bg, fill=bg, overlay=True)
    col = _scan_text_color(img, (x0, y0, x1, y1), bg, report)
    rc = page.insert_textbox(r, trans, fontsize=size, fontname=spec["fontname"], fontfile=spec["fontfile"], color=col,
                             align=1, rotate=rot, lineheight=_lh)
    if rc < 0:  # khong the xay ra (thu nhap dung khung) - van bao, khong im lang
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: dong xoay viet that khong vua (rc {rc:.1f})", {"page": pno + 1})
    log_event("INFO", "E-LAY-01", f"Trang {pno + 1}: dong chu xoay {rot} do viet xoay trong dai goc (co {size:.1f})",
              {"page": pno + 1})
    return cover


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
    _rt = set()
    try:
        _rows = ocr_row_anchored(blocks, exclude=_in_group)  # FIXEYE-3: muc luc / bang so -> tung dong
        _rt = ocr_row_table(blocks, exclude=set(_in_group) | _rows, rules=opts.get("_page_rules"))
        if _rt:  # FIXEYE-4 RC10: bang khong co cot so (ABO, ten bo the) -> tung dong
            report["scan_table_lines"] = report.get("scan_table_lines", 0) + len(_rt)
            _rows = set(_rows) | _rt
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-TR-01", f"Do dong theo hang loi: {type(e).__name__}: {e}")
        _rows = set()
    if _rows:
        report["scan_row_lines"] = report.get("scan_row_lines", 0) + len(_rows)
    _prose = []
    _cells, _stk = [], []  # PREP-11: mac dinh (ban ghi Word trang scan doc loai don vi)
    # fix45 S2: ban goc Trung/Nhat (khong dau cach) -> ban dich co dau cach (vi,
    # en...) van gop doan theo KY TU (truoc day: dich tung dong, cau bi cat giua,
    # dong dich dai bi ep 4.5 pt). Thai/Lao/Khmer/Myanmar/Han goc giu nhu cu.
    _src_l = str(src or "").lower()
    _cjk_src = _src_l.startswith(("zh", "zt", "ja"))
    if opts.get("ocr_para_group", True) and not rtl and not str(dst or "").lower().startswith(_NO_SPACE_DST) \
            and (_cjk_src or not _src_l.startswith(_NO_SPACE_DST + ("ko",))):
        # FIXEYE F3: chu 1 O BANG xuong nhieu dong -> dich ca o 1 lan (khong dich manh tung dong).
        # Gop o TRUOC doan van: doan van khong duoc cat ngang 1 o (dong dau o le ra ngoai nhom).
        _cells = []
        if opts.get("ocr_cell_group", True):
            try:
                _cells = ocr_cell_groups(blocks, opts.get("_page_rules"), exclude=set(_in_group) | _rows)
            except Exception as e:  # noqa: BLE001 - khong gop duoc -> nhu cu
                log_event("WARNING", "E-TR-01", f"Gop o bang scan loi: {type(e).__name__}: {e}")
                _cells = []
        try:  # V168-NEXT-5c G-1: phan loai vung TRUOC khi gom doan
            classify_scan_regions(blocks, title_idx=_in_group,
                                  table_idx=set(_rows) | {i for g in _cells for i in g},
                                  page_h=(img.size[1] if hasattr(img, "size") else None))
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-TR-01", f"Phan loai vung scan loi: {type(e).__name__}: {e}")
        _prose = ocr_prose_groups(blocks, exclude=set(_in_group) | _rows | {i for g in _cells for i in g},
                                  rules=opts.get("_page_rules"), cjk=_cjk_src)
        try:
            # nhan truc hinh ('Tiêm' / 'lần 1') bi ocr_row_table coi la 'hang bang khong cot so' -> van xet
            _stk = ocr_stacked_label_groups(blocks, exclude=set(_in_group) | (set(_rows) - set(_rt or ()))
                                            | {i for g in _cells for i in g} | {i for g in _prose for i in g})
            if _stk:
                _rows = set(_rows) - {i for g in _stk for i in g}
                _prose = list(_prose) + _stk
                report["scan_stacked_labels"] = report.get("scan_stacked_labels", 0) + len(_stk)
        except Exception as e:  # noqa: BLE001 - khong gop duoc -> tung dong nhu cu
            log_event("WARNING", "E-TR-01", f"Gop nhan xep chong loi: {type(e).__name__}: {e}")
        if _cells:
            try:
                # o co dong tin cay thap / dong so-only van gop (ca o 1 don vi); dong tin cay thap ->
                # ca o giu goc + to vang (khong dich manh)
                for _g in _cells:
                    if not all(_ocr_conf_ok(blocks[i]) for i in _g):
                        # FIXEYE-5 (nhom 2, G2 p3 / G5 p4 that: ca o giu goc vi 1 dong nghi ngo): o van
                        # DICH ca o; DUNG dong tin cay thap duoc TO VANG DAM (khong giu goc ca o).
                        for i in _g:
                            if not _ocr_conf_ok(blocks[i]):
                                blocks[i]["_cell_lowconf"] = True
                        report["scan_cell_lowconf"] = report.get("scan_cell_lowconf", 0) + 1
                _prose = list(_prose) + [g for g in _cells if not blocks[g[0]].get("_group_failed")]
                _cell_kept = [g for g in _cells if blocks[g[0]].get("_group_failed")]
                report["scan_cell_groups"] = report.get("scan_cell_groups", 0) + len(_cells)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-TR-01", f"Gop o bang scan loi: {type(e).__name__}: {e}")
                _cell_kept = []
        else:
            _cell_kept = []
    else:
        _cell_kept = []
    for _g in _prose:  # FIXEYE-5 nhom 3/4: dong tin cay thap trong doan -> dich cung doan + to vang dam
        for _i in _g:
            if not _ocr_conf_ok(blocks[_i]):
                blocks[_i]["_cell_lowconf"] = True
    _in_prose = {i for g in _prose for i in g} | {i for g in _cell_kept for i in g}
    # FIXP (luat user 21:47/21:56): DON VI giu goc tren trang scan = nhom tieu de / doan van /
    # dong le (dung don vi dich). Ghi khung pt tung don vi cho chot cuoi trang; don vi nam
    # trong vung giu goc (opts["_dnh_keep"]) -> KHONG xoa, KHONG viet: giu nguyen anh goc
    # dung vung do, bao rieng tung doan, phan con lai van dich (ban dich da co duoc dung lai).
    _dnh_units = [list(g) for g in ocr_title_groups(blocks)] + [list(g) for g in _prose] + [
        list(g) for g in _cell_kept] + [
        [li] for li in range(len(blocks)) if li not in _in_group and li not in _in_prose]
    # PREP-11 (xuat Word trang scan): LOAI tung don vi, cung thu tu voi _dnh_units - CHI GHI, khong doi xu ly
    _cset = {tuple(g) for g in _cells} | {tuple(g) for g in _cell_kept}
    _sset = {tuple(g) for g in _stk}
    _dnh_kinds = ["title"] * len(ocr_title_groups(blocks)) + [
        ("cell" if tuple(g) in _cset else "label" if tuple(g) in _sset else "prose") for g in _prose] + [
        "cell"] * len(_cell_kept) + [
        ("row" if li in _rows else "line") for li in range(len(blocks))
        if li not in _in_group and li not in _in_prose]
    _dnh_plan, _dnh_skip = [], {}
    if blocks and any("region_type" not in b for b in blocks):  # G-1: moi dong co loai vung (ca khi tat gop doan)
        classify_scan_regions(blocks, title_idx=_in_group, table_idx=set(_rows),
                              page_h=(img.size[1] if hasattr(img, "size") else None))
    _dnh_kr = [(fitz.Rect(r[:4]), (r[4] if len(r) > 4 else "overlap")) for r in (opts.get("_dnh_keep") or ())]
    # FIXP-FIN (FIXR R6, luat user 21:47/21:56): vung OCR hong (ocr_page res["failed_regions"], toa do
    # ANH) -> giu nguyen anh goc DUNG vung do: khong xoa nen, khong viet chu dich vao (don vi cham vung
    # -> giu goc), chot cuoi trang kiem 0 pixel doi trong vung (_dnh_prot), bao rieng vung, khong 100%.
    _fr_pt = _ocr_failed_rects_pt(opts, sx, sy, page_w=page.rect.width, page_h=page.rect.height)
    for _uk, _u in enumerate(_dnh_units):
        try:
            _ub = fitz.Rect()
            for _i in _u:
                _bx = blocks[_i]["bbox"]
                _ub |= fitz.Rect(_bx[0] * sx, _bx[1] * sy, _bx[2] * sx, _bx[3] * sy)
        except Exception:  # noqa: BLE001
            continue
        if _ub.is_empty or not any((blocks[_i].get("text") or "").strip() for _i in _u):
            continue
        _dnh_plan.append({"block": {"bbox": tuple(_ub)}, "rect": None,
                          "kind": _dnh_kinds[_uk] if _uk < len(_dnh_kinds) else "line",
                          "src": [(blocks[_i].get("text") or "").strip() for _i in _u],
                          # G-1: giu loai vung + chi so DONG GOC (khong xoa dong goc khi gom doan)
                          "region_type": blocks[_u[0]].get("region_type") or "BODY_TEXT",
                          "line_ids": [int(_i) for _i in _u],
                          "lines": [[round(blocks[_i]["bbox"][0] * sx, 2), round(blocks[_i]["bbox"][1] * sy, 2),
                                     round(blocks[_i]["bbox"][2] * sx, 2), round(blocks[_i]["bbox"][3] * sy, 2)]
                                    for _i in _u]})
        _c = fitz.Point((_ub.x0 + _ub.x1) / 2, (_ub.y0 + _ub.y1) / 2)
        _w = next((w for r, w in _dnh_kr if _c in r), None)
        if _w is None and any(_ub.intersects(_fr) for _fr in _fr_pt):
            # FIXP-FIN: don vi cham vung OCR hong -> viet vao se de len chu CHUA DOC duoc cua vung do
            _w = "overlap"
        if _w is not None:
            for _i in _u:
                _dnh_skip[_i] = (_w, _u[0])
    report.setdefault("_dnh_plan", {})[pno] = _dnh_plan
    _pf_forms = _ScanForms([(b.get("text") or "") for b in blocks])  # PMT-10
    _pf = [
        " ".join((blocks[i].get("text") or "").strip() for i in g) for g in ocr_title_groups(blocks)
    ] + [
        _join_prose([(blocks[i].get("text") or "").strip() for i in g], forms=_pf_forms) for g in _prose
    ] + [
        (b.get("text") or "").strip()
        for li, b in enumerate(blocks)
        if li not in _in_group and li not in _in_prose
        and (b.get("text") or "").strip()
        and not is_number_only((b.get("text") or "").strip())
        and _ocr_conf_ok(b)
    ]
    _prefetch_page(translator, _pf, src, dst, glossary, specialty)
    pre_trans = _translate_title_groups(
        blocks, translator, src, dst, glossary, specialty, report, pno
    )
    if opts.get("ocr_match_font_style", True) and img is not None:
        # fix45 S5 (MAJOR-6): dam / nghieng cua ban goc, 1 quyet dinh cho ca khoi
        try:
            _assign_scan_styles(img, blocks, _prose, ocr_title_groups(blocks), opts.get("_page_rules"), sy, report)
        except Exception as e:  # noqa: BLE001 - khong do duoc -> kieu cu (thuong / do theo dong)
            log_event("WARNING", "E-TR-01", f"Do kieu chu dam/nghieng scan loi: {type(e).__name__}: {e}")
    if _prose:
        try:
            pre_trans.update(
                _layout_prose_groups(
                    blocks, _prose, translator, src, dst, glossary, specialty, report, pno,
                    sx, sy, page.rect.width, img=img, serif=bool(opts.get("_scan_serif")),
                    rules=opts.get("_page_rules"),
                )
            )
        except Exception as e:  # noqa: BLE001 - khong gop duoc -> dich tung dong nhu cu
            log_event("WARNING", "E-TR-01", f"Gop doan scan loi - dich tung dong: {type(e).__name__}: {e}")
    _rules_cache = {}  # duong ke bang theo vung (chi trong trang nay)
    # fix45 p3b: trang y khoa (chuyen nganh y / >= 3 thuat ngu y khoa) -> tieu
    # de cot bang xet nghiem dich theo tu dien (MEDICAL_TABLE_HEADERS)
    _med_hdr = {}

    def _cover_vi(_t):  # thay bang medical.book_title_eponym_vi neu nap duoc
        return None

    if str(dst or "").lower().startswith("vi") and str(src or "").lower()[:2] in ("en", "au", ""):
        try:
            from .medical import MEDICAL_TABLE_HEADERS, detect_medical_terms
            from .medical import book_title_eponym_vi as _cover_vi
            from .medical import compose_table_cell as _cell_compose
            from .medical import table_cell_template as _cell_tpl
            from .medical import table_cell_term as _cell_term
            from .medical import table_header_vi as _hdr_vi

            _dm = detect_medical_terms(" ".join((bb.get("text") or "") for bb in blocks))
            if specialty == "medical" or len(_dm["terms"]) + len(_dm["abbrs"]) >= 3:
                _med_hdr = MEDICAL_TABLE_HEADERS
        except Exception:  # noqa: BLE001
            _med_hdr = {}
    _deferred_text = []  # fix45 p3b: chu doan viet sau cung (tren moi mieng va)
    _deferred_li = []  # FIX-F9b (C1/C2): dong OCR (li) cua tung muc _deferred_text (song song)
    _drawn = {}  # FIX-F9b: li -> [(Rect chu DA VE that, chuoi da ve)] (to vang len chu da ve, kiem bat bien)
    _cov_of = {}  # 1.6.8.3: li -> [vung da xoa/ve] -> khung "da viet" cua don vi giu goc (chot DNH khoanh dung khoi)
    _trans_of = {}  # FIX-F9b (e): li -> ban dich da dung (so sanh giong goc khong dau)
    _outcome = {}  # fix45 p3c: ket qua tung dong (dem do phu dich theo trang)
    # fix45 S2b: nhom nhan cung hang -> CUNG font + CUNG co (min vua, san 70%)
    try:
        _lab_gid = _label_row_groups(blocks, _in_group | _in_prose, opts.get("_page_rules"))
    except Exception:  # noqa: BLE001
        _lab_gid = {}
    # nhom tieu de IN HOA (ocr_title_groups) cung la 1 kieu -> cung co
    # (moi CO CHU goc trong nhom = 1 kieu rieng: nhom gop qua tu noi "OF" co the
    # co 2 co chu - dong 15 pt khong bi keo theo dong 19 pt va nguoc lai)
    _title_gid = {}
    for g in ocr_title_groups(blocks):
        _sub, _ph = 0, None
        for i in g:
            _h = max(1.0, blocks[i]["bbox"][3] - blocks[i]["bbox"][1])
            if _ph is not None and not (0.9 <= _h / _ph <= 1.11):
                _sub += 1
            _ph = _h
            _title_gid[i] = ("t", g[0], _sub)
    _lab_style = {}
    _label_defer = {}  # chi so trong _deferred_text -> (id_nhom, co_toi_da)
    _lo_cov = []  # V168-NEXT-6 (G-10): MOI vung da xoa/ve tren trang (pt)
    _cleaned_rects = []  # FIXEYE-5: vung dong DA xoa/ve (pt) - vung dong sau khong dan lai muc goc len do
    for li, b in enumerate(blocks):
        sref = _block_ref(pno, li, "scan")
        text = (b.get("text") or "").strip()
        if li in _dnh_skip:
            # FIXP: don vi giu goc (chot do no harm) -> anh goc nguyen, lop chu vo hinh de tim kiem
            if text:
                report["skipped_blocks"] += 1
                report["failure_reasons"]["khong_vua_khung"] += 1
                _invisible_text(page, b, text, sx, sy)
                # 1.6.8.3 (steer 20:37: moi khoi giu goc tren bia PHAI vang): dong giu goc -> TO VANG DAM tai cho
                _kb = b["bbox"]
                _kdet = None
                if _dnh_skip[li][1] == li:
                    # luat chu tren hinh: giu goc + vang + BAN DICH trong ghi chu (1 lan dich / don vi giu goc)
                    _utxt = " ".join((blocks[_j].get("text") or "").strip() for _j in sorted(_dnh_skip)
                                     if _dnh_skip[_j][1] == li and (blocks[_j].get("text") or "").strip())
                    try:
                        _ktr = _translate_one(translator, _utxt, src, dst, glossary, specialty, report,
                                              f"Trang {pno + 1}: {sref}")
                        if _ktr and _ktr.strip() and _ktr.strip() != _utxt:
                            _kdet = [f"Bản dịch: {_ktr.strip()}"]
                    except Exception as _e_kt:  # noqa: BLE001 - khong dich duoc -> van vang, khong ghi chu dich
                        if type(_e_kt).__name__ == "LensWaitStopped":
                            raise
                _flag_add(report, pno, (_kb[0] * sx, _kb[1] * sy, _kb[2] * sx, _kb[3] * sy), "kept", detail=_kdet)
                if _dnh_skip[li][1] == li:
                    from .warn_i18n import wmsg

                    report["warnings"].append(f"Trang {pno + 1} (scan): " + wmsg(
                        "pt_dnh_block", why=wmsg("pt_dnh_why_" + _dnh_skip[li][0]), ref=sref))
            continue
        if text and b.get("layout_protected"):
            # Vung hinh / cong thuc / trang tri (mo hinh bo cuc): KHONG xoa,
            # KHONG viet de - giu nguyen anh goc, chi them lop chu VO HINH
            # (tim kiem/sao chep van duoc). Cong thuc tinh nhu duong trang
            # text (cong_thuc); hinh/trang tri nhu bo loc net ve (bao rieng).
            if b["layout_protected"] == "formula":
                report["skipped_blocks"] += 1
                report["failure_reasons"]["cong_thuc"] += 1
            _invisible_text(page, b, text, sx, sy)
            _outcome[li] = "protected"
            continue
        if not text or is_number_only(text) or (not _ocr_conf_ok(b) and _value_unit_only(text)):
            # fix45 p3c: o so lieu + don vi tin cay thap ("500-1500 /uL" conf 46,
            # interior_300) - khong co chu de dich, giu anh goc, khong tinh loi OCR
            if text:
                _outcome[li] = "number"
            report["skipped_blocks"] += 1
            continue
        if not _ocr_conf_ok(b) and not (b.get("_cell_lowconf") and li in pre_trans):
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
            elif (_med_hdr and _hdr_vi(text)
                  and _cell_in_table(opts.get("_page_rules"), b["bbox"], either=True)):
                trans = _hdr_vi(text)
                report["table_headers_glossary"] = report.get("table_headers_glossary", 0) + 1
            elif (_med_hdr and _cell_tpl(text)
                  and _cell_in_table(opts.get("_page_rules"), b["bbox"], either=True)):
                # fix45 p3c: o "<muc do> in <tinh trang>" (Low in HIV infection)
                # -> khuon co dinh "Thấp khi nhiễm HIV" (may dich dao nghia)
                _lead, _cond = _cell_tpl(text)
                _cv = _cell_term(_cond)
                if _cv is None:
                    _cv = _translate_one(translator, _cond, src, dst, glossary, specialty, report,
                                         f"Trang {pno + 1}: {sref}")
                trans = _cell_compose(_lead, _cv)
                if not trans:
                    raise RuntimeError("o bang: khong ghep duoc ban dich")
                report["table_cells_template"] = report.get("table_cells_template", 0) + 1
            elif (str(dst or "").lower().startswith("vi") and not b.get("_group_failed")
                  and _CAPTION_RE.match(text)):
                # fix45 p3c (do that syn_table, OPUS that): "Table 4.2 Reference
                # ranges of serum immunoglobulins in adults" -> "Bảng tham chiếu
                # 4.2 phạm vi..." (so bang chen giua cau, sai trat tu). Dich RIENG
                # phan chu thich, ghep "Bảng 4.2 <chu thich>".
                _cm = _CAPTION_RE.match(text)
                _cv = _translate_one(translator, _cm.group(3), src, dst, glossary, specialty, report,
                                     f"Trang {pno + 1}: {sref}")
                if not _cv or not _cv.strip():
                    raise RuntimeError("chu thich bang/hinh: ban dich trong")
                _cv = _cv.strip()
                trans = f"{_CAPTION_VI[_cm.group(1).lower()]} {_cm.group(2)} {_cv[:1].upper()}{_cv[1:]}"
                report["captions_template"] = report.get("captions_template", 0) + 1
            elif str(dst or "").lower().startswith("vi") and page_label_vi(text):
                trans = page_label_vi(text)
                report["page_labels_template"] = report.get("page_labels_template", 0) + 1
            elif src == "en" and dst == "vi" and _cover_vi(text):
                # fix45 p3c (do that bia sach thu nghiem, OPUS that): dong "BAKER AND
                # HOLLOWAY'S ESSENTIALS OF" (ten tac gia + loai sach + "of", chu de o
                # dong duoi) -> may dich bo / sai ("nhà nguyện và hào quang") ->
                # giu tieng Anh. Mau ten sach: ten rieng giu nguyen.
                trans = _cover_vi(text)
                report["cover_title_template"] = report.get("cover_title_template", 0) + 1
            elif b.get("_group_failed"):
                # fix45 p3b: ca doan/tieu de bi tu choi -> KHONG dich manh dong
                _ge = RuntimeError(f"[{b['_group_failed']}] doan/tieu de bi tu choi - giu ca doan goc")
                _ge.online_rejected = bool(b.get("_group_online_rejected"))
                raise _ge
            else:
                trans = _translate_one(
                    translator, text, src, dst, glossary, specialty, report, f"Trang {pno + 1}: {sref}"
                )
        except Exception as e:
            failed = True
            # V-raw: warning cho user chi mang MA LOI (classify_exception),
            # KHONG nhung raw exception (traceback/duong dan) ra hop
            # loi/bao cao. Chi tiet day du ghi vao log de chan doan.
            _code = b.get("_group_failed") or classify_exception(e)[0]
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
            _note_online_rejected(report, e)
        _para = "_para_size" in b and li in pre_trans
        if not failed and (not trans or not trans.strip()) and not _para:
            failed = True
            report["warnings"].append(
                f"Trang {pno + 1} (scan): bản dịch trống - giữ nguyên dòng gốc: {sref}"
            )
            report["failure_reasons"]["loi_dich"] += 1
        is_fallback = failed
        x0, y0, x1, y1 = b["bbox"]
        _rot = _scan_rot90(b) if not is_fallback and trans and trans.strip() else 0
        if _rot:
            # 1.6.8.3 (bia Roitt PC 2026-12-11: "ESSENTIALS" doc DUNG bi ve NGANG trong hop nen lon de len logo ->
            # E-IMAGE-DAMAGED -> 14 lan dung lai + giu goc CA TRANG): dong xoay ~90 do -> viet ban dich XOAY trong
            # DUNG dai goc (1 lan, khong chia doi); khong vua -> giu goc dong do + vang + ban dich trong ghi chu.
            _rr = _scan_draw_rot90(page, img, b, trans, sx, sy, dst, opts, report, pno, _rot)
            if _rr is not None:
                _lo_cov.append(fitz.Rect(_rr))
                _cov_of.setdefault(li, []).append(fitz.Rect(_rr))
                _drawn.setdefault(li, []).append((fitz.Rect(_rr), trans))
                report["translated_blocks"] += 1
                report["rotated_lines_drawn"] = report.get("rotated_lines_drawn", 0) + 1
                # vang len dong xoay da ve -> chi KHUNG vang (o vang dac / patch nen se che mat chu xoay vua ve)
                _rdp = report.setdefault("_rot_drawn", {}).setdefault(pno, [])
                if tuple(_rr) not in _rdp:
                    _rdp.append(tuple(_rr))
                _outcome[li] = "translated"
                _trans_of[li] = trans
                continue
            report["skipped_blocks"] += 1
            report["failure_reasons"]["khong_vua_khung"] += 1
            _invisible_text(page, b, text, sx, sy)
            _flag_add(report, pno, (x0 * sx, y0 * sy, x1 * sx, y1 * sy), "kept", style="hlpic",  # o vang DAC ca dai doc
                      detail=[f"Bản dịch: {trans.strip()}"])
            report["warnings"].append(f"Trang {pno + 1} (scan): dòng chữ xoay không viết vừa bản dịch - giữ nguyên "
                                      f"dòng gốc (tô vàng, bản dịch trong ghi chú): {sref}")
            continue
        if not is_fallback:
            try:
                _x1t = _ink_tail_x1(img, (x0, y0, x1, y1), [o.get("bbox") for o in blocks if o is not b])
                if _x1t > x1:
                    x1 = _x1t
                    report["ink_tail_ext"] = report.get("ink_tail_ext", 0) + 1
            except Exception as _e_sil:  # noqa: BLE001 - khong do duoc -> khung OCR nhu cu
                _silent(None, "_cover_vi", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        if b.get("_lead_dash_px") and str(trans or "").lstrip()[:1] in ("-", "\u2013", "\u2014", "\u2022", "+", "*"):
            # ban dich DA bat dau bang dau gach (Google/ban ghi tra kem '—', G2 p2 PC 06/12) -> xoa pixel + khung nhu cu (tranh '– —')
            _dpx = b.pop("_lead_dash_px")
            x0 = min(float(x0), float(_dpx[0]) - 1)
            b["bbox"] = [x0] + [float(v) for v in b["bbox"]][1:]
            report["lead_dash_kept"] = max(0, report.get("lead_dash_kept", 0) - 1)
        cover = fitz.Rect(x0 * sx - 2, y0 * sy - 2, x1 * sx + 2, y1 * sy + 2)
        if b.get("_lead_dash_px"):
            # V168-NEXT-6 (G-10): gach dau dong ma chu OCR khong co -> KHONG xoa (giu pixel goc dau gach)
            cover.x0 = max(cover.x0, float(b["_lead_dash_px"][2]) * sx + 0.5)
        _y0c = y0  # V168-NEXT-6: dinh vung xoa (ke ca dau thanh nam tren hop OCR)
        _dmarks = []
        if opts.get("scan_leftover_ink", True) and not is_fallback:
            try:
                from .leftover_ink import diacritic_marks_above

                _dmarks = diacritic_marks_above(img, (x0, y0, x1, y1), [o.get("bbox") for o in blocks if o is not b],
                                                opts.get("_page_rules"))
                _dy = min(m[1] for m in _dmarks) if _dmarks else None
                if _dy is not None and _dy < y0:
                    _y0c = _dy - 1
                    cover.y0 = min(cover.y0, _y0c * sy - 1)
                    report["diacritic_cover_ext"] = report.get("diacritic_cover_ext", 0) + 1
            except Exception as _e_sil:  # noqa: BLE001
                _silent(None, "_dia_above", _e_sil, quiet=False)
        # PREP-8 N20: vung XOA (khong doi khung xep chu / co chu) khong lan vao khung chu dong ke ben
        _nbb = [o.get("bbox") for o in blocks if o is not b]
        # fix45 p3c (do that interior_200: "500-1500 /uL" -> "500-1500 / uL" chi
        # khac dau cach -> bi ve lai bang font khac giua cac o so giu anh goc):
        # so sanh BO HET dau cach.
        _same = (not is_fallback and not _para
                 and re.sub(r"\s+", "", trans) == re.sub(r"\s+", "", text))
        if is_fallback or _same:
            # fix45 ("do no harm", hoc tu VI-Translate): dich chua duoc thi
            # KHONG che hinh va KHONG go lai chu OCR len trang (chu OCR co the
            # sai) - giu nguyen anh goc, chi them lop chu VO HINH de van tim
            # kiem/sao chep duoc. Doan nay duoc dem la chua dich + tu dich lai.
            # Ban dich giong het goc (ten nguoi, nha xuat ban): khong can ve
            # lai - anh goc da dung, chi them lop chu vo hinh, tinh la DA DICH.
            report["translated_blocks" if _same else "skipped_blocks"] += 1
            if _same:
                _outcome[li] = "same"
                _trans_of[li] = trans
            if not _same:
                # fix45 p3b: MOI dong giu tieng goc duoc liet ke (trang co dong
                # nay = CHUA dich 100%)
                report.setdefault("kept_original", []).append(
                    {"page": pno + 1, "ref": sref, "text": text,
                     "reason": "group" if b.get("_group_failed") else "line"})
            try:
                _ispec = resolve_font(_script_lang_of_text(text), False)
                _ifs = max(4.0, min(28.0, cover.height * 0.7))
                # Lop chu vo hinh phai nam TRONG khung dong (va trong trang):
                # dong dai co chu cao -> co chu theo chieu cao lam chu tran ra
                # ngoai le phai (kiem chung sau xuat bao E-OUT-CANVAS).
                _ifs = _invisible_fs(text, _ispec, _ifs, max(1.0, min(cover.x1, page.rect.x1) - cover.x0 - 2))
                page.insert_text(
                    fitz.Point(cover.x0 + 2, cover.y1 - max(1.0, cover.height * 0.25)),
                    text,
                    fontsize=_ifs,
                    fontname=_ispec["fontname"],
                    fontfile=_ispec["fontfile"],
                    render_mode=3,
                )
            except Exception as _e_sil:  # noqa: BLE001
                _silent(None, "_cover_vi", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
            continue
        x0, y0, x1, y1 = b["bbox"]
        base = max(8.0, min(28.0, cover.height * 0.85))
        if rtl and not is_fallback:
            trans = reshape_for_display(trans, dst)
        # Font: ban dich dung font dich; fallback (text goc) dung font
        # cua ngon ngu GOC.
        _bold = False
        _ital = False
        if b.get("_scan_bi") is not None and not is_fallback:
            # fix45 S5 (MAJOR-6): kieu dam/nghieng do theo khoi muc (_assign_scan_styles),
            # cung 1 quyet dinh cho ca doan / hang bang / tieu de / nhom nhan
            _bold, _ital = b["_scan_bi"]
        elif opts.get("_scan_stem") and not ("_para_size" in b and li in pre_trans) and "_sty_f" not in b:
            try:
                from .scan_rules import line_is_bold

                _bold = line_is_bold(img, b["bbox"], opts["_scan_stem"], opts.get("_page_rules"),
                                     opts.get("_scan_glyph_h"))
                if _bold and _line_bold_normalized(img, b["bbox"], opts.get("_page_rules"), opts["_scan_stem"],
                                                   opts.get("_scan_glyph_h")) is False:
                    _bold = False  # fix45 S2b: chu lon hon/sans - than doc day vi CO, khong vi dam
            except Exception:  # noqa: BLE001
                _bold = False
        _serif = bool(opts.get("_scan_serif"))
        # chi xet kieu chu RIENG cho dong tieu de (dam + cao >= 1.25 x dong
        # trung vi) - do that r6: xet moi dong -> vai dong than bai / o bang
        # bi nhan nham la khong chan -> 2 font trong 1 doan.
        _hl = sorted(bb["bbox"][3] - bb["bbox"][1] for bb in blocks if bb.get("bbox"))
        if (_serif and _bold and _hl and (y1 - y0) >= 1.25 * _hl[len(_hl) // 2] and li not in _in_prose
                and not _cell_in_table(opts.get("_page_rules"), b["bbox"], either=True)):
            try:
                from .scan_rules import line_is_serif

                # dong le khong chan tren trang co chan (tieu de chuong sans)
                _serif = line_is_serif(img, b["bbox"], opts.get("_page_rules")) is not False
            except Exception as _e_sil:  # noqa: BLE001
                _silent(None, "_cover_vi", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        if li in _lab_gid and not is_fallback:
            # fix45 S2b: ca nhom nhan cung hang dung 1 kieu (da so phieu): do that
            # syn_figure "Tế bào B" serif, 2 nhan kia sans dam
            _gk = _lab_gid[li]
            if _gk not in _lab_style:
                _lab_style[_gk] = _label_group_style(img, blocks, [k for k, v in _lab_gid.items() if v == _gk],
                                                     opts, bool(opts.get("_scan_serif")))
            _lb, _serif = _lab_style[_gk]
            if b.get("_scan_bi") is None:
                _bold = _lb
        spec = resolve_font(dst if not is_fallback else src, _bold, _ital, _serif)
        if spec.get("shear"):
            # fix45 S5: may khong co ban nghieng THAT -> chu dung (duong scan khong gia lap
            # nghieng bang shear; giong font da dung khi xep doan)
            spec = resolve_font(dst if not is_fallback else src, _bold, False, _serif)
        font = make_font(spec)
        # A-06: kiem glyph TRUOC khi che (che roi moi phat hien thieu
        # glyph thi dong goc da bi che mat).
        if _missing_glyph_chars(font, trans):
            spec2, font2 = _fallback_font_for(trans, dst if not is_fallback else src, _bold, _ital)
            if spec2 is not None and spec2.get("shear"):
                spec2, font2 = _fallback_font_for(trans, dst if not is_fallback else src, _bold, False)
            if spec2 is not None:
                spec, font = spec2, font2
            else:
                report["warnings"].append(
                    f"Trang {pno + 1} (scan): font dịch thiếu ký tự - giữ nguyên dòng: {sref}"
                )
                report["failure_reasons"]["thieu_glyph"] += 1
                continue
        if not _para and not is_fallback and not rtl and opts.get("ocr_baseline_lines", True):
            # fix45 p3 (do that interior_200 / medical_p): dong don (o bang,
            # dong le) - insert_textbox doi chieu cao co_chu*1.2+6 -> o bang
            # cao 13.7pt chi con chu ~6-8pt, dong tren cung bi day len sat
            # duong ke. Ban dich VUA 1 DONG o >= 50% co goc -> viet tai
            # baseline cua dong goc (cung duong viet voi doan), khong tran.
            try:
                _sx1 = cover.x1
                _ink_top_px = None
                _tbl = li not in _in_group and _cell_in_table(opts.get("_page_rules"), (x0, y0, x1, y1), either=True)
                if b.get("cell_room_x1"):
                    _sx1 = max(cover.x1, min(page.rect.x1 - 2, float(b["cell_room_x1"]) * sx))
                elif _tbl:
                    # fix45 p3b (do that interior_200: "Low in HIV infection" ->
                    # "Nhiễm trùng HIV thấp" 6.8pt vi chi duoc viet trong hop chu
                    # goc): o bang Tesseract tach san -> cho trong ben phai toi
                    # o ke ben cung hang / mep phai duong ke ngang, neu TRANG muc.
                    _sx1 = max(cover.x1, _cell_room_right(blocks, b, opts.get("_page_rules"), img) * sx)
                elif not b.get("cell_split"):
                    # fix45 p3c (do that interior_200: "Chapter 3 Primary
                    # immunodeficiency" 13pt -> ban dich dai hon, ep vao hop goc
                    # con 8.4pt): dong le (khong o bang) duoc viet rong sang phai
                    # toi le phai cot chu cua trang neu vung do TRANG muc va khong
                    # co dong nao cung hang.
                    _rx = max((bb["bbox"][2] for bb in blocks if bb.get("bbox")), default=x1)
                    _hh = max(1.0, y1 - y0)
                    _same = [bb for bb in blocks if bb is not b and bb.get("bbox") and bb["bbox"][0] >= x1
                             and min(bb["bbox"][3], y1) - max(bb["bbox"][1], y0) > 0.3 * _hh]
                    if (not _same and _rx > x1 + 4 and not _right_aligned_line(blocks, x1, img.size[0], b)
                            and _ink_free(img, (x1 + 2, y0 + 0.15 * _hh, _rx, y1 - 0.15 * _hh))):
                        _sx1 = max(cover.x1, min(page.rect.x1 - 2, _rx * sx))
                    elif li in _lab_gid and not _right_aligned_line(blocks, x1, img.size[0], b):
                        # fix45 S2b (syn_figure: nhan "B cell" -> "Tế bào B" 6.84 pt
                        # trong hop chu goc 25 pt du khung hinh con trong): nhan
                        # cung hang duoc viet rong sang NEN TRONG THAT ben phai
                        _sx1 = max(cover.x1, min(page.rect.x1 - 2, _free_room_right(img, blocks, b) * sx))
                # fix45 S2b: co chu goc tu MUC THAT cua dong (khong tu hop OCR co dem)
                _rm0 = opts.get("_page_rules")
                _smax = _src_line_pt(b, img, sy, _rm0)
                if (not _tbl and not b.get("cell_room_x1") and not b.get("cell_split") and li not in _in_prose
                        and _centered_line(blocks, b, img.size[0])
                        and not _right_aligned_line(blocks, x1, img.size[0], b)):
                    # fix45 S2b (cover_300 "IMMUNOLOGY" -> "HỌC LÂM SÀNG": dong canh
                    # giua, dong dai nhat khoi -> khong co cho mo rong sang phai ->
                    # bi ep nho): dong CANH GIUA duoc rong DEU 2 BEN vao nen trong
                    # that; chu se ve canh giua theo tam goc (_centered_line duoi).
                    _half = min(_free_room_right(img, blocks, b) - x1, x0 - _free_room_left(img, blocks, b))
                    if _half > 0:
                        _sx1 = max(_sx1, min(page.rect.x1 - 2, (x1 + 2 * _half) * sx))
                # fix45 p3b (do that wintest interior_200: o bang "Huyết thanh
                # IgG" ~14pt > chu goc, de len duong ke): hop Tesseract cua dong
                # co dem, uoc theo chu hoa/chu xuong lam chu qua to. Dong co hop
                # cao ~ dong than bai (+-15%) = CUNG CO CHU GOC -> dung DUNG co
                # than bai cua doan (0.95 x trung vi hop, nhu _layout_prose_groups).
                # fix45 p3c: chi do tren dong CHU THAT (bo o bang doc lai / o so):
                # 13 o "IgG", "6.0 - 16.0" doc lai (khong chu xuong, hop 31 px)
                # keo trung vi xuong -> tieu de bang 7.0pt (than bai 9.35pt).
                _refb = _scan_ref_blocks(blocks)
                _hs = sorted((bb["bbox"][3] - bb["bbox"][1]) * sy for bb in _refb)
                if _hs:
                    _hmed = _hs[len(_hs) // 2]
                    _hown = (y1 - y0) * sy
                    # Hop Tesseract cao theo HANG (o "Test" khong chu xuong van cao
                    # bang o "Serum IgG"; hang "CD4 count" thap hon 16%) -> nguong
                    # rong 0.8-1.25. Dong tieu de (nhom tieu de) giu co rieng.
                    if li not in _in_group and _hown > 1.25 * _hmed:
                        # hop OCR = CA O BANG cao (do that syn_table: o tieu de cao
                        # 96 px, chu 41 px -> "Phạm vi (g/L)" 11.4pt > than bai
                        # 9.35pt): do chieu cao MUC THAT cua chu trong hop.
                        _ihr = _ink_rows_height(img, (x0, y0, x1, y1), opts.get("_page_rules"))
                        if _ihr is not None and 0.7 * _hmed <= _ihr[0] * sy <= 1.25 * _hmed:
                            _hown = _hmed
                            # dong chu nam o GIUA o: baseline tinh tu dinh muc that
                            # (khong tu dinh o -> chu dinh sat ke tren)
                            _ink_top_px = _ihr[1]
                    # fix45 p3c (do that syn_table r4: o "Class" hop 31 px - chi chu
                    # hoa, khong chu xuong - < 0.8 x trung vi 41 px -> "Lớp" 7.0pt
                    # trong khi o "IgG" ~10pt): so CO CHU UOC THEO MAT CHU
                    # (_scan_line_metrics da tinh chu hoa/chu xuong) voi than bai
                    # thay vi so chieu cao hop tho.
                    _bodym = sorted(_src_line_pt(bb, img, sy, _rm0) for bb in _refb)
                    _bodym = _bodym[len(_bodym) // 2] if _bodym else 0.0
                    _ownm = _src_line_pt(b, img, sy, _rm0)
                    if li not in _in_group and (
                        0.8 * _hmed <= _hown <= 1.25 * _hmed
                        or (_bodym and 0.85 * _bodym <= _ownm <= 1.2 * _bodym)
                    ):
                        # co chu THAN BAI that cua trang = co chung cac doan da dich
                        # ca doan (do that interior_200 r5: doan 9.8pt, o bang
                        # 0.95 x trung vi hop = 7.75pt - nho hon ban goc cung co)
                        _pszs = sorted(float(bb["_para_size"]) for bb in blocks
                                       if bb.get("_para_size") and bb.get("_para_text") is not None)
                        # 1.6.8.2 A1 (PC laneA d_old2 G2 p3 that: 6 dong doan than bai 12.13 pt, 11 dong DON than bai /
                        # tieu de cung co goc ra 9.45 pt): trung vi tren lay CA dong o bang (24 dong o 9.5 pt) -> o bang
                        # quyet dinh co than bai. QUY TAC VAI TRO: dong DON ngoai bang (khong o giua 2 ke, khong phai
                        # dau/chan trang) lay co cua cac DOAN NGOAI BANG; dong trong bang lay co cac o bang.
                        _pz_rt = b.get("region_type")
                        _pz_cell = _pz_rt == "TABLE_CELL" or _cell_in_table(opts.get("_page_rules"), (x0, y0, x1, y1))

                        def _pz_is_cell(bb):
                            return bool(bb.get("_cell_group")) or bb.get("region_type") == "TABLE_CELL"

                        _pz_role = sorted(float(bb["_para_size"]) for bb in blocks
                                          if bb.get("_para_size") and bb.get("_para_text") is not None
                                          and bb.get("region_type") != "FIGURE_LABEL" and _pz_is_cell(bb) == _pz_cell)
                        # PC laneA d_new1 G2 p5/p7 that: ap cho O BANG lam o bang nho lai (nhom o 2 dong 7.31 pt "B/B B/O" /
                        # nhom o tran thu nho 7.61 pt quyet dinh co -> ca bang 8.95 -> 7.26 pt) = thu nho KHONG do tran.
                        # -> chi dong DON NGOAI BANG lay co doan ngoai bang; o bang giu cach cu (dong bo bang o buoc ve sau).
                        if (not _pz_cell and len(_pz_role) >= 2 and not b.get("running_hf")
                                and _pz_rt not in ("FOOTER", "HEADER", "FIGURE_LABEL")):
                            if _pz_role != _pszs:
                                report["single_role_size"] = report.get("single_role_size", 0) + 1
                            _pszs = _pz_role
                        _body_pt = _pszs[len(_pszs) // 2] if _pszs else (_bodym or _hmed * 0.95)
                        _smax = max(MIN_FONT_SIZE, min(28.0, _body_pt))
                    else:
                        _cap = _hown * 0.95
                        if _ownm > _cap:
                            # fix45 S2b (do that cover_300: "CLINICAL" hop 14.16 pt =
                            # cao chu HOA 0.72 em cua chu 19.2 pt -> 0.95 x hop = 13.4 pt
                            # "MIỄN DỊCH" 0.698): dong chi chu hoa / chu thap co hop
                            # thap hon co chu -> tran = co uoc tu MUC THAT (_ownm), mien
                            # la dinh dau / chan chu dich khong cham dong tren / duoi.
                            _cap = max(_cap, min(_ownm, _vertical_room_pt(blocks, b, trans, img, sy, _rm0)))
                        _smax = min(_smax, max(MIN_FONT_SIZE, min(28.0, _cap)))
                # Uoc tu hop OCR dao dong theo tung dong (do that interior_200:
                # "Test" -> chu qua to). Chan tren = trung vi co chu cua cac
                # dong tren trang x1.08 -> o bang cung 1 co, khong vuot co goc.
                _all = sorted(_src_line_pt(bb, img, sy, _rm0) for bb in _refb)
                # Dong THAT SU co chu lon hon (uoc theo mat chu > 1.25 x than bai:
                # tieu de chuong) giu co rieng - do that interior_200: "Chapter 3
                # ..." ~13pt bi ep ve 9.75pt.
                _big = bool(_hs) and _bodym > 0 and _ownm > 1.25 * _bodym
                if _big:
                    _smax = max(_smax, min(28.0, _ownm * 0.98))
                if _all and not _big and li not in _in_group:
                    # (dong tieu de IN HOA da nhom - ocr_title_groups - giu co rieng
                    # uoc tu muc that; chan doc o _vertical_room_pt)
                    _smax = min(_smax, _all[len(_all) // 2] * 1.08)
                _tl = font.text_length(trans, fontsize=_smax)
                _room = max(1.0, _sx1 - cover.x0 - 3)
                _sfit = _smax if _tl <= _room else _smax * _room / max(_tl, 1e-6)
                _rm = opts.get("_page_rules")
                if _rm is not None and font is not None:
                    # fix45 p3b: chu dich KHONG duoc cat duong ke bang (do that
                    # interior_200: chan chu "Phạm vi chuẩn" de len ke ngang).
                    # Baseline giu nguyen dong goc; nho dan co toi khi khung chu
                    # (dinh dau + chan chu xuong) sach duong ke.
                    _fa = min(1.0, float(getattr(font, "ascender", 0.9) or 0.9))
                    # khung muc THAT cua chuoi dich (em): dinh / chan theo chu co
                    # trong chuoi (khong lay ascender/descender cua font - qua
                    # rong, bao nham "cham ke" o hang bang sat nhau)
                    _et, _eb = _text_ink_extent(trans)
                    _by0 = min(y0 * sy + _fa * _sfit, y1 * sy)
                    if _ink_top_px is not None:
                        _by0 = min(_ink_top_px * sy + 0.74 * _sfit, y1 * sy)
                    # fix45 S2b (interior_200: chan chu "Xét nghiệm" cham ke duoi):
                    # baseline = DUONG CHAN CHU THAT cua dong goc (do tren anh)
                    _mbp = _src_baseline_px(b, img, _rm)
                    if _mbp is not None:
                        _by0 = _mbp * sy
                    _rx0 = int(cover.x0 / sx) + 1

                    def _hits(by, sz):
                        _rx1 = int((cover.x0 + 2 + font.text_length(trans, fontsize=sz)) / sx)
                        _ry0 = int((by - _et * sz) / sy) + 1
                        _ry1 = int((by + _eb * sz) / sy)
                        _bd = _rm[max(0, _ry0):max(0, _ry1), max(0, _rx0):max(0, _rx1)]
                        return _bd.size > 0 and bool((_bd > 0).any())

                    _s, _by = _sfit, _by0
                    while _s >= 0.5 * _smax:
                        # baseline goc; neu cham ke thu dich len/xuong <= 15% co
                        # chu (hang bang nghieng, <= 25%) truoc khi nho chu
                        _ok = None
                        for _dy in (0.0, -0.05, 0.05, -0.1, 0.1, -0.15, 0.15, -0.2, 0.2, -0.25, 0.25):
                            if not _hits(_by0 + _dy * _s, _s):
                                _ok = _by0 + _dy * _s
                                break
                        if _ok is not None:
                            _by = _ok
                            break
                        _s = round(_s - 0.25, 2)
                    if _s < _sfit or _by != _by0:
                        b["_para_base_y"] = _by
                        b["_rule_base_y"] = True  # dong DON chi doi baseline tranh ke
                    _sfit = _s
                if _sfit >= 0.5 * _smax and font is not None and not _missing_glyph_chars(font, trans):
                    b["_para_size"] = round(_sfit - 0.05, 2)
                    b["_lab_smax"] = _smax
                    # chi che/vá toi het chu dich (khong lan ca o -> giu ke)
                    _need = cover.x0 + 4 + font.text_length(trans, fontsize=_sfit - 0.05)
                    b["_para_x1"] = max(cover.x1, min(_sx1, _need)) / sx
                    _para = True
                    if _tbl:
                        # 1.6.8.2 A1 (PC laneA d_new1 G2 p3 that: tieu de tieu de muc nho "b. ..." nam NGAY DUOI ke
                        # day bang -> either=True coi la o bang -> bi ep ve co chung o bang 9.45 pt trong khi tieu de cung
                        # kieu "c. ..." 12.08 pt): dong CHI co ke o TREN (khong ke duoi, khong phai TABLE_CELL) la chu NGOAI
                        # bang ngay duoi bang - khong vao nhom co o bang (hang tieu de bang = ke DUOI van la o bang).
                        # PC laneA d_new3 G2 p5/p7 that: bang KHONG co ke hang ("Name", "Anti-A") cung chi co ke o tren ->
                        # can them bang chung KE DOC: ke doc cua bang dung o tren dong, hang cua dong khong co ke doc.
                        if _below_table_line(opts.get("_page_rules"), (x0, y0, x1, y1)) and b.get("region_type") != "TABLE_CELL":
                            report["below_table_not_cell"] = report.get("below_table_not_cell", 0) + 1
                        else:
                            b["_tbl_cell"] = True
                    report["baseline_lines"] = report.get("baseline_lines", 0) + 1
            except Exception as _e_sil:  # noqa: BLE001 - khong do duoc -> duong textbox nhu cu
                _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        if _para:
            # fix45 p3: dong cua 1 doan da dich CA DOAN (_layout_prose_groups):
            # co chu CHUNG ca doan, viet bang insert_text tai baseline cua dong
            # goc (khong bi rang buoc chieu cao o textbox +6pt - nguyen nhan
            # than bai scan ~7pt du ban goc 11pt).
            _pspec, _pfont = spec, font  # font dich (da qua kiem glyph o tren)
            _psize = float(b["_para_size"])
            _px1 = min(page.rect.x1 - 1, float(b.get("_para_x1") or x1) * sx + 2)
            _pcover = fitz.Rect(cover.x0, cover.y0, max(cover.x1, _px1), cover.y1)
            _pcl = _clamp_cover_to_neighbours(cover, (x0, y0, x1, y1), _nbb, sx, sy, report)  # PREP-8 N20
            _pcover.y0, _pcover.y1 = _pcl.y0, _pcl.y1  # chi cat le tren/duoi (be ngang = cho chu dich)
            _dm_left = _marks_outside(_dmarks, _pcover, sx, sy)
            # FIXEYE-5 (bo cuc, G2 v3 tr.3 that: hop OCR 2 dong ke nhau chong doc 1563 < 1582 px; dong tren che
            # 1 mau, anh va dong duoi (lay tu anh GOC) dan lai chan chu goc "...và thông" len vung da xoa ->
            # chu goc mo duoi chu dich). Vung dong sau bat dau DUOI vung dong truoc da xoa.
            # -> vung chung voi dong truoc: XOA ca net chu goc o do (mat na theo khung hop nhat).
            _mbb = fitz.Rect(x0, y0, x1, y1)
            for _cr in _cleaned_rects:
                _ov = fitz.Rect(_cr) & _pcover
                if not _ov.is_empty and _ov.width > 1 and _ov.height > 1:
                    _mbb |= fitz.Rect(_ov.x0 / sx, _ov.y0 / sy, _ov.x1 / sx, _ov.y1 / sy)
            _patch = None
            if opts.get("ocr_inpaint", True):
                from .ocr_inpaint import clean_line_patch

                _patch = clean_line_patch(
                    img, (_mbb.x0, max(min(_mbb.y0, _y0c), _pcover.y0 / sy), _mbb.x1, _mbb.y1),
                    (_pcover.x0 / sx, _pcover.y0 / sy, _pcover.x1 / sx, _pcover.y1 / sy),
                    protect=opts.get("_page_rules"),
                )
            if opts.get("_page_rules") is not None:
                # duong ke CA TRANG: ve lai pixel goc (ke ca khi che 1 mau)
                from .layout_hybrid import restore_rules

                _cpx = (_pcover.x0 / sx, _pcover.y0 / sy, _pcover.x1 / sx, _pcover.y1 / sy)
                _bgr = _patch[1] if _patch is not None else _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
                _rr = restore_rules(img, _cpx, (0, 0, opts["_page_rules"]), _patch[0] if _patch else None, _bgr)
                if _rr is not None:
                    _patch = (_rr[0], _bgr)
                    report["table_rule_px_restored"] = report.get("table_rule_px_restored", 0) + _rr[1]
            if _patch is not None:
                bg = _patch[1]
                page.insert_image(_pcover, stream=_transparent_unchanged(
                    img, _patch[0], (_pcover.x0 / sx, _pcover.y0 / sy, _pcover.x1 / sx, _pcover.y1 / sy),
                    opts.get("_page_rules")), overlay=True)
                report["inpainted_lines"] = report.get("inpainted_lines", 0) + 1
                _ipp = report.setdefault("inpainted_by_page", {})
                _ipp[pno] = _ipp.get(pno, 0) + 1
            else:
                bg = _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
                page.draw_rect(_pcover, color=bg, fill=bg, overlay=True)
            _cleaned_rects.append(fitz.Rect(_pcover))
            _lo_cov.append(fitz.Rect(_pcover))  # V168-NEXT-6: vung da xoa (kiem muc con sot)
            _cov_of.setdefault(li, []).append(fitz.Rect(_pcover))
            _erase_marks(page, img, _dm_left, sx, sy, opts.get("_page_rules"), report, _lo_cov, pno)
            if trans.strip():
                _asc = float(getattr(_pfont, "ascender", 0.9) or 0.9)
                _base_y = y0 * sy + min(_asc, 1.0) * _psize
                _base_y = min(_base_y, y1 * sy)
                # fix45 S2b: chu dich dung tren DUONG CHAN CHU THAT cua dong goc
                # (hop OCR co dem/nghieng -> dinh hop + ascender lech baseline goc)
                _mbp = _src_baseline_px(b, img, opts.get("_page_rules"))
                if _mbp is not None:
                    _base_y = _mbp * sy
                if b.get("_para_base_y") is not None:
                    # fix45 p3b: doan da them dong -> baseline theo buoc dong moi
                    _base_y = float(b["_para_base_y"])
                # fix45 p3b: viet chu SAU KHI da va xong ca trang (mieng va dong
                # duoi co the cham chan chu dong tren khi buoc dong bi nen)
                _tx0 = cover.x0 + 2
                # fix45 S2b (bia cover_300: "HỌC LÂM SÀNG" khong canh giua): dong DON
                # chi bi doi baseline de tranh duong ke (_rule_base_y) van la dong
                # le -> van canh phai / canh giua nhu dong khac, khong phai doan.
                if (b.get("_para_base_y") is None or b.get("_rule_base_y")) and not b.get("_tbl_cell") \
                        and not b.get("cell_split"):
                    # fix45 p3c (do that bia sach thu nghiem cov5: 5 dong tieu de CANH PHAI
                    # x1=2356-2359 px, x0 tu 549 toi 1926; ban dich viet canh
                    # trai -> mep phai lom chom): dong le thuoc nhom >= 3 dong
                    # cung mep phai (lech < 1.2% trang) ma mep trai lech nhau
                    # > 10% trang -> canh phai theo mep phai goc.
                    if _right_aligned_line(blocks, x1, img.size[0], b):
                        try:
                            _tw = float(_pfont.text_length(trans, fontsize=_psize))
                            _tx0 = max(2.0, min(x1 * sx, page.rect.x1 - 2) - _tw)
                        except Exception as _e_sil:  # noqa: BLE001
                            _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
                    elif li not in _in_prose and _centered_line(blocks, b, img.size[0]):
                        # fix45 S2b (bia cover_300: tieu de CANH GIUA, ban dich dai
                        # hon viet tu mep trai hop goc -> lech phai): dong canh giua
                        # -> canh giua theo tam dong goc; phan tran sang trai chi khi
                        # vung do la NEN TRONG THAT, khong thi giu mep trai.
                        try:
                            _tw = float(_pfont.text_length(trans, fontsize=_psize))
                            _cx = (x0 + x1) / 2 * sx
                            _l = max(2.0, _cx - _tw / 2)
                            _hh2 = max(1.0, y1 - y0)
                            if _l >= cover.x0 + 2 or _ink_free(
                                    img, (_l / sx - 2, y0 + 0.1 * _hh2, x0 - 1, y1 - 0.1 * _hh2)):
                                if _l + _tw <= page.rect.x1 - 2:
                                    _tx0 = _l
                                    report["centered_lines"] = report.get("centered_lines", 0) + 1
                        except Exception as _e_sil:  # noqa: BLE001
                            _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
                if (li in _lab_gid or li in _title_gid) and b.get("_lab_smax"):
                    _label_defer[len(_deferred_text)] = (_lab_gid.get(li, _title_gid.get(li)),
                                                         float(b["_lab_smax"]))
            # fix45 final S4: mau chu dich = mau muc THAT cua dong goc (navy/do...),
            # tuong phan >= 4.5:1 voi nen; khong do duoc -> den/trang theo nen.
            _pcol = _scan_text_color(img, (x0, y0, x1, y1), bg, report)
            if trans.strip():
                _deferred_text.append((fitz.Point(_tx0, _base_y), trans, _psize, _pspec,
                                       _pcol, bool(b.get("_tbl_cell"))))
                _deferred_li.append(li)
            for _et, _ex, _ey in b.get("_para_extra") or ():
                # dong THEM vao khoang trang that ben duoi doan (_fit_prose):
                # vung do da kiem trang muc tren anh goc -> khong can va
                _deferred_text.append((fitz.Point(_ex, _ey), _et, _psize, _pspec, _pcol, False))
                _deferred_li.append(li)
            report["translated_blocks"] += 1
            _outcome[li] = "translated"
            # 1.6.8.1 (kiem "dich giong goc"): ban dich cua doan = phan cua dong + CAC DONG THEM ben duoi
            # (_para_extra) - truoc day bo mat phan dong them -> doan chua dich tran sang dong thu 3
            # khong bi to vang (G5 tr.4 qua duong anh: "...do virus MuLV." nam o dong them).
            _xt = " ".join(str(_e[0] or "").strip() for _e in (b.get("_para_extra") or ()) if str(_e[0] or "").strip())
            _trans_of[li] = (str(trans or "").rstrip() + " " + _xt).strip() if _xt else trans
            continue
        # fix45 p3: o bang da tach (app/scan_rules) - ban dich duoc dung cho
        # trong ben phai trong CUNG o (khong lan sang o ke ben / duong ke doc).
        _tx1 = cover.x1
        if b.get("cell_room_x1"):
            _tx1 = max(cover.x1, min(page.rect.x1 - 2, float(b["cell_room_x1"]) * sx))
        _tw_avail = _tx1 - cover.x0
        size, _lines, need_h = fit_font_size(font, trans, _tw_avail, cover.height, base, script)
        # Nhu trang text: khong de ban dich tran xuong dong OCR ke duoi.
        # (bbox OCR tinh theo pixel, doi sang diem PDF qua ty le sy.)
        nxt = _next_block_top(blocks, b)
        if nxt is not None:
            fitted = _fit_within_gap(
                font,
                trans,
                _tw_avail,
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
        rect = fitz.Rect(cover.x0, cover.y0 - 1, _tx1, cover.y0 - 1 + need_h + 3)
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
        _ec = _clamp_cover_to_neighbours(cover, (x0, y0, x1, y1), _nbb, sx, sy, report)  # PREP-8 N20
        _dm_left = _marks_outside(_dmarks, _ec, sx, sy)
        _patch = None
        if opts.get("ocr_inpaint", True):
            from .ocr_inpaint import clean_line_patch

            _patch = clean_line_patch(
                img, (x0, max(min(y0, _y0c), _ec.y0 / sy), x1, y1),
                (_ec.x0 / sx, _ec.y0 / sy, _ec.x1 / sx, _ec.y1 / sy),
                protect=opts.get("_page_rules"),
            )
        _flat_table = False
        if opts.get("_page_rules") is not None:
            # fix45 p3: duong ke CA TRANG - ve lai pixel goc o MOI dong (ke ca
            # cho ban dich se viet: chu dich viet DE LEN, duong ke khong mat).
            from .layout_hybrid import restore_rules

            _cpx = (_ec.x0 / sx, _ec.y0 / sy, _ec.x1 / sx, _ec.y1 / sy)
            _bgr = _patch[1] if _patch is not None else _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
            _rr = restore_rules(img, _cpx, (0, 0, opts["_page_rules"]), _patch[0] if _patch else None, _bgr)
            if _rr is not None:
                if _patch is None:
                    _flat_table = True
                _patch = (_rr[0], _bgr)
                report["table_rule_px_restored"] = report.get("table_rule_px_restored", 0) + _rr[1]
        elif b.get("layout_class") == "table" and b.get("layout_bbox"):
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
                    _cpx = (_ec.x0 / sx, _ec.y0 / sy, _ec.x1 / sx, _ec.y1 / sy)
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
            page.insert_image(_ec, stream=_transparent_unchanged(
                img, _patch[0], (_ec.x0 / sx, _ec.y0 / sy, _ec.x1 / sx, _ec.y1 / sy),
                opts.get("_page_rules")), overlay=True)
            if not _flat_table:
                report["inpainted_lines"] = report.get("inpainted_lines", 0) + 1
            # moi anh va chen vao trang deu phai dem (kiem chung sau xuat
            # so so anh: thieu dem -> bao nham E-IMAGE-COUNT).
            _ipp = report.setdefault("inpainted_by_page", {})
            _ipp[pno] = _ipp.get(pno, 0) + 1
        else:
            bg = _sample_bg_color(img, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
            page.draw_rect(_ec, color=bg, fill=bg, overlay=True)
        _lo_cov.append(fitz.Rect(_ec))  # V168-NEXT-6: vung da xoa (kiem muc con sot)
        _cov_of.setdefault(li, []).append(fitz.Rect(_ec))
        _erase_marks(page, img, _dm_left, sx, sy, opts.get("_page_rules"), report, _lo_cov, pno)
        _tcol = _scan_text_color(img, (x0, y0, x1, y1), bg, report)  # fix45 final S4
        rc = page.insert_textbox(
            rect,
            trans,
            fontsize=size,
            fontname=spec["fontname"],
            fontfile=spec["fontfile"],
            color=_tcol,
            align=2 if rtl else 0,
            lineheight=_lh,
        )
        if rc < 0:
            # Hiem: viet that that bai du da dry-run - viet lai dong goc.
            # B-02/B-11: dung font theo script cua dong goc (helv lam
            # mat dau tieng Viet) va mau tuong phan voi nen.
            _rspec = resolve_font(_script_lang_of_text(text), False)
            _rc2 = page.insert_textbox(
                fitz.Rect(cover.x0, cover.y0 - 1, cover.x1, cover.y0 - 1 + cover.height + 2),
                text,
                fontsize=base,
                fontname=_rspec["fontname"],
                fontfile=_rspec["fontfile"],
                color=_tcol,
                lineheight=_leading_for(src, base),
            )
            if _rc2 < 0:
                # FIXEYE-5 (du chu, user 18:54): dong goc cung khong viet lai vua -> dan lai DUNG anh goc vung
                # do (truoc day: nen da bi xoa, insert loi im lang -> mat chu tren trang).
                try:
                    import io as _io

                    _bx = img.crop((int(max(0, x0 - 2)), int(max(0, y0 - 2)),
                                    int(min(img.size[0], x1 + 2)), int(min(img.size[1], y1 + 2))))
                    _bio = _io.BytesIO()
                    _bx.convert("RGB").save(_bio, format="PNG")
                    page.insert_image(fitz.Rect((x0 - 2) * sx, (y0 - 2) * sy, (x1 + 2) * sx, (y1 + 2) * sy),
                                      stream=_bio.getvalue(), overlay=True)
                except Exception as _e_sil:  # noqa: BLE001
                    _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
            try:
                _flag_add(report, pno, (x0 * sx, y0 * sy, x1 * sx, y1 * sy), "kept")
            except Exception as _e_sw:  # noqa: BLE001
                log_event("WARNING", "E-LAY-01", f"FIX-F9d: TO VANG dong giu goc loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
                _flag_failed(report, pno, "TO VANG dong giu goc", _e_sw)  # FIX-F9d: khong to vang duoc -> bao user ro trang nao
                pass
            report["warnings"].append(
                f"Trang {pno + 1} (scan): viết bản dịch thất bại - đã khôi phục dòng gốc: {sref}"
            )
            report["failure_reasons"]["khong_vua_khung"] += 1
            continue
        if not is_fallback:
            report["translated_blocks"] += 1
            _outcome[li] = "translated"
            _trans_of[li] = trans
            try:  # FIX-F9b: vung chu da ve that (textbox: phan tren khung da dung)
                _ry1 = rect.y1 - max(0.0, float(rc)) if rc >= 0 else rect.y1
                _drawn.setdefault(li, []).append((fitz.Rect(rect.x0, rect.y0, rect.x1, max(rect.y0 + 1, _ry1)), trans))
            except Exception as _e_sil:  # noqa: BLE001
                _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    # fix45 p3b (do that interior_200: o bang 6.8 / 8.0 / 9.75pt lan lon): CUNG
    # 1 BANG -> CUNG CO CHU = co nho nhat ma moi o vua (thu nho chu tai cung
    # baseline luon an toan: hep hon, khong cham ke). O nao can < 75% co
    # chung (ban dich qua dai) giu co rieng + bao.
    _cs = sorted(t[2] for t in _deferred_text if t[5])
    if len(_cs) >= 2:
        _med = _cs[len(_cs) // 2]
        _uni = min(c for c in _cs if c >= 0.75 * _med)
        _small = sum(1 for c in _cs if c < 0.75 * _med)
        _deferred_text = [(t[0], t[1], min(t[2], _uni) if t[5] else t[2], t[3], t[4], t[5])
                          for t in _deferred_text]
        report.setdefault("table_cell_sizes", []).append(round(_uni, 2))
        if _small:
            report["warnings"].append(
                f"Trang {pno + 1} (scan): {_small} ô bảng có bản dịch dài - chữ nhỏ hơn cỡ chung "
                f"{_uni:.1f} pt của bảng để không đè đường kẻ"
            )
    # fix45 S2b: nhom nhan cung hang -> cung co = co nho nhat vua cua nhom (san
    # 70% co goc; nhan nao duoi san giu co rieng + bao). Thu nho tai cung
    # baseline / mep trai luon an toan (hep hon, khong tran).
    _lg = {}
    for _ix, (_gk, _sm) in _label_defer.items():
        _lg.setdefault(_gk, []).append((_ix, _sm))
    for _gk, _mem in _lg.items():
        if len(_mem) < 2:
            continue
        _ok = [_deferred_text[_ix][2] for _ix, _sm in _mem if _deferred_text[_ix][2] >= SCAN_STYLE_FLOOR * _sm]
        if not _ok:
            continue
        _u = min(_ok)
        for _ix, _sm in _mem:
            _t = _deferred_text[_ix]
            if _t[2] >= SCAN_STYLE_FLOOR * _sm and _t[2] > _u:
                _deferred_text[_ix] = (_t[0], _t[1], _u, _t[3], _t[4], _t[5])
        if len(_ok) < len(_mem):
            report["warnings"].append(
                f"Trang {pno + 1} (scan): {len(_mem) - len(_ok)} nhãn cùng hàng dịch dài - chữ nhỏ hơn "
                f"cỡ chung {_u:.1f} pt của nhóm nhãn để không đè hình"
            )
        report.setdefault("label_group_sizes", []).append(round(_u, 2))
    _fcache = {}
    for _di, (_pt, _tx, _fs, _sp, _col, _) in enumerate(_deferred_text):
        page.insert_text(_pt, _tx, fontsize=_fs, fontname=_sp["fontname"], fontfile=_sp["fontfile"], color=_col)
        try:  # FIX-F9b (C2): khung chu VUA VE (to vang dung chu da ve, khong theo khung dong goc)
            _fk = (_sp.get("fontfile"), _sp.get("fontname"))
            if _fk not in _fcache:
                _fcache[_fk] = fitz.Font(fontfile=_sp["fontfile"]) if _sp.get("fontfile") else fitz.Font(_sp["fontname"])
            _fo = _fcache[_fk]
            _wd = float(_fo.text_length(_tx, fontsize=_fs))
            _asc = float(getattr(_fo, "ascender", 0.9) or 0.9)
            _dsc = float(getattr(_fo, "descender", -0.25) or -0.25)
            _drawn.setdefault(_deferred_li[_di], []).append(
                (fitz.Rect(_pt.x, _pt.y - _asc * _fs, _pt.x + _wd, _pt.y - _dsc * _fs), _tx))
        except Exception as _e_sil:  # noqa: BLE001 - chi la du lieu to vang / kiem bat bien
            _silent(None, "_hits", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    # fix45 p3c: DO PHU DICH THEO TRANG - moi dong OCR co chu: da dich / giong
    # goc (ten rieng, so) / chi so / vung bao ve (hinh, cong thuc) / GIU TIENG
    # GOC. Trang co dong giu tieng goc (ke ca dong tin cay thap, khong vua
    # khung, thieu glyph) hoac chu trong hinh chua dich = CHUA 100%.
    # 1.6.8.3: khung "DA VIET" (vung xoa nen + chu da ve) cua tung don vi -> chot DNH khoanh DUNG khoi gay loi theo toa
    # do (truoc: rect=None -> chi khung OCR -> ban dich tran ra ngoai dong goc khong khoanh duoc -> chia doi toi 14 lan).
    try:
        for _pu in _dnh_plan:
            _ur = None
            for _i in _pu.get("line_ids") or ():
                for _r in list(_cov_of.get(_i) or ()) + [d[0] for d in (_drawn.get(_i) or ())]:
                    _ur = fitz.Rect(_r) if _ur is None else (_ur | fitz.Rect(_r))
            if _ur is not None and not _ur.is_empty:
                _pu["rect"] = tuple(_ur)
            else:
                # don vi KHONG xoa nen, KHONG ve chu (giu goc tu dau: vung hinh duoc bao ve / dong giu goc) -> giu goc no
                # khong doi duoc pixel nao -> chot DNH khong quy loi PIXEL cho no (bia Roitt PC P4: logo 'sys' bao ve van
                # bi quy E-PROTECTED -> 1 lan dung lai ~52 s vo ich, loi van con)
                _pu["untouched"] = True
    except Exception as _e_pr:  # noqa: BLE001
        _silent(None, "_dnh_plan_rect", _e_pr, quiet=False)
    _kept_lines, _prot_lines, _junk_lines = [], [], []
    _cnt = {"translated": 0, "same": 0, "number": 0}
    # FIXEYE F2: chu OCR tin cay thap (cung danh sach to vang o tab Hieu chinh) -> danh dau
    # dong tuong ung ngay tren file: co so/don vi -> to vang; chu thuong -> gach song.
    _low_set = set(opts.get("_low_words") or ())
    _lone_txt = report.get("_lone_txt") or {}
    _lone_li = set()
    if _lone_txt:
        try:  # tieu de / doan xuong 2 dong ("Phân tử" / "lượng"): ca nhom duoc dich 1 lan
            for _g in [list(g) for g in ocr_title_groups(blocks)] + [list(g) for g in _prose]:
                _j = " ".join(" ".join((blocks[i].get("text") or "").split()) for i in _g)
                if " ".join(_j.split()) in _lone_txt:
                    _lone_li.update(_g)
        except Exception:  # noqa: BLE001
            _lone_li = set()

    _grp_of = {}
    try:
        for _g in [list(g) for g in ocr_title_groups(blocks)] + [list(g) for g in _prose]:
            for _i in _g:
                _grp_of.setdefault(_i, _g)
    except Exception:  # noqa: BLE001
        _grp_of = {}

    def _fl_line(_b, why, style="hl", words=None, detail=None):
        try:
            report.setdefault("_flag_lines", []).append((pno, str(_b.get("text") or ""), why))
        except Exception as _e_sil:  # noqa: BLE001 - chi la du lieu do / chan doan
            _silent(None, "_fl_line", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        _det = None
        if words and why in ("ocr_low", "ocr_tone", "ocr_num"):
            try:  # C4 (1.6.8): ghi chu noi ro chu goc bi nghi (chi thong tin)
                _ws = set(str(x) for x in words)
                _det = _doubt_parts([_w for _w in (_b.get("words") or ()) if str(_w.get("text") or "") in _ws]) or None
            except Exception as _e_c4:  # noqa: BLE001
                _silent(None, "_doubt_note", _e_c4, quiet=False)
                _det = None
        if detail and not _det:
            _det = detail
        try:
            _li0 = next((k for k, bb in enumerate(blocks) if bb is _b), None)
            _rs = _flag_drawn_rects(blocks, _li0, _grp_of.get(_li0), _drawn, words) if _li0 is not None else []
            if why == "kept" and _li0 is not None and _outcome.get(_li0) not in ("translated", "same"):
                # PREP-11 (bat duoc khi lam ban ghi Word trang scan): dong GIU ANH GOC (dich loi, doan bi chia nho) KHONG
                # co chu dich nao cua chinh no -> truoc day khung vang lay theo vi tri tuong doi trong doan = ROI SANG
                # dong dich ke ben (dong giu goc khong vang + dong dich vang nham). Vang DUNG khung dong goc.
                _rs = []
            if _rs:
                # FIX-F9b (C2, F8 Xaegleria 14 % / Iibrin vang tren nen trong / G2 p3 'sepsis' sai dong):
                # to vang len CHU DICH DA VE cua dong (doan: dong dich cung vi tri tuong doi + dong chua
                # nguyen tu goc), khong theo khung dong goc (sau dan lai doan chu da doi cho).
                if words and why in ("ocr_low", "ocr_tone", "ocr_num", "copy_lost") and opts.get("scan_flag_word_rects", True):
                    # V168-NEXT-7 (c, G5 p4 live 06/12: 13 dong than bai vang CA DONG vi 'SV40(1)'/'SV40(2)' - may doc
                    # khac Lens o chi so duoi): tu dang ngo CO NGUYEN tren chu da ve -> vang DUNG TU do (khung tu that
                    # tim tren trang da ve, trong dong dich); khong tim thay -> ca dong nhu cu (khong bao gio mat vang).
                    _rs2 = []
                    for _r in _rs:
                        _got = []
                        for _w in words:
                            _c = str(_w or "").strip().strip("\"'“”‘’()[]{}.,;:!?…·*•")
                            if len(_c) < 2:
                                continue
                            try:
                                _got += [h for h in page.search_for(_c, clip=fitz.Rect(_r) + (-1, -1, 1, 1))
                                         if h.height <= 1.6 * max(1.0, fitz.Rect(_r).height)]
                            except Exception:  # noqa: BLE001
                                pass
                        _rs2 += [(fitz.Rect(h) + (-1, -0.5, 1, 0.5), "hlw") for h in _got] if _got else [(_r, style)]
                    report["flag_word_rects"] = report.get("flag_word_rects", 0) + sum(1 for _x in _rs2 if _x[1] == "hlw")
                    for _r, _st in _rs2:
                        _flag_add(report, pno, tuple(_r), why, _st, detail=_det)
                    return
                for _r in _rs:
                    _flag_add(report, pno, tuple(_r), why, style, detail=_det)
                return
        except Exception as _e:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: to vang theo chu da ve loi: {type(_e).__name__}: {_e}")
        try:
            _x0, _y0, _x1, _y1 = _b["bbox"][:4]
            _flag_add(report, pno, (_x0 * sx, _y0 * sy, _x1 * sx, _y1 * sy), why, style, detail=_det)
        except Exception as _e_sw:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"FIX-F9d: TO VANG dong scan loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
            _flag_failed(report, pno, "TO VANG dong scan", _e_sw)  # FIX-F9d: khong to vang duoc -> bao user ro trang nao
            pass

    # FIX-F9b (e, F8 G2 p9 'Hen', 'DTĨB'->'DTIB'): ban dich GIONG goc (bo dau, khong phan biet hoa) tren
    # duong SCAN -> chua dich: giong het nhung co tu that, hoac chi khac DAU (bo dau = da doi chu) -> to vang.
    _same_hit = set()
    try:
        _seen_g = set()
        for _li, _b in enumerate(blocks):
            if _outcome.get(_li) not in ("same", "translated") or _li not in _trans_of:
                continue
            _g = _grp_of.get(_li)
            if _g and len(_g) > 1:
                if id(_g) in _seen_g:
                    continue
                _seen_g.add(id(_g))
                if not all(_i in _trans_of for _i in _g):
                    continue
                _st = " ".join((blocks[_i].get("text") or "").strip() for _i in _g)
                _tt = " ".join(str(_trans_of[_i] or "") for _i in _g)
                _mem = list(_g)
            else:
                _st, _tt, _mem = (_b.get("text") or "").strip(), str(_trans_of[_li] or ""), [_li]
            if _scan_same_untranslated(_st, _tt, src, dst):
                _same_hit.update(_mem)
            try:  # V168-NEXT-7 (d): tu giu nguyen bi may dich lam mat chu ('neuramini-dase' -> 'neuramin-dase')
                from .offline_quality import copy_damage

                for _sw, _tw in copy_damage(_st, _tt):
                    _fl_line(blocks[_mem[0]], "copy_lost", words=[_tw], detail=f"{_sw} → {_tw}")
                    report["copy_lost_flagged"] = report.get("copy_lost_flagged", 0) + 1
            except Exception as _e_cl:  # noqa: BLE001
                _silent(None, "_copy_lost", _e_cl, quiet=False)
        if _same_hit:
            report["scan_same_flagged"] = report.get("scan_same_flagged", 0) + len(_same_hit)
    except Exception as _e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem ban dich giong goc loi: {type(_e).__name__}: {_e}")

    _fig_kept_tr = {}
    if opts.get("scan_figure_label_note", True):
        try:
            _fig_kept_tr = _scan_figure_kept_translations(blocks, _outcome, translator, src, dst, glossary, specialty,
                                                          report, pno)
        except Exception as _e:  # noqa: BLE001 - khong dich duoc -> to vang 'figure' nhu cu (khong im lang)
            if type(_e).__name__ == "LensWaitStopped":
                raise
            log_event("WARNING", "E-TR-01", f"Trang {pno + 1}: dich nhan hinh giu goc loi: {type(_e).__name__}: {_e}")
            _fig_kept_tr = {}
    for _li, _b in enumerate(blocks):
        _t = (_b.get("text") or "").strip()
        if not _t:
            continue
        _o = _outcome.get(_li)
        if _o is None and _value_unit_only(_t):
            # o so lieu + don vi ("500-1500 /uL", do that interior_300: tin cay
            # 46 -> giu anh goc): khong co gi de dich -> tinh la so lieu
            _o = "number"
        if _o == "translated" and (" ".join(_t.split()) in _lone_txt or _li in _lone_li):
            _fl_line(_b, "lone")  # FIXEYE-3: tieu de / nhan ngan dich thieu ngu canh
        if _li in _same_hit:
            _fl_line(_b, "kept")  # FIX-F9b (e): ban dich = goc (bo dau) -> chua dich, to vang dam
        _tone_hit = _o in _cnt and any(_w.get("tone_ctx") or _w.get("tone_medical") or _w.get("tone_suggest")
                                       or _w.get("flag_noguess")  # FIX-F9 NOGUESS: lop nghi ngo khong sua -> luon vang dam
                                       for _w in (_b.get("words") or ()))
        if _tone_hit:
            # FIXEYE-4 RC3/cause 4: tu OCR co the sai DAU THANH (tu co that: "bồ thể", "Da dày" ~ "Dạ dày")
            # -> TO VANG DAM ca dong, KHONG phu thuoc do tin cay (OCR chi danh dau, khong sua chu).
            _fl_line(_b, "ocr_tone", words=[_w.get("text") for _w in (_b.get("words") or ())
                                            if _w.get("tone_ctx") or _w.get("tone_medical") or _w.get("tone_suggest")
                                            or _w.get("flag_noguess")])
        if _o in _cnt and not _tone_hit and _cell_name_doubt(_t):
            # FIXEYE-5 (nhom 10, G5 p2/p4 that: "Bα"->"Bơ" -> "Avocado cells", "MC₁"->"MC:", T_H->"Tn"): chu Hy
            # Lap / chi so duoi canh ten te bao OCR hay doc nham -> TO VANG DAM dong (OCR chi danh dau).
            _fl_line(_b, "ocr_low")
            report["cell_name_doubt"] = report.get("cell_name_doubt", 0) + 1
        if _o in _cnt and not _tone_hit and str(src or "").lower().startswith("vi") and _vi_greek_b(_t):
            _fl_line(_b, "ocr_low")
            report["cell_name_doubt"] = report.get("cell_name_doubt", 0) + 1
        if _o in _cnt and str(src or "").lower().startswith("vi") and _vi_script_anomaly(_t):
            # FIX-F9b (F8 G2 p5 Bang VI.2 that: 'α' doc thanh 'œ' -> 'Two chains -2, 6s - œ' khong vang): ky tu
            # Latin KHONG co trong tieng Viet tren trang tieng Viet = OCR doc nham (chu Hy Lap) -> TO VANG DAM.
            # FIX-F9d: 1 luat chung _vi_script_anomaly (gom ca beta/gamma doc thanh 'B'/'y' dung 1 minh, G2 p5).
            _fl_line(_b, "ocr_low")
            report["greek_confusable"] = report.get("greek_confusable", 0) + 1
        _cell_low = _o in _cnt and bool(_b.get("_cell_lowconf")) and not _tone_hit
        if _cell_low:
            # FIXEYE-5 (nhom 2): dong tin cay thap trong o da dich -> TO VANG DAM dong do
            _fl_line(_b, "ocr_low")
        if _o in _cnt and _low_set and not _tone_hit and not _cell_low:
            def _wlow(_w):
                # danh sach to vang so theo CHU; tu cung chu o cho khac doc chac (>= 90) khong phai
                # tu bi vang -> bo qua (tru tu co so: lieu/so luon danh dau cho an toan)
                _tt = str(_w.get("text") or "")
                if _tt not in _low_set:
                    return False
                try:
                    _c = float(_w.get("conf"))
                except (TypeError, ValueError):
                    return True
                if _c != _c or bool(re.search(r"\d", _tt)):
                    return _c != _c or _c < 90  # Q90: so/lieu luon danh dau khi chua chac
                if _c >= 90 and any(str(_k).startswith("flag_") for _k in _w):
                    # V168-NEXT-8b Q1 (G5 p2 that, Chi Lens: "không có y globulin" x2 - 'y' = γ, flag_standard danh
                    # flag_greek nhung chu Lens conf 95 -> bi bo qua o day -> KHONG vang): tu bi LUAT nghi danh dau
                    # (Hy Lap->Latin, he chu, so de nham, 'x'...) LUON vang, bat ke do tin cay (Lens khong tra conf).
                    return True
                if _c >= 90:
                    return False
                return _ocr_word_doubt(_w, _tt, _c)

            _bw = list(_b.get("words") or ())
            _lw = [str(_w.get("text") or "") for _w in _bw if _wlow(_w)]
            if not _lw:
                # FIXEYE-3: tu vang doc ra la tu co that nhung DOI DAU THANH thanh thuat ngu y khoa
                # cung hang ("Chồng A" <-> "chống A" -> dich "Husband A") -> van danh dau.
                _lw = [str(_w.get("text") or "") for _k, _w in enumerate(_bw)
                       if str(_w.get("text") or "") in _low_set and _term_confusable(_bw, _k)]
            if _lw:
                if any(re.search(r"\d", _w) for _w in _lw):
                    _fl_line(_b, "ocr_num", words=_lw)
                elif any(_w.get("tone_ctx") or _w.get("tone_medical") for _w in _bw):
                    # FIXEYE-4: OCR co the doc sai dau thanh tu co that ("bồ thể", "hộ ABO") -> TO VANG
                    # dam (khong chi gach song - FULLREAD: 26 loi MAJOR chi co gach song).
                    _fl_line(_b, "ocr_tone", words=_lw)
                else:
                    # FIXEYE-5 (nhom 10): moi nghi ngo OCR -> TO VANG DAM (truoc: gach song, user bo sot)
                    _fl_line(_b, "ocr_low", words=_lw)
        if _o in _cnt:
            _cnt[_o] += 1
        elif _o == "protected":
            if _ocr_figure_junk(_t, _b.get("conf")):
                _junk_lines.append(_t)
            elif is_number_only(_t):
                # B1: chi so trong hinh (vd nhan "4" cua bia 1.pdf, nhanh hybrid)
                # - khong co chu de dich, giong het nhanh ngoai hinh (_outcome
                # "number"): tinh la so lieu, KHONG bao nham "CHUA dich 100%".
                _cnt["number"] += 1
            elif _b.get("layout_protected") == "figure" and _figure_code_label(_t):
                # V168-NEXT-7 (b): nhan chi la MA (MC1, CD4) - ban dich = chinh no -> 'same', khong 'chua dich'
                _cnt["same"] += 1
                report["figure_code_labels"] = report.get("figure_code_labels", 0) + 1
            elif _b.get("layout_protected") != "formula":
                _prot_lines.append(_t)
                # V168-NEXT-7 (b, user 2026-12-04 07:42 'moi chu deu nhan dien du' + du phong da chot cho hinh: giu
                # hinh goc, TO VANG chu, dat BAN DICH ben canh): nhan khong ve lai an toan duoc -> dich nhan (ca nhan 2
                # dong xep chong 1 lan) va ghi ban dich vao ghi chu vang cua chinh nhan (nhu hinh trong PDF so).
                _fig_tr = _fig_kept_tr.get(_li) if _b.get("layout_protected") == "figure" else None
                if _fig_tr:
                    _fl_line(_b, "pic_kept", detail=_fig_tr)
                else:
                    _fl_line(_b, "figure")
        elif _lone_noise_glyph(_t, _b.get("conf")):
            # FIX-F9b: 1 ky tu le tin cay rat thap (< 45) dung RIENG (vd 'Ý' doc tu net cong do thi G5 p3) = net
            # ve doc nham: giu nguyen anh goc, VAN to vang (nghi ngo), liet ke la 'figure_junk' (khong bao nham
            # 'dong CHUA DICH').
            _junk_lines.append(_t)
            _fl_line(_b, "kept")
        else:
            _kept_lines.append(_t)
            _fl_line(_b, "kept")
    try:  # FIX-F9b (C1): du lieu cho chot bat bien cuoi trang (_inv_check_page)
        _inv = []
        for _li, _b in enumerate(blocks):
            if _li not in _trans_of or _outcome.get(_li) != "translated":
                continue
            _g = _grp_of.get(_li)
            _bx = _b["bbox"]
            _reg = fitz.Rect(_bx[0] * sx, _bx[1] * sy, _bx[2] * sx, _bx[3] * sy)
            if _b.get("cell_room_x1"):
                _reg.x1 = max(_reg.x1, float(_b["cell_room_x1"]) * sx)
            _inv.append({"id": _block_ref(pno, _li, "scan"), "trans": str(_trans_of[_li] or ""),
                         "src": str(_b.get("text") or ""),
                         "drawn": [r for r, _t in _drawn.get(_li, ())],
                         "drawn_text": " ".join(_t for _r, _t in _drawn.get(_li, ())),
                         "region": tuple(_reg), "cell": bool(_b.get("_tbl_cell") or _b.get("cell_split")),
                         "group": (_g[0] if _g and len(_g) > 1 else None)})
        report.setdefault("_inv", {})[pno] = _inv
    except Exception as _e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: ghi du lieu kiem bat bien loi: {type(_e).__name__}: {_e}")
    try:  # PREP-8 (1.6.8): khung tung ma doan SCAN -> _flag_where (cau giu goc khi tach cau / so viet bang chu
        # lech) duoc danh dau tren trang scan. Truoc day chi trang co lop chu doi _flag_where -> tren trang scan
        # cau giu goc sau tach cau (E-NUM-01) va doan 'num' KHONG co vang (do VM: test_scan_split S5).
        _fbb = report.setdefault("_flag_bb", {}).setdefault(pno, {})
        for _li, _b in enumerate(blocks):
            if not (_b.get("text") or "").strip() or not _b.get("bbox"):
                continue
            _g = _grp_of.get(_li) or [_li]
            for _ref in {_block_ref(pno, _li, "scan"), _block_ref(pno, _g[0], "scan")}:
                if _ref in _fbb:
                    continue
                _u = None
                for _i in _g:
                    _bx = blocks[_i].get("bbox")
                    if _bx:
                        _r = fitz.Rect(_bx[0] * sx, _bx[1] * sy, _bx[2] * sx, _bx[3] * sy)
                        _u = _r if _u is None else _u | _r
                    for _r2, _t2 in _drawn.get(_i, ()):
                        _u = fitz.Rect(_r2) if _u is None else _u | fitz.Rect(_r2)
                if _u is not None:
                    _fbb[_ref] = tuple(_u)
    except Exception as _e_fbb:  # noqa: BLE001 - chi la du lieu to vang
        _silent(report, "scan_flag_bb", _e_fbb, pno)
    # FIXP: vung hinh/cong thuc duoc bao ve (toa do pt) -> chot cuoi trang kiem pixel
    # khong bi viet de (pdf_translate._dnh_page_gate -> output_audit E-PROTECTED).
    try:
        report.setdefault("_dnh_prot", {})[pno] = [
            (_b["bbox"][0] * sx, _b["bbox"][1] * sy, _b["bbox"][2] * sx, _b["bbox"][3] * sy)
            for _b in blocks if _b.get("layout_protected") and _b.get("bbox")
        ] + [tuple(_r) for _r in _ocr_failed_rects_pt(opts, sx, sy, page.rect.width, page.rect.height, margin=0.0)]
    except Exception as _e_sil:  # noqa: BLE001 - chi la du lieu cho chot kiem tra
        _silent(None, "_wlow", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
    report.setdefault("_lo_cov", {})[pno] = [tuple(_r) for _r in _lo_cov]  # V168-NEXT-6 (G-10)
    report.setdefault("_lo_drawn", {})[pno] = [tuple(fitz.Rect(_r)) for _v in _drawn.values() for _r, _t in _v]
    _pc = report.setdefault("page_coverage", {})
    _pc[pno + 1] = {
        "total": sum(1 for _b in blocks if (_b.get("text") or "").strip()),
        "translated": _cnt["translated"], "same_as_source": _cnt["same"], "numbers": _cnt["number"],
        "kept": len(_kept_lines), "kept_lines": _kept_lines,
        "protected_untranslated": len(_prot_lines), "protected_lines": _prot_lines,
        # net ve trong hinh bi may doc nham thanh chu rac (khong phai chu that,
        # khong tinh la chua dich - van liet ke de minh bach)
        "figure_junk": len(_junk_lines), "figure_junk_lines": _junk_lines,
        "complete": not _kept_lines and not _prot_lines,
    }
    _nfr = len(opts.get("_ocr_failed_regions") or ())
    if _nfr:
        # FIXP-FIN: vung OCR hong giu anh goc (chua doc, chua dich) -> trang KHONG 100%; canh bao rieng
        # vung da co tu ocr_engine (ocr_region_failed, vi/en/fr)
        _pc[pno + 1]["ocr_failed_regions"] = _nfr
        _pc[pno + 1]["complete"] = False
        try:  # FIXEYE F2: vung OCR hong giu anh goc -> danh dau tren file
            for _r in _ocr_failed_rects_pt(opts, sx, sy, page.rect.width, page.rect.height, margin=0.0):
                _flag_add(report, pno, tuple(_r), "kept")
        except Exception as _e_sw:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"FIX-F9d: TO VANG vung OCR hong loi (khong im lang): {type(_e_sw).__name__}: {_e_sw}")
            _flag_failed(report, pno, "TO VANG vung OCR hong", _e_sw)  # FIX-F9d: khong to vang duoc -> bao user ro trang nao
            pass
        _fl = report.setdefault("ocr_failed_regions", [])
        for _r in opts.get("_ocr_failed_regions") or ():
            _e = {"page": pno + 1, "column": _r.get("column") if isinstance(_r, dict) else None,
                  "bbox_pt": [round(v, 1) for v in (_ocr_failed_rects_pt({"_ocr_failed_regions": [_r]}, sx, sy,
                                                                          margin=0.0) or [fitz.Rect()])[0]]}
            if _e not in _fl:
                _fl.append(_e)
        if pno + 1 not in report.setdefault("pages_not_full", []):
            report["pages_not_full"].append(pno + 1)
    if _kept_lines:
        report.setdefault("pages_not_full", []).append(pno + 1)
        report["warnings"].append(
            f"Trang {pno + 1} (scan): {len(_kept_lines)}/{_pc[pno + 1]['total']} dòng CHƯA DỊCH (giữ nguyên tiếng gốc)"
            f" - trang này CHƯA dịch 100%: " + " | ".join(t[:40] for t in _kept_lines[:8])
        )
    elif _prot_lines:
        report.setdefault("pages_not_full", []).append(pno + 1)
        report["warnings"].append(
            f"Trang {pno + 1} (scan): {len(_prot_lines)} dòng chữ trong hình/vùng bảo vệ giữ nguyên (không dịch"
            f" để không phá hình) - trang này CHƯA dịch 100%: " + " | ".join(t[:40] for t in _prot_lines[:8])
            + (f" - bản dịch của {len(_fig_kept_tr)} dòng nằm ở ghi chú vàng trên chính nhãn" if _fig_kept_tr else "")
        )


_UNIT_TOKENS = {
    "ul", "µl", "μl", "ml", "dl", "l", "g", "mg", "µg", "μg", "mcg", "ng", "kg", "mmol", "µmol", "μmol",
    "mol", "mmhg", "iu", "u", "mu", "meq", "cm", "mm", "m", "h", "min", "s", "x", "×", "pg", "fl", "kpa",
}


def _value_unit_only(text):
    """Chi so + don vi do luong (vd "500-1500 /uL", "6.0-16.0 g/L")."""
    t = (text or "").strip()
    if not t or not re.search(r"\d", t):
        return False
    toks = [x for x in re.split(r"[\s/·.,:;()\[\]\-–<>=+%^*0-9]+", t.lower()) if x]
    return all(x in _UNIT_TOKENS for x in toks)


def _left_aligned_line(blocks, b, page_w):
    """fix45 S2: dong CO dong ke tren/duoi sat no (khe <= 1.5 x chieu cao dong,
    chong ngang) CUNG LE TRAI (lech < 1.2% trang) = dong cua khoi canh TRAI
    (doan van: dong cuoi ngan \"tháng đầu đời.\" - do that syn_table)."""
    try:
        w = float(page_w)
        x0, y0, x1, y1 = (float(v) for v in b["bbox"])
        h = max(1.0, y1 - y0)
        for o in blocks:
            if o is b or not o.get("bbox"):
                continue
            ox0, oy0, ox1, oy1 = (float(v) for v in o["bbox"])
            gap = max(oy0 - y1, y0 - oy1)
            if (gap <= 1.5 * max(h, oy1 - oy0) and min(ox1, x1) - max(ox0, x0) > 0
                    and abs(ox0 - x0) < 0.012 * w and not (oy0 < y1 and y0 < oy1)):
                return True
        return False
    except Exception:  # noqa: BLE001
        return False


def _right_aligned_line(blocks, x1, page_w, b=None):
    """Dong thuoc nhom >= 3 dong CUNG MEP PHAI (lech < 1.2% be rong trang) ma
    mep trai lech nhau > 10% trang = khoi chu canh phai (bia, tieu de).
    fix45 S2 (do that syn_table: dong cuoi doan \"newborn during the first
    months of life.\" mep phai trung cot so cua BANG phia tren -> bi canh phai,
    lech 112 pt): co `b` -> dong canh TRAI voi dong ke ben (_left_aligned_line)
    khong bao gio la canh phai, va cac dong cung mep phai phai LIEN NHAU theo
    chieu doc voi `b` (khe <= 2.5 x chieu cao dong), khong lay dong o vung khac."""
    try:
        w = float(page_w)
        if b is not None:
            if _left_aligned_line(blocks, b, w):
                return False
            same = [bb for bb in blocks if bb.get("bbox") and abs(float(bb["bbox"][2]) - float(x1)) < 0.012 * w]
            same.sort(key=lambda bb: float(bb["bbox"][1]))
            chain = [b] if b in same else []
            if not chain:
                return False
            changed = True
            while changed:
                changed = False
                for bb in same:
                    if any(bb is c for c in chain):
                        continue
                    for c in chain:
                        h = max(1.0, float(c["bbox"][3]) - float(c["bbox"][1]), float(bb["bbox"][3]) - float(bb["bbox"][1]))
                        gap = max(float(bb["bbox"][1]) - float(c["bbox"][3]), float(c["bbox"][1]) - float(bb["bbox"][3]))
                        if gap <= 2.5 * h:
                            chain.append(bb)
                            changed = True
                            break
            rl = [c["bbox"] for c in chain]
            return len(rl) >= 3 and max(float(r[0]) for r in rl) - min(float(r[0]) for r in rl) > 0.1 * w
        rl = [bb["bbox"] for bb in blocks if bb.get("bbox") and abs(float(bb["bbox"][2]) - float(x1)) < 0.012 * w]
        return len(rl) >= 3 and max(float(r[0]) for r in rl) - min(float(r[0]) for r in rl) > 0.1 * w
    except Exception:  # noqa: BLE001
        return False


def _centered_line(blocks, b, page_w):
    """fix45 S2b: dong thuoc khoi CANH GIUA: co >= 1 dong khac gan theo chieu
    doc (khe <= 4 x cao dong) cung TAM ngang (lech < 1.2% trang) ma mep trai
    lech > 3% trang (khong phai cot canh trai deu nhau)."""
    try:
        w = float(page_w)
        x0, y0, x1, y1 = (float(v) for v in b["bbox"])
        c = (x0 + x1) / 2
        h = max(1.0, y1 - y0)
        for o in blocks:
            if o is b or not o.get("bbox"):
                continue
            ox0, oy0, ox1, oy1 = (float(v) for v in o["bbox"])
            gap = max(oy0 - y1, y0 - oy1)
            if gap > 4 * max(h, oy1 - oy0):
                continue
            if abs((ox0 + ox1) / 2 - c) < 0.012 * w and abs(ox0 - x0) > 0.03 * w:
                return True
        return False
    except Exception:  # noqa: BLE001
        return False


def _lone_noise_glyph(text, conf):
    """Dong OCR KHONG CO CHU THAT (tin cay < 45 va khong manh nao co >= 2 chu cai lien nhau, khong phai so).
    FIX-F9d (goc re, ROOTCAUSE.md muc 5): 'Ý' tren G5 p3 la NET CONG DO THI. Nguyen nhan that: vung hinh chi
    duoc bao ve khi co mo hinh bo cuc (DocLayout) - harness/replay chay KHONG co mo hinh (F8: thu muc nguon
    khong co layout_models/, replay: ocr_layout_model=False) nen net ve thanh 'dong chu', khong dich duoc
    (tin cay thap) -> roi vao nhanh 'giu goc / CHUA DICH'. Ban phat hanh CO mo hinh (spec gom
    _internal/layout_models). Day la luat CHUNG cho duong du phong khong co mo hinh (moi dong khong co chu that,
    khong rieng 1 ky tu): giu anh goc + TO VANG + liet ke 'figure_junk' (khong bao nham 'dong CHUA DICH')."""
    try:
        c = float(conf)
    except (TypeError, ValueError):
        return False
    t = (text or "").strip()
    if c >= 45 or not t or is_number_only(t):
        return False
    return not re.search(r"[^\W\d_]{2,}", t)


def _ocr_figure_junk(text, conf):
    """Dong OCR trong vung hinh la NET VE doc nham (do that bia sach thu nghiem: "a OE a
    Pie ae ae 4 — = We Qe", conf 25): tin cay < 45 va (>= 1/2 tu la manh 1-2
    ky tu hoac < 70% ky tu chu/so). Nhan chu that trong hinh (conf cao, tu
    day du) khong bi coi la rac."""
    try:
        c = float(conf)
    except (TypeError, ValueError):
        return False
    if c >= 45:
        return False
    toks = [t.strip(".,;:!?'\"") for t in (text or "").split()]
    toks = [t for t in toks if t]
    if not toks:
        return True
    short = sum(1 for t in toks if len(t) <= 2)
    s = "".join(toks)
    alnum = sum(ch.isalnum() for ch in s) / max(1, len(s))
    return (len(toks) >= 3 and short * 2 >= len(toks)) or alnum < 0.7


# ------------------------------------------------------------------ dieu phoi
def layout_output_path(src_path, lang, dual=False):
    """Ten file dau ra theo quy uoc giong VI (A-11):
    translated/<ten>-<ngon_ngu>.pdf, song ngu them -dual.
    vd: Sach.pdf -> translated/Sach-vi.pdf (dual: Sach-vi-dual.pdf)."""
    stem = os.path.splitext(os.path.basename(src_path))[0]
    suffix = f"-{lang}-dual.pdf" if dual else f"-{lang}.pdf"
    # realfix C: ten an toan Windows (ky tu cam / ten thiet bi CON, NUL...).
    return os.path.join(
        os.path.dirname(src_path), "translated", config.win_safe_filename(stem + suffix)
    )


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
        except Exception as _e_sil:
            _silent(None, "safe_publish", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        return "skipped", dst_path
    os.makedirs(os.path.dirname(dst_path) or ".", exist_ok=True)
    last_err = None
    delay = 0.1
    for _attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return _published(dst_path)
        except OSError as e:
            last_err = e
            time.sleep(delay)
            delay = min(delay * 2, 2.0)
    try:
        shutil.copyfile(tmp_path, dst_path)
        os.remove(tmp_path)
        return _published(dst_path)
    except OSError as e:
        return "error", str(e or last_err)


def _published(dst_path):
    """FIXJ-P2: sau khi ghi - file dich ton tai, la file thuong, > 0 byte."""
    from . import outdest

    try:
        outdest.verify_written(dst_path)
    except outdest.OutputDestError as e:
        return "error", str(e)
    return "ok", dst_path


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
        "pages_skipped_blank": [],
        "pages_skipped_duplicate": [],
        "audit": None,
        "offline_blocks": 0,
        "offline_block_list": [],
        # realfix G (P-F2/P-F3): doan "cần kiểm tra" ky hieu + doan lech so.
        "review_blocks": 0,
        "review_items": [],
        "num_fallback_blocks": 0,
        "num_kept_blocks": 0,
    }


_DNH_CODES = ("E-RECT", "E-IMAGE-COUNT", "E-MARKER", "E-MOJIBAKE", "E-OUT-CANVAS", "E-OVERLAP", "E-LOST-BLOCK",
              "E-TOFU", "E-IMAGE-DAMAGED", "E-PROTECTED")
# so dem / danh sach cua 1 trang -> tru lai khi trang do giu nguyen ban goc
_DNH_COUNTERS = ("translated_blocks", "offline_blocks", "mode3_offline_blocks", "review_blocks",
                 "num_fallback_blocks", "num_kept_blocks", "empty_translations", "inpainted_lines",
                 "figure_labels_translated")
_DNH_LISTS = ("offline_block_list", "review_items", "kept_original")
# ma loi -> ly do cho nguoi dung (khoa warn_i18n pt_dnh_why_*)
_DNH_WHY = {
    "E-OVERLAP": "overlap", "E-OUT-CANVAS": "overflow", "E-IMAGE-DAMAGED": "image", "E-IMAGE-COUNT": "image",
    "E-PROTECTED": "protected", "E-TOFU": "tofu", "E-MARKER": "junk", "E-MOJIBAKE": "junk",
    "E-LOST-BLOCK": "lost", "E-RECT": "lost", "E-NUM-BLOCK": "number",
}


def _dnh_snapshot(report):
    """FIXP: chup so dem cua bao cao TRUOC khi dich 1 trang."""
    return {
        "n": {k: report.get(k, 0) for k in _DNH_COUNTERS},
        "l": {k: len(report.get(k) or ()) for k in _DNH_LISTS},
        "fr": Counter(report.get("failure_reasons") or {}),
        "w": len(report.get("warnings") or ()),
        # giu goc THEO KHOI: dich lai trang -> tra MOI so dem / danh sach ve truoc trang
        "ints": {k: v for k, v in report.items() if isinstance(v, int) and not isinstance(v, bool)},
        "lens": {k: len(v) for k, v in report.items() if isinstance(v, list)},
    }


def _dnh_restore_all(report, snap, pno):
    """Tra bao cao ve dung luc TRUOC khi dich trang pno (de dich lai trang do)."""
    ints = snap.get("ints") or {}
    for k, v in list(report.items()):
        if isinstance(v, int) and not isinstance(v, bool):
            report[k] = ints.get(k, 0)
    for k, n in (snap.get("lens") or {}).items():
        if isinstance(report.get(k), list):
            del report[k][n:]
    fr = report.setdefault("failure_reasons", Counter())
    fr.clear()
    fr.update(snap["fr"])
    (report.get("page_coverage") or {}).pop(pno + 1, None)
    (report.get("inpainted_by_page") or {}).pop(pno, None)
    (report.get("_dnh_plan") or {}).pop(pno, None)
    (report.get("_flag_marks") or {}).pop(pno, None)  # FIXEYE F2: dich lai trang -> danh dau lam lai
    (report.get("_flag_detail") or {}).pop(pno, None)  # C4


# FIXEYE F2 (EYEBALL 2026-12-01: 0 vet vang trong file xuat du app dem 987 tu tin cay thap / 13
# dong giu goc): cho nao app GIU GOC / CAN XEM LAI phai THAY duoc ngay trong file PDF nguoi dung
# mo. Dung chu thich chuan cua PDF (highlight / gach song) - KHONG ve de len chu (chu van doc
# duoc), nguoi dung xoa duoc trong trinh doc PDF, kem ghi chu ly do. Ghi theo trang; dich lai
# trang (chot do-no-harm) -> danh sach cua trang do lam lai tu dau.
_FLAG_NOTES = {
    "kept": "SachDich: giữ nguyên bản gốc (chưa dịch) - cần xem lại",
    "pic_kept": "SachDich: chữ trong hình chưa vẽ lại được (giữ hình gốc) - bản dịch ở ghi chú này - cần xem lại",
    "pic_doubt": "SachDich: bản dịch vẽ lên hình - dòng này nghi ngờ (OCR/bản dịch) - cần xem lại",
    "form": "SachDich: ô biểu mẫu (AcroForm) - chữ trong ô chưa dịch (giữ nguyên bản gốc) - cần xem lại",
    "xfa": "SachDich: PDF biểu mẫu động (XFA) - trang này chỉ có câu giữ chỗ, nội dung thật không nằm trong trang; chưa tính là đã dịch",
    "kept_sent": "SachDich: câu này giữ nguyên bản gốc (chưa dịch) - cần xem lại",
    "kept_part": "SachDich: một phần đoạn này giữ nguyên bản gốc (chưa dịch), phần còn lại đã dịch - cần xem lại",
    "review": "SachDich: bản dịch cần kiểm tra (ký hiệu / số khác bản gốc)",
    "near_cache": "SachDich: đã dùng bản dịch gần khớp lệch 1–2 ký tự do phân đoạn khác - cần soát",
    "copy_lost": "SachDich: từ giữ nguyên bị máy dịch làm mất chữ so với bản gốc - đối chiếu bản gốc",
    "dup": "SachDich: bản dịch có một câu bị máy dịch lặp lại (bản gốc không lặp) - đối chiếu bản gốc",
    "xcol": "SachDich: câu vắt qua cột/khối - không cắt được bản dịch đúng chỗ ngắt, cả câu đặt chung một chỗ - cần xem lại",
    "unread": "SachDich: vùng này có chữ/nét mực mà OCR không đọc được (chưa dịch) - đối chiếu bản gốc",
    "unread_lens": "SachDich: vùng này OCR bỏ sót, Google Lens đọc lại riêng vùng này (giữ nguyên chữ gốc, chưa dịch) - đối chiếu bản gốc",
    "num": "SachDich: số/liều trong bản dịch cần kiểm tra lại",
    "ocr_num": "SachDich: OCR không chắc chắn ở số/đơn vị - đối chiếu bản gốc",
    "ocr_low": "SachDich: OCR không chắc chắn ở vài chữ của dòng này - đối chiếu bản gốc",
    "figure": "SachDich: chữ trong hình giữ nguyên (không dịch để không phá hình)",
    "page": "SachDich: trang này giữ nguyên bản gốc (bản dịch sẽ làm hỏng bố cục)",
    "lone": "SachDich: cụm chữ ngắn đứng riêng (tiêu đề / nhãn) - dịch thiếu ngữ cảnh, cần kiểm tra lại",
    "term": "SachDich: thuật ngữ chuyên ngành có thể bị dịch sai nghĩa - đối chiếu bản gốc",
    "budget": "SachDich: trang này đọc OCR quá lâu - đã dừng các lượt đọc lại thêm; đối chiếu cả trang với bản gốc",
    "inv": "SachDich: bản dịch có thể thiếu chữ / lệch khung - đối chiếu bản gốc",
    "ocr_tone": "SachDich: OCR có thể đọc sai chữ này (dấu thanh / chữ hoa - thường) - đối chiếu bản gốc",
    "src_bad": "SachDich: chữ gốc có ký tự không giải mã được (phông thiếu bảng mã) - đối chiếu bản gốc",
    "src_damaged": "SachDich: trang PDF gốc hỏng một phần - có thể thiếu chữ so với bản in; trang chưa tính là dịch đủ",
    "style": "SachDich: chữ đậm/nghiêng trong đoạn này có thể đặt lệch chữ (thẻ kiểu bị bản dịch làm hỏng) - đối chiếu bản gốc",
}


def _flag_failed(report, pno, what, err):
    """FIX-F9d (item 4, user: moi loi tren duong xuat phai log + vang): buoc TO VANG chinh no loi -> khong the
    vang -> ghi canh bao RO cho user (trang nao, can xem lai) + dem; khong bao gio im lang."""
    try:
        report.setdefault("flag_failures", []).append({"page": pno + 1, "what": what, "error": f"{type(err).__name__}: {err}"})
        report.setdefault("warnings", []).append(
            f"Trang {pno + 1}: không tô vàng được 1 chỗ cần xem lại ({what}) - hãy kiểm tra trang này bằng mắt")
    except Exception as e2:  # noqa: BLE001
        log_event("ERROR", "E-LAY-01", f"FIX-F9d: ghi canh bao to vang loi: {type(e2).__name__}: {e2}")


_DOUBT_MAX_WORDS = 5


def _doubt_note(word_dicts):
    """C4: chuoi ghi chu cho cac tu nghi ngo (xem _doubt_parts)."""
    return _doubt_render(_doubt_parts(word_dicts))


def _doubt_parts(word_dicts):
    """C4 (1.6.8): ghi chu vang NOI RO chu goc nao bi nghi + cach doc khac (neu bo doc khac / lop kiem
    da doc khac). CHI la thong tin cho nguoi soat - KHONG doi chu. Khong co gi chac chan -> ''."""
    parts, seen = [], set()
    for w in word_dicts or ():
        try:
            t = str(w.get("text") or "").strip()
        except Exception:  # noqa: BLE001
            continue
        if not t or t in seen:
            continue
        seen.add(t)
        alts = []
        cc = w.get("crosscheck")
        cand = list(cc) if isinstance(cc, (tuple, list)) else []
        for k in ("flag_noguess", "tone_suggest"):
            v = w.get(k)
            if isinstance(v, str):
                cand.append(v)
        for a in cand:
            a = str(a or "").strip()
            if a and a != t and not a.startswith("(") and a not in alts:
                alts.append(a)
        parts.append(f"'{t}'" + (f" (bộ đọc khác đọc: {', '.join(repr(a) for a in alts[:3])})" if alts else ""))
    return parts


def _doubt_render(parts):
    """C4: danh sach phan -> 1 cau ghi chu (toi da _DOUBT_MAX_WORDS chu, phan con lai chi dem)."""
    parts = [x for i, x in enumerate(parts or ()) if x and x not in list(parts)[:i]]
    if not parts:
        return ""
    more = len(parts) - _DOUBT_MAX_WORDS
    out = "Nghi chữ gốc: " + "; ".join(parts[:_DOUBT_MAX_WORDS])
    if more > 0:
        out += f"; và {more} chữ khác"
    return out.replace('"', "'")


# PREP-6b (1.6.8, BO SUNG parent 19:45): ghi chu vang trong file theo NGON NGU GIAO DIEN (ui_lang) - truoc day
# chi tieng Viet. vi giu NGUYEN chuoi cu (test_c4_doubt_note doc "Nghi chữ gốc:"). Dat 1 lan o dau
# translate_pdf_layout (app chay 1 lan dich moi luc).
_FLAG_LANG = ["vi"]
_FLAG_NOTES_I18N = {
    "en": {
        "kept": "SachDich: kept in the original language (not translated) - please review",
        "pic_kept": "SachDich: text inside the picture could not be redrawn (original picture kept) - translation in this note - please review",
        "pic_doubt": "SachDich: translation drawn onto the picture - this line is doubtful (OCR/translation) - please review",
        "form": "SachDich: form field (AcroForm) - text in the field not translated (original kept) - please review",
        "xfa": "SachDich: dynamic form PDF (XFA) - this page only shows a placeholder, the real content is not on the page; not counted as translated",
        "kept_sent": "SachDich: this sentence is kept in the original (not translated) - please review",
        "kept_part": "SachDich: part of this paragraph is kept in the original (not translated), the rest is translated - please review",
        "review": "SachDich: translation needs checking (symbols / numbers differ from the original)",
        "near_cache": "SachDich: near-match translation used (1-2 character segmentation difference) - please review",
        "copy_lost": "SachDich: a word kept as is lost letters in the machine translation - compare with the original",
        "dup": "SachDich: a sentence is repeated by the machine translation (not repeated in the original) - compare with the original",
        "xcol": "SachDich: sentence runs across columns/blocks - the translation could not be split at the right break, the whole sentence is placed in one spot - please review",
        "unread": "SachDich: this area has text/ink that OCR did not read (not translated) - compare with the original",
        "unread_lens": "SachDich: OCR missed this area, Google Lens re-read it separately (original kept, not translated) - compare with the original",
        "num": "SachDich: number/dose in the translation needs checking",
        "ocr_num": "SachDich: OCR unsure about a number/unit - compare with the original",
        "ocr_low": "SachDich: OCR unsure about some words in this line - compare with the original",
        "figure": "SachDich: text inside the figure kept as is (not translated so the figure is not damaged)",
        "page": "SachDich: this page is kept in the original (the translation would break the layout)",
        "lone": "SachDich: short standalone phrase (title / label) - translated without context, please check",
        "term": "SachDich: specialist term may be mistranslated - compare with the original",
        "budget": "SachDich: OCR of this page took too long - extra re-reads stopped; compare the whole page with the original",
        "inv": "SachDich: the translation may miss words / be out of its frame - compare with the original",
        "ocr_tone": "SachDich: OCR may have misread this word (diacritic / upper - lower case) - compare with the original",
        "src_bad": "SachDich: the source text has characters that cannot be decoded (font without a character map) - compare with the original",
        "src_damaged": "SachDich: the original PDF page is partly damaged - words may be missing compared with the print; page not counted as fully translated",
        "style": "SachDich: bold/italic in this paragraph may sit on the wrong words (style tags damaged by the translation) - compare with the original",
    },
    "fr": {
        "kept": "SachDich : conservé dans la langue d'origine (non traduit) - à vérifier",
        "pic_kept": "SachDich : texte de l'image non redessiné (image d'origine conservée) - traduction dans cette note - à vérifier",
        "pic_doubt": "SachDich : traduction dessinée sur l'image - ligne douteuse (OCR/traduction) - à vérifier",
        "form": "SachDich : champ de formulaire (AcroForm) - texte du champ non traduit (original conservé) - à vérifier",
        "xfa": "SachDich : PDF à formulaire dynamique (XFA) - cette page n'affiche qu'un texte d'attente, le contenu réel n'est pas sur la page ; non comptée comme traduite",
        "kept_sent": "SachDich : cette phrase est conservée dans l'original (non traduite) - à vérifier",
        "kept_part": "SachDich : une partie de ce paragraphe est conservée dans l'original (non traduite), le reste est traduit - à vérifier",
        "review": "SachDich : traduction à vérifier (symboles / nombres différents de l'original)",
        "near_cache": "SachDich : traduction quasi identique utilisée (différence de segmentation de 1 à 2 caractères) - à vérifier",
        "copy_lost": "SachDich : un mot conservé tel quel a perdu des lettres dans la traduction - comparer avec l'original",
        "dup": "SachDich : une phrase est répétée par la traduction automatique (pas dans l'original) - comparer avec l'original",
        "xcol": "SachDich : phrase à cheval sur deux colonnes/blocs - la traduction n'a pas pu être coupée au bon endroit, la phrase entière est placée à un seul endroit - à vérifier",
        "unread": "SachDich : cette zone contient du texte/de l'encre que l'OCR n'a pas lu (non traduit) - comparer avec l'original",
        "unread_lens": "SachDich : zone manquée par l'OCR, relue séparément par Google Lens (original conservé, non traduit) - comparer avec l'original",
        "num": "SachDich : nombre/dose de la traduction à vérifier",
        "ocr_num": "SachDich : OCR incertain sur un nombre/une unité - comparer avec l'original",
        "ocr_low": "SachDich : OCR incertain sur quelques mots de cette ligne - comparer avec l'original",
        "figure": "SachDich : texte de la figure conservé tel quel (non traduit pour ne pas abîmer la figure)",
        "page": "SachDich : cette page est conservée dans l'original (la traduction casserait la mise en page)",
        "lone": "SachDich : courte expression isolée (titre / étiquette) - traduite sans contexte, à vérifier",
        "term": "SachDich : terme spécialisé peut-être mal traduit - comparer avec l'original",
        "budget": "SachDich : l'OCR de cette page a pris trop de temps - relectures supplémentaires arrêtées ; comparer toute la page avec l'original",
        "inv": "SachDich : la traduction peut manquer des mots / déborder de son cadre - comparer avec l'original",
        "ocr_tone": "SachDich : l'OCR a pu mal lire ce mot (accent / majuscule - minuscule) - comparer avec l'original",
        "src_bad": "SachDich : le texte source contient des caractères non décodables (police sans table de caractères) - comparer avec l'original",
        "src_damaged": "SachDich : la page PDF d'origine est en partie endommagée - des mots peuvent manquer par rapport à l'imprimé ; page non comptée comme entièrement traduite",
        "style": "SachDich : le gras/l'italique de ce paragraphe peut être sur les mauvais mots (balises de style abîmées par la traduction) - comparer avec l'original",
    },
}
_DOUBT_I18N = {
    "en": (("Nghi chữ gốc: ", "Doubted source word(s): "), ("bộ đọc khác đọc: ", "other reader read: "),
           ("; và ", "; and "), (" chữ khác", " more word(s)")),
    "fr": (("Nghi chữ gốc: ", "Mot(s) source douteux : "), ("bộ đọc khác đọc: ", "autre lecteur a lu : "),
           ("; và ", "; et "), (" chữ khác", " autre(s) mot(s)")),
}


def _flag_base(why):
    lang = _FLAG_LANG[0]
    return (_FLAG_NOTES_I18N.get(lang) or {}).get(why) or _FLAG_NOTES.get(why, why)


def _flag_note(report, pno, why, key):
    """Noi dung ghi chu cua 1 danh dau: ly do chung + (C4) chu goc bi nghi cua dung danh dau do."""
    base = _flag_base(why)
    try:
        d = ((report.get("_flag_detail") or {}).get(pno) or {}).get(key) if key is not None else None
    except Exception:  # noqa: BLE001
        d = None
    if why == "unread_lens" and isinstance(d, (list, tuple)):
        # L-A: chi tiet = chu Lens doc lai vung sot (khong phai 'chu goc bi nghi')
        d = "Lens: " + "; ".join("'" + str(x) + "'" for i, x in enumerate(d) if x and x not in list(d)[:i]).replace('"', "'")
    elif why == "pic_kept" and isinstance(d, (list, tuple)):
        # V168-NEXT-7: chi tiet cua 'pic_kept' la BAN DICH ('goc → dich'), khong phai 'chu goc bi nghi'
        d = "; ".join(str(x) for i, x in enumerate(d) if x and x not in list(d)[:i]).replace('"', "'")
    else:
        d = _doubt_render(d) if isinstance(d, (list, tuple)) else d
    if d and _FLAG_LANG[0] in _DOUBT_I18N:
        for _a, _b in _DOUBT_I18N[_FLAG_LANG[0]]:
            d = d.replace(_a, _b)
    return f"{base}. {d}" if d else base


def _flag_add(report, pno, rect, why, style="hl", detail=None):
    """Ghi 1 cho can danh dau (toa do pt cua trang dich, he toa do get_text).
    C4: detail = chu goc bi nghi (chi them vao ghi chu, khong doi chu)."""
    try:
        r = fitz.Rect(rect[:4])
    except Exception:  # noqa: BLE001
        return
    if r.is_empty or r.is_infinite or r.width < 0.5 or r.height < 0.5:
        return
    marks = report.setdefault("_flag_marks", {}).setdefault(pno, [])
    key = (round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1), why)
    if detail:
        _dd = report.setdefault("_flag_detail", {}).setdefault(pno, {}).setdefault(key, [])
        for _x in (detail if isinstance(detail, (list, tuple)) else [detail]):
            if _x not in _dd:
                _dd.append(_x)
    if any(m[3] == key for m in marks):
        return
    marks.append((r, why, style, key))


def _kept_sentence_rects(page, clip, sentence):
    """A5/N9: tim cau giu goc (chu goc nguyen van) tren trang DA VE, trong khung khoi -> cac khung dong.
    Tra [] neu khong tim thay chac chan (khop day du moi tu, dung thu tu)."""
    try:
        norm = lambda w: re.sub(r"[^\w]", "", w.casefold())  # noqa: E731
        want = [norm(w) for w in str(sentence).split() if norm(w)]
        if not want:
            return []
        words = page.get_text("words", clip=fitz.Rect(clip) + (-1, -1, 1, 1))
        toks = [(norm(w[4]), w) for w in words if norm(w[4])]
        n = len(want)
        for i in range(len(toks) - n + 1):
            if all(toks[i + k][0] == want[k] for k in range(n)):
                lines = {}
                for _t, w in toks[i:i + n]:
                    key = (w[5], w[6])
                    r = fitz.Rect(w[:4])
                    lines[key] = lines[key] | r if key in lines else r
                return list(lines.values())
    except Exception as e:  # noqa: BLE001 - khong tim duoc -> danh dau ca khoi (khong im lang)
        log_event("WARNING", "E-LAY-01", f"A5: tim cau giu goc loi: {type(e).__name__}: {e}")
    return []


YELLOW_HEAVY_SHARE = 0.30  # G-28: > 30% dien tich CHU cua trang bi to vang -> bao


def _yellow_share(page, cell=3.0):
    """G-28: ty le (0..1) dien tich vung CHU cua trang (hop chu da ve) nam duoi to vang cua app (chu thich Highlight
    'SachDich' + o to vang day). Hop luoi `cell` pt de khong dem chong 2 lan."""
    import math

    def _cells(r, acc):
        x0, y0, x1, y1 = (max(0.0, r[0]), max(0.0, r[1]), r[2], r[3])
        for gx in range(int(x0 // cell), int(math.ceil(x1 / cell))):
            for gy in range(int(y0 // cell), int(math.ceil(y1 / cell))):
                acc.add((gx, gy))

    text = set()
    for b in page.get_text("blocks") or []:
        if len(b) > 6 and b[6] == 0 and str(b[4]).strip():
            _cells(b[:4], text)
    if not text:
        return 0.0
    yel = set()
    for a in page.annots() or []:
        try:
            if "SachDich" in str((a.info or {}).get("title") or "") + str((a.info or {}).get("content") or ""):
                _cells(tuple(a.rect), yel)
        except Exception:  # noqa: BLE001
            continue
    for d in page.get_drawings():
        f = d.get("fill")
        if f and len(f) >= 3 and abs(f[0] - 1.0) < 0.01 and abs(f[1] - 0.92) < 0.01 and f[2] < 0.01:  # mau vang cua app
            _cells(tuple(d["rect"]), yel)
    return len(text & yel) / len(text)


TINY_TEXT_PT = 2.0  # G-36


def _tiny_text_lines(page, src_page=None, limit=TINY_TEXT_PT):
    """G-36: dong chu (do app ve) co co < limit pt ma ban goc KHONG co chu nho nhu vay -> danh sach 30 ky tu dau."""
    src_min = None
    if src_page is not None:
        try:
            src_min = min((sp["size"] for b in src_page.get_text("dict")["blocks"] for ln in b.get("lines", ())
                           for sp in ln.get("spans", ()) if sp.get("text", "").strip()), default=None)
        except Exception:  # noqa: BLE001
            src_min = None
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", ()):
            sps = [sp for sp in ln.get("spans", ()) if sp.get("text", "").strip()]
            if sps and max(sp["size"] for sp in sps) < limit and (src_min is None or src_min >= limit):
                out.append("".join(sp["text"] for sp in sps).strip()[:30])
    return out


def _size_hist_add(report, key, page):
    """G-8: cong do thi co chu (lam tron 0.5 pt) cua 1 trang vao report[key] = {co: [so dong, so ky tu]}."""
    h = report.setdefault(key, {})
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", ()):
            sps = [sp for sp in ln.get("spans", ()) if sp.get("text", "").strip()]
            if not sps:
                continue
            sz = round(max(sp["size"] for sp in sps) * 2) / 2
            n = sum(len(sp["text"].strip()) for sp in sps)
            c = h.setdefault(sz, [0, 0])
            c[0] += 1
            c[1] += n


def _size_summary(h_out, h_src):
    """G-8: {min_pt, median_pt (theo ky tu), src_median_pt, lines_half (dong < 50% trung vi goc)} hoac None."""
    if not h_out:
        return None

    def _med(h):
        tot = sum(v[1] for v in h.values())
        acc = 0
        for sz in sorted(h):
            acc += h[sz][1]
            if acc * 2 >= tot:
                return sz
        return None

    res = {"min_pt": min(h_out), "median_pt": _med(h_out)}
    sm = _med(h_src) if h_src else None
    res["src_median_pt"] = sm
    res["lines_half"] = sum(v[0] for sz, v in h_out.items() if sm and sz < 0.5 * sm)
    return res


def _flag_where_to_marks(report, pno, page=None):
    """FIXEYE F2: doan 'can kiem tra' / so lech (ghi theo 'Trang N: <ma khoi>') -> khung khoi.
    A5/N9: 'kept_part' (mot so cau giu goc) -> khung DUNG cau do tren trang da ve (page)."""
    fw = report.get("_flag_where")
    if not fw:
        return
    bb = (report.get("_flag_bb") or {}).get(pno) or {}
    pre = f"Trang {pno + 1}: "
    rest = []
    for where, why in fw:
        if not where.startswith(pre):
            rest.append((where, why))
            continue
        ref = where[len(pre):]
        if why in ("lone", "term") and re.match(r"p\d{4}-s\d", ref):
            continue  # PREP-8: trang scan da to vang dung dong qua _lone_txt (_fl_line) -> khong ve trung
        if ref.startswith("ô bảng "):
            ref = ref[len("ô bảng "):]
        if ref in bb:
            if why == "kept_part":
                rs = []
                for sent in (report.get("_split_kept_where") or {}).get(where, ()):
                    got = _kept_sentence_rects(page, bb[ref], sent) if page is not None else []
                    if not got:
                        rs = None
                        break
                    rs.extend(got)
                if rs:
                    for r in rs:
                        _flag_add(report, pno, tuple(r), "kept_sent")  # dung cau giu goc (khong loang ra ca khoi)
                    continue
            if why == "xcol" and page is not None and (report.get("_xcol_sent") or {}).get(where):
                rs = _kept_sentence_rects(page, bb[ref], report["_xcol_sent"][where])
                if rs:
                    for r in rs:
                        _flag_add(report, pno, tuple(r), "xcol")  # dung cau vat cot (khong loang ca doan)
                    report["xcol_sent_marks"] = report.get("xcol_sent_marks", 0) + len(rs)
                    continue
            if why == "copy_lost" and page is not None:
                rs = []
                for wd in (report.get("_copy_lost_words") or {}).get(where, ()):
                    got = _kept_sentence_rects(page, bb[ref], wd)
                    if not got:
                        rs = None
                        break
                    rs.extend(got)
                if rs:
                    for r in rs:
                        _flag_add(report, pno, tuple(r), "copy_lost")  # dung tu bi may dich lam mat chu
                    report["copy_lost_word_marks"] = report.get("copy_lost_word_marks", 0) + len(rs)
                    continue
            _flag_add(report, pno, bb[ref], why)
    report["_flag_where"] = rest


def _flag_reset(report, pno):
    report.setdefault("_flag_marks", {})[pno] = []
    (report.get("_flag_detail") or {}).pop(pno, None)  # C4


def _apply_flag_marks(page, report, pno):
    """Ve cac danh dau cua trang pno len trang dich (sau chot do-no-harm). Loi -> bo qua
    (khong bao gio lam hong trang), dem so danh dau that vao report['flag_marks']."""
    marks = list((report.get("_flag_marks") or {}).get(pno) or [])
    if (pno + 1) in (report.get("src_damaged_pages") or {}):  # PMT-2: ghi chu vang goc trang
        marks.append((page.rect, "src_damaged", "page", None))
    if (pno + 1) in (report.get("xfa_pages") or ()):  # KS-6
        marks.append((page.rect, "xfa", "page", None))
    _frs = [fitz.Rect(_fr) for _fr in (report.get("_form_marks") or {}).pop(pno, None) or ()]
    if _frs:  # KS-6: o bieu mau chua dich -> 1 ghi chu DUNG ly do (thay ghi chu "giu goc" chung cua cung o do)
        def _in_form(_r):
            try:
                _c = (_rect_union(_r) if isinstance(_r, list) else fitz.Rect(_r))
                _c = fitz.Point((_c.x0 + _c.x1) / 2, (_c.y0 + _c.y1) / 2)
                return any(_c in (_f + (-3, -3, 3, 3)) for _f in _frs)
            except Exception:  # noqa: BLE001
                return False
        marks = [m for m in marks if m[2] == "page" or not _in_form(m[0])]
        marks += [(_f, "form", "hl", None) for _f in _frs]
    n = 0
    _pw = None
    _rot = [fitz.Rect(q) for q in (report.get("_rot_drawn") or {}).get(pno) or ()]
    # 1.6.8.3 (roitt3 PC: 1 dong giu goc co 3 to vang chong DUNG 1 cho - 'giu goc' DNH + 'muc OCR khong doc' bat vao
    # cung cac tu): moi cho CHI 1 to vang; ly do thu 2 tro di gop vao ghi chu cua to vang da ve.
    _drawn_y = []  # [(Rect, annot)]

    def _same_spot(q):
        q = fitz.Rect(q)
        qa = max(q.get_area(), 1e-6)
        for _r0, _a0 in _drawn_y:
            _i = fitz.Rect(_r0) & q
            if not _i.is_empty and _i.get_area() >= 0.85 * min(qa, max(_r0.get_area(), 1e-6)):
                return _a0
        return None

    def _merge_note(a0, txt):
        try:
            _c = str((a0.info or {}).get("content") or "")
            _t = str(txt or "").replace("SachDich: ", "")
            if _t and _t not in _c:
                a0.set_info(title="SachDich Pro", content=(_c + " | " + _t) if _c else txt)
                a0.update()
            report["flag_marks_merged"] = int(report.get("flag_marks_merged", 0) or 0) + 1
        except Exception:  # noqa: BLE001
            pass

    for r, why, style, _k in marks:
        try:
            if _rot and style not in ("page", "frame"):
                # 1.6.8.3 (bia Roitt PC: o vang dac tren nen toi che MAT chu xoay da dich): dong xoay da ve -> khung vang
                _rc = _rect_union(r) if isinstance(r, list) else fitz.Rect(r)
                _cp = fitz.Point((_rc.x0 + _rc.x1) / 2, (_rc.y0 + _rc.y1) / 2)
                if any(_cp in (_q + (-2, -2, 2, 2)) for _q in _rot):
                    style = "frame"
            if style == "hlw":  # V168-NEXT-7 (c): khung TU that (search_for tren trang da ve) - khong noi ra ca dong
                style = "hl"
            elif style not in ("page", "frame", "hlpic") and why != "kept_sent":  # A5: cau giu goc = khung DUNG cac tu (da tim tren trang ve)
                if _pw is None:
                    try:
                        _pw = page.get_text("words")
                    except Exception:  # noqa: BLE001
                        _pw = []
                _q = _flag_line_rects(_pw, r)
                if _q:
                    r = _q if len(_q) > 1 else _q[0]
            _note = _flag_note(report, pno, why, _k)
            _rl0 = r if isinstance(r, list) else [r]
            if style not in ("page", "frame", "sq") and _rl0 and all(_same_spot(q) is not None for q in _rl0):
                for q in _rl0:  # cung cho da to vang -> KHONG ve them, chi gop ly do vao ghi chu
                    _merge_note(_same_spot(q), _note)
                continue
            if style == "page":
                a = page.add_text_annot(fitz.Point(page.rect.x0 + 6, page.rect.y0 + 6), _flag_base(why))
                a.set_colors(stroke=(1, 0.8, 0))
            elif style == "frame":  # N-B (PREP-7): khung vang quanh hinh/dong trong hinh (khong to nen len hinh)
                a = page.add_rect_annot(r if not isinstance(r, list) else _rect_union(r))
                a.set_colors(stroke=(1, 0.85, 0.0))
                a.set_border(width=1.5)
            elif style == "sq":
                a = page.add_squiggly_annot(r)
                a.set_colors(stroke=(0.95, 0.6, 0.0))
            elif _flag_dark_bg(page, r):
                # FIXEYE-4: chu trang tren thanh mau (nhan hinh, tieu de bang): to vang dang Multiply lam
                # mat chu (test_fixeye_white_title: do tuong phan 0.013) -> KHUNG vang dam, khong to nen.
                # FIXC5B §20.6 (luat user: cho loi = VANG DAC): them NEN VANG DAC + chu toi (anh doi mau cua dung
                # vung do, chu goc van o lop chu - khong trung lop tim kiem, khong mat chu, moi chu viet).
                _solid_dark_patch(page, r)
                a = page.add_rect_annot(r if not isinstance(r, list) else _rect_union(r))
                a.set_colors(stroke=(1, 0.85, 0.0))
                a.set_border(width=1.5)
                _drawn_y.extend((fitz.Rect(q), a) for q in _rl0)
            elif style == "hlpic":  # FIXC5B §20.6: dong chu GIU GOC trong hinh (anh) -> o vang DAC (Multiply)
                a = page.add_rect_annot(r if not isinstance(r, list) else _rect_union(r))
                a.set_colors(stroke=None, fill=(1, 0.92, 0.0))
                a.set_border(width=0)
                a.set_blendmode(fitz.PDF_BM_Multiply)
                _drawn_y.extend((fitz.Rect(q), a) for q in _rl0)
            else:
                _rl = r if isinstance(r, list) else [r]
                _tall = [q for q in _rl if _hl_tall(q)]
                _norm = [q for q in _rl if not _hl_tall(q)]
                a = None
                for q in _tall:
                    # N21 (1.6.8, REPLAYF10: vet vang tron qua to G2 p1/p7, G5 p4): MuPDF ve Highlight co 2 dau
                    # tron loi ra ~0.2 x chieu cao moi ben -> khung cao/hep (chu to, nhan le) thanh vet tron
                    # tran ra ngoai chu. Khung nay -> o vuong vang DAC (Multiply, chu van doc duoc), dung khung chu.
                    a2 = page.add_rect_annot(fitz.Rect(q))
                    a2.set_colors(stroke=None, fill=(1, 0.92, 0.0))
                    a2.set_border(width=0)
                    a2.set_blendmode(fitz.PDF_BM_Multiply)
                    a2.set_info(title="SachDich Pro", content=_note)
                    a2.update()
                    _drawn_y.append((fitz.Rect(q), a2))
                    a = a if a is not None else a2
                if _norm:
                    a = page.add_highlight_annot(_norm if len(_norm) > 1 else _norm[0])
                    a.set_colors(stroke=(1, 0.92, 0.0))
                    _drawn_y.extend((fitz.Rect(q), a) for q in _norm)
                elif a is not None:
                    n += 1
                    continue
            a.set_info(title="SachDich Pro", content=_note)
            a.update()
            n += 1
        except Exception:  # noqa: BLE001 - danh dau chi la phu tro
            continue
    if n:
        report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + n
        fp = report.setdefault("flag_pages", [])
        if pno + 1 not in fp:
            fp.append(pno + 1)
    return n


def _pic_line_marks(report, pno, raw_lines, size, m, rgb):
    """FIXC5B §20.6: hinh giu nguyen (khong ve lai duoc) -> MOI dong chu cua hinh cung co o VANG DAC tai cho (truoc day chi
    khung vang quanh ca hinh). Dong nam tren net ve (FIX-PC1 a, picture_text.on_graphic) -> khong to len hinh (giu khung
    + ghi chu nhu cu)."""
    try:
        from . import picture_text as _PX

        for L in raw_lines or ():
            try:
                if rgb is not None and _PX.on_graphic(rgb, L["bbox"]) > _PX.GRAPHIC_RING_INK:
                    continue
            except Exception:  # noqa: BLE001
                pass
            _flag_add(report, pno, _pic_px_to_page(L["bbox"], size, m), "pic_kept", style="hlpic", detail=[L["text"]])
    except Exception as e:  # noqa: BLE001
        _silent(report, "pic_line_marks", e, pno)


def _solid_dark_patch(page, r):
    """FIXC5B §20.6 (c5g G4_p2 'Apaf-1': nhan chu trang tren o do -> chi co KHUNG vang, khong nen vang dac).
    Ve len trang (lop noi dung, tren cung) 1 anh nho cua DUNG vung r: nen -> vang dac (1, 0.92, 0), net chu -> den
    (giu khu rang cua). Chu goc/van ban that o lop chu giu nguyen (tim kiem 1 lan, khong mat chu). Loi -> bo qua
    (khung vang cu van ve)."""
    try:
        R = (_rect_union(r) if isinstance(r, list) else fitz.Rect(r)) & page.rect
        if R.is_empty or R.width < 1 or R.height < 1:
            return False
        import numpy as np

        pm = page.get_pixmap(dpi=300, clip=R, alpha=False, annots=False)
        if pm.width * pm.height == 0 or pm.n < 3:
            return False
        a = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, pm.n)[..., :3].astype(float)
        lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]) / 255.0
        bg = float(np.median(lum))
        d = np.abs(lum - bg)
        top = float(np.percentile(d, 99)) if d.size else 0.0
        ink = np.clip(d / top, 0.0, 1.0) if top > 0.08 else np.zeros_like(d)
        yel = np.array([255.0, 235.0, 0.0])
        out = (yel[None, None, :] * (1.0 - ink[..., None])).clip(0, 255).astype(np.uint8)
        pm2 = fitz.Pixmap(fitz.csRGB, pm.width, pm.height, out.tobytes(), False)
        # E1-OUT (PC 2026-12-10 G4_p4): mac dinh keep_proportion=True + pixmap lam tron -> anh vá bi thu nho, mep chu
        # trang goc lo 1.7-3.2 pt hai ben. Phu DUNG khung R.
        page.insert_image(R, pixmap=pm2, overlay=True, keep_proportion=False)
        return True
    except Exception:  # noqa: BLE001 - danh dau chi la phu tro
        return False


PIC_MIN_PT = 30  # N-B: hinh nho hon (bieu tuong, gach dau dong) bo qua
PIC_MIN_PX = 40
PIC_WORD_CONF = 75  # do tren 14 trang so G1/G4 (tools/count_picture_text.py): conf 60 -> tu rac tu anh chup
_PIC_WORD = re.compile(r"[^\W\d_]{3,}")
_PIC_URL = re.compile(r"(?i)(www\.|https?:|\.com\b)")


def _pic_px_to_page(box, size, m):
    """Khung pixel anh -> khung tren trang (ma tran o vuong don vi -> khung hinh, get_image_rects transform)."""
    W, H = float(size[0]) or 1.0, float(size[1]) or 1.0
    x0, y0, x1, y1 = box[:4]
    pts = [fitz.Point(x / W, y / H) * m for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    return fitz.Rect(min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))


def _pic_bytes(doc, xref):
    """Byte anh (PNG co alpha neu anh co SMask) hoac None."""
    ext = doc.extract_image(xref)
    if not ext:
        return None
    if ext.get("smask"):
        base = fitz.Pixmap(doc, xref)
        mask = fitz.Pixmap(doc, ext["smask"])
        if base.alpha:
            base = fitz.Pixmap(base, 0)
        if base.n - base.alpha > 3:
            base = fitz.Pixmap(fitz.csRGB, base)
        return fitz.Pixmap(base, mask).tobytes("png")
    if (ext.get("ext") or "").lower() in ("png", "jpeg", "jpg", "bmp", "tiff", "gif"):
        return ext["image"]
    pix = fitz.Pixmap(doc, xref)
    if pix.n - pix.alpha > 3:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    return pix.tobytes("png")


def _pic_replace(page, xref, new):
    """Thay byte hinh xref (moi trang dung chung xref deu thay) - Page.replace_image cua PyMuPDF de lai 1 ten
    tai nguyen THUA tro toi ban sao -> so hinh tren trang tang (output_audit E-IMAGE-COUNT). Xoa ten thua do."""
    doc = page.parent
    before = {i[0] for i in page.get_images(full=True)}
    page.replace_image(xref, stream=new)
    for i in page.get_images(full=True):
        if i[0] in before:
            continue
        name = i[7]
        t, v = doc.xref_get_key(page.xref, "Resources")
        if t == "xref":
            rx = int(v.split()[0])
            doc.xref_set_key(rx, f"XObject/{name}", "null")
        else:
            doc.xref_set_key(page.xref, f"Resources/XObject/{name}", "null")
    page._image_info = None


def _pic_keep_fn(words, m0, size):
    """Luat giu dong chu trong hinh (PICLENS/PICON) - mot ham chung cho
    redraw va liet ke truoc (S2-b/S1-full) de hai tap khong lech nhau."""
    from . import picture_text as PX

    def _keep(L):
        if not L.get("lens"):
            if L.get("old_min_conf") is not None:
                if float(L["old_min_conf"]) < PIC_WORD_CONF:
                    return False
            elif not L["words"] or any(c < PIC_WORD_CONF for _w, c in L["words"]):
                return False
        if not _PIC_WORD.search(L["text"]) or _PIC_URL.search(L["text"]):
            return False
        lr = _pic_px_to_page(L["bbox"], size, m0)
        la = max(0.01, lr.get_area())
        cov = sum((lr & w).get_area() for w in words if w.intersects(lr))
        return cov < 0.3 * la  # chu vector (nhan da dich) da nam o day -> khong ve chong

    return _keep


def _pic_strip_groups(page, imgs):
    """B3: nhom dai anh ngang xep sat nhau (>=3 dai, cao >= nua trang)."""
    _rects = []
    for _info in imgs:
        _rr = page.get_image_rects(_info[0], transform=True)
        if _rr:
            _rects.append((_info, _rr[0][0]))
    _rects.sort(key=lambda t: (round(t[1].x0), t[1].y0))
    _groups, _cur = [], []
    for _info, _r in _rects:
        if (_cur and abs(_r.x0 - _cur[-1][1].x0) <= 2 and abs(_r.x1 - _cur[-1][1].x1) <= 2
                and abs(_r.y0 - _cur[-1][1].y1) <= 2):
            _cur.append((_info, _r))
        else:
            if len(_cur) >= 3:
                _groups.append(_cur)
            _cur = [(_info, _r)]
    if len(_cur) >= 3:
        _groups.append(_cur)
    return [g for g in _groups if g[-1][1].y1 - g[0][1].y0 >= 0.5 * page.rect.height]


def enumerate_page_picture_lines(page, opts, state=None):
    """S2-b/S1-full: dong chu trong hinh cua trang ma _redraw_pdf_pictures
    SE gui dich (cung loc ung vien + _pic_keep_fn + PX.enumerate_lines).

    Bo qua: hinh nho/phu ca trang, hinh da ve o trang truoc (state
    'produced'), dai anh trong nhom ghep B3 (dong cua hinh ghep khac dong
    tung dai - liet ke o day se sai tap; nhom dai giu duong cu)."""
    if not (opts or {}).get("picture_text_redraw", True):
        return []
    from . import picture_text as PX
    import hashlib

    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    doc = page.parent
    parea = max(1.0, page.rect.width * page.rect.height)
    try:
        words = [fitz.Rect(w[:4]) for w in page.get_text("words")]
    except Exception:  # noqa: BLE001
        words = []
    done = (state or {}).get("produced") or {}
    imgs = page.get_images(full=True)
    try:
        strip_xrefs = {i[0] for g in _pic_strip_groups(page, imgs) for i, _r in g}
    except Exception:  # noqa: BLE001
        strip_xrefs = set()
    out = []
    seen_dig = set()
    for info in imgs:
        xref = info[0]
        if xref in strip_xrefs:
            continue
        try:
            rects = page.get_image_rects(xref, transform=True)
        except Exception:  # noqa: BLE001
            rects = []
        if not rects:
            continue
        r0, m0 = rects[0]
        if min(r0.width, r0.height) < PIC_MIN_PT or (r0 & page.rect).get_area() >= 0.85 * parea:
            continue
        if int(info[2] or 0) < PIC_MIN_PX or int(info[3] or 0) < PIC_MIN_PX:
            continue
        try:
            raw = _pic_bytes(doc, xref)
        except Exception:  # noqa: BLE001
            continue
        if not raw:
            continue
        dig = hashlib.md5(raw).hexdigest()
        if dig in done or dig in seen_dig:
            continue
        seen_dig.add(dig)
        keep = _pic_keep_fn(words, m0, (int(info[2]), int(info[3])))
        out.extend(PX.enumerate_lines(
            raw, keep_line=keep, dst=dst, src=src,
            settings=dict(opts, _page_no=page.number + 1)))
    return out


def _page_needs_ocr(page, opts):
    try:
        from .ocr_engine import SCAN_IMAGE_MIN_COVERAGE, decide_page_ocr, page_scan_coverage
        from .ocr_engine import page_text_visibility as _vis

        _t, _h = _vis(page)
        return decide_page_ocr(page.get_text("text"), opts,
                               has_scan_image=page_scan_coverage(page) >= SCAN_IMAGE_MIN_COVERAGE,
                               visible_char_count=(_t - _h) if _h else None)[0]
    except Exception:  # noqa: BLE001
        return False


def enumerate_pdf_picture_lines(path, pno, opts):
    """S1-full (pha dich, GUI): dong chu trong hinh cua 1 trang PDF goc.
    Trang scan -> [] (hinh trang scan da qua OCR trang, khong ve lai rieng).
    Luu y gioi han: luat chong chu vector xet tren chu trang GOC, pha ghi
    xet tren trang dich - dong sat nguong 30% co the lech 1 dong; dong sot
    van duoc gom lo o pha ghi, dong thua chi ton 1 ban dich cache."""
    try:
        doc = fitz.open(path)
    except Exception:  # noqa: BLE001
        return []
    try:
        if not (0 <= pno < len(doc)) or _page_needs_ocr(doc[pno], opts):
            return []
        return enumerate_page_picture_lines(doc[pno], opts)
    except Exception:  # noqa: BLE001
        return []
    finally:
        doc.close()


def enumerate_toc_titles(path, opts=None):
    """S2-b: tieu de muc luc (bookmarks) se dich o cuoi pha ghi - liet ke
    truoc de vao chung cua so lo voi chu trong hinh. Cung luat
    _needs_translation cua pdf_outline (co chu cai)."""
    try:
        doc = fitz.open(path)
    except Exception:  # noqa: BLE001
        return []
    try:
        # Cung luat khoang trang voi carry_outline: muc tro ngoai khoang
        # KHONG liet ke/gui dich (hoi quy dem 16/12 page_range E6).
        _sel = None
        if str((opts or {}).get("page_range") or "").strip():
            from . import page_range as _pr
            try:
                _sel = _pr.from_spec(opts.get("page_range"))
            except Exception:  # noqa: BLE001
                _sel = set()
        out = []
        for _lvl, title, _pg in doc.get_toc(simple=True) or []:
            if _sel is not None and not (isinstance(_pg, int) and (_pg - 1) in _sel):
                continue
            t = str(title or "")
            if any(ch.isalpha() for ch in t) and t not in out:
                out.append(t)
        return out
    except Exception:  # noqa: BLE001
        return []
    finally:
        doc.close()


def _redraw_pdf_pictures(page, translator, opts, report, pno, state):
    """N-B (1.6.8, PREP-7; user 2026-12-03 14:03 "Sửa luôn trên ảnh ấy"; MAC DINH BAT tu PICON 2026-12-04, user 07:42
    "Tôi đã bảo mọi chữ đều nhận diện đủ cơ mà"; cai dat "picture_text_redraw"):
    chu nam TRONG hinh raster cua trang co lop chu -> ve ban dich len chinh hinh (picture_text.redraw: xoa dung
    net chu, ve trong khung dong, chi thu nho; dong nghi ngo to vang dac tren hinh + khung vang co ghi chu).
    Khong ve duoc an toan -> hinh giu NGUYEN + khung vang quanh hinh, ban dich trong ghi chu (khong them chu
    len trang -> khong chong/tran). Bo qua: hinh nho, hinh phu gan ca trang (trang scan da qua OCR), dong co chu
    lop vector (nhan da dich) chong len, dong rac (conf < PIC_WORD_CONF / khong co tu that). Kich thuoc + vi tri
    hinh khong doi (thay byte cung xref). Moi loi -> giu hinh (fail soft, ghi log)."""
    if not opts.get("picture_text_redraw", True):
        return 0
    from . import picture_text as PX

    PX.drain_warnings()  # PICLENS: bo dem thong bao Lens chi cho trang nay
    doc = page.parent
    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    gl, sp = dict(opts.get("glossary", {}) or {}), opts.get("specialty", "general")
    parea = max(1.0, page.rect.width * page.rect.height)
    try:
        words = [fitz.Rect(w[:4]) for w in page.get_text("words")]
    except Exception:  # noqa: BLE001
        words = []
    done = state.setdefault("produced", {})  # md5 byte MOI -> info (hinh dung chung nhieu trang)
    n_new = 0

    # 1.6.8.6 tich hop lane A: sua occurrence tung dong chu trong hinh
    # PDF phai mang dung trang + ma doan nhu danh muc (pic<md5[:6]>-lNN;
    # dai bia ghep khong co md5 tung dai -> pic-lNN), ban sua tay xoa
    # vang nghi OCR cua dung dong (user_edit), va moi dong ghi vao
    # report["pic_lines"] cho so pha ghi (persist_write_ledger).
    def _pic_seg(dig6, idx):
        if dig6:
            return f"p{pno + 1:04d}-pic{dig6}-l{idx or 0:02d}"
        return f"p{pno + 1:04d}-pic-l{idx or 0:02d}"

    def _make_tl(dig6, capture):
        def _tl(t, idx=None, line=None):
            seg = _pic_seg(dig6, idx)
            out = _translate_one(
                translator, t, src, dst, gl, sp, report,
                f"Trang {pno + 1}: {seg}")
            _ue = bool(getattr(translator, "last_user_edit", False)
                       or getattr(translator, "last_no_translate", False))
            capture.append({
                "page": pno + 1, "seg_id": seg, "bbox": None,
                "orig": str(t or ""), "trans": str(out or ""),
                "flags": ["edited"] if _ue else []})
            if _ue:
                return out, {"user_edit": True}
            return out

        return _tl

    def _make_line_ctx(dig6):
        def _line_ctx(idx, _line):
            fn = getattr(translator, "segment_context", None)
            return fn(pno + 1, _pic_seg(dig6, idx)) if fn else None

        return _line_ctx

    def _ledger_pic_lines(capture, kept=False):
        if not capture:
            return
        rows = []
        for _r in capture:
            _row = dict(_r)
            if kept and "edited" not in _row["flags"]:
                _row["trans"] = _row["orig"]
                _row["flags"] = list(_row["flags"]) + ["pic_kept"]
            rows.append(_row)
        report.setdefault("pic_lines", []).extend(rows)

    def _nr(_s, _t):
        return bool(getattr(translator, "last_needs_review", False) or getattr(translator, "last_was_offline", False))

    def _pf_lines(texts):  # S2: gom lo chu trong hinh
        fn = getattr(translator, "prefetch_google", None)
        if fn is not None and texts:
            fn(list(texts), src, dst, gl, sp)

    import hashlib

    _pg_prog = (state or {}).get("_progress") if isinstance(state, dict) else None
    _imgs = page.get_images(full=True)
    # S2-b/S1-full: liet ke dong chu trong hinh trang nay + cac trang ke
    # tiep (toi khi du ~1 lo day, toi da 8 trang) vao cua so miss chung
    # (muc luc da gom tu dau pha ghi / pha dich), roi tieu thu 1 lan theo
    # lo day vao TM ben. Ve lai tung hinh sau do chi hit cache. Liet ke
    # dung cung ham loc voi redraw nen khong gui thua; trang scan ke tiep
    # bo qua (khong ve lai hinh rieng). Loi -> duong cu tung hinh.
    _wq = getattr(translator, "window_queue", None)
    if callable(_wq) and isinstance(state, dict):
        try:
            _lines = enumerate_page_picture_lines(page, opts, state)
            _chars = sum(len(t) for t in _lines)
            _src_doc = state.get("_src_doc")
            _range_sel = state.get("_range_sel")
            _look = 0
            while (_src_doc is not None and _chars < 4400 and _look < 8  # 1.6.8.8
                   and pno + 1 + _look < len(_src_doc)):
                _np = pno + 1 + _look
                _look += 1
                if _range_sel is not None and _np not in _range_sel:
                    continue
                if _page_needs_ocr(_src_doc[_np], opts):
                    continue
                _more = enumerate_page_picture_lines(_src_doc[_np], opts, state)
                _lines.extend(_more)
                _chars += sum(len(t) for t in _more)
            if _lines:
                _wq(_lines, src, dst, gl, sp)
            _wc = getattr(translator, "window_consume", None)
            if callable(_wc):
                _wc()
        except Exception as _e_win:  # noqa: BLE001 - chi la toi uu
            if type(_e_win).__name__ in ("LensWaitStopped", "LayoutExportCancelled"):
                raise
            _silent(report, "pic_window", _e_win, pno)
    # B3 (1.6.8.4): bia gom nhieu DAI anh ngang xep sat nhau (2pdf: 13 dai)
    # -> ghep thanh 1 hinh, gui Lens 1 lan, ve lai roi tach ve dung tung
    # dai. Chu cat qua dai (ESSENTIALS doc) co co hoi doc duoc; it nhat
    # khong con vang tung manh. Loi -> de vong thuong xu ly tung dai.
    _strip_done = set()
    try:
        for _grp in _pic_strip_groups(page, _imgs):
            from PIL import Image as _PILImage

            _parts = []
            for _info, _r in _grp:
                _raw = _pic_bytes(doc, _info[0])
                if not _raw:
                    _parts = []
                    break
                _parts.append((_info, _r, _PILImage.open(io.BytesIO(_raw)).convert("RGB")))
            if not _parts:
                continue
            _W = max(im.width for _i, _r, im in _parts)
            _scaled = []
            for _info, _r, im in _parts:
                _h = max(1, round(im.height * _W / im.width))
                _scaled.append((_info, _r, im.resize((_W, _h)) if im.width != _W else im))
            _merged = _PILImage.new("RGB", (_W, sum(im.height for _i, _r, im in _scaled)), "white")
            _y = 0
            for _info, _r, im in _scaled:
                _merged.paste(im, (0, _y))
                _y += im.height
            _buf = io.BytesIO()
            _merged.save(_buf, "PNG")
            _cap = []
            _new, _res = PX.redraw(
                _buf.getvalue(), _make_tl("", _cap), _nr, dst=dst, src=src,
                settings=dict(opts, _page_no=pno + 1),
                prefetch_lines=_pf_lines,
                line_context=_make_line_ctx(""))
            if _new is None:
                _ledger_pic_lines(_cap, kept=True)
                continue
            _ledger_pic_lines(_cap)
            _out = _PILImage.open(io.BytesIO(_new)).convert("RGB")
            if _out.size != _merged.size:
                _out = _out.resize(_merged.size)
            _y = 0
            for _info, _r, im in _scaled:
                _strip = _out.crop((0, _y, _W, _y + im.height))
                _y += im.height
                _sb = io.BytesIO()
                _strip.save(_sb, "PNG")
                _pic_replace(page, _info[0], _sb.getvalue())
                _strip_done.add(_info[0])
            report["pictures_redrawn"] = int(report.get("pictures_redrawn", 0) or 0) + 1
            report["pic_strip_groups"] = int(report.get("pic_strip_groups", 0) or 0) + 1
            n_new += 1
    except Exception as _e_strip:  # noqa: BLE001
        if type(_e_strip).__name__ == "LensWaitStopped":
            raise
        _silent(report, "pic_strips", _e_strip, pno)
        _strip_done = set()
    for _ii, info in enumerate(_imgs):
        if _pg_prog:  # 1.6.8.3 N4a: "Dang ghi ...: trang x/y - chu trong hinh i/n"
            _progress_detail(_pg_prog[0], _pg_prog[1], _pg_prog[2], "pic", _ii + 1, len(_imgs))
        xref = info[0]
        if xref in _strip_done:
            continue  # B3: dai da ve trong hinh ghep
        try:
            rects = page.get_image_rects(xref, transform=True)
        except Exception:  # noqa: BLE001
            rects = []
        if not rects:
            continue
        r0, m0 = rects[0]
        if min(r0.width, r0.height) < PIC_MIN_PT or (r0 & page.rect).get_area() >= 0.85 * parea:
            continue
        if int(info[2] or 0) < PIC_MIN_PX or int(info[3] or 0) < PIC_MIN_PX:
            continue
        try:
            raw = _pic_bytes(doc, xref)
        except Exception as e:  # noqa: BLE001
            _silent(report, "pic_bytes", e, pno)
            continue
        if not raw:
            continue
        dig = hashlib.md5(raw).hexdigest()
        if dig in done:  # hinh da ve lai o trang truoc -> KHONG dich lai; xref khac cung byte -> thay cung byte moi
            _done_v = done[dig]
            new0, res = _done_v[0], _done_v[1]
            _done_lines = _done_v[2] if len(_done_v) > 2 else []
            if new0 is not None and isinstance(res, dict):
                try:
                    _pic_replace(page, xref, new0)
                    report["pictures_redrawn"] = int(report.get("pictures_redrawn", 0) or 0) + 1
                    # So pha ghi: dong chu hinh dung chung van la doan cua
                    # trang nay (ma doan doi theo trang, khong dich lai).
                    _ledger_pic_lines([
                        dict(_r, page=pno + 1,
                             seg_id=_pic_seg(
                                 dig[:6],
                                 int(str(_r.get("seg_id") or "l0")
                                     .rsplit("-l", 1)[-1] or 0)))
                        for _r in _done_lines])
                except Exception as e:  # noqa: BLE001
                    _silent(report, "pic_replace", e, pno)
                    continue
        else:
            _keep = _pic_keep_fn(words, m0, (int(info[2]), int(info[3])))
            _cap = []
            try:
                new, res = PX.redraw(
                    raw, _make_tl(dig[:6], _cap), _nr, keep_line=_keep,
                    dst=dst, src=src,
                    settings=dict(opts, _page_no=pno + 1),
                    prefetch_lines=_pf_lines,
                    line_context=_make_line_ctx(dig[:6]))
            except Exception as e:  # noqa: BLE001
                if type(e).__name__ == "LensWaitStopped":
                    raise
                _silent(report, "pic_redraw", e, pno)
                continue
            if new is not None:
                try:
                    _pic_replace(page, xref, new)
                except Exception as e:  # noqa: BLE001
                    _silent(report, "pic_replace", e, pno)
                    new, res = None, "khong_thay_duoc_hinh"
            if new is not None:
                done[dig] = (new, res, list(_cap))  # byte GOC -> ket qua (hinh cung byte o trang sau: thay ngay, khong dich lai)
                try:
                    done[hashlib.md5(_pic_bytes(doc, xref) or b"").hexdigest()] = (None, res, [])  # xref da thay
                except Exception:  # noqa: BLE001
                    pass
                _ledger_pic_lines(_cap)
                report["pictures_redrawn"] = int(report.get("pictures_redrawn", 0) or 0) + 1
                report["pic_doubt_lines"] = int(report.get("pic_doubt_lines", 0) or 0) + len(res.get("yellow_boxes") or ())
                n_new += 1
            elif res in ("khong_co_chu", "da_la_ngon_ngu_dich", "khong_doi"):
                continue
            else:
                _ledger_pic_lines(_cap, kept=True)
                # PICON: moi truong hop khac (ke ca loi / bo dich loi) -> hinh giu nguyen + khung VANG + bao (khong im lang)
                trs, raw_lines, failed = [], [], False
                if str(res).startswith("loi:LensPictureFailed"):
                    # 1.6.8.3 R3/X2: Chi Lens - Lens khong doc duoc hinh -> KHONG doc lai (cung anh -> cung ket qua, khong
                    # chu may): giu hinh goc + khung VANG ca hinh + bao (khong giu goc im lang - M3)
                    # Lane A 15/12: cache-only (ghi tu phan da dich) chua co ban
                    # doc da luu -> noi dung that, khong noi "Lens khong doc duoc".
                    _co_pic = "cache_only" in str(res)
                    _flag_add(report, pno, r0, "pic_kept", style="frame",
                              detail=["(chưa có bản đọc đã lưu cho hình này - đang ghi từ phần đã dịch, "
                                       "không gọi Lens lại)" if _co_pic
                                      else "(Google Lens không đọc được hình này)"])
                    report.setdefault("picture_kept", []).append({"page": pno + 1, "xref": xref, "why": res,
                                                                  "untranslated": True})
                    report["pic_untranslated"] = int(report.get("pic_untranslated", 0) or 0) + 1
                    report["warnings"].append(
                        f"Trang {pno + 1}: chưa có bản đọc đã lưu cho 1 hình (đang ghi từ phần đã dịch,"
                        " không gọi Lens lại) - giữ nguyên hình gốc và TÔ VÀNG khung hình để bạn kiểm tra"
                        if _co_pic else
                        f"Trang {pno + 1}: Google Lens không đọc được 1 hình - giữ nguyên hình gốc"
                        " và TÔ VÀNG khung hình để bạn kiểm tra")
                    continue
                try:
                    from . import imageprep

                    _prgb = imageprep.load_image(io.BytesIO(raw))
                    raw_lines = [L for L in PX.ocr_lines_checked(
                        _prgb, src, dict(opts, _page_no=pno + 1))
                                 if _keep(L) and not PX.is_dst_lang(L["text"], dst)
                                 and PX.is_text_like(L, _prgb)]  # FIX-PC1 (a): net ve doc thanh chu -> bo
                except Exception as e:  # noqa: BLE001
                    if type(e).__name__ == "LensWaitStopped":
                        raise
                    _silent(report, "pic_fallback", e, pno)
                for L in raw_lines:
                    try:
                        t = str(_tl(L["text"]) or "").strip()
                    except Exception as e:  # noqa: BLE001
                        _silent(report, "pic_fallback", e, pno)
                        failed, t = True, ""
                    if t:
                        trs.append(f"{L['text']} → {t}")
                if not raw_lines:
                    if str(res).startswith(("loi:", "loi_dich:")):
                        report.setdefault("picture_kept", []).append({"page": pno + 1, "xref": xref, "why": res})
                    continue
                _pic_line_marks(report, pno, raw_lines, (int(info[2]), int(info[3])), m0, _prgb)  # FIXC5B §20.6
                if failed or not trs:
                    _flag_add(report, pno, r0, "pic_kept", style="frame", detail=[L["text"] for L in raw_lines])
                    report.setdefault("picture_kept", []).append({"page": pno + 1, "xref": xref, "why": res,
                                                                  "untranslated": True})
                    report["pic_untranslated"] = int(report.get("pic_untranslated", 0) or 0) + 1
                    report["warnings"].append(f"Trang {pno + 1}: " + _wmsg_pt(
                        "pc_pic_untranslated_pdf", t=" / ".join(L["text"] for L in raw_lines)[:160]))
                    continue
                _flag_add(report, pno, r0, "pic_kept", style="frame", detail=trs)
                # B5 (1.6.8.4): in ban dich chu nho ngay duoi hinh khi cho
                # trong do duoc du (khong de chu/hinh khac, trong trang).
                # Het cho -> giu ghi chu nhu cu.
                try:
                    _cap = " · ".join(trs)
                    _lines = max(1, int(len(_cap) / max(10.0, r0.width / 4.2)) + 1)
                    _cr = fitz.Rect(r0.x0, r0.y1 + 2, r0.x1, r0.y1 + 2 + _lines * 10)
                    if (_cr.y1 <= page.rect.y1 - 18
                            and not any(w.intersects(_cr) for w in words)):
                        _spec = resolve_font(dst)
                        _rc = page.insert_textbox(
                            _cr, _cap, fontsize=7.5, fontname=_spec["fontname"],
                            fontfile=_spec.get("fontfile"), color=(0.25, 0.25, 0.25))
                        if _rc >= 0:
                            report["pic_captions"] = int(report.get("pic_captions", 0) or 0) + 1
                except Exception as _e_cap:  # noqa: BLE001
                    _silent(report, "pic_caption", _e_cap, pno)
                report.setdefault("picture_kept", []).append({"page": pno + 1, "xref": xref, "why": res})
                report["warnings"].append(f"Trang {pno + 1}: " + _wmsg_pt("p7_pic_kept_pdf", t=" / ".join(trs)[:160]))
                continue
        if isinstance(res, dict):
            _rr = report.setdefault("pictures_redrawn_rects", {}).setdefault(str(pno + 1), [])
            for _r, _m in rects:
                _rr.append([round(_r.x0, 2), round(_r.y0, 2), round(_r.x1, 2), round(_r.y1, 2)])
        for bx in (res.get("yellow_boxes") or ()) if isinstance(res, dict) else ():
            for _r, _m in rects:
                _flag_add(report, pno, _pic_px_to_page(bx, res.get("size") or (info[2], info[3]), _m), "pic_doubt",
                          style="frame", detail=[f"{bx[4]} → {bx[5]}"])
        _yo = (res.get("yellow_outside") or ()) if isinstance(res, dict) else ()
        if _yo:  # FIX-PC1 (a): cho can xem lai nam tren net hinh -> KHUNG vang quanh CA hinh + chu thich (khong to len hinh)
            for _r, _m in rects:
                _flag_add(report, pno, _r, "pic_doubt", style="frame", detail=[f"{a} → {b}" for a, b in _yo])
            report["pic_doubt_lines"] = int(report.get("pic_doubt_lines", 0) or 0) + len(_yo)
    try:  # PICLENS: Lens loi / Lens doc khac tren hinh cua trang nay -> thong bao (khong im lang)
        _pend = int(PX.lens_stats().get("pending") or 0)
        if _pend:  # che do Tu dong: hinh doc bang may -> doc lai bang Lens khi dung lai duoc
            report["ocr_lens_pending_pics"] = int(report.get("ocr_lens_pending_pics") or 0) + _pend
        for _w in PX.drain_warnings():
            report["warnings"].append(f"Trang {pno + 1}: " + _w)
    except Exception as e:  # noqa: BLE001
        _silent(report, "pic_lens_warn", e, pno)
    if n_new:
        report["pictures_redrawn_pages"] = sorted(set(report.get("pictures_redrawn_pages", []) + [pno + 1]))
    return n_new


HL_CAP = 0.2  # N21: MuPDF Highlight loi 2 dau tron ~0.2 x chieu cao moi ben (do tren PyMuPDF 2.1)


def _hl_tall(q):
    """N21: khung ma 2 dau tron cua Highlight tran ro ra ngoai chu: khung HEP so voi chieu cao (rong < ~1.15 x cao:
    chu to 1-2 ky tu, nhan le). Dong chu binh thuong (rong) giu Highlight nhu 1.6.7."""
    try:
        q = fitz.Rect(q)
        return 2 * HL_CAP * q.height > 0.35 * max(q.width, 0.01)
    except Exception:  # noqa: BLE001
        return False


def _rect_union(rs):
    u = fitz.Rect(rs[0])
    for x in rs[1:]:
        u |= fitz.Rect(x)
    return u


def _flag_dark_bg(page, r):
    """Nen duoi khung danh dau toi (do sang trung vi < 0.55) -> True."""
    try:
        R = _rect_union(r) if isinstance(r, list) else fitz.Rect(r)
        pm = page.get_pixmap(dpi=48, clip=R, alpha=False, annots=False)
        if pm.width * pm.height == 0:
            return False
        import statistics

        sm = pm.samples
        n = pm.n
        lum = [(0.299 * sm[i] + 0.587 * sm[i + 1] + 0.114 * sm[i + 2]) / 255.0 for i in range(0, len(sm) - n + 1, n)]
        return statistics.median(lum) < 0.55
    except Exception:  # noqa: BLE001
        return False


def _flag_line_rects(page_words, rect):
    """FIXEYE-3 (H, G2 v2 tr.3 o Ceftriaxone: gach song ve theo khung dong GOC rot dung giua dong dich
    ben duoi "12 hours. Children 100" -> trong nhu in de): khung danh dau = TUNG DONG CHU THAT cua
    trang dich nam trong khung (tu chong >= 70 % chieu cao cua no). Khong co chu (vung giu goc =
    anh) -> [] (dung khung cu)."""
    try:
        R = fitz.Rect(rect)
        lines = {}
        for w in page_words:
            wr = fitz.Rect(w[:4])
            h = max(0.1, wr.height)
            ov_y = min(wr.y1, R.y1) - max(wr.y0, R.y0)
            ov_x = min(wr.x1, R.x1) - max(wr.x0, R.x0)
            if ov_y < 0.7 * h or ov_x < 0.5 * max(0.1, wr.width):
                continue
            key = (w[5], w[6]) if len(w) > 6 else (0, round(wr.y0))
            lines[key] = (lines[key] | wr) if key in lines else wr
        if lines and len(page_words[0]) > 6:
            # FIXEYE-5 (G1 v3 tieu de 'Ly giải tế bào T': ban dich DAI hon khung goc -> to vang chi
            # 'Ly giải tế', 'bào T' khong vang): to TRON dong chu that da cham khung (cung khoi + dong).
            for w in page_words:
                key = (w[5], w[6])
                if key in lines:
                    lines[key] |= fitz.Rect(w[:4])
        return [lines[k] for k in sorted(lines, key=lambda k: (lines[k].y0, lines[k].x0))]
    except Exception:  # noqa: BLE001
        return []


def _fold_ci(t):
    """FIX-F9b (e): chuoi so sanh 'giong goc' - bo dau (ca Đ/đ), khong phan biet hoa, bo khoang trang/dau cau."""
    import unicodedata

    t = unicodedata.normalize("NFD", str(t or "").replace("Đ", "D").replace("đ", "d"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", t.casefold())


def _scan_same_untranslated(text, trans, src, dst=None):
    """FIX-F9b (e, F8 G2 p9 that: 'Hen' -> 'Hen', 'ĐTĨB' -> 'DTIB' khong vang): ban dich tren duong SCAN la
    ban goc chua dich? (1) chi khac DAU / hoa-thuong (bo dau = chu da bi doi) -> True; (2) giong het (bo
    khoang trang) + khoi ngan (<= 4 tu) hoac khong co tu >= 4 chu + co TU THAT cua ngon ngu goc -> True
    (cung luat duong text _same_block_has_word). So / ky hieu / ten viet tat giu nguyen -> False."""
    a, b = str(text or "").strip(), str(trans or "").strip()
    if not a or not b or not re.search(r"[^\W\d_]", a):
        return False
    fa, fb = _fold_ci(a), _fold_ci(b)
    if not fa or fa != fb:
        return False
    if re.sub(r"\s+", "", a) != re.sub(r"\s+", "", b):
        # khac dau / hoa-thuong ma bo dau giong nhau: ban dich chi la ban goc bi bo dau
        if _fold_ci(a) == _fold_ci(b) and a.casefold() != b.casefold():
            return True  # chi khac DAU (ĐTĨB -> DTIB): chu goc bi bo dau, khong phai ban dich
    if len(a.split()) <= 4 or not _WORDISH_RE.search(b):
        if a == b and _glossary_keeps_source(a, src, dst):
            return False  # PREP-8 C2: thuat ngu tu dien co y giu nguyen (giong het tung ky tu) - khong phai chua dich
        return _scan_src_word_left(a, src, dst)
    return False


def _scan_src_word_left(text, src, dst):
    """Khoi giong het goc tren trang scan co TU CUA NGON NGU GOC chua dich? vi<->en: tu co trong tu dien goc
    va (khong phai tu cua ngon ngu dich, hoac ngan <= 3 chu nhu 'Hen', 'Ho'); ten thuoc / ten Latin (khong co
    trong tu dien goc, hoac la tu chung 2 ngon ngu nhu 'virus') -> khong vang. Ngon ngu khac: luat duong text."""
    sl, dl = str(src or "").lower()[:2], str(dst or "").lower()[:2]
    try:
        from .en_lexicon import EN_LOWER
        from .vi_lexicon import VI_WORDS
    except Exception:  # noqa: BLE001
        return _same_block_has_word(text, src)
    if {sl, dl} != {"vi", "en"}:
        return _same_block_has_word(text, src)
    sd, dd = (VI_WORDS, EN_LOWER) if sl == "vi" else (EN_LOWER, VI_WORDS)
    for tok in re.findall(r"[^\W\d_]+", str(text or "")):
        if len(tok) < 2 or (tok.isupper() and len(tok) <= 4):
            continue
        low = tok.lower()
        if sl == "vi" and any(ord(c) > 127 for c in low):
            return True  # chu co dau tieng Viet con nguyen tren ban dich tieng Anh
        if low in sd and (low not in dd or len(low) <= 3):
            return True
    return False


def _flag_drawn_rects(blocks, li, group, drawn, words=None):
    """FIX-F9b (C2): khung CHU DICH DA VE cho dong OCR li. Dong le: chu da ve cua chinh no. Dong trong
    doan/tieu de nhieu dong (ban dich duoc dan lai ca doan): (1) dong dich chua NGUYEN tu goc >= 4 chu cua
    dong (ten rieng / tu doc sai giu nguyen: 'Xaegleria'); (2) dong dich o CUNG vi tri tuong doi theo so ky
    tu trong doan (+-1 dong). Khong co chu da ve -> [] (dung khung goc)."""
    if li is None:
        return []
    if not group or len(group) <= 1:
        return [r for r, _t in drawn.get(li, ())]
    src_txt = [(blocks[i].get("text") or "").strip() for i in group]
    tot = float(sum(len(t) + 1 for t in src_txt)) or 1.0
    pos = 0.0
    a = b = 0.0
    for i, t in zip(group, src_txt):
        if i == li:
            a, b = pos / tot, (pos + len(t) + 1) / tot
        pos += len(t) + 1
    dl = [(r, t) for i in group for r, t in drawn.get(i, ())]
    if not dl:
        return []
    dtot = float(sum(len(t) + 1 for _r, t in dl)) or 1.0
    out, dpos = [], 0.0
    # FIX-F10 (4, REPLAY-F10 G2 p2 do that: 1 dong nghi ngo 'Diazepam: lieu...' to vang 4/5 dong dich vi tu 'diazepam'
    # (tu DOC DUNG) lap lai o dong khac; 'Globulin'/'test'/'SAT' tuong tu -> vang 84-100 % trang): chi tim theo
    # TU DANG NGO (words) cua dong - ten rieng / tu doc sai giu nguyen ('Xaegleria') van tim ra dong dich cua no;
    # tu doc dung khac cua dong khong keo vang sang dong dich khac. Khong co tu dang ngo -> chi theo vi tri.
    _src_w = [blocks[li].get("text") or ""] if words is None else list(words)
    toks = {w.casefold() for x in _src_w for w in re.findall(r"[^\W\d_]{4,}", str(x or ""))}
    if words is not None:
        # V168-NEXT-7 (a, live G2 p6 06/12 that: Lens doc 'Ca⁺⁺' -> 'Cat,'; Google giu 'Cat,' -> 'of Cat,' nam o DONG
        # DICH 2 cua doan, vang theo vi tri tuong doi roi vao dong 1 -> loi KHONG vang): tu dang ngo NGAN (2-3 ky tu,
        # truoc day bi bo vi chi tim tu >= 4 chu cai) cung tim NGUYEN TU tren chu da ve (khop dung chu hoa/thuong, bo
        # dau cau 2 dau). Moi tu dang ngo deu tim thay -> vang DUNG cac dong dich chua no (khong theo vi tri). Con tu
        # khong tim thay (may dich da doi) -> vi tri tuong doi +-1 dong dich + dong chua tu tim thay (khong de sot).
        _strip = "\"'“”‘’()[]{}.,;:!?…·*•"

        def _core(x):
            return str(x or "").strip().strip(_strip)

        _dtok = [[_core(w) for w in t.split()] for _r, t in dl]
        _dlet = [[w.casefold() for w in re.findall(r"[^\W\d_]{4,}", t)] for _r, t in dl]
        _hits, _miss = set(), 0
        for x in _src_w:
            c = _core(x)
            if len(c) < 2:
                continue
            if len(c) < 4:
                ln = [k for k, tk in enumerate(_dtok) if c in tk]
                ok = 1 <= len(ln) <= 2
            else:
                cf = _fold_ci(c) or c.casefold()  # bo dau: Lens 'interíeron' ~ dich 'interieron'
                lets = {_fold_ci(w) for w in re.findall(r"[^\W\d_]{4,}", c)}
                ln = [k for k, tk in enumerate(_dtok) if any((_fold_ci(w) or w.casefold()) == cf for w in tk)
                      or (lets and lets & {_fold_ci(w) for w in _dlet[k]})]
                ok = bool(ln)
            if ok:
                _hits.update(ln)
            else:
                _miss += 1
        if _hits or _miss:
            if not _miss:
                return [dl[k][0] for k in sorted(_hits)]
            _pos = []
            dpos2 = 0.0
            for k, (r, t) in enumerate(dl):
                da, db = dpos2 / dtot, (dpos2 + len(t) + 1) / dtot
                dpos2 += len(t) + 1
                if (min(db, b + 0.02) - max(da, a - 0.02)) >= 0.15 * max(1e-6, db - da):
                    _pos.append(k)
            if _pos:
                _pos = list(range(max(0, min(_pos) - 1), min(len(dl), max(_pos) + 2)))
            return [dl[k][0] for k in sorted(set(_pos) | _hits)]
    for r, t in dl:
        da, db = dpos / dtot, (dpos + len(t) + 1) / dtot
        dpos += len(t) + 1
        # FIX-F10 (4): dong dich chi cham MEP vung vi tri (+-0.02) khong tinh - phai phu >= 15 % dong dich
        hit_pos = (min(db, b + 0.02) - max(da, a - 0.02)) >= 0.15 * max(1e-6, db - da)
        hit_tok = bool(toks) and any(w.casefold() in toks for w in re.findall(r"[^\W\d_]{4,}", t))
        if hit_pos or hit_tok:
            out.append(r)
    return out


_INV_PUNCT = ":;%"
_INV_BLOCK_WHY = frozenset({"kept", "kept_part", "inv", "budget", "page"})


def _inv_tokens(t):
    import unicodedata

    t = unicodedata.normalize("NFC", str(t or ""))
    out = []
    for w in t.split():
        w = w.strip("\"'“”‘’()[]{}.,;:!?…·-–—*•")
        if w:
            out.append(w.casefold())
    return out


_INV6_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)


def _inv_untouched_src(src_page, page, report, pno):
    """FIX-F9c (C9): span chu GOC (>= 3 tu >= 3 chu cai) con nguyen ven tren trang dich (cung font, co,
    chu, khung lam tron 0.5 pt) va khong co vet vang nao phu >= 30 % -> TO VANG DAM + log INV-06.
    Trang giu nguyen ca trang co ly do (tai lieu tham khao / chot do-no-harm) bo qua (da bao rieng).
    Chi them danh dau, khong doi chu. Tra so span da danh dau."""
    pg = pno + 1
    if any((x[0] if isinstance(x, (list, tuple)) else x) == pg for x in report.get("preserved_pages") or ()):
        return 0
    if any(isinstance(d, dict) and d.get("page") == pg for d in report.get("dnh_pages") or ()):
        return 0

    def _spans(p):
        out = []
        for b in p.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    if sp["text"].strip():
                        out.append((sp["font"], round(sp["size"], 1), sp["text"],
                                    tuple(round(v * 2) / 2 for v in sp["bbox"])))
        return out

    have = set(_spans(page))
    marks = (report.get("_flag_marks") or {}).get(pno) or []
    mrects = [fitz.Rect(m[0]) if not isinstance(m[0], list) else _rect_union(m[0]) for m in marks]
    n = 0
    for sp in _spans(src_page):
        if sp not in have or len(_INV6_WORD.findall(sp[2])) < 3:
            continue
        r = fitz.Rect(sp[3])
        if any((r & m).get_area() >= 0.3 * max(0.01, r.get_area()) for m in mrects):
            continue
        n += 1
        _flag_add(report, pno, tuple(r), "inv")
        mrects.append(r)
        log_event("WARNING", "INV-06", f"Trang {pg}: dong chu goc con nguyen, chua dich, chua vang: {sp[2][:60]}",
                  {"page": pg})
        report.setdefault("inv_violations", []).append(
            {"page": pg, "code": "INV-06", "ref": "", "msg": "chu goc con nguyen: " + sp[2][:60]})
    if n:
        report["inv_pages"] = sorted(set(report.get("inv_pages") or []) | {pg})
        report["warnings"].append(f"Trang {pg}: {n} dòng chữ gốc còn nguyên chưa dịch - đã tô vàng để bạn xem lại")
    return n


def _inv_visible_words(page, words):
    """FIX-F9c/F9d: loai cac chu chi thuoc LOP CHU AN (get_texttrace type 3 hoac opacity 0) - lop tim kiem cua
    dong giu goc tren trang scan, khong ve ra man hinh. So theo KY TU (2 lop chong khit nhau nen so khung span
    khong phan biet duoc): chu duoc giu neu >= 80 % ky tu cua no co ky tu NHIN THAY cung ma nam trong khung chu.
    Loi -> tra nguyen danh sach (hanh vi cu)."""
    try:
        import collections as _co
        vis, inv = [], []
        for t in page.get_texttrace():
            hidden = int(t.get("type", 0)) == 3 or float(t.get("opacity", 1.0)) <= 0.0
            for ch in t.get("chars") or ():
                try:
                    u = chr(ch[0])
                    bx = ch[3]
                    c = ((bx[0] + bx[2]) / 2.0, (bx[1] + bx[3]) / 2.0)
                except Exception:  # noqa: BLE001
                    continue
                (inv if hidden else vis).append((u, c))
        if not inv:
            return words
        # 1.6.8.3 (do PC G2/G5: 553 nghin phep so diem-trong-khung = 18-23 s/trang): chia ky tu nhin thay theo DAI
        # doc 8 pt -> moi tu chi so voi ky tu cung dai (ket qua Y HET: van dung wr.contains cho tung ky tu).
        _BAND = 8.0
        _bands = _co.defaultdict(list)
        for u, c in vis:
            _bands[int(c[1] // _BAND)].append((u, c))
        out = []
        for w in words:
            wr = fitz.Rect(w[:4])
            letters = [c for c in str(w[4]) if not c.isspace()]
            if not letters:
                out.append(w)
                continue
            _cand = []
            for _bi in range(int(wr.y0 // _BAND) - 1, int(wr.y1 // _BAND) + 2):
                _cand.extend(_bands.get(_bi, ()))
            have = _co.Counter(u for u, c in _cand if wr.contains(fitz.Point(*c)))
            hit = 0
            for c in letters:
                if have[c] > 0:
                    have[c] -= 1
                    hit += 1
            if hit >= 0.8 * len(letters):
                out.append(w)
        return out
    except Exception:  # noqa: BLE001
        return words


def _inv_check_page(page, report, pno):
    """FIX-F9b (ROOTCAUSE2 C1) CHOT BAT BIEN CUOI TRANG (sau moi buoc ve, truoc to vang + luu). Voi tung khoi
    da dich (duong text: _inv_plan tu _dnh_plan; duong scan: report['_inv']): INV-01 moi tu cua ban dich co
    tren trang trong vung khoi (so dung tung chu, dem ':' ';' '%'); INV-02 chu da ve nam trong khung (o bang:
    khong xuong duoi o); INV-03 chu cua 2 khoi khac nhau khong de nhau; INV-04 khoi giu goc phai co vang;
    INV-05 khoi co vang -> vang tren MOI dong chu da ve. Vi pham -> TO VANG DAM len chu da ve (khong co chu
    -> khung goc) + log 'INV-xx'. Chi THEM danh dau, khong bao gio di chuyen / xoa chu."""
    n_bad = 0
    try:
        pw = page.get_text("words")
    except Exception:  # noqa: BLE001
        return 0
    marks = (report.get("_flag_marks") or {}).get(pno) or []
    mrects = [fitz.Rect(m[0]) if not isinstance(m[0], list) else _rect_union(m[0]) for m in marks]
    entries = list((report.get("_inv") or {}).get(pno) or ())
    for p in (report.get("_inv_plan") or {}).get(pno) or ():
        try:
            if not p.get("trans") or p.get("kind") not in ("block", "cell"):
                continue
            reg = fitz.Rect(p.get("rect") or p.get("bbox") or _dnh_bb(p["block"]))
            entries.append({"id": p.get("ref") or "", "trans": str(p["trans"]), "drawn": [reg],
                            "region": tuple(reg), "cell": p.get("kind") == "cell", "group": None, "text_path": True})
        except Exception:  # noqa: BLE001
            continue

    def _bad(code, e, rects, msg):
        nonlocal n_bad
        n_bad += 1
        log_event("WARNING", code, f"Trang {pno + 1}: {e.get('id')}: {msg}", {"page": pno + 1})
        report.setdefault("inv_violations", []).append({"page": pno + 1, "code": code, "ref": e.get("id"), "msg": msg})
        for r in rects:
            _flag_add(report, pno, tuple(r), "inv")

    # gom theo nhom (doan scan dan lai: ban dich cua ca doan nam trong cac dong cua doan)
    groups = {}
    for e in entries:
        k = ("g", e["group"]) if e.get("group") is not None else ("e", id(e))
        groups.setdefault(k, []).append(e)
    for k, es in groups.items():
        try:
            reg = fitz.Rect(es[0]["region"])
            drawn = []
            for e in es:
                reg |= fitz.Rect(e["region"])
                drawn.extend(fitz.Rect(r) for r in e.get("drawn") or ())
            for r in drawn:
                reg |= r
            reg = fitz.Rect(reg.x0 - 3, reg.y0 - 3, reg.x1 + 3, reg.y1 + 3)
            trans = " ".join(e["trans"] for e in es) if not es[0].get("text_path") else es[0]["trans"]
            if es[0].get("group") is not None:
                trans = " ".join(e.get("drawn_text") or "" for e in es) or trans
            inside = [w for w in pw if fitz.Rect(w[:4]).intersects(reg)
                      and (fitz.Rect(w[:4]) & reg).get_area() >= 0.5 * max(0.01, fitz.Rect(w[:4]).get_area())]
            have = Counter(_inv_tokens(" ".join(w[4] for w in inside)))
            want = Counter(_inv_tokens(trans))
            flag_at = drawn or [reg]
            miss = [w for w, c in want.items() if have.get(w, 0) < c]
            # tu bi ngat xuong dong trong o hep (khong co dau cach) -> ghep lai truoc khi ket luan thieu
            if miss:
                joined = "".join(_inv_tokens(" ".join(w[4] for w in inside)))
                miss = [w for w in miss if w not in joined]
            if miss:
                _bad("INV-01", es[0], flag_at, "thieu chu cua ban dich tren trang: " + ", ".join(miss[:6]))
            else:
                ht = " ".join(w[4] for w in inside)
                for ch in _INV_PUNCT:
                    if trans.count(ch) > ht.count(ch):
                        _bad("INV-01", es[0], flag_at, f"thieu dau '{ch}' cua ban dich tren trang")
                        break
            for e in es:
                rg = fitz.Rect(e["region"])
                for r in e.get("drawn") or ():
                    r = fitz.Rect(r)
                    if e.get("cell") and r.y1 > rg.y1 + max(2.0, 0.6 * r.height):
                        _bad("INV-02", e, [r], "chu da ve xuong duoi khung o bang")
                    elif r.x1 > page.rect.x1 + 0.5 or r.x0 < page.rect.x0 - 0.5 or r.y1 > page.rect.y1 + 0.5:
                        _bad("INV-02", e, [r], "chu da ve ra ngoai trang")
            # INV-05: khoi co vang -> vang tren MOI dong chu da ve cua khoi
            # FIX-F9b (PC G5 p3 that: 1 chu OCR nghi ngo -> CA DOAN 13 dong vang = khong con tim duoc cho sai):
            # chi mo rong vang ca khoi khi vang la loai CA KHOI (giu goc / trung ban goc / bat bien / het gio OCR),
            # khong mo rong vang muc CHU (OCR nghi ngo 1 chu).
            _blk = [fitz.Rect(m[0]) if not isinstance(m[0], list) else _rect_union(m[0])
                    for m in marks if m[1] in _INV_BLOCK_WHY]
            if drawn and any(any(m.intersects(r) for m in _blk) for r in drawn):
                for r in drawn:
                    if not any((m & r).get_area() >= 0.3 * max(0.01, r.get_area()) for m in mrects):
                        _flag_add(report, pno, tuple(r), "inv")  # noqa: E501
                        report["inv_flag_extended"] = report.get("inv_flag_extended", 0) + 1
        except Exception as ex:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: chot bat bien loi: {type(ex).__name__}: {ex}")
    # INV-07 (A2/N16, 1.6.8): moi doan dich du kien phai co tren trang DUNG SO LAN ke hoach - lap lai -> vang
    try:
        _inv_dup_check(page, pw, groups, report, pno, _bad)
    except Exception as ex:  # noqa: BLE001 - chi bao, khong bao gio lam hong trang
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem doan lap loi: {type(ex).__name__}: {ex}")
    # INV-03: chu de chu (2 dong khac nhau cua get_text chong >= 40 %)
    # 1.6.8.3 (user 21:41 "chất lượng trùng lặp làm kéo dài thời gian quá nhiều mà không có tác dụng gì cả"): TRUNG voi
    # audit_page (chot DNH, all_overlaps=True) da kiem chu de chu tren MOI trang; do PC 14 ca: INV-03 bat 0 lan, ton
    # 2-4 s/trang (so tung cap chu, ~190 nghin phep so) -> bo. Chu de nhau van bi chot DNH bat (Roitt tr.2 that).
    if n_bad:
        report["inv_pages"] = sorted(set(report.get("inv_pages") or []) | {pno + 1})
    return n_bad


INV_DUP_MIN_TOKENS = 6  # doan ngan hon (nhan, so, "Xem Hinh 3") co the lap that tren trang -> khong xet


def _inv_dup_check(page, pw, groups, report, pno, bad):
    """A2/N16 (1.6.8): doc lai chu DA VE that (PyMuPDF, chi chu nhin thay) va dem moi doan dich du kien
    (>= INV_DUP_MIN_TOKENS tu) xuat hien bao nhieu lan tren CA trang (chuoi tu lien tiep, qua ca xuong dong).
    So lan > so lan ke hoach (cung chu) -> INV-07 + vang DUNG cac cho lap. Thieu do INV-01 lo. Chi them danh
    dau, khong xoa/sua chu. Chuoi bi vo (ve theo tung tu / tung run) -> dem duoc it hon -> KHONG bao nham."""
    ws = _inv_visible_words(page, [w for w in pw if re.search(r"\w", w[4])])
    stream, owner = [], []
    for w in ws:
        for t in _inv_tokens(w[4]):
            stream.append(t)
            owner.append(w)
    if not stream:
        return 0
    want = []
    for es in groups.values():
        trans = es[0]["trans"] if es[0].get("text_path") else " ".join(e["trans"] for e in es)
        if es[0].get("group") is not None:
            trans = " ".join(e.get("drawn_text") or "" for e in es) or trans
        toks = _inv_tokens(trans)
        # chi doan van that: >= INV_DUP_MIN_TOKENS tu co >= 2 chu cai (manh cong thuc/nhan hinh "( α 2, L2)2, J"
        # lap that tren trang b01_p098 -> khong xet)
        if sum(1 for t in toks if sum(ch.isalpha() for ch in t) >= 2) >= INV_DUP_MIN_TOKENS:
            want.append((es[0], toks))
    if not want:
        return 0
    planned = Counter(tuple(t) for _e, t in want)
    seen, n = set(), 0
    for e, toks in want:
        key = tuple(toks)
        if key in seen:
            continue
        seen.add(key)
        k = len(toks)
        hits = [i for i in range(len(stream) - k + 1) if stream[i] == toks[0] and stream[i:i + k] == toks]
        if len(hits) > planned[key]:
            rects = []
            for i in hits:
                r = None
                for w in owner[i:i + k]:
                    r = fitz.Rect(w[:4]) if r is None else r | fitz.Rect(w[:4])
                if r is not None:
                    rects.append(r)
            bad("INV-07", e, rects, f"doan dich xuat hien {len(hits)} lan tren trang (ke hoach {planned[key]})")
            report["dup_paragraphs"] = report.get("dup_paragraphs", 0) + 1
            n += 1
    if n:
        report.setdefault("warnings", []).append(f"Trang {pno + 1}: " + _wmsg_pt("inv07_dup", n=n))
    return n




def _dnh_bb(b):
    """Khung goc cua khoi: block doan van co 'bbox'; o bang co 'text_bbox' / 'rect'."""
    bb = b.get("bbox") or b.get("text_bbox") or b.get("rect")
    return tuple(bb)


# FIXP (luat user 21:47/21:54/21:56 "boi cho do thoi chu sao boi ca trang"): MOI loi tren
# trang dich deu khoanh ve KHOI: loi co toa do -> khoi cham toa do; loi khong toa do (mat
# anh, rac/o vuong khong gan dong, loi van con sau khi giu khoi cham) -> CHIA DOI tap khoi
# (dung lai ban dich da co, khong goi bo dich). Chi trang khung goc doi (E-RECT) - tuc la
# trang goc tu no khong dung lai duoc - moi giu ca trang.
_DNH_PAGE_ONLY = ("E-RECT",)
# 1.6.8.3 (user 20:44 "vừa tốn thời gian lại còn không đảm bảo chất lượng"; do PC 14 ca: chia doi chi tung chay cho loi
# DIEM ANH tren bia - ket qua luon la giu goc ca trang, 0 lan cuu duoc khoi nao; lan bat that duy nhat (Roitt tr.2,
# 3 khoi de nhau) khoanh THEO TOA DO trong 1 lan): tran dung lai/chia doi o hang so duoi (6/4; chia doi chi cho loi khong toa do de khoanh dung 1 khoi).
# 1.6.8.3: loi PIXEL khong bao gio chia doi (phan loai 1 lan: _dnh_pix_by_design); chia doi CHI cho loi KHONG co toa do
# (o vuong / rac / mat hinh / mat doan - do_no_harm F1-F4: giu DUNG 1 khoi thay vi nua trang). 14 ca PC: 0 lan chia doi,
# toi da 1 lan dung lai/trang -> tran nay khong ton thoi gian tren sach that; chi chan vong lap.
DNH_MAX_REBUILD = 6  # tong so lan dung lai trang (truoc 1.6.8.3: 14)
DNH_MAX_BISECT = 4  # so vong chia doi toi da (16 khoi -> 1) cho 1 loi KHONG toa do (truoc: 8)
# 1.6.8.3 (PC roitt 2026-12-11: trang bia anh 7 MB, moi lan dung lai ~2 phut x 14 lan = ~28 phut KHONG 1 dong log,
# ket qua cuoi van la giu goc ca trang): tong thoi gian dung lai 1 trang toi da DNH_TIME_BUDGET_S. Het ngan sach ->
# NGUNG chia doi, giu goc MOI khoi con nghi (duong "het vong" san co - an toan hon, khong bao gio mat chu) + bao ro.
# Trang thuong dung lai < 5 s/lan -> 14 lan < 70 s, khong cham nguong.
DNH_TIME_BUDGET_S = 240.0


def _dnh_plan_boxes(p):
    bb = tuple(_dnh_bb(p["block"]))
    return bb, [fitz.Rect(bb)] + ([fitz.Rect(p["rect"])] if p.get("rect") is not None else [])


_DNH_PIXEL_CODES = ("E-IMAGE-DAMAGED", "E-PROTECTED")




def _dnh_number_errors(sp, dp, pno, plan, nc_text=None, user_edit_texts=None):
    """FIXS-6 (luat user 21:46-21:57 + 18:48): kiem tra SO THEO KHOI tren trang co lop chu vua
    viet - truoc day chi co canh bao cap trang "Thieu so trong ban dich" (A-19, khong tim ra
    cho, khong to vang). Moi khoi goc co chu so: so cua khoi phai con trong vung cua no tren
    trang dich (khung goc +2pt, cong khung viet cua cac khoi da viet cham vao no). Mat ->
    loi E-NUM-BLOCK kem khung khoi -> chot giu-goc theo khoi giu goc DUNG khoi cham vung do
    (khoi tu lam mat so, hoac khoi ben canh xoa/de mat so cua khoi giu goc). Chi bao khi CA
    dem chu so lan so theo gia tri (quality.compare_numbers - so viet bang chu duoc chuan
    hoa) cung thieu -> tranh bao gia. Loi bat ky -> [] (giu hanh vi cu)."""
    if not plan or not any(p.get("kind") in ("block", "cell") for p in plan):
        return []  # trang scan (overlay) / khong viet gi: khong ap dung
    try:
        from .quality import compare_numbers

        boxes = []
        for p in plan:
            try:
                bx = [fitz.Rect(_dnh_bb(p["block"]))]
                if p.get("rect") is not None:
                    bx.append(fitz.Rect(p["rect"]))
                boxes.append(bx)
            except Exception:  # noqa: BLE001
                continue
        errs = []
        _xph = []  # V168-NEXT-8b: khoi B dau trang - phan dau cau vat da dich (kem so) o cuoi trang truoc
        for p in plan:
            if p.get("xpage_head"):
                try:
                    _xph.append((fitz.Rect(_dnh_bb(p["block"])), str(p["xpage_head"])))
                except Exception:  # noqa: BLE001
                    pass
        # PREP-10: chu doc lai N-C truyen bang THAM SO (truoc: bien toan cuc _DNH_NC - 2 viec dich song song se
        # dung chu doc lai cua nhau)
        _nct = (nc_text or {}).get(pno) or []
        for b in extract_blocks(sp):
            stext = b.get("text") or ""
            if b.get("src_bad") and _nct:
                # PREP-8 N-C: doan phong hong da DOC LAI bang OCR -> so sanh so voi CHU DOC LAI (chu trich tho la ma
                # glyph, chu so trong do la rac '7KH' -> bao gia 'mat so 7, 5')
                _m = [t for bb_, t in _nct if _iou(bb_, tuple(b["bbox"])) > 0.8]
                if _m:
                    stext = _m[0]
            for _r, _h in _xph:
                _st = re.sub(r"\s+", " ", stext).strip()
                if (_r & fitz.Rect(b["bbox"])).get_area() > 0 and _st.startswith(_h):
                    stext = _st[len(_h):]
                    break
            if not any(ch.isdigit() for ch in stext):
                continue
            if user_edit_texts:
                # Ban sua tay cua user thang cong so: lech so chi nhac o
                # trinh sua, khong giu goc de ban sua (gate 17/12 p82).
                _sn = " ".join(stext.split())
                if any(u and (u in _sn or _sn in u)
                       for u in user_edit_texts):
                    continue
            bb = fitz.Rect(b["bbox"])
            reg = fitz.Rect(bb.x0 - 2, bb.y0 - 2, bb.x1 + 2, bb.y1 + 2)
            for bx in boxes:
                if (bx[0] & bb).get_area() > 0:
                    for r in bx:
                        reg |= r
            otext = dp.get_text("text", clip=reg)
            dsrc = Counter(ch for ch in stext if ch.isdigit())
            dout = Counter(ch for ch in otext if ch.isdigit())
            if not (dsrc - dout):
                continue
            miss = compare_numbers(stext, otext)["missing"]
            if not miss:
                continue
            errs.append({"code": "E-NUM-BLOCK", "page": pno + 1, "rects": [tuple(bb)], "nums": list(miss[:6]),
                         "detail": f"so cua khoi goc mat tren trang dich: {', '.join(miss[:6])}"})
        return errs
    except Exception:  # noqa: BLE001
        return []


def _dnh_px_prep(sp, dp, rect):
    """FIX-GREAL A: render goc/da viet + ban do NEN PHANG cua 1 vung loi MOT lan (moi khoi chi cat lat tu day)."""
    import numpy as np

    from .output_audit import DNH_PIX_DIFF

    a = sp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
    b = dp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
    h, w = min(a.h, b.h), min(a.w, b.w)
    if h <= 0 or w <= 0:
        return None
    A = np.frombuffer(a.samples, np.uint8).reshape(a.h, a.w, a.n)[:h, :w, :3].astype(np.int16)
    B = np.frombuffer(b.samples, np.uint8).reshape(b.h, b.w, b.n)[:h, :w, :3].astype(np.int16)
    P = np.pad(A, ((1, 1), (1, 1), (0, 0)), mode="edge")
    lo, hi = A.copy(), A.copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            S = P[dy:dy + h, dx:dx + w]
            lo, hi = np.minimum(lo, S), np.maximum(hi, S)
    flat = ((hi - lo) <= DNH_PIX_DIFF).all(axis=2)
    ch = np.abs(A - B).max(axis=2) > DNH_PIX_DIFF
    return (fitz.Rect(rect), w / max(rect.width, 1e-6), h / max(rect.height, 1e-6), flat, ch)


def _dnh_px_damage(sp, dp, rect, masks, prep=None):
    """FIX-GREAL A (G-REAL 12/12 Roitt tr.88 that: trang tom tat NEN TIM cuoi chuong - 22 khoi giu goc vi ban dich ve
    len khung mau bi tinh la 'hong hinh'; moi chuong Roitt co trang nhu vay). Pixel doi trong khung (goc + da viet) cua
    1 khoi chi la HONG HINH khi o ban goc pixel do nam tren CHI TIET HINH (lan can 3x3 khong phang: chenh > DNH_PIX_DIFF)
    - chu dich ve len NEN PHANG (khung mau, dai mau) la theo thiet ke. Vung phang bi doi GAN HET (> 50 % pixel phang cua
    vung - vd o to trang/che mau de len nen mau) van la hong. Tra so pixel hong (0 = khong hong).
    prep = _dnh_px_prep cua vung loi chua rect (render 1 lan cho moi khoi - nhanh nhu do cu)."""
    import numpy as np

    pr = prep or _dnh_px_prep(sp, dp, rect)
    if pr is None:
        return 0
    R0, sx, sy, FL, CH = pr
    H, W = FL.shape
    x0, y0 = max(0, int((rect.x0 - R0.x0) * sx)), max(0, int((rect.y0 - R0.y0) * sy))
    x1, y1 = min(W, int(np.ceil((rect.x1 - R0.x0) * sx))), min(H, int(np.ceil((rect.y1 - R0.y0) * sy)))
    if x1 <= x0 or y1 <= y0:
        return 0
    flat, ch = FL[y0:y1, x0:x1], CH[y0:y1, x0:x1].copy()
    for t in masks:
        t2 = t & rect
        if t2.is_empty:
            continue
        a0, b0 = max(0, int((t2.x0 - R0.x0) * sx) - x0), max(0, int((t2.y0 - R0.y0) * sy) - y0)
        a1, b1 = int(np.ceil((t2.x1 - R0.x0) * sx)) - x0, int(np.ceil((t2.y1 - R0.y0) * sy)) - y0
        if a1 > a0 and b1 > b0:
            ch[b0:b1, a0:a1] = False
            flat = flat.copy() if flat.base is FL else flat
            flat[b0:b1, a0:a1] = False  # vung bi che: khong tinh vao mau so 'phang'
    n_detail = int((ch & ~flat).sum())
    n_flat = int((ch & flat).sum())
    if n_flat and n_flat > 0.5 * int(flat.sum()):
        return n_detail + n_flat
    return n_detail


def _dnh_blocks_hit(report, pno, bad, keep, pages=None, nums_out=None, scan=False):
    """Khung goc cac khoi DA VIET ma khung viet / khung goc cham vung hong -> {bb: ly do}.

    FIXP-FIN (luat user 21:47/21:56 "boi cho do thoi"): loi PIXEL (hinh bi doi / vung bao ve bi viet
    de) chi co 1 khung BAO moi pixel doi -> khung nay co the trum ca khoi khong lam hong gi. Co trang
    goc + trang dich (pages) -> chi tinh khoi ma TRONG khung cua no (giao khung loi) THUC SU co pixel
    doi; khong khoi nao co -> giu cach cu (cham khung bao)."""
    plan = []
    for p in (report.get("_dnh_plan") or {}).get(pno) or []:
        try:
            bb, boxes = _dnh_plan_boxes(p)
        except Exception:  # noqa: BLE001
            continue
        if bb in keep:
            continue
        plan.append((bb, boxes))
    _untouched = set()
    for p in (report.get("_dnh_plan") or {}).get(pno) or []:
        if p.get("untouched"):
            try:
                _untouched.add(_dnh_plan_boxes(p)[0])
            except Exception:  # noqa: BLE001
                pass
    masks = None
    new = {}
    for e in bad:
        code = e.get("code")
        rs = [fitz.Rect(r) for r in e.get("rects") or ()]
        hits = [bb for bb, boxes in plan if bb not in new and any(bx.intersects(r) for r in rs for bx in boxes)]
        if hits and pages is not None and code in _DNH_PIXEL_CODES:
            try:
                from .output_audit import _changed_px, _src_text_masks

                sp, dp = pages
                if code == "E-IMAGE-DAMAGED" and masks is None:
                    masks = _src_text_masks(sp)
                mk = masks if code == "E-IMAGE-DAMAGED" else ()
                fine = []
                _prep = {}  # FIX-GREAL A: render vung loi 1 lan

                def _cnt(_sp, _dp, _rr, _mk, _r):
                    if code != "E-IMAGE-DAMAGED":
                        return _changed_px(_sp, _dp, _rr, _mk)
                    _k = tuple(_r)
                    if _k not in _prep:
                        _prep[_k] = _dnh_px_prep(_sp, _dp, _r)
                    return _dnh_px_damage(_sp, _dp, _rr, _mk, _prep[_k])

                for bb, boxes in plan:
                    if bb not in hits or bb in _untouched:
                        continue
                    for bx in boxes:
                        if any(not (bx & r).is_empty and (_cnt(sp, dp, bx & r, mk, r) or 0) > 0 for r in rs):
                            fine.append(bb)
                            break
                # 1.6.8.3: loi PIXEL chi quy cho khoi CO pixel doi that trong khung (goc + da viet) cua no. Khong khoi nao
                # -> loi khong do ban dich (nen render lai / lay mau lai hinh nho) -> KHONG giu goc khoi nao vi no.
                # khong khoi nao co pixel doi trong khung: trang scan / chu ve tren hinh (theo thiet ke) -> khong quy cho
                # khoi nao (chot se phan loai 1 lan); trang chu co pixel doi NGOAI moi khung chu -> cach cu (cham khung bao)
                if not fine and not scan and not _dnh_pix_by_design(
                        e, sp, dp, False, (report.get("_dnh_plan") or {}).get(pno),
                        src_masks=masks if code == "E-IMAGE-DAMAGED" else None):
                    fine = hits
                hits = fine
            except Exception as _e_sil:  # noqa: BLE001 - do pixel loi -> giu cach cu (cham khung bao)
                _silent(None, "_dnh_blocks_hit", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        for bb in hits:
            new.setdefault(bb, _DNH_WHY.get(code, "lost"))
            # MINORFIX-C A8: so bi mat -> ghi kem de canh bao cho nguoi dung NEU RO so nao
            if nums_out is not None and code == "E-NUM-BLOCK" and e.get("nums"):
                _l = nums_out.setdefault(bb, [])
                _l.extend(n for n in e["nums"] if n not in _l)
    return new


class _DnhReplay(threading.local):
    """Ban dich da co cua tung doan tren trang dang chot (dung lai khi dung lai trang)."""
    rt = None


_DNH_TL = _DnhReplay()


# 1.6.8.3 M2 (AUDIT 2: bia Roitt trong Word giu tieng Anh ca trang vi ly do DIEM ANH cua ban PDF - E-IMAGE-DAMAGED /
# E-PROTECTED): Word la dong chay (chu + anh dat lai), khong co "chu de len hinh / tran khung / hong pixel". Trang PDF
# bi giu goc ca trang CHI vi cac ma nay -> ban ghi Word dung trang DA DICH (lan dung dau tien, truoc moi vong giu goc)
# + danh dau vang cua no. Ma lien quan CHU (mat khoi / mat so / ky tu rac) -> giu luat cu (Word cung giu goc).
_WS_PDF_ONLY_CODES = frozenset(("E-IMAGE-DAMAGED", "E-PROTECTED", "E-IMAGE-COUNT", "E-OVERLAP", "E-OUT-CANVAS", "E-TOFU"))


def _ws_snapshot(out, pno, report):
    """Chup trang dich vua dung (lan dau) + danh dau vang - CHI khi dang ghi ban ghi Word (report['_ws_on'])."""
    if not report.get("_ws_on"):
        return None
    try:
        import copy as _cp

        d = fitz.open()
        d.insert_pdf(out, from_page=pno, to_page=pno)
        return (d, _cp.deepcopy((report.get("_flag_marks") or {}).get(pno)),
                _cp.deepcopy((report.get("_flag_detail") or {}).get(pno)))
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-LAY-01", f"M2: chup trang dich {pno + 1} cho Word loi: {type(e).__name__}: {e}")
        return None


def _ws_keep_for_word(report, pno, snap, codes):
    if snap is None:
        return
    if not codes or not set(codes) <= _WS_PDF_ONLY_CODES:
        try:
            snap[0].close()
        except Exception:  # noqa: BLE001
            pass
        return
    report.setdefault("_ws_trans_page", {})[pno] = snap
    report.setdefault("word_uses_translated_page", []).append({"page": pno + 1, "pdf_codes": list(codes)})
    log_event("INFO", "E-LAY-01", f"M2: trang {pno + 1} PDF giu goc ({', '.join(codes)}) - ban Word dung trang da dich",
              {"page": pno + 1, "codes": list(codes)})


def _dnh_log_bad(pno, rnd, bad, out=None):
    """1.6.8.3: ghi RO loi kiem lai (ma + chi tiet + khung) moi lan - 1 lan chay du de chan doan (luat AGENTS: log moi
    gia tri so sanh)."""
    if not bad:
        return
    try:
        parts = []
        for e in bad[:6]:
            rs = [tuple(round(v) for v in fitz.Rect(r)) for r in (e.get("rects") or ())[:3]]
            parts.append(f"{e.get('code')} {str(e.get('detail') or '')[:90]} {rs if rs else ''}".strip())
        log_event("INFO", "E-LAY-01", f"Kiem lai trang {pno + 1} lan {rnd}: {len(bad)} loi - " + " | ".join(parts),
                  {"page": pno + 1, "round": rnd})
    except Exception:  # noqa: BLE001
        pass


def _changed_px_robust(sp, dp, rect, masks):
    """1.6.8.3 (PC 2pdf, dump trang trong bo nho luc chot): hinh bi lenh xoa (redact) sua pixel -> MuPDF giu hinh dang
    anh tho trong bo nho -> render 72 dpi lay mau KHAC hinh goc (nen JPEG/Flate) -> lech > 40 muc o MEP net tuong phan
    cao (chu IN TRONG hinh) du noi dung khong doi (luu ra file + mo lai: 0 pixel doi). Gioi han da biet cua so pixel
    1-1 -> pixel chi tinh la DOI khi nam NGOAI khoang [min, max] cua lan can 3x3 o ban goc (+ DNH_PIX_DIFF). Hinh bi
    phu trang / che mau that van nam ngoai khoang -> van bat (test_do_no_harm H1)."""
    import numpy as np

    from .output_audit import DNH_PIX_DIFF

    a = sp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
    b = dp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
    h, w = min(a.h, b.h), min(a.w, b.w)
    if h <= 0 or w <= 0:
        return 0, None
    A = np.frombuffer(a.samples, np.uint8).reshape(a.h, a.w, a.n)[:h, :w, :3].astype(np.int16)
    B = np.frombuffer(b.samples, np.uint8).reshape(b.h, b.w, b.n)[:h, :w, :3].astype(np.int16)
    P = np.pad(A, ((1, 1), (1, 1), (0, 0)), mode="edge")
    lo, hi = A.copy(), A.copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            S = P[dy:dy + h, dx:dx + w]
            lo, hi = np.minimum(lo, S), np.maximum(hi, S)
    out = ((B < lo - DNH_PIX_DIFF) | (B > hi + DNH_PIX_DIFF)).any(axis=2)
    keep = np.ones((h, w), bool)
    for t in masks:
        t2 = t & rect
        if t2.is_empty:
            continue
        x0, y0 = max(0, int(t2.x0 - rect.x0)), max(0, int(t2.y0 - rect.y0))
        x1, y1 = int(np.ceil(t2.x1 - rect.x0)), int(np.ceil(t2.y1 - rect.y0))
        keep[y0:y1, x0:x1] = False
    ch = out & keep
    n = int(ch.sum())
    if not n:
        return 0, None
    ys, xs = np.nonzero(ch)
    return n, (rect.x0 + xs.min(), rect.y0 + ys.min(), rect.x0 + xs.max() + 1, rect.y0 + ys.max() + 1)


def _dnh_pix_by_design(e, sp, dp, scan, plan=None, src_masks=None):
    """1.6.8.3 (user 20:36/21:42 "phai biet gioi han san"): loi PIXEL khong quy duoc cho khoi nao - phan loai 1 LAN:
    - trang SCAN: moi thay doi cua app deu qua don vi (vung xoa + chu ve, da ghi khung) -> pixel doi ngoai moi don vi =
      nhieu render lai anh trang -> True (bo, ghi log).
    - trang CHU: E-IMAGE-DAMAGED ma pixel doi nam het trong khung chu (goc + chu da viet) = chu dich ve tren hinh/bia
      (luon bao theo thiet ke) -> True. Con pixel doi NGOAI moi khung chu (vd hinh bi phu trang) hoac E-PROTECTED -> False
      (hong that -> cach cu)."""
    if scan:
        return True
    if e.get("code") != "E-IMAGE-DAMAGED":
        return False
    try:
        from .output_audit import DNH_PIX_MIN, DNH_TEXT_MARGIN, _src_text_masks

        m = DNH_TEXT_MARGIN
        # FIX-GREAL A (toc do): dung lai mat na chu goc da tinh o _dnh_blocks_hit (cung ham, cung trang)
        masks = list(src_masks) if src_masks is not None else _src_text_masks(sp)
        # khung "da viet" cua tung khoi (o nen chu nhat theo co chu - xu ly chu tren hinh/bia) = thay doi theo thiet ke
        # (PC P7 2pdf: o nen cua tieu de tren dai anh bia nam ngoai khung span -> bi coi hong that -> giu goc tieu de)
        # + le theo co chu (chu dich co the cao/rong hon chu goc: o nen + net chu tran ra ~1/2 dong) - PC P8 2pdf: le 1.5 pt
        # van con pixel doi sat tieu de -> giu goc ca bia (7 lan dung lai).
        for p_ in plan or ():
            try:
                bxs = list(_dnh_plan_boxes(p_)[1])
                for k_ in ("redact_rects",):
                    bxs.extend(fitz.Rect(q) for q in p_.get(k_) or ())
                for k_ in ("check_rect", "orig_rect"):
                    if p_.get(k_):
                        bxs.append(fitz.Rect(p_[k_]))
                for bx in bxs:
                    bx = fitz.Rect(bx)
                    pd = max(m, 0.6 * min(bx.height, 40.0))
                    masks.append(bx + (-pd, -pd, pd, pd))
            except Exception:  # noqa: BLE001
                continue
        # FIX-GREAL A (toc do, PC 2pdf: "dict" mac dinh trich ca DU LIEU ANH cua bia ~1,2 s): chi can khung span chu
        for b in dp.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]:
            for ln in b.get("lines") or ():
                for sx_ in ln.get("spans") or ():
                    if (sx_.get("text") or "").strip():
                        masks.append(fitz.Rect(sx_["bbox"]) + (-m, -m, m, m))
        for r in e.get("rects") or ():
            _n, _w = _changed_px_robust(sp, dp, fitz.Rect(r), masks)
            if (_n or 0) >= DNH_PIX_MIN:  # cung nguong voi audit_page (vai pt2 le = nhieu lay mau, PC P11 2pdf: 2 va 12 pt2)
                log_event("INFO", "E-LAY-01", f"Trang {sp.number + 1}: hinh doi {_n} pt2 ngoai moi khung chu (goc + da viet) "
                          f"tai {tuple(round(v) for v in _w or ())} - coi la hong that", {"page": sp.number + 1})
                return False
        return bool(e.get("rects"))
    except Exception:  # noqa: BLE001 - do khong duoc -> coi la hong that (an toan)
        return False


def _dnh_page_gate(doc, out, pno, report, links_ok, snap, retry=None, retry_snap=None, scan=False):
    """FIXP (DO NO HARM, user 2026-11-28 18:56): kiem tra trang dich vua ghi bang
    output_audit.audit_page (dung chung voi kiem chung ca file) + 3 kiem tra moi
    (o vuong/tofu, hong hinh theo pixel, viet de vung bao ve). Hong -> THAY trang
    dich bang trang GOC (insert_pdf tu file goc - nhu trang ngoai khoang trang),
    tru so doan da dich cua trang, danh dau page_coverage whole_page_kept="dnh",
    them vao pages_not_full + dnh_pages + canh bao "Trang N giu nguyen ban goc vi
    ...". Kiem tra loi (khong chay duoc) -> giu trang dich, ghi log (kiem chung ca
    file sau xuat van chay). Tra True neu trang da duoc thay bang ban goc."""
    prot = (report.get("_dnh_prot") or {}).pop(pno, None)
    _src_cache = {}  # S4a: phia goc khong doi qua cac vong dung lai
    _pix_memo = {}
    _recheck_state = {}  # S4c: trang thai audit day du -> kiem lai khoi thay doi
    _prev_keep = set()
    _seen_rects = []  # S4c/F3: moi vung loi da thay trong cong nay

    def _pix_by_design(e):
        # S4b: nho ket qua phan loai pixel theo (ma, vung) trong cong nay,
        # khong render/phan loai lai cung loi o moi vong.
        try:
            _k = (e.get("code"), tuple(tuple(round(float(v), 1) for v in r)
                                        for r in (e.get("rects") or ())))
        except Exception:  # noqa: BLE001
            _k = None
        if _k is not None and _k in _pix_memo:
            return _pix_memo[_k]
        _r = _dnh_pix_by_design(e, doc[pno], out[pno], scan,
                                list((report.get("_dnh_plan") or {}).get(pno) or []))
        if _k is not None:
            _pix_memo[_k] = _r
        return _r

    def _audit(changed_rects=None):
        from .output_audit import FORBIDDEN_MARKERS, MOJIBAKE_RES, audit_page, audit_page_recheck

        if changed_rects is None:
            errs, _w = audit_page(doc[pno], out[pno], pno, report.get("inpainted_by_page"), None, prot,
                                  all_overlaps=True, src_cache=_src_cache,
                                  recheck_state=_recheck_state)
        else:
            # S4c: chi kiem khoi thay doi + khoi ke (tuong duong audit day
            # du, tu fallback day du khi vung doi qua lon/thieu trang thai)
            errs, _w, _st = audit_page_recheck(
                doc[pno], out[pno], pno, changed_rects, _recheck_state,
                patches_by_page=report.get("inpainted_by_page"),
                prot_rects=prot, src_cache=_src_cache)
            _recheck_state.clear()
            _recheck_state.update(_st)
        bad, stext = [], None
        for e in errs:
            code = e.get("code")
            if code not in _DNH_CODES:
                continue
            if code in ("E-MARKER", "E-MOJIBAKE"):
                stext = doc[pno].get_text("text") if stext is None else stext
                if any(rx.search(stext) for rx, _lb in FORBIDDEN_MARKERS + MOJIBAKE_RES):
                    continue  # ky tu do co san trong ban goc - khong phai loi dich
            bad.append(e)
        # FIXS-6: so theo khoi (trang co lop chu) - mat so -> giu goc dung khoi do
        bad.extend(_dnh_number_errors(doc[pno], out[pno], pno, (report.get("_dnh_plan") or {}).get(pno),
                                      nc_text=report.get("_nc_text"),
                                      user_edit_texts=report.get("_user_edit_texts")))
        # S4c/F3: tich luy vung loi cua MOI vong. Khi chia doi bo giu-goc
        # khoi gay loi, thiet hai o khoi khac xuat hien lai ngoai khung
        # khoi vua doi; vung loi da thay truoc do phai nam trong
        # changed_rects cua vong sau, neu khong scoped audit bao sach oan.
        for e in bad:
            for r in (e.get("rects") or ()):
                _seen_rects.append(list(r))
        return bad

    try:
        bad = _audit()
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-UNK-99", f"Chot giu-nguyen trang {pno + 1} khong chay duoc: {e}", {"page": pno + 1})
        (report.get("_dnh_plan") or {}).pop(pno, None)
        return False
    _ws_snap = _ws_snapshot(out, pno, report) if bad else None  # 1.6.8.3 M2
    _dnh_log_bad(pno, 0, bad, out)
    report.setdefault("_dnh_audited", set()).add(pno)  # 1.6.8.3 X4: trang da qua audit_page (chot) -> kiem ca file bo qua
    # FIXP (REALBOOK + luat user 21:47/21:54/21:56): giu goc THEO KHOI cho MOI loai hong.
    # Moi vong: dung lai trang trong bo nho voi cac khoi da khoanh giu chu/anh goc (dung lai
    # ban dich da co - khong goi bo dich), kiem lai. Hong con lai khong khoanh duoc theo toa
    # do -> CHIA DOI tap khoi nghi. Het vong van loi -> giu goc DUNG tap khoi con nghi.
    keep, rounds = {}, 0
    nums = {}  # MINORFIX-C A8: khung khoi giu goc vi so -> cac so bi mat
    rsnap = retry_snap or snap
    plan0 = list((report.get("_dnh_plan") or {}).get(pno) or [])
    rt = getattr(_DNH_TL, "rt", None)

    _t_dnh = time.monotonic()

    def _over_budget():
        return time.monotonic() - _t_dnh > DNH_TIME_BUDGET_S

    def _rebuild(km):
        nonlocal rounds
        rounds += 1
        _pix_memo.clear()  # S4b: trang dich thay doi -> phan loai lai
        # 1.6.8.3: bao tien do moi lan dung lai (khong im lang nhieu phut)
        log_event("INFO", "E-LAY-01", f"Kiem lai trang {pno + 1} sau khi dich: dung lai lan {rounds}/{DNH_MAX_REBUILD} "
                  f"(giu goc {len(km)} khoi nghi loi)", {"page": pno + 1, "round": rounds, "keep": len(km)})
        try:
            from . import engine_plan as _ep

            _ep.emit("page_recheck", page=pno + 1, pages=len(doc), round=rounds, max=DNH_MAX_REBUILD)
        except Exception:  # noqa: BLE001
            pass
        _dnh_restore_all(report, rsnap, pno)
        out.insert_pdf(doc, from_page=pno, to_page=pno, start_at=pno, links=0 if links_ok else 1)
        out.delete_page(pno + 1)
        if rt is not None:
            rt["retry"] = True
        retry(out[pno], [list(b) + [w] + ([", ".join(nums[b][:6])] if w == "number" and nums.get(b) else [])
                         for b, w in km.items()])
        # S4c: vung thay doi = khoi keep doi trang thai giua 2 vong + vung
        # loi vong truoc (noi dung o do vua duoc dung lai)
        _changed = [list(b) for b in (set(km) ^ _prev_keep)]
        _changed += [list(r) for r in _seen_rects]
        _b = _audit(changed_rects=_changed)
        _prev_keep.clear()
        _prev_keep.update(km)
        _dnh_log_bad(pno, rounds, _b, out)
        return _b

    def _cands():
        res = []
        for p in plan0:
            try:
                bb, _bx = _dnh_plan_boxes(p)
            except Exception:  # noqa: BLE001
                continue
            if bb not in keep and bb not in res:
                res.append(bb)
        return res

    giveup, hit_keys, bisected = None, set(), False
    try:
        while retry is not None and bad and rounds < DNH_MAX_REBUILD and not _over_budget():
            if any(e.get("code") in _DNH_PAGE_ONLY for e in bad):
                giveup = "page"
                break
            # S4b: loi pixel theo-thiet-ke (khong do ban dich) loai TRUOC khi
            # khoanh khoi/dung lai - truoc day dung lai roi moi phan loai.
            _pix0 = [e for e in bad if e.get("code") in _DNH_PIXEL_CODES and _pix_by_design(e)]
            if _pix0:
                report.setdefault("dnh_pixel_unattributed", []).append(
                    {"page": pno + 1, "codes": sorted({e["code"] for e in _pix0}),
                     "detail": [str(e.get("detail") or "")[:80] for e in _pix0[:3]]})
                bad = [e for e in bad if not any(e is q for q in _pix0)]
                if not bad:
                    break
            new = _dnh_blocks_hit(report, pno, [e for e in bad if e.get("rects")], keep, pages=(doc[pno], out[pno]), scan=scan,
                                  nums_out=nums)
            if new:
                keep.update(new)
                hit_keys.update(new)
                bad = _rebuild(keep)
                continue
            # 1.6.8.3 (user 20:36/20:44 "vừa tốn thời gian lại còn không đảm bảo chất lượng"): loi PIXEL (hong hinh /
            # vung bao ve) khong quy duoc cho khoi nao = KHONG do ban dich -> bo, KHONG chia doi (truoc: bia Roitt 14 lan
            # dung lai ~15 phut roi giu goc CA TRANG).
            _pix = [e for e in bad if e.get("code") in _DNH_PIXEL_CODES and _pix_by_design(e)]
            if _pix:
                report.setdefault("dnh_pixel_unattributed", []).append(
                    {"page": pno + 1, "codes": sorted({e["code"] for e in _pix}),
                     "detail": [str(e.get("detail") or "")[:80] for e in _pix[:3]]})
                log_event("INFO", "E-LAY-01", f"Trang {pno + 1}: {len(_pix)} loi diem anh KHONG do khoi dich nao (nen render "
                          f"lai) - bo qua, khong chia doi", {"page": pno + 1})
                bad = [e for e in bad if not any(e is q for q in _pix)]
                if not bad:
                    break
            # khong khoanh duoc theo toa do -> chia doi tap khoi nghi theo 1 ma loi
            code = bad[0].get("code")
            why = _DNH_WHY.get(code, "lost")
            C = _cands()
            if not C:
                giveup = "nocand"
                break
            steps, bisected = 0, True
            while len(C) > 1 and steps < DNH_MAX_BISECT and rounds < DNH_MAX_REBUILD - 1 and not _over_budget():
                steps += 1
                H = C[: len(C) // 2]
                b2 = _rebuild({**keep, **{bb: why for bb in H}})
                C = H if not any(e.get("code") == code for e in b2) else C[len(C) // 2:]
            # C = khoi gay loi (1 khoi) hoac tap con nghi khi het vong -> giu goc dung tap do
            keep.update({bb: why for bb in C})
            bad = _rebuild(keep)
    except Exception as e:  # noqa: BLE001 - vong dung lai loi -> giu goc ca trang (an toan)
        log_event("WARNING", "E-UNK-99", f"Dung lai trang {pno + 1} (giu goc theo khoi) loi: {e}", {"page": pno + 1})
        bad = bad or [{"code": "E-LOST-BLOCK", "page": pno + 1, "detail": str(e)}]
        giveup = "error"
    if _over_budget() and retry is not None:
        report.setdefault("dnh_budget_pages", []).append(pno + 1)
        log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem lai qua {int(DNH_TIME_BUDGET_S)} s - ngung chia nho, giu "
                  f"nguyen ban goc cac khoi con nghi loi", {"page": pno + 1, "rounds": rounds})
    if (retry is not None and not bad and bisected and hit_keys and giveup is None  # chi sau chia doi (loi khong toa do;
            and rounds < DNH_MAX_REBUILD and not _over_budget()):  # 14 ca PC: 0 lan) -> 0 s tren sach that
        # khoi giu goc vi "cham vung hong" truoc khi chia doi tim ra khoi gay loi that (vd doan bi
        # khoi khac de mat) -> thu tra lai ban dich cho chung; con loi thi dung lai nhu truoc
        try:
            _trial = {b: w for b, w in keep.items() if b not in hit_keys}
            if not _rebuild(_trial):
                keep = _trial
            else:
                bad = _rebuild(keep)
        except Exception:  # noqa: BLE001
            giveup = "error"
    if retry is not None and bad and giveup is None and _cands():
        # het so lan dung lai ma van con loi -> giu goc MOI khoi con lai cua trang (van theo
        # khoi, dem dung so khoi) roi kiem lan cuoi
        try:
            keep.update({bb: _DNH_WHY.get(bad[0].get("code"), "lost") for bb in _cands()})
            bad = _rebuild(keep)
        except Exception:  # noqa: BLE001
            giveup = "error"
    if bad and all(e.get("code") in _DNH_PIXEL_CODES and _pix_by_design(e) for e in bad):
        # 1.6.8.3: con lai CHI loi diem anh sau khi da giu goc moi khoi cham vung do -> khong do ban dich -> KHONG giu
        # goc ca trang (luat user: ca trang chi khi trang goc hong).
        report.setdefault("dnh_pixel_unattributed", []).append(
            {"page": pno + 1, "codes": sorted({e["code"] for e in bad}), "final": True})
        log_event("INFO", "E-LAY-01", f"Trang {pno + 1}: con loi diem anh khong do khoi dich - giu trang da dich",
                  {"page": pno + 1})
        bad = []
    if rt is not None:
        report["dnh_retry_calls"] = int(report.get("dnh_retry_calls", 0) or 0) + int(rt.get("miss", 0) or 0)
        rt["miss"] = 0
    (report.get("_dnh_prot") or {}).pop(pno, None)
    report.setdefault("_inv_plan", {})[pno] = list((report.get("_dnh_plan") or {}).get(pno) or ())  # FIX-F9b C1
    (report.get("_dnh_plan") or {}).pop(pno, None)
    if not bad:
        if keep:
            report.setdefault("dnh_blocks", []).append({"page": pno + 1, "blocks": len(keep), "rebuilds": rounds,
                                                        "why": sorted(set(keep.values()))})
            log_event("WARNING", "E-FIT-01", f"Trang {pno + 1}: {len(keep)} khoi giu nguyen ban goc (do no harm)",
                      {"page": pno + 1})
        return False
    if keep:  # bo ket qua vong dich lai, giu goc ca trang (giu so khoi cua trang de bao)
        _pcp = dict((report.get("page_coverage") or {}).get(pno + 1) or {})
        _ntr = int(report.get("translated_blocks", 0) or 0) - int(snap["n"].get("translated_blocks", 0) or 0)
        _dnh_restore_all(report, snap, pno)
        _pcp["total"] = max(int(_pcp.get("total") or 0), _ntr)
        report.setdefault("page_coverage", {})[pno + 1] = _pcp
    try:
        out.insert_pdf(doc, from_page=pno, to_page=pno, start_at=pno, links=0 if links_ok else 1)
    except Exception as e:  # noqa: BLE001 - khong chen duoc ban goc -> giu trang dich, kiem chung ca file bao
        log_event("WARNING", "E-UNK-99", f"Khong thay duoc trang {pno + 1} bang ban goc: {e}", {"page": pno + 1})
        return False
    out.delete_page(pno + 1)  # trang dich hong (da bi day xuong pno+1)
    _flag_reset(report, pno)  # FIXEYE F2: ca trang giu goc -> 1 ghi chu ro tren trang
    _flag_add(report, pno, out[pno].rect, "page", style="page")
    codes = sorted({e["code"] for e in bad})
    _ws_keep_for_word(report, pno, _ws_snap, codes)  # 1.6.8.3 M2: ly do diem anh cua PDF khong ap cho Word
    page_tr = max(0, int(report.get("translated_blocks", 0) or 0) - int(snap["n"].get("translated_blocks", 0) or 0))
    for k, v in snap["n"].items():
        if k in report:
            report[k] = v
    for k, v in snap["l"].items():
        if isinstance(report.get(k), list):
            del report[k][v:]
    fr = report.setdefault("failure_reasons", Counter())
    fr.clear()
    fr.update(snap["fr"])
    fr["trang_giu_goc_dnh"] = fr.get("trang_giu_goc_dnh", 0) + 1
    # canh bao "Trang N: ..." sinh ra khi dich trang nay noi ve ban dich da bo -> bo theo
    _ws = report.get("warnings")
    if isinstance(_ws, list):
        _pre = f"Trang {pno + 1}:"
        _ws[snap.get("w", len(_ws)):] = [w for w in _ws[snap.get("w", len(_ws)):] if not str(w).startswith(_pre)]
    (report.get("inpainted_by_page") or {}).pop(pno, None)
    pc = report.setdefault("page_coverage", {})
    old = pc.get(pno + 1) or {}
    total = max(int(old.get("total") or 0), page_tr)
    report["skipped_blocks"] = int(report.get("skipped_blocks", 0) or 0) + total
    pc[pno + 1] = {
        **({"digital": True} if old.get("digital") else {}),
        "total": total, "translated": 0, "same_as_source": 0, "numbers": 0, "kept": total, "kept_lines": [],
        "protected_untranslated": 0, "protected_lines": [], "figure_junk": 0, "figure_junk_lines": [],
        "complete": False, "whole_page_kept": "dnh", "dnh_codes": codes,
    }
    pnf = report.setdefault("pages_not_full", [])
    if pno + 1 not in pnf:
        pnf.append(pno + 1)
    whys = []
    for c in codes:
        w = _DNH_WHY.get(c, "lost")
        if w not in whys:
            whys.append(w)
    # ly do giu CA trang (de bao cao/dem): page = khung trang goc doi (trang goc khong dung
    # lai duoc); noretry = duong khong dung lai duoc; allkept = da giu goc moi khoi van loi
    # (loi khong do ban dich); error = dung lai loi
    _gv = giveup or ("noretry" if retry is None else ("nocand" if not plan0 else "allkept"))
    report.setdefault("dnh_pages", []).append({"page": pno + 1, "codes": codes, "why": whys, "reason": _gv,
                                               "rebuilds": rounds})
    from .warn_i18n import wmsg

    _pnums = []  # MINORFIX-C A8: giu ca trang vi mat so -> neu ro so nao
    for e in bad:
        if e.get("code") == "E-NUM-BLOCK":
            _pnums.extend(n for n in (e.get("nums") or ()) if n not in _pnums)

    def _pw(w):
        if w == "number" and _pnums:
            return wmsg("pt_dnh_why_number_n", nums=", ".join(_pnums[:6]))
        return wmsg("pt_dnh_why_" + w)

    report.setdefault("warnings", []).append(
        f"Trang {pno + 1}: " + wmsg("pt_dnh_page", why="; ".join(_pw(w) for w in whys))
    )
    log_event("WARNING", "E-FIT-01", f"Trang {pno + 1} giu nguyen ban goc (do no harm): {codes}", {"page": pno + 1})
    return True


def _refuse_empty(report):
    """A-11: tu choi giao file khi 0 block dich duoc MA KHONG CO LY
    DO nao duoc ghi lai. Co ly do = trang bao toan / trang scan giu
    lai / block co y giu nguyen / loi da ghi vao failure_reasons -
    khi do file giao la ban sao goc kem canh bao ro rang, khong phai
    file rong."""
    if report["translated_blocks"] > 0:
        return False
    if report["preserved_pages"] or report["scan_pages"] or report.get("dnh_pages"):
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
    if os.path.exists(dual_path) and force and not opts.get("overwrite", False):
        # AUDIT 1.6.8.4: dual chua duoc plan/reserve nhu mono - file dual co
        # san (cua user / dot truoc) khong bi ghi de; dat ten moi (2), (3)...
        from .save_open import unique_path as _uniq

        dual_path = _uniq(dual_path, reserve=False)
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


# MEM (G11): sach dai - file dich dang dung KHONG duoc nam tron trong RAM. Truoc
# day `out = fitz.open()` (tai lieu trong bo nho): moi trang chen vao (anh scan
# goc + mieng va + font) o lai RAM den luc save cuoi -> RAM tang tuyen tinh theo
# dung luong sach (do that MEM/REPORT_MEM.md). _SpillDoc: moi SPILL_EVERY trang
# ghi tam ra dia (lan dau save, sau do saveIncr = chi ghi phan moi) roi mo lai tu
# file -> MuPDF doc lai tu dia khi can, RAM chi giu phan dang lam. Loi ghi/mo
# lai -> giu nguyen tai lieu trong RAM (nhu cu), khong mat trang nao.
SPILL_EVERY = 20


# MEM2 (G11, goc native): MuPDF giu anh scan DA GIAI MA (2480x3508 RGB ~26 MB
# moi trang) trong bo nho dem toan cuc (store, tran mac dinh 256 MB) ke ca khi
# tai lieu render da dong -> RSS tang ~26 MB/trang den tran. Do that
# MEM2/logs/a_render*.jsonl: chi render 20 trang 83 -> 326 MB; them
# store_shrink(100) sau moi trang: phang 72 MB, toc do nhu cu. Chi la bo nho
# dem: lan sau can thi MuPDF giai ma lai tu file -> KET QUA KHONG DOI. Cung cach
# tren Windows (store cua MuPDF, khong phu thuoc HDH). Loi -> bo qua (fail soft).
def _release_native_caches():
    try:
        fitz.TOOLS.store_shrink(100)
    except Exception as _e_sil:  # noqa: BLE001 - chi la giai phong bo nho dem
        _silent(None, "_release_native_caches", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang


class _SpillDoc:
    """Proxy fitz.Document cho file dich (moi thuoc tinh/phuong thuc chuyen tiep)."""

    def __init__(self, doc=None):
        self._d = doc if doc is not None else fitz.open()
        self._part = None
        self.spills = 0
        self.spill_error = None

    def __getattr__(self, name):
        return getattr(self._d, name)

    def __getitem__(self, i):
        return self._d[i]

    def __len__(self):
        return len(self._d)

    def __iter__(self):
        return iter(self._d)

    def spill(self, dst_path, report=None):
        """Ghi tam ra <dst_path>.part roi mo lai tu file. Khong bao gio raise."""
        if self.spill_error:
            return False
        try:
            if self._part is None:
                part = dst_path + ".part"
                self._d.save(part)
                self._part = part
            else:
                self._d.saveIncr()
            new = fitz.open(self._part)
            if len(new) != len(self._d):
                new.close()
                # MEM: ma ky thuat noi bo (chi vao log/report["mem_spill_error"], GUI khong hien)
                raise RuntimeError(f"E-MEM-SPILL reopen pages {len(new)} != {len(self._d)}")
        except Exception as e:  # noqa: BLE001 - giu tai lieu trong RAM nhu cu
            self.spill_error = f"{type(e).__name__}: {e}"[:200]
            if report is not None:
                report["mem_spill_error"] = self.spill_error
            return False
        old, self._d = self._d, new
        try:
            old.close()
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "spill", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        self.spills += 1
        if report is not None:
            report["mem_spills"] = self.spills
        return True

    def close(self):
        try:
            self._d.close()
        except Exception as _e_sil:  # noqa: BLE001
            _silent(None, "close", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        if self._part:
            try:
                os.remove(self._part)
            except OSError as _e_sil:
                _silent(None, "close", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang


def _ocr_scan_page(src_path, src_page, pno, opts, tesseract_cmd, report, render, ocr):
    """FIXS R3c: render + OCR 1 trang scan. Anh nen cho overlay (xoa/ghi chu) LUON la ban
    render ocr_dpi nhu cu (moi hang so pixel cua overlay giu nguyen); OCR thi chay tren
    ban render o do phan giai GOC cua anh scan (ocr_engine.scan_ocr_dpi, co tran) khi anh
    net hon ocr_dpi, roi doi bbox ve anh nen. Do that b05_p002 (670 dpi): render 300 dpi ->
    o 'Yeu to Stuart' doc '0,7-1 ,2' khong bao; anh goc -> bao nhu duong doc anh.
    Loi rieng lop do phan giai goc (vd thieu RAM) -> OCR ban ocr_dpi nhu cu (ghi log)."""
    from .ocr_engine import scale_ocr_result, scan_ocr_dpi
    from .ocr_lens import page_key as _lens_key  # 1.6.8 B1: dung lai tra loi Lens cua trang (khong gui lan 2)

    base = int(opts.get("ocr_dpi", 300))
    img = render(src_path, pno, dpi=base)
    try:
        hi = scan_ocr_dpi(src_page, base)
    except Exception:  # noqa: BLE001
        hi = base
    if hi > base:
        big = None
        try:
            big = render(src_path, pno, dpi=hi)
            with _lens_key((src_path, pno)):
                res = ocr(big, opts["src_lang"],
                          dict(opts, _page_no=pno + 1), tesseract_cmd)
            scale_ocr_result(res, img.size[0] / float(big.size[0]), img.size[1] / float(big.size[1]))
            report.setdefault("scan_ocr_native_dpi", []).append({"page": pno + 1, "dpi": hi, "base_dpi": base})
            return img, res
        except Exception as e:  # noqa: BLE001
            from .ocr_engine import OcrModelMissing

            if isinstance(e, OcrModelMissing) or type(e).__name__ == "LensWaitStopped":
                raise
            log_event("WARNING", "E-OCR-02",
                      f"OCR trang {pno + 1} o {hi} dpi loi ({type(e).__name__}) - doc lai o {base} dpi",
                      {"page": pno + 1})
        finally:
            del big
    with _lens_key((src_path, pno)):
        return img, ocr(img, opts["src_lang"],
                        dict(opts, _page_no=pno + 1), tesseract_cmd)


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
    from . import image_pdf as _img_pdf  # 1.6.8.1 (R0): file ANH -> PDF giu bo cuc qua duong PDF scan

    if _img_pdf.is_image(src_path):
        return _img_pdf.translate_image_layout(src_path, dst_path, translator, opts, tesseract_cmd, progress)
    _C2_SRC_HINT[0] = None  # FIX-PC1: goi y ngon ngu goc chi trong CUNG tai lieu
    try:  # lop sua tay: tra ban sua dung cuon nay o moi duong dich/xuat
        translator.set_book_context(
            (opts or {}).get("_edit_book_id") or src_path)
        translator._edit_page_offset = int(
            (opts or {}).get("_page_offset") or 0)
    except Exception:
        pass
    explicit_dst = dst_path is not None
    try:  # PREP-6b: ngon ngu ghi chu vang trong file = ngon ngu giao dien
        _FLAG_LANG[0] = str((opts or {}).get("ui_lang") or "vi") if str((opts or {}).get("ui_lang") or "vi") in ("vi", "en", "fr") else "vi"
    except Exception:  # noqa: BLE001
        _FLAG_LANG[0] = "vi"
    # FIXE/FIXM: so doan dich OFFLINE o che do (3) truoc khi dich file nay - de ghi
    # viec cho nang cap dung che do khi user doi che do GIUA file.
    _o3_0 = int(getattr(translator, "offline3_count", 0) or 0)
    if dst_path is None:
        dst_path = layout_output_path(src_path, opts.get("dst_lang", "vi"), opts.get("dual", False))
    # HARDEN G4: duong dan ban dich qua dai (OneDrive / thu muc sau / ten sach
    # dai: > 240 ky tu, hoac 1 thanh phan > 255) -> rut TEN (giu "-vi.pdf", them
    # hash ngan) hoac chuyen sang thu muc exports; bao user (report output_path).
    from . import longpath as _lp

    dst_path, _lp_info = _lp.fit_output_path(dst_path, fallback_dir=config.EXPORTS_DIR)
    _lp_note = _lp.note_for_user(_lp_info)
    # FIXJ-P2: dich khong phai file thuong (thiet bi / thu muc / pipe / ten danh
    # rieng Windows) -> tu choi NGAY, truoc khi mo / dich / gui bat ky doan nao.
    from . import outdest as _od

    try:
        _od.check_dest(dst_path)
    except _od.OutputDestError as _ode:
        _pe = PDFError(str(_ode))
        _pe.user_msg = True
        _pe.reason = getattr(_ode, "reason", "")
        raise _pe from None
    # B-10: dich de ra trung file goc se ghi de mat ban goc (publish
    # rename .tmp -> dst khong phan biet) - tu choi ngay tu dau, truoc
    # khi mo/dich bat ky gi. So sanh theo duong dan tuyet doi + chuan
    # hoa (Windows khong phan biet hoa/thuong).
    if os.path.normcase(os.path.abspath(dst_path)) == os.path.normcase(os.path.abspath(src_path)):
        raise PDFError("File dịch trùng file gốc - chọn tên file dịch khác để không mất bản gốc")
    # HARDEN G3: PDF co mat khau MO -> hoi mat khau (hop thoai GUI, toi da 3
    # lan, chi giu trong RAM phien) TRUOC moi buoc mo file. Huy / sai 3 lan ->
    # PdfPasswordError (PDFError): GUI bo qua RIENG file nay. Khong co hop hoi
    # (script/handoff) -> giu hanh vi cu (probe bao E-PDF-03).
    from .pdf_password import protect_output as _pw_protect
    from .pdf_password import protect_report_outputs as _pw_protect_dual
    from .pdf_password import register_derived as _pw_register
    from .pdf_password import unlock as _pw_unlock

    _pw_unlock(src_path)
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
        if _lp_note:  # HARDEN G4
            _rep["warnings"].append(_lp_note)
        _rep["output_path"] = dst_path
        # V1 (A-23): mono da co tu truoc, tick song ngu sau thi van lam
        # ban dual neu chua co (khong can dich lai - chi ghep XObject).
        _pw_register(dst_path, src_path)  # HARDEN G3: mono cu co mat khau
        _build_dual_pdf(src_path, dst_path, opts, _rep, force=False)
        _pw_protect_dual(_rep, src_path)
        return _rep
    doc = fitz.open(src_path)
    # PDF ma hoa: truoc day roi thang vao ham dich roi crash giua chung
    # bang "ValueError: document closed or encrypted", lam hong ca dot
    # xuat bo cuc. Bao ro ngay tu dau de giao dien bo qua file nay.
    if doc.needs_pass:
        doc.close()
        raise PDFError("PDF bi khoa bang mat khau - hay mo khoa truoc khi dich")
    # HARDEN G5: kiem cho trong TRUOC khi dich (thu muc ban dich + du lieu);
    # thieu -> tu choi ngay (0 doan dich, khong file tam), cau bao co dau.
    try:
        from . import disk_budget as _db

        _need = _db.estimate(len(doc), os.path.getsize(src_path), None,
                             opts.get("ocr_read_mode") == "best", bool(opts.get("dual")))
        _dk = _db.check(os.path.dirname(dst_path) or ".", config.BASE_DIR, _need)
    except Exception:  # noqa: BLE001 - khong doc duoc -> khong chan (fail mem)
        _dk = {"ok": True}
    if not _dk.get("ok", True):
        doc.close()
        raise PDFError(_dk["msg"])
    out = _SpillDoc()  # MEM (G11): sach dai khong nam tron trong RAM (xem _SpillDoc)
    tmp_path = None
    try:
        dst_dir = os.path.dirname(dst_path) or "."
        os.makedirs(dst_dir, exist_ok=True)
        tmp_path = os.path.join(dst_dir, "." + os.path.basename(dst_path) + ".tmp")
        with contextlib.ExitStack() as _m3:  # FIXM: pham vi (3) theo trang (dong ca khi loi)
            report = _translate_pdf_layout_inner(
                doc, out, src_path, tmp_path, translator, opts, tesseract_cmd, progress, _m3=_m3
            )
        # A-11: tu choi giao file rong (khong co ly do) - khong tao file.
        if _refuse_empty(report):
            try:
                os.remove(tmp_path)
            except Exception as _e_sil:
                _silent(None, "translate_pdf_layout", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
            raise PDFError(
                "Không dịch được đoạn nào và không có lý do ghi lại - "
                "không giao file (kiểm tra lại nhà cung cấp / file gốc)"
            )
        # A-05: audit file tam truoc khi publish.
        # 1.6.8.3 X4: trang da kiem audit_page o chot tung trang -> khong kiem lai (chi giu ma cap file + trang chua kiem).
        # SACHDICH_FULL_AUDIT=1 -> kiem lai ca file nhu 1.6.8.2 (de cong PC so sanh 2 cach cho cung ket qua).
        _full_aud = os.environ.get("SACHDICH_FULL_AUDIT") == "1"
        _skip_aud = None if _full_aud else set(report.pop("_dnh_audited", None) or ())
        # S6: trang da qua cong nhung BI VE LAI chu trong hinh sau cong
        # (dirty) -> kiem cuoi audit lai dung trang do, khong tin bang chung cu.
        # Trang ngoai khoang chep nguyen ca cum -> chi so van tay re o kiem
        # cuoi, lech moi audit day du (truoc day audit day du moi trang).
        _untouched_aud = None
        if not _full_aud:
            _dirty = {int(p) - 1 for p in (report.get("pictures_redrawn_pages") or ())}
            # Kiem toan dem 16/12: khung vang/ghi chu pic_kept ghi sau cong
            # tung trang cung la trang ban - kiem cuoi audit lai, khong tin
            # bang chung cu.
            _dirty |= {int(p) for p in (report.get("_flag_marks") or {})}
            _skip_aud = (_skip_aud or set()) - _dirty
            _untouched_aud = {int(p) - 1 for p in (report.get("pages_out_of_range") or ())} - _dirty
            # 1.6.9.1: trang trang/trung bo qua co chu dich (giu trong
            # file, 0 luot Lens/Google) khong phai trang chua dich.
            _untouched_aud |= {int(p) - 1 for p in
                               (report.get("pages_skipped_blank") or [])}
            _untouched_aud |= {int(p) - 1 for p in
                               (report.get("pages_skipped_duplicate") or [])}
            _untouched_aud -= _dirty
        report.pop("_page1695_prev", None)  # chi de phan loai trang ke
        # 1.6.9.5: kiem dich link/muc luc tren file tam; dich sai/mat
        # sua an toan theo anh xa trang goc truoc khi giao, dich hong
        # con lai liet ke canh bao (khong chan file ra).
        audit = audit_layout_pdf(src_path, tmp_path, report.get("inpainted_by_page"),
                                 report.get("pictures_redrawn_rects"), skip_pages=_skip_aud,
                                 untouched_pages=_untouched_aud, fix_links=True)
        report["audit"] = audit
        _lk1695 = (audit.get("stats") or {}).get("link_issues") or []
        if _lk1695:
            report["warnings"].append(
                f"Kiểm link/mục lục sau xuất: còn {len(_lk1695)} đích "
                f"cần soát ({(audit.get('stats') or {}).get('link_summary_vi', '')})"
                " - xem danh sách soát trong trình sửa")
        if audit["errors"]:
            report["status"] = "loi_kiem_chung"
            report["warnings"].append(
                f"Kiểm chứng sau xuất phát hiện {len(audit['errors'])} lỗi "
                f"(mã: {', '.join(sorted({e['code'] for e in audit['errors']}))}) - "
                "file vẫn được giao, hãy kiểm tra lại"
            )
        # HARDEN G3: goc co mat khau mo -> khoa ban dich cung mat khau (AES-256,
        # giu quyen goc, kiem lai truoc khi thay) TRUOC khi publish; user chon
        # "khong mat khau" -> ghi ro. Khoa that bai -> raise, khong giao ban tran.
        _pwst = _pw_protect(tmp_path, src_path)
        if _pwst in ("protected", "plain"):
            from .warn_i18n import wmsg as _pw_wmsg

            report["password"] = _pwst
            report["warnings"].append(
                _pw_wmsg("pdf_pw_output_kept" if _pwst == "protected" else "pdf_pw_output_plain")
            )
        report["output_path"] = dst_path  # HARDEN G4: GUI mo DUNG file (co the da rut ten)
        try:  # PMT-2: ghi ho so doan ra JSON CHI khi duoc yeu cau (do / xuat Word); mac dinh khong ghi gi
            _para_record.save(report, dst_path, opts)
            report["_src_pdf"] = os.path.abspath(src_path)  # 1.6.8.3 M1: Word cat anh nen tu trang GOC
            _ws_path = _para_record.save_struct(report, dst_path, opts)  # 0b (PREP-7): ban ghi cau truc Word
            if _ws_path:
                report["word_struct_path"] = _ws_path
        except Exception as _e_p2s:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"PMT-2: ghi ho so doan loi: {type(_e_p2s).__name__}: {_e_p2s}")
        if _lp_note:
            report["warnings"].append(_lp_note)
        status, info = safe_publish(tmp_path, dst_path, overwrite=overwrite)
        tmp_path = None  # da publish hoac da xoa tmp
        if status == "error":
            raise PDFError(f"Không ghi được file dịch: {info}")
        if status == "skipped":
            report["status"] = "skipped"
            report["warnings"].append(f"File dịch đã tồn tại, bỏ qua: {os.path.basename(dst_path)}")
            # Mono cu van nam do: chi lam dual neu chua co.
            _pw_register(dst_path, src_path)  # HARDEN G3
            _build_dual_pdf(src_path, dst_path, opts, report, force=False)
            _pw_protect_dual(report, src_path)
        elif status == "ok":
            # V1 (A-23): mono moi xuat xong -> xuat them ban song ngu neu tick.
            _pw_register(dst_path, src_path)  # HARDEN G3: mo lai mono co mat khau
            _build_dual_pdf(src_path, dst_path, opts, report, force=True)
            _pw_protect_dual(report, src_path)
            # N3: con doan offline -> ghi viec cho nang cap (het -> xoa).
            # 1.6.8.1: file ANH -> image_pdf tu ghi viec (src = ANH GOC, co anh da giao), khong ghi o day.
            if (not getattr(translator, "_upgrading_offline", False) and hasattr(translator, "online_policy")
                    and not (opts or {}).get("_image_job")):  # 1.6.8.2: ca PDF nguon o cache ("Chỉ Word") - xem _remake_extras
                try:
                    from .config import translate_mode_of
                    from .online_policy import PendingUpgrades

                    # FIXB (G3b MAJOR-6): ghi che do luc xuat xong - viec o che
                    # do "Chỉ dịch offline" KHONG BAO GIO tu gui len Google.
                    _mode = translate_mode_of(getattr(translator, "settings", None) or {})
                    # FIXE/FIXM: file co doan dich OFFLINE luc che do (3) co hieu luc
                    # (user doi che do GIUA file) -> ghi nhu (3): khoi dich o (3) giu
                    # nguyen, khong tu nang cap (chi offline du phong cua (2) moi nang cap).
                    if int(getattr(translator, "offline3_count", 0) or 0) > _o3_0:
                        _mode = "offline_only"
                    PendingUpgrades().record(src_path, dst_path, opts, report, mode=_mode)
                except Exception as _e_sil:
                    _silent(None, "translate_pdf_layout", _e_sil, quiet=False)  # G2/N15 (1.6.8): khong im lang
        # 1.6.8.6 tich hop lane A: so doan pha ghi -> danh muc trinh sua
        # (du lop vang khong-vua/lone/term/review/chu hinh). Duong Word
        # dung cung report nay nen xuat Word cung co so. Xuat tung phan
        # (khoang trang / trang dung lai cache / trang scan chua co
        # para_record) thi gop theo trang, khong xoa danh muc phan con
        # lai. Loi ghi so khong bao gio lam hong file da giao.
        try:
            _book_id = getattr(translator, "book_id", None)
            _store_fn = getattr(translator, "edit_store", None)
            if _book_id and callable(_store_fn) and (
                    report.get("para_records") or report.get("pic_lines")):
                from . import user_edits as _UE

                _total = int(report.get("pages") or 0)
                _covered = len(report.get("para_records") or {})
                _merge = bool(report.get("pages_out_of_range")) or (
                    _total > 0 and _covered < _total)
                report["write_ledger_segments"] = _UE.persist_write_ledger(
                    _store_fn(), _book_id, report, src_path, opts,
                    prev_out=dst_path, merge=_merge)
        except Exception as _e_ledger:  # noqa: BLE001
            _silent(report, "write_ledger", _e_ledger)
        return report
    finally:
        # Loi giua chung cung phai dong file (khong ro handle, khong
        # khoa file dich do tren Windows) va don file tam.
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except Exception as _e_sil:
                _silent(None, "translate_pdf_layout", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        try:
            out.close()
        except Exception as _e_sil:
            _silent(None, "translate_pdf_layout", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang
        try:
            doc.close()
        except Exception as _e_sil:
            _silent(None, "translate_pdf_layout", _e_sil, quiet=True)  # G2/N15 (1.6.8): khong im lang


def _translate_pdf_layout_inner(
    doc, out, src_path, dst_path, translator, opts, tesseract_cmd=None, progress=None, _m3=None
):
    """Phan chinh cua translate_pdf_layout (da co try/finally o ngoai).
    dst_path o day la file .tmp - publish o lop ngoai (A-11)."""
    from .ocr_engine import SCAN_IMAGE_MIN_COVERAGE, decide_page_ocr, ocr_page, page_scan_coverage
    from .ocr_engine import page_text_visibility as _page_text_visibility  # PMT-8b
    from .warn_i18n import wmsg as _wmsg
    from .pdf_tools import pdf_render_page

    report = _new_report(src_path, len(doc))
    if (opts or {}).get("word_struct_dir") or os.environ.get("SACHDICH_WORD_STRUCT_DIR"):
        report["_ws_on"] = True  # 0b (PREP-7): ban ghi cau truc Word (mac dinh TAT)
    _silent_begin()  # G2/N15
    if _doc_has_xfa(doc):  # KS-6: bieu mau dong XFA -> bao ro (trang giu cho khong tinh la da dich)
        report["xfa"] = True
        report["warnings"].append(_wmsg("ks6_xfa"))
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
    # RANGE (v1.6.7): dich theo khoang trang (opts["page_range"] = "1-5,8", ""
    # = tat ca). Trang NGOAI khoang: chep nguyen trang goc (file ket qua van du
    # moi trang), KHONG OCR, KHONG gui di dich, KHONG tinh la "chua dich" (ghi
    # rieng report["pages_out_of_range"]). Chuoi khoang hong -> raise (khong
    # doan: dich ca cuon co the gui di nhung trang user khong chon).
    _range_sel = None
    if str(opts.get("page_range") or "").strip():
        from . import page_range as _pr

        _range_sel = _pr.from_spec(opts.get("page_range"), len(doc))
        report["page_range"] = _pr.to_spec(_range_sel)
        report["pages_out_of_range"] = [p + 1 for p in sorted(_pr.complement(_range_sel, len(doc)))]
    # A2 (1.6.8.4): trang ngoai khoang chep ca cum bang insert_pdf(links=1)
    # - MuPDF giu link URI + GOTO tro trong cum / ve trang da co. Chi link
    # GOTO/NAMED cua trang ngoai khoang tro TOI trang chua chep (sau cum,
    # vd trang cuoi cum tro sang trang dich ke tiep) moi bi MuPDF bo khi
    # chep cum -> thu thap link moi trang (re) nhung chi gan lai dung
    # nhung link do + link trang dich (nhu cu). Gan lai tat ca = nhan doi.
    _links_ok = True
    try:
        _src_links = [doc[pno].get_links() for pno in range(len(doc))]
    except Exception:
        _src_links = []
        _links_ok = False
    _run_end_of = {}
    if _range_sel is not None:
        _p = 0
        while _p < len(doc):
            if _p in _range_sel:
                _p += 1
                continue
            _e = _p + 1
            while _e < len(doc) and _e not in _range_sel:
                _e += 1
            for _q in range(_p, _e):
                _run_end_of[_q] = _e
            _p = _e
    if _range_sel is not None:
        log_event("INFO", "A2-RANGE", "Dich theo khoang trang - trang ngoai khoang chep nguyen ca cum",
                  {"pages_total": len(doc), "pages_selected": len(_range_sel),
                   "pages_out_of_range": len(doc) - len(_range_sel)})
    # FIXM: trang GUI da dich o che do (3) (opts["_mode3_pages"]) -> xuat lai trang do nhu
    # (3): ban offline trong TM / dich offline, KHONG goi Google (khoi (3) giu nguyen).
    try:
        _m3_pages = {int(x) for x in (opts.get("_mode3_pages") or ())}
    except Exception:  # noqa: BLE001 - du lieu la -> khong co trang nao (nhu cu)
        _m3_pages = set()
    _m3_scope = getattr(translator, "mode3_scope", None) if _m3 is not None else None
    _pic_state = {"_src_doc": doc, "_range_sel": _range_sel}  # N-B + S2-b lookahead
    # S2-b: tieu de muc luc vao cua so miss chung ngay dau pha ghi -> chung
    # lo day voi chu trong hinh trang dau; khong co hinh thi tieu thu o cuoi
    # (truoc carry_outline) van dung 1 lo nhu cu. Cache-only: window_queue
    # tu bo qua (0 luot goi).
    try:
        _wq0 = getattr(translator, "window_queue", None)
        if callable(_wq0):
            _titles = []
            for _lvl, _t, _pg in doc.get_toc(simple=True) or []:
                if _range_sel is not None and not (
                        isinstance(_pg, int) and (_pg - 1) in _range_sel):
                    continue  # ngoai khoang: khong gui dich muc luc
                _t = str(_t or "")
                if any(ch.isalpha() for ch in _t) and _t not in _titles:
                    _titles.append(_t)
            if _titles:
                _wq0(_titles, opts.get("src_lang", "auto"), opts.get("dst_lang", "vi"),
                     dict(opts.get("glossary", {}) or {}), opts.get("specialty", "general"))
    except Exception as _e_tocq:  # noqa: BLE001 - chi la toi uu
        _silent(report, "toc_window", _e_tocq)
    _bulk_done = set()  # A2: trang ngoai khoang da chep ca cum
    _built_since_spill = 0  # 1.6.8.7: spill theo trang DUNG THAT
    # 1.6.9.1: trang trang / trang trung (scan) bo qua TRUOC Lens/
    # Google, van giu trong file ket qua kem ly do. Chi xet trang it
    # chu lop text (<40 ky tu: trang scan/trang), render nho 50dpi,
    # phan loai chac chan moi bo; trang trung chep ban dich cua lan
    # dau, trang trang giu nguyen. Loi phan loai -> dich nhu cu.
    _skip1691 = {}
    try:
        from .core1691_b import classify_pages as _classify1691
        from PIL import Image as _PIL1691

        _cand1691 = []
        for _pno1691 in range(len(doc)):
            if _range_sel is not None and _pno1691 not in _range_sel:
                continue
            _txt1691 = doc[_pno1691].get_text("text") or ""
            if len(_txt1691.strip()) >= 40:
                continue
            _pix1691 = doc[_pno1691].get_pixmap(dpi=50, alpha=False)
            _img1691 = _PIL1691.frombytes(
                "RGB", (_pix1691.width, _pix1691.height),
                _pix1691.samples)
            _cand1691.append({"page": _pno1691 + 1, "img": _img1691,
                              "text_chars": len(_txt1691.strip()),
                              "orig_text": _txt1691})
        for _row1691 in _classify1691(_cand1691):
            if _row1691.get("action") in ("skip_blank",
                                          "skip_duplicate"):
                _skip1691[int(_row1691["page"]) - 1] = _row1691
    except Exception as _e1691:  # noqa: BLE001 - khong chac thi dich nhu cu
        _skip1691 = {}
        _silent(report, "skip_blank_dup1691", _e1691)
    # 1.6.8.6 B + 1.6.8.7 MAJOR-5: trang da dung + qua cong kiem duoc
    # nho NGAY trong dot dich thuong (truoc day chi nho khi xuat
    # cache-only, nen xuat-ngay lan dau dung lai 16 trang ~800 s du
    # sach vua dich xong). Tai dung chi o xuat cache-only va phai qua
    # kiem chung delta: ban sua tay moi/xoa, doan giu goc nay da co
    # ban dich, trang offline/Lens cho -> dung lai that. Word struct
    # dang bat thi khong dung (Word can ban ghi cau truc tung trang).
    _pbc_put_on = not report.get("_ws_on") \
        and os.environ.get("SACHDICH_NO_PAGE_CACHE") != "1"
    _pbc_get_on = _pbc_put_on and bool(opts.get("_cache_only"))
    try:
        from . import page_build_cache as _pbc_sig_mod
        _tm_sig_now = _pbc_sig_mod.tm_sig(translator)
    except Exception:  # noqa: BLE001
        _tm_sig_now = None

    def _pbc_delta_valid(_delta, _pno):
        try:
            _ints = _delta.get("ints") or {}
            if int(_ints.get("offline_blocks") or 0) or \
                    int(_ints.get("mode3_offline_blocks") or 0):
                return False  # ban offline tam, phai nang cap online
            _lists = _delta.get("lists") or {}
            if _lists.get("offline_block_list") or \
                    _lists.get("ocr_lens_pending_pages") or \
                    _lists.get("ocr_budget_pages"):
                return False
            _recs = []
            for _kt, _kk, _vv in (_delta.get("dicts") or {}).get(
                    "para_records") or []:
                if int(_kk) == _pno + 1:
                    _recs = _vv or []
            _fold = lambda t: " ".join(str(t or "").split()).casefold()
            # Trang nho da dung bang ban sua tay: para_records khong
            # ghi co 'edited' cho than bai, delta chi co tap
            # _user_edit_texts. Ban sua da xoa/hoan tac ma van tai
            # dung thi ban sua cu song lai trong file xuat (do Roitt
            # p80) -> kiem tap nay truoc.
            for _src_e in (_delta.get("sets") or {}).get(
                    "_user_edit_texts") or []:
                if not hasattr(translator, "user_edit_lookup"):
                    return False
                with translator.segment_context(_pno + 1, None):
                    if translator.user_edit_lookup(
                            _src_e, opts.get("dst_lang", "vi")) is None:
                        return False
            for _rec in _recs:
                _src_t = str(_rec.get("src_text") or "")
                if not _src_t.strip():
                    continue
                _hit = None
                if hasattr(translator, "user_edit_lookup"):
                    with translator.segment_context(
                            _pno + 1, _rec.get("id")):
                        _hit = translator.user_edit_lookup(
                            _src_t, opts.get("dst_lang", "vi"))
                _trans_t = str(_rec.get("trans_text") or "")
                if _hit is not None:
                    _edited_t = str(_hit.get("edited_trans") or "")
                    if not _edited_t or _fold(_edited_t) not in \
                            _fold(_trans_t):
                        return False  # sua tay moi chua vao trang nho
                elif "edited" in (_rec.get("flags") or []):
                    return False  # ban sua da xoa/hoan tac
                elif str(_rec.get("status") or "") in (
                        "kept", "kept_not_fit", "restored_original",
                        "preserved_page") and not (
                        _tm_sig_now is not None
                        and _delta.get("_tm_sig") == _tm_sig_now):
                    # Doan giu goc luc dung trang: nay da co ban dich
                    # luu thi dung lai de khong giu tieng Anh mai.
                    _co = getattr(translator, "cache_only", None)
                    _ru = getattr(translator, "reuse_flagged", None)
                    if _co is not None and _ru is not None:
                        with _co(), _ru(), translator.segment_context(
                                _pno + 1, _rec.get("id")):
                            _now = translator.translate_paragraph(
                                _src_t, opts.get("src_lang", "auto"),
                                opts.get("dst_lang", "vi"),
                                dict(opts.get("glossary") or {}),
                                opts.get("specialty", "general"))
                        if _now and _fold(_now) != _fold(_src_t) and \
                                _fold(_now) not in _fold(_trans_t):
                            return False
            for _item in _lists.get("pic_lines") or []:
                if int(_item.get("page") or 0) != _pno + 1:
                    continue
                _hit = None
                if hasattr(translator, "user_edit_lookup"):
                    with translator.segment_context(
                            _pno + 1, _item.get("seg_id")):
                        _hit = translator.user_edit_lookup(
                            str(_item.get("orig") or ""),
                            opts.get("dst_lang", "vi"))
                if _hit is not None and _fold(
                        _hit.get("edited_trans")) not in _fold(
                        _item.get("trans")):
                    return False
                if _hit is None and "edited" in (_item.get("flags")
                                                 or []):
                    return False
            return True
        except Exception:  # noqa: BLE001 - khong chac thi dung lai
            return False
    for pno in range(len(doc)):
        if _range_sel is not None and pno not in _range_sel:
            if pno not in _bulk_done:
                _run_end = pno + 1
                while _run_end < len(doc) and _run_end not in _range_sel:
                    _run_end += 1
                # A2: chep ca cum trang ngoai khoang trong 1 lan insert_pdf
                # (links=1: MuPDF giu link GOTO/URI cua cum, dich trang dung
                # den dung trang trong file ket qua vi so trang khong doi).
                out.insert_pdf(doc, from_page=pno, to_page=_run_end - 1, links=1)
                _bulk_done.update(range(pno, _run_end))
                # 1.6.8.7 MAJOR-5: trang chep nguyen ca cum khong lam
                # phinh RAM nhu trang dung that; spill o day ghi lai ca
                # cuon (do Roitt: save la phan lon 556 s/2 trang sua).
                # Chi spill khi da dung >=SPILL_EVERY trang that.
                if _built_since_spill >= SPILL_EVERY and \
                        isinstance(out, _SpillDoc) and _run_end < len(doc):
                    out.spill(dst_path, report)
                    _built_since_spill = 0
                if progress:
                    progress(_run_end, len(doc))
            continue
        if pno in _skip1691:
            # 1.6.9.1: bo qua Lens/Google, trang van trong file.
            _row1691 = _skip1691[pno]
            _dup1691 = _row1691.get("duplicate_of")
            _copied1691 = False
            if _row1691.get("action") == "skip_duplicate" and \
                    _dup1691 and 1 <= int(_dup1691) <= pno and \
                    len(out) >= int(_dup1691):
                try:
                    # Chep trang dich lan dau qua tai lieu tam: copy_page
                    # trong cung doc mat lop chu tren ban dung scan
                    # (do cong PC trang trung ra trang trang).
                    _tmp1691 = fitz.open()
                    try:
                        _tmp1691.insert_pdf(
                            out._d if hasattr(out, "_d") else out,
                            from_page=int(_dup1691) - 1,
                            to_page=int(_dup1691) - 1, links=0)
                        out.insert_pdf(_tmp1691, from_page=0, to_page=0,
                                       links=0)
                    finally:
                        _tmp1691.close()
                    _copied1691 = len(out) == pno + 1
                except Exception:  # noqa: BLE001 - chep loi -> giu goc
                    _copied1691 = False
                    while len(out) > pno:
                        out.delete_page(len(out) - 1)
            if not _copied1691:
                out.insert_pdf(doc, from_page=pno, to_page=pno, links=1)
            if _row1691.get("action") == "skip_blank":
                report.setdefault("pages_skipped_blank", []).append(pno + 1)
            else:
                report.setdefault("pages_skipped_duplicate",
                                  []).append(pno + 1)
            report["warnings"].append(
                f"Trang {pno + 1}: " + str(_row1691.get("reason_vi") or
                                           "bỏ qua trang trắng/trùng")
                + " (không gửi Lens/Google, trang vẫn giữ trong file)")
            if progress:
                progress(pno + 1, len(doc))
            continue
        _pbc_key = None
        _pbc_before = None
        if _pbc_put_on and pno not in _m3_pages:
            try:
                from . import page_build_cache as _pbc

                if not list(doc[pno].widgets() or []):
                    _pbc_key = _pbc.make_key(doc[pno], pno, opts, translator)
                _got = _pbc.get(_pbc_key) \
                    if _pbc_key and _pbc_get_on else None
                if _got is not None:
                    _data, _delta, _fp = _got
                    _cached_doc = fitz.open(stream=_data, filetype="pdf")
                    try:
                        out.insert_pdf(_cached_doc, from_page=0, to_page=0,
                                       links=0)
                    finally:
                        _cached_doc.close()
                    from .output_audit import _page_fingerprint as _fp_fn

                    if _fp and _fp_fn(out[pno]) == _fp and \
                            _pbc_delta_valid(_delta, pno):
                        # Van tay khop + delta con dung (sua tay/ban
                        # dich moi cho doan giu goc) -> khong dung lai,
                        # khong kiem lai; bao cao cong dung delta trang.
                        _pbc.apply_delta(report, _delta)
                        report["pages_reused"] = int(
                            report.get("pages_reused") or 0) + 1
                        try:
                            from . import stage_timing as _st_av
                            _st_av.add("cache_avoided", 0, calls=1)
                        except Exception:
                            pass
                        if progress:
                            progress(pno + 1, len(doc))
                        continue
                    out.delete_page(pno)  # lech van tay/delta -> dung lai
                if _pbc_key:
                    _pbc_before = _pbc.snapshot(report)
            except Exception as _e_pbc:  # noqa: BLE001 - nho hong thi dung lai
                _silent(report, "page_build_cache_get", _e_pbc, pno)
                _pbc_key = None
                _pbc_before = None
                if len(out) > pno:
                    try:
                        out.delete_page(pno)
                    except Exception:  # noqa: BLE001
                        pass
        if _m3_scope is not None and _m3_pages:
            _m3.close()
            if pno in _m3_pages:
                _m3.enter_context(_m3_scope())
        _build_t0 = time.monotonic()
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
        # PMT-2 (7b.1, 1.6.8): luong noi dung cua trang goc bi cut/hong -> MuPDF chi doc duoc 1
        # phan chu, is_repaired van False; tin hieu duy nhat = canh bao MuPDF khi doc trang.
        _dmg = _page_src_damage(src_page)
        if _dmg:
            report.setdefault("src_damaged_pages", {})[pno + 1] = _dmg
            report["warnings"].append(f"Trang {pno + 1}: " + _wmsg("pmt2_src_damaged", why=_dmg))
        _SIL_TL.page = pno + 1  # G2/N15: trang dang xu ly (cho _silent khong co pno)
        _fv = _page_form_values(src_page)  # KS-6: o AcroForm co chu -> chua dich, bao + vang
        if _fv:
            report.setdefault("form_value_pages", {})[pno + 1] = len(_fv)
            report.setdefault("_form_marks", {})[pno] = [r for r, _n, _v in _fv]
            report["warnings"].append(f"Trang {pno + 1}: " + _wmsg(
                "ks6_form_values", n=len(_fv), s="; ".join(f"{_n or '?'}={_v[:30]}" for _r, _n, _v in _fv[:5])))
        if report.get("xfa") and _xfa_placeholder_page(src_page):  # KS-6: trang giu cho cua PDF XFA
            report.setdefault("xfa_pages", []).append(pno + 1)
        _dnh_snap = _dnh_snapshot(report)  # FIXP: so dem truoc trang (de tru lai neu giu goc)
        _DNH_TL.rt = {"memo": {}, "miss": 0}  # FIXP: ban dich tung doan cua trang (dung lai khi chot)
        _dnh_scan = None  # FIXP: (anh, dong OCR truoc khi ve, opts, canh bao OCR, so dem) de dung lai trang scan
        _vis_tot, _vis_hid = _page_text_visibility(src_page)  # PMT-8b: lop OCR an cu
        _needs_ocr, _ocr_reason = decide_page_ocr(
            src_page.get_text("text"),
            opts,
            has_scan_image=page_scan_coverage(src_page) >= SCAN_IMAGE_MIN_COVERAGE,
            visible_char_count=(_vis_tot - _vis_hid) if _vis_hid else None,
        )
        if _ocr_reason == "lop_ocr_an":
            report["warnings"].append(f"Trang {pno + 1}: " + _wmsg("pmt8_hidden_layer"))
        _flag_reset(report, pno)  # FIXEYE F2
        if not _needs_ocr:
            translate_text_page(page, src_page, translator, opts, report, pno)
        else:
            # Trang scan: OCR loi (vd: chua cai Tesseract) thi GIU NGUYEN
            # trang goc va ghi canh bao - khong duoc lam hong ca cuon sach.
            try:
                _progress_detail(progress, pno, len(doc), "ocr", pno + 1, len(doc))  # 1.6.8.3 N4a
                img, res = _ocr_scan_page(src_path, src_page, pno, opts, tesseract_cmd, report,
                                          pdf_render_page, ocr_page)
                blocks = res["blocks"]
                try:  # FIX-PC1: so trang thuan o mep (khong dich, anh goc giu) -> ban ghi Word dau/chan trang
                    if not report.get("_ws_on"):
                        raise LookupError  # khong ghi ban ghi Word -> khong can
                    _sx = float(page.rect.width) / max(1, img.size[0])
                    _sy = float(page.rect.height) / max(1, img.size[1])
                    report.setdefault("_ws_pagenums", {})[pno] = [
                        (x["text"], (x["bbox"][0] * _sx, x["bbox"][1] * _sy, x["bbox"][2] * _sx, x["bbox"][3] * _sy))
                        for x in res.get("page_numbers") or ()]
                except LookupError:
                    pass
                except Exception as _e_pn:  # noqa: BLE001 - chi ghi
                    _silent(report, "scan_page_numbers", _e_pn, pno)
                if res.get("lens_pending"):
                    # 1.6.8 che do OCR Tu dong: Lens loi -> trang doc bang may; ghi de DOC LAI bang Lens khi dung lai
                    # duoc (online_policy.pending_blocks -> viec cho nang cap, nhu doan dich offline N3)
                    report.setdefault("ocr_lens_pending_pages", []).append(pno + 1)
                if res.get("ocr_by"):
                    report.setdefault("ocr_by_pages", {})[pno + 1] = res["ocr_by"]
                low = sum(
                    1
                    for b in blocks
                    if isinstance(b.get("conf"), (int, float)) and 0 <= b["conf"] and not _ocr_conf_ok(b)
                )
                # 1.6.9.0 Lane A: tin hieu chat luong OCR/Lens cua trang
                # de xep hang soát truoc kem ly do tieng Viet.
                _confs = [float(b["conf"]) for b in blocks
                          if isinstance(b.get("conf"), (int, float))
                          and 0 <= b["conf"] <= 100]
                report["scan_pages"].append(
                    {"page": pno + 1, "blocks": len(blocks), "low_conf": low,
                     "low_conf_words": len(res.get("low_conf_words") or ()),
                     "failed_regions": len(res.get("failed_regions") or ()),
                     "lens_pending": bool(res.get("lens_pending")),
                     "budget_hit": bool(res.get("budget_hit")),
                     "ocr_by": res.get("ocr_by") or "",
                     "mean_conf": (round(sum(_confs) / len(_confs), 1)
                                   if _confs else None),
                     "deskew_angle": (res.get("deskew") or {}).get("angle")
                     if (res.get("deskew") or {}).get("applied") else None}
                )
                _dsk = res.get("deskew") or {}
                if _dsk.get("applied") and _dsk.get("summary_vi"):
                    # 1.6.9.0 (5): bao ro trang nghieng da xoay truoc
                    # Lens; anh/trang goc giu nguyen, khung ve toa do goc.
                    report["warnings"].append(_dsk["summary_vi"])
                try:
                    from .core1690_a import (cross_page_candidate as _cpc,
                                              rank_ocr_pages as _rank_ocr)
                    report["ocr_review_pages"] = _rank_ocr(
                        report["scan_pages"])
                    # Cau cat qua trang o trang QUET: chua noi tu dong
                    # (bo cuc scan khac) nhung phai bao de soát, khong
                    # de 2 manh dich rieng trong im lang.
                    _body = [b for b in blocks
                             if len(str(b.get("text") or "").split()) >= 4
                             and b.get("bbox")]
                    _prev = report.get("_scan_last_block")
                    if _prev and _prev.get("page") == pno and _body:
                        _first = min(_body, key=lambda b: (b["bbox"][0],
                                                           b["bbox"][1]))
                        _v = _cpc(_prev["block"], _first)
                        if _v["verdict"] in ("join", "review"):
                            report["join1690_scan_review"] = \
                                report.get("join1690_scan_review", 0) + 1
                            report.setdefault("join_review_pages",
                                              []).append(pno + 1)
                            report["warnings"].append(
                                f"Trang {pno}–{pno + 1} (quét): "
                                f"{_v['reason']} — hai mảnh đang dịch "
                                f"riêng, cần soát chỗ ngắt qua trang")
                    if _body:
                        _last = max(_body, key=lambda b: (b["bbox"][0],
                                                          b["bbox"][1]))
                        report["_scan_last_block"] = {
                            "page": pno + 1,
                            "block": {k: _last.get(k) for k in
                                      ("text", "bbox", "font", "size",
                                       "role")}}
                except Exception as _e_q:  # noqa: BLE001 - chi bao cao
                    _silent(report, "ocr_quality1690", _e_q, pno)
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
                    report.setdefault("page_coverage", {})[pno + 1] = {
                        "total": 0, "translated": 0, "same_as_source": 0, "numbers": 0, "kept": 0,
                        "kept_lines": [], "protected_untranslated": 0, "protected_lines": [],
                        "figure_junk": 0, "figure_junk_lines": [], "complete": False,
                        "whole_page_kept": "ocr_no_text",
                    }
                    report.setdefault("pages_not_full", []).append(pno + 1)
                    if opts.get("scan_leftover_ink", True):
                        try:  # V168-NEXT-6 (G-10): trang CO muc chu ma OCR tra 0 dong -> to vang vung chu (khong lang le)
                            _sx0 = float(page.rect.width) / max(1, img.size[0])
                            _sy0 = float(page.rect.height) / max(1, img.size[1])
                            _scan_leftover_ink(page, img, [], opts, report, pno, _sx0, _sy0)
                        except Exception as _e_lo:  # noqa: BLE001
                            _silent(report, "scan_leftover_empty", _e_lo, pno)
                else:
                    # FIXP (luat user 21:56 "boi cho do thoi chu sao boi ca trang"): trang nhieu dong
                    # tin cay thap KHONG con giu ca trang - dong doc duoc van dich, DUNG tung dong tin
                    # cay thap giu anh goc + bao rieng (overlay_ocr_page, _ocr_conf_ok).
                    if low * 2 > len(blocks):
                        report["warnings"].append(
                            f"Trang {pno + 1} (scan): {low}/{len(blocks)} dòng scan tin cậy thấp "
                            f"(< {OCR_MIN_CONF}) - chỉ giữ nguyên đúng các dòng đó, phần còn lại vẫn dịch"
                        )
                    # fix45: ngon ngu OCR da nhan dien (bia "Tu nhan dien" ->
                    # en) dung lam ngon ngu GOC khi dich tung dong - dong
                    # ngan ("CLINICAL") khong tu doan duoc, offline can biet.
                    _o = opts
                    if opts.get("src_lang") == "auto" and res.get("ocr_lang_detected"):
                        _o = dict(opts, src_lang=res["ocr_lang_detected"])
                    # Mo hinh bo cuc (lai): bao ve vung hinh/cong thuc/trang
                    # tri + thu tu doc. Loi/khong co -> duong cu (da bao).
                    _apply_layout_model(img, blocks, _o, report, pno)
                    import copy as _copy

                    if res.get("failed_regions"):
                        # FIXP-FIN (FIXR R6): vung OCR hong -> overlay giu anh goc dung vung do
                        _o = dict(_o, _ocr_failed_regions=list(res["failed_regions"]))
                    _o = dict(_o, _low_words=list(res.get("low_conf_words") or ()))  # FIXEYE F2
                    try:  # V168-NEXT-6: so trang Lens/may tach rieng (giu anh goc) - kiem muc con sot khong bao nham
                        _o = dict(_o, _page_num_boxes=[tuple(float(v) for v in x["bbox"][:4])
                                                       for x in res.get("page_numbers") or () if x.get("bbox")])
                    except Exception:  # noqa: BLE001
                        pass
                    _dnh_scan = (img, _copy.deepcopy(blocks), _o, list(res["warnings"]), _dnh_snapshot(report))
                    overlay_ocr_page(page, img, blocks, translator, _o, report, pno)
                if res.get("budget_hit"):
                    # FIX-F9b (f): OCR trang het ngan sach (lop doc lai bi dung) -> danh dau ca trang + liet ke
                    _flag_add(report, pno, tuple(page.rect), "budget", style="page")
                    report.setdefault("ocr_budget_pages", []).append(pno + 1)
                report["warnings"].extend(f"Trang {pno + 1} (scan): {w}" for w in res["warnings"])
            except Exception as e:
                if type(e).__name__ == "LensWaitStopped":
                    raise  # che do Chi Lens: user bam Dung khi dang cho Lens -> dung dot (khong giu trang goc lang le)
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
                from .ocr_engine import OcrModelMissing

                if isinstance(e, OcrModelMissing):
                    # FIXB (FIXA MINOR-8): noi NGUYEN NHAN + cach sua (thieu bo OCR
                    # chu A Dong) thay vi cau chung; render vi/en/fr qua warn_i18n.
                    report["warnings"].append(f"Trang {pno + 1} (scan): {e}")
                else:
                    report["warnings"].append(
                        f"Trang {pno + 1} (scan): không OCR được - giữ nguyên trang gốc (E-OCR-02)"
                    )
                report["failure_reasons"]["trang_scan_ocr_loi"] += 1
                if not any(s["page"] == pno + 1 for s in report["scan_pages"]):
                    report["scan_pages"].append(
                        {"page": pno + 1, "blocks": 0, "low_conf": 0, "error": str(e)}
                    )
        # FIXP (DO NO HARM, user 2026-11-28 18:56): CHOT CUOI MOI TRANG - kiem tra trang
        # vua ghi (audit_page: chu de / tran / rac / o vuong / mat doan / hong hinh /
        # viet de vung bao ve) -> hong thi THAY bang trang goc + bao ro, khong tinh da dich.
        # FIXP (luat user 21:47/21:56): trang scan dung lai bang DUNG dong OCR + ban dich da co
        # (khong OCR lai, khong goi bo dich), giu anh goc dung khoi hong.
        def _dnh_scan_retry(_pg, _keep, _ctx=_dnh_scan):
            import copy as _copy

            _img, _bl, _oo, _ws, _rs = _ctx
            overlay_ocr_page(_pg, _img, _copy.deepcopy(_bl), translator, dict(_oo, _dnh_keep=_keep), report, pno)
            report["warnings"].extend(f"Trang {pno + 1} (scan): {w}" for w in _ws)

        _ws_img = _dnh_scan[0] if (_needs_ocr and _dnh_scan is not None and report.get("_ws_on")) else None  # PREP-11
        try:
            if _needs_ocr:
                _dnh_page_gate(doc, out, pno, report, _links_ok, _dnh_snap,
                               retry=_dnh_scan_retry if _dnh_scan is not None else None,
                               retry_snap=_dnh_scan[4] if _dnh_scan is not None else None,
                               scan=True)
            else:
                _dnh_page_gate(doc, out, pno, report, _links_ok, _dnh_snap,
                               retry=lambda _pg, _keep, _sp=src_page: translate_text_page(
                                   _pg, _sp, translator, dict(opts, _dnh_keep=_keep), report, pno))
        finally:
            _DNH_TL.rt = None
            _dnh_scan = None
        # FIX-F9b (ROOTCAUSE2 C1): chot bat bien cuoi trang - chi them to vang + log INV-xx
        try:
            _inv_check_page(out[pno], report, pno)
        except Exception as _e:  # noqa: BLE001
            log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: chot bat bien khong chay: {type(_e).__name__}: {_e}")
        if not _needs_ocr:
            # FIX-F9c (ROOTCAUSE2 C9/B5): khoi doi chu sau khi dich -> tra ban dich truot -> chu goc con nguyen
            # tren trang ma KHONG vang/log (F8 G1 p8). Chot cuoi doc lap voi khoa tra cuu: moi dong chu goc
            # con NGUYEN VEN (cung font/co/chu/vi tri) co >= 3 tu that ma chua vang -> to vang dam + log INV-06.
            try:
                _inv_untouched_src(src_page, out[pno], report, pno)
            except Exception as _e:  # noqa: BLE001
                log_event("WARNING", "E-LAY-01", f"Trang {pno + 1}: kiem chu goc con nguyen loi: {type(_e).__name__}: {_e}")
        _ws_plan = list((report.get("_inv_plan") or {}).get(pno) or ()) if _ws_img is not None else None  # PREP-11
        (report.get("_inv") or {}).pop(pno, None)
        (report.get("_inv_plan") or {}).pop(pno, None)
        # N-B (1.6.8, PREP-7): chu trong hinh raster (trang co lop chu) -> ve ban dich len hinh (MAC DINH BAT, PICON)
        if not _needs_ocr and opts.get("picture_text_redraw", True):
            try:
                if isinstance(_pic_state, dict):
                    _pic_state["_progress"] = (progress, pno, len(doc)) if progress else None
                from . import stage_timing as _st_pic
                with _st_pic.stage("picture"):
                    _redraw_pdf_pictures(out[pno], translator, opts, report, pno, _pic_state)
            except Exception as _e_px:  # noqa: BLE001
                if type(_e_px).__name__ in ("LayoutExportCancelled", "LensWaitStopped"):
                    raise  # 1.6.8.3 N4a/K1: Dung / huy tu cb tien do hoac khi cho Lens -> noi len (khong nuot)
                _silent(report, "redraw_pdf_pictures", _e_px, pno)
        # FIXEYE F2: cho giu goc / can xem lai -> chu thich vang that trong file (sau chot do-no-harm,
        # khong bao gio lam hong trang: loi -> bo qua danh dau).
        if _needs_ocr:  # PREP-8: trang scan -> _flag_where (cau giu goc / so) thanh vang tren trang da ve
            try:
                _flag_where_to_marks(report, pno, out[pno])
            except Exception as _e_fw:  # noqa: BLE001
                _silent(report, "scan_flag_where", _e_fw, pno)
            if _ws_img is not None and _ws_plan:  # PREP-11: ban ghi Word trang scan (CHI GHI, mac dinh TAT)
                try:
                    _wtp = (report.get("_ws_trans_page") or {}).pop(pno, None)  # 1.6.8.3 M2
                    if _wtp is not None:
                        _fm = report.setdefault("_flag_marks", {})
                        _fd = report.setdefault("_flag_detail", {})
                        _old = (_fm.get(pno), _fd.get(pno))
                        _fm[pno], _fd[pno] = _wtp[1] or [], _wtp[2] or {}
                        try:
                            _para_record.build_scan_page(report, pno, _wtp[0][0], _ws_plan, _ws_img)
                        finally:
                            _fm[pno], _fd[pno] = _old
                            if _old[0] is None:
                                _fm.pop(pno, None)
                            if _old[1] is None:
                                _fd.pop(pno, None)
                            try:
                                _wtp[0].close()
                            except Exception:  # noqa: BLE001
                                pass
                    else:
                        _para_record.build_scan_page(report, pno, out[pno], _ws_plan, _ws_img)
                except Exception as _e_ws:  # noqa: BLE001 - ban ghi Word khong bao gio lam hong trang
                    report.setdefault("word_struct_errors", []).append([pno + 1, f"scan {type(_e_ws).__name__}: {_e_ws}"])
            _ws_img = _ws_plan = None
        try:
            _apply_flag_marks(out[pno], report, pno)
        except Exception as _e_fm:  # noqa: BLE001 - G2/N15: khong im lang
            _silent(report, "apply_flag_marks", _e_fm, pno)
        try:  # G-28 (gop y #2): ty le vang bat thuong -> bao ro de user soat ca trang (chi bao, khong doi trang)
            from .warn_i18n import wmsg  # NEXT-7c: thieu import -> NameError im lang tren 3/20 trang replay rp20n7
            _yh = _yellow_share(out[pno])
            if _yh >= YELLOW_HEAVY_SHARE:
                report.setdefault("yellow_heavy_pages", []).append([pno + 1, round(100 * _yh)])
                report["warnings"].append(f"Trang {pno + 1}: " + wmsg("page_yellow_heavy", p=round(100 * _yh)))
            # G-36 (gop y #4): khoi chu dich bi thu qua nho (< 2 pt, SHRINK_FLOOR 0.10 van giu) -> chi BAO vao Can soat
            _tiny = _tiny_text_lines(out[pno], src_page=doc[pno])
            if _tiny:
                report.setdefault("tiny_text_pages", []).append([pno + 1, len(_tiny)])
                report["warnings"].append(f"Trang {pno + 1}: " + wmsg("page_tiny_text", n=len(_tiny), t=" | ".join(_tiny[:3])))
            # G-8 (gop y #1): thong ke CO CHU ban dich (chi bao cao, khong phai loi; SHRINK_FLOOR 0.10 giu nguyen)
            if not _needs_ocr:
                _size_hist_add(report, "_fs_out", out[pno])
                _size_hist_add(report, "_fs_src", doc[pno])
        except Exception as _e_yh:  # noqa: BLE001
            _silent(report, "yellow_share", _e_yh, pno)
        (report.get("_flag_marks") or {}).pop(pno, None)
        (report.get("_flag_detail") or {}).pop(pno, None)  # C4
        (report.get("_flag_bb") or {}).pop(pno, None)
        if _pbc_key and _pbc_before is not None:
            # 1.6.8.6 B: trang vua dung + qua cong -> nho de xuat lai sau
            # khong dung/kiem lai. Delta khong chac -> make_delta None ->
            # khong nho (dung lai nhu cu).
            try:
                from . import page_build_cache as _pbc2
                from .output_audit import _page_fingerprint as _fp2

                _delta2 = _pbc2.make_delta(_pbc_before, report, pno)
                # Trang tam (offline/Lens cho/het gio OCR) khong nho:
                # lan xuat sau phai dung lai de nang cap, khong phuc
                # vu ban tam mai.
                if _delta2 is not None and not (
                        int((_delta2.get("ints") or {}).get(
                            "offline_blocks") or 0)
                        or int((_delta2.get("ints") or {}).get(
                            "mode3_offline_blocks") or 0)
                        or (_delta2.get("lists") or {}).get(
                            "offline_block_list")
                        or (_delta2.get("lists") or {}).get(
                            "ocr_lens_pending_pages")
                        or (_delta2.get("lists") or {}).get(
                            "ocr_budget_pages")):
                    _one = fitz.open()
                    try:
                        _one.insert_pdf(
                            out._d if isinstance(out, _SpillDoc) else out,
                            from_page=pno, to_page=pno, links=0)
                        _bytes = _one.tobytes(garbage=1, deflate=False)
                    finally:
                        _one.close()
                    _pbc2.put(_pbc_key, _bytes, _delta2, _fp2(out[pno]),
                              state_sig=_tm_sig_now)
            except Exception as _e_pbc2:  # noqa: BLE001
                _silent(report, "page_build_cache_put", _e_pbc2, pno)
        # MEM (G11) + 1.6.8.7: spill sau SPILL_EVERY trang DUNG THAT
        # (trang chep nguyen/tai dung khong tinh) - sach dich lien tuc
        # van spill nhu cu, xuat khoang nho khong ghi lai ca cuon.
        _built_since_spill += 1
        if _built_since_spill >= SPILL_EVERY and pno + 1 < len(doc) \
                and isinstance(out, _SpillDoc):
            out.spill(dst_path, report)
            _built_since_spill = 0
        if _needs_ocr:  # MEM2 (G11): trang scan -> nha anh da giai ma trong store MuPDF
            _release_native_caches()
        try:
            from . import stage_timing as _st_b
            _st_b.add("build", time.monotonic() - _build_t0)
        except Exception:
            pass
        if progress:
            progress(pno + 1, len(doc))
    try:  # G-8: tom tat co chu (nho nhat / trung vi ban dich so voi trung vi ban goc, so dong thu duoi 50%)
        _fs = _size_summary(report.pop("_fs_out", None), report.pop("_fs_src", None))
        if _fs:
            report["font_size_stats"] = _fs  # chi THONG TIN (khong vao warnings -> khong lam file 'can xem')
    except Exception as _e_fs:  # noqa: BLE001
        _silent(report, "font_size_stats", _e_fs, None)
    # A-19: kiem tra so/lieu tren file DICH (chi trang text - trang
    # scan so lay tu OCR nen khong so duoc voi goc).
    for pno in range(len(doc)):
        if _range_sel is not None and pno not in _range_sel:
            continue  # A2: trang ngoai khoang la ban chep y het goc - so khong the mat
        if src_page_is_text(doc, pno):
            src_text = doc[pno].get_text("text")
            dst_text = out[pno].get_text("text")
            msg = check_numbers(src_text, dst_text, opts.get("src_lang"), opts.get("dst_lang"))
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
                if kind == 4:  # AE: link NAMED -> GOTO tuong minh (cay /Dests khong theo trang)
                    link = _named_link_to_goto(link, doc) or link
                    kind = link.get("kind")
                if pno in _run_end_of:
                    # A2: trang ngoai khoang da chep ca cum - chi gan lai
                    # GOTO tro toi trang chua co luc chep cum.
                    if not (kind == 1 and link.get("page") is not None
                            and int(link["page"]) >= _run_end_of[pno]):
                        continue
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
    # AE: muc luc (bookmarks) - dich tieu de bang translator cua job, giu cap/
    # thu tu/trang/toa do dich. carry_outline khong bao gio raise.
    # FIXM: muc luc dich theo che do HIEN TAI (dang o (3) -> chi offline, 0 mang); file co
    # trang da dich o (3) -> ca muc luc dich nhu (3) (tieu de dich chung 1 lo).
    if _m3_scope is not None:
        _m3.close()
        if _m3_pages:
            _m3.enter_context(_m3_scope())
    if report.get("pictures_redrawn"):  # N-B (PREP-7)
        report["warnings"].append(_wmsg("p7_pic_redrawn", n=report["pictures_redrawn"],
                                        y=int(report.get("pic_doubt_lines", 0) or 0)))
    try:
        _silent_collect(report)  # G2/N15: loi nho da xu ly an toan -> bao cao + 1 dong canh bao
    except Exception as _e_sc:  # noqa: BLE001
        log_event("WARNING", "E-INT-01", f"G2: tong hop loi nho loi: {type(_e_sc).__name__}: {_e_sc}")
    # KS-6: trang co o bieu mau chua dich / trang giu cho XFA -> KHONG tinh la da dich du
    for _dp in list((report.get("form_value_pages") or {})) + list(report.get("xfa_pages") or ()):
        _pcd = report.setdefault("page_coverage", {}).setdefault(_dp, {})
        _pcd["complete"] = False
        if _dp in (report.get("form_value_pages") or {}):
            _pcd["form_values_untranslated"] = report["form_value_pages"][_dp]
        if _dp in (report.get("xfa_pages") or ()):
            _pcd["xfa_placeholder"] = True
        if _dp not in report.setdefault("pages_not_full", []):
            report["pages_not_full"].append(_dp)
    # PMT-2: trang goc hong mot phan -> KHONG tinh la da dich du (du chu doc duoc van dich)
    for _dp, _dw in (report.get("src_damaged_pages") or {}).items():
        _pcd = report.setdefault("page_coverage", {}).setdefault(_dp, {})
        _pcd["complete"] = False
        _pcd["src_damaged"] = _dw
        if _dp not in report.setdefault("pages_not_full", []):
            report["pages_not_full"].append(_dp)
    try:  # S2-b: phan cua so con lai (muc luc neu khong co hinh) tieu thu
        # theo lo day vao TM truoc khi dich muc luc -> carry_outline hit cache.
        _wc9 = getattr(translator, "window_consume", None)
        if callable(_wc9):
            _wc9()
    except Exception as _e_wc9:  # noqa: BLE001 - chi la toi uu
        _silent(report, "toc_window_consume", _e_wc9)
    _carry_outline(doc, out, translator, opts, report)
    if _m3_scope is not None:
        _m3.close()
    for _wtp in (report.pop("_ws_trans_page", None) or {}).values():  # 1.6.8.3 M2: trang chup chua dung -> dong
        try:
            _wtp[0].close()
        except Exception:  # noqa: BLE001
            pass
    for _k in ("_flag_marks", "_flag_detail", "_flag_bb", "_flag_where", "_lone_txt", "_pmt2_ctx", "_split_kept_where", "_form_marks"):  # FIXEYE F2: du lieu tam (khong JSON)
        report.pop(_k, None)
    # A-27 (nhom 2): sach day (>= 200 trang) hoac file lon (>= 50 MB)
    # luu nhe (garbage=1, khong nen) de buoc save cuoi khong ket RAM;
    # sach thuong luu day du (garbage=3, deflate).
    try:
        src_size = os.path.getsize(src_path)
    except Exception:
        src_size = 0
    _save_opts = light_save_options(len(doc), src_size)
    _progress_detail(progress, len(doc), len(doc), "save", 0, 0)  # 1.6.8.3 N4a: "dang kiem + ghi file"
    out.save(dst_path, **_save_opts)
    # MEM (G10): font ban dich nhung NGUYEN FILE (do that: real_book 2 trang
    # 50 KB -> 837 KB, font = 88%) -> subset tren ban sao, kiem chung tung
    # trang (pixel + chu) roi moi thay; loi -> giu file font day du.
    _vp = None
    if _range_sel is not None and len(_range_sel) < len(doc):
        # A2: kiem subset tren trang da dich + toi da 4 trang mau ngoai
        # khoang rai deu (font dung chung ca cuon) - khong render 575 trang
        # khong dich chi de kiem font.
        _oor = sorted(set(range(len(doc))) - _range_sel)
        _sample = {_oor[int(k * (len(_oor) - 1) / 3)] for k in range(4)} if _oor else set()
        _vp = sorted(_range_sel | _sample)
    _subset_fonts_file(dst_path, report, save_opts=_save_opts, verify_pages=_vp)
    if opts.get("compress_scan_pdf"):  # 1.6.8.9: nen anh quet (mau chia se / Nang cao)
        try:
            from .book1689 import compress_scan_pdf as _csp

            _cr = _csp(dst_path)
            report["scan_compress"] = _cr
            if _cr.get("ok"):
                report["warnings"].append(
                    f"Nén ảnh quét: {_cr['before'] / 1048576:.1f} MB -> "
                    f"{_cr['after'] / 1048576:.1f} MB (giảm {_cr['saved_pct']}%, "
                    f"{_cr['images_changed']} ảnh; giữ lớp chữ + chỗ vàng).")
        except Exception as _e_c:  # noqa: BLE001 - nen loi khong hong ban dich
            log_event("WARNING", "E-INT-01", f"nen anh quet: {type(_e_c).__name__}: {_e_c}")
    return report


def src_page_is_text(doc, pno):
    """Trang co lop chu khong (de A-19 chi kiem so tren trang text)."""
    try:
        return bool(doc[pno].get_text("text").strip())
    except Exception:
        return False


def format_layout_report(report, lang="vi"):
    # v1.6.6 (Buoc 4, V-43): bao cao copy duoc chi ghi TEN FILE, khong
    # ghi full path (lo duong dan cua user).
    # MAJOR-5/B5: moi nhan theo ngon ngu giao dien (i18n "lrep_*", vi/en/fr;
    # lang la -> vi). Dong "  - ..." (canh bao / loi kiem chung) GUI dich tiep
    # qua warn_i18n.for_user. Ma ly do / loai trang la -> giu nguyen ma.
    from . import i18n

    lang = lang if lang in i18n.STRINGS else "vi"

    def L(key, **kw):
        return i18n.get(lang, key, **kw)

    def _code(prefix, code):
        k = f"{prefix}{code}"
        return L(k) if k in i18n.STRINGS[lang] else str(code)

    status = report.get("status", "ok")
    lines = [
        L("lrep_file", name=os.path.basename(report["src"])),
        L("lrep_pages", n=report["pages"]),
        L("lrep_status", s=_code("lrep_st_", status)),
        L("lrep_blocks", t=report["translated_blocks"], k=report["skipped_blocks"]),
    ]
    if report.get("pages_out_of_range"):
        # RANGE: trang ngoai khoang = theo lua chon cua user (khong phai loi).
        from . import page_range as _pr

        _oor = {int(p) - 1 for p in report["pages_out_of_range"]}
        _all = set(range(int(report.get("pages") or 0)))
        lines.append(L("range_report_line", name=os.path.basename(report["src"]),
                       r=_pr.display(_all - _oor), rest=_pr.display(_oor)))
    # FIXH-P (G3g G-3): doan offline theo che do (3) -> dong rieng (khong hua Google).
    _pob = int(report.get("mode3_offline_blocks") or 0)
    if int(report.get("offline_blocks") or 0) - _pob > 0:
        # FIXN (G3l M-2): file co CA khoi (3) -> PendingUpgrades ghi ca file "offline_only" (khong
        # tu nang cap) -> khong hua tu dich lai; noi ro: bam Dich lai.
        lines.append(L("lrep_offline_manual" if _pob else "lrep_offline", n=int(report["offline_blocks"]) - _pob))
    if _pob:
        lines.append(L("lrep_mode3_offline", n=_pob))
    # realfix G (P-F2/P-F3): noi ro doan can kiem tra / lech so (khong ma loi).
    if report.get("review_blocks"):
        lines.append(L("lrep_review", n=report["review_blocks"]))
    if report.get("num_fallback_blocks"):
        lines.append(L("lrep_num_fallback", n=report["num_fallback_blocks"]))
    if report.get("num_kept_blocks"):
        lines.append(L("lrep_num_kept", n=report["num_kept_blocks"]))
    reasons = report.get("failure_reasons") or {}
    if reasons:
        lines.append(L("lrep_reasons"))
        for k in sorted(reasons):
            lines.append("  - " + L("lrep_reason_line", label=_code("lrep_r_", k), n=reasons[k]))
    preserved = report.get("preserved_pages") or []
    if preserved:
        lines.append(L("lrep_preserved", list=", ".join(f"{p} ({_code('lrep_k_', k)})" for p, k in preserved)))
    # FIXP (DO NO HARM): trang giu nguyen ban goc vi ban dich se lam hong trang.
    _dnh = [d for d in (report.get("dnh_pages") or []) if isinstance(d, dict) and d.get("page")]
    if _dnh:
        from .warn_i18n import TEMPLATES as _WT

        def _why(d):
            return "; ".join(_WT.get("pt_dnh_why_" + w, {}).get(lang) or w for w in (d.get("why") or ()))

        lines.append(L("lrep_dnh", n=len(_dnh), list=", ".join(f"{d['page']} ({_why(d)})" for d in _dnh)))
    # FIXP (luat user 21:47/21:56): doan giu goc THEO KHOI - liet ke trang (so doan: ly do)
    _dnb = [d for d in (report.get("dnh_blocks") or []) if isinstance(d, dict) and d.get("page")]
    if _dnb:
        from .warn_i18n import TEMPLATES as _WT2

        def _why2(d):
            return "; ".join(_WT2.get("pt_dnh_why_" + w, {}).get(lang) or w for w in (d.get("why") or ()))

        lines.append(L("lrep_dnh_blocks", n=sum(int(d.get("blocks") or 0) for d in _dnb),
                       list=", ".join(f"{d['page']} ({d.get('blocks')}: {_why2(d)})" for d in _dnb)))
    scan = report.get("scan_pages") or []
    if scan:
        lines.append(
            L("lrep_scan", list=", ".join(L("lrep_scan_item", p=s["page"], b=s["blocks"], w=s["low_conf"]) for s in scan))
        )
        # 1.6.9.0 Lane A: trang OCR/Lens kem nhat + ly do, soát truoc
        try:
            from .core1690_a import ocr_review_text, rank_ocr_pages
            _rows = report.get("ocr_review_pages") or rank_ocr_pages(scan)
            _txt = ocr_review_text(_rows)
            if _txt:
                lines.append(_txt if lang == "vi" else
                             "Scanned/Lens pages to review first: "
                             + ", ".join(str(r["page"]) for r in _rows[:10]))
        except Exception:  # noqa: BLE001 - bao cao khong bao gio hong
            pass
    audit = report.get("audit")
    if audit:
        lines.append(L("lrep_audit", e=len(audit["errors"]), w=len(audit["warnings"])))
        for e in audit["errors"][:20]:  # FIXP: 12+ ma kiem chung -> khong cat mat ma moi
            # B-01: audit error chi co key code/page/detail (xem
            # output_audit.py) - doc e['message'] crash KeyError
            # ngay luc user can bao cao nhat.
            pg = L("lrep_audit_page", p=e.get("page")) if e.get("page") else L("lrep_audit_nopage")
            # vi: chi tiet ky thuat goc (bao cao ky thuat); en/fr: cau theo ma
            # (chi tiet cua output_audit la tieng Viet khong dau + co trich doan).
            ak = "lrep_ac_" + str(e.get("code", "")).replace("-", "_")
            det = e.get("detail", "") if lang == "vi" or ak not in i18n.STRINGS[lang] else L(ak)
            lines.append(f"  - [{e['code']}] {pg}: {det}")
    bil = report.get("bilingual")
    if bil and bil.get("path"):
        # Duong dan file song ngu GIU NGUYEN full path: user can mo
        # thang file tu bao cao (khac voi dong "File:" o tren chi ghi
        # ten file goc de khong lo duong dan).
        _bil_line = L("lrep_bil", style=bil.get("style", "side-by-side"), path=bil["path"])
        if bil.get("links_total") is not None:
            _bil_line += L("lrep_bil_links", k=bil.get("links_kept"), t=bil.get("links_total"))
        if bil.get("skipped"):
            _bil_line += L("lrep_bil_skipped")
        lines.append(_bil_line)
    elif bil and bil.get("error"):
        lines.append(L("lrep_bil_err", e=bil["error"]))
    _fs = report.get("font_size_stats") or {}
    if _fs.get("lines_half"):  # G-8: dong thong tin co chu (khong phai loi, khong tinh la canh bao)
        try:
            from .warn_i18n import for_user as _fu, wmsg as _wm

            lines.append(_fu(_wm("doc_font_shrink", mn=_fs["min_pt"], md=_fs["median_pt"], sm=_fs["src_median_pt"],
                                 n=_fs["lines_half"]), lang))
        except Exception:  # noqa: BLE001
            pass
    if report["warnings"]:
        lines.append(L("lrep_warn", n=len(report["warnings"])))
        lines += [f"  - {w}" for w in report["warnings"][:25]]
    else:
        lines.append(L("lrep_nowarn"))
    return "\n".join(lines)
