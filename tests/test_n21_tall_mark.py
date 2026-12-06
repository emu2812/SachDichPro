"""1.6.8 N21: vet vang tron qua to (REPLAYF10: G2 p1 vet hinh liem o le trai, G2 p7 vet tron 'O/O', G5 p4 vet
le tren net ve). Nguyen nhan (do tren PyMuPDF 2.1): Highlight cua MuPDF ve 2 dau tron loi ra ~0.2 x chieu cao
moi ben -> khung cao/hep tran ra ngoai chu. Sua: khung cao/hep -> o vuong vang dac (Multiply) dung khung chu;
dong chu binh thuong van la Highlight (khong doi).

Goi ham that _flag_add + _apply_flag_marks (duong to vang cua ban xuat).
Chay: python tests/test_n21_tall_mark.py ; SD_SRC=<cay 1.6.7> ... (phai FAIL o N21-1)
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


def painted(page, clip):
    pm = page.get_pixmap(dpi=72, clip=clip)
    xs, ys = [], []
    for y in range(pm.height):
        for x in range(pm.width):
            px = pm.pixel(x, y)
            if px[2] < 200 and px[0] > 200:  # vang (R cao, B thap)
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return fitz.Rect(clip.x0 + min(xs), clip.y0 + min(ys), clip.x0 + max(xs) + 1, clip.y0 + max(ys) + 1)


def page_with(rects_words):
    d = fitz.open()
    p = d.new_page(width=300, height=300)
    for (pt, txt, fs) in rects_words:
        p.insert_text(pt, txt, fontsize=fs)
    return d, p


# 1) chu to 1 ky tu (nhu 'O' cua G2 p7): khung cao 40 x rong 26
d, p = page_with([((100, 140), "O", 40)])
word = fitz.Rect(p.get_text("words")[0][:4])
rep = {}
PT._flag_reset(rep, 0)
PT._flag_add(rep, 0, tuple(word), "ocr_low")
PT._apply_flag_marks(p, rep, 0)
pt = painted(p, fitz.Rect(0, 0, 300, 300))
over = max(word.x0 - pt.x0, pt.x1 - word.x1) if pt else 99
print("  khung chu", word, "vang", pt, "tran ngang", round(over, 1))
check("N21-1 khung cao/hep: vang khong tran ngang qua 2 pt", pt is not None and over <= 2.0, over)
check("N21-2 van to vang (co annot)", len(list(p.annots() or [])) == 1)
check("N21-3 chu duoi vang van doc duoc (pixel chu van toi)", p.get_text("words")[0][4] == "O"
      and min(p.get_pixmap(dpi=72, clip=word).samples) < 60)

# 2) dong chu binh thuong: van la Highlight nhu 1.6.7 (khong doi)
d2, p2 = page_with([((40, 100), "Ceftriaxone 50 mg/kg every day", 11)])
ws = p2.get_text("words")
line = fitz.Rect(ws[0][:4])
for w in ws:
    line |= fitz.Rect(w[:4])
rep2 = {}
PT._flag_reset(rep2, 0)
PT._flag_add(rep2, 0, tuple(line), "ocr_num")
PT._apply_flag_marks(p2, rep2, 0)
types = [a.type[1] for a in p2.annots() or []]
check("N21-4 dong binh thuong van la Highlight", types == ["Highlight"], types)

# 3) danh sach nhieu dong (1 dong cao bat thuong + 1 dong thuong) -> moi phan dung khung
d3, p3 = page_with([((40, 100), "normal line of text here", 11), ((40, 180), "W", 48)])
ws3 = p3.get_text("words")
l1 = fitz.Rect(ws3[0][:4])
for w in ws3[:-1]:
    l1 |= fitz.Rect(w[:4])
big = fitz.Rect(ws3[-1][:4])
rep3 = {}
PT._flag_reset(rep3, 0)
rep3.setdefault("_flag_marks", {})[0] = [([l1, big], "ocr_low", "hl", None)]
PT._apply_flag_marks(p3, rep3, 0)
pt3 = painted(p3, fitz.Rect(0, big.y0 - 2, 300, big.y1 + 2))
over3 = max(big.x0 - pt3.x0, pt3.x1 - big.x1) if pt3 else 99
check("N21-5 danh sach dong: dong cao khong tran", pt3 is not None and over3 <= 2.0, over3)
check("N21-6 danh sach dong: dem 1 danh dau", rep3.get("flag_marks") == 1, rep3.get("flag_marks"))
contents = {a.info.get("content") for a in p3.annots() or []}
check("N21-7 moi annot cung ghi chu ly do", len(contents) == 1 and all("OCR" in c for c in contents), contents)

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
