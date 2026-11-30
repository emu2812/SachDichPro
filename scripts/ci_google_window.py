"""CI that (fix45, C10-i): cua so Google Dich BEN BI trong trinh duyet that
qua CDP - chay DUNG ma app: app.system_browser.DedicatedProfileDriver +
SystemBrowserClient (ho so RIENG trong thu muc tam, khong dung ho so that).

    python scripts/ci_google_window.py [--browser auto|edge|<duong dan exe>]
           [--navs 100] [--offline-seconds 60] [--session-net-test]

Khong can Google tra ban dich (runner CI hay bi 429/CAPTCHA): 100 lan dieu
huong + doc trang dung 1 trang http.server CUC BO (127.0.0.1). Kiem tra:
  W1  start(): mo trinh duyet moi (reattached False), co tab + cua so.
  W2  CUNG 1 tab (targetId) + CUNG tien trinh trinh duyet song qua N lan
      dieu huong + evaluate lien tiep; khong de ra tab/cua so thu hai.
  W3  mat mang gia lap (CDP Network.emulateNetworkConditions offline=true)
      ~60 s: page_verdict tren trang loi Chromium THAT tra 'network'; dieu
      huong lai moi 5 s nhu GoogleBrowserSession; tab VAN CON, is_open True;
      bat mang lai -> trang tai duoc, CUNG tab.
  W3b (--session-net-test) GoogleBrowserSession.translate THAT khi mat mang,
      15 s sau bat mang lai: khong duoc dong cua so / khong
      GoogleBrowserUnavailableError (ket qua, xac minh hoac het gio deu chap
      nhan - runner co the bi Google chan).
  W4  client.close() (= thoat app): trinh duyet VAN CHAY (PID con song,
      cong DevToolsActivePort con nghe).
  W5  DedicatedProfileDriver MOI cung ho so (= mo lai app): reattached True,
      proc None (khong chay exe lan 2), CUNG PID trinh duyet + CUNG cong,
      CUNG tab cu (tab dang o trang cuc bo 127.0.0.1 - realfix B: app nho
      tab rieng trong sachdich_target.json, dung lai BAT KE URL), chi 1 tien
      trinh trinh duyet chinh cho ho so nay.
  W6  test tu dong tab (= user dong cua so): is_open() -> False (<= 10 s),
      SystemBrowserClient.is_open() False, show() bao loi ro rang.
  W7  lan start tiep theo (= lan can Google tiep theo) mo lai cua so:
      is_open True, tab moi dieu huong duoc; W7b chi 1 tab trang.
Cuoi cung script TU dong trinh duyet (Browser.close) de buoc CI sach.
Moi kiem tra in PASS/FAIL; co FAIL -> exit 1. Khong bao gio bam/giai CAPTCHA.
Chay duoc tren Linux voi Chromium (can man hinh: xvfb-run -a).
"""

import argparse
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import google_browser as gb  # noqa: E402
from app import system_browser as sb  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    sys.stdout.flush()
    return bool(ok)


# ------------------------------------------------------------------ trang cuc bo
class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        q = self.path.split("i=", 1)[1] if "i=" in self.path else "0"
        body = f"<html><head><title>p{q}</title></head><body>trang {q}</body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def start_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


# ------------------------------------------------------------------ tien ich
def pick_browser(choice):
    if choice not in ("auto", "edge", "chrome"):
        return choice
    found = sb.detect_browsers()
    print("trinh duyet tim thay:", [(b.key, b.exe) for b in found])
    want = ["edge", "chrome"] if choice == "auto" else [choice]
    for k in want:
        for b in found:
            if b.key == k:
                return b.exe
    if choice == "auto" and found:
        return found[0].exe
    return None


def browser_pid(drv):
    try:
        infos = drv.conn.send("SystemInfo.getProcessInfo", timeout=10.0).get("processInfo", [])
        for p in infos:
            if p.get("type") == "browser":
                return int(p.get("id"))
    except Exception as exc:  # noqa
        print(f"    (SystemInfo.getProcessInfo loi: {exc})")
    return None


def pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        h = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k32.CloseHandle(ctypes.c_void_p(h))
        return code.value == 259  # STILL_ACTIVE
    try:
        with open(f"/proc/{int(pid)}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def main_browser_pids(profile_dir):
    """PID tien trinh trinh duyet CHINH (khong --type=) cua ho so nay."""
    needle = os.path.normcase(os.path.abspath(profile_dir))
    out = []
    if os.name == "nt":
        ps = (
            "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*--user-data-dir=*' } "
            "| Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
        )
        try:
            raw = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60
            ).stdout.decode("utf-8", "replace")
            rows = json.loads(raw or "[]")
            rows = [rows] if isinstance(rows, dict) else rows
        except Exception as exc:  # noqa
            print(f"    (khong liet ke duoc tien trinh: {exc})")
            return None
        for r in rows:
            cl = r.get("CommandLine") or ""
            if needle in os.path.normcase(cl) and "--type=" not in cl:
                out.append(int(r["ProcessId"]))
        return out
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                args = f.read().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        if any(
            a.startswith("--user-data-dir=") and os.path.normcase(a.split("=", 1)[1]) == needle
            for a in args
        ):
            if not any(a.startswith("--type=") for a in args) and pid_alive(int(d)):
                out.append(int(d))
    return out


def page_targets(drv):
    try:
        infos = drv.conn.send("Target.getTargets", timeout=10.0).get("targetInfos", [])
    except Exception:
        return None
    return [t.get("targetId") for t in infos if t.get("type") == "page"]


def wait_title(drv, want, timeout=15.0):
    t_end = time.time() + timeout
    while time.time() < t_end:
        if drv.evaluate_js("document.title") == want:
            return True
        time.sleep(0.05)
    return False


def set_offline(drv, offline):
    """Bat/tat mat mang gia lap cho tab cua app. Tra ten lenh da dung."""
    try:
        drv._send("Network.enable", timeout=10.0)
    except Exception:
        pass
    params = {
        "offline": bool(offline),
        "latency": 0,
        "downloadThroughput": -1,
        "uploadThroughput": -1,
    }
    try:
        drv._send("Network.emulateNetworkConditions", params, timeout=10.0)
        return "Network.emulateNetworkConditions"
    except sb.CdpError as exc:
        # Chromium moi co the bo lenh cu -> thu lenh thay the.
        print(f"    (emulateNetworkConditions loi: {exc}; thu overrideNetworkState)")
        drv._send(
            "Network.overrideNetworkState",
            {
                "offline": bool(offline),
                "latency": 0,
                "downloadThroughput": -1,
                "uploadThroughput": -1,
            },
            timeout=10.0,
        )
        return "Network.overrideNetworkState"


def kill_browser(drv_exe, profile):
    """Don dep cuoi: noi CDP (neu con) roi Browser.close; con song thi kill."""
    info = sb.read_devtools_port_file(profile)
    if info and sb.port_listening(info[0]):
        try:
            c = sb.CdpConnection(
                f"ws://127.0.0.1:{info[0]}{info[1] or '/devtools/browser'}", timeout=10.0
            )
            try:
                c.send("Browser.close", timeout=5.0)
            except Exception:
                pass
            c.close()
        except Exception:
            pass
    time.sleep(2)
    for pid in main_browser_pids(profile) or []:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
            else:
                os.kill(pid, 9)
        except Exception:
            pass


def new_client(exe, profile, seen, timeout):
    drv = sb.DedicatedProfileDriver(exe, profile_dir=profile)
    cli = sb.SystemBrowserClient(
        drv,
        label="ci",
        on_verification_needed=lambda url: seen.append(url) or True,
        timeout=timeout,
    )
    return drv, cli


# ------------------------------------------------------------------ chinh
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
    ap.add_argument("--browser", default="auto", help="auto|edge|chrome|<duong dan exe>")
    ap.add_argument("--navs", type=int, default=100)
    ap.add_argument("--offline-seconds", type=float, default=60.0)
    ap.add_argument("--session-net-test", action="store_true")
    ap.add_argument("--keep-profile", action="store_true")
    a = ap.parse_args()

    exe = pick_browser(a.browser)
    if not exe or not os.path.isfile(exe):
        check("tim thay trinh duyet Chromium", False, f"{a.browser!r} -> {exe!r}")
        return 1
    print("trinh duyet dung:", exe)
    srv, base = start_server()
    tmp = tempfile.mkdtemp(prefix="SachDich Cua so (thu) ")
    profile = os.path.join(tmp, "ho so")
    seen = []
    try:
        run_checks(a, exe, profile, base, seen)
    except Exception as exc:  # noqa
        import traceback

        traceback.print_exc()
        check("khong co ngoai le ngoai du kien", False, f"{type(exc).__name__}: {exc}")
    finally:
        kill_browser(exe, profile)
        left = main_browser_pids(profile)
        print(f"don dep: tien trinh trinh duyet con lai cua ho so thu = {left}")
        srv.shutdown()
        if not a.keep_profile:
            shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, ok in RESULTS if not ok]
    print(
        f"KET QUA: {len(RESULTS) - len(bad)}/{len(RESULTS)} PASS"
        + (f"; FAIL: {bad}" if bad else "")
    )
    return 1 if bad else 0


