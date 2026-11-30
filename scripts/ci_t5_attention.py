"""T5 [W] - kiem Win32 THAT tren Windows (wintest): giu may thuc + bao xong.

Chay tren windows-latest:  python scripts/ci_t5_attention.py  -> "PASSED n/m"
(ngoai Windows: in "SKIP" va thoat 0).

W1 SetThreadExecutionState(ES_CONTINUOUS|ES_SYSTEM_REQUIRED) thanh cong va
   `powercfg /requests` (can quyen admin - runner GitHub co) liet ke tien trinh
   python duoi muc SYSTEM; KHONG co duoi DISPLAY.
W2 Tha (ES_CONTINUOUS) -> powercfg khong con liet ke tien trinh nay.
W3 Giu thuc roi tien trinh con THOAT KHONG THA -> Windows tu bo yeu cau.
W4 FlashWindowEx tren cua so Tk that khong loi; MessageBeep khong loi.
W5 Shell_NotifyIconW them bong bong (NIM_ADD/MODIFY) tra True, NIM_DELETE tra True.
W6 App that (gui.App) + Win32 that: _keep_awake_tick khi co "dot" gia (thread
   song) -> powercfg thay; dot ket thuc -> mat; destroy() -> mat.
"""

import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

if os.name != "nt":
    print("SKIP: chi chay tren Windows")
    sys.exit(0)
# du lieu app (settings, tm.db...) vao thu muc tam rieng, khong dung ho so that
os.environ.setdefault("SACHDICH_DATA_DIR", os.path.join(os.environ.get("RUNNER_TEMP") or ROOT, "t5data"))

from app import attention as AT  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def requests_text():
    try:
        return subprocess.run(["powercfg", "/requests"], capture_output=True, text=True, timeout=60).stdout
    except Exception as e:  # noqa: BLE001
        return f"<powercfg loi: {e}>"


def section(txt, name):
    """Phan cua muc NAME: (vd 'SYSTEM:') toi muc ke tiep."""
    out, on = [], False
    for ln in txt.splitlines():
        s = ln.strip()
        if s.endswith(":") and s[:-1].isupper():
            on = s[:-1] == name
            continue
        if on:
            out.append(s)
    return "\n".join(out).lower()


exe = os.path.basename(sys.executable).lower()
api = AT.Win32Api()
ka = AT.KeepAwake(api)
ka.set(True)
time.sleep(1)
r1 = requests_text()
print(r1)
check("W1a giu thuc thanh cong", ka.held and not ka.failed)
check("W1b powercfg /requests: tien trinh o muc SYSTEM", exe in section(r1, "SYSTEM"), section(r1, "SYSTEM"))
check("W1c KHONG o muc DISPLAY (man hinh van tu tat)", exe not in section(r1, "DISPLAY"), section(r1, "DISPLAY"))
ka.set(False)
time.sleep(1)
r2 = requests_text()
check("W2 tha -> khong con o SYSTEM", exe not in section(r2, "SYSTEM"), section(r2, "SYSTEM"))

code = ("import sys,time; sys.path.insert(0, r'" + ROOT + "'); from app import attention as A; "
        "k=A.KeepAwake(A.Win32Api()); k.set(True); print('HELD', k.held, flush=True); time.sleep(3)")
p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
first = p.stdout.readline()
time.sleep(1)
r3a = requests_text()
p.wait(30)
time.sleep(1)
r3b = requests_text()
check("W3a tien trinh con giu thuc -> powercfg thay", "HELD True" in first and exe in section(r3a, "SYSTEM"))
check("W3b tien trinh con thoat KHONG tha -> Windows tu bo", exe not in section(r3b, "SYSTEM"), section(r3b, "SYSTEM"))

import tkinter as tk  # noqa: E402

root = tk.Tk()
root.title("T5 test")
root.update()
hwnd = int(root.wm_frame(), 16)
try:
    check("W4a FlashWindowEx khong loi", api.flash(hwnd) is True)
except Exception as e:  # noqa: BLE001
    check("W4a FlashWindowEx khong loi", False, repr(e))
try:
    check("W4b MessageBeep khong loi", api.beep(AT.MB_ICONASTERISK) is True)
except Exception as e:  # noqa: BLE001
    check("W4b MessageBeep khong loi", False, repr(e))
try:
    ok = api.toast(hwnd, "SachDich Pro — Đã dịch xong", "Đã dịch xong 1 file. Bản dịch: Sách-vi.pdf", False,
                   "SachDich Pro")
    check("W5a Shell_NotifyIconW them thong bao -> True", ok is True)
    time.sleep(2)
    check("W5b go bieu tuong -> True", api.remove_toast(hwnd) is True)
except Exception as e:  # noqa: BLE001
    check("W5 Shell_NotifyIconW", False, repr(e))
root.destroy()

try:
    from app import gui as G

    app = G.App()
    app.update()
    ev = threading.Event()
    app.job_thread = threading.Thread(target=ev.wait, daemon=True)
    app.job_thread.start()
    app._keep_awake_tick()
    time.sleep(1)
    r6a = requests_text()
    ev.set()
    app.job_thread.join(5)
    app._keep_awake_tick()
    time.sleep(1)
    r6b = requests_text()
    app.job_thread = threading.Thread(target=threading.Event().wait, daemon=True)
    app.job_thread.start()
    app._keep_awake_tick()
    app.destroy()
    time.sleep(1)
    r6c = requests_text()
    check("W6a App: dot dang chay -> giu thuc", exe in section(r6a, "SYSTEM"))
    check("W6b App: dot xong -> tha", exe not in section(r6b, "SYSTEM"))
    check("W6c App: dong app khi dang giu -> tha", exe not in section(r6c, "SYSTEM"))
except Exception as e:  # noqa: BLE001
    check("W6 App that", False, repr(e))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
