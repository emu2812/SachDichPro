"""GUARD G1 (v1.6.7) - chi 1 ban SachDich Pro chay cung luc.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_single_instance.py

 U. don vi: khoa (flock) + kenh (Unix socket / named pipe), ma bi mat, khoa bo lai
    sau crash, ban chinh khong tra loi (hoi user / doi ban cu thoat).
 P. 2 TIEN TRINH THAT chay run.py: ban 1 mo GUI; ban 2 (co file) thoat 0 nhanh,
    ban 1 hien cua so + them file; --resume -> thoat 0 khong lam gi; --version /
    --help / --paths-json khong bi chan; kill -9 ban 1 -> mo lai binh thuong.
 W. GUI trong tien trinh: cua so dang THU NHO -> tin hieu -> hien len + file vao
    hang doi.
[W] Can chung minh tren Windows that: mutex ERROR_ALREADY_EXISTS, mo 2 lan tu
    Explorer, Run key --resume, SetForegroundWindow.
"""

import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _guard_tree  # noqa: E402
import _isolate  # noqa: E402

ROOT_TREE, MODE = _guard_tree.tree()
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


PROCS = []


def finish():
    for p in PROCS:
        try:
            if p.poll() is None:
                p.kill()
                p.wait(10)
        except Exception:  # noqa: BLE001
            pass
    # A17 (MINORFIX-C): phan P cho run.py that tao marker .sachdich_started /
    # .sachdich_error trong cay ma -> test phai tu don, khong de lai rac.
    if ROOT_TREE is not None:
        for _m in (".sachdich_started", ".sachdich_error"):
            _p = os.path.join(ROOT_TREE, _m)
            try:
                os.remove(_p)
            except OSError:
                pass
        check(
            "Z1: test tu don marker .sachdich_started/.sachdich_error",
            not any(
                os.path.exists(os.path.join(ROOT_TREE, _m))
                for _m in (".sachdich_started", ".sachdich_error")
            ),
        )
    print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
    for f in failed:
        print("  FAIL:", f)
    sys.stdout.flush()
    os._exit(0 if not failed else 1)


if ROOT_TREE is None:
    check("app/gui.py da noi hook GUARD (xem GUARD/PROPOSED_GUI.md)", False)
    finish()
print(f"== cay ma: {MODE} ==")
sys.path.insert(0, ROOT_TREE)
DATA = os.path.join(_isolate.ROOT, "SachDichPro")
os.environ["SACHDICH_DATA_DIR"] = DATA
os.makedirs(DATA, exist_ok=True)
with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, _f)

from app import single_instance as SI  # noqa: E402

PY = sys.executable
RUN = os.path.join(ROOT_TREE, "run.py")
INFO = os.path.join(DATA, SI.INFO_NAME)
LOG = os.path.join(DATA, "sachdich.log")
WORK = tempfile.mkdtemp(prefix="sd-si_", dir=os.environ.get("TMPDIR") or None)


