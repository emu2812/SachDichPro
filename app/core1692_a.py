"""1.6.9.2 Lane A - kiem tra Office sau dich + ghi chu/binh luan.

Ba nhom, tat ca "khong bao gio chan file ra": loi kiem tra chi gan co
vang (cho nao khoanh duoc) + liet ke vao bao cao/Can soat, file dich
van giao nguyen nhu cu. Khong dich lai, khong mang, khong doan chu:

1. Word (word_issues): doi chieu ban dich voi ban goc o muc XML -
   dau/chan trang con du phan + con chu + khong con nguyen tieng goc,
   bang (so bang / hang / o), anh (so hinh nhung + phan media), doan
   co chu khong bi mat, phong chu (phong Viet cu VNI/TCVN/.Vn hoac
   Symbol/Wingdings ma chu co dau tieng Viet = hong dau; phong moi
   xuat hien so voi goc = thong tin), dau tieng Viet hong (ky tu thay
   the U+FFFD, mojibake, dau to hop mo coi, ky tu dieu khien).
   Mo/ve bang Word THAT (word_com_verify): phien Word rieng an qua
   PowerShell COM nhu office_pdf (mo chi doc, tat macro/hop thoai,
   het gio chi giet dung tien trinh app vua tao), lay so trang/doan/
   bang/anh/chu thich/binh luan, tuy chon xuat PDF de doc mat.
   Chi chay khi noi goi bat (opts word_com_verify / cong PC) - mac
   dinh tat de khong mo Word cho moi file dich.
2. Excel (excel_issues): ten sheet (thứ tu + ten nguyen van; sheet
   app tu them o cuoi, vd chu trong anh, chi la thong tin), tung o
   cong thuc / so / ngay / logic / loi doi chieu NGUYEN VAN chuoi
   trong XML (cong thuc ke ca thuoc tinh shared/array, so ke ca cach
   ghi, ngay ke ca dinh dang so). O doi/mat/them -> bao dung
   sheet + dia chi o, va tra ve muc tieu to vang o do (office dung
   co che to vang san co). O chu duoc dich thi khong doi chieu chu.
   Excel that (excel_com_verify) mo chi doc dem sheet/cong thuc/so.
3. Ghi chu/binh luan (note_units / notes_issues): liet ke chu thich
   duoi trang/cuoi sach/binh luan Word, ghi chu o + binh luan luong
   Excel, ghi chu thuyet trinh + binh luan PowerPoint. Ban dich da
   duoc luong dich chinh dich tai cho (office.py); o day dem da dich /
   con giu goc: don vi con nguyen van ma can dich (noi goi truyen
   ham should_translate dung cung bo loc dich) -> vang dung cho +
   liet ke + dem. Don vi mat -> bao. Khong tu dich lai o day.

apply_yellow to vang dung doan (w:p / a:p) trong goi Office, chep
nguyen byte moi phan khac; loi bat ky -> giu file cu, tra 0.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

KIND_LABELS_VI = {
    "word_header_footer_missing": "mất đầu/chân trang Word",
    "word_header_footer_empty": "đầu/chân trang Word bị trống",
    "word_header_footer_untranslated": "đầu/chân trang Word còn nguyên bản gốc",
    "word_table_lost": "bảng Word bị mất/thiếu",
    "word_table_shape": "bảng Word lệch số hàng/ô",
    "word_picture_lost": "hình/ảnh Word bị mất",
    "word_paragraph_lost": "đoạn có chữ Word bị mất",
    "word_font_legacy": "phông cũ không hiện được dấu tiếng Việt",
    "word_font_new": "phông chữ mới so với bản gốc (thông tin)",
    "word_diacritic_broken": "dấu/chữ tiếng Việt bị hỏng",
    "word_com_failed": "Word thật không mở được bản dịch",
    "word_com_mismatch": "Word thật đọc lệch cấu trúc so với bản gốc",
    "excel_sheet_renamed": "tên/thứ tự sheet Excel bị đổi",
    "excel_sheet_missing": "sheet Excel bị mất",
    "excel_sheet_added": "sheet Excel được thêm (thông tin)",
    "excel_formula_changed": "công thức Excel bị đổi/mất",
    "excel_number_changed": "số Excel bị đổi/mất",
    "excel_date_changed": "ngày Excel bị đổi giá trị/định dạng",
    "excel_value_changed": "giá trị logic/lỗi Excel bị đổi",
    "excel_cell_added": "ô số/công thức Excel bị thêm",
    "excel_com_failed": "Excel thật không mở được bản dịch",
    "excel_com_mismatch": "Excel thật đọc lệch sheet/công thức",
    "note_untranslated": "ghi chú/bình luận còn nguyên bản gốc",
    "note_missing": "ghi chú/bình luận bị mất",
    "note_added": "ghi chú/bình luận được thêm (thông tin)",
}

_NOTE_KIND_VI = {
    "footnote": "chú thích dưới trang",
    "endnote": "chú thích cuối sách",
    "comment": "bình luận Word",
    "cell_comment": "ghi chú ô Excel",
    "threaded_comment": "bình luận Excel",
    "notes_slide": "ghi chú thuyết trình",
    "slide_comment": "bình luận PowerPoint",
}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"

_LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)
_VI_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợ"
    r"ùúủũụừứửữựỳýỷỹỵ]", re.IGNORECASE)
_LEGACY_FONT_RE = re.compile(
    r"^(\.vn|vni[-_ ]|tcvn|bkhn|vps[-_ ]|vn[-_ ]?(time|arial|helvet)|"
    r"symbol$|wingdings|webdings|zapfdingbats)", re.IGNORECASE)
_MOJIBAKE_RE = re.compile(
    r"�|Ã[\u0080-\u00bf¡-ÿ]|Æ°|á»[\u0080-\u00bf]|â€|Ä‘|Ä|"
    r"áº[\u0080-\u00bf]|á»©|Æ¡|Æ¯")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ORPHAN_MARK_RE = re.compile(r"(?:^|\s)[\u0300-\u036f]")


def _issue(kind, where, detail="", severity="review", **kw):
    d = {"kind": kind, "severity": severity, "where": where,
         "detail": detail, "label_vi": KIND_LABELS_VI.get(kind, kind)}
    d.update(kw)
    return d


def _short(text, n=80):
    t = " ".join(str(text or "").split())
    return t[:n] + ("…" if len(t) > n else "")


def _parse(data):
    from lxml import etree

    return etree.fromstring(
        data, parser=etree.XMLParser(resolve_entities=False,
                                     huge_tree=True))


def _parts(path, keep=None):
    """{ten phan: bytes} + danh sach ten; loi -> ({}, []).
    keep(ten)->bool loc phan can doc noi dung (sach lon: khong nap
    media vao bo nho, chi can ten phan de dem)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            return {n: z.read(n) for n in names
                    if keep is None or keep(n)}, names
    except Exception:  # noqa: BLE001 - kiem tra khong chan file ra
        return {}, []


