"""1.6.8.1: tai ban moi THAT BAI (vd sai SHA-256) -> pill khong duoc dung mai o
"Dang tai...". GUI THAT (xvfb) + luong that _on_update_pill_click ->
_download_update_bg -> job_queue -> _poll_queue; chi thay update_mod.latest_release /
install_directory / stage_update (khong goi mang) va hop thoai.
  D1 sau loi: pill KHONG con "Đang tải", co "thử lại" + tag
  D2 hop canh bao: co ly do (SHA-256) + "giữ nguyên" + ban dang dung
  D3 bam pill lan 2 -> tai lai (stage_update duoc goi lan 2)
  D4 lan 2 thanh cong -> pill "Đã tải ... bấm để cài đặt"
  D5 loi KIEM TRA (khong phai dang tai) -> khong bat hop "Chưa tải được"
  D6 en/fr co du khoa moi
Chay:  xvfb-run -a python tests/test_v1681_upd.py              (PASS)
       SD_SRC=<cay 1.6.8> xvfb-run -a python tests/test_v1681_upd.py   (FAIL)
"""
import json
import os
import sys
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  [{info}]"))


from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

BOX = []
_mb.showinfo = lambda t, m, **k: BOX.append(("info", t, m))
_mb.showwarning = lambda t, m, **k: BOX.append(("warn", t, m))
_mb.showerror = lambda t, m, **k: BOX.append(("error", t, m))
_mb.askyesno = lambda t, m, **k: (BOX.append(("ask", t, m)), False)[1]


class _Rel:
    tag = "v9.9.9"


STAGE = []
MODE = {"fail": True}
SHA_MSG = "file Setup tải về sai SHA-256 (hỏng hoặc bị thay đổi)"


def _stage(release, install):
    STAGE.append(1)
    time.sleep(0.2)
    if MODE["fail"]:
        raise RuntimeError(SHA_MSG)


G.update_mod.latest_release = lambda *a, **k: _Rel()
G.update_mod.install_directory = lambda *a, **k: os.getcwd()
G.update_mod.stage_update = _stage
G.update_mod.update_state = lambda *a, **k: {"status": "up-to-date", "tag": None, "url": "", "size": 0}

with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "offline_only", "first_guide_done": True}, f)
app = G.App()


def pump(sec=3.0, until=None):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        if until and until():
            for _ in range(5):
                app.update()
            return True
        time.sleep(0.03)
    return False


def pill():
    try:
        return app._update_pill.cget("text")
    except Exception:  # noqa: BLE001
        return ""


try:
    pump(1.0)
    app._apply_update_state({"status": "available", "tag": "v9.9.9", "url": "http://x", "size": 1})
    BOX.clear()
    app._on_update_pill_click()
    t_dl = pill()
    pump(6.0, until=lambda: STAGE and not app._update_downloading and BOX)
    pump(0.5)
    t1 = pill()
    check("D0 dang tai -> pill 'Đang tải'", "Đang tải" in t_dl, t_dl)
    check("D1 sau loi: pill khong con 'Đang tải', co 'thử lại' + tag",
          "Đang tải" not in t1 and "thử lại" in t1 and "v9.9.9" in t1, t1)
    warn = [b for b in BOX if b[0] == "warn"]
    check("D2 hop canh bao co ly do SHA-256 + 'giữ nguyên' + ban dang dung",
          len(warn) == 1 and "SHA-256" in warn[0][2] and "giữ nguyên" in warn[0][2] and C.VERSION in warn[0][2], BOX)
    MODE["fail"] = False
    BOX.clear()
    # bam pill = goi dung ham gan vao <Button-1> (event_generate khong chay khi cua so an / session 0)
    check("D3a pill van gan nut bam", bool(app._update_pill.bind("<Button-1>")))
    app._on_update_pill_click()
    pump(6.0, until=lambda: len(STAGE) >= 2 and not app._update_downloading)
    pump(0.5)
    check("D3 bam pill lan 2 -> tai lai", len(STAGE) == 2, STAGE)
    t2 = pill()
    check("D4 lan 2 thanh cong -> pill 'bấm để cài đặt'", "cài đặt" in t2, t2)
    # D5: loi kiem tra (khong dang tai) -> khong co hop "Chưa tải được"
    BOX.clear()
    app._update_downloading = False
    app.job_queue.put(("update_error", "boom"))
    pump(1.5)
    check("D5 loi kiem tra -> khong bat hop tai that bai",
          not [b for b in BOX if "tải được" in (b[1] + b[2])], BOX)
    from app import i18n as I

    miss = []
    for lang in ("en", "fr"):
        for k in ("update_pill_retry", "update_dl_failed_title", "update_dl_failed_body"):
            try:
                v = I.STRINGS[lang].get(k) if hasattr(I, "STRINGS") else None
            except Exception:  # noqa: BLE001
                v = None
            if not v:
                miss.append((lang, k))
    check("D6 en/fr co du khoa moi", not miss, miss)
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass

ok = sum(1 for _, v in R if v)
print(f"\n{ok}/{len(R)} PASS")
sys.exit(0 if ok == len(R) else 1)
