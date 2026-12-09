"""1.6.8.2 E1-OUT (PC 2026-12-10, G4_p4 'Case 9.7 Minimal-change nephropathy'): _solid_dark_patch (§20.6) chen anh vá
voi keep_proportion mac dinh True -> pixmap 300 dpi lam tron, ty le khac khung -> anh bi THU NHO + dat giua, mep chu
TRANG goc lo 1.7-3.2 pt hai ben (trai luat 'chu goc khong bao gio lo ra').
Dung: anh vá phu DUNG khung chu.
  P1..P3: 3 khung nen toi / chu trang co ty le kho (dai, mong, le) -> sau vá, cot diem anh sat MEP trai/phai va hang
          sat mep tren/duoi trong khung deu VANG (khong con diem nen toi / trang goc)
Chay: python tests/test_v1682_solidpatch.py -> "PASSED n/m".  SD_SRC=<cay cu> -> FAIL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
import numpy as np  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def yellowish(px):
    r, g, b = (int(v) for v in px[:3])
    return r > 200 and g > 180 and b < 120


def edge_ok(page, R, inset=0.6):
    pm = page.get_pixmap(dpi=200, clip=R, alpha=False)
    a = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, pm.n)
    s = 200 / 72.0
    k = max(1, int(round(inset * s)))
    h, w = a.shape[:2]
    bad = 0
    tot = 0
    for y in range(k, h - k, max(1, h // 12)):
        for x in (k, w - 1 - k):
            tot += 1
            bad += 0 if yellowish(a[y, x]) else 1
    for x in range(k, w - k, max(1, w // 20)):
        for y in (k, h - 1 - k):
            tot += 1
            bad += 0 if yellowish(a[y, x]) else 1
    return bad, tot


def main():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    rects = [fitz.Rect(94.78, 100.0, 283.64, 112.7), fitz.Rect(389.85, 200.0, 451.9, 211.3),
             fitz.Rect(50.3, 300.1, 77.7, 341.9)]
    for R in rects:
        page.draw_rect(R, color=None, fill=(0.55, 0.1, 0.1))
        page.insert_textbox(R, "Case 9.7 Minimal", fontsize=8, color=(1, 1, 1))
    for i, R in enumerate(rects, 1):
        ok = PT._solid_dark_patch(page, R)
        bad, tot = edge_ok(page, R)
        check(f"P{i} vá phu dung khung {tuple(round(v, 1) for v in R)}", ok and bad == 0, f"ok={ok} bad={bad}/{tot}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
