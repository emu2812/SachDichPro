"""Tai + kiem tra mo hinh bo cuc trang DocLayout-YOLO (ONNX) truoc khi build.

Mo hinh: DocLayout-YOLO DocStructBench (opendatalab / juliozhao), ban ONNX
wybxc/DocLayout-YOLO-DocStructBench-onnx tren Hugging Face (ghim commit
ee7c3d74... de file khong doi duoi chan). Day la CHINH file ma VI-Translate
dung (qua BabelDOC 0.2.33). Giay phep: the mo hinh HF ghi Apache-2.0 (ca ban
goc va ban ONNX); metadata trong file ONNX ghi "AGPL-3.0 License
(https://doclayout_yolo.com/license)" (mac dinh cua Ultralytics khi xuat).
Ca hai deu tuong thich AGPL-3.0 cua SachDich Pro; THIRD_PARTY_NOTICES.md ghi ca
hai. Doi chieu SHA-256: sai 1 byte -> exit 1, KHONG build ban thieu mo hinh.

Ghi vao <repo>/layout_models/ (KHONG BAO GIO commit - .gitignore). PyInstaller
spec gom vao _internal/layout_models. Exe tren may nguoi dung KHONG tai gi;
thieu file -> app chay duong cu va bao nguoi dung (app/doclayout.py).

Chay:  python scripts/fetch_layout_model.py [--dest <thu_muc>]
"""

import argparse
import hashlib
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "doclayout_yolo_docstructbench_imgsz1024.onnx"
SIZE = 75324598
SHA256 = "fece9af02f618b603ff7921ccec6861d13e7e1f9830e091dfb7e8ad9311e5b21"
URLS = (
    "https://huggingface.co/wybxc/DocLayout-YOLO-DocStructBench-onnx/resolve/"
    "ee7c3d744e5c47c58e267044ac825f95abe69653/" + NAME,
    # du phong: ban sao ModelScope ma BabelDOC dung
    "https://www.modelscope.cn/models/AI-ModelScope/DocLayout-YOLO-DocStructBench-onnx/resolve/master/" + NAME,
)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "layout_models"))
    a = ap.parse_args(argv)
    os.makedirs(a.dest, exist_ok=True)
    path = os.path.join(a.dest, NAME)
    if os.path.isfile(path) and os.path.getsize(path) == SIZE and sha256(path) == SHA256:
        print(f"[OK] {NAME} (co san, SHA-256 khop)")
        return 0
    tmp = path + ".part"
    for url in URLS:
        for _attempt in range(3):
            try:
                print(f"Dang tai {url} ...", flush=True)
                urllib.request.urlretrieve(url, tmp)
            except Exception as e:  # noqa: BLE001
                print(f"  loi tai: {e}")
                continue
            got = sha256(tmp)
            if os.path.getsize(tmp) == SIZE and got == SHA256:
                os.replace(tmp, path)
                print(f"[OK] {NAME} ({SIZE} byte, SHA-256 khop)")
                return 0
            print(f"  SHA-256 {got} != {SHA256} - bo, thu nguon khac")
            os.remove(tmp)
            break
    print(f"FAIL: khong tai duoc {NAME} dung SHA-256 - khong build")
    return 1


if __name__ == "__main__":
    sys.exit(main())
