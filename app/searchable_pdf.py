"""AE (v1.6.7, noi vao app o 1.6.8): "PDF tim duoc chu" - CHI OCR, KHONG DICH.

``make_searchable(src, dst=None, ocr_level="standard", pages=None, ...)`` xuat
BAN SAO file scan goc + lop chu AN (render_mode 3) dat dung vi tri tung tu:

  * Anh trang KHONG DOI: file goc duoc chep nguyen byte roi chi THEM lop chu
    (luu tang dan - incremental; khong duoc thi luu day du). Truoc khi giao,
    TU KIEM: render tung trang goc va trang moi -> so tung pixel; khac 1 pixel
    -> KHONG giao file (khong bao gio giao ban lam hong trang).
  * Khong dich. OCR = dung ocr_engine.ocr_page cua app (muc "Kỹ nhất" = ocr_vlm
    doc lan hai qua llama-server 127.0.0.1). 1.6.8: neu nguoi dung BAT "Đọc trang
    scan bằng Google Lens" (mac dinh, nguoi dung dong y 2026-12-02) thi anh trang
    duoc gui Lens nhu luc dich; tat o do hoac che do (3) -> khong gui mang.
  * Vi tri: bbox dong tu OCR; tach tu bang khoang trang muc (cot khong co
    net) trong dong; khong tach duoc -> chia theo do rong chu. Moi tu ve bang
    TextWriter rieng, co gian ngang dung bang hop tu (tim kiem to dung cho).
  * Font: font chu Viet cua app (Arial tren Windows / DejaVu) + font CJK
    Droid Sans Fallback nam san trong PyMuPDF (Han/kana/Hangul); chi nhung
    phan glyph dung (subset).
  * Chu vang (OCR chua chac) VAN chen nhung liet ke trong bao cao.
  * Trang da co lop chu -> bo qua + bao. Khong bao gio ghi de file goc / file
    da co: <ten>_searchable.pdf, trung thi <ten>_searchable (2).pdf ...
"""

from __future__ import annotations

import os
import shutil
import threading
import time
import unicodedata

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

from .error_codes import log_event
from .pdf_tools import PDFError

SUFFIX = "_searchable"
LEVELS = {"standard": "standard", "chuan": "standard", "chuẩn": "standard",
          "best": "best", "ky nhat": "best", "kỹ nhất": "best"}
VERIFY_DPI = 72  # render so pixel truoc/sau khi giao
_MAX_LIST = 8


def _wmsg(key, **kw):
    from .warn_i18n import wmsg

    return wmsg(key, **kw)


def normalize_level(level):
    return LEVELS.get(str(level or "standard").strip().lower(), "standard")


def searchable_output_path(src, out_dir=None):
    """<thu muc>/<ten>_searchable.pdf; da co -> ' (2)', ' (3)'... (khong ghi de)."""
    d = out_dir or os.path.dirname(os.path.abspath(src))
    stem = os.path.splitext(os.path.basename(src))[0]
    cand = os.path.join(d, f"{stem}{SUFFIX}.pdf")
    k = 2
    while os.path.exists(cand):
        cand = os.path.join(d, f"{stem}{SUFFIX} ({k}).pdf")
        k += 1
    return cand


def _flag(obj):
    """cancel/pause: callable -> bool, Event -> is_set(), None -> False."""
    if obj is None:
        return False
    if isinstance(obj, threading.Event) or hasattr(obj, "is_set"):
        return bool(obj.is_set())
    try:
        return bool(obj())
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ font
class _Fonts:
    def __init__(self):
        from . import pdf_translate as PT

        spec = PT.resolve_font("vi")
        self.latin = PT.make_font(spec)
        self.latin_spec = spec
        self.cjk = fitz.Font("cjk")
        self._fb = {}

    def pick(self, word):
        """Font du glyph cho ca tu, hoac None (tu bi bo khoi lop chu)."""
        has_cjk = any(_is_cjk(ch) for ch in word)
        order = (self.cjk, self.latin) if has_cjk else (self.latin, self.cjk)
        for f in order:
            if _covers(f, word):
                return f
        if word not in self._fb:
            from . import pdf_translate as PT

            spec, font = PT._fallback_font_for(word, "vi")
            self._fb[word] = font
        return self._fb[word]


