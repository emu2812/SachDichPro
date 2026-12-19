"""1.6.9.3 toc do/chan: hoc nguong, Google cham, chia doan loi,
gom lo chuong, nen anh Lens. Khong goi Google/Lens that."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import _isolate  # noqa: F401,E402

from app import core1693 as C  # noqa: E402
from app import volume_budget as VB  # noqa: E402

PASS = []
FAIL = []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name, extra)


def hist(sess_day):
    return [{"session_chars": s, "windows": {"24h": {"chars": d}}}
            for s, d in sess_day]


# 1. hoc nguong
check("it hon 2 su kien -> khong goi y",
      C.suggest_budget(hist([(80_000, 200_000)]), 100_000, 250_000) is None)
sug = C.suggest_budget(hist([(80_000, 200_000), (90_000, 220_000),
                             (120_000, 300_000)]), 100_000, 250_000)
check("goi y 70% muc thap nhat", sug and sug["session_chars"] == 55_000
      and sug["day_chars"] == 140_000, str(sug))
check("khong bao gio goi y nang tran",
      C.suggest_budget(hist([(300_000, 600_000), (320_000, 640_000)]),
                       100_000, 250_000) is None)
sug2 = C.suggest_budget(hist([(10_000, 20_000), (12_000, 24_000)]),
                        100_000, 250_000)
check("san toi thieu", sug2 and sug2["session_chars"] == 20_000
      and sug2["day_chars"] == 50_000, str(sug2))
check("dong goi y tieng Viet khong noi dung sach",
      sug and "không nội dung sách" in sug["line"]
      and "Áp dụng gợi ý" in sug["line"])
# so chan qua volume_budget (file tam)
import tempfile  # noqa: E402

_tmp = tempfile.mkdtemp()
VB._path_override = os.path.join(_tmp, "google_volume.jsonl")
import json  # noqa: E402

with open(VB._block_path(), "w", encoding="utf-8") as fh:
    json.dump(hist([(80_000, 200_000), (90_000, 210_000)]), fh)
sug3 = VB.budget_suggestion({})
check("volume_budget.budget_suggestion", sug3
      and sug3["session_chars"] == 55_000, str(sug3))
VB._path_override = None

# 5. Google cham
now = [1000.0]
mon = C.SlowGoogleMonitor(clock=lambda: now[0])
for d in (2, 3, 2, 4, 3):
    assert mon.record(d) == 0
check("2 luot cham chua nghi", mon.record(40) == 0 and mon.record(45) == 0)
check("luot thu 3 cham -> nghi 90s", mon.record(50) == 90.0
      and mon.rests == 1 and "tự dịch tiếp" in mon.last_rest_line)
for d in (2, 3, 2, 4, 3):
    mon.record(d)
now[0] += 600
check("trong 30 phut khong nghi lai",
      [mon.record(60) for _ in range(3)] == [0, 0, 0] and mon.rests == 1)
mon2 = C.SlowGoogleMonitor(clock=lambda: now[0])
for d in (2, 3, 2, 4, 3, 40, 3, 40, 40):
    r = mon2.record(d)
check("luot nhanh pha chuoi cham", r == 0 and mon2.rests == 0)
mon3 = C.SlowGoogleMonitor(clock=lambda: now[0])
for d in (10, 11, 9, 10, 12, 20, 21, 22):
    r = mon3.record(d)
check("cham vua phai khong nghi oan", r == 0 and mon3.rests == 0)

# 2. chia doan loi
long_seg = ("The first sentence explains the mechanism in detail here. "
            "The second sentence gives the dose of 5 mg/kg twice daily. "
            "The third sentence warns about renal impairment in elderly "
            "patients and asks for monitoring of serum creatinine levels before every dose during the first month of treatment.")
halves = C.split_failed_segment(long_seg)
check("chia doan dai theo cau", halves and len(halves) == 2
      and "5 mg/kg" in " ".join(halves), str(halves))
check("doan ngan khong chia", C.split_failed_segment("Short text.") is None)
check("khong ranh gioi cau khong chia",
      C.split_failed_segment("word " * 80) is None)

# 3. gom lo chuong
pages = [[("Segment %d " % i) + "x" * 700 for i in range(4)],
         [("Segment %d " % i) + "y" * 700 for i in range(4, 8)],
         [("Segment %d " % i) + "z" * 700 for i in range(8, 12)]]
batches, stats = C.chapter_batches(pages)
flat = [t for b in batches for t in b]
check("gom chuong giu thu tu du doan",
      flat == [t for p in pages for t in p])
check("gom chuong it luot hon tung trang",
      stats["chapter_requests"] < stats["per_page_requests"]
      and stats["saved_requests"] >= 1, str(stats))
from urllib.parse import quote_plus  # noqa: E402

check("moi lo trong tran byte",
      all(len(quote_plus("\n\n".join(b))) <= 4800 for b in batches))

# 4. nen anh Lens
check("anh thuong khong thu nho", C.lens_image_plan(2480, 3508)[2] == 1.0)
w2, h2, sc = C.lens_image_plan(4960, 7016)
check("anh 600dpi thu nho ve tran", max(w2, h2) <= 3600
      and w2 * h2 <= 10_000_000 and sc < 0.55, "%dx%d %.3f" % (w2, h2, sc))
from PIL import Image  # noqa: E402

img = Image.new("RGB", (4960, 7016), "white")
out, info = C.prepare_lens_image(img)
check("prepare_lens_image xam + nho",
      out.mode == "L" and out.size == (w2, h2)
      and info["pixels_saved_pct"] > 70, str(info))
small, info2 = C.prepare_lens_image(Image.new("RGB", (800, 1000), "white"))
check("anh nho giu nguyen kich thuoc", small.size == (800, 1000)
      and info2["scale"] == 1.0)

# --- tich hop Translator: chia doan loi + nghi cham (Google gia) ---
from app.translator import Translator, TranslationMemory  # noqa: E402
from app.translator import InvalidResponseError, RateLimitedError  # noqa: E402

SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": False, "specialty": "general",
            "google_batch": False}
tr = Translator(dict(SETTINGS),
                tm=TranslationMemory(os.path.join(_tmp, "tm1693.db")))
tr._glitch_sleep = lambda secs: None
sent = []


def fake_call(text, src, dst):
    sent.append(text)
    if len(text) > 200:
        raise InvalidResponseError("Google tra ve hong")
    return "DICH: " + text[:40]


out = tr._google_chunk(fake_call, long_seg, "en", "vi")
check("doan hong chia rieng cuu duoc, khong gui lai ca trang",
      out.startswith("DICH:") and tr.stats1693["split_saved"] == 1
      and len(sent) >= 3, "sent=%d out=%r" % (len(sent), out[:60]))
sent.clear()


def blocked_call(text, src, dst):
    sent.append(text)
    raise RateLimitedError("429")


try:
    tr._google_chunk(blocked_call, long_seg, "en", "vi")
    _raised = False
except RateLimitedError:
    _raised = True
check("bi chan 429 khong chia doan, khong gui them",
      _raised and len(sent) == 1 and tr.stats1693["split_retries"] == 1)
# nghi cham: monitor gia tra 90s mot lan
_rests = []
tr._slow_google.record = lambda d: 90.0
tr.online_policy.wait_change = lambda secs: _rests.append(secs)
out2 = tr._google_chunk(lambda t, s, d: "OK", "Hello world.", "en", "vi")
check("Google cham -> nghi ngan ghi nhan, van tra ban dich",
      out2 == "OK" and _rests == [90.0]
      and tr.stats1693["slow_rests"] == 1)


print("\n%d/%d PASS" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    print("FAIL:", FAIL)
    sys.exit(1)
