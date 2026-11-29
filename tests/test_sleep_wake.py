"""HARDEN G6 (v1.6.7): may NGU / DONG NAP giua dot -> thuc day tu hoi phuc, khong treo.

Gia lap (khong the cho VM ngu that):
  A. llama-server (tests/fake_llama_server.py, tien trinh THAT) bi SIGSTOP 20 s
     giua luc dang stream 1 trang roi SIGCONT -> trang doc xong, du chu.
  B. dong ho he thong (time.time) NHAY +3600 s giua luc doc 1 trang (= may ngu
     1 gio roi thuc day) -> KHONG coi la "het han trang" gia; trang doc xong.
  C. nhay dong ho + server mat ket noi sau khi thuc day -> doc lai trang 1 lan
     (server moi), khong bao loi trang, khong tang dem ngat mach.
  D. mat mang 5 phut (dong ho gia) giua dot dich PDF that -> cho Google, tu dich
     tiep, 0 doan offline, 0 doan mat.
  E. dong ho nhay +2 gio khi dang cho mang -> thu lai NGAY (khong treo);
     dong ho LUI 1 gio (dong bo gio sau khi thuc day) -> van thu lai dung nhip,
     khong phai cho them 1 gio.
  F. cua so Google Dich (worker THAT tests/gwin_fake_worker.py) bi SIGSTOP 15 s
     giua luc dich -> SIGCONT -> doan dich xong; bi treo qua han -> bao loi
     ro rang (khong treo), SIGCONT -> doan sau dich duoc.

Chay: python tests/test_sleep_wake.py  -> "PASSED n/m"
"""

import os
import signal
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import (
    config,  # noqa: E402
    ocr_vlm,  # noqa: E402
)
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402


def _suspend(pid):
    """Gia lap may ngu: dung tien trinh. Linux SIGSTOP; Windows (khong co SIGSTOP)
    -> psutil.Process.suspend() (NtSuspendProcess)."""
    if hasattr(signal, "SIGSTOP"):
        os.kill(pid, signal.SIGSTOP)
    else:
        import psutil

        # ca CAY tien trinh: python trong venv Windows la launcher -> tien trinh that la con
        # (do that tren PC: chi dung launcher -> worker van tra loi, F3 sai).
        _p = psutil.Process(pid)
        for _q in [_p] + _p.children(recursive=True):
            _q.suspend()


def _resume(pid):
    if hasattr(signal, "SIGCONT"):
        os.kill(pid, signal.SIGCONT)
    else:
        import psutil

        # ca CAY tien trinh: python trong venv Windows la launcher -> tien trinh that la con
        # (do that tren PC: chi dung launcher -> worker van tra loi, F3 sai).
        _p = psutil.Process(pid)
        for _q in [_p] + _p.children(recursive=True):
            _q.resume()


def _hard_kill(pid):
    """Giet cung (mo phong crash): Linux SIGKILL, Windows TerminateProcess."""
    if hasattr(signal, "SIGKILL"):
        os.kill(pid, signal.SIGKILL)
    else:
        import psutil

        # ca CAY tien trinh: python trong venv Windows la launcher -> tien trinh that la con
        # (do that tren PC: chi dung launcher -> worker van tra loi, F3 sai).
        _p = psutil.Process(pid)
        for _q in [_p] + _p.children(recursive=True):
            _q.kill()


PASSED = 0
TOTAL = 0
FAILS = []


def check(name, cond, detail=""):
    global PASSED, TOTAL
    TOTAL += 1
    if cond:
        PASSED += 1
        print("ok  ", name)
    else:
        FAILS.append(name)
        print("FAIL", name, str(detail)[:300])


TMP = tempfile.mkdtemp(prefix="sleepwake_")
FAKE = os.path.join(HERE, "fake_llama_server.py")
TXT = os.path.join(TMP, "page.txt")
PAGE = " ".join(
    f"Patient {i} with chronic heart failure (NYHA class {1 + i % 4}) received furosemide {20 + 10 * i} mg "
    f"and bisoprolol {i % 5 + 1}.25 mg; ejection fraction was {25 + i}% on day {i * 3 + 2}."
    for i in range(14))
with open(TXT, "w", encoding="utf-8") as f:
    f.write(PAGE)
os.environ["FAKE_LLAMA_TEXT"] = TXT
os.environ["SACHDICH_LLAMA_SERVER"] = FAKE
os.environ["FAKE_LLAMA_LOG"] = os.path.join(TMP, "req.log")
os.environ["FAKE_LLAMA_LOAD_S"] = "0.2"
MDIR = os.path.join(TMP, "models")


def _fake_paths(key):
    d = os.path.join(MDIR, key)
    os.makedirs(d, exist_ok=True)
    out = []
    for n in ("m.gguf", "p.gguf"):
        fp = os.path.join(d, n)
        if not os.path.exists(fp):
            open(fp, "wb").close()
        out.append(fp)
    return tuple(out)


