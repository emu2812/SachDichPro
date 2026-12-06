"""FIXEYE-3 (Office) - 4 file Word/Excel THAT cua nguoi dung, CAI DAT THAT nhu app chay tren PC
(C:\\SachDichTest\\fixt\\settings_base.json: src_lang=auto, specialty medical, medical_glossary True,
translate_mode online_only, google_batch mac dinh True).

Eyeball v2 (G3, Google that, 01/12/2026) - loi IM LANG con lai:
  A  "Thoa" -> "Dao" (5 o)              B  "Y2 YHCT-YHDP" -> "...HDP Medicine" (16 o)
  C  "Atopi." -> "Atopium." (2 file Word), "Vấn đề cơ địa" -> "Mechanical problem",
     "Có sẵn trong hạt" -> "Available in seeds", "Mới được tổng hợp" -> "Newly compiled"
  I  lo dau bi CAPTCHA -> 94 request TUNG O (truoc 14)
Nguyen nhan A/B/C: src=auto -> quy tac tieng Viet chi bat khi O CO DAU ("Thoa", "Atopi." khong dau).
FIXEYE (cu) test voi src='vi' nen khong thay.

Translator THAT; chi lop goi mang Google (_google_translate) la "Google gia" lap lai DUNG cac
cau tra loi sai cua Google that (G3_io.jsonl). Lo dau tien tra RateLimitedError (= CAPTCHA het
600 s), sau do Google dung binh thuong (user da tich).
Chay: python tests/test_fixeye3_office_auto.py   (FIXEYE_TREE=<cay srcF6> -> phai FAIL)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from app import config  # noqa: E402
from app import office as O  # noqa: E402
from app import translator as T  # noqa: E402
from app import google_batch as GB  # noqa: E402

PASSED, FAILS = 0, []
D = os.environ.get("FIXEYE_OUT") or tempfile.mkdtemp(prefix="fixeye3o_")
os.makedirs(D, exist_ok=True)
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC
EYE = _PP.eyeball()
FILES = {"o01": "3a_Word_1_GOC.docx", "o02": "4a_Word_2_GOC.docx", "o03": "5a_Excel_1_GOC.xlsx",
         "o04": "6a_Excel_2_GOC.xlsx"}
# settings_base.json that tren PC (doc 01/12 11:30)
REAL = {"src_lang": "auto", "specialty": "medical", "medical_glossary": True, "translate_mode": "online_only",
        "offline_fallback_policy": "ask", "google_browser": "default"}


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:600]}")


# Cau tra loi SAI cua Google THAT (G3_io.jsonl 01/12) - ap len chu Google nhan duoc.
_GOOGLE_ERR = [
    (r"(?<!\w)Thoa(?!\w)", "Dao"), (r"YHCT-YHDP", "Traditional Medicine-HDP Medicine"),
    (r"(?<!\w)Atopi\.", "Atopium."), (r"(?<!\w)Atopi(?!\w)", "Atopium"), (r"cơ địa", "Mechanical"),
    (r"trong hạt", "in seeds"), (r"tổng hợp", "compiled"), (r"DỰ PHÒNG", "BACKUP"),
    (r"Phân tử lượng", "Quantum fraction"),
]
CALLS = []


def fake_google(text, src, dst):
    CALLS.append(len(text))
    if len(CALLS) == 1:
        raise T.RateLimitedError("Google hết thời gian chờ xác minh (600s)")  # CAPTCHA lo dau
    out = text
    for pat, rep in _GOOGLE_ERR:
        out = re.sub(pat, rep, out, flags=re.M)
    return out


def make_tr():
    st = dict(config.DEFAULT_SETTINGS) if hasattr(config, "DEFAULT_SETTINGS") else {}
    st.update({k: v for k, v in REAL.items() if k != "src_lang"})
    st.update({"translate_provider": "google", "translate_delay": 0, "libretranslate_url": ""})
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._use_browser = lambda: False
    tr._online_possible = lambda: True
    tr._glitch_sleep = lambda s: None
    # user da tich CAPTCHA -> Google khong con chan (khong doi 600 s trong test)
    tr.cooldown.mark_blocked = lambda *a, **k: None
    tr.browser_block.mark_blocked = lambda *a, **k: None
    return tr


T._google_translate = fake_google
try:
    GB.GOOGLE_PACE.GAP = 0.0
except Exception:  # noqa: BLE001
    pass


def texts_of(path):
    if path.endswith(".docx"):
        from docx import Document

        W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        d = Document(path)
        return ["".join(t.text or "" for t in p.iter(W + "t")) for p in d.element.body.iter(W + "p")]
    from openpyxl import load_workbook

    wb = load_workbook(path)
    return [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]


def run(key):
    CALLS.clear()
    src = os.path.join(D, key + os.path.splitext(FILES[key])[1])
    shutil.copy(os.path.join(EYE, FILES[key]), src)
    dst = os.path.join(D, key + "-en" + os.path.splitext(src)[1])
    if os.path.exists(dst):
        os.remove(dst)
    tr = make_tr()
    rep = O.translate_office(src, dst, tr, {"src_lang": "auto", "dst_lang": "en", "glossary": {},
                                            "specialty": "medical"})
    return src, dst, rep, len(CALLS)


BAD = ["Dao", "HDP Medicine", "Atopium", "Mechanical", "seeds", "compiled", "BACKUP", "Quantum"]
NREQ = {}
for key in FILES:
    src, dst, rep, n = run(key)
    NREQ[key] = n
    out = texts_of(dst)
    bad = [(b, x) for x in out for b in BAD if b in x]
    check(f"{key}: khong con loi im lang Google (Dao/HDP Medicine/Atopium/Mechanical/seeds/compiled)", not bad,
          bad[:6])
    if key == "o03":
        orig = texts_of(src)
        check("o03: o 'Thoa' giu nguyen (src=auto)", sum(1 for x in out if x.strip() == "Thoa") ==
              sum(1 for x in orig if x.strip() == "Thoa") >= 1,
              [x for x in out if "Thoa" in x or "Dao" in x][:5])
        check("o03: 'Y2 YHCT-YHDP' giu nguyen (src=auto)",
              sum("YHCT-YHDP" in x for x in out) == sum("YHCT-YHDP" in x for x in orig) >= 1,
              [x for x in out if "YH" in x][:4])
    if key in ("o01", "o02"):
        tx = "\n".join(out)
        if "Atopi" in "\n".join(texts_of(src)):
            check(f"{key}: 'Atopi' -> 'Atopy' (tu dien y khoa, src=auto)", "Atopy" in tx,
                  [x for x in out if "topi" in x or "topy" in x][:3])
    check(f"{key}: khong mat doi tuong (do-no-harm)", O._office_lost(src, dst) == [], O._office_lost(src, dst))

# I: lo dau bi CAPTCHA -> phai lay truoc LAI theo lo (truoc: 1 request / o)
units = {}
for key in FILES:
    pass
print("requests per file:", NREQ)
check("I: o03 (Excel 1) sau CAPTCHA lo dau van gui theo lo (<= 8 request)", NREQ["o03"] <= 8, NREQ)
check("I: o01 (Word 1) sau CAPTCHA lo dau van gui theo lo (<= 8 request)", NREQ["o01"] <= 8, NREQ)
check("I: tong 4 file <= 24 request (srcF6 that: 95)", sum(NREQ.values()) <= 24, NREQ)

print(f"\n{PASSED} passed, {len(FAILS)} failed")
for f in FAILS:
    print("  FAIL:", f)
sys.exit(1 if FAILS else 0)
