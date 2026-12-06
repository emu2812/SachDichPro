"""FIX-F9 (ROOTCAUSE-2 (a)): vote_words khong de view yeu thang ban doc chinh.

G2 pp.1-4 (PC, GT): vote doi 9 tu dung thanh sai (Herpes 90.9 -> "/Jerpes",
Naegleria 75.6 -> "Xaegleria", nhiem->nhiem, de->de, tac->tac...) vi 2 view
trung binh cong don diem thang 1 ban doc chinh xuat sac. Sau fix: ban doc
chinh tin cay >= 70 va khong co view nao rieng le tin cay bang/hon thi GIU
ban doc chinh (van to vang vi bat dong). Chi de vote doi chu khi co it nhat
1 view tin cay ngang tro len.
Bang nguong (74 thay doi duy nhat G2, do tu layers_g2.jsonl; nhan R2W/W2R theo
dang tu + ngu canh trang): T=60/70 ngan 19/26 R2W, T=70 giu 21/36 W2R thanh
vang (nguoi doc soat) thay vi sua; T=75 chi ngan 17/26. T=70 nam trong khoang
trong 58.7-73.8 nen chon 70. (ROOTCAUSE-2 dem GT: 9 R2W / 38 W2R / 79 thay
doi - nhan cua ho khat khe hon; bang nay dung nhan doc lap, xem REPORT.md.)
Chay: OMP_THREAD_LIMIT=1 python tests/test_fixf9_vote.py (exit 0 = pass)
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.ocr_engine import vote_words  # noqa: E402

PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} :: {extra}")


def _w(text, conf, x0=100, x1=200):
    return {"text": text, "conf": conf, "bbox": (x0, 10, x1, 30)}


def _views(*pairs):
    # Moi view 1 tu trung vi tri voi primary (IoU ~1).
    return [[_w(t, c)] for t, c in pairs]


# 1. Herpes 90.9 vs 2 view yeu (50, 45) -> giu Herpes + vang.
out, n = vote_words([_w("Herpes", 90.9)], _views(("/Jerpes", 50.0), ("/Jerpes", 45.0)))
check("F9-V1 Herpes 90.9 khong bi 2 view yeu doi chu",
      out[0]["text"] == "Herpes", out[0])
check("F9-V1b tu giu lai van to vang (conf <= 40)",
      out[0]["conf"] <= 40.0, out[0])
check("F9-V1c crosscheck ghi lai cac phieu bat dong",
      "/Jerpes" in (out[0].get("crosscheck") or ()), out[0])
# 2. Naegleria 75.6 vs 60/55 -> giu.
out, _ = vote_words([_w("Naegleria", 75.6)], _views(("Xaegleria", 60.0), ("Xaegleria", 55.0)))
check("F9-V2 Naegleria 75.6 giu nguyen", out[0]["text"] == "Naegleria", out[0])
# 3. Co view tin cay ngang tro len -> vote van duoc doi (sua dung).
# (2 view "sốc" 95+90 thang "sôc" 92.4; view don 95 >= chinh 92.4 nen khong giu.)
out, _ = vote_words([_w("sôc", 92.4)], _views(("sốc", 95.0), ("sốc", 90.0)))
check("F9-V3 1 view 95 >= chinh 92.4 -> vote sua 'sôc' thanh 'sốc'",
      out[0]["text"] == "sốc", out[0])
# 4. Ban doc chinh tin cay thap (< 70) -> vote binh thuong.
out, _ = vote_words([_w("chân", 55.0)], _views(("chần", 80.0), ("chần", 75.0)))
check("F9-V4 chinh 55 < 70 -> vote doi chu", out[0]["text"] == "chần", out[0])
# 5. So: tu co so tin cay cao khong bi doi am tham.
out, _ = vote_words([_w("80", 88.0)], _views(("860", 60.0), ("860", 55.0)))
check("F9-V5 so '80' 88.0 giu nguyen", out[0]["text"] == "80", out[0])
# 6. Khong bat dong -> khong doi, khong ha conf.
out, n = vote_words([_w("Herpes", 90.9)], _views(("Herpes", 88.0), ("Herpes", 85.0)))
check("F9-V6 khong bat dong: giu nguyen + khong ha conf",
      out[0]["text"] == "Herpes" and out[0]["conf"] == 90.9 and n == 0, (out[0], n))

print()
print(f"{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
sys.exit(1 if FAILS else 0)
