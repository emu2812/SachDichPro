"""1.6.9.5 Lane A: loại trang (bìa/mục lục/chỉ mục/tham khảo/
thân sách) + đích link/mục lục PDF. Dữ liệu tổng hợp, 0 mạng,
0 GUI, 0 Google/Lens. Sách tốt phải phân loại đúng hết (known-
good, đếm báo sai), lỗi gieo sẵn phải bắt đúng loại (known-bad);
in số bắt được/tổng + tốc độ để cổng PC đo."""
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


from app import core1695_a as C  # noqa: E402


def page(pno, lines, role="body"):
    return {"page": pno, "segments": [
        {"page": pno, "seg_key": f"{pno}:{i}", "orig": t,
         "role": role, "status": "translated"}
        for i, t in enumerate(lines)]}


PROSE = [
    "The immune system protects the body against infection "
    "through a layered network of cells and molecules that "
    "recognise foreign structures.",
    "When a pathogen enters the tissue, resident macrophages "
    "respond within minutes and release signals that recruit "
    "further cells from the blood.",
    "This chapter explains how these responses are organised, "
    "how they are regulated, and what happens when regulation "
    "fails in disease.",
    "Understanding these mechanisms is essential for interpreting "
    "laboratory tests and for choosing rational therapy in "
    "clinical practice today.",
]
CITES = [
    "Smith J, Jones A (2020) Innate immunity revisited. "
    "Nature 580: 12-20. doi:10.1000/xyz123",
    "Brown K et al. (2019) Complement activation in sepsis. "
    "Lancet Infect Dis 19: 441-452.",
    "Nguyen T, Tran H (2021) Vaccine responses in children. "
    "Vaccine 39: 100-108.",
    "Garcia M (2018) Mucosal barriers and tolerance. "
    "Mucosal Immunol 11: 55-63.",
    "Lee S et al. (2022) Cytokine storms reconsidered. "
    "Immunity 55: 900-915. doi:10.1000/abc999",
    "Patel R (2017) Allergy and the hygiene hypothesis. "
    "J Allergy Clin Immunol 140: 1-9.",
]
TOC_LINES = [
    "1 Introduction to immunity .......... 3",
    "2 Cells of the immune system .......... 21",
    "3 Antibodies and antigens .......... 45",
    "4 Complement .......... 78",
    "5 Vaccines .......... 120",
    "6 Allergy .......... 160",
]
INDEX_LINES = [
    "antibody, 45, 52, 78", "antigen, 45, 90",
    "complement, 78, 81-83", "cytokine, 30, 112",
    "macrophage, 21, 25", "vaccine, 120, 131",
    "allergy, 160, 175", "tolerance, 66, 70",
]

# Sách tốt 12 trang: bìa, mục lục + nối, thân, thân có trích dẫn
# trong câu (KHÔNG phải references), references cuối chương +
# nối, thân, bảng ký hiệu, chỉ mục + nối.
BOOK = [
    page(1, ["Roitt's Essential Immunology", "Thirteenth Edition",
             "Peter J. Delves", "Wiley Blackwell"]),
    page(2, ["Contents"] + TOC_LINES),
    page(3, TOC_LINES),
    page(4, PROSE),
    page(5, PROSE + ["As Smith et al. (2020) showed, early "
                      "treatment improves outcomes in most "
                      "patients with severe infection."]),
    page(6, ["References"] + CITES),
    page(7, CITES),
    page(8, PROSE),
    page(9, ["List of Abbreviations", "DNA deoxyribonucleic acid",
             "PCR polymerase chain reaction",
             "HIV human immunodeficiency virus"]),
    page(10, PROSE),
    page(11, ["Index"] + INDEX_LINES),
    page(12, INDEX_LINES),
]
EXPECT = ["cover", "toc", "toc", "body", "body", "references",
          "references", "body", "toc", "body", "index", "index"]
rep = C.classify_pages(BOOK, total_pages=12)
got = [r["type"] for r in rep["rows"]]
false_pos = sum(1 for g, e in zip(got, EXPECT) if g != e)
check("sách tốt: phân loại đúng 12/12, báo sai 0",
      got == EXPECT and false_pos == 0, f"{got} sai={false_pos}")
