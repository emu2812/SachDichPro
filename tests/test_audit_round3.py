"""Test hoi quy vong kiem tra 3 (v1.6.1).

Moi test tuong ung 1 loi that da tai hien bang chay thu (xem bao cao
audit vong 3): gach noi ghep tu, PDF ma hoa crash dot xuat, ban dich
tran xuong block ke duoi, tieu de song ngu mat dau tieng Viet, routing
PDF song ngu sai khi ban goc CJK, doan dai bi cat mat ngam, ReportLab
LayoutError trang dai, EPUB sai ngon ngu/uid, tieu de muc viet hoa bi
xoa, DOCX sdt/field/footnote, PPTX master, XLSX comment, GUI checkbox
bo cuc + luu/khoi phuc cai dat + provider, project mat vi tri/bookmark
+ ghi khong atomic.

Chay:  python tests/test_audit_round3.py
(phan GUI can man hinh - chay duoi xvfb-run neu headless; neu khong co
man hinh thi phan GUI tu bo qua, khong lam hong file test).
"""

import json
import os
import sys
import tempfile

# realfix D7 (realpc): ho so tam MOI cho file test nay - HOME + USERPROFILE +
# APPDATA + LOCALAPPDATA + SACHDICH_DATA_DIR (Windows bo qua HOME -> truoc day
# test ghi vao ho so THAT va ui_lang 'fr' lan giua cac file test), chan mang ra
# ngoai, stdout UTF-8 (cp1252). PHAI truoc moi lenh import app.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)
with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as f:
    json.dump(
        {
            "src_lang": "en",
            "dst_lang": "fr",
            "specialty": "medical",
            "translate_provider": "deepl",
            "deepl_key": "fake-key-123",
            "layout_preserve": False,
        },
        f,
    )

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz

from app.exporter import (
    export_bilingual_pdf,
    export_bilingual_pdf_fitz,
    export_bilingual_pdf_reportlab,
    export_epub,
)
from app.layout import filter_header_footer
from app.pdf_tools import PDFError
from app.pdf_translate import (
    _fit_within_gap,
    _next_block_top,
    extract_blocks,
    fit_font_size,
    translate_pdf_layout,
)

FAILS = []
TMP = tempfile.mkdtemp(prefix="sachdich-r3_")


def check(name, cond, extra=""):
    if cond:
        print(f"  PASS {name}")
    else:
        print(f"  FAIL {name} {extra}")
        FAILS.append(name)


OPTS = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}


class FakeTranslator:
    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return "[VI] " + text

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_text(text, src, dst, glossary, specialty)


# ------------------------------------------------------------------ 1. gach noi
print("== 1. gach noi cuoi dong (pdf_translate.extract_blocks) ==")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(72, 100, 523, 300), "The well-\nknown method was used.", fontsize=12)
pg.insert_textbox(fitz.Rect(72, 150, 523, 300), "The treat-\nment worked well.", fontsize=12)
pg.insert_textbox(fitz.Rect(72, 200, 523, 300), "Score 5-\n3 in the game.", fontsize=12)
pg.insert_textbox(fitz.Rect(72, 250, 523, 300), "A state-\nof-the-art system.", fontsize=12)
texts = [b["text"] for b in extract_blocks(doc[0])]
joined = " | ".join(texts)
check("tu ghep giu gach noi (well-known)", "well-known" in joined, joined)
check("tu ghep giu gach noi (state-of-the-art)", "state-of-the-art" in joined, joined)
check("ngat mem noi lai (treatment)", "treatment" in joined, joined)
check("so khong bi ghep (5-3)", "5-3" in joined, joined)
check("khong con 'wellknown' sai", "wellknown" not in joined, joined)

# ------------------------------------------------------------------ 2. PDF ma hoa
print("== 2. PDF ma hoa (translate_pdf_layout) ==")
enc = os.path.join(TMP, "enc.pdf")
d3 = fitz.open()
d3.new_page(width=595, height=842).insert_text((72, 100), "Secret content here.", fontsize=12)
d3.save(enc, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="user123", owner_pw="owner123")
try:
    translate_pdf_layout(enc, os.path.join(TMP, "enc-vi.pdf"), FakeTranslator(), OPTS)
    check("PDF ma hoa bao loi ro rang", False, "khong raise gi ca")
except PDFError as e:
    check("PDF ma hoa bao loi ro rang", "mat khau" in str(e), str(e))
