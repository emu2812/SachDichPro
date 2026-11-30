"""Bo do OCR "giong trang scan that" cho 6 thu tieng (en/vi/fr/zh/ja/ko).

Muc dich: do THAT do chinh xac OCR cua app (qua ocr_page(), dung pipeline
nguoi dung chay) tren trang sach y khoa nhieu doan, co chu o co sach
that (11pt tai 300/200 dpi), roi lam xuong cap giong scan: nghieng,
mo, nhieu, giay o/xam, vet o loang, chu nhat, nen JPEG. Seed co dinh ->
chay lai ra dung so.

Moi ca ghi: CER, so ky tu sai / tong, so loi KHONG bi to vang (loi nguy
hiem: nguoi doc khong duoc bao), engine da dung, thoi gian, va NGUYEN
VAN chu may doc ra (JSONL) de ai cung kiem lai duoc.

Gioi han (ghi ro, khong giau):
  - Trang la trang VE tu font + lam xuong cap mo phong, KHONG phai trang
    scan giay that (khong co cong vien sach, bong gay, chu xuyen trang,
    moc in khong deu that). Ket qua tren scan that co the kem hon.
  - 1 font cho moi he chu (Noto Serif CJK / Liberation Serif), 1 cot,
    khong bang/cong thuc/hinh.

Chay:
  python scripts/ocr_benchmark.py --tesseract /usr/bin/tesseract \
      --out bench.jsonl [--langs en,vi,fr,zh,ja,ko] [--conds clean,scan,...]
      [--dpis 300,200] [--configs ...]
"""

import argparse
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