def run_checks(a, exe, profile, base, seen):
    # W1 ----------------------------------------------------------------
    drv1, cli1 = new_client(exe, profile, seen, 60.0)
    t0 = time.time()
    cli1.start()
    pid1 = browser_pid(drv1)
    port1 = (sb.read_devtools_port_file(profile) or (None,))[0]
    tgt1 = drv1.target_id
    check(
        "W1 mo trinh duyet moi",
        drv1.reattached is False and drv1.proc is not None and tgt1 and cli1.is_open(),
        f"{time.time() - t0:.1f} s, pid {pid1}, cong {port1}, tab {tgt1}, window {drv1.window_id}",
    )

    # W2 ----------------------------------------------------------------
    t0 = time.time()
    bad_nav = []
    for i in range(1, a.navs + 1):
        drv1.load_url(f"{base}/p?i={i}")
        if not wait_title(drv1, f"p{i}"):
            bad_nav.append(i)
        if drv1.target_id != tgt1:
            bad_nav.append(f"{i}:tab doi")
    pages = page_targets(drv1)
    check(
        f"W2 cung 1 tab song qua {a.navs} lan dieu huong + evaluate",
        not bad_nav and pages == [tgt1] and cli1.is_open() and browser_pid(drv1) == pid1,
        f"{time.time() - t0:.1f} s, loi {bad_nav[:5]}, tab trang = {pages}",
    )

    # W3 ----------------------------------------------------------------
    gurl = gb.build_google_browser_url("Hello", "en", "vi")
    params = {"sl": "en", "tl": "vi", "q": "Hello"}
    cmd = set_offline(drv1, True)
    t0 = time.time()
    verdicts = []
    still = True
    nav_err = []
    while time.time() - t0 < a.offline_seconds:
        try:
            drv1.load_url(gurl)
        except Exception as exc:  # noqa
            nav_err.append(str(exc))
        time.sleep(3.0)
        st = drv1.evaluate_js(gb._VERDICT_JS)
        if isinstance(st, dict):
            verdicts.append(gb.page_verdict(st, params)[0])
        still = still and drv1.is_open() and drv1.target_id == tgt1
        time.sleep(max(0.0, 5.0 - 3.0))
    print(
        f"    mat mang {time.time() - t0:.0f} s bang {cmd}; verdict: {sorted(set(verdicts))} x{len(verdicts)}"
    )
    check(
        "W3a page_verdict = 'network' tren trang loi Chromium that",
        verdicts and all(v == "network" for v in verdicts),
        f"{verdicts[:3]}..., loi dieu huong {nav_err[:2]}",
    )
    check(
        "W3b mat mang khong dong cua so (cung tab, is_open)", still and page_targets(drv1) == [tgt1]
    )
    set_offline(drv1, False)
    drv1.load_url(f"{base}/p?i=back")
    check(
        "W3c bat mang lai -> trang tai duoc trong CUNG tab",
        wait_title(drv1, "pback") and drv1.target_id == tgt1 and drv1.is_open(),
    )

    if a.session_net_test:
        set_offline(drv1, True)
        timer = threading.Timer(15.0, lambda: set_offline(drv1, False))
        timer.start()
        t0 = time.time()
        outcome = ""
        ok = True
        try:
            res = cli1.translate("Hello", "en", "vi", timeout=60)
            outcome = f"ket qua {res!r}"
        except gb.GoogleBrowserTimeoutError as exc:
            outcome = f"het gio ({exc}); xac minh goi {len(seen)} lan"
        except gb.GoogleBrowserUnavailableError as exc:
            ok = False
            outcome = f"GoogleBrowserUnavailableError: {exc}"
        except RuntimeError as exc:
            outcome = f"RuntimeError (chap nhan, cua so phai con): {exc}"
        timer.join()
        set_offline(drv1, False)
        check(
            "W3d GoogleBrowserSession.translate qua 15 s mat mang khong dong cua so",
            ok and drv1.is_open() and drv1.target_id == tgt1,
            f"{time.time() - t0:.1f} s, {outcome}",
        )

    # W4 ----------------------------------------------------------------
    cli1.close()
    time.sleep(3.0)
    info = sb.read_devtools_port_file(profile)
    check(
        "W4 client.close() (thoat app) KHONG dong trinh duyet",
        pid_alive(pid1) and info and info[0] == port1 and sb.port_listening(port1),
        f"pid {pid1} song={pid_alive(pid1)}, cong {info and info[0]} nghe={bool(info) and sb.port_listening(info[0])}",
    )

    # W5 ----------------------------------------------------------------
    drv2, cli2 = new_client(exe, profile, seen, 60.0)
    cli2.start()
    pid2 = browser_pid(drv2)
    port2 = (sb.read_devtools_port_file(profile) or (None,))[0]
    mains = main_browser_pids(profile)
    check(
        "W5 mo lai app -> NOI LAI trinh duyet dang chay",
        getattr(drv2, "reattached", None) is True
        and drv2.proc is None
        and pid2 == pid1
        and port2 == port1
        and drv2.target_id == tgt1
        and (mains is None or mains == [pid1]),
        f"reattached={getattr(drv2, 'reattached', None)} proc={drv2.proc} pid {pid2} vs {pid1}, "
        f"cong {port2} vs {port1}, tab {drv2.target_id} vs {tgt1}, tien trinh chinh {mains}",
    )
    drv2.load_url(f"{base}/p?i=again")
    check("W5b tab noi lai dieu khien duoc", wait_title(drv2, "pagain"))

    # W6 ----------------------------------------------------------------
    try:
        drv2.conn.send("Target.closeTarget", {"targetId": drv2.target_id}, timeout=10.0)
    except Exception as exc:  # noqa
        print(f"    (closeTarget: {exc} - trinh duyet co the da thoat cung luc)")
    t0 = time.time()
    while time.time() - t0 < 10 and drv2.is_open():
        time.sleep(0.2)
    closed_in = time.time() - t0
    show_err = ""
    try:
        cli2.show()
    except gb.GoogleBrowserUnavailableError as exc:
        show_err = str(exc)
    except Exception as exc:  # noqa
        show_err = f"{type(exc).__name__}: {exc}"
    check(
        "W6 user dong cua so -> is_open() False",
        not drv2.is_open() and not cli2.is_open() and bool(show_err),
        f"sau {closed_in:.1f} s; show() -> {show_err!r}",
    )
    browser_left = pid_alive(pid1)
    print(f"    sau khi dong tab cuoi: trinh duyet pid {pid1} con song = {browser_left}")
    cli2.close()

    # W7 ----------------------------------------------------------------
    drv3, cli3 = new_client(exe, profile, seen, 60.0)
    cli3.start()
    drv3.load_url(f"{base}/p?i=reopen")
    ok3 = wait_title(drv3, "preopen")
    check(
        "W7 lan can Google tiep theo -> mo lai cua so",
        ok3 and cli3.is_open() and drv3.target_id,
        f"reattached={drv3.reattached} pid {browser_pid(drv3)} tab {drv3.target_id} "
        f"tab trang {page_targets(drv3)}",
    )
    # realfix B (realpc W5 tren Chrome 158 that: W5 tao tab MOI -> W7 thay 2
    # tab trang). App chi duoc co DUNG 1 tab cua minh trong ho so rieng.
    _pages7 = page_targets(drv3) or []
    check(
        "W7b chi 1 tab trang trong ho so rieng (khong tab thu 2 sau khi mo lai app)",
        len(_pages7) == 1 and _pages7[0] == drv3.target_id,
        f"tab trang {_pages7} vs tab app {drv3.target_id}",
    )
    cli3.close()


if __name__ == "__main__":
    sys.exit(main())
