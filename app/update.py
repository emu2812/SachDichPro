"""Tu cap nhat SachDich Pro (Windows, ban dong goi) - A-26.

Y tuong hoc tu VI-Translate (AGPL-3.0): chi hoc co che, viet lai
clean-room - khong copy code, khong dung brand/logo cua ho.

Vi sao can helper rieng: app dong goi dang chay thi Windows khoa DLL
cua chinh no, nen app khong bao gio tu thay the minh truc tiep duoc.
Cach lam: tai ban moi ve, giai nen vao thu muc staging nam CANH thu
muc cai dat (doi ten trong cung o dia thi nhanh, khong phai copy),
roi mo mot helper PowerShell chay tach roi: doi app thoat -> doi thu
muc cu sang `.old` -> doi thu muc moi vao cho cu -> kiem tra payload
that -> loi thi rollback (xoa debris, doi `.old` ve) -> mo lai exe
-> xoa `.old`. Log ghi ra NGOAI thu muc cai (LOCALAPPDATA) de lan
swap khong xoa mat lich su.

Chi bat khi du 3 dieu kien: Windows + chay ban frozen + thu muc cha
ghi/doi ten duoc (thu bang file probe). Thieu 1 dieu thi GUI chi hien
link trang Releases de user tai tay.

Luu y kiem chung (ghi that, khong tuyen bo qua):
- Phan thuan (so version, staging, tai/giai nen, checklist) chay
  duoc tren Linux, co test hoi quy trong tests/test_apply_packaging.py.
- Phan swap thu muc CHI kiem chung duoc tren Windows that (helper la
  PowerShell + hanh vi khoa DLL cua Windows). Truoc khi bat updater
  cho user, phai chay thu tren Windows: swap thanh cong, co tinh pha
  staging thi rollback ve ban cu chay duoc, thu muc cha khong ghi
  duoc thi chi hien link.

Khong dung de cap nhat khi dang dich: GUI phai cho dich xong (hoac
user xac nhan) moi goi launch_updater() roi dong app.
"""

import fnmatch
import os
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.config import VERSION as APP_VERSION

REPOSITORY = "nhl00000000/SachDichPro"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
# Bien moi truong de QA tro API ve may chu local, luyen tai/swap that
# ma khong can phat hanh that. Khong dat tren may user.
API_ENV_VAR = "SACHDICHPRO_UPDATE_API"

# H8 (v1.6.7): ZIP portable doi TEN asset. Updater cu cua v1.6.5/v1.6.6
# chi tim dung "SachDichPro-Windows.zip"; khong thay -> url rong -> khong
# bao gio tu doi cho (v1.6.5 helper xoa ca thu muc .old = MAT du lieu
# nguoi dung). Nguoi dung ban cu len v1.6.7 bang Setup.exe (tu nhap du
# lieu tu thu muc ZIP cu) hoac giai nen tay. KHONG BAO GIO phat hanh lai
# asset ten cu "SachDichPro-Windows.zip" (tests/test_h8_asset_rename.py).
LEGACY_WINDOWS_ASSET = "SachDichPro-Windows.zip"
WINDOWS_ASSET = "SachDichPro-Windows-portable.zip"
# v1.6.7: ban CAI DAT that (Inno Setup). Ban da cai bang Setup tu cap nhat
# bang chinh Setup moi (chay im lang), ban ZIP/portable giu duong swap cu.
SETUP_ASSET = "SachDichPro-Setup.exe"
# Moi asset phat hanh deu co file "<asset>.sha256" kem theo (workflow).
SHA256_SUFFIX = ".sha256"
# Setup ghi file nay vao thu muc cai ([INI] trong installer/SachDichPro.iss):
# [Install] Mode=user|all. Khong co file = ban portable (giai nen ZIP).
INSTALL_INFO = "install-info.ini"
INSTALL_KINDS = ("portable", "user", "all")
# Ten mutex app giu suot thoi gian chay (run.py tao) - Setup/Uninstall dung
# AppMutex de biet app dang mo, khong ghi de file dang bi khoa. PHAI khop
# AppMutex trong installer/SachDichPro.iss (test_installer kiem tra).
APP_MUTEX_NAME = "SachDichPro_AppMutex"
# Tham so Setup cho lan cap nhat tu dong: im lang hoan toan, khong hop
# thoai, khong khoi dong lai may. /CURRENTUSER hoac /ALLUSERS them theo
# kieu cai dat dang co (giu dung cho cu, dung UsePreviousAppDir).
SETUP_SILENT_ARGS = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-")
# 2 file toi thieu de nhan ra 1 payload that (khong phai file tai do
# hay ZIP nham): exe + thu vien chuan cua PyInstaller.
REQUIRED_PAYLOAD = ("SachDichPro.exe", "_internal/base_library.zip")
STAGED_MARKER = "staged-version.txt"
STAGING_SUFFIX = ".update"
BACKUP_SUFFIX = ".old"
# Ban giai nen gap doi file ZIP, ban cu van nam tren dia cho toi khi
# swap xong: can toi thieu gap 4 lan dung luong tai, san toi thieu
# 700 MB cho truong hop API khong bao kich thuoc.
FREE_SPACE_FLOOR = 700_000_000

DOWNLOAD_CHUNK = 1 << 20

# Ngon ngu tessdata dong goi kem app (A-33). Danh sach nay la ban sao
# tren phia Python de kiem tra payload + test dong bo; NGUON DUY NHAT
# cho build la install_tesseract.ps1 (workflow doc tu do), test
# tests/test_apply_packaging.py se fail neu 2 cho lech nhau.
TESSDATA_LANGS = ("vie", "eng", "chi_sim", "jpn", "kor", "fra")


@dataclass(frozen=True)
class Release:
    """Mot ban phat hanh co the cai (tag + link tai + dung luong)."""

    tag: str
    url: str
    size: int
    # Link file "<asset>.sha256" cua release ("" = release khong co).
    sha256_url: str = ""
    # Ten asset (de biet la ZIP hay Setup.exe).
    asset: str = WINDOWS_ASSET


def _path(p):
    """Nhan ca str lan Path (GUI hay truyen str)."""
    return p if isinstance(p, Path) else Path(p)


# ------------------------------------------------------------------ version
def version_parts(tag: str) -> tuple:
    """Tach tag thanh so: "v1.6.5" -> (1, 6, 5).

    Nhan ca "1.6.5", "v1.6.5", "v1.6.5-beta". Raise ValueError neu
    khong phai so version (vd: "nightly") - check_for_update nho do
    ma loai tag khong phai version.
    """
    core = tag.strip().lstrip("vV").split("-", 1)[0].split("+", 1)[0]
    if not core:
        raise ValueError(f"khong phai tag version: {tag!r}")
    return tuple(int(p) for p in core.split("."))


