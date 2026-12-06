"""FIXS-6 (lượt chạy đêm Windows 29/11/2026): trang có lớp chữ bị MẤT SỐ / đè nội dung
mà KHÔNG tô vàng (cảnh báo "Thiếu số trong bản dịch" cấp trang là thật):

 1) nhãn trục biểu đồ 0..9 cùng hàng + tiêu đề trục nằm chung 1 block PyMuPDF ->
    extract_blocks gộp thành 1 khối "0 1 ... 9 Months after exposure" -> dịch thành 1
    đoạn, nền trắng phủ cả vùng -> nhãn trục mất/in sai chỗ;
 2) hàng bảng 'alone' + ô số '205', '0' cùng 1 block -> 1 khối vắt ngang cột;
 3) 'x10' + số mũ '3' (span cỡ nhỏ, nâng baseline) + '/ml' nằm sát dưới nhãn
    "(anti-CD19) count": khung xoá (redact) của nhãn chạm số mũ -> bản xuất "x10 /ml"
    (x10³ thành x10 - sai đơn vị, không tô vàng);
 4) CO₂ / mm² / Ca²⁺ / x10⁹/L trong đoạn văn: chỉ số phải còn đủ;
 5) đoạn văn 3 dòng thường VẪN là 1 khối (không được làm vỡ đoạn).

Fixture TỰ DỰNG bằng fitz (không dùng trang sách của user). Gọi translate_pdf_layout
THẬT với cài đặt mặc định + bộ dịch giả giữ nguyên số (đổi nguyên âm thường thành có dấu).
Chạy: python tests/test_fixs_blocks.py  -> "PASSED n/m"
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import re
import sys
import tempfile
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):  # Windows cp1252: in tieng Viet khong UnicodeEncodeError
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import pdf_translate as P  # noqa: E402

RES = []


def ok(name, cond, extra=""):
    RES.append((name, bool(cond)))
    print(("[OK] " if cond else "[FAIL] ") + name + (f" -- {extra}" if extra else ""))


_MAP = str.maketrans({"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ú"})


class Fake:
    """Bộ dịch giả: giữ nguyên số/ký hiệu/placeholder, chỉ đổi nguyên âm thường."""

    offline_count = 0
    last_was_offline = False

    def translate_paragraph(self, text, src, dst, glossary=None, specialty=None):
        return re.sub(r"__SDF\d+__|[^_\s]+", lambda m: m.group(0) if m.group(0).startswith("__SDF")
                      else m.group(0).translate(_MAP), text)

    def translate_text(self, text, src, dst, glossary=None, specialty=None, progress=None):
        return self.translate_paragraph(text, src, dst)


def _sup(p, x, y, base, sup, size=10, font="tiro", dy=-3.5, rel=0.7):
    """Viết base + chỉ số (dy<0: số mũ, dy>0: chỉ số dưới) liền nhau; trả về x sau cùng."""
    p.insert_text((x, y), base, fontsize=size, fontname=font)
    x += fitz.get_text_length(base, fontname=font, fontsize=size)
    p.insert_text((x, y + dy), sup, fontsize=size * rel, fontname=font)
    return x + fitz.get_text_length(sup, fontname=font, fontsize=size * rel)


def build(path):
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    y = 60
    for t in ["The patient was admitted with severe chest pain and shortness of",
              "breath; the physician ordered an urgent electrocardiogram and a",
              "chest radiograph before starting the treatment protocol."]:
        p.insert_text((50, y), t, fontsize=10, fontname="tiro")
        y += 12
    # (1) nhan truc 0..9 cung hang + tieu de truc (giong sach that b02_p291)
    for k in range(10):
        p.insert_text((107.2 + 18.3 * k, 226.2), str(k), fontsize=6.9, fontname="helv")
    p.insert_text((155.3, 236.0), "Months after exposure", fontsize=6.9, fontname="helv")
    # (2) hang bang: nhan 2 dong + o so cung hang voi dong 2
    p.insert_text((132.3, 112.8), "Methotrexate", fontsize=7.5, fontname="helv")
    p.insert_text((158.5, 120.8), "alone", fontsize=7.5, fontname="helv")
    p.insert_text((336.4, 118.6), "205", fontsize=7.5, fontname="helv")
    p.insert_text((405.7, 118.6), "0", fontsize=7.5, fontname="helv")
    # (3) nhan cot 2 dong + don vi x10^3/ml sat ngay duoi
    p.insert_text((320.6, 80.7), "Median B-cell", fontsize=7.2, fontname="helv")
    p.insert_text((314.5, 89.5), "(anti-CD19) count", fontsize=7.2, fontname="helv")
    x = _sup(p, 330.3, 98.3, "x10", "3", size=7.2, font="helv", dy=-3.3, rel=0.736)
    p.insert_text((x, 98.3), "/ml", fontsize=7.2, fontname="helv")
    # (4) chi so trong doan van, dong sat nhau (leading 12pt)
    x = _sup(p, 50, 300, "Arterial CO", "2", dy=2.5)
    p.insert_text((x, 300), " rises quickly when breathing is depressed today.", fontsize=10, fontname="tiro")
    x = _sup(p, 50, 312, "The lesion measured 4 mm", "2")
    p.insert_text((x, 312), " on the first imaging study of the patient.", fontsize=10, fontname="tiro")
    x = _sup(p, 50, 324, "Serum Ca", "2+")
    p.insert_text((x, 324), " was low and platelets were 150 x10", fontsize=10, fontname="tiro")
    x += fitz.get_text_length(" was low and platelets were 150 x10", fontname="tiro", fontsize=10)
    p.insert_text((x, 320.5), "9", fontsize=7, fontname="tiro")
    p.insert_text((x + 3.5, 324), "/L in the sample.", fontsize=10, fontname="tiro")
    d.save(path)


def build_prose(path):
    """Doan van thuong KHONG duoc vo: gach noi cuoi dong, tieu de 2 dong canh giua, chu thich
    hinh co nhan dam, doan dan dong rong (1.7x), muc liet ke '1.' + chu, footnote so mu."""
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_text((50, 60), "The dose must be adjusted before treat-", fontsize=10, fontname="tiro")
    p.insert_text((50, 72), "ment in patients with renal failure.", fontsize=10, fontname="tiro")
    for i, t in enumerate(["Clinical Immunology", "and Allergy"]):
        w = fitz.get_text_length(t, fontname="hebo", fontsize=14)
        p.insert_text(((595 - w) / 2, 120 + 17 * i), t, fontsize=14, fontname="hebo")
    p.insert_text((50, 200), "Figure 17.22", fontsize=8, fontname="hebo")
    x = 50 + fitz.get_text_length("Figure 17.22", fontname="hebo", fontsize=8)
    p.insert_text((x, 200), "  B-cell depletion therapy in patients with active rheumatoid", fontsize=8, fontname="helv")
    p.insert_text((50, 210), "arthritis treated for twenty four weeks.", fontsize=8, fontname="helv")
    for i, t in enumerate(["Wide leading paragraph line one continues here and", "goes on to the second line without any break."]):
        p.insert_text((50, 260 + 17 * i), t, fontsize=10, fontname="tiro")
    p.insert_text((50, 330), "1.", fontsize=10, fontname="tiro")
    p.insert_text((62, 330), "Give the first dose slowly over thirty minutes.", fontsize=10, fontname="tiro")
    x = _sup(p, 50, 370, "As reported in earlier studies", "12")
    p.insert_text((x, 370), " the risk is low.", fontsize=10, fontname="tiro")
    d.save(path)


def digits(t):
    return Counter(c for c in t if c.isdigit())


def main():
    tmp = tempfile.mkdtemp(prefix="fixs_blocks_")
    src = os.path.join(tmp, "src.pdf")
    dst = os.path.join(tmp, "out.pdf")
    build(src)
    sdoc = fitz.open(src)
    blocks = P.extract_blocks(sdoc[0])
    texts = [b["text"] for b in blocks]
    print("blocks:", texts)
    para = [t for t in texts if "patient was admitted" in t]
    ok("doan van 3 dong van la 1 khoi", len(para) == 1 and "treatment protocol." in para[0], para)
    months = [t for t in texts if "Months" in t]
    ok("tieu de truc khong gop voi nhan so", months == ["Months after exposure"], months)
    ok("nhan truc so khong gop thanh 1 khoi chu",
       not any(re.search(r"\d", t) and re.search(r"[A-Za-z]", t) and "Months" in t for t in texts))
    ok("'alone' tach khoi o so 205/0", "alone" in texts and not any("205" in t and "alone" in t for t in texts),
       [t for t in texts if "alone" in t])
    ok("o so '205' la khoi rieng", "205" in texts)
    prose = os.path.join(tmp, "prose.pdf")
    build_prose(prose)
    pt = [b["text"] for b in P.extract_blocks(fitz.open(prose)[0])]
    print("prose blocks:", pt)
    # Cau 1 dong ghep tu nhieu doan cach xa (cong thuc noi dong, doi kieu chu) - co khoang
    # trang o mep -> van 1 khoi (test_export_layout E1/I1, test_apply_export A-16).
    dj = fitz.open()
    pj = dj.new_page(width=595, height=842)
    pj.insert_text((40, 80), "The energy is ", fontsize=11, fontname="helv")
    pj.insert_text((140, 80), "E = mc2", fontsize=11, fontname="helv")
    pj.insert_text((200, 80), " in this system.", fontsize=11, fontname="helv")
    pj.insert_text((150, 180), " fox jumps over the", fontsize=11, fontname="helv")
    pj.insert_text((285, 180), " lazy dog.", fontsize=11, fontname="helv")
    jt = [b["text"] for b in P.extract_blocks(pj)]
    ok("cau noi tiep qua khe lon (khoang trang o mep) van 1 khoi",
       any("The energy is" in t and "in this system." in t for t in jt)
       and any("over the" in t and "lazy dog." in t for t in jt), jt)
    n_raw = sum(1 for b in fitz.open(prose)[0].get_text("dict")["blocks"] if b["type"] == 0)
    ok("van xuoi: moi block PyMuPDF van la DUNG 1 khoi (khong tach doan)", len(pt) == n_raw, (len(pt), n_raw))
    for need in ("treatment in patients with renal failure.",
                 "rheumatoid arthritis treated for twenty four weeks.",
                 "1. Give the first dose", "studies12 the risk"):
        ok(f"doan thuong khong vo: '{need}'", sum(1 for t in pt if need in t) == 1, pt)
    unit = [b for b in blocks if b["text"].startswith("x10")]
    ok("khoi x10^3/ml con so mu 3", len(unit) == 1 and "3" in unit[0]["text"], [b["text"] for b in unit])

    opts = dict(config.DEFAULT_SETTINGS, src_lang="en", dst_lang="vi", overwrite=True)
    rep = P.translate_pdf_layout(src, dst, Fake(), opts) or {}
    odoc = fitz.open(dst)
    op = odoc[0]
    otext = op.get_text("text")
    # moi khoi goc: so cua khoi phai con trong vung cua no tren ban xuat
    lost = []
    for b in blocks:
        dsrc = digits(b["text"])
        if not dsrc:
            continue
        r = fitz.Rect(b["bbox"]) + (-3, -3, 40, 3)
        dout = digits(op.get_text("text", clip=r))
        miss = dsrc - dout
        if miss:
            lost.append((b["text"], dict(miss)))
    ok("khong khoi nao mat so tren ban xuat", not lost, lost)
    for k in range(10):
        r = fitz.Rect(107.2 + 18.3 * k - 1, 218, 107.2 + 18.3 * k + 5, 228.5)
        ok(f"nhan truc '{k}' con dung cho", str(k) in op.get_text("text", clip=r),
           repr(op.get_text("text", clip=r)))
    ok("o '205' con dung cho", "205" in op.get_text("text", clip=fitz.Rect(335, 110, 350, 121)))
    ok("o '0' (cot 410) con dung cho", "0" in op.get_text("text", clip=fitz.Rect(404, 110, 411, 121)))
    sup3 = op.get_text("text", clip=fitz.Rect(340, 89, 347.5, 97))
    ok("so mu '3' cua x10^3/ml con tren ban xuat", "3" in sup3, repr(sup3))
    ok("nhan 'Median B-cell' tren x10^3/ml van duoc dich (khong phai giu goc vi xoa mat so mu)",
       "Médíán" in otext, [w for w in rep.get("warnings", []) if "GIỮ NGUYÊN" in w])
    ok("tieu de truc duoc dich", "Mónths áftér éxpósúré" in otext or "Mónths" in otext)
    ok("doan van duoc dich lien 1 khoi", "pátíént" in otext and "prótócól" in otext)
    for lab, rr, need in (("CO2", (50, 289, 300, 304), "2"), ("mm2", (50, 301, 330, 316), "42"),
                          ("Ca2+", (50, 313, 330, 328), "21509")):
        got = digits(op.get_text("text", clip=fitz.Rect(rr)))
        ok(f"chi so {lab} con du", not (digits(need) - got), (dict(got), need))
    fr = rep.get("failure_reasons") or {}
    ok("khong canh bao 'Thieu so' cap trang", not fr.get("mat_so_tren_file"),
       [w for w in rep.get("warnings", []) if "Thiếu số" in w])
    # (c) chot so THEO KHOI (ham that _dnh_number_errors): trang dich mat so mu '3' -> loi
    # E-NUM-BLOCK dung khung khoi x10^3/ml; trang y nguyen -> khong loi.
    fn = getattr(P, "_dnh_number_errors", None)
    if fn is None:
        ok("co chot so theo khoi (_dnh_number_errors)", False)
    else:
        plan = [{"kind": "block", "block": {"bbox": (314.5, 81.8, 371.3, 91.7)}, "rect": (314.5, 81.8, 371.3, 91.7)}]
        e0 = fn(sdoc[0], fitz.open(src)[0], 0, plan)
        ok("chot so theo khoi: trang y nguyen -> 0 loi", e0 == [], e0)
        d2 = fitz.open(src)
        d2[0].add_redact_annot(fitz.Rect(342.3, 93, 344.6, 96))
        d2[0].apply_redactions()
        e1 = fn(sdoc[0], d2[0], 0, plan)
        ok("chot so theo khoi: mat so mu '3' -> E-NUM-BLOCK dung khoi x10^3/ml",
           len(e1) == 1 and e1[0]["code"] == "E-NUM-BLOCK" and fitz.Rect(e1[0]["rects"][0]).contains(
               fitz.Point(343, 95)), e1)
        ok("ly do giu goc 'number' co chuoi vi/en/fr",
           all(P._DNH_WHY.get("E-NUM-BLOCK") and __import__("app.warn_i18n", fromlist=["x"]).TEMPLATES.get(
               "pt_dnh_why_number", {}).get(lg) for lg in ("vi", "en", "fr")))
    n_ok = sum(1 for _n, c in RES if c)
    print(f"PASSED {n_ok}/{len(RES)}")
    return 0 if n_ok == len(RES) else 1


if __name__ == "__main__":
    sys.exit(main())
