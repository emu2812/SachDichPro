"""Test hoi quy realfix B (2026-11-25) - loi tim thay tren may that cua nguoi dung.

  D10  e2e selftest dat _BROWSER_WORKER_BROKEN=True roi reset_batch_flags() xoa
       co -> exe mo cua so WebView2 len google.com/sorry va cho im lang.
       Nay: co disable_browser() rieng, reset KHONG xoa duoc; e2e --offline
       chan socket trong tien trinh (0 request ra mang).
  D1   test thay _google_translate nhung duong trinh duyet THAT van chay ->
       request that tu IP user + cua so CAPTCHA, test cho > 20 phut.
       Nay: tests/_no_browser.py (tat + gai bay BaseException).
       + "13 KB cho > 20 phut": cho xac minh 600 s CHI 1 LAN moi dot mat
       Google (danh dau chan ngay tai nguon), roi N3 bao 1 lan.
  W5   mo lai app tren Chrome 158 that -> tab THU 2 (tab cu dang o trang khong
       phai translate.google). Nay: nho tab rieng trong sachdich_target.json.

Chay: python tests/test_realfix_b.py   (khong mang, khong trinh duyet that;
tesseract that cho phan e2e).
"""

import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import _isolate  # noqa: F401 - worker C: thu muc du lieu tam + chan mang trong tien trinh
except ImportError:  # pragma: no cover - cay cu chua co _isolate
    _isolate = None
import _no_browser  # noqa: E402

sys.path.insert(0, os.path.dirname(HERE))

from app import google_browser as GB  # noqa: E402
from app import system_browser as SB  # noqa: E402
from app import translator as T  # noqa: E402

PASSED, FAILED = [], []


def check(name, cond, extra=""):
    (PASSED if cond else FAILED).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


def _set_disabled(on):
    """Bat/tat co (chi trong test) - mo phong tien trinh CHUA bi tat."""
    GB._BROWSER_DISABLED["on"] = bool(on)
    if on:
        os.environ[GB.NO_BROWSER_ENV] = "1"
    else:
        os.environ.pop(GB.NO_BROWSER_ENV, None)