def _version_key(tag: str) -> tuple:
    """Khoa so sanh version: (cac so, 1 neu la ban chinh thuc, 0 neu tien-phat-hanh).

    Ban chinh thuc moi hon ban tien-phat-hanh cung so version: 1.6.5 >
    1.6.5-beta (truoc day 2 tag nay bang nhau nen user dang dung beta
    khong bao gio duoc moi len ban chinh thuc). Hau to build (+build)
    khong tinh la tien-phat-hanh.
    """
    core = tag.strip().lstrip("vV").split("+", 1)[0]
    prerelease = "-" in core
    return (version_parts(tag), 0 if prerelease else 1)


def is_newer(candidate: str, current: str) -> bool:
    """So version theo so, dem du do dai, ban chinh thuc > beta cung so.

    So chuoi se sai: "1.9.0" sap xep tren "1.10.0" theo thu tu chu.
    """
    left, right = _version_key(candidate), _version_key(current)
    length = max(len(left[0]), len(right[0]))
    pad = (0,) * length
    return ((left[0] + pad)[:length], left[1]) > ((right[0] + pad)[:length], right[1])


def api_url() -> str:
    return os.environ.get(API_ENV_VAR) or RELEASES_API


def asset_for(kind: str) -> str:
    """Asset can tai cho kieu cai dat: Setup.exe cho ban da cai, ZIP cho portable."""
    return SETUP_ASSET if kind in ("user", "all") else WINDOWS_ASSET


# Ket qua lan kiem tra gan nhat: "ok" | "offline" | "blocked".
# "blocked" = GitHub tra 401/403/404 KHONG phai do gioi han luot (kho rieng
# tu, nguoi dung chua dang nhap) -> GUI phai noi ro, KHONG im lang "da moi nhat".
LAST_CHECK = "ok"


def _classify_http_error(exc) -> str:
    """401/404 hoac 403 khong phai rate-limit -> "blocked"; con lai -> "offline"."""
    resp = getattr(exc, "response", None)
    code = getattr(resp, "status_code", None)
    if code in (401, 404):
        return "blocked"
    if code == 403:
        headers = getattr(resp, "headers", None) or {}
        if str(headers.get("X-RateLimit-Remaining", "")).strip() == "0":
            return "offline"
        return "blocked"
    return "offline"


def latest_release(current: str = APP_VERSION, asset: str | None = None) -> Release | None:
    """Tra ve ban moi hon co asset Windows, hoac None. Khong bao gio raise.

    Mat mang la binh thuong nen phai im lang: moi loi - khong mang,
    bi gioi han, chua co release, tag khong phai version, asset chua
    tai xong - deu chi la "khong co ban moi". Neu tag moi hon nhung
    chua co asset Windows thi tra Release voi url rong de GUI biet ma
    hien link tai tay (thay vi bao "da moi nhat").
    """
    global LAST_CHECK
    LAST_CHECK = "ok"
    try:
        import requests

        # Repo public (2026-11-24): kho co the co release KHONG phai ban app
        # (tag mo hinh "models-v1", prerelease + make_latest=false). Khong tin
        # mu /releases/latest: lay danh sach release, CHI xet tag "v<so>",
        # khong draft/prerelease, chon so lon nhat; danh sach loi/rong -> moi
        # dung /latest va van loc tag "v".
        data = None
        try:
            data = _newest_app_release(requests)
        except Exception:  # noqa: BLE001 - roi ve /latest
            data = None
        if data is _NO_APP_RELEASE:
            # FIXT (cong PC that 2026-11-30): kho PUBLIC doc duoc, danh sach release
            # rong / chi co tag mo hinh -> CHUA co ban app nao -> "da moi nhat". Truoc
            # day roi ve /latest -> 404 -> "blocked" -> banner gia "Mở trang tải bản
            # mới" (khong co ban nao) / nhu kho rieng can dang nhap.
            return None
        if data is None:
            resp = requests.get(api_url(), timeout=10)
            try:
                resp.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                LAST_CHECK = _classify_http_error(exc)
                return None
            data = resp.json()
            if not is_app_tag(str(data.get("tag_name") or "")):
                return None
        tag = data["tag_name"]
        if not is_newer(tag, current):
            return None
        if asset is None:
            asset = asset_for(install_kind(install_directory()))
        assets = list(data.get("assets") or ())
        sha_url = ""
        for item in assets:
            if item.get("name") == asset + SHA256_SUFFIX:
                sha_url = item.get("browser_download_url") or ""
        for item in assets:
            if item.get("name") == asset:
                return Release(
                    tag,
                    item["browser_download_url"],
                    int(item.get("size") or 0),
                    sha_url,
                    asset,
                )
        return Release(tag, "", 0, "", asset)
    except Exception:  # noqa: BLE001 - kiem tra cap nhat khong duoc pha khoi dong
        if LAST_CHECK == "ok":
            LAST_CHECK = "offline"
        return None


def is_app_tag(tag: str) -> bool:
    """Tag ban app: "v" + so version (v1.6.7, v1.7.0-beta). Tag mo hinh
    ("models-v1"), "nightly"... -> False: khong bao gio bi coi la ban cap nhat."""
    if tag[:1] not in ("v", "V"):
        return False
    try:
        version_parts(tag)
    except ValueError:
        return False
    return True


# Danh sach release doc DUOC (HTTP 200) nhung khong co ban app (rong / chi models-v1).
_NO_APP_RELEASE = object()


def _newest_app_release(requests):
    """Release ban app moi nhat (is_app_tag, khong draft/prerelease) trong
    /releases?per_page=30, hoac None (URL API khong ket thuc /latest, danh sach
    rong hoac khong co ban app)."""
    url = api_url()
    if not url.endswith("/latest"):
        return None
    resp = requests.get(url[: -len("/latest")] + "?per_page=30", timeout=10)
    resp.raise_for_status()
    items = resp.json()
    if not isinstance(items, list):
        return None
    best = None
    for item in items:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = str(item.get("tag_name") or "")
        if not is_app_tag(tag):
            continue
        if best is None or is_newer(tag, best["tag_name"]):
            best = item
    return best if best is not None else _NO_APP_RELEASE


