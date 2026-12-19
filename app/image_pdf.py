"""v1.6.8.1 (R0): file ANH dau vao -> ban dich PDF giu bo cuc (+ anh dich cung dinh dang).

Nguoi dung 2026-12-07 07:41 "Ảnh thì xuất ra pdf", 09:28 "Ảnh vs tất cả các cái khác xuất
pdf và chính nó". Truoc 1.6.8.1 anh chi dich vao bang trang (khong tu ghi file).

Cach lam (hieu ro truoc, xem v1681/UNDERSTAND.md muc "ANH -> PDF"):
  1. Boc anh thanh PDF 1 trang (moi khung cua TIFF/GIF nhieu khung = 1 trang) dung KICH THUOC
     THAT theo DPI ghi trong anh (khong co / vo ly -> rong trang A4 = 8,27 in). Anh JPEG RGB/xam
     khong xoay EXIF duoc nhung NGUYEN byte (khong nen lai); con lai -> PNG (khong mat).
     File boc nam trong du lieu app (cache/img_pdf/<bam>.pdf) - KHONG ghi canh anh goc.
  2. Dich file boc bang DUNG duong PDF scan (translate_pdf_layout): Lens, vang, muc thua, giu goc
     cho loi, kiem chung sau xuat, song ngu, viec nang cap online (PendingUpgrades) - khong co
     duong rieng nao cho anh. Khoa Lens cua trang boc = khoa cua ANH GOC (ocr_lens.alias) ->
     anh da gui Lens luc dich khong gui lan 2 luc xuat.
  3. (Tuy chon an toan) anh dich cung dinh dang <ten>-vi.<duoi>: ve trang 1 cua PDF dich o
     DUNG so diem anh goc. Chi anh 1 khung PNG/JPEG/BMP/TIFF/WEBP; GIF / nhieu khung -> chi PDF.
     Khong bao gio ghi de (ten (2), (3)...); loi -> bo qua + 1 dong canh bao, PDF van giao.
"""
from __future__ import annotations

import hashlib
import io
import os

from . import config

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")
# Dinh dang anh ghi lai duoc an toan (PIL ghi, mo lai duoc o moi trinh xem Windows).
_SAME_FORMAT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP",
                ".tif": "TIFF", ".tiff": "TIFF", ".webp": "WEBP"}
A4_WIDTH_IN = 8.27
MAX_FRAMES = 500


def is_image(path) -> bool:
    return str(path or "").lower().endswith(IMAGE_EXTS)


def _cache_dir():
    d = os.path.join(config.BASE_DIR, "cache", "img_pdf")
    os.makedirs(d, exist_ok=True)
    return d


def wrapper_path(img_path) -> str:
    """Duong file PDF boc (theo duong dan + co + mtime cua anh: anh doi -> boc moi)."""
    st = os.stat(img_path)
    key = f"{os.path.normcase(os.path.abspath(img_path))}|{st.st_size}|{int(st.st_mtime)}|split1691=1"
    h = hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:20]
    return os.path.join(_cache_dir(), h + ".pdf")


def _frame_dpi(im):
    """DPI that cua anh neu hop ly, khong thi None."""
    try:
        d = im.info.get("dpi")
        if d:
            x = float(d[0] if isinstance(d, (tuple, list)) else d)
            if 50.0 <= x <= 1200.0:
                w_in = im.size[0] / x
                if 1.0 <= w_in <= 40.0:
                    return x
    except Exception:  # noqa: BLE001
        pass
    return None