def _default_should_translate(text):
    t = str(text or "")
    return len(_LETTER_RE.findall(t)) >= 2


def summary_vi(issues):
    """Dong tong ket tieng Viet dem theo kind (chi muc can soat)."""
    rev = [i for i in issues or [] if i.get("severity") != "info"]
    if not rev:
        return ""
    counts = {}
    for i in rev:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    parts = [f"{n} {KIND_LABELS_VI.get(k, k)}"
             for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    return (f"Kiểm tra sau dịch phát hiện {len(rev)} chỗ cần soát: "
            + " · ".join(parts) + " (đã tô vàng chỗ khoanh được).")


# ------------------------------------------------------------------ Word
def _w_para_text(p):
    return "".join(t.text or "" for t in p.iter(_W + "t"))


def _w_fonts(root):
    fonts = set()
    for rf in root.iter(_W + "rFonts"):
        for a in ("ascii", "hAnsi", "cs", "eastAsia"):
            v = rf.get(_W + a)
            if v:
                fonts.add(v)
    return fonts


def _word_part_stats(data):
    """Thong ke 1 phan Word (document/header/footer): doan, bang, anh,
    phong, va danh sach doan (chi so, chu) de khoanh vang."""
    root = _parse(data)
    paras = [_w_para_text(p) for p in root.iter(_W + "p")]
    tables = []
    for tbl in root.iter(_W + "tbl"):
        rows = [tr for tr in tbl.iter(_W + "tr")]
        cells = [tc for tc in tbl.iter(_W + "tc")]
        tables.append((len(rows), len(cells)))
    blips = sum(1 for _ in root.iter(_A + "blip"))
    return {"root": root, "paras": paras, "tables": tables,
            "blips": blips, "fonts": _w_fonts(root)}


def word_issues(src_path, dst_path, should_translate=None):
    """Doi chieu cau truc Word ban dich vs ban goc. Tra (issues, stats).
    Khong doc duoc file nao -> issues rong + stats['readable']=False
    (khong bao sai, khong chan file ra)."""
    should = should_translate or _default_should_translate
    keep = lambda n: n.startswith("word/") and n.endswith(".xml")  # noqa: E731
    sp, snames = _parts(src_path, keep)
    dp, dnames = _parts(dst_path, keep)
    stats = {"readable": bool(sp and dp)}
    if not stats["readable"] or "word/document.xml" not in sp \
            or "word/document.xml" not in dp:
        stats["readable"] = False
        return [], stats
    issues = []
    hf_re = re.compile(r"^word/(header|footer)\d*\.xml$")
    src_hf = sorted(n for n in snames if hf_re.match(n))
    dst_hf = sorted(n for n in dnames if hf_re.match(n))
    part_names = ["word/document.xml"] + sorted(set(src_hf) | set(dst_hf))
    s_stats, d_stats = {}, {}
    for name in part_names:
        for store, parts in ((s_stats, sp), (d_stats, dp)):
            if name in parts:
                try:
                    store[name] = _word_part_stats(parts[name])
                except Exception:  # noqa: BLE001
                    store[name] = None
    for name in src_hf:
        label = "đầu trang" if "header" in name else "chân trang"
        if name not in dp:
            issues.append(_issue(
                "word_header_footer_missing", f"{label} ({name})",
                "phần đầu/chân trang có trong bản gốc nhưng mất ở bản dịch",
                part=name))
            continue
        s, d = s_stats.get(name), d_stats.get(name)
        if not s or not d:
            continue
        s_text = "\n".join(p for p in s["paras"] if p.strip())
        d_text = "\n".join(p for p in d["paras"] if p.strip())
        if s_text.strip() and not d_text.strip():
            issues.append(_issue(
                "word_header_footer_empty", f"{label} ({name})",
                f"bản gốc có chữ “{_short(s_text, 60)}” nhưng bản dịch trống",
                part=name, para_index=0 if d["paras"] else None,
                src=_short(s_text)))
        elif s_text.strip() and s_text.strip() == d_text.strip() \
                and len(s_text.split()) >= 2 and should(s_text):
            for i, p in enumerate(d["paras"]):
                if p.strip():
                    issues.append(_issue(
                        "word_header_footer_untranslated",
                        f"{label} ({name})",
                        f"còn nguyên bản gốc “{_short(p, 60)}”",
                        part=name, para_index=i, src=_short(p),
                        dst=_short(p)))
    # Bang / anh / doan / phong / dau: gom document + dau/chan trang.
    def _tot(store, key):
        return sum(len(v[key]) if isinstance(v[key], list) else v[key]
                   for v in store.values() if v)

    s_tables = [t for v in s_stats.values() if v for t in v["tables"]]
    d_tables = [t for v in d_stats.values() if v for t in v["tables"]]
    stats.update({
        "tables_src": len(s_tables), "tables_dst": len(d_tables),
        "pictures_src": _tot(s_stats, "blips"),
        "pictures_dst": _tot(d_stats, "blips"),
        "media_src": sum(1 for n in snames
                         if n.startswith("word/media/")),
        "media_dst": sum(1 for n in dnames
                         if n.startswith("word/media/")),
        "header_footer_src": len(src_hf),
        "header_footer_dst": len(dst_hf),
    })
    if len(d_tables) < len(s_tables):
        issues.append(_issue(
            "word_table_lost", "bảng trong tài liệu",
            f"bản gốc {len(s_tables)} bảng, bản dịch chỉ còn "
            f"{len(d_tables)} bảng"))
    for i, (st_, dt_) in enumerate(zip(s_tables, d_tables)):
        if st_ != dt_:
            issues.append(_issue(
                "word_table_shape", f"bảng thứ {i + 1}",
                f"bản gốc {st_[0]} hàng/{st_[1]} ô, bản dịch "
                f"{dt_[0]} hàng/{dt_[1]} ô"))
    if stats["pictures_dst"] < stats["pictures_src"] \
            or stats["media_dst"] < stats["media_src"]:
        issues.append(_issue(
            "word_picture_lost", "hình/ảnh trong tài liệu",
            f"bản gốc {stats['pictures_src']} hình nhúng/"
            f"{stats['media_src']} tệp ảnh, bản dịch "
            f"{stats['pictures_dst']} hình/{stats['media_dst']} tệp"))
    s_paras = sum(1 for v in s_stats.values() if v
                  for p in v["paras"] if p.strip())
    d_paras = sum(1 for v in d_stats.values() if v
                  for p in v["paras"] if p.strip())
    stats.update({"paras_src": s_paras, "paras_dst": d_paras})
    if d_paras < s_paras:
        issues.append(_issue(
            "word_paragraph_lost", "đoạn văn trong tài liệu",
            f"bản gốc {s_paras} đoạn có chữ, bản dịch {d_paras} đoạn"))
    s_fonts = set().union(*[v["fonts"] for v in s_stats.values() if v]) \
        if any(s_stats.values()) else set()
    d_fonts = set().union(*[v["fonts"] for v in d_stats.values() if v]) \
        if any(d_stats.values()) else set()
    stats.update({"fonts_src": sorted(s_fonts),
                  "fonts_dst": sorted(d_fonts)})
    for f in sorted(d_fonts - s_fonts):
        if not _LEGACY_FONT_RE.search(f):
            issues.append(_issue(
                "word_font_new", "phông chữ", f"phông mới “{f}”",
                severity="info"))
    # Tung doan ban dich: phong cu + dau hong (khoanh vang dung doan).
    for name in part_names:
        d = d_stats.get(name)
        if not d:
            continue
        s = s_stats.get(name)
        root = d["root"]
        for i, p in enumerate(root.iter(_W + "p")):
            text = d["paras"][i] if i < len(d["paras"]) else ""
            if not text.strip():
                continue
            s_text = s["paras"][i] if s and i < len(s["paras"]) else ""
            legacy = None
            for r in p.iter(_W + "r"):
                r_text = "".join(t.text or "" for t in r.iter(_W + "t"))
                if not _VI_DIACRITIC_RE.search(r_text):
                    continue
                rf = r.find(f"{_W}rPr/{_W}rFonts")
                if rf is None:
                    continue
                for a in ("ascii", "hAnsi", "cs", "eastAsia"):
                    v = rf.get(_W + a)
                    if v and _LEGACY_FONT_RE.search(v):
                        legacy = v
                        break
                if legacy:
                    break
            if legacy:
                issues.append(_issue(
                    "word_font_legacy", f"đoạn {i + 1} ({name})",
                    f"phông “{legacy}” không hiện đúng dấu tiếng Việt: "
                    f"“{_short(text, 60)}”",
                    part=name, para_index=i, dst=_short(text)))
            broken = None
            if "�" in text and "�" not in s_text:
                broken = "có ký tự thay thế � (mất chữ/dấu)"
            elif _MOJIBAKE_RE.search(text) \
                    and not _MOJIBAKE_RE.search(s_text):
                broken = "có dấu hiệu hỏng mã chữ (mojibake)"
            elif _CONTROL_RE.search(text) \
                    and not _CONTROL_RE.search(s_text):
                broken = "có ký tự điều khiển lạ trong chữ"
            elif _ORPHAN_MARK_RE.search(
                    unicodedata.normalize("NFD", text)):
                # Chi bao khi dau to hop dung rieng sau khoang trang
                # ngay ca sau khi chuan hoa: dau bi tach khoi chu.
                if _ORPHAN_MARK_RE.search(text):
                    broken = "dấu tiếng Việt bị tách rời khỏi chữ"
            if broken:
                issues.append(_issue(
                    "word_diacritic_broken", f"đoạn {i + 1} ({name})",
                    f"{broken}: “{_short(text, 60)}”",
                    part=name, para_index=i, dst=_short(text)))
    return issues, stats


# ------------------------------------------------------------------ Excel
_DATE_FMT_IDS = frozenset(
    list(range(14, 23)) + list(range(27, 37)) + [45, 46, 47, 50, 57])


def _is_date_format(fmt_id, code):
    if fmt_id in _DATE_FMT_IDS:
        return True
    c = re.sub(r'"[^"]*"|\[[^\]]*\]', "", str(code or "")).lower()
    if not c:
        return False
    return bool(re.search(r"yyyy|yy|dd|d[/\-.]|[/\-. ]d\b", c)
                or re.search(r"h+\s*:\s*m+", c)
                or re.search(r"\bm{1,4}[/\-.]y", c))


def _xlsx_sheets(parts):
    """[(ten sheet, phan XML)] theo thu tu workbook; loi -> []."""
    try:
        wb = _parse(parts["xl/workbook.xml"])
        rels = {}
        if "xl/_rels/workbook.xml.rels" in parts:
            for r in _parse(parts["xl/_rels/workbook.xml.rels"]):
                rels[r.get("Id")] = r.get("Target") or ""
        out = []
        for sh in wb.iter(_S + "sheet"):
            tgt = rels.get(sh.get(_R + "id"), "")
            if tgt.startswith("/"):
                part = tgt.lstrip("/")
            elif tgt.startswith("xl/"):
                part = tgt
            else:
                part = "xl/" + tgt.lstrip("./")
            out.append((sh.get("name") or "", part))
        return out
    except Exception:  # noqa: BLE001
        return []


def _xlsx_numfmts(parts):
    """{chi so kieu o (s): (numFmtId, ma dinh dang hoac '')}."""
    out = {}
    try:
        root = _parse(parts["xl/styles.xml"])
        codes = {}
        for nf in root.iter(_S + "numFmt"):
            try:
                codes[int(nf.get("numFmtId"))] = nf.get("formatCode") or ""
            except (TypeError, ValueError):
                continue
        xfs = root.find(_S + "cellXfs")
        if xfs is not None:
            for i, xf in enumerate(xfs.findall(_S + "xf")):
                try:
                    fid = int(xf.get("numFmtId") or 0)
                except ValueError:
                    fid = 0
                out[i] = (fid, codes.get(fid, ""))
    except Exception:  # noqa: BLE001
        pass
    return out


def _xlsx_cells(parts, part, numfmts):
    """{dia chi o: {t, f, f_attrs, v, fmt}} cho 1 sheet; loi -> None."""
    if part not in parts:
        return None
    try:
        root = _parse(parts[part])
    except Exception:  # noqa: BLE001
        return None
    cells = {}
    for c in root.iter(_S + "c"):
        ref = c.get("r")
        if not ref:
            continue
        f = c.find(_S + "f")
        v = c.find(_S + "v")
        try:
            s_idx = int(c.get("s")) if c.get("s") is not None else None
        except ValueError:
            s_idx = None
        cells[ref] = {
            "t": c.get("t"),
            "f": (f.text or "") if f is not None else None,
            "f_attrs": tuple(sorted(f.attrib.items()))
            if f is not None else None,
            "v": (v.text or "") if v is not None else None,
            "fmt": numfmts.get(s_idx, (0, "")) if s_idx is not None
            else (0, ""),
        }
    return cells


def _cell_kind(cell):
    if cell is None:
        return "missing"
    if cell["f"] is not None or cell["f_attrs"] is not None:
        return "formula"
    t = cell["t"]
    if t in (None, "n"):
        return "number" if cell["v"] is not None else "empty"
    if t == "b":
        return "bool"
    if t == "e":
        return "error"
    return "text"  # s / str / inlineStr: chu duoc dich, khong doi chieu


def excel_issues(src_path, dst_path):
    """Bao toan Excel: ten sheet + cong thuc/so/ngay nguyen van tung o.
    Tra (issues, stats); issue co sheet/cell/part de to vang dung o."""
    keep = lambda n: n in ("xl/workbook.xml", "xl/styles.xml",  # noqa: E731
                           "xl/_rels/workbook.xml.rels") \
        or bool(re.match(r"^xl/(worksheets|chartsheets)/[^/]+\.xml$", n))
    sp, _sn = _parts(src_path, keep)
    dp, _dn = _parts(dst_path, keep)
    stats = {"readable": bool(sp and dp)}
    if not stats["readable"]:
        return [], stats
    s_sheets = _xlsx_sheets(sp)
    d_sheets = _xlsx_sheets(dp)
    if not s_sheets or not d_sheets:
        stats["readable"] = False
        return [], stats
    issues = []
    s_names = [n for n, _p in s_sheets]
    d_names = [n for n, _p in d_sheets]
    stats.update({"sheets_src": s_names, "sheets_dst": d_names})
    # Sheet goc phai con du, dung ten, dung thu tu tuong doi. Sheet
    # app them (chu trong anh) nam sau -> thong tin, khong phai loi.
    pos = 0
    for name in s_names:
        found = None
        for j in range(pos, len(d_names)):
            if d_names[j] == name:
                found = j
                break
        if found is None:
            kind = "excel_sheet_missing" if name not in d_names \
                else "excel_sheet_renamed"
            issues.append(_issue(
                kind, f"sheet “{name}”",
                f"bản gốc có sheet “{name}”, bản dịch có "
                f"{', '.join(d_names) or '(không sheet nào)'}",
                sheet=name))
        else:
            pos = found + 1
    for name in d_names:
        if name not in s_names:
            issues.append(_issue(
                "excel_sheet_added", f"sheet “{name}”",
                "sheet được thêm trong bản dịch (vd chữ trong ảnh)",
                severity="info", sheet=name))
    s_fmts, d_fmts = _xlsx_numfmts(sp), _xlsx_numfmts(dp)
    d_by_name = {}
    for name, part in d_sheets:
        d_by_name.setdefault(name, part)
    n_formula = n_number = n_date = 0
    for name, s_part in s_sheets:
        d_part = d_by_name.get(name)
        if d_part is None:
            continue
        s_cells = _xlsx_cells(sp, s_part, s_fmts)
        d_cells = _xlsx_cells(dp, d_part, d_fmts)
        if s_cells is None or d_cells is None:
            continue  # chartsheet / khong doc duoc: khong bao sai
        for ref in sorted(set(s_cells) | set(d_cells)):
            sc, dc = s_cells.get(ref), d_cells.get(ref)
            sk, dk = _cell_kind(sc), _cell_kind(dc)
            where = f"sheet “{name}” ô {ref}"
            flag = {"sheet": name, "cell": ref, "part": d_part}
            if sk == "formula":
                n_formula += 1
                if dk != "formula" or dc["f"] != sc["f"] \
                        or dc["f_attrs"] != sc["f_attrs"]:
                    issues.append(_issue(
                        "excel_formula_changed", where,
                        f"công thức gốc “={_short(sc['f'], 60)}” → "
                        f"bản dịch “={_short(dc['f'] if dc else '', 60)}”"
                        if dc and dc["f"] is not None else
                        f"công thức gốc “={_short(sc['f'], 60)}” bị mất",
                        src=_short(sc["f"]),
                        dst=_short(dc["f"]) if dc else "", **flag))
                continue
            if sk in ("number", "bool", "error"):
                is_date = sk == "number" and _is_date_format(*sc["fmt"])
                if is_date:
                    n_date += 1
                elif sk == "number":
                    n_number += 1
                if dk != sk or dc["v"] != sc["v"]:
                    kind = "excel_date_changed" if is_date else \
                        "excel_number_changed" if sk == "number" else \
                        "excel_value_changed"
                    issues.append(_issue(
                        kind, where,
                        f"giá trị gốc “{_short(sc['v'], 40)}” → bản dịch "
                        f"“{_short(dc['v'] if dc else '', 40)}”"
                        if dc and dc["v"] is not None else
                        f"giá trị gốc “{_short(sc['v'], 40)}” bị mất",
                        src=_short(sc["v"]),
                        dst=_short(dc["v"]) if dc else "", **flag))
                elif is_date and dc["fmt"] != sc["fmt"]:
                    issues.append(_issue(
                        "excel_date_changed", where,
                        f"định dạng ngày gốc {sc['fmt']} → bản dịch "
                        f"{dc['fmt']}", src=str(sc["fmt"]),
                        dst=str(dc["fmt"]), **flag))
                continue
            if sk in ("text", "empty", "missing") \
                    and dk in ("formula", "number", "bool", "error"):
                issues.append(_issue(
                    "excel_cell_added", where,
                    f"ô gốc {'trống/chữ' if sk != 'missing' else 'không có'}"
                    f", bản dịch thêm "
                    f"{'công thức =' + _short(dc['f'], 40) if dk == 'formula' else 'giá trị ' + _short(dc['v'], 40)}",
                    dst=_short(dc["f"] or dc["v"]), **flag))
    stats.update({"formulas": n_formula, "numbers": n_number,
                  "dates": n_date})
    return issues, stats


# ------------------------------------------------------- ghi chu/binh luan
def _xlsx_comment_sheet_map(parts):
    """{phan ghi chu: phan sheet chua o cua ghi chu} qua quan he sheet."""
    out = {}
    for name in parts:
        m = re.match(r"^xl/worksheets/_rels/([^/]+)\.rels$", name)
        if not m:
            continue
        sheet_part = "xl/worksheets/" + m.group(1)
        try:
            for r in _parse(parts[name]):
                tgt = r.get("Target") or ""
                if "comment" not in tgt.lower():
                    continue
                if tgt.startswith("/"):
                    part = tgt.lstrip("/")
                else:
                    part = os.path.normpath(
                        os.path.join("xl/worksheets", tgt)).replace(
                            os.sep, "/")
                out[part] = sheet_part
        except Exception:  # noqa: BLE001
            continue
    return out


def note_units(path, ext):
    """Liet ke don vi ghi chu/binh luan trong file Office.

    Moi don vi: {kind, part, index, text, para_indices, cell,
    sheet_part}. para_indices la chi so w:p/a:p trong phan (de to
    vang); cell/sheet_part cho ghi chu o Excel (to vang o do)."""
    def _keep(n):
        low = n.lower()
        return low in ("word/footnotes.xml", "word/endnotes.xml",
                       "word/comments.xml") \
            or "comment" in low and low.endswith((".xml", ".rels")) \
            or bool(re.match(r"^xl/worksheets/_rels/[^/]+\.rels$", low)) \
            or bool(re.match(r"^ppt/notesslides/notesslide\d+\.xml$",
                             low))

    parts, names = _parts(path, _keep)
    units = []
    if not parts:
        return units
    ext = (ext or os.path.splitext(str(path))[1]).lower()
    if ext == ".docx":
        spec = (("word/footnotes.xml", "footnote", "footnote"),
                ("word/endnotes.xml", "endnote", "endnote"),
                ("word/comments.xml", "comment", "comment"))
        for part, kind, tag in spec:
            if part not in parts:
                continue
            try:
                root = _parse(parts[part])
            except Exception:  # noqa: BLE001
                continue
            # id() cua proxy lxml khong on dinh (bai hoc AGENTS):
            # khoa on dinh la duong dan XPath cua doan.
            tree = root.getroottree()
            para_idx = {tree.getpath(p): i for i, p in enumerate(
                root.iter(_W + "p"))}
            idx = 0
            for el in root.iter(_W + tag):
                if el.get(_W + "type") in (
                        "separator", "continuationSeparator",
                        "continuationNotice"):
                    continue
                paras = list(el.iter(_W + "p"))
                text = "\n".join(_w_para_text(p) for p in paras)
                units.append({
                    "kind": kind, "part": part, "index": idx,
                    "text": text,
                    "para_indices": [para_idx[tree.getpath(p)]
                                     for p in paras
                                     if _w_para_text(p).strip()],
                    "cell": None, "sheet_part": None})
                idx += 1
    elif ext == ".xlsx":
        sheet_map = _xlsx_comment_sheet_map(parts)
        for part in sorted(names):
            low = part.lower()
            is_threaded = low.startswith("xl/threadedcomments/")
            is_legacy = bool(re.match(
                r"^xl/comments[^/]*\.xml$|^xl/comments/[^/]+\.xml$", low))
            if not (is_threaded or is_legacy):
                continue
            try:
                root = _parse(parts[part])
            except Exception:  # noqa: BLE001
                continue
            tag = "threadedComment" if is_threaded else "comment"
            idx = 0
            for el in root.iter():
                if not isinstance(el.tag, str) \
                        or el.tag.rsplit("}", 1)[-1] != tag:
                    continue
                if is_threaded:
                    text = "".join(
                        t.text or "" for t in el.iter()
                        if isinstance(t.tag, str)
                        and t.tag.rsplit("}", 1)[-1] == "text")
                else:
                    text = "".join(t.text or "" for t in el.iter(_S + "t"))
                units.append({
                    "kind": "threaded_comment" if is_threaded
                    else "cell_comment",
                    "part": part, "index": idx, "text": text,
                    "para_indices": [], "cell": el.get("ref"),
                    "sheet_part": sheet_map.get(part)})
                idx += 1
    elif ext == ".pptx":
        for part in sorted(names):
            low = part.lower()
            if re.match(r"^ppt/notesslides/notesslide\d+\.xml$", low):
                try:
                    root = _parse(parts[part])
                except Exception:  # noqa: BLE001
                    continue
                idx = 0
                for i, p in enumerate(root.iter(_A + "p")):
                    text = "".join(t.text or "" for t in p.iter(_A + "t"))
                    if not text.strip():
                        continue
                    units.append({
                        "kind": "notes_slide", "part": part,
                        "index": idx, "text": text,
                        "para_indices": [i], "cell": None,
                        "sheet_part": None})
                    idx += 1
            elif re.match(r"^ppt/comments/[^/]+\.xml$", low):
                try:
                    root = _parse(parts[part])
                except Exception:  # noqa: BLE001
                    continue
                modern = list(root.iter(_A + "p"))
                if modern:
                    tree = root.getroottree()
                    para_idx = {tree.getpath(p): i for i, p in enumerate(
                        root.iter(_A + "p"))}
                    idx = 0
                    for p in modern:
                        text = "".join(t.text or ""
                                       for t in p.iter(_A + "t"))
                        if not text.strip():
                            continue
                        units.append({
                            "kind": "slide_comment", "part": part,
                            "index": idx, "text": text,
                            "para_indices": [para_idx[tree.getpath(p)]],
                            "cell": None, "sheet_part": None})
                        idx += 1
                else:  # binh luan cu: p:cm > p:text (chu thuan)
                    idx = 0
                    for el in root.iter():
                        if not isinstance(el.tag, str) \
                                or el.tag.rsplit("}", 1)[-1] != "cm":
                            continue
                        text = "".join(
                            t.text or "" for t in el.iter()
                            if isinstance(t.tag, str)
                            and t.tag.rsplit("}", 1)[-1] == "text")
                        units.append({
                            "kind": "slide_comment", "part": part,
                            "index": idx, "text": text,
                            "para_indices": [], "cell": None,
                            "sheet_part": None})
                        idx += 1
    return units


def notes_issues(src_path, dst_path, ext, should_translate=None):
    """Dem ghi chu/binh luan da dich / con giu goc / mat.

    Ghep don vi theo (kind, part, thu tu). Don vi con nguyen van ma
    should_translate(text) dung -> can soat + muc tieu vang. Doan ghi
    chu app tu them ([SachDich] chu trong anh) khong tinh la thua.
    Tra (issues, stats{total, translated, kept, missing, unchanged})."""
    should = should_translate or _default_should_translate
    s_units = note_units(src_path, ext)
    d_units = [u for u in note_units(dst_path, ext)
               if not u["text"].strip().startswith("[SachDich]")]
    d_by_key = {}
    for u in d_units:
        d_by_key.setdefault((u["kind"], u["part"]), []).append(u)
    issues = []
    stats = {"total": len(s_units), "translated": 0, "kept": 0,
             "missing": 0, "unchanged": 0}
    used = set()
    for su in s_units:
        key = (su["kind"], su["part"])
        lst = d_by_key.get(key, [])
        du = lst[su["index"]] if su["index"] < len(lst) else None
        label = _NOTE_KIND_VI.get(su["kind"], su["kind"])
        where = label + (f" ô {su['cell']}" if su.get("cell") else "") \
            + f" ({su['part']})"
        if du is None:
            if su["text"].strip():
                stats["missing"] += 1
                issues.append(_issue(
                    "note_missing", where,
                    f"bản gốc “{_short(su['text'], 60)}” mất ở bản dịch",
                    part=su["part"], src=_short(su["text"])))
            continue
        used.add(id(du))
        if not su["text"].strip():
            stats["unchanged"] += 1
        elif du["text"].strip() != su["text"].strip():
            stats["translated"] += 1
        elif should(su["text"]):
            stats["kept"] += 1
            issues.append(_issue(
                "note_untranslated", where,
                f"còn nguyên bản gốc “{_short(su['text'], 60)}”",
                part=du["part"], para_indices=du["para_indices"],
                cell=du.get("cell"), sheet_part=du.get("sheet_part"),
                src=_short(su["text"]), dst=_short(du["text"])))
        else:
            stats["unchanged"] += 1
    for du in d_units:
        if id(du) not in used and du["text"].strip():
            issues.append(_issue(
                "note_added",
                _NOTE_KIND_VI.get(du["kind"], du["kind"])
                + f" ({du['part']})",
                f"được thêm “{_short(du['text'], 60)}”",
                severity="info", part=du["part"]))
    return issues, stats


# ------------------------------------------------------------------ to vang
# Thu tu phan tu con cua w:rPr (CT_RPr) de chen w:highlight dung cho,
# Word khong phai sua file.
_W_RPR_ORDER = (
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
    "strike", "dstrike", "outline", "shadow", "emboss", "imprint",
    "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing",
    "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
    "eastAsianLayout", "specVanish", "oMath")
_A_RPR_AFTER = ("uLnTx", "uLn", "uFillTx", "uFill", "latin", "ea",
                "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl",
                "extLst")


def _yellow_w_para(p):
    from lxml import etree

    changed = False
    for r in p.iter(_W + "r"):
        if not "".join(t.text or "" for t in r.iter(_W + "t")).strip():
            continue
        rpr = r.find(_W + "rPr")
        if rpr is None:
            rpr = etree.Element(_W + "rPr")
            r.insert(0, rpr)
        hl = rpr.find(_W + "highlight")
        if hl is not None and hl.get(_W + "val") == "yellow":
            continue
        if hl is None:
            hl = etree.Element(_W + "highlight")
            pos = len(rpr)
            for i, ch in enumerate(rpr):
                ln = ch.tag.rsplit("}", 1)[-1] \
                    if isinstance(ch.tag, str) else ""
                if ln in _W_RPR_ORDER and _W_RPR_ORDER.index(ln) \
                        > _W_RPR_ORDER.index("highlight"):
                    pos = i
                    break
            rpr.insert(pos, hl)
        hl.set(_W + "val", "yellow")
        changed = True
    return changed


def _yellow_a_para(p):
    from lxml import etree

    changed = False
    for r in p.iter(_A + "r"):
        if not "".join(t.text or "" for t in r.iter(_A + "t")).strip():
            continue
        rpr = r.find(_A + "rPr")
        if rpr is None:
            rpr = etree.Element(_A + "rPr")
            r.insert(0, rpr)
        if rpr.find(_A + "highlight") is not None:
            continue
        hl = etree.Element(_A + "highlight")
        etree.SubElement(hl, _A + "srgbClr", val="FFFF00")
        pos = len(rpr)
        for i, ch in enumerate(rpr):
            ln = ch.tag.rsplit("}", 1)[-1] \
                if isinstance(ch.tag, str) else ""
            if ln in _A_RPR_AFTER:
                pos = i
                break
        rpr.insert(pos, hl)
        changed = True
    return changed


def apply_yellow(path, targets):
    """To vang cac doan (part, para_index) trong goi Office tai cho.

    Chi phan chua doan dich thay doi, moi phan khac chep nguyen byte.
    Tra so doan moi duoc to (da vang san khong dem lai). Loi -> 0,
    file cu giu nguyen."""
    targets = [(p, i) for p, i in (targets or []) if p and i is not None]
    if not targets:
        return 0
    from lxml import etree

    by_part = {}
    for part, idx in targets:
        by_part.setdefault(part, set()).add(int(idx))
    tmp = path + ".y1692"
    n = 0
    try:
        with zipfile.ZipFile(path) as zin:
            new_parts = {}
            for part, idxs in by_part.items():
                if part not in zin.namelist():
                    continue
                root = _parse(zin.read(part))
                is_w = part.startswith("word/")
                tag = (_W if is_w else _A) + "p"
                for i, p in enumerate(root.iter(tag)):
                    if i in idxs and (_yellow_w_para(p) if is_w
                                      else _yellow_a_para(p)):
                        n += 1
                new_parts[part] = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8",
                    standalone=True)
            if not n:
                return 0
            with zipfile.ZipFile(tmp, "w") as zout:
                for info in zin.infolist():
                    data = new_parts.get(info.filename)
                    zout.writestr(
                        info,
                        data if data is not None
                        else zin.read(info.filename),
                        compress_type=info.compress_type)
        with zipfile.ZipFile(tmp) as z:  # mo duoc moi thay file
            if z.testzip() is not None:
                raise ValueError("zip hong sau khi to vang")
        os.replace(tmp, path)
        return n
    except Exception:  # noqa: BLE001 - to vang la phu, khong hong file
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return 0


