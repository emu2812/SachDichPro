"""v1.6.8.1 tu kiem (app/office_fit.py, docs/QUY_TAC_DICH_vi.md R4/R5/R7) - hai chieu:
 X1 Excel: o khong Wrap, o ben phai co chu, ban dich dai hon -> "Shrink to fit" (chi o do), ghi Can soat.
 X2 Excel: o Wrap trong dong cao CO DINH, ban dich can nhieu dong -> chieu cao dong tang.
 X3 Excel: o ngan, ban dich van vua -> KHONG doi gi (khong bao nham).
 P1 PowerPoint: khung chu co dinh, ban dich tran khung -> normAutofit fontScale < 100%.
 P2 PowerPoint: ban dich ngan -> khong doi.
 F1 Word: font thieu dau tieng Viet (Georgia tren Windows / font thu nghiem tren may khac) -> run doi sang
    font co du dau + to vang + Can soat. F2: font du dau -> khong doi.
Chay: python tests/test_v1681_fit.py [--old]  (--old: chay voi fit_selfcheck=False de chung minh test bat loi)"""
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import office  # noqa: E402

OLD = "--old" in sys.argv


def _dir():
    """FIT_OUT=<thu muc>: giu file ra de mo bang Word/Excel/PowerPoint that (kiem bang mat)."""
    o = os.environ.get("FIT_OUT")
    if o:
        o = os.path.join(o, "old" if OLD else "new")
        os.makedirs(o, exist_ok=True)
        return o
    return tempfile.mkdtemp()
FAILS = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(info)) if info else ""))
    if not cond:
        FAILS.append(name)


class LongTr:
    """Ban dich dai gap ~3 lan (mo phong vi->en dai hon)."""

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        t = text.strip()
        if t.startswith("Ngắn") or t.startswith("Short"):
            return "OK " + t
        if dst == "vi":
            return "Bản dịch tiếng Việt có dấu đầy đủ: ưu tiên điều trị sớm và đánh giá lại mỗi giờ " + t
        return ("Translated text that is clearly much longer than the original source sentence " + t + " ") * 2


def _opts(src="vi", dst="en"):
    o = {"src_lang": src, "dst_lang": dst, "glossary": {}, "specialty": "general"}
    if OLD:
        o["fit_selfcheck"] = False
    return o


