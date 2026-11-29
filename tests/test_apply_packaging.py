"""Test hoi quy cho nhom Dong goi / CI / Cap nhat (v1.6.5, ap dung VI-Translate).

Cac muc: A-26 (self-update: so version, kiem tra ban moi, tai .part,
staging, helper PowerShell, rollback - phan swap that CHI kiem chung
duoc tren Windows), A-28 (ZIP top-level + payload checklist + pin
dependency), A-29 (CI chay test + ruff + gate phat hanh), A-32 (file
SHA-256 + README ghi chua ky so), A-33 (danh sach tessdata 1 nguon).

Chay:  python tests/test_apply_packaging.py
Khong can mang that (server gia lap local), khong can Tesseract,
khong can Windows (phan swap that duoc danh dau rieng, xem cuoi file).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import http.server
import inspect
import io
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def fn_check(name, fn):
    """Chay fn() -> (ok, info); ham chua co (AttributeError) thi FAIL ro rang."""
    try:
        ok, info = fn()
        check(name, bool(ok), info if info is not None else "")
    except Exception as e:  # noqa
        check(name, False, f"ngoai le: {type(e).__name__}: {e}")


from app import error_codes as ECODES  # noqa: E402
from app import update as UPD  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _real_zip_bytes():
    """1 file ZIP that (mo duoc) de lam base_library.zip gia lap."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x", b"y")
    return buf.getvalue()


def _fake_zip_bytes():
    # Payload gia lap phai la file THAT (exe PE + ZIP mo duoc) vi
    # payload_is_complete / Test-Payload gio kiem tra noi dung that
    # (R3-B): exe text / zip gia khong qua duoc nua.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SachDichPro.exe", b"MZ" + b"\x00" * 100)
        z.writestr("_internal/base_library.zip", _real_zip_bytes())
    return buf.getvalue()


