"""office_compare.py <goc> <dich> [--json out.json]

So 1 file Office DA DICH voi file GOC (DOCX / XLSX / PPTX) - FIXP SachDich Pro 1.6.7.
Chi dung python stdlib + lxml (co san trong app) -> chay duoc tren Windows, tren file
that cua nguoi dung (cong may that).

In ra:
  1) bang dem doi tuong theo loai (anh, khung chu, hinh ve, SmartArt, bieu do, binh luan,
     dau/chan trang, chu thich cuoi trang, bang, o gop, sheet, ghi chu...) goc vs dich;
  2) Excel: o co CONG THUC / GIA TRI SO / DINH DANG O (style) / kieu o khac goc;
  3) vi tri/kich thuoc doi tuong (toa do neo) khac goc;
  4) anh khac byte (sha1);
  5) "khung" XML ngoai vung chu khac goc (moi phan cua goi), ke ca BEN TRONG doan van:
     thuoc tinh doan (pPr) va cac moc khong phai chu (tham chieu chu thich / binh luan,
     lien ket, anh trong dong, truong, dau trang, ngat dong, tab, cong thuc toan...).
Ma thoat: 0 = khong mat / khong doi gi ngoai chu; 1 = co mat hoac doi; 2 = khong doc duoc.
"""
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter

from lxml import etree

XS = "{http://www.w3.org/XML/1998/namespace}space"
# Phan tu chua chu: noi dung chu ben trong duoc phep doi (ban dich)
TEXT_HOLDERS = frozenset(("p", "si", "is", "text"))
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _chart_label_v(el):
    """Giong app.office._is_chart_label_v: c:v (c:pt / c:strCache) duoi c:cat hoac c:tx."""
    try:
        pt = el.getparent()
        sc = pt.getparent() if pt is not None else None
        if el.tag != _C + "v" or pt is None or sc is None or pt.tag != _C + "pt" or sc.tag != _C + "strCache":
            return False
        a = sc.getparent()
        while a is not None:
            if a.tag in (_C + "cat", _C + "tx"):
                return True
            if a.tag in (_C + "val", _C + "xVal", _C + "yVal", _C + "ser", _C + "plotArea"):
                return False
            a = a.getparent()
    except Exception:  # noqa: BLE001
        return False
    return False
# Phan tu BEN TRONG doan van khong phai chu - phai con du (dem theo loai)
ANCHORS = frozenset((
    "footnoteReference", "endnoteReference", "commentReference", "commentRangeStart", "commentRangeEnd",
    "hyperlink", "hlinkClick", "drawing", "pict", "object", "fldChar", "instrText", "fldSimple", "fld",
    "bookmarkStart", "bookmarkEnd", "br", "tab", "sym", "oMath", "oMathPara", "AlternateContent",
    "footnoteRef", "endnoteRef", "separator", "continuationSeparator", "ptab", "noBreakHyphen",
))
GEO = frozenset(("extent", "posOffset", "off", "ext", "chOff", "chExt", "col", "colOff", "row", "rowOff",
                 "effectExtent", "anchor", "inline", "from", "to"))
# loai doi tuong -> ten the (local name) duoc dem
KINDS = [
    ("Ảnh (pic)", ("pic",)),
    ("Khung chữ (txbx/txBody)", ("txbx", "txBody", "textbox")),
    ("Hình vẽ (wsp/sp)", ("wsp", "sp")),
    ("Nhóm hình (grpSp/wgp)", ("grpSp", "wgp")),
    ("SmartArt (relIds)", ("relIds",)),
    ("Biểu đồ (chart)", ("chart",)),
    ("Bình luận (comment/cm)", ("comment", "cm", "threadedComment")),
    ("Chú thích cuối trang (footnote)", ("footnote",)),
    ("Chú thích cuối sách (endnote)", ("endnote",)),
    ("Bảng (tbl)", ("tbl",)),
    ("Ô gộp (mergeCell)", ("mergeCell",)),
    ("Sheet", ("sheet",)),
    ("Định dạng có điều kiện", ("conditionalFormatting",)),
    ("Kiểm tra dữ liệu", ("dataValidation",)),
    ("Tên định nghĩa", ("definedName",)),
    ("Liên kết (hyperlink)", ("hyperlink", "hlinkClick")),
    ("Công thức toán (oMath)", ("oMath",)),
    ("Dấu trang (bookmark)", ("bookmarkStart",)),
    ("Trường (fldChar/fldSimple)", ("fldChar", "fldSimple")),
    ("Tham chiếu chú thích", ("footnoteReference", "endnoteReference")),
    ("Đoạn văn (p)", ("p",)),
]


