"""Backend GIA cho N5 (bo dich offline tai khi can) - dung trong test GUI va
scripts/ui_audit.py. Cung HINH DANG voi app/model_store.py that (worker N5):
  list_pairs() -> [{id, src, dst, kind, name, licence, size_bytes,
                    status: missing|downloading|installed|corrupt, pct, path,
                    location, resumable_bytes}]
  download(id, on_progress(done, total), cancel=threading.Event()) -> path
      (chan; loi mang .i18n_key; huy -> DownloadCancelled, khong co key)
  delete(id) -> bool ; verify(id) -> (ok, problems)
  ensure_model_for(src, dst) -> {ready, route, missing:[id], download_bytes,
                                 optional:[id], ...}  (KHONG tai)
  migrate_legacy() -> [dong log]  (chi chep)
KHONG co mang - "tai" chi la vong lap gia; mode dieu khien ket qua.
"""

import threading
import time

MB = 1024 * 1024


class _StoreError(RuntimeError):
    i18n_key = "model_dl_failed"


class NoNetworkError(_StoreError):
    i18n_key = "model_dl_no_network"


class DiskSpaceError(_StoreError):
    i18n_key = "model_dl_disk_space"


class IntegrityError(_StoreError):
    i18n_key = "model_dl_integrity"


class NotPinnedError(_StoreError):
    i18n_key = "model_dl_not_pinned"


class AlreadyDownloading(_StoreError):
    i18n_key = "model_dl_busy"


class UnknownModel(_StoreError):
    i18n_key = "model_unknown"


class DownloadCancelled(RuntimeError):
    pass


_MODE_ERR = {
    "net": NoNetworkError, "disk": DiskSpaceError, "integrity": IntegrityError,
    "notpinned": NotPinnedError, "busy": AlreadyDownloading, "unknown": UnknownModel,
}


class FakeModelStore:
    def __init__(self):
        self.pairs = {
            "en_vi": {"src": "en", "dst": "vi", "kind": "opus", "size_bytes": 152 * MB, "status": "missing"},
            "vi_en": {"src": "vi", "dst": "en", "kind": "opus", "size_bytes": 148 * MB, "status": "installed"},
            "fr_vi": {"src": "fr", "dst": "vi", "kind": "opus", "size_bytes": 160 * MB, "status": "missing"},
            "ja_vi": {"src": "ja", "dst": "vi", "kind": "opus", "size_bytes": 171 * MB, "status": "corrupt"},
        }
        self.mode = "ok"  # ok | hold | net | disk | integrity | notpinned | busy | unknown
        self.hold_at = 0.42  # mode hold: dung o 42% cho toi khi release
        self.release = threading.Event()
        self.calls = []
        self.steps = 10
        self.step_sleep = 0.01
        self.unroutable = set()  # "src_dst" khong co goi nao trong kho
        self.migrate_lines = []

    def list_pairs(self):
        out = []
        for k, v in self.pairs.items():
            d = dict(v)
            d.setdefault("name", f"OPUS-MT {v['src']}→{v['dst']}")
            d.setdefault("licence", "CC-BY-4.0")
            d.setdefault("pct", None)
            d.setdefault("path", None)
            d.setdefault("location", "user" if v["status"] == "installed" else None)
            d.setdefault("resumable_bytes", 0)
            out.append(dict(id=k, **d))
        return out

    def ensure_model_for(self, src, dst):
        self.calls.append(("ensure", src, dst))
        key = f"{src}_{dst}"
        if key in self.unroutable:
            return {"ready": False, "route": [], "missing": [], "download_bytes": 0, "optional": [],
                    "index_pairs": [], "src": src, "dst": dst}
        it = self.pairs.get(key)
        if it is None or it["status"] == "installed":
            return {"ready": True, "route": [(src, dst)], "missing": [], "download_bytes": 0,
                    "optional": [], "index_pairs": [], "src": src, "dst": dst}
        return {"ready": False, "route": [(src, dst)], "missing": [key], "download_bytes": it["size_bytes"],
                "optional": [], "index_pairs": [], "src": src, "dst": dst}

    def download(self, pkg_id, on_progress=None, cancel=None):
        self.calls.append(("download", pkg_id))
        on_progress = on_progress or (lambda d, t: None)
        cancel = cancel or threading.Event()
        tot = self.pairs[pkg_id]["size_bytes"]
        if self.mode in _MODE_ERR:
            on_progress(int(tot * 0.3) if self.mode == "disk" else 0, tot)
            raise _MODE_ERR[self.mode]("Không tải được (urlopen error [Errno -3])")
        for i in range(1, self.steps + 1):
            if cancel.is_set():
                raise DownloadCancelled("huy")
            got = int(tot * i / self.steps)
            if self.mode == "hold" and got >= tot * self.hold_at:
                on_progress(int(tot * self.hold_at), tot)
                while not self.release.wait(0.05):
                    if cancel.is_set():
                        raise DownloadCancelled("huy")
            on_progress(got, tot)
            time.sleep(self.step_sleep)
        self.pairs[pkg_id]["status"] = "installed"
        return f"/fake/models/{pkg_id}"

    def delete(self, pkg_id):
        self.calls.append(("delete", pkg_id))
        self.pairs[pkg_id]["status"] = "missing"
        return True

    def verify(self, pkg_id):
        ok = self.pairs[pkg_id]["status"] == "installed"
        return ok, ([] if ok else ["missing"])

    def migrate_legacy(self):
        self.calls.append(("migrate",))
        return list(self.migrate_lines)
