"""Giai ma file nhi phan duoc commit dang base64 (<ten>.b64) va kiem SHA-256.

Kho cong khai duoc dung tu cay UTF-8 (adapter push chi nhan van ban), nen
icon/PDF thu nam o dang <duong dan>.b64 + dong "<sha256>  <duong dan>" trong
b64_manifest.txt o goc kho. Buoc dau moi job CI goi:
    python scripts/decode_b64.py
- Khong co b64_manifest.txt (kho da chua file nhi phan that) -> khong lam gi, exit 0.
- File goc da co va dung SHA-256 -> giu nguyen.
- Thieu .b64 / sai SHA-256 -> in ro ten file + 2 gia tri, exit 1 (job do ngay).
"""
import base64
import hashlib
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def main(root=ROOT):
    man = os.path.join(root, "b64_manifest.txt")
    if not os.path.isfile(man):
        print("Khong co b64_manifest.txt - khong can giai ma.")
        return 0
    bad, n = [], 0
    with open(man, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            want, rel = line.split(None, 1)
            dst = os.path.join(root, *rel.split("/"))
            if os.path.isfile(dst):
                with open(dst, "rb") as fh:
                    if _sha(fh.read()) == want:
                        n += 1
                        continue
            src = dst + ".b64"
            if not os.path.isfile(src):
                bad.append(f"THIEU {rel}.b64")
                continue
            with open(src, "rb") as s:
                data = base64.b64decode(s.read(), validate=False)
            got = _sha(data)
            if got != want:
                bad.append(f"SAI SHA-256 {rel}: can {want}, giai ma ra {got}")
                continue
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            tmp = dst + ".tmp"
            with open(tmp, "wb") as d:
                d.write(data)
            os.replace(tmp, dst)
            n += 1
            print(f"[OK] {rel} ({len(data)} byte)")
    if bad:
        for b in bad:
            print("[LOI]", b)
        return 1
    print(f"Da giai ma/kiem {n} file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
