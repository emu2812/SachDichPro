"""fix45 p3 - hoi quy cho cac loi DO THAT (v166-gate/fix45/p3, h6h9):

  M  ma ICD / ky hieu xet nghiem doc nham (I50.9->150.9, I16.1->116.1,
     ClCr->CICr, HbA1c->HbA lc): sua co ngu canh + TO VANG, khong im lang;
     KHONG dong vao B12/SpO2/I10/S00/O80 va so lieu co don vi (150.9 kg).
  D  ten thuoc theo goc INN (labetalol, hydrochlorothiazide...) duoc nhan ra
     + che truoc dich; tu thuong (concept, cholesterol, servir, américaine)
     KHONG bi coi la thuoc.
  Q  cong kiem offline: "objectif tensionnel" -> "Ống kính căng thẳng" bi
     loai; mat "mục tiêu"; CVID -> "lòng đất"; labetalol -> "thí nghiệm";
     ban dich DUNG khong bi loai; "container" (tu dien logistics) khong bi
     coi la chua dich; angiotensin/succinate/troponin giu Latin hop le.
  S  ha chu dong IN HOA khong pha ma che "__SD0__".
  T  bang tren trang scan: mat na duong ke + tach o.
  P  gop dong van xuoi thanh doan (trang scan) + rai chu vao dong goc.
  F  xoa chu tren nen don: khong con vet loang.

Chay: python tests/test_fix45_p3.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("  ok  " if cond else "  FAIL ") + name + ("" if cond else f"  -> {detail}"))


# ------------------------------------------------------------------ M
from app.ocr_engine import fix_digit_lookalikes, fix_medical_codes  # noqa: E402


def _blk(t):
    return [{"text": t, "conf": 90, "words": [{"text": x, "conf": 90} for x in t.split()]}]


def _run(t):
    b = _blk(t)
    n, fl = fix_medical_codes(b)
    return b[0], n, fl


b, n, fl = _run("* ICD-10 150.9 heart failure, J18.9 pneumonia")
check("M1 FIX-F9 NOGUESS: ICD-10 150.9 GIU NGUYEN + to vang (khong sua thanh I50.9)", "150.9" in b["text"] and "I50.9" not in b["text"] and fl == ["150.9"] and b["words"][2].get("flag_noguess") == "I50.9", b)
b, n, fl = _run("Severe hypertension with organ damage (ICD-10 116.1) needs urgent referral")
check("M2 FIX-F9 NOGUESS: (ICD-10 116.1) GIU NGUYEN + to vang", "(ICD-10 116.1)" in b["text"] and "I16.1" not in b["text"] and fl and any(w.get("flag_noguess", "").startswith("I16.1") for w in b["words"]), b["text"])
b, n, fl = _run("Si CICr < 30 mL/min")
check("M3 FIX-F9 NOGUESS: CICr GIU NGUYEN + to vang", b["text"] == "Si CICr < 30 mL/min" and fl == ["CICr"] and b["words"][1].get("flag_noguess") == "ClCr", b["text"])
b, n, fl = _run("Reference ranges: HbA lc < 7.0%")
check("M4 FIX-F9 NOGUESS: HbA lc GIU NGUYEN (khong gop) + to vang", "HbA lc < 7.0%" in b["text"] and len(b["words"]) == 6 and "HbA" in fl and "lc" in fl, b)
b, n, fl = _run("HbA < 7.0%")
check("M5 HbA mat '1c' -> KHONG doan, chi to vang", b["text"] == "HbA < 7.0%" and fl == ["HbA"], (b, fl))
b, n, fl = _run("weight 150.9 kg and 110 mmHg")
check("M6 so lieu co don vi (khong ngu canh ICD) -> khong doi", n == 0 and not fl and b["text"] == "weight 150.9 kg and 110 mmHg", b)
b, n, fl = _run("ICD-10 I10 hypertension, B12 deficiency SpO2 92%")
check("M7 I10/B12/SpO2 dung -> khong doi", n == 0 and b["text"] == "ICD-10 I10 hypertension, B12 deficiency SpO2 92%", b)
b, n, fl = _run("ICD-10 codes: 110 patients")
check("M8 ngu canh ICD nhung khong chac (110 patients) -> chi to vang, khong doi", b["text"] == "ICD-10 codes: 110 patients" and fl == ["110"], (b, fl))
b, n, fl = _run("ICD-10 codes: 150.9 mg")
check("M9 so + don vi trong dong ICD -> khong doi", n == 0 and "150.9 mg" in b["text"], b)
check("M10 fix_digit_lookalikes giu B12 SpO2 I10 S00 O80", fix_digit_lookalikes("B12 SpO2 I10 S00 O80")[0] == "B12 SpO2 I10 S00 O80")

# ------------------------------------------------------------------ D
from app.medical import _is_drug, protect_medical_text  # noqa: E402

for w in (
    "labetalol hydrochlorothiazide spironolactone sacubitril hydralazine carvedilol nebivolol "
    "indapamide dapagliflozin sitagliptin semaglutide salmeterol tiotropium ondansetron sildenafil "
    "cisplatin paclitaxel lidocaine diclofenac celecoxib alendronate fenofibrate olanzapine meropenem "
    "tazobactam caspofungin chloroquine metronidazole rituximab methotrexate tamsulosin budesonide"
).split():
    if not _is_drug(w):
        check(f"D1 {w} la thuoc", False, w)
        break
else:
    check("D1 34 ten thuoc theo goc INN duoc nhan ra", True)
fp = [w for w in "concept intercept accept américaine africaine servir assouvir gravir cholesterol provolone kestrel".split() if _is_drug(w)]
check("D2 tu thuong khong bi coi la thuoc", not fp, fp)
pt, slots = protect_medical_text("Severe hypertension (ICD-10 I16.1); labetalol 20 mg IV may")
check("D3 labetalol duoc che truoc dich", "labetalol" in slots.values() and "labetalol" not in pt, (pt, slots))

# ------------------------------------------------------------------ Q
from app.offline_quality import validate  # noqa: E402

S = "L'objectif tensionnel habituel est inférieur à 130/80 mmHg ; chez le sujet âgé, un objectif inférieur à 140/90 mmHg peut être accepté."
p = validate(S, "Ống kính căng thẳng thông thường nhỏ hơn 130/80 mmHg; ở người cao tuổi, ống kính nhỏ hơn 140/90 mmHg có thể được chấp nhận.", "fr", "vi")
check("Q1 'Ống kính căng thẳng' bi loai", any("huyết áp" in x or "nghĩa sai" in x for x in p), p)
p = validate(S, "Mục tiêu căng thẳng thông thường thấp hơn 130/80 mmHg; đối tượng lớn tuổi, một mục tiêu nhỏ hơn 140/90 mmHg có thể được chấp nhận.", "fr", "vi")
check("Q2 'Mục tiêu căng thẳng' (M2M) bi loai", p, p)
p = validate(S, "Mục tiêu huyết áp thông thường là dưới 130/80 mmHg; ở người cao tuổi, mục tiêu dưới 140/90 mmHg có thể được chấp nhận.", "fr", "vi")
check("Q3 ban dich DUNG qua cong", p == [], p)
p = validate("La cible tensionnelle est inférieure à 130/80 mmHg chez le patient diabétique.", "Huyết áp thấp hơn 130/80 mmHg ở bệnh nhân tiểu đường.", "fr", "vi")
check("Q4 mat 'mục tiêu' bi loai", p, p)
p = validate("IgG is low in CVID.", "IgG thấp trong lòng đất.", "en", "vi")
check("Q5 CVID -> 'lòng đất' bi loai", p, p)
check("Q6 'IgG thấp trong CVID.' qua", validate("IgG is low in CVID.", "IgG thấp trong CVID.", "en", "vi") == [])
p = validate("Severe hypertension (ICD-10 I16.1); labetalol 20 mg IV", "Tăng huyết áp nặng (ICD-10 I16.1); laetalol 20 mg IV", "en", "vi")
check("Q7 labetalol -> laetalol bi loai", any("thuốc" in x for x in p), p)
p = validate("Severe hypertension (ICD-10 I16.1); labetalol 20 mg IV", "Tăng huyết áp nặng (ICD-10 I16.1); thí nghiệm 20 mg IV", "en", "vi")
check("Q8 labetalol -> 'thí nghiệm' bi loai", p, p)
p = validate("The freight forwarder issues a bill of lading for each FCL container; customs clearance takes 2 days.",
             "Công ty giao nhận phát hành vận đơn cho mỗi container FCL; thông quan mất 2 ngày.", "en", "vi")
check("Q9 'container' (tu dien logistics) khong bi coi la chua dich", p == [], p)
p = validate("In heart failure with reduced ejection fraction, angiotensin receptor blockers are used; metoprolol succinate 12.5 mg once daily.",
             "Trong suy tim với phân suất tống máu giảm, dùng thuốc chẹn thụ thể angiotensin; metoprolol succinate 12,5 mg mỗi ngày một lần.", "en", "vi")
check("Q10 angiotensin / succinate giu Latin hop le", not any("chưa dịch" in x for x in p), p)
p = validate("Troponin I < 0.04 ng/mL.", "Troponin I < 0,04 ng/mL.", "en", "vi")
check("Q11 troponin giu Latin hop le", not any("chưa dịch" in x for x in p), p)

# ------------------------------------------------------------------ S
from app.translator import _SLOT_TOKEN_RE, _upper_keep_slots  # noqa: E402

check("S1 IN HOA giu ma che", _upper_keep_slots("icd-10 __SD0__ và __sd1__") == "ICD-10 __SD0__ VÀ __sd1__")
check("S2 tach dung ma che", _SLOT_TOKEN_RE.split("Icd-10 __SD0__")[1] == "__SD0__")

# ------------------------------------------------------------------ T
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app.scan_rules import page_rule_mask  # noqa: E402

im = Image.new("L", (1200, 400), 245)
d = ImageDraw.Draw(im)
for y in (50, 120, 190, 260):
    d.line([(40, y), (1160, y)], fill=20, width=2)
for x in (40, 600, 1160):
    d.line([(x, 50), (x, 260)], fill=20, width=2)
blocks = [
    {"text": "Test Normal", "bbox": [60, 70, 560, 100], "conf": 90, "words": [{"text": "Test", "conf": 90}, {"text": "Normal", "conf": 90}]},
]
mask = page_rule_mask(im.convert("RGB"), blocks)
arr = np.asarray(mask) > 0 if mask is not None else None
check("T1 mat na co duong ke ngang", arr is not None and arr[120, 300] and arr[190, 900], None if arr is None else (arr[120, 300], arr[190, 900]))
check("T2 mat na co duong ke doc", arr is not None and arr[150, 600], None)
check("T3 mat na khong an vao giua o", arr is not None and not arr[85, 300], None)

# ------------------------------------------------------------------ P
from app.pdf_translate import (  # noqa: E402
    _join_prose,
    _wrap_into_lines,
    make_font,
    ocr_prose_groups,
    resolve_font,
)

lines = [
    {"text": "Hypertension (ICD-10 I10) is diagnosed when the clinic blood pressure is high on", "bbox": [100, 100, 1900, 140], "conf": 92},
    {"text": "two separate visits. Ambulatory monitoring with a daytime average confirms", "bbox": [100, 150, 1880, 190], "conf": 92},
    {"text": "the diagnosis.", "bbox": [100, 200, 420, 240], "conf": 92},
    {"text": "First-line treatment for most patients is amlodipine 5 mg once daily. If the", "bbox": [100, 280, 1890, 320], "conf": 92},
    {"text": "target is not reached, add hydrochlorothiazide.", "bbox": [100, 330, 1200, 370], "conf": 92},
    {"text": "TABLE 1", "bbox": [100, 420, 300, 470], "conf": 92},
]
g = ocr_prose_groups(lines)
check("P1 gop 2 doan dung ranh gioi (dong ngan = het doan)", g == [[0, 1, 2], [3, 4]], g)
# PMT-10 (1.6.8): scan chi noi khi chinh trang/doan co dang lien (luat b), khong doan chu
check("P2 noi gach cuoi dong", _join_prose(["treatment first;", "treat-", "ment is"]) == "treatment first; treatment is")
check("P2b khong bang chung -> giu gach", _join_prose(["treat-", "ment is"]) == "treat-ment is")
f = make_font(resolve_font("vi", False))
out = _wrap_into_lines(f, "một hai ba bốn năm sáu bảy tám", [100, 100, 100], 10)
check("P3 rai chu vao dung so dong", out is not None and len(out) == 3 and " ".join(x for x in out if x).split() == "một hai ba bốn năm sáu bảy tám".split(), out)
check("P4 khong vua -> None", _wrap_into_lines(f, "một hai ba bốn năm sáu bảy tám chín mười", [20, 20], 10) is None)
lines2 = [dict(x) for x in lines[:3]]
lines2[1]["cell_split"] = True
check("P5 dong o bang khong gop", ocr_prose_groups(lines2) == [], ocr_prose_groups(lines2))

cells = [
    {"text": "Serum IgG", "bbox": [100, 100, 400, 140], "conf": 92},
    {"text": "Serum IgA", "bbox": [100, 160, 400, 200], "conf": 92},
    {"text": "CD4 count", "bbox": [100, 220, 400, 260], "conf": 92},
]
check("P6 o bang xep doc (dong ngan) khong gop thanh doan", ocr_prose_groups(cells) == [], ocr_prose_groups(cells))
rl = np.zeros((300, 2000), np.uint8)
rl[145, 50:1950] = 255
check("P7 co duong ke ngang giua 2 dong -> khong gop", ocr_prose_groups(lines[:3], rules=rl) == [[1, 2]], ocr_prose_groups(lines[:3], rules=rl))

# ------------------------------------------------------------------ F

from app.ocr_inpaint import _flatten_if_plain  # noqa: E402

rng = np.random.default_rng(0)
base = np.full((80, 400, 3), (126, 46, 72), np.uint8)
smear = base.copy()
smear[24:56, 110:290] = (140, 60, 86)  # vet loang 14 muc
m = np.zeros((80, 400), np.uint8)
m[22:58, 105:295] = 255
fl = _flatten_if_plain(smear, m, 40)
dev = np.abs(fl.astype(int) - base.astype(int)).max()
check("F1 nen don: vet loang bi xoa (lech <= 2 muc)", dev <= 2, dev)
tex = (rng.integers(0, 255, (80, 400, 3))).astype(np.uint8)
check("F2 nen co hoa van -> giu nguyen", np.array_equal(_flatten_if_plain(tex, m, 40), tex))

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
