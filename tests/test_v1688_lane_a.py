"""1.6.8.8 lane A: undo-xuat lai, doi chieu vang, va chu hinh/xoay/
dai, nen file va, xuat phan da dich + sua, soát mot tay/nhan/chuong/
thieu cau, thanh trang, gop/tach/dao, khong can dich. Fixture tong
hop, cache gia, 0 Google/Lens that. Chay tren PC."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import edit_review as ER  # noqa: E402
from app import user_edits as UE  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical"}
ROOT = _isolate.ROOT


def make_tr(tag):
    path = os.path.join(ROOT, f"tm1688_{tag}.db")
    if os.path.exists(path):
        os.unlink(path)
    tr = Translator(dict(SETTINGS), tm=TranslationMemory(path))
    calls = []
    tr.translate_raw = lambda t, s, d: calls.append(t) or "[google] " + t
    store = UE.EditStore(os.path.join(ROOT, f"edits1688_{tag}.db"))
    tr._edit_store = store
    return tr, store, calls


def put(tr, orig, trans):
    tr.tm.put(orig, trans, "en", "vi", "medical", {}, True, "google")


def make_pdf(path, pages):
    import fitz
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        y = 72
        for text in lines:
            page.insert_text((72, y), text, fontsize=11, fontname="helv")
            y += 28
    doc.save(path)
    doc.close()


P1 = ("Alpha cells produce a signal that travels through the tissue "
      "and activates neighbouring cells in a controlled sequence.")
P1_VI = "Tế bào alpha tạo tín hiệu truyền qua mô (bản máy)."
P2 = ("Beta cells respond to the signal by releasing stored granules "
      "into the surrounding fluid over several minutes.")
P2_VI = "Tế bào beta đáp ứng tín hiệu bằng cách giải phóng hạt dự trữ."
LABEL = "Signal pathway"

# --- A2 undo roi xuat lai: trang hoan tac van dung lai -------------------
tr, store, calls = make_tr("a2")
src = os.path.join(ROOT, "a2_src.pdf")
prev = os.path.join(ROOT, "a2_prev.pdf")
make_pdf(src, [[P1], [P2]])
make_pdf(prev, [["Ban dich trang mot da sua tay."], [P2_VI]])
put(tr, P1, P1_VI)
put(tr, P2, P2_VI)
book = tr.set_book_context(src)
store.replace_segments(book, [
    {"page": 1, "seg_id": "p0001-b000", "role": "body",
     "bbox": [72, 60, 520, 90], "orig": P1, "trans": P1_VI,
     "status": "yellow", "reason_code": "review", "flags": ["review"],
     "meta": {}},
    {"page": 2, "seg_id": "p0002-b000", "role": "body",
     "bbox": [72, 60, 520, 90], "orig": P2, "trans": P2_VI,
     "status": "translated", "reason_code": "", "flags": [], "meta": {}},
])
store.save_edit(book, P1, "Ban dich trang mot da sua tay.",
                scope="occurrence", page=1, seg_id="p0001-b000")
check("A2 trang sua trong reexport", store.reexport_pages(book) == [1])
check("A2 undo duoc", store.undo_last(book, P1))
check("A2 sau undo trang van phai dung lai",
      store.reexport_pages(book) == [1] and store.edited_pages(book) == [],
      str(store.reexport_pages(book)))
dst = os.path.join(ROOT, "a2_out.pdf")
with tr.cache_only():
    rep = UE.rebuild_pdf_edited(src, prev, dst, tr,
                                dict(SETTINGS, src_lang="en", dst_lang="vi",
                                     specialty="medical", glossary={}),
                                store.reexport_pages(book))
import fitz  # noqa: E402
with fitz.open(dst) as d:
    text1 = d[0].get_text()
check("A2 file xuat lai bo ban sua da hoan tac",
      "da sua tay" not in text1, text1[:120])
check("A2 dung lai trang hoan tac, 0 google",
      (rep.get("rebuilt_pages") == [1] or rep.get("patch_mode") == "in_place") and not calls, str(rep))
check("A2 dirty sach sau xuat", store.dirty_pages(book) == [])

# --- A3 doi chieu chu thich vang -----------------------------------------
rows = [{"page": 2, "seg_id": "p0002-b000", "role": "body",
         "bbox": [72, 60, 520, 200], "orig": P1, "trans": P1_VI,
         "status": "translated", "reason_code": "", "flags": [],
         "meta": {}}]
annots = [{"page": 2, "bbox": [72, 60 + i * 20, 300, 78 + i * 20],
           "why": "review", "note": "x", "text": f"dong {i}"}
          for i in range(6)]
merged, stats = UE.reconcile_annotation_rows(rows, annots)
yellow = [r for r in merged if r["status"] in UE.YELLOW_STATUSES]
check("A3 moi chu thich 1 doan vang rieng",
      len(yellow) == 6 and stats["fallback"] == 5, str(stats))
merged2, stats2 = UE.reconcile_annotation_rows(merged, annots)
check("A3 doi chieu lai khong nhan doi",
      len([r for r in merged2 if r["status"] in UE.YELLOW_STATUSES]) == 6,
      str(stats2))

# --- B1 va chu trong hinh / trang xoay / ban sua dai ----------------------
tr, store, calls = make_tr("b1")
src = os.path.join(ROOT, "b1_src.pdf")
prev = os.path.join(ROOT, "b1_prev.pdf")
doc = fitz.open()
page = doc.new_page(width=595, height=842)
page.draw_rect(fitz.Rect(72, 72, 320, 200), color=(0, 0, 1),
               fill=(0.85, 0.9, 1))
page.insert_text((90, 120), LABEL, fontsize=11, fontname="helv")
page2 = doc.new_page(width=595, height=842)
page2.insert_text((72, 100), P2_VI, fontsize=11, fontname="helv")
page2.set_rotation(90)
page3 = doc.new_page(width=595, height=842)
page3.insert_text((72, 100), "Ngan.", fontsize=11, fontname="helv")
doc.save(src)
doc.close()
import shutil  # noqa: E402
shutil.copyfile(src, prev)
book = tr.set_book_context(src)
store.replace_segments(book, [
    {"page": 1, "seg_id": "p0001-pic1-l00", "role": "picture_text",
     "bbox": [88, 108, 220, 124], "orig": LABEL, "trans": LABEL,
     "status": "kept_original", "reason_code": "pic_kept",
     "flags": ["pic_kept"], "meta": {"label": True}},
    {"page": 2, "seg_id": "p0002-b000", "role": "body",
     "bbox": [72, 88, 520, 104], "orig": P2, "trans": P2_VI,
     "status": "yellow", "reason_code": "review", "flags": ["review"],
     "meta": {}},
    {"page": 3, "seg_id": "p0003-b000", "role": "body",
     "bbox": [72, 88, 160, 104], "orig": "Short note.",
     "trans": "Ngan.", "status": "yellow", "reason_code": "review",
     "flags": ["review"], "meta": {}},
])
long_edit = ("Bản sửa dài hơn hẳn bản gốc, giải thích đầy đủ cơ chế "
             "tín hiệu, các bước trung gian và ý nghĩa của từng bước "
             "đối với mô xung quanh trong điều kiện bình thường.")
store.save_edit(book, LABEL, "Đường tín hiệu", scope="occurrence",
                page=1, seg_id="p0001-pic1-l00", role="picture_text",
                bbox=[88, 108, 220, 124])
store.save_edit(book, P2, "Tế bào beta giải phóng hạt dự trữ (đã sửa).",
                scope="occurrence", page=2, seg_id="p0002-b000",
                bbox=[72, 88, 520, 104])
store.save_edit(book, "Short note.", long_edit, scope="occurrence",
                page=3, seg_id="p0003-b000", bbox=[72, 88, 160, 104])
dst = os.path.join(ROOT, "b1_out.pdf")
t0 = time.time()
rep = UE.rebuild_pdf_edited(src, prev, dst, tr,
                            dict(SETTINGS, src_lang="en", dst_lang="vi",
                                 specialty="medical", glossary={}),
                            store.reexport_pages(book))
secs = time.time() - t0
with fitz.open(dst) as d:
    t_pic = d[0].get_text()
    t_rot = d[1].get_text()
    t_long = d[2].get_text()
check("B1 va tai cho chu hinh/xoay/dai",
      rep.get("patch_mode") == "in_place", str(rep))
check("B1 chu trong hinh da sua trong file", "Đường tín hiệu" in t_pic,
      t_pic[:120])
check("B1 trang xoay da sua trong file", "đã sửa" in t_rot, t_rot[:120])
check("B1 ban sua dai vao file", "cơ chế" in t_long, t_long[:160])
check("B1 nhanh + 0 google", secs < 20 and not calls, f"{secs:.1f}s")
growth = os.path.getsize(dst) - os.path.getsize(prev)
check("B3 phinh file va co nen lai dinh ky", growth < 1600000,
      f"growth={growth}")

# --- (5) khong can dich -----------------------------------------------------
tr, store, calls = make_tr("notr")
src = os.path.join(ROOT, "notr_src.pdf")
make_pdf(src, [[LABEL], [LABEL]])
book = tr.set_book_context(src)
store.replace_segments(book, [
    {"page": p, "seg_id": f"p{p:04d}-b000", "role": "body",
     "bbox": [72, 60, 300, 80], "orig": LABEL, "trans": LABEL,
     "status": "kept_original", "reason_code": "kept",
     "flags": ["kept"], "meta": {"label": True}} for p in (1, 2)])
check("NT danh dau duoc", store.mark_no_translate(book, LABEL))
segs = store.list_segments(book)
check("NT ap moi cho, khong vang, dem rieng",
      all(s["status"] == "no_translate" for s in segs)
      and UE.reviewed_stats(segs)["no_translate"] == 2
      and UE.reviewed_stats(segs)["yellow"] == 0)
check("NT expose danh sach cho lane dich",
      tr.no_translate_texts() == [LABEL] and tr.is_no_translate(LABEL))
out = tr.translate_paragraph(LABEL, "en", "vi", {}, "medical")
check("NT giu nguyen, 0 google", out == LABEL and not calls
      and tr.last_no_translate)
check("NT loai khoi danh sach gui Google (_needed_items)",
      tr._needed_items([LABEL], "en", "vi", {}, "medical") == [])
check("NT bo danh dau duoc", store.unmark_no_translate(book, LABEL)
      and not tr.is_no_translate(LABEL))

# --- (4) gop / tach / dao + hoan tac ---------------------------------------
tr, store, calls = make_tr("ops")
src = os.path.join(ROOT, "ops_src.pdf")
make_pdf(src, [[P1, P2]])
book = tr.set_book_context(src)
store.replace_segments(book, [
    {"page": 1, "seg_id": "p0001-b000", "role": "body",
     "bbox": [72, 60, 520, 90], "orig": P1, "trans": P1_VI,
     "status": "yellow", "reason_code": "review", "flags": ["review"],
     "meta": {}},
    {"page": 1, "seg_id": "p0001-b001", "role": "body",
     "bbox": [72, 100, 520, 130], "orig": P2, "trans": P2_VI,
     "status": "yellow", "reason_code": "review", "flags": ["review"],
     "meta": {}},
])
op = store.merge_segments(book, ["1:p0001-b000", "1:p0001-b001"])
segs = store.list_segments(book)
check("OPS gop thanh 1 doan", len(segs) == 1
      and P1_VI in segs[0]["trans"] and P2_VI in segs[0]["trans"])
with tr.segment_context(1, "p0001-b000"):
    _merged_out = tr.translate_paragraph(P1, "en", "vi", {}, "medical")
check("OPS doan gop khong gui google",
      P2_VI in _merged_out and not calls
      and tr._needed_items([P1], "en", "vi", {}, "medical") == [])
check("OPS hoan tac gop", store.undo_segment_op(book, op)
      and len(store.list_segments(book)) == 2)
op = store.split_segment(book, "1:p0001-b000",
                         [("Alpha cells produce a signal.", "Phần một."),
                          ("It activates neighbours.", "Phần hai.")])
segs = store.list_segments(book)
check("OPS tach thanh 2 phan", len(segs) == 3
      and segs[0]["trans"] == "Phần một." and segs[1]["trans"] == "Phần hai.")
store.undo_segment_op(book, op)
op = store.reorder_segments(book, "1:p0001-b000", "1:p0001-b001")
segs = store.list_segments(book)
check("OPS dao thu tu khoi", segs[0]["orig"] == P2 and segs[1]["orig"] == P1)
check("OPS ban dich dao theo khung",
      store.lookup(book, P1, "vi", page=1, seg_id="p0001-b000")
      ["edited_trans"] == P2_VI)
store.undo_segment_op(book, op)
check("OPS hoan tac dao", store.list_segments(book)[0]["orig"] == P1)

# --- R3-2 khoa chuong ---------------------------------------------------------
store.set_chapter_lock(book, "Chuong 1", 1, 10, locked=True)
try:
    store.save_edit(book, P1, "Sua trong chuong khoa.",
                    scope="occurrence", page=1, seg_id="p0001-b000")
    locked_blocked = False
except ValueError:
    locked_blocked = True
check("R3-2 chuong khoa chan sua", locked_blocked)
store.set_chapter_lock(book, "Chuong 1", 1, 10, locked=False)
check("R3-2 mo khoa sua lai duoc",
      bool(store.save_edit(book, P1, "Sua sau mo khoa.",
                           scope="occurrence", page=1,
                           seg_id="p0001-b000")))

# --- R3-3 thieu cau / C2 nhan / R2-5 trang soát truoc / thanh trang ---------
long_orig = ("First sentence explains the pathway in detail here. "
             "Second sentence describes the receptor binding step. "
             "Third sentence covers the downstream signalling events. "
             "Fourth sentence summarises the physiological outcome.")
check("R3-3 nghi thieu cau", ER.missing_sentence(long_orig, "Câu đầu."))
check("R3-3 ban dich du khong gan co",
      not ER.missing_sentence(long_orig, "Câu một giải thích đường "
                              "truyền chi tiết. Câu hai mô tả gắn thụ "
                              "thể. Câu ba nêu tín hiệu hạ nguồn. Câu "
                              "bốn tóm tắt kết quả sinh lý."))
segs = [
    {"page": 1, "seg_key": "1:a", "orig": LABEL, "trans": LABEL,
     "status": "yellow", "is_label": True, "role": "picture_text"},
    {"page": 2, "seg_key": "2:a", "orig": LABEL, "trans": LABEL,
     "status": "yellow", "is_label": True, "role": "picture_text"},
    {"page": 2, "seg_key": "2:b", "orig": P1, "trans": P1,
     "status": "kept_original", "is_label": False, "role": "body",
     "flags": []},
    {"page": 3, "seg_key": "3:a", "orig": P2, "trans": P2_VI,
     "status": "translated", "is_label": False, "role": "body",
     "flags": []},
]
split = ER.yellow_split(segs)
check("C2 tach vang that/nhan", split == {"real": 1, "label": 2,
                                          "total": 3}, str(split))
groups = ER.label_groups(segs)
check("C2 nhom nhan giong nhau", groups and groups[0]["count"] == 2)
rows = ER.review_first_pages(segs, total_pages=4)
check("R2-5 trang soát truoc dung thu tu",
      rows and rows[0]["page"] == 2, str(rows))
status = ER.page_status(segs, total_pages=4, done_pages={1, 2, 3})
check("Thanh trang: vang/dich/chua dich",
      [r["state"] for r in status] == ["yellow", "yellow", "done",
                                       "todo"], str(status))
qrows = ER.quality_rows(segs)
check("C3 dong bao cao gan trang+doan",
      qrows and qrows[0]["page"] == 2 and qrows[0]["seg_key"] == "2:a",
      str(qrows))
chapters = ER.chapters_from_toc([(1, "Chuong A", 1), (1, "Chuong B", 3)], 4)
check("R3-2 chuong tu muc luc",
      chapters == [("Chuong A", 1, 2), ("Chuong B", 3, 4)], str(chapters))

# --- P1 sua phan da dich: xuat phan -> sua -> xuat lai -> dich tiep --------
tr, store, calls = make_tr("p1")
src = os.path.join(ROOT, "p1_src.pdf")
make_pdf(src, [[P1], [P2], [P1]])
put(tr, P1, P1_VI)
put(tr, P2, P2_VI)
book = tr.set_book_context(src)
from app.pdf_translate import translate_pdf_layout  # noqa: E402
from app import page_range as PR  # noqa: E402
partial = os.path.join(ROOT, "p1_partial.pdf")
with tr.cache_only(), tr.reuse_flagged():
    translate_pdf_layout(src, partial, tr,
                         dict(SETTINGS, src_lang="en", dst_lang="vi",
                              specialty="medical", glossary={},
                              overwrite=True, _cache_only=True,
                              page_range=PR.to_spec({0, 1})), None)
UE.catalog_from_pdf(store, book, src, tr,
                    dict(SETTINGS, src_lang="en", dst_lang="vi",
                         specialty="medical", glossary={}),
                    prev_out=partial, pages=[1, 2])
segs = [s for s in store.list_segments(book) if s["page"] in (1, 2)]
target = next(s for s in segs if s["page"] == 1)
store.save_edit(book, target["orig"], "Ban sua tren phan da dich.",
                scope="occurrence", page=1, seg_id=target["seg_id"],
                bbox=target.get("bbox"))
dst = os.path.join(ROOT, "p1_partial2.pdf")
rep = UE.rebuild_pdf_edited(src, partial, dst, tr,
                            dict(SETTINGS, src_lang="en", dst_lang="vi",
                                 specialty="medical", glossary={}),
                            store.reexport_pages(book))
with fitz.open(dst) as d:
    check("P1 xuat lai phan da dich thay ban sua",
          "Ban sua tren phan da dich" in d[0].get_text())
check("P1 0 google khi sua/xuat phan", not calls)
# dich tiep gia lap: doan da sua tra ban sua, khong gui Google
with tr.segment_context(1, target["seg_id"]):
    out = tr.translate_paragraph(target["orig"], "en", "vi", {}, "medical")
check("P1 dich tiep giu ban sua, khong gui google",
      out == "Ban sua tren phan da dich." and not calls
      and tr._needed_items([target["orig"]], "en", "vi", {},
                           "medical") == [], out)


# --- toc do: chong lap + RAM + do pha ---------------------------------------
from app import pipeline_overlap as PO  # noqa: E402
from app import stage_timing as ST  # noqa: E402
check("SPEED RAM thap tat chong lap", PO.worker_budget(1800, 7900) == 0)
check("SPEED may 7.9GB 1-2 luong nen",
      PO.worker_budget(4500, 7900) in (1, 2)
      and PO.worker_budget(7000, 7900) == 2)
_ov = PO.Overlap(workers=1)
_done = []
check("SPEED submit chuan bi trang ke",
      _ov.submit(("f", 2), lambda: _done.append(2)))
check("SPEED trung khoa bo qua",
      not _ov.submit(("f", 2), lambda: _done.append(99)))
check("SPEED wait lay nho dem", _ov.wait(("f", 2), timeout=10)
      and _done == [2] and _ov.snapshot()["avoided"] == 1)
ST.reset()
with ST.stage("build"):
    pass
ST.add("cache_avoided", 0, calls=3)
_snap = ST.snapshot()
check("SPEED do pha dung/cache",
      _snap["calls"]["build"] == 1
      and _snap["calls"]["cache_avoided"] == 3)


# --- tich hop 1.6.8.8: loai tru khong-can-dich + cache dia chu hinh --
from app import job_plan1688 as JP  # noqa: E402
_segs = [{"page": 1, "status": "no_translate"},
         {"page": 1, "status": "no_translate"},
         {"page": 2, "status": "no_translate"},
         {"page": 2, "status": "kept_original"},
         {"page": 3, "status": "translated"}]
check("MERGE trang toan khong-can-dich bi loai tru",
      JP.excluded_pages_from_segments(_segs) == [0])
_plan = JP.plan_today_excluding(5, (), JP.excluded_pages_from_segments(_segs),
                                day_remaining=100000, chars_per_page=1000)
check("MERGE Dich tiep hom nay khong chon trang loai tru",
      0 not in _plan["pages"] and 1 in _plan["pages"])
from app import picture_text as PX  # noqa: E402
_key = ("digtest1688", "en", False, "machine")
_lines = [{"text": "Figure 1", "bbox": [1.0, 2.0, 30.0, 9.0],
           "words": [("Figure", 95.0), ("1", 90.0)], "wd": [],
           "lens": False, "doubt": False, "doubt_words": []}]
PX._disk_put(_key, _lines)
_got = PX._disk_get(_key)
check("B2 cache dia chu hinh doc lai giong het",
      _got is not None and _got[0]["text"] == "Figure 1"
      and [list(w) for w in _got[0]["words"]] ==
      [["Figure", 95.0], ["1", 90.0]]
      and PX.disk_cache_stats()["hits"] >= 1)
check("B2 khoa la thi miss, khong bia dong",
      PX._disk_get(("khong-co-1688", "en", False, "machine")) is None)

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
