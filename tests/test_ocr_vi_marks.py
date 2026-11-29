"""Dau thanh tieng Viet bi MAT IM LANG tren chu co mu/trang/moc (v1.6.6 fix36).

Loi that CI #34/#36 (Windows, Courier New 40px): 'thế' doc thanh 'thê' voi
do tin cay 95-96 o CA 4 cach doc -> loi im lang. Nguyen nhan: net sac dinh
vao dau mu thanh 1 vet muc, Tesseract coi la mu tron. Kiem tra bang MUC:
dau tren chu do duoc phai khop voi dau ma chu doc ra giai thich duoc.

Chay: python tests/test_ocr_vi_marks.py
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import base64
import contextlib
import io
import os
import re
import shutil
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from app import ocr_engine as E  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


def find_font(*names):
    dirs = [
        os.environ.get("SACHDICH_TEST_FONTS", ""),
        "C:/Windows/Fonts",
        _isolate.real_path("~/workspace/winfonts"),
        "/usr/share/fonts/truetype/msttcorefonts",
        "/usr/share/fonts/truetype/liberation",
        "/usr/share/fonts/truetype/dejavu",
    ]
    for n in names:
        for d in dirs:
            p = os.path.join(d, n)
            if d and os.path.isfile(p):
                return p
    return None


TESS = shutil.which("tesseract")
HAS_FLAG = hasattr(E, "flag_unexplained_marks")
check("co ham kiem dau bang muc (flag_unexplained_marks)", HAS_FLAG)

# --- 1. So dau tren ma chu doc ra giai thich duoc ---------------------
if hasattr(E, "_expected_upper_marks"):
    for word, n in {
        "thế": 2,  # mu + sac
        "thê": 1,
        "Liều": 3,  # cham i + mu + huyen
        "người": 2,  # moc dinh than chu -> 0; huyen 1 + cham i 1
        "mức": 1,
        "giới.": 3,  # 2 cham i + sac; dau cham cau o chan dong khong tinh
        "Suy": 0,
        "ăn": 1,
    }.items():
        got = E._expected_upper_marks(word)
        check(f"so dau giai thich duoc: {word!r} = {n}", got == n, f"-> {got}")
else:
    check("co ham _expected_upper_marks", False)

import ci_ocr_check as C  # noqa: E402

REF = C.SAMPLES["vi"]


def drop_tone(w):
    """Bo dau thanh (giu mu/trang/moc) o chu dau tien co dau thanh."""
    import unicodedata

    tones = "\u0301\u0300\u0309\u0303\u0323"
    out, done = [], False
    for ch in w:
        d = unicodedata.normalize("NFD", ch)
        if not done and any(t in d for t in tones):
            ch = unicodedata.normalize("NFC", "".join(x for x in d if x not in tones))
            done = True
        out.append(ch)
    return "".join(out)


# --- 2. Trang sach: tu doc DUNG khong bi bao oan; mat dau -> to vang ---
FONTS = [
    ("cour.ttf",),
    ("arial.ttf",),
    ("times.ttf",),
    ("LiberationMono-Regular.ttf",),
    ("LiberationSans-Regular.ttf",),
    ("LiberationSerif-Regular.ttf",),
    ("DejaVuSans.ttf",),
]
TARGETS = ["thế", "Liều", "người", "giới.", "hưởng", "đến", "khởi", "đầu", "thường"]
if TESS and HAS_FLAG:
    for names in FONTS:
        f = find_font(*names)
        if not f:
            print(f"[SKIP] khong co font {names}")
            continue
        img = C.render_page(REF, f, lang="vi").convert("L")
        words0 = E._tess_words(img, "vie", 3)
        got = [w["text"] for w in words0]
        tag = os.path.basename(f)
        if got != REF.split():
            print(f"[SKIP] {tag}: Tesseract doc khac mau ({len(got)} tu) - khong dung lam mau")
            continue
        ws = [dict(w) for w in words0]
        n = E.flag_unexplained_marks(img, ws, img)
        check(f"{tag}: trang doc dung -> 0 bao oan", n == 0, f"-> {[w['text'] for w in ws if w.get('mark_flag')]}")
        for t in TARGETS:
            ws = [dict(w) for w in words0]
            i = got.index(t)
            ws[i]["text"] = drop_tone(t)
            ws[i]["conf"] = 96.0
            E.flag_unexplained_marks(img, ws, img)
            check(
                f"{tag}: '{t}' doc mat dau thanh '{ws[i]['text']}' -> to vang",
                ws[i].get("mark_flag") and ws[i]["conf"] <= E.CROSSCHECK_FLAG_CONF,
                f"-> {ws[i].get('mark_flag')} conf={ws[i]['conf']}",
            )
            others = [w["text"] for j, w in enumerate(ws) if j != i and w.get("mark_flag")]
            check(f"{tag}: '{t}' - khong lan sang tu khac", not others, f"-> {others}")
else:
    print("[SKIP] trang sach: khong co tesseract" if not TESS else "")


# --- 3. Toan bo ocr_page: net sac GHEP vao mu tren Courier New (dung loi CI) ---
def merged_acute(img, dx, dy, lvl):
    a = np.asarray(img.convert("L")).copy()
    w = [x for x in E._tess_words(img.convert("L"), "vie", 3) if x["text"] == "thế"][0]
    x0, y0, x1, _ = w["bbox"]
    ey0 = y0 - 20
    blob = a[ey0 : y0 + 12, x0:x1] < 128
    ys, xs = np.nonzero(blob)
    top, mx = ys.min(), np.median(xs)
    acute = [(yy, xx) for yy, xx in zip(ys, xs) if yy <= top + 5 and xx >= mx - 1]
    for yy, xx in acute:
        a[ey0 + yy, x0 + xx] = 255
    for yy, xx in acute:
        a[ey0 + yy + dy, x0 + xx + dx] = min(a[ey0 + yy + dy, x0 + xx + dx], lvl)
    return Image.fromarray(a)


COUR = find_font("cour.ttf")
if TESS and COUR:
    from app import config

    opts = dict(config.DEFAULT_SETTINGS)
    opts["ocr_engine"] = "tesseract"
    base = C.render_page(REF, COUR, lang="vi")
    k = REF.split().index("thế")
    last = None
    for dx, dy, lvl in [(-2, 3, 0), (-1, 3, 60), (-3, 4, 0)]:
        img = merged_acute(base, dx, dy, lvl).convert("RGB")
        res = E.ocr_page(img, "vi", opts, TESS)
        rd = res["text"].split()
        rd = rd[k] if len(rd) == len(REF.split()) else "(lech so tu)"
        sil = C.silent_errors(REF, res)
        check(
            f"Courier ghep sac vao mu dx={dx} dy={dy} muc={lvl}: doc '{rd}' -> 0 loi im lang",
            not sil,
            f"-> {sil}",
        )
        last = (img, res)

    # --- 4. Chan doan CI: font + tung cach doc + anh PNG giai lai duoc ---
    if hasattr(C, "font_name_info") and hasattr(C, "diagnose_cell"):
        info = C.font_name_info(COUR, 0)
        check("chan doan: doc bang ten font", info.get("ten") == "Courier New" and info.get("ban"), f"-> {info}")
        img, res = last
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            C.diagnose_cell(img, REF, "vi", opts, TESS, res)
        out = buf.getvalue()
        check("chan doan: in tu sai", "tu sai: 'thế'" in out, out[:300])
        check("chan doan: in tung cach doc", all(v in out for v in ("xam+tot", "nhiphan+tot", "xam+nhanh")), out[:300])
        m = re.search(r"===BAT DAU ANH PNG BASE64 \((\d+) byte\)===\n(.*?)\n\s*===HET ANH PNG BASE64===", out, re.S)
        ok = False
        if m:
            raw = base64.b64decode("".join(m.group(2).split()))
            dec = np.asarray(Image.open(io.BytesIO(raw)))
            ok = len(raw) == int(m.group(1)) and (dec == np.asarray(img.convert("L"))).all()
        check("chan doan: anh PNG base64 giai lai dung tung diem anh", ok)
        check("chan doan: log <= 150 KB", len(out.encode()) <= 150_000, f"-> {len(out.encode())}")
    else:
        check("chan doan CI co font_name_info + diagnose_cell", False)
else:
    print("[SKIP] ocr_page Courier: khong co tesseract hoac Courier New")

print(f"\n[TONG KET] {PASS} pass, {FAIL} fail, tong cong {PASS + FAIL}.")
sys.exit(1 if FAIL else 0)