def log_text():
    try:
        with open(LOG, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def wait(cond, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def read_info():
    try:
        with open(INFO, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


DRIVER = os.path.join(WORK, "driver.py")
with open(DRIVER, "w", encoding="utf-8") as _f:
    _f.write(
        "import os, sys, time, json\n"
        f"sys.path.insert(0, {ROOT_TREE!r})\n"
        "from app import single_instance as SI\n"
        "mode = sys.argv[1]\n"
        "if mode == 'hold':\n"  # giu khoa nhung KHONG mo kenh (ban chinh 'treo')
        "    lk = SI._make_lock(SI.state_dir()); print('HOLD', lk.try_acquire(), flush=True)\n"
        "    time.sleep(float(sys.argv[2]))\n"
        "elif mode == 'claim':\n"
        "    t0 = time.time(); inst = SI.claim(sys.argv[2:])\n"
        "    print('CLAIM', 'primary' if inst is not None else 'forwarded', round(time.time()-t0, 1), flush=True)\n"
        "    if inst is not None and len(sys.argv) > 2 and sys.argv[2] == '--serve':\n"
        "        time.sleep(30)\n"
    )


def driver(*args, timeout=60, env=None):
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run([PY, DRIVER, *args], capture_output=True, text=True, timeout=timeout, env=e)
    return r


# ================================================================ U. don vi
print("== U. don vi ==")
inst = SI.claim([])
check(
    "U1: lan dau -> ban chinh + kenh da mo + instance.json",
    inst is not None
    and inst.listener is not None
    and read_info() is not None
    and read_info().get("pid") == os.getpid(),
)
if os.name == "nt":
    # Windows: bit quyen POSIX khong co nghia (os.stat luon 0o666); file nam trong ho so
    # user (ACL mac dinh chi user + SYSTEM + Administrators) la dieu kien tuong duong.
    # Test dat SACHDICH_DATA_DIR = thu muc tam -> kiem QUY TAC THAT cua app: khong override thi
    # state_dir() = %LOCALAPPDATA%\SachDichPro (nam trong ho so user). (CI/PC: _isolate tro
    # USERPROFILE/LOCALAPPDATA vao ho so gia -> so voi bien moi truong, khong so duong that.)
    _ov = os.environ.pop("SACHDICH_DATA_DIR")
    try:
        _sd = os.path.normcase(os.path.realpath(SI.state_dir()))
    finally:
        os.environ["SACHDICH_DATA_DIR"] = _ov
    _prof = os.path.normcase(os.path.realpath(os.environ.get("USERPROFILE") or "~"))
    _lad = os.path.normcase(os.path.realpath(os.environ.get("LOCALAPPDATA") or "~"))
    check("U2: instance.json mac dinh nam trong ho so rieng cua user (%LOCALAPPDATA%, Windows ACL)",
          _sd == os.path.join(_lad, "sachdichpro") and _sd.startswith(_prof + os.sep), f"{_sd} / {_prof}")
else:
    mode = oct(os.stat(INFO).st_mode & 0o777)
    check("U2: instance.json chi user hien tai doc duoc (0600)", mode == "0o600", mode)
inf = read_info()
check(
    "U3: kenh = Unix socket / named pipe (khong cong mang)",
    inf.get("family") in ("AF_UNIX", "AF_PIPE")
    and not str(inf.get("address", "")).startswith(("127.", "0.0.0.0")),
    str(inf.get("family")),
)
check("U4: ma bi mat >= 32 byte ngau nhien", len(inf.get("token", "")) >= 64)
r = driver("claim", os.path.join(WORK, "nofile.pdf"))
check(
    "U5: tien trinh 2 -> chuyen cho ban chinh (forwarded)",
    "CLAIM forwarded" in r.stdout,
    r.stdout + r.stderr[-300:],
)
req = SI._requests.get(timeout=5)
check("U6: ban chinh nhan tin activate", req.get("cmd") == "activate", str(req))
# Sai ma -> bo qua
from multiprocessing.connection import Client  # noqa: E402

c = Client(inf["address"], family=inf["family"])
c.send_bytes(json.dumps({"token": "x" * 64, "cmd": "activate", "files": ["/etc/passwd"]}).encode())
rep = json.loads(c.recv_bytes().decode()) if c.poll(5) else {}
c.close()
time.sleep(0.3)
check(
    "U7: sai ma -> tu choi (ok=false), khong vao hang doi",
    rep.get("ok") is False and SI._requests.empty(),
    str(rep),
)
check("U8: sai ma -> ghi log I-INST-02", "[I-INST-02]" in log_text())
# Client treo (noi roi khong gui) khong chan may chu
c2 = Client(inf["address"], family=inf["family"])
r = driver("claim")
c2.close()
check("U9: 1 ket noi treo khong chan lan mo khac", "CLAIM forwarded" in r.stdout, r.stdout)
_ = SI._requests.get(timeout=5)
r = driver("claim", "--resume")
check(
    "U10: --resume khi da co ban chay -> khong gui gi, tra None",
    "CLAIM forwarded" in r.stdout and SI._requests.empty() and "[I-INST-04]" in log_text(),
    r.stdout,
)
# Giao dien KHONG san sang (qua thoi gian khoi dong ma chua serve) -> tu choi,
# khong nuot im file (truoc: ban 2 thoat "da chuyen" ma khong co gi hien len).
_created0 = inst.created
inst.created -= SI.STARTUP_GRACE_S + 5
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "2", "SACHDICH_INSTANCE_BUSY_ANSWER": "no"})
time.sleep(0.3)
check(
    "U18: ban chinh khong serve() qua thoi gian khoi dong -> tu choi, khong vao hang doi, ban 2 hoi user",
    SI._requests.empty() and "[I-INST-09]" in log_text() and "CLAIM forwarded" in r.stdout,
    r.stdout,
)
inst.created = _created0
SI._state["closing"] = True
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "2", "SACHDICH_INSTANCE_BUSY_ANSWER": "yes"})
time.sleep(0.3)
check(
    "U19: ban chinh dang dong cua so -> tu choi; het cho -> user 'Co' -> mo ban moi",
    SI._requests.empty() and "CLAIM primary" in r.stdout,
    r.stdout,
)
SI._state["closing"] = False
inst.close()
check("U11: dong ban chinh -> xoa instance.json", read_info() is None)

