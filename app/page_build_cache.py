"""1.6.8.6 B + 1.6.8.7: nho trang PDF da dung + da qua cong kiem.

Trang duoc nho NGAY trong dot dich thuong (truoc day chi nho khi xuat
cache-only nen xuat-ngay lan dau dung lai ca khoang ~800 s du sach
vua dich xong). Khoa theo van tay trang goc + opts + cai dat +
book_id + phien ban app. KHONG khoa theo trang thai TM/edits toan
cuc (mtime doi moi lan luu sua/dich them lam vo nho moi trang):
thay vao do, khi tai dung o xuat cache-only, delta duoc kiem chung
tung doan (ban sua tay moi/xoa, doan giu goc nay da co ban dich,
trang offline tam -> dung lai that, xem pdf_translate._pbc_delta_valid).
Trang nao delta bao cao khong mo ta duoc chac chan thi KHONG nho.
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

        # _cache_only chi la che do xuat (dot dich thuong khong co,
        # xuat-ngay co): de trong khoa thi trang nho luc dich khong
        # bao gio khop luc xuat (do Roitt 73-88: xuat lan dau dung
        # lai ca 16 trang du cache day).
        drop = {"page_range", "word_struct_dir", "_word_only", "overwrite",
                "_dnh_keep", "_cache_only"}
        clean_opts = {k: v for k, v in (opts or {}).items() if k not in drop}
        payload = {
            "v": config.VERSION,
            "pbc": 2,  # khoa 1.6.8.7: khong trang thai TM/edits toan cuc
            "pno": int(pno),
            "src_fp": _page_fingerprint(src_page),
            "opts": _jsonable(clean_opts),
            "settings": _jsonable(getattr(translator, "settings", {}) or {}),
            "book_id": getattr(translator, "_book_id", None),
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         default=repr).encode("utf-8", "replace")
        return hashlib.sha256(raw).hexdigest()
    except Exception:  # noqa: BLE001 - nho chi la phu tro
        return None



def tm_sig(translator):
    """Dau noi dung bo nho dich: [so dong, rowid lon nhat, tong do dai
    ban dich]. Khong doi -> khong co ban dich moi nao tu luc dung trang,
    doan giu goc (nhan khong vua/nhat quan) dung lai cung ket qua, khong
    can dung lai trang moi lan xuat (do Roitt p81/p86: 2 trang dung lai
    mai, ~22 s/lan xuat 16 trang). Loi -> None (kiem tung doan nhu cu)."""
    try:
        conn = translator.tm.conn
        row = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(rowid),0), "
            "COALESCE(SUM(LENGTH(trans)),0) FROM tm").fetchone()
        return [int(row[0]), int(row[1]), int(row[2])]
    except Exception:  # noqa: BLE001
        return None

def snapshot(report):
    """Chup bao cao truoc trang (bo khoa tam). Chi sao nong khung
    chua (list/dict/set/Counter): deepcopy toan bo bao cao moi trang
    la O(trang^2) tren sach day (para_records/warnings phinh dan).
    make_delta so sanh theo danh tinh truoc, chi deepcopy phan doi
    cua dung trang nay."""
    out = {}
    for k, v in (report or {}).items():
        if k in _TRANSIENT or k.startswith("_ws"):
            continue
        if isinstance(v, list):
            out[k] = list(v)
        elif isinstance(v, dict) and k in ("_fs_out", "_fs_src"):
            out[k] = {kk: list(vv) if isinstance(vv, list) else vv
                      for kk, vv in v.items()}
        elif isinstance(v, dict):
            out[k] = dict(v)
        elif isinstance(v, set):
            out[k] = set(v)
        elif isinstance(v, Counter):
            out[k] = Counter(v)
        else:
            out[k] = v
    return out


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
            if len(after) < len(prev_l) or any(
                    a is not b and a != b
                    for a, b in zip(after, prev_l)):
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
                if kk not in prev_d or (prev_d[kk] is not vv
                                        and prev_d[kk] != vv):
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


def put(key, pdf_bytes, delta, fingerprint, state_sig=None):
    if not key or not pdf_bytes or delta is None:
        return False
    try:
        d = _dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, key + ".pdf.tmp"), "wb") as fh:
            fh.write(pdf_bytes)
        os.replace(os.path.join(d, key + ".pdf.tmp"),
                   os.path.join(d, key + ".pdf"))
        if state_sig is not None:
            delta = dict(delta, _tm_sig=state_sig)
        with open(os.path.join(d, key + ".json.tmp"), "w",
                  encoding="utf-8") as fh:
            json.dump({"delta": delta, "fp": fingerprint}, fh,
                      ensure_ascii=False)
        os.replace(os.path.join(d, key + ".json.tmp"),
                   os.path.join(d, key + ".json"))
        # Don tran theo dot: quet+stat ca thu muc moi trang la O(n^2)
        # tren sach day. Chi quet khi du nhieu file de co the vuot tran.
        names = os.listdir(d)
        if len(names) < 400:
            return True
        files = []
        for f in names:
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
