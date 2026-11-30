"""Tai + chuyen doi VinAI Translate v2 (en<->vi) sang CTranslate2 int8.

N5 (user 2026-11-24 23:07): mo hinh KHONG con dong goi vao Setup/ZIP. Script nay
dung (1) trong workflow publish-models.yml de tao asset Release models-v1 (chay
voi --strict: model.bin PHAI trung tung byte gia tri ghim, khong thi khong phat
hanh), (2) tai may dev. Nguoi dung tai trong app (app/model_store.py).

fix45/heavy (user 2026-11-24 10:27: "tap trung vao chat luong, nang khong
thanh van de"). Nguon: Hugging Face vinai/vinai-translate-en2vi-v2 va
vinai/vinai-translate-vi2en-v2, GHIM commit + doi chieu SHA-256 tung file
(sai 1 byte -> exit 1). Giay phep mo hinh: AGPL-3.0 (cung giay phep
SachDich Pro); trich dan: Nguyen et al., INTERSPEECH 2022.

Can (CHI luc build, KHONG dong goi vao exe): pip install torch (cpu)
transformers ctranslate2 sentencepiece.
Chay:  python scripts/fetch_vinai.py [--dest offline_models] [--cache <thu_muc>]
-> offline_models/vinai_en_vi, offline_models/vinai_vi_en (moi thu muc ~415 MB:
model.bin, config.json, shared_vocabulary.json, sentencepiece.bpe.model).
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODELS = {
    "vinai_en_vi": (
        "vinai/vinai-translate-en2vi-v2",
        "82f8c91bd22e82085186b45a8a76373f5a79f667",
        {
            "pytorch_model.bin": "6ee8a788553390b2af7fc55ee4552a3cdaaf7039679f2dd08dc865cf5d227ddd",
            "sentencepiece.bpe.model": "cdbd2277deee13a943b702c0131ea9034d00c2288f332ee0c5fea520b07ea936",
            "config.json": "6c54363338965c9372344013821c0d2cc225cd18cb7937d0867e27099bb643fe",
            "generation_config.json": "94d7c8e64fbffa9466b0d95fa03f2b9d94e0761c91ce5b4cc9e666c2736c3f5a",
            "README.md": "a86c785e84af5a3d9f2c93200fb82d361d2eb28344995f098c01dd75c38c290f",
        },
    ),
    "vinai_vi_en": (
        "vinai/vinai-translate-vi2en-v2",
        "ae7baa85da07dbe8e23ac26a9f5ef560c17e2138",
        {
            "pytorch_model.bin": "cd3762c85e4c09e84aac3eec2dabcbc2db9160f13ddd806f44ca283e5cb4acd8",
            "sentencepiece.bpe.model": "cdbd2277deee13a943b702c0131ea9034d00c2288f332ee0c5fea520b07ea936",
            "config.json": "6c54363338965c9372344013821c0d2cc225cd18cb7937d0867e27099bb643fe",
            "generation_config.json": "94d7c8e64fbffa9466b0d95fa03f2b9d94e0761c91ce5b4cc9e666c2736c3f5a",
            "README.md": "a86c785e84af5a3d9f2c93200fb82d361d2eb28344995f098c01dd75c38c290f",
        },
    ),
}
OUT_FILES = ("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model")
# pkg 2026-11-24: MOI file nguon HF da ghim SHA-256 (tinh tu file THAT da tai o
# fix45/heavy/models/vinai, log pkg/vinai_sha256_local.txt; pytorch_model.bin va
# sentencepiece khop gia tri ghim cu). Kich thuoc that de bat file cut/HTML loi.
SIZES = {"pytorch_model.bin": 1693231033, "sentencepiece.bpe.model": 1411795,
         "config.json": 1411, "generation_config.json": 200, "README.md": 1332}
# Ket qua chuyen doi CT2 int8 do o Linux (ctranslate2 4.9.1, torch 2.15.0+cpu,
# transformers 5.24.0). Chuyen doi tren may khac (Windows) CO THE khac byte ->
# chi CANH BAO + in SHA that; file nguon (o tren) moi la cai bi ghim cung.
EXPECTED_OUT = {
    "vinai_en_vi": {"model.bin": "6ccfe7a10e46c94cb71c0c515db7ec6b02ec9f155ac51817f8931bf2fd0bd762"},
    "vinai_vi_en": {"model.bin": "b66cca6cc2780b83df6696bc9fbda3603d00261e437d233acb02da136ab36874"},
}
SHARED_OUT = {
    "config.json": "75cb8ac87f87dd3160136c4ddc038bf8018c34f4d222fb7e2f8fca579ba1714a",
    "shared_vocabulary.json": "6ca362fcefd87e567384e0d0649d3ca3493f4ff1675e3497080c73ad310ab802",
    "sentencepiece.bpe.model": "cdbd2277deee13a943b702c0131ea9034d00c2288f332ee0c5fea520b07ea936",
}
MIN_MODEL_BIN = 400_000_000  # int8 that 432,069,826 B


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest, tries=3):
    last = None
    for _ in range(tries):
        try:
            tmp = dest + ".part"
            with urllib.request.urlopen(url, timeout=300) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            os.replace(tmp, dest)
            return
        except Exception as e:  # noqa: BLE001
            last = e
    raise SystemExit(f"Tai loi {url}: {last}")


STRICT = False


def report_output(name, out):
    """In SHA-256 ket qua + so voi gia tri ghim (khac -> CANH BAO; --strict -> exit 1).
    Do that 2026-11-24: ban HF cong khai handez911/*-ct2-int8 (chuyen doi o may
    khac) trung tung byte -> chuyen doi CT2 la tat dinh."""
    want = dict(SHARED_OUT, **EXPECTED_OUT.get(name, {}))
    diff = []
    for f in OUT_FILES:
        got = sha256(os.path.join(out, f))
        ok = got == want.get(f)
        tag = "khop" if ok else "KHAC gia tri ghim (CANH BAO)"
        if not ok:
            diff.append(f)
        print(f"{name}/{f}: {os.path.getsize(os.path.join(out, f))} B sha256 {got} [{tag}]", flush=True)
    if diff and STRICT:
        raise SystemExit(f"--strict: {name} {diff} khac SHA-256 ghim -> KHONG phat hanh")


def verify_existing(dest):
    """--verify-only: thu muc da co (vd tu cache CI) phai du file + model.bin du lon."""
    bad = []
    for name in MODELS:
        out = os.path.join(dest, name)
        for f in OUT_FILES:
            if not os.path.isfile(os.path.join(out, f)):
                bad.append(f"{name}/{f} thieu")
        if os.path.isfile(os.path.join(out, "model.bin")) and os.path.getsize(os.path.join(out, "model.bin")) < MIN_MODEL_BIN:
            bad.append(f"{name}/model.bin qua nho")
        if not bad:
            report_output(name, out)
    if bad:
        print("LOI: " + "; ".join(bad))
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "offline_models"))
    ap.add_argument("--cache", default=os.path.join(ROOT, "build", "vinai_hf"))
    ap.add_argument("--verify-only", action="store_true", help="chi kiem thu muc da co, khong tai")
    ap.add_argument("--strict", action="store_true",
                    help="ket qua chuyen doi PHAI trung SHA-256 ghim (dung khi phat hanh asset)")
    a = ap.parse_args()
    global STRICT
    STRICT = a.strict
    if a.verify_only:
        return verify_existing(a.dest)
    for name, (repo, commit, files) in MODELS.items():
        out = os.path.join(a.dest, name)
        if all(os.path.isfile(os.path.join(out, f)) for f in OUT_FILES) \
                and os.path.getsize(os.path.join(out, "model.bin")) >= MIN_MODEL_BIN:
            print(f"{name}: da co")
            report_output(name, out)
            continue
        hf = os.path.join(a.cache, name)
        os.makedirs(hf, exist_ok=True)
        for fn, want in files.items():
            p = os.path.join(hf, fn)
            got = sha256(p) if os.path.isfile(p) and os.path.getsize(p) == SIZES[fn] else None
            if got != want:
                print(f"Tai {repo}@{commit[:8]}/{fn} ...", flush=True)
                download(f"https://huggingface.co/{repo}/resolve/{commit}/{fn}", p)
                got = sha256(p)
            if got != want or os.path.getsize(p) != SIZES[fn]:
                os.replace(p, p + ".bad")  # giu lai de xem, khong dung
                raise SystemExit(f"SHA-256/kich thuoc sai: {name}/{fn} sha={got} "
                                 f"({os.path.getsize(p + '.bad')} B), can {want} ({SIZES[fn]} B)")
        tmp = out + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.check_call(
            [sys.executable, "-m", "ctranslate2.converters.transformers", "--model", hf,
             "--output_dir", tmp, "--quantization", "int8", "--low_cpu_mem_usage", "--force"]
        )
        shutil.copy2(os.path.join(hf, "sentencepiece.bpe.model"), tmp)
        shutil.copy2(os.path.join(hf, "README.md"), os.path.join(tmp, "README.md"))
        missing = [f for f in OUT_FILES if not os.path.isfile(os.path.join(tmp, f))]
        if missing:
            raise SystemExit(f"{name}: chuyen doi thieu {missing}")
        if os.path.getsize(os.path.join(tmp, "model.bin")) < MIN_MODEL_BIN:
            raise SystemExit(f"{name}: model.bin qua nho ({os.path.getsize(os.path.join(tmp, 'model.bin'))} B)")
        report_output(name, tmp)
        shutil.rmtree(out, ignore_errors=True)
        os.replace(tmp, out)
        print(f"{name}: OK ({sum(os.path.getsize(os.path.join(out, f)) for f in OUT_FILES)} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
