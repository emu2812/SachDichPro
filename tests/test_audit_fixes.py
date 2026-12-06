"""Test hoi quy cho cac loi tim duoc o dot kiem tra sau v1.5.0.

Moi test tuong ung 1 loi da tai hien bang chay thu (xem bao cao audit):
logistics nuot chu hoa, medical don vi ghep / ICD-11 / viet tat,
TM cache bo qua chuyen nganh, chunk rong bi nuot, EPUB hong,
DOCX chet ca file / hyperlink lap / bang long / header dich 2 lan,
PPTX notes, quality bao sai / bo lot, layout thu tu doc / gach noi /
tieu de chuong, OCR careful / RTL / deskew / OSD.
"""

import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# realfix B (realpc D1): KHONG BAO GIO cham Google/trinh duyet THAT (worker
# WebView2 / Chrome) - tat duong trinh duyet + gai bay bao loi to neu bi vuot.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# realfix F (realpc D2/D3/D7 + P7): cach ly du lieu/mang + UTF-8 stdout (cp1252
# tren Windows); _isolate tu import _no_browser. Phai dung TRUOC moi import app.
import _isolate  # noqa: E402

_isolate.utf8_stdio()
import _no_browser  # noqa: E402,F401

# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import exporter, layout, medical, office, quality
from app.logistics import apply_logistics_glossary, protect_logistics_text
from app.ocr_engine import _unrotate_bbox, merge_engine_results, ocr_tesseract
from app.translator import TranslationMemory, Translator, _split_chunks

FAILS = []


def check(name, cond, extra=""):
    if cond:
        print(f"  PASS {name}")
    else:
        print(f"  FAIL {name} {extra}")
        FAILS.append(name)


# ------------------------------------------------------------------ logistics
print("== logistics: bao ve khong duoc nuot chu tieng Anh ==")
text, slots = protect_logistics_text("CARGO AND PORTS ARE READY FOR SHIPMENT.")
check("ALL-CAPS khong bi khoa", not slots, str(slots))
text, slots = protect_logistics_text("DELIVERY ORDER for the shipment.")
check("DELIVERY ORDER khong bi khoa", not slots, str(slots))
text, slots = protect_logistics_text("Port of loading: POL VNSGN, POD CNSHA.")
check("ma cang co tu khoa duoc bao ve", len(slots) == 2, str(slots))
text, slots = protect_logistics_text("Tracking ABCDEFGH1234 and ORDER 5678.")
check("tracking co so duoc bao ve", "ABCDEFGH1234" in slots.values(), str(slots))
text, slots = protect_logistics_text("20 pcs, 5 CTNS, 10 T cargo, 5 PKGS.")
check("don vi viet hoa duoc bao ve", len(slots) == 4, str(slots))
text, slots = protect_logistics_text("Weight 1,000 kg and 12,5 kg.")
check("so kieu chau Au duoc bao ve nguyen cum", len(slots) == 2, str(slots))
text, slots = protect_logistics_text("HS code 847130 and container MSKU 1234567.")
check("HS 6 so + container viet cach", len(slots) == 2, str(slots))
text, slots = protect_logistics_text("bill of lading and bill of lading again.")
# M6 (R1): "bill of lading" KHONG con la KEEP_TERM (giu tieng Anh) -
# no co trong LOGISTICS_GLOSSARY ("van don duong bien") nen protect
# khong duoc khoa no lai (khoa thi glossary chet, khong bao gio dich).
# Hanh vi dung: protect 0 slot + glossary dich ca 2 lan.
check("cum giu nguyen thay ca 2 lan", len(slots) == 0, str(slots))
check(
    "bill of lading: glossary dich ca 2 lan",
    apply_logistics_glossary("bill of lading and bill of lading again.").count("n đơn đường biển")
    == 2,
    apply_logistics_glossary("bill of lading and bill of lading again."),
)

