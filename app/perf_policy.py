"""Chinh sach so luong / giai phong mo hinh - MOT diem duy nhat (PERF, v1.6.7).

Moi noi chay tinh toan nang hoi so luong o day:
  - "tesseract": OMP_THREAD_LIMIT cho tien trinh tesseract (ocr_engine.tess_invocation)
  - "onnx":      intra_op_num_threads cua onnxruntime (RapidOCR, DocLayout-YOLO)
  - "ct2":       intra_threads cua ctranslate2 (dich offline OPUS/VinAI/M2M100)
  - "llama":     -t cua llama-server (OCR "Ky nhat", ocr_vlm)

Mac dinh = min(4, so CPU logic cua tien trinh, han muc CPU container) - may user
(i5-5300U 2 nhan/4 luong) -> 4. So luong CHI doi toc do, KHONG doi ket qua
(do that PERF: byte-identical 1/2/4 luong - xem REPORT_PERF.md).

Che do toc do (P5 "Nhuong may"/"Toan luc") chi can goi ``set_thread_cap(n)``
(None = mac dinh). Doi tran -> cac module da dang ky ``on_change`` tu bo mo
hinh da nap (nap lai voi so luong moi o trang/khoi KE TIEP, khong cat giua
chung). Bien moi truong (chi nha phat trien / test / do dac):
  SACHDICH_THREADS=<n>          ep moi loai
  SACHDICH_THREADS_<KIND>=<n>   ep 1 loai (TESSERACT/ONNX/CT2/LLAMA)
  SACHDICH_LLAMA_THREADS=<n>    (giu tuong thich cu)
  OMP_THREAD_LIMIT da dat san trong moi truong -> tesseract giu nguyen gia tri do.
"""

import os
import threading

KINDS = ("tesseract", "onnx", "ct2", "llama")
DEFAULT_MAX = 4  # may user 2 nhan/4 luong; tren 4 luong khong do duoc loi them

_lock = threading.Lock()
_UNSET = object()
# P5: "yield" = None (chua dat - hanh vi cu: tesseract ke thua, llama Below normal)
# | True (Nhuong may: tien trinh con tinh toan Below normal) | False (Toan luc: Normal).
_state = {"cap": None, "pending": _UNSET, "yield": None}
_change_hooks = []
_release_hooks = []
_priority_hooks = []

# Windows priority class (CreateProcess dwCreationFlags / SetPriorityClass).
# KHONG BAO GIO dung IDLE (0x40) hay REALTIME (0x100) / HIGH (0x80).
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
NORMAL_PRIORITY_CLASS = 0x00000020
PRIORITY_CLASS_MASK = 0x00000040 | 0x00004000 | 0x00000020 | 0x00008000 | 0x00000080 | 0x00000100
YIELD_THREADS = 2  # "Nhuong may": 2/4 luong (user 22:59)


