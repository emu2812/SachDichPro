"""AE (v1.6.7): MUC LUC (bookmarks/outline) cho ban dich PDF + sua link named.

Do that truoc khi sua (AE/logs/outline_before.log): ban dich KHONG co muc luc
(goc 8 muc nhieu cap -> dich 0 muc) va link noi bo kieu NAMED destination bi
roi im lang (goc 2 link -> dich 1). Nguyen nhan: ``_translate_pdf_layout_inner``
chep tung trang bang ``insert_pdf(from_page=pno, to_page=pno)`` - outline va cay
/Dests cua catalog khong di theo trang; vong gan lai link chi xu ly GOTO + URI.

Module nay (mot diem goi tu pdf_translate, khong bao gio lam hong ban dich):
  * ``carry_outline(src_doc, out_doc, translator, opts, report)`` - doc outline
    goc (``get_toc(simple=False)``), DICH tieu de bang DUNG translator cua job
    (cung duong ``_translate_one`` nhu khoi thuong -> mask y khoa / glossary /
    kiem so / che do dich (3) chi offline do translator lo), giu nguyen cap, thu
    tu, trang dich, toa do dich, zoom, dam/nghieng/mau/thu gon; dich NAMED dest
    sang GOTO tuong minh (cay /Dests khong con trong file dich). Tieu de khong
    dich duoc -> giu goc + bao (warn_i18n ``outline_kept``). Muc tro toi trang
    khong co trong file dich -> giu tieu de (da dich), bo dich trang + bao.
  * ``named_link_to_goto(link, src_doc)`` - doi link NAMED (get_links kind 4,
    toa do 'to' la toa do PDF tho) sang link GOTO toa do HIEN THI de vong gan
    link san co cua pdf_translate xu ly y het link GOTO.

Tieu de muc luc la VAN BAN RIENG (khong nam tren trang) -> van dich du trang
dich nam ngoai khoang trang da chon.
"""

from __future__ import annotations

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

from .error_codes import log_event

LINK_NONE, LINK_GOTO, LINK_URI, LINK_LAUNCH, LINK_NAMED, LINK_GOTOR = 0, 1, 2, 3, 4, 5
_STOP_NAMES = ("JobStopped", "OnlineWaitStopped", "_OnlineWaitStopped")
_KEEP_KEYS = ("bold", "italic", "color", "collapse")
_MAX_LIST = 5  # so tieu de liet ke trong canh bao


def _wmsg(key, **kw):
    try:
        from .warn_i18n import wmsg

        return wmsg(key, **kw)
    except Exception:  # noqa: BLE001
        return f"{key}: {kw}"


def _raw_to_display(page, pt):
    """Diem toa do PDF THO (nhu mang /XYZ) -> toa do hien thi cua trang
    (cung he voi 'to' cua link GOTO trong get_links)."""
    p = fitz.Point(pt) * page.transformation_matrix
    return p * page.rotation_matrix


def _raw_to_toc_point(page, pt):
    """Diem toa do PDF THO -> toa do 'to' ma Document.set_toc mong doi
    (set_toc: y = cropbox.height - y; roi * rotation_matrix -> tho)."""
    q = fitz.Point(pt) * ~page.rotation_matrix
    return fitz.Point(q.x, page.cropbox.height - q.y)


def named_link_to_goto(link, src_doc):
    """Link NAMED (kind 4) da duoc MuPDF giai ra trang -> link GOTO (kind 1)
    toa do hien thi. Tra None neu khong giai duoc (giu hanh vi cu: bo link)."""
    try:
        if link.get("kind") != LINK_NAMED:
            return None
        pno = link.get("page")
        if not isinstance(pno, int) or not (0 <= pno < len(src_doc)):
            return None
        new = {"kind": LINK_GOTO, "from": fitz.Rect(link["from"]), "page": pno}
        if link.get("to") is not None:
            new["to"] = _raw_to_display(src_doc[pno], link["to"])
        if link.get("zoom"):
            new["zoom"] = link["zoom"]
        return new
    except Exception:  # noqa: BLE001
        return None


