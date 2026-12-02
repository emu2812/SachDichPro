"""OCR tieng Trung/Nhat/Han bang RapidOCR (v1.6.6).

Chay: python tests/test_ocr_cjk.py

Phan 1 (logic, luon chay): thu tu engine, ton trong lua chon cua nguoi
dung, kiem cheo dong CJK, doc WordInfo, 3 danh sach mo hinh khop nhau.
Phan 2 (can rapidocr + mo hinh, CI cai qua requirements.txt +
scripts/fetch_rapidocr_models.py): doc trang that qua ocr_page(), failover
sang Tesseract khi RapidOCR loi, loi '13이' (so 0 doc thanh Hangul) duoc
sua/to vang, dong dai khong bi cat thanh 2 cot. Thieu rapidocr -> bo qua
phan 2 voi thong bao ro rang (khong tinh la qua).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import re
import shutil
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from app import ocr_engine as oe  # noqa: E402
from app import update as upd  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


# --- 1. Thu tu engine + lua chon cua nguoi dung ---------------------------
AV = ["tesseract", "rapidocr"]
for code in ("zh-CN", "zh-TW", "ja", "ko"):
    check(f"engine_order {code}: rapidocr truoc", oe.engine_order(code, AV) == AV[::-1])
    check(f"auto {code} -> rapidocr", oe.choose_engine(code, "auto", AV) == "rapidocr")
    check(
        f"nguoi dung chon tesseract cho {code} -> giu tesseract",
        oe.choose_engine(code, "tesseract", AV) == "tesseract",
    )
for code in ("en", "vi", "fr"):
    check(f"{code}: khong bao gio dung rapidocr", "rapidocr" not in oe.engine_order(code, AV))
    check(f"{code}: auto -> tesseract", oe.choose_engine(code, "auto", AV) == "tesseract")
    check(
        f"{code}: chon rapidocr (khong co mo hinh) -> tesseract",
        oe.choose_engine(code, "rapidocr", AV) == "tesseract",
    )
check(
    "thieu rapidocr -> CJK dung tesseract",
    oe.choose_engine("ko", "auto", ["tesseract"]) == "tesseract",
)
check("rapid_plan_for kor dung mo hinh Han", oe.rapid_plan_for("kor")[0] == "ko5")
check("rapid_plan_for jpn dung v6 da ngon ngu", oe.rapid_plan_for("jpn")[0] == "multi")
check("rapid_plan_for vie = None", oe.rapid_plan_for("vie") is None)

# --- 2. Doc ket qua tung tu ca 2 dang (tuple / WordInfo) ---------------------
wi = SimpleNamespace(words=[["1", "3", "0"], ["m", "g"]], confs=[0.99, 0.95])
check("_wr_pairs WordInfo", oe._wr_pairs(wi) == [("130", 0.99), ("mg", 0.95)])
check(
    "_wr_pairs tuple co box",
    oe._wr_pairs([("가", 0.9, [[0, 0], [1, 0], [1, 1], [0, 1]])]) == [("가", 0.9)],
)
check("_wr_pairs None", oe._wr_pairs(None) == [])

# --- 3. Kiem cheo dong CJK --------------------------------------------------
# 'full': mo hinh phu tin cay hon tung ky tu -> thay; cho lech bi to vang.
t, units, nd = oe.crosscheck_line_cjk(
    "血压目标13O",
    [(c, 0.95) for c in "血压目标13O"],
    "血压目标130",
    [(c, 0.99) for c in "血压目标130"],
    "full",
)
check("full: thay ky tu khi mo hinh phu chac hon", t == "血压目标130" and nd == 1, f"{t!r} {nd}")
flagged = [u for u in units if u.get("conf", 100) <= oe.CROSSCHECK_FLAG_CONF]
check("full: cho lech bi to vang", len(flagged) >= 1, str(units))
t, units, nd = oe.crosscheck_line_cjk(
    "心不全", [(c, 0.99) for c in "心不全"], "心不金", [(c, 0.99) for c in "心不金"], "full"
)
check("full: 2 mo hinh ngang nhau -> giu ban chinh + to vang", t == "心不全" and nd == 1, f"{t!r}")
check(
    "full: dong khop hoan toan -> khong to vang",
    oe.crosscheck_line_cjk(
        "高血圧", [(c, 0.99) for c in "高血圧"], "高血圧", [(c, 0.9) for c in "高血圧"]
    )[2]
    == 0,
)
# 'flag' (tieng Nhat, mo hinh phu la mo hinh Trung): KHONG BAO GIO thay,
# chi to vang (do that XFUND: mo hinh Trung doc 帯 thanh 带 gian the).
t, units, nd = oe.crosscheck_line_cjk(
    "同一世帯", [(c, 0.90) for c in "同一世帯"], "同一世带", [(c, 0.99) for c in "同一世带"], "flag"
)
check("flag: giu nguyen 帯 (khong doi sang gian the)", t == "同一世帯" and nd == 1, f"{t!r} {nd}")
check("flag: cho lech bi to vang", any(u["conf"] <= oe.CROSSCHECK_FLAG_CONF for u in units))
check("plan jpn = flag", oe.rapid_plan_for("jpn")[2] == "flag")
# 'ascii': '13이' (chu so 0 doc thanh Hangul) -> mo hinh phu doc '130'.
t, units, nd = oe.crosscheck_line_cjk(
    "13이/80mmHg", [("13이/80mmHg", 0.999)], "130/80mmHg", [("130/80mmHg", 0.98)], "ascii"
)
check("ascii: 13이 -> 130", t == "130/80mmHg" and nd >= 1, f"{t!r} {nd}")
check(
    "ascii: cho sua bi to vang",
    any(u["conf"] <= oe.CROSSCHECK_FLAG_CONF for u in units),
    str(units),
)
t, units, nd = oe.crosscheck_line_cjk(
    "500mg을", [("500mg을", 0.99)], "500mg", [("500mg", 0.99)], "ascii"
)
check("ascii: tieu tu Han sau don vi giu nguyen", t == "500mg을", f"{t!r}")

# --- 3d. Trang Trung/Nhat qua mo: dau cau toan/nua khoang bi to vang ----------
blk = [
    {
        "text": "治疗(口服)每日",
        "words": [{"text": "治疗(口服)", "conf": 97.0}, {"text": "每日", "conf": 98.0}],
    }
]
fl = oe.flag_ambiguous_cjk_punct(blk)
check(
    "mo: tu co ngoac bi to vang, tu khac giu nguyen",
    fl == ["治疗(口服)"]
    and blk[0]["words"][0]["conf"] <= oe.CROSSCHECK_FLAG_CONF
    and blk[0]["words"][1]["conf"] == 98.0
    and blk[0]["text"] == "治疗(口服)每日",
    str(blk),
)

blk = [
    {
        "text": "수있다 기저 질환 비교보다 낫다.",
        "words": [
            {"text": "수있다", "conf": 98.0},
            {"text": "기저", "conf": 98.0},
            {"text": "질환", "conf": 98.0},
            {"text": "비교보다", "conf": 98.0},
            {"text": "낫다.", "conf": 98.0},
        ],
    }
]
fl = oe.flag_missing_ko_period(blk)
check(
    "mo: ko '수있다 기저' (mat dau cham) bi to vang, '보다'/'낫다.' khong",
    fl == ["수있다"],
    str(fl),
)
blk = [
    {
        "text": "시작할 수 있다",
        "words": [{"text": "수", "conf": 82.0}, {"text": "있다", "conf": 99.9}],
    }
]
fl = oe.flag_missing_ko_period(blk)
check("mo: ko tu cuoi dong '있다' (cau sau o dong ke) bi to vang", fl == ["있다"], str(fl))


# --- 3e. Doc doi chung Tesseract (Trung/Nhat): to vang cho RapidOCR bo sot ----
def _u(t, c=99.0):
    return {"text": t, "conf": c}


blk = [
    {
        "text": "保年住(無)",
        "bbox": (0, 0, 300, 40),
        "words": [_u("保"), _u("年"), _u("住"), _u("("), _u("無"), _u(")")],
    }
]
tw = [
    {"text": "保・年・住", "conf": 90.0, "bbox": (0, 5, 150, 35)},
    {"text": "(無)", "conf": 90.0, "bbox": (150, 5, 300, 35)},
    {"text": "()", "conf": 91.0, "bbox": (400, 5, 440, 35)},  # ngoai moi dong RapidOCR
    {"text": "|", "conf": 95.0, "bbox": (500, 0, 505, 40)},  # vach ke -> bo
]
n, extra = oe.tess_second_flags(blk, tw)
fl = [w["text"] for w in blk[0]["words"] if w["conf"] <= oe.CROSSCHECK_FLAG_CONF]
check("tess2: thieu ・ -> to vang 2 chu ke ben", fl == ["保", "年", "住"], str(fl))
check("tess2: KHONG sua chu RapidOCR", blk[0]["text"] == "保年住(無)")
check(
    "tess2: chu chi Tesseract thay -> them block to vang, bo vach ke",
    [b["text"] for b in extra] == ["()"] and extra[0]["conf"] <= oe.CROSSCHECK_FLAG_CONF,
    str(extra),
)
# Dong sach day: tu Tesseract cua DONG KE BEN khong duoc lot vao dong nay.
blk = [
    {"text": "心力衰竭", "bbox": (0, 0, 200, 30), "words": [_u(c) for c in "心力衰竭"]},
    {"text": "每日两次", "bbox": (0, 34, 200, 64), "words": [_u(c) for c in "每日两次"]},
]
tw = [
    {"text": "心力衰竭", "conf": 95.0, "bbox": (0, 2, 200, 31)},
    {"text": "每日两次", "conf": 95.0, "bbox": (0, 30, 200, 62)},  # bbox chạm dòng trên
]
n, extra = oe.tess_second_flags(blk, tw)
check("tess2: tu dong ke ben khong lot vao (0 to vang)", n == 0 and not extra, str(n))
blk = [{"text": "注意（必須）", "bbox": (0, 0, 300, 40), "words": [_u(c) for c in "注意（必須）"]}]
n, extra = oe.tess_second_flags(
    blk, [{"text": "注意(必須)", "conf": 90.0, "bbox": (0, 5, 300, 35)}]
)
check("tess2: chi khac do rong ngoac (NFKC) -> khong to vang", n == 0 and not extra, str(n))
blk = [{"text": "明·大•昭", "words": [_u("明·大•昭")]}]
oe.normalize_ja_middle_dot(blk)
check(
    "ja dot: dau dong / sau ngoac", oe._ja_dot_sub("·運・住(付)·障·(")[0] == "・運・住(付)・障・("
)
check("ja dot: A·B giu nguyen", oe._ja_dot_sub("A·B")[0] == "A·B")

blk = [
    {"text": "受理証明書届）通", "words": [_u(c) for c in "受理証明書届）通"]},
    {"text": "其他（", "words": [_u(c) for c in "其他（"]},
    {"text": "用法（口服，", "words": [_u(c) for c in "用法（口服，"]},
    {"text": "每日2次）。", "words": [_u(c) for c in "每日2次）。"]},
]
oe.flag_unbalanced_brackets(blk)
fl = ["".join(w["text"] for w in b["words"] if w["conf"] <= oe.CROSSCHECK_FLAG_CONF) for b in blk]
check(
    "ngoac: dong thua -> dau dong..ngoac; mo thua -> ngoac..cuoi; ngoac qua dong khop -> khong",
    fl == ["受理証明書届）", "（", "", ""],
    str(fl),
)

blk = [
    {"text": "く現金でお支払いの方>", "words": [_u(c) for c in "く現金でお支払いの方>"]},
    {"text": "HbA1c>7%、eGFR<30", "words": [_u("HbA1c>7%、eGFR<30")]},
]
oe.flag_unbalanced_brackets(blk)
fl = ["".join(w["text"] for w in b["words"] if w["conf"] <= oe.CROSSCHECK_FLAG_CONF) for b in blk]
check(
    "ngoac nhon: mat ＜ -> to vang; dau so sanh >7 / <30 -> khong",
    fl == ["く現金でお支払いの方>", ""],
    str(fl),
)

blk2 = [{"text": "く現金の方>", "words": [_u(c) for c in "く現金の方>"]}]
oe.flag_unbalanced_brackets(blk2)
check(
    "ngoac nhon: '>' o CUOI trang (khong co ky tu sau) van bi doi cap",
    all(w["conf"] <= oe.CROSSCHECK_FLAG_CONF for w in blk2[0]["words"]),
)

blk = [
    {"text": "ナに1だたう", "words": [_u(c) for c in "ナに1だたう"]},
    {"text": "受付日：:", "words": [_u(c) for c in "受付日：:"]},
    {"text": "第1の方法、1日3回。", "words": [_u(c) for c in "第1の方法、1日3回。"]},
]
oe.flag_cjk_glyph_oddities(blk, "ja")
fl = ["".join(w["text"] for w in b["words"] if w["conf"] <= oe.CROSSCHECK_FLAG_CONF) for b in blk]
check(
    "la: so kep giua kana + dau cau lap -> to vang; '第1の','1日3回' -> khong",
    fl == ["1", "：:", ""],
    str(fl),
)

# Bieu mau chu gian cach: MOI ky tu 1 block, cung hang -> van ke nhau.
blk = [
    {"text": c, "bbox": (i * 50, 0, i * 50 + 40, 40), "words": [_u(c)]}
    for i, c in enumerate("ナに1だた")
] + [
    {"text": "受付日：", "bbox": (0, 100, 160, 140), "words": [_u("受付日：")]},
    {"text": ":", "bbox": (170, 100, 180, 140), "words": [_u(":")]},
    {"text": "1", "bbox": (0, 200, 40, 240), "words": [_u("1")]},
]  # hang khac -> khong ke "た"
oe.flag_cjk_glyph_oddities(blk, "ja")
fl = [b["text"] for b in blk if b["words"][0]["conf"] <= oe.CROSSCHECK_FLAG_CONF]
check(
    "la: ky tu tung block cung hang van xet ke nhau; hang khac thi khong",
    fl == ["1", "受付日：", ":"],
    str(fl),
)

_zb = [
    {
        "bbox": (0, 0, 900, 40),
        "words": [{"text": "印发办法的通知（粤府（2018）120号）", "conf": 99.0}],
    },
    {"bbox": (0, 50, 900, 90), "words": [{"text": "（2019-2021年）患者（2018）", "conf": 99.0}]},
]
_nz = oe.flag_cjk_glyph_oddities(_zb, "zh-CN")
check(
    "zh: so hieu cong van 府(2018)120号 -> to vang (ban in 〔〕); nam trong ngoac thuong -> khong",
    _nz == 1 and _zb[0]["words"][0]["conf"] <= 40 and _zb[1]["words"][0]["conf"] == 99.0,
    f"{_nz} {_zb}",
)

# Gop khung det chong nhau cung dong + doc lai 1 lan (stub engine ghi lai lenh goi).
import numpy as _np  # noqa: E402


class _StubRes:
    def __init__(self, t):
        self.txts = [t]
        self.word_results = [[(c, 0.99, None) for c in t]]


class _StubEng:
    calls = []

    def __call__(self, crop, **kw):
        _StubEng.calls.append((crop.shape, kw))
        return _StubRes("89115")


_arr = _np.zeros((80, 200, 3), dtype=_np.uint8)
_bx = [
    [[2, 2], [102, 2], [102, 65], [2, 65]],
    [[76, 2], [157, 2], [157, 65], [76, 65]],
    [[2, 70], [50, 70], [50, 79], [2, 79]],
]
t_, b_, s_, w_, n_, seam_ = oe.merge_overlapping_det(
    _arr, _StubEng(), ["891", "115", "x"], _bx, [0.9, 0.9, 0.9], [(), (), ()]
)
check(
    "det chong nhau cung dong -> gop, doc lai 1 lan (89115, khong thua '1'); dong khac giu nguyen",
    t_ == ["89115", "x"]
    and n_ == 1
    and _StubEng.calls[0][1].get("use_det") is False
    and _StubEng.calls[0][1].get("use_rec") is True,
    f"{t_} {n_} {_StubEng.calls}",
)


class _StubShort(_StubEng):
    def __call__(self, crop, **kw):
        return _StubRes("心力衰竭")  # doc gop MAT duoi dong


_bx2 = [[[0, 0], [400, 0], [400, 40], [0, 40]], [[398, 0], [520, 0], [520, 40], [398, 40]]]
t_, b_, s_, w_, n_, seam_ = oe.merge_overlapping_det(
    _np.zeros((60, 600, 3), dtype=_np.uint8),
    _StubShort(),
    ["心力衰竭是一种常见", "汞柱。"],
    _bx2,
    [0.9, 0.9],
    [(), ()],
)
check(
    "doc gop ngan hon (mat duoi dong) -> KHONG nhan, giu 2 khung + danh dau cho chong",
    t_ == ["心力衰竭是一种常见", "汞柱。"] and n_ == 0 and seam_ == [{"tail"}, {"head"}],
    f"{t_} {n_} {seam_}",
)

# --- 3b. Chu so dinh lien chu Han/kana/Hangul (do that scan XFUND) --------------
for src, want in (
    ("金沢2丁目4O9番地", "金沢2丁目409番地"),
    ("每次5O0毫克", "每次500毫克"),
    ("1회 5OOmg을", "1회 500mg을"),
    ("S00 mg", "500 mg"),
    ("I10 code", "I10 code"),  # ma ICD-10 khong bao gio doi
    ("O80 stays", "O80 stays"),
    ("abc4O9", "abc4O9"),  # dinh chu Latin -> khong chac la so
):
    got = oe.fix_digit_lookalikes(src)[0]
    check(f"digit lookalike {src!r}", got == want, f"{got!r}")

for src, want in (("金沢2丁目4〇9番地", "金沢2丁目409番地"), ("二〇二〇年", "二〇二〇年")):
    got = oe.fix_digit_lookalikes(src)[0]
    check(f"kanji zero {src!r}", got == want, f"{got!r}")
blk = [{"text": "明·大•昭・平 A·B", "words": [{"text": "明·大•昭・平", "conf": 99.0}]}]
oe.normalize_ja_middle_dot(blk)
check(
    "ja: · / • giua chu Han -> ・ (giua chu Latin giu nguyen)",
    blk[0]["text"] == "明・大・昭・平 A·B" and blk[0]["words"][0]["text"] == "明・大・昭・平",
    str(blk),
)

# --- 3c. Thu tu doc theo HANG (do that scan XFUND: 窓口に来た人 -> 窓に口来人た) ---
from app.layout import sort_reading_order  # noqa: E402


def _b(t, x0, y0, x1, y1):
    return {"text": t, "bbox": (x0, y0, x1, y1)}


# Toa do THAT tu ocr_page tren o bieu mau XFUND ja_val_0 #220 (6 ky tu,
# 2 hang, dinh lech vai px).
cells = [
    _b("窓", 11, 9, 75, 68),
    _b("に", 155, 12, 218, 64),
    _b("口", 86, 13, 146, 63),
    _b("来", 13, 58, 74, 113),
    _b("人", 164, 58, 214, 109),
    _b("た", 84, 59, 144, 112),
]
got = "".join(b["text"] for b in sort_reading_order(cells, [(0, 230)], 230, 125))
check("hang: 窓口に来た人", got == "窓口に来た人", got)
# ja_val_1 #19 '2020年5月13日' (3 cot gia, '月13' dinh cao hon)
cells = [
    _b("2020", 0, 4, 130, 65),
    _b("月13", 258, 0, 401, 73),
    _b("5", 196, 6, 252, 59),
    _b("年", 143, 8, 212, 70),
    _b("日", 370, 9, 440, 71),
]
got = "".join(
    b["text"] for b in sort_reading_order(cells, [(0, 140), (140, 260), (260, 443)], 443, 74)
)
check("hang: 2020年5月13日", got == "2020年5月13日", got)
# Block rong cung hang voi block khac (茅野市 | 金沢...) khong cat dai.
cells = [_b("金沢2丁目409番地", 158, 2, 659, 73), _b("茅野市", 6, 14, 151, 70)]
got = "".join(b["text"] for b in sort_reading_order(cells, [(0, 155), (155, 661)], 661, 82))
check("hang: block rong cung hang", got == "茅野市金沢2丁目409番地", got)
# Trang chup nghieng 3 do: bbox moi dong cao ~157px (gap 4 lan dong), cac
# dong lien tiep chong lan doc >50% nhung chong lan NGANG hoan toan -> phai
# giu thu tu tren xuong duoi (loi that da bat duoc o test_real_world).
cells = [_b(f"line{i}", 120, 200 + 64 * i, 2360, 357 + 64 * i) for i in (2, 0, 3, 1)]
got = " ".join(b["text"] for b in sort_reading_order(cells, [(0, 2480)], 2480, 3508))
check("dong nghieng khong bi gom hang", got == "line0 line1 line2 line3", got)
# Trang 2 cot that van dung: het cot trai roi moi cot phai, tieu de rong o giua.
cells = [
    _b("L1", 0, 0, 90, 10),
    _b("R1", 110, 0, 200, 10),
    _b("L2", 0, 20, 90, 30),
    _b("R2", 110, 20, 200, 30),
    _b("TITLE", 0, 40, 200, 50),
    _b("L3", 0, 60, 90, 70),
    _b("R3", 110, 60, 200, 70),
]
got = " ".join(b["text"] for b in sort_reading_order(cells, [(0, 100), (100, 200)], 200, 300))
check("2 cot + tieu de giua trang", got == "L1 L2 R1 R2 TITLE L3 R3", got)

# --- 4. 3 danh sach mo hinh khop nhau (code / checklist / spec) ---------------
code_models = sorted(oe.RAPIDOCR_MODEL_FILES.values())
check("update.py checklist = ocr_engine", sorted(upd.RAPIDOCR_PAYLOAD_MODELS) == code_models)
entries = upd.build_payload_entries()
for m in code_models:
    check(f"checklist co {m}", f"_internal/rapidocr/models/{m}" in entries)
spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
for m in code_models:
    check(f"spec dong goi {m}", f'"{m}"' in spec)
fetch = open(os.path.join(ROOT, "scripts", "fetch_rapidocr_models.py"), encoding="utf-8").read()
for m in code_models:
    check(
        f"fetch script co {m} + SHA-256",
        re.search(re.escape(m) + r'"\s*:\s*\(\s*f?"[^"]+",\s*"[0-9a-f]{64}"', fetch) is not None,
    )
req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
for pkg in ("rapidocr", "onnxruntime", "opencv-python-headless"):
    check(f"requirements pin {pkg}==", re.search(rf"^{re.escape(pkg)}==\S+", req, re.M) is not None)

# --- 5. Doc that (can rapidocr + mo hinh) ------------------------------------
if not oe.rapidocr_available():
    print(
        "[SKIP] Phan doc that: chua cai rapidocr/onnxruntime hoac thieu mo hinh "
        "(pip install -r requirements.txt && python scripts/fetch_rapidocr_models.py)"
    )
else:
    from app import config  # noqa: I001
    from scripts.ci_ocr_check import SAMPLES, cer_cjk, render_page, silent_errors_cjk

    tess = shutil.which("tesseract")
    font = _isolate.find_test_font("cjk_sans")
    win = {
        "zh": (r"C:\Windows\Fonts\msyh.ttc", 0),
        "ja": (r"C:\Windows\Fonts\YuGothM.ttc", 0),
        "ko": (r"C:\Windows\Fonts\malgun.ttf", 0),
    }
    noto_idx = {"zh": 2, "ja": 0, "ko": 1}
    opts = dict(config.DEFAULT_SETTINGS)
    opts["ocr_engine"] = "auto"
    min_conf = float(opts.get("ocr_min_conf", 60))

    def _pick(lang):
        """(duong_dan_font, chi_so) dung ngon ngu: Noto CJK (chi so Noto) -> font Windows dung
        ngon ngu (YaHei/Yu Gothic/Malgun, chi so 0) -> font tim duoc chi so 0; None = khong co.
        CI wintest #1: cac phan sau dung font_index Noto (2/1) cho msyh.ttc -> OSError."""
        _is_noto = bool(font) and "noto" in os.path.basename(font).lower()
        if _is_noto and os.path.exists(font):
            return font, noto_idx[lang]
        if os.path.exists(win[lang][0]):
            return win[lang]
        if font and os.path.exists(font):
            return font, 0
        return None

    def _render(lang):
        _fi = _pick(lang)
        return render_page(SAMPLES[lang], _fi[0], lang=lang, font_index=_fi[1]) if _fi else None

    for lang, code in (("zh", "zh-CN"), ("ja", "ja"), ("ko", "ko")):
        # R2 (realpc2): find_test_font tren Windows tra font Windows (msyh.ttc)
        # -> chi so Noto (2/0/1) sai font. Noto CJK -> chi so Noto; con lai uu
        # tien font Windows DUNG ngon ngu (YaHei/Yu Gothic/Malgun), roi font
        # tim duoc o chi so 0. font=None khong lam vo test (truoc: TypeError).
        _fi = _pick(lang)
        if _fi is None:
            print(f"[SKIP] {lang}: khong co font CJK tren may (Noto CJK / {win[lang][0]})")
            continue
        fp, idx = _fi
        print(f"   {lang}: font {fp} #{idx}")
        img = render_page(SAMPLES[lang], fp, lang=lang, font_index=idx)
        res = oe.ocr_page(img, code, opts, tess)
        cer = cer_cjk(SAMPLES[lang], res["text"])
        silent = silent_errors_cjk(SAMPLES[lang], res, min_conf)
        check(f"{lang}: engine rapidocr", res.get("engine") == "rapidocr", str(res.get("engine")))
        check(f"{lang}: CER 0% qua ocr_page", cer == 0.0, f"CER {cer:.4f}: {res['text']!r}")
        check(f"{lang}: 0 loi khong to vang", not silent, str(silent))
        if lang == "ja":
            # Dong 1 dai hon dong 2: khong duoc bi cat thanh 2 cot (loi cu:
            # '7日間です。' bi xep xuong cuoi trang).
            t = "".join(res["text"].split())
            ref = "".join(SAMPLES["ja"].split())
            check("ja: thu tu doc dung (khong cat cot)", t == ref, t)

    # Doc trang Han (v6 doc lai tu ASCII bang rec-only) ROI doc trang Trung:
    # engine v6 dung chung khong duoc mat det (loi that: RapidOCR ghi de
    # use_det -> 'TextRecOutput' khong co boxes -> lang le sang Tesseract).
    if _pick("ko") and _pick("zh"):
        oe.ocr_page(_render("ko"), "ko", opts, tess)
        res = oe.ocr_page(_render("zh"), "zh-CN", opts, tess)
        check(
            "doc Han roi Trung: van dung rapidocr (engine khong bi ket rec-only)",
            res.get("engine") == "rapidocr"
            and not any("lỗi" in w for w in res.get("warnings", [])),
            f"{res.get('engine')} {res.get('warnings')}",
        )

    # Failover: RapidOCR loi -> Tesseract doc tiep, khong dung viec.
    if tess:
        real = oe.ocr_rapidocr

        def boom(*_a, **_k):
            raise RuntimeError("gia lap RapidOCR hong")

        oe.ocr_rapidocr = boom
        try:
            img = _render("zh")
            if img is not None:
                res = oe.ocr_page(img, "zh-CN", opts, tess)
                check(
                    "failover RapidOCR loi -> tesseract",
                    res.get("engine") == "tesseract",
                    str(res.get("engine")),
                )
                check(
                    "failover van ra chu", len("".join(res["text"].split())) > 20, repr(res["text"])
                )
        finally:
            oe.ocr_rapidocr = real

    # Nguoi dung chon tesseract -> ocr_page dung tesseract (khong tu y doi).
    # Coordinator 2026-11-26 (suites_r3b 103/104): may thu thieu
    # kor.traineddata (deb cache chi co eng/vie/chi_sim/osd) -> app tu lui
    # sang rapidocr. Phan biet RO: (a) co goi ngon ngu -> PHAI dung
    # tesseract; (b) thieu goi -> [BO QUA] kiem (a) cho ngon ngu do, nhung
    # PHAI co cau bao "chua co goi ngon ngu" cho nguoi dung (khong lang le).
    if tess and _pick("zh") and _pick("ko"):
        try:
            _have = set(oe.tess_list_langs(tess))
        except Exception:  # noqa: BLE001
            _have = set()
        o2 = dict(opts)
        o2["ocr_engine"] = "tesseract"
        for lang, code, tl in (("ko", "ko", "kor"), ("zh", "zh-CN", "chi_sim")):
            res = oe.ocr_page(
                _render(lang),
                code,
                o2,
                tess,
            )
            if tl in _have:
                check(
                    f"chon tesseract ({code}, co {tl}) -> ocr_page dung tesseract",
                    res.get("engine") == "tesseract",
                    str(res.get("engine")),
                )
            else:
                print(
                    f"[BO QUA] chon tesseract ({code}): may thu thieu {tl}.traineddata "
                    f"-> app tu lui sang {res.get('engine')} (kiem cau bao duoi)"
                )
                check(
                    f"thieu {tl}.traineddata -> bao ro 'chua co goi ngon ngu' cho nguoi dung",
                    any("chưa có gói ngôn ngữ" in w and tl in w for w in res.get("warnings", [])),
                    str(res.get("warnings")),
                )
                check(
                    f"thieu {tl}.traineddata -> van doc duoc chu (khong mat trang)",
                    len("".join(res["text"].split())) > 10,
                    repr(res["text"]),
                )

print(f"\nPASSED {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