# MINORFIX-C (A3/A4): chu duoc DICH nam ngoai don vi chu - van so phan KHONG phai chu:
#  - thuoc tinh chu thay the (descr/title cua docPr / cNvPr) + loi nhac / bao loi kiem tra du lieu: chi so CO/KHONG;
#  - dau/chan trang Excel (oddHeader...): so MA & (thu tu ma vung/dinh dang y het + tap ma truong &P/&N/&D...).
TR_ATTRS = {"docPr": frozenset(("descr", "title")), "cNvPr": frozenset(("descr", "title")),
            "dataValidation": frozenset(("promptTitle", "prompt", "errorTitle", "error")),
            "tableColumn": frozenset(("name",))}  # 1.6.8.2 B2: ten cot Bang Excel (goi nhung bieu do) = chu tieu de
HF_TAGS = frozenset(("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"))
HF_CODE_RE = re.compile(r'&&|&"[^"]*"|&K(?:[0-9A-Fa-f]{6}|\d\d[+-]\d{3})|&\d+|&[PN](?:[+-]\d+)?|&[A-Za-z]|&')


def _hf_sig(s):
    codes = [m.group(0) for m in HF_CODE_RE.finditer(s or "")]
    field = [c for c in codes if len(c) >= 2 and c[1] in "PNDTFAZG" and (len(c) == 2 or c[1] in "PN")]
    other = [c for c in codes if c != "&&" and c not in field]
    return "HF" + repr((other, sorted(field)))


def _attrs(el):
    tr = TR_ATTRS.get(_ln(el.tag), ())
    return tuple(sorted((k, ("<T>" if (v or "").strip() else v) if k in tr else v)
                        for k, v in el.attrib.items() if k != XS))


def _hlink_run_empty(h):
    """a:hlinkClick trong a:rPr cua 1 a:r ma run do KHONG con chu."""
    rpr = h.getparent()
    r = rpr.getparent() if rpr is not None else None
    if r is None or _ln(r.tag) != "r" or _ln(rpr.tag) != "rPr":
        return False
    return not "".join(t.text or "" for t in r if _ln(t.tag) == "t").strip()


def _ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _parse(data):
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, huge_tree=True))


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


def _skel(root):
    root = _chart_txpr_norm(root)
    out = []

    def inner(el):
        """Ben trong 1 phan tu chua chu: moc khong phai chu + thuoc tinh doan (pPr) phai giu."""
        anc, ppr, empty_links = Counter(), b"", 0
        for d in el.iter():
            ln = _ln(d.tag)
            if ln in ANCHORS:
                anc[ln] += 1
                if ln == "hyperlink" and not "".join(d.itertext()).strip():
                    empty_links += 1  # lien ket mat chu = mat lien ket
                elif ln == "hlinkClick" and _hlink_run_empty(d):
                    empty_links += 1  # MINORFIX-C: run lien ket DrawingML (PPTX/XLSX) bi xoa chu = mat lien ket
            elif ln == "pPr" and d.getparent() is el:
                ppr = etree.tostring(d, method="c14n")
        return tuple(sorted(anc.items())), ppr, empty_links

    def walk(el, depth):
        if not isinstance(el.tag, str):
            return
        ln = _ln(el.tag)
        attrs = _attrs(el)
        if ln in TEXT_HOLDERS:
            out.append((depth, el.tag, attrs, "TEXT", inner(el)))
            return
        txt = (el.text or "").strip() if ln != "t" else ""
        if _chart_label_v(el):
            txt = ""  # 1.6.8.1: nhan danh muc / ten chuoi bieu do (c:strCache) = vung chu duoc dich
        if ln in HF_TAGS:
            txt = _hf_sig(el.text or "")
        out.append((depth, el.tag, attrs, txt))
        for ch in el:
            walk(ch, depth + 1)

    walk(root, 0)
    return out


