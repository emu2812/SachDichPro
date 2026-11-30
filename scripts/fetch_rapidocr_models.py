"""Tai + kiem tra mo hinh OCR tieng Trung/Nhat/Han (RapidOCR) truoc khi build.

Goi rapidocr==3.10.0 tren PyPI da kem san PP-OCRv6 det/rec small; 2 mo hinh
con lai (PP-OCRv5 mobile: Trung/Nhat de kiem cheo, Han de doc chinh) tai tu
kho mo hinh chinh thuc cua RapidOCR (dung URL + SHA-256 ghi trong
default_models.yaml cua chinh goi rapidocr 3.10.0). Moi file deu doi chieu
SHA-256: sai 1 byte -> exit 1, KHONG build ban thieu mo hinh.

Mac dinh ghi vao thu muc models cua goi rapidocr da cai (PyInstaller spec
gom tu day). Exe chay tren may nguoi dung KHONG BAO GIO tai gi.

Chay:  python scripts/fetch_rapidocr_models.py [--dest <thu_muc>]
"""

import argparse
import hashlib
import os
import sys
import urllib.request

BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"
# ten file -> (url hoac None neu co san trong wheel, sha256)
MODELS = {
    "PP-OCRv6_det_medium.onnx": (
        f"{BASE}/PP-OCRv6/det/PP-OCRv6_det_medium.onnx",
        "92078b7355007ccfffcd4c8cd441a3afd4538904d06881b29a155e1e679907c2",
    ),
    "PP-OCRv6_rec_small.onnx": (
        f"{BASE}/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx",
        "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    ),
    "PP-OCRv6_rec_medium.onnx": (
        f"{BASE}/PP-OCRv6/rec/PP-OCRv6_rec_medium.onnx",
        "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b",
    ),
    "ch_PP-OCRv5_rec_mobile.onnx": (
        f"{BASE}/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile.onnx",
        "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5",
    ),
    "korean_PP-OCRv5_rec_mobile.onnx": (
        f"{BASE}/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx",
        "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b",
    ),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="")
    a = ap.parse_args(argv)
    dest = a.dest
    if not dest:
        import rapidocr

        dest = os.path.join(os.path.dirname(rapidocr.__file__), "models")
    os.makedirs(dest, exist_ok=True)
    bad = 0
    for name, (url, want) in MODELS.items():
        path = os.path.join(dest, name)
        if os.path.isfile(path) and sha256(path) == want:
            print(f"[OK] {name} (co san, SHA-256 khop)")
            continue
        print(f"Dang tai {name} ...", flush=True)
        tmp = path + ".part"
        last = None
        for _attempt in range(3):
            try:
                urllib.request.urlretrieve(url, tmp)
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if last is not None:
            print(f"[FAIL] {name}: tai loi - {last}")
            bad += 1
            continue
        got = sha256(tmp)
        if got != want:
            os.remove(tmp)
            print(f"[FAIL] {name}: SHA-256 {got} != {want}")
            bad += 1
            continue
        os.replace(tmp, path)
        print(f"[OK] {name} ({os.path.getsize(path) // 1024} KB, SHA-256 khop)")
    if bad:
        print(f"FAIL: {bad} mo hinh loi - khong build")
        return 1
    print(f"Du {len(MODELS)} mo hinh OCR CJK tai {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
