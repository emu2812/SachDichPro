"""FIXC (2026-11-26): sua loi duyet doc lap G3c - vong 3.

  A  NEW-MAJOR-1: che do (3) la cam ket rieng tu - dot 2 file, doi (3)->(1) sau
     file 1 -> 0 doan cua file 1 toi Google (duong xuat bo cuc + duong
     offline_job + kho PendingUpgrades).
  B  NEW-MAJOR-2: ngat mach tinh finish "length" / ban doc rong "empty".
  C  NEW-MAJOR-3: luat S khong thay don vi / cap doi nghia (toan bo ma tran
     co dinh o tests/test_rule_s_attack.py; day chi kiem diem).
  D  NEW-MAJOR-4: settings.json bi khoa luc mo app - che do "chua biet",
     khong gui Google, khong ghi de file, mo khoa doc dung che do (3).
  E  Lo Office/anh: mau canh bao khong lo loi tho {e} (duong dan / WinError).
  F  NEW-MINOR-1: nut "Tiep tuc" bat duoc khi dot dang chay ma bo doc lai
     bi ngat mach / thieu RAM.
  G  NEW-MINOR-2: Tam dung trong luc NAP mo hinh co hieu luc nhanh.
  H  NEW-MINOR-4: sha256 khi file ket qua bi KHOA -> trang thai "locked".
  I  NEW-MINOR-5: make_stage.sh + .gitignore loai llama/ va *.gguf.
  J  i18n: khoa moi du 3 ngon ngu.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_fixc.py
        -> "PASSED n/m". Khong can mang.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import builtins  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import docx as _docx  # noqa: E402
import fitz  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import (
    config,  # noqa: E402
    i18n,  # noqa: E402
)
from app import gui as G  # noqa: E402
from app import ocr_vlm as V  # noqa: E402
from app import offline_mt as _OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.office import translate_office as _translate_office  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


WORK = tempfile.mkdtemp(prefix="fixc ")
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}


def make_pdf(path, tag):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(fitz.Rect(72, 90, 520, 150), f"Medical record of patient {tag} admitted today.",
                        fontsize=12, fontname="helv")
    page.insert_textbox(fitz.Rect(72, 210, 520, 270), f"Blood pressure of {tag} was measured hourly.",
                        fontsize=12, fontname="helv")
    doc.save(path)
    doc.close()


class World:
    def __init__(self):
        self.google_calls = 0
        self.argos_calls = 0
        self.sent = []

    def google(self, text, src, dst):
        self.google_calls += 1
        self.sent.append(text)
        return "Google: " + text

    def argos(self, text, src, dst, terms=None):
        self.argos_calls += 1
        return "[OFF] " + text


class run_with:
    def __init__(self, w):
        self.ps = [
            patch.object(T, "_google_translate", side_effect=w.google),
            patch.object(T, "_argos_translate", side_effect=w.argos),
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
            patch.object(T.Translator, "_use_browser", lambda self: False),
            patch.object(T.time, "sleep", lambda s: None),
        ]

    def __enter__(self):
        for p in self.ps:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self.ps:
            p.stop()


# ====================================================================== A
print("== A. NEW-MAJOR-1: dot 2 file, doi (3)->(2) sau file 1, Google sap ==")
WA = os.path.join(WORK, "ho_so_A.pdf")
WB = os.path.join(WORK, "ho_so_B.pdf")
make_pdf(WA, "ALPHA")
make_pdf(WB, "BRAVO")
wA = World()
_google_ok = [False]


def _google_a(text, s, t):
    if not _google_ok[0]:
        raise ConnectionError("mat mang (gia lap)")
    return wA.google(text, s, t)


# LUU Y: KHONG patch time.sleep o muc nay - vong cho GUI dung sleep THAT
# (hen gio 200 ms cua Tk chi chay khi thoi gian thuc troi; patch sleep thanh
# no-op lam vong update() chay het trong vai ms, _poll_queue khong kip chay).
_ps = [patch.object(T, "_google_translate", side_effect=_google_a),
       patch.object(T, "_argos_translate", side_effect=wA.argos),
       patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
       patch.object(T.Translator, "_use_browser", lambda self: False),
       patch.object(G.messagebox, "showinfo", lambda *x, **k: None),
       patch.object(G.messagebox, "showwarning", lambda *x, **k: None)]
for p in _ps:
    p.start()
_orig_layout = PT.translate_pdf_layout  # 1.6.8 N13: dat TRUOC try (finally tung NameError che loi that)
try:
    c = G.App()
    c.update()
    c.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "offline_fallback_policy": "offline"})
    config.apply_translate_mode(c.settings, "offline_only")
    c.translator.settings = c.settings
    c.translator.probe_online = lambda: False  # hen 5 s luc mo app khong duoc nang cap truoc
    _done = []

    def _wrapped(src, dst, tr, opts, tess=None, **kw):  # 1.6.8.2: G-24 them progress= (truoc day TypeError -> A1 [] )
        _mode_start = config.translate_mode_of(c.settings)
        r = _orig_layout(src, dst, tr, opts, tess, **kw)
        _done.append((os.path.basename(src), _mode_start))
        if src == WA:  # user doi "Che do: Online, hoi offline khi loi" trong luc file 2 chua xong
            config.apply_translate_mode(c.settings, "online_ask_offline")
        return r

    PT.translate_pdf_layout = _wrapped
    _targets = [(WA, os.path.join(WORK, "ho_so_A_vi.pdf")),
                (WB, os.path.join(WORK, "ho_so_B_vi.pdf"))]
    c._current_options = lambda: dict(OPTS)
    c._run_layout_export(_targets)
    # Cho luong xuat chet MA KHONG update() - handler layout_done (chay qua
    # _poll_queue) chua chay nen _pending_offline_layout van la gia tri tho
    # do _run dat (kiem truc tiep phep xet che do theo tung file).
    _t0 = time.time()
    _th = getattr(c, "_layout_thread", None)
    while _th is not None and _th.is_alive() and time.time() - _t0 < 120:
        time.sleep(0.05)
    check("A1 moi file ghi dung che do LUC BAT DAU xuat no",
          _done == [("ho_so_A.pdf", "offline_only"), ("ho_so_B.pdf", "online_ask_offline")],
          str(_done))
    _pend_lay = [os.path.basename(t[1]) for t in (c._pending_offline_layout or [])]
    check("A2 danh sach tu xuat lai (tho, truoc khi handler loc) chi co file B",
          _pend_lay == ["ho_so_B_vi.pdf"], str(_pend_lay))
    _t0 = time.time()
    while time.time() - _t0 < 10:
        c.update()
        time.sleep(0.1)
        if getattr(c, "_layout_thread", None) is None and c.job_queue.empty():
            break
    _jobs = OP.PendingUpgrades().list(include_offline_only=True)
    check("A3 kho PendingUpgrades ghi file A kem mode offline_only",
          any(os.path.basename(j["dst"]) == "ho_so_A_vi.pdf" and j.get("mode") == "offline_only"
              for j in _jobs),
          str([(os.path.basename(j["dst"]), j.get("mode")) for j in _jobs]))
    check("A4 list() (moi duong nang cap) khong thay viec 'chi offline', thay viec B",
          not any(os.path.basename(j["dst"]) == "ho_so_A_vi.pdf" for j in OP.PendingUpgrades().list())
          and any(os.path.basename(j["dst"]) == "ho_so_B_vi.pdf" for j in OP.PendingUpgrades().list()))
    check("A5 sau khi handler chay: danh sach layout rong (B da co trong kho -> nang cap qua kho)",
          not (getattr(c, "_pending_offline_layout", None) or []),
          str(getattr(c, "_pending_offline_layout", None)))
    wA.sent.clear()
    _google_ok[0] = True  # Google co lai
    c.translator.probe_online = lambda: True
    c._upgrade_after_job = True  # Google vua ve -> bo qua thoi gian cho cooldown
    c._pending_upgrade_tick()  # duong nang cap chinh: kho PendingUpgrades
    _t0 = time.time()
    while time.time() - _t0 < 120:
        c.update()
        time.sleep(0.05)
        _ut = getattr(c.translator, "_upgrade_thread", None)
        if _ut is not None and not _ut.is_alive() and c.job_queue.empty():
            break
    for _ in range(10):
        c.update()
        time.sleep(0.1)
    check("A6 sau nang cap qua kho: 0 doan cua file A (che do (3)) toi Google, doan B da toi Google",
          not any("ALPHA" in s for s in wA.sent) and any("BRAVO" in s for s in wA.sent),
          str(wA.sent[:4]))
    check("A7 file A_vi khong chua ban Google",
          "Google" not in fitz.open(_targets[0][1])[0].get_text())
    _jobs2 = OP.PendingUpgrades().list(include_offline_only=True)
    check("A8 sau nang cap: viec B da xong (khoi kho), viec A (che do (3)) van con",
          not any(os.path.basename(j["dst"]) == "ho_so_B_vi.pdf" for j in _jobs2)
          and any(os.path.basename(j["dst"]) == "ho_so_A_vi.pdf" for j in _jobs2),
          str([(os.path.basename(j["dst"]), j.get("mode")) for j in _jobs2]))
    check("A9 file B_vi da co ban Google sau nang cap",
          "Google" in fitz.open(_targets[1][1])[0].get_text())
    c.destroy()
finally:
    PT.translate_pdf_layout = _orig_layout
    for p in _ps:
        p.stop()

# A': ghi viec voi mode "unknown" (settings dang bi khoa) -> coi nhu rieng tu
_st = OP.PendingUpgrades()
_src_u = os.path.join(WORK, "u.pdf")
_dst_u = os.path.join(WORK, "u_vi.pdf")
open(_src_u, "wb").write(b"%PDF-SRC")
open(_dst_u, "wb").write(b"%PDF-OFFLINE")
_st.record(_src_u, _dst_u, {"dst_lang": "vi"},
           {"offline_blocks": 2, "offline_block_list": ["p0001-b001"] * 2, "translated_blocks": 2},
           mode="unknown")
_ju = [j for j in _st.list(include_offline_only=True) if j["dst"] == os.path.abspath(_dst_u)]
check("A8 record(mode='unknown') -> ghi nhu offline_only (an toan nhat)",
      len(_ju) == 1 and _ju[0].get("mode") == "offline_only", str(_ju))
check("A9 viec 'unknown' khong co trong list() nang cap",
      not any(j["dst"] == os.path.abspath(_dst_u) for j in _st.list()))
_st.remove(_ju[0]["key"])

# A'': duong offline_job - dem trang + giu lai trang (3) khi hen dich lai dot
print("== A''. NEW-MAJOR-1 duong offline_job")
c2 = G.App()
c2.update()
try:
    c2.pages = [
        {"page_no": 0, "file": "a.pdf", "source": os.path.join(WORK, "ja.pdf"), "page_in_file": 0,
         "orig": "x", "trans": "[OFF] y", "offline": 2, "offline_only_mode": True},
        {"page_no": 1, "file": "b.pdf", "source": os.path.join(WORK, "jb.pdf"), "page_in_file": 0,
         "orig": "x", "trans": "[OFF] y", "offline": 3},
        {"page_no": 2, "file": "c.pdf", "source": os.path.join(WORK, "jc.pdf"), "page_in_file": 0,
         "orig": "x", "trans": "z"},
    ]
    check("A10 chi dem trang offline KHONG phai che do (3)",
          c2._offline_upgradable_pages() == 1, str(c2._offline_upgradable_pages()))
    check("A11 hen nang cap voi 0 trang duoc phep -> khong hen gi",
          (c2._schedule_offline_upgrade("offline_job", 0), c2._auto_resume_action) == (None, None))
    # Hen dich lai dot voi ban do giu trang (3): _run_job_inner giu nguyen trang A.
    _ja = os.path.join(WORK, "ja.pdf")
    _jb = os.path.join(WORK, "jb.pdf")
    make_pdf(_ja, "ALPHA")
    make_pdf(_jb, "BRAVO")
    wB = World()
    c2.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False})
    config.apply_translate_mode(c2.settings, "online_only")
    c2.translator.settings = c2.settings
    c2.files = [_ja, _jb]
    c2.pages = []
    c2._offline_only_restore = {(_ja, 0): {"page_no": 0, "file": "ja.pdf", "source": _ja,
                                           "page_in_file": 0, "orig": "Medical record of patient ALPHA admitted today.",
                                           "trans": "[OFF] Medical record of patient ALPHA admitted today.",
                                           "ocr_conf": 100.0, "reviewed": False, "warnings": [],
                                           "offline": 2, "offline_only_mode": True,
                                           "low_words": [], "image": ""}}
    with run_with(wB):
        c2._run_job_inner([_ja, _jb], dict(OPTS), {})
    check("A12 dich lai dot: 0 doan ALPHA (trang che do (3)) toi Google",
          not any("ALPHA" in s for s in wB.sent), str(wB.sent[:3]))
    # 1.6.8 N13: cau BRAVO da dich Google o phan A (cung noi dung) -> bo nho dich tra lai ban Google, khong
    # gui lai (wB.sent rong la DUNG). Dieu can kiem: trang BRAVO co ban dich ONLINE, khong phai offline / goc.
    check("A13 dich lai dot: trang BRAVO van dich online binh thuong (gui moi hoac ban Google da nho)",
          any("BRAVO" in s for s in wB.sent)
          or any(p.get("source") == _jb and str(p.get("trans", "")).startswith("Google: ")
                 and not p.get("offline") for p in c2.pages),
          str((wB.sent[:3], [(p.get("source"), p.get("trans", "")[:30], p.get("offline")) for p in c2.pages])))
    check("A14 trang ALPHA giu nguyen ban offline trong bang trang",
          any(p.get("source") == _ja and p.get("offline_only_mode") and p.get("trans", "").startswith("[OFF]")
              for p in c2.pages),
          str([(p.get("source"), p.get("trans", "")[:30]) for p in c2.pages]))
finally:
    try:
        c2.destroy()
    except Exception:
        pass

# ====================================================================== B
print("== B. NEW-MAJOR-2: ngat mach tinh 'length' / 'empty'")

TMPV = tempfile.mkdtemp(prefix="fixc vlm ")
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_llama_server.py")
os.environ["SACHDICH_LLAMA_SERVER"] = FAKE
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
LOGV = os.path.join(TMPV, "req.log")
os.environ["FAKE_LLAMA_LOG"] = LOGV
TXTV = os.path.join(TMPV, "vlm.txt")
WORDS = "Give 2 tabIets daily " + " ".join(f"word{k} alpha{k * 7} beta{k * 13}" for k in range(12))
open(TXTV, "w", encoding="utf-8").write(WORDS)
os.environ["FAKE_LLAMA_TEXT"] = TXTV
MDIRV = os.path.join(TMPV, "models")


def _fake_paths(key):
    d = os.path.join(MDIRV, key)
    os.makedirs(d, exist_ok=True)
    out = []
    for n in ("m.gguf", "p.gguf"):
        fp = os.path.join(d, n)
        open(fp, "ab").close()
        out.append(fp)
    return tuple(out)


V.is_installed = lambda k: True
V.model_paths = _fake_paths
V.cache_dir = lambda k: os.path.join(TMPV, "cache", k)
_orig_start = V.LlamaServer.start
starts = []


def _count_start(self, *a, **k):
    starts.append(time.time())
    return _orig_start(self, *a, **k)


V.LlamaServer.start = _count_start


def _nreq():
    return sum(1 for _ in open(LOGV, encoding="utf-8")) if os.path.exists(LOGV) else 0


def _img(i):
    im = Image.new("RGB", (300, 400), "white")
    im.putpixel((i % 300, 3 + i // 300), (0, 0, 0))
    return im


def _res():
    ws = WORDS.split()
    return {"text": WORDS,
            "blocks": [{"text": WORDS, "words": [{"text": w, "conf": (50 if w == "tabIets" else 95)}
                                                 for w in ws]}],
            "low_conf_words": ["tabIets"], "warnings": []}


_S = {"ocr_read_mode": "best", "ocr_min_conf": 60}
_base = [1000]


def _pages(n, mode):
    os.environ["FAKE_LLAMA_MODE"] = mode
    os.environ["FAKE_LLAMA_LOAD_S"] = "0.3"
    if os.path.exists(LOGV):
        os.remove(LOGV)
    V.MANAGER = V.Manager()
    _got = []
    V.begin_job(lambda k, kw: _got.append((k, kw)))
    starts.clear()
    out = []
    for _ in range(n):
        _base[0] += 1
        V.set_page(str(_base[0]))
        out.append(bool(V.second_read(_img(_base[0]), _res(), "en", _S).get("ocr_vlm")))
    V.end_job()
    return out, _got


for _mode in ("length", "empty"):
    _ok, _got = _pages(6, _mode)
    _keys = [k for k, _ in _got]
    check(f"B '{_mode}' o moi trang: <= 3 request, DUNG 1 cau circuit, 0 trang doc duoc",
          _nreq() <= 3 and _keys.count("ocr_vlm_circuit") == 1 and not any(_ok),
          f"request={_nreq()} nap={len(starts)} doc={_ok} cau={_got}")
    check(f"B '{_mode}': cau circuit co that (khong phai chi het han)",
          _keys.count("ocr_vlm_circuit") == 1, str(_got))

# ====================================================================== C
print("== C. NEW-MAJOR-3 (kiem diem; toan bo ma tran o test_rule_s_attack.py)")
for _t, _a in (("mg", "mcg"), ("µg", "mg"), ("mL", "mg"), ("hypokalemia", "hyperkalemia"),
               ("increase", "decrease"), ("not", "now"), ("bid", "tid"),
               ("hydroxyzine", "hydralazine"), ("Celebrex", "Cerebyx")):
    check(f"C {_t!r} -> {_a!r}: replace_ok False", V.replace_ok(_t, _a, "en") is False)
check("C tabIets -> tablets: replace_ok True (loi OCR that)",
      V.replace_ok("tabIets", "tablets", "en") is True)
check("C đuợc -> được: replace_ok True (dau tieng Viet)",
      V.replace_ok("đuợc", "được", "vi") is True)

# ====================================================================== D
print("== D. NEW-MAJOR-4: settings.json bi khoa")
P = config.SETTINGS_PATH
USER3 = {"translate_mode": "offline_only", "online_only": False, "offline_only": True,
         "ui_lang": "fr", "dst_lang": "vi", "output_dir": "D:\\Sách dịch"}
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith("settings"):
        os.remove(os.path.join(config.BASE_DIR, _n))
open(P, "w", encoding="utf-8").write(json.dumps(USER3, ensure_ascii=False))
_open = builtins.open


def _locked_open(f, *a, **k):
    if os.path.abspath(str(f)) == os.path.abspath(P) and (not a or "r" in a[0]) \
            and "w" not in (a[0] if a else k.get("mode", "r")):
        raise PermissionError(13, "The process cannot access the file because it is being used "
                                 "by another process", P)
    return _open(f, *a, **k)


builtins.open = _locked_open
try:
    s = config.load_settings()
    check("D1 doc khoa: mode 'unknown' (khong phai online_only), co _settings_unreadable",
          config.translate_mode_of(s) == "unknown" and s.get("_settings_unreadable") is True,
          str(config.translate_mode_of(s)))
    check("D2 save_settings khi khoa -> False, file tren dia giu nguyen",
          config.save_settings(s) is False
          and json.load(_open(P, encoding="utf-8")).get("translate_mode") == "offline_only")
    wD = World()
    trD = T.Translator(settings=s)
    with patch.object(T, "_google_translate", side_effect=wD.google), \
            patch.object(T.Translator, "_use_browser", lambda self: False):
        try:
            trD.translate_text("Medical record of the patient.", "en", "vi")
            _blocked = False
        except T.AllProvidersBlocked:
            _blocked = True
    check("D3 translator voi che do 'chua biet': 0 lan goi Google, nem AllProvidersBlocked",
          wD.google_calls == 0 and _blocked, f"google={wD.google_calls} blocked={_blocked}")
    # GUI: nut Dich khoa, nut Che do hien "Chua ro che do", _start_job khong chay.
    _ps2 = [patch.object(G.messagebox, "askretrycancel", lambda *x, **k: False),
            patch.object(G.messagebox, "showinfo", lambda *x, **k: None),
            patch.object(G.messagebox, "showwarning", lambda *x, **k: None)]
    for p in _ps2:
        p.start()
    try:
        c3 = G.App()
        c3.update()
        check("D4 App mo khi settings khoa: co _settings_locked",
              bool(getattr(c3, "_settings_locked", False)))
        check("D5 nut Bat dau dich bi khoa",
              str(c3.btn_start.cget("state")) == "disabled", str(c3.btn_start.cget("state")))
        check("D6 nut Che do hien 'Chua ro che do'",
              c3._mode_badge.cget("text") == c3.t("mode_unknown"), c3._mode_badge.cget("text"))
        check("D7 _set_translate_mode khi khoa -> tra 'unknown', che do khong doi",
              c3._set_translate_mode("online_only") == "unknown"
              and config.translate_mode_of(c3.settings) == "unknown")
        c3.files = [os.path.join(WORK, "ho_so_A.pdf")]
        c3._start_job()
        check("D8 _start_job khi khoa -> khong mo luong dich",
              c3.job_thread is None, str(c3.job_thread))
        check("D9 nut Che do van bam duoc de Thu lai (khong bi khoa cung)",
              str(c3._mode_badge.cget("state")) == "normal", str(c3._mode_badge.cget("state")))
        c3.destroy()
    finally:
        for p in _ps2:
            p.stop()
finally:
    builtins.open = _open
# Mo khoa: doc lai duoc che do (3) + luu duoc.
s2 = config.load_settings()
check("D10 sau mo khoa: doc dung che do (3) + ui_lang fr",
      config.translate_mode_of(s2) == "offline_only" and s2.get("ui_lang") == "fr"
      and not s2.get("_settings_unreadable"),
      f"{config.translate_mode_of(s2)} {s2.get('ui_lang')}")
check("D11 sau mo khoa: save_settings duoc, file giu che do (3)",
      config.save_settings(s2) is True
      and json.load(open(P, encoding="utf-8")).get("translate_mode") == "offline_only")
# GUI: mo khoa qua _retry_settings_load (gia khoa lai roi mo khoa that).
builtins.open = _locked_open
try:
    _ps3 = [patch.object(G.messagebox, "askretrycancel", lambda *x, **k: False),
            patch.object(G.messagebox, "showinfo", lambda *x, **k: None),
            patch.object(G.messagebox, "showwarning", lambda *x, **k: None)]
    for p in _ps3:
        p.start()
    try:
        c4 = G.App()
        c4.update()
        check("D12 App khoa: _retry_settings_load khi van khoa -> False, van khoa",
              c4._retry_settings_load() is False and bool(getattr(c4, "_settings_locked", False)))
        builtins.open = _open  # chuong trinh kia dong file -> mo khoa that
        check("D13 _retry_settings_load sau mo khoa -> True, che do (3), nut Dich mo",
              c4._retry_settings_load() is True
              and config.translate_mode_of(c4.settings) == "offline_only"
              and not getattr(c4, "_settings_locked", False),
              f"{config.translate_mode_of(c4.settings)} locked={c4._settings_locked}")
        c4.files = [os.path.join(WORK, "ho_so_A.pdf")]
        c4._refresh_start_button()
        check("D14 sau mo khoa: nut Bat dau dich mo lai (co file)",
              str(c4.btn_start.cget("state")) == "normal", str(c4.btn_start.cget("state")))
        check("D15 sau mo khoa: nut Che do hien dung che do (3)",
              c4._mode_badge.cget("text") == c4.t("mode_offline_only"), c4._mode_badge.cget("text"))
        c4.destroy()
    finally:
        for p in _ps3:
            p.stop()
finally:
    builtins.open = _open
# BOM van giu (hoi quy MINOR-7 cua FIXB).
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith("settings"):
        os.remove(os.path.join(config.BASE_DIR, _n))
open(P, "wb").write(b"\xef\xbb\xbf" + json.dumps(USER3, ensure_ascii=False).encode("utf-8"))
_s3 = config.load_settings()
check("D16 BOM: van doc du che do (3), khong tao settings.hong.json",
      config.translate_mode_of(_s3) == "offline_only"
      and not any(n.startswith("settings.hong") for n in os.listdir(config.BASE_DIR)))

# ====================================================================== E
print("== E. Lo Office/anh: khong lo loi tho {e}")
EVIL = ("[WinError 32] Tiến trình không thể truy cập tệp vì tệp đang được tiến trình khác sử dụng: "
        "'C:\\Users\\Ngọc\\Tài liệu\\sách.docx'")
LEAK = ("\\Users\\", "WinError", "C:\\")
for _key, _params in (("office_tr_para", {"t": "Heart failure with reduced EF", "e": EVIL}),
                      ("office_wr_para", {"t": "Heart failure with reduced EF", "e": EVIL}),
                      ("office_chart", {"w": "chart3", "e": EVIL}),
                      ("office_cell", {"w": "Sheet1!B12", "e": EVIL})):
    _stored = W.wmsg(_key, **_params)
    for _lg in ("vi", "en", "fr"):
        _out = G._user_visible(W.for_user(_stored, _lg))
        check(f"E {_key} {_lg}: cau hien thi khong lo duong dan / loi tho",
              not any(x in _out for x in LEAK), _out)
    check(f"E {_key}: chuoi luu van giu du loi tho (JSON/log)",
          EVIL in _stored, _stored[:60])
check("E quet tinh: 0 mau nao con {e} o en/fr/vi_user",
      all("{e}" not in tr.get(lg, "") for tr in W.TEMPLATES.values() for lg in ("en", "fr", "vi_user")))
for _lg in ("vi", "en", "fr"):
    _out = G._safe_err(Exception(EVIL), _lg)
    check(f"E anh _safe_err {_lg}: khong lo duong dan / loi tho",
          not any(x in _out for x in LEAK), _out)

# ====================================================================== F
print("== F. NEW-MINOR-1: nut Tiep tuc khi ngat mach / thieu RAM")
c5 = G.App()
c5.update()
try:
    class _Alive:
        def is_alive(self):
            return True

    c5.job_thread = _Alive()
    c5.files = [os.path.join(WORK, "ho_so_A.pdf")]
    V.MANAGER.disabled = None
    c5._refresh_run_buttons(running=True)
    check("F1 dot dang chay, khong ngat mach: nut Tiep tuc khoa (nhu cu)",
          str(c5.btn_resume.cget("state")) == "disabled", str(c5.btn_resume.cget("state")))
    V.MANAGER.disabled = "circuit"
    c5._refresh_run_buttons(running=True)
    check("F2 dot dang chay, ngat mach: nut Tiep tuc BAT",
          str(c5.btn_resume.cget("state")) == "normal", str(c5.btn_resume.cget("state")))
    check("F3 bam Tiep tuc khi ngat mach -> True, bo doc lai bat lai (disabled=None)",
          c5._resume_job() is True and V.MANAGER.disabled is None,
          f"resume={c5._resume_job} disabled={V.MANAGER.disabled}")
    V.MANAGER.disabled = "ram"
    c5._refresh_run_buttons(running=True)
    check("F4 dot dang chay, thieu RAM: nut Tiep tuc BAT",
          str(c5.btn_resume.cget("state")) == "normal", str(c5.btn_resume.cget("state")))
    check("F5 bam Tiep tuc khi thieu RAM -> True, disabled=None",
          c5._resume_job() is True and V.MANAGER.disabled is None)
    V.MANAGER.disabled = None
    check("F6 dot dang chay, khong ngat mach: bam Tiep tuc -> False (khong lam gi)",
          c5._resume_job() is False)
finally:
    try:
        c5.destroy()
    except Exception:
        pass

# ====================================================================== G
print("== G. NEW-MINOR-2: Tam dung trong luc NAP mo hinh")
os.environ["FAKE_LLAMA_MODE"] = "normal"
os.environ["FAKE_LLAMA_LOAD_S"] = "20"
if os.path.exists(LOGV):  # FIXC: xoa log request cua muc B, G3 chi dem request cua muc G
    os.remove(LOGV)
V.MANAGER = V.Manager()
_got = []
V.begin_job(lambda k, kw: _got.append((k, kw)))
threading.Timer(3.0, V.request_pause).start()
_t0 = time.time()
V.set_page("G-pause-load")
_r = V.second_read(_img(900), _res(), "en", _S)
_elapsed = time.time() - _t0
V.end_job()
check("G1 Tam dung luc nap 20 s: tra ve <= 10 s (muc tieu ~5 s), danh dau chua xong",
      _elapsed <= 10 and _r.get("ocr_vlm_incomplete") is True,
      f"{_elapsed:.1f}s incomplete={_r.get('ocr_vlm_incomplete')}")
check("G2 sau Tam dung luc nap: khong server nao song",
      len(V.live_servers()) == 0, str(len(V.live_servers())))
check("G3 Tam dung luc nap: khong doc trang nao (0 request)",
      _nreq() == 0, f"request={_nreq()}")

# ====================================================================== H
print("== H. NEW-MINOR-4: file ket qua bi KHOA luc kiem sha256")
_d = tempfile.mkdtemp(prefix="fixc sha khoa ")
_src = os.path.join(_d, "Sách.pdf")
open(_src, "wb").write(b"%PDF-SRC")
_dst = os.path.join(_d, "Sách_vi.pdf")
open(_dst, "wb").write(b"%PDF-OFFLINE")
_st2 = OP.PendingUpgrades()
_st2.record(_src, _dst, {"src_lang": "en", "dst_lang": "vi"},
            {"offline_blocks": 3, "offline_block_list": ["p0001-b001"] * 3, "translated_blocks": 3},
            mode="online_ask_offline")
_job = [j for j in _st2.list() if j["dst"] == os.path.abspath(_dst)][0]
_open2 = builtins.open


def _lk(f, *a, **k):
    if os.path.abspath(str(f)) == os.path.abspath(_dst):
        raise PermissionError(13, "being used by another process", _dst)
    return _open2(f, *a, **k)


builtins.open = _lk
try:
    check("H1 dst_state khi file bi khoa: 'locked' (khong phai 'changed')",
          OP.dst_state(_job) == "locked", str(OP.dst_state(_job)))
    import types as _types  # noqa: E402
    _notes = []

    class _Pol:
        session_choice = None

    _tr = _types.SimpleNamespace(online_policy=_Pol(), _upgrading_offline=False, provider_notices={},
                                 probe_online=lambda: True,
                                 on_offline_upgraded=lambda n, notice=None: _notes.append((n, notice)),
                                 settings={})
    _n = OP.upgrade_all(_tr, store=_st2,
                        translate_fn=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("khong duoc goi")))
    check("H2 upgrade_all khi file khoa: 0 doan, khong goi dich, khong bao 'da sua'",
          _n == 0 and not _notes, f"n={_n} notes={_notes}")
    check("H3 viec van con trong kho sau luot khoa (khong bi xoa vinh vien)",
          any(j["dst"] == os.path.abspath(_dst) for j in _st2.list(include_offline_only=True)))
    _job2 = [j for j in _st2.list(include_offline_only=True) if j["dst"] == os.path.abspath(_dst)][0]
    check("H4 file khoa: khong dem stall (stalls van 0)",
          int(_job2.get("stalls") or 0) == 0, str(_job2.get("stalls")))
finally:
    builtins.open = _open2
check("H5 sau mo khoa: dst_state 'same' (file nguyen ven)",
      OP.dst_state(_job) == "same", str(OP.dst_state(_job)))

# ====================================================================== I
print("== I. NEW-MINOR-5: make_stage.sh + .gitignore loai llama/ va *.gguf")
_ms = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "v166-gate", "fix45",
                   "wintest", "make_stage.sh")
_ms = os.path.normpath(_ms)
_repo = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if os.path.isfile(_ms):
    # cay phat trien (VM): kiem chinh script tao stage
    _txt = open(_ms, encoding="utf-8").read()
    check("I1 make_stage.sh loai thu muc llama/ khoi stage",
          "'^./llama/'" in _txt or "^./llama/" in _txt, "")
    check("I2 make_stage.sh loai file *.gguf khoi stage",
          "\\.gguf$" in _txt, "")
    check("I3 .gitignore sinh ra co dong llama/",
          "llama/" in _txt, "")
    check("I4 .gitignore sinh ra co dong *.gguf",
          "*.gguf" in _txt, "")
else:
    # ban checkout public (CI): script stage nam ngoai repo -> kiem KET QUA cua no tren cay that
    _gi = os.path.join(_repo, ".gitignore")
    _gtxt = open(_gi, encoding="utf-8").read() if os.path.isfile(_gi) else ""
    _gguf, _llama = [], []
    # TRIAGE2: kiem file DA COMMIT (git ls-files), khong kiem thu muc lam viec - CI
    # tu tai llama-server vao <repo>/llama (fetch_llama_server.py + vcrt_bundle.py
    # cho test OCR Ky nhat) va .gitignore loai no; truoc day I1 do nham thu muc do.
    _tracked = None
    if os.path.isdir(os.path.join(_repo, ".git")):
        import subprocess as _sp

        try:
            _tracked = _sp.run(["git", "-C", _repo, "ls-files", "-z"], capture_output=True,
                               check=True, timeout=60).stdout.decode("utf-8", "replace").split("\0")
        except (OSError, _sp.SubprocessError):
            _tracked = None
    if _tracked is not None:
        _llama = [f for f in _tracked if f.startswith("llama/")]
        _gguf = [f for f in _tracked if f.lower().endswith(".gguf")]
    else:
        for _dp, _dn, _fn in os.walk(_repo):
            if ".git" in _dn:
                _dn.remove(".git")
            _llama += [os.path.join(_dp, d) for d in _dn if d == "llama" and _dp == _repo]
            _gguf += [os.path.join(_dp, f) for f in _fn if f.lower().endswith(".gguf")]
    check("I1 cay public khong co thu muc llama/", not _llama, str(_llama[:3]))
    check("I2 cay public khong co file *.gguf", not _gguf, str(_gguf[:3]))
    check("I3 .gitignore cua repo co dong llama/", "llama/" in _gtxt.splitlines(), _gi)
    check("I4 .gitignore cua repo co dong *.gguf", "*.gguf" in _gtxt.splitlines(), _gi)

# ====================================================================== J
print("== J. i18n: khoa moi du 3 ngon ngu")
for _k in ("settings_locked", "settings_locked_title", "settings_locked_status",
           "settings_unlocked", "mode_unknown", "log_vlm_resumed"):
    check(f"J khoa {_k}: co du vi/en/fr, khong rong",
          all(isinstance(i18n.STRINGS[lg].get(_k), str) and i18n.STRINGS[lg][_k].strip()
              for lg in ("vi", "en", "fr")))
check("J tap khoa vi/en/fr van trung khop",
      set(i18n.STRINGS["vi"]) == set(i18n.STRINGS["en"]) == set(i18n.STRINGS["fr"]),
      f"vi={len(i18n.STRINGS['vi'])} en={len(i18n.STRINGS['en'])} fr={len(i18n.STRINGS['fr'])}")
check("J cau khoa settings noi ro 'khoa' + 'Thu lai' (vi)",
      "khóa" in i18n.STRINGS["vi"]["settings_locked"]
      and "Thử lại" in i18n.STRINGS["vi"]["settings_locked"])
check("J che do 'chua biet' khong phai online_only",
      config.translate_mode_of({"_settings_unreadable": True}) == "unknown")

# ====================================================================== K
print("== K. G2 muc 6: Office/anh che do (2), Google sap, cong chat luong chan ==")

_KP1 = "The heart pumps blood through the body."
_KP2 = "Serum immunoglobulin levels should be measured."
_KGOOD = {_KP1: "Tim bơm máu đi khắp cơ thể.",
          _KP2: "Cần đo nồng độ immunoglobulin huyết thanh."}
_kgoogle_ok = [False]
_kgoogle_calls = []


def _k_fake_offline(text, s, t, terms=None):
    if "immunoglobulin" in text:
        raise _OM.OfflineQualityError("Bản dịch offline không đạt kiểm tra chất lượng",
                                      ["sai/mất thuật ngữ"])
    return "Tim bơm máu đi khắp cơ thể."


def _k_fake_google(text, s, t):
    _kgoogle_calls.append(text)
    if not _kgoogle_ok[0]:
        raise ConnectionError("mat mang (gia lap)")
    return "\n".join(_KGOOD.get(x.strip(), "Đoạn đã dịch.") for x in text.split("\n"))


def _k_mk_docx(path):
    _d = _docx.Document()
    _d.add_paragraph(_KP1)
    _d.add_paragraph(_KP2)
    _d.save(path)


def _k_tr(mode, work):
    _st = dict(config.load_settings())
    _st.update(offline_fallback_policy="offline", src_lang="en", dst_lang="vi",
               translate_delay=0, google_batch=False)
    config.apply_translate_mode(_st, mode)
    _tr = T.Translator(_st, tm=T.TranslationMemory(os.path.join(work, "tm.db")))
    _tr.probe_online = lambda: True
    return _tr


def _k_jobs_for(dst):
    return [j for j in OP.PendingUpgrades().list(include_offline_only=True)
            if j["dst"] == os.path.abspath(dst)]


def _k_clean_store():
    _st = OP.PendingUpgrades()
    for _j in _st.list(include_offline_only=True):
        _st.remove(_j["key"])


_k_clean_store()
WK = tempfile.mkdtemp(prefix="fixc k office ")
_k_src = os.path.join(WK, "sach.docx")
_k_dst = os.path.join(WK, "sach-vi.docx")
_k_mk_docx(_k_src)
with patch.object(T, "_argos_translate", _k_fake_offline), \
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
        patch.object(T, "_google_translate", _k_fake_google), \
        patch.object(T.Translator, "_use_browser", lambda self: False):
    _trk = _k_tr("online_ask_offline", WK)
    _rep = _translate_office(_k_src, _k_dst, _trk,
                             {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "medical"})
    check("K1 office: 1 doan dich offline + 1 doan giu goc (pending 2, loi_dich 1, status ok)",
          _rep["translated"] == 1 and _rep["offline_blocks"] == 1
          and _rep.get("pending_blocks") == 2
          and dict(_rep.get("failure_reasons") or {}) == {"loi_dich": 1}
          and _rep.get("status") == "ok" and _rep.get("translated_blocks") == 1,
          str({k: _rep.get(k) for k in ("translated", "offline_blocks", "pending_blocks",
                                        "failure_reasons", "status", "translated_blocks")}))
    check("K2 office: cau canh bao moi 'se tu dich lai bang Google khi co mang'",
          any("sẽ tự dịch lại bằng Google khi có mạng" in w for w in _rep["warnings"])
          and not any("nên dịch lại online" in w for w in _rep["warnings"]),
          str(_rep["warnings"]))
    _off_warn = [w for w in _rep["warnings"] if "đoạn dịch offline" in w]
    check("K2b office: for_user dich cau moi sang en/fr",
          len(_off_warn) == 1
          and "will be re-translated with Google" in W.for_user(_off_warn[0], "en")
          and "Google" in W.for_user(_off_warn[0], "fr")
          and "automatiquement" in W.for_user(_off_warn[0], "fr"),
          W.for_user(_off_warn[0], "en") + " | " + W.for_user(_off_warn[0], "fr") if _off_warn else "khong co")
    _kj = _k_jobs_for(_k_dst)
    check("K3 office: file VAO kho PendingUpgrades (mode (2), pending 2, co dau van tay)",
          len(_kj) == 1 and _kj[0].get("mode") == "online_ask_offline"
          and _kj[0].get("pending_blocks") == 2
          and isinstance((_kj[0].get("dst_fp") or {}).get("sha256"), str),
          str([(j.get("mode"), j.get("pending_blocks")) for j in _kj]))
    _kgoogle_ok[0] = True
    _kgoogle_calls.clear()
    _n = OP.upgrade_all(_trk)
    _paras = [p.text for p in _docx.Document(_k_dst).paragraphs]
    check("K4 office: Google co lai -> upgrade 2 doan, DOCX dich du, kho rong, khong file tam",
          _n == 2 and _paras == [_KGOOD[_KP1], _KGOOD[_KP2]]
          and not _k_jobs_for(_k_dst)
          and not [f for f in os.listdir(WK) if "nang-cap-online" in f],
          f"n={_n} paras={_paras}")
    check("K4b office: upgrade goi Google cho ca 2 doan (khong lay ban offline tu TM)",
          any("immunoglobulin" in s for s in _kgoogle_calls)
          and any("heart pumps" in s for s in _kgoogle_calls),
          str(_kgoogle_calls[:2]))
    # K5: che do (3) - bao cao van trung thuc nhung KHONG ghi kho (NEW-MAJOR-1)
    WK5 = tempfile.mkdtemp(prefix="fixc k5 ")
    _s5 = os.path.join(WK5, "sach.docx")
    _d5 = os.path.join(WK5, "sach-vi.docx")
    _k_mk_docx(_s5)
    _kgoogle_ok[0] = False
    _tr5 = _k_tr("offline_only", WK5)
    _rep5 = _translate_office(_s5, _d5, _tr5,
                              {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "medical"})
    check("K5 office che do (3): bao cao pending 2 nhung KHONG ghi kho (rieng tu)",
          _rep5.get("pending_blocks") == 2 and not _k_jobs_for(_d5),
          str(_rep5.get("pending_blocks")))
    # K6: user sua file ket qua -> khong ghi de, viec bi bo, file giu ban sua
    WK6 = tempfile.mkdtemp(prefix="fixc k6 ")
    _s6 = os.path.join(WK6, "sach.docx")
    _d6 = os.path.join(WK6, "sach-vi.docx")
    _k_mk_docx(_s6)
    _tr6 = _k_tr("online_ask_offline", WK6)
    _rep6 = _translate_office(_s6, _d6, _tr6,
                              {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "medical"})
    check("K6a office: viec da ghi truoc khi user sua", len(_k_jobs_for(_d6)) == 1)
    _ed = _docx.Document(_d6)
    _ed.paragraphs[0].text = "GHI CHU CUA USER - dung dong vao"
    _ed.save(_d6)
    _kgoogle_ok[0] = True
    _n6 = OP.upgrade_all(_tr6)
    _paras6 = [p.text for p in _docx.Document(_d6).paragraphs]
    check("K6b office: file user da sua -> upgrade 0, giu nguyen ban sua, viec bi bo",
          _n6 == 0 and _paras6[0] == "GHI CHU CUA USER - dung dong vao"
          and not _k_jobs_for(_d6), f"n={_n6} paras={_paras6}")
    # K7: file ket qua bi KHOA -> giu viec, khong dem stall, thu lai luot sau
    WK7 = tempfile.mkdtemp(prefix="fixc k7 ")
    _s7 = os.path.join(WK7, "sach.docx")
    _d7 = os.path.join(WK7, "sach-vi.docx")
    _k_mk_docx(_s7)
    _kgoogle_ok[0] = False
    _tr7 = _k_tr("online_ask_offline", WK7)
    _rep7 = _translate_office(_s7, _d7, _tr7,
                              {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "medical"})
    check("K7a office: viec da ghi truoc khi khoa", len(_k_jobs_for(_d7)) == 1)
    _open7 = builtins.open

    def _lk7(f, *a, **k):
        if os.path.abspath(str(f)) == os.path.abspath(_d7):
            raise PermissionError(13, "being used by another process", _d7)
        return _open7(f, *a, **k)

    builtins.open = _lk7
    try:
        _n7 = OP.upgrade_all(_tr7)
        _j7 = _k_jobs_for(_d7)
        check("K7b office: file khoa -> upgrade 0, viec van con, stalls 0",
              _n7 == 0 and len(_j7) == 1 and int(_j7[0].get("stalls") or 0) == 0,
              f"n={_n7} jobs={len(_j7)}")
    finally:
        builtins.open = _open7
    _k_clean_store()

# K-image: trang ANH con doan offline/that bai -> _on_online_back tu dich lai
print("== K-image. trang anh tu dich lai khi Google ve ==")
WKIMG = tempfile.mkdtemp(prefix="fixc k img ")
_img_path = os.path.join(WKIMG, "trang1.png")
Image.new("RGB", (200, 100), "white").save(_img_path)
_psK = [patch.object(T, "_google_translate", side_effect=_k_fake_google),
        patch.object(T, "_argos_translate", side_effect=_k_fake_offline),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T.Translator, "_use_browser", lambda self: False),
        patch.object(G.messagebox, "showinfo", lambda *x, **k: None),
        patch.object(G.messagebox, "showwarning", lambda *x, **k: None)]
for p in _psK:
    p.start()
try:
    c6 = G.App()
    c6.update()
    c6.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                        "offline_fallback_policy": "offline"})
    config.apply_translate_mode(c6.settings, "online_ask_offline")
    c6.translator.settings = c6.settings
    c6.translator.probe_online = lambda: True
    _kgoogle_ok[0] = False
    _page = {"page_no": 0, "file": "trang1.png", "source": _img_path, "page_in_file": None,
             "orig": _KP1 + "\n\n" + _KP2, "trans": "", "ocr_conf": 95.0, "reviewed": False,
             "warnings": [], "low_words": [], "image": _img_path}
    c6._translate_page_data(_page, {"src_lang": "en", "dst_lang": "vi", "glossary": {},
                                   "specialty": "medical"})
    check("K8 anh: doan bi chan giu goc + 1 doan offline (offline 1, failed 1)",
          _page.get("offline") == 1 and _page.get("failed_paras") == 1
          and _page.get("trans", "").startswith("Tim bơm máu")
          and "Serum immunoglobulin" in _page.get("trans", "")
          and not _page.get("offline_only_mode"),  # FIXM: co chi dat khi co ban (3)
          str({k: _page.get(k) for k in ("offline", "failed_paras", "offline_only_mode")}))
    c6.pages = [_page]
    _reports = []
    _orig_upgraded = c6._on_offline_upgraded
    c6._on_offline_upgraded = lambda n: (_reports.append(n), _orig_upgraded(n))
    _kgoogle_ok[0] = True  # Google co lai
    _kgoogle_calls.clear()
    c6._on_online_back()
    _t0 = time.time()
    while time.time() - _t0 < 60:
        c6.update()
        time.sleep(0.05)
        _th = getattr(c6, "_image_upgrade_thread", None)
        if _th is not None and not _th.is_alive() and c6.job_queue.empty():
            break
    for _ in range(10):
        c6.update()
        time.sleep(0.1)
    check("K9 anh: Google ve -> trang tu dich lai du 2 doan, het offline/that bai",
          _page.get("trans", "") == _KGOOD[_KP1] + "\n\n" + _KGOOD[_KP2]
          and not _page.get("offline") and not _page.get("failed_paras"),
          repr(_page.get("trans", "")))
    check("K10 anh: bao GOP 1 lan, dung 2 doan (khong bao 2 lan)",
          _reports == [2], str(_reports))
    check("K11 anh: Google duoc goi cho ca 2 doan cua trang",
          any("immunoglobulin" in s for s in _kgoogle_calls)
          and any("heart pumps" in s for s in _kgoogle_calls),
          str(_kgoogle_calls[:2]))
    # Che do (3): trang co co offline_only_mode khong bao gio tu dich lai
    _page3 = {"page_no": 1, "file": "trang2.png", "source": os.path.join(WKIMG, "trang2.png"),
              "page_in_file": None, "orig": _KP1, "trans": "[OFF] Tim bơm máu đi khắp cơ thể.",
              "ocr_conf": 95.0, "reviewed": False, "warnings": [], "low_words": [],
              "image": "", "offline": 1, "failed_paras": 0, "offline_only_mode": True}
    c6.pages = [_page3]
    _reports.clear()
    c6._on_online_back()
    for _ in range(10):
        c6.update()
        time.sleep(0.1)
    _th12 = getattr(c6, "_image_upgrade_thread", None)
    check("K12 anh che do (3): trang offline_only_mode KHONG tu dich lai, khong bao",
          _page3.get("trans", "").startswith("[OFF]") and _reports == []
          and not (_th12 is not None and _th12.is_alive()),
          str(_reports))
    check("K13 anh: _image_upgrade_pages() rong o che do (3)",
          c6._image_upgrade_pages() == [])
    c6.destroy()
finally:
    for p in _psK:
        p.stop()

# ====================================================================== L
print("== L. (B) ui_audit 09d: nut nhanh 'Mode' dong bo voi che do da luu ==")
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith("settings"):
        os.remove(os.path.join(config.BASE_DIR, _n))
json.dump({"ui_lang": "fr", "translate_mode": "online_ask_offline", "src_lang": "en", "dst_lang": "vi"},
          open(config.SETTINGS_PATH, "w", encoding="utf-8"), ensure_ascii=False)
_psL = [patch.object(G.messagebox, "showinfo", lambda *x, **k: None),
        patch.object(G.messagebox, "showwarning", lambda *x, **k: None),
        patch.object(G.messagebox, "askyesno", lambda *x, **k: True)]
for p in _psL:
    p.start()
try:
    cL = G.App()
    cL.update()
    check("L1 luc mo (che do (2) da luu): badge hien (2), radio hien (2)",
          cL._mode_badge.cget("text") == "Mode : en ligne, hors ligne sur demande"
          and cL.translate_mode_var.get() == "online_ask_offline",
          repr(cL._mode_badge.cget("text")))
    cL.nb.select(cL.tab_settings)
    cL.update()
    cL._tm_radios["online_only"][2].invoke()  # bam radio (1) nhu ui_audit, CHUA bam Luu
    cL.update()
    check("L2 bam radio (1) chua Luu: badge VAN hien (2) - dung trang thai chua luu nhu anh 09d",
          cL._mode_badge.cget("text") == "Mode : en ligne, hors ligne sur demande"
          and config.translate_mode_of(cL.settings) == "online_ask_offline"
          and cL.translate_mode_var.get() == "online_only",
          repr(cL._mode_badge.cget("text")))
    cL._save_settings()  # bam "ENREGISTRER LES PARAMETRES"
    cL.update()
    check("L3 sau khi Luu: badge + che do + file dia deu la (1)",
          cL._mode_badge.cget("text") == "Mode : en ligne uniquement"
          and config.translate_mode_of(cL.settings) == "online_only"
          and json.load(open(config.SETTINGS_PATH, encoding="utf-8")).get("translate_mode") == "online_only",
          repr(cL._mode_badge.cget("text")))
    cL._set_translate_mode("offline_only")  # nut nhanh chon (3)
    cL.update()
    check("L4 nut nhanh chon (3): badge + radio + che do dong bo theo",
          cL._mode_badge.cget("text") == "Mode : hors ligne uniquement"
          and cL.translate_mode_var.get() == "offline_only"
          and config.translate_mode_of(cL.settings) == "offline_only",
          repr(cL._mode_badge.cget("text")))
    cL.destroy()
finally:
    for p in _psL:
        p.stop()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    sys.exit(1)