ZIP_BYTES = _fake_zip_bytes()


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # noqa
        pass

    def _send(self, body, ctype="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa
        port = self.server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        if self.path == "/latest-new":
            self._send(
                json.dumps(
                    {
                        "tag_name": "v1.6.5",
                        "assets": [
                            {
                                "name": "SachDichPro-Windows-portable.zip",
                                "browser_download_url": f"{base}/asset.zip",
                                "size": len(ZIP_BYTES),
                            }
                        ],
                    }
                ).encode()
            )
        elif self.path == "/latest-old":
            self._send(json.dumps({"tag_name": "v1.6.4", "assets": []}).encode())
        elif self.path == "/latest-noasset":
            self._send(
                json.dumps(
                    {
                        "tag_name": "v1.6.5",
                        "assets": [
                            {
                                "name": "khac.zip",
                                "browser_download_url": f"{base}/asset.zip",
                                "size": 123,
                            }
                        ],
                    }
                ).encode()
            )
        elif self.path == "/latest-bad":
            self._send(b"{khong phai json")
        elif self.path == "/asset.zip":
            self._send(ZIP_BYTES, "application/zip")
        else:
            self.send_response(404)
            self.end_headers()


def _start_server():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


SRV = _start_server()
PORT = SRV.server_address[1]
BASE = f"http://127.0.0.1:{PORT}"


def _set_api(path):
    os.environ[UPD.API_ENV_VAR] = BASE + path


# ------------------------------------------------------------------ A-26: version
def _t_version():
    cases = [
        ("v1.6.5", (1, 6, 5)),
        ("1.6.5", (1, 6, 5)),
        ("v1.6.5-beta", (1, 6, 5)),
        ("v0.10.0", (0, 10, 0)),
    ]
    for tag, want in cases:
        if UPD.version_parts(tag) != want:
            return False, f"{tag} -> {UPD.version_parts(tag)} != {want}"
    try:
        UPD.version_parts("nightly")
        return False, "nightly khong raise"
    except ValueError:
        pass
    return True, "4 tag + nightly raise"


def _t_is_newer():
    cases = [
        ("v1.6.5", "1.6.4", True),
        ("v1.6.4", "1.6.4", False),
        ("v1.6.3", "1.6.4", False),
        ("v0.10.0", "0.9.0", True),  # so chuoi se sai: "0.9.0" > "0.10.0"
        ("v1.10.0", "1.9.0", True),
        ("v2.0", "1.9.9", True),
    ]
    for cand, cur, want in cases:
        if UPD.is_newer(cand, cur) != want:
            return False, f"is_newer({cand}, {cur}) != {want}"
    return True, "6 cap so sanh"


fn_check("A-26: version_parts tach tag dung", _t_version)
fn_check("A-26: is_newer so theo so (khong so chuoi)", _t_is_newer)


# ------------------------------------------------------------------ A-26: check_for_update
def _t_latest_new():
    _set_api("/latest-new")
    rel = UPD.latest_release("1.6.4")
    if rel is None:
        return False, "khong thay ban moi"
    if rel.tag != "v1.6.5" or not rel.url.endswith("/asset.zip"):
        return False, f"tag/url sai: {rel}"
    if rel.size != len(ZIP_BYTES):
        return False, f"size sai: {rel.size}"
    return True, f"tag={rel.tag} size={rel.size}"


def _t_latest_old():
    _set_api("/latest-old")
    if UPD.latest_release("1.6.4") is not None:
        return False, "tag cu van tra Release"
    return True, "tag bang hien tai -> None"


def _t_latest_noasset():
    _set_api("/latest-noasset")
    rel = UPD.latest_release("1.6.4")
    if rel is None or rel.url != "":
        return False, f"thieu asset phai tra Release url rong, duoc: {rel}"
    return True, "tag moi + khong co asset Windows -> url rong"


def _t_latest_bad():
    _set_api("/latest-bad")
    if UPD.latest_release("1.6.4") is not None:
        return False, "JSON hong van tra Release"
    return True, "JSON hong -> None"


def _t_latest_down():
    os.environ[UPD.API_ENV_VAR] = "http://127.0.0.1:1/khong-co"
    if UPD.latest_release("1.6.4") is not None:
        return False, "server chet van tra Release"
    if UPD.check_for_update("1.6.4") is not None:
        return False, "check_for_update khi mat mang phai None"
    return True, "mat mang -> None, khong raise"


fn_check("A-26: latest_release thay tag moi + asset", _t_latest_new)
fn_check("A-26: latest_release tag cu -> None", _t_latest_old)
fn_check("A-26: latest_release thieu asset -> url rong", _t_latest_noasset)
fn_check("A-26: latest_release JSON hong -> None", _t_latest_bad)
fn_check("A-26: latest_release mat mang -> None", _t_latest_down)


# ------------------------------------------------------------------ A-26: download
def _t_download_ok():
    _set_api("/latest-new")
    rel = UPD.latest_release("1.6.4")
    with _isolate.tempdir() as tmp:
        dest = UPD.download_release(rel, os.path.join(tmp, "dl.zip"))
        if not dest.is_file() or dest.read_bytes() != ZIP_BYTES:
            return False, "file tai ve sai noi dung"
        if list(dest.parent.glob("*.part")):
            return False, "con file .part sau khi tai xong"
    return True, f"tai {len(ZIP_BYTES)} byte, doi ten .part -> .zip"


def _t_download_wrong_size():
    rel = UPD.Release("v1.6.5", f"{BASE}/asset.zip", len(ZIP_BYTES) + 10)
    with _isolate.tempdir() as tmp:
        dest = os.path.join(tmp, "dl.zip")
        try:
            UPD.download_release(rel, dest)
            return False, "sai size khong raise"
        except RuntimeError:
            pass
        left = [p.name for p in os.listdir(tmp)]
        if left:
            return False, f"sai size nhung con file: {left}"
    return True, "sai size -> raise + xoa sach .part/.zip"


def _t_download_cancel():
    rel = UPD.Release("v1.6.5", f"{BASE}/asset.zip", len(ZIP_BYTES))
    with _isolate.tempdir() as tmp:
        dest = os.path.join(tmp, "dl.zip")
        try:
            UPD.download_release(rel, dest, cancel=lambda: True)
            return False, "huy tai khong raise"
        except RuntimeError:
            pass
        left = [p.name for p in os.listdir(tmp)]
        if left:
            return False, f"huy tai nhung con file: {left}"
    return True, "huy giua chung -> raise + 0 file hoan chinh"


fn_check("A-26: download_release .part -> doi ten khi du", _t_download_ok)
fn_check("A-26: download sai size -> xoa sach", _t_download_wrong_size)
fn_check("A-26: download bi huy -> 0 file hoan chinh", _t_download_cancel)


# ------------------------------------------------------------------ A-26: extract + staging
def _t_extract_ok():
    with _isolate.tempdir() as tmp:
        arc = os.path.join(tmp, "a.zip")
        with open(arc, "wb") as f:
            f.write(ZIP_BYTES)
        out = UPD.extract_payload(arc, os.path.join(tmp, "new"))
        if not (out / "SachDichPro.exe").is_file():
            return False, "thieu exe sau giai nen"
        if not (out / "_internal" / "base_library.zip").is_file():
            return False, "thieu base_library.zip sau giai nen"
    return True, "giai nen du payload"


def _t_extract_bad():
    with _isolate.tempdir() as tmp:
        arc = os.path.join(tmp, "a.zip")
        with zipfile.ZipFile(arc, "w") as z:
            z.writestr("khong-phai-app.txt", b"x")
        target = os.path.join(tmp, "new")
        try:
            UPD.extract_payload(arc, target)
            return False, "ZIP khong phai payload khong raise"
        except RuntimeError:
            pass
        if os.path.exists(target):
            return False, "ZIP loi nhung thu muc dich con ton tai"
    return True, "ZIP sai -> raise + xoa thu muc dich"


def _t_stage_end_to_end():
    _set_api("/latest-new")
    rel = UPD.latest_release("1.6.4")
    with _isolate.tempdir() as tmp:
        install = os.path.join(tmp, "SachDichPro")
        os.makedirs(install)
        payload = UPD.stage_update(rel, install)
        staging = UPD.staging_directory(install)
        if not (staging / UPD.STAGED_MARKER).is_file():
            return False, "thieu marker staged-version.txt"
        if (staging / UPD.STAGED_MARKER).read_text().strip() != "v1.6.5":
            return False, "marker sai tag"
        if payload != UPD.staged_payload(install):
            return False, "stage_update tra sai duong dan payload"
        if UPD.staged_version(install) != "v1.6.5":
            return False, "staged_version khong doc duoc tag"
        if list(staging.glob("*.zip")):
            return False, "con file ZIP sau khi staging (phai xoa)"
    return True, "stage: marker v1.6.5 + payload du + khong con ZIP"


def _t_staged_version_edges():
    with _isolate.tempdir() as tmp:
        install = os.path.join(tmp, "SachDichPro")
        os.makedirs(install)
        if UPD.staged_version(install) is not None:
            return False, "chua staging ma co version"
        staging = UPD.staging_directory(install)
        staging.mkdir()
        (staging / UPD.STAGED_MARKER).write_text("nightly", encoding="utf-8")
        if UPD.staged_version(install) is not None:
            return False, "marker tag khong phai version van nhan"
        (staging / UPD.STAGED_MARKER).write_text("v1.6.5", encoding="utf-8")
        if UPD.staged_version(install) is not None:
            return False, "marker dung nhung thieu payload van nhan"
        payload = UPD.staged_payload(install)
        payload.mkdir(parents=True)
        (payload / "SachDichPro.exe").write_bytes(b"MZ" + b"\x00" * 100)
        (payload / "_internal").mkdir(exist_ok=True)
        (payload / "_internal" / "base_library.zip").write_bytes(_real_zip_bytes())
        if UPD.staged_version(install) != "v1.6.5":
            return False, "staging du khong doc duoc tag"
        (payload / "SachDichPro.exe").unlink()
        if UPD.staged_version(install) is not None:
            return False, "mat exe van nhan staging la du"
        UPD.discard_staging(install)
        if staging.exists():
            return False, "discard_staging khong xoa"
        backup = UPD.backup_directory(install)
        backup.mkdir()
        (backup / "cu.txt").write_text("x")
        UPD.clean_previous_install(install)
        if backup.exists():
            return False, "clean_previous_install khong xoa .old"
    return True, "marker hong / thieu payload / discard / clean .old"


def _t_paths_and_gates():
    with _isolate.tempdir() as tmp:
        install = os.path.join(tmp, "SachDichPro")
        os.makedirs(install)
        if UPD.staging_directory(install).name != "SachDichPro.update":
            return False, "ten staging sai"
        if UPD.staged_payload(install).name != "new":
            return False, "payload phai nam o staging/new"
        if UPD.backup_directory(install).name != "SachDichPro.old":
            return False, "ten backup sai"
        if UPD.install_directory() is not None:
            return False, "chay tu source ma install_directory != None"
        if UPD.can_self_update(install) != (sys.platform == "win32"):
            # realpc D6: tren Windows thu muc portable ghi duoc -> True la DUNG
            return False, f"{sys.platform}: can_self_update={UPD.can_self_update(install)}"
        from unittest import mock as _mock

        with _mock.patch.object(UPD.sys, "platform", "linux"):
            if UPD.can_self_update(install):
                return False, "ngoai Windows ma can_self_update True"
        with _mock.patch.object(UPD.sys, "platform", "win32"):
            if not UPD.can_self_update(install):
                return False, "Windows, thu muc portable ghi duoc ma can_self_update False"
        if not UPD.is_writable(install):
            return False, "thu muc tam ghi duoc ma is_writable False"
        if UPD.is_writable(os.path.join(tmp, "khong-co")):
            return False, "thu muc khong ton tai ma is_writable True"
        # /tmp tren VM nay chi 512 MB (< san 700 MB) nen kiem tra dung
        # luong phai dung thu muc tren o dia lon, khong phai /tmp.
        # realfix C (D7): KHONG dung ~ (nay la home tam tren /tmp) va KHONG ghi vao
        # ho so that cua user -> dung o dia chua ma nguon (lon, cua test).
        room_dir = tempfile.mkdtemp(prefix=".sdp_room_", dir=ROOT)
        try:
            if not UPD.has_room_for(0, room_dir):
                return False, "can 0 byte ma bao het cho"
            if UPD.has_room_for(10**15, room_dir):
                return False, "can 1 PB ma bao du cho"
        finally:
            shutil.rmtree(room_dir, ignore_errors=True)
        good = os.path.join(tmp, "du")
        os.makedirs(os.path.join(good, "_internal"))
        open(os.path.join(good, "SachDichPro.exe"), "wb").write(b"MZ" + b"\x00" * 100)
        open(os.path.join(good, "_internal", "base_library.zip"), "wb").write(_real_zip_bytes())
        if not UPD.payload_is_complete(good):
            return False, "payload du ma bao thieu"
        os.remove(os.path.join(good, "SachDichPro.exe"))
        if UPD.payload_is_complete(good):
            return False, "thieu exe ma bao du"
    return True, "ten staging/backup + gate Windows/frozen/dung luong"


fn_check("A-26: extract_payload ZIP dung -> du file", _t_extract_ok)
fn_check("A-26: extract_payload ZIP sai -> raise + xoa", _t_extract_bad)
fn_check("A-26: stage_update end-to-end (marker + payload)", _t_stage_end_to_end)
fn_check("A-26: staged_version cac truong hop bien", _t_staged_version_edges)
fn_check("A-26: duong dan staging + gate cap nhat", _t_paths_and_gates)


# ------------------------------------------------------------------ A-26: helper PowerShell
def _t_helper_script():
    with _isolate.tempdir() as tmp:
        script = UPD.write_updater_script(os.path.join(tmp, "staging"))
        raw = script.read_bytes()
        if raw[:3] != b"\xef\xbb\xbf":
            return False, "updater.ps1 thieu BOM UTF-8 (PS 5.1 doc sai duong dan co dau)"
        text = raw.decode("utf-8-sig")
        for needle in (
            "SachDichPro.exe",
            "_internal\\base_library.zip",
            "Wait-Process",
            "Move-WithRetry",
            "ROLLBACK FAILED",
            "the working build is at",
            "Start-Process",
        ):
            if needle not in text:
                return False, f"helper thieu: {needle}"
        if "PDFTranslate" in text or "VI-Translate" in text:
            return False, "helper con dinh brand VI-Translate"
    return True, "updater.ps1 co BOM + du buoc swap/rollback/relaunch"


def _t_helper_command():
    cmd = UPD.updater_command(
        os.path.join("C:", "staging", "updater.ps1"),
        1234,
        os.path.join("C:", "SachDichPro"),
        os.path.join("C:", "SachDichPro.update", "new"),
        os.path.join("C:", "log", "updater.log"),
    )
    if cmd[0] != "powershell.exe" or "-File" not in cmd:
        return False, f"lenh helper sai dau: {cmd[:3]}"
    if "-WindowStyle" not in cmd or "Hidden" not in cmd:
        return False, "helper phai chay an (Hidden)"
    if "1234" not in cmd or "SachDichPro" not in " ".join(cmd):
        return False, "lenh helper thieu doi so"
    src = inspect.getsource(UPD.launch_updater)
    # Docstring co nhac ten bay de giai thich - chi kiem tra PHAN CODE.
    body = src.split('"""', 2)[-1]
    body = "\n".join(line.split("#")[0] for line in body.splitlines())
    if "DETACHED_PROCESS" in body:
        return False, "launch_updater dung DETACHED_PROCESS (bay known: PS thoat 0 khong chay)"
    if "CREATE_NO_WINDOW" not in body:
        return False, "launch_updater thieu CREATE_NO_WINDOW"
    return True, "lenh PS du doi so + khong dung DETACHED_PROCESS"


def _t_update_state_linux():
    st = UPD.update_state("1.6.4")
    if st["status"] != "unsupported":
        return False, f"Linux phai unsupported, duoc {st['status']}"
    if "releases" not in st["url"]:
        return False, "unsupported phai tra link trang Releases"
    return True, "Linux -> unsupported + link Releases"


fn_check("A-26: helper PowerShell du buoc + BOM", _t_helper_script)
fn_check("A-26: lenh helper + bay DETACHED_PROCESS", _t_helper_command)
fn_check("A-26: update_state tren Linux -> unsupported", _t_update_state_linux)


# ------------------------------------------------------------------ A-28: checklist payload
def _fake_dist(root, missing=(), empty_files=(), fake_files=()):
    """Dung cay dist/SachDichPro gia (Windows) theo checklist.

    Mac dinh dung file THAT (exe/DLL co magic 'MZ', base_library.zip
    mo duoc, traineddata 200 KB, thu muc co 200 KB file that) vi
    checklist gio kiem tra NOI DUNG that, khong chi ton tai (R3-B):
    cay gia toan file 1 byte cua test cu gio bi bat het.
    ``fake_files``: cac muc viet noi dung GIA (exe text, zip khong
    phai ZIP, traineddata 50 byte, thu muc chi co 1 byte) de kiem
    tra checklist bat duoc tung loai gia."""
    for entry in UPD.build_payload_entries():
        if entry in missing:
            continue
        target = os.path.join(root, *entry.split("/"))
        if "*" in entry:
            target = os.path.join(root, "_internal", "python312.dll")
        if entry.endswith(".traineddata"):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"x" * 50)
                else:
                    f.write(b"x" * 200000)
        elif entry.endswith(".onnx"):
            # Mo hinh OCR CJK: that >= 1 MB (nho nhat app dung ~9.9 MB).
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"<html>404</html>")
                else:
                    f.write(b"x" * 1100000)
        elif entry.endswith(("model.bin", ".model", ".json")):
            # v1.6.6 dich offline: model.bin that ~76.8 MB (san 5 MB),
            # sentencepiece.model/shared_vocabulary.json ~0.8-1 MB (san 100 KB).
            os.makedirs(os.path.dirname(target), exist_ok=True)
            size = (
                5_100_000
                if entry.endswith("model.bin")
                else 200_000
                if entry.endswith(("sentencepiece.model", "sentencepiece.bpe.model", "shared_vocabulary.json"))
                else 200
            )
            with open(target, "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"<html>404</html>")
                elif entry.endswith(".json"):
                    f.write(b'{"pad": "' + b"x" * size + b'"}')
                else:
                    f.write(b"x" * size)
        elif entry.endswith(".yaml"):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"x")
                else:
                    f.write(b"Global:\n  text_score: 0.5\n" * 40)
        elif entry.endswith((".exe", ".dll")):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"not-a-pe-file")
                else:
                    f.write(b"MZ" + b"\x00" * 1000)
        elif entry.endswith(".zip"):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if entry in empty_files:
                open(target, "wb").close()
            elif entry in fake_files:
                with open(target, "wb") as f:
                    f.write(b"not a zip")
            else:
                with zipfile.ZipFile(target, "w") as z:
                    z.writestr("x", b"y")
        else:
            os.makedirs(target, exist_ok=True)
            with open(os.path.join(target, "real.dat"), "wb") as f:
                if entry in empty_files:
                    f.write(b"")
                elif entry in fake_files:
                    f.write(b"x")
                else:
                    f.write(b"x" * 200000)
    return root


