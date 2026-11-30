"""MINORFIX-A1 (v1.6.7, 2026-11-30): loi OCR tieng Viet KHONG to vang con lai trong bench
CI wintest #7 (book_latin_arial/times): "chuyển" -> "chuyền"/"chuyên", "thể" -> "thẻ",
"thế" -> "thể", "nền" -> "nên" (moi cach doc deu sai giong nhau, tin cay 88-95) va dong
cuoi "mmHg." bi bo nhu net ve (mat don vi do, khong to vang).

Chay:  python tests/test_minorfix_a1.py
Bien moi truong (tuy chon): SACHDICH_TEST_TESS = duong dan tesseract; SACHDICH_TESSDATA_BEST
= thu muc tessdata_best (giong CI). Phan OCR that bi bo qua (SKIP, khong tinh dat) neu may
khong co tessdata 'vie'.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import difflib  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed, skipped = [], [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}")


import app.config as CFG  # noqa: E402
import app.ocr_engine as OE  # noqa: E402

# ------------------------------------------------------------------ 1. hOCR lstm_choices (that, Tesseract 5.5.4)
HOCR = (
    "<div><span class='ocrx_word' id='word_1_61' title='bbox 769 265 834 291; x_wconf 93'>chuyền. "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_1'> <span class='ocrx_cinfo' id='choice_1_61_1' title='x_confs 93.1'> </span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_2'> <span class='ocrx_cinfo' id='choice_1_61_2' title='x_confs 91.4'>c</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_3'> <span class='ocrx_cinfo' id='choice_1_61_3' title='x_confs 89.8'>h</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_4'> <span class='ocrx_cinfo' id='choice_1_61_4' title='x_confs 92.1'>u</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_5'> <span class='ocrx_cinfo' id='choice_1_61_5' title='x_confs 91.9'>y</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_6'> <span class='ocrx_cinfo' id='choice_1_61_6' title='x_confs 95.51416'>ề</span> "
    "<span class='ocrx_cinfo' id='choice_1_61_7' title='x_confs 58.537785'>ể</span> <span class='ocrx_cinfo' id='choice_1_61_8' title='x_confs 55.1'>ẻ</span> "
    "<span class='ocrx_cinfo' id='choice_1_61_9' title='x_confs 51.4'>ê</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_7'> <span class='ocrx_cinfo' id='choice_1_61_11' title='x_confs 89.7'>n</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_61_8'> <span class='ocrx_cinfo' id='choice_1_61_12' title='x_confs 91.1'>.</span></span> </span> "
    "<span class='ocrx_word' id='word_1_62' title='bbox 850 265 900 291; x_wconf 95'>nhà "
    "<span class='ocrx_cinfo' id='lstm_choices_1_62_1'> <span class='ocrx_cinfo' id='choice_1_62_1' title='x_confs 96'>n</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_62_2'> <span class='ocrx_cinfo' id='choice_1_62_2' title='x_confs 96'>h</span></span> "
    "<span class='ocrx_cinfo' id='lstm_choices_1_62_3'> <span class='ocrx_cinfo' id='choice_1_62_3' title='x_confs 97'>à</span> "
    "<span class='ocrx_cinfo' id='choice_1_62_4' title='x_confs 70'>á</span></span> </span></div>"
)
try:
    hw = OE.parse_hocr_choices(HOCR)
    check("A1-1 hOCR: doc ra 2 tu, dung bbox", len(hw) == 2 and hw[0]["bbox"] == (769, 265, 834, 291), str(hw)[:300])
    check("A1-2 hOCR: ky tu 'ề' co ung vien 'ể' 58.5", any(ch == "ề" and ("ể", 58.537785) in alts for ch, alts in hw[0]["chars"]), str(hw[0]["chars"]))
    check("A1-3 diem ung vien dau 'chuyền' = 58.5 (ể, co dau mu, 'chuyển' hop le)", abs(OE.tone_alt_score(hw[0]) - 58.537785) < 1e-6, str(OE.tone_alt_score(hw[0])))
    check("A1-4 'nhà' (à/á khong co dau mu) -> 0, khong to vang them", OE.tone_alt_score(hw[1]) == 0.0, str(OE.tone_alt_score(hw[1])))

    words = [
        {"text": "chuyền.", "conf": 93.0, "bbox": (769, 265, 834, 291), "key": (1, 1, 1)},
        {"text": "nhà", "conf": 95.0, "bbox": (850, 265, 900, 291), "key": (1, 1, 1)},
    ]
    n = OE.flag_tone_alternatives(words, hw)
    check("A1-5 'chuyền.' tin cay 93 -> TO VANG (conf <= 40), chu KHONG doi", n == 1 and words[0]["conf"] <= OE.CROSSCHECK_FLAG_CONF and words[0]["text"] == "chuyền.", str(words))
    check("A1-6 'nhà' giu nguyen conf 95", words[1]["conf"] == 95.0, str(words[1]))
    w2 = [{"text": "chuyên.", "conf": 93.0, "bbox": (769, 265, 834, 291), "key": (1, 1, 1)}]
    OE.flag_tone_alternatives(w2, hw)
    check("A1-7 tu khac chu luot hOCR -> khong dung diem (kiem cheo da lo)", w2[0]["conf"] == 93.0, str(w2))

    # ------------------------------------------------------------------ 2. dong bi coi la net ve
    above = (256, 880, 1898, 919)
    check("A1-8 dong 'mmmHg.' (61) ngay duoi doan, cung le trai -> la dong chu",
          OE.is_text_line_position((254, 952, 375, 991), above, [("mmmHg.", 61.2, 254, False, 375)]))
    check("A1-9 vet o '~-.ả' (0.4) ngoai le trai -> khong giu",
          not OE.is_text_line_position((61, 952, 216, 990), above, [("~-.ả", 0.4, 61, False, 216)]))
    check("A1-10 dong cach xa 3 dong -> khong giu",
          not OE.is_text_line_position((254, 1060, 375, 1099), above, [("mmmHg.", 61.2, 254, False, 375)]))
    check("A1-11 manh ky hieu '| —' -> khong giu",
          not OE.is_text_line_position((254, 952, 300, 991), above, [("|", 70.0, 254, False, 262), ("—", 70.0, 280, False, 300)]))
except AttributeError as e:  # code cu: chua co ham MINORFIX-A1
    check("A1-1..11 ham MINORFIX-A1 ton tai", False, str(e))

# ------------------------------------------------------------------ 3. OCR THAT tren anh CI wintest #7 (Times Windows) + Arial
try:
    from scripts.ocr_benchmark import CONDS, FONTS, TEXTS, degrade, render_book_page
except Exception as e:  # noqa: BLE001
    TEXTS = None
    print("[SKIP] khong nap duoc scripts/ocr_benchmark:", e)


def app_silent(ref, res, min_conf):
    """Loi KHONG to vang theo DUNG luat app (_word_conf_low: conf < min_conf hoac conf <= 0)."""
    chars, flags = [], []
    for b in res.get("blocks") or []:
        for w in b.get("words") or []:
            fl = OE._word_conf_low(w, min_conf)
            for ch in str(w.get("text", "")):
                if not ch.isspace():
                    chars.append(ch)
                    flags.append(fl)
    want, got = "".join(ref.split()), "".join(chars)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, want, got, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if j2 > j1:
            if not all(flags[j1:j2]):
                out.append(f"{want[i1:i2]!r}->{got[j1:j2]!r}")
        elif not any(flags[max(0, j1 - 1): j1 + 1]):
            out.append(f"{want[i1:i2]!r}->(mat)")
    return out


tess = os.environ.get("SACHDICH_TEST_TESS") or None
if TEXTS is None or "vie" not in OE._installed_tess_langs():
    skipped.append("A1-OCR")
    print("[SKIP] A1-OCR: khong co tessdata 'vie' (KHONG tinh la dat)")
else:
    from PIL import Image

    ref_vi = "\n".join(TEXTS["vi"])
    fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    opts = dict(CFG.DEFAULT_SETTINGS, ocr_engine="tesseract")
    mc = float(opts.get("ocr_min_conf", 60))
    cases = [(f"ci7 Times {c}", Image.open(os.path.join(fx, f"a1_vi_{c}_times_ci7.jpg")).convert("RGB"))
             for c in ("faint_200", "stain_300", "stain_200")]
    arial = next((p for p in (r"C:\Windows\Fonts\arial.ttf", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "winfonts", "arial.ttf"))
                  if os.path.exists(p)), None)
    if arial:
        FONTS["vi"] = (arial, 0)
        for cond, dpi in (("stain", 300), ("faint", 300)):
            seed = 20261122 + dpi * 10 + sorted(CONDS).index(cond) * 1000 + sorted(TEXTS).index("vi")
            img, _ = degrade(render_book_page("vi", dpi), cond, seed)
            cases.append((f"Arial {cond} {dpi}", img))
    else:
        skipped.append("A1-OCR-arial")
        print("[SKIP] A1-OCR Arial: khong co arial.ttf (KHONG tinh la dat)")
    for name, img in cases:
        res = OE.ocr_page(img, "vi", opts, tess)
        sil = app_silent(ref_vi, res, mc)
        check(f"A1-OCR {name}: 0 loi khong to vang (luat to vang cua app)", not sil, str(sil))
        if name == "ci7 Times faint_200":
            t = res.get("text") or ""
            low = " ".join(str(x) for x in (res.get("low_conf_words") or []))
            check("A1-OCR dong cuoi 'mmHg.' KHONG bi bo (co trong chu doc ra)", t.rstrip().endswith("Hg."), t[-120:])
            check("A1-OCR dong 'mmHg.' giu lai duoc TO VANG", any(str(x).endswith("Hg.") for x in (res.get("low_conf_words") or [])), low[-200:])

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail, {len(skipped)} skip")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
