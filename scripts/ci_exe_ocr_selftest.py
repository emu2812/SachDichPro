"""CI: kiem tra OCR trong ban DONG GOI (exe dong lanh) cho TUNG ngon ngu.

Ve 1 trang mau (scripts/ci_ocr_check.SAMPLES) bang font cua may, chay
`<exe> --ocr-selftest <anh> <lang> <json>` roi doi chieu:
  - exe thoat 0 va doc ra chu (khong rong), khong co "error";
  - engine dung la engine BAT BUOC: zh/ja/ko = rapidocr (khong lang le roi
    ve Tesseract khi thieu mo hinh trong goi), en/vi/fr = tesseract;
  - ky tu doc ra khop ban goc (NFKC, bo khoang trang) - sai ky tu nao thi
    in ra; mac dinh --max-cer 0.0.
In ten ho font that (getname) de log CI xac nhan dung font / dung chi so TTC.

Chay:
  python scripts/ci_exe_ocr_selftest.py --exe dist/SachDichPro/SachDichPro.exe \
      --case "zh=C:/Windows/Fonts/msyh.ttc#0" --case "en=C:/Windows/Fonts/arial.ttf"
Exit 0 = moi case dat; 1 = co case khong dat; 2 = sai doi so.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

REQUIRED_ENGINE = {
    "zh": "rapidocr",
    "ja": "rapidocr",
    "ko": "rapidocr",
    "en": "tesseract",
    "vi": "tesseract",
    "fr": "tesseract",
}
APP_LANG = {"zh": "zh-CN", "ja": "ja", "ko": "ko", "en": "en", "vi": "vi", "fr": "fr"}


def _norm(s):
    return "".join(unicodedata.normalize("NFKC", s or "").split())


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def parse_case(spec):
    """'zh=duong_dan[#chi_so]' -> (lang, path, index)."""
    if "=" not in spec:
        raise ValueError(f"case sai dang (can lang=font): {spec}")
    lang, rest = spec.split("=", 1)
    lang = lang.strip()
    if lang not in REQUIRED_ENGINE:
        raise ValueError(f"ngon ngu khong ho tro: {lang}")
    idx = 0
    if "#" in rest:
        rest, i = rest.rsplit("#", 1)
        idx = int(i)
    return lang, rest, idx


def run_case(exe, lang, font, idx, max_cer, workdir, timeout=600):
    from ci_ocr_check import SAMPLES, render_page
    from PIL import ImageFont

    fam = " ".join(ImageFont.truetype(font, 20, index=idx).getname())
    print(f"--- {lang}: font {font}#{idx} = '{fam}'", flush=True)
    img = os.path.join(workdir, f"selftest_{lang}.png")
    out = os.path.join(workdir, f"selftest_{lang}.json")
    render_page(SAMPLES[lang], font, lang=lang, font_index=idx).save(img)
    try:
        p = subprocess.run(
            [exe, "--ocr-selftest", img, APP_LANG[lang], out],
            timeout=timeout,
            capture_output=True,
        )
        rc = p.returncode
    except subprocess.TimeoutExpired:
        print(f"[FAIL] {lang}: exe qua {timeout}s khong xong")
        return False
    if not os.path.isfile(out):
        print(f"[FAIL] {lang}: exe thoat {rc} va khong ghi {out}")
        return False
    with open(out, encoding="utf-8") as f:
        rep = json.load(f)
    want = REQUIRED_ENGINE[lang]
    ref, got = _norm(SAMPLES[lang]), _norm(rep.get("text"))
    err = _lev(ref, got)
    cer = err / max(1, len(ref))
    print(
        f"    exit={rc} engine={rep.get('engine')} (bat buoc {want}) "
        f"engines_available={rep.get('engines_available')} "
        f"sai {err}/{len(ref)} ky tu (CER {100 * cer:.2f}%)"
    )
    ok = True
    if rc != 0 or rep.get("error"):
        print(f"[FAIL] {lang}: exit {rc}, error={rep.get('error')}")
        ok = False
    if rep.get("engine") != want:
        print(f"[FAIL] {lang}: exe dung engine {rep.get('engine')!r}, bat buoc {want!r}")
        ok = False
    if cer > max_cer:
        print(f"[FAIL] {lang}: CER {100 * cer:.2f}% > {100 * max_cer:.2f}%")
        print(f"    doc ra: {rep.get('text', '')[:300]!r}")
        ok = False
    if ok:
        print(f"[OK] {lang}")
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--case", action="append", default=[], help="lang=font[#ttc_index]")
    ap.add_argument("--max-cer", type=float, default=0.0)
    ap.add_argument("--workdir", default="")
    a = ap.parse_args(argv)
    if not a.case or not os.path.isfile(a.exe):
        print("FAIL: thieu --case hoac khong co exe")
        return 2
    try:
        cases = [parse_case(c) for c in a.case]
    except ValueError as e:
        print(f"FAIL: {e}")
        return 2
    wd = a.workdir or tempfile.mkdtemp(prefix="sachdich_selftest_")
    os.makedirs(wd, exist_ok=True)
    bad = []
    for lang, font, idx in cases:
        if not os.path.isfile(font):
            print(f"[FAIL] {lang}: khong co font {font}")
            bad.append(lang)
            continue
        if not run_case(a.exe, lang, font, idx, a.max_cer, wd):
            bad.append(lang)
    if bad:
        print("KHONG DAT: " + ", ".join(bad))
        return 1
    print(f"DAT: {len(cases)} ngon ngu, exe dung dung engine + 0 ky tu sai")
    return 0


if __name__ == "__main__":
    sys.exit(main())