def _t_checklist_full():
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(os.path.join(tmp, "SachDichPro"))
        missing = UPD.check_build_payload(dist)
        if missing:
            return False, f"cay du ma bao thieu: {missing}"
        n = len(UPD.build_payload_entries())
        if n < 15:
            return False, f"checklist chi co {n} muc (< 15)"
    return True, f"checklist {len(UPD.build_payload_entries())} muc, cay du -> pass"


def _t_checklist_each_missing():
    entries = UPD.build_payload_entries()
    bad = []
    for entry in entries:
        with _isolate.tempdir() as tmp:
            dist = _fake_dist(os.path.join(tmp, "SachDichPro"), missing=(entry,))
            missing = UPD.check_build_payload(dist)
            if not any(entry.split("/")[0] in m or entry in m for m in missing):
                bad.append(entry)
    if bad:
        return False, f"thieu file nhung checklist khong bat: {bad}"
    return True, f"thieu tung muc trong {len(entries)} muc -> deu bi bat + ke ten"


def _t_checklist_fake_onnx():
    """Mo hinh OCR CJK tai do (trang HTML 16 byte) phai bi bat."""
    allx = [e for e in UPD.build_payload_entries() if e.endswith(".onnx")]
    ents = [e for e in allx if "/rapidocr/models/" in e]
    lay = [e for e in allx if "/layout_models/" in e]
    # fix45 (chat luong truoc): det medium + rec medium + rec small + 2 rec v5 = 5.
    if len(ents) != 5:
        return False, f"checklist co {len(ents)} mo hinh RapidOCR .onnx (can 5)"
    # fix45: + 1 mo hinh bo cuc DocLayout-YOLO, khong tinh vao 5 mo hinh CJK.
    if len(lay) != 1 or len(allx) != 6:
        return False, f"mo hinh bo cuc trong checklist: {lay} (tong .onnx {len(allx)}, can 6)"
    for e in (ents[0], lay[0]):
        with _isolate.tempdir() as tmp:
            dist = _fake_dist(os.path.join(tmp, "SachDichPro"), fake_files=(e,))
            missing = UPD.check_build_payload(dist)
            if not any(e in m and "byte" in m for m in missing):
                return False, f"mo hinh gia {e} khong bi bat: {missing}"
    return True, "mo hinh .onnx gia 16 byte (CJK + bo cuc) -> bi bat, ke ten"


