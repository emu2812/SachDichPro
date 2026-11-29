"""Kem VC++ runtime canh llama-server.exe + chung minh may SACH chay duoc.

Ly do (OCRV, REPORT_OCRV §9.1): llama-server.exe va cac DLL llama.cpp b12722
import VCRUNTIME140.dll / VCRUNTIME140_1.dll / MSVCP140.dll. ZIP chinh thuc KHONG
kem 3 file nay; runner CI co san VC++ redist nen CI xanh nhung may nguoi dung
chua cai VC++ redist -> muc OCR "Ky nhat" khong chay. Exe nam o _internal/llama/
nen Windows KHONG tim DLL cua Python trong _internal/. => chep 3 file vao chinh
thu muc llama (Windows tim DLL trong thu muc cua exe TRUOC System32; 3 file nay
khong phai KnownDLLs nen ban kem luon thang).

Lenh:
  python scripts/vcrt_bundle.py bundle --dest llama
      Chep 3 DLL. Nguon (theo thu tu, ghi ro trong VCRUNTIME-SOURCE.txt):
        1) %SystemRoot%\\System32 (bo VC++ 2015-2022 x64 cai tren runner - 3 file
           cung 1 ban redist),  2) thu muc Python dang chay (sys.base_prefix).
      Thieu bat ky file nao / khong phai PE x64 -> exit 1 (build FAIL).
  python scripts/vcrt_bundle.py check --dir llama
      Doc bang import (thuong + delay-load) cua MOI .exe/.dll trong thu muc:
      moi DLL KHONG thuoc Windows phai nam trong thu muc -> khong thi exit 1.
      Chay duoc tren moi OS (doc PE thuan Python) - Linux dung de test.
  python scripts/vcrt_bundle.py run --dir llama --expect 12722   (chi Windows)
      Chep thu muc sang thu muc tam, chay llama-server.exe --version voi PATH CHI
      gom thu muc tam (+ SystemRoot), duoi che do DEBUG (WaitForDebugEvent) de ghi
      DUONG DAN THAT cua MOI DLL duoc nap. Dat khi: exit 0, in ra so build, 3 DLL
      VC++ nap TU thu muc tam, va moi DLL ngoai %SystemRoot% deu tu thu muc tam.
      (PATH toi gian thoi khong chung minh duoc: loader Windows LUON tim System32
      ma runner co VC++ -> phai xem DLL nap tu dau.)
"""

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

VCRT = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")

# DLL cua Windows (co san tren Windows 10/11 sach). api-ms-win-* / ext-ms-* la
# API set (UCRT = api-ms-win-crt-* co san tu Windows 10).
_OS_DLLS = {
    "kernel32.dll", "kernelbase.dll", "ntdll.dll", "user32.dll", "gdi32.dll", "advapi32.dll",
    "shell32.dll", "ole32.dll", "oleaut32.dll", "ws2_32.dll", "wsock32.dll", "shlwapi.dll",
    "comctl32.dll", "comdlg32.dll", "crypt32.dll", "bcrypt.dll", "secur32.dll", "version.dll",
    "winmm.dll", "psapi.dll", "dbghelp.dll", "iphlpapi.dll", "userenv.dll", "setupapi.dll",
    "rpcrt4.dll", "ucrtbase.dll", "msvcrt.dll", "imm32.dll", "winhttp.dll", "wininet.dll",
    "powrprof.dll", "dwmapi.dll", "uxtheme.dll", "ncrypt.dll", "normaliz.dll", "mswsock.dll",
    "dnsapi.dll", "netapi32.dll", "cfgmgr32.dll", "synchronization.dll", "ntoskrnl.exe",
}


def is_os_dll(name):
    n = name.lower()
    return n in _OS_DLLS or n.startswith("api-ms-win-") or n.startswith("ext-ms-")


# ------------------------------------------------------------------ doc PE (thuan Python)
def _rva_to_off(sections, rva):
    for va, vsz, raw, rsz in sections:
        if va <= rva < va + max(vsz, rsz):
            return rva - va + raw
    return None


