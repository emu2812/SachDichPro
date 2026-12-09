"""1.6.8.2 §19 OFFSPEED (UNDERSTAND.md): bo dich offline KHONG dua CUNG CHUOI vao mo hinh 2 lan.

User 2026-12-08 07:45 (chi thu lai loi tam thoi; cung dau vao -> cung ket qua, khong thu lai vi chat luong
ben thu 3). Do that PC C5 2026-12-09 15:09-15:26 (hybrid, nho "Dịch offline ngay", Google bi chan):
G1_p2.png ~10 phut offline, moi doan 30-180 s: lan dich THO + lan dich CHE (cung chuoi khi khong co so
can che) + dich TUNG CAU lai (9 lan, 0 lan thanh cong) dua lai DUNG cac cau da dich.

Mo hinh GIA (dem tung chuoi dua vao mo hinh, khong mang, khong mo hinh that):
  S1 doan 3 cau, cau 3 khong dat: so chuoi vao mo hinh = 3 (cu: 10 = tho 3 + che 3 [CUNG lo] + tung cau 4 - cau 3 da
     khong dat cong tung cau o ca 2 lan dich doan -> khong dich tung cau lai)
  S2b chi tat nho lo (giu cham tung cau): 6 (cu 10)
  S2 ket qua (loi tu choi, .problems, .output tho cho FIXC5) GIONG HET khi tat bo nho (chay that moi lan)
  S3 doan DAT: van dich, ket qua dung, giong het khi tat bo nho
  S4 lo khac 1 ky tu -> van goi mo hinh that (ca lo)
  S5 beam khac (lan thu lai beam 1) khong dung ket qua beam 4; lan 2 cung chuoi beam 1 -> nho
  S6 mo hinh khac (engine khac / duong dan khac) -> goi that
  S7 unload_all() / forget_batch_cache() -> quen, goi that lai
  S8 gioi han BATCH_MEMO_MAX (LRU) giu dung kich thuoc
  S9 khoa la CA LO: cung lo -> nho; cung chuoi nhung lo khac (them cau / doi thu tu) -> goi that (do that VM: cung
     cau trong lo 16 va dich rieng cho ket qua khac nhau -> khong duoc nho tung chuoi)
  S10 doan dat co dich nguoc van dat nhu cu, giong het khi tat nho
  S10b doan qua cong nhung dich nguoc khong dat: lan che (CUNG lo) + dich nguoc (CUNG ban dich) khong chay lai: 6 (cu 12)
  S12 dich tung cau: cau da bi cham KHONG DAT o moi lan dich doan -> bo qua, 0 lan goi mo hinh
  S13 dich tung cau: khong co ket qua cham (khong khop cau) hoac cau tung DAT -> dich tung cau nhu cu
  S11 (tuy chon, mo hinh THAT neu co: SACHDICH_TEST_MODELS / ~/SachDichPro/offline_models) ket qua co nho
      == ket qua tat nho tren cac doan mau (khong doi chat luong)
Chay: python tests/test_v1682_offspeed.py -> "PASSED n/m". SD_SRC=<cay cu srcJ> -> FAIL (S1/S5/S9/...).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
REAL_MODELS = _isolate.use_real_models() if os.environ.get("SD_OFFSPEED_REAL", "1") == "1" else None
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config  # noqa: E402
from app import offline_mt as om  # noqa: E402
from app import offline_quality as oq  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


CALLS = []  # (engine, beam, chuoi)


class FakeTr:
    def __init__(self, engine):
        self.engine = engine


def fake_batch(tr, sp, sents, beam=om.BEAM_SIZE):
    out = []
    for s in sents:
        CALLS.append((tr.engine, beam, s))
        if tr.engine == "back":
            out.append(s.replace("Bản dịch ", ""))
        else:
            out.append("Bản dịch " + s)
    return out


ORIG = {}


def install_fake(roundtrip=False):
    for n in ("_load", "_split_long", "_translate_batch", "_plans", "_back_hops", "libraries_available",
              "find_vinai", "find_model", "find_m2m"):
        ORIG.setdefault(n, getattr(om, n))
    ORIG.setdefault("validate", oq.validate)
    ORIG.setdefault("repair", oq.repair)
    ORIG.setdefault("roundtrip_applies", oq.roundtrip_applies)
    ORIG.setdefault("roundtrip_problems", oq.roundtrip_problems)
    ORIG.setdefault("offline_disabled", config.offline_disabled)
    om._load = lambda a, b, engine="argos": (FakeTr("back" if (a, b) == ("vi", "en") else engine), object())
    om._split_long = lambda sp, s: [s]
    om._translate_batch = fake_batch
    om._plans = lambda s, d: [(("en", "vi", "vinai"),)]
    om._back_hops = (lambda src, dst, fwd=None: (("vi", "en", "argos"),)) if roundtrip else (lambda *a, **k: None)
    om.libraries_available = lambda: True
    om.find_vinai = lambda a, b: "/fake/vinai"
    om.find_model = lambda a, b: f"/fake/argos_{a}_{b}"
    om.find_m2m = lambda: None
    oq.validate = lambda s, o, a, b, terms=None: (["còn chữ chưa dịch: BAD"] if "BAD" in (o or "") else [])
    oq.repair = lambda o, s, a, b: o
    oq.roundtrip_applies = lambda src: roundtrip
    oq.roundtrip_problems = lambda s, back, src: ([] if back and back.strip() == s.strip() else ["dịch ngược lệch"])
    config.offline_disabled = lambda *a, **k: False
    om.forget_refusals()
    if hasattr(om, "forget_batch_cache"):
        om.forget_batch_cache()


def restore():
    for n, v in ORIG.items():
        if n in ("validate", "repair", "roundtrip_applies", "roundtrip_problems"):
            setattr(oq, n, v)
        elif n == "offline_disabled":
            config.offline_disabled = v
        else:
            setattr(om, n, v)
    om.forget_refusals()
    if hasattr(om, "forget_batch_cache"):
        om.forget_batch_cache()


def run(text):
    """(trang_thai, ket_qua/None, problems, output_tho)"""
    try:
        return ("ok", om.translate(text, "en", "vi", terms=None, allow_download=False), [], None)
    except om.OfflineQualityError as e:
        return ("qa", None, list(e.problems or []), e.output)


def run_nomemo(text):
    """Nhu run() nhung TAT bo nho ket qua mo hinh (= hanh vi cu: chay mo hinh moi lan)."""
    keep = getattr(om, "_batch_memo", None)
    if keep is not None:
        om._batch_memo = lambda ident, tr, sp, texts, beam=om.BEAM_SIZE: om._translate_batch(tr, sp, texts, beam)
    om.forget_refusals()
    try:
        return run(text)
    finally:
        if keep is not None:
            om._batch_memo = keep
        om.forget_refusals()


P_BAD = "The cell binds the antigen. The complex activates the pathway. The BAD effector acts here."
P_OK = "The cell binds the antigen. The complex activates the pathway."


def main():
    install_fake()
    try:
        # S1
        CALLS.clear()
        r1 = run(P_BAD)
        n1 = len(CALLS)
        check("S1 doan 3 cau (cau 3 khong dat): 3 chuoi vao mo hinh (cu 10)", r1[0] == "qa" and n1 == 3,
              f"status={r1[0]} calls={n1} {CALLS}")
        # S2
        CALLS.clear()
        r0 = run_nomemo(P_BAD)
        n0 = len(CALLS)
        check("S2 loi tu choi + .problems + .output tho giong het khi tat nho", r1 == r0, f"{r1} vs {r0}")
        check("S2b chi tat nho lo: 6 chuoi (cu 10)", n0 == 6, f"calls={n0}")
        check("S2c ly do vang giu nhu cu: co '(dịch từng câu) câu 3: còn chữ chưa dịch: BAD'",
              "(dịch từng câu) câu 3: còn chữ chưa dịch: BAD" in r1[2], f"{r1[2]}")
        # S3
        om.forget_refusals()
        om.forget_batch_cache() if hasattr(om, "forget_batch_cache") else None
        CALLS.clear()
        r3 = run(P_OK)
        r3b = run_nomemo(P_OK)
        check("S3 doan dat: dung ban dich, giong het khi tat nho",
              r3[0] == "ok" and r3[1] == "Bản dịch The cell binds the antigen. Bản dịch The complex activates the pathway."
              and r3 == r3b, f"{r3} / {r3b}")
        # S4
        if hasattr(om, "forget_batch_cache"):
            om.forget_batch_cache()
        om.forget_refusals()
        run(P_OK)
        CALLS.clear()
        run(P_OK.replace("pathway", "pathways"))
        check("S4 lo khac 1 ky tu -> goi that",
              [c[2] for c in CALLS] == ["The cell binds the antigen.", "The complex activates the pathways."], f"{CALLS}")
        # S5 / S6 / S7 / S9 truc tiep _batch_memo
        bm = getattr(om, "_batch_memo", None)
        if bm is None:
            check("S5 _batch_memo co trong cay", False, "cay cu: khong co bo nho ket qua mo hinh")
        else:
            om.forget_batch_cache()
            tr, sp = FakeTr("vinai"), object()
            ident = om._model_ident("en", "vi", "vinai")
            CALLS.clear()
            bm(ident, tr, sp, ["Alpha one."], 4)
            bm(ident, tr, sp, ["Alpha one."], 1)
            bm(ident, tr, sp, ["Alpha one."], 1)
            check("S5 beam 1 khong dung ket qua beam 4; lan 2 beam 1 -> nho",
                  [(c[1], c[2]) for c in CALLS] == [(4, "Alpha one."), (1, "Alpha one.")], f"{CALLS}")
            CALLS.clear()
            bm(om._model_ident("en", "vi", "argos"), FakeTr("argos"), sp, ["Alpha one."], 4)
            old_fv = om.find_vinai
            om.find_vinai = lambda a, b: "/fake/vinai_NEW"
            bm(om._model_ident("en", "vi", "vinai"), tr, sp, ["Alpha one."], 4)
            om.find_vinai = old_fv
            check("S6 engine khac / thu muc mo hinh khac -> goi that", len(CALLS) == 2, f"{CALLS}")
            CALLS.clear()
            om.unload_all()
            bm(ident, tr, sp, ["Alpha one."], 4)
            om.forget_batch_cache()
            bm(ident, tr, sp, ["Alpha one."], 4)
            check("S7 unload_all / forget_batch_cache -> goi that lai", len(CALLS) == 2, f"{CALLS}")
            keep_max = om.BATCH_MEMO_MAX
            om.BATCH_MEMO_MAX = 5
            om.forget_batch_cache()
            for i in range(12):
                bm(ident, tr, sp, [f"Sentence {i}."], 4)
            size = len(om._BATCH_MEMO)
            om.BATCH_MEMO_MAX = keep_max
            check("S8 LRU giu <= BATCH_MEMO_MAX", size == 5, f"size={size}")
            om.forget_batch_cache()
            CALLS.clear()
            g1 = bm(ident, tr, sp, ["Beta.", "Gamma."], 4)
            g2 = bm(ident, tr, sp, ["Beta.", "Gamma."], 4)
            n_same = len(CALLS)
            bm(ident, tr, sp, ["Beta."], 4)
            bm(ident, tr, sp, ["Gamma.", "Beta."], 4)
            check("S9 cung lo -> nho; cung chuoi o lo khac -> goi that",
                  n_same == 2 and len(CALLS) == 5 and g1 == g2 == ["Bản dịch Beta.", "Bản dịch Gamma."],
                  f"{n_same} {CALLS} {g1} {g2}")
    finally:
        restore()
    # S10 dich nguoc
    install_fake(roundtrip=True)
    try:
        CALLS.clear()
        r = run(P_OK)
        nb = sum(1 for c in CALLS if c[0] == "back")
        r_old = run_nomemo(P_OK)
        check("S10 doan dat co dich nguoc: van dat, giong het khi tat nho", r[0] == "ok" and r == r_old and nb == 2,
              f"{r} {r_old} back={nb}")
        keep_rp = oq.roundtrip_problems
        oq.roundtrip_problems = lambda s_, back, src: ["dịch ngược lệch (gia)"]
        om.forget_refusals()
        if hasattr(om, "forget_batch_cache"):
            om.forget_batch_cache()
        CALLS.clear()
        r2 = run(P_OK)
        n2 = len(CALLS)
        r2_old = run_nomemo(P_OK)
        oq.roundtrip_problems = keep_rp
        check("S10b qua cong, dich nguoc khong dat: 6 chuoi vao mo hinh (cu 12), ket qua giong het",
              r2[0] == "qa" and n2 == 6 and r2 == r2_old, f"{r2[0]} n={n2} {CALLS} same={r2 == r2_old}")
    finally:
        restore()
    # S12 / S13 truc tiep _salvage_by_sentence
    install_fake()
    try:
        e = om.OfflineQualityError("x", problems=["p"], output="o")
        e.sent_verdicts = {"The BAD effector acts here.": (False, ["còn chữ chưa dịch: BAD"])}
        CALLS.clear()
        r = om._salvage_by_sentence(P_BAD, "en", "vi", None, False, e)
        check("S12 cau da khong dat o moi lan dich doan -> bo dich tung cau, 0 lan goi mo hinh",
              r is None and len(CALLS) == 0 and any("câu 3" in x for x in e.problems), f"{r} {CALLS} {e.problems}")
        e2 = om.OfflineQualityError("x", problems=["p"], output="o")
        e2.sent_verdicts = {}
        CALLS.clear()
        r2 = om._salvage_by_sentence(P_BAD, "en", "vi", None, False, e2)
        n_a = len(CALLS)
        e3 = om.OfflineQualityError("x", problems=["p"], output="o")
        e3.sent_verdicts = {"The BAD effector acts here.": (True, [])}
        om.forget_batch_cache() if hasattr(om, "forget_batch_cache") else None
        CALLS.clear()
        om._salvage_by_sentence(P_BAD, "en", "vi", None, False, e3)
        check("S13 khong co cham / cau tung dat -> dich tung cau nhu cu (goi mo hinh)", r2 is None and n_a >= 3
              and len(CALLS) >= 3, f"{n_a} {len(CALLS)}")
    finally:
        restore()
    # S11 mo hinh that (tuy chon)
    if REAL_MODELS and om.find_model("en", "vi"):
        samples = [
            "The patient received 250 mg every 12 hours. Serum levels were measured after 3 days.",
            "Antibodies bind antigen through the variable region. The constant region mediates effector functions.",
            "IgM is pentameric and activates complement efficiently.",
        ]
        from app.medical import MEDICAL_GLOSSARY

        terms = {k.lower(): v for k, v in MEDICAL_GLOSSARY.items()}
        config_keep = config.offline_disabled
        config.offline_disabled = lambda *a, **k: False
        try:
            same = True
            diff = []
            for s in samples:
                def once():
                    try:
                        return ("ok", om.translate(s, "en", "vi", terms=terms, allow_download=False), None)
                    except om.OfflineQualityError as e:
                        return ("qa", list(e.problems or []), e.output)
                om.forget_refusals()
                if hasattr(om, "forget_batch_cache"):
                    om.forget_batch_cache()
                a = once()
                om.forget_refusals()
                keep = getattr(om, "_batch_memo", None)
                if keep is not None:
                    om._batch_memo = lambda ident, tr, sp, texts, beam=om.BEAM_SIZE: om._translate_batch(tr, sp, texts,
                                                                                                         beam)
                try:
                    b = once()
                finally:
                    if keep is not None:
                        om._batch_memo = keep
                if a != b:
                    same = False
                    diff.append((s, a, b))
            check("S11 mo hinh that: co nho == tat nho (khong doi chat luong)", same, f"{diff}")
        finally:
            config.offline_disabled = config_keep
            om.forget_refusals()
    else:
        print("[SKIP] S11 khong co mo hinh that (chi bo mo hinh gia)")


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
