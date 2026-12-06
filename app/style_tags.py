"""1.6.8 PMT-4 (De_xuat_lay_tu_PDFMathTranslate 5.3-4): dam/nghieng qua ban dich bang THE DANH SO. MAC DINH TAT
(cai dat "pmt4_style_tags"); chi bat sau khi do ~30 cau Google that dat: 30/30 cau con du the dung thu tu + cau dich
khong kem hon khi doc. Khi bat:
  - build(): chu gui dich = chu goc cua khoi, moi doan kieu KHAC kieu nen boc bang <bN>...</bN> (N = 1, 2...).
    Chi gan the khi tim thay NGUYEN VAN doan kieu trong chu khoi (theo thu tu); khong thay -> khong gan (cach 1.6.7).
  - parse(): ban dich -> (chu sach, [(N, vi_tri_dau, vi_tri_cuoi)]) CHI khi moi the 1..N co dung 1 cap, dung thu
    tu, khong long nhau, khong rong; Google them dau cach trong the ("< b1 >", "</ b1>") van nhan.
  - strip(): go moi the (ke ca the hong) - dung khi parse() khong dat: chu van dung, kieu quay ve cach 1.6.7,
    va khoi duoc to vang "kieu chu co the lech" (lop tren).
Khong bao gio doi chu ngoai cac the.
"""

from __future__ import annotations

import re

TAG_OPEN = "<b{n}>"
TAG_CLOSE = "</b{n}>"
MAX_TAGS = 9
_ANY_TAG = re.compile(r"<\s*/?\s*b\s*\d{1,2}\s*>", re.IGNORECASE)
_OPEN_RE = re.compile(r"<\s*b\s*(\d{1,2})\s*>", re.IGNORECASE)
_CLOSE_RE = re.compile(r"<\s*/\s*b\s*(\d{1,2})\s*>", re.IGNORECASE)


def _norm_ws(s):
    return " ".join(str(s or "").split())


def build(text, runs, base_key):
    """-> (chu_gan_the, {N: chi_so_run}) hoac None (khong gan the cho khoi nay)."""
    text = str(text or "")
    if not runs or _ANY_TAG.search(text) or "<" in text or ">" in text:
        return None  # chu goc da co '<' '>' -> khong gan (tranh nham the that cua sach)
    pieces = []
    pos = 0
    tmap = {}
    n = 0
    for ri, r in enumerate(runs):
        if r.get("key") == base_key:
            continue
        seg = _norm_ws(r.get("text")).strip(" .,;:")
        if not seg or not any(c.isalnum() for c in seg):
            continue
        k = text.find(seg, pos)
        if k < 0:
            return None
        n += 1
        if n > MAX_TAGS:
            return None
        pieces.append(text[pos:k])
        pieces.append(TAG_OPEN.format(n=n) + seg + TAG_CLOSE.format(n=n))
        tmap[n] = ri
        pos = k + len(seg)
    if not n:
        return None
    pieces.append(text[pos:])
    return "".join(pieces), tmap


_ESC_TAG = re.compile(r"&lt;\s*(/?)\s*b\s*(\d{1,2})\s*&gt;", re.IGNORECASE)


def unescape_tags(s):
    """Google tra the da ma hoa HTML ('&lt;b1&gt;') -> '<b1>' (chi dang the, khong dong chu khac)."""
    return _ESC_TAG.sub(lambda m: f"<{m.group(1)}b{m.group(2)}>", str(s or ""))


def parse(trans, n_tags):
    """-> (chu_sach, [(N, dau, cuoi)]) hoac None (the thieu / thua / sai thu tu / long nhau / rong)."""
    s = unescape_tags(trans)
    out, spans = [], []
    pos = 0
    expect = 1
    open_n = None
    open_at = 0
    for m in _ANY_TAG.finditer(s):
        out.append(s[pos:m.start()])
        pos = m.end()
        cur = sum(len(x) for x in out)
        mo, mc = _OPEN_RE.fullmatch(m.group(0)), _CLOSE_RE.fullmatch(m.group(0))
        if mo:
            n = int(mo.group(1))
            if open_n is not None or n != expect:
                return None
            open_n, open_at = n, cur
        elif mc:
            n = int(mc.group(1))
            if open_n is None or n != open_n:
                return None
            if cur <= open_at:
                return None
            spans.append((n, open_at, cur))
            open_n = None
            expect += 1
        else:
            return None
    out.append(s[pos:])
    if open_n is not None or expect - 1 != n_tags:
        return None
    clean = "".join(out)
    new_spans = []
    for n, a, b in spans:  # bo khoang trang Google chen sat the ("<b1> RAG </b1>"); KHONG doi chu sach
        seg = clean[a:b]
        la, lb = len(seg) - len(seg.lstrip()), len(seg) - len(seg.rstrip())
        new_spans.append((n, a + la, b - lb))
    if any(b <= a for _n, a, b in new_spans):
        return None
    return clean, new_spans


def strip(trans):
    """Go moi the (ke ca the hong) - chu dung, khong kieu."""
    return re.sub(r"[ \t]{2,}", " ", _ANY_TAG.sub("", unescape_tags(trans))).strip()


def unit_tags(clean, spans, script="latin"):
    """Ky tu -> don vi (tu tach bang dau cach, nhu _split_units cho chu Latin). -> list N|0 cho tung don vi.
    Don vi chi duoc gan N khi NAM TRON trong doan the (khong cat doi tu)."""
    units, starts, at = [], [], 0
    for u in str(clean or "").split(" "):  # GIONG pdf_translate._split_units (chu Latin)
        units.append(u)
        starts.append((at, at + len(u)))
        at += len(u) + 1
    tags = [0] * len(units)
    for n, a, b in spans:
        for j, (x, y) in enumerate(starts):
            if y <= x:
                continue
            if x >= a and y <= b:
                tags[j] = n
            elif x < b and y > a:
                # tu bi cat (the nam giua tu, vd "<b1>IL</b1>-2"): gan kieu khi phan trong the la phan chinh
                inner = min(y, b) - max(x, a)
                if inner * 2 >= (y - x):
                    tags[j] = n
    return units, tags
