"""wintest H8: nguoi dung ban ZIP DA PHAT HANH (v1.6.5/v1.6.6) KHONG BAO GIO mat
du lieu khi v1.6.7 ra mat - chung minh bang CHINH code cap nhat cua ban cu, tren
Windows that - va Setup.exe nhap du lieu tu thu muc ZIP cu / cai de len / go
cai dat giu du lieu.

  python wintest/upgrade_probe.py --old-zip old\\SachDichPro-Windows.zip \\
      --old-src old_src --new-zip SachDichPro-Windows-portable.zip \\
      --new-sha SachDichPro-Windows-portable.zip.sha256 [--new-setup SachDichPro-Setup.exe] \\
      --out wintest_out\\upgrade [--new-version 1.6.7] [--old-version 1.6.5]
  (--old-zip = asset TEN CU cua tag cu; ban moi phat hanh ten moi.)

Quyet dinh H8: v1.6.7+ phat hanh ZIP ten "SachDichPro-Windows-portable.zip",
KHONG con asset "SachDichPro-Windows.zip". Updater cu chi tim ten cu.

Cach lam (khong bam GUI nao):
 1. Giai nen ZIP cu vao "%RUNNER_TEMP%\\Tai ve (co dau)\\SachDichPro-Windows (5)\\",
    gieo du lieu co gia tri danh dau (settings.json, translate_cache.db, vocab.db,
    provider_cooldown.json, projects\\, exports\\, sachdich.log, offline_models\\);
    bam SHA-256 MOI file trong thu muc (exe + _internal + du lieu).
 2. May chu gia "releases/latest" tren 127.0.0.1 phuc vu DUNG danh sach asset that
    cua v1.6.7 (portable + .sha256, Setup + .sha256), dat SACHDICHPRO_UPDATE_API
    (code cu khong co bien nay -> va RELEASES_API trong tien trinh driver).
 3. Driver nap app.update CUA BAN CU, goi dung chuoi GUI cu: latest_release() ->
    (bam pill) stage_update(release, install). Mong doi: tag moi thay duoc, url ""
    -> stage_update raise -> thu muc cai GIONG HET tung byte, khong .old, khong
    payload .update, khong tai gi. Windows: lam lai khi exe CU dang chay (GUI that):
    exe khong bi tat, exe + du lieu nguyen ven sau khi dong.
 4. Rui ro ton dong (canh bao): ban staged CU (vd v1.6.5 da tai san v1.6.6) van duoc
    GUI cu moi cai (update_state cu KHONG hoi server khi da co staging -> server khong
    chan duoc). Bao ve (5s): Setup v1.6.7 doi ten <X>.update -> <X>.update.disabled-by-setup
    (khong xoa) -> code cu khong con moi cai; Setup chep du lieu tu <X>.old (updater cu
    doi cho do dang) khong ghi de du lieu dang co.
 5. --new-setup: Setup im lang /CURRENTUSER /DIR co dau /IMPORTFROM=<thu muc ZIP cu
    that o buoc 1> -> du lieu nhap du + ban cu nguyen tung byte -> gieo -> Setup DE
    LEN -> giu du lieu -> go im lang -> du lieu con, chuong trinh het.

Exit: 0 = moi kiem tra dat; 1 = co kiem tra THAT SU sai (in ro VI SAO);
2 = sai tham so / thieu dau vao. --local-selftest: chay phan khong phu thuoc
Windows (may chu gia + code cap nhat cu that, ZIP gia) tren Linux.
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

IS_WIN = sys.platform == "win32"
APP_EXE = "SachDichPro.exe"
INNO_APP_ID = "{02A604E6-1AE8-4197-B27E-C64E50503B2E}"  # installer/SachDichPro.iss AppId
UNINST_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{INNO_APP_ID}_is1"
DEFAULT_PARENT = "Tải về"
DEFAULT_FOLDER = "SachDichPro-Windows (5)"
SETUP_PARENT = "Cài đặt thử (H8)"
# H8: ten asset. Ban cu (v1.6.5/v1.6.6) chi tim LEGACY_ASSET; tu v1.6.7 ZIP
# portable phat hanh duoi NEW_PORTABLE_ASSET va KHONG con LEGACY_ASSET.
LEGACY_ASSET = "SachDichPro-Windows.zip"
NEW_PORTABLE_ASSET = "SachDichPro-Windows-portable.zip"
SETUP_ASSET = "SachDichPro-Setup.exe"

try:  # co trong moi truong wintest (run_stage.py dung); khong co thi lui ve taskkill
    import psutil  # type: ignore
except Exception:  # noqa: BLE001
    psutil = None


# ============================================================ ghi nhan ket qua
class Recorder:
    def __init__(self, out: Path):
        self.out = out
        out.mkdir(parents=True, exist_ok=True)
        self.log_path = out / "upgrade.log"
        self.log_path.write_text("", encoding="utf-8")
        self.t0 = time.time()
        self.steps: list[dict] = []
        self.checks: list[dict] = []
        self.facts: dict = {}

    def log(self, msg: str) -> None:
        line = f"[{time.time() - self.t0:8.1f}s] {msg}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def step(self, name: str):
        rec = self

        class _S:
            def __enter__(self_inner):
                self_inner.t = time.time()
                rec.log(f"== BUOC {name}")
                return self_inner

            def __exit__(self_inner, et, ev, tb):
                dt = round(time.time() - self_inner.t, 2)
                ok = et is None
                rec.steps.append({"step": name, "seconds": dt, "ok": ok,
                                  "error": None if ok else f"{et.__name__}: {ev}"})
                rec.log(f"   {name}: {'xong' if ok else 'LOI ' + repr(ev)} ({dt}s)")
                return False

        return _S()

    def check(self, cid: str, ok: bool, why: str, severity: str = "fail") -> bool:
        """severity: fail (sai -> exit 1) | warn (ghi nhan, khong chan)."""
        status = "OK" if ok else ("WARN" if severity == "warn" else "FAIL")
        self.checks.append({"id": cid, "status": status, "detail": why})
        self.log(f"   [{status}] {cid}: {why}")
        return ok

    def failed(self) -> list:
        return [c for c in self.checks if c["status"] == "FAIL"]

    def dump(self) -> None:
        data = {
            "probe": "H8 upgrade_probe",
            "total_seconds": round(time.time() - self.t0, 1),
            "result": "FAIL" if self.failed() else "PASS",
            "facts": self.facts,
            "steps": self.steps,
            "checks": self.checks,
        }
        (self.out / "upgrade.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class Abort(Exception):
    """Loi lam cac buoc sau vo nghia (van ghi JSON, exit 1)."""


# ============================================================ tien ich
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_zip_member(zpath: Path, member: str) -> str | None:
    with zipfile.ZipFile(zpath) as z:
        names = {n.replace("\\", "/"): n for n in z.namelist()}
        real = names.get(member)
        if real is None:
            return None
        h = hashlib.sha256()
        with z.open(real) as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()


def read_version_from_source(src: Path) -> str | None:
    cfg = src / "app" / "config.py"
    try:
        m = re.search(r'(?m)^VERSION\s*=\s*"([^"]+)"', cfg.read_text(encoding="utf-8-sig"))
    except OSError:
        return None
    return m.group(1) if m else None


def analyse_old_updater(src: Path) -> dict:
    """Doc TINH app/update.py cua ban cu: ten asset, co bien API, co chuyen du
    lieu nguoi dung sang ban moi, co kiem SHA-256, co launch_updater(process_id)."""
    path = src / "app" / "update.py"
    text = path.read_text(encoding="utf-8-sig")
    m = re.search(r'(?m)^WINDOWS_ASSET\s*=\s*"([^"]+)"', text)
    swap = text.split("UPDATER_SCRIPT", 1)[1] if "UPDATER_SCRIPT" in text else ""
    swap_body = swap.split('"""', 2)[1] if swap.count('"""') >= 2 else swap
    return {
        "update_py": str(path),
        "windows_asset": m.group(1) if m else None,
        "has_api_env_var": "SACHDICHPRO_UPDATE_API" in text,
        "swap_carries_user_data": "carryFailed" in swap_body or "Get-ChildItem -LiteralPath $Backup" in swap_body,
        "verifies_sha256": "sha256" in text.lower() and "_expected_sha256" in text,
        "launch_updater_has_process_id": bool(re.search(r"def launch_updater\([^)]*process_id", text)),
        "helper_deletes_backup_after_swap": "Remove-Item -LiteralPath $Backup -Recurse" in swap_body,
    }


def find_payload_root(extract: Path) -> tuple[Path, bool]:
    """ZIP top-level (A-28) hoac boc 1 lop thu muc (ZIP rat cu)."""
    if (extract / APP_EXE).is_file():
        return extract, False
    subs = [p for p in extract.iterdir() if p.is_dir()]
    if len(subs) == 1 and (subs[0] / APP_EXE).is_file():
        return subs[0], True
    raise Abort(f"ZIP cu khong co {APP_EXE} o goc hay trong 1 thu muc con")


# ------------------------------------------------------------ du lieu nguoi dung
def seed_user_data(folder: Path, marker: str) -> dict:
    """Gieo du lieu that (dinh dang app dung) + gia tri danh dau. Tra ve
    ban mo ta de kiem lai."""
    folder.mkdir(parents=True, exist_ok=True)
    settings = {"ui_lang": "vi", "wintest_marker": marker, "wintest_note": "Dữ liệu người dùng H8"}
    (folder / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    # provider -> epoch het han (dinh dang ProviderCooldown). Ten provider gia
    # nam 2100: app nap lai van giu (v > now) ma khong chan provider that nao.
    (folder / "provider_cooldown.json").write_text(
        json.dumps({f"wintest_{marker[:8]}": 4102444800.0}), encoding="utf-8")
    for name in ("translate_cache.db", "vocab.db"):
        db = folder / name
        db.unlink(missing_ok=True)
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE wintest_marker (v TEXT)")
        con.execute("INSERT INTO wintest_marker VALUES (?)", (f"{name}:{marker}",))
        con.commit()
        con.close()
    (folder / "projects" / "Sách y khoa").mkdir(parents=True, exist_ok=True)
    (folder / "projects" / "Sách y khoa" / "note.txt").write_text(f"dự án {marker}", encoding="utf-8")
    (folder / "exports").mkdir(exist_ok=True)
    (folder / "exports" / "ban_dich.txt").write_text(f"bản dịch {marker}", encoding="utf-8")
    return {"marker": marker, "bytes": {
        "projects/Sách y khoa/note.txt": sha256_file(folder / "projects" / "Sách y khoa" / "note.txt"),
        "exports/ban_dich.txt": sha256_file(folder / "exports" / "ban_dich.txt"),
    }}


def verify_user_data(rec: Recorder, folder: Path, seed: dict, tag: str,
                     items=("settings", "cooldown", "tm", "vocab", "projects", "exports")) -> bool:
    marker = seed["marker"]
    ok_all = True

    def _c(cid, ok, why):
        nonlocal ok_all
        ok_all &= rec.check(f"{tag}.{cid}", ok, why)

    if "settings" in items:
        p = folder / "settings.json"
        try:
            val = json.loads(p.read_text(encoding="utf-8-sig")).get("wintest_marker")
            _c("settings.json", val == marker, f"wintest_marker={val!r} (can {marker!r}) tai {p}")
        except (OSError, ValueError) as e:
            _c("settings.json", False, f"mat/hong {p}: {e}")
    if "cooldown" in items:
        p = folder / "provider_cooldown.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            key = f"wintest_{marker[:8]}"
            _c("provider_cooldown.json", key in data, f"khoa {key} {'con' if key in data else 'MAT'} trong {p}")
        except (OSError, ValueError) as e:
            _c("provider_cooldown.json", False, f"mat/hong {p}: {e}")
    for item, name in (("tm", "translate_cache.db"), ("vocab", "vocab.db")):
        if item not in items:
            continue
        p = folder / name
        if not p.is_file():
            _c(name, False, f"MAT file {p}")
            continue
        try:
            con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
            rows = [r[0] for r in con.execute("SELECT v FROM wintest_marker")]
            con.close()
            _c(name, f"{name}:{marker}" in rows, f"hang danh dau {'con' if rows else 'MAT'} trong {p}")
        except sqlite3.Error as e:
            _c(name, False, f"khong doc duoc bang danh dau trong {p}: {e}")
    for item, rel in (("projects", "projects/Sách y khoa/note.txt"), ("exports", "exports/ban_dich.txt")):
        if item not in items:
            continue
        p = folder / rel
        got = sha256_file(p) if p.is_file() else None
        _c(rel, got == seed["bytes"][rel], f"{'giong het' if got == seed['bytes'][rel] else 'MAT/KHAC'} {p}")
    return ok_all


# ============================================================ may chu release gia
class FakeReleaseServer:
    def __init__(self, tag: str, files: dict[str, Path]):
        self.tag = tag
        self.files = files
        self.requests: list[dict] = []
        srv_self = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):  # khong in ra stderr
                pass

            def do_GET(self):
                t = time.time()
                if self.path.rstrip("/").endswith("/releases/latest"):
                    body = json.dumps(srv_self.release_json()).encode()
                    self._send(200, body, "application/json")
                    srv_self._note(self.path, 200, len(body), t)
                    return
                name = self.path.rsplit("/", 1)[-1]
                f = srv_self.files.get(name)
                if f is None or not self.path.startswith("/dl/"):
                    self._send(404, b"not found", "text/plain")
                    srv_self._note(self.path, 404, 0, t)
                    return
                size = f.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                sent = 0
                try:
                    with open(f, "rb") as fh:
                        for chunk in iter(lambda: fh.read(1 << 20), b""):
                            self.wfile.write(chunk)
                            sent += len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                srv_self._note(self.path, 200, sent, t)

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.httpd = S(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def _note(self, path, code, nbytes, t):
        self.requests.append({"path": path, "status": code, "bytes": nbytes,
                              "seconds": round(time.time() - t, 2)})

    @property
    def api(self) -> str:
        return f"http://127.0.0.1:{self.port}/repos/emu2812/SachDichPro/releases/latest"

    def release_json(self) -> dict:
        # Hinh dang that cua GitHub REST /releases/latest (cac truong code doc).
        return {
            "tag_name": self.tag,
            "name": f"SachDich Pro {self.tag}",
            "draft": False,
            "prerelease": False,
            "html_url": "https://github.com/emu2812/SachDichPro/releases/latest",
            "assets": [
                {"name": n, "size": p.stat().st_size, "state": "uploaded",
                 "content_type": "application/octet-stream",
                 "browser_download_url": f"http://127.0.0.1:{self.port}/dl/{n}"}
                for n, p in self.files.items()
            ],
        }

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


# ============================================================ driver = code cap nhat CU
DRIVER = r'''
import json, os, sys, time, traceback
from pathlib import Path
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
res = {"phase": a["--phase"]}
def done(code):
    Path(a["--result"]).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(code)
try:
    sys.path.insert(0, a["--old-src"])
    try:
        import requests  # noqa: F401  (latest_release cu nuot moi loi -> phai kiem truoc)
    except Exception as e:
        res["error"] = f"thieu thu vien requests trong Python chay driver: {e}"
        done(3)
    import app.update as U
    res["module_file"] = U.__file__
    res["app_version_in_module"] = U.APP_VERSION
    if not hasattr(U, "API_ENV_VAR"):
        U.RELEASES_API = a["--api"]          # code cu khong co bien moi truong
        res["api_redirect"] = "monkeypatch RELEASES_API (old code has no API_ENV_VAR)"
    else:
        res["api_redirect"] = "env " + U.API_ENV_VAR
    install = Path(a["--install"])
    if a["--phase"] == "stage":
        t = time.time()
        rel = U.latest_release(a["--current"])
        res["latest_release_seconds"] = round(time.time() - t, 2)
        res["release"] = None if rel is None else {"tag": rel.tag, "url": rel.url, "size": rel.size}
        res["windows_asset"] = U.WINDOWS_ASSET
        if rel is None:
            res["error"] = "latest_release() cua ban cu tra None (khong thay ban moi hon / loi mang bi nuot)"
            done(4)
        if not rel.url:
            res["error"] = f"ban cu KHONG tim thay asset {U.WINDOWS_ASSET!r} trong release {rel.tag}"
            done(5)
        if hasattr(U, "can_self_update"):
            res["can_self_update"] = U.can_self_update(install)
        if hasattr(U, "has_room_for"):
            res["has_room_for"] = U.has_room_for(rel.size, install.parent)
        t = time.time()
        payload = U.stage_update(rel, install)
        res["stage_seconds"] = round(time.time() - t, 2)
        res["staged_payload"] = str(payload)
        res["staged_version"] = U.staged_version(install)
        res["staging_dir"] = str(U.staging_directory(install))
        done(0)
    if a["--phase"] == "refuse":
        # Dung chuoi GUI cu: update_state -> pill "co ban moi" -> bam ->
        # _download_update_bg: latest_release() -> stage_update(release, install).
        res["windows_asset"] = U.WINDOWS_ASSET
        res["staged_version_before"] = U.staged_version(install)
        rel = U.latest_release(a["--current"])
        res["release"] = None if rel is None else {"tag": rel.tag, "url": rel.url, "size": rel.size}
        if rel is None:
            res["error"] = "latest_release() cua ban cu tra None (khong thay tag moi / loi mang bi nuot)"
            done(4)
        if rel.url:
            res["error"] = f"NGUY HIEM: ban cu TIM THAY asset {U.WINDOWS_ASSET!r} -> se tu cai: {rel.url}"
            done(6)
        try:
            U.stage_update(rel, install)
            res["stage_error"] = None
        except Exception as e:  # noqa: BLE001 - GUI cu cung bat moi loi -> update_error
            res["stage_error"] = f"{type(e).__name__}: {e}"
        res["staged_version_after"] = U.staged_version(install)
        if not res["stage_error"]:
            res["error"] = "stage_update cu KHONG raise voi url rong"
            done(7)
        done(0)
    if a["--phase"] == "state":
        # update_state() THAT cua ban cu (ham GUI cu goi luc khoi dong). Gia lap
        # "dang chay tu exe dong goi o thu muc nay": install_directory/can_self_update.
        res["staged_version"] = U.staged_version(install)
        U.install_directory = lambda: install
        U.can_self_update = lambda *_a, **_k: True
        res["update_state"] = U.update_state(a["--current"])
        done(0)
    if a["--phase"] == "launch":
        res["log_path"] = str(U.log_path())
        U.launch_updater(install, int(a["--pid"]))
        res["launched"] = True
        done(0)
except SystemExit:
    raise
except BaseException as e:
    res["error"] = f"{type(e).__name__}: {e}"
    res["traceback"] = traceback.format_exc()
    done(1)
'''


def run_driver(rec: Recorder, phase: str, old_src: Path, install: Path, api: str,
               current: str, pid: int = 0, timeout: int = 900) -> dict:
    drv = rec.out / "old_updater_driver.py"
    drv.write_text(DRIVER, encoding="utf-8")
    result = rec.out / f"driver_{phase}.json"
    result.unlink(missing_ok=True)
    env = dict(os.environ)
    env["SACHDICHPRO_UPDATE_API"] = api
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)  # khong de goi app MOI chen vao
    cmd = [sys.executable, "-I", str(drv), "--phase", phase, "--old-src", str(old_src),
           "--install", str(install), "--api", api, "--current", current,
           "--pid", str(pid), "--result", str(result)]
    logf = rec.out / f"driver_{phase}.log"
    with open(logf, "w", encoding="utf-8") as fh:
        try:
            p = subprocess.run(cmd, check=False, cwd=str(rec.out), env=env, stdout=fh, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, timeout=timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = None
    data = {}
    if result.is_file():
        data = json.loads(result.read_text(encoding="utf-8"))
    data["rc"] = rc
    if rc is None:
        data.setdefault("error", f"driver {phase} treo qua {timeout}s")
    if rc != 0 and "error" not in data:
        data["error"] = f"driver {phase} exit {rc}: " + logf.read_text(encoding="utf-8", errors="replace")[-1500:]
    return data


# ============================================================ tien trinh (Windows)
def procs_under(*folders: Path) -> list:
    if psutil is None:
        return []
    roots = [str(f.resolve()).lower().rstrip("\\/") for f in folders if f]
    hits = []
    for p in psutil.process_iter(["pid", "exe", "name"]):
        exe = str((p.info or {}).get("exe") or "").lower()
        if exe and any(exe.startswith((r + os.sep, r + "/")) for r in roots):
            hits.append(p)
    return hits


def kill_under(rec: Recorder, *folders: Path) -> list:
    killed = []
    if psutil is not None:
        for p in procs_under(*folders):
            try:
                p.kill()
                killed.append(p.pid)
            except Exception as e:  # noqa: BLE001 - vua thoat / khong quyen
                rec.log(f"   khong kill duoc pid {p.pid}: {e}")
    elif IS_WIN:
        subprocess.run(["taskkill", "/F", "/T", "/IM", APP_EXE], check=False, capture_output=True)
        killed.append("taskkill /IM")
    if killed:
        rec.log(f"   don tien trinh con sot: {killed}")
        time.sleep(2)
    return killed


def close_gracefully(rec: Recorder, pid: int, wait: int = 25) -> str:
    """Giong user dong cua so: WM_CLOSE (taskkill khong /F); het han moi ep."""
    if not IS_WIN:
        return "skip"
    subprocess.run(["taskkill", "/PID", str(pid)], check=False, capture_output=True)
    if wait_pid_gone(pid, wait):
        return "WM_CLOSE"
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], check=False, capture_output=True)
    wait_pid_gone(pid, 15)
    return f"forced (WM_CLOSE khong dong duoc trong {wait}s)"


def pid_alive(pid: int) -> bool:
    try:
        if psutil is not None:
            return psutil.pid_exists(pid) and psutil.Process(pid).status() != "zombie"
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                             check=False, capture_output=True, text=True).stdout
        return str(pid) in out
    except Exception:  # noqa: BLE001 - tien trinh vua thoat giua 2 lenh
        return False


def wait_pid_gone(pid: int, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            if not pid_alive(pid):
                return True
        except Exception:  # noqa: BLE001
            return True
        time.sleep(0.5)
    return not pid_alive(pid)


def wait_file(path: Path, seconds: float, proc: subprocess.Popen | None = None) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if path.is_file():
            return True
        if proc is not None and proc.poll() is not None:
            return path.is_file()
        time.sleep(1)
    return path.is_file()


def paths_json(rec: Recorder, exe: Path, tag: str, timeout: int = 180) -> dict | None:
    out = rec.out / f"paths_{tag}.json"
    out.unlink(missing_ok=True)
    try:
        p = subprocess.run([str(exe), "--paths-json", str(out)], check=False, timeout=timeout,
                           capture_output=True, cwd=str(exe.parent))
    except subprocess.TimeoutExpired:
        rec.log(f"   {exe} --paths-json treo qua {timeout}s")
        kill_under(rec, exe.parent)
        return None
    if not out.is_file():
        rec.log(f"   {exe} --paths-json exit {p.returncode}, khong ghi {out}")
        return None
    data = json.loads(out.read_text(encoding="utf-8"))
    rec.log(f"   paths[{tag}] = {data}")
    return data


def read_new_log(path: Path, offset: int) -> str:
    try:
        with open(path, "rb") as fh:
            fh.seek(offset)
            return fh.read().decode("utf-8-sig", errors="replace")
    except OSError:
        return ""


def same_dir(a, b) -> bool:
    return os.path.normcase(os.path.abspath(str(a))).rstrip("\\/") == os.path.normcase(
        os.path.abspath(str(b))).rstrip("\\/")


# ============================================================ phan 1-4: updater cu PHAI tu choi
# H8 (quyet dinh v1.6.7): ZIP portable phat hanh duoi TEN MOI
# NEW_PORTABLE_ASSET, KHONG con asset LEGACY_ASSET. Updater cu (v1.6.5 xoa ca
# thu muc .old sau khi doi = mat du lieu; v1.6.6 chuyen du lieu nhung van rui
# ro) chi tim dung LEGACY_ASSET -> latest_release() tra url "" -> bam pill ->
# stage_update() raise -> KHONG doi gi. Probe chung minh dieu do bang CHINH
# code cu + may chu gia phuc vu DUNG danh sach asset that cua v1.6.7.

def new_asset_names(repo: Path | None = None) -> dict:
    """Ten asset cua ban MOI: doc tu app/update.py cua repo moi (cwd) neu co,
    doi chieu voi hang so trong probe."""
    out = {"portable": NEW_PORTABLE_ASSET, "setup": SETUP_ASSET, "source": "probe constants"}
    p = (repo or Path.cwd()) / "app" / "update.py"
    try:
        text = p.read_text(encoding="utf-8-sig")
    except OSError:
        return out
    m1 = re.search(r'(?m)^WINDOWS_ASSET\s*=\s*"([^"]+)"', text)
    m2 = re.search(r'(?m)^SETUP_ASSET\s*=\s*"([^"]+)"', text)
    out.update({"source": str(p), "repo_portable": m1.group(1) if m1 else None,
                "repo_setup": m2.group(1) if m2 else None})
    return out


def seed_extra_data(folder: Path, marker: str) -> None:
    """Them du lieu ban cu that su co canh exe: log, mo hinh offline da tai."""
    (folder / "sachdich.log").write_text(f"log {marker}\n", encoding="utf-8")
    om = folder / "offline_models" / "en-vi"
    om.mkdir(parents=True, exist_ok=True)
    (om / "wintest_model.bin").write_bytes(marker.encode() + os.urandom(4096))


def tree_snapshot(folder: Path) -> dict:
    """rel_path -> sha256 cua MOI file (ca exe, _internal, du lieu)."""
    snap = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            snap[p.relative_to(folder).as_posix()] = sha256_file(p)
    return snap


def snapshot_diff(a: dict, b: dict) -> dict:
    return {
        "missing": sorted(set(a) - set(b)),
        "added": sorted(set(b) - set(a)),
        "changed": sorted(k for k in set(a) & set(b) if a[k] != b[k]),
    }


# ------------------------------------------------------------ H8: Setup vs staging cu / .old
# BAN SAO bang Python cua logic [Code] trong installer/SachDichPro.iss (DisarmStaleStaging,
# ResolvePortable, DoImport/ImportBackup) - chi de tu kiem tren Linux voi code cap nhat CU
# that; tren Windows buoc 5b chay Setup.exe THAT. check_iss_tokens() bat lech ten.
ISS_DISABLED_SUFFIX = ".disabled-by-setup"
ISS_RECOVERED_DIR = "recovered-from-old"
STAGED_MARKER_NAME = "staged-version.txt"
IMPORT_FILES = ("settings.json", "translate_cache.db", "vocab.db")
IMPORT_DIRS = ("projects", "exports", "offline_models", "fonts")


def _strip_old(p: Path) -> Path:
    return p.with_name(p.name[:-4]) if p.name.lower().endswith(".old") else p


def _has_user_data(d: Path) -> bool:
    return any((d / n).is_file() for n in IMPORT_FILES) or any((d / n).is_dir() for n in ("projects", "exports"))


def _is_portable(d: Path) -> bool:
    return d.is_dir() and (d / APP_EXE).is_file() and (d / "settings.json").is_file() \
        and not (d / "install-info.ini").exists()


def mirror_resolve_portable(src: Path) -> Path | None:
    if _is_portable(src):
        return src
    old = _strip_old(src).with_name(_strip_old(src).name + ".old")
    if old.is_dir() and _has_user_data(old) and not (old / "install-info.ini").exists():
        return old
    return None


def mirror_disarm(portable: Path) -> tuple[int, Path | None]:
    base = _strip_old(portable)
    staging = base.with_name(base.name + ".update")
    if not staging.is_dir():
        return 0, None
    target = staging.with_name(staging.name + ISS_DISABLED_SUFFIX)
    if target.exists():
        target = target.with_name(target.name + "-" + time.strftime("%Y%m%d%H%M%S"))
    try:
        staging.rename(target)
        return 1, target
    except OSError:
        pass
    marker = staging / STAGED_MARKER_NAME
    try:
        if marker.exists():
            marker.rename(marker.with_name(marker.name + ISS_DISABLED_SUFFIX))
        return 1, marker
    except OSError:
        return 2, staging


def _copy_tree_no_overwrite(s: Path, d: Path) -> None:
    for f in s.rglob("*"):
        if f.is_file():
            dst = d / f.relative_to(s)
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)


def mirror_import(src: Path, dst: Path) -> Path | None:
    """DoImport (+ ImportBackup khi co src.old). Tra ve thu muc .old da dung."""
    dst.mkdir(parents=True, exist_ok=True)
    for n in IMPORT_FILES:
        if (src / n).is_file() and not (dst / n).exists():
            shutil.copy2(src / n, dst / n)
    for n in IMPORT_DIRS:
        if (src / n).is_dir():
            _copy_tree_no_overwrite(src / n, dst / n)
    old = src.with_name(src.name + ".old")
    if src.name.lower().endswith(".old") or not (old.is_dir() and _has_user_data(old)):
        return None
    for n in IMPORT_FILES:
        if not (old / n).is_file():
            continue
        if not (dst / n).exists():
            shutil.copy2(old / n, dst / n)
        else:
            r = dst / ISS_RECOVERED_DIR
            r.mkdir(exist_ok=True)
            if not (r / n).exists():
                shutil.copy2(old / n, r / n)
    for n in IMPORT_DIRS:
        if (old / n).is_dir():
            _copy_tree_no_overwrite(old / n, dst / n)
    return old


def find_iss(repo: Path | None = None) -> Path | None:
    for base in [repo, Path.cwd(), Path(__file__).resolve().parent.parent]:
        if base and (base / "installer" / "SachDichPro.iss").is_file():
            return base / "installer" / "SachDichPro.iss"
    return None


def check_iss_tokens(rec: Recorder) -> None:
    iss = find_iss()
    if iss is None:
        rec.check("iss.h8_tokens", False, "khong tim thay installer/SachDichPro.iss (chay tu goc repo)", severity="warn")
        return
    t = iss.read_text(encoding="utf-8-sig")
    need = ["function DisarmStaleStaging", "function ResolvePortable", "procedure ImportBackup",
            "+ '.update'", f"'{ISS_DISABLED_SUFFIX}'", f"'{STAGED_MARKER_NAME}'", f"'{ISS_RECOVERED_DIR}'",
            "+ '.old'", "RenameFile(Staging, Target)", "DisarmStaleStaging(Src, Disabled)"]
    miss = [n for n in need if n not in t]
    rec.check("iss.h8_tokens", not miss, f"{iss}: {'du ' + str(len(need)) + ' moc' if not miss else 'THIEU ' + str(miss)}")


def make_stale_staging(install: Path, stale: str = "v1.6.6") -> Path:
    staging = install.with_name(install.name + ".update")
    pay = staging / "new"
    pay.mkdir(parents=True, exist_ok=True)
    _fake_zip(staging / "_stale.zip", stale)
    with zipfile.ZipFile(staging / "_stale.zip") as z:
        z.extractall(pay)
    (staging / "_stale.zip").unlink()
    (staging / STAGED_MARKER_NAME).write_text(stale, encoding="utf-8")
    return staging


def make_old_backup(install: Path, marker: str, with_exe: bool = False) -> dict:
    """<X>.old nhu updater v1.6.5 de lai khi Remove-Item do dang / lan lai hong."""
    old = install.with_name(install.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    old.mkdir(parents=True)
    if with_exe:
        (old / APP_EXE).write_bytes(b"MZ" + os.urandom(64))
    (old / "settings.json").write_text(json.dumps({"wintest_marker": marker, "from": ".old"}), encoding="utf-8")
    pj = old / "projects" / "Dự án chỉ có trong .old"
    pj.mkdir(parents=True)
    (pj / "note.txt").write_text(f"dự án .old {marker}", encoding="utf-8")
    return {"dir": old, "marker": marker, "project": "projects/Dự án chỉ có trong .old/note.txt",
            "project_sha": sha256_file(pj / "note.txt"), "settings_sha": sha256_file(old / "settings.json")}


def check_old_backup_import(rec: Recorder, tag: str, target: Path, ob: dict, main_has_settings: bool) -> None:
    p = target / ob["project"]
    rec.check(f"{tag}.old_project_imported", p.is_file() and sha256_file(p) == ob["project_sha"],
              f"{p} {'giong het' if p.is_file() else 'MAT'} (du an chi co trong .old)")
    if main_has_settings:
        r = target / ISS_RECOVERED_DIR / "settings.json"
        rec.check(f"{tag}.old_settings_aside", r.is_file() and sha256_file(r) == ob["settings_sha"],
                  f"settings.json cua .old de rieng o {r} ({'co' if r.is_file() else 'MAT'}), KHONG ghi de ban dang dung")
    else:
        s = target / "settings.json"
        rec.check(f"{tag}.old_settings_imported", s.is_file() and sha256_file(s) == ob["settings_sha"],
                  f"{s} = settings.json cua .old ({'co' if s.is_file() else 'MAT'})")


def siblings(install: Path) -> list:
    return sorted(p.name for p in install.parent.iterdir() if p.name != "_wintest_extract")


def check_refused(rec: Recorder, d: dict, tag: str, new_version: str) -> None:
    rel = d.get("release") or {}
    rec.check(f"{tag}.driver_rc", d.get("rc") == 0,
              d.get("error") or "code cu: url rong + stage_update raise (dung mong doi)")
    rec.check(f"{tag}.sees_new_tag", rel.get("tag") == "v" + new_version,
              f"latest_release cu thay tag {rel.get('tag')!r} (can 'v{new_version}' -> pill 'co ban moi')")
    rec.check(f"{tag}.url_empty", rel.get("url") == "",
              f"latest_release cu url={rel.get('url')!r} (rong = KHONG tim thay asset {LEGACY_ASSET!r})")
    rec.check(f"{tag}.stage_update_raised", bool(d.get("stage_error")),
              f"stage_update cu: {d.get('stage_error') or 'KHONG raise - NGUY HIEM'}")
    rec.check(f"{tag}.staged_version_none", d.get("staged_version_after") is None,
              f"staged_version sau khi bam = {d.get('staged_version_after')!r}")


def old_updater_must_refuse(rec: Recorder, args, new_version: str):
    """Tra ve (install, seed) - thu muc portable cu (con nguyen) cho phan Setup."""
    base = Path(args.base or os.environ.get("RUNNER_TEMP") or tempfile.gettempdir())
    parent = base / DEFAULT_PARENT
    install = parent / DEFAULT_FOLDER
    staging = install.parent / (install.name + ".update")
    backup = install.parent / (install.name + ".old")
    old_src = Path(args.old_src).resolve()
    rec.facts["install_dir"] = str(install)

    with rec.step("0. doc code cap nhat cu + ten asset moi"):
        info = analyse_old_updater(old_src)
        old_version = args.old_version or read_version_from_source(old_src)
        info["old_version"] = old_version
        rec.facts["old_updater"] = info
        rec.log(f"   ban cu {old_version}: {info}")
        if not old_version:
            raise Abort(f"khong doc duoc VERSION trong {old_src}\\app\\config.py")
        rec.check("old.asset_name_is_legacy", info["windows_asset"] == LEGACY_ASSET,
                  f"ban cu tim asset {info['windows_asset']!r} (gia dinh H8: {LEGACY_ASSET!r})")
        names = new_asset_names()
        rec.facts["new_asset_names"] = names
        if names.get("repo_portable") is not None:
            rec.check("new.asset_names_in_sync", names["repo_portable"] == NEW_PORTABLE_ASSET
                      and names.get("repo_setup") == SETUP_ASSET,
                      f"app/update.py moi: {names.get('repo_portable')!r}/{names.get('repo_setup')!r}; "
                      f"probe: {NEW_PORTABLE_ASSET!r}/{SETUP_ASSET!r}")
        rec.check("new.portable_name_not_legacy", NEW_PORTABLE_ASSET != LEGACY_ASSET,
                  f"ZIP moi ten {NEW_PORTABLE_ASSET!r}")
        rec.check("old.helper_deletes_backup", True,
                  "helper cu XOA .old sau khi doi (v1.6.5: mat du lieu neu duoc chay)"
                  if info["helper_deletes_backup_after_swap"] and not info["swap_carries_user_data"]
                  else f"helper cu carry-over={info['swap_carries_user_data']}", severity="warn")

    with rec.step("1. giai nen ZIP cu vao thu muc co dau cach/ngoac/dau tieng Viet + gieo du lieu"):
        kill_under(rec, install, staging, backup)
        for d in (install, staging, backup):
            shutil.rmtree(d, ignore_errors=True)
        tmp = parent / "_wintest_extract"
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(args.old_zip) as z:
            z.extractall(tmp)
        root, nested = find_payload_root(tmp)
        rec.facts["old_zip_nested"] = nested
        shutil.move(str(root), str(install))
        shutil.rmtree(tmp, ignore_errors=True)
        rec.facts["old_exe_sha256"] = sha256_file(install / APP_EXE)
        seed = seed_user_data(install, uuid.uuid4().hex)
        seed_extra_data(install, seed["marker"])
        rec.facts["seed_marker"] = seed["marker"]
        rec.log(f"   ban cu {old_version} tai {install}")

    with rec.step("2. kiem file moi + may chu release gia = danh sach asset THAT cua v1.6.7"):
        new_zip, new_sha_file = Path(args.new_zip).resolve(), Path(args.new_sha).resolve()
        m = re.match(r"\s*([0-9a-fA-F]{64})\b", new_sha_file.read_text(encoding="utf-8-sig", errors="replace"))
        real = sha256_file(new_zip)
        if not rec.check("new.zip_sha256", bool(m) and m.group(1).lower() == real,
                         f".sha256={m.group(1).lower() if m else None} / that={real}"):
            raise Abort("ZIP moi khong khop file .sha256 cua chinh no")
        files = {NEW_PORTABLE_ASSET: new_zip, NEW_PORTABLE_ASSET + ".sha256": new_sha_file}
        if args.new_setup:
            sp = Path(args.new_setup).resolve()
            files[SETUP_ASSET] = sp
            if Path(str(sp) + ".sha256").is_file():
                files[SETUP_ASSET + ".sha256"] = Path(str(sp) + ".sha256")
        rec.check("fake.no_legacy_asset", LEGACY_ASSET not in files,
                  f"may chu gia phuc vu {sorted(files)}")

    tag = "v" + new_version
    with FakeReleaseServer(tag, files) as srv:
        rec.facts["fake_api"] = srv.api
        rec.facts["fake_release_assets"] = [a["name"] for a in srv.release_json()["assets"]]
        os.environ["SACHDICHPRO_UPDATE_API"] = srv.api  # exe cu (neu doc bien) ke thua
        try:
            _drive_refuse(rec, args, srv, install, staging, backup, old_src, old_version, new_version, seed)
        finally:
            rec.facts["fake_server_requests"] = srv.requests
            kill_under(rec, install, staging, backup)
    return install, seed


def _check_untouched(rec, tag, install, staging, backup, before, sib_before):
    after = tree_snapshot(install)
    diff = snapshot_diff(before, after)
    rec.facts[f"{tag}_diff"] = diff
    rec.check(f"{tag}.install_byte_identical", not any(diff.values()),
              f"{len(before)} file (exe + _internal + du lieu) giong het tung byte" if not any(diff.values())
              else f"KHAC: {diff}")
    rec.check(f"{tag}.no_old_dir", not backup.exists(), f"{backup} {'TON TAI' if backup.exists() else 'khong co'}")
    left = sorted(os.listdir(staging)) if staging.exists() else None
    rec.check(f"{tag}.no_update_payload", not left,
              f"{staging}: {'khong co' if left is None else (left or 'thu muc RONG')}")
    rec.check(f"{tag}.no_update_dir", left is None,
              "khong co thu muc .update" if left is None else
              f"{staging} con lai RONG (stage_update cu rmtree+mkdir truoc khi tai URL rong; "
              "khong chua du lieu/payload, updater cu lan sau cung rmtree no)", severity="warn")
    sib_after = siblings(install)
    extra = sorted(set(sib_after) - set(sib_before) - {staging.name})
    rec.check(f"{tag}.no_other_siblings", not extra, f"thu muc moi canh ban cai: {extra or 'khong'}")


def _drive_refuse(rec, args, srv, install, staging, backup, old_src, old_version, new_version, seed):
    before = tree_snapshot(install)
    sib_before = siblings(install)
    rec.facts["snapshot_files"] = len(before)

    with rec.step("3a. code cu (khong co app chay): latest_release -> bam pill -> stage_update"):
        d = run_driver(rec, "refuse", old_src, install, srv.api, old_version)
        rec.facts["driver_refuse"] = d
        check_refused(rec, d, "refuse", new_version)
        dl = [r for r in srv.requests if r["path"].startswith("/dl/")]
        rec.check("refuse.nothing_downloaded", not dl, f"yeu cau tai file: {dl or 'khong co'}")
        _check_untouched(rec, "refuse", install, staging, backup, before, sib_before)
        verify_user_data(rec, install, seed, "refuse.data")
        shutil.rmtree(staging, ignore_errors=True)  # thu muc rong do code cu tao (da ghi nhan)

    if IS_WIN:
        marker = install / ".sachdich_started"
        with rec.step("3b. mo exe CU (GUI that) + code cu bam pill trong luc app chay"):
            for mk in (marker, install / ".sachdich_error"):
                mk.unlink(missing_ok=True)
            old_proc = subprocess.Popen([str(install / APP_EXE)], cwd=str(install))
            up = wait_file(marker, args.start_timeout, old_proc)
            rec.check("gui.old_exe_started", up, f"exe cu {'mo GUI' if up else 'KHONG mo GUI'} pid {old_proc.pid}")
            time.sleep(15)  # GUI cu tu kiem tra cap nhat sau ~3s (neu doc duoc bien API)
            d = run_driver(rec, "refuse", old_src, install, srv.api, old_version)
            rec.facts["driver_refuse_gui"] = d
            check_refused(rec, d, "gui_refuse", new_version)
            alive = pid_alive(old_proc.pid)
            rec.check("gui.no_process_killed", alive,
                      f"exe cu pid {old_proc.pid} {'VAN CHAY' if alive else 'DA BI TAT'} sau khi code cu bam pill")
            gui_api = [r for r in srv.requests if r["path"].rstrip("/").endswith("/releases/latest")]
            rec.check("gui.old_gui_queried_fake", len(gui_api) >= 3, f"/releases/latest: {len(gui_api)} lan "
                      "(>=3 = GUI cu tu hoi may chu gia; it hon = ban cu khong doc SACHDICHPRO_UPDATE_API)",
                      severity="warn")
            how = close_gracefully(rec, old_proc.pid)
            rec.facts["old_app_closed_by"] = how
        with rec.step("3c. sau khi dong app cu: du lieu + exe + khong .old"):
            exe_sha = sha256_file(install / APP_EXE)
            rec.check("gui.exe_unchanged", exe_sha == rec.facts["old_exe_sha256"], f"exe sha={exe_sha}")
            verify_user_data(rec, install, seed, "gui.data")
            rec.check("gui.no_old_dir", not backup.exists(), str(backup))
            left = sorted(os.listdir(staging)) if staging.exists() else None
            rec.check("gui.no_update_payload", not left, f"{staging}: {left}")
            shutil.rmtree(staging, ignore_errors=True)

    with rec.step("5r. RUI RO ton dong: ban staged CU con tren may (truoc v1.6.7)"):
        # v1.6.5 co the da tai san v1.6.6 (ten asset cu) ma chua bam cai. update_state()
        # cu kiem staged_version TRUOC latest_release -> pill "da tai, bam de cai".
        stale = "v1.6.6"
        pay = staging / "new"
        pay.mkdir(parents=True, exist_ok=True)
        _fake_zip(staging / "_stale.zip", stale)
        with zipfile.ZipFile(staging / "_stale.zip") as z:
            z.extractall(pay)
        (staging / "_stale.zip").unlink()
        (staging / "staged-version.txt").write_text(stale, encoding="utf-8")
        d = run_driver(rec, "state", old_src, install, srv.api, old_version)
        rec.facts["driver_stale_state"] = d
        st = d.get("update_state") or {}
        offered = st.get("status") == "staged" and st.get("tag") == stale
        rec.check("risk.stale_staged_offer", not offered,
                  f"ban {old_version} co staging {stale} cu -> update_state cu={st} "
                  f"(staged_version={d.get('staged_version')!r}): "
                  + ("GUI cu SE moi cai ban staged nay bang helper CU (khong lien quan asset v1.6.7, "
                     "khong chan duoc tu phia server)" if offered else "khong moi cai"),
                  severity="warn")
        shutil.rmtree(staging, ignore_errors=True)

    with rec.step("5s. BAO VE ban staged cu: Setup v1.6.7 doi ten <X>.update (ban sao logic .iss) + code CU"):
        check_iss_tokens(rec)
        stale = "v1.6.6"
        staging = make_stale_staging(install, stale)
        exe_sha = sha256_file(staging / "new" / APP_EXE)
        before = tree_snapshot(install)
        code, where = mirror_disarm(install)
        rec.check("protect.disarm_done", code == 1 and where is not None and not staging.exists(),
                  f"ket qua {code}: {staging.name} -> {where}")
        d = run_driver(rec, "state", old_src, install, srv.api, old_version)
        rec.facts["driver_disarmed_state"] = d
        st = d.get("update_state") or {}
        rec.check("protect.old_code_no_stale_offer", d.get("rc") == 0 and st.get("status") != "staged",
                  f"update_state CU sau khi vo hieu hoa = {st} (staged_version={d.get('staged_version')!r})")
        rec.check("protect.old_code_no_auto_url", d.get("rc") == 0 and not st.get("url", "").startswith("http://127.0.0.1"),
                  f"url={st.get('url')!r} (chi trang Releases, khong co file tu cai)")
        moved = (where / "new" / APP_EXE) if where and where.is_dir() else None
        rec.check("protect.disarm_keeps_payload", moved is not None and moved.is_file() and sha256_file(moved) == exe_sha,
                  f"payload staged con nguyen trong {where} (chi doi ten, khong xoa)")
        rec.check("protect.install_untouched", not any(snapshot_diff(before, tree_snapshot(install)).values()),
                  "thu muc ZIP cu giong het tung byte")
        for p in install.parent.glob(install.name + ".update*"):
            shutil.rmtree(p, ignore_errors=True)


# ============================================================ phan 5: Setup.exe
def _reg_uninstall_entry() -> dict | None:
    import winreg  # type: ignore

    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except OSError:
        return None
    out = {}
    for name in ("DisplayVersion", "InstallLocation", "DisplayName", "UninstallString"):
        try:
            out[name] = winreg.QueryValueEx(k, name)[0]
        except OSError:
            out[name] = None
    winreg.CloseKey(k)
    return out


def _run_inno(rec: Recorder, exe: Path, params: str, tag: str, timeout: int = 900) -> int | None:
    log = rec.out / f"setup_{tag}.log"
    cmdline = f'"{exe}" {params} /LOG="{log}"'
    rec.log(f"   >> {cmdline}")
    p = subprocess.Popen(cmdline)
    try:
        return p.wait(timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        rec.log(f"   {tag}: treo qua {timeout}s -> kill")
        return None


def setup_install_upgrade_uninstall(rec: Recorder, args, new_version: str, old_portable=None) -> None:
    """old_portable = (thu muc ZIP cu that da gieo du lieu, seed) tu buoc 1-4:
    Setup /IMPORTFROM chinh thu muc do (dung duong nguoi dung v1.6.5/v1.6.6 di)."""
    setup = Path(args.new_setup).resolve()
    base = Path(args.base or os.environ.get("RUNNER_TEMP") or tempfile.gettempdir())
    target = base / SETUP_PARENT / "SachDichPro"
    portable = base / SETUP_PARENT / "Bản cũ (ZIP)" / "SachDichPro"
    silent = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CURRENTUSER"
    rec.facts["setup_dir"] = str(target)

    with rec.step("5a. Setup: may sach + ban portable de nhap"):
        pre = _reg_uninstall_entry()
        if not rec.check("setup.runner_clean", pre is None,
                         f"khoa go cai dat HKCU {'DA CO: ' + str(pre) if pre else 'chua co'}"):
            raise Abort("runner da co ban cai SachDich Pro (buoc khac chua go) - khong do duoc 'cai de len' sach")
        shutil.rmtree(target, ignore_errors=True)
        if old_portable is not None and (Path(old_portable[0]) / APP_EXE).is_file():
            portable, seed_imp = Path(old_portable[0]), old_portable[1]
            rec.facts["setup_importfrom"] = f"thu muc ZIP cu that: {portable}"
        else:
            shutil.rmtree(portable, ignore_errors=True)
            portable.mkdir(parents=True)
            # chi can exe (IsPortableCopy trong .iss: exe + settings.json, khong install-info.ini)
            with zipfile.ZipFile(args.new_zip) as z, z.open(APP_EXE) as src, open(portable / APP_EXE, "wb") as dst:
                shutil.copyfileobj(src, dst)
            seed_imp = seed_user_data(portable, uuid.uuid4().hex)
            seed_extra_data(portable, seed_imp["marker"])
            rec.facts["setup_importfrom"] = f"thu muc portable dung tay (exe moi): {portable}"
        # H8: ban ZIP cu con staging v1.6.6 chua cai + .old do dang cua updater cu.
        stale_staging = make_stale_staging(portable)
        old_bak = make_old_backup(portable, uuid.uuid4().hex)
        old_bak_before = tree_snapshot(old_bak["dir"])
        portable_before = tree_snapshot(portable)

    created = [stale_staging, old_bak["dir"]]
    try:
        with rec.step("5b. Setup lan 1 (/DIR co dau + /IMPORTFROM ban portable)"):
            rc = _run_inno(rec, setup, f'{silent} /DIR="{target}" /IMPORTFROM="{portable}"', "install1")
            if not rec.check("setup.install1_rc", rc == 0, f"Setup exit {rc}"):
                raise Abort(f"Setup lan 1 loi (exit {rc}) - xem setup_install1.log")
            rec.check("setup.install1_exe", (target / APP_EXE).is_file(), f"{target / APP_EXE}")
            # IMPORTFROM chep settings/tm/vocab/projects; KHONG chep cooldown/exports (thiet ke .iss)
            # H8: .iss nhap settings/tm/vocab/projects/exports/offline_models
            verify_user_data(rec, target, seed_imp, "setup.import",
                             items=("settings", "tm", "vocab", "projects", "exports"))
            om = target / "offline_models" / "en-vi" / "wintest_model.bin"
            om_src = portable / "offline_models" / "en-vi" / "wintest_model.bin"
            rec.check("setup.import.offline_models", om.is_file() and om_src.is_file()
                      and sha256_file(om) == sha256_file(om_src), f"{om} {'giong het' if om.is_file() else 'MAT'}")
            rec.check("setup.import_skips_cooldown", not (target / "provider_cooldown.json").exists(),
                      "provider_cooldown.json khong bi nhap (dung thiet ke .iss)", severity="warn")
            pdiff = snapshot_diff(portable_before, tree_snapshot(portable))
            rec.check("setup.portable_untouched", not any(pdiff.values()),
                      "ban ZIP cu giu nguyen tung byte" if not any(pdiff.values()) else f"KHAC: {pdiff}")

        with rec.step("5b2. H8: Setup THAT vo hieu hoa staging cu + cuu du lieu .old"):
            disabled = stale_staging.with_name(stale_staging.name + ISS_DISABLED_SUFFIX)
            created.append(disabled)
            rec.check("setup.h8.stale_staging_renamed", not stale_staging.exists()
                      and (disabled / STAGED_MARKER_NAME).is_file(),
                      f"{stale_staging.name} {'CON' if stale_staging.exists() else 'het'}; "
                      f"{disabled.name} {'co' if disabled.is_dir() else 'KHONG co'}")
            with FakeReleaseServer("v" + new_version, {NEW_PORTABLE_ASSET: Path(args.new_zip).resolve()}) as srv:
                d = run_driver(rec, "state", Path(args.old_src).resolve(), portable, srv.api,
                               (rec.facts.get("old_updater") or {}).get("old_version") or "1.6.5")
            st = d.get("update_state") or {}
            rec.check("setup.h8.old_code_no_stale_offer", d.get("rc") == 0 and st.get("status") != "staged",
                      f"update_state CU sau Setup = {st}")
            check_old_backup_import(rec, "setup.h8", target, old_bak, main_has_settings=True)
            odiff = snapshot_diff(old_bak_before, tree_snapshot(old_bak["dir"]))
            rec.check("setup.h8.old_backup_untouched", not any(odiff.values()), f"{old_bak['dir']}: {odiff}")

        with rec.step("5c. gieo du lieu vao ban cai roi Setup DE LEN"):
            seed = seed_user_data(target, uuid.uuid4().hex)
            (target / "_internal" / "wintest_stale_old.txt").write_text("rac", encoding="utf-8")
            rc = _run_inno(rec, setup, silent, "upgrade")
            if not rec.check("setup.upgrade_rc", rc == 0, f"Setup de len exit {rc}"):
                raise Abort(f"Setup de len loi (exit {rc})")
            reg = _reg_uninstall_entry() or {}
            rec.check("setup.upgrade_same_dir", same_dir(reg.get("InstallLocation") or "", target),
                      f"InstallLocation={reg.get('InstallLocation')!r} (UsePreviousAppDir)")
            rec.check("setup.upgrade_display_version", reg.get("DisplayVersion") == new_version,
                      f"DisplayVersion={reg.get('DisplayVersion')!r}")
            info = paths_json(rec, target / APP_EXE, "after_setup_upgrade")
            rec.check("setup.upgrade_version", (info or {}).get("version") == new_version,
                      f"--paths-json version={(info or {}).get('version')!r}")
            rec.check("setup.install_kind_user", (info or {}).get("install_kind") == "user",
                      f"install_kind={(info or {}).get('install_kind')!r}")
            verify_user_data(rec, target, seed, "setup.upgrade_data")
            rec.check("setup.stale_internal_removed", not (target / "_internal" / "wintest_stale_old.txt").exists(),
                      "[InstallDelete] {app}\\_internal")

        with rec.step("5d. go cai dat im lang (giu du lieu)"):
            unins = target / "unins000.exe"
            if not rec.check("setup.uninstaller_present", unins.is_file(), str(unins)):
                raise Abort("khong co unins000.exe")
            rc = _run_inno(rec, unins, "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", "uninstall")
            # Inno tu chep trinh go ra %TEMP% roi chay ban chep -> doi file bien mat.
            gone = False
            for _ in range(180):
                if not (target / APP_EXE).exists() and not unins.exists():
                    gone = True
                    break
                time.sleep(1)
            time.sleep(2)
            rec.check("setup.uninstall_removed_program", gone and not (target / "_internal").exists(),
                      f"uninstall exit {rc}; exe/unins000/_internal {'da xoa' if gone else 'VAN CON'}")
            rec.check("setup.uninstall_key_removed", _reg_uninstall_entry() is None, "khoa HKCU go cai dat")
            verify_user_data(rec, target, seed, "setup.uninstall_data")

        with rec.step("5e. H8: updater cu lan lai hong (X mat, chi con X.old) -> Setup nhap tu X.old"):
            target2 = base / SETUP_PARENT / "SachDichPro lan 2"
            lost = base / SETUP_PARENT / "Bản cũ mất (ZIP)" / "SachDichPro"
            shutil.rmtree(lost.parent, ignore_errors=True)
            lost.parent.mkdir(parents=True)
            ob2 = make_old_backup(lost, uuid.uuid4().hex, with_exe=True)
            rc = _run_inno(rec, setup, f'{silent} /DIR="{target2}" /IMPORTFROM="{lost}"', "install2")
            rec.check("setup.h8b.install_rc", rc == 0, f"Setup exit {rc}")
            check_old_backup_import(rec, "setup.h8b", target2, ob2, main_has_settings=False)
            if (target2 / "unins000.exe").is_file():
                _run_inno(rec, target2 / "unins000.exe", "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /PURGEDATA=1",
                          "uninstall2")
                for _ in range(120):
                    if not (target2 / "unins000.exe").exists():
                        break
                    time.sleep(1)
            rec.check("setup.h8b.uninstall_key_removed", _reg_uninstall_entry() is None, "khoa HKCU go cai dat lan 2")
    finally:
        for p in created:
            shutil.rmtree(p, ignore_errors=True)
        kill_under(rec, target)
        if _reg_uninstall_entry() is not None and (target / "unins000.exe").is_file():
            _run_inno(rec, target / "unins000.exe", "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /PURGEDATA=1", "cleanup")
        shutil.rmtree(base / SETUP_PARENT, ignore_errors=True)


# ============================================================ tu kiem tren Linux
def _fake_zip(path: Path, version: str) -> None:
    lib = path.parent / f"_lib_{version}.zip"
    with zipfile.ZipFile(lib, "w") as z:
        z.writestr("os.pyc", b"x")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(APP_EXE, b"MZ" + version.encode() + os.urandom(64))
        z.write(lib, "_internal/base_library.zip")
    lib.unlink()


def local_selftest(rec: Recorder, args) -> None:
    """Chay phan khong can Windows: may chu gia (danh sach asset THAT cua v1.6.7)
    + driver nap app.update THAT cua ban cu, ZIP gia (exe 'MZ' + base_library.zip
    that), Setup.exe gia (chi de co trong danh sach asset)."""
    work = rec.out / "local"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    newv = args.new_version or "1.6.7"
    old_zip, new_zip = work / "old.zip", work / NEW_PORTABLE_ASSET
    _fake_zip(old_zip, "old")
    _fake_zip(new_zip, newv)
    sha = work / (NEW_PORTABLE_ASSET + ".sha256")
    sha.write_text(f"{sha256_file(new_zip)}  {NEW_PORTABLE_ASSET}\n", encoding="ascii")
    setup = work / SETUP_ASSET
    setup.write_bytes(b"MZ" + os.urandom(256))
    Path(str(setup) + ".sha256").write_text(f"{sha256_file(setup)}  {SETUP_ASSET}\n", encoding="ascii")
    args.old_zip, args.new_zip, args.new_sha, args.new_setup = str(old_zip), str(new_zip), str(sha), str(setup)
    args.base = str(work)
    install, _seed = old_updater_must_refuse(rec, args, newv)
    # Doi chung (chung minh probe KHONG rong): neu lo phat hanh lai ten cu, probe PHAI bat.
    with FakeReleaseServer("v" + newv, {LEGACY_ASSET: new_zip, NEW_PORTABLE_ASSET: new_zip}) as srv:
        d = run_driver(rec, "refuse", Path(args.old_src).resolve(), install, srv.api,
                       rec.facts["old_updater"]["old_version"])
        rec.check("local.control_legacy_name_detected", d.get("rc") == 6,
                  f"doi chung co asset ten cu -> driver rc={d.get('rc')} ({d.get('error')})")
    staging = install.parent / (install.name + ".update")
    rec.check("local.control_did_not_stage", not staging.exists(), f"{staging} khong ton tai")
    mirror_selftest(rec, args, work)


def mirror_selftest(rec: Recorder, args, work: Path) -> None:
    """Ban sao logic Setup (.iss) tren 2 tinh huong that cua updater v1.6.5 - KHONG thay
    duoc Setup.exe that (buoc 5b2/5e tren Windows)."""
    old_src = Path(args.old_src).resolve()
    oldv = rec.facts["old_updater"]["old_version"]
    with rec.step("L1. (ban sao .iss) ZIP cu + staging v1.6.6 + .old do dang -> nhap + vo hieu hoa"):
        x = work / "L1" / "SachDichPro-Windows (5)"
        x.mkdir(parents=True)
        (x / APP_EXE).write_bytes(b"MZ" + os.urandom(32))
        seed = seed_user_data(x, uuid.uuid4().hex)
        make_stale_staging(x)
        ob = make_old_backup(x, uuid.uuid4().hex)
        dst = work / "L1" / "installed"
        src = mirror_resolve_portable(x)
        rec.check("mirror.L1.resolve_main", src == x, f"chon {src}")
        used = mirror_import(src, dst)
        rec.check("mirror.L1.old_used", used == ob["dir"], f".old dung: {used}")
        verify_user_data(rec, dst, seed, "mirror.L1.main", items=("settings", "tm", "vocab", "projects", "exports"))
        check_old_backup_import(rec, "mirror.L1", dst, ob, main_has_settings=True)
        code, where = mirror_disarm(src)
        rec.check("mirror.L1.disarmed", code == 1, f"{code} -> {where}")
        with FakeReleaseServer("v" + (args.new_version or "1.6.7"), {NEW_PORTABLE_ASSET: Path(args.new_zip)}) as srv:
            d = run_driver(rec, "state", old_src, x, srv.api, oldv)
        st = d.get("update_state") or {}
        rec.check("mirror.L1.old_code_no_stale_offer", d.get("rc") == 0 and st.get("status") != "staged", f"{st}")
    with rec.step("L2. (ban sao .iss) updater cu lan lai hong: X mat, chi con X.old"):
        x = work / "L2" / "SachDichPro"
        x.parent.mkdir(parents=True)
        ob = make_old_backup(x, uuid.uuid4().hex, with_exe=True)
        src = mirror_resolve_portable(x)
        rec.check("mirror.L2.resolve_old", src == ob["dir"], f"chon {src}")
        dst = work / "L2" / "installed"
        if src is not None:
            mirror_import(src, dst)
        check_old_backup_import(rec, "mirror.L2", dst, ob, main_has_settings=False)


# ============================================================ main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--old-zip")
    ap.add_argument("--old-src", required=True)
    ap.add_argument("--new-zip")
    ap.add_argument("--new-sha")
    ap.add_argument("--new-setup")
    ap.add_argument("--out", required=True)
    ap.add_argument("--new-version", help="mac dinh: app/config.py VERSION trong thu muc hien tai")
    ap.add_argument("--old-version", help="mac dinh: <old-src>/app/config.py VERSION")
    ap.add_argument("--base", help="thu muc goc (mac dinh %%RUNNER_TEMP%%)")
    ap.add_argument("--start-timeout", type=int, default=150)
    ap.add_argument("--swap-timeout", type=int, default=300)
    ap.add_argument("--skip-updater", action="store_true", help="chi chay phan Setup")
    ap.add_argument("--local-selftest", action="store_true")
    args = ap.parse_args(argv)

    rec = Recorder(Path(args.out).resolve())
    rec.facts.update({"platform": sys.platform, "python": sys.version.split()[0],
                      "psutil": psutil is not None, "argv": sys.argv[1:]})
    try:
        if not Path(args.old_src, "app", "update.py").is_file():
            rec.log(f"THIEU {args.old_src}/app/update.py")
            return 2
        if args.local_selftest:
            local_selftest(rec, args)
        else:
            missing = [n for n in ("old_zip", "new_zip", "new_sha") if not getattr(args, n)]
            missing += [getattr(args, n) for n in ("old_zip", "new_zip", "new_sha", "new_setup")
                        if getattr(args, n) and not Path(getattr(args, n)).is_file()]
            if missing:
                rec.log(f"THIEU dau vao: {missing}")
                return 2
            new_version = args.new_version or read_version_from_source(Path.cwd())
            if not new_version:
                rec.log("khong biet version moi: dat --new-version hoac chay tu goc repo moi")
                return 2
            rec.facts["new_version"] = new_version
            if not IS_WIN:
                rec.log("CANH BAO: khong phai Windows - buoc exe/helper/Setup se bi bo qua")
            old_portable = None
            if not args.skip_updater:
                try:
                    old_portable = old_updater_must_refuse(rec, args, new_version)
                except Abort as e:
                    rec.check("updater.abort", False, str(e))
            if args.new_setup and IS_WIN:
                try:
                    setup_install_upgrade_uninstall(rec, args, new_version, old_portable)
                except Abort as e:
                    rec.check("setup.abort", False, str(e))
    except Exception as e:  # noqa: BLE001 - moi loi deu phai in VI SAO + ghi JSON
        import traceback

        rec.check("probe.crash", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
    finally:
        rec.dump()
    bad = rec.failed()
    warns = [c for c in rec.checks if c["status"] == "WARN"]
    rec.log(f"KET QUA: {'DAT' if not bad else 'KHONG DAT'} - {len(rec.checks)} kiem tra, "
            f"{len(bad)} sai, {len(warns)} canh bao -> {rec.out / 'upgrade.json'}")
    for c in bad:
        rec.log(f"  SAI {c['id']}: {c['detail']}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