def _cstr(data, off):
    end = data.index(b"\0", off)
    return data[off:end].decode("ascii", "replace")


def pe_info(path):
    """-> dict(machine, imports=[ten DLL], delay=[ten DLL]). ValueError neu khong phai PE."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"MZ":
        raise ValueError("khong phai PE (thieu MZ)")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("khong phai PE (thieu chu ky PE)")
    machine, nsec = struct.unpack_from("<HH", data, pe + 4)
    opt_sz = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    dd = opt + (112 if magic == 0x20B else 96)
    ndd = struct.unpack_from("<I", data, dd - 4)[0]
    dirs = [struct.unpack_from("<II", data, dd + 8 * i) for i in range(min(ndd, 16))]
    sec0 = opt + opt_sz
    sections = []
    for i in range(nsec):
        s = sec0 + 40 * i
        vsz, va, rsz, raw = struct.unpack_from("<IIII", data, s + 8)
        sections.append((va, vsz, raw, rsz))

    def names(dir_idx, entry_size, name_field):
        out = []
        if len(dirs) <= dir_idx or not dirs[dir_idx][0]:
            return out
        off = _rva_to_off(sections, dirs[dir_idx][0])
        while off is not None and off + entry_size <= len(data):
            ent = data[off:off + entry_size]
            if ent == b"\0" * entry_size:
                break
            nrva = struct.unpack_from("<I", ent, name_field)[0]
            noff = _rva_to_off(sections, nrva)
            if noff is not None:
                out.append(_cstr(data, noff))
            off += entry_size
        return out

    return {"machine": machine, "imports": names(1, 20, 12), "delay": names(13, 32, 4)}


def check_dir(d, quiet=False):
    """-> (ok, missing{dll: [ai can]}, deps{file: [dll]})."""
    files = {n.lower(): n for n in os.listdir(d)}
    missing, deps = {}, {}
    for low, n in sorted(files.items()):
        if not low.endswith((".exe", ".dll")):
            continue
        info = pe_info(os.path.join(d, n))
        dl = info["imports"] + info["delay"]
        deps[n] = dl
        for dep in dl:
            if not is_os_dll(dep) and dep.lower() not in files:
                missing.setdefault(dep, []).append(n)
    if not quiet:
        for n, dl in deps.items():
            extra = [x for x in dl if not is_os_dll(x)]
            print(f"  {n}: {len(dl)} DLL import, ngoai Windows: {', '.join(extra) or '-'}")
    return not missing, missing, deps


# ------------------------------------------------------------------ bundle
def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _file_version(p):
    if not sys.platform.startswith("win"):
        return "?"
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"(Get-Item '{p}').VersionInfo.FileVersion"],
            capture_output=True, text=True, timeout=30,
        )
        return out.stdout.strip() or "?"
    except Exception:  # noqa: BLE001
        return "?"


def source_dirs():
    out = []
    sr = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if sr:
        out.append(("System32 (VC++ 2015-2022 x64 redist cua may build)", os.path.join(sr, "System32")))
    for p in dict.fromkeys([sys.base_prefix, sys.prefix, os.path.dirname(sys.executable)]):
        out.append((f"Python {sys.version.split()[0]} ({p})", p))
    return out


def bundle(dest, sources=None):
    sources = sources if sources is not None else source_dirs()
    found = {}
    # Uu tien 1 nguon co DU 3 file (cung 1 ban redist); khong co thi lay tung file.
    for label, d in sources:
        if all(os.path.isfile(os.path.join(d, n)) for n in VCRT):
            found = {n: (label, os.path.join(d, n)) for n in VCRT}
            break
    if not found:
        for n in VCRT:
            for label, d in sources:
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    found[n] = (label, p)
                    break
    miss = [n for n in VCRT if n not in found]
    if miss:
        print(f"[FAIL] khong tim thay {', '.join(miss)} o: " + "; ".join(d for _, d in sources), file=sys.stderr)
        return 1
    for n, (_label, p) in found.items():
        try:
            info = pe_info(p)
        except ValueError as e:
            print(f"[FAIL] {p}: {e}", file=sys.stderr)
            return 1
        if info["machine"] != 0x8664:
            print(f"[FAIL] {p}: khong phai x64 (machine=0x{info['machine']:x})", file=sys.stderr)
            return 1
    os.makedirs(dest, exist_ok=True)
    lines = ["VC++ runtime kem canh llama-server.exe (OCR Ky nhat) - SachDich Pro build",
             "Microsoft Visual C++ 2015-2022 Redistributable (x64) - Distributable Code,",
             "xem THIRD_PARTY_NOTICES.md muc 'Microsoft Visual C++ Runtime'.", ""]
    for n, (label, p) in found.items():
        shutil.copy2(p, os.path.join(dest, n))
        q = os.path.join(dest, n)
        lines.append(f"{n}\tnguon={label}\tduong_dan={p}\tsize={os.path.getsize(q)}"
                     f"\tsha256={_sha(q)}\tversion={_file_version(q)}")
        print(f"[OK] {n} <- {p} ({label})")
    with open(os.path.join(dest, "VCRUNTIME-SOURCE.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0


# ------------------------------------------------------------------ run (Windows, debug loader)
def debug_event_type():
    """DEBUG_EVENT dung bo cuc x64 (TRIAGE3, CI wintest #5: llama_clean_run chet
    'OverflowError' o CloseHandle): code/pid/tid (12 byte) + 4 byte PAD de union
    (co con tro HANDLE) nam o offset 16 can 8. Ban cu thieu pad -> doc hFile lech 4
    byte = rac 64-bit. sizeof phai = 176 (x64) / union 160."""
    import ctypes

    class DE(ctypes.Structure):
        # c_uint32 (khong W.DWORD): DWORD Windows = 32 bit; tren Linux wintypes.DWORD
        # = c_ulong 64 bit -> bo test kiem bo cuc tren moi OS dung kieu co dinh.
        _fields_ = [("code", ctypes.c_uint32), ("pid", ctypes.c_uint32), ("tid", ctypes.c_uint32),
                    ("pad", ctypes.c_uint32), ("u", ctypes.c_ubyte * 160)]

    return DE


def _run_debug(exe, args, cwd, env):
    """Chay exe duoi debugger, tra (exit_code, stdout, [duong dan DLL da nap])."""
    import ctypes
    from ctypes import wintypes as W

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    DEBUG_ONLY_THIS_PROCESS = 0x2
    CREATE_UNICODE_ENVIRONMENT = 0x400
    LOAD_DLL, EXIT_PROCESS, CREATE_PROCESS, EXCEPTION = 6, 5, 3, 1
    DBG_CONTINUE, DBG_EXCEPTION_NOT_HANDLED = 0x00010002, 0x80010001

    class SI(ctypes.Structure):
        _fields_ = [("cb", W.DWORD), ("r", W.LPWSTR), ("d", W.LPWSTR), ("t", W.LPWSTR),
                    ("x", W.DWORD), ("y", W.DWORD), ("xs", W.DWORD), ("ys", W.DWORD),
                    ("xc", W.DWORD), ("yc", W.DWORD), ("fa", W.DWORD), ("fl", W.DWORD),
                    ("sw", W.WORD), ("cb2", W.WORD), ("r2", ctypes.c_void_p),
                    ("hi", W.HANDLE), ("ho", W.HANDLE), ("he", W.HANDLE)]

    class PI(ctypes.Structure):
        _fields_ = [("hp", W.HANDLE), ("ht", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]

    DE = debug_event_type()

    class SA(ctypes.Structure):
        _fields_ = [("n", W.DWORD), ("sd", ctypes.c_void_p), ("inh", W.BOOL)]

    rd, wr = W.HANDLE(), W.HANDLE()
    sa = SA(ctypes.sizeof(SA), None, True)
    k32.CreatePipe(ctypes.byref(rd), ctypes.byref(wr), ctypes.byref(sa), 0)
    k32.SetHandleInformation(rd, 1, 0)
    si = SI()
    si.cb = ctypes.sizeof(SI)
    si.fl = 0x100  # STARTF_USESTDHANDLES
    si.ho = si.he = wr
    si.hi = None
    pi = PI()
    cmd = subprocess.list2cmdline([exe] + list(args))
    envb = "".join(f"{k}={v}\0" for k, v in env.items()) + "\0"
    ok = k32.CreateProcessW(None, ctypes.create_unicode_buffer(cmd), None, None, True,
                            DEBUG_ONLY_THIS_PROCESS | CREATE_UNICODE_ENVIRONMENT,
                            ctypes.create_unicode_buffer(envb), cwd, ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        raise OSError(ctypes.get_last_error(), "CreateProcessW loi")
    k32.CloseHandle.argtypes = [W.HANDLE]
    k32.CloseHandle.restype = W.BOOL
    k32.CloseHandle(wr)
    k32.GetFinalPathNameByHandleW.argtypes = [W.HANDLE, W.LPWSTR, W.DWORD, W.DWORD]
    loaded, code, first_bp = [], None, True
    ev = DE()

    def _path(h):
        if not h:
            return None
        buf = ctypes.create_unicode_buffer(1024)
        n = k32.GetFinalPathNameByHandleW(h, buf, 1024, 0)
        k32.CloseHandle(h)
        p = buf.value[:n]
        return p[4:] if p.startswith("\\\\?\\") else p

    import threading

    chunks = []

    def _reader():
        buf = ctypes.create_string_buffer(4096)
        n = W.DWORD()
        while k32.ReadFile(rd, buf, 4096, ctypes.byref(n), None) and n.value:
            chunks.append(buf.raw[:n.value])

    th = threading.Thread(target=_reader, daemon=True)
    th.start()
    while True:
        if not k32.WaitForDebugEvent(ctypes.byref(ev), 120000):
            k32.TerminateProcess(pi.hp, 99)
            raise TimeoutError("llama-server khong ket thuc trong 120 s")
        cont = DBG_CONTINUE
        if ev.code == LOAD_DLL:
            h = ctypes.c_void_p.from_buffer(ev.u, 0).value  # LOAD_DLL_DEBUG_INFO.hFile
            p = _path(h)
            if p:
                loaded.append(p)
        elif ev.code == CREATE_PROCESS:
            h = ctypes.c_void_p.from_buffer(ev.u, 0).value
            _path(h)
        elif ev.code == EXCEPTION:
            exc_code = ctypes.c_uint32.from_buffer(ev.u, 0).value
            if exc_code == 0x80000003 and first_bp:  # breakpoint loader ban dau
                first_bp = False
            else:
                cont = DBG_EXCEPTION_NOT_HANDLED
        elif ev.code == EXIT_PROCESS:
            code = ctypes.c_uint32.from_buffer(ev.u, 0).value
            k32.ContinueDebugEvent(ev.pid, ev.tid, cont)
            break
        k32.ContinueDebugEvent(ev.pid, ev.tid, cont)
    th.join(10)
    k32.CloseHandle(rd)
    k32.CloseHandle(pi.hp)
    k32.CloseHandle(pi.ht)
    return code, b"".join(chunks).decode("utf-8", "replace"), loaded


def _canon(p):
    """Duong dan chuan de so sanh hai ben. TRIAGE4 (wintest #6): duong dan DLL
    nap lay tu GetFinalPathNameByHandleW la dang CHUAN (ten dai day du, giai
    junction/lien ket) trong khi duong dan thu muc co lap di tu TEMP /
    tempfile.mkdtemp co the viet khac (ten 8.3 vd RUNNER~1, junction, tien to
    \\\\?\\) - cung chi mot file nhung startswith so sanh tho that bai va
    danh dau [NGOAI] ca DLL dung trong thu muc. realpath (tren Windows dung
    chinh GetFinalPathNameByHandleW) + cat tien to + normcase cho ca hai ben."""
    p = os.path.realpath(p)
    for pre in ("\\\\?\\", "\\??\\"):
        if p.startswith(pre):
            p = p[len(pre):]
            break
    return os.path.normcase(p)


def _where(pl, isol, srl):
    """Phan loai duong dan DLL DA CHUAN HOA: trong thu muc llama dang chay,
    trong Windows, hay ngoai ca hai. (pl/isol/srl deu qua _canon.)"""
    if pl.startswith(isol + os.sep):
        return "THU MUC LLAMA"
    if pl.startswith(srl + os.sep):
        return "Windows"
    return "NGOAI"


def run_check(d, expect=None):
    if not sys.platform.startswith("win"):
        print("[FAIL] 'run' chi chay tren Windows", file=sys.stderr)
        return 2
    sr = os.environ.get("SystemRoot", r"C:\Windows")
    tmp = tempfile.mkdtemp(prefix="llama_clean_")
    try:
        iso = os.path.join(tmp, "llama")
        shutil.copytree(d, iso)
        env = {"PATH": iso, "SystemRoot": sr, "TEMP": tmp, "TMP": tmp}
        code, out, loaded = _run_debug(os.path.join(iso, "llama-server.exe"), ["--version"], iso, env)
        isol = _canon(iso)
        srl = _canon(sr)
        print(f"  iso={iso!r} isol={isol!r}")
        print(f"  exit={code}  output: {out.strip()[:300]!r}")
        print(f"  {len(loaded)} DLL nap:")
        bad, vc_from = [], {}
        for p in loaded:
            pl = _canon(p)
            where = _where(pl, isol, srl)
            print(f"    [{where}] {p}")
            base = os.path.basename(pl)
            if base in VCRT:
                vc_from[base] = where
            if where == "NGOAI":
                bad.append(p)
        errs = []
        if code != 0:
            errs.append(f"exit code {code}")
        if expect and expect not in out:
            errs.append(f"output khong co '{expect}'")
        for n in VCRT:
            if n in vc_from and vc_from[n] != "THU MUC LLAMA":
                errs.append(f"{n} nap tu {vc_from[n]} (phai tu thu muc llama)")
        if not any(n in vc_from for n in VCRT):
            errs.append("khong thay DLL VC++ nao duoc nap (kiem tra khong co y nghia)")
        if bad:
            errs.append("DLL nap tu ngoai thu muc llama va ngoai Windows: " + ", ".join(bad))
        if errs:
            print("[FAIL] " + "; ".join(errs), file=sys.stderr)
            return 1
        print(f"[OK] llama-server.exe chay tu ban sao co lap (PATH chi = {iso}); "
              f"{', '.join(sorted(vc_from))} nap TU thu muc llama")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bundle")
    b.add_argument("--dest", required=True)
    c = sub.add_parser("check")
    c.add_argument("--dir", required=True)
    c.add_argument("--require-vcrt", action="store_true", help="3 DLL VC++ phai co trong thu muc")
    r = sub.add_parser("run")
    r.add_argument("--dir", required=True)
    r.add_argument("--expect", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "bundle":
        rc = bundle(a.dest)
        if rc:
            return rc
        ok, missing, _ = check_dir(a.dest, quiet=True)
        if not ok:
            print(f"[FAIL] sau khi chep van thieu: {missing}", file=sys.stderr)
            return 1
        return 0
    if a.cmd == "check":
        ok, missing, _ = check_dir(a.dir)
        if a.require_vcrt:
            have = {n.lower() for n in os.listdir(a.dir)}
            for n in VCRT:
                if n not in have:
                    ok = False
                    missing.setdefault(n, []).append("(bat buoc kem)")
        if not ok:
            for dep, who in missing.items():
                print(f"[FAIL] thieu {dep} (can boi: {', '.join(who)})", file=sys.stderr)
            return 1
        print(f"[OK] {a.dir}: moi DLL khong thuoc Windows deu nam trong thu muc")
        return 0
    return run_check(a.dir, a.expect)


if __name__ == "__main__":
    sys.exit(main())
