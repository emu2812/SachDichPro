"""1.6.8.9 lane B synthetic: gop/tach chuong, mau xuat, nen anh quet.
Khong trich sach that, 0 Google/Lens/mang."""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


import fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app import book1689 as BK  # noqa: E402
from app import config as C  # noqa: E402
from app import word_extras as WX  # noqa: E402
from app import word_flow as WF  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="lb1689_")


def mkpdf(name, pages, toc=None, dup_page=None):
    p = os.path.join(ROOT, name)
    d = fitz.open()
    for i in range(pages):
        pg = d.new_page(width=595, height=842)
        txt = dup_page if (dup_page and i == 0) else \
            f"{name} synthetic page {i + 1}. Cells are described for testing."
        pg.insert_textbox(fitz.Rect(60, 80, 535, 300), txt, fontsize=12)
    if toc:
        d.set_toc(toc)
    d.save(p)
    d.close()
    return p


# ---- (3) gop: thu tu tu nhien 2 truoc 10, trang ngan, muc luc, trang trung
c2 = mkpdf("Chuong 2.pdf", 3, toc=[[1, "Muc 2.1", 2]], dup_page="Trang trung synthetic.")
c10 = mkpdf("Chuong 10.pdf", 2, dup_page="Trang trung synthetic.")
c1 = mkpdf("Chuong 1.pdf", 4, toc=[[1, "Muc 1.1", 3]])
plan = BK.plan_merge([c10, c2, c1])
check("gop thu tu tu nhien 1,2,10",
      [f["title"] for f in plan["files"]] ==
      ["Chuong 1", "Chuong 2", "Chuong 10"], str(plan))
check("gop dem trang tung file + tong",
      [f["pages"] for f in plan["files"]] == [4, 3, 2]
      and plan["total_pages"] == 9)
check("gop dem trang trung (dedup cache)", plan["dup_pages"] == 1,
      str(plan["dup_pages"]))
prog = []
rep = BK.merge_pdfs([c10, c1, c2], os.path.join(ROOT, "Sach-gop.pdf"),
                    progress=lambda *a: prog.append(a))
with fitz.open(rep["path"]) as d:
    toc = d.get_toc()
    npages = len(d)
    sep_text = d[0].get_text("text")
check("gop tong trang = 9 + 3 trang ngan", npages == 12, str(npages))
check("gop muc luc cap1 dung trang ngan",
      [t for t in toc if t[0] == 1] ==
      [[1, "Chuong 1", 1], [1, "Chuong 2", 6], [1, "Chuong 10", 10]], str(toc))
check("gop muc luc goc giu cap duoi dung trang",
      [2, "Muc 1.1", 4] in toc and [2, "Muc 2.1", 8] in toc, str(toc))
check("trang ngan ghi ten chuong + so trang",
      "Chuong 1" in sep_text and "4 trang" in sep_text, sep_text)
check("tien do tung file khi gop", len(prog) == 3 and prog[-1][0] == 3)
check("file .gop.json ghi chuong/trang trung",
      os.path.exists(os.path.join(ROOT, "Sach-gop.gop.json"))
      and rep["dup_pages"] == 1
      and [c["start_page"] for c in rep["chapters"]] == [1, 6, 10])
rep2 = BK.merge_pdfs([c1, c2], os.path.join(ROOT, "Sach-gop.pdf"),
                     separator=False)
check("gop khong ghi de + khong trang ngan",
      rep2["path"] != rep["path"] and rep2["total_pages"] == 7)

# ---- (3) tach theo muc luc + khoang trang
book = mkpdf("SachTong.pdf", 12,
             toc=[[1, "Chuong mot", 3], [2, "Muc nho", 5],
                  [1, "Chuong hai", 8]])
chs, total = BK.plan_split(book)
check("tach ke hoach muc luc + phan dau khong mat trang",
      chs == [("Phan dau", 1, 2), ("Chuong mot", 3, 7),
              ("Chuong hai", 8, 12)] and total == 12, str(chs))
srep = BK.split_pdf(book, os.path.join(ROOT, "chuong"))
counts = []
for f in srep["files"]:
    with fitz.open(f["path"]) as d:
        counts.append(len(d))
check("tach ra 3 file dung so trang, tong khong mat trang",
      counts == [2, 5, 5] and sum(counts) == 12, str(counts))
with fitz.open(srep["files"][1]["path"]) as d:
    check("tach muc luc trong file chuong doi ve trang file",
          [1, "Chuong mot", 1] in d.get_toc()
          and [2, "Muc nho", 3] in d.get_toc(), str(d.get_toc()))
check("ten file chuong co so thu tu (thu tu tu nhien)",
      os.path.basename(srep["files"][0]["path"]).startswith("SachTong - 01"))
