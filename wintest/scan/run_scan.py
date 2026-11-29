"""wintest: trang SCAN tren Windows that - OCR + dich offline + bo cuc, ours vs hybrid.

python wintest/scan/run_scan.py [--cpus 2] [--arms ours,hybrid]

1. Tao trang thu bang FONT WINDOWS THAT (make_pages.py: 2 cot, bang, cong thuc,
   hinh+chu thich, CJK Microsoft YaHei; real_book scan 300 dpi), trang e2e
   (scripts/make_e2e_pages.py: bia + ruot 200/300 dpi) va bia TONG HOP cung bo
   cuc bia that (wintest/make_synthetic_cover.py -> 1.pdf). Bia that cua nguoi
   dung KHONG nam trong repo public; chi khi co file local
   wintest/inputs/user_cover_1.pdf moi them trang 1_user.
2. Mo hinh bo cuc ve vung len PNG (probe_regions.py).
3. Moi trang x arm (ours = SACHDICH_LAYOUT=0, hybrid = 1): run_arm.py trong
   tien trinh rieng, ghim K CPU (mo phong may 2 nhan cu), do giay + RAM dinh cay
   tien trinh, luu PDF + PNG 100 dpi tung trang.
4. metrics.py (dong da dich, dong rac tren anh, vung bao ve bi ghi de, thu tu
   doc) + rule_metric.py (duong ke bang bi mat).
Dich bang OFFLINE dong goi (en<->vi) -> ket qua lap lai duoc, khong phu thuoc
mang; dich mang that do o buoc e2e/providers rieng.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
W = os.path.abspath(os.environ.get("WT_SCAN", os.path.join(os.environ.get("WINTEST_OUT", "wintest_out"), "scan")))


def run(cmd, env, cpus=None, log=None, timeout=3600):
    t0 = time.time()
    peak = 0
    with open(log, "wb") if log else open(os.devnull, "wb") as lf:
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=lf)
        pp = psutil.Process(p.pid)
        out = []
        import threading

        th = threading.Thread(target=lambda: out.append(p.stdout.read()), daemon=True)
        th.start()
        while p.poll() is None:
            rss = 0
            for c in [pp] + (pp.children(recursive=True) if pp.is_running() else []):
                try:
                    if cpus and c.cpu_affinity() != cpus:
                        c.cpu_affinity(cpus)
                    rss += c.memory_info().rss
                except psutil.Error:
                    pass
            peak = max(peak, rss)
            if time.time() - t0 > timeout:
                p.kill()
                break
            time.sleep(0.5)
        th.join(30)
    return p.returncode, (out[0] if out else b"").decode("utf-8", "replace"), round(time.time() - t0, 1), round(peak / 2**20)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--arms", default="ours,hybrid")
    ap.add_argument("--only", default="", help="chi chay cac trang nay (phay) - de thu nhanh")
    a = ap.parse_args()
    cpus = list(range(min(a.cpus, psutil.cpu_count()))) if a.cpus else None
    pages = os.path.join(W, "pages")
    os.makedirs(pages, exist_ok=True)
    os.makedirs(os.path.join(W, "img"), exist_ok=True)
    os.makedirs(os.path.join(W, "raw"), exist_ok=True)
    env = dict(os.environ, WT_SCAN=W, PYTHONIOENCODING="utf-8")
    if cpus:
        env["OMP_THREAD_LIMIT"] = env["OMP_NUM_THREADS"] = str(len(cpus))
    py = sys.executable
    subprocess.run([py, os.path.join(HERE, "make_pages.py"), os.path.join(ROOT, "tests", "real", "real_book.pdf")],
                   env=env, check=True)
    e2e = os.path.join(W, "e2e_pages")
    subprocess.run([py, os.path.join(ROOT, "scripts", "make_e2e_pages.py"), e2e], env=env, check=True, cwd=ROOT)
    for n in ("cover_300", "interior_200", "interior_300"):
        shutil.copy(os.path.join(e2e, n + ".pdf"), os.path.join(pages, n + ".pdf"))
    subprocess.run([py, os.path.join(ROOT, "wintest", "make_synthetic_cover.py"), os.path.join(pages, "1.pdf")],
                   env=env, check=True)
    user_cover = os.path.join(ROOT, "wintest", "inputs", "user_cover_1.pdf")  # chi may local
    if os.path.isfile(user_cover):
        shutil.copy(user_cover, os.path.join(pages, "1_user.pdf"))
    shutil.copy(os.path.join(ROOT, "tests", "real", "real_book.pdf"), os.path.join(pages, "real_book.pdf"))
    names = ["1", "cover_300", "interior_200", "interior_300", "real_book", "real_book_scan300",
             "syn_twocol", "syn_table", "syn_formula", "syn_figure", "syn_cjk_zh"]
    if os.path.isfile(os.path.join(pages, "1_user.pdf")):
        names.insert(1, "1_user")
    extra = ["syn_cjk_zh_srczh"]
    if a.only:
        keep = set(a.only.split(","))
        names = [n for n in names if n in keep]
        extra = [n for n in extra if n in keep]
    rc, out, sec, peak = run([py, os.path.join(HERE, "probe_regions.py")] + [os.path.join(pages, n + ".pdf") for n in names],
                             env, cpus, os.path.join(W, "raw", "probe_regions.err"))
    open(os.path.join(W, "raw", "probe_regions.log"), "w", encoding="utf-8").write(out)
    timing = {"probe_regions": {"rc": rc, "sec": sec, "peak_mb": peak}}
    for arm in a.arms.split(","):
        d = os.path.join(W, "raw", arm)
        os.makedirs(d, exist_ok=True)
        for n in names + extra:
            src = os.path.join(pages, ("syn_cjk_zh" if n == "syn_cjk_zh_srczh" else n) + ".pdf")
            if n == "syn_cjk_zh_srczh":
                shutil.copy(os.path.join(pages, "syn_cjk_zh.gt.json"), os.path.join(pages, "syn_cjk_zh_srczh.gt.json"))
                shutil.copy(src, os.path.join(pages, "syn_cjk_zh_srczh.pdf"))
            e = dict(env, SACHDICH_LAYOUT="1" if arm == "hybrid" else "0",
                     ARM_SRC="zh" if n.endswith("_srczh") else "auto")
            rc, out, sec, peak = run([py, os.path.join(HERE, "run_arm.py"), ROOT, src, os.path.join(d, n + ".pdf")],
                                     e, cpus, os.path.join(d, n + ".err"))
            open(os.path.join(d, n + ".json"), "w", encoding="utf-8").write(out)
            npg = 1
            fail = None
            try:
                js = json.loads(out)
                npg = js.get("pages") or 1
                # trang thu nao cung co chu: 0 khoi dich hoac OCR loi = HONG that,
                # khong de "status ok" che di (vd. may thieu tesseract)
                fr = js.get("failure_reasons") or {}
                if not js.get("translated_blocks") or any("ocr" in k for k in fr):
                    fail = f"0 khoi dich / OCR loi: translated={js.get('translated_blocks')} failure_reasons={fr}"
            except ValueError:
                fail = "khong doc duoc JSON ket qua"
            if fail and rc == 0:
                rc = 2
                print(f"LOI {arm}/{n}: {fail}", flush=True)
            timing[f"{arm}/{n}"] = {"rc": rc, "sec": sec, "sec_per_page": round(sec / npg, 1), "peak_tree_mb": peak,
                                    "cpus": cpus}
            print(arm, n, timing[f"{arm}/{n}"], flush=True)
    json.dump(timing, open(os.path.join(W, "raw", "timing.json"), "w"), indent=1)
    r1 = subprocess.run([py, os.path.join(HERE, "metrics.py")] + a.arms.split(","), env=env,
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    r2 = subprocess.run([py, os.path.join(HERE, "rule_metric.py")], env=env,
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    open(os.path.join(W, "METRICS.txt"), "w", encoding="utf-8").write(r1.stdout + r1.stderr + "\n" + r2.stdout + r2.stderr)
    print(r1.stdout, r1.stderr, r2.stdout, r2.stderr)
    bad = [k for k, v in timing.items() if v["rc"] != 0]
    print("LOI:", bad)
    return 1 if (bad or r1.returncode or r2.returncode) else 0


if __name__ == "__main__":
    sys.exit(main())
