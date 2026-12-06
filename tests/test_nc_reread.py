"""PREP-8 N-C (muc 12d): doan phong hong (khong ToUnicode/Encoding -> ky tu dieu khien) -> doc lai chu bang OCR
THAT (ocr_page, Tesseract) tu hinh trang, dich theo chu doc duoc, VAN to vang 'src_bad'. Cai dat nc_reread_bad_font
MAC DINH TAT. Trang PDF tao bang PyMuPDF + DejaVu (Type0 Identity-H, subset), xoa ToUnicode -> MuPDF tra '7KH\\x03WK...'.
Do: chu GUI DICH (bo dich gia ghi lai) co tu dung ('immune', 'cells', 'thymus') khi BAT; TAT = nhu 1.6.7 (rac).
Trang tot (khong hong) BAT -> 0 doan doc lai, chu gui dich giong het TAT (khong kich hoat nham).
Chay: OMP_THREAD_LIMIT=1 python tests/test_nc_reread.py ; SD_SRC=<cay cu> -> FAIL."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


check("D1 mac dinh nc_reread_bad_font = False", C.DEFAULT_SETTINGS.get("nc_reread_bad_font") is False)
TMP = tempfile.mkdtemp()
DV = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
L1, L2 = "The thymus is where immune T cells mature.", "Regulatory cells prevent autoimmune disease."


def mk(path, strip):
    d = fitz.open()
    p = d.new_page()
    p.insert_text((72, 100), L1, fontsize=13, fontfile=DV, fontname="DV")
    p.insert_text((72, 118), L2, fontsize=13, fontfile=DV, fontname="DV")
    d.subset_fonts()
    if strip:  # phong mat bang ma (kieu file that hong: Type0 Identity-H, khong ToUnicode -> '7KH\x03WK...')
        for x in range(1, d.xref_length()):
            if d.xref_get_key(x, "Type") == ("name", "/Font"):
                d.xref_set_key(x, "ToUnicode", "null")
    d.save(path)


good = os.path.join(TMP, "good.pdf")
bad = os.path.join(TMP, "bad.pdf")
mk(good, False)
mk(bad, True)
print("  chu trich tu file hong:", repr(fitz.open(bad)[0].get_text()[:80]))


class Tr:
    def __init__(self):
        self.sent = []

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.sent.append(text)
        return "Bản dịch: " + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst)


def run(path, on):
    tr = Tr()
    o = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
    if on:
        o["nc_reread_bad_font"] = True
    out = os.path.join(TMP, f"o_{os.path.basename(path)}_{int(on)}.pdf")
    rep = P.translate_pdf_layout(path, out, tr, o)
    notes = [a.info.get("content", "") for p in fitz.open(out) for a in (p.annots() or ())]
    return " ".join(tr.sent), rep, notes, out


s0, r0, n0, _o0 = run(bad, False)
s1, r1, n1, o1 = run(bad, True)
print("  TAT gui dich:", repr(s0[:90]))
print("  BAT gui dich:", repr(s1[:90]))
words = ["thymus", "immune", "cells", "Regulatory", "autoimmune"]
check("N1 TAT (1.6.7): chu gui dich la rac (khong co tu that)", not any(w in s0 for w in words), s0[:120])
hit = [w for w in words if w in s1]
check("N2 BAT: chu gui dich doc lai dung >= 4/5 tu that", len(hit) >= 4, (hit, s1[:160]))
check("N3 BAT: bao cao dem nc_reread + canh bao 3 thu tieng (vi)", (r1.get("nc_reread") or {}).get(1, 0) >= 1
      and any("đọc lại bằng OCR" in w for w in r1.get("warnings", [])), (r1.get("nc_reread"), r1.get("warnings", [])[:4]))
check("N4 BAT: van TO VANG 'không giải mã được' (nguoi dung so ban goc)", any("không giải mã được" in n for n in n1), n1[:4])
check("N5 BAT: khong con ky tu dieu khien trong chu gui dich", not P._src_bad_chars(s1), repr(s1[:80]))
ot = fitz.open(o1)[0].get_text()
print("  BAT chu trong file dich:", repr(ot[:100]))
check("N8 BAT: file dich CO ban dich ('Bản dịch'), doan duoc tinh da dich, khong con rac ma glyph",
      "Bản dịch" in ot and r1.get("translated_blocks", 0) >= 1 and not P._src_bad_chars(ot) and "7KH" not in ot,
      (ot[:120], r1.get("translated_blocks"), r1.get("failure_reasons")))
g0, rg0, ng0, _ = run(good, False)
g1, rg1, ng1, _ = run(good, True)
check("N6 trang TOT + BAT: 0 doan doc lai, chu gui dich giong het TAT, vet vang giong", not rg1.get("nc_reread")
      and g0 == g1 and ng0 == ng1, (rg1.get("nc_reread"), g0[:60], g1[:60]))
from app.warn_i18n import TEMPLATES  # noqa: E402

t = TEMPLATES.get("nc_reread") or {}
check("N7 chuoi canh bao co du vi/en/fr va cung {n}", all("{n}" in t.get(k, "") for k in ("vi", "en", "fr")), t)
pix = fitz.open(o1)[0].get_pixmap(dpi=90, clip=fitz.Rect(40, 60, 560, 200))
pix.save(os.path.join(os.environ.get("NC_EYE", TMP), "nc_on.png"))
bad_ = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad_ else 'FAILED'} {len(R) - len(bad_)}/{len(R)}")
sys.exit(1 if bad_ else 0)
