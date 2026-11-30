"""Muc luc EPUB co dau, theo ngon ngu dich (parent 23:20, v1.6.7).

Truoc day toc.ncx ghi cung "Chuong N" khong dau va <h2>Trang N</h2> cho
moi ngon ngu dich. Nay: "Chương N"/"Trang N" (vi), "Chapter N"/"Page N" (en),
"Chapitre N" (fr)...; ngon ngu chua co -> tieng Anh. EPUB van hop le.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402
from xml.dom import minidom  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.exporter import _epub_labels, export_epub  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name)


pages = [{"page_no": i, "orig": f"src {i}", "trans": f"dich {i}"} for i in range(23)]
cases = {
    "vi": ("Chương 1", "Chương 3", "Trang 1", "Trang 23"),
    "en": ("Chapter 1", "Chapter 3", "Page 1", "Page 23"),
    "fr": ("Chapitre 1", "Chapitre 3", "Page 1", "Page 23"),
    "ja": ("第1章", "第3章", "1ページ", "23ページ"),
    "zh": ("第1章", "第3章", "第1页", "第23页"),
    "ko": ("1장", "3장", "1페이지", "23페이지"),
    "xx": ("Chapter 1", "Chapter 3", "Page 1", "Page 23"),
}
with tempfile.TemporaryDirectory() as d:
    for lang, (c1, c3, p1, p23) in cases.items():
        path = os.path.join(d, f"b_{lang}.epub")
        export_epub(path, "Sách & <Test>", pages, lang)
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            check(
                f"{lang}: mimetype dau tien, khong nen",
                names[0] == "mimetype"
                and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED,
            )
            ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
            dom = minidom.parseString(ncx)  # XML hop le
            labels = [t.firstChild.data for t in dom.getElementsByTagName("text")][1:]
            check(f"{lang}: 3 chuong trong muc luc", len(labels) == 3)
            check(f"{lang}: nhan chuong 1 = {c1}", labels[:1] == [c1])
            check(f"{lang}: nhan chuong 3 = {c3}", labels[2:3] == [c3])
            check(f"{lang}: khong con 'Chuong ' khong dau", "Chuong " not in ncx)
            body = "".join(
                z.read(n).decode("utf-8") for n in names if n.startswith("OEBPS/chapter-")
            )
            for n in names:
                if n.endswith(".xhtml"):
                    minidom.parseString(z.read(n))
            check(f"{lang}: tieu de trang dau = {p1}", f"<h2>{p1}</h2>" in body)
            check(f"{lang}: tieu de trang cuoi = {p23}", f"<h2>{p23}</h2>" in body)
            opf = z.read("OEBPS/content.opf").decode("utf-8")
            check(f"{lang}: dc:language = {lang}", f"<dc:language>{lang}</dc:language>" in opf)

check("vi-VN -> vi", _epub_labels("vi-VN")[0] == "Chương {n}")
check("zh_TW -> phon the", _epub_labels("zh_TW")[1] == "第{n}頁")
check("zh-Hant -> phon the", _epub_labels("zh-Hant")[1] == "第{n}頁")
check("None -> en", _epub_labels(None)[0] == "Chapter {n}")
check("FR hoa -> fr", _epub_labels("FR")[0] == "Chapitre {n}")

print(f"PASSED {PASS}/{PASS + FAIL}")
print("TONG", "OK" if FAIL == 0 else "FAIL")
sys.exit(1 if FAIL else 0)
