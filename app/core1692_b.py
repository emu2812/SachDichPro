"""1.6.9.2 lane B: (1) PowerPoint tran khung, (2) dich uu tien mot
phan (sheet/trang chieu/chuong), (3) dem dieu khien giao dien de don.

Nguyen tac (user chot): mien phi/khong khoa, chi Google dich + chi
Lens doc (module nay khong goi mang, khong OCR), day du khong mat
chu, cho chua dich giu goc + to vang dac + dem ro, da dich khong dich
lai, Office ra dung dinh dang goc, moi bao cao tieng Viet.

(1) fit_pptx_overflow(src, dst): kiem TUNG khung chu cua tung trang
chieu + trang ghi chu (notes) + o bang trong trang chieu. Ban dich
dai hon -> thu nho chu (normAutofit fontScale) va/hoac bat xuong
dong (wrap=square) TRONG dung khung goc: khong bao gio phong to
khung, khong cat chu. Thu toi 50% van tran -> giu 50% + to vang dac
ca khung + liet ke tung trang/khung. Khung tu gian (spAutoFit) cung
bi doi sang thu nho trong khung (khung khong duoc lon len). Chu goc
da tran san va khong doi -> chi liet ke "tran san tu goc", khong sua
cua nguoi dung. Ghi chu thuyet trinh: office.py da dich; o day kiem
tran ca ghi chu + dem ghi chu con du so voi goc (khong mat ghi chu).
Do chu bang chinh file font tren may khi co (office_fit.text_em),
khong co thi uoc luong tho + bien an toan lon hon (chi hanh dong khi
vuot ro). File ghi nguyen tu, mo lai kiem tra duoc moi thay the;
loi -> giu nguyen file dich, bao ro, khong hong dot.

(2) Dich uu tien mot phan: list_units liet ke sheet (Excel) / trang
chieu (PowerPoint, gom ghi chu cua trang) / chuong theo tieu de 1
(Word). PriorityTranslator boc translator that: doan thuoc phan
chon -> dich nhu thuong (Google, qua bo nho dich); doan thuoc phan
con lai -> KHONG gui dich, giu nguyen goc; doan dung chung (master/
layout/header/footer/bieu do/chu trong hinh - khong gan chac duoc
vao 1 sheet/trang) -> dich nhu thuong de khong thieu phan da chon,
dem rieng "dung chung". Sau khi ghi file, mark_deferred_yellow to
vang dac dung phan chua dich + dem tung sheet/trang/chuong. Dich
tiep phan con lai sau: bo chon uu tien, dich lai ca file - phan da
dich lay tu bo nho dich (TM) nen 0 lan goi Google cho phan do.
Cung 1 cau xuat hien o ca phan chon va phan con lai: dich 1 lan,
cho con lai dung lai ban dich do (khong to vang oan) - ghi ro trong
bao cao. Chuong PDF: dung san hop thoai Chuong + o Trang: (khong
them duong moi).

(3) count_controls(widget): dem dieu khien tuong tac theo loai +
nhan, de audit don giao dien 125% truoc/sau bang so that tren PC.
"""
from __future__ import annotations

import os
import re
import zipfile

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
A, P, R, S, W = ("{%s}" % x for x in (NS_A, NS_P, NS_R, NS_S, NS_W))
REL = "{%s}" % NS_REL

MIN_FONT_SCALE = 0.50          # thu nho toi da 50%, nho hon thi vang
MARGIN_FONT = 1.05             # co file font do that: vuot 5% la tran
MARGIN_ROUGH = 1.18            # uoc luong tho: chi dong khi vuot ro
EMU_PER_PT = 12700.0
_PH_SIZE = {"title": 44, "ctrTitle": 44, "subTitle": 32, "body": 28,
            "obj": 28, "dt": 12, "ftr": 12, "sldNum": 12}
_NOTES_SIZE = 12

# Bang chung don giao dien 1.6.9.2 (chi gop khi trung that):
# - "Quay lai ban truoc cap nhat": danh sach sao luu truoc cap nhat
#   la tap con cua hop thoai "Khoi phuc sao luu" (list_state_backups
#   gom ca kind=pre-update) -> gop vao hop thoai do, bo 1 nut.
# - "Khoi phuc ban sua/tu dien" (tu sao luu): cung viec khoi phuc,
#   khac nguon -> thanh 1 dong trong cung hop thoai, bo 1 nut.
# Man chinh/trinh sua: audit 125% khong con nut trung (vong 1.6.8.9
# + 1.6.9.0 da don; nut con lai moi nut 1 viec khac nhau) -> giu
# nguyen, khong bo nut dang dung. So dem truoc/sau do tren PC.
DECLUTTER_1692 = [
    {"where": "Cài đặt > Nâng cao", "removed": "Quay lại bản trước cập nhật…",
     "merged_into": "Khôi phục sao lưu… (dòng ghi rõ “trước cập nhật”)",
     "evidence": "bản sao lưu pre-update nằm sẵn trong danh sách của "
                 "hộp thoại Khôi phục sao lưu"},
    {"where": "Cài đặt > Nâng cao", "removed": "Khôi phục bản sửa/từ điển",
     "merged_into": "Khôi phục sao lưu… (dòng bản tự sao lưu)",
     "evidence": "cùng một việc khôi phục, chỉ khác nguồn sao lưu"},
]


# ------------------------------------------------------------------ chung
def _parser():
    from lxml import etree

    return etree.XMLParser(resolve_entities=False, huge_tree=True)


def _read_zip(path):
    with zipfile.ZipFile(path) as z:
        return {i.filename: z.read(i.filename) for i in z.infolist()}, \
            [(i.filename, i.compress_type) for i in z.infolist()]


