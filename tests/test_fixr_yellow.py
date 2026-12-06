"""FIXR (2026-11-28, REALBOOK - sach THAT cua user): 3 loi ngam ve SO -> phai TO VANG / BAO (khong bat buoc
doc dung; luat DON GIAN, chi them vang, KHONG doi chu). Du lieu TU TAO (anh/khung OCR dung theo kieu loi that,
KHONG dung trang sach cua user):

  R1  so mu bi ha dong: '1,2-1,5.10^6' -> '1,2-1,5.106'            -> token vang (exponent_lost)
  R2a muc luc mat so thu tu: '2. Benh' -> '. Benh'                  -> cum '. Benh' vang (khong to moi dau '.')
  R2c cot so trang tach roi gom lai: '... 13 17 22 26 33'          -> ca cum vang
  R2b/R3 o bang / so trang bi bo sot HOAN TOAN (con muc, khong co tu OCR) -> bao 'ocr_ink_unread' + vang chu
      GAN NHAT cung hang (flag_unread_ink)
  Ky nhat (merge_into_result) KHONG duoc go cac vang tren (low_sticky).
  Giu: o '85.000' doc thanh '65.000' van vang nho trung chuoi voi '65.000' dang vang (review_nav khop chuoi).

Ham THAT, cai dat MAC DINH; duong THAT ocr_engine.ocr_page/_ocr_page_impl chi thay BO DOC (_ocr_columns +
recover_table_cells) bang khung OCR co dinh.  Chay: python tests/test_fixr_yellow.py -> "PASSED n/m"
"""

import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import (  # noqa: E402
    config,
    ocr_engine,
    review_nav,
    warn_i18n,  # noqa: E402
)
from app import ocr_vlm as V  # noqa: E402

passed, failed = [], []
# chay duoc ca tren ma CU (do do): ham chua co -> "khong vang" (FAIL), khong crash
_EXP = getattr(ocr_engine, "exponent_lost", lambda t: False)
_LAY = getattr(ocr_engine, "flag_number_layout", lambda b, text=None: [])
_INK = getattr(ocr_engine, "flag_unread_ink", lambda img, b: ([], 0))


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    if not cond:
        print(f"[FAIL] {name} {extra}")


def yellow(text, low):
    return [text[s:e] for s, e, *_ in review_nav.page_items({"orig": text, "low_words": low})]


def blk(text, bbox, conf=96.0):
    return {"text": text, "bbox": tuple(bbox), "conf": conf, "engine": "tesseract",
            "words": [{"text": w, "conf": conf} for w in text.split()], "crosscheck_diff": 0, "ink_gap": 0}


# ---------------------------------------------------------------- R1 exponent_lost
for t in ("1,2-1,5.106", "2,5.103", "1,5.1012", "3x106", "3 x 105", "4×107", "0,8-1,2.105", "7,5.104/ml"):
    check(f"R1 exponent_lost({t!r}) vang", _EXP(t))
for t in ("1,2-1,5.10⁶", "1.200.100", "12.105", "0,4-1,4", "65.000", "106", "IgG1", "2.10", "1000-12.000",
          "3.5", "10.5", "C3b-INA", "VI.2"):
    check(f"R1 exponent_lost({t!r}) KHONG vang", not _EXP(t))

# ---------------------------------------------------------------- R2 flag_number_layout
toc = [blk("1. Bệnh viêm não do virus", (240, 650, 1090, 700)),
       blk(". Bệnh viêm màng não", (265, 717, 980, 773)),
       blk(". Bệnh thủy đậu", (265, 800, 577, 847)),
       blk("9. Bệnh cúm", (238, 1236, 1146, 1292))]
nums = [blk(str(n), (1940, 655 + 74 * i, 1988, 690 + 74 * i)) for i, n in enumerate((13, 17, 22, 26, 33))]
from app.layout import blocks_to_text  # noqa: E402

