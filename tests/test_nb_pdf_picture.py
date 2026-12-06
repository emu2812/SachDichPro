"""PREP-7 (1.6.8 N-B; user 2026-12-03 14:03 "Sửa luôn trên ảnh ấy"): chu TRONG hinh raster cua PDF so -> ve
ban dich len chinh hinh. MAC DINH BAT tu PICON 2026-12-04 ("picture_text_redraw"). Ham THAT: translate_pdf_layout, picture_text.redraw
(Tesseract that), _apply_flag_marks. Chi thay bo dich (khong mang).
Chay: OMP_THREAD_LIMIT=1 python tests/test_nb_pdf_picture.py ; SD_SRC=<cay cu> -> phai FAIL."""
import hashlib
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
import fitz  # noqa: E402
import numpy as np  # noqa: E402
import pytesseract  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


VI = {"Lymph node": "Hạch bạch huyết", "Bone marrow": "Tủy xương", "Spleen": "Lách",
      "Thymus gland": "Tuyến ức của người lớn và trẻ em ở mọi lứa tuổi rất dài dòng",
      "Tonsil tissue": "Mô amidan"}
CALLS = []


class Tr:
    offline_count = 0
    last_was_offline = False
    last_needs_review = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        CALLS.append(t)
        k = " ".join(t.split())
        self.last_needs_review = k == "Tonsil tissue"  # bo dich bao "can kiem tra" -> dong do phai VANG
        if k in VI:
            return VI[k]
        if "immune" in t:
            return "Hệ miễn dịch bảo vệ cơ thể chống lại vi khuẩn."
        return "Bản dịch: " + t

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


def font(px):
    for n in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(n, px)
        except OSError:
            pass
    raise SystemExit("thieu DejaVuSans")


def png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def label_img(lines, size=(640, 260), mode="RGB", px=44):
    bg = (255, 255, 255) if mode == "RGB" else (0, 0, 0, 0)
    im = Image.new(mode, size, bg)
    d = ImageDraw.Draw(im)
    d.rectangle([5, 5, size[0] - 6, size[1] - 6], outline=(0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0), width=3)
    y = 30
    for t in lines:
        d.text((40, y), t, font=font(px), fill=(0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0))
        y += px + 40
    return im


rng = np.random.default_rng(7)
photo = Image.fromarray((rng.random((240, 320, 3)) * 255).astype("uint8"), "RGB")
A = png(label_img(["Lymph node", "Bone marrow"]))
ALPHA = png(label_img(["Spleen"], size=(400, 140), mode="RGBA", px=30))
TIGHT = png(label_img(["Thymus gland"], size=(480, 120), px=26))
DOUBT = png(label_img(["Tonsil tissue"], size=(460, 110), px=30))
OVER = png(label_img(["Spleen"], size=(400, 140), px=30))

d = tempfile.mkdtemp(prefix="sd-nb-")
src = os.path.join(d, "s.pdf")
doc = fitz.open()
p1 = doc.new_page(width=595, height=842)
p1.insert_text((72, 80), "The immune system protects the body against bacteria.", fontsize=11)
RA = fitz.Rect(72, 110, 392, 240)
p1.insert_image(RA, stream=A)
RP = fitz.Rect(400, 110, 560, 230)
p1.insert_image(RP, stream=png(photo))
RAL = fitz.Rect(72, 260, 272, 330)
p1.insert_image(RAL, stream=ALPHA)
RT = fitz.Rect(72, 350, 280, 402)
p1.insert_image(RT, stream=TIGHT)
RD = fitz.Rect(300, 350, 530, 405)
p1.insert_image(RD, stream=DOUBT)
RO = fitz.Rect(72, 430, 272, 500)
p1.insert_image(RO, stream=OVER)
p1.insert_text((92, 465), "Spleen", fontsize=22)  # nhan VECTOR chong dung len chu raster -> khong ve chong
p2 = doc.new_page(width=595, height=842)
p2.insert_text((72, 80), "The immune system protects the body against bacteria.", fontsize=11)
p2.insert_image(fitz.Rect(72, 110, 392, 240), stream=A)  # cung hinh A o trang 2 (dung chung xref)
doc.save(src)
doc.close()