def _write_zip_atomic(path, data, order):
    tmp = path + ".1692tmp"
    try:
        with zipfile.ZipFile(tmp, "w") as z:
            for name, comp in order:
                if name in data:
                    z.writestr(name, data[name], compress_type=comp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _rels(data, part):
    """{Id: TargetPart} cua 1 part (duong dan tuyet doi trong goi)."""
    from lxml import etree

    folder, base = os.path.split(part)
    rel_part = (folder + "/_rels/" + base + ".rels") if folder else \
        ("_rels/" + base + ".rels")
    out = {}
    if rel_part not in data:
        return out
    try:
        root = etree.fromstring(data[rel_part], parser=_parser())
    except Exception:  # noqa: BLE001
        return out
    for rel in root.iter(REL + "Relationship"):
        target = rel.get("Target") or ""
        if rel.get("TargetMode") == "External" or not target:
            continue
        if target.startswith("/"):
            resolved = target.lstrip("/")
        else:
            resolved = os.path.normpath(
                os.path.join(folder, target)).replace(os.sep, "/")
        out[rel.get("Id")] = (resolved, rel.get("Type") or "")
    return out


def _norm_text(t):
    return " ".join(str(t or "").split())


def _has_letters(t):
    return bool(re.search(r"[^\W\d_]", t or "", re.UNICODE))


# ------------------------------------------------- (1) PowerPoint tran
def _pptx_slide_parts(data):
    """[(slide_part, notes_part|None, layout_part|None)] dung thu tu
    trinh chieu (presentation.xml sldIdLst), khong theo ten file."""
    from lxml import etree

    pres = "ppt/presentation.xml"
    if pres not in data:
        return []
    root = etree.fromstring(data[pres], parser=_parser())
    rels = _rels(data, pres)
    out = []
    for sld in root.iter(P + "sldId"):
        rid = sld.get(R + "id")
        if rid not in rels:
            continue
        part = rels[rid][0]
        srels = _rels(data, part)
        notes = layout = None
        for target, typ in srels.values():
            if typ.endswith("/notesSlide"):
                notes = target
            elif typ.endswith("/slideLayout"):
                layout = target
        out.append((part, notes, layout))
    return out


def _xfrm_box(el):
    """(x, y, cx, cy) EMU tu a:xfrm con truc tiep cua spPr/grpSpPr/
    graphicFrame; None neu khong co."""
    for tag in (P + "spPr", P + "grpSpPr"):
        pr = el.find(tag)
        if pr is not None:
            xf = pr.find(A + "xfrm")
            if xf is not None:
                off, ext = xf.find(A + "off"), xf.find(A + "ext")
                if off is not None and ext is not None:
                    try:
                        return (int(off.get("x")), int(off.get("y")),
                                int(ext.get("cx")), int(ext.get("cy")))
                    except (TypeError, ValueError):
                        return None
    xf = el.find(P + "xfrm")
    if xf is not None:
        off, ext = xf.find(A + "off"), xf.find(A + "ext")
        if off is not None and ext is not None:
            try:
                return (int(off.get("x")), int(off.get("y")),
                        int(ext.get("cx")), int(ext.get("cy")))
            except (TypeError, ValueError):
                return None
    return None


def _ph_key(sp):
    ph = sp.find(f".//{P}nvPr/{P}ph")
    if ph is None:
        return None
    return (ph.get("type") or "body", ph.get("idx") or "")


def _layout_ph_boxes(data, layout_part):
    """Khung placeholder ke thua tu layout roi master (layout truoc)."""
    from lxml import etree

    boxes = {}
    parts = []
    if layout_part:
        parts.append(layout_part)
        for target, typ in _rels(data, layout_part).values():
            if typ.endswith("/slideMaster"):
                parts.append(target)
    for part in parts:  # layout truoc, master chi dien cho con thieu
        if part not in data:
            continue
        try:
            root = etree.fromstring(data[part], parser=_parser())
        except Exception:  # noqa: BLE001
            continue
        for sp in root.iter(P + "sp"):
            key = _ph_key(sp)
            box = _xfrm_box(sp)
            if key and box:
                boxes.setdefault(key, box)
                boxes.setdefault(("type", key[0]), box)
    return boxes


def _theme_fonts(data):
    from lxml import etree

    theme = {}
    for name in sorted(data):
        if re.match(r"ppt/theme/theme\d*\.xml$", name):
            try:
                root = etree.fromstring(data[name], parser=_parser())
            except Exception:  # noqa: BLE001
                continue
            for kind in ("major", "minor"):
                lt = root.find(f".//{A}{kind}Font/{A}latin")
                if lt is not None and lt.get("typeface"):
                    theme[kind] = lt.get("typeface")
            if theme:
                break
    return theme


def _para_info(p_el, theme, ph_type, in_notes):
    """(chu, co chu pt, font, gian dong, khoang truoc/sau pt) 1 doan.
    Co chu: run lon nhat; khong ghi thi defRPr/lstStyle/placeholder."""
    ppr = p_el.find(A + "pPr")
    lvl = 0
    if ppr is not None and (ppr.get("lvl") or "").isdigit():
        lvl = int(ppr.get("lvl"))
    sizes, fonts, texts = [], [], []
    for node in p_el.iter():
        if node.tag == A + "r" or node.tag == A + "fld":
            rpr = node.find(A + "rPr")
            if rpr is not None:
                if (rpr.get("sz") or "").isdigit():
                    sizes.append(int(rpr.get("sz")) / 100.0)
                lt = rpr.find(A + "latin")
                if lt is not None and lt.get("typeface"):
                    fonts.append(lt.get("typeface"))
            t = node.find(A + "t")
            texts.append(t.text or "" if t is not None else "")
        elif node.tag == A + "br":
            texts.append("\v")
    if not sizes and ppr is not None:
        d = ppr.find(A + "defRPr")
        if d is not None and (d.get("sz") or "").isdigit():
            sizes.append(int(d.get("sz")) / 100.0)
    size = max(sizes) if sizes else float(
        _NOTES_SIZE if in_notes else _PH_SIZE.get(ph_type or "", 18))
    font = fonts[0] if fonts else None
    if not font or font.startswith("+"):
        major = (font or "").startswith("+mj") or \
            ph_type in ("title", "ctrTitle")
        font = theme.get("major" if major else "minor")
    spacing = 1.2
    before = after = 0.0
    if ppr is not None:
        ln = ppr.find(A + "lnSpc")
        if ln is not None:
            pct = ln.find(A + "spcPct")
            pts = ln.find(A + "spcPts")
            if pct is not None and (pct.get("val") or "").isdigit():
                spacing = 1.2 * int(pct.get("val")) / 100000.0
            elif pts is not None and (pts.get("val") or "").isdigit():
                spacing = None  # gian dong co dinh pt
                fixed = int(pts.get("val")) / 100.0
                return ("".join(texts), size, font, ("fixed", fixed),
                        before, after)
        for tag, _ in ((A + "spcBef", "b"), (A + "spcAft", "a")):
            el = ppr.find(tag)
            if el is not None:
                pts = el.find(A + "spcPts")
                if pts is not None and (pts.get("val") or "").isdigit():
                    if tag.endswith("spcBef"):
                        before = int(pts.get("val")) / 100.0
                    else:
                        after = int(pts.get("val")) / 100.0
    return ("".join(texts), size, font, spacing, before, after)


def _body_need(paras, w_pt, h_pt, wrap, scale):
    """Ti le can/dung (rộng, cao) o ti le thu nho `scale` (so voi co
    chu hieu luc hien tai). >1 la tran."""
    from .office_fit import text_em, wrap_lines

    need_w = need_h = 0.0
    for text, size, font, spacing, before, after in paras:
        s = size * scale
        lines = 0
        for seg in text.replace("\x0b", "\v").split("\v"):
            if wrap:
                lines += wrap_lines(seg, w_pt / s, font) if s > 0 else 1
            else:
                lines += 1
                need_w = max(need_w, text_em(seg, font) * s)
        if isinstance(spacing, tuple):  # gian dong co dinh: khong thu
            line_h = max(spacing[1], s)
        else:
            line_h = s * spacing
        need_h += lines * line_h + (before + after) * scale
    return (need_w / w_pt if w_pt > 0 else 9.9,
            need_h / h_pt if h_pt > 0 else 9.9)


def _highlight_runs(tx_body):
    from lxml import etree

    n = 0
    for r in tx_body.iter(A + "r", A + "fld"):
        rpr = r.find(A + "rPr")
        if rpr is None:
            rpr = etree.Element(A + "rPr")
            r.insert(0, rpr)
        if rpr.find(A + "highlight") is not None:
            continue
        hl = etree.Element(A + "highlight")
        etree.SubElement(hl, A + "srgbClr", val="FFFF00")
        anchor = next((x for x in rpr if x.tag in (
            A + "uLnTx", A + "uLn", A + "uFillTx", A + "uFill",
            A + "latin", A + "ea", A + "cs", A + "sym",
            A + "hlinkClick", A + "hlinkMouseOver", A + "rtl",
            A + "extLst")), None)
        if anchor is not None:
            anchor.addprevious(hl)
        else:
            rpr.append(hl)
        n += 1
    return n


def _iter_text_bodies(root, ph_boxes, in_notes):
    """[(txBody, box_emu, ten_khung, id_khung, loai)] gom khung chu,
    khung trong nhom (ti le nhom), o bang. box None = khong biet
    khung (khong doan, dem rieng)."""
    out = []

    def walk(el, sx, sy):
        for child in el:
            tag = child.tag
            if tag == P + "grpSp":
                box = _xfrm_box(child)
                nsx, nsy = sx, sy
                pr = child.find(P + "grpSpPr")
                xf = pr.find(A + "xfrm") if pr is not None else None
                if xf is not None and box:
                    choff, chext = xf.find(A + "chOff"), xf.find(A + "chExt")
                    if chext is not None:
                        try:
                            nsx = sx * box[2] / max(1, int(chext.get("cx")))
                            nsy = sy * box[3] / max(1, int(chext.get("cy")))
                        except (TypeError, ValueError):
                            pass
                walk(child, nsx, nsy)
            elif tag == P + "sp":
                tb = child.find(P + "txBody")
                if tb is None:
                    continue
                c = child.find(f"{P}nvSpPr/{P}cNvPr")
                name = c.get("name") if c is not None else ""
                sid = c.get("id") if c is not None else ""
                box = _xfrm_box(child)
                if box is None:
                    key = _ph_key(child)
                    if key:
                        box = ph_boxes.get(key) or \
                            ph_boxes.get(("type", key[0]))
                if box:
                    box = (box[0], box[1], box[2] * sx, box[3] * sy)
                out.append((tb, box, name or "khung chữ", sid,
                            "notes" if in_notes else "shape",
                            (_ph_key(child) or ("", ""))[0]))
            elif tag == P + "graphicFrame":
                tbl = child.find(f".//{A}tbl")
                c = child.find(f"{P}nvGraphicFramePr/{P}cNvPr")
                name = (c.get("name") if c is not None else "") or "bảng"
                sid = c.get("id") if c is not None else ""
                fbox = _xfrm_box(child)
                if tbl is None:
                    continue
                cols = []
                grid = tbl.find(A + "tblGrid")
                if grid is not None:
                    for gc in grid.findall(A + "gridCol"):
                        try:
                            cols.append(int(gc.get("w")))
                        except (TypeError, ValueError):
                            cols.append(0)
                total_w = sum(cols) or (fbox[2] if fbox else 0)
                scale_x = (fbox[2] * sx / total_w) if fbox and total_w else sx
                rows = tbl.findall(A + "tr")
                total_h = 0
                for tr in rows:
                    try:
                        total_h += int(tr.get("h") or 0)
                    except ValueError:
                        pass
                scale_y = (fbox[3] * sy / total_h) if fbox and total_h else sy
                for ri, tr in enumerate(rows):
                    try:
                        rh = int(tr.get("h") or 0)
                    except ValueError:
                        rh = 0
                    for ci, tc in enumerate(tr.findall(A + "tc")):
                        tb = tc.find(A + "txBody")
                        if tb is None:
                            continue
                        cw = cols[ci] if ci < len(cols) else 0
                        box = (0, 0, cw * scale_x, rh * scale_y) \
                            if cw and rh else None
                        out.append((tb, box,
                                    f"{name} ô R{ri + 1}C{ci + 1}",
                                    f"{sid}:{ri}:{ci}", "table", ""))
            elif tag in (P + "pic", P + "cxnSp"):
                continue
            else:
                walk(child, sx, sy)

    sp_tree = root.find(P + "cSld/" + P + "spTree")
    if sp_tree is not None:
        walk(sp_tree, 1.0, 1.0)
    return out


def _body_text(tb):
    return "\n".join(
        "".join(t.text or "" for t in p.iter(A + "t"))
        for p in tb.findall(A + "p"))


def _fit_one_body(tb, box, theme, ph_type, in_notes, apply):
    """Do 1 khung: tra dict ket qua; apply=True thi sua tai cho
    (thu nho/xuong dong/vang), khung khong bao gio doi kich thuoc."""
    from lxml import etree

    from .office_fit import _font_obj

    text = _body_text(tb)
    res = {"text_chars": len(text.strip()), "action": "ok",
           "scale": 1.0, "overflow": 0.0, "wrap_changed": False}
    if not text.strip() or box is None:
        res["action"] = "no_box" if text.strip() else "empty"
        return res
    bp = tb.find(A + "bodyPr")
    def _ins(name, default):
        try:
            return int(bp.get(name)) if bp is not None and \
                bp.get(name) is not None else default
        except ValueError:
            return default

    w_pt = max(1.0, (box[2] - _ins("lIns", 91440)
                     - _ins("rIns", 91440)) / EMU_PER_PT)
    h_pt = max(1.0, (box[3] - _ins("tIns", 45720)
                     - _ins("bIns", 45720)) / EMU_PER_PT)
    paras = [_para_info(p, theme, ph_type, in_notes)
             for p in tb.findall(A + "p")]
    paras = [p for p in paras if p[0].strip() or True]
    font = next((p[2] for p in paras if p[2]), None)
    margin = MARGIN_FONT if _font_obj(font) is not None else MARGIN_ROUGH
    wrap = not (bp is not None and bp.get("wrap") == "none")
    fs0 = 1.0
    if bp is not None:
        na = bp.find(A + "normAutofit")
        if na is not None and (na.get("fontScale") or "").isdigit():
            fs0 = max(0.1, int(na.get("fontScale")) / 100000.0)
    # Co chu hieu luc hien tai = sz * fs0; do o scale tuong doi.
    eff = [(t, s * fs0, f, sp, b, a) for t, s, f, sp, b, a in paras]
    need = _body_need(eff, w_pt, h_pt, wrap, 1.0)
    res["overflow"] = round(max(need), 3)
    res["box_pt"] = [round(w_pt, 1), round(h_pt, 1)]
    if max(need) <= margin:
        return res

    def fits(scale, wrap_):
        return max(_body_need(eff, w_pt, h_pt, wrap_, scale)) <= 1.0

    # San thu nho la TUYET DOI 50% co goc: khung da thu san (fs0)
    # thi chi thu them toi 50% tong, chay lai khong thu nho dan.
    min_rel = min(1.0, MIN_FONT_SCALE / fs0) if fs0 > 0 else MIN_FONT_SCALE

    def best_scale(wrap_):
        if fits(1.0, wrap_):
            return 1.0
        lo, hi = min_rel, 1.0
        if not fits(lo, wrap_):
            return None
        for _ in range(24):
            mid = (lo + hi) / 2
            if fits(mid, wrap_):
                lo = mid
            else:
                hi = mid
        return lo

    scale = best_scale(wrap)
    wrap_changed = False
    if scale is None and not wrap:
        # Chu 1 dong tran ngang: bat xuong dong trong khung roi thu.
        scale2 = best_scale(True)
        if scale2 is not None:
            scale, wrap, wrap_changed = scale2, True, True
    yellow = False
    if scale is None:
        scale, yellow = min_rel, True
        if not wrap:
            wrap, wrap_changed = True, True
    res.update(action="yellow" if yellow else "shrink",
               scale=round(scale * fs0, 3), wrap_changed=wrap_changed)
    if not apply:
        return res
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
    if wrap_changed:
        bp.set("wrap", "square")
    if yellow:
        # Da vang san (buoc tu kiem cu) thi khong dem vang hai lan.
        res["already_yellow"] = tb.find(f".//{A}highlight") is not None
        res["yellow_runs"] = _highlight_runs(tb)
    return res


def _pptx_collect(data):
    """[(slide_no, kind, part, root, bodies)] + theme. kind:
    slide|notes. bodies tu _iter_text_bodies."""
    from lxml import etree

    theme = _theme_fonts(data)
    out = []
    for i, (part, notes, layout) in enumerate(_pptx_slide_parts(data), 1):
        ph_boxes = _layout_ph_boxes(data, layout)
        if part in data:
            root = etree.fromstring(data[part], parser=_parser())
            out.append((i, "slide", part, root,
                        _iter_text_bodies(root, ph_boxes, False)))
        if notes and notes in data:
            nroot = etree.fromstring(data[notes], parser=_parser())
            # Ghi chu: khung placeholder ke thua tu notesMaster
            # (rels cua trang ghi chu, thieu thi notesMaster duy
            # nhat trong goi); van thieu thi dem no_box, khong doan.
            nmaster = None
            for target, typ in _rels(data, notes).values():
                if typ.endswith("/notesMaster"):
                    nmaster = target
            if nmaster is None:
                cands = [n for n in sorted(data)
                         if re.match(r"ppt/notesMasters/[^/]+\.xml$", n)]
                nmaster = cands[0] if len(cands) == 1 else None
            out.append((i, "notes", notes, nroot,
                        _iter_text_bodies(
                            nroot, _layout_ph_boxes(data, nmaster), True)))
    return out, theme


def audit_pptx_overflow(src_path, dst_path):
    """Chi doc: liet ke khung tran o file dich so voi goc (khong sua).
    Tra bao cao nhu fit_pptx_overflow nhung applied=False."""
    return _pptx_overflow(src_path, dst_path, apply=False)


def fit_pptx_overflow(src_path, dst_path, report=None):
    """Kiem + sua tran khung PowerPoint tai cho tren dst_path.
    Tra bao cao {checked, shrunk, wrapped, yellow, preexisting,
    no_box, notes_checked, notes_yellow, items[], summary_vi}.
    items: tung khung co van de {slide, kind, shape, action, scale,
    overflow, reason_vi}. Loi bat ky: giu nguyen file, summary noi ro.
    """
    return _pptx_overflow(src_path, dst_path, apply=True, report=report)


def _pptx_overflow(src_path, dst_path, apply, report=None):
    from lxml import etree

    rep = {"checked": 0, "shrunk": 0, "wrapped": 0, "yellow": 0,
           "preexisting": 0, "no_box": 0, "notes_checked": 0,
           "notes_yellow": 0, "unchecked_chart": 0, "items": [],
           "applied": False, "summary_vi": ""}
    try:
        src_data, _ = _read_zip(src_path)
        dst_data, order = _read_zip(dst_path)
        src_text = {}
        src_coll, _t = _pptx_collect(src_data)
        for slide, kind, _part, _root, bodies in src_coll:
            for tb, _box, _name, sid, bkind, _ph in bodies:
                src_text[(slide, kind, sid, bkind)] = _body_text(tb)
        coll, theme = _pptx_collect(dst_data)
        changed_parts = {}
        for slide, kind, part, root, bodies in coll:
            # Bieu do/SmartArt: chu nam trong part rieng, khong do
            # khung o day - dem ro de bao cao khong noi qua.
            for gf in root.iter(P + "graphicFrame"):
                gd = gf.find(f".//{A}graphicData")
                uri = gd.get("uri") or "" if gd is not None else ""
                if "/chart" in uri or "/diagram" in uri:
                    rep["unchecked_chart"] += 1
            part_changed = False
            for tb, box, name, sid, bkind, ph_type in bodies:
                text = _body_text(tb)
                if not text.strip():
                    continue
                rep["checked"] += 1
                if kind == "notes":
                    rep["notes_checked"] += 1
                old = src_text.get((slide, kind, sid, bkind))
                changed = old is None or _norm_text(old) != _norm_text(text)
                res = _fit_one_body(tb, box, theme, ph_type,
                                    kind == "notes", apply and changed)
                where = (f"ghi chú trang chiếu {slide}" if kind == "notes"
                         else f"trang chiếu {slide}")
                if res["action"] == "no_box":
                    rep["no_box"] += 1
                    rep["items"].append({
                        "slide": slide, "kind": kind, "shape": name,
                        "action": "no_box", "scale": 1.0,
                        "overflow": res["overflow"],
                        "reason_vi": f"{where}, khung “{name}”: không "
                                     "đo được kích thước khung, giữ "
                                     "nguyên, cần xem bằng mắt"})
                    continue
                if res["action"] == "ok":
                    continue
                if not changed:
                    rep["preexisting"] += 1
                    rep["items"].append({
                        "slide": slide, "kind": kind, "shape": name,
                        "action": "preexisting", "scale": res["scale"],
                        "overflow": res["overflow"],
                        "reason_vi": f"{where}, khung “{name}”: chữ gốc "
                                     "đã tràn sẵn và không đổi, giữ "
                                     "nguyên như gốc"})
                    continue
                if res["action"] == "yellow":
                    rep["yellow"] += 1
                    if not res.get("already_yellow"):
                        rep["yellow_new"] = int(
                            rep.get("yellow_new") or 0) + 1
                    if kind == "notes":
                        rep["notes_yellow"] += 1
                    reason = (f"{where}, khung “{name}”: thu chữ còn "
                              f"{int(round(res['scale'] * 100))}% vẫn "
                              "tràn khung, đã tô vàng cả khung để soát")
                else:
                    rep["shrunk"] += 1
                    if res["scale"] >= 0.995 and res["wrap_changed"]:
                        reason = (f"{where}, khung “{name}”: đã bật "
                                  "xuống dòng trong khung cho vừa, "
                                  "không phải thu chữ (khung không đổi)")
                    else:
                        reason = (f"{where}, khung “{name}”: đã thu chữ "
                                  f"còn {int(round(res['scale'] * 100))}% "
                                  "cho vừa khung gốc (khung không đổi)")
                if res["wrap_changed"]:
                    rep["wrapped"] += 1
                    if res["scale"] < 0.995 or res["action"] == "yellow":
                        reason += "; đã bật xuống dòng trong khung"
                rep["items"].append({
                    "slide": slide, "kind": kind, "shape": name,
                    "action": res["action"], "scale": res["scale"],
                    "overflow": res["overflow"], "reason_vi": reason})
                part_changed = True
            if apply and part_changed:
                changed_parts[part] = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8",
                    standalone=True)
        if apply and changed_parts:
            new_data = dict(dst_data)
            new_data.update(changed_parts)
            # Ghi file tam + mo lai kiem tra TRUOC khi thay file dich:
            # file phai doc duoc, so trang chieu con du; hong thi giu
            # nguyen file dich cu.
            verify_path = dst_path + ".1692verify" + os.path.splitext(dst_path)[1]
            try:
                _write_zip_atomic(verify_path, new_data, order)
                from pptx import Presentation

                prs = Presentation(verify_path)
                n_slides = len(prs.slides._sldIdLst)
                if n_slides != len(_pptx_slide_parts(dst_data)):
                    raise ValueError("số trang chiếu thay đổi sau khi sửa")
                os.replace(verify_path, dst_path)
            finally:
                if os.path.exists(verify_path):
                    try:
                        os.remove(verify_path)
                    except OSError:
                        pass
            rep["applied"] = True
        parts = [f"PowerPoint: kiểm {rep['checked']} khung chữ "
                 f"(ghi chú {rep['notes_checked']})"]
        if rep["shrunk"]:
            parts.append(f"thu nhỏ {rep['shrunk']} khung cho vừa khung gốc")
        if rep["wrapped"]:
            parts.append(f"bật xuống dòng {rep['wrapped']} khung")
        if rep["yellow"]:
            parts.append(f"{rep['yellow']} khung thu hết mức vẫn tràn, "
                         "đã tô vàng")
        if rep["preexisting"]:
            parts.append(f"{rep['preexisting']} khung tràn sẵn từ gốc, "
                         "giữ nguyên")
        if rep["no_box"]:
            parts.append(f"{rep['no_box']} khung không đo được kích thước")
        if rep["unchecked_chart"]:
            parts.append(f"{rep['unchecked_chart']} biểu đồ/SmartArt "
                         "chưa đo được tràn chữ, cần xem bằng mắt")
        if not (rep["shrunk"] or rep["yellow"] or rep["preexisting"]
                or rep["no_box"]):
            parts.append("không khung nào tràn")
        rep["summary_vi"] = "; ".join(parts) + "."
        if isinstance(report, dict):
            report["pptx_overflow_1692"] = rep
            if rep["yellow"] or rep["shrunk"] or rep["wrapped"]:
                report.setdefault("warnings", []).append(rep["summary_vi"])
                for it in rep["items"]:
                    if it["action"] == "yellow":
                        report["warnings"].append(it["reason_vi"])
                report["flag_marks"] = int(report.get("flag_marks") or 0) \
                    + int(rep.get("yellow_new") or 0)
        return rep
    except Exception as e:  # noqa: BLE001 - giu file dich, bao ro
        rep["summary_vi"] = ("Không kiểm được tràn khung PowerPoint "
                             f"({type(e).__name__}); file dịch giữ nguyên, "
                             "hãy xem bằng mắt các khung chữ dài.")
        rep["error"] = str(e)
        if isinstance(report, dict):
            report["pptx_overflow_1692"] = rep
            report.setdefault("warnings", []).append(rep["summary_vi"])
        return rep


