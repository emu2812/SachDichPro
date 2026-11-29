"""Test mang sang tu VI-Translate (fix45, A3).

Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
2026-11-24. Nguon: tests/test_google_browser.py (BrowserPageTests) va
tests/test_ocr.py (test_residual_ink_check_distinguishes_clean_and_dirty_regions).
Chi doi import pdf2zh.* -> app.* va ENDPOINT -> GOOGLE_TRANSLATE_URL.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import unittest
from types import SimpleNamespace
from urllib.parse import urlencode

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.google_browser import GOOGLE_TRANSLATE_URL as ENDPOINT  # noqa: E402
from app.google_browser import page_verdict  # noqa: E402
from app.ocr_inpaint import _residual_ink_fraction  # noqa: E402


class BrowserPageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.params = {"sl": "en", "tl": "vi", "q": "One.\n\nTwo."}
        self.url = ENDPOINT + "?" + urlencode(self.params)

    def test_current_result_keeps_line_breaks_and_formula_tags(self):
        text = "Một.\n\nHai <b0></b0>."
        self.assertEqual(page_verdict({"url": self.url, "result": text}, self.params), ("result", text))

    def test_previous_query_cannot_answer_the_next_request(self):
        params = dict(self.params, q="Other private paragraph")
        self.assertEqual(page_verdict({"url": self.url, "result": "Old result"}, params), ("loading", ""))

    def test_foreign_page_cannot_supply_a_translation(self):
        for url in ("https://example.org/m?" + urlencode(self.params),
                    "https://translate.google.com.evil/m?" + urlencode(self.params)):
            with self.subTest(url=url):
                self.assertEqual(page_verdict({"url": url, "result": "Untrusted"}, self.params), ("loading", ""))

    def test_captcha_is_reported_for_human_verification(self):
        self.assertEqual(
            page_verdict({"url": "https://www.google.com/sorry/index", "body": "CAPTCHA"}, self.params),
            ("verification", ""),
        )

    def test_prose_about_unusual_traffic_is_a_normal_result(self):
        text = "Our systems have detected unusual traffic"
        self.assertEqual(page_verdict({"url": self.url, "result": text}, self.params), ("result", text))


class InkTests(unittest.TestCase):
    def test_residual_ink_check_distinguishes_clean_and_dirty_regions(self):
        line = SimpleNamespace(polygon=((20, 20), (180, 20), (180, 70), (20, 70)))
        clean = np.full((100, 200, 3), 255, dtype=np.uint8)
        dirty = clean.copy()
        cv2.putText(dirty, "OCR", (30, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
        self.assertEqual(_residual_ink_fraction(clean, line), 0.0)
        self.assertGreater(_residual_ink_fraction(dirty, line), 0.02)


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=2).result
    n = r.testsRun
    bad = len(r.failures) + len(r.errors)
    print(f"\nPASSED {n - bad}/{n}" if not bad else f"\nFAILED {bad}/{n}")
    sys.exit(1 if bad else 0)
