"""Test hoi quy cho file cai dat Windows (v1.6.7): installer/SachDichPro.iss +
app/update.py (cap nhat ban da cai bang Setup.exe moi) + run.py (mutex).

Chay:  python tests/test_installer.py
Khong can mang that (server gia lap local), khong can Windows. Phan bien
dich ISCC + cai/go that chi kiem duoc tren Windows: CI chay
scripts/ci_build_installer.ps1 + scripts/ci_installer_smoke.ps1.
Helper PowerShell SETUP_UPDATER_SCRIPT chay that bang pwsh neu co
(~/workspace/.pwsh/pwsh, pwsh tren PATH hoac SACHDICH_PWSH) - khong co thi SKIP.
"""

import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401  final S3: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

# Log updater + thu muc updates vao thu muc tam (khong dong toi may that).
_TMP_LOCAL = tempfile.mkdtemp(prefix="sdp_inst_local_")
os.environ["LOCALAPPDATA"] = _TMP_LOCAL

from app import update as UPD  # noqa: E402

passed, failed, skipped = [], [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def skip(name, why):
    skipped.append(name)
    print(f"[SKIP] {name} - {why}")


ISS = ROOT / "installer" / "SachDichPro.iss"
VI_ISL = ROOT / "installer" / "Languages" / "Vietnamese.isl"
INNO_LICENSE = ROOT / "installer" / "Languages" / "INNO-SETUP-LICENSE.txt"


# ---------------------------------------------------------------- 1. file .iss
def iss_text():
    return ISS.read_text(encoding="utf-8-sig")


def section(text, name):
    m = re.search(r"^\[" + re.escape(name) + r"\]\s*$(.*?)(?=^\[[A-Za-z]+\]\s*$|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def directives(text):
    out = {}
    for line in section(text, "Setup").splitlines():
        line = line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip().lower()] = value.strip()
    return out


check("iss: file installer/SachDichPro.iss ton tai", ISS.is_file())
raw = ISS.read_bytes()
check("iss: UTF-8 co BOM (Inno 6.3+ doc dung chu co dau)", raw[:3] == b"\xef\xbb\xbf")
T = iss_text()
D = directives(T)

guid = re.search(r"AppId=\{\{([0-9A-F-]{36})\}", T)
check("iss: AppId la GUID co dinh", bool(guid), guid.group(1) if guid else "")
check(
    "iss: AppId khop scripts/ci_installer_smoke.ps1",
    bool(guid) and guid.group(1) in (ROOT / "scripts" / "ci_installer_smoke.ps1").read_text(encoding="utf-8"),
)
expect = {
    "defaultdirname": "{autopf}\\SachDichPro",
    "privilegesrequired": "lowest",
    "privilegesrequiredoverridesallowed": "dialog commandline",
    "compression": "lzma2/max",
    "solidcompression": "yes",
    "outputbasefilename": "SachDichPro-Setup",
    "licensefile": "..\\LICENSE",
    "uninstalldisplayicon": "{app}\\{#AppExeName}",
    "closeapplications": "yes",
    "architecturesinstallin64bitmode": "x64compatible",
    "usepreviousappdir": "yes",
    "appversion": "{#AppVersion}",
}
for k, v in expect.items():
    check(f"iss: {k}={v}", D.get(k) == v, f"(dang: {D.get(k)!r})")
check("iss: co AppPublisher", bool(D.get("apppublisher")))
check("iss: thieu /DAppVersion thi #error (khong build ban khong version)", "#error" in T and "#ifndef AppVersion" in T)

mutex_define = re.search(r'#define AppMutexName "([^"]+)"', T)
check(
    "iss: AppMutexName == app.update.APP_MUTEX_NAME",
    bool(mutex_define) and mutex_define.group(1) == UPD.APP_MUTEX_NAME,
    mutex_define.group(1) if mutex_define else "",
)
check(
    "iss: AppMutex gom ca ban local lan Global\\",
    D.get("appmutex") == "{#AppMutexName},Global\\{#AppMutexName}",
)
langs = section(T, "Languages")
check("iss: ngon ngu vi dung dau (chon san) + Default.isl lam du phong", re.search(
    r'^Name: "vi"; MessagesFile: "compiler:Default\.isl,Languages\\Vietnamese\.isl"', langs, re.M) is not None)
check("iss: co en", 'Name: "en"; MessagesFile: "compiler:Default.isl"' in langs)
check("iss: co fr (ban dich chinh thuc)", 'Name: "fr"; MessagesFile: "compiler:Languages\\French.isl"' in langs)

# CustomMessages: moi khoa co du 3 ngon ngu.
cm = section(T, "CustomMessages")
keys = {}
for line in cm.splitlines():
    m = re.match(r"(vi|en|fr)\.(\w+)=", line)
    if m:
        keys.setdefault(m.group(2), set()).add(m.group(1))
check("iss: CustomMessages co du vi/en/fr cho moi khoa", bool(keys) and all(v == {"vi", "en", "fr"} for v in keys.values()),
      str({k: sorted(v) for k, v in keys.items()}))
used = set(re.findall(r"CustomMessage\('(\w+)'\)", T))
check("iss: moi CustomMessage dung trong [Code] deu duoc dinh nghia", used <= set(keys), str(used - set(keys)))

check("iss: install-info.ini Mode = {code:GetInstallMode}", 'Key: "Mode"; String: "{code:GetInstallMode}"' in T)
check("iss: GetInstallMode tra 'all'/'user' (khop app/update.py INSTALL_KINDS)",
      "Result := 'all'" in T and "Result := 'user'" in T and set(UPD.INSTALL_KINDS) == {"portable", "user", "all"})
check("iss: install-info.ini dung ten app.update.INSTALL_INFO", f"{{app}}\\{UPD.INSTALL_INFO}" in T)
check("iss: nang cap xoa {app}\\_internal cu", 'Type: filesandordirs; Name: "{app}\\_internal"' in section(T, "InstallDelete"))
files = section(T, "Files")
for item in ("\\settings.json", "\\translate_cache.db", "\\vocab.db", "\\projects", "\\exports", "\\offline_models",
             "\\provider_cooldown.json", "\\google-browser", "\\install-info.ini"):
    check(f"iss: khong dong goi du lieu may build ({item})", item in files)
check("iss: chep ca cay dist (recursesubdirs)", "recursesubdirs" in files and "{#SourceDir}\\*" in files)
check("iss: shortcut Start menu + Desktop tuy chon", "{autoprograms}\\{#AppName}" in T and "Tasks: desktopicon" in T)
check("iss: mo app sau khi cai chi khi KHONG im lang (skipifsilent)", "postinstall skipifsilent" in T)
check("iss: go cai dat hoi xoa du lieu, mac dinh 'Khong' (MB_DEFBUTTON2)", "MB_YESNO or MB_DEFBUTTON2" in T and "RemoveDataQuestion" in T)
check("iss: go im lang chi xoa du lieu khi /PURGEDATA=1", "CmdParam('PURGEDATA') = '1'" in T and "not UninstallSilent" in T)
check("iss: chi xoa ca thu muc khi ten dung la SachDichPro", "'SachDichPro') = 0" in T and "DeleteKnownData" in T)
check("iss: nhap du lieu ban portable chi khi chua co settings.json (khong de du lieu dang dung)",
      "HasData := FileExists(AddBackslash(Dst) + 'settings.json');" in T and "if not HasData then" in T)
# H8 (stale-staged): ban v1.6.5 da tai san v1.6.6 (<X>.update) -> helper CU xoa du
# lieu khi cai. Setup v1.6.7 doi ten staging (khong xoa) SAU khi chep du lieu, ca
# khi nang cap / user chon khong nhap; cuu du lieu tu <X>.old khong ghi de.
_cs = section(T, "Code")
_m = re.search(r"procedure CurStepChanged.*?\nend;", _cs, re.S)
_csc = _m.group(0) if _m else ""
check("iss H8: DisarmStaleStaging doi ten <X>.update -> .disabled-by-setup (RenameFile, khong DelTree)",
      "Staging := StripOldSuffix(PortableDir) + '.update';" in _cs and "RenameFile(Staging, Target)" in _cs
      and "'.disabled-by-setup'" in _cs
      and not re.search(r"(DelTree|DeleteFile)\((Staging|Target|Marker)", _cs))
check("iss H8: khoa thu muc -> doi ten file dau staged-version.txt (ten khop app/update.py STAGED_MARKER)",
      f"'{UPD.STAGED_MARKER}'" in _cs and "RenameFile(Marker, Target)" in _cs
      and UPD.STAGING_SUFFIX == ".update" and UPD.BACKUP_SUFFIX == ".old")
check("iss H8: vo hieu hoa SAU khi nhap + ca khi da co du lieu (nang cap)",
      bool(_csc) and _csc.index("DisarmStaleStaging(Src, Disabled)") > _csc.index("DoImport(Src, Dst)")
      and "if HasData then\n    Exit;" not in _csc)
check("iss H8: bao user (vi/en/fr) khi vo hieu hoa / khong vo hieu hoa duoc / cuu .old",
      all(f"CustomMessage('{k}')" in _csc for k in ("StaleStagingDisarmed", "StaleStagingFailed", "OldBackupRecovered")))
check("iss H8: X hong + con X.old -> nhap tu X.old (ResolvePortable)",
      "function ResolvePortable" in _cs and "Src := ResolvePortable(Src);" in _csc)
check("iss H8: du lieu .old KHONG ghi de du lieu dang co (trung ten -> recovered-from-old)",
      "'recovered-from-old'" in _cs and "procedure ImportBackupFile" in _cs
      and re.search(r"if not FileExists\(D\) then\s*begin\s*if not FileCopy\(S, D, True\)", _cs) is not None)
check("iss H8: tim ban ZIP bo qua thu muc phu .old/.update (chi dung X.old khi X mat)",
      "not IsUpdaterSideDir(FR.Name)" in _cs and "(not DirExists(StripOldSuffix(Dir)))" in _cs)
check("iss: /IMPORTFROM cho che do im lang", "CmdParam('IMPORTFROM')" in T)
check("iss: nhap KHONG chep provider_cooldown/google-browser", "ImportItem(Src, Dst, 'provider_cooldown" not in T
      and "ImportItem(Src, Dst, 'google-browser" not in T)
check("iss: du lieu ban moi user o {localappdata}\\SachDichPro\\data (khop config patch)",
      "{localappdata}\\SachDichPro\\data" in T)
check("iss: icon chi dung khi assets\\icon.ico co (khong vo build)", '#if FileExists(SourcePath + "..\\assets\\icon.ico")' in T)

# Can bang begin/end trong [Code] (loi cu phap Pascal hay gap nhat).
code = section(T, "Code")
code_nocomment = re.sub(r"\{[^}]*\}", "", re.sub(r"'[^']*'", "''", code))
begins = len(re.findall(r"\b(begin|try)\b", code_nocomment, re.I))
ends = len(re.findall(r"\bend\b", code_nocomment, re.I))
check("iss: [Code] so begin/try == so end", begins == ends, f"({begins} vs {ends})")
# Chu thich { ... } cua Pascal KHONG long nhau: 1 dau { trong chu thich lam
# phan con lai thanh code -> ISCC loi bien dich (da gap khi viet .iss).
_code_nostr = re.sub(r"'[^']*'", "''", code)
nested = [c[:60] for c in re.findall(r"\{[^}]*\}", _code_nostr) if "{" in c[1:]]
check("iss: [Code] khong co chu thich { } long nhau", not nested, str(nested))
check("iss: [Code] khong dung MaxInt (khong chac co trong Pascal Script)", "MaxInt" not in code)
for fn in ("CurStepChanged", "CurUninstallStepChanged", "InitializeUninstall", "GetInstallMode"):
    check(f"iss: [Code] co {fn}", re.search(r"\b(function|procedure) " + fn + r"\b", code) is not None)

# ---------------------------------------------------------------- 2. file ngon ngu
check("isl: Vietnamese.isl co trong repo", VI_ISL.is_file())
check("isl: giay phep Inno Setup kem theo", INNO_LICENSE.is_file()
      and "Inno Setup License" in INNO_LICENSE.read_text(encoding="utf-8", errors="replace"))
if VI_ISL.is_file():
    vi = VI_ISL.read_bytes()
    check("isl: Vietnamese.isl giu nguyen ban goc (khong BOM, co ghi cong nguoi dich)",
          vi[:3] != b"\xef\xbb\xbf" and b"memecoder" in vi)
    text = vi.decode("utf-8")
    msg_keys = set(re.findall(r"^(\w+)=", section(text, "Messages"), re.M))
    check("isl: Vietnamese.isl du khoa chinh (>= 280 thong diep)", len(msg_keys) >= 280, f"({len(msg_keys)} khoa)")
    for k in ("SetupAppTitle", "WelcomeLabel1", "LicenseLabel3", "ButtonInstall", "ConfirmUninstall", "UninstalledAll"):
        check(f"isl: co {k}", k in msg_keys)
    check("isl: LanguageCodePage=1258 (Viet)", "LanguageCodePage=1258" in text)

ga = ROOT / ".gitattributes"
_GA_NAME = "isl: .gitattributes giu CRLF goc + git show --check khong bao loi (whitespace=cr-at-eol)"
if not ga.is_file() and not (ROOT / ".git").exists() and not os.environ.get("CI"):
    # R2 (realpc2): ban chup cay nguon (src3.tar) khong kem .gitattributes va
    # khong phai git checkout -> khong kiem duoc o day. Ghi ro SKIP (khong im
    # lang dat); tren CI / repo that (co .git hoac CI=true) van la FAIL.
    skip(_GA_NAME, f"cay nguon {ROOT} khong phai git checkout va thieu .gitattributes "
                   "(ban chup) - kiem tren repo/CI")
else:
    check(_GA_NAME,
          ga.is_file() and "installer/Languages/* -text whitespace=cr-at-eol" in ga.read_text(encoding="utf-8"))

# ---------------------------------------------------------------- 3. run.py
runpy = (ROOT / "run.py").read_text(encoding="utf-8")
check("run.py: giu mutex bang APP_MUTEX_NAME (local + Global\\)",
      "from app.update import APP_MUTEX_NAME" in runpy and '"Global\\\\" + APP_MUTEX_NAME' in runpy
      and "CreateMutexW" in runpy)
check("run.py: chi giu mutex o duong GUI (goi truoc main())", "_hold_app_mutex()\n    try:\n        main()" in runpy)
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "p.json"
    r = subprocess.run([sys.executable, str(ROOT / "run.py"), "--paths-json", str(out)], capture_output=True, text=True, timeout=120)
    ok = r.returncode == 0 and out.is_file()
    info = json.loads(out.read_text(encoding="utf-8")) if ok else {}
    check("run.py --paths-json ghi version/base_dir/install_dir/install_kind/tesseract",
          ok and {"version", "base_dir", "install_dir", "install_kind", "tesseract"} <= set(info),
          r.stderr[-300:] if not ok else "")

# ---------------------------------------------------------------- 4. config (patch cua parent)
from app import config as CFG  # noqa: E402

if hasattr(CFG, "INSTALL_DIR"):
    check("config: co INSTALL_DIR", True)
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "install-info.ini").write_text("[Install]\nMode=all\n", encoding="utf-8")
        check("config: _install_mode doc Mode=all", CFG._install_mode(str(d)) == "all")
        (d / "install-info.ini").write_bytes("[Install]\r\nMode=user\r\n".encode("utf-16"))
        check("config: _install_mode doc ini UTF-16 (Inno)", CFG._install_mode(str(d)) == "user")
        check("config: thu muc ghi duoc -> _writable True", CFG._writable(str(d)))
    check("config: du lieu ban moi user = %LOCALAPPDATA%\\SachDichPro\\data",
          Path(CFG.user_data_fallback_dir()) == Path(_TMP_LOCAL) / "SachDichPro" / "data")
    src = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    check("config: find_tesseract tim ca INSTALL_DIR\\tesseract", 'os.path.join(INSTALL_DIR, "tesseract", "tesseract.exe")' in src)
