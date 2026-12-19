"""1.6.9.1 Lane A - kiem tra bang / cong thuc / chu thich hinh-bang,
ham thuan (khong giao dien, khong mang, khong doan chu: chi gan co
+ liet ke cho soát, khong tu sua ban dich):

1. O bang (table_cell_issues): so trong o goc thieu/doi o o dich,
   hai doan cung chiem mot o, lo trong luoi bang, so dung ca bang
   nhung nam sai o (doi cho nhau), o chua dich / con nguyen tieng Anh.
   Toa do o lay tu truong table_id/row/col neu co, khong thi tu suy
   tu seg_id/seg_key ma hoa o cua catalog Office:
   docx-t{ti}-r{ri}-c{ci}, pptx-s{si}-t{hi}-r{ri}-c{ci},
   xlsx-{sheet}!{coordinate} (vd xlsx-Data!B3 -> hang 3, cot 2).
2. Cong thuc (formula_issues): chu Hy Lap giu nguyen (quy tac user:
   khong phien am thanh alpha/beta...), chi so tren/duoi (unicode,
   x^2, x_2, Ca2+, 10^-3, H2O), placeholder __SD0__/__SDF0__ giu
   du so + dung thu tu, toan tu = + - x : <= >= -> giu du so luong.
3. Chu thich (caption_number_issues): so Figure/Table/Hinh/Bang o
   dau chu thich khop goc-dich, trung so, thieu so trong day, than
   bai dan chieu ma khong co chu thich, chu thich khong ai dan (info).

Quy uoc so (chot o day, test khoa lai):
- Dau thap phan phay/cham nhu nhau: 1,5 = 1.5 (dich sang tieng Viet
  doi dau la dung, khong bao).
- Nhom nghin: 1.000 = 1,000 = 1000; 1.000,5 = 1,000.5 = 1000.5.
  Rieng dang mo ho "1.500"/"1,500" (1 nhom 3 chu so): hieu chinh la
  1500 nhung van chap nhan cach doc thap phan 1.5 khi doi chieu -
  chi bao khi CA HAI cach doc deu khong khop (uu tien khong bao sai;
  doi lai "1.000" dich thanh "1" se khong bi bat o day). "0.125"
  luon la thap phan. Dang nhieu cham khong phai nhom nghin (3.2.1)
  la so muc/phien ban, so khop nguyen van.
- % di kem so la mot phan cua gia tri: 50% khac 50. "50 %" = "50%".
- Ky hieu khoa hoc 10^-3 / 1,5x10^3 / 1.5e-3 quy ve gia tri so.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

KIND_LABELS_VI = {
    "cell_number_mismatch": "ô bảng lệch/thiếu số",
    "cell_duplicate_coord": "hai đoạn cùng chiếm một ô bảng",
    "cell_grid_gap": "lỗ trống trong lưới bảng",
    "cell_value_swapped": "số trong bảng bị đổi chỗ giữa hai ô",
    "cell_value_wrong_cell": "số trong bảng nằm sai ô",
    "cell_untranslated": "ô bảng chưa dịch/còn nguyên gốc",
    "formula_greek": "chữ Hy Lạp trong công thức bị mất/đổi",
    "formula_script": "chỉ số trên/dưới hoặc điện tích bị mất/đổi",
    "formula_placeholder": "ký tự giữ chỗ công thức bị mất/đổi thứ tự",
    "formula_operator": "toán tử trong công thức bị mất/thừa",
    "caption_number_mismatch": "số chú thích hình/bảng lệch bản gốc",
    "caption_duplicate": "trùng số chú thích hình/bảng",
    "caption_sequence_gap": "thiếu số trong dãy chú thích",
    "caption_ref_missing": "thân bài dẫn chiếu hình/bảng không có chú thích",
    "caption_unreferenced": "chú thích không được dẫn chiếu (thông tin)",
}

_PENDING_STATUSES = {"pending", "queued", "waiting", "not_started"}


def _norm_ws(text):
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def _page(seg):
    try:
        return int(seg.get("page") or 0)
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------------ so lieu

_SCI_RE = re.compile(
    r"(?<![\d.,A-Za-z])(\d+(?:[.,]\d+)?)\s*[×xX]\s*10\s*\^\s*([-+]?\d+)"
    r"|(?<![\d.,A-Za-z])10\s*\^\s*([-+]?\d+)"
    r"|(?<![\d.,A-Za-z])(\d+(?:[.,]\d+)?)[eE]([-+]\d+)(?![\d])")
_NUM_RE = re.compile(r"(?<![\d.,])([-+−]?)(\d[\d.,]*\d|\d)(?![\d])")
_UNIT_AFTER_RE = re.compile(
    r"\s*(%|‰|phần\s+trăm|percent\b)", re.IGNORECASE)


def _parse_number_token(raw):
    """Cac cach doc hop le cua 1 token so, cach doc chinh truoc.
    Tra list Decimal (hoac chuoi 'ver:...' cho so muc 3.2.1)."""
    s = raw.strip(".,")
    if "." in s and "," in s:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        s2 = s.replace(thou, "").replace(dec, ".")
        try:
            return [Decimal(s2)]
        except Exception:
            return ["ver:" + s]
    for sep in (".", ","):
        if sep not in s:
            continue
        parts = s.split(sep)
        if len(parts) > 2:
            if 1 <= len(parts[0]) <= 3 and all(
                    len(p) == 3 for p in parts[1:]):
                return [Decimal("".join(parts))]
            return ["ver:" + ".".join(str(int(p)) if p.isdigit() else p
                                      for p in parts)]
        a, b = parts
        if len(b) == 3 and 1 <= len(a) <= 3 and a != "0" \
                and not a.startswith("0"):
            # Mo ho nghin/thap phan: chinh = nghin, phu = thap phan.
            return [Decimal(a + b), Decimal(a + "." + b)]
        return [Decimal(a + "." + b)]
    return [Decimal(s)]


def extract_numbers(text):
    """So trong chu: [{raw, values, unit}] theo thu tu xuat hien.
    unit la '' / '%' / '‰'. Dau '+' truoc so khong tinh (so duong),
    dau '-' dinh lien so la so am (tru khi sau chu so: 5-10 la khoang)."""
    t = unicodedata.normalize("NFC", str(text or ""))
    out = []
    masked = list(t)
    for m in _SCI_RE.finditer(t):
        if m.group(1) is not None:
            mant = Decimal(m.group(1).replace(",", "."))
            val = mant.scaleb(int(m.group(2)))
        elif m.group(3) is not None:
            val = Decimal(1).scaleb(int(m.group(3)))
        else:
            mant = Decimal(m.group(4).replace(",", "."))
            val = mant.scaleb(int(m.group(5)))
        out.append((m.start(), {"raw": m.group(0), "values": [val],
                                "unit": ""}))
        for i in range(m.start(), m.end()):
            masked[i] = " "
    t2 = "".join(masked)
    for m in _NUM_RE.finditer(t2):
        raw = m.group(2)
        values = _parse_number_token(raw)
        if m.group(1) in ("-", "−"):
            values = [-v if isinstance(v, Decimal) else v for v in values]
            raw = "-" + raw
        unit = ""
        um = _UNIT_AFTER_RE.match(t2[m.end():m.end() + 12])
        if um:
            unit = "‰" if um.group(1) == "‰" else "%"
            raw = raw + um.group(1)
        out.append((m.start(), {"raw": raw, "values": values,
                                "unit": unit}))
    out.sort(key=lambda p: p[0])
    return [tok for _pos, tok in out]


def _match_numbers(orig_tokens, trans_tokens):
    """Khop da tap so goc<->dich. Vong 1 khop cach doc chinh, vong 2
    moi cho phep cach doc phu (mo ho nghin/thap phan). Tra
    (thieu_o_dich, thua_o_dich)."""
    used = [False] * len(trans_tokens)
    missing = list(orig_tokens)
    for alt_pass in (False, True):
        rest = []
        for ot in missing:
            found = None
            for i, tt in enumerate(trans_tokens):
                if used[i] or tt["unit"] != ot["unit"]:
                    continue
                if alt_pass:
                    ok = bool(set(ot["values"]) & set(tt["values"]))
                else:
                    ok = ot["values"][0] == tt["values"][0]
                if ok:
                    found = i
                    break
            if found is None:
                rest.append(ot)
            else:
                used[found] = True
        missing = rest
    extra = [tt for i, tt in enumerate(trans_tokens) if not used[i]]
    return missing, extra


def _raws(tokens):
    return ", ".join(t["raw"] for t in tokens)


# ------------------------------------------------------------- toa do o bang

_DOCX_CELL_RE = re.compile(r"docx-t(\d+)-r(\d+)-c(\d+)", re.IGNORECASE)
_PPTX_CELL_RE = re.compile(r"pptx-s(\d+)-t(\d+)-r(\d+)-c(\d+)",
                           re.IGNORECASE)
_XLSX_CELL_RE = re.compile(r"xlsx-([^!:]+)!([A-Za-z]{1,3})(\d+)",
                           re.IGNORECASE)


def _col_letters_to_int(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def parse_cell_seg_id(text):
    """Suy (table_id, row, col, kind) tu seg_id/seg_key ma hoa o
    Office. kind: docx/pptx/xlsx. Khong khop -> None."""
    s = str(text or "")
    m = _PPTX_CELL_RE.search(s)
    if m:
        si, hi, ri, ci = (int(g) for g in m.groups())
        return (f"pptx-s{si}-t{hi}", ri, ci, "pptx")
    m = _DOCX_CELL_RE.search(s)
    if m:
        ti, ri, ci = (int(g) for g in m.groups())
        return (f"docx-t{ti}", ri, ci, "docx")
    m = _XLSX_CELL_RE.search(s)
    if m:
        sheet, letters, ri = m.group(1), m.group(2), int(m.group(3))
        return (f"xlsx-{sheet}", ri, _col_letters_to_int(letters),
                "xlsx")
    return None


def cell_coord(seg):
    """Toa do o cua segment: truong table_id/row/col thang, thieu thi
    bu tu seg_id roi seg_key. Tra dict table_id/row/col/kind/source."""
    table_id = seg.get("table_id") or None
    row = seg.get("row")
    col = seg.get("col")
    row = int(row) if isinstance(row, (int, float)) else None
    col = int(col) if isinstance(col, (int, float)) else None
    kind = None
    source = "field" if (table_id or row is not None
                         or col is not None) else None
    parsed = parse_cell_seg_id(seg.get("seg_id")) \
        or parse_cell_seg_id(seg.get("seg_key"))
    if parsed:
        p_table, p_row, p_col, kind = parsed
        if table_id is None:
            table_id = p_table
        if row is None:
            row = p_row
        if col is None:
            col = p_col
        if source is None:
            source = "seg_id"
    return {"table_id": table_id, "row": row, "col": col,
            "kind": kind, "source": source}


def _is_table_cell(seg):
    if seg.get("role") == "table_cell":
        return True
    if parse_cell_seg_id(seg.get("seg_id")) \
            or parse_cell_seg_id(seg.get("seg_key")):
        return True
    return not seg.get("role") and (
        seg.get("table_id") or seg.get("row") is not None)


def _cell_where(cell):
    if cell["row"] is not None and cell["col"] is not None:
        return f"hàng {cell['row']}, cột {cell['col']}"
    return "ô bảng"


def _long_english(text):
    """Nguyen tieng Anh ro rang (cung nguong english_left cua
    edit_review: >= 4 tu chu cai Latinh tu 3 chu). Nhan ngan nhu
    'CD4', 'Total' giu nguyen khong bao."""
    return len(re.findall(r"[A-Za-z]{3,}", str(text or ""))) >= 4


def table_cell_issues(segments):
    """Kiem tra o bang tu danh muc segment. Chi segment o bang
    (role='table_cell', hoac seg_id ma hoa o, hoac thieu role ma co
    toa do). Tra rows {page, seg_key, table_id, row, col, kind,
    reason_vi, detail} sap theo trang/bang/hang/cot.

    - cell_number_mismatch: so o goc thieu/doi o o dich (so thua chi
      bao khi o goc cung co so - tranh bao cau giai thich them vao).
    - cell_duplicate_coord: cung bang+hang+cot, goc khac nhau (goc
      giong het = o gop lap lai, khong bao).
    - cell_grid_gap: o trong nam giua luoi dac (mat do >= 50%, >= 4
      o; co the do o gop nen chi bao soát). Bang xlsx bo qua: sheet
      thua, o trong la binh thuong, khong phai thieu segment.
    - cell_value_swapped / cell_value_wrong_cell: tong so ca bang
      dung nhung tung o lech -> so nam sai o, neu ro o kia.
    - cell_untranslated: goc co chu ma dich trong, hoac dich trung
      goc dai tieng Anh (tru khi user da sua/duyet giu nguyen).
    Segment dang cho dich (status pending/queued/...) bo qua."""
    cells = []
    for seg in segments or []:
        if not isinstance(seg, dict) or not _is_table_cell(seg):
            continue
        if str(seg.get("status") or "") in _PENDING_STATUSES:
            continue
        coord = cell_coord(seg)
        cells.append({
            "seg": seg, "page": _page(seg),
            "seg_key": seg.get("seg_key") or "",
            "table_id": coord["table_id"], "row": coord["row"],
            "col": coord["col"], "coord_kind": coord["kind"],
            "orig": str(seg.get("orig") or ""),
            "trans": str(seg.get("trans") or ""),
            "missing": [], "extra": [], "orig_tokens": [],
            "untranslated": False,
        })

    issues = []

    def add(cell, kind, reason, detail=""):
        issues.append({
            "page": cell["page"], "seg_key": cell["seg_key"],
            "table_id": cell["table_id"] or "", "row": cell["row"],
            "col": cell["col"], "kind": kind, "reason_vi": reason,
            "detail": detail})

    # (e) chua dich / con nguyen goc + (a) so tung o
    for cell in cells:
        orig_s, trans_s = _norm_ws(cell["orig"]), _norm_ws(cell["trans"])
        seg = cell["seg"]
        kept_by_user = bool(seg.get("edited") or seg.get("reviewed"))
        if orig_s and not trans_s:
            cell["untranslated"] = True
            add(cell, "cell_untranslated",
                f"Ô bảng ({_cell_where(cell)}) có chữ gốc nhưng bản "
                f"dịch trống — chưa dịch hoặc bị mất khi ghi file",
                f"gốc: {orig_s[:120]}")
            continue
        if orig_s and orig_s.casefold() == trans_s.casefold() \
                and _long_english(orig_s) and not kept_by_user:
            cell["untranslated"] = True
            add(cell, "cell_untranslated",
                f"Ô bảng ({_cell_where(cell)}) còn nguyên tiếng Anh "
                f"chưa dịch",
                f"gốc: {orig_s[:120]}")
            continue
        cell["orig_tokens"] = extract_numbers(cell["orig"])
        trans_tokens = extract_numbers(cell["trans"])
        cell["missing"], cell["extra"] = _match_numbers(
            cell["orig_tokens"], trans_tokens)

    # Nhom theo bang: table_id thang, thieu thi theo trang.
    tables = {}
    for cell in cells:
        key = cell["table_id"] or f"page:{cell['page']}"
        tables.setdefault(key, []).append(cell)

    consumed = set()  # id(cell) da bao dang sai-o, khong bao lech so nua
    for key, tcells in tables.items():
        # (b) trung toa do, goc khac nhau
        by_coord = {}
        for cell in tcells:
            if cell["row"] is not None and cell["col"] is not None:
                by_coord.setdefault((cell["row"], cell["col"]),
                                    []).append(cell)
        for (row, col), group in sorted(by_coord.items()):
            if len(group) < 2:
                continue
            first = group[0]
            first_norm = _norm_ws(first["orig"]).casefold()
            for cell in group[1:]:
                if _norm_ws(cell["orig"]).casefold() != first_norm:
                    add(cell, "cell_duplicate_coord",
                        f"Hai đoạn cùng chiếm một ô bảng (hàng {row}, "
                        f"cột {col}) nhưng chữ gốc khác nhau — một "
                        f"trong hai đoạn đặt sai ô",
                        f"đoạn kia: {first['seg_key'] or '?'} "
                        f"gốc: {_norm_ws(first['orig'])[:80]!r}; "
                        f"đoạn này gốc: {_norm_ws(cell['orig'])[:80]!r}")

        # (c) lo trong luoi (tru xlsx thua)
        coords = set(by_coord)
        is_xlsx = any(c["coord_kind"] == "xlsx" for c in tcells)
        if coords and len(coords) >= 4 and not is_xlsx:
            rows = sorted({r for r, _c in coords})
            cols = sorted({c for _r, c in coords})
            area = (rows[-1] - rows[0] + 1) * (cols[-1] - cols[0] + 1)
            if area and len(coords) / area >= 0.5:
                gaps = [(r, c) for r in range(rows[0], rows[-1] + 1)
                        for c in range(cols[0], cols[-1] + 1)
                        if (r, c) not in coords
                        and r in rows and c in cols]
                for row, col in gaps[:50]:
                    near = next((c for c in tcells if c["row"] == row),
                                tcells[0])
                    issues.append({
                        "page": near["page"], "seg_key": "",
                        "table_id": near["table_id"] or "",
                        "row": row, "col": col,
                        "kind": "cell_grid_gap",
                        "reason_vi":
                            f"Lưới bảng thiếu ô ở hàng {row}, cột {col} "
                            f"(hàng và cột đều có ô khác) — đối chiếu "
                            f"bản gốc, có thể do ô gộp hoặc sót một ô",
                        "detail": f"tổng {len(gaps)} ô trống trong lưới"
                        if len(gaps) > 1 else ""})

        # (d) tong so ca bang dung nhung tung o lech -> sai o
        bad = [c for c in tcells if not c["untranslated"]
               and (c["missing"] or c["extra"])]
        if len(bad) >= 2:
            all_missing = [t for c in bad for t in c["missing"]]
            all_extra = [t for c in bad for t in c["extra"]]
            still_missing, still_extra = _match_numbers(
                all_missing, all_extra)
            if all_missing and not still_missing and not still_extra:
                remaining = list(bad)
                # Cap doi cho nhau truc tiep truoc.
                for cell in list(remaining):
                    partner = None
                    for other in remaining:
                        if other is cell:
                            continue
                        m1, e1 = _match_numbers(cell["missing"],
                                                other["extra"])
                        m2, e2 = _match_numbers(other["missing"],
                                                cell["extra"])
                        if not (m1 or e1 or m2 or e2):
                            partner = other
                            break
                    if partner is None:
                        continue
                    add(cell, "cell_value_swapped",
                        f"Số trong ô ({_cell_where(cell)}) bị đổi chỗ "
                        f"với ô ({_cell_where(partner)}) — tổng số cả "
                        f"bảng vẫn đúng nhưng hai ô tráo giá trị",
                        f"ô này gốc {_raws(cell['missing'])} thành "
                        f"{_raws(cell['extra'])}; ô kia "
                        f"({partner['seg_key'] or '?'}) ngược lại")
                    consumed.add(id(cell))
                    consumed.add(id(partner))
                    remaining.remove(cell)
                    if partner in remaining:
                        remaining.remove(partner)
                # Vong xoay 3+ o: bao tung o, chi ro so dang nam o nao.
                for cell in remaining:
                    holders = []
                    for other in bad:
                        if other is cell:
                            continue
                        m, _e = _match_numbers(cell["missing"],
                                               other["extra"])
                        if len(m) < len(cell["missing"]):
                            holders.append(_cell_where(other))
                    add(cell, "cell_value_wrong_cell",
                        f"Số của ô ({_cell_where(cell)}) nằm sai ô — "
                        f"tổng số cả bảng vẫn đúng nhưng giá trị bị "
                        f"dồn sang ô khác",
                        f"gốc {_raws(cell['missing'])} thành "
                        f"{_raws(cell['extra'])}"
                        + (f"; số gốc đang ở: {', '.join(holders)}"
                           if holders else ""))
                    consumed.add(id(cell))

    # (a) lech so tung o con lai
    for cell in cells:
        if cell["untranslated"] or id(cell) in consumed:
            continue
        missing, extra = cell["missing"], cell["extra"]
        if not missing and not (extra and cell["orig_tokens"]):
            continue
        parts = []
        if missing:
            parts.append(f"thiếu/đổi số gốc: {_raws(missing)}")
        if extra:
            parts.append(f"số lạ trong bản dịch: {_raws(extra)}")
        add(cell, "cell_number_mismatch",
            f"Ô bảng ({_cell_where(cell)}) lệch số so với bản gốc — "
            + "; ".join(parts),
            f"gốc: {_norm_ws(cell['orig'])[:100]!r} -> "
            f"dịch: {_norm_ws(cell['trans'])[:100]!r}")

    issues.sort(key=lambda r: (r["page"], str(r["table_id"]),
                               -1 if r["row"] is None else r["row"],
                               -1 if r["col"] is None else r["col"],
                               r["kind"]))
    return issues


# ----------------------------------------------------------------- cong thuc

_GREEK_VARIANTS = {"µ": "μ", "Ω": "Ω", "ϑ": "θ", "ϕ": "φ", "ϖ": "π",
                   "ϱ": "ρ", "ϵ": "ε", "ϰ": "κ", "ς": "σ"}
_GREEK_NAMES = {
    "α": ("alpha", "anpha", "an-pha"), "β": ("beta", "bêta", "bê-ta"),
    "γ": ("gamma", "gama"), "δ": ("delta", "đen-ta", "denta"),
    "ε": ("epsilon",), "ζ": ("zeta",), "η": ("eta",),
    "θ": ("theta", "têta", "tê-ta"), "ι": ("iota",),
    "κ": ("kappa",), "λ": ("lambda", "lamda", "lam-đa"),
    "μ": ("mu", "muy"), "ν": ("nu",), "ξ": ("xi",),
    "ο": ("omicron",), "π": ("pi",), "ρ": ("rho", "rô"),
    "σ": ("sigma", "xích-ma", "xichma"), "τ": ("tau",),
    "υ": ("upsilon",), "φ": ("phi",), "χ": ("chi",),
    "ψ": ("psi",), "ω": ("omega", "ômêga", "ô-mê-ga"),
    "Α": ("alpha", "anpha"), "Β": ("beta", "bêta"),
    "Γ": ("gamma", "gama"), "Δ": ("delta", "đen-ta"),
    "Θ": ("theta", "têta"), "Λ": ("lambda", "lamda"),
    "Π": ("pi",), "Σ": ("sigma", "xích-ma"), "Φ": ("phi",),
    "Ψ": ("psi",), "Ω": ("omega", "ômêga"),
}
_PLACEHOLDER_RE = re.compile(
    r"__\s*(SDF|SD|SX|SY|SZ|SQ|SW|SV|SU)\s*(\d+)\s*__", re.IGNORECASE)
_SUP_MAP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ", "0123456789+-=()ni"))
_SUB_MAP = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
                    "0123456789+-=()aehijklmnoprstuvx"))
_SUP_RUN_RE = re.compile("[" + "".join(_SUP_MAP) + "]+")
_SUB_RUN_RE = re.compile("[" + "".join(_SUB_MAP) + "]+")
_CARET_RE = re.compile(r"\^\s*(\{[^}]{1,12}\}|[-+]?\d+[+-]?|[-+]?[A-Za-z])")
_UNDER_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-zα-ωΑ-Ω0-9])_(\{[^}]{1,12}\}|[-+]?\d+|[A-Za-z])"
    r"(?![a-z0-9])")
_CHARGE_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][A-Za-z]?\d*|[A-Z]{1,3}\d+)([+-])"
    r"(?![A-Za-z0-9])")
_CHEM_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][a-z]?)(\d+)(?=[A-Z])"
    r"|(?<![A-Za-z0-9])([A-Z]{1,3}|[A-Z][a-z])(\d+)(?![A-Za-z0-9])")


def _greek_seq(text):
    out = []
    for ch in unicodedata.normalize("NFC", str(text or "")):
        ch = _GREEK_VARIANTS.get(ch, ch)
        if "α" <= ch <= "ω" or "Α" <= ch <= "Ω":
            out.append(ch)
    return out


def _placeholders(text):
    return [f"__{m.group(1).upper()}{int(m.group(2))}__"
            for m in _PLACEHOLDER_RE.finditer(str(text or ""))]


def _mask_placeholders(text):
    return _PLACEHOLDER_RE.sub(lambda m: " " * len(m.group(0)),
                               str(text or ""))


def _base_before(text, pos):
    i = pos - 1
    while i >= 0 and text[i] == " ":
        i -= 1
    return text[i] if i >= 0 else ""


def _word_before(text, pos):
    i = pos
    while i > 0 and text[i - 1].isalnum():
        i -= 1
    return text[i:pos]


def _script_tokens(text):
    """Chi so tren/duoi + dien tich dang chuan hoa, theo thu tu:
    x² = x^2, H₂O = H2O = H_2O, Ca²⁺ = Ca^2+ = Ca2+, CD4⁺ = CD4+.
    Tra list (loai, goc, noi_dung) loai sup/sub/charge."""
    t = _mask_placeholders(unicodedata.normalize("NFC", str(text or "")))
    cand = []  # (start, uu tien thap thang, end, token)

    for m in _SUP_RUN_RE.finditer(t):
        content = "".join(_SUP_MAP[c] for c in m.group(0))
        word = _word_before(t, m.start())
        cm = re.fullmatch(r"(\d*)([+-])", content)
        if cm and word and (word[0].isupper() or word[-1].isdigit()):
            cand.append((m.start(), 0, m.end(),
                         ("charge", word + cm.group(1), cm.group(2))))
        else:
            cand.append((m.start(), 1, m.end(),
                         ("sup", _base_before(t, m.start()), content)))
    for m in _SUB_RUN_RE.finditer(t):
        content = "".join(_SUB_MAP[c] for c in m.group(0))
        cand.append((m.start(), 1, m.end(),
                     ("sub", _base_before(t, m.start()), content)))
    for m in _CARET_RE.finditer(t):
        content = m.group(1).strip("{}").replace(" ", "")
        word = _word_before(t, m.start())
        cm = re.fullmatch(r"(\d+)([+-])", content)
        if cm and word and word[0].isupper():
            cand.append((m.start(), 0, m.end(),
                         ("charge", word + cm.group(1), cm.group(2))))
        else:
            cand.append((m.start(), 1, m.end(),
                         ("sup", _base_before(t, m.start()), content)))
    for m in _UNDER_RE.finditer(t):
        content = m.group(2).strip("{}")
        cand.append((m.start(), 1, m.end(),
                     ("sub", m.group(1), content)))
    for m in _CHARGE_RE.finditer(t):
        cand.append((m.start(), 0, m.end(),
                     ("charge", m.group(1), m.group(2))))
    for m in _CHEM_RE.finditer(t):
        base = m.group(1) or m.group(3)
        digits = m.group(2) or m.group(4)
        cand.append((m.start(), 2, m.end(), ("sub", base, digits)))
    for m in re.finditer(r"([α-ωΑ-Ω])(\d+)(?![\d])", t):
        cand.append((m.start(), 2, m.end(),
                     ("sub", _GREEK_VARIANTS.get(m.group(1),
                                                 m.group(1)),
                      m.group(2))))

    cand.sort(key=lambda c: (c[0], c[1]))
    out, occupied_until = [], -1
    for start, _prio, end, token in cand:
        if start < occupied_until:
            continue
        out.append(token)
        occupied_until = end
    return out


def _operator_counts(text):
    """Dem toan tu = + - × ÷ ≤ ≥ →. Chi dem trong ngu canh cong
    thuc: '-' giua hai so (ke ca khoang 5–10), 'x - y', 'a+b', 'a + b';
    gach noi tu ghep (well-known), gach ngang van xuoi, dau + cua
    dien tich (Ca2+) va dau so (+5) khong dem. <= >= -> la dang
    tuong duong cua ≤ ≥ →; '3 x 4' tinh la ×."""
    t = _mask_placeholders(unicodedata.normalize("NFC", str(text or "")))
    counts = {op: 0 for op in "=+-×÷≤≥→"}
    counts["≤"] += t.count("≤") + len(re.findall(r"<=", t))
    counts["≥"] += t.count("≥") + len(re.findall(r">=", t))
    counts["→"] += t.count("→") + len(re.findall(r"->", t))
    counts["×"] += t.count("×") + len(
        re.findall(r"(?<=\d)\s*[xX]\s*(?=\d)", t))
    counts["÷"] += t.count("÷")
    counts["="] += len(re.findall(r"(?<![<>!])=(?!=)", t))

    def neighbours(i):
        j = i - 1
        while j >= 0 and t[j] == " ":
            j -= 1
        k = i + 1
        while k < len(t) and t[k] == " ":
            k += 1
        prev = t[j] if j >= 0 else ""
        nxt = t[k] if k < len(t) else ""
        attached_prev = j == i - 1 and bool(prev)
        attached_next = k == i + 1 and bool(nxt)
        return prev, nxt, attached_prev, attached_next, j, k

    for i, ch in enumerate(t):
        if ch == "+":
            prev, nxt, ap, an, _j, _k = neighbours(i)
            if prev and nxt and (prev.isalnum() or prev in ")]+-") \
                    and (nxt.isalnum() or nxt in "([") \
                    and ap == an:
                counts["+"] += 1
        elif ch in "-−–—":
            prev, nxt, ap, an, j, k = neighbours(i)
            if not (prev and nxt):
                continue
            if prev.isdigit() and nxt.isdigit():
                counts["-"] += 1
            elif ch in "-−" and not ap and not an \
                    and (prev.isalnum() or prev in ")]") \
                    and (nxt.isalnum() or nxt in "([") \
                    and not (prev.isalpha() and j >= 1
                             and t[j - 1].isalpha()) \
                    and not (nxt.isalpha() and k + 1 < len(t)
                             and t[k + 1].isalpha()):
                # Chi 'x - y' / 'A - B'; 'word - word' la van xuoi.
                counts["-"] += 1
            elif ch in "-−" and ap and an and len(prev) == 1 \
                    and len(nxt) == 1 and prev.isalpha() \
                    and nxt.isalpha() \
                    and not (i >= 2 and t[i - 2].isalpha()) \
                    and not (i + 2 < len(t) and t[i + 2].isalpha()):
                counts["-"] += 1
    return {op: n for op, n in counts.items() if n}


def _seq_detail(label, orig_seq, trans_seq):
    return (f"{label} gốc: {' '.join(map(str, orig_seq)) or '(không có)'}"
            f" -> dịch: {' '.join(map(str, trans_seq)) or '(không có)'}")


def formula_issues(orig, trans):
    """Kiem tra 1 cap goc/dich. Tra rows {kind, reason_vi, detail}.
    Van xuoi thuong khong cong thuc ca hai ben -> []. Chu Hy Lap bi
    phien am (α -> alpha/anpha) van bao: quy tac giu nguyen Hy Lap.
    Placeholder chi dung khi kiem o giai doan ban dich tho chua
    khoi phuc cong thuc (da khoi phuc thi thieu placeholder la dung)."""
    orig = str(orig or "")
    trans = str(trans or "")
    issues = []

    o_greek, t_greek = _greek_seq(orig), _greek_seq(trans)
    if o_greek != t_greek:
        spelled = []
        low = trans.casefold()
        for ch in o_greek:
            if o_greek.count(ch) > t_greek.count(ch):
                for name in _GREEK_NAMES.get(ch, ()):
                    if re.search(r"(?<![a-zà-ỹ])" + re.escape(name)
                                 + r"(?![a-zà-ỹ])", low):
                        spelled.append(f"{ch} bị phiên âm thành "
                                       f"'{name}'")
                        break
        reordered = sorted(o_greek) == sorted(t_greek)
        reason = ("Chữ Hy Lạp trong công thức bị đổi thứ tự — giữ "
                  "nguyên chữ Hy Lạp đúng vị trí" if reordered else
                  "Chữ Hy Lạp trong công thức bị mất/đổi — quy tắc "
                  "giữ nguyên chữ Hy Lạp, không phiên âm")
        if spelled:
            reason += " (" + "; ".join(spelled) + ")"
        issues.append({"kind": "formula_greek", "reason_vi": reason,
                       "detail": _seq_detail("Hy Lạp", o_greek, t_greek)})

    o_ph, t_ph = _placeholders(orig), _placeholders(trans)
    if o_ph != t_ph:
        reordered = sorted(o_ph) == sorted(t_ph)
        issues.append({
            "kind": "formula_placeholder",
            "reason_vi": ("Ký tự giữ chỗ công thức bị đổi thứ tự — "
                          "công thức sẽ khôi phục sai vị trí"
                          if reordered else
                          "Ký tự giữ chỗ công thức bị mất/thừa — "
                          "công thức có thể mất hoặc không khôi phục "
                          "được"),
            "detail": _seq_detail("Giữ chỗ", o_ph, t_ph)})

    o_script, t_script = _script_tokens(orig), _script_tokens(trans)
    if o_script != t_script:
        def fmt(toks):
            out = []
            for tok in toks:
                if tok[0] == "sup":
                    out.append(f"{tok[1]}^{tok[2]}")
                elif tok[0] == "sub":
                    out.append(f"{tok[1]}_{tok[2]}")
                else:
                    out.append(f"{tok[1]}{tok[2]}")
            return out
        issues.append({
            "kind": "formula_script",
            "reason_vi": "Chỉ số trên/dưới hoặc điện tích trong công "
                         "thức bị mất/đổi (vd H2O, x^2, Ca2+, 10^-3) "
                         "— đối chiếu bản gốc",
            "detail": _seq_detail("Chỉ số", fmt(o_script),
                                  fmt(t_script))})

    o_ops, t_ops = _operator_counts(orig), _operator_counts(trans)
    if o_ops != t_ops:
        diffs = []
        for op in "=+-×÷≤≥→":
            if o_ops.get(op, 0) != t_ops.get(op, 0):
                diffs.append(f"dấu {op}: gốc {o_ops.get(op, 0)}, "
                             f"dịch {t_ops.get(op, 0)}")
        issues.append({
            "kind": "formula_operator",
            "reason_vi": "Toán tử trong công thức bị mất/thừa — "
                         + "; ".join(diffs),
            "detail": "; ".join(diffs)})
    return issues


def formula_issues_segments(segments):
    """formula_issues cho ca danh muc (moi role). Rows them page/
    seg_key (+ table_id/row/col neu segment la o bang)."""
    rows = []
    for seg in segments or []:
        if not isinstance(seg, dict):
            continue
        found = formula_issues(seg.get("orig"), seg.get("trans"))
        if not found:
            continue
        coord = cell_coord(seg)
        for issue in found:
            rows.append({
                "page": _page(seg), "seg_key": seg.get("seg_key") or "",
                "table_id": coord["table_id"] or "",
                "row": coord["row"], "col": coord["col"],
                "kind": issue["kind"], "reason_vi": issue["reason_vi"],
                "detail": issue["detail"]})
    rows.sort(key=lambda r: (r["page"], r["seg_key"], r["kind"]))
    return rows


# ------------------------------------------------------- chu thich hinh/bang

_CAPTION_HEAD_RE = re.compile(
    r"^\s*(Figures?|Figs?\.?|Tables?|Hình|Bảng|Hinh|Bang)\s*\.?\s*"
    r"(\d+(?:\.\d+)*|[IVXLCDM]+)([A-Za-z])?\b\s*([.:)\]])?",
    re.IGNORECASE)
_REF_RE = re.compile(
    r"\b(Figures?|Figs?\.?|Tables?|Hình|Bảng|Hinh|Bang)\s*\.?\s*"
    r"(\d+(?:\.\d+)*|[IVXLCDM]+)([A-Za-z])?\b"
    r"(?:\s*[–—-]\s*(\d+(?:\.\d+)*))?",
    re.IGNORECASE)
_CAPTION_VERBS = {
    "shows", "show", "illustrates", "illustrate", "depicts",
    "presents", "summarizes", "summarises", "lists", "contains",
    "is", "are", "was", "were", "gives", "compares", "describes",
    "cho", "minh", "liệt", "trình", "tóm",
}
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100,
                 "D": 500, "M": 1000}
_KIND_VI = {"figure": "Hình", "table": "Bảng"}


def _roman_to_int(s):
    total, prev = 0, 0
    for ch in reversed(s.upper()):
        val = _ROMAN_VALUES.get(ch, 0)
        total += -val if val < prev else val
        prev = max(prev, val)
    return total


def _caption_kind(word):
    w = word.casefold().rstrip(".")
    if w.startswith(("fig", "hình", "hinh")):
        return "figure"
    return "table"


def _caption_number(token):
    """(kieu, tuple so): '3.02' -> ('arabic', (3, 2)); 'IV' ->
    ('roman', (4,)). Hai kieu danh so la hai day rieng (phan dau
    sach so La Ma khong trung/thieu voi than bai so A-rap)."""
    if token[0].isdigit():
        return ("arabic", tuple(int(p) for p in token.split(".")))
    return ("roman", (_roman_to_int(token),))


def _caption_label(key):
    kind, style, nums = key
    num = ".".join(str(n) for n in nums)
    return f"{_KIND_VI[kind]} {num}"


def parse_caption_head(text):
    """Dau chu thich o dau segment: {kind, style, nums, key, end,
    punct} hoac None. Chi phan tich hinh thuc, chua ket luan day la
    chu thich hay cau dan chieu mo dau bang 'Figure 3.2 shows...'."""
    m = _CAPTION_HEAD_RE.match(unicodedata.normalize(
        "NFC", str(text or "")))
    if not m:
        return None
    kind = _caption_kind(m.group(1))
    style, nums = _caption_number(m.group(2))
    return {"kind": kind, "style": style, "nums": nums,
            "key": (kind, style, nums), "end": m.end(),
            "punct": m.group(4) or "", "raw": m.group(0).strip()}


def _is_caption_segment(seg, head):
    if head is None:
        return False
    if seg.get("role") == "caption":
        return True
    if seg.get("role") in ("toc", "list_of_figures", "header_footer"):
        return False
    orig = _norm_ws(seg.get("orig"))
    if re.search(r"\.{2,}\s*\d+\s*$", orig):
        return False  # muc luc hinh/bang: "... .... 45", khong phai chu thich
    if head["punct"]:
        return True
    rest = orig[head["end"]:].lstrip()
    first = re.split(r"\s+", rest, maxsplit=1)[0].casefold() if rest \
        else ""
    return first not in _CAPTION_VERBS


def _expand_ref_range(kind, style, nums, range_end):
    """'Figures 3.2-3.4' -> 3 khoa. Chi mo rong khi cung tien to
    chuong va khoang <= 20, khong thi chi lay so dau."""
    keys = [(kind, style, nums)]
    if not range_end or style != "arabic":
        return keys
    _s, end_nums = _caption_number(range_end)
    if end_nums[:-1] != nums[:-1] or not (0 < end_nums[-1] - nums[-1]
                                          <= 20):
        return keys
    for n in range(nums[-1] + 1, end_nums[-1] + 1):
        keys.append((kind, style, nums[:-1] + (n,)))
    return keys


def caption_number_issues(segments):
    """Kiem tra so chu thich hinh/bang ca sach. Rows {page, seg_key,
    kind, reason_vi, detail}.

    - caption_number_mismatch: dau chu thich ban dich thieu so, sai
      so hoac sai loai (Figure thanh Bang).
    - caption_duplicate: cung loai+so hai chu thich (muc luc hinh/
      bang khong tinh).
    - caption_sequence_gap: thieu so giua day cung tien to chuong
      (chi khi day >= 3 chu thich va mat do >= 50% - trich doan sach
      thieu nhieu so khong bao loan).
    - caption_ref_missing: than bai (goc) dan chieu Figure/Table so
      X ma ca sach khong co chu thich X (ke ca dang khoang 3.2-3.4,
      chu cai panel 3.2A tinh la 3.2).
    - caption_unreferenced (info): chu thich khong doan nao dan
      chieu; chi bao khi sach co it nhat 1 dan chieu (sach khong
      dan chieu nao thi bao het la nhieu)."""
    segs = [s for s in (segments or []) if isinstance(s, dict)]
    captions = []   # {seg, head}
    for seg in segs:
        head = parse_caption_head(seg.get("orig"))
        if _is_caption_segment(seg, head):
            captions.append({"seg": seg, "head": head})
    caption_keys = {c["head"]["key"] for c in captions}

    issues = []

    def add(seg, kind, reason, detail=""):
        issues.append({"page": _page(seg),
                       "seg_key": seg.get("seg_key") or "",
                       "kind": kind, "reason_vi": reason,
                       "detail": detail})

    # So chu thich goc <-> dich + trung so
    first_by_key = {}
    for cap in captions:
        seg, head = cap["seg"], cap["head"]
        label = _caption_label(head["key"])
        trans_head = parse_caption_head(seg.get("trans"))
        if trans_head is None:
            if _norm_ws(seg.get("trans")):
                add(seg, "caption_number_mismatch",
                    f"Chú thích {label} mất đầu số ở bản dịch — "
                    f"bản dịch không mở đầu bằng '{label}'",
                    f"dịch: {_norm_ws(seg.get('trans'))[:100]!r}")
        elif trans_head["key"] != head["key"]:
            add(seg, "caption_number_mismatch",
                f"Số chú thích lệch bản gốc: gốc {label}, dịch "
                f"{_caption_label(trans_head['key'])}",
                f"gốc: {_norm_ws(seg.get('orig'))[:100]!r}")
        if head["key"] in first_by_key:
            first = first_by_key[head["key"]]
            add(seg, "caption_duplicate",
                f"Trùng số chú thích {label} — đã có một chú thích "
                f"cùng số ở trang {_page(first)}",
                f"đoạn kia: {first.get('seg_key') or '?'}")
        else:
            first_by_key[head["key"]] = seg

    # Thieu so trong day cung tien to chuong
    series = {}
    for cap in captions:
        kind, style, nums = cap["head"]["key"]
        series.setdefault((kind, style, nums[:-1]), {}) \
            .setdefault(nums[-1], cap["seg"])
    for (kind, style, prefix), by_seq in sorted(
            series.items(), key=lambda kv: str(kv[0])):
        seqs = sorted(by_seq)
        if len(seqs) < 3:
            continue
        span = seqs[-1] - seqs[0] + 1
        if len(seqs) / span < 0.5:
            continue
        for n in range(seqs[0], seqs[-1] + 1):
            if n in by_seq:
                continue
            after = by_seq[min(s for s in seqs if s > n)]
            missing_key = (kind, style, prefix + (n,))
            add(after, "caption_sequence_gap",
                f"Thiếu chú thích {_caption_label(missing_key)} "
                f"trong dãy (dãy có "
                f"{', '.join(_caption_label((kind, style, prefix + (s,))) for s in seqs)}) "
                f"— hình/bảng có thể sót chưa dịch hoặc đánh số sai",
                "")

    # Dan chieu trong than bai (goc la chuan)
    caption_seg_ids = {id(c["seg"]) for c in captions}
    referenced = set()
    for seg in segs:
        if seg.get("role") in ("toc", "list_of_figures",
                               "header_footer"):
            continue
        orig = unicodedata.normalize("NFC", str(seg.get("orig") or ""))
        if re.search(r"\.{2,}\s*\d+\s*$", _norm_ws(orig)) \
                and parse_caption_head(orig):
            continue  # muc luc hinh/bang
        own_head = parse_caption_head(orig) \
            if id(seg) in caption_seg_ids else None
        seen_here = set()
        for m in _REF_RE.finditer(orig):
            if own_head and m.start() < own_head["end"]:
                continue  # dau chu thich cua chinh no
            kind = _caption_kind(m.group(1))
            style, nums = _caption_number(m.group(2))
            for key in _expand_ref_range(kind, style, nums,
                                         m.group(4)):
                if own_head and key == own_head["key"]:
                    continue
                referenced.add(key)
                if key not in caption_keys and key not in seen_here:
                    seen_here.add(key)
                    add(seg, "caption_ref_missing",
                        f"Thân bài dẫn chiếu "
                        f"{_caption_label(key)} nhưng cả sách không "
                        f"có chú thích {_caption_label(key)} — "
                        f"hình/bảng có thể sót hoặc số dẫn chiếu sai",
                        f"gốc: {_norm_ws(orig)[:120]!r}")

    # Chu thich khong ai dan (info)
    if referenced:
        reported = set()
        for cap in captions:
            key = cap["head"]["key"]
            if key not in referenced and key not in reported:
                reported.add(key)
                add(cap["seg"], "caption_unreferenced",
                    f"Chú thích {_caption_label(key)} không được "
                    f"đoạn nào dẫn chiếu (thông tin — có thể thân "
                    f"bài dẫn chiếu bằng cách khác)",
                    "")

    issues.sort(key=lambda r: (r["page"], r["seg_key"], r["kind"]))
    return issues


# ------------------------------------------------------------------ tong ket

def summary_counts(issues):
    """Dem loi theo kind: {kind: so luong}."""
    counts = {}
    for issue in issues or []:
        kind = issue.get("kind") or "?"
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def summary_vi(issues):
    """Dong tong ket tieng Viet dem theo kind, nhieu nhat truoc."""
    counts = summary_counts(issues)
    if not counts:
        return ("Không phát hiện lỗi bảng/công thức/chú thích "
                "hình-bảng.")
    parts = [f"{n} {KIND_LABELS_VI.get(kind, kind)}"
             for kind, n in sorted(counts.items(),
                                   key=lambda kv: (-kv[1], kv[0]))]
    return (f"Phát hiện {sum(counts.values())} chỗ cần soát "
            f"bảng/công thức/chú thích: " + " · ".join(parts) + ".")


def collect_issues(segments):
    """Ca ba nhom kiem tra tren cung danh muc segment (bang + cong
    thuc + chu thich), giu nguyen thu tu nhom."""
    return (table_cell_issues(segments)
            + formula_issues_segments(segments)
            + caption_number_issues(segments))
