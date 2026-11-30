"""FIXJ-P (G3i I-5/I-6, I-8, quan sat PWX) + FIXM (bo rieng tu) - goi ham GUI THAT.

Chay:  xvfb-run -a python tests/test_fixjp_ui.py

  E   hop loi: khong cau tho / khong dau / Errno / duong dan tam; giu dung ma loi (E-PDF-02 khong
      thanh E-UNK-99); tieu de + noi dung theo ngon ngu giao dien (vi/en/fr)
      E1 _safe_err_box(PDFError('E-PDF-02: ...'))  E2 classify_exception giu tien to ma
      E3 Xuat TXT vao thu muc khong ton tai (_export that, hop showerror)  E4 Xuat PDF song ngu vao duong dan la thu muc
      E5 OCR nhanh khi khong co engine (cau tho cua ocr_engine)  E6 _safe_err mac dinh = ngon ngu giao dien
  S   I-8: _translate_page_data that o (3) -> stage 'offline_mode3' (KHONG 'request' Google);
      (1) -> 'request' Google (doi chung); FIXM: trang dich o (3) Dich lai o (1) -> Google
  W   quan sat PWX: trang dich du offline o (3) -> file XONG (khong "con phan chua dich");
      trang con loi -> van loi (doi chung)
  K   Luu Cai dat (Translator MOI) giu bo dem offline3_count; khong con so rieng tu
  L   Tra nghia o (3): offline, 0 Google; loi bo -> cau lookup_error dung ngon ngu
  O   Office loi CA file: canh bao khong tho
"""

import json
import os
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import _isolate  # noqa: E402

_isolate.utf8_stdio()
os.environ["SACHDICH_DATA_DIR"] = os.path.join(_isolate.ROOT, "SachDichPro")
os.makedirs(os.environ["SACHDICH_DATA_DIR"], exist_ok=True)

import socket  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:400]}")


NET = []


def _trip(*a, **k):
    NET.append(repr(a)[:80])
    raise ConnectionError("TRIPWIRE")


for _p in (patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)):
    _p.start()

from app import gui as G  # noqa: E402
from app import ocr_engine as OE  # noqa: E402
from app import translator as T  # noqa: E402
from app.error_codes import classify_exception  # noqa: E402
from app.i18n import STRINGS  # noqa: E402
from app.pdf_tools import PDFError  # noqa: E402

GOOGLE = []
patch.object(T, "_google_translate", side_effect=lambda text, *a, **k: (GOOGLE.append(text), "GG: " + text)[1]).start()
patch.object(T, "_argos_translate", side_effect=lambda text, *a, **k: "OFF: " + text).start()
patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)).start()
patch.object(T.Translator, "_use_browser", lambda self: False).start()
try:
    from app import offline_mt as OM

    patch.object(OM, "libraries_available", lambda: True).start()
except Exception:  # noqa: BLE001
    pass

SHOWN = []
for _n in ("showerror", "showwarning", "showinfo"):
    patch.object(G.messagebox, _n, lambda t, m="", *a, _n=_n, **k: SHOWN.append((_n, t, m))).start()
patch.object(G.messagebox, "askyesno", lambda *a, **k: False).start()

# dau hieu cau THO: Errno, duong dan tam, traceback, tieng Viet khong dau
_RAW = re.compile(r"Errno|\.tmp\b|Traceback|/tmp/|\\Temp\\|Package not found|No such file", re.I)
_NODIAC = re.compile(r"\b(khong|duoc|chua|tim thay|kiem tra|ghi ra|hay cai|ngon ngu|thu muc|ban dich|can cai)\b", re.I)


def raw_bits(s):
    return _RAW.findall(s or "") + _NODIAC.findall(s or "")


def set_settings(lang, mode="online_only"):
    os.makedirs(config.BASE_DIR, exist_ok=True)
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
        json.dump({"ui_lang": lang, "translate_mode": mode}, fh)


def pump(a, t=0.3):
    end = time.time() + t
    while time.time() < end:
        a.update()
        time.sleep(0.02)


# ============================================================ E (I-5/I-6)
for lg in ("vi", "en", "fr"):
    pe = PDFError("E-PDF-02: File PDF hong (khong mo duoc): /tmp/x/hong.pdf")
    box = G._safe_err_box(pe, lg)
    check(f"E1 [{lg}] PDFError E-PDF-02 -> hop giu ma E-PDF-02, khong E-UNK-99, khong tho",
          "E-PDF-02" in box and "E-UNK-99" not in box and not raw_bits(box), box)
    check(f"E1b [{lg}] _safe_err(PDFError) giu ma E-PDF-02", "E-PDF-02" in G._safe_err(pe, lg), G._safe_err(pe, lg))
