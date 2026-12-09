"""FIXEYE-3: o bang trang SCAN dich TUNG DONG -> manh vo sai nghia.

PC gate G2 (30/11, Google that) trang 3, bang thuoc: chu 1 o xuong 2-6 dong OCR, moi dong
dich rieng: "6-12 giờ/lần" -> "6-12 now..", "nấu chín" -> "nine", "Trẻ em" -> "Young I",
dong tin cay thap giu anh goc bi xoa mot nua. Sua: cac dong cung 1 o (giua 2 duong ke doc,
khong ke ngang giua, sat nhau) -> 1 don vi dich; o co dong OCR khong chac / ban dich khong
vua -> GIU CA O goc + to vang (khong roi ve dich tung dong).

Goi HAM THAT (overlay_ocr_page / translate_pdf_layout + Tesseract that); chi bo dich la gia
(ghi lai chinh xac chuoi gui di dich).
Chay: python tests/test_fixeye_scan_cells.py   (FIXEYE_TREE=<cay cu> de chay tren cay cu)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import unicodedata  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

PASSED, FAILS = 0, []
D = os.environ.get("FIXEYE_OUT") or tempfile.mkdtemp(prefix="fixeye3_")
os.makedirs(D, exist_ok=True)
EYE = os.environ.get("FIXEYE_EYE") or "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/eyeball"


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:600]}")


def strip(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn") \
        .replace("đ", "d").replace("Đ", "D")


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def __init__(self):
        self.calls = []

    def _t(self, t):
        self.calls.append(t)
        return "EN " + strip(t)

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return self._t(t)

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self._t(t)


def _font():
    from PIL import ImageFont

    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              os.path.join(ROOT, "assets", "fonts", "DejaVuSans.ttf"),
              r"C:\Windows\Fonts\arial.ttf"):  # PC: khong co DejaVu -> font mac dinh nho, sai hinh hoc o
        if os.path.exists(f):
            return ImageFont.truetype(f, 34)
    return ImageFont.load_default()


# ------------------------------------------------------------------ 1. bang tong hop (nhanh)
def synthetic():
    from PIL import Image, ImageDraw

    W, H = 2400, 1000
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    xs = [100, 700, 1300, 1900, 2300]
    ys = [100, 420, 760]
    for x in xs:
        dr.line([(x, ys[0]), (x, ys[-1])], fill="black", width=3)
    for y in ys:
        dr.line([(xs[0], y), (xs[-1], y)], fill="black", width=3)
    f = _font()
    cells = {
        # o: (x0, y0 dong dau, [dong], conf moi dong)
        "A": (720, 130, ["Người bệnh tiếp", "xúc với thực phẩm", "từ lợn không nấu", "chín."], [90, 90, 90, 90]),
        "B": (1320, 130, ["Clindamycin truyền", "tĩnh mạch 1,2-2,7", "g/ngày chia liều", "cách 6-12 giờ/lần."],
              [92, 92, 92, 92]),
        "C": (720, 450, ["Ampicillin: 2 g/lần,", "tiêm tĩnh mạch 6", "giờ/lần."], [91, 30, 91]),
        "D": (120, 130, ["Streptococcus suis"], [93]),
    }
    blocks = []
    for k, (x0, y0, lines, confs) in cells.items():
        for n, (t, c) in enumerate(zip(lines, confs)):
            y = y0 + n * 52
            dr.text((x0, y), t, fill="black", font=f)
            bb = dr.textbbox((x0, y), t, font=f)
            blocks.append({"text": t, "bbox": [bb[0], y, bb[2], y + 44], "conf": c,
                           "words": [{"text": w, "conf": c} for w in t.split()], "_cell": k})
    doc = fitz.open()
    page = doc.new_page(width=W * 0.3, height=H * 0.3)
    tr = Tr()
    rep = {"warnings": [], "failure_reasons": __import__("collections").Counter(), "translated_blocks": 0,
           "skipped_blocks": 0}
    opts = {"src_lang": "vi", "dst_lang": "en", "specialty": "medical", "glossary": {}}
    try:
        P.overlay_ocr_page(page, img, [dict(b) for b in blocks], tr, opts, rep, 0)
        _ap = getattr(P, "_apply_flag_marks", None)
        if _ap:
            _ap(page, rep, 0)
    except Exception as e:  # noqa: BLE001
        check("tong hop: overlay chay", False, repr(e))
        return
    print("  calls:", tr.calls)
    joined_a = "Người bệnh tiếp xúc với thực phẩm từ lợn không nấu chín."
    joined_b = "Clindamycin truyền tĩnh mạch 1,2-2,7 g/ngày chia liều cách 6-12 giờ/lần."
    check("tong hop: o A (4 dong) gui dich NGUYEN O 1 lan", joined_a in tr.calls, tr.calls)
    check("tong hop: o B (lieu thuoc 4 dong) gui dich NGUYEN O 1 lan", joined_b in tr.calls, tr.calls)
    frag = [c for c in tr.calls if c.strip() in ("chín.", "cách 6-12 giờ/lần.", "từ lợn không nấu", "g/ngày chia liều")]
    check("tong hop: KHONG con manh dong le cua o nao bi gui dich rieng", not frag, frag)
    # FIXEYE-5 nhom 2 (FIXEYE4 report RC: giu CA o vi 1 dong OCR nghi ngo -> 60 o bang bo dich): o C
    # DICH NGUYEN O 1 lan; chi DONG/TU nghi ngo duoc to vang dac (khong giu ca o).
    joined_c = "Ampicillin: 2 g/lần, tiêm tĩnh mạch 6 giờ/lần."
    check("tong hop: o C co dong OCR khong chac -> VAN dich nguyen o 1 lan (FIXEYE-5 nhom 2)",
          joined_c in tr.calls, tr.calls)
    an = [(a.type[1], fitz.Rect(a.rect)) for a in (page.annots() or [])]
    sx = page.rect.width / W
    hl = [r for t, r in an if t == "Highlight"]

    def _hl(b):
        return any(r.intersects(fitz.Rect(b["bbox"][0] * sx, b["bbox"][1] * sx, b["bbox"][2] * sx,
                                          b["bbox"][3] * sx)) for r in hl)
    low = [b for b in blocks if b["_cell"] == "C" and b["conf"] < 60]
    check("tong hop: o C - dong OCR nghi ngo duoc to vang dac trong file", low and all(_hl(b) for b in low),
          (low, an))
    check("tong hop: o 1 dong (Streptococcus suis) van dich binh thuong", "Streptococcus suis" in tr.calls, tr.calls)


# ------------------------------------------------------------------ 2. trang that (G2 trang 3)
def real_page():
    src_book = os.path.join(EYE, "2a_Ban_scan_tieng_Viet_10_trang_GOC.pdf")
    if not os.path.exists(src_book) or not shutil.which("tesseract"):
        print("[SKIP] trang that G2 p3: thieu sach / Tesseract")
        return
    src = os.path.join(D, "g2p3.pdf")
    d = fitz.open(src_book)
    n = fitz.open()
    n.insert_pdf(d, from_page=2, to_page=2)
    n.save(src)
    tr = Tr()
    dst = os.path.join(D, "g2p3-en.pdf")
    rep = P.translate_pdf_layout(src, dst, tr, {"src_lang": "vi", "dst_lang": "en", "overwrite": True,
                                                "ocr_lang": "vie", "specialty": "medical"})
    print("  calls (bang):", [c for c in tr.calls if any(k in c for k in ("Clindamycin", "nấu", "Metronidazol",
                                                                          "Ceftriaxon", "Vết thương"))])
    whole = {
        "Người bệnh ... chín": ("Người bệnh tiếp", "chín."),
        "Ceftriaxon ... mg/kg/ngày": ("Ceftriaxon", "mg/kg/ngày."),
        "Vết thương ... lưu": ("Vết thương sâu", "lưu."),
        "Clindamycin ... 6-12 giờ/lần": ("Clindamycin", "6-12 giờ/lần."),
        "Metronidazol ... 6 giờ/lần": ("Metronidazol", "giờ/lần."),
    }
    for name, (a, b) in whole.items():
        ok = any(c.startswith(a) and c.rstrip().endswith(b) for c in tr.calls)
        check(f"that G2 p3: o '{name}' gui dich nguyen o 1 lan", ok,
              [c for c in tr.calls if a in c or b == c.strip()][:3])
    frag = [c for c in tr.calls if c.strip() in ("chín.", "lưu.", "6-12 giờ/lần.", "từ lợn không nấu",
                                                 "tĩnh mạch 6 giờ/lần. Trẻ", "giờ/lần. Trẻ em 100")]
    check("that G2 p3: khong con manh dong le cua o bang bi dich rieng", not frag, frag)
    kept = (rep.get("page_coverage") or {}).get(1, {}).get("kept_lines") or []
    out = fitz.open(dst)
    an = [(a.type[1], fitz.Rect(a.rect)) for a in (out[0].annots() or [])]
    print("  kept_lines:", kept, "annots:", len(an))
    # moi dong giu goc deu nam duoi 1 vet vang
    words = out[0].get_text("words")
    nohl = []
    for t in kept:
        first = t.split()[0]
        boxes = [fitz.Rect(w[:4]) for w in words if w[4] == first]
        if boxes and not any(r.intersects(b) for b in boxes for ty, r in an if ty == "Highlight"):
            nohl.append(t)
    check("that G2 p3: moi dong/o giu goc deu co vet vang trong file", not nohl, nohl)
    pm = out[0].get_pixmap(dpi=110, clip=fitz.Rect(0.08 * out[0].rect.width, 0.08 * out[0].rect.height,
                                                  0.85 * out[0].rect.width, 0.33 * out[0].rect.height))
    pm.save(os.path.join(D, "g2p3_bang.png"))
    print("  anh bang:", os.path.join(D, "g2p3_bang.png"))


def digit_confusable():
    """F5: 'gp 41' OCR doc thanh 'gp 4Ì' (G2 tr.8) -> phai vao danh sach to vang; ma hop le khong."""
    from app.ocr_engine import flag_number_layout

    def mk(t):
        return {"text": t, "words": [{"text": w, "conf": 95} for w in t.split()]}

    got = flag_number_layout([mk("các kháng thể kháng glycoprotein vỏ như gp 120, gp 4Ì mặc dù")])
    check("F5 OCR: '4Ì' (so 41 doc nham) -> to vang", "4Ì" in got, got)
    ok = flag_number_layout([mk("CD4 IgG1 gp120 LEC15 TAP1 uống 2l nước 1,5đ T7 (28/11) 6-12 giờ/lần")])
    check("F5 OCR: ma/so hop le (CD4, IgG1, gp120, 2l, 1,5đ) KHONG bi to", not ok, ok)


digit_confusable()
synthetic()
real_page()
print(f"\n{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
    sys.exit(1)
