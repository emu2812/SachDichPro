"""Tien xu ly anh cho OCR sach - cang ky cang chuan.

Pipeline (thu tu quan trong):
  1. Nhat anh goc ve DPI chuan (upscale neu anh mo / DPI thap)
  2. Tu xoay trang (OSD cua Tesseract, neu bat)
  3. Chinh thang trang (deskew) - lech 0.5 do cung lam giam do chinh xac
  4. Xoa bong / nen khong deu (chia anh cho nen mo)
  5. Xam + tang tuong phan + khu nhieu
  6. Nhi phan hoa Otsu (chu den / nen trang sach)
Moi buoc deu co the bat/tat trong Cai dat. Ham tra ve anh PIL san sang OCR
kem ban bao cao cac buoc da ap dung (de hien thi trong log chat luong).
"""

import math

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
except ImportError:  # Pillow la bat buoc, bao loi ro rang o gui
    Image = None

from .lazy_mod import lazy_module
from .lazy_mod import missing as _missing


# PERF (v1.6.7): numpy + OpenCV nap TRE (lan dung dau) - khong con lam cham
# luc mo app (~0,3 s tren VM). "Khong co / import loi" kiem bang _missing(),
# cung nghia voi ``np is None`` cu.
def _load_np():
    import numpy

    return numpy


def _load_cv2():
    import cv2 as _cv2

    return _cv2


np = lazy_module("numpy", _load_np)
cv2 = lazy_module("cv2", _load_cv2)


def load_image(path):
    """Doc anh tu file, chuyen ve RGB."""
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "PA"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    return img


def _median_line_height(gray_img):
    """Chieu cao dong chu trung vi (px) tren anh xam, do bang cac doan
    hang co muc (gop khe <= 5px do dau cham/mu gay ra, nhu
    _merge_false_splits). Tra ve None neu khong do duoc (trang trang,
    chi co anh). Dung de quyet dinh upscale theo co chu that."""
    if _missing(np):
        return None
    try:
        arr = np.array(gray_img)
        row_ink = (arr < 128).sum(axis=1)
        has = row_ink >= 3
        runs, start = [], None
        for y, v in enumerate(has):
            if v and start is None:
                start = y
            elif not v and start is not None:
                if runs and start - runs[-1][1] <= 5:
                    runs[-1] = (runs[-1][0], y)
                else:
                    runs.append((start, y))
                start = None
        if start is not None:
            if runs and start - runs[-1][1] <= 5:
                runs[-1] = (runs[-1][0], len(has))
            else:
                runs.append((start, len(has)))
        heights = [b - a for a, b in runs if 8 <= b - a <= 120]
        if not heights:
            return None
        return float(np.median(heights))
    except Exception:
        return None


def upscale(img, target_dpi=300, src_dpi=None):
    """Phong anh len neu CHU nho: chu < 30px chieu cao la ke thu cua OCR.
    m8 (sua tan goc): ban cu phong theo CHIEU RONG (muc 2200px) - anh
    hep chu to 60px van bi phong 2.2x va bao cao bao nham '(chu qua
    nho)', anh rong 2500px chu nho 12px thi khong phong (OCR 94.8% thay
    vi 95.4%). Ban moi do chieu cao dong that tren anh xam va phong de
    chu dat 30px (toi da 3.0x); khong do duoc dong chu thi dung quy tac
    rong cu. Bao cao '(chu qua nho)' luc nay dung that vi chi phong khi
    chu < 30px."""
    if src_dpi and src_dpi >= target_dpi:
        return img, 1.0
    w, h = img.size
    line_h = _median_line_height(img.convert("L"))
    if line_h is not None:
        if line_h >= 30.0:
            return img, 1.0
        scale = min(30.0 / line_h, 3.0)
        new = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        return new, scale
    # Khong do duoc dong chu (trang trang / chi co anh): quy tac rong cu.
    if w >= 2200:
        return img, 1.0
    scale = 2200 / max(w, 1)
    scale = min(scale, 3.0)
    new = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    return new, scale


