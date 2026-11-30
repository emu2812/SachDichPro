"""wintest: giai ma file nhi phan (PDF thu) tu dang .b64 va kiem SHA-256.

Adapter push GitHub cua Muse chi nhan file UTF-8, nen PDF thu duoc commit dang
base64 (<ten>.pdf.b64). Buoc dau cua wintest.yml goi script nay:
  python wintest/decode_b64.py
- doc wintest/b64_manifest.txt (moi dong: "<sha256>  <duong dan file goc>")
- giai ma <duong dan>.b64 -> <duong dan>, so SHA-256 voi danh sach
- SAI/THIEU bat ky file nao -> in ro ten file + 2 gia tri, thoat ma 1 (job do ngay)
"""
import base64
import hashlib
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def main():
    man = os.path.join(ROOT, "wintest", "b64_manifest.txt")
    if not os.path.isfile(man):
        print("Khong co wintest/b64_manifest.txt - khong co file nhi phan can giai ma.")
        return 0
    bad = []
    n = 0
    with open(man, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            want, rel = line.split(None, 1)
            dst = os.path.join(ROOT, *rel.split("/"))
            src = dst + ".b64"
            if not os.path.isfile(src):
                bad.append(f"THIEU {rel}.b64")
                continue
            with open(src, "rb") as s:
                data = base64.b64decode(s.read(), validate=False)
            got = hashlib.sha256(data).hexdigest()
            if got != want:
                bad.append(f"SAI SHA-256 {rel}: can {want}, giai ma ra {got}")
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as d:
                d.write(data)
            n += 1
            print(f"[OK] {rel} ({len(data)} byte, sha256 {got[:16]}...)")
    if bad:
        for b in bad:
            print("[LOI]", b)
        return 1
    print(f"Da giai ma va kiem {n} file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
