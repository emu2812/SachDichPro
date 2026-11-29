"""Nhom D - A-30 Handoff JSONL thi diem (opt-in) + A-110 test-lock.

Chay:  python tests/test_handoff.py   (khong can mang - dung mock/fake)
Moi check tra ve pass/fail; chay het in "PASSED x/y".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app import handoff as H

TMP = tempfile.mkdtemp(prefix="handoff-test-")


def _write_jsonl(name, records):
    path = os.path.join(TMP, name)
    with open(path, "w", encoding="utf-8") as fh:
        for rec in records:
            if isinstance(rec, str):
                fh.write(rec + "\n")
            else:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _book10(name):
    """Sach gia lap 10 trang, moi trang 1 block van xuoi."""
    doc = fitz.open()
    for i in range(1, 11):
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            (40, 80),
            f"The patient takes medicine every morning for ten days, part {i}.",
            fontsize=11,
            fontname="helv",
        )
        page.insert_text(
            (40, 110),
            f"Chapter {i} explains the treatment and the follow-up care.",
            fontsize=11,
            fontname="helv",
        )
    path = os.path.join(TMP, name)
    doc.save(path)
    doc.close()
    return path


# ------------------------------------------------------------------ chuan hoa
check("normalize: bo ky tu dieu khien", H.normalize_text("a\x00b\x07c") == "abc")
check(
    "normalize: sua mojibake sua duoc", H.normalize_text("d\u00e2\u20ac\u201cung") == "d\u2013ung"
)
check(
    "normalize: {vN} cu -> __SDVn__",
    H.normalize_text("cong thuc {v2} xong") == "cong thuc __SDV2__ xong",
)
check("normalize: gop khoang trang", H.normalize_text("a   b\n c") == "a b c")
check(
    "placeholders: nhan __SDn__ + __SDFn__",
    H.placeholders("x __SD0__ y __SDF3__ z") == {"__SD0__", "__SDF3__"},
)
check("placeholders: {vN} chuan hoa truoc khi so", H.placeholders("x {v1} y") == {"__SDV1__"})
check("segment_id: dinh dang p0001-b002", H.segment_id(1, 2) == "p0001-b002")

# ------------------------------------------------------------------ loader
p = _write_jsonl(
    "t1.jsonl",
    [
        {"src": "Hello world", "dst": "Xin chao the gioi"},
        {"src": "Empty dst", "dst": ""},
        {"src": "Passthrough", "dst": "Passthrough"},
        {"src": "Formula __SDF0__ here", "dst": "Cong thuc o day"},
        {"src": "Dup text", "dst": "Ban dich 1"},
        {"src": "Dup text", "dst": "Ban dich 2"},
        {"src": "  Extra   spaces  ", "dst": "  Khoang   trang  "},
    ],
)
table, rep = H.load_translations(p)
check("loader: nap duoc 3 ban hop le", rep["loaded"] == 3, str(rep))
check("loader: dst rong bo qua", rep["skipped_empty"] == 1, str(rep))
check("loader: passthrough khong tinh la dich", rep["passthrough"] == 1, str(rep))
check(
    "loader: placeholder lech bo qua + warning",
    rep["placeholder_mismatch"] == 1 and len(rep["warnings"]) == 1,
    str(rep),
)
check(
    "loader: trung src giu ban dau, dem trung",
    rep["duplicates"] == 1 and table.get("Dup text") == "Ban dich 1",
    str(rep),
)
check(
    "loader: tra cuu chuan hoa khoang trang", table.get("Extra spaces") == "Khoang trang", str(rep)
)

p_bad = _write_jsonl("t2.jsonl", ['{"src": "ok", "dst": "duoc"}', "khong phai json"])
try:
    H.load_translations(p_bad)
    check("loader: JSON hong raise kem so dong", False)
except ValueError as e:
    check("loader: JSON hong raise kem so dong", "dòng 2" in str(e), str(e))
    # v1.6.6 (Buoc 4, g): bao loi chi ghi TEN FILE, khong full path,
    # khong nhung raw exception cua json.
    check(
        "loader: bao loi JSON hong chi ghi ten file, khong full path/raw",
        "t2.jsonl" in str(e) and TMP not in str(e) and "Expecting" not in str(e),
        str(e),
    )

p_bad2 = _write_jsonl("t3.jsonl", [{"src": "chi co src"}])
try:
    H.load_translations(p_bad2)
    check("loader: thieu dst raise kem so dong", False)
except ValueError as e:
    check("loader: thieu dst raise kem so dong", "dòng 1" in str(e), str(e))

p_bad3 = _write_jsonl("t4.jsonl", [{"src": "x", "dst": 123}])
try:
    H.load_translations(p_bad3)
    check("loader: dst sai kieu raise kem so dong", False)
except ValueError as e:
    check("loader: dst sai kieu raise kem so dong", "dòng 1" in str(e), str(e))

# Mojibake khong sua duoc trong dst: "â€" + ky tu ngoai cp1252.
p_moji = _write_jsonl(
    "t5.jsonl",
    [
        {"src": "Clean text", "dst": "Sach \u00e2\u20ac\u4e2d"},
    ],
)
table5, rep5 = H.load_translations(p_moji)
check(
    "loader: dst mojibake khong sua duoc bo qua",
    rep5["mojibake"] == 1 and "Clean text" not in table5,
    str(rep5),
)

# ------------------------------------------------------------------ trich doan
book = _book10("book10.pdf")
segs = H.extract_segments(book)
check("extract: 10 trang x 2 block = 20 doan", len(segs) == 20, f"got {len(segs)}")
check(
    "extract: moi doan du truong",
    all(set(s) == {"page", "block_id", "src", "dst", "status", "provider"} for s in segs),
)
check(
    "extract: block_id on dinh theo trang",
    segs[0]["block_id"] == "p0001-b000" and segs[2]["block_id"] == "p0002-b000",
)
check("extract: trang 1..10 du", [s["page"] for s in segs[:2]] == [1, 1] and segs[-1]["page"] == 10)
check("extract: doan van xuoi pending", all(s["status"] == "pending" for s in segs))

# Trang chi co so + trang TOC -> skipped, khong mat doan.
doc = fitz.open()
toc = doc.new_page(width=595, height=842)
for i, title in enumerate(
    [
        "Chapter One",
        "Chapter Two",
        "Chapter Three",
        "Chapter Four",
        "Chapter Five",
        "Chapter Six",
        "Chapter Seven",
        "Chapter Eight",
    ]
):
    toc.insert_text((40, 80 + i * 30), f"{title} .......... {i + 1}", fontsize=11, fontname="helv")
num = doc.new_page(width=595, height=842)
num.insert_text((40, 80), "123 456 789", fontsize=11, fontname="helv")
num.insert_text((40, 110), "The dose is 500 mg daily.", fontsize=11, fontname="helv")
mix_path = os.path.join(TMP, "mix.pdf")
doc.save(mix_path)
doc.close()
segs_mix = H.extract_segments(mix_path)
toc_segs = [s for s in segs_mix if s["page"] == 1]
num_segs = [s for s in segs_mix if s["page"] == 2]
# FIXS-4: muc luc duoc dich - ten muc pending, dau cham dan + so trang skipped (dst = src)
check(
    "extract: trang TOC - ten muc pending, so trang skipped (FIXS-4)",
    sum(1 for s in toc_segs if s["status"] == "pending" and s["src"].startswith("Chapter")) == 8
    and sum(1 for s in toc_segs if s["status"] == "skipped" and s["dst"] == s["src"]
            and s["src"].rstrip()[-1:].isdigit()) == 8,
    [(s["status"], s["src"]) for s in toc_segs],
)
check(
    "extract: block chi co so -> skipped, dst=src",
    any(s["status"] == "skipped" and s["dst"] == s["src"] == "123 456 789" for s in num_segs),
)
check(
    "extract: block van xuoi tren trang so van pending",
    any(s["status"] == "pending" and "500 mg" in s["src"] for s in num_segs),
)

# ------------------------------------------------------------------ emit/merge/progress
seg_path = os.path.join(TMP, "segments.jsonl")
stats = H.emit_segments(book, seg_path)
check("emit: ghi du 20 dong", stats["total"] == 20 and stats["pending"] == 20, str(stats))
with open(seg_path, encoding="utf-8") as fh:
    lines1 = fh.readlines()
check(
    "emit: moi dong la JSON hop le", all(json.loads(ln).get("status") == "pending" for ln in lines1)
)
H.emit_segments(book, seg_path)
with open(seg_path, encoding="utf-8") as fh:
    lines2 = fh.readlines()
check("emit: ghi lai cat ngan file cu (khong nhan doi)", len(lines2) == len(lines1) == 20)

trans_path = _write_jsonl(
    "trans.jsonl",
    [
        {
            "src": "The patient takes medicine every morning for ten days, part 1.",
            "dst": "Benh nhan uong thuoc moi buoi sang trong muoi ngay.",
        },
        {
            "src": "Chapter 3 explains the treatment and the follow-up care.",
            "dst": "Chuong 3 giai thich cach dieu tri va cham soc tiep theo.",
        },
        {
            "src": "Chapter 3 explains the treatment and the follow-up care.",
            "dst": "Passthrough giong goc",
        },
    ],
)
m = H.merge_translations(seg_path, trans_path)
check("merge: 2 doan len done (trung src tinh 1)", m["updated"] == 2 and m["done"] == 2, str(m))
check("merge: passthrough khong len done", m["pending"] == 18, str(m))
prog = H.progress(seg_path)
check(
    "progress: done=2/20, pending=18",
    prog["total"] == 20 and prog["done"] == 2 and prog["pending"] == 18,
    str(prog),
)

# ------------------------------------------------------------------ adapter
adapter = H.HandoffTranslator({"hello world": "xin chao the gioi"})
check(
    "adapter: trung bang tra ngay, khong goi fallback",
    adapter.translate_paragraph("hello  world", "en", "vi") == "xin chao the gioi",
)
check(
    "adapter: khong fallback -> giu goc + ghi missing",
    adapter.translate_paragraph("chua co", "en", "vi") == "chua co"
    and adapter.missing == ["chua co"]
    and adapter.stats["missing"] == 1,
)


class FakeTranslator:
    """Gia provider: dich N lan dau, sau do raise (gia lap sut provider)."""

    def __init__(self, fail_after=None):
        self.calls = []
        self.fail_after = fail_after

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.calls.append(text)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise RuntimeError("Google: dang bi chan (gia lap)")
        return "[VI] " + text


fake = FakeTranslator(fail_after=1)
adapter2 = H.HandoffTranslator({}, fallback=fake)
out = adapter2.translate_paragraph("Hello world", "en", "vi")
check(
    "adapter: fallback dich duoc + ghi new_translations",
    out == "[VI] Hello world"
    and adapter2.new_translations.get("Hello world") == "[VI] Hello world",
)
try:
    adapter2.translate_paragraph("Second block", "en", "vi")
    check("adapter: fallback loi lan ra ngoai (pipeline se giu goc)", False)
except RuntimeError:
    check("adapter: fallback loi lan ra ngoai (pipeline se giu goc)", True)
check(
    "adapter: doan loi khong ghi vao new_translations",
    "Second block" not in adapter2.new_translations,
)

fake_pt = FakeTranslator()
adapter3 = H.HandoffTranslator({}, fallback=fake_pt)
fake_pt.translate_paragraph = lambda *a, **k: a[0]  # tra y goc (passthrough)
adapter3.translate_paragraph("Same text", "en", "vi")
check(
    "adapter: fallback tra y goc thi KHONG ghi new_translations",
    "Same text" not in adapter3.new_translations,
)

# ------------------------------------------------------------------ E2E resume
seg2 = os.path.join(TMP, "segments2.jsonl")
H.emit_segments(book, seg2)
out1 = os.path.join(TMP, "out1.pdf")
mock1 = FakeTranslator(fail_after=5)
rep1 = H.resume(
    book,
    seg2,
    None,
    out1,
    translator=mock1,
    opts={"dst_lang": "vi", "src_lang": "en", "specialty": "general", "overwrite": True},
)
h1 = rep1.get("handoff", {})
check(
    "E2E lan 1: 5 doan tu provider, 15 thieu",
    h1.get("from_provider") == 5 and h1.get("missing") == 0 and h1.get("still_missing") == 15,
    str(h1),
)
check("E2E lan 1: file PDF tao ra", os.path.exists(out1) and os.path.getsize(out1) > 0)
check(
    "E2E lan 1: file missing co dung 15 dong", len(H.read_segments(h1["still_missing_file"])) == 15
)
check(
    "E2E lan 1: mock duoc goi 20 lan (5 ok + 15 loi)",
    len(mock1.calls) == 20,
    f"got {len(mock1.calls)}",
)
doc1 = fitz.open(out1)
txt1 = "\n".join(p.get_text() for p in doc1)
doc1.close()
check(
    "E2E lan 1: 5 block da dich co trong PDF", txt1.count("[VI]") == 5, f"got {txt1.count('[VI]')}"
)

out2 = os.path.join(TMP, "out2.pdf")
mock2 = FakeTranslator(fail_after=None)
rep2 = H.resume(
    book,
    seg2,
    None,
    out2,
    translator=mock2,
    opts={"dst_lang": "vi", "src_lang": "en", "specialty": "general", "overwrite": True},
)
h2 = rep2.get("handoff", {})
check(
    "E2E lan 2: 5 doan lay tu bang, 15 doan tu provider, 0 thieu",
    h2.get("from_table") == 5 and h2.get("from_provider") == 15 and h2.get("still_missing") == 0,
    str(h2),
)
check(
    "E2E lan 2: KHONG dich lai doan da xong (mock chi goi 15 lan)",
    len(mock2.calls) == 15,
    f"got {len(mock2.calls)}",
)
check("E2E lan 2: file missing rong", H.read_segments(h2["still_missing_file"]) == [])
doc2 = fitz.open(out2)
txt2 = "\n".join(p.get_text() for p in doc2)
doc2.close()
check(
    "E2E lan 2: du 20 block da dich trong PDF",
    txt2.count("[VI]") == 20,
    f"got {txt2.count('[VI]')}",
)
prog2 = H.progress(seg2)
check("E2E lan 2: tien do 20/20", prog2["done"] == 20 and prog2["total"] == 20, str(prog2))

# Resume khong co translator: giu goc, van tao PDF + file missing.
seg3 = os.path.join(TMP, "segments3.jsonl")
H.emit_segments(book, seg3)
out3 = os.path.join(TMP, "out3.pdf")
rep3 = H.resume(
    book,
    seg3,
    None,
    out3,
    translator=None,
    opts={"dst_lang": "vi", "src_lang": "en", "specialty": "general", "overwrite": True},
)
h3 = rep3.get("handoff", {})
check(
    "resume khong provider: 0 tu bang, 20 thieu, van co PDF",
    h3.get("from_table") == 0 and h3.get("still_missing") == 20 and os.path.exists(out3),
    str(h3),
)

# ------------------------------------------------------------------ R3-B hoi quy
# (1) src rong khong duoc nap khoa "" vao bang: truoc day record
# {"src": "", "dst": "Ban dich cua rong"} nap thanh table[""] va merge
# danh dau done ca doan khong co src, adapter dich ca text rong.
p_r3b = _write_jsonl(
    "r3b-empty-src.jsonl",
    [
        {"src": "", "dst": "Ban dich cua rong"},
        {"src": "   ", "dst": "Ban dich cua khoang trang"},
        {"src": "Hello world", "dst": "Xin chao"},
    ],
)
table_r3b, rep_r3b = H.load_translations(p_r3b)
check(
    "R3-B: src rong khong nap vao bang (khong co khoa '')",
    "" not in table_r3b and rep_r3b["loaded"] == 1,
    str(rep_r3b),
)
check(
    "R3-B: src rong dem rieng skipped_empty_src=2 + warning",
    rep_r3b["skipped_empty_src"] == 2 and len(rep_r3b["warnings"]) == 2,
    str(rep_r3b),
)
seg_r3b = _write_jsonl(
    "r3b-seg-empty.jsonl",
    [
        {"page": 1, "block_id": "p0001-b000", "status": "pending"},
        {
            "page": 1,
            "block_id": "p0001-b001",
            "src": "Hello world",
            "dst": "",
            "status": "pending",
        },
    ],
)
m_r3b = H.merge_translations(seg_r3b, p_r3b)
recs_r3b = H.read_segments(seg_r3b)
check(
    "R3-B: merge khong danh dau done doan khong co src",
    m_r3b["updated"] == 1
    and recs_r3b[0]["status"] == "pending"
    and recs_r3b[1]["status"] == "done",
    str(m_r3b),
)
ad_r3b = H.HandoffTranslator(table_r3b)
check(
    "R3-B: adapter khong dich text rong bang khoa ''",
    ad_r3b.translate_paragraph("", "en", "vi") == ""
    and ad_r3b.translate_paragraph("   ", "en", "vi") == "   ",
)
# Bang truyen tay van co the chua khoa "": adapter phai bo qua no.
ad_r3b2 = H.HandoffTranslator({"": "Ban dich cua rong", "hi": "chao"})
check(
    "R3-B: adapter bo qua khoa '' trong bang truyen tay",
    ad_r3b2.translate_paragraph("", "en", "vi") == ""
    and ad_r3b2.translate_paragraph("hi", "en", "vi") == "chao",
)

# (2) merge khong duoc lat doan "skipped" (trang TOC / chi co so)
# thanh done khi src cua no trung voi doan van xuoi co ban dich.
seg_skip = _write_jsonl(
    "r3b-seg-skip.jsonl",
    [
        {
            "page": 1,
            "block_id": "p0001-b000",
            "src": "Chapter One",
            "dst": "Chapter One",
            "status": "skipped",
            "provider": "kept",
        },
        {
            "page": 2,
            "block_id": "p0002-b000",
            "src": "Chapter One",
            "dst": "",
            "status": "pending",
        },
    ],
)
tr_skip = _write_jsonl(
    "r3b-tr-skip.jsonl", [{"src": "Chapter One", "dst": "Chuong Mot"}]
)
H.merge_translations(seg_skip, tr_skip)
recs_skip = H.read_segments(seg_skip)
check(
    "R3-B: merge giu nguyen doan skipped (khong lat thanh done)",
    recs_skip[0]["status"] == "skipped" and recs_skip[0]["dst"] == "Chapter One",
    str(recs_skip[0]),
)
check(
    "R3-B: merge van dich doan pending cung src",
    recs_skip[1]["status"] == "done" and recs_skip[1]["dst"] == "Chuong Mot",
    str(recs_skip[1]),
)

# (3) progress(): record thieu status / status la khong duoc bien mat.
p_prog = _write_jsonl("r3b-prog.jsonl", [{"page": 1}, {"block_id": "x"}])
prog_r3b = H.progress(p_prog)
check(
    "R3-B: progress dem record khong status vao pending",
    prog_r3b["total"] == 2 and prog_r3b["done"] == 0 and prog_r3b["pending"] == 2,
    str(prog_r3b),
)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
