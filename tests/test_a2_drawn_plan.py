"""A2/N16 (1.6.8): kiem trang DA VE so voi ke hoach - moi doan dich phai co DUNG so lan ke hoach.

Duong that translate_pdf_layout (trang so, Google gia, cai dat mac dinh that):
  D1 trang binh thuong -> 0 INV-07, 0 bao nham.
  D2 BAN CO Y HONG: insert_textbox ve moi doan 2 lan (ban sao thu 2 o cho trong) -> INV-07 + vang ca 2 cho.
  D3 2 doan goc giong het nhau (ke hoach 2 lan, ve 2 lan) -> KHONG bao.
  D4 nhan ngan (< 6 tu) lap -> KHONG xet (co the lap that).
Chay: OMP_THREAD_LIMIT=1 python tests/test_a2_drawn_plan.py ; A2_TREE=<cay 1.6.7> -> D2 phai FAIL.
"""
import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("A2_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

PASSED, FAILS = 0, []
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

P1 = "The immune system protects the body against infection by many different microorganisms."
P2 = "Lymphocytes recognise antigens through specific receptors on their cell surface."
LBL = "Figure 3.1"
_MAP = {
    P1: "Hệ miễn dịch bảo vệ cơ thể chống lại nhiễm trùng do nhiều vi sinh vật khác nhau.",
    P2: "Tế bào lympho nhận diện kháng nguyên qua các thụ thể đặc hiệu trên bề mặt tế bào.",
    "Figure": "Hình",
}


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:300]}")


def _fake_g(text, src, dst):
    out = text
    for k, v in _MAP.items():
        out = out.replace(k, v)
    return out


def _src_pdf(paras):
    td = tempfile.mkdtemp()
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    y = 80
    for t in paras:
        pg.insert_textbox(fitz.Rect(60, y, 535, y + 40), t, fontsize=11, fontfile=FONT, fontname="dv")
        y += 60
    p = os.path.join(td, "src.pdf")
    d.save(p)
    return p, td


def _run(paras, broken=False):
    T._google_translate = _fake_g
    try:
        GB.GOOGLE_PACE.GAP = 0.0
    except Exception:  # noqa: BLE001
        pass
    src, td = _src_pdf(paras)
    st = dict(config.DEFAULT_SETTINGS)
    st.update({"translate_provider": "google", "translate_delay": 0, "libretranslate_url": "",
               "output_dir": tempfile.mkdtemp()})
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._use_browser = lambda: False
    tr._online_possible = lambda: True
    tr._glitch_sleep = lambda s: None
    opts = dict(st, src_lang="en", dst_lang="vi", overwrite=True)
    dst = os.path.join(td, "out.pdf")
    orig = fitz.Page.insert_textbox
    if broken:
        def twice(self, rect, buffer, *a, **k):
            rc = orig(self, rect, buffer, *a, **k)
            r = fitz.Rect(rect)
            if any(v in str(buffer) for v in _MAP.values()):
                orig(self, fitz.Rect(r.x0, r.y0 + 400, r.x1, r.y1 + 400), buffer, *a, **k)  # ban sao o cho trong
            return rc
        fitz.Page.insert_textbox = twice
    try:
        rep = P.translate_pdf_layout(src, dst, tr, opts, "tesseract")
    finally:
        fitz.Page.insert_textbox = orig
    o = fitz.open(dst)[0]
    hl = [fitz.Rect(a.rect) for a in (o.annots() or []) if a.type[1] in ("Highlight", "Square")]
    v7 = [v for v in rep.get("inv_violations", []) if v.get("code") == "INV-07"]
    return rep, o, hl, v7


def _covered(o, hl, text):
    """moi lan xuat hien cua chu dau doan dich co nam duoi 1 vang khong"""
    first = text.split()[0]
    ws = [fitz.Rect(w[:4]) for w in o.get_text("words") if w[4] == first]
    return ws, all(any((h & w).get_area() >= 0.5 * w.get_area() for h in hl) for w in ws)


def main():
    rep, o, hl, v7 = _run([P1, P2, LBL])
    txt = o.get_text("text")
    check("D0 trang dich co ban dich (duong that chay)", _MAP[P1].split()[0] in txt and "Hình" in txt, txt[:200])
    check("D1 trang binh thuong -> 0 INV-07", not v7, v7)
    rep, o, hl, v7 = _run([P1, P2, LBL], broken=True)
    ws, cov = _covered(o, hl, _MAP[P1])
    check("D2 ve 2 lan (ban co y hong) -> INV-07", len(v7) >= 2, rep.get("inv_violations"))
    check("D2b ca 2 cho lap deu vang", len(ws) >= 2 and cov, (len(ws), len(hl)))
    rep, o, hl, v7 = _run([P1, P1, LBL])
    check("D3 2 doan goc giong het (ke hoach 2) -> KHONG bao", not v7, v7)
    rep, o, hl, v7 = _run([LBL, LBL, P2])
    check("D4 nhan ngan lap -> KHONG xet", not v7, v7)
    print(f"\nPASSED {PASSED}, FAILED {len(FAILS)}")
    sys.exit(1 if FAILS else 0)


main()
