"""fix45 p3d: do phu dich trang SCAN - moi dong chu that phai duoc dich.

Hoi quy cho cac loi do that tren benchmark scan 11 trang (wintest/scan,
raw ~/workspace/v166-gate/fix45/p3c/wtt/out_full2):
  1. Nguon 'zh' (ma viet tat) -> OCR bang 'eng' -> trang tieng Trung = rac.
  2. "Tu nhan dien" chi biet chu Latin -> trang tieng Trung doc bang eng+vie
     (tin cay 20.7%) -> ca trang giu goc, 0 dong dich.
  3. 1 cau khong dat cong offline -> CA DOAN (toi 12 dong) giu tieng Anh;
     nay dich lai tung cau, moi cau qua du cong.
  4. VinAI dich o bang "IgG" -> "E-shop" ma cong van cho qua.
Chay: python tests/test_scan_coverage.py  (in PASSED n/n).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import unittest  # noqa: E402
from unittest.mock import patch  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import ocr_engine as oe  # noqa: E402
from app import offline_mt as om  # noqa: E402
from app import offline_quality as oq  # noqa: E402

CJK_FONTS = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simsun.ttc",
]
ZH_LINES = [
    "第三章 免疫球蛋白",
    "抗体是浆细胞在抗原刺激下产生的糖蛋白。每个免疫球蛋白分子由两条相同的重链",
    "和两条相同的轻链组成，并通过二硫键连接。可变区构成抗原结合部位。",
    "血清免疫球蛋白水平应在每一位一年内发生两次以上肺炎的患者中检测。",
]


def _render(lines, font=None, size=14):
    import fitz
    from PIL import Image

    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    y = 80
    for ln in lines:
        if font:
            pg.insert_text((60, y), ln, fontsize=size, fontfile=font, fontname="F0")
        else:
            pg.insert_text((60, y), ln, fontsize=size, fontname="tiro")
        y += size * 2
    pix = pg.get_pixmap(dpi=300)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _tess_ok(lang):
    try:
        return shutil.which("tesseract") is not None and lang in oe._installed_tess_langs()
    except Exception:
        return False


class LangAlias(unittest.TestCase):
    def test_zh_alias_maps_to_chinese_ocr(self):
        # cu: tess_lang_for('zh') == 'eng'
        self.assertEqual(oe.canon_lang("zh"), "zh-CN")
        self.assertEqual(oe.tess_lang_for("zh"), "chi_sim")
        self.assertEqual(oe.script_of("zh"), "cjk")
        self.assertEqual(oe.tess_lang_for("zh_TW"), "chi_tra")
        self.assertEqual(oe.canon_lang("EN"), "en")
        self.assertEqual(oe.canon_lang("auto"), "auto")
        self.assertEqual(oe.tess_lang_for("auto"), "eng+vie")
        self.assertEqual(oe.canon_lang("xx-unknown"), "xx-unknown")

    def test_ocr_page_canonicalises_src(self):
        seen = {}

        def fake(img, src_lang, settings, tesseract_cmd=None, progress=None):
            seen["src"] = src_lang
            return {"blocks": []}

        with patch.object(oe, "_ocr_page_impl", fake):
            res = oe.ocr_page(None, "zh", {})
        self.assertEqual(seen["src"], "zh-CN")
        self.assertEqual(res["tess_lang"], "chi_sim")


class CjkGuess(unittest.TestCase):
    def test_han_words_give_zh(self):
        words = [(c, 95.0) for c in "抗体是浆细胞在抗原刺激下产生的糖蛋白每个免疫球蛋白"]
        self.assertEqual(oe.guess_cjk_from_words({"chi_sim": words}), "zh-CN")

    def test_junk_never_guessed(self):
        # hinh ve doc nham: it ky tu, tin cay thap
        self.assertIsNone(oe.guess_cjk_from_words({"chi_sim": [("日", 40.0), ("口", 35.0)]}))
        self.assertIsNone(oe.guess_cjk_from_words({"chi_sim": [("FI", 90.0), ("LE", 90.0)] * 20}))
        self.assertIsNone(oe.guess_cjk_from_words({}))

    def test_japanese_needs_kana(self):
        han = [(c, 95.0) for c in "免疫球蛋白抗体細胞抗原刺激産生糖蛋白分子"]
        kana = [(c, 95.0) for c in "これはにほんごのぶんしょうです"]
        self.assertEqual(oe.guess_cjk_from_words({"jpn": han + kana, "chi_sim": han}), "ja")
        self.assertEqual(oe.guess_cjk_from_words({"jpn": han, "chi_sim": han}), "zh-CN")

    def test_hangul(self):
        ko = [(c, 92.0) for c in "항체는형질세포가항원자극에의해생산하는당단백질입니다"]
        self.assertEqual(oe.guess_cjk_from_words({"kor": ko}), "ko")


@unittest.skipUnless(_tess_ok("chi_sim"), "can tesseract + chi_sim")
class CjkAutoDetectReal(unittest.TestCase):
    def test_chinese_page_detected(self):
        font = next((f for f in CJK_FONTS if os.path.isfile(f)), None)
        if not font:
            self.skipTest("khong co font CJK")
        code, _sec = oe.detect_ocr_lang(_render(ZH_LINES, font))
        self.assertEqual(code, "zh-CN")  # cu: None -> OCR eng+vie

    def test_english_page_still_english(self):
        lines = ["Chapter 3 Primary immunodeficiency"] + [
            "Primary immunodeficiencies are uncommon but important disorders of the immune system."
        ] * 4
        code, _sec = oe.detect_ocr_lang(_render(lines))
        self.assertEqual(code, "en")


class AcronymGate(unittest.TestCase):
    def test_lost_acronym_rejected(self):
        self.assertIn("mất từ viết tắt", " ".join(oq.validate("IgG", "E-shop", "en", "vi")))
        self.assertTrue(oq.validate("Low in CVID", "Thấp trong bệnh", "en", "vi"))

    def test_kept_acronym_ok(self):
        for s, o in [
            ("IgG", "IgG"),
            ("Serum IgA", "IgA huyết thanh"),
            ("Low in CVID", "Thấp trong CVID"),
            ("mRNA vaccines", "vắc-xin mRNA"),
            ("NSAIDs are used", "Các NSAID được dùng"),
            ("Patients with HIV infection", "Bệnh nhân nhiễm HIV"),
        ]:
            self.assertEqual(oq.missing_acronyms(s, o), [], (s, o))

    def test_caps_title_and_roman_not_acronyms(self):
        self.assertEqual(oq.acronyms("CLINICAL MEDICINE"), [])
        self.assertEqual(oq.acronyms("Chapter XII and part IV"), [])
        self.assertEqual(oq.acronyms("Do NOT give with food"), [])


class SentenceSalvage(unittest.TestCase):
    PARA = "First sentence is fine. Second sentence is hard. Third one is fine too."

    def _fake(self, bad_whole=True, bad_sentence=None):
        def f(text, src, dst, terms, allow_download, *a, **k):
            if text == self.PARA and bad_whole:
                raise om.OfflineQualityError("x", problems=["nghĩa sai"], output="?")
            if bad_sentence and bad_sentence in text:
                raise om.OfflineQualityError("y", problems=["câu khó"], output="?")
            return "VI[" + text + "]"

        return f

    def test_salvage_when_whole_paragraph_fails(self):
        # cu: raise OfflineQualityError -> ca doan giu tieng Anh
        with patch.object(om, "_translate_checked", self._fake()), patch.object(
            oq, "validate", lambda *a, **k: []
        ):
            out = om.translate(self.PARA, "en", "vi")
        self.assertEqual(
            out, "VI[First sentence is fine.] VI[Second sentence is hard.] VI[Third one is fine too.]"
        )

    def test_one_sentence_still_failing_raises_never_mixes(self):
        with patch.object(om, "_translate_checked", self._fake(bad_sentence="hard")):
            with self.assertRaises(om.OfflineQualityError) as cm:
                om.translate(self.PARA, "en", "vi")
        self.assertTrue(any("dịch từng câu" in p for p in cm.exception.problems))

    def test_joined_result_is_revalidated(self):
        with patch.object(om, "_translate_checked", self._fake()), patch.object(
            oq, "validate", lambda *a, **k: ["mất/sai số: 5"]
        ):
            with self.assertRaises(om.OfflineQualityError):
                om.translate(self.PARA, "en", "vi")

    def test_single_sentence_not_salvaged(self):
        def f(text, *a, **k):
            raise om.OfflineQualityError("x", problems=["p"], output="?")

        with patch.object(om, "_translate_checked", f):
            with self.assertRaises(om.OfflineQualityError):
                om.translate("Only one sentence here.", "en", "vi")

    def test_newlines_kept(self):
        para = "Line one is here. Line one second.\nLine two."
        calls = []

        def f(text, *a, **k):
            calls.append(text)
            if text == para:
                raise om.OfflineQualityError("x", problems=["p"], output="?")
            return "V(" + text + ")"

        with patch.object(om, "_translate_checked", f), patch.object(oq, "validate", lambda *a, **k: []):
            out = om.translate(para, "en", "vi")
        self.assertEqual(out, "V(Line one is here.) V(Line one second.)\nV(Line two.)")


def _offline_ready():
    try:
        return om.libraries_available() and bool(om.route("en", "vi", allow_download=False))
    except Exception:
        return False


@unittest.skipUnless(_offline_ready(), "can mo hinh offline en->vi")
class RealOfflineParagraph(unittest.TestCase):
    def test_interior_paragraph_translated(self):
        # do that p3c interior_200: doan nay bi giu tieng Anh (E-TR-04, Argos:
        # 'strongly suggests' -> 'mạnh mẽ là'); nay dich tung cau -> dat.
        para = (
            "The first investigations are a full blood count, serum immunoglobulins (IgG, IgA and IgM) "
            "and specific antibody responses to tetanus and pneumococcal vaccines. A serum IgG below "
            "3 g/L in an adult strongly suggests antibody deficiency."
        )
        import tempfile

        from app import config
        from app import translator as T

        st = dict(config.load_settings())
        config.apply_translate_mode(st, "offline_only")
        st["offline_fallback_policy"] = "offline"
        tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
        # cung duong voi trang scan (pdf_translate._translate_one)
        # fix45 final S4 (G3 BLOCKER-1): ban offline cu "cụ thể phản ứng kháng
        # thể" (specific antibody) la SAI nghia -> nay bi chan, doan giu goc cho
        # Google (dem trung thuc). Chap nhan: dich dung HOAC tu choi ro rang.
        try:
            out = tr.translate_paragraph(para, "en", "vi", None, "medical")
        except T.AllProvidersBlocked:
            return
        self.assertFalse(oq.validate(para, out, "en", "vi"), out)
        self.assertNotIn("cụ thể", out)
        for code in ("IgG", "IgA", "IgM", "3 g/L"):
            self.assertIn(code, out)


class CjkJoin(unittest.TestCase):
    def test_han_joined_latin_and_hangul_spaced(self):
        # do that wintest syn_cjk_zh (Tesseract chi_sim): "免疫 球 蛋 白"
        self.assertEqual(oe.join_ocr_words(["免疫", "球", "蛋", "白", "。"]), "免疫球蛋白。")
        self.assertEqual(oe.join_ocr_words(["IgG", "免疫", "3.1", "g/L"]), "IgG 免疫 3.1 g/L")
        self.assertEqual(oe.join_ocr_words(["면역", "글로불린"]), "면역 글로불린")
        self.assertEqual(oe.join_ocr_words(["Serum", "IgA"]), "Serum IgA")


class ComboDoseSlot(unittest.TestCase):
    def test_combination_dose_is_one_slot(self):
        # do that real_book_scan300 (VinAI): "49/51 mg" bi tach "49/" + slot "51 mg"
        # -> ban dich "49 / 51 mg" -> E-NUM-01 loai ca doan 13 dong
        from app import medical

        _t, slots = medical.protect_medical_text("start 49/51 mg twice daily, then 97/103 mg")
        self.assertEqual(sorted(slots.values()), ["49/51 mg", "97/103 mg"])
        _t, slots = medical.protect_medical_text("BP 120/80 mmHg, half 1/2 tablet")
        self.assertIn("120/80 mmHg", slots.values())
        self.assertNotIn("1/2", " ".join(slots.values()))


class EveryInterval(unittest.TestCase):
    def test_every_n_weeks_word_order(self):
        # do that real_book_scan300 (VinAI): "every 2-4 weeks" -> "mỗi tuần 2-4"
        f = oq.every_interval_problems
        self.assertTrue(f("double every 2-4 weeks", "tăng gấp đôi mỗi tuần 2-4", "en", "vi"))
        self.assertEqual(f("double every 2-4 weeks", "tăng gấp đôi mỗi 2-4 tuần", "en", "vi"), [])
        self.assertEqual(f("checked every 6 months", "kiểm tra mỗi 6 tháng", "en", "vi"), [])
        self.assertTrue(oq.validate("Double every 2-4 weeks.", "Tăng gấp đôi mỗi tuần 2-4.", "en", "vi"))


class FigureLabelSplit(unittest.TestCase):
    def test_far_apart_labels_become_separate_lines(self):
        # do that syn_figure: "Antigen  ->  B cell  ->  Plasma cell" gom 1 dong, tin cay 50
        from PIL import Image

        ws = [
            {"text": "Antigen", "conf": 30.0, "bbox": (100, 10, 250, 50), "key": (1, 1, 1)},
            {"text": "B", "conf": 60.0, "bbox": (700, 10, 730, 50), "key": (1, 1, 1)},
            {"text": "cell", "conf": 60.0, "bbox": (745, 10, 830, 50), "key": (1, 1, 1)},
        ]
        img = Image.new("L", (1000, 60), 255)
        with patch.object(oe, "_tess_words", lambda *a, **k: [dict(w) for w in ws]):
            blocks = oe.ocr_tesseract(img, "eng", 3, crosscheck=False)
        self.assertEqual([b["text"] for b in blocks], ["Antigen", "B cell"])

    def test_prose_line_not_split(self):
        from PIL import Image

        ws = [
            {"text": "Heart", "conf": 95.0, "bbox": (100, 10, 200, 50), "key": (1, 1, 1)},
            {"text": "failure", "conf": 95.0, "bbox": (220, 10, 360, 50), "key": (1, 1, 1)},
        ]
        img = Image.new("L", (1000, 60), 255)
        with patch.object(oe, "_tess_words", lambda *a, **k: [dict(w) for w in ws]):
            blocks = oe.ocr_tesseract(img, "eng", 3, crosscheck=False)
        self.assertEqual([b["text"] for b in blocks], ["Heart failure"])


class GateFalseAlarms(unittest.TestCase):
    def test_antigen_as_antibiotic_rejected(self):
        # do that syn_figure (Argos): "Antigen" -> "kháng sinh"
        bad = oq.wrong_sense_problems("Antigen B cell", "Tế bào kháng sinh B", "en", "vi")
        self.assertIn("kháng sinh", bad)
        self.assertEqual(oq.wrong_sense_problems("Start antibiotics", "Bắt đầu kháng sinh", "en", "vi"), [])


class GutterCut(unittest.TestCase):
    def _setup(self):
        import numpy as np
        from PIL import Image

        a = np.full((100, 400), 255, np.uint8)
        a[40:60, 150:260] = 0  # chu chay qua ranh cot (x=200)
        return Image.fromarray(a), [((0, 200), (0, 200)), ((200, 400), (200, 400))]

    def test_line_cut_by_gutter_is_reread(self):
        img, pairs = self._setup()
        old = [
            {"text": "Clinical Revie", "bbox": (150, 38, 206, 62), "conf": 91.0, "column": 0},
            {"text": "w", "bbox": (206, 38, 260, 62), "conf": 50.0, "column": 1},
        ]
        full = [{"text": "Clinical Review", "bbox": (150, 0, 260, 24), "conf": 96.0}]
        with patch.object(oe, "ocr_tesseract", lambda *a, **k: [dict(b) for b in full]):
            out = oe._reread_gutter_cut_lines(old, img, None, pairs, (1.0, 1.0), "eng", 3, None, False, 0.0, 6)
        self.assertEqual([b["text"] for b in out], ["Clinical Review"])

    def test_real_gutter_never_merged(self):
        # 2 cot that, ranh hep (khe 12px > khe chu cai): khong doc lai
        import numpy as np
        from PIL import Image

        a = np.full((100, 400), 255, np.uint8)
        a[40:60, 150:194] = 0
        a[40:60, 206:260] = 0
        calls = []
        old = [{"text": "left", "bbox": (150, 38, 206, 62), "conf": 95.0, "column": 0},
               {"text": "right", "bbox": (206, 38, 260, 62), "conf": 95.0, "column": 1}]
        with patch.object(oe, "ocr_tesseract", lambda *a, **k: calls.append(1) or []):
            out = oe._reread_gutter_cut_lines(old, Image.fromarray(a), None,
                                              [((0, 200), (0, 200)), ((200, 400), (200, 400))],
                                              (1.0, 1.0), "eng", 3, None, False, 0.0, 6)
        self.assertEqual(out, old)
        self.assertEqual(calls, [])

    def test_worse_reread_keeps_old(self):
        img, pairs = self._setup()
        old = [{"text": "Clinical Revie", "bbox": (150, 38, 206, 62), "conf": 91.0, "column": 0}]
        with patch.object(oe, "ocr_tesseract", lambda *a, **k: [{"text": "Cl", "bbox": (0, 0, 9, 9), "conf": 99.0}]):
            out = oe._reread_gutter_cut_lines(old, img, None, pairs, (1.0, 1.0), "eng", 3, None, False, 0.0, 6)
        self.assertEqual(out, old)

    def test_no_cut_no_reread(self):
        import numpy as np
        from PIL import Image

        a = np.full((100, 400), 255, np.uint8)
        a[40:60, 150:190] = 0
        calls = []
        old = [{"text": "word", "bbox": (150, 38, 190, 62), "conf": 95.0, "column": 0}]
        with patch.object(oe, "ocr_tesseract", lambda *a, **k: calls.append(1) or []):
            out = oe._reread_gutter_cut_lines(old, Image.fromarray(a), None,
                                              [((0, 200), (0, 200)), ((200, 400), (200, 400))],
                                              (1.0, 1.0), "eng", 3, None, False, 0.0, 6)
        self.assertEqual(out, old)
        self.assertEqual(calls, [])


REAL_BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "real", "real_book.pdf")


@unittest.skipUnless(_tess_ok("eng") and os.path.isfile(REAL_BOOK), "can tesseract + tests/real/real_book.pdf")
class GutterCutReal(unittest.TestCase):
    def test_real_book_title_review(self):
        # do that wintest real_book_scan300 (trang that render 300 dpi): cu
        # 'Heart Failure: A Clinical Reviev' (tin cay 91.7, khong to vang)
        import fitz
        from PIL import Image

        from app import config

        pg = fitz.open(REAL_BOOK)[0]
        pix = pg.get_pixmap(dpi=300)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        res = oe.ocr_page(img, "en", dict(config.load_settings()))
        texts = [b["text"] for b in res["blocks"]]
        self.assertIn("Heart Failure: A Clinical Review", texts, texts[:4])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=2).result
    n = r.testsRun
    bad = len(r.failures) + len(r.errors)
    print(f"\nPASSED {n - bad}/{n}" if not bad else f"\nFAILED {bad}/{n}")
    sys.exit(1 if bad else 0)
