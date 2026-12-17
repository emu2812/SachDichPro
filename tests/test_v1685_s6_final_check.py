"""S6: kiem cuoi tai dung bang chung tung trang.
- Trang ngoai khoang chep nguyen: chi so van tay re, bo audit day du.
- Trang ngoai khoang bi sua len (mat doan): van tay lech -> audit day
  du -> bat loi. Biet-tot PASS, co-y-hong FAIL dung ma.
Kiem tren PC, PDF gia tao bang fitz, khong mang.
"""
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


try:
    import pymupdf as fitz
except ImportError:
    import fitz
from app.output_audit import audit_layout_pdf  # noqa: E402

check("audit_layout_pdf nhan untouched_pages",
      "untouched_pages" in audit_layout_pdf.__code__.co_varnames)

tmp = tempfile.mkdtemp(prefix="s6_")
src = os.path.join(tmp, "src.pdf")
doc = fitz.open()
for i in range(60):
    pg = doc.new_page(width=595, height=842)
    for j in range(18):
        pg.insert_text((60, 80 + j * 36),
                       f"Page {i+1} line {j+1} immunology dose 500 mg "
                       f"every 8 hours in patients with infection.",
                       fontsize=11)
    pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
doc.save(src)
doc.close()

# biet-tot: dst = ban chep nguyen xi
dst = os.path.join(tmp, "dst.pdf")
d = fitz.open(src)
d.save(dst)
d.close()

t0 = time.time()
full = audit_layout_pdf(src, dst)
t_full = time.time() - t0
check("biet-tot audit day du 0 loi", full["ok"], str(full["errors"][:2]))

t0 = time.time()
fast = audit_layout_pdf(src, dst, untouched_pages=set(range(60)))
t_fast = time.time() - t0
check("biet-tot S6 0 loi", fast["ok"], str(fast["errors"][:2]))
check("S6 bo qua du 60 trang nguyen xi",
      fast["stats"].get("pages_skipped_untouched") == 60, str(fast["stats"]))
check("S6 khong audit lai trang nao",
      fast["stats"].get("pages_untouched_rechecked") == 0)
print(f"TIME full={t_full:.2f}s s6={t_fast:.2f}s ratio={t_fast/max(t_full,1e-9):.2f}")
check("S6 nhanh hon audit day du", t_fast < t_full,
      f"full={t_full:.2f} s6={t_fast:.2f}")

# co-y-hong: xoa chu trang 30 (ngoai khoang) bang khung trang
bad = os.path.join(tmp, "bad.pdf")
d = fitz.open(src)
pg = d[29]
pg.add_redact_annot(fitz.Rect(40, 40, 555, 720))
pg.apply_redactions()
d.save(bad)
d.close()
res = audit_layout_pdf(src, bad, untouched_pages=set(range(60)))
check("trang sua len bi audit lai", res["stats"].get(
    "pages_untouched_rechecked") == 1, str(res["stats"]))
check("trang sua len bi bat loi", not res["ok"] and any(
    e.get("page") == 30 for e in res["errors"]), str(res["errors"][:3]))
print("BAD_ERRORS:", [(e["code"], e.get("page")) for e in res["errors"]])

# thieu trang van bat E-PAGE-COUNT ke ca S6
short = os.path.join(tmp, "short.pdf")
d = fitz.open(src)
d.delete_page(59)
d.save(short)
d.close()
res2 = audit_layout_pdf(src, short, untouched_pages=set(range(59)))
check("thieu trang bat E-PAGE-COUNT", any(
    e["code"] == "E-PAGE-COUNT" for e in res2["errors"]))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