def mk_tr(**kw):
    d = tempfile.mkdtemp(prefix="rfb-")
    settings = {
        "translate_provider": "google",
        "translate_fallback": True,
        "translate_free_only": True,
        "translate_delay": 0,
        "google_browser": "app_window",
        "medical_glossary": False,
    }
    settings.update(kw.pop("settings", {}))
    return T.Translator(settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")), **kw)


# ====================================================================== A. co tat
print("== A. disable_browser: reset KHONG xoa duoc (D10) ==")
_set_disabled(False)
check("A0 tien trinh moi: duong trinh duyet chua tat", not GB.browser_disabled())
T.disable_browser("test A")
tr = mk_tr()
T.reset_browser_backends()
tr.reset_batch_flags()
check("A1 sau reset_browser_backends + reset_batch_flags van TAT", GB.browser_disabled() and T.browser_disabled())
_orig_avail = T.is_browser_backend_available
T.is_browser_backend_available = lambda: (True, "")  # gia lap Windows co pywebview
try:
    check("A2 _use_browser False du pywebview 'co' (Windows)", tr._use_browser() is False)
    os.environ["SACHDICH_SYSTEM_BROWSER"] = "1"
    tr.settings["google_browser"] = "default"
    check("A3 _system_browser_possible False (khong Chrome/Edge that)", tr._system_browser_possible() is False)
    check("A4 build_clients rong khi tat", SB.build_clients({"google_browser": "default"}) == [])
    ok, info = tr.open_google_window()
    check("A5 nut 'Mo cua so Google Dich' khi tat -> False + ly do de hieu, khong spawn",
          ok is False and "tắt" in info and not _no_browser.HITS, info[:100])
finally:
    os.environ.pop("SACHDICH_SYSTEM_BROWSER", None)
    tr.settings["google_browser"] = "app_window"
    T.is_browser_backend_available = _orig_avail
w = GB.GoogleBrowserWorker()
try:
    w.start()
    check("A6 GoogleBrowserWorker() that: start bi tu choi", False, "khong raise")
except GB.GoogleBrowserUnavailableError as e:
    check("A6 GoogleBrowserWorker() that: start bi tu choi, khong spawn", w._proc is None and "tắt" in str(e))
import io  # noqa: E402

_out = io.StringIO()
_rc = GB._worker_main(stdin=io.StringIO(""), stdout=_out, argv=[])
check("A7 worker that nhan SACHDICH_NO_BROWSER -> bao loi JSON, ma 1, khong tao WebView2",
      _rc == 1 and '"error"' in _out.getvalue(), f"rc={_rc} {_out.getvalue()[:80]!r}")
ok, lab, msg = SB.open_test({"google_browser": "default"})
check("A8 nut 'Mo thu' khi tat -> ly do ro rang", ok is False and "tắt" in msg, msg[:80])

# ====================================================================== B. gai bay
print("== B. gai bay _no_browser bao loi TO (D1) ==")
_set_disabled(False)
T.reset_browser_backends()
T.is_browser_backend_available = lambda: (True, "")
_hits0 = len(_no_browser.HITS)
tr_b = mk_tr()
tripped = None
try:
    tr_b.translate_raw("The heart pumps blood through the body.", "en", "vi")
except _no_browser.BrowserTripwire as e:
    tripped = e
except Exception as e:  # noqa: BLE001
    tripped = e
finally:
    T.is_browser_backend_available = _orig_avail
    T.disable_browser("test (lai)")
check("B1 co bi vuot -> worker THAT bi gai bay chan (BaseException, khong bi app nuot)",
      isinstance(tripped, _no_browser.BrowserTripwire) and len(_no_browser.HITS) == _hits0 + 1,
      repr(tripped)[:120])
_no_browser.HITS.clear()

# ====================================================================== C. 1 lan cho / dot
print("== C. cho xac minh 1 lan / dot mat Google, N3 bao 1 lan (D1 13 KB > 20 phut) ==")
WAIT = 0.6
T.HUMAN_VERIFICATION_TIMEOUT = WAIT


class SorryBrowser:
    """Trinh duyet gia: Google LUON o trang sorry/CAPTCHA, user khong tich."""

    calls = []
    verif = []

    def __init__(self, on_verification_needed=None):
        self.cb = on_verification_needed

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        SorryBrowser.calls.append((len(text), timeout))
        if self.cb:
            self.cb("https://www.google.com/sorry/index?continue=x")
            SorryBrowser.verif.append(1)
        time.sleep(float(timeout))
        raise GB.GoogleBrowserTimeoutError("het gio cho xac minh (gia)")

    def is_open(self):
        return True

    def show(self):
        return True

    def cancel(self):
        return True

    def close(self):
        return True


_orig_argos_av = T.Translator.__dict__["_argos_available"]  # giu nguyen staticmethod
_orig_argos_tr = T._argos_translate
T.Translator._argos_available = staticmethod(lambda: True)
T._argos_translate = lambda text, src, dst, terms=None: "[OFF] " + text[:20]

long_text = "The patient with heart failure needs careful monitoring of renal function. " * 180
n_chunks = len(T._split_google_chunks(long_text))
check("C0 doan thu ~13 KB cat thanh nhieu chunk Google", n_chunks >= 3 and len(long_text) > 13000,
      f"{len(long_text)} ky tu, {n_chunks} chunk")

# C1: goi _call_provider truc tiep (dung kieu test_audit_fixes) roi translate_raw
SorryBrowser.calls.clear()
tr_c = mk_tr(browser_client_factory=SorryBrowser, settings={"offline_fallback_policy": "offline"})
tr_c.reset_batch_flags()
t0 = time.time()
try:
    tr_c._call_provider("google", long_text, "en", "vi")
    c1_err = None
except Exception as e:  # noqa: BLE001
    c1_err = e
out = tr_c.translate_raw(long_text, "en", "vi")
dt = time.time() - t0
check("C1 _call_provider truc tiep het gio -> loi chan (khong nuot)",
      isinstance(c1_err, T.RateLimitedError) and getattr(c1_err, "browser_path", False), repr(c1_err)[:80])
check("C2 translate_raw ngay sau KHONG cho them (tong 1 lan cho, khong 2 x 600 s)",
      len(SorryBrowser.calls) == 1 and dt < WAIT * 1.9 and out.startswith("[OFF]"),
      f"{len(SorryBrowser.calls)} lan cho, {dt:.2f}s, out={out[:12]!r}")

# C3: chinh sach mac dinh 'ask' - 3 doan nhieu chunk lien tiep trong 1 dot
SorryBrowser.calls.clear()
SorryBrowser.verif.clear()
tr_d = mk_tr(browser_client_factory=SorryBrowser, settings={"offline_fallback_policy": "ask"})
events, statuses = [], []
tr_d.on_online_unavailable = lambda reason, retry_at: (events.append((reason, retry_at)), tr_d.choose_offline_now())
tr_d.on_online_status = lambda info: statuses.append(info)
tr_d.reset_batch_flags()
t0 = time.time()
outs = [tr_d.translate_raw(long_text.replace("patient", f"patient{i}"), "en", "vi") for i in range(3)]
dt = time.time() - t0
check("C3 3 doan x nhieu chunk, Google luon CAPTCHA -> CHI 1 lan cho xac minh",
      len(SorryBrowser.calls) == 1 and len(SorryBrowser.verif) == 1, f"{len(SorryBrowser.calls)} lan cho")
check("C4 tong thoi gian ~ 1 lan timeout (khong N x timeout)", dt < WAIT * 1.9, f"{dt:.2f}s (timeout {WAIT}s)")
check("C5 su kien N3 (on_online_unavailable) dung 1 lan", len(events) == 1, str(events))
check("C6 thong bao 'dang cho' khong chan (on_online_status waiting co chu)",
      any(s.get("state") == "waiting" and s.get("text") for s in statuses), str(statuses[:1])[:120])
check("C7 ca 3 doan duoc dich (offline theo lua chon user), khong doan nao mat",
      all(o.startswith("[OFF]") for o in outs), str([o[:8] for o in outs]))

# C8: user KHONG chon gi (mac dinh = cho Google) -> cho N3 (khong goi lai cua so
# Google truoc gio thu lai), bam "Dich offline ngay" thi chay tiep ngay.
SorryBrowser.calls.clear()
tr_e = mk_tr(browser_client_factory=SorryBrowser, settings={"offline_fallback_policy": "ask"})
ev_e = []
tr_e.on_online_unavailable = lambda reason, retry_at: ev_e.append(retry_at)
tr_e.reset_batch_flags()
res_e = {}
th = threading.Thread(target=lambda: res_e.setdefault("out", tr_e.translate_raw(long_text, "en", "vi")), daemon=True)
th.start()
time.sleep(WAIT + 1.5)
waiting = tr_e.online_policy.waiting
calls_while_waiting = len(SorryBrowser.calls)
retry_in = (ev_e[0] - time.time()) if ev_e else -1
tr_e.choose_offline_now()
th.join(10)
check("C8 mac dinh cho Google: dang cho N3 (khong treo trong cua so), 1 lan cho xac minh",
      waiting and calls_while_waiting == 1 and len(ev_e) == 1, f"waiting={waiting} calls={calls_while_waiting}")
check("C9 lan thu Google ke tiep hen sau >= 9 phut (khong lap 600 s lien tuc)", retry_in > 540, f"{retry_in:.0f}s")
check("C10 bam 'Dich offline ngay' -> doan duoc dich tiep ngay", (res_e.get("out") or "").startswith("[OFF]"),
      str(res_e)[:60])
T.Translator._argos_available = _orig_argos_av
T._argos_translate = _orig_argos_tr

# ====================================================================== D. W5 tab rieng
print("== D. mo lai app dung lai DUNG tab rieng (W5) ==")
from fake_cdp import FakeCdpServer  # noqa: E402


def creates(srv):
    return sum(1 for m, _p in srv.log if m == "Target.createTarget")


def attached(srv):
    return [(p or {}).get("targetId") for m, p in srv.log if m == "Target.attachToTarget"]


for label, url in (
    ("trang loi mang chrome-error://", "chrome-error://chromewebdata/"),
    ("trang chan google.com/sorry", "https://www.google.com/sorry/index?continue=https://translate.google.com/m"),
    ("trang cuc bo bat ky (CI W5)", "http://127.0.0.1:5999/p?i=again"),
):
    prof = tempfile.mkdtemp(prefix="rfb prof (x) ")
    srv = FakeCdpServer(mode="ok", user_data_dir=prof).start()
    d1 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
    c1 = SB.SystemBrowserClient(d1, label="Fake Chrome")
    c1.start()
    tgt1 = d1.target_id
    saved_ok = os.path.isfile(os.path.join(prof, SB.TARGET_FILE)) and d1._saved_target_id() == tgt1
    srv.targets[tgt1]["url"] = url  # tab cua app dang o trang nay
    c1.close()  # thoat app (KHONG dong trinh duyet)
    n_create = creates(srv)
    d2 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
    c2 = SB.SystemBrowserClient(d2, label="Fake Chrome")
    c2.start()
    check(f"D1 [{label}] mo lai app -> CUNG tab, khong tao tab moi",
          saved_ok and d2.reattached and d2.target_id == tgt1 and creates(srv) == n_create
          and len(srv.targets) == 1,
          f"saved={saved_ok} {d2.target_id} vs {tgt1} create+{creates(srv) - n_create} tabs={list(srv.targets)}")
    check(f"D2 [{label}] tab cua user (U1) khong bao gio bi gan", "U1" not in attached(srv))
    c2.close()
    srv.closed.set()

# Khong co ghi chep tab + tab app cu dang o trang la -> KHONG chiem (co the la tab
# user tu mo), mo tab moi; tab cua user khong bi dung.
prof = tempfile.mkdtemp(prefix="rfb nofile ")
srv = FakeCdpServer(mode="ok", user_data_dir=prof).start()
srv.targets["T0"]["url"] = "https://news.example/article"
d3 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
c3 = SB.SystemBrowserClient(d3, label="Fake Chrome")
c3.start()
check("D3 khong co ghi chep + chi co tab la -> mo tab MOI, khong chiem tab la/tab user",
      d3.target_id not in ("T0", "U1") and creates(srv) == 1 and "U1" not in attached(srv)
      and "T0" not in attached(srv), f"{d3.target_id} attached={attached(srv)}")
check("D4 tab moi duoc ghi lai cho lan sau", d3._saved_target_id() == d3.target_id)
c3.close()
# Tab da ghi bi user dong -> dung tab Google Dich con lai, khong tao them
srv.targets.pop(d3.target_id, None)
srv.targets["G1"] = {"targetId": "G1", "type": "page", "url": "https://translate.google.com/m?sl=en"}
n_create = creates(srv)
d4 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
c4 = SB.SystemBrowserClient(d4, label="Fake Chrome")
c4.start()
check("D5 tab da ghi khong con -> dung tab Google Dich dang mo (khong tab thu 2)",
      d4.target_id == "G1" and creates(srv) == n_create, f"{d4.target_id} create+{creates(srv) - n_create}")
c4.close()
srv.closed.set()
# Che do 'shared' (app khac la chu ho so): khong ghi de ghi chep cua chu
prof = tempfile.mkdtemp(prefix="rfb shared ")
srv = FakeCdpServer(mode="ok", user_data_dir=prof).start()
d5 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
d5.shared = True
d5.profile_lock = object()  # gia: khong phai chu
d5.conn = None
d5._save_target_id("XYZ")
check("D6 khong phai chu ho so (shared) -> khong ghi file tab", not os.path.exists(os.path.join(prof, SB.TARGET_FILE)))
srv.closed.set()
_src_ci = open(os.path.join(os.path.dirname(HERE), "scripts", "ci_google_window.py"), encoding="utf-8").read()
check("D7 CI ci_google_window.py co W7b (chi 1 tab trang) + W5 doi CUNG tab",
      "W7b" in _src_ci and "drv2.target_id == tgt1" in _src_ci)

# ====================================================================== E. e2e that, trong tien trinh
print("== E. e2e selftest trong tien trinh: 0 cua so, 0 request (D10) ==")
import fitz  # noqa: E402

from app import e2e_selftest  # noqa: E402
from app import google_batch as GBATCH  # noqa: E402

work = tempfile.mkdtemp(prefix="rfb-e2e-")
pdf = os.path.join(work, "p.pdf")
doc = fitz.open()
pg = doc.new_page(width=420, height=300)
pg.insert_text((30, 80), "The heart pumps blood.", fontsize=22)
pg.insert_text((30, 130), "Patients need rest.", fontsize=22)
doc.save(pdf)
doc.close()
# Trang RIENG cho che do offline: chu khac (bo nho dich luu ban dich cua lan
# stale -> cung chu se trung cache, khong goi mang, kiem E5 vo nghia).
pdf_off = os.path.join(work, "p_off.pdf")
doc = fitz.open()
pg = doc.new_page(width=420, height=300)
pg.insert_text((30, 80), "The kidney filters waste.", fontsize=22)
doc.save(pdf_off)
doc.close()

# Gai bay RIENG cho e2e: moi duong mo trinh duyet that deu bi dem.
TRIP = []


class TripWorker:
    def __init__(self, *a, **kw):
        TRIP.append("GoogleBrowserWorker")
        raise _no_browser.BrowserTripwire("e2e tao worker WebView2")


_orig_worker = T.GoogleBrowserWorker
_orig_bc = SB.build_clients
T.GoogleBrowserWorker = TripWorker
SB.build_clients = lambda *a, **kw: TRIP.append("build_clients") or []
_orig_gt = T._google_translate
GBATCH.GOOGLE_OUTAGE.FIRST_PAUSE = 0.2
GBATCH.GOOGLE_OUTAGE.LONGEST_PAUSE = 0.3
GBATCH.GOOGLE_OUTAGE.PATIENCE = 1.0
_orig_sp = T.Translator._system_browser_possible
results = {}
try:
    for mode in ("stale", "offline"):
        _set_disabled(False)  # mo phong exe moi chay: chua ai tat - e2e PHAI tu tat
        T.reset_browser_backends()
        # Gia lap may user: co pywebview + Chrome that (neu co cua nao mo thi gai bay no)
        T.is_browser_backend_available = lambda: (True, "")
        T.Translator._system_browser_possible = lambda self: (not GB.browser_disabled()) or bool(TRIP.append("sys"))
        if mode == "stale":
            def _g429(text, src, dst):
                raise T.RateLimitedError("429 Too Many Requests (gia)")
            T._google_translate = _g429
            argv = [pdf, os.path.join(work, "stale.json"), "--src", "en", "--dst", "vi", "--dpi", "150",
                    "--stale-cooldown"]
        else:
            T._google_translate = _orig_gt  # duong requests THAT -> phai bi --offline chan
            argv = [pdf_off, os.path.join(work, "offline.json"), "--src", "en", "--dst", "vi", "--dpi", "150",
                    "--offline"]
        t0 = time.time()
        rc = e2e_selftest.run(argv)
        import json  # noqa: E402

        with open(argv[1], encoding="utf-8") as f:
            results[mode] = json.load(f)
        results[mode]["_rc"] = rc
        results[mode]["_wall"] = round(time.time() - t0, 1)
finally:
    T.GoogleBrowserWorker = _orig_worker
    SB.build_clients = _orig_bc
    T._google_translate = _orig_gt
    T.is_browser_backend_available = _orig_avail
    T.Translator._system_browser_possible = _orig_sp
    T.disable_browser("test (lai)")
    GBATCH.GOOGLE_OUTAGE.reset()

st, of = results.get("stale", {}), results.get("offline", {})
check("E1 e2e stale chay xong (ok, rc 0)", st.get("ok") and st.get("_rc") == 0,
      f"{st.get('error')} {st.get('_wall')}s")
check("E2 e2e offline chay xong (ok, rc 0)", of.get("ok") and of.get("_rc") == 0,
      f"{of.get('error')} {of.get('_wall')}s")
check("E3 e2e: KHONG BAO GIO tao worker/trinh duyet that (gai bay 0 lan)", TRIP == [], str(TRIP))
check("E4 e2e: co tat van dung SAU reset_batch_flags (JSON browser_disabled)",
      st.get("browser_disabled") is True and of.get("browser_disabled") is True)
check("E5 e2e --offline: chan socket da bat + moi lan thu mang deu bi chan TRUOC khi gui",
      of.get("mode_offline_guard") is True and int(of.get("network_blocked_attempts") or 0) >= 1,
      f"attempts={of.get('network_blocked_attempts')} hosts={of.get('network_blocked_hosts')}")
check("E6 e2e stale: khong co cho xac minh trinh duyet (khong treo), < 300 s", (st.get("_wall") or 999) < 300,
      f"{st.get('_wall')}s")
check("E7 e2e: chinh sach N3 khong GUI = offline (khong cho vo han)",
      "offline_fallback_policy" in open(e2e_selftest.__file__, encoding="utf-8").read())
# realfix F (realpc D2): e2e phai DONG tm.db + PDF va xoa thu muc work o MOI
# nhanh - ca khi loi giua chung (Windows: handle con mo -> WinError 32).
for _m, _r in (("stale", st), ("offline", of)):
    _c = _r.get("cleanup") or {}
    check(f"E8 e2e {_m}: tm.db + PDF da dong, thu muc work da xoa (D2)",
          _c.get("tm_closed") is True and _c.get("doc_closed") is True
          and _c.get("work_removed") is True and not _c.get("error"), str(_c))
_err_json = os.path.join(work, "err.json")
_rc_err = e2e_selftest.run([os.path.join(work, "khong-co.pdf"), _err_json, "--src", "en", "--offline"])
with open(_err_json, encoding="utf-8") as _f:
    _er = __import__("json").load(_f)
_ce = _er.get("cleanup") or {}
check("E9 e2e LOI (PDF khong ton tai): van dong TM + xoa work, loi ghi ro, rc 1",
      _rc_err == 1 and _er.get("ok") is False and "error" in _er
      and _ce.get("tm_closed") is True and _ce.get("work_removed") is True, str(_ce))
_leak = []
if _isolate is not None:
    _leak = [h for h in _isolate.open_handles(tempfile.gettempdir()) if "sachdich-e2e-" in str(h)]
check("E10 e2e: tien trinh KHONG con handle nao toi thu muc sachdich-e2e-* (D2)",
      _isolate is not None and _leak == [], str(_leak))
print(f"    offline pages: {[(p.get('orig'), p.get('trans'), p.get('translate_error')) for p in of.get('pages') or []]}")
print(f"    offline stats: {of.get('stats')} err={of.get('error')} warn={[p.get('warnings') for p in of.get('pages') or []]}")
print(f"    stale: {st.get('_wall')}s last_provider={st.get('last_provider')} | offline: {of.get('_wall')}s "
      f"blocked={of.get('network_blocked_hosts')}")

# ====================================================================== F. N3: cat ngang lan cho NGAY
print("== F. 'Dịch offline ngay' / 'Tạm dừng' / 'Dừng' cat ngang lan cho xac minh 600 s (realfix B2) ==")
import fitz  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GBATCH  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402

T.HUMAN_VERIFICATION_TIMEOUT = 600.0  # THAT: 600 s nhu ban phat hanh
F_DIR = tempfile.mkdtemp(prefix="rfb-f-")
config.BASE_DIR = F_DIR  # viec cho nang cap (offline_upgrades.json) nam trong thu muc tam
F_PARAS = [
    ["The heart pumps blood through the body.", "Healthy arteries carry oxygen to every organ."],
    ["Doctors measure blood pressure at each visit.", "Regular exercise keeps the heart strong."],
    ["Patients should sleep well every night.", "A balanced diet supports recovery after illness."],
]
F_N = sum(len(p) for p in F_PARAS)
F_SRC = os.path.join(F_DIR, "book.pdf")
_d = fitz.open()
for _pp in F_PARAS:
    _pg = _d.new_page(width=595, height=842)
    _y = 90
    for _p in _pp:
        _pg.insert_textbox(fitz.Rect(72, _y, 520, _y + 60), _p, fontsize=12, fontname="helv")
        _y += 120
_d.save(F_SRC)
_d.close()


class FWorld:
    def __init__(self, ok_n=2, mode="captcha"):
        self.ok_n, self.mode = ok_n, mode
        self.back = False
        self.google_calls = 0
        self.argos_calls = []  # epoch moi lan dich offline
        self.in_wait = threading.Event()
        self.wait_started = None
        self.wait_ended = []
        self.wait_result = []


FW = {"w": FWorld()}


class CaptchaBrowser:
    """Cua so Google gia GIONG worker that: dau moi doan xoa co cancel cu,
    gap CAPTCHA -> bao app (on_verification_needed) roi CHO cancel toi
    ``timeout`` giay (600 s that) -> 'deferred' / 'timeout'."""

    def __init__(self, on_verification_needed=None):
        self.cb = on_verification_needed
        self._cancel = threading.Event()

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        w = FW["w"]
        self._cancel.clear()
        w.google_calls += 1
        if w.back or w.google_calls <= w.ok_n:
            return "Bản dịch: " + text
        if w.mode == "network":
            raise GB.GoogleNetworkError("mat mang (gia)", waited=0.0)
        w.wait_started = time.time()
        if self.cb:
            self.cb("https://www.google.com/sorry/index?continue=x")
        w.in_wait.set()
        got = self._cancel.wait(float(timeout))
        w.wait_ended.append(time.time())
        w.in_wait.clear()
        w.wait_result.append("cancel" if got else "timeout")
        if got:
            raise T.VerificationDeferredError()
        raise GB.GoogleBrowserTimeoutError("het gio cho xac minh (gia)")

    def is_open(self):
        return True

    def show(self):
        return True

    def cancel(self):
        self._cancel.set()

    def close(self):
        return True


def _f_argos(text, src, dst, terms=None):
    FW["w"].argos_calls.append(time.time())
    return "[OFF] " + text


T.Translator._argos_available = staticmethod(lambda: True)
T._argos_translate = _f_argos
F_OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}


