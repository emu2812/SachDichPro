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

def _sd_note(where, err=None):  # 1.6.8 E3/G2: cho 'except: pass' ghi log ma E-INT-02 (khong im lang)
    try:
        from .silent_log import note

        note(where, err)
    except Exception:  # noqa: BLE001
        return


import hashlib
import io
import os
import re

OFFICE_EXTS = (".docx", ".xlsx", ".pptx")

LETTER_RE = re.compile(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _has_letters(text):
    return bool(LETTER_RE.search(text or ""))


def _office_is_vi(opts, translator, text):
    """FIXEYE-3: goc tieng Viet? (src_lang=auto nhu app chay -> ngon ngu CA FILE qua
    translator._vi_source / src_lang_hint, khong chi dau trong tung o: "Thoa", "Atopi.")."""
    try:
        f = getattr(translator, "_vi_source", None)
        if callable(f):
            return bool(f((opts or {}).get("src_lang"), text))
        from .vi_protect import is_vi_source

        return bool(is_vi_source((opts or {}).get("src_lang"), text))
    except Exception:  # noqa: BLE001
        return False


def _needs_translation(text, src=None, vi=None):
    """Doan/o chi that su co chu can dich?
    Chi co so + don vi (12.5 kg), ma container (MSKU1234567), ma HS,
    ten thuoc... thi KHONG gui dich - giu nguyen 100%. Kiem tra bang
    cach bao ve het cac mau do (y khoa + logistics) roi xem con chu
    that nao khong."""
    if not _has_letters(text):
        return False
    try:  # v1.6.8.1: diem "(1.5 đ)" - kiem TRUOC bao ve so y khoa (bao ve "1.5" truoc thi mau diem khong con khop
        # -> o bi gui Google, tra ve nguyen "đ" ma khong to vang). Goc tieng Viet + chi con diem -> khong dich (giu + vang).
        from .vi_protect import _SCORE_RE, is_vi_source

        if _SCORE_RE.search(text) and (vi if vi is not None else (src is not None and is_vi_source(src, text))):
            if not _has_letters(_SCORE_RE.sub(" ", text)):
                return False
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("office._needs_translation", _sd_e)
    from .logistics import protect_logistics_text
    from .medical import protect_medical_text

    prot, _ = protect_medical_text(text)
    prot, _ = protect_logistics_text(prot)
    try:  # FIXEYE F4: goc tieng Viet - o CHI co chu viet tat / diem ("YHCT-YHDP", "1,5đ") -> giu
        from .vi_protect import is_vi_source, protect_vi_source

        if (vi if vi is not None else (src is not None and is_vi_source(src, text))):
            prot, _ = protect_vi_source(prot, {}, "__SX")
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("office._needs_translation", _sd_e)
    prot = re.sub(r"__S[DX]\s*\d+\s*__", "", prot, flags=re.IGNORECASE)
    return bool(LETTER_RE.search(prot))


def _set_flag(opts, why):
    """FIXEYE F2: danh dau doan/o vua xu ly can xem lai (giu goc / thieu ngu canh / can kiem tra)."""
    sink = (opts or {}).get("_g_sink")
    if isinstance(sink, dict):
        sink["_last_flag"] = why


def _last_flag(opts):
    sink = (opts or {}).get("_g_sink")
    return sink.get("_last_flag") if isinstance(sink, dict) else None


def _translate_para_text(para_text, translator, opts):
    """Dich 1 doan van. Tra ve ban dich hoac None neu khong can dich."""
    _set_flag(opts, None)
    _vi = _office_is_vi(opts, translator, para_text)
    if not _needs_translation(para_text, opts.get("src_lang"), vi=_vi):
        try:  # v1.6.8.1 (o02): diem "1,5đ" giu goc co chu (đ = diem hay dong?) -> KHONG doan, to vang de xem lai
            from .vi_protect import _SCORE_RE

            if _vi and not str(opts.get("dst_lang") or "").startswith("vi") and _SCORE_RE.search(para_text or ""):
                _set_flag(opts, "lone")
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._translate_para_text", _sd_e)
        return None
    _lone = False
    try:  # FIXEYE F4 (o Word/Excel that cua nguoi dung, Viet -> Anh)
        from .vi_protect import cell_word, heading_gloss, lone_word, name_cell

        if _vi and not str(opts.get("dst_lang") or "").startswith("vi"):
            if name_cell(para_text):
                return None  # ten nguoi ("Thoa", "Điều, Huyền") -> giu nguyen, khong dich
            _cw = cell_word(para_text, opts.get("dst_lang"))
            if _cw is not None:
                if opts.get("_record") is not None:
                    return None
                return _cw  # tieu de bang lich: Giờ -> Time, Thứ -> Day (khong goi Google)
            _lone = lone_word(para_text) and heading_gloss(para_text, opts.get("dst_lang")) is None
    except Exception:  # noqa: BLE001 - quy tac them khong bao gio lam hong doan
        _lone = False
    rec = opts.get("_record")
    if rec is not None:
        # FIXT-3 (user 08:48): luot GHI (khong dich, khong mang) - gom moi doan se
        # dich de lay truoc Google theo LO (nhu trang PDF) thay vi 1 request/o.
        rec.append(para_text)
        return None
    sink = opts.get("_g_sink")  # realfix G: dict do translate_office tao
    rv0 = _tr_counter(translator, "review_count")
    nr0 = _tr_counter(translator, "num_reject_count")
    tf0 = _tr_counter(translator, "term_flag_count")
    nc0 = _tr_counter(translator, "near_cache_count")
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
        _set_flag(opts, "kept")  # FIXEYE F2: doan giu goc -> to vang trong file
        if isinstance(sink, dict) and getattr(_e, "offline_missing", False):
            sink["offline_missing"] = True  # FIXI-P2 (H-2): (3) thieu bo dich offline
        # FIXC (G2 muc 6, B2): MOI loi dich (cong chat luong chan ban offline,
        # E-NUM-01 giu goc vi so lech, mat mang...) deu phai dem - doan giu
        # goc nay CAN Google dich lai khi co mang, nhu ben PDF (loi_dich).
        if isinstance(sink, dict):
            sink["failed"] = sink.get("failed", 0) + 1
            try:  # FIXT-5: Google tra loi nhung bi kiem tra loai -> khong cho nang cap
                from .translator import is_online_rejection

                if is_online_rejection(_e):
                    sink["online_rejected"] = sink.get("online_rejected", 0) + 1
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("office._translate_para_text", _sd_e)
            # FIXI-P2 (G3h H-3): so ky tu goc can dich -> do bao phu that cua file Office
            sink["src_chars"] = sink.get("src_chars", 0) + len(para_text)
        raise
    # FIXJ-P (AUDIT_FIXHI M-2): o XLSX / ghi chu / doan co nhieu doan con ('\n\n'):
    # translate_text GIU GOC doan con loi ma KHONG raise (chi raise khi MOI doan con
    # loi) -> doc last_failed_paragraphs/last_failed_chars de dem TRUNG THUC (bao
    # phu < 100%, canh bao "dich duoc mot phan", N3 ghi viec nang cap qua 'failed').
    _lf = int(getattr(translator, "last_failed_paragraphs", 0) or 0)
    if isinstance(sink, dict) and _lf > 0:
        _set_flag(opts, "kept")  # FIXEYE F2: mot phan giu goc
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
    _office_refetch(translator, opts, para_text)  # FIXEYE-3: lo bi CAPTCHA -> lay truoc lai phan con lai
    if isinstance(sink, dict):
        if _lone and sink.get("_last_flag") is None:
            sink["_last_flag"] = "lone"  # FIXEYE F4: o 1-2 tu thieu ngu canh -> vang de xem lai
        if _tr_counter(translator, "term_flag_count") > tf0 and sink.get("_last_flag") is None:
            sink["_last_flag"] = "lone"  # FIXEYE-4: thuat ngu chat Google dich sai -> vang de xem lai
        try:  # FIXEYE-5 (nhom 1): so viet bang chu lech (chu so du) -> dich + to vang
            from .pdf_translate import _num_words_differ

            if _num_words_differ(para_text, out or "", opts.get("src_lang"), opts.get("dst_lang")):
                sink["_last_flag"] = "review"
                sink["num_word"] = sink.get("num_word", 0) + 1
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._translate_para_text", _sd_e)
        try:  # V168-NEXT-8 B2: tu GIU NGUYEN bi may dich lam mat 1-2 chu ('neuramini-dase' -> 'neuramin-dase') -> vang
            from .offline_quality import copy_damage

            _cd = copy_damage(para_text, out or "")
            if _cd:
                sink["_last_flag"] = "review"
                sink["copy_lost"] = sink.get("copy_lost", 0) + len(_cd)
                sink.setdefault("review_items", []).append(
                    {"page": None, "block": "", "src": para_text, "dst": out or "",
                     "symbols": "; ".join(f"{a} → {b}" for a, b in _cd)})
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._translate_para_text", _sd_e)
        try:  # V1682 lane D (G-6): may dich lap 1 cau (>=5 tu) ma ban goc khong lap -> vang + Can soat
            from .quality import dup_sentences

            _ds = dup_sentences(para_text, out or "")
            if _ds:
                sink["_last_flag"] = "review"
                sink["dup_sent"] = sink.get("dup_sent", 0) + 1
                sink.setdefault("review_items", []).append(
                    {"page": None, "block": "", "src": para_text, "dst": out or "",
                     "symbols": "câu bị lặp: " + _ds[0][:60]})
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._translate_para_text", _sd_e)
        try:  # FIXEYE-5 (nhom 10, G3 o02 hang 146 "Hóa hóa"): tu lap lien tiep trong ban GOC = co the go nham
            from .quality import source_dup_words

            if source_dup_words(para_text) and sink.get("_last_flag") is None:
                sink["_last_flag"] = "review"
                sink["src_dup"] = sink.get("src_dup", 0) + 1
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._translate_para_text", _sd_e)
        if _tr_counter(translator, "num_reject_count") > nr0:
            sink["_last_flag"] = "review"
            sink["num_fallback"] = sink.get("num_fallback", 0) + 1
        _near_n = _tr_counter(translator, "near_cache_count") - nc0
        _review_n = _tr_counter(translator, "review_count") - rv0
        if _near_n:
            # User 17/12: ban gan khop lech 1-2 ky tu van dung + TO VANG.
            sink["_last_flag"] = "near_cache"
            sink["near_cache"] = sink.get("near_cache", 0) + _near_n
            sink.setdefault("review_items", []).append(
                {"page": None, "block": "", "src": para_text, "dst": out or "",
                 "symbols": "bản dịch gần khớp lệch 1–2 ký tự do phân đoạn khác"})
        if _review_n > _near_n:
            from .quality import symbol_diff

            sink["_last_flag"] = "review"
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


def _flag_docx_runs(runs, opts, report):
    """FIXEYE F2: to vang (w:highlight - kieu 'Text Highlight' cua Word, nguoi dung bo duoc bang
    1 nut) cac run CO CHU cua doan can xem lai. Khong doi chu / font / mau / cau truc."""
    from docx.enum.text import WD_COLOR_INDEX

    n = 0
    for r in runs or ():
        try:
            if not (r.text or "").strip():
                continue
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
            n += 1
        except Exception:  # noqa: BLE001 - danh dau chi la phu tro
            continue
    if n:
        report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + 1
    return n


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
    if lead and not trans.startswith(lead):
        # v1.6.8.1 (o02): thut le bang DAU CACH dau doan ("     + IgE:") cung giu lai (truoc day chi giu \n/\t)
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


# ------------------------------------------------------------------ 1.6.8.2 B1: nhan dau doan "Câu 1:" giu dinh dang
# Truoc day: ban dich ca doan vao run NHIEU CHU NHAT (FIXP) -> nhan dam ngan dau doan ("Câu 1: " dam + cau hoi thuong)
# thanh "Question 1: ..." KHONG dam. Khong dung the dinh dang (PMT-4 da bo): chi tach khi CHAC CHAN nhan dich tuong ung -
#   * run chu DAU TIEN (khong phai run nhieu chu nhat) la nhan ngan: <= 24 ky tu, ket thuc ':' (sau ':' chi khoang trang),
#     chi 1 dau ':', co chu cai;
#   * ban dich co ':' DAU TIEN trong <= max(32, 2 x do dai nhan) ky tu dau, phan truoc khong co . ? ! ; , xuong dong;
#   * DAY SO trong nhan goc == day so trong nhan dich (Câu 1 -> Question 1); nhan khong co so -> nhan dich
#     <= min(4, so tu nhan goc + 2) tu;
#   * sau nhan con chu.
# Dat ca 4 -> nhan dich vao run nhan, phan con lai vao run chinh; khong dat -> nhu cu (khong doan).
_LABEL_SRC_RE = re.compile(r"^\s*([^:\n]{1,23}:)\s*$")


def _label_split(label_src, trans):
    """(nhan_dich_kem_khoang_trang, phan_con_lai) hoac None."""
    m = _LABEL_SRC_RE.match(label_src or "")
    if not m or not _has_letters(m.group(1)) or not trans:
        return None
    lab = m.group(1).strip()
    lead = re.match(r"^\s*", trans).group(0)
    body = trans[len(lead):]
    k = body.find(":")
    if k <= 0 or k + 1 > max(32, 2 * len(lab)):
        return None
    head = body[:k + 1]
    if re.search(r"[.?!;,()\[\]{}\"\n\t]", head[:-1]) or not _has_letters(head):
        return None
    if lab in body[k + 1:] or (lab in head and head != lab):
        return None  # nhan GOC con nguyen o phan sau / co chu dung truoc nhan -> ':' dau khong phai nhan dich
    d_src, d_tr = re.findall(r"\d+", lab), re.findall(r"\d+", head)
    if d_src != d_tr:
        return None
    if not d_src and len(head.split()) > min(4, len(lab.split()) + 2):
        return None
    rest = body[k + 1:]
    sp = re.match(r"^[ \u00a0]*", rest).group(0)
    rest = rest[len(sp):]
    if not rest.strip():
        return None
    return lead + head + (sp or (" " if label_src.endswith((" ", "\u00a0")) else "")), rest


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
        except Exception as _sd_e:
            _sd_note("office._write_para_runs", _sd_e)
    # FIXP (USER 20:29): ban dich vao run co NHIEU CHU NHAT (dinh dang chiem da so cua doan)
    # - truoc day vao run DAU: 1 tu dam dau doan lam CA DOAN dich thanh chu dam.
    first = max(text_runs, key=lambda r: len((r.text or "").strip()))
    lab_run, split = None, None
    _r0 = next((r for r in text_runs if (r.text or "").strip()), None)
    if _r0 is not None and _r0 is not first and text_runs.index(_r0) < text_runs.index(first):
        split = _label_split(_r0.text or "", new_text)  # 1.6.8.2 B1
        if split is not None:
            lab_run = _r0
    if lab_run is not None:
        for r, txt in ((lab_run, split[0]), (first, split[1])):
            if r._r.tag == qn("w:r"):
                _set_run_text(r, txt)
            else:
                r.text = txt
    elif first._r.tag == qn("w:r"):
        _set_run_text(first, new_text)
    else:
        first.text = new_text
    for r in text_runs:
        if r is first or r is lab_run:
            continue
        if r._r.tag == qn("w:r"):
            _clear_run_text(r)
        else:
            r.text = ""


# ------------------------------------------------------------------ MINORFIX-C A4: cau bi LIEN KET chia doi
# Truoc day: "Click [here] to download the form." = 3 manh dich RIENG ("Click " / "here" / " to download...")
# -> ban dich roi rac, sai ngu phap. Gio: dich CA CAU 1 lan (+ chu link rieng chi de DINH VI), roi CHIA ban
# dich ca cau tai vi tri chu link -> lien ket (dich + chu) giu nguyen, nam tren dung cum tu tuong ung.
# Khong dinh vi duoc (chu link bi dao / doi qua khac) -> dich TUNG MANH nhu cu: lien ket KHONG BAO GIO mat chu.
def _span_re(s):
    return re.compile(r"(?<![^\W_])" + re.escape(s) + r"(?![^\W_])", re.IGNORECASE)


def _find_link_span(ft, cands, start):
    """Vi tri chu lien ket trong ban dich ca cau ft (tim tu start). cands = [ban dich rieng cua chu link, chu goc].
    1) khop nguyen cum (khong phan biet hoa/thuong, dung ranh gioi tu);
    2) khop day tu con dai nhat cua ban dich link (>= 1/2 so chu cai) xuat hien DUY NHAT 1 lan sau start.
    Khong thay -> None."""
    for c in cands:
        c = (c or "").strip()
        if c:
            m = _span_re(c).search(ft, start)
            if m:
                return m.start(), m.end()
    c = (cands[0] or "").strip() if cands else ""
    words = c.split()
    total = len(re.sub(r"[\W_]", "", c))
    if len(words) < 2 or not total:
        return None
    for n in range(len(words) - 1, 0, -1):
        for i in range(len(words) - n + 1):
            sub = " ".join(words[i:i + n]).strip(".,;:!?()[]\"'")
            if not sub or len(re.sub(r"[\W_]", "", sub)) * 2 < total:
                continue
            ms = list(_span_re(sub).finditer(ft, start))
            if len(ms) == 1:
                return ms[0].start(), ms[0].end()
    return None


def _link_aware_write(segs, full_tr, translator, opts, report, sink_snap=None):
    """A4: segs = [(text, is_link, write_fn)] theo thu tu (doan thuong lien nhau DA GOP). full_tr = ban dich CA
    CAU (da giu khoang trang dau/cuoi), None = khong co (luot ghi / khong can dich / loi).
    Khop duoc moi chu link -> moi manh ghi phan tuong ung cua ban dich ca cau. Khong -> sink tra ve sink_snap
    (neu co) roi dich TUNG MANH nhu cu. Tra (da_ghi, co_bo_qua)."""
    import copy

    sink = opts.get("_g_sink")
    if full_tr is not None and full_tr.strip():
        snap2 = copy.deepcopy(sink) if isinstance(sink, dict) else None
        spans, pos, ok = [], 0, True
        for text, lk, _w in segs:
            if not lk:
                continue
            if not text.strip():
                ok = False
                break
            try:
                lt = _translate_para_text(text, translator, opts) if _needs_translation(text) else None
            except Exception:  # noqa: BLE001
                lt, ok = None, False
                break
            sp = _find_link_span(full_tr, [lt, text] if lt else [text], pos)
            if sp is None:
                ok = False
                break
            spans.append(sp)
            pos = sp[1]
        if isinstance(sink, dict):
            sink.clear()
            sink.update(snap2)  # ban dich rieng cua chu link chi de dinh vi - khong dem
        if ok:
            # bien cua tung manh: link = dung vung khop; doan thuong = tu het link truoc den dau link sau
            bounds, k = [], 0
            link_idx = [i for i, s in enumerate(segs) if s[1]]
            for i, (text, lk, _w) in enumerate(segs):
                if lk:
                    bounds.append(spans[k])
                    k += 1
                else:
                    prev = [spans[link_idx.index(j)][1] for j in link_idx if j < i]
                    nxt = [spans[link_idx.index(j)][0] for j in link_idx if j > i]
                    bounds.append((prev[-1] if prev else 0, nxt[0] if nxt else len(full_tr)))
            covered = sorted(bounds)
            cur = 0
            for s, e in covered:  # chu cua ban dich KHONG thuoc manh nao (vd truoc link dau dong) -> khong chia
                if full_tr[cur:s].strip():
                    ok = False
                    break
                cur = max(cur, e)
            if ok and full_tr[cur:].strip():
                ok = False
            if ok:
                for (text, lk, w), (s, e) in zip(segs, bounds):
                    w(full_tr[s:e])
                return True, False
    if isinstance(sink, dict) and sink_snap is not None:
        sink.clear()
        sink.update(copy.deepcopy(sink_snap))
    wrote = skipped = False
    for text, _lk, w in segs:
        if not text.strip() or not _has_letters(text):
            continue
        try:
            tr = _translate_para_text(text, translator, opts)
        except Exception as e:  # noqa: BLE001 - manh nay giu chu goc
            report["warnings"].append(f"Không dịch được đoạn '{text[:40]}...': {e}")
            continue
        if tr is None:
            skipped = True
            continue
        try:
            w(_keep_edge_ws(text, tr))
            wrote = True
        except Exception as e:  # noqa: BLE001
            _write_failed(opts, text)
            report["warnings"].append(f"Không ghi được đoạn '{text[:40]}...': {e}")
    return wrote, skipped


_COMMENT_MARKS = frozenset(("rPr", "commentReference", "annotationRef"))


# FIXEYE-4 (ROOTCAUSE RC5, o02 "Là bệnh không có [γ]-globulin" -> Google chi thay "không có -globulin"
# -> "It's a non-existent disease [γ] -globulin"): ky tu Symbol (w:sym) la moc cung -> cau bi cat doi.
# Nay: doan CHI gom run chu thuong + run CHI co w:sym (font Symbol, ma biet) -> gui CA CAU voi ky tu
# Unicode that (γ, ±...), ban dich phai chua DUNG cac ky tu do theo dung thu tu -> cat ban dich tai do,
# ghi tung manh vao run chu giua cac w:sym (w:sym GIU NGUYEN tai cho). Khong khop -> giu NGUYEN doan
# goc + to vang (khong bao gio ghi ban dich lech).
_SYMBOL_FONT_MAP = {
    0x61: "α", 0x62: "β", 0x63: "χ", 0x64: "δ", 0x65: "ε", 0x66: "φ", 0x67: "γ", 0x68: "η", 0x69: "ι",
    0x6B: "κ", 0x6C: "λ", 0x6D: "μ", 0x6E: "ν", 0x70: "π", 0x71: "θ", 0x72: "ρ", 0x73: "σ", 0x74: "τ",
    0x75: "υ", 0x77: "ω", 0x78: "ξ", 0x79: "ψ", 0x7A: "ζ", 0x44: "Δ", 0x47: "Γ", 0x57: "Ω", 0x53: "Σ",
    0x46: "Φ", 0xB1: "±", 0xB3: "≥", 0xA3: "≤", 0xB4: "×", 0xB8: "÷", 0xAE: "→", 0xAC: "←", 0xB0: "°",
    0xB9: "≠", 0xBB: "≈", 0xA5: "∞", 0xD6: "√",
}


def _sym_char(el):
    W_ = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if (el.get(W_ + "font") or "").lower() != "symbol":
        return None
    try:
        code = int(el.get(W_ + "char") or "", 16)
    except ValueError:
        return None
    if code >= 0xF000:
        code -= 0xF000
    return _SYMBOL_FONT_MAP.get(code)


def _docx_sym_para(para, translator, opts, report):
    """None = khong ap dung (duong cu). True/False = da xu ly (dich / giu goc + vang)."""
    from docx.text.run import Run

    W_ = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    segs, cur, syms = [], [], []
    for ch in para._p:
        n = _ln(ch)
        if not n or n in _W_P_IGNORE:
            continue
        if n != "r":
            return None  # lien ket / truong / cong thuc... -> duong cu
        kids = [c for c in ch if isinstance(c.tag, str)]
        names = [_ln(c) for c in kids]
        if "sym" in names:
            if set(names) - {"rPr", "sym"}:
                return None
            for c in kids:
                if _ln(c) == "sym":
                    u = _sym_char(c)
                    if u is None:
                        return None
                    segs.append(cur)
                    cur = []
                    syms.append(u)
            continue
        if set(names) - _W_RUN_TEXTLIKE:
            return None
        if names and names != ["rPr"]:
            cur.append(Run(ch, para))
    segs.append(cur)
    if not syms:
        return None
    pieces = ["".join(r.text for r in sg) for sg in segs]
    text = "".join(p + (syms[i] if i < len(syms) else "") for i, p in enumerate(pieces))
    if not "".join(pieces).strip():
        return None
    all_runs = [r for sg in segs for r in sg]
    try:
        trans = _translate_para_text(text, translator, opts)
    except Exception as e:  # noqa: BLE001
        report["warnings"].append(f"Không dịch được đoạn '{text[:40]}...': {e}")
        _flag_docx_runs(all_runs, opts, report)
        return False
    if trans is None:
        report["skipped"] = report.get("skipped", 0) + 1
        return False
    trans = _keep_edge_breaks(text, trans)
    # cat ban dich tai cac ky tu Symbol (dung thu tu, dung so lan)
    out, rest = [], trans
    ok = sum(trans.count(u) for u in set(syms)) == len(syms)
    for u in syms:
        if not ok:
            break
        j = rest.find(u)
        if j < 0:
            ok = False
            break
        out.append(rest[:j])
        rest = rest[j + len(u):]
    out.append(rest)
    if ok:
        for sg, piece in zip(segs, out):
            if not sg and piece.strip():
                ok = False  # chu dich roi vao cho khong co run (truoc ky tu dau doan) -> khong ghi lech
                break
    if not ok:
        _set_flag(opts, "kept")
        sink = opts.get("_g_sink")
        if isinstance(sink, dict):
            sink["failed"] = sink.get("failed", 0) + 1
        report["warnings"].append(f"Giữ nguyên đoạn có ký hiệu Symbol '{text[:40]}...' (bản dịch không giữ đúng ký hiệu)")
        _flag_docx_runs(all_runs, opts, report)
        return False
    for sg, piece in zip(segs, out):
        if sg:
            _write_para_runs(para, piece, runs=sg)
    if _last_flag(opts):
        _flag_docx_runs(all_runs, opts, report)
    return True


def _docx_link_groups(para, visited):
    """A4: run cua doan DOCX -> NHOM (cau) giua cac moc CUNG; moi nhom = [(link_key, [Run])] theo thu tu,
    link_key None = chu thuong, so = chu BEN TRONG 1 lien ket (w:hyperlink / w:fldSimple co chu / ket qua truong
    khong phai so trang: HYPERLINK, REF...). Lien ket + dau binh luan = moc MEM (cau 2 ben dich chung). Moc cung
    (giong _docx_segments): truong so trang/ngay, anh / dau chu thich / ky hieu trong run, cong thuc toan, ban xoa,
    phan tu la -> chia cau nhu cu. visited: tap w:hyperlink da duyet (cac link con lai duyet theo duong cu)."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    W_ = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    items, ctr = [], [0]

    def _new():
        ctr[0] += 1
        return ctr[0]

    def walk(el, link):
        for ch in el:
            n = _ln(ch)
            if not n or n in _W_P_IGNORE:
                continue
            if n == "r":
                items.append(("r", Run(ch, para), link))
            elif n == "hyperlink":
                visited.append(ch)
                items.append(("soft",))
                walk(ch, _new())
                items.append(("soft",))
            elif n == "fldSimple":
                if _field_kw(ch.get(qn("w:instr"))) in _ATOMIC_FIELDS:
                    items.append(("hard",))
                else:
                    items.append(("soft",))
                    walk(ch, _new())
                    items.append(("soft",))
            elif n in ("smartTag", "sdt", "sdtContent", "ins"):
                walk(ch, link)
            else:
                items.append(("hard",))

    walk(para._p, None)
    toks, cur, stack = [], [], []
    cur_key = [None]

    def flush():
        if cur:
            toks.append(("seg", cur_key[0], list(cur)))
            cur.clear()

    def hard():
        flush()
        toks.append(("hard",))

    for it in items:
        if it[0] == "soft":
            flush()
            continue
        if it[0] == "hard":
            hard()
            continue
        _k, run, link = it
        kids = [c for c in run._r if isinstance(c.tag, str)]
        names = [_ln(c) for c in kids]
        if "fldChar" in names or "instrText" in names:
            flush()
            for c, n in zip(kids, names):
                if n == "fldChar":
                    t = c.get(W_ + "fldCharType")
                    if t == "begin":
                        stack.append({"instr": "", "sep": False, "atomic": False, "id": _new()})
                    elif t == "separate" and stack:
                        stack[-1]["sep"] = True
                        stack[-1]["atomic"] = _field_kw(stack[-1]["instr"]) in _ATOMIC_FIELDS
                        if stack[-1]["atomic"]:
                            hard()
                    elif t == "end" and stack:
                        if stack.pop()["atomic"]:
                            hard()
                elif n == "instrText" and stack and not stack[-1]["sep"]:
                    stack[-1]["instr"] += c.text or ""
            continue
        if any(f["atomic"] or not f["sep"] for f in stack):
            flush()  # ket qua truong so trang / ngay (giu nguyen) hoac ma truong
            continue
        key = stack[-1]["id"] if stack else link
        if names and set(names) <= _COMMENT_MARKS and set(names) != {"rPr"}:
            continue  # run chi co dau binh luan: khong chu, giu nguyen tai cho, khong chia cau
        if any(n not in _W_RUN_TEXTLIKE for n in names):
            hard()  # run co anh / dau chu thich / ky hieu...: manh rieng cua chinh no
            if "t" in names:
                toks.append(("seg", key, [run]))
                toks.append(("hard",))
            continue
        if key != cur_key[0]:
            flush()
            cur_key[0] = key
        if names and names != ["rPr"]:
            cur.append(run)
    flush()
    groups, g = [], []
    for t in toks:
        if t[0] == "hard":
            if g:
                groups.append(g)
            g = []
            continue
        _s, key, runs = t
        if g and g[-1][0] == key:
            g[-1] = (key, g[-1][1] + runs)  # cung lien ket / cung chu thuong lien nhau -> gop
        else:
            g.append((key, runs))
    if g:
        groups.append(g)
    # Ngat dong (w:br) sat lien ket = KHONG cung 1 cau (vd dong 'xem huong dan' rieng sau ngat dong) -> tach nhom
    out = []
    for g in groups:
        cur_g = [g[0]]
        for prev, nxt in zip(g, g[1:]):
            pt = "".join(r.text for r in prev[1]).rstrip(" ")
            nt = "".join(r.text for r in nxt[1]).lstrip(" ")
            if (prev[0] is not None or nxt[0] is not None) and (pt.endswith("\n") or nt.startswith("\n")):
                out.append(cur_g)
                cur_g = []
            cur_g.append(nxt)
        out.append(cur_g)
    return out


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
        # A4 (MINORFIX-C): cau bi lien ket / truong HYPERLINK-REF / dau binh luan chia doi -> dich CA CAU 1 lan,
        # chia ban dich tai vi tri chu link (_link_aware_write); moc CUNG (so trang, dau chu thich, anh trong dong,
        # cong thuc...) van chia doan con nhu FIXS-5: chu khong vuot qua moc.
        _symr = _docx_sym_para(para, translator, opts, report)
        if _symr is not None:
            if _symr:
                report["translated"] += 1
            if progress:
                progress(report["translated"] + report["skipped"], 0)
            return
        _visited = []
        groups = _docx_link_groups(para, _visited)
        multi = len(groups) > 1
        any_tr = any_skip = False
        for grp in groups:
            texts = ["".join(r.text for r in runs) for _k, runs in grp]
            text = "".join(texts)
            if not text.strip():
                continue
            _fix = _keep_edge_ws if multi else _keep_edge_breaks
            if len(grp) > 1 and any(k is not None for k, _r in grp):
                import copy as _copy

                sink = opts.get("_g_sink")
                snap = _copy.deepcopy(sink) if isinstance(sink, dict) else None
                try:
                    full = _translate_para_text(text, translator, opts)
                except Exception:  # noqa: BLE001 - dich tung manh (nhu cu)
                    full = None
                segs = [(t, k is not None, (lambda tx, runs=runs: _write_para_runs(para, tx, runs=runs)))
                        for t, (k, runs) in zip(texts, grp)]
                try:
                    wrote, skipped = _link_aware_write(
                        segs, _fix(text, full) if full else None, translator, opts, report, sink_snap=snap)
                except Exception as e:  # noqa: BLE001
                    _write_failed(opts, text)
                    report["warnings"].append(f"Không ghi được đoạn '{text[:40]}...': {e}")
                    continue
                any_tr = any_tr or wrote
                any_skip = any_skip or skipped
                continue
            runs = [r for _k, rs in grp for r in rs]
            try:
                trans = _translate_para_text(text, translator, opts)
            except Exception as e:
                # 1 doan loi khong duoc giet ca file (XLSX da lam vay).
                report["warnings"].append(f"Không dịch được đoạn '{text[:40]}...': {e}")
                _flag_docx_runs(runs, opts, report)  # FIXEYE F2: giu goc -> to vang trong file
                continue
            if trans is None:
                any_skip = True
                if _last_flag(opts) == "lone":
                    _flag_docx_runs(runs, opts, report)  # v1.6.8.1: giu goc vi khong doan duoc ("1,5đ") -> to vang
                continue
            try:
                _write_para_runs(para, _fix(text, trans), runs=runs)
                any_tr = True
                if _last_flag(opts):
                    _flag_docx_runs(runs, opts, report)  # FIXEYE F2/F4: can xem lai -> to vang
            except Exception as e:
                _write_failed(opts, text)
                report["warnings"].append(f"Không ghi được đoạn '{text[:40]}...': {e}")
        # Lien ket nam ngoai duong duyet tren (vd trong w:customXml): duong cu - dich rieng, viet lai trong link
        for _lr in _link_runs(para):
            if any(a is h for a in _lr[0]._r.iterancestors(qn("w:hyperlink")) for h in _visited):
                continue
            _lsegs = _docx_segments(_lr)
            for _seg in _lsegs:
                _lt = "".join(r.text for r in _seg)
                if not _lt.strip():
                    continue
                try:
                    _ltr = _translate_para_text(_lt, translator, opts)
                    if _ltr is None:
                        any_skip = True
                        continue
                    _write_para_runs(para, (_keep_edge_ws if len(_lsegs) > 1 else _keep_edge_breaks)(_lt, _ltr), runs=_seg)
                    any_tr = True
                except Exception as e:  # noqa: BLE001 - link giu chu goc
                    report["warnings"].append(f"Không dịch được đoạn '{_lt[:40]}...': {e}")
        if any_tr:
            report["translated"] += 1
        elif any_skip:
            report["skipped"] += 1
        elif not groups or not any("".join(r.text for _k, rs in g for r in rs).strip() for g in groups):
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
    # A4 (MINORFIX-C): chu thay the (alt-text: descr/title) cua anh / hinh / khung chu trong than + dau/chan trang
    # - truoc day giu tieng goc im lang (trinh doc man hinh / ban in PDF co the doc chu nay).
    _alt_roots = [doc.element.body]
    for part in doc.part.package.iter_parts():
        if re.search(r"/word/(header|footer)\d*\.xml$", str(part.partname)) and hasattr(part, "element"):
            _alt_roots.append(part.element)
    for _root in _alt_roots:
        _translate_alt_text(_root, translator, opts, report)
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


def _office_lost_raw(src, dst):
    """Danh sach doi tuong bi MAT (dst it hon src). [] = du. Khong doc duoc -> ['?']."""
    a, b = _office_objects(src), _office_objects(dst)
    if a is None:
        return []  # goc khong doc duoc: khong co gi de so (python-docx da mo duoc)
    if b is None:
        return ["?"]
    return sorted(k for k, v in a.items() if b.get(k, 0) < v)


def _fit_aware(fn, src, dst):
    """v1.6.8.1: so sanh bo qua DUNG cac thay doi cho phep cua buoc tu kiem (office_fit.fit_revert: thu nho cho vua o,
    tang chieu cao dong, normAutofit PowerPoint, kieu/font moi co du dau). Moi thay doi khac van bi bao nhu truoc."""
    try:
        from .office_fit import fit_normalised_copy
    except Exception:  # noqa: BLE001
        return fn(src, dst)
    d2, n = fit_normalised_copy(src, dst)
    try:
        return fn(src, d2)
    finally:
        if d2 != dst:
            try:
                os.remove(d2)
            except OSError:
                pass


def _office_lost(src, dst):
    """Danh sach doi tuong bi MAT (dst it hon src). [] = du. Khong doc duoc -> ['?']. (bo qua thay doi cua tu kiem)"""
    return _fit_aware(_office_lost_raw, src, dst)


def _office_skeleton_diff(src, dst):
    """Phan XML khac goc ngoai vung chu ([] = giu du); bo qua DUNG thay doi cho phep cua tu kiem v1.6.8.1."""
    return _fit_aware(_office_skeleton_diff_raw, src, dst)


_XLSX_TEXT_PARTS = re.compile(
    r"^xl/(sharedStrings\.xml|worksheets/[^/]+\.xml|chartsheets/[^/]+\.xml|comments[^/]*\.xml|comments/[^/]+\.xml|drawings/[^/]+\.xml|charts/[^/]+\.xml|threadedComments/[^/]+\.xml|diagrams/(data|drawing)[^/]*\.xml)$",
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
    lab = _label_target(ts, tgt, text)  # 1.6.8.2 B1
    for _r, t in ts:
        t.text = text if t is tgt else ""
    if lab is not None:
        lab[0].text, tgt.text = lab[1], lab[2]
    return True


def _label_target(ts, tgt, text):
    """B1 cho the chu XML (a:t / t): [(run, the)] theo thu tu, the chinh tgt -> (the_nhan, nhan_dich, con_lai) | None."""
    tlist = [t for _r, t in ts] if ts and isinstance(ts[0], tuple) else list(ts)
    t0 = next((t for t in tlist if (t.text or "").strip()), None)
    if t0 is None or t0 is tgt or tlist.index(t0) > tlist.index(tgt):
        return None
    sp = _label_split(t0.text or "", text)
    return None if sp is None else (t0, sp[0], sp[1])


_NS_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _a_link_key(r):
    """A4: run DrawingML (a:r) nam trong lien ket? -> khoa (r:id, action) cua a:hlinkClick, khong -> None."""
    rpr = r.find(_NS_A + "rPr")
    h = rpr.find(_NS_A + "hlinkClick") if rpr is not None else None
    if h is None:
        return None
    return ("L", h.get(_NS_RID) or "", h.get("action") or "")


def _a_link_groups(line):
    groups = []
    for r in line:
        k = _a_link_key(r)
        if groups and groups[-1][0] == k:
            groups[-1][1].append(r)
        else:
            groups.append((k, [r]))
    return groups


def _a_runs_text(runs):
    return "".join(t.text or "" for r in runs for t in r.findall(_NS_A + "t"))


def _a_has_link_split(line):
    """Dong co lien ket + chu khac (link chi la 1 phan cau)? -> can ghi theo vi tri link (A4).
    Truoc day ca dong ghi vao run NHIEU CHU NHAT, run link bi xoa chu = MAT lien ket (khong ai thay)."""
    g = _a_link_groups(line)
    return len(g) > 1 and any(k is not None for k, _r in g)


def _a_link_segs(line):
    return [(_a_runs_text(runs), k is not None, (lambda tx, runs=runs: _a_write_line(runs, tx)))
            for k, runs in _a_link_groups(line)]


def _a_line_write(line, src_t, tr_t, translator, opts, report):
    """Ghi ban dich 1 dong DrawingML; dong co lien ket -> chia theo vi tri chu link (A4)."""
    if _a_has_link_split(line):
        wrote, _sk = _link_aware_write(_a_link_segs(line), _keep_edge_ws(src_t, tr_t), translator, opts, report)
        return wrote
    return _a_write_line(line, _keep_edge_ws(src_t, tr_t))


def _a_link_para(runs, translator, opts, report, progress=None):
    """A4: doan <a:p> (khong ngat dong) co lien ket chia cau: dich CA CAU, chia ban dich tai vi tri chu link."""
    import copy

    text = _a_runs_text(runs)
    if not text.strip() or not _has_letters(text):
        report["skipped"] += 1
        return False
    sink = opts.get("_g_sink")
    snap = copy.deepcopy(sink) if isinstance(sink, dict) else None
    try:
        full = _translate_para_text(text, translator, opts)
    except Exception:  # noqa: BLE001 - dich tung manh
        full = None
    wrote, skipped = _link_aware_write(_a_link_segs(runs), _keep_edge_breaks(text, full) if full else None,
                                       translator, opts, report, sink_snap=snap)
    if wrote:
        report["translated"] += 1
    elif skipped:
        report["skipped"] += 1
    if progress:
        progress(report["translated"] + report["skipped"], 0)
    return wrote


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
                        changed = _a_line_write(x, src_t, t, translator, opts, report) or changed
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
            changed = _a_line_write(x, src_t, tr, translator, opts, report) or changed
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
        if rtag == _NS_A + "r" and _a_has_link_split(runs):
            return _a_link_para(runs, translator, opts, report, progress)  # A4: lien ket giua cau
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
        _xlsx_flag_unit(unit, opts)  # FIXEYE F2: o giu goc -> to vang trong file
        return False
    if trans is None:
        report["skipped"] += 1
        if _last_flag(opts) == "lone":
            _xlsx_flag_unit(unit, opts)  # v1.6.8.1: giu goc vi khong doan duoc ("1,5đ") -> to vang
        return False
    if _last_flag(opts):
        _xlsx_flag_unit(unit, opts)  # FIXEYE F2/F4: o can xem lai -> to vang
    # FIXS-5: ban dich vao a:t/t cua run NHIEU CHU NHAT (dinh dang chiem da so, giong DOCX/PPTX) - truoc day
    # vao run DAU: o / khung chu bat dau bang 1 tu dam ('Warning:', 'Notes:') -> ca cau dich thanh chu dam.
    tgt = max(ts, key=lambda t: len((t.text or "").strip()))
    lab = _label_target(ts, tgt, trans) if len(ts) > 1 else None  # 1.6.8.2 B1
    tgt.text = trans
    if ttag is not None and (trans != trans.strip() or "\n" in trans):
        tgt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for t in ts:
        if t is not tgt:
            t.text = ""
    if lab is not None:
        lab[0].text, tgt.text = lab[1], lab[2]
        if ttag is not None:
            for _t in (lab[0], tgt):
                if _t.text != _t.text.strip():
                    _t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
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


def _is_chart_label_v(el):
    """c:v cua c:pt trong c:strCache nam duoi c:cat (nhan danh muc) hoac c:tx (ten chuoi) cua bieu do."""
    try:
        if el.tag != _NS_C + "v":
            return False
        pt = el.getparent()
        sc = pt.getparent() if pt is not None else None
        if pt is None or sc is None or pt.tag != _NS_C + "pt" or sc.tag != _NS_C + "strCache":
            return False
        a = sc.getparent()
        while a is not None:
            if a.tag in (_NS_C + "cat", _NS_C + "tx"):
                return True
            if a.tag in (_NS_C + "val", _NS_C + "xVal", _NS_C + "yVal", _NS_C + "ser", _NS_C + "plotArea"):
                return False
            a = a.getparent()
    except Exception:  # noqa: BLE001
        return False
    return False


def _chart_label_pass(root, part, translator, opts, report):
    """1.6.8.1 (\"dich du / giu goc phai vang\"): nhan danh muc ("Week 1") va ten chuoi cua bieu do nam trong
    bo nho dem chu (c:strCache) - truoc day giu tieng goc IM LANG. Dich tai cho (cung bo dich, kiem so);
    khong dich duoc -> giu goc + ghi vao Can soat (khong to vang duoc ben trong bieu do).
    Bieu do Word/PowerPoint co bang du lieu NHUNG (Sua du lieu) van tieng goc -> ghi chu Can soat."""
    changed, done, kept = False, 0, []
    for v in [e for e in root.iter(_NS_C + "v") if _is_chart_label_v(e)]:
        txt = v.text or ""
        if not txt.strip() or not _has_letters(txt):
            continue
        try:
            tr = _translate_para_text(txt, translator, opts)
        except Exception:  # noqa: BLE001
            tr = None
            kept.append(txt.strip())
            continue
        if tr is None:
            if _last_flag(opts) == "lone":
                kept.append(txt.strip())
            continue
        if _last_flag(opts):
            kept.append(txt.strip())
        if tr != txt:
            v.text = tr
            changed = True
            done += 1
            report.setdefault("_chart_font_parts", []).append(part) if part not in report.get("_chart_font_parts", []) else None
            try:  # 1.6.8.2 B2: nho (cong thuc o, so thu tu diem, goc, dich) de dong bo bang du lieu NHUNG
                _sr = v.getparent().getparent().getparent()
                _f = _sr.find(_NS_C + "f") if _sr is not None and _sr.tag == _NS_C + "strRef" else None
                if _f is not None and (_f.text or "").strip():
                    report.setdefault("_chart_embed", {}).setdefault(part, []).append(
                        ((_f.text or "").strip(), int(v.getparent().get("idx") or 0), txt, tr))
            except Exception as _e:  # noqa: BLE001
                _sd_note("office._chart_label_pass.rec", _e)
    try:
        from .warn_i18n import wmsg

        if kept:
            report.setdefault("warnings", []).append(wmsg("chart_label_kept", n=len(kept), t=", ".join(kept[:6])))
        report["chart_labels_translated"] = int(report.get("chart_labels_translated", 0) or 0) + done
        if done and not part.lower().startswith("xl/"):
            # 1 dong cho ca file (nhieu bieu do -> cong don so nhan)
            report["chart_labels_embedded"] = int(report.get("chart_labels_embedded", 0) or 0) + done
            _w = report.setdefault("warnings", [])
            _old = report.get("_chart_note")
            if _old in _w:
                _w.remove(_old)
            report["_chart_note"] = wmsg("chart_label_embedded", n=report["chart_labels_embedded"])
            _w.append(report["_chart_note"])
    except Exception as _e:  # noqa: BLE001
        _sd_note("office._chart_label_pass", _e)
    return changed


# ------------------------------------------------------------------ 1.6.8.2 B2: bang du lieu NHUNG cua bieu do
# Bieu do Word/PowerPoint luu so lieu trong 1 goi Excel NHUNG (word|ppt/embeddings/*.xlsx, c:externalData). Nhan tren
# bieu do (c:strCache) da dich nhung o goc trong goi nhung van tieng goc -> bam "Sửa dữ liệu" thi nhan tro ve tieng goc.
# Gio: o ma cong thuc c:f cua nhan tro toi (ten chuoi / danh muc) VA chu trong o == chu goc cua nhan -> doi thanh ban
# dich cua nhan (cung ban dich, khong goi bo dich lai). Chi doi chu cua chuoi dung chung <si> (chi o do dung) / o
# inlineStr; ten cot cua Bang Excel (tableColumn@name) cua o tieu de doi theo (Excel bat buoc khop). Khong chac
# (o dung chung chuoi voi o khac, o cong thuc, trung ten cot, goi khong phai .xlsx...) -> giu nguyen o do, ghi chu
# Can soat cu van hien. So, cong thuc, moi phan khac cua goi nhung chep NGUYEN BYTE.
_NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS_ODR = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _cell_rc(ref):
    m = re.match(r"^\$?([A-Z]{1,3})\$?(\d+)$", ref.strip().upper())
    if not m:
        return None
    c = 0
    for ch in m.group(1):
        c = c * 26 + (ord(ch) - 64)
    return int(m.group(2)), c


def _rc_ref(r, c):
    s = ""
    while c:
        c, k = divmod(c - 1, 26)
        s = chr(65 + k) + s
    return f"{s}{r}"


def _chart_f_cells(f):
    """'Sheet1'!$A$2:$A$4 -> (ten sheet, [ (hang, cot) theo thu tu diem ]) | None (vung nhieu khoi / la)."""
    m = re.match(r"^(?:'((?:[^']|'')+)'|([^'!]+))!(\$?[A-Z]{1,3}\$?\d+)(?::(\$?[A-Z]{1,3}\$?\d+))?$", f.strip())
    if not m:
        return None
    sheet = (m.group(1) or "").replace("''", "'") if m.group(1) is not None else m.group(2)
    a = _cell_rc(m.group(3))
    b = _cell_rc(m.group(4)) if m.group(4) else a
    if not a or not b:
        return None
    (r1, c1), (r2, c2) = a, b
    if r1 > r2 or c1 > c2 or (r1 != r2 and c1 != c2):
        return None  # chi 1 hang hoac 1 cot (nhan bieu do)
    return sheet, [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def _si_text(si):
    return "".join(t.text or "" for t in si.iter(_NS_S + "t") if t.getparent().tag != _NS_S + "rPh")


def _embed_sync(data, recs):
    """Goi xlsx nhung (bytes) + [(f, idx, goc, dich)] -> (bytes_moi | None, so_o_doi, so_nhan_khong_dong_bo)."""
    import io
    import posixpath
    import zipfile

    from lxml import etree

    P = etree.XMLParser(resolve_entities=False, huge_tree=True)
    zin = zipfile.ZipFile(io.BytesIO(data))
    names = set(zin.namelist())
    wb = etree.fromstring(zin.read("xl/workbook.xml"), parser=P)
    rels = etree.fromstring(zin.read("xl/_rels/workbook.xml.rels"), parser=P)
    rmap = {r.get("Id"): r.get("Target") for r in rels.iter("{%s}Relationship" % _NS_REL)}

    def _abs(base_dir, t):
        return t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base_dir, t))

    sheets = {}
    for sh in wb.iter(_NS_S + "sheet"):
        t = rmap.get(sh.get("{%s}id" % _NS_ODR))
        if t:
            sheets[sh.get("name")] = _abs("xl", t)
    sst_name = "xl/sharedStrings.xml" if "xl/sharedStrings.xml" in names else None
    sst = etree.fromstring(zin.read(sst_name), parser=P) if sst_name else None
    sis = list(sst.findall(_NS_S + "si")) if sst is not None else []
    roots, want, miss = {}, {}, 0  # want: (sheet_part, ref) -> (goc, dich)
    for f, idx, orig, tr in recs:
        fc = _chart_f_cells(f)
        if fc is None or fc[0] not in sheets or idx >= len(fc[1]):
            miss += 1
            continue
        key = (sheets[fc[0]], _rc_ref(*fc[1][idx]))
        if key in want and want[key] != (orig, tr):
            want[key] = None  # 2 nhan khac nhau cung 1 o -> khong doi
        elif key not in want:
            want[key] = (orig, tr)
    # dem so o dung moi <si> (moi trang tinh)
    si_use, cells = {}, {}
    for part in sorted(set(sheets.values())):
        if part not in names:
            continue
        roots[part] = etree.fromstring(zin.read(part), parser=P)
        for c in roots[part].iter(_NS_S + "c"):
            if c.get("t") == "s":
                v = c.find(_NS_S + "v")
                try:
                    k = int((v.text or "").strip()) if v is not None else -1
                except ValueError:
                    k = -1
                si_use.setdefault(k, []).append((part, c.get("r")))
            cells[(part, (c.get("r") or "").upper())] = c
    # bang Excel (tieu de)
    tables = []
    for part in roots:
        rp = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
        if rp not in names:
            continue
        for r in etree.fromstring(zin.read(rp), parser=P).iter("{%s}Relationship" % _NS_REL):
            if (r.get("Type") or "").endswith("/table"):
                tp = _abs(posixpath.dirname(part), r.get("Target"))
                if tp in names:
                    tables.append((part, tp, etree.fromstring(zin.read(tp), parser=P)))
    changed_parts, n_ok = set(), 0
    plan = []
    for key, val in want.items():
        c = cells.get((key[0], key[1].upper()))
        if val is None or c is None:
            miss += 1
            continue
        orig, tr = val
        t = c.get("t")
        if t == "s":
            v = c.find(_NS_S + "v")
            try:
                k = int((v.text or "").strip())
            except (ValueError, AttributeError):
                miss += 1
                continue
            if k >= len(sis) or _si_text(sis[k]) != orig:
                miss += 1
                continue
            users = si_use.get(k, [])
            if any((want.get((p_, (r_ or "").upper())) or (None, None))[1] != tr for p_, r_ in users):
                miss += 1  # chuoi dung chung voi o khong phai nhan nay -> khong doi (khong lam sai o khac)
                continue
            plan.append((key, ("s", k), orig, tr))
        elif t == "inlineStr" and c.find(_NS_S + "is") is not None and _si_text(c.find(_NS_S + "is")) == orig:
            plan.append((key, ("is", c.find(_NS_S + "is")), orig, tr))
        else:
            miss += 1  # o so / cong thuc chuoi (t="str") / khong khop -> khong doi
    # kiem bang Excel truoc khi ghi
    tcol_edits, bad = [], set()
    for key, how, orig, tr in plan:
        rc = _cell_rc(key[1])
        for part, tp, troot in tables:
            if part != key[0]:
                continue
            ref = (troot.get("ref") or "").split(":")
            a, b = _cell_rc(ref[0]) if ref and ref[0] else None, _cell_rc(ref[-1]) if ref and ref[-1] else None
            if not a or not b or not (a[0] <= rc[0] <= b[0] and a[1] <= rc[1] <= b[1]):
                continue
            if troot.get("headerRowCount", "1") == "0" or rc[0] != a[0]:
                continue  # o du lieu cua bang: khong lien quan ten cot
            cols = list(troot.iter(_NS_S + "tableColumn"))
            j = rc[1] - a[1]
            if j >= len(cols) or cols[j].get("name") != orig:
                bad.add(key)
                continue
            others = {(x.get("name") or "").lower() for i, x in enumerate(cols) if i != j}
            blob = etree.tostring(troot, encoding="unicode")
            if tr.lower() in others or ("[" + orig + "]") in blob:
                bad.add(key)
                continue
            tcol_edits.append((key, tp, cols[j], tr))
    for key, how, orig, tr in plan:
        if key in bad:
            miss += 1
            continue
        if how[0] == "s":
            si = sis[how[1]]
            ts = [t for t in si.iter(_NS_S + "t") if t.getparent().tag != _NS_S + "rPh"]
            ts[0].text = tr
            for t in ts[1:]:
                t.text = ""
            if tr != tr.strip():
                ts[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            changed_parts.add(sst_name)
        else:
            ts = list(how[1].iter(_NS_S + "t"))
            ts[0].text = tr
            for t in ts[1:]:
                t.text = ""
            changed_parts.add(key[0])
        n_ok += 1
    for key, tp, col, tr in tcol_edits:
        if key not in bad:
            col.set("name", tr)
            changed_parts.add(tp)
    if not changed_parts:
        return None, 0, miss
    out_root = {sst_name: sst}
    out_root.update(roots)
    out_root.update({tp: tr_ for _p, tp, tr_ in tables})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            d = zin.read(info.filename)
            if info.filename in changed_parts:
                d = etree.tostring(out_root[info.filename], xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(info, d, compress_type=info.compress_type)
    return buf.getvalue(), n_ok, miss


def _chart_embed_pass(path, report):
    """Sau khi dich nhan bieu do: dong bo goi Excel nhung cua tung bieu do (DOCX/PPTX). Tra so o da doi."""
    import posixpath
    import zipfile

    from lxml import etree

    todo = (report or {}).pop("_chart_embed", None)
    if not todo:
        return 0
    P = etree.XMLParser(resolve_entities=False, huge_tree=True)
    new_parts, n_ok, miss = {}, 0, 0
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for part, recs in todo.items():
            if part.lower().startswith("xl/"):
                continue  # Excel: nhan lay tu o cua chinh bang tinh (da dich nhu o thuong)
            try:
                root = etree.fromstring(z.read(part), parser=P)
                ed = root.find(_NS_C + "externalData")
                rid = ed.get("{%s}id" % _NS_ODR) if ed is not None else None
                rp = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
                tgt = None
                if rid and rp in names:
                    for r in etree.fromstring(z.read(rp), parser=P).iter("{%s}Relationship" % _NS_REL):
                        if r.get("Id") == rid and r.get("TargetMode") != "External":
                            t = r.get("Target") or ""
                            tgt = t.lstrip("/") if t.startswith("/") else posixpath.normpath(
                                posixpath.join(posixpath.dirname(part), t))
                if not tgt or tgt not in names or not tgt.lower().endswith((".xlsx", ".xlsm")):
                    miss += len(recs)
                    continue
                data = new_parts.get(tgt) or z.read(tgt)
                nd, ok, ms = _embed_sync(data, recs)
                n_ok += ok
                miss += ms
                if nd is not None:
                    new_parts[tgt] = nd
            except Exception as e:  # noqa: BLE001 - goi nhung la/hong: giu nguyen (ghi chu Can soat cu van dung)
                _sd_note("office._chart_embed_pass", e)
                miss += len(recs)
    if new_parts:
        tmp = path + ".ce"
        try:
            with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
                for info in zin.infolist():
                    d = new_parts.get(info.filename)
                    zout.writestr(info, d if d is not None else zin.read(info.filename), compress_type=info.compress_type)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    report["chart_embed_cells"] = int(report.get("chart_embed_cells", 0) or 0) + n_ok
    report["chart_embed_missed"] = int(report.get("chart_embed_missed", 0) or 0) + miss
    if n_ok and not miss:
        # moi nhan da dong bo -> cau Can soat "bang so lieu nhung van tieng goc" khong con dung -> bo
        _note = report.pop("_chart_note", None)
        if _note in report.get("warnings", []):
            report["warnings"].remove(_note)
    return n_ok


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


def _xlsx_flag_unit(unit, opts):
    """FIXEYE F2: ghi nho o XLSX can to vang: chuoi dung chung <si> (theo so thu tu) hoac o
    inlineStr <is> (theo phan sheet + dia chi o). Chi o bang tinh (khong ghi chu / hinh)."""
    sink = (opts or {}).get("_g_sink")
    if not isinstance(sink, dict):
        return
    part = str(sink.get("_cur_part") or "")
    try:
        fl = sink.setdefault("xlsx_flags", set())
        if unit.tag == _NS_S + "si" and part.lower().endswith("sharedstrings.xml"):
            par = unit.getparent()
            fl.add(("s", [c for c in par if c.tag == _NS_S + "si"].index(unit)))
        elif unit.tag == _NS_S + "is" and part.lower().startswith("xl/worksheets/"):
            c = unit.getparent()
            if c is not None and c.get("r"):
                fl.add(("i", part, c.get("r")))
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("office._xlsx_flag_unit", _sd_e)


# Thu tu phan tu con cua <worksheet> (ECMA-376 CT_Worksheet): conditionalFormatting dung truoc cac the nay
_WS_AFTER_CF = ("dataValidations", "hyperlinks", "printOptions", "pageMargins", "pageSetup", "headerFooter",
                "rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags",
                "drawing", "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls",
                "webPublishItems", "tableParts", "extLst")
_ST_AFTER_DXFS = ("tableStyles", "colors", "extLst")


def _xlsx_apply_flags(src_path, path, flags, report):
    """FIXEYE F2: to vang cac o can xem lai BANG 1 QUY TAC DINH DANG CO DIEU KIEN (nen vang, dieu
    kien TRUE) - KHONG sua kieu o goc (font, vien, mau nen, dinh dang so giu nguyen 100%); nguoi
    dung bo vang = Home > Conditional Formatting > Clear Rules. (Ghi chu o bi loai: can them phan
    VML + quan he moi, de hong file hon.) Chot do-no-harm: file sau khi to phai mo duoc va khong
    mat doi tuong nao so voi goc; khong dat -> giu file chua to + bao."""
    import shutil
    import zipfile

    from lxml import etree

    if not flags:
        return 0
    S = _NS_S
    sst_idx = {i for k, *v in flags if k == "s" for i in v}
    inl = {}
    for f in flags:
        if f[0] == "i":
            inl.setdefault(f[1], set()).add(f[2])
    parser = etree.XMLParser(resolve_entities=False, huge_tree=True)
    tmp = os.path.splitext(path)[0] + ".flag" + os.path.splitext(path)[1]  # openpyxl doc theo duoi file
    n_cells = 0
    try:
        with zipfile.ZipFile(path) as zin:
            names = zin.namelist()
            sheets = [n for n in names if re.match(r"^xl/worksheets/[^/]+\.xml$", n, re.I)]
            refs = {}
            for n in sheets:
                root = etree.fromstring(zin.read(n), parser=parser)
                rr = set(inl.get(n, ()))
                for c in root.iter(S + "c"):
                    if c.get("t") == "s":
                        v = c.find(S + "v")
                        try:
                            if v is not None and int((v.text or "").strip()) in sst_idx and c.get("r"):
                                rr.add(c.get("r"))
                        except ValueError as _sd_e:
                            _sd_note("office._xlsx_apply_flags", _sd_e)
                if rr:
                    refs[n] = rr
            if not refs:
                return 0
            st_name = next((n for n in names if n.lower() == "xl/styles.xml"), None)
            if st_name is None:
                return 0
            st = etree.fromstring(zin.read(st_name), parser=parser)
            dxfs = st.find(S + "dxfs")
            if dxfs is None:
                dxfs = etree.Element(S + "dxfs")
                after = next((ch for ch in st if isinstance(ch.tag, str) and ch.tag.rsplit("}", 1)[-1] in _ST_AFTER_DXFS),
                             None)
                if after is not None:
                    after.addprevious(dxfs)
                else:
                    st.append(dxfs)
            dxf = etree.SubElement(dxfs, S + "dxf")
            pf = etree.SubElement(etree.SubElement(dxf, S + "fill"), S + "patternFill", patternType="solid")
            etree.SubElement(pf, S + "fgColor", rgb="FFFFFF00")
            etree.SubElement(pf, S + "bgColor", rgb="FFFFFF00")
            dxf_id = len([d for d in dxfs if d.tag == S + "dxf"]) - 1
            dxfs.set("count", str(dxf_id + 1))
            new_parts = {st_name: etree.tostring(st, xml_declaration=True, encoding="UTF-8", standalone=True)}
            for n, rr in refs.items():
                root = etree.fromstring(zin.read(n), parser=parser)
                pr = [int(r.get("priority")) for r in root.iter(S + "cfRule") if (r.get("priority") or "").isdigit()]
                cf = etree.Element(S + "conditionalFormatting", sqref=" ".join(sorted(rr)))
                rule = etree.SubElement(cf, S + "cfRule", type="expression", dxfId=str(dxf_id),
                                        priority=str(max(pr, default=0) + 1))
                etree.SubElement(rule, S + "formula").text = "TRUE"
                after = next((ch for ch in root if isinstance(ch.tag, str)
                              and ch.tag.rsplit("}", 1)[-1] in _WS_AFTER_CF), None)
                if after is not None:
                    after.addprevious(cf)
                else:
                    root.append(cf)
                new_parts[n] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                n_cells += len(rr)
            with zipfile.ZipFile(tmp, "w") as zout:
                for info in zin.infolist():
                    data = new_parts.get(info.filename)
                    zout.writestr(info, data if data is not None else zin.read(info.filename),
                                  compress_type=info.compress_type)
        # chot: mo duoc + khong mat doi tuong nao so voi goc
        from openpyxl import load_workbook

        load_workbook(tmp).close()
        if _office_lost(src_path, tmp):
            raise ValueError("lost objects")
        shutil.move(tmp, path)
    except Exception as e:  # noqa: BLE001 - khong to duoc -> giu file chua to (van dung), bao
        try:
            os.remove(tmp)
        except OSError as _sd_e:
            _sd_note("office._xlsx_apply_flags", _sd_e)
        report.setdefault("warnings", []).append(
            f"Không tô vàng được các ô cần xem lại trong file Excel ({type(e).__name__}) - xem danh sách trong báo cáo")
        return 0
    report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + n_cells
    report["flag_cells"] = sorted(f"{n.rsplit('/', 1)[-1]}!{r}" for n, rr in refs.items() for r in rr)
    return n_cells


def _inplace_xml_pass(src_path, dst_path, parts_re, translator, opts, report, progress=None):
    """Chep goi Office src -> dst NGUYEN BYTE; chi phan khop parts_re duoc dich chu tai cho."""
    import zipfile

    from lxml import etree

    with zipfile.ZipFile(src_path) as zin, zipfile.ZipFile(dst_path, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            _sk = (opts or {}).get("_g_sink")
            if isinstance(_sk, dict):
                _sk["_cur_part"] = info.filename  # FIXEYE F2: o nao can to vang (theo phan cua goi)
            if parts_re.match(info.filename):
                try:
                    root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
                    changed = False
                    _is_chart = "/charts/" in info.filename.lower()
                    # PowerPoint: tieu de bieu do da dich qua python-pptx -> chi dich NHAN (khong dich chong)
                    _units = [] if (_is_chart and info.filename.lower().startswith("ppt/")) else _xml_units(root, info.filename)
                    for unit, rtag, ttag in _units:
                        warn = _chart_title_warn(unit) if _is_chart else None
                        changed = _xml_unit_translate(unit, rtag, ttag, translator, opts, report, progress, warn) or changed
                    if _is_chart and (opts or {}).get("chart_labels", True):
                        changed = _chart_label_pass(root, info.filename, translator, opts, report) or changed
                    if info.filename.lower().startswith("xl/"):
                        changed = _xlsx_part_extras(root, info.filename, translator, opts, report) or changed
                    if changed:
                        data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                except etree.XMLSyntaxError as _sd_e:
                    _sd_note("office._inplace_xml_pass", _sd_e)  # phan XML hong: chep nguyen (khong dich phan do)
            zout.writestr(info, data, compress_type=info.compress_type)


def translate_xlsx_inplace(src_path, dst_path, translator, opts, progress=None):
    """FIXP: dich XLSX TAI CHO o muc XML - chep nguyen byte moi phan cua goi, chi
    thay chu trong: chuoi dung chung (<si>), o inlineStr (<is>), ghi chu (<comment>,
    threaded), doan van trong khung chu/hinh (<a:p> o xl/drawings), chu bieu do (<c:rich>).
    Cong thuc / so / ngay khong nam trong cac cho do -> 100% giu."""
    report = {"kind": "xlsx", "translated": 0, "skipped": 0, "warnings": [], "inplace": True}
    # A3/A4 (MINORFIX-C): dau/chan trang in (&-ma giu nguyen byte), loi nhac / bao loi kiem tra du lieu, chu thay
    # the cua hinh (descr/title) cung dich TAI CHO trong luot nay (_xlsx_part_extras). Ten sheet + chuoi trong
    # cong thuc GIU GOC co chu dich (C10: doi ten sheet / chuoi so sanh lam sai tham chieu, ket qua cong thuc).
    _inplace_xml_pass(src_path, dst_path, _XLSX_TEXT_PARTS, translator, opts, report, progress)
    return report




# ------------------------------------------------------------------ MINORFIX-C A3: dau/chan trang Excel
_HF_TAGS = frozenset(("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"))
# Ma &: && (chu '&'), &"font,kieu", &K mau (RRGGBB / chu de TT+NNN), &12 co chu, &P/&N (+-so: so trang cong/tru),
# &L/&C/&R (vung trai/giua/phai), &D &T &F &A &Z &G (truong), &B &I &U &E &S &X &Y &O &H (dinh dang), '&' le.
_HF_CODE_RE = re.compile(r'&&|&"[^"]*"|&K(?:[0-9A-Fa-f]{6}|\d\d[+-]\d{3})|&\d+|&[PN](?:[+-]\d+)?|&[A-Za-z]|&')
_HF_FIELDS = frozenset("PNDTFAZG")
_HF_MAX = 255  # Excel: chuoi dau/chan trang toi da 255 ky tu (ke ca ma)


def _hf_kind(code):
    if code == "&&":
        return "amp"
    if len(code) == 2 and code[1] in "LCR":
        return "sec"
    if len(code) >= 2 and code[1] in _HF_FIELDS and (len(code) == 2 or code[1] in "PN"):
        return "field"
    return "fmt"


def _hf_sig(s):
    """Chu ky ma & cua 1 chuoi dau/chan trang: thu tu ma dinh dang/vung (y het) + tap ma truong (&P, &N...).
    Dung de kiem ban dich: chu doi, MA KHONG DOI."""
    codes = [m.group(0) for m in _HF_CODE_RE.finditer(s or "")]
    return (tuple(c for c in codes if _hf_kind(c) in ("sec", "fmt")),
            tuple(sorted(c for c in codes if _hf_kind(c) == "field")))


class _HFTooLong(ValueError):
    pass


def _hf_translate(s, translator, opts):
    """A3: dich 1 chuoi dau/chan trang Excel: chia tai ma vung / dinh dang; trong moi manh, ma TRUONG (&P, &N,
    &D...) thay bang so giu cho (Google giu so, kiem tra so cua translate_text bao ve) -> dich ca cum 'Page &P of
    &N' lien mach; tra lai dung ma goc (byte y het). '&&' <-> '&'. Manh khong co chu -> giu nguyen byte.
    Tra chuoi moi (None = khong doi). Loi / ma bi doi / qua 255 ky tu -> raise (nguoi goi GIU GOC + bao)."""
    toks, pos = [], 0
    for m in _HF_CODE_RE.finditer(s):
        if m.start() > pos:
            toks.append(("txt", s[pos:m.start()], s[pos:m.start()]))
        c = m.group(0)
        k = _hf_kind(c)
        toks.append(("txt", "&", c) if k == "amp" else (k, c, c))
        pos = m.end()
    if pos < len(s):
        toks.append(("txt", s[pos:], s[pos:]))
    out, chunk, prev_code = [], [], [None]
    changed = [False]

    def flush():
        if not chunk:
            return
        raw = "".join(t[2] for t in chunk)
        plain_txt = "".join(t[1] for t in chunk if t[0] == "txt")
        if not _has_letters(plain_txt):
            out.append(raw)
            chunk.clear()
            return
        used = set(re.findall(r"\d+", plain_txt))
        ph, n, src = {}, 401, []
        for t in chunk:
            if t[0] == "field":
                while str(n) in used or any(str(n) in u for u in used):
                    n += 1
                ph[str(n)] = t[2]
                src.append(str(n))
                n += 1
            else:
                src.append(t[1])
        src = "".join(src)
        tr = _translate_para_text(src, translator, opts)
        if tr is None:
            out.append(raw)
            chunk.clear()
            return
        tr = _keep_edge_ws(src, tr)
        for num in ph:
            if len(re.findall(r"(?<!\d)" + num + r"(?!\d)", tr)) != 1:
                raise ValueError("mã trường &P/&N/&D... bị đổi khi dịch")
        res = tr.replace("&", "&&")
        res = re.sub(r"(?<!\d)(" + "|".join(ph) + r")(?!\d)", lambda mm: ph[mm.group(1)], res) if ph else res
        if prev_code[0] and re.fullmatch(r"&\d+", prev_code[0]) and res[:1].isdigit() and not raw[:1].isdigit():
            res = " " + res  # '&12' + '3...' se thanh co chu 123 -> tach bang 1 dau cach
        out.append(res)
        changed[0] = True
        chunk.clear()

    for t in toks:
        if t[0] in ("sec", "fmt"):
            flush()
            out.append(t[2])
            prev_code[0] = t[2]
        else:
            if not chunk and t[0] == "txt":
                pass
            chunk.append(t)
    flush()
    if not changed[0]:
        return None
    new = "".join(out)
    if _hf_sig(new) != _hf_sig(s):
        raise ValueError("mã định dạng &... bị đổi khi dịch")
    if len(new) > _HF_MAX:
        raise _HFTooLong(f"bản dịch dài {len(new)} ký tự, quá giới hạn {_HF_MAX} ký tự của đầu/chân trang Excel")
    return new


# A4: chu thay the cua hinh (alt-text) + loi nhac / bao loi cua kiem tra du lieu Excel
_ALT_TAGS = frozenset(("docPr", "cNvPr"))
_ALT_ATTRS = ("descr", "title")
_DV_LIMITS = {"promptTitle": 32, "prompt": 255, "errorTitle": 32, "error": 225}  # gioi han cua Excel
_FILE_NAME_RE = re.compile(r"^[\w\-. ()]+\.(png|jpe?g|gif|bmp|emf|wmf|tiff?|svg|webp)$", re.I)
# Thuoc tinh CO CHU duoc phep doi khi so khung goc/dich (moi thuoc tinh khac phai y het)
_TR_ATTRS = {"docPr": frozenset(_ALT_ATTRS), "cNvPr": frozenset(_ALT_ATTRS), "dataValidation": frozenset(_DV_LIMITS),
             "tableColumn": frozenset(("name",))}  # 1.6.8.2 B2: ten cot Bang Excel = chu o tieu de (da dich)


def _cmp_attrs(el):
    """Thuoc tinh de so khung: thuoc tinh chu (alt-text, loi nhac kiem tra du lieu) chi so CO/KHONG chu."""
    XS = "{http://www.w3.org/XML/1998/namespace}space"
    tr = _TR_ATTRS.get(el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else "", ())
    return tuple(sorted((k, ("<T>" if (v or "").strip() else v) if k in tr else v)
                        for k, v in el.attrib.items() if k != XS))


def _cmp_text(el):
    """Chu ngoai don vi chu de so khung: dau/chan trang Excel chi so MA & (chu duoc dich)."""
    ln = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
    if ln == "t":
        return ""
    if _is_chart_label_v(el):
        return ""  # 1.6.8.1: nhan danh muc / ten chuoi cua bieu do (bo nho dem chu) = vung chu duoc dich
    if ln in _HF_TAGS:
        return _hf_sig(el.text or "")
    return (el.text or "").strip()


def _attr_translate(el, attr, limit, translator, opts, report, what):
    v = el.get(attr)
    if not v or not v.strip() or not _has_letters(v) or _FILE_NAME_RE.match(v.strip()):
        return False
    try:
        tr = _translate_para_text(v, translator, opts)
    except Exception as e:  # noqa: BLE001
        report["warnings"].append(f"Không dịch được đoạn '{v[:40]}...': {e}")
        return False
    if tr is None:
        report["skipped"] += 1
        return False
    tr = _keep_edge_ws(v, tr) if v != v.strip() else tr
    if limit and len(tr) > limit:
        _write_failed(opts, v)
        report["warnings"].append(
            f"Không dịch được đoạn '{v[:40]}...': bản dịch {what} dài {len(tr)} ký tự, quá giới hạn {limit} ký tự của Excel"
            " - giữ nguyên bản gốc")
        return False
    el.set(attr, tr)
    report["translated"] += 1
    return True


def _translate_alt_text(root, translator, opts, report):
    """A4: chu thay the (descr/title) cua anh / hinh / khung (wp:docPr, pic:cNvPr, p:cNvPr, xdr:cNvPr...)."""
    changed = False
    for el in list(root.iter()):
        if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] in _ALT_TAGS:
            for a in _ALT_ATTRS:
                changed = _attr_translate(el, a, 0, translator, opts, report, "chữ thay thế") or changed
    return changed


def _xlsx_part_extras(root, name, translator, opts, report):
    """A3/A4: phan XLSX - dau/chan trang (sheet / chartsheet), kiem tra du lieu (dataValidation, ca x14),
    chu thay the hinh (drawings). Chi doi chu / thuoc tinh chu; ma & / cau truc giu nguyen."""
    low = name.lower()
    changed = False
    if low.startswith(("xl/worksheets/", "xl/chartsheets/")):
        for el in list(root.iter()):
            if not isinstance(el.tag, str):
                continue
            ln = el.tag.rsplit("}", 1)[-1]
            if ln in _HF_TAGS and (el.text or "").strip() and len(el) == 0:
                src = el.text
                try:
                    new = _hf_translate(src, translator, opts)
                except _HFTooLong as e:
                    _write_failed(opts, src)
                    report["warnings"].append(f"Không dịch được đoạn '{src[:40]}...': {e} - giữ nguyên bản gốc")
                    continue
                except Exception as e:  # noqa: BLE001
                    report["warnings"].append(f"Không dịch được đoạn '{src[:40]}...': {e}")
                    continue
                if new is None:
                    if _has_letters(re.sub(_HF_CODE_RE, " ", src)):
                        report["skipped"] += 1
                    continue
                el.text = new
                report["translated"] += 1
                changed = True
            elif ln == "dataValidation":
                for a, lim in _DV_LIMITS.items():
                    changed = _attr_translate(el, a, lim, translator, opts, report, "kiểm tra dữ liệu") or changed
    if low.startswith("xl/drawings/") and not low.startswith("xl/drawings/_rels"):
        changed = _translate_alt_text(root, translator, opts, report) or changed
    return changed


# DOCX/PPTX: python-docx / python-pptx KHONG dich SmartArt (word|ppt/diagrams), bieu do
# DOCX (word/charts) va binh luan PPTX (ppt/comments) -> truoc day giu tieng goc IM LANG.
_MEDIA_RX = re.compile(r"^(word|xl|ppt)/media/[^/]+\.(png|jpe?g|gif|bmp|tiff?)$", re.I)


_PIC_SKIP_OK = ("khong_co_chu", "da_la_ngon_ngu_dich", "khong_doi")


def enumerate_office_picture_lines(path, opts):
    """S2-b/S1-full: dong chu trong moi hinh media cua file Office ma
    _redraw_office_pictures SE gui dich (cung PX.enumerate_lines/loc voi
    redraw). Hinh trung byte chi liet ke 1 lan."""
    import hashlib
    import zipfile

    from . import picture_text as PX

    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    out, seen = [], set()
    try:
        with zipfile.ZipFile(path) as z:
            names = [i.filename for i in z.infolist() if _MEDIA_RX.match(i.filename)]
            for name in names:
                raw = z.read(name)
                dig = hashlib.md5(raw).hexdigest()
                if dig in seen:
                    continue
                seen.add(dig)
                out.extend(PX.enumerate_lines(raw, dst=dst, src=src, settings=opts))
    except Exception as e:  # noqa: BLE001 - liet ke chi la toi uu
        if type(e).__name__ == "LensWaitStopped":
            raise
        _sd_note("office.enumerate_office_picture_lines", e)
        return []
    return out


def _redraw_office_pictures(path, ext, translator, opts, report):
    """N-A (1.6.8, PREP-6; user 2026-12-03 14:03 "Sửa luôn trên ảnh ấy"). MAC DINH BAT tu PICON 2026-12-04 (user 07:42
    "Tôi đã bảo mọi chữ đều nhận diện đủ cơ mà", 07:46 "Cả PowerPoint nữa chứ"): chu TRONG ANH Word/Excel/PowerPoint
    -> ve ban dich len chinh anh (picture_text.redraw; byte anh thay CUNG TEN phan media -> anh dung o nhom hinh,
    bo cuc/trang cai, nen hinh, trang ghi chu PowerPoint deu duoc thay). Khong ve duoc an toan -> anh giu NGUYEN +
    ban dich TO VANG: (docx) 1 doan chu thich ngay duoi anh; (pptx) 1 hop chu vang ngay duoi/tren anh CUNG trang
    chieu, khong chong hinh khac - khong con cho -> ghi chu trang chieu (to vang) + canh bao; (xlsx) canh bao kem ban
    dich. Bo dich loi -> anh giu nguyen + chu GOC to vang + canh bao (khong bao gio im lang).
    Chu da la ngon ngu dich (vd nhan tieng Viet khi dich sang tieng Viet) -> giu nguyen, khong ve lai.
    Kich thuoc / vi tri / neo anh khong doi; file nguon khong bi sua."""
    import zipfile

    from . import picture_text as PX
    from .warn_i18n import wmsg

    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    gl, sp = opts.get("glossary"), opts.get("specialty", "general")

    def _tl(t, _idx=None, _line=None):
        # Trinh sua: sua mot cho chu trong hinh Office + sua tay xoa
        # vang nghi OCR cua dung dong do (picture_text.redraw).
        out = translator.translate_paragraph(t, src, dst, gl, sp)
        if getattr(translator, "last_user_edit", False):
            return out, {"user_edit": True}
        return out

    def _line_ctx(idx, _line):
        fn = getattr(translator, "segment_context", None)
        return fn(1, f"office-pic-line{idx}") if fn else None

    def _nr(_s, _t):
        return bool(getattr(translator, "last_needs_review", False) or getattr(translator, "last_was_offline", False))

    def _pf_lines(texts):  # S2: gom lo chu trong hinh
        fn = getattr(translator, "prefetch_google", None)
        if fn is not None and texts:
            fn(list(texts), src, dst, gl, sp)

    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            data = {i.filename: z.read(i.filename) for i in infos}
    except Exception as e:  # noqa: BLE001
        _sd_note("office._redraw_office_pictures", e)
        return
    changed, captions = {}, []
    PX.drain_warnings()  # PICLENS: bo dem thong bao Lens chi cho file nay
    # S2-b: liet ke dong chu MOI hinh trong file vao cua so miss chung,
    # tieu thu 1 lan theo lo day vao TM ben; ve tung hinh sau do hit cache
    # (truoc: moi hinh 1 lo nho rieng). Loi -> duong cu tung hinh.
    _wq = getattr(translator, "window_queue", None)
    if callable(_wq):
        try:
            import hashlib as _hl

            _lines, _seen = [], set()
            for _name in [i.filename for i in infos if _MEDIA_RX.match(i.filename)]:
                _dig = _hl.md5(data[_name]).hexdigest()
                if _dig in _seen:
                    continue
                _seen.add(_dig)
                _lines.extend(PX.enumerate_lines(data[_name], dst=dst, src=src, settings=opts))
            if _lines:
                _wq(_lines, src, dst, gl, sp)
            _wc = getattr(translator, "window_consume", None)
            if callable(_wc):
                _wc()
        except Exception as _e_win:  # noqa: BLE001
            if type(_e_win).__name__ == "LensWaitStopped":
                raise
            _sd_note("office.pic_window", _e_win)
    for name in [i.filename for i in infos if _MEDIA_RX.match(i.filename)]:
        new, info = PX.redraw(data[name], _tl, _nr, dst=dst, src=src, settings=dict(opts, _page_no=1), prefetch_lines=_pf_lines, line_context=_line_ctx)
        if new is not None:
            changed[name] = new
            report["pictures_redrawn"] = int(report.get("pictures_redrawn", 0) or 0) + 1
            report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + int(info.get("yellow", 0))
            report["pic_doubt_lines"] = int(report.get("pic_doubt_lines", 0) or 0) + int(info.get("yellow", 0))
            _yo = info.get("yellow_outside") or []
            if _yo:  # FIX-PC1 (a): cho vang nam giua net ve -> ghi NGOAI anh (chu thich vang), khong to len hinh
                captions.append((name, " / ".join(str(t) for _s, t in _yo), "vang_ngoai_anh", False))
                report["pic_doubt_lines"] = int(report.get("pic_doubt_lines", 0) or 0) + len(_yo)
            continue
        if info in _PIC_SKIP_OK:
            continue
        if str(info).startswith("loi:LensPictureFailed"):
            # 1.6.8.3 R3/X2: Chi Lens - Lens khong doc duoc hinh -> KHONG doc lai (khong chu may): giu hinh goc + chu thich
            # VANG "can soat" (khong giu goc im lang - M3)
            captions.append((name, "(Google Lens không đọc được hình này - giữ nguyên hình gốc, cần soát)", info, True))
            report.setdefault("picture_kept", []).append({"part": name, "why": info})
            continue
        # fallback: giu anh; ban dich (hoac chu goc neu bo dich loi) -> chu thich VANG
        lines, trs, failed = [], [], False
        try:
            from . import imageprep

            _rgb = imageprep.load_image(io.BytesIO(data[name]))
            lines = [L for L in PX.ocr_lines_checked(_rgb, src, opts)
                     if not PX.is_dst_lang(L["text"], dst) and PX.is_text_like(L, _rgb)]  # FIX-PC1 (a): bo net ve
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "LensWaitStopped":
                raise
            _sd_note("office._redraw_office_pictures", e)
            lines = []
        for L in lines:
            try:
                t = str(_tl(L["text"]) or "").strip()
            except Exception as e:  # noqa: BLE001 - bo dich loi: van bao + to vang chu goc
                _sd_note("office._redraw_office_pictures", e)
                failed, t = True, ""
            if t:
                trs.append(t)
        if trs and not failed:
            captions.append((name, " / ".join(trs), info, False))
        elif lines:
            captions.append((name, " / ".join(L["text"] for L in lines), info, True))
        if lines:  # chu goc con lai trong anh -> to vang dac (net chu giu nguyen), khong de lan
            # FIX-PC1 (a): dong nam giua net ve -> KHONG to vang len hinh (chu thich vang ben ngoai da co ban dich)
            _hin, _hout = PX.split_on_graphic(data[name], lines)
            if _hout:
                report["pic_yellow_outside"] = int(report.get("pic_yellow_outside", 0) or 0) + len(_hout)
            hl = PX.highlight_lines(data[name], _hin) if _hin else None
            if hl is not None:
                changed[name] = hl
                report["pic_kept_highlighted"] = int(report.get("pic_kept_highlighted", 0) or 0) + 1
        elif str(info).startswith(("loi:", "loi_dich:")):
            report.setdefault("picture_kept", []).append({"part": name, "why": info})
    placed = {}
    if captions and ext == ".docx":
        try:
            data["word/document.xml"] = _docx_add_picture_captions(data, captions, report)
            changed["word/document.xml"] = data["word/document.xml"]
        except Exception as e:  # noqa: BLE001
            _sd_note("office._redraw_office_pictures", e)
    if captions and ext == ".xlsx":
        try:
            _xlsx_add_picture_sheet(data, changed, captions, report)
        except Exception as e:  # noqa: BLE001
            _sd_note("office._redraw_office_pictures", e)
    notes_todo = []
    if captions and ext == ".pptx":
        try:
            placed, notes_todo = _pptx_add_picture_captions(data, changed, captions, report, dst)
        except Exception as e:  # noqa: BLE001
            _sd_note("office._redraw_office_pictures", e)
            placed, notes_todo = {}, []
    for name, tr, why, untrans in captions:
        n = name.rsplit("/", 1)[-1]
        where = placed.get(name) or {}
        if why == "vang_ngoai_anh":  # FIX-PC1 (a): anh DA ve lai; cho can xem lai nam tren hinh -> vang ngoai anh
            report["pic_yellow_outside"] = int(report.get("pic_yellow_outside", 0) or 0) + 1
            report.setdefault("warnings", []).append(wmsg("pc_pic_yellow_out", n=n, t=tr[:120]))
            continue
        report.setdefault("picture_kept", []).append({"part": name, "why": why, "untranslated": bool(untrans)})
        if untrans:
            report["pic_untranslated"] = int(report.get("pic_untranslated", 0) or 0) + 1
            report.setdefault("warnings", []).append(wmsg("pc_pic_untranslated", n=n, t=tr[:120]))
        elif where.get("notes") and where.get("notes_also"):  # FIX-PC1: anh dung chung nhieu trang chieu - 1 ghi chu
            report.setdefault("warnings", []).append(
                wmsg("pc_pic_note_shared", n=n, f=where["notes"][0], s=", ".join(str(x) for x in where["notes_also"]),
                     t=tr[:120]))
        elif where.get("notes"):
            report.setdefault("warnings", []).append(
                wmsg("pc_pic_note", n=n, s=", ".join(str(x) for x in where["notes"]), t=tr[:120]))
        elif ext == ".xlsx" and report.get("picture_sheet"):
            report.setdefault("warnings", []).append(wmsg("pc_pic_xlsx", n=n, s=report["picture_sheet"], t=tr[:120]))
        elif ext == ".pptx" and not where.get("box") and where.get("layout"):
            report.setdefault("warnings", []).append(wmsg("pc_pic_layout", n=n, t=tr[:120]))
        else:
            report.setdefault("warnings", []).append(
                f"Chữ trong ảnh {n} không vẽ lại được - giữ ảnh gốc, bản dịch: {tr[:120]}")
    try:  # PICLENS: Lens loi (anh doc bang bo doc trong may) / Lens doc khac -> 1 thong bao cho ca file
        _pend = int(PX.lens_stats().get("pending") or 0)
        if _pend:  # che do Tu dong: anh doc bang may -> viec duoc ghi de doc lai bang Lens (online_policy.pending_blocks)
            report["ocr_lens_pending_pics"] = int(report.get("ocr_lens_pending_pics") or 0) + _pend
        for _w in PX.drain_warnings():
            if _w not in report.setdefault("warnings", []):
                report["warnings"].append(_w)
    except Exception as e:  # noqa: BLE001
        _sd_note("office._redraw_office_pictures", e)
    if report.get("pictures_redrawn") and not report.get("_pic_summary"):
        report["_pic_summary"] = True
        report.setdefault("warnings", []).append(wmsg("p7_pic_redrawn", n=report["pictures_redrawn"],
                                                      y=int(report.get("pic_doubt_lines", 0) or 0)))
    if not changed and not notes_todo:
        return
    if changed:
        tmp = path + ".pic"
        try:
            with zipfile.ZipFile(tmp, "w") as zo:
                for i in infos:
                    zo.writestr(i, changed.get(i.filename, data[i.filename]))
                old_names = {i.filename for i in infos}
                for n in changed:  # PICON xlsx: trang tinh moi (phan moi, khong co trong goc)
                    if n not in old_names:
                        zo.writestr(n, changed[n], compress_type=zipfile.ZIP_DEFLATED)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    if notes_todo:
        try:
            _pptx_add_notes(path, notes_todo)
        except Exception as e:  # noqa: BLE001
            _sd_note("office._redraw_office_pictures", e)


_XL_PIC_SHEET = "SachDich - chữ trong ảnh"


def _xlsx_add_picture_sheet(data, changed, captions, report):
    """PICON: Excel - anh giu nguyen -> ban dich (hoac chu goc chua dich) ghi vao 1 TRANG TINH MOI o cuoi so, moi dong
    TO VANG (o Excel khong co cho trong chac chan quanh anh: hop chu noi se CHE o du lieu -> khong dung). Chi THEM phan
    moi + dong khai bao (workbook / rels / content types / styles); moi phan cu giu nguyen byte."""
    from lxml import etree

    S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    PR = "http://schemas.openxmlformats.org/package/2006/relationships"
    CT = "http://schemas.openxmlformats.org/package/2006/content-types"

    def _res(pn, tgt):
        if tgt.startswith("/"):
            return tgt.lstrip("/")
        d = pn.rsplit("/", 1)[0].split("/")
        for seg in tgt.split("/"):
            if seg == "..":
                d.pop()
            elif seg and seg != ".":
                d.append(seg)
        return "/".join(d)

    def _rels(pn):
        d, f = pn.rsplit("/", 1)
        rp = f"{d}/_rels/{f}.rels"
        return [] if rp not in data else [(r.get("Id"), r.get("Type") or "", _res(pn, r.get("Target") or ""))
                                          for r in etree.fromstring(data[rp]) if r.get("TargetMode") != "External"]

    wb = etree.fromstring(data["xl/workbook.xml"])
    wrels = etree.fromstring(data["xl/_rels/workbook.xml.rels"])
    sheets = wb.find(f"{{{S}}}sheets")
    rid2t = {r.get("Id"): _res("xl/workbook.xml", r.get("Target") or "") for r in wrels}
    where = {}  # media -> [ten trang tinh]
    for sh in sheets:
        sp = rid2t.get(sh.get(f"{{{R}}}id"))
        if not sp or sp not in data:
            continue
        for _i, ty, dr in _rels(sp):
            if ty.endswith("/drawing") and dr in data:
                for _j, ty2, m in _rels(dr):
                    if ty2.endswith("/image"):
                        where.setdefault(m, []).append(sh.get("name") or "")
    # style: o nen vang (them 1 fill + 1 xf, khong doi style cu)
    st = etree.fromstring(data["xl/styles.xml"])
    fills, xfs = st.find(f"{{{S}}}fills"), st.find(f"{{{S}}}cellXfs")
    fl = etree.SubElement(fills, f"{{{S}}}fill")
    pf = etree.SubElement(fl, f"{{{S}}}patternFill", patternType="solid")
    etree.SubElement(pf, f"{{{S}}}fgColor", rgb="FFFFFF00")
    etree.SubElement(pf, f"{{{S}}}bgColor", indexed="64")
    fills.set("count", str(len(fills)))
    xf = etree.SubElement(xfs, f"{{{S}}}xf", numFmtId="0", fontId="0", fillId=str(len(fills) - 1), borderId="0",
                          xfId="0", applyFill="1")
    al = etree.SubElement(xf, f"{{{S}}}alignment", wrapText="1", vertical="top")
    _ = al
    xfs.set("count", str(len(xfs)))
    yid = len(xfs) - 1
    k = 1
    while f"xl/worksheets/sheet{k}.xml" in data:
        k += 1
    part = f"xl/worksheets/sheet{k}.xml"
    rows = [("Ảnh", "Trang tính chứa ảnh", "Bản dịch chữ trong ảnh (ảnh giữ nguyên vì không vẽ lại được an toàn)")]
    for name, tr, _why, untrans in captions:
        rows.append((name.rsplit("/", 1)[-1], ", ".join(where.get(name, [])) or "?",
                     ("[CHƯA DỊCH ĐƯỢC - chữ gốc] " if untrans else "") + tr))
    ws = etree.Element(f"{{{S}}}worksheet", nsmap={None: S, "r": R})
    cols = etree.SubElement(ws, f"{{{S}}}cols")
    for i, w in ((1, 18), (2, 22), (3, 90)):
        etree.SubElement(cols, f"{{{S}}}col", min=str(i), max=str(i), width=str(w), customWidth="1")
    sd = etree.SubElement(ws, f"{{{S}}}sheetData")
    for ri, row in enumerate(rows, 1):
        r_ = etree.SubElement(sd, f"{{{S}}}row", r=str(ri))
        for ci, val in enumerate(row):
            c = etree.SubElement(r_, f"{{{S}}}c", r=f"{'ABC'[ci]}{ri}", t="inlineStr")
            if ri > 1:
                c.set("s", str(yid))
            is_ = etree.SubElement(c, f"{{{S}}}is")
            t_ = etree.SubElement(is_, f"{{{S}}}t")
            t_.text = val
            t_.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    ids = [int(r.get("Id")[3:]) for r in wrels if str(r.get("Id") or "").startswith("rId") and r.get("Id")[3:].isdigit()]
    rid = f"rId{max(ids or [0]) + 1}"
    etree.SubElement(wrels, f"{{{PR}}}Relationship", Id=rid, Target=f"worksheets/sheet{k}.xml",
                     Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet")
    sid = max([int(x.get("sheetId") or 0) for x in sheets] or [0]) + 1
    names = {x.get("name") for x in sheets}
    nm = _XL_PIC_SHEET[:31]
    while nm in names:
        nm = (nm[:28] + f" {sid}")[:31]
    etree.SubElement(sheets, f"{{{S}}}sheet", name=nm, sheetId=str(sid)).set(f"{{{R}}}id", rid)
    ct = etree.fromstring(data["[Content_Types].xml"])
    etree.SubElement(ct, f"{{{CT}}}Override", PartName="/" + part,
                     ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
    for pn, el in (("xl/workbook.xml", wb), ("xl/_rels/workbook.xml.rels", wrels), ("xl/styles.xml", st),
                   ("[Content_Types].xml", ct), (part, ws)):
        changed[pn] = data[pn] = etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)
    report["picture_sheet"] = nm
    report["picture_captions"] = int(report.get("picture_captions", 0) or 0) + len(captions)
    report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + len(captions)
    return nm


_EMU_PT = 12700


def _pptx_xfrm_box(el, P, A):
    """(x0,y0,x1,y1) EMU cua 1 hinh tren trang chieu (tinh qua cac nhom p:grpSp). Khong co xfrm -> None."""
    def _xf(e):
        for tag in (f"{{{P}}}spPr", f"{{{P}}}grpSpPr"):
            sp = e.find(tag)
            if sp is not None:
                return sp.find(f"{{{A}}}xfrm")
        return e.find(f"{{{P}}}xfrm")  # graphicFrame
    x = _xf(el)
    if x is None or x.find(f"{{{A}}}off") is None or x.find(f"{{{A}}}ext") is None:
        return None
    o, e_ = x.find(f"{{{A}}}off"), x.find(f"{{{A}}}ext")
    x0, y0 = float(o.get("x", 0)), float(o.get("y", 0))
    x1, y1 = x0 + float(e_.get("cx", 0)), y0 + float(e_.get("cy", 0))
    g = el.getparent()
    while g is not None and g.tag == f"{{{P}}}grpSp":
        gx = _xf(g)
        if gx is None:
            return None
        go, ge = gx.find(f"{{{A}}}off"), gx.find(f"{{{A}}}ext")
        co, ce = gx.find(f"{{{A}}}chOff"), gx.find(f"{{{A}}}chExt")
        if go is None or ge is None or co is None or ce is None:
            return None
        sx = float(ge.get("cx", 0)) / max(1.0, float(ce.get("cx", 1)))
        sy = float(ge.get("cy", 0)) / max(1.0, float(ce.get("cy", 1)))
        ox, oy, cx, cy = float(go.get("x", 0)), float(go.get("y", 0)), float(co.get("x", 0)), float(co.get("y", 0))
        x0, x1 = ox + (x0 - cx) * sx, ox + (x1 - cx) * sx
        y0, y1 = oy + (y0 - cy) * sy, oy + (y1 - cy) * sy
        g = g.getparent()
    return (x0, y0, x1, y1)


def _pptx_ph_boxes(data, part, P, A, R):
    """Khung cac o giu cho (placeholder) theo bo cuc/trang cai: {(type, idx): box}."""
    from lxml import etree

    out = {}

    def _rels(pn):
        d, f = pn.rsplit("/", 1)
        rp = f"{d}/_rels/{f}.rels"
        if rp not in data:
            return []
        return [(r.get("Type") or "", r.get("Target") or "") for r in etree.fromstring(data[rp])]

    def _resolve(pn, tgt):
        d = pn.rsplit("/", 1)[0].split("/")
        for seg in tgt.split("/"):
            if seg == "..":
                d.pop()
            elif seg and seg != ".":
                d.append(seg)
        return "/".join(d)

    chain, cur = [], part
    for _ in range(2):
        nxt = next((_resolve(cur, t) for ty, t in _rels(cur) if ty.endswith(("/slideLayout", "/slideMaster"))), None)
        if not nxt or nxt not in data:
            break
        chain.append(nxt)
        cur = nxt
    for pn in reversed(chain):  # trang cai truoc, bo cuc ghi de
        root = etree.fromstring(data[pn])
        for el in root.iter(f"{{{P}}}sp", f"{{{P}}}pic"):
            ph = el.find(f".//{{{P}}}nvPr/{{{P}}}ph")
            if ph is None:
                continue
            b = _pptx_xfrm_box(el, P, A)
            if b is None:
                continue
            out[(ph.get("type") or "body", ph.get("idx") or "")] = b
            out.setdefault(("type", ph.get("type") or "body"), b)
    return out


def _pptx_add_picture_captions(data, changed, captions, report, dst):
    """PICON (user 2026-12-04 07:46 "Cả PowerPoint nữa chứ"): anh giu nguyen -> hop chu VANG chua ban dich ngay DUOI
    (khong vua thi TREN) anh, cung trang chieu, trong khung trang, KHONG cham hinh nao khac (ke ca o giu cho ke
    thua tu bo cuc). Khong con cho / khong biet vi tri anh -> ghi chu trang chieu (to vang). Anh o bo cuc/trang cai
    -> canh bao (lap o nhieu trang). Tra ({ten_media: {'box':[so trang], 'notes':[so trang], 'layout':bool}}, notes)."""
    import math

    from lxml import etree

    P = "http://schemas.openxmlformats.org/presentationml/2006/main"
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pres = etree.fromstring(data["ppt/presentation.xml"])
    sz = pres.find(f"{{{P}}}sldSz")
    SW, SH = (float(sz.get("cx")), float(sz.get("cy"))) if sz is not None else (12192000.0, 6858000.0)
    # thu tu trang chieu (so trang cho nguoi dung)
    prel = {r.get("Id"): r.get("Target") for r in etree.fromstring(data["ppt/_rels/presentation.xml.rels"])}
    order = []
    lst = pres.find(f"{{{P}}}sldIdLst")
    for sid in (lst if lst is not None else []):
        t = prel.get(sid.get(f"{{{R}}}id"))
        if t:
            order.append("ppt/" + t.lstrip("/").replace("ppt/", "", 1) if not t.startswith("/") else t.lstrip("/"))
    by_media = {}
    for name, tr, why, untrans in captions:
        by_media[name] = (tr, untrans)
    placed, notes_todo = {}, []
    note_cand = {}  # FIX-PC1: media -> [(so trang chieu, phan)] can ghi chu
    rel_rx = re.compile(r"^(ppt/(slides|slideLayouts|slideMasters|notesSlides)/)_rels/([^/]+)\.rels$")
    for rp in sorted(n for n in data if rel_rx.match(n)):
        m = rel_rx.match(rp)
        part = m.group(1) + m.group(3)
        if part not in data:
            continue
        kind = m.group(2)
        rels = etree.fromstring(data[rp])
        rids = {}
        for r in rels:
            tgt = r.get("Target") or ""
            if r.get("TargetMode") == "External":
                continue
            d = part.rsplit("/", 1)[0].split("/")
            for seg in tgt.split("/"):
                if seg == "..":
                    d.pop()
                elif seg and seg != ".":
                    d.append(seg)
            full = tgt.lstrip("/") if tgt.startswith("/") else "/".join(d)
            if full in by_media:
                rids.setdefault(r.get("Id"), full)
        if not rids:
            continue
        if kind != "slides":
            for full in set(rids.values()):
                placed.setdefault(full, {}).update(layout=True)
            continue
        slide_no = (order.index(part) + 1) if part in order else 0
        root = etree.fromstring(changed.get(part, data[part]))
        tree = root.find(f".//{{{P}}}spTree")
        if tree is None:
            continue
        phb = None
        ids = [int(x.get("id")) for x in root.iter(f"{{{P}}}cNvPr") if str(x.get("id") or "").isdigit()]
        nid = max(ids or [1]) + 1
        dirty = False
        for blip in list(root.iter(f"{{{A}}}blip")):
            full = rids.get(blip.get(f"{{{R}}}embed"))
            if not full:
                continue
            tr, untrans = by_media[full]
            shp = blip
            while shp is not None and shp.tag not in (f"{{{P}}}pic", f"{{{P}}}sp", f"{{{P}}}bg"):
                shp = shp.getparent()
            rec = placed.setdefault(full, {})
            box = _pptx_xfrm_box(shp, P, A) if shp is not None and shp.tag != f"{{{P}}}bg" else None
            top = shp
            while top is not None and top.getparent() is not tree:
                top = top.getparent()
            spot = None
            if box is not None:
                if phb is None:
                    try:
                        phb = _pptx_ph_boxes(data, part, P, A, R)
                    except Exception as e:  # noqa: BLE001
                        _sd_note("office._pptx_add_picture_captions", e)
                        phb = {}
                others = []
                for ch in tree:
                    if ch is top or not isinstance(ch.tag, str) or ch.tag.rsplit("}", 1)[-1] not in (
                            "sp", "pic", "grpSp", "graphicFrame", "cxnSp", "contentPart"):
                        continue
                    b = _pptx_xfrm_box(ch, P, A)
                    if b is None:
                        ph = ch.find(f".//{{{P}}}nvPr/{{{P}}}ph")
                        if ph is not None:
                            b = phb.get((ph.get("type") or "body", ph.get("idx") or "")) or phb.get(
                                ("type", ph.get("type") or "body"))
                    if b is None:
                        others = None  # 1 hinh khong biet vi tri -> khong chung minh duoc khong chong -> ghi chu
                        break
                    others.append(b)
                if others is not None:
                    x0, y0, x1, y1 = box
                    w = max(x1 - x0, min(SW, 2286000.0))
                    bx = min(max(0.0, x0), max(0.0, SW - w))
                    gap = 45720.0
                    for fs in (14, 12, 11, 10, 9, 8):
                        cpl = max(1, int((w - 91440) / _EMU_PT / (0.6 * fs)))
                        nl = sum(max(1, math.ceil(len(seg) / cpl)) for seg in tr.split(" / ")) + 1
                        h = nl * 1.25 * fs * _EMU_PT + 91440
                        for by in (y1 + gap, y0 - gap - h):
                            cand = (bx, by, bx + w, by + h)
                            if cand[1] < 0 or cand[3] > SH or cand[2] > SW + 1:
                                continue
                            if any(not (cand[2] <= o[0] or cand[0] >= o[2] or cand[3] <= o[1] or cand[1] >= o[3])
                                   for o in others):
                                continue
                            spot = (cand, fs)
                            break
                        if spot:
                            break
            if spot is None:
                # FIX-PC1 (PC 2026-12-04 u1.pptx: anh nen dung chung 6 trang chieu -> 6 ghi chu giong het): gom lai, chi
                # 1 ghi chu o trang chieu DAU TIEN co anh (+ ke cac trang chieu khac) - ghi sau vong lap
                note_cand.setdefault(full, []).append((slide_no, part))
                continue
            (bx0, by0, bx1, by1), fs = spot
            sp_ = etree.SubElement(tree, f"{{{P}}}sp")
            nv = etree.SubElement(sp_, f"{{{P}}}nvSpPr")
            etree.SubElement(nv, f"{{{P}}}cNvPr", id=str(nid), name=f"SachDich - chu trong anh {nid}")
            nid += 1
            etree.SubElement(etree.SubElement(nv, f"{{{P}}}cNvSpPr"), f"{{{A}}}spLocks", noGrp="1")
            nv.find(f"{{{P}}}cNvSpPr").set("txBox", "1")
            etree.SubElement(nv, f"{{{P}}}nvPr")
            spr = etree.SubElement(sp_, f"{{{P}}}spPr")
            xf = etree.SubElement(spr, f"{{{A}}}xfrm")
            etree.SubElement(xf, f"{{{A}}}off", x=str(int(bx0)), y=str(int(by0)))
            etree.SubElement(xf, f"{{{A}}}ext", cx=str(int(bx1 - bx0)), cy=str(int(by1 - by0)))
            etree.SubElement(etree.SubElement(spr, f"{{{A}}}prstGeom", prst="rect"), f"{{{A}}}avLst")
            etree.SubElement(etree.SubElement(spr, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val="FFFF00")
            tb = etree.SubElement(sp_, f"{{{P}}}txBody")
            bp = etree.SubElement(tb, f"{{{A}}}bodyPr", wrap="square", lIns="45720", tIns="22860", rIns="45720",
                                  bIns="22860")
            etree.SubElement(bp, f"{{{A}}}noAutofit")
            etree.SubElement(tb, f"{{{A}}}lstStyle")
            for seg in tr.split(" / "):
                ap = etree.SubElement(tb, f"{{{A}}}p")
                ar = etree.SubElement(ap, f"{{{A}}}r")
                rpr = etree.SubElement(ar, f"{{{A}}}rPr", lang=("vi-VN" if str(dst).startswith("vi") and not untrans
                                                                  else "en-US"), sz=str(fs * 100), dirty="0")
                etree.SubElement(etree.SubElement(rpr, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val="000000")
                etree.SubElement(rpr, f"{{{A}}}latin", typeface="Arial")
                etree.SubElement(rpr, f"{{{A}}}cs", typeface="Arial")
                etree.SubElement(ar, f"{{{A}}}t").text = seg
            rec.setdefault("box", []).append(slide_no)
            report["picture_captions"] = int(report.get("picture_captions", 0) or 0) + 1
            report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + 1
            dirty = True
        if dirty:
            changed[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            data[part] = changed[part]
    from .warn_i18n import TEMPLATES as _WT

    _nl = "vi" if str(dst or "").lower().startswith("vi") else ("fr" if str(dst or "").lower().startswith("fr") else "en")
    for full, cands in note_cand.items():
        cands = sorted(set(cands), key=lambda c: (c[0] <= 0, c[0], c[1]))
        first_no, first_part = cands[0]
        others = sorted({c[0] for c in cands[1:] if c[0] and c[0] != first_no})
        tr, _u = by_media[full]
        txt = tr if not others else tr + " " + _WT["pc_pic_note_also"][_nl].format(s=", ".join(str(x) for x in others))
        notes_todo.append((first_part, txt))
        rec = placed.setdefault(full, {})
        rec["notes"] = [first_no]
        if others:
            rec["notes_also"] = others
        report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + 1
    return placed, notes_todo


def _pptx_add_notes(path, notes_todo):
    """Ghi ban dich chu trong anh vao GHI CHU trang chieu (to vang) - khi quanh anh khong con cho trong."""
    from lxml import etree
    from pptx import Presentation

    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    prs = Presentation(path)
    by_part = {}
    for sl in prs.slides:
        by_part[str(sl.part.partname).lstrip("/")] = sl
    for part, tr in notes_todo:
        sl = by_part.get(part)
        if sl is None:
            continue
        tf = sl.notes_slide.notes_text_frame
        p = tf.add_paragraph() if tf.text.strip() else tf.paragraphs[0]
        r = p.add_run()
        r.text = "[SachDich] " + tr
        rpr = r._r.get_or_add_rPr()
        hl = etree.SubElement(rpr, f"{{{A}}}highlight")
        etree.SubElement(hl, f"{{{A}}}srgbClr", val="FFFF00")
    tmp = path + ".nt"
    try:
        prs.save(tmp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _docx_add_picture_captions(data, captions, report):
    """Them 1 doan (to vang) ngay SAU doan chua anh, noi dung = ban dich chu trong anh."""
    from lxml import etree

    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    rels = etree.fromstring(data["word/_rels/document.xml.rels"])
    rid_of = {}
    for r in rels:
        tgt = str(r.get("Target") or "")
        full = tgt.lstrip("/") if tgt.startswith("/") else "word/" + tgt  # "media/image1.png" -> word/media/...
        rid_of.setdefault(full, []).append(r.get("Id"))
    root = etree.fromstring(data["word/document.xml"])
    for name, tr, _why, *_u in captions:
        for rid in rid_of.get(name, []):
            for blip in root.iter(f"{{{A}}}blip"):
                if blip.get(f"{{{R}}}embed") != rid:
                    continue
                p = blip
                while p is not None and p.tag != f"{{{W}}}p":
                    p = p.getparent()
                if p is None:
                    continue
                np_ = etree.SubElement(etree.Element(f"{{{W}}}x"), f"{{{W}}}p")
                r_ = etree.SubElement(np_, f"{{{W}}}r")
                rpr = etree.SubElement(r_, f"{{{W}}}rPr")
                etree.SubElement(rpr, f"{{{W}}}highlight").set(f"{{{W}}}val", "yellow")
                t_ = etree.SubElement(r_, f"{{{W}}}t")
                t_.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                t_.text = tr
                p.addnext(np_)
                report["picture_captions"] = int(report.get("picture_captions", 0) or 0) + 1
                report["flag_marks"] = int(report.get("flag_marks", 0) or 0) + 1
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


# Luot phu tren file da dich: chi sua chu trong cac phan nay, moi thu khac chep nguyen byte.
# (Bieu do PPTX da dich tieu de qua python-pptx -> o day CHI dich nhan danh muc/ten chuoi (_chart_label_pass).)
_EXTRA_TEXT_PARTS = {
    ".docx": re.compile(r"^word/(diagrams/(data|drawing)[^/]*\.xml|charts/chart[^/]*\.xml)$", re.I),
    ".pptx": re.compile(r"^ppt/(diagrams/(data|drawing)[^/]*\.xml|comments/[^/]+\.xml|charts/chart[^/]*\.xml)$", re.I),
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
            elif ln == "hlinkClick" and _hlink_run_empty(d):
                empty_links += 1  # MINORFIX-C: run lien ket DrawingML bi xoa chu = mat lien ket (truoc day khong thay)
        elif ln == "pPr" and d.getparent() is el:
            ppr = etree.tostring(d, method="c14n")
    return tuple(sorted(anc.items())), ppr, empty_links


def _hlink_run_empty(h):
    """a:hlinkClick nam trong a:rPr cua 1 a:r ma run do KHONG con chu."""
    rpr = h.getparent()
    r = rpr.getparent() if rpr is not None else None
    if r is None or not isinstance(r.tag, str) or r.tag.rsplit("}", 1)[-1] != "r" or rpr.tag.rsplit("}", 1)[-1] != "rPr":
        return False
    return not "".join(t.text or "" for t in r if isinstance(t.tag, str) and t.tag.rsplit("}", 1)[-1] == "t").strip()


def _chart_txpr_norm(root):
    """1.6.8.2 B3: phong tuong minh ma app ghi vao txPr cap bieu do (_fix_chart_fonts) khong tinh la 'doi khung':
    bo a:latin/a:cs cua defRPr do; txPr chi con khuon rong app tao -> bo. Ap dung GIONG NHAU cho goc va ban dich."""
    _c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    _a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    if not isinstance(root.tag, str) or root.tag != _c + "chartSpace":
        return root
    tx = root.find(_c + "txPr")
    if tx is None:
        return root
    for d in tx.findall("./%sp/%spPr/%sdefRPr" % (_a, _a, _a)):
        for ch in [x for x in d if x.tag in (_a + "latin", _a + "cs")]:
            d.remove(ch)
    kids = [x.tag for x in tx]
    if kids == [_a + "bodyPr", _a + "lstStyle", _a + "p"] and not len(tx[0]) and not tx[0].attrib and not len(tx[1]):
        p = tx[2]
        if [x.tag for x in p] == [_a + "pPr", _a + "endParaRPr"] and not p[0].attrib and len(p[0]) == 1 \
                and p[0][0].tag == _a + "defRPr" and not p[0][0].attrib and not len(p[0][0]) \
                and dict(p[1].attrib) == {"lang": "en-US"} and not len(p[1]):
            root.remove(tx)
    return root


def _office_skeleton_diff_raw(src, dst):
    """So 'khung' goi Office: ten moi phan; phan nhi phan giong byte; phan XML giong
    goc NGOAI vung chu (the, thuoc tinh, so luong, thu tu, gia tri so/vi tri...).
    Tra ve danh sach phan khac (rong = giu du). Khong doc duoc dst -> ['?']."""
    import zipfile

    from lxml import etree

    XS = "{http://www.w3.org/XML/1998/namespace}space"  # noqa: F841

    def _skel(data):
        root = _chart_txpr_norm(etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, huge_tree=True)))
        out = []

        def walk(el, depth):
            if not isinstance(el.tag, str):
                return
            ln = el.tag.rsplit("}", 1)[-1]
            if ln in _TEXT_HOLDERS:
                out.append((depth, el.tag, "TEXT", _holder_inner(el)))
                return
            attrs = _cmp_attrs(el)  # MINORFIX-C: thuoc tinh chu (alt-text / loi nhac) chi so co/khong
            txt = _cmp_text(el)  # MINORFIX-C: dau/chan trang Excel chi so ma &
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
                if "/embeddings/" in n.lower() and n.lower().endswith((".xlsx", ".xlsm")):
                    # 1.6.8.2 B2: goi Excel NHUNG cua bieu do (ten chuoi / danh muc da dich) -> so khung BEN TRONG
                    import io as _io

                    try:
                        if not _office_skeleton_diff_raw(_io.BytesIO(a), _io.BytesIO(b)):
                            continue
                    except Exception:  # noqa: BLE001
                        pass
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

    XS = "{http://www.w3.org/XML/1998/namespace}space"  # noqa: F841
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
    if _cmp_attrs(ea) != _cmp_attrs(eb):
        return False, 0, 0
    if _cmp_text(ea) != _cmp_text(eb):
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
    XS = "{http://www.w3.org/XML/1998/namespace}space"  # noqa: F841
    if not isinstance(el.tag, str):
        return ("#", str(el.tag))
    ln = el.tag.rsplit("}", 1)[-1]
    if ln in _TEXT_HOLDERS:
        return ("H", el.tag, _holder_sig(el))
    return (el.tag, _cmp_attrs(el), _cmp_text(el),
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
        _aruns = [r for r in para._p if _ln(r) == "r"]
        if _a_has_link_split(_aruns):
            _a_link_para(_aruns, translator, opts, report, progress)  # A4: lien ket giua cau - link giu chu + dich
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
        _translate_alt_text(slide._element, translator, opts, report)  # A4: chu thay the cua hinh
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


def _office_record(src_path, ext, translator, opts):
    """Luot GHI (khong dich, khong mang): chay DUNG ham dich cua file vao file tam, _translate_para_text
    chi ghi text se gui dich. Tra list text (nguyen o/doan)."""
    fn = translate_xlsx_inplace if ext == ".xlsx" else _TRANSLATORS.get(ext)
    if fn is None:
        return []
    import shutil
    import tempfile

    rec = []
    tmpd = tempfile.mkdtemp(prefix="sd-office-rec-")
    try:
        dry = os.path.join(tmpd, "rec" + ext)
        ropts = dict(opts, _record=rec, _g_sink={})
        rep = fn(src_path, dry, translator, ropts, None)
        try:
            _translate_extra_parts(dry, ext, translator, ropts, rep if isinstance(rep, dict) else {"warnings": []}, None)
        except Exception as _sd_e:  # noqa: BLE001 - phan phu: thieu thi dich tung doan
            _sd_note("office._office_record", _sd_e)
    except Exception:  # noqa: BLE001 - chi la toi uu
        rec = rec or []
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    return rec


def _split_rec(rec):
    paras, seen = [], set()
    for t in rec:
        for p in re.split(r"\n\s*\n", t):
            if p.strip() and p not in seen:
                seen.add(p)
                paras.append(p)
    return paras


def _office_prefetch(src_path, ext, translator, opts, state=None):
    """FIXT-3 (user 08:48 "Lỗi đâu sửa hết đó luôn"): truoc day moi o/doan Office
    = 1 request Google (4 file that cua user: 101/82/32/23 don vi -> ~238 request,
    nhieu CAPTCHA). Gio: 1 luot GHI chay DUNG ham dich cua file vao file tam (khong
    dich, khong mang - _translate_para_text chi ghi text), roi lay truoc Google
    THEO LO (prefetch_google: <=5000 byte, <=50 doan/lo, gian cach 5 s, lo thuat
    ngu). Luot dich that sau do KHONG doi: tung doan van qua translate_text day du
    (kiem tra so/gia tri bao ve tung doan, TM, giu goc + bao dung doan loi), chi lay
    ban da co thay vi gui request. Moi loi o day -> bo qua (dich tung doan nhu cu).

    FIXEYE-3: (1) ngon ngu goc CUA CA FILE (src=auto) duoc dat TRUOC luot dich that va ca khi
    khong lay truoc duoc (che do offline...) - quy tac tieng Viet (ten nguoi, viet tat, tu dien)
    ap cho MOI o, ke ca o khong dau ("Thoa", "Atopi."); luot ghi chay lai voi ngon ngu da biet de
    KHONG gui ten nguoi / o tu dien len Google. (2) state: danh sach doan + lo co bi dung giua
    chung (CAPTCHA) -> _translate_para_text lay truoc lai phan con lai khi Google tra loi lai."""
    pre = getattr(translator, "prefetch_google", None)
    _auto = opts.get("src_lang") == "auto" and hasattr(translator, "src_lang_hint")
    if pre is None and not _auto:
        return 0
    rec = _office_record(src_path, ext, translator, opts)
    paras = _split_rec(rec)
    if not paras:
        return 0
    if _auto:
        # FIXT-4 (do tren 4 file that cua user, Google gia): o Excel / doan ngan
        # langdetect doan bua -> moi o 1 nhom ngon ngu = 1 request rieng (o04: 12
        # request / 18 doan). Nhu PDF dat goi y ngon ngu CUA TRANG: dat ngon ngu cua
        # CA FILE (tu toan bo chu) - translate_office tra lai goi y cu khi xong.
        try:
            from .translator import detect_language

            _lang = detect_language("\n".join(paras)[:4000])
        except Exception:  # noqa: BLE001
            _lang = None
        if _lang:
            translator.src_lang_hint = _lang
            if str(_lang).lower().startswith("vi"):
                # FIXEYE-3: ghi lai voi ngon ngu file da biet (bo o ten nguoi / tu dien khoi lo Google)
                rec2 = _office_record(src_path, ext, translator, opts)
                paras = _split_rec(rec2) if rec2 else paras
    if pre is None or not paras:
        return 0
    # S1-full (Office): dong chu trong hinh liet ke cung ham loc voi redraw
    # va vao CUNG lo lay truoc voi van ban file (truoc: hinh dich rieng o
    # cuoi, lo nho). Cache-only (xuat phan da dich) thi KHONG liet ke -
    # liet ke se goi Lens. Loi -> chi van ban nhu cu.
    if opts.get("picture_text_redraw", True):
        _depth = getattr(translator, "_tl_depth", None)
        if not (callable(_depth) and _depth("_cache_only_depth")):
            try:
                paras = paras + enumerate_office_picture_lines(src_path, opts)
            except Exception as _e_pic:  # noqa: BLE001
                if type(_e_pic).__name__ == "LensWaitStopped":
                    raise
                _sd_note("office._office_prefetch.pic", _e_pic)
    try:
        got = int(pre(paras, opts["src_lang"], opts["dst_lang"], opts.get("glossary", {}),
                      opts.get("specialty", "general")) or 0)
    except Exception:  # noqa: BLE001
        got = 0
    if isinstance(state, dict):
        state["paras"] = paras
        state["done"] = set()
        state["tries"] = 0
        state["stopped"] = bool(getattr(translator, "last_prefetch_stopped", False))
    return got


OFFICE_REFETCH_MAX = 4  # FIXEYE-3: so lan toi da lay truoc lai phan con lai sau khi lo bi dung


def _office_refetch(translator, opts, para_text):
    """FIXEYE-3 (G3 v2 that: lo 50 doan dau bi CAPTCHA -> sau khi tich, 94 request TUNG O; truoc do
    14): doan vua dich xong qua Google (Google dung duoc lai) ma lo lay truoc da dung giua chung ->
    lay truoc LAI cac doan con lai theo lo. Moi loi -> bo qua (duong tung doan nhu cu)."""
    sink = (opts or {}).get("_g_sink")
    pf = sink.get("_pf") if isinstance(sink, dict) else None
    if not isinstance(pf, dict) or not pf.get("paras"):
        return
    try:
        for p in re.split(r"\n\s*\n", para_text or ""):
            pf["done"].add(p)
        if not pf.get("stopped") or pf.get("tries", 0) >= OFFICE_REFETCH_MAX:
            return
        if getattr(translator, "last_provider", None) != "google" or getattr(translator, "last_was_offline", False):
            return
        rest = [p for p in pf["paras"] if p not in pf["done"]]
        if not rest:
            pf["stopped"] = False
            return
        pre = getattr(translator, "prefetch_google", None)
        if pre is None:
            return
        if getattr(translator, "verification_deferred", False):
            return
        for _bk in ("cooldown", "browser_block"):
            _b = getattr(translator, _bk, None)
            if _b is not None and _b.is_blocked("google"):
                return  # Google van dang chan -> chua thu (khong ton luot)
        pf["tries"] = pf.get("tries", 0) + 1
        pre(rest, opts["src_lang"], opts["dst_lang"], opts.get("glossary", {}), opts.get("specialty", "general"))
        pf["stopped"] = bool(getattr(translator, "last_prefetch_stopped", False))
    except Exception as _sd_e:  # noqa: BLE001 - chi la toi uu
        _sd_note("office._office_refetch", _sd_e)


# ------------------------------------------------------------------ 1.6.8.2 B5: ngay docProps hop le
# o04 (file do openpyxl ghi): dcterms:modified "2026-11-22T13:41:00+00:00Z" (vua offset vua Z) -> khong dung W3CDTF ->
# Excel bao "Unable to get the Open property" (ca file GOC). File ra cua app luon co ngay hop le: CHI sua dung gia tri
# ngay hong trong docProps/core.xml (doi ve UTC "...Z"); moi phan khac cua goi chep NGUYEN BYTE.
_W3CDTF_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2}))?)?)?$")
_CORE_DATE_RE = re.compile(rb"(<dcterms:(created|modified)\b[^>]*>)([^<]*)(</dcterms:\2>)")


def _w3cdtf_fix(v):
    """Gia tri ngay W3CDTF hop le -> None (khong doi). Hong nhung doc duoc -> chuoi UTC 'YYYY-MM-DDThh:mm:ssZ'.
    Khong doc duoc -> '' (bo gia tri)."""
    import datetime as _dt

    t = (v or "").strip()
    if _W3CDTF_RE.match(t):
        return None
    c = t
    if re.search(r"[+-]\d{2}:?\d{2}Z$", c):
        c = c[:-1]  # "+00:00Z" -> "+00:00"
    c = c.replace(" ", "T", 1)
    if c.endswith("Z"):
        c = c[:-1] + "+00:00"
    try:
        d = _dt.datetime.fromisoformat(c)
    except ValueError:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)  # khong co mui gio: coi la UTC (W3CDTF bat buoc co TZD)
    return d.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_CHART_PART_RE = re.compile(r"^(word|ppt|xl)/charts/chart\d+\.xml$", re.I)
_DEFRPR_AFTER = ("ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst")
_TXPR_BEFORE = ("externalData", "printSettings", "userShapes", "extLst")


def _theme_fonts(z):
    """(minor, major) latin cua chu de DUY NHAT trong goi; nhieu chu de khac nhau / khong co -> None (khong doan)."""
    from lxml import etree

    found = set()
    for n in z.namelist():
        if re.match(r"^(word|ppt|xl)/theme/theme\d+\.xml$", n, re.I):
            try:
                root = etree.fromstring(z.read(n), parser=etree.XMLParser(resolve_entities=False, huge_tree=True))
            except Exception:  # noqa: BLE001
                return None
            mi = root.find(".//" + _NS_A + "minorFont/" + _NS_A + "latin")
            mj = root.find(".//" + _NS_A + "majorFont/" + _NS_A + "latin")
            if mi is None or not (mi.get("typeface") or "").strip():
                return None
            found.add(((mi.get("typeface") or "").strip(), ((mj.get("typeface") if mj is not None else "") or "").strip()))
    return found.pop() if len(found) == 1 else None


def _fix_chart_fonts(path, report=None):
    """1.6.8.2 B3 (PC 2026-12-08 23:06: Word/Excel ve nhan strCache "Thu Tu" bang PHONG KHAC khi bieu do chi theo
    phong chu de): bieu do co nhan danh muc/ten chuoi ngoai Latin-1 (vd. tieng Viet) ma txPr cap bieu do CHUA ghi
    ten phong -> ghi RO ten phong minor cua chu de (cung phong Office dang dung -> khong doi dien mao). Co ten
    phong that -> khong dung; '+mn-lt'/'+mj-lt' -> ten that. Khong ro chu de -> khong dung. Tra so bieu do da sua."""
    import zipfile

    from lxml import etree

    P = etree.XMLParser(resolve_entities=False, huge_tree=True)
    new_parts = {}
    with zipfile.ZipFile(path) as z:
        only = set((report or {}).get("_chart_font_parts") or []) if isinstance(report, dict) else set()
        charts = [n for n in z.namelist() if _CHART_PART_RE.match(n) and (not only or n in only)]
        if not charts:
            return 0
        tf = None
        for part in charts:
            try:
                data = z.read(part)
                root = etree.fromstring(data, parser=P)
            except Exception:  # noqa: BLE001
                continue
            labs = [v.text or "" for v in root.iter(_NS_C + "v") if _is_chart_label_v(v)]
            if not any(any(ord(ch) > 0xFF for ch in t) for t in labs):
                continue
            if tf is None:
                tf = _theme_fonts(z) or ("", "")
            if not tf[0]:
                return 0
            txpr = root.find(_NS_C + "txPr")
            if txpr is None:
                txpr = etree.Element(_NS_C + "txPr")
                etree.SubElement(txpr, _NS_A + "bodyPr")
                etree.SubElement(txpr, _NS_A + "lstStyle")
                ap = etree.SubElement(txpr, _NS_A + "p")
                etree.SubElement(etree.SubElement(ap, _NS_A + "pPr"), _NS_A + "defRPr")
                etree.SubElement(ap, _NS_A + "endParaRPr", lang="en-US")
                pos = None
                for i, ch in enumerate(root):
                    if isinstance(ch.tag, str) and ch.tag.rsplit("}", 1)[-1] in _TXPR_BEFORE:
                        pos = i
                        break
                if pos is None:
                    root.append(txpr)
                else:
                    root.insert(pos, txpr)
            ap = txpr.find(_NS_A + "p")
            if ap is None:
                continue
            ppr = ap.find(_NS_A + "pPr")
            if ppr is None:
                ppr = etree.Element(_NS_A + "pPr")
                ap.insert(0, ppr)
            d = ppr.find(_NS_A + "defRPr")
            if d is None:
                d = etree.SubElement(ppr, _NS_A + "defRPr")
            lat = d.find(_NS_A + "latin")
            if lat is not None:
                face = (lat.get("typeface") or "").strip()
                if face.startswith("+mn"):
                    lat.set("typeface", tf[0])
                elif face.startswith("+mj") and tf[1]:
                    lat.set("typeface", tf[1])
                else:
                    continue  # da co ten phong cu the -> khong dung
            else:
                lat = etree.Element(_NS_A + "latin", typeface=tf[0])
                pos = None
                for i, ch in enumerate(d):
                    if isinstance(ch.tag, str) and ch.tag.rsplit("}", 1)[-1] in _DEFRPR_AFTER:
                        pos = i
                        break
                if pos is None:
                    d.append(lat)
                else:
                    d.insert(pos, lat)
                if d.find(_NS_A + "cs") is None:
                    cs = etree.Element(_NS_A + "cs", typeface=tf[0])
                    lat.addnext(cs) if d.find(_NS_A + "ea") is None else d.find(_NS_A + "ea").addnext(cs)
            new_parts[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if not new_parts:
        return 0
    tmp = path + ".cf"
    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                buf = new_parts.get(info.filename)
                zout.writestr(info, buf if buf is not None else zin.read(info.filename), compress_type=info.compress_type)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if isinstance(report, dict):
        report["chart_font_fixed"] = int(report.get("chart_font_fixed", 0) or 0) + len(new_parts)
    return len(new_parts)


def _fix_core_dates(path, report=None):
    """Sua ngay hong trong docProps/core.xml cua goi `path` tai cho. Tra so gia tri da sua."""
    import zipfile

    with zipfile.ZipFile(path) as z:
        if "docProps/core.xml" not in z.namelist():
            return 0
        data = z.read("docProps/core.xml")
    n = [0]

    def _sub(m):
        try:
            val = m.group(3).decode("utf-8")
        except UnicodeDecodeError:
            return m.group(0)
        new = _w3cdtf_fix(val)
        if new is None:
            return m.group(0)
        n[0] += 1
        if new == "":
            return b""  # khong doc duoc ngay -> bo ca phan tu (khong bia ngay)
        return m.group(1) + new.encode("ascii") + m.group(4)

    fixed = _CORE_DATE_RE.sub(_sub, data)
    if not n[0]:
        return 0
    tmp = path + ".cd"
    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                buf = fixed if info.filename == "docProps/core.xml" else zin.read(info.filename)
                zout.writestr(info, buf, compress_type=info.compress_type)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if isinstance(report, dict):
        report["core_dates_fixed"] = int(report.get("core_dates_fixed", 0) or 0) + n[0]
    return n[0]


def _verify1692_hook(src_path, tmp_path, ext, translator, opts, report, sink, com_only=False):
    """1.6.9.2 Lane A: kiem tra sau dich (Word cau truc/font/dau/dau-chan
    trang/bang/anh, Excel bao toan cong thuc/so/ngay/ten sheet, ghi chu/
    binh luan da dich hay con giu goc). Loi -> vang cho khoanh duoc +
    liet ke Can soat, KHONG BAO GIO chan file ra, khong dich lai.
    com_only=True: chi mo ban dich bang Word/Excel THAT (opts
    word_com_verify/excel_com_verify/office_com_verify (cong tac
    Cai dat > Nang cao), mac dinh tat) sau khi file da
    hoan thien, truoc khi thay file dich."""
    try:
        from . import core1692_a as _c1692

        if com_only:
            if not (opts.get("word_com_verify") or opts.get("excel_com_verify")
                    or opts.get("office_com_verify")):  # cong tac Nang cao 1.6.9.2
                return
            res = _c1692.verify_office(
                src_path, tmp_path, ext, com=True, apply=False, pure=False,
                com_pdf=opts.get("verify_render_pdf"),
                timeout=int(opts.get("verify_com_timeout", 120) or 120))
            # Chi lay phan COM (kiem tra tinh da chay o moc truoc).
            com_issues = [i for i in res["issues"]
                          if i["kind"].endswith(("_com_failed", "_com_mismatch"))
                          and i.get("severity") != "info"]
            _com_info = [i for i in res["issues"]
                         if i["kind"].endswith(("_com_failed", "_com_mismatch"))
                         and i.get("severity") == "info"]
            for _ii in _com_info:
                report.setdefault("warnings", []).append(
                    "Kiểm tra bằng Office thật: " + str(_ii.get("detail", ""))
                    + "; file dịch vẫn giao bình thường, kiểm tra cấu "
                    "trúc/công thức/ghi chú vẫn đã chạy.")
            rep = report.setdefault("verify1692", {})
            rep["com"] = res.get("com")
            rep.setdefault("issues", []).extend(com_issues)
            for iss in com_issues:
                sink.setdefault("review_items", []).append(
                    {"page": None, "block": iss.get("where", ""),
                     "src": iss.get("src", ""), "dst": iss.get("dst", ""),
                     "symbols": f"{iss.get('label_vi', iss['kind'])}: {iss.get('detail', '')}"})
            if com_issues:
                report.setdefault("warnings", []).append(
                    _c1692.summary_vi(com_issues))
            _dst_com = (res.get("com") or {}).get("dst") or {}
            if _dst_com.get("status") == "no_office":
                # User da bat cong tac nhung may khong co Office that:
                # bao ro da bo qua, file dich van giao binh thuong.
                report.setdefault("warnings", []).append(
                    "Máy không có Word/Excel thật nên đã bỏ qua kiểm tra "
                    "bằng Office thật; file dịch vẫn giao bình thường, "
                    "kiểm tra cấu trúc/công thức/ghi chú vẫn đã chạy.")
            return

        def _should(text):
            # Cung bo loc voi luong dich: chu can dich that moi bao con
            # giu goc (so/ma/ten rieng/da la tieng dich thi khong bao).
            try:
                if str(opts.get("dst_lang") or "").startswith("vi"):
                    from .vi_protect import is_vi_source

                    if is_vi_source("auto", text):
                        return False
                return _needs_translation(
                    text, opts.get("src_lang"),
                    vi=_office_is_vi(opts, translator, text))
            except Exception:  # noqa: BLE001
                return False

        res = _c1692.verify_office(src_path, tmp_path, ext,
                                   should_translate=_should)
        notes = res.get("notes") or {}
        report["notes_translated"] = int(notes.get("translated", 0) or 0)
        report["notes_kept"] = int(notes.get("kept", 0) or 0) \
            + int(notes.get("missing", 0) or 0)
        report["verify1692"] = {
            "stats": res.get("stats") or {}, "notes": notes,
            "issues": res["issues"][:50],
            "issue_count": len(res["issues"]),
            "yellowed": int(res.get("yellowed", 0) or 0)}
        if res.get("xlsx_flags"):
            sink.setdefault("xlsx_flags", set()).update(res["xlsx_flags"])
        if res.get("yellowed"):
            report["flag_marks"] = int(report.get("flag_marks", 0) or 0) \
                + int(res["yellowed"])
        for iss in res["issues"]:
            if iss.get("severity") == "info":
                continue
            sink.setdefault("review_items", []).append(
                {"page": None, "block": iss.get("where", ""),
                 "src": iss.get("src", ""), "dst": iss.get("dst", ""),
                 "symbols": f"{iss.get('label_vi', iss['kind'])}: {iss.get('detail', '')}"})
        if res.get("summary_vi"):
            report.setdefault("warnings", []).append(res["summary_vi"])
        if report["notes_kept"]:
            report.setdefault("warnings", []).append(
                f"{report['notes_kept']} ghi chú/bình luận chưa dịch được "
                "- đã tô vàng chỗ khoanh được, xem danh sách cần soát")
    except Exception as _sd_e:  # noqa: BLE001 - kiem tra khong chan file ra
        _sd_note("office._verify1692_hook", _sd_e)


def translate_office(src_path, dst_path, translator, opts, progress=None):
    """Dich file Office theo duoi. Tra ve bao cao."""
    ext = os.path.splitext(src_path)[1].lower()
    from . import office_pdf as _opdf

    if ext in _opdf.LEGACY_EXTS:
        return _translate_legacy(src_path, dst_path, translator, opts, progress)
    fn = _TRANSLATORS.get(ext)
    if fn is None:
        raise ValueError(f"Không hỗ trợ định dạng Office: {ext} (chỉ .docx/.xlsx/.pptx)")
    try:  # lop sua tay: tra ban sua dung cuon/file nay
        translator.set_book_context(src_path)
    except Exception:
        pass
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
    _hint0 = getattr(translator, "src_lang_hint", None)
    try:  # PREP-6 E3: dem loi nho da xu ly an toan trong luot nay -> 1 dong canh bao cuoi luot
        from . import silent_log as _sl

        _sl.begin_job()
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("office.translate_office", _sd_e)
    try:
        _pf_state = {}
        _office_prefetch(src_path, ext, translator, opts, _pf_state)
        if _pf_state:
            sink["_pf"] = _pf_state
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
        try:  # 1.6.8.2 B2: bang du lieu nhung cua bieu do theo nhan da dich
            _chart_embed_pass(_tmp, report)
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._chart_embed_pass", _sd_e)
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
        if not _lost and not report.get("dnh_kept_file") and opts.get("fit_selfcheck", True):
            # v1.6.8.1 (docs/QUY_TAC_DICH_vi.md R4/R5/R7): tu kiem SAU chot do-no-harm - ban dich dai hon khong bi
            # che/cat/tran (Excel, PowerPoint), chu ghi vao co du trong font; sua duoc thi sua + vang + Can soat.
            try:
                from .office_fit import selfcheck as _fit_selfcheck

                _fit_selfcheck(src_path, _tmp, ext, report, opts, sink)
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("office.translate_office", _sd_e)
        if not _lost and not report.get("dnh_kept_file") \
                and opts.get("office_verify1692", True):
            # 1.6.9.2 Lane A: kiem tra Word/Excel/ghi chu SAU chot
            # do-no-harm, TRUOC to vang Excel (o Excel lech duoc them
            # vao cung danh sach vang) va truoc ve chu trong anh.
            _verify1692_hook(src_path, _tmp, ext, translator, opts,
                             report, sink)
        if _lost:
            _keep_original_office(src_path, _tmp, _lost, report)
        elif ext == ".xlsx" and sink.get("xlsx_flags") and not report.get("dnh_kept_file"):
            # FIXEYE F2: SAU chot do-no-harm (quy tac to vang la phan them, khong phai chu dich)
            _xlsx_apply_flags(src_path, _tmp, sink["xlsx_flags"], report)
            try:
                from .error_codes import log_event

                log_event("WARN", "E-FIT-01", "office-kept-original", {"lost": _lost, "ext": ext})
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("office.translate_office", _sd_e)
        if opts.get("picture_text_redraw", True) and not _lost and not report.get("dnh_kept_file"):
            # N-A (1.6.8, MAC DINH BAT tu PICON 2026-12-04): ve ban dich len anh - SAU chot do-no-harm
            try:  # PICON: loi bat ky -> file dich van giu (anh nguyen goc), ghi lai, khong bao gio hong ca file
                _redraw_office_pictures(_tmp, ext, translator, opts, report)
            except Exception as _e_px:  # noqa: BLE001
                if type(_e_px).__name__ == "LensWaitStopped":
                    # PICLENS-2 (bat duoc boi test_piclens F5): che do Chi Lens, user bam Dung khi dang CHO Lens doc anh
                    # -> dung dot nhu dung luc cho Google Dich (khong luu file voi anh chua dich + bao 'loi anh' sai)
                    raise
                _sd_note("office._redraw_office_pictures", _e_px)
                from .warn_i18n import wmsg as _wm

                report.setdefault("warnings", []).append(_wm("pc_pic_err"))
        try:  # 1.6.8.2 B5: ngay trong docProps/core.xml phai dung W3CDTF (goc hong -> Excel khong mo duoc)
            _fix_core_dates(_tmp, report)
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._fix_core_dates", _sd_e)
        try:  # 1.6.8.2 B3: nhan bieu do tieng Viet -> ghi ro ten phong chu de (Office het tu doi phong "Thu Tu")
            if (report or {}).get("_chart_font_parts"):
                _fix_chart_fonts(_tmp, report)
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office._fix_chart_fonts", _sd_e)
        (report or {}).pop("_chart_font_parts", None)
        if not _lost and not report.get("dnh_kept_file"):
            # 1.6.9.2 Lane A: Word/Excel THAT mo ban dich kiem tra
            # (chi khi opts bat; loi chi liet ke, khong chan file ra).
            _verify1692_hook(src_path, _tmp, ext, translator, opts,
                             report, sink, com_only=True)
        os.replace(_tmp, dst_path)
        outdest.verify_written(dst_path)  # FIXJ-P2
    finally:
        try:
            if hasattr(translator, "src_lang_hint"):
                translator.src_lang_hint = _hint0  # FIXT-4: tra goi y ngon ngu cu
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("office.translate_office", _sd_e)
        if os.path.exists(_tmp):
            try:
                os.remove(_tmp)
            except OSError as _sd_e:
                _sd_note("office.translate_office", _sd_e)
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
    report["online_rejected_blocks"] = min(failed, int(sink.get("online_rejected", 0)))
    report["pending_blocks"] = max(off, 0) + failed - report["online_rejected_blocks"]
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
                _opts.pop("_legacy_src", None)
                # B6: file .doc/.xls/.ppt -> viec nang cap ghi file GOC (ban doi tam bi xoa; nang cap doi lai)
                PendingUpgrades().record((opts or {}).get("_legacy_src") or src_path, dst_path, _opts, report,
                                         mode=_mode)
        except Exception as _sd_e:
            _sd_note("office.translate_office", _sd_e)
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
    try:  # PREP-6 E3: loi nho da xu ly an toan -> report["internal_errors"] + 1 dong canh bao
        from . import silent_log as _sl

        _ext = _sl.end_job()
        if _ext:
            report.setdefault("internal_errors", []).extend(_ext)
            _sl.summary_warning(report)
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("office.translate_office", _sd_e)
    return report


class LegacyConvertError(RuntimeError):
    """B6: khong doi duoc file .doc/.xls/.ppt sang dinh dang moi (cau tieng Viet 1 dong cho nguoi dung)."""


def _translate_legacy(src_path, dst_path, translator, opts, progress=None):
    """1.6.8.2 B6: .doc/.xls/.ppt -> doi sang .docx/.xlsx/.pptx bang Office tren may (thu muc tam rieng) -> dich nhu
    file moi -> file dich DANG MOI (dst phai co duoi moi). Ban doi tam luon bi xoa. Khong co Office -> loi 1 dong."""
    import shutil
    import tempfile

    from . import office_pdf as _opdf
    from .warn_i18n import wmsg

    ext = os.path.splitext(src_path)[1].lower()
    new_ext = _opdf.LEGACY_EXTS[ext]
    if os.path.splitext(dst_path)[1].lower() != new_ext:
        dst_path = os.path.splitext(dst_path)[0] + new_ext
    work = tempfile.mkdtemp(prefix="sd_legacy_")
    try:
        st, res = _opdf.convert_legacy(src_path, work)
        if st == "no_office":
            raise LegacyConvertError(wmsg("legacy_no_office", x=ext, y=new_ext))
        if st != "ok":
            raise LegacyConvertError(wmsg("legacy_conv_failed", x=ext, e=res))
        o2 = dict(opts or {})
        o2["_legacy_src"] = (opts or {}).get("_legacy_src") or src_path
        rep = translate_office(res, dst_path, translator, o2, progress)
        rep["file"] = os.path.basename(src_path)
        rep["legacy_from"] = ext
        rep["dst_path"] = dst_path
        rep.setdefault("warnings", []).insert(0, wmsg("legacy_converted", x=ext, y=new_ext))
        return rep
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _offline_count(translator):
    n = getattr(translator, "offline_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "offline_count", 0) or 0
    return n if isinstance(n, int) else 0


def office_output_path(src_path, output_dir=""):
    """Duong dan file dich: <ten>-vi.<ext> trong thu muc xuat (neu co). .doc/.xls/.ppt -> duoi MOI (B6)."""
    base = os.path.basename(src_path)
    stem, ext = os.path.splitext(base)
    from .office_pdf import legacy_target_ext

    ext = legacy_target_ext(base)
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
