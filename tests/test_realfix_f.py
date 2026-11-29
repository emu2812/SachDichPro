"""Test hoi quy realfix F (2026-11-25).

  A  VocabDB (app/vocab.py): truoc day ket noi SQLite KHONG bao gio dong ->
     Windows khoa vocab.db (WinError 32). Nay close()/context manager/mo lai
     khi dung tiep. Kiem bang _isolate.open_handles (handle THAT cua tien trinh).
  B  Cong ky hieu y khoa cho ban dich ONLINE (Google): lech < > ≤ ≥ ± × µ ° %
     -> dich lai rieng doan 1 lan -> chen lai ky hieu khi chac chan -> con lai
     gan co "cần kiểm tra". Google GIA (khong mang); Google THAT chua do duoc
     tu VM (429) - can do tren Windows/IP that.
  C  So sanh cong (kieu C/gate_compare.py) tren bo output Google GIA:
     dem duong tinh gia / am tinh gia.

Chay: python tests/test_realfix_f.py   (khong mang, khong trinh duyet that)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402  cach ly du lieu/mang + UTF-8 + _no_browser

_isolate.utf8_stdio()
sys.path.insert(0, os.path.dirname(HERE))

import sqlite3  # noqa: E402

from app import translator as T  # noqa: E402
from app import vocab as V  # noqa: E402
from app.offline_quality import symbol_problems  # noqa: E402
from app.quality import check_numbers  # noqa: E402

PASSED, FAILED = [], []


def check(name, cond, extra=""):
    (PASSED if cond else FAILED).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


# ====================================================================== A. VocabDB
print("== A. VocabDB close / context manager / mo lai (realpc D2) ==")
with _isolate.tempdir("vocab") as d:
    p = os.path.join(d, "vocab.db")
    v = V.VocabDB(p)
    check("A1 mo DB -> co handle toi vocab.db (bo do handle hoat dong)", bool(_isolate.open_handles(p)))
    check("A2 add + list_all", v.add("heart", "tim") and v.list_all()[0]["word"] == "heart")
    v.close()
    check("A3 close() -> 0 handle toi vocab.db", _isolate.open_handles(p) == [], str(_isolate.open_handles(p)))
    check("A4 closed = True sau close()", v.closed is True)
    v.close()
    check("A5 close() 2 lan khong loi", v.closed is True)
    _moved = os.path.join(d, "moved.db")
    os.replace(p, _moved)
    os.replace(_moved, p)
    check("A6 sau close() doi ten/di chuyen file duoc (Windows: khong WinError 32)", os.path.exists(p))
    rows = v.list_all()
    check("A7 dung lai sau close() -> tu mo lai, KHONG mat tu vung", [r["word"] for r in rows] == ["heart"], str(rows))
    check("A8 mo lai -> closed False", v.closed is False)
    check("A9 add/delete/mark_reviewed sau mo lai", v.add("lung", "phổi") is True)
    v.mark_reviewed("lung", "en", "vi")
    v.delete("heart", "en", "vi")
    check("A10 du lieu dung sau mo lai", [(r["word"], r["reviews"]) for r in v.list_all()] == [("lung", 1)])
    v.close()
    with V.VocabDB(p) as v2:
        check("A11 context manager tra ve chinh doi tuong", isinstance(v2, V.VocabDB) and v2.list_all()[0]["word"] == "lung")
    check("A12 thoat with -> 0 handle", _isolate.open_handles(p) == [] and v2.closed)
    v3 = V.VocabDB(p)
    v3.add("kidney", "thận")
    del v3
    import gc

    gc.collect()
    check("A13 doi tuong bi thu gom (__del__) -> 0 handle", _isolate.open_handles(p) == [])
    with sqlite3.connect(p) as _c:
        _n = _c.execute("SELECT COUNT(*) FROM vocab").fetchone()[0]
    _c.close()
    check("A14 du lieu da commit truoc khi dong (3 thao tac -> 2 tu)", _n == 2, str(_n))
    # DB hong van duoc cach ly nhu cu (R3-B) + dong duoc
    bad = os.path.join(d, "bad.db")
    with open(bad, "wb") as f:
        f.write(b"khong phai sqlite " * 100)
    vb = V.VocabDB(bad)
    check("A15 DB hong -> cach ly .corrupt-* + DB moi (hanh vi cu giu nguyen)",
          bool(vb.corrupt_backup) and os.path.exists(vb.corrupt_backup) and not vb.in_memory)
    vb.close()
    check("A16 DB moi sau cach ly dong duoc -> 0 handle", _isolate.open_handles(d) == [], str(_isolate.open_handles(d)))
    # DB trong bo nho (thu muc khong ton tai): close() KHONG lam mat tu vung phien
    vm = V.VocabDB(os.path.join(d, "khong", "co", "v.db"))
    vm.add("liver", "gan")
    vm.close()
    check("A17 DB trong bo nho: close() giu tu vung cua phien", vm.in_memory and [r["word"] for r in vm.list_all()] == ["liver"])
    # Dot bien: lop CU (khong dong) -> bo do PHAI bat duoc handle con mo
    p_old = os.path.join(d, "old.db")
    _leaky = sqlite3.connect(p_old, check_same_thread=False)
    _leaky.execute("CREATE TABLE t (a)")
    _leaky.commit()
    check("A18 dot bien (ket noi khong dong nhu ban cu) -> open_handles BAT duoc", bool(_isolate.open_handles(p_old)))
    _leaky.close()
    # close_dbs_under cua _isolate nay goi duoc VocabDB.close()
    v4 = V.VocabDB(os.path.join(d, "v4.db"))
    _closed_n = _isolate.close_dbs_under(d)
    check("A19 _isolate.close_dbs_under dong duoc VocabDB", _closed_n >= 1 and v4.closed, str(_closed_n))

# ====================================================================== B. cong ky hieu online
print("== B. Cong ky hieu y khoa cho output Google (Google GIA) ==")
LOG = []
_orig_log = T.log_event


def _cap_log(level, code, msg, extra=None, *a, **kw):
    LOG.append((level, code, msg))
    return _orig_log(level, code, msg, extra, *a, **kw)


T.log_event = _cap_log
GCALLS = []
FAKE = {}


def _fake_google(text, src, dst):
    GCALLS.append(text)
    seq = FAKE.get(text.strip())
    if seq is None:
        raise T.RateLimitedError("429 (gia - khong co trong bo gia)")
    if isinstance(seq, list):
        item = seq.pop(0) if len(seq) > 1 else seq[0]
    else:
        item = seq
    if isinstance(item, Exception):
        raise item
    return item


_orig_gt = T._google_translate
T._google_translate = _fake_google
_DIR = _isolate.ROOT


def mk_tr():
    import tempfile

    d = tempfile.mkdtemp(prefix="rff-", dir=_DIR)
    s = {
        "translate_provider": "google",
        "translate_fallback": True,
        "translate_free_only": True,
        "translate_delay": 0,
        "google_browser": "app_window",
        "medical_glossary": False,
        "offline_fallback_policy": "offline",
    }
    return T.Translator(s, tm=T.TranslationMemory(os.path.join(d, "tm.db")))


def run(src_text, outs, specialty="general", key=None):
    FAKE.clear()
    FAKE[key or src_text] = list(outs)
    GCALLS.clear()
    LOG.clear()
    tr = mk_tr()
    try:
        out = tr.translate_paragraph(src_text, "en", "vi", None, specialty)
        err = None
    except Exception as e:  # noqa: BLE001
        out, err = None, e
    return tr, out, err


S1 = "Target HbA1c < 7.0% in most adults with diabetes."
G1_OK = "Mục tiêu HbA1c < 7.0% ở hầu hết người lớn mắc đái tháo đường."
G1_LOST = "Mục tiêu HbA1c 7.0% ở hầu hết người lớn mắc đái tháo đường."
G1_WORDS = "Mục tiêu HbA1c dưới 7.0% ở hầu hết người lớn mắc đái tháo đường."

tr, out, err = run(S1, [G1_LOST, G1_OK])
check("B1 mat '<' -> dich lai RIENG doan 1 lan -> ban dung", out == G1_OK and len(GCALLS) == 2, f"{out!r} calls={len(GCALLS)} err={err}")
check("B2 ...thong ke symbol_retry_fixed=1, khong gan co", tr.stats.get("symbol_retry_fixed") == 1 and not tr.last_needs_review)
check("B3 ...log WARNING E-NUM-01 (khong im lang)", any(c == "E-NUM-01" and lv == "WARNING" for lv, c, _m in LOG))
check("B4 ...lan dich lai la 1 doan duy nhat (khong gop trang)", GCALLS[-1].strip() == S1, repr(GCALLS[-1:]))

tr, out, err = run(S1, [G1_LOST, G1_LOST])
check("B5 mat '<' ca 2 lan -> GIU ban Google + chen lai '<' dung cho",
      out == "Mục tiêu HbA1c < 7.0% ở hầu hết người lớn mắc đái tháo đường.", f"{out!r} {err}")
check("B6 ...symbol_restored=1, review_count 0, log WARNING", tr.stats.get("symbol_restored") == 1
      and T.review_count(tr) == 0 and any("chèn lại" in m for _l, _c, m in LOG))

S2 = "Mean age was 54 ± 12 years."
tr, out, err = run(S2, ["Tuổi trung bình là 54 12 tuổi."] * 2)
check("B7 mat '±' ca 2 lan -> chen lai '54 ± 12'", out == "Tuổi trung bình là 54 ± 12 tuổi.", f"{out!r} {err}")

tr, out, err = run(S1, [G1_WORDS, G1_WORDS])
check("B8 '<' thanh chu 'dưới' -> KHONG tu chen (tranh 'dưới < 7') -> giu ban Google, khong bo doan",
      out == G1_WORDS and err is None, f"{out!r} {err}")
check("B9 ...gan co 'cần kiểm tra': last_needs_review + review_count 1 + review_flags",
      tr.last_needs_review and T.review_count(tr) == 1 and tr.review_flags[-1]["mark"] == T.REVIEW_MARK)
check("B10 ...log WARNING co chu 'cần kiểm tra'", any(T.REVIEW_MARK in m and lv == "WARNING" for lv, _c, m in LOG))
_calls_before = len(GCALLS)
FAKE[S1] = [G1_OK]
out2 = tr.translate_paragraph(S1, "en", "vi", None, "general")
check("B11 doan gan co KHONG luu TM -> lan sau dich lai (khong tra cache mat co)",
      out2 == G1_OK and len(GCALLS) == _calls_before + 1 and not tr.last_needs_review, f"{out2!r}")

S3 = "Response was seen in 25% of patients."
tr, out, err = run(S3, ["Đáp ứng thấy ở 25% bệnh nhân."])
check("B12 hop le: '%' con -> 1 request, khong dich lai, khong co", len(GCALLS) == 1 and not tr.last_needs_review
      and not tr.stats.get("symbol_mismatch"), f"{out!r} calls={len(GCALLS)}")
tr, out, err = run(S3, ["Đáp ứng thấy ở 25 phần trăm bệnh nhân."])
check("B13 hop le: '%' -> 'phần trăm' -> chap nhan, 1 request", len(GCALLS) == 1 and not tr.stats.get("symbol_mismatch"))
S4 = "The 99th percentile was 140 ms."
tr, out, err = run(S4, ["Phân vị thứ 99 là 140 ms."])
check("B14 hop le: 'percentile' khong phai '%' -> khong dich lai", len(GCALLS) == 1 and not tr.stats.get("symbol_mismatch"))

tr, out, err = run(S1, [G1_LOST, T.RateLimitedError("429 gia")])
check("B15 lan dich lai bi 429 -> van chen lai ky hieu, khong raise", err is None and out and "< 7.0%" in out, f"{out!r} {err}")

S5 = "Keep HbA1c < 7% and LDL < 70 mg/dL."
tr, out, err = run(S5, ["Giữ HbA1c 7% và LDL 70 mg/dL."] * 2)
check("B16 mat 2 dau '<' -> khong doan (mo ho) -> gan co, giu ban Google", out == "Giữ HbA1c 7% và LDL 70 mg/dL."
      and tr.last_needs_review, f"{out!r}")
tr, out, err = run(S5, ["Giữ HbA1c < 7% và LDL 70 mg/dL."] * 2)
check("B17 mat 1 trong 2 dau '<' (neo duy nhat) -> chen dung cho thieu", out == "Giữ HbA1c < 7% và LDL < 70 mg/dL.", f"{out!r}")

S6 = "Give 5 mg if potassium > 5.5 mmol/L."
tr, out, err = run(S6, ["Cho 5 mg nếu kali < 5.5 mmol/L."] * 2)
check("B18 dau bi DAO '>' -> '<' -> khong tu sua -> gan co", tr.last_needs_review and out == "Cho 5 mg nếu kali < 5.5 mmol/L.", f"{out!r}")

S7 = "Fever above 38.5 °C needs review."
tr, out, err = run(S7, ["Sốt trên 38.5 C cần xem xét."] * 2)
check("B19 mat '°' -> chen '38.5 °C'", out == "Sốt trên 38.5 °C cần xem xét.", f"{out!r}")

# Ban cache ONLINE cu (truoc cong) mat ky hieu -> khong tra lai
tr = mk_tr()
tr.tm.put(S1, G1_LOST, "en", "vi", "general", None, False, "google")
FAKE.clear()
FAKE[S1] = [G1_OK]
GCALLS.clear()
out = tr.translate_paragraph(S1, "en", "vi", None, "general")
check("B20 cache online cu mat '<' -> bo qua cache, dich lai", out == G1_OK and len(GCALLS) == 1
      and tr.stats.get("symbol_cache_skip") == 1, f"{out!r}")

# Ban lay truoc ca trang (prefetch) mat ky hieu -> lan dich lai la request MOI
tr = mk_tr()
FAKE.clear()
FAKE[S1] = [G1_OK]
GCALLS.clear()
for ch in T._split_google_chunks(S1):
    tr._google_prefetch[(ch, "en", "vi")] = G1_LOST
out = tr.translate_paragraph(S1, "en", "vi", None, "general")
check("B21 ban prefetch mat '<' -> dich lai bang request rieng (1 request that)", out == G1_OK and len(GCALLS) == 1, f"{out!r} {len(GCALLS)}")

# Y khoa (specialty=medical, co bao ve lieu/thuat ngu): cong van chay
S8 = "Patients with CrCl < 30 mL/min need dose adjustment."
FAKE.clear()
# 2026-11-25: specialty=medical che "30 mL/min" thanh slot __SD0__ TRUOC khi goi
# Google -> Google gia phai tra loi theo cau DA CHE (truoc day khong khop -> 429
# -> rot ve ban offline "CrCCL" sai ky hieu, nay cong offline chan dung).
S8_MASKED = "Patients with CrCl < __SD0__ need dose adjustment."
tr, out, err = run(S8, ["Bệnh nhân có CrCl __SD0__ cần điều chỉnh liều."] * 6, specialty="medical", key=S8_MASKED)
check("B22 chuyen nganh y khoa: khong raise, khong bo doan, ky hieu '<' co mat hoac doan bi gan co",
      err is None and out and ("<" in out or tr.last_needs_review), f"{out!r} {err}")
# S4 m-11 (2026-11-25): moi ban dich vi deu "mL/min" -> "mL/phút" (fix_vi_minute_unit,
# ap cho ca chu duoc khoi phuc tu slot). "30 mL/phút" là dạng ĐÚNG theo quy tac do;
# "30 mL/min" vẫn chấp nhận (nếu quy tắc đơn vị đổi sau này). Không phải slot bị đổi
# liều: số 30 và "mL" nguyên vẹn, chỉ "min" -> "phút" theo quy tắc đã kiểm ở test_final_s4 G7.
check("B22b y khoa: slot lieu duoc tra lai nguyen van, CrCl giu dung",
      bool(out) and ("30 mL/phút" in out or "30 mL/min" in out)
      and "CrCl" in out and "__SD" not in out, f"{out!r}")

# Ban OFFLINE khong di qua cong online (da co cong offline rieng)
tr = mk_tr()
tr.last_provider = "argos"
o, fl = tr._online_symbol_gate(S1, S1, {}, "__SD", G1_LOST, "en", "vi")
check("B23 last_provider=argos -> cong online khong chay (offline_quality lo)", o == G1_LOST and fl is False)

T._google_translate = _orig_gt

# ====================================================================== C. so sanh cong (kieu C/gate_compare.py)
print("== C. gate_compare tren bo output Google GIA ==")
# nhan: lost = ky hieu that su mat/sai; legit = ban dich dung (giu ky hieu
# hoac dang tuong duong); words = < > ≤ ≥ ± viet bang chu (co y KHONG chap nhan
# im lang: phai bi gan co hoac sua).
FAKESET = [
    ("Target HbA1c < 7.0% in most adults.", "Mục tiêu HbA1c < 7.0% ở hầu hết người lớn.", "legit"),
    ("Target HbA1c < 7.0% in most adults.", "Mục tiêu HbA1c 7.0% ở hầu hết người lớn.", "lost"),
    ("Mean age 54 ± 12 years.", "Tuổi trung bình 54 ± 12 tuổi.", "legit"),
    ("Mean age 54 ± 12 years.", "Tuổi trung bình 54 12 tuổi.", "lost"),
    ("Mean age 54 ± 12 years.", "Tuổi trung bình 54 +/- 12 tuổi.", "legit"),
    ("Start if systolic pressure is ≥ 140 mmHg.", "Bắt đầu nếu huyết áp tâm thu ≥ 140 mmHg.", "legit"),
    ("Start if systolic pressure is ≥ 140 mmHg.", "Bắt đầu nếu huyết áp tâm thu 140 mmHg.", "lost"),
    ("Start if systolic pressure is ≥ 140 mmHg.", "Bắt đầu nếu huyết áp tâm thu >= 140 mmHg.", "legit"),
    ("Start if systolic pressure is ≥ 140 mmHg.", "Bắt đầu nếu huyết áp tâm thu từ 140 mmHg trở lên.", "words"),
    ("Children < 2 years should not receive this drug.", "Trẻ em < 2 tuổi không nên dùng thuốc này.", "legit"),
    ("Children < 2 years should not receive this drug.", "Trẻ em 2 tuổi không nên dùng thuốc này.", "lost"),
    ("Children < 2 years should not receive this drug.", "Trẻ em dưới 2 tuổi không nên dùng thuốc này.", "words"),
    ("Response in 25% of patients.", "Đáp ứng ở 25% bệnh nhân.", "legit"),
    ("Response in 25% of patients.", "Đáp ứng ở 25 phần trăm bệnh nhân.", "legit"),
    ("Response in 25% of patients.", "Đáp ứng ở 25 bệnh nhân.", "lost"),
    ("The 99th percentile was 140 ms.", "Phân vị thứ 99 là 140 ms.", "legit"),
    ("Fever above 38.5 °C.", "Sốt trên 38.5 °C.", "legit"),
    ("Fever above 38.5 °C.", "Sốt trên 38.5 độ C.", "legit"),
    ("Fever above 38.5 °C.", "Sốt trên 38.5 C.", "lost"),
    ("Give 250 µg daily.", "Cho 250 mcg mỗi ngày.", "legit"),
    ("Give 250 µg daily.", "Cho 250 μg mỗi ngày.", "legit"),
    ("Give 250 µg daily.", "Cho 250 g mỗi ngày.", "lost"),
    ("A 3 × 4 cm lesion.", "Tổn thương 3 × 4 cm.", "legit"),
    ("A 3 × 4 cm lesion.", "Tổn thương 3 x 4 cm.", "legit"),
    ("A 3 × 4 cm lesion.", "Tổn thương 3 4 cm.", "lost"),
    ("Give 5 mg if potassium > 5.5 mmol/L.", "Cho 5 mg nếu kali > 5.5 mmol/L.", "legit"),
    ("Give 5 mg if potassium > 5.5 mmol/L.", "Cho 5 mg nếu kali < 5.5 mmol/L.", "lost"),
    ("Keep HbA1c < 7% and LDL < 70 mg/dL.", "Giữ HbA1c < 7% và LDL < 70 mg/dL.", "legit"),
    ("Keep HbA1c < 7% and LDL < 70 mg/dL.", "Giữ HbA1c 7% và LDL 70 mg/dL.", "lost"),
    ("Keep HbA1c < 7% and LDL < 70 mg/dL.", "Giữ HbA1c < 7% và LDL 70 mg/dL.", "lost"),
    ("Use a -> b mapping for 10 cases.", "Dùng ánh xạ a -> b cho 10 ca.", "legit"),
    ("Dose is 10 mg/kg.", "Liều 10 mg/kg.", "legit"),
]
T._google_translate = _fake_google
st = {"legit": [0, 0, 0], "lost": [0, 0, 0, 0, 0, 0], "words": [0, 0, 0, 0]}
fp = fn = old_silent = 0
lines = []
for s, g, lab in FAKESET:
    gate = bool(symbol_problems(s, g))
    old_pass = not check_numbers(s, g)
    tr, out, err = run(s, [g, g])  # Google gia TAT DINH: lan dich lai ra y het
    flagged = bool(getattr(tr, "last_needs_review", False))
    fixed = out is not None and out != g and not symbol_problems(s, out)
    silent = out is not None and bool(symbol_problems(s, out)) and not flagged
    if lab == "legit":
        st["legit"][0] += 1
        st["legit"][1] += gate
        bad = gate or flagged or out != g
        st["legit"][2] += bad
        fp += bad
    else:
        k = st[lab]
        k[0] += 1
        k[1] += gate
        k[2] += fixed
        k[3] += flagged
        if lab == "lost":
            k[4] += silent
            k[5] += old_pass
            fn += silent or not gate
            old_silent += old_pass
        else:
            fn += silent
    lines.append(f"{lab:5} gate={int(gate)} old_pass={int(old_pass)} fixed={int(fixed)} flag={int(flagged)} "
                 f"silent={int(silent)} err={type(err).__name__ if err else ''} | {s} => {g} -> {out}")
T._google_translate = _orig_gt
T.log_event = _orig_log
for ln in lines:
    print("   ", ln)
print(f"    legit n={st['legit'][0]} cong_bao={st['legit'][1]} bi_dong_cham={st['legit'][2]}")
print(f"    lost  n={st['lost'][0]} cong_bao={st['lost'][1]} tu_sua={st['lost'][2]} gan_co={st['lost'][3]} "
      f"lot_im_lang={st['lost'][4]} | cong_cu(check_numbers)_cho_qua={st['lost'][5]}")
print(f"    words n={st['words'][0]} cong_bao={st['words'][1]} tu_sua={st['words'][2]} gan_co={st['words'][3]}")
print(f"    DUONG_TINH_GIA={fp} AM_TINH_GIA={fn} (cong cu cho qua {old_silent} ca mat ky hieu)")
check("C1 bo gia: 0 duong tinh gia (ban dung khong bi gan co / sua / dich lai)", fp == 0, str(fp))
check("C2 bo gia: 0 am tinh gia (moi ca mat ky hieu deu bi sua dung hoac gan co)", fn == 0, str(fn))
check("C3 bo gia: cong cu (chi check_numbers) cho lot >= 1 ca mat ky hieu (cong moi co tac dung)", old_silent >= 1, str(old_silent))
check("C4 ca 'viet bang chu' deu bi gan co (khong tu chen)", st["words"][3] == st["words"][0], str(st["words"]))

# Dot bien: tat cong online (nhu ban truoc realfix F) -> bo do PHAI thay lot im lang
_orig_gate = T.Translator._online_symbol_gate
T.Translator._online_symbol_gate = lambda self, para, sl, slots, so, out, s, d: (out, False)
T._google_translate = _fake_google
_mut_silent = 0
for s, g, lab in FAKESET:
    if lab == "lost":
        tr, out, err = run(s, [g, g])
        _mut_silent += bool(out is not None and symbol_problems(s, out) and not tr.last_needs_review)
T._google_translate = _orig_gt
T.Translator._online_symbol_gate = _orig_gate
print(f"    dot bien (tat cong): lot im lang {_mut_silent}/{st['lost'][0]}")
check("C5 dot bien tat cong online -> bo do bat duoc lot im lang (= so ca mat)", _mut_silent == st["lost"][0], str(_mut_silent))

print()
print(f"PASSED {len(PASSED)}/{len(PASSED) + len(FAILED)}")
if FAILED:
    print("FAILED:", FAILED)
    sys.exit(1)