page_text = blocks_to_text(toc + nums)
lay = _LAY(toc + nums, page_text)
check("R2a cum '. Bệnh' vang", ". Bệnh" in lay, lay)
check("R2c cot so trang gom lai vang", "13 17 22 26 33" in lay, lay)
ys = yellow(page_text, lay)
check("R2a man soat: to ca 2 cho '. Bệnh' (vang thua o '1. Bệnh' chap nhan)", ys.count(". Bệnh") >= 2, ys)
check("R2a man soat: KHONG to '1.' / '9.' / 'Bệnh' le", not any(y in ("1.", "9.", "Bệnh", ".") for y in ys), ys)
check("R2c man soat: ca cum so trang 1 muc vang", "13 17 22 26 33" in ys, ys)
neg = [blk("Bệnh nhân sốt cao. Sau đó dùng thuốc.", (100, 100, 1500, 150)),
       blk("Bảng 1 2 3 cho thấy", (100, 200, 1500, 250)),
       blk("Liều 5 mg mỗi 8 giờ trong 7 ngày", (100, 300, 1500, 350)),
       blk("Năm 1998 2001 1995 2010", (100, 400, 1500, 450))]
check("R2 am: van xuoi binh thuong KHONG vang", _LAY(neg, blocks_to_text(neg)) == [], _LAY(neg, blocks_to_text(neg)))
inrow = [blk("người 13 17 22 26 33 38", (100, 100, 1900, 150))]
check("R2c cung 1 dong: >= 4 so tang dan vang", "13 17 22 26 33 38" in _LAY(inrow, "người 13 17 22 26 33 38"))
r1b = [blk("H 1,2-1,5.106 250", (100, 100, 900, 150)), blk("Protein S 90.000 50", (100, 200, 900, 250))]
check("R1 qua flag_number_layout", _LAY(r1b, "H 1,2-1,5.106 250\nProtein S 90.000 50") == ["1,2-1,5.106"])


# ---------------------------------------------------------------- R2b/R3 flag_unread_ink (anh tu ve)
def _font(sz):
    for p in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              r"C:\Windows\Fonts\arial.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(p, sz)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default(size=sz)


F = _font(34)


def page(cells, rules=True, speck=False):
    """cells: [(text, (x, y))] -> (anh, {text: bbox})."""
    im = Image.new("RGB", (1700, 1300), "white")
    d = ImageDraw.Draw(im)
    if rules:
        for y in (90, 170, 250, 330):
            d.line([(80, y), (1580, y)], fill="black", width=3)
        for x in (80, 620, 1000, 1580):
            d.line([(x, 90), (x, 330)], fill="black", width=3)
    boxes = {}
    for t, (x, y) in cells:
        d.text((x, y), t, font=F, fill="black")
        boxes[t] = d.textbbox((x, y), t, font=F)
    if speck:
        d.ellipse([1200, 420, 1204, 424], fill="black")  # bui nho cung hang -> khong tinh
    return im, boxes


CELLS = [("Fibrinogen", (100, 110)), ("340", (700, 110)), ("200-400mg/dl", (1080, 110)),
         ("Stuart (X)", (100, 190)), ("59", (700, 190)), ("0,7-1,2", (1080, 190)),
         ("Prothrombin", (100, 270)), ("72", (700, 270)), ("12", (1080, 270)),
         ("Preface", (100, 410)), ("5", (1500, 410)),
         ("Contents", (100, 500)), ("7", (1500, 500)),
         ("1. Disease A", (100, 590)), ("13", (1500, 590))]
