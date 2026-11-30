"""FIXT-4 (real Google 2026-11-30, sach A med5 xuat file): o bang / nhan hinh ngan
gui RIENG 1 request moi o (20/32 request xuat file).
Nguyen nhan (phat lai cau tra loi that): lo lay truoc (prefetch_google) chon ngon ngu
goc cho khoi ngan khac translate_raw (\"auto\"/langdetect doan bua vs goi y trang) ->
khoa ban lay truoc khong khop + moi ngon ngu doan bua thanh 1 nhom = 1 request.
Goi HAM THAT Translator.prefetch_google + translate_raw, Google GIA o lop worker.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name, extra)


CALLS = []


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append((src, text))
        return "\n".join(("vi:" + ln) if ln.strip() else ln for ln in text.split("\n"))

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


# nhan ngan THAT tu bang/hinh sach A (langdetect doan nhieu ngon ngu khac nhau)
LABELS = ["Antigen specificity", "Discrimination between different antigens", "Principal molecular forms",
          "Serum, tissues", "Cellular manipulation", "Primary location", "Human subclasses",
          "Target cell", "Cytotoxic granules", "Mitochondrion", "Immunological control strategies",
          "Patients response"]

tr = mk_tr()
tr.src_lang_hint = "en"  # pdf_translate dat goi y ngon ngu cua trang
CALLS.clear()
got = tr.prefetch_google(LABELS, "auto", "vi")
n_pre = len(CALLS)
outs = [tr.translate_raw(t, "auto", "vi") for t in LABELS]
check("S1 12 nhan ngan (src=auto, trang tieng Anh) -> 1 request lay truoc", n_pre == 1, f"prefetch requests={n_pre}")
check("S2 dich tung nhan KHONG gui them request (dung ban lay truoc)", len(CALLS) == n_pre, f"total={len(CALLS)}")
check("S3 Google nhan ngon ngu goc 'en' (khong doan bua)", all(s == "en" for s, _ in CALLS), repr({s for s, _ in CALLS}))
check("S4 moi nhan deu dich", all(o.startswith("vi:") for o in outs), repr(outs[:2]))

# Doan dai (>= nguong) van dung ngon ngu doan duoc (khong ep goi y)
tr2 = mk_tr()
tr2.src_lang_hint = "en"
fr = "Le patient a été hospitalisé pendant trois semaines avec une forte fièvre persistante."
check("S5 doan dai tieng Phap tren trang tieng Anh -> giu 'fr' doan duoc", tr2._resolve_src(fr, "auto", "vi") == "fr",
      tr2._resolve_src(fr, "auto", "vi"))
# Trang da la ngon ngu dich (vi) -> nhan tieng Anh KHONG bi ep vi->vi
tr2.src_lang_hint = "vi"
lab = "Discrimination between different antigens"
r = tr2._resolve_src(lab, "auto", "vi")
check("S6 trang tieng Viet, nhan tieng Anh -> khong ep 'vi' (tranh vi->vi)", r != "vi", r)
# src khong phai auto -> giu nguyen
check("S7 src='en' giu nguyen", tr2._resolve_src("xyz", "en", "vi") == "en")
# Khoi qua ngan khong doan duoc -> goi y trang (hanh vi S4 cu giu nguyen)
tr2.src_lang_hint = "en"
check("S8 khoi rat ngan ('Page 1') -> goi y trang", tr2._resolve_src("Page 1", "auto", "vi") == "en")
# Khac he chu -> khong gan goi y
check("S9 '图1' tren trang tieng Anh -> khong gan 'en'", tr2._resolve_src("图1", "auto", "vi") != "en")

# ---- FIXT-4 GoogleBatcher: doan NHIEU DONG (o Excel "Thu 2\n23/11/2026", doan Word co ngat
# dong) truoc day LUON gui rieng 1 request (file that o04.xlsx: 10/11 request).
SENTB = []


def gsend(joined):
    SENTB.append(joined)
    return "\n".join(("vi:" + ln) if ln.strip() else ln for ln in joined.split("\n"))


segs = ["Thứ 2\n23/11/2026", "Sáng\n7:30", "Khoa Nội", "Học ở ĐHY\nLab Bài 1 (Linh)", "Chiều\n13:30"]
gb = GB.GoogleBatcher(send=gsend, pace=GB.RequestPace(sleep=lambda s: None))
gb.send_singles = True
ans = gb.translate_many(segs)
check("B1 5 doan (4 nhieu dong) -> 1 request", len(SENTB) == 1, f"requests={len(SENTB)}")
check("B1 moi doan nhan dung so dong + dung thu tu", ans == ["vi:Thứ 2\nvi:23/11/2026", "vi:Sáng\nvi:7:30", "vi:Khoa Nội",
                                                           "vi:Học ở ĐHY\nvi:Lab Bài 1 (Linh)", "vi:Chiều\nvi:13:30"], repr(ans[:2]))


def gsend_merge(joined):  # Google gop 2 dong cua 1 doan -> lech dong
    SENTB.append(joined)
    out = gsend.__wrapped__(joined) if hasattr(gsend, "__wrapped__") else "\n".join(
        ("vi:" + ln) if ln.strip() else ln for ln in joined.split("\n"))
    return out.replace("vi:Sáng\nvi:7:30", "vi:Sáng 7:30")


SENTB.clear()
gb = GB.GoogleBatcher(send=gsend_merge, pace=GB.RequestPace(sleep=lambda s: None))
gb.send_singles = True
ans = gb.translate_many(segs)
check("B2 Google gop dong -> chia doi (khong gan sai dong cho doan khac)",
      ans[0] == "vi:Thứ 2\nvi:23/11/2026" and ans[2] == "vi:Khoa Nội" and ans[4] == "vi:Chiều\nvi:13:30", repr(ans))
check("B2 doan bi gop van co ban (gui rieng nhu cu), request co gioi han", ans[1] is not None and len(SENTB) <= 5,
      f"{ans[1]!r} requests={len(SENTB)}")

SENTB.clear()
gb = GB.GoogleBatcher(send=gsend, pace=GB.RequestPace(sleep=lambda s: None))
gb.send_singles = True
ans = gb.translate_many(["A dòng một\n\nB dòng hai", "Khoa Nội", "Khoa Ngoại"])
check("B3 doan co dong TRONG ben trong -> gui rieng (khong tron voi dau phan cach)",
      len(SENTB) == 2 and SENTB[0] == "A dòng một\n\nB dòng hai", repr(SENTB))


def gsend_drop(joined):  # Google lam mat so o 1 dong con
    SENTB.append(joined)
    return "\n".join(("vi:" + ln) if ln.strip() else ln for ln in joined.split("\n")).replace("vi:23/11/2026", "vi:23/11")


SENTB.clear()
gb = GB.GoogleBatcher(send=gsend_drop, pace=GB.RequestPace(sleep=lambda s: None))
gb.send_singles = True
ans = gb.translate_many(segs)
check("B4 dong con mat so -> giu lo (1 request), ban cua doan do de kiem tra tung doan tu choi",
      len(SENTB) == 1 and ans[0] == "vi:Thứ 2\nvi:23/11" and ans[1] == "vi:Sáng\nvi:7:30", repr(ans[:2]))

SENTB.clear()
gb = GB.GoogleBatcher(send=gsend, pace=GB.RequestPace(sleep=lambda s: None))
gb.send_singles = True
ans = gb.translate_many(["\nKhái niệm kháng nguyên", "Câu 2: Trình bày\n", "Khoa Nội"])
check("B5 doan co xuong dong o dau/cuoi (doan Word that) -> chung 1 lo, ban giong gui rieng (da strip)",
      len(SENTB) == 1 and ans == ["vi:Khái niệm kháng nguyên", "vi:Câu 2: Trình bày", "vi:Khoa Nội"], f"{ans} {SENTB}")

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
sys.exit(1 if failed else 0)
