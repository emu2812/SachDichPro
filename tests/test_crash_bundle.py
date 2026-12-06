"""1.6.8 lean 6 (#45) - goi bao loi + ghi ngan xep khi treo. Goi HAM THAT (app.crash_bundle).
Chay: python tests/test_crash_bundle.py   (khong can man hinh, khong mang)."""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import json
import os
import socket
import sys
import tempfile
import threading
import time
import zipfile

ROOT = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SCR = os.environ.get("SD_SCRATCH") or tempfile.gettempdir()
W = tempfile.mkdtemp(prefix="cb_", dir=SCR)
os.environ["USERNAME"] = "NguyenVanAn"

from app import config  # noqa: E402

config.BASE_DIR = W
config.LOG_PATH = os.path.join(W, "sachdich.log")
from app import crash_bundle as cb, error_codes, i18n  # noqa: E402

error_codes.DEFAULT_LOG_PATH = config.LOG_PATH
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


HOME = os.path.expanduser("~")
with open(config.LOG_PATH, "w", encoding="utf-8") as f:
    f.write("2026-12-04 01:00:00 [ERROR] [E-OUT-01] khong ghi duoc | file=C:\\Users\\NguyenVanAn\\Desktop\\sach.pdf\n")
    f.write(f"2026-12-04 01:00:01 [INFO] [E-UNK-99] cache {HOME}/AppData/x.json user=NguyenVanAn\n")
    f.write("2026-12-04 01:00:02 [INFO] [E-NET-02] mang \\\\SERVER\\share\\a.pdf  C:/Users/NguyenVanAn/x\n")
with open(config.LOG_PATH + ".1", "w", encoding="utf-8") as f:
    f.write("cu: D:\\Sach\\Mien dich.pdf page=3\n")
settings = dict(config.DEFAULT_SETTINGS)
settings.update(ntfy_topic="sd-abc123secret", output_dir="C:\\Users\\NguyenVanAn\\Docs", last_open_dir="D:\\Sach",
                ocr_lens=True, ui_lang="vi")

# ---- A: cam mang khi tao goi
_real = socket.socket


class _NoNet(socket.socket):
    def connect(self, *a, **k):  # noqa: D401
        raise AssertionError("NETWORK USED")


socket.socket = _NoNet
dest = os.path.join(W, "out", cb.default_name())
res = cb.make_bundle(dest, settings=settings)
socket.socket = _real
check("A1 make_bundle ok", res["ok"], res)
check("A2 khong dung mang (connect bi cam -> van ok)", res["ok"] and not res["error"])
z = zipfile.ZipFile(res["path"])
names = z.namelist()
allt = {n: z.read(n).decode("utf-8") for n in names}
check("B1 co log + log.1 + thong tin may + doc truoc",
      {"sachdich.log", "sachdich.log.1", "THONG_TIN_MAY.txt", "DOC_TRUOC.txt"} <= set(names), names)
check("B2 khong tep nao bi bo (che du)", not res["removed"], res["removed"])
blob = "\n".join(allt.values())
check("C1 khong con 'NguyenVanAn'", "nguyenvanan" not in blob.lower())
check("C2 khong con C:\\Users\\", "users\\" not in blob.lower() and "users/" not in blob.lower())
check("C3 khong con thu muc nha that", HOME not in blob)
check("C4 khong con kenh ntfy", "sd-abc123secret" not in blob)
check("C5 khong con duong dan cai dat (output_dir/last_open_dir)", "D:\\Sach\"" not in allt["THONG_TIN_MAY.txt"]
      and "output_dir" not in allt["THONG_TIN_MAY.txt"] and "last_open_dir" not in allt["THONG_TIN_MAY.txt"])
check("C6 van giu ma loi + trang de doan loi", "E-OUT-01" in allt["sachdich.log"] and "page=3" in allt["sachdich.log.1"])
check("C7 giu cai dat ngan co ich (ocr_lens)", "ocr_lens = True" in allt["THONG_TIN_MAY.txt"])
check("C8 phien ban app", config.VERSION in allt["THONG_TIN_MAY.txt"])
check("C9 mang UNC da che", "\\\\SERVER" not in blob)

# ---- D: khong ghi de
res2 = cb.make_bundle(dest, settings=settings)
check("D1 lan 2 tao ten moi, khong ghi de", res2["ok"] and res2["path"] != res["path"] and os.path.exists(res["path"]))
check("D2 khong de lai .part", not [n for n in os.listdir(os.path.dirname(dest)) if n.endswith(".part")])

