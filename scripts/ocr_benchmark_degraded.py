"""Do OCR THAT tren trang sach "xau": o, mo, chu nhat, nghieng, nhieu, JPEG.

Moi ca: ve 3 doan van y khoa (co so, don vi, ten thuoc) o co chu sach
that (11pt @ 300 dpi ~ 46 px), lam xau theo kieu scan that voi seed co
dinh (chay lai ra dung so), roi chay CHINH pipeline ocr_page() cua app.
In ra CER, so ky tu sai / tong, so tu sai KHONG bi to vang, va (voi -v)
chu may doc ra that de doi chieu.

Chay:
  python scripts/ocr_benchmark_degraded.py --tesseract <tesseract> \\
      --font <ttf> [--langs en,vi,fr] [--cases all] [-v]
"""

import argparse
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

TEXTS = {
    "en": [
        "Heart failure affects more than 64 million people worldwide and remains "
        "a leading cause of hospital admission in adults over 65 years of age.",
        "The usual starting dose of amoxicillin is 500 mg three times daily for "
        "seven days; in severe infection the dose may be increased to 1 g.",
        "Patients with a creatinine clearance below 30 mL/min should receive "
        "250 mg every 12 hours, and potassium should be kept at 4.0 to 5.0 mmol/L.",
    ],
    "vi": [
        "Suy tim ảnh hưởng đến hơn 64 triệu người trên thế giới và vẫn là nguyên "
        "nhân hàng đầu khiến người trên 65 tuổi phải nhập viện.",
        "Liều khởi đầu thường dùng của amoxicillin là 500 mg, ngày uống ba lần "
        "trong bảy ngày; khi nhiễm khuẩn nặng có thể tăng lên 1 g.",
        "Bệnh nhân có độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi "
        "12 giờ, và giữ kali máu ở mức 4,0 đến 5,0 mmol/L.",
    ],
    "fr": [
        "L'insuffisance cardiaque touche plus de 64 millions de personnes dans le "
        "monde et reste une cause majeure d'hospitalisation après 65 ans.",
        "La dose initiale habituelle d'amoxicilline est de 500 mg trois fois par "
        "jour pendant sept jours ; en cas d'infection sévère, elle peut atteindre 1 g.",
        "Les patients dont la clairance de la créatinine est inférieure à 30 mL/min "
        "reçoivent 250 mg toutes les 12 heures, avec une kaliémie de 4,0 à 5,0 mmol/L.",
    ],
}

CASES = [
    "sach",  # trang sach sach (doi chung)
    "giay_o_vang",  # giay ngả vàng + toi dan ve mot goc
    "vet_o",  # vet o nau loang lo de len chu
    "mo_nhe",  # mo 1.0 px
    "mo_nang",  # mo 1.8 px
    "chu_nhat",  # muc nhat: chu xam 130 tren nen 215
    "scan_xau",  # tat ca: o vang + vet o + mo 1.2 + nghieng 1.5 do + nhieu + JPEG 60
]


def render(paras, font_path, size=46, width=2480):
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(font_path, size)
    probe = ImageDraw.Draw(Image.new("L", (10, 10)))
    max_w = width - 2 * 230
    lines = []
    for p in paras:
        cur = ""
        for w in p.split(" "):
            t = f"{cur} {w}".strip()
            if probe.textlength(t, font=font) <= max_w:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        lines.append("")
    height = 300 + int(size * 1.55) * len(lines) + 300
    img = Image.new("L", (width, height), 255)
    d = ImageDraw.Draw(img)
    y = 300
    for ln in lines:
        if ln:
            d.text((230, y), ln, font=font, fill=0)
        y += int(size * 1.55)
    return img


def _paper(img, rng, yellow=True, gradient=True):
    import numpy as np
    from PIL import Image

    a = np.asarray(img, dtype=np.float32) / 255.0  # 1 = giay, 0 = muc
    h, w = a.shape
    bg = np.ones((h, w), np.float32)
    if gradient:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        bg *= 1.0 - 0.28 * ((xx / w) * 0.6 + (yy / h) * 0.4)
    rgb = np.empty((h, w, 3), np.float32)
    tint = (0.96, 0.90, 0.72) if yellow else (1, 1, 1)
    for c in range(3):
        paper = bg * tint[c]
        rgb[..., c] = paper * a + 0.08 * (1 - a)
    return Image.fromarray(np.clip(rgb * 255, 0, 255).astype("uint8"), "RGB")


