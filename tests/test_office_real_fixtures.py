"""FIXS-5 (29/11/2026): Office "kieu that" - textbox / hinh / bieu do / binh luan / SmartArt / truong.

Fixture tai tao duoc: tests/office_real_fixtures.py (XLSX viet XML tay nhu Excel; DOCX/PPTX dung python-docx/pptx
+ chen XML: wps+VML, SmartArt 5 phan, chart + workbook nhung, chu thich cuoi trang, TOC, PAGE/NUMPAGES...).
Goi ham THAT: app.office.translate_office voi config.DEFAULT_SETTINGS; so bang scripts/office_compare.py.

Ngoai "0 mat / 0 doi" (dem doi tuong, vi tri, cong thuc, gia tri, dinh dang o, khung XML), kiem VI TRI cua chu
so voi moc khong phai chu - loi THAT tim duoc tren cay truoc (before_tree), office_compare khong bat:
  D1 chan trang "Page {PAGE} of {NUMPAGES}": ca cau dich bi don vao run "Page " -> ket qua truong PAGE/NUMPAGES
     bi xoa, so "1"/"3" thanh chu TINH -> moi trang in "Trang 1 cua 3" + so trang that noi them.
  D2 tham chieu cheo PAGEREF giua cau, D3 muc luc (so trang PAGEREF bi keo ra khoi truong).
  D4 tham chieu chu thich cuoi trang giua cau -> dau chu thich bi day ra sau ca cau.
  D5 lien ket giua cau -> chu truoc lien ket bi day ra SAU lien ket (dao thu tu).
  X1/P1 ngat dong a:br trong khung chu Excel / PowerPoint -> chu sau ngat dong bi don len truoc, 2 dong dinh lien
     ("weekly.Call"); P1 truong so trang a:fld bi day ra cuoi.
Chay: python tests/test_office_real_fixtures.py   (FIXP_TREE=<cay khac> de chay tren cay cu)
"""
import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import hashlib  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402

from lxml import etree  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("FIXP_TREE") or os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
sys.path.insert(1, HERE)

import office_real_fixtures as FX  # noqa: E402

from app import config, office  # noqa: E402
from app import warn_i18n as W  # noqa: E402

PASSED, FAILS = 0, []
D = tempfile.mkdtemp(prefix="offreal_")
PFX = "Bản dịch "
NSW = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NSA = "http://schemas.openxmlformats.org/drawingml/2006/main"


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:700]}")


def guard(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        FAILS.append(name)
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")


class Tr:
    """Bo dich gia: moi DONG co chu -> 'Ban dich <dong>' (giu so, giu '\\n'). drop_nl: bo dich gop dong (nhu Google)."""
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def __init__(self, drop_nl=False, boom_after=None):
        self.drop_nl, self.boom_after, self.calls = drop_nl, boom_after, 0

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        self.calls += 1
        if self.boom_after is not None and self.calls > self.boom_after:
            raise Boom("dut giua chung")
        out = "\n".join(PFX + ln.strip() if re.search(r"[A-Za-z]", ln) else ln for ln in text.split("\n"))
        return out.replace("\n", " ") if self.drop_nl else out

    translate_paragraph = translate_text


class Boom(BaseException):
    """Mo phong dut giua chung (tat app / loi nghiem trong khong bat duoc)."""


def opts():
    # v1.6.8.1: suite nay kiem DUONG GHI BAN DICH (so tung the XML). Buoc tu kiem R4/R5 duoc kiem rieng, hai chieu, ca tren
    # chinh cac fixture nay: tests/test_v1681_fit.py (R1-R3).
    return dict(config.DEFAULT_SETTINGS, src_lang="en", dst_lang="vi", fit_selfcheck=False)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


FXP = FX.make_all(os.path.join(D, "src"))
OUT = {}


def run(ext, tr=None, tag=""):
    src = FXP[ext]
    dst = os.path.join(D, f"out{tag}{ext}")
    rep = office.translate_office(src, dst, tr or Tr(), opts())
    return dst, rep


def xml(path, part):
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read(part))


