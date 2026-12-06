"""Muc I (1.6.8) - CA THU BAT BUOC tren duong THAT translate_pdf_layout (mac dinh that, bo dich gia danh dau).
Moi ca: (a) khong vo; (b) DICH DU: moi cau/nhan goc duoc gui dich HOAC vung do co vang; (c) ban dich ve trong vung
nhin thay cua trang; (d) giu nguyen so trang / xoay / CropBox / anh / muc luc.
Ca: nhan hinh 2-4 chu; anh noi tuyen (BI/ID/EI); chu trong Form XObject; CropBox lech + xoay 0/90/180/270;
phong ten Black/Heavy/Medium; phong thieu /Widths; phong Type3; µ/μ ∆/Δ Ω/Ω; muc luc URI / named-dest /
UTF-16 tieng Viet; hop trang dao (MediaBox x0>x1); trang scan <= 96 dpi. (XFA/AcroForm: test_ks6_forms.py.)

Chay:  python tests/test_section_i_cases.py
       SD_SRC=<cay khac> python tests/test_section_i_cases.py   (chung minh 2 chieu)
"""
import os
import re
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

FAILS, N = [], [0]
TMP = os.path.join(_isolate.ROOT, "sec_i")
os.makedirs(TMP, exist_ok=True)


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(info)[:300]}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class T:
    """Ban dich gia: moi tu >= 2 chu cai -> 'v' + tu dao nguoc (de nhan ra chu da dich); giu so/ky hieu."""

    def __init__(self):
        self.sent = []

    def _tr(self, t):
        self.sent.append(t)
        return re.sub(r"(?<![\w])([^\W\d_]{2,})", lambda m: "v" + m.group(1)[::-1], t)

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self._tr(text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self._tr(text)


def run(src, name, words, extra=None):
    """Dich src; tra (report, out_doc, translator). words = cac tu goc PHAI duoc gui dich (hoac co vang)."""
    t = T()
    out = os.path.join(TMP, name + "_out.pdf")
    o = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "overwrite": True}
    o.update(extra or {})
    try:
        rep = PT.translate_pdf_layout(src, out, t, o)
    except Exception as e:  # noqa: BLE001
        check(f"{name}: khong vo", False, f"{type(e).__name__}: {e}")
        return None, None, t
    check(f"{name}: khong vo + co file", os.path.isfile(out), rep.get("warnings") if rep else None)
    if not os.path.isfile(out):
        return rep, None, t
    od = fitz.open(out)
    sent = " ".join(t.sent)
    notes = " ".join(a.info.get("content", "") for pg in od for a in (pg.annots() or []))
    for w in words:
        check(f"{name}: '{w}' duoc gui dich", w in sent, f"sent={sent[:200]} notes={notes[:120]}")
    return rep, od, t


def visible_ok(od, name, src_doc):
    """Ban dich (chu 'v...') nam trong vung nhin thay (CropBox -> toa do trang) cua trang."""
    for i, pg in enumerate(od):
        r = pg.rect
        bad = [w for w in pg.get_text("words") if w[4].startswith("v") and not fitz.Rect(w[:4]).intersects(r)]
        check(f"{name} p{i + 1}: ban dich nam trong vung nhin thay", not bad, bad[:3])
        n_tr = sum(1 for w in pg.get_text("words") if w[4].startswith("v"))
        check(f"{name} p{i + 1}: co chu da dich tren trang", n_tr > 0, n_tr)
        s = src_doc[i]
        check(f"{name} p{i + 1}: giu xoay {s.rotation}", pg.rotation == s.rotation, pg.rotation)
        check(f"{name} p{i + 1}: giu CropBox", fitz.Rect(pg.cropbox) == fitz.Rect(s.cropbox),
              (pg.cropbox, s.cropbox))


SENT = "The spleen filters blood and removes old red cells."

