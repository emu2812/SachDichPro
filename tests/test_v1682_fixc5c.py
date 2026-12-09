"""1.6.8.2 FIXC5C (UNDERSTAND §20.6-20.8; main agent 17:41): 2 loi bat buoc sua trong 1.6.8.2.

(C) Dot nang cap len Google (GUI 'offline_job' + kho upgrade_all) QUET LAI anh moi lan (PC c5g: ocr_page 74-95 s/trang,
    6 lan cho 2 anh trong 3 dot) - trai luat "không quét lại khi nâng cấp". Dung la: trong dot nang cap, trang/anh da
    OCR trong phien dung lai KET QUA OCR CUOI (sau Lens/bo phieu/to vang) - 0 lan OCR that; dot thuong: OCR nhu cu.
(Y) Nhan GIU GOC tren nen toi (c5g G4_p2 'Apaf-1' chu trang tren o do) chi co KHUNG vang (vien), khong VANG DAC; hinh
    giu nguyen (khong ve lai duoc) chi khung quanh ca hinh, dong chu trong hinh khong vang. Dung la: cho loi = nen vang
    DAC, chu doc duoc, khong mat/trung chu - o MOI duong (khong rieng che do 2).
Chay: xvfb-run -a python tests/test_v1682_fixc5c.py -> "PASSED n/m". SD_SRC=<cay cu> -> FAIL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import collections  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi"}, _f)

import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import ocr_engine as OE  # noqa: E402
from app import ocr_lens as OL  # noqa: E402
from app import pdf_translate as PT  # noqa: E402

passed, failed = [], []
TMP = tempfile.mkdtemp(prefix="fixc5c_")
OPTS = {"src_lang": "en", "dst_lang": "vi", "ocr_lens": False, "ocr_dpi": 300}


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def _font(px):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
              r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf"):  # PC: khong co DejaVu -> font mac dinh 10 px lam sai phep do
        if os.path.exists(f):
            return ImageFont.truetype(f, px)
    return ImageFont.load_default()


def make_img(path, lines=("The immune system protects the body.", "Antibodies bind antigens.")):
    im = Image.new("RGB", (1400, 400), "white")
    d = ImageDraw.Draw(im)
    for i, t in enumerate(lines):
        d.text((60, 60 + 110 * i), t, font=_font(56), fill="black")
    im.save(path)
    return path


class CoreCount:
    def __init__(self):
        self.n = 0
        self.orig = OE._ocr_page_core if hasattr(OE, "_ocr_page_core") else None

    def __call__(self, *a, **k):
        self.n += 1
        return self.orig(*a, **k)


def part_c_engine():
    print("== C1-C6 ocr_engine: nho + dung lai ket qua OCR trong dot nang cap ==")
    p = make_img(os.path.join(TMP, "a.png"))
    img = Image.open(p).convert("RGB")
    calls = {"n": 0}
    _real = OE._ocr_page_impl

    def _cnt(*a, **k):
        calls["n"] += 1
        return _real(*a, **k)

    with patch.object(OE, "_ocr_page_impl", _cnt):
        with OL.page_key((p, 0)):
            r1 = OE.ocr_page(img, "en", OPTS)
        n1 = calls["n"]
        rs = getattr(OE, "reuse_scope", None)
        if rs is None:
            check("C1 co ocr_engine.reuse_scope (dot nang cap dung lai OCR)", False, "khong co")
            return
        with rs():
            with OL.page_key((p, 0)):
                r2 = OE.ocr_page(img, "en", OPTS)
        n2 = calls["n"]
        check("C1 lan dau OCR that 1 lan", n1 == 1, n1)
        check("C2 dot nang cap: 0 lan OCR that, cung chu", n2 == n1 and r2.get("text") == r1.get("text") and r1.get("text"),
              (n1, n2, r1.get("text", "")[:40]))
        r2["text"] = "BI SUA"
        with rs():
            with OL.page_key((p, 0)):
                r3 = OE.ocr_page(img, "en", OPTS)
        check("C3 ban dung lai la BAN SAO (nguoi goi sua khong lam hong ban nho)", r3.get("text") == r1.get("text"))
        with OL.page_key((p, 0)):
            OE.ocr_page(img, "en", OPTS)
        check("C4 ngoai dot nang cap (dot thuong): OCR that nhu cu", calls["n"] == n2 + 1, calls["n"])
        # file doi (mtime/kich thuoc) -> khong dung lai
        make_img(p, ("Different text on this page now.",))
        os.utime(p, (os.path.getmtime(p) + 5, os.path.getmtime(p) + 5))
        img2 = Image.open(p).convert("RGB")
        k0 = calls["n"]
        with rs():
            with OL.page_key((p, 0)):
                OE.ocr_page(img2, "en", OPTS)
        check("C5 file nguon doi -> OCR lai (khong dung ket qua cu)", calls["n"] == k0 + 1, calls["n"] - k0)
        # khong co khoa trang (anh trong file) -> khong dung lai qua duong nay
        k0 = calls["n"]
        with rs():
            OE.ocr_page(img2, "en", OPTS)
            OE.ocr_page(img2, "en", OPTS)
        check("C6 khong co khoa trang -> khong nho/dung lai", calls["n"] == k0 + 2, calls["n"] - k0)
    # ket qua chua chac (Lens cho doc lai) khong nho
    q = make_img(os.path.join(TMP, "b.png"))
    imq = Image.open(q).convert("RGB")
    _orig_core = OE._ocr_page_core

    def _pending(*a, **k):
        r = _orig_core(*a, **k)
        r["lens_pending"] = "error"
        return r

    cnt = {"n": 0}

    def _pc(*a, **k):
        cnt["n"] += 1
        return _pending(*a, **k)

    with patch.object(OE, "_ocr_page_core", _pc):
        with OL.page_key((q, 0)):
            OE.ocr_page(imq, "en", OPTS)
        with OE.reuse_scope():
            with OL.page_key((q, 0)):
                OE.ocr_page(imq, "en", OPTS)
    check("C7 ket qua Lens cho doc lai (lens_pending) khong duoc dung lai", cnt["n"] == 2, cnt["n"])


def part_c_storekey():
    """c5m PC 2026-12-09: dot nang cap KHO (upgrade_all) dung opts DA LUU (chi gia tri don, qua JSON) + tesseract_cmd=None;
    luc dich GUI dung opts day du + duong Tesseract that -> phai CUNG khoa (dung lai, 0 lan quet)."""
    print("== C15-C16 dot nang cap kho (opts da luu + tesseract_cmd=None) dung lai ket qua OCR cua luc dich ==")
    import json
    import shutil as _sh

    import pytesseract as _pt

    p = make_img(os.path.join(TMP, "k.png"))
    img = Image.open(p).convert("RGB")
    tess = _pt.pytesseract.tesseract_cmd
    tess_abs = _sh.which(tess) or tess
    full = dict(OPTS, ocr_extra_langs=["eng"], ocr_box_hint={"a": 1})
    saved = json.loads(json.dumps({k: v for k, v in full.items() if isinstance(v, (str, int, float, bool, type(None)))}))
    calls = {"n": 0}
    _real = OE._ocr_page_impl

    def _cnt(*a, **k):
        calls["n"] += 1
        return _real(*a, **k)

    with patch.object(OE, "_ocr_page_impl", _cnt):
        with OL.page_key((p, 0)):
            r1 = OE.ocr_page(img, "en", full, tess_abs)
        n1 = calls["n"]
        with OE.reuse_scope():
            with OL.page_key((p, 0)):
                r2 = OE.ocr_page(img, "en", saved, None)
        check("C15 opts da luu + tesseract_cmd=None (duong kho) -> dung lai, 0 lan quet",
              calls["n"] == n1 == 1 and r2.get("text") == r1.get("text"), (n1, calls["n"]))
        with OE.reuse_scope():
            with OL.page_key((p, 0)):
                OE.ocr_page(img, "en", dict(saved, ocr_dpi=600), None)
        check("C16 cai dat OCR khac (ocr_dpi) -> van OCR lai (khoa giu cai dat that)", calls["n"] == n1 + 1, calls["n"])


def part_c_gui():
    print("== C8-C12 GUI that: dot nang cap anh (offline_job) khong goi ocr_page; dot thuong co ==")
    from app import gui as G

    a = G.App()
    a.withdraw()
    try:
        p = make_img(os.path.join(TMP, "G1_p2.png"))
        cnt = {"n": 0}
        _real = G.ocr_page

        def _c(*x, **k):
            cnt["n"] += 1
            return _real(*x, **k)

        opts = dict(a._current_options(), **OPTS)
        with patch.object(G, "ocr_page", _c), patch.object(a, "_translate_page_data", lambda *x, **k: None):
            a.pages = []
            try:
                a._process_image_file(p, opts)
            except Exception as e:  # noqa: BLE001 - phan dich co the loi trong test (khong mang); OCR da chay
                print("  (dich loi trong test, bo qua):", type(e).__name__)
            n_first = cnt["n"]
            orig1 = (a.pages[-1].get("orig") if a.pages else "") or ""
            if not hasattr(a, "_begin_ocr_reuse"):
                check("C8 GUI co pham vi dung lai OCR cho dot nang cap", False, "khong co _begin_ocr_reuse")
                return
            a._begin_ocr_reuse()
            a.pages = []
            try:
                a._process_image_file(p, opts)
            except Exception:  # noqa: BLE001
                pass
            orig2 = (a.pages[-1].get("orig") if a.pages else "") or ""
            check("C8 dot thuong: ocr_page 1 lan", n_first == 1, n_first)
            check("C9 dot nang cap: 0 lan ocr_page, cung chu OCR", cnt["n"] == n_first and orig2 == orig1 and orig1,
                  (cnt["n"], orig1[:30], orig2[:30]))
            a._maybe_end_ocr_reuse(force=True)
            a.pages = []
            try:
                a._process_image_file(p, opts)
            except Exception:  # noqa: BLE001
                pass
            check("C10 het dot nang cap -> OCR nhu thuong", cnt["n"] == n_first + 1, cnt["n"])
        # tick nang cap THAT mo pham vi; 'done' (khong con buoc xuat) dong
        a._maybe_end_ocr_reuse(force=True)
        config.apply_translate_mode(a.settings, "online_ask_offline")
        a.settings["offline_fallback_policy"] = "offline"
        a.translator.settings = a.settings
        a.files = [p]
        a.pages = [{"source": p, "page_in_file": None, "orig": "x", "trans": "y", "offline": 3, "failed_paras": 0}]
        a._auto_resume_action = "offline_job"
        started = {"n": 0}
        with patch.object(a, "_start_job", lambda *x, **k: started.__setitem__("n", started["n"] + 1)), \
                patch.object(a, "_online_possible", lambda *x, **k: True, create=True), \
                patch.object(a.translator.online_policy, "upgrade_wait", lambda *x, **k: 0.0):
            try:
                a._auto_resume_tick_inner()
            except TypeError:
                a._auto_resume_tick_inner("offline_job")
        check("C11 tick nang cap 'offline_job' chay dot + mo pham vi dung lai OCR",
              started["n"] == 1 and OE.reuse_active(), (started["n"], OE.reuse_active()))
        a._end_upgrade_attempt()
        a.update()
        a.after(50, lambda: None)
        for _ in range(5):
            a.update()
        check("C12 dot xong, khong con buoc xuat -> dong pham vi (dot sau OCR nhu thuong)", not OE.reuse_active())
    finally:
        try:
            a._maybe_end_ocr_reuse(force=True)
        except Exception:  # noqa: BLE001
            pass
        a.destroy()


def part_c_store():
    print("== C13 kho upgrade_all lam lai file trong pham vi dung lai OCR ==")
    from app import online_policy as OP

    seen = {}

    def _impl(*a, **k):
        seen["active"] = OE.reuse_active() if hasattr(OE, "reuse_active") else False
        return 0

    tgt = "_upgrade_all_impl" if hasattr(OP, "_upgrade_all_impl") else None
    if tgt is None:
        check("C13 upgrade_all chay trong reuse_scope", False, "khong co")
        return
    with patch.object(OP, tgt, _impl):
        OP.upgrade_all(object())
    check("C13 upgrade_all chay trong reuse_scope (xuat lai trang scan/anh khong quet lai)", seen.get("active") is True, seen)
    check("C14 ra khoi upgrade_all -> pham vi dong", not OE.reuse_active())


def _yellow_share(pix):
    c = collections.Counter(pix.pixel(x, y) for y in range(pix.height) for x in range(pix.width))
    tot = sum(c.values())
    yel = sum(v for k, v in c.items() if k[0] > 220 and k[1] > 190 and k[2] < 90)
    dark = sum(v for k, v in c.items() if sum(k[:3]) < 200)
    return yel / max(1, tot), dark / max(1, tot)


def part_y_dark():
    print("== Y1-Y4 nhan giu goc tren nen toi (Apaf-1, c5g) -> VANG DAC, chu toi doc duoc, 1 lop chu ==")
    d = fitz.open()
    pg = d.new_page(width=300, height=200)
    pg.draw_rect(fitz.Rect(50, 50, 150, 70), color=None, fill=(200 / 255, 34 / 255, 83 / 255))
    pg.insert_text((55, 65), "Apaf-1", fontsize=12, color=(1, 1, 1))
    rep = {"warnings": []}
    PT._flag_reset(rep, 0)
    PT._flag_add(rep, 0, fitz.Rect(53, 53, 95, 68), "pic_kept")
    PT._apply_flag_marks(pg, rep, 0)
    out = os.path.join(TMP, "dark.pdf")
    d.save(out)
    d = fitz.open(out)
    pg = d[0]
    ys, dk = _yellow_share(pg.get_pixmap(dpi=200, clip=fitz.Rect(55, 55, 93, 66)))
    check("Y1 nen vang DAC trong o (>= 50% diem anh vang)", ys >= 0.5, round(ys, 3))
    check("Y2 chu toi doc duoc tren nen vang (>= 5% diem anh toi)", dk >= 0.05, round(dk, 3))
    check("Y3 lop chu: 'Apaf-1' dung 1 lan (khong trung, khong mat)", pg.get_text("text").count("Apaf-1") == 1,
          repr(pg.get_text("text")))
    # duong thuong (chu den tren nen trang) van la to vang Highlight nhu cu
    d2 = fitz.open()
    p2 = d2.new_page(width=300, height=200)
    p2.insert_text((55, 65), "Pro-apoptotic", fontsize=12, color=(0, 0, 0))
    rep2 = {"warnings": []}
    PT._flag_reset(rep2, 0)
    PT._flag_add(rep2, 0, fitz.Rect(53, 53, 140, 68), "kept")
    PT._apply_flag_marks(p2, rep2, 0)
    types = [a.type[1] for a in p2.annots()]
    check("Y4 nen sang: to vang Highlight nhu cu (khong doi)", types == ["Highlight"], types)


def part_y_pic():
    print("== Y5-Y7 hinh giu nguyen (khong ve lai duoc): moi dong chu trong hinh VANG DAC tai cho ==")
    im = Image.new("RGB", (600, 300), "white")
    dr = ImageDraw.Draw(im)
    dr.text((40, 40), "Caspase cascade", font=_font(40), fill="black")
    dr.rectangle((300, 150, 560, 280), outline="black", width=3)
    pth = os.path.join(TMP, "pic.png")
    im.save(pth)
    d = fitz.open()
    pg = d.new_page(width=400, height=300)
    pg.insert_image(fitz.Rect(50, 50, 350, 200), filename=pth)
    xref = pg.get_images(full=True)[0][0]
    r0, m0 = pg.get_image_rects(xref, transform=True)[0]
    rep = {"warnings": []}
    PT._flag_reset(rep, 0)
    fn = getattr(PT, "_pic_line_marks", None)
    lines = [{"text": "Caspase cascade", "bbox": (38, 38, 360, 92)}]
    if fn is None:
        check("Y5 co danh dau tung dong chu trong hinh giu nguyen", False, "khong co _pic_line_marks")
        return
    fn(rep, 0, lines, (600, 300), m0, im)
    PT._flag_add(rep, 0, r0, "pic_kept", style="frame", detail=["Caspase cascade"])
    PT._apply_flag_marks(pg, rep, 0)
    out = os.path.join(TMP, "pic.pdf")
    d.save(out)
    d = fitz.open(out)
    pg = d[0]
    lr = PT._pic_px_to_page((38, 38, 360, 92), (600, 300), m0)
    ys, dk = _yellow_share(pg.get_pixmap(dpi=150, clip=lr))
    check("Y5 dong chu trong hinh: nen vang DAC (>= 50%)", ys >= 0.5, round(ys, 3))
    check("Y6 chu goc trong hinh van doc duoc (diem anh toi >= 3%)", dk >= 0.03, round(dk, 3))
    ys2, _dk2 = _yellow_share(pg.get_pixmap(dpi=150, clip=PT._pic_px_to_page((320, 170, 540, 260), (600, 300), m0)))
    check("Y7 phan hinh KHONG co chu khong bi to vang (< 5%)", ys2 < 0.05, round(ys2, 3))


def main():
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("FC_DUMP", "0") or 0) or 10**6, exit=True)
    _sel = os.environ.get("FC_PARTS")
    for part in (part_c_engine, part_c_storekey, part_c_gui, part_c_store, part_y_dark, part_y_pic):
        if _sel and part.__name__ not in _sel.split(","):
            continue
        try:
            part()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{part.__name__} chay khong loi", False, repr(e))
    print()
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