def img_at(path, pno, rect):
    """Pixmap hinh dang ve tai khung rect (anh goc cua xref, khong phai anh chup trang)."""
    dd = fitz.open(path)
    pg = dd[pno]
    for info in pg.get_images(full=True):
        for r, _m in pg.get_image_rects(info[0], transform=True):
            if abs(r.x0 - rect.x0) < 1 and abs(r.y0 - rect.y0) < 1:
                pix = fitz.Pixmap(dd, info[0])
                ext = dd.extract_image(info[0])
                if ext.get("smask"):
                    pix = fitz.Pixmap(pix, fitz.Pixmap(dd, ext["smask"]))
                return pix, r
    return None, None


def md5pix(pix):
    return hashlib.md5(pix.samples).hexdigest() if pix is not None else None


def ocr(pix, lang="vie"):
    im = Image.frombytes("RGBA" if pix.alpha else "RGB", (pix.width, pix.height), pix.samples)
    if pix.alpha:
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    if min(im.size) < 200:
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    return pytesseract.image_to_string(im, lang=lang, config="--psm 6") + pytesseract.image_to_string(im, lang=lang, config="--psm 11")


SRC_MD5 = {k: md5pix(img_at(src, 0, r)[0]) for k, r in (("A", RA), ("P", RP), ("AL", RAL), ("T", RT), ("D", RD), ("O", RO))}

# 1) TAT TAY (picture_text_redraw=False) -> hinh KHONG doi (nhu 1.6.7)
o0 = os.path.join(d, "o_default.pdf")
r0 = P.translate_pdf_layout(src, o0, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True,
                                            "picture_text_redraw": False})
check("N0 tat tay: moi hinh giu nguyen tung pixel",
      all(md5pix(img_at(o0, 0, r)[0]) == SRC_MD5[k] for k, r in (("A", RA), ("P", RP), ("AL", RAL), ("T", RT))),
      {k: md5pix(img_at(o0, 0, r)[0]) == SRC_MD5[k] for k, r in (("A", RA), ("P", RP), ("AL", RAL))})
check("N0b tat tay: khong goi dich chu trong hinh (chi doan van + nhan vector 'Spleen')",
      not any(c in VI and c != "Spleen" for c in CALLS), CALLS)
# 1b) MAC DINH (PICON 2026-12-04: khong co khoa -> BAT) -> hinh A da ve ban dich
CALLS.clear()
o0b = os.path.join(d, "o_default_on.pdf")
P.translate_pdf_layout(src, o0b, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
check("N0c mac dinh (khong co khoa) BAT: hinh A doi", md5pix(img_at(o0b, 0, RA)[0]) != SRC_MD5["A"])
from app import config as _C  # noqa: E402

check("N0d config.DEFAULT_SETTINGS picture_text_redraw = True", _C.DEFAULT_SETTINGS.get("picture_text_redraw") is True)

# 2) BAT
CALLS.clear()
o1 = os.path.join(d, "o_on.pdf")
rep = P.translate_pdf_layout(src, o1, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True,
                                              "picture_text_redraw": True, "ui_lang": "vi"})
pa, ra = img_at(o1, 0, RA)
ta = ocr(pa) if pa is not None else ""
print("  OCR hinh A sau ve:", repr(ta))
check("N1 hinh A: chu Anh bi xoa (khong con 'Lymph'/'marrow')", pa is not None and "Lymph" not in ta and "marrow" not in ta, ta)
check("N2 hinh A: ban dich ve len hinh ('Hạch' + 'xương' doc lai duoc)", "Hạch" in ta and "xương" in ta, ta)
check("N3 hinh A: khung tren trang + kich thuoc pixel KHONG doi",
      ra is not None and abs(ra.x0 - RA.x0) < 0.5 and abs(ra.x1 - RA.x1) < 0.5 and abs(ra.y1 - RA.y1) < 0.5
      and (pa.width, pa.height) == (640, 260), (ra, pa and (pa.width, pa.height)))