def t_xlsx():
    import openpyxl
    from openpyxl.styles import Alignment

    d = _dir()
    src, dst = os.path.join(d, "f.xlsx"), os.path.join(d, "f-en.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 10
    ws["A1"] = "Bất hoạt virus"  # khong wrap, B1 co chu -> se bi che
    ws["B1"] = "x"
    ws["A2"] = "Hoạt hóa bổ thể"  # wrap, dong cao co dinh 15
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 15
    ws["A3"] = "Ngắn"  # ban dich ngan -> vua
    ws["B3"] = "y"
    wb.save(src)
    rep = office.translate_office(src, dst, LongTr(), _opts())
    wb2 = openpyxl.load_workbook(dst)
    w2 = wb2.active
    check("X1 A1 shrink_to_fit", bool(w2["A1"].alignment.shrink_to_fit), w2["A1"].alignment.shrink_to_fit)
    check("X1 B1 style untouched", not w2["B1"].alignment.shrink_to_fit)
    h = w2.row_dimensions[2].height
    check("X2 row 2 height raised", h is not None and h > 15 * 1.5, h)
    check("X3 A3 unchanged", not w2["A3"].alignment.shrink_to_fit and (w2.row_dimensions[3].height in (None, 15)))
    notes = " | ".join((rep or {}).get("warnings") or [])
    check("X note in report (Can soat)", "Thu nhỏ cho vừa ô" in notes and "chiều cao dòng" in notes, notes[:200])


def _pptx(path, texts, autogrow=()):
    from pptx import Presentation
    from pptx.util import Emu, Pt

    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for i, t in enumerate(texts):
        tb = s.shapes.add_textbox(Emu(457200), Emu(457200 + i * 1600000), Emu(3000000), Emu(800000))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.text = t
        tf.paragraphs[0].runs[0].font.size = Pt(18)
        bp = tf._txBody.find("{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr")
        for c in list(bp):
            bp.remove(c)
        if i in autogrow:  # khung TU GIAN theo chu (spAutoFit): PowerPoint tu lo -> tu kiem khong duoc doi
            from lxml import etree

            etree.SubElement(bp, "{http://schemas.openxmlformats.org/drawingml/2006/main}spAutoFit")
    p.save(path)


def t_pptx():
    d = _dir()
    src, dst = os.path.join(d, "s.pptx"), os.path.join(d, "s-en.pptx")
    _pptx(src, ["Cho kháng sinh trong vòng một giờ", "Ngắn", "Theo dõi mạch huyết áp mỗi giờ"], autogrow=(2,))
    rep = office.translate_office(src, dst, LongTr(), _opts())
    with zipfile.ZipFile(dst) as z:
        x = z.read("ppt/slides/slide1.xml").decode("utf-8")
    import re

    fs = re.findall(r'<a:normAutofit[^>]*fontScale="(\d+)"', x)
    check("P1 overflowing box gets normAutofit fontScale", len(fs) == 1 and int(fs[0]) < 100000, fs)
    check("P2 short box untouched", x.count("normAutofit") == 1, x.count("normAutofit"))
    check("P3 auto-grow (spAutoFit) box kept as is", x.count("spAutoFit") == 1, x.count("spAutoFit"))
    notes = " | ".join((rep or {}).get("warnings") or [])
    check("P note in report", "thu nhỏ chữ cho vừa khung" in notes, notes[:200])


def _font_setup():
    """Georgia (Windows that) thieu u/o co dau; may khac: font thu nghiem cat con ASCII."""
    if os.name == "nt":
        from app import office_fit as F

        if F.font_file("Georgia") and F.font_file("Times New Roman"):
            return "Georgia"
        return None
    try:
        from fontTools import subset
    except ImportError:
        return None
    base = os.environ.get("TEST_TIMES_TTF", os.path.expanduser("~/workspace/winfonts/times.ttf"))
    if not os.path.exists(base):
        return None
    d = tempfile.mkdtemp()
    out = os.path.join(d, "noviet.ttf")
    subset.main([base, "--unicodes=U+0020-007E", "--output-file=" + out])
    os.environ["SACHDICH_FONT_MAP"] = f"NoViet Serif={out};Times New Roman={base}"
    return "NoViet Serif"


def t_docx_font():
    import docx

    fname = _font_setup()
    if not fname:
        print("SKIP F1/F2: khong co font de thu")
        return
    d = _dir()
    src, dst = os.path.join(d, "g.docx"), os.path.join(d, "g-vi.docx")
    doc = docx.Document()
    r = doc.add_paragraph().add_run("Start fluids early and reassess every hour.")
    r.font.name = fname
    r2 = doc.add_paragraph().add_run("Give antibiotics within one hour.")
    r2.font.name = "Times New Roman"
    doc.save(src)
    rep = office.translate_office(src, dst, LongTr(), _opts("en", "vi"))
    out = docx.Document(dst)
    p0, p1 = out.paragraphs[0], out.paragraphs[1]
    f0 = {r.font.name for r in p0.runs if r.text.strip()}
    hl0 = [r.font.highlight_color for r in p0.runs if r.text.strip()]
    check("F1 run moved off font lacking Vietnamese", f0 and fname not in f0, f0)
    check("F1 yellow", hl0 and all(h is not None for h in hl0), hl0)
    f1 = {r.font.name for r in p1.runs if r.text.strip()}
    hl1 = [r.font.highlight_color for r in p1.runs if r.text.strip()]
    check("F2 good font untouched", f1 == {"Times New Roman"} and not any(hl1), (f1, hl1))
    notes = " | ".join((rep or {}).get("warnings") or [])
    check("F note in report", "thiếu chữ có dấu" in notes, notes[:200])


def t_xlsx_font():
    import openpyxl
    from openpyxl.styles import Font

    fname = _font_setup()
    if not fname:
        print("SKIP X4/X5: khong co font de thu")
        return
    d = _dir()
    src, dst = os.path.join(d, "xf.xlsx"), os.path.join(d, "xf-vi.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 60
    ws["A1"] = "Give fluids early"
    ws["A1"].font = Font(name=fname, size=11)
    ws["B1"] = "Give antibiotics"
    ws["B1"].font = Font(name="Times New Roman", size=11)
    wb.save(src)
    rep = office.translate_office(src, dst, LongTr(), _opts("en", "vi"))
    w2 = openpyxl.load_workbook(dst).active
    check("X4 xlsx cell moved off font lacking Vietnamese", w2["A1"].font.name != fname, w2["A1"].font.name)
    cf = [str(r.sqref) for r in w2.conditional_formatting]
    check("X4 xlsx cell yellow (conditional format)", any("A1" in c for c in cf), cf)
    check("X5 good-font cell untouched", w2["B1"].font.name == "Times New Roman" and not any("B1" in c for c in cf),
          (w2["B1"].font.name, cf))


def _tamper(path, part, fn, out):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        data = {i.filename: z.read(i.filename) for i in infos}
    data[part] = fn(data[part].decode("utf-8")).encode("utf-8")
    with zipfile.ZipFile(out, "w") as zo:
        for i in infos:
            zo.writestr(i, data[i.filename], compress_type=i.compress_type)
    return out


class MidTr:
    """Ban dich dai hon vua phai (thu nho con >= 50% -> khong to vang: chi con thay doi cua tu kiem)."""

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return {"Bất hoạt virus": "Virus inactivation step", "Hoạt hóa bổ thể": "Complement activation pathway"}.get(
            text.strip(), text)


def t_compare_bothways():
    """C1-C6: bo so sanh do-no-harm (scripts/office_compare + app._office_skeleton_diff/_office_lost) CHAP NHAN dung cac
    thay doi cua tu kiem, nhung VAN BAO moi thay doi khac (sua kieu o khac / giam chieu cao dong / doi thuoc tinh khung)."""
    import re

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import office_compare as OC
    import openpyxl
    from openpyxl.styles import Alignment

    d = _dir()
    src, dst = os.path.join(d, "c.xlsx"), os.path.join(d, "c-en.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 18
    ws["A1"] = "Bất hoạt virus"
    ws["B1"] = "x"
    ws["A2"] = "Hoạt hóa bổ thể"
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 15
    wb.save(src)
    office.translate_office(src, dst, MidTr(), _opts())
    r = OC.compare(src, dst)
    check("C1 office_compare: fit changes present and accepted", r["ok"] and r.get("fit_changes", 0) > 0,
          (r["ok"], r.get("fit_changes"), r["skeleton_diff"], r["cells"]))
    check("C2 app do-no-harm accepts fit changes", office._office_lost(src, dst) == [] and
          office._office_skeleton_diff(src, dst) == [], (office._office_lost(src, dst),
                                                         office._office_skeleton_diff(src, dst)))
    # bad 1: chieu cao dong 2 GIAM (khong phai thay doi cua tu kiem)
    b1 = _tamper(dst, "xl/worksheets/sheet1.xml", lambda x: re.sub(r'(<row r="2"[^>]*?ht=")[0-9.]+', r"\g<1>5", x),
                 os.path.join(d, "bad1.xlsx"))
    check("C3 lowered row height still caught", not OC.compare(src, b1)["ok"] and bool(
        office._office_skeleton_diff(src, b1) or office._office_lost(src, b1)))
    # bad 2: kieu o moi (cua tu kiem) bi doi them nen (fillId) -> khong con la ban sao hop le
    def _fill(x):
        i = x.rfind("<xf ")
        return x[:i] + x[i:].replace('fillId="0"', 'fillId="1"', 1)
    b2 = _tamper(dst, "xl/styles.xml", _fill, os.path.join(d, "bad2.xlsx"))
    check("C4 extra style change in a cloned style still caught", not OC.compare(src, b2)["ok"] and bool(
        office._office_skeleton_diff(src, b2)))
    # pptx
    ps, pd = os.path.join(d, "c.pptx"), os.path.join(d, "c-en.pptx")
    _pptx(ps, ["Cho kháng sinh trong vòng một giờ", "Ngắn"])
    office.translate_office(ps, pd, LongTr(), _opts())
    r = OC.compare(ps, pd)
    check("C5 pptx normAutofit accepted", r["ok"] and r.get("fit_changes", 0) > 0, (r.get("fit_changes"),
                                                                                    r["skeleton_diff"]))
    b3 = _tamper(pd, "ppt/slides/slide1.xml", lambda x: x.replace('<a:bodyPr', '<a:bodyPr anchor="ctr"', 1),
                 os.path.join(d, "bad3.pptx"))
    check("C6 other bodyPr change still caught", not OC.compare(ps, b3)["ok"] and bool(
        office._office_skeleton_diff(ps, b3)))


def _strip_app_yellow(src, path, out):
    """Bo DUNG quy tac to vang cua app (conditionalFormatting TRUE -> dxf nen vang them o cuoi) - de so phan con lai."""
    import re

    with zipfile.ZipFile(src) as z:
        s_st = z.read("xl/styles.xml").decode("utf-8") if "xl/styles.xml" in z.namelist() else ""
    n_src = len(re.findall(r"<dxf>|<dxf ", s_st.split("<dxfs", 1)[1].split("</dxfs>", 1)[0])) if "<dxfs" in s_st else 0

    def _sheet(x):
        def keep(m):
            ids = [int(i) for i in re.findall(r'dxfId="(\d+)"', m.group(0))]
            return "" if ids and all(i >= n_src for i in ids) and "<formula>TRUE</formula>" in m.group(0) else m.group(0)
        return re.sub(r"<conditionalFormatting\b.*?</conditionalFormatting>", keep, x, flags=re.S)

    def _styles(x):
        if "<dxfs" not in x:
            return x
        head, rest = x.split("<dxfs", 1)
        body, tail = rest.split("</dxfs>", 1)
        items = re.findall(r"<dxf>.*?</dxf>|<dxf/>", body, flags=re.S)
        if n_src == 0 and "<dxfs" not in s_st:
            return head + tail
        attrs, _ = body.split(">", 1)
        return head + "<dxfs" + re.sub(r'count="\d+"', 'count="%d"' % n_src, attrs) + ">" + "".join(items[:n_src]) \
            + "</dxfs>" + tail

    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        data = {i.filename: z.read(i.filename) for i in infos}
    for n in data:
        if re.match(r"xl/worksheets/sheet\d+\.xml$", n):
            data[n] = _sheet(data[n].decode("utf-8")).encode("utf-8")
    if "xl/styles.xml" in data:
        data["xl/styles.xml"] = _styles(data["xl/styles.xml"].decode("utf-8")).encode("utf-8")
    with zipfile.ZipFile(out, "w") as zo:
        for i in infos:
            zo.writestr(i, data[i.filename], compress_type=i.compress_type)
    return out


def t_rich_fixtures():
    """R1-R4: tu kiem BAT tren cac fixture giau doi tuong (tests/office_real_fixtures.py: bieu do, SmartArt, binh luan,
    khung chu, hinh ve, dau/chan trang...). Ban dich gia 'Ban dich: ...' dai hon -> tu kiem thu nho / to vang.
    R1 tu kiem khong loi; R2 0 mat doi tuong; R3 bo DUNG thay doi tu kiem + quy tac to vang cua app -> giong goc ngoai
    vung chu (office_compare ok); R4 (chieu nguoc) KHONG bo thay doi tu kiem -> office_compare BAO (thay doi co that)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import office_compare as OC
    import office_real_fixtures as RF

    class Pfx:
        def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
            return "Bản dịch: " + text

    d = _dir()
    any_fit = False
    for ext, mk in ((".xlsx", RF.make_xlsx), (".docx", RF.make_docx), (".pptx", RF.make_pptx)):
        src, dst = os.path.join(d, "rich" + ext), os.path.join(d, "rich-vi" + ext)
        mk(src)
        rep = office.translate_office(src, dst, Pfx(), _opts("en", "vi"))
        w = (rep or {}).get("warnings") or []
        check(f"R1 {ext} self-check ran without error", not any("Không tự kiểm được" in x for x in w), w)
        check(f"R2 {ext} 0 objects lost", office._office_lost(src, dst) == [], office._office_lost(src, dst))
        cmp_path = _strip_app_yellow(src, dst, os.path.join(d, "rich-cmp" + ext)) if ext == ".xlsx" else dst
        r = OC.compare(src, cmp_path)
        check(f"R3 {ext} same as original outside text (fit + app yellow removed)", r["ok"] and not
              office._office_skeleton_diff(src, cmp_path),
              {k: r[k] for k in ("skeleton_diff", "cells", "lost_parts")} | {"fit": r.get("fit_changes")})
        if r.get("fit_changes"):
            any_fit = True
            r0 = OC.compare(src, cmp_path, allow_fit=False)
            check(f"R4 {ext} without fit-revert the change IS reported", not r0["ok"], r0["skeleton_diff"])
    if not OLD:
        check("R4 fixtures really exercised the self-check", any_fit)


if __name__ == "__main__":
    for f in (t_xlsx, t_pptx, t_docx_font, t_xlsx_font, t_compare_bothways, t_rich_fixtures):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f.__name__ + " ran", False, repr(e))
    print("TOTAL FAILS", len(FAILS))
    sys.exit(1 if FAILS else 0)
