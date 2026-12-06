"""1.6.8 G-9: moi goi ghim trong requirements.txt phai co ten + dung phien ban trong THIRD_PARTY_NOTICES.md.
Ca that (NEXT-7c): 26/49 goi dong goi (python-docx, lxml, pywebview, PyYAML...) khong co trong thong bao ben thu ba.
Chay: python tests/test_third_party_pins.py ; SD_SRC=<cay cu> ... (phai FAIL)"""
import os, re, sys
SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
req = open(os.path.join(SRC, "requirements.txt"), encoding="utf-8").read().splitlines()
tp = open(os.path.join(SRC, "THIRD_PARTY_NOTICES.md"), encoding="utf-8").read()
F = []
n = 0
for l in req:
    l = l.split("#")[0].strip()
    if "==" not in l:
        continue
    name, ver = l.split("==")
    n += 1
    ok = re.search(r"^\| " + re.escape(name) + r" \| " + re.escape(ver) + r" \|", tp, re.M | re.I)
    if not ok:
        F.append(f"{name}=={ver}")
print(("PASS" if not F else "FAIL") + f" {n - len(F)}/{n} goi co trong THIRD_PARTY_NOTICES" + ("" if not F else f"  thieu: {F[:30]}"))
sys.exit(1 if F else 0)
