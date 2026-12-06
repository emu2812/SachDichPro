"""1.6.8: Hẹn giờ bắt đầu dịch (DEFERRED_vi mục 4).

Chỉ cho PHIÊN này (không lưu): người dùng nhập giờ HH:MM, app tự bấm "Bắt đầu" đúng lúc
đó (hôm nay nếu giờ còn tới, không thì ngày mai). Kiểm bằng ĐỒNG HỒ THẬT mỗi CHECK_MS (không
dùng 1 bộ hẹn dài -> máy ngủ/đổi giờ vẫn đúng). Trong lúc chờ app giữ máy thức (theo ô
"Giữ máy thức" sẵn có).
"""

from __future__ import annotations

import datetime as _dt
import re

CHECK_MS = 15000
_RE = re.compile(r"^\s*(\d{1,2})\s*[:hH.]\s*(\d{2})\s*$")


def parse_hhmm(text):
    """'0:30' / '00:30' / '7h05' / '23.15' -> (h, m) hoặc None."""
    m = _RE.match(str(text or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h, mi


def next_run(hm, now=None):
    """datetime lần chạy kế tiếp (hôm nay nếu còn tới, không thì ngày mai)."""
    now = now or _dt.datetime.now()
    h, mi = hm
    t = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if t <= now:
        t += _dt.timedelta(days=1)
    return t


def due(at, now=None):
    now = now or _dt.datetime.now()
    return at is not None and now >= at
