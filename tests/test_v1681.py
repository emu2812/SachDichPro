"""v1.6.8.1 hotfix: (1) thut le bang dau cach dau doan giu lai trong Word, (2) diem "1,5đ" giu goc
(khong doan đ = diem/dong) -> TO VANG (Word + Excel), (3) hop cho xac minh o che do Chi online khong
nhac nut "Dich offline ngay". Chay: python tests/test_v1681.py  (tu thu muc goc repo)."""
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import docx  # noqa: E402
from docx.enum.text import WD_COLOR_INDEX  # noqa: E402

from app import office  # noqa: E402

FAILS = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(info)) if info else ""))
    if not cond:
        FAILS.append(name)


class FakeTr:
    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return "EN " + text.strip()


def _opts():
    return {"src_lang": "vi", "dst_lang": "en", "glossary": {}, "specialty": "general"}


def t_docx():
    d = tempfile.mkdtemp()
    src, dst = os.path.join(d, "a.docx"), os.path.join(d, "a-en.docx")
    doc = docx.Document()
    doc.add_paragraph("     + Hoạt hóa bạch cầu ái kiềm:")
    doc.add_paragraph("\t- Bất hoạt virus")
    doc.add_paragraph("Chức năng nhận biết kháng nguyên")
    doc.add_paragraph("1,5đ")
    doc.add_paragraph("2026")
    doc.add_paragraph("6,0 điểm")
    doc.add_paragraph().add_run("(1.5 đ)").italic = True  # o02 Cau 4 (PC eye-read 10:3x): dang co dau cham + cach
    doc.save(src)
    office.translate_office(src, dst, FakeTr(), _opts())
    ps = docx.Document(dst).paragraphs
    t = [p.text for p in ps]
    check("docx space indent kept", t[0].startswith("     ") and "EN" in t[0], repr(t[0]))
    check("docx tab indent kept (old behaviour)", t[1].startswith("\t"), repr(t[1]))
    check("docx normal para translated, no lead", t[2].startswith("EN "), repr(t[2]))
    hl = [r.font.highlight_color for r in ps[3].runs]
    check("docx '1,5đ' kept original", t[3] == "1,5đ", repr(t[3]))
    check("docx '1,5đ' yellow", bool(hl) and all(h == WD_COLOR_INDEX.YELLOW for h in hl), hl)
    hl4 = [r.font.highlight_color for r in ps[4].runs]
    check("docx number-only '2026' NOT yellow", t[4] == "2026" and not any(hl4), (t[4], hl4))
    check("docx '6,0 điểm' translated", t[5].startswith("EN "), repr(t[5]))
    hl6 = [r.font.highlight_color for r in ps[6].runs]
    check("docx '(1.5 đ)' kept original", t[6] == "(1.5 đ)", repr(t[6]))
    check("docx '(1.5 đ)' yellow", bool(hl6) and all(h == WD_COLOR_INDEX.YELLOW for h in hl6), hl6)


def t_xlsx():
    import openpyxl
    d = tempfile.mkdtemp()
    src, dst = os.path.join(d, "b.xlsx"), os.path.join(d, "b-en.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Bất hoạt virus"
    ws["B1"] = "1,5đ"
    ws["C1"] = "2026"
    ws["D1"] = 12
    ws["E1"] = "(1.5 đ)"
    wb.save(src)
    office.translate_office(src, dst, FakeTr(), _opts())
    ws2 = openpyxl.load_workbook(dst).active
    check("xlsx A1 translated", str(ws2["A1"].value).startswith("EN "), ws2["A1"].value)
    check("xlsx B1 kept original", ws2["B1"].value == "1,5đ", ws2["B1"].value)
    check("xlsx E1 '(1.5 đ)' kept original", ws2["E1"].value == "(1.5 đ)", ws2["E1"].value)
    with zipfile.ZipFile(dst) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    import re
    cf = re.findall(r'<conditionalFormatting[^>]*sqref="([^"]+)"', sheet)
    refs = " ".join(cf).split()
    check("xlsx B1 yellow (conditional format)", "B1" in refs, cf)
    check("xlsx E1 '(1.5 đ)' yellow", "E1" in refs, cf)
    check("xlsx C1/D1/A1 not yellow", not ({"A1", "C1", "D1"} & set(refs)), cf)


def t_i18n():
    from app import i18n
    vi = i18n.STRINGS["vi"]
    check("vi online body exists", "browser_wait_body_online" in vi)
    check("vi online body has no offline button", "offline" not in vi.get("browser_wait_body_online", "offline").lower())
    check("vi online body mentions Để sau", "Để sau" in vi.get("browser_wait_body_online", ""))
    for lg, bad in (("en", "offline"), ("fr", "hors ligne")):
        s = i18n.STRINGS[lg].get("browser_wait_body_online", bad)
        check(lg + " online body has no offline button", bad not in s.lower())
    src = open(os.path.join(os.path.dirname(office.__file__), "gui.py"), encoding="utf-8").read()
    check("gui picks online body when online-only",
          '_bk = "browser_wait_body_online"' in src and "self._online_only()" in src)
    check("normal body still mentions offline button (mode N3)", "Dịch offline ngay" in vi["browser_wait_body"])


if __name__ == "__main__":
    for f in (t_docx, t_xlsx, t_i18n):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            check(f.__name__ + " ran", False, repr(e))
    print("TOTAL FAILS", len(FAILS))
    sys.exit(1 if FAILS else 0)