rchs, _ = BK.plan_split(book, "1-4; 5-12")
check("tach theo khoang trang", rchs == [("Trang 1-4", 1, 4),
                                         ("Trang 5-12", 5, 12)], str(rchs))
try:
    BK.plan_split(book, "1-99")
    check("khoang ngoai sach bi chan", False)
except ValueError:
    check("khoang ngoai sach bi chan", True)
plain = mkpdf("KhongMucLuc.pdf", 3)
try:
    BK.split_pdf(plain, os.path.join(ROOT, "x"))
    check("khong muc luc/khoang -> bao ro, khong tach bua", False)
except ValueError:
    check("khong muc luc/khoang -> bao ro, khong tach bua", True)

# ---- (4) mau xuat
check("mac dinh mau xuat none + nen TAT",
      C.DEFAULT_SETTINGS.get("export_preset") == "none"
      and C.DEFAULT_SETTINGS.get("compress_scan_pdf") is False)
s = dict(C.DEFAULT_SETTINGS)
BK.apply_preset(s, "share")
check("mau chia se: A5/le12/co10/nen bat, nho lua chon",
      s["export_preset"] == "share" and s["word_paper"] == "A5"
      and s["word_margin_mm"] == 12 and s["word_font_size"] == 10
      and s["compress_scan_pdf"] is True)
check("mau khong doi luat cung dinh dang (khong dung khoa Xuat ra)",
      not any(k.startswith("out_format") for k in s if k not in C.DEFAULT_SETTINGS))
for name in ("screen", "print", "study", "share"):
    check(f"tom tat xem truoc {name} co kho/le/co chu",
          "khổ" in BK.preset_summary(name)
          and "Định dạng xuất vẫn như file gốc" in BK.preset_summary(name))
opts = {n: WX.layout_opts(dict(C.DEFAULT_SETTINGS,
                               **{k: BK.EXPORT_PRESETS[n][k2] for k, k2 in
                                  (("word_paper", "paper"),
                                   ("word_font_size", "font_size"),
                                   ("word_line_spacing", "line_spacing"),
                                   ("word_margin_mm", "margin_mm"))}))
        for n in ("screen", "print", "study", "share")}
check("4 mau cho opts khac nhau do duoc",
      len({json.dumps(o, sort_keys=True) for o in opts.values()}) == 4,
      str(opts))

# Word that theo tung mau: kho/le/co chu khac nhau do duoc
struct = {"version": 1, "source": "synthetic.pdf", "pages": {"1": {
    "size": [595, 842], "objects": [], "graphics": [],
    "records": [{"id": "r1", "role": "body", "bbox": [60, 80, 535, 200],
                 "order": 0, "src_text": "Synthetic body text.",
                 "trans_text": "Đoạn chữ tổng hợp để kiểm mẫu xuất.",
                 "style": {"size": 11}}]}}}
