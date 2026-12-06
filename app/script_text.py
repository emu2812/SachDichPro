"""1.6.8 C5/N10 (READING_PROFILE R7): chi so tren/duoi trong ban CHU THUONG (TXT, Word, EPUB, PDF song ngu).

Lop chu PDF luu "10" + "9" (co nho, nang len) -> PyMuPDF noi thanh "109/l"; ban xuat bo cuc ve dung
(atom), nhung ban chu thuong (page orig/trans) mat chi so: "10⁹/l" thanh "109/l" (sai gia tri), "CD4⁺"
thanh "CD4+", "H₂O" thanh "H2O".

Cach lam (CHI them thong tin, khong doi gi o duong dich):
  1. Luc doc trang co lop chu: tu span (co + baseline) lay cap (tu phang, tu co chi so) cho moi TU co
     chi so tren/duoi chuyen duoc sang ky tu Unicode (so, + - = ( ) n i).
  2. Luc XUAT ban chu thuong: thay tu phang bang tu co chi so trong ca chu goc va ban dich - chi khi tu
     phang KHONG xuat hien o dang thuong o trang goc (khong mo ho), va chi khop nguyen tu.
Khong dung toi chu gui Google, kiem tra so, bo nho dich, ban xuat bo cuc. Trang scan (OCR) khong co
thong tin co chu -> khong doi (gioi han ghi trong bao cao).
"""

from __future__ import annotations

import re

_SUP = dict(zip("0123456789+-=()ni\u2212", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ⁻"))
_SUB = dict(zip("0123456789+-=()\u2212", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎₋"))
_EDGE = "([{\"'“‘.,;:!?)]}”’"


def _conv(core, table):
    if not core or any(c not in table for c in core):
        return None
    return "".join(table[c] for c in core)


def block_pairs(block):
    """[(tu_phang, tu_co_chi_so)] cua 1 block extract_blocks (co 'spans')."""
    spans = block.get("spans") or []
    base = float(block.get("size") or 0) or 10.0
    out = []
    for line in spans:
        if not line:
            continue
        line_base = None
        for sp in line:
            if float(sp.get("size") or base) >= base * 0.85:
                line_base = float((sp.get("origin") or (0, 0))[1])
                break
        if line_base is None:
            continue
        flat, styled, ok = "", "", True
        for sp in line:
            txt = str(sp.get("text") or "")
            if not txt:
                continue
            core = txt.strip()
            size = float(sp.get("size") or base)
            dy = float((sp.get("origin") or (0, line_base))[1]) - line_base
            lead = txt[: len(txt) - len(txt.lstrip())]
            conv = None
            if size <= base * 0.85 and core and len(core) <= 4 and " " not in core and not lead and flat \
                    and not flat[-1].isspace():
                if dy < -0.15 * base:
                    conv = _conv(core, _SUP)
                elif dy > 0.1 * base:
                    conv = _conv(core, _SUB)
            flat += txt
            styled += (conv + txt[len(core):]) if conv else txt
        fw, sw = flat.split(), styled.split()
        if not ok or len(fw) != len(sw):
            continue
        for a, b in zip(fw, sw):
            if a != b:
                a2, b2 = a.strip(_EDGE), b.strip(_EDGE)
                if a2 and b2 and a2 != b2 and len(a2) == len(b2):
                    out.append((a2, b2))
    return out


def page_pairs(blocks):
    """Cap an toan cho ca trang: bo tu phang mo ho (2 dang co chi so khac nhau, hoac tu phang con xuat hien
    o dang thuong ngoai cac cho co chi so)."""
    pairs = []
    for b in blocks or ():
        try:
            pairs.extend(block_pairs(b))
        except Exception:  # noqa: BLE001 - chi la thong tin them, khong bao gio lam hong doc trang
            continue
    if not pairs:
        return []
    text = "\n".join(str(b.get("text") or "") for b in blocks or ())
    by_flat = {}
    for a, s in pairs:
        by_flat.setdefault(a, []).append(s)
    out = []
    for a, ss in by_flat.items():
        if len(set(ss)) != 1:
            continue
        if len(_find(text, a)) != len(ss):
            continue  # tu phang con co o dang thuong -> mo ho, khong doi
        out.append([a, ss[0]])
    return out


def _find(text, flat):
    return list(re.finditer(r"(?<![\w+\-])" + re.escape(flat) + r"(?![\w+\-])", text or ""))


def apply(text, pairs):
    """Thay tu phang -> tu co chi so (nguyen tu). Khong co cap -> tra nguyen text."""
    if not text or not pairs:
        return text
    for a, s in sorted(pairs, key=lambda p: -len(p[0])):
        text = re.sub(r"(?<![\w+\-])" + re.escape(a) + r"(?![\w+\-])", lambda _m, _s=s: _s, text)
    return text


def export_view(pages):
    """Ban sao NONG cua pages voi orig/trans da gan chi so (dung cho xuat chu thuong). Trang khong co cap
    -> giu nguyen dict goc."""
    out = []
    for p in pages or ():
        pr = p.get("scripts") if isinstance(p, dict) else None
        if not pr:
            out.append(p)
            continue
        q = dict(p)
        for k in ("orig", "trans"):
            if isinstance(q.get(k), str):
                q[k] = apply(q[k], pr)
        out.append(q)
    return out


def pdf_page_pairs(path, page_no):
    """Doc lai trang PDF co lop chu -> cap chi so (rong khi loi / khong co)."""
    try:
        import fitz

        from .pdf_translate import extract_blocks

        doc = fitz.open(path)
        try:
            return page_pairs(extract_blocks(doc[page_no]))
        finally:
            doc.close()
    except Exception:  # noqa: BLE001
        return []


def display_text(page, key):
    """1.6.8 C5/N10 (PREP-7): chu de HIEN THI (o Doc sach, chi doc) - gan chi so tu page["scripts"].
    Khong co cap / loi -> tra nguyen chu. KHONG ghi lai vao page."""
    try:
        txt = page.get(key, "") if isinstance(page, dict) else ""
        pr = page.get("scripts") if isinstance(page, dict) else None
        if not isinstance(txt, str) or not pr:
            return txt or ""
        return apply(txt, [tuple(x) for x in pr if isinstance(x, (list, tuple)) and len(x) == 2])
    except Exception:  # noqa: BLE001 - chi la hien thi them
        return (page or {}).get(key, "") if isinstance(page, dict) else ""
