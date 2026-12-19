"""1.6.8 Xuat Word 0b - phan them (j)-(n) (DEFERRED 0b, De_xuat_Xuat_Word §7 muc 10/12/13/14/15).

(j) chon font / co chu / gian dong / kho giay - MAC DINH = dung nhu cu (Times New Roman, co 11, gian dong
    cua mau Word, kho giay cua mau) -> file Word mac dinh KHONG doi.
(k) bang thuat ngu cuoi file: thuat ngu goc co trong sach -> ban dich da chot (bang cua ban / tu dien y khoa),
    trang dung dung + trang KHAC ban chot (chi bao, khong sua chu).
(l) bang lieu / don vi / so lieu kem so trang (dung chung dose_report - \"Bao cao sau dich\").
(m) xuat theo khoang trang hoac theo tung chuong (chuong = de muc cap 1 cua ban ghi cau truc).
(n) nhap nguoc cho ban da sua trong Word: app so file Word ban da sua voi ban app da xuat (ban do luu trong
    thu muc du lieu app, KHONG canh file cua ban) -> danh sach (trang, cau goc, ban cu, ban ban sua). Chi khi ban
    bam \"Ghi nho\" moi luu; lan sau xuat Word, cau co cung chu goc ma ban dich KHAC ban ban da sua -> liet ke
    o muc \"Cho ban da sua truoc day\" (CHI HIEN, khong bao gio tu thay chu, khong ghi de file nao).
Khong bao gio raise ra ngoai o cac ham phu (tra rong + ghi silent_log).
"""

from __future__ import annotations

import difflib
import json
import os
import re
import threading
import unicodedata
import uuid

# Font co san tren MOI Windows 10/11 va du dau tieng Viet (kiem tren may nguoi dung: C:\Windows\Fonts).
FONT_CHOICES = ("Times New Roman", "Arial", "Calibri", "Cambria", "Tahoma", "Segoe UI")
SIZE_CHOICES = (0, 10, 11, 12, 13, 14)  # 0 = nhu cu (11)
SPACING_CHOICES = ("default", "1.0", "1.15", "1.5")
PAPER_CHOICES = ("default", "A4", "A5", "Letter")  # A5: mau xuat "Gui chia se nhe" (1.6.8.9)
PAPER_MM = {"A4": (210.0, 297.0), "A5": (148.0, 210.0), "Letter": (215.9, 279.4)}
MAP_KEEP = 60  # so ban do xuat Word giu lai (cu nhat bi xoa)
_lock = threading.Lock()


def _note(where, e):
    try:
        from . import silent_log

        silent_log.note(where, e)
    except Exception:  # noqa: BLE001
        pass


def _n(s):
    return unicodedata.normalize("NFC", str(s or ""))


def _norm(s):
    return re.sub(r"\s+", " ", _n(s)).strip()


# ------------------------------------------------------------------ (j) bo cuc chung
def layout_opts(settings):
    """Tu cai dat -> opts cho build_docx. Gia tri la / thieu -> nhu cu."""
    s = settings or {}
    o = {}
    f = s.get("word_font")
    if f in FONT_CHOICES and f != "Times New Roman":
        o["font"] = f
    try:
        z = int(s.get("word_font_size") or 0)
    except (TypeError, ValueError):
        z = 0
    if z in SIZE_CHOICES and z:
        o["font_size"] = z
    ls = str(s.get("word_line_spacing") or "default")
    if ls in SPACING_CHOICES and ls != "default":
        o["line_spacing"] = float(ls)
    pp = str(s.get("word_paper") or "default")
    if pp in PAPER_MM:
        o["paper"] = pp
    try:
        _mg = int(s.get("word_margin_mm") or 0)
    except (TypeError, ValueError):
        _mg = 0
    if 8 <= _mg <= 40:  # 1.6.8.9 mau xuat: le trang Word (mm)
        o["margin_mm"] = _mg
    if s.get("word_glossary_table"):
        o["glossary_table"] = True
    if s.get("word_dose_table"):
        o["dose_table"] = True
    return o


# ------------------------------------------------------------------ (m) khoang trang / chuong
def parse_pages(text, have=None):
    """'1-5, 8, 10-12' -> [1..5, 8, 10, 11, 12] (chi trang co trong `have` neu cho). Sai cu phap -> ValueError."""
    out = set()
    t = _n(text).replace("–", "-").replace("—", "-").replace(";", ",")
    if not t.strip():
        raise ValueError("empty")
    for part in t.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,5})\s*(?:-\s*(\d{1,5}))?", part)
        if not m:
            raise ValueError(part)
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a < 1 or b < a or b - a > 100000:
            raise ValueError(part)
        out.update(range(a, b + 1))
    if have is not None:
        out &= {int(x) for x in have}
    return sorted(out)


