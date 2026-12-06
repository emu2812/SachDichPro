"""T5 (v1.6.7): soat chu vang nhanh (F3 / Shift+F3).

"Chu vang" = tu OCR tin cay thap (page["low_words"]) to vang o tab Hieu chinh
OCR. Moi LAN XUAT HIEN cua 1 tu vang trong ban goc la 1 muc can soat; khoa muc
= "<tu>#<thu tu lan xuat hien>" (khong doi khi sua chu o cho khac tren trang).
Muc da soat luu trong page["low_done"] (list khoa) -> nam trong project .sach
va trang thai tam dung (ca 2 chep nguyen dict trang).

Ham thuan (khong Tk) de test truc tiep.
"""

import re

_WORD_CH = re.compile(r"\w", re.UNICODE)


def _pattern(word):
    """Khop NGUYEN TU (khong to 'the' trong 'there'); tu bat dau/ket thuc bang
    ky tu khong phai chu (vd '04-25', 'x)') thi khong doi bien o phia do."""
    esc = re.escape(word)
    left = r"(?<!\w)" if _WORD_CH.match(word[:1] or " ") else ""
    right = r"(?!\w)" if _WORD_CH.match(word[-1:] or " ") else ""
    return re.compile(left + esc + right, re.IGNORECASE | re.UNICODE)


def occurrences(text, words):
    """[(start, end, word, key)] theo thu tu trong text, khong chong lan.
    Tu khong co lan nao NGUYEN TU -> lui ve khop chuoi con (giong cach to cu,
    khong lam mat chu vang nao)."""
    text = text or ""
    found = []
    for w in sorted({str(w) for w in (words or []) if str(w).strip()}, key=lambda x: (-len(x), x)):
        spans = [(m.start(), m.end()) for m in _pattern(w).finditer(text)]
        if not spans:
            spans = [(m.start(), m.end()) for m in re.finditer(re.escape(w), text, re.IGNORECASE)]
        for k, (s, e) in enumerate(spans):
            found.append((s, e, w, f"{w}#{k}"))
    # bo lan chong (tu dai uu tien vi da xep truoc)
    found.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    out, last_end = [], -1
    for s, e, w, key in found:
        if s < last_end:
            continue
        out.append((s, e, w, key))
        last_end = e
    return out


def done_keys(page):
    v = page.get("low_done") or []
    return set(v) if isinstance(v, (list, tuple, set)) else set()


def page_items(page, text=None):
    """Muc soat cua 1 trang: [(start, end, word, key, done)]."""
    dk = done_keys(page)
    src = page.get("orig", "") if text is None else text
    return [(s, e, w, k, k in dk) for s, e, w, k in occurrences(src, page.get("low_words") or [])]


def counts(pages, cache=None):
    """(con_lai, tong) tren moi trang. cache: dict tuy chon {i: (sig, items)}."""
    left = total = 0
    for i, p in enumerate(pages or []):
        items = cached_items(p, i, cache)
        total += len(items)
        left += sum(1 for it in items if not it[4])
    return left, total


def cached_items(page, i, cache=None):
    if cache is None:
        return page_items(page)
    sig = (page.get("orig", ""), tuple(page.get("low_words") or ()), tuple(sorted(done_keys(page))))
    hit = cache.get(i)
    if hit is not None and hit[0] == sig:
        return hit[1]
    items = page_items(page)
    cache[i] = (sig, items)
    return items