def _is_cjk(ch):
    o = ord(ch)
    return (0x3040 <= o <= 0x30FF or 0x3400 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF
            or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F)


def _covers(font, word):
    for ch in word:
        if unicodedata.category(ch) in ("Cc", "Cf", "Zs"):
            continue
        try:
            if not font.has_glyph(ord(ch)):
                return False
        except Exception:  # noqa: BLE001
            return False
    return True


# ------------------------------------------------------------------ vi tri tu
def _ink_columns(gray, box):
    """Mang bool: cot nao trong hop dong co net muc."""
    import numpy as np

    x0, y0, x1, y1 = [int(round(v)) for v in box]
    h, w = gray.shape
    x0, x1 = max(0, x0), min(w, x1)
    y0, y1 = max(0, y0), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None, x0
    crop = gray[y0:y1, x0:x1].astype(np.int16)
    bg = int(np.percentile(crop, 90))
    lo = int(crop.min())
    if bg - lo < 40:  # khong du tuong phan -> khong dua vao muc
        return None, x0
    thr = (bg + lo) // 2
    ink = crop < thr
    return ink.sum(axis=0) >= 1, x0


def _runs(mask):
    """Doan lien tiep True: [(start, end_exclusive)]."""
    out, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def _weight(font, w):
    try:
        return max(1e-3, font.text_length(w, fontsize=1.0))
    except Exception:  # noqa: BLE001
        return max(1, len(w)) * 0.5


def word_boxes(gray, line_box, words, fonts):
    """Hop pixel cho tung tu cua 1 dong. Tra (list[(x0,x1)], cach) voi cach =
    'gaps' (tach bang khoang trang muc) hoac 'width' (chia theo do rong chu)."""
    x0, _y0, x1, _y1 = line_box
    weights = [_weight(fonts.pick(w) or fonts.latin, w) for w in words]
    cols, off = (None, int(x0)) if gray is None else _ink_columns(gray, line_box)
    lo, hi = float(x0), float(x1)
    if cols is not None and cols.any():
        runs = _runs(cols)
        lo, hi = off + runs[0][0], off + runs[-1][1]
        if len(words) > 1:
            gaps = [(runs[i + 1][0] - runs[i][1], off + runs[i][1], off + runs[i + 1][0]) for i in range(len(runs) - 1)]
            line_h = max(1.0, line_box[3] - line_box[1])
            cand = sorted((g for g in gaps if g[0] >= 0.12 * line_h), reverse=True)[: len(words) - 1]
            if len(cand) == len(words) - 1:
                cuts = sorted(cand, key=lambda g: g[1])
                spans, start = [], lo
                for _g, a, b in cuts:
                    spans.append((start, a))
                    start = b
                spans.append((start, hi))
                # kiem tinh hop ly: ty le rong tung tu vs ty le chu (0.33x-3x)
                tot_w = sum(weights)
                tot_s = sum(b - a for a, b in spans) or 1.0
                if all(b > a for a, b in spans) and all(
                    0.33 <= ((b - a) / tot_s) / (wt / tot_w) <= 3.0 for (a, b), wt in zip(spans, weights)
                ):
                    return spans, "gaps"
    # chia theo do rong chu (co ca khoang cach 1 dau cach giua cac tu)
    sp = _weight(fonts.latin, " ")
    total = sum(weights) + sp * (len(words) - 1)
    scale = (hi - lo) / total if total > 0 else 0
    spans, x = [], lo
    for wt in weights:
        spans.append((x, x + wt * scale))
        x += (wt + sp) * scale
    return spans, "width"


def _place_word(page, word, rect, font):
    """Ve 1 tu AN (render_mode 3) phu dung hop rect (toa do hien thi)."""
    asc, desc = font.ascender, font.descender
    if asc - desc <= 0:
        asc, desc = 1.0, -0.2
    fs = max(1.0, rect.height / (asc - desc))
    base = fitz.Point(rect.x0, rect.y1 + desc * fs)
    tl = font.text_length(word, fontsize=fs)
    sx = rect.width / tl if tl > 0 else 1.0
    sx = min(8.0, max(0.05, sx))
    tw = fitz.TextWriter(page.rect)
    # NEXT-2: ghi KEM 1 dau cach that sau moi tu (co gian chi tinh theo chinh tu). Truoc day chi ghi tu tran,
    # trinh doc tu suy dau cach theo khoang ho -> sau chu co dau (o, e^, i., u+`...) ho bi nuot: "tếbào",
    # "Ởngười" (G5 trang 1: 46/621 tu dinh) -> tim "tế bào" ra 0 cho. Dau cach la chu AN nhu tu, khong doi anh.
    tw.append(base, word + " ", font=font, fontsize=fs)
    tw.write_text(page, render_mode=3, morph=(base, fitz.Matrix(sx, 1)))