# ------------------------------------------------------------------ medical
print("== medical: don vi ghep, ICD-11, viet tat, Latin ==")


def med_slots(t):
    return medical.protect_medical_text(t)[1]


check("10 ml/kg bao ve nguyen cum", "10 ml/kg" in med_slots("Dose 10 ml/kg daily.").values())
check("5.0 mmol/L bao ve nguyen cum", "5.0 mmol/L" in med_slots("Level 5.0 mmol/L.").values())
check(
    "2.5 mg/kg/day bao ve nguyen cum", "2.5 mg/kg/day" in med_slots("Give 2.5 mg/kg/day.").values()
)
check("BP 120/80 mmHg bao ve nguyen cum", "120/80 mmHg" in med_slots("BP 120/80 mmHg.").values())
check("ICD-11 1A00 duoc bao ve", "1A00" in med_slots("ICD-11 code 1A00.").values())
check("ICD-10 I50.9 van duoc bao ve", "I50.9" in med_slots("ICD I50.9.").values())
check("H2SO4 duoc bao ve", "H2SO4" in med_slots("Acid H2SO4 dilute.").values())
check("vitamin D3 duoc bao ve", "vitamin D3" in med_slots("Take vitamin D3 daily.").values())
check("COVID-19 duoc bao ve", "COVID-19" in med_slots("Patient had COVID-19.").values())
check("OR (phong mo) duoc bao ve", "OR" in med_slots("Taken to the OR for surgery.").values())
check(
    "500mg khong khoang trang van duoc bao ve", "500mg" in med_slots("Take 500mg daily.").values()
)
_, slots = medical.protect_medical_text("in vivo and in vitro, in vivo again")
vals = list(slots.values())
check("Latin bao ve ca 2 lan xuat hien", vals.count("in vivo") == 2, str(vals))

# ------------------------------------------------------------------ translator
print("== translator: chunk rong, cache, tach chunk ==")


class FakeProvider:
    """Gia lap provider: tra rong o chunk 2, tra dich o chunk khac."""

    def __init__(self):
        self.calls = 0

    def google(self, text, src, dst):
        self.calls += 1
        if "Sentence two" in text:
            return ""
        return "[GG] " + text


import app.translator as tr_mod

fp = FakeProvider()
tr_mod._google_translate = fp.google
# N4 (2026-11-24): MyMemory bo han. UIC: LibreTranslate da AN HOAN TOAN (online
# chi Google) -> provider sau Google = Dich offline (gia lap, coi nhu co bo dich).
tr_mod._argos_translate = lambda text, src, dst, terms=None: "[LB] " + text
tr_mod.Translator._argos_available = staticmethod(lambda: True)
settings = {
    "libretranslate_url": "https://libre.tu-host.local",
    "translate_provider": "google",
    "translate_free_only": True,
    "translate_delay": 0,
    "medical_glossary": False,
}
t = Translator(settings=settings, tm=TranslationMemory(db_path=":memory:"))
long_text = ("Sentence one is here. " * 300) + ("Sentence two is here. " * 300)
try:
    t._call_provider("google", long_text, "en", "vi")
    check("chunk rong phai bao loi (khong nuot)", False)
except RuntimeError as e:
    check("chunk rong phai bao loi (khong nuot)", "rỗng" in str(e), str(e))
out = t.translate_raw(long_text, "en", "vi")
check("chunk rong -> fallback sang provider sau", out.startswith("[LB]"), out[:20])
check("fallback giu du ca 2 cau", "Sentence two" in out)


class CountingTranslator(Translator):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.raw_calls = 0

    def translate_raw(self, text, src, dst):
        # fix45 prov: chi dem lan dich BAN GOC (cache miss); lan dich lai
        # co placeholder thuat ngu (ap tu dien sau dich) khong tinh.
        if "__S" not in text:
            self.raw_calls += 1
        return "[DICH] " + text