ocr_vlm.model_paths = _fake_paths
ocr_vlm.is_installed = lambda k: k == "lighton1b"
ocr_vlm.cache_dir = lambda k: os.path.join(TMP, "cache", k)
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"


class JumpClock:
    """Thay module ``time`` trong ocr_vlm: time() = gio that + offset (nhay)."""

    def __init__(self, real):
        self._r = real
        self.offset = 0.0

    def time(self):
        return self._r.time() + self.offset

    def __getattr__(self, n):
        return getattr(self._r, n)


def new_server():
    s = ocr_vlm.LlamaServer("lighton1b", exe=FAKE, threads=1)
    s.start(load_timeout=30)
    return s


# ---------------------------------------------------------------- A
print("== A. llama-server bi SIGSTOP 20 s giua trang -> SIGCONT -> doc xong ==")
os.environ["FAKE_LLAMA_MODE"] = "slow"
srv = new_server()
res = {}


def _read(s, out):
    try:
        out["r"] = s.read_page(b"\x89PNG fake", "prompt", 900, deadline=120)
    except Exception as e:  # noqa: BLE001
        out["e"] = e


th = threading.Thread(target=_read, args=(srv, res))
t0 = time.time()
th.start()
time.sleep(1.2)
_suspend(srv.proc.pid)
time.sleep(20)
_resume(srv.proc.pid)
th.join(120)
el = time.time() - t0
check("A1 khong treo (xong trong < 60 s sau khi tiep tuc)", not th.is_alive() and el < 80, f"{el:.1f}s")
check("A2 doc xong, du chu, finish=stop", "r" in res and res["r"][0] == PAGE and res["r"][1] == "stop",
      res.get("e"))
srv.stop()

# ---------------------------------------------------------------- B
print("== B. dong ho nhay +3600 s giua luc doc (may ngu 1 gio) -> khong 'het han' gia ==")
clk = JumpClock(ocr_vlm.time)
srv = new_server()
res = {}
with patch.object(ocr_vlm, "time", clk):
    th = threading.Thread(target=_read, args=(srv, res))
    th.start()
    time.sleep(1.2)
    clk.offset += 3600
    th.join(120)
check("B1 doc xong du chu (khong PageReadError timeout)", "r" in res and res["r"][0] == PAGE,
      repr(res.get("e")) + " " + str(getattr(res.get("e"), "why", "")))
check("B2 thoi gian doc bao cao KHONG tinh gio ngu (< 600 s)", "r" in res and res["r"][2] < 600,
      res.get("r", (0, 0, 0))[2] if "r" in res else "")
check("B3 server ghi nhan da ngu/thuc day (suspended_s >= 3000)", getattr(srv, "suspended_s", 0) >= 3000,
      getattr(srv, "suspended_s", None))
srv.stop()

# ---------------------------------------------------------------- C
print("== C. thuc day + server mat ket noi -> doc lai trang 1 lan bang server moi ==")
ocr_vlm.MANAGER = ocr_vlm.Manager()
said = []
ocr_vlm.begin_job(lambda k, kw: said.append(k))
from PIL import Image  # noqa: E402

img = Image.new("RGB", (400, 560), "white")
img.putpixel((7, 7), (0, 0, 0))
base_res = {"text": PAGE, "blocks": [{"text": PAGE, "words": []}], "low_conf_words": []}
clk = JumpClock(ocr_vlm.time)
killed = {}


def _kill_on_wake():
    # doi request dau tien bat dau stream, roi "ngu" (nhay dong ho) + server chet
    for _ in range(200):
        m = ocr_vlm.MANAGER
        s = m.server
        if s is not None and s._inflight and s._resp is not None:
            time.sleep(0.6)
            clk.offset += 3600
            killed["pid"] = s.proc.pid
            _hard_kill(s.proc.pid)
            return
        time.sleep(0.05)


with patch.object(ocr_vlm, "time", clk):
    kt = threading.Thread(target=_kill_on_wake)
    kt.start()
    ocr_vlm.set_page("1")
    r = ocr_vlm.second_read(img, dict(base_res), "en", {"ocr_read_mode": "best", "ocr_min_conf": 60})
    kt.join(30)
vinfo = r.get("ocr_vlm") or {}
check("C1 server bi giet sau khi 'thuc day' (dung kich ban)", bool(killed.get("pid")), killed)
check("C2 trang van duoc doc Ky nhat (doc lai 1 lan)", vinfo.get("model") == "lighton1b" and not vinfo.get("cached"),
      vinfo)
