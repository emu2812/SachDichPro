"""User 17/12/2026: doan dai lech phan doan 1-2 ky tu thi DUNG ban dich
gan khop da luu va TO VANG de soat, khong giu ca doan tieng Anh.
Khong tu choi vi so/lieu/don vi/phu dinh/ten thuoc khac nhau.
Nhieu ung vien ngang nhau: chon gan nhat, van vang. Kiem tren PC,
cache gia, khong mang/Google.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


from app.translator import Translator, TranslationMemory  # noqa: E402

SETTINGS = {
    "translate_provider": "google",
    "translate_mode": "online_only",
    "online_only": True,
    "offline_only": False,
    "medical_glossary": True,
    "specialty": "medical",
}

BASE = (
    "Macrophages are large phagocytic cells that reside in tissues throughout "
    "the body and play a central role in innate immunity, antigen presentation, "
    "and the clearance of apoptotic cells and microbial debris during infection."
)
BASE_VI = (
    "Đại thực bào là các tế bào thực bào lớn cư trú trong mô khắp cơ thể và "
    "đóng vai trò trung tâm trong miễn dịch bẩm sinh, trình diện kháng nguyên "
    "và dọn dẹp tế bào chết theo chương trình cùng mảnh vụn vi sinh khi nhiễm trùng."
)


_ALL_TM = []


def make_tr():
    fd, path = tempfile.mkstemp(prefix="near_cache_", suffix=".db", dir=_isolate.ROOT)
    os.close(fd)
    os.unlink(path)
    tm = TranslationMemory(path)
    _ALL_TM.append(tm)
    tr = Translator(dict(SETTINGS), tm=tm)
    calls = []
    tr.translate_raw = lambda text, src, dst: calls.append(text) or "[google] " + text
    return tr, calls


def put(tr, orig, trans):
    tr.tm.put(orig, trans, "en", "vi", "medical", {}, True, "google")


# 1) Lech phan doan 1 ky tu (thieu dau cham cuoi) -> dung ban da luu + vang.
tr, calls = make_tr()
put(tr, BASE, BASE_VI)
with tr.cache_only():
    out = tr.translate_paragraph(BASE[:-1], "en", "vi", {}, "medical")
check("lech 1 ky tu: dung ban dich gan khop", out == BASE_VI, repr(out[:80]))
check("lech 1 ky tu: to vang/can soat", tr.last_needs_review and tr.review_count == 1)
check("lech 1 ky tu: dem + ly do E-TR-06",
      tr.near_cache_count == 1 and tr.review_flags[-1]["code"] == "E-TR-06"
      and "gần khớp" in tr.review_flags[-1]["why"])
check("cache-only 0 Google", calls == [])
check("liet ke can gui: doan gan khop khong vao danh sach",
      tr.needed_segments([BASE[:-1]], "en", "vi", {}, "medical") == [])

# 2) Chuan hoa phan doan: gach noi + khoang trang/dau cau -> van dung + vang.
tr, calls = make_tr()
put(tr, BASE, BASE_VI)
variant = BASE.replace("Macrophages", "Macro-\nphages", 1).replace(
    "immunity,", "immunity ,", 1)
with tr.cache_only():
    out = tr.translate_paragraph(variant, "en", "vi", {}, "medical")
check("gach noi/khoang trang dau cau: dung ban gan khop + vang",
      out == BASE_VI and tr.near_cache_count == 1 and tr.last_needs_review)

# 3) User bo chot an toan: lech lieu/don vi/phu dinh/ten thuoc van dung + vang.
cases = [
    ("lieu 500 -> 50",
     "Patients receive amoxicillin 500 mg twice daily for seven days, and the "
     "dose should be reviewed carefully in older adults with impaired renal "
     "function, dehydration, or a history of severe allergic reactions.",
     "Bệnh nhân dùng amoxicillin 500 mg hai lần mỗi ngày trong bảy ngày."),
    ("don vi mg -> ng",
     "Patients receive amoxicillin 500 mg twice daily for seven days, and the "
     "dose should be reviewed carefully in older adults with impaired renal "
     "function, dehydration, or a history of severe allergic reactions.",
     "Bệnh nhân dùng amoxicillin 500 mg hai lần mỗi ngày trong bảy ngày."),
    ("phu dinh not -> now",
     "This treatment does not prevent recurrence in patients with chronic "
     "infection, and clinicians should monitor symptoms, laboratory markers, "
     "and adverse effects throughout the entire course of therapy carefully.",
     "Điều trị này không ngăn tái phát ở bệnh nhân nhiễm trùng mạn tính."),
    ("ten thuoc amoxicillin -> amoxicillim",
     "Patients receive amoxicillin 500 mg twice daily for seven days, and the "
     "dose should be reviewed carefully in older adults with impaired renal "
     "function, dehydration, or a history of severe allergic reactions.",
     "Bệnh nhân dùng amoxicillin 500 mg hai lần mỗi ngày trong bảy ngày."),
]
queries = [
    cases[0][1].replace("500 mg", "50 mg", 1),
    cases[1][1].replace("500 mg", "500 ng", 1),
    cases[2][1].replace("does not prevent", "does now prevent", 1),
    cases[3][1].replace("amoxicillin", "amoxicillim", 1),
]
for (name, orig, trans), query in zip(cases, queries):
    tr, calls = make_tr()
    put(tr, orig, trans)
    with tr.cache_only():
        out = tr.translate_paragraph(query, "en", "vi", {}, "medical")
    check(f"{name}: van dung ban gan khop + vang, 0 Google",
          out == trans and tr.near_cache_count == 1 and tr.last_needs_review
          and calls == [], repr(out[:80]))

# 4) Nhieu ung vien ngang nhau: chon gan nhat (moi nhat khi ngang hoan toan),
#    van vang + dem ambiguous, khong giu tieng Anh.
tr, calls = make_tr()
put(tr, BASE, "Bản dịch ứng viên một.")
put(tr, BASE[:-1] + "!", "Bản dịch ứng viên hai.")
with tr.cache_only():
    out = tr.translate_paragraph(BASE[:-1] + "?", "en", "vi", {}, "medical")
check("ung vien ngang nhau: chon mot ban dich, khong giu goc",
      out in ("Bản dịch ứng viên một.", "Bản dịch ứng viên hai."), repr(out))
check("ung vien ngang nhau: vang + dem ambiguous",
      tr.last_needs_review and tr.stats.get("near_cache_ambiguous") == 1)

# 5) Khong luu thanh khoa trung het: lan sau van vang (khong im lang).
tr, calls = make_tr()
put(tr, BASE, BASE_VI)
with tr.cache_only():
    tr.translate_paragraph(BASE[:-1], "en", "vi", {}, "medical")
    tr.translate_paragraph(BASE[:-1], "en", "vi", {}, "medical")
check("khong bien thanh cache sach: 2 lan deu vang",
      tr.near_cache_count == 2 and tr.review_count == 2)

# 6) Doan ngan khong gan khop (tranh nham nhan ngan), cache-only giu goc.
tr, calls = make_tr()
put(tr, "Zorblax cell", "Tế bào Zorblax")
with tr.cache_only():
    out = tr.translate_paragraph("Zorblax cells", "en", "vi", {}, "medical")
check("doan ngan khong dung gan khop", out == "Zorblax cells" and tr.near_cache_count == 0, f"out={out!r} near={tr.near_cache_count}")

for _tm in _ALL_TM:
    _tm.close()
print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
sys.exit(1 if failed else 0)
