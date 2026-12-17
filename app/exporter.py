"""Xuat ban dich: PDF song ngu, DOCX, EPUB, TXT - 100% mien phi.

PDF song ngu:
  - Chu Latin / Tieng Viet: ReportLab + font Arial/Times cua Windows
    (ghi dau tieng Viet day du, leading rong de dau chong khong bi cat).
  - Tieng Trung/Nhat/Han: PyMuPDF voi font CJK tich hop san
    (china-s / china-t / japan / korea) - khong can cai them font.
  - Chu Arabic / An Do: dung font Arial neu tim thay (Arial co du glyph).
"""

import contextlib
import hashlib
import os
import re
import tempfile
import zipfile
from xml.sax.saxutils import escape as xml_escape

from . import config

# Ky tu dieu khien XML cam (\x00-\x08, \x0B, \x0C, \x0E-\x1F, \x7F):
# text OCR rat hay lan chung; de lai la file EPUB hong (XML khong
# well-formed, khong mo duoc).
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_xml_text(text):
    """Loai ky tu dieu khien khoi text truoc khi ghi XML."""
    return _CONTROL_RE.sub("", text or "")


# ------------------------------------------------------------------ tim font
WIN_FONTS = r"C:\Windows\Fonts"


def find_font_file(names):
    cands = []
    for name in names:
        cands.append(os.path.join(WIN_FONTS, name))
        cands.append(os.path.join(os.path.expanduser("~"), ".fonts", name))
        cands.append(os.path.join(config.BASE_DIR, "fonts", name))
        # Thu muc font chuan tren Linux (DejaVu/Liberation co san o day).
        # Truoc day khong tim o day nen tren Linux ARIAL="" va PDF song
        # ngu tieng Viet roi ve Helvetica (WinAnsi) -> mat dau tieng Viet.
        cands.append(os.path.join("/usr/share/fonts/truetype/dejavu", name))
        cands.append(os.path.join("/usr/share/fonts/truetype/liberation", name))
        cands.append(os.path.join("/usr/share/fonts/truetype/noto", name))
    for p in cands:
        if os.path.isfile(p):
            return p
    return ""


ARIAL = find_font_file(["arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
ARIAL_BD = find_font_file(
    ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
)
# Bien the nghieng (A-25): Arial Italic tren Windows; tren Linux
# DejaVu KHONG co Oblique cho Sans thuong (chi co Mono-Oblique) nen
# dung LiberationSans-Italic (tuong duong metric Arial Italic).
ARIAL_I = find_font_file(["ariali.ttf", "Arial Italic.ttf", "LiberationSans-Italic.ttf"])
ARIAL_BI = find_font_file(["arialbi.ttf", "Arial Bold Italic.ttf", "LiberationSans-BoldItalic.ttf"])
TIMES = find_font_file(["times.ttf", "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf"])

# Font Windows (Arial/Times/Courier New) cho nhieu ma Unicode dung chung
# 1 glyph (dau cach/NBSP, "-"/soft hyphen...) -> PDF xuat trich xuat/copy
# SAI (moi dau cach thanh NBSP, "ICD-10" thanh "ICD\u00ad10"; loi that
# CI run #42 tren Windows). Nhung ban sao da tach glyph - xem fontfix.py.
from .fontfix import clean_font_path as _clean_font_path  # noqa: E402

ARIAL_SRC = ARIAL
ARIAL = _clean_font_path(ARIAL)
ARIAL_BD = _clean_font_path(ARIAL_BD)
ARIAL_I = _clean_font_path(ARIAL_I)
ARIAL_BI = _clean_font_path(ARIAL_BI)
TIMES = _clean_font_path(TIMES)


def script_of_lang(code):
    info = config.LANGS.get(code)
    return info["script"] if info else "latin"


_CJK_RE = re.compile(r"[\u2e80-\u9fff\u3040-\u30ff\uac00-\ud7af\uf900-\ufaff]")
_VI_RE = re.compile(r"[\u0110\u0111\u1ea0-\u1eff]")
_ARABIC_RE = re.compile(
    r"[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]"
)
_THAI_RE = re.compile(r"[\u0e00-\u0e7f]")
# FIXP: chu ngoai tam font Latin cua ReportLab (Han/Kana/Hangul, A Rap/Do Thai, An, Thai)
_EXOTIC_RE = re.compile(
    r"[\u2e80-\u9fff\u3040-\u30ff\uac00-\ud7af\uf900-\ufaff\u0590-\u08ff\ufb50-\ufdff\ufe70-\ufeff"
    r"\u0900-\u0dff\u0e00-\u0e7f]"
)
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?…。！？])\s+")


def _script_of_text(text, fallback="latin"):
    """He chu cua DOAN TEXT that (de cat dong dung cach), khong theo
    dst_lang: vd: ban goc tieng Trung phai cat theo ky tu du dich
    sang tieng Viet (latin)."""
    t = text or ""
    if _CJK_RE.search(t):
        return "cjk"
    if _ARABIC_RE.search(t):
        return "arabic"
    if _THAI_RE.search(t):
        return "thai"
    return fallback


def _split_long_text(text, max_chars):
    """Chia 1 doan rat dai thanh cac manh nho: tach theo cau truoc,
    cau nao van dai qua thi tach theo tu."""
    parts, cur = [], ""
    for sent in _SENT_SPLIT_RE.split(text):
        if cur and len(cur) + 1 + len(sent) > max_chars:
            parts.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}" if cur else sent
    if cur:
        parts.append(cur)
    out = []
    for part in parts:
        if len(part) <= max_chars:
            out.append(part)
            continue
        cur = ""
        for w in part.split(" "):
            if cur and len(cur) + 1 + len(w) > max_chars:
                out.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}" if cur else w
        if cur:
            out.append(cur)
    return out


def _split_text_chunks(text, max_chars=1200):
    """Chia text thanh cac doan nho (moi doan <= max_chars) de xuat
    PDF song ngu khong bi tran trang. Uu tien tach theo doan van."""
    if not (text or "").strip():
        return [""]
    chunks, cur = [], ""
    for para in text.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        pieces = [para] if len(para) <= max_chars else _split_long_text(para, max_chars)
        for piece in pieces:
            if cur and len(cur) + 2 + len(piece) > max_chars:
                chunks.append(cur)
                cur = piece
            else:
                cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return chunks or [""]


