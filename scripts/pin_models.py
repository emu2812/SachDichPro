"""Ghim SHA-256 mo hinh tu models-manifest.json vao app/model_pins.py.

Chay SAU lan chay dau cua workflow publish-models.yml:
    python scripts/pin_models.py <models-manifest.json | URL> [--base <MODELS_RELEASE_BASE>]

Kiem tra truoc khi ghi (sai -> exit 1, khong ghi gi):
  * schema = 1, tag = models-v1, moi id thuoc app/model_pins.PINS;
  * size/sha256 hop le, phan < 2e9 B, tong kich thuoc phan = size;
  * VinAI: model.bin/sentencepiece/config/vocab TRUNG ghim doc lap trong
    app/model_store.py (VINAI_MODEL_BIN, VINAI_SPM, VINAI_CFG, VINAI_VOCAB) -
    asset kho cong khai phai giong tung byte nguon goc da kiem chung.
"""

import argparse
import json
import os
import pprint
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import model_pins, model_store  # noqa: E402

PINS_PATH = os.path.join(ROOT, "app", "model_pins.py")
HEX = re.compile(r"[0-9a-f]{64}")


def load(src):
    if src.startswith("https://"):
        import requests

        r = requests.get(src, timeout=60)
        r.raise_for_status()
        return r.json()
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def validate(m):
    errs = []
    if m.get("schema") != 1:
        errs.append("schema != 1")
    if m.get("tag") != model_pins.MODELS_TAG:
        errs.append(f"tag {m.get('tag')!r} != {model_pins.MODELS_TAG!r}")
    seen = {}
    for a in m.get("assets", []):
        pid = a.get("id")
        if pid not in model_pins.PINS:
            errs.append(f"id la: {pid}")
            continue
        if a.get("asset") != model_pins.PINS[pid]["asset"]:
            errs.append(f"{pid}: ten asset {a.get('asset')} != {model_pins.PINS[pid]['asset']}")
        if not HEX.fullmatch(str(a.get("sha256", ""))) or int(a.get("size") or 0) <= 0:
            errs.append(f"{pid}: size/sha256 khong hop le")
        parts = a.get("parts") or []
        if parts:
            if sum(int(p["size"]) for p in parts) != int(a["size"]):
                errs.append(f"{pid}: tong phan != size")
            for p in parts:
                if int(p["size"]) >= 2_000_000_000 or not HEX.fullmatch(p["sha256"]):
                    errs.append(f"{pid}: phan {p.get('name')} khong hop le")
        elif int(a.get("size") or 0) >= 2_000_000_000:
            errs.append(f"{pid}: asset >= 2e9 ma khong chia phan")
        files = a.get("files") or {}
        if not files:
            errs.append(f"{pid}: thieu danh sach file")
        if pid.startswith("vinai_"):
            want = {
                "model.bin": model_store.VINAI_MODEL_BIN[pid],
                "sentencepiece.bpe.model": model_store.VINAI_SPM,
                "config.json": model_store.VINAI_CFG,
                "shared_vocabulary.json": model_store.VINAI_VOCAB,
            }
            for rel, (size, sha) in want.items():
                got = files.get(rel)
                if not got or int(got[0]) != size or got[1] != sha:
                    errs.append(f"{pid}: {rel} KHAC ban goc da kiem chung ({got})")
        seen[pid] = a
    return errs, seen


def render(pins, base):
    head = open(PINS_PATH, encoding="utf-8").read().split("PINS = {", 1)[0]
    head = re.sub(r'MODELS_RELEASE_BASE = "[^"]*"', f'MODELS_RELEASE_BASE = "{base}"', head)
    return head + "PINS = " + pprint.pformat(pins, width=100, sort_dicts=True) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--base", default=model_pins.MODELS_RELEASE_BASE)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/releases/download/models-v\d+/", a.base):
        print(f"LOI: --base khong hop le: {a.base}")
        return 1
    m = load(a.manifest)
    errs, seen = validate(m)
    if errs:
        print("LOI manifest:\n  " + "\n  ".join(errs))
        return 1
    pins = {k: dict(v) for k, v in model_pins.PINS.items()}
    for pid, e in seen.items():
        pins[pid] = {
            "asset": e["asset"],
            "size": int(e["size"]),
            "sha256": e["sha256"],
            "parts": [{"name": p["name"], "size": int(p["size"]), "sha256": p["sha256"]}
                      for p in e.get("parts") or []],
            "files": {k: [int(v[0]), v[1]] for k, v in e["files"].items()},
        }
    text = render(pins, a.base)
    if a.dry_run:
        print(text)
        return 0
    with open(PINS_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"Da ghim {len(seen)} goi vao {PINS_PATH} (base {a.base})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