MISSING = ("200-400mg/dl", "0,7-1,2", "5")
img, BX = page(CELLS, speck=True)
ocr_blocks = [blk(t, BX[t]) for t, _p in CELLS if t not in MISSING]
v, n = _INK(img, ocr_blocks)
check("R3 o '200-400mg/dl' bo sot -> vang chu canh '340'", "340" in v, (v, n))
check("R3 o '0,7-1,2' bo sot -> vang chu canh '59'", "59" in v, (v, n))
check("R2b so trang '5' bo sot -> vang 'Preface'", "Preface" in v, (v, n))
check("R2b/R3 dem dung 3 cho", n == 3, (v, n))
check("R3 khong vang dong du ('72', '12', 'Contents', '13')", not any(x in v for x in ("72", "12", "Contents", "13")), v)
full = [blk(t, BX[t]) for t, _p in CELLS]
v2, n2 = _INK(img, full)
check("R3 am: doc DU moi o -> 0 cho (bui nho + duong ke khong tinh)", n2 == 0 and v2 == [], (v2, n2))
# trang lon (scan 650 dpi): thu nho van bat
big = img.resize((img.size[0] * 3, img.size[1] * 3))
bigb = [dict(b, bbox=tuple(c * 3 for c in b["bbox"])) for b in ocr_blocks]
v3, n3 = _INK(big, bigb)
check("R3 trang lon (thu nho) van bat 3 cho", n3 == 3 and "340" in v3 and "59" in v3, (v3, n3))

# ---------------------------------------------------------------- duong THAT ocr_page (chi thay bo doc)
EXTRA = [("1. Disease B", (100, 700)), (". Disease C", (128, 780)), ("H 1,2-1,5.106 250", (100, 880)),
         ("85.000 35", (100, 960)), ("65.000 70", (100, 1040)), ("65.000", (100, 1120)),
         ("Value of the", (100, 1200)), ("42", (1500, 1200))]
img2, BX2 = page(CELLS + EXTRA)
BLK2 = [blk(t, BX2[t]) for t, _p in CELLS + EXTRA if t not in MISSING + ("42",)]
# o '85.000' doc nham '65.000'; o '65.000' that (dong cuoi) vang do tin cay thap
BLK2 = [b if b["text"] != "85.000 35" else blk("65.000 35", BX2["85.000 35"]) for b in BLK2]
for b in BLK2:
    if b["text"] == "65.000":
        b["words"][0]["conf"] = 50.0
for b in BLK2:
    if b["text"] == "Preface":
        b["words"][0]["conf"] = 50.0  # tu canh cho sot co tin cay thap: Ky nhat khong duoc go vang
_o_cols, _o_tab = ocr_engine._ocr_columns, ocr_engine.recover_table_cells


def _fake_cols(*a, **k):
    return copy.deepcopy(BLK2), []