def _out_dest(dest, src_doc, n_out):
    """Dich (dest) cua 1 muc outline goc -> dict cho set_toc tren file dich.
    Tra (dict, dropped_bool)."""
    d = {k: dest[k] for k in _KEEP_KEYS if k in dest}
    kind = dest.get("kind", LINK_NONE)
    pno = dest.get("page")
    if kind in (LINK_GOTO, LINK_NAMED) and isinstance(pno, int) and pno >= 0:
        if pno >= n_out:
            d["kind"] = LINK_NONE
            return d, True
        d["kind"] = LINK_GOTO
        d["page"] = pno
        to = dest.get("to")
        if to is not None:
            d["to"] = _raw_to_toc_point(src_doc[pno], to) if kind == LINK_NAMED else fitz.Point(to)
        d["zoom"] = dest.get("zoom") or 0
        return d, False
    if kind == LINK_URI and dest.get("uri"):
        d.update(kind=LINK_URI, uri=dest["uri"])
        return d, False
    if kind in (LINK_LAUNCH, LINK_GOTOR) and dest.get("file"):
        d.update({k: dest[k] for k in ("kind", "file", "page", "to", "zoom") if k in dest})
        return d, False
    d["kind"] = LINK_NONE
    return d, kind not in (LINK_NONE,)


def _needs_translation(title):
    return any(ch.isalpha() for ch in title or "")


def _translate_titles(titles, translator, opts, rep):
    """Dich danh sach tieu de (khong trung). Tra dict {title: ban_dich|None}."""
    from . import pdf_translate as PT  # lazy: tranh vong import

    src, dst = opts.get("src_lang", "auto"), opts.get("dst_lang", "vi")
    glossary = dict(opts.get("glossary", {}) or {})
    specialty = opts.get("specialty", "general")
    uniq = []
    for t in titles:
        if _needs_translation(t) and t not in uniq:
            uniq.append(t)
    out = {}
    if not uniq:
        return out
    PT._prefetch_page(translator, uniq, src, dst, glossary, specialty)
    stopped = False
    for t in uniq:
        if stopped:
            out[t] = None
            continue
        scratch = {"warnings": [], "offline_blocks": 0}
        try:
            tr = PT._translate_one(translator, t, src, dst, glossary, specialty, scratch, "Mục lục")
        except Exception as e:  # noqa: BLE001 - 1 tieu de loi khong lam hong ban dich
            if type(e).__name__ in _STOP_NAMES:
                stopped = True  # user bam Dung: khong gui them request nao
            out[t] = None
            rep["errors"] += 1
            log_event("WARNING", "E-TR-01", f"Muc luc: tieu de khong dich duoc ({type(e).__name__})")
            continue
        tr = (tr or "").strip()
        if not tr:
            out[t] = None
            continue
        out[t] = tr
        rep["offline"] += int(scratch.get("offline_blocks") or 0)
        rep["review"] += int(scratch.get("review_blocks") or 0)
    rep["stopped"] = stopped
    return out