# ------------------------------------------------- Office THAT qua COM (PS)
# Cung mau an toan voi office_pdf: phien Office RIENG an, mo CHI DOC,
# tat macro/hop thoai, ghi PID tien trinh vua tao; het gio chi giet
# dung tien trinh do (PID co tu truoc khong bao gio bi giet).
_PS_WORD_VERIFY = r"""
param([string]$src, [string]$pdf, [string]$pidfile)
$ErrorActionPreference = 'Stop'
$before = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null
function Mark() {
  $after = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $new = @($after | Where-Object { $before -notcontains $_ })
  if ($new.Count -eq 1) { [string]$new[0] | Out-File -Encoding ascii $pidfile }
}
try {
  $app = New-Object -ComObject Word.Application; Mark
  $app.Visible = $false; $app.DisplayAlerts = 0
  try { $app.AutomationSecurity = 3 } catch {}
  $d = $app.Documents.Open($src, $false, $true, $false, 'sd-no-password')
  if ($d -eq $null) { throw 'Word khong mo duoc tep (Documents.Open tra rong)' }
  $hf = 0; $hfChars = 0
  foreach ($sec in $d.Sections) {
    foreach ($kind in 1, 2, 3) {
      try {
        $h = $sec.Headers.Item($kind)
        if ($h.Exists) { $hf++; $hfChars += ($h.Range.Text).Length }
      } catch {}
      try {
        $f = $sec.Footers.Item($kind)
        if ($f.Exists) { $hf++; $hfChars += ($f.Range.Text).Length }
      } catch {}
    }
  }
  $stats = [ordered]@{
    pages = [int]$d.ComputeStatistics(2)
    paragraphs = [int]$d.Paragraphs.Count
    tables = [int]$d.Tables.Count
    inline_shapes = [int]$d.InlineShapes.Count
    shapes = [int]$d.Shapes.Count
    sections = [int]$d.Sections.Count
    header_footer_parts = [int]$hf
    header_footer_chars = [int]$hfChars
    footnotes = [int]$d.Footnotes.Count
    endnotes = [int]$d.Endnotes.Count
    comments = [int]$d.Comments.Count
    words = [int]$d.ComputeStatistics(0)
  }
  if ($pdf) { $d.ExportAsFixedFormat($pdf, 17) }
  $d.Close([ref]0)
  'SD_JSON ' + ($stats | ConvertTo-Json -Compress)
} catch {
  'SD_ERR line=' + $_.InvocationInfo.ScriptLineNumber + ' ' + $_.Exception.GetType().Name + ' ' + $_.Exception.Message
  exit 3
} finally {
  if ($app -ne $null) { try { $app.Quit() } catch {} }
  if ($app -ne $null) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
  # Quit khong du khi mo tep loi: tien trinh Office minh vua tao con
  # song se khoa tep + lam lan kiem tra sau loi oan. Chi giet dung
  # PID da ghi (phien Office co tu truoc khong bao gio bi dung).
  try {
    Start-Sleep -Milliseconds 800
    $own = [int](Get-Content $pidfile -ErrorAction Stop)
    if (Get-Process -Id $own -ErrorAction SilentlyContinue) {
      Stop-Process -Id $own -Force -ErrorAction SilentlyContinue
    }
  } catch {}
}
"""