def _stains(img, rng, n=6):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    for _ in range(n):
        cx, cy = rng.randint(0, w), rng.randint(0, h)
        rx, ry = rng.randint(150, 520), rng.randint(110, 400)
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=rng.randint(90, 170))
        # vien vet o dam hon (giong vet nuoc kho that)
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=210, width=rng.randint(6, 18))
    mask = mask.filter(ImageFilter.GaussianBlur(25))
    a = np.asarray(img.convert("RGB"), np.float32)
    m = np.asarray(mask, np.float32)[..., None] / 255.0
    stain = np.array([150, 105, 55], np.float32)
    out = a * (1 - 0.62 * m) + stain * 0.62 * m * (a / 255.0)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB")


def degrade(img, case, seed=7):
    import io

    import numpy as np
    from PIL import Image, ImageFilter

    rng = random.Random(f"{seed}-{case}")
    if case == "sach":
        return img.convert("RGB")
    if case == "giay_o_vang":
        return _paper(img, rng)
    if case == "vet_o":
        return _stains(_paper(img, rng, gradient=False), rng)
    if case == "mo_nhe":
        return img.filter(ImageFilter.GaussianBlur(1.0)).convert("RGB")
    if case == "mo_nang":
        return img.filter(ImageFilter.GaussianBlur(1.8)).convert("RGB")
    if case == "chu_nhat":
        a = np.asarray(img, np.float32) / 255.0
        out = 215 * a + 130 * (1 - a)
        return Image.fromarray(out.astype("uint8")).convert("RGB")
    if case == "scan_xau":
        out = _stains(_paper(img, rng), rng, n=4)
        out = out.filter(ImageFilter.GaussianBlur(1.2))
        out = out.rotate(1.5, resample=Image.BICUBIC, expand=False, fillcolor=(235, 225, 190))
        a = np.asarray(out, np.float32)
        nrng = np.random.default_rng(seed)
        a = a + nrng.normal(0, 9, a.shape)
        out = Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGB")
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=60)
        return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    raise ValueError(case)


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(ref, res):
    """(so ky tu sai, tong ky tu, so tu sai khong bi to vang, danh sach)."""
    import difflib

    r = " ".join(ref.split())
    g = " ".join((res.get("text") or "").split())
    errs = _lev(r, g)
    flagged = list(res.get("low_conf_words") or [])
    rw, gw = r.split(), g.split()
    silent = []
    sm = difflib.SequenceMatcher(a=rw, b=gw, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        got = gw[j1:j2]
        if not got:  # tu bi mat han - khong co gi de to vang
            silent += [f"{w!r}->(mat)" for w in rw[i1:i2]]
            continue
        for k, g1 in enumerate(got):
            want = rw[i1 + k] if i1 + k < i2 else "(thua)"
            if g1 in flagged:
                flagged.remove(g1)
            else:
                silent.append(f"{want!r}->{g1!r}")
    return errs, len(r), silent


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tesseract", required=True)
    ap.add_argument("--font", required=True)
    ap.add_argument("--langs", default="en,vi,fr")
    ap.add_argument("--cases", default="all")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--save-dir", default="")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args(argv)

    from app import config
    from app.ocr_engine import ocr_page

    opts = dict(config.DEFAULT_SETTINGS)
    opts["ocr_engine"] = "tesseract"
    cases = CASES if a.cases == "all" else a.cases.split(",")
    tot_e = tot_n = tot_s = 0
    for lang in a.langs.split(","):
        ref = " ".join(TEXTS[lang])
        base = render(TEXTS[lang], a.font)
        for case in cases:
            img = degrade(base, case, a.seed)
            if a.save_dir:
                os.makedirs(a.save_dir, exist_ok=True)
                img.save(os.path.join(a.save_dir, f"{lang}_{case}.jpg"), quality=85)
            res = ocr_page(img, lang, opts, a.tesseract)
            e, n, silent = score(ref, res)
            tot_e += e
            tot_n += n
            tot_s += len(silent)
            print(
                f"{lang:2} {case:12} CER {100 * e / n:6.2f}%  sai {e:3}/{n} ky tu  "
                f"to vang {len(res.get('low_conf_words') or []):2}  sai im lang {len(silent)}"
            )
            if silent and a.v:
                print("     sai im lang: " + ", ".join(silent[:12]))
            if a.v and e:
                print("     doc ra: " + " ".join((res.get("text") or "").split())[:400])
    print(
        f"TONG: sai {tot_e}/{tot_n} ky tu (CER {100 * tot_e / max(tot_n, 1):.2f}%), sai im lang {tot_s}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