# 1. nhan hinh 2-4 chu (canh hinh ve)
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), SENT, fontsize=10)
p.draw_rect(fitz.Rect(100, 150, 300, 300), color=(0, 0, 0), width=1)
p.draw_circle(fitz.Point(200, 225), 40, color=(0, 0, 0))
for (x, y), lab in [((110, 170), "Lung"), ((250, 290), "Skin"), ((190, 228), "Gut"), ((120, 280), "Vein")]:
    p.insert_text((x, y), lab, fontsize=8)
f1 = os.path.join(TMP, "i1_labels.pdf")
d.save(f1)
rep, od, t = run(f1, "I1 nhan 2-4 chu", ["spleen", "Lung", "Skin", "Gut", "Vein"])
if od:
    visible_ok(od, "I1", fitz.open(f1))

# 2. anh noi tuyen (BI ... EI) + chu
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), SENT, fontsize=10)
inline = b"q 80 0 0 40 50 100 cm BI /W 4 /H 2 /CS /G /BPC 8 ID \x00\x80\xff\x40\x10\x90\xf0\x30 EI Q"
p.clean_contents()
d.update_stream(p.get_contents()[0], p.read_contents() + b"\n" + inline)
f2 = os.path.join(TMP, "i2_inline.pdf")
d.save(f2)
src_pix = fitz.open(f2)[0].get_pixmap(clip=fitz.Rect(50, 702, 130, 742), dpi=72)
rep, od, t = run(f2, "I2 anh noi tuyen", ["spleen"])
if od:
    out_pix = od[0].get_pixmap(clip=fitz.Rect(50, 702, 130, 742), dpi=72)
    check("I2: vung anh noi tuyen giu nguyen diem anh", src_pix.samples == out_pix.samples)
    visible_ok(od, "I2", fitz.open(f2))

# 3. chu trong Form XObject (show_pdf_page dat trang khac vao)
s = fitz.open()
sp = s.new_page(width=300, height=100)
sp.insert_text((10, 40), "Macrophages engulf bacteria in tissue.", fontsize=10)
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), SENT, fontsize=10)
p.show_pdf_page(fitz.Rect(50, 200, 350, 300), s, 0)
f3 = os.path.join(TMP, "i3_formx.pdf")
d.save(f3)
rep, od, t = run(f3, "I3 Form XObject", ["spleen", "Macrophages", "bacteria"])
if od:
    txt = od[0].get_text()
    check("I3: chu goc trong Form XObject khong con hien (da phu/thay)", "Macrophages" not in txt, txt[:200])
    check("I3: ban dich Form XObject ve 1 lan", txt.count("vsegahporcaM") == 1, txt[:300])
    visible_ok(od, "I3", fitz.open(f3))

# 4. CropBox lech + xoay 0/90/180/270
d = fitz.open()
for rot in (0, 90, 180, 270):
    p = d.new_page(width=595, height=842)
    p.insert_text((120, 180), SENT, fontsize=10)
    p.insert_text((120, 200), f"Rotation case number {rot} for testing.", fontsize=10)
    p.set_cropbox(fitz.Rect(60, 100, 540, 780))
    p.set_rotation(rot)
f4 = os.path.join(TMP, "i4_crop_rot.pdf")
d.save(f4)
rep, od, t = run(f4, "I4 CropBox+xoay", ["spleen", "Rotation"])
if od:
    check("I4: giu so trang", len(od) == 4, len(od))
    visible_ok(od, "I4", fitz.open(f4))

# 5/6/7. phong Black/Heavy/Medium, thieu /Widths, Type3 (tao bang cach doi ten/xoa khoa phong da nhung)
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), "Neutrophils arrive first at infection sites.", fontsize=10, fontname="helv")
p.insert_text((50, 90), "Eosinophils defend against parasites.", fontsize=10, fontname="tiro")
p.insert_text((50, 120), "Basophils release histamine.", fontsize=10, fontname="cour")
f5 = os.path.join(TMP, "i5_fonts.pdf")
d.save(f5)
d = fitz.open(f5)
names = {"helv": "/ABCDEF+Helvetica-Black", "tiro": "/ABCDEF+Times-Heavy", "cour": "/ABCDEF+Courier-Medium"}
for pg in d:
    for (xr, ext, typ, bname, rname, enc) in pg.get_fonts():
        if rname in names:
            d.xref_set_key(xr, "BaseFont", names[rname])
            if rname == "tiro":
                d.xref_set_key(xr, "Widths", "null")  # 6. thieu /Widths