check("N4 anh chup (khong co chu that) giu nguyen tung pixel", md5pix(img_at(o1, 0, RP)[0]) == SRC_MD5["P"])
pal, _ = img_at(o1, 0, RAL)
tal = ocr(pal) if pal is not None else ""
arr = np.frombuffer(pal.samples, dtype=np.uint8).reshape(pal.height, pal.width, pal.n) if pal is not None else None
check("N5 hinh trong suot: ve 'Lách', giu kenh alpha (goc hinh van trong suot)",
      pal is not None and pal.alpha and "Lách" in tal and int(arr[2, 200, -1]) == 0 and int(arr[70, 2, -1]) == 0,
      (tal, pal and pal.alpha, arr is not None and (arr[2, 200, -1], arr[70, 2, -1])))
check("N6 hinh co nhan VECTOR chong dung cho -> hinh giu nguyen (khong ve chong)",
      md5pix(img_at(o1, 0, RO)[0]) == SRC_MD5["O"])
check("N7 ban dich qua dai khong vua khung -> hinh giu NGUYEN", md5pix(img_at(o1, 0, RT)[0]) == SRC_MD5["T"])
o1d = fitz.open(o1)
ann = [(a.rect, a.info.get("content") or "", pno) for pno, pg in enumerate(o1d) for a in (pg.annots() or ())]
tight_notes = [c for r, c, pno in ann if pno == 0 and r.intersects(RT)]
check("N8 giu hinh -> khung vang quanh hinh + ghi chu co ban dich",
      any("Tuyến ức" in c and "chưa vẽ lại" in c for c in tight_notes), tight_notes)
check("N9 giu hinh -> canh bao cho nguoi dung (vi)", any("chữ trong hình không vẽ lại được" in w for w in rep["warnings"]),
      rep["warnings"])
pd_, _ = img_at(o1, 0, RD)
ad = np.frombuffer(pd_.samples, dtype=np.uint8).reshape(pd_.height, pd_.width, pd_.n) if pd_ is not None else None
yellow = int(((ad[..., 0] > 240) & (ad[..., 1] > 240) & (ad[..., 2] < 40)).sum()) if ad is not None else 0
check("N10 dong bo dich bao 'can kiem tra' -> nen VANG DAC tren hinh", yellow > 500, yellow)
check("N11 + khung vang co ghi chu 'nghi ngờ' kem ban dich",
      any("nghi ngờ" in c and "Mô amidan" in c for r, c, pno in ann if pno == 0 and r.intersects(RD)), ann)
p2a, _ = img_at(o1, 1, fitz.Rect(72, 110, 392, 240))
check("N12 hinh dung chung o trang 2 = hinh da ve (khong dich lai lan 2, khong chong chu)",
      p2a is not None and md5pix(p2a) == md5pix(pa) and CALLS.count("Lymph node") == 1, (CALLS.count("Lymph node"),))
check("N13 khong dich 'chu Viet' doc lai tu hinh da ve (khong vong lap)",
      not any("Hạch" in c or "xương" in c for c in CALLS), CALLS)
t1 = o1d[0].get_text()
check("N14 lop chu trang: doan van van dich binh thuong", "Hệ miễn dịch" in t1, t1[:200])
check("N15 khong them chu vao lop chu trang (ban dich hinh chi nam trong hinh)", "Hạch bạch huyết" not in t1, t1)
check("N16b kiem chung sau xuat KHONG bao hinh hong/so hinh doi",
      not any(e["code"] in ("E-IMAGE-COUNT", "E-IMAGE-DAMAGED") for e in (rep.get("audit") or {}).get("errors", [])),
      (rep.get("audit") or {}).get("errors"))
check("N16 bao cao: so hinh da ve + canh bao tom tat",
      rep.get("pictures_redrawn") == 4 and any("Đã vẽ bản dịch lên 4 hình" in w for w in rep["warnings"]),
      (rep.get("pictures_redrawn"), rep["warnings"]))
ren = o1d[0].get_pixmap(dpi=60)
check("N17 trang ve duoc (mo/ve lai khong loi)", ren.width > 0)
I18N = getattr(P, "_FLAG_NOTES_I18N", {})
check("N18 ghi chu pic_kept/pic_doubt co en + fr", all(k in I18N.get(lg, {}) for lg in ("en", "fr") for k in ("pic_kept", "pic_doubt")))
if os.environ.get("NB_EYE"):
    import shutil
    shutil.copy(src, os.path.join(os.environ["NB_EYE"], "src.pdf"))
    shutil.copy(o1, os.path.join(os.environ["NB_EYE"], "on.pdf"))
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