# Khoa bo lai sau crash: tien trinh giu khoa bi kill -9
hold = subprocess.Popen([PY, DRIVER, "hold", "60"], stdout=subprocess.PIPE, text=True)
PROCS.append(hold)
line = hold.stdout.readline()
check("U12: tien trinh khac giu khoa", "HOLD True" in line, line)
t0 = time.time()
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "2", "SACHDICH_INSTANCE_BUSY_ANSWER": "no"})
check(
    "U13: ban chinh KHONG tra loi -> doi ~2 s roi hoi user; user 'Khong' -> khong mo",
    "CLAIM forwarded" in r.stdout and 1.5 <= time.time() - t0 < 15,
    r.stdout,
)
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "2", "SACHDICH_INSTANCE_BUSY_ANSWER": "yes"})
check(
    "U14: user 'Co' -> van mo (khong bao gio ket)",
    "CLAIM primary" in r.stdout and "[I-INST-06]" in log_text(),
    r.stdout,
)
hold.kill()  # Linux SIGKILL / Windows TerminateProcess (giet cung)
hold.wait(10)
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "2"})
check(
    "U15: khoa cua tien trinh da chet (kill -9) KHONG chan mo app",
    "CLAIM primary" in r.stdout,
    r.stdout,
)
# Ban cu dang thoat trong luc ban moi doi (cap nhat / khoi dong lai)
hold = subprocess.Popen([PY, DRIVER, "hold", "2"], stdout=subprocess.PIPE, text=True)
PROCS.append(hold)
hold.stdout.readline()
r = driver("claim", env={"SACHDICH_INSTANCE_WAIT_S": "10", "SACHDICH_INSTANCE_BUSY_ANSWER": "no"})
check(
    "U16: ban cu thoat trong luc cho -> ban moi thanh ban chinh (khong hoi)",
    "CLAIM primary" in r.stdout,
    r.stdout,
)
# instance.json cu (pid chet) + khoa tu do -> ban chinh moi ghi de
with open(INFO, "w", encoding="utf-8") as fh:
    json.dump(
        {"pid": 999999, "family": "AF_UNIX", "address": "/nonexistent", "token": "a" * 64}, fh
    )
inst2 = SI.claim([])
check(
    "U17: instance.json cu cua tien trinh da chet -> bi thay",
    inst2 is not None and read_info().get("pid") == os.getpid(),
)
inst2.close()

# ================================================================ W. GUI trong tien trinh
print("== W. GUI: cua so thu nho -> hien len + them file ==")
import tkinter as tk  # noqa: E402

try:
    _p = tk.Tk()
    _p.destroy()
    HAS_GUI = True
except tk.TclError as e:
    HAS_GUI = False
    check("co man hinh (xvfb-run)", False, str(e))

if HAS_GUI:
    import fitz  # noqa: E402

    from app import gui as _gui  # noqa: E402

    pdf = os.path.join(WORK, "sach mot.pdf")
    d = fitz.open()
    d.new_page().insert_text((60, 80), "hello", fontsize=10)
    d.save(pdf)
    d.close()
    inst3 = SI.claim([])
    app = _gui.App()
    SI.serve(app)
    app.update()
    app.iconify()
    app.update()
    if str(app.state()) != "iconic":
        # xvfb khong co trinh quan ly cua so -> iconify khong co tac dung; an
        # han cua so (withdrawn) - kho hon: phai deiconify moi hien lai.
        app.withdraw()
        app.update()
    state0 = str(app.state())
    n0 = len(app.files)
    r = driver("claim", pdf, os.path.join(WORK, "khong_ton_tai.pdf"), "--resume-not-a-flag")
    end = time.time() + 15
    while time.time() < end and (pdf not in app.files or str(app.state()) != "normal"):
        app.update()
        time.sleep(0.05)
    check("W1: truoc: cua so thu nho / an", state0 in ("iconic", "withdrawn"), state0)
    check("W2: ban 2 -> forwarded", "CLAIM forwarded" in r.stdout, r.stdout)
    check("W3: cua so hien len (normal)", str(app.state()) == "normal", str(app.state()))
    check(
        "W4: file hop le vao hang doi (file khong ton tai bi bo)",
        pdf in app.files and len(app.files) == n0 + 1,
        str(app.files),
    )
    from app.warn_i18n import ui_text  # noqa: E402

    check(
        "W5: thanh trang thai bao da nhan file",
        app.status_var.get() == ui_text("instance_forwarded", "vi", n=1),
        app.status_var.get(),
    )
    r = driver("claim", pdf)
    end = time.time() + 10
    served0 = SI._state["served"]
    while time.time() < end and SI._state["served"] == served0:
        app.update()
        time.sleep(0.05)
    check("W6: gui lai file da co -> khong trung trong hang doi", app.files.count(pdf) == 1)
    app.destroy()
    inst3.close()

