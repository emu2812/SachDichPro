"""CI that: Google Dich trong Microsoft Edge co san tren windows-latest
(fix44, v1.6.7) - CHAN PHAT HANH cho backend "trinh duyet cua may".

    python scripts/ci_edge_cdp.py [--timeout 60]

Lam dung nhu app: system_browser.detect_browsers() (registry that) ->
DedicatedProfileDriver(Edge) voi ho so RIENG trong thu muc tam (KHONG dung
ho so that) + --remote-debugging-port 127.0.0.1 -> mo translate.google.com
-> doc ket qua 'Hello' en->vi qua CDP. DAT khi:
  - tim thay Edge qua registry;
  - CDP noi duoc, trang tai duoc;
  - doc duoc ban dich KHAC rong, HOAC trang chan/CAPTCHA cua Google duoc
    NHAN RA (callback xac minh duoc goi) - runner CI hay bi Google 429;
  - fix45: client.close() (= thoat app) CHI ngat CDP, trinh duyet van mo
    (user quyet dinh 2026-11-24) -> script TU dong Edge cua ho so tam bang
    Browser.close de buoc CI sach. Kiem tra cua so ben bi day du: xem
    scripts/ci_google_window.py.
Khong bao gio bam/giai CAPTCHA.
"""

import argparse
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import system_browser as sb  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError  # noqa: E402


def _utf8_console():
    """fix45: runner Windows (en-US) co stdout = cp1252 -> in chu Viet (loi
    provider, 'Cua so ... da bi dong') se UnicodeEncodeError lam script chet.
    Chi doi stdout/stderr cua SCRIPT nay, khong doi moi truong cua exe (exe
    van chay voi cp1252 nhu may user)."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass


def main():
    _utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=float, default=60.0)
    a = ap.parse_args()
    browsers = sb.detect_browsers()
    print("trinh duyet tim thay:", [(b.key, b.name, b.exe) for b in browsers])
    print("mac dinh:", sb.detect_default_browser())
    edge = [b for b in browsers if b.key == "edge"]
    if not edge:
        print("[FAIL] khong tim thay Edge qua registry")
        return 1
    prof = tempfile.mkdtemp(prefix="SachDich CDP (thu) ")
    seen = []
    cli = sb.SystemBrowserClient(
        sb.DedicatedProfileDriver(edge[0].exe, profile_dir=os.path.join(prof, "edge")),
        label=edge[0].name,
        on_verification_needed=lambda url: seen.append(url) or True,
        timeout=a.timeout,
    )
    t0 = time.time()
    ok = False
    try:
        cli.start()
        print(f"CDP noi duoc sau {time.time() - t0:.1f} s")
        try:
            out = cli.translate("Hello", "en", "vi", timeout=a.timeout)
            print(f"ket qua: {out!r}")
            ok = bool(out and out.strip() and out.strip().lower() != "hello")
            if not ok:
                print("[FAIL] ket qua rong / y nguyen")
        except GoogleBrowserTimeoutError:
            ok = bool(seen)
            print(
                "Google chan/CAPTCHA -> "
                + ("DA NHAN RA (callback xac minh duoc goi)" if seen else "KHONG nhan ra")
            )
    except Exception as e:  # noqa
        print(f"[FAIL] {type(e).__name__}: {e}")
    finally:
        cli.close()
        # fix45: close() khong con dong trinh duyet -> tu dong (don dep CI).
        info = sb.read_devtools_port_file(os.path.join(prof, "edge"))
        if info and sb.port_listening(info[0]):
            try:
                c = sb.CdpConnection(f"ws://127.0.0.1:{info[0]}{info[1] or '/devtools/browser'}")
                try:
                    c.send("Browser.close", timeout=5.0)
                except Exception:  # noqa
                    pass
                c.close()
            except Exception as e:  # noqa
                print(f"(don dep Edge: {e})")
    time.sleep(2)
    print("[OK]" if ok else "[FAIL]", f"Edge CDP ({time.time() - t0:.1f} s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
