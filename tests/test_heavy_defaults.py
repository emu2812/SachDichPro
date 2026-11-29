"""Regression tests for the fix45/heavy "quality first" defaults.

Run:  python tests/test_heavy_defaults.py   -> prints PASSED n/n
(user 2026-11-24 10:27: "tap trung vao chat luong, nang khong thanh van de").
Measurements behind every default: ~/workspace/v166-gate/fix45/heavy/REPORT.md
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from app import config  # noqa: E402
from app import ocr_engine as oe  # noqa: E402
from app import offline_mt as om  # noqa: E402

PASS = FAIL = 0
SKIP = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


# ---------------------------------------------------------------- 1. low_conf_words: no 200 cap
def _fake_page(n_words):
    from PIL import Image

    img = Image.new("RGB", (2480, 3508), "white")
    words = [{"text": f"w{i}", "conf": 10.0} for i in range(n_words)]
    blocks = [
        {
            "text": " ".join(w["text"] for w in words[i : i + 10]),
            "bbox": (300, 900 + 20 * (i // 10), 2100, 915 + 20 * (i // 10)),
            "conf": 10.0,
            "engine": "tesseract",
            "words": words[i : i + 10],
            "crosscheck_diff": 0,
            "ink_gap": 0,
        }
        for i in range(0, n_words, 10)
    ]
    return img, blocks


saved = (oe.available_engines, oe._ocr_columns)
try:
    img, blocks = _fake_page(350)
    oe.available_engines = lambda *_a, **_k: ["tesseract"]
    oe._ocr_columns = lambda *a, **k: ([dict(b, words=[dict(w) for w in b["words"]]) for b in blocks], [])
    s = dict(config.DEFAULT_SETTINGS)
    s.update(ocr_auto_rotate=False, ocr_two_column=False, ocr_remove_header_footer=False, ocr_psm=6)
    res = oe.ocr_page(img, "en", s, None)
    low = res["low_conf_words"]
    check("low_conf_words khong bi cat 200 (350 tu tin cay thap -> du 350)", len(low) >= 350, f"len={len(low)}")
    check("moi tu tin cay thap deu co trong low_conf_words", all(f"w{i}" in low for i in range(350)))
finally:
    oe.available_engines, oe._ocr_columns = saved

src_gui = open(os.path.join(ROOT, "app", "gui.py"), encoding="utf-8").read()
check("GUI liet ke DU tu can xem lai (khong cat [:80])", "sorted(low)[:80]" not in src_gui)
src_oe = open(os.path.join(ROOT, "app", "ocr_engine.py"), encoding="utf-8").read()
check("ocr_engine khong con low_words[:200]", "low_words[:200]" not in src_oe)

# ---------------------------------------------------------------- 1b. OSD on full resolution
check("OSD_MAX_WIDTH = 0 (OSD tren anh du phan giai)", not oe.OSD_MAX_WIDTH)
saved = (oe.available_engines, oe._ocr_columns, oe.osd_rotation)
try:
    seen = []
    img, blocks = _fake_page(10)
    oe.available_engines = lambda *_a, **_k: ["tesseract"]
    oe._ocr_columns = lambda *a, **k: ([dict(b) for b in blocks], [])
    oe.osd_rotation = lambda im, *_a, **_k: (seen.append(im.size), 0)[1]
    s = dict(config.DEFAULT_SETTINGS)
    s.update(ocr_auto_rotate=True, ocr_two_column=False, ocr_remove_header_footer=False)
    oe.ocr_page(img, "en", s, None)
    check("ocr_page dua anh DU 2480 px cho OSD (khong thu nho 1200)", seen and seen[0][0] == 2480, seen)
finally:
    oe.available_engines, oe._ocr_columns, oe.osd_rotation = saved

# ---------------------------------------------------------------- 1c. RapidOCR PP-OCRv6 MEDIUM (CJK)
# do that 9 trang zh/ja/ko: loi 7 -> 3, silent 0 -> 0 (raw/cjk_final.jsonl)
check("RapidOCR det = PP-OCRv6 medium", oe.RAPIDOCR_MODEL_FILES["det"] == "PP-OCRv6_det_medium.onnx")
check("RapidOCR rec chinh = PP-OCRv6 medium", oe.RAPIDOCR_MODEL_FILES["multi"] == "PP-OCRv6_rec_medium.onnx")
check("RapidOCR Han: mo hinh phu giu v6 small (medium doc '일'->'0')", oe.RAPIDOCR_PLAN["kor"] == ("ko5", "multi_s", "ascii") and oe.RAPIDOCR_MODEL_FILES["multi_s"] == "PP-OCRv6_rec_small.onnx")
check("RapidOCR enum rec medium", oe._RAPID_ENUMS["multi"] == ("CH", "PPOCRV6", "MEDIUM"))
check("RapidOCR det nap kieu MEDIUM", "ModelType.MEDIUM" in src_oe and "\"Det.model_type\": ModelType.SMALL" not in src_oe)
from app import update as _upd  # noqa: E402

_spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
_fetch = open(os.path.join(ROOT, "scripts", "fetch_rapidocr_models.py"), encoding="utf-8").read()
for _f in ("PP-OCRv6_det_medium.onnx", "PP-OCRv6_rec_medium.onnx", "PP-OCRv6_rec_small.onnx"):
    check(f"{_f}: spec + update + fetch khop", _f in _spec and _f in _upd.RAPIDOCR_PAYLOAD_MODELS and _f in _fetch)
check("fetch: SHA-256 det medium ghim", "92078b7355007ccfffcd4c8cd441a3afd4538904d06881b29a155e1e679907c2" in _fetch)
check("fetch: SHA-256 rec medium ghim", "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b" in _fetch)
check("ocr_careful van TAT (do that: CJK careful loi 7 -> 60, silent 0 -> 2)", config.DEFAULT_SETTINGS["ocr_careful"] is False)

# ---------------------------------------------------------------- 2. VinAI Translate v2 routing
saved = (om.vinai_available, om.m2m_available)
try:
    om.vinai_available = lambda a, b: True
    om.m2m_available = lambda: False
    check("en->vi: VinAI la duong dau tien", om._plans("en", "vi")[0] == "vinai", om._plans("en", "vi"))
    check("vi->en: VinAI la duong dau tien", om._plans("vi", "en")[0] == "vinai", om._plans("vi", "en"))
    check("en->vi: Argos/OPUS van la duong du phong", "argos" in om._plans("en", "vi"))
    check("_resolve_plan vinai -> 1 chang vinai", om._resolve_plan("vinai", "en", "vi", False) == (("en", "vi", "vinai"),))
    check("chang en->vi trong duong vong dung VinAI", om._hop_engine("en", "vi") == "vinai")
    check("chang vi->en trong duong vong dung VinAI", om._hop_engine("vi", "en") == "vinai")
    check("cap khong phai en<->vi khong dung VinAI (fr->vi)", "vinai" not in om._plans("fr", "vi"))
    om.m2m_available = lambda: True
    check("co ca M2M: VinAI truoc, M2M sau", om._plans("en", "vi")[:2] == ["vinai", "m2m"], om._plans("en", "vi"))
    _route = om.route
    om.route = lambda s, d, **k: [(s, "en"), ("en", d)] if "en" not in (s, d) else [(s, d)]
    check("fr->vi co VinAI + M2M: duong vong (chang VinAI) truoc M2M", om._plans("fr", "vi")[:2] == ["mixed", "m2m"], om._plans("fr", "vi"))
    check("vi->fr co VinAI + M2M: duong vong truoc M2M", om._plans("vi", "fr")[:2] == ["mixed", "m2m"], om._plans("vi", "fr"))
    check("ja->vi (chua do) giu thu tu cu: M2M truoc", om._plans("ja", "vi")[0] == "m2m", om._plans("ja", "vi"))
    om.route = lambda s, d, **k: None
    check("fr->vi chua co goi fr-en: M2M truoc nhu cu", om._plans("fr", "vi")[0] == "m2m")
    om.route = _route
    om.vinai_available = lambda a, b: False
    check("thieu VinAI: en->vi quay ve duong M2M cu", om._plans("en", "vi")[0] == "m2m")
    om.m2m_available = lambda: False
    check("thieu VinAI + M2M: en->vi = duong cu (mixed)", om._plans("en", "vi") == ["mixed"])
    check("thieu VinAI: chang en->vi = argos", om._hop_engine("en", "vi") == "argos")
finally:
    om.vinai_available, om.m2m_available = saved


class _FakeSP:
    def encode(self, s, out_type=str):
        return ["\u2581" + w for w in s.split()]


class _FakeTr:
    def __init__(self):
        self.calls = []

    def translate_batch(self, src, **kw):
        self.calls.append((src, kw))
        tgt = kw["target_prefix"][0][0]
        return [SimpleNamespace(hypotheses=[[tgt, "\u2581xin", "\u2581chao", "</s>"]]) for _ in src]


tr = _FakeTr()
out = om._translate_batch(tr, om._VinaiSP(_FakeSP(), "en", "vi"), ["Heart failure."])
src0, kw0 = tr.calls[0]
check("VinAI nguon = manh + </s> + en_XX (MBartTokenizer)", src0[0] == ["\u2581Heart", "\u2581failure.", "</s>", "en_XX"], src0)
check("VinAI token dich ep dau = vi_VN", kw0["target_prefix"] == [["vi_VN"]])
check("VinAI beam mac dinh 5", kw0["beam_size"] == om.VINAI_BEAM == 5)
check("VinAI bo token ngon ngu khi ghep", out == ["xin chao"], out)
check("VinAI khong phat lap (1.1 lam rot 3 doan vi->en/fr - do that)", kw0["repetition_penalty"] == 1.0)
check("VinAI tran do dai theo cau nguon (3x+16, chong lap vo han)", kw0["max_decoding_length"] == 3 * len(src0[0]) + 16, kw0["max_decoding_length"])
om._translate_batch(tr, om._VinaiSP(_FakeSP(), "vi", "en"), ["Suy tim."], beam=1)
check("VinAI vi->en: nguon ket thuc vi_VN, dich ep en_XX", tr.calls[1][0][0][-1] == "vi_VN" and tr.calls[1][1]["target_prefix"] == [["en_XX"]])
check("VinAI lan thu lai beam=1 giu beam 1", tr.calls[1][1]["beam_size"] == 1)

f = om._vinai_keep_number_format
check("VinAI giu dau thap phan goc (3.5-5.0 khong thanh 3,5-5,0)", f("K 3.5-5.0 mmol/L", "Kali 3,5-5,0 mmol/L") == "Kali 3.5-5.0 mmol/L")
check("VinAI giu so goc dau phay (8,2% vi->en)", f("HbA1c 8,2%", "HbA1c 8.2%") == "HbA1c 8,2%")
check("VinAI khong dong vao so khong co trong goc", f("1.5 mg", "2,5 mg") == "2,5 mg")

# ---------------------------------------------------------------- 3. VinAI that (neu co mo hinh)
if om.vinai_available("en", "vi"):
    from app import offline_quality as oq

    src = (
        "The usual starting dose of amoxicillin is 500 mg three times daily for 7 days. "
        "Patients with creatinine clearance below 30 mL/min should take 250 mg every 12 hours."
    )
    try:
        got = om.translate(src, "en", "vi")
    except om.OfflineQualityError as e:  # noqa: F841
        got = None
    check("VinAI that en->vi: qua cong kiem tra", got is not None and not oq.validate(src, got, "en", "vi"), got)
    check("VinAI that: giu 500 mg / 250 mg / 30 mL", got is not None and all(x in got for x in ("500 mg", "250 mg", "30 mL")), got)
else:
    SKIP.append("VinAI that (chua co mo hinh vinai_en_vi trong offline_models)")

for s_ in SKIP:
    print(f"[SKIP] {s_}")
total = PASS + FAIL
print(f"{'PASSED' if FAIL == 0 else 'FAILED'} {PASS}/{total}")
sys.exit(0 if FAIL == 0 else 1)