def _fitz_font_for(text, dst_lang):
    """Chon font PyMuPDF theo NOI DUNG that cua doan text, khong theo
    dst_lang (loi that gap v1.5.0): font CJK (china-s/japan/korea) va
    Helvetica (WinAnsi) deu KHONG co dau tieng Viet (ồ, ế, ữ...) nen
    dich Viet->Trung thi cot goc mat dau, dich Anh->Trung ma ban dich
    co chu Viet thi cot dich mat dau ("phổ biến" -> "ph bin").
    Doan nao co chu CJK thi dung font CJK; doan co chu Viet/A Rap thi
    dung Arial/DejaVu (co du glyph); con lai giu nhu cu.
    Tra ve (fontname, fontfile)."""
    text = text or ""
    if _CJK_RE.search(text):
        name = {"zh-TW": "china-t", "ja": "japan", "ko": "korea"}.get(dst_lang, "china-s")
        return name, None
    if _ARABIC_RE.search(text) or _VI_RE.search(text):
        if ARIAL:
            return "F-latin-ext", ARIAL
        return "helv", None
    if script_of_lang(dst_lang) == "cjk":
        name = {"zh-TW": "china-t", "ja": "japan", "ko": "korea"}.get(dst_lang, "china-s")
        return name, None
    return "helv", None


# ------------------------------------------------------------------ ghi an toan
def _fsync_file(path):
    """fsync file vua ghi xuong dia. PHAI mo bang quyen GHI: tren Windows
    os.fsync() = _commit() tu choi fd chi-doc (EBADF) - loi that CI run
    #42: moi lan xuat PDF song ngu/DOCX/EPUB/TXT tren Windows deu vo
    "[Errno 9] Bad file descriptor" o buoc nay (Linux chap nhan fd chi-doc
    nen test Linux khong bao gio thay)."""
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _replace_with_retry(tmp, path, retries=8):
    """os.replace co thu lai: tren Windows file dich dang mo o chuong trinh
    khac (trinh doc PDF, Word) hoac bi antivirus quet tam thoi thi
    os.replace bao PermissionError. Thu lai voi backoff (tong ~6 s); van
    that bai thi bao loi RO RANG (file cu van nguyen, khong ghi de lung
    chung)."""
    import time

    delay = 0.05
    for attempt in range(retries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as e:
            if attempt == retries - 1:
                raise PermissionError(
                    e.errno,
                    f"Không ghi được file '{os.path.basename(path)}' - file đang mở trong "
                    "chương trình khác (trình đọc PDF/Word) hoặc thư mục không cho ghi. "
                    "Hãy đóng file đó rồi xuất lại; file cũ vẫn nguyên vẹn.",
                    path,
                ) from e
            time.sleep(delay)
            delay = min(delay * 2, 2.0)


def _check_tmp_output(tmp, path):
    """FIXK-P (G3j F13): file tam phai ton tai, la file THUONG, > 0 byte va (PDF / DOCX /
    EPUB) mo duoc - TRUOC khi os.replace thay file dich. Khong dat -> raise
    OutputDestError (cau vi/en/fr): file dich CU giu nguyen, file tam bi xoa (o
    _atomic_write_dest)."""
    import stat as _stat

    from . import outdest

    why = None
    try:
        st = os.stat(tmp)
        if not _stat.S_ISREG(st.st_mode):
            why = "not-regular"
        elif st.st_size <= 0:
            why = "empty"
    except OSError:
        why = "missing"
    ext = os.path.splitext(str(path))[1].lower()
    if why is None and ext == ".pdf":
        try:
            import fitz

            d = fitz.open(tmp, filetype="pdf")
            try:
                if len(d) < 1:
                    why = "pdf-no-pages"
            finally:
                d.close()
        except Exception:  # noqa: BLE001
            why = "pdf-unreadable"
    elif why is None and ext in (".docx", ".epub"):
        try:
            with zipfile.ZipFile(tmp) as z:
                names = set(z.namelist())
                if z.testzip() is not None:
                    why = "zip-crc"
                elif ext == ".docx" and "word/document.xml" not in names:
                    why = "docx-no-body"
                elif ext == ".epub" and "mimetype" not in names:
                    why = "epub-no-mimetype"
        except (OSError, zipfile.BadZipFile, ValueError, RuntimeError):
            why = "zip-unreadable"
    if why:
        try:
            from .error_codes import log_event

            log_event("ERROR", "E-OUT-05", "export-temp-invalid", {"why": why, "name": os.path.basename(str(path))})
        except Exception:  # noqa: BLE001
            pass
        err = outdest.OutputDestError(outdest._msg("export_temp_invalid", path))
        err.reason = why
        raise err


@contextlib.contextmanager
def _atomic_write_dest(path):
    """Ghi file dich theo kieu AN TOAN: viet file tam cung thu muc roi
    fsync + os.replace() - xuat loi giua chung (o day, crash, mat dien)
    thi file dich CU van nguyen ven, khong bao gio de lai file dich dut
    doan. Loi that gap (R3-B): export_epub ghi thang vao file dich,
    zip loi giua chung de lai file cu chi con 22 byte (mat sach file
    dich tot truoc do)."""
    from . import outdest

    # FIXJ-P2: dich la thiet bi (/dev/full, NUL, CON, COM1...), thu muc, pipe ->
    # chan TRUOC khi ghi (truoc day os.replace thay thiet bi bang file + bao xong).
    outdest.check_dest(path)
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".sachdich-export-", suffix=".tmp", dir=folder)
    os.close(fd)
    try:
        yield tmp
        _fsync_file(tmp)
        _check_tmp_output(tmp, path)  # FIXK-P (G3j F13): kiem file tam TRUOC khi thay file dich
        _replace_with_retry(tmp, path)
        outdest.verify_written(path)  # FIXJ-P2: file thuong, > 0 byte - khong bao xong gia
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _verify_pdf_file(path, min_pages=1):
    """Kiem chung file PDF vua ghi that: ton tai, > 0 byte, mo duoc
    bang PyMuPDF va du so trang. Bat buoc vi ``fitz.Document.save()``
    NUOT loi ghi o buoc dong file: tai lieu nho hon bo dem stdio ghi
    ra o day (/dev/full, hoac o dia vua het cho) thi save() van tra ve
    binh thuong, de lai file 0 byte ma ham xuat bao "thanh cong" (do
    duoc R3-B: save() len /dev/full tra OK ca tai lieu nho lan lon).
    Loi o day raise OSError de GUI bao loi thay vi bao da xuat xong."""
    try:
        size = os.path.getsize(path)
    except OSError as e:
        raise OSError(f"Khong kiem tra duoc file PDF vua ghi {path}: {e}") from e
    if size == 0:
        raise OSError(f"File PDF ghi ra 0 byte (o dia day?): {path}")
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    try:
        doc = fitz.open(path)
    except Exception as e:
        raise OSError(f"File PDF vua ghi khong mo duoc ({path}): {e}") from e
    try:
        if len(doc) < min_pages:
            raise OSError(f"File PDF vua ghi chi co {len(doc)} trang (can >= {min_pages}): {path}")
    finally:
        doc.close()


