"""MINORFIX-C A9 (2026-11-30): 'năm' DUNG MOT MINH trong ngu canh nam (year) - "mỗi năm",
"năm nay", "năm ngoái", "hàng năm", "năm học" - KHONG duoc dem la so 5 (truoc day -> bao
lech so gia, hoac TE HON: che mat 1 so sai). "năm viên", "năm mg", "trong năm ngày", "năm 2026"
van dung nhu cu. Goi ham THAT app.quality._words_to_digits / check_numbers.

Chay: python tests/test_minorc_gui_a9_nam.py -> "PASSED n/m".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import quality as Q  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# 1. _words_to_digits: ngu canh nam -> KHONG co so 5
for s in ["mỗi năm", "năm nay", "năm ngoái", "hàng năm", "hằng năm", "trong năm qua", "Năm học mới",
          "các năm trước", "moi nam", "nam ngoai"]:
    out = Q._words_to_digits(s)
    check(f"W '{s}' -> khong co 5", "5" not in out, out)

# 2. so 5 that van la 5
for s, want in [("năm viên", "5 viên"), ("năm mg", "5 mg"), ("uống năm viên mỗi ngày", "uống 5 viên mỗi ngày"),
                ("trong năm ngày", "trong 5 ngày"), ("có năm bệnh nhân", "có 5 bệnh nhân"), ("năm", "5"),
                ("ba năm", "3"), ("cách đây năm năm", "cách đây 5"), ("mỗi năm ngày", "mỗi 5 ngày")]:
    out = Q._words_to_digits(s)
    check(f"W '{s}' -> '{want}'", out == want, out)
check("W 'năm 2026' giu nguyen (nam 4 chu so)", Q._words_to_digits("năm 2026") == "năm 2026",
      Q._words_to_digits("năm 2026"))

# 3. check_numbers (duong that) - khong bao lech gia
for src, dst in [("Every year, patients are vaccinated.", "Mỗi năm, bệnh nhân được tiêm chủng."),
                 ("This year the program expanded.", "Năm nay chương trình được mở rộng."),
                 ("Last year 12 cases were reported.", "Năm ngoái có 12 ca được báo cáo."),
                 ("Annual screening is recommended.", "Nên tầm soát hàng năm."),
                 ("Take 5 tablets daily.", "Uống năm viên mỗi ngày."),
                 ("Each year 5 patients needed 10 mg.", "Mỗi năm có 5 bệnh nhân cần 10 mg.")]:
    msg = Q.check_numbers(src, dst, "en", "vi")
    check(f"N khong bao gia: {dst}", not msg, msg)

# 4. loi THAT van bi bat (khong che mat) - ke ca khi cau co 'mỗi năm'
for src, dst in [("Every year 5 patients die.", "Mỗi năm có 6 bệnh nhân tử vong."),
                 ("Take 5 tablets daily.", "Uống sáu viên mỗi ngày."),
                 ("In 2026, 5 mg was given.", "Năm 2026, đã dùng 50 mg.")]:
    msg = Q.check_numbers(src, dst, "en", "vi")
    check(f"N loi that van bao: {dst}", bool(msg), msg)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
