"""Bo test XUAT FILE & BO CUC theo bao cao VI-Translate §3 (v1.6.4).
Chay:  python tests/test_export_layout.py

8 nhom A-H, moi kiem chung co CHI SO DO cu the:
  A: cau truc file (mo duoc, du trang, marker = 0, 0 byte)
  B: vi tri (lech <= 2pt, khong chong, khong tran canvas, khong lech cot)
  C: tieng Viet (dau tron 100%, co chu >= 10% goc, khong chong doc)
  D: bang (dung o, luoi nguyen)
  E: cong thuc / trang dac biet / trang xoay / trang trang
  F: scan (lop che, tin cay, muc du)
  G: sach 200 trang + song ngu
  H: hoi quy (redact-trang, file rong, PDF khoa)
Dung FakeTranslator (khong can mang) va PDF mau dung bang code.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import io
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Console Windows mac dinh dung cp1252: in chu tieng Viet co dau (vd 'ơ')
# se gay UnicodeEncodeError va lam ca test chet (cung loi nhu test_e2e
# o CI run #23). Ep stdout/stderr sang UTF-8, ky tu la thay bang '?'.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import fitz
from PIL import Image, ImageDraw

from app.exporter import (
    bilingual_style_from_settings,
    export_bilingual_pdf,
    export_bilingual_pdf_xobject,
)
from app.pdf_translate import (
    PDFError,
    _write_mixed_entry,
    extract_blocks,
    resolve_font,
    translate_pdf_layout,
)

tmp = tempfile.mkdtemp()
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200}


def _save(doc, name):
    p = os.path.join(tmp, name)
    doc.save(p)
    doc.close()
    return p


class MapTranslator:
    """FakeTranslator theo bang anh xa; khong co thi tra '[VI] ' + text."""

    def __init__(self, mapping=None):
        self.mapping = mapping or {}

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.mapping.get(text.strip(), "[VI] " + text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


def _words_in_rect(page, rect):
    x0, y0, x1, y1 = rect
    return " ".join(
        w[4]
        for w in page.get_text("words")
        if w[0] >= x0 - 1 and w[2] <= x1 + 1 and w[1] >= y0 - 2 and w[3] <= y1 + 2
    )


def _no_annot(page):
    """FIXEYE-4: o ngan duoc to vang 'lone' -> annot Highlight; PyMuPDF dem ca hinh cua annot trong
    get_drawings -> dem luoi bang tren BAN SAO da bo annot (luoi ke cua trang van phai du nguyen)."""
    d = fitz.open()
    d.insert_pdf(page.parent, from_page=page.number, to_page=page.number, annots=False)
    return d[0]


def _line_items(page):
    return sum(1 for d in _no_annot(page).get_drawings() for it in d["items"] if it[0] == "l")


def _scan_covers(page):
    """fix45: lop che = hinh chu nhat to mau (cach cu) HOAC manh anh inpaint
    (port VI) - moi anh khong phai anh nen ca trang."""
    W, H = page.rect.width, page.rect.height
    fills = [d["rect"] for d in page.get_drawings() if d.get("fill") is not None]
    patches = [
        fitz.Rect(i["bbox"]) for i in page.get_image_info()
        if not (i["bbox"][2] - i["bbox"][0] >= 0.95 * W and i["bbox"][3] - i["bbox"][1] >= 0.95 * H)
    ]
    return fills + patches


def _bg_images(page):
    W, H = page.rect.width, page.rect.height
    return [i for i in page.get_image_info()
            if i["bbox"][2] - i["bbox"][0] >= 0.95 * W and i["bbox"][3] - i["bbox"][1] >= 0.95 * H]


def _render_px(page, x, y):
    pix = page.get_pixmap()
    return pix.pixel(int(x), int(y))


# ================================================================== A: cau truc
print("== A: cau truc file xuat ==")


def _book3(name):
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv"
    )
    p1.insert_text((40, 110), "Patients take medicine twice daily.", fontsize=11, fontname="helv")
    p2 = doc.new_page(width=595, height=842)
    for x in (40, 200, 360):
        p2.draw_line((x, 100), (x, 160))
    for y in (100, 130, 160):
        p2.draw_line((40, y), (360, y))
    for t, x, y in [
        ("Drug", 45, 122),
        ("Dose", 205, 122),
        ("Metformin", 45, 152),
        ("850 mg", 205, 152),
    ]:
        p2.insert_text((x, y), t, fontsize=11, fontname="helv")
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((40, 80), "The treatment continues for six weeks.", fontsize=11, fontname="helv")
    img = Image.new("RGB", (100, 60), (180, 200, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    p3.insert_image(fitz.Rect(40, 120, 140, 180), pixmap=fitz.Pixmap(buf.getvalue()))
    return _save(doc, name)


_srcA = _book3("gA.pdf")
_outA = os.path.join(tmp, "gA-vi.pdf")
_repA = translate_pdf_layout(
    _srcA,
    _outA,
    MapTranslator(
        {
            "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
            "Patients take medicine twice daily.": "Bệnh nhân uống thuốc hai lần mỗi ngày.",
            "The treatment continues for six weeks.": "Việc điều trị kéo dài sáu tuần.",
            "Drug": "Thuốc",
            "Dose": "Liều dùng",
            "Metformin": "Metformin",
            "850 mg": "850 mg",
        }
    ),
    OPTS,
)
_dA = fitz.open(_outA)
check("A1: file dich mo duoc, du 3 trang", len(_dA) == 3, f"trang={len(_dA)}")
check("A2: file dich khong 0 byte", os.path.getsize(_outA) > 1000, f"size={os.path.getsize(_outA)}")
_allA = "".join(_dA[i].get_text("text") for i in range(len(_dA)))
_badA = [m for m in ["__SD", "{v", "<b", "\x00", "\ufffd"] if m in _allA]
check("A3: marker cam = 0", _badA == [], f"marker con sot: {_badA}")
_sA = fitz.open(_srcA)
check(
    "A4: kich thuoc trang giong goc (±0.01pt)",
    all(
        abs(_dA[i].rect.width - _sA[i].rect.width) <= 0.01
        and abs(_dA[i].rect.height - _sA[i].rect.height) <= 0.01
        for i in range(3)
    ),
)
_sA.close()
check(
    "A5: audit sau xuat 0 loi",
    _repA.get("audit") is not None and _repA["audit"]["errors"] == [],
    str((_repA.get("audit") or {}).get("errors")),
)
_dA.close()

# ================================================================== B: vi tri
print("== B: vi tri giu nguyen ==")
_docB = fitz.open()
_pB = _docB.new_page(width=595, height=842)
_pB.insert_text((40, 60), "Heart Failure Review", fontsize=15, fontname="helv")
_pB.insert_text((40, 100), "Left column first line here.", fontsize=11, fontname="helv")
_pB.insert_text((40, 125), "Left column second line here.", fontsize=11, fontname="helv")
_pB.insert_text((320, 100), "Right column first line here.", fontsize=11, fontname="helv")
_pB.insert_text((320, 125), "Right column second line here.", fontsize=11, fontname="helv")
_srcB = _save(_docB, "gB.pdf")
_outB = os.path.join(tmp, "gB-vi.pdf")
_repB = translate_pdf_layout(
    _srcB,
    _outB,
    MapTranslator(
        {
            "Heart Failure Review": "Tổng quan về suy tim",
            "Left column first line here.": "Dòng đầu cột trái ở đây.",
            "Left column second line here.": "Dòng hai cột trái ở đây.",
            "Right column first line here.": "Dòng đầu cột phải ở đây.",
            "Right column second line here.": "Dòng hai cột phải ở đây.",
        }
    ),
    OPTS,
)
_sB = fitz.open(_srcB)
_dB = fitz.open(_outB)
_sb = extract_blocks(_sB[0])
_db = extract_blocks(_dB[0])
check("B0: so block dich = so block goc", len(_db) == len(_sb), f"goc={len(_sb)} dich={len(_db)}")
_drifts = []
for a, b in zip(_sb, _db):
    _drifts.append((abs(b["bbox"][0] - a["bbox"][0]), abs(b["bbox"][1] - a["bbox"][1])))
_max_dx = max((d[0] for d in _drifts), default=99)
_max_dy = max((d[1] for d in _drifts), default=99)
check("B1: lech trai (dx0) <= 2pt", _max_dx <= 2, f"max dx0={_max_dx:.1f}pt")
check("B2: lech tren (dy0) <= 2pt", _max_dy <= 2, f"max dy0={_max_dy:.1f}pt")
check(
    "B3: khong block nao chong nhau (audit E-OVERLAP = 0)",
    not any(e["code"] == "E-OVERLAP" for e in (_repB.get("audit") or {}).get("errors", [])),
    str((_repB.get("audit") or {}).get("errors")),
)
_out_canvas = False
for t in _dB[0].get_texttrace():
    if t.get("type") != 0:
        continue
    x0, y0, x1, y1 = t["bbox"]
    if x0 < -0.5 or y0 < -0.5 or x1 > _dB[0].rect.width + 0.5 or y1 > _dB[0].rect.height + 0.5:
        _out_canvas = True
check("B4: khong span nao vuot canvas", not _out_canvas)
_left = [b for b in _db if b["bbox"][0] < 260]
_right = [b for b in _db if b["bbox"][0] >= 300]
check(
    "B5: cot trai khong tran sang cot phai (x1 <= 262)",
    all(b["bbox"][2] <= 262 for b in _left),
    f"max x1 trai={max((b['bbox'][2] for b in _left), default=0):.1f}",
)
check(
    "B6: cot phai khong tran sang cot trai (x0 >= 318)",
    all(b["bbox"][0] >= 318 for b in _right),
    f"min x0 phai={min((b['bbox'][0] for b in _right), default=0):.1f}",
)
_sB.close()
_dB.close()

# ================================================================== C: tieng Viet
print("== C: tieng Viet + co chu ==")
_docC = fitz.open()
_pC = _docC.new_page(width=595, height=842)
_pC.insert_text((40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
_pC.insert_text(
    (40, 110), "Patients take medicine twice daily for treatment.", fontsize=11, fontname="helv"
)
_pC.insert_text((40, 140), "lowercase start line here for test.", fontsize=11, fontname="helv")
_srcC = _save(_docC, "gC.pdf")
_outC = os.path.join(tmp, "gC-vi.pdf")
_repC = translate_pdf_layout(
    _srcC,
    _outC,
    MapTranslator(
        {
            "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
            "Patients take medicine twice daily for treatment.": "Bệnh nhân uống thuốc hai lần mỗi ngày để điều trị.",
            "lowercase start line here for test.": "dòng bắt đầu bằng chữ thường để kiểm tra.",
        }
    ),
    OPTS,
)
_sC = fitz.open(_srcC)
_dC = fitz.open(_outC)
_tC = _dC[0].get_text("text")
check(
    "C1: dau tieng Viet tron 100% (trich lai dung tung dau)",
    "Tim bơm máu đi khắp cơ thể." in _tC and "Bệnh nhân uống thuốc" in _tC,
    _tC[:120],
)
_sc = extract_blocks(_sC[0])
_dc = extract_blocks(_dC[0])
_ratios = [b["size"] / a["size"] for a, b in zip(_sc, _dc) if a["size"] > 0]
_min_ratio = min(_ratios) if _ratios else 0
check(
    "C2: co chu dich >= 10% co chu goc (san co nho 10%)",
    _min_ratio >= 0.10,
    f"ti le nho nhat={_min_ratio:.2f}",
)
# Khong chong doc: block tren ket thuc truoc khi block duoi bat dau (+2pt).
_overlaps = []
for i in range(len(_dc) - 1):
    if _dc[i]["bbox"][3] > _dc[i + 1]["bbox"][1] + 2:
        _overlaps.append((i, _dc[i]["bbox"], _dc[i + 1]["bbox"]))
check("C3: khong chong doc (block tren khong de len block duoi)", _overlaps == [], str(_overlaps))
_sC.close()
_dC.close()
# C4 (A-25b): leading THUC TE cua doan tieng Viet nhieu dong >= 1.10em.
# Baseline: insert_textbox mac dinh dung leading tu nhien cua font -
# DejaVu 1.08x, Liberation 1.01x (do bang baseline truoc khi sua).
_docC4 = fitz.open()
_pC4 = _docC4.new_page(width=595, height=842)
_pC4.insert_text(
    (40, 80),
    "The treatment of heart failure requires careful monitoring of blood pressure.",
    fontsize=11,
    fontname="helv",
)
_srcC4 = _save(_docC4, "gC4.pdf")
_outC4 = os.path.join(tmp, "gC4-vi.pdf")
translate_pdf_layout(
    _srcC4,
    _outC4,
    MapTranslator(
        {
            "The treatment of heart failure requires careful monitoring of blood pressure.": "Việc điều trị suy tim đòi hỏi phải theo dõi huyết áp một cách cẩn thận "
            "và liên tục trong nhiều tuần liền, đồng thời phải kiểm tra chức năng "
            "thận và điều chỉnh liều lượng thuốc theo từng giai đoạn của bệnh.",
        }
    ),
    OPTS,
)
_dC4 = fitz.open(_outC4)
_origC4, _sizeC4 = [], []
for _b in _dC4[0].get_text("rawdict")["blocks"]:
    if _b["type"] != 0:
        continue
    for _ln in _b["lines"]:
        for _s in _ln["spans"]:
            _origC4.append(_s["origin"][1])
            _sizeC4.append(_s["size"])
_pitchesC4 = [
    (_origC4[i + 1] - _origC4[i]) / _sizeC4[i] for i in range(len(_origC4) - 1) if _sizeC4[i] > 0
]
check(
    "C4: (A-25b) leading thuc te doan TV >= 1.10em",
    len(_pitchesC4) >= 1 and min(_pitchesC4) >= 1.10,
    f"pitch/size={[round(p, 3) for p in _pitchesC4]}",
)
_dC4.close()

# C5 (san 10%, user 2026-11-22): ban dich dai chi vua khi co xuong DUOI
# san cu 55% - truoc day block nay giu nguyen goc, nay phai dich duoc.
# Block dat gan day trang (y=800/842) de ngan sach toi day trang vua du
# phan biet 2 san: can ~57pt o 6.05pt (khong vua) nhung chi ~46pt o 5.5pt.
print("== C5: san co 30% ==")
_LONG_VI = (
    "Đây là một bản dịch rất dài được dùng để kiểm tra việc co chữ xuống dưới sàn cũ, "
    "và nó phải vừa khung nhờ sàn mới thấp hơn rất nhiều."
)
_docC5 = fitz.open()
_pC5 = _docC5.new_page(width=595, height=842)
_pC5.insert_text((72, 800), "Hello world.", fontsize=11, fontname="helv")
_srcC5 = _save(_docC5, "gC5.pdf")
_outC5 = os.path.join(tmp, "gC5-vi.pdf")
_repC5 = translate_pdf_layout(
    _srcC5,
    _outC5,
    MapTranslator({"Hello world.": _LONG_VI}),
    OPTS,
)
_dC5 = fitz.open(_outC5)
_tC5 = _dC5[0].get_text("text")
_sizesC5 = [
    round(_s["size"], 1)
    for _b in _dC5[0].get_text("dict")["blocks"]
    if _b["type"] == 0
    for _ln in _b["lines"]
    for _s in _ln["spans"]
]
check(
    "C5: ban dich dai duoc dich (khong giu nguyen goc)",
    "Đây là một bản dịch rất dài" in _tC5 and "Hello world." not in _tC5,
    _tC5[:80],
)
check(
    "C5: co chu dich duoi san cu 55% (6.05pt) nhung khong duoi san moi 10% (1.1pt)",
    len(_sizesC5) >= 1 and min(_sizesC5) < 6.05 and min(_sizesC5) >= 1.0,
    f"sizes={sorted(set(_sizesC5))}",
)
_dC5.close()

# ================================================================== D: bang
print("== D: bang ==")
_docD = fitz.open()
_pD = _docD.new_page(width=595, height=842)
for x in (40, 200, 360):
    _pD.draw_line((x, 100), (x, 190))
for y in (100, 130, 160, 190):
    _pD.draw_line((40, y), (360, y))
for t, x, y in [
    ("Drug", 45, 122),
    ("Dose", 205, 122),
    ("Metformin", 45, 152),
    ("850 mg", 205, 152),
    ("Amoxicillin", 45, 182),
    ("500 mg", 205, 182),
]:
    _pD.insert_text((x, y), t, fontsize=11, fontname="helv")
_srcD = _save(_docD, "gD.pdf")
_outD = os.path.join(tmp, "gD-vi.pdf")
_repD = translate_pdf_layout(
    _srcD,
    _outD,
    MapTranslator(
        {
            "Drug": "Thuốc",
            "Dose": "Liều dùng",
            "Metformin": "Metformin",
            "850 mg": "850 mg",
            "Amoxicillin": "Amoxicillin",
            "500 mg": "500 mg",
        }
    ),
    OPTS,
)
_sD = fitz.open(_srcD)
_dD = fitz.open(_outD)
_pD2 = _dD[0]
check(
    "D1: moi o dung text (Metformin trai / 850 mg phai, hang 2)",
    "Metformin" in _words_in_rect(_pD2, (40, 130, 200, 160))
    and "850 mg" in _words_in_rect(_pD2, (200, 130, 360, 160)),
    f"trai={_words_in_rect(_pD2, (40, 130, 200, 160))!r} phai={_words_in_rect(_pD2, (200, 130, 360, 160))!r}",
)
check(
    "D2: lieu dung o phai hang 3",
    "500 mg" in _words_in_rect(_pD2, (200, 160, 360, 190)),
    _words_in_rect(_pD2, (200, 160, 360, 190)),
)
check(
    "D3: luoi bang nguyen (7 doan ke)",
    _line_items(_pD2) == _line_items(_sD[0]) == 7,
    f"xuat={_line_items(_pD2)} goc={_line_items(_sD[0])}",
)
check(
    "D4: audit bang 0 loi",
    _repD.get("audit") is not None and _repD["audit"]["errors"] == [],
    str((_repD.get("audit") or {}).get("errors")),
)
_sD.close()
_dD.close()

# ================================================================== E: dac biet
print("== E: cong thuc / trang dac biet / xoay / trang ==")
# Cong thuc noi dong.
_docE = fitz.open()
_pE = _docE.new_page(width=595, height=842)
_pE.insert_text((40, 80), "The energy is ", fontsize=11, fontname="helv")
_pE.insert_text((140, 80), "E = mc2", fontsize=11, fontname="helv")
_pE.insert_text((200, 80), " in this system.", fontsize=11, fontname="helv")
_srcE = _save(_docE, "gE.pdf")
_outE = os.path.join(tmp, "gE-vi.pdf")


class _FormulaTr(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "__SDF0__" in text:
            return text.replace("The energy is", "Năng lượng là").replace(
                "in this system.", "trong hệ này."
            )
        return super().translate_paragraph(text, src, dst, glossary, specialty)


translate_pdf_layout(_srcE, _outE, _FormulaTr(), OPTS)
_dE = fitz.open(_outE)
_tE = _dE[0].get_text("text")
check(
    "E1: cong thuc noi dong giu nguyen ky tu (E = mc2)",
    "E = mc2" in _tE and "Năng lượng là" in _tE,
    _tE[:100],
)
_dE.close()
# Trang TOC giu nguyen + trang xoay 90 + trang trang.
_docE2 = fitz.open()
_pE2a = _docE2.new_page(width=595, height=842)
_pE2a.insert_text((40, 80), "Contents", fontsize=16, fontname="helv")
for i in range(1, 11):
    _pE2a.insert_text(
        (40, 80 + i * 20), f"Chapter {i} .......... {i * 12}", fontsize=11, fontname="helv"
    )
_pE2b = _docE2.new_page(width=595, height=842)
_pE2b.insert_text((40, 80), "The heart pumps blood.", fontsize=11, fontname="helv")
_pE2b.set_rotation(90)
_pE2c = _docE2.new_page(width=595, height=842)  # trang trang
_srcE2 = _save(_docE2, "gE2.pdf")
_outE2 = os.path.join(tmp, "gE2-vi.pdf")
_repE2 = translate_pdf_layout(
    _srcE2,
    _outE2,
    MapTranslator({"The heart pumps blood.": "Tim bơm máu."}),
    OPTS,
)
_dE2 = fitz.open(_outE2)
check("E2: trang TOC duoc dich, so trang 60 con nguyen (FIXS-4)",
      "[VI]" in _dE2[0].get_text("text") and "60" in _dE2[0].get_text("text"), _dE2[0].get_text("text")[:120])
check(
    "E3: trang xoay 90 dich duoc, khong crash",
    "Tim bơm máu" in _dE2[1].get_text("text"),
    _dE2[1].get_text("text")[:80],
)
check(
    "E4: trang trang khong crash, van du 3 trang",
    len(_dE2) == 3 and _dE2[2].get_text("text").strip() == "",
    f"trang={len(_dE2)} text trang 3={_dE2[2].get_text('text')[:40]!r}",
)
check(
    "E5: TOC khong con bi giu ca trang (FIXS-4: chi References giu ca trang)",
    _repE2.get("preserved_pages") == [],
    str(_repE2.get("preserved_pages")),
)
_dE2.close()
# E6-E8 (A-24 buoc 1 - KHOA HANH VI DUNG): PDF /Rotate 90/180/270 dich
# giong het trang khong xoay (baseline do 21/11: IoU 0.50-0.59, dx0
# 0.00pt, dy0 1.00pt, 3/3 block, 0 warning, 0 audit loi - giong het
# rot=0). Buoc 2 (sua) KHONG can vi khong co loi. IoU < 1.0 la do ban
# dich ngan/dai hon goc (bbox cao khac), khong phai lech vi tri.
print("== E (tiep): trang xoay 90/180/270 ==")
_ROT_SENTS = [
    "The heart pumps blood through the body.",
    "Patients take medicine twice daily for treatment.",
    "The diagnosis is confirmed by blood tests.",
]
_ROT_TRANS = {
    _ROT_SENTS[0]: "Tim bơm máu đi khắp cơ thể.",
    _ROT_SENTS[1]: "Bệnh nhân uống thuốc hai lần mỗi ngày để điều trị.",
    _ROT_SENTS[2]: "Chẩn đoán được xác nhận bằng xét nghiệm máu.",
}


def _iou(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _cover(a, b):
    """Ty le dien tich bbox GOC duoc bbox dich phu (do VI TRI, khong
    phat do ban dich dai/ngan hon lam bbox to/nho hon). IoU bi keo
    xuong khi ban dich dai hon goc (bbox cao gap doi) du vi tri van
    dung - nen dung coverage lam cong chinh, IoU chi ghi so lieu."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    src_area = (a[2] - a[0]) * (a[3] - a[1])
    return inter / src_area if src_area > 0 else 0.0