check("mọi dòng có lý do tiếng Việt + nhãn loại",
      all(r["reason_vi"] and r["type_vi"] for r in rep["rows"]))
ref_rows = [r for r in rep["rows"] if r["type"] == "references"]
check("references: giữ gốc, không dịch, KHÔNG vàng lỗi, có đếm",
      len(ref_rows) == 2
      and all(not r["translate"] and not r["yellow"]
              and r["kept_original"] for r in ref_rows)
      and rep["references_pages"] == [6, 7])
check("tiết kiệm Google: đếm segment/ký tự/lượt ước tính > 0",
      rep["google_saved"]["pages"] == 2
      and rep["google_saved"]["segments"] == 13
      and rep["google_saved"]["chars"] > 500
      and rep["google_saved"]["calls_est"] >= 1,
      str(rep["google_saved"]))
check("toc/index/bìa: dịch như thường",
      all(r["translate"] for r in rep["rows"]
          if r["type"] in ("toc", "index", "cover")))
check("tóm tắt tiếng Việt nhắc giữ gốc + tiết kiệm",
      "giữ nguyên gốc" in rep["summary_vi"]
      and "tiết kiệm" in rep["summary_vi"], rep["summary_vi"])
segs = [s for p in BOOK for s in p["segments"]]
check("classify_segments phẳng cho cùng kết quả",
      [r["type"] for r in
       C.classify_segments(segs, 12)["rows"]] == EXPECT)
check("tiêu đề Việt: Mục lục/Tài liệu tham khảo/Chỉ mục",
      [r["type"] for r in C.classify_pages([
          page(2, ["Mục lục"] + TOC_LINES),
          page(6, ["Tài liệu tham khảo"] + CITES),
          page(11, ["Chỉ mục"] + INDEX_LINES)], 12)["rows"]]
      == ["toc", "references", "index"])

# Thận trọng: chưa chắc = body, không bỏ dịch vì đoán.
UNCERTAIN = [
    ("tiêu đề References nhưng toàn văn xuôi",
     page(6, ["References"] + PROSE), "body"),
    ("trang 1 dày văn xuôi không phải bìa",
     page(1, PROSE * 2), "body"),
    ("chấm dẫn ở cuối sách không phải mục lục",
     page(11, TOC_LINES), "body"),
    ("ít trích dẫn không tiêu đề, sau thân sách",
     page(8, CITES[:3] + PROSE[:2]), "body"),
    ("trang trống", page(5, []), "body"),
]
for name, pg, want in UNCERTAIN:
    prev = [page(pg["page"] - 1, PROSE)] if pg["page"] > 1 else []
    rows = C.classify_pages(prev + [pg], 12)["rows"]
    check(f"thận trọng: {name} -> {want}",
          rows[-1]["type"] == want, str(rows[-1]))

# ---------------- link/mục lục: ánh xạ bỏ trang 3, tách trang đôi
# gốc 1..6 -> xuất 1,2,(bỏ),3,4,6 (trang gốc 5 tách đôi chiếm
# xuất 4-5 nên gốc 6 -> xuất 6); xuất có 6 trang.
MAP = {1: 1, 2: 2, 3: None, 4: 3, 5: 4, 6: 6}
SRC_LINKS = [
    {"from_page": 2, "target_page": 4, "kind": "goto"},
    {"from_page": 2, "target_page": 6, "kind": "goto"},
    {"from_page": 4, "target_page": 5, "kind": "goto"},
    {"from_page": 4, "target_page": 1, "kind": "uri"},
]
OUT_GOOD = [
    {"from_page": 2, "target_page": 3, "kind": "goto"},
    {"from_page": 2, "target_page": 6, "kind": "goto"},
    {"from_page": 3, "target_page": 4, "kind": "goto"},
]
good = C.check_links(SRC_LINKS, OUT_GOOD, MAP, 6, src_pages=6)
check("link tốt (bỏ trang + tách đôi): 0 vấn đề, bỏ qua URI",
      good["issues"] == [] and good["checked"] == 3, str(good))

