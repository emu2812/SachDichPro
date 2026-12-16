"""AUDIT 1.6.8.4 (loi that 14/12, Chapel 387 trang): pha ghi file dich lai
81% doan giong het vi khoa cache lech src ('en' pha dich vs 'auto' pha ghi).

Chung minh tren duong that (Translator that, Google gia dem lan goi):
- Pha dich: translate_text(src='auto') tung trang -> cache khoa da chot.
- Dong/mo app: Translator MOI cung DB cache.
- Pha ghi: translate_paragraph(src='auto') tung doan + prefetch_google,
  co hint trang (PDF chu) va khong hint (scan) -> 0 lan goi Google cho doan
  giong het, dau ra giong het pha dich.
- Ban dich cu khoa 'auto' -> tra du phong + chuyen khoa, 0 lan goi.
- Khoi ngan 'CLINICAL' tren trang tieng Viet: khong gui vi->vi (FIX-GREAL C2).
- Bo nho ngu canh + doan gan co ben qua Translator moi (tat/mo app), co vang
  dat lai dung.
Ban cu (1.6.8.3) phai FAIL: pha ghi goi Google ~1-2 lan/trang.
"""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.translator import Translator, TranslationMemory  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))


CALLS = collections.Counter()
SRC_SEEN = []


def fake_raw(text, src, dst):
    CALLS["n"] += 1
    SRC_SEEN.append((text[:30], src))
    return "[vi] " + text


SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "medical_glossary": True, "google_batch": True}
DB = os.path.join(_isolate.ROOT, "cache.db")

PAGES = []
for pg in range(1, 6):
    paras = [
        f"Chapter {pg} discusses the immune response to infection in detail.",
        f"The dose was {pg}0 mg twice daily for patients with severe disease.",
        "Figure caption",
        f"Antibodies bind antigens and activate complement pathways in chapter {pg}.",
    ]
    PAGES.append(paras)

# ---- pha dich (nhu gui: translate_text tung trang, src='auto') ----
tr = Translator(dict(SETTINGS))
tr.tm = TranslationMemory(DB)
tr.translate_raw = fake_raw
out_translate = []
for paras in PAGES:
    out_translate.append(tr.translate_text("\n\n".join(paras), "auto", "vi",
                                           specialty="medical"))
n_translate = CALLS["n"]
check("pha dich co goi Google", n_translate > 0, f"calls={n_translate}")
tr.tm.close()

# ---- dong/mo app + pha ghi PDF chu (hint trang 'en', src='auto') ----
tr2 = Translator(dict(SETTINGS))
tr2.tm = TranslationMemory(DB)
tr2.translate_raw = fake_raw
tr2.src_lang_hint = "en"
with tr2.reuse_flagged():
    tr2.prefetch_google([p for paras in PAGES for p in paras], "auto", "vi",
                        specialty="medical")
    out_export = [[tr2.translate_paragraph(p, "auto", "vi", specialty="medical")
                   for p in paras] for paras in PAGES]
check("pha ghi (co hint): 0 lan goi Google lai", CALLS["n"] == n_translate,
      f"translate={n_translate} after_export={CALLS['n']}")
check("pha ghi dau ra giong het pha dich",
      ["\n\n".join(r) for r in out_export] == out_translate)
tr2.tm.close()

# ---- pha ghi trang scan (khong hint) sau khi mo lai app ----
tr3 = Translator(dict(SETTINGS))
tr3.tm = TranslationMemory(DB)
tr3.translate_raw = fake_raw
with tr3.reuse_flagged():
    out_scan = [[tr3.translate_paragraph(p, "auto", "vi", specialty="medical")
                 for p in paras] for paras in PAGES]
check("pha ghi scan (khong hint): 0 lan goi Google lai",
      CALLS["n"] == n_translate, f"calls={CALLS['n']} vs {n_translate}")
check("pha ghi scan dau ra giong het",
      ["\n\n".join(r) for r in out_scan] == out_translate)
tr3.tm.close()

# ---- ban dich cu khoa 'auto' (pha ghi ban cu luu) ----
DB2 = os.path.join(_isolate.ROOT, "cache2.db")
tm = TranslationMemory(DB2)
seg = "Legacy segment stored under the auto key by the old export phase."
tm.put(seg, "[vi] " + seg, "auto", "vi", "medical", None, True, "google")
tm.close()
tr4 = Translator(dict(SETTINGS))
tr4.tm = TranslationMemory(DB2)
tr4.translate_raw = fake_raw
n0 = CALLS["n"]
out = tr4.translate_paragraph(seg, "auto", "vi", specialty="medical")
check("khoa 'auto' cu: dung lai, 0 lan goi", out == "[vi] " + seg and CALLS["n"] == n0,
      f"out={out!r} calls={CALLS['n'] - n0}")
