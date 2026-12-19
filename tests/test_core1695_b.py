"""1.6.9.5 Lane B: bảng nối trang / chú thích nối trang-cột / hộp
kiến thức. Dữ liệu tổng hợp, 0 mạng, 0 GUI, 0 Google/Lens.
Known-good phải 0 lỗi (đếm báo sai), lỗi gieo sẵn phải bắt đúng
loại (đếm bắt được/tổng); in tốc độ trên danh mục lớn để cổng PC đo.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import core1695_b as C  # noqa: E402


def seg(page, sid, orig, trans, **kw):
    d = {"page": page, "seg_id": sid, "seg_key": f"{page}:{sid}",
         "orig": orig, "trans": trans, "status": "translated",
         "role": "body", "edited": False, "reviewed": False}
    d.update(kw)
    return d


def kinds(issues):
    return [i["kind"] for i in issues]


HDR = [("Drug", "Thuốc"), ("Dose", "Liều"), ("Note", "Ghi chú")]


def tbl(page, tid, rows, caption="", header=HDR, widths=(100, 80, 120),
        **kw):
    d = {"table_id": tid, "page": page, "ncols": 3,
         "widths": list(widths), "caption": caption,
         "header": [{"orig": o, "trans": t} for o, t in header]
         if header else None,
         "rows": [[{"orig": o, "trans": t} for o, t in row]
                  for row in rows]}
    d.update(kw)
    return d


R1 = [("1", "1"), ("Amoxicillin", "Amoxicillin"), ("Oral", "Uống")]
R2 = [("2", "2"), ("Cefuroxime", "Cefuroxime"), ("Oral", "Uống")]
R3 = [("3", "3"), ("Metronidazole", "Metronidazole"), ("IV", "IV")]
R4 = [("4", "4"), ("Vancomycin", "Vancomycin"), ("IV", "IV")]

# ------------------------------------------------ known-good: 0 lỗi
good_cases = []

# Bảng nối trang đúng: caption continued, tiêu đề lặp nhất quán,
# hàng nối tiếp 1-2 -> 3-4, không trùng/mất.
good_cases.append(("bảng nối trang đúng (continued)", [], {
    "tables": [tbl(10, "t10", [R1, R2], "Table 5.1 Antibiotics"),
               tbl(11, "t11", [R3, R4],
                   "Table 5.1 (continued)")]}))
# Bảng nối 3 trang, cùng số bảng.
good_cases.append(("bảng nối 3 trang cùng số", [], {
    "tables": [tbl(10, "a", [R1], "Table 5.2 Drugs"),
               tbl(11, "b", [R2], "Table 5.2"),
               tbl(12, "c", [R3], "Table 5.2 (continued)")]}))
# Hai bảng riêng giống cột/tiêu đề, khác số bảng: KHÔNG nối, 0 lỗi.
good_cases.append(("hai bảng riêng giống nhau không nối oan", [], {
    "tables": [tbl(10, "a", [R1, R2], "Table 5.1 Antibiotics"),
               tbl(11, "b", [R1, R2], "Table 5.2 Antivirals")]}))
# Bảng đơn trang bình thường.
good_cases.append(("bảng một trang", [], {
    "tables": [tbl(7, "a", [R1, R2], "Table 2.1 Drugs")]}))
# Hàng ngắn giống nhau ở ranh giới (Yes/Yes) không báo trùng.
good_cases.append(("hàng ngắn Yes/Yes không báo trùng", [], {
    "tables": [tbl(10, "a", [[("Yes", "Có"), ("Yes", "Có"),
                              ("No", "Không")]], "Table 5.1"),
               tbl(11, "b", [[("Yes", "Có"), ("Yes", "Có"),
                              ("No", "Không")]],
                   "Table 5.1 (continued)")]}))

# Chú thích: dấu thân bài khớp, chú thích nối sang trang sau
# (phần sau chữ thường, phần trước chưa kết câu).
good_cases.append(("chú thích nối trang đúng", [
    seg(20, "b1", "Dose was adjusted¹ in renal failure.",
        "Liều được chỉnh¹ khi suy thận."),
    seg(20, "f1", "1. Adjusted according to creatinine clearance",
        "1. Chỉnh theo độ thanh thải creatinin", role="footnote"),
    seg(21, "f1b", "and body weight.", "và cân nặng.",
        role="footnote"),
], None))
# Chú thích đánh số lại mỗi trang: cùng dấu 1 ở hai trang, mỗi
# trang có dấu thân bài riêng -> không mồ côi, không trùng.
good_cases.append(("chú thích đánh số lại mỗi trang", [
    seg(20, "b1", "First point¹ here.", "Điểm thứ nhất¹ ở đây."),
    seg(20, "f1", "1. First note.", "1. Ghi chú một.",
        role="footnote"),
    seg(21, "b1", "Second point¹ here.", "Điểm thứ hai¹ ở đây."),
    seg(21, "f1", "1. Second note.", "1. Ghi chú hai.",
        role="footnote"),
], None))
# Dấu * và trích dẫn [1] không bị coi là chú thích mồ côi.
good_cases.append(("dấu * khớp, [1] trích dẫn bỏ qua", [
    seg(22, "b1", "Significant* at p < 0.05 [1].",
        "Có ý nghĩa* với p < 0,05 [1]."),
    seg(22, "f1", "* Statistically significant.",
        "* Có ý nghĩa thống kê.", role="footnote"),
], None))
# Endnote cuối chương đối chiếu cả cuốn.
good_cases.append(("endnote đối chiếu cả cuốn", [
    seg(30, "b1", "A claim¹ in text.", "Một khẳng định¹ trong bài."),
    seg(45, "e1", "1. Endnote text here.", "1. Chú thích cuối chương.",
        role="endnote"),
], None))
# Chú thích nối cột cùng trang (cột 0 -> cột 1), gạch nối từ.
good_cases.append(("chú thích nối cột + gạch nối", [
    seg(23, "b1", "Treatment² continued.", "Điều trị² tiếp tục."),
    seg(23, "f2", "2. Given intra-", "2. Cho đường tĩnh-",
        role="footnote", column=0, order=90),
    seg(23, "f2b", "venously over one hour.",
        "mạch trong một giờ.", role="footnote", column=1, order=5),
], None))

# Hộp kiến thức đúng: tiêu đề trước, thân hộp dịch tại chỗ.
good_cases.append(("hộp kiến thức đúng thứ tự, đã dịch", [
    seg(40, "h", "Key points", "Điểm chính", role="heading",
        bbox=[50, 100, 300, 120], order=1),
    seg(40, "x", "Wash hands before examination.",
        "Rửa tay trước khi khám.", bbox=[50, 130, 300, 160],
        order=2),
    seg(40, "y", "Use gloves when indicated.",
        "Dùng găng tay khi có chỉ định.", bbox=[50, 170, 300, 200],
        order=3),
], {"boxes": [{"box_id": "kb1", "page": 40, "kind": "box",
               "border": True, "background": "#eef",
               "heading": "Key points",
               "bbox": [40, 90, 320, 220]}]}))
# Đoạn mang box_id, không có vùng catalog.
good_cases.append(("hộp qua box_id trên đoạn", [
    seg(41, "h", "Warning", "Cảnh báo", role="box_heading",
        box_id="kb2", order=1),
    seg(41, "x", "Do not exceed the dose.",
        "Không vượt quá liều.", box_id="kb2", order=2),
], None))
# Chữ hộp đã vàng sẵn / user đã sửa: không báo trùng.
good_cases.append(("hộp đã vàng/sửa tay không báo trùng", [
    seg(42, "x", "Untranslated box text here.",
        "Untranslated box text here.", box_id="kb3",
        status="kept_original"),
    seg(42, "y", "Another box sentence here.",
        "Another box sentence here.", box_id="kb3", edited=True),
], None))

false_positives = 0
for name, segs, catalog in good_cases:
    issues = C.collect_issues(segs, catalog)
    false_positives += len(issues)
    check(f"known-good 0 lỗi: {name}", not issues,
          str([(i["kind"], i["reason_vi"]) for i in issues]))

# Nối logic đúng: tiêu đề lặp bị loại, hàng ghép đủ, ngữ cảnh có đủ.
groups = C.detect_table_continuations(None, good_cases[0][2])
check("bảng nối: 1 nhóm 2 trang, 4 hàng, tiêu đề không lặp trong hàng",
      len(groups) == 1 and groups[0]["pages"] == [10, 11]
      and len(groups[0]["rows"]) == 4
      and "Amoxicillin" in groups[0]["context_orig"]
      and "Vancomycin" in groups[0]["context_orig"]
      and groups[0]["context_orig"].count("Drug") == 1,
      str(groups))
groups2 = C.detect_table_continuations(None, good_cases[2][2])
check("hai bảng riêng: 2 nhóm, không nối",
      len(groups2) == 2
      and all(not g["continued"] for g in groups2))
joined = C.join_footnotes(good_cases[5][1])
check("chú thích nối: 1 chú thích 2 trang, chữ ghép đủ",
      len(joined["footnotes"]) == 1
      and joined["footnotes"][0]["pages"] == [20, 21]
      and "body weight" in joined["footnotes"][0]["orig"]
      and "cân nặng" in joined["footnotes"][0]["trans"],
      str(joined))
boxres = C.classify_box_segments(good_cases[10][1], good_cases[10][2])
check("hộp: phân loại body, thứ tự tiêu đề trước thân",
      boxres["boxes"][0]["classification"] == "body"
      and boxres["boxes"][0]["order_ok"]
      and boxres["boxes"][0]["seg_keys"] == ["40:h", "40:x", "40:y"],
      str(boxres))

# ------------------------------------------- lỗi gieo sẵn: phải bắt
bad_cases = [
    ("tiêu đề lặp lệch gốc",
     [], {"tables": [
         tbl(10, "a", [R1], "Table 5.1"),
         tbl(11, "b", [R2], "Table 5.1 (continued)",
             header=[("Drug", "Thuốc"), ("Dosage", "Liều"),
                     ("Note", "Ghi chú")])]},
     "table_header_mismatch"),
    ("tiêu đề lặp dịch không nhất quán",
     [], {"tables": [
         tbl(10, "a", [R1], "Table 5.1"),
         tbl(11, "b", [R2], "Table 5.1 (continued)",
             header=[("Drug", "Thuốc"), ("Dose", "Liều dùng"),
                     ("Note", "Ghi chú")])]},
     "table_header_trans_inconsistent"),
    ("tiêu đề bảng chưa dịch",
     [], {"tables": [
         tbl(10, "a", [R1], "Table 5.1",
             header=[("Drug", "Drug"), ("Dose", "Liều"),
                     ("Note", "Ghi chú")])]},
     "table_header_untranslated"),
    ("hàng trùng ở ranh giới trang",
     [], {"tables": [
         tbl(10, "a", [R1, R2], "Table 5.1"),
         tbl(11, "b", [R2, R3], "Table 5.1 (continued)")]},
     "table_row_duplicated"),
    ("mất hàng ở ranh giới (số nhảy 2 -> 4)",
     [], {"tables": [
         tbl(10, "a", [R1, R2], "Table 5.1"),
         tbl(11, "b", [R4], "Table 5.1 (continued)")]},
     "table_row_lost"),
    ("hàng thiếu ô",
     [], {"tables": [
         tbl(10, "a", [R1, [("2", "2"), ("Cefuroxime", "Cefuroxime")]],
             "Table 5.1")]},
     "table_row_cells"),
    ("bảng continued không có phần trước",
     [], {"tables": [tbl(11, "b", [R3], "Table 5.1 (continued)")]},
     "table_continuation_orphan"),
    ("dấu thân bài mồ côi",
     [seg(20, "b1", "Dose adjusted¹ here.", "Liều được chỉnh¹ ở đây.")],
     None, "footnote_marker_orphan"),
    ("chú thích mồ côi",
     [seg(20, "f1", "1. A note without a marker.",
          "1. Chú thích không dấu thân bài.", role="footnote")],
     None, "footnote_orphan"),
    ("phần chú thích nối không gắn được",
     [seg(20, "b1", "Text without notes.", "Bài không chú thích."),
      seg(25, "fx", "orphan continuation fragment.",
          "mảnh nối mồ côi.", role="footnote")],
     None, "footnote_continuation_orphan"),
    ("chú thích chưa dịch",
     [seg(20, "b1", "Point¹ here.", "Điểm¹ ở đây."),
      seg(20, "f1", "1. This note is not translated.",
          "1. This note is not translated.", role="footnote")],
     None, "footnote_untranslated"),
    ("chữ hộp bị phân loại trang trí",
     [seg(40, "x", "Important warning inside the box.",
          "Cảnh báo quan trọng trong hộp.", box_id="kb",
          role="decoration")],
     None, "box_text_dropped"),
    ("chữ hộp bị phân loại đầu/chân trang",
     [seg(40, "x", "Sidebar text that matters here.",
          "Chữ thanh bên quan trọng ở đây.", bbox=[50, 130, 300, 160])],
     {"boxes": [{"box_id": "kb", "page": 40, "kind": "sidebar",
                 "border": True, "bbox": [40, 90, 320, 220]}]},
     None),  # đoạn role body trong hộp: không lỗi ở ca này
    ("tiêu đề hộp không có đoạn",
     [seg(40, "x", "Box body sentence here.",
          "Câu thân hộp ở đây.", bbox=[50, 130, 300, 160])],
     {"boxes": [{"box_id": "kb", "page": 40, "kind": "box",
                 "background": "#eef", "heading": "Key points",
                 "bbox": [40, 90, 320, 220]}]},
     "box_text_missed"),
    ("chữ hộp trong catalog không có đoạn",
     [],
     {"boxes": [{"box_id": "kb", "page": 40, "kind": "box",
                 "border": True, "bbox": [40, 90, 320, 220],
                 "text": "Wash hands before every examination."}]},
     "box_text_missed"),
    ("chữ hộp chưa dịch",
     [seg(40, "x", "Wash hands before examination.",
          "Wash hands before examination.", box_id="kb")],
     None, "box_text_untranslated"),
    ("tiêu đề hộp nằm sau thân hộp",
     [seg(40, "x", "Box body comes first here.",
          "Thân hộp đứng trước ở đây.", box_id="kb", order=1),
      seg(40, "h", "Key points", "Điểm chính", box_id="kb",
          role="box_heading", order=2)],
     None, "box_order"),
]
# Ca đầu/chân trang gieo thật (role header_footer trong hộp):
bad_cases[12] = (
    "chữ hộp bị phân loại đầu/chân trang",
    [seg(40, "x", "Sidebar text that matters here.",
         "Chữ thanh bên quan trọng ở đây.", role="header_footer",
         bbox=[50, 130, 300, 160])],
    {"boxes": [{"box_id": "kb", "page": 40, "kind": "sidebar",
                "border": True, "bbox": [40, 90, 320, 220]}]},
    "box_text_dropped")

caught = 0
for name, segs, catalog, want in bad_cases:
    issues = C.collect_issues(segs, catalog)
    ok = want in kinds(issues)
    caught += ok
    check(f"gieo lỗi bắt được: {name} -> {want}", ok,
          str(kinds(issues)))
    check(f"  cờ vàng có trang + lý do tiếng Việt: {name}",
          all(i["yellow"] and i["page"] and i["reason_vi"]
              for i in issues))

# Bảng dựng từ segment ô bảng + caption segment.
cell_segs = []
for page, rows, cap in ((10, [R1, R2], "Table 5.1 Antibiotics"),
                        (11, [R2, R3], "Table 5.1 (continued)")):
    cell_segs.append(seg(page, "cap", cap, cap, role="caption",
                         table_id=f"t{page}"))
    for c, (o, t) in enumerate(HDR):
        cell_segs.append(seg(page, f"h{c}", o, t, role="table_cell",
                             table_id=f"t{page}", row=0, col=c,
                             is_header=True))
    for r, row in enumerate(rows):
        for c, (o, t) in enumerate(row):
            cell_segs.append(seg(page, f"r{r}c{c}", o, t,
                                 role="table_cell",
                                 table_id=f"t{page}", row=r + 1, col=c))
seg_groups = C.detect_table_continuations(cell_segs)
check("bảng từ segment ô: nối 2 trang + bắt hàng trùng ranh giới",
      len(seg_groups) == 1 and seg_groups[0]["continued"]
      and "table_row_duplicated" in kinds(seg_groups[0]["issues"]),
      str([(g["pages"], kinds(g["issues"])) for g in seg_groups]))

print(f"\nBắt lỗi gieo: {caught}/{len(bad_cases)} · "
      f"báo sai trên known-good: {false_positives}/"
      f"{len(good_cases)} ca")

# ------------------------------------------------------------- tốc độ
big_segs, big_tables, big_boxes = [], [], []
for p in range(1, 301):
    big_segs.append(seg(p, "b", f"Body text on page {p}¹ here.",
                        f"Thân bài trang {p}¹ ở đây."))
    big_segs.append(seg(p, "f", "1. A footnote for this page.",
                        "1. Chú thích cho trang này.",
                        role="footnote"))
    big_segs.append(seg(p, "h", "Key points", "Điểm chính",
                        role="box_heading", box_id=f"kb{p}", order=1))
    big_segs.append(seg(p, "x", "Box body sentence for the page.",
                        "Câu thân hộp của trang.",
                        box_id=f"kb{p}", order=2))
    big_tables.append(tbl(p, f"t{p}", [R1, R2], f"Table {p}.1 Drugs"))
    big_boxes.append({"box_id": f"kb{p}", "page": p, "kind": "box",
                      "border": True, "heading": "Key points",
                      "bbox": [40, 90, 320, 220]})
start = time.perf_counter()
big_issues = C.collect_issues(big_segs, {"tables": big_tables,
                                         "boxes": big_boxes})
elapsed_ms = (time.perf_counter() - start) * 1000
print(f"Tốc độ: {len(big_segs)} đoạn + {len(big_tables)} bảng + "
      f"{len(big_boxes)} hộp trong {elapsed_ms:.1f} ms · "
      f"{len(big_issues)} lỗi (mong 0)")
check("danh mục lớn 300 trang: 0 lỗi, dưới 5 giây",
      not big_issues and elapsed_ms < 5000,
      f"{elapsed_ms:.1f} ms, {kinds(big_issues)[:5]}")

# 0 mạng / 0 Google-Lens trong module mới (kiểm nguồn).
_src = open(os.path.join(os.path.dirname(__file__), "..", "app",
                         "core1695_b.py"), encoding="utf-8").read()
check("core1695_b: không import mạng/Google/Lens, không thêm điều khiển",
      not any(w in _src for w in
              ("import socket", "urllib", "requests", "http.client",
               "google_browser", "ocr_lens", "translate_paragraph"))
      and "DECLUTTER_1695B" in _src)

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
