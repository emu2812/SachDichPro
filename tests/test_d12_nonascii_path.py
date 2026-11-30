"""D12 (realfix A, loi THAT tren may user 2026-11-25): OCR chet khi thu muc
app co chu co dau (vd "C:\\...\\Tải về\\SachDichPro-Windows (5)\\") tren may
TAT ten 8.3 (fsutil 8dot3name state 1). tesseract.exe (Windows) tim tessdata
qua GetModuleFileName ANSI (src/ccutil/ccutil.cpp main_setup) va doc argv
theo bang ma ANSI -> "Error opening data file /home/debian/...eng.traineddata"
-> khong OCR. Ban cu dua vao _win_short_path (8.3) -> may tat 8.3 thi hong.

Sua goc (app/ocr_engine.py tess_invocation/tess_run): MOI lan goi tesseract
(luot chinh, tessdata_best, OSD, --list-langs) chay voi cwd = thu muc tessdata
va argv ``--tessdata-dir .``; anh qua stdin, ket qua qua stdout (khong file
tam, khong duong dan co dau trong argv).

Kiem (Linux - mo phong; bang chung Windows that o realfix/A/REPORT):
  P1  tess_invocation: thu muc cai dat co dau -> moi phan tu argv (tru
      argv[0]) ASCII, cwd = tessdata, khong TESSDATA_PREFIX.
  P2  _win_short_path bi "tat" (tra nguyen) -> ca pipeline ocr_tesseract
      (crosscheck + best), detect_script_osd, osd_rotation, --list-langs
      chi goi tesseract voi argv ASCII + stdin, khong file tam.
  P3  CHAY THAT tesseract copy vao thu muc co dau, tessdata canh exe ->
      --list-langs doc tu "./", OCR ra dung chu; ocr_page degraded_layers=0.
  P4  tesseract_cmd tuong doi (cach CI goi) -> argv[0] tuyet doi (vi doi cwd).
  P5  tu sua: loi "data file" -> thu lai 1 lan qua TESSDATA_PREFIX.
  P6  nguon: khong con pytesseract.image_to_data/image_to_osd/get_languages.
  D5  bo kiem tra chu thich { } long nhau cua test_installer BAT DUNG doan
      .iss 23:24 da lam ISCC 6.7.3 that loi (line 356 col 8).

Chay: python tests/test_d12_nonascii_path.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401  final S3: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(("[OK] " if ok else "[FAIL] ") + name + (f"  {detail}" if detail and not ok else ""))


from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import app.ocr_engine as O  # noqa: E402
from app import imageprep  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _font(px):
    for p in (
        _isolate.real_path("~/workspace/winfonts/arial.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if os.path.isfile(p):
            return ImageFont.truetype(p, px)
    return ImageFont.load_default()


def _page(lines, size=(1700, 520), px=40):
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    f = _font(px)
    y = 40
    for ln in lines:
        d.text((60, y), ln, fill="black", font=f)
        y += int(px * 1.7)
    return img


LINES = [
    "The patient takes 500 mg twice daily.",
    "Clinical immunology, seventh edition.",
    "Serum immunoglobulins should be checked first.",
]
SYS_TESS = shutil.which("tesseract")
SYS_TD = None
if SYS_TESS:
    try:
        out = subprocess.run([SYS_TESS, "--list-langs"], capture_output=True, text=True).stdout
        m = re.search(r'"(.+?)"', out)
        SYS_TD = m.group(1) if m else None
    except Exception:  # noqa: BLE001
        SYS_TD = None
BEST_SRC = os.environ.get("SACHDICH_TESSDATA_BEST") or _isolate.real_path("~/workspace/.tessdata-best")

tmp = tempfile.mkdtemp(prefix="sachdich d12 ")
inst = os.path.join(tmp, "Tải về", "SachDichPro-Windows (5)")
tdir = os.path.join(inst, "tesseract")
os.makedirs(os.path.join(tdir, "tessdata"))
os.makedirs(os.path.join(tdir, "tessdata_best"))
fake_exe = os.path.join(tdir, "tesseract.exe")

# ------------------------------------------------------------------ P1
saved_prefix = os.environ.pop("TESSDATA_PREFIX", None)
with open(fake_exe, "wb") as f:
    f.write(b"")
argv, cwd, env = O.tess_invocation(["-l", "vie", "--psm", "3"], None, fake_exe)
check("P1 tessdata mac dinh = <thu muc exe>/tessdata", cwd == os.path.join(tdir, "tessdata"), str(cwd))
check(
    "P1 argv (tru argv[0]) toan ASCII, co --tessdata-dir .",
    all(a.isascii() for a in argv[1:]) and argv[argv.index("--tessdata-dir") + 1] == ".",
    str(argv),
)
check("P1 anh/ket qua qua stdin/stdout", argv[1:3] == ["stdin", "stdout"], str(argv[:3]))
check("P1 khong TESSDATA_PREFIX trong env con", "TESSDATA_PREFIX" not in env)
os.environ["TESSDATA_PREFIX"] = os.path.join(tdir, "tessdata_best")
argv, cwd, env = O.tess_invocation(["--list-langs"], None, fake_exe, with_io=False)
check(
    "P1 TESSDATA_PREFIX co dau -> dung lam cwd, argv van ASCII",
    cwd == os.path.join(tdir, "tessdata_best") and all(a.isascii() for a in argv[1:]) and "TESSDATA_PREFIX" not in env,
    f"{cwd} {argv}",
)
os.environ.pop("TESSDATA_PREFIX", None)
argv, cwd, env = O.tess_invocation(["x"], os.path.join(tdir, "tessdata_best"), fake_exe)
check("P1 tessdata_dir chi dinh (best) -> cwd = no", cwd == os.path.join(tdir, "tessdata_best"))
os.remove(fake_exe)

# ------------------------------------------------------------------ P3 (real)
real_ok = bool(SYS_TESS and SYS_TD and os.path.isdir(SYS_TD))
if real_ok:
    if os.name == "nt":
        # Windows: tesseract.exe can DLL canh no -> chep ca thu muc (tru tessdata*)
        src_dir = os.path.dirname(os.path.abspath(SYS_TESS))
        for fn in os.listdir(src_dir):
            sp = os.path.join(src_dir, fn)
            if os.path.isfile(sp):
                shutil.copy(sp, os.path.join(tdir, fn))
        exe = os.path.join(tdir, os.path.basename(SYS_TESS))
        # P0 (chi in, khong tinh): tesseract TU tim tessdata o thu muc co dau
        # (cach cu khi khong co --tessdata-dir) - may tat 8.3 se loi.
        os.makedirs(os.path.join(tdir, "tessdata"), exist_ok=True)
        for lg in ("eng",):
            shutil.copy(os.path.join(SYS_TD, f"{lg}.traineddata"), os.path.join(tdir, "tessdata"))
        env0 = {k: v for k, v in os.environ.items() if k != "TESSDATA_PREFIX"}
        p0 = subprocess.run([exe, "--list-langs"], capture_output=True, env=env0)
        print("[INFO] P0 cach cu (tesseract tu tim tessdata canh exe co dau):",
              "rc", p0.returncode, (p0.stdout + p0.stderr).decode("utf-8", "replace")[:200].replace("\n", " | "))
    else:
        exe = os.path.join(tdir, "tesseract")
        shutil.copy(SYS_TESS, exe)
        os.chmod(exe, 0o755)
    for lg in ("eng", "vie", "osd"):
        src = os.path.join(SYS_TD, f"{lg}.traineddata")
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(tdir, "tessdata"))
    have_best = os.path.isfile(os.path.join(BEST_SRC, "eng.traineddata"))
    if have_best:
        shutil.copy(os.path.join(BEST_SRC, "eng.traineddata"), os.path.join(tdir, "tessdata_best"))
    saved_best = os.environ.pop("SACHDICH_TESSDATA_BEST", None)
    O.pytesseract.pytesseract.tesseract_cmd = exe
    try:
        out = O.tess_run(["--list-langs"], None, tesseract_cmd=exe, timeout=60)
        check("P3 --list-langs doc tu tessdata goi kem qua './'", '"./"' in out and "eng" in out, out[:120])
        langs = O.tess_list_langs(exe)
        check("P3 tess_list_langs = eng/osd/vie goi kem", {"eng", "osd", "vie"} <= set(langs), str(langs))
    except Exception as e:  # noqa: BLE001
        check("P3 --list-langs", False, f"{type(e).__name__}: {e}")
    page = _page(LINES)
    try:
        ws = O._tess_words(page, "eng", 6)
        txt = " ".join(w["text"] for w in ws)
        check("P3 OCR that tu thu muc co dau: dung chu", "patient" in txt and "immunology" in txt.lower(), txt[:90])
    except Exception as e:  # noqa: BLE001
        check("P3 OCR that tu thu muc co dau", False, f"{type(e).__name__}: {e}")
    dense = _page(LINES * 4, size=(1700, 2200), px=40)
    try:
        osd = O.tess_osd(dense, exe)
        check("P3 OSD that (osd.traineddata goi kem): Script Latin, Rotate 0", "Script: Latin" in osd and "Rotate: 0" in osd, osd[:160])
        check("P3 osd_rotation trang thang = 0 + detect_script_osd = Latin", imageprep.osd_rotation(dense, exe) == 0 and O.detect_script_osd(dense, exe) == "Latin")
        osd90 = imageprep.osd_rotation(dense.rotate(90, expand=True), exe)
        check("P3 osd_rotation trang xoay 90 -> bao goc khac 0", osd90 in (90, 270), str(osd90))
    except Exception as e:  # noqa: BLE001
        check("P3 OSD that", False, f"{type(e).__name__}: {e}")
    if have_best:
        bd = O.best_tessdata_dir("eng", exe)
        check("P3 best_tessdata_dir tim thay tessdata_best canh exe co dau", bd == os.path.join(tdir, "tessdata_best"), str(bd))
        r = O.ocr_page(page, "en", {"ocr_engine": "tesseract"}, exe)
        check(
            "P3 ocr_page (kiem cheo best) tu thu muc co dau: degraded_layers=0 + dung chu",
            r.get("degraded_layers") == 0 and "immunoglobulins" in r.get("text", ""),
            f"deg={r.get('degraded_layers')} err={r.get('layer_error')} txt={r.get('text','')[:80]!r}",
        )
    else:
        print("[SKIP] P3 best (khong co tessdata_best)")

    # -------------------------------------------------------------- P2
    calls = []
    real_run = subprocess.run

    def spy(cmd, **kw):
        calls.append((list(cmd), kw.get("cwd"), kw.get("input") is not None))
        return real_run(cmd, **kw)

    def no_tmp(*a, **k):
        raise AssertionError("tao file tam trong luc goi tesseract")

    gray = page.convert("L")
    with patch.object(O, "_win_short_path", side_effect=lambda p: p), patch.object(
        subprocess, "run", side_effect=spy
    ), patch.object(tempfile, "NamedTemporaryFile", side_effect=no_tmp), patch.object(
        tempfile, "mkstemp", side_effect=no_tmp
    ):
        err = None
        try:
            O.ocr_tesseract(page, "eng", psm=6, tesseract_cmd=exe, crosscheck=True, gray=gray)
            O.detect_script_osd(page, exe)
            imageprep.osd_rotation(page, exe)
            O._LANG_PROBE_CACHE.clear()
            O._installed_tess_langs()
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
    check("P2 pipeline chay xong khi 8.3 tat (khong file tam)", err is None, str(err))
    tcalls = [c for c in calls if c[0] and os.path.basename(c[0][0]).startswith("tesseract")]
    check("P2 co goi tesseract (OCR + best + OSD + list-langs)", len(tcalls) >= 5, str(len(tcalls)))
    bad = [c[0] for c in tcalls if not all(a.isascii() for a in c[0][1:])]
    check("P2 moi lan goi: argv (tru exe) ASCII", not bad, str(bad[:2]))
    check("P2 moi lan goi: cwd = 1 thu muc tessdata goi kem", all(c[1] and os.path.basename(c[1]).startswith("tessdata") for c in tcalls), str([c[1] for c in tcalls][:3]))
    check(
        "P2 OCR/OSD dua anh qua stdin",
        all(c[2] for c in tcalls if "--list-langs" not in c[0]),
    )
    check("P2 co lan goi OSD (-l osd --psm 0)", any("osd" in c[0] and "0" in c[0] for c in tcalls))

    # -------------------------------------------------------------- P4
    cwd0 = os.getcwd()
    os.chdir(inst)
    try:
        rel = os.path.join("tesseract", os.path.basename(exe))
        a4, c4, _e = O.tess_invocation(["--list-langs"], None, rel, with_io=False)
        check("P4 cmd tuong doi -> argv[0] tuyet doi", os.path.isabs(a4[0]) and os.path.isfile(a4[0]), a4[0])
        out = O.tess_run(["--list-langs"], None, tesseract_cmd=rel, timeout=60)
        check("P4 cmd tuong doi + doi cwd van chay", "eng" in out)
    finally:
        os.chdir(cwd0)

    # -------------------------------------------------------------- P5
    calls5 = []

    def flaky(cmd, **kw):
        calls5.append((list(cmd), kw.get("env"), kw.get("cwd")))
        if len(calls5) == 1:
            return subprocess.CompletedProcess(cmd, 1, b"", b'Error opening data file ./eng.traineddata')
        return real_run(cmd, **kw)

    p5_dir = os.path.join(tdir, "tessdata")
    # Windows + thu muc co dau: TESSDATA_PREFIX cung qua bang ma ANSI nen lan
    # thu lai KHONG the doc duoc (do that tren may user 8.3 tat) - lan thu lai
    # chi co ich o duong dan ASCII; o day chi kiem hanh vi (co thu lai dung 1
    # lan, dung bien) va chi doi doc duoc khi duong dan dung duoc.
    # App dua TESSDATA_PREFIX = ban 8.3 cua thu muc (_win_short_path) khi Windows co ten
    # ngan -> chap nhan ca 2 dang (truoc day test chi chap nhan ban dai -> do sai tren CI).
    p5_readable = os.name != "nt" or p5_dir.isascii() or O._win_short_path(p5_dir).isascii()
    with patch.object(subprocess, "run", side_effect=flaky):
        try:
            d5 = O._tess_tsv_argv(page, "eng", 6, p5_dir)
            ok5 = (
                len(calls5) == 2
                and "--tessdata-dir" not in calls5[1][0]
                and (calls5[1][1] or {}).get("TESSDATA_PREFIX") in (p5_dir, O._win_short_path(p5_dir))
                and "patient" in " ".join(str(w) for w in d5.get("text", []))
            )
            check("P5 loi data file -> tu thu lai qua TESSDATA_PREFIX, doc duoc", ok5, str(len(calls5)))
        except Exception as e:  # noqa: BLE001
            ok5 = (
                not p5_readable
                and len(calls5) == 2
                and "--tessdata-dir" not in calls5[1][0]
                and (calls5[1][1] or {}).get("TESSDATA_PREFIX") in (p5_dir, O._win_short_path(p5_dir))
            )
            check("P5 loi data file -> thu lai 1 lan qua TESSDATA_PREFIX (Windows co dau: van loi, bao ro)", ok5, f"{type(e).__name__}: {e}"[:200])
    calls5.clear()

    def hard_fail(cmd, **kw):
        calls5.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, b"", b"Image too small")

    with patch.object(subprocess, "run", side_effect=hard_fail):
        try:
            O._tess_tsv_argv(page, "eng", 6, os.path.join(tdir, "tessdata"))
            check("P5 loi khac -> raise", False)
        except O.pytesseract.TesseractError:
            check("P5 loi KHONG lien quan tessdata -> bao loi ngay, khong chay lai", len(calls5) == 1, str(len(calls5)))
    if saved_best is not None:
        os.environ["SACHDICH_TESSDATA_BEST"] = saved_best
    O.pytesseract.pytesseract.tesseract_cmd = "tesseract"
else:
    print("[SKIP] P2-P5 (khong co tesseract he thong)")

if saved_prefix is not None:
    os.environ["TESSDATA_PREFIX"] = saved_prefix

# ------------------------------------------------------------------ P6
srcs = {}
for fn in os.listdir(os.path.join(ROOT, "app")):
    if fn.endswith(".py"):
        with open(os.path.join(ROOT, "app", fn), encoding="utf-8") as f:
            srcs[fn] = f.read()
hits = [
    f"{fn}:{m.group(0)}"
    for fn, s in srcs.items()
    for m in re.finditer(r"pytesseract\.(image_to_data|image_to_osd|image_to_string|get_languages|run_and_get_output)\s*\(", s)
]
check("P6 app/ khong con goi pytesseract qua file tam (image_to_*/get_languages)", not hits, str(hits))
check(
    "P6 _tess_tsv_argv khong dung _win_short_path cho --tessdata-dir",
    "_win_short_path(str(tessdata_dir))" not in srcs["ocr_engine.py"],
)

# ------------------------------------------------------------------ P7
class _NoErr:  # pytesseract gia KHONG co TesseractError
    pass


_saved_pt = O.pytesseract
try:
    O.pytesseract = _NoErr()
    e7 = O._tess_error(1, "x")
    check("P7 pytesseract thieu TesseractError -> TesseractRunError (khong AttributeError)", isinstance(e7, O.TesseractRunError) and e7.status == 1)
    O.pytesseract = None
    check("P7 khong co pytesseract -> TesseractRunError", isinstance(O._tess_error(2, "y"), O.TesseractRunError))
finally:
    O.pytesseract = _saved_pt
if _saved_pt is not None:
    check("P7 co pytesseract that -> dung pytesseract.TesseractError", isinstance(O._tess_error(3, "z"), _saved_pt.TesseractError))

# ------------------------------------------------------------------ D5
iss_bad = """[Code]
{ Chay TRUOC [InstallDelete] (xoa {app}\\_internal) - giu du lieu }
procedure X;
begin
end;
"""
_nostr = re.sub(r"'[^']*'", "''", iss_bad)
nested = [c[:60] for c in re.findall(r"\{[^}]*\}", _nostr) if "{" in c[1:]]
check("D5 bo kiem tra long nhau bat dung doan 23:24 (ISCC 6.7.3 loi line 356)", bool(nested), str(nested))
with open(os.path.join(ROOT, "tests", "test_installer.py"), encoding="utf-8") as f:
    ti = f.read()
check("D5 test_installer van giu check 'khong co chu thich { } long nhau'", "khong co chu thich { } long nhau" in ti)

shutil.rmtree(tmp, ignore_errors=True)
print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAILED: " + "; ".join(failed))
sys.exit(1 if failed else 0)
