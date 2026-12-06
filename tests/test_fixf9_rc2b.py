"""FIX-F9 (ROOTCAUSE-2b, 2026-12-02 02:10): 7 items them vao batch (xem REPORT.md §9).

1) _ocr_word_doubt: tu vote DOI CHU phai vang o muc tu BAT KE tu doc ra co that trong
   tu dien (de, he, Hen... thoat vang: 0-2% dien tich vang trong file v4 - duong ro ri
   vang chinh). Can ca "crosscheck" tu ocr_engine vao block words.
2) strip_noise_words: khong bao gio xoa tu trong tu dien / >= 3 ky tu ("Hen" o "Hen
   atopi:" G2 p10; MC1/MC2/do o G5 p4) - giu lai, to vang.
3) _reread_segment: 85.000 -> 65.000 (G2 p5) - chi flag, khong bao gio thay so.
4) So bi 1 lop NANG conf len >= 90 phai van duoc Q90 theo ban doc DAU (doc lai dong y
   voi so: giu conf ban dau, khong nang; so moi do doc lai dua vao: luon vang).
5) Khoi digital <= 4 tu, dich giong het goc, co tu that (vd "Titre") -> giu glyph goc
   NHUNG to vang + canh bao (truoc: im lang; "DD"/"UV"/"9 Cyt c" van khong vang).
6) Ky nhat/LightOn: (a) khong bao gio GO vang cua Tesseract vi VLM "dong y" (G2 p4:
   "(VII)" sai bi ghep voi "(VII)" dung -> mat vang); (b) token budget tieng Viet
   0.35 -> 0.8 (1,2 token/ky tu, G2 p1/p4 finish=length sau ~9 phut); (c) RAM guard
   (3.3 GB) ve Chuan phai NOI RO qua warnings cua trang (truoc: chi _say, im lang
   khi khong co GUI callback).
7) Lop doi chu vop trong `except: pass` (_join_stacked_labels, _xcol_join_fragments,
   split_list_page_blocks) phai log + canh bao, khong im lang.
Chay: OMP_THREAD_LIMIT=1 python tests/test_fixf9_rc2b.py (exit 0 = pass).
FIXF9_TREE=<cay srcF8> -> phai FAIL o cac muc moi (1,2,3,4,5,6a,6b,6c,7).
Chung cuoi: PC replay G2 (p8 he/dien, p10 de, p9 Hen/DTIB, p4/p5 bang VI.1/VI.2).
"""
import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXF9_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import ocr_engine as OE  # noqa: E402
from app import ocr_vlm as VLM  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

REL = os.environ.get("FIXEYE_REL") or "/home/hatch/workspace/v166-gate/fix45/final/RELEASE"
PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:600]}")


def _w(text, conf, x0=100, x1=200):
    return {"text": text, "conf": conf, "bbox": (x0, 10, x1, 30)}


# ------------------------------------------------------------------ (1) vote -> vang
check("R1 vote doi 'de' thanh 'de' (tu co that) -> _ocr_word_doubt True",
      P._ocr_word_doubt({"text": "đề", "conf": 40.0,
                         "crosscheck": ("đề", "để", "để")}, "đề", 40.0) is True)
check("R2 giu ban doc chinh nhung cac view bat dong -> van vang",
      P._ocr_word_doubt({"text": "để", "conf": 40.0,
                         "crosscheck": ("đề", "để", "để")}, "để", 40.0) is True)
check("R3 cac view dong y (crosscheck 1 gia tri) + tu co that -> khong vang",
      P._ocr_word_doubt({"text": "để", "conf": 85.0,
                         "crosscheck": ("để", "để")}, "để", 85.0) is False)
check("R4 khong crosscheck, tu co that, conf 40 -> khong vang (tu tot giu nguyen)",
      P._ocr_word_doubt({"text": "để", "conf": 40.0}, "để", 40.0) is False)
# R5: chuoi that vote_words -> _ocr_word_doubt (dang G2 p10 de -> de).
_out, _n = OE.vote_words([_w("để", 92.4)],
                         [[_w("đề", 95.0)], [_w("đề", 90.0)]])
check("R5 vote doi 'de' 92.4 thanh 'de' (co view 95) roi _ocr_word_doubt True",
      _out[0]["text"] == "đề" and P._ocr_word_doubt(_out[0], "đề", _out[0]["conf"]) is True,
      _out[0])
