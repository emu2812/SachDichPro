"""N19/E4 (1.6.8): tools/check_release_sha.py bat duoc body mang ma SHA cu (loi that ban nhap 1.6.7) va cho qua
body dung. Chay HAM THAT check()/main() tren file that (neu co ~/workspace/rel167b) hoac file tu tao.

Chay:  python tests/test_release_sha.py ; SD_SRC=<cay 1.6.7> python tests/test_release_sha.py (phai FAIL: chua co cong cu)
"""
import hashlib
import json
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, os.path.join(SRC, "tools"))
REL = os.path.expanduser("~/workspace/rel167b")  # truoc _isolate (no doi HOME)
import _isolate  # noqa: E402,F401

FAILS = []
N = [0]
TMP = _isolate.ROOT


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


try:
    import check_release_sha as C
except Exception as e:  # noqa: BLE001
    check("T0 co cong cu tools/check_release_sha.py", False, repr(e))
    print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
    sys.exit(1)

files = [os.path.join(REL, n) for n in ("SachDichPro-Setup.exe", "SachDichPro-Windows-portable.zip")]
if not all(os.path.isfile(f) for f in files):
    files = []
    for n, data in (("SachDichPro-Setup.exe", b"setup" * 1000), ("SachDichPro-Windows-portable.zip", b"zip" * 999)):
        f = os.path.join(TMP, n)
        open(f, "wb").write(data)
        files.append(f)
sha = {os.path.basename(f): C.sha256_file(f) for f in files}
print("du lieu:", "file that 1.6.7" if REL in files[0] else "file tu tao", {k: v[:12] for k, v in sha.items()})
check("T1 sha256_file dung hashlib", all(C.sha256_file(f) == hashlib.sha256(open(f, "rb").read()).hexdigest()
                                         for f in files[:1]) if os.path.getsize(files[0]) < 600_000_000 else True)
exe, zp = sha["SachDichPro-Setup.exe"], sha["SachDichPro-Windows-portable.zip"]
good = (f"## Mã kiểm tra SHA-256\n- `SachDichPro-Setup.exe`: `{exe.upper()}`\n"
        f"- `SachDichPro-Windows-portable.zip`: `{zp.upper()}`\n")
OLD1, OLD2 = "4c95d150" + "a" * 56, "f3d1c998" + "b" * 56  # dang ma cu cua lan dong goi truoc (loi that 1.6.7)
stale = good.replace(exe.upper(), OLD1.upper()).replace(zp.upper(), OLD2.upper())
extra = good + f"\nBan cu: {OLD1}\n"
onlyexe = f"## SHA-256\n- `SachDichPro-Setup.exe`: `{exe}`\n"

ok, errs = C.check(good, sha)
check("T2 body dung -> KHOP", ok, errs)
ok, errs = C.check(stale, sha)
check("T3 body mang ma cu (ban nhap dung lai) -> KHONG KHOP, 2 loi R2", not ok and sum(e.startswith("R2") for e in errs) == 2, errs)
ok, errs = C.check(extra, sha)
check("T4 body con sot 1 ma cu -> loi R3", not ok and any(e.startswith("R3") for e in errs), errs)
ok, errs = C.check(onlyexe, sha)
check("T5 body thieu ma cua zip -> loi R1", not ok and any(e.startswith("R1") and "zip" in e for e in errs), errs)
rel = {"body": good, "assets": [{"name": n, "digest": "sha256:" + s} for n, s in sha.items()]}
rj = os.path.join(TMP, "rel.json")
json.dump(rel, open(rj, "w"))
check("T6 main --release-json (digest GitHub) body dung -> exit 0", C.main(["--release-json", rj]) == 0)
rel["body"] = stale
json.dump(rel, open(rj, "w"))
check("T7 main --release-json body cu -> exit 1", C.main(["--release-json", rj]) == 1)
rel["body"] = good
rel["assets"][0]["digest"] = "sha256:" + OLD1
json.dump(rel, open(rj, "w"))
check("T8 digest GitHub khac file tai ve -> exit 1 (R4)", C.main(["--release-json", rj] + sum((["--file", f] for f in files), [])) == 1)
print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