_PS_EXCEL_VERIFY = r"""
param([string]$src, [string]$pdf, [string]$pidfile)
$ErrorActionPreference = 'Stop'
$before = @(Get-Process -Name EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null
function Mark() {
  $after = @(Get-Process -Name EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $new = @($after | Where-Object { $before -notcontains $_ })
  if ($new.Count -eq 1) { [string]$new[0] | Out-File -Encoding ascii $pidfile }
}
try {
  $app = New-Object -ComObject Excel.Application; Mark
  $app.Visible = $false; $app.DisplayAlerts = $false
  try { $app.AutomationSecurity = 3 } catch {}
  $b = $app.Workbooks.Open($src, 0, $true, [Type]::Missing, 'sd-no-password')
  $names = @(); $formulas = 0; $numbers = 0; $dates = 0; $scanned = 0; $capped = $false
  foreach ($ws in $b.Worksheets) {
    $names += [string]$ws.Name
    $ur = $ws.UsedRange
    if ($ur.Cells.Count -gt 200000) { $capped = $true; continue }
    foreach ($c in $ur.Cells) {
      $scanned++
      if ($c.HasFormula) { $formulas++ }
      elseif ($c.Value2 -is [double] -or $c.Value2 -is [int]) {
        $numbers++
        if ([string]$c.NumberFormat -match 'yyyy|yy|dd') { $dates++ }
      }
    }
  }
  $stats = [ordered]@{
    sheets = @($names)
    formulas = [int]$formulas
    numbers = [int]$numbers
    dates = [int]$dates
    cells_scanned = [int]$scanned
    capped = [bool]$capped
  }
  $b.Close($false)
  'SD_JSON ' + ($stats | ConvertTo-Json -Compress)
} catch {
  'SD_ERR line=' + $_.InvocationInfo.ScriptLineNumber + ' ' + $_.Exception.GetType().Name + ' ' + $_.Exception.Message
  exit 3
} finally {
  if ($app -ne $null) { try { $app.Quit() } catch {} }
  if ($app -ne $null) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
  # Quit khong du khi mo tep loi: tien trinh Office minh vua tao con
  # song se khoa tep + lam lan kiem tra sau loi oan. Chi giet dung
  # PID da ghi (phien Office co tu truoc khong bao gio bi dung).
  try {
    Start-Sleep -Milliseconds 800
    $own = [int](Get-Content $pidfile -ErrorAction Stop)
    if (Get-Process -Id $own -ErrorAction SilentlyContinue) {
      Stop-Process -Id $own -Force -ErrorAction SilentlyContinue
    }
  } catch {}
}
"""


