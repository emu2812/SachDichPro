"""N-A / N-B (1.6.8, PREP-6): DEM chu nam TRONG ANH (truoc khi xay "ve ban dich len anh").

- Word/Excel (.docx/.xlsx): moi anh trong word/media, xl/media (ca anh trong suot: ghep nen trang bang
  imageprep.load_image cua app - KS-8) -> Tesseract (eng+vie) -> dem tu "that" (>= 2 chu cai, conf >= 60).
- PDF so (N-B): moi anh raster tren trang co lop chu (bo qua trang scan: anh phu >= 85% trang - trang do da
  qua OCR ca trang) -> cat anh dung khung tren trang -> Tesseract -> dem tu; TRU tu da co trong lop chu PDF
  nam trong khung anh (nhan vector khong tinh - app da dich).
In TSV: file, anh, kich thuoc, so_tu, vi_du. Dong cuoi: TONG. Chi DOC, khong sua file.
Chay: python tools/count_picture_text.py <file|thu_muc> [...]  (TESSERACT_CMD=<duong dan> neu can)
"""
import io
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None

from app import imageprep  # noqa: E402

WORD = re.compile(r"[^\W\d_]{3,}")
URL = re.compile(r"(?i)(www\.|https?:|\.com\b)")
CONF_MIN = 75  # do tren 14 trang so G1/G4: conf 60 -> nhieu tu rac tu anh chup ("wy lI ww")
MIN_SIDE = 40  # anh nho hon (icon, gach dau dong) bo qua


def _tess():
    cmd = os.environ.get("TESSERACT_CMD")
    if cmd and pytesseract is not None:
        pytesseract.pytesseract.tesseract_cmd = cmd


def ocr_words(img):
    """[(tu, conf, (x0,y0,x1,y1))] tu that tren anh RGB."""
    if pytesseract is None:
        raise RuntimeError("thieu pytesseract")
    w, h = img.size
    scale = 1
    if min(w, h) < 600:  # anh nho -> phong to cho Tesseract (chu nhan ~10 px)
        scale = 2 if min(w, h) >= 300 else 3
        img = img.resize((w * scale, h * scale), Image.LANCZOS)
    d = pytesseract.image_to_data(img, lang="eng+vie", config="--psm 11", output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        try:
            c = float(d["conf"][i])
        except (TypeError, ValueError):
            c = -1
        if c >= CONF_MIN and WORD.search(t) and not URL.search(t):
            x, y, ww, hh = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            out.append((t, c, (x / scale, y / scale, (x + ww) / scale, (y + hh) / scale)))
    return out


def count_office(path):
    rows = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if not re.match(r"(word|xl|ppt)/media/", n):
                continue
            ext = os.path.splitext(n)[1].lower()
            if ext not in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"):
                rows.append((os.path.basename(path), n, "-", -1, f"bo qua dinh dang {ext}"))
                continue
            data = z.read(n)
            try:
                img = imageprep.load_image(io.BytesIO(data))
            except Exception as e:  # noqa: BLE001
                rows.append((os.path.basename(path), n, "-", -1, f"khong mo duoc: {type(e).__name__}"))
                continue
            if min(img.size) < MIN_SIDE:
                rows.append((os.path.basename(path), n, f"{img.size[0]}x{img.size[1]}", 0, "anh nho - bo qua"))
                continue
            ws = ocr_words(img)
            rows.append((os.path.basename(path), n, f"{img.size[0]}x{img.size[1]}", len(ws),
                         " ".join(w for w, _, _ in ws[:12])))
    return rows


def count_pdf(path):
    import fitz

    rows = []
    doc = fitz.open(path)
    for pno, page in enumerate(doc):
        area = abs(page.rect)
        infos = page.get_image_info(xrefs=True)
        cover = sum(abs(fitz.Rect(i["bbox"]) & page.rect) for i in infos)
        if infos and cover >= 0.85 * area:
            rows.append((os.path.basename(path), f"trang {pno + 1}", "-", -1, "trang scan (OCR ca trang) - bo qua"))
            continue
        vec_words = page.get_text("words")
        for k, info in enumerate(infos):
            r = fitz.Rect(info["bbox"]) & page.rect
            if r.is_empty or r.width < 20 or r.height < 20:
                continue
            pix = page.get_pixmap(clip=r, dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
            # chi chu RASTER: che chu vector (lop chu PDF) trong khung truoc khi OCR
            from PIL import ImageDraw

            dr = ImageDraw.Draw(img)
            sx, sy = img.size[0] / r.width, img.size[1] / r.height
            n_vec = 0
            for vw in vec_words:
                wr = fitz.Rect(vw[:4])
                if wr.intersects(r):
                    n_vec += 1
                    dr.rectangle([(wr.x0 - r.x0) * sx - 1, (wr.y0 - r.y0) * sy - 1,
                                  (wr.x1 - r.x0) * sx + 1, (wr.y1 - r.y0) * sy + 1], fill="white")
            ws = ocr_words(img)
            rows.append((os.path.basename(path), f"trang {pno + 1} anh {k + 1} (vector trong khung: {n_vec})",
                         f"{int(r.width)}x{int(r.height)}pt", len(ws), " ".join(w for w, _, _ in ws[:12])))
    return rows


def main(argv):
    _tess()
    files = []
    for a in argv:
        if os.path.isdir(a):
            for dp, _, fs in os.walk(a):
                files += [os.path.join(dp, f) for f in fs if f.lower().endswith((".docx", ".xlsx", ".pptx", ".pdf"))]
        else:
            files.append(a)
    total, n_img = 0, 0
    print("file\tanh\tkich_thuoc\tso_tu\tvi_du")
    for f in sorted(files):
        try:
            rows = count_pdf(f) if f.lower().endswith(".pdf") else count_office(f)
        except Exception as e:  # noqa: BLE001
            rows = [(os.path.basename(f), "-", "-", -1, f"LOI {type(e).__name__}: {e}")]
        for r in rows:
            print("\t".join(str(x) for x in r))
            if r[3] > 0:
                total += r[3]
                n_img += 1
    print(f"TONG\t{n_img} anh co chu\t-\t{total}\t-")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
