"""V1682 lan D (G-18 / D10): kiem KHONG CAN DAP AN tren trang scan da ve - CHU GOC CON HIEN duoi ban dich.

Voi moi dong/khoi DA DICH (khac ban goc), chua co vang: so net muc cua anh GOC voi net muc cua trang DA VE trong
cung khung, tung hang chu. Neu >80 % net muc goc cua 1 hang VAN NAM NGUYEN CHO tren trang ra (cho lech toi da 1 px,
KHONG lam day net) thi chu goc van con hien - ca khi chua che ma ban dich ve ra cho khac, ca khi ban dich ve DE LEN
chu goc -> app TO VANG + Can soat. Chu dich khac chu goc nen net khong trung nguyen cho. So do tren 82 dong that
(G5 p1-4, G2 p1-5, PC 2026-12-09): dong tot cao nhat 0.49; dan goc len (that bai che) 1.00; ve de len goc >= 0.80
(UNDERSTAND §15 D10). Ban cu dung lam day net 1 px + nguong 0.75 hai chieu: dong tot len toi 0.76 (sat nguong) va
bo sot truong hop ve de len -> da bo.
Khong doan, khong sua chu - chi them danh dau."""

import numpy as np

SIM = 0.80


def _ink(a):
    t = min(160.0, float(a.mean()) - 45.0)
    return a < t


def _dil(m, r=1):
    o = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dy or dx:
                o |= np.roll(np.roll(m, dy, 0), dx, 1)
    return o


def _rows(m, minh=3):
    pr = m.sum(1) > max(2, 0.01 * m.shape[1])
    out, s = [], None
    for i, v in enumerate(list(pr) + [False]):
        if v and s is None:
            s = i
        elif not v and s is not None:
            if i - s >= minh:
                out.append((s, i))
            s = None
    return out


def showthrough(src_gray, out_gray, boxes):
    """src_gray/out_gray: mang xam CUNG kich thuoc; boxes: [(key, (x0,y0,x1,y1) px)].
    -> [(key, (x0, y0, x1, y1) hang bi lo, p1, p2)]."""
    S = np.asarray(src_gray, dtype=np.float32)
    O = np.asarray(out_gray, dtype=np.float32)
    H, W = S.shape[:2]
    hits = []
    for key, bb in boxes:
        x0, y0, x1, y1 = (int(round(v)) for v in bb[:4])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 6 or y1 - y0 < 4:
            continue
        s, o = S[y0:y1, x0:x1], O[y0:y1, x0:x1]
        ms, mo = _ink(s), _ink(o)
        for a, b in _rows(ms):
            rs = ms[a:b]
            if rs.sum() < 30:
                continue
            ro = mo[max(0, a - 1):min(mo.shape[0], b + 1)]
            if ro.sum() < 30:
                continue
            p1 = _kept(rs, ro, a - max(0, a - 1))
            if p1 > SIM:
                hits.append((key, (x0, y0 + a, x1, y0 + b), round(p1, 2), round(p1, 2)))
    return hits


def _kept(rs, ro_pad, off):
    """Ti le net muc goc (rs) con NGUYEN CHO trong trang ra (ro_pad = hang ra + 1 px tren/duoi), lech toi da 1 px."""
    h, w = rs.shape
    tot = float(rs.sum())
    best = 0.0
    for dy in (-1, 0, 1):
        y = off + dy
        if y < 0 or y + h > ro_pad.shape[0]:
            continue
        sub = ro_pad[y:y + h]
        for dx in (-1, 0, 1):
            sh = np.roll(sub, dx, 1)
            best = max(best, float((rs & sh).sum()) / tot)
    return best
