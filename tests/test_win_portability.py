"""realfix C (2026-11-25) - tinh di dong Windows cua tai nguyen app + bo test.

Loi THAT tren may Windows cua user (REPORT_REALPC.md):
  D2 - TranslationMemory (SQLite) khong bao gio dong -> WinError 32 (khong
       xoa/di chuyen duoc thu muc du lieu, go cai/cap nhat de lai file).
  D7 - test chi dat HOME (Windows bo qua) -> ghi vao %USERPROFILE%\\SachDichPro
       THAT + tai that goi Argos 132,6 MB. Nay: SACHDICH_DATA_DIR + tests/_isolate.py.
  D8 - ten thiet bi Windows (CON, NUL, COM1...) lam vo tao file/thu muc.
Linux khong bao loi khoa file -> test nay doc /proc/self/fd (hoac psutil /
thu doi ten tren Windows) de BAT ro ri handle ngay tren Linux.

Chay: python tests/test_win_portability.py  -> "PASSED n/m".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import ast
import http.server
import os
import re
import socket
import subprocess
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {'' if ok else detail}")


# ================================================================ A. cach ly (D7)
print("== A. tests/_isolate.py: du lieu, HOME, mang ==")
from app import config  # noqa: E402

iso_root = os.path.realpath(_isolate.ROOT)
check("A1 config.BASE_DIR nam trong thu muc tam cua test",
      os.path.realpath(config.BASE_DIR).startswith(iso_root), config.BASE_DIR)
check("A2 BASE_DIR KHONG phai ho so that (~/SachDichPro)",
      os.path.realpath(config.BASE_DIR) != os.path.realpath(
          os.path.join(_isolate.REAL_HOME, "SachDichPro")))
for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
    check(f"A3 {var} tro vao thu muc tam",
          os.path.realpath(os.environ.get(var, "")).startswith(iso_root), os.environ.get(var))
check("A4 expanduser('~') = home tam (Linux: HOME / Windows: USERPROFILE)",
      os.path.realpath(os.path.expanduser("~")).startswith(iso_root), os.path.expanduser("~"))
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(2)
    s.connect(("203.0.113.7", 443))  # TEST-NET-3, khong bao gio la may that
    check("A5 ket noi ra ngoai bi chan", False, "connect thanh cong?!")
except _isolate.IsolatedNetworkError:
    check("A5 ket noi ra ngoai bi chan", True)
except OSError as e:
    check("A5 ket noi ra ngoai bi chan", False, repr(e))
finally:
    s.close()
try:
    socket.getaddrinfo("translate.google.com", 443)
    check("A6 phan giai DNS ra ngoai bi chan", False)
except _isolate.IsolatedNetworkError:
    check("A6 phan giai DNS ra ngoai bi chan", True)
try:
    import requests

    requests.get("https://huggingface.co/", timeout=5)
    check("A7 requests toi may chu that that bai (khong tai that)", False)
except Exception as e:  # noqa: BLE001
    check("A7 requests toi may chu that that bai (khong tai that)",
          isinstance(e, (requests.exceptions.ConnectionError, ConnectionError)), repr(e))


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    r = requests.get(f"http://127.0.0.1:{srv.server_port}/", timeout=5)
    check("A8 loopback (fake server) van chay", r.status_code == 200 and r.text == "ok")
except Exception as e:  # noqa: BLE001
    check("A8 loopback (fake server) van chay", False, repr(e))
finally:
    srv.shutdown()
    srv.server_close()
with _isolate.allow_network():
    check("A9 allow_network() mo tam", not _isolate.network_blocked())
check("A9b het khoi allow_network -> chan lai", _isolate.network_blocked())
check("A9c _isolate kem _no_browser: SACHDICH_NO_BROWSER=1 (ca tien trinh con)",
      os.environ.get("SACHDICH_NO_BROWSER") == "1" and "_no_browser" in sys.modules)
try:
    from app import google_browser as _gb

    check("A9d app tu tat duong trinh duyet (browser_disabled)",
          bool(getattr(_gb, "browser_disabled", lambda: False)()))
except Exception as e:  # noqa: BLE001
    check("A9d app tu tat duong trinh duyet (browser_disabled)", False, repr(e))

# SACHDICH_DATA_DIR duoc config ton trong (ca ban dong lanh)
with _isolate.tempdir() as d:
    target = os.path.join(d, "Dữ liệu SachDich")
    # Con in duong dan co dau, cha doc UTF-8 -> ep con in UTF-8 (khong thua ke
    # PYTHONIOENCODING=cp1252 / bang ma console Windows -> UnicodeEncodeError).
    env = dict(os.environ, SACHDICH_DATA_DIR=target, PYTHONIOENCODING="utf-8")
    out = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
         "from app import config; print(config.BASE_DIR)", ROOT],
        capture_output=True, text=True, encoding="utf-8", env=env, timeout=120,
    )
    got = out.stdout.strip()
    check("A10 SACHDICH_DATA_DIR -> BASE_DIR dung thu muc (ten co dau)",
          os.path.realpath(got) == os.path.realpath(target) and os.path.isdir(target),
          f"{got!r} {out.stderr[-300:]}")
    env2 = {k: v for k, v in os.environ.items() if k != "SACHDICH_DATA_DIR"}
    env2["HOME"] = env2["USERPROFILE"] = d
    env2["PYTHONIOENCODING"] = "utf-8"  # duong dan tam co the co dau (ten user Windows)
    out2 = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
         "from app import config; print(config.BASE_DIR)", ROOT],
        capture_output=True, text=True, encoding="utf-8", env=env2, timeout=120,
    )
    check("A11 khong co bien -> chay tu source van la ~/SachDichPro (khong doi hanh vi)",
          os.path.realpath(out2.stdout.strip())
          == os.path.realpath(os.path.join(d, "SachDichPro")), out2.stdout + out2.stderr[-300:])

_probe_ok = None
with _isolate.tempdir() as d:
    _fp = os.path.join(d, "probe.bin")
    _fh = open(_fp, "wb")
    _probe_ok = bool(_isolate.open_handles(_fp))
    _fh.close()
    check("A12 open_handles phat hien file dang mo", _probe_ok)
    check("A13 open_handles = [] sau khi dong", _isolate.open_handles(_fp) == [])

# ================================================================ B. TM (D2)
print("== B. TranslationMemory dong file SQLite (D2) ==")
from app import translator as T  # noqa: E402

with _isolate.tempdir() as d:
    db = os.path.join(d, "tm.db")
    tm = T.TranslationMemory(db)
    tm.put("Heart failure", "Suy tim", "en", "vi")
    check("B1 put/get", tm.get("Heart failure", "en", "vi") == "Suy tim")
    check("B2 dang mo -> co handle toi tm.db", bool(_isolate.open_handles(db)) or not _probe_ok)
    tm.close()
    check("B3 close() -> KHONG con handle toi tm.db", _isolate.open_handles(db) == [],
          str(_isolate.open_handles(db)))
    check("B4 closed = True", tm.closed)
    tm.close()
    check("B5 close() 2 lan khong loi", True)
    check("B6 dung lai sau close -> tu mo lai, du lieu con",
          tm.get("Heart failure", "en", "vi") == "Suy tim")
    tm.close()
    with T.TranslationMemory(db) as tm2:
        tm2.put("x", "y", "en", "vi")
    check("B7 'with' dong khi thoat", tm2.closed and _isolate.open_handles(db) == [])
    os.remove(db)  # Windows: WinError 32 neu con mo
    check("B8 xoa duoc tm.db sau khi dong", not os.path.exists(db))

    own = T.Translator(settings={"translate_provider": "google", "translate_delay": 0})
    own_db = own.tm.db_path
    own.tm.put("a", "b", "en", "vi")
    check("B9 Translator tu tao TM -> close_memory() dong", own.close_memory() is True
          and own.tm.closed and _isolate.open_handles(own_db) == [])
    ext = T.TranslationMemory(os.path.join(d, "ext.db"))
    tr = T.Translator(settings={"translate_provider": "google", "translate_delay": 0}, tm=ext)
    check("B10 TM truyen vao -> close_memory() KHONG dong (nguoi truyen dong)",
          tr.close_memory() is False and not ext.closed)
    check("B11 close_memory(force=True) dong ca TM truyen vao",
          tr.close_memory(force=True) is True and ext.closed)

# ================================================================ C. export khong giu file
print("== C. Xuat EPUB/DOCX/TXT/PDF khong giu handle ==")
from app import exporter  # noqa: E402

pages = [{"page_no": 0, "orig": "Heart failure < 30%", "trans": "Suy tim < 30%"}]
with _isolate.tempdir() as d:
    for kind, fn in (
        ("epub", lambda p: exporter.export_epub(p, "Sách thử", pages)),
        ("docx", lambda p: exporter.export_docx(p, "Sách thử", pages)),
        ("txt", lambda p: exporter.export_txt(p, "Sách thử", pages)),
        ("pdf", lambda p: exporter.export_bilingual_pdf(p, "Sách thử", pages)),
    ):
        p = os.path.join(d, f"out.{kind}")
        try:
            fn(p)
            check(f"C {kind}: xuat xong khong con handle trong thu muc",
                  os.path.isfile(p) and _isolate.open_handles(d) == [],
                  str(_isolate.open_handles(d)))
        except Exception as e:  # noqa: BLE001
            check(f"C {kind}: xuat xong khong con handle trong thu muc", False, repr(e))

# ================================================================ D. ten thiet bi Windows
print("== D. Ten file/thu muc an toan Windows (CON, NUL, COM1...) ==")
from app import office, pdf_translate  # noqa: E402

for name in ("CON", "con", "con.txt", "CON .pdf", "Nul.PDF", "aux", "prn.docx", "COM1",
             "com9.epub", "LPT1", "lpt9.txt", "COM0", "COM\u00b9", "CONIN$"):
    check(f"D1 nhan ra ten thiet bi {name!r}", config.win_reserved_name(name))
for name in ("console", "con-vi.pdf", "COM10", "LPT10.txt", "contrast.pdf", "Sách CON.pdf",
             "nuls", "auxiliary"):
    check(f"D2 khong nham {name!r}", not config.win_reserved_name(name))
cases = {
    "CON": "_CON", "nul.pdf": "_nul.pdf", "com1-vi.pdf": "com1-vi.pdf",
    "Sách.": "Sách", "Sách . ": "Sách", 'a:b?c*"d<e>f|g': "a_b_c__d_e_f_g",
    "": "SachDichPro", "...": "SachDichPro", "Nội khoa – Tập 1": "Nội khoa – Tập 1",
}
for raw, want in cases.items():
    got = config.win_safe_filename(raw)
    check(f"D3 win_safe_filename({raw!r}) = {want!r}", got == want, repr(got))
with _isolate.tempdir() as d:
    made = []
    for raw in ("CON", "nul.pdf", "Sách.", "AUX .txt", "lpt1", "a:b"):
        p = os.path.join(d, config.win_safe_filename(raw))
        try:
            os.makedirs(p) if "." not in raw else open(p, "w").close()
            made.append(os.path.exists(p))
        except OSError as e:
            made.append(repr(e))
    check("D4 tao that duoc file/thu muc tu ten da lam sach", all(m is True for m in made), str(made))
for src in ("/books/con.pdf", "/books/NUL.pdf", "/books/Sách y khoa.pdf"):
    lp = os.path.basename(pdf_translate.layout_output_path(src, "vi"))
    op = os.path.basename(office.office_output_path(src.replace(".pdf", ".docx")))
    check(f"D5 ten dau ra cua {os.path.basename(src)!r} khong la ten thiet bi",
          not config.win_reserved_name(lp) and not config.win_reserved_name(op), f"{lp} {op}")
check("D6 ten dau ra hop le giu NGUYEN (khong doi ten sach)",
      os.path.basename(pdf_translate.layout_output_path("/b/Sách y khoa.pdf", "vi"))
      == "Sách y khoa-vi.pdf")

# ================================================================ F. find_tesseract (D12)
print("== F. find_tesseract: ban goi kem thang PATH / Program Files ==")
from unittest import mock  # noqa: E402

with _isolate.tempdir() as d:
    inst = os.path.join(d, "Tải về", "SachDichPro")
    bundled = os.path.join(inst, "tesseract", "tesseract.exe")
    os.makedirs(os.path.dirname(bundled))
    open(bundled, "wb").close()
    pathbin = os.path.join(d, "choco", "tesseract")
    os.makedirs(os.path.dirname(pathbin))
    open(pathbin, "wb").close()
    user_pick = os.path.join(d, "user", "tesseract.exe")
    os.makedirs(os.path.dirname(user_pick))
    open(user_pick, "wb").close()
    empty = os.path.join(d, "trong")
    os.makedirs(empty)
    real_isfile = os.path.isfile

    def _pf_isfile(p, _pf=r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        return True if p == _pf else real_isfile(p)

    with mock.patch.object(config, "INSTALL_DIR", inst), \
            mock.patch.object(config, "BASE_DIR", empty), \
            mock.patch("shutil.which", return_value=pathbin):
        check("F1 co ban goi kem + co tesseract tren PATH -> dung BAN GOI KEM",
              config.find_tesseract({}) == bundled, config.find_tesseract({}))
        check("F2 user tu chon tesseract_path -> ton trong lua chon cua user",
              config.find_tesseract({"tesseract_path": user_pick}) == user_pick)
        check("F3 tesseract_path cua user khong ton tai -> quay ve ban goi kem",
              config.find_tesseract({"tesseract_path": os.path.join(d, "mat.exe")}) == bundled)
    with mock.patch.object(config, "INSTALL_DIR", empty), \
            mock.patch.object(config, "BASE_DIR", inst):
        with mock.patch("shutil.which", return_value=None):
            check("F4 ban goi kem canh du lieu (BASE_DIR) cung thang PATH/Program Files",
                  config.find_tesseract(None) == bundled)
    with mock.patch.object(config, "INSTALL_DIR", empty), \
            mock.patch.object(config, "BASE_DIR", empty):
        with mock.patch("shutil.which", return_value=pathbin):
            check("F5 KHONG co ban goi kem -> van dung tesseract tren PATH",
                  config.find_tesseract({}) == pathbin)
        with mock.patch("shutil.which", return_value=None), \
                mock.patch("os.path.isfile", side_effect=_pf_isfile):
            check("F6 KHONG goi kem, KHONG PATH -> Program Files",
                  config.find_tesseract({}) == r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        # may CI Windows CO Tesseract that o Program Files (choco) -> gia lap "khong co o dau" ca
        # Program Files (truoc day test doc trung file that cua runner -> do sai).
        with mock.patch("shutil.which", return_value=None), \
                mock.patch("os.path.isfile", return_value=False):
            check("F7 khong tim thay o dau -> '' (de GUI bao ro)", config.find_tesseract({}) == "")

# ================================================================ E. gac bo test
print("== E. Gac tinh: bo test cua worker C khong quay lai loi Windows ==")
TESTS = os.path.join(ROOT, "tests")
OWNED = """test_apply_errors test_apply_export test_apply_packaging test_apply_project_vocab
test_asset_parts test_audit3 test_e2e test_export_layout test_fix44 test_fix45 test_fix45_p3
test_fix45_p3c test_google_batch test_h11_model_layout test_h8_asset_rename test_handoff
test_headers_footers test_heavy_defaults test_layout test_layout_hybrid test_m2m_fake_server
test_model_store test_n3_online_policy test_no_size_tradeoff test_ocr_cjk test_ocr_crosscheck
test_ocr_ctc_dup test_ocr_degraded test_ocr_real test_ocr_vi_marks test_office test_offline_m2m
test_offline_mt test_offline_mt_download test_offline_quality test_prov_h6h9 test_providers
test_qa_sheet test_real_world test_rtl test_vi_backoff_lock test_vi_ported
test_vi_translator_port test_win_portability""".split()
_HARD_FONT = re.compile(r"""(?:truetype|fontfile\s*=|getsize)\(\s*["']/usr/share/fonts""")
for t in OWNED:
    p = os.path.join(TESTS, t + ".py")
    if not os.path.isfile(p):
        check(f"E {t}: ton tai", False)
        continue
    src = open(p, encoding="utf-8").read()
    tree = ast.parse(src)
    iso_line = app_line = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "_isolate" and iso_line is None:
                    iso_line = node.lineno
                if a.name.split(".")[0] == "app":
                    app_line = min(app_line or node.lineno, node.lineno)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "app":
            app_line = min(app_line or node.lineno, node.lineno)
    ok = iso_line is not None and (app_line is None or iso_line < app_line)
    bad_tmp = ("tempfile." + "TemporaryDirectory()") in src
    bad_font = bool(_HARD_FONT.search(src))
    bad_home = bool(re.search(r"""os\.path\.expanduser\(\s*["']~/workspace""", src))
    check(f"E {t}: import _isolate truoc app, khong TemporaryDirectory/font cung/~ dev",
          ok and not bad_tmp and not bad_font and not bad_home,
          f"iso={iso_line} app={app_line} tmp={bad_tmp} font={bad_font} home={bad_home}")

others = []
# realpc: test_fix44 muc T da mo worker WebView2 THAT tu IP nha user -> MOI file
# test (cua bat ky worker nao) tao Translator / App phai kin trinh duyet.
_needs = re.compile(r"\bTranslator\(|from app import gui|import app\.gui|gui\.App\b")
for f in sorted(os.listdir(TESTS)):
    if f.startswith("test_") and f.endswith(".py"):
        s = open(os.path.join(TESTS, f), encoding="utf-8").read()
        if _needs.search(s):
            check(f"E-NB {f}: tao Translator/App -> import _isolate/_no_browser",
                  "import _isolate" in s or "import _no_browser" in s)
for f in sorted(os.listdir(TESTS)):
    if f.startswith("test_") and f.endswith(".py") and f[:-3] not in OWNED:
        s = open(os.path.join(TESTS, f), encoding="utf-8").read()
        probs = []
        if "import _isolate" not in s and "reconfigure" not in s:
            probs.append("thieu UTF-8 stdout")
        if "import _isolate" not in s:
            probs.append("chua cach ly")
        if "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf" in s:
            probs.append("font Linux cung")
        if probs:
            others.append(f"{f}: {', '.join(probs)}")
print("[INFO] file test cua worker khac con can xu ly (khong tinh diem):")
for o in others:
    print("   -", o)

print(f"\nPASSED {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