def check_for_update(current: str = APP_VERSION) -> str | None:
    """Tra ve tag moi hon, hoac None. Khong bao gio raise."""
    release = latest_release(current)
    return release.tag if release else None


# ------------------------------------------------------------------ vi tri
def install_directory() -> Path | None:
    """Thu muc ban one-folder dang chay, hoac None khi chay tu source.

    Chay tu source khong co thu muc nao de swap, nen moi noi hieu
    None la "ban nay khong tu cap nhat duoc".
    """
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


def install_kind(install: Path | None) -> str:
    """"portable" (giai nen ZIP), "user" (Setup cai rieng cho user) hoac
    "all" (Setup cai cho moi user, Program Files).

    Doc [Install] Mode trong install-info.ini do Setup ghi. File khong co,
    hong hoac gia tri la -> "portable" (an toan: duong swap cu chi dung khi
    thu muc cha ghi duoc, khong bao gio goi Setup voi kieu sai).
    """
    if install is None:
        return "portable"
    import configparser

    ini = _path(install) / INSTALL_INFO
    if not ini.is_file():
        return "portable"
    parser = configparser.ConfigParser()
    try:
        # Inno [INI] ghi bang WritePrivateProfileString (ANSI/UTF-16 tuy may):
        # chi co ASCII nen doc bytes roi giai ma ca 2 kieu.
        raw = ini.read_bytes()
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode(
            "utf-8-sig", errors="replace"
        )
        parser.read_string(text)
        mode = parser.get("Install", "Mode", fallback="").strip().lower()
    except Exception:  # noqa: BLE001 - file hong = khong phai ban cai
        return "portable"
    return mode if mode in ("user", "all") else "portable"


def updates_directory() -> Path:
    """Noi tai Setup.exe cua ban moi: %LOCALAPPDATA%\\SachDichPro\\updates
    (ghi duoc ca khi app cai trong Program Files)."""
    return log_path().parent / "updates"


def staging_directory(install: Path) -> Path:
    """Thu muc staging nam CANH thu muc cai (doi ten cung o dia).

    Dung thu muc tam he thong thi hay roi sang o dia khac, bien lan
    swap thanh copy ~150 MB trong luc app da dong va user khong thay
    gi xay ra.
    """
    install = _path(install)
    return install.parent / (install.name + STAGING_SUFFIX)


def staged_payload(install: Path) -> Path:
    return staging_directory(_path(install)) / "new"


def backup_directory(install: Path) -> Path:
    return _path(install).parent / (_path(install).name + BACKUP_SUFFIX)


def payload_is_complete(directory: Path) -> bool:
    """Ban staged chi dung duoc khi du file ma lan swap phu thuoc, VA
    file do la THAT: exe phai la PE (magic 'MZ'), base_library.zip
    phai mo duoc that. Chi kiem tra ton tai thi payload gia 1 byte
    cung qua duoc, helper doi vao la hong ban cai (loi that R3-B,
    giong checklist cu)."""
    directory = _path(directory)
    exe = directory / "SachDichPro.exe"
    lib = directory / "_internal" / "base_library.zip"
    if not exe.is_file() or not _is_pe_executable(exe):
        return False
    return lib.is_file() and zipfile.is_zipfile(lib)


def is_writable(directory: Path) -> bool:
    directory = _path(directory)
    probe = directory / ".sachdich-write-test"
    try:
        probe.touch()
        probe.unlink()
        return True
    except OSError:
        return False


def has_room_for(size: int, directory: Path) -> bool:
    directory = _path(directory)
    try:
        free = shutil.disk_usage(directory).free
    except OSError:
        return False
    return free >= max(size * 4, FREE_SPACE_FLOOR)


def can_self_update(install: Path | None = None) -> bool:
    """Ban Windows one-folder, nam trong thu muc cha doi ten duoc."""
    if sys.platform != "win32":
        return False
    install = install if install is not None else install_directory()
    if install is None:
        return False
    kind = install_kind(install)
    if kind == "user":
        # Setup ghi lai vao dung thu muc cai (cua user, ghi duoc).
        return is_writable(_path(install))
    if kind == "all":
        # Setup xin quyen quan tri (UAC) khi chay - khong can ghi o day.
        return True
    return is_writable(_path(install).parent)


# ------------------------------------------------------------------ tai + staging
def download_release(
    release: Release,
    destination: Path,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    """Tai asset ve dia, bao so byte da ve qua progress.

    Tai vao file `.part` roi doi ten khi xong, nen tai do khong bao
    gio bi nham la file ZIP hoan chinh. Sai kich thuoc (neu API co
    bao) hay bi huy giua chung deu xoa `.part` va raise.
    """
    import requests

    destination = _path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    partial.unlink(missing_ok=True)
    try:
        # Moi lenh xoa deu nam ngoai handle dang mo: Windows khong cho
        # xoa file dang mo, loi do se lap mat loi that.
        with requests.get(release.url, stream=True, timeout=30) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or release.size or 0)
            received = 0
            with partial.open("wb") as handle:
                for chunk in resp.iter_content(DOWNLOAD_CHUNK):
                    if cancel is not None and cancel():
                        raise RuntimeError("đã hủy tải bản cập nhật")
                    handle.write(chunk)
                    received += len(chunk)
                    if progress is not None:
                        progress(received, total)
        if release.size and partial.stat().st_size != release.size:
            raise RuntimeError("file tải về sai kích thước")
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(destination)
    return destination


def extract_payload(archive: Path, target: Path) -> Path:
    """Giai nen vao thu muc moi; tu choi neu khong phai payload that."""
    archive, target = _path(archive), _path(target)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(target)
    if not payload_is_complete(target):
        shutil.rmtree(target, ignore_errors=True)
        raise RuntimeError(f"file ZIP không phải payload {WINDOWS_ASSET}")
    return target