SEEDED = [
    ("sai trang", [dict(OUT_GOOD[0], target_page=4),
                   OUT_GOOD[1], OUT_GOOD[2]], "link_wrong_page"),
    ("đích ngoài khoảng", [dict(OUT_GOOD[0], target_page=99),
                           OUT_GOOD[1], OUT_GOOD[2]],
     "link_broken"),
    ("mất link", OUT_GOOD[:2], "link_missing"),
]
caught = 0
for name, out_links, kind in SEEDED:
    r = C.check_links(SRC_LINKS, out_links, MAP, 6, src_pages=6)
    ok = kind in [i["kind"] for i in r["issues"]]
    caught += ok
    check(f"gieo lỗi link {name}: bắt {kind}", ok, str(r["issues"]))
r = C.check_links([{"from_page": 2, "target_page": 3,
                    "kind": "goto"}],
                  [{"from_page": 2, "target_page": 3,
                    "kind": "goto"}], MAP, 6, src_pages=6)
check("link tới trang đã bỏ: cảnh báo + đích kế tiếp xuất 3",
      [i["kind"] for i in r["issues"]] == ["link_target_removed"]
      and r["issues"][0]["expected_page"] == 3, str(r["issues"]))
check("mọi vấn đề link có trang + lý do tiếng Việt",
      all(i["from_page"] and i["reason_vi"] for i in r["issues"]))

SRC_TOC = [[1, "Introduction", 1], [1, "Cells", 4],
           [2, "Macrophages", 5], [1, "Vaccines", 6],
           [1, "Appendix", -1]]
OUT_TOC_GOOD = [[1, "Giới thiệu", 1], [1, "Tế bào", 3],
                [2, "Đại thực bào", 4], [1, "Vắc xin", 6],
                [1, "Phụ lục", -1]]
og = C.check_outline(SRC_TOC, OUT_TOC_GOOD, MAP, 6, src_pages=6)
check("mục lục tốt (tiêu đề đã dịch, mục không đích): 0 vấn đề",
      og["issues"] == [] and og["checked"] == 5, str(og))
TOC_SEEDED = [
    ("sai trang", [OUT_TOC_GOOD[0],
                   [1, "Tế bào", 4]] + OUT_TOC_GOOD[2:],
     "outline_wrong_page"),
    ("đích ngoài khoảng", OUT_TOC_GOOD[:3]
     + [[1, "Vắc xin", 42], OUT_TOC_GOOD[4]], "outline_broken"),
    ("mất mục", OUT_TOC_GOOD[:4], "outline_missing"),
    ("mất đích", OUT_TOC_GOOD[:3]
     + [[1, "Vắc xin", -1], OUT_TOC_GOOD[4]], "outline_broken"),
]
for name, out_toc, kind in TOC_SEEDED:
    r = C.check_outline(SRC_TOC, out_toc, MAP, 6, src_pages=6)
    ok = kind in [i["kind"] for i in r["issues"]]
    caught += ok
    check(f"gieo lỗi mục lục {name}: bắt {kind}", ok,
          str(r["issues"]))
print(f"Gieo lỗi link/mục lục bắt được: {caught}/"
      f"{len(SEEDED) + len(TOC_SEEDED)}; báo sai trên bản tốt: "
      f"{len(good['issues']) + len(og['issues'])}")

# remap_destination / remap_plan
check("remap: giữ nguyên / dịch trang / trang sau / trang trước",
      C.remap_destination(2, MAP, 6)["action"] == "keep"
      and C.remap_destination(4, MAP, 6)["page"] == 3
      and C.remap_destination(3, MAP, 6)["action"]
      == "next_surviving"
      and C.remap_destination(3, {1: 1, 2: 2, 3: None}, 2)
      ["action"] == "prev_surviving")
check("remap: không còn trang giữ -> dropped; lạ -> unknown",
      C.remap_destination(1, {1: None}, 0)["action"] == "dropped"
      and C.remap_destination(9, MAP, 6)["action"] == "unknown"
      and C.remap_destination("x", MAP, 6)["action"] == "unknown")
