"""PREP-7 (1.6.8, 0b muc 1): BAN GHI CAU TRUC cho xuat Word - ghi luc dich PDF, MAC DINH TAT.
Ham THAT: translate_pdf_layout (PDF 2 cot that tao bang PyMuPDF, co dau trang, hinh, duong ke), para_record,
reading_order. Bo dich gia (khong mang).
Kiem: (1) mac dinh khong ghi file nao, report khong co chu goc/dich; (2) bat -> <ten>.sdstruct.json; (3) moi khoi co
chu goc + DUNG chu da ve tren PDF dich (khong dich lai); (4) thu tu doc: dau trang -> cot trai -> cot phai, hinh
dung cho; (5) khoi giu goc co co vang + trans_text = goc; (6) moi ky tu goc cua trang nam trong ho so.
Chay: python tests/test_ws_struct.py ; SD_SRC=<cay cu> -> phai FAIL."""
import io
import json
import os
import re
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


VI = {
    "Chapter 3: Antibodies": "Chương 3: Kháng thể",
    "Antibodies are proteins made by plasma cells.": "Kháng thể là protein do tương bào tạo ra.",
    "They bind antigens with high specificity.": "Chúng gắn kháng nguyên với độ đặc hiệu cao.",
    "Complement is a cascade of plasma proteins.": "Bổ thể là một chuỗi protein huyết tương.",
    "Figure 3.1 Structure of IgG.": "Hình 3.1 Cấu trúc IgG.",
}


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        k = " ".join(t.split())
        if "Lymphocytes" in k:
            return ""  # -> giu goc + vang
        return VI.get(k, "Bản dịch " + k)

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


d = tempfile.mkdtemp(prefix="sd-ws-")
src = os.path.join(d, "book.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((400, 40), "Chapter 3: Antibodies", fontsize=9)  # dau trang (dai tren)
pg.insert_text((60, 120), "Antibodies are proteins made by plasma cells.", fontsize=9)  # cot trai 1
b = io.BytesIO()
Image.new("RGB", (200, 120), (90, 140, 200)).save(b, "PNG")
pg.insert_image(fitz.Rect(60, 160, 280, 300), stream=b.getvalue())  # hinh trong cot trai
pg.insert_text((60, 320), "Figure 3.1 Structure of IgG.", fontsize=8)  # chu thich duoi hinh
pg.draw_line((60, 360), (280, 360), width=0.8)  # duong ke ngang
pg.insert_text((60, 400), "They bind antigens with high specificity.", fontsize=9)  # cot trai 2
pg.insert_text((320, 120), "Complement is a cascade of plasma proteins.", fontsize=9)  # cot phai 1
pg.insert_text((320, 400), "Lymphocytes recognise antigens in lymph nodes.", fontsize=9)  # cot phai 2 (giu goc)
doc.save(src)
doc.close()

# 1) mac dinh: khong ghi gi
os.environ.pop("SACHDICH_WORD_STRUCT_DIR", None)
o0 = os.path.join(d, "o0.pdf")
r0 = P.translate_pdf_layout(src, o0, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
files0 = [f for f in os.listdir(d) if f.endswith(".sdstruct.json")]
recs0 = [x for v in (r0.get("para_records") or {}).values() for x in v]
check("W0 mac dinh TAT: khong co file .sdstruct.json", not files0, files0)
check("W0b mac dinh TAT: ho so khong mang chu goc/chu dich (report nhe nhu cu)",
      recs0 and not any("src_text" in x or "trans_text" in x for x in recs0) and "word_struct" not in r0,
      [list(x) for x in recs0[:2]])

# 2) bat
wd = os.path.join(d, "ws")
o1 = os.path.join(d, "o1.pdf")
r1 = P.translate_pdf_layout(src, o1, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True,
                                             "word_struct_dir": wd})
path = os.path.join(wd, "o1.sdstruct.json")
check("W1 bat: ghi o1.sdstruct.json + report bao duong dan", os.path.isfile(path) and r1.get("word_struct_path") == path,
      (os.listdir(wd) if os.path.isdir(wd) else None, r1.get("word_struct_path")))
J = json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else {"pages": {}}
p1 = J["pages"].get("1") or {}
recs = p1.get("records") or []
check("W2 trang 1: co khung trang, duong ke, vat the", p1.get("size") == [595.0, 842.0] and p1.get("rules")
      and any(o["kind"] == "image" for o in p1.get("objects", [])), {k: p1.get(k) for k in ("size", "rules", "objects")})
out = fitz.open(o1)[0]
drawn_ok = []
for x in recs:
    if x.get("status") == "translated":
        got = " ".join(out.get_textbox(fitz.Rect(x["typeset"]["rect"])).split())
        drawn_ok.append((" ".join(x.get("trans_text", "").split()) == got, x.get("trans_text"), got))
check("W3 moi khoi da dich: trans_text = DUNG chu da ve tren PDF dich (khong dich lai)",
      drawn_ok and all(a for a, _b, _c in drawn_ok), [z for z in drawn_ok if not z[0]])
check("W3b chu dich dung (vd 'Kháng thể là protein')", any("Kháng thể là protein" in (x.get("trans_text") or "") for x in recs),
      [x.get("trans_text") for x in recs])
kept = [x for x in recs if "Lymphocytes" in (x.get("src_text") or "")]
check("W4 khoi giu goc: trans_text = chu goc + co vang 'kept' + khong 'kept_unflagged'",
      kept and kept[0]["trans_text"] == kept[0]["src_text"] and "kept" in kept[0]["flags"] and not kept[0]["kept_unflagged"],
      kept)
items = [(x["order"], "rec", x.get("src_text", "")) for x in recs if "order" in x] + \
        [(o["order"], o["kind"], "") for o in p1.get("objects", []) if "order" in o]
seq = [t if k == "rec" else f"<{k}>" for _o, k, t in sorted(items)]
want = ["Chapter 3: Antibodies", "Antibodies are proteins", "<image>", "Figure 3.1", "They bind",
        "Complement is", "Lymphocytes"]
pos = [next((i for i, s in enumerate(seq) if s.startswith(w)), None) for w in want]
check("W5 thu tu doc: dau trang -> cot trai (doan, hinh, chu thich, doan) -> cot phai",
      None not in pos and pos == sorted(pos), seq)
check("W5b moi ho so mach chu + vat the co 'order' rieng, 0..n-1 khong trung",
      sorted(o for o, _k, _t in items) == list(range(len(items))), items)
src_chars = len(re.sub(r"\s", "", fitz.open(src)[0].get_text("text")))
rec_chars = sum(len(re.sub(r"\s", "", x.get("src_text", ""))) for x in recs if x["role"] != "in_table")
check("W6 du chu: tong ky tu goc trong ho so = ky tu lop chu trang goc", rec_chars == src_chars, (rec_chars, src_chars))
check("W7 PDF dich khong doi khi bat ban ghi (cung so khoi da ve, cung chu)",
      " ".join(fitz.open(o0)[0].get_text().split()) == " ".join(out.get_text().split()))
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
