"""Mirror (nguon tai thu 2) cho mo hinh OCR "Ky nhat" vao release models-v1.

Ly do (coordinator 2026-11-26): LightOnOCR-3 1B GGUF chi co o repo HF BEN THU BA
(prithivMLmods/LightOnOCR-3-1B-GGUF) - repo do bi xoa/doi thi muc Ky nhat chet.
App (model_store._sources) thu release models-v1 cua kho cong khai TRUOC, Hugging
Face (ghim commit) SAU; ca 2 cung kich thuoc + SHA-256 trong app/ocr_vlm.MODELS
(1 nguon su that) -> file sai o nguon nao cung bi tu choi.

Lenh (publish-models.yml goi):
  python scripts/mirror_ocr_models.py fetch --dest dist_models [--only ...]
      Tai 4 file GGUF tu HF GHIM COMMIT (tai tiep .part, thu lai 4 lan), kiem
      kich thuoc + SHA-256 tung file; sai -> xoa file, exit 1 (KHONG phat hanh).
      Moi asset phai < 2e9 B (gioi han asset GitHub ~2 GiB); file >= 2e9 B ->
      exit 1 voi huong dan (app hien tai GGUF tai nguyen file, khong ghep phan).
      Them dong vao SHA256SUMS.txt.
  python scripts/mirror_ocr_models.py verify-release --repo o/r --tag models-v1
      Sau khi phat hanh: doc danh sach asset cua release (GitHub API) - du 4 file,
      dung kich thuoc ghim -> khong thi exit 1.
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ASSET_LIMIT = 2_000_000_000


def wanted(only=""):
    from app import ocr_vlm

    sel = {s.strip() for s in (only or "").split(",") if s.strip()}
    out = []
    for key, m in ocr_vlm.MODELS.items():
        if sel and m["pkg"] not in sel and key not in sel:
            continue
        base = f"https://huggingface.co/{m['hf_repo']}/resolve/{m['hf_commit']}/"
        for name, size, sha in (m["model"], m["mmproj"]):
            out.append({"pkg": m["pkg"], "name": name, "size": int(size), "sha256": sha, "url": base + name})
    return out


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _download(url, dest, size, opener=None, tries=4, sleep=5.0):
    """Tai tiep vao dest.part (Range), thu lai; tra True neu du size byte."""
    opener = opener or urllib.request.build_opener()
    part = dest + ".part"
    for i in range(tries):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have > size:
            os.remove(part)
            have = 0
        if have == size:
            break
        req = urllib.request.Request(url, headers={"User-Agent": "SachDichPro-publish-models"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        try:
            with opener.open(req, timeout=120) as r:
                if have and getattr(r, "status", 200) != 206:
                    have = 0  # may chu khong ho tro Range -> tai lai tu dau
                with open(part, "ab" if have else "wb") as f:
                    while True:
                        c = r.read(1 << 20)
                        if not c:
                            break
                        f.write(c)
        except Exception as e:  # noqa: BLE001
            print(f"  lan {i + 1}/{tries} loi: {e}", flush=True)
            time.sleep(sleep)
    if os.path.exists(part) and os.path.getsize(part) == size:
        os.replace(part, dest)
        return True
    return False


def fetch(dest, only="", opener=None, sleep=5.0):
    items = wanted(only)
    big = [i for i in items if i["size"] >= ASSET_LIMIT]
    if big:
        print("[FAIL] file >= 2e9 B khong dang duoc thanh 1 asset GitHub: "
              + ", ".join(f"{i['name']} ({i['size']} B)" for i in big)
              + " - can chia phan (scripts/split_asset.py) VA them ghep phan cho ocr_vlm trong model_store",
              file=sys.stderr)
        return 1
    os.makedirs(dest, exist_ok=True)
    sums = []
    for it in items:
        p = os.path.join(dest, it["name"])
        if os.path.isfile(p) and os.path.getsize(p) == it["size"] and _sha(p) == it["sha256"]:
            print(f"[OK] da co {it['name']}")
        else:
            print(f"Tai {it['url']} ({it['size']} B) ...", flush=True)
            if not _download(it["url"], p, it["size"], opener, sleep=sleep):
                print(f"[FAIL] {it['name']}: tai khong du {it['size']} B", file=sys.stderr)
                return 1
            got = _sha(p)
            if got != it["sha256"]:
                os.remove(p)
                print(f"[FAIL] {it['name']}: SHA-256 {got} != ghim {it['sha256']} -> da xoa, KHONG phat hanh",
                      file=sys.stderr)
                return 1
            print(f"[OK] {it['name']} {it['size']} B SHA-256 khop")
        sums.append(f"{it['sha256']}  {it['name']}\n")
    with open(os.path.join(dest, "SHA256SUMS.txt"), "a", encoding="ascii") as f:
        f.writelines(sums)
    return 0


def verify_release(repo, tag, only="", fetch_json=None):
    url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    if fetch_json is None:
        def fetch_json(u):
            req = urllib.request.Request(u, headers={"Accept": "application/vnd.github+json",
                                                     "User-Agent": "SachDichPro-publish-models"})
            tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
            if tok:
                req.add_header("Authorization", f"Bearer {tok}")
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
    rel = fetch_json(url)
    assets = {a["name"]: int(a["size"]) for a in rel.get("assets", [])}
    bad = []
    for it in wanted(only):
        if it["name"] not in assets:
            bad.append(f"thieu {it['name']}")
        elif assets[it["name"]] != it["size"]:
            bad.append(f"{it['name']} {assets[it['name']]} B != {it['size']} B")
    if bad:
        print("[FAIL] release " + tag + ": " + "; ".join(bad), file=sys.stderr)
        return 1
    print(f"[OK] release {tag}: du {len(wanted(only))} file GGUF OCR, dung kich thuoc")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--dest", required=True)
    f.add_argument("--only", default="")
    v = sub.add_parser("verify-release")
    v.add_argument("--repo", required=True)
    v.add_argument("--tag", required=True)
    v.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        return fetch(a.dest, a.only)
    return verify_release(a.repo, a.tag, a.only)


if __name__ == "__main__":
    sys.exit(main())
