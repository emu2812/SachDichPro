"""1.6.8.9 lane B: gop/tach chuong PDF, mau xuat theo muc dich, nen anh quet.

Nguyen tac giu nguyen cua app:
- Khong dich lai: gop/tach chi tao file nguon; ban dich da co trong bo nho
  dich (cache theo doan chu) duoc dung lai khi dich file gop/tach, trang
  trung nhau duoc dem va bao ro (dedup), khong gui lai Google.
- Xuat ra mac dinh van cung dinh dang nhu file goc: mau xuat chi doi kieu
  trinh bay (kho giay/le/co chu khi xuat Word, nen anh khi xuat PDF),
  khong doi dinh dang da chon o "Xuat ra:".
- Nen anh quet: chi thay byte anh lon, khong dong lop chu, khong dong
  ghi chu/to vang; kiem chung truoc khi thay file, khong nho hon thi
  giu nguyen ban goc. Khong bao gio ha do phan giai hieu dung duoi
  MIN_READABLE_DPI (doc ro o 150% zoom).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

MIN_READABLE_DPI = 120  # san doc ro: khong ha anh xuong duoi muc nay
DEFAULT_MAX_DPI = 170
DEFAULT_JPEG_QUALITY = 74


# ------------------------------------------------------------------ chung
def natural_key(path):
    """Thu tu ten file tu nhien (Chuong 2 truoc Chuong 10)."""
    b = os.path.basename(str(path)).lower()
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", b)]


def _atomic_save(doc, out_path, **kw):
    tmp = os.path.join(os.path.dirname(os.path.abspath(out_path)),
                       "." + os.path.basename(out_path) + ".tmp1689")
    try:
        doc.save(tmp, garbage=3, deflate=True, **kw)
        os.replace(tmp, out_path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _unique(path):
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{root} ({n}){ext}"):
        n += 1
    return f"{root} ({n}){ext}"


def _safe_name(title, fallback="Chuong"):
    s = unicodedata.normalize("NFC", str(title or "")).strip()
    s = re.sub(r'[\\/:*?"<>|]+', "-", s)
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return (s[:70].strip() or fallback)


def page_fingerprint(page):
    """Van tay trang de dem trang trung (chu + kich thuoc + anh)."""
    h = hashlib.sha1()
    h.update(f"{page.rect.width:.0f}x{page.rect.height:.0f}|".encode())
    h.update(re.sub(r"\s+", " ", page.get_text("text") or "").strip().encode("utf-8", "ignore"))
    for img in page.get_images(full=True):
        h.update(f"|{img[0]}:{img[2]}x{img[3]}".encode())
    return h.hexdigest()


# ------------------------------------------------------------------ (3) gop
def plan_merge(paths):
    """Ke hoach gop: sap thu tu tu nhien, dem trang tung file, dem trang
    trung nhau giua cac file (da dich thi cache dung lai, khong dich lai).
    Tra dict {files:[{path,title,pages}], total_pages, dup_pages}."""
    import fitz

    files = []
    seen_fp = {}
    dup = 0
    for p in sorted([str(x) for x in paths], key=natural_key):
        if not p.lower().endswith(".pdf") or not os.path.isfile(p):
            raise ValueError(f"Khong phai file PDF: {os.path.basename(p)}")
        with fitz.open(p) as d:
            if d.needs_pass:
                raise ValueError(f"File co mat khau, khong gop duoc: {os.path.basename(p)}")
            n = len(d)
            for i in range(n):
                fp = page_fingerprint(d[i])
                if fp in seen_fp:
                    dup += 1
                else:
                    seen_fp[fp] = (p, i + 1)
        files.append({"path": p,
                      "title": os.path.splitext(os.path.basename(p))[0],
                      "pages": n})
    if len(files) < 2:
        raise ValueError("Can it nhat 2 file PDF chuong de gop")
    return {"files": files,
            "total_pages": sum(f["pages"] for f in files),
            "dup_pages": dup}


def merge_pdfs(paths, out_path, separator=True, progress=None):
    """Gop cac PDF chuong thanh 1 file sach lien tuc: trang ngan chuong
    (tuy chon, mac dinh bat) + muc luc cap 1 theo chuong, muc luc goc cua
    tung file giu o cap duoi, danh dau dung trang. Ghi kem file
    <ten>.gop.json (tien do tung file, de dich tiep/dem trang trung).
    Tra report dict. Khong ghi de file goc nao."""
    import fitz

    plan = plan_merge(paths)
    out_path = _unique(out_path)
    out = fitz.open()
    toc = []
    chapters = []
    try:
        for idx, f in enumerate(plan["files"]):
            with fitz.open(f["path"]) as d:
                start = out.page_count  # 0-based cua trang ngan / trang dau
                if separator:
                    w = d[0].rect.width if len(d) else 595
                    h = d[0].rect.height if len(d) else 842
                    pg = out.new_page(width=w, height=h)
                    pg.insert_textbox(
                        fitz.Rect(60, h / 2 - 60, w - 60, h / 2 + 60),
                        f["title"], fontsize=22, align=1)
                    pg.insert_textbox(
                        fitz.Rect(60, h / 2 + 10, w - 60, h / 2 + 60),
                        f"({f['pages']} trang)", fontsize=12, align=1)
                out.insert_pdf(d)
                inner = d.get_toc()
            toc.append([1, f["title"], start + 1])
            base = start + (1 if separator else 0)
            for lvl, title, pg in inner:
                if 1 <= pg <= f["pages"]:
                    toc.append([min(int(lvl) + 1, 6), str(title), base + int(pg)])
            chapters.append(dict(f, start_page=start + 1,
                                 end_page=out.page_count))
            if progress:
                progress(idx + 1, len(plan["files"]), f["title"], f["pages"])
        out.set_toc(toc)
        total = out.page_count
        _atomic_save(out, out_path)
    finally:
        out.close()
    manifest = {"kind": "merged_book", "output": os.path.basename(out_path),
                "separator": bool(separator), "total_pages": total,
                "dup_pages": plan["dup_pages"], "chapters": chapters}
    try:
        with open(os.path.splitext(out_path)[0] + ".gop.json", "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return dict(manifest, path=out_path)


# ------------------------------------------------------------------ (3) tach
def plan_split(path, ranges_text=""):
    """Ke hoach tach: theo muc luc (chuong that, dung chung quy tac
    job_plan1688) hoac theo khoang trang '1-20, 21-45'. Tra
    (chapters [(ten, dau, cuoi)], total). Khong co muc luc/khoang -> []."""
    import fitz

    with fitz.open(path) as d:
        total = len(d)
        toc = d.get_toc()
    if str(ranges_text or "").strip():
        from .word_extras import parse_pages

        out = []
        for part in re.split(r"[;\n]+", str(ranges_text)):
            part = part.strip()
            if not part:
                continue
            pages = parse_pages(part)
            a, b = pages[0], pages[-1]
            if a < 1 or b > total or len(pages) != b - a + 1:
                raise ValueError(f"Khoang trang khong lien tuc/ngoai sach: {part}")
            out.append((f"Trang {a}-{b}", a, b))
        return out, total
    from .job_plan1688 import chapters_from_toc

    chs = chapters_from_toc(toc, total)
    # Trang truoc chuong dau (bia/muc luc) khong duoc bo: thanh 1 phan rieng.
    if chs and chs[0][1] > 1:
        chs = [("Phan dau", 1, chs[0][1] - 1)] + list(chs)
    return chs, total


def split_pdf(path, out_dir, ranges_text="", progress=None):
    """Tach sach thanh tung file chuong trong out_dir (ten co so thu tu de
    thu tu tu nhien dung), muc luc trong tung file duoc doi ve trang cua
    file do. Tra report {files:[...], chapters, total_pages}. Cac file
    chuong them vao hang doi dich dan tung chuong (ngan sach ngay tu dung)."""
    import fitz

    chapters, total = plan_split(path, ranges_text)
    if len(chapters) < 2:
        raise ValueError("Khong tach duoc: sach khong co muc luc chuong "
                         "va chua nhap khoang trang")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    files = []
    with fitz.open(path) as src:
        toc = src.get_toc()
        for idx, (title, a, b) in enumerate(chapters):
            name = f"{stem} - {idx + 1:02d} {_safe_name(title)}.pdf"
            dst = _unique(os.path.join(out_dir, name))
            out = fitz.open()
            try:
                out.insert_pdf(src, from_page=a - 1, to_page=b - 1)
                sub = [[lvl, t, pg - a + 1] for lvl, t, pg in toc
                       if a <= pg <= b]
                if sub:
                    out.set_toc(sub)
                _atomic_save(out, dst)
            finally:
                out.close()
            files.append({"path": dst, "title": title,
                          "start_page": a, "end_page": b, "pages": b - a + 1})
            if progress:
                progress(idx + 1, len(chapters), title, b - a + 1)
    return {"files": files, "chapters": chapters, "total_pages": total,
            "out_dir": out_dir}


# ------------------------------------------------------------------ (4) mau xuat
# paper/le/co chu/gian dong ap cho file Word giu bo cuc; nen anh ap cho PDF.
# "none" = nhu cu (khong doi gi). Mac dinh van cung dinh dang nhu file goc.
EXPORT_PRESETS = {
    "none": {"label": "Như hiện tại (không dùng mẫu)",
             "paper": "default", "margin_mm": 0, "font_size": 0,
             "line_spacing": "default", "compress": False},
    "screen": {"label": "Đọc trên máy",
               "paper": "A4", "margin_mm": 15, "font_size": 12,
               "line_spacing": "1.15", "compress": False},
    "print": {"label": "In giấy",
              "paper": "A4", "margin_mm": 20, "font_size": 11,
              "line_spacing": "1.0", "compress": False},
    "study": {"label": "Học — ghi chú (lề rộng)",
              "paper": "A4", "margin_mm": 30, "font_size": 12,
              "line_spacing": "1.5", "compress": False},
    "share": {"label": "Gửi chia sẻ nhẹ (file nhỏ)",
              "paper": "A5", "margin_mm": 12, "font_size": 10,
              "line_spacing": "1.0", "compress": True},
}
PRESET_ORDER = ("none", "screen", "print", "study", "share")


def preset_of(settings):
    k = str((settings or {}).get("export_preset") or "none")
    return k if k in EXPORT_PRESETS else "none"


def apply_preset(settings, name):
    """Ap mau xuat vao settings (nho lua chon). Chi doi kieu trinh bay
    Word + nen PDF; KHONG doi 'Xuat ra:' (cung dinh dang nhu goc)."""
    name = name if name in EXPORT_PRESETS else "none"
    p = EXPORT_PRESETS[name]
    settings["export_preset"] = name
    if name != "none":
        settings["word_paper"] = p["paper"]
        settings["word_font_size"] = p["font_size"]
        settings["word_line_spacing"] = p["line_spacing"]
        settings["word_margin_mm"] = p["margin_mm"]
    settings["compress_scan_pdf"] = bool(p["compress"]) or bool(
        settings.get("compress_scan_pdf") and name == "none")
    return name


def preset_summary(name):
    """Tom tat xem truoc truoc khi xuat (tieng Viet, noi ro ap vao dau)."""
    name = name if name in EXPORT_PRESETS else "none"
    p = EXPORT_PRESETS[name]
    if name == "none":
        return ("Mẫu xuất: như hiện tại. Định dạng vẫn như file gốc "
                "(chọn ở “Xuất ra:”); khổ giấy/lề/cỡ chữ giữ nguyên cài đặt Word.")
    nen = ("Có nén ảnh quét trong PDF (giữ lớp chữ + chỗ vàng, "
           "không giảm dưới mức đọc rõ)." if p["compress"]
           else "Không nén ảnh quét.")
    return (f"Mẫu xuất “{p['label']}”: khổ {p['paper']}, lề {p['margin_mm']} mm, "
            f"cỡ chữ {p['font_size']}, giãn dòng {p['line_spacing']} "
            f"(áp cho file Word giữ bố cục; PDF giữ bố cục gốc). {nen} "
            "Định dạng xuất vẫn như file gốc theo “Xuất ra:”.")


# ------------------------------------------------------------------ (6) nen anh
def _image_display_dpi(page, xref, w_px, h_px):
    """DPI hieu dung lon nhat cua anh tren trang (theo khung hien thi)."""
    best = 0.0
    try:
        rects = page.get_image_rects(xref)
    except Exception:  # noqa: BLE001
        rects = []
    for r in rects:
        if r.width > 1 and r.height > 1:
            best = max(best, w_px / (r.width / 72.0), h_px / (r.height / 72.0))
    return best


def compress_scan_pdf(src, dst=None, max_dpi=DEFAULT_MAX_DPI,
                      quality=DEFAULT_JPEG_QUALITY):
    """Nen anh quet lon trong PDF: ha anh DPI cao xuong max_dpi (san
    MIN_READABLE_DPI) + ma lai JPEG. Chi anh hien thi lon moi dong vao;
    anh nho/logo/anh co trong suot giu nguyen. Lop chu + ghi chu/to vang
    khong dong. Kiem chung trang/chu/ghi chu truoc khi thay; khong nho
    hon ban goc thi giu nguyen. dst=None -> nen tai cho (an toan, co kiem).
    Tra report {ok, before, after, saved_pct, images_changed, pages,
    annots_before, annots_after, text_same, reason}."""
    import fitz

    max_dpi = max(MIN_READABLE_DPI, int(max_dpi or DEFAULT_MAX_DPI))
    quality = max(55, min(92, int(quality or DEFAULT_JPEG_QUALITY)))
    before = os.path.getsize(src)
    rep = {"ok": False, "before": before, "after": before, "saved_pct": 0.0,
           "images_changed": 0, "pages": 0, "annots_before": 0,
           "annots_after": 0, "text_same": True, "reason": ""}
    doc = fitz.open(src)
    try:
        rep["pages"] = len(doc)
        texts0 = []
        for page in doc:
            texts0.append(page.get_text("text") or "")
            rep["annots_before"] += sum(1 for _ in (page.annots() or []))
        done_xrefs = set()
        for page in doc:
            for img in page.get_images(full=True):
                xref, smask, w_px, h_px = img[0], img[1], img[2], img[3]
                if xref in done_xrefs or smask:
                    continue  # da xu ly / co trong suot -> giu nguyen
                done_xrefs.add(xref)
                if w_px < 400 or h_px < 400:
                    continue  # anh nho: khong phai anh quet trang
                dpi = _image_display_dpi(page, xref, w_px, h_px)
                if dpi <= max_dpi * 1.12:
                    continue  # da vua doc ro, ha nua chi hai chat luong
                scale = max_dpi / dpi
                nw, nh = max(1, int(w_px * scale)), max(1, int(h_px * scale))
                pix = fitz.Pixmap(doc, xref)
                if pix.n - pix.alpha > 3:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                if pix.alpha:
                    pix = fitz.Pixmap(pix, 0)
                # Ha kich thuoc bang PIL (da dong goi san trong app).
                from PIL import Image
                import io

                im = Image.frombytes(
                    "RGB" if pix.n >= 3 else "L",
                    (pix.width, pix.height), pix.samples)
                im = im.resize((nw, nh), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=quality, optimize=True)
                new = buf.getvalue()
                old_len = len(doc.xref_stream(xref) or b"")
                if len(new) >= old_len:
                    continue  # khong loi thi khong thay
                _before = {i[0] for i in page.get_images(full=True)}
                page.replace_image(xref, stream=new)
                for _i in page.get_images(full=True):
                    if _i[0] in _before:
                        continue
                    _t, _v = doc.xref_get_key(page.xref, "Resources")
                    if _t == "xref":
                        doc.xref_set_key(int(_v.split()[0]),
                                         f"XObject/{_i[7]}", "null")
                    else:
                        doc.xref_set_key(page.xref,
                                         f"Resources/XObject/{_i[7]}", "null")
                page._image_info = None
                rep["images_changed"] += 1
        if not rep["images_changed"]:
            rep["reason"] = "khong co anh quet lon can nen"
            return rep
        tmp_dst = dst or (src + ".nen1689.tmp.pdf")
        _atomic_save(doc, tmp_dst)
    finally:
        doc.close()
    # Kiem chung file moi truoc khi nhan.
    try:
        with fitz.open(tmp_dst) as d2:
            ok_pages = len(d2) == rep["pages"]
            texts1 = [p.get_text("text") or "" for p in d2]
            rep["annots_after"] = sum(
                sum(1 for _ in (p.annots() or [])) for p in d2)
        rep["text_same"] = texts1 == texts0
        after = os.path.getsize(tmp_dst)
        if not ok_pages or not rep["text_same"] or \
                rep["annots_after"] != rep["annots_before"]:
            os.remove(tmp_dst)
            rep["reason"] = "kiem chung khong dat, giu nguyen ban goc"
            rep["images_changed"] = 0
            return rep
        if after >= before:
            os.remove(tmp_dst)
            rep["reason"] = "khong nho hon ban goc, giu nguyen"
            rep["images_changed"] = 0
            return rep
        if dst is None:
            os.replace(tmp_dst, src)
            rep["after"] = os.path.getsize(src)
        else:
            rep["after"] = after
        rep["ok"] = True
        rep["saved_pct"] = round(100.0 * (before - rep["after"]) / before, 1)
        return rep
    except Exception as e:  # noqa: BLE001 - nen loi thi giu ban goc
        try:
            if os.path.exists(tmp_dst):
                os.remove(tmp_dst)
        except OSError:
            pass
        rep["reason"] = f"loi nen ({type(e).__name__}), giu nguyen ban goc"
        rep["images_changed"] = 0
        return rep


# ------------------------------------------------- (1) chuong + trang in
def page_labels(path):
    """Nhan trang in cua tung trang PDF (tu /PageLabels), [] neu khong co
    hoac nhan trung so trang PDF (khong co thong tin trang in rieng)."""
    import fitz

    try:
        with fitz.open(path) as d:
            labels = [str(d[i].get_label() or "").strip() for i in range(len(d))]
    except Exception:  # noqa: BLE001
        return []
    if not any(labels) or all(
            lb == str(i + 1) for i, lb in enumerate(labels) if lb):
        return []
    return labels


def chapters_with_printed(path):
    """Danh sach chuong DUNG CHUNG voi tach chuong (plan_split) kem trang
    in dau/cuoi (tu nhan trang). Tra (rows, total, has_printed) voi row =
    {title, a, b, printed_a, printed_b} (a/b la trang PDF 1-based)."""
    chapters, total = plan_split(path)
    labels = page_labels(path)

    def lab(p):
        return labels[p - 1] if labels and labels[p - 1] else str(p)

    rows = [{"title": t, "a": a, "b": b,
             "printed_a": lab(a), "printed_b": lab(b)}
            for t, a, b in chapters]
    return rows, total, bool(labels)


def printed_range_to_pdf(path, text):
    """Khoang trang IN '120-145' (hoac '120') -> (a, b) trang PDF 1-based
    theo nhan trang; khong co nhan rieng thi trang in = trang PDF.
    Khong tim thay -> ValueError noi ro."""
    m = re.fullmatch(r"\s*(\S+?)\s*(?:[-–—]\s*(\S+?)\s*)?", str(text or ""))
    if not m:
        raise ValueError("Khoang trang in khong dung dang, vd: 120-145")
    lo, hi = m.group(1), m.group(2) or m.group(1)
    labels = page_labels(path)
    if not labels:
        try:
            a, b = int(lo), int(hi)
        except ValueError:
            raise ValueError("Sach khong co nhan trang in rieng; "
                             "hay nhap so trang PDF") from None
        import fitz

        with fitz.open(path) as d:
            total = len(d)
        if a < 1 or b < a or b > total:
            raise ValueError(f"Khoang trang ngoai sach (1-{total})")
        return a, b
    idx = {}
    for i, lb in enumerate(labels):
        if lb and lb not in idx:
            idx[lb] = i + 1
    if lo not in idx or hi not in idx:
        raise ValueError(f"Khong tim thay trang in {lo if lo not in idx else hi} "
                         "trong nhan trang cua sach")
    a, b = idx[lo], idx[hi]
    if b < a:
        raise ValueError("Trang in cuoi nho hon trang in dau")
    return a, b


# ------------------------------------------- (3) kiem tham chieu Hinh/Bang
_FIG_RE = re.compile(
    r"\b(Hình|Hinh|Figure|Fig\.?|Bảng|Bang|Table)\s*"
    r"(\d+(?:[.\-–]\d+)*[a-zA-Z]?)\b")


def _fig_kind(word):
    return "table" if word.lower() in ("bảng", "bang", "table") else "figure"


def check_figure_refs(path):
    """Kiem Hinh/Bang duoc nhac trong chu co ton tai khong: chu thich
    (dong bat dau bang 'Hinh x'/'Figure x'/'Bang y'/'Table y') so voi moi
    lan nhac. Tra {captions, mentions, missing, duplicates, ok} - chi
    bao su that doc duoc tu lop chu, khong bia hinh/bang nao. Sach scan
    khong lop chu -> mentions rong, bao ro qua 'pages_with_text'."""
    import fitz

    captions, mentions = {}, {}
    pages_with_text = 0
    with fitz.open(path) as d:
        total = len(d)
        for pno in range(total):
            text = d[pno].get_text("text") or ""
            if text.strip():
                pages_with_text += 1
            for line in text.splitlines():
                for m in _FIG_RE.finditer(line):
                    key = (_fig_kind(m.group(1)),
                           m.group(2).replace("–", "-").rstrip("."))
                    head = line[:m.start()].strip(" \t•-–—:;()[]")
                    if not head:  # dau dong = chu thich cua hinh/bang do
                        captions.setdefault(key, [])
                        if pno + 1 not in captions[key]:
                            captions[key].append(pno + 1)
                    else:
                        mentions.setdefault(key, [])
                        if pno + 1 not in mentions[key]:
                            mentions[key].append(pno + 1)
    missing = [{"kind": k, "num": n, "mention_pages": mentions[(k, n)]}
               for (k, n) in sorted(mentions) if (k, n) not in captions]
    duplicates = [{"kind": k, "num": n, "caption_pages": v}
                  for (k, n), v in sorted(captions.items()) if len(v) > 1]
    ok = [{"kind": k, "num": n, "caption_pages": captions[(k, n)],
           "mention_pages": mentions.get((k, n), [])}
          for (k, n) in sorted(captions)]
    return {"pages": total, "pages_with_text": pages_with_text,
            "captions": ok, "missing": missing, "duplicates": duplicates}


# ------------------------------------------- (4) dau trang chuong khi xuat
def ensure_chapter_bookmarks(pdf_path, chapters=None, title=None):
    """Dam bao PDF xuat co dau trang chuong bam nhay dung trang: da co
    muc luc thi giu nguyen; chua co thi gan tu chapters [(ten, dau, cuoi)]
    (trang PDF 1-based trong CHINH file nay) hoac 1 chuong title o trang 1
    (xuat chuong rieng). Tra so dau trang cap 1 sau khi gan."""
    import fitz

    with fitz.open(pdf_path) as d:
        toc = d.get_toc()
        if any(lvl == 1 for lvl, _t, _p in toc):
            return sum(1 for lvl, _t, _p in toc if lvl == 1)
        rows = []
        for t, a, _b in chapters or []:
            if 1 <= int(a) <= len(d):
                rows.append([1, str(t), int(a)])
        if not rows and title:
            rows = [[1, str(title), 1]]
        if not rows:
            return 0
        d.set_toc(rows)
        tmp = pdf_path + ".bookmark1689.tmp.pdf"
        d.save(tmp, garbage=3, deflate=True)
    os.replace(tmp, pdf_path)
    return len(rows)


# --------------------------------- (1) kiem lien tuc trang/chuong truoc dich
_CH_NUM_RE = re.compile(
    r"(?:chương|chuong|chapter|bài|bai)\s*(\d+)", re.IGNORECASE)


def _seq_issues(nums, what):
    """nums: [(so, mo_ta)] theo thu tu xuat hien -> thieu/trung/dao."""
    issues = []
    seen = {}
    prev = None
    for n, where in nums:
        if n in seen:
            issues.append(f"{what} {n} trùng ({seen[n]} và {where})")
        seen[n] = where
        if prev is not None and n < prev:
            issues.append(f"{what} đảo thứ tự: {prev} rồi tới {n} ({where})")
        prev = max(prev or n, n) if prev is not None else n
    if nums:
        have = {n for n, _ in nums}
        lo, hi = min(have), max(have)
        missing = [n for n in range(lo, hi + 1) if n not in have]
        if missing:
            issues.append(f"{what} thiếu: "
                          + ", ".join(map(str, missing[:20]))
                          + ("…" if len(missing) > 20 else ""))
    return issues


def check_continuity(paths):
    """Kiem lien tuc truoc khi dich (truoc khi ton luot Google): so trang
    in thieu/trung/dao, so chuong thieu/trung/dao, trang trung nhau,
    trang trang; nhieu file (gop chuong) kiem ca lien tuc giua cac file
    theo thu tu tu nhien. Tra {issues:[...], files:[...]}."""
    import fitz

    issues, files = [], []
    all_chapters, all_printed, seen_fp = [], [], {}
    for p in sorted([str(x) for x in paths
                     if str(x).lower().endswith(".pdf")], key=natural_key):
        name = os.path.basename(p)
        try:
            with fitz.open(p) as d:
                total, toc = len(d), d.get_toc()
                labels = [str(d[i].get_label() or "").strip()
                          for i in range(total)]
                blank, dup = [], 0
                for i in range(total):
                    if not (d[i].get_text("text") or "").strip() and \
                            not d[i].get_images(full=True):
                        blank.append(i + 1)
                    fp = page_fingerprint(d[i])
                    if fp in seen_fp:
                        dup += 1
                    else:
                        seen_fp[fp] = f"{name} trang {i + 1}"
        except Exception as e:  # noqa: BLE001
            issues.append(f"{name}: không mở được ({type(e).__name__})")
            continue
        files.append({"path": p, "pages": total})
        printed = [(int(lb), f"{name} trang PDF {i + 1}")
                   for i, lb in enumerate(labels) if lb.isdigit()]
        if printed and [n for n, _ in printed] != list(range(1, total + 1)):
            issues += [f"{name}: {s}" for s in
                       _seq_issues(printed, "Trang in")]
            all_printed += printed
        chapters = []
        for lvl, title, pg in toc:
            m = _CH_NUM_RE.search(str(title))
            if m and lvl <= 2:
                chapters.append((int(m.group(1)),
                                 f"{name} trang {pg} “{title}”"))
        issues += [f"{name}: {s}" for s in _seq_issues(chapters, "Chương")]
        all_chapters += chapters
        if blank:
            issues.append(f"{name}: {len(blank)} trang trắng "
                          f"(trang {', '.join(map(str, blank[:10]))})")
        if dup:
            issues.append(f"{name}: {dup} trang trùng nội dung với trang "
                          "trước (đã dịch thì dùng lại bộ nhớ)")
    if len(files) > 1:
        issues += ["Gộp nhiều file: " + s for s in
                   _seq_issues(all_chapters, "Chương")]
        if all_printed:
            issues += ["Gộp nhiều file: " + s for s in
                       _seq_issues(all_printed, "Trang in")]
    # Bo trung dong canh bao (kiem tung file + gop co the trung y)
    seen, uniq = set(), []
    for s in issues:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return {"issues": uniq, "files": files}


# --------------------------------- (2) kiem ban xuat so voi goc
def _pdf_counts(path):
    import fitz

    with fitz.open(path) as d:
        per_page = []
        for page in d:
            blocks = [b for b in page.get_text("blocks")
                      if (b[4] or "").strip()]
            per_page.append({"blocks": len(blocks),
                             "images": len(page.get_images(full=True)),
                             "chars": len(page.get_text("text") or "")})
        return {"pages": len(d), "per_page": per_page,
                "blocks": sum(p["blocks"] for p in per_page),
                "images": sum(p["images"] for p in per_page)}


def compare_export(src, out):
    """So ban xuat voi goc: trang/doan/hinh (PDF) hoac doan/bang/hinh
    (Word). Tra {ok, issues:[{page, text}], src:{}, out:{}}. Chi bao
    lech do duoc; ban dich dai/ngan hon goc la binh thuong nen khong
    so ky tu."""
    issues = []
    if str(out).lower().endswith(".docx"):
        from docx import Document

        def counts(p):
            d = Document(p)
            return {"paragraphs": len([x for x in d.paragraphs
                                       if x.text.strip()]),
                    "tables": len(d.tables),
                    "images": len(d.inline_shapes),
                    "sections": len(d.sections)}
        b = counts(out)
        a = counts(src) if str(src).lower().endswith(".docx") else None
        if a is None:
            pc = _pdf_counts(src)
            a = {"paragraphs": pc["blocks"], "tables": None,
                 "images": pc["images"], "sections": pc["pages"]}
        for k, ten in (("paragraphs", "đoạn"), ("tables", "bảng"),
                       ("images", "hình")):
            if a.get(k) is not None and a[k] != b[k]:
                issues.append({"page": None,
                               "text": f"Số {ten}: gốc {a[k]} → bản xuất {b[k]}"})
        return {"ok": not issues, "issues": issues, "src": a, "out": b}
    a, b = _pdf_counts(src), _pdf_counts(out)
    if a["pages"] != b["pages"]:
        issues.append({"page": None,
                       "text": f"Số trang: gốc {a['pages']} → bản xuất {b['pages']}"})
    for i in range(min(a["pages"], b["pages"])):
        pa, pb = a["per_page"][i], b["per_page"][i]
        if pa["images"] != pb["images"]:
            issues.append({"page": i + 1,
                           "text": f"Trang {i + 1}: số hình gốc {pa['images']}"
                                   f" → bản xuất {pb['images']}"})
        if pa["blocks"] and pb["blocks"] == 0:
            issues.append({"page": i + 1,
                           "text": f"Trang {i + 1}: gốc có {pa['blocks']} đoạn "
                                   "chữ, bản xuất không có đoạn nào"})
    if a["images"] != b["images"] and not any(
            "số hình" in x["text"] for x in issues):
        issues.append({"page": None,
                       "text": f"Tổng số hình: gốc {a['images']} → "
                               f"bản xuất {b['images']}"})
    return {"ok": not issues, "issues": issues,
            "src": {k: a[k] for k in ("pages", "blocks", "images")},
            "out": {k: b[k] for k in ("pages", "blocks", "images")}}
