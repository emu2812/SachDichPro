"""A2 (1.6.8.4): xuat theo khoang trang khong luot trang ngoai khoang.
Sach gia 60 trang, dich trang 30-32 (cum ngoai khoang truoc + sau).
Kiem: du trang, chu trang ngoai khoang y het goc, link GOTO/URI du va dung
dich (ke trang xoay ngoai khoang), progress khong goi tung trang ngoai
khoang, subset font chi kiem trang da dich + mau."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


WORK = tempfile.mkdtemp(prefix="a2_")
SRC = os.path.join(WORK, "book60.pdf")
d = fitz.open()
for pg in range(60):
    p = d.new_page(width=595, height=842)
    p.insert_text((72, 90), f"Page {pg + 1} heading", fontsize=14)
    p.insert_textbox(fitz.Rect(72, 130, 520, 220),
                     f"The immune system page {pg + 1} protects the body from infection.",
                     fontsize=11)
for pg in range(60):
    p = d[pg]
    p.insert_link({"kind": 2, "from": fitz.Rect(72, 760, 220, 780),
                   "uri": f"https://example.org/p{pg + 1}"})
    if pg + 1 < 60:
        p.insert_link({"kind": 1, "from": fitz.Rect(300, 760, 420, 780),
                       "page": pg + 1, "to": fitz.Point(72, 90)})
d[9].set_rotation(90)  # trang 10 xoay, ngoai khoang
d.set_toc([[1, f"Chapter {i + 1}", i * 10 + 1] for i in range(6)])
d.save(SRC)
d.close()

calls = {"n": 0}


def fake_google(text, src, dst):
    calls["n"] += 1
    return "Bản dịch: " + text


tr = T.Translator(dict(config.load_settings(), translate_delay=0, google_batch=False,
                       medical_glossary=False, online_only=True))
tr._use_browser = lambda: False
dst = os.path.join(WORK, "out.pdf")
opts = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {},
        "page_range": "30-32", "overwrite": True, "ocr_engine": "auto",
        "picture_text_redraw": False}
prog = []
with patch.object(T, "_google_translate", side_effect=fake_google), \
        patch.object(T.time, "sleep", lambda s: None):
    rep = PT.translate_pdf_layout(SRC, dst, tr, opts,
                                  progress=lambda dd, tt, detail=None: prog.append((dd, tt)))

src = fitz.open(SRC)
out = fitz.open(dst)
check("1 du 60 trang", len(out) == 60, str(len(out)))
oor = [i for i in range(60) if i not in (29, 30, 31)]
check("2 chu trang ngoai khoang y het goc",
      all(out[i].get_text() == src[i].get_text() for i in oor))
check("3 trang 30-32 da dich", all("Bản dịch" in out[i].get_text() for i in (29, 30, 31)))
src_links = sum(len(src[i].get_links()) for i in range(60))
out_links = sum(len(out[i].get_links()) for i in range(60))
check("4 tong link du nhu goc", out_links == src_links, f"{out_links} != {src_links}")
goto_ok = all(
    any(l.get("kind") == 1 and l.get("page") == i + 1 for l in out[i].get_links())
    for i in (0, 9, 28, 29, 31, 58))
check("5 link GOTO dung trang dich (gom trang xoay 10 + bien khoang)", goto_ok,
      str([(i, out[i].get_links()) for i in (9, 28, 31)]))
uri_ok = all(any(l.get("uri") == f"https://example.org/p{i + 1}" for l in out[i].get_links())
             for i in (0, 9, 29, 59))
check("6 link URI du, khong nhan doi", uri_ok and
      all(len(out[i].get_links()) == len(src[i].get_links()) for i in range(60)))
check("7 progress khong luot tung trang ngoai khoang (<=10 lan)",
      len(prog) <= 10, f"{len(prog)} {prog}")
check("8 muc luc con du 6 muc", len(out.get_toc()) == 6, str(out.get_toc()))
fs = rep.get("font_subset") or {}
check("9 subset font chi kiem trang da dich + mau (<=7)",
      fs.get("verified_pages", 99) <= 7, str(fs))
check("10 pages_out_of_range du 57", len(rep.get("pages_out_of_range") or []) == 57)
src.close()
out.close()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
