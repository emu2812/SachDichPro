"""Tai + kiem tra llama-server (llama.cpp b12722, Windows CPU x64) truoc khi build.

Dung cho muc OCR "Ky nhat" (app/ocr_vlm.py): app goi llama-server.exe nam trong
_internal/llama/ de chay LightOnOCR-3 1B / PaddleOCR-VL tren CPU. Nguon: release
chinh thuc ggml-org/llama.cpp tag b12722 (MIT). ZIP + TUNG file can gom deu
GHIM kich thuoc + SHA-256 (do that tu chinh ZIP nay): sai 1 byte -> exit 1, KHONG
build ban thieu. Chi giai nen dung cac file server can (exe + DLL phu thuoc theo
bang import PE + moi bien the ggml-cpu-*.dll de ggml tu chon theo CPU may nguoi
dung) + LICENSE-LLVM-OpenMP; bo cac cong cu khac (cli/bench/quantize...).
MIT cua llama.cpp chep tu repo (THIRD_PARTY_NOTICES.md + LICENSE-llama.cpp.txt).

Ghi vao <repo>/llama/ (KHONG commit). PyInstaller spec gom vao _internal/llama.
Chay:  python scripts/fetch_llama_server.py [--dest <thu_muc>] [--zip <file co san>]
"""

