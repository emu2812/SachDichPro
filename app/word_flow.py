"""0b (PREP-9): Xuat Word giu bo cuc kieu CHAY (flowing docx) tu ban ghi cau truc <ten>.sdstruct.json
(para_record.save_struct) + chinh ban PDF DA DICH. MAC DINH TAT (cai dat "word_flow_export").

Nguyen tac (De_xuat_Xuat_Word_SachDichPro.md, user 2026-12-02 07:02):
- KHONG dich lai: chu trong Word = DUNG chu da ve tren PDF dich (trans_text / trans_runs cua ban ghi).
- Doan chay, de muc (Heading 1-3), hinh NAM TREN DONG (wp:inline) cat tu PDF dich ~220 dpi, bang Word that khi luoi
  chac; khong bao gio khung chu noi / anh troi (wp:anchor, w:framePr, txbx).
- Dau trang / chan trang chay cua sach (FIX-PC1, user 2026-12-04 11:21 "tôi cần cả"): KHONG BAO GIO bo. Ban dich dau/chan
  trang vao DAU TRANG / CHAN TRANG THAT cua Word: moi trang sach = 1 section (bat dau trang moi) co header/footer rieng
  (so trang IN cua sach giu dang chu nhu tren PDF dich - khong dung truong PAGE vi so trang Word khac so trang sach);
  cho vang giu to vang trong header + ghi chu tren dong [Trang N] cua section do + 1 dong trong "Can soat".
- Nhan nam trong hinh chi o trong anh (khong ghi lai thanh chu -> khong lap).
- Bang khong chac luoi -> anh bang da dich + ghi chu vang "giu dang anh" (khong doan).
- Cho vang: to vang dung manh chu cham khung vang + ghi chu ben le (comment) + 1 dong trong muc "Can soat".
- Moi loi trong bo dung -> ghi vao report["errors"], KHONG BAO GIO ghi de file dich cu (ghi tam roi doi ten).
check_docx() = C0-C7 + C9 hop chu (C8 thu tu doc cham tren PC bang tools/measure.py tu dump_text()).
"""
import io
import json
import os
import re
import tempfile
from collections import Counter

# 1.6.8.2 (PC 12-08, Roitt 73-89 ban song ngu: "All strings must be XML compatible"): chu GOC lay tu PDF co the
# chua ky tu dieu khien (\x00-\x1f tru tab/xuong dong) - Word/XML khong cho phep -> ca file Word song ngu hong.
# Cac ky tu nay KHONG hien thi (khong phai noi dung) -> bo di; \x0b/\x0c (ngat dong/trang) -> dau cach.
_XML_BAD = re.compile("[\x00-\x08\x0e-\x1f\ufffe\uffff]")


def _xml_safe(t):
    if not t:
        return t
    t = str(t).replace("\x0b", " ").replace("\x0c", " ")
    return _XML_BAD.sub("", t)

FONT = "Times New Roman"
DPI = 220
_SKIP_ROLES = ("table_cell", "in_table")
_IMG_ABSORB_MAX_CHARS = 400  # hinh "nuot" > 400 ky tu chu -> la nen (hop/khung), khong cat thanh anh
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")
# PREP-10: hop chu (Case / Box / Milestone) = vung CHI net ve, chu dai chiem >= 70% chu ben trong va >= 300 ky tu.
# Do tren 14 trang so (prep10): hop that 0.77-1.0 / 916-2220 ky tu; so do co nhan 0.20-0.48 / 150-357 ky tu.
_BOX_LONG_FRAC = 0.7
_BOX_MIN_CHARS = 300
_BOX_SHADE = "EDEDED"
# PREP-10 (READING_PROFILE G4: "3.4 ...", "3.4.1 ...", "9.8.2 ..."): de muc danh so -> cap = so phan so (toi da 3)
_NUM_HEAD_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s+\S")
_BOLD_FONT_RE = re.compile(r"(?i)(bold|[-_ ]bd\b|bd$|black|heavy|semibold|demi)")

NOTES = {
    "vi": {"page": "[Trang {n}]", "review": "Cần soát", "table_img": "Bảng giữ dạng ảnh vì app không chắc chia ô đúng",
           "table_img_scan": "Bảng scan giữ dạng ảnh: có ô số/mã giữ nguyên ảnh gốc mà chữ OCR chưa được kiểm",
           "in_image": "trong hình", "in_header": "đầu/chân trang", "in_table_img": "trong bảng dạng ảnh", "none": "Không có chỗ nào cần soát.",
           "formula": "công thức (giữ nguyên dạng ảnh)", "label": "nhãn trong hình", "author": "SachDich Pro"},
    "en": {"page": "[Page {n}]", "review": "To review", "table_img": "Table kept as an image: the app is not sure of "
           "the cell grid", "table_img_scan": "Scanned table kept as an image: some number/code cells keep the "
           "original picture and their OCR text was never checked", "in_image": "in figure", "in_header": "header/footer", "in_table_img": "in table image", "none": "Nothing to review.",
           "formula": "formula (kept as image)", "label": "label in figure", "author": "SachDich Pro"},
    "fr": {"page": "[Page {n}]", "review": "À vérifier", "table_img": "Tableau gardé en image : l'application n'est "
           "pas sûre de la grille des cellules", "table_img_scan": "Tableau scanné gardé en image : certaines "
           "cellules chiffres/codes gardent l'image d'origine et leur texte OCR n'a pas été vérifié", "in_image": "dans la figure", "in_header": "en-tête/pied de page", "in_table_img": "dans le tableau "
           "image", "none": "Rien à vérifier.", "formula": "formule (gardée en image)", "label": "étiquette dans la "
           "figure", "author": "SachDich Pro"},
}


def _n(lang, k):
    return (NOTES.get(lang) or NOTES["vi"]).get(k) or NOTES["vi"][k]


def _reason(why, lang):
    try:
        from . import pdf_translate as P  # noqa: PLC0415
        return (P._FLAG_NOTES_I18N.get(lang) or {}).get(why) or P._FLAG_NOTES.get(why, why)
    except Exception:  # noqa: BLE001
        return str(why)