ct = CountingTranslator(settings=settings, tm=TranslationMemory(db_path=":memory:"))
ct.translate_paragraph("The heart failure patient needs care.", "en", "vi", specialty="general")
ct.translate_paragraph("The heart failure patient needs care.", "en", "vi", specialty="medical")
check("doi chuyen nganh khong dung cache cu", ct.raw_calls == 2, str(ct.raw_calls))
ct.translate_paragraph(
    "The heart failure patient needs care.",
    "en",
    "vi",
    glossary={"heart failure": "suy tim"},
    specialty="general",
)
ct.translate_paragraph(
    "The heart failure patient needs care.",
    "en",
    "vi",
    glossary={"heart failure": "tim that bai"},
    specialty="general",
)
check("doi tu dien khong dung cache cu", ct.raw_calls == 4, str(ct.raw_calls))

cjk = "第一句。第二句。第三句。第四句。第五句。" * 30
chunks = _split_chunks(cjk, 450)
check(
    "CJK cat o ranh gioi cau",
    all(c.endswith(("。", "！", "？")) or c is chunks[-1] for c in chunks),
)
check("CJK khong cat giua cau", "".join(chunks) == cjk)
parts = _split_chunks("Dr. Smith met Mr. Johnson in the U.S. Army. He was fine.", 450)
check("viet tat khong bi tach nham", len(parts) == 1 and "Dr. Smith" in parts[0], str(parts))

# ------------------------------------------------------------------ EPUB
print("== exporter: EPUB ky tu dieu khien, identifier, trang rong ==")
pages = [{"page_no": 0, "orig": "Hello\x01\x02world", "trans": "Xin chào\x07bạn"}]
with tempfile.TemporaryDirectory() as d:
    p1 = os.path.join(d, "a.epub")
    exporter.export_epub(p1, "Test\x03Book", pages)
    # realfix F (realpc D2): ZipFile PHAI dong (with) - truoc day de mo ->
    # Windows WinError 32 khi TemporaryDirectory xoa a.epub.
    bad = []
    with zipfile.ZipFile(p1) as z:
        for name in z.namelist():
            if name.endswith((".xhtml", ".opf", ".ncx")):
                try:
                    ET.fromstring(z.read(name))
                except ET.ParseError as e:
                    bad.append((name, str(e)))
        opf = z.read("OEBPS/content.opf").decode()
    check("EPUB co ky tu dieu khien van parse duoc XML", not bad, str(bad))
    m = re.search(r"sachdich-([0-9a-f]+)", opf)
    p2 = os.path.join(d, "b.epub")
    exporter.export_epub(p2, "Test\x03Book", pages)
    with zipfile.ZipFile(p2) as z2:
        opf2 = z2.read("OEBPS/content.opf").decode()
    m2 = re.search(r"sachdich-([0-9a-f]+)", opf2)
    check("identifier EPUB on dinh giua 2 lan xuat", m and m2 and m.group(1) == m2.group(1))
    check("EPUB: khong con handle nao toi a.epub/b.epub sau khi doc (D2, WinError 32)",
          not _isolate.open_handles(d), str(_isolate.open_handles(d)))
    try:
        exporter.export_epub(os.path.join(d, "c.epub"), "Empty", [])
        check("EPUB 0 trang phai bao loi ro", False)
    except ValueError:
        check("EPUB 0 trang phai bao loi ro", True)

# ------------------------------------------------------------------ Office
print("== office: DOCX/PPTX ben khi 1 doan loi, hyperlink, bang long, notes ==")


class FlakyTranslator:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        if self.fail_on and self.fail_on in text:
            raise RuntimeError("provider loi gia lap")
        return "[VI] " + text


def add_hyperlink(paragraph, url, text):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hl = OxmlElement("w:hyperlink")
    hl.set(qn("r:id"), r_id)
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = text
    r.append(t)
    hl.append(r)
    paragraph._p.append(hl)


