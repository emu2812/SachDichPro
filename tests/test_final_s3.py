"""fix45 final S3 - hoi quy OCR CJK + ve sinh bo test + du lieu ca nhan.

  C  Tesseract chi_sim doc tieu de CJK chu to (62 px @300 dpi) "蛋白" -> "蛋日"
     va bo "图" dau dong chu thich - IM LANG. Sua: _reread_cjk_lines doc lai
     CA DONG o co chu chuan (2 cach doc doc lap phai KHOP) + _cjk_line_ink_span
     (khung cat toi het muc thuc cua dong). Moi chu khac ban cu -> to vang.
     Khong xac nhan duoc -> to vang ca dong chu to. KHONG BAO GIO im lang.
  L  log_event INFO E-OCR-02 (lop chay THANH CONG) khong duoc tinh la
     "degraded_layers" (truoc: deg=2, CLI selftest rc=1 du khong lop nao loi).
  H  ve sinh test: moi tests/test_*.py tu cau hinh stdout UTF-8 truoc khi in
     (Windows cp1252); test_installer tim pwsh theo HOME THAT (sau _isolate).
  P  khong con du lieu ca nhan / ten tac gia sach that trong cay public
     (so bang SHA-256 - file nay KHONG chua ten that).

Chay: python tests/test_final_s3.py  (phan C-real can tesseract + chi_sim;
thieu thi SKIP co ghi ro, khong tinh la dat).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import ast  # noqa: E402
import base64  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

import _isolate  # noqa: E402,F401  cach ly HOME/du lieu/mang + UTF-8

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from app import ocr_engine as OE  # noqa: E402

passed, failed, skipped = [], [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(("[OK] " if ok else "[FAIL] ") + name + (f"  {detail}" if detail and not ok else ""))


def skip(name, why):
    skipped.append(name)
    print(f"[SKIP] {name} - {why}")


# Code cu (truoc S3) khong co 2 ham -> FAIL ro rang roi chay tiep (de chung
# minh test bat duoc loi o code cu, ke ca phan C-real).
for _fn, _stub in (
    ("_cjk_line_ink_span", lambda d, x0, x1, h, b: (x0, x1)),
    ("_reread_cjk_lines", lambda img, gray, words, *a, **k: (words, 0, 0)),
):
    if not hasattr(OE, _fn):
        check(f"C0 app.ocr_engine co ham {_fn}", False)
        setattr(OE, _fn, _stub)
if not hasattr(OE, "CJK_SPAN_MAX"):
    OE.CJK_SPAN_MAX, OE.CJK_GLYPH_TARGET = 3.0, 36

# ------------------------------------------------------------ C1 ink span
def _band(width, h, glyphs):
    a = np.zeros((h, width), dtype=bool)
    for g0, g1 in glyphs:
        a[2 : h - 2, g0:g1] = True
    return a


h = 39
# Dung so do that syn_cjk_zh: "图" 253..288, tu dau doc duoc "3.1" tu 302.
d = _band(1200, h, [(253, 288), (302, 356), (386, 824)])
x0, x1 = OE._cjk_line_ink_span(d, 302, 824, h, [])
check("C1 khung dong noi toi chu bi bo sot dau dong (khe 14 px < 0.8h)", x0 == 253 and x1 == 824, f"{x0},{x1}")
# Cot ben canh cach > 0.8h -> khong noi.
d = _band(1600, h, [(100, 200), (300, 800), (1000, 1100)])
x0, x1 = OE._cjk_line_ink_span(d, 300, 800, h, [])
check("C1 khe trang > 0.8h (cot ben canh) -> KHONG noi", (x0, x1) == (300, 800), f"{x0},{x1}")
# Tu cua dong khac nam ngang hang -> chan, ke ca khi sat.
d = _band(1600, h, [(270, 295), (300, 800)])
x0, x1 = OE._cjk_line_ink_span(d, 300, 800, h, [(260, 296)])
check("C1 khong vuot qua tu cua dong khac ngang hang", x0 >= 296, f"{x0}")
# Gioi han CJK_SPAN_MAX x h.
d = _band(3000, h, [(i, i + 20) for i in range(0, 3000, 30)])
x0, x1 = OE._cjk_line_ink_span(d, 1500, 1520, h, [])
lim = int(OE.CJK_SPAN_MAX * h)
check("C1 noi toi da CJK_SPAN_MAX x h moi phia", 1500 - x0 <= lim and x1 - 1520 <= lim, f"{x0},{x1}")
# Hat nhieu 1 diem khong lam noi.
d = _band(1200, h, [(302, 824)])
d[5, 260] = True
x0, _ = OE._cjk_line_ink_span(d, 302, 824, h, [])
check("C1 hat nhieu 1 diem khong lam noi khung", x0 == 302, f"{x0}")


# ------------------------------------------------------------ C2 reread logic (mock)
def _w(t, x0, x1, y0=100, y1=162, conf=90.0, key=(1, 1, 1), **kw):
    d = {"text": t, "conf": conf, "bbox": (x0, y0, x1, y1), "key": key}
    d.update(kw)
    return d


def _run_reread(words, reads, img=None):
    calls = []
    orig = OE._tess_words

    def fake(im, lang, psm, td=None):
        calls.append((im.size, psm, td))
        r = reads[min(len(calls) - 1, len(reads) - 1)]
        if isinstance(r, Exception):
            raise r
        out, x = [], 40  # trong vung chu (sau le trang tong hop)
        for t in r:
            out.append({"text": t, "conf": 91.0, "bbox": (x, 40, x + 30, 76), "key": (9, 9, 9)})
            x += 32
        return out

    OE._tess_words = fake
    try:
        im = img or Image.new("L", (1200, 400), 255)
        return OE._reread_cjk_lines(im, None, [dict(w) for w in words], "chi_sim", "/best"), calls
    finally:
        OE._tess_words = orig


big = [_w("第", 250, 312), _w("三章", 340, 450), _w("免疫", 470, 620), _w("球", 620, 660), _w("日", 740, 790)]
(res, nfix, nflag), calls = _run_reread(big, [["第三章免疫球蛋白"], ["第三章免疫球蛋白"]])
txt = "".join(w["text"] for w in res)
fl = [w for w in res if "crosscheck" in w]
check("C2 dong chu to, 2 cach doc KHOP -> thay bang ban dung", txt == "第三章免疫球蛋白" and nfix == 1, txt)
check(
    "C2 chu khac ban cu -> TO VANG (1 <= conf <= nguong) + ghi ly do",
    fl and all(1.0 <= w["conf"] <= OE.CROSSCHECK_FLAG_CONF for w in fl),
    str([(w["text"], w["conf"]) for w in res]),
)
check("C2 doc lai PSM 7, co chu chuan (thu nho ve ~36 px), dung 2 mo hinh", calls and all(c[1] == 7 for c in calls)
      and calls[0][0][1] < (62 + 2 * 7) + 2 * OE.CJK_GLYPH_TARGET and {c[2] for c in calls} == {None, "/best"}, str(calls))
bb = [w["bbox"] for w in res]
check("C2 toa do chu moi quy doi ve anh goc (nam trong dong cu)",
      all(200 <= b[0] <= 800 and 60 <= b[1] <= 200 for b in bb), str(bb))

(res, nfix, nflag), calls = _run_reread(
    big, [["第三章免疫球蛋白"], ["第三章免疫球息白"], ["第三章免疫球委白"], ["第三章免疫球蛋日"]]
)
check("C2 2 cach doc khong khop o co chuan -> thu them co thu 2 (CJK_GLYPH_TARGET2)",
      len(calls) == 4 and calls[2][0][1] < calls[0][0][1], str(calls))
check("C2 dong chu to, ca 2 co deu KHONG khop -> giu ban cu + TO VANG CA DONG",
      "".join(w["text"] for w in res) == "第三章免疫球日" and nflag == 1
      and all("crosscheck" in w and 1.0 <= w["conf"] <= OE.CROSSCHECK_FLAG_CONF for w in res),
      str([(w["text"], w["conf"]) for w in res]))

(res, nfix, nflag), _ = _run_reread(big, [["第三章"], ["第三章"]])
check("C2 ban doc lai IT chu hon -> KHONG thay (khong lam mat chu), dong to van to vang",
      "".join(w["text"] for w in res) == "第三章免疫球日" and nfix == 0 and nflag == 1)

(res, nfix, nflag), _ = _run_reread(big, [RuntimeError("tesseract chet")])
check("C2 Tesseract loi khi doc lai -> giu ban cu, dong to TO VANG (khong im lang)",
      "".join(w["text"] for w in res) == "第三章免疫球日" and nflag == 1
      and all("crosscheck" in w for w in res))

small = [_w("抗体", 100, 180, 100, 139), _w("是", 180, 220, 100, 139)]
(res, nfix, nflag), calls = _run_reread(small, [["x"]])
check("C2 dong co chu thuong, tin cay cao -> KHONG doc lai, khong doi", calls == [] and res == small)

(res, nfix, nflag), _ = _run_reread(big, [["第三章免疫球日"], ["第三章免疫球日"]])
check("C2 dong to, 2 cach doc xac nhan dung ban cu -> khong to vang them", nflag == 0 and nfix == 0
      and not any("crosscheck" in w for w in res))

latin = [_w("Hello", 100, 300)]
r2 = OE._reread_cjk_lines(Image.new("L", (400, 300), 255), None, [dict(w) for w in latin], "eng", None)
check("C2 khong phai CJK -> khong lam gi", r2 == (latin, 0, 0))

# ------------------------------------------------------------ L degraded_layers
OE._LAYER_FAILS.n = 0
OE._LAYER_FAILS.first = None
OE.log_event("INFO", "E-OCR-02", "lop chay thanh cong (thong tin)")
check("L log_event INFO E-OCR-02 KHONG tinh la lop loi", getattr(OE._LAYER_FAILS, "n", 0) == 0
      and OE._LAYER_FAILS.first is None)
OE.log_event("WARNING", "E-OCR-02", "lop loi that")
check("L log_event WARNING E-OCR-02 VAN tinh la lop loi (khong giau loi)", OE._LAYER_FAILS.n == 1
      and OE._LAYER_FAILS.first == "lop loi that")
OE._LAYER_FAILS.n = 0
OE._LAYER_FAILS.first = None
src_oe = open(os.path.join(ROOT, "app", "ocr_engine.py"), encoding="utf-8").read()
m = re.search(r"def _reread_cjk_lines.*?\n(?=def )", src_oe, re.S)
check("L log doc lai dong CJK khong chua noi dung tai lieu (chi so dem)",
      m and "old_core!r" not in m.group(0) and "cores[0]!r" not in m.group(0))

# ------------------------------------------------------------ C-real (Tesseract that)
# 2 anh cat tu trang scan syn_cjk_zh 300 dpi (S3/probe/fixture_a.png = xam goc,
# fixture_q.png = cung anh luong tu 16 muc xam). Code cu: fixture_q ra
# "第三章免疫球蛋日" KHONG to vang (loi im lang), mat "图" (S3/probe/measure_s3old.log).
GT = "第三章免疫球蛋白" + "图3.1浆细胞分泌抗体的示意图"
FXS = [os.path.join(HERE, "real", n) for n in ("s3_cjk_title_caption.png.b64", "s3_cjk_title_caption_q16.png.b64")]
have_tess = shutil.which("tesseract") is not None
langs = ""
if have_tess:
    try:
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=60).stdout
    except Exception as e:  # noqa: BLE001
        langs = f"err {e}"


def _silent_errors(blocks, low):
    """So voi GT: tra list loi KHONG duoc to vang (thay/them: moi chu sai phai
    nam trong tu to vang; mat chu: chu ngay canh phai to vang)."""
    import difflib

    out_t = "".join(b["text"].replace(" ", "") for b in blocks)
    flagged = "".join(w["text"] for b in blocks for w in b.get("words", []) if w["text"] in low)
    bad = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=GT, b=out_t, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        seg = out_t[j1:j2]
        if tag == "delete":
            ok = any(c in flagged for c in out_t[max(0, j1 - 1) : j1 + 1])
        else:
            ok = bool(seg) and all(c in flagged for c in seg)
        if not ok:
            bad.append((tag, GT[i1:i2], seg))
    return bad, out_t


for FX in FXS:
    nm = os.path.basename(FX)
    if not os.path.isfile(FX):
        check(f"C-real co anh tests/real/{nm}", False)
        continue
    if not have_tess or "chi_sim" not in langs.split():
        skip(f"C-real {nm}", "khong co tesseract + chi_sim")
        continue
    with open(FX, "rb") as fh:
        img = Image.open(io.BytesIO(base64.b64decode(b"".join(fh.read().split())))).convert("RGB")
    r = OE.ocr_page(img, "zh-CN", {"ocr_engine": "tesseract"}, None)
    low = set(r.get("low_conf_words", []))
    bad, out_t = _silent_errors(r.get("blocks", []), low)
    print(f"     {nm}: doc that={out_t!r} to_vang={sorted(low)} deg={r.get('degraded_layers')}")
    check(f"C-real {nm}: moi chu doc sai deu TO VANG (khong loi im lang: 蛋白->蛋日, mat 图)", not bad, str(bad))
    check(f"C-real {nm}: degraded_layers == 0 (khong lop nao loi)", r.get("degraded_layers") == 0,
          f"deg={r.get('degraded_layers')} err={r.get('layer_error')}")
    # Doc DUNG 100% chi doi khi co tessdata_best (ban dong goi luon co - xem
    # best_tessdata_dir); khong co best: chu sai/mat van phai TO VANG (o tren).
    if nm == "s3_cjk_title_caption.png.b64" and OE.best_tessdata_dir("chi_sim"):
        check("C-real anh xam goc: tieu de doc DUNG '免疫球蛋白' + chu thich co '图' dau dong",
              out_t.startswith("第三章免疫球蛋白") and "图3.1" in out_t, out_t)

# ------------------------------------------------------------ M tu bi doc DINH (bia)
# Bia that cover_300 (S1 bench): "ANNA M.J.K." -> luot chinh doc "ANNAM.J.K."
# (1 tu, conf 90), view kia doc 2 tu -> IoU < 0.5 -> code cu giu tu dinh,
# KHONG to vang (S3/probe/cover_band_measure.log).
if not hasattr(OE, "fix_merged_words"):
    check("M0 app.ocr_engine co ham fix_merged_words", False)
    OE.fix_merged_words = lambda words, views, *a, **k: (words, 0)
    OE.MERGED_WORD_GAP_MIN = 0.25


def _w(t, x0, x1, conf=90.0, y0=571, y1=599):
    return {"text": t, "conf": conf, "bbox": (x0, y0, x1, y1), "key": (1, 1, 1)}


prim = [_w("OKAFOR", 1100, 1300), _w("ANNAM.J.K.", 1328, 1500), _w("VERHOEVEN", 1512, 1698, 91.0)]
view = [_w("ANNA", 1328, 1411, 79.0, 572, 594), _w("M.J.K.", 1420, 1500, 79.0, 571, 593)]
res, n = OE.fix_merged_words([dict(w) for w in prim], [view])
check("M1 tu dinh 'ANNAM.J.K.' + view doc 2 tu, khe 9px/22px >= nguong -> tach 'ANNA' 'M.J.K.'",
      [w["text"] for w in res] == ["OKAFOR", "ANNA", "M.J.K.", "VERHOEVEN"] and n == 1, str(res))
check("M1 2 manh moi TO VANG (1 <= conf <= 40), tu khac giu nguyen conf",
      all(1.0 <= w["conf"] <= OE.CROSSCHECK_FLAG_CONF for w in res[1:3])
      and res[0]["conf"] == 90.0 and res[3]["conf"] == 91.0, str(res))
narrow = [_w("ANNA", 1328, 1411, 79.0, 572, 594), _w("M.J.K.", 1413, 1500, 79.0, 571, 593)]
res, n = OE.fix_merged_words([dict(w) for w in prim], [narrow])
check("M2 khe hep (2px < 0.25 chu) -> GIU tu nhung TO VANG (bat dong ranh gioi tu)",
      [w["text"] for w in res] == ["OKAFOR", "ANNAM.J.K.", "VERHOEVEN"]
      and 1.0 <= res[1]["conf"] <= OE.CROSSCHECK_FLAG_CONF, str(res))
res, n = OE.fix_merged_words([dict(w) for w in prim], [[_w("ANNA", 1328, 1411), _w("MJK", 1420, 1500)]])
check("M3 cac manh ghep KHONG bang tu chinh -> khong dung (de vote/crosscheck xu)",
      [w["text"] for w in res] == ["OKAFOR", "ANNAM.J.K.", "VERHOEVEN"] and n == 0, str(res))
res, n = OE.fix_merged_words([dict(w) for w in prim], [[dict(w) for w in prim]])
check("M4 view doc giong het -> khong doi gi", res == prim and n == 0)

FXC = os.path.join(HERE, "real", "s3_cover_author_line.png.b64")
if not os.path.isfile(FXC):
    check("M-real co anh tests/real/s3_cover_author_line.png.b64", False)
elif not have_tess or "eng" not in langs.split():
    skip("M-real bia that", "khong co tesseract + eng")
else:
    with open(FXC, "rb") as fh:
        img = Image.open(io.BytesIO(base64.b64decode(b"".join(fh.read().split())))).convert("RGB")
    r = OE.ocr_page(img, "en", {"ocr_engine": "tesseract"}, None)
    low = set(r.get("low_conf_words", []))
    line = [b for b in r.get("blocks", []) if "VERHOEVEN" in b["text"]]
    words = [w["text"] for b in line for w in b.get("words", [])]
    print(f"     bia that: {[b['text'] for b in line]} to_vang={sorted(low)} deg={r.get('degraded_layers')}")
    ok_read = "ANNA" in words and "M.J.K." in words
    junk = [t for t in words if t.replace(".", "").isalpha() and "ANNAM" in t]
    check("M-real dong tac gia doc DUNG 'ANNA M.J.K.' hoac tu dinh duoc TO VANG (khong rac im lang)",
          (ok_read or all(t in low for t in junk)) and not (junk and not all(t in low for t in junk)),
          f"{words} low={sorted(low)}")
    check("M-real ten khac tren dong giu dung (HELEN R. MARSH | DAVID P. OKAFOR)",
          all(t in words for t in ("HELEN", "MARSH", "DAVID", "OKAFOR", "VERHOEVEN")), str(words))
    check("M-real degraded_layers == 0", r.get("degraded_layers") == 0, str(r.get("layer_error")))

# ------------------------------------------------------------ H hygiene
bad_stdio = []
for f in sorted(os.listdir(HERE)):
    if not (f.startswith("test_") and f.endswith(".py")):
        continue
    src = open(os.path.join(HERE, f), encoding="utf-8").read()
    tree = ast.parse(src)
    guard = first_out = None
    for n in tree.body:
        seg = ast.get_source_segment(src, n) or ""
        is_guard = ("_isolate" in seg and isinstance(n, (ast.Import, ast.Try))) or (
            "reconfigure" in seg and not isinstance(n, (ast.FunctionDef, ast.ClassDef))
        )
        if guard is None and is_guard:
            guard = n.lineno
        if first_out is None and not isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)) and (
            "print(" in seg or "stdout.write" in seg
        ):
            first_out = n.lineno
    if guard is None or (first_out is not None and first_out < guard):
        bad_stdio.append(f"{f}:guard={guard},out={first_out}")
check("H moi tests/test_*.py cau hinh stdout UTF-8 (_isolate/reconfigure) TRUOC lenh in dau tien",
      not bad_stdio, str(bad_stdio))
p = subprocess.run(
    [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import _isolate; print('Tiếng Việt 蛋白 — ✓')", HERE],
    capture_output=True, env=dict(os.environ, PYTHONIOENCODING="cp1252"), timeout=120,
)
check("H _isolate: in tieng Viet/CJK duoi PYTHONIOENCODING=cp1252 khong UnicodeEncodeError",
      p.returncode == 0 and "Tiếng Việt 蛋白".encode() in p.stdout, p.stderr.decode("utf-8", "replace")[-300:])
src_inst = open(os.path.join(HERE, "test_installer.py"), encoding="utf-8").read()
fp = re.search(r"def find_pwsh\(\):.*?\n\n", src_inst, re.S)
check("H test_installer tim pwsh theo HOME THAT (khong Path.home() sau _isolate)",
      fp and "Path.home()" not in fp.group(0) and "real_path" in fp.group(0))

# ------------------------------------------------------------ P personal data
# SHA-256 (chu thuong) cua cac token KHONG duoc xuat hien trong cay public: ten
# tac gia/nha xuat ban cua sach that nguoi dung dua thu, ten may, dia chi mang
# rieng. File nay chi giu bam, khong giu ten.
_BANNED = {
    "7b2c852b2a2d5eea5715807a4681cf4329a0fdcb6447a198e3c183c2874125e3",
    "08c745cc0ae203d1c0231fe4d0660128bfc56dd40dcd054a01c064af418552ef",
    "ced017b56d0194a1bf13a9d0e5edbc78e26286fb154df0397248c01c2ffbf932",
    "362c80c2941943677b42290626ec1c7ece3cffb7b99e066a220ace2cbeec32e3",
    "1237d3c52dbcb5d486166c05d2bd298d9d24ab77c9b28b123f67bf80ac5e2819",
    "b4129197700d16cb3fa67921732bb2eaa63b5eb0974a608d3d0dc4877a24a773",
    "afccebbff0267b8999bc0a6cbf9d3a2b7346e0344f71ee11c99ea90d481589f7",
    "cb9d06ea3bd1dd485a65db1d810675e518402d534dce5de8c8b6a6130de90d73",
}
_BANNED_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+)\b")
_TOKEN_SHA = {}


def _sha(t):
    if t not in _TOKEN_SHA:
        _TOKEN_SHA[t] = hashlib.sha256(t.encode("utf-8")).hexdigest()
    return _TOKEN_SHA[t]


hits = []
scan_dirs = ["app", "tests", "scripts", "docs", "installer"]
skip_files = {"vinai_shared_vocabulary.json", "en_lexicon.py", os.path.basename(__file__)}
for dname in scan_dirs:
    for dp, _dn, fns in os.walk(os.path.join(ROOT, dname)):
        if "__pycache__" in dp:
            continue
        for fn in fns:
            if fn in skip_files or fn.endswith((".b64", ".pdf", ".png", ".onnx", ".pyc", ".before")):
                continue
            fpath = os.path.join(dp, fn)
            try:
                txt = open(fpath, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            for ln, line in enumerate(txt.splitlines(), 1):
                if _BANNED_RE.search(line):
                    hits.append(f"{os.path.relpath(fpath, ROOT)}:{ln}")
                    continue
                for tok in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", line):
                    if _sha(tok.lower()) in _BANNED:
                        hits.append(f"{os.path.relpath(fpath, ROOT)}:{ln}")
                        break
check("P khong con ten that / dia chi mang rieng trong cay public (so bam)", not hits, str(hits[:20]))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}" + (f"  (SKIP {len(skipped)})" if skipped else ""))
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
