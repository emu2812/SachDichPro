"""1.6.8 y 4: "Phieu soat chu vang" - 1 tep HTML tu chua (anh cat nhung san) de chep sang
dien thoai xem khi khong ngoi may.

- Moi muc = 1 LAN XUAT HIEN chu vang CHUA soat (review_nav.page_items, cung khoa
  "<tu>#<k>" voi tab Hieu chinh OCR) -> so muc tren phieu = bo dem "con N" trong app.
- Xep: nhom nguy hiem truoc (so/lieu/don vi, thuoc, Hy Lap, dau, khac - review_nav.RISK_GROUPS),
  trong nhom theo trang.
- Moi muc: so thu tu, trang, nhom, DONG chu goc co chu vang (danh dau), va anh cat vung
  chu tren trang that (neu biet vi tri: page["ocr_boxes"] ghi luc OCR - _ocr_meta).
  Khong biet vi tri -> chi co dong chu (khong doan vi tri).
- CHI DOC, khong sua gi trong du an; tep nam tren may, app KHONG gui di dau.
- Khong bao gio raise ra ngoai: loi 1 anh -> muc do khong co anh (ghi ly do).
"""

from __future__ import annotations

import base64
import html
import io
import os
import time

from . import review_nav

MAX_ITEMS = 3000
MAX_CROPS = 1500  # anh cat (1 anh / khoi chu); qua so nay chi con dong chu
CROP_MAX_W = 1000
RENDER_DPI = 150
MAX_BOX_BLOCKS = 400  # so khoi luu moi trang (chi khoi co chu vang)

_T = {
    "vi": {
        "title": "Phiếu soát chữ vàng", "file": "Tệp", "made": "Tạo lúc", "total": "Còn {n} chữ vàng cần soát",
        "note": "Tệp này nằm trên máy của bạn; app không gửi đi đâu. Chép sang điện thoại để xem. "
                "Sửa trong app ở tab Hiệu chỉnh OCR (F3 đi tới chữ vàng tiếp theo).",
        "item": "Mục {i}", "page": "trang {p}", "noimg": "(không có ảnh vị trí — xem dòng chữ)",
        "cut": "(đã quá {n} ảnh — các mục sau chỉ có dòng chữ)", "more": "Còn {n} mục nữa không ghi vào phiếu.",
        "none": "Không còn chữ vàng nào cần soát.",
        "num": "Số/liều/đơn vị", "drug": "Thuốc/viết tắt", "greek": "Hy Lạp/số mũ", "tone": "Dấu", "other": "Khác",
    },
    "en": {
        "title": "Yellow-word review sheet", "file": "File", "made": "Created", "total": "{n} yellow words left to check",
        "note": "This file stays on your computer; the app never sends it anywhere. Copy it to your phone to read. "
                "Fix words in the app, OCR review tab (F3 goes to the next yellow word).",
        "item": "Item {i}", "page": "page {p}", "noimg": "(no position image — see the text line)",
        "cut": "(over {n} images — later items have the text line only)", "more": "{n} more items not written to the sheet.",
        "none": "No yellow words left to check.",
        "num": "Numbers/doses/units", "drug": "Drugs/abbreviations", "greek": "Greek/superscripts", "tone": "Accents",
        "other": "Other",
    },
    "fr": {
        "title": "Fiche de contrôle des mots jaunes", "file": "Fichier", "made": "Créé le",
        "total": "{n} mots jaunes restent à contrôler",
        "note": "Ce fichier reste sur votre ordinateur ; l'application ne l'envoie jamais. Copiez-le sur votre téléphone. "
                "Corrigez dans l'application, onglet Correction OCR (F3 va au mot jaune suivant).",
        "item": "Élément {i}", "page": "page {p}", "noimg": "(pas d'image de position — voir la ligne de texte)",
        "cut": "(plus de {n} images — les éléments suivants n'ont que la ligne)",
        "more": "{n} éléments de plus non écrits dans la fiche.", "none": "Aucun mot jaune à contrôler.",
        "num": "Nombres/doses/unités", "drug": "Médicaments/abréviations", "greek": "Grec/exposants", "tone": "Accents",
        "other": "Autres",
    },
}