with tempfile.TemporaryDirectory() as d:
    from docx import Document

    # 1 doan loi khong giet ca file
    doc = Document()
    doc.add_paragraph("First good paragraph here.")
    doc.add_paragraph("Second BAD paragraph here.")
    doc.add_paragraph("Third good paragraph here.")
    src = os.path.join(d, "t.docx")
    doc.save(src)
    dst = os.path.join(d, "t-vi.docx")
    rep = office.translate_docx(
        src, dst, FlakyTranslator(fail_on="BAD"), {"src_lang": "en", "dst_lang": "vi"}
    )
    check("DOCX 1 doan loi van xong file", os.path.exists(dst) and rep["translated"] == 2, str(rep))
    check("DOCX 1 doan loi co canh bao", len(rep["warnings"]) == 1, str(rep))
    # hyperlink khong lap chu
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("Read the ")
    add_hyperlink(p, "https://example.com", "guidelines")
    p.add_run(" carefully.")
    src = os.path.join(d, "h.docx")
    doc.save(src)
    dst = os.path.join(d, "h-vi.docx")
    office.translate_docx(src, dst, FlakyTranslator(), {"src_lang": "en", "dst_lang": "vi"})
    _od = Document(dst)
    out_text = _od.paragraphs[0].text
    # FIXP (USER 2026-11-28 20:29): chu link dich RIENG va viet lai TRONG w:hyperlink (truoc day
    # gop vao run dau -> link rong = mat lien ket). Ky vong cu "1 chuoi gop" da loi thoi; dieu kiem
    # goc (KHONG lap chu goc) giu nguyen + them: link con, chu link da dich nam TRONG link.
    from docx.oxml.ns import qn as _qn

    _hls = list(_od.paragraphs[0]._p.iter(_qn("w:hyperlink")))
    _hl_txt = "".join(t.text or "" for h in _hls for t in h.iter(_qn("w:t")))
    check(
        "hyperlink khong lap chu goc (moi phan goc xuat hien dung 1 lan, deu da dich)",
        # MINORFIX-C A4: cau co link dich CA CAU 1 lan (truoc day 3 manh '[VI] Read the [VI] guidelines [VI] carefully.')
        all(out_text.count(w) == 1 for w in ("Read the", "guidelines", "carefully."))
        and out_text == "[VI] Read the guidelines carefully.",
        repr(out_text),
    )
    check(
        "hyperlink con nguyen (r:id) + chu link = dung cum tuong ung trong cau dich, nam TRONG link",
        len(_hls) == 1 and _hls[0].get(_qn("r:id")) and _hl_txt == "guidelines",
        repr(_hl_txt),
    )
    # bang long trong bang
    doc = Document()
    outer = doc.add_table(rows=1, cols=1)
    cell = outer.cell(0, 0)
    inner = doc.add_table(rows=1, cols=1)
    inner.cell(0, 0).text = "Nested hello world today."
    cell._tc.append(inner._tbl)
    src = os.path.join(d, "n.docx")
    doc.save(src)
    dst = os.path.join(d, "n-vi.docx")
    office.translate_docx(src, dst, FlakyTranslator(), {"src_lang": "en", "dst_lang": "vi"})
    nested_text = Document(dst).tables[0].cell(0, 0).tables[0].cell(0, 0).text
    check("bang long trong bang duoc dich", nested_text.startswith("[VI]"), repr(nested_text))
    # header dung chung 2 section chi dich 1 lan
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Shared header text here."
    doc.add_section().header.is_linked_to_previous = True
    doc.add_paragraph("Body text here.")
    src = os.path.join(d, "s.docx")
    doc.save(src)
    dst = os.path.join(d, "s-vi.docx")
    office.translate_docx(src, dst, FlakyTranslator(), {"src_lang": "en", "dst_lang": "vi"})
    hdr = Document(dst).sections[0].header.paragraphs[0].text
    check("header dung chung chi dich 1 lan", hdr == "[VI] Shared header text here.", repr(hdr))
    # PPTX notes
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(
        Inches(1), Inches(1), Inches(4), Inches(1)
    ).text_frame.text = "Slide title here."
    slide.notes_slide.notes_text_frame.text = "Speaker notes secret text."
    src = os.path.join(d, "p.pptx")
    prs.save(src)
    dst = os.path.join(d, "p-vi.pptx")
    office.translate_pptx(src, dst, FlakyTranslator(), {"src_lang": "en", "dst_lang": "vi"})
    notes = Presentation(dst).slides[0].notes_slide.notes_text_frame.text
    check("PPTX notes duoc dich", notes.startswith("[VI]"), repr(notes))