def _ov(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _area(r):
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _rb(r):
    """PREP-12: khung ho so + khung chu DA VE (trang scan: dong dich co the tran khung OCR). Trang chu khong co
    _drawn_bbox -> dung khung goc (hanh vi cu)."""
    b, d = r["bbox"], r.get("_drawn_bbox")
    if not d:
        return b
    return [min(b[0], d[0]), min(b[1], d[1]), max(b[2], d[2]), max(b[3], d[3])]


def _inside(inner, outer, frac=0.9):
    a = _area(inner)
    return a > 0 and _ov(inner, outer) >= frac * a


def _nows(s):
    # 1.6.8.2: gach noi mem U+00AD (an, chi hien khi ngat dong - PDF goc co, Word noi lai tu) khong phai chu
    return re.sub(r"[\s\xad]", "", s or "")


# ------------------------------------------------------------------ ke hoach (khong can python-docx)
def _hkey(r):
    st = r.get("style") or {}
    return (round(float(st.get("size") or 0), 1), bool(st.get("italic")))


def _in_box(r, pg):
    return any(_inside(r["bbox"], b["bbox"]) for b in pg.get("_boxes") or [])


def _heading_levels(pages):
    """Cap de muc theo kieu chu (READING_PROFILE: L1 to hon, L2 nho hon dam, L3 dam-nghieng cung co): khoa = (co, nghieng),
    co lon truoc, cung co thi dung truoc nghieng. De muc nam trong hop chu (tieu de hop) khong tinh."""
    keys = sorted({_hkey(r) for pg in pages.values() for r in pg.get("records") or []
                   if r.get("role") == "heading" and not _in_box(r, pg)}, key=lambda k: (-k[0], k[1]))
    return {k: min(3, i + 1) for i, k in enumerate(keys)}


def _numbered_heading(r):
    """De muc danh so ('9.8.2 Focal ...') ma ban ghi de 'body' (phong -Bd khong co co dam): 1 dong, chu dam theo ten
    phong / co dam, khong dau cham cuoi, <= 90 ky tu goc. Tra cap (so phan so, toi da 3) hoac 0."""
    t = (r.get("src_text") or r.get("trans_text") or "").strip()
    m = _NUM_HEAD_RE.match(t)
    st = r.get("style") or {}
    if not m or len(t) > 90 or t.endswith((".", ":", ";", ",")) or r.get("role") not in ("body", "heading"):
        return 0
    if not (st.get("bold") or _BOLD_FONT_RE.search(st.get("font") or "")):
        return 0
    h = r["bbox"][3] - r["bbox"][1]
    if h > 2.2 * float(st.get("size") or 10):
        return 0
    return min(3, m.group(1).count(".") + 1)


def _bands(iv, min_ov=1.0):
    """Gom khoang [a, b] chong nhau (> min_ov pt) thanh dai. Tra list dai (lo, hi) va ham tim dai cua 1 khoang."""
    out = []
    for a, b in sorted(iv):
        if out and a < out[-1][1] - min_ov:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _table_grid_edges(cells, tol=3.0):
    """FIX-PC2: luoi bang tu CANH khung o (rect luoi that da snap): hang/cot = cap canh ke
    nhau; o GOP chiem nhieu hang/cot. Chi dung khi moi o co co grid_rect (bbox la khung
    luoi, khong phai khung chu chat), moi canh o khop vao cum canh chung
    (do lech cum <= 3 pt - khung snap co the lech toi ~2 pt do 2 duong ke sat nhau),
    khong o nao chong nhau, moi hang/cot co it nhat 1 o, phu
    >= 50% vi tri luoi (o TRONG that duoc chap nhan: vd Bang 3.8 G4 p3 co cot dem
    trong + nhieu o trong, chi phu 67%). O scan (scan_kind) KHONG dung duong nay:
    khung OCR lech nhau vai pt -> roi ve duong band cu. Tra None khi khong chac."""
    if len(cells) < 2 or any(c.get("scan_kind") for c in cells) or not all(c.get("grid_rect") for c in cells):
        return None

    def _cluster(vals):
        out = []
        for v in sorted(vals):
            if out and v - out[-1][-1] <= tol:
                out[-1].append(v)
            else:
                out.append([v])
        if any(g[-1] - g[0] > 3.0 for g in out):
            return None
        return [sum(g) / len(g) for g in out]

    xs = _cluster([c["bbox"][0] for c in cells] + [c["bbox"][2] for c in cells])
    ys = _cluster([c["bbox"][1] for c in cells] + [c["bbox"][3] for c in cells])
    if xs is None or ys is None or len(xs) < 3 or len(ys) < 2:
        return None

    def _idx(edges, v):
        best = min(range(len(edges)), key=lambda i: abs(edges[i] - v))
        return best if abs(edges[best] - v) <= tol else None

    nrows, ncols = len(ys) - 1, len(xs) - 1
    used, placed = set(), []
    for c in cells:
        b = c["bbox"]
        r0, r1 = _idx(ys, b[1]), _idx(ys, b[3])
        c0, c1 = _idx(xs, b[0]), _idx(xs, b[2])
        if None in (r0, r1, c0, c1) or r1 <= r0 or c1 <= c0:
            return None
        for r in range(r0, r1):
            for k in range(c0, c1):
                if (r, k) in used:
                    return None
                used.add((r, k))
        placed.append((r0, c0, r1, c1, c))
    if len(used) < 0.5 * nrows * ncols:
        return None
    if any(not any(r0 == r for r0, _c0, _r1, _c1, _c in placed) for r in range(nrows)) \
            or any(not any(c0 == k for _r0, c0, _r1, _c1, _c in placed) for k in range(ncols)):
        return None
    widths = [max(1.0, xs[i + 1] - xs[i]) for i in range(ncols)]
    return nrows, ncols, placed, widths


def _table_grid(cells):
    """Luoi bang tu khung chu tung o (find_tables / o khong ke): hang = dai doc chong nhau, cot = dai ngang chong nhau.
    Tra (nrows, ncols, [(r0, c0, r1, c1, rec)], widths) hoac None khi khong chac (2 o cung 1 cho, > 30% cho trong,
    1 o cham 2 dai). FIX-PC2: thu luoi canh truoc (o gop), roi moi duong band cu."""
    g = _table_grid_edges(cells)
    if g is not None:
        return g
    if len(cells) < 2:
        return None
    rows = _bands([(c["bbox"][1], c["bbox"][3]) for c in cells])
    cols = _bands([(c["bbox"][0], c["bbox"][2]) for c in cells])
    if len(rows) < 1 or len(cols) < 2:
        return None

    def band(bs, a, b):
        hit = [i for i, (lo, hi) in enumerate(bs) if min(b, hi) - max(a, lo) > 1.0]
        return hit[0] if len(hit) == 1 else None

    placed, used = [], set()
    for c in cells:
        b = c["bbox"]
        r, k = band(rows, b[1], b[3]), band(cols, b[0], b[2])
        if r is None or k is None or (r, k) in used:
            return None
        used.add((r, k))
        placed.append((r, k, r + 1, k + 1, c))
    if len(used) < 0.7 * len(rows) * len(cols):
        return None
    widths = [max(1.0, hi - lo) for lo, hi in cols]
    return len(rows), len(cols), placed, widths


def _narrow_label(r, bb, max_chars=120):
    """LD-C0: nhan HEP cua so do (rong <= 0.5 be ngang hinh, <= 120 ky tu, role body/number) - vd C5 tr.8 nhan
    trai 4 dong 'Di chuyển vào các mô phụ thuộc…' (68 ky tu) van la nhan trong hinh, khong phai doan van."""
    rb = _rb(r)
    return (r.get("role") in ("body", "number") and (rb[2] - rb[0]) <= 0.5 * max(1.0, bb[2] - bb[0])
            and len(_nows(r.get("trans_text") or "")) <= max_chars)


def _grow_labels(flow, bb, min_frac=0.3, max_chars=60):
    """Nhan ngan tho ra mep hinh (>= 30% nam trong hinh) -> noi vung hinh bao tron nhan (khong de nua nhan vua o
    trong anh vua thanh chu Word = lap). Lap den khi on dinh. FIX-PC2: nhan/tieu de bieu do NAM NGAY TREN hinh
    (bat dau tren mep tren hinh, ket thuc khong qua 10 pt duoi mep tren, cach <= 12 pt, nam gon trong be ngang
    hinh, <= 60 ky tu, role body/number - vd G1 p3: nua sau tieu de '24 tuan sau dieu tri' + 2 nhan cot):
    khong cham hinh nen khong bi nuot, Word day xuong duoi hinh. Hut vao vung hinh de anh cat ra bao tron ca nhan.
    De muc / doan dai / chu rong hon hinh khong bi hut."""
    bb = list(bb)
    for _ in range(10):
        grew = False
        for r in flow:
            rb = _rb(r)
            a = _area(rb)
            if a <= 0 or _inside(rb, bb):
                continue
            _nc = len(_nows(r.get("trans_text") or ""))
            # LD-C0 (lane D 1.6.8.2, C5 tr.8 Hinh 5.3): nhan HEP (<= 0.5 be ngang hinh) cua so do ma dai > 60 ky tu
            # hoac chi cham hinh 5-30 % (R2 tr.3 '(a)' 9 %) -> truoc day KHONG hut -> anh cat ngang nhan (nua nhan trong anh + ca nhan
            # thanh doan Word = LAP, chu cut). Nhan hep + role body/number: hut khi chong >= 30 % (<= 120 ky tu) hoac
            # >= 5 % (<= 60 ky tu). Doan rong / de muc / chu thich rong hon hinh khong doi.
            _narrow = (rb[2] - rb[0]) <= 0.5 * max(1.0, bb[2] - bb[0]) and r.get("role") in ("body", "number")
            _o = _ov(rb, bb)
            if _narrow and ((_nc <= 120 and _o >= min_frac * a) or (_nc <= max_chars and _o >= 0.05 * a)):
                bb = [min(bb[0], rb[0]), min(bb[1], rb[1]), max(bb[2], rb[2]), max(bb[3], rb[3])]
                grew = True
                continue
            if _nc > max_chars:
                continue
            if _o >= min_frac * a:
                bb = [min(bb[0], rb[0]), min(bb[1], rb[1]), max(bb[2], rb[2]), max(bb[3], rb[3])]
                grew = True
            elif r.get("role") in ("body", "number") and rb[1] < bb[1] and rb[3] <= bb[1] + 10.0 \
                    and bb[1] - rb[3] <= 12.0 and rb[0] >= bb[0] - 2 and rb[2] <= bb[2] + 2:
                bb = [min(bb[0], rb[0]), rb[1], max(bb[2], rb[2]), bb[3]]
                grew = True
        if not grew:
            break
    return bb


def _scan_label_ok(r, bb=None):
    """V168-NEXT-5c: nhan cua HINH SCAN = dong NGAN (<= 25 ky tu, <= 3 tu) ma CHINH APP da danh dau la chu trong hinh
    ('figure'), dong le ('lone'), hoac so giu anh goc (word_as_image). Doan van / tieu de dai khong bao gio la nhan."""
    t = (r.get("trans_text") or r.get("src_text") or "").strip()
    if not t or len(_nows(t)) > 25 or len(t.split()) > 3 or r.get("role") in ("header_footer", "formula"):
        return False
    fl = set(r.get("flags") or [])
    if r.get("word_as_image") or "figure" in fl or r.get("region_type") == "FIGURE_LABEL":
        return True
    if "lone" not in fl or bb is None or re.search(r"[.!?;:]\s*$", t):
        return False
    # G-1 (gop y 21:47): dong NGAN DON LE ('lone') KHONG du de ket luan nhan hinh -> them dieu kien: dung tren 1 TRUC
    # cua hinh (chong >= 50 % theo chieu ngang HOAC chieu doc voi vung hinh) va khong phai cau (khong dau ket cau).
    rb = _rb(r)
    w, h = max(1e-6, rb[2] - rb[0]), max(1e-6, rb[3] - rb[1])
    ox = min(rb[2], bb[2]) - max(rb[0], bb[0])
    oy = min(rb[3], bb[3]) - max(rb[1], bb[1])
    return ox >= 0.5 * w or oy >= 0.5 * h


def _grow_scan_fig_labels(flow, bb):
    """V168-NEXT-5c (PC eye-read Word G5 p3 that, Hinh XVIII.1 scan): vung hinh scan (_scan_figures) chi bao NET VE (da
    xoa khung chu) -> nhan truc 'KT specific', '100/10/1' (trai), 'KN / Tiem lan 1..4' (duoi) nam NGOAI vung -> Word dat
    thanh doan roi TREN/DUOI anh (lech cho, ban PDF thi dung trong hinh). QUY TAC CHUNG: nhan ngan app da coi la chu
    trong hinh (_scan_label_ok) cach mep vung <= max(12 pt, 2.5 x cao dong) va chong/sat theo truc kia -> noi vung bao
    tron nhan (anh cat tu PDF DA DICH nen nhan da dich/vang nam dung cho trong anh). Lap den khi on dinh."""
    bb = list(bb)
    for _ in range(12):
        grew = False
        for r in flow:
            rb = _rb(r)
            if _area(rb) <= 0 or _inside(rb, bb) or not _scan_label_ok(r, bb):
                continue
            h = max(1.0, rb[3] - rb[1])
            d = max(12.0, 2.5 * h)
            dx = max(0.0, rb[0] - bb[2], bb[0] - rb[2])
            dy = max(0.0, rb[1] - bb[3], bb[1] - rb[3])
            if dx <= d and dy <= d:
                bb = [min(bb[0], rb[0]), min(bb[1], rb[1]), max(bb[2], rb[2]), max(bb[3], rb[3])]
                grew = True
        if not grew:
            break
    return bb


def _cell_clusters(tc, flow=(), gap=6.0):
    """1.6.8.2: o bang -> cac BANG xep chong theo chieu doc. Chi tach o khe doc (> gap pt) CO 1 doan chu khong phai o
    (vd tieu de "Bang 5.2 ...") nam trong khe va cung cot ngang voi bang; khe giua cac hang cua 1 bang (khong co doan
    nao) KHONG tach (G1 p5 / G2 p3 that: bang 1 khoi giu nguyen)."""
    cs = sorted(tc, key=lambda c: c["bbox"][1])
    x0, x1 = min(c["bbox"][0] for c in cs), max(c["bbox"][2] for c in cs)
    paras = [r["bbox"] for r in flow if r.get("role") != "header_footer"
             and min(r["bbox"][2], x1) - max(r["bbox"][0], x0) > 0.3 * max(1.0, r["bbox"][2] - r["bbox"][0])]
    out, cur, y1 = [], [], None
    for c in cs:
        if cur and c["bbox"][1] > y1 + gap and any(
                y1 - 0.5 <= (b[1] + b[3]) / 2 <= c["bbox"][1] + 0.5 for b in paras):
            out.append(cur)
            cur, y1 = [], None
        cur.append(c)
        y1 = c["bbox"][3] if y1 is None else max(y1, c["bbox"][3])
    if cur:
        out.append(cur)
    return out


def _bg_diagrams(flow, vecs, img_bb, labels_of, gap=10.0):
    """FIX-GREAL A: cum net ve (so do) nam TRONG anh nen nhieu chu -> [(khung so do)], [nhan cua so do]. Cum la so do
    khi co >= 2 nhan, moi nhan <= 60 ky tu (ban dich) va cum < 60 % dien tich anh (khung vien / ke cua hop khong phai)."""
    if not vecs:
        return [], []
    par = list(range(len(vecs)))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for x in range(len(vecs)):
        for y in range(x + 1, len(vecs)):
            a, b = vecs[x], vecs[y]
            if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                par[find(x)] = find(y)
    grp = {}
    for x in range(len(vecs)):
        grp.setdefault(find(x), []).append(vecs[x])
    rects, labs = [], []
    for mem in grp.values():
        bb = [min(v[0] for v in mem), min(v[1] for v in mem), max(v[2] for v in mem), max(v[3] for v in mem)]
        if _area(bb) >= 0.6 * max(_area(img_bb), 1.0):
            continue
        bb = _grow_labels(flow, bb)
        inn, _ch = labels_of(bb)
        if len(inn) < 2 or any(len(_nows(flow[i].get("trans_text") or "")) > 60 for i in inn):
            continue
        rects.append(list(bb))
        labs.extend(i for i in inn if i not in labs)
    return rects, labs


def _figures(flow, objs, graphics, stats, gap=4.0, boxes=None, page_size=None):
    """Vung hinh = anh (tru banner) + cum net ve cham nhau (khoang cach <= gap pt) gop lai. Nhan nam trong vung
    (>= 90% dien tich) chi o trong anh. Vung co anh ma nuot > 400 ky tu -> la nen: tach tung anh rieng; vung chi net ve
    nuot > 120 ky tu -> la khung/hop chu: bo (chu giu la chu). Tra [{bbox, labels, order, vector}]."""
    nodes = []
    for j, o in enumerate(objs):
        if o.get("kind") != "image":
            continue
        if o.get("banner"):
            stats["banner_skipped"] += 1
            continue
        nodes.append(("img", j, list(o["bbox"]), o.get("order", 10 ** 6)))
    for gb in graphics:
        nodes.append(("vec", None, list(gb), None))
    par = list(range(len(nodes)))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    def near(a, b, gap=gap):
        return a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]

    for x in range(len(nodes)):
        for y in range(x + 1, len(nodes)):
            g2 = 10.0 if nodes[x][0] == nodes[y][0] == "vec" else gap  # cac manh net ve cua 1 so do cach nhau
            if near(nodes[x][2], nodes[y][2], g2):
                par[find(x)] = find(y)
    groups = {}
    for x in range(len(nodes)):
        groups.setdefault(find(x), []).append(nodes[x])

    def labels_of(bb):
        inn = [i for i, r in enumerate(flow) if _inside(_rb(r), bb)]
        return inn, sum(len(_nows(flow[i].get("trans_text") or "")) for i in inn)

    def follow_order(bb):
        nxt = [r.get("order", 10 ** 6) for r in flow if r["bbox"][1] >= bb[3] - 1 and
               min(r["bbox"][2], bb[2]) - max(r["bbox"][0], bb[0]) > 0]
        return (min(nxt) - 0.5) if nxt else 10 ** 6

    regs = []
    for mem in groups.values():
        bb = [min(m[2][0] for m in mem), min(m[2][1] for m in mem), max(m[2][2] for m in mem), max(m[2][3] for m in mem)]
        imgs = [m for m in mem if m[0] == "img"]
        bb = _grow_labels(flow, bb)
        if any(objs[m[1]].get("scan_figure") for m in imgs):
            bb = _grow_scan_fig_labels(flow, bb)
        inn, ch = labels_of(bb)
        # vung chi net ve: la SO DO khi moi chu ben trong deu ngan (nhan <= 60 ky tu) va tong <= 400; co doan dai
        # (> 60 ky tu) -> la khung/hop chu (vd hop Case) -> bo, chu giu la chu Word
        short = all(len(_nows(flow[i].get("trans_text") or "")) <= 60 or _narrow_label(flow[i], bb) for i in inn)
        # V168-NEXT-5b (PC eye-read Word G4 p2 that, Hinh 9.8 so do VECTOR 47 nhan / 333 ky tu): 1 nhan dai 65 ky tu
        # ("Phân tách ICAD-L, giải phóng ... (CAD)") lam 'short' sai -> CA so do bi bo, 47 nhan thanh 47 doan Word
        # roi rac. QUY TAC CHUNG: hop chu that da duoc nhan dien o tren (chu dai >= 70%); con lai, chu dai (> 60 ky tu)
        # chiem <= 25% tong chu va >= 6 nhan ngan -> van la SO DO (nhan dai la chu thich trong hinh).
        if not short and inn:
            _ln = [len(_nows(flow[i].get("trans_text") or "")) for i in inn]
            _lc = sum(v for v in _ln if v > 60)
            short = _lc <= 0.25 * max(1, sum(_ln)) and sum(1 for v in _ln if v <= 60) >= 6
        if not imgs and boxes is not None and inn and ch >= _BOX_MIN_CHARS and not any(
                o.get("kind") == "table" and _ov(o["bbox"], bb) > 0 for o in objs):
            lc = sum(len(_nows(flow[i].get("trans_text") or "")) for i in inn
                     if len(_nows(flow[i].get("trans_text") or "")) > 60)
            if lc >= _BOX_LONG_FRAC * ch:
                boxes.append({"bbox": bb, "members": inn})
                stats["boxes"] += 1
                continue
        if ch <= _IMG_ABSORB_MAX_CHARS and (imgs or (short and inn)):
            if imgs:
                od = min(m[3] for m in imgs)
            elif inn:
                od = min(flow[i].get("order", 10 ** 6) for i in inn) - 0.5
            else:
                od = follow_order(bb)
            regs.append({"bbox": bb, "labels": inn, "order": od, "vector": not imgs,
                         "kept_only": bool(imgs) and all(objs[m[1]].get("scan_kept_crop") for m in imgs),
                         "scan_fig": any(objs[m[1]].get("scan_figure") for m in imgs)})
            continue
        stats["bg_regions"] += 1
        for m in imgs:  # vung qua nhieu chu -> nen; anh ben trong van cat rieng neu chinh no it chu
            inn2, ch2 = labels_of(m[2])
            if ch2 <= _IMG_ABSORB_MAX_CHARS:
                regs.append({"bbox": m[2], "labels": inn2, "order": m[3], "vector": False})
            else:
                # 1.6.8.3 M1 (AUDIT 1): anh nen nhieu chu KHONG BAO GIO bi bo khoi Word: dat anh (cat tu trang GOC - khong
                # lap chu da dich), chu dich giu la doan Word ben duoi + dong VANG "chu tren anh giu nguyen ban goc"
                stats["bg_images"] += 1
                stats["bg_images_placed"] = stats.get("bg_images_placed", 0) + 1
                # FIX-GREAL A (Roitt tr.88 G-REAL: so do VECTOR Hinh 2.19 nam trong khung nen tim): cum net ve nho trong
                # anh nen ma moi chu ben trong la NHAN NGAN (<= 60 ky tu) = so do -> giu chu DA DICH cua nhan trong anh
                # (keep_rects), nhan khong lap thanh doan Word; phan con lai cua anh bo lop chu (doan Word da dich).
                _kr, _kl = _bg_diagrams(flow, [m2[2] for m2 in mem if m2[0] == "vec" and _inside(m2[2], m[2], 0.9)],
                                        m[2], labels_of)
                # GATE 1.6.8.4 (doc mat Roitt tr.88): anh nen la KHUNG TOM TAT lon chua nhieu doan than bai
                # dai + so do o cuoi. Dat ca anh nen da go chu truoc cac doan lam trang Word mo dau bang
                # khoang tim trong ~2/3 trang, chu tran 2 trang va chu thich Hinh 2.19 tach khoi so do.
                # Khung nhu vay phai thanh HOP CHU co nen: doan dich chay trong hop, so do cat rieng nam
                # trong hop dung thu tu, chu thich ngoai khung dung ngay sau hop. Bia/anh co it chu ngan
                # khong du dieu kien -> giu duong src_crop M1 nhu cu (khong mat anh bia/bang).
                _long = [i for i in inn2 if i not in _kl
                         and flow[i].get("role") in ("body", "heading", "list_item")
                         and len(_nows(flow[i].get("trans_text") or "")) > 60]
                _long_ch = sum(len(_nows(flow[i].get("trans_text") or "")) for i in _long)
                _pw, _ph = (page_size or [0, 0])[:2]
                # LANE B 1.6.8.4 (Roitt tr.87 that, doc mat + ban ghi cau truc): cung khung tom tat
                # bat dau o CUOI trang truoc chi cao 0.24 trang, 7 doan dai ~1190 ky tu -> nguong cu
                # (cao >= 0.35 trang, >= 1200 ky tu) bo sot, trang Word co anh nen tim trong 1/4 trang
                # + ghi chu vang, chu tom tat chay sau anh va bi cat doi 2 cot. Panel rong ca trang
                # chi can cao >= 0.20 trang; panel hep (sidebar) phai cao >= 0.35 trang. Van can
                # >= 6 doan dai chiem >= 70% chu -> bia/anh trang tri it chu dai giu duong M1.
                _panel = (boxes is not None and _pw > 0 and _ph > 0
                          and ((m[2][2] - m[2][0] >= 0.6 * _pw and m[2][3] - m[2][1] >= 0.20 * _ph)
                               or (m[2][2] - m[2][0] >= 0.25 * _pw and m[2][3] - m[2][1] >= 0.35 * _ph))
                          and len(_long) >= 6 and _long_ch >= 800 and _long_ch >= 0.7 * max(1, ch2)
                          and not any(o.get("kind") == "table" and _inside(o["bbox"], m[2], 0.5)
                                      for o in objs))
                if _panel:
                    _diagrams = []
                    for _rect in _kr:
                        _labs = [i for i in _kl if _inside(_rb(flow[i]), _rect)]
                        _diagrams.append({"bbox": list(_rect), "labels": _labs})
                    # LANE B (Roitt tr.88 that): bbox anh nen keo qua ca chu thich Hinh 2.19 (ban goc
                    # chu thich o NGOAI khung tim, ngay duoi so do) -> chu thich bi hut vao hop.
                    # Chu thich o duoi so do (hoac sat day khung khi khong co so do) khong phai thanh
                    # vien hop: de ngoai, dung ngay sau hop theo thu tu doc cua no.
                    _cap_y = (max(d["bbox"][3] for d in _diagrams) - 1 if _diagrams
                              else m[2][1] + 0.85 * (m[2][3] - m[2][1]))
                    _members = [i for i in inn2 if i not in _kl
                                and flow[i].get("role") != "header_footer"
                                and not (flow[i]["bbox"][1] >= _cap_y and re.match(
                                    r"\s*(Hình|Bảng|Figure|Table)\s+\d",
                                    flow[i].get("trans_text") or ""))]
                    boxes.append({"bbox": list(m[2]), "members": _members,
                                  "panel": True, "shade": "E3E0F2", "diagrams": _diagrams})
                    stats["boxes"] += 1
                    stats["bg_panels"] = stats.get("bg_panels", 0) + 1
                    stats["bg_images_placed"] -= 1
                else:
                    regs.append({"bbox": m[2], "labels": _kl, "order": m[3], "vector": False,
                                 "src_crop": True, "keep_rects": _kr})
    # V168-NEXT-5c: anh cat 'so giu goc' (scan_kept_crop) da nam TRON trong vung hinh scan da noi nhan -> bo vung rieng
    # cua no (anh vung hinh da chua so do; giu ca 2 = LAP so trong Word)
    _sf = [g for g in regs if g.get("scan_fig")]
    if _sf:
        regs = [g for g in regs if not (g.get("kept_only") and any(_inside(g["bbox"], f["bbox"], 0.9) for f in _sf))]
    # 2 vung khong duoc cung nuot 1 nhan (vung long nhau) -> nhan thuoc vung nho nhat
    owner = {}
    for gi, g in enumerate(regs):
        for i in g["labels"]:
            if i not in owner or _area(regs[owner[i]]["bbox"]) > _area(g["bbox"]):
                owner[i] = gi
    for gi, g in enumerate(regs):
        g["labels"] = [i for i in g["labels"] if owner.get(i) == gi]
    # 1.6.8.2 (PC 12-08 Roitt tr.15 Hinh 2.18): vung hinh (khung net ve quanh hinh + chu thich) chum MOT PHAN 1 doan
    # chu KHONG phai nhan cua no (chu thich hinh rong hon khung) -> anh cat ra chua nua chu thich, doan do lai vao Word
    # lan nua = LAP + chu bi cat cut. QUY TAC CHUNG: doan khong phai nhan nam o MEP DUOI (hoac MEP TREN) vung -> cat
    # vung den sat mep doan; chi cat khi moi nhan van nam tron trong vung (khong lam mat chu trong anh).
    lab_all = {i for g in regs for i in g["labels"]}
    # (PC 12-08 Chapel tr.118 trang mo chuong): anh TRANG TRI lon nam DUOI chu (muc luc chuong de len anh) -> >= 3 doan
    # khong phai nhan cham vung = anh nen duoi chu, khong phai hinh. Cat vung den truoc mep trai cua chu (giu phan anh
    # khong co chu), nha cac 'nhan' ben phai mep cat ve dong chu binh thuong. Phan con lai qua hep (< 20%) -> bo vung
    # (chu ve dong chu, anh trang tri khong vao Word) - khong bao gio lap chu.
    for g in regs:
        bb = g["bbox"]
        # chi anh TRAN RA NGOAI trang (anh trang tri tran le, > 5 pt) - hinh that cua sach nam trong trang
        if not page_size or not (bb[0] < -5 or bb[1] < -5 or bb[2] > page_size[0] + 5 or bb[3] > page_size[1] + 5):
            continue
        over = [i for i, r in enumerate(flow) if i not in lab_all and _ov(_rb(r), bb) > 0 and not _inside(_rb(r), bb)]
        if len(over) < 3:
            continue
        cut = min(_rb(flow[i])[0] for i in over + list(g["labels"])) - 0.5
        # phan anh con lai NAM TRONG TRANG phai rong >= 15% be ngang trang; hep hon = dai trang tri sat le (Chapel
        # tr.118: 48 pt / 595) -> bo (dai doc cao ca trang se day het chu sang trang sau; khong co chu nao trong no)
        if min(cut, page_size[0]) - max(bb[0], 0.0) >= 0.15 * page_size[0]:
            g["bbox"] = [bb[0], bb[1], cut, bb[3]]
            g["labels"] = [i for i in g["labels"] if _inside(_rb(flow[i]), g["bbox"])]
            stats["fig_under_text_cut"] += 1
        else:
            g["labels"] = []
            g["drop"] = True
            stats["fig_under_text_drop"] += 1
    regs = [g for g in regs if not g.get("drop")]
    lab_all = {i for g in regs for i in g["labels"]}
    for g in regs:
        bb = list(g["bbox"])
        for i, r in enumerate(flow):
            if i in lab_all:
                continue
            rb = _rb(r)
            if _ov(rb, bb) <= 0 or _inside(rb, bb):
                continue
            h = bb[3] - bb[1]
            if h <= 0:
                continue
            nb = list(bb)
            if rb[1] > bb[1] + 0.5 * h:        # doan o nua duoi vung -> mep duoi = tren doan
                nb[3] = rb[1] - 0.5
            elif rb[3] < bb[3] - 0.5 * h:      # doan o nua tren -> mep tren = duoi doan
                nb[1] = rb[3] + 0.5
            else:
                continue
            if nb[3] - nb[1] < 0.3 * h:
                continue
            # dai cat bo (giua mep cu va mep moi) khong duoc chua net ve / anh nao cua hinh (tru khung bao ca vung) -
            # neu co -> cat se lam mat 1 phan hinh -> KHONG cat (vd Roitt tr.3: nhan '(a)' sat dinh so do)
            # chi doan nam TRON chieu doc trong vung (chi loi ra 2 ben = chu thich/doan rong hon khung hinh); doan loi
            # ra mep tren/duoi (nhan sat mep, vd Roitt tr.3 '(a)' dinh so do) -> giu nhu cu, khong cat vao hinh
            _vin = min(rb[3], bb[3]) - max(rb[1], bb[1])
            if _vin < 0.95 * max(0.1, rb[3] - rb[1]):
                continue
            if all(_inside(_rb(flow[j]), nb) for j in g["labels"]):
                bb = nb
                stats["fig_trimmed"] += 1
        g["bbox"] = bb
    return regs


