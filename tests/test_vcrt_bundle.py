"""OCRV §9.1 (coordinator 2026-11-26) - kem VC++ runtime canh llama-server.exe.

Chay:  python tests/test_vcrt_bundle.py      (moi OS, khong mang)

  P. Bo doc PE thuan Python (scripts/vcrt_bundle.py) doc dung bang import thuong +
     delay-load (PE gia lap tao trong test) -> phan biet DLL Windows / DLL phai kem.
  C. check: thu muc thieu VCRUNTIME140 / VCRUNTIME140_1 / MSVCP140 -> FAIL, liet ke
     ai can; du -> OK. --require-vcrt bat buoc co 3 file.
  B. bundle: nguon co DU 3 file duoc uu tien (cung 1 ban redist); thieu file ->
     exit 1 (build FAIL, khong chep do dang); file khong phai PE / khong phai x64
     -> exit 1; ghi VCRUNTIME-SOURCE.txt (nguon, sha256).
  R. llama.cpp b12722 THAT (neu co thu muc tai san): ban goc thieu dung 3 DLL VC++,
     sau khi kem -> check OK.
  W. Workflow (stage_public_workflows): build-windows.yml + wintest.yml co buoc
     bundle (truoc PyInstaller) + check + run tren ban sao co lap; NOTICES co muc
     Microsoft Visual C++ Runtime.
"""

import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import io  # noqa: E402
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402

import vcrt_bundle as V  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:400]}")