f5b = os.path.join(TMP, "i5b_fonts.pdf")
d.save(f5b)
rep, od, t = run(f5b, "I5/6 phong Black/Heavy/Medium + thieu Widths", ["Neutrophils", "Eosinophils", "Basophils"])
if od:
    visible_ok(od, "I5", fitz.open(f5b))

# 7. Type3: dung trang do PyMuPDF/fitz khong tao Type3 truc tiep -> viet tay luong noi dung + phong Type3 1 ky tu
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), SENT, fontsize=10)
gl = d.get_new_xref()
d.update_object(gl, "<<>>")
d.update_stream(gl, b"500 0 0 0 500 700 d1 0 0 500 700 re f")
t3 = d.get_new_xref()
d.update_object(t3, f"<</Type/Font/Subtype/Type3/FontBBox[0 0 500 700]/FontMatrix[0.001 0 0 0.001 0 0]"
                    f"/CharProcs<</a {gl} 0 R>>/Encoding<</Type/Encoding/Differences[65/a]>>/FirstChar 65/LastChar 65"
                    f"/Widths[500]>>")
res = d.xref_get_key(p.xref, "Resources")
p.clean_contents()
d.update_stream(p.get_contents()[0], p.read_contents() + b"\nBT /T3x 12 Tf 50 600 Td (AAAA) Tj ET")
fx = d.xref_get_key(p.xref, "Resources/Font")
if fx[0] == "dict":
    d.xref_set_key(p.xref, "Resources/Font", fx[1][:-2] + f"/T3x {t3} 0 R>>")
elif fx[0] == "xref":
    fxr = int(fx[1].split()[0])
    d.xref_set_key(fxr, "T3x", f"{t3} 0 R")
f7 = os.path.join(TMP, "i7_type3.pdf")
d.save(f7)
rep, od, t = run(f7, "I7 phong Type3", ["spleen"])
if od:
    check("I7: trang Type3 van xuat du 1 trang", len(od) == 1)

# 8. µ/μ, ∆/Δ, Ω/Ω giu nguyen dang ky tu
fontp = next((f for f in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                          os.path.expanduser("~/workspace/winfonts/arial.ttf")] if os.path.isfile(f)), None)
if fontp:
    d = fitz.open()
    p = d.new_page()
    p.insert_font(fontname="dv", fontfile=fontp)
    p.insert_text((50, 60), "Dose 5 \u00b5g and 5 \u03bcg daily.", fontsize=10, fontname="dv")
    p.insert_text((50, 90), "Change \u2206T and \u0394G measured.", fontsize=10, fontname="dv")
    p.insert_text((50, 120), "Resistance 10 \u2126 and 10 \u03a9 noted.", fontsize=10, fontname="dv")
    f8 = os.path.join(TMP, "i8_symbols.pdf")
    d.save(f8)
    rep, od, t = run(f8, "I8 ky hieu µ/μ ∆/Δ Ω/Ω", ["Dose", "Change", "Resistance"])
    if od:
        txt = od[0].get_text()
        for ch in ("\u00b5", "\u03bc", "\u2206", "\u0394", "\u2126", "\u03a9"):
            check(f"I8: ky tu U+{ord(ch):04X} con tren ban dich (dung dang goc)", ch in txt, txt[:200])
        for n in ("5", "10"):
            check(f"I8: so '{n}' con", n in txt)
else:
    print("INFO khong co phong Unicode - bo qua I8")

# 9. muc luc: URI, named destination, tieu de UTF-16 tieng Viet; lien ket URI tren trang
d = fitz.open()
for k in range(3):
    p = d.new_page()
    p.insert_text((50, 60), f"Chapter {k + 1}: " + SENT, fontsize=10)
