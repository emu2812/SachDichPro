"""Nhịp chậm cho sách dài (1.6.8.4) — kiểm trên PC, Google/Lens giả, không mạng.

Chứng minh: nhịp Google/Lens giãn đúng khi BẬT và về nhịp thường khi TẮT;
nghỉ đúng mốc 20 trang, không nghỉ khi xong đợt; Tạm dừng/Dừng cắt nghỉ ngay;
thông báo nghỉ đúng số trang + giờ dịch tiếp; đầu ra dịch giống hệt nhịp
thường (chỉ khác thời gian); công tắc mặc định TẮT + lời mời ở D2 trong GUI.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, i18n, ocr_lens, slow_pace  # noqa: E402
from app.google_batch import GOOGLE_PACE, GoogleBatcher, RequestPace  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


# --- mặc định TẮT + giá trị nhịp
check("mặc định TẮT", config.DEFAULT_SETTINGS["slow_pace_long_book"] is False
      and not slow_pace.enabled({}) and not slow_pace.enabled({"slow_pace_long_book": 1}))
check("bật đúng khi True", slow_pace.enabled({"slow_pace_long_book": True}))
check("nhịp chậm giãn hơn nhịp thường",
      slow_pace.SLOW_GOOGLE_GAP_S > slow_pace.NORMAL_GOOGLE_GAP_S
      and slow_pace.SLOW_LENS_GAP_S > slow_pace.NORMAL_LENS_GAP_S,
      f"{slow_pace.SLOW_GOOGLE_GAP_S}/{slow_pace.SLOW_LENS_GAP_S}")

# --- apply đặt nhịp toàn tiến trình, tắt trả về nhịp thường
g, l = slow_pace.apply(True)
check("apply BẬT: Google 12s Lens 10s", (g, l) == (12.0, 10.0)
      and GOOGLE_PACE.gap == 12.0 and ocr_lens.min_gap_s() == 10.0)
g, l = slow_pace.apply(False)
check("apply TẮT: Google 5s Lens 4s", (g, l) == (5.0, 4.0)
      and GOOGLE_PACE.gap == 5.0 and ocr_lens.min_gap_s() == 4.0)

# --- nhịp thật đo bằng đồng hồ giả: 3 lượt gọi cách nhau đúng gap
for gap, want in ((5.0, [0.0, 5.0, 10.0]), (12.0, [0.0, 12.0, 24.0])):
    fc = FakeClock()
    pace = RequestPace(clock=fc.now, sleep=fc.sleep)
    pace.set_gap(gap)
    starts = []
    for _ in range(3):
        with pace.turn():
            starts.append(fc.t)
    check(f"nhịp {gap:.0f}s: lượt gọi đúng mốc", starts == want, str(starts))

# --- đầu ra giống hệt nhịp thường (Google giả, chỉ khác thời gian)
segs = [f"Câu số {i} về miễn dịch. " + "Nội dung dài để chia lô. " * 12 for i in range(30)]


def run_batch(gap):
    fc = FakeClock()
    pace = RequestPace(clock=fc.now, sleep=fc.sleep)
    pace.set_gap(gap)
    calls = []

    def send(text):
        calls.append(text)
        return "\n\n".join("VI:" + ln for ln in text.split("\n\n"))

    out = GoogleBatcher(send, pace=pace).translate_many(segs)
    return out, fc.t, len(calls)


out_n, t_n, c_n = run_batch(5.0)
out_s, t_s, c_s = run_batch(12.0)
check("đầu ra nhịp chậm = nhịp thường", out_n == out_s and c_n == c_s,
      f"{c_n}/{c_s} lượt")
check("nhịp chậm tốn thời gian hơn", t_s > t_n, f"{t_n}->{t_s}")

# --- mốc nghỉ: đúng 20/40 trang, không nghỉ khi xong đợt
check("nghỉ đúng mốc 20 trang",
      [slow_pace.rest_due(d, 387) for d in (19, 20, 21, 40)]
      == [False, True, False, True])
check("không nghỉ khi đã xong đợt",
      not slow_pace.rest_due(20, 20) and not slow_pace.rest_due(0, 387))

# --- nghỉ đủ 4 phút + thông báo đúng số
fc = FakeClock()
ctl = slow_pace.RestController(clock=fc.now, sleep=fc.sleep)
notes = []
rested = ctl.after_page(20, 387, notify=lambda *a: notes.append(a))
check("nghỉ đủ 240s", rested and fc.t == 240.0 and ctl.rests_done == 1,
      f"t={fc.t}")
check("thông báo nghỉ đúng trang/giờ",
      len(notes) == 1 and notes[0][0] == 20 and notes[0][1] == 387
      and notes[0][2] == 240.0 and len(notes[0][3]) == 5, str(notes))
check("chưa tới mốc thì không nghỉ",
      not ctl.after_page(21, 387) and fc.t == 240.0)

# --- Tạm dừng / Dừng hẳn cắt nghỉ ngay (<= 1 tick 0,2s sau khi bấm)
for label, kw in (("Tạm dừng", "should_pause"), ("Dừng hẳn", "should_stop")):
    fc = FakeClock()
    ctl = slow_pace.RestController(clock=fc.now, sleep=fc.sleep)
    flag = {"on": False}

    def sleep_then_press(s, _fc=fc, _flag=flag):
        _fc.sleep(s)
        if _fc.t >= 1.0:
            _flag["on"] = True

    ctl._sleep = sleep_then_press
    ctl.after_page(20, 387, **{kw: lambda: flag["on"]})
    check(f"{label} cắt nghỉ ngay", fc.t <= 1.2, f"t={fc.t}")

# --- i18n đủ 3 ngôn ngữ + GUI nối công tắc/lời mời/điểm nghỉ
for lang in ("vi", "en", "fr"):
    for key in ("chk_slow_pace", "hint_slow_pace", "ask_slow_pace_title",
                "ask_slow_pace_body", "log_slow_pace_on",
                "log_slow_pace_rest", "status_slow_pace_rest"):
        check(f"i18n {lang} có {key}", bool(i18n.STRINGS[lang].get(key)))
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "gui.py"),
           encoding="utf-8").read()
check("GUI có công tắc Nâng cao", "slow_pace_var" in src and "chk_slow_pace" in src)
check("D2 mời bật một chạm, không ép",
      "ask_slow_pace_body" in src and "auto_value=False" in src)
check("điểm nghỉ sau trang + thông báo kèm lượng trong ngày",
      "_slow_pace_after_page(done, total_pages)" in src
      and "log_slow_pace_rest" in src and "paras=_d[\"paras\"]" in src)

slow_pace.apply(False)  # trả nhịp thường cho các bộ kiểm sau
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
