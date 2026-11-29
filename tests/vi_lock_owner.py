"""Tien trinh 'app thu nhat' cho tests/test_vi_backoff_lock.py (khong phai test).

python tests/vi_lock_owner.py <mode> <profile_dir>
  lock          : chi lay ProfileLock, in LOCKED, cho stdin dong (hoac bi kill)
  lock_exit     : lay khoa, in LOCKED, thoat NGAY khong close (OS phai tu nha)
  driver        : DedicatedProfileDriver + popen gia (FakeCdpServer ghi
                  DevToolsActivePort) -> start client, in READY <target>, cho stdin
  driver_slow   : lay khoa, cho 2 s roi moi 'mo trinh duyet' (FakeCdpServer),
                  in READY, cho stdin
  lock_then_quit: lay khoa, KHONG mo trinh duyet, giu 2 s roi thoat binh thuong
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from fake_cdp import FakeCdpServer  # noqa: E402

from app import system_browser as SB  # noqa: E402
from app.profile_lock import ProfileLock  # noqa: E402


class _P:
    def poll(self):
        return None


def main():
    mode, prof = sys.argv[1], sys.argv[2]
    if mode in ("lock", "lock_exit", "lock_then_quit"):
        lock = ProfileLock(prof)
        print("LOCKED", os.getpid(), flush=True)
        if mode == "lock_exit":
            os._exit(0)
        if mode == "lock_then_quit":
            time.sleep(2.0)
            lock.close()
            return 0
        sys.stdin.read()
        return 0
    if mode in ("driver", "driver_slow"):
        launched = []

        def _popen(args, **kw):
            launched.append(args)
            if mode == "driver_slow":
                time.sleep(2.0)
            FakeCdpServer(mode="ok", user_data_dir=prof).start()
            return _P()

        drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=_popen)
        cli = SB.SystemBrowserClient(drv, label="Fake Chrome")
        cli.start()
        print("READY", drv.target_id, len(launched), flush=True)
        sys.stdin.read()
        cli.close()
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
