"""PREP-6 (1.6.8) N-A/N-B: dem chu trong anh + ve ban dich len anh (MAC DINH BAT tu PICON 2026-12-04) - HAM THAT.
- tools/count_picture_text.py: PNG trong suot co chu trong docx -> dem > 0; anh trang -> 0; PDF: nhan RASTER dem,
  nhan VECTOR (lop chu) khong dem.
- office.translate_office (Translator that, chi lop mang thay bang "Google gia"): tat tay -> anh GIU NGUYEN BYTE;
  mac dinh / bat picture_text_redraw -> anh doi, cung kich thuoc, giu alpha ngoai khung chu, OCR lai thay ban dich;
  ban dich qua dai (khong vua khung) -> anh giu nguyen + doan chu thich TO VANG ngay sau anh.
Chay: python tests/test_na_picture_text.py ; SD_SRC=<cay 1.6.7> ... phai FAIL."""
import io
import os
import sys
import tempfile
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import office as O  # noqa: E402
from app import translator as T  # noqa: E402

R = []
TMP = tempfile.mkdtemp(prefix="na_pic_")



def only_highlight(b0, b1):
    """PICON: anh GIU NGUYEN (khong ve lai) + chu goc to vang: R,G moi pixel y het goc; pixel doi chi co B = 0; co doi."""
    import numpy as _np
    from PIL import Image as _I

    def _w(b):  # ghep len nen trang (anh trong suot) - nhu khi hien trong Word/PowerPoint
        im = _I.open(io.BytesIO(b)).convert("RGBA")
        bg = _I.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return _np.asarray(bg).astype(int)

    a0, a1 = _w(b0), _w(b1)
    if a0.shape != a1.shape:
        return False
    ch = (a0 != a1).any(axis=2)
    return bool(ch.any()) and bool((a0[..., :2] == a1[..., :2]).all()) and bool((a1[ch][:, 2] == 0).all())

def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


