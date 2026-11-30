"""HARDEN G5 (v1.6.7): kiem cho trong dia TRUOC khi dich + don file tam cua app.

Chay: python tests/test_disk_budget.py -> "PASSED n/m"
"""

import os
import sys
import time
from collections import namedtuple
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import pymupdf as fitz  # noqa: E402

from app import config  # noqa: E402
from app import disk_budget as DB  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.pdf_tools import PDFError  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

PASSED = 0
TOTAL = 0
FAILS = []
VI = "ạảấầậắằặẹẻếềệịọỏốồộớờợụủứừựđĐ"


def check(name, cond, detail=""):
    global PASSED, TOTAL
    TOTAL += 1
    if cond:
        PASSED += 1
        print("ok  ", name)
    else:
        FAILS.append(name)
        print("FAIL", name, str(detail)[:300])


TMP = os.path.join(_isolate.ROOT, "disk")
os.makedirs(TMP, exist_ok=True)
DU = namedtuple("DU", "total used free")
GIB = DB.GIB

print("== A. uoc luong ==")
e1 = DB.estimate(300, 150 * 1024 * 1024)
e2 = DB.estimate(300, 150 * 1024 * 1024, best=True)
e3 = DB.estimate(300, 150 * 1024 * 1024, dual=True)
check("A1 uoc luong > 0, tang theo so trang", e1["dst"] > DB.estimate(30, 15 * 1024 * 1024)["dst"] > 0, e1)
check("A2 Ky nhat can them cho du lieu (cache doc lai)", e2["data"] > e1["data"], (e1, e2))
check("A3 song ngu can them cho ban dich", e3["dst"] > e1["dst"], (e1, e3))
check("A4 co he so an toan >= 1.5", DB.SAFETY >= 1.5)

print("== B. thieu cho -> bao ro, khong bat dau ==")
with patch.object(DB.shutil, "disk_usage", lambda p: DU(100 * GIB, 99.8 * GIB, int(0.2 * GIB))):
    r = DB.check(TMP, TMP, e1)
check("B1 ok=False", r["ok"] is False, r)
check("B2 cau vi co dau + so GB", r["msg"] and any(c in r["msg"] for c in VI) and "GB" in r["msg"], r["msg"])
for lg in ("en", "fr"):
    o = W.for_user(r["msg"] or "", lg)
    tpl = o.replace(TMP, "")
    check(f"B3 cau {lg} dich duoc", o != r["msg"] and not any(c in tpl for c in VI), o)
check("B4 so byte thieu > 0", r["short"] > 0)
with patch.object(DB.shutil, "disk_usage", lambda p: DU(100 * GIB, 10 * GIB, 90 * GIB)):
    r = DB.check(TMP, TMP, e1)
check("B5 du cho -> ok, khong cau bao", r["ok"] and r["msg"] is None, r)


def _raise(p):
    raise OSError("no access")


with patch.object(DB.shutil, "disk_usage", _raise):
    r = DB.check(TMP, TMP, e1)
check("B6 khong doc duoc dung luong -> khong chan (unknown), fail mem", r["ok"] and r["unknown"], r)
check("B7 thu muc chua ton tai -> do o cha", DB.free_bytes(os.path.join(TMP, "a", "b", "c")) is not None)

print("== C. translate_pdf_layout: thieu cho -> tu choi TRUOC khi dich, khong tao file ==")
src = os.path.join(TMP, "book.pdf")
d = fitz.open()
for i in range(3):
    d.new_page().insert_text((72, 100), f"Heart failure page {i + 1}.", fontsize=12)
d.save(src)
d.close()


class FakeTr:
    calls = 0

    def translate_text(self, text, s, t, glossary=None, specialty="general"):
        FakeTr.calls += 1
        return "[VI] " + text

    def translate_paragraph(self, text, s, t, glossary=None, specialty="general"):
        return self.translate_text(text, s, t, glossary, specialty)


OPTS = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}
out = os.path.join(TMP, "book-vi.pdf")
with patch.object(DB.shutil, "disk_usage", lambda p: DU(100 * GIB, 99.9 * GIB, 1024)):
    try:
        translate_pdf_layout(src, out, FakeTr(), OPTS)
        err = None
    except PDFError as e:
        err = e
check("C1 raise PDFError", err is not None)
check("C2 cau co dau 'Ổ đĩa không đủ chỗ trống'", err is not None and "Ổ đĩa không đủ chỗ trống" in str(err), err)
check("C3 0 doan da gui dich", FakeTr.calls == 0, FakeTr.calls)
check("C4 khong tao file dich / file tam", not [f for f in os.listdir(TMP) if f.startswith(("book-vi", ".book-vi"))],
      os.listdir(TMP))
rep = translate_pdf_layout(src, out, FakeTr(), OPTS)
check("C5 du cho -> dich binh thuong", os.path.isfile(out) and rep["translated_blocks"] >= 3)

print("== D. don file tam cua app, khong dung file user ==")
DD = os.path.join(TMP, "clean")
os.makedirs(DD, exist_ok=True)
app_tmp = [".Sach y-vi.pdf.tmp", "Sach y-vi.pdf.part", ".Sach y-vi.pdf.tmp.part", "Sach y-vi.pdf.enc.tmp", ".sachdich-export-ab12.tmp",
           ".sachdich-x9.tmp"]
user = ["Sach y.pdf", "ghi chu.tmp", "Sach y-vi.pdf", "luan van.docx", "data.part", ".hidden.txt"]
for n in app_tmp + user:
    with open(os.path.join(DD, n), "wb") as f:
        f.write(b"x" * 1000)
old = time.time() - 3600
for n in app_tmp + user:
    os.utime(os.path.join(DD, n), (old, old))
with open(os.path.join(DD, ".dang-ghi-vi.pdf.tmp"), "wb") as f:  # vua ghi -> giu
    f.write(b"y")
n, b = DB.cleanup_job_temp([DD, os.path.join(TMP, "khong-co")])
left = set(os.listdir(DD))
check("D1 xoa dung 6 file tam cua app (ca .pdf.tmp.part that do G5)", n == 6 and b == 6000 and not (set(app_tmp) & left), (n, b, left))
check("D2 KHONG dung file nao cua user", set(user) <= left, left)
check("D3 file tam vua ghi (< 60 s) duoc giu", ".dang-ghi-vi.pdf.tmp" in left)
m = W.wmsg("disk_cleaned", n=n, mb=f"{b / 1048576:.1f}")
check("D4 cau bao don co dau + en", any(c in m for c in VI) and W.for_user(m, "en") != m, m)
check("D5 data dir mac dinh la config.BASE_DIR", os.path.isdir(config.BASE_DIR))

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    print("FAILS:", FAILS)
sys.exit(0 if PASSED == TOTAL else 1)