def find_next(pages, cur_page, cur_pos, direction=1, cache=None, current_items=None):
    """Muc CHUA soat ke tiep (direction=1) / truoc (-1) tinh tu (cur_page,
    cur_pos) - vong lai dau/cuoi sach. Tra (page_idx, item) hoac None.
    current_items: muc cua trang dang mo tinh tren chu DANG HIEN (user co the
    vua sua o soat) thay cho page["orig"]."""
    n = len(pages or [])
    if not n:
        return None
    cur_page = min(max(int(cur_page or 0), 0), n - 1)

    def items_of(i):
        if i == cur_page and current_items is not None:
            return current_items
        return cached_items(pages[i], i, cache)

    order = []
    if direction >= 0:
        order = [(cur_page, lambda s: s > cur_pos)]
        order += [((cur_page + d) % n, None) for d in range(1, n)]
        order += [(cur_page, lambda s: s <= cur_pos)]
    else:
        order = [(cur_page, lambda s: s < cur_pos)]
        order += [((cur_page - d) % n, None) for d in range(1, n)]
        order += [(cur_page, lambda s: s >= cur_pos)]
    for i, cond in order:
        cand = [it for it in items_of(i) if not it[4] and (cond is None or cond(it[0]))]
        if cand:
            return i, (cand[0] if direction >= 0 else cand[-1])
    return None


def mark(page, key, done=True):
    dk = done_keys(page)
    if done:
        dk.add(key)
    else:
        dk.discard(key)
    page["low_done"] = sorted(dk)
    return page["low_done"]


def mark_page(page):
    """'Danh dau da duyet' ca trang -> moi chu vang cua trang da soat."""
    for _s, _e, _w, k, _d in page_items(page):
        mark(page, k)


# ---------------------------------------------------------------- 1.6.8 C3
# Xep chu vang theo MUC NGUY HIEM (De_xuat_moi_sau_167.md C3): so/lieu/don vi truoc,
# roi ten thuoc + viet tat, roi Hy Lap/so mu, roi loi dau, cuoi cung chu khac.
# KHONG an nhom nao: luon co tong + con lai THEO TUNG NHOM. Nhom so/lieu dua vao
# CHU GOC CUA DONG (so + don vi quanh chu vang), khong chi dua vao chinh chu vang -
# nham giam nguy co 1 lieu thuoc bi xep vao nhom "loi dau".
RISK_GROUPS = ("num", "drug", "greek", "tone", "other")

_UNIT_RE = re.compile(
    r"(?<![^\W\d_])(?:mg|mcg|µg|μg|ug|g|kg|ng|pg|ml|mL|l|L|dl|dL|mmol|µmol|μmol|mol|mEq|IU|UI|UI/|U|"
    r"đv|đơn\s*vị|viên|ống|giọt|lần|ngày|giờ|h|phút|tuần|tháng|%|‰|mmHg|cmH2O|°C|độ|cm|mm|µm|μm|nm|"
    r"tab|cap|amp|drop|dose|liều|units?|g/l|g/dl|mg/kg|mg/dl|mmol/l|IV|IM|SC|PO|TM|TB|TDD)(?![^\W\d_])",
    re.IGNORECASE)
_DIGIT_RE = re.compile(r"\d")
_GREEK_RE = re.compile(r"[\u0370-\u03ff\u1f00-\u1fffµẞß\u2070-\u209f\u00b2\u00b3\u00b9]")
_DRUG_SUFFIX = re.compile(
    r"(?:cillin|mycin|micin|cycline|floxacin|azole|olol|pril|sartan|statin|mab|nib|vir|prazole|"
    r"tidine|dipine|semide|thiazide|oxacin|cef\w+|sone|lone|parin|platin|taxel|rubicin|zepam|zolam|"
    r"triptan|gliptin|gliflozin|xaban|gatran|dronate|tropin|caine|profen|fenac|amine|amide|ium|ol)$",
    re.IGNORECASE)
_ACRONYM_RE = re.compile(r"^(?=.*[A-Z].*[A-Z])[A-Z0-9αβγδκλμ\-+/]{2,}$")
_VI_TONE = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]",
                      re.IGNORECASE)
_CTX = 16  # so ky tu quanh chu vang (CUNG DONG) de do so + don vi


