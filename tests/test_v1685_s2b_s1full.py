"""S2-b + S1-full (1.6.8.5): cua so doan thieu xuyen trang/hinh/muc luc +
phat hien doan phu trong pha dich tieu thu vao TM ben.

Kiem tren PC HHPC-PC, Google gia dem luot goi, OCR gia, khong mang that.
- Liet ke chung needed_segments == tap thuc gui; doan cache khong gui lai.
- Gom cua so: it luot goi hon, ky tu/luot cao hon, dau ra tung doan giong het.
- Consume -> Translator moi cung TM + cache_only: 0 luot goi.
- enumerate_lines (hinh) == tap redraw thuc dich; OCR 1 lan nho memo.
- PDF that (fixture dung tai cho): muc luc + chu trong hinh dich som 1 lo,
  pha ghi ve hinh 0 luot goi moi.
- Office: liet ke dong chu moi hinh media.
"""
import io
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
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


from app import google_batch as GBt  # noqa: E402
from app import translator as T  # noqa: E402

NOPACE = GBt.RequestPace(sleep=lambda _s: None)


def line_by_line(text):
    return "\n".join(f"vi:{ln}" if ln.strip() else ln for ln in text.split("\n"))


class Worker:
    calls = []

    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        Worker.calls.append(text)
        return line_by_line(text)

    def is_open(self):
        return self.alive

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk(tm_path=None):
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    tm = T.TranslationMemory(tm_path or os.path.join(tempfile.mkdtemp(), "tm.db"))
    tr = T.Translator(st, tm=tm, browser_client_factory=Worker)
    tr._browser_unavailable = False
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=NOPACE)
    return tr


def sent_segments():
    segs = []
    for c in Worker.calls:
        segs.extend(s for s in c.split("\n\n") if s.strip())
    return segs


# ---- A: liet ke chung == tap thuc gui, cache khong gui lai ----
tr = mk()
paras = [f"The antibody binds antigen number {i} in the serum sample today."
         for i in range(10)]
tr.tm.put(paras[0], "DA CO 0", "en", "vi", "general", None, False, "google")
tr.tm.put(paras[1], "DA CO 1", "en", "vi", "general", None, False, "google")
mix = paras + [paras[2], "", "   ", "500 mg"]
need = tr.needed_segments(mix, "en", "vi")
Worker.calls = []
tr.prefetch_google(mix, "en", "vi")
sent = sent_segments()
check("A1 needed == tap thuc gui (set)", set(need) == set(sent),
      f"need={sorted(need)} sent={sorted(sent)}")
check("A2 doan cache khong nam trong needed/gui",
      paras[0] not in need and paras[1] not in need
      and all(paras[0] not in c and paras[1] not in c for c in Worker.calls))
check("A3 needed khong trung lap (8 doan + '500 mg' van can gui nhu duong cu)",
      len(need) == len(set(need)) == 9, str(len(need)))
outs_a = [tr.translate_paragraph(p, "en", "vi") for p in paras]
check("A4 dich sau prefetch 0 luot moi", len(Worker.calls) == 1, str(len(Worker.calls)))
check("A5 needed sau khi dich = rong", tr.needed_segments(paras, "en", "vi") == [])

# ---- B: cua so xuyen trang/hinh/muc luc vs tung trang ----
pages = [[f"Figure label page {p} item {i} shows antibody binding to antigen "
          f"in serum sample {p}{i} with dose response curve measured daily."
          for i in range(4)] for p in range(6)]
toc = [f"Chapter {i} immune response mechanisms and regulation" for i in range(5)]
all_segs = [s for pg in pages for s in pg] + toc

t0 = time.time()
tr_base = mk()
Worker.calls = []
for pg in pages:
    tr_base.prefetch_google(pg, "en", "vi")
tr_base.prefetch_google(toc, "en", "vi")
base_calls = len(Worker.calls)
base_chars = sum(len(c) for c in Worker.calls)
base_out = [tr_base.translate_paragraph(s, "en", "vi") for s in all_segs]
base_secs = time.time() - t0