def _t_checklist_fake_offline_model():
    """N5 (user 2026-11-24 23:07): mo hinh dich offline KHONG dong goi nua.
    Checklist: (1) khong con muc model.bin nao; (2) 2 file nho cua VinAI CT2
    (app/model_data) bat buoc + file gia (HTML 16 byte) bi bat; (3) cay co
    _internal/offline_models (mo hinh lot vao ban phat hanh) -> bi bat."""
    ents = [e for e in UPD.build_payload_entries() if e.endswith("model.bin")]
    if ents:
        return False, f"checklist van doi mo hinh dong goi: {ents}"
    md = [e for e in UPD.build_payload_entries() if "/app/model_data/" in e]
    if sorted(md) != ["_internal/app/model_data/vinai_config.json",
                      "_internal/app/model_data/vinai_shared_vocabulary.json"]:
        return False, f"checklist model_data sai: {md}"
    bad = []
    for e in md + [e for e in UPD.build_payload_entries() if e.endswith(("sentencepiece.model", "sentencepiece.bpe.model"))]:
        with _isolate.tempdir() as tmp:
            dist = _fake_dist(os.path.join(tmp, "SachDichPro"), fake_files=(e,))
            missing = UPD.check_build_payload(dist)
            if not any(e in m for m in missing):
                bad.append(e)
    if bad:
        return False, f"file gia khong bi bat: {bad}"
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(os.path.join(tmp, "SachDichPro"))
        if UPD.check_build_payload(dist):
            return False, f"cay du ma checklist bao thieu: {UPD.check_build_payload(dist)}"
        os.makedirs(os.path.join(dist, "_internal", "offline_models", "en_vi", "model"))
        open(os.path.join(dist, "_internal", "offline_models", "en_vi", "model", "model.bin"), "wb").write(b"x" * 10)
        missing = UPD.check_build_payload(dist)
        if not any("_internal/offline_models" in m and "CAM" in m for m in missing):
            return False, f"mo hinh lot vao dist khong bi bat: {missing}"
    return True, "0 muc model.bin; model_data gia -> bi bat; _internal/offline_models -> bi CAM"


def _t_checklist_empty_file():
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(os.path.join(tmp, "SachDichPro"), empty_files=("SachDichPro.exe",))
        missing = UPD.check_build_payload(dist)
        if not any("SachDichPro.exe" in m for m in missing):
            return False, "exe 0 byte ma checklist pass"
    return True, "exe 0 byte -> bi bat"


fn_check("A-28: checklist du cay -> pass (>=15 muc)", _t_checklist_full)
fn_check("CJK: checklist bat mo hinh .onnx gia", _t_checklist_fake_onnx)
fn_check("N5: checklist KHONG dong goi mo hinh dich offline, bat model_data gia + CAM offline_models", _t_checklist_fake_offline_model)
fn_check("A-28: checklist bat tung file thieu", _t_checklist_each_missing)
fn_check("A-28: checklist bat file 0 byte", _t_checklist_empty_file)


# ------------------------------------------------------------------ A-28: ZIP top-level
def _t_zip_layout():
    with _isolate.tempdir() as tmp:
        src = os.path.join(tmp, "SachDichPro")
        os.makedirs(os.path.join(src, "_internal"))
        open(os.path.join(src, "SachDichPro.exe"), "wb").write(b"x")
        open(os.path.join(src, "_internal", "base_library.zip"), "wb").write(b"x")
        # Cach MOI (workflow): nen NOI DUNG thu muc - exe o top-level.
        new_zip = os.path.join(tmp, "new.zip")
        with zipfile.ZipFile(new_zip, "w") as z:
            for dirpath, _dirs, files in os.walk(src):
                for fn in files:
                    full = os.path.join(dirpath, fn)
                    z.write(full, os.path.relpath(full, src))
        names = zipfile.ZipFile(new_zip).namelist()
        if "SachDichPro.exe" not in names:
            return False, f"ZIP moi khong co exe o top-level: {names}"
        if any(n.startswith("SachDichPro/") for n in names):
            return False, f"ZIP moi van boc 1 lop: {names}"
        # Cach CU (loi): nen CA thu muc - giai nen ra 1 lop thua.
        old_zip = os.path.join(tmp, "old.zip")
        with zipfile.ZipFile(old_zip, "w") as z:
            for dirpath, _dirs, files in os.walk(src):
                for fn in files:
                    full = os.path.join(dirpath, fn)
                    z.write(full, os.path.join("SachDichPro", os.path.relpath(full, src)))
        old_names = zipfile.ZipFile(old_zip).namelist()
        if not all(n.startswith("SachDichPro/") for n in old_names):
            return False, "doi chung cach cu khong boc lop nhu mo ta"
    return True, "ZIP moi: exe top-level; ZIP cu: boc 1 lop (loi da sua)"


def _t_workflow_zip_step():
    text = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    m = re.search(r"Compress-Archive[^\n]*", text)
    if not m:
        return False, "workflow khong co buoc Compress-Archive"
    if "dist\\SachDichPro\\*" not in m.group(0) and "dist/SachDichPro/*" not in m.group(0):
        return False, f"workflow van nen ca thu muc: {m.group(0)}"
    return True, "workflow nen dist\\SachDichPro\\* (noi dung, khong boc lop)"


fn_check("A-28: ZIP moi exe o top-level (doi chung ZIP cu)", _t_zip_layout)
fn_check("A-28: workflow nen noi dung thu muc", _t_workflow_zip_step)


# ------------------------------------------------------------------ A-29: workflow CI + gate
def _workflow():
    import yaml

    with open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _t_workflow_parses():
    try:
        wf = _workflow()
    except Exception as e:  # noqa
        return False, f"YAML loi: {e}"
    if "jobs" not in wf or "build" not in wf["jobs"] or "publish" not in wf["jobs"]:
        return False, "thieu job build/publish"
    return True, "YAML parse duoc, du job build/publish"


def _t_workflow_test_job():
    wf = _workflow()
    if "test" not in wf["jobs"]:
        return False, "khong co job test"
    steps_text = "\n".join(str(s.get("run", "")) for s in wf["jobs"]["test"]["steps"])
    for needle in ("pip check", "ruff check", "git show --check", "test_logic.py"):
        if needle not in steps_text:
            return False, f"job test thieu: {needle}"
    if "test_real_world.py" in steps_text:
        return False, "job test chay test_real_world (phu thuoc mang, de flaky)"
    build = wf["jobs"]["build"]
    if "test" not in (build.get("needs") or []):
        return False, "job build khong needs test (test hong van build)"
    return True, "job test: pip check + ruff + diff --check + suite; build needs test"


def _t_workflow_version_sync_kept():
    wf = _workflow()
    if "Kiem tra version" not in str(wf["jobs"]["build"]["steps"]):
        return False, "mat buoc kiem tra version dong bo (A-02)"
    text = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    # Tag trong workflow phai khop VERSION hien tai (doc dong, khong ghim
    # cung so version: V4 bump 1.6.4 -> 1.6.5 tung lam check cu (ghim
    # "v1.6.4") fail tren CI run #21 mac du moi thu da dong bo dung).
    from app.config import VERSION

    if f"tag_name: v{VERSION}" not in text:
        return False, f"tag_name workflow khong khop VERSION hien tai (v{VERSION})"
    if wf["jobs"]["publish"].get("needs") != ["build"]:
        return False, "job publish khong needs build (A-03)"
    return True, f"version-sync + tag v{VERSION} + publish needs build con nguyen"


