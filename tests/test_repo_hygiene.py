"""Ve sinh cay ma nguon (chay nhanh, khong can GUI/mang).

H1: khong file .py nao trong app/ tests/ scripts/ run.py gan cung duong dan may dev
    (VM build, may nguoi dung): sai tren Windows va lo duong dan may build.
H2: khong con thu muc rac tests/sachdich_memtest_*/ (test_mem_leak_short tu don bang atexit).
H3: test_mem_leak_short co dang ky don thu muc tam (atexit) khi khong dat MEM_TEST_WORK.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok_n = fail_n = 0


def check(cond, name, detail=""):
    global ok_n, fail_n
    if cond:
        ok_n += 1
        print(f"[OK]   {name}")
    else:
        fail_n += 1
        print(f"[FAIL] {name} {detail}")


# Ghep chuoi de chinh file nay khong tu khop mau.
# Chi bat duong dan MAY THAT (VM build + may nguoi dung); "/home/user", "/home/debian" trong
# chu thich/du lieu mau la hop le.
_pat = re.compile("/" + "home/" + "hatch" + r"\b|" + "Users" + r"[\\/]+" + "Administrator", re.I)
files = [os.path.join(ROOT, "run.py")]
for sub in ("app", "tests", "scripts"):
    for dp, dns, fns in os.walk(os.path.join(ROOT, sub)):
        dns[:] = [d for d in dns if d != "__pycache__" and not d.startswith("sachdich_")]
        files += [os.path.join(dp, f) for f in fns if f.endswith(".py")]
hits = []
for f in files:
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for ln, line in enumerate(fh, 1):
                if _pat.search(line):
                    hits.append(f"{os.path.relpath(f, ROOT)}:{ln}")
    except OSError:
        pass
check(not hits, f"H1 khong gan cung duong dan may dev ({len(files)} file .py)", str(hits[:10]))

junk = [d for d in os.listdir(os.path.join(ROOT, "tests")) if d.startswith("sachdich_memtest_")]
check(not junk, "H2 khong con thu muc rac tests/sachdich_memtest_*", str(junk))

with open(os.path.join(ROOT, "tests", "test_mem_leak_short.py"), encoding="utf-8") as fh:
    src = fh.read()
check(
    "atexit.register(shutil.rmtree, work" in src,
    "H3 test_mem_leak_short tu don thu muc tam (atexit)",
)

print(f"\nTONG: {ok_n}/{ok_n + fail_n}")
sys.exit(1 if fail_n else 0)
