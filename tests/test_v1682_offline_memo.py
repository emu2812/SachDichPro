"""1.6.8.2 §10 (UNDERSTAND.md): bo dich offline KHONG bi hoi lai cung mot doan da tu choi trong phien.

User 2026-12-08 07:45 "khi bạn hiểu giới hạn của OCR và dịch thì sẽ tự tối ưu tốt nhất được" (cung dau vao -> cung ket qua,
khong thu lai vi chat luong ben thu 3); 07:07 "Bản này cũng làm đúng thế luôn".
Do PC gui7 UPG pha 1 (09:34-10:00): 34 lan E-TR-04 cho ~16 doan (dich trang + xuat bo cuc + luot tu dich tiep hoi lai).

Mo hinh offline GIA dem so lan chay (_translate_checked thay bang ham dem), khong mang, khong mo hinh that.
  M1 cung doan hoi 2 lan (khac khoang trang) -> mo hinh chay 1 lan; loi lan 2 giong het (thong bao, problems, da thu)
  M2 doan KHAC cung bi tu choi -> van goi mo hinh that
  M3 cung doan, thuat ngu KHAC -> goi that
  M4 OfflineUnavailableError (thieu bo) KHONG nho -> lan 2 goi that
  M5 bo mo hinh da cai doi (tai bo moi) -> goi that
  M6 doan DAT khong bi anh huong (moi lan van dich, ket qua dung)
  M7 qua translator._argos_translate (duong app that dung) -> cung doan 2 lan, mo hinh 1 lan
  M8 (§10b) chu thuong cua khoi bi tu choi (goc = khoi) -> bien the o giu cho __SDF0__ cua CHINH khoi do: 0 lan goi mo hinh,
     cung loi tu choi
  M9 goc CHUA bi tu choi -> bien the goi that; M10 bien the cua khoi KHAC -> goi that
  M11 noi day that: translator.translate_paragraph dat origin_scope; pdf_translate goi bien the trong variant_scope
  M12 (§10c) ca 2 nua cap cat qua cot da bi tu choi -> ca cau ghep 0 lan goi; M13 chi 1 nua -> goi that; M14 nua rong -> goi that
  M15 noi day: pdf_translate._xcol_pair_trans goi ca cau trong pair_scope
Chay: python tests/test_v1682_offline_memo.py -> "PASSED n/m". SD_SRC=<cay cu/hong> -> FAIL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from unittest.mock import patch  # noqa: E402

from app import offline_mt as om  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


CALLS = []
SIG = {"pairs": ["en_vi"]}


def fake_checked(text, src, dst, terms, allow_download, *a, **k):
    CALLS.append(text)
    om._note_tried("VinAI")
    if "MISSING" in text:
        raise om.OfflineUnavailableError("thieu bo")
    if "BAD" in text:
        raise om.OfflineQualityError(
            "Bản dịch offline không đạt kiểm tra chất lượng (còn chữ chưa dịch: BAD) - không dùng bản này",
            problems=["còn chữ chưa dịch: BAD"], output="xx BAD")
    om._LAST.engine = "vinai"
    return "VI:" + text


def n_calls(text):
    return sum(1 for c in CALLS if " ".join(c.split()) == " ".join(text.split()))


def tr(text, terms=None):
    try:
        return ("ok", om.translate(text, "en", "vi", terms=terms, allow_download=False), None)
    except om.OfflineQualityError as e:
        return ("refused", str(e), (list(e.problems), om.tried_engines()))
    except om.OfflineUnavailableError as e:
        return ("unavail", str(e), None)


def main():
    from app import config

    with patch.object(om, "_translate_checked", fake_checked), \
            patch.object(config, "offline_disabled", lambda *a, **k: False), \
            patch.object(om, "installed_pairs", lambda: list(SIG["pairs"])), \
            patch.object(om, "find_vinai", lambda a, b: None), \
            patch.object(om, "find_m2m", lambda: None):
        if hasattr(om, "forget_refusals"):
            om.forget_refusals()
        t1 = "Apoptosis BAD is mediated by caspases."
        r1 = tr(t1)
        r2 = tr("  Apoptosis   BAD is mediated\nby caspases. ")
        check("M1 cung doan hoi 2 lan -> mo hinh chay 1 lan", n_calls(t1) == 1, (n_calls(t1), CALLS))
        check("M1 lan 2 van la tu choi giong het (thong bao + problems + da thu)",
              r1[0] == r2[0] == "refused" and r1[1] == r2[1] and r1[2] == r2[2], (r1, r2))
        t2 = "Fas BAD ligand binds CD95."
        tr(t2)
        tr(t2)
        check("M2 doan KHAC bi tu choi -> goi mo hinh that (1 lan moi doan)", n_calls(t2) == 1, (n_calls(t2), CALLS))
        t3 = "PD-1 BAD inhibits T cells."
        tr(t3, terms={"pd-1": "PD-1"})
        tr(t3, terms={"pd-1": "PD-1", "t cell": "tế bào T"})
        check("M3 cung doan, thuat ngu KHAC -> goi that", n_calls(t3) == 2, (n_calls(t3),))
        t4 = "MISSING pack sentence."
        a, b = tr(t4), tr(t4)
        check("M4 thieu bo (OfflineUnavailable) KHONG nho -> lan 2 goi that",
              n_calls(t4) == 2 and a[0] == b[0] == "unavail", (n_calls(t4), a, b))
        tr(t1)
        before = n_calls(t1)
        SIG["pairs"] = ["en_vi", "vi_en"]
        tr(t1)
        check("M5 bo mo hinh doi (tai bo moi) -> goi that", n_calls(t1) == before + 1, (before, n_calls(t1)))
        t6 = "The thymus is a primary lymphoid organ."
        o1, o2 = tr(t6), tr(t6)
        check("M6 doan DAT van dich binh thuong moi lan",
              o1 == o2 == ("ok", "VI:" + t6, None) and n_calls(t6) == 2, (o1, o2, n_calls(t6)))
        # M7 duong app that: translator._argos_translate
        from app import translator as T

        with patch.object(T, "offline_disabled", lambda *a, **k: False):
            t7 = "Caspase BAD activation follows cytochrome release."
            res = []
            for _ in range(2):
                try:
                    T._argos_translate(t7, "en", "vi")
                    res.append("ok")
                except om.OfflineQualityError:
                    res.append("refused")
            k7 = sum(1 for c in CALLS if "cytochrome" in c)
            check("M7 translator._argos_translate: cung doan 2 lan -> mo hinh 1 lan, ca 2 lan tu choi",
                  k7 == 1 and res == ["refused", "refused"], (k7, res))
        # M8-M10 (§10b) bien the cong thuc noi dong
        if not (hasattr(om, "origin_scope") and hasattr(om, "variant_scope")):
            check("M8 co origin_scope/variant_scope", False, "thieu API")
        else:
            plain = "Apaf-1 BAD binds Bcl-2 and caspase-9."
            var = "__SDF0__ BAD binds __SDF1__ and caspase-9."
            with om.origin_scope(plain):
                rp = tr(plain)
            k0 = len(CALLS)
            with om.variant_scope("Apaf-1  BAD binds\nBcl-2 and caspase-9."):
                with om.origin_scope(var):
                    rv = tr(var)
            check("M8 goc bi tu choi -> bien the 0 lan goi mo hinh, cung loi tu choi",
                  len(CALLS) == k0 and rv[0] == rp[0] == "refused" and rv[1] == rp[1], (len(CALLS) - k0, rp, rv))
            plain9 = "Fas BAD receptor engages FADD in cell 9."
            var9 = "Fas BAD receptor engages __SDF0__ in cell 9."
            k0 = len(CALLS)
            with om.variant_scope(plain9):
                with om.origin_scope(var9):
                    tr(var9)
            check("M9 goc CHUA bi tu choi -> bien the goi that", len(CALLS) == k0 + 1, (len(CALLS) - k0,))
            k0 = len(CALLS)
            with om.variant_scope("Granzyme BAD enters through perforin pores."):
                var10 = "Granzyme BAD enters through __SDF0__ pores."
                with om.origin_scope(var10):
                    tr(var10)
            # khoi KHAC (goc chua bi tu choi) du goc Apaf-1 da bi tu choi -> van goi that
            check("M10 bien the cua khoi KHAC -> goi that", len(CALLS) == k0 + 1, (len(CALLS) - k0,))
        # M12-M14 (§10c) cap cat qua cot FIX-F10: ca cau ghep A + B
        if not hasattr(om, "pair_scope"):
            check("M12 co pair_scope (cap cat qua cot)", False, "thieu API")
        else:
            ha, hb = "Cytotoxic T cells BAD release perforin and", "granzymes BAD into the target cell."
            for h in (ha, hb):
                with om.origin_scope(h):
                    tr(h)
            joined = ha + " " + hb
            k0 = len(CALLS)
            with om.pair_scope([ha, hb]):
                with om.origin_scope(joined):
                    rj = tr(joined)
            check("M12 CA HAI nua da bi tu choi -> ca cau ghep 0 lan goi mo hinh, la tu choi",
                  len(CALLS) == k0 and rj[0] == "refused" and "còn chữ chưa dịch: BAD" in (rj[2] or [[]])[0], (len(CALLS) - k0, rj))
            ha2, hb2 = "NK cells BAD recognise missing", "self MHC class I molecules."
            with om.origin_scope(ha2):
                tr(ha2)  # chi nua A bi tu choi; nua B chua gui
            k0 = len(CALLS)
            j2 = ha2 + " " + hb2
            with om.pair_scope([ha2, hb2]):
                with om.origin_scope(j2):
                    tr(j2)
            check("M13 chi 1 nua bi tu choi -> ca cau goi that", len(CALLS) == k0 + 1, (len(CALLS) - k0,))
            k0 = len(CALLS)
            j3 = ha + " " + "   "
            with om.pair_scope([ha, "   "]):
                with om.origin_scope(j3 + " x BAD"):
                    tr(j3 + " x BAD")
            check("M14 nua rong -> khong dung bo nho cap, goi that", len(CALLS) == k0 + 1, (len(CALLS) - k0,))
        src_root = os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        tsrc = open(os.path.join(src_root, "app", "translator.py"), encoding="utf-8").read()
        psrc = open(os.path.join(src_root, "app", "pdf_translate.py"), encoding="utf-8").read()
        i_tp = tsrc.find("def translate_paragraph(")
        seg = tsrc[i_tp:i_tp + 2500]
        i_f9 = psrc.find("FIX-F9d: dich khoi cong thuc noi dong loi")
        pseg = psrc[max(0, i_f9 - 1500):i_f9]
        check("M11 noi day: translate_paragraph dung origin_scope + bien the F9d trong variant_scope",
              "origin_scope(para)" in seg and 'variant_scope(b["text"])' in pseg, "")
        i_xp = psrc.find("def _xcol_pair_trans(")
        xseg = psrc[i_xp:i_xp + 3000]
        check("M15 noi day: _xcol_pair_trans goi ca cau trong pair_scope([A, B])",
              i_xp > 0 and 'pair_scope([A["text"], B["text"]])' in xseg, "")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
