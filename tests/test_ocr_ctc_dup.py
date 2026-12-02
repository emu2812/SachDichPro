"""Ky tu bi RapidOCR doc LAP 2 lan (kieu CTC) - loi that CI run #37.

Chay: python tests/test_ocr_ctc_dup.py

CI run #37 (2026-11-23, Windows, MS Gothic 5.32): "定期的に血圧" doc thanh
"定期的にに血圧" - 1 hinh chu "に" ra 2 ky tu voi 2 khung hep canh nhau
(517-540 + 540-564, chu day du ~33 px); ban thu hai tin cay 0.998 khong bi
to vang -> loi im lang. Sua: do MUC that giua 2 chu lang gieng; 1 hinh chu
-> bo ban lap + to vang; 2 chu that -> giu nguyen; lung chung -> to vang.

Phan 1 (luon chay, khong can mo hinh): anh tong hop voi khoi muc biet truoc
vi tri, word_result gia lap dung dinh dang RapidOCR (text, score, box).
Phan 2 (can rapidocr + mo hinh): dong chu that cat tu anh CI run #37
(tests/real/ci37_ja_msgothic.png.b64 = PNG 36 KB dang base64 de day len
GitHub nhu file text, giai ma tu log CI) qua ocr_page().
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

import numpy as np  # noqa: E402

from app import ocr_engine as oe  # noqa: E402

HERE = os.path.dirname(__file__)
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


def box(x0, x1, y0=10, y1=55):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def page(inks, w=700, h=70):
    a = np.full((h, w, 3), 255, np.uint8)
    for x0, x1 in inks:
        a[15:50, x0 : x1 + 1] = 0
    return a


FIX = getattr(oe, "fix_ctc_repeats", None)
check("co ham fix_ctc_repeats", FIX is not None)


def run(arr, text, wr):
    if FIX is None:
        return text, wr, 0, set()
    return FIX(arr, text, wr)


# 4 chu thuong o buoc 40 px, rong 33 px (giong dong CI: 高 125-158, 血 163-196)
BASE = [("高", 20), ("血", 60), ("圧", 100), ("の", 140)]


def line(extra_chars, inks_extra, tail_x):
    chars = [(c, 0.99, box(x, x + 33)) for c, x in BASE]
    inks = [(x + 1, x + 31) for _c, x in BASE]
    chars += extra_chars
    inks += inks_extra
    chars.append(("血", 0.99, box(tail_x, tail_x + 33)))
    inks.append((tail_x + 1, tail_x + 31))
    return page(inks), "".join(c[0] for c in chars), chars


# 1) Dung ca CI: 1 hinh chu, 2 khung hep (23 + 24 px), ban sau tin cay cao.
arr, text, wr = line(
    [("に", 0.494, box(181, 204)), ("に", 0.998, box(204, 228))], [(189, 219)], 233
)
t2, w2, nd, fl = run(arr, text, wr)
check("CI FIX-F9 NOGUESS: 1 hinh chu doc 2 lan -> GIU ca 2 + to vang ca 2", nd == 0 and t2 == text and len(fl) == 2, repr(t2))
check("CI: word_result con 2 'に'", [c[0] for c in w2].count("に") == 2, str([c[0] for c in w2]))
kept = [i for i, c in enumerate(w2) if c[0] == "に"]
check("CI: ca 2 ban deu giu, ban 0.998 van tin cay", len(kept) == 2 and float(w2[kept[1]][1]) > 0.9, str(w2))
check("CI: ca 2 ky tu bi to vang", set(kept) <= set(fl) and len(kept) == 2, f"{fl} {kept}")

# 2) Lap THAT ("にに" 2 hinh chu o 2 o): KHONG duoc bo, khong to vang.
arr, text, wr = line(
    [("に", 0.99, box(180, 213)), ("に", 0.99, box(220, 253))], [(181, 211), (221, 251)], 260
)
t2, w2, nd, fl = run(arr, text, wr)
check("lap that 'にに' (2 hinh chu) -> giu nguyen", nd == 0 and t2 == text, repr(t2))
check("lap that 'にに' -> khong to vang oan", not fl, str(fl))

# 3) Lap that nhung chu hep ("しし"): muc ~ 1 buoc + 1 net -> giu.
arr, text, wr = line(
    [("し", 0.99, box(180, 213)), ("し", 0.99, box(220, 253))], [(188, 200), (228, 240)], 260
)
t2, w2, nd, fl = run(arr, text, wr)
check("lap that 'しし' chu hep -> khong bo", nd == 0 and t2 == text, repr(t2))

# 4) Lung chung (muc ~1.4 o chu): chi to vang ca 2, khong bo.
arr, text, wr = line(
    [("に", 0.9, box(180, 205)), ("に", 0.9, box(205, 228))], [(181, 191), (209, 226)], 240
)
t2, w2, nd, fl = run(arr, text, wr)
check("lung chung -> khong bo chu", nd == 0 and t2 == text, repr(t2))
check("lung chung -> to vang ca 2", len(fl) == 2, str(fl))

# 5) Chu so nua khoan '11' hep: KHONG BAO GIO bo (chi co the to vang).
chars = [(c, 0.99, box(x, x + 33)) for c, x in BASE]
digits = [("1", 0.99, box(180, 192)), ("1", 0.99, box(192, 204)), ("0", 0.99, box(204, 223)),
          ("0", 0.99, box(223, 242)), ("m", 0.99, box(242, 264)), ("g", 0.99, box(264, 286))]
arr = page([(x + 1, x + 31) for _c, x in BASE] + [(184, 187), (196, 199), (206, 220), (225, 239),
                                                 (244, 262), (266, 284)])
wr = chars + digits
text = "".join(c[0] for c in wr)
t2, w2, nd, fl = run(arr, text, wr)
check("chu so '1100mg' -> khong bao gio bo ky tu", nd == 0 and t2 == text, repr(t2))

# 6) text va word_result khong khop -> khong dong vao.
arr, text, wr = line(
    [("に", 0.494, box(181, 204)), ("に", 0.998, box(204, 228))], [(189, 219)], 233
)
t2, w2, nd, fl = run(arr, text + "X", wr)
check("text != word_result -> giu nguyen", nd == 0 and t2 == text + "X" and not fl)

# 7) Giu khoang trang trong text khi bo ky tu.
arr, text, wr = line(
    [("に", 0.494, box(181, 204)), ("に", 0.998, box(204, 228))], [(189, 219)], 233
)
t2, w2, nd, fl = run(arr, "高血圧の に に血", wr)
check("FIX-F9 NOGUESS: khong bo ky tu, giu khoang trang + to vang ca 2", nd == 0 and t2 == "高血圧の に に血" and len(fl) == 2, repr(t2))

# --- Phan 2: trang that tu anh CI run #37 (anh day du - cat dong thi det
# thu nho khac va loi khong con tai hien) --------------------------------
crop = os.path.join(HERE, "real", "ci37_ja_msgothic.png.b64")
try:
    import rapidocr  # noqa: F401

    have_rapid = True
except Exception:  # noqa: BLE001
    have_rapid = False
if not have_rapid:
    print("[BO QUA] phan 2: khong co rapidocr")
elif not oe.rapidocr_available():
    # Co thu vien nhung thieu mo hinh (SACHDICH_RAPIDOCR_MODELS chua dat): truoc day
    # roi xuong tesseract jpn va vo RuntimeError -> bao BO QUA ro rang thay vi do gia.
    print("[BO QUA] phan 2: co rapidocr nhung khong tim thay mo hinh (dat SACHDICH_RAPIDOCR_MODELS)")
elif not os.path.exists(crop):
    check("co anh tests/real/ci37_ja_msgothic.png.b64", False)
else:
    from PIL import Image

    from app import config

    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import ci_ocr_check as cc  # noqa: E402

    ref = cc.SAMPLES["ja"]
    opts = dict(config.DEFAULT_SETTINGS)
    opts["ocr_engine"] = "auto"
    import base64
    import io

    with open(crop, "rb") as fh:
        raw = base64.b64decode(b"".join(fh.read().split()))
    res = oe.ocr_page(Image.open(io.BytesIO(raw)).convert("RGB"), "ja", opts, None)
    got = "".join(res["text"].split())
    check("anh CI that: engine rapidocr", res.get("engine") == "rapidocr", str(res.get("engine")))
    check("anh CI that: khong con 'にに'", "にに" not in got, repr(got))
    s = cc.silent_errors_cjk(ref, res, float(opts.get("ocr_min_conf", 60)))
    check("anh CI that: 0 loi im lang", not s, str(s))
    check("anh CI that: doc dung 100%", got == ref, repr(got))

print(f"\nPASSED {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