def carry_outline(src_doc, out_doc, translator, opts, report):
    """Dich + gan muc luc goc vao file dich. KHONG BAO GIO raise (loi -> file
    dich van giao, chi thieu/giu goc muc luc + canh bao). Tra dict tom tat
    (cung ghi vao report['outline'])."""
    rep = {"entries": 0, "translated": 0, "kept": 0, "kept_titles": [], "no_text": 0,
           "dest_dropped": 0, "named_fixed": 0, "offline": 0, "review": 0, "errors": 0,
           "stopped": False, "written": False}
    try:
        toc = src_doc.get_toc(simple=False)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-PDF-04", f"Khong doc duoc muc luc goc: {type(e).__name__}")
        toc = []
    if not toc:
        report["outline"] = rep  # PDF khong co muc luc (vd scan) -> thoi
        return rep
    rep["entries"] = len(toc)
    # RANGE (v1.6.7): dich theo khoang trang -> chi dich tieu de tro toi trang
    # TRONG khoang; muc tro ra ngoai khoang giu nguyen (khong gui di dich, khong
    # tinh la "chua dich" - user chon khong dich phan do).
    _sel = None
    if str(opts.get("page_range") or "").strip():
        from . import page_range as _pr

        try:
            _sel = _pr.from_spec(opts.get("page_range"))
        except Exception:  # noqa: BLE001 - khoang hong -> an toan: khong dich muc nao
            _sel = set()

    def _in_sel(_e):
        return _sel is None or (isinstance(_e[2], int) and (_e[2] - 1) in _sel)

    rep["out_of_range"] = 0
    titles = [str(e[1] or "") for e in toc if _in_sel(e)]
    try:
        tmap = _translate_titles(titles, translator, opts, rep)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-TR-01", f"Dich muc luc loi: {type(e).__name__}")
        tmap = {}
    new_toc = []
    n_out = len(out_doc)
    for lvl, title, _page, *rest in toc:
        title = str(title or "")
        dest = rest[0] if rest and isinstance(rest[0], dict) else {}
        if not _needs_translation(title):
            rep["no_text"] += 1
            new_title = title
        elif not _in_sel([lvl, title, _page]):
            rep["out_of_range"] += 1  # RANGE: ngoai khoang -> giu goc theo lua chon
            new_title = title
        elif tmap.get(title):
            rep["translated"] += 1
            new_title = tmap[title]
        else:
            rep["kept"] += 1
            if title not in rep["kept_titles"]:
                rep["kept_titles"].append(title)
            new_title = title
        try:
            d, dropped = _out_dest(dest, src_doc, n_out)
        except Exception:  # noqa: BLE001
            d, dropped = {"kind": LINK_NONE}, True
        if dest.get("kind") == LINK_NAMED and not dropped:
            rep["named_fixed"] += 1
        rep["dest_dropped"] += int(dropped)
        page1 = d["page"] + 1 if d.get("kind") == LINK_GOTO else -1
        new_toc.append([int(lvl), new_title, page1, d])
    try:
        out_doc.set_toc(new_toc)
        rep["written"] = True
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-PDF-04", f"Khong ghi duoc muc luc vao file dich: {type(e).__name__}")
        try:  # luoi cuoi: muc luc toi gian (cap/tieu de/trang) con hon mat het
            out_doc.set_toc([[e[0], e[1], e[2]] for e in new_toc])
            rep["written"] = True
        except Exception:  # noqa: BLE001
            pass
    warns = report.setdefault("warnings", [])
    if not rep["written"]:
        warns.append(_wmsg("outline_write_fail", n=rep["entries"]))
    if rep["kept"]:
        shown = "; ".join(rep["kept_titles"][:_MAX_LIST]) + (" …" if len(rep["kept_titles"]) > _MAX_LIST else "")
        warns.append(_wmsg("outline_kept", n=rep["kept"], s=shown))
        # Cho Google dich lai sau (N3/B2 dem qua failure_reasons['loi_dich']).
        fr = report.get("failure_reasons")
        if fr is not None:
            fr["loi_dich"] = fr.get("loi_dich", 0) + rep["kept"]
    if rep["offline"]:
        warns.append(_wmsg("outline_offline", n=rep["offline"]))
        report["offline_blocks"] = int(report.get("offline_blocks") or 0) + rep["offline"]
    if rep["review"]:
        warns.append(_wmsg("outline_review", n=rep["review"]))
    if rep["dest_dropped"]:
        warns.append(_wmsg("outline_dest_dropped", n=rep["dest_dropped"]))
    report["outline"] = rep
    return rep