# MEM (G10): font viet ban dich (Arial/Times/DejaVu...) duoc PyMuPDF nhung
# NGUYEN FILE font vao PDF (do that: real_book 2 trang 50 KB -> 837 KB, font
# chiem 88%). Subset = chi giu glyph da dung. An toan theo thiet ke: lam tren
# BAN SAO (file vua luu nguyen ven), kiem chung tung trang (pixel render +
# get_text giong het) roi moi thay; sai/loi -> giu file font day du (chi to
# hon, khong sai) + ghi log. Khong bao gio lam hong file dich.
SUBSET_VERIFY_DPI = 48


def _pdf_font_bytes(doc):
    """Tong byte font nhung (FontFile/2/3) va so font CHUA subset."""
    total = full = 0
    for x in range(1, doc.xref_length()):
        try:
            for key in ("FontFile", "FontFile2", "FontFile3"):
                t, v = doc.xref_get_key(x, key)
                if t == "xref":
                    total += len(doc.xref_stream_raw(int(v.split()[0])) or b"")
                    t2, name = doc.xref_get_key(x, "FontName")
                    if not re.match(r"^/[A-Z]{6}\+", name or ""):
                        full += 1
                    break
        except Exception:  # noqa: BLE001
            continue
    return total, full


def subset_fonts_file(path, report=None, save_opts=None, verify_dpi=SUBSET_VERIFY_DPI, verify_pages=None):
    """MEM (G10): subset font nhung trong PDF ``path`` (thay tai cho, nguyen
    tu). Tra ve dict ket qua; khong bao gio raise. ``report`` (neu co) nhan
    khoa ``font_subset``. save_opts: tuy chon save (mac dinh garbage=3 +
    deflate; sach day dung light_save_options cua nguoi goi)."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    import time as _time

    res = {"status": "skipped", "size_before": 0, "size_after": 0}
    tmp = None
    t0 = _time.time()
    try:
        res["size_before"] = res["size_after"] = os.path.getsize(path)
        doc = fitz.open(path)
        try:
            fb, full = _pdf_font_bytes(doc)
            res["font_before"] = fb
            if not full:
                res["status"] = "khong_can"  # khong co font day du -> khong lam
                return res
            doc.subset_fonts(fallback=False)
            fd, tmp = tempfile.mkstemp(
                prefix=".sachdich-subset-",
                suffix=".tmp",
                dir=os.path.dirname(os.path.abspath(path)),
            )
            os.close(fd)
            opts = dict(save_opts or {"garbage": 3, "deflate": True})
            opts["garbage"] = max(1, int(opts.get("garbage", 1)))  # bo stream font cu
            doc.save(tmp, **opts)
        finally:
            doc.close()
        a, b = fitz.open(path), fitz.open(tmp)
        try:
            if len(a) != len(b):
                raise ValueError(f"so trang khac {len(a)} != {len(b)}")
            # A2 (1.6.8.4): verify_pages = chi kiem cac trang nay (dich theo
            # khoang: trang da dich + vai trang mau ngoai khoang) thay vi
            # render ca cuon 2 lan. None = kiem moi trang nhu cu.
            _vp = list(range(len(a))) if verify_pages is None else [i for i in verify_pages if 0 <= i < len(a)]
            # S7 (1.6.8.6): kiem chu MOI trang can kiem (re, bat mat chu);
            # kiem pixel chi mau toi da 16 trang rai deu (render 2 lan ca
            # cuon 578 trang la phan dat nhat ma subset loi glyph thi loi
            # o moi trang dung font do, mau rai deu bat duoc). Gioi han
            # noi ro: trang ngoai mau chi duoc kiem chu, khong kiem pixel.
            _pix = _vp if len(_vp) <= 16 else [
                _vp[round(i * (len(_vp) - 1) / 15)] for i in range(16)]
            _pix_set = set(_pix)
            for i in _vp:
                if a[i].get_text("text") != b[i].get_text("text"):
                    raise ValueError(f"trang {i + 1}: chu trich xuat khac")
                if i in _pix_set and (
                    a[i].get_pixmap(dpi=verify_dpi).samples
                    != b[i].get_pixmap(dpi=verify_dpi).samples
                ):
                    raise ValueError(f"trang {i + 1}: hinh hien thi khac")
            res["font_after"] = _pdf_font_bytes(b)[0]
            res["verified_pages"] = len(_vp)
            res["pixel_verified_pages"] = len(_pix_set)
        finally:
            a.close()
            b.close()
        new_size = os.path.getsize(tmp)
        if new_size >= res["size_before"]:
            res["status"] = "khong_nho_hon"
            return res
        _fsync_file(tmp)
        _replace_with_retry(tmp, path)
        tmp = None
        res["size_after"] = new_size
        res["status"] = "ok"
    except Exception as e:  # noqa: BLE001 - fail soft: file font day du van dung
        res["status"] = "loi"
        res["error"] = f"{type(e).__name__}: {e}"[:300]
        try:
            import logging

            logging.getLogger(__name__).warning("subset font that bai, giu font day du: %s", e)
        except Exception:  # noqa: BLE001
            pass
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        res["seconds"] = round(_time.time() - t0, 3)
        if report is not None:
            try:
                report["font_subset"] = res
            except Exception:  # noqa: BLE001
                pass
    return res


# ------------------------------------------------------------------ TXT
def _script_view(pages):
    try:
        from .script_text import export_view

        return export_view(pages)
    except Exception:  # noqa: BLE001 - chi la thong tin them; loi -> xuat nhu 1.6.7
        return pages


def export_txt(path, title, pages):
    pages = _script_view(pages)  # 1.6.8 C5/N10: 10⁹ khong thanh "109" o ban chu thuong
    with _atomic_write_dest(path) as tmp:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(title + "\n" + "=" * len(title) + "\n\n")
            for p in pages:
                f.write(f"--- Trang {p['page_no'] + 1} ---\n\n")
                f.write((p.get("trans") or "") + "\n\n")
    return path


# ------------------------------------------------------------------ DOCX
def export_docx(path, title, pages, dst_lang="vi", src_lang="en"):
    pages = _script_view(pages)  # 1.6.8 C5/N10: 10⁹ khong thanh "109" o ban chu thuong
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    def _set_font(run, name, east_asia=None):
        run.font.name = name
        rPr = run._element.get_or_add_rPr()
        rFonts = rPr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = OxmlElement("w:rFonts")
            rPr.append(rFonts)
        rFonts.set(qn("w:eastAsia"), east_asia or name)
        rFonts.set(qn("w:ascii"), name)
        rFonts.set(qn("w:hAnsi"), name)

    doc = Document()
    style = doc.styles["Normal"]
    style.font.size = Pt(12)
    h = doc.add_heading(title, level=1)
    for run in h.runs:
        _set_font(run, "Arial")
    dst_script = script_of_lang(dst_lang)
    font = "Arial"
    ea_font = {"cjk": "MS Mincho", "arabic": "Arial", "indic": "Mangal"}.get(dst_script, "Arial")
    for p in pages:
        doc.add_heading(f"Trang {p['page_no'] + 1}", level=2)
        orig = (p.get("orig") or "").strip()
        trans = (p.get("trans") or "").strip()
        if orig:
            par = doc.add_paragraph()
            run = par.add_run(orig)
            run.italic = True
            run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
            _set_font(run, font, ea_font)
        if trans:
            par = doc.add_paragraph()
            run = par.add_run(trans)
            _set_font(run, font, ea_font)
    with _atomic_write_dest(path) as tmp:
        doc.save(tmp)
    return path


# ------------------------------------------------------------------ EPUB
# Nhan muc luc / tieu de trang EPUB theo NGON NGU DICH (truoc day ghi cung
# "Chuong N" khong dau du dich sang tieng nao). Ngon ngu chua co -> tieng Anh.
# Ten chuong that (lay tu muc luc sach) de v1.6.8.
_EPUB_LABELS = {
    "vi": ("Chương {n}", "Trang {n}"),
    "en": ("Chapter {n}", "Page {n}"),
    "fr": ("Chapitre {n}", "Page {n}"),
    "de": ("Kapitel {n}", "Seite {n}"),
    "es": ("Capítulo {n}", "Página {n}"),
    "it": ("Capitolo {n}", "Pagina {n}"),
    "pt": ("Capítulo {n}", "Página {n}"),
    "ru": ("Глава {n}", "Страница {n}"),
    "ja": ("第{n}章", "{n}ページ"),
    "zh": ("第{n}章", "第{n}页"),
    "zh-tw": ("第{n}章", "第{n}頁"),
    "ko": ("{n}장", "{n}페이지"),
    "th": ("บทที่ {n}", "หน้า {n}"),
}


def _epub_labels(dst_lang):
    code = str(dst_lang or "").strip().lower().replace("_", "-")
    if code in _EPUB_LABELS:
        return _EPUB_LABELS[code]
    if code in ("zh-hant", "zh-hk"):
        return _EPUB_LABELS["zh-tw"]
    return _EPUB_LABELS.get(code.split("-", 1)[0], _EPUB_LABELS["en"])


def export_epub(path, title, pages, dst_lang="vi", author="SachDich Pro"):
    pages = _script_view(pages)  # 1.6.8 C5/N10: 10⁹ khong thanh "109" o ban chu thuong
    if not pages:
        raise ValueError("Khong co trang nao de xuat EPUB")
    title = clean_xml_text(title)
    author = clean_xml_text(author)
    files = {}
    files["mimetype"] = "application/epub+zip"
    files["META-INF/container.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    css = (
        "body{font-family:serif;line-height:1.6;margin:5%}"
        "h1{text-align:center}h2{color:#444}.orig{color:#666;font-style:italic}"
    )
    files["OEBPS/styles.css"] = css
    # Gom 10 trang sach thanh 1 chuong EPUB
    chapter_lbl, page_lbl = _epub_labels(dst_lang)
    chapters = []
    for i in range(0, len(pages), 10):
        chunk = pages[i : i + 10]
        body = [f"<h1>{xml_escape(title)}</h1>" if i == 0 else ""]
        for p in chunk:
            body.append(f"<h2>{xml_escape(page_lbl.format(n=p['page_no'] + 1))}</h2>")
            orig = xml_escape(clean_xml_text(p.get("orig") or "")).replace("\n", "<br/>")
            trans = xml_escape(clean_xml_text(p.get("trans") or "")).replace("\n", "<br/>")
            if orig:
                body.append(f'<p class="orig">{orig}</p>')
            if trans:
                body.append(f"<p>{trans}</p>")
        name = f"OEBPS/chapter-{len(chapters) + 1:03d}.xhtml"
        files[name] = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml"><head>'
            f"<title>{xml_escape(title)}</title>"
            '<link rel="stylesheet" type="text/css" href="styles.css"/></head>'
            "<body>" + "\n".join(body) + "</body></html>"
        )
        chapters.append(name)
    manifest = "".join(
        f'<item id="ch{n + 1}" href="{c.split("/", 1)[1]}" media-type="application/xhtml+xml"/>'
        for n, c in enumerate(chapters)
    )
    spine = "".join(f'<itemref idref="ch{n + 1}"/>' for n in range(len(chapters)))
    # hash() cua Python thay doi moi tien trinh (randomized) - cung
    # 1 cuon sach xuat 2 lan se co identifier khac nhau (sai chuan
    # EPUB). Dung sha256 on dinh. Cung ma nay dung cho ca OPF lan NCX
    # (truoc day NCX ghi cung "sachdich" - sai chuan).
    book_id = "sachdich-" + hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
    files["OEBPS/content.opf"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bookid" version="2.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{xml_escape(title)}</dc:title>"
        f"<dc:creator>{xml_escape(author)}</dc:creator>"
        # Ngon ngu cua BAN DICH (truoc day ghi cung "vi" du dich sang
        # tieng nao - may doc EPUB sap xep/tim kiem sai).
        f"<dc:language>{xml_escape(dst_lang)}</dc:language>"
        f'<dc:identifier id="bookid">{book_id}</dc:identifier>'
        "</metadata><manifest>"
        '<item id="css" href="styles.css" media-type="text/css"/>'
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
        f'{manifest}</manifest><spine toc="ncx">{spine}</spine></package>'
    )
    nav = "".join(
        f'<navPoint id="np{n + 1}" playOrder="{n + 1}"><navLabel><text>{xml_escape(chapter_lbl.format(n=n + 1))}</text></navLabel>'
        f'<content src="{c.split("/", 1)[1]}"/></navPoint>'
        for n, c in enumerate(chapters)
    )
    files["OEBPS/toc.ncx"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{book_id}"/></head>'
        f"<docTitle><text>{xml_escape(title)}</text></docTitle>"
        f"<navMap>{nav}</navMap></ncx>"
    )
    with _atomic_write_dest(path) as tmp:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", files["mimetype"], compress_type=zipfile.ZIP_STORED)
            for name in sorted(files):
                if name == "mimetype":
                    continue
                z.writestr(name, files[name])
    return path


# ------------------------------------------------------------------ PDF song ngu
def _register_reportlab_fonts():
    """Dang ky Arial (co dau TV) neu co; tra ve (ten_font, ten_font_dam, canh_bao)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    warn = ""
    try:
        if ARIAL:
            pdfmetrics.registerFont(TTFont("SachFont", ARIAL))
            if ARIAL_BD:
                pdfmetrics.registerFont(TTFont("SachFont-B", ARIAL_BD))
            else:
                pdfmetrics.registerFont(TTFont("SachFont-B", ARIAL))
            return "SachFont", "SachFont-B", ""
        if TIMES:
            pdfmetrics.registerFont(TTFont("SachFont", TIMES))
            return "SachFont", "SachFont", ""
    except Exception as e:  # noqa
        # v1.6.6 (Buoc 4, g): warning cho user KHONG nhung raw exception.
        warn = "Không đăng ký được font Windows; dùng Helvetica."
    return (
        "Helvetica",
        "Helvetica-Bold",
        warn or "Khong tim thay font Arial/Times - tieng Viet co the mat dau.",
    )


