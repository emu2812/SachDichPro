"""FIX-PC3 (B): kiem tra THU TU ky hieu trong O BANG - su that lay tu PDF GOC (khong tu sdstruct cua app).

Cho moi bang PyMuPDF find_tables() tren trang goc, moi o (r, c): chuoi "atom" = so (gom ca so mu/chi so, vd 10⁹ ->
atom '9' gan nhan sup) + chu Hy Lap, theo thu tu doc (dong theo baseline, trong dong theo x).
So voi: (1) PDF dich: ky tu da ve trong cung khung o; (2) Word: o (r, c) cua bang Word tuong ung (thu tu bang tren trang).
Sai neu chuoi atom khac (mat/them/dao thu tu) hoac so mu/chi so mat nhan sup/sub.
Dung: python cellorder_check.py <src.pdf> <out.pdf> [<out.docx>] [--json out.json]
Thoat 0 = PASS, 1 = FAIL.
"""
import json
import re
import sys
import unicodedata

import fitz

NORM = str.maketrans({"∼": "~", "−": "-", "µ": "μ", "\u2009": " ", "\u202f": " ", "\xa0": " "})
# atom: so (ca so mu/chi so rieng), chu Hy Lap, va ma/ten rieng co so hoac >= 2 chu HOA (IgG, CD3, HIV, PCR) - nhung thu
# ban dich giu nguyen; thu tu tuong doi cua chung trong o phai giong goc.
ATOM = re.compile(r"[A-Za-z]*\d+(?:[.,]\d+)*[A-Za-z]*|[A-Za-z]*[A-Z][a-z]*[A-Z][A-Za-z]*|[\u0391-\u03a9\u03b1-\u03c9]")


def _atoms(chars):
    """chars: [(ch, script)] theo thu tu doc -> [(atom, script)]; so mu/chi so la atom rieng."""
    out, buf, bscr = [], "", None

    def flush():
        nonlocal buf
        if buf:
            for m in ATOM.finditer(buf):
                out.append((m.group(0), bscr))
        buf = ""

    for ch, scr in chars:
        ch = ch.translate(NORM)
        if scr != bscr:
            flush()
            bscr = scr
        buf += ch
    flush()
    return out