# ------------------------------------------- (2) dich uu tien mot phan
def _xlsx_sheets(data):
    """[(ten_sheet, part)] dung thu tu workbook."""
    from lxml import etree

    wb = "xl/workbook.xml"
    if wb not in data:
        return []
    root = etree.fromstring(data[wb], parser=_parser())
    rels = _rels(data, wb)
    out = []
    for sh in root.iter(S + "sheet"):
        rid = sh.get(R + "id")
        part = rels.get(rid, (None, None))[0]
        if part:
            out.append((sh.get("name") or part, part))
    return out


def _xlsx_shared_strings(data):
    from lxml import etree

    part = "xl/sharedStrings.xml"
    if part not in data:
        return []
    root = etree.fromstring(data[part], parser=_parser())
    return ["".join(t.text or "" for t in si.iter(S + "t"))
            for si in root.findall(S + "si")]


def _xlsx_sheet_cells(data, part, sst):
    """[(ref, chu)] o co chu trong 1 sheet (sst + inlineStr)."""
    from lxml import etree

    if part not in data:
        return []
    root = etree.fromstring(data[part], parser=_parser())
    out = []
    for c in root.iter(S + "c"):
        t = c.get("t")
        text = ""
        if t == "s":
            v = c.find(S + "v")
            try:
                idx = int((v.text or "").strip()) if v is not None else -1
            except ValueError:
                idx = -1
            text = sst[idx] if 0 <= idx < len(sst) else ""
        elif t == "inlineStr":
            is_el = c.find(S + "is")
            if is_el is not None:
                text = "".join(x.text or "" for x in is_el.iter(S + "t"))
        if text.strip():
            out.append((c.get("r") or "", text))
    return out


