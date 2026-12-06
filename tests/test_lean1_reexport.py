"""PREP-8 lean 1 "xuat dung lai ban dich da co": Translator THAT (cai dat mac dinh load_settings, bo nho dich SQLite
THAT) + translate_pdf_layout THAT tren trang that G1 p8 + G1 p1 (REPLAYF10). Chi thay _call_provider (cua ngo mang)
bang ham dem luot. Lan 1 = dich; lan 2 = XUAT LAI cung file cung translator (nhu gui._run_layout_export dung
self.translator) -> phai 0 luot goi dich vu va file ra chu giong het. Lan 3 = Translator MOI cung file db (mo lai app)
-> chi gui lai doan CO CO (khong vao TM theo thiet ke FIXEYE-4, nho trong phien). So vet vang moi lan PHAI bang nhau
(dung lai khong lam mat co). Doi chung: TM rong -> > 0 luot; export_reuse_flagged=False -> xuat lai > 0 luot.
Chay: python tests/test_lean1_reexport.py ; SD_SRC=<cay cu> -> L2 FAIL."""
import glob
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.translator import TranslationMemory, Translator  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


RP = _PP.rp10()
SRCS = [glob.glob(f"{RP}/{n}/*.src.pdf")[0] for n in ("G1_p8_ON", "G1_p1_ON")]
CALLS = []


def fake(provider, text, src, dst):
    CALLS.append(provider)
    # chi dao tu thuong >= 3 chu (giu nguyen giu cho __SD0__/__SDF0__, ten gen FOXP3, CD8... nhu Google that)
    return re.sub(r"\b[a-z]{3,}\b", lambda m: m.group(0)[::-1], text)


def mk(db, **kw):
    st = {**load_settings(), **kw}
    print("  mac dinh: provider", st.get("translate_provider"), "che do", st.get("translate_mode"),
          "tu dien y khoa", st.get("medical_glossary"))
    t = Translator(st, tm=TranslationMemory(db))
    t._call_provider = fake
    return t


def run(tr, tag, export=True):
    """export=True = buoc XUAT FILE that cua app (gui._run_layout_export boc trong tr.reuse_flagged())."""
    import contextlib  # noqa: PLC0415

    ctx = getattr(tr, "reuse_flagged", None)
    with (ctx() if (export and ctx) else contextlib.nullcontext()):
        return _run(tr, tag)


def _run(tr, tag):
    n0 = len(CALLS)
    txt = []
    ann = []
    for s in SRCS:
        d = os.path.join(tempfile.mkdtemp(), f"{tag}_{os.path.basename(s)}")
        P.translate_pdf_layout(s, d, tr, {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
        _d = fitz.open(d)
        txt.append(re.sub(r"\s+", " ", "".join(p.get_text() for p in _d)))
        ann.append(sorted((a.info.get("content", ""), tuple(round(v) for v in a.rect)) for p in _d for a in (p.annots() or ())))
    run.ann = ann
    return len(CALLS) - n0, txt


db = os.path.join(tempfile.mkdtemp(), "tm.db")
tr = mk(db)
c1, t1 = run(tr, "l1")
a1 = run.ann
c2, t2 = run(tr, "l2")
a2 = run.ann
print(f"  luot goi dich vu: lan1={c1} xuat lai={c2}")
check("L1 lan dau co goi dich vu (bo dem chay)", c1 > 0, c1)
check("L2 xuat lai cung translator: 0 luot goi Google", c2 == 0, c2)
check("L3 xuat lai: chu trong file giong het lan 1", t1 == t2)
print(f"  vet vang: lan1={sum(len(x) for x in a1)} xuat lai={sum(len(x) for x in a2)}")
check("L3b xuat lai: vet vang (noi dung + vi tri) giong het lan 1, >= 1 vet", a1 == a2 and sum(len(x) for x in a1) > 0)
tr.tm.close()
tr3 = mk(db)
c3, t3 = run(tr3, "l3")
a3 = run.ann
print(f"  mo lai app (Translator moi, cung bo nho dich): {c3}")
check("L4 mo lai app roi xuat: chi gui lai doan co co (0 < luot < lan 1), chu + vet vang giong het",
      0 < c3 < c1 and t3 == t1 and a3 == a1, (c3, c1, t3 == t1, a3 == a1))
tr4 = mk(os.path.join(tempfile.mkdtemp(), "empty.db"))
c4, _t4 = run(tr4, "l4")
check("L5 doi chung: bo nho dich rong -> co goi lai (bo dem khong mu)", c4 > 0, c4)
tr5 = mk(os.path.join(tempfile.mkdtemp(), "off.db"), export_reuse_flagged=False)
run(tr5, "l5a")
c5, _t5 = run(tr5, "l5b")
check("L6 doi chung: export_reuse_flagged=False -> xuat lai van gui lai (= cach 1.6.7)", c5 > 0, c5)
c6, _t6 = run(tr, "l6", export=False)
check("L7 doi chung: NGOAI buoc xuat (dot dich / Dich lai) doan co co VAN gui lai Google (realfix_f B11)", c6 > 0, c6)
_g = open(os.path.join(os.path.dirname(os.path.abspath(P.__file__)), "gui.py"), encoding="utf-8").read()
_i = _g.find("def _run_layout_export(")
_j = _g.find("\n    def ", _i + 10)
check("L8 gui._run_layout_export goi translate_pdf_layout TRONG reuse_flagged() (doc ma that)",
      "reuse_flagged" in _g[_i:_j] and "translate_pdf_layout(" in _g[_i:_j])
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
