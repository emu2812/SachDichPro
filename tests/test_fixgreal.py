"""1.6.8.3 FIX-GREAL (G-REAL 2026-12-12 tren PC): 3 loi that, du lieu TU TAO (khong co chu sach).
A  - do hong hinh: chu dich viet tren NEN PHANG (khung mau) KHONG phai hong; chu de len NET HINH / o to trang VAN la hong.
B  - khoi XOAY co chi so tren/duoi (10^7) -> nhan ra (nguoi goi giu goc + vang); khoi xoay thuong -> khong.
C  - khoi ngan khong dau tren trang tieng Viet ("CLINICAL") -> khong phai tieng Viet; chu Viet (co/khong dau) -> giu cach cu.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402
from app.output_audit import _changed_px  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass
R = []


def ok(name, cond, info=""):
    R.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" | {info}"))


def page(extra=None):
    d = fitz.open()
    p = d.new_page(width=300, height=200)
    p.draw_rect(fitz.Rect(10, 10, 290, 190), color=None, fill=(0.78, 0.78, 0.87))  # nen tim phang
    for x in range(160, 280, 12):
        p.draw_line((x, 120), (x + 8, 180), color=(0, 0, 0), width=1.5)  # net hinh
    if extra:
        extra(p)
    return d


src = page()
cases = {
    "good_text_on_flat": (lambda p: p.insert_text((20, 40), "Ban dich viet tren nen phang", fontsize=10),
                          fitz.Rect(18, 28, 200, 44), False),
    "good_bold_text_on_flat": (lambda p: p.insert_text((20, 80), "TIEU DE DAM HHHH", fontsize=14, fontname="hebo"),
                               fitz.Rect(18, 66, 200, 84), False),
    "bad_text_on_lines": (lambda p: p.insert_text((160, 150), "CHU DE LEN NET HINH", fontsize=11),
                          fitz.Rect(158, 140, 290, 154), True),
    "bad_white_box_on_flat": (lambda p: p.draw_rect(fitz.Rect(20, 60, 140, 110), color=None, fill=(1, 1, 1)),
                              fitz.Rect(20, 60, 140, 110), True),
}
for k, (f, rect, bad) in cases.items():
    d = page(f)
    new = P._dnh_px_damage(src[0], d[0], rect, [])
    ok(f"A {k}", (new > 0) == bad, f"new={new}")
    # cung ket qua khi dung ban render chung cua ca vung loi (prep)
    pr = P._dnh_px_prep(src[0], d[0], fitz.Rect(10, 10, 290, 190))
    ok(f"A {k} prep", (P._dnh_px_damage(src[0], d[0], rect, [], pr) > 0) == bad)
    if not bad:  # do cu bao hong ca chu tren nen phang = loi tr.88 (bang chung bai kiem bat duoc loi cu)
        ok(f"A {k} old-measure-flags", (_changed_px(src[0], d[0], rect, []) or 0) > 0)


def blk(lines):
    return {"spans": [[{"text": t, "size": s} for t, s in ln] for ln in lines], "lines_dir": [(0, -1)]}


ok("B 10^7 superscript", P._rot_has_script(blk([[("Low (<10", 8.0), ("7", 5.3), (")", 8.0)]])))
ok("B Fc gamma RI a subscript", P._rot_has_script(blk([[("FcγRI", 8.0), ("a", 5.0)]])))
ok("B plain rotated", not P._rot_has_script(blk([[("NK cells, γδ", 8.0)], [("T-cells, some", 8.0)]])))
ok("B same size runs", not P._rot_has_script(blk([[("γ chain ", 8.0), ("ITAM", 8.0)]])))

for t in ("CLINICAL", "SEVENTH EDITION", "IMMUNOLOGY"):
    ok(f"C not-vi {t}", T._not_target_vi_short(t, "vi"))
for t in ("MIỄN DỊCH HỌC", "TRUNG TAM", "Bảng 3.1", "12"):
    ok(f"C vi/none {t}", not T._not_target_vi_short(t, "vi"))
ok("C only for dst vi", not T._not_target_vi_short("CLINICAL", "en"))

n_bad = sum(1 for _, c in R if not c)
print(f"TOTAL {len(R)} PASS {len(R) - n_bad} FAIL {n_bad}")
sys.exit(1 if n_bad else 0)