for _rot in (90, 180, 270):
    _docR = fitz.open()
    _pR = _docR.new_page(width=595, height=842)
    for _i, _s in enumerate(_ROT_SENTS):
        _pR.insert_text((40, 80 + _i * 40), _s, fontsize=11, fontname="helv")
    _docR[0].set_rotation(_rot)
    _srcR = _save(_docR, f"gR{_rot}.pdf")
    _outR = os.path.join(tmp, f"gR{_rot}-vi.pdf")
    _repR = translate_pdf_layout(_srcR, _outR, MapTranslator(_ROT_TRANS), OPTS)
    _sR = fitz.open(_srcR)
    _dR = fitz.open(_outR)
    _sbR = extract_blocks(_sR[0])
    _dbR = extract_blocks(_dR[0])
    _iousR = [max((_iou(a["bbox"], b["bbox"]) for b in _dbR), default=0.0) for a in _sbR]
    _covR = [max((_cover(a["bbox"], b["bbox"]) for b in _dbR), default=0.0) for a in _sbR]
    _dxR = max((abs(b["bbox"][0] - a["bbox"][0]) for a, b in zip(_sbR, _dbR)), default=99)
    _dyR = max((abs(b["bbox"][1] - a["bbox"][1]) for a, b in zip(_sbR, _dbR)), default=99)
    _tR = _dR[0].get_text("text")
    check(
        f"E{_rot // 90 + 5}: xoay {_rot} do - du 3 block, phu>=0.5, dx/dy<=2pt, rotation giu",
        len(_dbR) == 3
        and min(_covR) >= 0.5
        and _dxR <= 2
        and _dyR <= 2
        and _dR[0].rotation == _rot
        and all(t in _tR for t in _ROT_TRANS.values()),
        f"cover={[round(v, 2) for v in _covR]} IoU={[round(v, 2) for v in _iousR]} dx={_dxR:.2f} dy={_dyR:.2f} rot={_dR[0].rotation}",
    )
    _sR.close()
    _dR.close()

