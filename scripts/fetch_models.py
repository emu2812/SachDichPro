"""Tai mo hinh dich offline bang CHINH bo tai cua app (app/model_store.py):
nguon cong khai, ghim SHA-256, tai tiep khi dut, cai nguyen tu.

N5 (v1.6.7): mo hinh KHONG dong goi trong exe nua. Script nay dung cho CI
(test + smoke test exe voi SACHDICH_OFFLINE_MODELS=<dest>) va kiem thu tay.

Chay:  python scripts/fetch_models.py --dest <thu_muc> vinai_en_vi vinai_vi_en [m2m100 ...]
       python scripts/fetch_models.py --list
Exit 0 = moi goi da co/tai xong + kiem SHA-256 day du; 1 = loi (in ly do).
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import model_store as ms  # noqa: E402
from app import offline_mt as om  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "offline_models"))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(argv)
    dest = os.path.abspath(a.dest)
    os.makedirs(dest, exist_ok=True)
    om.user_models_dir = lambda: dest  # ghi vao --dest
    om._bundle_dirs = lambda: []
    ms._legacy_dirs = lambda: []
    if a.list:
        for p in ms.list_pairs():
            print(f"{p['id']:14} {p['status']:10} {p['size_bytes']:>12,}  {p['name']}")
        return 0
    bad = 0
    for pid in a.ids:
        last = [0.0]

        def prog(done, total, _pid=pid):
            if time.time() - last[0] > 15:
                last[0] = time.time()
                print(f"  {_pid}: {done // 1_000_000}/{total // 1_000_000} MB", flush=True)

        t = time.time()
        try:
            path = ms.download(pid, prog)
            ok, probs = ms.verify(pid)
            if not ok:
                raise RuntimeError("; ".join(probs))
            print(f"OK {pid}: {path} ({round(time.time() - t, 1)} s, SHA-256 dat)", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"LOI {pid}: {type(e).__name__}: {e}", flush=True)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
