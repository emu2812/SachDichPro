"""1.6.8 MINOR-10: so thu tu + 'một' lan nhau -> khong bao lech so gia; loi that van bao.
Goi HAM THAT app.quality.check_numbers. Chay: python tests/test_minor10_numbers.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tests._isolate  # noqa: F401,E402
from app import quality as q  # noqa: E402

R = []
def check(n, ok, info=""):
    R.append((n, bool(ok))); print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)

OK_CASES = [  # Google dich dung -> KHONG duoc bao
    ("Lần thứ hai bệnh nhân uống một viên thuốc.", "The second time the patient took a pill."),
    ("Lần thứ nhất và thứ hai, cho một ví dụ.", "The first and second times, give an example."),
    ("Ở lần thứ ba, một số bệnh nhân bị sốt.", "On the third time, some patients had a fever."),
    ("Thứ hai, thứ ba: mỗi lần một cách nhẹ nhàng, cho một ví dụ.", "Second, third: each time gently, give an example."),
]
BAD_CASES = [  # loi that -> VAN phai bao
    ("Lần thứ hai bệnh nhân uống một viên thuốc.", "The second time the patient took two pills.", "doi 'một'->two"),
    ("Lần thứ hai uống 1 viên.", "The second time took a pill.", "chu so 1 that bi mat"),
    ("Lần 2 uống một viên.", "The second time took a pill.", "chu so 2 that bi mat"),
    ("Lần thứ hai bệnh nhân uống một viên thuốc.", "The time the patient took a pill.", "mat 'second'"),
    ("Lần thứ hai bệnh nhân uống một viên thuốc.", "The second time the patient took pills.", "mat 'một' khong co mao tu"),
    ("Thứ hai uống một viên 5 mg.", "Second, take a tablet.", "mat lieu 5 mg"),
]
for s, d in OK_CASES:
    check(f"dung, khong bao: {d[:40]}", q.check_numbers(s, d, "vi", "en") == "", q.check_numbers(s, d, "vi", "en"))
for s, d, why in BAD_CASES:
    check(f"loi that van bao ({why})", q.check_numbers(s, d, "vi", "en") != "")
# chieu nguoc: tat ham moi -> 2 ca OK dau phai bao (chung minh test bat duoc loi cu)
_orig = q._ordinals_plus_article_ones
q._ordinals_plus_article_ones = lambda *a: False
check("doi chung: bo ham moi -> ca 1 bao lai (loi 1.6.7)", q.check_numbers(*OK_CASES[0], "vi", "en") != "")
check("doi chung: bo ham moi -> ca 2 bao lai", q.check_numbers(*OK_CASES[1], "vi", "en") != "")
q._ordinals_plus_article_ones = _orig
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R)-len(bad)}/{len(R)}"); sys.exit(1 if bad else 0)
