"""Test ho tro RTL (tieng A Rap / Hebrew / Ba Tu / Urdu) khi viet PDF.

Chay:  python tests/test_rtl.py
Neu chua cai arabic-reshaper/python-bidi thi reshape tra ve text goc
(khong crash) - cac test do van phai pass; chi test reshape that khi
thu vien co san.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app.rtl import reshape_for_display, rtl_available

AR = "السلام عليكم"
HE = "שלום עולם"

check("rtl: khong crash voi text rong", reshape_for_display("", "ar") == "")
check("rtl: dich sang tieng Viet khong doi text", reshape_for_display(AR, "vi") == AR)
check(
    "rtl: dich sang tieng Anh khong doi text",
    reshape_for_display(AR, "en") == AR,
)
check("rtl: Hebrew la ngon ngu RTL", reshape_for_display(HE, "he") != "")

if rtl_available():
    out = reshape_for_display(AR, "ar")
    # Chu Arabic sau reshape phai thanh dang trinh bay (presentation
    # forms, khac text logic goc). Luu y: cap "لا" (lam+alef) gop
    # thanh 1 ligature nen chuoi ngan di 1 ky tu - do la dung, khong
    # phai mat chu: dem ky tu dang trinh bay thay vi so sanh do dai.
    pres = [c for c in out if "\ufb50" <= c <= "\ufeff"]
    check("rtl: Arabic duoc reshape (khac text goc)", out != AR, repr(out))
    check(
        "rtl: reshape tao dang trinh bay, khong mat chu",
        len(pres) >= 5 and len(out.replace(" ", "")) >= len(AR.replace(" ", "")) - 1,
        f"pres={len(pres)} len={len(out)} vs {len(AR)}",
    )
    check(
        "rtl: text co ca so van reshape duoc",
        reshape_for_display("الجرعة 500 ملغ", "ar") != "الجرعة 500 ملغ",
    )
    check(
        "rtl: Hebrew duoc dao thu tu hien thi",
        reshape_for_display(HE, "he") != HE,
        repr(reshape_for_display(HE, "he")),
    )
    # M2 (R1): cau RTL bat dau bang Latin/so phai xep theo huong R.
    import arabic_reshaper
    from bidi.algorithm import get_display

    _ar_latin = "Vitamin D3 الجرعة اليومية"
    check(
        "M2: cau bat dau Latin xep theo huong R",
        reshape_for_display(_ar_latin, "ar")
        == get_display(arabic_reshaper.reshape(_ar_latin), base_dir="R"),
        repr(reshape_for_display(_ar_latin, "ar")),
    )
    # m9 (R1): reshape luy dang - goi 2 lan giong 1 lan.
    _once = reshape_for_display("الجرعة 500 ملغ", "ar")
    check(
        "m9: reshape 2 lan giong 1 lan",
        reshape_for_display(_once, "ar") == _once,
        repr(_once),
    )
else:
    print("SKIP reshape that: chua cai arabic-reshaper/python-bidi.")
    check("rtl: chua cai thu vien thi tra ve text goc", reshape_for_display(AR, "ar") == AR)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