def _tr(lang, key, **kw):
    d = _T.get(lang) or _T["vi"]
    s = d.get(key) or _T["vi"][key]
    try:
        return s.format(**kw)
    except Exception:  # noqa: BLE001
        return s


def _note(where, e):
    try:
        from . import silent_log

        silent_log.note(where, e)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ luc OCR: ghi vi tri
def boxes_from_result(res, img=None):
    """{size:[w,h], blocks:[[x0,y0,x1,y1,text], ...]} chi cac khoi co chu vang -> ghi vao trang.
    None neu khong co du lieu. Khong raise."""
    try:
        low = [str(w) for w in (res.get("low_conf_words") or []) if str(w).strip()]
        blocks = res.get("blocks") or []
        if not low or not blocks or img is None:
            return None
        size = [int(img.size[0]), int(img.size[1])]
        pats = [review_nav._pattern(w) for w in set(low)]
        out = []
        for b in blocks:
            t = str(b.get("text") or "")
            bb = b.get("bbox")
            if not t or not bb or len(bb) != 4:
                continue
            if any(p.search(t) for p in pats):
                out.append([int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3]), t])
                if len(out) >= MAX_BOX_BLOCKS:
                    break
        return {"size": size, "blocks": out} if out else None
    except Exception as e:  # noqa: BLE001
        _note("review_sheet.boxes_from_result", e)
        return None


# ------------------------------------------------------------------ muc soat
def _line_of(text, s, e):
    a = text.rfind("\n", 0, s) + 1
    b = text.find("\n", e)
    b = len(text) if b < 0 else b
    return text[a:b], s - a, e - a


def _box_for(page, word, k):
    """Khoi chua LAN THU k cua tu (dem qua cac khoi theo thu tu). None neu khong chac."""
    ob = page.get("ocr_boxes") or {}
    blocks = ob.get("blocks") or []
    if not blocks:
        return None
    pat = review_nav._pattern(word)
    # so lan trong cac khoi PHAI bang so lan trong chu goc hien tai (user co the da sua chu);
    # lech -> khong biet chac lan thu k nam o khoi nao -> khong cat anh.
    if sum(len(pat.findall(b[4])) for b in blocks) != len(pat.findall(page.get("orig", "") or "")):
        return None
    n = 0
    for b in blocks:
        c = len(pat.findall(b[4]))
        if c and n + c > k:
            return b
        n += c
    return None  # so lan trong khoi < k: khong chac -> khong cat anh


def collect(pages):
    """[(group, page_idx, item_no_in_page, word, line, ls, le, box)] - chi muc CHUA soat."""
    out = []
    for i, p in enumerate(pages or []):
        if p.get("blank"):
            continue
        txt = p.get("orig", "") or ""
        for s, e, w, key, done in review_nav.page_items(p):
            if done:
                continue
            g = review_nav.risk_group(w, txt, s, e)
            line, ls, le = _line_of(txt, s, e)
            try:
                k = int(key.rsplit("#", 1)[1])
            except Exception:  # noqa: BLE001
                k = 0
            out.append((g, i, s, w, line, ls, le, _box_for(p, w, k)))
    order = {g: n for n, g in enumerate(review_nav.RISK_GROUPS)}
    out.sort(key=lambda t: (order.get(t[0], 99), t[1], t[2]))
    return out


# ------------------------------------------------------------------ anh cat
def _page_image(page, cache):
    key = (page.get("source") or page.get("image"), page.get("page_in_file"))
    if key in cache:
        return cache[key]
    img = None
    try:
        if page.get("image"):
            from .imageprep import load_image

            img = load_image(page["image"])
        elif page.get("source") and page.get("page_in_file") is not None:
            from .pdf_tools import pdf_render_page

            img = pdf_render_page(page["source"], int(page["page_in_file"]), dpi=RENDER_DPI)
    except Exception as e:  # noqa: BLE001
        _note("review_sheet._page_image", e)
        img = None
    cache.clear()  # giu 1 trang trong bo nho (muc da xep theo trang trong nhom)
    cache[key] = img
    return img


