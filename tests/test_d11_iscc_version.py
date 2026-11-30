"""D11 (realfix A, loi THAT tren may user 2026-11-25): scripts/ci_build_installer.ps1
doc (Get-Item ISCC.exe).VersionInfo.ProductVersion -> ISCC 6.7.3 THAT (ky so
Pyrsys B.V., goi NuGet Tools.InnoSetup) tra 0.0.0.0 -> script throw "Can Inno
Setup 6.3+" du dung ban. Sua: hoi chinh trinh bien dich (ISPP DecodeVer(Ver)
qua script stdin + dong "Compiler engine version"), VersionInfo chi la du
phong va bo qua 0.0.0.0.

Test nay (khong can PowerShell): doc dung cac regex $IsVerPatterns trong
script va ap len DAU RA THAT cua ISCC 6.7.3 tren may user (realfix/A/
d11_iscc_probe.log, chep nguyen van duoi day) + cac ca ban cu/ban 7.

Chay: python tests/test_d11_iscc_version.py
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401  final S3: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.join(os.path.dirname(__file__), "..")
PS1 = os.path.join(ROOT, "scripts", "ci_build_installer.ps1")
passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(("[OK] " if ok else "[FAIL] ") + name + (f"  {detail}" if detail and not ok else ""))


src = open(PS1, encoding="utf-8").read()
check("ps1 ASCII (Windows PowerShell 5.1 doc file khong BOM theo ANSI)", src.isascii())
m = re.search(r"\$IsVerPatterns\s*=\s*@\((.*?)\)\s*\n", src, re.S)
pats = re.findall(r"'([^']+)'", m.group(1)) if m else []
check("ps1 co $IsVerPatterns (>= 2 regex)", len(pats) >= 2, str(pats))
check("ps1 KHONG con doc ProductVersion lam nguon chinh",
      "$ver = (Get-Item $iscc).VersionInfo.ProductVersion" not in src)
check("ps1 bo qua VersionInfo 0.0.0.0", '-eq "0" -and' in src)
check("ps1 probe dung /O- va OutputDir trong thu muc tam (khong tao Output o thu muc user)",
      "/O- -" in src and "OutputDir=$probeDir" in src and "Push-Location $probeDir" in src)
check("ps1 van chan Inno < 6.3 / khac 6", "$iv.Major -ne 6 -or $iv.Minor -lt 3" in src)


def parse(text):
    for p in pats:
        # .NET regex -> Python: cac regex nay chi dung cu phap chung
        mm = re.search(p, text)
        if mm:
            b = int(mm.group(3)) if mm.lastindex and mm.lastindex >= 3 and mm.group(3) else 0
            return int(mm.group(1)), int(mm.group(2)), b
    return None


def gate(v):
    return v is not None and v[0] == 6 and v[1] >= 3


# Dau ra THAT cua ISCC.exe 6.7.3 tren may Windows that (2026-11-25); duong dan da trung tinh hoa
REAL = """Inno Setup 6 Command-Line Compiler
Copyright (C) 1997-2026 Jordan Russell. All rights reserved.
Portions Copyright (C) 2000-2026 Martijn Laan. All rights reserved.
Portions Copyright (C) 2001-2004 Alex Yackimoff. All rights reserved.
https://www.innosetup.com

Compiler engine version: Inno Setup 6.7.3
Non-commercial use only

Preprocessing
   Reading file: C:\\build\\innopkg\\tools\\ISPPBuiltins.iss
   Line 1: SACHDICH_ISVER=6.7.3
   Line 2: SACHDICH_ISVERHEX=101122816
Parsing [Setup] section, line 4
Successful compile (0.031 sec). Output was disabled.
"""
check("dau ra that ISCC 6.7.3 -> (6,7,3)", parse(REAL) == (6, 7, 3), str(parse(REAL)))
check("dau ra that -> qua cong 6.3+", gate(parse(REAL)))
no_ispp = REAL.replace("SACHDICH_ISVER=6.7.3", "")
check("khong co ISPP -> doc dong Compiler engine version", parse(no_ispp) == (6, 7, 3), str(parse(no_ispp)))
old = "Inno Setup 6 Command-Line Compiler\nCompiler engine version: Inno Setup 6.2.2\n"
check("Inno 6.2.2 -> bi chan (bao loi ro)", parse(old) == (6, 2, 2) and not gate(parse(old)))
v5 = "Inno Setup 5 Command-Line Compiler\n   Line 1: SACHDICH_ISVER=5.6.1\n"
check("Inno 5.6.1 -> bi chan", not gate(parse(v5)))
v7 = "Compiler engine version: Inno Setup 7.0.0\n"
check("Inno 7 -> bi chan (chua kiem)", not gate(parse(v7)))
two = "Compiler engine version: Inno Setup 6.3\n"
check("phien ban 2 so (6.3) -> (6,3,0) qua cong", parse(two) == (6, 3, 0) and gate(parse(two)))
banner_only = "Inno Setup 6 Command-Line Compiler\nUsage:  iscc [options] scriptfile.iss\n"
check("chi co banner (khong co so phien ban) -> None (roi VersionInfo / bao loi ro)", parse(banner_only) is None)
check("ps1 bao loi ro khi khong xac dinh duoc phien ban",
      "Khong xac dinh duoc phien ban Inno Setup" in src)

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
sys.exit(1 if failed else 0)