except Exception as e:
    check("PDF ma hoa bao loi ro rang", False, f"sai loai loi: {type(e).__name__}: {e}")

# ------------------------------------------------- 3. chong lan (don vi + e2e)
print("== 3. ban dich tran xuong block ke duoi ==")
blocks = [
    {"text": "A", "bbox": (72, 100, 200, 113)},
    {"text": "B", "bbox": (72, 120, 200, 133)},
    {"text": "C", "bbox": (300, 100, 450, 113)},  # cot ben kia, cung hang
    {"text": "D", "bbox": (72, 140, 200, 153)},
]
check(
    "_next_block_top tim block ngay duoi cung cot",
    _next_block_top(blocks, blocks[0]) == 120,
    str(_next_block_top(blocks, blocks[0])),
)
check(
    "_next_block_top bo qua block cot ben kia",
    _next_block_top(blocks, blocks[2]) is None,
    str(_next_block_top(blocks, blocks[2])),
)
check(
    "_next_block_top block cuoi tra None",
    _next_block_top(blocks, blocks[3]) is None,
    str(_next_block_top(blocks, blocks[3])),
)
# Text phai co khoang trang de wrap_text ngat dong duoc ("x"*150 la 1
# tu duy nhat nen luon 1 dong). "word "*30: o 11pt can 5 dong (72pt),
# co nho xuong 6pt vua 3 dong (27.6pt) trong khoang 28pt.
font = fitz.Font(fontname="helv")
_txt150 = ("word " * 30).strip()
size0, lines0, need0 = fit_font_size(font, _txt150, 200, 100, 11, "latin")
check("chu co so can nhieu dong o 11pt", len(lines0) >= 2, f"lines={len(lines0)} need={need0}")
fitted = _fit_within_gap(font, _txt150, 200, need0, 11, "latin", 130, 100)
check(
    "_fit_within_gap co nho vua khoang trong",
    fitted is not None and fitted[2] <= 28.5,
    str(fitted),
)
# San 10%: 1 dong o san (1.1pt) cao 7.3pt nen ngan sach phai < 6.8pt moi tra None.
check(
    "_fit_within_gap tra None khi khong the vua",
    _fit_within_gap(font, _txt150, 200, need0, 11, "latin", 108, 100) is None,
    str(_fit_within_gap(font, _txt150, 200, need0, 11, "latin", 108, 100)),
)

# --- e2e: 3 block cach nhau 20pt, ban dich 33 ky tu can 2 dong o co
# 6.05pt (san cu 55%) nhung vua 1 dong o 5.5pt - san moi 10% cho phep
# xuong toi 1.1pt nen clamp phai kich hoat o ~5.5pt, khong duoi 1.1pt.
print("== 3b. chong lan end-to-end (translate_pdf_layout) ==")


class _ExpandTranslator(FakeTranslator):
    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return "Bản dịch vừa đủ dài hai dòng chữ."


_dense = os.path.join(TMP, "dense.pdf")
_d = fitz.open()
_pg = _d.new_page(width=595, height=842)
_y = 100
for _t in ("Short line one here.", "Short line two here.", "Short line three."):
    _pg.insert_text((72, _y), _t, fontsize=11)
    _y += 20
_d.save(_dense)
_dense_out = os.path.join(TMP, "dense-vi.pdf")
translate_pdf_layout(_dense, _dense_out, _ExpandTranslator(), OPTS)
_od = fitz.open(_dense_out)
_out_blocks = []
_sizes = set()
for _b in _od[0].get_text("dict")["blocks"]:
    if _b["type"] == 0:
        _out_blocks.append((round(_b["bbox"][1], 1), round(_b["bbox"][3], 1)))
        for _ln in _b["lines"]:
            for _s in _ln["spans"]:
                _sizes.add(round(_s["size"], 1))
_overlap = any(
    _b0 < _a1 - 0.5 for (_a0, _a1), (_b0, _b1) in zip(sorted(_out_blocks), sorted(_out_blocks)[1:])
)
check("e2e: khong block nao chong len nhau", not _overlap, str(sorted(_out_blocks)))
# B-07 (R1) + san 10% (user 2026-11-22): test cu doi "co chu < 6.05pt" -
# tuc la doi co XUONG DUOI san 55% (6.05pt cua co 11pt), dung la loi B-07
# (3 cho truyen min_size=5.0 tuyet doi pha san). San moi la 10% (1.1pt
# cua co 11pt). Ky vong dung: co nho (co block < 11pt, chung to clamp
# kich hoat - ban dich vua 1 dong o ~5.5pt, duoi san cu) NHUNG khong
# block nao duoi san moi 1.1pt.
check(
    "e2e: clamp kich hoat (co nho nhung khong duoi san 10%)",
    any(s < 11 for s in _sizes) and all(s >= 1.1 for s in _sizes),
    str(sorted(_sizes)),
)

