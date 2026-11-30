"""Tai mo hinh offline chat luong cao M2M100 1.2B bang CHINH ma tai cua app
(app/offline_mt.download_m2m: commit ghim, kich thuoc + SHA-256 tung file,
tai tiep khi dut). Dung cho CI (khong dong goi vao exe) va kiem thu tay.

Chay:  python scripts/fetch_m2m.py --dest <thu_muc>
       -> <thu_muc>/m2m100_1.2b/ ; dat SACHDICH_OFFLINE_MODELS=<thu_muc>
Exit 0 khi da co/tai xong va kiem du; 1 khi loi (in ly do).
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import offline_mt as om  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True)
    a = ap.parse_args()
    dest = os.path.abspath(a.dest)
    os.makedirs(dest, exist_ok=True)
    om.user_models_dir = lambda: dest  # ghi vao --dest thay vi canh settings.json
    os.environ["SACHDICH_OFFLINE_MODELS"] = dest
    last = [0.0]

    def hook(pair, got, total):
        if total > 0 and time.time() - last[0] > 15:
            last[0] = time.time()
            print(f"  {pair}: {got // 1_000_000}/{total // 1_000_000} MB", flush=True)

    om.progress_hook = hook
    t = time.time()
    try:
        path = om.download_m2m()
    except Exception as e:  # noqa: BLE001
        print(f"LOI tai M2M100: {e}")
        return 1
    print(f"M2M100 san sang: {path} ({round(time.time() - t, 1)} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
