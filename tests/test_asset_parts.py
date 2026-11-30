"""N6 - chia/ghep asset > 2 GB (app/asset_parts.py).

Dung part_size NHO (vai KB) de mo phong file nhieu phan ma khong can file 5 GB.
Kiem: chia dung byte, manifest ghim tung phan + ca file, ghep tron byte,
moi kieu hong (phan sai SHA, thieu phan, sai kich thuoc, sha ca file sai,
manifest doc hai: ten '../', tong lech, phan > 2e9, sha chua ghim) deu bi chan
TRUOC khi file that xuat hien; ghep that bai khong de lai file do dang;
thieu dia -> bao truoc khi ghi; huy giua chung -> xoa file tam; check_parts
chi dung phan hong de tai lai; CLI split/check/join; tuong thich khoa "parts"
cua app/model_pins.PINS.

Chay: python tests/test_asset_parts.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from app import asset_parts as AP  # noqa: E402

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def raises(fn, part_index="any"):
    try:
        fn()
    except AP.AssetPartsError as e:
        return part_index == "any" or e.part_index == part_index
    return False


tmp = tempfile.mkdtemp(prefix="sdp_parts_")
data = os.urandom(10_000) + b"\x00" * 5_000 + os.urandom(2_345)  # 17,345 B
src = os.path.join(tmp, "model-big.zip")
with open(src, "wb") as f:
    f.write(data)

# ---------------------------------------------------------------- S split
out = os.path.join(tmp, "out")
man = AP.split_file(src, out, part_size=4096)
check("S1 so phan = ceil(17345/4096) = 5", len(man["parts"]) == 5, len(man["parts"]))
check("S2 ten phan <asset>.part01..05", [p["name"] for p in man["parts"]] == AP.part_names("model-big.zip", 5))
check("S3 moi phan <= part_size, tong = size",
      all(p["size"] <= 4096 for p in man["parts"]) and sum(p["size"] for p in man["parts"]) == len(data))
check("S4 sha ca file dung", man["sha256"] == sha(data))
ok = True
off = 0
for p in man["parts"]:
    b = open(os.path.join(out, p["name"]), "rb").read()
    ok &= b == data[off:off + p["size"]] and sha(b) == p["sha256"]
    off += p["size"]
check("S5 noi dung + sha tung phan dung tung byte", ok)
check("S6 manifest .parts.json ghi ra + doc lai hop le",
      AP.load_manifest(os.path.join(out, "model-big.zip.parts.json")) == man)
check("S7 khong con file .tmp", not [n for n in os.listdir(out) if n.endswith(".tmp")])
check("S8 part_size > 2e9-1 bi tu choi", raises(lambda: AP.split_file(src, out, part_size=2_000_000_000)))
check("S9 part_size mac dinh < 2e9 va = PART_LIMIT model_store",
      AP.DEFAULT_PART_SIZE < 2_000_000_000 and AP.MAX_PART_BYTES < 2_000_000_000)
try:
    from app import model_store as MS

    check("S10 PART_LIMIT cua model_store <= MAX_PART_BYTES", MS.PART_LIMIT <= AP.MAX_PART_BYTES, MS.PART_LIMIT)
except Exception as e:  # noqa: BLE001
    check("S10 PART_LIMIT cua model_store <= MAX_PART_BYTES", False, repr(e))
small = AP.split_file(src, os.path.join(tmp, "out_small"), part_size=100_000)
check("S11 file nho hon part_size -> 0 phan (asset nguyen)", small["parts"] == [] and small["sha256"] == sha(data))
forced = AP.split_file(src, os.path.join(tmp, "out_forced"), part_size=100_000, force_parts=True)
check("S12 force_parts -> 1 phan", len(forced["parts"]) == 1 and forced["parts"][0]["size"] == len(data))
exact = os.path.join(tmp, "exact.bin")
open(exact, "wb").write(b"a" * 8192)
m_ex = AP.split_file(exact, os.path.join(tmp, "out_exact"), part_size=4096)
check("S13 file dung boi so part_size -> 2 phan, khong co phan rong",
      [p["size"] for p in m_ex["parts"]] == [4096, 4096])
check("S14 ten asset doc hai bi tu choi", raises(lambda: AP.split_file(src, out, 4096, asset_name="../x.zip")))

# ---------------------------------------------------------------- J join
dest = os.path.join(tmp, "dl", "model-big.zip")
seen = []
AP.assemble_manifest(man, out, dest, progress=lambda d, t: seen.append((d, t)))
check("J1 ghep tron byte", open(dest, "rb").read() == data)
check("J2 progress tang dan toi tong", seen and seen[-1] == (len(data), len(data))
      and all(a[0] <= b[0] for a, b in zip(seen, seen[1:])))
check("J3 khong con .assembling", not os.path.exists(dest + ".assembling"))
check("J4 phan van con (remove_parts=False)", all(os.path.exists(os.path.join(out, p["name"])) for p in man["parts"]))
d2 = os.path.join(tmp, "dl", "nopart.zip")
AP.assemble_manifest(small, tmp, d2)  # asset nguyen nam o tmp
check("J5 manifest 0 phan: kiem + chep asset nguyen", open(d2, "rb").read() == data)
# model_pins dang {"name","size","sha256"} goi truc tiep
paths = [os.path.join(out, p["name"]) for p in man["parts"]]
d3 = os.path.join(tmp, "dl", "pins.zip")
AP.assemble(paths, d3, size=len(data), sha256=sha(data), parts=[dict(p) for p in man["parts"]])
check("J6 assemble() voi meta kieu model_pins PINS['parts']", open(d3, "rb").read() == data)

# ---------------------------------------------------------------- F failures: dest never half-written
def fresh_copy(tag):
    d = os.path.join(tmp, "bad_" + tag)
    os.makedirs(d)
    for p in man["parts"]:
        open(os.path.join(d, p["name"]), "wb").write(open(os.path.join(out, p["name"]), "rb").read())
    return d


bd = fresh_copy("sha")
fp = os.path.join(bd, man["parts"][2]["name"])
b = bytearray(open(fp, "rb").read())
b[10] ^= 0xFF
open(fp, "wb").write(bytes(b))
dbad = os.path.join(tmp, "dl", "bad1.zip")
check("F1 phan 3 sai 1 byte -> loi chi dung part_index=2",
      raises(lambda: AP.assemble_manifest(man, bd, dbad), part_index=2))
check("F2 ... va khong co file dich, khong .assembling", not os.path.exists(dbad) and not os.path.exists(dbad + ".assembling"))
check("F3 check_parts tra dung [2]", AP.check_parts(man, bd) == [2])
os.remove(os.path.join(bd, man["parts"][4]["name"]))
check("F4 check_parts: phan hong + phan thieu = [2, 4]", AP.check_parts(man, bd) == [2, 4])
check("F5 phan 3 hong + phan 5 thieu -> chan TRUOC khi ghi (phan 5 thieu, part_index=4)",
      raises(lambda: AP.assemble_manifest(man, bd, dbad), part_index=4) and not os.path.exists(dbad + ".assembling"))
bd2 = fresh_copy("missing")
os.remove(os.path.join(bd2, man["parts"][1]["name"]))
check("F6 thieu phan 2 -> part_index=1", raises(lambda: AP.assemble_manifest(man, bd2, dbad), part_index=1))
bd3 = fresh_copy("trunc")
fp = os.path.join(bd3, man["parts"][0]["name"])
open(fp, "wb").write(open(fp, "rb").read()[:-1])
check("F7 phan 1 thieu 1 byte -> part_index=0", raises(lambda: AP.assemble_manifest(man, bd3, dbad), part_index=0))
wrong = dict(man, sha256="0" * 64)
check("F8 sha ca file sai -> tu choi, khong de lai dich",
      raises(lambda: AP.assemble_manifest(wrong, out, dbad)) and not os.path.exists(dbad))
check("F9 sha chua ghim (None) -> tu choi",
      raises(lambda: AP.assemble(paths, dbad, len(data), None)))
# existing good dest must survive a failed re-assemble
keep = os.path.join(tmp, "dl", "keep.zip")
open(keep, "wb").write(b"OLD-GOOD")
check("F10 ghep hong khong ghi de file dich cu",
      raises(lambda: AP.assemble_manifest(man, bd3, keep)) and open(keep, "rb").read() == b"OLD-GOOD")
calls = {"n": 0}


def cancel():
    calls["n"] += 1
    return calls["n"] > 1


check("F11 huy giua chung -> loi, xoa file tam",
      raises(lambda: AP.assemble_manifest(man, out, dbad, cancel=cancel))
      and not os.path.exists(dbad) and not os.path.exists(dbad + ".assembling"))
orig = AP._free_bytes
AP._free_bytes = lambda p: 100
try:
    check("F12 thieu dia -> bao TRUOC khi ghi", raises(lambda: AP.assemble_manifest(man, out, dbad))
          and not os.path.exists(dbad + ".assembling"))
finally:
    AP._free_bytes = orig

# ---------------------------------------------------------------- M manifest validation
def bad_man(**kw):
    m = json.loads(json.dumps(man))
    m.update(kw)
    return m


check("M1 ten phan '../x' bi chan", raises(lambda: AP.validate_manifest(bad_man(
    parts=[dict(man["parts"][0], name="../x")] + man["parts"][1:]))))
check("M2 tong lech size bi chan", raises(lambda: AP.validate_manifest(bad_man(size=len(data) + 1))))
check("M3 phan > 2e9 bi chan", raises(lambda: AP.validate_manifest(bad_man(
    size=2_000_000_000 + sum(p["size"] for p in man["parts"][1:]),
    parts=[dict(man["parts"][0], size=2_000_000_000)] + man["parts"][1:]))))
check("M4 sha khong hex64 bi chan", raises(lambda: AP.validate_manifest(bad_man(sha256="abc"))))
check("M5 ten phan trung bi chan", raises(lambda: AP.validate_manifest(bad_man(
    parts=[man["parts"][0], man["parts"][0]] + man["parts"][2:]))))
check("M6 format la bi chan", raises(lambda: AP.validate_manifest(bad_man(format="x/9"))))
check("M7 manifest hop le qua", AP.validate_manifest(man) is True)

# ---------------------------------------------------------------- C CLI (workflow uses this)
cli_out = os.path.join(tmp, "cli")
env = dict(os.environ, PYTHONPATH=ROOT)
r = subprocess.run([sys.executable, "-m", "app.asset_parts", "split", src, cli_out, "--part-size", "5000"],
                   capture_output=True, text=True, cwd=ROOT, env=env)
info = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
check("C1 CLI split -> 4 phan", r.returncode == 0 and info.get("parts") == 4, r.stderr[-300:])
mp = os.path.join(cli_out, "model-big.zip.parts.json")
r = subprocess.run([sys.executable, "-m", "app.asset_parts", "check", mp], capture_output=True, text=True, cwd=ROOT, env=env)
check("C2 CLI check -> 0 phan hong, rc 0", r.returncode == 0 and json.loads(r.stdout)["bad_parts"] == [], r.stdout)
jd = os.path.join(tmp, "cli_join.zip")
r = subprocess.run([sys.executable, "-m", "app.asset_parts", "join", mp, jd], capture_output=True, text=True, cwd=ROOT, env=env)
check("C3 CLI join tron byte", r.returncode == 0 and open(jd, "rb").read() == data, r.stderr[-300:])
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "split_asset.py"), src, os.path.join(tmp, "cli2"),
                    "--part-size", "6000"], capture_output=True, text=True, cwd=ROOT)
check("C4 scripts/split_asset.py (workflow) -> 3 phan + manifest",
      r.returncode == 0 and os.path.isfile(os.path.join(tmp, "cli2", "model-big.zip.parts.json"))
      and len(json.load(open(os.path.join(tmp, "cli2", "model-big.zip.parts.json")))["parts"]) == 3, r.stderr[-300:])

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}" if not failed else f"\nFAILED {len(failed)}: {failed}")
sys.exit(1 if failed else 0)
