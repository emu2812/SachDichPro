"""S10: log thoi gian theo giai doan. Kiem tren PC, gia lap, khong mang.
Cay cu: khong co app.stage_timing -> FAIL ngay muc dau.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


try:
    from app import stage_timing as st
except Exception as e:  # noqa: BLE001
    check("co app.stage_timing", False, repr(e))
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    sys.exit(1)

check("co app.stage_timing", True)
st.reset()
with st.stage("lens"):
    time.sleep(0.05)
with st.stage("google"):
    time.sleep(0.03)
st.add("pace_wait", 1.25)
st.add("write", 2.0)
st.add("recheck", 0.5)
st.add("final_check", 0.25)
st.add("khong_co", 99)  # giai doan la -> bo qua, khong crash
st.add("lens", -5)  # am -> bo qua
snap = st.snapshot()
check("lens do duoc ~0.05s", 0.03 <= snap["secs"]["lens"] < 0.5, str(snap))
check("google do duoc ~0.03s", 0.01 <= snap["secs"]["google"] < 0.5)
check("pace_wait cong dung", abs(snap["secs"]["pace_wait"] - 1.25) < 1e-9)
check("tong giai doan = tong cac muc",
      abs(snap["staged_s"] - sum(snap["secs"].values())) < 1e-9)
check("tong giai doan hop ly (~4.08s)", 4.0 < snap["staged_s"] < 4.6,
      str(snap["staged_s"]))
check("dem luot dung", snap["calls"]["lens"] == 1
      and snap["calls"]["google"] == 1 and snap["calls"]["write"] == 1)
line = st.format_line(snap)
check("dong log du 6 giai doan + tong",
      all(k in line for k in ("Lens", "cho nhip", "Google dap", "ghi file",
                              "kiem tra lai", "kiem cuoi", "tong dot")), line)
print("LINE:", line)

# Gan that: RequestPace cho + GoogleBatcher gui -> pace_wait/google tang
from app.google_batch import GoogleBatcher, RequestPace  # noqa: E402

st.reset()
pace = RequestPace()
pace.set_gap(0.2)
calls = []


def send(text):
    calls.append(text)
    time.sleep(0.02)
    return "\n\n".join("VI " + ln for ln in text.split("\n\n"))


b = GoogleBatcher(send, pace=pace)
out = b.translate_many(["Segment one 500 mg", "Segment two 8 hours",
                        "Segment three dose"])
snap2 = st.snapshot()
check("batcher dich du 3 doan", len(out) == 3 and all(out), str(out))
check("google stage ghi luot gui that", snap2["calls"]["google"] >= 1
      and snap2["secs"]["google"] >= 0.015, str(snap2))
# luot hai bi cho nhip 0.2s
b.translate_many(["Segment four 1 g", "Segment five 2 g"])
snap3 = st.snapshot()
check("pace_wait ghi thoi gian cho nhip that",
      snap3["secs"]["pace_wait"] >= 0.15, str(snap3))
print("LINE2:", st.format_line(snap3))

st.reset()
snap4 = st.snapshot()
check("reset ve 0", snap4["staged_s"] == 0 and all(
    v == 0 for v in snap4["calls"].values()))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
