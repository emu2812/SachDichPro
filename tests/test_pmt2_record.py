"""PMT-2 (1.6.8): ho so tung doan + so ky hieu + so ky tu goc moi trang.
Goi HAM THAT translate_pdf_layout voi mac dinh (khong mang: may dich gia xac dinh).

Chay:  python tests/test_pmt2_record.py
       SD_SRC=/duong/dan/cay_1.6.7 python tests/test_pmt2_record.py   (chung minh 2 chieu: phai FAIL)
"""
import hashlib
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

FAILS = []
N = [0]
TMP = _isolate.ROOT
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200}


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class _T:
    def __init__(self, drop=None):
        self.drop = drop

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        t = "Ban dich: " + text
        return t.replace(self.drop, "") if self.drop else t

    translate_text = translate_paragraph


_DV = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf")
            if os.path.isfile(f)), None)  # phong co chu Hy Lap (Helvetica co san ra '?')


def _mk(path):
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 60), "Chapter 3 Cytokines", fontsize=16, fontname="hebo")
    p.insert_font(fontname="dv", fontfile=_DV)
    p.insert_textbox(fitz.Rect(50, 90, 540, 160),
                     "Interleukin IL-1\u03b2 and TNF-\u03b1 are produced by activated macrophages in the "
                     "early response to infection and act on many cell types.", fontsize=10, fontname="dv")
    p.insert_textbox(fitz.Rect(50, 180, 540, 240),
                     "The thymus is the site of T cell maturation and selection of the repertoire.",
                     fontsize=10)
    p.insert_text((50, 300), "2024", fontsize=10)
    d.save(path)


src = os.path.join(TMP, "pmt2_src.pdf")
_mk(src)
out = os.path.join(TMP, "pmt2_out.pdf")
rep = PT.translate_pdf_layout(src, out, _T(), dict(OPTS))
recs = (rep.get("para_records") or {}).get(1) or []
check("R1 co ho so cho trang 1", len(recs) >= 4, len(recs))
ids = [r.get("id") for r in recs]
check("R2 ma doan duy nhat, dang p0001-b...", len(set(ids)) == len(ids) and all(str(i).startswith("p0001-") for i in ids), ids)
need = {"id", "key", "role", "bbox", "style", "src_chars", "status", "flags", "symbols"}
check("R3 moi ho so du truong id/role/bbox/style/status/symbols", all(need <= set(r) for r in recs))
by = {r["role"]: r for r in recs}
check("R4 tieu de dam to -> role heading", any(r["role"] == "heading" and r["style"]["bold"] for r in recs),
      [(r["role"], r["style"]) for r in recs])
check("R5 '2024' -> role number, status skipped_number",
      any(r["role"] == "number" and r["status"] == "skipped_number" for r in recs), [(r["role"], r["status"]) for r in recs])
tr = [r for r in recs if r["status"] == "translated"]
check("R6 doan da dich co typeset (size, scale, rect)", tr and all({"size", "scale", "rect"} <= set(r["typeset"]) for r in tr))
gk = [r for r in tr if r["symbols"].get("\u03b2", [0])[0] > 0]
check("R7 so ky hieu: beta/alpha goc 1 = dich 1, lost 0",
      gk and gk[0]["symbols"]["\u03b2"] == [1, 1] and gk[0]["symbols"]["\u03b1"] == [1, 1] and gk[0]["symbols_lost"] == 0,
      gk and gk[0]["symbols"])
pc = (rep.get("page_src_chars") or {}).get(1) or {}
want = len("".join(fitz.open(src)[0].get_text().split()))
check("R8 so ky tu goc trang = dem truc tiep tu PyMuPDF", pc.get("page_text") == want, (pc, want))
check("R9 tong ky tu cac doan khop ky tu trang (+-1%)",
      pc.get("blocks") and abs(pc["blocks"] - want) <= max(2, want // 100), (pc, want))
check("R10 khong co doan giu goc ma khong vang", pc.get("kept_unflagged") == 0, pc)

# ---- so ky hieu bat duoc ky hieu MAT that (may dich lam roi beta)
out2 = os.path.join(TMP, "pmt2_out2.pdf")
rep2 = PT.translate_pdf_layout(src, out2, _T(drop="\u03b2"), dict(OPTS))
pc2 = (rep2.get("page_src_chars") or {}).get(1) or {}
check("R11 ban dich mat beta -> symbols_lost >= 1", (pc2.get("symbols_lost") or 0) >= 1, pc2)

# ---- CHI GHI: ho so loi -> file dich y het (pixel + chu), loi duoc ghi lai
def _h(p):
    d = fitz.open(p)
    return [(hashlib.sha256(pg.get_pixmap(dpi=72).samples).hexdigest(), pg.get_text()) for pg in d]


if hasattr(PT, "_para_record"):
    _orig = PT._para_record.build_page

    def _boom(*a, **k):
        raise RuntimeError("thu loi")

    PT._para_record.build_page = _boom
    out3 = os.path.join(TMP, "pmt2_out3.pdf")
    rep3 = PT.translate_pdf_layout(src, out3, _T(), dict(OPTS))
    PT._para_record.build_page = _orig
    check("R12 ho so loi -> file dich y het (pixel+chu)", _h(out3) == _h(out))
    check("R13 ho so loi -> ghi vao report['para_record_errors']", rep3.get("para_record_errors") == [1],
          rep3.get("para_record_errors"))
else:
    check("R12 ho so loi -> file dich y het (pixel+chu)", False, "khong co PT._para_record")
    check("R13 ho so loi -> ghi vao report['para_record_errors']", False, "khong co PT._para_record")

# ---- mac dinh KHONG ghi file ho so canh file nguoi dung; chi ghi khi dat thu muc
os.environ.pop("SACHDICH_PARA_RECORD_DIR", None)
side = [f for f in os.listdir(TMP) if f.endswith(".records.json")]
check("R14 mac dinh khong co file .records.json nao", side == [], side)
rd = os.path.join(TMP, "rec_dir")
o4 = dict(OPTS, para_record_dir=rd)
PT.translate_pdf_layout(src, os.path.join(TMP, "pmt2_out4.pdf"), _T(), o4)
check("R15 dat para_record_dir -> co pmt2_out4.records.json",
      os.path.isfile(os.path.join(rd, "pmt2_out4.records.json")))
check("R16 report khong con du lieu tam _pmt2_ctx", "_pmt2_ctx" not in rep)

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