sp = os.path.join(ROOT, "syn.sdstruct.json")
json.dump(struct, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
pdf1 = mkpdf("syn.pdf", 1)
from docx import Document  # noqa: E402
measured = {}
for name in ("screen", "print", "study", "share"):
    out = os.path.join(ROOT, f"mau-{name}.docx")
    r = WF.build_docx(sp, pdf1, out, dict({"lang": "vi"}, **opts[name]))
    d = Document(out)
    sec = d.sections[0]
    measured[name] = (round(sec.page_width.mm), round(sec.left_margin.mm),
                      d.styles["Normal"].font.size.pt if d.styles["Normal"].font.size else None,
                      os.path.getsize(out))
    check(f"Word mau {name} dung ok", bool(r.get("ok")), str(r.get("errors")))
check("Word 4 mau khac kho/le/co chu do duoc",
      measured["share"][0] == 148 and measured["screen"][0] == 210
      and measured["study"][1] == 30 and measured["print"][1] == 20
      and measured["screen"][2] == 12 and measured["share"][2] == 10,
      str(measured))
print("MEASURED_PRESETS", measured)

# ---- (6) nen anh quet: anh 300dpi + lop chu + ghi chu vang
img = Image.new("RGB", (2480, 3508), "white")
dr = ImageDraw.Draw(img)
for i in range(60):
    y = 120 + i * 52
    dr.text((140, y), f"Synthetic scan line {i + 1} abcdefghij 0123456789",
            fill="black")
    dr.line([(140, y + 34), (2340, y + 34)], fill=(180, 180, 180))
imgp = os.path.join(ROOT, "scan.png")
img.save(imgp)
scan = os.path.join(ROOT, "scan.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_image(pg.rect, filename=imgp)
pg.insert_textbox(fitz.Rect(60, 40, 535, 80),
                  "Lop chu da dich synthetic", fontsize=12)
ann = pg.add_highlight_annot(fitz.Rect(60, 40, 300, 62))
ann.set_colors(stroke=(1, 1, 0))
ann.update()
d.save(scan)
d.close()
dst = os.path.join(ROOT, "scan-nhe.pdf")
crep = BK.compress_scan_pdf(scan, dst)
print("COMPRESS", crep)
check("nen thanh cong + nho hon ro", crep["ok"] and crep["saved_pct"] >= 30,
      str(crep))
check("nen giu lop chu + ghi chu vang",
      crep["text_same"] and crep["annots_before"] == 1
      and crep["annots_after"] == 1)
with fitz.open(dst) as d2:
    im = d2[0].get_images(full=True)[0]
    dpi = BK._image_display_dpi(d2[0], im[0], im[2], im[3])
    txt = d2[0].get_text("text")
check("nen khong ha duoi san doc ro 120dpi, quanh muc 170",
      120 <= dpi <= 195, str(dpi))
check("chu sau nen con nguyen", "Lop chu da dich synthetic" in txt)
# anh nho/khong can nen -> giu nguyen, bao ro
small = BK.compress_scan_pdf(pdf1, os.path.join(ROOT, "small-nhe.pdf"))
check("PDF khong anh quet lon -> khong nen, bao ly do",
      not small["ok"] and bool(small["reason"]), str(small))
# nen tai cho (duong xuat PDF) van an toan
import shutil  # noqa: E402
inplace = os.path.join(ROOT, "scan-inplace.pdf")
shutil.copyfile(scan, inplace)
irep = BK.compress_scan_pdf(inplace)
check("nen tai cho ok + file nho hon",
      irep["ok"] and os.path.getsize(inplace) < os.path.getsize(scan))


# ---- (1) chuong + trang in (dung chung du lieu tach chuong)
lab = os.path.join(ROOT, "SachNhanTrang.pdf")
d = fitz.open()
for i in range(12):
    pg = d.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 200),
                      f"Synthetic labelled page {i + 1}", fontsize=12)
d.set_toc([[1, "Chuong mot", 3], [1, "Chuong hai", 8]])
try:
    d.set_page_labels([
        {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
        {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 101}])
except Exception as e:
    print("set_page_labels khong dung duoc:", e)
d.save(lab)
d.close()
rows, tot, has_p = BK.chapters_with_printed(lab)
print("CHAPTERS_PRINTED", rows, has_p)
check("chuong dung chung tach + trang in",
      has_p and rows[1]["a"] == 3 and rows[1]["printed_a"] == "101"
      and rows[2]["printed_a"] == "106", str(rows))
check("khoang trang in -> trang PDF",
      BK.printed_range_to_pdf(lab, "103-105") == (5, 7))
try:
    BK.printed_range_to_pdf(lab, "999-1000")
    check("trang in khong co bi bao ro", False)
except ValueError:
    check("trang in khong co bi bao ro", True)
check("sach khong nhan: trang in = trang PDF",
      BK.printed_range_to_pdf(book, "2-4") == (2, 4))


# ---- (3) kiem Hinh/Bang + (4) dau trang chuong PDF/Word
fig = os.path.join(ROOT, "HinhBang.pdf")
d = fitz.open()
texts = [
    "Synthetic intro. See Figure 1 and Table 2 for details.\n"
    "Also mentioned Hình 9 in this paragraph.",
    "Figure 1. Synthetic caption one.\nBody text here.",
    "Table 2. Synthetic table caption.\nSee also Figure 1 again.",
    "Figure 1. Duplicate caption synthetic.",
]
for tx in texts:
    pg = d.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 400), tx, fontsize=12)
d.save(fig)
d.close()
frep = BK.check_figure_refs(fig)
print("FIGREFS", frep)
check("hinh/bang co chu thich dung trang",
      {(c["kind"], c["num"]): c["caption_pages"] for c in frep["captions"]}
      .get(("table", "2")) == [3])
check("hinh duoc nhac ma thieu bi liet ke",
      [(m["kind"], m["num"], m["mention_pages"]) for m in frep["missing"]]
      == [("figure", "9", [1])], str(frep["missing"]))
check("chu thich trung so bi liet ke",
      frep["duplicates"] and frep["duplicates"][0]["caption_pages"] == [2, 4])
# dau trang chuong: PDF chua co muc luc -> gan; da co -> giu nguyen
nb = mkpdf("ChuaMucLuc.pdf", 6)
n_bm = BK.ensure_chapter_bookmarks(nb, [("Chuong A", 1, 3), ("Chuong B", 4, 6)])
with fitz.open(nb) as d2:
    check("gan dau trang chuong PDF dung trang",
          n_bm == 2 and d2.get_toc() == [[1, "Chuong A", 1], [1, "Chuong B", 4]],
          str(d2.get_toc()))