check("khoa 'auto' cu da chuyen sang khoa da chot 'en'",
      tr4.tm.get(seg, "en", "vi", "medical", None, True, "google") == "[vi] " + seg)
tr4.tm.close()

# ---- khoi ngan tren trang tieng Viet khong gui vi->vi ----
tr5 = Translator(dict(SETTINGS))
tr5.tm = TranslationMemory(os.path.join(_isolate.ROOT, "cache3.db"))
tr5.translate_raw = fake_raw
SRC_SEEN.clear()
tr5.translate_paragraph("CLINICAL", "vi", "vi", specialty="medical")
check("'CLINICAL' tren trang Viet: khong gui vi->vi",
      SRC_SEEN and SRC_SEEN[-1][1] != "vi", str(SRC_SEEN))
tr5.tm.close()

# ---- ctx ben qua tat/mo app ----
tr6 = Translator(dict(SETTINGS))
tr6.tm = TranslationMemory(DB)
tr6.translate_raw = fake_raw
cfg = tr6._ctx_cfg("medical", None, True, "google")
hit = tr6._ctx_lookup("Chapter 1 discusses the immune response to infection in detail.",
                      "vi", cfg, src="en")
check("ctx ben: Translator moi tra duoc ban luot 1 tu o", hit is not None, repr(hit))
tr6.tm.close()

# ---- flag memo ben + co vang dat lai ----
DB4 = os.path.join(_isolate.ROOT, "cache4.db")
tr7 = Translator(dict(SETTINGS))
tr7.tm = TranslationMemory(DB4)
tr7.translate_raw = fake_raw
para = "Flagged segment with a strict term problem in this sentence here."
tr7.term_flag_count = 1
tr7.last_term_flag = ["termx"]
tr7._flag_memo_put(para, "[vi] flagged", "en", "vi", "medical", None, True,
                   "google", 0, 0)
tr7.tm.close()
tr8 = Translator(dict(SETTINGS))
tr8.tm = TranslationMemory(DB4)
tr8.translate_raw = fake_raw
n0 = CALLS["n"]
with tr8.reuse_flagged():
    out = tr8.translate_paragraph(para, "auto", "vi", specialty="medical")
check("flag ben: xuat lai sau mo lai app 0 lan goi + co vang dat lai",
      out == "[vi] flagged" and CALLS["n"] == n0
      and getattr(tr8, "term_flag_count", 0) >= 1,
      f"out={out!r} calls={CALLS['n'] - n0} term_flag={getattr(tr8, 'term_flag_count', 0)}")
tr8.tm.close()


# ---- AUDIT anh em: khoa cache chieu nguoc + ctx khac src + mau tam + Lens ----
tr9 = Translator(dict(SETTINGS))
tr9.tm = TranslationMemory(DB)  # DB da co ban dich khoa 'en'
tr9.translate_raw = fake_raw
n0 = CALLS["n"]
out = tr9.translate_paragraph("Figure caption", "auto", "vi", specialty="medical")
check("doan ngan khong hint: tra khoa 'en' cu, 0 lan goi",
      CALLS["n"] == n0 and out.startswith("[vi]"), f"calls={CALLS['n'] - n0} out={out!r}")
cfg9 = tr9._ctx_cfg("medical", None, True, "google")
tr9._ctx_remember("Gift", "[vi] chat doc", "de", "vi", cfg9)
check("ctx khac src khong dung lai (Gift Duc vs Anh)",
      tr9._ctx_lookup("Gift", "vi", cfg9, src="en") is None
      and tr9._ctx_lookup("Gift", "vi", cfg9, src="de") == "[vi] chat doc")
tr9.tm.close()

from app import disk_budget as _db  # noqa: E402
check("mau tam khong xoa file user trung mau rong",
      not _db.is_app_temp("book.pdf.part") and not _db.is_app_temp("x.enc.tmp")
      and not _db.is_app_temp("y.sdtmp.docx")
      and _db.is_app_temp(".book-vi.pdf.tmp.part")
      and _db.is_app_temp("book-vi.sdtmp.docx"))

from app import ocr_lens as _ol  # noqa: E402
check("Lens blocked cho gian dan 10/30/60/120 phut",
      [_ol.blocked_gap_s(i) for i in (1, 2, 3, 4, 9)] == [600.0, 1800.0, 3600.0, 7200.0, 7200.0])
_machine_calls = []
_res = _ol.quick_page(None, "auto",
                      {"ocr_reader": "lens_only", "ocr_lens": True,
                       "translate_mode": "offline_only"},
                      lambda s: _machine_calls.append(1) or {"text": "machine"})
check("Quet nhanh Chi Lens + Lens khong duoc phep: khong Tesseract",
      not _machine_calls and _res.get("warnings"), str(_res)[:120])

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
