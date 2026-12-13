"""1.6.8.3 FIX-GREAL (G-REAL 2026-12-12 tren PC): 3 loi that, du lieu TU TAO (khong co chu sach).
A  - do hong hinh: chu dich viet tren NEN PHANG (khung mau) KHONG phai hong; chu de len NET HINH / o to trang VAN la hong.
B  - khoi XOAY co chi so tren/duoi (10^7) -> nhan ra (nguoi goi giu goc + vang); khoi xoay thuong -> khong.
C  - khoi ngan khong dau tren trang tieng Viet ("CLINICAL") -> khong phai tieng Viet; chu Viet (co/khong dau) -> giu cach cu.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _isolate  # noqa: E402,F401  (chan mang + du lieu tam, truoc khi import app)
sys.path.insert(0, ROOT)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402
from app.output_audit import _changed_px  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass
R = []


def ok(name, cond, info=""):
    R.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" | {info}"))


def page(extra=None):
    d = fitz.open()
    p = d.new_page(width=300, height=200)
    p.draw_rect(fitz.Rect(10, 10, 290, 190), color=None, fill=(0.78, 0.78, 0.87))  # nen tim phang
    for x in range(160, 280, 12):
        p.draw_line((x, 120), (x + 8, 180), color=(0, 0, 0), width=1.5)  # net hinh
    if extra:
        extra(p)
    return d


src = page()
cases = {
    "good_text_on_flat": (lambda p: p.insert_text((20, 40), "Ban dich viet tren nen phang", fontsize=10),
                          fitz.Rect(18, 28, 200, 44), False),
    "good_bold_text_on_flat": (lambda p: p.insert_text((20, 80), "TIEU DE DAM HHHH", fontsize=14, fontname="hebo"),
                               fitz.Rect(18, 66, 200, 84), False),
    "bad_text_on_lines": (lambda p: p.insert_text((160, 150), "CHU DE LEN NET HINH", fontsize=11),
                          fitz.Rect(158, 140, 290, 154), True),
    "bad_white_box_on_flat": (lambda p: p.draw_rect(fitz.Rect(20, 60, 140, 110), color=None, fill=(1, 1, 1)),
                              fitz.Rect(20, 60, 140, 110), True),
}
for k, (f, rect, bad) in cases.items():
    d = page(f)
    new = P._dnh_px_damage(src[0], d[0], rect, [])
    ok(f"A {k}", (new > 0) == bad, f"new={new}")
    # cung ket qua khi dung ban render chung cua ca vung loi (prep)
    pr = P._dnh_px_prep(src[0], d[0], fitz.Rect(10, 10, 290, 190))
    ok(f"A {k} prep", (P._dnh_px_damage(src[0], d[0], rect, [], pr) > 0) == bad)
    if not bad:  # do cu bao hong ca chu tren nen phang = loi tr.88 (bang chung bai kiem bat duoc loi cu)
        ok(f"A {k} old-measure-flags", (_changed_px(src[0], d[0], rect, []) or 0) > 0)


def blk(lines):
    return {"spans": [[{"text": t, "size": s} for t, s in ln] for ln in lines], "lines_dir": [(0, -1)]}


ok("B 10^7 superscript", P._rot_has_script(blk([[("Low (<10", 8.0), ("7", 5.3), (")", 8.0)]])))
ok("B Fc gamma RI a subscript", P._rot_has_script(blk([[("FcγRI", 8.0), ("a", 5.0)]])))
ok("B plain rotated", not P._rot_has_script(blk([[("NK cells, γδ", 8.0)], [("T-cells, some", 8.0)]])))
ok("B same size runs", not P._rot_has_script(blk([[("γ chain ", 8.0), ("ITAM", 8.0)]])))

for t in ("CLINICAL", "SEVENTH EDITION", "IMMUNOLOGY"):
    ok(f"C not-vi {t}", T._not_target_vi_short(t, "vi"))
for t in ("MIỄN DỊCH HỌC", "TRUNG TAM", "Bảng 3.1", "12"):
    ok(f"C vi/none {t}", not T._not_target_vi_short(t, "vi"))
ok("C only for dst vi", not T._not_target_vi_short("CLINICAL", "en"))

# C2 (G-REAL that 2026-12-13): duong THAT cua bia 2pdf. translate_text doan ca trang = 'vi'
# roi chot src='vi' cho tung doan; ban sua C cu chi chay khi src='auto' nen bi bo qua.
# Ca nay di dung 5 doan cua trang (thu tu that), Google GIA, cache gieo san ban vi->vi
# y nguyen nhu 1.6.8.2 de lai -> ban nang cap khong duoc tra lai ban cu do.
CALLS = []


class _FakeGoogle:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append((src, text))
        if src == "vi":
            return text  # Google vi->vi tra y nguyen (dung loi that)
        return "\n".join(("VI:" + ln) if ln.strip() else ln for ln in text.split("\n"))

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


GB.GOOGLE_PACE.GAP = 0.0
_st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google",
       "medical_glossary": True}
C.apply_translate_mode(_st, "online_only")
_tm = T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db"))
for _t in ("CLINICAL", "IMMUNOLOGY", "SEVENTH EDITION"):
    _tm.put(_t, _t, "vi", "vi", "medical", {}, True, "google")  # cache cu 1.6.8.2
_tr = T.Translator(_st, tm=_tm, browser_client_factory=_FakeGoogle)
_tr._browser_unavailable = False
_tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
_cover = ["CÁC NỘI DUNG CƠ BẢN CỦA CHAPEL VÀ HAENEY VỀ", "CLINICAL", "IMMUNOLOGY",
          "SIRAJ A. MISBAH | GAVIN P. SPICKETT | VIRGIL A.S.H. DALM", "SEVENTH EDITION"]
ok("C2 detect_doc(cover) == vi (dieu kien gay loi)", T._detect_doc_language(_cover) == "vi",
   repr(T._detect_doc_language(_cover)))
ok("C2 resolve src=vi -> auto", _tr._resolve_src("CLINICAL", "vi", "vi") == "auto")
ok("C2 resolve chu Viet src=vi giu vi", _tr._resolve_src("TRUNG TAM", "vi", "vi") == "vi")
_out = _tr.translate_text("\n\n".join(_cover), "auto", "vi", {}, "medical")
ok("C2 last_src_lang van vi", _tr.last_src_lang == "vi", repr(_tr.last_src_lang))
ok("C2 tieu de Anh gui auto, khong vi",
   any(s == "auto" and "CLINICAL" in t for s, t in CALLS)
   and not any(s == "vi" and "CLINICAL" in t for s, t in CALLS), repr(CALLS))
ok("C2 dong tieng Viet gui vi",
   any(s == "vi" and "NỘI DUNG" in t for s, t in CALLS), repr(CALLS))
ok("C2 ket qua tieu de da dich, ten tac gia giu nguyen",
   "VI:CLINICAL" in _out and "VI:IMMUNOLOGY" in _out and "VI:SEVENTH EDITION" in _out
   and _cover[3] in _out, repr(_out))
_rows = {(r[0], r[2]): r[3] for r in _tm._ensure().execute("select src,dst,orig,trans from tm")}
ok("C2 cache moi khoa auto da dich (cache vi cu bi bo qua)",
   _rows.get(("auto", "CLINICAL")) == "VI:CLINICAL"
   and _rows.get(("auto", "SEVENTH EDITION")) == "VI:SEVENTH EDITION", repr(_rows))
_tm.close()

n_bad = sum(1 for _, c in R if not c)
print(f"TOTAL {len(R)} PASS {len(R) - n_bad} FAIL {n_bad}")
sys.exit(1 if n_bad else 0)
