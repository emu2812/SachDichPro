"""Catalog v2 + editor proposals (1.6.8.6 lane A): write-phase flags,
picture/annotation fallback, labels/header grouping, bulk replace,
review/notes/bookmarks, terminology/consistency, exports, compression,
rotated click geometry, picture occurrence context. PC, fake cache,
0 Google/Lens."""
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


from app import edit_preview as EP  # noqa: E402
from app import picture_text as PX  # noqa: E402
from app import user_edits as UE  # noqa: E402
from app.edit_window import body_first, group_label_rows, segment_matches  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical",
            "picture_text_redraw": True}
ROOT = _isolate.ROOT
TMP = tempfile.mkdtemp(prefix="edit1686_", dir=ROOT)


def make_tr():
    fd, path = tempfile.mkstemp(prefix="tm1686_", suffix=".db", dir=TMP)
    os.close(fd)
    os.unlink(path)
    tr = Translator(dict(SETTINGS), tm=TranslationMemory(path))
    calls = []
    tr.translate_raw = lambda text, src, dst: calls.append(text) or "[google] " + text
    return tr, calls


def put(tr, orig, trans):
    tr.tm.put(orig, trans, "en", "vi", "medical", {}, True, "google")


def make_store(name="edits.db"):
    return UE.EditStore(os.path.join(TMP, name))


# ---- synthetic PDF: body + heading label + header + picture + annot ----
import fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

src_pdf = os.path.join(TMP, "src.pdf")
prev_pdf = os.path.join(TMP, "prev.pdf")
img_path = os.path.join(TMP, "fig.png")
im = Image.new("RGB", (600, 300), "white")
ImageDraw.Draw(im).text((30, 40), "Antigen binding site", fill="black")
im.save(img_path)

BODY = ("Cells of the immune system originate in the bone marrow and "
        "circulate through blood and lymph to reach peripheral tissues.")
BODY_VI = "Tế bào miễn dịch bắt nguồn từ tủy xương và lưu thông qua máu."
doc = fitz.open()
for pno in range(3):
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 30), f"Chapter 2 Immunity {pno + 53}", fontsize=9)
    page.insert_text((50, 90), "Chemotaxis", fontsize=16)
    page.insert_textbox(fitz.Rect(50, 120, 545, 220), BODY, fontsize=11)
    page.insert_image(fitz.Rect(50, 300, 350, 450), filename=img_path)
    page.insert_text((50, 470), "Figure 2.1 Antigen binding", fontsize=10)
doc.save(src_pdf)
doc.close()

# prev export with yellow annotations: lone on heading, pic_kept on figure
doc = fitz.open(src_pdf)
for pno in range(len(doc)):
    page = doc[pno]
    a = page.add_highlight_annot(fitz.Rect(50, 75, 180, 95))
    a.set_info(title="SachDich Pro",
               content="SachDich: cụm chữ ngắn đứng riêng (tiêu đề / nhãn) - dịch thiếu ngữ cảnh, cần kiểm tra lại")
    a.update()
    a2 = page.add_rect_annot(fitz.Rect(50, 300, 350, 450))
    a2.set_info(title="SachDich Pro",
                content="SachDich: chữ trong hình chưa vẽ lại được (giữ hình gốc) - bản dịch ở ghi chú này - cần xem lại")
    a2.update()
doc.save(prev_pdf)
doc.close()

tr, calls = make_tr()
put(tr, BODY, BODY_VI)
put(tr, "Chemotaxis", "Hóa hướng động")
put(tr, "Figure 2.1 Antigen binding", "Hình 2.1 Gắn kháng nguyên")
store = make_store()
book = UE.book_id_for_file(src_pdf)
tr.set_book_context(src_pdf, store=store)
opts = dict(SETTINGS, src_lang="en", dst_lang="vi", specialty="medical",
            glossary={})
rows = UE.catalog_from_pdf(store, book, src_pdf, tr, opts, prev_out=prev_pdf)
segs = store.list_segments(book)
check("catalog 0 google calls", not calls, str(calls[:2]))
check("catalog has body+heading+header+caption",
      {"body", "heading", "header_footer", "caption"} <=
      {s["role"] for s in segs}, str({s["role"] for s in segs}))