ocr_engine._ocr_columns = _fake_cols
ocr_engine.recover_table_cells = lambda img, blocks, *a, **k: (blocks, 0)
try:
    settings = copy.deepcopy(config.DEFAULT_SETTINGS)
    check("mac dinh ocr_read_mode = standard", str(settings.get("ocr_read_mode", "standard")) == "standard")
    for lg in ("vi", "en"):
        res = ocr_engine.ocr_page(img2, lg, settings, None)
        low = res.get("low_conf_words") or []
        txt = res.get("text") or ""
        ys = yellow(txt, low)
        check(f"ocr_page[{lg}] R1 '1,2-1,5.106' vang", "1,2-1,5.106" in ys, low)
        check(f"ocr_page[{lg}] R2a '. Disease' vang", any(y.startswith(". Disease") or y == "Disease" for y in ys), ys)
        # 1.6.8 N14: tu FIX-F10 o bo sot duoc DOC LAI rieng (chu that cua o, to vang) thay vi chi vang chu canh.
        # Chap nhan 1 trong 2 (deu khong mat cho): (a) chu o doc lai CO trong trang + vang; (b) chu canh vang.
        _miss = {"200-400mg/dl": "340", "0,7-1,2": "59", "5": "Preface", "42": "of the"}
        _ok = {m: ((m in txt and m in ys) or (nb in ys)) for m, nb in _miss.items()}
        check(f"ocr_page[{lg}] R3 moi o bo sot: doc lai + vang, hoac chu canh vang", all(_ok.values()), (_ok, ys))
        check(f"ocr_page[{lg}] R2b 'Preface' vang", "Preface" in ys, ys)
        check(f"ocr_page[{lg}] canh bao o/so bi sot (khong doc ra / da doc lai rieng)",
              any(("không đọc ra được" in str(w)) or ("đã đọc lại riêng" in str(w)) for w in res.get("warnings") or []),
              res.get("warnings"))
        check(f"ocr_page[{lg}] '65.000' (o 85.000 doc nham) vang ca 2 cho", ys.count("65.000") == 3, ys)
        check(f"ocr_page[{lg}] o '42' bo sot canh 'Value of the' -> '42' doc lai + vang, hoac vang CUM 'of the'"
              " (khong to moi 'the')", (("42" in txt and "42" in ys) or "of the" in ys) and ys.count("the") == 0, ys)
        check(f"ocr_page[{lg}] khong to dau cau le ('.', ',')", not any(y in (".", ",") for y in ys), ys)
        # chu doc duoc KHONG bi doi; chu o bo sot chi duoc THEM khi do bo doc doc lai (va phai vang - kiem o tren)
        check(f"ocr_page[{lg}] chu trang KHONG doi", "1,2-1,5.106" in txt and ". Disease C" in txt
              and ("200-400" not in txt or "200-400mg/dl" in ys))
        # Ky nhat (luat S va C): VLM doc giong het -> khong duoc go vang
        for rule in ("S", "C"):
            new, st = V.merge_into_result(res, txt, lg, 60, rule=rule)
            ys2 = yellow(new.get("text") or "", new.get("low_conf_words") or [])
            check(f"Ky nhat[{lg},{rule}] giu vang R1/R2b/R3",
                  all(x in ys2 for x in ("1,2-1,5.106", "Preface"))
                  and all((m in ys2) or (nb in ys2) for m, nb in (("200-400mg/dl", "340"), ("0,7-1,2", "59"))),
                  (ys2, st.get("unflagged")))
            check(f"Ky nhat[{lg},{rule}] 0 thay chu", not st.get("replaced"), st.get("replaced"))
finally:
    ocr_engine._ocr_columns, ocr_engine.recover_table_cells = _o_cols, _o_tab

# ---------------------------------------------------------------- vung OCR hong: chi vung do, khong ca trang
im3 = Image.new("RGB", (1700, 1100), "white")
d3 = ImageDraw.Draw(im3)
F30 = _font(30)
for i in range(14):
    d3.text((80, 80 + 60 * i), f"Left column text line number {i} here", font=F30, fill="black")
    d3.text((930, 80 + 60 * i), f"Right column words line {i} also", font=F30, fill="black")
_orig_t = ocr_engine.ocr_tesseract
_calls = [0]


def _bad_second(img, *a, **k):
    _calls[0] += 1
    if _calls[0] == 2:
        raise RuntimeError("gia lap: moi engine loi o cot 2")
    return _orig_t(img, *a, **k)


def _bad_all(img, *a, **k):
    raise RuntimeError("gia lap: engine loi")


ocr_engine.ocr_tesseract = _bad_second
try:
    try:
        r3 = ocr_engine.ocr_page(im3, "en", copy.deepcopy(config.DEFAULT_SETTINGS), None)
    except Exception as _e:  # noqa: BLE001 - ma cu: 1 cot hong -> CA trang loi (do do)
        r3 = {"text": "", "warnings": [f"ca trang loi: {_e}"]}
    fr = r3.get("failed_regions") or []
    check("vung hong: cot 1 van doc", "Left column text line number 5 here" in (r3.get("text") or ""), r3.get("text", "")[:80])
    check("vung hong: failed_regions co bbox dung cot 2 (x>=700)", len(fr) == 1 and fr[0]["bbox"][0] >= 700, fr)
    check("vung hong: canh bao 'ocr_region_failed'",
          any("GIỮ NGUYÊN ảnh gốc" in str(w) for w in r3.get("warnings") or []), r3.get("warnings"))
    check("vung hong: KHONG bao trung 'ocr_ink_unread' cho vung da hong",
          not any("không đọc ra được" in str(w) for w in r3.get("warnings") or []), r3.get("warnings"))
    ocr_engine.ocr_tesseract = _bad_all
    try:
        ocr_engine.ocr_page(im3, "en", copy.deepcopy(config.DEFAULT_SETTINGS), None)
        _raised = False
    except Exception:  # noqa: BLE001
        _raised = True
    check("moi cot deu hong -> van bao loi trang nhu cu (khong tra trang rong)", _raised)
