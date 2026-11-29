"""Test TAI GOI dich offline nhieu nguon (app/offline_mt.download_pair) - v1.6.6.

Gia lap mang (khong goi mang that): nguon chinh thuc 403 -> tu sang IPFS;
429 / timeout / sai kich thuoc / sai SHA-256 -> nguon ke tiep; tai tiep
(.part + Range); tat ca nguon loi -> thong bao ro 3 ngon ngu, khong vo
job; nguon du phong OPUS-MT Helsinki cho ja<->en; User-Agent that; dinh
tuyen pivot ja->en->vi; xu ly so/cau tieng Nhat (khong co dau cach).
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
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import requests  # noqa: E402

from app import i18n  # noqa: E402
from app import offline_mt as om  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")


def _mk_pkg(path, fc="ja", tc="en", root="translate-ja_en-1_1"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{root}/metadata.json", json.dumps({"from_code": fc, "to_code": tc}))
        z.writestr(f"{root}/sentencepiece.model", b"s" * 1000)
        z.writestr(f"{root}/model/model.bin", b"\0" * 6_000_000)
        z.writestr(f"{root}/model/config.json", "{}")
        z.writestr(f"{root}/model/shared_vocabulary.json", "[]")


class _Resp:
    def __init__(self, body=b"", code=200, headers=None):
        self.body, self.status_code = body, code
        self.headers = {"Content-Length": str(len(body))} if headers is None else headers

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


OFFICIAL = "https://argos-net.com/v1/translate-ja_en-1_1.argosmodel"
CID = "QmQDt5mgKgi6vBieC3uHWxZ41XB4JxtEG891os9UFUuzNU"
IDX = [{"from_code": "ja", "to_code": "en", "links": [OFFICIAL, "ipfs://" + CID]}]
FNAME = "translate-ja_en-1_1.argosmodel"

with _isolate.tempdir() as d:
    good = os.path.join(d, "good.argosmodel")
    _mk_pkg(good)
    data = open(good, "rb").read()
    import hashlib

    sha = hashlib.sha256(data).hexdigest()
    ud = os.path.join(d, "user")

    def run(responder, idx=IDX, pins=True, opus=None):
        """Chay download_pair voi requests.get gia lap. Tra (ket qua|loi, calls, events)."""
        calls, events = [], []

        def fake_get(url, **kw):
            calls.append((url, kw.get("headers", {})))
            r = responder(url, kw, len(calls))
            if isinstance(r, Exception):
                raise r
            return r

        sha_pin = {FNAME: sha} if pins else {}
        size_pin = {FNAME: len(data)} if pins else {}
        with (
            mock.patch.object(om, "user_models_dir", return_value=ud),
            mock.patch("requests.get", side_effect=fake_get),
            mock.patch.object(om, "progress_hook", lambda p, g, t: events.append((p, g, t))),
            mock.patch.dict(om.KNOWN_SHA256, sha_pin),
            mock.patch.dict(om.KNOWN_SIZES, size_pin),
            mock.patch.object(om, "OPUS_MT_FALLBACK", opus if opus is not None else {}),
        ):
            try:
                res = om.download_pair("ja", "en", index=idx)
            except Exception as e:  # noqa: BLE001
                res = e
        return res, calls, events

    def cleanup():
        import shutil

        shutil.rmtree(ud, ignore_errors=True)

    # 1. chinh thuc 403 (Cloudflare) -> tu sang cong IPFS dau tien
    res, calls, ev = run(
        lambda u, kw, n: _Resp(b"blocked", 403) if "argos-net" in u else _Resp(data)
    )
    check(
        "403 chinh thuc -> tu sang IPFS, cai thanh cong",
        isinstance(res, str) and os.path.isdir(res),
        str(res),
    )
    check(
        "thu tu nguon: chinh thuc truoc, roi ipfs.io/ipfs/<CID>",
        [c[0] for c in calls] == [OFFICIAL, "https://ipfs.io/ipfs/" + CID],
        str([c[0] for c in calls]),
    )
    ua = calls[0][1].get("User-Agent", "")
    check(
        "User-Agent that (SachDichPro/<ban>, khong gia trinh duyet)",
        ua.startswith("SachDichPro/") and "Mozilla" not in ua,
        ua,
    )
    check(
        "khong de lai file tam sau khi xong",
        sorted(os.listdir(ud)) == ["ja_en"],
        str(os.listdir(ud)),
    )
    check(
        "bao tien do bat dau + xong",
        ev[0][1] == 0 and ev[-1][1] == ev[-1][2] > 0,
        str(ev[:1] + ev[-1:]),
    )
    cleanup()

    # 2. sai SHA-256 -> bo, sang nguon ke tiep
    bad = bytearray(data)
    bad[100] ^= 0xFF
    res, calls, _ = run(lambda u, kw, n: _Resp(bytes(bad)) if n == 1 else _Resp(data))
    check(
        "sai SHA-256 o nguon 1 -> nguon 2 dung -> cai",
        isinstance(res, str) and len(calls) == 2,
        str(res)[:120],
    )
    check(
        "file sai SHA bi xoa (khong tai tiep tu file hong)",
        not [f for f in os.listdir(ud) if f.endswith(".part")],
    )
    cleanup()

    # 3. 429 + timeout + sai kich thuoc -> van toi duoc nguon tot
    def r3(u, kw, n):
        if n == 1:
            return _Resp(b"slow down", 429)
        if n == 2:
            return requests.Timeout("read timed out")
        if n == 3:
            return _Resp(data + b"xx")  # Content-Length khac kich thuoc da biet
        return _Resp(data)

    res, calls, _ = run(r3)
    check(
        "429 -> timeout -> sai kich thuoc -> nguon 4 dung",
        isinstance(res, str) and len(calls) == 4,
        f"{len(calls)} lan goi, {str(res)[:80]}",
    )
    t_ipfs = calls[1][1]
    cleanup()

    # 4. TAT CA nguon loi -> loi ro rang, khong vo, co ma i18n + su kien GUI
    res, calls, ev = run(lambda u, kw, n: _Resp(b"no", 403))
    n_src = 1 + len(om.IPFS_GATEWAYS)
    check(
        "tat ca nguon loi -> OfflineUnavailableError (job khong vo)",
        isinstance(res, om.OfflineUnavailableError),
        type(res).__name__,
    )
    check(f"da thu du {n_src} nguon", len(calls) == n_src, str(len(calls)))
    check(
        "loi co ma i18n offline_dl_all_failed",
        getattr(res, "i18n_key", "") == "offline_dl_all_failed",
    )
    check(
        "thong bao noi ro da thu bao nhieu nguon + can lam gi",
        f"cả {n_src} nguồn" in str(res) and "Kiểm tra kết nối mạng" in str(res),
        str(res)[:160],
    )
    check(
        "GUI nhan su kien that bai (got = -1)",
        any(g == -1 and t == n_src for _, g, t in ev),
        str(ev[-1:]),
    )
    left = os.listdir(ud) if os.path.isdir(ud) else []
    check(
        "tat ca loi -> khong de lai rac",
        not [f for f in left if not f.endswith(".part")],
        str(left),
    )
    cleanup()

    # 5. tai tiep: .part da co nua dau -> gui Range, nhan 206 phan con lai
    os.makedirs(ud, exist_ok=True)
    tag = hashlib.sha1(OFFICIAL.encode()).hexdigest()[:8]
    half = len(data) // 2
    with open(os.path.join(ud, f"{FNAME}.{tag}.part"), "wb") as f:
        f.write(data[:half])

    def r5(u, kw, n):
        rng = kw.get("headers", {}).get("Range", "")
        m = re.fullmatch(r"bytes=(\d+)-", rng)
        if m:
            start = int(m.group(1))
            return _Resp(data[start:], 206)
        return _Resp(data)

    res, calls, _ = run(r5)
    check(
        "tai tiep: gui Range: bytes=<da co>-",
        calls[0][1].get("Range") == f"bytes={half}-",
        str(calls[0][1]),
    )
    check(
        "tai tiep: ghep dung, SHA khop, cai thanh cong",
        isinstance(res, str) and len(calls) == 1,
        str(res)[:100],
    )
    cleanup()

    # 5b. may chu khong ho tro Range (tra 200 ca file) -> tai lai tu dau, van dung
    os.makedirs(ud, exist_ok=True)
    with open(os.path.join(ud, f"{FNAME}.{tag}.part"), "wb") as f:
        f.write(data[:half])
    res, calls, _ = run(lambda u, kw, n: _Resp(data))
    check(
        "Range bi bo qua (200) -> tai lai tu dau, khong ghep sai",
        isinstance(res, str),
        str(res)[:100],
    )
    cleanup()

    # 6. goi KHONG co SHA da ghi (chi muc Argos khong cong bo SHA): file
    #    ZIP hong -> CRC bat duoc -> nguon ke tiep
    corrupt = bytearray(data)
    corrupt[len(corrupt) // 2] ^= 0xFF
    res, calls, _ = run(
        lambda u, kw, n: _Resp(bytes(corrupt)) if n == 1 else _Resp(data), pins=False
    )
    check(
        "khong co SHA: ZIP hong (CRC) -> nguon ke tiep dung",
        isinstance(res, str) and len(calls) == 2,
        str(res)[:100],
    )
    cleanup()

    # 7. nguon OPUS-MT Helsinki: dung khi moi nguon Argos loi (gia lap cai dat)
    opus_body = b"OPUS-ZIP-BYTES" * 1000
    opus = {
        "ja_en": {
            "url": "https://object.pouta.csc.fi/OPUS-MT-models/ja-en/opus-2019-12-18.zip",
            "sha256": hashlib.sha256(opus_body).hexdigest(),
            "size": len(opus_body),
            "name": "OPUS-MT ja-en",
        }
    }
    seen = {}

    def fake_install(arch, dest_root, fc, tc):
        seen["arch_ok"] = open(arch, "rb").read() == opus_body
        p = os.path.join(dest_root, f"{fc}_{tc}")
        os.makedirs(p, exist_ok=True)
        return p

    with mock.patch.object(om, "install_opus_mt", side_effect=fake_install):
        res, calls, _ = run(
            lambda u, kw, n: _Resp(opus_body) if "pouta" in u else _Resp(b"x", 403), opus=opus
        )
    check(
        "moi nguon Argos 403 -> OPUS-MT Helsinki la nguon cuoi",
        calls[-1][0].startswith("https://object.pouta.csc.fi/"),
        calls[-1][0],
    )
    check(
        "OPUS-MT: file da kiem SHA + kich thuoc roi moi cai",
        seen.get("arch_ok") is True and isinstance(res, str),
        str(res)[:80],
    )
    cleanup()
    with mock.patch.object(om, "install_opus_mt", side_effect=fake_install):
        res, calls, _ = run(lambda u, kw, n: _Resp(opus_body), idx=[], opus=opus)
    check(
        "chi muc khong co cap -> van tai duoc qua OPUS-MT",
        isinstance(res, str) and len(calls) == 1,
        str(res)[:80],
    )
    cleanup()

# 8. nguon OPUS-MT that da ghi: SHA-256 64 hex + kich thuoc > 100 MB + HTTPS
for k, v in om.OPUS_MT_FALLBACK.items():
    check(
        f"OPUS-MT {k}: co SHA-256 + kich thuoc da do + HTTPS",
        re.fullmatch(r"[0-9a-f]{64}", v["sha256"]) is not None
        and v["size"] > 100_000_000
        and v["url"].startswith("https://"),
    )
check(
    "cloudflare-ipfs.com (da ngung) khong nam trong danh sach",
    not any("cloudflare-ipfs" in g for g in om.IPFS_GATEWAYS),
)

# 9. install_opus_mt: ZIP thieu decoder.yml -> tu choi, khong de lai rac; ten '../' bi lam phang
with _isolate.tempdir() as d:
    z = os.path.join(d, "o.zip")
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../evil.npz", b"x")
        zf.writestr("source.spm", b"s")
        zf.writestr("target.spm", b"t")
    dest = os.path.join(d, "models")
    try:
        om.install_opus_mt(z, dest, "ja", "en")
        check("OPUS-MT: thieu decoder.yml -> tu choi", False)
    except om.OfflineUnavailableError as e:
        check("OPUS-MT: thieu decoder.yml -> tu choi", "decoder.yml" in str(e), str(e))
    check(
        "OPUS-MT: tu choi -> khong de lai thu muc tam",
        os.listdir(dest) == [],
        str(os.listdir(dest)),
    )
    check(
        "OPUS-MT: khong ghi ra ngoai thu muc dich (../)",
        not os.path.exists(os.path.join(d, "evil.npz")),
    )

# 10. dinh tuyen: ja -> vi di vong qua tieng Anh nho nguon OPUS-MT
with _isolate.tempdir() as d:
    with (
        mock.patch.object(om, "installed_pairs", return_value=["en_vi", "vi_en"]),
    ):
        check(
            "route ja->vi (co the tai): ja->en->vi",
            om.route("ja", "vi", allow_download=True, index=[]) == [("ja", "en"), ("en", "vi")],
        )
        check(
            "route vi->ja (co the tai): vi->en->ja",
            om.route("vi", "ja", allow_download=True, index=[]) == [("vi", "en"), ("en", "ja")],
        )
        check("route ja->vi (khong tai): []", om.route("ja", "vi") == [])

# 11. chuoi i18n day du 3 ngon ngu, dung tham so
for lang in ("vi", "en", "fr"):
    s = i18n.get(lang, "offline_dl_all_failed", pair="ja→en", n=5)
    check(
        f"i18n {lang}: offline_dl_all_failed co cap + so nguon",
        "ja→en" in s and "5" in s and s != "offline_dl_all_failed",
        s[:60],
    )

# 12. tieng Nhat: so sat chu CJK duoc kiem; tach cau tai 。; Latin khong doi
ja = "アモキシシリンは500mgを1日3回、12時間ごとに投与する。ICD-10 I50.9の患者。"
check(
    "ja: so sat kana/han duoc dem (1, 3, 12, 10, 9)",
    om._numbers(ja) == sorted(["1", "3", "12", "10", "9"]),
    str(om._numbers(ja)),
)
check(
    "ja: ma 500mg / ICD-10 / I50.9 duoc che",
    om._CODE_RE.findall(ja) == ["500mg", "ICD-10", "I50.9"],
    str(om._CODE_RE.findall(ja)),
)
check(
    "ja: tach cau tai 。 (khong dau cach)",
    len(om._split_sentences(ja)) == 2,
    str(om._split_sentences(ja)),
)
check(
    "Latin: so trong 'HbA1c' / 'x5' van khong bi dem (nhu cu)",
    om._numbers("HbA1c x5 7.5%") == ["7.5"],
    str(om._numbers("HbA1c x5 7.5%")),
)
check(
    "Latin: tach cau giu nguyen",
    om._split_sentences("Heart failure. The dose is 5 mg.")
    == ["Heart failure.", "The dose is 5 mg."],
)
check(
    "ja dich ra: bo dau cach giua chu Nhat",
    om._CJK_SPACE_RE.sub("", "心不全 の 患者 には 500 mg") == "心不全の患者には 500 mg",
)

# 13. nguon OPUS-MT cho cac cap truoc day CHI co argos-net.com (zh/ko/fr <-> en)
for k in ("zh_en", "en_zh", "ko_en", "en_ko", "fr_en", "en_fr"):
    v = om.OPUS_MT_FALLBACK.get(k) or {}
    check(
        f"OPUS-MT {k}: co nguon du phong Helsinki (object.pouta.csc.fi)",
        v.get("url", "").startswith("https://object.pouta.csc.fi/"),
        v.get("url", "(thieu)"),
    )
    check(
        f"OPUS-MT {k}: kich thuoc <= tran MAX_OPUS_ZIP_BYTES",
        0 < v.get("size", 0) <= om.MAX_OPUS_ZIP_BYTES,
        str(v.get("size")),
    )
# mo hinh NHIEU dich bat buoc token >>id<< (README Helsinki); 1 dich thi khong
check(
    "en_zh: token dau cau >>cmn_Hans<< (tieng Trung gian the)",
    om.OPUS_MT_FALLBACK["en_zh"].get("src_prefix") == ">>cmn_Hans<<",
)
check(
    "en_ko: mo hinh 1 dich (kor, tu vung khong co token >>id<<) -> khong src_prefix",
    not om.OPUS_MT_FALLBACK["en_ko"].get("src_prefix"),
)
for k in ("zh_en", "ko_en", "fr_en", "en_fr", "ja_en", "en_ja"):
    check(
        f"{k}: mo hinh 1 dich -> khong co src_prefix", not om.OPUS_MT_FALLBACK[k].get("src_prefix")
    )
for k, v in om.OPUS_MT_FALLBACK.items():
    pre = v.get("src_prefix")
    if pre:
        check(
            f"{k}: src_prefix dung dang >>id<<",
            re.fullmatch(r">>[A-Za-z_]{2,12}<<", pre) is not None,
        )


# 14. install_opus_mt ghi src_prefix vao metadata.json; _load doc lai; token chen dau cau
class _FakeConv:
    def __init__(self, src_dir):
        self.src_dir = src_dir

    def convert(self, out, quantization=None):
        os.makedirs(out, exist_ok=True)
        for f in ("model.bin", "config.json", "shared_vocabulary.json"):
            with open(os.path.join(out, f), "w") as fh:
                fh.write("{}")
        return out


with _isolate.tempdir() as d:
    z = os.path.join(d, "o.zip")
    with zipfile.ZipFile(z, "w") as zf:
        for n in ("decoder.yml", "source.spm", "target.spm", "m.npz", "v.yml", "preprocess.sh"):
            zf.writestr(n, b"x")
    import types as _types

    fake_mod = _types.SimpleNamespace(OpusMTConverter=_FakeConv)
    with (
        mock.patch.dict(sys.modules, {"ctranslate2.converters": fake_mod}),
        mock.patch.object(om, "_valid_model_dir", return_value=True),
    ):
        p = om.install_opus_mt(z, os.path.join(d, "m"), "en", "zh")
    with open(os.path.join(p, "metadata.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    check(
        "install en_zh: metadata co src_prefix >>cmn_Hans<<",
        meta.get("src_prefix") == ">>cmn_Hans<<",
        str(meta),
    )
    check("install en_zh: _read_src_prefix doc dung", om._read_src_prefix(p) == ">>cmn_Hans<<")
    check(
        "install: KHONG giai nen script .sh di kem",
        not os.path.exists(os.path.join(p, "preprocess.sh")),
    )
    with open(os.path.join(p, "metadata.json"), "w", encoding="utf-8") as fh:
        json.dump({"src_prefix": "<script>alert(1)</script>"}, fh)
    check("metadata sai dang (khong phai >>id<<) -> bo qua", om._read_src_prefix(p) == "")
    os.remove(os.path.join(p, "metadata.json"))
    check("thieu metadata.json -> khong co prefix", om._read_src_prefix(p) == "")


class _FakeSP:
    def encode(self, s, out_type=str):
        return ["\u2581" + w for w in s.split()]


_sp = _FakeSP()
om._SRC_PREFIX[id(_sp)] = ">>kor_Hang<<"
check(
    "_src_tokens: chen >>kor_Hang<< dau cau",
    om._src_tokens(_sp, "Take 5 mg") == [">>kor_Hang<<", "\u2581Take", "\u25815", "\u2581mg"],
)
om._SRC_PREFIX[id(_sp)] = ""
check(
    "_src_tokens: khong prefix -> giu nguyen", om._src_tokens(_sp, "a b") == ["\u2581a", "\u2581b"]
)
om._SRC_PREFIX.pop(id(_sp), None)

# 15b. tu vung dang TEXT (sepvoc, vd eng-kor) -> YAML ma CTranslate2 doc duoc
with _isolate.tempdir() as d:
    toks = ["<unk>", "<s>", "</s>", "it's", "a:b", "'", '"q"', "\u2581\uc2ec\ubd80\uc804"] + [
        f"t{i}" for i in range(200)
    ]
    with open(os.path.join(d, "x.src.vocab"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(toks) + "\n")
    with open(os.path.join(d, "x.trg.vocab"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(toks) + "\n")
    with open(os.path.join(d, "decoder.yml"), "w", encoding="utf-8") as fh:
        fh.write("models:\n  - m.npz\nvocabs:\n  - x.src.vocab\n  - x.trg.vocab\nbeam-size: 4\n")
    check("sepvoc: phat hien + chuyen tu vung text", om._plain_vocabs_to_yml(d) is True)
    with open(os.path.join(d, "decoder.yml"), encoding="utf-8") as fh:
        dec = fh.read()
    check(
        "sepvoc: decoder.yml tro sang .vocab.yml",
        "x.src.vocab.yml" in dec and "x.trg.vocab.yml" in dec,
        dec,
    )
    try:
        from ctranslate2.converters.marian import load_vocab

        got = load_vocab(os.path.join(d, "x.src.vocab.yml"))
        check(
            "sepvoc: CTranslate2 doc lai DUNG tung token (ca ', :, \", tieng Han)",
            got == toks,
            str(got[:9]),
        )
    except ImportError:
        check("sepvoc: (bo qua - chua cai ctranslate2)", True)
    check("sepvoc: lan 2 khong doi gi (da la .yml)", om._plain_vocabs_to_yml(d) is False)

# 15. dinh tuyen vong qua tieng Anh cho zh/ko/fr nho nguon OPUS-MT
with mock.patch.object(om, "installed_pairs", return_value=["en_vi", "vi_en"]):
    for lg in ("zh", "ko", "fr"):
        check(
            f"route {lg}->vi (co the tai): {lg}->en->vi",
            om.route(lg, "vi", allow_download=True, index=[]) == [(lg, "en"), ("en", "vi")],
        )
        check(
            f"route vi->{lg} (co the tai): vi->en->{lg}",
            om.route("vi", lg, allow_download=True, index=[]) == [("vi", "en"), ("en", lg)],
        )


# 13. pivot: tu dien Anh->Viet ap o chang en->vi; KHONG ap khi dich ra tieng Nhat
def _fake_route(src, dst, allow_download=True):
    s, d = om.argos_code(src), om.argos_code(dst)
    if "en" in (s, d):
        return [(s, d)]
    return [(s, "en"), ("en", d)]


def _fake_hop(a, b, sents, masker, engine=None):
    out = []
    for x in sents:
        if (a, b) == ("ja", "en"):
            out.append("Heart failure needs 500 mg.")
        elif (a, b) == ("en", "vi"):
            out.append(x.replace("Heart failure", "Thất bại tim").replace("needs", "cần"))
        elif (a, b) == ("en", "ja"):
            out.append("心不全 には 500 mg")
        else:
            out.append(x)
    return out


with (
    mock.patch.object(om, "ensure_route", side_effect=_fake_route),
    mock.patch.object(om, "_translate_hop", side_effect=_fake_hop),
    mock.patch.object(om, "libraries_available", return_value=True),
):
    T = {"heart failure": "suy tim"}
    o1 = om.translate("心不全には500mgが必要。", "ja", "vi", terms=T)
    check(
        "pivot ja->en->vi: thuat ngu tu dien dung o chang en->vi",
        "suy tim" in o1.lower() and "thất bại" not in o1.lower(),
        o1,
    )
    check("pivot ja->en->vi: so 500 giu nguyen", "500" in o1, o1)
    o2 = om.translate("Heart failure needs 500 mg.", "en", "ja", terms=T)
    check(
        "en->ja: tu dien Anh->Viet KHONG chen chu Viet vao ban Nhat",
        "suy tim" not in o2 and "心不全には" in o2,
        o2,
    )

# --- v1.6.6 gate: scripts/ci_offline_pivot.py phan loai ket qua CI ---
# 3 = chi loi MANG o moi nguon (canh bao, khong chan); 1 = loi toan ven /
# ban dich DUOC CHAP NHAN ma sai; 0 = dat hoac bi cong chat luong TU CHOI.
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import ci_offline_pivot as cip  # noqa: E402


def _dl_err(tried):
    e = om.OfflineUnavailableError("x")
    e.tried = tried
    return e


check(
    "ci_pivot: 403 Cloudflare + timeout IPFS + ConnectionError = loi MANG",
    cip.classify_download_error(
        _dl_err(
            [
                "chính thức: HTTP 403",
                "IPFS ipfs.io: ReadTimeout: timed out",
                "OPUS-MT Helsinki: ConnectionError: Max retries exceeded",
            ]
        )
    )
    == "network",
)
check(
    "ci_pivot: 1 nguon sai SHA-256 = loi TOAN VEN (chan phat hanh)",
    cip.classify_download_error(
        _dl_err(["chính thức: HTTP 403", "OPUS-MT Helsinki: sai mã kiểm tra SHA-256"])
    )
    == "integrity",
)
check(
    "ci_pivot: kich thuoc sai = TOAN VEN",
    cip.classify_download_error(_dl_err(["chính thức: kích thước 5 khác 9 byte"])) == "integrity",
)
check(
    "ci_pivot: khong co danh sach nguon = other",
    cip.classify_download_error(RuntimeError("x")) == "other",
)


def _run_pivot(**patches):
    with _isolate.tempdir() as td:
        out = os.path.join(td, "r.json")
        with (
            mock.patch.object(cip.om, "find_model", return_value=None),
            mock.patch.object(cip.om, "route", return_value=["x"]),
            mock.patch.object(cip.om, "download_pair", **patches.pop("dl", {"return_value": "/m"})),
            mock.patch.object(cip.om, "translate", **patches.pop("tr", {"return_value": ""})),
            mock.patch.object(cip.oq, "validate", **patches.pop("va", {"return_value": []})),
            mock.patch("sys.stdout", new_callable=io.StringIO),
        ):
            rc = cip.main(["--out", out] + patches.pop("args", []))
        with open(out, encoding="utf-8") as f:
            return rc, json.load(f)


rc, rep = _run_pivot(
    dl={"side_effect": _dl_err(["chính thức: HTTP 403", "OPUS-MT Helsinki: ConnectTimeout: x"])}
)
check(
    "ci_pivot: mang bi chan -> exit 3 + outcome network_unreachable",
    rc == 3 and rep["outcome"] == "network_unreachable",
    (rc, rep.get("outcome")),
)
rc, rep = _run_pivot(dl={"side_effect": _dl_err(["chính thức: sai mã kiểm tra SHA-256"])})
check(
    "ci_pivot: goi hong -> exit 1 (KHONG duoc coi la loi mang)",
    rc == 1 and rep["outcome"] == "download_failed",
    (rc, rep.get("outcome")),
)
rc, rep = _run_pivot(tr={"side_effect": om.OfflineQualityError("bad", ["mất/sai số: 7"], "rac")})
check(
    "ci_pivot: cong chat luong TU CHOI -> exit 0 (an toan), ghi verdict + note",
    rc == 0
    and all(r["verdict"] == "rejected_by_gate" for r in rep["runs"])
    and "online" in rep.get("note", ""),
    (rc, rep),
)
rc, rep = _run_pivot(
    tr={"side_effect": om.OfflineQualityError("bad", ["x"], "rac")}, args=["--require-quality"]
)
check("ci_pivot: --require-quality + bi tu choi -> exit 1", rc == 1, rc)
rc, rep = _run_pivot(tr={"return_value": "Suy tim xyz"})
check(
    "ci_pivot: ban dich DUOC CHAP NHAN nhung mat so/ma -> exit 1 (ACCEPTED_BUT_WRONG)",
    rc == 1 and any(r["verdict"] == "ACCEPTED_BUT_WRONG" for r in rep["runs"]),
    (rc, rep),
)
rc, rep = _run_pivot(tr={"side_effect": lambda text, *a, **k: text})
check(
    "ci_pivot: ban dich du so/ma + qua cong -> exit 0",
    rc == 0 and rep["outcome"] == "pass",
    (rc, rep.get("outcome")),
)
rc, rep = _run_pivot(tr={"side_effect": ValueError("crash")})
check("ci_pivot: loi bat ngo khi dich -> exit 1", rc == 1, rc)


# --- Goi Argos 1.1 KHONG co model/config.json (dung cau truc that cua
# translate-ja_en-1_1.argosmodel tai tu argos-net.com 2026-11-23) phai cai duoc;
# thieu tu vung / thieu model.bin / thieu sentencepiece van bi tu choi.
def _mk_pkg_files(path, files, root="ja_en"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{root}/metadata.json", json.dumps({"from_code": "ja", "to_code": "en"}))
        for rel, data in files.items():
            z.writestr(f"{root}/{rel}", data)


_REAL_11 = {
    "sentencepiece.model": b"s" * 1000,
    "stanza/resources.json": "{}",
    "model/model.bin": b"\0" * 6_000_000,
    "model/shared_vocabulary.txt": "a\nb\n",
    "README.md": "x",
}
with _isolate.tempdir() as td:
    a = os.path.join(td, "p.argosmodel")
    _mk_pkg_files(a, _REAL_11)
    dest = os.path.join(td, "models")
    try:
        got = om.extract_package(a, dest, "ja", "en")
        ok = os.path.isfile(os.path.join(got, "model", "shared_vocabulary.txt"))
        ok = ok and not os.path.exists(os.path.join(got, "stanza"))
    except Exception as e:  # noqa: BLE001
        got, ok = repr(e), False
    check("goi Argos 1.1 khong config.json (cau truc that ja_en) -> cai duoc", ok, got)
    for drop, why in (
        ("model/shared_vocabulary.txt", "thieu tu vung"),
        ("model/model.bin", "thieu model.bin"),
        ("sentencepiece.model", "thieu sentencepiece"),
    ):
        files = {k: v for k, v in _REAL_11.items() if k != drop}
        b = os.path.join(td, f"bad_{why.replace(' ', '_')}.argosmodel")
        _mk_pkg_files(b, files)
        try:
            om.extract_package(b, os.path.join(td, "m2"), "ja", "en")
            res = "KHONG bi tu choi"
        except om.OfflineUnavailableError as e:
            res = str(e)
        check(f"goi {why} -> tu choi", "thiếu file mô hình" in res, res)
    sv = {k: v for k, v in _REAL_11.items() if k != "model/shared_vocabulary.txt"}
    sv["model/source_vocabulary.txt"] = "a\n"
    sv["model/target_vocabulary.txt"] = "b\n"
    c = os.path.join(td, "split.argosmodel")
    _mk_pkg_files(c, sv)
    try:
        om.extract_package(c, os.path.join(td, "m3"), "ja", "en")
        res = True
    except Exception as e:  # noqa: BLE001
        res = repr(e)
    check("goi co source_+target_vocabulary rieng -> cai duoc", res is True, res)
    sv.pop("model/target_vocabulary.txt")
    d = os.path.join(td, "half.argosmodel")
    _mk_pkg_files(d, sv)
    try:
        om.extract_package(d, os.path.join(td, "m4"), "ja", "en")
        res = "KHONG bi tu choi"
    except om.OfflineUnavailableError as e:
        res = str(e)
    check(
        "goi chi co source_vocabulary (thieu target) -> tu choi", "thiếu file mô hình" in res, res
    )

print(f"\nPASSED {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
