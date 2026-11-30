"""Test mo hinh offline chat luong cao M2M100 1.2B (app/offline_mt) - v1.6.6.

Phan gia lap (luon chay, khong goi mang): nguon tai ghim commit + SHA-256,
tai 1 lan / tai tiep / loi khong vo job + thong bao 3 ngon ngu, cai nguyen
tu, thu tu duong dich (M2M truoc / M2M la lan thu them), token ngon ngu
__xx__, M2M loi -> duong ke tiep, ban M2M sai KHONG BAO GIO duoc tra ve,
exe khong dong goi M2M, updater giu du lieu nguoi dung (goi da tai).
Phan mo hinh THAT (chi khi da cai M2M - SACHDICH_OFFLINE_MODELS): dich
vi->en / fr->vi qua cong kiem tra, giu so + ma ICD.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import json
import os
import shutil
import subprocess
import sys

# Console Windows (cp1252) khong in duoc tieng Viet -> UnicodeEncodeError
# lam sap test (CI run #41). Ep UTF-8, ky tu la thay bang '?' thay vi crash.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import tempfile
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import config, i18n  # noqa: E402
from app import offline_mt as om  # noqa: E402

# fix45/heavy: ban dong goi co VinAI Translate (en<->vi) - test nay kiem logic
# M2M / che-so / cong kiem tra KHI KHONG co VinAI (thu tu VinAI: test_heavy_defaults).
om.vinai_available = lambda *a, **k: False

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")


# ------------------------------------------------------------------ 1. nguon tai ghim
check("URL ghim commit, HTTPS", om.M2M_BASE_URL.startswith("https://huggingface.co/"))
check("URL co commit 40 hex", len(om.M2M_BASE_URL.rstrip("/").split("/")[-1]) == 40)
check(
    "du 5 file can (model.bin, config, vocab, spm, README)",
    set(om.M2M_FILES)
    == {
        "model.bin",
        "config.json",
        "shared_vocabulary.json",
        "sentencepiece.bpe.model",
        "README.md",
    },
)
check(
    "moi file co kich thuoc + SHA-256 64 hex",
    all(sz > 0 and len(sha) == 64 and int(sha, 16) >= 0 for sz, sha in om.M2M_FILES.values()),
)
check(
    "tong ~1,25 GB (dung con so hien trong GUI)",
    1_200_000_000 < om.M2M_TOTAL_BYTES < 1_300_000_000,
    str(om.M2M_TOTAL_BYTES),
)
check(
    "model.bin SHA khop do that (Hugging Face LFS oid)",
    om.M2M_FILES["model.bin"][1]
    == "c97df052a558895317312470e1ff7cb8eae5416f7ae16214a2983c6853dd3ce5",
)


# ------------------------------------------------------------------ 2. tai gia lap
def _sparse(path, size):
    with open(path, "wb") as f:
        f.truncate(size)


tmp = tempfile.mkdtemp(prefix="m2m_test_")
calls, notes = [], []


def fake_fetch(
    url, dest, pair, expect_size=None, expect_sha=None, timeout=None, max_bytes=None, notify=None
):
    calls.append((url, expect_size, expect_sha, max_bytes))
    if notify:
        notify(pair, expect_size // 2, expect_size)
    _sparse(dest, expect_size)
    return expect_size


with (
    mock.patch.object(config, "BASE_DIR", tmp),
    mock.patch.object(om, "_bundle_dirs", return_value=[]),
    mock.patch.object(om, "_fetch", side_effect=fake_fetch),
    mock.patch.object(om, "progress_hook", lambda p, g, t: notes.append((p, g, t))),
):
    check("chua cai -> find_m2m None", om.find_m2m() is None)
    path = om.download_m2m()
    check("tai xong -> thu muc m2m100_1.2b", path and path.endswith(om.M2M_DIRNAME), str(path))
    check("find_m2m thay mo hinh vua cai", om.find_m2m() == path)
    check("goi 5 file", len(calls) == 5, str(len(calls)))
    check(
        "moi lan tai: URL ghim + kich thuoc + SHA dung bang",
        all(
            u == om.M2M_BASE_URL + n and sz == om.M2M_FILES[n][0] and sha == om.M2M_FILES[n][1]
            for (u, sz, sha, _mb), n in zip(calls, [c[0].rsplit("/", 1)[-1] for c in calls])
        ),
    )
    check(
        "model.bin tai CUOI (file nho loi mang lo som)",
        calls[-1][0].endswith("model.bin"),
    )
    check(
        "han muc kich thuoc vuot >= file (khong chan nham 1,25 GB)",
        all(mb >= sz for _u, sz, _s, mb in calls),
    )
    check(
        "tien do cong don, khong vuot tong",
        notes
        and all(0 <= g <= t for _p, g, t in notes)
        and max(g for _p, g, _t in notes) > 600_000_000,
        str(notes[-3:]),
    )
    md = json.load(open(os.path.join(path, "metadata.json"), encoding="utf-8"))
    check("metadata ghi giay phep MIT", md.get("license") == "MIT")
    check(
        "khong con thu muc tam",
        not os.path.exists(os.path.join(tmp, "offline_models", ".m2m100_1.2b-download")),
    )
    calls.clear()
    check("da cai -> goi lai khong tai nua", om.download_m2m() == path and not calls)

# Loi giua chung (model.bin) -> loi ro, KHONG cai do dang, lan sau tai tiep.
tmp2 = tempfile.mkdtemp(prefix="m2m_test_fail_")
calls.clear()


def flaky_fetch(
    url, dest, pair, expect_size=None, expect_sha=None, timeout=None, max_bytes=None, notify=None
):
    calls.append(url)
    if url.endswith("model.bin"):
        raise om.DownloadSourceError("HTTP 503")
    _sparse(dest, expect_size)
    return expect_size


with (
    mock.patch.object(config, "BASE_DIR", tmp2),
    mock.patch.object(om, "_bundle_dirs", return_value=[]),
    mock.patch.object(om, "_fetch", side_effect=flaky_fetch),
):
    try:
        om.download_m2m()
        err = None
    except om.OfflineUnavailableError as e:
        err = e
    check("model.bin loi -> OfflineUnavailableError (khong vo)", err is not None)
    check("ma i18n offline_m2m_dl_failed", getattr(err, "i18n_key", "") == "offline_m2m_dl_failed")
    check("khong cai do dang", om.find_m2m() is None)
    staging = os.path.join(tmp2, "offline_models", ".m2m100_1.2b-download")
    check("giu file nho da tai de tai tiep", os.path.isfile(os.path.join(staging, "config.json")))
calls.clear()
with (
    mock.patch.object(config, "BASE_DIR", tmp2),
    mock.patch.object(om, "_bundle_dirs", return_value=[]),
    mock.patch.object(om, "_fetch", side_effect=fake_fetch),
    mock.patch.object(om, "_sha256", side_effect=lambda p: om.M2M_FILES[os.path.basename(p)][1]),
):
    om.download_m2m()
    check(
        "tai tiep: CHI tai lai model.bin",
        [c[0].rsplit("/", 1)[-1] for c in calls] == ["model.bin"],
        str(calls),
    )
    check("tai tiep xong -> da cai", om.find_m2m() is not None)

for lang in ("vi", "en", "fr"):
    msg = i18n.get(lang, "offline_m2m_dl_failed", err="HTTP 503")
    check(f"thong bao loi tai M2M co ban {lang}", "M2M100" in msg and "HTTP 503" in msg, msg[:60])
    lb = i18n.get(lang, "lbl_m2m", state="x")
    check(f"nhan Cai dat ghi dung dung luong ({lang})", "1,25" in lb or "1.25" in lb)
    check(
        f"About ghi cong M2M100 MIT ({lang})",
        "M2M100" in i18n.get(lang, "about_body", app="A", ver="1")
        and "MIT" in i18n.get(lang, "about_body", app="A", ver="1"),
    )

# ------------------------------------------------------------------ 3. thu tu duong dich
with mock.patch.object(om, "m2m_available", return_value=True):
    check("vi->en: M2M truoc", om._plans("vi", "en")[0] == "m2m", str(om._plans("vi", "en")))
    check("fr->vi: M2M truoc", om._plans("fr", "vi")[0] == "m2m")
    check("vi->fr: M2M truoc", om._plans("vi", "fr")[0] == "m2m")
    for p in sorted(om.M2M_LANGS):
        for q in sorted(om.M2M_LANGS):
            if p != q and f"{p}_{q}" not in om.M2M_FIRST:
                check(f"{p}->{q}: M2M chi la lan thu them (sau cung)", om._plans(p, q)[-1] == "m2m")
    check(
        "ngon ngu ngoai danh sach do that (de->vi): khong dung M2M",
        om._plans("de", "vi") == ["mixed"],
    )
    check("chang vi->en trong duong vong dung M2M", om._hop_engine("vi", "en") == "m2m")
    check("chang en->ja van dung goi OPUS", om._hop_engine("en", "ja") == "argos")
with mock.patch.object(om, "m2m_available", return_value=False):
    check("chua tai M2M -> chi duong cu", om._plans("vi", "en") == ["mixed"])
    check("chua tai M2M -> chang vi->en dung goi dong kem", om._hop_engine("vi", "en") == "argos")


# ------------------------------------------------------------------ 4. token ngon ngu
class _FakeRes:
    def __init__(self, toks):
        self.hypotheses = [toks]


class _FakeTr:
    def __init__(self):
        self.args = None

    def translate_batch(self, batch, **kw):
        self.args = (batch, kw)
        return [_FakeRes(["__en__", "\u2581Heart", "\u2581failure"]) for _ in batch]


class _FakeSP:
    def encode(self, s, out_type=str):
        return ["\u2581" + w for w in s.split()]


tr = _FakeTr()
out = om._translate_batch(tr, om._M2MSP(_FakeSP(), "vi", "en"), ["Suy tim"])
batch, kw = tr.args
check(
    "nguon: __vi__ + manh + </s>",
    batch[0] == ["__vi__", "\u2581Suy", "\u2581tim", "</s>"],
    str(batch),
)
check("dich: ep token __en__", kw.get("target_prefix") == [["__en__"]])
check("bo token ngon ngu khi ghep", out == ["Heart failure"], str(out))

# ------------------------------------------------------------------ 5. an toan: M2M sai/loi khong bao gio lot
GOOD = "Patients take 250 mg every 12 hours (ICD-10 I10)."
BAD = "Patients take 250 inches every 22 hours."
SRC = "Bệnh nhân dùng 250 mg mỗi 12 giờ (ICD-10 I10)."
seen_hops = []


def impl_m2m_bad(
    text, src, dst, terms=None, allow_download=True, strict=False, scaled=True, hops=None, raw=False
):
    seen_hops.append(hops)
    if hops and hops[0][2] == "m2m":
        return BAD
    return GOOD


with (
    mock.patch.object(om, "m2m_available", return_value=True),
    mock.patch.object(om, "_translate_impl", side_effect=impl_m2m_bad),
    mock.patch.object(om, "route", return_value=[("vi", "en")]),
):
    o = om.translate(SRC, "vi", "en")
    check("M2M sai -> tu sang goi cu, tra ban DAT", o == GOOD, o)
    check("M2M duoc thu truoc", seen_hops and seen_hops[0] and seen_hops[0][0][2] == "m2m")


def impl_all_bad(*a, **k):
    return BAD


with (
    mock.patch.object(om, "m2m_available", return_value=True),
    mock.patch.object(om, "_translate_impl", side_effect=impl_all_bad),
    mock.patch.object(om, "route", return_value=[("vi", "en")]),
):
    try:
        om.translate(SRC, "vi", "en")
        raised = None
    except om.OfflineQualityError as e:
        raised = e
    check(
        "moi duong deu sai -> OfflineQualityError (E-TR-04), khong tra ban sai", raised is not None
    )


def impl_m2m_crash(
    text, src, dst, terms=None, allow_download=True, strict=False, scaled=True, hops=None, raw=False
):
    if hops and hops[0][2] == "m2m":
        raise MemoryError("khong du RAM")
    return GOOD


with (
    mock.patch.object(om, "m2m_available", return_value=True),
    mock.patch.object(om, "_translate_impl", side_effect=impl_m2m_crash),
    mock.patch.object(om, "route", return_value=[("vi", "en")]),
):
    try:
        o = om.translate(SRC, "vi", "en")
    except Exception as e:  # noqa: BLE001
        o = f"VO: {e!r}"
    check("M2M thieu RAM -> duong ke tiep, job khong vo", o == GOOD, o)

modes = []


def impl_modes(
    text, src, dst, terms=None, allow_download=True, strict=False, scaled=True, hops=None, raw=False
):
    modes.append(raw)
    return BAD if raw else GOOD


with (
    mock.patch.object(om, "m2m_available", return_value=True),
    mock.patch.object(om, "_translate_impl", side_effect=impl_modes),
    # dich nguoc (kiem nghia) co test rieng trong test_offline_quality
    mock.patch.object(om, "back_translate", return_value=(None, None)),
):
    o = om._translate_checked(SRC, "vi", "en", None, False, plans=[(("vi", "en", "m2m"),)])
    check("M2M: lan 1 dich tho, lan 2 che ma", modes == [True, False] and o == GOOD, str(modes))

# Chinh ta ten chat (do that frozen selftest: M2M chep "creatinin" sang ban Anh)
check(
    "sua chinh ta da biet: creatinin -> creatinine (vi->en)",
    om._fix_term_spelling("độ thanh thải creatinin", "whose creatinin clearance", "vi", "en")
    == "whose creatinine clearance",
)
check(
    "sua chinh ta: en->vi creatinine -> creatinin",
    om._fix_term_spelling("creatinine", "độ thanh thải creatinine", "en", "vi")
    == "độ thanh thải creatinin",
)
check(
    "khong dung vao ban da dung",
    om._fix_term_spelling("creatinin", "creatinine level", "vi", "en") == "creatinine level",
)
check(
    "khong sua tu khong co trong ban goc",
    om._fix_term_spelling("suy tim", "creatinin", "vi", "en") == "creatinin",
)

# ------------------------------------------------------------------ 6. dong goi + cap nhat
spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
# N5: chi xet dong code (bo comment) - comment cua spec co nhac ten M2M100 de giai thich.
_spec_code = "\n".join(ln.split("#", 1)[0] for ln in spec.splitlines())
check("exe KHONG dong goi M2M (1,25 GB)", "m2m" not in _spec_code.lower())
from app import update  # noqa: E402

check(
    "updater chuyen du lieu nguoi dung (goi da tai) sang ban moi",
    "$carryFailed" in update.UPDATER_SCRIPT
    and "Move-WithRetry $item.FullName $dest" in update.UPDATER_SCRIPT,
)
check(
    "updater: chuyen loi -> GIU .old",
    "kept the old folder" in update.UPDATER_SCRIPT,
)
pwsh = shutil.which("pwsh") or (
    _isolate.real_path("~/workspace/.pwsh/pwsh")
    if os.path.isfile(_isolate.real_path("~/workspace/.pwsh/pwsh"))
    else None
)
if pwsh:
    d = tempfile.mkdtemp(prefix="upd_")
    app_dir, new_dir = os.path.join(d, "App"), os.path.join(d, "New")
    for base, tag in ((app_dir, b"old"), (new_dir, b"new")):
        os.makedirs(os.path.join(base, "_internal"))
        open(os.path.join(base, "SachDichPro.exe"), "wb").write(b"MZ" + tag)
        with zipfile.ZipFile(os.path.join(base, "_internal", "base_library.zip"), "w") as z:
            z.writestr("a.txt", tag.decode())
    os.makedirs(os.path.join(app_dir, "offline_models", "m2m100_1.2b"))
    open(os.path.join(app_dir, "offline_models", "m2m100_1.2b", "model.bin"), "w").write("x")
    open(os.path.join(app_dir, "settings.json"), "w").write("{}")
    script = os.path.join(d, "u.ps1")
    open(script, "w", encoding="utf-8-sig").write(update.UPDATER_SCRIPT)
    r = subprocess.run(
        [
            pwsh,
            "-NoProfile",
            "-File",
            script,
            "-ProcessId",
            "999999",
            "-Install",
            app_dir,
            "-Staged",
            new_dir,
            "-LogPath",
            os.path.join(d, "log.txt"),
            "-NoRelaunch",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    check("updater that (pwsh): exit 0", r.returncode == 0, r.stderr[-300:])
    check(
        "updater that: exe moi",
        open(os.path.join(app_dir, "SachDichPro.exe"), "rb").read() == b"MZnew",
    )
    check(
        "updater that: goi M2M da tai con nguyen",
        os.path.isfile(os.path.join(app_dir, "offline_models", "m2m100_1.2b", "model.bin")),
    )
    check(
        "updater that: settings.json con nguyen",
        os.path.isfile(os.path.join(app_dir, "settings.json")),
    )
    check("updater that: da xoa .old", not os.path.exists(app_dir + ".old"))
else:
    print("[SKIP] khong co pwsh - bo qua chay that updater")

# ------------------------------------------------------------------ 7. mo hinh THAT (neu da cai)
if om.find_m2m() and om.libraries_available():
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    plan = [(("vi", "en", "m2m"),)]
    o = om._translate_checked(
        "Bệnh nhân suy tim có độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi 12 giờ (ICD-10 I50.9).",
        "vi",
        "en",
        None,
        False,
        plans=plan,
    )
    check(
        "that vi->en: qua cong, giu so + ICD",
        all(w in o for w in ("30 mL", "250 mg", "12", "I50.9")),
        o,
    )
    check("that vi->en: thuat ngu", "heart failure" in o.lower() and "creatinine" in o.lower(), o)
    o = om._translate_checked(
        "La dose habituelle est de 500 mg trois fois par jour pendant 7 jours.",
        "fr",
        "vi",
        None,
        False,
        plans=[(("fr", "vi", "m2m"),)],
    )
    check("that fr->vi truc tiep: giu 500 mg + 7", "500 mg" in o and "7" in o, o)
    from app import offline_quality

    check(
        "that fr->vi: cong kiem tra khong bao loi",
        not offline_quality.validate(
            "La dose habituelle est de 500 mg trois fois par jour pendant 7 jours.", o, "fr", "vi"
        ),
        o,
    )
else:
    print("[SKIP] chua cai M2M100 - bo qua phan mo hinh that")

print(f"\nPASSED {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