d[0].insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 50, 200, 65), "uri": "https://example.org/x"})
d.set_toc([[1, "Chương 1 Miễn dịch học", 1], [1, "Chapter two", 2], [2, "Mục 2.1 Kháng thể", 3]])
f9 = os.path.join(TMP, "i9_toc.pdf")
d.save(f9)
d = fitz.open(f9)
toc_x = d.get_toc(simple=False)
# them 1 muc URI + 1 muc named-dest (viet tay vao cay outline)
first = d.pdf_catalog()
ol = int(d.xref_get_key(first, "Outlines")[1].split()[0])
last = int(d.xref_get_key(ol, "Last")[1].split()[0])
nu = d.get_new_xref()
nd = d.get_new_xref()
d.update_object(nu, f"<</Title(Link URI)/Parent {ol} 0 R/Prev {last} 0 R/Next {nd} 0 R"
                    f"/A<</S/URI/URI(https://example.org/toc)>>>>")
d.update_object(nd, f"<</Title(Named dest)/Parent {ol} 0 R/Prev {nu} 0 R/Dest(chap3)>>")
d.xref_set_key(last, "Next", f"{nu} 0 R")
d.xref_set_key(ol, "Last", f"{nd} 0 R")
cnt = d.xref_get_key(ol, "Count")
try:
    d.xref_set_key(ol, "Count", str(int(cnt[1]) + 2))
except Exception:  # noqa: BLE001
    pass
names_x = d.get_new_xref()
d.update_object(names_x, f"<</Names[(chap3)[{d[2].xref} 0 R/XYZ 0 800 0]]>>")
d.xref_set_key(first, "Names", f"<</Dests {names_x} 0 R>>")
f9b = os.path.join(TMP, "i9b_toc.pdf")
d.save(f9b)
src_toc = fitz.open(f9b).get_toc()
rep, od, t = run(f9b, "I9 muc luc", ["Chapter"])
if od:
    ot = od.get_toc()
    check("I9: so muc trong muc luc giu nguyen", len(ot) == len(src_toc), (src_toc, ot))
    check("I9: tieu de UTF-16 tieng Viet (da dich) con dung dau", any("vnễiM" in e[1] and "vhcịd" in e[1] for e in ot), ot)
    links = [lk.get("uri") for lk in od[0].get_links() if lk.get("kind") == fitz.LINK_URI]
    check("I9: lien ket URI tren trang 1 con", "https://example.org/x" in links, links)
    visible_ok(od, "I9", fitz.open(f9b))

# 10. hop trang dao (MediaBox [x1 y1 x0 y0])
d = fitz.open()
p = d.new_page()
p.insert_text((50, 60), SENT, fontsize=10)
f10a = os.path.join(TMP, "i10a.pdf")
d.save(f10a)
d = fitz.open(f10a)
d.xref_set_key(d[0].xref, "MediaBox", "[595 842 0 0]")
f10 = os.path.join(TMP, "i10_inverted.pdf")
d.save(f10)
rep, od, t = run(f10, "I10 hop trang dao", ["spleen"])
if od:
    visible_ok(od, "I10", fitz.open(f10))

# 11. trang scan <= 96 dpi (anh chu 96 dpi phu ca trang, khong co lop chu)
d = fitz.open()
p = d.new_page()
p.insert_text((50, 80), SENT, fontsize=14)
p.insert_text((50, 110), "Lymph nodes trap antigens from tissue fluid.", fontsize=14)
pix = p.get_pixmap(dpi=96)
d2 = fitz.open()
p2 = d2.new_page()
p2.insert_image(p2.rect, pixmap=pix)
f11 = os.path.join(TMP, "i11_scan96.pdf")
d2.save(f11)
rep, od, t = run(f11, "I11 scan 96 dpi", ["spleen", "Lymph"], {"ocr_lang": "eng"})
if od:
    check("I11: giu 1 trang", len(od) == 1)

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
if FAILS:
    print("FAILS:", FAILS)
    sys.exit(1)