t0 = time.time()
tm_path = os.path.join(tempfile.mkdtemp(), "tm.db")
tr_win = mk(tm_path)
Worker.calls = []
for pg in pages:
    tr_win.window_queue(pg, "en", "vi", flush_chars=10 ** 9)
tr_win.window_queue(toc, "en", "vi", flush_chars=10 ** 9)
queued = len(tr_win._miss_window)
consumed = tr_win.window_consume()
win_calls = len(Worker.calls)
win_chars = sum(len(c) for c in Worker.calls)
win_out = [tr_win.translate_paragraph(s, "en", "vi") for s in all_segs]
win_secs = time.time() - t0
print(f"BASE calls={base_calls} chars={base_chars} chars/call={base_chars // max(1, base_calls)} secs={base_secs:.2f}")
print(f"WIN  calls={win_calls} chars={win_chars} chars/call={win_chars // max(1, win_calls)} secs={win_secs:.2f} queued={queued} consumed={consumed}")
check("B1 cua so gom du moi doan thieu", queued == len(all_segs), f"{queued}/{len(all_segs)}")
check("B2 cua so it luot goi hon tung trang", win_calls < base_calls,
      f"{win_calls} vs {base_calls}")
check("B3 ky tu/luot cua so cao hon",
      win_chars / max(1, win_calls) > base_chars / max(1, base_calls))
check("B4 dau ra tung doan giong het duong cu", win_out == base_out)
check("B5 tap gui cua so == tap can (set)", set(sent_segments()) == set(all_segs))

# ---- C: consume ben: Translator moi + cache_only 0 luot ----
tr_new = mk(tm_path)
Worker.calls = []
out_new = [tr_new.translate_paragraph(s, "en", "vi") for s in all_segs]
check("C1 mo lai app (TM ben) 0 luot goi, dau ra giong het",
      Worker.calls == [] and out_new == base_out, str(len(Worker.calls)))
with tr_new.cache_only():
    out_co = [tr_new.translate_paragraph(s, "en", "vi") for s in all_segs]
    q = tr_new.window_queue(["A brand new segment never translated before today."],
                            "en", "vi")
check("C2 cache_only (xuat phan da dich/doi dinh dang) 0 luot, khong gom",
      Worker.calls == [] and out_co == base_out and q == 0)
check("C3 needed sau consume = rong", tr_new.needed_segments(all_segs, "en", "vi") == [])

# ---- D: enumerate_lines == tap redraw dich; OCR memo 1 lan ----
from PIL import Image, ImageDraw  # noqa: E402
from app import picture_text as PX  # noqa: E402

img = Image.new("RGB", (900, 420), (255, 255, 255))
dr = ImageDraw.Draw(img)
texts = [f"Antibody level {i} in serum" for i in range(6)]
lines = []
for i, t in enumerate(texts):
    y = 30 + i * 60
    dr.text((40, y), t, fill=(0, 0, 0))
    lines.append({"text": t, "bbox": (40, y, 560, y + 28),
                  "words": [(w, 99) for w in t.split()], "doubt": False})
buf = io.BytesIO()
img.save(buf, "PNG")
raw = buf.getvalue()

ocr_calls = {"n": 0}
_memo = {}


def fake_ocr(rgb, src, settings):
    key = (rgb.size, hash(rgb.tobytes()))
    if key not in _memo:
        ocr_calls["n"] += 1
        _memo[key] = [dict(L) for L in lines]
    return [dict(L) for L in _memo[key]]


PX.ocr_lines_checked = fake_ocr
enum = PX.enumerate_lines(raw, dst="vi", src="en", settings={"ocr_mode": "lens"})
translated = []


def tl(t):
    translated.append(t)
    return "Nhan " + t.split()[2] + " trong huyet thanh"


out_img, info = PX.redraw(raw, tl, dst="vi", src="en", settings={"ocr_mode": "lens"})
check("D1 enumerate == tap redraw thuc dich", enum == translated == texts,
      f"enum={enum} tr={translated}")
check("D2 OCR 1 lan cho liet ke + ve (memo)", ocr_calls["n"] == 1, str(ocr_calls))
check("D3 ve lai duoc, vang 0", out_img is not None and info.get("yellow") == 0, str(info))
enum2 = PX.enumerate_lines(raw, dst="vi", src="en", settings={"ocr_mode": "lens"})
check("D4 anh da ve (nho ben S1) enumerate = rong", enum2 == [], str(enum2))