finally:
    ocr_engine.ocr_tesseract = _orig_t

# ---------------------------------------------------------------- Ky nhat KHONG BAO GIO thay (luat user 28/11)
for lg, words, vlm, want in (("en", "Give 2 tabIets daily", "Give 2 tablets daily", ("tabIets", "tablets")),
                             ("en", "Give 5 mg/kg IV", "Give 5 mcg/kg IM", ("mg/kg", "mcg/kg")),
                             ("vi", "Bệnh nhân đuợc dùng", "Bệnh nhân được dùng", ("đuợc", "được")),
                             ("fr", "Le medicarnent est", "Le médicament est", ("medicarnent", "médicament"))):
    ws = words.split()
    rr = {"text": words, "blocks": [{"text": words, "words": [{"text": w, "conf": 50.0 if w == want[0] else 96.0}
                                                                for w in ws]}],
          "low_conf_words": [want[0]], "warnings": []}
    for rule in ("S", "C"):
        nn, st = V.merge_into_result(rr, vlm, lg, 60, rule=rule)
        check(f"Ky nhat[{lg},{rule}] '{want[0]}' KHONG thay, chu goc giu + vang",
              not st["replaced"] and nn["text"] == words and want[0] in nn["low_conf_words"]
              and nn["blocks"][0]["text"] == words, (st["replaced"], nn["text"]))

# ---------------------------------------------------------------- i18n
T = getattr(warn_i18n, "TEMPLATES", {}).get("ocr_ink_unread", {})
for lg in ("vi", "en", "fr"):
    check(f"i18n ocr_ink_unread[{lg}] co va co {{n}}", "{n}" in T.get(lg, ""), T.get(lg))
check("i18n vi co dau", "không đọc ra được" in T.get("vi", ""))
check("i18n fr co dau", "même" in T.get("fr", ""))
for key in ("ocr_region_failed", "ocr_vlm_flagged"):
    TT = getattr(warn_i18n, "TEMPLATES", {}).get(key, {})
    check(f"i18n {key} du vi/en/fr", all(TT.get(lg) and "{n}" in TT[lg] for lg in ("vi", "en", "fr")), TT)
check("i18n KHONG con cau 'da sua {n} chu' (Ky nhat khong sua)",
      "ocr_vlm_fixed" not in getattr(warn_i18n, "TEMPLATES", {}))
_src = "".join(open(os.path.join(ROOT, "app", f), encoding="utf-8").read() for f in os.listdir(os.path.join(ROOT, "app"))
               if f.endswith(".py") and f != "warn_i18n.py")
check("code KHONG phat cau cu (legacy_*) - chi de hien du an cu", "legacy_ocr" not in _src)
check("du an cu: cau 'nen hieu chinh tay' van hien tieng Anh",
      "manual review" in warn_i18n.render("Trang 1 (scan): Độ tin cậy trung bình thấp (50.6%) - nên hiệu chỉnh tay", "en"))
check("canh bao trang conf thap noi ro: chu nghi sai to vang TUNG CHU",
      "từng chữ" in warn_i18n.TEMPLATES["ocr_low_conf"]["vi"])

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(0 if not failed else 1)