def _docx_sections(data):
    """[(tieu_de, [chu doan])] chia theo Heading 1/Title/outlineLvl 0.
    Phan truoc chuong dau la 1 muc rieng (khong mat chu)."""
    from lxml import etree

    part = "word/document.xml"
    if part not in data:
        return []
    # styleId -> outlineLvl tu styles.xml
    outline = {}
    if "word/styles.xml" in data:
        try:
            st = etree.fromstring(data["word/styles.xml"], parser=_parser())
            for s in st.iter(W + "style"):
                ol = s.find(f"{W}pPr/{W}outlineLvl")
                if ol is not None and (ol.get(W + "val") or "").isdigit():
                    outline[s.get(W + "styleId")] = int(ol.get(W + "val"))
        except Exception:  # noqa: BLE001
            pass
    root = etree.fromstring(data[part], parser=_parser())
    sections = [("Phần đầu", [])]
    for p in root.iter(W + "p"):
        # Chi doan cap than bai (khong lay doan trong hop chu long -
        # iter lay ca; hop chu thuong thuoc chuong chua no, chap nhan).
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        ppr = p.find(W + "pPr")
        is_head = False
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            sid = ps.get(W + "val") if ps is not None else ""
            ol = ppr.find(W + "outlineLvl")
            if outline.get(sid) == 0 or \
                    re.match(r"(Heading1|Title|Tiêuđề1)$", sid or "") or \
                    (ol is not None and ol.get(W + "val") == "0"):
                is_head = bool(text.strip())
        if is_head:
            sections.append((text.strip()[:80], []))
        if text.strip():
            sections[-1][1].append(text)
    return [(t, texts) for t, texts in sections if texts]


