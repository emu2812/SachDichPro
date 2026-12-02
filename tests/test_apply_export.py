"""Test hoi quy XUAT FILE & BO CUC AN TOAN (A-04..A-19, v1.6.4).
Chay:  python tests/test_apply_export.py

Moi muc: test tai hien loi bang SO LIEU (fail truoc khi sua), sua xong
chay lai (pass). Dung FakeTranslator (khong can mang) va PDF mau dung
bang code. Quy uoc kiem chung theo bao cao VI-Translate §3:
vi tri block lech <=2pt, marker = 0, rc >= 0, khong block trang.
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
from collections import Counter
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import fitz
from PIL import Image, ImageDraw

from app.error_codes import AllProvidersBlocked
from app.layout import classify_preserved_page
from app.output_audit import audit_layout_pdf
from app.pdf_translate import (
    PDFError,
    _build_dual_pdf,
    _check_written_overflow,
    _fit_to_budget,
    _fit_within_gap,
    _ocr_conf_ok,
    _restore_original_text,
    _text_color_for_bg,
    _write_mixed_entry,
    extract_blocks,
    format_layout_report,
    layout_output_path,
    overlay_ocr_page,
    safe_publish,
    translate_pdf_layout,
)

tmp = tempfile.mkdtemp()
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200}


def _save(doc, name):
    p = os.path.join(tmp, name)
    doc.save(p)
    doc.close()
    return p


def _text_in_rect(page, rect):
    """Text trich xuat duoc trong 1 vung (x0, y0, x1, y1)."""
    words = page.get_text("words")
    x0, y0, x1, y1 = rect
    return " ".join(
        w[4] for w in words if w[0] >= x0 - 1 and w[2] <= x1 + 1 and w[1] >= y0 - 2 and w[3] <= y1 + 2
    )


class MapTranslator:
    """FakeTranslator theo bang anh xa; khong co thi tra '[VI] ' + text."""

    def __init__(self, mapping=None):
        self.mapping = mapping or {}

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.mapping.get(text.strip(), "[VI] " + text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


# ================================================================== A-04
# Doi thu tu redact -> do -> viet -> fallback ve goc.
print("== A-04: redact sau khi do, khong vua thi giu goc ==")


def _fox_pdf(name):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 80), "The quick brown fox jumps over the lazy dog.", fontsize=11, fontname="helv")
    return _save(doc, name)


class LongWordTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "fox" in text:
            # 1 tu dai khong khoang trang: o san 10% (~1.1pt) van ~1800pt -> PyMuPDF
            # cat thanh 9 dong, cao ~12.9pt > rect 9.3pt -> dry-run rc < 0 -> giu goc.
            # (Do that: o 1.1pt moi dong chi ~1.43pt nen can toi 2400 ky tu moi tran.)
            return "A" * 2400
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_src = _fox_pdf("a04.pdf")
_out = os.path.join(tmp, "a04-vi.pdf")
_rep = translate_pdf_layout(_src, _out, LongWordTranslator(), OPTS)
_d = fitz.open(_out)
_t = _d[0].get_text("text")
check(
    "A-04a: ban dich khong vua -> text GOC van con (khong trang)",
    "fox" in _t and "lazy dog" in _t,
    f"text xuat={_t[:80]!r}",
)
check(
    "A-04a: ly do khong_vua_khung duoc dem",
    _rep.get("failure_reasons", {}).get("khong_vua_khung", 0) == 1,
    str(_rep.get("failure_reasons")),
)
_d.close()

# Dich binh thuong van chay (khong hoi quy)
_src2 = _fox_pdf("a04b.pdf")
_out2 = os.path.join(tmp, "a04b-vi.pdf")
_rep2 = translate_pdf_layout(
    _src2, _out2, MapTranslator({"The quick brown fox jumps over the lazy dog.": "Con cáo nâu nhanh nhẹn."}), OPTS
)
_d2 = fitz.open(_out2)
check(
    "A-04b: block vua khung van dich binh thuong",
    "Con cáo nâu nhanh nhẹn." in _d2[0].get_text("text"),
)
check("A-04b: khong co ly do khong_vua_khung", _rep2.get("failure_reasons", {}).get("khong_vua_khung", 0) == 0)
_d2.close()

# Ban dich dai 4x trong o hep: van dich duoc (khong trang, khong mat chu)
_src3 = _fox_pdf("a04c.pdf")
_out3 = os.path.join(tmp, "a04c-vi.pdf")


class Long4xTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "fox" in text:
            return ("Con cáo nâu nhanh nhẹn nhảy qua con chó lười biếng và chạy rất xa vào rừng. " * 4).strip()
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_rep3 = translate_pdf_layout(_src3, _out3, Long4xTranslator(), OPTS)
_d3 = fitz.open(_out3)
_t3 = _d3[0].get_text("text")
check(
    "A-04c: ban dich dai 4x van duoc viet du (khong trang)",
    _t3.count("cáo") >= 4,
    f"so lan 'cáo'={_t3.count('cáo')}",
)
_d3.close()

# ================================================================== A-06
# Kiem tra glyph thieu TRUOC khi viet.
print("== A-06: glyph thieu -> giu goc, khong bao gio tofu ==")
from app.pdf_translate import _missing_glyph_chars, make_font, resolve_font  # noqa: E402

_f_helv = make_font({"fontname": "helv", "fontfile": None})
check(
    "A-06a: helv thieu glyph tieng Viet (ệ)",
    len(_missing_glyph_chars(_f_helv, "ệ")) == 1,
    str(_missing_glyph_chars(_f_helv, "ệ")),
)
_f_djv = make_font(resolve_font("vi", bold=False))
check(
    "A-06a: DejaVu du glyph tieng Viet + Hy Lap + dau •",
    _missing_glyph_chars(_f_djv, "ệ ộ ữ α β •") == [],
    str(_missing_glyph_chars(_f_djv, "ệ ộ ữ α β •")),
)
check(
    "A-06a: PUA U+E000 thieu ca o DejaVu",
    len(_missing_glyph_chars(_f_djv, "")) == 1,
)


class PuaTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "fox" in text:
            return "Con cáo \ue000 nhanh nhẹn."
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_src6 = _fox_pdf("a06.pdf")
_out6 = os.path.join(tmp, "a06-vi.pdf")
_rep6 = translate_pdf_layout(_src6, _out6, PuaTranslator(), OPTS)
_d6 = fitz.open(_out6)
_t6 = _d6[0].get_text("text")
check(
    "A-06b: ky tu PUA khong viet thanh o vuong/tofu - giu nguyen goc",
    "fox" in _t6 and "\ufffd" not in _t6 and "\x00" not in _t6,
    f"text xuat={_t6[:80]!r}",
)
check(
    "A-06b: ly do thieu_glyph duoc dem",
    _rep6.get("failure_reasons", {}).get("thieu_glyph", 0) == 1,
    str(_rep6.get("failure_reasons")),
)
_d6.close()

# Do thuc nghiem subset font (U-04): PyMuPDF co subset TTF khi insert_textbox?
# R2 (realpc2 A-06c): app KHONG BAO GIO nhung font goc - moi duong viet chu
# (exporter.ARIAL/pdf_translate._TIMES_SET/_DEJAVU...) di qua
# fontfix.clean_font_path. Truoc day test nhung THANG font goc -> tren Windows
# (Arial/Times: U+0020/U+00A0 chung glyph) trich ra 16/16 NBSP du app dung.
# Test nay phai do DUNG duong cua app, KHONG noi long so sanh.
from app.fontfix import clean_font_path as _cfp7  # noqa: E402

_font7_src = _isolate.find_test_font("sans")
_font7 = _cfp7(_font7_src)
_doc7 = fitz.open()
_pg7 = _doc7.new_page(width=595, height=842)
_txt7 = "Tim bơm máu đi khắp cơ thể. Bệnh nhân uống thuốc • α β ệ ộ ữ."
_rc7 = _pg7.insert_textbox(
    fitz.Rect(40, 80, 500, 200),
    _txt7,
    fontsize=11,
    fontname="F-dejavu",
    fontfile=_font7,
)
_orig_size = os.path.getsize(_font7)
_buf7 = _doc7.extract_font(_pg7.get_fonts()[0][0])[3]
check(
    "A-06c: PyMuPDF KHONG subset font TTF (embed nguyen file goc)",
    len(_buf7) == _orig_size,
    f"embedded={len(_buf7)} vs goc={_orig_size}",
)
check(
    "A-06c: viet tieng Viet + ky tu dac biet roi trich lai dung 100%",
    _pg7.get_text("text").strip() == _txt7,
    repr(_pg7.get_text("text").strip()[:60]),
)
_t7 = _pg7.get_text("text")
check(
    "A-06c: dau cach trich ra la U+0020 that (0 NBSP / 0 soft hyphen), font "
    + os.path.basename(_font7_src or "?"),
    "\xa0" not in _t7 and "\xad" not in _t7 and _t7.count(" ") == _txt7.count(" "),
    f"nbsp={_t7.count(chr(0xA0))} space={_t7.count(' ')}/{_txt7.count(' ')}",
)
_doc7.close()

# ================================================================== A-05
# Audit sau xuat: marker cam / doan mat / tran canvas bi phat hien,
# file sach -> 0 loi.
print("== A-05: audit sau xuat ==")


def _two_block_pdf(name):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
    page.insert_text((40, 110), "Take 500 mg of medicine twice daily.", fontsize=11, fontname="helv")
    return _save(doc, name)


_src5 = _two_block_pdf("a05.pdf")
_out5 = os.path.join(tmp, "a05-vi.pdf")
_rep5 = translate_pdf_layout(
    _src5,
    _out5,
    MapTranslator(
        {
            "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
            "Take 500 mg of medicine twice daily.": "Uống 500 mg thuốc hai lần mỗi ngày.",
        }
    ),
    OPTS,
)
check(
    "A-05a: file dich sach -> audit 0 loi",
    _rep5.get("audit") is not None and _rep5["audit"]["errors"] == [],
    str(_rep5.get("audit", {}).get("errors")),
)
check("A-05a: trang thai ok", _rep5.get("status") == "ok", str(_rep5.get("status")))
_a5 = audit_layout_pdf(_src5, _out5)
check("A-05a: audit truc tiep 0 loi", _a5["ok"] and _a5["errors"] == [], str(_a5["errors"]))

_doc5m = fitz.open()
_p5m = _doc5m.new_page(width=595, height=842)
_p5m.insert_text((40, 80), "Hello __SD1__ world.", fontsize=11, fontname="helv")
_m5 = _save(_doc5m, "a05-marker.pdf")
_a5m = audit_layout_pdf(_src5, _m5)
check(
    "A-05b: marker cam __SD1__ bi phat hien",
    any(e["code"] == "E-MARKER" for e in _a5m["errors"]),
    str([e["code"] for e in _a5m["errors"]]),
)

_d5d = fitz.open(_src5)
_p5d = _d5d[0]
_p5d.add_redact_annot(fitz.Rect(39, 100, 400, 125), fill=(1, 1, 1))
_p5d.apply_redactions()
_del5 = _save(_d5d, "a05-deleted.pdf")
_a5d = audit_layout_pdf(_src5, _del5)
check(
    "A-05c: block bi xoa khoi file dich bi phat hien",
    any(e["code"] == "E-LOST-BLOCK" for e in _a5d["errors"]),
    str([e["code"] for e in _a5d["errors"]]),
)

_doc5o = fitz.open()
_p5o = _doc5o.new_page(width=595, height=842)
_p5o.insert_text((40, 80), "The heart pumps blood.", fontsize=11, fontname="helv")
_p5o.insert_text((700, 100), "Off page text.", fontsize=11, fontname="helv")
_o5 = _save(_doc5o, "a05-canvas.pdf")
_a5o = audit_layout_pdf(_src5, _o5)
check(
    "A-05d: span vuot canvas bi phat hien",
    any(e["code"] == "E-OUT-CANVAS" for e in _a5o["errors"]),
    str([e["code"] for e in _a5o["errors"]]),
)

# B-01 (R1): format_layout_report khong crash khi audit co loi
# (truoc day doc e['message'] trong khi audit chi co key 'detail').
_rep_b01 = dict(_rep5)
_rep_b01["audit"] = {
    "ok": False,
    "errors": [{"code": "E-LOST-BLOCK", "page": 1, "detail": "doan goc bien mat"}],
    "warnings": [],
    "stats": {},
}
try:
    _b01_out = format_layout_report(_rep_b01)
    check(
        "B-01: format_layout_report voi audit loi khong crash",
        "E-LOST-BLOCK" in _b01_out and "trang 1: doan goc bien mat" in _b01_out,
        _b01_out[:160],
    )
except KeyError as _b01_e:
    check("B-01: format_layout_report voi audit loi khong crash", False, f"KeyError {_b01_e}")

# B-04 (R1): audit khong dung o loi dau tien - loi o trang sau van duoc bao.
_doc_b04s = fitz.open()
for _t in ("Block one text here", "Block two text here", "Block three text here"):
    _p = _doc_b04s.new_page(width=595, height=842)
    _p.insert_text((100, 100), _t, fontsize=12, fontname="helv")
_src_b04 = _save(_doc_b04s, "b04-src.pdf")
_doc_b04d = fitz.open()
_p = _doc_b04d.new_page(width=595, height=842)
_p.insert_text((700, 100), "OUT", fontsize=12, fontname="helv")
_doc_b04d.new_page(width=595, height=842)
_p = _doc_b04d.new_page(width=595, height=842)
_p.insert_text((700, 100), "OUT", fontsize=12, fontname="helv")
_dst_b04 = _save(_doc_b04d, "b04-dst.pdf")
_a_b04 = audit_layout_pdf(_src_b04, _dst_b04)
check(
    "B-04: audit bao loi ca 3 trang (khong dung o loi dau)",
    sorted({e["page"] for e in _a_b04["errors"]}) == [1, 2, 3],
    str([(e["code"], e["page"]) for e in _a_b04["errors"]]),
)

# B-05 (R1): marker cong thuc __SDF0__ bi phat hien nhu __SD0__.
_doc_b05 = fitz.open()
_p = _doc_b05.new_page(width=595, height=842)
_p.insert_text((40, 80), "Text __SDF0__ leaked here.", fontsize=11, fontname="helv")
_m_b05 = _save(_doc_b05, "b05-marker.pdf")
_a_b05 = audit_layout_pdf(_src5, _m_b05)
check(
    "B-05: marker cong thuc __SDF0__ bi phat hien",
    any(e["code"] == "E-MARKER" for e in _a_b05["errors"]),
    str([e["code"] for e in _a_b05["errors"]]),
)

# B-02 (R1): khoi phuc text goc sau redact - block 1 dong cac co
# chu, ca tieng Viet co dau (truoc day tra False, de trong).
for _sz in (10, 12, 14):
    for _txt in ("The heart pumps blood through the body.", "Sách hướng dẫn phổ biến cho người đọc."):
        _doc_b02 = fitz.open()
        _pg_b02 = _doc_b02.new_page(width=595, height=842)
        _pg_b02.insert_text((40, 80), _txt, fontsize=_sz, fontname="helv")
        _sp_b02 = _pg_b02.get_text("dict")["blocks"][0]["lines"][0]["spans"][0]
        _x0, _y0, _x1, _y1 = _sp_b02["bbox"]
        _pg_b02.add_redact_annot(fitz.Rect(_x0, _y0, _x1, _y1), fill=(1, 1, 1))
        _pg_b02.apply_redactions()
        _ent_b02 = {
            "block": {"text": _txt, "size": _sz, "bold": False, "italic": False, "color": (0, 0, 0)},
            "bbox": (_x0, _y0, _x1, _y1),
            "orig_rect": (_x0, _y0, _x1, _y1),
            "orig_text": _txt,
        }
        _ok_b02 = _restore_original_text(_pg_b02, _ent_b02)
        check(
            f"B-02: restore {_sz}pt {('VI' if 'Sách' in _txt else 'EN')} thanh cong, text nguyen ven",
            _ok_b02 and _pg_b02.get_text().strip() == _txt,
            f"ok={_ok_b02} text={_pg_b02.get_text().strip()!r}",
        )
        _doc_b02.close()

# B-08 (R1): block nghieng dich ra van nghieng (font Italic that).
_doc_b08 = fitz.open()
_pg_b08 = _doc_b08.new_page(width=595, height=842)
_pg_b08.insert_text((40, 80), "This is italic text here.", fontsize=12, fontname="heit")
_src_b08 = _save(_doc_b08, "b08.pdf")
_out_b08 = os.path.join(tmp, "b08-vi.pdf")
_rep_b08 = translate_pdf_layout(
    _src_b08,
    _out_b08,
    MapTranslator({"This is italic text here.": "Đây là chữ nghiêng."}),
    OPTS,
)
_doc_b08o = fitz.open(_out_b08)
_spans_b08 = [
    s
    for b in _doc_b08o[0].get_text("dict")["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
    for s in ln["spans"]
    if s["text"].strip()
]
check(
    "B-08: ban dich block nghieng van nghieng",
    bool(_spans_b08) and bool(_spans_b08[0]["flags"] & 2),
    str([(s["font"], s["flags"]) for s in _spans_b08]),
)
_doc_b08o.close()

# B-10 (R1): dst trung src -> tu choi, file goc con nguyen.
try:
    translate_pdf_layout(_src5, _src5, MapTranslator({}), OPTS)
    check("B-10: dst trung src bi tu choi", False, "khong raise")
except PDFError as _e_b10:
    check("B-10: dst trung src bi tu choi", "trùng file gốc" in str(_e_b10), str(_e_b10))
check(
    "B-10: file goc con nguyen sau khi tu choi",
    "The heart pumps blood" in fitz.open(_src5)[0].get_text(),
    "",
)

# B-16 (R1): gate tin cay OCR fail-closed khi conf None/am/loi.
check("B-16: conf None -> khong dich", _ocr_conf_ok({"conf": None}) is False, "")
check("B-16: thieu conf -> khong dich", _ocr_conf_ok({}) is False, "")
check("B-16: conf am -> khong dich", _ocr_conf_ok({"conf": -1}) is False, "")
check("B-16: conf 54 -> khong dich", _ocr_conf_ok({"conf": 54}) is False, "")
check("B-16: conf 55 -> dich", _ocr_conf_ok({"conf": 55}) is True, "")
check("B-16: conf 95 -> dich", _ocr_conf_ok({"conf": 95}) is True, "")

# B-07 (R1) + san 10% (user 2026-11-22): san co chu 10% co goc - khong co xuong 5pt tuyet doi.
# Block 20pt -> san 2pt; ngan sach 30pt vua o ~10pt (duoi san cu 11pt) thi co duoc;
# ngan sach 7pt khong vua ngay ca o 2pt thi phai GIU GOC ("keep"/None).
_font_b07 = make_font(resolve_font("vi", False))
_trans_b07 = "Đây là một câu dịch rất dài cần nhiều dòng để hiển thị đầy đủ nội dung."
_st_b07, _sz_b07, _, _ = _fit_to_budget(_font_b07, _trans_b07, 200, 100, 20.0, "latin", 30)
check(
    "B-07: _fit_to_budget 20pt co xuong san 2pt (khong duoi san 10%)",
    _st_b07 == "ok" and (_sz_b07 is not None and 2.0 <= _sz_b07 < 11.0),
    f"status={_st_b07} size={_sz_b07}",
)
_st_b07c, _sz_b07c, _, _ = _fit_to_budget(_font_b07, _trans_b07, 200, 100, 20.0, "latin", 7)
check(
    "B-07: _fit_to_budget 20pt giu goc khi ngan sach 7pt khong vua ngay ca o san 2pt",
    _st_b07c == "keep",
    f"status={_st_b07c} size={_sz_b07c}",
)
_r_b07 = _fit_within_gap(_font_b07, _trans_b07, 200, 100, 20.0, "latin", 30 + 82, 80)
check(
    "B-07: _fit_within_gap 20pt co xuong san 2pt (khong duoi san 10%)",
    _r_b07 is not None and 2.0 <= _r_b07[0] < 11.0,
    f"result={_r_b07}",
)
# Block 12pt, ngan sach vua o 9pt (>= san 1.2pt) thi van co duoc.
_st_b07b, _sz_b07b, _, _ = _fit_to_budget(_font_b07, "Câu ngắn vừa đủ.", 200, 100, 12.0, "latin", 40)
check(
    "B-07: _fit_to_budget 12pt van co duoc trong san",
    _st_b07b == "ok" and (_sz_b07b is None or _sz_b07b >= 1.2),
    f"status={_st_b07b} size={_sz_b07b}",
)

# B-06 (R1): link URI ngoai vung redact khong bi nhan doi
# (truoc day insert_pdf copy 1 lan + vong gan lai them 1 lan = 2).
_doc_b06 = fitz.open()
_pg_b06 = _doc_b06.new_page(width=595, height=842)
_pg_b06.insert_text((40, 80), "Go to the website and next page.", fontsize=12, fontname="helv")
_pg_b06b = _doc_b06.new_page(width=595, height=842)
_pg_b06b.insert_text((40, 80), "Second page content here.", fontsize=12, fontname="helv")
_src_b06 = _save(_doc_b06, "b06.pdf")
_doc_b06l = fitz.open(_src_b06)
_doc_b06l[0].insert_link({"kind": 2, "from": fitz.Rect(40, 200, 300, 220), "uri": "https://example.com"})
_doc_b06l[0].insert_link({"kind": 1, "from": fitz.Rect(40, 100, 300, 120), "page": 1})
_doc_b06l.saveIncr()
_doc_b06l.close()
_out_b06 = os.path.join(tmp, "b06-vi.pdf")
translate_pdf_layout(
    _src_b06,
    _out_b06,
    MapTranslator({"Go to the website and next page.": "Truy cập trang web và trang tiếp theo.",
                   "Second page content here.": "Nội dung trang thứ hai."}),
    OPTS,
)
_links_b06 = fitz.open(_out_b06)[0].get_links()
_uris_b06 = [ln for ln in _links_b06 if ln.get("kind") == 2 and ln.get("uri") == "https://example.com"]
_gotos_b06 = [ln for ln in _links_b06 if ln.get("kind") == 1]
check("B-06: link URI chi xuat hien 1 lan", len(_uris_b06) == 1, str(_links_b06))
check("B-06: link GOTO van giu duoc 1 lan", len(_gotos_b06) == 1, str(_links_b06))
check("B-06: tong link trang 1 = 2", len(_links_b06) == 2, str(_links_b06))

# B-14 (R1): duong mixed phai dry-run - tu dai hon rect thi that bai
# (de lop goi giu goc) thay vi viet tran ra ngoai van tra True.
_spec_b14 = resolve_font("vi", False)
_long_b14 = "pneumonoultramicroscopicsilicovolcanoconiosis" * 2
_doc_b14 = fitz.open()
_pg_b14 = _doc_b14.new_page(width=595, height=842)
_entry_b14 = {
    "rect": fitz.Rect(40, 67, 200, 100),
    "size": 12.0,
    "lines": [[(_long_b14, 0, 0.0)]],
    "run_specs": [_spec_b14],
    "runs": [{"size": 12.0, "color": 0}],
    "block": {"size": 12.0, "text": _long_b14},
}
_ok_b14 = _write_mixed_entry(_pg_b14, _entry_b14)
check(
    "B-14: tu dai hon rect -> mixed that bai (khong viet tran)",
    _ok_b14 is False,
    f"ok={_ok_b14}",
)
check(
    "B-14: trang that khong co chu tran khi dry-run that bai",
    _pg_b14.get_text().strip() == "",
    repr(_pg_b14.get_text().strip()),
)
_entry_b14b = {
    "rect": fitz.Rect(40, 67, 400, 100),
    "size": 12.0,
    "lines": [[("Chữ bình thường.", 0, 0.0)]],
    "run_specs": [_spec_b14],
    "runs": [{"size": 12.0, "color": 0}],
    "block": {"size": 12.0, "text": "Chữ bình thường."},
}
_ok_b14b = _write_mixed_entry(_pg_b14, _entry_b14b)
check(
    "B-14: tu vua khung -> mixed viet binh thuong",
    _ok_b14b is True and "bình thường" in _pg_b14.get_text(),
    f"ok={_ok_b14b} text={_pg_b14.get_text().strip()!r}",
)
_doc_b14.close()

# V-42 (R1): dong OCR conf None phai bao "(khong ro)" chu khong in
# "(None)" ra warning cho user.
_doc_v42 = fitz.open()
_pg_v42 = _doc_v42.new_page(width=595, height=842)
_img_v42 = Image.new("RGB", (595, 842), "white")
_rep_v42 = {"skipped_blocks": 0, "failure_reasons": Counter(), "warnings": []}
overlay_ocr_page(
    _pg_v42,
    _img_v42,
    [{"text": "Hello world test", "bbox": (50, 100, 300, 130), "conf": None}],
    MapTranslator(),
    {"src_lang": "en", "dst_lang": "vi"},
    _rep_v42,
    0,
)
check(
    "V-42: conf None -> warning '(khong ro)', khong '(None)'",
    any("(khong ro)" in w for w in _rep_v42["warnings"])
    and not any("(None)" in w for w in _rep_v42["warnings"]),
    str(_rep_v42["warnings"]),
)


class _RaisingTranslator:
    """FakeTranslator luon raise AllProvidersBlocked kem raw text."""

    def translate_paragraph(self, *a, **k):
        raise AllProvidersBlocked(
            "Tat ca dich vu mien phi deu loi | Traceback (most recent call last): "
            "File \"x.py\", line 1, in f"
        )

    def translate_text(self, *a, **k):
        return self.translate_paragraph(*a, **k)


# V-raw (R1): warning cho user chi mang MA LOI, khong nhung raw
# exception (traceback/duong dan file) ra hop loi/bao cao.
_doc_vr1 = fitz.open()
_pg_vr1 = _doc_vr1.new_page(width=595, height=842)
_img_vr1 = Image.new("RGB", (595, 842), "white")
_rep_vr1 = {"skipped_blocks": 0, "failure_reasons": Counter(), "warnings": []}
overlay_ocr_page(
    _pg_vr1,
    _img_vr1,
    [{"text": "Hello world test", "bbox": (50, 100, 300, 130), "conf": 90}],
    _RaisingTranslator(),
    {"src_lang": "en", "dst_lang": "vi"},
    _rep_vr1,
    0,
)
check(
    "V-raw: loi dich dong OCR -> warning mang ma (E-NET-03), khong raw",
    any("(E-NET-03)" in w for w in _rep_vr1["warnings"])
    and not any("Traceback" in w for w in _rep_vr1["warnings"]),
    str(_rep_vr1["warnings"]),
)

_rep_vr2 = {"warnings": []}
_build_dual_pdf("/nonexistent_src.pdf", "/nonexistent_mono.pdf", {"bilingual": True}, _rep_vr2)
check(
    "V-raw: ban song ngu loi -> warning mang ma (E-PDF-01), khong raw",
    any("(E-PDF-01)" in w for w in _rep_vr2["warnings"])
    and not any("nonexistent" in w for w in _rep_vr2["warnings"]),
    str(_rep_vr2["warnings"]),
)
check(
    "V-raw: truong bilingual error luu ma, khong raw exception",
    _rep_vr2.get("bilingual", {}).get("error") == "E-PDF-01",
    str(_rep_vr2.get("bilingual")),
)

# B-13 (R1): audit E-OVERLAP phai bat ca 2 dong chong trong CUNG block.
_doc_b13s = fitz.open()
_pg_b13s = _doc_b13s.new_page(width=595, height=842)
_pg_b13s.insert_text((40, 80), "First line of the book.", fontsize=12, fontname="helv")
_pg_b13s.insert_text((40, 100), "Second line of the book.", fontsize=12, fontname="helv")
_src_b13 = _save(_doc_b13s, "b13-src.pdf")
_doc_b13d = fitz.open()
_pg_b13d = _doc_b13d.new_page(width=595, height=842)
_pg_b13d.insert_text((40, 80), "Dòng thứ nhất của sách.", fontsize=12, fontname="helv")
_pg_b13d.insert_text((40, 80), "Dòng thứ hai của sách.", fontsize=12, fontname="helv")
_dst_b13 = _save(_doc_b13d, "b13-dst.pdf")
_a_b13 = audit_layout_pdf(_src_b13, _dst_b13)
check(
    "B-13: 2 dong dich chong trong cung block -> E-OVERLAP",
    any(e["code"] == "E-OVERLAP" for e in _a_b13["errors"]),
    str([(e["code"], e.get("detail", "")) for e in _a_b13["errors"]]),
)
_doc_b13d2 = fitz.open()
_pg_b13d2 = _doc_b13d2.new_page(width=595, height=842)
_pg_b13d2.insert_text((40, 80), "Dòng thứ nhất của sách.", fontsize=12, fontname="helv")
_pg_b13d2.insert_text((40, 100), "Dòng thứ hai của sách.", fontsize=12, fontname="helv")
_dst_b13b = _save(_doc_b13d2, "b13-dst-ok.pdf")
_a_b13b = audit_layout_pdf(_src_b13, _dst_b13b)
check(
    "B-13: 2 dong tach nhau binh thuong -> khong E-OVERLAP oan",
    not any(e["code"] == "E-OVERLAP" for e in _a_b13b["errors"]),
    str([(e["code"], e.get("detail", "")) for e in _a_b13b["errors"]]),
)

# B-12 (R1): _check_written_overflow phai phat hien ca khi block
# dich bi tach thanh 2 (dong tiep theo o duoi tran xuong block ke).
def _b12_page(write_fn):
    _d = fitz.open()
    _p = _d.new_page(width=595, height=842)
    for _i, _t in enumerate(
        ("Line one of paragraph.", "Line two of paragraph.", "Line three of paragraph.",
         "Line four of paragraph.", "Line five of paragraph.")
    ):
        _p.insert_text((40, 80 + _i * 15), _t, fontsize=12, fontname="helv")
    _p.insert_text((40, 160), "Next block below here.", fontsize=12, fontname="helv")
    _blocks = extract_blocks(_p)
    _orig = [b for b in _blocks if "Line one" in b["text"]][0]
    _p.add_redact_annot(fitz.Rect(*_orig["bbox"]), fill=(1, 1, 1))
    _p.apply_redactions()
    write_fn(_p)
    _entry = {"block": _orig, "bbox": _orig["bbox"], "kind": "block",
              "orig_text": _orig["text"], "orig_rect": _orig["bbox"]}
    _rep = {"warnings": [], "failure_reasons": Counter()}
    _check_written_overflow(_p, [_entry], _blocks, _rep, 0)
    _d.close()
    return _rep


def _b12_write_split(_p):
    _p.insert_textbox(fitz.Rect(40, 66, 160, 66 + 40), "Dịch dòng một của đoạn văn dài.", fontsize=12, fontname="helv")
    _p.insert_textbox(
        fitz.Rect(40, 140, 160, 140 + 90),
        "Dịch dòng ba của đoạn văn dài. Dịch dòng bốn của đoạn văn dài. Dịch dòng năm.",
        fontsize=12, fontname="helv",
    )


def _b12_write_fit(_p):
    _p.insert_textbox(fitz.Rect(40, 66, 160, 66 + 40), "Dịch ngắn vừa khung.", fontsize=12, fontname="helv")


_rep_b12 = _b12_page(_b12_write_split)
check(
    "B-12: khoi dich tach tran xuong duoi duoc phat hien",
    any("tràn sau khi viết" in w for w in _rep_b12["warnings"]),
    str(_rep_b12["warnings"]),
)
_rep_b12b = _b12_page(_b12_write_fit)
check(
    "B-12: khoi dich vua khung khong bao tran oan",
    not any("tràn sau khi viết" in w for w in _rep_b12b["warnings"]),
    str(_rep_b12b["warnings"]),
)

# B-03 (R1): dong OCR dich dai tran xuong dong ke duoi thi GIU GOC
# (khong viet de), co warning khong_vua_khung. Ban dich dong 1 dai ~550 ky tu
# trong khung hep 64pt: o san cu 55% no da khong vua (nen test cu dung ~110 ky tu
# la du); o san 30% can ~330 ky tu moi tran; o san moi 10% (~2.0pt) can ~550 ky tu
# moi tran ngan sach 24pt -> giu goc + warning.
_img_b03 = Image.new("RGB", (1190, 1684), (255, 255, 255))
ImageDraw.Draw(_img_b03).text((80, 160), "Short line one.", fill=(0, 0, 0))
ImageDraw.Draw(_img_b03).text((80, 205), "Short line two.", fill=(0, 0, 0))
_doc_b03 = fitz.open()
_pg_b03 = _doc_b03.new_page(width=595, height=842)
_rep_b03 = {"warnings": [], "translated_blocks": 0, "failure_reasons": Counter()}
overlay_ocr_page(
    _pg_b03,
    _img_b03,
    [
        {"text": "Short line one.", "bbox": (80, 160, 200, 200), "conf": 95},
        {"text": "Short line two.", "bbox": (80, 205, 700, 245), "conf": 95},
    ],
    MapTranslator({
        "Short line one.": (
            "Đây là một câu dịch rất dài cần nhiều dòng để hiển thị đầy đủ nội dung của nó "
            "và còn tiếp tục dài thêm nữa, dài mãi không hết, cứ dài thêm hoài như vậy để "
            "cho thấy ngay cả khi co chữ xuống tới sàn 30% thì nó vẫn không thể vừa khung "
            "được, và khi đó phần mềm phải giữ nguyên dòng gốc thay vì viết đè lên dòng dưới. "
            "Thêm nữa, ngay cả khi co chữ xuống tới sàn 10% thì nó vẫn không vừa, vì khung "
            "chữ quá hẹp so với độ dài của bản dịch này, và cứ thế nó dài mãi, dài thêm nữa, "
            "dài không có điểm dừng cho tới khi vượt quá mọi giới hạn có thể."
        ),
        "Short line two.": "Dòng thứ hai ngắn.",
    }),
    OPTS,
    _rep_b03,
    0,
)
_spans_b03 = [
    s
    for b in _pg_b03.get_text("dict")["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
    for s in ln["spans"]
]
_l1_b03 = [s for s in _spans_b03 if "Đây là" in s["text"] or "đầy đủ" in s["text"]]
_l2_b03 = [s for s in _spans_b03 if "thứ hai" in s["text"]]
check(
    "B-03: dong 1 khong viet de len dong 2",
    not _l1_b03
    or (bool(_l2_b03) and max(s["bbox"][3] for s in _l1_b03) <= min(s["bbox"][1] for s in _l2_b03)),
    str([(s["text"], s["bbox"]) for s in _spans_b03]),
)
check(
    "B-03: co warning tran dong",
    any("tràn xuống dòng kế dưới" in w for w in _rep_b03["warnings"]),
    str(_rep_b03["warnings"]),
)
_doc_b03.close()

# B-11 (R1): chu dich tren nen toi phai la chu trang (tuong phan
# WCAG), khong phai chu den 0x0 tren nen navy.
check("B-11: nen navy -> chu trang", _text_color_for_bg((20 / 255, 20 / 255, 40 / 255)) == (1.0, 1.0, 1.0), "")
check("B-11: nen trang -> chu den", _text_color_for_bg((1.0, 1.0, 1.0)) == (0.0, 0.0, 0.0), "")
check("B-11: nen xam sang -> chu den", _text_color_for_bg((0.8, 0.8, 0.8)) == (0.0, 0.0, 0.0), "")
check("B-11: nen den tuyet doi -> chu trang", _text_color_for_bg((0.0, 0.0, 0.0)) == (1.0, 1.0, 1.0), "")
_img_b11 = Image.new("RGB", (1190, 1684), (20, 20, 40))
ImageDraw.Draw(_img_b11).text((80, 160), "The heart pumps blood.", fill=(255, 255, 255))
_doc_b11 = fitz.open()
_pg_b11 = _doc_b11.new_page(width=595, height=842)
_rep_b11 = {"warnings": [], "translated_blocks": 0, "failure_reasons": Counter()}
overlay_ocr_page(
    _pg_b11,
    _img_b11,
    [{"text": "The heart pumps blood.", "bbox": (80, 160, 700, 200), "conf": 95}],
    MapTranslator({"The heart pumps blood.": "Tim bơm máu đi khắp cơ thể."}),
    OPTS,
    _rep_b11,
    0,
)
_spans_b11 = [
    s
    for b in _pg_b11.get_text("dict")["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
    for s in ln["spans"]
    if "Tim" in s["text"]
]
check(
    "B-11: chu dich tren nen navy la trang (0xffffff)",
    bool(_spans_b11) and _spans_b11[0]["color"] == 0xFFFFFF,
    str([(s["text"], hex(s["color"])) for s in _spans_b11]),
)
_doc_b11.close()

# Trang scan: overlay chen them 1 anh full-page (lop nen) - audit
# khong duoc bao E-IMAGE-COUNT.
import app.ocr_engine as _ocr_mod  # noqa: E402
import app.pdf_tools as _tools_mod  # noqa: E402

_img5e = Image.new("RGB", (595, 842), "white")
_d5e = ImageDraw.Draw(_img5e)
_d5e.text((60, 80), "Blood pressure is high.", fill="black")
_buf5e = io.BytesIO()
_img5e.save(_buf5e, format="PNG")
_doc5e = fitz.open()
_pg5e = _doc5e.new_page(width=595, height=842)
_pg5e.insert_image(_pg5e.rect, pixmap=fitz.Pixmap(_buf5e.getvalue()))
_src5e = _save(_doc5e, "a05e.pdf")
_orig_ocr5 = _ocr_mod.ocr_page
_orig_render5 = _tools_mod.pdf_render_page
try:
    _ocr_mod.ocr_page = lambda img, lang, opts, cmd=None: {
        "blocks": [{"text": "Blood pressure is high.", "bbox": (60, 80, 400, 105), "conf": 95.0}],
        "warnings": [],
    }
    _tools_mod.pdf_render_page = lambda path, pno, dpi=200: _img5e
    _out5e = os.path.join(tmp, "a05e-vi.pdf")
    _rep5e = translate_pdf_layout(
        _src5e, _out5e, MapTranslator({"Blood pressure is high.": "Huyết áp cao."}), OPTS
    )
    check(
        "A-05e: anh overlay full-page khong bi bao E-IMAGE-COUNT",
        not any(e["code"] == "E-IMAGE-COUNT" for e in (_rep5e.get("audit") or {}).get("errors", [])),
        str((_rep5e.get("audit") or {}).get("errors")),
    )
    _d5e_out = fitz.open(_out5e)
    check(
        "A-05e: trang scan dich xong van co lop chu",
        "Huyết áp cao." in _d5e_out[0].get_text("text"),
        _d5e_out[0].get_text("text")[:100],
    )
    _d5e_out.close()
finally:
    _ocr_mod.ocr_page = _orig_ocr5
    _tools_mod.pdf_render_page = _orig_render5

# ================================================================== A-09
# Dich theo o bang: dung o, khong lech hang/cot, luoi con nguyen.
print("== A-09: dich theo o bang ==")


def _table_pdf(name):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    for x in (40, 200, 360):
        page.draw_line((x, 100), (x, 190))
    for y in (100, 130, 160, 190):
        page.draw_line((40, y), (360, y))
    for t, x, y in [
        ("Drug", 45, 122),
        ("Dose", 205, 122),
        ("Metformin", 45, 152),
        ("850 mg", 205, 152),
        ("Amoxicillin", 45, 182),
        ("500 mg", 205, 182),
    ]:
        page.insert_text((x, y), t, fontsize=11, fontname="helv")
    return _save(doc, name)


_src9 = _table_pdf("a09.pdf")
_out9 = os.path.join(tmp, "a09-vi.pdf")
_rep9 = translate_pdf_layout(
    _src9,
    _out9,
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
_d9 = fitz.open(_out9)
_p9 = _d9[0]
_t9_left = _text_in_rect(_p9, (40, 130, 200, 160))
_t9_right = _text_in_rect(_p9, (200, 130, 360, 160))
check(
    "A-09a: 'Metformin' dung o trai, '850 mg' dung o phai (hang 2)",
    "Metformin" in _t9_left and "850 mg" not in _t9_left
    and "850 mg" in _t9_right and "Metformin" not in _t9_right,
    f"trai={_t9_left!r} phai={_t9_right!r}",
)
_t9_r3 = _text_in_rect(_p9, (200, 160, 360, 190))
check("A-09a: lieu '500 mg' dung o phai hang 3", "500 mg" in _t9_r3, f"o={_t9_r3!r}")
from app.pdf_translate import extract_blocks as _extract_blocks  # noqa: E402

_b9 = _extract_blocks(_p9)
# PyMuPDF gop 2 span cung dong thanh 1 block dict - kiem o muc SPAN:
# span 'Metformin' va span '850 mg' phai o 2 o khac nhau.
_d9dict = _p9.get_text("dict")
_spans9 = [
    (s["text"], s["bbox"])
    for b in _d9dict["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
    for s in ln["spans"]
]
_met9 = next((bb for t, bb in _spans9 if t == "Metformin"), None)
_dose9 = next((bb for t, bb in _spans9 if t == "850 mg"), None)
check(
    "A-09b: span 'Metformin' o trai (x1<=200), span '850 mg' o phai (x0>=200)",
    _met9 is not None and _dose9 is not None and _met9[2] <= 201 and _dose9[0] >= 199,
    f"met={_met9} dose={_dose9}",
)


def _no_annot(page):
    """FIXEYE-4: o ngan duoc to vang 'lone' -> annot Highlight; PyMuPDF dem ca hinh cua annot trong
    get_drawings -> dem luoi bang tren BAN SAO da bo annot (luoi ke cua trang van phai du nguyen)."""
    d = fitz.open()
    d.insert_pdf(page.parent, from_page=page.number, to_page=page.number, annots=False)
    return d[0]


def _line_items(page):
    """So doan thang ('l') - luoi bang; redaction them cac fill rect
    ('re') nen khong dem tong so drawing."""
    return sum(1 for d in _no_annot(page).get_drawings() for it in d["items"] if it[0] == "l")


_s9 = fitz.open(_src9)
check(
    "A-09c: luoi bang con nguyen sau dich (du 7 doan ke)",
    _line_items(_p9) == _line_items(_s9[0]) == 7,
    f"lines xuat={_line_items(_p9)} goc={_line_items(_s9[0])}",
)
_s9.close()
_d9.close()

# Bang khong luoi: CHUA lam (U-05 - chia block theo khe cot chua co):
# block gop 2 cot duoc dich nhu 1 don vi, text van con du (khong mat)
# nhung chua chac o dung cot. Ghi nhan gioi han, khong gia vo pass.
_doc9g = fitz.open()
_p9g = _doc9g.new_page(width=595, height=842)
_p9g.insert_text((45, 122), "Drug", fontsize=11, fontname="helv")
_p9g.insert_text((205, 122), "Dose", fontsize=11, fontname="helv")
_p9g.insert_text((45, 152), "Metformin", fontsize=11, fontname="helv")
_p9g.insert_text((205, 152), "850 mg", fontsize=11, fontname="helv")
_src9g = _save(_doc9g, "a09g.pdf")
_out9g = os.path.join(tmp, "a09g-vi.pdf")
translate_pdf_layout(
    _src9g,
    _out9g,
    MapTranslator({"Drug": "Thuốc", "Dose": "Liều dùng", "Metformin": "Metformin", "850 mg": "850 mg"}),
    OPTS,
)
_d9g = fitz.open(_out9g)
_t9g = _d9g[0].get_text("text")
check(
    "A-09d: bang khong luoi (U-05) - text khong mat (con du, du chua dung cot)",
    "Metformin" in _t9g and "850 mg" in _t9g,
    f"text xuat={_t9g[:120]!r}",
)
_d9g.close()

# ================================================================== A-10
# Trang TOC/Index/References giu nguyen ca trang.
print("== A-10: trang dac biet giu nguyen ==")
_toc = "Contents\n" + "\n".join(f"Chapter {i} .......... {i * 12}" for i in range(1, 11))
check("A-10a: nhan dang TOC (dot-leader)", classify_preserved_page(_toc) == "toc")
_idx = "Index\n" + "\n".join(
    f"{t}, {n}" for t, n in [
        ("diabetes", 12), ("heart failure", 45), ("hypertension", 78),
        ("myocardial infarction", 101), ("stroke", 134), ("arrhythmia", 167),
        ("cardiomyopathy", 190), ("angina", 223),
    ]
)
check("A-10a: nhan dang Index", classify_preserved_page(_idx) == "index")
_ref = (
    "References\n"
    "[1] Smith J. et al. Cardiology Today. Vol. 12, pp. 45-60. doi:10.1000/xyz123\n"
    "[2] Nguyen T. Heart disease. ISBN 978-3-16-148410-0\n"
    "[3] Lee K. et al. JAMA 2020; 323(4): 301-310.\n"
)
check("A-10a: nhan dang References", classify_preserved_page(_ref) == "references")
_prose = "The heart pumps blood through the body. Patients take medicine twice daily for treatment."
check("A-10b: prose thuong KHONG giu nguyen", classify_preserved_page(_prose) is None)
_data = "Revenue 2024 1,234\nProfit 2024 567\nCosts 2024 890\nTotal 2024 2,691\nGrowth 2024 12\nMargin 2024 45"
check("A-10b: bang so lieu KHONG nham thanh Index", classify_preserved_page(_data) is None)

_doc10 = fitz.open()
_p10a = _doc10.new_page(width=595, height=842)
_p10a.insert_text((40, 80), "Contents", fontsize=16, fontname="helv")
for i in range(1, 11):
    _p10a.insert_text((40, 80 + i * 20), f"Chapter {i} .......... {i * 12}", fontsize=11, fontname="helv")
_p10b = _doc10.new_page(width=595, height=842)
_p10b.insert_text((40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
_src10 = _save(_doc10, "a10.pdf")
_out10 = os.path.join(tmp, "a10-vi.pdf")
_rep10 = translate_pdf_layout(
    _src10,
    _out10,
    MapTranslator({"The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể."}),
    OPTS,
)
_d10 = fitz.open(_out10)
# FIXS-4 (luat user 21:46-21:57): muc luc DUOC DICH, so trang giu nguyen dung cho;
# chi trang Tai lieu tham khao con giu nguyen ca trang.
# so trang (cot sau dau cham dan); so trong ten muc "Chapter 3" la chu cua ten muc (dich + kiem A-19)
_w10s = [(w[4], round(w[0], 1)) for w in fitz.open(_src10)[0].get_text("words") if w[4].isdigit() and w[0] > 100]
_w10o = [(w[4], round(w[0], 1)) for w in _d10[0].get_text("words") if w[4].isdigit()]
check(
    "A-10c: trang TOC duoc dich (FIXS-4), so trang con nguyen dung toa do",
    "[VI]" in _d10[0].get_text("text") and all(w in _w10o for w in _w10s) and len(_w10s) >= 10,
    (_d10[0].get_text("text")[:120], _w10s, _w10o),
)
check(
    "A-10c: trang prose van dich",
    "Tim bơm máu" in _d10[1].get_text("text"),
)
check(
    "A-10c: TOC khong con bi giu ca trang (preserved_pages rong)",
    _rep10.get("preserved_pages") == [],
    str(_rep10.get("preserved_pages")),
)
_d10.close()

# ================================================================== A-11
# Xuat an toan: .tmp -> publish, ten theo quy uoc, tu choi file rong.
print("== A-11: xuat an toan ==")
check(
    "A-11a: ten file theo quy uoc VI",
    layout_output_path("/x/Sach.pdf", "vi") == os.path.join("/x", "translated", "Sach-vi.pdf"),
    layout_output_path("/x/Sach.pdf", "vi"),
)
check(
    "A-11a: ten file song ngu co -dual",
    layout_output_path("/x/Sach.pdf", "vi", dual=True)
    == os.path.join("/x", "translated", "Sach-vi-dual.pdf"),
    layout_output_path("/x/Sach.pdf", "vi", dual=True),
)
_tmp11 = os.path.join(tmp, "pub.tmp")
_dst11 = os.path.join(tmp, "pub-vi.pdf")
with open(_tmp11, "w") as f:
    f.write("NOI DUNG MOI")
st, _info = safe_publish(_tmp11, _dst11)
check(
    "A-11b: publish tmp -> dst, tmp bien mat",
    st == "ok" and open(_dst11).read() == "NOI DUNG MOI" and not os.path.exists(_tmp11),
    f"st={st}",
)
with open(_tmp11, "w") as f:
    f.write("KHAC")
st2, _info2 = safe_publish(_tmp11, _dst11, overwrite=False)
check(
    "A-11b: dst da co + khong ghi de -> skipped, file cu nguyen",
    st2 == "skipped" and open(_dst11).read() == "NOI DUNG MOI" and not os.path.exists(_tmp11),
    f"st={st2}",
)
with open(_tmp11, "w") as f:
    f.write("GHI DE")
st3, _info3 = safe_publish(_tmp11, _dst11, overwrite=True)
check(
    "A-11b: overwrite=True -> ghi de duoc",
    st3 == "ok" and open(_dst11).read() == "GHI DE",
    f"st={st3}",
)

# Tu choi file rong: may dich tra ve trong cho moi block.
class EmptyTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return ""


_src11 = _fox_pdf("a11.pdf")
_out11 = os.path.join(tmp, "a11-vi.pdf")
try:
    translate_pdf_layout(_src11, _out11, EmptyTranslator(), OPTS)
    _raised11 = False
except Exception as e:
    from app.pdf_translate import PDFError  # noqa: E402

    _raised11 = isinstance(e, PDFError)
check("A-11c: 0 block dich duoc + khong ly do -> tu choi (raise)", _raised11)
check("A-11c: khong tao file dich", not os.path.exists(_out11))
check(
    "A-11c: khong de lai file .tmp",
    not any(n.endswith(".tmp") for n in os.listdir(tmp) if "a11" in n),
    str([n for n in os.listdir(tmp) if "a11" in n]),
)

# File dich da ton tai.
class CountingTranslator(MapTranslator):
    def __init__(self):
        super().__init__({"The quick brown fox jumps over the lazy dog.": "Con cáo nâu nhanh nhẹn."})
        self.calls = 0

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.calls += 1
        return super().translate_paragraph(text, src, dst, glossary, specialty)


# - dst TRUYEN RO (Save-As/test): mac dinh ghi de (dich moi) - file cu
#   co the do code cu tao ra, bo qua se giao file cu, sai.
# - dst TU TINH (batch, dst_path=None): mac dinh bo qua (khong dich lai).
# - overwrite=False truyen ro: bo qua du dst truyen ro hay tu tinh.
_src11b = _fox_pdf("a11b.pdf")
_out11b = os.path.join(tmp, "a11b-vi.pdf")
with open(_out11b, "w") as f:
    f.write("FILE CU")
_ct11 = CountingTranslator()
_rep11b = translate_pdf_layout(_src11b, _out11b, _ct11, OPTS)
check(
    "A-11d: dst truyen ro da co -> dich moi (ghi de mac dinh)",
    _rep11b.get("status") == "ok" and _ct11.calls >= 1,
    f"status={_rep11b.get('status')} calls={_ct11.calls}",
)
check("A-11d: file cu da bi thay bang ban dich moi", open(_out11b, "rb").read(4) == b"%PDF")

_auto11 = os.path.join(tmp, "translated", "a11b-vi.pdf")
os.makedirs(os.path.join(tmp, "translated"), exist_ok=True)
with open(_auto11, "w") as f:
    f.write("FILE CU (auto)")
_ct11b = CountingTranslator()
_rep11c = translate_pdf_layout(_src11b, None, _ct11b, OPTS)
check(
    "A-11e: dst tu tinh da co -> skipped, khong dich lai",
    _rep11c.get("status") == "skipped" and _ct11b.calls == 0,
    f"status={_rep11c.get('status')} calls={_ct11b.calls}",
)
check("A-11e: file cu (auto) khong bi ghi de", open(_auto11).read() == "FILE CU (auto)")
_ct11c = CountingTranslator()
_opts11f = dict(OPTS)
_opts11f["overwrite"] = False
_rep11d = translate_pdf_layout(_src11b, _out11b, _ct11c, _opts11f)
check(
    "A-11f: overwrite=False truyen ro -> skipped, khong dich lai",
    _rep11d.get("status") == "skipped" and _ct11c.calls == 0,
    f"status={_rep11d.get('status')} calls={_ct11c.calls}",
)

# ================================================================== A-16
# Cong thuc noi dong bang placeholder span.
print("== A-16: cong thuc noi dong ==")


def _formula_pdf(name):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # 3 span rieng tren 1 dong: prose - cong thuc - prose.
    page.insert_text((40, 80), "The energy is ", fontsize=11, fontname="helv")
    page.insert_text((140, 80), "E = mc2", fontsize=11, fontname="helv")
    page.insert_text((200, 80), " in this system.", fontsize=11, fontname="helv")
    return _save(doc, name)


class FormulaTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "__SDF0__" in text:
            return text.replace("The energy is", "Năng lượng là").replace(
                "in this system.", "trong hệ này."
            )
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_src16 = _formula_pdf("a16.pdf")
_out16 = os.path.join(tmp, "a16-vi.pdf")
_rep16 = translate_pdf_layout(_src16, _out16, FormulaTranslator(), OPTS)
_d16 = fitz.open(_out16)
_t16 = _d16[0].get_text("text")
check(
    "A-16a: prose dich, cong thuc giu nguyen ky tu",
    "Năng lượng là" in _t16 and "E = mc2" in _t16 and "trong hệ này." in _t16,
    f"text xuat={_t16[:100]!r}",
)
check("A-16a: khong con placeholder trong file xuat", "__SDF" not in _t16)
_d16.close()


class DropPlaceholderTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "__SDF0__" in text:
            return "Năng lượng là trong hệ này."  # lam mat placeholder
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_src16b = _formula_pdf("a16b.pdf")
_out16b = os.path.join(tmp, "a16b-vi.pdf")
_rep16b = translate_pdf_layout(_src16b, _out16b, DropPlaceholderTranslator(), OPTS)
_d16b = fitz.open(_out16b)
_t16b = _d16b[0].get_text("text")
check(
    "A-16b: placeholder hong -> giu nguyen ca block goc",
    "The energy is" in _t16b and "E = mc2" in _t16b,
    f"text xuat={_t16b[:100]!r}",
)
check(
    "A-16b: ly do placeholder_hong duoc dem",
    _rep16b.get("failure_reasons", {}).get("placeholder_hong", 0) == 1,
    str(_rep16b.get("failure_reasons")),
)
_d16b.close()

# ================================================================== A-17
# Trang scan fail-closed: dong OCR yeu khong che/khong dich; che bang
# mau nen that thay vi trang tinh.
print("== A-17: trang scan fail-closed ==")
from app.pdf_translate import overlay_ocr_page  # noqa: E402

_img17 = Image.new("RGB", (800, 1000), "white")
_d17 = ImageDraw.Draw(_img17)
_d17.text((60, 80), "The heart pumps blood.", fill="black")
_d17.text((60, 140), "Take 500 mg daily.", fill="black")
_doc17 = fitz.open()
_pg17 = _doc17.new_page(width=800, height=1000)
_rep17 = {"translated_blocks": 0, "skipped_blocks": 0, "warnings": [], "failure_reasons": {}}
from collections import Counter as _Counter  # noqa: E402

_rep17["failure_reasons"] = _Counter()
overlay_ocr_page(
    _pg17,
    _img17,
    [
        {"text": "The heart pumps blood.", "bbox": (60, 80, 400, 105), "conf": 95.0},
        {"text": "Take 500 mg daily.", "bbox": (60, 140, 400, 165), "conf": 30.0},
    ],
    MapTranslator({"The heart pumps blood.": "Tim bơm máu."}),
    OPTS,
    _rep17,
    0,
)
_t17 = _pg17.get_text("text")
_W17 = _pg17.rect.width
_covers17 = [d["rect"] for d in _pg17.get_drawings() if d.get("fill") is not None] + [
    i["bbox"] for i in _pg17.get_image_info() if i["bbox"][2] - i["bbox"][0] < 0.95 * _W17
]  # fix45: lop che = chu nhat to mau hoac manh anh inpaint
check(
    "A-17a: dong tin cay cao duoc dich",
    "Tim bơm máu" in _t17,
    _t17[:120],
)
check(
    "A-17a: dong tin cay thap KHONG dich (giu nguyen dong goc)",
    "Take 500 mg daily." not in _t17 and "500 mg" not in _t17,
    _t17[:200],
)
check(
    "A-17a: chi 1 dong bi che (dong yeu khong co lop che)",
    len(_covers17) == 1,
    f"so lop che={len(_covers17)}",
)
check(
    "A-17a: ly do trang_scan_ocr_loi duoc dem",
    _rep17["failure_reasons"].get("trang_scan_ocr_loi", 0) == 1,
    str(_rep17["failure_reasons"]),
)

# Che bang mau nen that: panel xanh nhat -> lop che xanh nhat, khong trang.
_img17b = Image.new("RGB", (800, 1000), (200, 220, 240))
_d17b = ImageDraw.Draw(_img17b)
_d17b.text((60, 80), "The heart pumps blood.", fill="black")
_doc17b = fitz.open()
_pg17b = _doc17b.new_page(width=800, height=1000)
_rep17b = {"translated_blocks": 0, "skipped_blocks": 0, "warnings": [], "failure_reasons": _Counter()}
overlay_ocr_page(
    _pg17b,
    _img17b,
    [{"text": "The heart pumps blood.", "bbox": (60, 80, 400, 105), "conf": 95.0}],
    MapTranslator({"The heart pumps blood.": "Tim bơm máu."}),
    OPTS,
    _rep17b,
    0,
)
_px17 = _pg17b.get_pixmap().pixel(395, 82)  # trong lop che, ngoai chu dich
check(
    "A-17b: lop che lay mau panel (khong phai trang tinh)",
    abs(_px17[0] - 200) <= 13 and abs(_px17[2] - 240) <= 13,
    f"px={_px17}",
)

# Cong trang scan: >50% dong tin cay thap -> giu nguyen ca trang.
_doc17c = fitz.open()
_pg17c = _doc17c.new_page(width=595, height=842)
_img17c = Image.new("RGB", (595, 842), "white")
_src17c = _save(_doc17c, "a17c.pdf")
_orig_ocr = _ocr_mod.ocr_page
_orig_render = _tools_mod.pdf_render_page
try:
    _ocr_mod.ocr_page = lambda img, lang, opts, cmd=None: {
        "blocks": [
            {"text": "Line one here.", "bbox": (40, 80, 300, 100), "conf": 20.0},
            {"text": "Line two here.", "bbox": (40, 120, 300, 140), "conf": 25.0},
            {"text": "Line three here.", "bbox": (40, 160, 300, 180), "conf": 90.0},
        ],
        "warnings": [],
    }
    _tools_mod.pdf_render_page = lambda path, pno, dpi=200: _img17c
    _out17c = os.path.join(tmp, "a17c-vi.pdf")
    _rep17c = translate_pdf_layout(
        _src17c, _out17c, MapTranslator({"Line three here.": "Dòng ba ở đây."}), OPTS
    )
    _d17c = fitz.open(_out17c)
    _t17c = _d17c[0].get_text("text")
    # Luat user 2026-11-28 21:46-21:57: chi giu goc DUNG cho loi (dong yeu), phan
    # khac van dich; giu ca trang chi khi trang goc khong mo/dung duoc.
    check(
        "A-17c: >50% dong yeu -> CHI dong yeu giu goc, dong tot van dich (luat 21:57)",
        "Dòng ba" in _t17c,
        f"text xuat={_t17c[:100]!r}",
    )
    check(
        "A-17c: bao cao ghi trang scan yeu",
        _rep17c.get("failure_reasons", {}).get("trang_scan_ocr_loi", 0) >= 1,
        str(_rep17c.get("failure_reasons")),
    )
    _d17c.close()
finally:
    _ocr_mod.ocr_page = _orig_ocr
    _tools_mod.pdf_render_page = _orig_render

# Dich that bai (provider chan): viet lai text GOC len trang scan -
# trang van co lop chu, khong de trang.
class FailingTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        raise RuntimeError("provider bi chan (gia lap)")


_img17d = Image.new("RGB", (800, 1000), "white")
_d17d = ImageDraw.Draw(_img17d)
_d17d.text((60, 80), "Blood pressure is high.", fill="black")
_doc17d = fitz.open()
_pg17d = _doc17d.new_page(width=800, height=1000)
_rep17d = {"translated_blocks": 0, "skipped_blocks": 0, "warnings": [], "failure_reasons": _Counter()}
overlay_ocr_page(
    _pg17d,
    _img17d,
    [{"text": "Blood pressure is high.", "bbox": (60, 80, 400, 105), "conf": 95.0}],
    FailingTranslator(),
    OPTS,
    _rep17d,
    0,
)
_t17d = _pg17d.get_text("text")
check(
    "A-17d: dich loi -> text GOC van duoc viet len trang scan",
    "Blood pressure is high." in _t17d,
    f"text xuat={_t17d[:100]!r}",
)
check(
    "A-17d: ly do loi_dich duoc dem",
    _rep17d["failure_reasons"].get("loi_dich", 0) == 1,
    str(_rep17d["failure_reasons"]),
)
check(
    "A-17d: fallback khong tinh la block da dich",
    _rep17d["translated_blocks"] == 0,
    str(_rep17d["translated_blocks"]),
)

# ================================================================== A-19
# Kiem tra so/lieu tren file DICH + tran sau khi viet.
print("== A-19: so tren file dich + tran sau khi viet ==")
_src19 = _two_block_pdf("a19.pdf")
_out19 = os.path.join(tmp, "a19-vi.pdf")
_rep19 = translate_pdf_layout(
    _src19,
    _out19,
    MapTranslator(
        {
            "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
            # Co tinh lam mat '500' trong ban dich.
            "Take 500 mg of medicine twice daily.": "Uống mg thuốc hai lần mỗi ngày.",
        }
    ),
    OPTS,
)
# FIXS-6 (29/11): chot so CAP KHOI (E-NUM-BLOCK) bat truoc canh bao cap trang -> khoi mat
# so GIU NGUYEN BAN GOC (500 con tren file, dung luat "chi giu goc cho hong") + canh bao co
# trang + ma khoi + ly do so lieu. Canh bao cap trang (mat_so_tren_file) van la luoi cuoi.
_t19 = fitz.open(_out19)[0].get_text("text")
_w19 = _rep19.get("warnings", [])
_blk19 = ("500" in _t19 and "Take 500 mg" in _t19
          and any("Trang 1" in w and "số liệu" in w and "p0001-b" in w for w in _w19))
check(
    "A-19a: mat so 500 tren file dich -> mat_so_tren_file HOAC giu goc dung khoi do",
    _rep19.get("failure_reasons", {}).get("mat_so_tren_file", 0) == 1 or _blk19,
    f"{_rep19.get('failure_reasons')} text={_t19[:80]!r}",
)
check(
    "A-19a: canh bao ghi ro trang + so mat (hoac trang + khoi giu goc vi so lieu)",
    any("500" in w for w in _w19) or _blk19,
    str(_w19)[:200],
)

# Unit test _check_written_overflow: span vuot bbox goc.

# Lay bbox that cua block goc 'Short.' (11pt, goc 40,80).
_tmp19 = fitz.open()
_tp19 = _tmp19.new_page(width=595, height=842)
_tp19.insert_text((40, 80), "Short.", fontsize=11, fontname="helv")
_orig19 = _extract_blocks(_tp19)[0]
_tmp19.close()
_blk19 = {
    "bbox": _orig19["bbox"],
    "text": "Short.",
    "size": 11,
    "bold": False,
    "italic": False,
    "color": (0, 0, 0),
}
_doc19o = fitz.open()
_pg19o = _doc19o.new_page(width=595, height=842)
_pg19o.insert_text((40, 80), "A very long written line that runs far past the original box.", fontsize=11, fontname="helv")
_rep19o = {"warnings": [], "failure_reasons": _Counter()}
_check_written_overflow(
    _pg19o,
    [{"block": _blk19, "bbox": _orig19["bbox"], "orig_text": "Short.", "kind": "block"}],
    [_blk19],
    _rep19o,
    0,
)
check(
    "A-19b: span vuot bbox goc +2pt -> tran_khung_sau_xuat",
    _rep19o["failure_reasons"].get("tran_khung_sau_xuat", 0) == 1,
    str(_rep19o["failure_reasons"]),
)
_doc19o2 = fitz.open()
_pg19o2 = _doc19o2.new_page(width=595, height=842)
_pg19o2.insert_text((40, 80), "Short.", fontsize=11, fontname="helv")
_rep19o2 = {"warnings": [], "failure_reasons": _Counter()}
_check_written_overflow(
    _pg19o2,
    [{"block": _blk19, "bbox": _orig19["bbox"], "orig_text": "Short.", "kind": "block"}],
    [_blk19],
    _rep19o2,
    0,
)
check(
    "A-19b: span vua khung -> khong bao tran",
    _rep19o2["failure_reasons"].get("tran_khung_sau_xuat", 0) == 0,
    str(_rep19o2["failure_reasons"]),
)

# ================================================================== A-08 (gop)
# Noi day che do OCR: xuat PDF dung decide_page_ocr() theo opts (cung
# ham GUI xem truoc dung). Phan biet bang report["scan_pages"]: chi
# duong OCR moi ghi vao do. Luu y: che do auto chi OCR trang it chu
# KHI CO ANH SCAN PHU KIN TRANG - trang text ngan khong co anh scan
# (vd: 1 cong thuc) hoac chi co hinh minh hoa nho thi di duong text
# de giu bao ve cong thuc (A-16) va tranh lop chu OCR chong len lop
# text goc (A5).
print("== A-08 (gop): xuat PDF ton trong ocr_mode ==")
from app.config import DEFAULT_SETTINGS as _DEFAULT_SETTINGS  # noqa: E402

check(
    "A-08 (gop): DEFAULT_SETTINGS co ocr_mode='auto'",
    _DEFAULT_SETTINGS.get("ocr_mode") == "auto",
    f"ocr_mode={_DEFAULT_SETTINGS.get('ocr_mode')!r}",
)


def _short_scan_pdf(name, text="Hi."):
    """Trang hon hop that: lop text chi co vai ky tu + anh scan toan trang."""
    img = Image.new("RGB", (800, 1000), "white")
    ImageDraw.Draw(img).text((60, 80), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, pixmap=fitz.Pixmap(buf.getvalue()))
    page.insert_text((40, 80), text, fontsize=11, fontname="helv")
    return _save(doc, name)


def _scan_pages_of(rep):
    return [s["page"] for s in rep.get("scan_pages", [])]


_short_src = _short_scan_pdf("a08-short.pdf")

# V-raw (R1): scan OCR loi -> warning mang ma (E-OCR-02), khong nhung
# raw exception (duong dan tessdata) ra user.
with patch(
    "app.ocr_engine.ocr_page",
    side_effect=RuntimeError(
        "Tesseract crashed: error while loading shared libraries: "
        "libtesseract.so.5: cannot open shared object file"
    ),
):
    _rep_vr3 = translate_pdf_layout(_short_src, os.path.join(tmp, "vr3-vi.pdf"), MapTranslator(), OPTS)
check(
    "V-raw: scan OCR loi -> warning mang ma (E-OCR-02), khong raw",
    any("(E-OCR-02)" in w for w in _rep_vr3["warnings"])
    and not any("libtesseract" in w for w in _rep_vr3["warnings"]),
    str(_rep_vr3["warnings"]),
)
# auto + trang it chu CO ANH -> di duong OCR (ghi scan_pages).
_rep08a = translate_pdf_layout(
    _short_src, os.path.join(tmp, "a08a-vi.pdf"), MapTranslator(), dict(OPTS, ocr_mode="auto")
)
check(
    "A-08 (gop): auto + trang it chu co anh -> OCR (scan_pages co trang 1)",
    1 in _scan_pages_of(_rep08a),
    str(_scan_pages_of(_rep08a)),
)
# off + cung trang -> KHONG OCR (di duong text, khong ghi scan_pages).
_rep08o = translate_pdf_layout(
    _short_src, os.path.join(tmp, "a08o-vi.pdf"), MapTranslator(), dict(OPTS, ocr_mode="off")
)
check(
    "A-08 (gop): off + trang it chu co anh -> khong OCR (scan_pages rong)",
    _scan_pages_of(_rep08o) == [],
    str(_scan_pages_of(_rep08o)),
)
# forced + trang day chu (khong anh) -> van OCR.
_long_src = _fox_pdf("a08-long.pdf")
_rep08f = translate_pdf_layout(
    _long_src, os.path.join(tmp, "a08f-vi.pdf"), MapTranslator(), dict(OPTS, ocr_mode="forced")
)
check(
    "A-08 (gop): forced + trang day chu -> van OCR (scan_pages co trang 1)",
    1 in _scan_pages_of(_rep08f),
    str(_scan_pages_of(_rep08f)),
)
# auto + trang day chu -> di duong text (khong OCR).
_rep08a2 = translate_pdf_layout(
    _long_src, os.path.join(tmp, "a08a2-vi.pdf"), MapTranslator(), dict(OPTS, ocr_mode="auto")
)
check(
    "A-08 (gop): auto + trang day chu -> khong OCR (scan_pages rong)",
    _scan_pages_of(_rep08a2) == [],
    str(_scan_pages_of(_rep08a2)),
)
# auto + trang text ngan KHONG ANH (cong thuc, 38 ky tu) -> di duong
# text: khong OCR, cong thuc van duoc bao ve (hoi quy A-16).
_fml_src = _formula_pdf("a08-fml.pdf")
_rep08fml = translate_pdf_layout(
    _fml_src,
    os.path.join(tmp, "a08fml-vi.pdf"),
    FormulaTranslator(),
    dict(OPTS, ocr_mode="auto"),
)
_d08fml = fitz.open(os.path.join(tmp, "a08fml-vi.pdf"))
_t08fml = _d08fml[0].get_text("text")
check(
    "A-08 (gop): auto + trang ngan khong anh -> khong OCR",
    _scan_pages_of(_rep08fml) == [],
    str(_scan_pages_of(_rep08fml)),
)
check(
    "A-08 (gop): auto + trang ngan khong anh -> cong thuc con nguyen",
    "E = mc2" in _t08fml and "Năng lượng là" in _t08fml,
    f"text xuat={_t08fml[:100]!r}",
)
_d08fml.close()


def _short_text_small_img_pdf(name):
    """Trang text ngan (39 ky tu) + hinh minh hoa NHO (~1% dien tich)."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 80), "The treatment continues for six weeks.", fontsize=11, fontname="helv")
    img = Image.new("RGB", (100, 60), (180, 200, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page.insert_image(fitz.Rect(40, 120, 140, 180), pixmap=fitz.Pixmap(buf.getvalue()))
    return _save(doc, name)


# auto + trang text ngan chi co hinh nho -> di duong text (khong OCR):
# hinh nho khong phai anh scan; day nham sang duong OCR se lam lop
# chu OCR chong len lop text goc -> audit E-OVERLAP (hoi quy A5).
_small_src = _short_text_small_img_pdf("a08-smallimg.pdf")
_rep08s = translate_pdf_layout(
    _small_src,
    os.path.join(tmp, "a08s-vi.pdf"),
    MapTranslator({"The treatment continues for six weeks.": "Việc điều trị kéo dài sáu tuần."}),
    dict(OPTS, ocr_mode="auto"),
)
_d08s = fitz.open(os.path.join(tmp, "a08s-vi.pdf"))
_t08s = _d08s[0].get_text("text")
check(
    "A-08 (gop): auto + trang text ngan co hinh nho -> khong OCR",
    _scan_pages_of(_rep08s) == [],
    str(_scan_pages_of(_rep08s)),
)
check(
    "A-08 (gop): auto + trang text ngan co hinh nho -> dich bang duong text",
    "Việc điều trị kéo dài sáu tuần." in _t08s,
    f"text xuat={_t08s[:100]!r}",
)
check(
    "A-08 (gop): auto + trang text ngan co hinh nho -> audit 0 loi",
    (_rep08s.get("audit") or {}).get("errors") == [],
    str((_rep08s.get("audit") or {}).get("errors")),
)
_d08s.close()

# ================================================================== V1 (consolidate)
# A-23: engine song ngu Form XObject phai duoc GOI tu duong xuat bo cuc
# (translate_pdf_layout) - truoc V1 no chi ton tai trong exporter.py,
# khong co caller nao: tick "song ngu" o GUI cung khong ra file -dual.
print("== V1/A-23: xuat bo cuc goi engine song ngu (co caller that) ==")
_srcV = _fox_pdf("v1-fox.pdf")
_outV = os.path.join(tmp, "v1-fox-vi.pdf")
_repV = translate_pdf_layout(
    _srcV, _outV, MapTranslator(), dict(OPTS, bilingual=True)
)
_dualV = os.path.join(tmp, "v1-fox-vi-dual.pdf")
check("V1/A-23: tick song ngu -> co file mono", os.path.exists(_outV))
check("V1/A-23: tick song ngu -> co file -dual", os.path.exists(_dualV), _dualV)
check(
    "V1/A-23: report['bilingual'] ghi duong dan + kieu mac dinh",
    (_repV.get("bilingual") or {}).get("path") == _dualV
    and (_repV.get("bilingual") or {}).get("style") == "side-by-side",
    str(_repV.get("bilingual")),
)
_dV = fitz.open(_dualV)
check(
    "V1/A-23: dual side-by-side 1 trang (goc | dich)",
    len(_dV) == 1 and _dV[0].rect.width > 1000,
    f"pages={len(_dV)} w={_dV[0].rect.width}",
)
_dV.close()
check(
    "V1/A-23: bao cao xuat ghi ro duong dan ban song ngu",
    _dualV in format_layout_report(_repV),
)
# Kieu alternating: 1 trang goc -> dual 2 trang.
_outA = os.path.join(tmp, "v1-fox-alt-vi.pdf")
_repA = translate_pdf_layout(
    _srcV, _outA, MapTranslator(), dict(OPTS, bilingual=True, bilingual_style="alternating")
)
_dualA = os.path.join(tmp, "v1-fox-alt-vi-dual.pdf")
_dA = fitz.open(_dualA)
check(
    "V1/A-23: kieu alternating -> dual 2 trang [goc, dich]",
    len(_dA) == 2,
    f"pages={len(_dA)}",
)
_dA.close()
check(
    "V1/A-23: kieu alternating -> report ghi style alternating",
    (_repA.get("bilingual") or {}).get("style") == "alternating",
    str((_repA.get("bilingual") or {}).get("style")),
)
_outB = os.path.join(tmp, "v1-fox-badstyle-vi.pdf")
_repB = translate_pdf_layout(
    _srcV, _outB, MapTranslator(), dict(OPTS, bilingual=True, bilingual_style="kieu-la")
)
check(
    "V1/A-23: kieu khong hop le -> engine mac dinh side-by-side",
    (_repB.get("bilingual") or {}).get("style") == "side-by-side",
    str((_repB.get("bilingual") or {}).get("style")),
)
# Khong tick song ngu -> khong co file dual, khong co key bilingual.
_outN = os.path.join(tmp, "v1-fox-nodual-vi.pdf")
_repN = translate_pdf_layout(_srcV, _outN, MapTranslator(), dict(OPTS))
check(
    "V1/A-23: khong tick song ngu -> khong co file -dual",
    not os.path.exists(os.path.join(tmp, "v1-fox-nodual-vi-dual.pdf")),
)
check("V1/A-23: khong tick song ngu -> report khong co key bilingual", "bilingual" not in _repN)
# Mono da co (skipped) + chua co dual -> van lam dual, khong dich lai.
_outS = os.path.join(tmp, "v1-fox-skip-vi.pdf")
translate_pdf_layout(_srcV, _outS, MapTranslator(), dict(OPTS, overwrite=True))
_dualS = os.path.join(tmp, "v1-fox-skip-vi-dual.pdf")
_repS = translate_pdf_layout(
    _srcV, _outS, MapTranslator(), dict(OPTS, bilingual=True, overwrite=False)
)
check("V1/A-23: mono da co -> status skipped", _repS.get("status") == "skipped")
check(
    "V1/A-23: mono skipped nhung chua co dual -> van lam dual",
    os.path.exists(_dualS),
    _dualS,
)
# Loi song ngu KHONG lam hong ban mono.
_outF = os.path.join(tmp, "v1-fox-fail-vi.pdf")
import app.pdf_translate as _pt

_orig_xobj = _pt.export_bilingual_pdf_xobject


def _boom(*_a, **_k):
    raise RuntimeError("gia lap loi song ngu")


_pt.export_bilingual_pdf_xobject = _boom
try:
    _repF = translate_pdf_layout(
        _srcV, _outF, MapTranslator(), dict(OPTS, bilingual=True)
    )
finally:
    _pt.export_bilingual_pdf_xobject = _orig_xobj
check(
    "V1/A-23: loi song ngu khong lam hong ban mono",
    os.path.exists(_outF) and _repF.get("status") != "error",
    str(_repF.get("status")),
)
check(
    "V1/A-23: loi song ngu ghi vao report['bilingual']['error']",
    bool((_repF.get("bilingual") or {}).get("error")),
    str(_repF.get("bilingual")),
)

print("== R3-B: xuat file an toan (tmp + replace, kiem chung PDF) ==")
import zipfile as _zf_mod  # noqa: E402

from app import exporter as _exp_mod  # noqa: E402

_R3B_TMP = tempfile.mkdtemp(prefix="r3b-export-")
_R3B_PAGES = [
    {"page_no": 0, "orig": "Hello world " * 50, "trans": "Xin chao the gioi " * 50},
    {"page_no": 1, "orig": "Second page text " * 50, "trans": "Trang hai " * 50},
]


def _r3b_leftover_tmp():
    return [f for f in os.listdir(_R3B_TMP) if "sachdich-export-" in f]


# Xuat thuong van chay + khong de lai file tam.
_r3b_ok = True
for _fn, _args in [
    ("export_txt", (os.path.join(_R3B_TMP, "a.txt"), "T", _R3B_PAGES)),
    ("export_epub", (os.path.join(_R3B_TMP, "a.epub"), "T", _R3B_PAGES, "vi")),
    ("export_docx", (os.path.join(_R3B_TMP, "a.docx"), "T", _R3B_PAGES, "vi", "en")),
    (
        "export_bilingual_pdf_reportlab",
        (os.path.join(_R3B_TMP, "a.pdf"), "T", _R3B_PAGES),
    ),
    (
        "export_bilingual_pdf_fitz",
        (os.path.join(_R3B_TMP, "b.pdf"), "T", _R3B_PAGES, "zh-CN", "en"),
    ),
]:
    try:
        getattr(_exp_mod, _fn)(*_args)
        _r3b_ok = _r3b_ok and os.path.getsize(_args[0]) > 0
    except Exception as e:  # noqa
        _r3b_ok = False
        print(f"  R3-B xuat thuong loi {_fn}: {e}")
check(
    "R3-B: xuat thuong TXT/EPUB/DOCX/PDF van chay, file > 0 byte",
    _r3b_ok,
    f"tmp con lai: {_r3b_leftover_tmp()}",
)
check(
    "R3-B: xuat thuong khong de lai file tam",
    _r3b_leftover_tmp() == [],
    str(_r3b_leftover_tmp()),
)

# EPUB loi giua chung (o day gia lap) -> file cu nguyen ven, khong con
# 22 byte dut doan nhu truoc; file tam duoc don sach.
_r3b_good_epub = os.path.join(_R3B_TMP, "good.epub")
_exp_mod.export_epub(_r3b_good_epub, "T", _R3B_PAGES, "vi")
_r3b_before = open(_r3b_good_epub, "rb").read()


class _BoomZip(_zf_mod.ZipFile):
    def writestr(self, *a, **k):
        raise OSError("No space left on device (simulated)")

    def __exit__(self, *a):
        try:
            self.close()
        except Exception:
            pass
        return False


_r3b_real_zip = _zf_mod.ZipFile
_zf_mod.ZipFile = _BoomZip
try:
    _exp_mod.export_epub(_r3b_good_epub, "T", _R3B_PAGES, "vi")
    _r3b_epub_raised = False
except OSError:
    _r3b_epub_raised = True
finally:
    _zf_mod.ZipFile = _r3b_real_zip
check(
    "R3-B: EPUB loi giua chung van raise (khong im lang)",
    _r3b_epub_raised,
)
check(
    "R3-B: EPUB loi giua chung giu nguyen file cu",
    open(_r3b_good_epub, "rb").read() == _r3b_before,
    f"truoc {len(_r3b_before)} byte, sau {os.path.getsize(_r3b_good_epub)} byte",
)
check(
    "R3-B: EPUB loi khong de lai file tam",
    _r3b_leftover_tmp() == [],
    str(_r3b_leftover_tmp()),
)

# _verify_pdf_file: file 0 byte / sai so trang -> raise; file tot -> pass.
_r3b_zero = os.path.join(_R3B_TMP, "zero.pdf")
open(_r3b_zero, "wb").close()
try:
    _exp_mod._verify_pdf_file(_r3b_zero)
    _r3b_zero_raised = False
except OSError:
    _r3b_zero_raised = True
check("R3-B: _verify_pdf_file tu choi file 0 byte", _r3b_zero_raised)
try:
    _exp_mod._verify_pdf_file(os.path.join(_R3B_TMP, "a.pdf"), min_pages=99)
    _r3b_pages_raised = False
except OSError:
    _r3b_pages_raised = True
check("R3-B: _verify_pdf_file tu choi sai so trang", _r3b_pages_raised)
try:
    _exp_mod._verify_pdf_file(os.path.join(_R3B_TMP, "a.pdf"), min_pages=1)
    _r3b_good_ok = True
except OSError:
    _r3b_good_ok = False
check("R3-B: _verify_pdf_file chap nhan PDF tot", _r3b_good_ok)

# O dia day gia lap (RLIMIT_FSIZE, chi Unix): TXT loi thi file cu van
# nguyen (truoc day bi cat ve 0 byte); fitz/xobject loi thi khong de
# lai file dich. Bo qua tren Windows (khong co module resource).
try:
    import resource as _res_mod  # noqa: E402
    import signal as _sig_mod  # noqa: E402

    _r3b_have_rlimit = True
except ImportError:
    _r3b_have_rlimit = False
if _r3b_have_rlimit:
    _r3b_good_txt = os.path.join(_R3B_TMP, "good.txt")
    _exp_mod.export_txt(_r3b_good_txt, "T", _R3B_PAGES)
    _r3b_txt_before = open(_r3b_good_txt, encoding="utf-8").read()
    _sig_mod.signal(_sig_mod.SIGXFSZ, _sig_mod.SIG_IGN)
    _r3b_soft, _r3b_hard = _res_mod.getrlimit(_res_mod.RLIMIT_FSIZE)
    _res_mod.setrlimit(_res_mod.RLIMIT_FSIZE, (64, _r3b_hard))
    try:
        try:
            _exp_mod.export_txt(_r3b_good_txt, "T", _R3B_PAGES)
            _r3b_txt_raised = False
        except Exception:
            _r3b_txt_raised = True
        _r3b_txt_intact = (
            open(_r3b_good_txt, encoding="utf-8").read() == _r3b_txt_before
        )
    finally:
        _res_mod.setrlimit(_res_mod.RLIMIT_FSIZE, (_r3b_soft, _r3b_hard))
    check("R3-B: TXT o day raise (khong im lang)", _r3b_txt_raised)
    check(
        "R3-B: TXT o day giu nguyen file cu",
        _r3b_txt_intact,
        f"truoc {len(_r3b_txt_before)} ky tu",
    )
    check(
        "R3-B: TXT o day khong de lai file tam",
        _r3b_leftover_tmp() == [],
        str(_r3b_leftover_tmp()),
    )
else:
    check("R3-B: TXT o day (bo qua, khong co RLIMIT_FSIZE)", True)

# ================================================================== V-43 (v1.6.6 Buoc 4)
# Bao cao copy duoc KHONG chua trich doan noi dung sach: warning chi
# ghi ma doan (p0001-b001), format_layout_report chi ghi TEN FILE.
print("== V-43: bao cao khong lo trich doan sach ==")


class _FailFoxTranslator(MapTranslator):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "fox" in text:
            raise RuntimeError("Tất cả nhà cung cấp miễn phí đều lỗi (giả lập)")
        return super().translate_paragraph(text, src, dst, glossary, specialty)


_src_v43 = _fox_pdf("v43-sach.pdf")
_out_v43 = os.path.join(tmp, "v43-sach-vi.pdf")
_rep_v43 = translate_pdf_layout(_src_v43, _out_v43, _FailFoxTranslator(), dict(OPTS))
_warns_v43 = _rep_v43["warnings"]
check(
    "V-43: warning loi dich khong chua trich doan sach",
    not any("fox" in w.lower() or "lazy dog" in w.lower() for w in _warns_v43),
    str(_warns_v43),
)
check(
    "V-43: warning loi dich ghi ma doan p0001-b001",
    any("p0001-b001" in w for w in _warns_v43),
    str(_warns_v43),
)
_txt_v43 = format_layout_report(_rep_v43)
check(
    "V-43: bao cao chi ghi ten file, khong ghi full path nguon",
    "File: v43-sach.pdf" in _txt_v43 and tmp not in _txt_v43,
    _txt_v43.splitlines()[0] if _txt_v43 else "",
)
check(
    "V-43: bao cao khong chua trich doan sach",
    "quick brown" not in _txt_v43.lower() and "lazy dog" not in _txt_v43.lower(),
    str(_warns_v43),
)

# ================================================================== v1.6.6: song ngu tu doi kieu
# Kieu song ngu nay loi -> TU THU kieu khac, khong mat ban song ngu.
print("== v1.6.6: song ngu tu doi kieu khi loi ==")
import app.pdf_translate as _PT

_src_alt = _fox_pdf("v166-alt.pdf")
_mono_alt = os.path.join(tmp, "v166-alt-vi.pdf")
shutil.copy(_src_alt, _mono_alt)
_calls_alt = {"styles": []}


def _fake_dual_alt(src, mono, dst, style="side-by-side"):
    _calls_alt["styles"].append(style)
    if style == "side-by-side":
        raise RuntimeError("XObject side-by-side loi (gia lap)")
    return dst, {"links_kept": 1, "links_total": 1, "toc_entries": 0, "warnings": []}


_orig_dual_alt = _PT.export_bilingual_pdf_xobject
_PT.export_bilingual_pdf_xobject = _fake_dual_alt
try:
    _rep_alt = {"warnings": [], "failure_reasons": Counter()}
    _PT._build_dual_pdf(
        _src_alt, _mono_alt, dict(OPTS, bilingual=True, bilingual_style="side-by-side"),
        _rep_alt, force=True,
    )
    check(
        "v1.6.6: side-by-side loi -> tu doi alternating, van co ban song ngu",
        _rep_alt.get("bilingual", {}).get("style") == "alternating"
        and _calls_alt["styles"] == ["side-by-side", "alternating"]
        and any("tự xuất kiểu alternating" in w for w in _rep_alt["warnings"]),
        str(_rep_alt.get("bilingual")),
    )
finally:
    _PT.export_bilingual_pdf_xobject = _orig_dual_alt


def _fake_dual_all_fail(src, mono, dst, style="side-by-side"):
    raise RuntimeError(f"XObject {style} loi (gia lap)")


_PT.export_bilingual_pdf_xobject = _fake_dual_all_fail
try:
    _rep_alt2 = {"warnings": [], "failure_reasons": Counter()}
    _PT._build_dual_pdf(
        _src_alt, _mono_alt, dict(OPTS, bilingual=True, bilingual_style="side-by-side"),
        _rep_alt2, force=True,
    )
    check(
        "v1.6.6: ca 3 kieu song ngu loi -> ghi error, mono van duoc giao",
        _rep_alt2.get("bilingual", {}).get("error")
        and any("Không xuất được bản song ngữ" in w for w in _rep_alt2["warnings"]),
        str(_rep_alt2.get("bilingual")),
    )
finally:
    _PT.export_bilingual_pdf_xobject = _orig_dual_alt

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
