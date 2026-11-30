"""Workflow publish-models: chia asset > 1,9 GB thanh phan < 2e9 B + manifest
ghim SHA-256 (N6: dung luong khong bao gio gioi han chat luong).

    python scripts/split_asset.py <file> <out_dir> [--part-size N] [--name ASSET]

In ra JSON {name,size,sha256,parts}. Ghep lai phia app: app.asset_parts.assemble*.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.asset_parts import _main  # noqa: E402

if __name__ == "__main__":
    sys.exit(_main(["split"] + sys.argv[1:]))