# ------------------------------------------------------------------ quality
print("== quality: do dai, placeholder lech, dem so, bao sai ==")
long_src = "The patient was admitted with severe heart failure. " * 6
warns = quality.check_paragraph(long_src, "Bệnh nhân ốm.")
check("ban dich rut gon 90% phai canh bao", any("quá ngắn" in w for w in warns), str(warns))
warns = quality.check_paragraph("Hello world test.", "Xin chào __SD1 test.")
check(
    "placeholder lech __SD1 phai bi phat hien", any("giữ chỗ" in w for w in warns), str(warns)
)
warns = quality.check_paragraph("Take 500 mg and 500 mg again.", "Uống 500 mg.")
check("so 500 xuat hien 2 lan ma dich con 1 lan", any("Thiếu số" in w for w in warns), str(warns))
warns = quality.check_paragraph("It was very fast.", "Nó rất rất nhanh.")
check("lap tu tieng Viet hop le khong bao sai", not any("lặp" in w for w in warns), str(warns))
warns = quality.check_paragraph("See the site.", "Xem tại https://example.com/a rồi nhé.")
check(
    "URL khong bao sai thieu khoang trang", not any("khoang trang" in w for w in warns), str(warns)
)
warns = quality.check_paragraph("He lives in the U.S.A.", "Anh ấy sống ở U.S.A rồi.")
check(
    "U.S.A khong bao sai thieu khoang trang",
    not any("khoang trang" in w for w in warns),
    str(warns),
)
warns = quality.check_paragraph("Take 2 tablets.", "Uống hai viên.")
check(
    "so 1 chu so viet bang chu la binh thuong", not any("Thiếu số" in w for w in warns), str(warns)
)
rep = quality.quality_report(
    [{"page_no": 0, "ocr_conf": 95, "orig": "abc", "trans": "abcdef", "warnings": []}]
)
check("do bao phu khong vuot 100%", rep["coverage_pct"] <= 100.0, str(rep["coverage_pct"]))