check("E2 classify_exception giu tien to ma hop le", classify_exception(PDFError("E-PDF-02: x"))[0] == "E-PDF-02")
check("E2b tien to KHONG hop le khong duoc tin", classify_exception(ValueError("E-ZZZ-99: x"))[0] != "E-ZZZ-99")

for lg in ("vi", "en", "fr"):
    set_settings(lg)
    G._UI_LANG[0] = "vi"
    a = G.App()
    a.update()
    W = tempfile.mkdtemp(prefix="fixjp e ")
    a.pages = [{"page_no": 0, "orig": "The weather is pleasant.", "trans": "Thời tiết dễ chịu.", "source": "",
                "warnings": [], "ocr_conf": None}]
    a.files = []
    check(f"E6 [{lg}] _UI_LANG theo ngon ngu giao dien", G._UI_LANG[0] == lg, G._UI_LANG)
    e6 = G._safe_err(OSError(2, "No such file or directory"))
    check(f"E6 [{lg}] _safe_err mac dinh dung ngon ngu giao dien (khong tho)", not raw_bits(e6)
          and (lg == "vi" or e6 != G._safe_err(OSError(2, "No such file or directory"), "vi")), e6)
    SHOWN.clear()
    with patch.object(G.filedialog, "asksaveasfilename", lambda *x, **k: os.path.join(W, "khong", "co", "x.txt")):
        a._export("txt")
    pump(a, 0.3)
    errs = [s for s in SHOWN if s[0] == "showerror"]
    _txt = " | ".join(f"{t} :: {m}" for _n, t, m in errs)
    print(f"   hop E3 [{lg}]:", _txt[:300])
    check(f"E3 [{lg}] Xuat TXT thu muc khong ton tai: co hop loi, khong Errno/.tmp/khong dau", errs and not raw_bits(_txt), _txt)
    check(f"E3b [{lg}] tieu de hop theo ngon ngu giao dien", errs and errs[0][1] == STRINGS[lg]["err_export_title"], _txt)
    SHOWN.clear()
    # dich la 1 THU MUC (ghi that bai that; KHONG dung /dev/full: os.replace (root) thay the thiet bi)
    _dd = os.path.join(W, "la thu muc.pdf")
    os.makedirs(_dd, exist_ok=True)
    with patch.object(G.filedialog, "asksaveasfilename", lambda *x, **k: _dd):
        a._export("pdf")
    pump(a, 0.3)
    _txt = " | ".join(f"{t} :: {m}" for _n, t, m in SHOWN)
    print(f"   hop E4 [{lg}]:", _txt[:300])
    check(f"E4 [{lg}] Xuat PDF song ngu vao duong dan la thu muc: co hop loi, khong cau tho",
          # FIXJ-P2: cau bao nay neu TEN FILE user chon ("la thu muc.pdf" - ten khong dau do test dat)
          # -> bo ten file truoc khi do "cau khong dau".
          any(n == "showerror" for n, _t, _m in SHOWN) and not raw_bits(_txt.replace(os.path.basename(_dd), ""))
          and os.path.isdir(_dd), _txt)
    SHOWN.clear()
    from PIL import Image

    with patch.object(OE, "available_engines", lambda *x, **k: {}):
        a._quick_ocr_image(Image.new("RGB", (200, 80), "white"))
        end = time.time() + 30
        while time.time() < end and not SHOWN:
            a.update()
            time.sleep(0.05)
    _txt = " | ".join(f"{t} :: {m}" for _n, t, m in SHOWN)
    print(f"   hop E5 [{lg}]:", _txt[:300])
    check(f"E5 [{lg}] OCR nhanh khong engine: co hop, khong cau tho/khong dau, tieu de theo ngon ngu",
          SHOWN and not raw_bits(_txt) and SHOWN[0][1] == STRINGS[lg]["err_ocr_title"], _txt)
    if lg != "vi":
        check(f"E5b [{lg}] noi dung KHONG phai tieng Viet", not re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệ]", _txt, re.I), _txt)
    a.destroy()
set_settings("vi")

# ============================================================ S (I-8) + K
G._UI_LANG[0] = "vi"
a = G.App()
a.update()
W = tempfile.mkdtemp(prefix="fixjp s ")
src = os.path.join(W, "sach.pdf")
with open(src, "wb") as fh:
    fh.write(b"%PDF-1.4 FIXJ-P " * 40)