def f_tr(policy="ask"):
    tr = mk_tr(browser_client_factory=CaptchaBrowser,
               settings={"offline_fallback_policy": policy, "google_batch": False, "specialty": "general"})
    tr.reset_batch_flags()
    return tr


def f_texts(path):
    d = fitz.open(path)
    out = "\n".join(p.get_text("text") for p in d)
    d.close()
    return out


def run_job(tr, out_path):
    res = {}

    def _job():
        try:
            res["rep"] = PT.translate_pdf_layout(F_SRC, out_path, tr, dict(F_OPTS))
        except BaseException as e:  # noqa: BLE001
            res["err"] = e
        res["end"] = time.time()

    th = threading.Thread(target=_job, daemon=True)
    th.start()
    return th, res


# F1-F7: dang cho xac minh 600 s -> "Dịch offline ngay"
FW["w"] = w1 = FWorld(ok_n=2)
tr_f = f_tr()
OUT_F1 = os.path.join(F_DIR, "book_f1.vi.pdf")
th, res = run_job(tr_f, OUT_F1)
entered = w1.in_wait.wait(60)
time.sleep(1.0)  # cua so dang cho xac minh that su
t_tap = time.time()
tr_f.choose_offline_now()
th.join(60)
end_wait = (w1.wait_ended[0] - t_tap) if w1.wait_ended else 999
first_off = (w1.argos_calls[0] - t_tap) if w1.argos_calls else 999
rep1 = res.get("rep") or {}
check("F1 job vao cho xac minh 600 s (fake = worker that, timeout 600)", entered and w1.wait_started is not None)
check("F2 bam 'Dịch offline ngay' -> lan cho 600 s ket thuc < 2 s (cancel, khong het gio)",
      end_wait < 2.0 and w1.wait_result[:1] == ["cancel"], f"{end_wait:.2f}s {w1.wait_result}")