# ------------------------------------------------------------------ layout
print("== layout: thu tu doc, gach noi, header, tach cau ==")
blocks = [
    {"text": "LEFT 1", "bbox": (40, 100, 280, 120)},
    {"text": "RIGHT 1", "bbox": (310, 100, 555, 120)},
    {"text": "Title of the chapter here", "bbox": (40, 60, 555, 80)},
    {"text": "LEFT 2", "bbox": (40, 130, 280, 150)},
    {"text": "RIGHT 2", "bbox": (310, 130, 555, 150)},
    {"text": "Note 1.", "bbox": (40, 800, 200, 820)},
]
ordered = [
    b["text"]
    for b in layout.sort_reading_order(blocks, [(0, 290), (290, 595)], page_w=595, page_h=1000)
]
check("tieu de toan trang dung dau", ordered[0] == "Title of the chapter here", str(ordered))
check("chu thich cuoi trang dung cuoi", ordered[-1] == "Note 1.", str(ordered))
check("cot trai truoc cot phai", ordered[1:3] == ["LEFT 1", "LEFT 2"], str(ordered))
check("well-known giu gach noi", layout.merge_hyphenated("well-\nknown") == "well-known")
# PMT-10 (1.6.8): duong OCR/scan khong doan chu -> khong co bang chung thi giu gach; trang so (scan=False) dung tu dien
check("treatment noi lai dung", layout.merge_hyphenated("treat-\nment", scan=False) == "treatment")
check("PMT-10 scan khong bang chung giu gach", layout.merge_hyphenated("treat-\nment") == "treat-ment")
check(
    "state-of-the-art giu gach noi",
    layout.merge_hyphenated("state-\nof-the-art") == "state-of-the-art",
)
kept, removed = layout.filter_header_footer(
    [
        {"text": "CHAPTER 2. DIAGNOSIS OF HEART FAILURE", "bbox": (40, 20, 500, 40)},
        {"text": "Page 1 of 300", "bbox": (250, 980, 350, 1000)},
        {"text": "- 12 -", "bbox": (280, 980, 320, 1000)},
    ],
    page_h=1000,
)
check(
    "tieu de chuong viet hoa khong bi xoa", any("CHAPTER 2" in b["text"] for b in kept), str(kept)
)
# fix45 final (S2/S2b): user 2026-11-24 15:37 "header/footer PHAI dich" -> chan
# trang co CHU ("Page 1 of 300") duoc GIU LAI de dich ("Trang 1 / 300"); chi so
# trang THUAN ("- 12 -", "287", "xii") moi bi loc (giu nguyen tren anh goc).
check(
    "'Page 1 of 300' (co chu) duoc giu lai de dich",
    any("Page 1" in b["text"] for b in kept) and not any("Page 1" in b["text"] for b in removed),
    str(removed),
)
check(
    "so trang thuan '- 12 -' van bi loai (khong dich)",
    [b["text"] for b in removed] == ["- 12 -"],
    str(removed),
)
sents = layout.split_sentences("Dr. Smith met Mr. Johnson in the U.S. Army. He was fine.")
check(
    "tach cau khong cat viet tat", len(sents) == 2 and sents[0].startswith("Dr. Smith"), str(sents)
)

# ------------------------------------------------------------------ OCR
print("== ocr: careful, RTL, unrotate, deskew, OSD ==")
merged = merge_engine_results(
    [{"text": "WRONG word here", "bbox": (10, 10, 200, 30), "conf": 92.0, "engine": "tesseract"}],
    [{"text": "Right word here", "bbox": (12, 11, 198, 29), "conf": 98.0, "engine": "easyocr"}],
    min_conf=60,
)
check(
    "careful sua ca block tin cay cao nhung sai",
    merged[0]["text"] == "Right word here",
    str(merged),
)


class _FakeTess:
    class Output:
        DICT = "dict"

    class TesseractError(Exception):
        def __init__(self, status, message):
            super().__init__(status, message)
            self.status = status
            self.message = message

    @staticmethod
    def image_to_data(img, lang, config, output_type):
        return {
            "text": ["السلام", "عليكم", "ورحمة"],
            "conf": ["95", "96", "97"],
            "block_num": [1, 1, 1],
            "par_num": [1, 1, 1],
            "line_num": [1, 1, 1],
            "left": [10, 100, 200],
            "top": [10, 10, 10],
            "width": [80, 80, 80],
            "height": [20, 20, 20],
        }


import app.ocr_engine as oe

_real_pytesseract, _real_tess_run = oe.pytesseract, oe.tess_run
oe.pytesseract = _FakeTess()


def _fake_tess_run(args, img=None, tessdata_dir=None, tesseract_cmd=None, timeout=None):
    """D12: moi lan goi tesseract (luot chinh + tessdata_best) di qua
    oe.tess_run (stdin/stdout) -> gia lap TSV tu _FakeTess.image_to_data."""
    if "tessedit_create_tsv=1" not in args:
        raise _FakeTess.TesseractError(1, "fake: chi gia lap TSV")
    d = _FakeTess.image_to_data(img, "", "", "dict")
    cols = ["level", "page_num", "block_num", "par_num", "line_num", "word_num",
            "left", "top", "width", "height", "conf", "text"]
    rows = ["\t".join(cols)]
    for i in range(len(d["text"])):
        rows.append("\t".join(str(v) for v in (
            5, 1, d["block_num"][i], d["par_num"][i], d["line_num"][i], i + 1,
            d["left"][i], d["top"][i], d["width"][i], d["height"][i], d["conf"][i], d["text"][i])))
    return "\n".join(rows) + "\n"


