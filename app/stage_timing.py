"""S10 (1.6.8.5): thoi gian theo giai doan, mot dong cuoi dot.

Chi DO, khong them kiem tra chat luong, khong doi hanh vi dich/ghi.
Moi giai doan cong don giay thuc (monotonic) + so luot; cuoi dot gui
log mot dong: Lens / cho nhip / Google dap / ghi / kiem tra lai /
kiem cuoi / tong do duoc. Tong giai doan co the nho hon tong dot
(phan khong gan giai doan: trich khoi, bo cuc, cho nguoi dung...),
dong log ghi ro ca tong dot de doi chieu, khong hua tong khop tuyet doi
khi cac giai doan long nhau (vd ghi chua Lens/Google ben trong thi
giay ghi bao gom ca hai - ghi chu "long nhau" trong dong log).
"""
from __future__ import annotations

import math
import threading
import time
from contextlib import contextmanager

STAGES = ("lens", "pace_wait", "google", "write", "build",
          "picture", "recheck", "final_check", "cache_avoided")
_LABELS = {
    "lens": "Lens",
    "pace_wait": "cho nhip",
    "google": "Google dap",
    "write": "ghi file",
    "recheck": "kiem tra lai",
    "final_check": "kiem cuoi",
    "build": "dung trang",
    "picture": "chu trong hinh",
    "cache_avoided": "luot tranh duoc nho cache",
}

_lock = threading.Lock()
_secs = {s: 0.0 for s in STAGES}
_calls = {s: 0 for s in STAGES}
_started = None
_generation = 0


def reset():
    global _started, _generation
    with _lock:
        _generation += 1  # stage dang mo cua dot cu khong cong vao dot moi
        for s in STAGES:
            _secs[s] = 0.0
            _calls[s] = 0
        _started = time.monotonic()


def add(stage, seconds, calls=1):
    if stage not in _secs or seconds is None:
        return
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return
    if seconds < 0 or not math.isfinite(seconds):
        return
    try:
        calls = int(calls)
    except (TypeError, ValueError):
        return
    if calls < 0:
        return
    with _lock:
        _secs[stage] += seconds
        _calls[stage] += calls


@contextmanager
def stage(name):
    t0 = time.monotonic()
    with _lock:
        gen = _generation
    try:
        yield
    finally:
        with _lock:
            same = gen == _generation
        if same:
            add(name, time.monotonic() - t0)


def snapshot():
    with _lock:
        secs = dict(_secs)
        calls = dict(_calls)
        started = _started
    wall = (time.monotonic() - started) if started else 0.0
    return {"secs": secs, "calls": calls, "wall_s": wall,
            "staged_s": sum(secs.values())}


def format_line(snap=None):
    snap = snap or snapshot()
    parts = []
    for s in STAGES:
        parts.append("%s %.1fs (%d luot)" % (_LABELS[s], snap["secs"][s],
                                             snap["calls"][s]))
    return ("Thoi gian theo giai doan: " + " · ".join(parts)
            + " · tong giai doan %.1fs · tong dot %.1fs"
              " (giai doan co the long nhau, vd ghi file chua Lens/Google)"
            % (snap["staged_s"], snap["wall_s"]))