def remove_shadow(img):
    """Xoa bong / anh sang khong deu: dung OpenCV neu co, neu khong giu nguyen."""
    if _missing(cv2) or _missing(np):
        return img
    try:
        arr = np.array(img.convert("L"))
        dilated = cv2.dilate(arr, np.ones((7, 7), np.uint8))
        bg = cv2.medianBlur(dilated, 21)
        diff = 255 - cv2.absdiff(arr, bg)
        norm = cv2.normalize(diff, None, 0, 255, cv2.NORM_MINMAX)
        return Image.fromarray(norm).convert("RGB")
    except Exception:
        return img


def flatten_background(img):
    """Khu nen o / vet o / anh sang khong deu KHONG can OpenCV (ban exe
    khong kem OpenCV -> remove_shadow la no-op, Otsu toan cuc tren trang
    co vet o nau xoa mat ca doan chu: do that v1.6.6 CER 50-88%).

    Cach lam: uoc luong mau giay tai tung vung = MaxFilter (chu den bi
    xoa vi giay sang hon chu) tren anh thu nho, lam min, phong lai, roi
    chia: pixel / nen * 255 -> giay thanh trang deu, chu giu do dam
    tuong doi so voi giay xung quanh no.
    """
    if _missing(np):
        return img
    g = ImageOps.grayscale(img)
    w, h = g.size
    k = 4  # thu nho 4 lan cho nhanh (trang 300 dpi 2480 px -> 620 px)
    small = g.resize((max(1, w // k), max(1, h // k)), Image.BILINEAR)
    # Cua so 15 px (= 60 px anh goc ~ 5 mm @300 dpi) rong hon net chu
    # dam nhat (chu dam 14pt ~ 8 px) nen chu bi xoa khoi anh nen.
    bg = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(6))
    bg = bg.resize((w, h), Image.BILINEAR)
    a = np.asarray(g, dtype=np.float32)
    b = np.maximum(np.asarray(bg, dtype=np.float32), 1.0)
    out = np.clip(a / b * 255.0, 0, 255).astype("uint8")
    return Image.fromarray(out).convert("RGB")


def denoise(img):
    """Khu nhieu hat giu canh chu: median filter nhe (khong lam mo chu)."""
    return img.filter(ImageFilter.MedianFilter(size=3))


def to_grayscale(img):
    return ImageOps.grayscale(img)


def enhance_contrast(img):
    img = ImageEnhance.Contrast(img).enhance(1.6)
    img = ImageEnhance.Sharpness(img).enhance(1.8)
    return img


def otsu_threshold(gray):
    """Nguong Otsu tu viet (khong phu thuoc OpenCV). Tra ve anh nhi phan."""
    if not _missing(np):
        arr = np.array(gray)
        hist = np.bincount(arr.ravel(), minlength=256).astype(float)
        total = arr.size
        sum_total = float((hist * np.arange(256)).sum())
        sum_b, w_b, max_var, thr = 0.0, 0.0, -1.0, 127
        for i in range(256):
            w_b += hist[i]
            if w_b == 0:
                continue
            w_f = total - w_b
            if w_f == 0:
                break
            sum_b += i * hist[i]
            m_b = sum_b / w_b
            m_f = (sum_total - sum_b) / w_f
            var = w_b * w_f * (m_b - m_f) ** 2
            if var > max_var:
                max_var, thr = var, i
        return gray.point(lambda p: 255 if p > thr else 0), thr
    return gray.point(lambda p: 255 if p > 140 else 0), 140


def _deskew_angle_numpy(gray):
    """Do goc lech bang projection profile (khong can OpenCV):
    xoay thu anh nho theo tung goc, goc nao lam tong muc theo hang
    'nhon' nhat (phuong sai lon nhat) thi trang thang nhat. Trang
    thang: moi hang hoac day muc (dong chu) hoac trong (khoang trang);
    trang lech: muc trai deu moi hang nen phuong sai thap."""
    if _missing(np):
        return 0.0
    try:
        arr = np.array(gray)
        h, w = arr.shape
        if w > 800:
            s = 800 / w
            small = np.array(Image.fromarray(arr).resize((800, int(h * s)), Image.BILINEAR))
        else:
            small = arr

        def _score(ang):
            # Xoay anh XAM roi moi nhi phan hoa: fillcolor=255 la nen
            # trang nen goc bo sung khong tinh la muc. (Ban cu xoay anh
            # nhi phan da dao cuc (muc=255) nen goc bo sung thanh "muc",
            # phuong sai tang dan theo |goc| va luon chon 5.0 do cho ca
            # trang thang - loi that, lam CER trang ngan 0.004 -> 0.896.)
            if abs(ang) < 0.15:
                rot = small
            else:
                rot = np.array(
                    Image.fromarray(small).rotate(-ang, resample=Image.BILINEAR, fillcolor=255)
                )
            binary = (rot < 128).astype(np.float32)
            return float(binary.sum(axis=1).var())

        score0 = _score(0.0)
        best_ang, best_score = 0.0, score0
        for i in range(-10, 11):
            ang = i * 0.5
            if abs(ang) < 0.15:
                continue
            sc = _score(ang)
            if sc > best_score:
                best_score, best_ang = sc, ang
        # Chi sua khi ro rang tot hon trang thang (tranh sua ao do nhieu
        # o trang it dong - sua sai 5 do te hon de yen trang lech 3 do).
        if best_ang != 0.0 and best_score < score0 * 1.02:
            return 0.0
        return best_ang
    except Exception:
        return 0.0


def deskew_angle(gray):
    """Do goc lech: Hough (OpenCV) neu co, neu khong dung projection
    profile bang numpy - luc nao cung hoat dong, khong phu thuoc cv2
    (cv2 khong co trong cai dat mac dinh). Tra ve 0.0 neu khong do duoc."""
    if not _missing(cv2) and not _missing(np):
        try:
            arr = np.array(gray)
            edges = cv2.Canny(arr, 50, 150)
            lines = cv2.HoughLinesP(
                edges, 1, np.pi / 180, 200, minLineLength=arr.shape[1] // 3, maxLineGap=20
            )
            if lines is not None:
                angles = []
                for line in lines[:, 0, :]:
                    x1, y1, x2, y2 = line
                    if abs(x2 - x1) < 40:
                        continue
                    a = math.degrees(math.atan2(y2 - y1, x2 - x1))
                    if -15 < a < 15:
                        angles.append(a)
                if angles:
                    angles.sort()
                    # Hough tra goc doc cua dong chu (duong doc xuong
                    # phai = +3 do cho trang lech CW 3 do); de sua phai
                    # xoay NGUOC LAI nen tra ve -goc (cung quy uoc voi
                    # ban numpy: gia tri tra ve la goc truyen cho rotate()).
                    return -angles[len(angles) // 2]
        except Exception:
            pass
    return _deskew_angle_numpy(gray)


def rotate(img, angle):
    if abs(angle) < 0.15:
        return img
    # PREP-6b (PC B1 17:31): fillcolor RGB tren anh che do "L"/"1"/"RGBA"/"P" -> TypeError/sai mau. Nen TRANG
    # theo dung che do anh; "P"/"1" -> doi sang "L"/"RGB" truoc (BICUBIC khong ap duoc cho anh bang mau).
    mode = img.mode
    if mode == "P":
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
        mode = img.mode
    elif mode == "1":
        img = img.convert("L")
        mode = "L"
    elif mode not in ("L", "RGB", "RGBA", "LA", "I", "F", "CMYK"):
        img = img.convert("RGB")
        mode = "RGB"
    white = {"L": 255, "LA": (255, 255), "RGB": (255, 255, 255), "RGBA": (255, 255, 255, 255),
             "I": 255, "F": 255.0, "CMYK": (0, 0, 0, 0)}[mode]
    return img.rotate(-angle, resample=Image.BICUBIC, expand=False, fillcolor=white)


def preprocess(img, settings=None, return_gray=False):
    """Chay full pipeline. Tra ve (anh_da_xu_ly, bao_cao: dict).

    return_gray=True: tra them anh XAM da phong + chinh thang + khu nen
    (CUNG toa do voi anh nhi phan, chua nhi phan hoa). Tesseract doc anh
    xam nay dung dau tieng Viet hon han anh nhi phan khi trang mo (do that
    2026-11-22: trang mo/scan xau, anh nhi phan sai "thể"->"thế",
    "tuổi"->"tuối"; anh xam + tessdata_best 0 loi) - vi Otsu xoa mat net
    mong phan biet dau hoi voi dau sac.
    """
    s = settings or {}
    report = {"steps": [], "angle": 0.0, "scale": 1.0, "threshold": None}
    if Image is None:
        raise RuntimeError("Thiếu thư viện Pillow. Xem hướng dẫn cài đặt trong README")

    if s.get("ocr_upscale", True):
        img, scale = upscale(img, target_dpi=s.get("ocr_dpi", 300))
        report["scale"] = round(scale, 2)
        if scale > 1.0:
            report["steps"].append(f"Phong anh x{scale:.2f} (chu qua nho)")
    if s.get("ocr_deskew", True):
        gray = to_grayscale(img)
        ang = deskew_angle(gray)
        report["angle"] = round(ang, 2)
        if abs(ang) >= 0.15:
            img = rotate(img, ang)
            report["steps"].append(f"Chinh thang trang {ang:+.2f} do")
    # Khu nen o / vet o / bong: LUON dung flatten_background (numpy+PIL,
    # co san trong exe). Do that 2026-11-22 trang en "scan_xau": ban
    # OpenCV remove_shadow cu sai 6/420 ky tu, flatten_background 0/420;
    # ban exe lai khong kem OpenCV nen truoc day buoc nay KHONG chay.
    img = flatten_background(img)
    report["steps"].append("Khu nen o / vet o / bong")
    gray_flat = to_grayscale(img)
    gray = to_grayscale(img)
    if s.get("ocr_denoise", True):
        # Chu CJK / Thai / Arabic / Indic co net rat manh, de vo:
        # MedianFilter 3x3 an mat ~1/3 ky tu tieng Trung (do that:
        # 66/72 ky tu dung -> 40/72). Chi khu nhieu voi chu Latin.
        script = s.get("ocr_script", "latin")
        if script in ("cjk", "thai", "arabic", "indic"):
            report["steps"].append("Bo qua khu nhieu (giu net chu CJK)")
        else:
            gray = denoise(gray)
            report["steps"].append("Khu nhieu hat")
    gray = enhance_contrast(gray)
    report["steps"].append("Tang tuong phan + lam net chu")
    binary, thr = otsu_threshold(gray)
    report["threshold"] = thr
    report["steps"].append(f"Nhi phan hoa Otsu (nguong {thr})")
    if return_gray:
        return binary, report, gray_flat
    return binary, report


def osd_rotation(img, tesseract_cmd=None):
    """Dung OSD cua Tesseract de biet trang bi xoay 90/180/270 do.
    Tra ve goc OSD bao (0, 90, 180, 270) - de sua trang thi xoay
    NGUOC LAI: img.rotate(-goc). Chi tin khi do tin cay dinh huong
    >= 5: trang sach that cho 9-11; trang it chu / chu nho OSD doan
    mo (0.2-0.8) va thuong bao sai (da do that)."""
    try:
        import pytesseract

        from .ocr_engine import tess_osd  # D12: an toan voi duong dan co dau

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        osd = tess_osd(img)
        rot, conf = 0, 0.0
        for line in osd.splitlines():
            if "Rotate:" in line:
                rot = int(line.split(":")[1].strip())
            elif "Orientation confidence:" in line:
                conf = float(line.split(":", 1)[1].strip())
        if conf < 5.0:
            return 0
        return rot
    except Exception:
        pass
    return 0


def deskew_for_lens(img, settings=None, page=None):
    """1.6.9.0 (5): chinh thang trang/anh nghieng TRUOC khi gui Lens.

    Chi xoay khi goc chac chan (core1690_b.detect_skew); khong chac
    thi tra nguyen anh goc. Tra (anh, bao_cao{goc, applied, summary_vi})
    de log/giao dien bao dung goc + trang. Khung Lens doc tren anh da
    thang anh xa ve goc bang core1690_b.map_bbox(..., back=True)."""
    from . import core1690_b

    return core1690_b.deskew_for_lens(img, settings=settings, page=page)