def _crop_b64(page, box, cache):
    try:
        img = _page_image(page, cache)
        size = (page.get("ocr_boxes") or {}).get("size")
        if img is None or not size:
            return None
        sx, sy = img.size[0] / float(size[0]), img.size[1] / float(size[1])
        x0, y0, x1, y1 = box[0] * sx, box[1] * sy, box[2] * sx, box[3] * sy
        pad = max(6, 0.25 * (y1 - y0))
        c = img.crop((max(0, int(x0 - pad)), max(0, int(y0 - pad)),
                      min(img.size[0], int(x1 + pad)), min(img.size[1], int(y1 + pad))))
        if c.size[0] < 2 or c.size[1] < 2:
            return None
        if c.size[0] > CROP_MAX_W:
            c = c.resize((CROP_MAX_W, max(1, int(c.size[1] * CROP_MAX_W / c.size[0]))))
        if c.mode not in ("RGB", "L"):
            c = c.convert("RGB")
        bio = io.BytesIO()
        c.save(bio, "JPEG", quality=72)
        return base64.b64encode(bio.getvalue()).decode("ascii")
    except Exception as e:  # noqa: BLE001
        _note("review_sheet._crop_b64", e)
        return None


# ------------------------------------------------------------------ HTML
_CSS = (
    "body{font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;margin:0;padding:12px;font-size:17px;"
    "line-height:1.45;background:#fff;color:#111}h1{font-size:21px;margin:4px 0}"
    ".meta{color:#555;font-size:14px}.it{border-top:1px solid #ccc;padding:10px 0}"
    ".hd{font-weight:600;font-size:15px;color:#333}.g{display:inline-block;padding:1px 6px;border-radius:4px;"
    "background:#eee;margin-right:6px;font-weight:500}sup{color:#c00;font-size:11px}summary{margin:6px 0}"
    "a{color:#06c}.g.num{background:#ffd7d7}.ln{margin:6px 0;word-wrap:break-word}"
    "mark{background:#ffeb3b;color:#000;padding:0 2px;font-weight:700}img{max-width:100%;height:auto;"
    "border:1px solid #ddd;display:block;margin-top:4px}.ni{color:#777;font-size:14px}"
    "@media (prefers-color-scheme:dark){body{background:#111;color:#eee}.meta,.hd{color:#bbb}"
    ".g{background:#333}.g.num{background:#7a2a2a}.it{border-color:#444}}"
)


def _entries(items):
    """Gom muc theo VI TRI (trang -> khoi; muc khong vi tri -> theo dong), thu tu doc.
    Tra (entries, numbered): entries = [{page, box, lines:{line_start:(line,[(ls,le,no,g)])}}],
    numbered = [(no, g, entry_idx, page_idx)]. Moi muc duoc danh so 1 lan, theo thu tu doc."""
    rd = sorted(items, key=lambda t: (t[1], t[2]))
    ent, idx, numbered = [], {}, []
    for no, (g, pi, s, w, line, ls, le, box) in enumerate(rd, 1):
        key = (pi, "b", tuple(box[:4])) if box is not None else (pi, "l", s - ls)
        if key not in idx:
            idx[key] = len(ent)
            ent.append({"page": pi, "box": box, "lines": {}})
        e = ent[idx[key]]
        e["lines"].setdefault(s - ls, (line, []))[1].append((ls, le, no, g))
        numbered.append((no, g, idx[key], pi))
    return ent, numbered


def _pno(p, pi):
    """So trang NHU APP (danh sach trang cua du an, review: rv_at p=pi+1) de tim lai bang F3."""
    return pi + 1


