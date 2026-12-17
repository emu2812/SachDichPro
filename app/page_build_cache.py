"""1.6.8.6 B: nho trang PDF da dung + da qua cong kiem (export-anytime).

Xuat lai phan da dich (cache-only) truoc day dung lai + kiem lai tung
trang (~15 s/trang sach that) du ban dich khong doi. Module nay luu
trang da dung xong (PDF 1 trang, sau to vang) kem "delta" bao cao cua
dung trang do, khoa theo:
- van tay S6 cua trang goc (output_audit._page_fingerprint),
- toan bo opts anh huong dau ra + cai dat translator + book_id,
- trang thai file ban dich da luu (translate_cache.db, user_edits.db:
  kich thuoc + mtime) - ban sua/TM doi thi khoa doi, khong phuc vu trang cu,
- phien ban app.
Chi dung cho xuat cache-only (ban dich da co, 0 luot Google/Lens): ban
dich cua trang xac dinh boi du lieu da luu o tren. Trang nao delta bao
cao khong mo ta duoc chac chan (kieu la, sua tai cho) thi KHONG nho -
dung lai nhu cu, khong doan.
Tran 300 MB, don cu nhat nhu nho anh da ve (pic_redraw).
"""
import copy
import hashlib
import json
import os
from collections import Counter

# Khoa tam thoi cua 1 trang, bi pop sau trang / cuoi file - khong vao delta.
_TRANSIENT = {
    "_flag_marks", "_flag_detail", "_flag_bb", "_flag_where", "_inv",
    "_inv_plan", "_dnh_plan", "_lone_txt", "_split_kept_where",
    "_form_marks", "_pmt2_ctx", "_ws_trans_page", "_silent_errors",
}
_MAX_BYTES = 300 * 1024 * 1024


def _dir():
    from . import config

    return os.path.join(config.BASE_DIR, "cache", "page_build")


def _stat_sig(path):
    try:
        st = os.stat(path)
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def translation_state_sig():
    from . import config

    base = config.BASE_DIR
    return {
        "tm": _stat_sig(config.CACHE_DB),
        "tm_wal": _stat_sig(config.CACHE_DB + "-wal"),
        "edits": _stat_sig(os.path.join(base, "user_edits.db")),
        "edits_wal": _stat_sig(os.path.join(base, "user_edits.db-wal")),
    }


def _jsonable(v):
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_jsonable(x) for x in sorted(v, key=repr)] \
            if isinstance(v, set) else [_jsonable(x) for x in v]
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return {"__repr__": repr(v)}


def make_key(src_page, pno, opts, translator, state_sig=None):
    """Khoa trang hoac None neu khong chac (loi van tay/khoa la)."""
    try:
        from . import config
        from .output_audit import _page_fingerprint

        drop = {"page_range", "word_struct_dir", "_word_only", "overwrite",
                "_dnh_keep"}
        clean_opts = {k: v for k, v in (opts or {}).items() if k not in drop}
        payload = {
            "v": config.VERSION,
            "pno": int(pno),
            "src_fp": _page_fingerprint(src_page),
            "opts": _jsonable(clean_opts),
            "settings": _jsonable(getattr(translator, "settings", {}) or {}),
            "book_id": getattr(translator, "_book_id", None),
            "state": state_sig if state_sig is not None
            else translation_state_sig(),
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         default=repr).encode("utf-8", "replace")
        return hashlib.sha256(raw).hexdigest()
    except Exception:  # noqa: BLE001 - nho chi la phu tro
        return None


def snapshot(report):
    """Chup bao cao truoc trang (bo khoa tam/chua doi tuong song)."""
    return {k: copy.deepcopy(v) for k, v in (report or {}).items()
            if k not in _TRANSIENT and not k.startswith("_ws")}


def _page_keys(pno):
    return {pno, pno + 1, str(pno), str(pno + 1)}