def plan(struct, lang="vi"):
    """Ke hoach Word (thuần du lieu, de kiem): danh sach muc theo trang + danh sach cho vang."""
    pages = struct.get("pages") or {}
    items, spots, stats = [], [], Counter()
    _spot_seen = set()

    def add_spot(sp, dst=None):
        # FIX-PC2: 1 cho vang = 1 muc 'Can soat' (ho so, ly do): 1 o bang / 1 doan co
        # nhieu khung vang cung ly do (moi tu vang 1 khung) truoc day ra nhieu dong
        # giong het nhau (vd 'Metronidazol...' 8 lan). Gop theo (trang, ly do, chu, cho, ho so);
        # giu khung dau tien de ghi chu len manh vang. Tra False khi da co.
        key = (sp["page"], sp["why"], sp.get("text") or "", sp["where"], sp.get("rec"))
        if key in _spot_seen:
            return False
        _spot_seen.add(key)
        if dst is not None:
            dst.append(sp)
        spots.append(sp)
        return True
    # B2 (1.6.8.4): chi dong LAP qua nhieu trang hoac so trang moi la dau/
    # chan trang Word. Dong chi co o 1 trang (vd "WILEY Blackwell" o bia)
    # -> chu thuong cua trang do, khong thanh chan trang. Chi ap dung khi
    # ban ghi co >= 3 trang (du bang chung lap hay khong).
    if len(pages) >= 3:
        import re as _re

        def _hf_norm(t):
            return _re.sub(r"\d+", "#", " ".join(str(t or "").split())).lower()

        _hf_pages = {}
        for _pn, _pg in pages.items():
            for _r in _pg.get("records") or []:
                if _r.get("role") == "header_footer":
                    _hf_pages.setdefault(_hf_norm(_r.get("src_text") or _r.get("trans_text")), set()).add(_pn)
        for _pg in pages.values():
            for _r in _pg.get("records") or []:
                if _r.get("role") != "header_footer":
                    continue
                _t = str(_r.get("src_text") or _r.get("trans_text") or "").strip()
                if _re.fullmatch(r"[\d\s.,:;/()%+\-–—ivxlcIVXLC]+", _t or " "):
                    continue  # so trang
                if len(_hf_pages.get(_hf_norm(_t), ())) <= 1:
                    _r["role"] = "body"
                    stats["hf_single_page_demoted"] += 1
    figs = {}
    for pn, pg in pages.items():  # hop chu truoc (cap de muc khong tinh tieu de hop)
        recs = pg.get("records") or []
        flow = [r for r in recs if r.get("role") not in _SKIP_ROLES]
        bx = []
        figs[pn] = (_figures(flow, [dict(o) for o in (pg.get("objects") or [])], pg.get("graphics") or [], stats,
                             boxes=bx, page_size=[float(v) for v in (pg.get("size") or [595, 842])]), bx)
        pg["_boxes"] = [{"bbox": b["bbox"]} for b in bx]
    levels = _heading_levels(pages)
    for pg in pages.values():
        pg.pop("_boxes", None)
    for pn in sorted(pages, key=lambda k: int(k)):
        pg = pages[pn]
        n = int(pn)
        recs = pg.get("records") or []
        objs = [dict(o) for o in (pg.get("objects") or [])]
        flow = [r for r in recs if r.get("role") not in _SKIP_ROLES]
        cells = [r for r in recs if r.get("role") == "table_cell"]
        # 1.6.8.2 (PC 12-08 Chapel tr.120, Truyen nhiem tr.19 that): 1 doi tuong bang cua PDF gom 2 BANG xep chong
        # (Bang 5.1 + Bang 5.2) -> khung = hop ca 2 bang + doan than bai cot ben -> luoi o khong dung duoc -> CA vung
        # thanh anh + doan than bai lai vao Word lan nua = LAP chu. QUY TAC CHUNG: tach o khe doc co doan chu (tieu de
        # bang) - moi cum 1 bang rieng (khung = hop o cua cum), bang sau dung NGAY SAU tieu de cua no.
        _ob = []
        for o in objs:
            if o.get("kind") == "table" and not o.get("image_only"):
                _tc = [c for c in cells if c["id"] in set(o.get("cells") or [])] or cells
                _cl = _cell_clusters(_tc, flow) if len(_tc) > 1 else [_tc]
                if len(_cl) > 1:
                    for _k, _tcc in enumerate(_cl):
                        _bb = [min(c["bbox"][0] for c in _tcc), min(c["bbox"][1] for c in _tcc),
                               max(c["bbox"][2] for c in _tcc), max(c["bbox"][3] for c in _tcc)]
                        o2 = dict(o, bbox=_bb, cells=[c["id"] for c in _tcc])
                        if _k:
                            _y0 = max(c["bbox"][3] for c in _cl[_k - 1])
                            _cap = [r.get("order", 10 ** 6) for r in flow if r.get("role") != "header_footer"
                                    and _y0 - 0.5 <= (r["bbox"][1] + r["bbox"][3]) / 2 <= _bb[1] + 0.5
                                    and min(r["bbox"][2], _bb[2]) - max(r["bbox"][0], _bb[0]) > 0]
                            if _cap:
                                o2["order"] = max(_cap) + 0.01
                        _ob.append(o2)
                    stats["table_split"] += 1
                    continue
            _ob.append(o)
        objs = _ob
        ph = float((pg.get("size") or [595, 842])[1])
        hf_recs = [r for r in recs if r.get("role") == "header_footer"]
        pit = {"kind": "page", "page": n, "hf_head": [], "hf_foot": [], "spots": []}
        for r in sorted(hf_recs, key=lambda r: (round(r["bbox"][1] / 4), r["bbox"][0])):
            (pit["hf_head"] if (r["bbox"][1] + r["bbox"][3]) / 2 < ph / 2 else pit["hf_foot"]).append(r)
            stats["header_footer_in_header"] += 1
            for fr in r.get("flag_rects") or []:
                add_spot({"page": n, "why": fr[4], "text": r.get("trans_text") or "", "where": "header",
                          "rec": r["id"]}, pit["spots"])
        items.append(pit)
        regs, boxes = figs[pn]
        absorbed = set()
        for g in regs:
            absorbed.update(g["labels"])
        for b in boxes:  # nhan so do trong khung tom tat: chi o trong anh so do, khong thanh doan Word
            for d in b.get("diagrams") or []:
                absorbed.update(d.get("labels") or [])
        # LD-C0 (lane D 1.6.8.2, G5 p3 'Tiem lan 4'): bang SCAN (image_only -> luon la anh bang) ma 1 o bi gan role
        # body vi loi ra mep bang (>= 50 % nam trong khung) -> truoc day: nua o trong anh bang + o do thanh doan Word
        # = LAP. Hut o do vao anh bang (noi khung), khong con doan Word rieng.
        for o in objs:
            if o.get("kind") != "table" or not o.get("image_only"):
                continue
            ob = list(o["bbox"])
            for x, r in enumerate(flow):
                if x in absorbed or r.get("role") not in ("body", "number", "table_cell"):
                    continue
                rb = _rb(r)
                if _area(rb) > 0 and not _inside(rb, ob) and _ov(rb, ob) >= 0.5 * _area(rb) \
                        and len(_nows(r.get("trans_text") or "")) <= 60:
                    ob = [min(ob[0], rb[0]), min(ob[1], rb[1]), max(ob[2], rb[2]), max(ob[3], rb[3])]
                    absorbed.add(x)
                    stats["table_img_absorbed"] += 1
            o["bbox"] = ob
        for b in boxes:
            b["members"] = [i for i in b["members"] if i not in absorbed]
        in_box = {i: bi for bi, b in enumerate(boxes) for i in b["members"]}
        seq = []
        for i, r in enumerate(flow):
            seq.append((r.get("order", 10 ** 6), r["bbox"][1], r["bbox"][0], "r", i))
        for j, o in enumerate(objs):
            if o.get("kind") == "table":
                seq.append((o.get("order", 10 ** 6), o["bbox"][1], o["bbox"][0], "o", j))
        for gi, g in enumerate(regs):
            seq.append((g["order"], g["bbox"][1], g["bbox"][0], "g", gi))
        pw = float((pg.get("size") or [595, 842])[0])
        for bi, b in enumerate(boxes):
            bb = b["bbox"]
            mo = [flow[i].get("order", 10 ** 6) for i in b["members"]] or [10 ** 6]
            if bb[2] - bb[0] >= 0.6 * pw:
                # hop rong ca trang (G4 p4 'Case 9.7' cuoi trang): dung SAU moi chu nam tren no, TRUOC chu nam duoi no
                above = [flow[i].get("order", 10 ** 6) for i in range(len(flow)) if i not in in_box
                         and flow[i]["bbox"][3] <= bb[1] + 2 and flow[i].get("role") != "header_footer"]
                above += [g["order"] for g in regs if g["bbox"][3] <= bb[1] + 2]
                od = (max(above) + 0.5) if above else (min(mo) - 0.5)
            else:
                od = min(mo) - 0.5
            seq.append((od, bb[1], bb[0], "b", bi))
        seq = [x for x in seq if not (x[3] == "r" and x[4] in in_box)]
        seq.sort()
        # doan noi vat cot: nua a keo NGAY cac nua b cung ma (Word: 1 doan, cau khong bi cat); nua b chi dung rieng
        # khi khong co nua a hop le tren trang (bi nuot vao hinh / la cong thuc / dau-chan trang)
        a_ok = {(flow[x].get("join") or {}).get("id") for x in range(len(flow))
                if (flow[x].get("join") or {}).get("part") == "a" and x not in absorbed
                and flow[x].get("role") not in ("formula", "header_footer")}
        bparts, pulled = {}, set()
        for x, rr in enumerate(flow):
            jj = rr.get("join") or {}
            if jj.get("part") == "b" and jj.get("id") in a_ok and x not in absorbed \
                    and rr.get("role") not in ("formula", "header_footer"):
                bparts.setdefault(jj["id"], []).append(x)
        pullable = {x for v in bparts.values() for x in v}
        def _table_item(o, tc):
            g = None if o.get("image_only") else _table_grid(tc)
            if g:
                nrows, ncols, placed, widths = g
                it = {"kind": "table", "page": n, "bbox": o["bbox"], "nrows": nrows, "ncols": ncols,
                      "widths": widths, "cells": []}
                for r0, c0, r1, c1, c in placed:
                    cs = []
                    for fr in c.get("flag_rects") or []:
                        add_spot({"page": n, "why": fr[4], "text": c.get("trans_text") or "",
                                  "where": "table", "rec": c["id"]}, cs)
                    it["cells"].append({"r0": r0, "c0": c0, "r1": r1, "c1": c1, "rec": c, "spots": cs})
                stats["tables"] += 1
            else:
                _tk = "table_img_scan" if o.get("image_only") else "table_img"
                it = {"kind": "table_image", "page": n, "bbox": o["bbox"], "spots": [], "note_key": _tk}
                add_spot({"page": n, "why": "table_img", "text": _n(lang, _tk), "where": "table_img"},
                         it["spots"])
                for c in tc:
                    for fr in c.get("flag_rects") or []:
                        add_spot({"page": n, "why": fr[4], "text": c.get("trans_text") or "",
                                  "where": "table_img", "rec": c["id"]}, it["spots"])
                stats["table_images"] += 1
            items.append(it)

        for _o, _y, _x, k, i in seq:
            if k == "b":
                b = boxes[i]
                mem = sorted(b["members"], key=lambda x: (flow[x].get("order", 10 ** 6), flow[x]["bbox"][1]))
                # hinh ve ben trong hop (para_record graphics_inner): vung hinh nhu tren trang, chi tren chu trong hop
                inner = []
                gin = pg.get("graphics_inner") or {}
                for gi, gb in enumerate(pg.get("graphics") or []):
                    if _inside(gb, b["bbox"], 0.9):
                        inner.extend(gin.get(str(gi)) or [])
                sub = [flow[x] for x in mem]
                if b.get("panel"):
                    # So do da duoc nhan dien tu cum net ve trong anh nen; khong do lai graphics_inner
                    # (se tao anh trung va nhan thanh doan roi). Dat so do sau chu nam tren no, truoc
                    # chu nam duoi no trong cung khung; khong co chu duoi -> cuoi hop, truoc chu thich.
                    sregs = []
                    for d in b.get("diagrams") or []:
                        nxt = [flow[x].get("order", 10 ** 6) for x in mem
                               if flow[x]["bbox"][1] >= d["bbox"][3] - 1]
                        od = (min(nxt) - 0.5) if nxt else (
                            max([flow[x].get("order", 10 ** 6) for x in mem] or [0]) + 0.5)
                        sregs.append({"bbox": d["bbox"], "labels": [], "labels_flow": d.get("labels") or [],
                                      "order": od, "vector": True})
                else:
                    sregs = _figures(sub, [], inner, stats) if inner else []
                    for ib in inner:  # cum ve khong nhan, khong chu, khong nam trong vung nao -> van la hinh (khong mat)
                        if not any(_inside(ib, g["bbox"], 0.5) for g in sregs) and not any(
                                _ov(r["bbox"], ib) > 0 for r in sub):
                            sregs.append({"bbox": ib, "labels": [], "order": None, "vector": True})
                sabs = {mem[j] for g in sregs for j in g["labels"]}
                for g in sregs:
                    if g["order"] is None or g["order"] >= 10 ** 6:
                        nxt = [flow[x].get("order", 10 ** 6) for x in mem if flow[x]["bbox"][1] >= g["bbox"][3] - 1]
                        g["order"] = (min(nxt) - 0.5) if nxt else 10 ** 6
                seqb = [((flow[x].get("order", 10 ** 6), flow[x]["bbox"][1]), "r", x) for x in mem if x not in sabs]
                seqb += [((g["order"], g["bbox"][1]), "g", g) for g in sregs]
                seqb.sort(key=lambda t: t[0])
                paras = []
                first_rec = next((x for _k, kk, x in seqb if kk == "r"), None)
                for _k, kk, x in seqb:
                    if kk == "g":
                        g = x
                        it = {"kind": "image", "page": n, "bbox": g["bbox"], "spots": [], "vector": True}
                        for j in g["labels"]:
                            for fr in sub[j].get("flag_rects") or []:
                                add_spot({"page": n, "why": fr[4], "text": sub[j].get("trans_text") or "",
                                          "where": "image", "rec": sub[j]["id"]}, it["spots"])
                        for j in g.get("labels_flow") or []:
                            for fr in flow[j].get("flag_rects") or []:
                                add_spot({"page": n, "why": fr[4], "text": flow[j].get("trans_text") or "",
                                          "where": "image", "rec": flow[j]["id"]}, it["spots"])
                        stats["images"] += 1
                        stats["box_images"] += 1
                        stats["labels_in_images"] += len(g["labels"]) + len(g.get("labels_flow") or [])
                        paras.append(it)
                        continue
                    r = flow[x]
                    if r.get("role") == "header_footer":
                        continue  # FIX-PC1: o dau/chan trang that cua section (khong bo, khong lap)
                    paras.append({"kind": "para", "page": n, "role": r.get("role"), "recs": [r], "level": 0,
                                  "box_title": x == first_rec and len(_nows(r.get("trans_text") or "")) <= 90})
                    for fr in r.get("flag_rects") or []:
                        add_spot({"page": n, "why": fr[4], "text": r.get("trans_text") or "", "where": "text",
                                  "rect": fr[:4], "rec": r["id"]})
                    stats["paragraph_records"] += 1
                items.append({"kind": "box", "page": n, "bbox": b["bbox"], "paras": paras,
                              "panel": bool(b.get("panel")), "shade": b.get("shade")})
                continue
            if k == "g":
                g = regs[i]
                labs = [flow[x] for x in g["labels"]]
                it = {"kind": "image", "page": n, "bbox": g["bbox"], "spots": [], "vector": g["vector"],
                      "lab_rects": [_rb(r) for r in labs], "src_crop": bool(g.get("src_crop")),
                      "keep_rects": list(g.get("keep_rects") or [])}
                for r in labs:
                    for fr in r.get("flag_rects") or []:
                        add_spot({"page": n, "why": fr[4], "text": r.get("trans_text") or "", "where": "image",
                                  "rec": r["id"]}, it["spots"])
                stats["images"] += 1
                stats["labels_in_images"] += len(labs)
                items.append(it)
                continue
            if k == "o":
                o = objs[i]
                if o["kind"] == "table":
                    tc = [c for c in cells if c["id"] in set(o.get("cells") or [])] or cells
                    _table_item(o, tc)
                continue
            if i in absorbed:
                continue
            r = flow[i]
            role = r.get("role")
            fl = r.get("flag_rects") or []
            if role == "header_footer":
                continue  # FIX-PC1: o dau/chan trang that cua section (khong bo, khong lap)
            if role == "formula":
                it = {"kind": "formula", "page": n, "bbox": r["bbox"], "rec": r, "spots": []}
                for fr in fl:
                    add_spot({"page": n, "why": fr[4], "text": r.get("trans_text") or "", "where": "formula",
                              "rec": r["id"]}, it["spots"])
                stats["formulas"] += 1
                items.append(it)
                continue
            j = r.get("join") or {}
            if j.get("part") == "b" and i in pullable:
                continue  # se / da ghep vao doan cua nua a
            recs_it = [r]
            if j.get("part") == "a":
                for bi in bparts.get(j.get("id"), []):
                    if bi not in pulled:
                        recs_it.append(flow[bi])
                        pulled.add(bi)
                        stats["joins_merged"] += 1
            elif j.get("part") == "b":
                stats["joins_unmerged"] += 1
            nl = _numbered_heading(r)
            if nl and role != "heading":
                role = "heading"
                stats["numbered_headings"] += 1
            it = {"kind": "para", "page": n, "role": role, "recs": recs_it,
                  "level": (nl or levels.get(_hkey(r), 2)) if role == "heading" else 0}
            items.append(it)
            for rr in recs_it:
                for fr in rr.get("flag_rects") or []:
                    add_spot({"page": n, "why": fr[4], "text": rr.get("trans_text") or "", "where": "text",
                              "rect": fr[:4], "rec": rr["id"]})
                stats["paragraph_records"] += 1
    _caption_adjacency(items, stats)
    _set_crops(items, stats, {int(k): list(v.get("graphics") or []) for k, v in pages.items()})
    return {"items": items, "spots": spots, "stats": dict(stats)}