check("F3 job dich tiep OFFLINE < 2 s sau khi bam", first_off < 2.0, f"{first_off:.2f}s")
check("F4 job xong, khong loi, MOI doan duoc tinh (2 online + 4 offline = 6)",
      not th.is_alive() and "err" not in res and rep1.get("translated_blocks") == F_N
      and rep1.get("offline_blocks") == F_N - 2, f"err={res.get('err')!r} rep={ {k: rep1.get(k) for k in ('translated_blocks', 'offline_blocks', 'status')} }")
_t1 = f_texts(OUT_F1) if os.path.exists(OUT_F1) else ""
check("F5 2 doan online da dich TRUOC do giu nguyen (khong ha cap)", _t1.count("Bản dịch") >= 2 and _t1.count("[OFF]") >= F_N - 2,
      f"online={_t1.count('Bản dịch')} off={_t1.count('[OFF]')}")
_lst = rep1.get("offline_block_list") or []
_pend = OP.PendingUpgrades().list()
check("F6 doan offline duoc DANH DAU de nang cap sau (block/trang/argos + viec ghi dia)",
      len(_lst) == F_N - 2 and all(b.get("provider") == "argos" for b in _lst) and len(_pend) == 1
      and _pend[0]["offline_blocks"] == F_N - 2, f"{len(_lst)} {len(_pend)}")
