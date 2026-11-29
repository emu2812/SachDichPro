"""Test dich OFFLINE (app/offline_mt.py) - v1.6.6.

Phan 1 (luon chay, khong can mo hinh): giai nen goi an toan, dinh tuyen /
pivot qua tieng Anh, che-tra gia tri bao ve, kiem tra so + thuat ngu, tai
goi (gia lap mang) co kiem SHA-256, khop checklist dong goi.
Phan 2 (can ctranslate2 + sentencepiece + goi en<->vi): dich THAT cau y
khoa - thuat ngu tu dien dung 100%, so lieu/ma ICD giu nguyen, giu xuong
dong/doan, pivot vi->en->vi... Thieu mo hinh -> [SKIP] ro rang (CI phai
chay scripts/fetch_offline_models.py truoc nen khong bao gio skip o CI:
dat SACHDICH_REQUIRE_OFFLINE=1 de bien SKIP thanh FAIL).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import io
import json
import os
import re
import sys

# Console Windows (cp1252) khong in duoc tieng Viet -> UnicodeEncodeError
# lam sap test (CI run #41). Ep UTF-8, ky tu la thay bang '?' thay vi crash.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import offline_mt as om  # noqa: E402
from app import update as upd  # noqa: E402
from app.medical import MEDICAL_GLOSSARY  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")


def _mk_pkg(
    path, from_code="en", to_code="vi", root="translate-en_vi-1_9", extra=None, bin_size=6_000_000
):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            f"{root}/metadata.json", json.dumps({"from_code": from_code, "to_code": to_code})
        )
        z.writestr(f"{root}/README.md", "OPUS-MT CC-BY 4.0")
        z.writestr(f"{root}/sentencepiece.model", b"s" * 1000)
        z.writestr(f"{root}/model/model.bin", b"\0" * bin_size)
        z.writestr(f"{root}/model/config.json", "{}")
        z.writestr(f"{root}/model/shared_vocabulary.json", "[]")
        z.writestr(f"{root}/stanza/en/tokenize/x.pt", b"PICKLE-NEVER-EXTRACT")
        for name, data in (extra or {}).items():
            z.writestr(name, data)


# ================================================================== Phan 1
with _isolate.tempdir() as d:
    pkg = os.path.join(d, "p.argosmodel")
    _mk_pkg(pkg, extra={"translate-en_vi-1_9/../../evil.txt": "x", "/abs/evil2.txt": "x"})
    dest = os.path.join(d, "models")
    path = om.extract_package(pkg, dest, "en", "vi")
    files = sorted(
        os.path.relpath(os.path.join(dp, f), path).replace(os.sep, "/")
        for dp, _, fs in os.walk(path)
        for f in fs
    )
    check(
        "giai nen: chi file whitelist (khong stanza/*.pt)",
        files
        == [
            "README.md",
            "metadata.json",
            "model/config.json",
            "model/model.bin",
            "model/shared_vocabulary.json",
            "sentencepiece.model",
        ],
        str(files),
    )
    escaped = [p for p in ("evil.txt", "evil2.txt") if os.path.exists(os.path.join(d, p))] + [
        p for p in ("evil.txt",) if os.path.exists(os.path.join(dest, p))
    ]
    check(
        "giai nen: chan duong dan '..'/tuyet doi",
        not escaped and not os.path.exists("/abs/evil2.txt"),
    )
    check("giai nen: thu muc dung ten cap", os.path.basename(path) == "en_vi")
    # sai cap
    pkg2 = os.path.join(d, "p2.argosmodel")
    _mk_pkg(pkg2, "fr", "en", "translate-fr_en-1_9")
    try:
        om.extract_package(pkg2, dest, "en", "vi")
        check("giai nen: sai cap -> tu choi", False)
    except om.OfflineUnavailableError as e:
        check("giai nen: sai cap -> tu choi", "sai cặp" in str(e), str(e))
    # thieu model.bin that (qua nho)
    pkg3 = os.path.join(d, "p3.argosmodel")
    _mk_pkg(pkg3, bin_size=100)
    try:
        om.extract_package(pkg3, os.path.join(d, "m3"), "en", "vi")
        check("giai nen: model.bin gia -> tu choi, khong de lai rac", False)
    except om.OfflineUnavailableError:
        left = os.listdir(os.path.join(d, "m3")) if os.path.isdir(os.path.join(d, "m3")) else []
        check("giai nen: model.bin gia -> tu choi, khong de lai rac", left == [], str(left))
    # khong phai zip
    bad = os.path.join(d, "bad.argosmodel")
    open(bad, "wb").write(b"<html>error code: 1010</html>")
    try:
        om.extract_package(bad, dest, "en", "vi")
        check("giai nen: file HTML -> tu choi", False)
    except om.OfflineUnavailableError:
        check("giai nen: file HTML -> tu choi", True)

    # ---- dinh tuyen / pivot (thu muc gia)
    for pair in ("en_vi", "fr_en"):
        _mk_pkg(os.path.join(d, f"{pair}.zip"), *pair.split("_"), root=f"translate-{pair}-1_9")
        om.extract_package(os.path.join(d, f"{pair}.zip"), os.path.join(d, "r"), *pair.split("_"))
    with mock.patch.object(om, "_search_dirs", return_value=[os.path.join(d, "r")]):
        check("route: truc tiep en->vi", om.route("en", "vi") == [("en", "vi")])
        check("route: pivot fr->en->vi", om.route("fr", "vi") == [("fr", "en"), ("en", "vi")])
        check("route: thieu cap -> []", om.route("vi", "fr") == [])
        idx = [{"from_code": "vi", "to_code": "en"}, {"from_code": "en", "to_code": "fr"}]
        check(
            "route: tai duoc tu chi muc -> pivot vi->en->fr",
            om.route("vi", "fr", allow_download=True, index=idx) == [("vi", "en"), ("en", "fr")],
        )
        check(
            "ma Google -> Argos: zh-CN/zh-TW/iw",
            [om.argos_code(c) for c in ("zh-CN", "zh-TW", "iw")] == ["zh", "zt", "he"],
        )
        try:
            om.ensure_route("vi", "fr", allow_download=False)
            check("ensure_route khong tai -> loi ro", False)
        except om.OfflineUnavailableError as e:
            check("ensure_route khong tai -> loi ro", "vi->fr" in str(e), str(e))

    # ---- tai goi (gia lap mang): SHA sai -> tu choi; link http -> bo
    good = os.path.join(d, "good.argosmodel")
    _mk_pkg(good, "en", "fr", "translate-en_fr-1_9")
    data = open(good, "rb").read()

    class _Resp:
        def __init__(self, body):
            self.body, self.headers = body, {"Content-Length": str(len(body))}

        def raise_for_status(self):
            pass

        def iter_content(self, n):
            bio = io.BytesIO(self.body)
            while True:
                b = bio.read(n)
                if not b:
                    return
                yield b

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    events = []
    ud = os.path.join(d, "user")
    idx = [
        {
            "from_code": "en",
            "to_code": "fr",
            "links": ["https://argos-net.com/v1/translate-en_fr-1_9.argosmodel"],
        }
    ]
    with (
        mock.patch.object(om, "user_models_dir", return_value=ud),
        mock.patch("requests.get", return_value=_Resp(data)),
        mock.patch.object(om, "progress_hook", lambda p, g, t: events.append((p, g, t))),
    ):
        p = om.download_pair("en", "fr", index=idx)
        check("tai goi: giai nen vao thu muc nguoi dung", os.path.isdir(p) and p.startswith(ud), p)
        check(
            "tai goi: bao tien do bat dau + xong",
            events[0][1] == 0 and events[-1][1] == events[-1][2] > 0,
            str(events[:1] + events[-1:]),
        )
        check("tai goi: khong de lai .part", not [f for f in os.listdir(ud) if f.endswith(".part")])
        with mock.patch.dict(om.KNOWN_SHA256, {"translate-en_fr-1_9.argosmodel": "0" * 64}):
            try:
                om.download_pair("en", "fr", index=idx)
                check("tai goi: SHA-256 sai -> tu choi", False)
            except om.OfflineUnavailableError as e:
                check("tai goi: SHA-256 sai -> tu choi", "SHA-256" in str(e), str(e)[:120])
        # Tach rieng nguon du phong OPUS-MT (en_fr da co tu 2026-11-22) de chi
        # kiem duong link http:// cua chi muc Argos.
        try:
            with mock.patch.object(om, "OPUS_MT_FALLBACK", {}):
                om.download_pair(
                    "en",
                    "fr",
                    index=[
                        {"from_code": "en", "to_code": "fr", "links": ["http://x/y.argosmodel"]}
                    ],
                )
            check("tai goi: chi chap nhan HTTPS", False)
        except om.OfflineUnavailableError as e:
            check("tai goi: chi chap nhan HTTPS", "HTTPS" in str(e), str(e))

# ---- che / tra gia tri
m = om._Masker("Dose __SD0__ and __SD1__ daily")
t = m.mask_slots("Dose __SD0__ and __SD1__ daily")
check("masker: placeholder -> ma ngan ZQn", "__SD" not in t and m.keys_in(t) == [0, 1], t)
check("masker: tra lai dung", m.unmask(t) == "Dose __SD0__ and __SD1__ daily")
_c = "ICD-10 I50.9, HbA1c 7%, 500mg, mL/min 30, 2-4 weeks, __SD0__ end."
mc = om._Masker(_c)
tc = mc.mask_slots(_c)
check(
    "masker: ma chu+so (ICD/HbA1c) che, khong che long nhau",
    mc.values == ["ICD-10", "I50.9", "HbA1c", "500mg", "__SD0__"] and mc.unmask(tc) == _c,
    f"{tc} {mc.values}",
)
m2 = om._Masker("ZQ1 is a code")
check("masker: chon tien to khong trung van ban", m2.prefix != "ZQ", m2.prefix)
check(
    "so: multiset",
    sorted(om._numbers("500 mg x 2, 4.0-5.0 mmol/L, I10")) == sorted(["500", "2", "4.0", "5.0"]),
    str(om._numbers("500 mg x 2, 4.0-5.0 mmol/L, I10")),
)
terms = {"heart failure": "suy tim", "edema": "phù"}
check(
    "thuat ngu: thieu -> phat hien",
    list(om._missing_terms("Heart failure causes edema.", "Suy tim gây sưng.", terms)) == ["edema"],
    str(om._missing_terms("Heart failure causes edema.", "Suy tim gây sưng.", terms)),
)
check(
    "so bang chu: chi cum lieu luong",
    om._number_phrase_terms("Take three times daily for seven days; once the patient is stable")
    == {"three times": "ba lần", "seven days": "bảy ngày", "daily": "mỗi ngày"},
    str(
        om._number_phrase_terms("Take three times daily for seven days; once the patient is stable")
    ),
)
check("thoai hoa: lap tu", om._degenerate("Hello there", "và và và và và và"))

# ---- khop dong goi: offline_mt <-> update.py <-> spec
spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
check(
    "dong goi: update.py cap = offline_mt.BUNDLED_PAIRS",
    tuple(upd.OFFLINE_PAYLOAD_PAIRS) == tuple(om.BUNDLED_PAIRS),
)
check(
    "dong goi: spec gom dung cap",
    all(f'"{p}"' in spec for p in om.BUNDLED_PAIRS)
    and 'collect_dynamic_libs("ctranslate2")' in spec,
)
ents = upd.build_payload_entries()
check(
    "dong goi: checklist co model.bin + thu vien",
    all(f"_internal/offline_models/{p}/model/model.bin" in ents for p in om.BUNDLED_PAIRS)
    and "_internal/ctranslate2" in ents
    and "_internal/sentencepiece" in ents,
)
req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
check(
    "requirements: pin ctranslate2 + sentencepiece",
    re.search(r"^ctranslate2==\d", req, re.M) and re.search(r"^sentencepiece==\d", req, re.M),
)
check("requirements: khong con can argostranslate", not re.search(r"^argostranslate", req, re.M))
check(
    "SHA-256 goi dong goi da ghi",
    all(
        len(om.KNOWN_SHA256.get(f"translate-{p}-1_9.argosmodel", "")) == 64
        for p in om.BUNDLED_PAIRS
    ),
)

# ================================================================== Phan 2 (mo hinh that)
have = om.libraries_available() and om.find_model("en", "vi") and om.find_model("vi", "en")
if not have:
    msg = "[SKIP] Phan dich that: thieu ctranslate2/sentencepiece hoac goi en<->vi (chay scripts/fetch_offline_models.py)"
    print(msg)
    if os.environ.get("SACHDICH_REQUIRE_OFFLINE") == "1":
        check("CI: bat buoc co dich offline that", False, msg)
else:
    TEXT = (
        "Heart failure affects more than 64 million people worldwide and remains a leading cause of "
        "hospital admission in adults over 65. The usual starting dose of amoxicillin is 500 mg three "
        "times daily for seven days; in severe infection the dose may be increased to 1 g.\n\n"
        "Patients with a creatinine clearance below 30 mL/min should receive 250 mg every 12 hours, and "
        "serum potassium should be kept at 4.0 to 5.0 mmol/L. Hypertension (ICD-10 I10) increases "
        "the risk of stroke."
    )
    # Cau "Diastolic dysfunction impairs ventricular filling." da tach ra test
    # rieng ben duoi (fix42: ca M2M lan Argos dich sai nghia "impairs" khi
    # thuat ngu bi che gan het -> phai bi tu choi, khong duoc tra ve).
    terms = {k.lower(): v for k, v in MEDICAL_GLOSSARY.items()}
    out = om.translate(TEXT, "en", "vi", terms=terms, allow_download=False)
    print("  OUT:", out.replace("\n", "\\n"))
    check("that: giu xuong doan (\\n\\n)", out.count("\n\n") == 1)
    want_nums = sorted(om._numbers(TEXT))
    check(
        "that: so lieu giu nguyen 100%",
        sorted(om._numbers(out)) == want_nums,
        f"{sorted(om._numbers(out))} vs {want_nums}",
    )
    check("that: ma ICD-10 I10 giu nguyen", "ICD-10 I10" in out)
    out5 = om.translate(
        "ICD-10 code I50.9 covers unspecified heart failure.",
        "en",
        "vi",
        terms=terms,
        allow_download=False,
    )
    check("that: ma ICD I50.9 khong bi tach (do that 'I50. 9')", "I50.9" in out5, out5)
    # Cach viet tuong duong la DUNG ("30 mL/phút", "mmol/l" - M2M dich don vi);
    # thieu ca moi cach viet moi la loi.
    for w in ("mg", ("mL/min", "mL/phút", "ml/phút"), ("mmol/L", "mmol/l"), "amoxicillin"):
        check(f"that: giu don vi/ten thuoc {w}", not om._selftest_missing(out, (w,)), out)
    check("that: '64 triệu người' dung trat tu tieng Viet", "64 triệu người" in out, out)
    from app import offline_quality as _oq

    check(
        "that: so cau giu nguyen (khong gop/mat cau)",
        _oq._count_sentences(out) == _oq._count_sentences(TEXT),
        f"{_oq._count_sentences(out)} vs {_oq._count_sentences(TEXT)}",
    )
    low = out.lower()
    for en, vi in (
        ("heart failure", "suy tim"),
        ("creatinine clearance", "độ thanh thải creatinin"),
        ("hypertension", "tăng huyết áp"),
        ("starting dose", "liều khởi đầu"),
        ("three times", "ba lần"),
        ("three times daily", "ba lần mỗi ngày"),
    ):
        check(f"that: thuat ngu {en} -> {vi}", vi in low)
    check("that: khong con ma che ZQ/placeholder", not re.search(r"ZQ\s?\d|__S[A-Z]\d", out))
    # fix42: cau gan nhu toan thuat ngu - che thuat ngu xong mo hinh dich
    # "impairs" khong ngu canh (do that: M2M "Đánh giá", Argos "phá hoại").
    # Chi chap nhan: tu choi (-> dich lai online) HOAC ban dich dung nghia.
    try:
        out6 = om.translate(
            "Diastolic dysfunction impairs ventricular filling.",
            "en",
            "vi",
            terms=terms,
            allow_download=False,
        )
    except om.OfflineQualityError as e:
        out6 = None
        check(
            "that: cau thieu ngu canh bi tu choi (khong tra ban sai)", True, str(e.problems)[:200]
        )
    if out6 is not None:
        low6 = out6.lower()
        check(
            "that: cau thieu ngu canh - neu dich thi phai dung thuat ngu + nghia",
            "rối loạn chức năng tâm trương" in low6
            and "đổ đầy thất" in low6
            and any(v in low6 for v in ("suy giảm", "làm giảm", "cản trở", "ảnh hưởng", "suy yếu"))  # fix45/heavy: VinAI "làm suy yếu" = impairs (dung nghia)
            and not any(v in low6 for v in ("phá hoại", "phá hủy", "đánh giá")),
            out6,
        )
    # placeholder cua translator di qua offline nguyen ven
    out2 = om.translate("Give __SD0__ of __SD1__ twice daily.", "en", "vi", allow_download=False)
    check(
        "that: placeholder __SD0__/__SD1__ nguyen ven",
        "__SD0__" in out2 and "__SD1__" in out2,
        out2,
    )
    # vi -> en
    out3 = om.translate("Bệnh nhân dùng 500 mg mỗi 8 giờ.", "vi", "en", allow_download=False)
    check("that: vi->en giu so", sorted(om._numbers(out3)) == ["500", "8"], out3)
    # dong khong co chu giu nguyen
    out4 = om.translate("Table 1\n----\n12.5", "en", "vi", allow_download=False)
    check(
        "that: dong khong co chu giu nguyen", out4.split("\n")[1:] == ["----", "12.5"], repr(out4)
    )
    # an toan luong: 2 luong dich song song cung mo hinh
    import threading

    res = {}

    def _w(i):
        res[i] = om.translate(
            "The patient has edema.", "en", "vi", terms=terms, allow_download=False
        )

    ths = [threading.Thread(target=_w, args=(i,)) for i in range(3)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    check(
        "that: 3 luong song song cho cung ket qua",
        len(set(res.values())) == 1 and "phù" in res[0],
        str(res),
    )

# ---- CI run #40 (Windows, M2M100): tu kiem tung danh fail vi ban dich DUNG
# "30 mL/phút" (don vi dich sang tieng Viet). Tu kiem nay phai chap nhan cach
# viet tuong duong nhung VAN bat loi that (mat/sai so, sai lieu).
_win40 = "Bệnh nhân suy tim và độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi 12 giờ (ICD-10 I50.9)."
check(
    "selftest: chap nhan '30 mL/phút' (ban dich that tu CI #40)",
    om._selftest_missing(_win40, om.SELFTEST_EXPECT) == []
    and om._selftest_gate(om.SELFTEST_SENTENCE, _win40, "en", "vi") == [],
)
_bad40 = "Bệnh nhân suy tim và độ thanh thải creatinin dưới 30 mL nên dùng 250 mg mỗi 22 giờ (ICD-10 I50.9)."
check(
    "selftest: van bat loi that (mat don vi, 12 -> 22 gio)",
    "30 mL/min" in om._selftest_missing(_bad40, om.SELFTEST_EXPECT)
    and len(om._selftest_gate(om.SELFTEST_SENTENCE, _bad40, "en", "vi")) > 0,
)
_bad40b = "Bệnh nhân suy tim và độ thanh thải creatinin dưới 30 mL/phút nên dùng 25 mg mỗi 12 giờ (ICD-10 I50)."
check(
    "selftest: bat sai lieu 250->25 mg va ma ICD bi cat",
    len(om._selftest_missing(_bad40b, om.SELFTEST_EXPECT)) >= 1,
    str(om._selftest_missing(_bad40b, om.SELFTEST_EXPECT)),
)

print(f"\nPASSED {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