def stages(app):
    out = []
    while True:
        try:
            k, pl = app.job_queue.get_nowait()
        except Exception:  # noqa: BLE001
            break
        if k == "stage":
            out.append(pl[0])
    return out


def mkpage(i, txt):
    return {"page_no": i, "source": src, "page_in_file": i, "orig": txt, "trans": "", "warnings": [], "ocr_conf": None}


opts = a._current_options()
if not isinstance(opts, dict):
    opts = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general", "translate_provider": "google"}
opts = dict(opts, src_lang="en", dst_lang="vi")
check("S0 mac dinh that: online_only", G._translate_mode_of(a) == "online_only", G._translate_mode_of(a))
a._set_translate_mode("offline_only")
stages(a)
pg = mkpage(0, "Alpha the weather is pleasant in the garden.")
a._translate_page_data(pg, opts)
st = stages(a)
check("S1 (3): stage 'offline_mode3', KHONG 'request' (Google)", "offline_mode3" in st and "request" not in st, st)
check("S1b (3): 0 doan toi Google", not GOOGLE, GOOGLE)
check("S1c (3): trang co khoi dich offline o (3) -> offline_only_mode", pg.get("offline_only_mode") is True, pg)
_lbl = {lg: STRINGS[lg]["stage_offline_mode3"] for lg in ("vi", "en", "fr")}
check("S2 nhan stage_offline_mode3 vi/en/fr co, khong noi 'cho Google' / 'khong gui Google'",
      all(_lbl.values()) and "chờ bản dịch từ Google" not in _lbl["vi"] and "Waiting" not in _lbl["en"]
      and not any("Google" in v for v in _lbl.values()), _lbl)
a._set_translate_mode("online_only")
stages(a)
pg2 = mkpage(1, "Bravo the weather is pleasant in the garden.")
a._translate_page_data(pg2, opts)
st = stages(a)
check("S3 doi chung (1): stage 'request' Google", "request" in st and "offline_mode3" not in st, st)
n0 = len(GOOGLE)
pg0 = mkpage(0, "Charlie the weather is pleasant in the garden.")
a._translate_page_data(pg0, opts, explicit=True)  # FIXM: trang da dich o (3), Dich lai o (1) -> online
st = stages(a)
check("S4 FIXM: trang da dich o (3), dich lai o (1) -> 'request' Google (khong con rieng tu)",
      "request" in st and len(GOOGLE) == n0 + 1 and not pg0.get("offline_only_mode"), (st, GOOGLE[n0:]))
# K: Luu Cai dat tao Translator moi -> giu bo dem doan dich offline o (3)
_o3 = int(getattr(a.translator, "offline3_count", 0) or 0)
check("K0 truoc Luu Cai dat: bo dem offline (3) > 0", _o3 > 0, _o3)
_tr_before = a.translator
try:
    a._save_settings()
except Exception as e:  # noqa: BLE001
    print("   _save_settings raise:", repr(e)[:200])
pump(a, 0.3)
check("K1 Luu Cai dat tao Translator MOI", a.translator is not _tr_before)
check("K2 Translator moi giu bo dem offline3_count", getattr(a.translator, "offline3_count", 0) == _o3,
      getattr(a.translator, "offline3_count", None))
check("K3 FIXM: khong con so private_files.json", not os.path.exists(os.path.join(config.BASE_DIR, "private_files.json")))
a.destroy()

# ============================================================ W (quan sat PWX)
_off = STRINGS["vi"]["warn_mode3_offline_block"].format(n=3)
pg_ok = {"page_no": 0, "orig": "x", "trans": "y", "offline": 3, "offline_only_mode": True, "warnings": [_off]}
check("W1 trang dich DU offline o (3) -> trang XONG",
      G.page_status_key(pg_ok) == G.FILE_STATUS_DONE, G.page_status_key(pg_ok))
check("W2 file 3 trang nhu vay -> file XONG", G.file_status_key_for_pages([dict(pg_ok) for _ in range(3)])
      == G.FILE_STATUS_DONE)
for lg in ("en", "fr"):
    _p = dict(pg_ok, warnings=[STRINGS[lg]["warn_mode3_offline_block"].format(n=3)])
    check(f"W3 [{lg}] cung vay", G.page_status_key(_p) == G.FILE_STATUS_DONE, G.page_status_key(_p))
