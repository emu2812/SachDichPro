"""CI (Windows that) - muc OCR "Ky nhat": llama-server.exe + LightOnOCR-3 1B
chay qua DUONG APP, tren chinh ban dong goi.

Chung minh nhung gi Linux KHONG chung minh duoc (REPORT_OCRV "can Windows"):
  1. llama-server.exe trong goi (_internal/llama) nap du DLL (--version exit 0)
     va moi file khop SHA-256 da ghim (scripts/fetch_llama_server.py).
  2. GlobalMemoryStatusEx (free_ram_bytes) khop so cua Windows (CIM
     Win32_OperatingSystem.FreePhysicalMemory) trong 25 %.
  3. Tai LightOnOCR-3 1B bang CHINH bo tai cua app (model_store.download: release
     models-v1 -> HF ghim commit; SHA-256 tung file) - hoac --model-dir co san.
  4. ocr_page(muc 'best') tren 1 trang sach ve san (font Windows): ket qua co
     'ocr_vlm', so tu giu nguyen, KHONG sai hon muc Chuan; ghi thoi gian/trang.
  5. Trong luc doc: llama-server o muc uu tien BELOW_NORMAL va nam trong Job
     Object (IsProcessInJob).
  6. Tien trinh app bi giet dot ngot (TerminateProcess) -> llama-server chet theo
     (Job Object KILL_ON_JOB_CLOSE) trong <= 15 s.
  7. end_job -> khong con llama-server nao.
  8. (FIXA, G3b MAJOR-V3) RAM trong TRUOC nap / NGAY SAU nap / truoc trang (ghi
     JSON, chi do - Windows Available co tinh trang file mmap khong?) va moc dung
     giua chung (ram_too_low) KHONG kich hoat o trang dau.
  9. (FIXA, G3b MAJOR-V4) Bam Dung khi llama-server dang xu ly anh (10 s sau khi
     gui request): ghi server da tra header chua; second_read tra ve <= 15 s,
     trang danh dau ocr_vlm_incomplete, khong con llama-server.
Ghi JSON vao --out. Bat ky muc nao sai -> exit 1.

Chay:  python scripts/ci_ocr_vlm_smoke.py --llama dist/SachDichPro/_internal/llama \
           --out wintest_out/ocr_vlm_smoke.json [--model-dir <thu muc co 2 file gguf>]
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
WIN = sys.platform.startswith("win")

REF = (
    "Chronic kidney disease is defined as abnormalities of kidney structure or function, "
    "present for more than three months, with implications for health. The estimated "
    "glomerular filtration rate should be calculated from serum creatinine using the "
    "CKD-EPI equation. Patients with a rate below 30 mL/min/1.73 m2 should be referred "
    "to a nephrologist. Metformin 500 mg twice daily is contraindicated when the rate "
    "falls below 30, and the dose should be reduced to 500 mg once daily between 30 and 45. "
    "Monitor potassium every 3 months in stage 4 disease."
)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_page(font):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (2480, 3508), "white")  # A4 @300 dpi
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(font, 50)  # ~12 pt
    words, lines, cur = REF.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > 2480 - 2 * 250:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    y = 300
    for ln in lines:
        d.text((250, y), ln, fill="black", font=f)
        y += 75
    return img


def word_errors(text):
    from app import ocr_vlm

    got = [t for t in text.split()]
    gt = ocr_vlm.window_align(got, REF.split())
    return sum(1 for i, t in enumerate(got) if gt[i] is not None and t != gt[i])


def win_proc_info(pid):
    import ctypes

    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None, None
    try:
        prio = k32.GetPriorityClass(h)
        injob = ctypes.c_int(0)
        k32.IsProcessInJob(h, None, ctypes.byref(injob))
        return prio, bool(injob.value)
    finally:
        k32.CloseHandle(h)


def pid_alive(pid):
    if WIN:
        import ctypes

        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong(0)
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[2] != "Z"
    except OSError:
        return False


CHILD = r"""
import os, sys, time
sys.path.insert(0, sys.argv[1])
from app import ocr_vlm
s = ocr_vlm.LlamaServer("lighton1b")
s.start()
print("PID", s.proc.pid, flush=True)
time.sleep(600)
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--llama", required=True, help="thu muc chua llama-server(.exe)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--font", default=r"C:\Windows\Fonts\times.ttf" if WIN else "")
    ap.add_argument("--data", default=None, help="thu muc du lieu app (mac dinh: canh --out; KHONG dung tmpfs)")
    a = ap.parse_args(argv)
    base = a.data or os.path.join(os.path.dirname(os.path.abspath(a.out)), "smoke_data")
    os.makedirs(base, exist_ok=True)
    data = tempfile.mkdtemp(prefix="sachdich_vlm_", dir=base)
    try:
        return _main(a, data)
    finally:
        # LUON xoa (ca khi loi giua chung): ban chep mo hinh ~2 GB khong duoc de lai
        # (05:41 ENOSPC tren tmpfs de lai file chep do -> /tmp day -> suite khac vo).
        import shutil

        shutil.rmtree(data, ignore_errors=True)