def write_sheet(pages, dest, lang="vi", title_file=""):
    """Ghi phieu. Tra {ok, path, items, crops, entries, error}. Khong ghi de tep co san (them (2), (3)...).
    Bo cuc: (1) danh sach muc theo nhom nguy hiem (so/lieu truoc), moi muc la lien ket toi vi tri;
    (2) theo thu tu doc: moi khoi chu 1 anh cat (dung chung cho moi chu vang trong khoi) + dong
    chu goc voi tung chu vang danh dau va danh so."""
    res = {"ok": False, "path": None, "items": 0, "crops": 0, "entries": 0, "error": ""}
    tmp = None
    try:
        lang = lang if lang in _T else "vi"
        items = collect(pages)[:MAX_ITEMS]
        n_all = len(collect(pages)) if len(items) >= MAX_ITEMS else len(items)
        res["items"] = len(items)
        ent, numbered = _entries(items)
        res["entries"] = len(ent)
        esc = html.escape
        parts = [f"<!DOCTYPE html><html lang='{lang}'><head><meta charset='utf-8'>"
                 "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                 f"<title>{esc(_tr(lang, 'title'))}</title><style>{_CSS}</style></head><body>",
                 f"<h1>{esc(_tr(lang, 'title'))}</h1>",
                 f"<div class='meta'>{esc(_tr(lang, 'file'))}: {esc(title_file)} · {esc(_tr(lang, 'made'))} "
                 f"{time.strftime('%Y-%m-%d %H:%M')}</div>",
                 f"<p><b>{esc(_tr(lang, 'total', n=n_all))}</b></p>",
                 f"<p class='meta'>{esc(_tr(lang, 'note'))}</p>"]
        if not items:
            parts.append(f"<p>{esc(_tr(lang, 'none'))}</p>")
        by_g = {}
        for no, g, ei, pi in numbered:
            by_g.setdefault(g, []).append((no, ei, pi))
        for g in review_nav.RISK_GROUPS:
            if g not in by_g:
                continue
            links = ", ".join(f"<a href='#e{ei}'>{no}</a>&nbsp;({esc(_tr(lang, 'page', p=_pno(pages[pi], pi)))})"
                              for no, ei, pi in by_g[g])
            parts.append(f"<details{' open' if g == 'num' else ''}><summary><span class='g {g}'>"
                         f"{esc(_tr(lang, g))}</span> {len(by_g[g])}</summary><div class='ln'>{links}</div></details>")
        cache = {}
        cut_noted = False
        for ei, e in enumerate(ent):
            p = pages[e["page"]]
            fname = p.get("file") or ""
            hd = (esc(_tr(lang, "page", p=_pno(p, e["page"])))
                  + (f" · {esc(fname)}" if fname and fname != title_file else ""))
            img_html = ""
            if e["box"] is not None:
                if res["crops"] < MAX_CROPS:
                    b64 = _crop_b64(p, e["box"], cache)
                    if b64:
                        res["crops"] += 1
                        img_html = f"<img alt='' src='data:image/jpeg;base64,{b64}'>"
                elif not cut_noted:
                    img_html = f"<div class='ni'>{esc(_tr(lang, 'cut', n=MAX_CROPS))}</div>"
                    cut_noted = True
            else:
                img_html = f"<div class='ni'>{esc(_tr(lang, 'noimg'))}</div>"
            lines_html = []
            for _ls0, (line, spans) in sorted(e["lines"].items()):
                # co khoi: chi hien phan dong cua CHINH khoi do (dong goc co the la ca doan / ca hang bang)
                a0, b0 = 0, len(line)
                bt = (e["box"][4] if e["box"] is not None else "") or ""
                o = line.find(bt) if bt else -1
                if o >= 0 and all(o <= ls and le <= o + len(bt) for ls, le, _n, _g in spans):
                    a0, b0 = o, o + len(bt)
                out, pos = [("… " if a0 > 0 else "")], a0
                for ls, le, no, g in sorted(spans):
                    if ls < pos:
                        continue
                    out.append(esc(line[pos:ls]))
                    out.append(f"<mark title='{esc(_tr(lang, g))}'>{esc(line[ls:le])}</mark><sup>{no}</sup>")
                    pos = le
                out.append(esc(line[pos:b0]) + (" …" if b0 < len(line) else ""))
                lines_html.append(f"<div class='ln'>{''.join(out)}</div>")
            parts.append(f"<div class='it' id='e{ei}'><div class='hd'>{hd}</div>{img_html}{''.join(lines_html)}</div>")
        if n_all > len(items):
            parts.append(f"<p class='meta'>{esc(_tr(lang, 'more', n=n_all - len(items)))}</p>")
        parts.append("</body></html>")
        dest = os.path.abspath(dest)
        base, ext = os.path.splitext(dest)
        i = 2
        while os.path.exists(dest):
            dest = f"{base} ({i}){ext}"
            i += 1
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(parts))
        os.replace(tmp, dest)
        tmp = None
        res.update(ok=True, path=dest)
    except Exception as e:  # noqa: BLE001
        res["error"] = type(e).__name__
        _note("review_sheet.write_sheet", e)
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return res
