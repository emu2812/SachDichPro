"""1.6.8 Hẹn giờ bắt đầu dịch: app.schedule_start THẬT + GUI thật (xvfb), đồng hồ giả."""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import schedule_start as S  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


for t, want in (("00:30", (0, 30)), ("7h05", (7, 5)), ("23.15", (23, 15)), (" 0:00 ", (0, 0)), ("24:00", None),
                ("12:60", None), ("abc", None), ("", None), ("1230", None)):
    check(f"P parse {t!r} -> {want}", S.parse_hhmm(t) == want, S.parse_hhmm(t))
now = dt.datetime(2026, 12, 3, 22, 0)
check("N1 gio con toi -> hom nay", S.next_run((23, 30), now) == dt.datetime(2026, 12, 3, 23, 30))
check("N2 gio da qua -> ngay mai", S.next_run((0, 30), now) == dt.datetime(2026, 12, 4, 0, 30))
check("N3 dung bang gio hien tai -> ngay mai (khong chay ngay)", S.next_run((22, 0), now) == dt.datetime(2026, 12, 4, 22, 0))
check("N4 qua cuoi thang/nam", S.next_run((1, 0), dt.datetime(2026, 12, 31, 23, 0)) == dt.datetime(2027, 1, 1, 1, 0))

# ---- GUI
from tkinter import messagebox as _mb  # noqa: E402
from tkinter import simpledialog as _sd  # noqa: E402

from app import gui as G  # noqa: E402

clock = [dt.datetime(2026, 12, 3, 22, 0)]
G.App._SCHED_NOW = staticmethod(lambda: clock[0])
warns = []
_mb.showwarning = lambda *a, **k: warns.append(a)
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
app = G.App()
starts = []
app._start_job = lambda *a, **k: starts.append(1)
try:
    app.update()
    app.files = []
    _sd.askstring = lambda *a, **k: "00:30"
    check("G1 chua co file -> bao, khong hen", app._schedule_ask() is None and warns and getattr(app, "_sched_at", None) is None)
    app.files = ["/tmp/a.pdf", "/tmp/b.pdf"]
    _sd.askstring = lambda *a, **k: "25:00"
    n0 = len(warns)
    check("G2 gio sai -> bao, khong hen", app._schedule_ask() is None and len(warns) == n0 + 1)
    _sd.askstring = lambda *a, **k: "00:30"
    at = app._schedule_ask()
    check("G3 hen 00:30 luc 22:00 -> ngay mai 00:30", at == dt.datetime(2026, 12, 4, 0, 30), at)
    check("G4 thanh trang thai noi ro gio + so file", "00:30" in app.status_var.get() and "2 file" in app.status_var.get(),
          app.status_var.get())
    check("G5 trong luc cho -> giu may thuc", app._keep_awake_wanted() is True)
    clock[0] = dt.datetime(2026, 12, 4, 0, 29)
    check("G6 chua toi gio -> cho tiep", app._schedule_tick() is None and starts == [] and app._sched_at is not None)
    clock[0] = dt.datetime(2026, 12, 4, 0, 31)  # may ngu qua gio / dong ho nhay -> van chay
    check("G7 toi (qua) gio -> bam Bat dau 1 lan", app._schedule_tick() == "started" and starts == [1])
    check("G8 sau khi chay -> het hen, tha may", app._sched_at is None and app._keep_awake_wanted() is False)
    check("G9 tick lan nua -> khong chay lai", app._schedule_tick() is None and starts == [1])
    app._schedule_set((1, 0))
    check("G10 Huy hen -> True, het hen", app._schedule_cancel() is True and app._sched_at is None)
    app._schedule_set((1, 0))
    app.files = []
    clock[0] = dt.datetime(2026, 12, 4, 1, 5)
    check("G11 toi gio ma het file -> khong dich, ghi log", app._schedule_tick() == "nofiles" and starts == [1])
    app.files = ["/tmp/a.pdf"]
    app._schedule_set((2, 0))
    clock[0] = dt.datetime(2026, 12, 4, 2, 0)
    _ja = app._job_active
    app._job_active = lambda: True
    check("G12 toi gio ma dang dich -> khong bat dot moi", app._schedule_tick() == "running" and starts == [1])
    app._job_active = _ja
    from app import i18n as I

    ks = [k for k in I.STRINGS["vi"] if k.startswith("schedule_") or k.startswith("menu_schedule")]
    for lg in ("en", "fr"):
        check(f"S {lg} du {len(ks)} chuoi", all(I.STRINGS[lg].get(k) for k in ks))
    # control: neu bo kiem 'due' (luon dung) -> G6 phai hong
    _d = S.due
    S.due = lambda *a, **k: True
    app._schedule_set((5, 0))
    clock[0] = dt.datetime(2026, 12, 4, 2, 1)
    ctrl = app._schedule_tick() == "started"
    S.due = _d
    check("C1 control: bo kiem gio -> chay som (test bat duoc)", ctrl)
finally:
    app.destroy()
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
