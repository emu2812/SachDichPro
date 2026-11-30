"""Tai 2 goi Argos Translate en<->vi 1.9 (OPUS-MT, CC-BY 4.0), kiem SHA-256 ghim,
giai nen CHI file ctranslate2 + sentencepiece can (khong stanza/*.pt = pickle)
-> <dest>/en_vi, <dest>/vi_en (cung bo cuc app SachDich Pro dung).

    python scripts/fetch_argos.py --dest models

Sai SHA-256 / kich thuoc / cap ngon ngu -> exit 1 (khong phat hanh).
Chi dung requests (argos-net.com sau Cloudflare tra 403 cho urllib mac dinh).
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile

PACKAGES = {
    "en_vi": ("https://argos-net.com/v1/translate-en_vi-1_9.argosmodel", 67770159,
              "86957101aa4099aa9a1a7492e41987d938d3cf0fdaf4fb684c0797a9d567dd16"),
    "vi_en": ("https://argos-net.com/v1/translate-vi_en-1_9.argosmodel", 65895840,
              "ebd51b7189b13eccb9238a5777de1d343008c4c05284a8b89610242364433953"),
}
KEEP = (
    "metadata.json", "README.md", "sentencepiece.model", "model/model.bin", "model/config.json",
    "model/shared_vocabulary.json", "model/shared_vocabulary.txt", "model/source_vocabulary.json",
    "model/target_vocabulary.json", "model/source_vocabulary.txt", "model/target_vocabulary.txt",
)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SachDichPro-models/1"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, dest, tries=3):
    import requests

    last = None
    for i in range(tries):
        try:
            tmp = dest + ".part"
            with requests.get(url, stream=True, timeout=120, headers={"User-Agent": UA}) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for b in r.iter_content(1 << 20):
                        if b:
                            f.write(b)
            os.replace(tmp, dest)
            return
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  lan {i + 1} loi: {e}", flush=True)
    raise SystemExit(f"tai that bai: {url}: {last}")


def extract(archive, dest_root, pair):
    with zipfile.ZipFile(archive) as z:
        if z.testzip():
            raise SystemExit(f"{pair}: ZIP hong")
        names = z.namelist()
        meta = next(n for n in names if n.count("/") == 1 and n.endswith("/metadata.json"))
        root = meta.split("/")[0] + "/"
        m = json.loads(z.read(meta).decode("utf-8"))
        if f"{m.get('from_code')}_{m.get('to_code')}" != pair:
            raise SystemExit(f"{pair}: metadata sai cap {m.get('from_code')}->{m.get('to_code')}")
        out_dir = os.path.join(dest_root, pair)
        tmp = out_dir + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        for n in names:
            rel = n[len(root):] if n.startswith(root) else None
            if rel not in KEEP:
                continue
            out = os.path.join(tmp, *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(n) as fi, open(out, "wb") as fo:
                shutil.copyfileobj(fi, fo)
    for need in ("model/model.bin", "sentencepiece.model", "README.md"):
        if not os.path.isfile(os.path.join(tmp, *need.split("/"))):
            raise SystemExit(f"{pair}: thieu {need}")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.replace(tmp, out_dir)
    return out_dir


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True)
    ap.add_argument("--cache", default="argos_cache")
    a = ap.parse_args(argv)
    os.makedirs(a.cache, exist_ok=True)
    for pair, (url, size, want) in PACKAGES.items():
        pkg = os.path.join(a.cache, url.rsplit("/", 1)[-1])
        if not (os.path.isfile(pkg) and os.path.getsize(pkg) == size and sha256(pkg) == want):
            print(f"Tai {url}", flush=True)
            fetch(url, pkg)
        got = sha256(pkg)
        if got != want or os.path.getsize(pkg) != size:
            raise SystemExit(f"SAI SHA-256/kich thuoc {pkg}: {got} ({os.path.getsize(pkg)} B), can {want} ({size} B)")
        path = extract(pkg, a.dest, pair)
        print(f"OK {pair}: goc sha256 {got} -> {path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
