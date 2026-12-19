"""1.6.9.5 Lane B - cấu trúc nối trang/hộp kiến thức (đúng + nhanh,
0 lượt Google/Lens thêm): hàm thuần trên segment/catalog dict đã có,
không giao diện, không mạng, không đoán chữ, không tự sửa bản dịch
— chỉ nối logic để lấy ngữ cảnh/kiểm tra + gắn cờ vàng kèm lý do
tiếng Việt + trang/ô/đoạn cho danh sách soát:

1. Bảng nối trang (table continuation): bảng bị cắt qua ranh giới
   trang được nhận khi trang kề nhau và có bằng chứng chắc: chú
   thích ghi "continued/tiếp theo", cùng số bảng, cùng mã bảng,
   hoặc hàng tiêu đề lặp nguyên văn + cùng số cột/độ rộng cột +
   bảng trước chạm cuối trang/bảng sau ở đầu trang. Hai bảng riêng
   giống hệt cột/tiêu đề nhưng khác số bảng, không ghi tiếp theo
   thì KHÔNG nối (tránh nối oan). Nối xong: tiêu đề lặp bị loại
   khỏi hàng dữ liệu khi ghép ngữ cảnh dịch/kiểm tra; kiểm tra
   tiêu đề lặp có nguyên văn gốc không, bản dịch tiêu đề hai trang
   có nhất quán không, hàng ở ranh giới có mất (số thứ tự nhảy
   cóc) / trùng (hàng cuối trang trước = hàng đầu trang sau)
   không, hàng thiếu/thừa ô so với số cột không.
2. Chú thích cuối trang nối trang/cột (footnote continuation):
   phần chú thích không mang dấu, ở trang/cột sau, được nối vào
   chú thích trước theo thứ tự đọc (trang -> cột -> thứ tự/vị trí)
   khi ghi rõ nối tiếp, hoặc chú thích trước chưa kết câu, hoặc
   phần sau bắt đầu bằng chữ thường. Dấu trong thân bài đối chiếu
   với chú thích cùng trang (chú thích hay đánh số lại mỗi trang;
   endnote thì đối chiếu cả cuốn): dấu mồ côi / chú thích mồ côi
   / phần nối không gắn được vào đâu đều liệt kê.
3. Hộp kiến thức/thanh bên (knowledge box/sidebar): vùng có khung/
   nền (border/background/shade/panel) + tiêu đề trong catalog;
   đoạn nằm trong vùng phải được phân loại là nội dung thân bài
   dịch tại chỗ, không bị bỏ như trang trí/đầu-chân trang; thứ tự
   tiêu đề -> thân hộp được giữ; chữ trong hộp không có đoạn tương
   ứng hoặc chưa dịch (mà chưa vàng sẵn) bị gắn cờ.

Segment đã sửa tay/đã duyệt: quyết định của người dùng thắng, bỏ
qua kiểm tra bản dịch của đoạn đó. Chỗ đã vàng sẵn (kept_original
...) không báo trùng ở đây.
"""
from __future__ import annotations

import re
import unicodedata

KIND_LABELS_VI = {
    "table_header_mismatch": "tiêu đề bảng lặp ở trang sau lệch gốc",
    "table_header_trans_inconsistent":
        "tiêu đề bảng lặp dịch không nhất quán giữa hai trang",
    "table_header_untranslated": "tiêu đề bảng lặp chưa được dịch",
    "table_row_duplicated": "hàng bảng trùng ở ranh giới trang",
    "table_row_lost": "nghi mất hàng bảng ở ranh giới trang",
    "table_row_cells": "hàng bảng thiếu/thừa ô so với số cột",
    "table_caption_mismatch": "chú thích bảng tiếp theo lệch số bảng",
    "table_continuation_orphan":
        "bảng ghi tiếp theo nhưng không thấy phần trước",
    "footnote_marker_orphan": "dấu chú thích trong thân bài không có chú thích",
    "footnote_orphan": "chú thích không có dấu trong thân bài",
    "footnote_continuation_orphan":
        "phần chú thích nối tiếp không gắn được vào chú thích nào",
    "footnote_untranslated": "chú thích chưa được dịch",
    "box_text_dropped": "chữ trong hộp kiến thức bị phân loại bỏ qua",
    "box_text_missed": "chữ trong hộp kiến thức không có đoạn dịch",
    "box_text_untranslated": "chữ trong hộp kiến thức chưa được dịch",
    "box_order": "thứ tự tiêu đề/thân hộp kiến thức bị đảo",
}

# Bằng chứng dọn giao diện 1.6.9.5 lane B: không thêm điều khiển.
# Ba kiểm tra này cùng một việc "liệt kê chỗ cần soát, bấm nhảy tới
# trang/đoạn" với mục Danh sách sẵn có trong trình sửa; thêm mục
# riêng là trùng đường (số nhóm/mục giữ nguyên, đo ở cổng PC).
DECLUTTER_1695B = [
    {"where": "Trình sửa > Danh sách",
     "removed": "(không bỏ mục nào, không thêm mục nào)",
     "merged_into": "mục liệt kê chỗ cần soát sẵn có (cùng hộp "
                    "thoại, thêm 3 nhóm dòng bảng nối trang/chú "
                    "thích/hộp kiến thức)",
     "evidence": "cùng thao tác soát + nhảy tới trang/đoạn như các "
                 "kiểm tra 1.6.9.4; nút riêng không thêm đường nào"},
]

