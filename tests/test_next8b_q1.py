"""V168-NEXT-8b Q1: chu Lens (conf 95) bi LUAT danh dau Hy Lap->Latin (flag_greek) PHAI to vang tren trang scan.
Ca THAT G5 p2 (Chi Lens): "Bệnh còn có tên gọi: không có y globulin huyết xuất hiện muộn" ('y' = γ) - truoc: KHONG vang.
Goi ham THAT ocr_vlm.flag_standard + pdf_translate.overlay_ocr_page + _apply_flag_marks.
  Q1a dong co 'y globulin' (Lens conf 95, flag_greek) -> highlight
  Q1b doi chung: dong Lens conf 95 khong co luat nao -> khong danh dau
  Q1d 'By' (=Bγ) trang vi -> vang; Q1e 'By contrast' trang en -> khong
  Q1c doi chung: 'y' la tu tieng Viet that ("y học") -> khong flag_greek -> khong vang
Chay: python tests/test_next8b_q1.py ; SD_SRC=<cay cu> -> FAIL Q1a."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
ROOT = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import collections, fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from app import pdf_translate as P, ocr_vlm  # noqa: E402
F = []


def ck(n, c, i=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{i}]")); c or F.append(n)


class Tr:
    offline_count = 0; last_was_offline = False; last_failed_paragraphs = 0; last_failed_chars = 0; stats = {}; settings = {}
    def translate_paragraph(self, t, s, d, glossary=None, specialty="general"): return "EN " + t
    def translate_text(self, t, s, d, glossary=None, specialty="general", progress=None): return "EN " + t
    def translate_batch(self, ts, s, d, glossary=None, specialty="general", progress=None): return ["EN " + t for t in ts]


lines = [("Bệnh còn có tên gọi: không có y globulin huyết xuất hiện muộn", (60, 60, 1100, 110)),
         ("Theo dõi hằng tuần ở bệnh viện tỉnh", (60, 220, 1100, 270)),
         ("Sinh viên y học năm thứ ba học môn này", (60, 380, 1100, 430)),
         ("By (tế bào B sản xuất IgG), dẫn đến sự thiếu hụt", (60, 500, 1100, 550))]
img = Image.new("RGB", (1200, 640), "white"); dr = ImageDraw.Draw(img)
blocks = []
for t, bb in lines:
    dr.text((bb[0], bb[1]), t, fill="black")
    blocks.append({"text": t, "bbox": list(bb), "conf": 95.0, "words": [{"text": w, "conf": 95.0} for w in t.split()],
                   "line_h": 50, "ocr_by": "lens"})
low = list(ocr_vlm.flag_standard(blocks, "vi") or [])
print("flag_standard ->", low)
doc = fitz.open(); page = doc.new_page(width=600, height=320)
rep = {"warnings": [], "failure_reasons": collections.Counter(), "translated_blocks": 0, "skipped_blocks": 0}
opts = {"src_lang": "vi", "dst_lang": "en", "_low_words": low}
P.overlay_ocr_page(page, img, blocks, Tr(), opts, rep, 0)
getattr(P, "_apply_flag_marks", lambda *a: 0)(page, rep, 0)
an = [(a.type[1], a.rect) for a in page.annots()]


def at(i):
    bb = lines[i][1]; r = fitz.Rect(bb[0] / 2, bb[1] / 2, bb[2] / 2, bb[3] / 2)
    return [t for t, rr in an if rr.intersects(r)]


ck("Q1a 'y globulin' (Lens 95, flag_greek) -> highlight", "Highlight" in at(0), at(0))
ck("Q1b dong Lens chac -> khong danh dau", not at(1), at(1))
ck("Q1c 'y học' (tu that) -> khong vang", not at(2), at(2))
ck("Q1d 'By (tế bào B' (Bγ, Lens) trang vi -> highlight", "Highlight" in at(3), at(3))
# doi chung: trang tieng Anh 'By contrast' -> khong vang
img2 = Image.new("RGB", (1200, 200), "white"); ImageDraw.Draw(img2).text((60, 60), "By contrast the cells", fill="black")
b2 = [{"text": "By contrast the cells divide slowly", "bbox": [60, 60, 1100, 110], "conf": 95.0, "line_h": 50,
       "words": [{"text": w, "conf": 95.0} for w in "By contrast the cells divide slowly".split()]}]
pg2 = doc.new_page(width=600, height=100)
rep2 = {"warnings": [], "failure_reasons": collections.Counter(), "translated_blocks": 0, "skipped_blocks": 0}
P.overlay_ocr_page(pg2, img2, b2, Tr(), {"src_lang": "en", "dst_lang": "vi", "_low_words": []}, rep2, 1)
getattr(P, "_apply_flag_marks", lambda *a: 0)(pg2, rep2, 1)
ck("Q1e doi chung tieng Anh 'By contrast' -> khong vang", not [a for a in pg2.annots() if a.type[1] == "Highlight"])
print(f"TONG | FAIL {len(F)}"); sys.exit(1 if F else 0)