def _com_installed(progid):
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,
                            progid + "\\CLSID"):
            return True
    except OSError:
        return False


def _kill_pid(pid):
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(int(pid))],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=30)
    except Exception:  # noqa: BLE001
        pass


def _com_verify(kind, path, pdf_out=None, timeout=120):
    """Mo file bang Word/Excel THAT (chi doc), tra dict thong ke hoac
    {status: no_office|failed|timeout|unsupported, detail}. Khong
    bao gio raise, khong sua file. Test: bien SACHDICH_TEST_COM_VERIFY
    = script python gia in dong 'SD_JSON {...}' (goi: kind src pdf)."""
    progid = {"word": "Word.Application",
              "excel": "Excel.Application"}.get(kind)
    if progid is None or not os.path.isfile(str(path)):
        return {"status": "unsupported", "detail": "thiếu tệp"}
    fake = os.environ.get("SACHDICH_TEST_COM_VERIFY")
    try:
        if fake:
            r = subprocess.run(
                [sys.executable, fake, kind, os.path.abspath(path),
                 os.path.abspath(pdf_out) if pdf_out else ""],
                capture_output=True, timeout=timeout)
            out = (r.stdout or b"").decode("utf-8", "replace")
            if r.returncode != 0:
                return {"status": "failed",
                        "detail": _short(out, 120)}
        elif sys.platform != "win32" or not _com_installed(progid):
            return {"status": "no_office",
                    "detail": f"máy không có {progid.split('.')[0]}"}
        else:
            work = tempfile.mkdtemp(prefix="sd_verify1692_")
            try:
                ps1 = os.path.join(work, "v.ps1")
                pidf = os.path.join(work, "pid.txt")
                with open(ps1, "w", encoding="utf-8-sig") as fh:
                    fh.write(_PS_WORD_VERIFY if kind == "word"
                             else _PS_EXCEL_VERIFY)
                cmd = ["powershell", "-NoProfile", "-NonInteractive",
                       "-ExecutionPolicy", "Bypass", "-WindowStyle",
                       "Hidden", "-File", ps1, os.path.abspath(path),
                       os.path.abspath(pdf_out) if pdf_out else "",
                       pidf]
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=getattr(
                        subprocess, "CREATE_NO_WINDOW", 0))
                try:
                    raw, _err = proc.communicate(timeout=timeout)
                    rc = proc.returncode
                except subprocess.TimeoutExpired:
                    try:
                        own = open(pidf, encoding="ascii").read().strip()
                    except OSError:
                        own = ""
                    _kill_pid(proc.pid)
                    if own.isdigit():
                        _kill_pid(own)  # CHI phien Office app vua tao
                    try:
                        proc.communicate(timeout=10)
                    except Exception:  # noqa: BLE001
                        pass
                    return {"status": "timeout",
                            "detail": f"quá {timeout} giây"}
                out = (raw or b"").decode("utf-8", "replace")
                if rc != 0:
                    return {"status": "failed",
                            "detail": _short(out, 160)}
            finally:
                import shutil

                shutil.rmtree(work, ignore_errors=True)
        for line in out.splitlines():
            if line.startswith("SD_JSON "):
                stats = json.loads(line[len("SD_JSON "):])
                stats["status"] = "ok"
                if pdf_out:
                    stats["pdf"] = pdf_out if os.path.isfile(pdf_out) \
                        else ""
                return stats
        return {"status": "failed", "detail": _short(out, 160)}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "detail": f"quá {timeout} giây"}
    except Exception as e:  # noqa: BLE001
        return {"status": "failed", "detail": type(e).__name__}