def _frames(path):
    """[(bytes_anh, (w_px, h_px), dpi)] - moi khung 1 phan tu."""
    from PIL import Image, ImageOps

    out = []
    with Image.open(path) as im:
        n = int(getattr(im, "n_frames", 1) or 1)
        fmt = (im.format or "").upper()
        for i in range(min(n, MAX_FRAMES)):
            if n > 1:
                im.seek(i)
            fr = im.copy()
            dpi = _frame_dpi(im) or _frame_dpi(fr)
            try:
                orient = int((im.getexif() or {}).get(0x0112, 1) or 1)
            except Exception:  # noqa: BLE001
                orient = 1
            if n == 1 and fmt == "JPEG" and fr.mode in ("RGB", "L") and orient == 1:
                # 1.6.9.1: anh chup 2 trang sach -> tach 2 trang truoc
                # Lens (chi khi chac chan co ranh gay); duong nhanh JPEG
                # nguyen byte chi dung khi KHONG tach.
                _halves = None
                try:
                    from .core1691_b import split_two_page as _split2

                    _l, _r, _rep2 = _split2(fr)
                    if _l is not None and _r is not None:
                        _halves = (_l, _r)
                except Exception:  # noqa: BLE001 - khong chac -> 1 trang nhu cu
                    _halves = None
                if _halves:
                    for _half in _halves:
                        _buf = io.BytesIO()
                        _half.save(_buf, "PNG")
                        out.append((_buf.getvalue(), _half.size,
                                    dpi or max(72.0, _half.size[0] / A4_WIDTH_IN)))
                    continue
                with open(path, "rb") as fh:
                    data = fh.read()
            else:
                fr = ImageOps.exif_transpose(fr) if orient != 1 else fr
                if fr.mode in ("RGBA", "LA", "PA") or (fr.mode == "P" and "transparency" in fr.info):
                    fr = fr.convert("RGBA")
                    bg = Image.new("RGB", fr.size, (255, 255, 255))
                    bg.paste(fr, mask=fr.split()[-1])
                    fr = bg
                elif fr.mode not in ("RGB", "L", "1"):
                    fr = fr.convert("RGB")
                # 1.6.9.1: tach anh 2 trang (moi khung, chac chan moi tach)
                try:
                    from .core1691_b import split_two_page as _split2

                    _l, _r, _rep2 = _split2(fr)
                except Exception:  # noqa: BLE001
                    _l = _r = None
                if _l is not None and _r is not None:
                    for _half in (_l, _r):
                        _buf = io.BytesIO()
                        _half.save(_buf, "PNG")
                        _hdpi = dpi or max(72.0, _half.size[0] / A4_WIDTH_IN)
                        out.append((_buf.getvalue(), _half.size, _hdpi))
                    continue
                buf = io.BytesIO()
                fr.save(buf, "PNG")
                data = buf.getvalue()
            w, h = fr.size
            if not dpi:
                dpi = max(72.0, w / A4_WIDTH_IN)
            out.append((data, (w, h), dpi))
    return out


def wrap_image(img_path) -> str:
    """Tao (hoac dung lai) PDF boc cho anh. Tra ve duong dan PDF boc."""
    import fitz

    dst = wrapper_path(img_path)
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return dst
    frames = _frames(img_path)
    if not frames:
        raise ValueError("ảnh không có khung nào đọc được")
    doc = fitz.open()
    try:
        for data, (w, h), dpi in frames:
            pw, ph = w * 72.0 / dpi, h * 72.0 / dpi
            page = doc.new_page(width=pw, height=ph)
            page.insert_image(page.rect, stream=data, keep_proportion=False)
        tmp = dst + ".tmp"
        doc.save(tmp, garbage=3, deflate=True)
    finally:
        doc.close()
    os.replace(tmp, dst)
    return dst


def image_output_path(pdf_dst, img_path):
    """<ten>-vi.<duoi anh> canh file PDF dich (chung ten goc), KHONG trung file da co."""
    from . import save_open

    ext = os.path.splitext(img_path)[1].lower()
    base = os.path.splitext(pdf_dst)[0]
    return save_open.unique_path(base + ext, reserve=False)


