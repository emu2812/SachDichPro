"""PICON (1.6.8) Excel: anh co chu trong .xlsx -> ve ban dich len anh (mac dinh BAT); khong ve duoc -> anh giu nguyen
+ ban dich ghi vao TRANG TINH MOI to vang (khong che o du lieu nao); moi phan cu giu nguyen byte. HAM THAT:
office.translate_office (Translator that, chi lop mang thay bang "Google gia"), picture_text.redraw (Tesseract that).
Chay: OMP_THREAD_LIMIT=1 python tests/test_picon_xlsx.py ; SD_SRC=<cay truoc PICON> -> phai FAIL."""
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

from app import office as O  # noqa: E402
from app import translator as T  # noqa: E402

R = []
TMP = tempfile.mkdtemp(prefix="picon_xl_")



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
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


def font(px):
    for f in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def label_png(t):
    im = Image.new("RGB", (900, 220), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 20, 200, 200], outline=(0, 90, 160), width=6)
    d.text((240, 80), t, font=font(44), fill="black")
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


MAP = {"Lymphocyte activation": "Hoạt hóa lympho", "Mast cell": "Tế bào mast"}


def make_tr():
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
          "specialty": "general", "libretranslate_url": "", "offline_only": False,
          "offline_fallback_policy": "wait", "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        k = text.strip()
        if k in MAP:
            return MAP[k] + (" rất rất dài thêm nhiều chữ nữa cho tràn khung hình" * 4 if k == "Mast cell" else "")
        return "[vi] " + text

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    return tr


def build(path):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XI

    wb = Workbook()
    ws = wb.active
    ws.title = "Bang 1"
    for r in range(1, 30):
        ws.cell(r, 1, f"Row {r} value")
        ws.cell(r, 2, r * 10)
    for t, anc in (("Lymphocyte activation", "D2"), ("Mast cell", "D16")):
        p = os.path.join(TMP, t.replace(" ", "_") + ".png")
        open(p, "wb").write(label_png(t))
        im = XI(p)
        im.width, im.height = 450, 110
        ws.add_image(im, anc)
    wb.save(path)


src = os.path.join(TMP, "pics.xlsx")
build(src)
dst = os.path.join(TMP, "pics-vi.xlsx")
rep = O.translate_office(src, dst, make_tr(), {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"})
with zipfile.ZipFile(src) as z:
    s_parts = {n: z.read(n) for n in z.namelist()}
with zipfile.ZipFile(dst) as z:
    d_parts = {n: z.read(n) for n in z.namelist()}
    bad = z.testzip()
med = sorted(n for n in s_parts if "/media/" in n)
changed = [n for n in med if d_parts.get(n) != s_parts[n]]
hl = [n for n in med if only_highlight(s_parts[n], d_parts[n])]
check("X1 xlsx: 1 anh ve ban dich (Lymphocyte), 1 anh KHONG ve lai + chu goc to vang (Mast cell qua dai)",
      len(med) == 2 and len(changed) == 2 and len(hl) == 1 and rep.get("pictures_redrawn") == 1,
      (med, changed, hl, rep.get("pictures_redrawn")))
from openpyxl import load_workbook  # noqa: E402

wb = load_workbook(dst)
names = wb.sheetnames
check("X2 co trang tinh moi 'SachDich - chữ trong ảnh' o CUOI so", names[-1].startswith("SachDich"), names)
if names[-1].startswith("SachDich"):
    ws = wb[names[-1]]
    vals = [[c.value for c in row] for row in ws.iter_rows()]
    hit = [v for v in vals[1:] if v and "Tế bào mast" in str(v[2])]
    check("X3 trang tinh moi chua ban dich 'Tế bào mast' + ten trang tinh chua anh 'Bang 1'",
          hit and hit[0][1] == "Bang 1", vals)
    fill = ws.cell(2, 3).fill
    check("X4 o ban dich TO VANG (FFFF00)", fill is not None and fill.fgColor is not None
          and str(fill.fgColor.rgb).upper().endswith("FFFF00"), getattr(fill.fgColor, "rgb", None))
check("X5 file dich van du 2 anh (khong mat anh)", len([n for n in d_parts if "/media/" in n]) == 2,
      [n for n in d_parts if "/media/" in n])
keep_same = [n for n in s_parts if n not in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml",
                                            "[Content_Types].xml") and "/media/" not in n
             and not n.startswith("xl/worksheets/sheet1") and not n.startswith("xl/sharedStrings")
             and not n.startswith("docProps")]
def _canon(b):
    from lxml import etree

    try:
        return etree.tostring(etree.fromstring(b), method="c14n")
    except Exception:  # noqa: BLE001 - khong phai XML -> so byte
        return b


# so voi CHINH app khi TAT ve len anh (vd mo ta thay the 'descr' cua anh da duoc dich tu truoc - khong phai PICON)
off = os.path.join(TMP, "pics-off.xlsx")
O.translate_office(src, off, make_tr(), {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general",
                                        "picture_text_redraw": False})
with zipfile.ZipFile(off) as z:
    o_parts = {n: z.read(n) for n in z.namelist()}
s_parts_cmp = o_parts
diff = [n for n in keep_same if _canon(d_parts.get(n, b"")) != _canon(o_parts.get(n, b""))]
def _first_diff(n):
    a, b = _canon(s_parts_cmp.get(n, b"")).decode("utf-8", "replace"), _canon(d_parts.get(n, b"")).decode("utf-8", "replace")
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
    return n, a[max(0, i - 80):i + 120], "|||", b[max(0, i - 80):i + 120]


check("X6 cac phan khac (drawing, rels trang tinh...) GIONG HET ban TAT ve len anh (XML c14n)", not diff, [_first_diff(n) for n in diff])
check("X7 file xlsx dich mo lai duoc (zip + openpyxl)", bad is None)
ws_ = [w for w in rep.get("warnings") or [] if "trang tính" in w and "ảnh" in w]
check("X8 canh bao cho nguoi dung ghi ro trang tinh moi", bool(ws_), rep.get("warnings"))
from app import warn_i18n as W  # noqa: E402

if ws_:
    check("X9 canh bao co ban en / fr", "sheet" in W.for_user(ws_[0], "en") and "feuille" in W.for_user(ws_[0], "fr"),
          (W.for_user(ws_[0], "en"), W.for_user(ws_[0], "fr")))
# cell du lieu goc khong bi che: khong them hinh/drawing moi nao
dr = [n for n in d_parts if n.startswith("xl/drawings/") and n not in s_parts]
check("X10 khong them hinh noi nao len trang tinh goc (khong che o du lieu)", not dr, dr)

bad_ = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad_)} pass, {len(bad_)} fail")
sys.exit(1 if bad_ else 0)