def export_bilingual_pdf_reportlab(path, title, pages):
    """PDF song ngu 2 cot (goc | dich) cho chu Latin / Tieng Viet."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    font, font_b, warn = _register_reportlab_fonts()
    st_title = ParagraphStyle(
        "Title2", fontName=font_b, fontSize=16, leading=22, alignment=TA_CENTER, spaceAfter=6 * mm
    )
    st_h = ParagraphStyle(
        "H", fontName=font_b, fontSize=11, leading=16, spaceBefore=4 * mm, spaceAfter=2 * mm
    )
    st_o = ParagraphStyle(
        "Orig", fontName=font, fontSize=9.5, leading=15, textColor=colors.HexColor("#555555")
    )
    st_t = ParagraphStyle("Trans", fontName=font, fontSize=10.5, leading=16)
    story = [Paragraph(title, st_title)]
    if warn:
        story.append(Paragraph(f"<i>{warn}</i>", st_o))
    for p in pages:
        story.append(Paragraph(f"Trang {p['page_no'] + 1}", st_h))
        # realfix G (P-F2): trang co doan "cần kiểm tra" (ky hieu y khoa lech
        # ban goc) -> 1 dong NEN VANG ngay duoi tieu de trang.
        try:
            _nrv = int(p.get("needs_review") or 0)
        except (TypeError, ValueError):
            _nrv = 0
        if _nrv > 0:
            from . import i18n as _i18n

            st_rv = ParagraphStyle("Review", parent=st_t, backColor=colors.HexColor("#FFEC78"), borderPadding=3)
            story.append(Paragraph(xml_escape("⚑ " + _i18n.get("vi", "warn_symbol_review", n=_nrv)), st_rv))
            story.append(Spacer(1, 2 * mm))
        # Escape truoc khi dua vao Paragraph: text co "<b c" hay "<br"
        # chua dong se lam ReportLab crash ca file (paraparser error).
        # Luu y thu tu: escape truoc, thay \n bang <br/> sau.
        # Chia trang dai thanh nhieu dong bang (loi that: 1 trang dai
        # hon 1 trang A4 lam ca file loi LayoutError "Flowable too
        # large", khong xuat duoc gi ca). Bang nhieu dong thi Platypus
        # tu cat sang trang sau; moi dong <= 1200 ky tu nen vua 1 trang.
        o_chunks = _split_text_chunks(p.get("orig") or "")
        t_chunks = _split_text_chunks(p.get("trans") or "")
        rows = []
        for i in range(max(len(o_chunks), len(t_chunks))):
            o = o_chunks[i] if i < len(o_chunks) else ""
            t = t_chunks[i] if i < len(t_chunks) else ""
            orig = xml_escape(o).replace("\n", "<br/>") or "(trong)"
            trans = xml_escape(t).replace("\n", "<br/>") or "(chua dich)"
            rows.append([Paragraph(orig, st_o), Paragraph(trans, st_t)])
        t = Table(rows, colWidths=[82 * mm, 82 * mm])
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("LINEBEFORE", (1, 0), (1, -1), 0.5, colors.HexColor("#CCCCCC")),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 3 * mm))
    with _atomic_write_dest(path) as tmp:
        doc = SimpleDocTemplate(
            tmp,
            pagesize=A4,
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=14 * mm,
            bottomMargin=14 * mm,
            title=title,
            author="SachDich Pro",
        )
        doc.build(story)
    return path, warn


def _winansi_ok(c):
    """FIXP: ky tu ghi duoc bang font chuan PDF (WinAnsi ~ cp1252) khong."""
    try:
        c.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def export_bilingual_pdf_fitz(path, title, pages, dst_lang="vi", src_lang="en"):
    """PDF song ngu cho CJK/Arabic/Indic bang PyMuPDF (font CJK tich hop).

    Viet theo DONG, het trang thi sang trang moi (loi that: insert_textbox
    viet KHONG het thi KHONG viet gi ca - doan dich dai 12000 ky tu chi
    con 38 ky tu tren trang, mat ngam khong canh bao)."""
    try:
        import pymupdf as fitz  # ten moi, khong canh bao deprecated
    except ImportError:
        import fitz  # ten cu, van dung duoc

    # Import cham de tranh vong tron: pdf_translate import exporter.
    from .pdf_translate import _missing_glyph_chars, wrap_text
    from .rtl import reshape_for_display

    doc = fitz.open()
    W, H = fitz.paper_size("a4")
    margin = 40
    warn = ""
    state = {"page": None, "y": margin, "missing": 0}

    def _font_for(text, lang):
        # FIXP (do that): font goc chon theo noi dung co the THIEU glyph - Helvetica
        # (WinAnsi) bien "5 μg/kg" thanh "5 ·g/kg", "β ≤ 3" thanh "· · 3" (SAI LIEU
        # LANG LE o cot ban goc/ban dich khong co chu Viet/CJK). Thu lan luot font goc
        # -> Arial/DejaVu -> font CJK, lay font THIEU IT NHAT (thuong la 0); van thieu
        # -> dem de bao user (khong lang le).
        name0, ffile0 = _fitz_font_for(text, lang)
        cj = {"zh-TW": "china-t", "ja": "japan", "ko": "korea"}.get(lang, "china-s")
        cands = [(name0, ffile0)]
        if ARIAL and ffile0 != ARIAL:
            cands.append(("F-latin-ext", ARIAL))
        if name0 != cj:
            cands.append((cj, None))
        probe = re.sub(r"\s", "", text or "")
        best = None
        for name, ffile in cands:
            try:
                font = fitz.Font(fontfile=ffile) if ffile else fitz.Font(fontname=name)
            except Exception:  # noqa: BLE001
                continue
            if ffile is None and name in ("helv", "hebo", "heit", "hebi", "tiro", "cour"):
                # font chuan PDF (base-14) ghi theo bang ma WinAnsi: ky tu NGOAI bang
                # (μ, β, ≤...) thanh '·' du Font() bao co glyph -> dem theo bang ma
                miss = sum(1 for c in set(probe) if not _winansi_ok(c))
            else:
                miss = len(_missing_glyph_chars(font, probe)) if probe else 0
            if best is None or miss < best[3]:
                best = (font, name, ffile, miss)
            if not miss:
                break
        if best is None:
            return fitz.Font(fontname="helv"), "helv", None
        if best[3]:
            state["missing"] += 1
        return best[0], best[1], best[2]

    def _new_page():
        state["page"] = doc.new_page(width=W, height=H)
        state["y"] = margin

    def _write_lines(lines, fontsize, fontname, fontfile, font, align_right=False):
        lh = fontsize * 1.25
        for ln in lines:
            if state["y"] + lh > H - margin:
                _new_page()
            if not ln:
                state["y"] += lh
                continue
            x = W - margin - font.text_length(ln, fontsize) if align_right else margin
            state["page"].insert_text(
                (x, state["y"] + fontsize),
                ln,
                fontsize=fontsize,
                fontname=fontname,
                fontfile=fontfile,
            )
            state["y"] += lh

    def _write_block(label, text, fontsize, lang):
        """Viet 1 khoi (nhan + noi dung) co phan trang.
        Text RTL duoc reshape + can phai TRUOC khi do rong."""
        text = text or ""
        rtl_block = bool(_ARABIC_RE.search(text))
        if rtl_block:
            text = reshape_for_display(text, "ar")
        font, name, ffile = _font_for(text, lang)
        if state["y"] + fontsize * 1.25 > H - margin:
            _new_page()
        state["page"].insert_text(
            (margin, state["y"] + fontsize), label, fontsize=fontsize, fontname="hebo"
        )
        state["y"] += fontsize * 1.25
        lines = wrap_text(font, text, W - 2 * margin, fontsize, _script_of_text(text))
        _write_lines(lines, fontsize, name, ffile, font, align_right=rtl_block)

    for p in pages:
        _new_page()
        # Tieu de: chon font theo NOI DUNG (loi that: tieu de tieng Viet
        # dung hebo mat dau - "Sách hướng dẫn phổ biến" thanh
        # "Sách h··ng d·n ph· bi·n"). Tieu de dai thi xuong dong.
        title_text = title or ""
        if _ARABIC_RE.search(title_text):
            title_text = reshape_for_display(title_text, "ar")
        t_font, t_name, t_file = _font_for(title_text, dst_lang)
        title_lines = wrap_text(t_font, title_text, W - 2 * margin, 15, _script_of_text(title_text))
        _write_lines(
            title_lines,
            15,
            t_name,
            t_file,
            t_font,
            align_right=bool(_ARABIC_RE.search(title_text)),
        )
        state["y"] += 8
        state["page"].insert_text(
            (margin, state["y"] + 12),
            f"Trang {p['page_no'] + 1}",
            fontsize=12,
            fontname="hebo",
        )
        state["y"] += 24
        _write_block("BAN GOC:", p.get("orig") or "", 10, src_lang)
        state["y"] += 8
        _write_block("BAN DICH:", p.get("trans") or "", 11, dst_lang)
    if state["missing"]:
        # Cau = mau warn_i18n bil_font_missing (en/fr); GUI hien qua _user_text.
        warn = (warn + "\n" if warn else "") + (
            f"{state['missing']} đoạn có ký tự không font nào hiển thị được (có thể hiện ô vuông)"
            " - hãy đối chiếu bản gốc ở các đoạn đó"
        )
    with _atomic_write_dest(path) as tmp:
        doc.save(tmp)
        # Kiem chung that (R3-B): fitz nuot loi ghi o buoc dong file.
        _verify_pdf_file(tmp, min_pages=len(pages))
        subset_fonts_file(tmp)  # MEM (G10): font nhung chi giu glyph da dung
    doc.close()
    return path, warn


def export_bilingual_pdf(path, title, pages, dst_lang="vi", src_lang="en"):
    """Chon dung loai PDF theo he chu cua ngon ngu dich.
    He chu phai xet CA BAN GOC lan BAN DICH (loi that: goc tieng Trung
    dich sang tieng Viet di duong ReportLab, cot ban goc chi toan ky tu
    NUL vi font Latin khong co glyph CJK)."""
    pages = _script_view(pages)  # 1.6.8 C5/N10: 10⁹ khong thanh "109" o ban chu thuong
    dst_script = script_of_lang(dst_lang)
    src_script = script_of_lang(src_lang)
    if dst_script in ("cjk", "arabic", "indic") or src_script in ("cjk", "arabic", "indic"):
        return export_bilingual_pdf_fitz(path, title, pages, dst_lang, src_lang)
    # FIXP (do that): goc "Tự nhận" (auto) / ma ngon ngu khong ro -> he chu = latin ->
    # ReportLab (font Latin) ve chu Han/A Rap/Thai/An cua ban goc thanh O VUONG lang le.
    # Xet NOI DUNG that: co chu ngoai Latin -> duong PyMuPDF (chon font theo noi dung,
    # thieu glyph thi bao).
    if any(_EXOTIC_RE.search((p.get("orig") or "") + (p.get("trans") or "")) for p in pages):
        return export_bilingual_pdf_fitz(path, title, pages, dst_lang, src_lang)
    return export_bilingual_pdf_reportlab(path, title, pages)


# ------------------------------------------------------------------ PDF song ngu
# bang Form XObject (A-23, y tuong lop song ngu cua VI-Translate, viet
# lai clean-room bang PyMuPDF): ghep file GOC + file MONO da dich thanh
# 1 file song ngu MA KHONG VIET LAI TEXT - chu van la text goc cua 2
# file (chon/tim duoc), link + outline duoc giu lai. Ham rebuild-text
# o tren van giu cho truong hop chi co text trich xuat (khong co file).
BILINGUAL_STYLES = ("side-by-side", "alternating", "layers")
BILINGUAL_STYLE_DEFAULT = "side-by-side"


def bilingual_style_from_settings(settings):
    """Kieu song ngu tu settings (key 'bilingual_style'); mac dinh
    'side-by-side' khi key chua co hoac gia tri la. GUI (nhom A /
    parent consolidate) doc key nay de gan combobox."""
    style = (settings or {}).get("bilingual_style") or BILINGUAL_STYLE_DEFAULT
    return style if style in BILINGUAL_STYLES else BILINGUAL_STYLE_DEFAULT


def _collect_doc_links(doc):
    """Link cua tung trang (ban sao dict) - de ghep lai sau khi dung
    show_pdf_page / insert_pdf (2 ham nay khong tu copy link theo
    dung so trang dich)."""
    out = []
    for pno in range(len(doc)):
        try:
            links = doc[pno].get_links()
        except Exception:
            links = []
        out.append([dict(link) for link in links])
    return out


def _display_point_to_unrotated(point, rotation, page_w, page_h):
    """Diem dich tu toa do HIEN THI (get_links tra ve) sang toa do
    GOC cua trang (insert_link yeu cau toa do goc). page_w/page_h la
    kich thuoc mediabox CHUA xoay. /Rotate quay theo chieu kim dong
    ho: hien thi (xd, yd) -> goc (yd, H-xd) khi xoay 90."""
    x, y = point.x, point.y
    rot = rotation % 360
    if rot == 90:
        return (y, page_h - x)
    if rot == 180:
        return (page_w - x, page_h - y)
    if rot == 270:
        return (page_w - y, x)
    return (x, y)


def _display_rect_to_unrotated(rect, rotation, page_w, page_h):
    """Hinh chu nhat dich tu toa do hien thi sang toa do goc (doi 4
    goc roi lay bao)."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    r = fitz.Rect(rect)
    pts = [
        _display_point_to_unrotated(fitz.Point(r.x0, r.y0), rotation, page_w, page_h),
        _display_point_to_unrotated(fitz.Point(r.x1, r.y0), rotation, page_w, page_h),
        _display_point_to_unrotated(fitz.Point(r.x0, r.y1), rotation, page_w, page_h),
        _display_point_to_unrotated(fitz.Point(r.x1, r.y1), rotation, page_w, page_h),
    ]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return fitz.Rect(min(xs), min(ys), max(xs), max(ys))