def add_text_layer(page, img, blocks, fonts):
    """Them lop chu an cho 1 trang tu ket qua OCR (bbox pixel cua anh img
    render tu trang - toa do hien thi). Tra dict thong ke."""
    import numpy as np

    gray = np.asarray(img.convert("L")) if img is not None else None
    W, H = img.size
    sx, sy = page.rect.width / W, page.rect.height / H
    st = {"words": 0, "lines": 0, "gaps": 0, "width": 0, "glyph_missing": [], "placed": []}
    for b in blocks:
        text = unicodedata.normalize("NFC", (b.get("text") or "").strip())
        bbox = b.get("bbox")
        if not text or not bbox:
            continue
        words = text.split()
        spans, how = word_boxes(gray, bbox, words, fonts)
        st[how] += 1
        st["lines"] += 1
        y0, y1 = bbox[1] * sy, bbox[3] * sy
        for w, (a, c) in zip(words, spans):
            font = fonts.pick(w)
            if font is None:
                st["glyph_missing"].append(w)
                continue
            r = fitz.Rect(a * sx, y0, max(a * sx + 0.5, c * sx), y1)
            try:
                _place_word(page, w, r, font)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OUT-01", f"Lop chu: khong ve duoc 1 tu ({type(e).__name__})")
                st["glyph_missing"].append(w)
                continue
            st["words"] += 1
            st["placed"].append(w)
    return st


# ------------------------------------------------------------------ kiem chung
def _norm(s):
    return "".join(unicodedata.normalize("NFC", s).split())


def pages_pixel_identical(path_a, path_b, pages=None, dpi=VERIFY_DPI):
    """So tung pixel render 2 file (cung so trang). Tra (bool, [trang khac])."""
    da, db = fitz.open(path_a), fitz.open(path_b)
    bad = []
    try:
        if len(da) != len(db):
            return False, ["page_count"]
        for pno in pages if pages is not None else range(len(da)):
            pa = da[pno].get_pixmap(dpi=dpi, alpha=False)
            pb = db[pno].get_pixmap(dpi=dpi, alpha=False)
            if (pa.width, pa.height) != (pb.width, pb.height) or pa.samples != pb.samples:
                bad.append(pno + 1)
    finally:
        da.close()
        db.close()
    return not bad, bad


def _check_writable(dir_path, need_bytes):
    if not os.path.isdir(dir_path):
        raise PDFError(f"Thư mục lưu không tồn tại: {dir_path}")
    probe = os.path.join(dir_path, f".sachdich_probe_{os.getpid()}_{int(time.time() * 1000)}")
    try:
        with open(probe, "wb") as fh:
            fh.write(b"0")
    except OSError as e:
        raise PDFError(f"Không ghi được vào thư mục lưu ({type(e).__name__}): {dir_path}") from e
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass
    try:
        free = shutil.disk_usage(dir_path).free
    except OSError:
        free = None
    if free is not None and free < need_bytes:
        raise PDFError(f"Ổ đĩa không đủ chỗ trống (cần ~{need_bytes // (1024 * 1024)} MB): {dir_path}")


def _publish_no_overwrite(tmp, dst):
    """Doi ten tmp -> dst KHONG BAO GIO ghi de (link cung = nguyen tu; may khong
    ho tro link thi rename sau khi kiem tra - Windows rename tu loi neu da co)."""
    if os.path.exists(dst):
        raise FileExistsError(dst)
    try:
        os.link(tmp, dst)
        os.remove(tmp)
        return
    except FileExistsError:
        raise
    except (OSError, AttributeError, NotImplementedError):
        pass
    if os.name == "nt":
        os.rename(tmp, dst)  # Windows: loi neu dst da co
    else:
        if os.path.exists(dst):
            raise FileExistsError(dst)
        os.rename(tmp, dst)


