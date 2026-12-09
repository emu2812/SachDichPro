"""v1.6.8.1 (USER 2026-12-07 06:28/06:41, docs/QUY_TAC_DICH_vi.md R4 + R5 + R7): TU KIEM file Word/Excel/
PowerPoint SAU khi ghi ban dich, ngay trong app (khong chi trong dau nguoi lam):

R4 (do dai): ban dich DAI hon khong duoc bi CAT / CHE / TRAN.
  - Excel: o KHONG bat "Wrap Text" ma ban dich dai hon cot (va o ben phai co chu -> bi che) trong khi ban goc
    van vua -> bat "Shrink to fit" cho dung o do (kieu o rieng, khong doi o khac). Thu nho < 50% -> to vang.
    O co "Wrap Text" o dong DAT CUNG chieu cao (customHeight) ma ban dich can nhieu dong hon -> nang chieu cao
    dong (chi tang, khong giam). O gop nhieu dong -> to vang (khong tu doi).
  - PowerPoint: khung chu ma ban dich (uoc luong) tran khoi khung trong khi ban goc vua -> <a:normAutofit
    fontScale=...> (PowerPoint ve chu nho lai dung ti le do); can < 50% -> giu 50% + to vang.
  - Word: chu chay tu do (Word tu xuong dong, doan duoi tu day len) - khong can sua.
R5 (font): moi ky tu GHI VAO phai co trong font duoc gan (kiem bang chinh file font tren may). Font thieu
  dau tieng Viet (vd Georgia, Trebuchet MS, Book Antiqua, Comic Sans MS) -> doi run/o do sang font co du dau
  (Times New Roman neu font goc co chan, Arial neu khong) + to vang + ghi Can soat. Khong tim thay file font
  tren may -> khong doan, khong doi.
R7: moi lan tu sua / khong sua duoc deu ghi vao report["warnings"] + to vang - KHONG BAO GIO im lang.

Do-no-harm: moi thay doi ghi vao file tam; file tam phai mo duoc va khong mat doi tuong nao so voi goc,
neu khong -> giu nguyen file truoc khi tu kiem + ghi canh bao. Uoc luong do rong la THO (khong co bo dung
trang cua Office) -> chi hanh dong khi ban goc VUA ma ban dich VUOT ro (>= 8%), tranh bao nham.
"""
import math
import os
import re
import zipfile

NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
W, A, P, S = "{%s}" % NS_W, "{%s}" % NS_A, "{%s}" % NS_P, "{%s}" % NS_S

MARGIN = 1.08  # vuot >= 8% moi tinh la tran (uoc luong tho)
MARGIN_ROUGH = 1.3  # khong co file font (khong do that duoc) -> chi hanh dong khi vuot rat ro
MIN_SCALE = 0.5
SERIF_HINT = re.compile(r"times|serif|roman|garamond|georgia|book|cambria|antiqua|palatino|century|bodoni|minion",
                        re.I)

# ---------------------------------------------------------------- do rong ky tu (don vi: em)
_NARROW = set("iljtfI.,;:!|'()[]{} r")
_WIDE = set("mwMWOQGDHNU@%&")


def _font_obj(name):
    p = font_file(name) if name else None
    if not p or not os.path.exists(p):
        return None
    f = _FONT_CACHE.get(p)
    if f is None:
        try:
            import fitz

            f = fitz.Font(fontfile=p)
        except Exception:  # noqa: BLE001
            return None
        _FONT_CACHE[p] = f
    return f


def text_em(s, font=None):
    """Do rong (em) cua 1 dong chu: do THAT bang file font tren may neu co (Windows: Calibri, Times...),
    khong co file font -> uoc luong tho (font thuong kieu Calibri/Arial/Times)."""
    f = _font_obj(font) if font else None
    if f is not None:
        try:
            return float(f.text_length(s, fontsize=1.0))
        except Exception:  # noqa: BLE001
            pass
    w = 0.0
    for ch in s:
        if ch in _NARROW:
            w += 0.30
        elif ch in _WIDE:
            w += 0.85
        elif ch.isupper() or ch.isdigit():
            w += 0.62
        elif ord(ch) > 0x2E7F:  # CJK...
            w += 1.0
        else:
            w += 0.52
    return w