check("C3 khong bao 'trang loi' cho user", "ocr_vlm_page_fail" not in said, said)
check("C4 dem ngat mach khong tang", ocr_vlm.MANAGER.fail_streak == 0, ocr_vlm.MANAGER.fail_streak)
ocr_vlm.end_job()
check("C5 ket thuc dot -> khong con llama-server", not list(ocr_vlm.live_servers()))
os.environ["FAKE_LLAMA_MODE"] = "normal"

# ---------------------------------------------------------------- D/E: mat mang
config.BASE_DIR = TMP


class Clock:
    def __init__(self):
        self.t = 2_000_000.0
        self.hooks = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        for h in list(self.hooks):
            h(self)


class World:
    def __init__(self, down_from=3):
        self.calls = 0
        self.argos = 0
        self.down_from = down_from
        self.back = False
        self.probe_times = []

    def google(self, text, src, dst):
        self.calls += 1
        if self.calls >= self.down_from and not self.back:
            self.probe_times.append(CLOCK.t)
            raise T.NetworkError("Không có mạng (mất kết nối)") if hasattr(T, "NetworkError") else \
                ConnectionError("Network is unreachable")
        return "Bản dịch: " + text

    def argos_tr(self, text, src, dst, terms=None):
        self.argos += 1
        return "[OFF] " + text


def mk_tr(path):
    s = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
         "medical_glossary": False, "specialty": "general", "libretranslate_url": ""}
    config.apply_translate_mode(s, "online_only")
    tr = T.Translator(settings=s, tm=T.TranslationMemory(path))
    tr.online_policy.sleep = CLOCK.sleep
    tr.online_policy.now = CLOCK.now
    return tr


def make_pdf(path):
    doc = fitz.open()
    for k in range(3):
        pg = doc.new_page(width=595, height=842)
        for j in range(2):
            pg.insert_textbox(fitz.Rect(72, 90 + 120 * j, 520, 150 + 120 * j),
                              f"Patient {k}-{j} receives furosemide 40 mg daily for heart failure.",
                              fontsize=12, fontname="helv")
    doc.save(path)
    doc.close()


SRC = os.path.join(TMP, "book.pdf")
make_pdf(SRC)
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}


def run_book(world, out, hooks):
    tr = mk_tr(os.path.join(TMP, os.path.basename(out) + ".db"))
    CLOCK.hooks = hooks
    with patch.object(T, "_google_translate", side_effect=world.google), \
         patch.object(T, "_argos_translate", side_effect=world.argos_tr), \
         patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
         patch.object(T.Translator, "_use_browser", lambda self: False), \
         patch.object(T.time, "sleep", lambda s: None):
        t_real = time.time()
        rep = PT.translate_pdf_layout(SRC, out, tr, dict(OPTS))
    return rep, time.time() - t_real


print("== D. mat mang 5 phut (dong ho gia) giua dot -> cho, tu dich tiep ==")
CLOCK = Clock()
w = World()
t_back = CLOCK.t + 300
rep, real_s = run_book(w, os.path.join(TMP, "d.vi.pdf"),
                       [lambda c: setattr(w, "back", True) if c.t >= t_back else None])
check("D1 dich xong ca 6 doan, 0 offline", rep.get("translated_blocks", 0) >= 6 and w.argos == 0
      and not rep.get("offline_blocks"), (rep.get("translated_blocks"), w.argos, rep.get("offline_blocks")))
check("D2 da cho >= 300 s gio gia lap (khong bo cuoc)", CLOCK.t - 2_000_000 >= 300, CLOCK.t - 2_000_000)
check("D3 thu lai trong luc mat mang (khong ngu im)", len(w.probe_times) >= 2, len(w.probe_times))
check("D4 khong treo (gio that < 60 s)", real_s < 60, f"{real_s:.1f}s")
txt = "".join(p.get_text() for p in fitz.open(os.path.join(TMP, "d.vi.pdf")))
check("D5 file xuat: moi doan la ban online", txt.count("Bản dịch") >= 6 and "[OFF]" not in txt, txt[:120])

print("== E1. dong ho nhay +2 gio khi dang cho mang -> thu lai ngay ==")
CLOCK = Clock()
w = World()
state = {"jumped": None}


def _jump_fwd(c):
    if state["jumped"] is None and w.probe_times:
        state["jumped"] = c.t + 7200
        c.t += 7200
    elif state["jumped"] is not None and len(w.probe_times) >= 2:
        w.back = True


rep, real_s = run_book(w, os.path.join(TMP, "e1.vi.pdf"), [_jump_fwd])
gap_after = (w.probe_times[1] - state["jumped"]) if len(w.probe_times) > 1 and state["jumped"] else None
check("E1a sau khi nhay +2 gio -> lan thu ke tiep <= 2 s (gia lap)", gap_after is not None and gap_after <= 2,
      gap_after)
check("E1b dich xong, 0 offline", rep.get("translated_blocks", 0) >= 6 and w.argos == 0)

