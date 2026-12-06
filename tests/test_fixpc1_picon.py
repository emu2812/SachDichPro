"""FIX-PC1 (1.6.8; loi PC-3 tim tren file THAT cua user 2026-12-04, chu trong anh). HAM THAT: picture_text.redraw,
office.translate_office (Tesseract that, mac dinh that); chi lop mang thay bang "Google gia".
(a) ck1 image11 / u6 image32: net ve (te bao ve tay, hat bat mau) bi OCR doc thanh 'chu' ("o O", conf thap) -> o VANG
    DAC ve de len hinh. Phai: dong khong giong chu that -> khong dich / khong to; cho vang nam giua net ve -> KHONG to len
    anh (ghi ngoai anh). Do: pixel vang moi + pixel thay doi trong vung net ve = 0.
(b) ck1 image13: anh RGBA DUC (alpha 255 het) -> net chu goc da xoa bi khoet alpha = 0 -> Word/PowerPoint hien bong ma
    chu goc; chu moi nho hon chu goc. Phai: 0 pixel bi khoet, ghep len nen tim khong con net chu goc, chu moi (bo dau)
    cao = net chu goc (+-2 px).
(d) u1.pptx: anh nen dung chung 6 trang chieu, khong vua -> ghi chu lap o CA 6 trang. Phai: 1 ghi chu (trang dau) + ke
    cac trang khac; canh bao co ban en/fr.
Chay: OMP_THREAD_LIMIT=1 python tests/test_fixpc1_picon.py ; SD_SRC=<cay truoc FIX-PC1> -> phai FAIL."""
import io
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import office as O  # noqa: E402
from app import picture_text as PX  # noqa: E402
from app import translator as T  # noqa: E402

R = []
TMP = tempfile.mkdtemp(prefix="fixpc1_picon_")


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


def font(px):
    for f in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


# ------------------------------------------------------------------ (b) anh RGBA DUC
BG = (235, 240, 250)
im = Image.new("RGBA", (900, 300), BG + (255,))
d = ImageDraw.Draw(im)
d.ellipse([380, 120, 520, 260], outline=(200, 30, 30, 255), width=6)
d.text((80, 40), "Selectin", font=font(30), fill=(20, 20, 20, 255))
d.text((600, 60), "Integrin", font=font(30), fill=(20, 20, 20, 255))
# V168-NEXT-1 (d): 'Chọn lọc' chi VUA khung 'Selectin' voi DejaVu (VM); tren PC (Arial) rong hon khung 21 % -> app thu nho
# DUNG (quyet dinh user 01/12: thu nho cho vua, chu nho khong la loi) -> B5 do sai. Dung ban dich NGAN vua khung o MOI phong
# chu ('Chọn', co net 'h' cao nhu 'S'; 'Tích' cho dong kia - app dat CUNG co cho cac dong cung co, 1 dong phai thu nho thi
# ca anh nho theo) de B5 do dung dieu no can do: chu moi VUA khung phai CUNG CO chu goc.
TRB = {"Selectin": "Chọn", "Integrin": "Tích"}  # ca 2 dong VUA khung (app dung CHUNG co cho moi dong cung co)
new, info = PX.redraw(png(im), lambda t: TRB.get(t.strip(), t), None, dst="vi", src="en")
check("B1 anh RGBA duc co chu -> ve lai duoc", new is not None, info)
if new is not None:
    n = np.asarray(Image.open(io.BytesIO(new)).convert("RGBA"))
    holes = int((n[..., 3] < 255).sum())
    check("B2 0 pixel bi khoet alpha tren anh DUC (bong ma khi ghep len nen)", holes == 0, holes)
    comp = Image.new("RGB", im.size, (150, 110, 230))
    comp.paste(Image.fromarray(n), (0, 0), Image.fromarray(n))
    c = np.asarray(comp).astype(int)
    purple = ((np.abs(c - np.array([150, 110, 230])).sum(axis=2)) < 30).sum()
    check("B3 ghep len nen TIM: khong con pixel tim xuyen qua (bong ma chu goc)", int(purple) == 0, int(purple))
    import pytesseract

    t2 = pytesseract.image_to_string(comp, lang="vie+eng")
    check("B4 doc lai: co ban dich, khong con 'Selectin'/'Integrin'",
          "Selectin" not in t2 and "Integrin" not in t2 and any(w in t2 for w in ("Chọn", "Tích", "Chon", "Tich", "lọc", "hợp")), t2[:120])

    def base_h(a, box, bg):
        x0, y0, x1, y1 = box
        m = np.abs(a[y0:y1, x0:x1, :3].astype(int) - np.array(bg)).sum(axis=2) > 150
        ys = np.where(m.any(axis=1))[0]
        return (int(ys[0]), int(ys[-1])) if len(ys) else (0, 0)

    o = np.asarray(im)
    # chieu cao chu KHONG dau: dinh 'h'/'l' (Chon loc) vs dinh 'S'/'l' (Selectin); day = day chu (khong tinh dau duoi)
    t0, b0 = base_h(o, (70, 25, 330, 95), BG)
    t1, _b1 = base_h(n, (70, 25, 330, 95), BG)
    check("B5 co chu moi khop chu goc: dinh chu moi lech dinh chu goc <= 3 px (truoc: chu moi nho hon)",
          abs(t1 - t0) <= 3, (t0, t1))

