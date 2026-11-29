"""fix45 final S1: loi DICH o trang scan (do that wintest cau hinh B, raw
~/workspace/v166-gate/fix45/p3d/wtt/out_B + final/S1/probe):
  1. Bia cover_300 "NORTHGATE Medical" giu tieng Anh: translator ha IN HOA ->
     "Northgate", cong bao "còn chữ chưa dịch: Northgate" -> E-TR-04. Nay ten
     rieng (tu dien Tesseract eng chi co dang Viet Hoa) duoc GIU NGUYEN qua tu
     dien; tu thuong IN HOA (HEART FAILURE) van phai dich / van bi cong bat.
  2. VinAI "cung lượng tim in L/min": "in" trung am tiet Viet nen lot cong.
  3. VinAI "where CO is" -> "nơi CO là" (sai nghia dinh nghia ky hieu).
  4. M2M100 zh->vi in sai thuat ngu (tế bào bột, protein đường, ...) ma cong
     cu cho qua -> nay bang thuat ngu CJK->vi + lap + chu Latin la.
Chay: python tests/test_final_s1.py  (in PASSED n/n). Khong can mo hinh.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import unittest  # noqa: E402
from unittest.mock import patch  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import offline_mt as om  # noqa: E402
from app import offline_quality as oq  # noqa: E402
from app import translator as T  # noqa: E402

CO_SRC = (
    "Mortality remains high despite modern therapy. ICD-10 code I50.9 covers unspecified heart "
    "failure in adults. Formula: CO = HR x SV, where CO is cardiac output in L/min."
)
# Ban VinAI THAT (p3d/probe/rb_right_after2.log, rut gon cung 3 cau)
CO_BAD = (
    "Tỉ lệ tử vong vẫn cao bất chấp liệu pháp hiện đại. ICD-10 mã I50.9 bao gồm suy tim không xác "
    "định ở người lớn. Công thức: CO = HR x SV, nơi CO là cung lượng tim in L/min."
)
# Ban VinAI THAT khi dich RIENG cau (final/S1/probe/en_before.log)
CO_GOOD = (
    "Tỉ lệ tử vong vẫn cao bất chấp liệu pháp hiện đại. ICD-10 mã I50.9 bao gồm suy tim không xác "
    "định ở người lớn. Công thức: CO = HR x SV, trong đó CO là cung lượng tim tính bằng L/phút."
)

# 6 dong syn_cjk_zh: (goc, ban M2M100 THAT - final/S1/probe/zh_before.log, ban dung)
ZH = [
    ("第三章免疫球蛋白", "Chương III: Protein miễn dịch", "Chương 3. Immunoglobulin"),
    (
        "抗体是浆细胞在抗原刺激下产生的糖蛋白。每个免疫球蛋白分子由两条相同的重链和两条相同的",
        "Kháng thể là protein đường được tạo ra bởi các tế bào bột khi kích thích kháng nguyên. Mỗi phân "
        "tử tế bào cầu miễn dịch được tạo thành từ hai chuỗi nặng giống nhau và hai chuỗi nặng giống nhau.",
        "Kháng thể là glycoprotein do tương bào sản xuất dưới tác động kích thích của kháng nguyên. Mỗi "
        "phân tử immunoglobulin gồm hai chuỗi nặng giống nhau và hai",
    ),
    (
        "轻链组成，并通过二硫键连接。可变区构成抗原结合部位，而重链恒定区决定分子的效应功能。",
        "Chuỗi nhẹ được tạo thành và kết nối thông qua dây đai lưu huỳnh. Các vùng biến đổi tạo thành các "
        "phần kết hợp kháng nguyên, trong khi các khu liên tục chuỗi nặng quyết định chức năng của các phân tử.",
        "chuỗi nhẹ giống nhau, nối với nhau bằng cầu disulfide. Vùng biến đổi tạo thành vị trí gắn kháng "
        "nguyên, còn vùng hằng định của chuỗi nặng quyết định chức năng hiệu ứng của phân tử.",
    ),
    ("图3.1 浆细胞分泌抗体的示意图", "Hình 3.1 Biểu tượng của các kháng thể phân tách tế bào bọ chét",
     "Hình 3.1 Sơ đồ tương bào tiết kháng thể"),
    (
        "血清免疫球蛋白水平应在每一位一年内发生两次以上肺炎的患者中检测，并且在开始替代治疗之",
        "Nồng độ serum immunoglobulin nên được kiểm tra ở mỗi bệnh nhân bị viêm phổi nhiều hơn hai lần "
        "trong một năm và khi bắt đầu điều trị thay thế.",
        "Nồng độ immunoglobulin huyết thanh cần được xét nghiệm ở mọi bệnh nhân bị viêm phổi hơn hai lần "
        "trong một năm, và trước khi bắt đầu điều trị thay thế",
    ),
    ("前应评估疫苗接种后的特异性抗体反应。", "Phản ứng kháng thể đặc biệt sau khi tiêm vắc-xin nên được đánh giá trước.",
     "cần đánh giá đáp ứng kháng thể đặc hiệu sau tiêm vắc-xin."),
]


class ProperNames(unittest.TestCase):
    def test_lexicon_names(self):
        for w in ("NORTHGATE", "Northgate", "ELSEVIER", "Lippincott", "HOLLIS"):
            self.assertTrue(oq.en_proper_name(w), w)

    def test_common_words_never_names(self):
        # Tu thuong (co dang viet thuong trong tu dien) KHONG BAO GIO la ten.
        for w in ("HEART", "FAILURE", "MEDICAL", "IMMUNOLOGY", "CLINICAL", "SEVENTH", "EDITION",
                  "ESSENTIALS", "JOURNAL", "Page", "Review"):
            self.assertFalse(oq.en_proper_name(w), w)

    def test_unknown_or_ocr_junk_not_name(self):
        # Vun OCR / tu khong co trong tu dien: KHONG duoc coi la ten (khong lo hong).
        for w in ("FAILUBE", "HEARI", "IMMUNOLOGV", "XQZT", "CVID", "Fe", "ABC"):
            self.assertFalse(oq.en_proper_name(w), w)

    def _terms_seen(self, text, src="en"):
        seen = {}

        def fake(t, s, d, terms=None, allow_download=True):
            seen["text"], seen["terms"] = t, dict(terms or {})
            return t

        with patch.object(om, "translate", fake):
            T._argos_translate(text, src, "vi")
        return seen

    def test_northgate_kept_as_name(self):
        seen = self._terms_seen("NORTHGATE Medical")
        self.assertEqual(seen["terms"].get("northgate"), "NORTHGATE", seen)
        # ten giu NGUYEN dang IN HOA khi vao mo hinh (khong ha thanh "Northgate")
        self.assertEqual(seen["text"], "NORTHGATE Medical")

    def test_allcaps_publisher_line_name_kept(self):
        seen = self._terms_seen("NORTHGATE MEDICAL")
        self.assertEqual(seen["terms"].get("northgate"), "NORTHGATE", seen)
        self.assertNotIn("medical", seen["terms"], seen)

    def test_heart_failure_not_protected(self):
        seen = self._terms_seen("HEART FAILURE")
        self.assertNotIn("heart", seen["terms"], seen)
        self.assertNotIn("failure", seen["terms"], seen)
        self.assertEqual(seen["text"], "Heart failure")

    def test_names_only_for_english_source(self):
        seen = self._terms_seen("NORTHGATE Médical", src="fr")
        self.assertNotIn("northgate", seen["terms"], seen)

    def test_gate_accepts_kept_name_translated_rest(self):
        terms = {"northgate": "NORTHGATE"}
        self.assertEqual(oq.validate("Northgate Medical", "NORTHGATE Y khoa", "en", "vi", terms=terms), [])

    def test_gate_still_catches_untranslated_word(self):
        # Ten duoc giu nhung "Medical" con nguyen -> van bi bat.
        terms = {"northgate": "NORTHGATE"}
        p = oq.validate("Northgate Medical", "NORTHGATE Medical", "en", "vi", terms=terms)
        self.assertTrue(any("Medical" in x for x in p), p)
        p2 = oq.validate("Heart failure", "Heart failure", "en", "vi")
        self.assertTrue(any("chưa dịch" in x for x in p2), p2)


class FunctionWordLeftover(unittest.TestCase):
    def test_in_l_min_caught(self):
        p = oq.validate(CO_SRC, CO_BAD, "en", "vi")
        self.assertTrue(any("chưa dịch" in x and "in" in x.split(":")[-1] for x in p), p)

    def test_good_passes(self):
        self.assertEqual(oq.validate(CO_SRC, CO_GOOD, "en", "vi"), [])

    def test_vietnamese_in_print_not_flagged(self):
        self.assertEqual(oq.copied_function_words("The label is printed in red.", "Nhãn được in màu đỏ."), [])

    def test_copied_bigram_with_unit(self):
        self.assertEqual(oq.copied_function_words("output in L/min", "cung lượng in L/min"), ["in"])
        self.assertEqual(oq.copied_function_words("dose of 5 mg", "liều of 5 mg"), ["of"])


class WhereDefinition(unittest.TestCase):
    def test_noi_symbol_caught(self):
        p = oq.validate(CO_SRC, CO_BAD.replace(" in L/min", " tính bằng L/phút"), "en", "vi")
        self.assertTrue(any("nơi CO" in x for x in p), p)

    def test_place_sense_ok(self):
        self.assertEqual(oq.where_definition_problems(
            "the ward where patients are treated", "khu nơi bệnh nhân được điều trị", "en", "vi"), [])


class CjkToVietnamese(unittest.TestCase):
    def test_real_m2m_errors_blocked(self):
        for src, bad, _good in ZH:
            self.assertTrue(oq.validate(src, bad, "zh-CN", "vi"), f"ban sai lot cong: {bad}")

    def test_correct_translations_pass(self):
        for src, _bad, good in ZH:
            self.assertEqual(oq.validate(src, good, "zh-CN", "vi"), [], good)

    def test_repeated_heavy_chain(self):
        p = oq.cjk_vi_problems(ZH[1][0], ZH[1][1], "zh", "vi")
        self.assertTrue(any("chuỗi nặng ×2" in x for x in p), p)

    def test_stray_english(self):
        p = oq.cjk_vi_problems(ZH[4][0], ZH[4][1], "zh", "vi")
        self.assertTrue(any("serum" in x for x in p), p)

    def test_not_applied_latin_source(self):
        self.assertEqual(oq.cjk_vi_problems("serum", "serum", "en", "vi"), [])

    def test_ja_ko_terms(self):
        self.assertTrue(oq.cjk_vi_problems("形質細胞が抗体を分泌する。", "Tế bào bột tiết kháng thể.", "ja", "vi"))
        self.assertEqual(oq.cjk_vi_problems("형질세포가 항체를 분비한다.", "Tương bào tiết kháng thể.", "ko", "vi"), [])


class Exponent(unittest.TestCase):
    # Do that M2M100 zh->vi (final/S1/probe/zh_heldout.jsonl #14): 10⁹ -> 109 qua cong.
    def test_superscript_lost_caught(self):
        p = oq.validate("血小板计数低于20×10⁹/L时出血风险增加。",
                        "Rủi ro chảy máu tăng khi số lượng tiểu cầu thấp hơn 20 x 109/L.", "zh-CN", "vi")
        self.assertTrue(any("số mũ" in x for x in p), p)
        p2 = oq.validate("Platelets below 20×10⁹/L increase bleeding risk.",
                         "Tiểu cầu dưới 20 × 109/L làm tăng nguy cơ chảy máu.", "en", "vi")
        self.assertTrue(any("số mũ" in x for x in p2), p2)

    def test_superscript_kept_ok(self):
        self.assertEqual(oq.validate("Platelets below 20×10⁹/L increase bleeding risk.",
                                     "Tiểu cầu dưới 20 × 10⁹/L làm tăng nguy cơ chảy máu.", "en", "vi"), [])

    def test_palpitations(self):
        self.assertTrue(oq.cjk_vi_problems("甲状腺功能亢进可引起心悸和体重下降。",
                                           "Tăng chức năng tuyến giáp có thể gây nhịp tim và giảm cân.", "zh", "vi"))
        self.assertEqual(oq.cjk_vi_problems("甲状腺功能亢进可引起心悸和体重下降。",
                                            "Cường giáp có thể gây đánh trống ngực và sụt cân.", "zh", "vi"), [])


class EveryInterval(unittest.TestCase):
    def test_n_unit_mot_lan_accepted(self):
        self.assertEqual(oq.every_interval_problems(
            "Check potassium every 3 months.", "Kiểm tra kali 3 tháng một lần.", "en", "vi"), [])

    def test_wrong_order_still_caught(self):
        self.assertTrue(oq.every_interval_problems(
            "Check potassium every 3 months.", "Kiểm tra kali mỗi tháng 3.", "en", "vi"))
        self.assertTrue(oq.every_interval_problems(
            "Check potassium every 3 months.", "Kiểm tra kali 13 tháng một lần.", "en", "vi"))


class OfflineRangeUnmask(unittest.TestCase):
    """Do that real_book_scan300: "every 2-4 weeks" che "2-4" -> "__SD3__" truoc
    mo hinh offline -> ca 3 engine ra "mỗi tuần __SD3__" (sai nghia)."""

    def _run(self, para, out_fn):
        import tempfile

        seen = {}

        def fake(t, s, d, terms=None, allow_download=True):
            seen["text"] = t
            return out_fn(t)

        st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
              "medical_glossary": True, "specialty": "medical", "libretranslate_url": "",
              "offline_only": True, "offline_fallback_policy": "offline"}
        tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
        with patch.object(om, "translate", fake):
            res = tr.translate_paragraph(para, "en", "vi", specialty="medical")
        return seen, res

    def test_int_range_reaches_offline_model_as_number(self):
        seen, res = self._run("Double the dose every 2-4 weeks.",
                              lambda t: "Tăng gấp đôi liều mỗi 2-4 tuần.")
        self.assertIn("2-4", seen["text"], seen)
        self.assertNotIn("__SD", seen["text"], seen)
        self.assertEqual(res, "Tăng gấp đôi liều mỗi 2-4 tuần.")

    def test_changed_range_still_rejected(self):
        # mo hinh doi so (2-4 -> 2-3): van bi chan (khong in sai so).
        with self.assertRaises(Exception):
            self._run("Double the dose every 2-4 weeks.", lambda t: "Tăng gấp đôi liều mỗi 2-3 tuần.")

    def test_dosage_still_masked(self):
        # chi KHOANG SO NGUYEN duoc mo; lieu + don vi van che nhu cu.
        seen, _ = self._run("Give 500 mg every 2-4 weeks.", lambda t: t.replace("Give", "Cho").replace(
            "every 2-4 weeks", "mỗi 2-4 tuần"))
        self.assertNotIn("500 mg", seen["text"], seen)


class OfflineEngineRecorded(unittest.TestCase):
    """R2 realpc2 (a): bao cao ghi "argos" cho CA lop offline trong khi may chi
    co VinAI -> ghi ENGINE THAT tung khoi + nhan doc duoc kem engine."""

    def _checked(self, plan):
        with patch.object(om, "_translate_impl", lambda t, *a, **k: "Tim bơm máu."), \
                patch.object(oq, "validate", lambda *a, **k: []), \
                patch.object(oq, "roundtrip_applies", lambda *a, **k: False):
            om.reset_last_engine()
            om._translate_checked("The heart pumps blood.", "en", "vi", None, False, plans=[plan])
        return om.last_engine()

    def test_engine_names(self):
        self.assertEqual(self._checked((("en", "vi", "vinai"),)), "vinai")
        self.assertEqual(self._checked((("en", "vi", "m2m"),)), "m2m100")
        self.assertEqual(self._checked((("fr", "en", "argos"), ("en", "vi", "vinai"))), "opus-argos+vinai")

    def _tr(self):
        import tempfile

        st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
              "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
              "offline_only": True, "offline_fallback_policy": "offline"}
        return T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def test_stats_count_real_engine_per_block(self):
        def fake(t, s, d, terms=None, allow_download=True):
            om._note_tried("vinai")
            om._LAST.engine = "vinai"
            return "Tim bơm máu."

        tr = self._tr()
        with patch.object(om, "translate", fake):
            tr.translate_paragraph("The heart pumps blood.", "en", "vi")
            tr.translate_paragraph("The lungs exchange gas.", "en", "vi")
        self.assertEqual(tr.stats["offline_engines"], {"vinai": 2}, tr.stats)
        self.assertEqual(tr.last_offline_engine, "vinai")

    def test_failure_label_readable_and_names_engines(self):
        def fake(t, s, d, terms=None, allow_download=True):
            om._note_tried("vinai")
            om._note_tried("m2m100")
            raise om.OfflineQualityError("Bản dịch offline không đạt kiểm tra chất lượng (x)", problems=["x"])

        tr = self._tr()
        with patch.object(om, "translate", fake):
            with self.assertRaises(T.AllProvidersBlocked) as cm:
                tr.translate_paragraph("The heart pumps blood.", "en", "vi")
        msg = str(cm.exception)
        self.assertIn("Dịch offline (đã thử VinAI, M2M100) [E-TR-04]", msg)
        self.assertNotIn("argos", msg)
        self.assertTrue(tr.stats["errors"] and all(not e.startswith("argos") for e in tr.stats["errors"]),
                        tr.stats["errors"])
        self.assertEqual(tr.stats["offline_engines"], {})

    def test_label_helper_only_touches_argos_prefix(self):
        self.assertEqual(T._label_offline_msg("argos: lỗi", "Dịch offline (VinAI)"), "Dịch offline (VinAI): lỗi")
        self.assertEqual(T._label_offline_msg("google [E-NET-01]: x", "L"), "google [E-NET-01]: x")
        self.assertEqual(T._label_offline_msg("argosx: x", "L"), "argosx: x")

    def test_ci_judge_expect_engine(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
        import ci_e2e_real as CIE

        base = {"ok": True, "browser_disabled": True, "mode_offline_guard": True,
                "report": {"coverage_pct": 100, "untranslated_paragraphs": 0}}
        d = dict(base, stats={"offline": 3, "offline_engines": {"vinai": 3}})
        self.assertEqual(CIE.judge(d, "offline", None, "vinai"), [])
        d2 = dict(base, stats={"offline": 3, "offline_engines": {"opus-argos": 3}})
        self.assertTrue(CIE.judge(d2, "offline", None, "vinai"))
        d3 = dict(base, stats={"offline": 3})  # exe cu: khong ghi engine
        self.assertTrue(CIE.judge(d3, "offline", None, "vinai"))


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=2).result
    n = r.testsRun
    bad = len(r.failures) + len(r.errors)
    print(f"\nPASSED {n - bad}/{n}" if not bad else f"\nFAILED {bad}/{n}")
    sys.exit(1 if bad else 0)
