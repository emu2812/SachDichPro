"""1.6.8.3 LANE A - mat mang + du phong offline (user 2026-12-11 11:13 / 11:18 / 11:20 / 11:21).

  M  engine_plan.migrate: MOI gia tri cu -> offline_fallback_on_no_network False; khoa cu ve gia tri thuan.
  C  is_no_network: chi DNS / khong ket noi = mat mang; 429 / CAPTCHA / het gio doc -> khong.
  S  NET (dong ho gia): tat du phong -> lich 5-10-20-40-60, 'net_paused' 1 lan, KHONG BAO GIO 'backup';
     bat du phong -> 'backup' chi sau >= NO_NET_FALLBACK_AFTER_S; co mang -> 'network_back'.
  X  TIEN TRINH RIENG (sys.modules sach), tat du phong, mat mang mo phong: trang scan + chu trong hinh + dich doan ->
     cho + 'net_paused', dung duoc; 0 tien trinh tesseract; KHONG module offline_mt / argostranslate / ctranslate2 /
     llama_cpp / rapidocr nao duoc nap.
  Y  TIEN TRINH RIENG, bat du phong: dich doan -> sau cua so 120 s (dong ho gia) phat 'offline_backup'; offline_mt CHUA
     nap truoc su kien do; trang scan -> 1 luot Tesseract, moi chu TO VANG, ocr_by offline_backup (can tesseract tren PATH).
Chay: python tests/test_v1683_laneA_net.py -> "PASSED n/m"
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

sys.path.insert(0, ROOT)
from app import engine_plan as EP  # noqa: E402

RES = []


def check(name, cond, info=""):
    RES.append((name, bool(cond)))
    print(("OK   " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


def test_migrate():
    olds = [
        {"translate_mode": "online_only", "online_only": True, "ocr_reader": "lens_only", "ocr_lens": True},
        {"translate_mode": "online_ask_offline", "online_only": False, "offline_only": False},
        {"translate_mode": "offline_only", "offline_only": True, "online_only": False},
        {"ocr_reader": "machine", "ocr_lens": False},
        {"ocr_reader": "auto", "ocr_lens": True, "offline_fallback_policy": "offline"},
        {"offline_fallback_on_no_network": True},  # chua migrate (khong co schema) -> van False
    ]
    bad = []
    for o in olds:
        m = EP.migrate(o)
        if not (m[EP.BACKUP_KEY] is False and m["ocr_reader"] == "lens_only" and m["ocr_lens"] is True
                and m["online_only"] is True and m["offline_only"] is False and m["translate_mode"] == "online_only"):
            bad.append((o, m))
    check("M moi gia tri cu -> backup False + khoa thuan", not bad, bad)
    m = EP.migrate(dict(EP.migrate({}), **{EP.BACKUP_KEY: True}))
    check("M da migrate + user bat trong Nang cao -> giu True", m[EP.BACKUP_KEY] is True, m)
    check("M mac dinh plan(): backup False", EP.plan(EP.migrate({}))["backup"] is False)


def test_classify():
    class ConnectionError_(Exception):
        pass

    e1 = ConnectionError_("HTTPSConnectionPool(host='translate.googleapis.com', port=443): Max retries exceeded "
                          "(Caused by NameResolutionError(\"Failed to resolve ([Errno 11001] getaddrinfo failed)\"))")
    e2 = Exception("Google bị giới hạn tốc độ (HTTP 429)")
    e3 = TimeoutError("Read timed out. (read timeout=20)")
    e4 = Exception("Failed to establish a new connection: [WinError 10051] network is unreachable")
    check("C DNS loi = mat mang", EP.is_no_network(e1))
    check("C 429 khong phai mat mang", not EP.is_no_network(e2))
    check("C het gio doc khong phai mat mang", not EP.is_no_network(e3))
    check("C WinError 10051 = mat mang", EP.is_no_network(e4))


def test_state():
    clock = [1000.0]
    ev = []
    EP.STAGE_HOOK[0] = lambda st, d: ev.append((st, d))
    N = EP.NET
    N.now = lambda: clock[0]
    N.reset()
    off = {EP.BACKUP_KEY: False}
    gaps, verdicts = [], []
    for _ in range(8):
        v, g = N.fail(off)
        verdicts.append(v)
        gaps.append(g)
        clock[0] += 60.0
    check("S tat du phong: lich 5-10-20-40-60-60", gaps[:6] == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0], gaps)
    check("S tat du phong: 7 phut mat mang van KHONG backup", all(v == "retry" for v in verdicts), verdicts)
    check("S tat du phong: 'net_paused' dung 1 lan", [s for s, _ in ev].count("net_paused") == 1, [s for s, _ in ev])
    nr = [d for s, d in ev if s == "net_retry"]
    check("S net_retry co elapsed_s + next_retry_s", nr and "elapsed_s" in nr[0] and nr[0]["next_retry_s"] == 5.0, nr[:1])
    ev.clear()
    check("S co mang lai -> network_back", N.ok() and [s for s, _ in ev] == ["network_back"], ev)
    ev.clear()
    on = {EP.BACKUP_KEY: True}
    clock[0] = 5000.0
    v1 = N.fail(on)
    clock[0] += 60.0
    v2 = N.fail(on)
    clock[0] += EP.NO_NET_FALLBACK_AFTER_S - 60.0 - 1.0
    v3 = N.fail(on)
    clock[0] += 2.0
    v4 = N.fail(on)
    v5 = N.fail(on)
    check("S bat du phong: truoc 120 s chi thu lai", [v1[0], v2[0], v3[0]] == ["retry"] * 3, (v1, v2, v3))
    check("S bat du phong: >= 120 s -> backup + 'offline_backup'", v4[0] == "backup"
          and "offline_backup" in [s for s, _ in ev], (v4, ev))
    check("S dang du phong: lan loi sau -> backup ngay (khong cho lai)", v5[0] == "backup", v5)
    check("S gap khong vuot cua so 120 s", v3[1] <= 1.0 + 1e-6, v3)
    ev.clear()
    N.fail(on)
    N.other_fail()  # Google TRA LOI (vd 429) -> co mang -> thoat du phong
    check("S dang du phong + loi khac (dich vu tra loi) -> network_back", [s for s, _ in ev][-1:] == ["network_back"]
          and not N.in_backup(), ev)
    EP.STAGE_HOOK[0] = None
    N.reset()


_CHILD_PRE = r'''
import os, sys, json
sys.path.insert(0, {tests!r}); sys.path.insert(0, {root!r})
import _isolate
os.environ.pop("SACHDICH_TEST_NO_LENS", None)
import subprocess
TESS = []
_P = subprocess.Popen
class _Trip(_P):
    def __init__(self, *a, **k):
        cmd = a[0] if a else k.get("args")
        if "tesseract" in str(cmd).lower():
            TESS.append(str(cmd)[:80])
            if not {allow_tess!r}:
                raise RuntimeError("tripwire tesseract")
        super().__init__(*a, **k)
subprocess.Popen = _Trip
from PIL import Image, ImageDraw, ImageFont
from app import engine_plan as EP, translator as T, ocr_lens as L, ocr_engine as OE, picture_text as PX
from app import pdf_translate, office  # duong xuat that cung duoc nap
L.MIN_GAP_S = 0.0
EV = []
OUT = {{}}
def page_img():
    im = Image.new("RGB", (1200, 500), "white"); d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("arial.ttf", 40)
    except Exception:
        f = ImageFont.load_default()
    d.text((60, 80), "The heart pumps blood", fill="black", font=f)
    d.text((60, 220), "through the whole body", fill="black", font=f)
    return im
def fetch_fail(img, lang, timeout=None):
    raise L.LensUnavailable("network", "LensConnectionError: Cannot connect to host lens.google.com")
L.fetch = fetch_fail
class NetErr(Exception):
    pass
def google_fail(provider, text, src, dst):
    if provider == "argos":
        raise RuntimeError("argos must not be called via provider chain")
    raise NetErr("HTTPSConnectionPool(host='translate.googleapis.com', port=443): Max retries exceeded "
                 "(Caused by NameResolutionError: Failed to resolve ([Errno 11001] getaddrinfo failed))")
'''

_CHILD_OFF = r'''
S = EP.migrate({{"translate_mode": "offline_only", "offline_only": True, "online_only": False, "ocr_reader": "machine"}})
OUT["backup"] = S[EP.BACKUP_KEY]
EP.STAGE_HOOK[0] = lambda st, d: EV.append(st)
L.set_wait_hooks(should_stop=lambda: "net_paused" in EV, on_wait=lambda i: None, on_ok=lambda i: None)
try:
    OE.ocr_page(page_img(), "en", dict(S), None); OUT["scan"] = "no_stop"
except L.LensWaitStopped:
    OUT["scan"] = "stopped"
except Exception as e:
    OUT["scan"] = type(e).__name__ + ": " + str(e)[:200]
OUT["scan_ev"] = list(EV); EV.clear(); EP.NET.reset()
try:
    PX.ocr_lines_checked(page_img(), "en", dict(S)); OUT["pic"] = "no_stop"
except L.LensWaitStopped:
    OUT["pic"] = "stopped"
except Exception as e:
    OUT["pic"] = type(e).__name__ + ": " + str(e)[:200]
OUT["pic_ev"] = list(EV); EV.clear(); EP.NET.reset()
tr = T.Translator(settings=dict(S))
tr._call_provider = google_fail
tr.should_stop = lambda: "net_paused" in EV
try:
    tr.translate_raw("The heart pumps blood through the whole body.", "en", "vi"); OUT["mt"] = "no_stop"
except Exception as e:
    OUT["mt"] = type(e).__name__
OUT["mt_ev"] = list(EV)
OUT["mods"] = sorted(m for m in EP.OFFLINE_MODULES if m in sys.modules)
OUT["tess"] = TESS
print("JSON" + json.dumps(OUT))
'''

_CHILD_ON = r'''
S = EP.migrate({{}})
S[EP.BACKUP_KEY] = True
CLOCK = [0.0]
EP.NET.now = lambda: CLOCK[0]
EP.NET_RETRY_GAPS_S = (1.0,)
SEEN = {{}}
def hook(st, d):
    EV.append(st)
    if st == "net_retry":
        CLOCK[0] += EP.NO_NET_FALLBACK_AFTER_S + 10.0   # dong ho gia: lan thu sau da qua cua so 120 s
    if st == "offline_backup":
        SEEN.setdefault("offline_mt_before_backup", "app.offline_mt" in sys.modules)
EP.STAGE_HOOK[0] = hook
tr = T.Translator(settings=dict(S))
tr._call_provider = google_fail
tr.should_stop = lambda: False
try:
    out = tr.translate_raw("The heart pumps blood through the whole body.", "en", "vi"); OUT["mt"] = "ok:" + str(out)[:60]
except Exception as e:
    OUT["mt"] = type(e).__name__ + ": " + str(e)[:160]
OUT["mt_ev"] = list(EV); OUT.update(SEEN)
EV.clear(); EP.NET.reset(); CLOCK[0] = 0.0
L.set_wait_hooks(should_stop=lambda: len(EV) > 6, on_wait=lambda i: None, on_ok=lambda i: None)
try:
    r = OE.ocr_page(page_img(), "en", dict(S), None)
    ws = [w for b in r.get("blocks") or [] for w in b.get("words") or []]
    OUT["scan"] = {{"ocr_by": r.get("ocr_by"), "words": len(ws), "pending": r.get("lens_pending"),
                   "unflagged": sum(1 for w in ws if any(c.isalnum() for c in str(w.get("text") or ""))
                                    and not w.get("flag_lens"))}}
except Exception as e:
    OUT["scan"] = type(e).__name__ + ": " + str(e)[:200]
OUT["scan_ev"] = list(EV)
OUT["tess"] = len(TESS)
print("JSON" + json.dumps(OUT))
'''


def run_child(body, allow_tess):
    code = _CHILD_PRE.format(tests=HERE, root=ROOT, allow_tess=allow_tess) + body.format()
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900, env=env, cwd=ROOT)
    line = [ln for ln in (p.stdout or "").splitlines() if ln.startswith("JSON")]
    if not line:
        print("--- child stdout ---\n" + (p.stdout or "")[-3000:] + "\n--- child stderr ---\n" + (p.stderr or "")[-3000:])
        return None
    return json.loads(line[-1][4:])


def test_child_off():
    o = run_child(_CHILD_OFF, False)
    check("X tien trinh con chay xong", o is not None)
    if o is None:
        return
    print("  X:", o)
    check("X migrate tu Chi offline -> backup False", o["backup"] is False, o["backup"])
    check("X trang scan mat mang -> cho + net_paused, dung duoc", o["scan"] == "stopped" and "net_paused" in o["scan_ev"],
          (o["scan"], o["scan_ev"]))
    check("X chu trong hinh mat mang -> cho + net_paused", o["pic"] == "stopped" and "net_paused" in o["pic_ev"],
          (o["pic"], o["pic_ev"]))
    check("X dich doan mat mang -> cho + net_paused, dung = OnlineWaitStopped",
          o["mt"] == "OnlineWaitStopped" and "net_paused" in o["mt_ev"] and "offline_backup" not in o["mt_ev"],
          (o["mt"], o["mt_ev"]))
    check("X 0 module offline duoc nap (offline_mt/argos/ctranslate2/llama/rapidocr)", o["mods"] == [], o["mods"])
    check("X 0 tien trinh tesseract", o["tess"] == [], o["tess"])


def test_child_on():
    o = run_child(_CHILD_ON, True)
    check("Y tien trinh con chay xong", o is not None)
    if o is None:
        return
    print("  Y:", o)
    check("Y dich doan: net_retry roi offline_backup (sau cua so 120 s)",
          "net_retry" in o["mt_ev"] and "offline_backup" in o["mt_ev"]
          and o["mt_ev"].index("net_retry") < o["mt_ev"].index("offline_backup"), o["mt_ev"])
    check("Y offline_mt CHUA nap truoc su kien offline_backup", o.get("offline_mt_before_backup") is False, o)
    check("Y dich doan du phong: ra ban offline HOAC giu goc co bao 'du phong' (khong treo, khong goi argos qua chuoi)",
          str(o["mt"]).startswith("ok:") or "dự phòng" in str(o["mt"]), o["mt"])
    sc = o["scan"]
    check("Y trang scan du phong: ocr_by offline_backup, lens_pending network",
          isinstance(sc, dict) and sc["ocr_by"] == "offline_backup" and sc["pending"] == "network", sc)
    check("Y trang scan du phong: co chu va MOI chu deu vang", isinstance(sc, dict) and sc["words"] > 0
          and sc["unflagged"] == 0, sc)
    check("Y du phong scan: Tesseract chay (1 luot)", o["tess"] >= 1, o["tess"])


if __name__ == "__main__":
    sel = sys.argv[1:]
    for name, fn in [("M", test_migrate), ("C", test_classify), ("S", test_state), ("X", test_child_off),
                     ("Y", test_child_on)]:
        if sel and name not in sel:
            continue
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{name} chay khong loi", False, f"{type(e).__name__}: {e}")
    ok = sum(1 for _, c in RES if c)
    print(f"PASSED {ok}/{len(RES)}")
    sys.exit(0 if ok == len(RES) else 1)