import argparse
import hashlib
import os
import shutil
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "b12722"
ZIP_NAME = f"llama-{TAG}-bin-win-cpu-x64.zip"
ZIP_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/{ZIP_NAME}"
ZIP_SIZE = 25224705
ZIP_SHA256 = "8e0bccb6f41a84ed623084af28530912c96c4194e1fbdce829af3bb2348e1edf"
# ten -> (kich thuoc, SHA-256) - do tu ZIP tren (unzip + sha256sum, 2026-11-26)
FILES = {
    "llama-server.exe": (10240, "093f81a78aead57003426eed3cee60f47c97edd32f8656060e1bee368793a163"),
    "llama-server-impl.dll": (
        9902592,
        "d39ddaa79269ac044500ecdb3f57df0fa81ad7b9ae505b6c3cb347f46105c5ac",
    ),
    "llama-common.dll": (
        8735232,
        "c4a58a5a84e132da623ddacfd3072628ad752039f6413ac93acfbb85794fc897",
    ),
    "llama.dll": (4188160, "f30d6a84920d05787a07412c654bbb845b60fb76b3b2ef948b2cd0acd16e544d"),
    "mtmd.dll": (3043840, "cdc54ddf594036233deb4245227cbfe902d7849a1622e910db2b6b1be1df95ee"),
    "ggml.dll": (78848, "4fc3d1c8e806cf420f554d34677be40b3d5f6a98cc7037f78438f8665b7d34d9"),
    "ggml-base.dll": (845312, "8c315636ab32677f1d5362b71de656e4cc6f205fbbfe98810b0ef34829414193"),
    "ggml-rpc.dll": (239104, "d815855a933c2d37b235cb1908892d8caeab213468c487fa3138ef869c607bfb"),
    "libomp.dll": (856064, "1e4222f195d84e7355109d778e751dfe3c085e42c947f7fe3d7853181329dd40"),
    "LICENSE-LLVM-OpenMP": (
        19741,
        "fdad1758a9e1f9d5a81e18879b3406772115edc92c24bfa36b70c654f325e8e4",
    ),
    "ggml-cpu-alderlake.dll": (
        1502720,
        "924098a21c715f08bd2320c80e7878d43506c7b39b1ca060de62233716f22222",
    ),
    "ggml-cpu-cannonlake.dll": (
        1737728,
        "6ca0820ea8a748857c3fdd0d73bc5e69dc3f0eed16c2fc4dd2b43f2175094f12",
    ),
    "ggml-cpu-cascadelake.dll": (
        1706496,
        "763afe72c582b6dd5280547b2484fc211f7a6653ff6e9cea29c2db38428c60c7",
    ),
    "ggml-cpu-cooperlake.dll": (
        1715712,
        "4a195f6941e47436162af6c18dc409e00ab6ec7ed9034371910e415578a816c7",
    ),
    "ggml-cpu-haswell.dll": (
        1508864,
        "0bec45adf36ddccf68eaa81535d170e0bdc6a177b64ee15569182060dd44179d",
    ),
    "ggml-cpu-icelake.dll": (
        1715712,
        "06aafb0a9f7b6579ab4443228d044c8e203a3114d81481737dcaa7cd6651957d",
    ),
    "ggml-cpu-ivybridge.dll": (
        1376768,
        "510b79ce182d39ba550800dfb71dae398b2d0554ce9bf1b8cee4c3b8d28daeee",
    ),
    "ggml-cpu-piledriver.dll": (
        1371136,
        "bf7f363623e91be872417e61f62f7f63f36e510c8ff9586033544acbec519430",
    ),
    "ggml-cpu-sandybridge.dll": (
        1346048,
        "56c896915ca4230946500c9e42b238ef050c9c3cab83371e3a02024701eb043d",
    ),
    "ggml-cpu-sapphirerapids.dll": (
        1994752,
        "03cf822fd6ccdcb7f41900da28604ad5cf83b570933ab17013209c68ab4256c8",
    ),
    "ggml-cpu-skylakex.dll": (
        1729024,
        "e5db7f0f89c971529b74456e50fb44abf17c0d7d8b3bdd31c994e04e697c3846",
    ),
    "ggml-cpu-sse42.dll": (
        969216,
        "8bfbb784ea027a0a0c5caa7a3d6c335a4942b35cb2d754ba8a161b66b04baf80",
    ),
    "ggml-cpu-x64.dll": (
        961536,
        "6960b794198cd5a0dec9103b85621e24267d9f8370237efdcaa985dea737999e",
    ),
    "ggml-cpu-zen4.dll": (
        1724416,
        "5b63288ca0d4e2db57d5adc988043e05ceab0118e16f153f595194958c74e02f",
    ),
}
MIT_TEXT = """MIT License

Copyright (c) 2023-2026 The ggml authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def _sha(data_or_path):
    h = hashlib.sha256()
    if isinstance(data_or_path, bytes):
        h.update(data_or_path)
    else:
        with open(data_or_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def _dest_ok(dest):
    for n, (size, sha) in FILES.items():
        p = os.path.join(dest, n)
        if not (os.path.isfile(p) and os.path.getsize(p) == size and _sha(p) == sha):
            return False
    return os.path.isfile(os.path.join(dest, "LICENSE-llama.cpp.txt"))


def _get_zip(zip_arg, work):
    if zip_arg:
        return zip_arg
    path = os.path.join(work, ZIP_NAME)
    if os.path.isfile(path) and os.path.getsize(path) == ZIP_SIZE and _sha(path) == ZIP_SHA256:
        return path
    for _attempt in range(3):
        try:
            print(f"Dang tai {ZIP_URL} ...", flush=True)
            urllib.request.urlretrieve(ZIP_URL, path + ".part")
            os.replace(path + ".part", path)
            return path
        except Exception as e:  # noqa: BLE001
            print(f"  loi tai: {e}", flush=True)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "llama"))
    ap.add_argument("--zip", default=None, help="ZIP co san (van doi chieu SHA-256)")
    ap.add_argument("--verify", action="store_true", help="chi kiem tra --dest (khong tai, khong ghi)")
    a = ap.parse_args(argv)
    if a.verify:
        good = _dest_ok(a.dest)
        print(("[OK] " if good else "[FAIL] ") + f"{a.dest}: {len(FILES)} file llama.cpp {TAG} + LICENSE")
        return 0 if good else 1
    if _dest_ok(a.dest):
        print(f"[OK] {a.dest}: du {len(FILES)} file, SHA-256 khop")
        return 0
    work = os.path.join(ROOT, "build", "llama_dl")
    os.makedirs(work, exist_ok=True)
    zp = _get_zip(a.zip, work)
    if not (os.path.isfile(zp) and os.path.getsize(zp) == ZIP_SIZE and _sha(zp) == ZIP_SHA256):
        print(f"[FAIL] {zp}: kich thuoc/SHA-256 KHONG khop ban ghim {ZIP_SHA256}", file=sys.stderr)
        return 1
    tmp = a.dest.rstrip("/\\") + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with zipfile.ZipFile(zp) as z:
        names = {os.path.basename(i.filename): i for i in z.infolist() if not i.is_dir()}
        for n, (size, sha) in FILES.items():
            if n not in names:
                print(f"[FAIL] ZIP thieu {n}", file=sys.stderr)
                return 1
            data = z.read(names[n])
            if len(data) != size or _sha(data) != sha:
                print(f"[FAIL] {n}: kich thuoc/SHA-256 khong khop", file=sys.stderr)
                return 1
            with open(os.path.join(tmp, n), "wb") as f:
                f.write(data)
    with open(os.path.join(tmp, "LICENSE-llama.cpp.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(MIT_TEXT)
    shutil.rmtree(a.dest, ignore_errors=True)
    os.replace(tmp, a.dest)
    print(
        f"[OK] {a.dest}: {len(FILES)} file llama.cpp {TAG} (SHA-256 khop) + LICENSE-llama.cpp.txt"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
