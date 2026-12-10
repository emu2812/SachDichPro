# C6-PDF (ALL-9 2026-12-10): trang scan PDF trong 1 dot chi doc OCR 1 lan (dich + xuat dung chung ket qua).
# PC d12f2P (srcP, G5_p4.pdf): OCR ca trang 2 lan (08:10:11-08:12:37 luc dich, 08:14:58-08:17:08 luc xuat).
# Kiem: (1) ocr_engine co memo_clear + trong reuse_scope trang da doc tra ban sao (khong goi _ocr_page_core lan 2);
# (2) dot bam tay moi xoa ket qua cu (dich lai = doc lai); (3) gui._start_job mo reuse_scope truoc khi chay dot
# va xoa memo khi dot moi (khong phai tu dich tiep).
import os, sys, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, ROOT)
R = []
def ok(name, cond, info=""):
    R.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name + (" " + str(info) if info else ""))

from app import ocr_engine as oe
from app import ocr_lens as ol

import tempfile
_tf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False); _tf.write(b"%PDF-1.4 x"); _tf.close(); PDF = _tf.name
class Img:
    size = (100, 200)

calls = [0]
def fake_core(img, src, st, tc=None, progress=None):
    calls[0] += 1
    return {"text": "x%d" % calls[0], "avg_conf": 90, "low_conf_words": [], "warnings": [], "engine": "t"}
oe._ocr_page_core = fake_core
st = {"ocr_dpi": 300, "ocr_reader": "lens_only"}
oe.memo_clear()
with ol.page_key((PDF, 0)):
    r1 = oe.ocr_page(Img(), "vi", st, "C:/t/tesseract.exe")
ok("C1 first read runs OCR", calls[0] == 1)
with oe.reuse_scope():
    with ol.page_key((PDF, 0)):
        r2 = oe.ocr_page(Img(), "vi", st, "C:/t/tesseract.exe")
ok("C2 export in scope reuses (no 2nd OCR)", calls[0] == 1 and r2["text"] == r1["text"], calls[0])
r2["text"] = "changed"
with oe.reuse_scope():
    with ol.page_key((PDF, 0)):
        r3 = oe.ocr_page(Img(), "vi", st, "C:/t/tesseract.exe")
ok("C3 reuse returns a copy (caller edits do not leak)", r3["text"] == "x1")
with oe.reuse_scope():
    with ol.page_key((PDF, 0)):
        oe.ocr_page(Img(), "vi", dict(st, ocr_dpi=400), "C:/t/tesseract.exe")
ok("C4 different OCR setting -> reads again", calls[0] == 2, calls[0])
oe.memo_clear()
with oe.reuse_scope():
    with ol.page_key((PDF, 0)):
        oe.ocr_page(Img(), "vi", st, "C:/t/tesseract.exe")
ok("C5 after memo_clear (new manual job) -> reads again", calls[0] == 3, calls[0])
with ol.page_key((PDF, 0)):
    oe.ocr_page(Img(), "vi", st, "C:/t/tesseract.exe")
ok("C6 outside scope -> reads (old behaviour)", calls[0] == 4, calls[0])

src = open(os.path.join(ROOT, "app", "gui.py"), encoding="utf-8").read()
i = src.index("    def _start_job(self, resume=False"); j = src.index("\n    def ", i + 10); body = src[i:j]
ok("G1 _start_job opens reuse_scope before job thread", body.find("self._begin_ocr_reuse()") != -1 and
   body.find("self._begin_ocr_reuse()") < body.find("self.job_thread.start()"))
k = body.find("if not resume:")
ok("G2 new manual job clears OCR memo", k != -1 and "_memo_clear()" in body[k:k + 900])
n = sum(1 for _, c in R if c)
print("RESULT %d/%d" % (n, len(R)))
sys.exit(0 if n == len(R) else 1)