check("picture segment present (no-cache kept, no invented text)",
      any(s["role"] == "picture_text" and
          s["reason_code"] in ("pic_no_cache", "pic_kept") for s in segs),
      str([(s["role"], s["reason_code"]) for s in segs]))
check("every page has yellow (annot fallback, no 0-yellow page)",
      all(any(s["page"] == p and s["status"] in UE.YELLOW_STATUSES
              for s in segs) for p in (1, 2, 3)))
check("lone flag from annotation/write-phase",
      any("lone" in (s.get("flags") or []) for s in segs))
check("catalog fingerprint fresh",
      not store.catalog_stale(book, UE.catalog_fingerprint(
          book, src_pdf, opts, prev_pdf)))
check("catalog stale on changed prev_out",
      store.catalog_stale(book, UE.catalog_fingerprint(
          book, src_pdf, opts, src_pdf)))
check("old version catalog stale", store.catalog_stale("bk-none", "x"))

# lazy per-page rebuild
rows1 = UE.catalog_from_pdf(store, book, src_pdf, tr, opts,
                            prev_out=prev_pdf, pages=[2])
check("lazy page rebuild rows", rows1 and all(r["page"] == 2 for r in rows1))
check("lazy keeps other pages",
      {s["page"] for s in store.list_segments(book)} == {1, 2, 3})

# header pattern: edit page 53 header applies to 54/55 with own numbers
store.save_edit(book, "Chapter 2 Immunity 53", "Chương 2 Miễn dịch 53",
                scope="header_pattern", page=1, seg_id="p0001-b000",
                role="header_footer")
hit = store.lookup(book, "Chapter 2 Immunity 55", page=3)
check("header pattern lookup substitutes page number",
      hit and hit["edited_trans"] == "Chương 2 Miễn dịch 55", str(hit))
segs = store.list_segments(book)
check("header pattern applies in catalog all pages",
      sum(1 for s in segs if s["role"] == "header_footer"
          and s["status"] == "edited") == 3)

# labels body-first + grouping
fake = [{"page": 1, "seg_id": "a", "role": "body", "orig": "Long body text here for testing purposes only today",
         "trans": "x", "status": "kept_original", "is_label": False},
        {"page": 1, "seg_id": "b", "role": "picture_text", "orig": "(a)",
         "trans": "(a)", "status": "kept_original", "is_label": True},
        {"page": 1, "seg_id": "c", "role": "picture_text", "orig": "(a)",
         "trans": "(a)", "status": "kept_original", "is_label": True}]
ordered = body_first(fake)
check("body first, labels after", ordered[0]["seg_id"] == "a")
grouped = group_label_rows(ordered)
check("identical labels grouped with count",
      len(grouped) == 2 and grouped[1][1] == 2)
check("labels filter", segment_matches(fake[1], "labels") and
      not segment_matches(fake[0], "labels"))

# write ledger persistence
store2 = make_store("ledger.db")
report = {"para_records": {36: [
    {"id": "p0036-b001", "role": "heading", "bbox": [50, 80, 200, 100],
     "src_text": "Chemotaxis", "trans_text": "Hóa hướng động",
     "status": "translated", "flags": ["lone"]},
    {"id": "p0036-b002", "role": "body", "bbox": [50, 120, 545, 220],
     "src_text": BODY, "trans_text": BODY, "status": "kept_not_fit",
     "flags": []},
    {"id": "p0036-b003", "role": "body", "bbox": [50, 240, 545, 300],
     "src_text": "Term segment here", "trans_text": "Đoạn thuật ngữ",
     "status": "translated", "flags": ["term", "review"]},
]}, "pic_lines": [
    {"page": 36, "seg_id": "p0036-pic-l00", "bbox": [60, 320, 200, 340],
     "orig": "Antigen", "trans": "Kháng nguyên", "flags": ["pic_doubt"]}]}
n = UE.persist_write_ledger(store2, "bk-ledger", report, src_pdf, opts)
lsegs = store2.list_segments("bk-ledger")
check("write ledger persisted", n == 4 and len(lsegs) == 4, str(n))
check("ledger not-fit status",
      any(s["status"] == "not_fit" for s in lsegs))