def word_com_verify(path, pdf_out=None, timeout=120):
    """Word that mo (va tuy chon ve PDF) file .docx, chi doc."""
    return _com_verify("word", path, pdf_out, timeout)


def excel_com_verify(path, timeout=120):
    """Excel that mo file .xlsx chi doc, dem sheet/cong thuc/so/ngay."""
    return _com_verify("excel", path, None, timeout)


def compare_word_com(src_stats, dst_stats):
    """Lech cau truc giua 2 lan Word that doc (goc vs dich)."""
    issues = []
    if not src_stats or not dst_stats \
            or src_stats.get("status") != "ok" \
            or dst_stats.get("status") != "ok":
        return issues
    for key, label in (("tables", "bảng"),
                       ("inline_shapes", "hình trong dòng"),
                       ("footnotes", "chú thích dưới trang"),
                       ("endnotes", "chú thích cuối sách"),
                       ("comments", "bình luận"),
                       ("header_footer_parts", "đầu/chân trang")):
        s, d = int(src_stats.get(key) or 0), int(dst_stats.get(key) or 0)
        if d < s:
            issues.append(_issue(
                "word_com_mismatch", f"{label} (Word thật đọc)",
                f"bản gốc {s}, bản dịch {d}"))
    if int(src_stats.get("header_footer_chars") or 0) > 2 \
            and int(dst_stats.get("header_footer_chars") or 0) <= 2:
        issues.append(_issue(
            "word_com_mismatch", "đầu/chân trang (Word thật đọc)",
            "bản gốc có chữ đầu/chân trang, bản dịch gần như trống"))
    return issues