def list_units(path):
    """Don vi chon dich truoc: [{id, kind, label, texts, chars}].
    kind: sheet|slide|chapter. File khong ho tro -> []."""
    ext = os.path.splitext(str(path))[1].lower()
    try:
        data, _ = _read_zip(path)
    except Exception:  # noqa: BLE001
        return []
    units = []
    if ext == ".xlsx":
        sst = _xlsx_shared_strings(data)
        for i, (name, part) in enumerate(_xlsx_sheets(data)):
            texts = [t for _r, t in _xlsx_sheet_cells(data, part, sst)
                     if _has_letters(t)]
            units.append({"id": f"sheet:{i}", "kind": "sheet",
                          "label": f"Sheet “{name}”", "part": part,
                          "texts": texts,
                          "chars": sum(len(t) for t in texts)})
    elif ext == ".pptx":
        coll, _theme = _pptx_collect(data)
        by_slide = {}
        for slide, kind, _part, _root, bodies in coll:
            entry = by_slide.setdefault(slide, {"texts": [], "title": ""})
            for tb, _box, _name, _sid, _bk, ph in bodies:
                text = _body_text(tb)
                if text.strip() and _has_letters(text):
                    entry["texts"].append(text)
                    if kind == "slide" and not entry["title"] and \
                            ph in ("title", "ctrTitle"):
                        entry["title"] = _norm_text(text)[:60]
        for slide in sorted(by_slide):
            e = by_slide[slide]
            label = f"Trang chiếu {slide}"
            if e["title"]:
                label += f" — {e['title']}"
            units.append({"id": f"slide:{slide}", "kind": "slide",
                          "label": label, "slide": slide,
                          "texts": e["texts"],
                          "chars": sum(len(t) for t in e["texts"])})
    elif ext == ".docx":
        for i, (title, texts) in enumerate(_docx_sections(data)):
            texts = [t for t in texts if _has_letters(t)]
            units.append({"id": f"chapter:{i}", "kind": "chapter",
                          "label": f"Chương “{title}”", "texts": texts,
                          "chars": sum(len(t) for t in texts)})
    return units