check("F7 chi 1 lan cho xac minh (cac doan sau khong mo lai cho), KHONG danh dau 'De sau'",
      len(w1.wait_ended) == 1 and not tr_f.verification_deferred, f"waits={len(w1.wait_ended)} deferred={tr_f.verification_deferred}")
# Google dung lai (sau thoi gian chan) -> nang cap len online
w1.back = True
tr_f.browser_block.clear("google")
n_up = OP.upgrade_all(tr_f, OP.PendingUpgrades())
_t1u = f_texts(OUT_F1)
check("F8 Google dung lai -> nang cap dung 4 doan offline, file het [OFF]",
      n_up == F_N - 2 and "[OFF]" not in _t1u and _t1u.count("Bản dịch") >= F_N and not OP.PendingUpgrades().list(),
      f"n_up={n_up}")

# F9-F13: dang cho xac minh -> "Tạm dừng" -> "Tiếp tục dịch"
FW["w"] = w2 = FWorld(ok_n=2)
tr_p = f_tr()
OUT_F2 = os.path.join(F_DIR, "book_f2.vi.pdf")
th, res = run_job(tr_p, OUT_F2)
w2.in_wait.wait(60)
time.sleep(1.0)
t_tap = time.time()
tr_p.pause_online_wait()
time.sleep(2.5)
end_wait = (w2.wait_ended[0] - t_tap) if w2.wait_ended else 999
calls_paused = w2.google_calls
time.sleep(1.5)
check("F9 bam 'Tạm dừng' -> lan cho 600 s ket thuc < 2 s", end_wait < 2.0 and w2.wait_result[:1] == ["cancel"],
      f"{end_wait:.2f}s {w2.wait_result}")
