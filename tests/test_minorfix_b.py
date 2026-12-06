"""MINORFIX-B (v1.6.7): luoi an toan "muc khong duoc doc".

Moi test goi HAM THAT cua app/ocr_engine.py. Phai FAIL tren ban truoc MINORFIX-B
(ocr_engine sau A1) va PASS tren ban moi.

  B1  ca dong chu bi MOI cach doc bo sot (en Arial mo nang 200 dpi, bench A1) -> lay lai, to vang.
  B2  find_unread_rows: hang muc ngoai moi dong -> tim thay (tong hop).
  B3  A14: so le NGOAI moi dong -> flag_unread_ink bao (truoc day bo qua im lang),
      doc lai duoc -> khoi chu vang.
  B4  'C2'/'c2' (bang bo the, sach cua user): chu hoa/thuong theo chieu cao chu so.
  B5  A13: o Fibrinogen b05_p002 (sach cua user, fixture rieng tu - skip neu khong co).
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os  # noqa: I001
import sys
try:  # MINORFIX-C: UTF-8 stdout truoc lenh in dau tien (test_final_s3 H; Windows cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import ocr_engine as OE  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures")
PRIV = os.environ.get("SACHDICH_PRIVATE_FIXTURES", "")
TESS = os.environ.get("SACHDICH_TESSERACT") or None


def _font(size):
    for p in (os.path.expanduser("~/workspace/winfonts/arial.ttf"), "C:/Windows/Fonts/arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _page(lines, size=(1400, 700), fs=30, x=80, y0=80, step=48):
    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    F = _font(fs)
    boxes = []
    for k, t in enumerate(lines):
        if t is None:
            boxes.append(None)
            continue
        y = y0 + k * step
        d.text((x, y), t, font=F, fill=0)
        bb = d.textbbox((x, y), t, font=F)
        boxes.append(bb)
    return im, boxes


def _have_tess():
    try:
        OE._tess_words(Image.new("L", (40, 20), 255), "eng", 7)
        return True
    except Exception:  # noqa: BLE001
        return False


class B1LostLines(unittest.TestCase):
    def test_lines_lost_by_every_view_are_recovered_yellow(self):
        if not _have_tess():
            self.skipTest("no tesseract")
        from app import config

        img = Image.open(os.path.join(FX, "b_en_blur_heavy_200_arial.jpg")).convert("RGB")
        opts = dict(config.DEFAULT_SETTINGS)
        opts["ocr_engine"] = "tesseract"
        res = OE.ocr_page(img, "en", opts, TESS)
        t = " ".join(res["text"].split())
        low = set(res["low_conf_words"])
        # 2 dong ma ban truoc mat IM LANG (khong vang, khong canh bao)
        self.assertIn("physical examination", t)
        self.assertIn("community-acquired pneumonia", t)
        for w in ("physical", "community-acquired", "pneumonia", "comorbidities"):
            self.assertIn(w, low, w)
        # thu tu doc dung: dong lay lai nam giua 2 dong ke ben
        self.assertLess(t.index("Diagnosis"), t.index("physical examination"))
        self.assertLess(t.index("physical examination"), t.index("measurement of plasma"))
        self.assertLess(t.index("community-acquired"), t.index("amoxicillin 500"))


class B2FindRows(unittest.TestCase):
    def test_row_outside_all_lines_found(self):
        import numpy as np

        im, bb = _page(["Line one has a few words here", "Line two is never read by OCR",
                        "Line three has words too"])
        ink = np.asarray(im) < 128
        lh = bb[0][3] - bb[0][1]
        rows = OE.find_unread_rows(ink, [bb[0], bb[2]], lh)
        self.assertEqual(len(rows), 1)
        self.assertTrue(bb[1][1] - 3 <= rows[0][1] <= bb[1][3])
        # moi dong da doc -> khong co gi
        self.assertEqual(OE.find_unread_rows(ink, bb, lh), [])

    def test_single_dot_or_stroke_is_not_a_row(self):
        import numpy as np

        im, bb = _page(["Line one has a few words here", None, "Line three has words too"])
        d = ImageDraw.Draw(im)
        d.ellipse((300, 140, 306, 146), fill=0)  # vet bui
        d.line((80, 150, 1000, 150), fill=0, width=2)  # duong ke
        ink = np.asarray(im) < 128
        lh = bb[0][3] - bb[0][1]
        self.assertEqual(OE.find_unread_rows(ink, [bb[0], bb[2]], lh), [])


class B3LoneInk(unittest.TestCase):
    def _blocks(self, bb, texts):
        return [{"bbox": tuple(b), "text": t, "words": [{"text": w, "conf": 95.0} for w in t.split()]}
                for b, t in zip(bb, texts)]

    def test_lone_number_outside_any_line_is_reported(self):
        texts = ["Paragraph text line one here", "Paragraph text line two here", "Paragraph line three"]
        im, bb = _page(texts + [None, None], size=(1400, 500))
        d = ImageDraw.Draw(im)
        d.text((300, 80 + 3 * 48 + 20), "37", font=_font(30), fill=0)
        lone = []
        flags, n = OE.flag_unread_ink(im.convert("RGB"), self._blocks(bb[:3], texts), lone=lone)
        self.assertGreaterEqual(n, 1)
        self.assertEqual(len(lone), 1)
        self.assertTrue(flags)  # chu gan nhat to vang

    def test_lone_number_is_reread_as_yellow_block(self):
        if not _have_tess():
            self.skipTest("no tesseract")
        texts = ["Paragraph text line one here", "Paragraph text line two here", "Paragraph line three"]
        im, bb = _page(texts + [None, None], size=(1400, 500))
        d = ImageDraw.Draw(im)
        d.text((300, 80 + 3 * 48 + 20), "37", font=_font(30), fill=0)
        added = []
        flags, n = OE.flag_unread_ink(im.convert("RGB"), self._blocks(bb[:3], texts), tess_lang="eng",
                                      added=added)
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["text"], "37")
        self.assertTrue(all(w["conf"] <= OE.CROSSCHECK_FLAG_CONF for w in added[0]["words"]))

    def test_clean_page_no_report(self):
        texts = ["Paragraph text line one here", "Paragraph text line two here", "Paragraph line three"]
        im, bb = _page(texts, size=(1400, 400))
        lone = []
        flags, n = OE.flag_unread_ink(im.convert("RGB"), self._blocks(bb, texts), lone=lone)
        self.assertEqual((n, lone), (0, []))


class B4LetterDigitCase(unittest.TestCase):
    def _ev(self, t, fontname="arial.ttf", fs=42):
        import numpy as np

        im = Image.new("L", (220, 100), 255)
        d = ImageDraw.Draw(im)
        d.text((20, 20), t, font=_font(fs), fill=0)
        ink = np.asarray(im) < 128
        ys, xs = np.where(ink)
        return OE.letter_digit_case_evidence(ink, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1), t)

    def test_synthetic(self):
        for t in ("C2", "C3", "O2", "S1", "X5", "C12"):
            self.assertEqual(self._ev(t), "upper", t)
            self.assertEqual(self._ev(t.lower()), "lower", t.lower())

    def test_fix_initial_case_upper_and_yellow(self):
        import numpy as np

        im = Image.new("L", (220, 100), 255)
        ImageDraw.Draw(im).text((20, 20), "C2", font=_font(42), fill=0)
        ink = np.asarray(im) < 128
        ys, xs = np.where(ink)
        w = {"text": "c2", "conf": 88.0, "bbox": (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)}
        OE.fix_initial_case(im, [w])
        # FIX-F9 NOGUESS: chu doc "c2" GIU NGUYEN (khong sua "C2"), chi to vang
        self.assertEqual(w["text"], "c2")
        self.assertLessEqual(w["conf"], OE.CROSSCHECK_FLAG_CONF)

    def test_user_book_crop(self):
        p = os.path.join(PRIV, "b05_p008_C2C3.png")
        if not PRIV or not os.path.exists(p):
            self.skipTest("private fixture (sach cua user) khong co")
        import numpy as np

        ink = np.asarray(Image.open(p).convert("L")) < 128
        # crop (700,1200)-(1400,1520) cua trang 4488x6377; khung o tu ban doc that
        for bb, t in (((104, 82, 201, 144), "c2"), ((104, 212, 201, 274), "c3")):
            self.assertEqual(OE.letter_digit_case_evidence(ink, bb, t), "upper", t)


class B5Fibrinogen(unittest.TestCase):
    def test_fibrinogen_cell_read_yellow(self):
        p = os.path.join(PRIV, "b05_p002.png")
        if not PRIV or not os.path.exists(p):
            self.skipTest("private fixture (sach cua user) khong co")
        if not _have_tess():
            self.skipTest("no tesseract")
        from app import config

        Image.MAX_IMAGE_PIXELS = None
        img = Image.open(p).convert("RGB")
        opts = dict(config.DEFAULT_SETTINGS)
        opts["ocr_engine"] = "tesseract"
        res = OE.ocr_page(img, "vi", opts, TESS)
        t = res["text"]
        self.assertRegex(t, r"200\s*-\s*400")
        low = " ".join(res["low_conf_words"])
        self.assertRegex(low, r"200\s*-\s*400")
        # o tieu de bang 'Yếu tố' doc 'Yêu tó' (sai dau, tin cay ~90) -> phai vang
        for bad in ("Yêu", "tó"):
            if bad in t.split():
                self.assertIn(bad, res["low_conf_words"], bad)
        # manh vien chu '0'/'3' canh '120'/'320' khong duoc chen thanh so le
        self.assertNotRegex(t, r"320\s+3\b")


if __name__ == "__main__":
    unittest.main()


class B6PunctAlternatives(unittest.TestCase):
    def test_unit_flag_only_when_partner_alternative(self):
        words = [{"text": "mmHg:", "conf": 92.0, "bbox": (0, 0, 50, 20)},
                 {"text": "daily.", "conf": 95.0, "bbox": (60, 0, 110, 20)},
                 {"text": "dose", "conf": 95.0, "bbox": (120, 0, 160, 20)}]
        hw = [{"text": "mmHg:", "bbox": (0, 0, 50, 20), "chars": [["m", []], ["m", []], ["H", []], ["g", []], [":", [[";", 36.5]]]]},
              {"text": "daily.", "bbox": (60, 0, 110, 20), "chars": [["d", []], ["a", []], ["i", []], ["l", []], ["y", []], [".", [[",", 7.4]]]]},
              {"text": "dose", "bbox": (120, 0, 160, 20), "chars": [["d", []], ["o", []], ["s", []], ["e", []]]}]
        n = OE.flag_punct_alternatives(words, hw)
        self.assertEqual(n, 1)
        self.assertLessEqual(words[0]["conf"], OE.CROSSCHECK_FLAG_CONF)
        self.assertEqual(words[0]["text"], "mmHg:")  # khong doi chu
        self.assertEqual((words[1]["conf"], words[2]["conf"]), (95.0, 95.0))

    def _page(self, name):
        if not _have_tess():
            self.skipTest("no tesseract")
        try:
            OE._tess_words(Image.new("L", (40, 20), 255), "fra", 7)
        except Exception:  # noqa: BLE001
            self.skipTest("no fra")
        from app import config

        img = Image.open(os.path.join(FX, name)).convert("RGB")
        opts = dict(config.DEFAULT_SETTINGS)
        opts["ocr_engine"] = "tesseract"
        return OE.ocr_page(img, "fr", opts, TESS)

    def _assert_colons_yellow(self, res):
        # Van ban goc (scripts/ocr_benchmark TEXTS['fr']) KHONG co dau ':' nao -> moi ':' la loi
        # doc nham ';' -> phai vang (truoc MINORFIX-B: im lang).
        from app.review_nav import occurrences

        text = res["text"]
        ys = set()
        for s_, e_, _w, _k in occurrences(text, res["low_conf_words"]):
            ys.update(range(s_, e_))
        bad = [i for i, c in enumerate(text) if c == ":" and i not in ys]
        self.assertEqual(bad, [], text)

    def test_ci7_fr_stain_300(self):
        self._assert_colons_yellow(self._page("b_fr_stain_300_times_ci7.jpg"))

    def test_ci7_fr_blur_heavy_200(self):
        self._assert_colons_yellow(self._page("b_fr_blur_heavy_200_times_ci7.jpg"))


class B7KoreanMidParticle(unittest.TestCase):
    def test_mid_word_particle_yellow_ci7_case(self):
        # CI #7 ko blur_heavy 200: '메토프롤롤은' -> '메토프를롤은' im lang
        b = [{"words": [{"text": c, "conf": 96.0} for c in "베타차단제인 메토프를롤은 하루"]}]
        self.assertEqual(OE.flag_ko_mid_particle(b), 2)
        low = [u["text"] for u in b[0]["words"] if u["conf"] <= OE.CROSSCHECK_FLAG_CONF]
        self.assertEqual(low, ["를", "롤"])

    def test_word_final_particle_not_flagged(self):
        b = [{"words": [{"text": "환자를 ", "conf": 96.0}, {"text": "치료한다.", "conf": 96.0}]}]
        self.assertEqual(OE.flag_ko_mid_particle(b), 0)

    def test_bench_reference_text_has_no_false_flag(self):
        from scripts.ocr_benchmark import TEXTS

        b = [{"words": [{"text": c, "conf": 96.0} for c in "\n".join(TEXTS["ko"])]}]
        self.assertEqual(OE.flag_ko_mid_particle(b), 0)
