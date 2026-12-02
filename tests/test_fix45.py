"""fix45 - hoi quy cho cac loi that tren bia sach cua nguoi dung + cua so
Google "mo mai mai" (quyet dinh cua user 2026-11-24 07:22).

  N  bo loc rac OCR (net ve bia -> chu rac) KHONG bo chu that ngan
  L  chon ngon ngu OCR tu luot nhanh (vi/en/fr)
  E  loi provider gop 1 dong / loai + (xN)
  W  canh bao render theo ngon ngu: bao cao en/fr khong con chu Viet
  B  dau ngoac: khong canh bao khi ban goc da lech san
  P  ten rieng / nha xuat ban khong bi dich nghia (dich offline)
  O  trang scan: dich loi -> KHONG che anh, KHONG go lai chu OCR len anh
  G  cua so Google: khong dong cuoi dot / khi thoat app, khong thu nho,
     noi lai khi mo app lan sau, mat mang 60 s van giu cua so, user tu dong
     -> mo lai 1 lan + bao, 100 lan dich lien tiep cung 1 cua so.

Chay: python tests/test_fix45.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {detail}")


# ---------------------------------------------------------------- N
# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import ocr_engine as O  # noqa: E402


def _w(t, c, x0, x1):
    return (t, c, x0, 0, x1)


for txt, conf in [("5", 90), ("mg", 60), ("IgA", 62), ("I10", 70), ("ICD-10", 70), ("500-1500", 65),
                  ("CD4", 66), ("thể", 45), ("Bệnh", 40)]:
    pass
real_lines = {
    "5 mg": [_w("5", 70, 0, 10), _w("mg", 60, 15, 40)],
    "IgA": [_w("IgA", 62, 0, 40)],
    "ICD-10 I10": [_w("ICD-10", 70, 0, 60), _w("I10", 70, 65, 90)],
    "CD4 500-1500": [_w("CD4", 66, 0, 40), _w("500-1500", 65, 45, 120)],
    "12": [_w("12", 30, 0, 20)],
    "3 4 5": [_w("3", 20, 0, 8), _w("4", 20, 20, 28), _w("5", 20, 40, 48)],
    "Bệnh lý": [_w("Bệnh", 40, 0, 50), _w("lý", 35, 55, 70)],
}
for name, words in real_lines.items():
    kept, dropped = O.strip_noise_words(words, 20)
    check(f"N1 chu that giu nguyen: {name!r}", dropped == 0 and len(kept) == len(words), f"bo {dropped}")
junk_lines = {
    "Y)": [_w("Y)", 20, 0, 20)],
    "C2 A 4": [_w("C2", 14, 0, 20), _w("A", 10, 30, 40), _w("4", 0, 50, 60)],
    "LL1 Ne i": [_w("LL1", 22, 0, 30), _w("Ne", 18, 40, 60), _w("i", 5, 70, 75)],
    "Li]": [_w("Li]", 25, 0, 30)],
}
for name, words in junk_lines.items():
    kept, dropped = O.strip_noise_words(words, 20)
    check(f"N2 dong rac bo ca dong: {name!r}", kept == [], f"giu {kept}")
kept, dropped = O.strip_noise_words(
    [_w("A", 20, 0, 10), _w("4", 15, 20, 30), _w("ELSEVIER", 90, 400, 500), _w("Saunders", 90, 510, 640)], 30
)
check("N3 manh rac xa o dau dong bi cat ('A 4 ELSEVIER')", [k[0] for k in kept] == ["ELSEVIER", "Saunders"], str(kept))
kept, dropped = O.strip_noise_words([_w("PETER", 90, 0, 60), _w("BROWN", 90, 70, 120), _w("—", 30, 125, 135)], 30)
check("N4 gach cuoi dong bi cat", [k[0] for k in kept] == ["PETER", "BROWN"], str(kept))

# ---------------------------------------------------------------- L
inst = {"eng", "vie", "fra", "deu"}
en = [(w, 90) for w in "The patient presented with acute chest pain and shortness of breath".split()]
vi = [(w, 90) for w in "Bệnh nhân nhập viện vì đau ngực cấp và khó thở kéo dài".split()]
fr = [(w, 90) for w in "Le patient présente une douleur thoracique aiguë et une dyspnée depuis deux jours".split()]
check("L1 sach tieng Anh -> en", O.guess_latin_lang(en, inst) == "en")
check("L2 sach tieng Viet -> vi", O.guess_latin_lang(vi, inst) == "vi")
check("L3 sach tieng Phap -> fr", O.guess_latin_lang(fr, inst) == "fr", O.guess_latin_lang(fr, inst))
check("L4 qua it chu -> None (giu eng+vie)", O.guess_latin_lang([("Hi", 90)], inst) is None)
check("L5 fr khong co tessdata -> en (khong chon ngon ngu thieu)", O.guess_latin_lang(fr, {"eng", "vie"}) == "en")

# ---------------------------------------------------------------- E
from app import translator as T  # noqa: E402


class _Fake:
    _note_error = T.Translator._note_error

    def __init__(self):
        self.stats = {"errors": []}


f = _Fake()
for i in range(10):
    f._note_error(f"google: đang bị chặn (còn {596 - i}s)")
f._note_error("libretranslate: lỗi mạng")
check("E1 10 lan chan -> 1 dong (x10)", len(f.stats["errors"]) == 2 and f.stats["errors"][0].endswith("(x10)"),
      str(f.stats["errors"]))
f.stats["errors"] = []
f._note_error("google: đang bị chặn (còn 5s)")
check("E2 danh sach bi xoa -> dem lai tu dau", f.stats["errors"] == ["google: đang bị chặn (còn 5s)"])

# ---------------------------------------------------------------- W
import re  # noqa: E402

from app import quality as Q  # noqa: E402
from app.warn_i18n import render, wmsg  # noqa: E402

VI_DIAC = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]", re.I)
_fr_ok = set("éèêàâçùûôîïëü")
samples = [
    wmsg("qa_brackets", br="()", a=0, b=1),
    "Trang 1 (scan): Kiểm chéo 2 mô hình: 3 từ hai mô hình đọc khác nhau - đã chọn bản tin cậy hơn và tô vàng để bạn liếc lại",
    "Trang 1 (scan): Có 18 chỗ trên trang có nét chữ mà lần đọc đầu bỏ sót - đã đọc lại riêng và tô vàng chữ ở đó (hoặc chữ ngay cạnh) để bạn kiểm tra",
    "Trang 1 (scan): Độ tin cậy trung bình thấp (50.6%) - nên hiệu chỉnh tay",  # cau cu (du an cu)
    "Trang 1 (scan): " + wmsg("ocr_low_conf", c=50.6),
]
for lg in ("en", "fr"):
    for smp in samples:
        out = render(smp, lg)
        bad = [c for c in VI_DIAC.findall(out) if c.lower() not in _fr_ok]
        check(f"W1 canh bao {lg} khong con chu Viet: {smp[:30]!r}", not bad, out[:90])
rep = {"coverage_pct": 100, "pages": [], "warnings": samples}
try:
    for lg in ("en", "fr"):
        txt = Q.format_report(Q.quality_report([], "en", "vi") if hasattr(Q, "quality_report") else rep, lang=lg, src_lang="en")
        bad = [c for c in VI_DIAC.findall(txt) if c.lower() not in _fr_ok]
        check(f"W2 bao cao {lg} rong: khong chu Viet", not bad, "".join(bad)[:40])
except Exception as e:  # noqa: BLE001
    check("W2 format_report chay duoc", False, f"{type(e).__name__}: {e}")

# ---------------------------------------------------------------- B
w = Q.check_paragraph("Total (n = 5", "Tổng (n = 5", "en", "vi")
check("B1 nguon da lech '(' -> khong canh bao ngoac", not any("()" in x for x in w), str(w))
w = Q.check_paragraph("Total (n = 5)", "Tổng (n = 5", "en", "vi")
check("B2 ban dich lam lech ngoac -> van canh bao", any("()" in x for x in w), str(w))

# ---------------------------------------------------------------- P
names = T._proper_name_terms("BAKER AND HOLLOWAY\u2019S ESSENTIALS OF")
check("P1 ten so huu + ten noi AND duoc giu", names.get("HOLLOWAY\u2019S") == "HOLLOWAY" and "BAKER" in names, str(names))
check("P2 dong nha xuat ban giu nguyen", T._is_publisher_line("ELSEVIER Saunders"))
check("P3 dong tieu de thuong KHONG phai nha xuat ban", not T._is_publisher_line("SEVENTH EDITION"))
check("P4 'The patient's' khong bi coi la ten", T._proper_name_terms("The patient's blood pressure") == {})
check("P5 'It's' khong bi coi la ten", T._proper_name_terms("It's important") == {})
check("P6 _argos_translate('ELSEVIER Saunders') tra nguyen (khong goi mo hinh)",
      T._argos_translate("ELSEVIER Saunders", "en", "vi") == "ELSEVIER Saunders")
check("P7 danh sach tac gia tra nguyen",
      T._argos_translate("JOHN A. SMITH | MARY P. JONES", "en", "vi") == "JOHN A. SMITH | MARY P. JONES")

# ---------------------------------------------------------------- O
import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import pdf_translate as PT  # noqa: E402


class _FailTr:
    def translate_paragraph(self, *a, **k):
        raise RuntimeError("all providers down")


class _SameTr:
    def translate_paragraph(self, text, *a, **k):
        return text


def _overlay(tr, text="Hello world", conf=90):
    doc = fitz.open()
    page = doc.new_page(width=200, height=100)
    img = Image.new("RGB", (400, 200), (200, 30, 30))
    blocks = [{"text": text, "bbox": [20, 20, 300, 60], "conf": conf,
               "words": [{"text": t, "conf": conf} for t in text.split()]}]
    rep = PT._new_report("x.pdf", 1)
    sdoc = fitz.open()
    PT._overlay_ocr_blocks(page, img, blocks, tr, {}, rep, 0, "en", "vi", "medical", None, "latin", False,
                           0.5, 0.5, sdoc)
    return page, rep


page, rep = _overlay(_FailTr())
check("O1 dich loi -> khong ve hinh che nao", len(page.get_drawings()) == 0, str(len(page.get_drawings())))
check("O2 dich loi -> van co lop chu VO HINH de tim kiem", "Hello" in page.get_text(), page.get_text()[:40])
check("O3 dich loi -> dem 1 khoi chua dich", rep["skipped_blocks"] == 1 and rep["translated_blocks"] == 0, str(rep["skipped_blocks"]))
page, rep = _overlay(_SameTr(), "ELSEVIER Saunders")
check("O4 ban dich giong goc -> khong che anh, tinh la da dich",
      len(page.get_drawings()) == 0 and rep["translated_blocks"] == 1, f"{len(page.get_drawings())} {rep['translated_blocks']}")
check("O5 dong conf thap nhung moi tu la chu that -> duoc dich",
      PT._ocr_conf_ok({"conf": 40, "words": [{"text": "CLINICAL", "conf": 40}]}))
check("O6 dong conf thap co manh rac -> giu nguyen",
      not PT._ocr_conf_ok({"conf": 40, "words": [{"text": "CLINICAL", "conf": 40}, {"text": "=", "conf": 10}]}))

check("O7 nen hong dam cua bia that -> chu TRANG (WCAG tuyen tinh)",
      PT._text_color_for_bg((0.55, 0.15, 0.35)) == (1.0, 1.0, 1.0))
check("O8 nen vang nhat -> chu den", PT._text_color_for_bg((1.0, 0.95, 0.6)) == (0.0, 0.0, 0.0))
_src_pt = open(PT.__file__, encoding="utf-8").read()
check("O9 trang scan 'Tu nhan dien': dung ngon ngu OCR da nhan dien lam ngon ngu goc",
      'dict(opts, src_lang=res["ocr_lang_detected"])' in _src_pt)

from app.translator import _argos_translate as _AT

check("N9 ca dong la thuat ngu tu dien -> dung tu dien, giu IN HOA",
      _AT("IMMUNOLOGY", "en", "vi", terms={"immunology": "miễn dịch"}) == "MIỄN DỊCH")
check("N10 ten nha xuat ban giu nguyen hoa/thuong", _AT("ELSEVIER Saunders", "en", "vi") == "ELSEVIER Saunders")

# ---- T: tieu de nhieu dong dich ca cum (bia that: CLINICAL / IMMUNOLOGY)
_tb = [
    {"text": "BAKER AND HOLLOWAY’S ESSENTIALS OF", "bbox": (1000, 300, 2360, 380), "conf": 90},
    {"text": "CLINICAL", "bbox": (1678, 376, 2359, 529), "conf": 90},
    {"text": "IMMUNOLOGY", "bbox": (1420, 545, 2359, 700), "conf": 90},
    {"text": "JOHN A. SMITH | MARY P. JONES", "bbox": (900, 760, 2360, 820), "conf": 90},
]
check("T1 2 dong tieu de cung co chu -> 1 nhom; dong co chu khac khong gop",
      PT.ocr_title_groups(_tb) == [[1, 2]], str(PT.ocr_title_groups(_tb)))
_prose = [
    {"text": "The patient was admitted with fever.", "bbox": (100, 100, 900, 140), "conf": 90},
    {"text": "Blood cultures were taken.", "bbox": (100, 150, 700, 190), "conf": 90},
]
check("T2 dong van xuoi KHONG gop (giu dich tung dong)", PT.ocr_title_groups(_prose) == [])
check("T3 chia ban dich theo ty le dong goc",
      PT.split_by_weights("MIỄN DỊCH HỌC LÂM SÀNG", [8, 10]) == ["MIỄN DỊCH", "HỌC LÂM SÀNG"],
      str(PT.split_by_weights("MIỄN DỊCH HỌC LÂM SÀNG", [8, 10])))
check("T4 it tu hon so dong -> None (dich tung dong)", PT.split_by_weights("A", [3, 3]) is None)


class _TrT:
    def __init__(self):
        self.calls = []

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general", **kw):
        self.calls.append(text)
        return {"CLINICAL IMMUNOLOGY": "Miễn dịch học lâm sàng"}.get(text, text)


_tt = _TrT()
_rep = {"warnings": [], "failure_reasons": __import__("collections").Counter()}
try:
    _pre = PT._translate_title_groups(_tb, _tt, "en", "vi", {}, "general", _rep, 0)
except Exception as _e:  # noqa: BLE001
    _pre = {"err": repr(_e)}
check("T5 dich 'CLINICAL IMMUNOLOGY' 1 lan, chia lai, giu IN HOA",
      _pre == {1: "MIỄN DỊCH HỌC", 2: "LÂM SÀNG"}, f"{_pre} calls={_tt.calls}")
from app.medical import MEDICAL_GLOSSARY as _MG

check("T6 offline: tu dien co 'clinical immunology'",
      _AT("CLINICAL IMMUNOLOGY", "en", "vi", terms=dict(_MG)) == "MIỄN DỊCH HỌC LÂM SÀNG")

# ---- V: dau thanh theo net muc (CI #45 Times New Roman 7.11 "thế" -> "thể")
# anh CI #45 luu dang base64 (adapter push GitHub chi nhan UTF-8; giong ci37_ja_msgothic.png.b64)
import base64 as _b64
import hashlib as _hl
import io as _io

import numpy as _np
from PIL import Image as _Img
from PIL import ImageDraw as _IDraw
from PIL import ImageFont as _IFont

from app import ocr_engine as _OE

_fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "real", "ci45_vi_times.png.b64")
with open(_fx, "rb") as _f:
    _png = _b64.b64decode(_f.read())
check("V0 anh CI #45 giai ma dung SHA-256",
      _hl.sha256(_png).hexdigest() == "3fb0b7c16f9e220993da0a1377bbf6baaab1f12ad200bb224c16087ac4a8fc26",
      _hl.sha256(_png).hexdigest())
_im = _Img.open(_io.BytesIO(_png)).convert("RGB")
# hang chu dau tien cua anh CI (bbox do tu log CI #45: 'thế' (885,221,929,256))
_ink = _np.asarray(_im.convert("L")) < 128
_cols = _np.flatnonzero(_ink[215:262].any(axis=0))
_line = [
    {"text": "Suy", "bbox": (int(_cols[0]), 215, 700, 262), "conf": 90, "key": 1},
    {"text": "thể", "bbox": (885, 221, 929, 256), "conf": 40, "key": 1,
     "crosscheck": ("thế", "thể", "thể", "thế", "thế")},
    {"text": "giới.", "bbox": (940, 215, int(_cols[-1]) + 1, 262), "conf": 90, "key": 1},
]
_n = _OE.resolve_tone_votes(_im, _line)
check("V1 anh CI #45: net dau la sac -> chon 'thế' (bo phieu ra 'thể')",
      _line[1]["text"] == "thế" and _n == 1, f"{_line[1]} n={_n}")
check("V2 tu van to vang (conf giu muc canh bao)", _line[1]["conf"] <= _OE.CROSSCHECK_FLAG_CONF)


def _render_word(word, fontp, size=46):
    f = _IFont.truetype(fontp, size)
    pre = "anh hon "
    W = int(f.getlength(pre + word)) + 40
    im = _Img.new("RGB", (W, size * 3), "white")
    d = _IDraw.Draw(im)
    d.text((20, size), pre + word, font=f, fill="black")
    x = 20 + f.getlength(pre)
    bb = d.textbbox((x, size), word, font=f)
    bb0 = d.textbbox((20, size), pre.strip(), font=f)
    return im, [{"text": "anh", "bbox": bb0, "conf": 90, "key": 1}, {"text": word, "bbox": bb, "conf": 90, "key": 1}]


_ser = _isolate.find_test_font("serif")
if _ser and os.path.exists(_ser):
    _im2, _ws = _render_word("thể", _ser)
    _ws[1]["crosscheck"] = ("thể", "thế")
    _OE.resolve_tone_votes(_im2, _ws)
    check("V3 dau HOI that ('thể') -> khong lat thanh 'thế'", _ws[1]["text"] == "thể", str(_ws[1]))
    _im3, _ws3 = _render_word("người", _ser)
    _ws3[1]["text"] = "ngưởi"
    _ws3[1]["crosscheck"] = ("ngưởi", "người")
    _OE.resolve_tone_votes(_im3, _ws3)
    check("V4 dau huyen that: bo phieu ra 'ngưởi' -> 'người'", _ws3[1]["text"] == "người", str(_ws3[1]))
_ws5 = [{"text": "thể", "bbox": (885, 221, 929, 256), "conf": 40, "key": 1,
         "crosscheck": ("thể", "thề")}]
check("V5 ung vien khac nhau ngoai dau thanh khong dung (chi so sanh dau thanh)",
      _OE._strip_tones("thế") == _OE._strip_tones("thể") == "thê")
check("V6 net thang xien len phai = sac, xuong phai = huyen",
      _OE.tone_mark_shape(_np.eye(8, dtype=bool)[::-1], 20) == "sac"
      and _OE.tone_mark_shape(_np.eye(8, dtype=bool), 20) == "huyen")
check("V7 chu qua nho (x-height < 14) -> khong doan",
      _OE.tone_mark_shape(_np.eye(8, dtype=bool), 10) is None)

# ---- N: dong chi co don vi bi kiem cheo ha conf 40 van GIU (bench vi)
check("N11 dong 'mmHg.' conf 40 (kiem cheo) -> giu, khong coi la rac",
      _OE.strip_noise_words([("mmHg.", 40.0, 10, True, 120)], 40)[0] != [])
check("N12 1 chu cai don conf 40 van la rac", _OE.strip_noise_words([("L", 40.0, 10, True, 30)], 40)[0] == [])
check("N13 don vi 'mmHg.' conf 5 (kiem cheo 'mmHpg.') van GIU",
      _OE.strip_noise_words([("mmHg.", 5.3, 10, True, 120)], 40)[0] != [])
check("N14 don vi 1 chu 'g' conf 5 van la rac",
      _OE.strip_noise_words([("g", 5.3, 10, True, 30)], 40)[0] == [])
check("N18 don vi 'mmHg.' conf 4, KHONG kiem cheo, van GIU",
      _OE.strip_noise_words([("mmHg.", 4.0, 10, False, 120)], 40)[0] != [])
# ---- N15: bo phieu don vi do - mo hinh tot doc sai co he thong
_w = [{"text": "x", "conf": 85.0, "bbox": (0, 0, 10, 10), "key": 0}]
_vw = [[{"text": "mmHụg.", "conf": 40.1, "bbox": (0, 0, 10, 10), "key": 0}],
       [{"text": "mmHụg.", "conf": 40.1, "bbox": (0, 0, 10, 10), "key": 0}],
       [{"text": "mmHg.", "conf": 85.0, "bbox": (0, 0, 10, 10), "key": 0}]]
_voted, _nd = _OE.vote_words(
    [{"text": "mmHg.", "conf": 85.0, "bbox": (0, 0, 10, 10), "key": 0}],
    _vw, weights=[1.5, 1.0, 1.0])
check("N15 bo phieu: don vi 'mmHg.' thang 'mmHụg.' khi best doc sai he thong",
      _voted[0]["text"] == "mmHg.", repr(_voted[0]["text"]))
# ---- N16: dau huyen cung de nham - to vang khi trang khong du net
# ---- N17: ky tu la trong tu Latin ("mmH£g")
_w17 = [{"text": "mmH£g", "conf": 90.0, "words": [{"text": "mmH£g", "conf": 90.0}]}]
_fg17 = _OE.flag_suspicious_chars(_w17)
check("N17 tu chua ky tu £ ('mmH£g') duoc to vang", _fg17 == ["mmH£g"] and _w17[0]["words"][0]["conf"] == 40.0,
      repr(_fg17))
_w16 = [{"text": "tìm", "conf": 96.0, "words": [{"text": "tìm", "conf": 96.0}]}]
_fg16 = _OE.flag_ambiguous_tones(_w16)
check("N16 tu co dau huyen ('tìm') duoc to vang", _fg16 == ["tìm"] and _w16[0]["words"][0]["conf"] == 40.0,
      repr(_fg16))

# ---- D: so "1" dung rieng truoc don vi doc thanh "|" (bench mo_nhe, Times)
check("D1 'increased to | g.' -> '1 g' (lieu thuoc)",
      _OE.fix_digit_lookalikes("may be increased to | g. Patients")[0] == "may be increased to 1 g. Patients")
check("D2 bang ke cot 'Dose | mg/kg | route' khong bi doi",
      _OE.fix_digit_lookalikes("Dose | mg/kg | route")[0] == "Dose | mg/kg | route")
check("D3 '|' khong dung truoc don vi -> giu", _OE.fix_digit_lookalikes("increased to | gram")[0] == "increased to | gram")

# ---- I: xoa net chu bang inpaint (port VI pdf2zh/ocr.py)
from app.ocr_inpaint import clean_line_patch as _clp

_imw = _Img.new("RGB", (900, 120), (180, 40, 90))
_IDraw.Draw(_imw).text((20, 30), "CLINICAL", fill="white",
                       font=_IFont.truetype(_isolate.find_test_font("sans"), 56))
_r = _clp(_imw, (18, 30, 330, 100), (14, 26, 334, 104))
check("I1 chu trang tren nen mau -> xoa duoc (PNG + mau nen)", _r is not None and len(_r[1]) == 3)
if _r:
    import io as _io
    _p = _np.asarray(_Img.open(_io.BytesIO(_r[0])).convert("L")).astype(float)
    check("I2 sau xoa: khong con net chu sang (do lech nen < 40)", float(_np.abs(_p - _p.mean()).max()) < 40,
          f"max dev {float(_np.abs(_p - _p.mean()).max()):.1f}")
check("I3 vung rong / loi -> None (quay ve che 1 mau)", _clp(_imw, (5, 5, 6, 6), (5, 5, 6, 6)) is None)
_src_ip = open(os.path.join(os.path.dirname(PT.__file__), "ocr_inpaint.py"), encoding="utf-8").read()
check("I4 header port VI-Translate + AGPL", "Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0)" in _src_ip)
# ---- I5: bong ma sau inpaint (bia sach thu nghiem: dong nho SEVENTH, nen gradient)
from app.ocr_inpaint import OcrLine as _OL
from app.ocr_inpaint import _ghost_fraction as _gf

_img_g = _Img.new("RGB", (600, 60), (170, 60, 90))
_IDraw.Draw(_img_g).text((10, 10), "SEVENTH EDITION", fill="white",
                        font=_IFont.truetype(_isolate.find_test_font("sans"), 32))
_rg = _clp(_img_g, (10, 10, 400, 50), (10, 10, 400, 50))
check("I5 dong nho tren nen mau: xoa sach, khong con bong ma (ghost < 0.5%)",
      _rg is not None, "None")
if _rg:
    import io as _io2
    _pg = _np.asarray(_Img.open(_io2.BytesIO(_rg[0])).convert("RGB"))
    _ln = _OL("", ((10, 10), (400, 10), (400, 50), (10, 50)), 1.0)
    check("I6 _ghost_fraction cua ban xoa < 0.5%", _gf(_pg, _ln) <= 0.005, str(_gf(_pg, _ln)))

# ---- A: kiem chung sau xuat khong bao loi anh va inpaint la "mat/them anh"
import tempfile as _tf

import fitz as _fz

from app.output_audit import audit_layout_pdf as _aud

_d = _tf.mkdtemp()
_s = _fz.open()
_s.new_page(width=300, height=300)
_s.save(os.path.join(_d, "s.pdf"))
_o = _fz.open()
_pg = _o.new_page(width=300, height=300)
_bio = __import__("io").BytesIO()
_Img.new("RGB", (40, 10), (200, 0, 0)).save(_bio, "PNG")
_pg.insert_image(_fz.Rect(10, 10, 50, 20), stream=_bio.getvalue())
_o.save(os.path.join(_d, "o.pdf"))
_e1 = [e["code"] for e in _aud(os.path.join(_d, "s.pdf"), os.path.join(_d, "o.pdf"))["errors"]]
_e2 = [e["code"] for e in _aud(os.path.join(_d, "s.pdf"), os.path.join(_d, "o.pdf"), {0: 1})["errors"]]
check("A1 anh la khong khai bao -> E-IMAGE-COUNT; anh inpaint da dem -> khong loi",
      "E-IMAGE-COUNT" in _e1 and "E-IMAGE-COUNT" not in _e2, f"{_e1} {_e2}")

# ---------------------------------------------------------------- G
from fake_cdp import FakeCdpServer  # noqa: E402

from app import google_browser as GB  # noqa: E402
from app import system_browser as SB  # noqa: E402

v = GB.page_verdict({"url": "https://translate.google.com/m?sl=en&tl=vi&q=One", "result": "Hai"},
                    {"sl": "en", "tl": "vi", "q": "Two"})
check("G0 ket qua cua cau TRUOC khong duoc nhan (page_verdict)", v[0] == "loading", str(v))
v = GB.page_verdict({"url": "chrome-error://chromewebdata/", "result": None, "body": "ERR_INTERNET_DISCONNECTED"},
                    {"sl": "en", "tl": "vi", "q": "x"})
check("G0b trang loi mang -> 'network' (cho, khong dong)", v[0] == "network", str(v))

prof = tempfile.mkdtemp(prefix="sd prof (x) ")
srv = FakeCdpServer(mode="ok", user_data_dir=prof).start()
drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
cli = SB.SystemBrowserClient(drv, label="Fake Chrome")
cli.start()
check("G1 trinh duyet dang chay -> NOI LAI, khong mo cai thu 2", getattr(drv, "reattached", False) and drv.proc is None)
outs = [cli.translate(f"line {i}", "en", "vi", timeout=30) for i in range(100)]
check("G2 100 lan dich lien tiep cung 1 tab", outs[-1] == "Xin chào [line 99]" and len(srv.targets) == 1,
      f"{outs[-1]!r} tabs={len(srv.targets)}")
check("G3 khong bao gio thu nho cua so", srv.window_state == "normal" and not any(
    m == "Browser.setWindowBounds" and (p or {}).get("bounds", {}).get("windowState") == "minimized" for m, p in srv.log))
cli.close()  # = cuoi dot / thoat app
check("G4 dong client (cuoi dot / thoat app) KHONG gui Browser.close", not any(m == "Browser.close" for m, _ in srv.log)
      and not srv.closed.is_set())
check("G5 khong dong tab Google", not any(m == "Target.closeTarget" for m, _ in srv.log))
# mo app lan sau: noi lai cung trinh duyet, cung tab
drv2 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof)
cli2 = SB.SystemBrowserClient(drv2, label="Fake Chrome")
cli2.start()
check("G6 mo app lai -> noi vao CUNG trinh duyet + cung tab", drv2.reattached and drv2.target_id == drv.target_id,
      f"{drv2.target_id} vs {drv.target_id}")
# mat mang 60 s: van giu cua so, dich tiep khi co mang
srv.polls = 0
srv.offline_polls = 120  # poll 0.5 s -> ~60 s
t0 = time.time()
out = cli2.translate("after outage", "en", "vi", timeout=600)
dt = time.time() - t0
check("G7 mat mang ~60 s -> cung cua so dich tiep duoc", out == "Xin chào [after outage]" and dt >= 55,
      f"{out!r} {dt:.0f}s")
check("G8 mat mang khong dong tab/trinh duyet", len(srv.targets) == 1 and not srv.closed.is_set())
check("G8b is_open True khi tab con", cli2.is_open())
# user tu dong tab Google
srv.targets.pop(drv2.target_id, None)
check("G9 user dong tab -> is_open False", not cli2.is_open())
try:
    cli2.translate("x", "en", "vi", timeout=20)
    check("G10 dich khi user da dong -> bao Unavailable (khong treo)", False)
except GB.GoogleBrowserUnavailableError:
    check("G10 dich khi user da dong -> bao Unavailable (khong treo)", True)
srv.closed.set()

# File DevToolsActivePort cu tro toi cong cua CHUONG TRINH KHAC (Chrome bi
# kill / mat dien, cong bi dung lai) hoac trinh duyet dang tat dan sau khi
# user dong: noi lai that bai -> bo file cu, mo trinh duyet MOI (1 lan).
import socket as _sock  # noqa: E402

_dummy = _sock.socket()
_dummy.bind(("127.0.0.1", 0))
_dummy.listen(5)
_dport = _dummy.getsockname()[1]


def _accept_close():
    while True:
        try:
            c, _ = _dummy.accept()
            c.close()
        except OSError:
            return


__import__("threading").Thread(target=_accept_close, daemon=True).start()
prof3 = tempfile.mkdtemp(prefix="sd stale ")
with open(os.path.join(prof3, SB.DEVTOOLS_PORT_FILE), "w") as _f:
    _f.write(f"{_dport}\n/devtools/browser/stale\n")
_launched = []


class _P:
    def poll(self):
        return None


def _fake_popen(args, **kw):
    _launched.append(args)
    FakeCdpServer(mode="ok", user_data_dir=prof3).start()
    return _P()


drv3 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof3, popen=_fake_popen)
cli3 = SB.SystemBrowserClient(drv3, label="Fake Chrome")
try:
    cli3.start()
    _o3 = cli3.translate("stale", "en", "vi", timeout=30)
except Exception as _e:  # noqa: BLE001
    _o3 = repr(_e)
check("G11 file cong cu (cong cua chuong trinh khac) -> mo trinh duyet moi, dich duoc",
      _o3 == "Xin chào [stale]" and len(_launched) == 1, f"{_o3!r} launched={len(_launched)}")
_dummy.close()
_src_sb = open(SB.__file__, encoding="utf-8").read()
check("G12 Windows: tach khoi job (CREATE_BREAKAWAY_FROM_JOB) + chay lai neu bi tu choi",
      "0x01000000" in _src_sb and "except PermissionError" in _src_sb)


# Translator: mo lai 1 lan + bao user; cuoi dot khong dong
class _Cli:
    instances = []

    def __init__(self, on_verification_needed=None):
        _Cli.instances.append(self)
        self.alive = True
        self.closed = False
        self.shown = 0

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        if not self.alive:
            raise GB.GoogleBrowserUnavailableError("Cửa sổ Google Dịch đã bị đóng")
        return "VI " + text

    def is_open(self):
        return self.alive

    def show(self):
        self.shown += 1

    def cancel(self):
        pass

    def close(self):
        self.closed = True


tr = T.Translator({"providers": ["google"]}, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                  browser_client_factory=_Cli)
tr._browser_unavailable = False
w1 = tr._get_browser_worker()
check("G11 status 'open' khi cua so mo", tr.google_window_status() == "open")
ok, _lab = tr.open_google_window()
check("G12 nut Mo cua so: cua so dang mo -> dua len truoc, KHONG tao cai thu 2",
      ok and len(_Cli.instances) == 1 and w1.shown == 1, f"{len(_Cli.instances)} shown={w1.shown}")
w1.alive = False
check("G13 user dong -> status 'closed'", tr.google_window_status() == "closed")
src_gui = open(os.path.join(os.path.dirname(__file__), "..", "app", "gui.py"), encoding="utf-8").read()
blk = src_gui.split("dot xong KHONG dong cua so Google")[0][-400:] if "dot xong KHONG dong cua so Google" in src_gui else ""
check("G14 GUI cuoi dot khong goi close_browser_worker", "dot xong KHONG dong cua so Google" in src_gui
      and "close_browser_worker" not in blk)


# ---------------------------------------------------------------- N19/N20
# Bench after5 en blur_heavy 200: flag_suspicious_chars dat TRUOC khi khoi
# tao tone_flagged -> UnboundLocalError -> ocr_page mat CA trang. N17 chi goi
# ham rieng le nen khong bat duoc. Day la test TICH HOP qua ocr_page that,
# ep nhanh "ky tu la" chay, va kiem dau cach giua cac tu.
import shutil as _sh  # noqa: E402

_tess = os.environ.get("SACHDICH_TEST_TESSERACT") or _sh.which("tesseract")
if _tess:
    from PIL import Image as _Im  # noqa: E402
    from PIL import ImageDraw as _ImD
    from PIL import ImageFont as _ImF

    from app import config as _CFG  # noqa: E402
    _img = _Im.new("RGB", (1700, 320), "white")
    _d = _ImD.Draw(_img)
    _fp = None
    for _c in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
               "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
               _isolate.find_test_font("serif") or ""):
        if os.path.exists(_c):
            _fp = _c
            break
    _f = _ImF.truetype(_fp, 44) if _fp else _ImF.load_default()
    _d.text((40, 40), "Heart failure is a common clinical syndrome", fill="black", font=_f)
    _d.text((40, 160), "Blood pressure was 120/80 mmHg at rest.", fill="black", font=_f)
    _orig_fs = _OE.flag_suspicious_chars
    _OE.flag_suspicious_chars = lambda blocks, **k: ["£"]  # ep nhanh chay
    try:
        _err = None
        try:
            _r19 = _OE.ocr_page(_img, "en", dict(_CFG.DEFAULT_SETTINGS), _tess)
        except Exception as _e:  # noqa: BLE001
            _r19, _err = {"text": ""}, f"{type(_e).__name__}: {_e}"
    finally:
        _OE.flag_suspicious_chars = _orig_fs
    _t19 = (_r19.get("text") or "").strip()
    check("N19 ocr_page: nhanh flag_suspicious_chars khong lam mat trang (khong exception, co chu)",
          _err is None and len(_t19) > 20, f"err={_err} len={len(_t19)}")
    _words19 = _t19.split()
    _nospace = [w for w in _words19 if len(w) > 18]
    check("N20 ocr_page: con dau cach giua cac tu (khong co 'tu' dai >18 ky tu, >=10 tu)",
          len(_words19) >= 10 and not _nospace and "failure is" in _t19,
          f"{len(_words19)} words, long={_nospace[:2]} text={_t19[:80]!r}")
else:
    check("N19/N20 bo qua: khong co tesseract", False, "can tesseract de chay test tich hop")

# ---------------------------------------------------------------- N21: tu dien phan xu dau thanh
from app.vi_lexicon import VI_WORDS as _VW  # noqa: E402

_w21 = [
    {"text": "tuối", "crosscheck": ["tuối", "tuổi"]},          # khong hop le -> tuổi
    {"text": "tuối,", "crosscheck": ["tuối,", "tuổi,"]},        # giu dau cau
    {"text": "thế", "crosscheck": ["thế", "thể"]},              # ca 2 hop le -> giu
    {"text": "Chấn", "crosscheck": ["Chấn", "Chẩn"]},           # ca 2 hop le -> giu
    {"text": "xyź", "crosscheck": ["xyź", "xyz̉"]},              # ca 2 khong co -> giu
    {"text": "tuối", "crosscheck": ["tuối", "tuổi"], "tone_resolved": True},  # net muc da quyet -> giu
]
_n21 = O._lexicon_tone_votes([(w, sorted(set(w["crosscheck"]))) for w in _w21])
check("N21 tu dien vie: 'tuối' (khong hop le) -> 'tuổi' (cach doc cua chinh view), giu dau cau",
      _w21[0]["text"] == "tuổi" and _w21[1]["text"] == "tuổi," and _n21 == 2, f"{[w['text'] for w in _w21]}")
check("N21b tu dien vie: ca 2 hop le / ca 2 khong co / net muc da quyet -> KHONG doi",
      [w["text"] for w in _w21[2:]] == ["thế", "Chấn", "xyź", "tuối"])
check("N21c tu dien co am tiet y khoa (khuỷu, suyễn, đờm) va tu thuong (tuổi, thể, phổi)",
      all(x in _VW for x in ("khuỷu", "suyễn", "đờm", "tuổi", "thể", "phổi")) and "tuối" not in _VW)

# N22 - user 15:37 "Vẫn phải dịch tiêu đề đầu trang": header/footer chay duoc dich.
from app.layout import filter_header_footer as _hff  # noqa: E402

_hdr = [
    {"text": "Antimicrobial Therapy 287", "bbox": (60, 18, 400, 34)},
    {"text": "CLINICAL IMMUNOLOGY", "bbox": (60, 18, 300, 32)},
    {"text": "SÁCH DỊCH PRO", "bbox": (50, 20, 250, 32)},
    {"text": "Chapter 12 · Heart failure", "bbox": (60, 1150, 400, 1166)},
    {"text": "287", "bbox": (520, 18, 545, 34)},
    {"text": "Page 3 of 300", "bbox": (250, 1170, 350, 1186)},
    {"text": "Body text of the page goes here.", "bbox": (60, 400, 540, 416)},
]
_k, _r = _hff(_hdr, 1200)
_kt = [b["text"] for b in _k]
_rt = [b["text"] for b in _r]
check("N22 header/footer chay duoc giu lai de dich (ca chu thuong lan VIET HOA)",
      all(t in _kt for t in ("Antimicrobial Therapy 287", "CLINICAL IMMUNOLOGY",
                             "SÁCH DỊCH PRO", "Chapter 12 · Heart failure")), str(_rt))
# fix45 final (S2): user rule "header/footer PHAI dich" -> "Page 3 of 300" duoc
# GIU LAI de dich (vao _kt), chi so trang THUAN ("287") moi bi loc.
check("N22b chi so trang thuan o mep trang moi giu nguyen (khong dich)",
      sorted(_rt) == ["287"] and "Page 3 of 300" in _kt, str(_rt))
check("N22c vi tri header khong doi (bbox giu nguyen)",
      next(b for b in _k if b["text"] == "CLINICAL IMMUNOLOGY")["bbox"] == (60, 18, 300, 32))

# N23 - H13 (bench vi scan 200 CHI fast: "suy tim" -> "suy tìm" khong to vang).
from app.ocr_engine import fix_medical_tone_variants as _fmt  # noqa: E402


def _b23(ts, key=(0, 0)):
    return [{"words": [{"text": t, "key": key, "conf": 96} for t in ts]}]


_x = _b23(["Với", "suy", "tìm", "phân"])
_r23 = _fmt(_x)
# FIXEYE-4 (ROOTCAUSE RC3, "Da dày" -> "Dạ dày"): OCR KHONG BAO GIO tu thay chu - chi TO VANG + goi y.
check("N23 'suy tìm' (sai dau) -> TO VANG + goi y 'tim', chu giu nguyen (FIXEYE-4 RC3)",
      len(_r23) == 1 and _x[0]["words"][2]["text"] == "tìm" and _x[0]["words"][2].get("tone_suggest") == "tim"
      and _x[0]["words"][2]["conf"] <= 40, str(_x))
_x = _b23(["viêm", "phối,", "mắc"])
_fmt(_x)
check("N23b 'viêm phối,' -> goi y 'phổi,' giu dau cau, chu giu nguyen", _x[0]["words"][1].get("tone_suggest") == "phổi,"
      and _x[0]["words"][1]["text"] == "phối,", str(_x))
_x = _b23(["đi", "tìm", "người", "suy", "tim"])
check("N23c chu dung / khong phai thuat ngu -> KHONG doi, khong to vang",
      _fmt(_x) == [] and all(w["conf"] == 96 for w in _x[0]["words"]))
_x = [{"words": [{"text": "suy", "key": (0, 0), "conf": 96}, {"text": "tìm", "key": (0, 1), "conf": 96}]}]
check("N23d khac dong -> khong ghep cap", _fmt(_x) == [])
_x = _b23(["Với", "suy", "tìm", "phân"])
_x[0]["text"] = "Với suy tìm phân\nsuất tống máu"
_fmt(_x)
check("N23f text cua block giu NGUYEN (khong sua chu)", _x[0]["text"] == "Với suy tìm phân\nsuất tống máu",
      repr(_x[0]["text"]))
_x = _b23(["SUY", "TÌM"])
_fmt(_x)
check("N23e goi y giu kieu chu HOA", _x[0]["words"][1].get("tone_suggest") == "TIM", str(_x))

# N24 - to vang hang loat (moi chu co dau) chi khi trang tieng Viet THAT SU mo.
check("N24 nguong to vang dau tieng Viet: blur_heavy 54 / mo 1.0px 108 < nguong < scan 203-261",
      54 < 108 < _OE.VI_TONE_BLUR_THRESHOLD < 203 and _OE.VI_TONE_BLUR_THRESHOLD <= _OE.BLUR_SHARPNESS_THRESHOLD)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}" if not failed else f"\nFAILED {len(failed)}: {failed}")
sys.exit(1 if failed else 0)