def plan_partial(units, selected_ids):
    """Ke hoach dich uu tien: phan chon truoc, phan con lai sau
    (giu goc + vang khi xuat mot phan, dich tiep sau khong dich lai
    phan da xong). Tra dict kem summary_vi + tap chu 2 phan."""
    units = list(units or [])
    sel = [u for u in units if u["id"] in set(selected_ids or [])]
    rest = [u for u in units if u not in sel]
    prio_texts, rest_texts = set(), set()
    for u in sel:
        prio_texts.update(_norm_text(t) for t in u["texts"] if t.strip())
    for u in rest:
        rest_texts.update(_norm_text(t) for t in u["texts"] if t.strip())
    shared = prio_texts & rest_texts
    plan = {
        "selected": [u["id"] for u in sel],
        "selected_labels": [u["label"] for u in sel],
        "deferred": [u["id"] for u in rest],
        "deferred_labels": [u["label"] for u in rest],
        "order": [u["id"] for u in sel + rest],
        "priority_texts": prio_texts,
        "deferred_texts": rest_texts - prio_texts,
        "shared_texts": shared,
        "selected_chars": sum(u["chars"] for u in sel),
        "deferred_chars": sum(u["chars"] for u in rest),
        "units": units,
    }
    plan["summary_vi"] = (
        f"Dịch ưu tiên {len(sel)}/{len(units)} phần "
        f"({', '.join(plan['selected_labels']) or 'chưa chọn'}); "
        f"{len(rest)} phần còn lại giữ nguyên gốc + tô vàng "
        f"({plan['deferred_chars']} ký tự), dịch tiếp sau không "
        "dịch lại phần đã xong."
        + (f" {len(shared)} câu trùng cả hai phần: dịch một lần, "
           "dùng chung." if shared else ""))
    return plan


def resume_order(units, done_ids):
    """Thu tu dich tiep: phan chua xong theo thu tu goc; phan da
    xong khong dich lai (bo nho dich tra lai, 0 lan goi Google)."""
    done = set(done_ids or [])
    return [u["id"] for u in units or [] if u["id"] not in done]