def _unrotate_link(link, own_page, target_page=None):
    """Tra ve ban sao link voi 'from'/'to' doi tu toa do hien thi
    sang toa do goc cua trang (insert_link yeu cau toa do goc, con
    get_links tra ve toa do hien thi - truyen thang se xoay doi 2
    lan tren trang /Rotate). own_page: trang chua link;
    target_page: trang dich cua GOTO (None neu khong phai GOTO).
    Trang khong xoay thi tra ve ban sao nguyen ven."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    new = dict(link)
    rot = own_page.rotation % 360
    if rot:
        w, h = own_page.mediabox.width, own_page.mediabox.height
        new["from"] = _display_rect_to_unrotated(link["from"], rot, w, h)
    if link.get("kind") == 1 and target_page is not None and link.get("to") is not None:
        rot2 = target_page.rotation % 360
        if rot2:
            w2, h2 = target_page.mediabox.width, target_page.mediabox.height
            x, y = _display_point_to_unrotated(fitz.Point(link["to"]), rot2, w2, h2)
            new["to"] = fitz.Point(x, y)
    return new


def _remap_link(link, page_map, x_off=0.0, y_off=0.0, to_x_off=None, to_y_off=None):
    """Sao 1 link sang file song ngu: doi trang dich theo page_map
    (0-based), doi rect/diem dich theo (x_off, y_off). Diem dich
    'to' nam tren TRANG DICH nen doi theo (to_x_off, to_y_off) rieng
    (mac dinh = x_off/y_off) - vd: side-by-side, link o nua phai cua
    trang hien tai nhung dich tro toi nua phai cua TRANG DICH (rong
    khac nhau khi trang dich xoay). Chi ho tro LINK_GOTO (1) va
    LINK_URI (2); LINK_NAMED va loai khac tra ve None (khong copy cay
    named-destination, copy se treo link chet). Tra ve dict moi hoac
    None neu khong chuyen duoc."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    kind = link.get("kind")
    if kind not in (1, 2):
        return None
    new = {
        "kind": kind,
        "from": fitz.Rect(link["from"]) + (x_off, y_off, x_off, y_off),
    }
    if kind == 2:
        new["uri"] = link.get("uri")
        return new
    target = link.get("page")
    if target is None or target not in page_map:
        return None
    new["page"] = page_map[target]
    to = link.get("to")
    if to is not None:
        try:
            tx = x_off if to_x_off is None else to_x_off
            ty = y_off if to_y_off is None else to_y_off
            new["to"] = fitz.Point(to) + (tx, ty)
        except Exception:
            pass
    zoom = link.get("zoom")
    if zoom:
        new["zoom"] = zoom
    return new