def ln(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def w_flat(p):
    """Doan DOCX -> chuoi moc theo thu tu: ('T', chu) / ('F', loai fldChar, instr) / ('R', ket qua truong) /
    ('FN',) / ('LINK', chu) - de kiem vi tri chu so voi truong / chu thich / lien ket."""
    out, stack = [], []

    def walk(el, in_link=False):
        for ch in el:
            n = ln(ch)
            if n == "hyperlink":
                out.append(("LINK<",))
                walk(ch, True)
                out.append(("LINK>",))
            elif n == "r":
                for c in ch:
                    m = ln(c)
                    if m == "fldChar":
                        t = c.get(f"{{{NSW}}}fldCharType")
                        if t == "begin":
                            stack.append({"instr": "", "sep": False})
                        elif t == "separate" and stack:
                            stack[-1]["sep"] = True
                        elif t == "end" and stack:
                            stack.pop()
                        out.append(("F", t))
                    elif m == "instrText" and stack:
                        stack[-1]["instr"] += c.text or ""
                    elif m == "t" and (c.text or ""):
                        kw = stack[-1]["instr"].split()[0] if stack and stack[-1]["instr"].split() else ""
                        if stack and stack[-1]["sep"] and kw in ("PAGE", "NUMPAGES", "PAGEREF"):
                            out.append(("R", kw, c.text))
                        else:
                            out.append(("T", c.text))
                    elif m in ("footnoteReference",):
                        out.append(("FN",))
                    elif m == "br":
                        out.append(("T", "\n"))
            elif n in ("fldSimple", "smartTag", "sdt", "sdtContent", "ins"):
                walk(ch, in_link)

    walk(p)
    return out


def merged(seq):
    """Gop cac ('T',..) lien nhau."""
    res = []
    for it in seq:
        if it[0] == "T" and res and res[-1][0] == "T":
            res[-1] = ("T", res[-1][1] + it[1])
        else:
            res.append(it)
    return res


def para_with(root, needle, tag=f"{{{NSW}}}p"):
    for p in root.iter(tag):
        if needle in "".join(p.itertext()):
            return p
    return None


# ----------------------------------------------------------------------------- DOCX
def c_docx():
    dst, rep = run(".docx")
    OUT[".docx"] = (dst, rep)
    ftr = next(n for n in zipfile.ZipFile(dst).namelist() if re.match(r"word/footer\d*\.xml$", n))
    p = para_with(xml(dst, ftr), "of") or para_with(xml(dst, ftr), PFX)
    seq = merged(w_flat(p))
    check("D1 chan trang: ket qua truong PAGE con '1', NUMPAGES con '3' (khong bi xoa)",
          ("R", "PAGE", "1") in seq and ("R", "NUMPAGES", "3") in seq, seq)
    texts = [s[1] for s in seq if s[0] == "T"]
    check("D1 chan trang: chu 'Page' dich nam TRUOC truong PAGE, ' of ' dich nam GIUA 2 truong, khong chen so tinh",
          len(texts) == 2 and texts[0].startswith(PFX + "Page") and "of" in texts[1] and PFX in texts[1]
          and not re.search(r"\d", "".join(texts)) and texts[0].endswith(" ") and texts[1].startswith(" ")
          and seq.index(("T", texts[0])) < seq.index(("R", "PAGE", "1")) < seq.index(("T", texts[1]))
          < seq.index(("R", "NUMPAGES", "3")), seq)
    body = xml(dst, "word/document.xml")
    px = para_with(body, "dosing table on page")
    seq = merged(w_flat(px))
    ts = [s[1] for s in seq if s[0] == "T" and s[1].strip()]
    check("D2 tham chieu cheo PAGEREF giua cau: so '2' con trong truong, chu truoc/sau dung cho",
          ("R", "PAGEREF", "2") in seq and len(ts) == 2 and "dosing table on page" in ts[0] and "for details" in ts[1]
          and not re.search(r"\d", "".join(ts)), seq)
    toc = [p for p in body.iter(f"{{{NSW}}}p") if p.find(f"{{{NSW}}}pPr/{{{NSW}}}pStyle[@{{{NSW}}}val='TOC1']") is not None]
    ok = len(toc) == 2
    det = []
    for p, (title, page) in zip(toc, (("Introduction to dosing", "1"), ("Dosing table", "2"))):
        seq = merged(w_flat(p))
        det.append(seq)
        ts = [s[1] for s in seq if s[0] == "T"]
        ok = ok and ("R", "PAGEREF", page) in seq and any(t.startswith(PFX + title) for t in ts) \
            and not any(re.search(r"\d", t) for t in ts)
    check("D3 muc luc: tieu de muc dich, so trang PAGEREF con trong truong (khong bi keo thanh chu tinh)", ok, det)
    pf = para_with(body, "penicillin")
    seq = merged(w_flat(pf))
    i = seq.index(("FN",)) if ("FN",) in seq else -1
    before = "".join(s[1] for s in seq[:i] if s[0] == "T")
    after = "".join(s[1] for s in seq[i + 1:] if s[0] == "T")
    check("D4 tham chieu chu thich giua cau: dau chu thich van ngay sau cau 1, cau 2 sau dau",
          i > 0 and "penicillin antibiotic" in before and "widely" not in before and "widely" in after
          and before.startswith(PFX), seq)
    pl = para_with(body, "national guideline")
    seq = merged(w_flat(pl))
    k0 = seq.index(("LINK<",)) if ("LINK<",) in seq else -1
    pre = "".join(s[1] for s in seq[:k0] if s[0] == "T")
    post = "".join(s[1] for s in seq[k0:] if s[0] == "T" and seq.index(s) > seq.index(("LINK>",)))
    check("D5 lien ket giua cau: 'Read the' dich TRUOC lien ket, 'before prescribing' dich SAU lien ket",
          k0 > 0 and "Read the" in pre and "before prescribing" in post and "prescribing" not in pre, seq)
    # khung chu: ban wps va ban VML (fallback) cung duoc dich, giong nhau
    tx = [("".join(p.itertext())) for p in body.iter(f"{{{NSW}}}p") if any(ln(a) == "txbxContent" for a in p.iterancestors())]
    check("D6 khung chu wps + VML fallback: 4 doan deu dich, 2 ban giong nhau",
          len(tx) == 4 and all(t.startswith(PFX) for t in tx) and tx[:2] == tx[2:], tx)
    _common(".docx", dst, rep, {"word/charts/chart1.xml": 3, "word/diagrams/data1.xml": 3, "word/diagrams/drawing1.xml": 3,
                                "word/comments.xml": 1, "word/footnotes.xml": 1})


# ----------------------------------------------------------------------------- XLSX
def c_xlsx():
    dst, rep = run(".xlsx")
    OUT[".xlsx"] = (dst, rep)
    dr = xml(dst, "xl/drawings/drawing1.xml")
    p = para_with(dr, "creatinine", f"{{{NSA}}}p")
    seq = []
    for ch in (p if p is not None else []):
        if ln(ch) == "r":
            seq.append("".join(ch.itertext()))
        elif ln(ch) == "br":
            seq.append("<BR>")
    s = "".join(seq)
    check("X1 khung chu Excel co ngat dong: dong 1 ('creatinine') TRUOC <BR>, dong 2 ('pharmacist') SAU <BR>",
          "<BR>" in s and "creatinine" in s.split("<BR>")[0] and "pharmacist" in s.split("<BR>")[1]
          and s.split("<BR>")[0].startswith(PFX) and s.split("<BR>")[1].startswith(PFX), s)
    _common(".xlsx", dst, rep, {"xl/drawings/drawing1.xml": 2, "xl/charts/chart1.xml": 3, "xl/comments1.xml": 2,
                                "xl/threadedComments/threadedComment1.xml": 2})
    # MINORFIX-C A3: dau/chan trang Excel DUOC DICH - chia tai ma &, ma &P/&N/&D/&"font" giu nguyen byte
    check("X2 dau/chan trang Excel: khong con canh bao 'chua ho tro' + canh bao co ban en/fr", not rep.get("hf_kept")
          and not any("đầu trang/chân trang Excel" in w for w in rep["warnings"])
          and all(not re.search(r"[ạảấầẩẫậắằẳẵặẹẻẽếềểễệ]", W.for_user(w, lg)) for w in rep["warnings"] for lg in ("en", "fr")),
          rep["warnings"])
    _hfe = xml(dst, "xl/worksheets/sheet1.xml").find(f"{{{FX.NS_S}}}headerFooter")
    _hfd = {ln(e): e.text for e in _hfe}
    check("X3 dau/chan trang Excel da dich, ma & y goc (&C&\"Calibri,Bold\" / &L &P &N &R &D)",
          _hfd.get("oddHeader") == '&C&"Calibri,Bold"' + PFX + "Ward report"
          and _hfd.get("oddFooter") == "&L" + PFX + "Page &P of &N&R" + PFX + "Printed &D", _hfd)
    S = f"{{{FX.NS_S}}}"
    si = [x for x in xml(dst, "xl/sharedStrings.xml").iter(S + "si") if x.find(S + "r") is not None][0]
    runs = [(r.find(S + "rPr/" + S + "b") is not None, r.findtext(S + "t") or "") for r in si.findall(S + "r")]
    pb = para_with(dr, "renal failure", f"{{{NSA}}}p")
    aruns = [(r.find(f"{{{NSA}}}rPr").get("b") == "1", r.findtext(f"{{{NSA}}}t") or "") for r in pb.findall(f"{{{NSA}}}r")]
    check("X4 o / khung chu bat dau bang tu dam: ban dich vao run CHIEM DA SO (khong dam ca cau)",
          runs == [(True, ""), (False, runs[1][1])] and runs[1][1].startswith(PFX)
          and aruns == [(True, ""), (False, aruns[1][1])] and "renal failure" in aruns[1][1], (runs, aruns))


# ----------------------------------------------------------------------------- PPTX
def c_pptx():
    dst, rep = run(".pptx")
    OUT[".pptx"] = (dst, rep)
    sl = xml(dst, "ppt/slides/slide1.xml")
    p = para_with(sl, "reassess", f"{{{NSA}}}p")
    seq = []
    for ch in (p if p is not None else []):
        if ln(ch) == "r":
            seq.append("".join(ch.itertext()))
        elif ln(ch) == "br":
            seq.append("<BR>")
        elif ln(ch) == "fld":
            seq.append("<FLD:" + "".join(ch.itertext()) + ">")
    s = "".join(seq)
    parts = s.split("<BR>")
    check("P1 khung chu PowerPoint: dong 1 ('Key point… fluids') TRUOC <BR>, dong 2 ('reassess') SAU <BR>",
          len(parts) == 2 and "Key point" in parts[0] and "fluids" in parts[0] and "reassess" in parts[1]
          and parts[0].startswith(PFX), s)
    check("P1 truong so trang chieu a:fld giu '1', nam sau '(slide' va truoc ')'",
          "<FLD:1>" in s and s.index("slide") < s.index("<FLD:1>") < s.rindex(")"), s)
    _common(".pptx", dst, rep, {"ppt/charts/chart": 3, "ppt/notesSlides/": 2, "ppt/comments/comment1.xml": 2})


def _units(path, prefix):
    n = tr = 0
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.startswith(prefix):
                continue
            root = etree.fromstring(z.read(name))
            for el in root.iter():
                if ln(el) in ("p", "si", "is", "text"):
                    t = "".join(x.text or "" for x in el.iter() if ln(x) in ("t", "text"))
                    if re.search(r"[A-Za-z]{3}", t):
                        n += 1
                        tr += PFX.strip() in t
    return n, tr


def _common(ext, dst, rep, units):
    src = FXP[ext]
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import office_compare as OC

    res = OC.compare(src, dst)
    bad = [c for c in res["counts"] if c["src"] != c["dst"]]
    check(f"{ext} office_compare: 0 mat / 0 doi ngoai chu (dem, vi tri, anh, khung XML, o Excel)",
          res["ok"], {k: res[k] for k in ("lost_parts", "skeleton_diff", "media_changed", "geo_changed", "cells")} | {"counts": bad})
    check(f"{ext} khong giu goc nham (ca file / tung phan)", not rep.get("dnh_kept_file") and not rep.get("dnh_kept_units"),
          (rep.get("dnh_lost"), rep.get("dnh_kept_units")))
    for prefix, want in units.items():
        n, tr = _units(dst, prefix)
        check(f"{ext} {prefix}: {want} don vi chu deu dich", n == want and tr == want, (n, tr))
    with zipfile.ZipFile(dst) as z:
        check(f"{ext} zip hop le (testzip)", z.testzip() is None)
        names = set(z.namelist())
        ct = etree.fromstring(z.read("[Content_Types].xml"))
        defaults = {e.get("Extension").lower() for e in ct if ln(e) == "Default"}
        overrides = {e.get("PartName").lstrip("/") for e in ct if ln(e) == "Override"}
        miss = [n for n in names if not n.endswith("/") and n != "[Content_Types].xml" and n not in overrides
                and n.rsplit(".", 1)[-1].lower() not in defaults]
        check(f"{ext} [Content_Types] phu moi phan", not miss and overrides <= names, (miss, overrides - names))
        broken = []
        for rel in [n for n in names if n.endswith(".rels")]:
            base = rel.replace("_rels/", "").rsplit(".rels", 1)[0]
            folder = base.rsplit("/", 1)[0] if "/" in base else ""
            for r in etree.fromstring(z.read(rel)):
                if r.get("TargetMode") == "External":
                    continue
                tgt = r.get("Target")
                path = tgt.lstrip("/") if tgt.startswith("/") else os.path.normpath(os.path.join(folder, tgt)).replace("\\", "/")
                if path not in names:
                    broken.append((rel, tgt))
        check(f"{ext} quan he .rels khong gay", not broken, broken)
    check(f"{ext} file goc khong bi ghi de", sha(src) == SRC_SHA[ext])
    check(f"{ext} khong de file tam .sdtmp", not [f for f in os.listdir(D) if ".sdtmp" in f])


SRC_SHA = {e: sha(p) for e, p in FXP.items()}


# ----------------------------------------------------------------------------- duong phu
def c_drop_newline():
    """Bo dich GOP dong (bo '\\n', nhu Google hay lam) -> van dung cho ngat dong (dich tung dong)."""
    for ext, part, needle, l1, l2 in ((".xlsx", "xl/drawings/drawing1.xml", "creatinine", "creatinine", "pharmacist"),
                                      (".pptx", "ppt/slides/slide1.xml", "reassess", "fluids", "reassess")):
        dst, _rep = run(ext, Tr(drop_nl=True), tag="_dropnl")
        p = para_with(xml(dst, part), needle, f"{{{NSA}}}p")
        s = "".join("<BR>" if ln(ch) == "br" else "".join(ch.itertext()) for ch in (p if p is not None else [])
                    if ln(ch) in ("r", "br"))
        check(f"R1 {ext} bo dich bo '\\n': moi dong van dung ben cua ngat dong",
              "<BR>" in s and l1 in s.split("<BR>")[0] and l2 in s.split("<BR>")[1] and l2 not in s.split("<BR>")[0], s)


def c_crash_midway():
    """Dut giua chung (BaseException) -> khong tao file dich hong, khong de file tam, file dich cu (neu co) nguyen."""
    for ext in (".docx", ".xlsx", ".pptx"):
        dst = os.path.join(D, f"crash{ext}")
        with open(dst, "wb") as fh:
            fh.write(b"OLD-OUTPUT")
        try:
            office.translate_office(FXP[ext], dst, Tr(boom_after=3), opts())
            raised = False
        except Boom:
            raised = True
        check(f"R2 {ext} dut giua chung: file dich cu nguyen, khong file tam, goc nguyen",
              raised and open(dst, "rb").read() == b"OLD-OUTPUT" and not [f for f in os.listdir(D) if ".sdtmp" in f]
              and sha(FXP[ext]) == SRC_SHA[ext])


def c_same_path():
    try:
        office.translate_office(FXP[".xlsx"], FXP[".xlsx"], Tr(), opts())
        ok = False
    except ValueError:
        ok = True
    check("R3 dich trung file goc -> tu choi, goc nguyen", ok and sha(FXP[".xlsx"]) == SRC_SHA[".xlsx"])


def c_libreoffice():
    """Neu may co LibreOffice: file dich mo + xuat PDF duoc (chu dich hien ra). Khong co -> bo qua (ghi ro)."""
    import shutil

    so = shutil.which("soffice")
    if not so or os.environ.get("FIXS_NO_LO"):
        print("[SKIP] LibreOffice khong co tren may - bo qua kiem mo file")
        return
    import fitz

    outd = os.path.join(D, "lo")
    for ext in (".docx", ".xlsx", ".pptx"):
        dst = OUT.get(ext, (None,))[0]
        if not dst:
            continue
        subprocess.run(["timeout", "240", so, "--headless", f"-env:UserInstallation=file://{D}/lo_profile", "--convert-to", "pdf",
                        "--outdir", os.path.join(outd, ext[1:]), dst], capture_output=True)
        pdf = os.path.join(outd, ext[1:], os.path.splitext(os.path.basename(dst))[0] + ".pdf")
        txt = "".join(pg.get_text() for pg in fitz.open(pdf)) if os.path.exists(pdf) else ""
        check(f"L {ext} LibreOffice mo duoc file dich, xuat PDF co chu dich", PFX.strip() in txt, (os.path.exists(pdf), txt[:200]))


for n, f in (("c_docx", c_docx), ("c_xlsx", c_xlsx), ("c_pptx", c_pptx), ("c_drop_newline", c_drop_newline),
             ("c_crash_midway", c_crash_midway), ("c_same_path", c_same_path), ("c_libreoffice", c_libreoffice)):
    guard(n, f)

TOTAL = PASSED + len(FAILS)
print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
