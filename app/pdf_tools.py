"""Doc PDF: trich text lop chu that + render trang scan thanh anh.

Dung PyMuPDF (fitz) neu co - nhanh, render dep, ho tro CJK.
Fallback pypdf neu khong co fitz (chi trich text, khong render).
"""

import os
import re

from .lazy_mod import available as _available
from .lazy_mod import lazy_module
from .lazy_mod import missing as _missing


# PERF (v1.6.7): PyMuPDF nap TRE (lan doc PDF dau) - khong con lam cham luc mo
# app (~0,4 s tren VM). "Khong co / import loi" kiem bang _missing(fitz),
# cung nghia voi ``fitz is None`` cu (-> pypdf).
def _load_fitz():
    try:
        import pymupdf as _fitz  # PyMuPDF (ten moi, khong canh bao deprecated)
    except ImportError:
        import fitz as _fitz  # PyMuPDF (ten cu, van dung duoc)
    return _fitz


fitz = lazy_module("pymupdf" if _available("pymupdf") else "fitz", _load_fitz)

try:
    from pypdf import PdfReader
except ImportError:
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        PdfReader = None


class PDFError(Exception):
    pass


# S3 (1.6.8.6): nho dem doc trang theo (file, co, gio sua, trang, ham) de
# viec chuan bi trang ke trong luc cho nhip Google (RequestPace.prepare)
# co tac dung that: trang ke vao xu ly lay tu nho dem, khong mo/quet lai.
# File doi (co/gio sua doi) -> khoa doi, khong bao gio phuc vu ban cu.
import threading as _threading

_PAGE_MEMO = {}
_PAGE_MEMO_LOCK = _threading.Lock()
_PAGE_MEMO_MAX = 64


def _memo_key(path, page_no, fn):
    try:
        st = os.stat(path)
        return (os.path.abspath(str(path)), st.st_size, st.st_mtime_ns,
                int(page_no), fn)
    except OSError:
        return None


def _memo_get(path, page_no, fn):
    key = _memo_key(path, page_no, fn)
    if key is None:
        return None, False
    with _PAGE_MEMO_LOCK:
        if key in _PAGE_MEMO:
            return _PAGE_MEMO[key], True
    return None, False


def _memo_put(path, page_no, fn, value):
    key = _memo_key(path, page_no, fn)
    if key is None:
        return value
    with _PAGE_MEMO_LOCK:
        if len(_PAGE_MEMO) >= _PAGE_MEMO_MAX:
            _PAGE_MEMO.clear()
        _PAGE_MEMO[key] = value
    return value


def prepare_page(path, page_no):
    """Chuan bi trang ke (CPU thuan, khong mang): trich text + do scan +
    chu an + trang trang vao nho dem. Goi trong luc cho nhip Google."""
    try:
        pdf_page_text(path, page_no)
        pdf_page_has_scan_image(path, page_no)
        pdf_page_visible_chars(path, page_no)
        pdf_page_is_blank(path, page_no)
        return True
    except Exception:  # noqa: BLE001
        return False


def pdf_info(path):
    if not _missing(fitz):
        doc = fitz.open(path)
        try:
            if doc.needs_pass:
                raise PDFError("PDF bi khoa bang mat khau - hay mo khoa truoc khi dich")
            # PDF ma hoa: doc.metadata la None -> .get() se crash.
            meta = doc.metadata or {}
            info = {
                "pages": len(doc),
                "title": meta.get("title") or os.path.basename(path),
                "author": meta.get("author") or "",
            }
            return info
        finally:
            doc.close()
    if PdfReader is not None:
        r = PdfReader(path)
        meta = r.metadata
        return {
            "pages": len(r.pages),
            "title": (meta.title if meta else None) or os.path.basename(path),
            "author": (meta.author if meta else "") or "",
        }
    raise PDFError("Can cai PyMuPDF: pip install PyMuPDF")


def pdf_page_count(path):
    return pdf_info(path)["pages"]


def pdf_page_text(path, page_no):
    """Trich text lop chu that cua 1 trang (0-based). Tra ve '' neu la trang scan."""
    if not _missing(fitz):
        doc = fitz.open(path)
        try:
            return doc[page_no].get_text("text")
        finally:
            doc.close()
    if PdfReader is not None:
        r = PdfReader(path)
        return r.pages[page_no].extract_text() or ""
    raise PDFError("Can cai PyMuPDF: pip install PyMuPDF")


def pdf_page_paragraphs(path, page_no):
    """FIXT (cong PC that 2026-11-30): text lop chu cua 1 trang, DOAN cach nhau
    bang dong trong ('\\n\\n') - moi khoi chu PyMuPDF (get_text('blocks')) = 1 doan.

    get_text('text') chi co '\\n' giua cac dong, khong co dong trong giua doan ->
    translate_text coi CA TRANG (3.5-5k ky tu) la 1 doan -> 1 request Google + kiem
    tra so/gia tri bao ve tat-ca-hoac-khong -> 1 gia tri lech la bo ca trang
    (3/5 trang Roitt that). Thu tu khoi = thu tu cua get_text('text') (cung thu tu
    tao), noi dung moi khoi giu nguyen dong (khong noi dong, khong doi chu).
    Tra '' khi khong co lop chu. Khong co PyMuPDF -> lui ve pdf_page_text."""
    if _missing(fitz):
        return pdf_page_text(path, page_no)
    doc = fitz.open(path)
    try:
        # FIXT + addendum A/B: CUNG chu voi ban xuat bo cuc (pdf_translate.extract_blocks:
        # noi dong, xu ly gach noi cuoi dong) -> moi doan 1 dong (gop lo Google
        # duoc, it request) va ban xuat sau lay lai ban dich tu bo nho dich (TM)
        # thay vi gui Google lan nua.
        try:
            from .pdf_translate import extract_blocks

            _tb = [str(b.get("text") or "").strip() for b in extract_blocks(doc[page_no])]
            _tb = [t for t in _tb if t]
        except Exception:  # noqa: BLE001
            _tb = None
        blocks = doc[page_no].get_text("blocks") if not _tb else []
    finally:
        doc.close()
    if _tb:
        return "\n\n".join(_tb)
    paras = []
    for b in blocks:
        if len(b) >= 7 and b[6] != 0:
            continue  # khoi anh
        t = str(b[4] or "")
        # dong trong BEN TRONG 1 khoi -> 1 dong xuong (khoi = 1 doan)
        t = re.sub(r"[ \t]*\n(?:[ \t]*\n)+", "\n", t).strip()
        if t:
            paras.append(t)
    return "\n\n".join(paras)


