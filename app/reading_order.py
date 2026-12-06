"""KS-4 (1.6.8, PREP-7): thu tu doc kieu do thi (Docling ReadingOrder) cho trang SO - dung cho BAN GHI CAU TRUC
xuat Word (0b). KHONG thay sort_blocks cua duong dich PDF (duong do dich tai cho tung khoi).

Do tren 14 trang so G1/G4 (154 vung GT tay, prep7/order_measure.py): khoi PyMuPDF theo sort_blocks 20 loi thu tu,
DocLayout-YOLO 8, ham nay 1 (G1 p6 hop Milestone). Luat dau/chan trang duoc them SAU khi xem 14 trang do (chua co
trang giu rieng) -> chi dung cho ban ghi Word, chua dung cho dich PDF.
"""
from __future__ import annotations

HEAD_FRAC = 0.075  # dai tren/duoi trang (READING_PROFILE: dau trang, so trang) doc truoc / sau
RULE_MIN = 60.0  # duong ke ngang >= 60 pt la vach ngan
WIDE_FRAC = 0.55  # hop rong > 55% trang chia trang thanh dai


def page_rules(page, minlen=RULE_MIN):
    """Duong ke ngang (x0, y, x1) dai >= minlen pt tu page.get_drawings(). Loi -> []."""
    hs = []
    try:
        for d in page.get_drawings():
            for it in d.get("items", ()):
                if it[0] == "l":
                    a, b = it[1], it[2]
                    if abs(a.y - b.y) < 1.5 and abs(a.x - b.x) >= minlen:
                        hs.append((min(a.x, b.x), a.y, max(a.x, b.x)))
                elif it[0] == "re":
                    r = it[1]
                    if r.height < 2.5 and r.width >= minlen:
                        hs.append((r.x0, (r.y0 + r.y1) / 2, r.x1))
    except Exception:  # noqa: BLE001
        return []
    return hs


def _xov(a, b):
    return min(a[2], b[2]) - max(a[0], b[0])


def graph_order(boxes, page_w, hs=()):
    """Chi so cac hop (x0,y0,x1,y1) theo thu tu doc. Canh i->j: j duoi i, chong theo x, khong hop nao xen giua;
    hop rong (> WIDE_FRAC trang) la vach chia dai. Chon nut san sang trai nhat roi cao nhat; neu duong ke ngang
    ngan nut vua doc voi nut duoc chon ma co nut khac cung cot khong bi ngan -> lay nut do."""
    n = len(boxes)

    def ruled(a, b):
        for x0, y, x1 in hs:
            if a[3] - 1 <= y <= b[1] + 1 and min(x1, a[2], b[2]) - max(x0, a[0], b[0]) > 0:
                return True
        return False

    pred = [set() for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            a, b = boxes[i], boxes[j]
            if b[1] >= a[3] - 2 and _xov(a, b) > 1:
                if not any(k not in (i, j) and boxes[k][1] >= a[3] - 2 and boxes[k][3] <= b[1] + 2
                           and _xov(boxes[k], a) > 1 and _xov(boxes[k], b) > 1 for k in range(n)):
                    pred[j].add(i)
    for j in range(n):
        if boxes[j][2] - boxes[j][0] > WIDE_FRAC * page_w:
            for i in range(n):
                if i != j and boxes[i][3] <= boxes[j][1] + 2:
                    pred[j].add(i)
            for k in range(n):
                if k != j and boxes[k][1] >= boxes[j][3] - 2:
                    pred[k].add(j)
    for j in range(n):
        pred[j] = {i for i in pred[j] if (boxes[i][1], boxes[i][0]) < (boxes[j][1], boxes[j][0])}
    done, out = set(), []
    while len(out) < n:
        ready = [j for j in range(n) if j not in done and pred[j] <= done]
        if not ready:
            ready = [min((j for j in range(n) if j not in done), key=lambda j: (boxes[j][1], boxes[j][0]))]
        j = min(ready, key=lambda j: (round(boxes[j][0] / 20), boxes[j][1]))
        if out and hs:
            prev = boxes[out[-1]]
            alt = [k for k in ready if not ruled(prev, boxes[k]) and _xov(prev, boxes[k]) > 1]
            if ruled(prev, boxes[j]) and alt:
                j = min(alt, key=lambda k: boxes[k][1])
        done.add(j)
        out.append(j)
    return out


def page_order(boxes, page_w, page_h, hs=()):
    """Thu tu doc cua ca trang: dai dau trang (tren -> duoi, trai -> phai), than trang theo graph_order, dai chan
    trang cuoi cung. Tra list chi so (moi chi so dung 1 lan)."""
    head = [i for i, b in enumerate(boxes) if b[3] <= HEAD_FRAC * page_h]
    foot = [i for i, b in enumerate(boxes) if b[1] >= (1 - HEAD_FRAC) * page_h and i not in head]
    body = [i for i in range(len(boxes)) if i not in head and i not in foot]
    order = graph_order([boxes[i] for i in body], page_w, hs)
    key = lambda i: (boxes[i][1], boxes[i][0])  # noqa: E731
    return sorted(head, key=key) + [body[k] for k in order] + sorted(foot, key=key)