# R6: crosscheck di theo tu qua ocr_tesseract (mock _tess_words: ban chinh "de",
# view xam "de" - cung bbox -> kiem cheo doi chu, tuple phai vao block words).
_orig_tess = OE._tess_words
_IMG = Image.new("RGB", (400, 60), "white")
_GRAY = Image.new("L", (400, 60), "white")


def _fake_tess(img, lang, psm, best_dir=None):
    base = {"bbox": (100, 10, 140, 30), "key": (1, 1, 1)}
    if img is _GRAY:
        return [dict(base, text="để", conf=88.0)]
    return [dict(base, text="đề", conf=90.0)]


try:
    OE._tess_words = _fake_tess
    _blocks = OE.ocr_tesseract(_IMG, "eng", psm=3, crosscheck=True, gray=_GRAY)
finally:
    OE._tess_words = _orig_tess
_bw = (_blocks[0].get("words") if _blocks else [])
check("R6 ocr_tesseract: tu kiem cheo doi chu mang 'crosscheck' vao block words",
      bool(_bw) and "crosscheck" in _bw[0], _bw)
check("R6b tu do _ocr_word_doubt True (vang o muc tu)",
      bool(_bw) and P._ocr_word_doubt(_bw[0], _bw[0]["text"], _bw[0]["conf"]) is True,
      _bw)

# ------------------------------------------------------------------ (2) strip_noise_words
# S1: "Hen" yeu (conf 20) cach xa tu manh "atopi:" -> cu: bi cat; moi: giu + vang.
_w1 = [("Hen", 20.0, 0, False, 30), ("atopi:", 85.0, 200, False, 260)]
kept, dropped = OE.strip_noise_words(_w1, 20)
check("S1 'Hen' yeu o dau dong khong bi xoa (giu + vang)",
      any(t[0] == "Hen" and t[1] <= 40.0 and t[3] is True for t in kept)
      and any(t[0] == "atopi:" for t in kept), kept)
# S2: ca dong khong co tu manh nhung co tu that -> giu tu that (vang), bo rac.
_w2 = [("Hen", 20.0, 0, False, 30), ("do", 25.0, 40, False, 70)]
kept, dropped = OE.strip_noise_words(_w2, 20)
check("S2 dong toan tu yeu nhung co tu that ('Hen','do') -> giu ca 2 (vang)",
      [t[0] for t in kept] == ["Hen", "do"] and all(t[1] <= 40.0 and t[3] is True for t in kept),
      kept)
# S3: dong toan rac ngan (khong tu that, khong trong VI_WORDS) -> van bo ca dong nhu cu.
# ("ae" LA trong VI_WORDS - tu that - nen khong dung lam rac; "qz"/"zz" khong co.)
_w3 = [("x", 10.0, 0, False, 10), ("qz", 15.0, 20, False, 40), ("zz", 12.0, 50, False, 70)]
kept, dropped = OE.strip_noise_words(_w3, 20)
check("S3 dong toan rac ngan ('x','qz','zz') -> van bo ca dong", kept == [] and dropped == 3,
      (kept, dropped))
# S4: ky hieu 1 ky tu cuoi dong van bi cat.
_w4 = [("BROWN", 90.0, 0, False, 60), ("—", 10.0, 70, False, 80)]
kept, dropped = OE.strip_noise_words(_w4, 20)
check("S4 ky hieu 1 ky tu cuoi dong ('—') van bi cat",
      [t[0] for t in kept] == ["BROWN"], kept)
# S5: "MC1" (>= 3 ky tu) o dau dong, cach xa tu manh -> giu + vang.
_w5 = [("MC1", 30.0, 0, False, 40), ("text", 90.0, 500, False, 560)]
kept, dropped = OE.strip_noise_words(_w5, 20)
check("S5 'MC1' yeu o dau dong khong bi xoa (giu + vang)",
      any(t[0] == "MC1" and t[1] <= 40.0 and t[3] is True for t in kept), kept)

# ------------------------------------------------------------------ (3)+(4) _reread_segment
_orig_tess2 = OE._tess_words
_REREAD = {"words": []}


def _fake_reread(img, lang, psm, best_dir=None):
    return list(_REREAD["words"])