# ================================================================== F: scan
print("== F: trang scan ==")
from app.pdf_translate import overlay_ocr_page  # noqa: E402

_imgF = Image.new("RGB", (800, 1000), (200, 220, 240))
_dF = ImageDraw.Draw(_imgF)
_dF.text((60, 80), "The heart pumps blood.", fill="black")
_dF.text((60, 140), "Take 500 mg daily.", fill="black")
_docF = fitz.open()
_pgF = _docF.new_page(width=800, height=1000)
_repF = {"translated_blocks": 0, "skipped_blocks": 0, "warnings": [], "failure_reasons": {}}
from collections import Counter as _Counter  # noqa: E402

_repF["failure_reasons"] = _Counter()
overlay_ocr_page(
    _pgF,
    _imgF,
    [
        {"text": "The heart pumps blood.", "bbox": (60, 80, 400, 105), "conf": 95.0},
        {"text": "Take 500 mg daily.", "bbox": (60, 140, 400, 165), "conf": 30.0},
    ],
    MapTranslator({"The heart pumps blood.": "Tim bơm máu."}),
    OPTS,
    _repF,
    0,
)
_tF = _pgF.get_text("text")
check("F1: dong tin cay cao dich dung vi tri", "Tim bơm máu" in _tF, _tF[:100])
check(
    "F2: dong tin cay thap khong dich, khong che",
    "500 mg" not in _tF and len(_scan_covers(_pgF)) == 1 and _scan_covers(_pgF)[0].y1 < 130,
    f"lop che={_scan_covers(_pgF)}",
)
check("F3: anh nen ca trang van con (1 anh)", len(_bg_images(_pgF)) == 1)
_pxF = _render_px(_pgF, 395, 82)  # trong lop che, ngoai chu dich
check(
    "F4: lop che lay mau panel (khong trang tinh)",
    abs(_pxF[0] - 200) <= 13 and abs(_pxF[2] - 240) <= 13,
    f"px={_pxF}",
)
# Muc du (residual ink): pixel den NGOAI bbox chu dich, trong vung che < 2%.
_zoom = 2
_pixF = _pgF.get_pixmap(matrix=fitz.Matrix(_zoom, _zoom))
_wF, _hF = _pixF.width, _pixF.height
_nF = _pixF.n
_samplesF = _pixF.samples