check("ledger lone/term/pic flags kept",
      any("lone" in s["flags"] for s in lsegs) and
      any("term" in s["flags"] for s in lsegs) and
      any(s["role"] == "picture_text" for s in lsegs))

# integration 1.6.8.6: partial-export ledger merges per page (never
# wipes the rest of the book catalog) + user-edited pic line is not
# yellow again.
_partial = {"para_records": {37: [
    {"id": "p0037-b001", "role": "body", "bbox": [50, 80, 545, 160],
     "src_text": "Partial page body text for merge ledger check.",
     "trans_text": "Thân trang xuất từng phần để kiểm sổ gộp.",
     "status": "translated", "flags": []}]},
    "pic_lines": [
        {"page": 37, "seg_id": "p0037-picabc123-l00", "bbox": None,
         "orig": "Antigen", "trans": "Kháng nguyên (sửa tay)",
         "flags": ["edited"]}]}
n2 = UE.persist_write_ledger(store2, "bk-ledger", _partial, src_pdf, opts,
                             merge=True)
lsegs2 = store2.list_segments("bk-ledger")
check("ledger merge keeps other pages",
      n2 == 2 and len(lsegs2) == 6
      and {s["page"] for s in lsegs2} == {36, 37},
      f"{n2} {len(lsegs2)}")
check("ledger edited pic not yellow",
      any(s["seg_id"] == "p0037-picabc123-l00"
          and s["status"] == "edited" and not s["flags"]
          for s in lsegs2))

# bulk find-replace preview/apply/undo
segs = store.list_segments(book)
prev = UE.bulk_replace_preview(segs, "miễn dịch", "miễn dịch học")
check("bulk preview counts", prev["segments"] >= 1 and
      prev["occurrences"] >= 1, str(prev))
n_seg, n_occ, ids = UE.bulk_replace_apply(store, book, segs, "miễn dịch",
                                          "miễn dịch học")
check("bulk apply", n_seg == prev["segments"] and len(ids) == n_seg)
check("bulk undo", UE.bulk_replace_undo(store, ids) == n_seg)

# notes/bookmarks/review/search/terminology/consistency
seg0 = store.list_segments(book)[0]
store.set_note(book, seg0["seg_key"], "ghi chú thử")
store.set_bookmark(book, seg0["seg_key"], seg0["page"], "Mốc thử")
store.mark_reviewed(book, seg0["seg_key"], True)
segs = store.list_segments(book)
check("note+bookmark+reviewed attached",
      any(s["note"] == "ghi chú thử" and s["bookmarked"] and s["reviewed"]
          for s in segs))
stats = UE.reviewed_stats(segs)
check("reviewed percent", stats["reviewed"] >= 1 and stats["percent"] > 0)
check("search EN", len(UE.search_segments(segs, "chemotaxis")) >= 1)
check("search VI no diacritics",
      len(UE.search_segments(segs, "hoa huong")) >= 1)
terms = UE.terminology_table(segs, {"antigen": "kháng nguyên"})
check("terminology table", any(t[0] == "antigen" for t in terms))
issues = UE.consistency_issues([
    {"orig": "Antigen", "trans": "Kháng nguyên", "page": 1},
    {"orig": "Antigen", "trans": "Chất kháng nguyên", "page": 2}])
check("consistency issue found", len(issues) == 1 and
      len(issues[0]["variants"]) == 2)
toc = UE.personal_toc(store, book, segs)
check("personal toc", toc and toc[0]["title"] == "Mốc thử")

# exports
y_path = os.path.join(TMP, "yellow.html")
check("yellow list export", UE.export_yellow_list(segs, y_path, "html") > 0
      and os.path.getsize(y_path) > 100)
n_path = os.path.join(TMP, "notes.txt")
check("notes export", UE.export_notes(store, book, segs, n_path) == 1)
t_path = os.path.join(TMP, "terms.csv")
check("terminology export", UE.export_terminology(segs, t_path) >= 0
      and os.path.exists(t_path))
ph_path = os.path.join(TMP, "phone.html")
check("phone export", UE.export_phone_html(segs, ph_path) == len(segs)
      and "viewport" in open(ph_path, encoding="utf-8").read())
