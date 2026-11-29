"""GWIN (fix45 final, 2026-11-26): cua so Google Dich o "mai mai" - ke ca khi THOAT
APP - va gan lai khi mo app; G8 trang dong y cookie cua Google.

User 2026-11-24 07:22: app KHONG BAO GIO dong cua so Google (khong khi xong job,
loi, mat mang hay thoat app); mo lai app thi gan lai; user tu dong thi chi mo
lai khi can + bao 1 lan. Audit C2/1.6: che do "Cua so rieng cua phan mem" bi
dong khi thoat app (gui.destroy -> close_browser_worker -> worker.close() kill).

Moi "app" la 1 TIEN TRINH THAT (tests/gwin_fake_app.py) thoat that; worker la
_worker_main THAT voi driver gia (tests/gwin_fake_worker.py) - khong WebView2,
khong trinh duyet that, khong mang. Phan cua so that tren Windows: [W].
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401,I001
import _no_browser  # noqa: E402,F401,I001

import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import google_browser as gb  # noqa: E402
from app.profile_lock import pid_alive  # noqa: E402

PASS = [0]
FAIL = []


def check(name, cond, extra=""):
    if cond:
        PASS[0] += 1
        print(f"[OK] {name}")
    else:
        FAIL.append(name)
        print(f"[FAIL] {name} {extra}")


HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "gwin_fake_app.py")


def run_app(mode, action, d, text, env=None, timeout=90):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run([sys.executable, APP, mode, action, d, text], capture_output=True, text=True,
                       timeout=timeout, env=e, cwd=ROOT)
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    try:
        return json.loads(lines[-1]), p
    except Exception:  # noqa: BLE001
        return {"error": f"no json rc={p.returncode} err={p.stderr[-400:]}"}, p


def wlog(d):
    try:
        with open(os.path.join(d, "windows.log"), encoding="utf-8") as f:
            # dong hong (khong co '<pid> <su kien>') -> giu lai thanh ("?", dong) de check that bai
            # RO RANG thay vi crash ca bo test (PC wintest: ValueError unpack).
            return [ln.split(" ", 1) if " " in ln else ["?", ln] for ln in f.read().splitlines()]
    except OSError:
        return []


def creates(d):
    return [pid for pid, ev in wlog(d) if ev == "create"]


def wait_dead(pid, t=8.0):
    end = time.time() + t
    while pid_alive(pid) and time.time() < end:
        time.sleep(0.05)
    return not pid_alive(pid)


def reap():
    # Worker la chau (con cua app da thoat) -> tren Linux tro thanh zombie cua
    # init/subreaper; pid_alive dung os.kill(0) nen zombie van "song". Don zombie
    # neu chinh test nay la subreaper (khong phai thi bo qua). Windows: khong co
    # zombie / waitpid(-1) -> khong can don.
    if not hasattr(os, "WNOHANG"):
        return
    try:
        while True:
            pid, _ = os.waitpid(-1, os.WNOHANG)
            if pid == 0:
                break
    except ChildProcessError:
        pass


def proc_state(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(") ", 1)[1].split()[0]
    except Exception:  # noqa: BLE001
        return "?"


def really_alive(pid):
    return pid_alive(pid) and proc_state(pid) not in ("Z", "X")


# Test la subreaper: worker mo coi gan ve test -> zombie duoc don, pid_alive dung.
try:
    import ctypes

    ctypes.CDLL("libc.so.6").prctl(36, 1)  # PR_SET_CHILD_SUBREAPER
except Exception:  # noqa: BLE001
    pass

# ============================================================== A. cua so rieng
D = tempfile.mkdtemp(prefix="gwin A ")
r1, p1 = run_app("app_window", "close", D, "Hello one")
W = r1.get("worker_pid")
check("A1 app #1: dich qua cua so rieng OK (worker moi)", r1.get("result", "").startswith("VI[Hello one]")
      and r1.get("attached") is False, str(r1))
time.sleep(1.0)
reap()
check("A2 thoat app #1 (close = gui.destroy) -> tien trinh cua so VAN SONG", W and really_alive(W), f"W={W}")
st = gb.read_worker_state(D)
check("A3 file trang thai co PID + diem noi + khoa", st is not None and st["pid"] == W and st["address"]
      and len(st["key"]) == 32, str(st and {k: st[k] for k in ("pid", "family")}))
if os.name != "nt":
    mode = os.stat(os.path.join(D, gb.WORKER_STATE_NAME)).st_mode & 0o777
    check("A4 file trang thai chi user doc duoc (0600)", mode == 0o600, oct(mode))
check("A5 khong co lenh destroy nao toi cua so khi thoat app",
      not any(ev == "destroy" for _, ev in wlog(D)), str(wlog(D)))
check("A5b cua so HIEN ngay lan dich dau (khong an - user moi tu dong duoc)",
      [ev for _, ev in wlog(D)][:3] == ["create", "show", "load Hello one"], str(wlog(D)))
if os.name != "nt":
    try:
        sid = os.getsid(W)
    except Exception:  # noqa: BLE001
        sid = None
    check("A6 worker chay TACH ROI (phien rieng, start_new_session)", sid == W, f"sid={sid} W={W}")

r2, _ = run_app("app_window", "close", D, "Hello two")
check("A7 mo lai app #2 -> GAN LAI dung worker cu (cung PID), khong spawn", r2.get("attached") is True
      and r2.get("worker_pid") == W and r2.get("result", "").endswith(f"#{W}"), str(r2))
check("A8 van chi 1 cua so (1 lan create)", len(creates(D)) == 1, str(creates(D)))
check("A9 lan gan lai khong bao 'mo lai' (cua so chua bao gio bi dong)", r2.get("reopened") is False, str(r2))

r3, _ = run_app("app_window", "crash", D, "Hello three")
time.sleep(0.8)
reap()
check("A10 app #3 thoat DOT NGOT (khong close) -> cua so van song", really_alive(W)
      and r3.get("result", "").endswith(f"#{W}"), str(r3))
r4, _ = run_app("app_window", "close", D, "Hello four")
check("A11 app #4 sau crash -> gan lai cung worker, 1 cua so", r4.get("attached") is True
      and r4.get("worker_pid") == W and len(creates(D)) == 1, str(r4))

# ---- user tu dong cua so
open(os.path.join(D, f"USER_CLOSE_{W}"), "w").close()
reap()
end = time.time() + 10
while really_alive(W) and time.time() < end:
    time.sleep(0.05)
    reap()
check("A12 user dong cua so -> worker TU THOAT (<10 s)", not really_alive(W), f"state={proc_state(W)}")
check("A13 file trang thai bi xoa, co dau 'user da dong'", gb.read_worker_state(D) is None
      and os.path.exists(os.path.join(D, gb.WORKER_CLOSED_NAME)))
r5, _ = run_app("app_window", "close", D, "Hello five")
W2 = r5.get("worker_pid")
check("A14 can Google lan sau -> MO LAI cua so moi + bao user (reopened)", W2 and W2 != W
      and r5.get("attached") is False and r5.get("reopened") is True and r5.get("result", "").endswith(f"#{W2}"), str(r5))
r6, _ = run_app("app_window", "close", D, "Hello six")
check("A15 chi bao 1 LAN: lan gan lai sau khong bao nua", r6.get("attached") is True and r6.get("reopened") is False
      and r6.get("worker_pid") == W2, str(r6))
check("A16 tong so cua so tao ra = 2 (1 truoc + 1 sau khi user dong)", len(creates(D)) == 2, str(creates(D)))

# ---- 2 app mo cung luc khi CHUA co cua so: van chi 1 cua so
assert gb.shutdown_app_window(persist_dir=D) is True
reap()
check("A17 shutdown_app_window (chi cho cap nhat/go cai) -> worker thoat, khong de dau 'user dong'",
      not really_alive(W2) and gb.read_worker_state(D) is None
      and not os.path.exists(os.path.join(D, gb.WORKER_CLOSED_NAME)), f"alive={really_alive(W2)}")
n_before = len(creates(D))
res = {}


def _par(i):
    res[i] = run_app("app_window", "close", D, f"Par {i}")[0]


ths = [threading.Thread(target=_par, args=(i,)) for i in range(2)]
for t in ths:
    t.start()
for t in ths:
    t.join(120)
new_creates = len(creates(D)) - n_before
oks = [r for r in res.values() if str(r.get("result", "")).startswith("VI[")]
check("A18 2 app mo CUNG LUC -> chi 1 cua so moi (khoa chu duy nhat)", new_creates == 1, f"{new_creates} {res}")
check("A19 ca 2 app deu dich duoc HOAC app thu 2 bao ro 'dang duoc cua so khac dung' (khong treo)",
      len(oks) == 2 or (len(oks) == 1 and any("khác dùng" in str(r.get("error", "")) for r in res.values())), str(res))
pids = {r.get("worker_pid") for r in oks}
check("A20 moi ban dich deu tu CUNG 1 worker", len(pids) == 1, str(pids))

# ---- file trang thai cu / gia
gb.shutdown_app_window(persist_dir=D)
reap()
D2 = tempfile.mkdtemp(prefix="gwin stale ")
dead = subprocess.Popen([sys.executable, "-c", "pass"])
dead.wait()
gb._write_json_private(os.path.join(D2, gb.WORKER_STATE_NAME), {
    "proto": gb.PERSIST_PROTO, "pid": dead.pid, "family": "AF_UNIX" if os.name != "nt" else "AF_PIPE",
    "address": os.path.join(D2, "nope.sock") if os.name != "nt" else r"\\.\pipe\gwin-nope",
    "key": os.urandom(32).hex(), "started": 0})
r7, _ = run_app("app_window", "close", D2, "Stale")
check("A21 file trang thai voi PID da chet -> bo, mo worker moi", r7.get("attached") is False
      and str(r7.get("result", "")).startswith("VI[Stale]"), str(r7))
gb.shutdown_app_window(persist_dir=D2)
D3 = tempfile.mkdtemp(prefix="gwin reuse ")
gb._write_json_private(os.path.join(D3, gb.WORKER_STATE_NAME), {
    "proto": gb.PERSIST_PROTO, "pid": os.getpid(), "family": "AF_UNIX" if os.name != "nt" else "AF_PIPE",
    "address": os.path.join(D3, "nope.sock") if os.name != "nt" else r"\\.\pipe\gwin-nope2",
    "key": os.urandom(32).hex(), "started": 0})
r8, _ = run_app("app_window", "close", D3, "Reuse")
check("A22 PID con song nhung KHONG phai worker (diem noi khong co) -> khong giet ai, mo worker moi",
      r8.get("attached") is False and str(r8.get("result", "")).startswith("VI[Reuse]") and pid_alive(os.getpid()), str(r8))
gb.shutdown_app_window(persist_dir=D3)

if os.name != "nt":
    # Worker TREO: diem noi ton tai (socket nghe) nhung khong bao gio bat tay.
    D4 = tempfile.mkdtemp(prefix="gwin hung ")
    sp = os.path.join(tempfile.mkdtemp(), "h.sock")
    hs = socket.socket(socket.AF_UNIX)
    hs.bind(sp)
    hs.listen(4)
    hung = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    gb._write_json_private(os.path.join(D4, gb.WORKER_STATE_NAME), {
        "proto": gb.PERSIST_PROTO, "pid": hung.pid, "family": "AF_UNIX", "address": sp,
        "key": os.urandom(32).hex(), "started": 0})
    t0 = time.time()
    r9, _ = run_app("app_window", "close", D4, "Hung")
    hung_dead = wait_dead(hung.pid, 5) or hung.poll() is not None
    check("A23 worker treo -> ket thuc no, mo worker moi, dich tiep (<30 s)", hung_dead
          and str(r9.get("result", "")).startswith("VI[Hung]") and time.time() - t0 < 30, f"{r9} {time.time()-t0:.1f}s")
    hs.close()
    gb.shutdown_app_window(persist_dir=D4)

# ---- tham so spawn tach roi (Windows) + Job Object
flags = gb.detached_spawn_kwargs(True)
calls = []


class _NoBreak(Exception):
    pass


def _fake_popen(cmd, **kw):
    calls.append(kw)
    if len(calls) == 1:
        e = OSError("Access is denied")
        e.winerror = 5
        raise e
    return "proc"


if os.name == "nt":
    check("A24 Windows: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB",
          flags["creationflags"] == 0x8 | 0x200 | 0x01000000, hex(flags["creationflags"]))
    out = gb._popen_detached(["x"], popen=_fake_popen)
    check("A25 Windows: Job khong cho tach -> chay lai khong co breakaway (van tach roi)",
          out == "proc" and calls[1]["creationflags"] == 0x8 | 0x200, str(calls))
else:
    check("A24 POSIX: start_new_session=True", flags.get("start_new_session") is True, str(flags))
    _orig_name = os.name
    try:
        os.name = "nt"
        f_nt = gb.detached_spawn_kwargs(True)
        f_nt2 = gb.detached_spawn_kwargs(False)
        out = gb._popen_detached(["x"], popen=_fake_popen)
    finally:
        os.name = _orig_name
    check("A25 (mo phong Windows) co DETACHED|NEW_GROUP|BREAKAWAY; Job khong cho tach -> chay lai khong breakaway",
          f_nt["creationflags"] == 0x8 | 0x200 | 0x01000000 and f_nt2["creationflags"] == 0x8 | 0x200
          and out == "proc" and calls[1]["creationflags"] == 0x8 | 0x200, str(calls))
src_gb = open(os.path.join(ROOT, "app", "google_browser.py"), encoding="utf-8").read()
src_vlm = open(os.path.join(ROOT, "app", "ocr_vlm.py"), encoding="utf-8").read()
check("A26 Job Object kill-on-close cua app chi gan cho llama-server (ocr_vlm self.proc), khong cho worker",
      "AssignProcessToJobObject" not in src_gb and re.findall(r"self\.job\.assign\((.*?)\)", src_vlm) == ["self.proc"],
      str(re.findall(r"self\.job\.assign\((.*?)\)", src_vlm)))
check("A27 worker THAT mac dinh la worker ben; worker test (cmd rieng) khong ben tru khi persist=True",
      gb.GoogleBrowserWorker().persist is True and gb.GoogleBrowserWorker(cmd=["x"]).persist is False
      and gb.GoogleBrowserWorker(cmd=["x"], transport="conn", persist=True).persist is True)

# Worker chua tung hien cua so (app chua dich doan nao) -> app thoat thi worker
# cung thoat (khong de tien trinh AN ma user khong dong duoc).
DN = tempfile.mkdtemp(prefix="gwin never ")
_wn = gb.GoogleBrowserWorker(cmd=[sys.executable, os.path.join(HERE, "gwin_fake_worker.py")], transport="conn",
                             persist=True, persist_dir=DN)
_wn.start()
_wnp = _wn._proc.pid
_wn.close()
reap()
end = time.time() + 10
while really_alive(_wnp) and time.time() < end:
    time.sleep(0.05)
    reap()
check("A28 cua so chua tung hien -> ngat ket noi thi worker thoat, khong ghi dau 'user dong'",
      not really_alive(_wnp) and gb.read_worker_state(DN) is None
      and not os.path.exists(os.path.join(DN, gb.WORKER_CLOSED_NAME)), proc_state(_wnp))

# ============================================================== B. trinh duyet mac dinh
DB = tempfile.mkdtemp(prefix="gwin B ")
b1, _ = run_app("default", "close", DB, "Bonjour")
launch = open(os.path.join(DB, "launches.log")).read().split()
BP = int(launch[0]) if launch else None
time.sleep(0.8)
reap()
check("B1 app #1 (trinh duyet mac dinh) dich OK", "Bonjour" in str(b1.get("result", "")), str(b1))
check("B2 thoat app #1 -> trinh duyet (ho so rieng) VAN SONG", BP and really_alive(BP), f"BP={BP} {proc_state(BP)}")
b2, _ = run_app("default", "close", DB, "Encore")
launch = open(os.path.join(DB, "launches.log")).read().split()
check("B3 mo lai app #2 -> GAN LAI cung trinh duyet (khong mo cai thu 2)", b2.get("reattached") is True
      and len(launch) == 1 and "Encore" in str(b2.get("result", "")), f"{b2} launches={launch}")
b3, _ = run_app("default", "crash", DB, "Crash")
time.sleep(0.5)
reap()
check("B4 app thoat dot ngot -> trinh duyet van song", really_alive(BP), proc_state(BP))
b4, _ = run_app("default", "close", DB, "After crash")
launch = open(os.path.join(DB, "launches.log")).read().split()
check("B5 sau crash mo lai -> gan lai, van 1 trinh duyet", b4.get("reattached") is True and len(launch) == 1, f"{b4} {launch}")
try:
    os.kill(BP, 15)
except Exception:  # noqa: BLE001
    pass
wait_dead(BP, 5)
reap()
b5, _ = run_app("default", "close", DB, "Reopen")
launch = open(os.path.join(DB, "launches.log")).read().split()
check("B6 user dong trinh duyet -> lan sau mo trinh duyet moi, dich tiep", len(launch) == 2
      and "Reopen" in str(b5.get("result", "")), f"{b5} {launch}")
for pid in launch:
    try:
        os.kill(int(pid), 15)
    except Exception:  # noqa: BLE001
        pass

# ============================================================== C. App THAT (gui.destroy)
DC = tempfile.mkdtemp(prefix="gwin C ")
if os.environ.get("DISPLAY") or os.name == "nt":  # Windows co man hinh, khong co bien DISPLAY
    c1, pc = run_app("gui", "close", DC, "Gui one", timeout=180)
    WC = c1.get("worker_pid")
    time.sleep(0.8)
    reap()
    check("C1 App that: trang thai Google = 'open' khi gan worker", c1.get("gui_status") == "open", str(c1)[:300])
    check("C2 App.destroy() (thoat app that, gui.py hien tai) -> cua so rieng VAN SONG",
          c1.get("after_destroy_worker_alive") is True and WC and really_alive(WC), str(c1)[:300] + pc.stderr[-300:])
    c2, _ = run_app("gui", "close", DC, "Gui two", timeout=180)
    check("C3 mo lai App that -> gan lai cung cua so, van 1 cua so", c2.get("attached") is True
          and c2.get("worker_pid") == WC and len(creates(DC)) == 1, str(c2)[:300])
    gb.shutdown_app_window(persist_dir=DC)
    reap()
else:
    print("[SKIP] C (App that) can DISPLAY - chay duoi xvfb-run -a")

# ============================================================== G8. dong y cookie
P = {"sl": "en", "tl": "vi", "q": "Hello"}
QURL = "https://translate.google.com/m?sl=en&tl=vi&q=Hello"
SAMPLES = {
    "en": ("https://consent.google.com/ml?continue=https://translate.google.com/m%3Fq%3DHello&gl=DE&hl=en",
           '<html><body><h1>Before you continue to Google</h1><p>We use cookies and data to deliver '
           'and maintain Google services</p><form action="https://consent.google.com/save" method="POST">'
           '<button>Reject all</button><button>Accept all</button></form></body></html>'),
    "vi": ("https://consent.google.com/ml?continue=https://translate.google.com/&hl=vi",
           '<html><body><h1>Trước khi bạn tiếp tục truy cập Google</h1><p>Chúng tôi sử dụng cookie và dữ liệu '
           'để...</p><form action="https://consent.google.com/save"><button>Từ chối tất cả</button>'
           '<button>Chấp nhận tất cả</button></form></body></html>'),
    "fr": ("https://consent.google.fr/ml?continue=https://translate.google.com/&hl=fr",
           "<html><body><h1>Avant d'accéder à Google</h1><p>Nous utilisons des cookies et des données "
           'pour...</p><form action="https://consent.google.fr/save"><button>Tout refuser</button>'
           '<button>Tout accepter</button></form></body></html>'),
}


def state_from_html(url, html):
    """Mo phong _VERDICT_JS tren HTML mau (innerText + querySelector form consent)."""
    body = re.sub(r"<[^>]+>", "\n", html)
    consent = bool(re.search(r'<form[^>]+action="[^"]*consent\.google\.', html))
    return {"url": url, "result": None, "body": body[:2000], "consent": consent}


for lg, (u, h) in SAMPLES.items():
    k = gb.page_verdict(state_from_html(u, h), P)[0]
    check(f"G8-1{lg} trang dong y ({lg}, URL consent.google) -> 'consent'", k == "consent", k)
    # Cung noi dung nhung URL bi che (vd trang nhung / chuyen huong): van nhan ra qua form/chu.
    k2 = gb.page_verdict(state_from_html("https://www.google.com/", h), P)[0]
    check(f"G8-2{lg} form 'Before you continue' ({lg}) tren URL khac -> 'consent'", k2 == "consent", k2)
    k3 = gb.page_verdict({"url": "https://www.google.com/", "result": None,
                          "body": re.sub(r"<[^>]+>", "\n", h), "consent": False}, P)[0]
    check(f"G8-3{lg} chi co chu ({lg}, khong doc duoc form) -> 'consent'", k3 == "consent", k3)
k = gb.page_verdict({"url": QURL, "result": "Before you continue to Google, read this.",
                     "body": "Before you continue to Google, read this."}, P)
check("G8-4 BAN DICH co chu 'Before you continue' KHONG bi nham la trang dong y", k == ("result", "Before you continue to Google, read this."), str(k))
check("G8-5 human_step_kind: consent.google.* -> 'consent', /sorry/ -> 'captcha'",
      gb.human_step_kind(SAMPLES["fr"][0]) == "consent"
      and gb.human_step_kind("https://www.google.com/sorry/index?continue=x") == "captcha")
check("G8-6 JS chi DOC trang (khong click/submit/dien form)", not re.search(r"\.click\(|submit\(|\.value\s*=|dispatchEvent",
                                                                            gb._VERDICT_JS), gb._VERDICT_JS[:80])


class _ConsentDriver(gb.WebViewDriver):
    def __init__(self, accept_after=4, lands_home=True):
        self.url = "about:blank"
        self.polls = 0
        self.accept_after = accept_after
        self.lands_home = lands_home
        self.loads = []
        self.shown = 0
        self.accepted = False

    def create(self, title, url):
        pass

    def load_url(self, url):
        self.loads.append(url)
        self.url = url

    def evaluate_js(self, s):
        self.polls += 1
        if not self.accepted:
            if self.polls > self.accept_after:
                self.accepted = True  # = user bam "Chấp nhận tất cả"
                self.url = "https://translate.google.com/" if self.lands_home else self.url
            else:
                return state_from_html(*SAMPLES["vi"])
        if "q=" not in self.url:
            return {"url": self.url, "result": None, "body": "Google Dịch"}
        return {"url": self.url, "result": "Xin chào", "body": ""}

    def current_url(self):
        return self.url

    def show(self):
        self.shown += 1

    def hide(self):
        pass

    def destroy(self):
        pass

    def is_alive(self):
        return True


for lands_home in (True, False):
    calls = []
    drv = _ConsentDriver(lands_home=lands_home)
    s = gb.GoogleBrowserSession(driver=drv, on_verification_needed=lambda u: calls.append(u) or True,
                                poll_interval=0.01)
    out = s.translate("Hello", "en", "vi", timeout=30)
    tag = "ve trang chu" if lands_home else "tu ve dung cau"
    check(f"G8-7 ({tag}) bao user NGAY 1 lan (callback voi URL consent) + hien cua so",
          len(calls) == 1 and gb.is_consent_url(calls[0]) and drv.shown == 1, f"{calls} shown={drv.shown}")
    check(f"G8-8 ({tag}) user bam xong -> tu dich tiep, ra ban dich", out == "Xin chào", repr(out))
    check(f"G8-9 ({tag}) tai lai URL dich dung {1 if lands_home else 0} lan (khong spam)",
          len(drv.loads) == (2 if lands_home else 1), str(len(drv.loads)))

# Dong y + "De sau": job khong fail cung, nhu CAPTCHA.
drv = _ConsentDriver(accept_after=10**9)
s = gb.GoogleBrowserSession(driver=drv, on_verification_needed=lambda u: False, poll_interval=0.01)
try:
    s.translate("Hello", "en", "vi", timeout=30)
    check("G8-10 user chon 'De sau' o trang dong y -> VerificationDeferredError (khong fail cung)", False, "khong raise")
except gb.VerificationDeferredError:
    check("G8-10 user chon 'De sau' o trang dong y -> VerificationDeferredError (khong fail cung)", True)

# End-to-end qua worker ben: app nhan 'verifying' kind=consent, user bam (CONSENT_OK), job tu tiep.
DG = tempfile.mkdtemp(prefix="gwin G8 ")
g1, _ = run_app("app_window", "close", DG, "CONSENT Hello")
check("G8-11 qua worker: app nhan thong bao loai 'consent' + URL consent.google",
      g1.get("human_kind") == "consent" and any(gb.is_consent_url(u) for u in g1.get("verifying_urls", [])), str(g1))
check("G8-12 qua worker: sau khi user bam -> ban dich ve dung, job khong fail", str(g1.get("result", "")).startswith("VI[CONSENT Hello]"), str(g1))
check("G8-13 khong co lenh JS bam/submit nao toi trang", not any(ev == "FORBIDDEN_JS" for _, ev in wlog(DG)))
gb.shutdown_app_window(persist_dir=DG)
reap()

print(f"PASSED {PASS[0]}/{PASS[0] + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
sys.exit(1 if FAIL else 0)