check("F10 dang tam dung: job giu tai cho (luong con song), 0 request Google moi, 0 doan offline",
      th.is_alive() and w2.google_calls == calls_paused == 3 and not w2.argos_calls and not tr_p.verification_deferred,
      f"alive={th.is_alive()} calls={w2.google_calls} argos={len(w2.argos_calls)}")
w2.back = True  # user da tich CAPTCHA trong luc tam dung
tr_p.resume_online_wait()
th.join(60)
rep2 = res.get("rep") or {}
_t2 = f_texts(OUT_F2) if os.path.exists(OUT_F2) else ""
check("F11 'Tiếp tục dịch' -> gui lai DUNG doan dang do, job xong", not th.is_alive() and "err" not in res
      and rep2.get("translated_blocks") == F_N, f"err={res.get('err')!r} {rep2.get('translated_blocks')}")
check("F12 trang thai giu nguyen: 6/6 doan online, 0 offline, khong viec nang cap treo",
      rep2.get("offline_blocks", 0) == 0 and _t2.count("Bản dịch") >= F_N and "[OFF]" not in _t2
      and not OP.PendingUpgrades().list(), f"off={rep2.get('offline_blocks')}")
check("F13 doan dang do duoc gui lai 1 lan (3 + 4 = 7 lan goi Google)", w2.google_calls == 7, str(w2.google_calls))