# ------------------------------------------------- 4/5/6. PDF song ngu + EPUB
print("== 4. tieu de song ngu tieng Viet + routing CJK ==")
_bil = os.path.join(TMP, "bil-vi.pdf")
export_bilingual_pdf_fitz(
    _bil,
    "Sách hướng dẫn phổ biến",
    [{"page_no": 0, "orig": "Hello world", "trans": "Xin chào thế giới phổ biến"}],
    "vi",
)
_bt = fitz.open(_bil)[0].get_text("text")
check("tieu de Viet giu dau (phổ biến)", "phổ" in _bt and "biến" in _bt, repr(_bt[:120]))
_bil2 = os.path.join(TMP, "bil-zh-vi.pdf")
export_bilingual_pdf(
    _bil2,
    "Sách Trung-Việt",
    [{"page_no": 0, "orig": "这是一个中文句子。", "trans": "Đây là một câu tiếng Trung."}],
    dst_lang="vi",
    src_lang="zh-CN",
)
_bt2 = fitz.open(_bil2)[0].get_text("text")
check("ban goc CJK khong thanh ky tu NUL", "\x00" not in _bt2, repr(_bt2[:80]))
check("ban goc CJK doc duoc chu Han", "这" in _bt2, repr(_bt2[:80]))

print("== 5. doan dich dai khong bi cat mat (fitz phan trang) ==")
_long = os.path.join(TMP, "bil-long.pdf")
export_bilingual_pdf_fitz(
    _long,
    "Sach dai",
    [{"page_no": 0, "orig": "Short.", "trans": "Dịch mẫu. " * 1200}],
    "vi",
)
_ld = fitz.open(_long)
_all = "".join(p.get_text("text") for p in _ld)
check(
    "12000 ky tu giu lai gan nhu day du",
    _all.count("Dịch mẫu") >= 1000,
    f"dem duoc {_all.count('Dịch mẫu')}/1200, {_ld.page_count} trang",
)
check("doan dai trai ra nhieu trang", _ld.page_count > 1, f"{_ld.page_count} trang")

print("== 6. trang dai ReportLab khong LayoutError ==")
_rl = os.path.join(TMP, "bil-rl.pdf")
try:
    export_bilingual_pdf_reportlab(
        _rl,
        "Sach dai",
        [{"page_no": 0, "orig": "Câu gốc. " * 1500, "trans": "Câu dài. " * 1500}],
    )
    _rd = fitz.open(_rl)
    check("ReportLab xuat duoc trang dai", _rd.page_count >= 2, f"{_rd.page_count} trang")
    _rt = "".join(p.get_text("text") for p in _rd)
    check("noi dung trang dai con day du", _rt.count("Câu dài") >= 1000, str(_rt.count("Câu dài")))
except Exception as e:
    check("ReportLab xuat duoc trang dai", False, f"{type(e).__name__}: {e}")

print("== 7. EPUB ngon ngu + uid ==")
_epub = os.path.join(TMP, "book.epub")
export_epub(
    _epub,
    "Livre test",
    [{"page_no": 0, "orig": "Hello", "trans": "Bonjour le monde"}],
    dst_lang="fr",
)
import zipfile

_z = zipfile.ZipFile(_epub)
_opf = _z.read("OEBPS/content.opf").decode("utf-8")
_ncx = _z.read("OEBPS/toc.ncx").decode("utf-8")
check("EPUB dc:language theo dst_lang", "<dc:language>fr</dc:language>" in _opf, _opf[:400])
import re as _re

_m1 = _re.search(r'<dc:identifier id="bookid">([^<]+)</dc:identifier>', _opf)
_m2 = _re.search(r'<meta name="dtb:uid" content="([^"]+)"/>', _ncx)
check(
    "EPUB uid NCX khop OPF",
    bool(_m1 and _m2 and _m1.group(1) == _m2.group(1)),
    f"opf={_m1.group(1) if _m1 else None} ncx={_m2.group(1) if _m2 else None}",
)

