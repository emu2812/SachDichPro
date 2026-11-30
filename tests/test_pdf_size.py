"""MEM (G10): dung luong PDF dich - subset font nhung.

Do that truoc khi sua (MEM/REPORT_MEM.md): moi PDF dich nhung NGUYEN FILE font
ban dich (DejaVu/Arial/Times...) -> real_book 2 trang 50 KB -> 837 KB (font 88%).
Sua: exporter.subset_fonts_file() chay sau MOI lan luu PDF (bo cuc, song ngu
XObject, song ngu fitz) - subset tren ban sao, kiem tung trang (pixel + chu)
roi moi thay; loi -> giu file day du.

Test nay (chay 3 lan, ket qua phai giong het):
  S1-S6  translate_pdf_layout that (translator Google gia, trang co lop chu,
         so lieu + bang): file nho hon han, pixel MOI trang giong het ban khong
         subset (render 110 dpi), get_text giong het, tim chu tieng Viet duoc,
         font sau la subset (tien to ABCDEF+).
  F1-F4  fail-soft: subset loi / kiem chung lech -> file goc GIU NGUYEN tung
         byte, khong file tam con sot; file khong font nhung -> khong lam.
  B1-B3  song ngu fitz + song ngu XObject: font subset, pixel giong het.
  C1     moi cho .save( PDF trong exporter/pdf_translate deu di qua subset.
python tests/test_pdf_size.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glob  # noqa: E402
import hashlib  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import exporter as E  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


_MAP = str.maketrans(
    {
        "a": "á",
        "e": "ề",
        "o": "ơ",
        "u": "ư",
        "i": "ị",
        "d": "đ",
        "y": "ỳ",
        "A": "Á",
        "E": "Ề",
        "O": "Ơ",
        "U": "Ư",
        "I": "Ị",
    }
)


def _fake_vi(text):
    return re.sub(
        r"__\w+?__|[A-Za-z]+",
        lambda m: m.group(0) if m.group(0).startswith("__") else m.group(0).translate(_MAP),
        text,
    )


class _FakeBrowser:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None, **k):
        return _fake_vi(text)

    def is_open(self):
        return True

    def show(self):
        return True

    def cancel(self):
        return True

    def close(self):
        return True


def make_src(path):
    d = fitz.open()
    for k in range(3):
        p = d.new_page(width=595, height=842)
        p.insert_text((50, 60), f"Chapter {k + 1}. Heart failure", fontsize=16, fontname="hebo")
        y = 100
        for s in (
            "Heart failure affects over 64 million people worldwide.",
            "The left ventricle fails to pump sufficient blood.",
            "Diagnosis relies on echocardiography and BNP levels above 100 pg/mL.",
            "Treatment starts with inhibitors and beta-blockers.",
        ):
            p.insert_text((50, y), s, fontsize=11, fontname="helv")
            y += 22
        # bang so lieu
        for r, row in enumerate(
            (("Drug", "Dose", "Times"), ("Metoprolol", "25 mg", "2"), ("Furosemide", "40 mg", "1"))
        ):
            for c, cell in enumerate(row):
                rect = fitz.Rect(50 + c * 150, 260 + r * 24, 200 + c * 150, 284 + r * 24)
                p.draw_rect(rect, color=(0, 0, 0), width=0.6)
                p.insert_text((rect.x0 + 4, rect.y1 - 7), cell, fontsize=10, fontname="helv")
    d.save(path)
    d.close()


def run_layout(src, dst, subset=True):
    st = dict(C.load_settings())
    st.update({"translate_delay": 0.0, "glossary": {}})
    tr = T.Translator(
        st,
        tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
        browser_client_factory=_FakeBrowser,
    )
    tr._browser_unavailable = False
    orig = P._subset_fonts_file
    if not subset:
        P._subset_fonts_file = lambda *a, **k: None
    try:
        return P.translate_pdf_layout(
            src, dst, tr, {**st, "src_lang": "en", "dst_lang": "vi", "overwrite": True}
        )
    finally:
        P._subset_fonts_file = orig


def font_names(path):
    d = fitz.open(path)
    names = []
    for x in range(1, d.xref_length()):
        t, v = d.xref_get_key(x, "FontFile2")
        if t != "xref":
            t, v = d.xref_get_key(x, "FontFile")
        if t == "xref":
            names.append(d.xref_get_key(x, "FontName")[1])
    d.close()
    return names


def same_render(a_path, b_path, dpi=110):
    a, b = fitz.open(a_path), fitz.open(b_path)
    try:
        if len(a) != len(b):
            return False, "so trang khac"
        for i in range(len(a)):
            if a[i].get_pixmap(dpi=dpi).samples != b[i].get_pixmap(dpi=dpi).samples:
                return False, f"pixel trang {i + 1}"
            if a[i].get_text("text") != b[i].get_text("text"):
                return False, f"chu trang {i + 1}"
        return True, f"{len(a)} trang"
    finally:
        a.close()
        b.close()


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


work = tempfile.mkdtemp()
src = os.path.join(work, "src.pdf")
make_src(src)
sizes = []
for rnd in range(3):
    ref = os.path.join(work, f"ref{rnd}.pdf")
    out = os.path.join(work, f"out{rnd}.pdf")
    run_layout(src, ref, subset=False)
    rep = run_layout(src, out, subset=True)
    fs = rep.get("font_subset") or {}
    s_ref, s_out = os.path.getsize(ref), os.path.getsize(out)
    sizes.append(s_out)
    check(
        f"S1[{rnd}] subset chay ok, kiem chung du trang",
        fs.get("status") == "ok" and fs.get("verified_pages") == 3,
        str(fs),
    )
    check(
        f"S2[{rnd}] file nho hon han ban khong subset (<= 40%)",
        s_out <= 0.4 * s_ref,
        f"{s_ref} -> {s_out} B",
    )
    ok, why = same_render(ref, out)
    check(f"S3[{rnd}] pixel + get_text MOI trang giong het", ok, why)
    d = fitz.open(out)
    words = [w[4] for w in d[0].get_text("words") if re.search(r"[ơưề]", w[4])]
    hit = bool(words) and bool(d[0].search_for(words[0]))
    d.close()
    check(
        f"S4[{rnd}] tim chu tieng Viet trong file subset duoc",
        hit,
        words[0] if words else "khong co tu",
    )
    names = font_names(out)
    check(
        f"S5[{rnd}] moi font nhung deu la subset (ABCDEF+)",
        names and all(re.match(r"^/[A-Z]{6}\+", n) for n in names),
        str(names),
    )
    check(
        f"S6[{rnd}] khong con file tam .sachdich-subset-*",
        not glob.glob(os.path.join(work, ".sachdich-subset-*")),
    )
# TRIAGE2: CI #3 lech 1 byte [100461, 100460, 100461] du pixel + chu MOI trang giong
# het (S3). Tren VM/PC chi /ID (ngau nhien, do dai co dinh) khac. Khi lech: ghi CHO
# KHAC DAU TIEN (offset + ngu canh) de biet doi tuong nao thay doi - khong noi long.
_s7 = ""
if len(set(sizes)) != 1:
    _bs = [open(os.path.join(work, f"out{r}.pdf"), "rb").read() for r in range(3)]
    for _r in (1, 2):
        _a, _b = _bs[0], _bs[_r]
        _i = next((k for k in range(min(len(_a), len(_b))) if _a[k] != _b[k]), min(len(_a), len(_b)))
        _s7 += f" | out0 vs out{_r}: khac tu byte {_i}: {_a[max(0, _i - 120):_i + 40]!r} / {_b[max(0, _i - 120):_i + 40]!r}"
# CI #5 chung minh: cho khac DUY NHAT la /ID cua trailer (ma ngau nhien theo chuan
# PDF; doi khi ID thu 2 duoc viet dang chuoi (...) thay vi <hex> nen dai/ngan 1 byte).
# Kiem CHAT: moi byte truoc 'trailer' phai giong het, trailer giong het sau khi bo /ID.
def _s7_norm(b):
    k = b.rfind(b"trailer")
    head, tail = (b[:k], b[k:]) if k >= 0 else (b, b"")
    k2 = tail.find(b"/ID[")
    if k2 >= 0:
        # /ID[...] co the chua chuoi (...) voi ky tu ']' thoat; cat toi ']' sau 2 phan tu
        rest = tail[k2 + 4:]
        depth_end = rest.find(b"]/") if b"]/" in rest else rest.find(b"]>>")
        if depth_end < 0:
            depth_end = rest.find(b"]")
        tail = tail[:k2] + rest[depth_end + 1:]
    tail = re.sub(rb"startxref\s*\d+", b"startxref", tail)
    return head, tail
_s7_bs = [open(os.path.join(work, f"out{r}.pdf"), "rb").read() for r in range(3)]
_s7_ok = len({_s7_norm(b) for b in _s7_bs}) == 1
check("S7 3 lan chay: noi dung giong het tung byte (chi /ID ngau nhien duoc khac)", _s7_ok,
      str(sizes) + ("" if _s7_ok else _s7))

# ---------------------------------------------------------------- fail-soft
ref = os.path.join(work, "ref0.pdf")
f1 = os.path.join(work, "f1.pdf")
shutil.copy(ref, f1)
h0 = sha(f1)
_orig_sub = fitz.Document.subset_fonts


def _boom(self, *a, **k):
    raise RuntimeError("subset gia loi")


fitz.Document.subset_fonts = _boom
try:
    r = E.subset_fonts_file(f1)
finally:
    fitz.Document.subset_fonts = _orig_sub
check(
    "F1 subset loi -> status loi, file GIU NGUYEN tung byte, khong file tam",
    r["status"] == "loi"
    and sha(f1) == h0
    and not glob.glob(os.path.join(work, ".sachdich-subset-*")),
    str(r),
)

# kiem chung lech: lam hong font sau subset (bo het glyph) -> phai bi phat hien
_orig_pix = fitz.Page.get_pixmap
_calls = {"n": 0}


def _pix_diff(self, *a, **k):
    pm = _orig_pix(self, *a, **k)
    _calls["n"] += 1
    if _calls["n"] % 2 == 0:  # lan render thu 2 (file subset) -> doi 1 diem anh
        pm.set_pixel(0, 0, (255, 0, 0) if pm.pixel(0, 0) != (255, 0, 0) else (0, 0, 255))
    return pm


fitz.Page.get_pixmap = _pix_diff
try:
    r = E.subset_fonts_file(f1)
finally:
    fitz.Page.get_pixmap = _orig_pix
check(
    "F2 kiem chung pixel lech -> KHONG thay file, giu font day du",
    r["status"] == "loi" and sha(f1) == h0 and "hinh hien thi khac" in r.get("error", ""),
    str(r),
)
nofont = os.path.join(work, "nofont.pdf")
d = fitz.open()
d.new_page().insert_text((50, 50), "helv only", fontname="helv")
d.save(nofont)
d.close()
h1 = sha(nofont)
r = E.subset_fonts_file(nofont)
check(
    "F3 file khong co font nhung -> 'khong_can', khong dong vao file",
    r["status"] == "khong_can" and sha(nofont) == h1,
    str(r),
)
r = E.subset_fonts_file(os.path.join(work, "khong_ton_tai.pdf"))
check("F4 duong dan sai -> khong raise, status loi", r["status"] == "loi", str(r))

# ---------------------------------------------------------------- song ngu
pages = [
    {
        "page_no": 0,
        "orig": "Heart failure affects the left ventricle.",
        "trans": "Suy tim ảnh hưởng tới tâm thất trái. Điều trị bằng thuốc ức chế.",
    }
]
bi = os.path.join(work, "bi.pdf")
try:
    E.export_bilingual_pdf_fitz(bi, "Sách thử", pages, dst_lang="vi", src_lang="en")
    names = font_names(bi)
    check(
        "B1 song ngu fitz: font nhung la subset",
        names and all(re.match(r"^/[A-Z]{6}\+", n) for n in names),
        str(names),
    )
except Exception as e:  # noqa: BLE001
    check("B1 song ngu fitz: font nhung la subset", False, repr(e))
dual = os.path.join(work, "dual.pdf")
dual_ref = os.path.join(work, "dual_ref.pdf")
_os = E.subset_fonts_file
E.subset_fonts_file = lambda *a, **k: None
try:
    E.export_bilingual_pdf_xobject(src, ref, dual_ref, style="side-by-side")
finally:
    E.subset_fonts_file = _os
_out, drep = E.export_bilingual_pdf_xobject(src, ref, dual, style="side-by-side")
check(
    "B2 song ngu XObject: subset ok + nho hon",
    (drep.get("font_subset") or {}).get("status") == "ok"
    and os.path.getsize(dual) < os.path.getsize(dual_ref),
    f"{os.path.getsize(dual_ref)} -> {os.path.getsize(dual)}",
)
ok, why = same_render(dual_ref, dual)
check("B3 song ngu XObject: pixel + chu moi trang giong het", ok, why)

# ---------------------------------------------------------------- scan ghep dai
# MEM (G10): trang scan ghep tu NHIEU dai anh JPEG (nhu bia that 1.pdf) truoc day
# bi chen them anh render 300 dpi PNG (x22 dung luong). OCR thay bang ket qua
# gia (khong can Tesseract) - duong overlay that sau OCR van chay.
import io  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import ocr_engine as OE  # noqa: E402

_ft = _isolate.find_test_font()
_font = ImageFont.truetype(_ft, 40) if _ft else None
W_PX, H_PX = 2480, 3508  # A4 300 dpi
big = Image.new("RGB", (W_PX, H_PX), (250, 248, 240))
dr = ImageDraw.Draw(big)
LINES = [
    "Heart failure affects the left ventricle.",
    "Diagnosis relies on echocardiography.",
    "Treatment starts with beta-blockers.",
]
for k, t in enumerate(LINES):
    dr.text((200, 300 + k * 120), t, fill=(20, 20, 20), font=_font)
strip_src = os.path.join(work, "strips.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
NS = 12
for k in range(NS):
    y0, y1 = k * H_PX // NS, (k + 1) * H_PX // NS
    buf = io.BytesIO()
    big.crop((0, y0, W_PX, y1)).save(buf, format="JPEG", quality=85)
    pg.insert_image(fitz.Rect(0, 842 * y0 / H_PX, 595, 842 * y1 / H_PX), stream=buf.getvalue())
d.save(strip_src)
d.close()
d = fitz.open(strip_src)
check(
    "P1 trang ghep 12 dai anh, khong chu/net ve -> coi la scan thuan (giu anh goc)",
    P._page_is_pure_scan(d[0]) is True and len(d[0].get_image_info()) == NS,
)
d.close()
d = fitz.open(strip_src)
d[0].draw_line((10, 10), (300, 10))
check(
    "P2 co net ve vector -> KHONG coi la scan thuan (duong cu, an toan)",
    P._page_is_pure_scan(d[0]) is False,
)
d.close()
_half = fitz.open()
_hp = _half.new_page(width=595, height=842)
for k in range(NS // 2):  # chi 6/12 dai tren -> phu 50% trang
    y0, y1 = k * H_PX // NS, (k + 1) * H_PX // NS
    buf = io.BytesIO()
    big.crop((0, y0, W_PX, y1)).save(buf, format="JPEG", quality=85)
    _hp.insert_image(fitz.Rect(0, 842 * y0 / H_PX, 595, 842 * y1 / H_PX), stream=buf.getvalue())
check("P3 dai anh chi phu nua trang -> KHONG coi la scan thuan", P._page_is_pure_scan(_hp) is False)
_half.close()


def _fake_ocr(img, src_lang, settings, tesseract_cmd=None, progress=None):
    sx = img.size[0] / W_PX
    blocks = []
    for k, t in enumerate(LINES):
        bb = dr.textbbox((200, 300 + k * 120), t, font=_font)
        blocks.append({"text": t, "bbox": [v * sx for v in bb], "conf": 96, "lang": "en"})
    return {"blocks": blocks, "text": "\n".join(LINES), "warnings": [], "low_conf_words": []}


_orig_ocr = OE.ocr_page
OE.ocr_page = _fake_ocr
try:
    strip_out = os.path.join(work, "strips.vi.pdf")
    st = dict(C.load_settings())
    st.update({"translate_delay": 0.0, "glossary": {}, "ocr_layout_model": False})
    tr = T.Translator(
        st,
        tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
        browser_client_factory=_FakeBrowser,
    )
    tr._browser_unavailable = False
    rep = P.translate_pdf_layout(
        strip_src,
        strip_out,
        tr,
        {**st, "src_lang": "en", "dst_lang": "vi", "overwrite": True},
        tesseract_cmd="tesseract",
    )
finally:
    OE.ocr_page = _orig_ocr
s_in, s_out = os.path.getsize(strip_src), os.path.getsize(strip_out)
check(
    "P4 trang scan ghep dai: nen anh goc giu nguyen (scan_background_native=1)",
    rep.get("scan_background_native") == 1,
    str(rep.get("scan_background_native")),
)
check(
    "P5 dung luong ban dich <= goc + 100 KB (truoc sua: + anh PNG 300 dpi ca trang: +181 KB o day, +6,7 MB bia that)",
    s_out <= s_in + 100_000,
    f"{s_in} -> {s_out} B, dich {rep.get('translated_blocks')} doan",
)
d = fitz.open(strip_out)
_imgs = d[0].get_image_info()
check(
    "P6 khong co anh phu kin trang moi chen them (chi cac dai goc + mieng va nho)",
    not any(fitz.Rect(i["bbox"]).get_area() >= 0.5 * d[0].rect.get_area() for i in _imgs),
    f"{len(_imgs)} anh",
)
_txt = d[0].get_text("text")
check(
    "P7 ban dich co tren trang (chu tieng Viet trich duoc)", "ề" in _txt or "ơ" in _txt, _txt[:80]
)
# vung KHONG co chu (nua duoi trang) phai giong het ban goc tung diem anh
_a = fitz.open(strip_src)
_clip = fitz.Rect(0, 420, 595, 842)
check(
    "P8 vung khong dich (nua duoi) giong het goc tung diem anh",
    _a[0].get_pixmap(dpi=100, clip=_clip).samples == d[0].get_pixmap(dpi=100, clip=_clip).samples,
)
_a.close()
d.close()

# ---------------------------------------------------------------- nguon
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
src_e = open(os.path.join(root, "exporter.py"), encoding="utf-8").read()
src_p = open(os.path.join(root, "pdf_translate.py"), encoding="utf-8").read()
check(
    "C1 moi lan luu PDF fitz (exporter 2 cho + bo cuc) deu goi subset",
    src_e.count("subset_fonts_file(tmp") == 2 and "_subset_fonts_file(dst_path, report" in src_p,
)

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