def _caption_adjacency(items, stats):
    """1.6.8.6: hinh -> nhan ngan -> chu thich (Hình/Fig./Bảng/Table) thi
    dua chu thich len ngay sau hinh, nhan ngan xuong sau chu thich. Truoc
    day 6 chu thich bi nhan chen giua, doc Word lech thu tu. Chi doi khi
    nhan that ngan (<=40 ky tu, khong ket cau) va doan ke la chu thich ro."""
    import re as _re

    def _text(it):
        if it.get("kind") != "para":
            return ""
        return " ".join((r.get("trans_text") or r.get("src_text") or "")
                        for r in it.get("recs") or []).strip()

    i = 0
    while i + 2 < len(items):
        a, b, c = items[i], items[i + 1], items[i + 2]
        tb, tc = _text(b), _text(c)
        if (a.get("kind") in ("image", "table_image")
                and a.get("page") == b.get("page") == c.get("page")
                and 0 < len(tb) <= 40 and not _re.search(r"[.!?]\s*$", tb)
                and _re.match(r"(?i)(hình|fig\.?|figure|bảng|table)\s*[\dIVX]", tc)):
            items[i + 1], items[i + 2] = c, b
            stats["caption_adjacency"] += 1
            i += 3
        else:
            i += 1
    return items