check("da co dau trang thi khong ghi de",
      BK.ensure_chapter_bookmarks(nb, [("Khac", 2, 2)]) == 2)
one = mkpdf("ChuongRieng.pdf", 3)
BK.ensure_chapter_bookmarks(one, title="Chuong rieng synthetic")
with fitz.open(one) as d2:
    check("xuat chuong rieng co dau trang trang 1",
          d2.get_toc() == [[1, "Chuong rieng synthetic", 1]])
# Word: de muc cap 1 co bookmark Chuong_1
struct2 = {"version": 1, "source": "synthetic.pdf", "pages": {"1": {
    "size": [595, 842], "objects": [], "graphics": [],
    "records": [
        {"id": "h1", "role": "heading", "bbox": [60, 60, 535, 100],
         "order": 0, "src_text": "Chapter One Synthetic",
         "trans_text": "Chương một tổng hợp", "style": {"size": 16}},
        {"id": "r1", "role": "body", "bbox": [60, 120, 535, 220],
         "order": 1, "src_text": "Synthetic body.",
         "trans_text": "Đoạn thân bài tổng hợp.", "style": {"size": 11}}]}}}
sp2 = os.path.join(ROOT, "syn2.sdstruct.json")
json.dump(struct2, open(sp2, "w", encoding="utf-8"), ensure_ascii=False)
wout = os.path.join(ROOT, "chuong-bookmark.docx")
wr = WF.build_docx(sp2, pdf1, wout, {"lang": "vi"})
import zipfile as _zf  # noqa: E402
_xml = _zf.ZipFile(wout).read("word/document.xml").decode("utf-8")
check("Word co bookmark Chuong_1 + Trang_1",
      bool(wr.get("ok")) and 'w:name="Chuong_1"' in _xml
      and 'w:name="Trang_1"' in _xml, str(wr.get("errors")))


# ---- (1) lien tuc trang/chuong + (2) ban xuat so goc
gap = os.path.join(ROOT, "ThieuTrang.pdf")
d = fitz.open()
for i in range(6):
    pg = d.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 200),
                      f"Synthetic continuity page {i + 1}", fontsize=12)
d.set_toc([[1, "Chapter 1", 1], [1, "Chapter 3", 4]])
try:
    d.set_page_labels([{"startpage": 0, "prefix": "", "style": "D",
                        "firstpagenum": 101},
                       {"startpage": 3, "prefix": "", "style": "D",
                        "firstpagenum": 105}])
except Exception as e:
    print("labels:", e)
d.save(gap)
d.close()
cont = BK.check_continuity([gap])
print("CONTINUITY", cont["issues"])
check("canh bao thieu trang in 104",
      any("Trang in thiếu: 104" in s for s in cont["issues"]), str(cont))
check("canh bao thieu chuong 2",
      any("Chương thiếu: 2" in s for s in cont["issues"]), str(cont))
ok_book = mkpdf("LienTuc.pdf", 3, toc=[[1, "Chapter 1", 1],
                                       [1, "Chapter 2", 2]])
check("sach lien tuc khong canh bao",
      BK.check_continuity([ok_book])["issues"] == [],
      str(BK.check_continuity([ok_book])))
# gop nhieu file: chuong 1 + chuong 3 (thieu 2 giua cac file)
f1 = mkpdf("Phan 1.pdf", 2, toc=[[1, "Chapter 1", 1]])
f3 = mkpdf("Phan 3.pdf", 2, toc=[[1, "Chapter 3", 1]])
cont2 = BK.check_continuity([f3, f1])
check("gop nhieu file canh bao thieu chuong giua cac file",
      any("Gộp nhiều file" in s and "Chương thiếu: 2" in s
          for s in cont2["issues"]), str(cont2["issues"]))
# ban xuat so goc: khop va lech
same = BK.compare_export(fig, fig)
check("ban xuat giong goc -> khop", same["ok"], str(same))
short = mkpdf("BanXuatThieu.pdf", 2)
diff = BK.compare_export(fig, short)
check("ban xuat thieu trang -> liet ke lech",
      not diff["ok"] and any("Số trang" in x["text"]
                             for x in diff["issues"]), str(diff))
wdiff = BK.compare_export(fig, wout)
print("COMPARE_WORD", wdiff)
check("so Word voi goc PDF ra so lieu do duoc",
      "paragraphs" in wdiff["out"] and "images" in wdiff["src"])

print(f"\n{len(passed)} passed, {len(failed)} failed: {failed}")
sys.exit(1 if failed else 0)