def _remap_toc(toc, page_map):
    """Remap outline [level, title, page 1-based] theo page_map
    (0-based). Muc tro toi trang khong co trong map thi bo."""
    out = []
    for entry in toc or []:
        if len(entry) < 3:
            continue
        level, title, page = entry[0], entry[1], entry[2]
        src0 = page - 1
        if src0 not in page_map:
            continue
        out.append([level, title, page_map[src0] + 1])
    return out


def export_bilingual_pdf_xobject(src_pdf, mono_pdf, dst_path, style="side-by-side"):
    """Ghep file PDF GOC + file MONO da dich thanh PDF song ngu bang
    Form XObject (A-23). File goc/mono KHONG bi dong vao.

    - 'side-by-side': N trang, moi trang rong gap doi (goc | dich).
      Trang xoay: show_pdf_page tu xu ly /Rotate (da do: text van
      ngang, bbox dung) nen khong can chuan hoa rotation truoc.
    - 'alternating': 2N trang xen ke (goc, dich, goc, dich...).
    - 'layers': N trang, 2 lop OCG - 'Original' AN mac dinh,
      'Translation' hien mac dinh; hinh trang (cung OCG Translation)
      che lop goc khi lop dich bat. Link chi lay lop dich vi
      annotation khong gan OCG duoc (Page.annots() khong tra link).

    Link giu: GOTO + URI (loai khac dem vao dropped, co canh bao).
    Tra ve (dst_path, report) voi report = {style, pages, links_total,
    links_kept, links_dropped, toc_entries, warnings}.
    """
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    if style not in BILINGUAL_STYLES:
        raise ValueError(f"Kieu song ngu khong biet: {style!r} (chon trong {BILINGUAL_STYLES})")
    src = fitz.open(src_pdf)
    mono = fitz.open(mono_pdf)
    try:
        if len(src) == 0 or len(mono) == 0:
            raise ValueError("PDF goc hoac ban dich khong co trang nao")
        if len(src) != len(mono):
            raise ValueError(
                f"So trang khac nhau: goc {len(src)}, ban dich {len(mono)} - "
                "khong ghep song ngu duoc"
            )
        n = len(src)
        src_links = _collect_doc_links(src)
        mono_links = _collect_doc_links(mono)
        src_toc = src.get_toc()
        report = {
            "style": style,
            "pages": 0,
            "src_pages": n,
            "links_total": 0,
            "links_kept": 0,
            "links_dropped": 0,
            "toc_entries": 0,
            "warnings": [],
        }
        out = fitz.open()
        try:
            # Link GOTO tro toi trang dich: trang dich PHAI ton tai
            # trong file xuat truoc khi gan link (insert_link kiem tra
            # so trang dich) - nen gom link vao `pending` roi gan sau
            # khi da tao xong tat ca cac trang.
            pending = []
            if style == "side-by-side":
                page_map = {k: k for k in range(n)}
                for i in range(n):
                    sw, sh = src[i].rect.width, src[i].rect.height
                    mw, mh = mono[i].rect.width, mono[i].rect.height
                    opage = out.new_page(width=sw + mw, height=max(sh, mh))
                    opage.show_pdf_page(fitz.Rect(0, 0, sw, sh), src, i)
                    opage.show_pdf_page(fitz.Rect(sw, 0, sw + mw, mh), mono, i)
                    for link in src_links[i]:
                        report["links_total"] += 1
                        nl = _remap_link(link, page_map, 0, 0)
                        if nl is None:
                            report["links_dropped"] += 1
                            continue
                        pending.append((i, nl))
                        report["links_kept"] += 1
                    for link in mono_links[i]:
                        report["links_total"] += 1
                        # Diem dich 'to' nam tren trang dich t cua mono
                        # (nua phai cua trang t, bat dau tai src[t].rect
                        # .width), khong phai nua phai cua trang hien
                        # tai i - 2 trang co the rong khac nhau (xoay).
                        t = link.get("page")
                        to_x = src[t].rect.width if t is not None else sw
                        nl = _remap_link(link, page_map, sw, 0, to_x_off=to_x)
                        if nl is None:
                            report["links_dropped"] += 1
                            continue
                        pending.append((i, nl))
                        report["links_kept"] += 1
                toc = _remap_toc(src_toc, page_map)
            elif style == "alternating":
                page_map_src = {i: 2 * i for i in range(n)}
                page_map_mono = {i: 2 * i + 1 for i in range(n)}
                for i in range(n):
                    # links=0: tu gan lai sau (insert_pdf chi copy link
                    # noi bo khi trang dich da co san; gan tay moi remap
                    # dung). annots=1: giu annotation khac cua goc.
                    out.insert_pdf(src, from_page=i, to_page=i, links=0, annots=1)
                    out.insert_pdf(mono, from_page=i, to_page=i, links=0, annots=1)
                for i in range(n):
                    for j, doc_links in enumerate((src_links[i], mono_links[i])):
                        # Trang xuat giu /Rotate cua trang goc nen link
                        # phai doi ve toa do goc truoc khi gan (xem
                        # _unrotate_link); gan sau khi du trang ton tai.
                        doc = src if j == 0 else mono
                        for link in doc_links:
                            report["links_total"] += 1
                            tgt = None
                            if link.get("kind") == 1 and link.get("page") is not None:
                                tgt = doc[link["page"]]
                            ulink = _unrotate_link(link, doc[i], tgt)
                            nl = _remap_link(ulink, page_map_src if j == 0 else page_map_mono)
                            if nl is None:
                                report["links_dropped"] += 1
                                continue
                            try:
                                out[2 * i + j].insert_link(nl)
                            except Exception:
                                report["links_dropped"] += 1
                                continue
                            report["links_kept"] += 1
                toc = _remap_toc(src_toc, page_map_src)
            else:  # layers
                oc_orig = out.add_ocg("Original", on=False)
                oc_trans = out.add_ocg("Translation", on=True)
                page_map = {k: k for k in range(n)}
                for i in range(n):
                    sw, sh = src[i].rect.width, src[i].rect.height
                    mw, mh = mono[i].rect.width, mono[i].rect.height
                    w, h = max(sw, mw), max(sh, mh)
                    opage = out.new_page(width=w, height=h)
                    opage.show_pdf_page(fitz.Rect(0, 0, sw, sh), src, i, oc=oc_orig)
                    # Hinh trang che lop goc (cung OCG Translation de
                    # tat lop dich thi lop goc hien lai day du).
                    opage.draw_rect(
                        fitz.Rect(0, 0, w, h),
                        color=(1, 1, 1),
                        fill=(1, 1, 1),
                        oc=oc_trans,
                    )
                    opage.show_pdf_page(fitz.Rect(0, 0, mw, mh), mono, i, oc=oc_trans)
                    for link in mono_links[i]:
                        report["links_total"] += 1
                        nl = _remap_link(link, page_map)
                        if nl is None:
                            report["links_dropped"] += 1
                            continue
                        pending.append((i, nl))
                        report["links_kept"] += 1
                n_src_links = sum(len(links) for links in src_links)
                if n_src_links:
                    report["warnings"].append(
                        # FIXI-P2 (G3h H-6): chuoi luu CO DAU (mau exp_dual_links_layer_v2)
                        f"Lớp bản gốc: {n_src_links} liên kết gốc không sao chép được "
                        "(chỉ lớp bản dịch có liên kết)"
                    )
                toc = _remap_toc(src_toc, page_map)
            for pno, nl in pending:
                try:
                    out[pno].insert_link(nl)
                except Exception:
                    report["links_kept"] -= 1
                    report["links_dropped"] += 1
            if toc:
                out.set_toc(toc)
            report["toc_entries"] = len(toc)
            if report["links_dropped"]:
                report["warnings"].append(
                    # FIXI-P2 (G3h H-6): chuoi luu CO DAU (mau exp_dual_links_dropped_v2)
                    f"{report['links_dropped']}/{report['links_total']} liên kết "
                    "không chuyển được (loại không hỗ trợ / đích ngoài phạm vi)"
                )
            report["pages"] = len(out)
            parent = os.path.dirname(dst_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with _atomic_write_dest(dst_path) as tmp:
                out.save(tmp)
                # Kiem chung that (R3-B): fitz nuot loi ghi o buoc dong
                # file - tai lieu nho ghi ra o day van tra OK, de lai
                # file 0 byte ma ham bao "thanh cong".
                _verify_pdf_file(tmp, min_pages=report["pages"])
                # MEM (G10): subset font (font goc + font ban dich) - kiem chung tung trang.
                subset_fonts_file(tmp, report, save_opts={"garbage": 1})
        finally:
            out.close()
        return dst_path, report
    finally:
        src.close()
        mono.close()
