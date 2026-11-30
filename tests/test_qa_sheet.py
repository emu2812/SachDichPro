"""Nhom D - A-31 QA contact sheet (render de kiem tra bang mat).

Chay:  python tests/test_qa_sheet.py   (khong can mang)
Moi check tra ve pass/fail; chay het in "PASSED x/y".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import fitz
from PIL import Image

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from qa_contact_sheet import (
    QA_CHECKLIST,
    make_contact_sheet,
    pick_pages,
)

TMP = tempfile.mkdtemp(prefix="qa-sheet-test-")


def _book5(name):
    """PDF 5 trang: 1 van xuoi, 2 bang, 3 cong thuc, 4 xoay 90, 5 van xuoi."""
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv"
    )
    p2 = doc.new_page(width=595, height=842)
    for x in (40, 200, 360):
        p2.draw_line((x, 100), (x, 160))
    for y in (100, 130, 160):
        p2.draw_line((40, y), (360, y))
    for t, x, y in [
        ("Drug", 45, 122),
        ("Dose", 205, 122),
        ("Metformin", 45, 152),
        ("850 mg", 205, 152),
    ]:
        p2.insert_text((x, y), t, fontsize=11, fontname="helv")
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((40, 80), "Energy: E = mc2 \u00b1 5 \u00d7 10.", fontsize=11, fontname="helv")
    p4 = doc.new_page(width=595, height=842)
    p4.insert_text((40, 80), "This page is rotated ninety degrees.", fontsize=11, fontname="helv")
    p4.set_rotation(90)
    p5 = doc.new_page(width=595, height=842)
    p5.insert_text((40, 80), "The treatment continues for six weeks.", fontsize=11, fontname="helv")
    path = os.path.join(TMP, name)
    doc.save(path)
    doc.close()
    return path


src = _book5("src5.pdf")
dst = os.path.join(TMP, "dst5.pdf")
doc = fitz.open(src)
doc.save(dst)
doc.close()

# ------------------------------------------------------------------ chon trang
picked = pick_pages(src)
nums = [p for p, _ in picked]
check("pick: du dau/giua/cuoi (1, 3, 5)", 1 in nums and 3 in nums and 5 in nums, str(nums))
reasons = dict(picked)
check(
    "pick: trang bang duoc chon kem ly do",
    2 in reasons and "bang" in reasons[2],
    str(reasons.get(2)),
)
check(
    "pick: trang cong thuc duoc chon kem ly do",
    3 in reasons and "cong thuc" in reasons[3],
    str(reasons.get(3)),
)
check(
    "pick: trang xoay duoc chon kem ly do",
    4 in reasons and any("xoay" in r for r in reasons[4]),
    str(reasons.get(4)),
)
check("pick: tong 5 trang", len(picked) == 5, str(nums))
check("pick: max_pages cat dung", len(pick_pages(src, max_pages=2)) == 2)

# ------------------------------------------------------------------ render
stats = make_contact_sheet(src, dst, out_dir=TMP, dpi=150)
check("sheet: tao file PNG", os.path.exists(stats["png"]))
check("sheet: tao file checklist", os.path.exists(stats["checklist"]))
img = Image.open(stats["png"])
check("sheet: rong = 2*420 + 3*10", img.width == 2 * 420 + 30, f"got {img.width}")
check(
    "sheet: cao > 0 va 5 hang",
    img.height > 1000 and stats["rows"] == 5,
    f"got {img.width}x{img.height} rows={stats['rows']}",
)
check("sheet: du 5 trang trong anh", stats["pages"] == [1, 2, 3, 4, 5], str(stats["pages"]))
with open(stats["checklist"], encoding="utf-8") as fh:
    cl = fh.read()
check("checklist: du 6 buoc", cl.count("[ ]") == 6, f"got {cl.count('[ ]')}")
check(
    "checklist: noi ro do nguoi danh dau, khong tu ket luan",
    "NGUOI" in cl and "khong tu ket luan" in cl,
)
check("checklist: dung so buoc trong code", len(QA_CHECKLIST) == 6)

# So trang lech: van render trang chung, khong crash.
dst3 = os.path.join(TMP, "dst3.pdf")
doc = fitz.open(src)
doc.select([0, 1, 2])
doc.save(dst3)
doc.close()
stats3 = make_contact_sheet(src, dst3, out_dir=TMP, dpi=72)
check("sheet: so trang lech van render 3 hang chung", stats3["rows"] == 3, f"got {stats3['rows']}")

# Sach that trong repo: chay duoc, khong crash.
real = os.path.join(os.path.dirname(__file__), "real", "real_book.pdf")
if os.path.exists(real):
    picked_real = pick_pages(real)
    check(
        "sheet: sach that chon duoc trang",
        len(picked_real) >= 1 and picked_real[0][0] == 1,
        str(picked_real),
    )
else:
    check("sheet: sach that chon duoc trang (file that khong co, bo qua)", True)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