def _main(a, data):
    os.environ["SACHDICH_DATA_DIR"] = data
    exe = os.path.join(a.llama, "llama-server.exe" if WIN else "llama-server")
    os.environ["SACHDICH_LLAMA_SERVER"] = exe
    from app import config, model_store, ocr_engine, ocr_vlm

    out = {"platform": sys.platform, "checks": {}}
    ok = True

    def check(name, cond, **info):
        nonlocal ok
        out["checks"][name] = dict(ok=bool(cond), **info)
        ok = ok and bool(cond)
        print(("[OK]  " if cond else "[FAIL]") + f" {name} {json.dumps(info, ensure_ascii=False)}", flush=True)

    # 1. exe + DLL + SHA
    if WIN:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import fetch_llama_server as fl

        bad = [n for n, (size, sha) in fl.FILES.items()
               if not (os.path.isfile(os.path.join(a.llama, n)) and os.path.getsize(os.path.join(a.llama, n)) == size
                       and _sha(os.path.join(a.llama, n)) == sha)]
        check("1 moi file llama khop SHA-256 ghim", not bad, bad=bad, n=len(fl.FILES))
    r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60,
                       cwd=a.llama, stdin=subprocess.DEVNULL)
    ver = (r.stdout + r.stderr).strip().splitlines()
    check("1 llama-server --version chay (du DLL)", r.returncode == 0 and any("12722" in v for v in ver),
          rc=r.returncode, out=ver[:3])

    # 2. RAM
    free = ocr_vlm.free_ram_bytes()
    if WIN:
        ps = subprocess.run(["powershell", "-NoProfile", "-Command",
                             "(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory"],
                            capture_output=True, text=True, timeout=60)
        cim = int(ps.stdout.strip()) * 1024
        check("2 GlobalMemoryStatusEx ~ CIM FreePhysicalMemory (<=25%)",
              free and abs(free - cim) <= 0.25 * max(free, cim), app=free, cim=cim)
    else:
        check("2 free_ram_bytes doc duoc", bool(free), app=free)

    # 3. mo hinh
    t0 = time.time()
    m = ocr_vlm.MODELS["lighton1b"]
    if a.model_dir:
        dst = os.path.join(model_store.models_root(), m["pkg"])
        os.makedirs(dst, exist_ok=True)
        files = {}
        import shutil

        for n, size, sha in (m["model"], m["mmproj"]):
            src = os.path.join(a.model_dir, n)
            tgt = os.path.join(dst, n)
            try:
                os.link(src, tgt)
            except OSError:
                # Khac o dia -> phai chep: kiem dung luong TRUOC, khong chep do.
                free = shutil.disk_usage(dst).free
                need = os.path.getsize(src) + 256 * 1024**2
                if free < need:
                    check(f"3 du cho trong de chep {n}", False, free=free, need=need, dest=dst)
                    break
                try:
                    shutil.copyfile(src, tgt)
                except OSError as e:
                    if os.path.exists(tgt):
                        os.remove(tgt)
                    check(f"3 chep {n}", False, error=str(e))
                    break
            check(f"3 {n} khop SHA-256 ghim", _sha(tgt) == sha and os.path.getsize(tgt) == size)
            files[n] = [size, sha]
        if len(files) == 2:  # chi ghi bien nhan khi DU 2 file (khong bien nhan cho ban do)
            model_store._write_receipt(dst, model_store._catalog_map()[m["pkg"]], "ci-model-dir", files)
    else:
        try:
            model_store.download(m["pkg"])
        except Exception as e:  # noqa: BLE001
            check("3 tai LightOnOCR-3 1B bang bo tai cua app", False, error=str(e))
    check("3 LightOnOCR-3 1B da cai (model_store + ocr_vlm)",
          model_store.get(m["pkg"])["status"] == "installed" and ocr_vlm.is_installed("lighton1b"),
          seconds=round(time.time() - t0, 1))
    if not ocr_vlm.is_installed("lighton1b"):
        json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return 1

    # 4 + 5. 1 trang qua ocr_page
    font = a.font or "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
    img = make_page(font)
    notes = []
    ocr_vlm.begin_job(lambda k, kw: notes.append([k, kw]))
    std = ocr_engine.ocr_page(img, "en", dict(config.DEFAULT_SETTINGS, ocr_read_mode="standard"))
    info = {}
    import threading

    def _watch():
        while "done" not in info:
            for s in ocr_vlm.live_servers():
                if s.proc is not None and s.alive():
                    info["pid"] = s.proc.pid
                    if WIN and "prio" not in info:
                        info["prio"], info["injob"] = win_proc_info(s.proc.pid)
            time.sleep(1)

    th = threading.Thread(target=_watch, daemon=True)
    th.start()
    ocr_vlm.set_page("1")
    t1 = time.time()
    best = ocr_engine.ocr_page(img, "en", dict(config.DEFAULT_SETTINGS, ocr_read_mode="best"))
    dt = time.time() - t1
    info["done"] = True
    th.join(5)
    e_std, e_best = word_errors(std.get("text") or ""), word_errors(best.get("text") or "")
    check("4 ocr_page muc Ky nhat: co ket qua VLM, khong lui", bool(best.get("ocr_vlm")),
          ocr_vlm=best.get("ocr_vlm"), notes=notes, seconds=round(dt, 1))
    check("4 so tu giu nguyen sau khi gop", len((best.get("text") or "").split()) == len((std.get("text") or "").split()),
          std=len((std.get("text") or "").split()), best=len((best.get("text") or "").split()))
    check("4 Ky nhat KHONG sai hon Chuan (trang sach ve san)", e_best <= e_std, std_err=e_std, best_err=e_best)
    out["page_seconds"] = round(dt, 1)
    # 8. RAM truoc/sau nap (FIXA): so that tu Manager.ram_log
    rl = [[w, (None if fr is None else round(fr / ocr_vlm.GIB, 3))] for _t, w, fr in ocr_vlm.MANAGER.ram_log]
    out["ram_free_gib"] = rl
    print("RAM trong (GiB) truoc nap / sau nap / moi trang:", rl, flush=True)
    stops = [k for k, _kw in notes if k == "ocr_vlm_lowram_stop"]
    check("8 RAM truoc/sau nap da ghi + KHONG tu huy o trang dau",
          any(w == "before_load" for w, _ in rl) and any(w == "after_load" for w, _ in rl) and not stops,
          ram_free_gib=rl, total_phys=None)
    if WIN:
        check("5 llama-server uu tien BELOW_NORMAL (0x4000)", info.get("prio") == 0x4000, prio=info.get("prio"))
        check("5 llama-server nam trong Job Object", info.get("injob") is True, injob=info.get("injob"))
    ocr_vlm.end_job()
    time.sleep(2)
    check("7 end_job -> khong con llama-server", not ocr_vlm.live_servers()
          and not (info.get("pid") and pid_alive(info["pid"])), pid=info.get("pid"))

    # 9. Dung khi server dang xu ly anh (chua co token dau) - trang KHAC (khong cache)
    img2 = make_page(font).rotate(0.4, fillcolor="white")
    ocr_vlm.begin_job(lambda k, kw: notes.append([k, kw]))
    ocr_vlm.set_page("2")
    hold = {}
    th2 = threading.Thread(target=lambda: hold.update(r=ocr_engine.ocr_page(
        img2, "en", dict(config.DEFAULT_SETTINGS, ocr_read_mode="best"))), daemon=True)
    th2.start()
    t4 = time.time()
    srv = None
    while time.time() - t4 < 900 and th2.is_alive():
        srv = ocr_vlm.MANAGER.server
        if srv is not None and getattr(srv, "_inflight", False):
            break
        time.sleep(0.5)
    time.sleep(10)
    header = bool(srv is not None and srv._resp is not None)
    t5 = time.time()
    ocr_vlm.cancel()
    th2.join(60)
    dt5 = time.time() - t5
    r2 = hold.get("r") or {}
    check("9 Dung luc dang xu ly anh -> tra ve <= 15 s, trang chua xong, server tat",
          not th2.is_alive() and dt5 <= 15 and r2.get("ocr_vlm_incomplete") is True and not ocr_vlm.live_servers(),
          seconds=round(dt5, 1), header_before_first_token=header, inflight_seen=srv is not None)
    ocr_vlm.end_job()

    # 6. app chet dot ngot -> server chet theo
    p = subprocess.Popen([sys.executable, "-c", CHILD, ROOT], stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    spid = None
    t2 = time.time()
    while time.time() - t2 < 900:
        ln = p.stdout.readline()
        if not ln:
            break
        if ln.startswith("PID"):
            spid = int(ln.split()[1])
            break
    p.kill()  # Windows: TerminateProcess; Linux: SIGKILL
    p.wait(30)
    t3 = time.time()
    while spid and pid_alive(spid) and time.time() - t3 < 15:
        time.sleep(0.5)
    check("6 app bi giet dot ngot -> llama-server chet theo <= 15 s", spid is not None and not pid_alive(spid),
          server_pid=spid, seconds=round(time.time() - t3, 1))
    out["ok"] = ok
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