# ------------------------------------------------------------------ (a) net ve doc thanh 'chu'
cell = Image.new("RGB", (600, 400), "white")
d = ImageDraw.Draw(cell)
for k in range(6):  # te bao ve tay (net do day)
    d.ellipse([60 + 80 * k, 140, 120 + 80 * k, 200], outline=(200, 20, 20), width=5)
d.text((60, 30), "Mast cell", font=font(36), fill=(0, 0, 0))
cell_b = png(cell)
_orig_ocr = PX.ocr_lines_checked
NOISE = {"text": "o O", "bbox": (140, 145, 200, 195), "words": [("o", 71.0), ("O", 64.0)]}
WORD_ON = {"text": "Cell", "bbox": (220, 150, 280, 192), "words": [("Cell", 55.0)]}  # chu that nam GIUA net ve, nghi ngo


def fake_ocr(rgb, src, settings):
    real = [L for L in _orig_ocr(rgb, src, settings) if "Mast" in L["text"]]
    return real + [dict(NOISE), dict(WORD_ON)]


PX.ocr_lines_checked = fake_ocr
try:
    new2, info2 = PX.redraw(cell_b, lambda t: {"Mast cell": "Tế bào mast", "Cell": "Cell"}.get(t.strip(), t),
                            lambda s, t: True, dst="vi", src="en")
finally:
    PX.ocr_lines_checked = _orig_ocr
check("A1 anh co chu that -> van ve lai ban dich", new2 is not None, info2)
if new2 is not None:
    a0 = np.asarray(cell).astype(int)
    a1 = np.asarray(Image.open(io.BytesIO(new2)).convert("RGB")).astype(int)
    strokes = np.zeros(a0.shape[:2], bool)
    strokes[135:205, 50:540] = True  # vung te bao (net ve)
    yel = (a1[..., 0] > 200) & (a1[..., 1] > 200) & (a1[..., 2] < 90)
    chg = (a0 != a1).any(axis=2)
    check("A2 0 pixel vang tren vung net ve", int((yel & strokes).sum()) == 0, int((yel & strokes).sum()))
    check("A3 0 pixel thay doi tren vung net ve (khong xoa/ve chong hinh)", int((chg & strokes).sum()) == 0,
          int((chg & strokes).sum()))
    check("A4 dong nhieu 'o O' bi bo (noise_lines >= 1), dong 'Cell' nghi ngo -> vang NGOAI anh",
          int(info2.get("noise_lines") or 0) >= 1 and any(a == "Cell" for a, _b in info2.get("yellow_outside") or ()),
          {k: info2.get(k) for k in ("noise_lines", "yellow_outside")})
check("A5 is_text_like: 'o O' (conf 71) = khong phai chu; 'Mast cell' = chu",
      hasattr(PX, "is_text_like") and not PX.is_text_like(NOISE, cell)
      and PX.is_text_like({"text": "Mast cell", "bbox": (60, 30, 230, 70), "words": [("Mast", 95.0), ("cell", 95.0)]},
                          cell))

# ------------------------------------------------------------------ (d) anh dung chung nhieu trang chieu -> 1 ghi chu
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

lab = Image.new("RGB", (900, 260), "white")
ImageDraw.Draw(lab).text((40, 90), "Mast cell", font=font(44), fill=(0, 0, 0))
lab_b = png(lab)
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
for _k in range(6):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_picture(io.BytesIO(lab_b), 0, 0, prs.slide_width, prs.slide_height)  # kin trang -> khong con cho
pp = os.path.join(TMP, "u1like.pptx")
prs.save(pp)
st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
      "specialty": "general", "libretranslate_url": "", "offline_only": False, "offline_fallback_policy": "wait",
      "translate_mode": "online_only"}
tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))


def raw(text, src, dst):
    tr.last_provider = "google"
    return "Tế bào mast" + " rất rất dài thêm nhiều chữ nữa cho tràn khung hình" * 4 if "Mast" in text else "[vi] " + text


tr.translate_raw = raw
tr._online_possible = lambda: True
pd = os.path.join(TMP, "u1like-vi.pptx")
rep = O.translate_office(pp, pd, tr, {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"})
prs2 = Presentation(pd)
with_note = [i + 1 for i, s in enumerate(prs2.slides)
             if s.has_notes_slide and "[SachDich]" in s.notes_slide.notes_text_frame.text]
check("D1 anh dung chung 6 trang chieu, khong con cho -> ghi chu CHI o 1 trang chieu (trang 1)", with_note == [1],
      with_note)
nt = prs2.slides[0].notes_slide.notes_text_frame.text if with_note else ""
check("D2 ghi chu ke cac trang chieu khac co anh (2, 3, 4, 5, 6)", "2, 3, 4, 5, 6" in nt, nt[:200])
ws = [w for w in rep.get("warnings") or [] if "ghi chú" in w]
check("D3 canh bao 1 lan, noi ro trang 1 va trang 2-6", len(ws) == 1 and "trang chiếu 1" in ws[0] and "2, 3, 4, 5, 6"
      in ws[0], ws)
from app import warn_i18n as WI  # noqa: E402

check("D4 chuoi moi co ban vi/en/fr", all(k in WI.TEMPLATES and all(WI.TEMPLATES[k].get(L) for L in ("vi", "en", "fr"))
                                          for k in ("pc_pic_note_shared", "pc_pic_note_also", "pc_pic_yellow_out")))

bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)}/{len(R)} OK")
sys.exit(1 if bad else 0)