TEXTS = {
    "en": [
        "Heart failure is a common clinical syndrome that affects more than 64 million "
        "people worldwide. Its main symptoms are breathlessness, fatigue and ankle "
        "swelling. Diagnosis combines the history, physical examination, "
        "electrocardiogram and echocardiography with measurement of plasma BNP.",
        "In heart failure with reduced ejection fraction, an angiotensin-converting "
        "enzyme inhibitor is recommended. For example, enalapril is started at 2.5 mg "
        "twice daily and titrated up to 10 mg twice daily. The beta-blocker metoprolol "
        "succinate can be started at 12.5 mg once daily.",
        "Adults with community-acquired pneumonia and no comorbidities may receive oral "
        "amoxicillin 500 mg three times daily for 5 to 7 days. Temperature, blood count, "
        "liver and kidney function should be monitored; if symptoms do not improve "
        "within 72 hours, the patient must be reassessed.",
        "The usual blood pressure target is below 130/80 mmHg; in older patients a "
        "target below 140/90 mmHg may be accepted.",
    ],
    "vi": [
        "Suy tim là một hội chứng lâm sàng thường gặp, ảnh hưởng đến hơn 64 triệu người "
        "trên thế giới. Triệu chứng chính gồm khó thở, mệt mỏi và phù chân. Chẩn đoán "
        "dựa trên bệnh sử, khám lâm sàng, điện tâm đồ và siêu âm tim, kết hợp định "
        "lượng BNP huyết tương.",
        "Với suy tim phân suất tống máu giảm, khuyến cáo dùng thuốc ức chế men chuyển. "
        "Ví dụ, enalapril khởi đầu 2,5 mg mỗi lần, ngày hai lần, tăng dần đến 10 mg mỗi "
        "lần. Thuốc chẹn beta metoprolol succinat có thể bắt đầu từ 12,5 mg mỗi ngày.",
        "Người lớn viêm phổi mắc phải cộng đồng, không có bệnh nền, có thể uống "
        "amoxicillin 500 mg mỗi lần, ngày ba lần, trong 5 đến 7 ngày. Cần theo dõi nhiệt "
        "độ, công thức máu, chức năng gan và thận; nếu sau 72 giờ không cải thiện phải "
        "đánh giá lại người bệnh.",
        "Mục tiêu huyết áp thường là dưới 130/80 mmHg; ở người cao tuổi có thể chấp nhận "
        "dưới 140/90 mmHg.",
    ],
    "fr": [
        "L'insuffisance cardiaque est un syndrome clinique fréquent qui touche plus de "
        "64 millions de personnes dans le monde. Ses principaux symptômes sont la "
        "dyspnée, la fatigue et les œdèmes des membres inférieurs. Le diagnostic associe "
        "l'anamnèse, l'examen clinique, l'électrocardiogramme et l'échocardiographie au "
        "dosage du BNP plasmatique.",
        "En cas de fraction d'éjection réduite, un inhibiteur de l'enzyme de conversion "
        "est recommandé. Par exemple, l'énalapril est débuté à 2,5 mg deux fois par jour "
        "puis augmenté jusqu'à 10 mg deux fois par jour. Le métoprolol succinate peut "
        "être débuté à 12,5 mg par jour.",
        "L'adulte atteint de pneumonie communautaire sans comorbidité peut recevoir de "
        "l'amoxicilline orale à 500 mg trois fois par jour pendant 5 à 7 jours. On "
        "surveille la température, la numération sanguine et les fonctions hépatique et "
        "rénale ; sans amélioration en 72 heures, le patient doit être réévalué.",
        "L'objectif tensionnel habituel est inférieur à 130/80 mmHg ; chez le sujet âgé, "
        "un objectif inférieur à 140/90 mmHg peut être accepté.",
    ],
    "zh": [
        "心力衰竭是一种常见的临床综合征，全球患者超过六千四百万人。其主要症状包括呼吸困难、"
        "乏力和下肢水肿。诊断时应结合病史、体格检查、心电图以及超声心动图，并测定血浆B型"
        "利钠肽（BNP）水平。",
        "对于射血分数降低的心力衰竭，推荐使用血管紧张素转换酶抑制剂，例如依那普利，起始剂量"
        "为每次2.5毫克，每日两次，逐渐加量至每次10毫克。β受体阻滞剂如美托洛尔缓释片可从"
        "每日12.5毫克开始。",
        "社区获得性肺炎的成人患者，若无基础疾病，可口服阿莫西林，每次500毫克，每日三次，"
        "疗程五至七天。用药期间应监测体温、血常规和肝肾功能；若72小时内症状无改善，须重新"
        "评估病情。",
        "高血压患者的血压控制目标一般为低于130/80毫米汞柱，老年患者可适当放宽至140/90毫米汞柱。",
    ],
    "ja": [
        "心不全は一般的な臨床症候群であり、世界で六千四百万人以上の患者がいる。主な症状は"
        "呼吸困難、倦怠感および下肢の浮腫である。診断には病歴、身体診察、心電図、心エコー"
        "検査に加え、血漿BNP値の測定が必要である。",
        "駆出率の低下した心不全には、アンジオテンシン変換酵素阻害薬の使用が推奨される。"
        "例えばエナラプリルは1回2.5mgを1日2回から開始し、1回10mgまで漸増する。β遮断薬の"
        "メトプロロールは1日12.5mgから開始できる。",
        "基礎疾患のない成人の市中肺炎では、アモキシシリン1回500mgを1日3回、5〜7日間経口"
        "投与する。投与中は体温、血算、肝機能および腎機能を確認し、72時間以内に改善がなけ"
        "れば再評価を行う。",
        "高血圧患者の降圧目標は通常130/80mmHg未満であり、高齢者では140/90mmHg未満とする"
        "こともある。",
    ],
    "ko": [
        "심부전은 흔한 임상 증후군으로 전 세계 환자 수가 6400만 명을 넘는다. 주요 증상은 "
        "호흡곤란, 피로 및 하지 부종이다. 진단에는 병력, 신체 검사, 심전도, 심장 초음파와 "
        "함께 혈장 BNP 수치 측정이 필요하다.",
        "박출률이 감소한 심부전에는 안지오텐신 전환효소 억제제의 사용이 권장된다. 예를 들어 "
        "에날라프릴은 1회 2.5mg을 하루 2회로 시작하여 1회 10mg까지 증량한다. 베타차단제인 "
        "메토프롤롤은 하루 12.5mg부터 시작할 수 있다.",
        "기저 질환이 없는 성인의 지역사회획득 폐렴에서는 아목시실린 1회 500mg을 하루 3회, "
        "5~7일간 경구 투여한다. 투여 중에는 체온, 혈액 검사, 간 기능 및 신장 기능을 "
        "확인하고, 72시간 이내에 호전이 없으면 재평가한다.",
        "고혈압 환자의 목표 혈압은 일반적으로 130/80mmHg 미만이며, 고령자는 140/90mmHg "
        "미만으로 할 수 있다.",
    ],
}
APP_CODE = {"en": "en", "vi": "vi", "fr": "fr", "zh": "zh-CN", "ja": "ja", "ko": "ko"}
CJK = ("zh", "ja", "ko")
NOTO = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"
FONTS = {
    "en": ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", 0),
    "vi": ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", 0),
    "fr": ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", 0),
    "zh": (NOTO, 2),
    "ja": (NOTO, 0),
    "ko": (NOTO, 1),
}
# wintest (fix45): doi font bang bien moi truong de do tren Windows that, vd
# SACHDICH_BENCH_FONTS="en=C:\\Windows\\Fonts\\times.ttf;zh=C:\\Windows\\Fonts\\msyh.ttc#0"
for _item in filter(None, os.environ.get("SACHDICH_BENCH_FONTS", "").split(";")):
    _lang, _, _spec = _item.partition("=")
    _path, _, _idx = _spec.partition("#")
    FONTS[_lang.strip()] = (_path.strip(), int(_idx or 0))