# ------------------------------------------------- 8. header/footer
print("== 8. tieu de muc viet hoa khong bi xoa ==")
_hf_blocks = [
    {"text": "INTRODUCTION", "bbox": (50, 20, 200, 32)},
    {"text": "METHODS", "bbox": (50, 20, 200, 32)},
    {"text": "SÁCH DỊCH PRO", "bbox": (50, 20, 250, 32)},
    {"text": "Body text here is normal content.", "bbox": (50, 400, 500, 412)},
    {"text": "More body text on this page.", "bbox": (50, 420, 500, 432)},
]
kept, removed = filter_header_footer(_hf_blocks, 800)
_kt = [b["text"] for b in kept]
_rt = [b["text"] for b in removed]
check("INTRODUCTION duoc giu", "INTRODUCTION" in _kt, str(_kt))
check("METHODS duoc giu", "METHODS" in _kt, str(_kt))
# fix45 (user 15:37): header chay PHAI duoc dich -> duoc giu lai, khong bi loai.
check("header chay nhieu tu duoc giu de dich", "SÁCH DỊCH PRO" in _kt and not _rt, str(_rt))

# ------------------------------------------------- 9/10/11. Office
print("== 9. DOCX: sdt / field / footnote / deleted ==")
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from app.office import translate_docx, translate_pptx, translate_xlsx

_src_docx = os.path.join(TMP, "sdt.docx")
_doc = Document()
_doc.add_paragraph("Normal paragraph to translate.")
# Content control (w:sdt)
_sdt = parse_xml(
    f"<w:sdt {nsdecls('w')}><w:sdtContent><w:p><w:r><w:t>SDT text to translate.</w:t></w:r>"
    f"</w:p></w:sdtContent></w:sdt>"
)
_doc.element.body.append(_sdt)
# Field don gian (w:fldSimple)
_pf = _doc.add_paragraph()
_pf._p.append(
    parse_xml(
        f'<w:fldSimple {nsdecls("w")} w:instr=" REF x "><w:r><w:t>Field text to translate.'
        f"</w:t></w:r></w:fldSimple>"
    )
)
# Chu bi xoa (w:del) - khong duoc dich
_pd = _doc.add_paragraph()
_pd._p.append(parse_xml(f"<w:del {nsdecls('w')}><w:r><w:t>Deleted text.</w:t></w:r></w:del>"))
# Footnote: them part word/footnotes.xml vao goi
from docx.opc.constants import CONTENT_TYPE as _CT
from docx.opc.constants import RELATIONSHIP_TYPE as _RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part

_fn_xml = (
    '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:footnote w:id="1"><w:p><w:r><w:t>Footnote text to translate.</w:t></w:r></w:p>'
    "</w:footnote></w:footnotes>"
)
_fn_part = Part(
    PackURI("/word/footnotes.xml"), _CT.WML_FOOTNOTES, _fn_xml.encode("utf-8"), _doc.part.package
)
_doc.part.package.relate_to(_fn_part, _RT.FOOTNOTES)
_doc.save(_src_docx)
_out_docx = os.path.join(TMP, "sdt-vi.docx")
_rep = translate_docx(_src_docx, _out_docx, FakeTranslator(), OPTS)
import zipfile as _zf

_zx = _zf.ZipFile(_out_docx)
_doc_xml = _zx.read("word/document.xml").decode("utf-8")
_fn_out = _zx.read("word/footnotes.xml").decode("utf-8")
check("DOCX sdt duoc dich", "[VI] SDT text to translate." in _doc_xml, _doc_xml[:300])
check("DOCX field duoc dich", "[VI] Field text to translate." in _doc_xml, _doc_xml[:300])
check("DOCX doan thuong van dich", "[VI] Normal paragraph" in _doc_xml)
check("DOCX chu bi xoa KHONG dich", "[VI] Deleted text." not in _doc_xml)
check("DOCX footnote duoc dich", "[VI] Footnote text to translate." in _fn_out, _fn_out[:200])
check("DOCX dem so doan dich >= 4", _rep["translated"] >= 4, str(_rep))

print("== 10. PPTX: slide master / layout ==")
from pptx import Presentation
from pptx.util import Inches

_src_pptx = os.path.join(TMP, "master.pptx")
_prs = Presentation()
_slide = _prs.slides.add_slide(_prs.slide_layouts[6])  # blank
_tx = _slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
_tx.text_frame.text = "Slide body text."
_master = _prs.slide_masters[0]
# MasterShapes khong co add_textbox -> chen textbox bang XML thô.
from pptx.oxml import parse_xml as _pptx_parse_xml

