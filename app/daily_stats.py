"""D4 (1.6.8.4): dem luong dich trong ngay (trang, doan, lan bi chan).
Luu JSON nho trong thu muc du lieu app; ngay moi tu reset. Khong ghi noi
dung sach. Loi ghi/doc khong bao gio lam hong dot dich."""
import datetime
import json
import os

from . import config


def _path():
    return os.path.join(config.BASE_DIR, "daily_stats.json")


def _today():
    return datetime.date.today().isoformat()


def load():
    out = {"date": _today(), "pages": 0, "paras": 0, "blocked": 0, "blocked_at": []}
    try:
        with open(_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and data.get("date") == _today():
            out = {"date": _today(), "pages": int(data.get("pages") or 0),
                   "paras": int(data.get("paras") or 0),
                   "blocked": int(data.get("blocked") or 0),
                   "blocked_at": list(data.get("blocked_at") or [])}
    except Exception:  # noqa: BLE001
        pass
    # 1.6.8.4 huong 1+3: luong goi Google/Lens hom nay + lan chan gan nhat
    # (so luong goi app/volume_budget.py) cho dong tong ket cuoi dot.
    try:
        from . import volume_budget as _vb

        _t = _vb.today_totals()
        out["chars"] = _t["chars"]
        out["requests"] = _t["requests"]
        out["lens"] = _t["lens"]
        out["last_block"] = _vb.last_block()
    except Exception:  # noqa: BLE001
        out.update({"chars": 0, "requests": 0, "lens": 0, "last_block": None})
    return out


def _save(data):
    data = {k: data.get(k) for k in ("date", "pages", "paras", "blocked", "blocked_at")}
    try:
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        tmp = _path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, _path())
    except Exception:  # noqa: BLE001
        pass
    return data


def add(pages=0, paras=0, blocked=0):
    data = load()
    data["pages"] += int(pages or 0)
    data["paras"] += int(paras or 0)
    if blocked:
        data["blocked"] += int(blocked)
        data["blocked_at"].append(datetime.datetime.now().strftime("%H:%M"))
        data["blocked_at"] = data["blocked_at"][-20:]
    return _save(data)