class PriorityTranslator:
    """Boc translator that: chi gui dich doan thuoc phan da chon
    (hoac doan dung chung khong gan chac duoc); doan phan con lai
    giu nguyen goc, KHONG gui Google/Lens, dem ro de to vang + bao
    cao. Moi thuoc tinh/phuong thuc khac uy quyen cho translator
    that (cache_only, set_book_context, bo dem...)."""

    def __init__(self, inner, plan):
        object.__setattr__(self, "_1692_inner", inner)
        object.__setattr__(self, "_1692_prio",
                           set(plan.get("priority_texts") or ()))
        object.__setattr__(self, "_1692_deferred",
                           set(plan.get("deferred_texts") or ()))
        object.__setattr__(self, "stats1692", {
            "delegated": 0, "deferred": 0, "deferred_chars": 0,
            "shared": 0, "prefetch_kept": 0, "prefetch_deferred": 0})

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_1692_inner"), name)

    def __setattr__(self, name, value):
        if name.startswith("_1692") or name == "stats1692":
            object.__setattr__(self, name, value)
        else:
            setattr(object.__getattribute__(self, "_1692_inner"),
                    name, value)

    def decide1692(self, text):
        """'translate' | 'defer' | 'shared' cho 1 doan sap gui dich."""
        t = _norm_text(text)
        if not t:
            return "shared"
        prio = object.__getattribute__(self, "_1692_prio")
        deferred = object.__getattribute__(self, "_1692_deferred")
        if t in prio:
            return "translate"
        if t in deferred:
            return "defer"
        # Doan con (ngat dong/link/truong) cua 1 doan lon: gan theo
        # phan chua no; chua ca hai -> dich (khong thieu phan chon).
        if len(t) >= 4:
            in_prio = any(t in p for p in prio)
            in_def = any(t in d for d in deferred)
            if in_def and not in_prio:
                return "defer"
            if in_prio:
                return "translate"
        return "shared"

    def translate_text(self, text, *args, **kwargs):
        inner = object.__getattribute__(self, "_1692_inner")
        decision = self.decide1692(text)
        stats = object.__getattribute__(self, "stats1692")
        if decision == "defer":
            stats["deferred"] += 1
            stats["deferred_chars"] += len(str(text or ""))
            # Khong de bo dem loi cua lan dich truoc dinh sang doan nay.
            for attr in ("last_failed_paragraphs", "last_failed_chars"):
                try:
                    setattr(inner, attr, 0)
                except Exception:  # noqa: BLE001
                    pass
            return text
        stats["delegated"] += 1
        if decision == "shared":
            stats["shared"] += 1
        return inner.translate_text(text, *args, **kwargs)

    def prefetch_google(self, paras, *args, **kwargs):
        inner = object.__getattribute__(self, "_1692_inner")
        stats = object.__getattribute__(self, "stats1692")
        kept = []
        for p in paras or []:
            if self.decide1692(p) == "defer":
                stats["prefetch_deferred"] += 1
            else:
                kept.append(p)
        stats["prefetch_kept"] += len(kept)
        pre = getattr(inner, "prefetch_google", None)
        if pre is None or not kept:
            return 0
        return pre(kept, *args, **kwargs)


def _mark_pptx_deferred(data, plan):
    from lxml import etree

    deferred_slides = {u["slide"] for u in plan["units"]
                       if u["id"] in set(plan["deferred"])}
    deferred_texts = plan["deferred_texts"]
    coll, _theme = _pptx_collect(data)
    changed, counts = {}, {}
    for slide, kind, part, root, bodies in coll:
        if slide not in deferred_slides:
            continue
        n = 0
        dirty = False
        for tb, _box, _name, _sid, _bk, _ph in bodies:
            if _norm_text(_body_text(tb)) in deferred_texts:
                # Dem ca khung DA vang san (kiem tra ghi chu to vang
                # truoc do): phan chua dich van vang + dem du, khong
                # dem thieu chi vi vang den tu buoc kiem tra khac.
                already = any(
                    r.find(A + "rPr") is not None
                    and r.find(A + "rPr").find(A + "highlight") is not None
                    for r in tb.iter(A + "r", A + "fld"))
                if _highlight_runs(tb):
                    dirty = True
                    n += 1
                elif already:
                    n += 1
        if n:
            counts[slide] = counts.get(slide, 0) + n
        if dirty:
            changed[part] = etree.tostring(
                root, xml_declaration=True, encoding="UTF-8",
                standalone=True)
    return changed, counts


def _mark_xlsx_deferred(data, plan):
    """To vang o chua dich bang quy tac dinh dang co dieu kien TRUE
    (khong sua kieu o goc; bo vang: Home > Conditional Formatting >
    Clear Rules) - cung cach office.py to vang o can soat."""
    from lxml import etree

    deferred_parts = {u["part"]: u for u in plan["units"]
                      if u["id"] in set(plan["deferred"])}
    sst = _xlsx_shared_strings(data)
    refs_by_part = {}
    for part in deferred_parts:
        refs = [ref for ref, text in _xlsx_sheet_cells(data, part, sst)
                if ref and _norm_text(text) in plan["deferred_texts"]]
        if refs:
            refs_by_part[part] = refs
    if not refs_by_part or "xl/styles.xml" not in data:
        return {}, {}
    st = etree.fromstring(data["xl/styles.xml"], parser=_parser())
    dxfs = st.find(S + "dxfs")
    if dxfs is None:
        dxfs = etree.Element(S + "dxfs")
        after = next((ch for ch in st if isinstance(ch.tag, str)
                      and ch.tag.rsplit("}", 1)[-1] in
                      ("tableStyles", "colors", "extLst")), None)
        if after is not None:
            after.addprevious(dxfs)
        else:
            st.append(dxfs)
    dxf = etree.SubElement(dxfs, S + "dxf")
    pf = etree.SubElement(etree.SubElement(dxf, S + "fill"),
                          S + "patternFill", patternType="solid")
    etree.SubElement(pf, S + "fgColor", rgb="FFFFFF00")
    etree.SubElement(pf, S + "bgColor", rgb="FFFFFF00")
    dxf_id = len([d for d in dxfs if d.tag == S + "dxf"]) - 1
    dxfs.set("count", str(dxf_id + 1))
    changed = {"xl/styles.xml": etree.tostring(
        st, xml_declaration=True, encoding="UTF-8", standalone=True)}
    counts = {}
    for part, refs in refs_by_part.items():
        root = etree.fromstring(data[part], parser=_parser())
        pr = [int(r.get("priority")) for r in root.iter(S + "cfRule")
              if (r.get("priority") or "").isdigit()]
        cf = etree.Element(S + "conditionalFormatting",
                           sqref=" ".join(sorted(set(refs))))
        rule = etree.SubElement(cf, S + "cfRule", type="expression",
                                dxfId=str(dxf_id),
                                priority=str(max(pr, default=0) + 1))
        etree.SubElement(rule, S + "formula").text = "TRUE"
        after = next((ch for ch in root if isinstance(ch.tag, str)
                      and ch.tag.rsplit("}", 1)[-1] in
                      ("dataValidations", "hyperlinks", "printOptions",
                       "pageMargins", "pageSetup", "headerFooter",
                       "rowBreaks", "colBreaks", "extLst")), None)
        if after is not None:
            after.addprevious(cf)
        else:
            root.append(cf)
        changed[part] = etree.tostring(
            root, xml_declaration=True, encoding="UTF-8",
            standalone=True)
        counts[deferred_parts[part]["label"]] = len(set(refs))
    return changed, counts