def _is_dark(px, py):
    if px < 0 or py < 0 or px >= _wF or py >= _hF:
        return False
    i = (py * _wF + px) * _nF
    return (_samplesF[i] + _samplesF[i + 1] + _samplesF[i + 2]) / 3 < 100


# Vung che cua dong 1 (PDF pt -> pixel) + bbox chu dich (de loai).
_coverF = (58, 78, 402, 107)
_spanF = None
for b in _pgF.get_text("dict")["blocks"]:
    if b["type"] != 0:
        continue
    for ln in b["lines"]:
        for s in ln["spans"]:
            if "Tim" in s["text"]:
                _spanF = s["bbox"]
_dark_out = 0
_total = 0
if _spanF:
    for py in range(int(_coverF[1] * _zoom), int(_coverF[3] * _zoom)):
        for px in range(int(_coverF[0] * _zoom), int(_coverF[2] * _zoom)):
            _total += 1
            # Pixel thuoc bbox chu dich (mo rong 1pt) thi khong tinh.
            fx, fy = px / _zoom, py / _zoom
            if _spanF[0] - 1 <= fx <= _spanF[2] + 1 and _spanF[1] - 1 <= fy <= _spanF[3] + 1:
                continue
            if _is_dark(px, py):
                _dark_out += 1
_residual = (_dark_out / _total) if _total else 0
check("F5: muc du (pixel den ngoai chu dich) < 2%", _residual < 0.02, f"muc du={_residual:.4f}")

# ================================================================== G: sach day
print("== G: sach 200 trang + song ngu ==")
_docG = fitz.open()
for i in range(200):
    _pG = _docG.new_page(width=595, height=842)
    _pG.insert_text(
        (40, 80), f"Chapter {i + 1}: the heart pumps blood.", fontsize=11, fontname="helv"
    )
    _pG.insert_text((40, 110), "Patients take medicine twice daily.", fontsize=11, fontname="helv")
_srcG = _save(_docG, "gG.pdf")
_outG = os.path.join(tmp, "gG-vi.pdf")
_t0 = time.time()
_repG = translate_pdf_layout(
    _srcG,
    _outG,
    MapTranslator(
        {
            "Patients take medicine twice daily.": "Bệnh nhân uống thuốc hai lần mỗi ngày.",
        }
    ),
    OPTS,
)
_elapsed = time.time() - _t0
_dG = fitz.open(_outG)
check("G1: sach 200 trang giu du 200 trang", len(_dG) == 200, f"trang={len(_dG)}")
check(
    "G2: trang cuoi (200) da dich",
    "Bệnh nhân uống thuốc" in _dG[199].get_text("text"),
    _dG[199].get_text("text")[:80],
)
check(
    "G3: trang dau da dich",
    "Bệnh nhân uống thuốc" in _dG[0].get_text("text"),
    _dG[0].get_text("text")[:80],
)
check("G4: dich 200 trang < 120s", _elapsed < 120, f"thoi gian={_elapsed:.1f}s")
check(
    "G5: audit sach 200 trang 0 loi",
    _repG.get("audit") is not None and _repG["audit"]["errors"] == [],
    str((_repG.get("audit") or {}).get("errors"))[:200],
)
_dG.close()
_biG = os.path.join(tmp, "gG-dual.pdf")
_pagesG = [
    {"orig": "Hello world.", "trans": "Xin chào thế giới.", "page_no": 0},
    {"orig": "The heart pumps blood.", "trans": "Tim bơm máu.", "page_no": 1},
]
_pG2, _wG = export_bilingual_pdf(_biG, "Test", _pagesG, "vi", "en")
_dG2 = fitz.open(_biG)
_tG2 = "".join(_dG2[i].get_text("text") for i in range(len(_dG2)))
check(
    "G6: PDF song ngu mo duoc, co ca 2 ngon ngu",
    os.path.getsize(_biG) > 0 and "Hello world." in _tG2 and "Xin chào" in _tG2,
    f"size={os.path.getsize(_biG)} text={_tG2[:100]!r}",
)
_dG2.close()
# G7-G11 (A-23): song ngu bang Form XObject + link/outline + trang xoay.
# Fixture: 2 trang (trang 2 xoay 90), link URI + link noi bo GOTO (co
# diem dich ro), outline 2 muc.
print("== G (tiep): song ngu XObject 3 kieu ==")


