"""Hoi quy 2 loi OCR tim ra khi do tren trang "xau" (v1.6.6, 2026-11-22).

1. Thu tu doc: trang 1 cot, moi dong rong >= 60% trang bi coi la tieu de
   va doc truoc -> dong cuoi ngan cua moi doan bi don xuong cuoi trang
   (CER 31.9% tren trang tieng Anh SACH chi vi sai thu tu).
2. Vet o / nen khong deu: ban exe khong co OpenCV -> buoc xoa bong la
   no-op, Otsu toan cuc xoa mat ca doan chu nam tren vet o (CER 50-88%).

Phan 1 va phan thuat toan cua phan 2 khong can Tesseract. Phan OCR that
tu bo qua neu may khong co tesseract.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from app import layout  # noqa: E402
from app.pdf_translate import sort_blocks  # noqa: E402

N = {"ok": 0, "fail": 0}


def check(name, cond, info=""):
    N["ok" if cond else "fail"] += 1
    print(("[OK] " if cond else "[FAIL] ") + name + (f"  {info}" if info and not cond else ""))


# ---------------------------------------------------------------- 1. thu tu doc
one_col = [  # 3 doan, moi doan 1 dong day + 1 dong cuoi ngan (bbox that do Tesseract tra)
    {"text": "P1 full", "bbox": (232, 309, 2070, 351)},
    {"text": "P2 full", "bbox": (231, 522, 2241, 564)},
    {"text": "P3 full", "bbox": (232, 735, 2220, 777)},
    {"text": "P1 tail", "bbox": (231, 380, 978, 422)},
    {"text": "P2 tail", "bbox": (232, 593, 674, 635)},
    {"text": "P3 tail", "bbox": (232, 806, 896, 848)},
]
want = ["P1 full", "P1 tail", "P2 full", "P2 tail", "P3 full", "P3 tail"]
got = [b["text"] for b in layout.sort_reading_order(one_col, [(0, 2480)], 2480, 3508)]
check("OCR 1 cot: dong cuoi doan o dung cho", got == want, str(got))
got = [b["text"] for b in layout.sort_reading_order(one_col, [], 2480, 3508)]
check("OCR khong co cot: tren xuong duoi", got == want, str(got))
pdf = [dict(b, bbox=tuple(v / 4.17 for v in b["bbox"])) for b in one_col]
got = [b["text"] for b in sort_blocks(pdf, 595, 842)]
check("PDF chu 1 cot: doan rong khong bi keo len truoc doan hep", got == want, str(got))

# 2 cot co tieu de GIUA trang: phan tren 2 cot -> tieu de -> phan duoi 2 cot
mid = [
    {"text": "Title", "bbox": (40, 30, 555, 50)},
    {"text": "L1", "bbox": (40, 80, 280, 95)},
    {"text": "R1", "bbox": (310, 80, 555, 95)},
    {"text": "L2", "bbox": (40, 100, 280, 115)},
    {"text": "R2", "bbox": (310, 100, 555, 115)},
    {"text": "Mid heading spanning", "bbox": (40, 400, 555, 420)},
    {"text": "L3", "bbox": (40, 450, 280, 465)},
    {"text": "R3", "bbox": (310, 450, 555, 465)},
]
got = [b["text"] for b in layout.sort_reading_order(mid, [(0, 290), (290, 595)], 595, 842)]
check(
    "2 cot + tieu de giua trang: doc theo dai ngang",
    got == ["Title", "L1", "L2", "R1", "R2", "Mid heading spanning", "L3", "R3"],
    str(got),
)

# ---------------------------------------------------------------- 1b. bo phieu nhieu cach doc
from app.ocr_engine import vote_words  # noqa: E402


def _w(t, c, x=0):
    return {"text": t, "conf": c, "bbox": (x, 0, x + 50, 20)}


# Ca that 2026-11-22: "kali" - nhi phan/nhanh "kalli", xam/tot "kali",
# nhi phan/tot "kali", xam/nhanh "kalli" -> trong so 1.5 cho xam/tot thang.
out, n = vote_words(
    [_w("kalli", 34)],
    [[_w("kali", 66)], [_w("kali", 71)], [_w("kalli", 56)]],
    weights=[1.5, 1.0, 1.0],
)
check("bo phieu: kali thang kalli (trong so)", out[0]["text"] == "kali", str(out))
check("bo phieu: tu lech bi to vang", out[0]["conf"] <= 40 and n == 1, str(out))
# Trang mo: 2 view nhi phan nham "thế", 2 view xam doc dung "thể"
out, _ = vote_words(
    [_w("thế", 80)],
    [[_w("thể", 70)], [_w("thế", 85)], [_w("thể", 60)]],
    weights=[1.5, 1.0, 1.0],
)
# PREP-7 (1.6.8): luat user 2026-12-02 06:41 - ban doc chinh tin cay >= VOTE_KEEP_PRIMARY_CONF (70) va KHONG
# view nao (cach doc KHAC) tin cay bang/hon no -> GIU ban doc chinh "thế" + TO VANG (khong de 2 view yeu thang).
# Truoc day test doi "thể" (truoc FIX-F9) -> FAIL ca 1.6.7 lan 1.6.8 du app dung luat.
check("bo phieu: ban chinh tin cay 80 > moi cach doc khac -> GIU 'thế' (luat giu ban chinh)",
      out[0]["text"] == "thế", str(out))
check("bo phieu: giu ban chinh nhung TO VANG (conf <= 40) + ghi cach doc khac 'thể'",
      out[0]["conf"] <= 40 and "thể" in (out[0].get("crosscheck") or ()), str(out))
# Vote van DOI chu khi co 1 view doc KHAC tin cay hon ban chinh: "thế" 72 vs "thể" 90 -> "thể" (van vang)
out, _ = vote_words(
    [_w("thế", 72)],
    [[_w("thể", 90)], [_w("thế", 60)], [_w("thể", 75)]],
    weights=[1.5, 1.0, 1.0],
)
check("bo phieu: view doc khac tin cay hon (90 > 72) -> 'thể' thang", out[0]["text"] == "thể", str(out))
check("bo phieu: chu bi doi luon to vang (conf <= 40)", out[0]["conf"] <= 40, str(out))
# Ca that 2026-11-22 (fr, Sans): "mmol/L." 90 + 89 vs "mmol//L." 69 (x1.5) + 58
out, _ = vote_words(
    [_w("mmol/L.", 90)],
    [[_w("mmol//L.", 69)], [_w("mmol//L.", 58)], [_w("mmol/L.", 89)]],
    weights=[1.5, 1.0, 1.0],
)
check("bo phieu: mmol/L. (tin cay cao) thang mmol//L.", out[0]["text"] == "mmol/L.", str(out))
# Tat ca dong y -> khong to vang, giu conf
out, n = vote_words([_w("máu", 96)], [[_w("máu", 96)], [_w("máu", 95)]])
check("bo phieu: dong y -> khong to vang", out[0]["conf"] == 96 and n == 0, str(out))
# Tu rac chi co o view phu khong duoc them vao
out, _ = vote_words([_w("Suy", 90)], [[_w("Suy", 90), _w("wnyorit", 30, 900)]])
check("bo phieu: chu rac chi o view phu bi bo", [w["text"] for w in out] == ["Suy"], str(out))

# ---------------------------------------------------------------- 1c. trang qua mo -> to vang dau hoi/sac/nga
from PIL import Image as _Im  # noqa: E402
from PIL import ImageFilter as _IF

from app.ocr_engine import BLUR_SHARPNESS_THRESHOLD, flag_ambiguous_tones, page_sharpness  # noqa: E402

_blk = [{"words": [_w("thế", 97), _w("khuấn", 85, 60), _w("máu", 96, 120), _w("mg", 96, 180)]}]
_fl = flag_ambiguous_tones(_blk)
check(
    "to vang dau: thế + khuấn + máu (dau sac) bi to vang", _fl == ["thế", "khuấn", "máu"], str(_fl)
)
check("to vang dau: chu khong co dau hoi/sac/nga giu nguyen", _blk[0]["words"][3]["conf"] == 96)
check("to vang dau: conf bi ha xuong <= 40", _blk[0]["words"][0]["conf"] <= 40)
_sharp = _Im.new("L", (200, 200), 255)
for _y in range(20, 180, 12):
    _sharp.paste(0, (20, _y, 180, _y + 3))
_s1, _s2 = page_sharpness(_sharp), page_sharpness(_sharp.filter(_IF.GaussianBlur(4)))
check(
    "do net: trang net > nguong > trang mo",
    _s1 > BLUR_SHARPNESS_THRESHOLD > _s2,
    f"net={_s1} mo={_s2}",
)

# ---------------------------------------------------------------- 2. khu nen o
try:
    import numpy as np
    import ocr_benchmark_degraded as bench
    from PIL import Image

    from app import imageprep

    font = None
    for f in (
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        r"C:\Windows\Fonts\times.ttf",
    ):
        if os.path.exists(f):
            font = f
            break
    if font is None:
        print("[SKIP] khong co font de ve trang mau")
    else:
        base = bench.render(bench.TEXTS["en"], font)
        stained = bench.degrade(base, "vet_o", 7)
        flat = np.asarray(imageprep.flatten_background(stained).convert("L"), np.float32)
        ink = np.asarray(base, np.float32) < 128
        paper = ~ink
        # Giay sau khi khu nen phai sang deu (vet o bien mat), chu van dam
        check(
            "khu nen: giay sang deu (phan vi 5% >= 200)",
            np.percentile(flat[paper], 5) >= 200,
            f"{np.percentile(flat[paper], 5):.0f}",
        )
        check(
            "khu nen: chu van dam (trung vi <= 110)",
            np.median(flat[ink]) <= 110,
            f"{np.median(flat[ink]):.0f}",
        )
        binary, rep = imageprep.preprocess(stained, {"ocr_script": "latin"})
        b = np.asarray(binary.convert("L")) < 128
        lost = 1 - (b & ink).sum() / ink.sum()
        noise = (b & paper).sum() / paper.sum()
        check("nhi phan sau khu nen: mat <= 10% net chu", lost <= 0.10, f"{lost:.1%}")
        check("nhi phan sau khu nen: vet o khong thanh chu (<= 1%)", noise <= 0.01, f"{noise:.2%}")
        check(
            "bao cao buoc xu ly ghi dung",
            any("Khu nen" in s or "Xoa bong" in s for s in rep["steps"]),
            str(rep["steps"]),
        )
        # Anh trang tron (khong chu) khong bi bien thanh nhieu
        white = Image.new("RGB", (800, 600), (240, 230, 200))
        fw = np.asarray(imageprep.flatten_background(white).convert("L"))
        check("trang trong: giu trang", fw.min() >= 250, str(fw.min()))

        tess = shutil.which("tesseract")
        if tess:
            from app import config
            from app.ocr_engine import ocr_page

            opts = dict(config.DEFAULT_SETTINGS)
            opts["ocr_engine"] = "tesseract"
            ref = " ".join(bench.TEXTS["en"])
            for case in ("sach", "vet_o", "scan_xau"):
                res = ocr_page(bench.degrade(base, case, 7), "en", opts, tess)
                e, n, silent = bench.score(ref, res)
                check(f"OCR that en/{case}: CER <= 1%", e / n <= 0.01, f"{e}/{n}")
        else:
            print("[SKIP] khong co tesseract - bo qua phan OCR that")
except ImportError as e:
    print(f"[SKIP] thieu thu vien: {e}")

# ------------------------------------------- 3. chu bi sot CA TU (v1.6.6 gate)
# Do that 2026-11-23: trang fr mo nang 200 dpi mat im lang ca tu "personnes"
# (khong co chu nao de to vang). find_ink_gaps nhin thang net muc khong
# thuoc hop tu nao. Hop Tesseract hay hut chu cai cuoi ("par" dung truoc
# net "r") -> phai noi hop theo net dinh lien truoc, khong bao dong gia.
try:
    import numpy as np

    from app import ocr_engine as oe

    def _page(words, W=900, H=120):
        ink = np.zeros((H, W), dtype=bool)
        for x0, y0, x1, y1 in words:
            # "chu cai" = cot net 8 px, khe 4 px giua 2 chu cai
            for x in range(x0, x1, 12):
                ink[y0:y1, x : min(x + 8, x1)] = True
        return ink

    line = [(40, 40, 136, 80), (156, 40, 260, 80), (280, 40, 380, 80), (400, 40, 520, 80)]
    ink = _page(line)
    check("ink_gap: dong du chu -> 0 vung sot", oe.find_ink_gaps(ink, [line]) == [])
    # Tesseract bo sot tu thu 2 (156-260): phai tim ra dung vi tri
    g = oe.find_ink_gaps(ink, [[line[0], line[2], line[3]]])
    check(
        "ink_gap: tu bi sot giua dong -> tim ra 1 vung dung cho",
        len(g) == 1 and g[0][1] == 1 and 150 <= g[0][2][0] <= 165 and 250 <= g[0][2][2] <= 270,
        str(g),
    )
    # Tu dau dong bi sot (dung ca loi "personnes"): cot trai = dong khac
    other = [(40, 90, 200, 110)]
    ink2 = _page(line + other)
    g = oe.find_ink_gaps(ink2, [line[1:], other])
    check(
        "ink_gap: tu DAU dong bi sot -> tim ra (vi tri chen 0)",
        len(g) == 1 and g[0][0] == 0 and g[0][1] == 0 and g[0][2][0] <= 50,
        str(g),
    )
    # Hop Tesseract HUT chu cai cuoi (12 px ~ 0.3h): KHONG duoc bao dong gia
    clipped = [(40, 40, 124, 80), (156, 40, 248, 80), (280, 40, 368, 80), (400, 40, 508, 80)]
    check(
        "ink_gap: hop hut chu cai cuoi -> noi hop, 0 bao dong gia",
        oe.find_ink_gaps(ink, [clipped]) == [],
        str(oe.find_ink_gaps(ink, [clipped])),
    )
    eb = oe._extend_box_to_ink(ink, clipped[0], clipped)
    check("ink_gap: noi hop toi het net chu cai cuoi", eb[2] >= 132 and eb[2] <= 140, str(eb))
    # Khe giua 2 tu chi 8 px (trang mo): noi hop toi da 0.6h, tu ke ben
    # KHONG duoc nuot tu bi sot
    tight = [(40, 40, 136, 80), (144, 40, 260, 80), (268, 40, 380, 80)]
    ink3 = _page(tight)
    g = oe.find_ink_gaps(ink3, [[tight[0], tight[2]]])
    check("ink_gap: khe tu hep + tu bi sot -> van tim ra", len(g) == 1, str(g))
    # Vung tra ve keo toi bien hop GOC de doc lai ca tu (khong cat doi)
    check("ink_gap: vung sot keo toi bien hop goc", bool(g) and g[0][2][2] >= 260, str(g))

    # ---- CJK: muc le ngoai moi hop det (ky hieu bi sot) + loc vet o nhat
    H, W = 300, 600
    ink4 = np.zeros((H, W), dtype=bool)
    rects = [(20, 20, 400, 60)]
    ink4[25:55, 30:390] = True  # dong chu da doc
    ink4[120:150, 100:116] = True  # ky hieu le bi sot (co chu ~ 30px)
    ink4[200:203, 20:580] = True  # ke bang dai -> bo qua
    ink4[250:252, 300:302] = True  # cham bui -> bo qua
    o = oe.find_orphan_ink(ink4, rects, 32)
    check(
        "orphan_ink: chi tim ky hieu le (bo ke bang + cham bui)",
        len(o) == 1 and o[0][0] <= 100 and o[0][2] >= 116,
        str(o),
    )
    check("orphan_ink: muc nam trong hop -> 0", oe.find_orphan_ink(ink4[:100], rects, 32) == [])
    check("orphan_ink: nguong dam/nhat 0.5", oe.ORPHAN_DARK_FRAC == 0.5)
except ImportError as e:
    print(f"[SKIP] ink_gap: thieu thu vien: {e}")

print(f"\nPASSED {N['ok']}/{N['ok'] + N['fail']}" if not N["fail"] else f"\nFAILED {N['fail']}")
sys.exit(1 if N["fail"] else 0)
