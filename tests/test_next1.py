"""V168-NEXT-1 (1.6.8) - HAM THAT, khong mang. Chay: python tests/test_next1.py ; SD_SRC=<cay src168fp3> -> phai FAIL.
G4  G4 p3 Case 3.5 "He was treated with high- dose co- trimoxazole ..." (sach ngat dong "co- trimoxazole"): _protect_para
    noi tu ghep -> gia tri bao ve "co-trimoxazole"; dem tren goc THO = 0 -> ban dich DUNG bi loai E-PLACE-01 -> cau giu
    tieng Anh + vang. Sau sua: ban dich co du gia tri -> qua; ban dich MAT / THUA gia tri -> van loai.
E   ocr_lens._lens_lost_mark: Lens 'Ba' vs may 'Bơ'/'Bα' -> vang; 'Ba' vs 'Ba' / chu dai / chu in hoa -> khong.
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)

from app import ocr_lens as OL  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


# ---------------------------------------------------------------- G4
P = ("He was treated with high- dose co- trimoxazole for the Pneumocystis and referred promptly to a specialist "
     "unit for human leucocyte antigen (HLA)-matched bone marrow transplantation.")
GOOD = "Ông được điều trị bằng co-trimoxazole liều cao cho Pneumocystis và được chuyển ngay tới đơn vị chuyên khoa."
check("G4a ban dich du 'co-trimoxazole' -> dem gia tri bao ve KHOP", T._protected_count_ok(P, GOOD, "co-trimoxazole"))
check("G4b ban dich MAT 'co-trimoxazole' -> van loai", not T._protected_count_ok(P, GOOD.replace("co-trimoxazole", "thuốc"),
                                                                                    "co-trimoxazole"))
check("G4c ban dich THUA 1 lan -> van loai", not T._protected_count_ok(P, GOOD + " co-trimoxazole", "co-trimoxazole"))
check("G4d goc khong ngat dong 'co-trimoxazole' -> nhu cu (khop)",
      T._protected_count_ok(P.replace("co- tri", "co-tri"), GOOD, "co-trimoxazole"))
tr = T.Translator(settings={"translate_provider": "google", "medical_glossary": True, "specialty": "medical"}, tm=None)
_t, _slots, _so, _pg, _terms = tr._protect_para(P, None, "medical", "en")
v = [x for x in _slots.values() if "trimoxazole" in x]
check("G4e (that) buoc bao ve sinh gia tri 'co-trimoxazole' + dem khop tren ban dich dung",
      v and all(T._protected_count_ok(P, GOOD, x) for x in v), (_slots, _t[:120]))

# ---------------------------------------------------------------- E
fn = getattr(OL, "_lens_lost_mark", None)
check("E0 co luat Lens mat dau/Hy Lap", fn is not None)
if fn is not None:
    check("Ea Lens 'Ba' vs may 'Bơ' -> vang", fn("Bơ", "Ba"))
    check("Eb Lens 'Ba' vs may 'Bα' -> vang", fn("Bα", "Ba"))
    check("Ec Lens 'Ba' vs may 'Ba' -> khong", not fn("Ba", "Ba"))
    check("Ed chu dai (>4) -> khong", not fn("chuỗi", "chuoi"))
    check("Ee chu in hoa toan bo 'VA' vs 'VÀ' -> khong", not fn("VÀ", "VA"))
    check("Ef khac chu dau -> khong", not fn("Cơ", "Ba"))

bad = [n for n, ok in R if not ok]
print(f"\nPASSED {len(R) - len(bad)}/{len(R)}")
if bad:
    print("FAILED:", bad)
sys.exit(1 if bad else 0)
