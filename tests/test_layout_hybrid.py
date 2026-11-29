"""Test mo hinh bo cuc LAI (DocLayout-YOLO) trong duong OCR trang scan.

Phan 1 (ProviderChoice/OptimizedGraphCache/InferenceFallback) ported from
VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0), itself
derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on 2026-11-24.
Nguon: tests/test_doclayout.py (dong 23-129). Chi doi import pdf2zh.* -> app.*.
Phan 2 (SachDich Pro): annotate/thu tu doc/fail-soft/overlay khong viet de vung
hinh. Chay: python tests/test_layout_hybrid.py  (in PASSED n/n).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile
import threading
import unittest
from collections import Counter
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import doclayout  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app.doclayout import (  # noqa: E402
    LayoutModelError,
    OnnxModel,
    can_cache_optimized_graph,
    has_accelerator,
    preferred_providers,
)
from app.layout_hybrid import annotate_blocks, order_regions  # noqa: E402

APPLE_SILICON = ["CoreMLExecutionProvider", "AzureExecutionProvider", "CPUExecutionProvider"]


# ------------------------------------------------------------ ported (VI)
class OptimizedGraphCacheTests(unittest.TestCase):
    def test_source_cpu_runtime_may_cache(self):
        self.assertTrue(can_cache_optimized_graph(["CPUExecutionProvider"], frozen=False))

    def test_frozen_release_never_writes_hardware_specific_graph(self):
        self.assertFalse(can_cache_optimized_graph(["CPUExecutionProvider"], frozen=True))

    def test_compiled_provider_is_not_serialized(self):
        self.assertFalse(
            can_cache_optimized_graph(["CoreMLExecutionProvider", "CPUExecutionProvider"], frozen=False)
        )


class ProviderChoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        backend = patch.object(doclayout, "_preferred_backend", None)
        backend.start()
        self.addCleanup(backend.stop)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(doclayout.BACKEND_VARIABLE, None)
        available = patch.object(doclayout.onnxruntime, "get_available_providers", return_value=APPLE_SILICON)
        available.start()
        self.addCleanup(available.stop)

    def test_coreml_is_never_chosen_by_default(self):
        self.assertEqual(preferred_providers(), ["CPUExecutionProvider"])

    def test_a_hardware_provider_is_opt_in(self):
        os.environ[doclayout.BACKEND_VARIABLE] = "coreml"
        self.assertEqual(preferred_providers(), ["CoreMLExecutionProvider", "CPUExecutionProvider"])

    def test_auto_restores_every_available_provider(self):
        self.assertEqual(preferred_providers("auto"), APPLE_SILICON)

    def test_unavailable_or_unknown_backend_falls_back_to_cpu(self):
        self.assertEqual(preferred_providers("cuda"), ["CPUExecutionProvider"])
        self.assertEqual(preferred_providers("tpu"), ["CPUExecutionProvider"])

    def test_remote_azure_provider_is_not_an_accelerator(self):
        self.assertFalse(has_accelerator(["AzureExecutionProvider", "CPUExecutionProvider"]))
        self.assertTrue(has_accelerator(APPLE_SILICON))


class FakeSession:
    def __init__(self, providers, outcome) -> None:
        self.providers = providers
        self.outcome = outcome
        self.runs = 0

    def get_providers(self):
        return self.providers

    def run(self, _outputs, _inputs):
        self.runs += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return [self.outcome]


def model_with(session, cpu):
    model = object.__new__(OnnxModel)
    model.model_path = "doclayout.onnx"
    model._session_lock = threading.Lock()
    model.model = session
    model._session = lambda providers: cpu
    return model


class InferenceFallbackTests(unittest.TestCase):
    def test_failed_accelerator_moves_the_rest_of_the_run_to_the_cpu(self):
        answer = np.zeros((1, 3, 6), dtype=np.float32)
        coreml = FakeSession(["CoreMLExecutionProvider", "CPUExecutionProvider"],
                             RuntimeError("Error executing model: Error in building plan."))
        cpu = FakeSession(["CPUExecutionProvider"], answer)
        model = model_with(coreml, cpu)
        with self.assertLogs("app.doclayout", "WARNING"):
            first = model.run(np.zeros((1, 3, 32, 32), dtype=np.float32))
        second = model.run(np.zeros((1, 3, 32, 32), dtype=np.float32))
        self.assertIs(first, answer)
        self.assertIs(second, answer)
        self.assertIs(model.model, cpu)
        self.assertEqual((coreml.runs, cpu.runs), (1, 2))

    def test_cpu_failure_is_reported_as_a_layout_model_error(self):
        cpu = FakeSession(["CPUExecutionProvider"], RuntimeError("bad input"))
        model = model_with(cpu, cpu)
        with self.assertRaises(LayoutModelError) as raised:
            model.run(np.zeros((1, 3, 32, 32), dtype=np.float32))
        self.assertIn("bad input", str(raised.exception))
        self.assertEqual(cpu.runs, 1)


# ------------------------------------------------------------ SachDich Pro
def blk(text, bbox, conf=92):
    return {"text": text, "bbox": bbox, "conf": conf}


class OrderTests(unittest.TestCase):
    def test_two_columns_left_column_first(self):
        boxes = [(0, 0, 1000, 50), (0, 100, 450, 500), (500, 100, 1000, 300),
                 (0, 520, 450, 800), (500, 320, 1000, 800), (0, 900, 1000, 950)]
        self.assertEqual(order_regions(boxes, 1000), [0, 1, 3, 2, 4, 5])

    def test_single_column_is_top_to_bottom(self):
        boxes = [(0, 300, 900, 400), (0, 0, 900, 100), (0, 150, 900, 250)]
        self.assertEqual(order_regions(boxes, 1000), [1, 2, 0])

    def test_annotate_orders_lines_by_column(self):
        regs = [("plain text", (0, 100, 450, 500), 0.95), ("plain text", (500, 100, 1000, 500), 0.95)]
        b = [blk("right one", (510, 110, 990, 140)), blk("left one", (10, 110, 440, 140)),
             blk("left two", (10, 150, 440, 180)), blk("right two", (510, 150, 990, 180))]
        annotate_blocks(b, regs, 1000.0)
        order = [x["text"] for x in sorted(b, key=lambda x: x["layout_order"])]
        self.assertEqual(order, ["left one", "left two", "right one", "right two"])


class AnnotateTests(unittest.TestCase):
    def test_line_inside_figure_is_protected(self):
        b = [blk("C2 A 4", (300, 1200, 420, 1240))]
        st = annotate_blocks(b, [("figure", (0, 1000, 2400, 2800), 0.43)], 2550.0)
        self.assertEqual(b[0]["layout_protected"], "figure")
        self.assertEqual(st["protected"]["figure"], 1)

    def test_title_region_wins_over_large_figure_box(self):
        regs = [("figure", (0, 0, 2400, 2800), 0.43), ("title", (770, 220, 2380, 744), 0.78)]
        b = [blk("CLINICAL", (1500, 400, 2370, 560))]
        annotate_blocks(b, regs, 2550.0)
        self.assertIsNone(b[0]["layout_protected"])
        self.assertEqual(b[0]["layout_class"], "title")

    def test_formula_is_protected_abandon_and_table_are_not(self):
        regs = [("isolate_formula", (600, 500, 1500, 680), 0.94), ("abandon", (1700, 3080, 2450, 3190), 0.74),
                ("table", (200, 730, 2250, 960), 0.96)]
        b = [blk("CrCl = (140 - age)", (620, 520, 1480, 600)), blk("ELSEVIER Saunders", (1750, 3100, 2400, 3170)),
             blk("Serum IgG 6.0-16.0 g/L", (210, 780, 1200, 820))]
        annotate_blocks(b, regs, 2480.0)
        self.assertEqual([x["layout_protected"] for x in b], ["formula", None, None])
        self.assertEqual(b[1]["layout_class"], "abandon")
        self.assertEqual(b[2]["layout_class"], "table")

    def test_no_regions_changes_nothing_but_order(self):
        b = [blk("b", (10, 300, 500, 330)), blk("a", (10, 100, 500, 130))]
        st = annotate_blocks(b, [], 1000.0)
        self.assertEqual(sum(st["protected"].values()), 0)
        self.assertTrue(all(x["layout_protected"] is None for x in b))
        self.assertEqual(sorted(b, key=lambda x: x["layout_order"])[0]["text"], "a")

    def test_low_confidence_regions_ignored(self):
        b = [blk("Real text", (10, 10, 300, 40))]
        annotate_blocks(b, [("figure", (0, 0, 1000, 1000), 0.1)], 1000.0)
        self.assertIsNone(b[0]["layout_protected"])


class FakeModel:
    """predict() giong OnnxModel (YoloResult)."""

    def __init__(self, dets, names=None, fail=False):
        self.dets, self.fail = dets, fail
        self.names = names or {0: "title", 1: "plain text", 2: "abandon", 3: "figure", 5: "table",
                               8: "isolate_formula"}

    def predict(self, image, imgsz=1024, **kw):
        if self.fail:
            raise LayoutModelError("boom")
        return [doclayout.YoloResult(boxes=np.array(self.dets, dtype=np.float32).reshape(-1, 6), names=self.names)]


def _report():
    return {"skipped_blocks": 0, "translated_blocks": 0, "failure_reasons": Counter(), "warnings": []}


class MapTranslator:
    def translate_paragraph(self, text, *a, **k):
        return "VI " + text

    translate_text = translate_paragraph


class ApplyLayoutTests(unittest.TestCase):
    def setUp(self):
        doclayout.reset_layout_model()
        self.addCleanup(doclayout.reset_layout_model)
        self.img = Image.new("RGB", (1000, 1400), "white")

    def test_disabled_by_setting_leaves_blocks_untouched(self):
        b = [blk("Hello world", (10, 10, 300, 40))]
        rep = _report()
        self.assertFalse(P._apply_layout_model(self.img, b, {"ocr_layout_model": False}, rep, 0))
        self.assertNotIn("layout_protected", b[0])
        self.assertEqual(rep["warnings"], [])

    def test_missing_model_falls_back_and_tells_user_once(self):
        b = [blk("Hello world", (10, 10, 300, 40))]
        rep = _report()
        with patch.object(doclayout, "layout_model_path", return_value=None), \
                patch.dict(os.environ, {"SACHDICH_LAYOUT": "1"}):
            self.assertFalse(P._apply_layout_model(self.img, b, {}, rep, 0))
            self.assertFalse(P._apply_layout_model(self.img, b, {}, rep, 1))
        self.assertNotIn("layout_protected", b[0])
        self.assertEqual(len([w for w in rep["warnings"] if "Mô hình bố cục" in w]), 1)
        self.assertIn("missing", rep["warnings"][0])
        self.assertEqual(rep["layout"]["status"], "unavailable: missing")

    def test_checksum_mismatch_is_refused(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, doclayout.LAYOUT_MODEL_FILE)
        with open(p, "wb") as f:
            f.truncate(doclayout.LAYOUT_MODEL_SIZE)  # dung kich thuoc, sai noi dung
        with patch.object(doclayout, "layout_model_path", return_value=p), \
                patch.dict(os.environ, {"SACHDICH_LAYOUT": "1"}):
            self.assertIsNone(doclayout.get_layout_model())
        self.assertEqual(doclayout.get_layout_status(), (False, "checksum"))

    def test_load_error_never_raises(self):
        with patch.object(doclayout, "layout_model_path", return_value="/x.onnx"), \
                patch.object(doclayout, "_sha256", return_value=doclayout.LAYOUT_MODEL_SHA256), \
                patch.object(doclayout, "OnnxModel", side_effect=OSError("DLL load failed")), \
                patch.dict(os.environ, {"SACHDICH_LAYOUT": "1"}):
            self.assertIsNone(doclayout.get_layout_model())
        self.assertEqual(doclayout.get_layout_status(), (False, "load: OSError"))

    def test_inference_error_reverts_page_to_old_path(self):
        b = [blk("Hello world", (10, 10, 300, 40))]
        rep = _report()
        with patch.object(doclayout, "get_layout_model", return_value=FakeModel([], fail=True)):
            self.assertFalse(P._apply_layout_model(self.img, b, {}, rep, 2))
        self.assertNotIn("layout_protected", b[0])
        self.assertTrue(any("Trang 3 (scan): mô hình bố cục trang bị lỗi" in w for w in rep["warnings"]))

    def test_fake_model_protects_figure_line(self):
        b = [blk("Real paragraph text here", (50, 100, 900, 140)), blk("Y)", (300, 700, 340, 740))]
        dets = [[40, 90, 950, 150, 0.95, 1], [100, 500, 900, 1000, 0.9, 3]]
        rep = _report()
        with patch.object(doclayout, "get_layout_model", return_value=FakeModel(dets)):
            self.assertTrue(P._apply_layout_model(self.img, b, {}, rep, 0))
        self.assertEqual([x["layout_protected"] for x in b], [None, "figure"])
        self.assertTrue(any("Giữ nguyên vùng hình" in w for w in rep["warnings"]))


class OverlayTests(unittest.TestCase):
    def test_protected_line_is_not_painted_over(self):
        img = Image.new("RGB", (595, 842), "white")
        doc = fitz.open()
        pg = doc.new_page(width=595, height=842)
        blocks = [
            {"text": "Hello world test", "bbox": (50, 100, 300, 130), "conf": 95, "layout_order": 0,
             "layout_protected": None, "layout_region": 0},
            {"text": "Antigen label", "bbox": (50, 400, 300, 430), "conf": 95, "layout_order": 1,
             "layout_protected": "figure", "layout_region": 1},
            {"text": "x = 1 + y", "bbox": (50, 500, 300, 530), "conf": 95, "layout_order": 2,
             "layout_protected": "formula", "layout_region": 2},
        ]
        rep = _report()
        P.overlay_ocr_page(pg, img, blocks, MapTranslator(), {"src_lang": "en", "dst_lang": "vi"}, rep, 0)
        vis, inv = [], []
        for bl in pg.get_text("rawdict")["blocks"]:
            for ln in bl.get("lines", []):
                t = "".join(c["c"] for s in ln["spans"] for c in s["chars"])
                (inv if ln["spans"][0].get("alpha", 255) == 0 else vis).append(t)
        self.assertTrue(any("VI Hello" in t for t in vis), vis)
        self.assertFalse(any("Antigen" in t for t in vis))
        self.assertTrue(any("Antigen" in t for t in inv))  # van tim kiem duoc
        self.assertEqual(rep["failure_reasons"]["cong_thuc"], 1)
        self.assertEqual(rep["translated_blocks"], 1)

    def test_layout_order_drives_processing_order(self):
        seen = []
        orig = P._overlay_ocr_blocks

        def spy(page, img, blocks, *a, **k):
            seen.extend(b["text"] for b in blocks)

        P._overlay_ocr_blocks = spy
        try:
            doc = fitz.open()
            pg = doc.new_page(width=595, height=842)
            blocks = [{"text": "R1", "bbox": (300, 100, 550, 120), "conf": 95, "layout_order": 2},
                      {"text": "L1", "bbox": (20, 100, 280, 120), "conf": 95, "layout_order": 0},
                      {"text": "L2", "bbox": (20, 130, 280, 150), "conf": 95, "layout_order": 1}]
            P.overlay_ocr_page(pg, Image.new("RGB", (595, 842), "white"), blocks, MapTranslator(),
                               {"src_lang": "en", "dst_lang": "vi"}, _report(), 0)
        finally:
            P._overlay_ocr_blocks = orig
        self.assertEqual(seen, ["L1", "L2", "R1"])

    def test_every_inserted_table_patch_is_counted_for_the_audit(self):
        # Do that interior_200/300: o bang che 1 mau + ve lai duong ke chen 1
        # anh ma khong dem -> kiem chung sau xuat bao nham E-IMAGE-COUNT.
        from PIL import ImageDraw

        img = Image.new("RGB", (595, 842), "white")
        d = ImageDraw.Draw(img)
        for y in (101, 132, 141, 171):  # duong ke sat chu (nam trong vung che)
            d.line((40, y, 560, y), fill="black", width=2)
        d.text((55, 110), "Serum IgG low", fill="black")
        d.text((55, 150), "Serum IgA absent", fill="black")
        doc = fitz.open()
        pg = doc.new_page(width=595, height=842)
        blocks = [
            {"text": "Serum IgG low", "bbox": (50, 100, 520, 130), "conf": 95, "layout_order": 0,
             "layout_protected": None, "layout_region": 0, "layout_class": "table",
             "layout_bbox": (35, 85, 565, 185)},
            {"text": "Serum IgA absent", "bbox": (50, 140, 520, 170), "conf": 95, "layout_order": 1,
             "layout_protected": None, "layout_region": 0, "layout_class": "table",
             "layout_bbox": (35, 85, 565, 185)},
        ]
        rep = _report()
        P.overlay_ocr_page(pg, img, blocks, MapTranslator(), {"src_lang": "en", "dst_lang": "vi"}, rep, 0)
        self.assertEqual(rep["translated_blocks"], 2)
        n_patch = rep.get("inpainted_by_page", {}).get(0, 0)
        self.assertGreater(rep.get("table_rule_px_restored", 0), 0)
        # 1 anh nen full-page + moi mieng va da chen
        self.assertEqual(1 + n_patch, len(pg.get_images()))


class TitleGroupTests(unittest.TestCase):
    def test_title_lines_in_separate_model_regions_still_join(self):
        # do that cover_300: mo hinh tach "ESSENTIALS OF"/"CLINICAL"/"IMMUNOLOGY"
        # thanh 3 vung "plain text" conf 0.27-0.5 -> khong duoc chan gop tieu de
        # (truoc khi sua: "Y TE" / "MIEN DICH").
        regs = [("plain text", (964, 380, 1491, 455), 0.30), ("plain text", (1036, 504, 1413, 593), 0.27),
                ("plain text", (939, 653, 1516, 745), 0.50)]
        b = [blk("ESSENTIALS OF", (980, 392, 1484, 442)), blk("CLINICAL", (1049, 518, 1416, 577)),
             blk("IMMUNOLOGY", (958, 669, 1511, 729)), blk("SEVENTH EDITION", (1073, 870, 1395, 897)),
             blk("HELEN R. MARSH | DAVID P. OKAFOR", (771, 810, 1698, 841)),
             blk("with website", (1154, 936, 1316, 960)), blk("NORTHGATE Medical", (1033, 994, 1437, 1027))]
        annotate_blocks(b, regs, 2481.0)
        self.assertEqual(len({x["layout_region"] for x in b[:3]}), 3)
        groups = P.ocr_title_groups(sorted(b, key=lambda x: x["layout_order"]))
        self.assertTrue(any(len(g) >= 2 for g in groups), groups)

    def test_protected_line_never_joins_a_title(self):
        b = [dict(blk("CLINICAL", (1049, 518, 1416, 577)), layout_protected=None),
             dict(blk("IMMUNOLOGY", (958, 669, 1511, 729)), layout_protected="figure"),
             blk("small text line", (958, 900, 1300, 930))]
        self.assertEqual(P.ocr_title_groups(b), [])


class TableRuleTests(unittest.TestCase):
    def test_rule_under_cell_text_is_redrawn(self):
        import cv2
        from PIL import ImageDraw

        from app.layout_hybrid import restore_rules, table_rules_mask

        img = Image.new("RGB", (600, 200), "white")
        d = ImageDraw.Draw(img)
        d.line((20, 100, 580, 100), fill="black", width=3)
        d.text((60, 85), "Serum IgG", fill="black")
        rules = table_rules_mask(img, (10, 10, 590, 190))
        self.assertIsNotNone(rules)
        png, n = restore_rules(img, (50, 80, 300, 120), rules, None, (1.0, 1.0, 1.0))
        self.assertGreater(n, 0)
        a = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertLess(int(a[20, 100]), 100)  # duong ke (y=100) duoc ve lai
        self.assertGreater(int(a[8, 20]), 200)  # chu "Serum" (y~88) khong ve lai
        self.assertIsNone(restore_rules(img, (50, 20, 300, 60), rules, None, (1, 1, 1)))
        # duong ke di qua cho ban dich se viet -> khong ve (khong gach ngang chu dich)
        png2, n2 = restore_rules(img, (50, 80, 300, 120), rules, None, (1.0, 1.0, 1.0),
                                 exclude_px=(50, 80, 150, 120))
        b = cv2.imdecode(np.frombuffer(png2, np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertGreater(int(b[20, 50]), 200)  # x=100: trong vung chu dich -> nen
        self.assertLess(int(b[20, 200]), 100)  # x=250: ngoai -> duong ke ve lai
        self.assertLess(n2, n)


@unittest.skipUnless(doclayout.layout_model_path(), "mo hinh bo cuc chua tai (scripts/fetch_layout_model.py)")
class RealModelTests(unittest.TestCase):
    def test_real_model_finds_formula_and_figure(self):
        doclayout.reset_layout_model()
        m = doclayout.get_layout_model()
        self.assertIsNotNone(m, doclayout.get_layout_status())
        from app.layout_hybrid import layout_regions

        doc = fitz.open()
        pg = doc.new_page(width=595, height=842)
        body = ("Renal function determines the dose of many drugs that are cleared by the kidney. " * 4)
        pg.insert_textbox(fitz.Rect(60, 60, 535, 200), body, fontsize=11)
        pg.insert_text((180, 260), "CrCl = (140 - age) x weight / (72 x SCr)", fontsize=14, fontname="tiit")
        pg.draw_rect(fitz.Rect(120, 330, 470, 560), color=(0.1, 0.2, 0.5), fill=(0.8, 0.87, 0.97))
        pg.draw_circle((295, 445), 60, color=(0.5, 0.1, 0.1), fill=(0.97, 0.85, 0.85))
        pg.insert_textbox(fitz.Rect(60, 580, 535, 720), body, fontsize=11)
        pix = pg.get_pixmap(dpi=150)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        names = {r[0] for r in layout_regions(m, img)}
        self.assertIn("plain text", names)
        self.assertTrue(names & {"figure", "isolate_formula"}, names)


class LayoutSelftestCLI(unittest.TestCase):
    """fix45: `--layout-selftest` cua ban dong goi - 0 khi mo hinh chay that,
    1 khi khong nap duoc (CI bat ban dong goi hong, khong lang le)."""

    def _run(self, env_off):
        import json
        import tempfile

        from app import doclayout
        from app.layout_hybrid import selftest_main

        doclayout.reset_layout_model()
        self.addCleanup(doclayout.reset_layout_model)
        old = os.environ.get("SACHDICH_LAYOUT")
        if env_off:
            os.environ["SACHDICH_LAYOUT"] = "0"
        try:
            out = os.path.join(tempfile.mkdtemp(), "ls.json")
            rc = selftest_main([out])
            return rc, json.load(open(out, encoding="utf-8"))
        finally:
            if old is None:
                os.environ.pop("SACHDICH_LAYOUT", None)
            else:
                os.environ["SACHDICH_LAYOUT"] = old

    def test_selftest_ok_with_model(self):
        from app import doclayout

        if doclayout.layout_model_path() is None:
            self.skipTest("khong co mo hinh (chay scripts/fetch_layout_model.py)")
        rc, res = self._run(False)
        self.assertEqual(rc, 0, res)
        self.assertTrue(res["regions"], res)

    def test_selftest_fails_without_model(self):
        rc, res = self._run(True)
        self.assertEqual(rc, 1, res)
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=2).result
    n = r.testsRun
    bad = len(r.failures) + len(r.errors)
    print(f"\nPASSED {n - bad}/{n}" if not bad else f"\nFAILED {bad}/{n}")
    sys.exit(1 if bad else 0)
