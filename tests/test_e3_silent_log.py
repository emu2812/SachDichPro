"""1.6.8 E3/G2: cho 'except ...: pass' trong ocr_engine/translator/office ghi log E-INT-02 (khong im lang).
Ham THAT: ocr_engine.available_engines (tesseract sai duong dan -> loi that), office._needs_translation,
silent_log.note. Kiem tinh: khong con 'except <Kieu>:' + 'pass' trong 3 file.
Chay: python tests/test_e3_silent_log.py ; SD_SRC=<1.6.7> ... phai FAIL."""
import os
import re
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


pat = re.compile(r"^\s*except\s+[^:#]+:\s*(#.*)?\n\s*pass\s*(#.*)?$", re.M)
for f in ("ocr_engine", "translator", "office"):
    s = open(os.path.join(SRC, "app", f + ".py"), encoding="utf-8").read()
    left = len(pat.findall(s))
    check(f"K {f}: 0 cho 'except Kieu: pass' im lang", left == 0, left)
    check(f"K {f}: co _sd_note", "_sd_note(" in s)

from app import config, error_codes  # noqa: E402

LOG = error_codes.DEFAULT_LOG_PATH


def log_text():
    try:
        return open(LOG, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


try:
    from app import silent_log as SL
except ImportError as e:
    SL = None
    check("U0 co module silent_log", False, e)

from app import ocr_engine as O  # noqa: E402

before = log_text()
eng = O.available_engines(tesseract_cmd="/khong/co/tesseract.exe", deep=True)
after = log_text()[len(before):]
check("R1 available_engines tesseract sai -> van chay, khong co 'tesseract'", "tesseract" not in eng, eng)
check("R2 ... va log E-INT-02 ghi cho + loai loi", "E-INT-02" in after and "ocr_engine.available_engines" in after, after[-300:])
check("R3 log KHONG chua noi dung loi (chi loai loi)", "/khong/co/tesseract" not in after, after[-300:])
if SL:
    n0 = SL.seen("x.y")
    for _ in range(10):
        SL.note("x.y", ValueError("secret text of a book"))
    t = log_text()
    check("R4 cung 1 cho: log toi da 3 lan, dem du 10", SL.seen("x.y") - n0 == 10 and t.count("o x.y:") == 3, t.count("o x.y:"))
    check("R5 khong ghi noi dung chu cua tai lieu", "secret text of a book" not in t)
    rep = {}
    SL.note("x.z", KeyError("k"), report=rep, counted=True, page=4)
    check("R6 counted -> report internal_errors", rep.get("internal_errors") == [{"where": "x.z", "page": 4, "error": "KeyError"}], rep)
    import unittest.mock as M

    with M.patch.object(error_codes, "log_event", side_effect=RuntimeError("log hong")):
        try:
            SL.note("x.w", ValueError())
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
    check("R7 bo ghi log hong -> khong bao gio raise", ok)
cfg = config  # noqa: F841
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
