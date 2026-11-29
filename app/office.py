"""Dich tai lieu Office (DOCX / XLSX / PPTX) GIU NGUYEN DINH DANG.

Nguyen tac giong dich PDF giu bo cuc: dich DE LEN dung vi tri cu, khong
tao file moi tu dau:
  - DOCX: dich tung doan (ke ca trong bang, header/footer), viet ban dich
    vao run dau tien (giu font/co chu/dam/nghieng/mau), xoa cac run con lai.
    Kieu doan, bang, anh, danh sach giu nguyen. Chi sua text trong w:t:
    field (w:fldChar/w:instrText), break/tab, anh inline trong run duoc
    giu nguyen 100%.
  - XLSX: chi dich o chu co chu cai; o so, ngay, cong thuc giu nguyen 100%.
    Dinh dang o (font, mau, can le, do rong cot) tu dong giu nguyen vi
    chi doi gia tri o; o rich-text giu font cua doan dau; tieu de bieu
    do / tieu de truc cung duoc dich.
  - PPTX: dich tung doan trong text frame va bang cua moi slide (ke ca
    shape gom nhom), giu nguyen vi tri, co chu, mau chu cua run dau tien.
    So slide, layout, anh, hieu ung giu nguyen. Tieu de bieu do va
    tieu de truc cung duoc dich.

Anh (PNG/JPG/...): da duoc xu ly o pipeline chinh cua GUI - OCR tung trang
anh roi dich nhu trang sach scan (xem gui._process_image_file).
"""

import hashlib
import os
import re

OFFICE_EXTS = (".docx", ".xlsx", ".pptx")