def pdf_page_is_scanned(path, page_no, min_chars=40):
    """Trang scan = co rat it (hoac khong co) text lop chu."""
    try:
        return len(pdf_page_text(path, page_no).strip()) < min_chars
    except Exception:
        return True


def pdf_page_scan_coverage(path, page_no):
    """Ty le dien tich trang bi anh phu (0.0-1.0). Trang scan that co
    anh phu gan kin trang; trang text chi co hinh minh hoa nho thi
    ty le thap. Dung chung voi decide_page_ocr() (app/ocr_engine.py)."""
    if not _missing(fitz):
        doc = fitz.open(path)
        try:
            page = doc[page_no]
            rect = page.rect
            page_area = max(rect.width * rect.height, 1.0)
            covered = 0.0
            for info in page.get_image_info(xrefs=True):
                bbox = info.get("bbox")
                if not bbox:
                    continue
                x0, y0, x1, y1 = bbox
                covered += max(x1 - x0, 0.0) * max(y1 - y0, 0.0)
            return min(covered / page_area, 1.0)
        finally:
            doc.close()
    return 0.0


def pdf_page_visible_chars(path, page_no):
    """PMT-8b (1.6.8): so ky tu chu NHIN THAY cua trang neu trang co chu an (lop OCR cu);
    None neu trang khong co chu an hoac khong doc duoc (giu hanh vi cu)."""
    if _missing(fitz):
        return None
    try:
        from .ocr_engine import page_text_visibility

        doc = fitz.open(path)
        try:
            tot, hid = page_text_visibility(doc[page_no])
        finally:
            doc.close()
    except Exception:  # noqa: BLE001
        return None
    return (tot - hid) if hid else None


def pdf_page_has_scan_image(path, page_no, min_coverage=0.5):
    """Trang co anh scan phu kin trang khong - de phan biet trang scan
    that voi trang text ngan (vd: trang chi co 1 cong thuc, hoac chi
    co hinh minh hoa nho). Nguong mac dinh: anh phu >= 50% trang."""
    try:
        return pdf_page_scan_coverage(path, page_no) >= min_coverage
    except Exception:
        return False


def pdf_page_is_blank(path, page_no):
    """Trang trang that su: khong co chu, khong co anh, khong co net ve
    (vd: trang trang mat sau chuong - rat hay gap trong sach in).

    Trang nhu vay khong co gi de doc hay dich: KHONG chay OCR (OCR se ra
    0 chu + canh bao 'do tin cay 0%' gia, lam ca file bi bao 'con phan
    chua dich' du da dich xong - loi CI run #27, v1.6.6) va tinh la da
    xong. Chi can co 1 anh hoac 1 net ve (chu ve bang duong cong) la
    KHONG coi la trang trang -> van OCR nhu cu, OCR hong van bao loi.
    Loi doc file -> False (an toan: cu xu ly nhu trang thuong)."""
    if _missing(fitz):
        return False
    try:
        doc = fitz.open(path)
    except Exception:
        return False
    try:
        page = doc[page_no]
        if page.get_text("text").strip():
            return False
        if page.get_images(full=False):
            return False
        if page.get_drawings():
            return False
        return True
    except Exception:
        return False
    finally:
        doc.close()


def pdf_render_page(path, page_no, dpi=300):
    """Render 1 trang thanh anh PIL (de OCR)."""
    if _missing(fitz):
        raise PDFError("Can cai PyMuPDF de render trang scan: pip install PyMuPDF")
    import io

    from PIL import Image

    doc = fitz.open(path)
    try:
        page = doc[page_no]
        pix = page.get_pixmap(dpi=dpi)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    finally:
        doc.close()




# S3: boc nho dem quanh 4 ham doc trang (giu nguyen chu ky/ket qua).
def _memoized(_fn, _name):
    def _wrap(path, page_no, *a, **kw):
        if a or kw:
            return _fn(path, page_no, *a, **kw)
        _v, _hit = _memo_get(path, page_no, _name)
        if _hit:
            return _v
        return _memo_put(path, page_no, _name, _fn(path, page_no))
    _wrap.__name__ = _name
    return _wrap


pdf_page_text = _memoized(pdf_page_text, "text")
pdf_page_visible_chars = _memoized(pdf_page_visible_chars, "visible")
pdf_page_has_scan_image = _memoized(pdf_page_has_scan_image, "scan")
pdf_page_is_blank = _memoized(pdf_page_is_blank, "blank")
