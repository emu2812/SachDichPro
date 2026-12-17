"""PMT-2 (1.6.8): ho so cho TUNG DOAN + so ky hieu + so ky tu goc moi trang.

CHI GHI, KHONG DOI CACH XU LY: moi ham o day doc du lieu cua trang sau khi
_translate_text_page_core da chay xong (khoi, o bang, ke hoach viet, khoi da viet,
vet vang) va ghi ra report["para_records"][trang] dang du lieu thuan (khong giu
tham chieu toi doi tuong PyMuPDF / dict khoi). Moi loi o day bi bat va ghi log;
khong bao gio lam hong trang hay doi file dich.

Truong cua 1 ho so (khung lay tu BabelDOC schema.dsl.rs Paragraph, doi cho hop app):
  id        ma doan on dinh theo VI TRI (p0001-b003 + khoa khung tron 0.5 pt) - khong theo chu
  role      header_footer / list_item / list_number / heading / body / table_cell / in_table /
            number / formula
  bbox      khung goc (pt)
  style     font, size, bold, italic, color
  src_chars so ky tu goc (khong tinh dau cach)
  status    translated / same_as_source / kept / kept_not_fit / restored_original /
            skipped_number / skipped_formula / in_table / preserved_page
  typeset   co chu da viet, he so co (size/base), khung viet, mixed/atoms (chi khi da viet)
  flags     ly do vet vang co cham khung doan (sau buoc chuyen 'Trang N: ma' -> khung)
  symbols   so ky hieu: {ky hieu: [so lan trong goc, so lan trong ban dich]} + 'lost'

Ghi ra dia: CHI khi opts["para_record_dir"] hoac bien moi truong SACHDICH_PARA_RECORD_DIR
duoc dat (do / xuat Word sau nay). Mac dinh KHONG ghi gi canh file cua nguoi dung.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

# Ky hieu can theo doi (PMT-1/N2): chu Hy Lap, micro, chi so tren/duoi, dau toan hoc hay gap
# trong sach y khoa. Khong tinh chu so thuong (so lieu da co check_numbers).
SYMBOL_RE = re.compile(
    "[\u0370-\u03ff\u1f00-\u1fff\u00b5\u2070-\u209f\u00b2\u00b3\u00b9"
    "\u00b1\u00d7\u00f7\u2190-\u21ff\u2200-\u22ff\u2264\u2265\u2032\u2033\u00b0\u2030\u2126\u2206]"
)
# Cac cap viet khac nhau nhung la 1 ky hieu (MEMORY: app coi µ U+00B5 = μ U+03BC)
_SYM_FOLD = str.maketrans({"\u00b5": "\u03bc", "\u2126": "\u03a9", "\u2206": "\u0394"})

_KEPT_WHY = ("kept", "kept_part", "kept_sent", "src_bad", "src_damaged")


def symbol_counts(text) -> Counter:
    return Counter(SYMBOL_RE.findall(str(text or "").translate(_SYM_FOLD)))


def ledger(src_text, trans_text, src_only=False):
    """So ky hieu cua 1 doan: {ky hieu: [goc, dich]}, va tong so mat (goc > dich).
    src_only: chi xet ky hieu CO trong goc (chu da ve doc theo khung co the dinh chu doan ben)."""
    s, t = symbol_counts(src_text), symbol_counts(trans_text)
    keys = set(s) if src_only else set(s) | set(t)
    d = {k: [s.get(k, 0), t.get(k, 0)] for k in sorted(keys)}
    lost = sum(max(0, a - b) for a, b in d.values())
    return d, lost


def begin(report, pno):
    """Goi o dau _translate_text_page_core: tao ngu canh rong cho trang (ghi de lan dung lai truoc)."""
    ctx = {}
    try:
        report.setdefault("_pmt2_ctx", {})[pno] = ctx
    except Exception:  # noqa: BLE001 - report gia (test) - van tra ctx de code goi khong loi
        pass
    return ctx


def _key(bb):
    return tuple(round(float(v) * 2) / 2 for v in bb[:4])


def _ov(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _area(r):
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _style(b, dominant_style):
    try:
        bold, ital = dominant_style(b)
    except Exception:  # noqa: BLE001
        bold, ital = False, False
    col = b.get("color")
    if isinstance(col, (list, tuple)):
        col = [round(float(c), 3) for c in col]
    return {"font": str(b.get("font") or ""), "size": round(float(b.get("size") or 0), 2),
            "bold": bool(bold), "italic": bool(ital), "color": col}


def _ckey(c):
    return (tuple(round(float(v), 1) for v in c["bbox"]), c["c"])


def _drawn_runs(out_page, rect, owned=None, visible_only=False):
    """PREP-8 0b: cac manh chu DA VE trong khung (thu tu doc) -> [{text, bold, italic, script, color, bbox}];
    script = 'sup'/'sub' khi co nho hon <= 85% co dong va duong co so cao/thap hon. Loi -> None."""
    try:
        import fitz  # noqa: PLC0415

        R = fitz.Rect(rect)
        d = out_page.get_text("rawdict", clip=R)
        runs = []
        for bl in d.get("blocks", []):
            for ln in bl.get("lines", []):
                sps = []
                for sp in ln.get("spans", []):  # CUNG luat chon chu voi get_textbox (trans_text): tam ky tu trong khung
                    if visible_only and sp.get("alpha", 255) == 0:
                        continue  # PREP-11 trang scan: bo lop chu AN (render_mode 3, de tim kiem) - khong phai chu da ve
                    ch = [c for c in sp.get("chars", []) if R.contains(fitz.Point((c["bbox"][0] + c["bbox"][2]) / 2,
                                                                                    (c["bbox"][1] + c["bbox"][3]) / 2))
                          and (owned is None or _ckey(c) in owned)]
                    if ch:
                        sps.append(dict(sp, text="".join(c["c"] for c in ch),
                                        bbox=(ch[0]["bbox"][0], ch[0]["bbox"][1], ch[-1]["bbox"][2], ch[-1]["bbox"][3])))
                if not sps:
                    continue
                big = max(float(sp["size"]) for sp in sps)
                base = max((sp for sp in sps if float(sp["size"]) >= 0.85 * big), key=lambda sp: len(sp["text"]))
                by = float(base["origin"][1])
                for sp in sps:
                    f = str(sp.get("font", "")).lower()
                    scr = None
                    if float(sp["size"]) <= 0.85 * big:
                        oy = float(sp["origin"][1])
                        scr = "sup" if oy < by - 0.5 else ("sub" if oy > by + 0.5 else None)
                    runs.append({"text": sp["text"], "bold": bool(sp["flags"] & 16) or "bold" in f,
                                 "italic": bool(sp["flags"] & 2) or "italic" in f or "oblique" in f,
                                 "script": scr, "color": int(sp.get("color", 0)),
                                 "bbox": [round(float(v), 2) for v in sp["bbox"]]})
                if runs and not runs[-1]["text"].endswith(" "):
                    runs.append({"text": " ", "bold": False, "italic": False, "script": None, "color": 0, "bbox": None})
        return runs
    except Exception:  # noqa: BLE001
        return None


def _dedupe_runs(recs, out_page):
    """PREP-8 0b: khung viet cua 2 doan co the chong nhau (tieu de keo xuong dong dau doan than) -> cung ky tu da ve
    roi vao 2 ho so (Word lap chu; do that G1 p8: 333 ky tu). Moi KY TU giu o DUNG 1 ho so: ho so co khung GOC chua tam
    ky tu (nhieu -> khung nho nhat; khong co -> gan tam nhat); dung lai trans_runs/trans_text cua cac ho so bi cham."""
    import fitz  # noqa: PLC0415

    cand = [(ri, fitz.Rect(r["_wrect"])) for ri, r in enumerate(recs) if r.get("_wrect") and r.get("trans_runs") is not None]
    # PREP-9: doan KHONG dich (giu goc / giong goc / so) van con chu goc ve tai khung goc -> cung la chu so huu; truoc
    # day khung viet cua doan dich ben canh nuot ca chu do (G1 p2: 'IgG (γ)' vao ca o tieu de -> Word lap chu).
    keep = [(ri, fitz.Rect(r["bbox"])) for ri, r in enumerate(recs)
            if not r.get("_wrect") and r.get("status") != "translated" and r.get("role") not in ("in_table",)]
    if not cand or len(cand) + len(keep) < 2:
        return
    owners = {}
    d = out_page.get_text("rawdict")
    for bl in d.get("blocks", []):
        for ln in bl.get("lines", []):
            for sp in ln.get("spans", []):
                for c in sp.get("chars", []):
                    cx, cy = (c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2
                    hit = [ri for ri, R in cand if R.contains(fitz.Point(cx, cy))]
                    if not hit:
                        continue
                    hit += [ri for ri, R in keep if R.contains(fitz.Point(cx, cy))]
                    if len(hit) < 2:
                        continue

                    def score(ri, cx=cx, cy=cy):
                        bx = recs[ri]["bbox"]
                        inside = bx[0] <= cx <= bx[2] and bx[1] <= cy <= bx[3]
                        # NEXT-5c (G1 p1 that: tieu de 'Khiếm khuyết đường truyền tín hiệu Cytokine' dai hon khung goc ->
                        # 'ytokine' ra NGOAI khung ben PHAI; doan than tren co khung viet chong xuong -> cham-tung-ky-tu
                        # chia 'C|ytokine', 'ytokine' sang cuoi doan than (khong vang)). Dong chu dich dai ra NGANG la
                        # chuyen thuong; nen xet KHOANG CACH DOC truoc (dong nam trong dai doc cua ho so nao), roi ngang.
                        dy = abs(cy - min(max(cy, bx[1]), bx[3]))
                        dx = abs(cx - min(max(cx, bx[0]), bx[2]))
                        return (0 if inside else 1, dy, dx, (bx[2] - bx[0]) * (bx[3] - bx[1]))

                    owners[_ckey(c)] = min(hit, key=score)
    if not owners:
        return
    touched = set(owners.values()) | {ri for ri, _R in cand}
    keep_ids = {ri for ri, _R in keep}
    for ri in touched:
        if ri in keep_ids:
            continue  # doan khong dich giu nguyen chu goc cua no
        r = recs[ri]
        mine = {k for k, o in owners.items() if o == ri}
        lost = {k for k, o in owners.items() if o != ri}
        if not lost:
            continue
        allc = set()
        for bl in d.get("blocks", []):
            for ln in bl.get("lines", []):
                for sp in ln.get("spans", []):
                    for c in sp.get("chars", []):
                        k = _ckey(c)
                        if k not in lost or k in mine:
                            allc.add(k)
        new = _drawn_runs(out_page, r["_wrect"], allc)
        if new is None:
            continue
        before = len(re.sub(r"\s", "", r.get("trans_text", "")))
        r["trans_runs"] = new
        r["trans_text"] = "".join(x["text"] for x in new).strip()
        mv = before - len(re.sub(r"\s", "", r["trans_text"]))
        if mv:
            r["chars_moved"] = mv


def build_page(report, pno, src_page=None, helpers=None, out_page=None):
    """Dung ho so cho trang pno tu ngu canh da ghi. Tra ve danh sach ho so (cung ghi vao report)."""
    ctx = (report.get("_pmt2_ctx") or {}).pop(pno, None)
    if ctx is None:
        return None
    h = helpers or {}
    ref = h["block_ref"]
    is_num = h["is_number_only"]
    is_math = h["is_math_block"]
    dom = h["dominant_style"]
    recs = []
    marks = [(tuple(m[0])[:4] if not hasattr(m[0], "x0") else (m[0].x0, m[0].y0, m[0].x1, m[0].y1), m[1])
             for m in ((report.get("_flag_marks") or {}).get(pno) or [])]
    if ctx.get("preserved"):
        for i, b in enumerate(ctx.get("blocks") or []):
            recs.append({"id": ref(pno, i), "key": _key(b["bbox"]), "role": "body", "bbox": list(b["bbox"]),
                         "style": _style(b, dom), "src_chars": len(re.sub(r"\s", "", str(b.get("text", "")))),
                         # 1.6.8.6: chu goc/dich luon co cho so pha ghi
                         # (persist_write_ledger), ke ca khi khong xuat Word.
                         "src_text": str(b.get("text", "")),
                         "trans_text": str(b.get("text", "")),
                         "status": "preserved_page", "reason": ctx["preserved"], "flags": [], "symbols": {}})
    else:
        blocks = ctx.get("blocks") or []
        cells = [c for c in (ctx.get("cells") or []) if not c.get("grid_only")]
        ctx["grid_cells"] = list(ctx.get("grid_cells") or []) + [c for c in (ctx.get("cells") or []) if c.get("grid_only")]
        handled = set(ctx.get("handled") or ())
        hf = set(ctx.get("hf") or ())
        tw = {id(it["block"]): it for it in (ctx.get("to_write") or [])}
        pl = {id(e["block"]): e for e in (ctx.get("planned") or [])}
        wr = {id(e["block"]) for e in (ctx.get("written") or [])}
        sizes = sorted(float(b.get("size") or 0) for b in blocks if b.get("size"))
        med = sizes[len(sizes) // 2] if sizes else 0.0

        ws_on = bool(report.get("_ws_on"))

        def one(b, i, kind):
            if kind == "cell":
                # FIX-PC2: o bang lay KHUNG LUOI (rect da snap) lam bbox, khong lay khung chu
                # chat (text_bbox): chi khung luoi moi noi duoc o GOP hang/cot (vd IgA o
                # Bang 3.1 chiem 3 hang) va luoi Word moi dung; text_bbox cua o gop chi la
                # 1 dong chu -> luoi se thieu hang/cot.
                bb = tuple(b.get("rect") or b.get("text_bbox") or b.get("bbox"))
            else:
                bb = tuple(b.get("bbox") or b.get("text_bbox") or b.get("rect"))
            text = str(b.get("text", ""))
            if kind == "cell":
                role = "table_cell"
            elif i in handled and b.get("list_keep"):
                role = "list_number"
            elif i in handled:
                role = "in_table"
            elif (b.get("running_hf") or i in hf) and not b.get("list_seg"):
                # FIX-PC1: muc luc (list_seg) cung mang co running_hf (chi de VIET nhu manh dau trang) - KHONG phai
                # dau/chan trang; truoc day bi gan header_footer -> Word bo mat muc luc
                role = "header_footer"
            elif b.get("list_seg"):
                role = "list_item"
            elif is_num(text):
                role = "number"
            elif is_math(b) if kind == "block" else is_math({"text": text, "font": ""}):
                role = "formula"
            else:
                st = _style(b, dom)
                role = "heading" if (st["bold"] and len(text.split()) <= 12 and med
                                     and float(b.get("size") or 0) >= 1.15 * med) else "body"
            fl = sorted({why for r, why in marks if _ov(r, bb) >= 0.3 * max(1e-6, min(_area(r), _area(bb)))})
            k = id(b)
            e = pl.get(k)
            it = tw.get(k)
            rec = {"id": ref(pno, i, kind), "key": _key(bb), "role": role, "bbox": [round(float(v), 2) for v in bb],
                   "style": _style(b, dom), "src_chars": len(re.sub(r"\s", "", text)), "flags": fl}
            if k in wr:
                rec["status"] = "translated"
                base = float(b.get("size") or 0) or 1.0
                rec["typeset"] = {"size": round(float(e["size"]), 2), "scale": round(float(e["size"]) / base, 3),
                                  "rect": [round(float(v), 2) for v in tuple(e["rect"])[:4]],
                                  "mixed": bool(e.get("mixed")), "atoms": bool(e.get("atoms"))}
                drawn = None
                if out_page is not None:  # so voi chu DA VE that (atoms/runs tach ky hieu ra khoi e["trans"])
                    try:
                        import fitz  # noqa: PLC0415
                        drawn = out_page.get_textbox(fitz.Rect(tuple(e["rect"])[:4]))
                    except Exception:  # noqa: BLE001
                        drawn = None
                sym, lost = (ledger(text, drawn, src_only=True) if drawn is not None
                             else ledger(text, e.get("trans", "")))
                rec["typeset"]["ledger_from"] = "drawn" if drawn is not None else "plan"
            elif e is not None:
                rec["status"] = "restored_original"
                sym, lost = ledger(text, text)
            elif it is not None:
                rec["status"] = "kept_not_fit"
                sym, lost = ledger(text, text)
            else:
                if role in ("number", "formula", "in_table", "list_number"):
                    rec["status"] = {"number": "skipped_number", "formula": "skipped_formula"}.get(role, role)
                elif any(w in _KEPT_WHY for w in fl):
                    rec["status"] = "kept"
                else:
                    rec["status"] = "same_as_source"
                sym, lost = ledger(text, text)
            rec["symbols"] = sym
            rec["symbols_lost"] = lost
            # 1.6.8.6 tich hop lane A: chu goc/dich cho so pha ghi danh
            # muc trinh sua ke ca khi khong bat ban ghi Word (_ws_on).
            # Doan da dich lay chu da ve that neu doc duoc, khong thi ban
            # dich ke hoach; doan giu goc/so/cong thuc lay chu goc.
            rec["src_text"] = text
            if rec["status"] == "translated":
                _drawn = locals().get("drawn")
                rec["trans_text"] = _drawn if _drawn is not None else str(
                    (e or {}).get("trans", ""))
            else:
                rec["trans_text"] = text
            if kind == "cell":
                rec["grid_rect"] = True  # FIX-PC2: bbox o bang la khung luoi that (rect da snap)
            if ws_on:  # 0b (PREP-7): ban ghi cau truc Word - chu goc + DUNG chu da ve (khong dich lai khi xuat Word)
                rec["src_text"] = text
                if rec["status"] == "translated":
                    rec["trans_text"] = drawn if drawn is not None else str(e.get("trans", ""))
                    rec["trans_from"] = rec["typeset"]["ledger_from"]
                else:
                    rec["trans_text"] = text  # giu goc / so / cong thuc: Word ghi dung chu goc (vang neu co co)
                # PREP-8 0b muc 1: doan noi vat cot (FIX-F10 cap cau / FIX-F9 manh chuyen cot) -> 1 ma noi chung
                if b.get("_xcol_pid") is not None:
                    rec["join"] = {"kind": "xcol_sentence", "id": f"{pno + 1}-x{b['_xcol_pid']}",
                                   "part": b.get("_xcol_role")}
                elif b.get("_xcol_pair") is not None:
                    rec["join"] = {"kind": "xcol_tail", "id": f"{pno + 1}-t{b['_xcol_pair']}", "part": "a"}
                elif b.get("_xcol_head_of") is not None:
                    rec["join"] = {"kind": "xcol_tail", "id": f"{pno + 1}-t{b['_xcol_head_of']}", "part": "b"}
                # PREP-8 0b muc 4: khung vang (toa do trang) cham doan -> Word to vang DUNG tu (doi khung voi tu da ve)
                rec["flag_rects"] = [[round(float(v), 2) for v in r] + [why] for r, why in marks
                                     if _ov(r, bb) >= 0.3 * max(1e-6, min(_area(r), _area(bb)))]
                # PREP-8 0b muc 3: kieu chu DA VE that (dam/nghieng/chi so tren-duoi, mau) doc lai tu trang dich
                if rec["status"] == "translated" and out_page is not None:
                    rec["_wrect"] = [float(v) for v in tuple(e["rect"])[:4]]
                    rec["trans_runs"] = _drawn_runs(out_page, rec["_wrect"])
                    if rec["trans_runs"]:
                        # PREP-8: get_textbox lay ca ky tu CHAM khung -> khung viet cua doan than (keo len tren) gom
                        # ca tieu de ngay tren ("T-cell lysis" lap 2 lan trong Word). Chu = DUNG cac ky tu co TAM
                        # trong khung (cung nguon voi trans_runs) -> moi ky tu da ve thuoc DUNG 1 ho so.
                        rec["trans_text"] = "".join(x["text"] for x in rec["trans_runs"]).strip()
                        rec["trans_from"] = "drawn_center"
            rec["kept_unflagged"] = bool(rec["status"] in ("kept", "kept_not_fit", "restored_original")
                                         and not any(w in _KEPT_WHY for w in fl))
            return rec

        for i, b in enumerate(blocks):
            recs.append(one(b, i, "block"))
        for ci, c in enumerate(cells):
            recs.append(one(c, ci, "cell"))
        if ws_on and out_page is not None:
            try:
                _dedupe_runs(recs, out_page)
            except Exception as _e:  # noqa: BLE001 - ban ghi Word khong bao gio lam hong trang
                report.setdefault("word_struct_errors", []).append([pno + 1, f"dedupe {type(_e).__name__}: {_e}"])
            for r in recs:
                r.pop("_wrect", None)
        gcs = ctx.get("grid_cells") or []
        if gcs and ws_on:
            try:
                recs = _merge_grid_cells(recs, gcs, pno, ref, out_page if ws_on else None)
            except Exception as _e:  # noqa: BLE001 - ban ghi Word khong bao gio lam hong trang
                report.setdefault("word_struct_errors", []).append([pno + 1, f"grid {type(_e).__name__}: {_e}"])
    page_chars = None
    if src_page is not None:
        try:
            page_chars = len(re.sub(r"\s", "", src_page.get_text("text") or ""))
        except Exception:  # noqa: BLE001
            page_chars = None
    if report.get("_ws_on"):
        try:
            _struct_page(report, pno, recs, src_page)
        except Exception as e:  # noqa: BLE001 - ban ghi Word khong bao gio lam hong trang
            report.setdefault("word_struct_errors", []).append([pno + 1, f"{type(e).__name__}: {e}"])
    report.setdefault("para_records", {})[pno + 1] = recs
    report.setdefault("page_src_chars", {})[pno + 1] = {
        "page_text": page_chars,
        "blocks": sum(r["src_chars"] for r in recs if r["role"] != "in_table"),
        "records": len(recs),
        "kept_unflagged": sum(1 for r in recs if r.get("kept_unflagged")),
        "symbols_lost": sum(int(r.get("symbols_lost") or 0) for r in recs),
    }
    return recs


def _join_hyph_wrap(rr):
    """FIX-PC3: chu GOC da ve (khoi giu goc) xuong dong sau gach noi trong o hep ('Echovirus-' / '22') -> _drawn_runs
    chen 1 cach giua 2 dong -> Word 'Echovirus- 22'. Gach noi da ve la chu that (giu); chi bo CACH chen do dong ngat
    (bbox None) khi truoc la chu+'-' va sau la chu/so -> 'Echovirus-22' nhu ban goc."""
    out = []
    for i, x in enumerate(rr):
        if x.get("bbox") is None and x.get("text") == " " and out and i + 1 < len(rr):
            pv, nx = str(out[-1].get("text") or ""), str(rr[i + 1].get("text") or "")
            if len(pv) >= 2 and pv.endswith("-") and pv[-2].isalnum() and nx[:1].isalnum():
                continue
        out.append(x)
    return out


def _merge_grid_cells(recs, gcs, pno, ref, out_page=None):
    """FIX-PC3: bang co o GOP (grid_only) - PDF dich/ve theo KHOI (nhu fp1b, khong doi); ban ghi Word gom cac ho so
    khoi co TAM trong khung o luoi thanh 1 ho so table_cell (bbox = khung luoi, grid_rect) theo thu tu doc trong o.
    Chu/vang/so ky hieu lay nguyen cua cac khoi (khong dich lai, khong doi chu). Khoi giu glyph goc (ban dich = goc,
    vd '(α2, L2)₂, J') lay kieu chu DA VE tren trang (chi so tren/duoi) neu chu khop."""
    used = set()
    out_cells = []
    # Khoi trai qua >= 2 o luoi (PDF goc gop 2 dong cua 2 hang vao 1 khoi, vd G1 p2 '(μ2, L2)5, J' + 'ε2, L2'):
    # moi o lay DUNG chu da ve trong (khung khoi ∩ khung o) - khong dua ca khoi vao 1 o, khong de o kia trong.
    split = {}
    if out_page is not None:
        for ri, r in enumerate(recs):
            if r.get("role") in ("header_footer", "table_cell", "in_table") or "src_text" not in r:
                continue
            b = r["bbox"]
            ar = _area(b)
            hits = [ci for ci, c in enumerate(gcs) if ar > 0 and _ov(b, c["rect"]) >= 0.2 * ar]
            if len(hits) >= 2:
                split[ri] = hits
    for ci, c in enumerate(gcs):
        R = [float(v) for v in c["rect"]]
        mem = []
        for ri, r in enumerate(recs):
            if ri in used or r.get("role") in ("header_footer", "table_cell", "in_table"):
                continue
            b = r["bbox"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            if R[0] - 1 <= cx <= R[2] + 1 and R[1] - 1 <= cy <= R[3] + 1:
                mem.append(ri)
        mem = [ri for ri in mem if ri not in split]
        parts = []
        for ri, hits in split.items():
            if ci not in hits:
                continue
            r = recs[ri]
            b = r["bbox"]
            clip = [max(b[0], R[0]), max(b[1], R[1]), min(b[2], R[2]), min(b[3], R[3])]
            dr = _drawn_runs(out_page, clip) or []
            while dr and not dr[-1]["text"].strip():
                dr.pop()
            if not "".join(x["text"] for x in dr).strip():
                continue
            pr = dict(r, bbox=[round(v, 2) for v in clip], trans_runs=dr,
                      trans_text="".join(x["text"] for x in dr).strip(), split_of=r["id"])
            if r.get("status") != "translated":
                pr["src_text"] = pr["trans_text"]  # giu goc: chu da ve = chu goc phan nay
            pr["src_chars"] = len(re.sub(r"\s", "", pr["trans_text"])) if r.get("status") != "translated" else \
                int(round(int(r.get("src_chars") or 0) * _ov(b, clip) / max(_area(b), 1e-6)))
            parts.append(pr)
        if not mem and not parts:
            continue
        used.update(mem)
        ms = sorted([recs[ri] for ri in mem] + parts, key=lambda r: (round(r["bbox"][1] / 3), r["bbox"][0]))
        first = ms[0]
        rec = dict(first)
        rec["id"] = ref(pno, ci, "cell")
        rec["role"] = "table_cell"
        rec["bbox"] = [round(v, 2) for v in R]
        rec["key"] = _key(R)
        rec["grid_rect"] = True
        rec["grid_pos"] = list(c.get("grid_pos") or ())
        rec["members"] = [r.get("split_of") or r["id"] for r in ms]
        rec.pop("split_of", None)
        rec["src_chars"] = sum(int(r.get("src_chars") or 0) for r in ms)
        rec["flags"] = sorted({f for r in ms for f in (r.get("flags") or [])})
        st = [r.get("status") for r in ms]
        rec["status"] = "translated" if "translated" in st else st[0]
        sym = {}
        for r in ms:
            for k, (a, b2) in (r.get("symbols") or {}).items():
                v = sym.setdefault(k, [0, 0])
                v[0] += a
                v[1] += b2
        rec["symbols"] = sym
        rec["symbols_lost"] = sum(int(r.get("symbols_lost") or 0) for r in ms)
        rec["kept_unflagged"] = any(r.get("kept_unflagged") for r in ms)
        if "src_text" in first:
            rec["src_text"] = " ".join(str(r.get("src_text") or "") for r in ms).strip()
            runs, texts = [], []
            prev_b = None
            for r in ms:
                # khoi xep CHONG trong o (dong/muc rieng o goc, vd G4 p3 'Negative for bacterial culture' /
                # 'Pneumocystis: ...') -> xuong dong trong o Word (giu ngat dong); cung dong -> cach
                if prev_b is not None and runs:
                    while runs and runs[-1]["text"] == " " and runs[-1]["bbox"] is None:
                        runs.pop()
                    sep = "\n" if r["bbox"][1] >= prev_b[3] - 1.5 else " "
                    runs.append({"text": sep, "bold": False, "italic": False, "script": None, "color": 0, "bbox": None})
                prev_b = r["bbox"]
                rr = r.get("trans_runs")
                if not rr and r.get("status") != "translated" and out_page is not None:
                    # glyph goc con nguyen tren trang -> doc kieu da ve (chi so) neu chu khop
                    dr = _drawn_runs(out_page, r["bbox"])
                    if dr and re.sub(r"\s", "", "".join(x["text"] for x in dr)) == re.sub(r"\s", "", str(r.get("trans_text") or "")):
                        rr = dr
                if rr:
                    if r.get("status") != "translated":  # chu GOC da ve (ca phan tach o) - khong dong vao ban dich
                        rr = _join_hyph_wrap(rr)
                    runs.extend(rr)
                else:
                    runs.append({"text": str(r.get("trans_text") or ""), "bold": bool((r.get("style") or {}).get("bold")),
                                 "italic": bool((r.get("style") or {}).get("italic")), "script": None, "color": 0,
                                 "bbox": None})
                texts.append(str(r.get("trans_text") or ""))
            while runs and not runs[-1]["text"].strip():
                runs.pop()
            rec["trans_runs"] = runs
            rec["trans_text"] = "".join(x["text"] for x in runs).strip()
            rec["flag_rects"] = [fr for r in ms for fr in (r.get("flag_rects") or [])]
        out_cells.append(rec)
    used.update(split)
    return [r for ri, r in enumerate(recs) if ri not in used] + out_cells


def _struct_page(report, pno, recs, src_page):
    """0b (PREP-7): thu tu doc (app/reading_order KS-4) + vung hinh + duong ke + khung trang -> report["word_struct"].
    O bang (table_cell) va khoi nam trong bang (in_table) KHONG vao mach chu: luoi bang la buoc sau (KS-7 OTSL);
    bang duoc ghi la 1 vat the theo khung hop cac o."""
    from . import reading_order as RO

    pw = float(src_page.rect.width) if src_page is not None else 595.0
    ph = float(src_page.rect.height) if src_page is not None else 842.0
    hs = RO.page_rules(src_page) if src_page is not None else []
    flow = [r for r in recs if r["role"] not in ("table_cell", "in_table")]
    cells = [r for r in recs if r["role"] in ("table_cell", "in_table")]
    objs = []
    if cells:
        x0 = min(r["bbox"][0] for r in cells)
        y0 = min(r["bbox"][1] for r in cells)
        x1 = max(r["bbox"][2] for r in cells)
        y1 = max(r["bbox"][3] for r in cells)
        objs.append({"kind": "table", "bbox": [x0, y0, x1, y1], "cells": [r["id"] for r in cells]})
    if src_page is not None:
        for im in src_page.get_image_info(xrefs=True):
            b = [round(float(v), 2) for v in im["bbox"]]
            if (b[2] - b[0]) * (b[3] - b[1]) >= 0.85 * pw * ph or min(b[2] - b[0], b[3] - b[1]) < 10:
                continue
            objs.append({"kind": "image", "bbox": b, "xref": int(im.get("xref") or 0)})
    boxes = [tuple(r["bbox"]) for r in flow] + [tuple(o["bbox"]) for o in objs]
    order = RO.page_order(boxes, pw, ph, hs)
    for rank, k in enumerate(order):
        if k < len(flow):
            flow[k]["order"] = rank
        else:
            objs[k - len(flow)]["order"] = rank
    # PREP-9 (bo dung Word): dai quang cao dau/chan trang (anh rong, thap, sat mep - vd "myuptodate") danh dau banner
    for o in objs:
        b = o["bbox"]
        if o["kind"] == "image" and (b[2] - b[0]) >= 0.6 * pw and (b[3] - b[1]) <= 40 \
                and (b[1] >= 0.93 * ph or b[3] <= 0.07 * ph):
            o["banner"] = True
    # PREP-9: cum net ve (hinh vector, khung hinh) tu trang GOC - KHONG vao thu tu doc (giu so do thu tu KS-4);
    # bo dung Word gop voi anh thanh vung hinh. Bo cum trung bang (vien bang) va cum nho (< 2000 pt2 / canh < 30 pt).
    graphics = []
    if src_page is not None:
        try:
            tabs = [o["bbox"] for o in objs if o["kind"] == "table"]
            for r in src_page.cluster_drawings():
                b = [round(float(v), 2) for v in (r.x0, r.y0, r.x1, r.y1)]
                if (b[2] - b[0]) * (b[3] - b[1]) < 2000 or min(b[2] - b[0], b[3] - b[1]) < 30:
                    continue
                if any(_ov(b, t) >= 0.5 * _area(b) for t in tabs):
                    continue
                graphics.append(b)
        except Exception:  # noqa: BLE001 - PyMuPDF cu khong co cluster_drawings -> khong co cum
            graphics = []
    # PREP-10: hinh ve NAM TRONG hop chu (G1 p6 Milestone 2.1: Figure M2.1 ve vector ben trong khung hop) - cum
    # net ve con lai khi bo nen/vien cua cum lon (net phu >= 30% cum hoac ke ngang dai >= 80%). Bo dung Word dung
    # cac cum nay lam hinh ben trong hop (truoc day ca hop la 1 cum -> hinh mat trong Word).
    inner = {}
    if src_page is not None and graphics:
        try:
            dr = src_page.get_drawings()
            for gi, b in enumerate(graphics):
                B = (b[0], b[1], b[2], b[3])
                ba = _area(B)
                keep = []
                for d in dr:
                    r = d.get("rect")
                    rb = (r.x0, r.y0, r.x1, r.y1)
                    if _ov(rb, B) <= 0 and not (r.width == 0 or r.height == 0):
                        continue
                    if not (B[0] - 1 <= r.x0 and r.x1 <= B[2] + 1 and B[1] - 1 <= r.y0 and r.y1 <= B[3] + 1):
                        continue
                    if _area(rb) >= 0.3 * ba or (r.width >= 0.8 * (B[2] - B[0]) and r.height < 4) \
                            or (r.height >= 0.8 * (B[3] - B[1]) and r.width < 4):
                        continue
                    keep.append(d)
                if not keep or len(keep) == len([d for d in dr if _ov((d["rect"].x0, d["rect"].y0, d["rect"].x1,
                                                                        d["rect"].y1), B) > 0]):
                    continue  # khong co nen/vien nao bi bo -> cum nay chinh la hinh, khong can tach
                out = []
                for r in src_page.cluster_drawings(drawings=keep, x_tolerance=6, y_tolerance=6):
                    rb = [round(float(v), 2) for v in (r.x0, r.y0, r.x1, r.y1)]
                    if (rb[2] - rb[0]) * (rb[3] - rb[1]) < 2000 or min(rb[2] - rb[0], rb[3] - rb[1]) < 30:
                        continue
                    out.append(rb)
                if out:
                    inner[str(gi)] = out
        except Exception:  # noqa: BLE001
            inner = {}
    report.setdefault("word_struct", {})[pno + 1] = {
        "size": [round(pw, 2), round(ph, 2)], "rules": [[round(v, 2) for v in h] for h in hs],
        "objects": objs, "graphics": graphics, "graphics_inner": inner, "order_src": "reading_order.page_order (KS-4)"}


def save_struct(report, out_path, opts=None):
    """0b: ghi <ten>.sdstruct.json CHI khi duoc yeu cau (opts["word_struct_dir"] / SACHDICH_WORD_STRUCT_DIR).
    Moi trang: khung trang, duong ke, vat the (hinh/bang), ho so doan (chu goc, chu DA VE, vai tro, kieu, co vang,
    thu tu doc). Tra duong dan hoac None. Mac dinh KHONG ghi gi."""
    d = (opts or {}).get("word_struct_dir") or os.environ.get("SACHDICH_WORD_STRUCT_DIR")
    if not d or not report.get("word_struct"):
        return None
    os.makedirs(d, exist_ok=True)
    pages = {}
    for pn, meta in report["word_struct"].items():
        recs = (report.get("para_records") or {}).get(pn) or []
        pages[str(pn)] = dict(meta, records=recs)
    p = os.path.join(d, os.path.splitext(os.path.basename(out_path or "out"))[0] + ".sdstruct.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "source": "SachDich Pro 1.6.8 translate_pdf_layout", "pages": pages,
                   "src_pdf": report.get("_src_pdf")}, f,
                  ensure_ascii=False, indent=0)
    os.replace(tmp, p)
    return p


def save(report, out_path, opts=None):
    """Ghi ho so ra JSON CHI khi duoc yeu cau (opts / bien moi truong). Tra ve duong dan hoac None."""
    d = (opts or {}).get("para_record_dir") or os.environ.get("SACHDICH_PARA_RECORD_DIR")
    if not d or not report.get("para_records"):
        return None
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, os.path.splitext(os.path.basename(out_path or "out"))[0] + ".records.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"pages": report["para_records"], "page_src_chars": report.get("page_src_chars", {})},
                  f, ensure_ascii=False, indent=0)
    return p


# ------------------------------------------------------------------ PREP-11: trang SCAN -> ban ghi Word
_SCAN_ROLE = {"title": "heading", "prose": "body", "label": "body", "cell": "table_cell", "row": "table_cell",
              "line": "body"}
_HF_MARGIN_BAND = (0.15, 0.85)  # FIX-PC1: dau trang chi o 15 % tren, chan trang chi o 15 % duoi
_HF_FRAC = 0.06  # dong le sat mep tren/duoi (<= 6% chieu cao trang), ngan -> dau/chan trang


def _caps_line(src):
    """FIX-PC2: dong chu HOA (vd chan trang chay 'HƯỚNG DẪN CHẮN ĐOÁN VÀ ĐIỀU TRỊ...' - ten sach):
    >= 10 chu cai, >= 80% chu cai viet hoa. Chan trang chay la ten sach/tap chi nen dai hon dong le
    thuong (8 tu) - cho toi 16 tu khi la chu HOA."""
    letters = [c for c in (src or "") if c.isalpha()]
    return len(letters) >= 10 and sum(1 for c in letters if c.isupper()) >= 0.8 * len(letters)


SCAN_FULLPAGE_FIG_FILL = 0.25  # 1.6.8.3 M1: vung >= 97 % trang co >= 25 % diem muc = anh tran le


def _scan_figures(img, units_pt, page_w, page_h, tables_pt):
    """Vung HINH tren anh scan: muc (xam < 140) con lai sau khi xoa khung cac don vi chu (+ dem) -> noi net
    (gian 9 px) -> thanh phan lien thong. Giu vung >= 1.5% trang, canh >= 40 pt, khong trung bang (>= 50%).
    Tra [[x0,y0,x1,y1]] (pt). Loi / thieu cv2 -> [] (Word van co chu, khong co hinh: bao trong struct)."""
    import numpy as np  # noqa: PLC0415
    import cv2  # noqa: PLC0415

    g = np.asarray(img.convert("L"))
    H, W = g.shape
    sx, sy = W / float(page_w), H / float(page_h)
    ink = (g < 140).astype(np.uint8)
    # 1.6.8.3 M1 (AUDIT 1: Word Roitt mat anh bia + bang tieu de): anh MAU / NHAT (bang mau xanh nhat, anh bia) co xam
    # > 140 -> truoc day khong la "muc" -> mat. Them: diem anh KHAC MAU GIAY (mau trung vi vien 2 % trang) > 60 (tong 3
    # kenh) cung la vung hinh. Chi la phep diem anh.
    try:
        a = np.asarray(img.convert("RGB")).astype(np.int16)
        bw = max(2, int(0.02 * min(H, W)))
        border = np.concatenate([a[:bw].reshape(-1, 3), a[-bw:].reshape(-1, 3), a[:, :bw].reshape(-1, 3),
                                 a[:, -bw:].reshape(-1, 3)])
        paper = np.median(border, axis=0)
        if paper.sum() >= 3 * 170:  # vien la giay sang (anh tran le: vien = anh -> chi dung muc xam nhu cu)
            ink |= (np.abs(a - paper).sum(axis=2) > 60).astype(np.uint8)
    except Exception:  # noqa: BLE001
        pass
    pad = max(2, int(round(1.5 * sx)))
    for r in units_pt:
        x0, y0, x1, y1 = int(r[0] * sx) - pad, int(r[1] * sy) - pad, int(r[2] * sx) + pad, int(r[3] * sy) + pad
        ink[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
    ink0 = ink.copy()
    k = max(3, int(round(3 * sx)) | 1)
    ink = cv2.dilate(ink, np.ones((k, k), np.uint8))
    n, _lab, st, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        b = [round(x / sx, 2), round(y / sy, 2), round((x + w) / sx, 2), round((y + h) / sy, 2)]
        if (b[2] - b[0]) * (b[3] - b[1]) < 0.015 * page_w * page_h or min(b[2] - b[0], b[3] - b[1]) < 40:
            continue
        if (b[2] - b[0]) >= 0.97 * page_w and (b[3] - b[1]) >= 0.97 * page_h:
            # 1.6.8.3 M1: vien / bong mep scan = khung MONG (it diem muc trong vung); anh bia tran le = DAY muc -> giu
            fill = float(ink0[y:y + h, x:x + w].mean()) if w and h else 0.0
            if fill < SCAN_FULLPAGE_FIG_FILL:
                continue  # vien / bong mep trang scan
        if any(_ov(b, t) >= 0.5 * _area(b) for t in tables_pt):
            continue
        out.append(b)
    # vung long nhau -> giu vung ngoai
    out.sort(key=lambda b: -_area(b))
    keep = []
    for b in out:
        if not any(_ov(b, k2) >= 0.9 * _area(b) for k2 in keep):
            keep.append(b)
    return keep


def _scan_hf_outermost(k, bb, units, ph, body_h):
    """FIX-PC1: dong sat mep chi la dau/chan trang khi la dong NGOAI CUNG (giua no va mep trang chi co dong sat mep
    khac) va tach khoi noi dung ben trong >= 1 dong than (hang cuoi bang / nhan hinh sat mep -> khong phai)."""
    top = (bb[1] + bb[3]) / 2 < ph / 2
    gaps = []
    for k2, _u, b2, _s in units:
        if k2 == k:
            continue
        in_band = b2[3] <= _HF_FRAC * ph or b2[1] >= (1 - _HF_FRAC) * ph
        if top:
            if b2[3] <= bb[1] + 1:
                if not in_band:
                    return False
            elif b2[1] >= bb[3] - 1 and not in_band:
                gaps.append(b2[1] - bb[3])
        else:
            if b2[1] >= bb[3] - 1:
                if not in_band:
                    return False
            elif b2[3] <= bb[1] + 1 and not in_band:
                gaps.append(bb[1] - b2[3])
    return not gaps or not body_h or min(gaps) >= 0.8 * body_h


def build_scan_page(report, pno, out_page, plan, img):
    """PREP-11 (0b trang scan): ban ghi Word tu DON VI OCR da dich (cung don vi dich: nhom tieu de / doan / o bang /
    dong le - _overlay_ocr_blocks ghi vao _dnh_plan) + chu DA VE that tren trang dich (chi chu hien, tam trong khung)
    + vet vang. CHI GHI, chi khi bat ban ghi Word (report["_ws_on"]); loi -> report["word_struct_errors"].
    Quy tac:
    - Chu Word = DUNG chu da ve (khong dich lai). Don vi khong co chu ve (giu anh goc / so / tin cay thap) -> chu
      OCR goc; neu khong co co vang nao cham don vi va khong phai so -> them khung vang 'kept' (cho giu goc PHAI vang).
    - O bang (cell/row) -> 1 vat the bang (khung hop); bo dung Word tu quyet luoi hay anh bang + ghi chu vang.
    - Hinh: vung muc khong phai chu tren anh scan (_scan_figures) -> vat the 'image' (cat tu PDF DA DICH: nhan
      trong hinh da dich nam trong anh, khong ghi lai thanh chu)."""
    if not report.get("_ws_on") or not plan:
        return None
    import fitz  # noqa: PLC0415

    from . import reading_order as RO  # noqa: PLC0415

    pw, ph = float(out_page.rect.width), float(out_page.rect.height)
    marks = [(tuple(m[0])[:4] if not hasattr(m[0], "x0") else (m[0].x0, m[0].y0, m[0].x1, m[0].y1), m[1])
             for m in ((report.get("_flag_marks") or {}).get(pno) or [])]
    vis_c, hid_c = [], []
    for bl in out_page.get_text("rawdict").get("blocks", []):
        for ln in bl.get("lines", []):
            for sp in ln.get("spans", []):
                for c in sp.get("chars", []):
                    if c["c"].strip():
                        (hid_c if sp.get("alpha", 255) == 0 else vis_c).append(
                            ((c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2))

    def _has(pts, r):
        return any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in pts)

    def _kept_mark(r):
        return any(why in ("kept", "overlap", "ocr_failed") and _ov(m, r) >= 0.3 * max(1e-6, _area(r))
                   for m, why in marks)

    units = []
    for k, u in enumerate(plan):
        bb = tuple(float(v) for v in (u.get("block") or {}).get("bbox") or ())
        srcs = [(t or "").strip() for t in (u.get("src") or [])]
        lines = u.get("lines") or []
        src = " ".join(t for t in srcs if t)
        if len(bb) != 4 or not src.strip():
            continue
        # PDF giu goc MOT PHAN don vi (dich loi -> app chia nho, dong do giu anh goc + lop an + vang): dong OCR khong
        # co chu HIEN nao, co chu an hoac co vang giu-goc -> ban ghi rieng 'kept' (chu OCR goc), phan con lai 1 ban ghi
        if len(lines) == len(srcs) > 1:
            keptl = [i for i, r in enumerate(lines) if srcs[i] and not _has(vis_c, r) and (
                _has(hid_c, r) or _kept_mark(r))]
            if keptl and len(keptl) < len(lines):
                rest = [i for i in range(len(lines)) if i not in keptl]
                for gi, grp in enumerate(_consecutive(keptl) + [rest]):
                    gb = (min(lines[i][0] for i in grp), min(lines[i][1] for i in grp),
                          max(lines[i][2] for i in grp), max(lines[i][3] for i in grp))
                    _lid = u.get("line_ids") or []
                    units.append((f"{k}.{gi}", dict(u, kind=u.get("kind"), _force_kept=gi < len(_consecutive(keptl)),
                                                   line_ids=[_lid[i] for i in grp if i < len(_lid)]),
                                  gb, " ".join(srcs[i] for i in grp if srcs[i])))
                continue
        units.append((k, u, bb, src))
    # chu DA VE co the tran khung OCR (khung xoa +-2 pt, chu dich dai hon, xep nhieu dong) -> moi DONG chu HIEN
    # (rawdict line = 1 lan ve) thuoc ve DON VI chua nhieu tam ky tu cua no nhat; khong don vi nao chua -> don vi gan
    # ky tu dau dong nhat (<= 8 pt); xa hon -> khong cua ai (dem stray_chars, Word khong co chu do -> check_docx bao)
    owned = {k: set() for k, _u, _b, _s in units}
    grow = {k: list(bb) for k, _u, bb, _s in units}
    stray = 0

    cand = [x for x in units if not x[1].get("_force_kept")]  # don vi giu goc khong nhan chu da ve

    def _dist(bb, cx, cy):
        return max(bb[0] - cx, 0, cx - bb[2]) + max(bb[1] - cy, 0, cy - bb[3])

    def _pieces(ln):
        """1 dong rawdict co the GOP chu cua 2 o/cot canh nhau cung duong co so (o bang scan: dong tran cua o phai
        ngang dong o trai) -> tach thanh cum theo khoang trong ngang > max(6 pt, 1 chieu cao dong)."""
        chs = sorted((c for sp in ln.get("spans", []) if sp.get("alpha", 255) != 0 for c in sp.get("chars", [])),
                     key=lambda c: c["bbox"][0])
        lh = max(1.0, float(ln["bbox"][3]) - float(ln["bbox"][1]))
        out, cur, last = [], [], None
        for c in chs:
            if not c["c"].strip():
                cur.append(c)
                continue
            if last is not None and c["bbox"][0] - last > max(6.0, lh):
                out.append(cur)
                cur = []
            cur.append(c)
            last = c["bbox"][2]
        if cur:
            out.append(cur)
        return out

    for bl in out_page.get_text("rawdict").get("blocks", []):
        for ln in bl.get("lines", []):
            for chs in _pieces(ln):
                if not any(c["c"].strip() for c in chs):
                    continue
                votes = Counter()
                for c in chs:
                    cx, cy = (c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2
                    for k, _u, bb, _s in cand:
                        if _dist(bb, cx, cy) == 0:
                            votes[k] += 1
                            break
                best = votes.most_common(1)[0][0] if votes else None
                if best is None:
                    c0 = next(c for c in chs if c["c"].strip())
                    cx, cy = (c0["bbox"][0] + c0["bbox"][2]) / 2, (c0["bbox"][1] + c0["bbox"][3]) / 2
                    lh = max(1.0, float(ln["bbox"][3]) - float(ln["bbox"][1]))
                    px0 = min(c["bbox"][0] for c in chs if c["c"].strip())
                    px1 = max(c["bbox"][2] for c in chs if c["c"].strip())
                    # dong dich du ra DUOI/TREN khung OCR (ban dich dai hon) thuoc don vi CUNG COT (phu ngang >= 50%
                    # cum), cach <= 1.6 dong; khong don vi cung cot -> don vi gan nhat <= 8 pt (vd duoi muc ke ngang)
                    col = [(max(grow[k][1] - cy, 0, cy - grow[k][3]), k) for k, _u, bb, _s in cand  # tinh tu khung DA NOI
                           # (dong tran thu 2, 3 noi tiep dong tran truoc)
                           if min(px1, bb[2]) - max(px0, bb[0]) >= 0.5 * max(1e-6, px1 - px0)]
                    dd = [(_dist(bb, cx, cy), k) for k, _u, bb, _s in cand]
                    if col and min(col)[0] <= max(8.0, 1.6 * lh):
                        best = min(col)[1]
                    elif dd and min(dd)[0] <= 8.0:
                        best = min(dd)[1]
                if best is None:
                    stray += sum(1 for c in chs if c["c"].strip())
                    continue
                g = grow[best]
                for c in chs:
                    owned[best].add(_ckey(c))
                    g[0], g[1] = min(g[0], c["bbox"][0]), min(g[1], c["bbox"][1])
                    g[2], g[3] = max(g[2], c["bbox"][2]), max(g[3], c["bbox"][3])
    # NEXT-5c (test_ws_scan S9b: gom doan dung hon -> dong than le cuoi doan nhap vao doan -> khong con dong than 1
    # dong nao, body_h roi vao TIEU DE -> tieu de mat vai heading, bi day xuong dau trang): chieu cao dong than =
    # trung vi chieu cao TUNG DONG OCR goc (plan "lines"; khong co -> don vi 1 dong nhu cu).
    hs = []
    for _k, u, bb, _s in units:
        if (u.get("kind") or "line") not in ("line", "prose"):
            continue
        _ls = [l for l in (u.get("lines") or []) if len(l) >= 4 and l[3] > l[1]]
        if _ls:
            hs.extend(float(l[3]) - float(l[1]) for l in _ls)
        elif len(u.get("src") or []) == 1:
            hs.append(bb[3] - bb[1])
    hs.sort()
    body_h = hs[len(hs) // 2] if hs else 0.0
    recs = []
    for k, u, bb, src in units:
        kind = u.get("kind") or "line"
        role = _SCAN_ROLE.get(kind, "body")
        nwords = len(src.split())
        if kind == "line" and (nwords <= 8 or (nwords <= 16 and _caps_line(src))) \
                and (bb[3] <= _HF_FRAC * ph or bb[1] >= (1 - _HF_FRAC) * ph) \
                and _scan_hf_outermost(k, bb, units, ph, body_h):
            role = "header_footer"
        elif kind == "line" and body_h and nwords <= 14 and (bb[3] - bb[1]) >= 1.3 * body_h \
                and re.search(r"[^\W\d_]{3,}", src):
            role = "heading"  # dong le cao >= 1.3 lan dong than (chu to) -> tieu de
        if role == "body" and re.fullmatch(r"[\d\s.,:;/()%+\-–]+", src):
            role = "number"
        runs = (_drawn_runs(out_page, grow[k], owned=owned[k], visible_only=True) or []) if owned[k] else []
        drawn = "".join(x["text"] for x in runs).strip()
        fl = [[round(float(v), 2) for v in r] + [why] for r, why in marks
              if _ov(r, bb) >= 0.3 * max(1e-6, min(_area(r), _area(bb)))]
        rec = {"id": f"p{pno + 1:04d}-s{k:03d}" if isinstance(k, int) else f"p{pno + 1:04d}-s{k}", "key": _key(bb), "role": role,
               "bbox": [round(v, 2) for v in bb], "style": {"font": "", "size": 0.0, "bold": False, "italic": False,
                                                           "color": None},
               "src_chars": len(re.sub(r"\s", "", src)), "src_text": src, "scan_kind": kind,
               # V168-NEXT-5c G-1: loai vung (phan loai TRUOC khi gom doan) + chi so dong OCR goc cua don vi
               "region_type": u.get("region_type") or "BODY_TEXT", "line_ids": list(u.get("line_ids") or []),
               "flags": sorted({f[4] for f in fl}), "flag_rects": fl}
        if u.get("_force_kept"):
            drawn, runs = "", []
        if drawn and _nows_eq(drawn, src):
            rec["status"] = "same_as_source"
            rec["trans_text"], rec["trans_runs"], rec["trans_from"] = drawn, runs, "drawn_center"
        elif drawn:
            rec["status"] = "translated"
            rec["trans_text"], rec["trans_runs"], rec["trans_from"] = drawn, runs, "drawn_center"
        else:
            rec["status"] = "kept"
            rec["trans_text"] = src  # anh goc giu nguyen dung cho do -> Word ghi chu OCR goc
        if rec["status"] != "kept" and owned[k]:
            # PREP-12: khung chu DA VE that (dong dich dai hon khung OCR, tran sang phai/duoi) - Word cat anh bang/hinh
            # phai bao tron chu da ve (do that: G2 p1 'F' cua 'FOWLERI', G2 p5 'di' nam ngoai khung bang -> mat khoi anh)
            rec["_drawn_bbox"] = [round(float(v), 2) for v in grow[k]]
        sym, lost = ledger(src, rec["trans_text"], src_only=True)
        rec["symbols"], rec["symbols_lost"] = sym, lost
        # Word chi CHEP co vang cua PDF (khong tu them co): giu goc ma khong co vang tren PDF va co chu that (>= 3 chu
        # cai lien nhau, khong phai ma C3/IgG...) -> dem kept_unflagged de bao cao (cung la loi cua chinh trang PDF)
        rec["kept_unflagged"] = bool(rec["status"] == "kept" and not fl and role != "number"
                                     and re.search(r"[^\W\d_]{3,}", src) and not re.fullmatch(r"\S{1,4}", src.strip()))
        recs.append(rec)
    # dong le ngan (<= 8 tu) THAP NHAT / CAO NHAT trang, cach phan con lai >= 2 dong than -> dau/chan trang (so
    # trang '234' cach le duoi sach scan > 6% khong lot vao giua doan cuoi khi xep thu tu)
    if recs and body_h:
        for edge in ("bottom", "top"):
            ordered = sorted(recs, key=lambda r: (r["bbox"][3] if edge == "bottom" else -r["bbox"][1]))
            r0 = ordered[-1]
            others = [r for r in recs if r is not r0]
            _nw = len(r0["src_text"].split())
            if not others or r0.get("scan_kind") != "line" or _nw > 16 \
                    or (_nw > 8 and not _caps_line(r0["src_text"])) \
                    or r0["role"] not in ("body", "number"):
                continue
            gap = (r0["bbox"][1] - max(r["bbox"][3] for r in others)) if edge == "bottom" else (
                min(r["bbox"][1] for r in others) - r0["bbox"][3])
            # FIX-PC1: chi dong NAM O LE trang (duoi >= 85 % / tren <= 15 % chieu cao - so trang that G2/G5: 0.905..0.95)
            # -> dong le thap nhat GIUA trang (vd '12.000' o 45 %) KHONG bi dua xuong chan trang Word
            in_margin = (r0["bbox"][1] >= _HF_MARGIN_BAND[1] * ph) if edge == "bottom" else (
                r0["bbox"][3] <= _HF_MARGIN_BAND[0] * ph)
            if gap >= 2 * body_h and in_margin:
                r0["role"] = "header_footer"
    # FIX-PC1 (user 2026-12-04 11:21): so trang thuan o mep - OCR bo khoi chu dich (anh goc giu nguyen tren PDF) ->
    # van la ban ghi dau/chan trang (giu goc, chu OCR) de Word dat vao chan/dau trang that: khong xuat nao mat so trang
    for _j, (_t, _bb) in enumerate((report.get("_ws_pagenums") or {}).pop(pno, None) or ()):
        _bb = [round(float(v), 2) for v in _bb]
        recs.append({"id": f"p{pno + 1:04d}-n{_j:02d}", "key": _key(_bb), "role": "header_footer", "bbox": _bb,
                     "style": {"font": "", "size": 0.0, "bold": False, "italic": False, "color": None},
                     "src_chars": len(re.sub(r"\s", "", _t)), "src_text": _t, "scan_kind": "page_number",
                     "flags": [], "flag_rects": [], "status": "kept", "trans_text": _t, "symbols": {},
                     "symbols_lost": 0, "kept_unflagged": False})
    try:
        _dedupe_runs(recs, out_page)
    except Exception as _e:  # noqa: BLE001
        report.setdefault("word_struct_errors", []).append([pno + 1, f"scan dedupe {type(_e).__name__}: {_e}"])
    cells = [r for r in recs if r["role"] == "table_cell"]
    if cells:  # o so / nhan ngan NAM TRONG vung bang (tam trong khung hop cac o) -> cung la o bang (dung hang/cot)
        tb = [min(r["bbox"][0] for r in cells), min(r["bbox"][1] for r in cells),
              max(r["bbox"][2] for r in cells), max(r["bbox"][3] for r in cells)]
        grew = True
        while grew:  # hang cuoi bang chi co so/'?' (khong la don vi bang cua OCR) ngay duoi/tren khung -> van la bang
            grew = False
            for r in recs:
                b = r["bbox"]
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                if r["role"] not in ("body", "number", "heading") or r.get("scan_kind") not in ("line", "label"):
                    continue
                if tb[0] <= cx <= tb[2] and tb[1] <= cy <= tb[3]:
                    r["role"] = "table_cell"
                elif len(r["src_text"].split()) <= 4 and _ov(b, tb) >= 0.3 * max(1e-6, _area(b)):
                    # PREP-12: nhan ngan THO RA mep bang (>= 30% dien tich trong khung, tam ngoai khung; do that G5 p3
                    # 'Tiem lan 4' truc hoanh bieu do) -> la o bang; truoc day nua nhan nam trong anh bang, ca nhan lai
                    # la chu Word -> Word lap chu (C0 -4)
                    r["role"] = "table_cell"
                    tb = [min(tb[0], b[0]), min(tb[1], b[1]), max(tb[2], b[2]), max(tb[3], b[3])]
                    grew = True
                elif tb[0] <= cx <= tb[2] and len(r["src_text"].split()) <= 3 and body_h and (
                        0 <= b[1] - tb[3] <= 1.5 * body_h or 0 <= tb[1] - b[3] <= 1.5 * body_h):
                    r["role"] = "table_cell"
                    tb = [min(tb[0], b[0]), min(tb[1], b[1]), max(tb[2], b[2]), max(tb[3], b[3])]
                    grew = True
        # FIX-PC3 (G2 p3 PC 04/12: 'Streptococcus suis' / 'Vi khuan ky khi' = COT NHAN hang ben trai bang, OCR khong
        # gan vao bang -> Word dat 2 dong chu roi TREN anh bang, anh bang thieu cot 1). Cot nhan: >= 2 dong ngan
        # (<= 6 tu) cung 1 phia, nam tron trong dai doc cua bang, sat mep bang (khe <= 30% be rong trang), va DINH moi
        # dong thang hang dinh 1 o bang (<= 0.8 dong chu) -> la o bang (hang/cot), bang mo rong ra cot do.
        _tol = 0.8 * body_h if body_h else 6.0
        _tops = [r["bbox"][1] for r in recs if r["role"] == "table_cell"]
        for _side in ("L", "R"):
            cand = []
            for r in recs:
                b = r["bbox"]
                if r["role"] not in ("body", "number", "heading") or r.get("scan_kind") not in ("line", "label"):
                    continue
                if len(str(r.get("src_text") or "").split()) > 6 or b[1] < tb[1] - 2 or b[3] > tb[3] + 2:
                    continue
                gap = (tb[0] - b[2]) if _side == "L" else (b[0] - tb[2])
                if not (-2 <= gap <= 0.3 * pw):
                    continue
                if not any(abs(b[1] - t) <= _tol for t in _tops):
                    continue
                cand.append(r)
            if len(cand) >= 2:
                for r in cand:
                    r["role"] = "table_cell"
                    b = r["bbox"]
                    tb = [min(tb[0], b[0]), min(tb[1], b[1]), max(tb[2], b[2]), max(tb[3], b[3])]
        cells = [r for r in recs if r["role"] == "table_cell"]
    flow = [r for r in recs if r["role"] != "table_cell"]
    objs = []
    if cells:
        _cb = [_union(r["bbox"], r.get("_drawn_bbox")) for r in cells]  # PREP-12: ca chu da ve tran khung o
        objs.append({"kind": "table", "bbox": [min(b[0] for b in _cb), min(b[1] for b in _cb),
                                               max(b[2] for b in _cb), max(b[3] for b in _cb)],
                     "cells": [r["id"] for r in cells],
                     # o giu anh goc KHONG vang (chu OCR chua kiem) -> bang Word dang ANH, khong ghi so OCR vao o
                     "image_only": any(r["status"] == "kept" and not r["flag_rects"] for r in cells)})
    figs, fig_err = [], None
    if img is not None:
        try:
            figs = _scan_figures(img, [r["bbox"] for r in recs], pw, ph, [o["bbox"] for o in objs])
        except Exception as e:  # noqa: BLE001
            fig_err = f"{type(e).__name__}: {e}"
    for b in figs:
        objs.append({"kind": "image", "bbox": b, "xref": 0, "scan_figure": True})
    # cho GIU ANH GOC KHONG co vang (so / ma / nhan app coi la khong can dich): tren PDF la DUNG anh goc, chu OCR cua
    # no CHUA AI kiem (OCR co the doc '70.000' thanh '0.000') -> Word dung ANH CAT cho do, khong ghi chu OCR chua kiem
    for r in recs:
        if r["status"] == "kept" and not r["flag_rects"] and r["role"] not in ("table_cell", "header_footer"):
            b = r["bbox"]
            objs.append({"kind": "image", "bbox": [b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1], "xref": 0,
                         "scan_kept_crop": r["id"]})
            r["word_as_image"] = True
    boxes = [tuple(r["bbox"]) for r in flow] + [tuple(o["bbox"]) for o in objs]
    order = RO.page_order(boxes, pw, ph, [])
    for rank, k in enumerate(order):
        if k < len(flow):
            flow[k]["order"] = rank
        else:
            objs[k - len(flow)]["order"] = rank
    meta = {"size": [round(pw, 2), round(ph, 2)], "rules": [], "objects": objs, "graphics": [], "graphics_inner": {},
            "order_src": "reading_order.page_order (KS-4) - scan units", "scan": True, "stray_chars": stray}
    if fig_err:
        meta["scan_figure_error"] = fig_err
    report.setdefault("word_struct", {})[pno + 1] = meta
    report.setdefault("para_records", {})[pno + 1] = recs
    return recs


def _union(a, b):
    if not b:
        return list(a)
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _consecutive(ix):
    out = []
    for i in sorted(ix):
        if out and out[-1][-1] == i - 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _nows_eq(a, b):
    return re.sub(r"\s", "", str(a)) == re.sub(r"\s", "", str(b))