def _reread_case(old, new):
    _REREAD["words"] = new
    OE._tess_words = _fake_reread
    try:
        img = Image.new("RGB", (400, 100), "white")
        return OE._reread_segment(img, None, list(old), (90, 10, 210, 40), "vie", None)
    finally:
        OE._tess_words = _orig_tess2


# R7: 85.000 (67.6) -> doc lai 65.000 (95): GIU 85.000 + vang (item 3, G2 p5).
out = _reread_case([("85.000", 67.6, 100, False, 200)],
                   [{"text": "65.000", "conf": 95.0, "bbox": (12, 10, 112, 30)}])
check("R7 doc lai '85.000'->'65.000': giu '85.000' + vang (conf<=40)",
      any(t[0] == "85.000" and t[1] <= 40.0 for t in out) and not any(t[0] == "65.000" for t in out),
      out)
# R8: 80 -> 860: giu 80 + vang.
out = _reread_case([("80", 88.0, 100, False, 150)],
                   [{"text": "860", "conf": 90.0, "bbox": (12, 10, 62, 30)}])
check("R8 doc lai '80'->'860': giu '80' + vang",
      any(t[0] == "80" and t[1] <= 40.0 for t in out) and not any(t[0] == "860" for t in out),
      out)
# R9 (item 4): doc lai DONG Y "85.000" (95) voi ban dau (67.6) -> KHONG nang conf len 95.
out = _reread_case([("85.000", 67.6, 100, False, 200)],
                   [{"text": "85.000", "conf": 95.0, "bbox": (12, 10, 112, 30)}])
check("R9 doc lai dong y so '85.000': conf giu 67.6 (khong nang len 95 de Q90 bat)",
      any(t[0] == "85.000" and abs(t[1] - 67.6) < 0.01 for t in out), out)
# R10 (item 4): so MOI do doc lai dua vao ("1" thay "l", "1" da co o cho khac trong doan
# nen khong bi cap boi luat "khong co trong old_t") -> van vang (conf<=40).
# (mock tra ca 2 tu de so ky tu alnum doc lai == ban dau, vuot gate _an.)
out = _reread_case([("l", 30.0, 100, False, 120), ("1", 50.0, 200, False, 220)],
                   [{"text": "1", "conf": 95.0, "bbox": (12, 10, 32, 30)},
                    {"text": "1", "conf": 50.0, "bbox": (112, 10, 132, 30)}])
check("R10 so moi '1' do doc lai dua vao (khong co so goc) -> vang (conf<=40)",
      any(t[0] == "1" and t[1] <= 40.0 for t in out), out)

# ------------------------------------------------------------------ (5) same_kept co tu that -> vang
# (tren cay cu ham khong ton tai -> FAIL sach, khong crash.)
_same_has_word = getattr(P, "_same_block_has_word", lambda t, s: False)
check("SAME-1 'Titre' (en) la tu that", _same_has_word("Titre", "en") is True)
check("SAME-2 'DD' khong phai tu that", _same_has_word("DD", "en") is False)
check("SAME-3 'UV' khong phai tu that", _same_has_word("UV", "en") is False)
check("SAME-4 '9 Cyt c' (viet tat) khong phai tu that", _same_has_word("9 Cyt c", "en") is False)
check("SAME-5 'Hen' (vi) la tu that", _same_has_word("Hen", "vi") is True)
check("SAME-6 'Cell membrane' (en) la tu that", _same_has_word("Cell membrane", "en") is True)
check("SAME-7 'pH 7.4' khong co tu that", _same_has_word("pH 7.4", "en") is False)
check("SAME-8 'Polypeptide' (en) la tu that", _same_has_word("Polypeptide", "en") is True)

# ------------------------------------------------------------------ (6) LightOn
# 6a: VLM dong y "(VII)" -> truoc: go vang; moi: GIU vang (E3, G2 p4).
_res = {"text": "Antihemophilic (VII) 80",
        "blocks": [{"text": "Antihemophilic (VII) 80", "bbox": (0, 0, 400, 30), "conf": 80.0,
                    "engine": "tesseract",
                    "words": [{"text": "Antihemophilic", "conf": 95.0},
                              {"text": "(VII)", "conf": 50.0},
                              {"text": "80", "conf": 95.0}],
                    "crosscheck_diff": 0, "ink_gap": 0}],
        "low_conf_words": ["(VII)"], "low_sticky": []}
