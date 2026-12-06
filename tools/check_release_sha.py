#!/usr/bin/env python3
"""N19/E4 (1.6.8): kiem ma SHA-256 trong phan gioi thieu ban phat hanh khop voi file that.

Loi that (1.6.7, FINISH_LINE.md dong 19): ban nhap dung lai cua lan dong goi truoc -> body con ma 4C95D150...,
F3D1C998... trong khi file da thay (db8bd836..., 17904dea...). Nguoi dung tu kiem ma se thay sai.

Cach dung (khong can mang):
  python check_release_sha.py --body body.md --file SachDichPro-Setup.exe --file SachDichPro-portable.zip
  python check_release_sha.py --release-json release.json [--file ...]
      release.json = JSON cua GitHub REST /repos/<o>/<r>/releases/<id> (co "body" va "assets"[].digest "sha256:...").
      Khong co --file: so body voi digest GitHub tinh cho tung asset. Co --file: so ca file tai ve.

Quy tac (tat ca phai dung, nguoc lai exit 1):
  R1 moi file can kiem co dung 1 dong trong body chua TEN file (hoac khong co ten nhung chi 1 ma) va 1 ma 64 hex;
  R2 ma trong body == sha256 cua file (khong phan biet hoa/thuong);
  R3 body khong chua ma 64 hex nao KHONG thuoc file nao (ma cu sot lai);
  R4 (--release-json) digest cua asset GitHub == sha256 file tai ve (neu co --file).
"""
import argparse
import hashlib
import json
import os
import re
import sys

HEX = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def body_hashes(body):
    """[(ma_thuong, dong)] moi ma 64 hex trong body kem dong chua no (va dong truoc, cho kieu 'ten:\\n ma')."""
    lines = body.splitlines()
    out = []
    for i, ln in enumerate(lines):
        for m in HEX.finditer(ln):
            ctx = ln if re.search(r"[A-Za-z][\w.-]*\.(exe|zip|7z|msi)", ln, re.I) else (
                (lines[i - 1] + " " + ln) if i else ln)
            out.append((m.group(0).lower(), ctx))
    return out


def check(body, files, asset_digests=None):
    """files: {ten: sha256}. asset_digests: {ten: sha256} tu GitHub (hoac None). Tra ve (ok, [loi])."""
    errs = []
    hs = body_hashes(body)
    used = set()
    for name, sha in files.items():
        mine = [h for h, ctx in hs if name.lower() in ctx.lower()]
        if not mine and len(files) == 1 and len(hs) == 1:
            mine = [hs[0][0]]
        if not mine:
            errs.append(f"R1 body khong co ma SHA-256 cho {name}")
            continue
        if len(set(mine)) > 1:
            errs.append(f"R1 body co {len(set(mine))} ma khac nhau cho {name}: {sorted(set(mine))}")
        for h in mine:
            used.add(h)
            if h != sha:
                errs.append(f"R2 {name}: body ghi {h[:16]}... nhung file that la {sha[:16]}...")
    for h, ctx in hs:
        if h not in used and h not in files.values():
            errs.append(f"R3 body con ma khong thuoc file nao (ma cu?): {h[:16]}... trong dong: {ctx.strip()[:80]}")
    for name, dg in (asset_digests or {}).items():
        if name in files and dg and dg != files[name]:
            errs.append(f"R4 {name}: digest GitHub {dg[:16]}... khac file tai ve {files[name][:16]}...")
    return (not errs), errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--body", help="file text/markdown phan gioi thieu ban phat hanh")
    ap.add_argument("--release-json", help="JSON release GitHub (co body + assets[].digest)")
    ap.add_argument("--file", action="append", default=[], help="file phat hanh da tai ve (lap lai)")
    a = ap.parse_args(argv)
    if not a.body and not a.release_json:
        ap.error("can --body hoac --release-json")
    digests = None
    if a.release_json:
        rel = json.load(open(a.release_json, encoding="utf-8"))
        body = rel.get("body") or ""
        digests = {}
        for ast in rel.get("assets") or ():
            dg = str(ast.get("digest") or "")
            digests[ast.get("name")] = dg.split(":", 1)[1].lower() if dg.startswith("sha256:") else None
    else:
        body = open(a.body, encoding="utf-8").read()
    if a.file:
        files = {os.path.basename(f): sha256_file(f) for f in a.file}
    elif digests:
        files = {n: d for n, d in digests.items() if d and re.search(r"\.(exe|zip|7z|msi)$", n or "", re.I)}
        digests = None
    else:
        ap.error("can --file (hoac --release-json co digest)")
    ok, errs = check(body, files, digests)
    for n, s in files.items():
        print(f"file  {n}: {s}")
    for e in errs:
        print("LOI  ", e)
    print("KET QUA:", "KHOP - duoc phat hanh" if ok else f"KHONG KHOP ({len(errs)} loi) - KHONG phat hanh")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