pg_bad = dict(pg_ok, translate_error=True, failed_paras=1)
check("W4 doi chung: trang con loi -> van LOI", G.page_status_key(pg_bad) == G.FILE_STATUS_TRANSLATE_ERROR)
pg_other = dict(pg_ok, warnings=[_off, "Đoạn 3: thiếu số 5 mg"])
check("W6 doi chung: canh bao THAT khac -> CANH BAO", G.page_status_key(pg_other) == G.FILE_STATUS_WARNING)

# ============================================================ L (AUDIT m-1: Tra nghia o che do (3))
set_settings("vi", "offline_only")
c = G.App()
c.update()
_lsrc = os.path.join(tempfile.mkdtemp(prefix="fixjp l "), "sach.pdf")
with open(_lsrc, "wb") as fh:
    fh.write(b"%PDF-1.4 FIXJ-P lookup " * 30)
c.pages = [{"page_no": 0, "source": _lsrc, "page_in_file": 0, "orig": "The liver is enlarged.", "trans": "x",
            "offline_only_mode": True, "lang": "en", "warnings": [], "ocr_conf": None}]
c._reader_page = 0
c.src_combo.set(c.t("auto_detect"))
check("L0 src 'auto', che do (3)", G.code_of(c.src_combo.get()) == "auto"
      and G._translate_mode_of(c) == "offline_only", (c.src_combo.get(), G._translate_mode_of(c)))
n0 = len(GOOGLE)
c.lookup_entry.delete(0, "end")
c.lookup_entry.insert(0, "hepatomegaly")
c._lookup_word()  # translate_word THAT, offline (argos gia)
check("L1 Tra nghia THAT o (3): ket qua offline, 0 Google",
      "OFF:" in c.lookup_result.cget("text") and len(GOOGLE) == n0, (c.lookup_result.cget("text"), GOOGLE[n0:]))
_calls = []


def _tw_fail(word, src, dst, *a, **k):
    _calls.append(src)
    raise RuntimeError("E-OFF-03: [Errno 5] Input/output error: '/tmp/x/model.bin.tmp'")


with patch.object(c.translator, "translate_word", _tw_fail):
    for lg in ("vi", "en", "fr"):
        c._lang = lg
        G._UI_LANG[0] = lg
        c._lookup_word()
        txt = c.lookup_result.cget("text")
        check(f"L2 [{lg}] loi bo offline -> lookup_error dung ngon ngu, khong ma/Errno/.tmp",
              txt.startswith(STRINGS[lg]["lookup_error"].split("{e}")[0]) and not raw_bits(txt)
              and not re.search(r"E-[A-Z]+-\d+", txt) and "Errno" not in txt and ".tmp" not in txt, txt)
check("L3 'auto' o (3): tra bang ngon ngu da nhan dien cua trang (en), khong 'auto'",
      _calls and all(x == "en" for x in _calls), _calls)
check("L4 0 request Google suot cac lan tra loi", len(GOOGLE) == n0, GOOGLE[n0:])
c._lang = "vi"
G._UI_LANG[0] = "vi"

# ============================================================ O (AUDIT m-2: Office loi CA file sau khi di qua (3))
from app import office as _OF  # noqa: E402

_od = tempfile.mkdtemp(prefix="fixjp o ")
for variant, bump in (("di qua (3)", True), ("doi chung khong (3)", False)):
    _ox = os.path.join(_od, f"bang {int(bump)}.xlsx")
    import openpyxl  # noqa: E402

    _wb = openpyxl.Workbook()
    _wb.active["A1"] = f"Dose instructions for adults, table {variant}."  # noi dung KHAC (danh tinh = noi dung)
    _wb.save(_ox)

    def _fake_office(path, dst, tr, opts, *a, _b=bump, **k):
        raise RuntimeError("E-OFF-01: [Errno 13] Permission denied: '/tmp/x/bang.sdtmp.xlsx'")

    c._job_ask_dir = None
    if not bump:
        config.apply_translate_mode(c.settings, "online_only")
    with patch.object(_OF, "translate_office", _fake_office):
        c._process_office_file(_ox, dict(opts))
    _pg = c.pages[-1]
    check(f"O1 [{variant}] file loi CA file (khong co khoi offline) -> khong offline_only_mode, trang LOI",
          not _pg.get("offline_only_mode") and _pg.get("translate_error"), _pg)
    check(f"O3 [{variant}] canh bao trang khong cau tho/Errno/duong dan tam",
          all("Errno" not in x and ".sdtmp" not in x for x in _pg.get("warnings") or []), _pg.get("warnings"))
c.destroy()

check("tripwire: 0 ket noi mang that", not NET, NET)
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