plan = C.remap_plan(SRC_LINKS, SRC_TOC, MAP, 6)
check("remap_plan: đủ link+mục, đích mới đúng ánh xạ",
      len(plan) == 3 + 5
      and [p["new_target"] for p in plan[:3]] == [3, 6, 4]
      and all(p["reason_vi"] for p in plan), str(plan))

# Doc kiểu PyMuPDF (giả lập): link kind 1 page 0-based.
class FakePage:
    def __init__(self, links):
        self._links = links

    def get_links(self):
        return self._links


class FakeDoc:
    def __init__(self, pages_links, toc):
        self._pages = [FakePage(l) for l in pages_links]
        self._toc = toc

    def __len__(self):
        return len(self._pages)

    def __getitem__(self, i):
        return self._pages[i]

    def get_toc(self):
        return self._toc


src_doc = FakeDoc([[], [{"kind": 1, "page": 3, "xref": 10}],
                   [], [], [], []],
                  [[1, "Cells", 4]])
out_doc = FakeDoc([[], [{"kind": 1, "page": 5, "xref": 10}],
                   [], [], [], []],
                  [[1, "Tế bào", 3]])
dr = C.check_doc_links(src_doc, out_doc, MAP)
check("doc giả: bắt link sai trang (0-based đổi đúng), mục lục ok",
      [i["kind"] for i in dr["issues"]] == ["link_wrong_page"]
      and dr["issues"][0]["expected_page"] == 3, str(dr))

# Doc PyMuPDF thật nếu có (PC có sẵn trong môi trường app).
try:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # noqa: F401
except Exception:
    fitz = None
if fitz is not None:
    def mkdoc(n, link_to, toc):
        d = fitz.open()
        for _ in range(n):
            d.new_page()
        d[1].insert_link({"kind": fitz.LINK_GOTO,
                          "from": fitz.Rect(10, 10, 100, 30),
                          "page": link_to})
        d.set_toc(toc)
        return d

    real = C.check_doc_links(mkdoc(6, 3, [[1, "Cells", 4]]),
                             mkdoc(6, 2, [[1, "Tế bào", 3]]), MAP)
    check("PyMuPDF thật: link+mục lục đúng ánh xạ, 0 vấn đề",
          real["issues"] == [], str(real))
    real_bad = C.check_doc_links(mkdoc(6, 3, [[1, "Cells", 4]]),
                                 mkdoc(6, 0, [[1, "Tế bào", 3]]),
                                 MAP)
    check("PyMuPDF thật gieo sai: bắt link_wrong_page",
          [i["kind"] for i in real_bad["issues"]]
          == ["link_wrong_page"], str(real_bad))
else:
    print("SKIP PyMuPDF thật: không có pymupdf/fitz trong python này")

# Tốc độ: 1000 trang phân loại + 5000 link đối chiếu.
many = [page(i + 1, PROSE if i % 3 else CITES)
        for i in range(1000)]
t0 = time.perf_counter()
C.classify_pages(many, total_pages=1000)
dt = time.perf_counter() - t0
print(f"Tốc độ phân loại: {dt:.3f} giây/1000 trang")
check("tốc độ phân loại < 2 giây/1000 trang", dt < 2.0, f"{dt}")
links5k = [{"from_page": 2, "target_page": 4, "kind": "goto"}
           ] * 5000
out5k = [{"from_page": 2, "target_page": 3, "kind": "goto"}
         ] * 5000
t0 = time.perf_counter()
C.check_links(links5k, out5k, MAP, 6, src_pages=6)
dt = time.perf_counter() - t0
print(f"Tốc độ kiểm link: {dt:.3f} giây/5000 link")
check("tốc độ kiểm link < 2 giây/5000 link", dt < 2.0, f"{dt}")

_src = open(os.path.join(os.path.dirname(__file__), "..", "app",
                         "core1695_a.py"), encoding="utf-8").read()
check("core1695_a: không import mạng/Google/Lens",
      not any(w in _src for w in
              ("import socket", "urllib", "requests", "http.client",
               "google_browser", "ocr_lens", "translate_paragraph")))

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