def risk_group(word, text="", start=None, end=None):
    """Nhom nguy hiem cua 1 muc vang. Thu tu kiem = thu tu nguy hiem (nhom dau khop
    truoc thang). Ham thuan, khong doi gi."""
    w = str(word or "")
    if _DIGIT_RE.search(w) or _UNIT_RE.fullmatch(w.strip(".,;:()[]")):
        return "num"
    if start is not None and start >= 0 and text:
        s0 = max(0, int(start) - _CTX)
        e0 = min(len(text), int(end if end is not None else start) + _CTX)
        a = text.rfind("\n", 0, int(start)) + 1
        b = text.find("\n", int(end if end is not None else start))
        ctx = text[max(s0, a):(e0 if b < 0 else min(e0, b))]
        if _DIGIT_RE.search(ctx) and _UNIT_RE.search(ctx):
            return "num"
    core = w.strip(".,;:()[]\"'")
    if _GREEK_RE.search(core):
        return "greek"
    if core and (_ACRONYM_RE.match(core) or (len(core) >= 6 and _DRUG_SUFFIX.search(core) and not _VI_TONE.search(core))):
        return "drug"
    if _VI_TONE.search(core):
        return "tone"
    return "other"


def item_group(text, item):
    return risk_group(item[2], text, item[0], item[1])


def group_counts(pages, cache=None, current=None):
    """{nhom: [con_lai, tong]} cho MOI nhom (ke ca nhom 0 muc). current = (idx, text,
    items) cua trang dang mo (chu DANG HIEN)."""
    out = {g: [0, 0] for g in RISK_GROUPS}
    for i, p in enumerate(pages or []):
        if current is not None and i == current[0]:
            txt, items = current[1], current[2]
        else:
            txt, items = p.get("orig", ""), cached_items(p, i, cache)
        for it in items:
            g = item_group(txt, it)
            out[g][1] += 1
            if not it[4]:
                out[g][0] += 1
    return out


def find_next_risk(pages, cur_page, cur_pos, direction=1, cache=None, current_items=None, current_text=None):
    """Nhu find_next nhung NHOM NGUY HIEM NHAT con muc chua soat duoc di truoc; trong
    nhom van theo vi tri (tu vi tri hien tai, vong lai). Tra (page_idx, item) | None."""
    n = len(pages or [])
    if not n:
        return None
    cur_page = min(max(int(cur_page or 0), 0), n - 1)

    def txt_of(i):
        if i == cur_page and current_text is not None:
            return current_text
        return pages[i].get("orig", "")

    def items_of(i):
        if i == cur_page and current_items is not None:
            return current_items
        return cached_items(pages[i], i, cache)

    # Chuoi TOAN CUC: nhom nguy hiem truoc, trong nhom theo (trang, vi tri) tu dau sach.
    # F3 = muc ke tiep SAU muc hien tai trong chuoi, Shift+F3 = muc TRUOC (vong lai).
    # (Ban dau chi xet nhom con muc -> Shift+F3 co the dung yen tren chinh chu dang chon.)
    gi = {g: k for k, g in enumerate(RISK_GROUPS)}
    seq = []
    cur_key = None
    for i in range(n):
        t = txt_of(i)
        for it in items_of(i):
            k = (gi[item_group(t, it)], i, it[0])
            if i == cur_page and it[0] == cur_pos:
                cur_key = k  # muc dang chon (ke ca da soat) -> biet nhom cua no
            if not it[4]:
                seq.append((k, i, it))
    if not seq:
        return None
    seq.sort(key=lambda x: x[0])
    if cur_key is None:
        # chua chon muc nao: F3 VA Shift+F3 deu toi muc nguy hiem nhat dau tien.
        if cur_pos is None or cur_pos < 0 or direction < 0:
            return seq[0][1], seq[0][2]
        # vi tri cu the khong trung muc nao (vd _rv_goto_word dat vi tri ngay truoc 1 chu)
        t = txt_of(cur_page)
        nxt = [it for it in items_of(cur_page) if it[0] > cur_pos]
        cur_key = (gi[item_group(t, nxt[0])], cur_page, cur_pos) if nxt else (len(RISK_GROUPS), cur_page, cur_pos)
    if direction >= 0:
        for k, i, it in seq:
            if k > cur_key:
                return i, it
        return seq[0][1], seq[0][2]
    for k, i, it in reversed(seq):
        if k < cur_key:
            return i, it
    return seq[-1][1], seq[-1][2]