LETTER_RE = re.compile(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _has_letters(text):
    return bool(LETTER_RE.search(text or ""))


def _needs_translation(text):
    """Doan/o chi that su co chu can dich?
    Chi co so + don vi (12.5 kg), ma container (MSKU1234567), ma HS,
    ten thuoc... thi KHONG gui dich - giu nguyen 100%. Kiem tra bang
    cach bao ve het cac mau do (y khoa + logistics) roi xem con chu
    that nao khong."""
    if not _has_letters(text):
        return False
    from .logistics import protect_logistics_text
    from .medical import protect_medical_text

    prot, _ = protect_medical_text(text)
    prot, _ = protect_logistics_text(prot)
    prot = re.sub(r"__SD\s*\d+\s*__", "", prot, flags=re.IGNORECASE)
    return bool(LETTER_RE.search(prot))


def _translate_para_text(para_text, translator, opts):
    """Dich 1 doan van. Tra ve ban dich hoac None neu khong can dich."""
    if not _needs_translation(para_text):
        return None
    sink = opts.get("_g_sink")  # realfix G: dict do translate_office tao
    rv0 = _tr_counter(translator, "review_count")
    nr0 = _tr_counter(translator, "num_reject_count")
    try:
        try:
            out = translator.translate_text(
                para_text,
                opts["src_lang"],
                opts["dst_lang"],
                opts.get("glossary", {}),
                opts.get("specialty", "general"),
            )
        except RuntimeError as e:
            # realfix G (P-F3): giu ban goc vi SO lech -> noi ro ly do, khong ma loi.
            if "E-NUM-01" in str(e):
                from . import i18n
                from .pdf_translate import _num_detail_text

                if isinstance(sink, dict):
                    sink["num_kept"] = sink.get("num_kept", 0) + 1
                raise RuntimeError(
                    i18n.STRINGS["vi"]["warn_num_kept_original"].format(a=_num_detail_text(e))
                ) from e
            raise
    except Exception as _e:
        if isinstance(sink, dict) and getattr(_e, "offline_missing", False):
            sink["offline_missing"] = True  # FIXI-P2 (H-2): (3) thieu bo dich offline
        # FIXC (G2 muc 6, B2): MOI loi dich (cong chat luong chan ban offline,
        # E-NUM-01 giu goc vi so lech, mat mang...) deu phai dem - doan giu
        # goc nay CAN Google dich lai khi co mang, nhu ben PDF (loi_dich).
        if isinstance(sink, dict):
            sink["failed"] = sink.get("failed", 0) + 1
            # FIXI-P2 (G3h H-3): so ky tu goc can dich -> do bao phu that cua file Office
            sink["src_chars"] = sink.get("src_chars", 0) + len(para_text)
        raise
    # FIXJ-P (AUDIT_FIXHI M-2): o XLSX / ghi chu / doan co nhieu doan con ('\n\n'):
    # translate_text GIU GOC doan con loi ma KHONG raise (chi raise khi MOI doan con
    # loi) -> doc last_failed_paragraphs/last_failed_chars de dem TRUNG THUC (bao
    # phu < 100%, canh bao "dich duoc mot phan", N3 ghi viec nang cap qua 'failed').
    _lf = int(getattr(translator, "last_failed_paragraphs", 0) or 0)
    if isinstance(sink, dict) and _lf > 0:
        _fc = int(getattr(translator, "last_failed_chars", 0) or 0)
        _fc = min(len(para_text), max(_fc, 1))
        sink["failed"] = sink.get("failed", 0) + 1
        sink["partial"] = sink.get("partial", 0) + 1
        sink["partial_paras"] = sink.get("partial_paras", 0) + _lf
        sink["src_chars"] = sink.get("src_chars", 0) + len(para_text)
        sink["ok_chars"] = sink.get("ok_chars", 0) + len(para_text) - _fc
        if getattr(getattr(translator, "last_failure", None), "offline_missing", False):
            sink["offline_missing"] = True
    elif isinstance(sink, dict) and (out or "").strip():
        sink["src_chars"] = sink.get("src_chars", 0) + len(para_text)
        sink["ok_chars"] = sink.get("ok_chars", 0) + len(para_text)
    if isinstance(sink, dict):
        if _tr_counter(translator, "num_reject_count") > nr0:
            sink["num_fallback"] = sink.get("num_fallback", 0) + 1
        if _tr_counter(translator, "review_count") > rv0:
            from .quality import symbol_diff

            sink.setdefault("review_items", []).append(
                {"page": None, "block": "", "src": para_text, "dst": out or "",
                 "symbols": " ".join(symbol_diff(para_text, out or "")) or "?"}
            )
    return out.strip() or None


def _tr_counter(translator, name):
    """realfix G: bo dem tren translator (+ .fallback) - 0 neu chua co."""
    n = getattr(translator, name, 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, name, 0) or 0
    return n if isinstance(n, int) else 0


def _all_para_runs(para, skip_links=False):
    """Tat ca run cua 1 doan DOCX theo dung thu tu XML.
    para.runs cua python-docx KHONG gom run nam trong w:hyperlink
    (chu trong link se khong bi xoa, dinh lai o cuoi doan dich).
    Mo rong: xuong ca w:fldSimple (field), w:smartTag, w:sdt/w:sdtContent,
    w:ins (chu them vao theo doi thay doi) - chu o do truoc day khong
    bao gio duoc doc/ghi. KHONG xuong w:del (chu bi xoa) va w:txbxContent
    (textbox: doan trong do duoc duyet rieng, xuong nua se dich chong
    va pha cau truc). Doan khong phai DOCX (vd: PPTX) tra ve [] de
    _write_para_runs dung fallback para.runs."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    if para._p.tag != qn("w:p"):
        return []
    _DESCEND = {
        qn("w:hyperlink"),
        qn("w:fldSimple"),
        qn("w:smartTag"),
        qn("w:sdt"),
        qn("w:sdtContent"),
        qn("w:ins"),
    }

    def _collect(el):
        for child in el:
            if child.tag == qn("w:r"):
                out.append(Run(child, para))
            elif child.tag in _DESCEND and not (skip_links and child.tag == qn("w:hyperlink")):
                _collect(child)

    out = []
    _collect(para._p)
    return out


def _insert_run_text_content(r_el, text, idx):
    """Chen noi dung text vao run DOCX tai vi tri idx, giu nguyen cac
    con khac (w:br, w:tab, w:fldChar, w:drawing...). '\n' -> w:br,
    '\t' -> w:tab (giong cach python-docx tu chuyen khi gan Run.text)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for part in re.split(r"(\n|\t)", text):
        if part == "\n":
            r_el.insert(idx, OxmlElement("w:br"))
            idx += 1
        elif part == "\t":
            r_el.insert(idx, OxmlElement("w:tab"))
            idx += 1
        elif part:
            t_el = OxmlElement("w:t")
            if part[0] in " " or part[-1] in " ":
                t_el.set(qn("xml:space"), "preserve")
            t_el.text = part
            r_el.insert(idx, t_el)
            idx += 1


def _strip_plain_breaks(r_el):
    """Xoa break/tab 'tran' (khong thuoc tinh) trong 1 run DOCX.
    Run.text doc ra w:br/w:cr -> '\\n', w:tab/w:ptab -> '\\t' nen cac
    ky tu nay da nam trong ban dich va se duoc tao lai o run dau
    (_insert_run_text_content); khong xoa thi break/tab bi NHAN DOI.
    w:br co thuoc tinh (vd: page break w:type='page') duoc giu."""
    from docx.oxml.ns import qn

    for tag in ("w:br", "w:cr", "w:tab", "w:ptab", "w:noBreakHyphen"):
        for el in r_el.findall(qn(tag)):
            if len(el.attrib) == 0:
                r_el.remove(el)


def _set_run_text(run, text):
    """Gan text cho 1 run DOCX CHI o muc w:t: xoa cac w:t cu, chen
    text moi vao dung cho do. Khong dong den w:rPr, w:br, w:tab,
    w:fldChar, w:instrText, w:drawing trong run."""
    from docx.oxml.ns import qn

    r_el = run._r
    t_els = r_el.findall(qn("w:t"))
    if not t_els:
        _insert_run_text_content(r_el, text, len(r_el))
        return
    idx = list(r_el).index(t_els[0])
    for t_el in t_els:
        r_el.remove(t_el)
    _insert_run_text_content(r_el, text, idx)


def _clear_run_text(run):
    """Xoa text cua 1 run DOCX (chi w:t), giu nguyen moi thu khac."""
    from docx.oxml.ns import qn

    for t_el in run._r.findall(qn("w:t")):
        t_el.text = ""


def _write_failed(opts, text):
    """FIXI-P2 (G3h H-3): doan DA dich nhung KHONG ghi duoc vao file -> van giu
    ban goc = CHUA DICH (dem nhu doan that bai, tru khoi ky tu da dich)."""
    sink = (opts or {}).get("_g_sink")
    if isinstance(sink, dict):
        sink["failed"] = sink.get("failed", 0) + 1
        sink["ok_chars"] = max(0, sink.get("ok_chars", 0) - len(text or ""))


def _link_runs(para):
    """FIXP (USER 20:29): moi w:hyperlink cua doan -> danh sach run BEN TRONG link. Chu link
    duoc dich RIENG va viet lai TRONG link (truoc day bi gop vao run dau cua doan -> link con
    lai RONG chu = mat lien ket)."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    if para._p.tag != qn("w:p"):
        return []
    out = []
    for hl in para._p.iter(qn("w:hyperlink")):
        if next(hl.iterancestors(qn("w:p")), None) is not para._p:
            continue  # link cua doan long ben trong (khung chu) - duyet rieng
        runs = [Run(r, para) for r in hl.iter(qn("w:r"))]
        if runs:
            out.append(runs)
    return out


def _keep_edge_breaks(src, trans):
    """FIXP: ngat dong / tab o DAU hoac CUOI doan goc (w:br, w:tab) bi bo dich cat mat khi strip
    -> them lai (truoc day mat im lang 1 w:br cuoi doan)."""
    if not trans:
        return trans
    lead = re.match(r"^\s*", src).group(0)
    trail = re.search(r"\s*$", src).group(0)
    if any(c in lead for c in "\n\t") and not trans.startswith(lead):
        trans = lead + trans.lstrip()
    if any(c in trail for c in "\n\t") and not trans.endswith(trail):
        trans = trans.rstrip() + trail
    return trans


def _keep_edge_ws(src, trans):
    """FIXS-5: doan con (giua 2 moc) - giu khoang trang dau/cuoi cua ban goc ('Page ' -> 'Trang ', khong dinh so)."""
    if not trans:
        return trans
    lead = re.match(r"^\s*", src).group(0)
    trail = re.search(r"\s*$", src).group(0)
    core = trans.strip()
    # tab / ngat dong: bo dich co the da dua vao giua ban dich -> chi them lai phan con THIEU (khong nhan doi)
    for ch in "\n\t":
        extra = core.count(ch) + lead.count(ch) + trail.count(ch) - src.count(ch)
        while extra > 0 and ch in lead:
            lead = lead.replace(ch, "", 1)
            extra -= 1
        while extra > 0 and ch in trail:
            trail = trail[::-1].replace(ch, "", 1)[::-1]
            extra -= 1
    return lead + core + trail


# FIXS-5 (Office kieu that, 29/11): MOC khong phai chu trong doan - chu KHONG duoc vuot qua.
# Truoc day ca doan duoc dich 1 cuc roi don vao 1 run -> ket qua truong PAGE/NUMPAGES/PAGEREF bi xoa
# (so thanh chu tinh, moi trang in cung so), dau chu thich / anh trong dong / lien ket bi day ra cuoi cau,
# ngat dong a:br (Excel/PowerPoint) bi don. Gio: CHIA doan tai moc, dich + viet tung doan con tai cho.
_ATOMIC_FIELDS = frozenset((
    "PAGE", "NUMPAGES", "SECTIONPAGES", "SECTION", "PAGEREF", "NOTEREF", "SEQ", "DATE", "TIME", "CREATEDATE",
    "SAVEDATE", "PRINTDATE", "EDITTIME", "NUMWORDS", "NUMCHARS", "FILESIZE", "LISTNUM", "AUTONUM", "AUTONUMLGL",
    "AUTONUMOUT", "REVNUM", "=",
))
_W_RUN_TEXTLIKE = frozenset(("rPr", "t", "br", "cr", "tab", "ptab", "noBreakHyphen", "softHyphen",
                             "lastRenderedPageBreak"))
_W_P_IGNORE = frozenset(("pPr", "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "proofErr",
                         "permStart", "permEnd", "sdtPr", "sdtEndPr", "customXmlInsRangeStart", "customXmlInsRangeEnd",
                         "customXmlDelRangeStart", "customXmlDelRangeEnd", "moveFromRangeStart", "moveFromRangeEnd",
                         "moveToRangeStart", "moveToRangeEnd"))


def _field_kw(instr):
    s = (instr or "").strip()
    if s.startswith("="):
        return "="
    return s.split(None, 1)[0].upper() if s else ""


def _ln(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _docx_items(el, para, out):
    """Run cua doan theo thu tu XML; None = MOC (lien ket, truong don gian, cong thuc, ban xoa, phan tu la...)."""
    from docx.text.run import Run

    for ch in el:
        n = _ln(ch)
        if not n or n in _W_P_IGNORE:
            continue
        if n == "r":
            out.append(Run(ch, para))
        elif n == "fldSimple":
            out.append(None)
            from docx.oxml.ns import qn

            if _field_kw(ch.get(qn("w:instr"))) not in _ATOMIC_FIELDS:
                _docx_items(ch, para, out)  # ket qua co chu (vd HYPERLINK): doan con rieng
                out.append(None)
        elif n in ("smartTag", "sdt", "sdtContent", "ins"):
            _docx_items(ch, para, out)
        else:
            out.append(None)  # hyperlink (dich rieng), oMath, del, ... -> chu khong vuot qua
    return out


def _docx_segments(items):
    """Chia run thanh DOAN CON giua cac moc: truong (fldChar/instrText), ket qua truong so trang/ngay
    (giu nguyen), run chua anh/chu thich/ky hieu..., moc None. Tra [[Run,...], ...]."""
    segs, cur, stack = [], [], []

    def flush():
        if cur:
            segs.append(list(cur))
            cur.clear()

    for it in items:
        if it is None:
            flush()
            continue
        kids = [c for c in it._r if isinstance(c.tag, str)]
        names = [_ln(c) for c in kids]
        if "fldChar" in names or "instrText" in names:
            flush()
            for c, n in zip(kids, names):
                if n == "fldChar":
                    t = c.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fldCharType")
                    if t == "begin":
                        stack.append({"instr": "", "sep": False, "atomic": False})
                    elif t == "separate" and stack:
                        stack[-1]["sep"] = True
                        stack[-1]["atomic"] = _field_kw(stack[-1]["instr"]) in _ATOMIC_FIELDS
                    elif t == "end" and stack:
                        stack.pop()
                elif n == "instrText" and stack and not stack[-1]["sep"]:
                    stack[-1]["instr"] += c.text or ""
            continue
        if any(f["atomic"] or not f["sep"] for f in stack):
            flush()  # ket qua truong so trang / ngay... (hoac ma truong): giu nguyen, la moc
            continue
        if any(n not in _W_RUN_TEXTLIKE for n in names):
            flush()  # run co anh / dau chu thich / ky hieu...: doan con rieng cua chinh no
            if "t" in names:
                segs.append([it])
            continue
        if names and names != ["rPr"]:
            cur.append(it)
    flush()
    return segs


def _write_para_runs(para, new_text, runs=None):
    """Viet ban dich vao run CHUA TEXT dau tien (giu dinh dang), xoa
    text cac run chua text con lai.
    CHI sua w:t, KHONG bao gio gan Run.text: Run.text goi
    clear_content() nen xoa sach moi thu trong run - field
    (w:fldChar/w:instrText) chet thanh text tinh, w:br/w:tab bay,
    anh inline (w:drawing) o run sau bi xoa khoi file. Run khong co
    w:t (chi chua field marker / anh / break) duoc giu nguyen 100%.
    Doan PPTX (a:r, khong co w:t) dung duong cu Run.text."""
    from docx.oxml.ns import qn

    if runs is None:
        runs = _all_para_runs(para, skip_links=True) or list(para.runs)
    if not runs:
        para.add_run(new_text)
        return
    text_runs = []
    for r in runs:
        try:
            is_docx_run = r._r.tag == qn("w:r")
        except Exception:
            is_docx_run = False
        if is_docx_run:
            if r._r.findall(qn("w:t")):
                text_runs.append(r)
        else:
            text_runs.append(r)
    if not text_runs:
        para.add_run(new_text)
        return
    # Break/tab goc chi nam trong ban dich (qua Run.text) - xoa ban
    # goc o MOI run truoc khi viet de khong bi nhan doi; ban dich se
    # tao lai chung o run dau tien. Chi ap dung run DOCX.
    for r in runs:
        try:
            if r._r.tag == qn("w:r"):
                _strip_plain_breaks(r._r)
        except Exception:
            pass
    # FIXP (USER 20:29): ban dich vao run co NHIEU CHU NHAT (dinh dang chiem da so cua doan)
    # - truoc day vao run DAU: 1 tu dam dau doan lam CA DOAN dich thanh chu dam.
    first = max(text_runs, key=lambda r: len((r.text or "").strip()))
    if first._r.tag == qn("w:r"):
        _set_run_text(first, new_text)
    else:
        first.text = new_text
    for r in text_runs:
        if r is first:
            continue
        if r._r.tag == qn("w:r"):
            _clear_run_text(r)
        else:
            r.text = ""


# ------------------------------------------------------------------ DOCX
class _PartHolder:
    """Doi tuong cha gia cho Paragraph nam o part phu (footnotes,
    endnotes, comments): python-docx Paragraph chi can parent.part."""

    def __init__(self, part):
        self.part = part


def translate_docx(src_path, dst_path, translator, opts, progress=None):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    doc = Document(src_path)
    report = {"kind": "docx", "translated": 0, "skipped": 0, "warnings": []}
    # Header/footer dung chung giua cac section: cung 1 doan w:p xuat
    # hien o ca 2 section - dich 1 lan, lan 2 bo qua (khong dich chong).
    # LUU Y: khong dung id(para._p) lam khoa - _p la proxy tam cua lxml,
    # bi thu hoi roi id tai su dung cho element khac (loi that: doan
    # header bi bo qua hoac dich 2 lan tuy tien). Khoa on dinh la
    # (ten part, duong dan XPath) cua doan.
    _seen = set()

    def _para_key(para):
        try:
            return (str(para.part.partname), para._p.getroottree().getpath(para._p))
        except Exception:
            return None

    def _para(para):
        key = _para_key(para)
        if key is not None:
            if key in _seen:
                return
            _seen.add(key)
        # Doc text tu run (ke ca run trong w:fldSimple/w:sdt...):
        # para.text cua python-docx chi gop run con TRUC TIEP nen chu
        # trong field/content-control truoc day doc ra "" va bi bo qua.
        _links = _link_runs(para)
        for _lr in _links:  # chu trong lien ket: dich rieng, viet lai trong link
            # FIXS-5: so trang PAGEREF trong link muc luc la MOC (khong keo vao chu tieu de)
            _lsegs = _docx_segments(_lr)
            for _seg in _lsegs:
                _lt = "".join(r.text for r in _seg)
                if not _lt.strip():
                    continue
                try:
                    _ltr = _translate_para_text(_lt, translator, opts)
                    if _ltr is None:
                        report["skipped"] += 1
                        continue
                    _fix = _keep_edge_ws if len(_lsegs) > 1 else _keep_edge_breaks
                    _write_para_runs(para, _fix(_lt, _ltr), runs=_seg)
                    report["translated"] += 1
                except Exception as e:  # noqa: BLE001 - link giu chu goc
                    report["warnings"].append(f"Không dịch được đoạn '{_lt[:40]}...': {e}")
        # FIXS-5: chia doan tai MOC (truong so trang, dau chu thich, anh trong dong, lien ket, cong thuc...):
        # moi doan con dich + viet TAI CHO -> chu khong vuot qua moc (truoc day ca doan don vao 1 run).
        segs = _docx_segments(_docx_items(para._p, para, []))
        multi = len(segs) > 1
        any_tr = any_skip = False
        for seg in segs:
            text = "".join(r.text for r in seg)
            if not text.strip():
                continue
            try:
                trans = _translate_para_text(text, translator, opts)
            except Exception as e:
                # 1 doan loi khong duoc giet ca file (XLSX da lam vay).
                report["warnings"].append(f"Không dịch được đoạn '{text[:40]}...': {e}")
                continue
            if trans is None:
                any_skip = True
                continue
            try:
                _write_para_runs(para, (_keep_edge_ws if multi else _keep_edge_breaks)(text, trans), runs=seg)
                any_tr = True
            except Exception as e:
                _write_failed(opts, text)
                report["warnings"].append(f"Không ghi được đoạn '{text[:40]}...': {e}")
        if any_tr:
            report["translated"] += 1
        elif any_skip:
            report["skipped"] += 1
        elif not segs or not any("".join(r.text for r in sg).strip() for sg in segs):
            return
        if progress:
            progress(report["translated"] + report["skipped"], 0)

    # Duyet MOI w:p trong body (de quy): gom doan thuong, bang (ke ca
    # bang long), w:sdt (content control), textbox (w:txbxContent).
    # doc.paragraphs truoc day bo sot tat ca cac truong hop nay.
    for p_el in doc.element.body.iter(qn("w:p")):
        _para(Paragraph(p_el, doc))
    # Duyet MOI part header/footer CO THAT trong goi (moi loai: mac dinh / trang dau /
    # trang chan), MOI w:p (de quy: bang / content-control / textbox).
    # FIXP: truoc day doc section.header/.footer -> python-docx TU TAO header/footer moi
    # cho section chua co (file dich them part + tham chieu ma ban goc khong co), va bo
    # sot header/footer trang dau / trang chan (giu tieng goc im lang).
    for part in doc.part.package.iter_parts():
        if re.search(r"/word/(header|footer)\d*\.xml$", str(part.partname)) and hasattr(part, "element"):
            holder = _PartHolder(part)
            for p_el in part.element.iter(qn("w:p")):
                _para(Paragraph(p_el, holder))
    # Footnotes / endnotes / comments: part rieng, truoc day khong
    # bao gio duoc duyet - chu thich duoi trang khong duoc dich.
    # LUU Y: python-docx map cac part nay sang Part THUONG (khong co
    # .element) nen phai parse blob va ghi lai bang tay - doc .element
    # la bo qua im lang (loi that: test footnotes van khong dich).
    for part in doc.part.package.iter_parts():
        name = str(part.partname)
        if not (
            name.endswith("footnotes.xml")
            or name.endswith("endnotes.xml")
            or name.endswith("comments.xml")
        ):
            continue
        write_back = None
        try:
            root = part.element
        except Exception:
            try:
                from docx.oxml import parse_xml
                from lxml import etree

                root = parse_xml(part.blob)

                def _write_back(part=part, root=root):
                    part._blob = etree.tostring(
                        root, xml_declaration=True, encoding="UTF-8", standalone=True
                    )

                write_back = _write_back
            except Exception:
                continue
        holder = _PartHolder(part)
        for p_el in root.iter(qn("w:p")):
            _para(Paragraph(p_el, holder))
        if write_back is not None:
            write_back()
    doc.save(dst_path)
    return report


# ------------------------------------------------------------------ XLSX
def _translate_xlsx_chart_title(title, translator, opts, report, where):
    """Dich tieu de bieu do / tieu de truc XLSX (openpyxl Title).
    Chi dich khi tieu de la rich-text tu go (tx.rich); tieu de tham
    chieu o (tx.strRef) thi tu dich theo o do, khong dong vao."""
    if title is None:
        return
    try:
        rich = getattr(getattr(title, "tx", None), "rich", None)
        if rich is None:
            return
        runs = [r for p in (getattr(rich, "p", None) or []) for r in (getattr(p, "r", None) or [])]
        full = "".join(getattr(r, "t", "") or "" for r in runs)
        if not full.strip() or not runs:
            return
        trans = _translate_para_text(full, translator, opts)
        if trans is None:
            report["skipped"] += 1
            return
        runs[0].t = trans
        for r in runs[1:]:
            r.t = ""
        report["translated"] += 1
    except Exception as e:
        # FIXJ-P (AUDIT m-3): truoc day chen 'chart'/'axis' (tieng Anh) vao cau vi
        # -> "tieu de bieu do chart". Gio cau rieng cho tieu de truc, co mau en/fr.
        if where == "axis":
            report["warnings"].append(f"Không dịch được tiêu đề trục biểu đồ: {e}")
        else:
            report["warnings"].append(f"Không dịch được tiêu đề biểu đồ: {e}")


def translate_xlsx(src_path, dst_path, translator, opts, progress=None):
    from openpyxl import load_workbook
    from openpyxl.cell.rich_text import CellRichText, TextBlock

    # rich_text=True: o rich-text (nhieu font trong 1 o) giu nguyen
    # dang CellRichText; mac dinh False se ep thanh str thuong va
    # mat het dinh dang in dam/co chu/mau cua tung doan.
    wb = load_workbook(src_path, rich_text=True)
    report = {"kind": "xlsx", "translated": 0, "skipped": 0, "warnings": []}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                # Cong thuc, so, ngay: khong bao gio dich (nhung o do
                # van co the co ghi chu - xu ly ghi chu o duoi).
                if cell.data_type != "f" and isinstance(cell.value, (str, CellRichText)):
                    # CellRichText KHONG phai str (openpyxl 3.1): phai
                    # kiem tra rieng, neu khong o rich-text bi bo qua
                    # im lang. str(cell.value) = text ghep cac block.
                    if not _has_letters(str(cell.value)):
                        report["skipped"] += 1
                    else:
                        try:
                            trans = _translate_para_text(str(cell.value), translator, opts)
                            if trans is not None:
                                if isinstance(cell.value, CellRichText) and len(cell.value):
                                    # Giu dinh dang cua doan text dau
                                    # tien (dam/co/mau) cho ca ban dich,
                                    # nhu quy tac run-dau cua DOCX.
                                    cell.value = CellRichText(TextBlock(cell.value[0].font, trans))
                                else:
                                    cell.value = trans
                                report["translated"] += 1
                            else:
                                report["skipped"] += 1
                        except Exception as e:
                            report["warnings"].append(f"Không dịch được ô {cell.coordinate}: {e}")
                # Ghi chu cua o (comment): truoc day khong duoc dich -
                # ghi chu huong dan trong bang tinh bi bo sot.
                comment = cell.comment
                if comment is not None and (comment.text or "").strip():
                    try:
                        trans = _translate_para_text(comment.text, translator, opts)
                        if trans is not None:
                            comment.text = trans
                            report["translated"] += 1
                        else:
                            report["skipped"] += 1
                    except Exception as e:
                        report["warnings"].append(
                            f"Không dịch được ghi chú ở ô {cell.coordinate}: {e}"
                        )
                if progress:
                    progress(report["translated"] + report["skipped"], 0)
        # Tieu de bieu do / tieu de truc: truoc day khong duoc dich.
        for chart in getattr(ws, "_charts", []):
            _translate_xlsx_chart_title(
                getattr(chart, "title", None), translator, opts, report, "chart"
            )
            for axis in (getattr(chart, "x_axis", None), getattr(chart, "y_axis", None)):
                if axis is not None:
                    _translate_xlsx_chart_title(
                        getattr(axis, "title", None), translator, opts, report, "axis"
                    )
    wb.save(dst_path)
    return report


# ------------------------------------------------------------------ DO NO HARM (FIXP)
# FIXP (user 2026-11-28 18:56 "do no harm"): openpyxl doc + ghi lai TOAN BO file XLSX
# -> lang le BO nhung thu no khong hieu: khung chu / hinh ve (xdr:sp, textbox),
# sparkline, slicer, dinh dang co dieu kien x14... (do that: textbox "Warning note"
# MAT khoi file dich, 0 canh bao). Chot: dem doi tuong truoc/sau trong goi Office;
# mat -> XLSX dich lai bang duong XML TAI CHO (chi sua chu trong sharedStrings /
# inlineStr / ghi chu / khung chu / tieu de bieu do, moi phan khac chep NGUYEN BYTE);
# van mat (hoac DOCX/PPTX mat - python-docx/pptx sua tai cho nen khong ky vong) ->
# GIU NGUYEN FILE GOC + bao ro, khong tinh la da dich.
_DNH_OFFICE_TAGS = (
    "pic", "sp", "wsp", "cxnSp", "grpSp", "graphicFrame", "tbl", "oMath", "chart",
    "drawing", "sparkline", "slicer", "conditionalFormatting", "dataValidation",
    "hyperlink", "mergeCell", "tablePart", "txbx", "txbxContent",
)


_DNH_GEO_TAGS = frozenset(("extent", "posOffset", "off", "ext", "chOff", "chExt", "col", "colOff", "row", "rowOff",
                           "effectExtent", "anchor", "inline"))


def _office_objects(path):
    """Dem doi tuong 'khong phai chu' trong goi Office: {ten: so}. media/* tinh theo
    so file anh; the XML tinh theo local-name (moi namespace). Loi doc -> None."""
    import zipfile

    from lxml import etree

    want = set(_DNH_OFFICE_TAGS)
    out = {}
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                low = n.lower()
                if "/media/" in low and not low.endswith("/"):
                    out["media"] = out.get("media", 0) + 1
                    continue
                if not low.endswith(".xml") or low.startswith("docprops/") or low == "[content_types].xml":
                    continue
                try:
                    root = etree.fromstring(z.read(n), parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
                except Exception:  # noqa: BLE001
                    continue
                for el in root.iter():
                    tag = el.tag
                    if not isinstance(tag, str):
                        continue
                    ln = tag.rsplit("}", 1)[-1]
                    if ln in want:
                        out[ln] = out.get(ln, 0) + 1
                    if ln in _DNH_GEO_TAGS:
                        # vi tri / kich thuoc doi tuong phai giu y het goc
                        sig = "geo:" + ln + repr(sorted(el.attrib.items())) + ((el.text or "").strip() if len(el) == 0 else "")
                        out[sig] = out.get(sig, 0) + 1
            for n in z.namelist():
                if "/media/" in n.lower() and not n.endswith("/"):
                    h = "media:" + hashlib.sha1(z.read(n)).hexdigest()  # noi dung anh phai y het goc
                    out[h] = out.get(h, 0) + 1
    except Exception:  # noqa: BLE001
        return None
    return out


def _office_lost(src, dst):
    """Danh sach doi tuong bi MAT (dst it hon src). [] = du. Khong doc duoc -> ['?']."""
    a, b = _office_objects(src), _office_objects(dst)
    if a is None:
        return []  # goc khong doc duoc: khong co gi de so (python-docx da mo duoc)
    if b is None:
        return ["?"]
    return sorted(k for k, v in a.items() if b.get(k, 0) < v)


_XLSX_TEXT_PARTS = re.compile(
    r"^xl/(sharedStrings\.xml|worksheets/[^/]+\.xml|comments[^/]*\.xml|comments/[^/]+\.xml|drawings/[^/]+\.xml|charts/[^/]+\.xml|threadedComments/[^/]+\.xml|diagrams/(data|drawing)[^/]*\.xml)$",
    re.I,
)


def _a_needs_seg(p):
    """FIXS-5: doan DrawingML <a:p> co ngat dong a:br / truong a:fld / phan tu la (cong thuc...) -> chia doan."""
    return any(_ln(c) not in ("r", "pPr", "endParaRPr") for c in p if isinstance(c.tag, str))


def _a_write_line(line, text):
    """Viet ban dich 1 dong vao a:t cua run NHIEU CHU NHAT (dinh dang chiem da so), cac a:t khac rong."""
    ts = [(r, t) for r in line for t in r.findall(_NS_A + "t")]
    if not ts:
        return False
    best = max(line, key=lambda r: len("".join(t.text or "" for t in r.findall(_NS_A + "t")).strip()))
    tgt = next(t for r, t in ts if r is best)
    for _r, t in ts:
        t.text = text if t is tgt else ""
    return True


def _a_para_segmented(p, translator, opts, report, progress=None, warn=None):
    """FIXS-5: dich <a:p> co moc TAI CHO. Doan con = phan giua 2 moc (a:fld, phan tu la); trong doan con, dong
    tach boi a:br: dich ca doan con (noi '\\n') - ban dich giu dung so dong -> moi dong vao dung cho; khong
    giu (Google hay gop dong) -> dich TUNG dong. a:br / a:fld / thuoc tinh giu nguyen vi tri."""
    import copy

    segs, seg, line = [], [], []
    for ch in p:
        n = _ln(ch)
        if n == "r":
            line.append(ch)
        elif n == "br":
            seg.append(line)
            line = []
        elif n in ("pPr", "endParaRPr") or not n:
            continue
        else:
            seg.append(line)
            segs.append(seg)
            seg, line = [], []
    seg.append(line)
    segs.append(seg)

    def _txt(ln_):
        return "".join(t.text or "" for r in ln_ for t in r.findall(_NS_A + "t"))

    def _one(text):
        try:
            return _translate_para_text(text, translator, opts), None
        except Exception as e:  # noqa: BLE001
            return None, e

    changed = skipped = False
    for lines in segs:
        texts = [_txt(x) for x in lines]
        if not any(_has_letters(t) for t in texts):
            continue
        done = False
        if len([t for t in texts if t.strip()]) > 1:
            sink = opts.get("_g_sink")
            snap = copy.deepcopy(sink) if isinstance(sink, dict) else None
            joined = "\n".join(texts)
            tr, err = _one(joined)
            parts = tr.split("\n") if tr else None
            if parts is not None and len(parts) == len(lines):
                for x, src_t, t in zip(lines, texts, parts):
                    if src_t.strip() and _has_letters(src_t):
                        changed = _a_write_line(x, _keep_edge_ws(src_t, t)) or changed
                done = True
            elif isinstance(sink, dict):
                sink.clear()
                sink.update(snap)  # thu lai tung dong: khong dem 2 lan
        if done:
            continue
        for x, src_t in zip(lines, texts):
            if not (src_t.strip() and _has_letters(src_t)):
                continue
            tr, err = _one(src_t)
            if err is not None:
                report["warnings"].append(warn.format(e=err) if warn else f"Không dịch được đoạn '{src_t[:40]}...': {err}")
                continue
            if tr is None:
                skipped = True
                continue
            changed = _a_write_line(x, _keep_edge_ws(src_t, tr)) or changed
    if changed:
        report["translated"] += 1
        if progress:
            progress(report["translated"] + report["skipped"], 0)
    elif skipped:
        report["skipped"] += 1
    return changed


def _xml_unit_translate(unit, rtag, ttag, translator, opts, report, progress=None, warn=None):
    """Dich 1 don vi chu XML (doan <a:p> / chuoi <si> / ghi chu <text>) TAI CHO: ban dich
    vao the chu dau tien (giu dinh dang run dau), the sau rong. ttag None = chinh phan tu
    la chu thuan (vd <text> cua ghi chu threaded/PPTX cu). Chi doi .text - cau truc giu nguyen."""
    if ttag is None:
        ts = [unit] if len(unit) == 0 else []
    elif rtag == _NS_A + "r" and _a_needs_seg(unit):
        # FIXS-5: ngat dong a:br / truong a:fld -> dich TAI CHO tung doan con / dong
        return _a_para_segmented(unit, translator, opts, report, progress, warn)
    else:
        runs = [r for r in unit if r.tag == rtag]
        ts = [t for r in runs for t in r.findall(ttag)] if runs else unit.findall(ttag)
    if not ts:
        return False
    text = "".join(t.text or "" for t in ts)
    if not text.strip() or not _has_letters(text):
        report["skipped"] += 1
        return False
    try:
        trans = _translate_para_text(text, translator, opts)
    except Exception as e:  # noqa: BLE001
        # cau rieng cho tieu de bieu do / truc (mau warn_i18n co san, FIXJ-P m-3)
        report["warnings"].append(warn.format(e=e) if warn else f"Không dịch được đoạn '{text[:40]}...': {e}")
        return False
    if trans is None:
        report["skipped"] += 1
        return False
    # FIXS-5: ban dich vao a:t/t cua run NHIEU CHU NHAT (dinh dang chiem da so, giong DOCX/PPTX) - truoc day
    # vao run DAU: o / khung chu bat dau bang 1 tu dam ('Warning:', 'Notes:') -> ca cau dich thanh chu dam.
    tgt = max(ts, key=lambda t: len((t.text or "").strip()))
    tgt.text = trans
    if ttag is not None and (trans != trans.strip() or "\n" in trans):
        tgt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for t in ts:
        if t is not tgt:
            t.text = ""
    report["translated"] += 1
    if progress:
        progress(report["translated"] + report["skipped"], 0)
    return True


_NS_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _xml_units(root, name):
    """Cac don vi chu can dich trong 1 phan XML cua goi Office (theo ten phan)."""
    low = name.lower()
    S, A, C = _NS_S, _NS_A, _NS_C
    if low.startswith("xl/"):
        if low.endswith("sharedstrings.xml"):
            return [(si, S + "r", S + "t") for si in root.iter(S + "si")]
        if low.startswith("xl/worksheets/"):
            return [(is_, S + "r", S + "t") for is_ in root.iter(S + "is")]
        if low.startswith("xl/threadedcomments/"):
            return [(el, None, None) for el in root.iter() if isinstance(el.tag, str) and el.tag.endswith("}text")]
        if "/comments" in low or low.startswith("xl/comments"):
            return [(tx, S + "r", S + "t") for tx in root.iter(S + "text")]
        if low.startswith("xl/drawings/"):
            return [(p, A + "r", A + "t") for p in root.iter(A + "p")]
    if "/charts/" in low:
        return [(p, A + "r", A + "t") for rich in root.iter(C + "rich") for p in rich.iter(A + "p")]
    if "/diagrams/" in low:  # SmartArt: du lieu (data*) + ban ve dung san (drawing*)
        return [(p, A + "r", A + "t") for p in root.iter(A + "p")]
    if low.startswith("ppt/comments/"):
        units = [(p, A + "r", A + "t") for p in root.iter(A + "p")]  # binh luan moi (modernComment)
        units += [(el, None, None) for el in root.iter() if isinstance(el.tag, str) and el.tag.endswith("}text")]
        return units
    return []


def _chart_title_warn(unit):
    """Doan nam trong tieu de bieu do / tieu de truc -> mau canh bao rieng (giong duong cu)."""
    el = unit.getparent()
    while el is not None:
        ln = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if ln == "title":
            par = el.getparent()
            pln = par.tag.rsplit("}", 1)[-1] if par is not None else ""
            if pln in ("valAx", "catAx", "dateAx", "serAx"):
                return "Không dịch được tiêu đề trục biểu đồ: {e}"
            return "Không dịch được tiêu đề biểu đồ: {e}"
        el = el.getparent()
    return None


def _inplace_xml_pass(src_path, dst_path, parts_re, translator, opts, report, progress=None):
    """Chep goi Office src -> dst NGUYEN BYTE; chi phan khop parts_re duoc dich chu tai cho."""
    import zipfile

    from lxml import etree

    with zipfile.ZipFile(src_path) as zin, zipfile.ZipFile(dst_path, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if parts_re.match(info.filename):
                try:
                    root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
                    changed = False
                    for unit, rtag, ttag in _xml_units(root, info.filename):
                        warn = _chart_title_warn(unit) if "/charts/" in info.filename.lower() else None
                        changed = _xml_unit_translate(unit, rtag, ttag, translator, opts, report, progress, warn) or changed
                    if changed:
                        data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                except etree.XMLSyntaxError:
                    pass  # phan XML hong: chep nguyen (khong dich phan do)
            zout.writestr(info, data, compress_type=info.compress_type)


def translate_xlsx_inplace(src_path, dst_path, translator, opts, progress=None):
    """FIXP: dich XLSX TAI CHO o muc XML - chep nguyen byte moi phan cua goi, chi
    thay chu trong: chuoi dung chung (<si>), o inlineStr (<is>), ghi chu (<comment>,
    threaded), doan van trong khung chu/hinh (<a:p> o xl/drawings), chu bieu do (<c:rich>).
    Cong thuc / so / ngay khong nam trong cac cho do -> 100% giu."""
    report = {"kind": "xlsx", "translated": 0, "skipped": 0, "warnings": [], "inplace": True}
    _inplace_xml_pass(src_path, dst_path, _XLSX_TEXT_PARTS, translator, opts, report, progress)
    # Dau/chan trang in (&C.. &P &D: ma dinh dang lan trong chu) - chua dich: GIU GOC + BAO
    # (truoc day ca duong openpyxl cung bo qua im lang).
    n_hf = _xlsx_header_footer_texts(src_path)
    if n_hf:
        report["warnings"].append(f"{n_hf} đầu trang/chân trang Excel giữ nguyên bản gốc vì chưa hỗ trợ dịch phần này (chưa dịch)")
        report["hf_kept"] = n_hf
    return report


def _xlsx_header_footer_texts(path):
    """So dau/chan trang (oddHeader/evenFooter/...) co CHU CAI that (bo ma &X)."""
    import zipfile

    rx = re.compile(r"<(?:\w+:)?(?:odd|even|first)(?:Header|Footer)>([^<]*)<", re.I)
    n = 0
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.lower().startswith("xl/worksheets/") and name.lower().endswith(".xml"):
                    for m in rx.finditer(z.read(name).decode("utf-8", "replace")):
                        txt = re.sub(r"&(?:\"[^\"]*\"|\d+|[A-Za-z]|&)", " ", m.group(1))
                        if _has_letters(txt):
                            n += 1
    except Exception:  # noqa: BLE001
        return 0
    return n


# DOCX/PPTX: python-docx / python-pptx KHONG dich SmartArt (word|ppt/diagrams), bieu do
# DOCX (word/charts) va binh luan PPTX (ppt/comments) -> truoc day giu tieng goc IM LANG.
# Luot phu tren file da dich: chi sua chu trong cac phan nay, moi thu khac chep nguyen byte.
# (Bieu do PPTX da dich tieu de qua python-pptx -> KHONG dich lai de tranh dich chong.)
_EXTRA_TEXT_PARTS = {
    ".docx": re.compile(r"^word/(diagrams/(data|drawing)[^/]*\.xml|charts/chart[^/]*\.xml)$", re.I),
    ".pptx": re.compile(r"^ppt/(diagrams/(data|drawing)[^/]*\.xml|comments/[^/]+\.xml)$", re.I),
}


def _translate_extra_parts(path, ext, translator, opts, report, progress=None):
    import zipfile

    rx = _EXTRA_TEXT_PARTS.get(ext)
    if rx is None:
        return
    with zipfile.ZipFile(path) as z:
        if not any(rx.match(n) for n in z.namelist()):
            return
    tmp2 = path + ".x"
    try:
        _inplace_xml_pass(path, tmp2, rx, translator, opts, report, progress)
        os.replace(tmp2, path)
    finally:
        if os.path.exists(tmp2):
            os.remove(tmp2)


# Phan tu CHUA CHU: noi dung ben trong duoc phep doi (ban dich); the + thuoc tinh cua
# chinh no van phai giu. Moi thu NGOAI cac phan tu nay phai giong goc tuyet doi.
_TEXT_HOLDERS = frozenset(("p", "si", "is", "text"))
# FIXP (USER 20:29): BEN TRONG doan van cung phai giu: thuoc tinh doan (pPr) + moc khong phai
# chu (tham chieu chu thich / binh luan, lien ket, anh trong dong, truong, dau trang, ngat dong,
# tab, cong thuc toan). Lien ket phai con CHU (link rong = mat). Dung chung scripts/office_compare.py.
_INNER_ANCHORS = frozenset((
    "footnoteReference", "endnoteReference", "commentReference", "commentRangeStart", "commentRangeEnd",
    "hyperlink", "hlinkClick", "drawing", "pict", "object", "fldChar", "instrText", "fldSimple", "fld",
    "bookmarkStart", "bookmarkEnd", "br", "tab", "sym", "oMath", "oMathPara", "AlternateContent",
    "footnoteRef", "endnoteRef", "separator", "continuationSeparator", "ptab", "noBreakHyphen",
))


def _holder_inner(el):
    from lxml import etree

    anc, ppr, empty_links = {}, b"", 0
    for d in el.iter():
        if not isinstance(d.tag, str):
            continue
        ln = d.tag.rsplit("}", 1)[-1]
        if ln in _INNER_ANCHORS:
            anc[ln] = anc.get(ln, 0) + 1
            if ln == "hyperlink" and not "".join(d.itertext()).strip():
                empty_links += 1
        elif ln == "pPr" and d.getparent() is el:
            ppr = etree.tostring(d, method="c14n")
    return tuple(sorted(anc.items())), ppr, empty_links


def _office_skeleton_diff(src, dst):
    """So 'khung' goi Office: ten moi phan; phan nhi phan giong byte; phan XML giong
    goc NGOAI vung chu (the, thuoc tinh, so luong, thu tu, gia tri so/vi tri...).
    Tra ve danh sach phan khac (rong = giu du). Khong doc duoc dst -> ['?']."""
    import zipfile

    from lxml import etree

    XS = "{http://www.w3.org/XML/1998/namespace}space"

    def _skel(data):
        root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
        out = []

        def walk(el, depth):
            if not isinstance(el.tag, str):
                return
            ln = el.tag.rsplit("}", 1)[-1]
            if ln in _TEXT_HOLDERS:
                out.append((depth, el.tag, "TEXT", _holder_inner(el)))
                return
            attrs = tuple(sorted((k, v) for k, v in el.attrib.items() if k != XS))
            txt = (el.text or "").strip() if ln != "t" else ""
            out.append((depth, el.tag, attrs, txt))
            for ch in el:
                walk(ch, depth + 1)

        walk(root, 0)
        return out

    try:
        za, zb = zipfile.ZipFile(src), zipfile.ZipFile(dst)
    except Exception:  # noqa: BLE001
        return ["?"]
    diff = []
    with za, zb:
        nb = set(zb.namelist())
        for n in za.namelist():
            if n.endswith("/"):
                continue
            if n not in nb:
                diff.append(n)
                continue
            if n.lower().startswith("docprops/"):
                continue  # thong tin tai lieu (ngay sua...) - thu vien tu cap nhat
            a, b = za.read(n), zb.read(n)
            if a == b:
                continue
            if not n.lower().endswith((".xml", ".rels", ".vml")):
                diff.append(n)
                continue
            try:
                ka, kb = _skel(a), _skel(b)
                if n.lower().endswith(".rels") or n == "[Content_Types].xml":
                    ka, kb = sorted(ka), sorted(kb)  # danh sach khong thu tu (thu vien ghi lai theo thu tu khac)
                if ka != kb:
                    diff.append(n)
            except Exception:  # noqa: BLE001
                diff.append(n)
    return diff


def _holder_sig(el):
    """Chu ky ngoai-chu cua 1 don vi chu: moc ben trong + doi tuong (hinh, khung chu...) + vi tri/kich thuoc."""
    objs = []
    for d in el.iter():
        if not isinstance(d.tag, str):
            continue
        ln = d.tag.rsplit("}", 1)[-1]
        if ln in _DNH_GEO_TAGS:
            objs.append("geo:" + ln + repr(sorted(d.attrib.items())) + ((d.text or "").strip() if len(d) == 0 else ""))
        elif ln in _DNH_OFFICE_TAGS:
            objs.append(ln)
    return _holder_inner(el), tuple(sorted(objs))


def _revert_bad_holders(ea, eb):
    """Di song song cay goc ea / cay dich eb. Ngoai vung chu phai giong het (the, thuoc tinh,
    so con, chu); o moi DON VI CHU (doan / chuoi / ghi chu) ma ben trong khac goc (moc lien ket,
    chu thich, anh trong dong, ngat dong, thuoc tinh doan...) -> thay don vi dich bang BAN GOC.
    Tra (dong_bo_duoc, so_don_vi_tra_ve_goc, so_don_vi_da_dich_trong_vung)."""
    import copy

    XS = "{http://www.w3.org/XML/1998/namespace}space"
    if not isinstance(ea.tag, str) or not isinstance(eb.tag, str):
        return ea.tag == eb.tag, 0, 0
    if ea.tag != eb.tag:
        return False, 0, 0
    ln = ea.tag.rsplit("}", 1)[-1]
    if ln in _TEXT_HOLDERS:
        if _holder_sig(ea) != _holder_sig(eb):
            par = eb.getparent()
            if par is None:
                return False, 0, 0
            par.replace(eb, copy.deepcopy(ea))
            return True, 1, 0
        return True, 0, int("".join(ea.itertext()) != "".join(eb.itertext()))
    if tuple(sorted((k, v) for k, v in ea.attrib.items() if k != XS)) != \
            tuple(sorted((k, v) for k, v in eb.attrib.items() if k != XS)):
        return False, 0, 0
    if ln != "t" and (ea.text or "").strip() != (eb.text or "").strip():
        return False, 0, 0
    ca, cb = [c for c in ea if isinstance(c.tag, str)], [c for c in eb if isinstance(c.tag, str)]
    nrev = ntr = 0
    if len(ca) == len(cb):
        snap = copy.deepcopy(eb)
        okall = True
        for a, b in zip(ca, cb):
            ok, r, t = _revert_bad_holders(a, b)
            if not ok:
                okall = False
                break
            nrev += r
            ntr += t
        if okall:
            return True, nrev, ntr
        # 1 con khong dong bo duoc -> tra cac con cua nut nay ve ban dich ban dau roi can hang theo trinh tu
        for c in list(eb):
            eb.remove(c)
        for c in list(snap):
            eb.append(c)
        cb = [c for c in eb if isinstance(c.tag, str)]
        nrev = ntr = 0
    # FIXP-FIN (luat user 21:47/21:56 "boi cho do thoi"): con khac so luong / khong dong bo -> CAN HANG
    # con theo trinh tu (khoa = khung ngoai-chu). Con khop -> giu ban dich (de quy); con goc bi mat /
    # bi doi -> chep lai DUNG con do tu goc; con thua (ban dich them) -> bo. Don vi giu goc = con nho
    # nhat khong dong bo duoc (1 hinh ve / 1 khung chu), khong phai ca phan.
    return _align_children(ea, eb, ca, cb)


def _skel_key(el):
    """Khoa ngoai-chu cua 1 nut de can hang: don vi chu -> chu ky moc/doi tuong ben trong (chu da dich
    khong lam lech); nut khac -> the + thuoc tinh + khoa cac con."""
    XS = "{http://www.w3.org/XML/1998/namespace}space"
    if not isinstance(el.tag, str):
        return ("#", str(el.tag))
    ln = el.tag.rsplit("}", 1)[-1]
    if ln in _TEXT_HOLDERS:
        return ("H", el.tag, _holder_sig(el))
    return (el.tag, tuple(sorted((k, v) for k, v in el.attrib.items() if k != XS)),
            "" if ln == "t" else (el.text or "").strip(),
            tuple(_skel_key(c) for c in el if isinstance(c.tag, str)))


def _units_in(el):
    """So don vi chu co chu trong cay goc (de bao/tru so da dich); hinh ve khong chu -> 1."""
    n = sum(1 for d in el.iter() if isinstance(d.tag, str) and d.tag.rsplit("}", 1)[-1] in _TEXT_HOLDERS
            and "".join(d.itertext()).strip())
    return max(1, n)


def _align_children(ea, eb, ca, cb):
    import copy
    import difflib

    if any(not isinstance(c.tag, str) for c in eb):
        return False, 0, 0  # co comment / PI giua cac con -> khong can hang (an toan: giu goc ca nut cha)
    ka, kb = [_skel_key(c) for c in ca], [_skel_key(c) for c in cb]
    ops = difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes()
    new, nrev, ntr = [], 0, 0
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for a, b in zip(ca[i1:i2], cb[j1:j2]):
                holder = eb  # b dang nam trong eb; de quy co the thay b bang ban goc
                idx = list(holder).index(b)
                ok, r, t = _revert_bad_holders(a, b)
                cur = holder[idx]
                if ok:
                    new.append(cur)
                    nrev += r
                    ntr += t
                else:
                    new.append(copy.deepcopy(a))
                    nrev += _units_in(a)
        else:
            for a in ca[i1:i2]:  # con goc bi mat / doi khong ghep duoc -> chep lai tu goc
                new.append(copy.deepcopy(a))
                nrev += _units_in(a)
            # con thua cua ban dich (j1:j2 khong ghep) -> bo
    tail = eb[-1].tail if len(eb) else None
    for c in list(eb):
        eb.remove(c)
    for c in new:
        eb.append(c)
    if len(eb) and tail is not None:
        eb[-1].tail = tail
    return True, nrev, ntr


def _dnh_office_repair(src_path, tmp_path, diff, report):
    """FIXP (luat user 21:47/21:56 "boi cho do thoi"): ban dich lam sai/mat o MOT so cho ->
    giu goc DUNG don vi chu do (doan / o / khung chu), phan khac cua file van dich; phan
    khong dong bo duoc theo don vi -> giu goc DUNG phan do (vd 1 sheet, 1 bieu do). Kiem lai
    ca goi: con mat/sai -> tra None (nguoi goi giu goc ca file). Tra danh sach (phan, so don vi)."""
    import zipfile

    from lxml import etree

    if diff and "?" in diff:
        return None
    za = zipfile.ZipFile(src_path)
    zb = zipfile.ZipFile(tmp_path)
    fixed, kept = {}, []
    with za, zb:
        names_b = set(zb.namelist())
        # moi phan khac byte (khong chi phan khung XML khac: kich thuoc hinh nam TRONG doan)
        cand = [n for n in za.namelist() if not n.endswith("/") and not n.lower().startswith("docprops/")
                and (n not in names_b or za.read(n) != zb.read(n))]
        for n in cand:
            a = za.read(n)
            if n.lower().endswith(".rels") or n == "[Content_Types].xml":
                fixed[n] = a  # danh sach quan he / kieu phan: ban dich khong them gi -> dung ban goc (khong phai chu)
                continue
            if n not in names_b or not n.lower().endswith((".xml", ".vml")):
                fixed[n] = a
                kept.append((n, 0))
                continue
            b = zb.read(n)
            done = False
            try:
                prs = etree.XMLParser(resolve_entities=False, huge_tree=True)
                ra, rb = etree.fromstring(a, parser=prs), etree.fromstring(b, parser=prs)
                ok, nrev, _ntr = _revert_bad_holders(ra, rb)
                if ok and not nrev:
                    continue  # phan nay chi khac o chu da dich - dung
                if ok and nrev:
                    head = b[: b.find(b"?>") + 2] if b.lstrip().startswith(b"<?xml") else b""
                    body = etree.tostring(rb, encoding="UTF-8", xml_declaration=False)
                    fixed[n] = (head + (b"\r\n" if head and b"\r\n" in b[:200] else b"\n" if head else b"") + body)
                    kept.append((n, nrev))
                    done = True
            except Exception:  # noqa: BLE001
                done = False
            if not done:
                # khong khoanh duoc vao don vi chu -> giu goc DUNG phan nay; dem so don vi da dich bi bo
                try:
                    ra = etree.fromstring(a, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
                    rb = etree.fromstring(b, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
                    ta = [("".join(e.itertext())) for e in ra.iter() if isinstance(e.tag, str)
                          and e.tag.rsplit("}", 1)[-1] in _TEXT_HOLDERS]
                    tb = [("".join(e.itertext())) for e in rb.iter() if isinstance(e.tag, str)
                          and e.tag.rsplit("}", 1)[-1] in _TEXT_HOLDERS]
                    nd = sum(1 for x, y in zip(ta, tb) if x != y) + abs(len(ta) - len(tb))
                except Exception:  # noqa: BLE001
                    nd = 0
                fixed[n] = a
                kept.append((n, nd or -1))
        out = tmp_path + ".dnh"
        with zipfile.ZipFile(out, "w") as zo:
            for info in zb.infolist():
                data = fixed.pop(info.filename, None)
                zo.writestr(info, data if data is not None else zb.read(info.filename))
            for n, data in fixed.items():  # phan bi mat han o ban dich -> chep lai tu goc
                zo.writestr(za.getinfo(n), data)
    os.replace(out, tmp_path)
    if _office_lost(src_path, tmp_path) or _office_skeleton_diff(src_path, tmp_path):
        return None
    return kept


def _report_office_units(kept, report):
    """Bao rieng tung phan / so don vi chu giu goc; tru khoi so da dich."""
    from .warn_i18n import wmsg

    n_units = 0
    for part, n in kept:
        if n > 0:
            n_units += n
            report["warnings"].append(wmsg("office_dnh_units", n=n, part=part))
        else:
            report["warnings"].append(wmsg("office_dnh_part", part=part))
    tr = int(report.get("translated", 0) or 0)
    dec = min(tr, n_units)
    report["translated"] = tr - dec
    report["kept_blocks"] = int(report.get("kept_blocks", 0) or 0) + dec
    report["dnh_kept_units"] = [{"part": p, "units": n} for p, n in kept]


def _keep_original_office(src_path, tmp_path, lost, report):
    """Ban dich lam MAT doi tuong -> file dich = BAN GOC (chep nguyen) + bao ro."""
    import shutil

    shutil.copyfile(src_path, tmp_path)
    report["dnh_kept_file"] = True
    report["dnh_lost"] = list(lost)
    report["kept_blocks"] = int(report.get("translated", 0) or 0)
    report["translated"] = 0
    # Cau = mau warn_i18n office_dnh_kept (en/fr); ten doi tuong chi ghi o dnh_lost + nhat ky.
    report["warnings"].append(
        "GIỮ NGUYÊN BẢN GỐC cả file vì bản dịch sẽ làm mất hoặc sai lệch hình, khung chữ, bảng hay định dạng"
        " của file gốc - file này KHÔNG tính là đã dịch"
    )


# ------------------------------------------------------------------ PPTX
def _iter_pptx_shapes(shapes):
    """Duyet de quy ca shape gom nhom."""
    for shape in shapes:
        yield shape
        if shape.shape_type == 6:  # GROUP
            yield from _iter_pptx_shapes(shape.shapes)


def _pptx_title_has_rich(title):
    """Tieu de bieu do co chu tu go (c:tx/c:rich)? .text_frame se TU THEM c:rich vao
    tieu de tu dong / tham chieu o -> doi cau truc goc (FIXP). Khong doc duoc -> False."""
    el = getattr(title, "_element", None)
    try:
        return el is not None and el.tx_rich is not None
    except Exception:  # noqa: BLE001
        return False


def translate_pptx(src_path, dst_path, translator, opts, progress=None):
    from pptx import Presentation

    prs = Presentation(src_path)
    report = {"kind": "pptx", "translated": 0, "skipped": 0, "warnings": []}

    def _para(para):
        if _a_needs_seg(para._p):
            # FIXS-5: ngat dong a:br (Shift+Enter) / truong so trang a:fld - truoc day chu sau ngat dong
            # bi don len dong dau, 2 dong dinh lien, truong bi day ra cuoi. Dich TAI CHO tung dong.
            _a_para_segmented(para._p, translator, opts, report, progress)
            return
        text = "".join(r.text for r in para.runs)
        if not text.strip():
            return
        try:
            trans = _translate_para_text(text, translator, opts)
        except Exception as e:
            report["warnings"].append(f"Không dịch được đoạn '{text[:40]}...': {e}")
            return
        if trans is None:
            report["skipped"] += 1
            return
        try:
            _write_para_runs(para, trans)
            report["translated"] += 1
        except Exception as e:
            _write_failed(opts, text)
            report["warnings"].append(f"Không ghi được đoạn '{text[:40]}...': {e}")
        if progress:
            progress(report["translated"] + report["skipped"], 0)

    def _shapes(shapes, skip_placeholders=False):
        for shape in _iter_pptx_shapes(shapes):
            # Placeholder o master/layout chi la goi y ("Click to edit
            # Master title style") - khong phai noi dung that.
            if skip_placeholders and shape.is_placeholder:
                continue
            # FIXP: shape.text_frame TU THEM <p:txBody> rong vao shape chua co chu (vd khung
            # anh slide trong ghi chu) -> file dich khac cau truc goc. Chi doc khi CO txBody.
            if shape.has_text_frame and getattr(shape._element, "txBody", None) is not None:
                for para in shape.text_frame.paragraphs:
                    _para(para)
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for para in cell.text_frame.paragraphs:
                            _para(para)
            if shape.has_chart:
                # Tieu de bieu do / tieu de truc: truoc day khong duoc
                # dich - chu tren bieu do giu nguyen tieng goc.
                chart = shape.chart
                try:
                    if chart.has_title and _pptx_title_has_rich(chart.chart_title):
                        for para in chart.chart_title.text_frame.paragraphs:
                            _para(para)
                except Exception as e:
                    report["warnings"].append(f"Không dịch được tiêu đề biểu đồ: {e}")
                for axis_name in ("category_axis", "value_axis"):
                    try:
                        axis = getattr(chart, axis_name)
                        if axis.has_title and _pptx_title_has_rich(axis.axis_title):
                            for para in axis.axis_title.text_frame.paragraphs:
                                _para(para)
                    except Exception:
                        # Loai bieu do khong co truc nay (vd: tron).
                        continue

    for slide in prs.slides:
        _shapes(slide.shapes)
        # Ghi chu thuyet trinh (notes): truoc day khong duoc dich.
        if slide.has_notes_slide:
            _shapes(slide.notes_slide.shapes)
    # Master/layout: chu o master (footer, logo, dong "CONFIDENTIAL")
    # truoc day khong duoc dich - moi slide ke thua deu giu nguyen
    # tieng goc.
    for master in prs.slide_masters:
        _shapes(master.shapes, skip_placeholders=True)
    for layout in prs.slide_layouts:
        _shapes(layout.shapes, skip_placeholders=True)
    prs.save(dst_path)
    return report


# ------------------------------------------------------------------ dieu phoi
_TRANSLATORS = {
    ".docx": translate_docx,
    ".xlsx": translate_xlsx,
    ".pptx": translate_pptx,
}


def translate_office(src_path, dst_path, translator, opts, progress=None):
    """Dich file Office theo duoi. Tra ve bao cao."""
    ext = os.path.splitext(src_path)[1].lower()
    fn = _TRANSLATORS.get(ext)
    if fn is None:
        raise ValueError(f"Không hỗ trợ định dạng Office: {ext} (chỉ .docx/.xlsx/.pptx)")
    off0 = _offline_count(translator)
    # FIXE/FIXM: so doan dich OFFLINE o che do (3) truoc file nay (user doi che do
    # GIUA file -> doan dich o (3) van duoc nhan ra: khong tu nang cap N3).
    _o3_0 = int(getattr(translator, "offline3_count", 0) or 0)
    # SAVE (AUDIT S3): truoc day doc.save(dst) ghi THANG len dich (ghi de lang
    # le, dut giua chung de lai file hong). Gio: chan dich trung file goc, ghi
    # vao file tam CUNG thu muc roi os.replace (nguyen tu). Ghi de chi xay ra
    # khi nguoi goi CO Y truyen dich da co (nang cap offline -> Google cua
    # chinh file app da xuat); GUI luon truyen ten moi (save_open.unique_path).
    if os.path.normcase(os.path.abspath(dst_path)) == os.path.normcase(os.path.abspath(src_path)):
        raise ValueError("File dịch trùng file gốc - chọn tên file dịch khác để không mất bản gốc")
    from . import outdest

    outdest.check_dest(dst_path)  # FIXJ-P2: thiet bi / thu muc / pipe / ten danh rieng -> chan truoc khi dich
    _base, _ext = os.path.splitext(dst_path)
    _tmp = f"{_base}.sdtmp{_ext}"
    sink = {}
    try:
        # FIXM: che do doc lai MOI doan -> user doi che do giua file thi doan con
        # lai dich theo che do moi (dang o (3) -> chi offline, 0 mang).
        if ext == ".xlsx":
            # FIXP (user 19:50 "tha giu lai con hon sua sai va lam mat"): openpyxl doc+ghi lai
            # CA file -> lam mat khung chu/hinh ve, ghi lai bieu do... Dich TAI CHO: moi phan
            # khong phai chu chep NGUYEN BYTE.
            fn = translate_xlsx_inplace
        report = fn(src_path, _tmp, translator, dict(opts, _g_sink=sink), progress)
        # FIXP: SmartArt / bieu do DOCX / binh luan PPTX - truoc day giu tieng goc im lang.
        _translate_extra_parts(_tmp, ext, translator, dict(opts, _g_sink=sink), report, progress)
        # FIXP: chot cuoi - ban dich khong duoc MAT hay SAI gi ngoai vung chu
        # (so doi tuong + vi tri/kich thuoc + noi dung anh + khung XML tung phan).
        _lost = _office_lost(src_path, _tmp) + _office_skeleton_diff(src_path, _tmp)
        _kept_units = None
        if _lost:
            # FIXP (luat user 21:47/21:56): giu goc DUNG don vi / phan bi sai, phan con lai van dich;
            # chi khi khong khoanh duoc (kiem lai van mat/sai) moi giu goc ca file.
            try:
                _kept_units = _dnh_office_repair(src_path, _tmp, _office_skeleton_diff(src_path, _tmp), report)
            except Exception:  # noqa: BLE001
                _kept_units = None
            if _kept_units is not None:
                _report_office_units(_kept_units, report)
                _lost = []
        if _lost:
            _keep_original_office(src_path, _tmp, _lost, report)
            try:
                from .error_codes import log_event

                log_event("WARN", "E-FIT-01", "office-kept-original", {"lost": _lost, "ext": ext})
            except Exception:  # noqa: BLE001
                pass
        os.replace(_tmp, dst_path)
        outdest.verify_written(dst_path)  # FIXJ-P2
    finally:
        if os.path.exists(_tmp):
            try:
                os.remove(_tmp)
            except OSError:
                pass
    report["file"] = os.path.basename(src_path)
    # Do trung thuc (v1.6.6): doan dich OFFLINE -> ghi ro, GUI tu dich lai online.
    off = _offline_count(translator) - off0
    if report.get("dnh_kept_file"):
        off = 0  # FIXP: file giu goc - khong co doan dich nao trong file, khong hua nang cap
        sink = {"src_chars": int(sink.get("src_chars", 0))}
    report["offline_blocks"] = max(off, 0)
    # FIXH-P (G3g G-3) / FIXM: doan dich offline o che do (3) KHONG hua "tu dich lai
    # bang Google" (khong tu nang cap; muon ban Google thi bam Dich lai).
    _mode3_file = int(getattr(translator, "offline3_count", 0) or 0) > _o3_0
    report["mode3_offline_file"] = _mode3_file
    if off > 0 and _mode3_file:
        from . import i18n as _i18n

        report["warnings"].append(_i18n.STRINGS["vi"]["warn_mode3_offline_block"].format(n=off))
    elif off > 0:
        # FIXC (G2 muc 6): cau moi - phai giong het mau warn_i18n
        # office_offline_blocks (vi) de for_user dich duoc sang en/fr.
        report["warnings"].append(f"{off} đoạn dịch offline — sẽ tự dịch lại bằng Google khi có mạng")
    # FIXC (G2 muc 6, B2): doan GIU GOC vi dich loi (cong chat luong chan,
    # so lech...) cung CAN Google dich lai - dem nhu ben PDF (loi_dich).
    failed = int(sink.get("failed", 0))
    if failed > 0:
        report["failure_reasons"] = {"loi_dich": failed}
    report["failed_blocks"] = failed  # FIXI-P2 (H-3): doan giu goc (dich/ghi loi)
    report["partial_blocks"] = int(sink.get("partial", 0))  # FIXJ-P (M-2)
    if report["partial_blocks"]:
        report["warnings"].append(
            f"{report['partial_blocks']} ô/đoạn chỉ dịch được một phần — phần còn lại giữ nguyên bản gốc"
        )
    report["offline_missing"] = bool(sink.get("offline_missing"))
    report["src_chars"] = int(sink.get("src_chars", 0))
    report["ok_chars"] = min(int(sink.get("ok_chars", 0)), report["src_chars"])
    report["translated_blocks"] = report["translated"]
    report["pending_blocks"] = max(off, 0) + failed
    report["status"] = "ok"
    # FIXC (G2 muc 6, N3): con doan cho Google -> ghi viec cho nang cap (het
    # -> xoa, nhu ben PDF). KHONG ghi khi dang nang cap, va KHONG BAO GIO ghi
    # khi che do luc xuat la (3) "Chi dich offline" / chua biet che do, hoac file
    # co doan dich offline o (3) (NEW-MAJOR-1 / FIXM: khoi (3) khong tu nang cap).
    if not getattr(translator, "_upgrading_offline", False):
        try:
            from .config import translate_mode_of
            from .online_policy import PendingUpgrades

            _mode = translate_mode_of(getattr(translator, "settings", None) or {})
            # FIXE/FIXM: file co doan dich OFFLINE luc che do (3) co hieu luc (user doi
            # che do GIUA file) -> ghi nhu (3): khong tu nang cap.
            if _mode3_file:
                _mode = "offline_only"
            if _mode not in ("offline_only", "unknown"):
                _opts = {k: v for k, v in (opts or {}).items() if k != "_g_sink"}
                PendingUpgrades().record(src_path, dst_path, _opts, report, mode=_mode)
        except Exception:
            pass
    # realfix G (P-F2/P-F3): doan "cần kiểm tra" ky hieu + doan lech so - noi ro.
    from . import i18n

    items = sink.get("review_items") or []
    report["review_blocks"] = len(items)
    report["review_items"] = items
    report["num_fallback_blocks"] = int(sink.get("num_fallback", 0))
    report["num_kept_blocks"] = int(sink.get("num_kept", 0))
    if items:
        report["warnings"].append(i18n.STRINGS["vi"]["warn_symbol_review"].format(n=len(items)))
    if report["num_fallback_blocks"]:
        report["warnings"].append(
            f"{report['num_fallback_blocks']} đoạn: bản dịch trực tuyến bị loại vì số không khớp bản gốc"
            " — đã dịch offline thay thế"
        )
    if report["num_kept_blocks"]:
        report["warnings"].append(
            f"{report['num_kept_blocks']} đoạn giữ nguyên bản gốc vì số trong bản dịch không khớp bản gốc"
        )
    return report


def _offline_count(translator):
    n = getattr(translator, "offline_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "offline_count", 0) or 0
    return n if isinstance(n, int) else 0


def office_output_path(src_path, output_dir=""):
    """Duong dan file dich: <ten>-vi.<ext> trong thu muc xuat (neu co)."""
    base = os.path.basename(src_path)
    stem, ext = os.path.splitext(base)
    folder = output_dir if output_dir else os.path.dirname(src_path)
    from .config import win_safe_filename  # realfix C: ten an toan Windows

    return os.path.join(folder, win_safe_filename(f"{stem}-vi{ext}"))


def format_office_report(report):
    kind = {"docx": "Word", "xlsx": "Excel", "pptx": "PowerPoint"}.get(
        report["kind"], report["kind"]
    )
    lines = [
        f"File {kind}: {report['file']}",
        f"Da dich: {report['translated']} | Bo qua (so/cong thuc): {report['skipped']}",
    ]
    if report["warnings"]:
        lines.append(f"Canh bao ({len(report['warnings'])}):")
        lines += [f"  - {w}" for w in report["warnings"][:10]]
    return "\n".join(lines)