CROP_PAD = 2.0
_HYPHENS = ("-", "\u2010", "\u2011")


def _set_crops(items, stats=None, graphics=None, pad=CROP_PAD):
    """LD-C0 (lane D 1.6.8.2): khung cat anh = bbox hinh + le 2 pt. Truoc day le 2 pt cat vao mep tren/duoi cua chu
    CON LA CHU WORD sat hinh (nhan truc C5 tr.6, so truc R2 tr.11) -> mau chu cut trong anh + chu do lai co trong Word.
    Nay: ben nao le cham 1 ban ghi chu Word hoac net ve khac (nam HOAN TOAN ngoai bbox o ben do) thi le ben do dung truoc ban ghi.
    Khong bao gio thu nho vao bbox hinh (khong mat net hinh)."""
    words = {}
    for it in items:
        k = it.get("kind")
        if k == "para":
            words.setdefault(it["page"], []).extend(_rb(r) for r in it["recs"])
        elif k == "box":
            for p in it.get("paras") or []:
                if p["kind"] == "para":
                    words.setdefault(it["page"], []).extend(_rb(r) for r in p["recs"])
        elif k == "table":
            words.setdefault(it["page"], []).extend(_rb(c["rec"]) for c in it["cells"])
    for pn, gl in (graphics or {}).items():  # net ve NGOAI hinh (vd thanh mui ten ngay duoi hinh C5 tr.6): le khong cat vao
        words.setdefault(pn, []).extend(list(g[:4]) for g in gl if len(g) >= 4)
    pics = [x for t in items for x in ([t] + [p for p in t.get("paras") or [] if p.get("kind") == "image"])
            if x.get("kind") in ("image", "formula", "table_image")]
    for it in pics:
        bb = it["bbox"]
        c = [bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad]
        # mep hinh do NHAN CHU tao ra (khung chu da tron glyph): khong can le 2 pt (le se cat vao net ve sat ben ngoai,
        # vd C5 tr.6 thanh mui ten ngay duoi hang nhan truc)
        for lr in it.get("lab_rects") or ():
            if abs(lr[3] - bb[3]) < 0.2:
                c[3] = bb[3] + 0.5
            if abs(lr[1] - bb[1]) < 0.2:
                c[1] = bb[1] - 0.5
            if abs(lr[0] - bb[0]) < 0.2:
                c[0] = bb[0] - 0.5
            if abs(lr[2] - bb[2]) < 0.2:
                c[2] = bb[2] + 0.5
        for rb in words.get(it["page"], ()):
            # nen vang cua chu da to rong hon khung chu ~1.5 pt -> giu khoang 1.6 pt
            if _ov([rb[0] - 1.6, rb[1] - 1.6, rb[2] + 1.6, rb[3] + 1.6], c) <= 0:
                continue
            if rb[1] >= bb[3]:
                c[3] = max(bb[3], min(c[3], rb[1] - 1.6))
            elif rb[3] <= bb[1]:
                c[1] = min(bb[1], max(c[1], rb[3] + 1.6))
            elif rb[0] >= bb[2]:
                c[2] = max(bb[2], min(c[2], rb[0] - 1.6))
            elif rb[2] <= bb[0]:
                c[0] = min(bb[0], max(c[0], rb[2] + 1.6))
        if c != [bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad] and stats is not None:
            stats["crop_pad_trimmed"] += 1
        it["crop"] = c


def _run_flagged(run, rects):
    b = run.get("bbox")
    if not b:
        return False
    for fr in rects:
        if _ov(b, fr) >= 0.3 * max(1e-6, min(_area(b), _area(fr))):
            return True
    return False


def para_runs(rec):
    """Manh chu cua 1 ho so: [(text, bold, italic, script, yellow)]. Khong co trans_runs -> 1 manh, kieu ho so."""
    rects = [fr[:4] for fr in rec.get("flag_rects") or []]
    runs = rec.get("trans_runs")
    st = rec.get("style") or {}
    if not runs:
        t = _xml_safe(rec.get("trans_text") or rec.get("src_text") or "")
        return [(t, bool(st.get("bold")), bool(st.get("italic")), None, bool(rects))]
    out = [(_xml_safe(x.get("text") or ""), bool(x.get("bold")), bool(x.get("italic")), x.get("script"), _run_flagged(x, rects))
           for x in runs]
    out = [o for o in out]
    if rects and not any(o[4] for o in out):  # co co vang nhung khong manh nao cham khung -> vang ca doan
        out = [(t, b, i, s, True) for t, b, i, s, _y in out]
    while out and not out[-1][0].strip():
        out.pop()
    return out


# ------------------------------------------------------------------ dung file
def _set_font(run, name=FONT):
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    run.font.name = name
    rPr = run._element.get_or_add_rPr()
    rf = rPr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rPr.append(rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), name)


# S5 (1.6.8.6): nho dem anh cat Word theo (file, co, gio sua, trang, khung,
# dpi, strip, keep) - xuat lai Word khong render lai tung hinh; chuan bi
# song song bang worker mo PDF rieng (fitz khong dung chung doc giua luong).
import threading as _wf_threading

_CROP_CACHE = {}
_CROP_LOCK = _wf_threading.Lock()
_CROP_BYTES = [0]
_CROP_CAP = 64 * 1024 * 1024
crop_cache_stats = {"hit": 0, "miss": 0}


def _crop_key(pdf, page_no, bbox, dpi, pad, crop, strip_text, keep):
    try:
        name = getattr(pdf, "name", "") or ""
        st = os.stat(name) if name and os.path.exists(name) else None
        sig = (os.path.abspath(name), st.st_size, st.st_mtime_ns) if st else (name,)
        return (sig, int(page_no),
                tuple(round(float(v), 1) for v in (crop or bbox)[:4]),
                int(dpi), float(pad), bool(strip_text),
                tuple(tuple(round(float(v), 1) for v in k[:4]) for k in (keep or ())))
    except Exception:  # noqa: BLE001
        return None


def prefetch_crops(pdf_path, src_pdf_path, items, dpi=DPI, workers=2):
    """Chuan bi song song cac anh cat cua ke hoach Word vao nho dem.
    Tra so anh da chuan bi; loi tung anh bi bo qua (build cat lai nhu cu)."""
    jobs = []

    def _collect(its):
        for it in its or []:
            if it.get("kind") in ("image", "formula", "table_image"):
                jobs.append(it)
            if it.get("kind") == "box":
                _collect(it.get("paras"))

    _collect(items)
    if len(jobs) < 2:
        return 0
    from concurrent.futures import ThreadPoolExecutor

    def _one(it):
        import fitz  # noqa: PLC0415

        _from_src = bool(it.get("src_crop")) and src_pdf_path
        path = src_pdf_path if _from_src else pdf_path
        doc = fitz.open(path)
        try:
            _keep = it.get("keep_rects") if it.get("src_crop") else None
            if _keep:
                _crop_png(doc, it["page"], it["bbox"], dpi, crop=it.get("crop"),
                          strip_text=True, keep=_keep)
            else:
                _crop_png(doc, it["page"], it["bbox"], dpi, crop=it.get("crop"),
                          strip_text=_from_src)
            return 1
        except Exception:  # noqa: BLE001
            return 0
        finally:
            doc.close()

    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
        return sum(ex.map(_one, jobs))


def _crop_png_uncached(pdf, page_no, bbox, dpi=DPI, pad=2.0, crop=None, strip_text=False, keep=None):
    """strip_text (FIX-GREAL A): anh nen nhieu chu cat tu trang GOC -> bo LOP CHU (giu anh, net ve, shading) truoc khi
    cat - chu da la doan Word da dich ben duoi (truoc: anh mang ca ~3.800 ky tu tieng Anh, Roitt tr.88 G-REAL). Cung
    cach go chu da dung o _redact_backgrounds (pdf_translate, FIXEYE-1). Loi -> cat nhu cu."""
    import fitz  # noqa: PLC0415

    pg = pdf[page_no - 1]
    if crop:  # LD-C0: khung cat da tinh san (_set_crops: le khong cham chu Word)
        r = fitz.Rect(*crop[:4]) & pg.rect
    else:
        r = fitz.Rect(bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad) & pg.rect
    if strip_text:
        tmp = None
        try:
            tmp = fitz.open()
            tmp.insert_pdf(pdf, from_page=page_no - 1, to_page=page_no - 1)
            tp = tmp[0]
            if keep:
                # chi go chu NGOAI khung so do (keep): tung span co tam nam ngoai moi khung keep
                _kr = [fitz.Rect(*k[:4]) for k in keep]
                for _b in tp.get_text("dict")["blocks"]:
                    for _l in _b.get("lines") or ():
                        for _s in _l.get("spans") or ():
                            _sr = fitz.Rect(_s["bbox"])
                            _c = fitz.Point((_sr.x0 + _sr.x1) / 2, (_sr.y0 + _sr.y1) / 2)
                            if _s.get("text", "").strip() and not any(k.contains(_c) for k in _kr):
                                tp.add_redact_annot(_sr, fill=False)
            else:
                tp.add_redact_annot(tp.rect, fill=False)
            tp.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
            pix = tp.get_pixmap(clip=r, dpi=dpi, alpha=False, annots=False)
            return pix.tobytes("png"), r.width
        except Exception:  # noqa: BLE001 - go chu loi -> cat nhu cu (khong mat anh)
            pass
        finally:
            if tmp is not None:
                tmp.close()
    pix = pg.get_pixmap(clip=r, dpi=dpi, alpha=False)
    return pix.tobytes("png"), r.width


def _crop_png(pdf, page_no, bbox, dpi=DPI, pad=2.0, crop=None, strip_text=False, keep=None):
    """S5: ban co nho dem cua _crop_png_uncached (ket qua y het)."""
    key = _crop_key(pdf, page_no, bbox, dpi, pad, crop, strip_text, keep)
    if key is not None:
        with _CROP_LOCK:
            hit = _CROP_CACHE.get(key)
        if hit is not None:
            crop_cache_stats["hit"] += 1
            return hit
    crop_cache_stats["miss"] += 1
    out = _crop_png_uncached(pdf, page_no, bbox, dpi=dpi, pad=pad, crop=crop,
                             strip_text=strip_text, keep=keep)
    if key is not None and out and out[0]:
        with _CROP_LOCK:
            if _CROP_BYTES[0] + len(out[0]) > _CROP_CAP:
                _CROP_CACHE.clear()
                _CROP_BYTES[0] = 0
            _CROP_CACHE[key] = out
            _CROP_BYTES[0] += len(out[0])
    return out


def _shade(cell, fill):
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), fill)
    tcPr.append(sh)


def _panel_table_format(table):
    """Khung tom tat lon: khong vien bang, cho phep hang tach qua trang (chu dai hon 1 trang Word
    khong bi day ca khoi sang trang sau de lai khoang trong)."""
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        borders.append(el)
    tblPr.append(borders)
    trPr = table.rows[0]._tr.get_or_add_trPr()
    cant = OxmlElement("w:cantSplit")
    cant.set(qn("w:val"), "false")
    trPr.append(cant)


def _mark_header_row(table):
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    trPr = table.rows[0]._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)


def build_docx(struct_path, pdf_path, out_path, opts=None):
    from . import stage_timing as _st  # S10 chi do
    with _st.stage("write"):
        return _build_docx_impl(struct_path, pdf_path, out_path, opts)


