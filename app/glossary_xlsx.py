"""1.6.8 lean 4: bảng thuật ngữ <-> Excel (.xlsx) + danh sách tên (thuốc...) KHÔNG BAO GIỜ dịch.

File Excel có 2 trang tính:
  - "Thuật ngữ": cột A = thuật ngữ gốc, cột B = bản dịch chuẩn (hàng 1 = tiêu đề).
  - "Không dịch": cột A = tên giữ nguyên (vd tên thuốc), hàng 1 = tiêu đề.
Khi NHẬP: chỉ đọc (không sửa file của người dùng); hàng trống bỏ qua; hàng thiếu bản dịch -> bỏ qua và đếm;
trùng thuật ngữ -> hàng sau thắng và đếm "đổi"; ô công thức đọc giá trị đã lưu. Tên hai trang tính cũng nhận
bản tiếng Anh/Pháp ("Glossary"/"Glossaire", "Do not translate"/"Ne pas traduire"); file chỉ có 1 trang tính
không có tên quen -> coi là trang thuật ngữ.
Danh sách "không dịch" được ghép vào bảng thuật ngữ khi dịch dưới dạng thuật ngữ -> CHÍNH NÓ (đường bảo đảm thuật ngữ
có sẵn: Google đã giữ thì thôi, dịch mất thì che placeholder dịch lại rồi khôi phục đúng tên).
"""

from __future__ import annotations

import os

GLOSS_SHEETS = ("thuật ngữ", "thuat ngu", "glossary", "glossaire")
NEVER_SHEETS = ("không dịch", "khong dich", "do not translate", "ne pas traduire")
MAX_ROWS = 20000


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def merged_glossary(glossary, never):
    """Bảng dùng khi dịch: tên không dịch -> chính nó; bảng của người dùng thắng khi trùng."""
    out = {}
    for n in never or ():
        n = _cell(n)
        if n:
            out[n.lower()] = n
    for k, v in (glossary or {}).items():
        if str(k).strip() and v:
            out[str(k).strip().lower()] = v
    return out


def export_xlsx(path, glossary, never, labels=None):
    """Ghi file .xlsx (ghi tạm rồi thay - không bao giờ để file hỏng nửa chừng). Trả (số thuật ngữ, số tên)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .exporter import _atomic_write_dest

    lb = labels or {}
    wb = Workbook()
    ws = wb.active
    ws.title = lb.get("sheet_gloss", "Thuật ngữ")
    ws.append([lb.get("col_term", "Thuật ngữ gốc"), lb.get("col_trans", "Bản dịch chuẩn")])
    for k, v in sorted((glossary or {}).items(), key=lambda kv: str(kv[0]).lower()):
        ws.append([str(k), str(v)])
    ws2 = wb.create_sheet(lb.get("sheet_never", "Không dịch"))
    ws2.append([lb.get("col_never", "Tên giữ nguyên (không dịch)")])
    for n in sorted({_cell(x) for x in never or () if _cell(x)}, key=str.lower):
        ws2.append([n])
    for w in (ws, ws2):
        for c in w[1]:
            c.font = Font(bold=True)
        w.column_dimensions["A"].width = 34
        w.column_dimensions["B"].width = 40
        w.freeze_panes = "A2"
    with _atomic_write_dest(path) as tmp:
        wb.save(tmp)
    return len(glossary or {}), ws2.max_row - 1


def _is_header(a, b, names):
    t = (a + " " + b).lower()
    return any(n in t for n in names)


def import_xlsx(path, glossary=None, never=None):
    """Đọc file .xlsx -> (bảng mới, danh sách không dịch mới, thống kê). KHÔNG ghi gì vào file nguồn.
    Thống kê: added, changed, same, skipped (hàng thiếu bản dịch), never_added, sheets (tên đã đọc)."""
    from openpyxl import load_workbook

    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        g = dict(glossary or {})
        nv = [_cell(x) for x in never or () if _cell(x)]
        st = {"added": 0, "changed": 0, "same": 0, "skipped": 0, "never_added": 0, "sheets": []}
        sheets = list(wb.worksheets)
        gs = [w for w in sheets if w.title.strip().lower() in GLOSS_SHEETS]
        ns = [w for w in sheets if w.title.strip().lower() in NEVER_SHEETS]
        if not gs and not ns and len(sheets) >= 1:
            gs = [sheets[0]]
        for w in gs:
            st["sheets"].append(w.title)
            for i, row in enumerate(w.iter_rows(values_only=True)):
                if i >= MAX_ROWS:
                    break
                a = _cell(row[0] if len(row) > 0 else None)
                b = _cell(row[1] if len(row) > 1 else None)
                if not a and not b:
                    continue
                if i == 0 and _is_header(a, b, ("thuật ngữ", "term", "terme", "bản dịch", "translation", "traduction")):
                    continue
                if not a or not b:
                    st["skipped"] += 1
                    continue
                k = a.lower()
                if k not in g:
                    st["added"] += 1
                elif g[k] != b:
                    st["changed"] += 1
                else:
                    st["same"] += 1
                g[k] = b
        low = {x.lower() for x in nv}
        for w in ns:
            st["sheets"].append(w.title)
            for i, row in enumerate(w.iter_rows(values_only=True)):
                if i >= MAX_ROWS:
                    break
                a = _cell(row[0] if row else None)
                if not a:
                    continue
                if i == 0 and _is_header(a, "", ("tên", "name", "nom", "không dịch", "do not", "ne pas")):
                    continue
                if a.lower() not in low:
                    nv.append(a)
                    low.add(a.lower())
                    st["never_added"] += 1
        return g, nv, st
    finally:
        wb.close()
