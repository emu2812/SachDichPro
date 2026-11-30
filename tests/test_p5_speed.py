"""P5 (v1.6.7, user 2026-11-26 22:57-22:59): "Nhường máy" / "Toàn lực".

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_p5_speed.py
        -> "PASSED n/m". Khong can mang (tripwire socket: moi ket noi that = FAIL).

A  app/speed_mode.py (khong GUI): gio HH:MM, khung qua nua dem, quyet dinh
   (tu dong / luon nhuong / luon toan luc / roi may >= 10 phut), Governor voi
   Win32 GIA (SetPriorityClass, GetLastInputInfo) + gio he thong GIA: chi goi
   Win32 khi doi; Below normal CHI khi Nhuong may + dang co viec; KHONG BAO GIO
   IDLE/HIGH/REALTIME; so luong: khong co viec -> ap ngay, dang co viec -> HEN,
   ap o diem an toan (checkpoint); doi gio he thong (nhay toi/lui) -> dung o
   lan kiem ke tiep; Win32 loi -> fail soft. GetTickCount quay vong 49,7 ngay.
   Boc _winapi.CreateProcess/os.startfile: trinh duyet / trinh xem file luon
   Normal khi app dang Nhuong may; tien trinh con tinh toan giu co cua no.
P  perf_policy: child_priority_flag, set_yield + hook, request/checkpoint;
   ocr_engine.tess_run gui co uu tien (Windows gia lap); ocr_vlm: doi che do
   GIUA trang Kỹ nhất -> trang dang doc xong voi -t cu, trang KE TIEP khoi lai
   server voi -t moi, cache trang da doc giu nguyen (0 request moi), ket qua
   giong het; doi do uu tien llama-server dang chay (SetPriorityClass gia).
C  GUI App THAT + duong dich THAT (Google gia + Win32 gia): nut "Tốc độ:" o
   thanh trang thai (12:00 Nhuong may, 01:00 Toan luc (den 05:30), roi may);
   dot dich ban ngay: Below normal + 2 luong trong dot, Normal sau dot; dot
   ban dem: Normal + 4 luong; BAN DICH GIONG HET giua 2 che do; doi gio giua
   khoi -> khoi dang dich giu so luong cu, khoi ke tiep so luong moi; roi may
   luc dang cho CAPTCHA -> Toan luc, co thao tac lai -> Nhuong may <= 5 s;
   menu nhanh + Cai dat luu qua khoi dong lai; gio sai / trung -> giu cu + bao;
   settings khong doc duoc -> khong ghi de; dong app -> tra Normal.
I  i18n du vi/en/fr, cung placeholder, khong tu "app".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ctypes  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only"}, _f)

from app import perf_policy as PP  # noqa: E402
from app import speed_mode as SM  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# may user: 4 luong logic (VM bi cgroup chan con 2 -> gia lap 4 de 2 che do khac nhau)
PP.default_threads = lambda: 4
BN, NM = SM.BELOW_NORMAL, SM.NORMAL


def at(hhmm, day=27):
    return time.strptime(f"2026-11-{day:02d} {hhmm}", "%Y-%m-%d %H:%M")


class FakeSpeedApi:
    def __init__(self):
        self.calls = []
        self.idle = 0.0
        self.fail = set()
        self.cls = NM

    def idle_seconds(self):
        self.calls.append(("idle",))
        if "idle" in self.fail:
            raise OSError("gia lap loi GetLastInputInfo")
        return self.idle

    def set_priority(self, cls):
        self.calls.append(("prio", cls))
        if "prio" in self.fail:
            raise OSError("gia lap loi SetPriorityClass")
        self.cls = cls
        return True

    def get_priority(self):
        return self.cls

    def prios(self):
        return [c[1] for c in self.calls if c[0] == "prio"]


# ====================================================================== A
print("== A: speed_mode ==")
check("A1 gio hop le", [SM.parse_hhmm(x) for x in ("00:00", "0:00", "5:30", "05:30", "23:59", "7h05", "12.30")]
      == [0, 0, 330, 330, 1439, 425, 750])
check("A1b gio sai -> None", all(SM.parse_hhmm(x) is None for x in
                                 ("24:00", "5:60", "", None, "abc", "5", "5:3", "-1:00", "123:00", "05:30:00")))
check("A1c fmt", SM.fmt_hhmm(330) == "05:30" and SM.fmt_hhmm(0) == "00:00" and SM.fmt_hhmm(1440 + 5) == "00:05")
W = (SM.parse_hhmm("23:00"), SM.parse_hhmm("05:30"))
check("A2 khung qua nua dem 23:00-05:30", [SM.in_window(SM.parse_hhmm(t), *W) for t in
                                          ("22:59", "23:00", "23:59", "00:00", "03:00", "05:29", "05:30", "12:00")]
      == [False, True, True, True, True, True, False, False])
check("A2b khung trong ngay 13:00-14:00", [SM.in_window(SM.parse_hhmm(t), 780, 840) for t in
                                         ("12:59", "13:00", "13:59", "14:00")] == [False, True, True, False])
check("A2c bat dau == ket thuc -> khung rong (khong bao gio Toan luc ca ngay)",
      not any(SM.in_window(m, 300, 300) for m in range(0, 1440, 7)))
D0 = {}
dd = [SM.decide(D0, at(t), 0) for t in ("00:00", "03:15", "05:29", "05:30", "12:00", "23:59")]
check("A3 mac dinh: 00:00-05:30 Toan luc (den 05:30), con lai Nhuong may",
      [tuple(d) for d in dd] == [("full", "window", "05:30")] * 3 + [("yield", "busy_user", None)] * 3, dd)
check("A3b roi may 599 s -> Nhuong; 600 s -> Toan luc (roi may)",
      SM.decide(D0, at("12:00"), 599).mode == "yield" and tuple(SM.decide(D0, at("12:00"), 600)) == ("full", "idle", None))
check("A3c khong biet thoi gian ranh (None) -> coi nhu co nguoi dung", SM.decide(D0, at("12:00"), None).mode == "yield")
check("A3d tat 'roi may' -> roi 1 gio van Nhuong", SM.decide({"full_power_idle": False}, at("12:00"), 3600).mode == "yield")
check("A3e tat khung gio -> 02:00 van Nhuong", SM.decide({"full_power_window": False}, at("02:00"), 0).mode == "yield")
check("A3f 'Luon nhuong may' -> 02:00 + roi may van Nhuong",
      tuple(SM.decide({"speed_mode": "yield"}, at("02:00"), 9999)) == ("yield", "manual", None))
check("A3g 'Luon toan luc' -> 12:00 co nguoi dung van Toan luc",
      tuple(SM.decide({"speed_mode": "full"}, at("12:00"), 0)) == ("full", "manual", None))
check("A3h gia tri sai trong settings -> mac dinh (khong raise)",
      tuple(SM.decide({"speed_mode": "turbo", "full_power_from": "99:99", "full_power_to": None}, at("01:00"), 0))
      == ("full", "window", "05:30"))
check("A3i khung tuy chinh 22:30-06:00 -> 23:00 Toan luc (den 06:00)",
      tuple(SM.decide({"full_power_from": "22:30", "full_power_to": "06:00"}, at("23:00"), 0))
      == ("full", "window", "06:00"))

# --- Governor
_clock = {"t": at("12:00")}
api = FakeSpeedApi()
PP.set_thread_cap(None)
PP.set_yield(None)
_hook = {"n": 0}
PP.on_change(lambda: _hook.__setitem__("n", _hook["n"] + 1))
g = SM.Governor(api, clock=lambda: _clock["t"])
d = g.tick(D0, busy=False)
check("A4 ban ngay, ranh: Nhuong may; tien trinh app Normal (khong co viec); 2 luong ap ngay",
      d.mode == "yield" and api.prios() == [NM] and PP.thread_cap() == 2 and PP.threads_for("ct2") == 2
      and PP.yielding() is True, (api.prios(), PP.thread_cap()))
g.tick(D0, busy=False)
check("A4b tick lap lai -> KHONG goi SetPriorityClass them", api.prios() == [NM])
g.tick(D0, busy=True)
check("A4c bat dau dot -> Below normal (1 lan)", api.prios() == [NM, BN])
_clock["t"] = at("01:00")
_hook["n"] = 0
d = g.tick(D0, busy=True)
check("A5 doi gio he thong 12:00 -> 01:00 giua dot: Toan luc ngay (Normal), so luong CHI HEN",
      d.mode == "full" and api.prios()[-1] == NM and PP.thread_cap() == 2 and PP.pending_thread_cap() == (True, None)
      and _hook["n"] == 0, (api.prios(), PP.thread_cap(), PP.pending_thread_cap()))
check("A5b checkpoint (giua 2 trang/khoi) -> 4 luong, hook nap lai mo hinh chay 1 lan",
      PP.checkpoint() is True and PP.thread_cap() is None and PP.threads_for("onnx") == 4 and _hook["n"] == 1
      and PP.checkpoint() is False)
_clock["t"] = at("12:00")
g.tick(D0, busy=True)
check("A5c doi gio lui 01:00 -> 12:00 -> Nhuong may lai (Below normal + hen 2 luong)",
      g.decision.mode == "yield" and api.prios()[-1] == BN and PP.pending_thread_cap() == (True, 2))
_clock["t"] = at("01:00")
g.tick(D0, busy=True)
check("A5d nhay qua lai truoc checkpoint -> hen cuoi cung thang (khong ap so luong trung gian)",
      PP.pending_thread_cap() == (True, None) and PP.thread_cap() is None)
PP.checkpoint()
_clock["t"] = at("12:00")
api.idle = 601
d = g.tick(D0, busy=True)
check("A6 roi may 601 s -> Toan luc (roi may)", tuple(d) == ("full", "idle", None) and api.prios()[-1] == NM)
api.idle = 0.4
d = g.tick(D0, busy=True)
check("A6b co thao tac lai -> Nhuong may NGAY o lan kiem ke tiep", d.mode == "yield" and api.prios()[-1] == BN)
g.tick(D0, busy=False)
check("A6c het dot -> Normal + 2 luong ap ngay (khong cho checkpoint)",
      api.prios()[-1] == NM and PP.thread_cap() == 2 and PP.pending_thread_cap()[0] is False)
check("A7 moi muc uu tien da dat chi la Below normal / Normal (KHONG IDLE/HIGH/REALTIME)",
      set(api.prios()) <= {BN, NM} and not any(p & 0x1C0 for p in api.prios()))
api2 = FakeSpeedApi()
api2.fail = {"prio", "idle"}
g2 = SM.Governor(api2, clock=lambda: at("12:00"))
d2 = g2.tick(D0, busy=True)
check("A7b Win32 loi -> khong raise, ghi nhan 1 lan, van Nhuong may + van 2 luong",
      d2.mode == "yield" and g2.prio_failed and g2.idle_failed and PP.thread_cap() == 2)
n_calls = len(api2.calls)
g2.tick(D0, busy=True)
check("A7c sau loi khong goi lai Win32 hong lien tuc", len(api2.calls) == n_calls, api2.calls)
g3 = SM.Governor(None)
check("A7d khong Windows (api None) -> van chay, chi doi so luong", g3.tick({"speed_mode": "full"}, False).mode == "full"
      and PP.thread_cap() is None)
api3 = FakeSpeedApi()
g4 = SM.Governor(api3, clock=lambda: at("12:00"))
g4.tick(D0, busy=True)
g4.shutdown()
check("A7e dong app khi dang Below normal -> tra Normal", api3.prios() == [BN, NM], api3.prios())

# --- Win32Api.idle_seconds that (ctypes) voi user32/kernel32 gia: GetTickCount quay vong
w = SM.Win32Api.__new__(SM.Win32Api)
w._ct = types.SimpleNamespace(sizeof=ctypes.sizeof, byref=ctypes.byref, get_last_error=lambda: 5)  # Linux: khong co get_last_error


class _LII(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint32)]


w._LII = _LII
_tc = {"tick": 5, "last": 0xFFFFFF00, "ok": True, "sz": None}


def _gli(ref):
    ref._obj.dwTime = _tc["last"]
    _tc["sz"] = ref._obj.cbSize
    return _tc["ok"]


w.user32 = types.SimpleNamespace(GetLastInputInfo=_gli)
w.kernel32 = types.SimpleNamespace(GetTickCount=lambda: _tc["tick"],
                                   GetCurrentProcess=lambda: -1,
                                   SetPriorityClass=lambda h, c: _tc.setdefault("set", []).append((h, c)) or 1,
                                   GetPriorityClass=lambda h: NM)
check("A8 GetTickCount quay vong (49,7 ngay) -> van dung 0,261 s", abs(w.idle_seconds() - 0.261) < 1e-9
      and _tc["sz"] == ctypes.sizeof(_LII), w.idle_seconds())
_tc.update(tick=700000, last=100000)
check("A8b 600 s ranh", w.idle_seconds() == 600.0)
_tc["ok"] = False
try:
    w.idle_seconds()
    _raised = False
except OSError:
    _raised = True
check("A8c GetLastInputInfo that bai -> raise (Governor bat, coi nhu co nguoi dung)", _raised)
w.set_priority(BN)
try:
    w.set_priority(0x40)
    _bad = False
except ValueError:
    _bad = True
check("A8d Win32Api tu choi IDLE (0x40); dat Below normal tren GetCurrentProcess()",
      _bad and _tc["set"] == [(-1, BN)], _tc.get("set"))

# --- Boc CreateProcess / startfile
_cp_calls, _sf_calls = [], []
fw = types.SimpleNamespace(CreateProcess=lambda *a: _cp_calls.append(a) or (1, 2, 3, 4))
fos = types.SimpleNamespace(startfile=lambda *a, **k: _sf_calls.append((a, list(apiL.prios()))))
apiL = FakeSpeedApi()
check("A9 cai boc (Windows gia)", SM.install_launch_guard(fw, fos) and SM.install_launch_guard(fw, fos))
_orig_cp_wrapped = fw.CreateProcess
SM._set_proc_priority(apiL, NM)
fw.CreateProcess("a", "b", None, None, 0, 0x08000000, None, None, None)
check("A9b app Normal -> co giu nguyen", _cp_calls[-1][5] == 0x08000000)
SM._set_proc_priority(apiL, BN)
fw.CreateProcess("chrome", "x", None, None, 0, 0x00000200, None, None, None)
check("A9c app Nhuong may -> trinh duyet/tien trinh con khong dat muc -> them NORMAL", _cp_calls[-1][5] == 0x200 | NM)
fw.CreateProcess("tesseract", "x", None, None, 0, 0x08000000 | BN, None, None, None)
check("A9d tien trinh con tinh toan tu dat Below normal -> GIU (khong ep Normal)", _cp_calls[-1][5] == 0x08000000 | BN)
fos.startfile("C:\\\\x\\\\ban dich.pdf")
check("A9e os.startfile khi Nhuong may -> tam Normal trong luc mo, roi Below normal lai",
      _sf_calls[-1][1][-1] == NM and apiL.prios()[-2:] == [NM, BN], (apiL.prios(), _sf_calls))
SM.install_launch_guard(fw, fos)
check("A9f cai 2 lan khong boc chong", fw.CreateProcess is _orig_cp_wrapped)
SM._set_proc_priority(apiL, NM)
check("A9g khong Windows -> khong cai", SM.install_launch_guard() is (os.name == "nt"))

# ====================================================================== P
print("== P: perf_policy / ocr_engine / ocr_vlm ==")
PP.set_yield(None)
check("P1 chua dat: tesseract ke thua (0), llama Below normal (nhu cu)",
      PP.child_priority_flag("tesseract") == 0 and PP.child_priority_flag("llama") == BN)
_ph = {"n": 0}
PP.on_priority(lambda: _ph.__setitem__("n", _ph["n"] + 1))
PP.set_yield(True)
PP.set_yield(True)
check("P2 Nhuong may: ca 2 Below normal; hook goi 1 lan", PP.child_priority_flag("tesseract") == BN
      and PP.child_priority_flag("llama") == BN and _ph["n"] == 1)
PP.set_yield(False)
check("P3 Toan luc: Normal", PP.child_priority_flag("tesseract") == NM and PP.child_priority_flag("llama") == NM)
PP.request_thread_cap(2)
PP.set_thread_cap(None)
check("P4 set_thread_cap truc tiep xoa hen cu", PP.pending_thread_cap() == (False, None))

from app import ocr_engine as OE  # noqa: E402

_runs = []


class _Proc:
    returncode = 0
    stdout = b"ok"
    stderr = b""


class _OsNt:
    name = "nt"

    def __getattr__(self, k):
        return getattr(os, k)


import subprocess  # noqa: E402

with patch.object(OE, "os", _OsNt()), patch.object(subprocess, "run", lambda *a, **k: _runs.append(k) or _Proc()):
    PP.set_yield(True)
    OE.tess_run(["--version"], tesseract_cmd="tesseract")
    PP.set_yield(False)
    OE.tess_run(["--version"], tesseract_cmd="tesseract")
check("P5 tess_run (Windows gia): Nhuong may -> Below normal, Toan luc -> Normal",
      (_runs[0]["creationflags"] & 0x1C060) == BN and (_runs[1]["creationflags"] & 0x1C060) == NM,
      [hex(r.get("creationflags", 0)) for r in _runs])
_cp = {"n": 0}
_orig_ckpt = PP.checkpoint
PP.checkpoint = lambda: _cp.__setitem__("n", _cp["n"] + 1) or False
try:
    OE.ocr_page(Image.new("RGB", (60, 40), "white"), "en", {"ocr_engine": "tesseract"}, None)
except Exception:  # noqa: BLE001
    pass
PP.checkpoint = _orig_ckpt
check("P6 ocr_page goi checkpoint o DAU trang (diem an toan giua 2 trang)", _cp["n"] == 1, _cp)

# --- ocr_vlm: doi che do GIUA trang Kỹ nhất
from app import ocr_vlm  # noqa: E402

TMP = tempfile.mkdtemp(prefix="p5vlm_")
os.environ["SACHDICH_LLAMA_SERVER"] = os.path.join(ROOT, "tests", "fake_llama_server.py")
LOG = os.path.join(TMP, "req.log")
os.environ["FAKE_LLAMA_LOG"] = LOG
TXT = os.path.join(TMP, "vlm.txt")
VLM_TEXT = "The patient was given 5 mg of drug A.\nBlood pressure 120/80 mmHg was stable."
with open(TXT, "w", encoding="utf-8") as f:
    f.write(VLM_TEXT)
os.environ["FAKE_LLAMA_TEXT"] = TXT
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
os.environ.pop("SACHDICH_LLAMA_THREADS", None)
os.environ.pop("SACHDICH_THREADS", None)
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


ocr_vlm.is_installed = lambda k: k == "lighton1b"
ocr_vlm.model_paths = _fake_paths
ocr_vlm.cache_dir = lambda k: os.path.join(TMP, "cache", k)


def n_req():
    try:
        with open(LOG, encoding="utf-8") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def mk_res():
    lines = ["The patient was given 5 mg of drug A.", "Blood pressure 120/80 mmHg was stable."]
    blocks = [{"text": t, "words": [{"text": w, "conf": 95} for w in t.split()]} for t in lines]
    return {"text": "\n".join(lines), "blocks": blocks, "low_conf_words": [], "warnings": []}


def img_for(i):
    im = Image.new("RGB", (400, 560), "white")
    im.putpixel((i % 400, 5), (0, 0, 0))
    return im


def run_page(i):
    ocr_vlm.set_page(str(i + 1))
    PP.checkpoint()  # nhu dau ocr_page
    return ocr_vlm.second_read(img_for(i), mk_res(), "en", {"ocr_read_mode": "best", "ocr_min_conf": 60})


def srv_t():
    s = ocr_vlm.MANAGER.server
    if s is None or s.proc is None:
        return None
    a = list(s.proc.args)
    return a[a.index("-t") + 1]


# MAC DINH (quality-first, chua do -t4==-t2 tren may that): Ky nhat GIU -t co dinh
check("P6x mac dinh LLAMA_FOLLOWS_CAP=False: Nhuong may (tran 2) -> llama van -t 4, tesseract/onnx 2",
      PP.LLAMA_FOLLOWS_CAP is False and PP.set_thread_cap(2) is not None and PP.threads_for("llama") == 4
      and PP.threads_for("tesseract") == 2 and PP.threads_for("onnx") == 2,
      (PP.threads_for("llama"), PP.threads_for("tesseract")))
PP.set_thread_cap(None)
PP.LLAMA_FOLLOWS_CAP = True  # P7: kiem co che khoi lai giua trang (dung khi da do giong het)
os.environ["FAKE_LLAMA_MODE"] = "slow"
ocr_vlm.begin_job(None)
_out = {}
_mid = {}


def _user_back_mid_page():
    # user quay lai may GIUA trang 1 -> Nhuong may (luong khac, nhu GUI)
    t0 = time.time()
    while srv_t() is None and time.time() - t0 < 30:
        time.sleep(0.05)
    _mid["first"] = srv_t()
    t0 = time.time()
    while n_req() < 1 and time.time() - t0 < 30:
        time.sleep(0.02)  # request trang 1 da gui (dang stream)
    PP.request_thread_cap(2)
    _mid["t"] = srv_t()


# trang 1 chay o LUONG CHINH (Linux PR_SET_PDEATHSIG: server chet theo luong da tao no
# - trong app luong dot song suot dot; tren Windows dung Job Object)
th = threading.Thread(target=_user_back_mid_page)
th.start()
_out[0] = run_page(0)
th.join(60)
first_t, _mid_t = _mid.get("first"), _mid.get("t")
srv1 = None
check("P7 Kỹ nhất: trang 1 bat dau -t 4 (Toan luc); doi che do giua trang -> trang 1 doc XONG voi -t 4",
      first_t == "4" and _mid_t == "4" and (_out[0].get("ocr_vlm") or {}).get("model") == "lighton1b"
      and n_req() == 1, (first_t, _mid_t, _out.get(0, {}).get("ocr_vlm")))
srv1 = ocr_vlm.MANAGER.server
os.environ["FAKE_LLAMA_MODE"] = "normal"
r1 = run_page(1)
check("P7b trang 2 (ke tiep) -> server khoi lai voi -t 2, server cu da tat",
      srv_t() == "2" and ocr_vlm.MANAGER.server is not srv1 and srv1 is not None and not srv1.alive()
      and getattr(ocr_vlm.MANAGER, "thread_restarts", []) == [(4, 2)] and n_req() == 2,
      (srv_t(), getattr(ocr_vlm.MANAGER, "thread_restarts", None)))
r0b = run_page(0)
check("P7c trang 1 doc lai sau khi doi -> lay CACHE (0 request moi), ket qua giong het",
      n_req() == 2 and r0b["text"] == _out[0]["text"] and r0b["ocr_vlm"]["cached"] is True)
check("P7d ket qua trang 1 (-t 4) va trang 2 (-t 2) cung noi dung (fake server tat dinh)",
      r1["text"] == _out[0]["text"], (r1["text"], _out[0]["text"]))
PP.request_thread_cap(None)
r2 = run_page(2)
check("P7e quay lai Toan luc -> trang ke tiep -t 4", srv_t() == "4" and n_req() == 3)
PP.LLAMA_FOLLOWS_CAP = False
_srv_k = ocr_vlm.MANAGER.server
PP.request_thread_cap(2)
r3 = run_page(3)
check("P7f mac dinh (False): doi sang Nhuong may -> KHONG khoi lai server, van -t 4 (chi doi uu tien)",
      srv_t() == "4" and ocr_vlm.MANAGER.server is _srv_k and n_req() == 4
      and getattr(ocr_vlm.MANAGER, "thread_restarts", []) == [(4, 2), (2, 4)] and r3["text"] == _out[0]["text"],
      (srv_t(), getattr(ocr_vlm.MANAGER, "thread_restarts", None)))
PP.request_thread_cap(None)
PP.checkpoint()
_sp = []


class _WinDll:
    class kernel32:  # noqa: N801
        @staticmethod
        def SetPriorityClass(h, c):  # noqa: N802
            _sp.append((h, c))
            return 1


_proc8 = ocr_vlm.MANAGER.server.proc
if os.name == "nt":
    # Windows: dung HANDLE THAT cua Popen (truoc day test ghi de _handle=4321 -> poll() loi
    # WinError 6, live_servers() rong -> P8 [] + "Exception ignored in Popen.__del__").
    _h8 = int(_proc8._handle)
    _old_h8 = None
else:
    _old_h8 = getattr(_proc8, "_handle", None)
    _proc8._handle = _h8 = 4321  # Popen POSIX khong co handle Windows -> gia lap
try:
    with patch.object(sys, "platform", "win32"), patch.object(ctypes, "windll", _WinDll, create=True):
        PP.set_yield(True)
        PP.set_yield(False)
finally:
    if os.name != "nt":
        if _old_h8 is None:
            try:
                del _proc8._handle
            except AttributeError:
                pass
        else:
            _proc8._handle = _old_h8
check("P8 doi Nhuong may <-> Toan luc -> doi NGAY muc uu tien llama-server dang chay (Below normal roi Normal)",
      _sp == [(_h8, BN), (_h8, NM)], _sp)
ocr_vlm.end_job()
check("P9 ket thuc dot -> llama-server tat", not ocr_vlm.live_servers())

# ====================================================================== C
print("== C: GUI that ==")
from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
from app import translator as T  # noqa: E402

NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.calls = 0
        self.hold_mark = None
        self.hit = threading.Event()
        self.release = threading.Event()
        self.caps = []  # (doan, tran so luong luc goi)
        self.prios = []

    def google(self, text, src, dst, *a, **k):
        with self.lock:
            self.calls += 1
            self.caps.append((text[:12], PP.thread_cap()))
            self.prios.append(SAPI_REF[0].cls if SAPI_REF else None)  # muc uu tien LUC dich khoi nay
        if self.hold_mark and self.hold_mark in text and not self.hit.is_set():
            self.hit.set()
            self.release.wait(60)
        return "GG: " + text


WW = {"w": World()}
OPENS, DIALOGS = [], []
_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].google(*a, **k)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(G, "open_path", lambda p: OPENS.append(p) or True),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: DIALOGS.append(("info", a))),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: DIALOGS.append(("warn", a))),
    patch.object(G.messagebox, "showerror", lambda *a, **k: DIALOGS.append(("error", a))),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: DIALOGS.append(("ask", a)) and False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _net_trip),
    patch.object(socket, "create_connection", _net_trip),
    patch.object(socket, "getaddrinfo", _net_trip),
]
for _p in _PATCHES:
    _p.start()


def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


G.pdf_page_text = _blocks_text
WORK = tempfile.mkdtemp(prefix="p5 ")
VN = os.path.join(WORK, "Sách y khoa")


def make_pdf(name, tag, pages=2):
    os.makedirs(VN, exist_ok=True)
    path = os.path.join(VN, name)
    doc = fitz.open()
    for pg in range(pages):
        page = doc.new_page(width=595, height=842)
        for k in range(2):
            page.insert_textbox(fitz.Rect(72, 90 + k * 120, 520, 130 + k * 120),
                                f"{tag} p{pg}k{k} the patient has a mild fever today.", fontsize=11, fontname="helv")
    doc.save(path)
    doc.close()
    return path


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def all_done(app):
    return (not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()
            and getattr(app, "_layout_thread", None) is None and app._auto_export_pending is None)


CLOCK = {"t": at("12:00")}
G.App._SPEED_CLOCK = staticmethod(lambda: CLOCK["t"])


def mk_app(**kw):
    sapi = FakeSpeedApi()
    G.App._SPEED_API = sapi
    a = G.App()
    a.update()
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi",
                       "save_location": "beside_source", "open_after": "file", "open_with": ""})
    a.settings.update(kw)
    config.apply_translate_mode(a.settings, "online_only")
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._ms_missing_for_job = lambda: []
    a.files = []
    return a, sapi


def start(app, paths):
    WW["w"] = World()
    OPENS.clear()
    DIALOGS.clear()
    app.files = []
    app.add_paths(paths)
    app._start_job()


def close(app):
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass


def badge(app):
    # UIC: nut chi hien dang NGAN (Nhường máy / Toàn lực, be rong co dinh); trang
    # thai chi tiet (đến 05:30 / rời máy) o dong dau menu -> kiem chu chi tiet o do.
    return app._speed_menu.entrycget(0, "label")


BADGE_SEEN = set()


def badge_short(app):
    BADGE_SEEN.add((app._speed_badge.cget("text"), app._speed_badge.winfo_reqwidth()))
    return app._speed_badge.cget("text")


SAPI_REF = []


def run_book(app, sapi, name, tag, pages=3):
    pdf = make_pdf(name, tag, pages)
    SAPI_REF[:] = [sapi]
    WW["w"].prios = []
    sapi.calls.clear()
    start(app, [pdf])
    prio_in_job = set()
    caps_in_job = set()

    def _cond():
        if app._job_active():
            prio_in_job.add(sapi.cls)
        return all_done(app)

    ok = pump(app, _cond, 120)
    pump(app, lambda: False, 1.3)
    caps_in_job = {c for _t, c in WW["w"].caps}
    # dot ngan co the xong giua 2 lan lay mau GUI -> lay them muc uu tien ghi o MOI khoi dich
    prio_in_job |= set(WW["w"].prios)
    return ok, pdf, prio_in_job, caps_in_job


PP.set_thread_cap(None)
PP.set_yield(None)
app, sapi = mk_app()
pump(app, lambda: False, 1.3)
check("C1 thanh trang thai co nut 'Tốc độ: Nhường máy' (12:00)", badge(app) == "Tốc độ: Nhường máy"
      and app._speed_badge.winfo_ismapped(), badge(app))
CLOCK["t"] = at("01:00")
pump(app, lambda: badge(app) != "Tốc độ: Nhường máy", 3)
check("C1b 01:00 -> 'Tốc độ: Toàn lực (đến 05:30)'", badge(app) == "Tốc độ: Toàn lực (đến 05:30)", badge(app))
check("C1b2 01:00 -> nut ghi ngan 'Tốc độ: Toàn lực'", badge_short(app) == "Tốc độ: Toàn lực", badge_short(app))
CLOCK["t"] = at("12:00")
sapi.idle = 700
pump(app, lambda: "rời máy" in badge(app), 3)
check("C1c roi may 700 s -> 'Tốc độ: Toàn lực (rời máy)'", badge(app) == "Tốc độ: Toàn lực (rời máy)",
      badge(app))
badge_short(app)
sapi.idle = 0
pump(app, lambda: badge(app) == "Tốc độ: Nhường máy", 3)
badge_short(app)
check("C1d UIC: be rong nut Tốc độ KHONG doi giua ngay / dem / roi may (bo cuc khong phu thuoc gio)",
      len({w for _t, w in BADGE_SEEN}) == 1 and len({t for t, _w in BADGE_SEEN}) == 2, sorted(BADGE_SEEN))

# --- C2: dot ban ngay (Nhuong may) vs dot ban dem (Toan luc): ban dich GIONG HET
pump(app, lambda: badge(app) == "Tốc độ: Nhường máy", 3)
ok_d, pdf_d, prio_d, caps_d = run_book(app, sapi, "Nội khoa ngày.pdf", "C2D")
out_d = OPENS[-1] if OPENS else None
check("C2a dot ban ngay xong; trong dot Below normal, 2 luong", ok_d and out_d and prio_d == {BN} and caps_d == {2},
      (ok_d, out_d, prio_d, caps_d))
check("C2b het dot -> tien trinh app ve Normal", sapi.cls == NM and sapi.prios()[-1:] == [NM], sapi.prios())
CLOCK["t"] = at("01:00")
pump(app, lambda: False, 1.3)
ok_n, pdf_n, prio_n, caps_n = run_book(app, sapi, "Nội khoa đêm.pdf", "C2N")
out_n = OPENS[-1] if OPENS else None
check("C2c dot ban dem (Toan luc): Normal suot dot, 4 luong (tran None)",
      ok_n and out_n and prio_n == {NM} and caps_n == {None} and BN not in sapi.prios(), (prio_n, caps_n, sapi.prios()))
# cung noi dung nguon (chi khac nhan C2D/C2N de bo nho dich khong tra san) -> so sau khi bo nhan
_td = [_blocks_text(out_d, i).replace("C2D", "C2") for i in range(3)] if out_d else None
_tn = [_blocks_text(out_n, i).replace("C2N", "C2") for i in range(3)] if out_n else None
_pd = [(p.get("orig"), p.get("trans")) for p in app.pages if p.get("source") == pdf_n]
check("C2d BAN DICH GIONG HET giua Nhuong may va Toan luc (chu tung trang PDF xuat)", _td and _td == _tn
      and "GG:" in _td[0], (_td, _tn))
check("C2e khong trang nao loi / thieu", _pd and all(t for _o, t in _pd), _pd)

# --- C3: doi gio GIUA khoi -> khoi dang goi giu so luong cu, khoi KE TIEP so luong moi
CLOCK["t"] = at("05:29")
pump(app, lambda: False, 1.3)
pdf3 = make_pdf("Ngoại khoa.pdf", "C3", pages=3)
start(app, [pdf3])
WW["w"].hold_mark = "C3 p1k0"
pump(app, lambda: WW["w"].hit.is_set(), 60)
CLOCK["t"] = at("05:31")  # het khung gio dem giua khoi
pump(app, lambda: badge(app) == "Tốc độ: Nhường máy", 3)
_mid = (PP.thread_cap(), PP.pending_thread_cap(), sapi.cls)
WW["w"].release.set()
ok3 = pump(app, lambda: all_done(app), 120)
pump(app, lambda: False, 1.3)
_caps = WW["w"].caps
_ih = next(i for i, (t, _c) in enumerate(_caps) if t.startswith("C3 p1k0"))
check("C3a 05:31 giua khoi: Below normal ngay, so luong CHI HEN (khoi dang goi van 4 luong)",
      _mid == (None, (True, 2), BN), _mid)
_held = [c for t, c in _caps if t.startswith("C3 p1k0")]
_after = [c for t, c in _caps[_ih:] if not t.startswith("C3 p1k0")]
check("C3b khoi dang goi (moi lan goi cua khoi do) = 4 luong; moi khoi SAU do = 2 luong; dot xong day du",
      ok3 and _held and all(c is None for c in _held) and _after and all(c == 2 for c in _after)
      and all(_c is None for _t, _c in _caps[:_ih]), _caps)
app._clear_resume_state()

# --- C4: roi may luc dang cho CAPTCHA -> Toan luc; co thao tac -> Nhuong may <= 5 s
CLOCK["t"] = at("12:00")
pump(app, lambda: False, 1.3)
pdf4 = make_pdf("Da liễu.pdf", "C4", pages=3)
start(app, [pdf4])
WW["w"].hold_mark = "C4 p1k0"
pump(app, lambda: WW["w"].hit.is_set(), 60)
app.translator.last_verification_url = "https://www.google.com/sorry/index?continue=x"
_dlg = pump(app, lambda: getattr(app, "_verify_dialog", None) is not None and app._verify_dialog.winfo_exists(), 5)
sapi.idle = 900
_full = pump(app, lambda: "rời máy" in badge(app) and sapi.cls == NM, 4)
check("C4a dang cho xac minh Google + roi may 15 phut -> Toan luc (Normal)", _dlg and _full, (badge(app), sapi.cls))
sapi.idle = 0.2
_t0 = time.monotonic()
_back = pump(app, lambda: badge(app) == "Tốc độ: Nhường máy" and sapi.cls == BN, 6)
_dt = time.monotonic() - _t0
check("C4b user quay lai (tick CAPTCHA) -> Nhuong may trong <= 5 s", _back and _dt <= 5.0, f"{_dt:.2f}s")
check("C4c hop xac minh van mo (khong bi dong / doi)", app._verify_dialog is not None and app._verify_dialog.winfo_exists())
try:
    app._verify_dialog.destroy()
except Exception:  # noqa: BLE001
    pass
app._verify_dialog = None
app._stop_job()
WW["w"].release.set()
pump(app, lambda: all_done(app), 60)
pump(app, lambda: False, 1.3)
app._clear_resume_state()
check("C4d dung dot -> Normal", sapi.cls == NM)

# --- C5: menu nhanh + Cai dat
_m = app._speed_menu
_idx = [i for i in range(_m.index("end") + 1) if _m.type(i) == "radiobutton"
        and _m.entrycget(i, "label") == app.t("speed_menu_full")]
_m.invoke(_idx[0])
pump(app, lambda: False, 1.3)
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _saved = json.load(f)
check("C5a menu nhanh 'Luôn toàn lực' -> ap ngay + luu settings.json + Cai dat dong bo",
      badge(app) == "Tốc độ: Toàn lực" and _saved.get("speed_mode") == "full"
      and app.speed_mode_combo.get() == app.t("speed_menu_full") and PP.thread_cap() is None, (badge(app), _saved.get("speed_mode")))
check("C5b menu co dung 3 lua chon", [_m.entrycget(i, "label") for i in range(_m.index("end") + 1)
                                     if _m.type(i) == "radiobutton"]
      == [app.t("speed_menu_auto"), app.t("speed_menu_yield"), app.t("speed_menu_full")])
app.speed_mode_combo.set(app.t("speed_menu_auto"))
app.full_from_entry.delete(0, "end")
app.full_from_entry.insert(0, "23:00")
app.full_to_entry.delete(0, "end")
app.full_to_entry.insert(0, "6:15")
app.full_idle_var.set(False)
DIALOGS.clear()
app._save_settings()
pump(app, lambda: False, 1.3)
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _saved = json.load(f)
check("C5c Cai dat: Tu dong, 23:00-06:15, tat roi may -> luu dung, o nhap chuan hoa 06:15",
      _saved.get("speed_mode") == "auto" and _saved.get("full_power_from") == "23:00"
      and _saved.get("full_power_to") == "06:15" and _saved.get("full_power_idle") is False
      and app.full_to_entry.get() == "06:15" and not [d for d in DIALOGS if d[0] == "warn"], (_saved, DIALOGS))
CLOCK["t"] = at("23:30")
pump(app, lambda: False, 1.3)
check("C5d 23:30 -> 'Toàn lực (đến 06:15)'", badge(app) == "Tốc độ: Toàn lực (đến 06:15)", badge(app))
app.full_from_entry.delete(0, "end")
app.full_from_entry.insert(0, "25:00")
app._save_settings()
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _saved = json.load(f)
check("C5e gio sai '25:00' -> GIU 23:00 + bao ro (hop canh bao), o nhap tra ve 23:00",
      _saved.get("full_power_from") == "23:00" and [d for d in DIALOGS if d[0] == "warn" and "25:00" in d[1][1]]
      and app.full_from_entry.get() == "23:00", DIALOGS)
app.full_from_entry.delete(0, "end")
app.full_from_entry.insert(0, "06:15")
DIALOGS.clear()
app._save_settings()
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _saved = json.load(f)
check("C5f bat dau == ket thuc -> giu cu + bao", _saved.get("full_power_from") == "23:00"
      and [d for d in DIALOGS if d[0] == "warn"], DIALOGS)
close(app)
check("C6 dong app -> khong de tien trinh o Below normal", sapi.cls == NM)
G.App._SPEED_API = FakeSpeedApi()
app2 = G.App()
app2.update()
check("C6b mo lai app -> Cai dat toc do con nguyen",
      app2.speed_mode_combo.get() == app2.t("speed_menu_auto") and app2.full_from_entry.get() == "23:00"
      and app2.full_to_entry.get() == "06:15" and app2.full_idle_var.get() is False)
close(app2)

# --- C7: settings.json khong doc duoc -> doi toc do chi trong phien, KHONG ghi de
import builtins  # noqa: E402

_good = open(config.SETTINGS_PATH, encoding="utf-8").read()
_bopen = builtins.open


def _locked_open(f, *a, **k):
    if os.path.abspath(str(f)) == os.path.abspath(config.SETTINGS_PATH):
        raise PermissionError(32, "file dang bi khoa (gia lap)")
    return _bopen(f, *a, **k)


with patch.object(builtins, "open", _locked_open), patch("time.sleep", lambda *_: None):
    _s = config.load_settings()
check("C7a settings khong doc duoc -> toc do theo MAC DINH (Tu dong 00:00-05:30)",
      _s.get("_settings_unreadable") and _s.get("speed_mode") == "auto" and _s.get("full_power_to") == "05:30")
_s["speed_mode"] = "full"
config.save_settings(_s)
check("C7b ... va KHONG ghi de settings.json", open(config.SETTINGS_PATH, encoding="utf-8").read() == _good)

check("C8 khong ket noi mang that nao", NET_CALLS == [], NET_CALLS)

# ====================================================================== I
print("== I: i18n ==")
_KEYS = [k for k in i18n.STRINGS["vi"] if k.startswith(("speed_", "log_speed_", "err_speed_"))
         or k in ("lbl_speed", "chk_full_window", "lbl_full_to", "chk_full_idle", "hint_speed")]
check("I1 du khoa (>= 16)", len(_KEYS) >= 16, len(_KEYS))
_miss = [(lg, k) for lg in ("en", "fr") for k in _KEYS if k not in i18n.STRINGS[lg]]
check("I2 en/fr du moi khoa", not _miss, _miss)
_ph = [k for k in _KEYS if len({tuple(sorted(re.findall(r"{(\w+)}", i18n.STRINGS[lg].get(k, ""))))
                                for lg in ("vi", "en", "fr")}) != 1]
check("I3 cung placeholder 3 ngon ngu", not _ph, _ph)
check("I4 vi khong co tu 'app'", not [k for k in _KEYS if re.search(r"\bapp\b", i18n.STRINGS["vi"][k], re.I)])

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
for f in failed:
    print("  FAIL:", f)
sys.exit(1 if failed else 0)