def _cells(root):
    """Excel: {o: (kieu t, style s, cong thuc, gia tri neu KHONG phai chuoi)}."""
    out = {}
    for c in root.iter():
        if _ln(c.tag) != "c":
            continue
        t = c.get("t", "n")
        f = v = None
        for ch in c:
            if _ln(ch.tag) == "f":
                f = (etree.tostring(ch, method="c14n")).decode("utf-8", "replace")
            elif _ln(ch.tag) == "v" and t not in ("s", "inlineStr", "str"):
                v = ch.text
        out[c.get("r")] = (t, c.get("s"), f, v)
    return out


def analyse(path):
    info = {"counts": Counter(), "geo": [], "media": {}, "skel": {}, "cells": {}, "parts": []}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith("/"):
                continue
            info["parts"].append(n)
            data = z.read(n)
            low = n.lower()
            if "/media/" in low or low.endswith((".png", ".jpg", ".jpeg", ".emf", ".wmf", ".gif", ".bin")):
                info["media"][n] = hashlib.sha1(data).hexdigest()
            if "/embeddings/" in low and low.endswith((".xlsx", ".xlsm")):
                # 1.6.8.2 B2: goi Excel nhung cua bieu do -> so khung + o BEN TRONG (truoc day bo qua)
                try:
                    import io as _io

                    sub = analyse(_io.BytesIO(data))
                    for k, v in sub["skel"].items():
                        info["skel"][n + "::" + k] = v
                    for k, v in sub["cells"].items():
                        info["cells"][n + "::" + k] = v
                except Exception:  # noqa: BLE001
                    info["skel"][n + "::?"] = ("UNPARSABLE", hashlib.sha1(data).hexdigest())
                continue
            if not low.endswith((".xml", ".rels", ".vml")):
                continue
            try:
                root = _parse(data)
            except Exception:  # noqa: BLE001
                info["skel"][n] = ("UNPARSABLE", hashlib.sha1(data).hexdigest())
                continue
            sk = _skel(root)
            if low.endswith(".rels") or n == "[Content_Types].xml":
                sk = sorted(sk, key=repr)
            info["skel"][n] = sk
            if low.startswith("docprops/"):
                continue
            if re.match(r"(word/(header|footer)\d*\.xml)$", low):
                info["counts"]["Đầu/chân trang Word (part)"] += 1
            if low.startswith("ppt/notesslides/"):
                info["counts"]["Ghi chú thuyết trình (part)"] += 1
            for el in root.iter():
                ln = _ln(el.tag)
                if not ln:
                    continue
                if ln == "hyperlink" and "".join(el.itertext()).strip():
                    info["counts"]["Liên kết CÓ CHỮ"] += 1
                for label, tags in KINDS:
                    if ln in tags:
                        info["counts"][label] += 1
                if ln in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"):
                    info["counts"]["Đầu/chân trang Excel"] += 1
                if ln in GEO:
                    info["geo"].append((n, ln, tuple(sorted(el.attrib.items())), (el.text or "").strip()))
            if low.startswith("xl/worksheets/") and low.endswith(".xml"):
                info["cells"][n] = _cells(root)
    return info


def _fit_normalised(src, dst):
    """v1.6.8.1 (QUY_TAC_DICH R4/R5): dung app.office_fit.fit_normalised_copy - chi bo qua DUNG thay doi cua tu kiem."""
    import os

    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from app.office_fit import fit_normalised_copy
    except Exception:  # noqa: BLE001
        return dst, 0
    return fit_normalised_copy(src, dst)


