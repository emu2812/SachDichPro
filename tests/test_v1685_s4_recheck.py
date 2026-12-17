"""S4a/S4b: kiem tra lai tang dan.
- audit_page voi src_cache cho ket qua GIONG HET khong cache (biet-tot
  va co-y-hong), nhanh hon khi audit lap lai cung trang (vong dung lai).
- Checker PASS ban tot, FAIL ban hong (mat doan / marker).
Kiem tren PC, PDF gia, khong mang.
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
from app.output_audit import audit_page  # noqa: E402

check("audit_page nhan src_cache", "src_cache" in audit_page.__code__.co_varnames)

tmp = tempfile.mkdtemp(prefix="s4_")
srcp = os.path.join(tmp, "src.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
for j in range(30):
    pg.insert_text((60, 70 + j * 24),
                   f"Line {j+1} immunology clinical dose 500 mg every "
                   f"8 hours patients infection treatment response.",
                   fontsize=11)
# hinh: o mau dac de kiem pixel
pg.draw_rect(fitz.Rect(60, 800 - 60, 300, 800), color=(0, 0, 1),
             fill=(0.2, 0.4, 0.9), width=1)
doc.save(srcp)
doc.close()


def sig(errs):
    return sorted((e["code"], e.get("page")) for e in errs)


src = fitz.open(srcp)
dst = fitz.open(srcp)
e0, w0 = audit_page(src[0], dst[0], 0, all_overlaps=True)
check("biet-tot 0 loi", e0 == [], str(e0[:2]))
cache = {}
e1, w1 = audit_page(src[0], dst[0], 0, all_overlaps=True, src_cache=cache)
check("cache ket qua giong het biet-tot", sig(e1) == sig(e0))
check("cache co du lieu phia goc", len(cache) >= 3, str(sorted(cache)))

# co-y-hong: xoa 5 dong + marker
bad = fitz.open(srcp)
bp = bad[0]
bp.add_redact_annot(fitz.Rect(40, 60, 555, 190))
bp.apply_redactions()
bp.insert_text((60, 820), "__SD1__", fontsize=11)
eb0, _ = audit_page(src[0], bad[0], 0, all_overlaps=True)
check("co-y-hong bi bat (mat doan/marker)", len(eb0) > 0
      and any(e["code"] in ("E-LOST-BLOCK", "E-MARKER") for e in eb0),
      str(sig(eb0)))
cache2 = {}
eb1, _ = audit_page(src[0], bad[0], 0, all_overlaps=True, src_cache=cache2)
eb2, _ = audit_page(src[0], bad[0], 0, all_overlaps=True, src_cache=cache2)
check("cache ket qua giong het co-y-hong", sig(eb1) == sig(eb0) == sig(eb2),
      f"{sig(eb0)} vs {sig(eb1)}")

# toc do audit lap lai (vong dung lai): khong cache vs cache dung lai
N = 6
t0 = time.time()
for _ in range(N):
    audit_page(src[0], bad[0], 0, all_overlaps=True)
t_nocache = time.time() - t0
cache3 = {}
audit_page(src[0], bad[0], 0, all_overlaps=True, src_cache=cache3)
t0 = time.time()
for _ in range(N):
    audit_page(src[0], bad[0], 0, all_overlaps=True, src_cache=cache3)
t_cache = time.time() - t0
print(f"TIME audit x{N} nocache={t_nocache:.2f}s cache={t_cache:.2f}s")
check("audit lap lai voi cache nhanh hon", t_cache < t_nocache,
      f"nocache={t_nocache:.2f} cache={t_cache:.2f}")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