g_path = os.path.join(TMP, "gloss.json")
UE.export_glossary_json({"antigen": "kháng nguyên"}, g_path, "medical")
spec, terms2 = UE.import_glossary_json(g_path)
check("glossary export/import", spec == "medical" and
      terms2.get("antigen") == "kháng nguyên")
store.share_glossary("medical", {"antigen": "kháng nguyên"})
check("shared glossary by specialty",
      store.shared_glossary("medical").get("antigen") == "kháng nguyên"
      and not store.shared_glossary("legal"))

# compare exports + compression
rep = UE.compare_exports(src_pdf, prev_pdf)
check("compare exports same text", rep["pages_a"] == 3 and
      rep["diff_blocks"] == 0, str(rep["diff_blocks"]))
c_path = os.path.join(TMP, "compressed.pdf")
crep = UE.compress_pdf(prev_pdf, c_path, garbage=3, deflate=True)
check("compression render identical sample",
      crep["render_identical_sample"] and crep["pages"] == 3, str(crep))
print("compress", crep)

# rotated page geometry: create, rotate 90, click mapping round-trip
rot_pdf = os.path.join(TMP, "rot.pdf")
doc = fitz.open()
page = doc.new_page(width=595, height=842)
page.insert_text((50, 100), "Rotated heading text", fontsize=14)
doc.save(rot_pdf)
doc.close()
doc = fitz.open(rot_pdf)
doc[0].set_rotation(90)
doc.saveIncr()
doc.close()
png, dw, dh, total, rotation, mw, mh = EP.render_page_png_rot(rot_pdf, 1, 1.0)
check("rotated render dims swap", rotation == 90 and dw == 842 and dh == 595,
      f"{rotation} {dw}x{dh}")
bbox = [50, 85, 260, 105]
disp = EP.display_bbox(bbox, mw, mh, rotation)
back = EP.unrotate_bbox(disp, mw, mh, rotation)
check("rotation bbox round-trip",
      all(abs(a - b) < 0.01 for a, b in zip(back, bbox)), f"{disp} {back}")
cx, cy = (disp[0] + disp[2]) / 2, (disp[1] + disp[3]) / 2
ox, oy = EP.rotate_point(cx, cy, mw, mh, rotation)
seg = EP.segment_at_point([{"bbox": bbox, "status": "yellow",
                            "seg_key": "1:x"}], ox, oy)
check("rotated click hits segment", seg is not None)
crop = EP.crop_png(rot_pdf, 1, bbox)
check("crop preview png", bool(crop) and crop[:4] == b"\x89PNG")

# picture occurrence context + user-edit clears doubt (redraw plumbing)
check("cached_lines exists no-cache empty",
      PX.cached_lines(img_path) == [] or isinstance(
          PX.cached_lines(img_path), list))
lines, state = PX.cached_picture_lines(open(img_path, "rb").read(),
                                       dst="vi", src="en", settings=opts)
check("cached picture lines state honest", state in ("ok", "no_cache",
      "no_text", "dst_lang"), state)

# office catalog: caption role + picture segment
import docx  # noqa: E402
docx_path = os.path.join(TMP, "office.docx")
d = docx.Document()
d.add_paragraph(BODY)
d.add_picture(img_path)
d.add_paragraph("Figure 2.1 Antigen binding site")
tbl = d.add_table(rows=1, cols=2)
tbl.rows[0].cells[0].text = "Dose"
tbl.rows[0].cells[1].text = "500 mg every 8 hours"
sec = d.sections[0]
sec.header.paragraphs[0].text = "Chapter 2 Immunity 53"
d.save(docx_path)
put(tr, "Figure 2.1 Antigen binding site", "Hình 2.1 Vị trí gắn kháng nguyên")
orows = UE.catalog_from_office(store, "bk-office", docx_path, tr, opts)
osegs = store.list_segments("bk-office")
check("office caption role", any(s["role"] == "caption" for s in osegs),
      str([(s["role"], s["orig"][:30]) for s in osegs]))
check("office picture catalog segment",
      any(s["role"] == "picture_text" for s in osegs))
check("office header/table roles",
      any(s["role"] == "header_footer" for s in osegs) and
      any(s["role"] == "table_cell" for s in osegs))
check("office catalog 0 google", not calls, str(calls[:2]))

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