def _t_workflow_release_gate():
    wf = _workflow()
    steps_text = "\n".join(str(s.get("run", "")) for s in wf["jobs"]["build"]["steps"])
    for needle in ("test_export_layout.py", "test_e2e.py", "check_build_payload"):
        if needle not in steps_text:
            return False, f"gate phat hanh thieu: {needle}"
    return True, "gate: export_layout + e2e + payload checklist truoc publish"


def _t_workflow_step_order():
    """Thu tu buoc build phai dung: copy Tesseract -> checklist ->
    smoke -> gate -> nen ZIP -> SHA-256 -> upload. Checklist truoc
    khi copy Tesseract thi luc nao cung fail (loi tung mac)."""
    wf = _workflow()
    names = [str(s.get("name", "")) for s in wf["jobs"]["build"]["steps"]]
    idx = {}
    for key in (
        "Gom Tesseract",
        "Kiem tra payload",
        "Smoke test",
        "Gate phat hanh",
        "Nen thanh file ZIP",
        "Tao file SHA-256",
        "Tai len ZIP",
    ):
        found = [i for i, n in enumerate(names) if key in n]
        if not found:
            return False, f"thieu buoc build: {key}"
        idx[key] = found[0]
    order = [
        "Gom Tesseract",
        "Kiem tra payload",
        "Smoke test",
        "Gate phat hanh",
        "Nen thanh file ZIP",
        "Tao file SHA-256",
        "Tai len ZIP",
    ]
    for a, b in zip(order, order[1:]):
        if idx[a] > idx[b]:
            return False, f"thu tu sai: {a} phai truoc {b}"
    return True, "thu tu build: copy tess -> checklist -> smoke -> gate -> zip -> sha256"


fn_check("A-29: workflow YAML parse duoc", _t_workflow_parses)
fn_check("A-29: job test chay pip check/ruff/diff/test", _t_workflow_test_job)
fn_check("A-29: version-sync + tag + tach job con nguyen", _t_workflow_version_sync_kept)
fn_check("A-29: gate phat hanh 6 buoc truoc publish", _t_workflow_release_gate)
fn_check("A-29: thu tu buoc build dung (copy tess -> checklist...)", _t_workflow_step_order)


# ------------------------------------------------------------------ A-32: SHA-256 + chua ky so
def _t_workflow_sha256():
    text = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    if ".sha256" not in text:
        return False, "workflow khong tao file .sha256"
    if "Get-FileHash" not in text and "sha256sum" not in text:
        return False, "workflow khong tinh hash that"
    publish = text.split("publish:")[-1]
    if "SachDichPro-Windows-portable.zip.sha256" not in publish:
        return False, "job publish khong dinh kem file .sha256"
    if publish.count("sha256") < 2:
        return False, "publish khong co buoc doi chieu SHA-256 truoc khi dang"
    return True, "tao .sha256 + doi chieu truoc publish + dinh kem release"


def _t_readme_codesign():
    text = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    for needle in ("chưa ký số", "Smart App Control", "SHA-256", "Get-FileHash"):
        if needle not in text:
            return False, f"README thieu: {needle}"
    return True, "README ghi chua ky so + huong dan kiem tra SHA-256"


fn_check("A-32: workflow tao + doi chieu + dinh kem .sha256", _t_workflow_sha256)
fn_check("A-32: README ghi chua ky so + kiem tra SHA-256", _t_readme_codesign)


# ------------------------------------------------------------------ A-33: tessdata 1 nguon
def _tessdata_from_ps1():
    text = open(os.path.join(ROOT, "install_tesseract.ps1"), encoding="utf-8").read()
    m = re.search(r"\$langs\s*=\s*@\(([^)]*)\)", text)
    if not m:
        return None, "khong tim thay $langs trong install_tesseract.ps1"
    return [s.strip().strip('"').strip("'") for s in m.group(1).split(",")], None


def _t_tessdata_sync():
    langs, err = _tessdata_from_ps1()
    if err:
        return False, err
    if list(langs) != list(UPD.TESSDATA_LANGS):
        return False, f"PS1 {langs} != update.py {list(UPD.TESSDATA_LANGS)}"
    text = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    if "install_tesseract.ps1" not in text:
        return False, "workflow khong doc danh sach tu install_tesseract.ps1"
    if re.search(r'@\("vie",\s*"eng"', text):
        return False, "workflow van hardcode danh sach ngon ngu rieng"
    return True, f"1 nguon: install_tesseract.ps1 {langs} == update.py"


fn_check("A-33: tessdata 1 nguon (PS1 == update.py)", _t_tessdata_sync)


# ------------------------------------------------------------------ A-28: pin dependency
def _t_requirements_pinned():
    lines = []
    for raw in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    if not lines:
        return False, "requirements.txt rong"
    unpinned = [ln for ln in lines if "==" not in ln]
    if unpinned:
        return False, f"chua pin: {unpinned}"
    return True, f"{len(lines)} dep deu pin =="


def _t_pyinstaller_pinned():
    text = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    m = re.search(r"pyinstaller==([0-9.]+)", text)
    if not m:
        return False, "workflow khong pin PyInstaller"
    return True, f"PyInstaller pin =={m.group(1)}"


fn_check("A-28: requirements.txt pin == het", _t_requirements_pinned)
fn_check("A-28: workflow pin PyInstaller", _t_pyinstaller_pinned)


# ------------------------------------------------------------------ R3-C: hoi quy vong ra soat dong goi (v1.6.5)
def _t_is_newer_prerelease():
    cases = [
        ("v1.6.5", "1.6.5-beta", True),  # ban chinh thuc > beta cung so
        ("v1.6.5-beta", "1.6.5", False),
        ("v1.6.5-beta", "1.6.4", True),
        ("v1.6.5+build", "1.6.5-beta", True),  # hau to build khong phai prerelease
        ("v1.6.5-beta", "1.6.5-beta", False),
    ]
    for cand, cur, want in cases:
        if UPD.is_newer(cand, cur) != want:
            return False, f"is_newer({cand}, {cur}) != {want}"
    if UPD.version_parts("v1.6.5-beta") != (1, 6, 5):
        return False, "version_parts doi kieu tra ve (test cu phu thuoc (1, 6, 5))"
    return True, "beta < release cung so; +build khong tinh la beta"


def _t_update_state_stale_staged():
    _set_api("/latest-old")  # khong co ban moi hon -> up-to-date neu staging cu bi bo qua
    orig_platform, orig_install = sys.platform, UPD.install_directory
    try:
        sys.platform = "win32"
        with _isolate.tempdir() as tmp:
            install = os.path.join(tmp, "SachDichPro")
            os.makedirs(install)
            UPD.install_directory = lambda: install
            staging = UPD.staging_directory(install)
            payload = UPD.staged_payload(install)
            payload.mkdir(parents=True)
            (payload / "SachDichPro.exe").write_bytes(b"MZ" + b"\x00" * 100)
            (payload / "_internal").mkdir(exist_ok=True)
            (payload / "_internal" / "base_library.zip").write_bytes(_real_zip_bytes())
            (staging / UPD.STAGED_MARKER).write_text("v1.6.4", encoding="utf-8")
            st = UPD.update_state("1.6.5")
            if st["status"] == "staged":
                return False, f"staging cu v1.6.4 van duoc moi cai (downgrade): {st}"
            if st["status"] != "up-to-date":
                return False, f"staging cu phai roi ve up-to-date, duoc {st['status']}"
            (staging / UPD.STAGED_MARKER).write_text("v1.6.6", encoding="utf-8")
            st = UPD.update_state("1.6.5")
            if st["status"] != "staged" or st["tag"] != "v1.6.6":
                return False, f"staging moi v1.6.6 phai duoc moi cai, duoc {st}"
    finally:
        sys.platform = orig_platform
        UPD.install_directory = orig_install
        os.environ.pop(UPD.API_ENV_VAR, None)
    return True, "staging cu bi bo qua; staging moi van duoc moi"