def _dual_src(name):
    doc = fitz.open()
    p0 = doc.new_page(width=595, height=842)
    p0.insert_text(
        (40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv"
    )
    p0.insert_text((40, 110), "Patients take medicine twice daily.", fontsize=11, fontname="helv")
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((40, 80), "The treatment continues for six weeks.", fontsize=11, fontname="helv")
    # Link URI TREN trang xoay: gan TRUOC khi xoay (rect toa do goc),
    # roi moi xoay - insert_link yeu cau toa do goc, get_links tra ve
    # toa do hien thi (752,40,772,200) sau khi xoay 90.
    doc[1].insert_link(
        {"kind": 2, "from": fitz.Rect(40, 70, 200, 90), "uri": "https://example.org"}
    )
    # Link PHAI gan sau khi du 2 trang ton tai (GOTO tro toi trang 2).
    doc[0].insert_link(
        {"kind": 2, "from": fitz.Rect(40, 70, 200, 90), "uri": "https://example.com"}
    )
    doc[0].insert_link(
        {
            "kind": 1,
            "from": fitz.Rect(40, 100, 200, 120),
            "page": 1,
            "to": fitz.Point(40, 80),
        }
    )
    doc[1].set_rotation(90)
    doc.set_toc([[1, "Chapter One", 1], [1, "Chapter Two", 2]])
    return _save(doc, name)


import hashlib as _hashlib  # noqa: E402


def _sha(path):
    return _hashlib.sha256(open(path, "rb").read()).hexdigest()


_srcG2 = _dual_src("gDual.pdf")
_monoG2 = os.path.join(tmp, "gDual-vi.pdf")
_repG2 = translate_pdf_layout(
    _srcG2,
    _monoG2,
    MapTranslator(
        {
            "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
            "Patients take medicine twice daily.": "Bệnh nhân uống thuốc hai lần mỗi ngày.",
            "The treatment continues for six weeks.": "Việc điều trị kéo dài sáu tuần.",
        }
    ),
    OPTS,
)
# G11: file mono giu link noi bo (truoc day insert_pdf tung trang lam
# roi link GOTO vi trang dich chua co san - A-23 fix bang gan lai).
_mG2 = fitz.open(_monoG2)
_mono_links0 = _mG2[0].get_links()
_mono_links1 = _mG2[1].get_links()
_goto_mono = [link for link in _mono_links0 if link["kind"] == 1]
check(
    "G11: file mono giu du link (URI + GOTO toi trang 2, 'to' khong xoay doi)",
    len(_mono_links0) == 2
    and any(link["kind"] == 2 and link.get("uri") == "https://example.com" for link in _mono_links0)
    and len(_goto_mono) == 1
    and _goto_mono[0].get("page") == 1
    and _goto_mono[0].get("to") == fitz.Point(762.0, 40.0)
    and len(_mono_links1) == 1
    and _mono_links1[0]["kind"] == 2
    and tuple(_mono_links1[0]["from"]) == (752.0, 40.0, 772.0, 200.0),
    f"p0={[(link['kind'], link.get('page'), link.get('to')) for link in _mono_links0]} p1={[(link['kind'], tuple(link['from'])) for link in _mono_links1]}",
)
_mG2.close()
# G7: baseline duong rebuild-text cu - mat het link + outline.
_biG7 = os.path.join(tmp, "gG7-dual-old.pdf")
export_bilingual_pdf(
    _biG7,
    "Test",
    [
        {"orig": "Hello world.", "trans": "Xin chào thế giới.", "page_no": 0},
        {"orig": "The heart pumps blood.", "trans": "Tim bơm máu.", "page_no": 1},
    ],
    "vi",
    "en",
)
_dG7 = fitz.open(_biG7)
check(
    "G7: (baseline) dual rebuild-text cu: 0 link, 0 outline",
    sum(len(_dG7[i].get_links()) for i in range(len(_dG7))) == 0 and _dG7.get_toc() == [],
    f"links={sum(len(_dG7[i].get_links()) for i in range(len(_dG7)))} toc={_dG7.get_toc()}",
)
_dG7.close()
_sha_src_before = _sha(_srcG2)
_sha_mono_before = _sha(_monoG2)
# G8: side-by-side.
_biG8 = os.path.join(tmp, "gG8-dual-sbs.pdf")
_pG8, _repG8 = export_bilingual_pdf_xobject(_srcG2, _monoG2, _biG8, "side-by-side")
_dG8 = fitz.open(_biG8)
_tG8_0 = _dG8[0].get_text("text")
_linksG8_0 = _dG8[0].get_links()
_goto_left = [link for link in _linksG8_0 if link["kind"] == 1 and link["from"].x0 < 595]
_goto_right = [link for link in _linksG8_0 if link["kind"] == 1 and link["from"].x0 >= 595]
_dirsG8 = [
    ln["dir"] for b in _dG8[1].get_text("dict")["blocks"] if b["type"] == 0 for ln in b["lines"]
]
check(
    "G8: side-by-side - 2 trang, rong gap doi, ca 2 ngon ngu, link du, outline du",
    len(_dG8) == 2
    and abs(_dG8[1].rect.width - 1684) <= 0.5
    and abs(_dG8[1].rect.height - 595) <= 0.5
    and "Tim bơm máu" in _tG8_0
    and "The heart pumps" in _tG8_0
    and _repG8["links_kept"] == 6
    and _repG8["links_total"] == 6
    and len(_linksG8_0) == 4
    and _dG8.get_toc() == [[1, "Chapter One", 1], [1, "Chapter Two", 2]],
    f"trang={len(_dG8)} rect1={_dG8[1].rect} links={_repG8['links_kept']}/{_repG8['links_total']} toc={_dG8.get_toc()}",
)
check(
    "G8b: side-by-side - link GOTO doi dung 'to' (hien thi trang dich)",
    len(_goto_left) == 1
    and len(_goto_right) == 1
    and _goto_left[0].get("page") == 1
    and _goto_right[0].get("page") == 1
    and _goto_left[0].get("to") == fitz.Point(762.0, 40.0)
    and _goto_right[0].get("to") == fitz.Point(1604.0, 40.0),
    f"trai={[(link.get('page'), link.get('to')) for link in _goto_left]} phai={[(link.get('page'), link.get('to')) for link in _goto_right]}",
)
check(
    "G8c: side-by-side - trang xoay 90 text van ngang (dir=(1,0))",
    len(_dirsG8) > 0 and all(d == (1.0, 0.0) for d in _dirsG8),
    f"dirs={_dirsG8}",
)
_dG8.close()
# G9: alternating.
_biG9 = os.path.join(tmp, "gG9-dual-alt.pdf")
_pG9, _repG9 = export_bilingual_pdf_xobject(_srcG2, _monoG2, _biG9, "alternating")
_dG9 = fitz.open(_biG9)
_tG9 = [_dG9[i].get_text("text") for i in range(len(_dG9))]
check(
    "G9: alternating - 4 trang xen ke goc/dich, outline remap (muc 2 -> trang 3)",
    len(_dG9) == 4
    and "The heart pumps" in _tG9[0]
    and "Tim bơm máu" in _tG9[1]
    and "The treatment" in _tG9[2]
    and "Việc điều trị" in _tG9[3]
    and _dG9.get_toc() == [[1, "Chapter One", 1], [1, "Chapter Two", 3]]
    and _repG9["links_kept"] == 6
    and _repG9["links_total"] == 6
    and len(_dG9[2].get_links()) == 1
    and len(_dG9[3].get_links()) == 1,
    f"trang={len(_dG9)} toc={_dG9.get_toc()} links={_repG9['links_kept']}/{_repG9['links_total']}",
)
_gotoG9_0 = [link for link in _dG9[0].get_links() if link["kind"] == 1]
_gotoG9_1 = [link for link in _dG9[1].get_links() if link["kind"] == 1]
check(
    "G9b: alternating - link GOTO remap dung (goc->trang 3, dich->trang 4) + 'to' khong xoay doi",
    len(_gotoG9_0) == 1
    and _gotoG9_0[0].get("page") == 2
    and _gotoG9_0[0].get("to") == fitz.Point(762.0, 40.0)
    and len(_gotoG9_1) == 1
    and _gotoG9_1[0].get("page") == 3
    and _gotoG9_1[0].get("to") == fitz.Point(762.0, 40.0),
    f"goc={[(link.get('page'), link.get('to')) for link in _gotoG9_0]} dich={[(link.get('page'), link.get('to')) for link in _gotoG9_1]}",
)
check(
    "G9c: alternating - trang xoay giu /Rotate 90",
    _dG9[2].rotation == 90,
    f"rot={_dG9[2].rotation}",
)
_dG9.close()
# G10: layers (OCG).
_biG10 = os.path.join(tmp, "gG10-dual-layers.pdf")
_pG10, _repG10 = export_bilingual_pdf_xobject(_srcG2, _monoG2, _biG10, "layers")
_dG10 = fitz.open(_biG10)
_ocgsG10 = _dG10.get_ocgs()
_ocg_states = {v["name"]: v["on"] for v in _ocgsG10.values()}
_tG10_0 = _dG10[0].get_text("text")
_whiteG10 = [
    d
    for d in _dG10[0].get_drawings()
    if d.get("fill") == (1.0, 1.0, 1.0)
    and abs(d["rect"].x0) < 1
    and abs(d["rect"].y0) < 1
    and abs(d["rect"].x1 - 595) < 1
    and abs(d["rect"].y1 - 842) < 1
]
check(
    "G10: layers - 2 trang, OCG Original an / Translation hien, text thay chi lop dich",
    len(_dG10) == 2
    and _ocg_states.get("Original") is False
    and _ocg_states.get("Translation") is True
    and "Tim bơm máu" in _tG10_0
    and "The heart pumps" not in _tG10_0
    and _repG10["links_kept"] == 3
    and _repG10["links_total"] == 3
    and len(_dG10[0].get_links()) == 2
    and len(_dG10[1].get_links()) == 1,
    f"ocg={_ocg_states} links={_repG10['links_kept']}/{_repG10['links_total']} text={_tG10_0[:60]!r}",
)
check(
    "G10b: layers - co hinh trang full trang che lop goc",
    len(_whiteG10) >= 1,
    f"white_rects={len(_whiteG10)}",
)
check(
    "G10c: layers - outline giu nguyen so trang",
    _dG10.get_toc() == [[1, "Chapter One", 1], [1, "Chapter Two", 2]],
    str(_dG10.get_toc()),
)
_dG10.close()
check(
    "G10d: file goc/mono khong bi dong vao khi ghep song ngu",
    _sha(_srcG2) == _sha_src_before and _sha(_monoG2) == _sha_mono_before,
)


def _bad_style():
    try:
        export_bilingual_pdf_xobject(_srcG2, _monoG2, os.path.join(tmp, "bad.pdf"), "xxx")
        return False
    except ValueError:
        return True


check(
    "G10e: kieu la -> ValueError",
    _bad_style(),
    "",
)

# ================================================================== H: hoi quy
print("== H: hoi quy (redact-trang / file rong / PDF khoa) ==")


class _LongWordTr(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "fox" in text:
            # 1 tu dai khong khoang trang: o san 10% (~1.1pt) van ~1800pt -> PyMuPDF
            # cat thanh 9 dong, cao ~12.9pt > rect 9.3pt -> dry-run rc < 0 -> giu goc.
            # (Do that: o 1.1pt moi dong chi ~1.43pt nen can toi 2400 ky tu moi tran.)
            return "A" * 2400
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_docH = fitz.open()
_pH = _docH.new_page(width=595, height=842)
_pH.insert_text(
    (40, 80), "The quick brown fox jumps over the lazy dog.", fontsize=11, fontname="helv"
)
_srcH = _save(_docH, "gH.pdf")
_outH = os.path.join(tmp, "gH-vi.pdf")
_repH = translate_pdf_layout(_srcH, _outH, _LongWordTr(), OPTS)
_dH = fitz.open(_outH)
check(
    "H1: (B-04) ban dich khong vua -> trang KHONG trang, text goc con",
    "fox" in _dH[0].get_text("text"),
    _dH[0].get_text("text")[:80],
)
_dH.close()


class _EmptyTr(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return ""


_outH2 = os.path.join(tmp, "gH2-vi.pdf")
try:
    translate_pdf_layout(_srcH, _outH2, _EmptyTr(), OPTS)
    _raisedH = False
except Exception as e:
    _raisedH = isinstance(e, PDFError)
check(
    "H2: (A-11) 0 block dich duoc -> tu choi, khong tao file",
    _raisedH and not os.path.exists(_outH2),
)
# PDF ma hoa -> bao loi ro, khong crash giua chung.
_docH3 = fitz.open()
_pH3 = _docH3.new_page(width=595, height=842)
_pH3.insert_text((40, 80), "Secret text.", fontsize=11, fontname="helv")
_encH = os.path.join(tmp, "gH-enc.pdf")
_docH3.save(_encH, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
_docH3.close()
try:
    translate_pdf_layout(_encH, os.path.join(tmp, "gH-enc-vi.pdf"), MapTranslator(), OPTS)
    _raisedH3 = False
except Exception as e:
    _raisedH3 = isinstance(e, PDFError)
check("H3: PDF khoa -> bao loi ro (PDFError)", _raisedH3)

# ================================================================== I: tach run kieu (A-25)
print("== I: dam/nghieng/mau theo span + font nghieng + shear ==")


def _word_styles(page):
    """Map tu -> (co_dam, co_nghieng, mau) tu span trich xuat (bo span
    chi co khoang trang - khoang trang do trich xuat tu tong hop)."""
    out = {}
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            for s in ln["spans"]:
                for w in s["text"].split():
                    out[w] = (bool(s["flags"] & 16), bool(s["flags"] & 2), s["color"])
    return out


_docI = fitz.open()
_pI = _docI.new_page(width=595, height=842)
_pI.insert_text((40, 80), "The ", fontsize=11, fontname="helv")
_pI.insert_text((67, 80), "quick", fontsize=11, fontname="hebo")
_pI.insert_text((104, 80), " brown", fontsize=11, fontname="heit")
_pI.insert_text((150, 80), " fox jumps over the", fontsize=11, fontname="helv")
_pI.insert_text((285, 80), " lazy dog.", fontsize=11, fontname="helv", color=(1, 0, 0))
_srcI = _save(_docI, "gI.pdf")
_outI = os.path.join(tmp, "gI-vi.pdf")
translate_pdf_layout(
    _srcI,
    _outI,
    MapTranslator(
        {"The quick brown fox jumps over the lazy dog.": "Con cáo nâu nhanh nhảy qua con chó lười."}
    ),
    OPTS,
)
_dI = fitz.open(_outI)
_wsI = _word_styles(_dI[0])
# FIX-F9 (item 4, quyet dinh "khong bao gio dat nham kieu"): kieu chi ap vao
# chu xuat hien NGUYEN VAN trong ban dich (ten/viet tat); tu dich thuong
# ("quick"->"nhanh", "brown"->"nâu") KHONG co trong ban dich nguyen van nen
# KHONG duoc chia kieu theo vi tri tu nua - tat ca ve kieu nen (khong dat
# nham "cáo" dam / "nâu" nghieng nhu truoc). Kieu chi giu khi gap lai nguyen
# van - xem I1c (BRCA1).
check(
    "I1: (A-25a) khong dat nham kieu theo vi tri tu (FIX-F9 item 4)",
    all(v == (False, False, 0) for v in _wsI.values()),
    f"styles={_wsI}",
)
check(
    "I1b: tu thuong khong bi dam/nghieng oan",
    _wsI.get("Con") == (False, False, 0),
    str(_wsI.get("Con")),
)
_dI.close()

# I1c: chu kieu xuat hien NGUYEN VAN trong ban dich -> giu kieu dung cho do.
_docI2 = fitz.open()
_pI2 = _docI2.new_page(width=595, height=842)
_pI2.insert_text((40, 80), "The ", fontsize=11, fontname="helv")
_pI2.insert_text((67, 80), "BRCA1", fontsize=11, fontname="hebo")
_pI2.insert_text((120, 80), " gene is important.", fontsize=11, fontname="helv")
_srcI2 = _save(_docI2, "gI2.pdf")
_outI2 = os.path.join(tmp, "gI2-vi.pdf")
translate_pdf_layout(
    _srcI2,
    _outI2,
    MapTranslator({"The BRCA1 gene is important.": "Gen BRCA1 rất quan trọng."}),
    OPTS,
)
_dI2 = fitz.open(_outI2)
_wsI2 = _word_styles(_dI2[0])
check(
    "I1c: ten giu nguyen van (BRCA1) dam thi giu dam dung cho do",
    _wsI2.get("BRCA1") == (True, False, 0) and _wsI2.get("Gen") == (False, False, 0),
    f"styles={_wsI2}",
)
_dI2.close()


# I2: resolve_font tra font nghieng THAT (khong shear) khi co san.
# Kiem bang KIEU CUA CHINH FONT (khong theo ten file): Windows ten la
# ariali.ttf/arialbi.ttf, va font nhung la ban sao da tach glyph (fontfix)
# trong cache - truoc day test doc ten file nen sai tren Windows.
def _font_style(path):
    _f = fitz.Font(fontfile=path)
    return (bool(_f.is_bold), bool(_f.is_italic))


_specI2 = resolve_font("vi", italic=True)
check(
    "I2: resolve_font(italic) tra fontfile nghieng that",
    bool(_specI2.get("fontfile"))
    and _font_style(_specI2["fontfile"]) == (False, True)
    and not _specI2.get("shear"),
    str(_specI2),
)
_specI2b = resolve_font("vi", bold=True, italic=True)
check(
    "I2b: resolve_font(bold+italic) tra fontfile BoldItalic that",
    bool(_specI2b.get("fontfile"))
    and _font_style(_specI2b["fontfile"]) == (True, True)
    and not _specI2b.get("shear"),
    str(_specI2b),
)
# I3: khong co font nghieng nao -> shear=True + van viet/trich xuat duoc.
import app.pdf_translate as _pt  # noqa: E402

_savedI3 = (
    _pt.ARIAL_I,
    _pt.ARIAL_BI,
    _pt._DEJAVU_I,
    _pt._DEJAVU_BI,
    _pt._LIBER_I,
    _pt._LIBER_BI,
)
_pt.ARIAL_I = _pt.ARIAL_BI = _pt._DEJAVU_I = _pt._DEJAVU_BI = _pt._LIBER_I = _pt._LIBER_BI = ""
try:
    _specI3 = resolve_font("vi", italic=True)
    check(
        "I3a: khong co font nghieng -> shear=True (khong im lang mat nghieng)",
        _specI3.get("shear") is True,
        str(_specI3),
    )
    _docI3 = fitz.open()
    _pgI3 = _docI3.new_page(width=595, height=842)
    _okI3 = _write_mixed_entry(
        _pgI3,
        {
            "rect": fitz.Rect(40, 80, 555, 100),
            "size": 11.0,
            "lines": [[("Nghieng", 0, 0.0), ("that", 0, 60.0)]],
            "runs": [{"size": 11.0, "color": 0}],
            "run_specs": [_specI3],
            "block": {"size": 11.0},
        },
    )
    check(
        "I3b: shear viet duoc, text van trich xuat duoc",
        _okI3 and "Nghieng" in _pgI3.get_text("text") and "that" in _pgI3.get_text("text"),
        _pgI3.get_text("text")[:40],
    )
    _docI3.close()
finally:
    (
        _pt.ARIAL_I,
        _pt.ARIAL_BI,
        _pt._DEJAVU_I,
        _pt._DEJAVU_BI,
        _pt._LIBER_I,
        _pt._LIBER_BI,
    ) = _savedI3
# I4: block hon hop kieu dich dai khong vua -> GIU NGUYEN goc (khong trang).
# 800 tu "Từ" (~2400 ky tu): o san 10% (~1.1pt) can ~9 dong, cao ~18pt > ngan sach ~14pt.
_docI4 = fitz.open()
_pI4 = _docI4.new_page(width=595, height=842)
_pI4.insert_text((40, 80), "The ", fontsize=11, fontname="helv")
_pI4.insert_text((67, 80), "quick", fontsize=11, fontname="hebo")
_pI4.insert_text((104, 80), " brown", fontsize=11, fontname="heit")
_pI4.insert_text((150, 80), " fox.", fontsize=11, fontname="helv")
_pI4.insert_text((40, 100), "Second block here.", fontsize=11, fontname="helv")
_srcI4 = _save(_docI4, "gI4.pdf")
_outI4 = os.path.join(tmp, "gI4-vi.pdf")


class _LongMixedTr(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "quick" in text:
            return " ".join(["Từ"] * 800)
        return super().translate_paragraph(text, src, dst, glossary, specialty)


translate_pdf_layout(
    _srcI4,
    _outI4,
    _LongMixedTr({"Second block here.": "Khối thứ hai ở đây."}),
    OPTS,
)
_dI4 = fitz.open(_outI4)
_tI4 = _dI4[0].get_text("text")
check(
    "I4: block hon hop kieu dich dai khong vua -> giu nguyen goc",
    "quick" in _tI4 and "brown" in _tI4 and "Khối thứ hai" in _tI4,
    _tI4[:100],
)
_dI4.close()
# I5: bilingual_style_from_settings - mac dinh + gia tri la.
check(
    "I5: bilingual_style_from_settings (mac dinh side-by-side, la -> mac dinh)",
    bilingual_style_from_settings({}) == "side-by-side"
    and bilingual_style_from_settings({"bilingual_style": "layers"}) == "layers"
    and bilingual_style_from_settings({"bilingual_style": "alternating"}) == "alternating"
    and bilingual_style_from_settings({"bilingual_style": "xxx"}) == "side-by-side"
    and bilingual_style_from_settings({"bilingual_style": None}) == "side-by-side",
    "",
)

# ======================================================================
print("== W: hanh vi rieng cua Windows (loi that CI run #42) ==")
import errno as _errno  # noqa: E402

from app import exporter as _exW  # noqa: E402
from app import fontfix as _ffW  # noqa: E402

# W0: ban dich trich xuat ra dau cach/gach noi THAT (khong NBSP/soft hyphen).
check(
    "W0: text xuat (muc C) khong co NBSP/soft hyphen thay dau cach/gach noi",
    "\u00a0" not in _tC and "\u00ad" not in _tC,
    repr(_tC[:60]),
)

# W1: Windows os.fsync tu choi fd chi-doc (EBADF). Mo phong tren Linux:
# fsync tren fd O_RDONLY -> EBADF giong Windows.
_real_fsync = os.fsync


def _win_fsync(fd):
    try:
        import fcntl

        if fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY:
            raise OSError(_errno.EBADF, "Bad file descriptor")
    except ImportError:  # Windows that: hanh vi that cua os.fsync
        pass
    return _real_fsync(fd)


_wdir = tempfile.mkdtemp(prefix="sd_w_")
_wf = os.path.join(_wdir, "ro.bin")
with open(_wf, "wb") as _fh:
    _fh.write(b"x")
os.fsync = _win_fsync
try:
    _sim_ok = False
    _fdro = os.open(_wf, os.O_RDONLY)
    try:
        _win_fsync(_fdro)
    except OSError as _e:
        _sim_ok = _e.errno == _errno.EBADF
    finally:
        os.close(_fdro)
    if sys.platform.startswith("win") or _sim_ok:
        _txt_out = os.path.join(_wdir, "out.txt")
        _errW = ""
        try:
            _exW.export_txt(_txt_out, "T", [{"orig": "x", "trans": "Tim bơm máu.", "page_no": 0}])
        except Exception as _e:  # noqa: BLE001
            _errW = f"{type(_e).__name__}: {_e}"
        _pdf_out = os.path.join(_wdir, "out.pdf")
        try:
            _exW.export_bilingual_pdf(
                _pdf_out,
                "T",
                [{"orig": "The heart.", "trans": "Tim bơm máu.", "page_no": 0}],
                "vi",
                "en",
            )
        except Exception as _e:  # noqa: BLE001
            _errW += f" | {type(_e).__name__}: {_e}"
        check(
            "W1: xuat TXT + PDF song ngu khi fsync kieu Windows (fd chi-doc -> EBADF)",
            not _errW and os.path.getsize(_txt_out) > 0 and os.path.getsize(_pdf_out) > 0,
            _errW or f"sim={_sim_ok}",
        )
    else:
        check("W1: mo phong fsync Windows hoat dong", False, "khong mo phong duoc EBADF")
finally:
    os.fsync = _real_fsync

# W2: os.replace bi khoa tam thoi (antivirus) -> thu lai thanh cong;
# khoa mai (file dang mo o trinh doc PDF) -> PermissionError RO RANG,
# file cu nguyen ven, khong de lai file tam.
_real_replace = os.replace
_dst2 = os.path.join(_wdir, "locked.txt")
with open(_dst2, "w", encoding="utf-8") as _fh:
    _fh.write("CU")
_calls = {"n": 0}


def _flaky_replace(a, b):
    _calls["n"] += 1
    if _calls["n"] <= 2:
        raise PermissionError(13, "WinError 32: file dang duoc dung")
    return _real_replace(a, b)


os.replace = _flaky_replace
try:
    _exW.export_txt(_dst2, "T", [{"orig": "x", "trans": "MOI", "page_no": 0}])
    _okW2 = "MOI" in open(_dst2, encoding="utf-8").read() and _calls["n"] == 3
finally:
    os.replace = _real_replace
check("W2: os.replace bi khoa 2 lan -> thu lai, xuat thanh cong", _okW2, f"calls={_calls['n']}")


def _locked_replace(a, b):
    raise PermissionError(13, "WinError 32: file dang duoc dung")


os.replace = _locked_replace
_msgW = ""
try:
    _exW.export_txt(_dst2, "T", [{"orig": "x", "trans": "MOI2", "page_no": 0}])
except PermissionError as _e:
    _msgW = str(_e)
finally:
    os.replace = _real_replace
_left = [f for f in os.listdir(_wdir) if f.startswith(".sachdich-export-")]
check(
    "W2b: file dich bi khoa mai -> loi ro rang, file cu nguyen, khong rac file tam",
    "đang mở" in _msgW and "MOI2" not in open(_dst2, encoding="utf-8").read() and not _left,
    f"{_msgW[:70]} rac={_left}",
)

# W3: font co glyph DUNG CHUNG cho nhieu ma Unicode (nhu Arial Windows):
# dung font tu dung (khong phu thuoc may) de chung minh fontfix.
from fontTools.fontBuilder import FontBuilder  # noqa: E402
from fontTools.pens.ttGlyphPen import TTGlyphPen  # noqa: E402


def _box_glyph(w):
    pen = TTGlyphPen(None)
    pen.moveTo((50, 0))
    pen.lineTo((50, 600))
    pen.lineTo((w - 50, 600))
    pen.lineTo((w - 50, 0))
    pen.closePath()
    return pen.glyph()


_names = [".notdef", "space", "a", "b", "hyphen", "semicolon"]
_fb = FontBuilder(1000, isTTF=True)
_fb.setupGlyphOrder(_names)
_fb.setupCharacterMap(
    {
        0x20: "space",
        0xA0: "space",
        0x61: "a",
        0x62: "b",
        0x2D: "hyphen",
        0xAD: "hyphen",
        0x3B: "semicolon",
        0x37E: "semicolon",
    }
)
_emptyg = TTGlyphPen(None).glyph()
_fb.setupGlyf({n: (_emptyg if n == "space" else _box_glyph(500)) for n in _names})
_fb.setupHorizontalMetrics({n: (500, 0) for n in _names})
_fb.setupHorizontalHeader(ascent=800, descent=-200)
_fb.setupNameTable({"familyName": "SDTest", "styleName": "Regular"})
_fb.setupOS2()
_fb.setupPost()
_fW = os.path.join(_wdir, "shared.ttf")
_fb.save(_fW)
_sW = "a b-a;b ab"


def _roundtrip(fontpath):
    _d = fitz.open()
    _p = _d.new_page(width=300, height=80)
    _p.insert_text((10, 40), _sW, fontname="FW", fontfile=fontpath, fontsize=14)
    _pix = _p.get_pixmap(dpi=100).samples
    _d2 = fitz.open("pdf", _d.tobytes(garbage=3, deflate=True))
    return _d2[0].get_text().strip(), _pix


_t_old, _px_old = _roundtrip(_fW)
_fixedW = _ffW.clean_font_path(_fW)
_t_new, _px_new = _roundtrip(_fixedW)
check(
    "W3a: font glyph dung chung -> MuPDF trich xuat SAI (chung minh nguyen nhan)",
    _t_old != _sW and ("\u00a0" in _t_old or "\u00ad" in _t_old),
    repr(_t_old),
)
check("W3b: sau fontfix trich xuat DUNG tung ky tu", _t_new == _sW, repr(_t_new))
check("W3c: sau fontfix hinh ve giong het (pixel)", _px_old == _px_new)
check(
    "W3d: fontfix dung cache (goi lai tra cung file)",
    _ffW.clean_font_path(_fW) == _fixedW and _fixedW != _fW,
)
check(
    "W3e: font khong co glyph dung chung -> giu nguyen duong dan",
    _ffW.clean_font_path(_fixedW) == _fixedW,
)
check("W3f: font hong -> khong vo, tra font goc", _ffW.clean_font_path(_wf) == _wf)
from app import config as _cfgW  # noqa: E402

check(
    "W3g: cache font KHONG nam trong thu muc app (font Microsoft khong lot vao ZIP)",
    not os.path.abspath(_fixedW).startswith(os.path.abspath(_cfgW.BASE_DIR) + os.sep)
    and not os.path.abspath(_fixedW).startswith(
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..")) + os.sep
    ),
    _fixedW,
)
shutil.rmtree(_wdir, ignore_errors=True)

# ================================================================== D4 (may that)
# realfix D4: tieu de bang 1 dong co 7.5pt (68%) tren Windows (Arial) vi
# _plan_m bo qua M khi A >= 60%. Kiem tra voi MOI bo font sans co tren may
# (mac dinh cua app + Arial that tren Windows + Liberation Sans = metric Arial):
# co tieu de >= 80% goc, van 1 dong, khong de len ke bang/doan duoi.
print("== RF-D4 (realfix): tieu de bang 1 dong voi nhieu bo font ==")
import app.pdf_translate as _PD4  # noqa: E402

_D4_TITLE = "Table 12.3 Dosing of selected antimicrobials in adults"
_D4_VI = "Bảng 12.3 Liều dùng của một số thuốc kháng khuẩn chọn lọc ở người lớn"
_d4_sets = [("mac dinh", None)]
for _b4, _n4 in (
    (r"C:\Windows\Fonts", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
    ("/usr/share/fonts/truetype/liberation",
     ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf",
      "LiberationSans-BoldItalic.ttf")),
):
    _p4 = [os.path.join(_b4, n) for n in _n4]
    if all(os.path.isfile(p) for p in _p4):
        _d4_sets.append((os.path.basename(_p4[1]), _p4))
_d4_saved = (_PD4.ARIAL, _PD4.ARIAL_BD, _PD4.ARIAL_I, _PD4.ARIAL_BI)
for _lab4, _set4 in _d4_sets:
    if _set4:
        _PD4.ARIAL, _PD4.ARIAL_BD, _PD4.ARIAL_I, _PD4.ARIAL_BI = _set4
    try:
        _doc4 = fitz.open()
        _pg4 = _doc4.new_page(width=595, height=842)
        _pg4.insert_text((72, 95), _D4_TITLE, fontname="hebo", fontsize=11)
        _pg4.insert_textbox(fitz.Rect(72, 105, 503, 140), "Renal clearance declines with age.",
                            fontname="tiro", fontsize=10)
        for _i4 in range(3):
            _pg4.draw_line((72, 160 + 30 * _i4), (503, 160 + 30 * _i4))
        _src4 = _save(_doc4, f"d4_{len(_lab4)}_{_lab4[:6]}.pdf")
        _out4 = _src4[:-4] + "-vi.pdf"
        translate_pdf_layout(_src4, _out4, MapTranslator({_D4_TITLE: _D4_VI}), OPTS)
        _o4 = fitz.open(_out4)
        _bl4 = _o4[0].get_text("dict")["blocks"]
        _tl4 = [ln for b in _bl4 for ln in b.get("lines", []) if any("Bảng" in s["text"] for s in ln["spans"])]
        _sz4 = [s["size"] for ln in _tl4 for s in ln["spans"] if s["text"].strip()]
        _tb4 = fitz.Rect()
        for ln in _tl4:
            _tb4 |= fitz.Rect(ln["bbox"])
        _other4 = [fitz.Rect(b["bbox"]) for b in _bl4
                   if b.get("lines") and not any("Bảng" in s["text"] for ln in b["lines"] for s in ln["spans"])]
        _ov4 = [r for r in _other4 if (r & _tb4).height > 0.6 and (r & _tb4).width > 0.6]
        check(
            f"RF-D4: font {_lab4}: tieu de bang >= 80% co goc, 1 dong, 0 chong lan",
            bool(_sz4) and min(_sz4) >= 11 * 0.8 and len({round(ln["bbox"][1]) for ln in _tl4}) == 1
            and not _ov4 and _tb4.y1 <= 160,
            f"co={_sz4} dong={len(_tl4)} bbox={_tb4} chong={_ov4}",
        )
        _o4.close()
    finally:
        _PD4.ARIAL, _PD4.ARIAL_BD, _PD4.ARIAL_I, _PD4.ARIAL_BI = _d4_saved

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