_YELLOW_STATUSES = {"yellow", "kept_original", "near_match",
                    "not_fit", "number_mismatch"}
_PENDING_STATUSES = {"pending", "queued", "waiting", "not_started"}


def _norm(text):
    return " ".join(
        unicodedata.normalize("NFC", str(text or "")).split())


def _key(text):
    return _norm(text).casefold().strip(" .;:|")


def _page(item):
    try:
        return int(item.get("page") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _orig(seg):
    return _norm(seg.get("orig") or seg.get("text")
                 or seg.get("orig_text") or "")


def _trans(seg):
    return _norm(seg.get("trans") or seg.get("trans_text")
                 or seg.get("translation") or "")


def _seg_key(seg):
    return str(seg.get("seg_key") or seg.get("seg_id")
               or seg.get("id") or "")


def _role(seg):
    return str(seg.get("role") or seg.get("kind") or "").lower()


def _bbox(item):
    bb = item.get("bbox") or item.get("rect")
    if isinstance(bb, (list, tuple)) and len(bb) >= 4:
        try:
            return [float(bb[0]), float(bb[1]),
                    float(bb[2]), float(bb[3])]
        except (TypeError, ValueError):
            return None
    return None


def _order_key(seg):
    bb = _bbox(seg) or [0.0, 0.0, 0.0, 0.0]
    try:
        column = int(seg.get("column", seg.get("col_idx", 0)) or 0)
    except (TypeError, ValueError):
        column = 0
    order = seg.get("order")
    try:
        order = float(order) if order is not None else bb[1]
    except (TypeError, ValueError):
        order = bb[1]
    return (_page(seg), column, order, bb[1], bb[0])


def _user_decided(seg):
    return bool(seg.get("edited") or seg.get("reviewed")
                or str(seg.get("status") or "") in
                ("edited", "reviewed"))


def _already_yellow(seg):
    return str(seg.get("status") or "") in _YELLOW_STATUSES


def _issue(page, seg_key, kind, reason, detail="", cell=""):
    return {"page": int(page or 0), "seg_key": seg_key or "",
            "cell": cell, "kind": kind, "reason_vi": reason,
            "detail": detail, "severity": "yellow", "yellow": True}


def _catalog_parts(segments, catalog):
    """(segments, tables, boxes) từ list segment và/hoặc catalog
    dict {segments, tables, boxes/regions/sidebars}."""
    segs = list(segments or [])
    tables, boxes = [], []
    if isinstance(catalog, dict):
        segs = segs or list(catalog.get("segments") or [])
        tables = list(catalog.get("tables") or [])
        for name in ("boxes", "regions", "sidebars",
                     "knowledge_boxes"):
            boxes.extend(catalog.get(name) or [])
    return [s for s in segs if isinstance(s, dict)], \
        [t for t in tables if isinstance(t, dict)], \
        [b for b in boxes if isinstance(b, dict)]


# ------------------------------------------------- (1) bảng nối trang

_CONTINUED_RE = re.compile(
    r"\(\s*(?:continued|cont\.?|tiếp theo|tiếp)\s*\)"
    r"|\bcontinued\b|\btiếp theo\b", re.IGNORECASE)
_CAPTION_NUM_RE = re.compile(
    r"(?:table|bảng|tab\.?)\s*([0-9]+(?:[.\-][0-9]+)*)",
    re.IGNORECASE)


def _caption_info(caption):
    text = _norm(caption)
    m = _CAPTION_NUM_RE.search(text)
    return {"text": text, "number": m.group(1) if m else "",
            "continued": bool(_CONTINUED_RE.search(text))}


def _cell_pair(cell):
    """Ô bảng -> (gốc, dịch, seg_key). Ô có thể là chuỗi, dict
    segment, hoặc dict {orig/text, trans}."""
    if isinstance(cell, dict):
        return _orig(cell), _trans(cell), _seg_key(cell)
    return _norm(cell), "", ""


def _table_from_catalog(tbl, idx):
    rows_raw = tbl.get("rows") or []
    rows = [[_cell_pair(c) for c in row] for row in rows_raw
            if isinstance(row, (list, tuple))]
    header_raw = tbl.get("header") or tbl.get("header_row")
    header = None
    if header_raw:
        header = [_cell_pair(c) for c in header_raw]
    elif rows and (tbl.get("has_header") or tbl.get("header_repeat")
                   or tbl.get("is_header_row")):
        header, rows = rows[0], rows[1:]
    ncols = tbl.get("ncols") or tbl.get("cols")
    if not ncols:
        ncols = max([len(header or [])]
                    + [len(r) for r in rows] + [0])
    widths = tbl.get("widths") or tbl.get("col_widths") or []
    try:
        widths = [float(w) for w in widths]
    except (TypeError, ValueError):
        widths = []
    caption = tbl.get("caption") or tbl.get("title") or ""
    if isinstance(caption, dict):
        caption = _orig(caption)
    return {"table_id": str(tbl.get("table_id") or tbl.get("id")
                            or f"tbl{idx}"),
            "page": _page(tbl), "bbox": _bbox(tbl),
            "page_height": tbl.get("page_height")
            or tbl.get("page_h"),
            "ncols": int(ncols), "widths": widths,
            "caption": _caption_info(caption),
            "header": header, "rows": rows,
            "continues_from": tbl.get("continues_from")
            or tbl.get("continuation_of"),
            "explicit_continuation": bool(
                tbl.get("continued") or tbl.get("is_continuation"))}


def _tables_from_segments(segs):
    """Dựng bảng từ segment ô bảng (role table_cell/in_table hoặc
    có table_id + row/col). Chú thích lấy từ segment caption cùng
    table_id hoặc caption ghi trên ô."""
    groups, captions = {}, {}
    for seg in segs:
        tid = seg.get("table_id")
        if _role(seg) in ("caption", "table_caption") and tid:
            captions[str(tid)] = seg
        is_cell = _role(seg) in ("table_cell", "in_table", "cell") \
            or (tid and ("row" in seg or "r0" in seg)
                and ("col" in seg or "c0" in seg))
        if not is_cell:
            continue
        key = str(tid or f"page{_page(seg)}")
        groups.setdefault(key, []).append(seg)
    tables = []
    for idx, (tid, cells) in enumerate(sorted(groups.items())):
        cells.sort(key=lambda s: (int(s.get("row", s.get("r0", 0))
                                      or 0),
                                  int(s.get("col", s.get("c0", 0))
                                      or 0)))
        by_row = {}
        for seg in cells:
            r = int(seg.get("row", seg.get("r0", 0)) or 0)
            by_row.setdefault(r, []).append(seg)
        row_nums = sorted(by_row)
        rows, header = [], None
        for r in row_nums:
            row = [(_orig(s), _trans(s), _seg_key(s))
                   for s in by_row[r]]
            if header is None and any(
                    s.get("is_header") or s.get("header")
                    or _role(s) == "table_header"
                    for s in by_row[r]):
                header = row
            else:
                rows.append(row)
        cap_seg = captions.get(tid)
        caption = _orig(cap_seg) if cap_seg else \
            next((str(s.get("caption") or "") for s in cells
                  if s.get("caption")), "")
        widths = next((s.get("widths") or s.get("col_widths")
                       for s in cells
                       if s.get("widths") or s.get("col_widths")),
                      []) or []
        try:
            widths = [float(w) for w in widths]
        except (TypeError, ValueError):
            widths = []
        bbs = [b for b in (_bbox(s) for s in cells) if b]
        bbox = ([min(b[0] for b in bbs), min(b[1] for b in bbs),
                 max(b[2] for b in bbs), max(b[3] for b in bbs)]
                if bbs else None)
        tables.append({
            "table_id": tid,
            "page": _page(cells[0]), "bbox": bbox,
            "page_height": next(
                (s.get("page_height") or s.get("page_h")
                 for s in cells
                 if s.get("page_height") or s.get("page_h")), None),
            "ncols": max([len(header or [])]
                         + [len(r) for r in rows] + [0]),
            "widths": widths, "caption": _caption_info(caption),
            "header": header, "rows": rows,
            "continues_from": next(
                (s.get("continues_from") for s in cells
                 if s.get("continues_from")), None),
            "explicit_continuation": any(
                s.get("continued") or s.get("is_continuation")
                for s in cells)})
    tables.sort(key=lambda t: (t["page"],
                               (t["bbox"] or [0, 0])[1]))
    return tables


def _widths_match(a, b):
    if not a or not b or len(a) != len(b):
        return False
    total_a, total_b = sum(a), sum(b)
    if total_a <= 0 or total_b <= 0:
        return False
    return all(abs(x / total_a - y / total_b) <= 0.04
               for x, y in zip(a, b))


def _header_orig_key(header):
    return [_key(c[0]) for c in header or []]


def _at_page_edge(prev, nxt):
    """Bảng trước chạm cuối trang + bảng sau ở đầu trang kế
    (theo bbox/page_height; thiếu số liệu thì không kết luận)."""
    def frac(tbl, edge):
        bb, height = tbl.get("bbox"), tbl.get("page_height")
        if not bb or not height:
            return None
        try:
            return bb[edge] / float(height)
        except (TypeError, ValueError, ZeroDivisionError):
            return None
    bottom, top = frac(prev, 3), frac(nxt, 1)
    return bottom is not None and top is not None \
        and bottom >= 0.72 and top <= 0.28


def _continuation_evidence(prev, nxt):
    """Lý do nối hai bảng trang kề, hoặc '' nếu không đủ chắc."""
    if nxt["page"] != prev["page"] + 1:
        return ""
    if prev["ncols"] and nxt["ncols"] \
            and prev["ncols"] != nxt["ncols"]:
        return ""
    cap_p, cap_n = prev["caption"], nxt["caption"]
    if cap_p["number"] and cap_n["number"] \
            and cap_p["number"] != cap_n["number"]:
        return ""          # hai bảng riêng, dù cột/tiêu đề giống
    if nxt["continues_from"] \
            and str(nxt["continues_from"]) == prev["table_id"]:
        return "ghi rõ nối tiếp bảng trước"
    if nxt["explicit_continuation"] or cap_n["continued"]:
        return "chú thích ghi tiếp theo (continued)"
    if cap_p["number"] and cap_p["number"] == cap_n["number"]:
        return "cùng số bảng ở trang kề"
    same_header = prev["header"] and nxt["header"] \
        and _header_orig_key(prev["header"]) \
        == _header_orig_key(nxt["header"])
    if same_header and _widths_match(prev["widths"], nxt["widths"]) \
            and _at_page_edge(prev, nxt):
        return "tiêu đề lặp nguyên văn + cùng độ rộng cột + " \
               "bảng cắt ở ranh giới trang"
    return ""


def _row_text(row, which=0):
    return " | ".join(c[which] for c in row)


def _row_number(row):
    if not row:
        return None
    m = re.fullmatch(r"\(?(\d{1,4})\)?[.)]?", row[0][0].strip())
    return int(m.group(1)) if m else None


def _table_group_issues(parts):
    """Kiểm tra một nhóm bảng đã nối (parts theo thứ tự trang)."""
    issues = []
    first = parts[0]
    for prev, nxt in zip(parts, parts[1:]):
        # Tiêu đề lặp: nguyên văn gốc + dịch nhất quán.
        if prev["header"] and nxt["header"]:
            for c, (cell_p, cell_n) in enumerate(
                    zip(prev["header"], nxt["header"])):
                if _key(cell_p[0]) != _key(cell_n[0]):
                    issues.append(_issue(
                        nxt["page"], cell_n[2],
                        "table_header_mismatch",
                        f"Tiêu đề bảng lặp trang {nxt['page']} cột "
                        f"{c + 1} lệch trang {prev['page']}: "
                        f"“{cell_n[0]}” ≠ “{cell_p[0]}” — đối chiếu "
                        "bản gốc, nghi OCR/dịch lệch tiêu đề",
                        cell=f"hàng tiêu đề, cột {c + 1}"))
                elif cell_p[1] and cell_n[1] \
                        and _key(cell_p[1]) != _key(cell_n[1]):
                    issues.append(_issue(
                        nxt["page"], cell_n[2],
                        "table_header_trans_inconsistent",
                        f"Tiêu đề bảng “{cell_p[0]}” dịch không nhất "
                        f"quán: trang {prev['page']} là "
                        f"“{cell_p[1]}”, trang {nxt['page']} là "
                        f"“{cell_n[1]}” — thống nhất một cách dịch",
                        cell=f"hàng tiêu đề, cột {c + 1}"))
        elif first["header"] and not nxt["header"]:
            issues.append(_issue(
                nxt["page"], "", "table_header_mismatch",
                f"Bảng nối sang trang {nxt['page']} nhưng không "
                "thấy hàng tiêu đề lặp — nghi mất tiêu đề ở "
                "ranh giới trang"))
        # Hàng ranh giới: trùng / mất (số thứ tự nhảy cóc).
        if prev["rows"] and nxt["rows"]:
            last, head = prev["rows"][-1], nxt["rows"][0]
            last_key = [_key(c[0]) for c in last]
            head_key = [_key(c[0]) for c in head]
            trivial = all(len(k) <= 3 for k in last_key)
            if last_key == head_key and not trivial \
                    and len(last_key) >= 2:
                issues.append(_issue(
                    nxt["page"], head[0][2],
                    "table_row_duplicated",
                    f"Hàng đầu bảng trang {nxt['page']} trùng nguyên "
                    f"văn hàng cuối trang {prev['page']}: "
                    f"“{_row_text(head)[:90]}” — nghi trùng hàng ở "
                    "ranh giới trang",
                    cell="hàng dữ liệu 1"))
            else:
                nums = [_row_number(r) for r in prev["rows"]]
                nums = [n for n in nums if n is not None]
                head_num = _row_number(head)
                if len(nums) >= 2 and head_num is not None \
                        and nums == list(range(nums[0],
                                               nums[0] + len(nums))) \
                        and head_num != nums[-1] + 1:
                    kind = ("table_row_duplicated"
                            if head_num <= nums[-1]
                            else "table_row_lost")
                    issues.append(_issue(
                        nxt["page"], head[0][2], kind,
                        f"Số thứ tự hàng bảng nhảy từ {nums[-1]} "
                        f"(trang {prev['page']}) sang {head_num} "
                        f"(trang {nxt['page']}) — nghi "
                        + ("trùng hàng" if kind.endswith("duplicated")
                           else "mất hàng")
                        + " ở ranh giới trang",
                        cell="hàng dữ liệu 1, cột 1"))
    # Hàng thiếu/thừa ô + tiêu đề chưa dịch (mọi phần của nhóm).
    for tbl in parts:
        for r, row in enumerate(tbl["rows"]):
            if tbl["ncols"] and len(row) != tbl["ncols"]:
                issues.append(_issue(
                    tbl["page"], row[0][2] if row else "",
                    "table_row_cells",
                    f"Hàng {r + 1} của bảng trang {tbl['page']} có "
                    f"{len(row)} ô, bảng có {tbl['ncols']} cột — "
                    "nghi mất/thừa ô khi cắt trang",
                    cell=f"hàng dữ liệu {r + 1}"))
        for c, cell in enumerate(tbl["header"] or []):
            orig, trans = cell[0], cell[1]
            if orig and trans and _key(orig) == _key(trans) \
                    and re.search(r"[A-Za-zÀ-ỹ]{4,}", orig) \
                    and not orig.isupper():
                issues.append(_issue(
                    tbl["page"], cell[2],
                    "table_header_untranslated",
                    f"Tiêu đề bảng “{orig}” trang {tbl['page']} còn "
                    "nguyên văn chưa dịch",
                    cell=f"hàng tiêu đề, cột {c + 1}"))
    return issues


def detect_table_continuations(segments=None, catalog=None):
    """Nhóm bảng nối trang: [{pages, table_ids, evidence, header,
    rows (đã bỏ tiêu đề lặp), context_orig, context_trans,
    issues}]. Bảng đơn lẻ không nối cũng trả về nhóm 1 phần để
    kiểm tra hàng/tiêu đề, evidence=''."""
    segs, cat_tables, _boxes = _catalog_parts(segments, catalog)
    tables = [_table_from_catalog(t, i)
              for i, t in enumerate(cat_tables)] \
        or _tables_from_segments(segs)
    tables.sort(key=lambda t: (t["page"], (t["bbox"] or [0, 0])[1]))
    groups, used = [], [False] * len(tables)
    for i, tbl in enumerate(tables):
        if used[i]:
            continue
        parts, evidence = [tbl], []
        used[i] = True
        # Nối dây chuyền: bảng 3 trang nối từng cặp kề nhau.
        changed = True
        while changed:
            changed = False
            for j, cand in enumerate(tables):
                if cand["page"] > parts[-1]["page"] + 1:
                    break          # đã sắp theo trang: hết trang kề
                if used[j]:
                    continue
                why = _continuation_evidence(parts[-1], cand)
                if why:
                    parts.append(cand)
                    evidence.append(why)
                    used[j] = True
                    changed = True
                    break
        header = next((p["header"] for p in parts if p["header"]),
                      None)
        rows = [row for p in parts for row in p["rows"]]
        issues = _table_group_issues(parts)
        if len(parts) == 1:
            cap = tbl["caption"]
            if cap["continued"] or tbl["explicit_continuation"] \
                    or tbl["continues_from"]:
                issues.append(_issue(
                    tbl["page"], "", "table_continuation_orphan",
                    f"Bảng trang {tbl['page']} ghi tiếp theo"
                    + (f" (Bảng {cap['number']})" if cap["number"]
                       else "")
                    + " nhưng không thấy phần bảng ở trang trước "
                      "— nghi mất trang/phần bảng trước"))
        groups.append({
            "pages": [p["page"] for p in parts],
            "table_ids": [p["table_id"] for p in parts],
            "evidence": evidence,
            "continued": len(parts) > 1,
            "ncols": parts[0]["ncols"],
            "header": header, "rows": rows,
            "context_orig": "\n".join(
                ([_row_text(header)] if header else [])
                + [_row_text(r) for r in rows]),
            "context_trans": "\n".join(
                ([_row_text(header, 1)] if header else [])
                + [_row_text(r, 1) for r in rows]),
            "issues": issues})
    return groups


def table_continuation_issues(segments=None, catalog=None):
    rows = [issue for group in
            detect_table_continuations(segments, catalog)
            for issue in group["issues"]]
    rows.sort(key=lambda r: (r["page"], r["kind"], r["seg_key"]))
    return rows


# ------------------------------------------------- (2) chú thích nối

_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_SUPER_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_CARET_RE = re.compile(r"\^(\d{1,3})\b")
_SYMBOL_RE = re.compile(r"(?<=[\w.,;:!?)\]])([*†‡§¶])(?=[\s.,;:!?)\]]|$)")
_FOOTNOTE_LEAD_RE = re.compile(
    r"^\s*(?:\[\s*(\d{1,3})\s*\]|(\d{1,3})[.)]\s+|"
    r"([⁰¹²³⁴⁵⁶⁷⁸⁹]+)\s*|([*†‡§¶])\s+|(\d{1,3})\s+(?=[A-ZÀ-Ỹ]))")


def _marker_norm(marker):
    text = str(marker or "").strip().strip("[]()")
    return text.translate(_SUPERSCRIPT)


def body_markers(seg):
    """Dấu chú thích trong thân bài: trường markers tường minh
    thắng; nếu không, chỉ lấy dấu chắc chắn (số mũ trên, ^n,
    *†‡§¶ dính sau chữ/dấu câu) — không lấy [1] kiểu trích dẫn."""
    explicit = seg.get("footnote_markers") or seg.get("markers")
    if explicit:
        return [_marker_norm(m) for m in explicit
                if _marker_norm(m)]
    text = _orig(seg)
    found = [m.group(0).translate(_SUPERSCRIPT)
             for m in _SUPER_RE.finditer(text)]
    found += [m.group(1) for m in _CARET_RE.finditer(text)]
    found += [m.group(1) for m in _SYMBOL_RE.finditer(text)]
    return found


def _footnote_marker(seg):
    explicit = seg.get("marker") or seg.get("footnote_marker") \
        or seg.get("note_marker")
    if explicit:
        return _marker_norm(explicit), _orig(seg)
    m = _FOOTNOTE_LEAD_RE.match(_orig(seg))
    if not m:
        return "", _orig(seg)
    marker = next(g for g in m.groups() if g)
    return _marker_norm(marker), _orig(seg)[m.end():].strip()


def _is_footnote(seg):
    return _role(seg) in ("footnote", "endnote", "note",
                          "table_note", "figure_note") \
        or bool(seg.get("is_footnote"))


def _join_text(parts):
    out = ""
    for part in parts:
        part = _norm(part)
        if not part:
            continue
        if out.endswith("-") and part[:1].islower():
            out = out[:-1] + part          # nối từ bị cắt gạch nối
        elif out:
            out += " " + part
        else:
            out = part
    return out


def join_footnotes(segments=None, catalog=None):
    """Nối chú thích theo thứ tự đọc + đối chiếu dấu thân bài.

    Trả {footnotes: [{marker, pages, seg_keys, orig, trans}],
    issues: [...]}. Phần không dấu ở trang/cột sau nối vào chú
    thích gần nhất trước đó khi ghi rõ nối tiếp, chú thích trước
    chưa kết câu, hoặc phần sau bắt đầu chữ thường; không gắn
    được thì gắn cờ, không đoán."""
    segs, _tables, _boxes = _catalog_parts(segments, catalog)
    ordered = sorted(segs, key=_order_key)
    notes = [s for s in ordered if _is_footnote(s)]
    body = [s for s in ordered if not _is_footnote(s)
            and _role(s) not in ("header_footer", "caption",
                                 "table_caption", "table_cell",
                                 "in_table")]
    # Dấu thân bài theo trang (endnote: cả cuốn).
    body_by_page, body_all = {}, []
    for seg in body:
        for marker in body_markers(seg):
            body_by_page.setdefault(_page(seg), []).append(
                (marker, seg))
            body_all.append((marker, seg))

    groups, issues, last = [], [], None
    for seg in notes:
        marker, text = _footnote_marker(seg)
        explicit_cont = bool(seg.get("continuation")
                             or seg.get("continues")
                             or seg.get("continuation_of"))
        if marker and not explicit_cont:
            trans_text = _trans(seg)
            lead = _FOOTNOTE_LEAD_RE.match(trans_text)
            if lead and _marker_norm(
                    next(g for g in lead.groups() if g)) == marker:
                trans_text = trans_text[lead.end():].strip()
            group = {"marker": marker, "pages": [_page(seg)],
                     "seg_keys": [_seg_key(seg)], "segs": [seg],
                     "orig_parts": [text],
                     "trans_parts": [trans_text],
                     "endnote": _role(seg) == "endnote"
                     or seg.get("scope") in ("document", "book")}
            groups.append(group)
            last = group
            continue
        # Phần nối tiếp (không dấu, hoặc ghi rõ nối tiếp).
        prev_text = last["orig_parts"][-1] if last else ""
        joinable = last is not None and (
            explicit_cont
            or _page(seg) in (last["pages"][-1],
                              last["pages"][-1] + 1)
            and (not re.search(r"[.!?…][\"”']?$", prev_text)
                 or text[:1].islower()))
        if joinable:
            last["pages"].append(_page(seg))
            last["seg_keys"].append(_seg_key(seg))
            last["segs"].append(seg)
            last["orig_parts"].append(text)
            last["trans_parts"].append(_trans(seg))
        else:
            issues.append(_issue(
                _page(seg), _seg_key(seg),
                "footnote_continuation_orphan",
                f"Phần chú thích trang {_page(seg)} không mang dấu "
                f"và không nối được vào chú thích trước: "
                f"“{text[:80]}” — nghi mất dấu/mất phần đầu chú "
                "thích"))
            last = None

    matched_body = set()
    for group in groups:
        marker, page = group["marker"], group["pages"][0]
        pool = body_all if group["endnote"] \
            else body_by_page.get(page, [])
        hit = next(((m, s) for m, s in pool
                    if m == marker and id(s) not in matched_body),
                   None)
        if hit:
            matched_body.add(id(hit[1]))
            group["body_seg_key"] = _seg_key(hit[1])
        else:
            group["body_seg_key"] = ""
            issues.append(_issue(
                page, group["seg_keys"][0], "footnote_orphan",
                f"Chú thích dấu “{marker}” trang {page} không có "
                "dấu tương ứng trong thân bài cùng trang — nghi "
                "mất dấu ở thân bài hoặc chú thích thừa"))
        orig_joined = _join_text(group["orig_parts"])
        trans_joined = _join_text(group["trans_parts"])
        group["orig"], group["trans"] = orig_joined, trans_joined
        first_seg = group["segs"][0]
        if orig_joined and (not trans_joined
                            or _key(orig_joined) == _key(trans_joined)) \
                and re.search(r"[A-Za-zÀ-ỹ]{4,}", orig_joined) \
                and not _already_yellow(first_seg) \
                and not _user_decided(first_seg) \
                and str(first_seg.get("status") or "") \
                not in _PENDING_STATUSES:
            issues.append(_issue(
                page, group["seg_keys"][0],
                "footnote_untranslated",
                f"Chú thích dấu “{marker}” trang {page} chưa được "
                f"dịch: “{orig_joined[:80]}”"))
    # Dấu thân bài không có chú thích (theo trang; dấu endnote đã
    # khớp ở trên thì bỏ qua).
    note_markers_by_page = {}
    for group in groups:
        note_markers_by_page.setdefault(
            group["pages"][0], set()).add(group["marker"])
    endnote_markers = {g["marker"] for g in groups if g["endnote"]}
    seen_orphan = set()
    for seg in body:
        for marker in body_markers(seg):
            if marker in note_markers_by_page.get(_page(seg), set()) \
                    or marker in endnote_markers:
                continue
            key = (_page(seg), _seg_key(seg), marker)
            if key in seen_orphan:
                continue
            seen_orphan.add(key)
            issues.append(_issue(
                _page(seg), _seg_key(seg), "footnote_marker_orphan",
                f"Dấu chú thích “{marker}” trong thân bài trang "
                f"{_page(seg)} không có chú thích tương ứng — nghi "
                "mất chú thích cuối trang"))
    for group in groups:
        group.pop("segs", None)
        group.pop("orig_parts", None)
        group.pop("trans_parts", None)
    issues.sort(key=lambda r: (r["page"], r["kind"], r["seg_key"]))
    return {"footnotes": groups, "issues": issues}


def footnote_issues(segments=None, catalog=None):
    return join_footnotes(segments, catalog)["issues"]


# ------------------------------------------------- (3) hộp kiến thức

_BOX_KINDS = {"box", "panel", "sidebar", "knowledge_box",
              "callout", "text_box", "textbox"}
_DROPPED_ROLES = {"header_footer", "decoration", "decorative",
                  "background", "ignored", "ignore", "skip",
                  "skipped", "dropped", "ornament"}
_DROPPED_STATUSES = {"ignored", "skipped", "dropped", "decoration"}


def _is_box_region(region):
    if _role(region) in _BOX_KINDS or region.get("is_box"):
        return True
    return bool(region.get("border") or region.get("background")
                or region.get("shade") or region.get("panel")
                or region.get("fill"))


def _inside(seg, region):
    sb, rb = _bbox(seg), _bbox(region)
    if not sb or not rb or _page(seg) != _page(region):
        return False
    cx, cy = (sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2
    return rb[0] - 2 <= cx <= rb[2] + 2 \
        and rb[1] - 2 <= cy <= rb[3] + 2


def _is_heading(seg, region=None):
    if _role(seg) in ("heading", "box_heading", "box_title",
                      "title") or seg.get("is_heading") \
            or seg.get("box_title"):
        return True
    heading = _norm((region or {}).get("heading")
                    or (region or {}).get("title") or "")
    return bool(heading) and _key(_orig(seg)) == _key(heading)


def classify_box_segments(segments=None, catalog=None):
    """Phân loại đoạn trong hộp kiến thức + kiểm tra mất/đảo thứ tự.

    Trả {boxes: [{box_id, page, heading, seg_keys (thứ tự đọc),
    classification: 'body'}], issues: [...]}. Đoạn trong vùng
    khung/nền luôn là nội dung thân bài dịch tại chỗ; bị phân
    loại trang trí/đầu-chân trang/bỏ qua, chưa dịch, tiêu đề nằm
    sau thân hộp, hoặc chữ hộp không có đoạn tương ứng đều gắn
    cờ vàng kèm trang/đoạn."""
    segs, _tables, regions = _catalog_parts(segments, catalog)
    boxes = [r for r in regions if _is_box_region(r)]
    # Hộp suy từ segment mang box_id (catalog không liệt kê vùng).
    known_ids = {str(b.get("box_id") or b.get("id") or "")
                 for b in boxes}
    for seg in segs:
        bid = seg.get("box_id") or seg.get("in_box")
        if bid and str(bid) not in known_ids:
            boxes.append({"box_id": str(bid), "page": _page(seg),
                          "kind": "box", "bbox": None,
                          "heading": seg.get("box_heading") or ""})
            known_ids.add(str(bid))

    segs_by_page, segs_by_box, segs_by_key = {}, {}, {}
    for seg in segs:
        segs_by_page.setdefault(_page(seg), []).append(seg)
        bid = seg.get("box_id") or seg.get("in_box")
        if bid:
            segs_by_box.setdefault(str(bid), []).append(seg)
        if _seg_key(seg):
            segs_by_key[_seg_key(seg)] = seg
    out_boxes, issues = [], []
    for idx, region in enumerate(boxes):
        box_id = str(region.get("box_id") or region.get("id")
                     or f"box{idx}")
        member_keys = {str(k) for k in
                       (region.get("members")
                        or region.get("seg_keys") or [])}
        seen, members = set(), []
        candidates = list(segs_by_box.get(box_id, []))
        candidates += [segs_by_key[k] for k in member_keys
                       if k in segs_by_key]
        if _bbox(region):
            candidates += segs_by_page.get(_page(region), [])
        for seg in candidates:
            if id(seg) in seen:
                continue
            bid = seg.get("box_id") or seg.get("in_box")
            if str(bid or "") == box_id \
                    or _seg_key(seg) in member_keys \
                    or _inside(seg, region):
                seen.add(id(seg))
                members.append(seg)
        members.sort(key=_order_key)
        heading = _norm(region.get("heading")
                        or region.get("title") or "")
        heading_seg = next(
            (s for s in members if _is_heading(s, region)), None)
        if heading and not heading_seg:
            issues.append(_issue(
                _page(region), "", "box_text_missed",
                f"Tiêu đề hộp kiến thức “{heading[:80]}” trang "
                f"{_page(region)} không có đoạn tương ứng — nghi "
                "tiêu đề hộp bị bỏ như trang trí"))
        region_text = _norm(region.get("text")
                            or region.get("body_text") or "")
        if region_text:
            covered = " ".join(_key(_orig(s)) for s in members)
            if _key(region_text) not in covered:
                issues.append(_issue(
                    _page(region), "", "box_text_missed",
                    f"Chữ trong hộp kiến thức trang "
                    f"{_page(region)} không có đoạn tương ứng: "
                    f"“{region_text[:80]}” — nghi bị bỏ như trang "
                    "trí/đầu-chân trang"))
        if not members and not heading and not region_text:
            issues.append(_issue(
                _page(region), "", "box_text_missed",
                f"Hộp kiến thức trang {_page(region)} không có đoạn "
                "nào — nghi toàn bộ chữ trong hộp bị bỏ"))
        if heading_seg and members and members[0] is not heading_seg:
            issues.append(_issue(
                _page(heading_seg), _seg_key(heading_seg),
                "box_order",
                f"Tiêu đề hộp “{_orig(heading_seg)[:60]}” trang "
                f"{_page(heading_seg)} nằm sau thân hộp trong thứ "
                "tự đọc — tiêu đề phải đứng trước thân hộp"))
        for seg in members:
            role = _role(seg)
            status = str(seg.get("status") or "")
            if (role in _DROPPED_ROLES
                    or status in _DROPPED_STATUSES) \
                    and not seg.get("user_no_translate"):
                issues.append(_issue(
                    _page(seg), _seg_key(seg), "box_text_dropped",
                    f"Chữ trong hộp kiến thức trang {_page(seg)} bị "
                    f"phân loại “{role or status}” (bỏ qua) thay vì "
                    f"nội dung thân bài: “{_orig(seg)[:80]}”"))
                continue
            orig, trans = _orig(seg), _trans(seg)
            if orig and (not trans or _key(orig) == _key(trans)) \
                    and re.search(r"[A-Za-zÀ-ỹ]{4,}", orig) \
                    and not orig.isupper() \
                    and not _already_yellow(seg) \
                    and not _user_decided(seg) \
                    and status not in _PENDING_STATUSES \
                    and not seg.get("no_translate"):
                issues.append(_issue(
                    _page(seg), _seg_key(seg),
                    "box_text_untranslated",
                    f"Chữ trong hộp kiến thức trang {_page(seg)} "
                    f"chưa được dịch tại chỗ: “{orig[:80]}”"))
        out_boxes.append({
            "box_id": box_id, "page": _page(region),
            "heading": heading or (_orig(heading_seg)
                                   if heading_seg else ""),
            "seg_keys": [_seg_key(s) for s in members],
            "classification": "body",
            "order_ok": not heading_seg or not members
            or members[0] is heading_seg})
    issues.sort(key=lambda r: (r["page"], r["kind"], r["seg_key"]))
    return {"boxes": out_boxes, "issues": issues}


def box_issues(segments=None, catalog=None):
    return classify_box_segments(segments, catalog)["issues"]


# ------------------------------------------------------------------ tổng kết

def collect_issues(segments=None, catalog=None):
    """Cả ba nhóm kiểm tra trên cùng segment/catalog."""
    return (table_continuation_issues(segments, catalog)
            + footnote_issues(segments, catalog)
            + box_issues(segments, catalog))


def summary_counts(issues):
    counts = {}
    for issue in issues or []:
        kind = issue.get("kind") or "?"
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def summary_vi(issues):
    counts = summary_counts(issues)
    if not counts:
        return "0 chỗ bảng nối trang/chú thích/hộp kiến thức cần " \
               "soát · 0 lượt Google/Lens"
    parts = [f"{KIND_LABELS_VI.get(kind, kind)}: {n}"
             for kind, n in sorted(counts.items())]
    return (f"{sum(counts.values())} chỗ cần soát ("
            + "; ".join(parts) + ") · 0 lượt Google/Lens")