def _t_helper_prechecks():
    text = UPD.UPDATER_SCRIPT
    staged_check = text.find("Test-Payload $Staged")
    move_old = text.find("Move-WithRetry $Install $Backup")
    if staged_check < 0:
        return False, "helper khong kiem tra payload staged truoc khi doi ban cu"
    if move_old < 0 or staged_check > move_old:
        return False, "kiem tra staged phai dung TRUOC khi doi ban cu di"
    if "Get-Process -Id $ProcessId" not in text or "still running after 120s" not in text:
        return False, "helper khong dung lai khi app van chay sau 120s"
    branch = text.split("still running after 120s")[1].split("exit 1")[0]
    if "Relaunch" in branch:
        return False, "app van chay ma helper van Relaunch (mo instance thu 2)"
    return True, "pre-verify staged + dung khi app van chay, khong relaunch"


def _t_check_env_langs_and_dnd():
    text = open(os.path.join(ROOT, "check_env.py"), encoding="utf-8").read()
    for lang in UPD.TESSDATA_LANGS:
        if f'"{lang}"' not in text:
            return False, f"check_env khong canh bao goi '{lang}'"
    if "tkinterdnd2" not in text:
        return False, "check_env khong kiem tra tkinterdnd2 (dep bat buoc)"
    # Chay THAT check_env.py (khong chi doc source): no import that tung
    # thu vien, goi tesseract --list-langs that, kiem tra Tk that.
    proc = subprocess.run(
        [sys.executable, "check_env.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        return False, f"check_env.py that exit {proc.returncode}: {proc.stdout[-300:]}"
    out = proc.stdout
    dnd = [ln for ln in out.splitlines() if "tkinterdnd2" in ln]
    if not dnd or "[OK]" not in dnd[0]:
        return False, f"check_env that khong bao [OK] tkinterdnd2: {dnd}"
    # fra: hoac canh bao thieu, hoac nam trong danh sach goi da cai
    # (may nao da cai fra thi khong canh bao nua - ca 2 deu dung).
    if "Chua co goi 'fra'" not in out:
        m = re.search(r"Goi ngon ngu da cai.*", out)
        if not m or "fra" not in m.group(0):
            return False, "check_env that khong bao gi ve goi fra"
    return True, "check_env that: exit 0, tkinterdnd2 [OK], co bao ve fra"


def _t_build_bat_tess_priority():
    text = open(os.path.join(ROOT, "build.bat"), encoding="utf-8").read()
    step6 = text[text.index("[6/8]") :]
    sets = re.findall(r"^.*set TESS_DIR=\S.*$", step6, re.M)
    if len(sets) != 5:  # 4 duong dan quen thuoc + fallback `where`
        return False, f"buoc 6 co {len(sets)} dong set TESS_DIR (can 5)"
    for line in sets:
        if "if not defined TESS_DIR" not in line:
            return False, f"dong set khong co guard first-match-wins: {line.strip()}"
    xcopy_line = [ln for ln in step6.splitlines() if "xcopy" in ln]
    if not xcopy_line or "/Y" not in xcopy_line[0]:
        return False, "xcopy thieu /Y (se dung hoi ghi de khi chay lai build)"
    if 'if not exist "dist\\SachDichPro\\tesseract"' in text:
        return False, "van bo qua copy khi dist da co tesseract (goi moi khong vao bundle)"
    # Mo phong THAT logic uu tien bang cac dong da doc tu build.bat
    # (khong the chay .bat tren Linux): may co ca ban cai chuan lan
    # scoop thi phai chon ban cai chuan; chi co scoop thi dung scoop.
    cands = []
    for line in sets:
        if "%%~dpT" in line:  # fallback `where`, chi chay khi chua co gi
            continue
        cands.append(line.split("set TESS_DIR=", 1)[1].strip())
    if len(cands) != 4:
        return False, f"doc duoc {len(cands)} duong dan ung vien (can 4)"
    for fake_exists, want in (
        (
            {
                "C:\\Program Files\\Tesseract-OCR": True,
                "C:\\Program Files (x86)\\Tesseract-OCR": False,
                "%LOCALAPPDATA%\\Programs\\Tesseract-OCR": False,
                "%USERPROFILE%\\scoop\\apps\\tesseract\\current": True,
            },
            "C:\\Program Files\\Tesseract-OCR",
        ),
        (
            {
                "C:\\Program Files\\Tesseract-OCR": False,
                "C:\\Program Files (x86)\\Tesseract-OCR": False,
                "%LOCALAPPDATA%\\Programs\\Tesseract-OCR": False,
                "%USERPROFILE%\\scoop\\apps\\tesseract\\current": True,
            },
            "%USERPROFILE%\\scoop\\apps\\tesseract\\current",
        ),
    ):
        winner = None
        for cand in cands:
            if winner is None and fake_exists.get(cand):
                winner = cand
        if winner != want:
            return False, f"mo phong buoc 6: chon {winner}, can {want}"
    return True, "first-match-wins (nhu build.ps1) + xcopy /Y luon refresh"


def _t_pyinstaller_pinned_local():
    wf = open(os.path.join(ROOT, ".github/workflows/build-windows.yml"), encoding="utf-8").read()
    m = re.search(r"pyinstaller==([0-9.]+)", wf)
    if not m:
        return False, "workflow khong pin PyInstaller"
    pin = f"pyinstaller=={m.group(1)}"
    for name in ("build.bat", "build.ps1"):
        text = open(os.path.join(ROOT, name), encoding="utf-8").read()
        if pin not in text:
            return False, f"{name} khong pin {pin} (build local troi version)"
    return True, f"build.bat + build.ps1 + workflow deu pin {pin}"


def _t_install_tesseract_validates_download():
    text = open(os.path.join(ROOT, "install_tesseract.ps1"), encoding="utf-8").read()
    if "Length -lt 100000" not in text:
        return False, "khong kiem tra kich thuoc file traineddata sau khi tai"
    if "Remove-Item $file" not in text:
        return False, "file tai do khong bi xoa de tai lai"
    return True, "tai xong kiem tra >100KB + xoa file hong"


def _t_requirements_lxml_direct():
    import importlib
    import importlib.metadata as _md

    req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
    m = re.search(r"^lxml==([0-9.]+)", req, re.M)
    if not m:
        return False, "requirements.txt thieu lxml (office.py import truc tiep)"
    office = open(os.path.join(ROOT, "app/office.py"), encoding="utf-8").read()
    if "from lxml import etree" not in office:
        return False, "office.py khong con import lxml (test het y nghia)"
    # Kiem THAT: import duoc lxml trong venv va ban cai dung ban pin.
    try:
        importlib.import_module("lxml.etree")
    except ImportError as e:
        return False, f"khong import duoc lxml.etree trong venv: {e}"
    try:
        installed = _md.version("lxml")
    except Exception as e:  # noqa
        return False, f"khong doc duoc ban lxml da cai: {e}"
    if installed != m.group(1):
        return False, f"requirements pin lxml=={m.group(1)} nhung venv co {installed}"
    return True, f"lxml pin truc tiep, venv cai dung {installed}, import duoc"


def _t_readme_facts_r3():
    text = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    # So ma loi lay THAT tu app/error_codes (khong ghim cung "29"):
    # them ma moi thi README phai doi theo, test se bao ngay.
    n_codes = len(ECODES.ERROR_CODES)
    if "26 mã lỗi" in text:
        return False, "README van ghi 26 ma loi (da co them ma moi)"
    if f"{n_codes} mã lỗi" not in text:
        return False, f"README ghi sai so ma loi (code co {n_codes})"
    if "dùng tự do cho mục đích cá nhân" in text:
        return False, "README van con cau cu sai ve AGPL"
    if "vie/eng/chi_sim/jpn/kor/fra" not in text:
        return False, "README huong dan build thieu goi fra"
    if "/".join(UPD.TESSDATA_LANGS) not in text:
        return False, "README khong liet ke du danh sach tessdata"
    # Cau truc ma nguon phai ke DU moi module app/*.py that co (tru
    # __init__.py) - them module moi ma quen ghi README thi test bao.
    struct = text[text.index("## Cấu trúc mã nguồn") :]
    app_dir = os.path.join(ROOT, "app")
    missing = [
        f
        for f in sorted(os.listdir(app_dir))
        if f.endswith(".py") and f != "__init__.py" and f not in struct
    ]
    if missing:
        return False, f"README cau truc ma nguon thieu: {missing}"
    # v1.6.6: dich offline DONG GOI SAN (ctranslate2) - README phai noi
    # dung su that moi: khong con bat "pip install argostranslate", co
    # script tai mo hinh + ghi cong giay phep CC-BY 4.0 cua OPUS-MT.
    if "pip install argostranslate" in text:
        return False, "README van bat cai argostranslate (dich offline da dong goi san)"
    if "Argos offline chỉ khi đã tự cài thêm" in text:
        return False, "README van noi Argos phai tu cai them"
    if "scripts/fetch_offline_models.py" not in text:
        return False, "README thieu lenh tai mo hinh dich offline"
    if "CC-BY 4.0" not in text or "OPUS-MT" not in text or "Tiedemann" not in text:
        return False, "README thieu ghi cong giay phep mo hinh offline (CC-BY 4.0)"
    if "File project cũ vẫn mở được" not in text:
        return False, "README bang loi .sach thieu cau mo file cu van duoc"
    return True, f"{n_codes} ma loi + du 6 goi tessdata + du module trong cau truc"


def _t_runpy_help_version():
    from app.config import VERSION

    for args, needle in ((["--help"], "SachDich Pro"), (["--version"], f"v{VERSION}")):
        proc = subprocess.run(
            [sys.executable, "run.py", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            return False, f"run.py {' '.join(args)} exit {proc.returncode}: {proc.stderr[-200:]}"
        if needle not in proc.stdout:
            return False, f"run.py {' '.join(args)} khong in {needle!r}"
    return True, "--help/--version thoat 0, khong mo GUI"


fn_check("R3-C: is_newer beta < release cung so", _t_is_newer_prerelease)
fn_check("R3-C: update_state bo qua staging cu (khong downgrade)", _t_update_state_stale_staged)
fn_check("R3-C: helper pre-verify staged + dung khi app van chay", _t_helper_prechecks)
fn_check("R3-C: check_env du 6 goi tessdata + tkinterdnd2", _t_check_env_langs_and_dnd)
fn_check("R3-C: build.bat uu tien Tesseract + xcopy /Y", _t_build_bat_tess_priority)
fn_check("R3-C: PyInstaller pin giong nhau 3 cho", _t_pyinstaller_pinned_local)
fn_check("R3-C: install_tesseract kiem tra file tai ve", _t_install_tesseract_validates_download)
fn_check("R3-C: requirements pin truc tiep lxml", _t_requirements_lxml_direct)
fn_check("R3-C: README so lieu dung (ma loi, 6 goi, du module)", _t_readme_facts_r3)
fn_check("R3-C: run.py --help/--version khong mo GUI", _t_runpy_help_version)


# ------------------------------------------------------------------ R3-B: checklist + payload KIEM THAT (vong ra soat)
def _t_checklist_fake_exe():
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(os.path.join(tmp, "SachDichPro"), fake_files=("SachDichPro.exe",))
        missing = UPD.check_build_payload(dist)
        if not any("SachDichPro.exe" in m and "PE" in m for m in missing):
            return False, f"exe text (khong phai PE) ma checklist pass: {missing}"
    return True, "exe khong co magic MZ -> bi bat + ke ten"


def _t_checklist_fake_zip():
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(
            os.path.join(tmp, "SachDichPro"),
            fake_files=("_internal/base_library.zip",),
        )
        missing = UPD.check_build_payload(dist)
        if not any("base_library.zip" in m and "ZIP" in m for m in missing):
            return False, f"zip gia ma checklist pass: {missing}"
    return True, "base_library.zip khong mo duoc -> bi bat + ke ten"


def _t_checklist_fake_dll_traineddata_dir():
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(
            os.path.join(tmp, "SachDichPro"),
            empty_files=("_internal/python*.dll",),
            fake_files=(
                "tesseract/tessdata/vie.traineddata",
                "_internal/pymupdf",
            ),
        )
        missing = UPD.check_build_payload(dist)
        want = ("python*.dll", "vie.traineddata", "pymupdf")
        bad = [w for w in want if not any(w in m for m in missing)]
        if bad:
            return False, f"khong bat duoc: {bad} (missing={missing})"
        if len(missing) != 3:
            return False, f"bat thua/thieu: {missing}"
    return True, "DLL 0 byte + traineddata 50 byte + thu muc 1 byte -> bi bat du 3"


def _t_checklist_old_fake_tree():
    # Cay gia KIỂU CU (toan file 1 byte + thu muc chi co file rac):
    # checklist cu tra [] (du) - checklist moi phai bat HET 21 muc.
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(
            os.path.join(tmp, "SachDichPro"),
            fake_files=tuple(UPD.build_payload_entries()),
        )
        missing = UPD.check_build_payload(dist)
        if len(missing) != len(UPD.build_payload_entries()):
            return False, f"chi bat {len(missing)}/{len(UPD.build_payload_entries())}: {missing}"
    return True, "cay gia cu -> bat het 21/21 muc, ke ten tung muc"


def _t_checklist_require_tesseract_opt():
    tess = ("tesseract/tesseract.exe",) + tuple(
        f"tesseract/tessdata/{lang}.traineddata" for lang in UPD.TESSDATA_LANGS
    )
    with _isolate.tempdir() as tmp:
        dist = _fake_dist(os.path.join(tmp, "SachDichPro"), missing=tess)
        missing_full = UPD.check_build_payload(dist)
        if sorted(missing_full) != sorted(tess):
            return False, f"thieu tesseract ma bao: {missing_full}"
        missing_opt = UPD.check_build_payload(dist, require_tesseract=False)
        if missing_opt:
            return False, f"require_tesseract=False van bao thieu: {missing_opt}"
    return True, "thieu tesseract: mac dinh bat 7 muc; local (False) bo qua"


def _t_payload_complete_real_only():
    with _isolate.tempdir() as tmp:
        d = os.path.join(tmp, "p")
        os.makedirs(os.path.join(d, "_internal"))
        exe = os.path.join(d, "SachDichPro.exe")
        lib = os.path.join(d, "_internal", "base_library.zip")
        open(exe, "wb").write(b"fake-exe")
        open(lib, "wb").write(b"fake-lib")
        if UPD.payload_is_complete(d):
            return False, "exe text + zip gia ma payload_is_complete True"
        open(exe, "wb").write(b"MZ" + b"\x00" * 100)
        if UPD.payload_is_complete(d):
            return False, "exe that + zip gia ma payload_is_complete True"
        with zipfile.ZipFile(lib, "w") as z:
            z.writestr("x", b"y")
        if not UPD.payload_is_complete(d):
            return False, "exe that + zip that ma payload_is_complete False"
        os.remove(exe)
        if UPD.payload_is_complete(d):
            return False, "mat exe ma payload_is_complete True"
    return True, "chi exe PE + zip mo duoc moi tinh la du"


def _t_helper_test_payload_real():
    text = UPD.UPDATER_SCRIPT
    if "0x4D" not in text or "0x5A" not in text:
        return False, "Test-Payload khong kiem tra magic MZ cua exe"
    if "OpenRead" not in text:
        return False, "Test-Payload khong mo that base_library.zip de kiem tra"
    if "Test-Path -LiteralPath $exe" not in text and "Test-Path -LiteralPath" not in text:
        return False, "Test-Payload mat kiem tra ton tai"
    return True, "Test-Payload: MZ exe + OpenRead ZIP (khong chi Test-Path)"


def _t_build_ps1_tess_always_copy():
    text = open(os.path.join(ROOT, "build.ps1"), encoding="utf-8").read()
    if 'if ($tessDir -and -not (Test-Path "dist\\SachDichPro\\tesseract"))' in text:
        return (
            False,
            "build.ps1 van bo qua copy khi dist da co tesseract (goi moi khong vao bundle)",
        )
    if "Remove-Item" not in text or "Copy-Item $tessDir" not in text:
        return False, "build.ps1 thieu buoc xoa cu + copy moi Tesseract"
    return True, "build.ps1 luon xoa cu + copy moi (nhu build.bat)"


def _t_build_scripts_run_checklist():
    for name in ("build.bat", "build.ps1"):
        text = open(os.path.join(ROOT, name), encoding="utf-8").read()
        if "check_build_payload" not in text:
            return False, f"{name} khong chay checklist payload (build local khong kiem tra goi)"
        if "require_tesseract" not in text:
            return False, f"{name} khong phan biet build co/khong Tesseract"
    return True, "build.bat + build.ps1 deu chay check_build_payload (tesseract tuy chon local)"


def _t_build_scripts_smoke_fails_without_marker():
    # Smoke test phai FAIL khi khong co marker (may yeu mo cham hoac
    # app ket hop thoai loi), khong duoc chi canh bao roi van bao XONG.
    for name in ("build.bat", "build.ps1"):
        text = open(os.path.join(ROOT, name), encoding="utf-8").read()
        if "60 giay" not in text:
            return False, f"{name} smoke test khong doi toi 60 giay (van 8 giay co dinh)"
        if "sachdich_started" not in text:
            return False, f"{name} smoke test khong kiem tra marker"
    bat = open(os.path.join(ROOT, "build.bat"), encoding="utf-8").read()
    if "if errorlevel 2" not in bat or "exit /b 1" not in bat.split("if errorlevel 2")[1][:600]:
        return False, "build.bat het 60 giay khong marker ma khong exit 1"
    if "Chua xac nhan cua so chinh mo xong" in bat:
        return False, "build.bat van con nhanh canh bao marker roi bao XONG"
    ps1 = open(os.path.join(ROOT, "build.ps1"), encoding="utf-8").read()
    if "chua xac nhan mo xong trong 8 giay" in ps1:
        return False, "build.ps1 van con nhanh canh bao 8 giay roi bao XONG"
    # Buoc chay thu la buoc [8/8] co so (0-7 da danh so, khong duoc de
    # buoc cuoi khong so); khong con so 8 giay cu sot lai o dau.
    for name, text in (("build.bat", bat), ("build.ps1", ps1)):
        if "[8/8]" not in text:
            return False, f"{name} buoc chay thu khong co so [8/8]"
        if "8 giay" in text:
            return False, f"{name} van con chu '8 giay' cu (timeout cu da bo)"
    return True, "build.bat/ps1: doi 60 giay, khong marker -> LOI + dung build"


def _t_install_tesseract_validates_existing():
    text = open(os.path.join(ROOT, "install_tesseract.ps1"), encoding="utf-8").read()
    if "Length -lt 100000" not in text:
        return False, "khong kiem tra kich thuoc file traineddata sau khi tai"
    if "Remove-Item $file" not in text:
        return False, "file tai do khong bi xoa de tai lai"
    # File co san tu truoc cung phai qua kiem tra kich thuoc (R3-B):
    # nhan Test-Path la du thi file hong nho nam mai trong bundle.
    head = text.split("Invoke-WebRequest -Uri $url")[0]
    if "Length -ge 100000" not in head:
        return False, "file traineddata co san khong duoc kiem tra kich thuoc truoc khi tin"
    # Thong bao phai dung nghia: file co san thi "Da co goi", moi tai
    # xong thi "Da tai xong goi" (khong dung chung 1 cau cho ca 2).
    if '"      Da co goi ${lang}."' not in head:
        return False, "nhanh giu file co san khong in 'Da co goi'"
    if '"      Da tai xong goi ${lang}."' not in text:
        return False, "nhanh tai xong khong in 'Da tai xong goi'"
    return True, "tai xong + file co san deu kiem tra >100KB + xoa file hong"


def _t_check_env_tess_candidates():
    text = open(os.path.join(ROOT, "check_env.py"), encoding="utf-8").read()
    for needle in ("LOCALAPPDATA", "scoop"):
        if needle not in text:
            return False, f"check_env khong tim Tesseract o cho per-user ({needle})"
    return True, "check_env tim Tesseract ca Program Files + per-user + PATH"


fn_check("R3-B: checklist bat exe khong phai PE", _t_checklist_fake_exe)
fn_check("R3-B: checklist bat base_library.zip gia", _t_checklist_fake_zip)
fn_check(
    "R3-B: checklist bat DLL 0 byte + traineddata 50B + thu muc rac",
    _t_checklist_fake_dll_traineddata_dir,
)
fn_check("R3-B: checklist bat het cay gia cu (21/21)", _t_checklist_old_fake_tree)
fn_check(
    "R3-B: checklist require_tesseract=False (build local)",
    _t_checklist_require_tesseract_opt,
)
fn_check("R3-B: payload_is_complete chi nhan file that", _t_payload_complete_real_only)
fn_check("R3-B: helper Test-Payload kiem tra noi dung that", _t_helper_test_payload_real)
fn_check("R3-B: build.ps1 buoc 6 luon copy Tesseract", _t_build_ps1_tess_always_copy)
fn_check("R3-B: build.bat/ps1 chay checklist payload", _t_build_scripts_run_checklist)
fn_check(
    "R3-B: smoke test fail khi khong co marker (60 giay)",
    _t_build_scripts_smoke_fails_without_marker,
)
fn_check(
    "R3-B: install_tesseract kiem tra ca file co san",
    _t_install_tesseract_validates_existing,
)
fn_check("R3-B: check_env tim Tesseract ca cho per-user", _t_check_env_tess_candidates)


# ------------------------------------------------------------------ A-26: phan CHI kiem chung duoc tren Windows
# Ghi ro gioi han thay vi tuyen bo da kiem chung xong (xem docstring
# app/update.py): swap thu muc that + rollback khi file bi khoa +
# chay helper tu launcher chi chay duoc tren Windows frozen that.
print()
print("CHUA KIEM CHUNG DUOC TREN LINUX (can Windows that truoc khi bat updater):")
print(
    "  - Helper PowerShell swap that: SachDichPro/ -> .old -> ban moi vao cho, mo lai dung version"
)
print(
    "  - Rollback: khoa 1 file trong staged (gia lap antivirus) -> ban cu con nguyen (hash exe khong doi)"
)
print(
    "  - Launcher that goi launch_updater() roi dong app (bay DETACHED_PROCESS chi co tren Windows)"
)
print("  - Thu muc cha khong ghi duoc -> chi hien link trang Releases")
print()
print("CHUA KIEM CHUNG DUOC TREN LINUX (R3-C, can Windows that truoc khi tin han):")
print("  - Helper PowerShell: pre-verify staged + dung khi app van chay (chi doc script)")
print(
    "  - build.bat buoc 6 + install_tesseract.ps1 + pin PyInstaller (chi mo phong, chua chay that)"
)
print("  - Spec excludes easyocr/paddleocr/argostranslate/cv2 chua them (xem bao cao R3-C)")

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
