"""1.6.8.1 R0 CUOI (user 2026-12-07 11:09 "xuat chinh dang ma up len, khong duoc moi sang pdf"):
file ANH -> ANH DICH CUNG DINH DANG (ban dich ve len anh qua duong trang scan THAT); PDF chi du phong.
Goi HAM THAT translate_pdf_layout (Tesseract that; Lens tat boi _isolate) + Translator that (Google gia o worker).
  I1 user chon PDF (dst .pdf) -> PDF 1 trang, kich thuoc trang = px*72/dpi
  I2 PDF co ban dich tieng Viet (chu goc khong con hien)
  I3 khong ghi gi canh anh goc ngoai ban dich (file boc / PDF trung gian nam trong du lieu app)
  I4 MAC DINH (dst .png) -> giao ANH .png dung so diem anh goc, chu da doi (ve ban dich), KHONG giao PDF
  I5 chay lai -> anh dich ten moi "(2)", khong ghi de
  I6 TIFF 2 khung -> preferred_ext = .pdf; xin .tif -> du phong PDF 2 trang + dong ly do
  I7 JPEG khong DPI -> rong trang A4 (8,27 in); JPEG RGB giu NGUYEN byte trong PDF boc
  I8 khoa Lens cua trang PDF boc = khoa cua anh goc (khong gui Lens lan 2)
  I9 so lieu / lieu luong giu dung ("500 mg", "2.5")
  I10 LUONG THAT: viec nang cap ghi src = ANH GOC (khong phai PDF boc), extra_img = anh da giao;
      upgrade_job ve lai dung anh do, khong de rac; user da sua anh -> khong dong vao
  I11 Office: "Luu them PDF" MAC DINH TAT (config)
Chay: python tests/test_v1681_img.py   (SD_SRC=<cay 1.6.8 / ban 09:xx> -> FAIL)
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, SRC)
import shutil  # noqa: E402
import tempfile  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


VI = {
    "the patient received": "Bệnh nhân được dùng 500 mg amoxicillin mỗi ngày.",
    "fever lasted": "Sốt kéo dài 2.5 ngày rồi giảm hẳn.",
}


class W:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        out = []
        for x in text.split("\n"):
            k = x.strip().lower()
            hit = next((v for kk, v in VI.items() if kk in k), None)
            out.append(hit if hit else x)
        return "\n".join(out)

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google", "medical_glossary": True}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


def font(sz):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def page_img(w=2480, h=1200, lines=("The patient received 500 mg amoxicillin daily.",
                                     "The fever lasted 2.5 days and then subsided.")):
    im = Image.new("RGB", (w, h), "white")
    dr = ImageDraw.Draw(im)
    f = font(int(w / 2480 * 50))
    y = int(h * 0.15)
    for t in lines:
        dr.text((int(w * 0.08), y), t, fill="black", font=f)
        y += int(w / 2480 * 120)
    return im


TESS = shutil.which("tesseract") or (r"C:\SachDichTest\tesseract\tesseract.exe"
                                     if os.path.exists(r"C:\SachDichTest\tesseract\tesseract.exe") else None)
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "ocr_mode": "auto", "ocr_dpi": 300}
D = tempfile.mkdtemp(prefix="v1681img_")
S = os.path.join(D, "src")
O = os.path.join(D, "out")
os.makedirs(S)
os.makedirs(O)
png = os.path.join(S, "scan1.png")
page_img().save(png, dpi=(300, 300))
before_src = sorted(os.listdir(S))
dst = os.path.join(O, "scan1-vi.pdf")
rep = None
try:
    rep = PT.translate_pdf_layout(png, dst, mk_tr(), dict(OPTS), TESS)
except Exception as e:  # noqa: BLE001
    print("  loi:", type(e).__name__, str(e)[:200])
ok_pdf = os.path.isfile(dst)
check("I1a anh PNG -> co file PDF dich", ok_pdf, rep and rep.get("status"))
txt = ""
if ok_pdf:
    d = fitz.open(dst)
    r = d[0].rect
    check("I1b 1 trang, kich thuoc = px*72/dpi (595.2 x 288)", len(d) == 1 and abs(r.width - 595.2) < 1 and abs(r.height - 288) < 1,
          (len(d), r))
    txt = " ".join(d[0].get_text("text").split())
    d.close()
print("  text:", txt[:300])
check("I2a co ban dich tieng Viet", "Bệnh nhân" in txt and "Sốt kéo dài" in txt, txt[:200])
check("I2b chu goc khong con hien (khong lo goc)", "The patient received" not in txt, txt[:200])
check("I9 so lieu / lieu luong giu dung", "500 mg" in txt and "2.5" in txt, txt[:200])
check("I3 khong ghi gi canh anh goc", sorted(os.listdir(S)) == before_src, os.listdir(S))
check("I1c user chon PDF -> khong kem anh", not (rep or {}).get("image_output") and sorted(os.listdir(O)) == ["scan1-vi.pdf"],
      os.listdir(O))
O3 = os.path.join(D, "out3")
os.makedirs(O3)
dpng = os.path.join(O3, "scan1-vi.png")
rep4 = {}
try:
    rep4 = PT.translate_pdf_layout(png, dpng, mk_tr(), dict(OPTS), TESS) or {}
except Exception as e:  # noqa: BLE001
    print("  loi4:", type(e).__name__, str(e)[:200])
io1 = rep4.get("output_path")
check("I4a mac dinh: giao ANH .png (output_path)", io1 == dpng and os.path.isfile(dpng), io1)
check("I4b khong giao PDF canh anh dich", sorted(os.listdir(O3)) == ["scan1-vi.png"], os.listdir(O3))
try:
    _ok_img = Image.open(dpng).size is not None if os.path.isfile(dpng) else False
except Exception:  # noqa: BLE001 - vd file PDF dat ten .png (ban cu)
    _ok_img = False
check("I4h file giao la ANH that (PIL mo duoc)", _ok_img)
if _ok_img:
    with Image.open(dpng) as a, Image.open(png) as b:
        check("I4c anh dich dung so diem anh goc", a.size == b.size, (a.size, b.size))
        from PIL import ImageChops

        check("I4d chu tren anh da doi (ve ban dich)", ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is not None)
ip = rep4.get("image_pdf_internal") or ""
t4 = " ".join(fitz.open(ip)[0].get_text("text").split()) if os.path.isfile(ip) else ""
check("I4e ban ve len anh = ban dich tieng Viet, so lieu dung", "Bệnh nhân" in t4 and "500 mg" in t4 and "2.5" in t4, t4[:200])
check("I4f PDF trung gian nam trong du lieu app", bool(ip) and C.BASE_DIR in ip and os.path.dirname(ip) != O3, ip)
try:
    from app import image_pdf as IP0

    check("I4g preferred_ext png/jpg = duoi goc", IP0.preferred_ext(png) == ".png", IP0.preferred_ext(png))
except Exception as e:  # noqa: BLE001
    check("I4g preferred_ext", False, repr(e))
io2 = None
try:
    io2 = PT.translate_pdf_layout(png, os.path.join(O3, "scan1-vi (2).png"), mk_tr(), dict(OPTS), TESS).get("output_path")
except Exception as e:  # noqa: BLE001
    print("  loi2:", e)
check("I5 chay lai -> anh dich ten moi, khong ghi de", bool(io2) and io2 != io1 and os.path.isfile(io1 or "")
      and os.path.isfile(io2 or ""), (io1, io2))
# I6 TIFF 2 khung
tif = os.path.join(S, "two.tif")
a, b = page_img(1240, 600), page_img(1240, 600, lines=("The fever lasted 2.5 days and then subsided.",))
a.save(tif, save_all=True, append_images=[b], dpi=(150, 150))
rep3, n3 = {}, 0
try:
    from app import image_pdf as IP1

    check("I6a TIFF nhieu khung -> preferred_ext .pdf", IP1.preferred_ext(tif) == ".pdf", IP1.preferred_ext(tif))
    rep3 = PT.translate_pdf_layout(tif, os.path.join(O, "two-vi.tif"), mk_tr(), dict(OPTS), TESS) or {}
    op3 = rep3.get("output_path") or ""
    n3 = len(fitz.open(op3)) if op3.endswith(".pdf") and os.path.isfile(op3) else 0
except Exception as e:  # noqa: BLE001
    print("  loi3:", e)
check("I6b xin .tif nhieu khung -> du phong PDF 2 trang", n3 == 2 and not os.path.exists(os.path.join(O, "two-vi.tif")), (n3, rep3.get("output_path")))
check("I6c co dong ly do du phong PDF", any("PDF thay thế" in str(w) or "PDF instead" in str(w) for w in rep3.get("warnings") or ()),
      rep3.get("warnings"))
# I7 JPEG khong DPI
jpg = os.path.join(S, "nodpi.jpg")
page_img(1654, 800).save(jpg, quality=90)
try:
    from app import image_pdf as IP

    wp = IP.wrap_image(jpg)
    wd = fitz.open(wp)
    check("I7a JPEG khong DPI -> rong trang A4 8,27 in", abs(wd[0].rect.width - 8.27 * 72) < 1, wd[0].rect)
    imgs = wd[0].get_images(full=True)
    raw = wd.extract_image(imgs[0][0])["image"] if imgs else b""
    check("I7b JPEG RGB giu nguyen byte trong PDF boc", raw == open(jpg, "rb").read(), len(raw))
    check("I7c file boc nam trong du lieu app, khong canh anh", os.path.dirname(wp) != S and C.BASE_DIR in wp, wp)
    from app import ocr_lens as L

    with L.alias(wp, jpg):
        k1 = L.page_key((wp, 0)).key
    k2 = L.page_key((jpg, 0)).key
    check("I8 khoa Lens trang boc = khoa anh goc", k1 == k2 and k1 is not None, (k1, k2))
    from app import ocr_engine as OE

    big = os.path.join(S, "p668.png")
    Image.new("L", (4488, 6377), 255).save(big, dpi=(668, 668))
    _bd = fitz.open(IP.wrap_image(big))
    _od = OE.scan_ocr_dpi(_bd[0], 300)
    _bd.close()
    check("I12 anh 668 dpi -> trang doc OCR/Lens dung 668 dpi (khong tut 667 vi so thuc)", _od == 668, _od)
except Exception as e:  # noqa: BLE001
    check("I7/I8 image_pdf co trong cay", False, repr(e))
# I10 nang cap online cua file ANH - LUONG THAT (viec do translate_image_layout tu ghi)
try:
    from app import online_policy as OPL

    _pb = OPL.pending_blocks
    for edited in (False, True):
        O2 = os.path.join(D, "up%d" % edited)
        os.makedirs(O2)
        d2 = os.path.join(O2, "scan1-vi.png")
        OPL.pending_blocks = lambda r: 1  # gia: con 1 doan cho Google (luong ghi viec la THAT)
        try:
            r0 = PT.translate_pdf_layout(png, d2, mk_tr(), dict(OPTS), TESS)
        finally:
            OPL.pending_blocks = _pb
        store = OPL.PendingUpgrades()
        jobs = store.list(include_offline_only=True)
        mine = [j for j in jobs if os.path.abspath(j.get("extra_img") or "") == os.path.abspath(d2)]
        wraps = [j for j in jobs if str(j.get("src", "")).lower().endswith(".pdf")]
        if not edited:
            check("I10a viec nang cap: src = ANH GOC, extra_img = anh da giao", len(mine) == 1 and
                  os.path.abspath(mine[0]["src"]) == os.path.abspath(png), [(j.get("src"), j.get("extra_img")) for j in jobs])
            check("I10b khong co viec mang src = PDF boc", not wraps, [j.get("src") for j in wraps])
        if not mine:
            check("I10 co viec de nang cap", False, jobs)
            break
        job = mine[0]
        if edited:
            Image.new("RGB", (10, 10), "red").save(d2)
        h0 = open(d2, "rb").read()
        os.utime(d2, (1, 1))
        n, r1 = OPL.upgrade_job(mk_tr(), job, TESS)
        files = sorted(os.listdir(O2))
        if not edited:
            check("I10c nang cap anh: khong de file rac, ve lai dung anh", n > 0 and files == ["scan1-vi.png"]
                  and os.path.getmtime(d2) > 1 and (r1 or {}).get("image_output") == d2, (n, files, (r1 or {}).get("image_output")))
        else:
            check("I10d user da sua anh dich -> khong dong vao", n > 0 and files == ["scan1-vi.png"] and open(d2, "rb").read() == h0
                  and os.path.getmtime(d2) == 1, (n, files))
        for j in store.list(include_offline_only=True):
            store.remove(OPL._job_key(j["dst"]))
except Exception as e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    check("I10 nang cap anh chay duoc", False, repr(e))
check("I11 'Luu them PDF' cua Office mac dinh TAT", C.DEFAULT_SETTINGS.get("office_pdf") is False if hasattr(C, "DEFAULT_SETTINGS")
      else False, getattr(C, "DEFAULT_SETTINGS", {}).get("office_pdf"))
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