def compare(src, dst, allow_fit=True):
    """allow_fit (mac dinh): bo qua DUNG cac thay doi cua buoc tu kiem v1.6.8.1 (res['fit_changes'] ghi so cho)."""
    import os

    dst_cmp, n_fit = _fit_normalised(src, dst) if allow_fit else (dst, 0)
    try:
        a, b = analyse(src), analyse(dst_cmp)
    finally:
        if dst_cmp != dst:
            try:
                os.remove(dst_cmp)
            except OSError:
                pass
    res = {"src": src, "dst": dst, "fit_changes": n_fit, "counts": [], "lost_parts": [], "extra_parts": [], "media_changed": [],
           "geo_changed": False, "skeleton_diff": [], "cells": {"formula": [], "value": [], "style": [], "type": [],
                                                                 "missing": []}}
    for k in sorted(set(a["counts"]) | set(b["counts"])):
        res["counts"].append({"kind": k, "src": a["counts"].get(k, 0), "dst": b["counts"].get(k, 0)})
    res["lost_parts"] = sorted(set(a["parts"]) - set(b["parts"]))
    res["extra_parts"] = sorted(set(b["parts"]) - set(a["parts"]))
    res["media_changed"] = sorted(n for n, h in a["media"].items() if b["media"].get(n) != h)
    res["geo_changed"] = Counter(a["geo"]) != Counter(b["geo"])
    for n, sk in a["skel"].items():
        if n.lower().startswith("docprops/") or "::docprops/" in n.lower() or n not in b["skel"]:
            continue
        if sk != b["skel"][n]:
            res["skeleton_diff"].append(n)
    for n, ca in a["cells"].items():
        cb = b["cells"].get(n, {})
        for r, (t, s, f, v) in ca.items():
            if r not in cb:
                res["cells"]["missing"].append(f"{n}!{r}")
                continue
            t2, s2, f2, v2 = cb[r]
            if f != f2:
                res["cells"]["formula"].append(f"{n}!{r}")
            if v != v2:
                res["cells"]["value"].append(f"{n}!{r}")
            if s != s2:
                res["cells"]["style"].append(f"{n}!{r}")
            if t != t2:
                res["cells"]["type"].append(f"{n}!{r}")
    bad_counts = [c for c in res["counts"] if c["src"] != c["dst"] and c["kind"] != "Đoạn văn (p)"]
    res["ok"] = not (bad_counts or res["lost_parts"] or res["media_changed"] or res["geo_changed"]
                     or res["skeleton_diff"] or any(res["cells"].values())
                     or any(c["src"] != c["dst"] for c in res["counts"] if c["kind"] == "Đoạn văn (p)"))
    return res


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    try:
        res = compare(argv[1], argv[2])
    except Exception as e:  # noqa: BLE001
        print(f"KHONG DOC DUOC: {e}")
        return 2
    print(f"{'Loai doi tuong':<36} {'goc':>6} {'dich':>6}  ")
    for c in res["counts"]:
        mark = "" if c["src"] == c["dst"] else "  <-- KHAC"
        print(f"{c['kind']:<36} {c['src']:>6} {c['dst']:>6}{mark}")
    for k, lab in (("lost_parts", "Phan bi MAT"), ("extra_parts", "Phan THEM (thong tin)"),
                   ("media_changed", "Anh khac byte"), ("skeleton_diff", "Khung XML khac goc")):
        print(f"{lab}: {len(res[k])} {res[k][:10]}")
    print(f"Vi tri/kich thuoc doi tuong khac goc: {'CO' if res['geo_changed'] else 'khong'}")
    for k, lab in (("formula", "cong thuc"), ("value", "gia tri so"), ("style", "dinh dang o"),
                   ("type", "kieu o"), ("missing", "o bi mat")):
        v = res["cells"][k]
        print(f"Excel - o khac {lab}: {len(v)} {v[:10]}")
    print("KET QUA:", "GIU DU (0 mat / 0 doi ngoai chu)" if res["ok"] else "CO MAT HOAC DOI")
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    sys.exit(main(sys.argv))
