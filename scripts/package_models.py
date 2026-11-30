"""Dong goi mo hinh dich offline thanh asset Release + models-manifest.json.

Dung trong workflow publish-models.yml (chay o kho chua mo hinh - kho chinh
SachDichPro hoac kho rieng SachDichPro-models, khong ghi cung ten kho).

Moi goi = 1 file ZIP (DEFLATE muc 6, thu tu file + thoi gian co dinh -> ZIP
tai lap duoc), thu muc goc trong ZIP = ten thu muc mo hinh app dung. ZIP lon
hon --part-limit (mac dinh 1.900.000.000 B) duoc CHIA thanh <asset>.part01..
(N6: kich thuoc khong bao gio chan chat luong). Moi file asset PHAI < 2e9 B
(gioi han GitHub) - vi pham -> exit 1.

Chay:  python scripts/package_models.py --models-dir <thu_muc> --out <thu_muc_asset> \
           [--tag models-v1] [--only vinai_en_vi,...]
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import zipfile

GITHUB_ASSET_LIMIT = 2_000_000_000
# id goi app (app/model_pins.py) -> (thu muc mo hinh, ten asset, cap, giay phep, nguon goc)
PACKAGES = {
    "vinai_en_vi": ("vinai_en_vi", "sdp-vinai_en_vi-ct2-int8.zip", "en_vi", "AGPL-3.0",
                    {"repo": "vinai/vinai-translate-en2vi-v2",
                     "commit": "82f8c91bd22e82085186b45a8a76373f5a79f667",
                     "conversion": "ctranslate2 transformers converter, quantization int8"}),
    "vinai_vi_en": ("vinai_vi_en", "sdp-vinai_vi_en-ct2-int8.zip", "vi_en", "AGPL-3.0",
                    {"repo": "vinai/vinai-translate-vi2en-v2",
                     "commit": "ae7baa85da07dbe8e23ac26a9f5ef560c17e2138",
                     "conversion": "ctranslate2 transformers converter, quantization int8"}),
    "argos_en_vi": ("en_vi", "sdp-argos_en_vi-1_9.zip", "en_vi", "CC-BY-4.0",
                    {"repo": "argosopentech/argospm-index translate-en_vi-1_9.argosmodel",
                     "sha256": "86957101aa4099aa9a1a7492e41987d938d3cf0fdaf4fb684c0797a9d567dd16"}),
    "argos_vi_en": ("vi_en", "sdp-argos_vi_en-1_9.zip", "vi_en", "CC-BY-4.0",
                    {"repo": "argosopentech/argospm-index translate-vi_en-1_9.argosmodel",
                     "sha256": "ebd51b7189b13eccb9238a5777de1d343008c4c05284a8b89610242364433953"}),
}
FIXED_TIME = (2026, 11, 24, 0, 0, 0)
SKIP = {"sdp-model.json"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def files_of(root):
    out = []
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for n in sorted(fns):
            if n in SKIP or n.startswith("."):
                continue
            fp = os.path.join(dp, n)
            out.append((os.path.relpath(fp, root).replace(os.sep, "/"), fp))
    return out


def make_zip(src_dir, dirname, dest):
    tmp = dest + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel, fp in files_of(src_dir):
            info = zipfile.ZipInfo(f"{dirname}/{rel}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(fp, "rb") as fi, z.open(info, "w", force_zip64=True) as fo:
                for chunk in iter(lambda: fi.read(1 << 20), b""):
                    fo.write(chunk)
    os.replace(tmp, dest)


def split(path, limit):
    size = os.path.getsize(path)
    if size <= limit:
        return []
    parts = []
    with open(path, "rb") as f:
        i = 1
        while True:
            name = f"{os.path.basename(path)}.part{i:02d}"
            pp = os.path.join(os.path.dirname(path), name)
            left = limit
            with open(pp, "wb") as fo:
                while left:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    fo.write(chunk)
                    left -= len(chunk)
            if os.path.getsize(pp) == 0:
                os.remove(pp)
                break
            parts.append({"name": name, "size": os.path.getsize(pp), "sha256": sha256(pp)})
            i += 1
    return parts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="models-v1")
    ap.add_argument("--only", default="")
    ap.add_argument("--part-limit", type=int, default=1_900_000_000)
    a = ap.parse_args(argv)
    if a.part_limit >= GITHUB_ASSET_LIMIT:
        print("part-limit phai < 2e9")
        return 1
    os.makedirs(a.out, exist_ok=True)
    only = [x for x in a.only.split(",") if x]
    assets = []
    for pid, (dirname, asset, pair, lic, upstream) in PACKAGES.items():
        if only and pid not in only:
            continue
        src = os.path.join(a.models_dir, dirname)
        if not os.path.isdir(src):
            print(f"LOI: thieu thu muc mo hinh {src}")
            return 1
        dest = os.path.join(a.out, asset)
        make_zip(src, dirname, dest)
        size, digest = os.path.getsize(dest), sha256(dest)
        parts = split(dest, a.part_limit)
        files = {rel: [os.path.getsize(fp), sha256(fp)] for rel, fp in files_of(src)}
        entry = {"id": pid, "asset": asset, "pair": pair, "size": size, "sha256": digest,
                 "parts": parts, "files": files, "licence": lic, "upstream": upstream}
        if parts:
            os.remove(dest)  # chi phat hanh cac phan; ghim ca file ghep (size/sha256)
        uploaded = [p["size"] for p in parts] or [size]
        if max(uploaded) >= GITHUB_ASSET_LIMIT:
            print(f"LOI: asset {asset} >= 2e9 B")
            return 1
        assets.append(entry)
        print(f"OK {pid}: {asset} {size:,} B sha256 {digest} parts={len(parts)}", flush=True)
    manifest = {
        "schema": 1,
        "tag": a.tag,
        "created": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": os.environ.get("GITHUB_REPOSITORY", ""),
        "commit": os.environ.get("GITHUB_SHA", ""),
        "assets": assets,
    }
    mpath = os.path.join(a.out, "models-manifest.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "SHA256SUMS.txt"), "w", encoding="utf-8") as f:
        for e in assets:
            for p in e["parts"] or [{"name": e["asset"], "sha256": e["sha256"]}]:
                f.write(f"{p['sha256']}  {p['name']}\n")
    print(f"manifest: {mpath} ({len(assets)} goi)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
