"""1.6.8: Lịch sử các bản đã dịch (DEFERRED_vi mục 1).

Lưu ở <thư mục dữ liệu app>/history.json (cạnh settings.json), ghi NGUYÊN TỬ (file tạm +
os.replace). Mỗi mục CHỈ có: thời điểm, đường dẫn file gốc, đường dẫn bản dịch, trạng
thái file (xong / còn phần chưa dịch / lỗi). KHÔNG lưu chữ sách. Giữ tối đa MAX_ITEMS mục
mới nhất. File hỏng -> giữ lại bản hỏng (history.json.bad) và bắt đầu danh sách mới,
không bao giờ làm app lỗi. Không gửi gì lên mạng.
"""

from __future__ import annotations

import json
import os
import time

MAX_ITEMS = 300
STATUSES = ("ok", "partial", "error")


def history_path():
    from . import config

    return os.path.join(os.path.dirname(config.SETTINGS_PATH), "history.json")


def load(path=None):
    p = path or history_path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ValueError("bad")
        return [it for it in items if isinstance(it, dict) and it.get("dst")]
    except Exception:  # noqa: BLE001 - file hong: giu lai, bat dau moi
        try:
            os.replace(p, p + ".bad")
        except OSError:
            pass
        return []


def _save(items, path=None):
    p = path or history_path()
    tmp = p + ".tmp"
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": items[:MAX_ITEMS]}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def add(entries, path=None, now=None):
    """entries: [(src, dst, status)]. Mục cùng bản dịch (dst) cũ bị thay bằng mục mới
    (đưa lên đầu). Trả số mục đã ghi (0 nếu ghi lỗi)."""
    t = time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))
    new = []
    for src, dst, status in entries or []:
        if not dst:
            continue
        new.append({"time": t, "src": os.path.abspath(src) if src else "", "dst": os.path.abspath(dst),
                    "status": status if status in STATUSES else "ok"})
    if not new:
        return 0
    seen = {os.path.normcase(e["dst"]) for e in new}
    items = new + [it for it in load(path) if os.path.normcase(it["dst"]) not in seen]
    return len(new) if _save(items, path) else 0


def remove(dst, path=None):
    items = [it for it in load(path) if os.path.normcase(it["dst"]) != os.path.normcase(dst)]
    return _save(items, path)


def clear(path=None):
    return _save([], path)


def view(path=None):
    """Danh sách để hiện: thêm 'exists' (bản dịch còn trên đĩa không)."""
    out = []
    for it in load(path):
        d = dict(it)
        d["exists"] = os.path.exists(it["dst"])
        out.append(d)
    return out
