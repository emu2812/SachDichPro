"""N6 guard - dung luong KHONG BAO GIO duoc gioi han chat luong (user 2026-11-24 23:10).

Test FAIL neu:
  T  README.md / CHANGELOG*.md / release body trong .github/workflows/*.yml co
     cau noi doi chat luong lay dung luong (mau vi/en o app/size_policy.TRADEOFF_PATTERNS);
  O  mo hinh OCR vai tro CHINH (det/multi) la ban thu nho (SIZE_REDUCED), hoac
     ban thu nho o vai tro phu ma khong co ly do do that (MEASURED_KEEP);
  P  goi tai OCR (update.RAPIDOCR_PAYLOAD_MODELS, spec _RAPID_MODELS,
     scripts/fetch_rapidocr_models.py) thieu mo hinh chinh;
  M  cau hinh mac dinh / catalog dich offline tro toi ban thu nho (m2m100_418M...);
  C  kieu tinh CTranslate2: size_policy chon kieu KHAC int8 ma offline_mt van
     gan cung "int8" (tuc la ket qua do chua duoc ap dung);
  L  tran kich thuoc tai (MAX_*_BYTES) nho hon mo hinh tot nhat da biet;
  W  workflow build-windows.yml khong chay test nay;
  A  tests/ACCEPTANCE_CHECKLIST.md (neu co trong repo) khong co dong N6.
Kem tu kiem tra mau: bat duoc cau xau, khong bat nham cau dung.

Chay: python tests/test_no_size_tradeoff.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import glob
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from app import size_policy as SP  # noqa: E402

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))


def read(rel):
    p = os.path.join(ROOT, rel)
    return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


PATS = [re.compile(p, re.I) for p in SP.TRADEOFF_PATTERNS]


def tradeoff_hits(text):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for p in PATS:
            m = p.search(line)
            if m:
                out.append(f"L{ln}: …{line[max(0, m.start() - 30):m.end() + 30].strip()}…")
    return out


# ---------------------------------------------------------------- S self-test of patterns
BAD = [
    "Dùng mô hình nhẹ hơn để tải nhanh.",
    "Bản này giảm dung lượng bằng mô hình int8.",
    "Chọn bản nhỏ cho nhẹ.",
    "Đổi chất lượng lấy dung lượng.",
    "We ship a smaller model to save space.",
    "The base model was chosen for size reasons.",
    "Quality traded for size.",
    "uses a reduced-size model to reduce the installer size",
]
GOOD = [
    "| Dung lượng | ~336 MB | Nhẹ (chỉ cài thứ bạn cần) |",
    "hàng đợi hiện số trang + dung lượng từng file",
    "Tải mô hình chất lượng cao (1,25 GB, miễn phí, chỉ một lần)",
    "trọng lượng/kích thước (12.5 kg, 25 CBM)",
    "tự co cỡ chữ vừa khung (nhỏ tối đa 90%)",
    "Each part is under 2 GiB; large models are split into parts.",
    "file size and SHA-256 are pinned",
]
check("S1 mau bat du 8 cau xau", all(tradeoff_hits(b) for b in BAD), [b for b in BAD if not tradeoff_hits(b)])
check("S2 mau KHONG bat nham 7 cau dung", not any(tradeoff_hits(g) for g in GOOD),
      [g for g in GOOD if tradeoff_hits(g)])

# ---------------------------------------------------------------- T texts
texts = {"README.md": read("README.md")}
for p in glob.glob(os.path.join(ROOT, "CHANGELOG*.md")) + glob.glob(os.path.join(ROOT, "docs", "CHANGELOG*.md")):
    texts[os.path.relpath(p, ROOT)] = open(p, encoding="utf-8").read()
wf_texts = {}
for p in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
    src = open(p, encoding="utf-8").read()
    wf_texts[os.path.relpath(p, ROOT)] = src
    # release body blocks: "body: |" followed by more-indented lines
    lines = src.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)body:\s*\|", line)
        if not m:
            continue
        ind = len(m.group(1))
        blk = []
        for nxt in lines[i + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= ind:
                break
            blk.append(nxt)
        texts[f"{os.path.relpath(p, ROOT)}#body@L{i + 1}"] = "\n".join(blk)
check("T0 da doc README + release body", bool(texts["README.md"]) and any("#body" in k for k in texts),
      list(texts))
for name, t in texts.items():
    hits = tradeoff_hits(t)
    check(f"T {name}: khong noi doi chat luong lay dung luong", not hits, hits[:5])

# ---------------------------------------------------------------- O OCR models
from app import ocr_engine as OE  # noqa: E402

MAIN_ROLES = ("det", "multi")
for role, name in OE.RAPIDOCR_MODEL_FILES.items():
    if name not in SP.SIZE_REDUCED:
        check(f"O {role}={name}: khong phai ban thu nho", True)
        continue
    keep = SP.MEASURED_KEEP.get(name)
    ok = role not in MAIN_ROLES and keep is not None and keep[0] in ("*", role) and len(keep[1]) > 20
    if keep and keep[0] == "*":
        ok = keep is not None and len(keep[1]) > 20
    check(f"O {role}={name}: ban thu nho chi duoc phep khi co ly do do that", ok,
          f"thay bang {SP.SIZE_REDUCED[name]} hoac ghi MEASURED_KEEP kem log")
for role in MAIN_ROLES:
    n = OE.RAPIDOCR_MODEL_FILES.get(role, "")
    check(f"O vai tro chinh {role} dung ban lon nhat da do ({n})",
          n not in SP.SIZE_REDUCED or SP.MEASURED_KEEP.get(n, ("",))[0] == "*")

# ---------------------------------------------------------------- P payload lists
from app import update as UP  # noqa: E402

spec = read("SachDichPro.spec")
fetch = read("scripts/fetch_rapidocr_models.py")
for role in MAIN_ROLES + tuple(r for r in OE.RAPIDOCR_MODEL_FILES if r not in MAIN_ROLES):
    n = OE.RAPIDOCR_MODEL_FILES[role]
    check(f"P {n} co trong update.RAPIDOCR_PAYLOAD_MODELS + spec", n in UP.RAPIDOCR_PAYLOAD_MODELS and n in spec)
    in_wheel_or_fetch = n in fetch or "_mobile" in n or "_small" in n
    check(f"P {n} duoc tai luc build (fetch script) hoac co san trong wheel", in_wheel_or_fetch)

# ---------------------------------------------------------------- M MT defaults / catalogs
from app import config as CFG  # noqa: E402
from app import offline_mt as OM  # noqa: E402


def _strs(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strs(k)
            yield from _strs(v)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for v in obj:
            yield from _strs(v)


small_mt = [k for k in SP.SIZE_REDUCED if "m2m" in k.lower() or "418" in k]
bad = [s for s in _strs(CFG.DEFAULT_SETTINGS) for k in SP.SIZE_REDUCED if k.lower() in s.lower()]
check("M1 DEFAULT_SETTINGS khong tro toi ban thu nho", not bad, bad)
m2m_refs = " ".join([OM.M2M_DIRNAME, OM.M2M_BASE_URL, OM.M2M_NAME])
check("M2 M2M100 dung ban 1.2B (khong 418M)", "418" not in m2m_refs and "1.2" in m2m_refs, m2m_refs)
try:
    from app import model_store as MS

    cat = MS.catalog()
    s = " ".join(_strs(cat)) if not isinstance(cat, str) else cat
    hits = [k for k in small_mt if k.lower() in s.lower()]
    check("M3 catalog model_store khong co ban thu nho", not hits, hits)
except Exception as e:  # noqa: BLE001
    check("M3 catalog model_store khong co ban thu nho", False, repr(e))

opus_urls = {k: v.get("url", "") for k, v in getattr(OM, "OPUS_MT_FALLBACK", {}).items()}
opus_small = {k: u for k, u in opus_urls.items() for n in SP.SIZE_REDUCED if n in u}
check("M4 OPUS_MT_FALLBACK khong dung goi thu nho da do kem hon", not opus_small,
      {k: f"{u} -> thay bang {[SP.SIZE_REDUCED[n] for n in SP.SIZE_REDUCED if n in u]}" for k, u in opus_small.items()})

# ---------------------------------------------------------------- C compute type
om_src = read("app/offline_mt.py")
hard_int8 = bool(re.search(r'ct\s*=\s*"int8"\s+if\s+"int8"', om_src))
non_int8 = {e: c for e, c in SP.CT2_COMPUTE_TYPE.items() if c != "int8"}
check("C1 kieu tinh CT2 do that da duoc ap dung trong offline_mt", not (non_int8 and hard_int8),
      f"size_policy chon {non_int8} nhung offline_mt van gan cung int8 -> goi size_policy.ct2_compute_type()")
check("C2 ct2_compute_type lui ve float32 khi kieu uu tien khong co",
      SP.ct2_compute_type("vinai", {"float32"}) == "float32")
check("C3 kieu tinh hop le", all(c in ("int8", "int8_float32", "int8_float16", "int8_bfloat16", "float32",
                                       "float16", "bfloat16", "int16") for c in SP.CT2_COMPUTE_TYPE.values()))

# ---------------------------------------------------------------- L download caps
caps = {"MAX_OPUS_ZIP_BYTES": getattr(OM, "MAX_OPUS_ZIP_BYTES", None),
        "MAX_PACKAGE_BYTES": getattr(OM, "MAX_PACKAGE_BYTES", None)}
largest_opus = max([v["size"] for v in getattr(OM, "OPUS_MT_FALLBACK", {}).values()] or [0])
check("L1 tran tai OPUS >= goi OPUS lon nhat da ghim",
      caps["MAX_OPUS_ZIP_BYTES"] is None or caps["MAX_OPUS_ZIP_BYTES"] >= largest_opus, caps)

# ---------------------------------------------------------------- W workflow step
wf = read(".github/workflows/build-windows.yml")
check("W1 build-windows.yml chay tests/test_no_size_tradeoff.py", "tests/test_no_size_tradeoff.py" in wf)
check("W2 build-windows.yml chay tests/test_asset_parts.py", "tests/test_asset_parts.py" in wf)

# ---------------------------------------------------------------- A acceptance line
acc = read("tests/ACCEPTANCE_CHECKLIST.md") or read("ACCEPTANCE_CHECKLIST.md")
if acc:
    check("A1 ACCEPTANCE_CHECKLIST co dong N6", "N6" in acc and "test_no_size_tradeoff" in acc)
else:
    print("SKIP A1 (khong co ACCEPTANCE_CHECKLIST.md trong repo; dong N6 nam o fix45/ACCEPTANCE_CHECKLIST.md)")

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}" if not failed else f"\nFAILED {len(failed)}: {failed}")
sys.exit(1 if failed else 0)
