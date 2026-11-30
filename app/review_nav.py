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
