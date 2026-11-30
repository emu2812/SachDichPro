"""N3 (yeu cau user 2026-11-24 22:00; N4 22:03 -> online chi con Google):
online mat giua chung -> KHONG am tham dich offline.

  (a) mac dinh "ask": phat yeu cau quyet dinh 1 lan, 0 lan goi offline, viec
      dich dung o ranh gioi doan (doan da dich giu nguyen), Google dung lai ->
      tu dich tiep, moi doan la ban online.
  (b) user chon "Dịch offline ngay": N doan offline duoc danh dau (block,
      trang, provider=argos) -> Google dung lai -> nang cap N doan, PDF xuat
      lai nguyen tu, 0 doan bi mat, vi tri khoi giu nguyen, thong bao 1 lan.
  (c) chinh sach da nho "offline": khong hoi, van danh dau + nang cap.
  (d) tat app giua luc offline va luc nang cap -> lan mo sau tu nang cap.
  + "Nho lua chon nay" ghi Cai dat; bam Dung khi dang cho -> dung sach;
    Google tra loi (du y nguyen) -> khong coi la mat online.

Chay: python tests/test_n3_online_policy.py  (khong can mang). In "PASSED n/m".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import json
import os
import sys
import tempfile

TMPHOME = tempfile.mkdtemp(prefix="sachdich-n3-home_")
os.environ["HOME"] = TMPHOME
os.environ["USERPROFILE"] = TMPHOME
os.environ["APPDATA"] = TMPHOME
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import (
    config,  # noqa: E402
    warn_i18n,  # noqa: E402
)
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402
from app.error_codes import AllProvidersBlocked  # noqa: E402

config.BASE_DIR = TMPHOME  # pending upgrades / cooldown nam trong thu muc tam

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


PARAS = [
    ["The heart pumps blood through the body.", "Healthy arteries carry oxygen to every organ."],
    ["Doctors measure blood pressure at each visit.", "Regular exercise keeps the heart strong."],
    ["Patients should sleep well every night.", "A balanced diet supports recovery after illness."],
]


def make_pdf(path):
    doc = fitz.open()
    for page_paras in PARAS:
        page = doc.new_page(width=595, height=842)
        y = 90
        for p in page_paras:
            page.insert_textbox(fitz.Rect(72, y, 520, y + 60), p, fontsize=12, fontname="helv")
            y += 120
    doc.save(path)
    doc.close()


N_BLOCKS = sum(len(p) for p in PARAS)


class World:
    """Google gia lap: dung / bi chan (429) theo kich ban; offline dem so lan."""

    def __init__(self, down_from_call=3):
        self.google_calls = 0
        self.argos_calls = 0
        self.down_from = down_from_call
        self.back = False

    def google(self, text, src, dst):
        self.google_calls += 1
        if self.google_calls >= self.down_from and not self.back:
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        return "Bản dịch: " + text

    def argos(self, text, src, dst, terms=None):
        self.argos_calls += 1
        return "[OFF] " + text


class Clock:
    def __init__(self):
        self.t = 1_000_000.0
        self.hooks = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        for h in list(self.hooks):
            h(self.t)


def mk_translator(tm_path, **settings):
    s = {
        "translate_provider": "google",
        "translate_delay": 0,
        "google_batch": False,
        "medical_glossary": False,
        "specialty": "general",
        "libretranslate_url": "",
    }
    s.update(settings)
    # ONL (user 2026-11-26 14:12): bo test N3 kiem che do (2) "Online, Google loi thi
    # hoi dich offline" TUONG MINH (mac dinh moi la "Chỉ dịch online"); test truyen
    # offline_only=True thi giu (3) nhu cu.
    if "translate_mode" not in settings:
        config.apply_translate_mode(s, "offline_only" if s.get("offline_only") else "online_ask_offline")
    tr = T.Translator(settings=s, tm=T.TranslationMemory(tm_path))
    clock = Clock()
    tr.online_policy.sleep = clock.sleep
    tr.online_policy.now = clock.now
    return tr, clock


def patches(world):
    return [
        patch.object(T, "_google_translate", side_effect=world.google),
        patch.object(T, "_argos_translate", side_effect=world.argos),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T.Translator, "_use_browser", lambda self: False),
        patch.object(T.time, "sleep", lambda s: None),
    ]


class run_with:
    def __init__(self, world):
        self.ps = patches(world)

    def __enter__(self):
        for p in self.ps:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self.ps:
            p.stop()


OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}


def page_texts(path):
    d = fitz.open(path)
    out = [p.get_text("text") for p in d]
    d.close()
    return out


def block_boxes(path):
    d = fitz.open(path)
    out = []
    for p in d:
        out.append([tuple(round(v) for v in b[:2]) for b in p.get_text("blocks") if b[4].strip()])
    d.close()
    return out


def all_online(texts):
    joined = "\n".join(texts)
    return "[OFF]" not in joined and joined.count("Bản dịch") >= N_BLOCKS


WORK = tempfile.mkdtemp(prefix="n3_")
SRC = os.path.join(WORK, "book.pdf")
make_pdf(SRC)
check("PDF that 3 trang", len(page_texts(SRC)) == 3)

# ====================================================================== (a)
print("== (a) mac dinh: hoi + CHO Google, 0 lan offline, tu dich tiep")
store = OP.PendingUpgrades()
w = World(down_from_call=3)
tr, clock = mk_translator(os.path.join(WORK, "tm_a.db"))
asked, statuses, done_at_ask = [], [], []


def _on_unavail(reason, retry_at):
    asked.append((reason, retry_at))
    done_at_ask.append(tr.stats.get("translated", 0))


tr.on_online_unavailable = _on_unavail
tr.on_online_status = lambda info: statuses.append(dict(info))
t_back = clock.t + 900  # Google dung lai sau ~15 phut (gio gia lap)
clock.hooks.append(lambda t: setattr(w, "back", True) if t >= t_back else None)
OUT_A = os.path.join(WORK, "book_a.vi.pdf")
with run_with(w):
    rep_a = PT.translate_pdf_layout(SRC, OUT_A, tr, dict(OPTS))
check("a1 phat yeu cau quyet dinh DUNG 1 lan (ly do bi chan + gio thu lai)",
      len(asked) == 1 and asked[0][0] == "blocked" and asked[0][1] > 1_000_000, str(asked))
check("a2 0 lan goi dich offline khi chua chon (mac dinh)", w.argos_calls == 0, str(w.argos_calls))
check("a3 dung o ranh gioi doan: 2 doan da dich xong truoc khi cho", done_at_ask == [2], str(done_at_ask))
st = [s["state"] for s in statuses]
check("a4 trang thai: dang cho (co ly do + gio thu lai) -> tu dich tiep",
      "waiting" in st and st[-1] == "resumed" and all(s.get("retry_at") for s in statuses if s["state"] == "waiting"), str(st))
_txt = next((s.get("text") for s in statuses if s["state"] == "waiting"), "")
check("a5 thong bao cho co gio thu lai + 'Chờ Google'", "Google" in _txt and ":" in _txt, _txt)
check("a6 thong bao cho hien duoc en/fr", warn_i18n.render(_txt, "en") != _txt and warn_i18n.render(_txt, "fr") != _txt,
      warn_i18n.render(_txt, "en"))
check("a7 cho dung lich (>= 600 s vi 429, gio gia lap)", clock.t - 1_000_000 >= 600, f"{clock.t - 1_000_000:.0f}s")
texts_a = page_texts(OUT_A)
check("a8 xuat xong: MOI doan la ban online, 0 doan offline", all_online(texts_a) and rep_a.get("offline_blocks", 0) == 0,
      repr(texts_a[2][:80]))
check("a9 0 doan bi mat", rep_a["translated_blocks"] >= N_BLOCKS, str(rep_a["translated_blocks"]))
check("a10 khong co viec nang cap treo", not store.list())

# ====================================================================== (b)
print("== (b) user chon 'Dịch offline ngay' -> danh dau -> Google dung lai -> nang cap")
w = World(down_from_call=3)
tm_b = os.path.join(WORK, "tm_b.db")
tr, clock = mk_translator(tm_b)
asked = []
tr.on_online_unavailable = lambda r, t: (asked.append(r), tr.choose_offline_now())
OUT_B = os.path.join(WORK, "book_b.vi.pdf")
with run_with(w):
    rep_b = PT.translate_pdf_layout(SRC, OUT_B, tr, dict(OPTS))
n_off = rep_b.get("offline_blocks", 0)
lst = rep_b.get("offline_block_list") or []
check("b1 hoi 1 lan roi dich offline phan con lai", len(asked) == 1 and w.argos_calls == N_BLOCKS - 2,
      f"asked={asked} argos={w.argos_calls}")
check("b2 N doan offline duoc danh dau (block, trang, provider=argos)",
      n_off == N_BLOCKS - 2 and len(lst) == n_off and all(b.get("provider") == "argos" and b.get("page") and b.get("block") for b in lst),
      json.dumps(lst[:2], ensure_ascii=False))
check("b3 bao cao ghi doan offline", any(PT.OFFLINE_MARK in x for x in rep_b["warnings"]))
pend = store.list()
check("b4 viec duoc ghi de nang cap (song qua lan mo app)", len(pend) == 1 and pend[0]["offline_blocks"] == n_off, str(pend)[:120])
boxes_before = block_boxes(OUT_B)
texts_b = page_texts(OUT_B)
check("b5 truoc nang cap: file co ban offline", "[OFF]" in "\n".join(texts_b))
# Google dung lai
w.back = True
notices = []
tr.on_offline_upgraded = lambda n, msg: notices.append((n, msg))
g_before = w.google_calls
with run_with(w):
    n_up = OP.upgrade_all(tr, store)
texts_up = page_texts(OUT_B)
check("b6 nang cap dung N doan", n_up == n_off, f"{n_up} vs {n_off}")
check("b7 PDF xuat lai: moi doan online, khong con [OFF]", all_online(texts_up), repr(texts_up[2][:80]))
check("b8 chi gui Google: 1 lan thu + doan offline (doan online lay tu bo nho dich)", w.google_calls - g_before == n_off + 1,
      str(w.google_calls - g_before))
check("b9 vi tri cac khoi giu nguyen (bo cuc S khong doi)",
      [len(p) for p in block_boxes(OUT_B)] == [len(p) for p in boxes_before]
      and all(abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) <= 2
              for pa, pb in zip(block_boxes(OUT_B), boxes_before) for a, b in zip(pa, pb)),
      f"{block_boxes(OUT_B)[0]} vs {boxes_before[0]}")
check("b10 0 file tam con sot", not [f for f in os.listdir(WORK) if "nang-cap-online" in f or f.endswith(".tmp")],
      str(os.listdir(WORK)))
check("b11 thong bao 'Đã nâng cấp N đoạn' DUNG 1 lan",
      len(notices) == 1 and notices[0][0] == n_off and f"{n_off} đoạn" in notices[0][1], str(notices))
_nm = notices[0][1] if notices else ""
check("b12 thong bao nang cap hien duoc en/fr",
      "upgraded" in warn_i18n.render(_nm, "en").lower() and warn_i18n.render(_nm, "fr") != _nm, warn_i18n.render(_nm, "en"))
check("b13 het viec cho nang cap; goi lai -> 0, khong thong bao lan 2",
      not store.list() and OP.upgrade_all(tr, store) == 0 and len(notices) == 1)
# Ban online trong TM thang ban offline: dich lai cung doan -> ban online, khong offline
with run_with(w):
    w.back = False
    w.down_from = 0  # Google lai bi chan
    o = tr.translate_paragraph(PARAS[2][1], "en", "vi", None, "general")
check("b14 khong bao gio ha cap: TM online thang offline", o.startswith("Bản dịch") and not tr.last_was_offline, o)

# ====================================================================== (c)
print("== (c) chinh sach da nho 'offline': khong hoi, van danh dau + nang cap")
w = World(down_from_call=3)
tr, clock = mk_translator(os.path.join(WORK, "tm_c.db"), offline_fallback_policy="offline")
asked = []
tr.on_online_unavailable = lambda r, t: asked.append(r)
OUT_C = os.path.join(WORK, "book_c.vi.pdf")
with run_with(w):
    rep_c = PT.translate_pdf_layout(SRC, OUT_C, tr, dict(OPTS))
check("c1 khong hoi (da nho 'offline')", asked == [], str(asked))
check("c2 van danh dau doan offline", rep_c.get("offline_blocks") == N_BLOCKS - 2 and len(store.list()) == 1,
      str(rep_c.get("offline_blocks")))
w.back = True
with run_with(w):
    n_c = OP.upgrade_all(tr, store)
check("c3 Google dung lai -> nang cap het", n_c == N_BLOCKS - 2 and all_online(page_texts(OUT_C)) and not store.list(), str(n_c))

# ====================================================================== (d)
print("== (d) tat app giua offline va nang cap -> lan mo sau tu nang cap")
w = World(down_from_call=3)
tm_d = os.path.join(WORK, "tm_d.db")
tr, clock = mk_translator(tm_d, offline_fallback_policy="offline")
OUT_D = os.path.join(WORK, "book_d.vi.pdf")
with run_with(w):
    rep_d = PT.translate_pdf_layout(SRC, OUT_D, tr, dict(OPTS))
del tr  # "tat app"
_disk = json.load(open(os.path.join(config.BASE_DIR, OP.PENDING_FILE), encoding="utf-8"))
check("d1 viec cho nang cap nam tren dia", len(_disk) == 1 and list(_disk.values())[0]["dst"] == os.path.abspath(OUT_D))
w.back = True
tr2, _c2 = mk_translator(tm_d)  # lan mo app sau: Translator + bo nho dich cu
check("d2 lan mo sau: pending_offline_upgrades thay viec", len(tr2.pending_offline_upgrades()) == 1)
done = []
with run_with(w):
    r = tr2.upgrade_offline_blocks(on_done=lambda n: done.append(n))
    th = tr2._upgrade_thread
    if th is not None:
        th.join(60)
check("d3 upgrade_offline_blocks chay nen -> 'started' -> on_done(N)", r == "started" and done == [N_BLOCKS - 2], f"{r} {done}")
check("d4 file da nang cap, het viec treo", all_online(page_texts(OUT_D)) and not tr2.pending_offline_upgrades())
check("d5 khong co viec -> 'nothing'", tr2.upgrade_offline_blocks() == "nothing")

# ====================================================================== khac
print("== khac: nho lua chon, bam Dung khi cho, Google tra loi khong phai mat online")
tr, clock = mk_translator(os.path.join(WORK, "tm_e.db"))
config.save_settings(dict(config.load_settings(), offline_fallback_policy="ask"))
tr.choose_offline_now(remember=True)
check("e1 'Nhớ lựa chọn này' + offline -> ghi Cai dat", config.load_settings().get("offline_fallback_policy") == "offline"
      and tr.settings.get("offline_fallback_policy") == "offline")
tr.choose_wait_online(remember=True)
check("e2 'Nhớ lựa chọn này' + cho Google -> ghi 'wait'", config.load_settings().get("offline_fallback_policy") == "wait")
check("e3 gia tri la trong Cai dat -> 'ask'", OP.normalise_policy("bogus") == "ask" and config.DEFAULT_SETTINGS.get("offline_fallback_policy") == "ask")

w = World(down_from_call=1)
tr, clock = mk_translator(os.path.join(WORK, "tm_f.db"))
stop_flag = {"v": False}
tr.should_stop = lambda: stop_flag["v"]
clock.hooks.append(lambda t: stop_flag.__setitem__("v", True) if t > clock.t0 + 30 else None)
clock.t0 = clock.t
with run_with(w):
    try:
        tr.translate_raw("The heart pumps blood.", "en", "vi")
        ok, info = False, "khong raise"
    except OP.OnlineWaitStopped as e:
        ok, info = isinstance(e, AllProvidersBlocked) and w.argos_calls == 0, str(e)
    except Exception as e:  # noqa
        ok, info = False, f"{type(e).__name__}: {e}"
check("e4 bam Dung khi dang cho -> OnlineWaitStopped (E-NET-03), 0 offline", ok, info)

w = World(down_from_call=99)
tr, clock = mk_translator(os.path.join(WORK, "tm_g.db"))
asked = []
tr.on_online_unavailable = lambda r, t: asked.append(r)
with run_with(w), patch.object(T, "_google_translate", side_effect=lambda t, s, d: t):
    o = tr.translate_raw("Clinical immunology essentials", "en", "vi")
check("e5 Google tra y nguyen (van tra loi) -> khong hoi, khong cho", asked == [] and w.argos_calls <= 1, f"{asked} {o!r}")

w = World(down_from_call=1)
tr, clock = mk_translator(os.path.join(WORK, "tm_h.db"), offline_only=True)
with run_with(w):
    o = tr.translate_raw("The heart pumps blood.", "en", "vi")
check("e6 'Chỉ dịch offline' (user tu chon) -> dich offline, khong hoi", o.startswith("[OFF]") and w.google_calls == 0, o)

# ====================================================================== f (realfix B2)
print("== f: 'Tạm dừng' / 'Dừng' khi dang cho Google N3 (realfix B2)")
import threading  # noqa: E402
import time as _rt  # noqa: E402

_real_sleep = _rt.sleep
w = World(down_from_call=1)
tr, clock = mk_translator(os.path.join(WORK, "tm_i.db"))
tr.pause_online_wait()  # user bam Tam dung (GUI goi API nay)
res_f = {}


def _job_f():
    try:
        res_f["out"] = tr.translate_raw("The heart pumps blood.", "en", "vi")
    except BaseException as e:  # noqa: BLE001
        res_f["err"] = e


with run_with(w):
    th = threading.Thread(target=_job_f, daemon=True)
    th.start()
    _real_sleep(1.5)
    held = th.is_alive() and w.google_calls == 1 and w.argos_calls == 0 and clock.t == 1_000_000.0
    w.back = True
    tr.resume_online_wait()
    th.join(10)
check("f1 Tam dung trong luc cho N3 -> giu tai cho: 0 request moi, 0 offline, dong ho cho khong chay",
      held, f"calls={w.google_calls} argos={w.argos_calls} t={clock.t - 1_000_000:.0f}")
check("f2 Tiep tuc dich -> cho tiep dung lich roi dich ONLINE (khong offline)",
      (res_f.get("out") or "").startswith("Bản dịch") and w.argos_calls == 0, str(res_f)[:80])
w = World(down_from_call=1)
tr, clock = mk_translator(os.path.join(WORK, "tm_j.db"))
tr.pause_online_wait()
res_f = {}
with run_with(w):
    th = threading.Thread(target=_job_f, daemon=True)
    th.start()
    _real_sleep(1.0)
    t_tap = _rt.time()
    tr.stop_online_wait()
    th.join(10)
    dt = _rt.time() - t_tap
check("f3 Dung khi dang tam dung trong luc cho -> OnlineWaitStopped < 2 s, 0 offline",
      isinstance(res_f.get("err"), OP.OnlineWaitStopped) and dt < 2.0 and w.argos_calls == 0, f"{res_f} {dt:.2f}s")
tr.reset_batch_flags()
check("f4 dot moi xoa lenh Dung/Tam dung cu", tr.online_policy.abort_reason() is None and not tr.online_policy.paused)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
