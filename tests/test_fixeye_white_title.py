"""FIXEYE-1 (EYEBALL 01/12/2026): ban dich Anh->Viet cua sach that mat 16 cum chu TRANG
tren thanh MAU (tieu de bang 3.1/5.7/12.2, "Case 5.5", nhan Hinh 1.41/14.22): o xoa chu
cu to TRANG che mat thanh mau, ban dich viet chu trang -> vo hinh.

Goi ham THAT translate_pdf_layout (translator gia chi doi chu). Do doc lap voi app: ve
anh ban dich, trong vung moi cum chu trang goc dem diem anh MAU NEN (giong mau thanh o
ban goc) va diem anh CHU (tuong phan manh voi nen).
Chay: python tests/test_fixeye_white_title.py   (FIXEYE_TREE=<cay cu> de chay tren cay cu)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402
import numpy as np  # noqa: E402

from app import pdf_translate as P  # noqa: E402

PASSED, FAILS = 0, []
D = os.environ.get("FIXEYE_OUT") or tempfile.mkdtemp(prefix="fixeye1_")
os.makedirs(D, exist_ok=True)
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
REAL = os.environ.get("FIXEYE_REAL1A") or (
    "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/eyeball/1a_Sach_tieng_Anh_10_trang_GOC.pdf")


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:400]}")


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return "Bảng dịch " + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return "Bảng dịch " + text


def region(pg, rect, dpi=150):
    pm = pg.get_pixmap(dpi=dpi, clip=rect, alpha=False)
    return np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.h, pm.w, pm.n)[:, :, :3].astype(int)


def bar_and_ink(src_pg, out_pg, rect):
    """(phan diem anh ban dich co mau ~ mau nen thanh goc, phan diem anh tuong phan manh
    voi mau do = chu nhin thay duoc)."""
    a = region(src_pg, rect).reshape(-1, 3)
    b = region(out_pg, rect).reshape(-1, 3)
    bar = np.median(a, axis=0)
    d = np.abs(b - bar).sum(axis=1)
    own = np.median(b, axis=0)  # nen THAT cua ban dich trong vung nay
    d2 = np.abs(b - own).sum(axis=1)
    return float((d < 60).mean()), float((d2 > 300).mean()), tuple(int(v) for v in bar)


def yellow_spot(out_pg, rect, bar=None):
    """FIXC5C §20.6 (luat user: cho loi = NEN VANG DAC, chu doc duoc): (phan diem anh vang dac, phan diem anh chu toi
    KHAC mau thanh goc - mau thanh toi khong duoc tinh la chu)."""
    b = region(out_pg, rect).reshape(-1, 3)
    yel = (b[:, 0] > 225) & (b[:, 1] > 195) & (b[:, 2] < 90)
    dark = b.sum(axis=1) < 200
    if bar is not None:
        dark &= np.abs(b - np.asarray(bar)).sum(axis=1) > 90
    return float(yel.mean()), float(dark.mean())


def spot_ok(src_pg, out_pg, rect, bar_min, ink_min):
    """Cum chu trang tren thanh mau DAT neu: (a) giu mau thanh + chu thay duoc (FIXEYE-4, khong bi danh dau), HOAC
    (b) la cho loi da danh dau: nen vang dac + chu toi doc duoc (FIXC5C)."""
    bar, ink, col = bar_and_ink(src_pg, out_pg, rect)
    if bar >= bar_min and ink >= ink_min:
        return True, bar, ink, col
    yel, dark = yellow_spot(out_pg, rect, col)
    return (yel >= 0.30 and dark >= 0.01), bar, ink, col


def synthetic():
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.draw_rect(fitz.Rect(60, 100, 535, 124), color=None, fill=(0.0, 0.37, 0.59))  # thanh xanh
    pg.insert_text((66, 117), "Table 3.1 The human immunoglobulins.", fontsize=11, color=(1, 1, 1))
    pg.draw_rect(fitz.Rect(60, 300, 300, 322), color=None, fill=(0.72, 0.25, 0.27))  # thanh do
    pg.insert_text((66, 316), "Symptomatic infection", fontsize=10, color=(1, 1, 1))
    y = 400
    for i in range(6):
        pg.insert_text((60, y), f"Ordinary body text line number {i} about the immune response.", fontsize=10)
        y += 14
    p = os.path.join(D, "syn.pdf")
    doc.save(p)
    return p


def t_synthetic():
    src = synthetic()
    dst = os.path.join(D, "syn-vi.pdf")
    P.translate_pdf_layout(src, dst, Tr(), dict(OPTS))
    s, o = fitz.open(src)[0], fitz.open(dst)[0]
    for name, rect in (("thanh xanh", fitz.Rect(62, 102, 300, 122)), ("thanh do", fitz.Rect(62, 302, 200, 320))):
        ok, bar, ink, col = spot_ok(s, o, rect, 0.5, 0.03)
        yel, dark = yellow_spot(o, rect, col)
        check(f"tong hop: {name} giu mau nen + chu doc duoc, hoac cho loi vang dac + chu toi (nen {bar:.2f}, "
              f"tuong phan {ink:.3f}, vang {yel:.2f}, chu toi {dark:.3f}, mau goc {col})", ok)
    # phan thanh do KHONG co chu van giu mau (o vang chi dung cho chu, khong to ca thanh)
    bar, _ink, _col = bar_and_ink(s, o, fitz.Rect(215, 302, 298, 320))
    check(f"tong hop: phan thanh do ngoai cum chu van giu mau nen (do {bar:.2f})", bar >= 0.9)
    txt = o.get_text()
    check("tong hop: tieu de da dich (chu 'Bảng dịch Table 3.1' co trong lop chu)", "Bảng dịch Table" in txt, txt[:200])
    # than bai chu den tren nen trang: chu goc bi go, chu dich den (hanh vi cu giu nguyen)
    bar, ink, _ = bar_and_ink(s, o, fitz.Rect(60, 392, 535, 470))
    check(f"tong hop: than bai chu den van co chu (do {ink:.3f})", ink >= 0.03)


def t_real():
    if not os.path.exists(REAL):
        print("[SKIP] khong co ban goc that (tep rieng tu cua nguoi dung)")
        return
    sd = fitz.open(REAL)
    sub = fitz.open()
    pages = [1, 3, 4, 8, 9]  # trang 2, 4, 5, 9, 10 cua 1a (EYEBALL)
    for p in pages:
        sub.insert_pdf(sd, from_page=p, to_page=p)
    src = os.path.join(D, "real5.pdf")
    sub.save(src)
    dst = os.path.join(D, "real5-vi.pdf")
    P.translate_pdf_layout(src, dst, Tr(), dict(OPTS))
    s_doc, o_doc = fitz.open(src), fitz.open(dst)
    n_spot = n_bar_ok = n_ink_ok = 0
    bad = []
    for k in range(len(pages)):
        s, o = s_doc[k], o_doc[k]
        for b in s.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    if sp["color"] != 0xFFFFFF or len(sp["text"].strip()) < 3:
                        continue
                    r = fitz.Rect(sp["bbox"])
                    ok, bar, ink, col = spot_ok(s, o, r, 0.4, 0.003)
                    if max(col) > 235 and min(col) > 235:
                        continue  # nen goc trang (chu trang an co y) - khong thuoc loi nay
                    n_spot += 1
                    n_bar_ok += bar >= 0.4
                    n_ink_ok += ink >= 0.003
                    if not ok:
                        bad.append((pages[k] + 1, sp["text"][:30], round(bar, 2), round(ink, 3)))
    print(f"   sach that: {n_spot} cum chu trang tren nen mau; nen giu {n_bar_ok}, chu thay {n_ink_ok}")
    check(f"sach that: >=10 cum chu trang tren nen mau duoc do (do {n_spot})", n_spot >= 10)
    check("sach that: MOI cum giu mau nen + chu nhin thay duoc", not bad and n_spot > 0, bad[:12])


for fn in (t_synthetic, t_real):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        FAILS.append(fn.__name__)
        print(f"[FAIL] {fn.__name__}: {type(e).__name__}: {e}")

print(f"\n{PASSED} passed, {len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
