"""Tai + kiem tra goi dich OFFLINE dong goi san (en->vi, vi->en) truoc khi build.

Nguon: chi muc goi Argos Translate chinh thuc (argospm-index) -> file
.argosmodel tren argos-net.com. Moi goi doi chieu SHA-256 da kiem chung
(app/offline_mt.KNOWN_SHA256): sai 1 byte -> exit 1, KHONG build ban thieu
mo hinh. Giai nen CHI cac file can cho ctranslate2 + sentencepiece (bo qua
thu muc stanza/*.pt - pickle cua torch, khong bao gio nap) vao
<repo>/offline_models/<from>_<to>/ (PyInstaller spec gom tu day).

Giay phep mo hinh: OPUS-MT (Jorg Tiedemann, Santhosh Thottingal - Dai hoc
Helsinki), CC-BY 4.0 (ghi trong README.md cua tung goi, duoc giu lai).

Chay:  python scripts/fetch_offline_models.py [--dest <thu_muc>] [--cache <thu_muc>]
"""

import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import offline_mt  # noqa: E402

PACKAGES = {
    # cap -> url (tu chi muc chinh thuc argospm-index, ban 1.9)
    "en_vi": "https://argos-net.com/v1/translate-en_vi-1_9.argosmodel",
    "vi_en": "https://argos-net.com/v1/translate-vi_en-1_9.argosmodel",
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, dest_file, tries=3):
    # Dung requests (cung thu vien app dung khi tai goi trong app).
    # Do that 2026-11-22: argos-net.com (Cloudflare) tra 403 cho
    # urllib mac dinh, con requests tai duoc goi en_vi binh thuong.
    import requests

    last = None
    for i in range(tries):
        try:
            tmp = dest_file + ".part"
            with requests.get(
                url, stream=True, timeout=120, headers={"User-Agent": offline_mt.user_agent()}
            ) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for b in r.iter_content(1 << 20):
                        if b:
                            f.write(b)
            os.replace(tmp, dest_file)
            return
        except Exception as e:  # mang chap chon -> thu lai
            last = e
            print(f"  lan {i + 1} loi: {e}")
    raise RuntimeError(f"tai that bai: {url}: {last}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "offline_models"))
    ap.add_argument("--cache", default=os.path.join(ROOT, "build", "argos_cache"))
    a = ap.parse_args(argv)
    os.makedirs(a.dest, exist_ok=True)
    os.makedirs(a.cache, exist_ok=True)
    bad = 0
    for pair, url in PACKAGES.items():
        fname = url.rsplit("/", 1)[-1]
        want = offline_mt.KNOWN_SHA256[fname]
        pkg = os.path.join(a.cache, fname)
        if not (os.path.isfile(pkg) and sha256(pkg) == want):
            print(f"Tai {url}")
            fetch(url, pkg)
        got = sha256(pkg)
        if got != want:
            print(f"SAI SHA-256 {fname}: {got} (can {want})")
            bad += 1
            continue
        src, dst = pair.split("_")
        path = offline_mt.extract_package(pkg, a.dest, src, dst)
        if not offline_mt._valid_model_dir(path):
            print(f"Giai nen {pair} khong hop le: {path}")
            bad += 1
            continue
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(path) for f in fs)
        print(f"OK {pair}: sha256 {got} -> {path} ({size:,} byte)")
    if bad:
        print(f"LOI: {bad} goi khong dat - KHONG build.")
        return 1
    print("Tat ca goi dich offline dat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
