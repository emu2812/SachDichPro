"""1.6.8 y 5: NHO chu ban da sua (CHI GOI Y, chu van vang, KHONG BAO GIO tu thay).

Khi ban bam "Ap dung" o tab Hieu chinh OCR, app so chu goc cu voi chu ban da sua: moi
cap 1 tu -> 1 tu ma tu cu la CHU VANG (OCR nghi ngo) duoc ghi vao tep cuc bo
``<du lieu app>/user_fixes.json`` (dem so lan). Lan sau gap dung chu vang do (tren bat ky
trang / sach nao), thanh trang thai khi di toi chu vang (F3) hien them goi y
"lan truoc ban sua thanh 'Y' (n lan)". App KHONG sua chu, KHONG bo vang, KHONG dich lai -
ban tu sua neu dong y. Tep chi nam tren may, khong gui di dau; xoa bang Tep > Quen cac chu da sua.
Khong bao gio raise ra ngoai.
"""

from __future__ import annotations

import difflib
import json
import os
import threading

MAX_SRC = 5000  # so chu goc toi da duoc nho (cu nhat bi bo)
MAX_LEN = 40
_EDGE = "\"'.,;:!?()[]{}«»“”‘’…"
_lock = threading.Lock()
_cache = {"path": None, "data": None}


def _path():
    from . import config

    return os.path.join(config.BASE_DIR, "user_fixes.json")


def _note(where, e):
    try:
        from . import silent_log

        silent_log.note(where, e)
    except Exception:  # noqa: BLE001
        pass


def _load():
    p = _path()
    if _cache["path"] == p and _cache["data"] is not None:
        return _cache["data"]
    data = {"v": 1, "pairs": {}}
    try:
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("pairs"), dict):
                data = {"v": 1, "pairs": {str(k): {str(a): int(b) for a, b in v.items()}
                                          for k, v in d["pairs"].items() if isinstance(v, dict)}}
    except Exception as e:  # noqa: BLE001 - tep hong -> bat dau rong, KHONG ghi de tep hong cho toi lan hoc moi
        _note("user_fixes._load", e)
    _cache.update(path=p, data=data)
    return data


def _save(data):
    p = _path()
    tmp = p + ".tmp"
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
        return True
    except Exception as e:  # noqa: BLE001
        _note("user_fixes._save", e)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def enabled(settings=None):
    try:
        return bool((settings or {}).get("remember_fixes", True))
    except Exception:  # noqa: BLE001
        return True


def _core(tok):
    return tok.strip(_EDGE)


def pairs_from_edit(old_text, new_text, yellow_words):
    """[(chu_cu, chu_moi)] - CHI thay 1 tu -> 1 tu, chu cu la chu vang. Ham thuan."""
    yel = {_core(str(w)) for w in (yellow_words or []) if _core(str(w))}
    if not yel:
        return []
    a = (old_text or "").split()
    b = (new_text or "").split()
    out = []
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace" or (i2 - i1) != (j2 - j1):
            continue
        for x, y in zip(a[i1:i2], b[j1:j2]):
            cx, cy = _core(x), _core(y)
            if cx and cy and cx != cy and cx in yel and len(cx) <= MAX_LEN and len(cy) <= MAX_LEN:
                out.append((cx, cy))
    return out


def learn(old_text, new_text, yellow_words, settings=None):
    """Ghi cac cap vao tep. Tra so cap da ghi. Khong raise."""
    try:
        if not enabled(settings):
            return 0
        prs = pairs_from_edit(old_text, new_text, yellow_words)
        if not prs:
            return 0
        with _lock:
            data = _load()
            P = data["pairs"]
            for x, y in prs:
                d = P.pop(x, {})  # dua len cuoi = moi nhat
                d[y] = d.get(y, 0) + 1
                P[x] = d
            while len(P) > MAX_SRC:
                P.pop(next(iter(P)))
            _save(data)
        return len(prs)
    except Exception as e:  # noqa: BLE001
        _note("user_fixes.learn", e)
        return 0


def suggest(word, settings=None):
    """(chu_goi_y, so_lan) hoac None. Chi tra khi 1 lua chon dan dau ro (khong hoa)."""
    try:
        if not enabled(settings):
            return None
        d = _load()["pairs"].get(_core(str(word or "")))
        if not d:
            return None
        best = sorted(d.items(), key=lambda kv: -kv[1])
        if len(best) > 1 and best[0][1] == best[1][1]:
            return None
        return best[0]
    except Exception as e:  # noqa: BLE001
        _note("user_fixes.suggest", e)
        return None


def count():
    try:
        return len(_load()["pairs"])
    except Exception:  # noqa: BLE001
        return 0


def forget_all():
    """Xoa tep da nho. Tra True neu xong (ke ca khi khong co tep)."""
    try:
        with _lock:
            p = _path()
            if os.path.exists(p):
                os.remove(p)
            _cache.update(path=p, data={"v": 1, "pairs": {}})
        return True
    except Exception as e:  # noqa: BLE001
        _note("user_fixes.forget_all", e)
        return False


def _reset_cache():
    _cache.update(path=None, data=None)