_msp = _pptx_parse_xml(
    '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    '<p:nvSpPr><p:cNvPr id="100" name="Footer Text"/>'
    '<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
    '<p:spPr><a:xfrm><a:off x="457200" y="182880"/><a:ext cx="3657600" cy="457200"/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
    '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/>'
    "<a:t>CONFIDENTIAL footer on master.</a:t></a:r></a:p></p:txBody></p:sp>"
)
_master.shapes._spTree.append(_msp)
# Placeholder tren master: chi la goi y, khong phai noi dung that.
try:
    _master.placeholders[0].text = "Master Title Prompt"
    _has_master_ph = True
except Exception:
    _has_master_ph = False
_prs.save(_src_pptx)
_out_pptx = os.path.join(TMP, "master-vi.pptx")
_rep2 = translate_pptx(_src_pptx, _out_pptx, FakeTranslator(), OPTS)
_prs2 = Presentation(_out_pptx)
_slide_text = " ".join(sh.text_frame.text for sh in _prs2.slides[0].shapes if sh.has_text_frame)
_master_text = " ".join(
    sh.text_frame.text for sh in _prs2.slide_masters[0].shapes if sh.has_text_frame
)
check("PPTX slide dich binh thuong", "[VI] Slide body text." in _slide_text, _slide_text)
check("PPTX master duoc dich", "[VI] CONFIDENTIAL footer on master." in _master_text, _master_text)
if _has_master_ph:
    check(
        "PPTX placeholder master KHONG dich",
        "Master Title Prompt" in _master_text and "[VI] Master Title Prompt" not in _master_text,
        _master_text,
    )

print("== 11. XLSX: comment cua o ==")
from openpyxl import load_workbook
from openpyxl.comments import Comment

_src_xlsx = os.path.join(TMP, "cmt.xlsx")
from openpyxl import Workbook

_wb = Workbook()
_ws = _wb.active
_ws["A1"] = "Cell text to translate."
_ws["A1"].comment = Comment("Comment text to translate.", "Author")
_wb.save(_src_xlsx)
_out_xlsx = os.path.join(TMP, "cmt-vi.xlsx")
_rep3 = translate_xlsx(_src_xlsx, _out_xlsx, FakeTranslator(), OPTS)
_wb2 = load_workbook(_out_xlsx)
_c = _wb2.active["A1"]
check("XLSX o dich binh thuong", _c.value == "[VI] Cell text to translate.", str(_c.value))
check(
    "XLSX comment duoc dich",
    _c.comment is not None and _c.comment.text == "[VI] Comment text to translate.",
    str(_c.comment.text if _c.comment else None),
)

# ------------------------------------------------- 12. project atomic
print("== 12. luu project atomic ==")
from app.project import load_project, new_project, save_project

_proj_path = os.path.join(TMP, "test.sach")
_data = new_project("Sach", "en", "vi", "medical")
_data["pages"] = [{"page_no": 0, "orig": "o", "trans": "t"}]
_data["current_page"] = 1
_data["bookmarks"] = [0]
save_project(_proj_path, _data)
_loaded = load_project(_proj_path)
check("project luu/mo giu current_page", _loaded.get("current_page") == 1, str(_loaded))
check("project luu/mo giu bookmarks", _loaded.get("bookmarks") == [0], str(_loaded))
# Ghi de nhieu lan khong lam hong file (ghi tam + replace).
for _i in range(3):
    _data["current_page"] = _i
    save_project(_proj_path, _data)
check(
    "ghi de project van doc duoc",
    load_project(_proj_path).get("current_page") == 2,
    str(load_project(_proj_path).get("current_page")),
)

