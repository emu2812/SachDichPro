"""Thu gon wintest_out truoc khi tai artifact (kho RIENG TU: 500 MB artifact,
~1.200 phut Windows/thang - user 2026-11-25).

- Xoa file nhi phan lon khong can doc: *.exe, *.msi, *.dll, *.zip.part*, *.onnx,
  *.bin, *.traineddata, *.pyd (artifact khong bao gio chua exe/Setup/ZIP).
- PNG/JPG: thu canh dai nhat ve --max-side (giu ty le) - du de nhin bo cuc.
- *.log / *.txt > 64 KB: nen vao logs.zip cung thu muc roi xoa ban goc
  (SUMMARY.md, *.json giu nguyen de doc nhanh).
- Neu tong van > --max-total-mb: xoa PDF trung gian lon nhat truoc (PNG + JSON
  da du lam bang chung), ghi ten file da xoa vao SLIM_REPORT.txt.

Khong bao gio raise: thu gon hong thi van tai len phan con lai.
"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path

DROP_SUFFIXES = (".exe", ".msi", ".dll", ".onnx", ".bin", ".traineddata", ".pyd")
LOG_SUFFIXES = (".log", ".txt")
KEEP_NAMES = {"SUMMARY.md", "SLIM_REPORT.txt"}


def _size(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def slim(root: Path, max_side: int, max_total_mb: float) -> list[str]:
    notes: list[str] = []
    before = _size(root)
    for p in list(root.rglob("*")):
        if not p.is_file():
            continue
        name = p.name.lower()
        if name.endswith(DROP_SUFFIXES) or ".zip.part" in name or name.endswith(".zip"):
            notes.append(f"xoa nhi phan: {p.relative_to(root)} ({p.stat().st_size} B)")
            p.unlink(missing_ok=True)
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        Image = None
        notes.append("khong co Pillow -> khong thu nho anh")
    if Image is not None:
        for p in list(root.rglob("*")):
            if p.suffix.lower() not in (".png", ".jpg", ".jpeg") or not p.is_file():
                continue
            try:
                with Image.open(p) as im:
                    if max(im.size) <= max_side:
                        continue
                    im.thumbnail((max_side, max_side))
                    if p.suffix.lower() == ".png":
                        im.save(p, optimize=True)
                    else:
                        im.save(p, quality=85, optimize=True)
            except Exception as e:  # noqa: BLE001
                notes.append(f"anh loi {p.relative_to(root)}: {e}")
    for d in sorted({p.parent for p in root.rglob("*") if p.is_file()}):
        logs = [
            p for p in d.iterdir()
            if p.is_file() and p.suffix.lower() in LOG_SUFFIXES
            and p.name not in KEEP_NAMES and p.stat().st_size > 64 * 1024
        ]
        if not logs:
            continue
        try:
            with zipfile.ZipFile(d / "logs.zip", "a", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                for p in logs:
                    z.write(p, p.name)
            for p in logs:
                p.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001
            notes.append(f"zip log loi {d}: {e}")
    limit = int(max_total_mb * 1024 * 1024)
    if _size(root) > limit:
        pdfs = sorted(
            (p for p in root.rglob("*.pdf") if p.is_file()),
            key=lambda p: p.stat().st_size, reverse=True,
        )
        for p in pdfs:
            if _size(root) <= limit:
                break
            notes.append(f"vuot {max_total_mb} MB -> xoa PDF: {p.relative_to(root)} ({p.stat().st_size} B)")
            p.unlink(missing_ok=True)
    after = _size(root)
    notes.insert(0, f"truoc {before} B -> sau {after} B (gioi han {limit} B)")
    if after > limit:
        notes.insert(1, "CANH BAO: van vuot gioi han sau khi thu gon")
    return notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--max-side", type=int, default=1200)
    ap.add_argument("--max-total-mb", type=float, default=150)
    a = ap.parse_args(argv)
    root = Path(a.root)
    if not root.is_dir():
        print(f"khong co {root}")
        return 0
    try:
        notes = slim(root, a.max_side, a.max_total_mb)
    except Exception as e:  # noqa: BLE001
        notes = [f"thu gon loi: {e}"]
    (root / "SLIM_REPORT.txt").write_text("\n".join(notes) + "\n", encoding="utf-8")
    print("\n".join(notes[:20]))
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main())