def make_delta(before, report, pno):
    """Delta bao cao cua 1 trang, hoac None neu khong mo ta chac duoc.

    Quy tac chat: so nguyen -> chenh; danh sach -> phan noi them (phan cu
    phai la tien to nguyen ven); dict -> khoa cua dung trang nay them/doi;
    Counter -> chenh; set -> phan tu them; _fs_* (do thi co chu) -> cong
    don tung muc. Bat ky thay doi nao khac -> None (khong nho trang).
    """
    delta = {"ints": {}, "lists": {}, "dicts": {}, "counters": {},
             "sets": {}, "fs": {}, "scalars": {}}
    keys = _page_keys(pno)
    for k, after in (report or {}).items():
        if k in _TRANSIENT or k.startswith("_ws"):
            continue
        had = k in before
        prev = before.get(k)
        if isinstance(after, bool) or after is None or isinstance(after, str):
            if not had or prev != after:
                if k.startswith("_"):
                    return None
                delta["scalars"][k] = after
        elif isinstance(after, int):
            d = after - (prev if isinstance(prev, int) else 0)
            if d:
                delta["ints"][k] = d
        elif isinstance(after, float):
            if not had or prev != after:
                return None
        elif isinstance(after, Counter):
            prev_c = prev if isinstance(prev, Counter) else Counter()
            d = {kk: after[kk] - prev_c.get(kk, 0) for kk in after
                 if after[kk] - prev_c.get(kk, 0)}
            if any(v < 0 for v in d.values()):
                return None
            if d:
                delta["counters"][k] = d
        elif isinstance(after, list):
            prev_l = prev if isinstance(prev, list) else []
            if after[:len(prev_l)] != prev_l:
                return None
            if len(after) > len(prev_l):
                delta["lists"][k] = copy.deepcopy(after[len(prev_l):])
        elif isinstance(after, set):
            prev_s = prev if isinstance(prev, set) else set()
            if not prev_s <= after:
                return None
            if after - prev_s:
                delta["sets"][k] = sorted(after - prev_s, key=repr)
        elif isinstance(after, dict):
            prev_d = prev if isinstance(prev, dict) else {}
            if k in ("_fs_out", "_fs_src"):
                fd = {}
                for kk, vv in after.items():
                    pv = prev_d.get(kk) or [0, 0]
                    if not (isinstance(vv, list) and len(vv) == 2):
                        return None
                    d = [vv[0] - pv[0], vv[1] - pv[1]]
                    if d[0] < 0 or d[1] < 0:
                        return None
                    if d != [0, 0]:
                        fd[str(kk)] = d
                if fd:
                    delta["fs"][k] = fd
                continue
            changed = {}
            for kk, vv in after.items():
                if kk not in prev_d or prev_d[kk] != vv:
                    if kk not in keys:
                        return None
                    changed[kk] = copy.deepcopy(vv)
            if any(kk not in after for kk in prev_d):
                return None
            if changed:
                # Khoa dict int/str phai song qua JSON: ghi kem kieu khoa.
                delta["dicts"][k] = [[type(kk).__name__, kk, vv]
                                      for kk, vv in changed.items()]
        else:
            if not had or prev != after:
                return None
    # Khoa bi xoa giua trang -> khong chac.
    for k in before:
        if k not in (report or {}) and k not in _TRANSIENT:
            return None
    try:
        json.dumps(delta, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    return delta


def apply_delta(report, delta):
    for k, d in (delta.get("ints") or {}).items():
        report[k] = int(report.get(k) or 0) + int(d)
    for k, items in (delta.get("lists") or {}).items():
        report.setdefault(k, []).extend(copy.deepcopy(items))
    for k, entries in (delta.get("dicts") or {}).items():
        tgt = report.setdefault(k, {})
        for ktype, kk, vv in entries:
            tgt[int(kk) if ktype == "int" else kk] = copy.deepcopy(vv)
    for k, d in (delta.get("counters") or {}).items():
        c = report.setdefault(k, Counter())
        for kk, vv in d.items():
            c[kk] = c.get(kk, 0) + int(vv)
    for k, items in (delta.get("sets") or {}).items():
        report.setdefault(k, set()).update(items)
    for k, fd in (delta.get("fs") or {}).items():
        h = report.setdefault(k, {})
        for kk, d in fd.items():
            try:
                key = float(kk)
            except ValueError:
                key = kk
            cur = h.setdefault(key, [0, 0])
            cur[0] += d[0]
            cur[1] += d[1]
    for k, v in (delta.get("scalars") or {}).items():
        report[k] = v
    return report


def get(key):
    """(pdf_bytes, delta, fingerprint) hoac None."""
    if not key:
        return None
    try:
        d = _dir()
        with open(os.path.join(d, key + ".json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        with open(os.path.join(d, key + ".pdf"), "rb") as fh:
            data = fh.read()
        if not data or not isinstance(meta, dict) \
                or not isinstance(meta.get("delta"), dict):
            return None
        return data, meta["delta"], meta.get("fp")
    except Exception:  # noqa: BLE001
        return None


def put(key, pdf_bytes, delta, fingerprint):
    if not key or not pdf_bytes or delta is None:
        return False
    try:
        d = _dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, key + ".pdf.tmp"), "wb") as fh:
            fh.write(pdf_bytes)
        os.replace(os.path.join(d, key + ".pdf.tmp"),
                   os.path.join(d, key + ".pdf"))
        with open(os.path.join(d, key + ".json.tmp"), "w",
                  encoding="utf-8") as fh:
            json.dump({"delta": delta, "fp": fingerprint}, fh,
                      ensure_ascii=False)
        os.replace(os.path.join(d, key + ".json.tmp"),
                   os.path.join(d, key + ".json"))
        files = []
        for f in os.listdir(d):
            fp = os.path.join(d, f)
            try:
                files.append((os.path.getmtime(fp), os.path.getsize(fp), fp))
            except OSError:
                pass
        total = sum(sz for _m, sz, _p in files)
        for _m, sz, fp in sorted(files):
            if total <= _MAX_BYTES:
                break
            try:
                os.remove(fp)
                total -= sz
            except OSError:
                pass
        return True
    except Exception:  # noqa: BLE001
        return False