def _build_docx_impl(struct_path, pdf_path, out_path, opts=None):
    """Dung .docx chay. Tra report: {ok, path, stats, spots, errors, checks}. Ghi tam roi doi ten (khong hong file cu)."""
    from docx import Document  # noqa: PLC0415
    from docx.enum.section import WD_SECTION  # noqa: PLC0415
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_TAB_ALIGNMENT  # noqa: PLC0415
    from docx.shared import Pt, RGBColor  # noqa: PLC0415
    import fitz  # noqa: PLC0415

    opts = opts or {}
    lang = opts.get("lang") or "vi"
    dpi = int(opts.get("dpi") or DPI)
    # V168-NEXT-2: song ngu = sau moi doan/o dich them DONG GOC (xam, nghieng, nho, KHONG vang); dau/chan trang chi ban dich
    bilingual = bool(opts.get("bilingual"))
    report = {"ok": False, "path": None, "errors": [], "stats": {}, "spots": []}
    struct = json.load(open(struct_path, encoding="utf-8")) if isinstance(struct_path, str) else struct_path
    from . import word_extras as WX  # noqa: PLC0415 - 0b (j)-(n)

    if opts.get("pages"):  # (m) khoang trang / 1 chuong: chi cac trang chon (so trang sach giu nguyen)
        struct = WX.filter_struct(struct, opts["pages"])
        if not struct.get("pages"):
            report["errors"].append("pages: khong co trang nao trong khoang chon")
            return report
    font = opts.get("font") if opts.get("font") in WX.FONT_CHOICES else FONT
    _wf_set_font = globals()["_set_font"]

    def _set_font(run, name=None):  # (j) font chon (mac dinh Times New Roman = nhu cu)
        _wf_set_font(run, name or font)

    _par_src = {}  # (n) w:p -> (trang, chu goc) de luu ban do nhap nguoc
    pl = plan(struct, lang)
    report["stats"] = pl["stats"]
    report["spots"] = pl["spots"]
    # S5 (1.6.8.6): chuan bi song song anh cat vao nho dem truoc vong dung.
    try:
        report["stats"]["crops_prefetched"] = prefetch_crops(
            pdf_path, struct.get("src_pdf"), pl["items"], dpi=dpi)
    except Exception:  # noqa: BLE001 - chuan bi loi thi cat tuan tu nhu cu
        report["stats"]["crops_prefetched"] = 0
    pdf = fitz.open(pdf_path)
    srcpdf = None  # 1.6.8.3 M1: trang GOC (anh nen nhieu chu cat tu ban goc)
    try:
        _sp = struct.get("src_pdf")
        if _sp and os.path.exists(_sp):
            srcpdf = fitz.open(_sp)
    except Exception:  # noqa: BLE001
        srcpdf = None
    doc = Document()
    sec = doc.sections[0]
    if opts.get("paper") in WX.PAPER_MM:  # (j) kho giay (moi section sau sao chep section dau)
        from docx.shared import Mm  # noqa: PLC0415

        _pw, _ph = WX.PAPER_MM[opts["paper"]]
        sec.page_width, sec.page_height = Mm(_pw), Mm(_ph)
    if opts.get("margin_mm"):  # 1.6.8.9 mau xuat: le trang (section sau sao chep section dau)
        from docx.shared import Mm as _Mm

        _m = _Mm(float(opts["margin_mm"]))
        sec.left_margin = sec.right_margin = _m
        sec.top_margin = sec.bottom_margin = _m
    text_w = (sec.page_width - sec.left_margin - sec.right_margin)
    nst = doc.styles["Normal"]
    nst.font.name = font
    nst.font.size = Pt(int(opts.get("font_size") or 11))
    if opts.get("line_spacing"):
        nst.paragraph_format.line_spacing = float(opts["line_spacing"])
    n_comments = 0
    spot_iter = iter(pl["spots"])  # cung thu tu voi plan -> moi cho vang 1 ghi chu
    author = _n(lang, "author")

    def comment(runs, sp):
        nonlocal n_comments
        try:
            doc.add_comment(runs, text=f"{_reason(sp['why'], lang)}", author=author, initials="SD")
            n_comments += 1
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"comment {type(e).__name__}: {e}")

    def add_runs(par, recs, item_spots):
        yellow_groups = []
        for ri, rec in enumerate(recs):
            if ri:
                par.add_run(" ")
            cur = []
            for t, b, it_, scr, y in para_runs(rec):
                if not t:
                    continue
                run = par.add_run(_xml_safe(t))
                _set_font(run)
                run.bold = b or None
                run.italic = it_ or None
                if scr == "sup":
                    run.font.superscript = True
                elif scr == "sub":
                    run.font.subscript = True
                if y:
                    run.font.highlight_color = WD_COLOR_INDEX.YELLOW
                    cur.append(run)
                elif cur:
                    yellow_groups.append((rec, cur))
                    cur = []
            if cur:
                yellow_groups.append((rec, cur))
        return yellow_groups

    def add_src_par(par_factory, recs):
        src = src_line(recs) if bilingual else ""
        if not src:
            return None
        q = par_factory()
        r = q.add_run(_xml_safe(src))
        _set_font(r)
        r.italic = True
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
        q.paragraph_format.space_after = Pt(6)
        return q

    def para_item(it, par):
        _par_src[par._p] = (it.get("page"), src_line(it["recs"]))
        groups = add_runs(par, it["recs"], [])
        if it.get("box_title") or (it.get("role") == "heading" and par.style.name.startswith("Normal")):
            for rr in par.runs:
                rr.bold = True
        if it.get("role") == "heading" or it.get("box_title"):
            # GATE 1.6.8.4: Heading mac dinh cua Word mau xanh; khi de muc bi to vang thi xanh tren
            # vang rat kho doc (Roitt tr.87). De muc sach goc mau den -> ep den, giu dam/co cua style.
            for rr in par.runs:
                rr.font.color.rgb = RGBColor(0, 0, 0)
        my = []
        for rec in it["recs"]:
            # FIX-PC2: 1 ghi chu / (ho so, ly do) - khop voi plan() gop cho vang: nhieu khung
            # cung ly do tren 1 ho so chi tieu thu 1 cho trong spot_iter, tranh lech dong bo.
            _seen_why = set()
            for fr in rec.get("flag_rects") or []:
                if fr[4] in _seen_why:
                    continue
                _seen_why.add(fr[4])
                my.append({"why": fr[4], "rect": fr[:4]})
                next(spot_iter, None)
        for sp in my:  # moi cho vang -> ghi chu len nhom manh vang cham khung do
            g = next((gg for rec, gg in groups if any(_run_hits(x, sp["rect"], rec) for x in gg)), None)
            if g is None and groups:
                g = groups[0][1]
            if g is not None:
                comment(g, sp)
            else:
                report["errors"].append(f"p{it['page']} cho vang khong co manh chu")

    def fill_hf(part, recs, pw_pt):
        """FIX-PC1: dau/chan trang that cua section: moi hang (cung y) = 1 doan; manh nua trai | tab phai | manh nua phai."""
        part.is_linked_to_previous = False
        par0 = part.paragraphs[0] if part.paragraphs else part.add_paragraph()
        rows = []
        for r in recs:
            if rows and abs(rows[-1][0] - r["bbox"][1]) <= 4:
                rows[-1][1].append(r)
            else:
                rows.append((r["bbox"][1], [r]))
        for ri, (_y, rr) in enumerate(rows):
            par = par0 if ri == 0 else part.add_paragraph()
            par.paragraph_format.space_after = Pt(0)
            left = [r for r in rr if (r["bbox"][0] + r["bbox"][2]) / 2 < pw_pt / 2]
            right = [r for r in rr if r not in left]
            if left and right:
                par.paragraph_format.tab_stops.add_tab_stop(text_w, WD_TAB_ALIGNMENT.RIGHT)
                add_runs(par, left, [])
                par.add_run("\t")
                add_runs(par, right, [])
            else:
                add_runs(par, rr, [])
                if right:
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            for x in par.runs:
                if x.font.size is None:
                    x.font.size = Pt(9)

    try:
        first_page = True
        for it in pl["items"]:
            k = it["kind"]
            if k == "page":
                cur = sec if first_page else doc.add_section(WD_SECTION.NEW_PAGE)
                first_page = False
                pw_pt = float((((struct.get("pages") or {}).get(str(it["page"])) or {}).get("size") or [595])[0])
                fill_hf(cur.header, it.get("hf_head") or [], pw_pt)
                fill_hf(cur.footer, it.get("hf_foot") or [], pw_pt)
                p = doc.add_paragraph()
                r = p.add_run(_n(lang, "page").format(n=it["page"]))
                _set_font(r)
                r.font.size = Pt(8)
                r.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
                _page_mark_hidden(p, r, it["page"])  # FIX-PC3: dau trang AN + bookmark Trang_N (khong con dong chu thua)
                for sp in it.get("spots") or []:
                    next(spot_iter, None)
                    comment([r], dict(sp, why=sp["why"]))  # Word khong cho ghi chu trong header -> ghi tren [Trang N]
                continue
            if k in ("image", "formula", "table_image"):
                _from_src = bool(it.get("src_crop")) and srcpdf is not None
                _keep = it.get("keep_rects") if it.get("src_crop") else None
                if _keep:  # FIX-GREAL A: anh nen co so do -> cat tu trang DA DICH, chi giu chu trong khung so do
                    png, wpt = _crop_png(pdf, it["page"], it["bbox"], dpi, crop=it.get("crop"), strip_text=True,
                                         keep=_keep)
                else:
                    png, wpt = _crop_png(srcpdf if _from_src else pdf, it["page"], it["bbox"], dpi, crop=it.get("crop"),
                                         strip_text=_from_src)
                p = doc.add_paragraph()
                run = p.add_run()
                run.add_picture(io.BytesIO(png), width=min(int(Pt(wpt)), int(text_w)))
                if it.get("src_crop"):
                    # 1.6.8.3 M1: anh giu nguyen (chu tren anh la ban goc) -> 1 dong VANG noi ro, ban dich o cac doan sau
                    _cp = doc.add_paragraph()
                    _cr = _cp.add_run("[Ảnh nền gốc (đã bỏ lớp chữ; chữ in liền trong ảnh, nếu có, giữ nguyên bản gốc) - bản dịch ở các đoạn bên dưới - cần soát]")
                    _set_font(_cr)
                    _cr.font.size = Pt(8)
                    _cr.font.highlight_color = WD_COLOR_INDEX.YELLOW
                    report["stats"]["src_crop_images"] = report["stats"].get("src_crop_images", 0) + 1
                for sp in it.get("spots") or []:
                    next(spot_iter, None)
                    # cho vang nam TRONG anh (da to vang tren PDF dich, nen anh cat ra cung vang): ghi chu tren anh
                    comment([run], sp)
                if k == "table_image":
                    # V168-NEXT-8b R5: ghi chu NGAY DUOI anh bang, dinh voi anh (khong tach trang), dung loai
                    # (bang scan / bang chua chac luoi), co nho nhu chu thich - khong lan vao than bai.
                    p.paragraph_format.keep_with_next = True
                    q = doc.add_paragraph()
                    q.paragraph_format.space_before = Pt(0)
                    rr = q.add_run(_n(lang, it.get("note_key") or "table_img"))
                    _set_font(rr)
                    rr.font.size = Pt(8)
                    rr.font.italic = True
                    rr.font.highlight_color = WD_COLOR_INDEX.YELLOW
                continue
            if k == "table":
                tb = doc.add_table(rows=it["nrows"], cols=it["ncols"])
                tb.style = "Table Grid"
                tot = sum(it["widths"]) or 1.0
                for c in it["cells"]:
                    cell = tb.cell(c["r0"], c["c0"])
                    if c["r1"] - 1 != c["r0"] or c["c1"] - 1 != c["c0"]:
                        cell = cell.merge(tb.cell(c["r1"] - 1, c["c1"] - 1))
                    par = cell.paragraphs[0]
                    _par_src[par._p] = (it.get("page"), src_line([c["rec"]]))
                    groups = add_runs(par, [c["rec"]], c["spots"])
                    add_src_par(cell.add_paragraph, [c["rec"]])
                    # FIX-PC2: dung 1 ghi chu / cho vang (c["spots"] da gop theo ly do):
                    # nhieu nhom manh vang hon cho vang thi dung lai nhom cuoi, khong them ghi chu.
                    for si, sp in enumerate(c["spots"]):
                        next(spot_iter, None)
                        g = groups[si][1] if si < len(groups) else (groups[-1][1] if groups else None)
                        if g is not None:
                            comment(g, sp)
                for ci, col in enumerate(tb.columns):
                    for cell in col.cells:
                        cell.width = int(text_w * it["widths"][ci] / tot)
                _mark_header_row(tb)
                continue
            if k == "box":
                # PREP-10: hop chu (Case / Box) = bang 1 o co nen xam nhat (khong khung noi), doan chay ben trong
                tb = doc.add_table(rows=1, cols=1)
                tb.style = "Table Grid"
                cell = tb.cell(0, 0)
                cell.width = int(text_w)
                _shade(cell, it.get("shade") or _BOX_SHADE)
                if it.get("panel"):
                    _panel_table_format(tb)
                first = True
                for pit in it["paras"]:
                    par = cell.paragraphs[0] if first else cell.add_paragraph()
                    first = False
                    if pit["kind"] == "image":
                        png, wpt = _crop_png(pdf, pit["page"], pit["bbox"], dpi, crop=pit.get("crop"))
                        run = par.add_run()
                        run.add_picture(io.BytesIO(png), width=min(int(Pt(wpt)), int(text_w * 0.95)))
                        for sp in pit.get("spots") or []:
                            next(spot_iter, None)
                            comment([run], sp)
                        continue
                    para_item(pit, par)
                    add_src_par(cell.add_paragraph, pit.get("recs") or [])
                continue
            # doan / de muc
            if it["role"] == "heading":
                par = doc.add_heading(level=it["level"])
                if it["level"] == 1:  # 1.6.8.9: dau trang chuong Chuong_N
                    _chn = getattr(doc, "_sd_chapter_n", 0) + 1
                    doc._sd_chapter_n = _chn
                    from docx.oxml import OxmlElement as _Ox
                    from docx.oxml.ns import qn as _qn

                    _bs = _Ox("w:bookmarkStart")
                    _bs.set(_qn("w:id"), str(10000 + _chn))
                    _bs.set(_qn("w:name"), f"Chuong_{_chn}")
                    _be = _Ox("w:bookmarkEnd")
                    _be.set(_qn("w:id"), str(10000 + _chn))
                    par._p.insert(0, _bs)
                    par._p.append(_be)
            elif it["role"] == "list_item":
                par = doc.add_paragraph(style="List Paragraph")
            else:
                par = doc.add_paragraph()
            para_item(it, par)
            add_src_par(doc.add_paragraph, it.get("recs") or [])
        # muc Can soat: 1 dong / cho vang
        doc.add_heading(_n(lang, "review"), level=1)
        if not pl["spots"]:
            doc.add_paragraph(_n(lang, "none"))
        for sp in pl["spots"]:
            p = doc.add_paragraph(style="List Bullet")
            where = {"image": " (" + _n(lang, "in_image") + ")", "table_img": " (" + _n(lang, "in_table_img") + ")",
                     "header": " (" + _n(lang, "in_header") + ")",
                     "formula": " (" + _n(lang, "formula") + ")"}.get(sp["where"], "")
            snip = re.sub(r"\s+", " ", sp.get("text") or "")[:80]
            r = p.add_run(_xml_safe(f"{_n(lang, 'page').format(n=sp['page'])} {_reason(sp['why'], lang)}{where}: {snip}"))
            _set_font(r)
        _extra_tables(doc, struct, opts, lang, _set_font, report)
    except Exception as e:  # noqa: BLE001 - bo dung Word khong bao gio lam hong file cu
        report["errors"].append(f"build {type(e).__name__}: {e}")
        return report
    finally:
        pdf.close()
    report["comments"] = n_comments
    try:  # (n) ban do doan -> (trang, chu goc, ban dich) de sau nay nhap nguoc cho ban sua; o thu muc du lieu app
        _mid = WX.new_map_id()
        _ent = []
        for _p, _t in WX.docx_paragraphs(doc):
            if _t.strip():
                _pg, _src = _par_src.get(_p, (None, ""))
                _ent.append({"page": _pg, "src": _src, "trans": _t})
        if WX.save_map(_mid, _ent, {"out": os.path.basename(out_path)}):
            doc.core_properties.identifier = "sachdich:" + _mid
    except Exception as e:  # noqa: BLE001 - ban do la phu, khong bao gio chan viec xuat
        report.setdefault("notes", []).append(f"map {type(e).__name__}")
    folder = os.path.dirname(os.path.abspath(out_path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".sachdich-word-", suffix=".docx", dir=folder)
    os.close(fd)
    try:
        doc.save(tmp)
        os.replace(tmp, out_path)
    except Exception as e:  # noqa: BLE001
        report["errors"].append(f"save {type(e).__name__}: {e}")
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return report
    report["ok"] = not report["errors"]
    report["path"] = out_path
    return report


def _extra_tables(doc, struct, opts, lang, set_font, report):
    """0b (k)(l)(n): bang thuat ngu / bang lieu / cho ban da sua truoc day - CUOI file, sau muc Can soat.
    Chi them khi ban chon (k)(l); (n) chi khi co cho ban da ghi nho. Moi loi -> ghi report, khong hong file."""
    from . import word_extras as WX  # noqa: PLC0415

    def table(head, rows):
        tb = doc.add_table(rows=1 + len(rows), cols=len(head))
        tb.style = "Table Grid"
        for ri, row in enumerate([head] + rows):
            for ci, v in enumerate(row):
                par = tb.cell(ri, ci).paragraphs[0]
                r = par.add_run(str(v))
                set_font(r)
                if ri == 0:
                    r.bold = True
        _mark_header_row(tb)

    def pages(ps):
        return ", ".join(str(x) for x in ps)

    X = EXTRA.get(lang) or EXTRA["vi"]
    try:
        src_l, dst_l = opts.get("src_lang") or "en", opts.get("dst_lang") or lang or "vi"
        if opts.get("glossary_table"):
            rows = WX.glossary_rows(struct, opts.get("user_glossary") or {}, bool(opts.get("medical")), src_l, dst_l)
            doc.add_heading(X["gl_head"], level=1)
            if not rows:
                doc.add_paragraph(X["gl_none"])
            else:
                table([X["gl_term"], X["gl_target"], X["gl_ok"], X["gl_miss"]],
                      [[d["term"], d["target"], pages(d["ok_pages"]), pages(d["miss_pages"])] for d in rows])
                doc.add_paragraph(X["gl_limit"])
        if opts.get("dose_table"):
            rep = WX.dose_rows(struct, src_l, dst_l) or {}
            doc.add_heading(X["ds_head"], level=1)
            rows = rep.get("doses") or []
            if not rows:
                doc.add_paragraph(X["ds_none"])
            else:
                conf = {(c["page"], c["src"]): c["dst"] for c in rep.get("confusable") or []}
                out = []
                for e in rows:
                    st = X["ds_ok"] if not e["miss_pages"] else X["ds_miss"].format(p=pages(e["miss_pages"]))
                    cf = [f"{p}: {conf[(p, e['label'])]}" for p in e["miss_pages"] if (p, e["label"]) in conf]
                    if cf:
                        st += " - " + X["ds_conf"].format(x="; ".join(cf))
                    out.append([e["label"], pages(e["pages"]), st])
                table([X["ds_dose"], X["ds_pages"], X["ds_state"]], out)
                doc.add_paragraph(X["ds_limit"])
        kc = WX.known_corrections(struct)
        if kc:
            doc.add_heading(X["kc_head"], level=1)
            doc.add_paragraph(X["kc_intro"])
            table([X["kc_page"], X["kc_src"], X["kc_now"], X["kc_mine"]],
                  [[d["page"], d["src"], d["trans"], d["mine"]] for d in kc])
        report["stats"]["known_corrections"] = len(kc)
    except Exception as e:  # noqa: BLE001
        report["errors"].append(f"extra {type(e).__name__}: {e}")


EXTRA = {
    "vi": {"gl_head": "Bảng thuật ngữ", "gl_none": "Không có thuật ngữ nào của bảng thuật ngữ xuất hiện trong phần đã xuất.",
           "gl_term": "Thuật ngữ gốc", "gl_target": "Bản dịch đã chốt", "gl_ok": "Trang dùng đúng",
           "gl_miss": "Trang dịch khác bản đã chốt",
           "gl_limit": "Đối chiếu theo trang, không theo câu. App chỉ liệt kê, không sửa chữ nào; Google có thể dùng "
                       "từ đồng nghĩa đúng nghĩa nên cột cuối có thể báo thừa.",
           "ds_head": "Bảng liều, đơn vị và số liệu", "ds_none": "Không thấy liều hay lượng nào (số kèm mg, µg, g, kg, ml, l, mmol, IU, đơn vị, mmHg) trong phần đã xuất; số đo độ dài như µm, nm không thuộc bảng này.",
           "ds_dose": "Liều / số đo trong bản gốc", "ds_pages": "Trang", "ds_state": "Đối chiếu với bản dịch",
           "ds_ok": "Có đủ trong bản dịch", "ds_miss": "Không thấy trong bản dịch ở trang {p} - cần soát",
           "ds_conf": "bản dịch có đơn vị dễ nhầm: {x}",
           "ds_limit": "Đối chiếu theo trang, không theo câu. App chỉ liệt kê, không sửa chữ nào.",
           "kc_head": "Chỗ bạn đã sửa trước đây",
           "kc_intro": "Những câu dưới đây có chữ gốc giống hệt câu bạn đã sửa trong một file Word trước (bạn đã bấm "
                       "\"Ghi nhớ\"), nhưng bản dịch lần này khác bản bạn sửa. App KHÔNG tự thay chữ - bạn xem và sửa "
                       "tay nếu muốn.",
           "kc_page": "Trang", "kc_src": "Chữ gốc", "kc_now": "Bản dịch lần này", "kc_mine": "Bản bạn đã sửa"},
    "en": {"gl_head": "Glossary", "gl_none": "No glossary term appears in the exported pages.", "gl_term": "Source term",
           "gl_target": "Fixed translation", "gl_ok": "Pages using it", "gl_miss": "Pages translated differently",
           "gl_limit": "Checked per page, not per sentence. List only; nothing was changed.",
           "ds_head": "Doses, units and figures", "ds_none": "No dose or measurement with a unit found.",
           "ds_dose": "Dose / measurement in source", "ds_pages": "Pages", "ds_state": "Check against translation",
           "ds_ok": "Present in translation", "ds_miss": "Not found in translation on page {p} - review",
           "ds_conf": "translation has an easily confused unit: {x}",
           "ds_limit": "Checked per page, not per sentence. List only; nothing was changed.",
           "kc_head": "Places you corrected before", "kc_intro": "These sentences match a sentence you corrected "
           "earlier, but this translation differs from your correction. Nothing was replaced.",
           "kc_page": "Page", "kc_src": "Source", "kc_now": "This translation", "kc_mine": "Your correction"},
}
EXTRA["fr"] = dict(EXTRA["en"])


def _run_hits(run, rect, rec):
    """run (docx) thuoc cho vang rect? So theo chu: run nam trong manh vang co bbox cham rect."""
    t = run.text
    for x in rec.get("trans_runs") or []:
        if x.get("text") == t and x.get("bbox") and _ov(x["bbox"], rect) > 0:
            return True
    return not rec.get("trans_runs")


# ------------------------------------------------------------------ 8 muc kiem
def src_line(recs):
    """V168-NEXT-2 song ngu: chu GOC cua cac ho so - CHI khi khac ban dich (cho giu nguyen goc khong lap 2 lan)."""
    src = " ".join(re.sub(r"\s+", " ", _xml_safe(r.get("src_text") or "")).strip() for r in recs).strip()
    tr = " ".join(re.sub(r"\s+", " ", _xml_safe(r.get("trans_text") or "")).strip() for r in recs).strip()
    if not src or _nows(src) == _nows(tr):
        return ""
    return src


def expected(struct, lang="vi", bilingual=False):
    """Chu Word PHAI co (tu ke hoach): doan + o bang; hinh/bang-anh/cong thuc dem rieng.
    bilingual: them dong goc sau moi doan/o (dung quy tac src_line nhu luc dung file)."""
    pl = plan(struct, lang)
    texts, pics, hf = [], 0, []
    for it in pl["items"]:
        if it["kind"] == "page":
            for part in ("hf_head", "hf_foot"):
                for r in it.get(part) or []:
                    hf.append((it["page"], part, "".join(t for t, *_ in para_runs(r))))
        elif it["kind"] == "para":
            texts.append(" ".join("".join(t for t, *_ in para_runs(r)) for r in it["recs"]))
            if bilingual and src_line(it["recs"]):
                texts.append(src_line(it["recs"]))
        elif it["kind"] == "box":
            for p in it["paras"]:
                if p["kind"] == "para":
                    texts.append(" ".join("".join(t for t, *_ in para_runs(r)) for r in p["recs"]))
                    if bilingual and src_line(p["recs"]):
                        texts.append(src_line(p["recs"]))
            pics += sum(1 for p in it["paras"] if p["kind"] == "image")
        elif it["kind"] == "table":
            for c in it["cells"]:
                texts.append("".join(t for t, *_ in para_runs(c["rec"])))
                if bilingual and src_line([c["rec"]]):
                    texts.append(src_line([c["rec"]]))
        elif it["kind"] in ("image", "formula", "table_image"):
            pics += 1
    return {"texts": texts, "pictures": pics, "spots": len(pl["spots"]), "plan": pl, "hf": hf}


def _docx_parts(path):
    import zipfile  # noqa: PLC0415

    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        com = z.read("word/comments.xml").decode("utf-8") if "word/comments.xml" in z.namelist() else ""
    return xml, com


def _page_mark_hidden(p, r, n):
    """FIX-PC3 (C): dau '[Trang N]' tung hien o dau MOI trang Word (20/20 trang, nguoi dung thay la chu thua). Gio:
    chu van CON trong tep (cong cu doc/kiem tra va ghi chu cua vung dau/chan trang van bam vao no) nhung la chu AN
    (w:vanish, ca dau doan) -> khong hien, khong in, khong chiem dong; them bookmark 'Trang_N' de Chen > Dau trang >
    Di toi dung trang goc N (Word chia section moi trang goc; trang Word co the nhieu hon trang goc khi chu dai ra)."""
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415

    rpr = r._r.get_or_add_rPr()
    rpr.append(OxmlElement("w:vanish"))
    ppr = p._p.get_or_add_pPr()
    prr = ppr.find(qn("w:rPr"))
    if prr is None:
        prr = OxmlElement("w:rPr")
        ppr.append(prr)
    prr.append(OxmlElement("w:vanish"))
    bs = OxmlElement("w:bookmarkStart")
    bs.set(qn("w:id"), str(int(n)))
    bs.set(qn("w:name"), f"Trang_{int(n)}")
    be = OxmlElement("w:bookmarkEnd")
    be.set(qn("w:id"), str(int(n)))
    r._r.addprevious(bs)
    r._r.addnext(be)


def dump_text(path, lang="vi"):
    """Chu than bai Word (khong tinh dau trang [Trang N] va muc Can soat) - dung cho C8 (measure.py tren PC)."""
    from docx import Document  # noqa: PLC0415

    d = Document(path)
    out = []
    pat = re.compile(r"^\[(Trang|Page) \d+\]$")
    for blk in d.element.body.iterchildren():
        tag = blk.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t = "".join(x.text or "" for x in blk.iter() if x.tag.endswith("}t"))
            if t.strip() == _n(lang, "review"):
                break
            if pat.match(t.strip()) or t.strip() in (_n(lang, "table_img"), _n(lang, "table_img_scan")):
                continue
            out.append(t)
        elif tag == "tbl":
            for tc in blk.iter():
                if tc.tag.endswith("}tc"):
                    # moi doan trong o tach bang xuong dong (hop chu nhieu doan: so cuoi doan / dau doan khong dinh nhau)
                    out.append("\n".join("".join(x.text or "" for x in pp.iter() if x.tag.endswith("}t"))
                                          for pp in tc.iterchildren() if pp.tag.endswith("}p")))
    return out


def pdf_coverage(struct, pdf_path, lang="vi", pad=2.0, docx_path=None, bilingual=False):
    """C0: moi ky tu tren PDF dich (khong tinh khoang trang) phai thuoc DUNG 1 noi: chu Word, vung anh cat ra,
    hoac dau/chan trang bo di (R12) / banner. Tra (n_pdf, n_text_expected, n_in_pictures, n_skipped, n_double)."""
    import fitz  # noqa: PLC0415

    pl = plan(struct, lang)
    pics, skip = {}, {}
    for it in [x for t in pl["items"] for x in ([t] + [p for p in t.get("paras") or [] if p["kind"] == "image"])]:
        if it["kind"] in ("image", "formula", "table_image"):
            b = it["bbox"]
            c = it.get("crop") if pad == CROP_PAD else None  # LD-C0: dem dung khung cat that
            pics.setdefault(it["page"], []).append(tuple(c[:4]) if c else (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad))
    pages = struct.get("pages") or {}
    for pn, pg in pages.items():
        for o in pg.get("objects") or []:
            if o.get("banner"):
                b = o["bbox"]
                skip.setdefault(int(pn), []).append(tuple(b))
    import unicodedata  # noqa: PLC0415

    n_pdf = n_pic = n_skip = n_dbl = 0
    n_hy_pdf = n_hy_break = 0
    doc = fitz.open(pdf_path)
    try:
        for pn in pages:
            k = int(pn)
            pg = doc[k - 1]
            scan = bool((pages[pn] or {}).get("scan"))
            if scan:  # PREP-11 trang scan: cho GIU ANH GOC khong co chu ve (chi anh + lop an) -> chu OCR goc vao Word
                for r in pages[pn].get("records") or []:
                    if r.get("status") != "kept":
                        continue  # FIX-PC1: dau/chan trang giu goc cung vao Word (header/footer) -> dem nhu chu
                    _b = r["bbox"]
                    cx, cy = (_b[0] + _b[2]) / 2, (_b[1] + _b[3]) / 2
                    _nk = len(_nows(r.get("src_text") or ""))
                    n_pdf += _nk
                    if any(a <= cx <= c2 and b <= cy <= d for a, b, c2, d in pics.get(k, [])):
                        n_pic += _nk  # o giu goc NAM TRONG anh bang/hinh cat ra: chu do o trong anh
            for bl in pg.get_text("rawdict").get("blocks", []):
                for ln in bl.get("lines", []):
                    _lc = []  # LD-C0: ky tu dem duoc cua dong (phat hien gach noi NGAT DONG o cuoi dong)
                    for sp in ln.get("spans", []):
                        if scan and sp.get("alpha", 255) == 0:
                            continue  # lop chu AN (tim kiem) cua trang scan: khong phai chu da ve
                        for c in sp.get("chars", []):
                            if not c["c"].strip() or c["c"] == "\xad":
                                continue
                            cx, cy = (c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2
                            inp = any(a <= cx <= c2 and b <= cy <= d for a, b, c2, d in pics.get(k, []))
                            ins = any(a <= cx <= c2 and b <= cy <= d for a, b, c2, d in skip.get(k, []))
                            # LD-C0: chu ghep (fi, fl...) = 1 ky tu PDF nhung 2 ky tu Word -> dem theo NFKC
                            _w = len(unicodedata.normalize("NFKC", c["c"])) if "\ufb00" <= c["c"] <= "\ufb06" else 1
                            n_pdf += _w
                            n_pic += _w if inp else 0
                            n_skip += _w if (ins and not inp) else 0
                            if not inp and not ins:
                                _lc.append(c["c"])
                                if c["c"] in _HYPHENS:
                                    n_hy_pdf += 1
                    if len(_lc) >= 2 and _lc[-1] in _HYPHENS and _lc[-2].isalpha():
                        n_hy_break += 1
    finally:
        doc.close()
    ex = expected(struct, lang)
    # FIX-PC1: chu dau/chan trang (o header/footer Word) la chu PHAI CO - khong con 'bo qua'
    n_text = len(_nows("".join(ex["texts"]))) + len(_nows("".join(t for _p, _k, t in ex["hf"])))
    n_plan = n_text
    if docx_path:
        # FIX-PC1: dem chu THAT trong file Word (than bai + dau/chan trang moi section), khong chi ke hoach -> Word
        # nao lam mat chu (vd 1.6.8 cu bo ban ghi header_footer giua noi dung) thi C0 > 0
        from docx import Document  # noqa: PLC0415

        _hf_txt = []
        for _s in Document(docx_path).sections:
            for _part in (_s.header, _s.footer):
                if not _part.is_linked_to_previous:
                    _hf_txt.extend(pp.text for pp in _part.paragraphs)
        _word_all = "".join(dump_text(docx_path, lang)) + "".join(_hf_txt)
        n_text = len(_nows("".join(dump_text(docx_path, lang)))) + len(_nows("".join(_hf_txt)))
        if bilingual:  # V168-NEXT-2: dong goc song ngu khong phai chu ban dich cua PDF -> tru ra
            _exb = expected(struct, lang, bilingual=True)
            n_text -= len(_nows("".join(_exb["texts"]))) - len(_nows("".join(ex["texts"])))
    # LD-C0: gach noi NGAT DONG do dan trang PDF (tu bi ngat cuoi dong) khong phai chu cua Word (Word giu nguyen tu).
    # Chi tru khi PDF thua dung so gach noi so voi Word (khong bao gio che 1 dau gach that bi mat).
    _wt = _word_all if docx_path else "".join(ex["texts"]) + "".join(t for _p, _k, t in ex["hf"])
    _hy_x = max(0, n_hy_pdf - sum(_wt.count(h) for h in _HYPHENS))
    n_hb = min(n_hy_break, _hy_x)
    n_pdf -= n_hb
    return {"pdf": n_pdf, "text": n_text, "plan_text": n_plan, "in_pictures": n_pic, "skipped": n_skip,
            "hyphen_breaks": n_hb, "unaccounted": n_pdf - n_pic - n_skip - n_text}


def _docx_tables(xml):
    """Bang Word tu document.xml, theo thu tu than bai: [{box, nrows, ncols, texts}] -
    texts = chu cac o KHONG trong theo hang (o gop doc vMerge-continue / o trong bo qua;
    o gop ngang chi con 1 o co gridSpan). Hop chu 1 o co nen duoc danh dau box."""
    out = []
    for tb in re.findall(r"<w:tbl>.*?</w:tbl>", xml, flags=re.S):
        rows = re.findall(r"<w:tr[ >].*?</w:tr>", tb, flags=re.S)
        grid = re.search(r"<w:tblGrid>(.*?)</w:tblGrid>", tb, flags=re.S)
        ncols = len(re.findall(r"<w:gridCol", grid.group(1))) if grid else 0
        texts = []
        for tr in rows:
            for tc in re.findall(r"<w:tc>.*?</w:tc>", tr, flags=re.S):
                if re.search(r'<w:vMerge[^>]*w:val="continue"', tc):
                    continue  # o gop doc: chu o o tren
                t = "".join(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", tc, flags=re.S))
                # chu trong XML thoat thuc the (&gt; &amp; ...) -> giai ma truoc khi so
                import html as _html  # noqa: PLC0415

                t = _html.unescape(t)
                if _nows(t):
                    texts.append(_nows(t))
        is_box = len(rows) == 1 and len(re.findall(r"<w:tc[ >]", tb)) == 1 \
            and re.search(r'<w:shd [^>]*w:fill="(?!auto)[0-9A-Fa-f]{6}"', tb) is not None
        out.append({"box": bool(is_box), "nrows": len(rows), "ncols": ncols, "texts": texts})
    return out


def _flat_paras(items, tables=False):
    """Doan (ke ca doan trong hop chu) [+ bang neu tables] theo thu tu ke hoach."""
    out = []
    for it in items:
        if it["kind"] == "para" or (tables and it["kind"] == "table"):
            out.append(it)
        elif it["kind"] == "box":
            out.extend(p for p in it["paras"] if p["kind"] == "para")
    return out


def check_docx(struct, docx_path, lang="vi", pdf_path=None, bilingual=False):
    """C0 (khi co pdf_path) + C1-C7 + C9-C11 (C8 = PC). Tra {Cx: (ok, info)}."""
    from . import para_record as PR  # noqa: PLC0415

    struct = json.load(open(struct, encoding="utf-8")) if isinstance(struct, str) else struct
    ex = expected(struct, lang, bilingual=bilingual)
    got = dump_text(docx_path, lang)
    xml, com = _docx_parts(docx_path)
    res = {}
    g_all = _nows("".join(got))
    e_all = _nows("".join(ex["texts"]))
    # C1: moi doan co mat DUNG 1 lan (doan >= 12 ky tu) + tong ky tu bang nhau
    gj = "\u0001".join(_nows(x) for x in got)
    miss, dup = [], []
    for t in ex["texts"]:
        k = _nows(t)
        if len(k) < 12:
            continue
        c = g_all.count(k)
        if c == 0:
            miss.append(t[:60])
        elif c > 1 and e_all.count(k) < c:
            dup.append(t[:60])
    res["C1"] = (not miss and len(g_all) == len(e_all), {"missing": miss[:5], "chars": [len(e_all), len(g_all)]})
    # C2: khong doan dai (>= 40 ky tu) lap lai ma ke hoach khong lap
    cnt_g = Counter(_nows(x) for x in got if len(_nows(x)) >= 40)
    cnt_e = Counter(_nows(x) for x in ex["texts"] if len(_nows(x)) >= 40)
    rep = [k[:50] for k, v in cnt_g.items() if v > cnt_e.get(k, 0) and v > 1]
    res["C2"] = (not rep and not dup, {"repeated": rep[:5], "dup": dup[:5]})
    # C3: khong anh troi / khung chu
    bad = [t for t in ("<wp:anchor", "w:framePr", "txbx", "<v:textbox") if t in xml]
    res["C3"] = (not bad, bad)
    # C4: so hinh = ke hoach
    npic = xml.count("<pic:pic")
    res["C4"] = (npic == ex["pictures"], [ex["pictures"], npic])
    # C5: ky hieu dem bang nhau, khong w:sym; chi so tren/duoi = so manh script trong ke hoach
    se = PR.symbol_counts("".join(ex["texts"]))
    sg = PR.symbol_counts("".join(got))
    n_sup_e = sum(1 for it in _flat_paras(ex["plan"]["items"], tables=True)
                  for r in (it.get("recs") or [c["rec"] for c in it.get("cells") or []])
                  for t, _b, _i, s, _y in para_runs(r) if s and t)
    n_sup_g = xml.count('w:vertAlign w:val="superscript"') + xml.count('w:vertAlign w:val="subscript"')
    res["C5"] = (se == sg and "<w:sym" not in xml and n_sup_e == n_sup_g,
                 {"sym_exp": dict(se), "sym_got": dict(sg), "scripts": [n_sup_e, n_sup_g]})
    # C6: moi cho vang co ghi chu; co to vang trong than bai khi cho vang la chu
    n_com = com.count("<w:comment ")
    text_spots = [s for s in ex["plan"]["spots"] if s["where"] in ("text", "table")]
    body = xml.split(_n(lang, "review"))[0]
    n_hl = len(re.findall(r'<w:highlight w:val="yellow"', body))
    n_review = len([s for s in ex["plan"]["spots"]])
    ok6 = n_com == ex["spots"] and (n_hl > 0 or not text_spots) and n_hl >= min(1, len(text_spots))
    # moi doan co cho vang phai co it nhat 1 manh vang
    para_hl_need = sum(1 for it in _flat_paras(ex["plan"]["items"]) if any(r.get("flag_rects") for r in it["recs"]))
    para_hl_got = 0
    for blk in re.findall(r"<w:p[ >].*?</w:p>", body, flags=re.S):
        if 'w:highlight w:val="yellow"' in blk and "<w:tbl" not in blk:
            para_hl_got += 1
    res["C6"] = (ok6 and para_hl_got >= para_hl_need,
                 {"spots": ex["spots"], "comments": n_com, "highlight_runs": n_hl,
                  "paras_need": para_hl_need, "paras_got": para_hl_got, "review_lines": n_review})
    # C7: so lieu khop theo tung doan (Counter so)
    ne = Counter(_NUM_RE.findall(" ".join(ex["texts"])))
    ng = Counter(_NUM_RE.findall(" ".join(got)))
    res["C7"] = (ne == ng, {"missing": dict((ne - ng).most_common(5)), "extra": dict((ng - ne).most_common(5))})
    # C9 (PREP-10): moi hop chu trong ke hoach = 1 bang 1 o co nen (w:shd fill), khong hon khong kem
    nbox = sum(1 for it in ex["plan"]["items"] if it["kind"] == "box")
    one = 0
    for tb in re.findall(r"<w:tbl>.*?</w:tbl>", body, flags=re.S):
        if tb.count("<w:tc>") + tb.count("<w:tc ") == 1 and re.search(r'<w:shd [^>]*w:fill="(?!auto)[0-9A-Fa-f]{6}"', tb):
            one += 1
    res["C9"] = (one == nbox, {"boxes": nbox, "shaded_1cell_tables": one})
    # C10 (FIX-PC1): moi dau/chan trang chay cua sach co trong DAU/CHAN TRANG THAT cua section dung trang, du ky tu,
    # khong lap vao than bai (user 2026-12-04 11:21: khong duoc bo dau/chan trang)
    from docx import Document  # noqa: PLC0415

    _d = Document(docx_path)
    secs = list(_d.sections)
    pages_it = [it for it in ex["plan"]["items"] if it["kind"] == "page"]
    miss10, extra10 = [], []
    n_hf = 0
    for si, it in enumerate(pages_it):
        for part, attr in (("hf_head", "header"), ("hf_foot", "footer")):
            want = ["".join(t for t, *_ in para_runs(r)) for r in it.get(part) or []]
            n_hf += len(want)
            got_t = ""
            if si < len(secs):
                got_t = _nows("".join(pp.text for pp in getattr(secs[si], attr).paragraphs))
            w_all = _nows("".join(want))
            if any(_nows(w) and _nows(w) not in got_t for w in want):
                miss10.append([it["page"], attr, [w[:40] for w in want]])
            elif len(got_t) != len(w_all):
                extra10.append([it["page"], attr, got_t[:40]])
    in_body = [t[:40] for _p, _k, t in ex["hf"] if len(_nows(t)) >= 12 and _nows(t) in g_all]
    res["C10"] = (not miss10 and not extra10 and not in_body and len(secs) >= len(pages_it),
                  {"hf_records": n_hf, "sections": [len(pages_it), len(secs)], "missing": miss10[:5],
                   "extra": extra10[:5], "in_body": in_body[:5]})
    # C11 (FIX-PC2): moi bang that trong ke hoach = 1 bang Word that (khong phai doan roi):
    # so hang/cot + chu tung o theo hang/cot phai khop ke hoach. Bat loi G1 p2 cu (0 w:tbl)
    # va G4 p3 cu (bang thanh doan). Hop chu 1 o (C9) khong tinh.
    _plan_tables = [it for it in ex["plan"]["items"] if it["kind"] == "table"]
    _got_tables = [t for t in _docx_tables(body) if not t["box"]]
    _bad11 = []
    if len(_plan_tables) != len(_got_tables):
        _bad11.append(["count", len(_plan_tables), len(_got_tables)])
    for _pi, _gt in zip(_plan_tables, _got_tables):
        _want = [_nows((c["rec"].get("trans_text") or "") + ((src_line([c["rec"]]) or "") if bilingual else ""))
                 for c in sorted(_pi["cells"], key=lambda c: (c["r0"], c["c0"]))]
        _want = [w for w in _want if w]
        if (_pi["nrows"], _pi["ncols"]) != (_gt["nrows"], _gt["ncols"]) or _want != _gt["texts"]:
            _bad11.append([_pi["page"], [_pi["nrows"], _pi["ncols"]], [_gt["nrows"], _gt["ncols"]],
                           [w[:30] for w in _want[:4]], [w[:30] for w in _gt["texts"][:4]]])
    res["C11"] = (not _bad11,
                  {"plan_tables": len(_plan_tables), "docx_tables": len(_got_tables), "bad": _bad11[:5]})
    if pdf_path:
        cov = pdf_coverage(struct, pdf_path, lang, docx_path=docx_path, bilingual=bilingual)
        # chu nam trong vung anh MA cung la chu Word -> lap (am); chu PDF khong noi nao giu -> mat (duong)
        res["C0"] = (cov["unaccounted"] == 0, cov)
    return res