oe.tess_run = _fake_tess_run
from PIL import Image

fake_img = Image.new("RGB", (400, 100), "white")
rtl_blocks = ocr_tesseract(fake_img, "ara", rtl=True)
check(
    "tu A Rap xep phai sang trai",
    rtl_blocks[0]["text"] == "ورحمة عليكم السلام",
    rtl_blocks[0]["text"],
)
ltr_blocks = ocr_tesseract(fake_img, "ara", rtl=False)
check(
    "tu Latin xep trai sang phai",
    ltr_blocks[0]["text"] == "السلام عليكم ورحمة",
    ltr_blocks[0]["text"],
)
# tra lai tesseract THAT cho cac check sau (OSD/deskew tren trang that)
oe.pytesseract, oe.tess_run = _real_pytesseract, _real_tess_run

# _unrotate_bbox: xoay thuan 4 goc roi xoay nguoc phai ve gan nhu cu
import math

cx, cy, a = 500.0, 700.0, math.radians(3.0)
corners = [(100, 100), (300, 100), (100, 130), (300, 130)]
rot = []
for x, y in corners:
    dx, dy = x - cx, y - cy
    rot.append((cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)))
rb = (
    min(p[0] for p in rot),
    min(p[1] for p in rot),
    max(p[0] for p in rot),
    max(p[1] for p in rot),
)
ub = _unrotate_bbox(rb, 3.0, 1000, 1400)
# bbox cua hinh chu nhat da xoay luon lon hon hinh goc (goc xoay lam
# bbox phinh ra ~10px o 3 do) nen chi doi hoi: bao het hinh goc va
# khong lech qua 12px moi canh.
check(
    "unrotate bbox ve gan dung vi tri cu",
    ub[0] <= 100
    and ub[1] <= 100
    and ub[2] >= 300
    and ub[3] >= 130
    and abs(ub[0] - 100) < 12
    and abs(ub[1] - 100) < 12
    and abs(ub[2] - 300) < 12
    and abs(ub[3] - 130) < 12,
    str(ub),
)

# deskew + OSD tren trang that (can font + tesseract)
try:
    from PIL import ImageDraw, ImageFont

    from app.imageprep import deskew_angle, osd_rotation

    # realfix F (realpc D3): font theo may (DejaVu tren Linux, Arial tren Windows)
    font = ImageFont.truetype(_isolate.find_test_font("sans"), 30)
    pg = Image.new("RGB", (1700, 2200), "white")
    dd = ImageDraw.Draw(pg)
    para = "Heart failure is a common condition in adults. The patient takes amoxicillin 500 mg twice daily."
    _y = 80
    for _i in range(28):
        dd.text((100, _y), para, fill="black", font=font)
        _y += 60
    ang = deskew_angle(pg.convert("L"))
    check("deskew trang thang ~0", abs(ang) < 0.6, str(ang))
    ang3 = deskew_angle(pg.rotate(-3, expand=False, fillcolor="white").convert("L"))
    check("deskew trang lech 3 do tim dung goc", abs(ang3 + 3.0) < 0.6, str(ang3))
    check("OSD trang thang = 0", osd_rotation(pg) == 0, str(osd_rotation(pg)))
    rot90 = osd_rotation(pg.rotate(-90, expand=True))
    check("OSD trang xoay 90 bao dung", rot90 in (90, 270), str(rot90))
except Exception as e:
    print(f"  (bo qua test deskew/OSD: {e})")

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("PASSED ALL")