def _sha256_of(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with _path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(DOWNLOAD_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_sha256(release: Release) -> str:
    """Doc SHA-256 tu file "<asset>.sha256" cua release ("<hex>  <ten>")."""
    import re

    import requests

    if not release.sha256_url:
        raise RuntimeError("bản phát hành thiếu file SHA-256 - không cài để an toàn")
    resp = requests.get(release.sha256_url, timeout=30)
    resp.raise_for_status()
    match = re.match(r"\s*([0-9a-fA-F]{64})\b", resp.text or "")
    if not match:
        raise RuntimeError("file SHA-256 của bản phát hành không đọc được")
    return match.group(1).lower()


def staged_setup(install: Path | None = None) -> Path:
    """Duong dan Setup.exe da tai + kiem tra (ban da cai)."""
    return updates_directory() / SETUP_ASSET


def stage_setup(
    release: Release,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    """Ban da cai: tai SachDichPro-Setup.exe, kiem tra kich thuoc + file PE +
    SHA-256 khop file .sha256 cua release. Sai bat ky diem nao -> xoa, raise
    (khong bao gio chay 1 Setup chua kiem tra)."""
    if release.asset != SETUP_ASSET or not release.url:
        raise RuntimeError(f"bản phát hành không có {SETUP_ASSET}")
    folder = updates_directory()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    setup = download_release(release, folder / SETUP_ASSET, progress, cancel)
    try:
        if not _is_pe_executable(setup):
            raise RuntimeError("file Setup tải về không phải chương trình Windows")
        expected = _expected_sha256(release)
        if _sha256_of(setup) != expected:
            raise RuntimeError("file Setup tải về sai SHA-256 (hỏng hoặc bị thay đổi)")
    except BaseException:
        setup.unlink(missing_ok=True)
        raise
    (folder / STAGED_MARKER).write_text(release.tag, encoding="utf-8")
    return setup


def stage_update(
    release: Release,
    install: Path,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    """Tai + giai nen ban moi canh thu muc cai (portable), hoac tai Setup.exe
    da kiem tra SHA-256 (ban da cai bang Setup).

    Tra ve thu muc payload da staging, san sang cho helper doi cho.
    Ghi marker de lan mo sau biet da co san ban staged ma khong tai
    lai (~150 MB).
    """
    install = _path(install)
    if install_kind(install) != "portable":
        return stage_setup(release, progress, cancel)
    staging = staging_directory(install)
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    archive = download_release(release, staging / WINDOWS_ASSET, progress, cancel)
    payload = extract_payload(archive, staged_payload(install))
    archive.unlink(missing_ok=True)
    (staging / STAGED_MARKER).write_text(release.tag, encoding="utf-8")
    return payload


def staged_version(install: Path) -> str | None:
    """Tag cua ban staged con nguyen, hoac None.

    User tai xong roi dong app khong cai thi lan mo sau khong phai
    tra lai ~150 MB tien tai.
    """
    install = _path(install)
    if install_kind(install) != "portable":
        marker = updates_directory() / STAGED_MARKER
        ready = _is_pe_executable(staged_setup()) if staged_setup().is_file() else False
    else:
        marker = staging_directory(install) / STAGED_MARKER
        ready = payload_is_complete(staged_payload(install))
    try:
        tag = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not tag or not ready:
        return None
    try:
        version_parts(tag)
    except ValueError:
        return None
    return tag


def discard_staging(install: Path) -> None:
    if install_kind(_path(install)) != "portable":
        shutil.rmtree(updates_directory(), ignore_errors=True)
        return
    shutil.rmtree(staging_directory(_path(install)), ignore_errors=True)


def clean_previous_install(install: Path) -> None:
    """Xoa ban ma lan swap truoc da thay the.

    Helper tu xoa `.old`; day la luoi an toan cho lan helper khong
    xoa duoc, de ban cu ~150 MB khong nam mai canh app.
    """
    shutil.rmtree(backup_directory(_path(install)), ignore_errors=True)


# ------------------------------------------------------------------ checklist payload build (A-28)
# Danh sach file/thu muc BAT BUOC trong dist\SachDichPro sau khi build
# (Windows). Duong dan dung "/" de chay duoc ca Linux (test) lan
# Windows (CI); "*" la glob theo ten trong thu muc cha.
# Chot tu cay dist THAT build bang PyInstaller 6.22.3 (Linux, v1.6.4):
# cac goi Python thuan (openpyxl, reportlab, requests, deep_translator,
# pytesseract, fitz, arabic_reshaper) KHONG co thu muc rieng trong
# _internal - chung nam trong PYZ nen trong file exe - nen checklist
# CHI kiem tra nhung gi that su co tren dia: exe, base_library.zip,
# cac thu muc du lieu cua goi (docx/pptx/PIL/numpy/langdetect/bidi/
# certifi/lxml/pymupdf/_tcl_data/_tk_data), DLL Python, va Tesseract
# kem tessdata 6 ngon ngu. Doan mo ten file .dll/.pyd la CAM.
# Khop app/ocr_engine.py RAPIDOCR_MODEL_FILES + SachDichPro.spec _RAPID_MODELS
# (test_ocr_cjk kiem tra 3 noi khop nhau).
RAPIDOCR_PAYLOAD_MODELS = (
    "PP-OCRv6_det_medium.onnx",
    "PP-OCRv6_rec_medium.onnx",
    "PP-OCRv6_rec_small.onnx",
    "ch_PP-OCRv5_rec_mobile.onnx",
    "korean_PP-OCRv5_rec_mobile.onnx",
)

# N5: = app/offline_mt.BUNDLED_PAIRS = () - KHONG cap nao dong goi san nua
# (test_offline_mt kiem tra cac noi khop nhau). Giu ten de test/CI cu doc duoc.
OFFLINE_PAYLOAD_PAIRS = ()
OFFLINE_PAYLOAD_FILES = (
    "model/model.bin",
    "model/config.json",
    "model/shared_vocabulary.json",
    "sentencepiece.model",
    "metadata.json",
)


def build_payload_entries() -> list:
    entries = [
        "SachDichPro.exe",
        "_internal/base_library.zip",
        "_internal/python*.dll",
        "_internal/pymupdf",
        "_internal/docx",
        "_internal/pptx",
        "_internal/PIL",
        "_internal/numpy",
        "_internal/langdetect",
        "_internal/bidi",
        "_internal/certifi",
        "_internal/lxml",
        "_internal/_tcl_data",
        "_internal/_tk_data",
        "tesseract/tesseract.exe",
    ]
    entries += [f"tesseract/tessdata/{lang}.traineddata" for lang in TESSDATA_LANGS]
    # v1.6.6: bo mo hinh thu 2 (tessdata_best) de OCR kiem cheo 2 mo
    # hinh - thieu thi OCR van chay nhung mat lop bat loi thu 2.
    entries += [f"tesseract/tessdata_best/{lang}.traineddata" for lang in TESSDATA_LANGS]
    # v1.6.6: OCR tieng Trung/Nhat/Han (RapidOCR + onnxruntime + 4 mo hinh).
    # Thieu -> CJK tu roi ve Tesseract (Han gan nhu hong: CER 47-79% do that).
    # (rapidocr: code nam trong PYZ, can file cau hinh + mo hinh; onnxruntime
    # va cv2 la thu muc DLL/pyd that.)
    entries += [
        "_internal/rapidocr/config.yaml",
        "_internal/rapidocr/default_models.yaml",
        "_internal/onnxruntime",
        "_internal/cv2",
    ]
    entries += [f"_internal/rapidocr/models/{m}" for m in RAPIDOCR_PAYLOAD_MODELS]
    # v1.6.6: DICH OFFLINE (ctranslate2 + sentencepiece + goi en<->vi).
    # Thieu -> khi Google het han muc/bi chan/mat mang thi khong
    # con buoc offline tu dong (va "Chi dung offline" khong chay).
    # N5 (user 2026-11-24 23:07): MO HINH dich offline KHONG dong goi nua (tai
    # khi can qua app/model_store.py); chi bat buoc THU VIEN + 2 file nho cua
    # VinAI CT2 (nguon tai du phong HF chi chua model.bin). Thu muc
    # _internal/offline_models bi CAM (xem FORBIDDEN_PAYLOAD).
    entries += ["_internal/ctranslate2", "_internal/sentencepiece"]
    entries += [f"_internal/app/model_data/{f}" for f in MODEL_DATA_PAYLOAD_FILES]
    # fix45: mo hinh bo cuc DocLayout-YOLO (bao ve hinh/cong thuc, thu tu
    # doc, khoi phuc ke bang). Thieu -> app van chay duong cu va bao nguoi
    # dung, nhung ban phat hanh PHAI co.
    entries.append("_internal/layout_models/doclayout_yolo_docstructbench_imgsz1024.onnx")
    return entries


# San "noi dung that" cho checklist (R3-B, do duoc - khong dem cho co):
# - File .traineddata that nho nhat (vie, tessdata_fast) ~531 KB,
#   goi loi/HTML chi vai KB: san 100 KB (giong san kiem tra tai ve
#   trong install_tesseract.ps1) bat duoc file tai do ma khong bao
#   gio bat nham goi that.
# - Thu muc goi Python that nho nhat (certifi, chi co cacert.pem)
#   ~236 KB tong: san 100 KB tong bat duoc thu muc chi co file rac
#   1 byte (cay gia cua test cu), khong bat nham goi that.
_MIN_TRAINEDDATA_BYTES = 100000
_MIN_PACKAGE_DIR_BYTES = 100000
_MIN_ONNX_BYTES = 1000000
_MIN_YAML_BYTES = 500
# fix45/heavy: VinAI Translate v2 en<->vi (CT2 int8) = engine offline CHINH
# cho en<->vi. Khop app/offline_mt.VINAI_DIRS/VINAI_FILES + SachDichPro.spec;
# tao luc build bang scripts/fetch_vinai.py (nguon HF ghim SHA-256). Spec bo
# qua im lang neu thieu -> checklist nay la cho chan ban phat hanh thieu VinAI.
# N5: VinAI KHONG dong goi nua (tai khi can) - 2 hang so giu de doi chieu voi
# offline_mt (ten thu muc/file mo hinh tai ve), KHONG con trong checklist.
VINAI_PAYLOAD_DIRS = ("vinai_en_vi", "vinai_vi_en")
VINAI_PAYLOAD_FILES = ("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model")
# 2 file nho cua VinAI CT2 dong goi trong app (SachDichPro.spec, app/model_store.py).
MODEL_DATA_PAYLOAD_FILES = ("vinai_config.json", "vinai_shared_vocabulary.json")
# N5: thu muc KHONG DUOC co trong ban phat hanh (mo hinh dich offline lot vao
# -> ban cai phinh them hang tram MB va lech quyet dinh cua nguoi dung).
FORBIDDEN_PAYLOAD = ("_internal/offline_models", "offline_models")

# Mo hinh dich offline that: model.bin en_vi/vi_en ~76.8 MB, sentencepiece
# .model ~0.76-0.81 MB, shared_vocabulary.json ~0.99 MB (do that 2026-11-22);
# file tai do/trang HTML chi vai KB.
_MIN_CT2_MODEL_BYTES = 5_000_000
_MIN_SPM_BYTES = 100_000


def _is_json(path: Path) -> bool:
    import json

    try:
        with open(path, encoding="utf-8") as f:
            json.load(f)
        return True
    except (OSError, ValueError):
        return False


def _file_total_bytes(path: Path) -> int:
    """Tong so byte cua file that trong cay (khong tinh thu muc rong,
    symlink hong, file 0 byte)."""
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for name in files:
            try:
                st = os.stat(os.path.join(dirpath, name))
            except OSError:
                continue
            if st.st_size > 0:
                total += st.st_size
    return total


def _is_pe_executable(path: Path) -> bool:
    """File PE that cua Windows bat dau bang 'MZ' (2 byte dau). Bat
    duoc file text/exe gia 1 byte ma kiem tra 'ton tai + > 0 byte'
    cu bo lot."""
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def check_build_payload(dist_dir, require_tesseract=True) -> list:
    """Kiem tra payload build; tra ve danh sach muc thieu (rong = du).

    KIEM THAT tung muc, khong chi dem su ton tai (R3-B):
    - file .exe/.dll: ton tai + > 0 byte + bat dau bang 'MZ' (PE that);
    - ``base_library.zip``: phai la file ZIP mo duoc that;
    - ``*.traineddata``: phai >= 100 KB (goi that nho nhat ~531 KB);
    - thu muc goi: tong file that ben trong phai >= 100 KB (thu muc
      chi co 1 file rac 1 byte khong qua duoc).
    Loi that do duoc: checklist cu tra [] (du) tren cay gia toan file
    1 byte + thu muc chi co giu.txt, ke ca exe khong phai PE, zip
    khong phai ZIP, DLL 0 byte, traineddata 50 byte.

    ``require_tesseract=False``: bo qua cac muc ``tesseract/...`` -
    build local (build.bat/ps1) coi Tesseract la tuy chon (user van
    dich duoc PDF co lop chu); build cloud (workflow) GIU mac dinh
    True vi ban phat hanh phai OCR duoc ngay.
    """
    dist = Path(dist_dir)
    missing = []
    for entry in build_payload_entries():
        if not require_tesseract and entry.startswith("tesseract/"):
            continue
        if any(ch in entry for ch in "*?["):
            parent = dist / Path(entry).parent
            name = Path(entry).name
            found = None
            if parent.is_dir():
                for p in parent.iterdir():
                    if fnmatch.fnmatch(p.name, name) and p.is_file():
                        found = p
                        break
            if found is None:
                missing.append(entry)
            elif found.stat().st_size == 0:
                missing.append(entry + " (rong 0 byte)")
            elif not _is_pe_executable(found):
                missing.append(entry + " (khong phai file PE - co the la file gia)")
            continue
        target = dist / Path(entry)
        if not target.exists():
            missing.append(entry)
        elif target.is_file() and target.stat().st_size == 0:
            missing.append(entry + " (rong 0 byte)")
        elif target.is_dir():
            total = _file_total_bytes(target)
            if total < _MIN_PACKAGE_DIR_BYTES:
                missing.append(
                    entry + f" (chi co {total} byte file that, can >= {_MIN_PACKAGE_DIR_BYTES})"
                )
        elif target.is_file() and entry.endswith(".exe") and not _is_pe_executable(target):
            missing.append(entry + " (khong phai file PE - co the la file gia)")
        elif target.is_file() and entry.endswith(".traineddata"):
            if target.stat().st_size < _MIN_TRAINEDDATA_BYTES:
                missing.append(
                    entry
                    + f" (chi co {target.stat().st_size} byte, goi that >= {_MIN_TRAINEDDATA_BYTES})"
                )
        elif target.is_file() and entry.endswith(".yaml"):
            # config.yaml/default_models.yaml that cua rapidocr 3.10.0: 4.2 KB / 85 KB.
            if target.stat().st_size < _MIN_YAML_BYTES:
                missing.append(
                    entry
                    + f" (chi co {target.stat().st_size} byte, file that >= {_MIN_YAML_BYTES})"
                )
        elif target.is_file() and entry.endswith(".onnx"):
            # Mo hinh ONNX that nho nhat app dung ~9.9 MB (det v6 small);
            # file tai do/trang HTML chi vai KB.
            if target.stat().st_size < _MIN_ONNX_BYTES:
                missing.append(
                    entry
                    + f" (chi co {target.stat().st_size} byte, mo hinh that >= {_MIN_ONNX_BYTES})"
                )
        elif target.is_file() and entry.endswith("model.bin"):
            if target.stat().st_size < _MIN_CT2_MODEL_BYTES:
                missing.append(
                    entry
                    + f" (chi co {target.stat().st_size} byte, mo hinh that >= {_MIN_CT2_MODEL_BYTES})"
                )
        elif target.is_file() and (
            entry.endswith(("sentencepiece.model", "sentencepiece.bpe.model", "shared_vocabulary.json"))
        ):
            if target.stat().st_size < _MIN_SPM_BYTES:
                missing.append(
                    entry + f" (chi co {target.stat().st_size} byte, file that >= {_MIN_SPM_BYTES})"
                )
        elif target.is_file() and entry.endswith(".json") and not _is_json(target):
            missing.append(entry + " (khong phai JSON doc duoc - co the la file gia)")
        elif target.is_file() and entry.endswith(".zip") and not zipfile.is_zipfile(target):
            missing.append(entry + " (khong phai file ZIP mo duoc)")
    for bad in FORBIDDEN_PAYLOAD:
        if (dist / Path(bad)).exists():
            missing.append(bad + " (CAM: mo hinh dich offline phai tai khi can, khong dong goi - N5)")
    return missing


# ------------------------------------------------------------------ helper swap (PowerShell)
# Mot chuoi literal, khong co lo format: moi duong dan deu la doi so
# that, nen khong co loi trich dan nao trong file nay bien thanh lenh
# doi/xoa nham thu muc.
UPDATER_SCRIPT = r"""
param(
    [Parameter(Mandatory = $true)][int]$ProcessId,
    [Parameter(Mandatory = $true)][string]$Install,
    [Parameter(Mandatory = $true)][string]$Staged,
    [Parameter(Mandatory = $true)][string]$LogPath,
    [int]$RetrySeconds = 20,
    [switch]$NoRelaunch
)

$ErrorActionPreference = "Stop"
$Backup = $Install + ".old"
$Executable = Join-Path $Install "SachDichPro.exe"

function Note($message) {
    $line = "{0}  {1}" -f (Get-Date -Format o), $message
    try { Add-Content -LiteralPath $LogPath -Value $line -Encoding utf8 } catch { }
}

function Relaunch {
    if ($NoRelaunch) { return }
    try { Start-Process -FilePath $Executable } catch { Note "relaunch failed: $_" }
}

# App giu DLL cua chinh no, Windows nha handle cham mot luc sau khi
# tien trinh da thoat, nen moi lan doi deu thu lai.
function Move-WithRetry($from, $to) {
    $deadline = (Get-Date).AddSeconds($RetrySeconds)
    while ($true) {
        try {
            Move-Item -LiteralPath $from -Destination $to -ErrorAction Stop
            return $true
        } catch {
            if ((Get-Date) -ge $deadline) {
                Note ("move failed: {0} -> {1}: {2}" -f $from, $to, $_)
                return $false
            }
            Start-Sleep -Milliseconds 400
        }
    }
}

# Chi doi thanh cong chua du ket luan. Move-Item tren thu muc co file
# bi khoa co the tao dich xong copy do roi moi bo cuoc, nen lan swap
# duoc cham bang thu that su den noi.
function Test-Payload($root) {
    # Kiem THAT noi dung, khong chi ton tai (R3-B): exe gia 0 byte /
    # file text va base_library.zip hong van qua duoc Test-Path, helper
    # doi vao la hong ban cai cua user. Exe phai la PE (2 byte dau
    # 'MZ'), ZIP phai mo duoc that (OpenRead doc duoc central directory).
    $exe = Join-Path $root "SachDichPro.exe"
    $lib = Join-Path $root "_internal\base_library.zip"
    if (-not (Test-Path -LiteralPath $exe)) { return $false }
    if (-not (Test-Path -LiteralPath $lib)) { return $false }
    try {
        $bytes = [System.IO.File]::ReadAllBytes($exe)
        if ($bytes.Length -lt 2 -or $bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) { return $false }
    } catch { return $false }
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop
        $zip = [System.IO.Compression.ZipFile]::OpenRead($lib)
        $zip.Dispose()
    } catch { return $false }
    return $true
}

function Restore-Backup {
    # Thu gi dang o $Install luc nay cung chi la debris cua lan doi
    # hong - ban that cua user nam o $Backup - nen phai xoa truoc,
    # khong thi doi backup ve se long vao trong debris thay vi the cho.
    if (Test-Path -LiteralPath $Install) {
        Remove-Item -LiteralPath $Install -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (Move-WithRetry $Backup $Install) { return $true }
    Note "ROLLBACK FAILED: the working build is at $Backup"
    return $false
}

Note ("waiting for process {0}" -f $ProcessId)
try { Wait-Process -Id $ProcessId -Timeout 120 -ErrorAction Stop } catch { Note "wait: $_" }

# Het 120s ma app van chay (vd: user chua dong that) thi DUNG LAI,
# KHONG mo them ban cu: Relaunch luc nay se mo instance thu 2 trong
# khi instance goc van giu settings/cache, de xung dot.
if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
    Note "app still running after 120s; leaving the install alone"
    exit 1
}

if (-not (Test-Path -LiteralPath $Staged)) {
    Note "nothing staged, leaving the install alone"
    Relaunch
    exit 1
}
# Kiem tra payload staged TRUOC KHI doi ban cu di: neu staged hong
# (vd: user xoa nham exe trong staging) thi cu doi di roi moi phat
# hien se phai rollback - ton cong vo ich, va neu rollback lai hong
# thi mat luon ban dang chay duoc.
if (-not (Test-Payload $Staged)) {
    Note "staged payload incomplete; leaving the install alone"
    Relaunch
    exit 1
}
if (Test-Path -LiteralPath $Backup) {
    Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not (Move-WithRetry $Install $Backup)) {
    Note "could not move the old build aside; nothing was changed"
    Relaunch
    exit 1
}
$moved = Move-WithRetry $Staged $Install
if (-not $moved -or -not (Test-Payload $Install)) {
    Note "the new build did not arrive intact; rolling back"
    if (-not (Restore-Backup)) { exit 2 }
    Relaunch
    exit 1
}

Note "swapped"
# Du lieu nguoi dung nam CANH exe (settings.json, bo nho dich, tu vung, du
# an, log, goi dich offline da tai - M2M100 ~1,25 GB): chuyen tu ban cu sang
# ban moi TRUOC khi mo lai app va xoa .old. Muc nao ban moi da co (file cua
# chuong trinh) thi giu ban moi. Chuyen loi -> GIU .old (khong mat du lieu).
$carryFailed = $false
foreach ($item in @(Get-ChildItem -LiteralPath $Backup -Force -ErrorAction SilentlyContinue)) {
    $dest = Join-Path $Install $item.Name
    if (Test-Path -LiteralPath $dest) { continue }
    if (-not (Move-WithRetry $item.FullName $dest)) { $carryFailed = $true }
}
# N5: mo hinh dich offline DONG GOI trong _internal cua ban cu (v1.6.6: Argos
# en_vi/vi_en) -> chuyen sang offline_models canh exe (thu muc du lieu) truoc
# khi xoa .old; muc da co o ban moi thi giu ban moi. Loi -> giu .old.
$legacyModels = Join-Path $Backup "_internal\offline_models"
if (Test-Path -LiteralPath $legacyModels) {
    $destModels = Join-Path $Install "offline_models"
    if (-not (Test-Path -LiteralPath $destModels)) {
        try { New-Item -ItemType Directory -Path $destModels -Force | Out-Null } catch { $carryFailed = $true }
    }
    foreach ($m in @(Get-ChildItem -LiteralPath $legacyModels -Directory -Force -ErrorAction SilentlyContinue)) {
        $d = Join-Path $destModels $m.Name
        if (Test-Path -LiteralPath $d) { continue }
        if (-not (Move-WithRetry $m.FullName $d)) { $carryFailed = $true }
    }
}
Relaunch
if ($carryFailed) {
    Note "some user data could not be carried over; kept the old folder at $Backup"
    exit 0
}
Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue
exit 0
"""


# Helper cho ban DA CAI (v1.6.7): doi app thoat -> chay Setup moi im lang
# (cung kieu cai: /CURRENTUSER hoac /ALLUSERS - ban cho moi user thi xin UAC)
# -> mo lai app. Setup loi/bi huy: Inno tu rollback nen ban cu con nguyen ->
# mo lai ban cu, ghi ma loi vao log. Du lieu nguoi dung khong bi dong toi
# (Setup chi thay file chuong trinh; xem [InstallDelete] trong .iss).
SETUP_UPDATER_SCRIPT = r"""
param(
    [Parameter(Mandatory = $true)][int]$ProcessId,
    [Parameter(Mandatory = $true)][string]$Setup,
    [Parameter(Mandatory = $true)][string]$Mode,
    [Parameter(Mandatory = $true)][string]$AppExe,
    [Parameter(Mandatory = $true)][string]$LogPath,
    [int]$WaitSeconds = 120,
    [switch]$NoRelaunch
)

$ErrorActionPreference = "Stop"

function Note($message) {
    $line = "{0}  {1}" -f (Get-Date -Format o), $message
    try { Add-Content -LiteralPath $LogPath -Value $line -Encoding utf8 } catch { }
}

function Relaunch {
    if ($NoRelaunch) { return }
    try { Start-Process -FilePath $AppExe } catch { Note "relaunch failed: $_" }
}

Note ("setup-update: waiting for process {0}" -f $ProcessId)
try { Wait-Process -Id $ProcessId -Timeout $WaitSeconds -ErrorAction Stop } catch { Note "wait: $_" }
if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
    Note "app still running; setup not started"
    exit 1
}
if (-not (Test-Path -LiteralPath $Setup)) {
    Note "setup file missing; nothing changed"
    Relaunch
    exit 1
}
$setupLog = $LogPath + ".setup.txt"
$argLine = '__SILENT_ARGS__ /LOG="' + $setupLog + '"'
if ($Mode -eq "all") { $argLine = $argLine + " /ALLUSERS" } else { $argLine = $argLine + " /CURRENTUSER" }
Note ("running setup ({0}): {1}" -f $Mode, $argLine)
$rc = -1
try {
    if ($Mode -eq "all") {
        $p = Start-Process -FilePath $Setup -ArgumentList $argLine -Verb RunAs -PassThru -Wait
    } else {
        $p = Start-Process -FilePath $Setup -ArgumentList $argLine -PassThru -Wait
    }
    $rc = $p.ExitCode
} catch {
    # vd: user bam "Khong" o hop UAC -> Setup khong chay, ban cu nguyen ven.
    Note "setup could not start: $_"
    Relaunch
    exit 1
}
if ($rc -ne 0) {
    Note ("setup failed with exit code {0}; the previous version is unchanged" -f $rc)
    Relaunch
    exit 1
}
Note "setup finished"
try { Remove-Item -LiteralPath $Setup -Force -ErrorAction SilentlyContinue } catch { }
Relaunch
exit 0
""".replace("__SILENT_ARGS__", " ".join(SETUP_SILENT_ARGS))


def setup_updater_command(
    script: Path,
    process_id: int,
    setup: Path,
    mode: str,
    app_exe: Path,
    log: Path,
) -> list:
    return [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(script),
        "-ProcessId",
        str(process_id),
        "-Setup",
        str(setup),
        "-Mode",
        mode,
        "-AppExe",
        str(app_exe),
        "-LogPath",
        str(log),
    ]


def log_path() -> Path:
    """Log updater nam NGOAI thu muc cai, de lan swap khong xoa mat."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SachDichPro"
    base.mkdir(parents=True, exist_ok=True)
    return base / "updater.log"


_SETUP_FAIL_MARKERS = (
    "setup failed with exit code",
    "setup could not start",
    "setup file missing",
    "app still running; setup not started",
)


def last_setup_failure(path=None):
    """Lan cap nhat bang Setup GAN NHAT that bai va chua bao cho user?
    Tra ve dong log loi (de hien/ghi nhan), khong thi None. Doc
    ``updater.log`` do setup_updater.ps1 ghi (fix44/v1.6.7: truoc day loi
    chi nam trong log, user khong biet minh van dang dung ban cu)."""
    p = Path(path) if path else log_path()
    try:
        lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return None
    start = max((i for i, ln in enumerate(lines) if "setup-update:" in ln), default=None)
    if start is None:
        return None
    session = lines[start:]
    if any("setup finished" in ln for ln in session):
        return None
    for ln in reversed(session):
        if any(m in ln for m in _SETUP_FAIL_MARKERS):
            try:
                if p.with_name("updater.ack").read_text(encoding="utf-8").strip() == ln.strip():
                    return None
            except OSError:
                pass
            return ln.strip()
    return None


def ack_setup_failure(line, path=None):
    """Ghi nhan da bao loi cap nhat nay (khong bao lai moi lan mo app)."""
    p = Path(path) if path else log_path()
    try:
        p.with_name("updater.ack").write_text(str(line).strip(), encoding="utf-8")
    except OSError:
        pass


def write_updater_script(directory: Path) -> Path:
    directory = _path(directory)
    script = directory / "updater.ps1"
    script.parent.mkdir(parents=True, exist_ok=True)
    # PowerShell 5.1 doc file khong BOM theo ANSI, lam hong duong dan
    # co dau tieng Viet - ghi UTF-8 co BOM.
    script.write_text(UPDATER_SCRIPT, encoding="utf-8-sig")
    return script


def updater_command(
    script: Path,
    process_id: int,
    install: Path,
    staged: Path,
    log: Path,
) -> list:
    return [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(script),
        "-ProcessId",
        str(process_id),
        "-Install",
        str(install),
        "-Staged",
        str(staged),
        "-LogPath",
        str(log),
    ]


def launch_updater(install: Path, process_id: int | None = None) -> None:
    """Khoi dong helper roi tra ve ngay. Nguoi goi phai dong app sau do.

    KHONG dung DETACHED_PROCESS du nhin rat hop: powershell.exe khoi
    dong kieu do thoat 0 ma khong chay script, im lang, de lai app
    dong roi ma khong co gi thay the. Tien trinh con tren Windows
    van song sau khi tien trinh cha thoat, nen CREATE_NO_WINDOW (de
    khong nhay cua so console khi app dong) la du.
    """
    install = _path(install)
    process_id = os.getpid() if process_id is None else process_id
    kind = install_kind(install)
    if kind != "portable":
        setup = staged_setup()
        if not setup.is_file() or not _is_pe_executable(setup):
            raise RuntimeError("chưa có file Setup hợp lệ để cập nhật")
        script = updates_directory() / "setup_updater.ps1"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(SETUP_UPDATER_SCRIPT, encoding="utf-8-sig")
        command = setup_updater_command(
            script, process_id, setup, kind, install / "SachDichPro.exe", log_path()
        )
    else:
        script = write_updater_script(staging_directory(install))
        command = updater_command(script, process_id, install, staged_payload(install), log_path())
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    subprocess.Popen(
        command,
        creationflags=creationflags,
        close_fds=True,
        # Handle cua app sap bien mat duoi chan helper.
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


# ------------------------------------------------------------------ trang thai cho GUI
def update_state(current: str = APP_VERSION) -> dict:
    """Trang thai cap nhat cho pill GUI (goi tu thread nen, khong phai
    luong chinh - latest_release() co the mat ~10s khi mat mang).

    Tra ve dict: status, tag, url, size.
    - "unsupported": khong tu cap nhat duoc (khong phai Windows/frozen/
      thu muc cha khong ghi duoc) - GUI chi hien link trang Releases.
    - "up-to-date": khong co ban moi hon.
    - "available": co ban moi hon, chua tai (url rong = co tag moi
      nhung chua co asset Windows - GUI hien link tai tay).
    - "staged": ban moi da tai + giai nen san, chi doi user bam cai.
    - "blocked": GitHub tu choi doc release an danh (kho rieng tu) - GUI
      noi ro va mo trang Releases de nguoi dung dang nhap tai tay.
    """
    install = install_directory()
    if not can_self_update(install):
        return {"status": "unsupported", "tag": None, "url": RELEASES_PAGE, "size": 0}
    staged = staged_version(install)
    # Chi moi cai ban staged MOI HON ban dang chay: ban staged cu hon
    # (vd: da len 1.6.6 bang cach khac ma staging 1.6.4 van con) ma
    # hien "staged" thi GUI se moi user CAI LUI xuong ban cu.
    if staged and is_newer(staged, current):
        return {"status": "staged", "tag": staged, "url": RELEASES_PAGE, "size": 0}
    release = latest_release(current)
    if release is None:
        if LAST_CHECK == "blocked":
            # Kho rieng tu: may nguoi dung khong doc duoc release an danh.
            # Noi ro + mo trang Releases (can dang nhap), khong im lang.
            return {"status": "blocked", "tag": None, "url": RELEASES_PAGE, "size": 0}
        return {"status": "up-to-date", "tag": None, "url": RELEASES_PAGE, "size": 0}
    return {
        "status": "available",
        "tag": release.tag,
        "url": release.url or RELEASES_PAGE,
        "size": release.size,
    }