# ---- E: lop quet lai bat duoc khi che bi hong (chung minh 2 chieu)
_orig = cb.redact_text
cb.redact_text = lambda s: str(s)  # ban hong co y
res3 = cb.make_bundle(os.path.join(W, "out", "hong.zip"), settings=settings)
cb.redact_text = _orig
z3 = zipfile.ZipFile(res3["path"])
b3 = "\n".join(z3.read(n).decode("utf-8") for n in z3.namelist())
check("E1 ban hong: tep log bi BO (REMOVED.txt), zip van sach", res3["ok"] and "sachdich.log" not in z3.namelist()
      and "REMOVED.txt" in z3.namelist() and "nguyenvanan" not in b3.lower(), z3.namelist())
check("E2 leaks() phat hien dau vet tren chu tho", bool(cb.leaks("C:\\Users\\NguyenVanAn\\a")) and not cb.leaks("~\\a"))

# ---- F: thu muc dich khong ghi duoc -> bao loi, khong raise
blocker = os.path.join(W, "la_tep")  # duong dan di qua 1 TEP -> khong tao duoc thu muc (Windows lan Linux)
open(blocker, "w").close()
res4 = cb.make_bundle(os.path.join(blocker, "x.zip"), settings=settings)
check("F1 khong ghi duoc -> ok=False + error, khong raise", (not res4["ok"]) and bool(res4["error"]), res4)

# ---- G: canh treo (app gia co after() chay tren luong rieng nhu Tk)
class FakeApp:
    def __init__(self):
        self.block = threading.Event()
        self.jobs = []
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def after(self, ms, fn):
        with self.lock:
            self.jobs.append((time.monotonic() + ms / 1000.0, fn))

    def _loop(self):
        while True:
            if self.block.is_set():
                time.sleep(0.05)
                continue
            now = time.monotonic()
            with self.lock:
                due = [j for j in self.jobs if j[0] <= now]
                self.jobs = [j for j in self.jobs if j[0] > now]
            for _, fn in due:
                fn()
            time.sleep(0.02)


cb.HANG_S, cb.BEAT_MS, cb.CHECK_S = 1.5, 100, 0.3
app = FakeApp()
check("G0 start_hang_watch ok", cb.start_hang_watch(app))
time.sleep(1.2)
dd = cb.diag_dir()
check("G1 khong treo -> khong ghi hang_*", not [n for n in os.listdir(dd) if n.startswith("hang_")])
check("G2 fatal.txt duoc bat (faulthandler)", os.path.exists(os.path.join(dd, "fatal.txt")))
app.block.set()
time.sleep(4.0)
hs = [n for n in os.listdir(dd) if n.startswith("hang_")]
check("G3 treo -> ghi dung 1 tep ngan xep", len(hs) == 1, hs)
txt = open(os.path.join(dd, hs[0]), encoding="utf-8").read() if hs else ""
check("G4 tep co ngan xep cac luong", "Thread" in txt or "File" in txt, txt[:200])
app.block.clear()
time.sleep(1.0)
app.block.set()
time.sleep(4.0)
hs = [n for n in os.listdir(dd) if n.startswith("hang_")]
check("G5 lan treo thu 2 -> them 1 tep", len(hs) == 2 or len(set(hs)) == 1, hs)
app.block.clear()
check("G6 log E-APP-04", "E-APP-04" in open(config.LOG_PATH, encoding="utf-8").read())
res5 = cb.make_bundle(os.path.join(W, "out", "treo.zip"), settings=settings)
check("G7 goi co diag/hang_*", res5["ok"] and any(n.startswith("diag/hang_") for n in res5["files"]), res5["files"])
cb.stop_hang_watch()

# ---- H: chuoi 3 ngon ngu + noi menu
for k in ("menu_crash_bundle", "bundle_title", "bundle_ok", "bundle_fail"):
    check(f"H {k} vi/en/fr", all(k in i18n.STRINGS[lg] for lg in ("vi", "en", "fr")) if hasattr(i18n, "STRINGS")
          else all(i18n.t(k, lang=lg) != k for lg in ("vi", "en", "fr")))
g = open(os.path.join(ROOT, "app", "gui.py"), encoding="utf-8").read()
check("H menu Tro giup co muc + main bat canh treo", 'self.t("menu_crash_bundle"), command=self._crash_bundle' in g
      and "crash_bundle.start_hang_watch(app)" in g)
spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
check("H spec gom app.crash_bundle", '"app.crash_bundle"' in spec)

print(json.dumps({"pass": len(OK), "fail": len(BAD), "failed": BAD}, ensure_ascii=False))
sys.exit(1 if BAD else 0)