def render_same_format(pdf_dst, img_path, out=None):
    """Anh dich cung dinh dang, dung so diem anh goc. Tra ve duong dan, hoac None khi khong
    lam (GIF / nhieu khung / dinh dang la). Loi -> raise (nguoi goi ghi canh bao).
    out = duong anh APP da giao truoc do (nang cap online ghi lai dung file do); None -> ten moi khong trung."""
    import fitz
    from PIL import Image

    ext = os.path.splitext(img_path)[1].lower()
    fmt = _SAME_FORMAT.get(ext)
    if not fmt:
        return None
    with Image.open(img_path) as im:
        if int(getattr(im, "n_frames", 1) or 1) > 1:
            return None
        w, h = im.size
        info_dpi = im.info.get("dpi")
        try:
            from PIL import ImageOps

            if int((im.getexif() or {}).get(0x0112, 1) or 1) != 1:
                w, h = ImageOps.exif_transpose(im).size
        except Exception:  # noqa: BLE001
            pass
    doc = fitz.open(pdf_dst)
    try:
        if len(doc) == 2:
            # 1.6.9.1: anh goc 2 trang da tach dich rieng -> ghep lai
            # 2 nua canh nhau dung kich thuoc anh goc.
            img = Image.new("RGB", (w, h), (255, 255, 255))
            for _i in range(2):
                _pg = doc[_i]
                _hw = w // 2 if _i == 0 else w - w // 2
                _mat = fitz.Matrix(_hw / _pg.rect.width,
                                   h / _pg.rect.height)
                _pix = _pg.get_pixmap(matrix=_mat, alpha=False)
                _half = Image.frombytes("RGB", (_pix.width, _pix.height),
                                        _pix.samples)
                if _half.size != (_hw, h):
                    _half = _half.resize((_hw, h), Image.LANCZOS)
                img.paste(_half, (0 if _i == 0 else w // 2, 0))
        else:
            page = doc[0]
            mat = fitz.Matrix(w / page.rect.width, h / page.rect.height)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    fixed = out is not None
    if not fixed:
        out = image_output_path(pdf_dst, img_path)
    tmp = os.path.join(os.path.dirname(out), "." + os.path.basename(out) + ".tmp")
    kw = {}
    if info_dpi:
        kw["dpi"] = info_dpi
    if fmt == "JPEG":
        kw.update(quality=92, subsampling=0)
    img.save(tmp, fmt, **kw)
    if not fixed and os.path.exists(out):  # vua co ai ghi cung ten -> ten moi, khong ghi de
        out = image_output_path(pdf_dst, img_path)
    os.replace(tmp, out)
    return out


def same_format_ok(img_path) -> bool:
    """True = anh nay ghi lai DUNG dinh dang duoc (1 khung, dinh dang PIL ghi lai an toan)."""
    if os.path.splitext(str(img_path or ""))[1].lower() not in _SAME_FORMAT:
        return False
    try:
        from PIL import Image

        with Image.open(img_path) as im:
            return int(getattr(im, "n_frames", 1) or 1) == 1
    except Exception:  # noqa: BLE001
        return False


def preferred_ext(img_path) -> str:
    """R0 (user 2026-12-07 11:09): duoi file ban dich cua 1 anh = DUOI GOC; chi '.pdf' khi khong lam duoc anh."""
    return os.path.splitext(img_path)[1].lower() if same_format_ok(img_path) else ".pdf"


def _internal_pdf(img_path, dst_path) -> str:
    """PDF trung gian (du lieu app, KHONG giao user) cho ban dich anh dst_path."""
    key = f"{os.path.normcase(os.path.abspath(img_path))}|{os.path.normcase(os.path.abspath(dst_path))}"
    return os.path.join(_cache_dir(), "out-" + hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:20] + ".pdf")


def _record_job(src_path, dst_pdf, opts, report, translator, image_out=None):
    """Ghi viec nang cap online voi src = ANH GOC (khong phai PDF boc). Lam lai dung dieu kien nhu
    translate_pdf_layout (che do luc xuat xong; dang nang cap thi khong ghi)."""
    if getattr(translator, "_upgrading_offline", False) or not hasattr(translator, "online_policy"):
        return
    try:
        from .config import translate_mode_of
        from .online_policy import PendingUpgrades

        _mode = translate_mode_of(getattr(translator, "settings", None) or {})
        if (report or {}).get("_mode_offline_only"):
            _mode = "offline_only"
        r = dict(report or {})
        if image_out:
            r["image_output"] = image_out
        PendingUpgrades().record(src_path, dst_pdf, opts, r, mode=_mode)
    except Exception:  # noqa: BLE001 - khong ghi duoc viec: ban dich da giao van dung, chi mat tu nang cap
        pass


def translate_image_layout(src_path, dst_path, translator, opts, tesseract_cmd=None, progress=None):
    """Dich 1 file ANH. R0 (user 2026-12-07 11:09 "xuat chinh dang ma up len, khong duoc moi sang pdf"):
    dst co duoi anh (mac dinh, preferred_ext) -> giao ANH CUNG DINH DANG, ban dich ve len anh qua duong
    trang scan (PDF trung gian trong du lieu app); khong lam duoc anh -> giao PDF + 1 dong ly do.
    dst duoi .pdf (user chon PDF / anh GIF, nhieu khung) -> giao PDF.
    Tra ve bao cao nhu translate_pdf_layout (+ 'image_source'; output_path = file da giao)."""
    from . import ocr_lens
    from .pdf_translate import layout_output_path, translate_pdf_layout
    from .warn_i18n import wmsg

    opts = dict(opts or {})
    opts.pop("image_same_format", None)  # cu (09:xx) - khong con dung
    if dst_path and os.path.normcase(os.path.abspath(dst_path)) == \
            os.path.normcase(os.path.abspath(src_path)):
        # AUDIT 1.6.8.4: khong bao gio ghi de anh goc (PDF/Office da chan,
        # anh con thieu) - doi sang ten ban dich canh file goc.
        from .save_open import unique_path as _uniq

        _stem, _ext = os.path.splitext(src_path)
        dst_path = _uniq(f"{_stem}-vi{_ext}", reserve=False)
    wrap = wrap_image(src_path)
    _split1691 = False
    try:
        import fitz as _fitz1691

        with _fitz1691.open(wrap) as _wd:
            _split1691 = len(_wd) == 2
        if _split1691:
            from PIL import Image as _PIL1691

            with _PIL1691.open(src_path) as _sim:
                _split1691 = int(getattr(_sim, "n_frames", 1) or 1) == 1
    except Exception:  # noqa: BLE001
        _split1691 = False
    _io = dict(opts, _image_job=True)  # PDF trong: khong tu ghi viec nang cap (ghi o _record_job)
    if dst_path is None:
        dst_path = layout_output_path(src_path, opts.get("dst_lang", "vi"), opts.get("dual", False))
        dst_path = os.path.splitext(dst_path)[0] + preferred_ext(src_path)
        if os.path.exists(dst_path) and not opts.get("overwrite"):
            return {"status": "skipped", "output_path": dst_path, "src": os.path.basename(src_path),
                    "image_source": src_path, "warnings": [], "translated_blocks": 0}
    def _note_split(_rep):
        if _split1691:
            _rep["image_split_two_page"] = True
            _rep.setdefault("warnings", []).append(
                "Ảnh chứa hai trang sách đã được tách thành hai trang "
                "để đọc và dịch riêng (ảnh gốc giữ nguyên).")
        return _rep

    want_img = os.path.splitext(dst_path)[1].lower() != ".pdf"
    _o3_0 = int(getattr(translator, "offline3_count", 0) or 0)
    if not want_img:
        with ocr_lens.alias(wrap, src_path):
            rep = translate_pdf_layout(wrap, dst_path, translator, _io, tesseract_cmd, progress)
        rep["src"] = os.path.basename(src_path)
        rep["image_source"] = src_path
        _note_split(rep)
        rep["_mode_offline_only"] = int(getattr(translator, "offline3_count", 0) or 0) > _o3_0
        if rep.get("status") != "skipped":
            _record_job(src_path, rep.get("output_path") or dst_path, opts, rep, translator)
        return rep
    if os.path.exists(dst_path) and opts.get("overwrite") is False:
        return {"status": "skipped", "output_path": dst_path, "src": os.path.basename(src_path),
                "image_source": src_path, "warnings": [], "translated_blocks": 0}
    inner = _internal_pdf(src_path, dst_path)
    with ocr_lens.alias(wrap, src_path):
        rep = translate_pdf_layout(wrap, inner, translator, dict(_io, overwrite=True), tesseract_cmd, progress)
    rep["src"] = os.path.basename(src_path)
    rep["image_source"] = src_path
    _note_split(rep)
    rep["_mode_offline_only"] = int(getattr(translator, "offline3_count", 0) or 0) > _o3_0
    if rep.get("status") == "skipped":
        return rep
    _pdf = rep.get("output_path") or inner
    why = None
    if not same_format_ok(src_path) or os.path.splitext(src_path)[1].lower() != os.path.splitext(dst_path)[1].lower():
        why = "dinh_dang"
    out = None
    if why is None:
        try:
            out = render_same_format(_pdf, src_path, out=dst_path)
            if not out:
                why = "dinh_dang"
        except Exception as e:  # noqa: BLE001 - khong ve ra anh duoc -> giao PDF, bao ro
            why = type(e).__name__
            out = None
    if out:
        rep["output_path"] = out
        rep["image_pdf_internal"] = _pdf
        _record_job(src_path, _pdf, opts, rep, translator, image_out=out)
        return rep
    # Du phong: giao PDF (ten <ten>-vi.pdf khong trung), noi ro ly do.
    import shutil

    from . import save_open

    fb = save_open.unique_path(os.path.splitext(dst_path)[0] + ".pdf", reserve=False)
    shutil.copyfile(_pdf, fb)
    rep["output_path"] = fb
    rep["image_fallback_pdf"] = fb
    rep.setdefault("warnings", []).append(wmsg("img_fallback_pdf", e=why))
    _record_job(src_path, _pdf, opts, {}, translator)  # bo viec tren PDF trung gian
    _record_job(src_path, fb, opts, rep, translator)
    return rep