def _page_chars(page, rect):
    """Ky tu co tam trong rect, thu tu doc: dong = baseline gan nhau (<= 0.6 co), trong dong theo x; script theo co/baseline."""
    R = fitz.Rect(rect)
    sp_all = []
    for bl in page.get_text("rawdict", clip=R).get("blocks", []):
        for ln in bl.get("lines", []):
            for sp in ln.get("spans", []):
                if sp.get("alpha", 255) == 0:
                    continue
                ch = [c for c in sp.get("chars", [])
                      if R.contains(fitz.Point((c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2))]
                if ch:
                    sp_all.append((float(sp["size"]), float(sp["origin"][1]), ch))
    lines = []
    for size, by, ch in sorted(sp_all, key=lambda t: -t[0]):
        for ln in lines:
            if abs(ln["by"] - by) <= 0.6 * max(ln["size"], size):
                ln["items"].append((size, by, ch))
                break
        else:
            lines.append({"by": by, "size": size, "items": [(size, by, ch)]})
    lines.sort(key=lambda ln: ln["by"])
    res = []
    for ln in lines:
        cs = []
        for size, by, ch in ln["items"]:
            scr = None
            if size <= 0.85 * ln["size"]:
                scr = "sup" if by < ln["by"] - 0.5 else ("sub" if by > ln["by"] + 0.5 else None)
            cs += [(c["bbox"][0], c["c"], scr) for c in ch]
        cs.sort(key=lambda t: t[0])
        res += [(c, s) for _x, c, s in cs] + [(" ", None)]
    return res


def _docx_tables(path):
    from docx import Document  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    doc = Document(path)
    tabs = []
    for t in doc.tables:
        rows = []
        for tr in t._tbl.tr_lst:
            row = []
            for tc in tr.tc_lst:
                span = 1
                gs = tc.tcPr.find(qn("w:gridSpan")) if tc.tcPr is not None else None
                if gs is not None:
                    span = int(gs.get(qn("w:val")))
                vm = tc.tcPr.find(qn("w:vMerge")) if tc.tcPr is not None else None
                cont = vm is not None and vm.get(qn("w:val")) in (None, "continue")
                chars = []
                for p in tc.iter(qn("w:p")):
                    for r in p.iter(qn("w:r")):
                        rpr = r.find(qn("w:rPr"))
                        scr = None
                        if rpr is not None:
                            va = rpr.find(qn("w:vertAlign"))
                            if va is not None:
                                v = va.get(qn("w:val"))
                                scr = {"superscript": "sup", "subscript": "sub"}.get(v)
                        for tnode in r:
                            if tnode.tag == qn("w:t"):
                                chars += [(c, scr) for c in (tnode.text or "")]
                            elif tnode.tag in (qn("w:br"), qn("w:tab"), qn("w:cr")):
                                chars.append((" ", None))
                    chars.append((" ", None))
                for _k in range(span):
                    row.append(None if cont else chars)
            rows.append(row)
        tabs.append(rows)
    return tabs


def check(src_pdf, out_pdf, docx_path=None, pno=0):
    src = fitz.open(src_pdf)[pno]
    out = fitz.open(out_pdf)[pno] if out_pdf else None
    dtabs = _docx_tables(docx_path) if docx_path else None
    fails, ncell, natoms = [], 0, 0
    tabs = list(src.find_tables().tables)
    big = [t for t in tabs if t.row_count >= 2 and t.col_count >= 2]
    for ti, t in enumerate(big):
        for ri, row in enumerate(t.rows):
            for ci, rect in enumerate(row.cells):
                if rect is None:
                    continue
                sa = _atoms(_page_chars(src, rect))
                if not sa:
                    continue
                ncell += 1
                natoms += len(sa)
                if out is not None:
                    oa = _atoms(_page_chars(out, rect))
                    if oa != sa:
                        fails.append({"where": "pdf", "table": ti, "cell": [ri, ci], "src": sa, "out": oa})
                if dtabs is not None and ti < len(dtabs) and len(dtabs[ti]) != t.row_count:
                    continue  # so hang Word khac goc -> so theo COT ben duoi
                if dtabs is not None:
                    if ti >= len(dtabs):
                        fails.append({"where": "docx", "table": ti, "cell": [ri, ci], "src": sa, "out": "NO TABLE"})
                        continue
                    dt = dtabs[ti]
                    chars = dt[ri][ci] if ri < len(dt) and ci < len(dt[ri]) else "NO CELL"
                    da = _atoms(chars) if isinstance(chars, list) else chars
                    if da != sa:
                        fails.append({"where": "docx", "table": ti, "cell": [ri, ci], "src": sa, "out": da})
        if dtabs is not None and ti < len(dtabs) and len(dtabs[ti]) != t.row_count:
            # Word chia/gop hang khac goc (vd G1 p5 6 hang goc -> 9 hang Word): so chuoi atom NOI theo tung COT (tren->duoi)
            dt = dtabs[ti]
            for ci in range(t.col_count):
                sa = []
                for row in t.rows:
                    if ci < len(row.cells) and row.cells[ci] is not None:
                        sa += _atoms(_page_chars(src, row.cells[ci]))
                da = []
                seen = set()
                for drow in dt:
                    c = drow[ci] if ci < len(drow) else None
                    if c is not None and id(c) not in seen:
                        seen.add(id(c))
                        da += _atoms(c)
                if sa != da:
                    fails.append({"where": "docx-col", "table": ti, "cell": ["*", ci], "src": sa, "out": da})
    return {"tables": len(big), "cells_with_atoms": ncell, "atoms": natoms, "fails": fails}


def main(argv):
    js = None
    if "--json" in argv:
        k = argv.index("--json")
        js = argv[k + 1]
        argv = argv[:k] + argv[k + 2:]
    src, outp = argv[0], argv[1] if len(argv) > 1 and argv[1] != "-" else None
    dx = argv[2] if len(argv) > 2 else None
    r = check(src, outp, dx)
    print(f"tables={r['tables']} cells={r['cells_with_atoms']} atoms={r['atoms']} FAIL={len(r['fails'])}")
    for f in r["fails"][:30]:
        def fmt(a):
            return a if isinstance(a, str) else " ".join(x + ("^" if s == "sup" else "_" if s == "sub" else "") for x, s in a)
        print(f"  {f['where']} T{f['table']} {f['cell']}: src[{fmt(f['src'])}] out[{fmt(f['out'])}]")
    if js:
        json.dump(r, open(js, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 1 if r["fails"] else 0


if __name__ == "__main__":
    unicodedata.normalize  # noqa: B018
    sys.exit(main(sys.argv[1:]))