print("== E2. dong ho LUI 1 gio khi dang cho mang -> khong phai cho them 1 gio ==")
CLOCK = Clock()
w = World()
state = {"back_at": None, "elapsed": 0.0}
_prev = {"t": None}


def _jump_back(c):
    # dem thoi gian TROI THAT (khong tinh cu lui dong ho)
    if _prev["t"] is not None:
        d = c.t - _prev["t"]
        if d > 0:
            state["elapsed"] += d
    if state["back_at"] is None and w.probe_times:
        state["back_at"] = state["elapsed"]
        c.t -= 3600
    elif state["back_at"] is not None and len(w.probe_times) >= 3:
        w.back = True
    _prev["t"] = c.t


rep, real_s = run_book(w, os.path.join(TMP, "e2.vi.pdf"), [_jump_back])
waited = state["elapsed"] - (state["back_at"] or 0)
gap = OP.OnlinePolicy(mk_tr(os.path.join(TMP, "g.db"))).next_probe_gap()
check("E2a sau khi lui dong ho: 2 lan thu tiep theo trong < 3x nhip thu (khong cho them 3600 s)",
      waited < 3 * max(gap, 60) + 5 and waited < 3600, f"waited={waited:.0f}s gap={gap}")
check("E2b dich xong, 0 offline", rep.get("translated_blocks", 0) >= 6 and w.argos == 0)
check("E2c khong treo (gio that < 60 s)", real_s < 60, f"{real_s:.1f}s")

# ---------------------------------------------------------------- F: cua so Google
print("== F. cua so Google Dich (worker that) bi SIGSTOP -> SIGCONT ==")
from app.google_browser import GoogleBrowserWorker  # noqa: E402

GD = os.path.join(TMP, "gwin")
os.makedirs(GD, exist_ok=True)
os.environ["GWIN_DIR"] = GD
w = GoogleBrowserWorker(cmd=[sys.executable, os.path.join(HERE, "gwin_fake_worker.py")],
                        transport="conn", persist=True, persist_dir=GD, on_verification_needed=lambda u: None)
try:
    w.start()
    r1 = w.translate("Heart failure.", "en", "vi", timeout=60)
    pid = w._proc.pid
    check("F1 cua so gia dich duoc truoc khi ngu", bool(r1), r1)
    out = {}

    def _tr2():
        try:
            out["r"] = w.translate("Furosemide 40 mg.", "en", "vi", timeout=60)
        except Exception as e:  # noqa: BLE001
            out["e"] = e

    th = threading.Thread(target=_tr2)
    _suspend(pid)
    th.start()
    time.sleep(15)
    _resume(pid)
    th.join(90)
    check("F2 SIGSTOP 15 s -> SIGCONT -> doan dich xong", not th.is_alive() and bool(out.get("r")), out)
    _suspend(pid)
    t0 = time.time()
    try:
        r3 = w.translate("Treo qua han.", "en", "vi", timeout=3, wait_timeout=6)
        e3 = None
        print("   F3 tra ve (khong mong doi):", repr(r3), "trang thai tien trinh:",
              (open(f"/proc/{pid}/stat").read().split()[2] if os.path.exists(f"/proc/{pid}/stat") else "?"))
    except Exception as e:  # noqa: BLE001
        e3 = e
    el = time.time() - t0
    check("F3 treo qua han -> bao loi ro rang trong <= 15 s (khong treo)", e3 is not None and el <= 15,
          f"{type(e3).__name__ if e3 else None} {el:.1f}s")
    try:
        _resume(pid)
    except Exception:  # noqa: BLE001 - OSError / psutil.NoSuchProcess
        pass
    # App that (Translator._translate_via_browser): loi Unavailable -> close_browser_worker
    # roi lan can Google sau mo worker MOI (bao user) - lam dung nhu vay.
    try:
        w.shutdown()
    except Exception:  # noqa: BLE001
        pass
    w = GoogleBrowserWorker(cmd=[sys.executable, os.path.join(HERE, "gwin_fake_worker.py")],
                            transport="conn", persist=True, persist_dir=GD, on_verification_needed=lambda u: None)
    try:
        r4 = w.translate("Recovered after wake.", "en", "vi", timeout=60)
    except Exception as e:  # noqa: BLE001
        r4 = f"ERR {type(e).__name__}: {e}"
    check("F4 thuc day -> doan sau dich duoc (worker moi/noi lai)", bool(r4) and not str(r4).startswith("ERR"), r4)
finally:
    try:
        w.shutdown()  # dong THAT worker test (persist=True: close() chi tach ra, cua so o lai)
    except Exception:  # noqa: BLE001
        pass

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    print("FAILS:", FAILS)
sys.exit(0 if PASSED == TOTAL else 1)
