"""1.6.8.2 GLANE-Q1 (PC 2026-12-10 00:59, hang dump E-APP-04 'khong phan hoi 62 s'): Quet nhanh -> dich goi
translator.translate_text NGAY TREN LUONG GIAO DIEN; Google doi CAPTCHA -> cua so dong cung toi 600 s.
Dung: dich o luong nen, giao dien van chay.
GUI that (Tk), translate_text gia CHAN 4 s (nhu cho xac minh), khong mang:
  Q1 _quick_translate_text tra ve ngay (< 1 s) khi translate_text dang chan
  Q2 trong luc cho, vong su kien Tk van chay (after() cu 100 ms deu chay)
  Q3 xong -> ket qua vao quick_out qua _poll_queue that
  Q4 bam lan 2 khi lan 1 chua xong -> khong goi translate_text lan 2
  Q5 loi dich -> 1 hop showerror (nhu cu), busy duoc tha
Chay: python tests/test_v1682_glaneq1.py -> "PASSED n/m".  SD_SRC=<cay cu> -> FAIL (Q1/Q2).
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi"}, _f)

from app import gui as G  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def pump(a, sec):
    end = time.time() + sec
    while time.time() < end:
        a.update()
        time.sleep(0.02)


def main():
    a = G.App()
    a.update()
    calls = []
    release = threading.Event()

    def fake_tt(text, *args, **kw):
        calls.append(text)
        release.wait(4.0)
        if text.startswith("ERR"):
            raise RuntimeError("gia lap loi dich")
        return "VI:" + text

    boxes = []
    with patch.object(a.translator, "translate_text", fake_tt), \
            patch.object(G.messagebox, "showerror", lambda *x, **k: boxes.append(x)), \
            patch.object(G.messagebox, "showinfo", lambda *x, **k: boxes.append(x)):
        a.quick_in.delete("1.0", "end")
        a.quick_in.insert("1.0", "The heart pumps blood.")
        ticks = []
        t0 = time.time()

        def tick():
            ticks.append(time.time())
            if time.time() - t0 < 3.0:
                a.after(100, tick)
        a.after(100, tick)
        a._quick_translate_text()
        dt = time.time() - t0
        check("Q1 _quick_translate_text tra ve ngay khi dich dang chan", dt < 1.0, f"{dt:.2f}s")
        a._quick_translate_text()  # lan 2 khi lan 1 chua xong
        pump(a, 2.0)
        check("Q2 vong su kien Tk van chay trong luc cho dich", len(ticks) >= 10, f"ticks={len(ticks)}")
        check("Q4 bam lan 2 khi chua xong -> khong goi dich lan 2", len(calls) == 1, calls)
        release.set()
        pump(a, 1.5)
        out = a.quick_out.get("1.0", "end").strip()
        check("Q3 ket qua vao quick_out", out == "VI:The heart pumps blood.", repr(out))
        release.clear()
        a.quick_in.delete("1.0", "end")
        a.quick_in.insert("1.0", "ERR x")
        a._quick_translate_text()
        release.set()
        pump(a, 1.5)
        check("Q5 loi dich -> 1 hop showerror, busy tha", len(boxes) == 1 and not getattr(a, "_quick_tr_busy", False),
              (boxes, getattr(a, "_quick_tr_busy", None)))
    try:
        a.destroy()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