# ================================================================ P. 2 tien trinh run.py that
print("== P. 2 tien trinh run.py that ==")
for _m in (".sachdich_started", ".sachdich_error"):
    try:
        os.remove(os.path.join(ROOT_TREE, _m))
    except OSError:
        pass
env = dict(os.environ)
p1 = subprocess.Popen(
    [PY, RUN], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
)
PROCS.append(p1)
ok = wait(lambda: read_info() is not None and read_info().get("pid") == p1.pid, 60)
check("P1: ban 1 (run.py) la ban chinh, instance.json pid dung", ok, str(read_info()))
started = wait(lambda: os.path.exists(os.path.join(ROOT_TREE, ".sachdich_started")), 120)
check("P2: ban 1 mo GUI xong (.sachdich_started)", started)
log0 = len(log_text())
pdf2 = os.path.join(WORK, "sach hai.pdf")
import fitz  # noqa: E402

d = fitz.open()
d.new_page().insert_text((60, 80), "hello", fontsize=10)
d.save(pdf2)
d.close()
t0 = time.time()
r = subprocess.run([PY, RUN, pdf2], env=env, capture_output=True, text=True, timeout=60)
dt = time.time() - t0
check(
    "P3: ban 2 (run.py <file>) thoat 0", r.returncode == 0, f"rc={r.returncode} {r.stderr[-300:]}"
)
check("P4: ban 2 thoat nhanh (khong nap GUI)", dt < 20, f"{dt:.1f}s")
got = wait(lambda: "[I-INST-08]" in log_text()[log0:] and "them 1/1 file" in log_text()[log0:], 20)
check("P5: ban 1 nhan tin hieu: hien cua so + them 1/1 file", got, log_text()[log0:][-300:])
check("P6: ban 1 van song", p1.poll() is None)
log1 = len(log_text())
r = subprocess.run([PY, RUN, "--resume"], env=env, capture_output=True, text=True, timeout=60)
time.sleep(1.0)
check(
    "P7: --resume khi ban 1 dang chay -> thoat 0, khong gui tin",
    r.returncode == 0
    and "[I-INST-04]" in log_text()[log1:]
    and "[I-INST-08]" not in log_text()[log1:],
    f"rc={r.returncode}",
)
r = subprocess.run([PY, RUN, "--version"], env=env, capture_output=True, text=True, timeout=60)
check("P8: --version khong bi chan", r.returncode == 0 and "SachDich Pro v" in r.stdout, r.stdout)
r = subprocess.run([PY, RUN, "--help"], env=env, capture_output=True, text=True, timeout=60)
check("P9: --help khong bi chan", r.returncode == 0 and "SachDich Pro" in r.stdout)
pj = os.path.join(WORK, "paths.json")
r = subprocess.run(
    [PY, RUN, "--paths-json", pj], env=env, capture_output=True, text=True, timeout=120
)
check("P10: --paths-json khong bi chan", r.returncode == 0 and os.path.exists(pj), r.stderr[-200:])
log2 = len(log_text())
r = subprocess.run([PY, RUN], env=env, capture_output=True, text=True, timeout=60)
got = wait(lambda: "them 0/0 file" in log_text()[log2:], 20)
check("P11: mo lan 2 KHONG file -> thoat 0 + ban 1 hien cua so", r.returncode == 0 and got)
check("P12: van chi 1 ban (pid trong instance.json = ban 1)", read_info().get("pid") == p1.pid)
p1.kill()  # Linux SIGKILL / Windows TerminateProcess (giet cung)
p1.wait(10)
check(
    "P13: kill -9 ban 1 -> instance.json bi bo lai (pid chet)",
    read_info() is not None and read_info().get("pid") == p1.pid,
)
p3 = subprocess.Popen([PY, RUN], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PROCS.append(p3)
ok = wait(lambda: read_info() is not None and read_info().get("pid") == p3.pid, 60)
check("P14: sau crash, mo lai -> thanh ban chinh (khoa cu khong chan)", ok and p3.poll() is None)
p3.terminate()
try:
    p3.wait(20)
except subprocess.TimeoutExpired:
    p3.kill()
print(
    "[W] can chung minh tren Windows that: mutex ERROR_ALREADY_EXISTS (183), mo 2 lan tu Explorer, "
    "Run key --resume, AllowSetForegroundWindow/SetForegroundWindow, named pipe AF_PIPE."
)
finish()