# Dieu kien xuong cap (moi tham so co dinh; goc nghieng lay tu seed).
CONDS = {
    "clean": {},
    "scan": {"paper": True, "skew": 1.5, "blur": 0.7, "noise": 6, "jpeg": 70},
    "stain": {"paper": True, "stain": 5, "skew": 1.5, "blur": 0.7, "noise": 6, "jpeg": 65},
    "blur_heavy": {"paper": True, "skew": 1.5, "blur": 1.8, "noise": 6, "jpeg": 70},
    "faint": {"paper": True, "ink": 150, "skew": 1.5, "blur": 0.7, "noise": 6, "jpeg": 70},
}
NO_START = set(
    "。、，．,.！？!?」』）)〕】〉》：；:;…ー・々ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ%"
)


def _wrap(draw, font, text, max_w, by_char):
    lines, cur = [], ""
    if by_char:
        for ch in text:
            if cur and draw.textlength(cur + ch, font=font) > max_w and ch not in NO_START:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
    else:
        for w in text.split(" "):
            t = f"{cur} {w}" if cur else w
            if cur and draw.textlength(t, font=font) > max_w:
                lines.append(cur)
                cur = w
            else:
                cur = t
    if cur:
        lines.append(cur)
    return lines


def render_book_page(lang, dpi, pt=11.0):
    """Trang A4, le 1 inch, chu `pt` diem tai `dpi`, gian dong 1.35."""
    from PIL import Image, ImageDraw, ImageFont

    w, h = int(8.27 * dpi), int(11.69 * dpi)
    px = max(8, round(pt / 72.0 * dpi))
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    fp, idx = FONTS[lang]
    font = ImageFont.truetype(fp, px, index=idx)
    margin = dpi
    y = int(margin * 1.2)
    step = int(px * 1.35)
    for para in TEXTS[lang]:
        for line in _wrap(d, font, para, w - 2 * margin, lang in ("zh", "ja")):
            d.text((margin, y), line, font=font, fill=0)
            y += step
        y += int(step * 0.6)
    return img


def degrade(img, cond, seed):
    """Lam xuong cap anh xam `img` theo dieu kien `cond` (seed co dinh)."""
    import numpy as np
    from PIL import Image, ImageFilter

    p = CONDS[cond]
    rng = np.random.default_rng(seed)
    a = np.asarray(img, dtype=np.float32) / 255.0  # 1 = giay, 0 = muc
    if "ink" in p:
        ink = p["ink"] / 255.0
        a = ink + (1.0 - ink) * a
    rgb = np.stack([a, a, a], axis=-1)
    if p.get("paper"):
        tint = np.array([240, 233, 216], dtype=np.float32) / 255.0
        rgb = rgb * tint
        # Giay khong deu: do sang thay doi cham theo vung.
        hh, ww = a.shape
        yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
        fx, fy, ph = rng.uniform(0.5, 1.5), rng.uniform(0.5, 1.5), rng.uniform(0, 6.28)
        shade = 1.0 - 0.06 * (0.5 + 0.5 * np.sin(xx / ww * 3.14 * fx + yy / hh * 3.14 * fy + ph))
        rgb = rgb * shade[..., None]
    if p.get("stain"):
        hh, ww = a.shape
        yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
        brown = np.array([0.72, 0.55, 0.30], dtype=np.float32)
        for _ in range(int(p["stain"])):
            cx, cy = rng.uniform(0, ww), rng.uniform(0, hh)
            rx, ry = rng.uniform(0.05, 0.18) * ww, rng.uniform(0.04, 0.14) * hh
            alpha = rng.uniform(0.35, 0.6)
            m = np.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))
            m = (alpha * m)[..., None]
            rgb = rgb * (1 - m) + rgb * brown * m
    out = Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")
    if p.get("skew"):
        ang = float(rng.uniform(-p["skew"], p["skew"]))
        bg = tuple(int(v) for v in np.asarray(out)[5, 5])
        out = out.rotate(ang, resample=Image.BICUBIC, expand=False, fillcolor=bg)
    else:
        ang = 0.0
    if p.get("blur"):
        out = out.filter(ImageFilter.GaussianBlur(p["blur"]))
    if p.get("noise"):
        arr = np.asarray(out, dtype=np.float32)
        arr = arr + rng.normal(0, p["noise"], arr.shape)
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if p.get("jpeg"):
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=int(p["jpeg"]))
        buf.seek(0)
        out = Image.open(buf).convert("RGB")
    return out, ang


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(lang, ref, res, min_conf):
    """(so_ky_tu_sai, tong, loi_khong_to_vang). CJK so sau khi bo khoang
    trang; Latin so sau khi gom khoang trang ve 1 dau cach."""
    from scripts.ci_ocr_check import silent_errors_cjk

    if lang in CJK:
        r, g = "".join(ref.split()), "".join(res["text"].split())
    else:
        r, g = " ".join(ref.split()), " ".join(res["text"].split())
    errs = _lev(r, g)
    # Loi im lang: so tung ky tu (bo khoang trang) voi co to vang cua tu
    # chua ky tu do - dung chung cho 6 thu tieng.
    silent = silent_errors_cjk(ref, res, min_conf)
    return errs, len(r), silent