# F14-F15: dang cho xac minh -> "Dừng"
FW["w"] = w3 = FWorld(ok_n=0)
tr_s = f_tr()
res3 = {}


def _f3():
    try:
        res3["out"] = tr_s.translate_raw("The heart pumps blood through the body.", "en", "vi")
    except BaseException as e:  # noqa: BLE001
        res3["err"] = e
    res3["end"] = time.time()


th = threading.Thread(target=_f3, daemon=True)
th.start()
w3.in_wait.wait(60)
time.sleep(1.0)
t_tap = time.time()
tr_s.stop_online_wait()
th.join(10)
check("F14 bam 'Dừng' khi dang cho xac minh -> ket thuc < 2 s bang OnlineWaitStopped (E-NET-03), 0 offline",
      isinstance(res3.get("err"), OP.OnlineWaitStopped) and res3.get("end", 1e12) - t_tap < 2.0 and not w3.argos_calls,
      f"{res3.get('err')!r} {res3.get('end', 0) - t_tap:.2f}s")
tr_s.reset_batch_flags()
check("F15 dot moi (reset_batch_flags) xoa lenh Dung cu", tr_s.online_policy.abort_reason() is None)

# F16: da bam "Dịch offline ngay" trong phien -> CAPTCHA moi (het chan) khong giu doan 600 s
FW["w"] = w4 = FWorld(ok_n=0)
tr_o = f_tr()
tr_o.choose_offline_now()
t0 = time.time()
out4 = tr_o.translate_raw("Doctors measure blood pressure at each visit.", "en", "vi")
dt4 = time.time() - t0
check("F16 da chon offline trong phien: CAPTCHA moi -> huy cho ngay (< 2 s), dich offline",
      dt4 < 2.0 and out4.startswith("[OFF]") and w4.wait_result == ["cancel"], f"{dt4:.2f}s {out4[:10]!r} {w4.wait_result}")

# F17: dang cho MAT MANG (OutageBackoff, toi 60 s/lan) -> "Dịch offline ngay"
GBATCH.GOOGLE_OUTAGE.reset()
FW["w"] = w5 = FWorld(ok_n=0, mode="network")
tr_n = f_tr()
res5 = {}


def _f5():
    try:
        res5["out"] = tr_n.translate_raw("Regular exercise keeps the heart strong.", "en", "vi")
    except BaseException as e:  # noqa: BLE001
        res5["err"] = e
    res5["end"] = time.time()


