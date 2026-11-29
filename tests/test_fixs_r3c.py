"""FIXS R3c (do that Windows 29/11/2026, trang scan 670 dpi): duong XUAT bo cuc (translate_pdf_layout)
render trang scan o ocr_dpi=300 roi OCR -> o bang so nho '0,7-1,2' doc thanh '0,7-1 ,2' ma KHONG co bao
'muc khong doc ra' nhu duong doc anh goc. Sua:
  1. trang scan co anh net hon ocr_dpi -> OCR o do phan giai GOC cua anh (ocr_engine.scan_ocr_dpi, tran
     OCR_NATIVE_DPI_MAX / OCR_NATIVE_MAX_PIXELS), bbox doi ve anh nen (scale_ocr_result) - overlay giu
     nguyen anh nen ocr_dpi nhu cu (toa do chu/anh nen khong lech);
  2. luat vang KHONG phu thuoc dpi: so bi tach boi dau cach truoc dau thap phan ('0,7-1 ,2') -> to ca cum.
Du lieu TU TAO (khong dung trang sach cua user). Ham THAT, Tesseract THAT (bo qua phan OCR neu khong co).
Chay: python tests/test_fixs_r3c.py -> "PASSED n/m"
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config, review_nav  # noqa: E402
from app import ocr_engine as oe  # noqa: E402
from app import pdf_translate as P  # noqa: E402

passed, failed = [], []
_DPI = getattr(oe, "scan_ocr_dpi", None)
_SCALE = getattr(oe, "scale_ocr_result", None)


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[ok]   " if cond else "[FAIL] ") + name + (f" {extra}" if extra and not cond else ""))


def yellow(text, low):
    return [text[s:e] for s, e, *_ in review_nav.page_items({"orig": text, "low_words": low})]


def blk(text, bbox, conf=96.0):
    return {"text": text, "bbox": tuple(bbox), "conf": conf, "engine": "tesseract",
            "words": [{"text": w, "conf": conf} for w in text.split()], "crosscheck_diff": 0, "ink_gap": 0}


def img_pdf(path, w_px, h_px, dpi, rotate=0, extra_small=False, png=None):
    doc = fitz.open()
    pw, ph = (h_px, w_px) if rotate in (90, 270) else (w_px, h_px)  # anh xoay -> trang ngang
    pg = doc.new_page(width=pw * 72.0 / dpi, height=ph * 72.0 / dpi)
    if png is None:
        pm = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, w_px, h_px), False)  # xam: it RAM
        pm.clear_with(255)
        pg.insert_image(pg.rect, pixmap=pm, rotate=rotate)
    else:
        pg.insert_image(pg.rect, filename=png, rotate=rotate)
    if extra_small:
        pm2 = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 2000, 2000), False)
        pm2.clear_with(128)
        pg.insert_image(fitz.Rect(10, 10, 30, 30), pixmap=pm2)  # logo nho, dpi rat cao
    doc.save(path, deflate=True, garbage=3)  # anh trang -> nen con vai KB (/tmp nho)
    doc.close()
    return fitz.open(path)


TMP = tempfile.mkdtemp(prefix="r3c_")
try:
    # ------------------------------------------------------------ 1. chon dpi OCR theo anh nhung
    check("scan_ocr_dpi ton tai", callable(_DPI))
    D = _DPI or (lambda page, base=300: base)
    d = img_pdf(os.path.join(TMP, "a.pdf"), 4488, 6377, 670)
    v = D(d[0], 300)
    check("anh scan 670 dpi -> OCR ~670 dpi (khong render 300)", 660 <= v <= 672, v)
    d = img_pdf(os.path.join(TMP, "b.pdf"), 2480, 3508, 300)
    check("anh 300 dpi -> giu 300 (y nhu cu)", D(d[0], 300) == 300, D(d[0], 300))
    d = img_pdf(os.path.join(TMP, "c.pdf"), 1654, 2339, 200)
    check("anh 200 dpi -> 300 (ocr_dpi, khong ha)", D(d[0], 300) == 300)
    d = img_pdf(os.path.join(TMP, "d.pdf"), 9920, 14032, 1200)
    v = D(d[0], 300)
    px = (d[0].rect.width / 72 * v) * (d[0].rect.height / 72 * v)
    check("anh 1200 dpi A4 -> co tran (dpi <= 720, <= 36 MP)",
          300 < v <= getattr(oe, "OCR_NATIVE_DPI_MAX", 720) and px <= 36_500_000, (v, px))
    d = img_pdf(os.path.join(TMP, "e.pdf"), 2480, 3508, 300, extra_small=True)
    check("logo nho dpi cao KHONG keo dpi trang len", D(d[0], 300) == 300, D(d[0], 300))
    d = img_pdf(os.path.join(TMP, "f.pdf"), 4488, 6377, 650, rotate=90)
    v = D(d[0], 300)
    check("anh xoay 90 do van do dung ~650 dpi", 600 <= v <= 700, v)
    doc = fitz.open()
    doc.new_page()
    check("trang khong anh -> ocr_dpi", D(doc[0], 300) == 300)
    check("ocr_dpi nguoi dung dat cao hon anh -> giu cua nguoi dung", D(img_pdf(os.path.join(TMP, "g.pdf"),
                                                                            2480, 3508, 300)[0], 400) == 400)
    DP = getattr(oe, "scan_ocr_dpi_path", lambda p, n, b=300: b)
    check("scan_ocr_dpi_path (GUI) theo file 670 dpi", 660 <= DP(os.path.join(TMP, "a.pdf"), 0, 300) <= 672)
    check("scan_ocr_dpi_path file hong -> ocr_dpi", DP(os.path.join(TMP, "khong_co.pdf"), 0, 300) == 300)

    # ------------------------------------------------------------ 2. doi toa do ve anh nen
    check("scale_ocr_result ton tai", callable(_SCALE))
    if _SCALE:
        r = {"blocks": [{"text": "a", "bbox": (100, 200, 301, 403)}],
             "failed_regions": [{"bbox": [0, 0, 1000, 2000], "column": 1}]}
        _SCALE(r, 0.5, 0.25)
        check("bbox khoi doi dung ty le, lam tron ra ngoai", tuple(r["blocks"][0]["bbox"]) == (50, 50, 151, 101),
              r["blocks"][0]["bbox"])
        check("failed_regions doi dung ty le", list(r["failed_regions"][0]["bbox"]) == [0, 0, 500, 500])

    # ------------------------------------------------------------ 3. luat vang so bi tach (khong phu thuoc dpi)
    line = "Yếu tố Stuart (X) 59 0,7-1 ,2"
    fl = oe.flag_number_layout([blk("Yếu tố Stuart (X)", (0, 0, 100, 10)), blk("59", (200, 0, 220, 10)),
                                blk("0,7-1 ,2", (300, 0, 360, 10))])
    y = yellow(line, fl)
    check("'0,7-1 ,2' (so tach) -> vang CA cum", "0,7-1 ,2" in y or ("0,7-1" in y and ",2" in y), (fl, y))
    fl = oe.flag_number_layout([blk("Liều 10 ,5 mg/kg", (0, 0, 100, 10))])
    check("'10 ,5 mg/kg' -> vang", "10 ,5" in fl, fl)
    fl = oe.flag_number_layout([blk("Ngày 1, 2 và 3 dùng thuốc", (0, 0, 100, 10))])
    check("liet ke binh thuong '1, 2 và 3' KHONG vang them", not any("1, 2" in x for x in fl), fl)

    # ------------------------------------------------------------ 4. duong XUAT that tren scan 650 dpi tu tao
    tess = shutil.which("tesseract")
    font_p = next((p for p in (os.path.expanduser("~/workspace/winfonts/arial.ttf"),
                               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf")
                   if os.path.exists(p)), None)
    if not tess or not font_p:
        print("[skip] khong co tesseract/font - bo qua phan OCR that")
    else:
        DPI = 650
        W, H = 3250, 2600  # 5 x 4 inch o 650 dpi
        im = Image.new("RGB", (W, H), "white")
        dr = ImageDraw.Draw(im)
        f_t, f_s = ImageFont.truetype(font_p, 70), ImageFont.truetype(font_p, 44)
        TITLE_XY = (200, 150)
        dr.text(TITLE_XY, "Blood coagulation factors", font=f_t, fill="black")
        rows = [("Fibrinogen (factor I)", "340", "200-400 mg/dl"), ("Stuart factor (X)", "59", "0.7-1.2"),
                ("Prothrombin (II)", "85.000", "1,2-1,5")]
        y0 = 450
        for i, (a, b, c) in enumerate(rows):
            yy = y0 + i * 130
            dr.text((200, yy), a, font=f_s, fill="black")
            dr.text((1500, yy), b, font=f_s, fill="black")
            dr.text((2100, yy), c, font=f_s, fill="black")
            dr.line((180, yy - 30, 3000, yy - 30), fill="black", width=4)
        dr.text((200, 1100), "The coagulation cascade converts fibrinogen into fibrin threads.", font=f_s,
                fill="black")
        png = os.path.join(TMP, "scan650.png")
        im.save(png, dpi=(DPI, DPI))
        src = os.path.join(TMP, "scan650.pdf")
        img_pdf(src, W, H, DPI, png=png).close()

        seen, RR = [], []
        _orig = oe.ocr_page

        def _spy(img, *a, **k):  # chi GHI kich thuoc anh, goi ham that
            rr = _orig(img, *a, **k)
            seen.append((img.size, rr.get("text") or ""))
            RR.append(rr)
            return rr

        class Tr:
            offline_count = 0
            last_was_offline = False
            last_failed_paragraphs = 0
            last_failed_chars = 0
            stats = {}
            settings = {}

            def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
                return "Bản dịch " + text

            def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
                return "Bản dịch " + text

        dst = os.path.join(TMP, "out.pdf")
        oe.ocr_page = _spy
        try:
            opts = dict(config.DEFAULT_SETTINGS, src_lang="en", dst_lang="vi", overwrite=True)
            rep = P.translate_pdf_layout(src, dst, Tr(), opts, tesseract_cmd=tess)
        finally:
            oe.ocr_page = _orig
        check("duong xuat co goi OCR trang scan", bool(seen))
        if seen:
            (sw, sh), etext = seen[-1]
            check("duong xuat OCR o do phan giai GOC (>= 95% 3250 px), khong 300 dpi",
                  sw >= 0.95 * W, (sw, sh))
            direct = _orig(Image.open(png).convert("RGB"), "en", dict(config.DEFAULT_SETTINGS), tess)
            dnum = [t for t in direct["text"].split() if any(c.isdigit() for c in t)]
            enum = [t for t in etext.split() if any(c.isdigit() for c in t)]
            # CI wintest #1 (Windows, Arial that): duong doc anh TRUC TIEP doc nham "(II)" -> "(11)",
            # duong xuat doc dung -> so 2 lan OCR voi nhau bao do sai chieu. So voi SU THAT (so da ve
            # len anh): (a) moi so goc phai co trong chu OCR duong xuat; (b) duong xuat khong de ra so nao ma ca su that lan duong
            # doc truc tiep deu khong co (khong kem hon duong doc anh goc).
            truth = [n for _a, b_, c_ in rows for n in (b_, c_.split()[0])]
            ink_flag = any("không đọc ra được" in w or "could not be read" in w for w in (RR[-1].get("warnings") or []))
            print("   OCR duong xuat :", enum, "| truc tiep:", dnum, "| canh bao:", RR[-1].get("warnings"))
            miss = [n for n in truth if n not in etext]
            # Luat user (cu to vang la duoc): so KHONG doc ra -> chap nhan CHI KHI app to vang dung HANG
            # do (chu cung hang nam trong low_conf_words + canh bao "net chu chua doc"), khong chap
            # nhan canh bao chung chung cap trang.
            low = set(RR[-1].get("low_conf_words") or [])
            unflagged = []
            for _a, b_, c_ in rows:
                for n in (b_, c_.split()[0]):
                    if n in etext:
                        continue
                    row_words = set((_a + " " + b_ + " " + c_).split()) - {n}
                    if not (ink_flag and row_words & low):
                        unflagged.append(n)
            check("moi so goc (lieu/khoang tri so) co trong OCR duong xuat HOAC hang do duoc to vang",
                  not unflagged, (unflagged, miss, enum, sorted(low)[:12]))
            # (b) so "la" o duong xuat (khong co trong su that, vd "(II)" doc thanh "(11)" = yeu to
            # XI!) PHAI duoc to vang (low_conf_words) - luat user: chi loi KHONG gan co moi tinh.
            extra = [t for t in enum if not any(n in t for n in truth)]
            blk = {t: [(b.get("conf"), b.get("text")) for b in RR[-1].get("blocks") or [] if t in (b.get("text") or "")]
                   for t in extra}
            print("   so la o duong xuat:", extra, "| khoi:", blk, "| low:", sorted(low)[:20])
            check("duong xuat: so KHONG co tren trang goc (doc nham) -> PHAI to vang", all(
                t in low or t.strip("()") in low for t in extra), (extra, sorted(low)[:20], dnum, enum))
            check("bao cao ghi trang OCR o dpi goc", any(x.get("dpi", 0) >= 600
                                                         for x in rep.get("scan_ocr_native_dpi") or []),
                  rep.get("scan_ocr_native_dpi"))
        # toa do chu dich phai dung vi tri dong goc (bbox quy doi dung ve trang)
        out = fitz.open(dst)
        spans = [(s["text"], s["bbox"]) for b in out[0].get_text("dict")["blocks"] if b.get("type") == 0
                 for ln in b["lines"] for s in ln["spans"]]
        tgt = [bb for t, bb in spans if "coagulation" in t.lower() and "blood" in t.lower()]
        ex, ey = TITLE_XY[0] * 72.0 / DPI, TITLE_XY[1] * 72.0 / DPI
        check("chu dich tieu de nam dung cho dong goc (lech <= 4 pt)",
              bool(tgt) and abs(tgt[0][0] - ex) <= 4 and abs(tgt[0][1] - ey) <= 6, (tgt[:1], ex, ey))
        check("khong giu ca trang", not (rep.get("page_coverage", {}).get(1, {}) or {}).get("whole_page_kept"))
        out.close()
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(0 if not failed else 1)