CONFIGS = {
    # Latin
    "tess_fast": {"engine": "tesseract", "best": False},
    "tess_fast+best": {"engine": "tesseract", "best": True},
    # CJK
    "cjk_tesseract": {"engine": "tesseract", "best": False},
    "cjk_rapidocr": {"engine": "rapidocr", "best": False},
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tesseract", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--langs", default="en,vi,fr,zh,ja,ko")
    ap.add_argument("--conds", default=",".join(CONDS))
    ap.add_argument("--dpis", default="300,200")
    ap.add_argument("--configs", default="")
    ap.add_argument("--best-dir", default=os.environ.get("SACHDICH_TESSDATA_BEST", ""))
    ap.add_argument("--save-images", default="")
    a = ap.parse_args(argv)

    from app import config
    from app.ocr_engine import ocr_page

    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    done.add((r["lang"], r["cond"], r["dpi"], r["config"]))
                except Exception:  # noqa: BLE001
                    pass
    langs = [x for x in a.langs.split(",") if x]
    for lang in langs:
        cfgs = (
            [c for c in a.configs.split(",") if c]
            if a.configs
            else (
                ["cjk_tesseract", "cjk_rapidocr"]
                if lang in CJK
                else ["tess_fast", "tess_fast+best"]
            )
        )
        ref = "\n".join(TEXTS[lang])
        for dpi in [int(x) for x in a.dpis.split(",") if x]:
            base = render_book_page(lang, dpi)
            for cond in [c for c in a.conds.split(",") if c]:
                seed = (
                    20261122
                    + dpi * 10
                    + sorted(CONDS).index(cond) * 1000
                    + sorted(TEXTS).index(lang)
                )
                img, ang = degrade(base, cond, seed)
                if a.save_images:
                    os.makedirs(a.save_images, exist_ok=True)
                    img.save(os.path.join(a.save_images, f"{lang}_{cond}_{dpi}.jpg"), quality=90)
                for cfg in cfgs:
                    if (lang, cond, dpi, cfg) in done:
                        continue
                    c = CONFIGS[cfg]
                    if c["best"] and a.best_dir:
                        os.environ["SACHDICH_TESSDATA_BEST"] = a.best_dir
                    else:
                        os.environ.pop("SACHDICH_TESSDATA_BEST", None)
                    opts = dict(config.DEFAULT_SETTINGS)
                    opts["ocr_engine"] = c["engine"]
                    min_conf = float(opts.get("ocr_min_conf", 60))
                    t0 = time.time()
                    try:
                        res = ocr_page(img, APP_CODE[lang], opts, a.tesseract)
                        err = None
                    except Exception as e:  # noqa: BLE001
                        res = {"text": "", "blocks": [], "engine": None, "warnings": []}
                        err = f"{type(e).__name__}: {e}"
                    dt = time.time() - t0
                    errs, total, silent = score(lang, ref, res, min_conf)
                    rec = {
                        "lang": lang,
                        "cond": cond,
                        "dpi": dpi,
                        "config": cfg,
                        "seed": seed,
                        "skew_deg": round(ang, 3),
                        "engine": res.get("engine"),
                        "cer": errs / max(1, total),
                        "char_errors": errs,
                        "chars": total,
                        "silent_errors": len(silent),
                        "silent_detail": silent[:20],
                        "flagged_words": len(res.get("low_conf_words") or []),
                        "avg_conf": res.get("avg_conf"),
                        "seconds": round(dt, 1),
                        "error": err,
                        "warnings": res.get("warnings"),
                        "text": res.get("text"),
                    }
                    with open(a.out, "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    print(
                        f"{lang} {cond:10} {dpi} {cfg:15} CER {rec['cer'] * 100:6.2f}% "
                        f"({errs}/{total}) silent {len(silent)} flagged {rec['flagged_words']} "
                        f"{dt:.0f}s {res.get('engine')}" + (f" ERR {err}" if err else ""),
                        flush=True,
                    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
