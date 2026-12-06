"""FIX-F9 (F8 G1 p8): _restore_formula_placeholders chap nhan gia tri literal.

Dich vu doi khi khong sao chep token __SDFn__ ma de nguyen gia tri cong thuc
trong ban dich ("CD4 __SDF0__" -> "CD4+"): truoc day ca khoi bi giu goc vi
thieu token mac du ban dich day du. Sau fix: neu moi cong thuc thieu token
deu co gia tri literal trong ban dich (moi gia tri dem 1 lan) thi chap nhan.
Khong ap dung khi ban dich nhan doi token hoac con token la / thieu gia tri.
Chay: OMP_THREAD_LIMIT=1 python tests/test_fixf9_formula.py (exit 0 = pass)
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.pdf_translate import _restore_formula_placeholders  # noqa: E402

PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} :: {extra}")


# 1. Dich vu sao chep token nhu cu -> khoi phuc binh thuong.
out, ok = _restore_formula_placeholders("CD4 __SDF0__ Tregs (CD25 __SDF1__ )", ["+", "+"])
check("F9-F1 token du -> khoi phuc thanh CD4+/CD25+",
      ok and out == "CD4 + Tregs (CD25 + )", (out, ok))
# 2. Dich vu de nguyen gia tri literal (khong token) -> chap nhan.
out, ok = _restore_formula_placeholders("CD4+ Tregs (CD25+) va FOXP3", ["+", "+"])
check("F9-F2 gia tri literal du -> chap nhan, giu nguyen text",
      ok and out == "CD4+ Tregs (CD25+) va FOXP3", (out, ok))
# 3. Thieu 1 gia tri -> giu khoi (ok=False).
out, ok = _restore_formula_placeholders("CD4+ Tregs (CD25) va FOXP3", ["+", "+"])
check("F9-F3 thieu 1 gia tri '+' -> khong chap nhan", not ok, (out, ok))
# 4. Nhan doi token -> khong chap nhan (loi that).
out, ok = _restore_formula_placeholders("CD4 __SDF0__ Tregs (CD25 __SDF0__ )", ["+", "+"])
check("F9-F4 nhan doi token __SDF0__ -> khong chap nhan", not ok, (out, ok))
# 5. Token la ngoai pham vi -> khong chap nhan.
out, ok = _restore_formula_placeholders("CD4 __SDF9__ Tregs", ["+"])
check("F9-F5 token ngoai pham vi __SDF9__ -> khong chap nhan", not ok, (out, ok))
# 6. Cong thuc dai hon 1 ky tu: gia tri literal phai khop.
out, ok = _restore_formula_placeholders("Nong do H2O va CO2 tang", ["H2O", "CO2"])
check("F9-F6 gia tri dai H2O/CO2 literal -> chap nhan", ok, (out, ok))
out, ok = _restore_formula_placeholders("Nong do H2O tang", ["H2O", "CO2"])
check("F9-F7 thieu CO2 -> khong chap nhan", not ok, (out, ok))

print()
print(f"{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
sys.exit(1 if FAILS else 0)