def wrap_lines(text, width_em, font=None):
    """So dong khi tu xuong dong theo tu trong be rong width_em."""
    if width_em <= 0:
        return 10 ** 6
    n = 0
    for para in (text or "").split("\n"):
        words, cur, lines = para.split(" "), 0.0, 1
        for wd in words:
            ww = text_em(wd, font)
            add = ww if cur == 0 else ww + text_em(" ", font)
            if cur > 0 and cur + add > width_em:
                lines += 1 + int(ww // width_em)
                cur = ww % width_em if ww > width_em else ww
            else:
                if cur == 0 and ww > width_em:
                    lines += int(ww // width_em)
                    cur = ww % width_em
                else:
                    cur += add
        n += lines
    return n


# ---------------------------------------------------------------- font tren may
_FONT_MAP = None
_FONT_CACHE = {}


def _windows_font_map():
    out = {}
    try:
        import winreg
    except ImportError:
        return out
    fdir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for hive, key, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts", fdir),
                            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts",
                             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"))):
        try:
            k = winreg.OpenKey(hive, key)
        except OSError:
            continue
        i = 0
        while True:
            try:
                n, v, _t = winreg.EnumValue(k, i)
            except OSError:
                break
            i += 1
            p = v if os.path.isabs(str(v)) else os.path.join(base, str(v))
            nm = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", str(n))
            for one in nm.split("&"):
                one = one.strip().lower()
                if one and one not in out:
                    out[one] = p
    return out


def font_file(name):
    """Duong dan file font (ban thuong) theo ten font Office; None neu may khong co (khong doan)."""
    global _FONT_MAP
    if not name:
        return None
    env = os.environ.get("SACHDICH_FONT_MAP")  # test: "Ten=duong_dan;Ten2=..."
    if env:
        for item in env.split(";"):
            if "=" in item:
                k, v = item.split("=", 1)
                if k.strip().lower() == name.strip().lower():
                    return v.strip()
    if _FONT_MAP is None:
        _FONT_MAP = _windows_font_map()
    return _FONT_MAP.get(name.strip().lower())


def missing_glyphs(name, chars):
    """Tap ky tu KHONG co trong font `name`; None neu khong tim duoc file font (khong ket luan)."""
    p = font_file(name)
    if not p or not os.path.exists(p):
        return None
    f = _FONT_CACHE.get(p)
    if f is None:
        try:
            import fitz

            f = fitz.Font(fontfile=p)
        except Exception:  # noqa: BLE001
            return None
        _FONT_CACHE[p] = f
    out = set()
    for ch in chars:
        if ch.isspace() or ord(ch) < 0x21:
            continue
        try:
            if not f.has_glyph(ord(ch)):
                out.add(ch)
        except Exception:  # noqa: BLE001
            return None
    return out


def fallback_font(name, chars):
    """Font thay the co du ky tu: giu kieu co chan / khong chan cua font goc."""
    order = ["Times New Roman", "Cambria", "Arial", "Calibri", "Segoe UI"] if SERIF_HINT.search(name or "") else \
        ["Arial", "Calibri", "Segoe UI", "Times New Roman"]
    for cand in order:
        m = missing_glyphs(cand, chars)
        if m is not None and not m:
            return cand
    return None


def _wm(key, **kw):
    try:
        from .warn_i18n import wmsg
    except ImportError:  # pragma: no cover
        from app.warn_i18n import wmsg
    return wmsg(key, **kw)


def _note(report, msg):
    """Ghi chu Can soat: gom vao report["_fit_pending"]; selfcheck() chi dua vao warnings khi file da ghi xong."""
    report.setdefault("_fit_pending", []).append(msg)


def _commit_notes(report, ok):
    pend = report.pop("_fit_pending", []) or []
    marks = int(report.pop("_fit_marks", 0) or 0)
    if ok:
        report.setdefault("warnings", []).extend(pend)
        report["fit_notes"] = list(report.get("fit_notes") or []) + pend
        report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + marks


# ---------------------------------------------------------------- WORD: R4 ban dich NGAN hon (1.6.8.2 N5)
# Word tu don chu trong doan chay (khong the co khoang trong do chu ngan hon); khoang trong LA chi co the do app tao ra:
# (a) doan goc CO CHU ma ban dich thanh doan RONG (dong trang, va la mat chu); (b) doan dich co NHIEU ngat dong
# (w:br / w:cr) hon doan goc (dong trang chen them). Kiem DUNG 2 dieu do tren XML, so tung doan goc <-> doan dich:
# ghep theo w14:paraId (Word luon ghi, duy nhat) neu doan goc nao cung co; khong co -> theo thu tu khi so doan bang
# nhau; khong ghep chac duoc -> KHONG ket luan (ghi report["gap_check"] = "skip"), khong doan.
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W14_PARAID = "{http://schemas.microsoft.com/office/word/2010/wordml}paraId"
_GAP_PARTS = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")


def _docx_paras(xml):
    from lxml import etree

    root = etree.fromstring(xml)
    out = []
    for p in root.iter("{%s}p" % _W_NS):
        t = "".join(x.text or "" for x in p.iter("{%s}t" % _W_NS))
        brs = sum(1 for x in p.iter() if x.tag in ("{%s}br" % _W_NS, "{%s}cr" % _W_NS)
                  and x.get("{%s}type" % _W_NS) not in ("page", "column"))
        out.append((p.get(_W14_PARAID), t, brs))
    return out


def _docx_gap_check(data, src_data, report):
    """Tra so cho trong do app (dong thoi ghi Can soat). Loi phan tich -> khong ket luan (khong bao gia)."""
    empty, extra_br, skipped = [], [], []
    for name in sorted(data):
        if not _GAP_PARTS.match(name) or name not in src_data or data[name] == src_data[name]:
            continue
        try:
            sp, dp = _docx_paras(src_data[name]), _docx_paras(data[name])
        except Exception:  # noqa: BLE001
            skipped.append(name)
            continue
        ids = [x[0] for x in sp]
        if ids and all(ids) and len(set(ids)) == len(ids):
            dmap = {}
            for x in dp:
                if x[0]:
                    dmap.setdefault(x[0], x)
            pairs = [(a, dmap.get(a[0])) for a in sp]
        elif len(sp) == len(dp):
            pairs = list(zip(sp, dp))
        else:
            skipped.append(name)
            continue
        for a, b in pairs:
            if b is None:
                continue  # doan bi xoa = viec cua chot "khong mat doi tuong" (_office_lost), khong phai o day
            if re.search(r"\w", a[1]) and not b[1].strip():
                empty.append(a[1].strip()[:60])
            elif b[2] > a[2] and b[1].strip():
                extra_br.append(b[1].strip()[:60])
    report["gap_check"] = {"empty": len(empty), "extra_br": len(extra_br), "skip": skipped}
    if empty:
        _note(report, _wm("fit_docx_gap_empty", n=len(empty), x=" | ".join(empty[:3])))
    if extra_br:
        _note(report, _wm("fit_docx_gap_br", n=len(extra_br), x=" | ".join(extra_br[:3])))
    return len(empty) + len(extra_br)


# ---------------------------------------------------------------- WORD: R5 font
def _docx_theme_fonts(z):
    th = next((n for n in z.namelist() if re.match(r"word/theme/theme\d*\.xml$", n)), None)
    out = {}
    if not th:
        return out
    from lxml import etree

    r = etree.fromstring(z.read(th))
    for kind in ("major", "minor"):
        lt = r.find(f".//{A}{kind}Font/{A}latin")
        if lt is not None:
            out[kind] = lt.get("typeface")
    return out


def _rfonts_name(rf, theme, slot="hAnsi"):
    if rf is None:
        return None
    v = rf.get(W + slot)
    if v:
        return v
    t = rf.get(W + slot + "Theme")
    if t:
        return theme.get("major" if t.startswith("major") else "minor")
    return None


def _docx_fix_fonts(data, report, written):
    """data: {part: bytes} (sua tai cho). written: tap ky tu cac doan da dich (chi kiem chu GHI VAO)."""
    from lxml import etree

    z = data
    theme = {}
    if any(re.match(r"word/theme/theme\d*\.xml$", n) for n in z):
        class _Z:
            def namelist(self):
                return list(z)

            def read(self, n):
                return z[n]
        theme = _docx_theme_fonts(_Z())
    styles, default = {}, None
    if "word/styles.xml" in z:
        st = etree.fromstring(z["word/styles.xml"])
        d = st.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr/{W}rFonts")
        default = _rfonts_name(d, theme, "hAnsi") or _rfonts_name(d, theme, "ascii")
        for s in st.iter(W + "style"):
            sid = s.get(W + "styleId")
            rf = s.find(f"{W}rPr/{W}rFonts")
            b = s.find(W + "basedOn")
            styles[sid] = (_rfonts_name(rf, theme, "hAnsi") or _rfonts_name(rf, theme, "ascii"),
                           b.get(W + "val") if b is not None else None)
    if default is None:
        default = theme.get("minor") or "Calibri"

    def _style_font(sid, depth=0):
        while sid and depth < 20:
            f, b = styles.get(sid, (None, None))
            if f:
                return f
            sid, depth = b, depth + 1
        return None

    # paragraph mac dinh (style w:default="1" type paragraph)
    norm = None
    if "word/styles.xml" in z:
        for s in etree.fromstring(z["word/styles.xml"]).iter(W + "style"):
            if s.get(W + "type") == "paragraph" and s.get(W + "default") in ("1", "true"):
                norm = s.get(W + "styleId")
    fixed = {}
    changed_parts = {}
    for part in list(z):
        if not re.match(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$", part):
            continue
        root = etree.fromstring(z[part])
        ch = False
        for r in root.iter(W + "r"):
            txt = "".join(t.text or "" for t in r.iter(W + "t"))
            chars = {c for c in txt if not c.isspace() and c in written}
            if not chars:
                continue
            rpr = r.find(W + "rPr")
            rf = rpr.find(W + "rFonts") if rpr is not None else None
            p = next(r.iterancestors(W + "p"), None)
            ppr = p.find(W + "pPr") if p is not None else None
            ps = ppr.find(W + "pStyle") if ppr is not None else None
            rs = rpr.find(W + "rStyle") if rpr is not None else None
            hi = {c for c in chars if ord(c) > 0x7F}
            lo = chars - hi
            fh = (_rfonts_name(rf, theme, "hAnsi") or (rs is not None and _style_font(rs.get(W + "val")))
                  or _style_font(ps.get(W + "val") if ps is not None else norm) or default)
            fa = (_rfonts_name(rf, theme, "ascii") or (rs is not None and _style_font(rs.get(W + "val")))
                  or _style_font(ps.get(W + "val") if ps is not None else norm) or default)
            miss = set()
            for fname, cs in ((fh, hi), (fa, lo)):
                if cs:
                    m = missing_glyphs(fname, cs)
                    if m:
                        miss |= m
            if not miss:
                continue
            base = fh if hi & miss else fa
            fb = fallback_font(base, chars)
            if rpr is None:
                rpr = etree.SubElement(r, W + "rPr")
                r.remove(rpr)
                r.insert(0, rpr)
            if fb:
                if rf is None:
                    rf = etree.Element(W + "rFonts")
                    rpr.insert(0, rf)
                for slot in ("ascii", "hAnsi", "cs"):
                    rf.set(W + slot, fb)
                    if rf.get(W + slot + "Theme") is not None:
                        del rf.attrib[W + slot + "Theme"]
            hl = rpr.find(W + "highlight")
            if hl is None:
                hl = etree.SubElement(rpr, W + "highlight")
            hl.set(W + "val", "yellow")
            fixed[(base, fb)] = fixed.get((base, fb), 0) + 1
            ch = True
        if ch:
            changed_parts[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    for (base, fb), n in fixed.items():
        if fb:
            _note(report, _wm("fit_font_fb", f=base, n=n, b=fb))
        else:
            _note(report, _wm("fit_font_nofb", f=base, n=n))
        report["_fit_marks"] = int(report.get("_fit_marks", 0) or 0) + n
    return changed_parts


# ---------------------------------------------------------------- POWERPOINT: R4 tran khung + R5 font
_PH_SIZE = {"title": 44, "ctrTitle": 44, "subTitle": 32, "body": 28, "obj": 28}


def _pptx_check(data, src_data, report, written):
    from lxml import etree

    try:
        from .office import _pptx_ph_boxes, _pptx_xfrm_box
    except ImportError:  # pragma: no cover
        from app.office import _pptx_ph_boxes, _pptx_xfrm_box
    theme = {}
    th = next((n for n in data if re.match(r"ppt/theme/theme\d*\.xml$", n)), None)
    if th:
        r = etree.fromstring(data[th])
        for kind in ("major", "minor"):
            lt = r.find(f".//{A}{kind}Font/{A}latin")
            if lt is not None:
                theme[kind] = lt.get("typeface")
    changed = {}
    n_fit = n_flag = 0
    font_fix = {}
    for part in sorted(data):
        if not re.match(r"ppt/slides/slide\d+\.xml$", part):
            continue
        root = etree.fromstring(data[part])
        sroot = etree.fromstring(src_data[part]) if part in src_data else None
        sshapes = {}
        if sroot is not None:
            for sp in sroot.iter(P + "sp"):
                c = sp.find(f"{P}nvSpPr/{P}cNvPr")
                if c is not None:
                    sshapes[c.get("id")] = sp
        phb = None
        ch = False
        for sp in root.iter(P + "sp"):
            tb = sp.find(P + "txBody")
            if tb is None:
                continue
            c = sp.find(f"{P}nvSpPr/{P}cNvPr")
            ssp = sshapes.get(c.get("id") if c is not None else None)
            txt = "\n".join("".join(t.text or "" for t in p.iter(A + "t")) for p in tb.findall(A + "p"))
            stb = ssp.find(P + "txBody") if ssp is not None else None
            stxt = "\n".join("".join(t.text or "" for t in p.iter(A + "t")) for p in stb.findall(A + "p")) \
                if stb is not None else None
            if not txt.strip() or stxt is None or stxt == txt:
                continue
            ph = sp.find(f".//{P}nvPr/{P}ph")
            # --- R5 font (chu ghi vao)
            for r in tb.iter(A + "r"):
                t = "".join(x.text or "" for x in r.iter(A + "t"))
                chars = {x for x in t if not x.isspace() and x in written}
                if not chars:
                    continue
                rpr = r.find(A + "rPr")
                lt = rpr.find(A + "latin") if rpr is not None else None
                fn = lt.get("typeface") if lt is not None else None
                if not fn or fn.startswith("+"):
                    major = (fn or "").startswith("+mj") or (ph is not None and (ph.get("type") or "") in
                                                              ("title", "ctrTitle"))
                    fn = theme.get("major" if major else "minor")
                m = missing_glyphs(fn, chars)
                if not m:
                    continue
                fb = fallback_font(fn, chars)
                if rpr is None:
                    rpr = etree.Element(A + "rPr")
                    r.insert(0, rpr)
                if fb:
                    if lt is None:
                        lt = etree.Element(A + "latin")
                        # thu tu CT_TextCharacterProperties: ln, fill..., highlight, ..., latin, ea, cs
                        anchor = next((x for x in rpr if x.tag in (A + "ea", A + "cs", A + "sym", A + "hlinkClick",
                                                                   A + "hlinkMouseOver", A + "rtl", A + "extLst")),
                                      None)
                        if anchor is not None:
                            anchor.addprevious(lt)
                        else:
                            rpr.append(lt)
                    lt.set("typeface", fb)
                _pptx_highlight(rpr)
                font_fix[(fn, fb)] = font_fix.get((fn, fb), 0) + 1
                ch = True
            # --- R4 tran khung
            box = _pptx_xfrm_box(sp, NS_P, NS_A)
            if box is None and ph is not None:
                if phb is None:
                    try:
                        phb = _pptx_ph_boxes(data, part, NS_P, NS_A, None)
                    except Exception:  # noqa: BLE001
                        phb = {}
                box = phb.get((ph.get("type") or "body", ph.get("idx") or "")) or phb.get(("type", ph.get("type")
                                                                                           or "body"))
            if box is None:
                continue
            bp = tb.find(A + "bodyPr")
            if bp is not None and bp.find(A + "spAutoFit") is not None:
                continue  # khung tu gian theo chu (PowerPoint tu lo, giong Word) - khong doi (R4)
            sizes = [int(x.get("sz")) / 100.0 for x in tb.iter(A + "rPr", A + "endParaRPr", A + "defRPr")
                     if (x.get("sz") or "").isdigit()]
            sz = max(sizes) if sizes else float(_PH_SIZE.get((ph.get("type") or "body") if ph is not None else "",
                                                             18))
            fs0 = 1.0
            if bp is not None and bp.find(A + "normAutofit") is not None:
                v = bp.find(A + "normAutofit").get("fontScale")
                fs0 = int(v) / 100000.0 if v and v.isdigit() else 1.0
            li = int(bp.get("lIns", 91440)) if bp is not None else 91440
            ri = int(bp.get("rIns", 91440)) if bp is not None else 91440
            ti = int(bp.get("tIns", 45720)) if bp is not None else 45720
            bi = int(bp.get("bIns", 45720)) if bp is not None else 45720
            wpt = max(1.0, (box[2] - box[0] - li - ri) / 12700.0)
            hpt = max(1.0, (box[3] - box[1] - ti - bi) / 12700.0)
            nowrap = bp is not None and bp.get("wrap") == "none"

            _lt = tb.find(f".//{A}r/{A}rPr/{A}latin")
            bfont = _lt.get("typeface") if _lt is not None else None
            if not bfont or bfont.startswith("+"):
                _maj = (bfont or "").startswith("+mj") or (ph is not None and (ph.get("type") or "") in
                                                          ("title", "ctrTitle"))
                bfont = theme.get("major" if _maj else "minor")

            def _need(text, scale):
                s = sz * fs0 * scale
                if nowrap:
                    w = max(text_em(ln, bfont) for ln in text.split("\n")) * s
                    return w / wpt, (len(text.split("\n")) * s * 1.2) / hpt
                return 0.0, (wrap_lines(text, wpt / s, bfont) * s * 1.2) / hpt

            sw, sh = _need(stxt.replace("\x0b", "\n"), 1.0)
            tw, th_ = _need(txt.replace("\x0b", "\n"), 1.0)
            mg_ = MARGIN if _font_obj(bfont) is not None else MARGIN_ROUGH
            src_fit = max(sw, sh) <= mg_
            if not src_fit or max(tw, th_) <= mg_:
                continue  # ban goc da tran (giu nhu goc) / ban dich vua
            scale = 1.0
            while scale > MIN_SCALE and max(_need(txt.replace("\x0b", "\n"), scale)) > 1.0:
                scale -= 0.025
            scale = max(MIN_SCALE, round(scale, 3))
            if bp is None:
                bp = etree.Element(A + "bodyPr")
                tb.insert(0, bp)
            for old in (A + "noAutofit", A + "spAutoFit", A + "normAutofit"):
                for e in bp.findall(old):
                    bp.remove(e)
            na = etree.Element(A + "normAutofit")
            na.set("fontScale", str(int(round(scale * fs0 * 100000))))
            if scale < 0.9:
                na.set("lnSpcReduction", "10000")
            ext = bp.find(A + "extLst")
            if ext is not None:
                ext.addprevious(na)
            else:
                bp.append(na)
            n_fit += 1
            if max(_need(txt.replace("\x0b", "\n"), scale)) > 1.0:
                for r in tb.iter(A + "r"):
                    rp = r.find(A + "rPr")
                    if rp is None:
                        rp = etree.Element(A + "rPr")
                        r.insert(0, rp)
                    _pptx_highlight(rp)
                n_flag += 1
            ch = True
        if ch:
            changed[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if n_fit:
        _note(report, _wm("fit_pptx_shrink", n=n_fit))
    if n_flag:
        _note(report, _wm("fit_pptx_flag", n=n_flag))
        report["_fit_marks"] = int(report.get("_fit_marks", 0) or 0) + n_flag
    for (fn, fb), n in font_fix.items():
        if fb:
            _note(report, _wm("fit_font_fb", f=fn, n=n, b=fb))
        else:
            _note(report, _wm("fit_font_nofb", f=fn, n=n))
        report["_fit_marks"] = int(report.get("_fit_marks", 0) or 0) + n
    return changed


def _pptx_highlight(rpr):
    from lxml import etree

    if rpr.find(A + "highlight") is not None:
        return
    hl = etree.Element(A + "highlight")
    etree.SubElement(hl, A + "srgbClr", val="FFFF00")
    # highlight dung sau ln/fill/effect, truoc uLnTx..latin
    anchor = next((x for x in rpr if x.tag in (A + "uLnTx", A + "uLn", A + "uFillTx", A + "uFill", A + "latin",
                                               A + "ea", A + "cs", A + "sym", A + "hlinkClick", A + "hlinkMouseOver",
                                               A + "rtl", A + "extLst")), None)
    if anchor is not None:
        anchor.addprevious(hl)
    else:
        rpr.append(hl)


# ---------------------------------------------------------------- EXCEL: R4 bi che / bi cat + R5 font
def _col_widths(ws_root):
    fmt = ws_root.find(S + "sheetFormatPr")
    dflt = 8.43
    if fmt is not None:
        if fmt.get("defaultColWidth"):
            dflt = float(fmt.get("defaultColWidth"))
        elif fmt.get("baseColWidth"):
            dflt = float(fmt.get("baseColWidth")) + 0.71
    cols = {}
    cs = ws_root.find(S + "cols")
    if cs is not None:
        for c in cs.findall(S + "col"):
            for i in range(int(c.get("min")), min(int(c.get("max")), 16384) + 1):
                cols[i] = float(c.get("width") or dflt) if c.get("hidden") not in ("1", "true") else 0.0
    return cols, dflt, float(fmt.get("defaultRowHeight") or 15) if fmt is not None else 15.0


def _ref(ref):
    m = re.match(r"([A-Z]+)(\d+)$", ref or "")
    if not m:
        return None, None
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    return col, int(m.group(2))


def _xlsx_check(data, src_data, report, flags_add, written=None):
    """Tra {part: bytes} da sua. flags_add(part, ref) -> to vang (quy tac co dieu kien cua app)."""
    from lxml import etree

    if "xl/styles.xml" not in data:
        return {}
    st = etree.fromstring(data["xl/styles.xml"])
    fonts = st.find(S + "fonts")
    xfs = st.find(S + "cellXfs")
    if fonts is None or xfs is None:
        return {}
    font_list = fonts.findall(S + "font")
    xf_list = xfs.findall(S + "xf")

    def _sst(d):
        if "xl/sharedStrings.xml" not in d:
            return []
        r = etree.fromstring(d["xl/sharedStrings.xml"])
        return ["".join(t.text or "" for t in si.iter(S + "t") if next(t.iterancestors(S + "rPh"), None) is None)
                for si in r.findall(S + "si")]

    sst, ssst = _sst(data), _sst(src_data)
    new_xf = {}  # (old_s, kind, extra) -> new index
    changed = {}
    n_shrink = n_row = n_font = n_flag = 0
    font_notes = {}

    def _clone_xf(s_idx, kind, extra=None):
        key = (s_idx, kind, extra)
        if key in new_xf:
            return new_xf[key]
        import copy

        base = xf_list[s_idx] if 0 <= s_idx < len(xf_list) else xf_list[0]
        x = copy.deepcopy(base)
        if kind == "shrink":
            al = x.find(S + "alignment")
            if al is None:
                al = etree.Element(S + "alignment")
                pr = x.find(S + "protection")
                if pr is not None:
                    pr.addprevious(al)
                else:
                    x.insert(0, al) if len(x) and x[0].tag == S + "extLst" else x.append(al)
            al.set("shrinkToFit", "1")
            if al.get("wrapText") in ("1", "true"):
                del al.attrib["wrapText"]
            x.set("applyAlignment", "1")
        elif kind == "font":
            f = copy.deepcopy(font_list[int(base.get("fontId") or 0)])
            nm = f.find(S + "name")
            if nm is None:
                nm = etree.SubElement(f, S + "name")
            nm.set("val", extra)
            sch = f.find(S + "scheme")
            if sch is not None:
                f.remove(sch)
            fonts.append(f)
            font_list.append(f)
            fonts.set("count", str(len(font_list)))
            x.set("fontId", str(len(font_list) - 1))
            x.set("applyFont", "1")
        xfs.append(x)
        xf_list.append(x)
        xfs.set("count", str(len(xf_list)))
        new_xf[key] = len(xf_list) - 1
        return new_xf[key]

    def _cell_text(c, strings):
        t = c.get("t")
        if t == "s":
            v = c.find(S + "v")
            try:
                return strings[int(v.text)] if v is not None else None
            except (ValueError, IndexError, TypeError):
                return None
        if t == "inlineStr":
            return "".join(x.text or "" for x in c.iter(S + "t"))
        if t == "str":
            v = c.find(S + "v")
            return v.text if v is not None else None
        return None

    for part in sorted(data):
        if not re.match(r"xl/worksheets/sheet\d+\.xml$", part) or part not in src_data:
            continue
        root = etree.fromstring(data[part])
        sroot = etree.fromstring(src_data[part])
        cols, dflt, drow = _col_widths(root)
        merged = []
        mc = root.find(S + "mergeCells")
        if mc is not None:
            for m in mc.findall(S + "mergeCell"):
                a, b = (m.get("ref") or "").split(":") if ":" in (m.get("ref") or "") else (None, None)
                ca, ra = _ref(a)
                cb, rb = _ref(b)
                if ca:
                    merged.append((ca, ra, cb, rb))
        src_cells = {c.get("r"): c for c in sroot.iter(S + "c")}
        occupied = set()
        for c in root.iter(S + "c"):
            if c.find(S + "v") is not None or c.find(S + "is") is not None:
                occupied.add(_ref(c.get("r")))
        ch = False
        for row in root.iter(S + "row"):
            for c in row.findall(S + "c"):
                ref = c.get("r")
                txt = _cell_text(c, sst)
                sc = src_cells.get(ref)
                stxt = _cell_text(sc, ssst) if sc is not None else None
                if not txt or stxt is None or txt == stxt:
                    continue
                col, rown = _ref(ref)
                s_idx = int(c.get("s") or 0)
                xf = xf_list[s_idx] if s_idx < len(xf_list) else xf_list[0]
                fnt = font_list[int(xf.get("fontId") or 0)] if font_list else None
                sz = 11.0
                fname = None
                if fnt is not None:
                    e = fnt.find(S + "sz")
                    sz = float(e.get("val")) if e is not None and e.get("val") else 11.0
                    e = fnt.find(S + "name")
                    fname = e.get("val") if e is not None else None
                # --- R5 font
                chars = {x for x in txt if not x.isspace() and (written is None or x in written)}
                miss = missing_glyphs(fname, chars) if fname and chars else None
                if miss:
                    fb = fallback_font(fname, chars)
                    if fb:
                        c.set("s", str(_clone_xf(s_idx, "font", fb)))
                        s_idx = int(c.get("s"))
                        xf = xf_list[s_idx]
                    flags_add(part, ref)
                    font_notes[(fname, fb)] = font_notes.get((fname, fb), 0) + 1
                    n_font += 1
                    ch = True
                # --- R4 bi che / bi cat
                mg = next((m for m in merged if m[0] <= col <= m[2] and m[1] <= rown <= m[3]), None)
                c0, c1 = (mg[0], mg[2]) if mg else (col, col)
                wch = sum(cols.get(i, dflt) for i in range(c0, c1 + 1))
                width_em = max(0.5, (wch * 7.0 - 5) / (sz * 96 / 72.0))  # 1 don vi cot ~7 px (Calibri 11)
                al = xf.find(S + "alignment")
                wrap = al is not None and al.get("wrapText") in ("1", "true")
                shrink = al is not None and al.get("shrinkToFit") in ("1", "true")
                if shrink:
                    continue
                mg_ = MARGIN if _font_obj(fname) is not None else MARGIN_ROUGH
                if not wrap:
                    need_t = max(text_em(ln, fname) for ln in txt.split("\n"))
                    need_s = max(text_em(ln, fname) for ln in stxt.split("\n"))
                    right = (c1 + 1, rown) in occupied
                    if need_t > width_em * mg_ and need_s <= width_em * MARGIN and (right or "\n" in txt):
                        c.set("s", str(_clone_xf(s_idx, "shrink")))
                        n_shrink += 1
                        if width_em / need_t < MIN_SCALE:
                            flags_add(part, ref)
                            n_flag += 1
                        ch = True
                    continue
                if mg and mg[1] != mg[3]:
                    continue
                ht = row.get("ht")
                if not ht or row.get("customHeight") not in ("1", "true"):
                    continue  # Excel tu tinh chieu cao dong
                line_h = sz * 1.36
                need = wrap_lines(txt, width_em, fname) * line_h
                need_src = wrap_lines(stxt, width_em, fname) * line_h
                if need > float(ht) * mg_ and need_src <= float(ht) * MARGIN:
                    row.set("ht", str(round(min(409.0, need + 2), 2)))
                    report.setdefault("_fit_rows", set()).add(str(row.get("r")))
                    n_row += 1
                    ch = True
        if ch:
            changed[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if new_xf:
        changed["xl/styles.xml"] = etree.tostring(st, xml_declaration=True, encoding="UTF-8", standalone=True)
    if n_shrink:
        _note(report, _wm("fit_xlsx_shrink", n=n_shrink))
    if n_row:
        _note(report, _wm("fit_xlsx_row", n=n_row))
    if n_flag:
        _note(report, _wm("fit_xlsx_flag", n=n_flag))
    for (fn, fb), n in font_notes.items():
        if fb:
            _note(report, _wm("fit_font_fb", f=fn, n=n, b=fb))
        else:
            _note(report, _wm("fit_font_nofb", f=fn, n=n))
    return changed


# ---------------------------------------------------------------- vao chinh
def selfcheck(src_path, path, ext, report, opts=None, sink=None):
    """Tu kiem + tu sua file dich `path` (so voi goc `src_path`). Moi loi -> giu file nhu truoc + canh bao."""
    import shutil

    ext = (ext or os.path.splitext(path)[1]).lower()
    if ext not in (".docx", ".xlsx", ".pptx"):
        return 0
    tmp = path + ".fit" + ext
    try:
        with zipfile.ZipFile(path) as z:
            data = {n: z.read(n) for n in z.namelist()}
            infos = z.infolist()
        with zipfile.ZipFile(src_path) as z:
            src_data = {n: z.read(n) for n in z.namelist() if n.endswith(".xml")}
        # chi kiem ky tu DO BAN DICH DUA VAO (khong co o bat ky dau trong phan goc): ky tu da co trong ban goc
        # ma font thieu la tinh trang SAN CO cua file goc (Office tu thay font y nhu ban goc) - khong dong vao.
        def _chars(b):
            return set(re.sub(r"<[^>]+>", " ", b.decode("utf-8", "replace")))
        src_all = set()
        for n, b in src_data.items():
            src_all |= _chars(b)
        written = set()
        for n, b in data.items():
            if n.endswith(".xml") and b != src_data.get(n):
                written |= _chars(b)
        written -= src_all
        pend_flags = []
        if ext == ".docx":
            _docx_gap_check(data, src_data, report)  # 1.6.8.2 N5 (R4 ngan hon): CHI kiem, khong sua file
            changed = _docx_fix_fonts(data, report, written)
        elif ext == ".pptx":
            changed = _pptx_check(data, src_data, report, written)
        else:
            def _fl(part, ref):
                pend_flags.append(("i", part, ref))
            changed = _xlsx_check(data, src_data, report, _fl, written)
        if not changed:
            _commit_notes(report, True)
            return 0
        with zipfile.ZipFile(tmp, "w") as zo:
            for info in infos:
                zo.writestr(info, changed.get(info.filename, data[info.filename]), compress_type=info.compress_type)
        # chot do-no-harm: mo duoc + khong mat doi tuong nao so voi goc
        try:
            from .office import _office_lost
        except ImportError:  # pragma: no cover
            from app.office import _office_lost
        if ext == ".docx":
            import docx

            docx.Document(tmp)
        elif ext == ".xlsx":
            from openpyxl import load_workbook

            load_workbook(tmp).close()
        else:
            from pptx import Presentation

            Presentation(tmp)
        _rows = report.pop("_fit_rows", set()) or set()
        # chot do-no-harm (v1.6.8.1 sua): doi chieu voi file TRUOC tu kiem (khong phai file goc: anh da ve lai / cho giu
        # goc... la thay doi hop le da qua chot truoc do). (1) khong mat doi tuong nao (tru chieu cao dong do tu kiem tang);
        # (2) tra lai DUNG cac thay doi cho phep cua tu kiem -> phai giong het file truoc tu kiem ngoai vung chu.
        _lo = [x for x in _office_lost(path, tmp)
               if not (str(x).startswith("geo:row") and re.search(r"\('r', '(\d+)'\)", str(x))
                       and re.search(r"\('r', '(\d+)'\)", str(x)).group(1) in _rows)]
        if _lo:
            raise ValueError("lost objects: %s" % (_lo,))
        _new = {i.filename: changed.get(i.filename, data[i.filename]) for i in infos}
        _rev, _nrev = fit_revert({k: v for k, v in data.items() if k.endswith(".xml")},
                                 {k: v for k, v in _new.items() if k.endswith(".xml")})
        tmp2 = path + ".fitchk" + ext
        try:
            with zipfile.ZipFile(tmp2, "w") as zo:
                for info in infos:
                    zo.writestr(info, _rev.get(info.filename, _new[info.filename]), compress_type=info.compress_type)
            try:
                from .office import _office_skeleton_diff
            except ImportError:  # pragma: no cover
                from app.office import _office_skeleton_diff
            _sk = _office_skeleton_diff(path, tmp2)
        finally:
            try:
                os.remove(tmp2)
            except OSError:
                pass
        if _sk:
            raise ValueError("unexpected change outside text: %s" % (_sk,))
        shutil.move(tmp, path)
        _commit_notes(report, True)
        if pend_flags and isinstance(sink, dict):
            sink.setdefault("xlsx_flags", set()).update(pend_flags)
        report["fit_selfcheck_changes"] = len(changed)
        return len(changed)
    except Exception as e:  # noqa: BLE001 - tu kiem la phan them: loi -> giu file nhu truoc, NOI RO
        if os.environ.get("SACHDICH_FIT_DEBUG"):
            import traceback

            traceback.print_exc()
        try:
            os.remove(tmp)
        except OSError:
            pass
        _commit_notes(report, False)
        report.pop("_fit_rows", None)
        report.setdefault("warnings", []).append(_wm("fit_err", e=type(e).__name__))
        return 0


# ---------------------------------------------------------------- tra lai dung cac thay doi CUA TU KIEM (de doi chieu)
# Dung chung cho: (1) chinh selfcheck() - sau khi sua, tra lai cac thay doi cho phep roi doi chieu voi file TRUOC tu kiem
# phai giong het (khong duoc doi gi khac); (2) scripts/office_compare.py - so ban dich voi goc, chi bo qua DUNG cac thay
# doi R4/R5 nay (moi thay doi khac van bi bao). Thay doi duoc phep (va chi nhung thay doi nay):
#   Excel  - kieu o moi them o CUOI cellXfs, giong het kieu cu chi khac: bat shrinkToFit (co the bo wrapText), hoac font
#            moi them o cuoi <fonts> giong het font cu chi khac ten font (bo scheme); o tro sang kieu moi do;
#            dong cao co dinh (customHeight) duoc TANG chieu cao.
#   PowerPoint - <a:bodyPr> cua khung: <a:normAutofit> thay cho (khong co / noAutofit / normAutofit) - KHONG thay spAutoFit.
#   (doi font / to vang trong run nam BEN TRONG doan van - bo so sanh ngoai-chu von bo qua.)
def _c14n(el):
    from lxml import etree

    return etree.tostring(el, method="c14n")


def _font_norm(f):
    import copy

    x = copy.deepcopy(f)
    for t in ("name", "scheme"):
        for e in x.findall(S + t):
            x.remove(e)
    return _c14n(x)


def _xf_norm(x, fonts_src, fonts_dst, n_fonts_src):
    """Chu ky kieu o bo qua dung phan tu kiem duoc doi. None = khong phai ban sao hop le."""
    import copy

    y = copy.deepcopy(x)
    al = y.find(S + "alignment")
    shrink = al is not None and al.get("shrinkToFit") in ("1", "true")
    fid = int(y.get("fontId") or 0)
    font_clone = fid >= n_fonts_src
    if font_clone:
        if fid >= len(fonts_dst):
            return None
        fn = _font_norm(fonts_dst[fid])
        src_ids = [i for i, f in enumerate(fonts_src) if _font_norm(f) == fn]
        if not src_ids:
            return None
        y.set("fontId", "*")
        y.attrib.pop("applyFont", None)
    if shrink:
        al.attrib.pop("shrinkToFit", None)
        al.attrib.pop("wrapText", None)
        y.attrib.pop("applyAlignment", None)
        if not al.attrib and len(al) == 0:
            y.remove(al)  # alignment do tu kiem tao moi
    if not shrink and not font_clone:
        return None
    return (_c14n(y), tuple(src_ids) if font_clone else None, shrink, font_clone)


def _xf_sig_src(x, fonts_src, shrink, font_clone, src_font_ids):
    import copy

    y = copy.deepcopy(x)
    if font_clone:
        if int(y.get("fontId") or 0) not in src_font_ids:
            return None
        y.set("fontId", "*")
        y.attrib.pop("applyFont", None)
    if shrink:
        al = y.find(S + "alignment")
        if al is not None:
            al.attrib.pop("shrinkToFit", None)
            al.attrib.pop("wrapText", None)
            if not al.attrib and len(al) == 0:
                y.remove(al)
        y.attrib.pop("applyAlignment", None)
    return _c14n(y)


def fit_revert(src_parts, dst_parts):
    """Tra ve (dst_parts_moi, so_cho_tra_lai): dst voi DUNG cac thay doi cho phep cua tu kiem duoc dat lai nhu src.
    Chi doc/ghi XML; phan khac giu nguyen byte. Khong khop mau -> giu nguyen (bo so sanh se bao khac)."""
    from lxml import etree

    out = dict(dst_parts)
    n = 0
    xf_map = {}  # chi so kieu moi (dst) -> tap chi so kieu goc tuong ung
    a, b = src_parts.get("xl/styles.xml"), dst_parts.get("xl/styles.xml")
    if a is not None and b is not None and a != b:
        try:
            sa, sb = etree.fromstring(a), etree.fromstring(b)
            fa, fb = sa.find(S + "fonts"), sb.find(S + "fonts")
            xa, xb = sa.find(S + "cellXfs"), sb.find(S + "cellXfs")
            la_f, lb_f = fa.findall(S + "font"), fb.findall(S + "font")
            la_x, lb_x = xa.findall(S + "xf"), xb.findall(S + "xf")
            ok = (len(lb_f) >= len(la_f) and len(lb_x) >= len(la_x)
                  and all(_c14n(p) == _c14n(q) for p, q in zip(la_f, lb_f))
                  and all(_c14n(p) == _c14n(q) for p, q in zip(la_x, lb_x)))
            used_new_fonts = set()
            if ok:
                for j in range(len(la_x), len(lb_x)):
                    sig = _xf_norm(lb_x[j], la_f, lb_f, len(la_f))
                    if sig is None:
                        ok = False
                        break
                    c, src_fids, shrink, fclone = sig
                    if fclone:
                        used_new_fonts.add(int(lb_x[j].get("fontId")))
                    m = {i for i, x in enumerate(la_x)
                         if _xf_sig_src(x, la_f, shrink, fclone, src_fids or ()) == c}
                    if not m:
                        ok = False
                        break
                    xf_map[j] = m
            if ok and used_new_fonts != set(range(len(la_f), len(lb_f))):
                ok = False  # font moi khong thuoc kieu moi nao -> khong phai cua tu kiem
            if ok:
                for e in lb_x[len(la_x):]:
                    xb.remove(e)
                for e in lb_f[len(la_f):]:
                    fb.remove(e)
                for el_a, el_b in ((xa, xb), (fa, fb)):
                    if el_a.get("count") is None:
                        el_b.attrib.pop("count", None)
                    else:
                        el_b.set("count", el_a.get("count"))
                # cac phan con lai cua styles phai giong het (neu khong, de bo so sanh bao)
                out["xl/styles.xml"] = etree.tostring(sb, xml_declaration=True, encoding="UTF-8", standalone=True)
                n += len(lb_x) - len(la_x)
            else:
                xf_map = {}
        except Exception:  # noqa: BLE001
            xf_map = {}
    for part, b in dst_parts.items():
        a = src_parts.get(part)
        if a is None or a == b:
            continue
        if re.match(r"xl/worksheets/sheet\d+\.xml$", part):
            try:
                ra, rb = etree.fromstring(a), etree.fromstring(b)
            except Exception:  # noqa: BLE001
                continue
            ca = {c.get("r"): c for c in ra.iter(S + "c")}
            rows_a = {r.get("r"): r for r in ra.iter(S + "row")}
            k = 0
            for c in rb.iter(S + "c"):
                sc = ca.get(c.get("r"))
                if sc is None:
                    continue
                s2, s1 = int(c.get("s") or 0), int(sc.get("s") or 0)
                if s2 != s1 and s2 in xf_map and s1 in xf_map[s2]:
                    if sc.get("s") is None:
                        c.attrib.pop("s", None)
                    else:
                        c.set("s", sc.get("s"))
                    k += 1
            for r in rb.iter(S + "row"):
                sr = rows_a.get(r.get("r"))
                if sr is None:
                    continue
                try:
                    up = (r.get("customHeight") in ("1", "true") and sr.get("customHeight") == r.get("customHeight")
                          and float(r.get("ht")) > float(sr.get("ht")))
                except (TypeError, ValueError):
                    up = False
                if up:
                    r.set("ht", sr.get("ht"))
                    k += 1
            if k:
                out[part] = etree.tostring(rb, xml_declaration=True, encoding="UTF-8", standalone=True)
                n += k
        elif re.match(r"ppt/slides/slide\d+\.xml$", part):
            try:
                ra, rb = etree.fromstring(a), etree.fromstring(b)
            except Exception:  # noqa: BLE001
                continue
            sa = {}
            for sp in ra.iter(P + "sp"):
                c = sp.find(f"{P}nvSpPr/{P}cNvPr")
                if c is not None:
                    sa[c.get("id")] = sp
            k = 0
            AF = (A + "noAutofit", A + "spAutoFit", A + "normAutofit")
            for sp in rb.iter(P + "sp"):
                c = sp.find(f"{P}nvSpPr/{P}cNvPr")
                ssp = sa.get(c.get("id") if c is not None else None)
                bp = sp.find(f"{P}txBody/{A}bodyPr")
                sbp = ssp.find(f"{P}txBody/{A}bodyPr") if ssp is not None else None
                if bp is None or sbp is None:
                    continue
                d = [e for e in bp if e.tag in AF]
                s_ = [e for e in sbp if e.tag in AF]
                if (len(d) == 1 and d[0].tag == A + "normAutofit" and len(s_) <= 1
                        and not (s_ and s_[0].tag == A + "spAutoFit")
                        and _c14n(d[0]) != (_c14n(s_[0]) if s_ else b"")):
                    import copy

                    if s_:
                        d[0].addprevious(copy.deepcopy(s_[0]))
                    bp.remove(d[0])
                    k += 1
            if k:
                out[part] = etree.tostring(rb, xml_declaration=True, encoding="UTF-8", standalone=True)
                n += k
    return out, n


def fit_normalised_copy(src, dst):
    """Ban sao tam cua `dst` voi DUNG cac thay doi cho phep cua tu kiem dat lai nhu `src` (xem fit_revert).
    Tra (duong_dan, so_cho); khong co gi de tra lai / loi -> (dst, 0). Nguoi goi xoa file tam neu duong_dan != dst."""
    import tempfile

    try:
        with zipfile.ZipFile(src) as za:
            pa = {n: za.read(n) for n in za.namelist() if n.endswith(".xml")}
        with zipfile.ZipFile(dst) as zb:
            infos = zb.infolist()
            pb = {i.filename: zb.read(i.filename) for i in infos}
        rev, n = fit_revert(pa, {k: v for k, v in pb.items() if k.endswith(".xml")})
        if not n:
            return dst, 0
        fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(dst)[1])
        os.close(fd)
        with zipfile.ZipFile(tmp, "w") as zo:
            for i in infos:
                zo.writestr(i, rev.get(i.filename, pb[i.filename]), compress_type=i.compress_type)
        return tmp, n
    except Exception:  # noqa: BLE001
        return dst, 0
