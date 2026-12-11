"""Dich OFFLINE ngay tren may - mien phi, KHONG GIOI HAN, khong can mang.

Mo hinh: goi Argos Translate (.argosmodel = mo hinh OPUS-MT cua Dai hoc
Helsinki da chuyen sang CTranslate2, giay phep CC-BY 4.0). Chay TRUC
TIEP bang ctranslate2 + sentencepiece - KHONG dung goi argostranslate
(keo theo torch/stanza vai tram MB, khong dong goi duoc hop ly), KHONG
nap file stanza/*.pt (pickle) trong goi.

N5 (v1.6.7): KHONG con cap nao dong goi san trong exe - moi mo hinh (VinAI
en<->vi, goi Argos/OPUS-MT, M2M100) tai MIEN PHI 1 lan qua app/model_store.py
(nut trong Cai dat / goi y khi can dich offline). Cap khac tai MIEN PHI 1
lan tu chi muc goi Argos chinh thuc (kiem tra ZIP + metadata + du file,
giai nen chi file can thiet) roi dung offline vo han; khong co cap
truc tiep thi di vong qua tieng Anh (vd fr -> en -> vi).

Bao ve noi dung (do that 22/11/2026, xem bao cao offline-mt): mo hinh
OPUS-MT pha hong placeholder '__SD0__' (34 lan thu: dung 1) va cau tron
Anh-Viet (sau khi ap tu dien y khoa) -> engine nay TU CHE moi phan can
giu nguyen (placeholder bao ve, so, thuat ngu tu dien) bang ma ngan
dang 'ZQ3' (do that: 34/34 lan duoc giu nguyen), dich, roi tra lai gia
tri goc. Cau nao lam mat/nhan doi ma -> thu lai, cuoi cung dich TUNG
MANH giua cac ma (ma khong bao gio di qua mo hinh) - gia tri bao ve
KHONG BAO GIO bi mat hay sai.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unicodedata
import zipfile

from . import config

# ------------------------------------------------------------------ hang so
# N5 (user 2026-11-24 23:07): KHONG goi nao dong goi san nua - moi mo hinh dich
# offline tai khi can qua app/model_store.py (giu ten hang so cho tuong thich).
BUNDLED_PAIRS = ()
# SHA-256 cua goi .argosmodel da kiem chung (tai tu chi muc chinh thuc
# 22/11/2026). Goi tai ve trung ten ma khac SHA -> tu choi.
KNOWN_SHA256 = {
    "translate-en_vi-1_9.argosmodel": "86957101aa4099aa9a1a7492e41987d938d3cf0fdaf4fb684c0797a9d567dd16",
    "translate-vi_en-1_9.argosmodel": "ebd51b7189b13eccb9238a5777de1d343008c4c05284a8b89610242364433953",
}
PACKAGE_INDEX_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
MODELS_DIRNAME = "offline_models"
MAX_PACKAGE_BYTES = 600 * 1024 * 1024  # goi Argos lon nhat ~ vai tram MB
_MIN_MODEL_BIN_BYTES = 5 * 1024 * 1024  # model.bin that ~ 70+ MB
# File duoc phep giai nen (khong giai nen stanza/*.pt = pickle).
_KEEP_FILES = (
    "metadata.json",
    "README.md",
    "sentencepiece.model",
    "model/model.bin",
    "model/config.json",
    "model/shared_vocabulary.json",
    "model/shared_vocabulary.txt",
    "model/source_vocabulary.json",
    "model/target_vocabulary.json",
    "model/source_vocabulary.txt",
    "model/target_vocabulary.txt",
)
# Ma ngon ngu cua app (kieu Google) -> ma Argos.
_ARGOS_CODE = {"zh-CN": "zh", "zh-TW": "zt", "iw": "he", "no": "nb", "fil": "tl"}

BEAM_SIZE = 4
LENGTH_PENALTY = 0.2
MAX_DECODING_LENGTH = 300
MAX_SENT_TOKENS = 160  # cau dai hon -> cat o dau ';' / ',' truoc khi dich
_MASK_PREFIXES = ("ZQ", "QZ", "XQ", "QX", "ZX", "XZ", "JQ", "QJ")

# So viet bang chu trong cum lieu luong/thoi gian (en->vi): kiem tra nhu
# thuat ngu tu dien - cau nao lam mat thi che roi dich lai. Do that:
# "500 mg three times daily" -> "500 mg lần mỗi ngày" (MAT "ba" = sai tan
# suat lieu). CHI ap cho cum so+don vi (khong ap "once"/"one" dung mot
# minh: "once the patient is stable" khong phai "mot lan").
NUMBER_WORDS_EN_VI = {
    "one": "một",
    "two": "hai",
    "three": "ba",
    "four": "bốn",
    "five": "năm",
    "six": "sáu",
    "seven": "bảy",
    "eight": "tám",
    "nine": "chín",
    "ten": "mười",
    "eleven": "mười một",
    "twelve": "mười hai",
}
_UNIT_EN_VI = {
    "time": "lần",
    "times": "lần",
    "day": "ngày",
    "days": "ngày",
    "week": "tuần",
    "weeks": "tuần",
    "month": "tháng",
    "months": "tháng",
    "hour": "giờ",
    "hours": "giờ",
    "tablet": "viên",
    "tablets": "viên",
    "capsule": "viên",
    "capsules": "viên",
    "dose": "liều",
    "doses": "liều",
}
_FREQ_EN_VI = {
    "once daily": "một lần mỗi ngày",
    "twice daily": "hai lần mỗi ngày",
    "twice": "hai lần",
}
_NUMPHRASE_RE = re.compile(
    r"(?<!\w)(" + "|".join(NUMBER_WORDS_EN_VI) + r")\s+(" + "|".join(_UNIT_EN_VI) + r")(?!\w)",
    re.IGNORECASE,
)


def _number_phrase_terms(text):
    """Cum so-bang-chu + don vi co trong text -> {cum_en: cum_vi}."""
    out = {}
    for m in _NUMPHRASE_RE.finditer(text):
        n, u = m.group(1).lower(), m.group(2).lower()
        out[f"{n} {u}"] = f"{NUMBER_WORDS_EN_VI[n]} {_UNIT_EN_VI[u]}"
    low = text.lower()
    # "daily" sau tan suat/lieu (do that: "500 mg three times daily for
    # seven days" -> "500 mg ba lần trong bảy ngày" = MAT "moi ngay").
    if re.search(r"(?<!\w)(?:times|once|twice|mg|g|mcg|tablets?|capsules?)\s+daily(?!\w)", low):
        out["daily"] = "mỗi ngày"
    for k, v in _FREQ_EN_VI.items():
        if re.search(r"(?<!\w)" + k + r"(?!\w)", low):
            out[k] = v
    return out


# Placeholder bao ve cua translator/medical/logistics (moi tien to).
_SLOT_RE = re.compile(r"__(?:SD|SX|SY|SZ|SQ|SW|SV|SU)\s*\d+\s*__", re.IGNORECASE)
# So (ke ca thap phan, phan so, khoang) - giu nguyen 100%.
# Chu CJK (kana, han, hangul, nua do rong) KHONG tinh la "chu dinh lien" so:
# tieng Nhat/Trung viet "は500mgを", "12時間" khong co dau cach - \w thuan
# se bo sot so/ma dung sat chu CJK (do that ja: 0/4 so duoc kiem). Van
# ban Latin khong co ky tu CJK -> hanh vi giu nguyen nhu cu.
_CJK_CHARS = (
    "\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"
)
_WNC = f"[^\\W{_CJK_CHARS}]"  # ky tu chu KHONG phai CJK
_CODE_RE = re.compile(
    rf"(?<!{_WNC})(?<!\.)(?=[A-Za-z0-9.\-/]*\d)(?=[A-Za-z0-9.\-/]*[A-Za-z])"
    rf"[A-Za-z0-9]+(?:[.\-/][A-Za-z0-9]+)*(?!{_WNC})"
)
_NUM_RE = re.compile(rf"(?<!{_WNC})\d+(?:[.,:/]\d+)*(?!{_WNC})")
_CJK_RE = re.compile(f"[{_CJK_CHARS}]")
_CJK_SPACE_RE = re.compile(
    "(?<=[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]) +"
    "(?=[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef])"
)

_lock = threading.RLock()
_loaded = {}  # pair -> (Translator, SentencePieceProcessor)
# id(sp) -> token ">>id<<" bat buoc dau cau nguon (mo hinh OPUS-MT nhieu dich,
# vd eng-zho can >>cmn_Hans<<); "" = khong can.
_SRC_PREFIX = {}
_LOADED_MAX = 3
progress_hook = None  # GUI gan: f(pair:str "en→fr", got_bytes:int, total_bytes:int)


class OfflineUnavailableError(RuntimeError):
    """Khong dich offline duoc (thieu thu vien / thieu goi va khong tai duoc)."""


class OfflineDisabledError(OfflineUnavailableError):
    """G3a: che do "Chỉ dịch online" dang bat - khong dich offline."""


class OfflineQualityError(RuntimeError):
    """Ban dich offline KHONG DAT cong kiem tra chat luong (offline_quality):
    sai/mat so lieu, don vi, ma, lot ma che, rac (URL...), sai he chu...
    Khong bao gio tra ban dich do ve: translator coi day la loi provider ->
    thu provider khac; tat ca loi -> block giu trong hang doi dich lai
    (batch khong bao 100%). .problems = danh sach loi (tieng Viet)."""

    def __init__(self, msg, problems=None, output=None):
        super().__init__(msg)
        self.problems = list(problems or [])
        self.output = output


# ------------------------------------------------------------------ duong dan
def _bundle_dirs():
    dirs = []
    env = os.environ.get("SACHDICH_OFFLINE_MODELS")
    if env:
        dirs.append(env)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(os.path.join(meipass, MODELS_DIRNAME))
    # Chay tu source: thu muc offline_models canh repo (fetch script ghi vao day)
    dirs.append(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), MODELS_DIRNAME)
    )
    return dirs


def user_models_dir():
    """Thu muc goi tai them (ghi duoc) - canh settings.json."""
    return os.path.join(config.BASE_DIR, MODELS_DIRNAME)


def _search_dirs():
    out = []
    for d in _bundle_dirs() + [user_models_dir()]:
        if d and d not in out:
            out.append(d)
    return out


def argos_code(code):
    code = (code or "").strip()
    return _ARGOS_CODE.get(code, code.split("-")[0].lower())


def _has_vocab(model_dir):
    """CTranslate2 can co tu vung: shared_vocabulary.* HOAC ca source_ +
    target_vocabulary.*. config.json KHONG bat buoc - do that 2026-11-23:
    goi chinh thuc translate-ja_en-1_1.argosmodel (argos-net.com, 117.155.716
    byte) chi co model.bin + shared_vocabulary.txt, khong co config.json, van
    nap va dich duoc bang ctranslate2 4.9.1; doi config.json lam bo tai tu
    choi oan goi hop le roi roi sang nguon du phong 280 MB."""

    def has(stem):
        return any(
            os.path.isfile(os.path.join(model_dir, f"{stem}.{ext}")) for ext in ("json", "txt")
        )

    return has("shared_vocabulary") or (has("source_vocabulary") and has("target_vocabulary"))


# n6 D7 (realfix C): ky hieu y khoa ma mo hinh PHAI viet ra duoc. Do that N6:
# Tatoeba tc-big fr<->en thieu '<' '≤' '≥' '±' 'µ' trong tu vung -> ra
# "HbA1c . 7,0%". Kiem luc cai (< 1 s) + ghi vao metadata.json.
VOCAB_PROBE_SYMBOLS = ("<", ">", "≤", "≥", "±", "µ", "°", "%")


def _read_vocab(path):
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as f:
            return set(json.load(f))
    with open(path, encoding="utf-8") as f:
        return {ln.rstrip("\n") for ln in f if ln.strip("\n")}



def _spm_load(path):
    """Nap mo hinh sentencepiece TU BYTES (model_proto). Ban Windows cua sentencepiece
    mo file bang duong dan ANSI -> thu muc co dau ("Tải về", ten user tieng Viet...)
    bao NOT_FOUND va hong dich offline (CI wintest #1, test_h11). Doc file bang Python
    (Unicode day du) roi dua bytes - giong het noi dung, moi nen tang."""
    import sentencepiece

    with open(path, "rb") as fh:
        data = fh.read()
    return sentencepiece.SentencePieceProcessor(model_proto=data)


def vocab_symbol_gaps(model_root):
    """Ky hieu trong VOCAB_PROBE_SYMBOLS ma mo hinh KHONG doc/viet duoc
    (manh sentencepiece cua no nam ngoai tu vung CT2 = thanh <unk>).
    model_root: thu muc goi (co model/ + sentencepiece.model, kieu Argos/OPUS)
    hoac thu muc CT2 truc tiep (VinAI/M2M: sentencepiece.bpe.model). Tra
    {"source": [...], "target": [...]} ; None neu khong kiem duoc (thieu file)."""
    try:
        import sentencepiece  # noqa: F401 - chi kiem co goi (nap qua _spm_load)
    except Exception:  # noqa: BLE001
        return None

    ct2 = os.path.join(model_root, "model")
    if not os.path.isdir(ct2):
        ct2 = model_root

    def first(*names):
        for d in (model_root, ct2):
            for n in names:
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    return p
        return None

    src_spm = first("sentencepiece.model", "source.spm", "sentencepiece.bpe.model")
    tgt_spm = first("target.spm") or src_spm
    shared = first("shared_vocabulary.json", "shared_vocabulary.txt")
    src_v = shared or first("source_vocabulary.json", "source_vocabulary.txt")
    tgt_v = shared or first("target_vocabulary.json", "target_vocabulary.txt")
    if not (src_spm and src_v and tgt_v):
        return None
    try:
        vs, vt = _read_vocab(src_v), (_read_vocab(tgt_v) if tgt_v != src_v else None)
        vt = vs if vt is None else vt
        out = {}
        for side, spm_path, vocab in (("source", src_spm, vs), ("target", tgt_spm, vt)):
            sp = _spm_load(spm_path)
            gaps = []
            for sym in VOCAB_PROBE_SYMBOLS:
                # sentencepiece chuan hoa NFKC: µ (micro) -> μ (Hy Lap)
                forms = {sym, unicodedata.normalize("NFKC", sym)}
                pieces = sp.encode(f"7 {sym} 8", out_type=str)
                hit = [p for p in pieces if any(f in p for f in forms)]
                if not hit or any(p not in vocab for p in hit):
                    gaps.append(sym)
            out[side] = gaps
        return out
    except Exception as exc:  # noqa: BLE001 - kiem tra phu, khong lam hong cai dat
        _log("WARNING", f"E-MT-VOCAB: khong kiem duoc tu vung ky hieu: {exc!r}")
        return None


def record_symbol_gaps(pkg_dir):
    """Kiem + ghi 'symbol_gaps' vao metadata.json cua goi; log canh bao khi
    thieu. Cong kiem tra offline_quality (symbol_problems) van chan moi ban
    dich mat ky hieu - day la canh bao som + du lieu cho giao dien."""
    gaps = vocab_symbol_gaps(pkg_dir)
    if gaps is None:
        return None
    meta_p = os.path.join(pkg_dir, "metadata.json")
    try:
        meta = {}
        if os.path.isfile(meta_p):
            with open(meta_p, encoding="utf-8") as f:
                meta = json.load(f) or {}
        meta["symbol_gaps"] = gaps
        with open(meta_p, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        pass
    missing = sorted(set(gaps.get("source", [])) | set(gaps.get("target", [])))
    if missing:
        _log(
            "WARNING",
            "E-MT-VOCAB: mo hinh "
            + os.path.basename(pkg_dir)
            + " thieu ky hieu trong tu vung: "
            + " ".join(missing)
            + " - cau co ky hieu nay se bi cong kiem tra chan va dich bang duong khac",
        )
    return gaps


def _valid_model_dir(path):
    try:
        mb = os.path.join(path, "model", "model.bin")
        return (
            os.path.isfile(mb)
            and os.path.getsize(mb) >= _MIN_MODEL_BIN_BYTES
            and os.path.isfile(os.path.join(path, "sentencepiece.model"))
            and _has_vocab(os.path.join(path, "model"))
        )
    except OSError:
        return False


def find_model(src, dst):
    """Duong dan thu muc mo hinh src->dst da co tren may, hoac None."""
    pair = f"{argos_code(src)}_{argos_code(dst)}"
    for d in _search_dirs():
        p = os.path.join(d, pair)
        if _valid_model_dir(p):
            return p
    return None


def installed_pairs():
    pairs = set()
    for d in _search_dirs():
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            if re.fullmatch(r"[a-z]{2,3}_[a-z]{2,3}", n) and _valid_model_dir(os.path.join(d, n)):
                pairs.add(n)
    return sorted(pairs)


def libraries_available():
    import importlib.util

    return (
        importlib.util.find_spec("ctranslate2") is not None
        and importlib.util.find_spec("sentencepiece") is not None
    )


def route(src, dst, allow_download=False, index=None):
    """Danh sach chang dich [(a,b), ...] (1 chang truc tiep / 2 chang qua
    tieng Anh). Chi tra cac chang da co tren may, hoac (allow_download)
    co trong chi muc de tai. Khong co duong -> []."""
    s, d = argos_code(src), argos_code(dst)
    if s == d:
        return []
    have = set(installed_pairs())
    # N5: VinAI en<->vi tai rieng (khong con goi Argos en_vi/vi_en dong goi) -
    # chang co VinAI da cai la chang DICH DUOC du thieu goi Argos cung cap.
    have |= {k for k in VINAI_DIRS if find_vinai(*k.split("_"))}
    avail = set(have)
    if allow_download:
        avail |= {f"{p['from_code']}_{p['to_code']}" for p in (index or [])}
        avail |= set(OPUS_MT_FALLBACK)
    if f"{s}_{d}" in avail:
        return [(s, d)]
    if s != "en" and d != "en" and f"{s}_en" in avail and f"en_{d}" in avail:
        return [(s, "en"), ("en", d)]
    return []


def is_available(src=None, dst=None):
    """Co dich offline duoc khong (thu vien + it nhat 1 goi / dung cap)."""
    if not libraries_available():
        return False
    if src is None or dst is None or src == "auto":
        return bool(installed_pairs()) or any(
            find_vinai(*k.split("_")) for k in VINAI_DIRS
        ) or bool(find_m2m())
    if bool(route(src, dst)):
        return True
    s, d = argos_code(src), argos_code(dst)
    return s in M2M_LANGS and d in M2M_LANGS and s != d and bool(find_m2m())


# ------------------------------------------------------------------ tai goi (mien phi, 1 lan)
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _notify(pair, got, total):
    hook = progress_hook
    if hook:
        try:
            hook(pair, got, total)
        except Exception:
            pass


def load_index(max_age=86400, timeout=30):
    """Chi muc goi Argos chinh thuc (cache 1 ngay canh goi tai ve)."""
    cache = os.path.join(user_models_dir(), "index.json")
    try:
        if os.path.isfile(cache) and time.time() - os.path.getmtime(cache) < max_age:
            with open(cache, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    import requests

    r = requests.get(PACKAGE_INDEX_URL, timeout=timeout, headers={"User-Agent": user_agent()})
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        raise OfflineUnavailableError("Chỉ mục gói dịch offline không đúng định dạng")
    os.makedirs(user_models_dir(), exist_ok=True)
    tmp = cache + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, cache)
    return data


def extract_package(archive, dest_root, expect_from=None, expect_to=None):
    """Kiem tra + giai nen 1 file .argosmodel vao dest_root/<from>_<to>.
    Chi giai nen file trong _KEEP_FILES (khong stanza/*.pt), chong
    duong dan '..', kiem tra metadata khop cap mong doi. Tra duong dan."""
    if not zipfile.is_zipfile(archive):
        raise OfflineUnavailableError("Gói tải về không phải file ZIP hợp lệ")
    with zipfile.ZipFile(archive) as z:
        bad = z.testzip()
        if bad:
            raise OfflineUnavailableError(f"Gói tải về bị hỏng (CRC sai ở {bad})")
        names = z.namelist()
        meta_name = next(
            (n for n in names if n.count("/") == 1 and n.endswith("/metadata.json")), None
        )
        if not meta_name:
            raise OfflineUnavailableError("Gói tải về thiếu metadata.json")
        root = meta_name.split("/")[0] + "/"
        meta = json.loads(z.read(meta_name).decode("utf-8"))
        fc, tc = meta.get("from_code"), meta.get("to_code")
        if (expect_from and fc != expect_from) or (expect_to and tc != expect_to):
            raise OfflineUnavailableError(f"Gói tải về sai cặp ngôn ngữ ({fc}->{tc})")
        pair = f"{fc}_{tc}"
        if not re.fullmatch(r"[a-z]{2,3}_[a-z]{2,3}", pair):
            raise OfflineUnavailableError("Gói tải về có mã ngôn ngữ lạ")
        os.makedirs(dest_root, exist_ok=True)
        staging = tempfile.mkdtemp(prefix=f".{pair}-", dir=dest_root)
        try:
            for n in names:
                rel = n[len(root) :] if n.startswith(root) else None
                if not rel or rel not in _KEEP_FILES:
                    continue
                out = os.path.join(staging, *rel.split("/"))
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(n) as fi, open(out, "wb") as fo:
                    shutil.copyfileobj(fi, fo)
            if not _valid_model_dir(staging):
                raise OfflineUnavailableError("Gói tải về thiếu file mô hình")
            record_symbol_gaps(staging)  # n6 D7: canh bao som tu vung thieu ky hieu
            final = os.path.join(dest_root, pair)
            if os.path.isdir(final):
                shutil.rmtree(final, ignore_errors=True)
            os.replace(staging, final)
            return final
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise


# Nguon tai (thu lan luot, loi BAT KY loai nao -> nguon ke tiep):
#   1. link HTTPS chinh thuc trong chi muc Argos (argos-net.com)
#   2. cong IPFS cong cong cho link ipfs://<CID> (chi muc co cho 1 so goi)
#   3. ban goc OPUS-MT cua Dai hoc Helsinki (object.pouta.csc.fi) - tu
#      chuyen sang CTranslate2 int8 ngay tren may (chi cac cap da kiem
#      chung SHA-256 + kich thuoc, xem OPUS_MT_FALLBACK).
# Do that 2026-11-22 tu may thu (sandbox): argos-net.com, ipfs.io,
# dweb.link, trustless-gateway.link tra 403 (Cloudflare chan may chu
# trung tam du lieu); 4everland.io + ipfs.filebase.io 504; cloudflare-
# ipfs.com da ngung (tra rong). object.pouta.csc.fi tai duoc 2/2 goi.
IPFS_GATEWAYS = (
    "https://ipfs.io/ipfs/",
    "https://dweb.link/ipfs/",
    "https://4everland.io/ipfs/",
    "https://ipfs.filebase.io/ipfs/",
)
DOWNLOAD_CONNECT_TIMEOUT = 20
DOWNLOAD_READ_TIMEOUT = 90

# Kich thuoc + SHA-256 da do that (file goi chinh thuc). Goi khong co o
# day: chi muc Argos KHONG cong bo SHA -> kiem kich thuoc theo
# Content-Length + CRC tung file trong ZIP + metadata dung cap + du file.
KNOWN_SIZES = {
    "translate-en_vi-1_9.argosmodel": 67770159,
    "translate-vi_en-1_9.argosmodel": 65895840,
}

# Ban goc OPUS-MT (Marian) - nguon du phong hop phap thu 2. Do that
# 2026-11-22: tai tu object.pouta.csc.fi, sha256sum + kich thuoc ghi
# duoi. Giay phep: OPUS-MT CC-BY 4.0 (the Hugging Face ghi Apache-2.0)
# - ca hai tuong thich AGPL-3.0, can ghi cong.
OPUS_MT_FALLBACK = {
    "ja_en": {
        "url": "https://object.pouta.csc.fi/OPUS-MT-models/ja-en/opus-2019-12-18.zip",
        "sha256": "64cba8697989961ff02bda5834b978345f72635b172f03b55eb4b9464004ced9",
        "size": 280569863,
        "name": "OPUS-MT ja-en opus-2019-12-18 (Helsinki-NLP)",
    },
    "en_ja": {
        "url": "https://object.pouta.csc.fi/Tatoeba-MT-models/eng-jpn/opus+bt-2021-04-10.zip",
        "sha256": "469b1ff7ba84b74dfb11781e6930f9b3a8146d021a53cb7789bf5a9cc63f8a3f",
        "size": 289139945,
        "name": "Tatoeba-MT eng-jpn opus+bt-2021-04-10 (Helsinki-NLP)",
    },
    # Cac cap duoi: tai + sha256sum that 2026-11-22 (object.pouta.csc.fi).
    # "src_prefix": mo hinh NHIEU dich -> bat buoc token >>id<< dau cau nguon
    # (README Helsinki), ghi vao metadata.json khi cai, _load doc lai.
    "zh_en": {
        "url": "https://object.pouta.csc.fi/Tatoeba-MT-models/zho-eng/opus-2020-07-17.zip",
        "sha256": "9749101f963f552a270ff4de0c8b69c88f51c358d6b4cc87760aff2cffcf4067",
        "size": 288654138,
        "name": "Tatoeba-MT zho-eng opus-2020-07-17 (Helsinki-NLP)",
    },
    "en_zh": {
        "url": "https://object.pouta.csc.fi/Tatoeba-MT-models/eng-zho/opus-2020-07-17.zip",
        "sha256": "ab90e5583fa3ec46d8c5c50f106cbd65221978cd052c7e2059981439325ae24b",
        "size": 288947487,
        "name": "Tatoeba-MT eng-zho opus-2020-07-17 (Helsinki-NLP)",
        "src_prefix": ">>cmn_Hans<<",
    },
    # kor-eng: chon transformer-big (do that 2026-11-22: giu "ICD-10 I10" va
    # dich dung "500 mg ba lan/ngay trong 7 ngay"; ban co so opus-2020-06-17
    # lam MAT "(ICD-10 I10)" va dich sai lieu). Tu vung sepvoc -> xem
    # _plain_vocabs_to_yml.
    "ko_en": {
        "url": "https://object.pouta.csc.fi/Tatoeba-MT-models/kor-eng/"
        "opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip",
        "sha256": "9132ed606b6964656520931d96a4a6afc7ddc7d55ca5438e1d403db0c05492ef",
        "size": 776542556,
        "name": "Tatoeba-MT kor-eng opusTCv20210807-sepvoc transformer-big 2022-07-28 (Helsinki-NLP)",
    },
    # eng-kor: ban duy nhat Helsinki co (transformer-big, tu vung tach rieng
    # .src.vocab/.trg.vocab dang text -> _plain_vocabs_to_yml chuyen truoc khi
    # convert). 1 dich (kor) -> khong can token >>id<<.
    "en_ko": {
        "url": "https://object.pouta.csc.fi/Tatoeba-MT-models/eng-kor/"
        "opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip",
        "sha256": "41f771fa28e864428dd7589992867b2b6dfa402f1191670e818e019dddfceef7",
        "size": 776413094,
        "name": "Tatoeba-MT eng-kor opusTCv20210807-sepvoc transformer-big 2022-07-28 (Helsinki-NLP)",
    },
    # fr<->en: chon ban CO SO (~278 MB) thay vi transformer-big (~857 MB):
    # do that 2026-11-22 ban co so dich dung tron 4/4 cau y khoa en->fr va
    # fr->en (chi doi "CIM-10"->"IMC-10"), big chi hon ~1.6-2.7 BLEU cong bo
    # nhung tai gap 3 va dich cham hon tren CPU.
    "fr_en": {
        "url": "https://object.pouta.csc.fi/OPUS-MT-models/fr-en/opus-2020-02-26.zip",
        "sha256": "9bfe937fd2bf1467b6a31ab1730870d4057bd171bd2c5d8083af5528cadbe770",
        "size": 278208212,
        "name": "OPUS-MT fr-en opus-2020-02-26 (Helsinki-NLP)",
    },
    "en_fr": {
        "url": "https://object.pouta.csc.fi/OPUS-MT-models/en-fr/opus-2020-02-26.zip",
        "sha256": "fd2431cea589bf136f11a7428f6f84ba960ce42c3e3f5009deef9e10a766d395",
        "size": 278391154,
        "name": "OPUS-MT en-fr opus-2020-02-26 (Helsinki-NLP)",
    },
}
MAX_OPUS_ZIP_BYTES = 800 * 1024 * 1024

# ------------------------------------------------------------------ M2M100 1.2B (tuy chon)
# Mo hinh "chat luong cao" M2M100 1.2B (Meta AI / fairseq, giay phep MIT),
# ban CTranslate2 int8 cua jncraton tren Hugging Face, GHIM commit + SHA-256
# tung file (kiem that 2026-11-22: sha khop LFS oid). KHONG dong goi trong
# exe (1,25 GB) - nguoi dung bam tai 1 lan trong Cai dat. 1 mo hinh dung
# chung moi cap; dich TRUC TIEP (khong vong qua tieng Anh); token ngon ngu
# nguon __xx__ dau cau + token dich __yy__ ep lam token sinh dau tien.
# Chi can ctranslate2 + sentencepiece (khong torch/transformers).
M2M_DIRNAME = "m2m100_1.2b"
M2M_NAME = "M2M100 1.2B (Meta AI, MIT)"
M2M_BASE_URL = (
    "https://huggingface.co/jncraton/m2m100_1.2B-ct2-int8/resolve/"
    "e50078df6be13a88592b70ea42f4d74c2082e448/"
)
M2M_FILES = {  # ten file: (kich thuoc byte, sha256)
    "config.json": (189, "4244772990e30069563e3ddfb4ad6dc95bdfd2ac3de667ea8858c9b0a8433fa8"),
    "shared_vocabulary.json": (
        2796509,
        "7eb5d0ff184c6095c7c10f9911c0aea492250abd12854f9c3d787c64b1c6397e",
    ),
    "sentencepiece.bpe.model": (
        2423393,
        "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a",
    ),
    "README.md": (4603, "f4358f5d8ce691958a36ea897b7360c6ec8039dc5c275331d6953a2a8338d30f"),
    "model.bin": (
        1249655149,
        "c97df052a558895317312470e1ff7cb8eae5416f7ae16214a2983c6853dd3ce5",
    ),
}
M2M_TOTAL_BYTES = sum(v[0] for v in M2M_FILES.values())
# Ngon ngu da DO THAT voi M2M100 (bai y khoa). Ngon ngu khac khong dung M2M.
M2M_LANGS = frozenset({"en", "vi", "fr", "ja", "zh", "ko"})
# Cap ma M2M100 dich TRUOC (do that tot hon duong cu - xem
# SachDichPro-m2m100-report.md). Cap khac trong M2M_LANGS: M2M chi la lan
# thu THEM khi duong cu khong dat cong kiem tra. Moi ban dich M2M deu qua
# offline_quality.validate - khong dat thi KHONG BAO GIO duoc dung.
M2M_FIRST = frozenset({"vi_en", "en_vi", "fr_vi", "vi_fr", "ja_vi", "ko_vi"})
# Chang trong duong vong qua tieng Anh dung M2M thay goi Argos (vd vi->en->ja:
# chang vi->en la diem nghen cua moi huong tu tieng Viet).
M2M_HOP_PREFERRED = frozenset({"vi_en"})
M2M_BEAM = 4
M2M_MAX_DECODING_LENGTH = 256
M2M_REPETITION_PENALTY = 1.1
_m2m_cache = {}  # "m": (path, Translator, SentencePieceProcessor)

# ------------------------------------------------------------------ VinAI Translate v2 (en<->vi)
# fix45/heavy (user 2026-11-24 10:27: "tap trung vao chat luong, nang khong
# thanh van de"): VinAI Translate v2 (VinAI Research, mBART-50, giay phep
# AGPL-3.0 = cung giay phep SachDich Pro) - mo hinh chuyen Anh<->Viet tot
# nhat ma mien phi/khong khoa. Chuyen sang CTranslate2 int8 (khong torch luc
# chay). N5: TAI KHI CAN qua app/model_store.py (khong dong goi). Do that tren bo song song y
# khoa: xem ~/workspace/v166-gate/fix45/heavy/REPORT.md. Moi ban dich VinAI
# van qua offline_quality.validate + dich nguoc nhu moi duong khac.
VINAI_DIRS = {"en_vi": "vinai_en_vi", "vi_en": "vinai_vi_en"}
VINAI_NAME = "VinAI Translate v2 (VinAI Research, AGPL-3.0)"
VINAI_LANG = {"en": "en_XX", "vi": "vi_VN"}
VINAI_BEAM = 5
VINAI_MAX_DECODING_LENGTH = 512
# Do that (raw/mt_app.jsonl app_vinai_rp): phat lap 1.1 lam ROT 3 doan vi->en/
# vi->fr (bo mat "3 lan/ngay"...) -> KHONG phat lap (1.0); chi tran do dai.
VINAI_REPETITION_PENALTY = 1.0
VINAI_FILES = ("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model")
_vinai_cache = {}  # pair: (Translator, _VinaiSP)
# Cap di vong qua tieng Anh co chang VinAI: thu duong vong TRUOC M2M (do that fr<->vi).
VINAI_PIVOT_FIRST = frozenset({"fr_vi", "vi_fr"})

_OPUS_KEEP_RE = re.compile(
    r"(?:decoder\.yml|.+\.npz|.+\.yml|.+\.vocab|source\.spm|target\.spm|README\.md|LICENSE.*)"
)


def user_agent():
    """User-Agent THAT (khong gia trinh duyet) - may chu biet ai dang tai."""
    return f"SachDichPro/{getattr(config, 'VERSION', '0')} (+offline model download)"


class DownloadSourceError(OfflineUnavailableError):
    """1 nguon tai that bai (da thu nguon ke tiep)."""


def _log(level, msg):
    try:
        from .error_codes import log_event

        log_event(level, "E-OFFLINE-DL", msg)
    except Exception:
        pass


class DownloadCancelled(OfflineUnavailableError):
    """Nguoi dung bam Huy - file .part duoc GIU de lan sau tai tiep."""


def _fetch(
    url,
    dest,
    pair,
    expect_size=None,
    expect_sha=None,
    timeout=None,
    max_bytes=None,
    notify=None,
    cancel=None,
):
    """Tai 1 file ve `dest` (ghi .part, tiep tuc neu dut, doi ten nguyen
    tu khi DA KIEM: kich thuoc + SHA-256 neu biet). Loi -> DownloadSourceError."""
    import requests

    max_bytes = max_bytes or MAX_PACKAGE_BYTES
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    if expect_size and have > expect_size:
        os.remove(part)
        have = 0
    headers = {"User-Agent": user_agent()}
    if have:
        headers["Range"] = f"bytes={have}-"
    to = timeout if timeout is not None else (DOWNLOAD_CONNECT_TIMEOUT, DOWNLOAD_READ_TIMEOUT)
    try:
        with requests.get(url, stream=True, timeout=to, headers=headers) as r:
            code = getattr(r, "status_code", 200)
            if code in (403, 429) or code >= 400:
                raise DownloadSourceError(f"HTTP {code}")
            if have and code != 206:
                have = 0  # may chu khong ho tro tai tiep -> tai lai tu dau
            clen = int(r.headers.get("Content-Length") or 0)
            total = have + clen if clen else (expect_size or 0)
            if expect_size and clen and total != expect_size:
                raise DownloadSourceError(f"kích thước {total} khác {expect_size} byte")
            if total > max_bytes:
                raise DownloadSourceError("gói quá lớn bất thường")
            got = have
            with open(part, "ab" if have else "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    if cancel is not None and cancel.is_set():
                        raise DownloadCancelled("đã hủy tải (giữ phần đã tải để tải tiếp)")
                    if not chunk:
                        continue
                    got += len(chunk)
                    if got > max_bytes:
                        raise DownloadSourceError("gói quá lớn bất thường")
                    f.write(chunk)
                    if total and got < total:
                        (notify or _notify)(pair, got, total)
    except (DownloadSourceError, DownloadCancelled):
        raise
    except Exception as e:  # mang, timeout, SSL...
        raise DownloadSourceError(f"{type(e).__name__}: {str(e)[:120]}") from e
    size = os.path.getsize(part)
    if (expect_size and size != expect_size) or (clen and not expect_size and size != total):
        # File thieu/thua: giu .part neu thieu (lan sau tai tiep), xoa neu thua.
        if expect_size and size > expect_size:
            os.remove(part)
        raise DownloadSourceError(f"tải chưa đủ ({size} byte)")
    if expect_sha and _sha256(part) != expect_sha:
        os.remove(part)  # sai noi dung -> khong bao gio tai tiep tu file nay
        raise DownloadSourceError("sai mã kiểm tra SHA-256")
    os.replace(part, dest)
    return size


def _package_sources(pkg):
    """[(nhan, url)] theo thu tu uu tien cho 1 goi trong chi muc."""
    out = []
    links = [str(u) for u in pkg.get("links", [])]
    for u in links:
        if u.startswith("https://"):
            out.append(("chính thức", u))
    for u in links:
        if u.startswith("ipfs://"):
            cid = u[len("ipfs://") :].strip("/")
            if re.fullmatch(r"[A-Za-z0-9]{40,100}", cid):
                for g in IPFS_GATEWAYS:
                    out.append(("IPFS " + g.split("/")[2], g + cid))
    return out


def _plain_vocabs_to_yml(src_dir):
    """Mo hinh OPUS-MT 'sepvoc' (vd eng-kor 2022) dung tu vung dang TEXT
    (1 token/dong, file .vocab) - trinh chuyen doi CTranslate2 chi doc dang
    YAML 'token: so'. Chuyen .vocab -> .vocab.yml (token trong nhay don,
    ' nhan doi) va sua decoder.yml tro sang file moi. Khong chay gi tu goi."""
    dec = os.path.join(src_dir, "decoder.yml")
    with open(dec, encoding="utf-8") as f:
        lines = f.read().splitlines()
    changed = False
    out = []
    for line in lines:
        m = re.fullmatch(r"(\s*-\s*)(\S+\.vocab)\s*", line)
        if m and os.path.isfile(os.path.join(src_dir, os.path.basename(m.group(2)))):
            name = os.path.basename(m.group(2))
            ymlname = name + ".yml"
            with (
                open(os.path.join(src_dir, name), encoding="utf-8") as fi,
                open(os.path.join(src_dir, ymlname), "w", encoding="utf-8") as fo,
            ):
                idx = 0
                for tok in fi:
                    tok = tok.rstrip("\n\r")
                    if not tok:
                        continue
                    fo.write("'" + tok.replace("'", "''") + "': " + str(idx) + "\n")
                    idx += 1
            if idx < 100:
                raise OfflineUnavailableError(f"Tu vung OPUS-MT {name} qua ngan ({idx} token)")
            out.append(m.group(1) + ymlname)
            changed = True
        else:
            out.append(line)
    if changed:
        with open(dec, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    return changed


def install_opus_mt(archive, dest_root, from_code, to_code):
    """Cai ban goc OPUS-MT (Marian .npz): giai nen CHI file can (yml/npz/
    spm, khong duong dan con), chuyen sang CTranslate2 int8 bang
    ctranslate2.converters.OpusMTConverter (chi can numpy + PyYAML, khong
    torch), dat source.spm thanh sentencepiece.model. Tra duong dan."""
    if not zipfile.is_zipfile(archive):
        raise OfflineUnavailableError("Gói OPUS-MT tải về không phải file ZIP hợp lệ")
    pair = f"{from_code}_{to_code}"
    os.makedirs(dest_root, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=f".{pair}-opus-", dir=dest_root)
    try:
        src_dir = os.path.join(staging, "src")
        os.makedirs(src_dir)
        with zipfile.ZipFile(archive) as z:
            bad = z.testzip()
            if bad:
                raise OfflineUnavailableError(f"Gói OPUS-MT bị hỏng (CRC sai ở {bad})")
            for info in z.infolist():
                base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                if info.is_dir() or not _OPUS_KEEP_RE.fullmatch(base):
                    continue
                with z.open(info) as fi, open(os.path.join(src_dir, base), "wb") as fo:
                    shutil.copyfileobj(fi, fo)
        for need in ("decoder.yml", "source.spm", "target.spm"):
            if not os.path.isfile(os.path.join(src_dir, need)):
                raise OfflineUnavailableError(f"Gói OPUS-MT thiếu {need}")
        _plain_vocabs_to_yml(src_dir)
        from ctranslate2.converters import OpusMTConverter

        out = os.path.join(staging, "pkg")
        OpusMTConverter(src_dir).convert(os.path.join(out, "model"), quantization="int8")
        shutil.copyfile(
            os.path.join(src_dir, "source.spm"), os.path.join(out, "sentencepiece.model")
        )
        shutil.copyfile(os.path.join(src_dir, "target.spm"), os.path.join(out, "target.spm"))
        for extra in ("README.md", "LICENSE"):
            if os.path.isfile(os.path.join(src_dir, extra)):
                shutil.copyfile(os.path.join(src_dir, extra), os.path.join(out, extra))
        with open(os.path.join(out, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "from_code": from_code,
                    "to_code": to_code,
                    "source": "OPUS-MT (University of Helsinki)",
                    "license": "CC-BY 4.0",
                    "src_prefix": (OPUS_MT_FALLBACK.get(pair) or {}).get("src_prefix", ""),
                },
                f,
            )
        if not _valid_model_dir(out):
            raise OfflineUnavailableError("Chuyển đổi OPUS-MT không ra mô hình hợp lệ")
        record_symbol_gaps(out)  # n6 D7: tc-big thieu '<' -> canh bao + ghi metadata
        final = os.path.join(dest_root, pair)
        if os.path.isdir(final):
            shutil.rmtree(final, ignore_errors=True)
        os.replace(out, final)
        return final
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def download_pair(from_code, to_code, index=None, timeout=None, notify=None, cancel=None):
    """Tai MIEN PHI 1 cap tu NHIEU nguon (chinh thuc -> IPFS -> OPUS-MT
    Helsinki), tu chuyen nguon ke tiep khi gap BAT KY loi nao (403, 429,
    timeout, sai kich thuoc/SHA, ZIP hong). Moi nguon deu kiem tra truoc
    khi cai. Tat ca nguon loi -> OfflineUnavailableError ghi ro da thu gi
    va nguoi dung can lam gi (ma i18n: offline_dl_all_failed)."""
    try:
        index = index if index is not None else load_index()
    except Exception as e:  # chi muc khong tai duoc -> van con nguon OPUS-MT
        _log("WARNING", f"Không tải được chỉ mục gói offline: {str(e)[:120]}")
        index = []
    key = f"{from_code}_{to_code}"
    pkg = next(
        (p for p in index if p.get("from_code") == from_code and p.get("to_code") == to_code), None
    )
    opus = OPUS_MT_FALLBACK.get(key)
    if pkg is None and opus is None:
        raise OfflineUnavailableError(f"Chưa có gói dịch offline {from_code}->{to_code}")
    sources = _package_sources(pkg) if pkg else []
    if not sources and opus is None:
        raise OfflineUnavailableError(f"Gói {from_code}->{to_code} không có link HTTPS")
    official = next((u for lbl, u in sources if lbl == "chính thức"), None)
    fname = official.rsplit("/", 1)[-1] if official else f"translate-{key}.argosmodel"
    dest_root = user_models_dir()
    os.makedirs(dest_root, exist_ok=True)
    pair = f"{from_code}→{to_code}"
    tried = []
    _notify(pair, 0, 0)
    for label, url in sources:
        # Moi nguon 1 file tam rieng (tai tiep chi trong cung nguon).
        tag = hashlib.sha1(url.encode()).hexdigest()[:8]
        arch = os.path.join(dest_root, f"{fname}.{tag}")
        try:
            to = timeout
            if to is None and label.startswith("IPFS"):
                to = (15, 45)  # cong IPFS khong co noi dung -> treo lau, bo som
            size = _fetch(
                url,
                arch,
                pair,
                expect_size=KNOWN_SIZES.get(fname),
                expect_sha=KNOWN_SHA256.get(fname),
                timeout=to,
                notify=notify,
                cancel=cancel,
            )
            path = extract_package(arch, dest_root, from_code, to_code)
            _notify(pair, max(size, 1), max(size, 1))
            _log("INFO", f"Đã cài gói offline {pair} từ nguồn {label}")
            return path
        except DownloadCancelled:
            raise
        except Exception as e:
            tried.append(f"{label}: {str(e)[:100]}")
            _log(
                "WARNING",
                f"Tải gói offline {pair} từ {label} lỗi: {str(e)[:150]} - thử nguồn kế tiếp",
            )
        finally:
            try:
                os.remove(arch)
            except OSError:
                pass
    if opus:
        arch = os.path.join(dest_root, opus["url"].rsplit("/", 1)[-1])
        try:
            size = _fetch(
                opus["url"],
                arch,
                pair,
                expect_size=opus["size"],
                expect_sha=opus["sha256"],
                timeout=timeout,
                max_bytes=MAX_OPUS_ZIP_BYTES,
                notify=notify,
                cancel=cancel,
            )
            path = install_opus_mt(arch, dest_root, from_code, to_code)
            _notify(pair, max(size, 1), max(size, 1))
            _log("INFO", f"Đã cài gói offline {pair} từ {opus['name']}")
            return path
        except DownloadCancelled:
            raise
        except Exception as e:
            tried.append(f"OPUS-MT Helsinki: {str(e)[:100]}")
            _log("WARNING", f"Tải gói offline {pair} từ OPUS-MT lỗi: {str(e)[:150]}")
        finally:
            try:
                os.remove(arch)
            except OSError:
                pass
    _notify(pair, -1, len(tried))  # GUI: thong bao ro 3 ngon ngu
    err = OfflineUnavailableError(
        f"Tải gói dịch offline {from_code}->{to_code} lỗi ở cả {len(tried)} nguồn "
        f"({'; '.join(tried)[:400]}). Kiểm tra kết nối mạng rồi bấm dịch lại - "
        f"ứng dụng sẽ tự tải tiếp; các cặp đã có vẫn dịch offline bình thường."
    )
    err.i18n_key = "offline_dl_all_failed"
    err.i18n_kw = {"pair": pair, "n": len(tried)}
    err.tried = list(tried)  # tung nguon + ly do (CI phan loai mang vs toan ven)
    raise err


def find_m2m():
    """Thu muc mo hinh M2M100 1.2B da cai DU va DUNG kich thuoc, hoac None."""
    for d in _search_dirs():
        p = os.path.join(d, M2M_DIRNAME)
        try:
            if all(
                os.path.isfile(os.path.join(p, n)) and os.path.getsize(os.path.join(p, n)) == sz
                for n, (sz, _sha) in M2M_FILES.items()
                if n != "README.md"
            ):
                return p
        except OSError:
            continue
    return None


def m2m_available():
    return bool(find_m2m()) and libraries_available()


def find_vinai(a, b):
    """Thu muc mo hinh VinAI Translate v2 cho cap a->b (da dong goi/cai DU), hoac None."""
    name = VINAI_DIRS.get(f"{argos_code(a)}_{argos_code(b)}")
    if not name:
        return None
    for d in _search_dirs():
        p = os.path.join(d, name)
        try:
            if all(os.path.isfile(os.path.join(p, n)) for n in VINAI_FILES):
                return p
        except OSError:
            continue
    return None


def vinai_available(a, b):
    return bool(find_vinai(a, b)) and libraries_available()


def download_m2m(timeout=None):
    """Tai MIEN PHI 1 lan mo hinh M2M100 1.2B (~1,25 GB) tu Hugging Face
    (commit ghim). Moi file: HTTPS, User-Agent that, tai tiep khi dut (giu
    .part trong thu muc tam), kiem kich thuoc + SHA-256, CHI cai (doi ten
    nguyen tu) khi DU file deu dat. Loi -> OfflineUnavailableError co ma
    i18n offline_m2m_dl_failed; KHONG lam hong mo hinh/cap da co."""
    have = find_m2m()
    if have:
        return have
    dest_root = user_models_dir()
    os.makedirs(dest_root, exist_ok=True)
    staging = os.path.join(dest_root, f".{M2M_DIRNAME}-download")
    os.makedirs(staging, exist_ok=True)
    label = "M2M100 1.2B"
    done = 0
    _notify(label, 0, M2M_TOTAL_BYTES)
    try:
        # File nho truoc (loi mang lo ra som), model.bin cuoi.
        for name in sorted(M2M_FILES, key=lambda n: M2M_FILES[n][0]):
            size, sha = M2M_FILES[name]
            dest = os.path.join(staging, name)
            if not (
                os.path.isfile(dest) and os.path.getsize(dest) == size and _sha256(dest) == sha
            ):
                base = done

                def _prog(_pair, got, total, _base=base):
                    if got >= 0 and total > 0:
                        _notify(label, _base + got, M2M_TOTAL_BYTES)

                _fetch_m2m_file(M2M_BASE_URL + name, dest, size, sha, timeout, _prog)
            done += size
            _notify(label, min(done, M2M_TOTAL_BYTES - 1), M2M_TOTAL_BYTES)
        final = os.path.join(dest_root, M2M_DIRNAME)
        if os.path.isdir(final):
            shutil.rmtree(final, ignore_errors=True)
        os.replace(staging, final)
        with open(os.path.join(final, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "engine": "m2m100",
                    "source": M2M_BASE_URL,
                    "license": "MIT",
                    "name": M2M_NAME,
                },
                f,
            )
    except Exception as e:
        _log("WARNING", f"Tải mô hình M2M100 lỗi: {str(e)[:200]}")
        err = OfflineUnavailableError(
            f"Chưa tải được mô hình dịch offline chất lượng cao M2M100 ({str(e)[:160]}). "
            "Kiểm tra kết nối mạng rồi bấm tải lại - ứng dụng tải tiếp từ chỗ dừng; "
            "dịch offline bằng các gói đã có vẫn chạy bình thường."
        )
        err.i18n_key = "offline_m2m_dl_failed"
        err.i18n_kw = {"err": str(e)[:160]}
        raise err from e
    _log("INFO", "Đã cài mô hình offline M2M100 1.2B")
    unload_all()
    return final


def _fetch_m2m_file(url, dest, size, sha, timeout, prog):
    """_fetch voi han muc kich thuoc dung bang file + tien do cong don."""
    _fetch(
        url,
        dest,
        "M2M100",
        expect_size=size,
        expect_sha=sha,
        timeout=timeout,
        max_bytes=size + 1024,
        notify=prog,
    )


def ensure_route(src, dst, allow_download=True):
    """Duong dich offline src->dst; thieu goi thi tu tai (mien phi)."""
    r = route(src, dst)
    if r:
        return r
    if not allow_download:
        raise OfflineUnavailableError(
            f"Chưa có gói dịch offline {argos_code(src)}->{argos_code(dst)} trên máy"
        )
    try:
        index = load_index()
    except Exception as e:  # khong co chi muc -> van con nguon OPUS-MT
        _log("WARNING", f"Không tải được chỉ mục gói offline: {str(e)[:120]}")
        index = []
    r = route(src, dst, allow_download=True, index=index)
    if not r:
        raise OfflineUnavailableError(
            f"Không có gói dịch offline cho {argos_code(src)}->{argos_code(dst)}"
        )
    for a, b in r:
        if not find_model(a, b) and not find_vinai(a, b):
            download_pair(a, b, index=index)
    return r


# ------------------------------------------------------------------ nap mo hinh
def _cgroup_cpu_limit():
    """Han muc CPU cua container (Linux cgroup v2 cpu.max), hoac None.
    (PERF: nay nam o perf_policy - giu ten cu cho ma/test cu.)"""
    from . import perf_policy

    return perf_policy.cgroup_cpu_limit()


def _cpu_threads():
    """So luong tinh toan cho ctranslate2 - MOT diem: perf_policy.threads_for
    ("ct2") = min(4, CPU logic, han muc container); may user 4 luong -> 4.
    (Truoc PERF: so loi vat ly ~ logic/2 -> 2 tren may user; so do cu 1/2/4
    luong 119/117/76 ky tu/s la tren VM 1,5 CPU - nay han muc container da
    chan con 2 tren VM. So luong KHONG doi ket qua dich - do that PERF.)"""
    from . import perf_policy

    return perf_policy.threads_for("ct2")


_NUM_SEP_RE = re.compile(r"(?<![\d.,])\d+[.,]\d+(?![\d]|[.,]\d)")


def _vinai_keep_number_format(src, out):
    """VinAI tu doi dau thap phan theo ngon ngu dich ("4.0" -> "4,0"). So
    lieu phai GIU NGUYEN cach viet goc (quy tac 'so lieu giu nguyen 100%' cua
    app; do that tests/test_offline_mt.py): so trong ban dich chi khac so goc
    o dau '.'/',' -> tra ve dung cach viet goc. So khong co trong goc: giu."""
    if not src or not out:
        return out
    src_nums = set(_NUM_SEP_RE.findall(src))

    def fix(m):
        t = m.group(0)
        if t in src_nums:
            return t
        alt = t.translate(str.maketrans(".,", ",."))
        return alt if alt in src_nums else t

    return _NUM_SEP_RE.sub(fix, out)


class _VinaiSP:
    """Bo tach tu VinAI (mBART, tokenizer_class MBartTokenizer): manh + </s> +
    ma_nguon (vd en_XX); token dich (vd vi_VN) ep dau, bo khi ghep. Da doi
    chieu tung token voi AutoTokenizer cua transformers (REPORT fix45/heavy)."""

    def __init__(self, sp, src, tgt):
        self.sp, self.src, self.tgt = sp, VINAI_LANG[src], VINAI_LANG[tgt]

    def encode(self, *args, **kw):
        return self.sp.encode(*args, **kw)


def _load_vinai(a, b):
    pair = f"{argos_code(a)}_{argos_code(b)}"
    with _lock:
        item = _vinai_cache.get(pair)
        if item:
            return item
        path = find_vinai(a, b)
        if not path:
            raise OfflineUnavailableError(f"Thiếu mô hình VinAI Translate {pair}")
        import ctranslate2

        from . import size_policy  # n6 D2: kieu tinh theo chinh sach da do

        types = ctranslate2.get_supported_compute_types("cpu")
        ct = size_policy.ct2_compute_type("vinai", types)
        tr = ctranslate2.Translator(
            path, device="cpu", compute_type=ct, inter_threads=1, intra_threads=_cpu_threads()
        )
        sp = _spm_load(os.path.join(path, "sentencepiece.bpe.model"))
        item = (tr, _VinaiSP(sp, argos_code(a), argos_code(b)))
        _vinai_cache[pair] = item
        return item


class _M2MSP:
    """Bo tach tu M2M100 cho 1 huong a->b: dung chung SentencePieceProcessor
    va Translator (1 mo hinh cho moi cap), nho token ngon ngu __a__/__b__."""

    def __init__(self, sp, src, tgt):
        self.sp, self.src, self.tgt = sp, src, tgt

    def encode(self, *args, **kw):
        return self.sp.encode(*args, **kw)


def _load_m2m():
    with _lock:
        item = _m2m_cache.get("m")
        if item:
            return item[1], item[2]
        path = find_m2m()
        if not path:
            raise OfflineUnavailableError("Chưa tải mô hình dịch offline chất lượng cao M2M100")
        import ctranslate2

        from . import size_policy  # n6 D2: kieu tinh theo chinh sach da do

        types = ctranslate2.get_supported_compute_types("cpu")
        ct = size_policy.ct2_compute_type("m2m", types)
        tr = ctranslate2.Translator(
            path, device="cpu", compute_type=ct, inter_threads=1, intra_threads=_cpu_threads()
        )
        sp = _spm_load(os.path.join(path, "sentencepiece.bpe.model"))
        _m2m_cache["m"] = (path, tr, sp)
        return tr, sp


def _hop_engine(a, b):
    """'vinai' neu chang a->b la en<->vi va co VinAI (fix45/heavy: do that tot
    nhat); 'm2m' neu nen dung M2M100 (da cai + do that tot hon); con lai 'argos'."""
    if f"{a}_{b}" in VINAI_DIRS and vinai_available(a, b):
        return "vinai"
    return "m2m" if f"{a}_{b}" in M2M_HOP_PREFERRED and m2m_available() else "argos"


def _load(a, b, engine="argos"):
    if engine == "vinai":
        return _load_vinai(a, b)
    if engine == "m2m":
        tr, sp = _load_m2m()
        return tr, _M2MSP(sp, a, b)
    pair = f"{a}_{b}"
    with _lock:
        if pair in _loaded:
            item = _loaded.pop(pair)
            _loaded[pair] = item  # LRU
            return item
        path = find_model(a, b)
        if not path:
            raise OfflineUnavailableError(f"Chưa có gói dịch offline {a}->{b} trên máy")
        import ctranslate2

        from . import size_policy  # n6 D2: kieu tinh theo chinh sach da do

        types = ctranslate2.get_supported_compute_types("cpu")
        ct = size_policy.ct2_compute_type("argos", types)
        tr = ctranslate2.Translator(
            os.path.join(path, "model"),
            device="cpu",
            compute_type=ct,
            inter_threads=1,
            intra_threads=_cpu_threads(),
        )
        sp = _spm_load(os.path.join(path, "sentencepiece.model"))
        while len(_loaded) >= _LOADED_MAX:
            _loaded.pop(next(iter(_loaded)))
        _loaded[pair] = (tr, sp)
        _SRC_PREFIX[id(sp)] = _read_src_prefix(path)
        return tr, sp


def _read_src_prefix(path):
    try:
        with open(os.path.join(path, "metadata.json"), encoding="utf-8") as f:
            pre = str(json.load(f).get("src_prefix") or "")
    except (OSError, ValueError, AttributeError):
        return ""
    return pre if re.fullmatch(r">>[A-Za-z_]{2,12}<<", pre) else ""


def _src_tokens(sp, sent):
    toks = sp.encode(sent, out_type=str)
    pre = _SRC_PREFIX.get(id(sp), "")
    return [pre] + toks if pre else toks


def unload_all():
    """Bo moi mo hinh offline da nap (OPUS/Argos, VinAI, M2M100). PERF: truoc
    day quen _vinai_cache -> VinAI van nam trong RAM (va dung ban CU sau khi
    cap nhat/xoa goi o model_store) toi khi tat app."""
    with _lock:
        _loaded.clear()
        _m2m_cache.clear()
        _vinai_cache.clear()
    forget_batch_cache()  # §19: mo hinh nap lai / doi goi -> khong dung ket qua cu


def _perf_register():
    try:
        from . import perf_policy

        perf_policy.on_release(unload_all)
        perf_policy.on_change(unload_all)  # so luong moi -> nap lai o khoi ke tiep
    except Exception:  # noqa: BLE001
        pass


_perf_register()


# ------------------------------------------------------------------ che / tra gia tri bao ve
def _cap_like(orig, value):
    return value[:1].upper() + value[1:] if orig[:1].isupper() else value


def _choose_mask_prefix(text):
    for p in _MASK_PREFIXES:
        if not re.search(p + r"\s*\d", text, re.IGNORECASE):
            return p
    return _MASK_PREFIXES[0] + "Q"


class _Masker:
    """Thay phan can giu nguyen bang ma ngan (ZQ0, ZQ1...) truoc khi dich.

    Buoc 1 (luon): placeholder bao ve '__SD0__' - mo hinh pha hong chung.
    Buoc 2 (chi cau that bai kiem tra): so + thuat ngu tu dien bi dich
    sai. Che tat ca ngay tu dau lam hong ngu phap (do that: 'liều' bi
    che -> 'Thông thường bắt đầu liều của...'), nen chi che khi can."""

    def __init__(self, text):
        self.prefix = _choose_mask_prefix(text)
        self.values = []
        self.term_keys = set()  # chi so cac ma che THUAT NGU (khong phai so/ma)

    def _put(self, value):
        key = f"{self.prefix}{len(self.values)}"
        self.values.append(value)
        return key

    def _put_term(self, value):
        self.term_keys.add(len(self.values))
        return self._put(value)

    def mask_slots(self, text):
        # Ma tron chu+so (I50.9, ICD-10, HbA1c, 500mg): luon giu nguyen.
        # Do that: "(ICD-10 I50.9)" -> "(ICD-10 I50. 9)" khi khong che.
        # Che TRUOC placeholder (ma ZQn moi sinh cung la chu+so - khong
        # duoc che long nhau).
        text = _CODE_RE.sub(lambda m: self._put(m.group(0)), text)
        return _SLOT_RE.sub(lambda m: self._put(m.group(0)), text)

    def mask_scaled(self, text, dst):
        from .offline_quality import SCALED_RE, render_scaled, scaled_value

        def _rep(m):
            v = scaled_value(m.group(0))
            if v is None:
                return m.group(0)
            return self._put(render_scaled(v, dst))

        return SCALED_RE.sub(_rep, text)

    def mask_more(self, sent, terms=None, numbers=True):
        if terms:
            for term in sorted(terms, key=len, reverse=True):
                val = terms[term]
                pat = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
                sent = pat.sub(lambda m, val=val: self._put_term(_cap_like(m.group(0), val)), sent)
        if numbers:
            sent = _NUM_RE.sub(lambda m: self._put(m.group(0)), sent)
        return sent

    def key_re(self):
        # Ranh gioi = khong dinh chu/so LATIN (khong dung \b: "ZQ0人" - chu
        # Nhat/Trung la \w nen \b khong co -> ma dinh chu CJK khong bao
        # gio duoc tra lai; do that 22/11/2026).
        return re.compile(
            r"(?<![A-Za-z0-9])" + re.escape(self.prefix) + r"\s?(\d+)(?![0-9])", re.IGNORECASE
        )

    def keys_in(self, s):
        return [int(m.group(1)) for m in self.key_re().finditer(s)]

    def strip_keys(self, s):
        return self.key_re().sub(" ", s)

    def unmask_terms_only(self, s):
        """Tra lai gia tri SO da che (de dem so), giu nguyen ma khac."""

        def _rep(m):
            i = int(m.group(1))
            if i < len(self.values) and _NUM_RE.fullmatch(self.values[i]):
                return self.values[i]
            return m.group(0)

        return self.key_re().sub(_rep, s)

    def unmask(self, s):
        def _rep(m):
            i = int(m.group(1))
            return self.values[i] if i < len(self.values) else m.group(0)

        return self.key_re().sub(_rep, s)


def _cap_first(masker, out):
    """Viet hoa chu cai dau tien cua cau (ke ca khi no nam trong gia tri ma)."""
    m = re.search(r"[^\W\d_]", out)
    if not m:
        return out
    km = masker.key_re().match(out, m.start())
    if km:
        i = int(km.group(1))
        if (
            i < len(masker.values)
            and not _SLOT_RE.fullmatch(masker.values[i])
            and not re.search(r"\d", masker.values[i])
        ):
            v = masker.values[i]
            masker.values[i] = v[:1].upper() + v[1:]
        return out
    return out[: m.start()] + out[m.start()].upper() + out[m.start() + 1 :]


def _numbers(s):
    return sorted(m.group(0) for m in _NUM_RE.finditer(s))


def _terms_in(sent, terms):
    """{term: so lan} cac thuat ngu tu dien co trong cau (khop dai truoc,
    khong dem trung cum ngan nam trong cum dai)."""
    found, work = {}, sent
    for term in sorted(terms, key=len, reverse=True):
        pat = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        n = len(pat.findall(work))
        if n:
            found[term] = n
            work = pat.sub(" ", work)
    return found


def _terms_subset(sent, terms):
    return {t: terms[t] for t in _terms_in(sent, terms)} if terms else {}


def _missing_terms(src_sent, out, terms):
    low = out.lower()
    bad = {}
    for term, n in _terms_in(src_sent, terms).items():
        if low.count(terms[term].lower()) < n:
            bad[term] = terms[term]
    return bad


# ------------------------------------------------------------------ dich
def _detok(pieces):
    return "".join(pieces).replace("\u2581", " ").strip()


def _split_long(sp, sent):
    """Cat cau qua dai (> MAX_SENT_TOKENS) o '; ' roi ', '."""
    if len(sp.encode(sent)) <= MAX_SENT_TOKENS:
        return [sent]
    for sep in ("; ", ", "):
        parts = sent.split(sep)
        if len(parts) > 1:
            out, cur = [], ""
            for i, p in enumerate(parts):
                piece = p + (sep.rstrip() if i < len(parts) - 1 else "")
                trial = (cur + " " + piece).strip() if cur else piece
                if cur and len(sp.encode(trial)) > MAX_SENT_TOKENS:
                    out.append(cur)
                    cur = piece
                else:
                    cur = trial
            if cur:
                out.append(cur)
            if len(out) > 1:
                res = []
                for o in out:
                    res.extend(_split_long(sp, o))
                return res
    return [sent]  # khong cat duoc: mo hinh tu xu ly (max_decoding_length)


def _degenerate(src, out):
    if not out.strip():
        return True
    words = out.split()
    # Lap 1 tu > 4 lan lien tiep = mo hinh bi lap (degeneration)
    run = 1
    for i in range(1, len(words)):
        run = run + 1 if words[i] == words[i - 1] else 1
        if run > 4:
            return True
    return len(out) > 4 * len(src) + 40


def _translate_batch(tr, sp, sents, beam=BEAM_SIZE):
    if not sents:
        return []
    if isinstance(sp, _VinaiSP):
        toks = [sp.encode(s, out_type=str) + ["</s>", sp.src] for s in sents]
        # Do that (raw/mt_vinai.jsonl small1): doan ngan/bang so co the lap vo
        # han ("of of of ..." 154 s) -> tran do dai theo cau nguon (3x+16);
        # ban lap van bi _degenerate/cong kiem tra loai roi dich lai.
        res = tr.translate_batch(
            toks,
            target_prefix=[[sp.tgt]] * len(sents),
            beam_size=max(1, min(beam, VINAI_BEAM)) if beam < BEAM_SIZE else VINAI_BEAM,
            repetition_penalty=VINAI_REPETITION_PENALTY,
            replace_unknowns=True,
            max_decoding_length=min(
                VINAI_MAX_DECODING_LENGTH, 3 * max(len(t) for t in toks) + 16
            ),
            max_batch_size=8,
        )
        return [
            _vinai_keep_number_format(
                s, _detok([t for t in r.hypotheses[0] if t not in (sp.tgt, "</s>", "<s>")])
            )
            for s, r in zip(sents, res)
        ]
    if isinstance(sp, _M2MSP):
        # M2M100: [__nguon__] + manh + </s>; token dich ep dau, bo khi ghep.
        res = tr.translate_batch(
            [[f"__{sp.src}__"] + sp.encode(s, out_type=str) + ["</s>"] for s in sents],
            target_prefix=[[f"__{sp.tgt}__"]] * len(sents),
            beam_size=min(beam, M2M_BEAM),
            repetition_penalty=M2M_REPETITION_PENALTY,
            replace_unknowns=True,
            max_decoding_length=M2M_MAX_DECODING_LENGTH,
            max_batch_size=8,
        )
        return [_detok(r.hypotheses[0][1:]) for r in res]
    res = tr.translate_batch(
        [_src_tokens(sp, s) for s in sents],
        beam_size=beam,
        length_penalty=LENGTH_PENALTY,
        replace_unknowns=True,
        max_decoding_length=MAX_DECODING_LENGTH,
        max_batch_size=16,
    )
    return [_detok(r.hypotheses[0]) for r in res]


def _keys_ok(masker, src_masked, out):
    want = sorted(masker.keys_in(src_masked))
    return sorted(masker.keys_in(out)) == want


# 1.6.8.2 §19 OFFSPEED (UNDERSTAND.md): CUNG DAU VAO -> CUNG KET QUA (user 2026-12-08 07:45:
# chi thu lai loi tam thoi, khong thu lai vi chat luong ben thu 3). Do that PC C5 (15:09-15:26):
# 1 doan duoc dua vao mo hinh nhieu lan voi DUNG chuoi do (lan tho / lan che khi khong co so
# can che, roi dich tung cau lai dua cung cau vao) -> ~25 phut/trang. Nho ket qua mo hinh theo
# CHINH XAC (mo hinh, chang, beam, CA LO chuoi vao): goi lai dung lo do -> dung ket qua cu,
# khong chay mo hinh. Lo khac (khac 1 ky tu, them/bot cau, che them so/thuat ngu) -> chay that.
BATCH_MEMO_MAX = 8192
_BATCH_MEMO = None
_BATCH_MEMO_LOCK = threading.Lock()
BATCH_MEMO_STATS = {"hit": 0, "miss": 0}


def forget_batch_cache():
    """Xoa bo nho ket qua mo hinh (test / khi doi mo hinh)."""
    global _BATCH_MEMO
    with _BATCH_MEMO_LOCK:
        _BATCH_MEMO = None
        BATCH_MEMO_STATS["hit"] = BATCH_MEMO_STATS["miss"] = 0


def _model_ident(a, b, engine):
    try:
        if engine == "vinai":
            path = find_vinai(a, b)
        elif engine == "m2m":
            path = find_m2m()
        else:
            path = find_model(a, b)
    except Exception:  # noqa: BLE001
        path = None
    return (engine, argos_code(a), argos_code(b), str(path))


def _batch_memo(ident, tr, sp, texts, beam=BEAM_SIZE):
    """_translate_batch co nho theo CA LAN GOI: cung mo hinh + chang + beam + DUNG danh sach chuoi
    (cung thu tu) -> tra ket qua cu, khong chay mo hinh. Khoa la CA LO chu khong tung chuoi: do that
    VM (Argos, 82 doan G1_p2+G4_p2) cung 1 cau dich trong lo 16 cau va dich rieng cho ra 2 ban KHAC
    nhau (lo 16 lap vo nghia, rieng thi dich duoc) -> nho tung chuoi se doi ket qua; nho ca lo thi
    ket qua GIONG HET lan chay that (mo hinh tat dinh voi cung lo)."""
    global _BATCH_MEMO
    from collections import OrderedDict

    if not texts:
        return []
    key = (ident, int(beam), tuple(texts))
    with _BATCH_MEMO_LOCK:
        if _BATCH_MEMO is not None and key in _BATCH_MEMO:
            _BATCH_MEMO.move_to_end(key)
            BATCH_MEMO_STATS["hit"] += 1
            return list(_BATCH_MEMO[key])
    outs = _translate_batch(tr, sp, list(texts), beam)
    with _BATCH_MEMO_LOCK:
        if _BATCH_MEMO is None:
            _BATCH_MEMO = OrderedDict()
        _BATCH_MEMO[key] = tuple(outs)
        BATCH_MEMO_STATS["miss"] += 1
        while len(_BATCH_MEMO) > BATCH_MEMO_MAX:
            _BATCH_MEMO.popitem(last=False)
    return list(outs)


def _translate_hop(a, b, sents, masker, engine=None):
    """Dich 1 chang cho danh sach cau DA CHE. Moi cau tra ve phai giu
    dung bo ma; khong giu duoc -> beam 1 -> dich tung manh giua ma."""
    eng = engine or _hop_engine(a, b)
    tr, sp = _load(a, b, eng)
    ident = _model_ident(a, b, eng)
    units = []  # (index cau, manh)
    for i, s in enumerate(sents):
        for piece in _split_long(sp, s):
            units.append((i, piece))
    outs = _batch_memo(ident, tr, sp, [u[1] for u in units])
    for k, ((_, piece), out) in enumerate(zip(units, outs)):
        if _keys_ok(masker, piece, out) and not _degenerate(piece, out):
            continue
        retry = _batch_memo(ident, tr, sp, [piece], beam=1)[0]
        if _keys_ok(masker, piece, retry) and not _degenerate(piece, retry):
            outs[k] = retry
            continue
        outs[k] = _translate_piecewise(tr, sp, piece, masker, ident)
    joined = {}
    for (i, _), out in zip(units, outs):
        joined.setdefault(i, []).append(out)
    return [" ".join(joined.get(i, [""])) for i in range(len(sents))]


def _translate_piecewise(tr, sp, piece, masker, ident=None):
    """Duong cuoi (khong bao gio mat gia tri): tach cau tai cac ma, dich
    rieng tung doan chu, ghep lai voi ma o dung thu tu goc."""
    kre = masker.key_re()
    parts, last = [], 0
    for m in kre.finditer(piece):
        parts.append(("t", piece[last : m.start()]))
        parts.append(("k", m.group(0)))
        last = m.end()
    parts.append(("t", piece[last:]))
    texts = [p for kind, p in parts if kind == "t" and re.search(r"[^\W\d_]{2,}", p)]
    if ident is not None:
        trans = dict(zip(texts, _batch_memo(ident, tr, sp, texts))) if texts else {}
    else:
        trans = dict(zip(texts, _translate_batch(tr, sp, texts))) if texts else {}
    out = []
    for kind, p in parts:
        if kind == "k":
            out.append(p)
        elif p in trans and trans[p] and not _degenerate(p, trans[p]):
            out.append(" " + trans[p].strip() + " ")
        else:
            out.append(p)
    return re.sub(r"\s+", " ", "".join(out)).strip()


_END_PUNCT = ".!?。！？"
_STOP_EN = frozenset(
    "the a an of in on at to for by with and or is are was were be been it its this that "
    "these those as from".split()
)


def _restore_end_punct(s_in, s_out):
    """Cau goc ket thuc bang . ! ? ma ban dich mat dau -> them dung dau do."""
    a = (s_in or "").rstrip()
    b = (s_out or "").rstrip()
    if not a or not b or a[-1] not in _END_PUNCT:
        return s_out
    tail = b.rstrip(")]}\"'’”»")
    if tail and tail[-1] in _END_PUNCT + ";:…":
        return s_out
    return b + a[-1]


def _residual(masker, s):
    t = masker.strip_keys(s).lower()
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def _starved_unstable(cur_in, outs, masker, src, run, first_outs=None):
    """[(i, phan_dich_1, phan_dich_2)] cac cau che thuat ngu gan het ma ban
    dich phan chu con lai khong on dinh giua 2 bien the dau vao."""
    if argos_code(src) != "en" or not masker.term_keys:
        return []
    kre = masker.key_re()
    cand = []
    for i, s in enumerate(cur_in):
        if not any(k in masker.term_keys for k in masker.keys_in(s)):
            continue
        words = [
            w
            for w in re.findall(r"[^\W\d_]{2,}", masker.strip_keys(s))
            if w.lower() not in _STOP_EN
        ]
        if len(words) > 2:
            continue

        def _the(m, s=s):
            if int(m.group(1)) not in masker.term_keys:
                return m.group(0)
            before = s[: m.start()].rstrip().lower()
            if before.endswith(("the", "a", "an")):
                return m.group(0)
            return "the " + m.group(0)

        var = kre.sub(_the, s)
        if var != s:
            cand.append((i, var))
    if not cand:
        return []
    alt = run([v for _, v in cand])
    bad = []
    for (i, _), o2 in zip(cand, alt):
        a, b = _residual(masker, outs[i]), _residual(masker, o2)
        if not (a == b or (a and b and (f" {a} " in f" {b} " or f" {b} " in f" {a} "))):
            bad.append((i, a, b))
            continue
        # Phan dich khong ngu canh phai DUOC XAC NHAN boi ban dich lan 1 cua
        # chinh cau do (mo hinh thay du cau): moi tu cua no phai co mat.
        # Do that: M2M lan 1 "... ảnh hưởng đến việc lấp đầy ..." vs che ->
        # "Đánh giá"; Argos lan 1 "làm tê liệt" vs che -> "phá hoại" (2 bien
        # the che deu ra "phá hoại" - kiem on dinh khong du).
        if first_outs is not None:
            ref = set(_residual(masker, first_outs[i]).split())
            miss = [w for w in a.split() if w not in ref]
            if miss:
                bad.append((i, a, _residual(masker, first_outs[i])))
    return bad


def _split_sentences(line):
    from .layout import split_sentences

    parts = split_sentences(line) or [line]
    if not _CJK_RE.search(line):
        return parts
    # Nhat/Trung: khong co dau cach sau 。！？ -> tach them tai day.
    out = []
    for p in parts:
        out.extend(x for x in re.split(r"(?<=[。！？])", p) if x.strip())
    return out or parts


# fix45 final S1 (R2 realpc2 (a): bao cao ghi "argos" cho CA lop offline trong khi
# may chi co VinAI): ghi lai ENGINE THAT da cho ra ban dich (va cac engine da thu)
# cua lan translate() gan nhat tren luong nay. Ten on dinh cho stats / e2e JSON.
ENGINE_NAMES = {"vinai": "vinai", "m2m": "m2m100", "argos": "opus-argos"}
ENGINE_LABELS = {"vinai": "VinAI", "m2m100": "M2M100", "opus-argos": "OPUS/Argos"}
_LAST = threading.local()


def _engine_label(hops, src, dst):
    if hops is None:
        try:
            engines = [_hop_engine(a, b) for a, b in (route(src, dst) or [])]
        except Exception:  # noqa: BLE001
            engines = []
    else:
        engines = [h[2] for h in hops]
    out = []
    for e in engines:
        n = ENGINE_NAMES.get(e, e)
        if n not in out:
            out.append(n)
    return "+".join(out) or "unknown"


def reset_last_engine():
    _LAST.engine, _LAST.tried = None, []


def last_engine():
    """Engine that cua ban dich offline gan nhat: "vinai" / "m2m100" /
    "opus-argos" (duong vong: "opus-argos+vinai"; dich tung cau: cac engine noi
    bang ","). None = khong goi mo hinh (vd giu nguyen ten rieng)."""
    return getattr(_LAST, "engine", None)


def tried_engines():
    return list(getattr(_LAST, "tried", None) or [])


def _note_tried(lbl):
    t = getattr(_LAST, "tried", None)
    if t is None:
        t = _LAST.tried = []
    if lbl not in t:
        t.append(lbl)


def translate(text, src, dst, terms=None, allow_download=True, single_pass=False, backup=False):
    """Dich OFFLINE + CONG KIEM TRA CUOI (app/offline_quality.validate).

    Lan 1: dich binh thuong. Ban dich co loi (so/don vi/ma/rac/he chu...)
    -> lan 2: che CHAT (moi so deu che truoc khi dich). Van loi -> raise
    OfflineQualityError: ban dich sai KHONG BAO GIO duoc tra ve / luu.
    Do that 22/11/2026: ja->en->vi ra "6400万" -> "1.7 triệu", vi->en->ja
    chen URL + "250 インチ" ma bo kiem cu van bao dat."""
    reset_last_engine()
    from . import config as _cfg  # G3a: guard "Chỉ dịch online" (phong thu)

    if _cfg.offline_disabled() and not backup:
        raise OfflineDisabledError("Chế độ chỉ dịch online: không dịch offline")
    if single_pass:
        # 1.6.8.3 du phong mat mang (user 11:20 "offline này làm đơn giản thôi"): 1 duong, 1 lan dich, kiem so/don vi
        # (khong dich nguoc, khong che chat roi dich lai, khong cuu tung cau). Khong dat -> OfflineQualityError
        # (doan giu goc + vang o lop tren).
        return _translate_checked(text, src, dst, terms, False, modes=(_QA_MODES[0],), roundtrip=False, single=True)
    key = _refusal_key(text, src, dst, terms, allow_download)
    hit = _refusal_get(key)
    if hit is None:
        # 1.6.8.2 §10b: bien the o giu cho (FIX-F9d) cua 1 khoi ma CHU THUONG cua khoi
        # da bi tu choi trong phien -> nhan cung loi tu choi, khong chay mo hinh.
        _vo = getattr(_LAST, "variant_of", None)
        if _vo:
            hit = _origin_get((_vo, argos_code(src), argos_code(dst), _engines_signature()))
    if hit is None:
        # 1.6.8.2 §10c: ca cau GHEP tu cap cat qua cot (FIX-F10) ma CA HAI nua da bi
        # bo offline tu choi trong phien -> nhan ngay loi tu choi, khong chay mo hinh.
        hit = _pair_refusal(src, dst)
    if hit is not None:
        # 1.6.8.2 §10: doan nay DA bi bo dich offline tu choi trong phien ->
        # cung dau vao = cung ket qua (user 07:45): KHONG chay mo hinh lan 2.
        msg, problems, output, tried = hit
        _LAST.engine, _LAST.tried = None, list(tried)
        _og = getattr(_LAST, "origin", None)
        if _og and not getattr(_LAST, "variant_of", None) and _refusal_get(key) is not None:
            _origin_put((_og, argos_code(src), argos_code(dst), _engines_signature()), key)
        try:
            from .error_codes import log_event

            log_event("INFO", "E-OFFLINE-MEMO",
                      f"Doan da bi bo dich offline tu choi trong phien {src}->{dst}: dung lai ket qua, khong goi mo hinh lai")
        except Exception:
            pass
        raise OfflineQualityError(msg, problems=list(problems), output=output)
    try:
        return _translate_checked(text, src, dst, terms, allow_download)
    except OfflineQualityError as e:
        out = _salvage_by_sentence(text, src, dst, terms, allow_download, e)
        if out is None:
            _LAST.engine = None  # khong co ban dich: chi con "da thu"
            _refusal_put(key, e)
            _og = getattr(_LAST, "origin", None)
            if _og and not getattr(_LAST, "variant_of", None):
                _origin_put((_og, argos_code(src), argos_code(dst), _engines_signature()), key)
            raise
        return out


# 1.6.8.2 §10 (UNDERSTAND.md): nho TRONG PHIEN cac doan bo dich offline da tu
# choi (OfflineQualityError). Do PC gui7 09:34-10:00: 34 lan tu choi cho ~16 doan
# (dich trang + xuat bo cuc + luot tu dich tiep hoi lai DUNG chu do), pha 1 ~25 phut.
# Chi nho loi CHAT LUONG (tat dinh); thieu bo/loi tam thoi khong nho; ban dat da co
# bo nho dich. Khoa gom chu ky bo mo hinh da cai -> tai bo moi = dich lai that.
REFUSAL_MEMO_MAX = 4096
_REFUSED = None
_REFUSED_LOCK = threading.Lock()


def _engines_signature():
    try:
        pairs = tuple(installed_pairs())
    except Exception:
        pairs = ()
    try:
        vin = tuple(sorted(k for k in VINAI_DIRS if find_vinai(*k.split("_"))))
    except Exception:
        vin = ()
    try:
        m2m = bool(find_m2m())
    except Exception:
        m2m = False
    return (pairs, vin, m2m)


def _refusal_key(text, src, dst, terms, allow_download):
    norm = re.sub(r"\s+", " ", str(text or "")).strip()
    try:
        tsig = tuple(sorted((str(k), str(v)) for k, v in (terms or {}).items()))
    except Exception:
        tsig = (repr(terms),)
    return (norm, argos_code(src), argos_code(dst), tsig, bool(allow_download), _engines_signature())


def _refusal_get(key):
    global _REFUSED
    with _REFUSED_LOCK:
        if not _REFUSED or key not in _REFUSED:
            return None
        _REFUSED.move_to_end(key)
        return _REFUSED[key]


def _refusal_put(key, err):
    global _REFUSED
    from collections import OrderedDict

    with _REFUSED_LOCK:
        if _REFUSED is None:
            _REFUSED = OrderedDict()
        _REFUSED[key] = (str(err), list(getattr(err, "problems", None) or []),
                         getattr(err, "output", None), list(getattr(_LAST, "tried", None) or []))
        _REFUSED.move_to_end(key)
        while len(_REFUSED) > REFUSAL_MEMO_MAX:
            _REFUSED.popitem(last=False)


def forget_refusals():
    """Xoa bo nho tu choi (test / khi can)."""
    global _REFUSED, _REFUSED_ORIGIN
    with _REFUSED_LOCK:
        _REFUSED = None
        _REFUSED_ORIGIN = None


# 1.6.8.2 §10b: khoa GOC rut gon cua doan (chu + so, viet thuong; bo khoang trang, dau,
# o giu cho __XX0__) -> khoa tu choi. translator.translate_paragraph dat goc; pdf_translate
# goi bien the cong thuc noi dong trong variant_scope(chu thuong cua khoi).
_REFUSED_ORIGIN = None
_LOOSE_SLOT_RE = re.compile(r"_{2}[A-Za-z]{2,4}\d+_{2}")


def loose_origin(text):
    t = _LOOSE_SLOT_RE.sub(" ", str(text or "")).lower()
    return "".join(ch for ch in t if ch.isalnum())


def _origin_put(okey, key):
    global _REFUSED_ORIGIN
    from collections import OrderedDict

    with _REFUSED_LOCK:
        if _REFUSED_ORIGIN is None:
            _REFUSED_ORIGIN = OrderedDict()
        _REFUSED_ORIGIN[okey] = key
        _REFUSED_ORIGIN.move_to_end(okey)
        while len(_REFUSED_ORIGIN) > REFUSAL_MEMO_MAX:
            _REFUSED_ORIGIN.popitem(last=False)


def _origin_get(okey):
    with _REFUSED_LOCK:
        if not _REFUSED_ORIGIN or okey not in _REFUSED_ORIGIN:
            return None
        key = _REFUSED_ORIGIN[okey]
        if not _REFUSED or key not in _REFUSED:
            return None
        return _REFUSED[key]


class _Scope:
    def __init__(self, attr, text):
        self.attr, self.val = attr, (loose_origin(text) or None)

    def __enter__(self):
        self.prev = getattr(_LAST, self.attr, None)
        setattr(_LAST, self.attr, self.val)
        return self

    def __exit__(self, *_a):
        setattr(_LAST, self.attr, self.prev)
        return False


def origin_scope(text):
    """Doan GOC (chu nguoi dung thay) cua lan dich nay - translator dat."""
    return _Scope("origin", text)


class _PairScope:
    def __init__(self, texts):
        self.val = tuple(loose_origin(t) for t in (texts or ()))

    def __enter__(self):
        self.prev = getattr(_LAST, "pair_of", None)
        _LAST.pair_of = self.val
        return self

    def __exit__(self, *_a):
        _LAST.pair_of = self.prev
        return False


def pair_scope(texts):
    """1.6.8.2 §10c: lan dich nay la CA CAU ghep tu cac nua `texts` (cap cat qua cot FIX-F10)."""
    return _PairScope(texts)


def _pair_refusal(src, dst):
    po = getattr(_LAST, "pair_of", None)
    if not po or len(po) < 2 or not all(po):
        return None
    sig = _engines_signature()
    hits = [_origin_get((h, argos_code(src), argos_code(dst), sig)) for h in po]
    if not all(h is not None for h in hits):
        return None  # chi 1 nua bi tu choi -> gui ca cau nhu cu
    msg = hits[0][0]
    problems, tried = [], []
    for h in hits:
        for x in (h[1] or []):
            if x not in problems:
                problems.append(x)
        for x in (h[3] or []):
            if x not in tried:
                tried.append(x)
    return (msg, problems, None, tried)


def variant_scope(plain_text):
    """Lan dich nay la BIEN THE (o giu cho cong thuc) cua khoi co chu thuong plain_text."""
    return _Scope("variant_of", plain_text)


# fix45 p3d (do that wintest scan, raw p3c/wtt/out_full2 + p3d/probe): 1 cau
# khong dat cong lam CA DOAN (12 dong real_book_scan300, 3 dong syn_table) bi
# giu tieng Anh. Moi CAU la 1 don vi kiem rieng: doan khong dat -> dich lai
# TUNG CAU, moi cau tu thu moi duong (VinAI / M2M / Argos) va qua DU cong
# (validate + dich nguoc) nhu mot doan rieng. Chi tra ban ghep khi MOI cau dat
# va ca doan ghep lai van qua validate; 1 cau van khong dat -> raise loi goc
# (doan giu nguyen de dich lai online - khong bao gio ghep nua dich nua goc).
SALVAGE_MAX_SENTENCES = 40


def _salvage_units(text):
    """[(dong_index, [cau...])] theo dong; dong khong co chu -> [] (giu nguyen)."""
    units = []
    for line in text.split("\n"):
        if not re.search(r"[^\W\d_]", line):
            units.append((line, None))
            continue
        lead = re.match(r"\s*", line).group(0)
        units.append((lead, [s for s in _split_sentences(line.strip()) if s.strip()]))
    return units


def _salvage_by_sentence(text, src, dst, terms, allow_download, err):
    from . import offline_quality

    units = _salvage_units(text)
    n = sum(len(ss) for _l, ss in units if ss)
    if n < 2 or n > SALVAGE_MAX_SENTENCES:
        return None
    # §19 OFFSPEED (do that PC C5: 9/9 lan dich tung cau KHONG cuu duoc doan nao, 214 s/~800 s):
    # cau nao da KHONG DAT cong tung cau o MOI lan dich doan vua roi (cung cau, cung mo hinh) thi
    # dich rieng lai la thu lai vi chat luong ben thu 3 (user 07:45) - va 1 cau khong dat la ca
    # doan khong cuu duoc -> bo dich tung cau ngay, 0 lan goi mo hinh. Cau chua cham duoc (khong
    # khop) -> dich tung cau nhu cu.
    verdicts = getattr(err, "sent_verdicts", None) or {}
    if verdicts:
        k = 0
        for _lead, ss in units:
            for s in ss or ():
                k += 1
                v = verdicts.get(_norm_sent(s))
                if v is not None and not v[0]:
                    _log_qa(
                        f"Dich tung cau: bo qua - cau {k}/{n} da khong dat o moi lan dich doan (cung cau, cung mo hinh,"
                        f" khong dich lai): " + " | ".join(v[1])[:300]
                    )
                    err.problems = list(err.problems) + [f"(dịch từng câu) câu {k}: " + "; ".join(v[1][:2])]
                    return None
    out_lines = []
    k = 0
    used = []
    for lead, ss in units:
        if ss is None:
            out_lines.append(lead)
            continue
        outs = []
        for s in ss:
            k += 1
            try:
                outs.append(_translate_checked(s, src, dst, terms, allow_download))
                if last_engine() and last_engine() not in used:
                    used.append(last_engine())
            except OfflineQualityError as e2:
                _log_qa(f"Dich tung cau: cau {k}/{n} van khong dat: " + " | ".join(e2.problems)[:300])
                err.problems = list(err.problems) + [f"(dịch từng câu) câu {k}: " + "; ".join(e2.problems[:2])]
                return None
            except OfflineUnavailableError:
                return None
        out_lines.append(lead + " ".join(o for o in outs if o))
    joined = "\n".join(out_lines)
    check_terms = terms if (terms and argos_code(dst) == "vi") else None
    if check_terms:
        check_terms = {str(k2).lower(): v for k2, v in check_terms.items() if k2 and v}
    probs = offline_quality.validate(text, joined, src, dst, terms=check_terms)
    if probs:
        _log_qa("Dich tung cau: ban ghep khong dat: " + " | ".join(probs)[:300])
        return None
    _log_qa(f"Dich tung cau: {n} cau deu dat cong (doan nguyen khong dat: {'; '.join(err.problems[:2])[:200]})")
    _LAST.engine = ",".join(used) or None
    return joined


def _sentence_numbers_bad(s_in, s_out, src, dst):
    from . import offline_quality

    probs = offline_quality.validate(s_in, s_out, src, dst)
    if any(p.startswith(("mất/sai số", "thêm số", "mất/sai đơn vị")) for p in probs):
        return True
    # So viet bang CHU SO o ban goc phai con la chu so (sach y khoa: "7 ngay"
    # khong thanh "seven days", "1 g" khong thanh "mot g"). So co thang
    # (6400万 -> 64 triệu) da kiem theo gia tri o tren nen bo ra.
    src_digits = _numbers(offline_quality.SCALED_RE.sub(" ", s_in))
    out_digits = _numbers(s_out)
    return any(src_digits.count(d) > out_digits.count(d) for d in set(src_digits))


def _log_qa(msg):
    try:
        from .error_codes import log_event

        log_event("WARNING", "E-OFFLINE-QA", msg)
    except Exception:
        pass


# Cac lan dich (strict, scaled): 1) che ma + so co thang; 2) KHONG che so
# co thang (do that ko->en: ma che giua "6400만 명" lam vo cau Han -> "64
# million More than one"; mo hinh tu dich dung "6400만 명"); 3) che CHAT moi
# so. Chi chay lan sau khi lan truoc KHONG dat kiem tra.
_QA_MODES = ((False, True), (False, False), (True, True))
# M2M100: lan 1 dich THO (chi giu cho __SD__) - do that 22/11/2026: che so
# + vong sua tung cau lam M2M vo cau ("A 3-year-old 58 female patient",
# 359 s) trong khi ban tho dich dung va qua cong (9 s). Lan 2: che binh thuong.
_M2M_MODES = ((False, True, True), (False, True, False))


def _plans(src, dst):
    """Thu tu cac duong dich se thu. Moi phan tu: "m2m" (M2M100 truc tiep),
    "mixed" (duong Argos/OPUS, chang nao M2M tot hon thi dung M2M), "argos"
    (chi goi Argos/OPUS). Cap trong M2M_FIRST: M2M truoc."""
    s, d = argos_code(src), argos_code(dst)
    m2m_ok = s in M2M_LANGS and d in M2M_LANGS and m2m_available()
    if f"{s}_{d}" in VINAI_DIRS and vinai_available(s, d):
        # fix45/heavy: VinAI truoc (do that tot nhat en<->vi), roi M2M (neu
        # co), roi goi Argos/OPUS - moi duong deu qua cong kiem tra.
        return ["vinai"] + (["m2m"] if m2m_ok else []) + ["argos"]
    if not m2m_ok:
        return ["mixed"]
    if f"{s}_{d}" in VINAI_PIVOT_FIRST and any(
        _hop_engine(a, b) == "vinai" for a, b in (route(s, d) or [])
    ):
        # fix45/heavy: fr<->vi qua tieng Anh voi chang VinAI dat cong nhieu
        # hon / chrF cao hon M2M truc tiep (raw/mt_app.jsonl) -> thu truoc.
        return ["mixed", "m2m", "argos"]
    if f"{s}_{d}" in M2M_FIRST:
        return ["m2m", "mixed", "argos"]
    return ["mixed", "argos", "m2m"]


def _resolve_plan(plan, src, dst, allow_download):
    s, d = argos_code(src), argos_code(dst)
    if plan == "m2m":
        return ((s, d, "m2m"),)
    if plan == "vinai":
        return ((s, d, "vinai"),)
    hops = ensure_route(src, dst, allow_download=allow_download)
    if plan == "argos":
        # Chi khac "mixed" khi co chang dung M2M/VinAI; khong thi bo (tranh dich lap).
        if not any(_hop_engine(a, b) in ("m2m", "vinai") for a, b in hops):
            return ()
        # N5: chang chi co VinAI (chua tai goi Argos) -> khong co duong "argos".
        if not all(find_model(a, b) for a, b in hops):
            return ()
        return tuple((a, b, "argos") for a, b in hops)
    return tuple((a, b, _hop_engine(a, b)) for a, b in hops)


def _back_hops(src, dst, fwd_hops=None):
    """Duong DICH NGUOC (dst -> src): uu tien goi Argos/OPUS chieu nguoc (mo
    hinh KHAC chieu xuoi; do that 22/11/2026 nhanh hon M2M100 3-10 lan: 0.7-20 s
    so voi 10-62 s/doan - va chrF dich nguoc cua M2M cung khong tach loi tot
    hon). Khong co goi chieu nguoc da cai -> M2M100 (neu co). Khong tai them.
    None = khong co mo hinh nao."""
    s, d = argos_code(dst), argos_code(src)
    argos = route(s, d, allow_download=False)
    if argos:
        return tuple((a, b, "argos") for a, b in argos)
    if s in M2M_LANGS and d in M2M_LANGS and m2m_available():
        return ((s, d, "m2m"),)
    return None


def back_translate(out, src, dst, fwd_hops=None):
    """Dich nguoc ban dich offline ve ngon ngu goc (de kiem nghia). Tra ve
    (ban_dich_nguoc, duong) hoac (None, None) neu khong co mo hinh."""
    hops = _back_hops(src, dst, fwd_hops)
    if not hops:
        return None, None
    back = _translate_impl(out, dst, src, None, False, strict=False, scaled=True, hops=hops)
    return back, hops


def _translate_checked(
    text, src, dst, terms, allow_download, modes=None, plans=None, roundtrip=True, single=False
):
    from . import offline_quality

    if not text or not text.strip():
        return text
    if argos_code(src) == argos_code(dst):
        return text
    check_terms = terms if (terms and argos_code(dst) == "vi") else None
    if check_terms:
        check_terms = {str(k).lower(): v for k, v in check_terms.items() if k and v}
    last_out, last_probs, unavail = None, [], []
    seen = set()
    _tried_one = False
    verdicts = {}  # §19: cau goc -> (da dat o >=1 lan dich doan?, van de lan gan nhat)
    for plan in plans or _plans(src, dst):
        if isinstance(plan, tuple):
            hops = plan
        elif plan == "mixed":
            hops = None  # _translate_impl tu tim duong (co the tu tai goi)
        else:
            try:
                hops = _resolve_plan(plan, src, dst, allow_download)
            except OfflineUnavailableError as e:
                unavail.append(e)
                continue
            if not hops:
                continue
        key = hops if hops is not None else "mixed"
        if key in seen:
            continue
        seen.add(key)
        uses_m2m = bool(hops) and any(h[2] in ("m2m", "vinai") for h in hops)
        if hops is None:
            uses_m2m = any(
                _hop_engine(a, b) in ("m2m", "vinai") for a, b in (route(src, dst) or [])
            )
        kw = {"hops": hops} if hops is not None else {}
        lbl = _engine_label(hops, src, dst)
        if single and _tried_one:
            break  # 1.6.8.3 du phong: chi 1 duong dich
        _tried_one = True
        _note_tried(lbl)
        for mode in modes or (_M2M_MODES if uses_m2m else _QA_MODES):
            strict, scaled, raw = (tuple(mode) + (False,))[:3]
            if raw:
                kw["raw"] = True
            else:
                kw.pop("raw", None)
            _LAST.impl_sents = None
            try:
                out = _translate_impl(
                    text, src, dst, terms, allow_download, strict=strict, scaled=scaled, **kw
                )
            except OfflineQualityError as e:  # chang giua (duong vong) khong dat
                last_out, last_probs = e.output, list(e.problems) or [str(e)[:200]]
                continue
            except OfflineUnavailableError as e:
                unavail.append(e)
                break
            except Exception as e:
                if not uses_m2m:
                    raise
                # M2M loi (thieu RAM, file hong...) -> duong ke tiep, khong dung job.
                _log_qa(f"M2M100 loi {src}->{dst}: {type(e).__name__}: {str(e)[:200]}")
                unavail.append(OfflineUnavailableError(str(e)[:200]))
                break
            pairs = getattr(_LAST, "impl_sents", None)
            out = offline_quality.repair(out, text, src, dst)
            probs = offline_quality.validate(text, out, src, dst, terms=check_terms)
            if not probs and roundtrip and offline_quality.roundtrip_applies(src):
                # Kiem NGHIA: dich nguoc bang mo hinh khac roi so voi ban goc.
                # (Do that: ban dich sai nghia van qua moi kiem tra so/thuat ngu.)
                try:
                    back, bh = back_translate(out, src, dst, hops)
                except (OfflineQualityError, OfflineUnavailableError):
                    back, bh = None, None
                except Exception as e:  # mo hinh dich nguoc loi: KHONG coi la dat
                    back, bh = "", None
                    _log_qa(f"Dich nguoc loi {dst}->{src}: {type(e).__name__}: {str(e)[:200]}")
                if back is not None:
                    probs = offline_quality.roundtrip_problems(text, back, src)
                    if probs:
                        beng = "+".join(f"{a}>{b}:{e}" for a, b, e in (bh or ()))
                        _log_qa(f"Dich nguoc [{beng}]: {back[:300]!r}")
            if not probs:
                _LAST.engine = lbl
                return out
            last_out, last_probs = out, probs
            if pairs and len(pairs) >= 2:
                _sentence_verdicts(pairs, verdicts, src, dst, check_terms)
            eng = "+".join(f"{a}>{b}:{e}" for a, b, e in hops) if hops else "auto"
            _log_qa(
                f"Ban dich offline {src}->{dst} [{eng}] khong dat kiem tra"
                f" (strict={strict} scaled={scaled} raw={raw}): " + " | ".join(probs)[:400],
            )
    if not last_probs and unavail:
        raise unavail[0]
    err = OfflineQualityError(
        "Bản dịch offline không đạt kiểm tra chất lượng ("
        + "; ".join(last_probs[:4])
        + ") - không dùng bản này, giữ đoạn để dịch lại bằng dịch vụ trực tuyến",
        problems=last_probs,
        output=last_out,
    )
    err.sent_verdicts = verdicts
    raise err


def _norm_sent(x):
    return re.sub(r"\s+", " ", str(x or "")).strip()


def _sentence_verdicts(pairs, verdicts, src, dst, check_terms):
    """§19 OFFSPEED: cham TUNG CAU cua 1 lan dich doan bang dung cong cua dich tung cau
    (repair + sua chinh ta thuat ngu + validate) - KHONG goi mo hinh. Cau da dat o 1 lan dich
    doan bat ky -> True (giu lai cho dich tung cau thu)."""
    from . import offline_quality

    for s_in, s_out in pairs:
        k = _norm_sent(s_in)
        if not k or not re.search(r"[^\W\d_]", k):
            continue
        if verdicts.get(k, (False, None))[0]:
            continue
        o = offline_quality.repair(_fix_term_spelling(s_in, s_out, src, dst), s_in, src, dst)
        p = offline_quality.validate(s_in, o, src, dst, terms=check_terms)
        verdicts[k] = (not p, list(p))


def _translate_impl(
    text, src, dst, terms=None, allow_download=True, strict=False, scaled=True, hops=None, raw=False
):
    """Dich OFFLINE 1 doan text. Giu xuong dong / dong trong.

    terms: {thuat_ngu_nguon: ban_dich} (tu dien chuyen nganh). Moi cau
    duoc KIEM TRA sau khi dich: so phai giu du, thuat ngu phai ra dung
    ban dich trong tu dien; cau nao khong dat -> che so/thuat ngu do
    roi dich lai (ket qua dam bao dung 100%, khong chen chu Viet vao cau
    Anh - mo hinh lam hong cau tron).
    """
    if not text or not text.strip():
        return text
    if not libraries_available():
        raise OfflineUnavailableError("Thiếu thư viện dịch offline (ctranslate2/sentencepiece)")
    if argos_code(src) in ("", "auto"):
        raise OfflineUnavailableError("Dịch offline cần biết ngôn ngữ gốc (chưa nhận diện được)")
    if hops is None:
        hops = _resolve_plan("mixed", src, dst, allow_download)
    if not hops:
        return text  # cung ngon ngu
    if terms and argos_code(dst) != "vi":
        # Tu dien y khoa / logistics la Anh->VIET: ap cho dich ra tieng
        # khac (vd en->ja) se chen chu Viet vao ban Nhat -> khong ap.
        terms = None
    if len(hops) == 2 and terms:
        # Di vong qua tieng Anh (vd ja->en->vi): tu dien chuyen nganh viet
        # theo tieng Anh -> chi khop duoc o chang 2. Dich chang 1 (so/ma
        # van duoc kiem), roi dich chang 2 CO tu dien + kiem thuat ngu.
        mode = ((strict, scaled, raw),)
        mid = _translate_checked(
            text,
            src,
            hops[0][1],
            None,
            allow_download,
            modes=mode,
            plans=[hops[:1]],
            roundtrip=False,
        )
        try:
            return _translate_checked(
                mid,
                hops[1][0],
                dst,
                terms,
                allow_download,
                modes=mode,
                plans=[hops[1:]],
                roundtrip=False,
            )
        finally:
            # §19: cap (cau, ban dich) cua CHANG giua khong phai cua doan goc -> khong cham tung cau
            _LAST.impl_sents = None
    terms = {k.lower(): v for k, v in (terms or {}).items() if k and v}
    if argos_code(src) == "en" and argos_code(dst) == "vi":
        for k, v in _number_phrase_terms(text).items():
            terms.setdefault(k, v)
    masker = _Masker(text)
    masked = masker.mask_slots(text)
    # So co thang (6400万, 64 triệu, 64 million): che va hien lai DUNG cach
    # viet cua ngon ngu dich - mo hinh khong bao gio tu doi thang so (do
    # that: "6400万人" -> "1.7 triệu").
    if (scaled or strict) and not raw:
        masked = masker.mask_scaled(masked, dst)
    if strict and not raw:
        # Lan dich lai sau khi khong dat kiem tra: che MOI so ngay tu dau.
        masked = masker.mask_more(masked, None, numbers=True)
    lines = masked.split("\n")
    plan, sents = [], []  # (line_idx, (start, n) | None)
    for li, line in enumerate(lines):
        if not re.search(r"[^\W\d_]", masker.strip_keys(line)):
            plan.append((li, None))
            continue
        ss = _split_sentences(line.strip())
        plan.append((li, (len(sents), len(ss))))
        sents.extend(ss)

    def _run(batch):
        cur = batch
        for a, b, eng in hops:
            cur = _translate_hop(a, b, cur, masker, eng)
        return cur

    with _lock:
        outs = _run(sents)
        # Kiem tra tung cau: so + thuat ngu. Khong dat -> che roi dich lai,
        # KIEM TRA LAI ban dich moi (do that: lan 2 che "three times" thi
        # mo hinh lai bo mat "daily" ma lan 1 da dung). Vong cuoi che TAT
        # CA thuat ngu + so cua cau: gia tri che di qua _translate_hop (bat
        # buoc giu du ma, khong thi dich tung manh) -> dung 100%.
        acc = {}  # cau -> (thuat ngu da hong cong don, so da hong)
        cur_in = list(sents)  # ban DA CHE thuc su da dua vao mo hinh cho tung cau
        first_outs = list(outs)  # ban dich lan 1 (du ngu canh, chua che thuat ngu)
        pending = [] if raw else list(range(len(sents)))
        for rnd in range(3):
            if not pending:
                break
            redo = []
            for i in pending:
                s_in, s_out = sents[i], outs[i]
                plain_in = masker.strip_keys(s_in)
                plain_out = masker.strip_keys(masker.unmask_terms_only(s_out))
                # So theo GIA TRI (offline_quality): "7日間" -> "seven days",
                # "4,0" -> "4.0", "6400만" -> "64 million" la DUNG; so sanh
                # chuoi chu so cu bat nham -> che so -> mo hinh dich vo cau
                # (do that ko->en 22/11/2026: "3회, 7 Give it a day").
                nums_bad = _sentence_numbers_bad(plain_in, plain_out, src, dst)
                t_bad = _missing_terms(plain_in, masker.unmask(s_out), terms) if terms else {}
                if not (nums_bad or t_bad):
                    continue
                prev_t, prev_n = acc.get(i, ({}, False))
                prev_t = dict(prev_t)
                prev_t.update(t_bad)
                nb = prev_n or nums_bad
                if rnd == 2:
                    prev_t, nb = _terms_subset(plain_in, terms), True
                acc[i] = (prev_t, nb)
                redo.append((i, masker.mask_more(s_in, prev_t, numbers=nb)))
            if not redo:
                break
            fixed = _run([r[1] for r in redo])
            for (i, m_in), out in zip(redo, fixed):
                outs[i] = out
                cur_in[i] = m_in
            pending = [i for i, _ in redo]
        # Cau bi che thuat ngu gan het (vd "ZQ5 impairs ZQ6.") -> mo hinh dich
        # phan con lai KHONG co ngu canh, de ra sai nghia ma cong khong thay
        # (do that 23/11/2026 M2M: "impairs" -> "Đánh giá"; Argos -> "phá
        # hoại"). Kiem do ON DINH: dich them 1 bien the tuong duong ngu phap
        # ("the ZQ5 impairs the ZQ6."); phan chu ngoai ma phai trung nhau,
        # khong thi bo ban dich nay (cong -> duong khac / dich lai online).
        unstable = _starved_unstable(cur_in, outs, masker, src, _run, first_outs)
        if unstable:
            eng = "+".join(f"{a}>{b}:{e}" for a, b, e in hops)
            _log_qa(
                f"Ban dich offline {src}->{dst} [{eng}] cau thieu ngu canh khong on dinh: {unstable}"[
                    :400
                ]
            )
            raise OfflineQualityError(
                "Bản dịch offline không ổn định ở câu bị che gần hết thuật ngữ",
                problems=[
                    f"câu {i + 1}: thiếu ngữ cảnh sau khi che thuật ngữ - bản dịch phần còn lại "
                    f"không ổn định ({a!r} / {b!r})"
                    for i, a, b in unstable
                ],
                output=masker.unmask(" ".join(outs)),
            )
        # Dau ket cau bi mo hinh bo mat (do that M2M: "... ZQ6." -> "... ZQ6")
        # -> cac cau dinh lien nhau. Tra lai dung dau cua cau goc.
        for i, s_in in enumerate(sents):
            outs[i] = _restore_end_punct(s_in, outs[i])
        # Chu dau cau: cau goc viet hoa thi ban dich cung viet hoa (thuat
        # ngu bi che o dau cau tra ve dang thuong: "liều khởi đầu ...").
        for i, s_in in enumerate(sents):
            src_first = re.search(r"[^\W\d_]", masker.unmask(s_in))
            if src_first and src_first.group(0).isupper():
                outs[i] = _cap_first(masker, outs[i])
    out_lines = []
    for li, span in plan:
        if span is None:
            out_lines.append(lines[li])
            continue
        start, n = span
        lead = re.match(r"\s*", lines[li]).group(0)
        out_lines.append(lead + " ".join(x for x in outs[start : start + n] if x))
    # §19 OFFSPEED: giu (cau goc, ban dich cau) cua lan dich nay cho _translate_checked
    # cham TUNG CAU (khong goi mo hinh) - xem _salvage_by_sentence.
    _LAST.impl_sents = [(masker.unmask(sents[i]), masker.unmask(outs[i])) for i in range(len(sents))]
    result = masker.unmask("\n".join(out_lines))
    result = _fix_term_spelling(text, result, src, dst)
    if argos_code(dst) in ("ja", "zh", "zt"):
        # Detok sentencepiece chen dau cach giua chu Nhat/Trung - bo di.
        result = _CJK_SPACE_RE.sub("", result)
    return result


def _edit_distance_le(a, b, k=2):
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] <= k


def _fix_term_spelling(src_text, out, src, dst):
    """Mo hinh hay CHEP NGUYEN cach viet tieng nguon cua ten thuoc/chat
    sang ban dich (do that M2M vi->en: "creatinin clearance"). Neu ban goc
    co dang tieng nguon cua 1 khai niem trong bang thuat ngu (offline_quality
    .MED_TERMS), ban dich co dung dang do (nguyen tu) ma CHUA co dang dung
    cua tieng dich, va hai dang chi khac cach viet (chu Latin, lech <= 2 ky
    tu) -> thay bang dang dung. Khong doan nghia: chi sua chinh ta da biet."""
    try:
        from .offline_quality import MED_TERMS
    except Exception:
        return out
    a, b = argos_code(src), argos_code(dst)
    low_src, low_out = src_text.lower(), out.lower()
    for forms in MED_TERMS.values():
        if a not in forms or b not in forms:
            continue
        good = forms[b][0]
        if not re.fullmatch(r"[A-Za-z][A-Za-z-]*", good):
            continue
        if any(re.search(rf"(?<![\w-]){re.escape(g.lower())}(?![\w-])", low_out) for g in forms[b]):
            continue
        for f in forms[a]:
            fl = f.lower()
            if fl == good.lower() or not re.fullmatch(r"[a-z][a-z-]*", fl):
                continue
            if fl not in low_src or not _edit_distance_le(fl, good.lower()):
                continue
            pat = re.compile(rf"(?<![\w-]){re.escape(fl)}(?![\w-])", re.IGNORECASE)
            out = pat.sub(lambda m, g=good: _cap_like(m.group(0), g), out)
    return out


# ------------------------------------------------------------------ tu kiem ban dong goi
SELFTEST_SENTENCE = (
    "Patients with heart failure and a creatinine clearance below 30 mL/min should "
    "receive 250 mg every 12 hours (ICD-10 I50.9)."
)
# Moi muc la 1 chuoi hoac tuple cac cach viet dung tuong duong: "30 mL/min"
# va "30 mL/phút" deu dung (M2M100 dich don vi sang tieng Viet - CI run #40).
SELFTEST_EXPECT = (
    "suy tim",
    "độ thanh thải creatinin",
    "250 mg",
    ("30 mL/min", "30 mL/phút", "30 ml/phút"),
    "12",
    "I50.9",
)
# M2M100 (chi khi da tai): vi->en truc tiep, qua cong kiem tra.
SELFTEST_M2M_SENTENCE = (
    "Bệnh nhân suy tim có độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi 12 giờ."
)
SELFTEST_M2M_EXPECT = ("heart failure", "creatinine", "30 mL", "250 mg", "12")


def _selftest_missing(out, expect):
    """Muc mong doi nao KHONG co trong ban dich (tuple = chap nhan 1 trong cac cach viet)."""
    low = out.lower()
    miss = []
    for w in expect:
        alts = w if isinstance(w, tuple) else (w,)
        if not any(a.lower() in low for a in alts):
            miss.append(alts[0])
    return miss


def _selftest_gate(src_text, out_text, src, dst):
    """Danh sach van de theo offline_quality.validate (rong = dat)."""
    try:
        from .offline_quality import validate

        return [str(p) for p in validate(src_text, out_text, src, dst)]
    except Exception as e:  # noqa: BLE001
        return [f"gate error {type(e).__name__}: {e}"]


def selftest_main(args):
    """run.py --offline-selftest [file.json]: dich 1 cau y khoa en->vi bang
    mo hinh DONG GOI KEM (allow_download=False, khong mang). Exit 0 khi ban
    dich co du thuat ngu + so lieu; ghi JSON (exe windowed khong co stdout)."""
    from .medical import MEDICAL_GLOSSARY

    out_file = args[0] if args else None
    res = {"ok": False, "sentence": SELFTEST_SENTENCE}
    t0 = time.time()
    try:
        res["model_dir"] = find_model("en", "vi")
        res["installed_pairs"] = installed_pairs()
        out = translate(
            SELFTEST_SENTENCE,
            "en",
            "vi",
            terms={k.lower(): v for k, v in MEDICAL_GLOSSARY.items()},
            allow_download=False,
        )
        res["output"] = out
        missing = _selftest_missing(out, SELFTEST_EXPECT)
        res["missing"] = missing
        # Cung cong kiem tra chat luong ma app dung that (so, lieu, ma ICD...).
        res["gate_problems"] = _selftest_gate(SELFTEST_SENTENCE, out, "en", "vi")
        res["ok"] = not missing and not res["gate_problems"] and out.strip() != SELFTEST_SENTENCE
        res["m2m_dir"] = find_m2m()
        if res["m2m_dir"]:
            t1 = time.time()
            m = {"sentence": SELFTEST_M2M_SENTENCE}
            try:
                m_out = _translate_checked(
                    SELFTEST_M2M_SENTENCE, "vi", "en", None, False, plans=[(("vi", "en", "m2m"),)]
                )
                m["output"] = m_out
                m["missing"] = _selftest_missing(m_out, SELFTEST_M2M_EXPECT)
                m["gate_problems"] = _selftest_gate(SELFTEST_M2M_SENTENCE, m_out, "vi", "en")
                m["ok"] = not m["missing"] and not m["gate_problems"]
            except Exception as e:  # noqa: BLE001
                m["ok"], m["error"] = False, f"{type(e).__name__}: {e}"
            m["seconds"] = round(time.time() - t1, 2)
            res["m2m"] = m
            res["ok"] = res["ok"] and m["ok"]
        import ctranslate2

        res["ctranslate2"] = ctranslate2.__version__
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
    res["seconds"] = round(time.time() - t0, 2)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if out_file:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(text)
    try:
        print(text)
    except Exception:  # noqa: BLE001
        pass
    return 0 if res["ok"] else 1