# ---- E: PDF fixture: muc luc + chu trong hinh dich som, pha ghi 0 luot ----
import fitz  # noqa: E402
from app import pdf_translate as PT  # noqa: E402

pdf_path = os.path.join(tempfile.mkdtemp(), "book.pdf")
doc = fitz.open()
for p in range(3):
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), f"Chapter text page {p} about immune response "
                               f"and antibody production in patients.", fontsize=11)
    page.insert_image(fitz.Rect(72, 150, 472, 337), stream=raw)
doc.set_toc([[1, "Immune Response Basics", 1], [1, "Antibody Production", 2],
             [2, "Serum Levels", 3]])
doc.save(pdf_path)
doc.close()

opts = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general",
        "picture_text_redraw": True, "ocr_mode": "lens"}
titles = PT.enumerate_toc_titles(pdf_path)
check("E1 liet ke muc luc dung", titles == ["Immune Response Basics",
      "Antibody Production", "Serum Levels"], str(titles))
pic_lines = PT.enumerate_pdf_picture_lines(pdf_path, 0, opts)
check("E2 liet ke chu trong hinh trang PDF dung", pic_lines == texts, str(pic_lines))

tr_pdf = mk()
Worker.calls = []
tr_pdf.window_queue(pic_lines + titles, "en", "vi", flush_chars=10 ** 9)
tr_pdf.window_consume()
disc_calls = len(Worker.calls)
check("E3 discovery pha dich: 1 lo chung hinh+muc luc", disc_calls == 1,
      str(disc_calls))
# pha ghi: ve hinh tren ban sao trang + dich muc luc -> 0 luot moi
doc2 = fitz.open(pdf_path)
out_doc = fitz.open()
out_doc.insert_pdf(doc2, from_page=0, to_page=0)
report = {"warnings": []}
state = {"_src_doc": doc2, "_range_sel": None}
n_before = len(Worker.calls)
PT._redraw_pdf_pictures(out_doc[0], tr_pdf, opts, report, 0, state)
check("E4 pha ghi ve hinh 0 luot Google moi", len(Worker.calls) == n_before,
      f"{len(Worker.calls)} vs {n_before}")
check("E5 hinh da ve lai o pha ghi", report.get("pictures_redrawn", 0) >= 1, str(report))
toc_out = [tr_pdf.translate_paragraph(t, "en", "vi") for t in titles]
check("E6 muc luc pha ghi hit cache 0 luot", len(Worker.calls) == n_before
      and all(o.startswith("vi:") for o in toc_out))
doc2.close()
out_doc.close()

# ---- F: Office liet ke dong chu moi hinh media ----
import zipfile  # noqa: E402
from app import office as OFF  # noqa: E402

docx_path = os.path.join(tempfile.mkdtemp(), "f.docx")
img2 = Image.new("RGB", (700, 300), (255, 255, 255))
buf2 = io.BytesIO()
img2.save(buf2, "PNG")
with zipfile.ZipFile(docx_path, "w") as z:
    z.writestr("word/media/image1.png", raw)
    z.writestr("word/media/image2.png", buf2.getvalue())
    z.writestr("word/document.xml", "<x/>")
# fake OCR phan biet theo kich thuoc anh
lines2 = [{"text": "Dose response curve", "bbox": (40, 30, 500, 58),
           "words": [("Dose", 99), ("response", 99), ("curve", 99)], "doubt": False}]


def fake_ocr2(rgb, src, settings):
    return [dict(L) for L in (lines if rgb.size[0] == 900 else lines2)]


PX.ocr_lines_checked = fake_ocr2
# xoa nho ve lai cua anh 1 de enumerate lai duoc (khoa theo noi dung)
off_lines = OFF.enumerate_office_picture_lines(docx_path, opts)
check("F1 Office liet ke du dong chu 2 hinh (anh da ve thi bo qua)",
      set(off_lines) <= set(texts + ["Dose response curve"])
      and "Dose response curve" in off_lines, str(off_lines))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