th = threading.Thread(target=_f5, daemon=True)
th.start()
time.sleep(7.0)  # lan mat mang 1 (cho 5 s) + lan 2 -> dang cho 10 s
in_outage = GBATCH.GOOGLE_OUTAGE.in_outage
t_tap = time.time()
tr_n.choose_offline_now()
th.join(10)
check("F17 dang cho mat mang -> 'Dịch offline ngay' ap dung < 2 s, doan dich offline",
      in_outage and (res5.get("out") or "").startswith("[OFF]") and res5.get("end", 1e12) - t_tap < 2.0,
      f"outage={in_outage} {res5.get('out', res5.get('err'))!r:.40} {res5.get('end', 0) - t_tap:.2f}s")
GBATCH.GOOGLE_OUTAGE.reset()

# F18: dang cho N3 "Chờ Google" (Google chan 600 s, gio THAT) -> bam offline -> < 2 s
FW["w"] = w6 = FWorld(ok_n=0)
T.HUMAN_VERIFICATION_TIMEOUT = 0.3  # het gio nhanh -> Google bi chan 600 s -> cho N3
tr_w = f_tr()
res6 = {}


def _f6():
    try:
        res6["out"] = tr_w.translate_raw("Patients should sleep well every night.", "en", "vi")
    except BaseException as e:  # noqa: BLE001
        res6["err"] = e
    res6["end"] = time.time()


th = threading.Thread(target=_f6, daemon=True)
th.start()
for _ in range(100):
    if tr_w.online_policy.waiting:
        break
    time.sleep(0.1)
time.sleep(1.0)
waiting6 = tr_w.online_policy.waiting
t_tap = time.time()
tr_w.choose_offline_now()
th.join(10)
check("F18 dang cho Google (N3, chan 600 s) -> 'Dịch offline ngay' < 2 s (Event, khong ngu 1 s/nhip)",
      waiting6 and (res6.get("out") or "").startswith("[OFF]") and res6.get("end", 1e12) - t_tap < 2.0,
      f"waiting={waiting6} {res6.get('end', 0) - t_tap:.2f}s")
T.HUMAN_VERIFICATION_TIMEOUT = 600.0
T.Translator._argos_available = _orig_argos_av
T._argos_translate = _orig_argos_tr

# ====================================================================== G. ci_e2e_real: --offline + proxy chet
print("== G. scripts/ci_e2e_real.py che do offline truyen --offline (realfix B2) ==")
import importlib.util  # noqa: E402
import json as _json  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "ci_e2e_real", os.path.join(os.path.dirname(HERE), "scripts", "ci_e2e_real.py"))
CIE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CIE)
_seen = []


class _FakeProc:
    pid = os.getpid()

    def __init__(self, cmd, env=None, **kw):
        _seen.append((list(cmd), dict(env or {})))
        with open(cmd[3], "w", encoding="utf-8") as f:
            _json.dump({"ok": True, "browser_disabled": True, "mode_offline_guard": "--offline" in cmd}, f)

    def wait(self, timeout=None):
        return 0


_orig_popen = CIE.subprocess.Popen
CIE.subprocess.Popen = _FakeProc
try:
    _out = os.path.join(F_DIR, "ci.json")
    d_off, _ = CIE.run_mode("SachDichPro.exe", "x.pdf", _out, "offline", "en")
    d_norm, _ = CIE.run_mode("SachDichPro.exe", "x.pdf", _out, "normal", "en")
finally:
    CIE.subprocess.Popen = _orig_popen
(c_off, e_off), (c_norm, _e) = _seen[0], _seen[1]
check("G1 offline: lenh exe co --offline (chan socket trong exe) + VAN giu proxy chet",
      "--offline" in c_off and e_off.get("HTTPS_PROXY") == "http://127.0.0.1:9" and e_off.get("HTTP_PROXY") == "http://127.0.0.1:9",
      " ".join(c_off[1:]))
check("G2 normal: khong --offline", "--offline" not in c_norm)
_base = {"ok": True, "browser_disabled": True, "report": {"coverage_pct": 100, "untranslated_paragraphs": 0}}
check("G3 judge offline: exe cu bo qua --offline (mode_offline_guard False) -> BAO LOI",
      any("mode_offline_guard" in x for x in CIE.judge(dict(_base, mode_offline_guard=False), "offline", None)))
check("G4 judge: exe mo duong trinh duyet (browser_disabled False) -> BAO LOI",
      any("browser_disabled" in x for x in CIE.judge(dict(_base, browser_disabled=False), "normal", None)))
check("G5 judge offline: du bang chung -> khong loi them",
      CIE.judge(dict(_base, mode_offline_guard=True), "offline", None) == [],
      str(CIE.judge(dict(_base, mode_offline_guard=True), "offline", None)))

print()
print(f"tripwire hits: {_no_browser.HITS}")
print(f"PASSED {len(PASSED)}/{len(PASSED) + len(FAILED)}")
if FAILED:
    print("FAILED:", FAILED)
    sys.exit(1)
