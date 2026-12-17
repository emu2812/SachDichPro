"""Sua kiem toan dem 16/12 (lane B): 3 MAJOR + MINOR re.
- Ngan sach ngay cham truoc 07:00 -> hen 07:00 sang nay, khong +24 gio.
- Ca phien+ngay cung vuot -> kind=day; cap phien khong bo qua tran ngay.
- after_page luc dang cho khong quyet dinh lai; poll truoc gio khong huy hen.
- Van tay S6 bat khung che chu / trang-tren-trang / doi co chu; cau truc
  muc luc lech bi bat E-TOC.
Kiem tren PC, dong ho gia + PDF gia, khong mang.
"""
import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import volume_budget as vb  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


def epoch(y, mo, d, h, mi=0):
    return datetime.datetime(y, mo, d, h, mi).timestamp()


# MAJOR-1: cham ngay 02:00 -> 07:00 cung ngay
for h, mi, exp_day in [(0, 30, 17), (2, 0, 17), (6, 59, 17), (7, 1, 18), (23, 59, 18)]:
    t = epoch(2026, 12, 17, h, mi)
    g = vb.BudgetGate({}, clock=lambda t=t: t)
    dec = g.after_page(10, 100, session_chars=10, day_chars=260_000)
    exp = epoch(2026, 12, exp_day, 7, 0)
    check(f"ngay cham {h:02d}:{mi:02d} hen 07:00 ngay {exp_day}",
          dec and dec["kind"] == "day" and dec["resume_at"] == exp,
          str(dec))

# MAJOR-2: ca hai cung vuot -> day; cap phien khong dat day-override
t = epoch(2026, 12, 17, 10, 0)
g = vb.BudgetGate({}, clock=lambda: t)
dec = g.after_page(10, 100, session_chars=260_000, day_chars=260_000)
check("ca phien+ngay vuot -> kind=day", dec and dec["kind"] == "day", str(dec))
g2 = vb.BudgetGate({}, clock=lambda: t)
dec2 = g2.after_page(10, 100, session_chars=100_500, day_chars=100_500)
check("chi phien vuot -> kind=session", dec2 and dec2["kind"] == "session")
g2.auto_continue()
dec3 = g2.after_page(20, 100, session_chars=150_000, day_chars=260_000)
check("cap phien khong bo qua tran ngay", dec3 and dec3["kind"] == "day", str(dec3))

# MINOR-3: after_page luc dang cho khong ghi de quyet dinh
g3 = vb.BudgetGate({}, clock=lambda: t)
d1 = g3.after_page(10, 100, session_chars=100_500, day_chars=100_500)
d2 = g3.after_page(11, 100, session_chars=200_000, day_chars=200_000)
check("after_page luc cho tra None, giu quyet dinh cu",
      d2 is None and g3.last_decision is d1)

# MINOR-4: poll truoc gio paused=False khong huy hen
s = vb.BudgetResumeScheduler()
s.arm(t + 3600, "session")
check("poll truoc gio khong huy hen",
      s.poll(t, waiting=True, paused=False, stopped=False) is False and s.armed)
check("toi gio + paused -> ban dung 1 lan",
      s.poll(t + 3600, waiting=True, paused=True, stopped=False) is True
      and not s.armed)

# MAJOR-3: van tay S6 + E-TOC
try:
    import pymupdf as fitz
except ImportError:
    import fitz
from app.output_audit import _page_fingerprint, audit_layout_pdf  # noqa: E402

tmp = tempfile.mkdtemp(prefix="nightfix_")
src = os.path.join(tmp, "src.pdf")
doc = fitz.open()
for i in range(3):
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((60, 100), f"Page {i+1} immunology dose 500 mg every 8 hours.",
                   fontsize=11)
    pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
doc.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 3]])
doc.save(src)
doc.close()


def variant(name, mutate):
    p = os.path.join(tmp, name)
    d = fitz.open(src)
    mutate(d)
    d.save(p)
    d.close()
    return p


same = variant("same.pdf", lambda d: None)
res = audit_layout_pdf(src, same, untouched_pages={0, 1, 2})
check("biet-tot S6 bo qua 3/3, 0 loi",
      res["ok"] and res["stats"].get("pages_skipped_untouched") == 3, str(res["errors"][:2]))

cover = variant("cover.pdf", lambda d: d[0].draw_rect(
    fitz.Rect(40, 70, 555, 140), color=(0, 0, 0), fill=(0, 0, 0)))
check("khung dac che chu -> van tay lech",
      _page_fingerprint(fitz.open(src)[0]) != _page_fingerprint(fitz.open(cover)[0]))

white = os.path.join(tmp, "white.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_text((60, 100), "Page 1 immunology dose 500 mg every 8 hours.",
               fontsize=11, color=(1, 1, 1))
pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
for i in (2, 3):
    pg = d.new_page(width=595, height=842)
    pg.insert_text((60, 100), f"Page {i} immunology dose 500 mg every 8 hours.",
                   fontsize=11)
    pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
d.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 3]])
d.save(white)
d.close()
check("trang-tren-trang -> van tay lech",
      _page_fingerprint(fitz.open(src)[0]) != _page_fingerprint(fitz.open(white)[0]))

big = os.path.join(tmp, "big.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_text((60, 100), "Page 1 immunology dose 500 mg every 8 hours.", fontsize=22)
pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
for i in (2, 3):
    pg = d.new_page(width=595, height=842)
    pg.insert_text((60, 100), f"Page {i} immunology dose 500 mg every 8 hours.",
                   fontsize=11)
    pg.draw_rect(fitz.Rect(60, 740, 260, 800), color=(0, 0, 1), width=1.5)
d.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 3]])
d.save(big)
d.close()
check("doi co chu 11->22 -> van tay lech",
      _page_fingerprint(fitz.open(src)[0]) != _page_fingerprint(fitz.open(big)[0]))

toc_bad = variant("toc.pdf", lambda d: d.set_toc(
    [[1, "Chapter 1", 1], [1, "Chapter 2", 2]]))
res = audit_layout_pdf(src, toc_bad, untouched_pages={0, 1, 2})
check("muc luc lech trang dich -> E-TOC",
      any(e["code"] == "E-TOC" for e in res["errors"]), str(res["errors"][:2]))

toc_vi = variant("tocvi.pdf", lambda d: d.set_toc(
    [[1, "Chuong 1", 1], [1, "Chuong 2", 3]]))
res = audit_layout_pdf(src, toc_vi, untouched_pages={0, 1, 2})
check("muc luc dich tieu de, cau truc giu -> khong E-TOC",
      res["ok"], str(res["errors"][:2]))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