def _mark_docx_deferred(data, plan):
    from lxml import etree

    part = "word/document.xml"
    if part not in data:
        return {}, {}
    root = etree.fromstring(data[part], parser=_parser())
    n = 0
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        if _norm_text(text) not in plan["deferred_texts"]:
            continue
        marked = False
        for r in p.iter(W + "r"):
            if not "".join(t.text or "" for t in r.iter(W + "t")).strip():
                continue
            rpr = r.find(W + "rPr")
            if rpr is None:
                rpr = etree.Element(W + "rPr")
                r.insert(0, rpr)
            hl = rpr.find(W + "highlight")
            if hl is None:
                hl = etree.SubElement(rpr, W + "highlight")
            hl.set(W + "val", "yellow")
            marked = True
        if marked:
            n += 1
    if not n:
        return {}, {}
    return {part: etree.tostring(root, xml_declaration=True,
                                 encoding="UTF-8", standalone=True)}, \
        {"chương chưa dịch": n}


def mark_deferred_yellow(dst_path, plan, report=None):
    """To vang dac phan chua dich trong file da xuat + dem tung phan.
    Tra {yellow, per_unit, summary_vi}. Loi: giu nguyen file, bao ro
    (phan chua dich van con trong bao cao dem, khong mat am tham)."""
    rep = {"yellow": 0, "per_unit": {}, "summary_vi": ""}
    ext = os.path.splitext(str(dst_path))[1].lower()
    try:
        data, order = _read_zip(dst_path)
        if ext == ".pptx":
            changed, counts = _mark_pptx_deferred(data, plan)
            rep["per_unit"] = {f"Trang chiếu {k}": v
                               for k, v in sorted(counts.items())}
        elif ext == ".xlsx":
            changed, rep["per_unit"] = _mark_xlsx_deferred(data, plan)
        elif ext == ".docx":
            changed, rep["per_unit"] = _mark_docx_deferred(data, plan)
        else:
            changed = {}
        rep["yellow"] = sum(rep["per_unit"].values())
        if changed:
            new_data = dict(data)
            new_data.update(changed)
            # Mo lai kiem tra file tam truoc khi thay file dich.
            verify_path = dst_path + ".1692verify" + os.path.splitext(dst_path)[1]
            try:
                _write_zip_atomic(verify_path, new_data, order)
                if ext == ".pptx":
                    from pptx import Presentation
                    Presentation(verify_path)
                elif ext == ".xlsx":
                    from openpyxl import load_workbook
                    load_workbook(verify_path).close()
                elif ext == ".docx":
                    from docx import Document
                    Document(verify_path)
                os.replace(verify_path, dst_path)
            finally:
                if os.path.exists(verify_path):
                    try:
                        os.remove(verify_path)
                    except OSError:
                        pass
        rep["summary_vi"] = (
            f"Phần chưa dịch giữ nguyên gốc + tô vàng {rep['yellow']} "
            f"chỗ ({', '.join(f'{k}: {v}' for k, v in rep['per_unit'].items()) or 'không có'}); "
            "dịch tiếp phần còn lại sau, phần đã xong không dịch lại.")
        if isinstance(report, dict):
            report["partial_1692"] = {
                "selected": plan["selected_labels"],
                "deferred": plan["deferred_labels"],
                "deferred_yellow": rep["yellow"],
                "per_unit": rep["per_unit"],
                "summary_vi": plan["summary_vi"] + " " + rep["summary_vi"]}
            report.setdefault("warnings", []).append(
                report["partial_1692"]["summary_vi"])
            report["flag_marks"] = int(report.get("flag_marks") or 0) \
                + rep["yellow"]
        return rep
    except Exception as e:  # noqa: BLE001
        rep["summary_vi"] = (
            "Chưa tô vàng được phần chưa dịch "
            f"({type(e).__name__}); phần đó vẫn giữ nguyên gốc và đã "
            "đếm trong báo cáo, hãy soát bằng mắt.")
        rep["error"] = str(e)
        if isinstance(report, dict):
            report.setdefault("warnings", []).append(rep["summary_vi"])
        return rep


# ------------------------------------------------- (3) dem dieu khien UI
_INTERACTIVE = ("TButton", "TMenubutton", "TCheckbutton",
                "TRadiobutton", "TCombobox", "TEntry", "TSpinbox",
                "Button", "Checkbutton", "Radiobutton", "Menubutton",
                "Entry", "Spinbox", "Listbox", "Treeview", "Text",
                "Scale", "TScale", "Scrollbar", "TScrollbar")


def count_controls(widget):
    """Dem dieu khien tuong tac duoi 1 widget (audit don giao dien):
    {total, by_class, labels[]}. Chi dem widget dang duoc quan ly
    bo cuc (pack/grid/place) hoac la con cua Notebook - dieu khien
    an han (chua dat len man hinh) khong tinh, ghi rieng hidden."""
    by_class, labels, hidden = {}, [], 0

    def walk(w):
        nonlocal hidden
        for child in w.winfo_children():
            cls = child.winfo_class()
            try:
                managed = bool(child.winfo_manager())
            except Exception:  # noqa: BLE001
                managed = False
            if cls in _INTERACTIVE:
                if managed:
                    by_class[cls] = by_class.get(cls, 0) + 1
                    try:
                        text = str(child.cget("text") or "")
                    except Exception:  # noqa: BLE001
                        text = ""
                    if text:
                        labels.append(text)
                else:
                    hidden += 1
            walk(child)

    walk(widget)
    return {"total": sum(by_class.values()), "by_class": by_class,
            "labels": labels, "hidden": hidden}
