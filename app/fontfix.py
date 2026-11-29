"""Sua font TrueType truoc khi nhung vao PDF de chu trich xuat/copy DUNG.

Loi that (CI run #42, Windows that): Arial/Times/Courier New cua Windows
cho NHIEU ma Unicode dung CHUNG 1 glyph (U+0020 va U+00A0 -> "space",
U+002D va U+00AD -> "hyphen", U+003B va U+037E -> "semicolon", ...).
MuPDF dung ban do nguoc glyph -> Unicode khi ghi ToUnicode, nen voi 1
glyph dung chung no chon ma CUOI: moi dau cach trong PDF xuat ra thanh
NBSP (U+00A0), moi dau "-" thanh soft hyphen (U+00AD - nhieu trinh doc
an mat khi copy: "ICD-10" -> "ICD10"), ";" thanh dau hoi Hy Lap. Chu
VE ra van dung nen mat thuong khong thay, nhung tim kiem (Ctrl+F),
copy/paste va trich xuat text cua ban dich deu SAI.

Cach sua tan goc: tao ban sao font trong do moi ma Unicode dung chung
glyph duoc cap 1 glyph RIENG (sao y hinh ve + do rong), ma "chuan" (khong
phai vung PUA, ma nho nhat - vd U+0020, U+002D) giu glyph goc. Moi ma
Unicode -> 1 glyph duy nhat -> ToUnicode dung tung ky tu, hinh ve khong
doi. Ban sao luu cache (khoa theo duong dan + kich thuoc + mtime + phien
ban sua), chi tao 1 lan.
"""

import copy
import hashlib
import logging
import os
import tempfile

log = logging.getLogger(__name__)

# Tang so nay khi doi thuat toan -> cache cu tu bo.
FIX_VERSION = 1

# Bang cua font khong con dung sau khi them glyph (bang theo so glyph
# co dinh) - bo di an toan: chi la goi y hien thi man hinh/chu ky so.
_DROP_TABLES = ("hdmx", "LTSH", "VDMX", "DSIG")


def _is_pua(cp):
    return 0xE000 <= cp <= 0xF8FF or cp >= 0xF0000


def _preferred(cps):
    """Ma giu glyph goc: khong phai PUA, nho nhat."""
    return sorted(cps, key=lambda c: (_is_pua(c), c))[0]


def shared_glyph_codepoints(font):
    """{glyph: [cp...]} cho moi glyph co >= 2 ma Unicode (fontTools TTFont)."""
    inv = {}
    for cp, g in font.getBestCmap().items():
        inv.setdefault(g, []).append(cp)
    return {g: sorted(cps) for g, cps in inv.items() if len(cps) > 1}


def _cache_dir():
    """Thu muc cache THEO NGUOI DUNG (khong bao gio canh exe): ban sao font
    Windows khong duoc lot vao thu muc app/ZIP phat hanh (font Microsoft
    khong duoc phan phoi lai) va thu muc Program Files co the khong ghi duoc."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".cache")
    for d in (
        os.path.join(base, "SachDichPro", "font_cache"),
        os.path.join(tempfile.gettempdir(), "sachdich_font_cache"),
    ):
        try:
            os.makedirs(d, exist_ok=True)
            if os.access(d, os.W_OK):
                return d
        except OSError:
            continue
    raise OSError("khong co thu muc cache font ghi duoc")


def _cache_name(path):
    st = os.stat(path)
    key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{FIX_VERSION}"
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    stem = os.path.splitext(os.path.basename(path))[0]
    return f"{stem}-u{h}.ttf"


def unshare_glyphs(src, dst):
    """Ghi ban sao font ``src`` vao ``dst`` voi moi ma Unicode 1 glyph
    rieng. Tra ve so glyph da them (0 = font khong co glyph dung chung,
    KHONG ghi file)."""
    from fontTools.ttLib import TTFont

    font = TTFont(src, lazy=False)
    if "glyf" not in font:  # font CFF (.otf): khong ho tro, giu nguyen
        return 0
    shared = shared_glyph_codepoints(font)
    if not shared:
        return 0
    order = list(font.getGlyphOrder())
    glyf = font["glyf"]
    hmtx = font["hmtx"]
    vmtx = font["vmtx"] if "vmtx" in font else None
    remap = {}  # cp -> ten glyph moi
    for g, cps in shared.items():
        keep = _preferred(cps)
        for cp in cps:
            if cp == keep:
                continue
            new = f"{g}.u{cp:04X}"
            n = 1
            while new in glyf.glyphs or new in remap.values():
                new = f"{g}.u{cp:04X}.{n}"
                n += 1
            glyf.glyphs[new] = copy.deepcopy(glyf[g])
            hmtx.metrics[new] = hmtx.metrics[g]
            if vmtx is not None and g in vmtx.metrics:
                vmtx.metrics[new] = vmtx.metrics[g]
            order.append(new)
            remap[cp] = new
    font.setGlyphOrder(order)
    glyf.glyphOrder = order
    for sub in font["cmap"].tables:
        if not sub.isUnicode():
            continue
        for cp, new in remap.items():
            if cp in sub.cmap and (sub.format != 4 or cp <= 0xFFFF):
                sub.cmap[cp] = new
    if "post" in font and font["post"].formatType == 2.0:
        font["post"].extraNames = []
        font["post"].mapping = {}
    for tag in _DROP_TABLES:
        if tag in font:
            del font[tag]
    font["maxp"].numGlyphs = len(order)
    tmp = dst + f".{os.getpid()}.tmp"
    font.save(tmp)
    os.replace(tmp, dst)
    return len(remap)


def clean_font_path(path):
    """Duong dan font dung de NHUNG PDF: ban sao da tach glyph dung chung
    (cache), hoac ``path`` goc neu font khong can sua / khong sua duoc.
    Khong bao gio lam app loi - loi thi ghi log canh bao va dung font goc."""
    if not path or not os.path.isfile(path):
        return path
    if not path.lower().endswith(".ttf"):  # .ttc/.otf: giu nguyen (khong ho tro)
        return path
    try:
        dst = os.path.join(_cache_dir(), _cache_name(path))
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            return dst
        # PERF: font KHONG can sua cung nho lai (file danh dau rong, khoa gom
        # duong dan + kich thuoc + mtime + FIX_VERSION nhu ban sao) -> moi lan mo
        # app khong phai nap lai ca font bang fontTools (~0,2-0,4 s/font).
        same = dst + ".same"
        if os.path.isfile(same):
            return path
        n = unshare_glyphs(path, dst)
        if n == 0:
            try:
                with open(same, "w", encoding="ascii") as f:
                    f.write("0")
            except OSError:
                pass
            return path
        log.info("fontfix: %s -> %s (%d glyph rieng)", path, dst, n)
        return dst
    except Exception as e:  # noqa: BLE001
        log.warning(
            "fontfix: khong tach duoc glyph dung chung cho %s (%s: %s) - dung font goc; "
            "dau cach/gach noi trong PDF xuat co the trich xuat sai",
            path,
            type(e).__name__,
            e,
        )
        return path
