"""wintest: chay 1 buoc do tren Windows that, ghi log + thoi gian + RAM dinh.

python wintest/run_stage.py <ten_buoc> [--affinity K] [--timeout S] -- <lenh ...>

- Ghi wintest_out/<ten_buoc>/stage.log (stdout+stderr tho, UTF-8) va
  wintest_out/<ten_buoc>/stage.json: rc, giay, RAM dinh (MB, tong cay tien
  trinh, lay mau 0.5 s bang psutil), affinity, may (Windows build, CPU, so
  nhan), dong ket qua cuoi cua log.
- --affinity K: ghim tien trinh (va tien trinh con khi tao ra) vao K CPU
  logic dau tien -> mo phong may 2 nhan cu (i5 the he 5). Ghi ro
  day la gioi han CPU, KHONG phai may cham hon.
- Tra ve dung rc cua lenh (buoc workflow dat continue-on-error, buoc
  tong ket cuoi moi quyet dinh do/xanh) -> moi buoc deu chay va deu co log.
"""
import json
import os
import platform
import subprocess
import sys
import time

import psutil

OUT_ROOT = os.environ.get("WINTEST_OUT", "wintest_out")


def _machine():
    info = {
        "platform": platform.platform(),
        "win_ver": platform.win32_ver() if hasattr(platform, "win32_ver") else None,
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpus": psutil.cpu_count(),
        "physical_cpus": psutil.cpu_count(logical=False),
        "ram_gb": round(psutil.virtual_memory().total / 2**30, 2),
        "python": sys.version.split()[0],
        "runner_image": os.environ.get("ImageOS", ""),
        "runner_image_version": os.environ.get("ImageVersion", ""),
        "runner_name": os.environ.get("RUNNER_NAME", ""),
    }
    return info


def _tree(p):
    try:
        return [p] + p.children(recursive=True)
    except psutil.Error:
        return [p]


def _child_env(cmd, aff):
    """Moi truong cho tien trinh con. TRIAGE4 (wintest #6): buoc workflow chay
    duoi pwsh 7 -> python -> powershell 5.1 thua huong PSModulePath cua pwsh 7
    (thu muc Modules cua PS7 dung truoc) -> 5.1 co the nap nham ban
    Microsoft.PowerShell.Utility 7.0.0.0 va mot so cmdlet (vd Get-FileHash o
    installer_build) khong con nhan ra. Xoa bien nay khoi moi truong con khi
    chay powershell de 5.1 tu dung duong dan mac dinh cua no (khong anh huong
    pwsh/python)."""
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if aff:
        # Tesseract/OpenMP/onnxruntime: so luong khop so nhan duoc ghim.
        env["OMP_THREAD_LIMIT"] = str(aff)
        env["OMP_NUM_THREADS"] = str(aff)
    if cmd and os.path.basename(cmd[0]).lower() in ("powershell", "powershell.exe"):
        env.pop("PSModulePath", None)
    return env


def main():
    argv = sys.argv[1:]
    if "--" not in argv or not argv:
        print(__doc__)
        return 2
    i = argv.index("--")
    opts, cmd = argv[:i], argv[i + 1:]
    name = opts[0]
    aff = 0
    timeout = 0.0
    if "--affinity" in opts:
        aff = int(opts[opts.index("--affinity") + 1])
    if "--timeout" in opts:
        timeout = float(opts[opts.index("--timeout") + 1])
    d = os.path.join(OUT_ROOT, name)
    os.makedirs(d, exist_ok=True)
    env = _child_env(cmd, aff)
    env["WINTEST_STAGE_DIR"] = os.path.abspath(d)
    t0 = time.time()
    peak = 0
    cpus = list(range(min(aff, psutil.cpu_count()))) if aff else None
    with open(os.path.join(d, "stage.log"), "wb") as logf:
        proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
        pp = psutil.Process(proc.pid)
        timed_out = False
        while proc.poll() is None:
            rss = 0
            for c in _tree(pp):
                try:
                    if cpus:
                        if c.cpu_affinity() != cpus:
                            c.cpu_affinity(cpus)
                    rss += c.memory_info().rss
                except psutil.Error:
                    pass
            peak = max(peak, rss)
            if timeout and time.time() - t0 > timeout:
                timed_out = True
                for c in reversed(_tree(pp)):
                    try:
                        c.kill()
                    except psutil.Error:
                        pass
                break
            time.sleep(0.5)
        rc = proc.wait()
    sec = time.time() - t0
    tail = ""
    try:
        with open(os.path.join(d, "stage.log"), "rb") as f:
            lines = f.read().decode("utf-8", "replace").strip().splitlines()
        tail = "\n".join(lines[-8:])
    except OSError:
        pass
    res = {
        "stage": name, "cmd": cmd, "rc": rc, "timed_out": timed_out,
        "sec": round(sec, 1), "peak_rss_mb": round(peak / 2**20, 1),
        "affinity_cpus": cpus, "machine": _machine(), "log_tail": tail,
    }
    with open(os.path.join(d, "stage.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f"[{name}] rc={rc} {sec:.1f}s peak={peak / 2**20:.0f}MB aff={cpus}")
    print(tail)
    return rc


if __name__ == "__main__":
    sys.exit(main())