_new, _st = VLM.merge_into_result(_res, "Antihemophilic (VII) 80", "vi", 60, "S")
check("V1 VLM dong y '(VII)' (sai) -> van giu vang (khong go khoi low_conf_words)",
      "(VII)" in (_new.get("low_conf_words") or []), _new.get("low_conf_words"))
# 6b: token budget tieng Viet >= 1,2 token/ky tu; Latin khac giu cu; CJK giu cu.
_r = {"text": "x" * 1000}
check("V2 max_tokens_for(vi, 1000 chu) >= 1200 (1,2 token/ky tu)",
      VLM.max_tokens_for(_r, "vi", (800, 1000)) >= 1200, VLM.max_tokens_for(_r, "vi", (800, 1000)))
check("V3 max_tokens_for(en, 1000 chu) giu muc cu (~653)",
      VLM.max_tokens_for(_r, "en", (800, 1000)) < 900, VLM.max_tokens_for(_r, "en", (800, 1000)))
check("V4 max_tokens_for(zh, 1000 chu) giu muc cu CJK",
      VLM.max_tokens_for(_r, "zh", (800, 1000)) >= 1200, VLM.max_tokens_for(_r, "zh", (800, 1000)))
# 6c: RAM guard ve Chuan -> warnings cua trang NOI RO (fake RAM 1 GB + gia lap da cai LightOn).
_orig_installed = VLM.is_installed
_orig_free = VLM.free_ram_bytes
_d0, _n0 = VLM.MANAGER.disabled, set(VLM.MANAGER.notified)
try:
    VLM.is_installed = lambda k: {"lighton1b": True, "paddle": False}.get(k, False)
    VLM.free_ram_bytes = lambda: int(1.0 * (1024 ** 3))
    VLM.MANAGER.begin_job(notify=None)
    _img2 = Image.new("RGB", (200, 100), "white")
    _res2 = {"text": "Test text here", "blocks": [], "warnings": []}
    _out2 = VLM.MANAGER.second_read(_img2, _res2, "vi", {"ocr_read_mode": "best"})
    _warns = " ".join(str(w) for w in (_out2.get("warnings") or []))
    check("V5 RAM guard (1 GB, co LightOn): second_read ve Chuan + warnings NOI RO",
          ("RAM" in _warns or "Chuẩn" in _warns) and "Kỹ nhất" in _warns, _warns)
    check("V5b MANAGER.disabled ghi ly do RAM (low_ram_standard)",
          VLM.MANAGER.disabled == "low_ram_standard", VLM.MANAGER.disabled)
    # Trang sau trong cung job: van phai NOI RO (khong im lang).
    _out3 = VLM.MANAGER.second_read(_img2, {"text": "Test text here", "blocks": [], "warnings": []},
                                    "vi", {"ocr_read_mode": "best"})
    _warns3 = " ".join(str(w) for w in (_out3.get("warnings") or []))
    check("V5c trang sau (disabled) van co canh bao RAM",
          "RAM" in _warns3 or "Chuẩn" in _warns3, _warns3)
finally:
    VLM.is_installed = _orig_installed
    VLM.free_ram_bytes = _orig_free
    try:
        VLM.MANAGER.end_job()
    except Exception:  # noqa: BLE001
        pass
    VLM.MANAGER.disabled = _d0
    VLM.MANAGER.notified = _n0

# ------------------------------------------------------------------ (5)+(7) duong that translate_pdf_layout
REAL = json.load(open(os.path.join(REL, "FIXEYE3", "settings_base.json"), encoding="utf-8"))
_ORIG_GOOGLE = T._google_translate


def _fake_echo(text, src, dst):
    if "quick brown fox" in text:
        return "Con cáo nâu nhanh nhảy qua con chó lười."
    return text  # echo: "Candle" / "DD" tra lai nguyen chu (dich giong het goc)


T._google_translate = _fake_echo
try:
    GB.GOOGLE_PACE.GAP = 0.0
except Exception:  # noqa: BLE001
    pass


def _make_pdf():
    # "Candle": tu that tieng Anh, khong trong tu dien nhan y khoa cua app (khac "Titre"
    # duoc tu dien nhan dich san -> "Hiệu giá", khong qua nhanh same_kept). "DD": viet tat.
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_text((72, 100), "Candle", fontsize=12)
    pg.insert_text((72, 150), "DD", fontsize=12)
    pg.insert_text((72, 200), "The quick brown fox jumps over the lazy dog.", fontsize=12)
    p = os.path.join(tempfile.mkdtemp(), "synth.pdf")
    d.save(p)
    return p