# ------------------------------------------------------------------ chinh
def make_searchable(src, dst=None, ocr_level="standard", pages=None, cancel=None, pause=None,
                    progress=None, settings=None, tesseract_cmd=None, out_dir=None, src_lang=None,
                    ocr_fn=None, render_fn=None):
    """Xuat ban sao PDF scan + lop chu an. Tra ve bao cao (dict).

    pages: so trang 1-based (iterable) hoac None = ca file. cancel/pause:
    callable->bool hoac threading.Event (kiem giua cac trang; Tam dung cho tai
    cho, muc Kỹ nhất tat server trong luc dung). progress(done, total, page).
    dst: None -> <ten>_searchable.pdf canh goc (hoac out_dir); dst da co ->
    tu doi sang ten (2), (3)... KHONG BAO GIO ghi de. ocr_fn/render_fn: chi
    de test (mac dinh ocr_engine.ocr_page / pdf_tools.pdf_render_page).
    """
    from . import config

    t0 = time.time()
    src = os.path.abspath(src)
    if not os.path.isfile(src):
        raise PDFError(f"Không tìm thấy file: {src}")
    level = normalize_level(ocr_level)
    st = dict(settings if settings is not None else config.load_settings())
    st["ocr_read_mode"] = level
    lang = src_lang or st.get("ocr_lang") or st.get("src_lang") or "auto"
    if dst is None:
        dst = searchable_output_path(src, out_dir)
    dst = os.path.abspath(dst)
    if os.path.normcase(dst) == os.path.normcase(src):
        raise PDFError("File xuất trùng file gốc - không ghi đè bản gốc")
    if os.path.exists(dst):  # khong bao gio ghi de file da co
        dst = searchable_output_path(os.path.join(os.path.dirname(dst), os.path.basename(dst).replace(SUFFIX, "")),
                                     os.path.dirname(dst))
    dst_dir = os.path.dirname(dst)
    _check_writable(dst_dir, 2 * os.path.getsize(src) + 50 * 1024 * 1024)

    doc = fitz.open(src)
    if doc.needs_pass:
        doc.close()
        raise PDFError("PDF bị khoá bằng mật khẩu - hãy mở khoá trước")
    n = len(doc)
    want = list(range(n)) if pages is None else sorted({int(p) - 1 for p in pages if 1 <= int(p) <= n})
    doc.close()

    rep = {"src": src, "dst": None, "status": "ok", "ocr_level": level, "pages_total": n,
           "pages_requested": [p + 1 for p in want], "pages_done": [], "pages_skipped_text": [],
           "pages_no_words": [], "pages_failed": [], "words": 0, "yellow": {}, "glyph_missing": {},
           "split": {"gaps": 0, "width": 0}, "engines": {}, "warnings": [], "pixel_identical": None,
           "text_verified": {}, "vlm_notes": [], "seconds": 0.0, "save_mode": None}

    if ocr_fn is None:
        from .ocr_engine import ocr_page as ocr_fn
    if render_fn is None:
        from .pdf_tools import pdf_render_page as render_fn
    vlm = None
    own_vlm = False
    if level == "best":
        try:
            from . import ocr_vlm as vlm

            if not vlm.job_active():
                vlm.begin_job(lambda key, kw: rep["vlm_notes"].append((key, dict(kw))))
                own_vlm = True
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Searchable: khong bat duoc Kỹ nhất ({type(e).__name__})")
            vlm = None

    tmp = os.path.join(dst_dir, "." + os.path.basename(dst) + ".tmp")
    k = 1
    while os.path.exists(tmp):
        tmp = os.path.join(dst_dir, f".{os.path.basename(dst)}.{k}.tmp")
        k += 1
    shutil.copyfile(src, tmp)  # ban sao NGUYEN BYTE - chi them lop chu len tren
    out = None
    try:
        out = fitz.open(tmp)
        fonts = _Fonts()
        expected = {}
        dpi = int(st.get("ocr_dpi", 300) or 300)
        for i, pno in enumerate(want):
            paused_vlm = False
            while _flag(pause) and not _flag(cancel):
                if vlm is not None and not paused_vlm:
                    vlm.request_pause()
                    paused_vlm = True
                time.sleep(0.2)
            if paused_vlm:
                vlm.clear_pause()
            if _flag(cancel):
                if vlm is not None:
                    vlm.cancel()
                rep["status"] = "cancelled"
                return rep
            page = out[pno]
            label = _wmsg("searchable_page", p=pno + 1)
            if page.get_text("text").strip():
                rep["pages_skipped_text"].append(pno + 1)
                rep["warnings"].append(label + _wmsg("searchable_has_text"))
            else:
                try:
                    if vlm is not None:
                        vlm.set_page(str(pno + 1))
                    img = render_fn(src, pno, dpi=dpi)
                    try:
                        from .ocr_lens import page_key as _lens_key
                    except Exception:  # noqa: BLE001
                        _lens_key = None
                    if _lens_key is not None:
                        with _lens_key((src, pno)):
                            res = ocr_fn(img, lang, st, tesseract_cmd)
                    else:
                        res = ocr_fn(img, lang, st, tesseract_cmd)
                except Exception as e:  # noqa: BLE001 - 1 trang loi khong lam hong ca file
                    log_event("WARNING", "E-OCR-02", f"Searchable: OCR trang {pno + 1} loi: {type(e).__name__}")
                    rep["pages_failed"].append(pno + 1)
                    rep["warnings"].append(label + _wmsg("searchable_ocr_fail"))
                    res = None
                if res is not None:
                    blocks = res.get("blocks") or []
                    stt = add_text_layer(page, img, blocks, fonts)
                    rep["engines"][pno + 1] = res.get("engine")
                    for key in ("gaps", "width"):
                        rep["split"][key] += stt[key]
                    if stt["words"] == 0:
                        rep["pages_no_words"].append(pno + 1)
                        rep["warnings"].append(label + _wmsg("searchable_no_words"))
                    else:
                        rep["pages_done"].append(pno + 1)
                        rep["words"] += stt["words"]
                        expected[pno] = " ".join(stt["placed"])
                    low = [w for w in (res.get("low_conf_words") or []) if w]
                    if low:
                        uniq = list(dict.fromkeys(low))
                        rep["yellow"][pno + 1] = uniq
                        shown = ", ".join(uniq[:_MAX_LIST]) + (" …" if len(uniq) > _MAX_LIST else "")
                        rep["warnings"].append(label + _wmsg("searchable_yellow", n=len(uniq), s=shown))
                    if stt["glyph_missing"]:
                        gm = list(dict.fromkeys(stt["glyph_missing"]))
                        rep["glyph_missing"][pno + 1] = gm
                        rep["warnings"].append(label + _wmsg("searchable_glyph_missing", n=len(gm),
                                                             s=", ".join(gm[:_MAX_LIST])))
                    for w in res.get("warnings") or []:
                        rep["warnings"].append(label + str(w))
            if progress:
                try:
                    progress(i + 1, len(want), pno + 1)
                except Exception:  # noqa: BLE001
                    pass
        # ---- luu: chi them lop chu (incremental), roi kiem chung truoc khi giao
        if rep["pages_done"]:
            try:
                out.subset_fonts()
            except Exception:  # noqa: BLE001
                pass
        try:
            if out.can_save_incrementally():
                out.saveIncr()
                rep["save_mode"] = "incremental"
            else:
                raise RuntimeError("no incremental")
        except Exception:  # noqa: BLE001
            full = tmp + ".full"
            out.save(full, garbage=1, deflate=True)
            out.close()
            out = None
            os.replace(full, tmp)
            rep["save_mode"] = "full"
        if out is not None:
            out.close()
            out = None
        same, bad = pages_pixel_identical(src, tmp)
        rep["pixel_identical"] = same
        if not same:
            rep["status"] = "error"
            rep["pixel_diff_pages"] = bad
            raise PDFError(f"Kiểm chứng thất bại: ảnh trang {bad} khác bản gốc - không giao file")
        chk = fitz.open(tmp)
        try:
            for pno, txt in expected.items():
                rep["text_verified"][pno + 1] = _norm(chk[pno].get_text("text")) == _norm(txt)
        finally:
            chk.close()
        _publish_no_overwrite(tmp, dst)
        tmp = None
        rep["dst"] = dst
        return rep
    finally:
        if out is not None:
            try:
                out.close()
            except Exception:  # noqa: BLE001
                pass
        if tmp is not None:
            for p in (tmp, tmp + ".full"):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    pass
        if vlm is not None and own_vlm:
            try:
                vlm.end_job()
            except Exception:  # noqa: BLE001
                pass
        rep["seconds"] = round(time.time() - t0, 2)
