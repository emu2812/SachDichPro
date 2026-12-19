"""Chong lap an toan duong ong dich (1.6.8.8 lane A toc do).

Mot luong nen chuan bi trang ke (trich text/do scan/render/OCR-Lens
trang scan vao nho dem) trong luc trang hien tai dang cho nhip/dap
Google. Nguyen tac cung:
- Khong bao gio goi Google song song: viec nen khong cham Google;
  Lens co khoa nhip rieng cua no (ocr_lens) nen van tuan tu.
- Khong tang khoi luong gui: chi lam som dung viec trang ke se lam,
  ket qua vao nho dem OCR/text da co; trang ke lay tu nho dem.
- Dau ra tung doan khong doi: chuan bi chi ghi nho dem, khong sua
  thu tu dich/ghi.
- So luong theo RAM trong: may 7,9 GB chi 1 luong nen (+ luong
  chinh); RAM trong thap thi tat chong lap, khong tranh RAM voi app.
"""
from __future__ import annotations

import threading
import time


def free_ram_mb():
    """RAM trong (MB) tren Windows; None neu khong do duoc."""
    try:
        import ctypes

        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        ms = _MS()
        ms.dwLength = ctypes.sizeof(_MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return ms.ullAvailPhys / (1024 * 1024), \
                ms.ullTotalPhys / (1024 * 1024)
    except Exception:
        pass
    try:
        import os
        pages = os.sysconf("SC_AVPHYS_PAGES")
        size = os.sysconf("SC_PAGE_SIZE")
        total = os.sysconf("SC_PHYS_PAGES") * size / (1024 * 1024)
        return pages * size / (1024 * 1024), total
    except Exception:
        return None, None


def worker_budget(free_mb=None, total_mb=None):
    """So luong nen toi da theo RAM: chừa >=2 GB cho he thong/app,
    moi luong dung trang tinh ~700 MB dinh. May user 7,9 GB -> 1-2;
    trong <2,5 GB -> 0 (tat chong lap)."""
    if free_mb is None:
        free_mb, total_mb = free_ram_mb()
    if free_mb is None:
        return 1
    if free_mb < 2500:
        return 0
    return max(1, min(2, int((free_mb - 2000) // 700)))


class Overlap:
    """Hang doi viec chuan bi 1 luong, trung khoa thi bo (da chuan bi
    hoac dang chuan bi), loi nuot + dem. wait(key) cho viec cua trang
    sap xu ly xong (co han) de lay nho dem thay vi lam lai."""

    def __init__(self, workers=None):
        self.workers = worker_budget() if workers is None else workers
        self._lock = threading.Lock()
        self._pending = {}
        self._done = {}
        self.stats = {"submitted": 0, "skipped_dup": 0, "done": 0,
                      "errors": 0, "waited_s": 0.0, "avoided": 0}
        self._sem = threading.Semaphore(max(1, self.workers))

    def submit(self, key, fn):
        if self.workers <= 0:
            return False
        with self._lock:
            if key in self._pending or key in self._done:
                self.stats["skipped_dup"] += 1
                return False
            ev = threading.Event()
            self._pending[key] = ev
            self.stats["submitted"] += 1

        def run():
            with self._sem:
                try:
                    fn()
                    with self._lock:
                        self.stats["done"] += 1
                except Exception:
                    with self._lock:
                        self.stats["errors"] += 1
                finally:
                    with self._lock:
                        self._done[key] = True
                        self._pending.pop(key, None)
                    ev.set()

        threading.Thread(target=run, daemon=True,
                         name="sachdich-prepare").start()
        return True

    def wait(self, key, timeout=120):
        with self._lock:
            ev = self._pending.get(key)
            done = key in self._done
        if done:
            with self._lock:
                self.stats["avoided"] += 1
            return True
        if ev is None:
            return False
        t0 = time.monotonic()
        ok = ev.wait(timeout)
        with self._lock:
            self.stats["waited_s"] += time.monotonic() - t0
            if ok:
                self.stats["avoided"] += 1
        return ok

    def snapshot(self):
        with self._lock:
            return dict(self.stats, workers=self.workers)