else:
    check("config: CHUA merge patch v167-installer/patches/config_install_dir.patch (INSTALL_DIR)", False)

# ---------------------------------------------------------------- 5. update.py
check("update: asset_for user/all -> Setup.exe", UPD.asset_for("user") == UPD.SETUP_ASSET == UPD.asset_for("all"))
check("update: asset_for portable -> ZIP", UPD.asset_for("portable") == UPD.WINDOWS_ASSET)
check("update: Setup chay im lang dung tham so",
      UPD.SETUP_SILENT_ARGS == ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"))
check("update: install_kind(None) = portable", UPD.install_kind(None) == "portable")
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    check("update: khong co install-info.ini -> portable", UPD.install_kind(d) == "portable")
    cases = [
        (b"[Install]\nMode=user\nVersion=1.6.7\n", "user", "utf-8"),
        (b"[Install]\nMode=all\n", "all", "utf-8"),
        ("[Install]\r\nMode=All\r\n".encode("utf-16"), "all", "utf-16 + hoa"),
        ("\ufeff[Install]\nMode=user\n".encode(), "user", "utf-8 BOM"),
        (b"[Install]\nMode=hacker\n", "portable", "gia tri la"),
        (b"\x00\x01garbage[[[", "portable", "file hong"),
        (b"[Other]\nMode=user\n", "portable", "sai section"),
    ]
    for data, want, label in cases:
        (d / UPD.INSTALL_INFO).write_bytes(data)
        check(f"update: install_kind {label} -> {want}", UPD.install_kind(d) == want, UPD.install_kind(d))
    _real_platform = sys.platform
    try:
        # R2 (realpc2): truoc day goi voi sys.platform THAT -> tren Windows ket
        # qua dung la True va test FAIL. Gia lap nen tang de kiem CA 2 nhanh tren
        # MOI may (khong bo qua kiem tra nao).
        sys.platform = "linux"
        check("update: can_self_update ngoai Windows = False (nhu cu)", UPD.can_self_update(d) is False)
        sys.platform = "win32"
        check("update: can_self_update(Windows, ban portable, thu muc cha ghi duoc) = True",
              UPD.install_kind(d) == "portable" and UPD.can_self_update(d) is True,
              f"kind={UPD.install_kind(d)}")
        sys.platform = "win32"  # gia lap Windows cho nhanh quyet dinh
        (d / UPD.INSTALL_INFO).write_text("[Install]\nMode=user\n", encoding="utf-8")
        check("update: can_self_update(ban cai user, thu muc ghi duoc) = True", UPD.can_self_update(d) is True)
        (d / UPD.INSTALL_INFO).write_text("[Install]\nMode=all\n", encoding="utf-8")
        check("update: can_self_update(ban cai moi user) = True (UAC)", UPD.can_self_update(d) is True)
    finally:
        sys.platform = _real_platform
check("update: updates_directory nam trong %LOCALAPPDATA%\\SachDichPro",
      UPD.updates_directory() == Path(_TMP_LOCAL) / "SachDichPro" / "updates")


# Server gia lap GitHub API + asset.
FAKE_SETUP = b"MZ" + os.urandom(4096)
FILES = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = FILES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


srv = Server(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def set_release(tag, with_setup=True, with_sha=True, sha_text=None, setup_body=FAKE_SETUP):
    FILES.clear()
    FILES["/setup"] = setup_body
    FILES["/zip"] = b"PK\x03\x04zip"
    good = hashlib.sha256(setup_body).hexdigest()
    FILES["/setup.sha256"] = (sha_text if sha_text is not None else f"{good}  {UPD.SETUP_ASSET}\n").encode()
    assets = [
        {"name": UPD.WINDOWS_ASSET, "browser_download_url": BASE + "/zip", "size": len(FILES["/zip"])},
        {"name": UPD.WINDOWS_ASSET + ".sha256", "browser_download_url": BASE + "/zip.sha256", "size": 10},
    ]
    if with_setup:
        assets.append({"name": UPD.SETUP_ASSET, "browser_download_url": BASE + "/setup", "size": len(setup_body)})
    if with_sha:
        assets.append({"name": UPD.SETUP_ASSET + ".sha256", "browser_download_url": BASE + "/setup.sha256", "size": 80})
    FILES["/api"] = json.dumps({"tag_name": tag, "assets": assets}).encode()


os.environ[UPD.API_ENV_VAR] = BASE + "/api"
set_release("v9.9.9")
rel = UPD.latest_release("1.6.6", asset=UPD.SETUP_ASSET)
check("update: latest_release(asset=Setup) chon Setup.exe + link .sha256",
      rel is not None and rel.asset == UPD.SETUP_ASSET and rel.url.endswith("/setup") and rel.sha256_url.endswith("/setup.sha256"),
      repr(rel))
rel_zip = UPD.latest_release("1.6.6")
check("update: chay tu source (portable) -> van chon ZIP nhu cu",
      rel_zip is not None and rel_zip.asset == UPD.WINDOWS_ASSET and rel_zip.url.endswith("/zip"), repr(rel_zip))
check("update: khong co ban moi hon -> None", UPD.latest_release("9.9.9", asset=UPD.SETUP_ASSET) is None)
set_release("v9.9.9", with_setup=False)
r2 = UPD.latest_release("1.6.6", asset=UPD.SETUP_ASSET)
check("update: release chua co Setup.exe -> url rong (GUI hien link tai tay)", r2 is not None and r2.url == "" and r2.asset == UPD.SETUP_ASSET)


def try_stage(label, expect_ok, **kw):
    set_release("v9.9.9", **kw)
    rel = UPD.latest_release("1.6.6", asset=UPD.SETUP_ASSET)
    target = UPD.staged_setup()
    try:
        path = UPD.stage_setup(rel)
        ok = path.is_file() and path.read_bytes() == FILES["/setup"]
        check(f"update: stage_setup {label}", expect_ok and ok)
    except Exception as e:  # noqa: BLE001
        check(f"update: stage_setup {label}", not expect_ok and not target.exists(), f"({type(e).__name__}: {e})")


try_stage("SHA-256 dung -> tai xong", True)
check("update: staged marker ghi tag", (UPD.updates_directory() / UPD.STAGED_MARKER).read_text(encoding="utf-8") == "v9.9.9")
try_stage("SHA-256 SAI -> xoa file, raise", False, sha_text="0" * 64 + "  x\n")
try_stage("THIEU file .sha256 -> khong cai, raise", False, with_sha=False)
try_stage("file .sha256 rac -> raise", False, sha_text="not a hash")
try_stage("file tai ve khong phai PE (khong MZ) -> raise", False, setup_body=b"<html>captive portal</html>")

with tempfile.TemporaryDirectory() as td:
    inst = Path(td) / "SachDichPro"
    inst.mkdir()
    (inst / UPD.INSTALL_INFO).write_text("[Install]\nMode=user\n", encoding="utf-8")
    set_release("v9.9.9")
    rel = UPD.latest_release("1.6.6", asset=UPD.SETUP_ASSET)
    got = UPD.stage_update(rel, inst)
    check("update: stage_update ban cai -> Setup.exe trong updates (khong dong thu muc cai)",
          got == UPD.staged_setup() and not UPD.staging_directory(inst).exists())
    check("update: staged_version ban cai = tag", UPD.staged_version(inst) == "v9.9.9")
    UPD.discard_staging(inst)
    check("update: discard_staging ban cai xoa thu muc updates", not UPD.updates_directory().exists())
    check("update: staged_version sau discard = None", UPD.staged_version(inst) is None)

cmd = UPD.setup_updater_command(Path("s.ps1"), 42, Path("Setup.exe"), "user", Path("a.exe"), Path("l.log"))
check("update: lenh helper Setup an cua so, -NonInteractive, -ExecutionPolicy Bypass",
      cmd[0] == "powershell.exe" and "-NonInteractive" in cmd and "Hidden" in cmd and cmd[cmd.index("-Mode") + 1] == "user")
check("update: SETUP_UPDATER_SCRIPT chua du tham so im lang", " ".join(UPD.SETUP_SILENT_ARGS) in UPD.SETUP_UPDATER_SCRIPT
      and "__SILENT_ARGS__" not in UPD.SETUP_UPDATER_SCRIPT)
check("update: ban moi user chay Setup qua UAC (-Verb RunAs) + /ALLUSERS",
      "-Verb RunAs" in UPD.SETUP_UPDATER_SCRIPT and "/ALLUSERS" in UPD.SETUP_UPDATER_SCRIPT and "/CURRENTUSER" in UPD.SETUP_UPDATER_SCRIPT)
check("update: duong swap ban portable giu nguyen (carry du lieu)",
      "$carryFailed" in UPD.UPDATER_SCRIPT and "Move-WithRetry $item.FullName $dest" in UPD.UPDATER_SCRIPT)


# ---------------------------------------------------------------- 6. helper PowerShell chay that
def find_pwsh():
    # HOME THAT (truoc khi _isolate doi HOME) - home hien tai luc nay la thu muc tam.
    for c in (os.environ.get("SACHDICH_PWSH"), _isolate.real_path("~/workspace/.pwsh/pwsh"),
              shutil.which("pwsh"), shutil.which("powershell")):
        if c and os.path.isfile(c):
            return c
    return None


PWSH = find_pwsh()
if not PWSH:
    skip("helper Setup chay that", "khong co pwsh")
else:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        script = td / "setup_updater.ps1"
        script.write_text(UPD.SETUP_UPDATER_SCRIPT, encoding="utf-8-sig")
        win = os.name == "nt"
        # Setup gia: script ghi lai tham so nhan duoc + thoat voi ma cho truoc.
        # Tren Linux Start-Process can file chay duoc -> dung shell script.
        app_marker = td / "relaunched.txt"
        if win:
            skip("helper Setup chay that (Windows)", "chi kiem tren Linux bang shell gia; Windows that do CI kiem")
        else:
            def make_exe(path, body):
                path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
                path.chmod(0o755)
                return path

            fake_app = make_exe(td / "app.sh", f'echo relaunched >> "{app_marker}"\n')

            def run_helper(rc, pid, tag, mode="user"):
                args_file = td / f"args_{tag}.txt"
                setup = make_exe(td / f"setup_{tag}.sh", f'echo "$@" > "{args_file}"\nexit {rc}\n')
                log = td / f"log_{tag}.txt"
                app_marker.unlink(missing_ok=True)
                p = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(script), "-ProcessId", str(pid),
                                    "-Setup", str(setup), "-Mode", mode, "-AppExe", str(fake_app), "-LogPath", str(log),
                                    "-WaitSeconds", "3"], capture_output=True, text=True, timeout=180)
                time.sleep(0.5)
                return p.returncode, (args_file.read_text() if args_file.exists() else None), \
                    (log.read_text(encoding="utf-8-sig") if log.exists() else ""), app_marker.exists(), setup

            dead = subprocess.Popen([sys.executable, "-c", "pass"])
            dead.wait()
            rc, argv, log, relaunched, setup = run_helper(0, dead.pid, "ok")
            check("helper: Setup thanh cong -> exit 0, Setup nhan /VERYSILENT.../CURRENTUSER/LOG",
                  rc == 0 and argv is not None and all(a in argv for a in UPD.SETUP_SILENT_ARGS)
                  and "/CURRENTUSER" in argv and "/LOG=" in argv, f"rc={rc} args={argv!r}")
            check("helper: thanh cong -> mo lai app + xoa file Setup", relaunched and not setup.exists(), log[-200:])
            rc, argv, log, relaunched, setup = run_helper(5, dead.pid, "fail")
            check("helper: Setup loi (exit 5) -> exit 1, ghi log, mo lai ban cu, giu file Setup",
                  rc == 1 and "exit code 5" in log and relaunched and setup.exists(), f"rc={rc} log={log[-200:]!r}")
            alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                rc, argv, log, relaunched, setup = run_helper(0, alive.pid, "busy")
                check("helper: app chua thoat sau thoi gian cho -> KHONG chay Setup, exit 1",
                      rc == 1 and argv is None and "still running" in log, f"rc={rc} args={argv!r}")
            finally:
                alive.kill()
                alive.wait()

srv.shutdown()
shutil.rmtree(_TMP_LOCAL, ignore_errors=True)
print(f"\n{len(passed)}/{len(passed) + len(failed)} dat, {len(skipped)} bo qua")
sys.exit(1 if failed else 0)