def font(px):
    for f in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def label_png(text, transparent=True, size=(900, 220)):
    im = Image.new("RGBA" if transparent else "RGB", size, (0, 0, 0, 0) if transparent else "white")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 20, 200, 200], outline=(0, 90, 160, 255), width=6)  # hinh ve (khong phai chu)
    d.text((240, 80), text, font=font(44), fill=(0, 0, 0, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def make_docx(path, png):
    from docx import Document
    from docx.shared import Inches

    d = Document()
    d.add_paragraph("The figure shows the cell.")
    d.add_picture(io.BytesIO(png), width=Inches(4))
    d.add_paragraph("End of section.")
    d.save(path)


def media(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if "/media/" in n}


# ---------------------------------------------------------------- dem (N-A/N-B)
try:
    sys.path.insert(0, os.path.join(SRC, "tools"))
    import count_picture_text as CP
except ImportError as e:
    CP = None
    check("C0 co tools/count_picture_text.py", False, e)
if CP:
    p1 = os.path.join(TMP, "has_text.docx")
    make_docx(p1, label_png("Lymphocyte activation"))
    rows = CP.count_office(p1)
    check("C1 docx PNG trong suot co chu -> dem > 0", rows and rows[0][3] >= 2, rows)
    p2 = os.path.join(TMP, "blank.docx")
    make_docx(p2, label_png(""))
    rows = CP.count_office(p2)
    check("C2 docx anh khong chu -> 0 tu", rows and rows[0][3] == 0, rows)
    import fitz

    d = fitz.open()
    pg = d.new_page()
    pg.insert_text((72, 60), "Body text of the page.", fontsize=11)
    pg.insert_image(fitz.Rect(72, 100, 472, 226), stream=label_png("Antigen receptor", transparent=False))
    pg2 = d.new_page()
    pg2.insert_text((72, 60), "Body text of the page.", fontsize=11)
    pg2.insert_image(fitz.Rect(72, 100, 472, 226), stream=label_png("", transparent=False))
    pg2.insert_text((260, 170), "Antigen receptor", fontsize=16)  # nhan VECTOR tren anh
    pp = os.path.join(TMP, "lab.pdf")
    d.save(pp)
    rows = CP.count_pdf(pp)
    r1 = [r for r in rows if r[1].startswith("trang 1")]
    r2 = [r for r in rows if r[1].startswith("trang 2")]
    check("C3 PDF nhan RASTER -> dem > 0", r1 and r1[0][3] >= 2, rows)
    check("C4 PDF nhan VECTOR tren anh -> khong dem (app da dich)", r2 and r2[0][3] == 0, rows)


# ---------------------------------------------------------------- ve len anh (Office)
MAP = {"Lymphocyte activation": "Hoạt hóa lympho"}


def make_tr(long_out=False):
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
          "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
          "offline_only": False, "offline_fallback_policy": "wait", "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        if text.strip() in MAP:
            return MAP[text.strip()] + (" rất rất dài thêm nhiều chữ nữa cho tràn khung" * 3 if long_out else "")
        return "[vi] " + text

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    return tr


def run(tag, on, long_out=False):
    src = os.path.join(TMP, tag + ".docx")
    make_docx(src, label_png("Lymphocyte activation"))
    dst = os.path.join(TMP, tag + "-vi.docx")
    opts = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}
    if on:
        opts["picture_text_redraw"] = True
    elif on is None:
        opts["picture_text_redraw"] = False
    rep = O.translate_office(src, dst, make_tr(long_out), opts)
    return src, dst, rep


check("D0 cai dat picture_text_redraw MAC DINH BAT (PICON, user 2026-12-04 07:42)",
      C.DEFAULT_SETTINGS.get("picture_text_redraw") is True, C.DEFAULT_SETTINGS.get("picture_text_redraw"))
src, dst, rep = run("off", False)
check("D1 mac dinh (opts KHONG co khoa) -> anh DA ve ban dich", media(src) != media(dst), rep.get("pictures_redrawn"))
src, dst, rep = run("offx", None)
check("D1b tat tay (picture_text_redraw=False) -> anh GIU NGUYEN BYTE", media(src) == media(dst), list(media(dst)))
src, dst, rep = run("on", True)
ms, md = media(src), media(dst)
nm = next(iter(ms), None)
check("D2 bat: anh da doi (ve ban dich)", nm and md.get(nm) and md[nm] != ms[nm], rep.get("pictures_redrawn"))
check("D3 report pictures_redrawn = 1", rep.get("pictures_redrawn") == 1, rep.get("pictures_redrawn"))
if nm and md.get(nm):
    a0, a1 = Image.open(io.BytesIO(ms[nm])), Image.open(io.BytesIO(md[nm]))
    if os.environ.get("NA_EYE"):  # anh de xem bang mat (nen xanh nhat de thay vung trong suot)
        for tag, a in (("goc", a0), ("vi", a1)):
            b = Image.new("RGB", a.size, (200, 200, 255))
            b.paste(a, mask=a.convert("RGBA").split()[-1])
            b.save(os.path.join(os.environ["NA_EYE"], f"eye_{tag}.png"))
    check("D4 cung kich thuoc anh", a0.size == a1.size, (a0.size, a1.size))
    check("D5 giu kenh alpha (anh trong suot)", a1.mode == "RGBA", a1.mode)
    if a1.mode == "RGBA":
        check("D6 goc anh (ngoai khung chu) van trong suot", a1.getpixel((890, 5))[3] == 0, a1.getpixel((890, 5)))
        # KS-8: o chu KHONG thanh hinh chu nhat trang duc: giua 2 chu ("khe") van trong suot
        A = __import__("numpy").asarray(a1.split()[-1])
        box = A[88:130, 244:740]
        check("D6b o chu khong thanh khoi duc (<= 40% pixel duc)", (box > 0).mean() <= 0.40, round(float((box > 0).mean()), 3))
        import numpy as _np
        rgb1 = _np.asarray(a1.convert("RGB")).astype(int)
        dark_rows = [y for y in range(a1.height) if ((rgb1[y].sum(axis=1) < 200) & (A[y] > 0)).sum() > 0]
        _ink0 = [y for y in range(a0.height) if ((_np.asarray(a0.convert("RGB")).astype(int)[y].sum(axis=1) < 200) & (_np.asarray(a0.split()[-1])[y] > 0))[240:].sum() > 0]
        _ink1 = [y for y in dark_rows if ((rgb1[y].sum(axis=1) < 200) & (A[y] > 0))[240:].sum() > 0]
        check("D6c muc chu moi nam TRONG khung dong goc +-3 px (khong lech, khong cat chan)",
              _ink1 and _ink0 and _ink1[0] >= _ink0[0] - 3 and _ink1[-1] <= _ink0[-1] + 3,
              (_ink0[:1] + _ink0[-1:], _ink1[:1] + _ink1[-1:]))
    import pytesseract

    from app import imageprep

    txt = pytesseract.image_to_string(imageprep.load_image(io.BytesIO(md[nm])), lang="vie")
    check("D7 OCR anh moi thay ban dich ('lympho'), khong con 'Lymphocyte'",
          "lympho" in txt.lower() and "Lymphocyte" not in txt, txt[:120])
    with zipfile.ZipFile(dst) as z:
        names_ok = sorted(z.namelist()) == sorted(zipfile.ZipFile(src).namelist())
    check("D8 cung danh sach phan trong file (vi tri/neo anh khong doi)", names_ok)
src, dst, rep = run("long", True, long_out=True)
ms, md = media(src), media(dst)
check("F1 ban dich khong vua khung -> anh KHONG ve lai, chi chu goc to vang (PICON)", len(ms) == 1 and all(only_highlight(ms[n], md[n]) for n in ms), rep.get("pictures_redrawn"))
from docx import Document  # noqa: E402

paras = [p for p in Document(dst).paragraphs]
cap = [p for p in paras if "Hoạt hóa lympho" in p.text]
check("F2 ... va co doan chu thich chua ban dich ngay sau anh", bool(cap), [p.text[:40] for p in paras])
if cap:
    hl = any(r.font.highlight_color is not None for r in cap[0].runs)
    check("F3 doan chu thich TO VANG", hl)
check("F4 canh bao cho nguoi dung", any("Chữ trong ảnh" in w for w in rep.get("warnings") or []), rep.get("warnings"))
from app import warn_i18n as W  # noqa: E402

w = next((w for w in rep.get("warnings") or [] if "Chữ trong ảnh" in w), "")
check("F5 canh bao co ban en khong con tieng Viet goc", w and "Text in picture" in W.for_user(w, "en"), W.for_user(w, "en"))

bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