def _make_tr():
    st = dict(config.DEFAULT_SETTINGS)
    st.update(REAL)
    st.update({"translate_provider": "google", "translate_delay": 0, "libretranslate_url": "",
               "tesseract_path": "", "output_dir": tempfile.mkdtemp(), "ocr_layout_model": False})
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._use_browser = lambda: False
    tr._online_possible = lambda: True
    tr._glitch_sleep = lambda s: None
    return tr, st


def _run(core_patch=None):
    src = _make_pdf()
    tr, st = _make_tr()
    opts = dict(st, src_lang="en", dst_lang="vi", specialty="medical", medical_glossary=True,
                overwrite=True, ocr_layout_model=False)
    dst = os.path.join(tempfile.mkdtemp(), "out.pdf")
    _patches = []
    if core_patch:
        for name, fn in core_patch.items():
            _patches.append((name, getattr(P, name)))
            setattr(P, name, fn)
    try:
        rep = P.translate_pdf_layout(src, dst, tr, opts, "tesseract")
    finally:
        for name, fn in _patches:
            setattr(P, name, fn)
    d = fitz.open(dst)
    pg = d[0]
    annots = list(pg.annots() or [])
    return rep, pg, annots


def _rect_covers(annots, word, pg):
    for w in pg.get_text("words"):
        if w[4] == word:
            x0, y0, x1, y1 = w[:4]
            for a in annots:
                r = a.rect
                if r.x0 <= x0 + 1 and r.y0 <= y0 + 1 and r.x1 >= x1 - 1 and r.y1 >= y1 - 1:
                    return True
    return False


try:
    rep, pg, annots = _run()
    _txt = pg.get_text("text")
    check("I5 'Candle' giu nguyen glyph goc trong file xuat",
          "Candle" in _txt, _txt[:200])
    check("I5b 'Candle' DUOC to vang (Highlight bao phu)",
          _rect_covers(annots, "Candle", pg), [(a.type, tuple(a.rect)) for a in annots])
    check("I5c canh bao 'chua dich' cho 'Candle' trong report",
          any("chưa dịch" in str(w) and "Candle" in str(w) for w in (rep.get("warnings") or [])),
          rep.get("warnings"))
    check("I5d 'DD' giu nguyen NHUNG KHONG vang (viet tat, dung nhu cu)",
          "DD" in _txt and not _rect_covers(annots, "DD", pg), _txt[:200])
    check("I5e cau thuong van dich binh thuong",
          "cáo nâu" in _txt, _txt[:300])

    # (7) _join_stacked_labels loi -> log + canh bao, van dich xong (khong im lang).
    def _boom_join(blocks, report):
        raise RuntimeError("boom-test-join")

    rep7, pg7, _a7 = _run({"_join_stacked_labels": _boom_join})
    check("I7 _join_stacked_labels loi -> canh bao trong report (khong im lang)",
          any("gộp nhãn xếp chồng lỗi" in str(w) for w in (rep7.get("warnings") or [])),
          rep7.get("warnings"))
    check("I7b dich van hoan tat du lop gop nhan loi",
          "cáo nâu" in pg7.get_text("text"), pg7.get_text("text")[:200])

    # (7) split_list_page_blocks loi -> canh bao + van xong (truoc: giet ca job).
    def _boom_split(page, blocks, preserved):
        raise RuntimeError("boom-test-split")

    try:
        rep7b, pg7b, _a7b = _run({"split_list_page_blocks": _boom_split})
        check("I7c split_list_page_blocks loi -> canh bao + van dich xong",
              any("tách mảnh mục lục" in str(w) for w in (rep7b.get("warnings") or []))
              and "cáo nâu" in pg7b.get_text("text"),
              rep7b.get("warnings"))
    except Exception as e:  # noqa: BLE001 - cay cu: loi giet ca job -> FAIL
        check("I7c split_list_page_blocks loi -> canh bao + van dich xong", False,
              f"job chet: {type(e).__name__}: {e}")
finally:
    T._google_translate = _ORIG_GOOGLE

print()
print(f"{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
sys.exit(1 if FAILS else 0)