def cgroup_cpu_limit():
    """Han muc CPU cua container (Linux cgroup v2 cpu.max, lam tron len) hoac None."""
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            q, per = f.read().split()[:2]
        if q != "max":
            return max(1, int(-(-int(q) // int(per))))
    except (OSError, ValueError):
        pass
    return None


def logical_cpus():
    """So CPU logic tien trinh duoc dung (affinity neu biet), >= 1."""
    n = None
    fn = getattr(os, "process_cpu_count", None)  # Python 3.13+
    if fn is not None:
        try:
            n = fn()
        except Exception:  # noqa: BLE001
            n = None
    if not n and hasattr(os, "sched_getaffinity"):
        try:
            n = len(os.sched_getaffinity(0))
        except Exception:  # noqa: BLE001
            n = None
    if not n:
        n = os.cpu_count() or 1
    return max(1, int(n))


def _env_int(name):
    v = os.environ.get(name, "").strip()
    return int(v) if v.isdigit() and int(v) > 0 else None


def default_threads():
    """min(4, CPU logic, han muc container)."""
    n = min(DEFAULT_MAX, logical_cpus())
    lim = cgroup_cpu_limit()
    if lim:
        n = min(n, lim)
    return max(1, n)


# P5 quality-first: llama-server (Ky nhat) -t 4 vs -t 2 CHUA do duoc giong het tung byte
# (VM thieu RAM; PERF heavy_perf loi no_files). Phep cong so thuc trong ggml co the doi thu tu
# theo so luong -> co the doi chu doc ra. Nen MAC DINH Ky nhat GIU -t co dinh o moi che do,
# Nhuong may chi ha muc uu tien (BELOW_NORMAL, doi ngay tren server dang chay). Bat True CHI
# khi da do tren may that -t 4 == -t 2 (realpc/pc_p5_run.ps1 -Step llama) -> server khoi lai
# giua 2 trang voi -t moi (ma da co + test).
LLAMA_FOLLOWS_CAP = False


def threads_for(kind):
    """So luong cho ``kind`` (xem KINDS). Thu tu: env ep -> tran (P5) -> mac dinh."""
    forced = _env_int(f"SACHDICH_THREADS_{str(kind).upper()}") or _env_int("SACHDICH_THREADS")
    if kind == "llama":
        forced = _env_int("SACHDICH_LLAMA_THREADS") or forced
    if forced:
        return forced
    n = default_threads()
    cap = _state["cap"]
    if kind == "llama" and not LLAMA_FOLLOWS_CAP:
        cap = None
    if cap:
        n = max(1, min(n, int(cap)))
    return n


def thread_cap():
    return _state["cap"]


def set_thread_cap(n):
    """Dat tran so luong (None/0 = mac dinh). Tra True neu co doi (da goi hook).
    Goi khi KHONG co tinh toan dang chay (khong co dot / diem an toan
    checkpoint()); dang chay thi dung request_thread_cap()."""
    n = int(n) if n else None
    with _lock:
        _state["pending"] = _UNSET
        if n == _state["cap"]:
            return False
        _state["cap"] = n
        hooks = list(_change_hooks)
    for h in hooks:
        try:
            h()
        except Exception:  # noqa: BLE001 - hook loi khong duoc chan doi che do
            pass
    return True


def request_thread_cap(n):
    """P5: HEN doi tran so luong o DIEM AN TOAN ke tiep (dau trang OCR / truoc
    khoi dich ke tiep - checkpoint()); trang/khoi dang chay giu so luong cu."""
    n = int(n) if n else None
    with _lock:
        _state["pending"] = n
    return True


def pending_thread_cap():
    """Tran dang hen (None = mac dinh) hoac _UNSET -> tra (co_hen, gia_tri)."""
    p = _state["pending"]
    return (p is not _UNSET), (None if p is _UNSET else p)


def checkpoint():
    """Diem an toan GIUA 2 trang / 2 khoi: ap tran da hen (neu co). Tra True
    neu vua doi. Khong bao gio raise."""
    try:
        with _lock:
            p = _state["pending"]
            if p is _UNSET:
                return False
        return set_thread_cap(p)
    except Exception:  # noqa: BLE001
        return False


def set_yield(flag):
    """P5: Nhuong may (True) / Toan luc (False) cho do uu tien tien trinh con
    tinh toan (tesseract, llama-server). Doi -> goi hook (vd ocr_vlm doi do uu
    tien llama-server dang chay). Tra True neu co doi. KHONG doi ket qua."""
    flag = None if flag is None else bool(flag)
    with _lock:
        if _state["yield"] == flag:
            return False
        _state["yield"] = flag
        hooks = list(_priority_hooks)
    for h in hooks:
        try:
            h()
        except Exception:  # noqa: BLE001
            pass
    return True


def yielding():
    return _state["yield"]


def child_priority_flag(kind):
    """Co do uu tien cho CreateProcess cua tien trinh con tinh toan ``kind``
    ("tesseract" / "llama"). Chua dat (None): hanh vi cu - tesseract 0 (ke
    thua), llama Below normal (REPORT ocr_vlm 7.1)."""
    y = _state["yield"]
    if y is None:
        return BELOW_NORMAL_PRIORITY_CLASS if kind == "llama" else 0
    return BELOW_NORMAL_PRIORITY_CLASS if y else NORMAL_PRIORITY_CLASS


def on_priority(fn):
    """Dang ky ham goi khi do uu tien Nhuong may/Toan luc doi."""
    with _lock:
        if fn not in _priority_hooks:
            _priority_hooks.append(fn)
    return fn


def on_change(fn):
    """Dang ky ham goi khi so luong doi (bo mo hinh da nap voi so luong cu)."""
    with _lock:
        if fn not in _change_hooks:
            _change_hooks.append(fn)
    return fn


def on_release(fn):
    """Dang ky ham giai phong mo hinh khi app ranh (release_idle_models)."""
    with _lock:
        if fn not in _release_hooks:
            _release_hooks.append(fn)
    return fn


def release_idle_models():
    """Giai phong moi mo hinh OCR/dich/bo cuc dang giu trong RAM. CHI goi khi
    KHONG co job (vd xong job + ranh N phut). Lan dung sau tu nap lai.
    Tra ve so hook da chay thanh cong."""
    with _lock:
        hooks = list(_release_hooks)
    ok = 0
    for h in hooks:
        try:
            h()
            ok += 1
        except Exception:  # noqa: BLE001
            pass
    try:
        import gc

        gc.collect()
    except Exception:  # noqa: BLE001
        pass
    return ok


def tesseract_env(env):
    """Them OMP_THREAD_LIMIT vao ``env`` (dict) cho tien trinh tesseract, tru khi
    moi truong da dat san (nguoi dung / test). Tra ve env."""
    if "OMP_THREAD_LIMIT" not in os.environ:
        env["OMP_THREAD_LIMIT"] = str(threads_for("tesseract"))
    return env


def describe():
    """Tom tat (log / bao cao CI)."""
    return {
        "logical_cpus": logical_cpus(),
        "os_cpu_count": os.cpu_count(),
        "cgroup_limit": cgroup_cpu_limit(),
        "cap": _state["cap"],
        "yield": _state["yield"],
        **{k: threads_for(k) for k in KINDS},
        "omp_thread_limit_env": os.environ.get("OMP_THREAD_LIMIT"),
    }