def compare_excel_com(src_stats, dst_stats):
    """Lech sheet/cong thuc giua 2 lan Excel that doc (goc vs dich)."""
    issues = []
    if not src_stats or not dst_stats \
            or src_stats.get("status") != "ok" \
            or dst_stats.get("status") != "ok":
        return issues
    s_names = list(src_stats.get("sheets") or [])
    d_names = list(dst_stats.get("sheets") or [])
    if d_names[:len(s_names)] != s_names:
        issues.append(_issue(
            "excel_com_mismatch", "sheet (Excel thật đọc)",
            f"bản gốc {s_names}, bản dịch {d_names}"))
    if not src_stats.get("capped") and not dst_stats.get("capped"):
        if int(dst_stats.get("formulas") or 0) \
                != int(src_stats.get("formulas") or 0):
            issues.append(_issue(
                "excel_com_mismatch", "công thức (Excel thật đọc)",
                f"bản gốc {src_stats.get('formulas')} công thức, "
                f"bản dịch {dst_stats.get('formulas')}"))
    return issues


# ------------------------------------------------------------- dieu phoi
def verify_office(src_path, dst_path, ext, should_translate=None,
                  com=False, com_pdf=None, timeout=120, apply=True,
                  pure=True):
    """Chay kiem tra 1.6.9.2 Lane A tren cap goc/dich.

    apply=True: to vang dung doan Word/PowerPoint trong dst (tai cho,
    loi thi bo qua). O Excel can vang tra ve trong xlsx_flags dang
    ('i', phan_sheet, dia_chi_o) de office dung co che san co.
    com=True: mo ban dich bang Word/Excel that (va ban goc de doi
    chieu cau truc); com_pdf chi cho Word (ve PDF doc mat).
    Khong bao gio raise, khong chan file ra."""
    ext = (ext or os.path.splitext(str(src_path))[1]).lower()
    result = {"issues": [], "stats": {}, "notes": {},
              "yellowed": 0, "xlsx_flags": set(), "com": None}
    try:
        if not pure:
            issues, stats, n_stats = [], {"readable": True}, {}
        elif ext == ".docx":
            issues, stats = word_issues(src_path, dst_path,
                                        should_translate)
            n_issues, n_stats = notes_issues(src_path, dst_path, ext,
                                             should_translate)
            issues = issues + n_issues
        elif ext == ".xlsx":
            issues, stats = excel_issues(src_path, dst_path)
            n_issues, n_stats = notes_issues(src_path, dst_path, ext,
                                             should_translate)
            issues = issues + n_issues
        else:
            issues, stats = [], {"readable": True}
            n_issues, n_stats = notes_issues(src_path, dst_path, ext,
                                             should_translate)
            issues = issues + n_issues
        result["stats"] = stats
        result["notes"] = n_stats
        for iss in issues:
            if iss.get("severity") == "info":
                continue
            if ext == ".xlsx" and iss.get("cell"):
                # Ghi chu: part la phan ghi chu, o nam o sheet_part.
                part = iss.get("sheet_part") or iss.get("part")
                if part:
                    result["xlsx_flags"].add(("i", part, iss["cell"]))
        if apply and ext in (".docx", ".pptx"):
            targets = []
            for iss in issues:
                if iss.get("severity") == "info":
                    continue
                if iss.get("para_index") is not None and iss.get("part"):
                    targets.append((iss["part"], iss["para_index"]))
                for pi in iss.get("para_indices") or []:
                    if iss.get("part"):
                        targets.append((iss["part"], pi))
            result["yellowed"] = apply_yellow(dst_path, targets)
        if com and ext in (".docx", ".xlsx"):
            kind = "word" if ext == ".docx" else "excel"
            fn = word_com_verify if kind == "word" else excel_com_verify
            d_com = fn(dst_path, com_pdf, timeout) if kind == "word" \
                else fn(dst_path, timeout)
            s_com = fn(src_path, None, timeout) if kind == "word" \
                else fn(src_path, timeout)
            result["com"] = {"src": s_com, "dst": d_com}
            if d_com.get("status") not in ("ok", "no_office"):
                _both = s_com.get("status") not in ("ok", "no_office")
                issues.append(_issue(
                    f"{kind}_com_failed", "bản dịch",
                    f"{'Word' if kind == 'word' else 'Excel'} thật "
                    f"không mở được ({d_com.get('status')}: "
                    f"{d_com.get('detail', '')})"
                    + ("; bản gốc cũng không mở được nên không kết "
                       "luận được lỗi do bản dịch" if _both else ""),
                    severity="info" if _both else "review"))
            issues += (compare_word_com(s_com, d_com)
                       if kind == "word"
                       else compare_excel_com(s_com, d_com))
        result["issues"] = issues
        result["summary_vi"] = summary_vi(issues)
    except Exception as e:  # noqa: BLE001 - kiem tra khong chan file ra
        result["error"] = type(e).__name__
    return result
