"""MINORFIX-C A8: canh bao giu goc vi MAT SO (E-NUM-BLOCK) phai NEU RO so bi mat (vi/en/fr).

Duong that: translate_pdf_layout (xuat bo cuc) voi bo dich gia lam mat '500' -> chot do-no-harm
giu goc khoi do -> canh bao "Trang 1: ... GIU NGUYEN BAN GOC ..." -> warn_i18n.for_user vi/en/fr
phai chua '500'. Ban cu: chi noi "mat hoac lech so lieu" (khong noi so nao).
Chay: python tests/test_minorc_pdf_a8.py
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402, F401, I001

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz  # noqa: E402

from app import warn_i18n as W  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

PASS = FAIL = 0


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS", name)
    else:
        FAIL += 1
        print("  FAIL", name, info)


class MapTranslator:
    def __init__(self, mapping):
        self.mapping = mapping

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.mapping.get(text.strip(), "[VI] " + text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "a8.pdf")
d = fitz.open()
p = d.new_page(width=595, height=842)
p.insert_text((40, 80), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
p.insert_text((40, 110), "Take 500 mg of medicine twice daily.", fontsize=11, fontname="helv")
d.save(src)
d.close()
out = os.path.join(tmp, "a8-vi.pdf")
rep = translate_pdf_layout(src, out, MapTranslator({
    "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
    "Take 500 mg of medicine twice daily.": "Uống mg thuốc hai lần mỗi ngày.",
}), {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200})
txt = fitz.open(out)[0].get_text("text")
ws = [w for w in rep.get("warnings", []) if "GIỮ NGUYÊN BẢN GỐC" in w]
print("warnings kept:", ws)
check("khoi mat so giu goc (500 con tren file dich)", "500" in txt and "Take 500 mg" in txt, txt[:120])
check("co canh bao giu goc vi so lieu", bool(ws) and any("số liệu" in w for w in ws), str(rep.get("warnings"))[:300])
for lg in ("vi", "en", "fr"):
    us = [W.for_user(w, lg) for w in ws]
    check(f"canh bao cho nguoi dung ({lg}) neu ro so bi mat '500'", any("500" in u for u in us), str(us)[:300])
    if lg != "vi":
        check(f"canh bao ({lg}) da dich (khong con chu tieng Viet co dau)",
              us and not any(ch in u for u in us for ch in "ữệịảốạ"), str(us)[:300])
# mau moi co du 3 ngon ngu + render vong
t = W.TEMPLATES.get("pt_dnh_why_number_n") or {}
check("mau pt_dnh_why_number_n co vi/en/fr", all("{nums}" in (t.get(lg) or "") for lg in ("vi", "en", "fr")))
print(f"TOTAL {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