def make_pe(path, imports=(), delay=(), machine=0x8664):
    """PE32+ toi thieu: 1 section chua bang import (+ delay import)."""
    sec_va, sec_raw = 0x1000, 0x400
    body = bytearray()
    n_imp, n_dl = len(imports), len(delay)
    imp_off = 0
    dl_off = 20 * (n_imp + 1)
    str_off = dl_off + 32 * (n_dl + 1)
    strings = bytearray()
    name_rva = []
    for n in list(imports) + list(delay):
        name_rva.append(sec_va + str_off + len(strings))
        strings += n.encode() + b"\0"
    body += b"\0" * str_off + strings
    for i in range(n_imp):
        struct.pack_into("<I", body, imp_off + 20 * i + 12, name_rva[i])
    for i in range(n_dl):
        struct.pack_into("<I", body, dl_off + 32 * i + 4, name_rva[n_imp + i])
    hdr = bytearray(sec_raw)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, 0x40)
    hdr[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", hdr, 0x44, machine, 1, 0, 0, 0, 240, 0x2022)
    opt = 0x58
    struct.pack_into("<H", hdr, opt, 0x20B)
    struct.pack_into("<I", hdr, opt + 108, 16)
    dd = opt + 112
    if n_imp:
        struct.pack_into("<II", hdr, dd + 8 * 1, sec_va + imp_off, 20 * (n_imp + 1))
    if n_dl:
        struct.pack_into("<II", hdr, dd + 8 * 13, sec_va + dl_off, 32 * (n_dl + 1))
    sh = opt + 240
    hdr[sh:sh + 8] = b".idata\0\0"
    size = (len(body) + 0x1FF) & ~0x1FF
    struct.pack_into("<IIII", hdr, sh + 8, size, sec_va, size, sec_raw)
    with open(path, "wb") as f:
        f.write(bytes(hdr) + bytes(body) + b"\0" * (size - len(body)))


def run(argv):
    o, e = io.StringIO(), io.StringIO()
    with redirect_stdout(o), redirect_stderr(e):
        rc = V.main(argv)
    return rc, o.getvalue() + e.getvalue()


W = tempfile.mkdtemp(prefix="vcrt ")
# ------------------------------------------------------------------ P
print("== P. doc PE ==")
p = os.path.join(W, "a.dll")
make_pe(p, ["KERNEL32.dll", "VCRUNTIME140.dll", "api-ms-win-crt-runtime-l1-1-0.dll"], ["MSVCP140.dll"])
info = V.pe_info(p)
check("P1 bang import thuong doc dung", info["imports"] == ["KERNEL32.dll", "VCRUNTIME140.dll",
                                                            "api-ms-win-crt-runtime-l1-1-0.dll"], info)
check("P2 bang delay-load doc dung", info["delay"] == ["MSVCP140.dll"], info)
check("P3 machine x64", info["machine"] == 0x8664)
check("P4 DLL Windows / API set la cua Windows; VC++ KHONG",
      V.is_os_dll("KERNEL32.dll") and V.is_os_dll("api-ms-win-crt-heap-l1-1-0.dll")
      and not any(V.is_os_dll(n) for n in ("VCRUNTIME140.dll", "vcruntime140_1.dll", "MSVCP140.dll", "libomp.dll")))
open(os.path.join(W, "x.dll"), "wb").write(b"not a pe")
try:
    V.pe_info(os.path.join(W, "x.dll"))
    check("P5 file khong phai PE -> ValueError", False)
except ValueError:
    check("P5 file khong phai PE -> ValueError", True)

# ------------------------------------------------------------------ C
print("== C. check ==")
L = os.path.join(W, "llama")
os.makedirs(L)
make_pe(os.path.join(L, "llama-server.exe"), ["llama-server-impl.dll", "VCRUNTIME140.dll", "KERNEL32.dll"])
make_pe(os.path.join(L, "llama-server-impl.dll"), ["MSVCP140.dll", "VCRUNTIME140_1.dll", "VCRUNTIME140.dll"],
        ["ggml-cpu-x64.dll"])
make_pe(os.path.join(L, "ggml-cpu-x64.dll"), ["VCRUNTIME140.dll"])
open(os.path.join(L, "LICENSE-llama.cpp.txt"), "w").write("MIT")
rc, out = run(["check", "--dir", L])
check("C1 thieu 3 DLL VC++ -> exit 1, liet ke du 3", rc == 1 and all(
    f"thieu {n}" in out for n in ("VCRUNTIME140.dll", "VCRUNTIME140_1.dll", "MSVCP140.dll")), out)
check("C2 ... va noi ro ai can (llama-server.exe can VCRUNTIME140)", "llama-server.exe" in out, out)
os.remove(os.path.join(L, "ggml-cpu-x64.dll"))
rc, out = run(["check", "--dir", L])
check("C3 DLL delay-load cua llama (ggml-cpu-x64) mat -> cung bao thieu", rc == 1 and "thieu ggml-cpu-x64.dll" in out,
      out)
make_pe(os.path.join(L, "ggml-cpu-x64.dll"), ["VCRUNTIME140.dll"])

# ------------------------------------------------------------------ B
print("== B. bundle ==")
S1, S2 = os.path.join(W, "sys32"), os.path.join(W, "python")
os.makedirs(S1)
os.makedirs(S2)
for n in V.VCRT:
    make_pe(os.path.join(S2, n), ["KERNEL32.dll"])
make_pe(os.path.join(S1, "vcruntime140.dll"), ["KERNEL32.dll"])  # S1 chi co 1/3
srcs = [("System32 gia lap", S1), ("Python gia lap", S2)]
rc = V.bundle(L, srcs)
man = open(os.path.join(L, "VCRUNTIME-SOURCE.txt"), encoding="utf-8").read()
check("B1 nguon co DU 3 file duoc uu tien (Python gia lap, khong tron System32 1/3)",
      rc == 0 and man.count("nguon=Python gia lap") == 3 and "System32 gia lap" not in man, man)
check("B2 VCRUNTIME-SOURCE.txt ghi duong dan + sha256 tung file",
      all(f"{n}\tnguon=" in man for n in V.VCRT) and man.count("sha256=") == 3, man)
rc, out = run(["check", "--dir", L, "--require-vcrt"])
check("B3 sau khi kem -> check --require-vcrt OK", rc == 0, out)

L2 = os.path.join(W, "llama2")
os.makedirs(L2)
S3 = os.path.join(W, "partial")
os.makedirs(S3)
make_pe(os.path.join(S3, "vcruntime140.dll"), ["KERNEL32.dll"])
make_pe(os.path.join(S3, "msvcp140.dll"), ["KERNEL32.dll"])
e = io.StringIO()
with redirect_stderr(e), redirect_stdout(io.StringIO()):
    rc = V.bundle(L2, [("chi 2/3", S3)])
check("B4 thieu vcruntime140_1.dll o moi nguon -> exit 1, KHONG chep do dang",
      rc == 1 and "vcruntime140_1.dll" in e.getvalue() and not os.listdir(L2), (rc, e.getvalue(), os.listdir(L2)))
S4 = os.path.join(W, "x86")
os.makedirs(S4)
for n in V.VCRT:
    make_pe(os.path.join(S4, n), ["KERNEL32.dll"], machine=0x14C)
with redirect_stderr(e), redirect_stdout(io.StringIO()):
    rc = V.bundle(L2, [("x86", S4)])
check("B5 DLL x86 (sai kien truc) -> exit 1", rc == 1 and "x64" in e.getvalue() and not os.listdir(L2))
S5 = os.path.join(W, "junk")
os.makedirs(S5)
for n in V.VCRT:
    open(os.path.join(S5, n), "wb").write(b"junk")
with redirect_stderr(e), redirect_stdout(io.StringIO()):
    rc = V.bundle(L2, [("junk", S5)])
check("B6 file khong phai PE -> exit 1", rc == 1 and not os.listdir(L2))
if not sys.platform.startswith("win"):
    rc, out = run(["run", "--dir", L])
    check("B7 'run' ngoai Windows -> exit 2 (khong gia vo dat)", rc == 2 and "chi chay tren Windows" in out, out)

# ------------------------------------------------------------------ R
print("== R. llama.cpp b12722 that ==")
# (_isolate doi HOME -> duong dan tinh tu ROOT, khong dung ~)
REAL = os.environ.get("SACHDICH_LLAMA_WIN") or os.path.join(ROOT, "..", "v166-gate", "fix45", "final", "OCRV",
                                                            "llama_win")
if os.path.isfile(os.path.join(REAL, "llama-server.exe")):
    import shutil

    R = os.path.join(W, "real")
    shutil.copytree(REAL, R, ignore=shutil.ignore_patterns(*V.VCRT, "VCRUNTIME-SOURCE.txt"))
    _ok, missing, deps = V.check_dir(R, quiet=True)
    check("R1 ban goc b12722: thieu DUNG 3 DLL VC++ (khong hon, khong kem)",
          sorted(m.lower() for m in missing) == sorted(V.VCRT), sorted(missing))
    check("R2 llama-server.exe import VCRUNTIME140 + llama-server-impl.dll",
          {"VCRUNTIME140.dll", "llama-server-impl.dll"} <= set(deps.get("llama-server.exe", [])),
          deps.get("llama-server.exe"))
    with redirect_stdout(io.StringIO()):
        V.bundle(R, srcs)
    ok, missing, _ = V.check_dir(R, quiet=True)
    check("R3 sau khi kem 3 DLL -> moi DLL khong thuoc Windows deu co", ok, missing)
else:
    print(f"[BO QUA] R: khong co thu muc llama.cpp that ({REAL}) - chay scripts/fetch_llama_server.py --dest ...")

# ------------------------------------------------------------------ W
print("== W. workflow + NOTICES ==")
WF = os.environ.get("SACHDICH_STAGE_WF") or os.path.join(ROOT, "..", "gh_chunks165", "stage_public_workflows",
                                                         ".github", "workflows")
if not os.path.isdir(WF):  # repo cong khai: workflow nam ngay trong repo
    WF = os.path.join(ROOT, ".github", "workflows")
if os.path.isdir(WF):
    b = open(os.path.join(WF, "build-windows.yml"), encoding="utf-8").read()
    i_b = b.find("vcrt_bundle.py bundle --dest llama")
    i_py = b.find("python -m PyInstaller")
    check("W1 build-windows: bundle TRUOC PyInstaller", 0 < i_b < i_py, (i_b, i_py))
    check("W2 build-windows: check --require-vcrt + run --expect 12722 tren goi da build",
          'vcrt_bundle.py check --dir $llama --require-vcrt' in b and "vcrt_bundle.py run --dir $llama --expect 12722" in b)
    t = open(os.path.join(WF, "wintest.yml"), encoding="utf-8").read()
    check("W3 wintest: bundle sau fetch_llama_server + check + run ban sao co lap",
          "vcrt_bundle.py bundle --dest llama" in t and "llama_clean_machine" in t and "llama_clean_run" in t)
else:
    print(f"[BO QUA] W: khong co {WF}")
# TRIAGE3 (CI wintest #5 llama_clean_run: OverflowError o CloseHandle - union
# DEBUG_EVENT lech 4 byte -> hFile rac). Bo cuc x64 kiem duoc tren MOI OS.
import ctypes as _ct  # noqa: E402

_DE = V.debug_event_type()
if _ct.sizeof(_ct.c_void_p) == 8:
    check("D1 DEBUG_EVENT x64: union o offset 16 (co pad sau tid)", _DE.u.offset == 16, _DE.u.offset)
    check("D2 DEBUG_EVENT x64: sizeof = 176", _ct.sizeof(_DE) == 176, _ct.sizeof(_DE))
_src = open(os.path.join(ROOT, "scripts", "vcrt_bundle.py"), encoding="utf-8").read()
check("D3 _run_debug khai bao CloseHandle.argtypes = [HANDLE] truoc khi dong handle",
      "k32.CloseHandle.argtypes = [W.HANDLE]" in _src
      and _src.find("k32.CloseHandle.argtypes") < _src.find("k32.CloseHandle(wr)"))
# TRIAGE4 (wintest #6): hai duong dan cung chi mot file nhung viet khac nhau
# (ten 8.3 / junction / lien ket / tien to \\?\) phai phan loai giong nhau.
# Dung ham THAT _canon/_where (khong mock). Mo phong dung tinh huong that:
# thu muc chay iso di tu TEMP (co the la dang lien ket/junction), con duong
# dan DLL nap do GetFinalPathNameByHandleW tra ve LUON la dang chuan (that).
_tmp = tempfile.mkdtemp(prefix="t4_d4_")
try:
    _real = os.path.join(_tmp, "llama")
    os.mkdir(_real)
    _dll = os.path.join(_real, "vcruntime140.dll")
    open(_dll, "wb").write(b"fake-dll")
    _link = os.path.join(_tmp, "link_llama")
    os.symlink(_real, _link)
    _iso_link = _link                      # dang viet cua TEMP (lien ket)
    _dll_real = _dll                       # dang viet GetFinalPathNameByHandleW tra ve
    _old_iso = os.path.normcase(os.path.abspath(_iso_link))
    _old_pl = os.path.normcase(os.path.abspath(_dll_real))
    check("D4a code CU: duong dan DLL that KHONG startswith thu muc dang lien ket (tai hien loi wintest #6)",
          not _old_pl.startswith(_old_iso + os.sep), (_old_pl, _old_iso))
    check("D4b _canon: duong dan qua lien ket == duong dan that",
          V._canon(os.path.join(_link, "vcruntime140.dll")) == V._canon(_dll))
    check("D4c _where: DLL trong thu muc chay (iso dang lien ket, DLL dang that) = THU MUC LLAMA",
          V._where(V._canon(_dll_real), V._canon(_iso_link),
                   V._canon(os.path.join(_tmp, "windows"))) == "THU MUC LLAMA")
    _win = os.path.join(_tmp, "windows")
    os.mkdir(_win)
    _sysdll = os.path.join(_win, "kernel32.dll")
    open(_sysdll, "wb").write(b"fake-dll")
    _outside = V._canon(os.path.join(_tmp, "nope", "x.dll"))  # ngoai ca hai thu muc
    check("D4d _where: DLL Windows = Windows, DLL ngoai = NGOAI",
          V._where(V._canon(_sysdll), V._canon(_iso_link), V._canon(_win)) == "Windows"
          and V._where(_outside, V._canon(_iso_link), V._canon(_win)) == "NGOAI")
finally:
    import shutil
    shutil.rmtree(_tmp, ignore_errors=True)


N = open(os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), encoding="utf-8").read()
check("W4 THIRD_PARTY_NOTICES co muc Microsoft Visual C++ Runtime (3 file, Distributable Code)",
      "Microsoft Visual C++ Runtime" in N and all(n in N for n in V.VCRT) and "Distributable Code" in N)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