def filter_struct(struct, pages):
    """Ban sao NONG cua ban ghi chi gom cac trang chon (khoa trang giu nguyen so trang sach)."""
    keep = {str(int(p)) for p in pages}
    d = dict(struct)
    d["pages"] = {k: v for k, v in (struct.get("pages") or {}).items() if k in keep}
    return d


def chapters(struct):
    """[(tieu_de, trang_dau, trang_cuoi)] theo DE MUC CAP 1 (cung quy tac cap de muc cua word_flow).
    < 2 chuong -> [] (khong chia duoc - goi ham xuat ca file)."""
    try:
        from . import word_flow as W  # noqa: PLC0415

        pages = struct.get("pages") or {}
        levels = W._heading_levels(pages)
        nums = sorted(int(k) for k in pages)
        if not nums:
            return []
        starts = []
        for n in nums:
            pg = pages[str(n)]
            for r in sorted(pg.get("records") or [], key=lambda r: (r.get("order", 10 ** 6), r["bbox"][1])):
                if r.get("role") == "heading" and not W._in_box(r, pg) and levels.get(W._hkey(r)) == 1:
                    starts.append((n, _norm(r.get("trans_text") or r.get("src_text"))[:80]))
                    break
        if len(starts) < 2:
            return []
        out = []
        if starts[0][0] > nums[0]:  # trang truoc chuong dau -> 1 phan rieng, khong bo trang nao
            out.append(("", nums[0], starts[0][0] - 1))
        for i, (p, t) in enumerate(starts):
            end = (starts[i + 1][0] - 1) if i + 1 < len(starts) else nums[-1]
            out.append((t, p, end))
        return out
    except Exception as e:  # noqa: BLE001
        _note("word_extras.chapters", e)
        return []


# ------------------------------------------------------------------ (k)(l) bang cuoi file
def report_pages(struct):
    """[{page_no (0-base), orig, trans}] tu ban ghi cau truc (dung cho term_consistency / dose_report)."""
    out = []
    for k in sorted((struct.get("pages") or {}), key=int):
        recs = struct["pages"][k].get("records") or []
        o = "\n".join(_n(r.get("src_text")) for r in recs if r.get("src_text"))
        t = "\n".join(_n(r.get("trans_text")) for r in recs if r.get("trans_text"))
        out.append({"page_no": int(k) - 1, "orig": o, "trans": t})
    return out


def glossary_rows(struct, user_glossary=None, medical=False, src_lang="en", dst_lang="vi"):
    """[{term, target, kind, ok_pages, miss_pages}] - MOI thuat ngu co trong chu goc (khong chi cho lech)."""
    try:
        from . import term_consistency as tc  # noqa: PLC0415

        rep = tc.check(report_pages(struct), user_glossary=user_glossary or {}, medical=medical,
                       src_lang=src_lang, dst_lang=dst_lang, all_terms=True)
        return rep.get("terms") or []
    except Exception as e:  # noqa: BLE001
        _note("word_extras.glossary_rows", e)
        return []


def dose_rows(struct, src_lang="en", dst_lang="vi"):
    try:
        from . import dose_report as dr  # noqa: PLC0415

        return dr.check(report_pages(struct), src_lang=src_lang, dst_lang=dst_lang)
    except Exception as e:  # noqa: BLE001
        _note("word_extras.dose_rows", e)
        return None


# ------------------------------------------------------------------ (n) ban do + nhap nguoc
def _maps_dir():
    from . import config  # noqa: PLC0415

    return os.path.join(config.BASE_DIR, "cache", "word_maps")


def _corr_path():
    from . import config  # noqa: PLC0415

    return os.path.join(config.BASE_DIR, "word_corrections.json")


def _atomic_json(path, data):
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except Exception as e:  # noqa: BLE001
        _note("word_extras._atomic_json", e)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def docx_paragraphs(doc):
    """Doan THAN BAI + doan trong o bang, dung thu tu tai lieu: [(element w:p, text)]."""
    from docx.oxml.ns import qn  # noqa: PLC0415

    out = []
    for p in doc.element.body.iter(qn("w:p")):
        t = "".join(x.text or "" for x in p.iter(qn("w:t")) if not _vanished(x))
        out.append((p, t))
    return out


def _vanished(t_el):
    from docx.oxml.ns import qn  # noqa: PLC0415

    r = t_el.getparent()
    rpr = r.find(qn("w:rPr")) if r is not None else None
    return rpr is not None and rpr.find(qn("w:vanish")) is not None


def new_map_id():
    return uuid.uuid4().hex


