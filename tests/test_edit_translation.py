"""Sua ban dich trong app: lop sua thang TM/gan khop/Google, 0 luot goi,
lich su/hoan tac, danh muc dot cu, dung lai PDF chi trang co sua, Office
cache-only, giao dien trinh sua. Chay tren PC, cache gia, khong mang."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import user_edits as UE  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical"}
ROOT = _isolate.ROOT


def make_tr():
    fd, path = tempfile.mkstemp(prefix="edit_tm_", suffix=".db", dir=ROOT)
    os.close(fd)
    os.unlink(path)
    tr = Translator(dict(SETTINGS), tm=TranslationMemory(path))
    calls = []
    tr.translate_raw = lambda text, src, dst: calls.append(text) or "[google] " + text
    return tr, calls


def put(tr, orig, trans):
    tr.tm.put(orig, trans, "en", "vi", "medical", {}, True, "google")


PARA = ("Cells of the immune system originate in the bone marrow and "
        "circulate through blood and lymph to reach peripheral tissues.")
PARA_VI = "Tế bào miễn dịch có nguồn gốc từ tủy xương (bản máy)."
PARA_EDIT = "Các tế bào của hệ miễn dịch bắt nguồn từ tủy xương và lưu thông qua máu cùng bạch huyết tới các mô ngoại vi."
HEADER = "Cells of the immune system"
HEADER_EDIT = "Các tế bào của hệ miễn dịch"

# --- lop sua thang TM + gan khop + Google, het vang, 0 luot goi ----------
tr, calls = make_tr()
store = UE.EditStore(os.path.join(ROOT, "user_edits_test.db"))
tr._edit_store = store
src_fake = os.path.join(ROOT, "book.pdf")
with open(src_fake, "wb") as f:
    f.write(b"%PDF-fake-content-for-book-id")
book = tr.set_book_context(src_fake)
put(tr, PARA, PARA_VI)
store.save_edit(book, PARA, PARA_EDIT, scope="identical",
                prev_trans=PARA_VI, page=15, seg_id="p0015-b001")
out = tr.translate_paragraph(PARA, "en", "vi", {}, "medical")
check("ban sua thang TM, nguyen van", out == PARA_EDIT, repr(out))
check("luu sua het vang (khong can soat)", not tr.last_needs_review)
check("0 Google khi co ban sua", calls == [])
check("doan da sua khong vao danh sach gui Google",
      tr.needed_segments([PARA], "en", "vi", {}, "medical") == [])
with tr.cache_only():
    out2 = tr.translate_paragraph(PARA, "en", "vi", {}, "medical")
check("xuat cache-only van ra ban sua", out2 == PARA_EDIT and calls == [])
# gan khop lech 1 ky tu cung bi ban sua thang (khong vang gan khop)
out3 = tr.translate_paragraph(PARA[:-1], "en", "vi", {}, "medical")
check("ban sua thang ca gan khop lech phan doan",
      out3 == PARA_EDIT and tr.near_cache_count == 0, repr(out3))

# --- giu nguyen goc: dien tay ---------------------------------------------
KEPT = "Untranslated segment about complement activation pathways in serum."
store.save_edit(book, KEPT, "Đoạn về hoạt hóa bổ thể trong huyết thanh.",
                scope="identical", prev_trans=KEPT, reason_code="kept")
check("dien tay doan giu goc",
      tr.translate_paragraph(KEPT, "en", "vi", {}, "medical")
      == "Đoạn về hoạt hóa bổ thể trong huyết thanh." and calls == [])

# --- sua mot cho khong ro sang cho giong het; ap giong het dem dung -------
store.save_edit(book, HEADER, "Đầu trang đã sửa riêng", scope="occurrence",
                page=3, seg_id="p0003-b000")
with tr.segment_context(page=3, seg_id="p0003-b000"):
    o_here = tr.translate_paragraph(HEADER, "en", "vi", {}, "medical")
with tr.segment_context(page=4, seg_id="p0004-b000"):
    o_other = tr.translate_paragraph(HEADER, "en", "vi", {}, "medical")
check("sua mot cho dung cho do", o_here == "Đầu trang đã sửa riêng")
check("sua mot cho khong ro trang khac", o_other != "Đầu trang đã sửa riêng",
      repr(o_other))
store.save_edit(book, HEADER, HEADER_EDIT, scope="identical")
with tr.segment_context(page=4, seg_id="p0004-b000"):
    o_all = tr.translate_paragraph(HEADER, "en", "vi", {}, "medical")
check("ap moi cho giong het", o_all == HEADER_EDIT)

# --- lich su / hoan tac / khoi phuc / sao luu ------------------------------
hist = store.history(book, PARA)
check("lich su giu ban sua", len(hist) >= 1
      and hist[0]["edited_trans"] == PARA_EDIT)
store.save_edit(book, PARA, "Bản sửa lần hai.", scope="identical")
check("sua lan hai thang lan mot",
      tr.translate_paragraph(PARA, "en", "vi", {}, "medical")
      == "Bản sửa lần hai.")
check("hoan tac ve ban truoc (TM)", store.undo_last(book, PARA)
      and tr.translate_paragraph(PARA, "en", "vi", {}, "medical") == PARA_VI)
h2 = [h for h in store.history(book, PARA)
      if h["edited_trans"] == PARA_EDIT and h["action"] == "save"][0]
store.restore_history(h2["id"])
check("khoi phuc tu lich su",
      tr.translate_paragraph(PARA, "en", "vi", {}, "medical") == PARA_EDIT)
bak = store.backup_rotate()
check("sao luu xoay vong co file", bak and os.path.exists(bak))
jpath = os.path.join(ROOT, "edits.json")
store.export_json(book, jpath)
store2 = UE.EditStore(os.path.join(ROOT, "user_edits_test2.db"))
n_imp = store2.import_json(jpath, book)
check("xuat/nap JSON lich su", n_imp >= 2
      and store2.lookup(book, PARA)["edited_trans"] == PARA_EDIT)

# --- lech so chi nhac, khong chan luu ---------------------------------------
note = UE.number_mismatch("Give 500 mg every 8 h", "Cho 250 mg mỗi 8 giờ")
check("lech lieu co nhac thong tin", "500" in note and "250" in note)
eid = store.save_edit(book, "Give 500 mg every 8 h", "Cho 250 mg mỗi 8 giờ",
                      scope="identical")
check("lech lieu van luu duoc", bool(eid)
      and store.lookup(book, "Give 500 mg every 8 h")["edited_trans"]
      .startswith("Cho 250"))

# --- danh muc + chua gan duoc ------------------------------------------------
rows = [
    {"page": 15, "seg_id": "p0015-b001", "role": "body", "orig": PARA,
     "trans": PARA_VI, "status": "yellow", "reason_code": "review"},
    {"page": 15, "seg_id": "p0015-b002", "role": "caption",
     "orig": "Figure 2.1 Bone marrow niches", "trans": "Hình 2.1 Ổ tủy xương",
     "status": "translated", "reason_code": ""},
    {"page": 16, "seg_id": "p0016-b000", "role": "picture_text",
     "orig": "NK cell", "trans": "Tế bào NK", "status": "yellow",
     "reason_code": "ocr_failed"},
]
store.replace_segments(book, rows)
segs = store.list_segments(book)
check("danh muc: doan da sua het vang + trang thai edited",
      segs[0]["status"] == "edited" and segs[0]["trans"] == PARA_EDIT)
check("trang co sua dung", 15 in store.edited_pages(book))
store.save_edit(book, "Segment that vanished after resegmentation entirely.",
                "Đoạn đã biến mất.", scope="identical")
un = store.unattached_edits(book)
check("sua chua gan duoc liet ke, khong mat",
      any("vanished" in e["orig_text"] for e in un))

# --- dung lai PDF: chi trang co sua, trang khac chep nguyen ------------------
import fitz  # noqa: E402

pdf_src = os.path.join(ROOT, "mini_book.pdf")
doc = fitz.open()
page_texts = [
    "Introduction to immunity and host defence mechanisms in humans.",
    PARA,
    "Conclusion about immune memory and long term protection after infection.",
]
for t in page_texts:
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300), t, fontsize=12)
doc.save(pdf_src)
doc.close()

tr2, calls2 = make_tr()
store3 = UE.EditStore(os.path.join(ROOT, "user_edits_pdf.db"))
tr2._edit_store = store3
book2 = tr2.set_book_context(pdf_src)
vi_map = {page_texts[0]: "Giới thiệu về miễn dịch và cơ chế bảo vệ vật chủ ở người.",
          PARA: PARA_VI,
          page_texts[2]: "Kết luận về trí nhớ miễn dịch và bảo vệ lâu dài sau nhiễm trùng."}
for o, v in vi_map.items():
    put(tr2, o, v)
opts = {"src_lang": "en", "dst_lang": "vi", "specialty": "medical",
        "glossary": {}, "overwrite": True}
# danh muc dot cu tu file goc + TM, cache-only
cat = UE.catalog_from_pdf(store3, book2, pdf_src, tr2, opts)
check("dung danh muc dot cu tu PDF (0 Google)",
      len(cat) >= 3 and calls2 == [], f"rows={len(cat)} calls={calls2}")
prev_out = os.path.join(ROOT, "mini_book-vi.pdf")
from app.pdf_translate import translate_pdf_layout  # noqa: E402
with tr2.cache_only():
    translate_pdf_layout(pdf_src, prev_out, tr2, dict(opts))
check("xuat truoc cache-only 0 Google", calls2 == [] and os.path.exists(prev_out))
store3.save_edit(book2, PARA, PARA_EDIT, scope="identical",
                 prev_trans=PARA_VI, page=2, seg_id="p0002-b000")
dst = UE.unique_da_sua_path(prev_out)
rep = UE.rebuild_pdf_edited(pdf_src, prev_out, dst, tr2, opts,
                            store3.edited_pages(book2))
check("xuat lai -da-sua khong ghi de", dst.endswith("-da-sua.pdf")
      and os.path.exists(prev_out) and os.path.exists(dst))
check("dung lai chi trang co sua", rep.get("rebuild_mode") == "edited_pages_only"
      and rep.get("edited_pages") == [2], str(rep.get("edited_pages")))
check("dung lai 0 Google", calls2 == [], str(calls2))
with fitz.open(prev_out) as a, fitz.open(dst) as b:
    t_prev = [a[i].get_text() for i in range(len(a))]
    t_new = [b[i].get_text() for i in range(len(b))]
check("trang khong sua giong het ban truoc",
      t_prev[0] == t_new[0] and t_prev[2] == t_new[2])
check("trang sua ra dung ban sua tay",
      "bắt nguồn từ tủy xương" in t_new[1].replace("\n", " "),
      t_new[1][:200])

# --- Office cache-only: o bang + dau trang + chu thich -----------------------
import docx  # noqa: E402

docx_src = os.path.join(ROOT, "mini.docx")
d = docx.Document()
d.add_paragraph("Figure 2.1 Bone marrow niches and stem cell maintenance.")
tbl = d.add_table(rows=1, cols=2)
tbl.cell(0, 0).text = "Dose"
tbl.cell(0, 1).text = "500 mg every 8 h"
d.sections[0].header.paragraphs[0].text = HEADER
d.save(docx_src)

tr3, calls3 = make_tr()
store4 = UE.EditStore(os.path.join(ROOT, "user_edits_office.db"))
tr3._edit_store = store4
book3 = tr3.set_book_context(docx_src)
put(tr3, "Figure 2.1 Bone marrow niches and stem cell maintenance.",
    "Hình 2.1 Ổ tủy xương (bản máy).")
put(tr3, "500 mg every 8 h", "500 mg mỗi 8 giờ")
put(tr3, HEADER, "Tế bào miễn dịch (bản máy)")
cat3 = UE.catalog_from_office(store4, book3, docx_src, tr3, opts)
roles = {r["role"] for r in cat3}
check("danh muc Office co o bang + dau trang",
      "table_cell" in roles and "header_footer" in roles, str(roles))
store4.save_edit(book3, "Figure 2.1 Bone marrow niches and stem cell maintenance.",
                 "Hình 2.1 Các ổ trong tủy xương và sự duy trì tế bào gốc.",
                 scope="identical")
store4.save_edit(book3, "500 mg every 8 h", "500 mg mỗi 8 giờ, uống sau ăn",
                 scope="identical")
store4.save_edit(book3, HEADER, HEADER_EDIT, scope="identical")
docx_dst = os.path.join(ROOT, "mini-da-sua.docx")
from app.office import translate_office  # noqa: E402
with tr3.cache_only(), tr3.reuse_flagged():
    translate_office(docx_src, docx_dst, tr3, dict(opts))
check("Office xuat lai 0 Google", calls3 == [], str(calls3))
d2 = docx.Document(docx_dst)
all_text = "\n".join(p.text for p in d2.paragraphs)
cell_text = d2.tables[0].cell(0, 1).text
head_text = d2.sections[0].header.paragraphs[0].text
check("chu thich hinh ra ban sua", "Các ổ trong tủy xương" in all_text, all_text)
check("o bang ra ban sua", "uống sau ăn" in cell_text, cell_text)
check("dau trang ra ban sua", head_text == HEADER_EDIT, head_text)


# --- gate 17/12: sua ca khoi, pha ghi tach don vi con -----------------------
tr4, calls4 = make_tr()
store5 = UE.EditStore(os.path.join(ROOT, "user_edits_gate.db"))
tr4._edit_store = store5
book4 = tr4.set_book_context(src_fake)
BLOCK = ("Antibody production according to Ehrlich In 1894, well in advance "
         "of his time as usual, the remarkable Paul Ehrlich proposed the "
         "side-chain theory of antibody production in the body.")
BODY = BLOCK.split("Ehrlich ", 1)[1]
store5.save_edit(book4, BLOCK, "Bản sửa tay cả khối kiểm nghiệm.",
                 scope="occurrence", page=82, seg_id="p0082-b002")
with tr4.segment_context(page=82, seg_id="p0082-b003"):
    o_head = tr4.translate_paragraph(
        "Antibody production according to Ehrlich", "en", "vi", {}, "medical")
with tr4.segment_context(page=82, seg_id="p0082-b004"):
    o_body = tr4.translate_paragraph(BODY, "en", "vi", {}, "medical")
check("sua ca khoi: don vi chinh nhan ban sua",
      o_body == "Bản sửa tay cả khối kiểm nghiệm.", repr(o_body))
check("sua ca khoi: don vi phu khong lap ban sua", o_head == "", repr(o_head))
check("sua ca khoi 0 Google", calls4 == [], str(calls4))
# nhan giu nguyen co chu dich khong phai cho vang; co ky hieu hien danh muc
_t, _st, _r = UE._cache_only_trans(tr4, "(a)", "en", "vi", {}, "medical")
check("nhan (a) giu nguyen khong vang ma", _st == "translated", _st)
_t, _st, _r = UE._cache_only_trans(tr4, "0 min 80 min", "en", "vi", {}, "medical")
check("co so/ky hieu hien trong danh muc",
      _st in ("yellow", "number_mismatch"), f"{_st} {_r}")

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
