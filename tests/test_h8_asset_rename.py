"""H8 - nguoi dung ban ZIP v1.6.5 / v1.6.6 KHONG BAO GIO mat du lieu khi
v1.6.7 ra mat.

Updater cu (v1.6.5 + v1.6.6) chi tim asset ten "SachDichPro-Windows.zip".
Helper cua v1.6.5 doi ca thu muc roi XOA "<install>.old" -> settings, bo nho
dich, tu vung, du an nam canh exe bi xoa. Quyet dinh: tu v1.6.7 ZIP portable
phat hanh duoi ten MOI "SachDichPro-Windows-portable.zip" va KHONG con asset
ten cu -> updater cu thay url rong -> khong bao gio tu doi cho. Nguoi dung cu
len bang Setup.exe (nhap du lieu tu thu muc ZIP cu) hoac giai nen tay.

Test nay khoa chat quyet dinh do:
  A  app/update.py: WINDOWS_ASSET la ten moi, khac ten cu
  W  workflow: publish co portable + Setup + ca 2 .sha256, KHONG co dong ten cu;
     release body co ghi chu tieng Viet cho nguoi dung v1.6.5/v1.6.6
  N  muc goc cua dist v1.6.7 (SachDichPro.exe, _internal, tesseract) khong trung
     ten du lieu nguoi dung; workflow chan build neu dist co muc goc la
  I  Setup nhap ca exports + tim thu muc giai nen ZIP ten moi
  U  latest_release() cua ban MOI van tim duoc asset ten moi (may chu gia)

Chay: python tests/test_h8_asset_rename.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import http.server
import json
import os
import re
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import yaml  # noqa: E402

from app import update as U  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
LEGACY = "SachDichPro-Windows.zip"
USER_DATA_NAMES = ("settings.json", "translate_cache.db", "vocab.db", "projects", "exports",
                   "sachdich.log", "provider_cooldown.json", "offline_models", "storage", "layout_models")

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {detail}")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8-sig") as fh:
        return fh.read()


# ---------------------------------------------------------------- A
check("A1 WINDOWS_ASSET khac ten cu", U.WINDOWS_ASSET != LEGACY, repr(U.WINDOWS_ASSET))
check("A2 WINDOWS_ASSET = SachDichPro-Windows-portable.zip", U.WINDOWS_ASSET == "SachDichPro-Windows-portable.zip")
check("A3 LEGACY_WINDOWS_ASSET ghi lai ten cu (de test/ghi chu)", getattr(U, "LEGACY_WINDOWS_ASSET", None) == LEGACY)
check("A4 SETUP_ASSET giu nguyen", U.SETUP_ASSET == "SachDichPro-Setup.exe")
check("A5 asset_for(portable) = ten moi", U.asset_for("portable") == U.WINDOWS_ASSET)
check("A6 Release mac dinh dung ten moi", U.Release("v1", "", 0).asset == U.WINDOWS_ASSET)

# ---------------------------------------------------------------- W
wf_text = read(".github/workflows/build-windows.yml")
wf = yaml.safe_load(wf_text)
check("W1 workflow YAML parse duoc", isinstance(wf, dict) and "jobs" in wf)
publish_steps = wf["jobs"]["publish"]["steps"]
rel_step = [s for s in publish_steps if str(s.get("uses", "")).startswith("softprops/action-gh-release")]
check("W2 co buoc softprops/action-gh-release", len(rel_step) == 1)
files = [ln.strip() for ln in rel_step[0]["with"]["files"].splitlines() if ln.strip()] if rel_step else []
names = [os.path.basename(f) for f in files]
check("W3 publish KHONG co asset ten cu", LEGACY not in names and LEGACY + ".sha256" not in names, str(names))
for need in (U.WINDOWS_ASSET, U.WINDOWS_ASSET + ".sha256", U.SETUP_ASSET, U.SETUP_ASSET + ".sha256"):
    check(f"W4 publish co {need}", need in names)
check("W5 khong noi nao trong workflow tao file ten cu",
      re.search(r"SachDichPro-Windows\.zip", wf_text) is None)
upload = [s for s in wf["jobs"]["build"]["steps"] if s.get("name", "").startswith("Tai len ZIP + Setup")]
up_paths = [ln.strip() for ln in upload[0]["with"]["path"].splitlines() if ln.strip()] if upload else []
check("W6 artifact build->publish dung ten moi",
      U.WINDOWS_ASSET in up_paths and U.WINDOWS_ASSET + ".sha256" in up_paths and LEGACY not in up_paths, str(up_paths))
verify = [s for s in publish_steps if "sha256sum -c" in str(s.get("run", ""))]
check("W7 publish doi chieu SHA-256 file ten moi",
      bool(verify) and f"sha256sum -c {U.WINDOWS_ASSET}.sha256" in verify[0]["run"])
body = rel_step[0]["with"].get("body", "") if rel_step else ""
check("W8 release body: ghi chu cho nguoi dung v1.6.5/v1.6.6 -> Setup.exe",
      "v1.6.5" in body and "v1.6.6" in body and "SachDichPro-Setup.exe" in body
      and "KHÔNG cài bản này" in body and "bảo vệ dữ liệu" in body)
check("W9 release body nhac dung ten ZIP moi", U.WINDOWS_ASSET in body and LEGACY not in body)

# ---------------------------------------------------------------- N
spec = read("SachDichPro.spec")
coll = spec[spec.index("COLLECT("):]
m = re.search(r'name="([^"]+)"', coll)
check("N1 COLLECT name=SachDichPro (dist/SachDichPro)", bool(m) and m.group(1) == "SachDichPro")
check("N2 spec khong doi contents_directory (datas nam trong _internal)", "contents_directory" not in spec)
exe_name = re.search(r'EXE\((?:.|\n)*?name="([^"]+)"', spec).group(1) + ".exe"
dist_top = {exe_name, "_internal", "tesseract"}
# Moi duong "dist\SachDichPro\<muc goc>..." workflow nhac toi (Copy-Item dich, Test-Path...).
copies = set(re.findall(r'dist\\SachDichPro\\([^"\\\s*]+)', wf_text))
check("N3a quet duoc duong dist trong workflow (test khong rong)", "tesseract" in copies and exe_name in copies,
      str(sorted(copies)))
dest = set(re.findall(r'Copy-Item [^\n]*?"dist\\SachDichPro\\([^"\\]+)"', wf_text))
check("N3 workflow chi Copy-Item vao goc dist: tesseract (\"*\" = nguon chep ra)", dest - {"*"} == {"tesseract"}, str(sorted(dest)))
check("N4 muc goc dist khong trung ten du lieu nguoi dung",
      not (dist_top & set(USER_DATA_NAMES)), f"dist={sorted(dist_top)}")
check("N5 muc goc dist khong trung case-insensitive (NTFS)",
      not ({n.lower() for n in dist_top} & {n.lower() for n in USER_DATA_NAMES}))
clean = [s for s in wf["jobs"]["build"]["steps"] if s.get("name", "").startswith("Don file chay thu")]
crun = clean[0]["run"] if clean else ""
check("N6 workflow chan build neu dist co muc goc ngoai allowlist",
      '$allowed = @("SachDichPro.exe", "_internal", "tesseract")' in crun and "exit 1" in crun)
for n in USER_DATA_NAMES:
    if n in ("storage", "layout_models", "offline_models"):
        check(f"N7 don {n} goc dist truoc khi nen", f'"$dir\\{n}"' in crun)
steps = [s.get("name", "") for s in wf["jobs"]["build"]["steps"]]
i_clean = next(i for i, n in enumerate(steps) if n.startswith("Don file chay thu"))
i_zip = next(i for i, n in enumerate(steps) if n.startswith("Nen thanh file ZIP"))
check("N8 buoc don + allowlist chay NGAY truoc nen ZIP", i_clean == i_zip - 1)

# ---------------------------------------------------------------- I
iss = read("installer/SachDichPro.iss")
check("I1 Setup nhap exports tu ban ZIP cu", "ImportItem(Src, Dst, 'exports');" in iss)
for item in ("settings.json", "translate_cache.db", "vocab.db", "projects", "offline_models"):
    check(f"I2 Setup nhap {item}", f"ImportItem(Src, Dst, '{item}');" in iss)
check("I3 Setup tim thu muc giai nen ZIP ten moi (Desktop + Downloads)",
      "{userdesktop}\\SachDichPro-Windows-portable'" in iss
      and "{%USERPROFILE}\\Downloads\\SachDichPro-Windows-portable'" in iss)
check("I4 Setup van tim thu muc ZIP cu (ten nguoi dung)",
      "SachDichPro-Windows (5)" in iss and "{userdesktop}\\SachDichPro-Windows'" in iss)
m = re.search(r"SetArrayLength\(Cands, (\d+)\);", iss)
idx = [int(x) for x in re.findall(r"Cands\[(\d+)\] :=", iss)]
check("I5 SetArrayLength khop so ung vien", bool(m) and sorted(idx) == list(range(int(m.group(1)))), str(idx))

# ---------------------------------------------------------------- U
class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        body = json.dumps({"tag_name": "v9.0.0", "assets": [
            {"name": n, "browser_download_url": f"{base}/{n}", "size": 10}
            for n in (U.SETUP_ASSET, U.SETUP_ASSET + ".sha256", U.WINDOWS_ASSET, U.WINDOWS_ASSET + ".sha256")]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ[U.API_ENV_VAR] = f"http://127.0.0.1:{srv.server_address[1]}/latest"
try:
    r = U.latest_release("1.6.7", asset=U.WINDOWS_ASSET)
    check("U1 ban moi (portable) tim duoc ZIP ten moi + .sha256",
          r is not None and r.url.endswith("/" + U.WINDOWS_ASSET) and r.sha256_url.endswith(U.WINDOWS_ASSET + ".sha256"),
          repr(r))
    r = U.latest_release("1.6.7", asset=LEGACY)
    check("U2 ai tim ten cu (= updater v1.6.5/v1.6.6) -> url rong", r is not None and r.url == "", repr(r))
finally:
    os.environ.pop(U.API_ENV_VAR, None)
    srv.shutdown()

# ---------------------------------------------------------------- README
readme = read("README.md")
check("R1 README dung ten ZIP moi, khong con ten cu", U.WINDOWS_ASSET in readme and LEGACY not in readme)
check("R2 README huong dan nguoi dung v1.6.5/v1.6.6 dung Setup.exe",
      "v1.6.5" in readme and "v1.6.6" in readme and "SachDichPro-Setup.exe" in readme)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}" if not failed else f"\nFAILED {len(failed)}: {failed}")
sys.exit(1 if failed else 0)