def save_map(map_id, entries, meta=None):
    """entries: [{page, src, trans}] theo thu tu doan trong file Word. Luu trong thu muc du lieu app."""
    try:
        d = _maps_dir()
        with _lock:
            ok = _atomic_json(os.path.join(d, map_id + ".json"), {"v": 1, "meta": meta or {}, "entries": entries})
            fs = sorted((os.path.join(d, f) for f in os.listdir(d) if f.endswith(".json")), key=os.path.getmtime)
            for f in fs[:-MAP_KEEP]:
                try:
                    os.remove(f)
                except OSError:
                    pass
        return ok
    except Exception as e:  # noqa: BLE001
        _note("word_extras.save_map", e)
        return False


def import_corrections(docx_path):
    """So file Word NGUOI DUNG DA SUA voi ban do luc xuat. Tra {ok, reason, items:[{page, src, old, new}]}.
    reason: 'not_ours' (file khong do app xuat / ban do da bi xoa), 'open' (khong mo duoc), None.
    CHI DOC - khong ghi gi."""
    try:
        from docx import Document  # noqa: PLC0415

        doc = Document(docx_path)
    except Exception as e:  # noqa: BLE001
        _note("word_extras.import_open", e)
        return {"ok": False, "reason": "open", "items": []}
    ident = str(doc.core_properties.identifier or "")
    if not ident.startswith("sachdich:"):
        return {"ok": False, "reason": "not_ours", "items": []}
    mp = os.path.join(_maps_dir(), ident.split(":", 1)[1] + ".json")
    try:
        with open(mp, encoding="utf-8") as f:
            ent = json.load(f)["entries"]
    except Exception:  # noqa: BLE001
        return {"ok": False, "reason": "not_ours", "items": []}
    now = [_norm(t) for _p, t in docx_paragraphs(doc)]
    now = [t for t in now if t]
    old = [_norm(e.get("trans")) for e in ent]
    items = []
    sm = difflib.SequenceMatcher(a=old, b=now, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace":
            continue
        used = set()
        for i in range(i1, i2):
            best, bj = 0.0, None
            for j in range(j1, j2):
                if j in used:
                    continue
                r = difflib.SequenceMatcher(a=old[i], b=now[j], autojunk=False).ratio()
                if r > best:
                    best, bj = r, j
            # >= 0.5: van la CUNG doan (ban sua chu) - thap hon = doan khac han, khong ghep nham
            if bj is not None and best >= 0.5 and old[i] != now[bj]:
                used.add(bj)
                e = ent[i]
                items.append({"page": e.get("page"), "src": _norm(e.get("src")), "old": old[i], "new": now[bj]})
    return {"ok": True, "reason": None, "items": items}


def _load_corr():
    try:
        with open(_corr_path(), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("pairs"), dict):
            return d
    except FileNotFoundError:
        pass
    except Exception as e:  # noqa: BLE001 - tep hong: KHONG ghi de, bat dau rong
        _note("word_extras._load_corr", e)
    return {"v": 1, "pairs": {}}


def remember(items):
    """Ghi cac cho sua (ban da bam Ghi nho). Khoa = chu goc da chuan hoa. Tra so muc da ghi."""
    try:
        n = 0
        with _lock:
            d = _load_corr()
            for it in items or []:
                s, new = _norm(it.get("src")), _norm(it.get("new"))
                if s and new:
                    d["pairs"][s] = {"new": new, "old": _norm(it.get("old"))}
                    n += 1
            if n:
                _atomic_json(_corr_path(), d)
        return n
    except Exception as e:  # noqa: BLE001
        _note("word_extras.remember", e)
        return 0


def count_corrections():
    """1.6.8.2 D1: so cho sua dang ghi nho (cho muc 'Quen cac cho da sua')."""
    try:
        with _lock:
            return len(_load_corr().get("pairs") or {})
    except Exception as e:  # noqa: BLE001
        _note("word_extras.count", e)
        return 0


def forget_corrections():
    try:
        with _lock:
            if os.path.exists(_corr_path()):
                os.remove(_corr_path())
        return True
    except Exception as e:  # noqa: BLE001
        _note("word_extras.forget", e)
        return False


def known_corrections(struct):
    """[{page, src, trans, mine}] - cau co chu goc ban DA SUA truoc day ma ban dich lan nay KHAC ban ban sua.
    Chi de HIEN (muc 'Cho ban da sua truoc day' trong Word); khong doi chu nao."""
    try:
        P = _load_corr()["pairs"]
        if not P:
            return []
        out = []
        for k in sorted((struct.get("pages") or {}), key=int):
            for r in struct["pages"][k].get("records") or []:
                s = _norm(r.get("src_text"))
                c = P.get(s)
                if c and _norm(r.get("trans_text")) != c["new"]:
                    out.append({"page": int(k), "src": s, "trans": _norm(r.get("trans_text")), "mine": c["new"]})
        return out
    except Exception as e:  # noqa: BLE001
        _note("word_extras.known", e)
        return []