# ------------------------------------------------- 13. GUI
print("== 13. GUI: checkbox bo cuc, khoi phuc cai dat, provider, luu project ==")
try:
    import tkinter as tk
    from unittest import mock

    from app import gui as _gui

    try:
        _app = _gui.App()
        _has_gui = True
    except tk.TclError as _e:
        _has_gui = False
        print(f"  (bo qua test GUI: khong co man hinh: {_e})")
    if _has_gui:
        # Combo tab 1 khoi phuc tu settings.json da gieo (en/fr/medical).
        check(
            "GUI src khoi phuc tu settings",
            _app.src_combo.get().startswith("en - "),
            _app.src_combo.get(),
        )
        check(
            "GUI dst khoi phuc tu settings",
            _app.dst_combo.get().startswith("fr - "),
            _app.dst_combo.get(),
        )
        check(
            "GUI specialty khoi phuc tu settings",
            _app.spec_combo.get().startswith("medical - "),
            _app.spec_combo.get(),
        )
        # fix45 KEYLESS-ONLY (user 2026-11-22): DeepL/Microsoft bo khoi giao
        # dien -> settings cu "deepl" hien thanh Google (khong con lua chon can key).
        check(
            "GUI provider deepl cu -> hien google (keyless-only)",
            _app.prov_combo.get().startswith("google - ")
            and not any("deepl" in v or "microsoft" in v for v in _app.prov_combo.cget("values")),
            _app.prov_combo.get(),
        )
        check("GUI layout_var theo settings (False)", _app.layout_var.get() is False)
        # _current_options doc duoc checkbox bo cuc.
        _app.layout_var.set(True)
        check(
            "GUI _current_options co layout_preserve",
            _app._current_options().get("layout_preserve") is True,
        )
        _app.layout_var.set(False)
        check(
            "GUI _current_options False khi bo chon",
            _app._current_options().get("layout_preserve") is False,
        )
        # _save_settings: provider deepl cu -> luu thanh google (keyless-only).
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), encoding="utf-8") as _f:
            _saved = json.load(_f)
        check(
            "GUI _save_settings deepl cu -> google (keyless-only)",
            _saved.get("translate_provider") == "google",
            str(_saved.get("translate_provider")),
        )
        check(
            "GUI _save_settings luu dst_lang",
            _saved.get("dst_lang") == "fr",
            str(_saved.get("dst_lang")),
        )
        check(
            "GUI _save_settings luu specialty",
            _saved.get("specialty") == "medical",
            str(_saved.get("specialty")),
        )
        check(
            "GUI _save_settings luu layout_preserve",
            _saved.get("layout_preserve") is False,
            str(_saved.get("layout_preserve")),
        )
        # _persist_choices luu lua chon moi.
        _app.dst_combo.set("de - Tiếng Đức")
        _app._persist_choices()
        with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), encoding="utf-8") as _f:
            _saved2 = json.load(_f)
        check(
            "GUI _persist_choices luu dst_lang moi",
            _saved2.get("dst_lang") == "de",
            str(_saved2.get("dst_lang")),
        )
        # _export_layout bi chan khi checkbox tat (khong mo hop thoai file).
        with (
            mock.patch.object(_gui.messagebox, "showinfo") as _mi,
            mock.patch.object(
                _gui.filedialog,
                "asksaveasfilename",
                side_effect=AssertionError("khong duoc hoi file"),
            ),
            mock.patch.object(
                _gui.filedialog,
                "askdirectory",
                side_effect=AssertionError("khong duoc hoi thu muc"),
            ),
        ):
            _app.layout_var.set(False)
            _app._export_layout()
        check("GUI _export_layout bao khi tat bo cuc", bool(_mi.call_args), "khong hien thong bao")
        # _save_project giu current_page + bookmarks.
        _app.pages = [
            {
                "page_no": 0,
                "orig": "o1",
                "trans": "t1",
                "ocr_conf": 100.0,
                "reviewed": True,
                "warnings": [],
                "low_words": [],
                "image": "",
            },
            {
                "page_no": 1,
                "orig": "o2",
                "trans": "t2",
                "ocr_conf": 100.0,
                "reviewed": False,
                "warnings": [],
                "low_words": [],
                "image": "",
            },
        ]
        _app.project = {"current_page": 1, "bookmarks": [0, 1]}
        _app._reader_page = 1
        _app.files = ["a.pdf"]
        _proj_out = os.path.join(TMP, "gui.sach")
        with mock.patch.object(_gui.filedialog, "asksaveasfilename", return_value=_proj_out):
            _app._save_project()
        _lp = load_project(_proj_out)
        check(
            "GUI _save_project giu current_page",
            _lp.get("current_page") == 1,
            str(_lp.get("current_page")),
        )
        check(
            "GUI _save_project giu bookmarks",
            _lp.get("bookmarks") == [0, 1],
            str(_lp.get("bookmarks")),
        )
        _app.destroy()
except Exception as e:
    import traceback

    traceback.print_exc()
    check("GUI chay khong loi ngoai le", False, f"{type(e).__name__}: {e}")

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("PASSED ALL")
