"""Kho mo hinh dich offline - TAI KHI CAN (N5, user 2026-11-24 23:07).

Tu v1.6.7 KHONG mo hinh dich offline nao duoc dong goi trong Setup/ZIP
(VinAI en<->vi, Argos/OPUS-MT, M2M100). Nguoi dung bam tai 1 lan trong app;
mo hinh nam o thu muc DU LIEU (config.BASE_DIR/offline_models - H11: canh exe
voi ban ZIP, %LOCALAPPDATA%\\Programs\\SachDichPro\\offline_models voi ban cai
rieng, %LOCALAPPDATA%\\SachDichPro\\data\\offline_models voi ban cai moi user)
- KHONG BAO GIO trong _internal nen cap nhat app khong dong toi.

API cho GUI (an toan goi tu luong nen; moi ham KHONG chan luong Tk neu chay
trong thread rieng):

    list_pairs()                         -> [dict]   trang thai tung goi
    get(pkg_id)                          -> dict     1 goi
    download(pkg_id, on_progress=None, cancel=None) -> duong dan da cai
    delete(pkg_id)                       -> True/False
    verify(pkg_id)                       -> (ok, [van de])  (kiem SHA-256 day du)
    ensure_model_for(src, dst)           -> dict     can tai gi de dich offline src->dst
    migrate_legacy()                     -> [dong log] giu/chep mo hinh cu, KHONG xoa
    fetch_manifest(), check_manifest(m)  -> doi chieu manifest kho cong khai voi ghim

Bat bien an toan:
  * Moi file tai ve deu kiem KICH THUOC + SHA-256 da GHIM trong ma nguon
    (app/model_pins.py, offline_mt.M2M_FILES, OPUS_MT_FALLBACK, KNOWN_SHA256).
    Nguon chua ghim (sha256 None) -> TU CHOI, chuyen nguon ke tiep.
  * Tai tiep khi dut (HTTP Range), file tam nam trong
    offline_models/.<id>.download/ - bam Huy/mat mang van GIU phan da tai.
  * Cai NGUYEN TU: giai nen vao thu muc tam canh dich, kiem tra, roi doi ten.
    Ban cu (neu co) chi bi thay SAU khi ban moi da dat.
  * Khong mang -> NoNetworkError ro rang, khong mat gi (mo hinh da co + phan
    da tai giu nguyen).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tarfile
import threading
import time
import zipfile

from . import config, model_pins
from . import offline_mt as om

RECEIPT = "sdp-model.json"
MODELS_BASE_URL = model_pins.MODELS_RELEASE_BASE
MANIFEST_URL = MODELS_BASE_URL + model_pins.MANIFEST_NAME
# GitHub Release: moi asset < 2 GiB; workflow chia file > PART_LIMIT thanh phan.
PART_LIMIT = 1_900_000_000
DISK_MARGIN = 200 * 1024 * 1024
_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_data")

# ------------------------------------------------------------------ nguon VinAI cong khai
# Do that 2026-11-24 (n5/probe): kho HF cong khai handez911/vinai-translate-*-ct2-int8
# (khong khoa, khong dang nhap) chua model.bin CT2 int8 TRUNG TUNG BYTE voi ban
# chung ta tu chuyen doi tu vinai/vinai-translate-*-v2 (SHA-256 model.bin khop
# 6ccfe7a1... / b66cca6c...). Giay phep goc AGPL-3.0 -> phan phoi lai hop le.
# Ghim commit + SHA-256 tarball + SHA-256 model.bin ben trong. sentencepiece lay
# tu kho GOC vinai (ghim commit); config.json + shared_vocabulary.json (1 MB, do
# trinh chuyen doi CT2 sinh ra, giong het 2 chieu) DONG GOI SAN trong app.
_HF = "https://huggingface.co/"
VINAI_SPM = (1411795, "cdbd2277deee13a943b702c0131ea9034d00c2288f332ee0c5fea520b07ea936")
VINAI_CFG = (221, "75cb8ac87f87dd3160136c4ddc038bf8018c34f4d222fb7e2f8fca579ba1714a")
VINAI_VOCAB = (1086055, "6ca362fcefd87e567384e0d0649d3ca3493f4ff1675e3497080c73ad310ab802")
VINAI_MODEL_BIN = {
    "vinai_en_vi": (432069826, "6ccfe7a10e46c94cb71c0c515db7ec6b02ec9f155ac51817f8931bf2fd0bd762"),
    "vinai_vi_en": (432069826, "b66cca6cc2780b83df6696bc9fbda3603d00261e437d233acb02da136ab36874"),
}
VINAI_HF_FALLBACK = {
    "vinai_en_vi": {
        "tar": _HF + "handez911/vinai-translate-en2vi-ct2-int8/resolve/"
        "523d4253d487a16959a0eeccc956abc5f6713259/vinai-translate-en2vi-ct2-int8.tar.gz",
        "tar_size": 384466770,
        "tar_sha256": "aa27e597dfcebbf58728eaff0188b36640cae6ffad365ab3ff04a6928461692e",
        "spm": _HF + "vinai/vinai-translate-en2vi-v2/resolve/"
        "82f8c91bd22e82085186b45a8a76373f5a79f667/sentencepiece.bpe.model",
    },
    "vinai_vi_en": {
        "tar": _HF + "handez911/vinai-translate-vi2en-ct2-int8/resolve/"
        "7e8c3aa1cd797c7193cb9f0da8488b83090562a7/vinai-translate-vi2en-ct2-int8.tar.gz",
        "tar_size": 389030328,
        "tar_sha256": "449e79b5562644f98ebe2cb57c352f3b62d63c1d967227bc0405bcae06deed7d",
        "spm": _HF + "vinai/vinai-translate-vi2en-v2/resolve/"
        "ae7baa85da07dbe8e23ac26a9f5ef560c17e2138/sentencepiece.bpe.model",
    },
}


# ------------------------------------------------------------------ loi
class ModelStoreError(om.OfflineUnavailableError):
    """Loi kho mo hinh; i18n_key/i18n_kw cho GUI hien 3 ngon ngu."""

    i18n_key = "model_dl_failed"

    def __init__(self, msg, i18n_key=None, **kw):
        super().__init__(msg)
        if i18n_key:
            self.i18n_key = i18n_key
        self.i18n_kw = kw


class NoNetworkError(ModelStoreError):
    i18n_key = "model_dl_no_network"


class IntegrityError(ModelStoreError):
    i18n_key = "model_dl_integrity"


class NotPinnedError(ModelStoreError):
    i18n_key = "model_dl_not_pinned"


class DiskSpaceError(ModelStoreError):
    i18n_key = "model_dl_disk_space"


class AlreadyDownloading(ModelStoreError):
    i18n_key = "model_dl_busy"


DownloadCancelled = om.DownloadCancelled


# ------------------------------------------------------------------ danh muc
def _pkg(pid, kind, src, dst, dirname, name, licence, size, upstream):
    return {
        "id": pid,
        "kind": kind,
        "src": src,
        "dst": dst,
        "dirname": dirname,
        "name": name,
        "licence": licence,
        "download_bytes": size,
        "upstream": upstream,
    }


def catalog():
    """Danh muc goi co the tai (thu tu = thu tu hien trong Cai dat)."""
    out = []
    for pid, (a, b) in (("vinai_en_vi", ("en", "vi")), ("vinai_vi_en", ("vi", "en"))):
        out.append(
            _pkg(
                pid,
                "vinai",
                a,
                b,
                om.VINAI_DIRS[f"{a}_{b}"],
                om.VINAI_NAME,
                "AGPL-3.0",
                _repo_size(pid) or VINAI_HF_FALLBACK[pid]["tar_size"] + VINAI_SPM[0],
                VINAI_HF_FALLBACK[pid]["spm"].rsplit("/resolve/", 1)[0],
            )
        )
    for a, b in (("en", "vi"), ("vi", "en")):
        fname = f"translate-{a}_{b}-1_9.argosmodel"
        out.append(
            _pkg(
                f"argos_{a}_{b}",
                "argos",
                a,
                b,
                f"{a}_{b}",
                f"Argos Translate {a}→{b} 1.9 (OPUS-MT)",
                "CC-BY-4.0",
                _repo_size(f"argos_{a}_{b}") or om.KNOWN_SIZES[fname],
                "https://www.argosopentech.com/argospm/index/",
            )
        )
    out.append(
        _pkg(
            "m2m100",
            "m2m",
            "*",
            "*",
            om.M2M_DIRNAME,
            om.M2M_NAME,
            "MIT",
            om.M2M_TOTAL_BYTES,
            om.M2M_BASE_URL.rsplit("/resolve/", 1)[0],
        )
    )
    for key, info in om.OPUS_MT_FALLBACK.items():
        a, b = key.split("_")
        out.append(
            _pkg(
                f"opus_{key}",
                "opus",
                a,
                b,
                key,
                info["name"],
                "CC-BY-4.0",
                info["size"],
                info["url"],
            )
        )
    return out


def ocr_catalog():
    """OCRV (v1.6.7): goi mo hinh doc lai trang (muc OCR "Kỹ nhất"). RIENG voi
    catalog() (Cai dat -> Dich offline chi liet ke mo hinh DICH). Moi goi = 2 file
    GGUF tai TRUC TIEP (khong zip), ghim kich thuoc + SHA-256 (app/ocr_vlm.MODELS).
    Khong lien quan che do chi-dich-online: day la OCR, khong phai dich."""
    from . import ocr_vlm

    out = []
    for key, m in ocr_vlm.MODELS.items():
        pkg = _pkg(
            m["pkg"],
            "ocr_vlm",
            "*",
            "*",
            m["pkg"],
            m["name"],
            m["licence"],
            int(m["model"][1]) + int(m["mmproj"][1]),
            f"{_HF}{m['hf_repo']}/tree/{m['hf_commit']}",
        )
        pkg["vlm_key"] = key
        pkg["files"] = {m["model"][0]: (int(m["model"][1]), m["model"][2]),
                        m["mmproj"][0]: (int(m["mmproj"][1]), m["mmproj"][2])}
        pkg["hf_base"] = f"{_HF}{m['hf_repo']}/resolve/{m['hf_commit']}/"
        out.append(pkg)
    return out


def list_ocr():
    """Trang thai cac goi OCR (giong list_pairs)."""
    return [_status(p) for p in ocr_catalog()]


def _catalog_map():
    return {p["id"]: p for p in catalog() + ocr_catalog()}


def _repo_pin(pid):
    pin = model_pins.PINS.get(pid)
    if not pin or not pin.get("sha256") or not pin.get("size"):
        return None
    return pin


def _repo_size(pid):
    pin = _repo_pin(pid)
    return int(pin["size"]) if pin else 0


# ------------------------------------------------------------------ thu muc
def models_root():
    """Thu muc mo hinh GHI DUOC (du lieu nguoi dung, song qua moi lan cap nhat)."""
    return om.user_models_dir()


def _legacy_dirs():
    """Noi mo hinh DONG GOI cu co the con nam (chi doc): _internal/offline_models
    cua ban dang chay (ban v1.6.6) va thu muc ban cu .old sau lan swap ZIP."""
    out = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        out.append(os.path.join(meipass, om.MODELS_DIRNAME))
    inst = getattr(config, "INSTALL_DIR", None)
    if inst:
        out.append(os.path.join(inst, "_internal", om.MODELS_DIRNAME))
        out.append(os.path.join(inst + ".old", "_internal", om.MODELS_DIRNAME))
        out.append(os.path.join(inst + ".old", om.MODELS_DIRNAME))
        out.append(os.path.join(inst, om.MODELS_DIRNAME))
    env = os.environ.get("SACHDICH_OFFLINE_MODELS")
    if env:
        out.append(env)
    root = os.path.realpath(models_root())
    seen, res = set(), []
    for d in out:
        r = os.path.realpath(d)
        if r != root and r not in seen:
            seen.add(r)
            res.append(d)
    return res


def _required(pkg):
    k = pkg["kind"]
    if k == "vinai":
        return {f: None for f in om.VINAI_FILES}
    if k == "m2m":
        return {n: v[0] for n, v in om.M2M_FILES.items() if n != "README.md"}
    if k == "ocr_vlm":
        return {n: v[0] for n, v in pkg["files"].items()}
    return {"model/model.bin": None, "sentencepiece.model": None}


def _read_receipt(path):
    try:
        with open(os.path.join(path, RECEIPT), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data.get("files"), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def _dir_state(pkg, path):
    """'installed' | 'corrupt' | None (khong co) - KHONG bam SHA (nhanh)."""
    if not os.path.isdir(path):
        return None
    rec = _read_receipt(path)
    try:
        if rec:
            for rel, (size, _sha) in rec["files"].items():
                fp = os.path.join(path, *rel.split("/"))
                if not os.path.isfile(fp) or os.path.getsize(fp) != int(size):
                    return "corrupt"
        for rel, size in _required(pkg).items():
            fp = os.path.join(path, *rel.split("/"))
            if not os.path.isfile(fp) or (size is not None and os.path.getsize(fp) != size):
                return "corrupt"
        if pkg["kind"] in ("argos", "opus") and not om._valid_model_dir(path):
            return "corrupt"
        if pkg["kind"] == "vinai" and os.path.getsize(os.path.join(path, "model.bin")) < (
            om._MIN_MODEL_BIN_BYTES
        ):
            return "corrupt"
    except OSError:
        return "corrupt"
    return "installed"


# ------------------------------------------------------------------ trang thai
_LOCK = threading.Lock()
_ACTIVE = {}  # pid -> {"done": int, "total": int}


def _partial_bytes(pid):
    d = os.path.join(models_root(), f".{pid}.download")
    total = 0
    try:
        for n in os.listdir(d):
            try:
                total += os.path.getsize(os.path.join(d, n))
            except OSError:
                pass
    except OSError:
        pass
    return total


def _status(pkg):
    st = {
        "id": pkg["id"],
        "src": pkg["src"],
        "dst": pkg["dst"],
        "kind": pkg["kind"],
        "name": pkg["name"],
        "licence": pkg["licence"],
        "size_bytes": pkg["download_bytes"],
        "status": "missing",
        "pct": None,
        "path": None,
        "location": None,  # "user" | "legacy"
        "resumable_bytes": 0,
    }
    with _LOCK:
        act = dict(_ACTIVE.get(pkg["id"]) or {})
    user_path = os.path.join(models_root(), pkg["dirname"])
    us = _dir_state(pkg, user_path)
    if us == "installed":
        st.update(status="installed", path=user_path, location="user")
    else:
        for d in _legacy_dirs():
            p = os.path.join(d, pkg["dirname"])
            if _dir_state(pkg, p) == "installed":
                st.update(status="installed", path=p, location="legacy")
                break
        else:
            if us == "corrupt":
                st.update(status="corrupt", path=user_path, location="user")
    if act:
        total = act.get("total") or pkg["download_bytes"] or 0
        st["status"] = "downloading"
        st["pct"] = round(100.0 * act.get("done", 0) / total, 1) if total else 0.0
    elif st["status"] != "installed":
        st["resumable_bytes"] = _partial_bytes(pkg["id"])
    return st


def list_pairs():
    """Trang thai moi goi trong danh muc: dict {id, src, dst, kind, name,
    licence, size_bytes, status: missing|downloading|installed|corrupt,
    pct (khi downloading), path, location, resumable_bytes}."""
    return [_status(p) for p in catalog()]


def get(pkg_id):
    pkg = _catalog_map().get(pkg_id)
    if not pkg:
        raise ModelStoreError(f"Không có gói mô hình '{pkg_id}'", "model_unknown", id=pkg_id)
    return _status(pkg)


# ------------------------------------------------------------------ tai ve
def _is_network_error(e):
    s = f"{type(e).__name__} {e}".lower()
    return any(
        k in s
        for k in (
            "connectionerror",
            "connection refused",
            "name or service",
            "getaddrinfo",
            "nodename",
            "temporary failure in name",
            "max retries",
            "timed out",
            "timeout",
            "network is unreachable",
            "no route to host",
        )
    )


def _free_bytes(path):
    try:
        os.makedirs(path, exist_ok=True)
        return shutil.disk_usage(path).free
    except OSError:
        return None


def _sha256(path):
    return om._sha256(path)


def _fetch(url, dest, size, sha, progress, cancel):
    """1 file, tai tiep, kiem kich thuoc + SHA-256 (offline_mt._fetch)."""
    if not sha or not size:
        raise NotPinnedError(f"nguồn chưa ghim SHA-256: {url}", url=url)
    if os.path.isfile(dest) and os.path.getsize(dest) == size and _sha256(dest) == sha:
        progress(size)
        return
    om._fetch(
        url,
        dest,
        "model",
        expect_size=size,
        expect_sha=sha,
        max_bytes=size + 1024,
        notify=lambda _p, got, _t: progress(got),
        cancel=cancel,
    )
    progress(size)


def _safe_members_zip(z):
    for info in z.infolist():
        n = info.filename.replace("\\", "/")
        if n.startswith("/") or ".." in n.split("/") or re.match(r"^[A-Za-z]:", n):
            raise IntegrityError(f"đường dẫn lạ trong gói: {n}")
        yield info, n


def _write_receipt(path, pkg, source, files=None):
    rec_files = {}
    for root, _dirs, names in os.walk(path):
        for n in names:
            if n == RECEIPT:
                continue
            fp = os.path.join(root, n)
            rel = os.path.relpath(fp, path).replace(os.sep, "/")
            if files and rel in files:
                rec_files[rel] = [int(files[rel][0]), files[rel][1]]
            else:
                rec_files[rel] = [os.path.getsize(fp), _sha256(fp)]
    with open(os.path.join(path, RECEIPT), "w", encoding="utf-8") as f:
        json.dump(
            {
                "id": pkg["id"],
                "name": pkg["name"],
                "licence": pkg["licence"],
                "source": source,
                "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "app_version": getattr(config, "VERSION", ""),
                "files": rec_files,
            },
            f,
            ensure_ascii=False,
            indent=1,
        )


def _check_files(path, files):
    """files: {rel: [size, sha]} -> danh sach van de (rong = dat)."""
    bad = []
    for rel, (size, sha) in files.items():
        fp = os.path.join(path, *rel.split("/"))
        if not os.path.isfile(fp):
            bad.append(f"thiếu {rel}")
        elif os.path.getsize(fp) != int(size):
            bad.append(f"sai kích thước {rel}")
        elif sha and _sha256(fp) != sha:
            bad.append(f"sai SHA-256 {rel}")
    return bad


def _install_dir(staging, pkg, source, files=None):
    """Doi ten NGUYEN TU staging -> <root>/<dirname>; ban cu chi bi bo SAU khi
    ban moi da vao cho (loi giua chung -> tra ban cu ve)."""
    root = models_root()
    final = os.path.join(root, pkg["dirname"])
    _write_receipt(staging, pkg, source, files)
    if _dir_state(pkg, staging) != "installed":
        raise IntegrityError("gói sau khi giải nén không đủ file mô hình")
    om.unload_all()
    old = None
    if os.path.isdir(final):
        old = os.path.join(root, f".{pkg['dirname']}.old-{int(time.time())}")
        os.replace(final, old)
    try:
        os.replace(staging, final)
    except OSError:
        if old:
            os.replace(old, final)
        raise
    if old:
        shutil.rmtree(old, ignore_errors=True)
    return final


def _download_repo_asset(pkg, pin, dl_dir, progress, cancel):
    """Release models-v1 cua kho cong khai SachDichPro: zip (co the chia phan) da ghim."""
    asset = pin["asset"]
    parts = pin.get("parts") or []
    arch = os.path.join(dl_dir, asset)
    have_arch = (
        os.path.isfile(arch)
        and os.path.getsize(arch) == int(pin["size"])
        and _sha256(arch) == pin["sha256"]
    )
    if have_arch:  # da ghep/tai xong o lan truoc (bi dung luc giai nen)
        progress(int(pin["size"]))
    elif parts:
        base = 0
        paths = []
        for part in parts:
            p = os.path.join(dl_dir, part["name"])
            _fetch(
                MODELS_BASE_URL + part["name"],
                p,
                int(part["size"]),
                part["sha256"],
                lambda got, b=base: progress(b + got),
                cancel,
            )
            base += int(part["size"])
            paths.append(p)
        # Ghep an toan (N6, app/asset_parts.py): kiem SHA tung phan + ca file,
        # fsync, doi ten nguyen tu; phan hong -> xoa rieng phan do de tai lai.
        from . import asset_parts

        try:
            asset_parts.assemble(
                paths, arch, int(pin["size"]), pin["sha256"], parts=parts,
                cancel=(cancel.is_set if cancel is not None else None),
            )
        except asset_parts.AssetPartsError as e:
            idx = getattr(e, "part_index", None)
            if idx is not None and 0 <= idx < len(paths):
                try:
                    os.remove(paths[idx])
                except OSError:
                    pass
            raise IntegrityError(f"ghép các phần lỗi: {e}") from e
        for p in paths:
            os.remove(p)
    else:
        _fetch(MODELS_BASE_URL + asset, arch, int(pin["size"]), pin["sha256"], progress, cancel)
    staging = os.path.join(models_root(), f".{pkg['id']}.staging")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    try:
        with zipfile.ZipFile(arch) as z:
            bad = z.testzip()
            if bad:
                raise IntegrityError(f"gói hỏng (CRC sai ở {bad})")
            for info, n in _safe_members_zip(z):
                if info.is_dir():
                    continue
                rel = n.split("/", 1)[1] if n.startswith(pkg["dirname"] + "/") else n
                out = os.path.join(staging, *rel.split("/"))
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(info) as fi, open(out, "wb") as fo:
                    shutil.copyfileobj(fi, fo, 1 << 20)
        files = pin.get("files") or {}
        bad = _check_files(staging, files) if files else []
        if bad:
            raise IntegrityError("; ".join(bad[:4]))
        path = _install_dir(staging, pkg, MODELS_BASE_URL + asset, files or None)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    os.remove(arch)
    return path


def _download_ocr_vlm(pkg, base_url, dl_dir, progress, cancel):
    """2 file GGUF -> dl_dir (tai tiep, kiem size + SHA tung file) -> staging ->
    cai NGUYEN TU. File do/hong khong bao gio nam trong thu muc da cai."""
    done = 0
    got = {}
    for name, (size, sha) in pkg["files"].items():
        dest = os.path.join(dl_dir, name)
        _fetch(base_url + name, dest, int(size), sha, lambda g, b=done: progress(b + g), cancel)
        done += int(size)
        got[name] = dest
    staging = os.path.join(models_root(), f".{pkg['id']}.staging")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    try:
        for name, fp in got.items():
            os.replace(fp, os.path.join(staging, name))
        files = {n: [int(v[0]), v[1]] for n, v in pkg["files"].items()}
        bad = _check_files(staging, {n: [v[0], None] for n, v in files.items()})
        if bad:
            raise IntegrityError("; ".join(bad[:4]))
        return _install_dir(staging, pkg, base_url, files)
    except Exception:
        # Tra file (da kiem SHA) ve dl_dir de lan sau khong phai tai lai.
        for name in pkg["files"]:
            sp = os.path.join(staging, name)
            if os.path.isfile(sp):
                try:
                    os.replace(sp, os.path.join(dl_dir, name))
                except OSError:
                    pass
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _download_vinai_hf(pkg, dl_dir, progress, cancel):
    """Nguon cong khai thu 2 cho VinAI: tarball HF (model.bin) + spm goc + 2 file
    nho dong goi san. Moi file deu ghim SHA-256."""
    src = VINAI_HF_FALLBACK[pkg["id"]]
    tar = os.path.join(dl_dir, "model.tar.gz")
    spm = os.path.join(dl_dir, "sentencepiece.bpe.model")
    _fetch(src["spm"], spm, VINAI_SPM[0], VINAI_SPM[1], progress, cancel)
    base = VINAI_SPM[0]
    _fetch(
        src["tar"],
        tar,
        src["tar_size"],
        src["tar_sha256"],
        lambda got: progress(base + got),
        cancel,
    )
    staging = os.path.join(models_root(), f".{pkg['id']}.staging")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    want_size, want_sha = VINAI_MODEL_BIN[pkg["id"]]
    try:
        with tarfile.open(tar, "r:gz") as t:
            member = next(
                (
                    m
                    for m in t.getmembers()
                    if m.isfile()
                    and m.name.rsplit("/", 1)[-1] == "model.bin"
                    and m.size == want_size
                ),
                None,
            )
            if member is None:
                raise IntegrityError("tarball không có model.bin đúng kích thước")
            with t.extractfile(member) as fi, open(
                os.path.join(staging, "model.bin"), "wb"
            ) as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
        shutil.copyfile(spm, os.path.join(staging, "sentencepiece.bpe.model"))
        shutil.copyfile(
            os.path.join(_DATA_DIR, "vinai_config.json"), os.path.join(staging, "config.json")
        )
        shutil.copyfile(
            os.path.join(_DATA_DIR, "vinai_shared_vocabulary.json"),
            os.path.join(staging, "shared_vocabulary.json"),
        )
        files = {
            "model.bin": [want_size, want_sha],
            "sentencepiece.bpe.model": list(VINAI_SPM),
            "config.json": list(VINAI_CFG),
            "shared_vocabulary.json": list(VINAI_VOCAB),
        }
        bad = _check_files(staging, files)
        if bad:
            raise IntegrityError("; ".join(bad[:4]))
        path = _install_dir(staging, pkg, src["tar"], files)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    for p in (tar, spm):
        try:
            os.remove(p)
        except OSError:
            pass
    return path


def _download_m2m(pkg, dl_dir, progress, cancel):
    base = 0
    for name in sorted(om.M2M_FILES, key=lambda n: om.M2M_FILES[n][0]):
        size, sha = om.M2M_FILES[name]
        _fetch(
            om.M2M_BASE_URL + name,
            os.path.join(dl_dir, name),
            size,
            sha,
            lambda got, b=base: progress(b + got),
            cancel,
        )
        base += size
    staging = os.path.join(models_root(), f".{pkg['id']}.staging")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    files = {n: list(v) for n, v in om.M2M_FILES.items()}
    try:
        for name in om.M2M_FILES:
            os.replace(os.path.join(dl_dir, name), os.path.join(staging, name))
        with open(os.path.join(staging, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(
                {"engine": "m2m100", "source": om.M2M_BASE_URL, "license": "MIT",
                 "name": om.M2M_NAME},
                f,
            )
        return _install_dir(staging, pkg, om.M2M_BASE_URL, files)
    except Exception:
        # tra file ve thu muc tai (khong mat phan da tai)
        for name in om.M2M_FILES:
            s = os.path.join(staging, name)
            if os.path.isfile(s):
                os.replace(s, os.path.join(dl_dir, name))
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _download_legacy_pair(pkg, progress, cancel):
    """Argos/OPUS-MT qua bo tai cu da kiem chung (nhieu nguon, ghim SHA)."""
    old = os.path.join(models_root(), pkg["dirname"])
    keep = None
    if os.path.isdir(old):  # ban hong: de sang ben, chi bo khi ban moi dat
        keep = old + f".bad-{int(time.time())}"
        os.replace(old, keep)
    try:
        path = om.download_pair(
            pkg["src"], pkg["dst"], notify=lambda _p, got, _t: progress(max(got, 0)),
            cancel=cancel,
        )
    except Exception:
        if keep and not os.path.isdir(old):
            os.replace(keep, old)
        raise
    if keep:
        shutil.rmtree(keep, ignore_errors=True)
    _write_receipt(path, pkg, "argos-index/opus-mt")
    return path


def _sources(pkg):
    """[(nhan, ham)] theo thu tu uu tien."""
    out = []
    if pkg["kind"] == "ocr_vlm":
        # Nguon 1: release models-v1 cua kho cong khai; nguon 2: Hugging Face ghim
        # commit. CUNG kich thuoc + SHA-256 -> file nao sai deu bi bo.
        return [("GitHub SachDichPro (models-v1)", "ocr_repo"), ("Hugging Face (ghim commit)", "ocr_hf")]
    pin = model_pins.PINS.get(pkg["id"])
    if pin is not None:
        out.append(("GitHub SachDichPro (models-v1)", "repo"))
    if pkg["kind"] == "vinai":
        out.append(("Hugging Face (VinAI CT2)", "vinai_hf"))
    elif pkg["kind"] == "m2m":
        out.append(("Hugging Face (M2M100)", "m2m"))
    else:
        out.append(("Argos/OPUS-MT", "legacy"))
    return out


def download(pkg_id, on_progress=None, cancel=None):
    """Tai + cai 1 goi. on_progress(done_bytes, total_bytes) goi tu luong tai;
    cancel: threading.Event (set -> DownloadCancelled, phan da tai duoc GIU).
    Tra duong dan da cai. Loi: NoNetworkError / IntegrityError / DiskSpaceError
    / AlreadyDownloading / ModelStoreError (moi loi deu co i18n_key)."""
    pkg = _catalog_map().get(pkg_id)
    if not pkg:
        raise ModelStoreError(f"Không có gói mô hình '{pkg_id}'", "model_unknown", id=pkg_id)
    cur = _status(pkg)
    if cur["status"] == "installed" and cur["location"] == "user":
        return cur["path"]
    total = pkg["download_bytes"] or 0
    with _LOCK:
        if pkg_id in _ACTIVE:
            raise AlreadyDownloading(f"Gói {pkg_id} đang được tải", id=pkg_id)
        _ACTIVE[pkg_id] = {"done": 0, "total": total}
    try:
        root = models_root()
        free = _free_bytes(root)
        # ocr_vlm: file GGUF chuyen nguyen (khong giai nen) -> chi can 1x.
        need = (1 if pkg["kind"] == "ocr_vlm" else 2) * total + DISK_MARGIN - _partial_bytes(pkg_id)
        if free is not None and free < need:
            raise DiskSpaceError(
                f"Ổ đĩa còn {free // 2**20} MB, cần khoảng {need // 2**20} MB để tải {pkg['name']}",
                free_mb=free // 2**20,
                need_mb=need // 2**20,
            )
        dl_dir = os.path.join(root, f".{pkg_id}.download")
        os.makedirs(dl_dir, exist_ok=True)

        def progress(done):
            done = min(int(done), total) if total else int(done)
            with _LOCK:
                if pkg_id in _ACTIVE:
                    _ACTIVE[pkg_id]["done"] = done
            if on_progress:
                try:
                    on_progress(done, total)
                except Exception:
                    pass

        tried = []
        for label, how in _sources(pkg):
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled("đã hủy tải")
            try:
                if how == "repo":
                    pin = _repo_pin(pkg_id)
                    if not pin:
                        raise NotPinnedError("bản phát hành mô hình models-v1 chưa được ghim SHA-256")
                    path = _download_repo_asset(pkg, pin, dl_dir, progress, cancel)
                elif how in ("ocr_repo", "ocr_hf"):
                    base = MODELS_BASE_URL if how == "ocr_repo" else pkg["hf_base"]
                    path = _download_ocr_vlm(pkg, base, dl_dir, progress, cancel)
                elif how == "vinai_hf":
                    path = _download_vinai_hf(pkg, dl_dir, progress, cancel)
                elif how == "m2m":
                    path = _download_m2m(pkg, dl_dir, progress, cancel)
                else:
                    path = _download_legacy_pair(pkg, progress, cancel)
                shutil.rmtree(dl_dir, ignore_errors=True)
                om._log("INFO", f"Đã cài mô hình {pkg_id} từ {label}")
                progress(total)
                return path
            except DownloadCancelled:
                raise
            except Exception as e:
                tried.append((label, e))
                om._log("WARNING", f"Tải {pkg_id} từ {label} lỗi: {str(e)[:200]}")
        real = [(lbl, e) for lbl, e in tried if not isinstance(e, NotPinnedError)]
        detail = "; ".join(f"{lbl}: {str(e)[:120]}" for lbl, e in tried)[:500]
        if real and all(_is_network_error(e) for _l, e in real):
            raise NoNetworkError(
                f"Không kết nối được máy chủ tải mô hình ({detail}). Kiểm tra mạng rồi bấm "
                "tải lại - ứng dụng tải tiếp từ chỗ dừng, mô hình đã có không bị ảnh hưởng.",
                id=pkg_id,
            )
        if real and all(isinstance(e, (IntegrityError, om.DownloadSourceError)) and
                        "SHA-256" in str(e) for _l, e in real):
            raise IntegrityError(f"File tải về sai mã kiểm tra ({detail})", id=pkg_id)
        raise ModelStoreError(
            f"Chưa tải được {pkg['name']} ({detail}). Bấm tải lại để thử tiếp.",
            id=pkg_id,
            detail=detail,
        )
    finally:
        with _LOCK:
            _ACTIVE.pop(pkg_id, None)


def delete(pkg_id):
    """Xoa goi da tai (chi trong thu muc du lieu - KHONG dong toi ban dong goi/cu)
    + phan dang tai do. True neu co xoa."""
    pkg = _catalog_map().get(pkg_id)
    if not pkg:
        raise ModelStoreError(f"Không có gói mô hình '{pkg_id}'", "model_unknown", id=pkg_id)
    with _LOCK:
        if pkg_id in _ACTIVE:
            raise AlreadyDownloading(f"Gói {pkg_id} đang được tải", id=pkg_id)
    om.unload_all()
    root = models_root()
    did = False
    path = os.path.join(root, pkg["dirname"])
    if os.path.isdir(path):
        trash = os.path.join(root, f".trash-{pkg['dirname']}-{int(time.time() * 1000)}")
        os.replace(path, trash)
        shutil.rmtree(trash, ignore_errors=True)
        did = True
    dl = os.path.join(root, f".{pkg_id}.download")
    if os.path.isdir(dl):
        shutil.rmtree(dl, ignore_errors=True)
        did = True
    return did


def verify(pkg_id):
    """Kiem tra DAY DU (SHA-256 tung file theo bien lai). (ok, [van de])."""
    st = get(pkg_id)
    if st["status"] != "installed":
        return False, [st["status"]]
    rec = _read_receipt(st["path"])
    if not rec:
        return True, []  # mo hinh cu khong bien lai: da qua kiem tra cau truc
    bad = _check_files(st["path"], rec["files"])
    return not bad, bad


# ------------------------------------------------------------------ N3: can gi de dich offline
def _hop_pkg(a, b):
    key = f"{a}_{b}"
    if key in om.VINAI_DIRS:
        return f"vinai_{key}"
    if key in ("en_vi", "vi_en"):
        return f"argos_{key}"
    if key in om.OPUS_MT_FALLBACK:
        return f"opus_{key}"
    return None


def _hop_ready(a, b):
    return bool(om.find_vinai(a, b) or om.find_model(a, b))


def ensure_model_for(src, dst):
    """KHONG tai gi - chi cho biet. {ready, route:[(a,b)], missing:[id],
    download_bytes, optional:[id], index_pairs:[(a,b)]}. index_pairs = chang
    chi co trong chi muc Argos (kich thuoc chua biet truoc, offline_mt tu tai)."""
    s, d = om.argos_code(src), om.argos_code(dst)
    res = {"ready": False, "route": [], "missing": [], "download_bytes": 0, "optional": [],
           "index_pairs": [], "src": s, "dst": d}
    if not s or s == "auto" or s == d:
        return res
    if s != "en" and d != "en":
        direct_known = _hop_pkg(s, d) or _hop_ready(s, d)
        route = [(s, d)] if direct_known else [(s, "en"), ("en", d)]
    else:
        route = [(s, d)]
    res["route"] = route
    cat = _catalog_map()
    for a, b in route:
        if _hop_ready(a, b):
            continue
        pid = _hop_pkg(a, b)
        if pid:
            res["missing"].append(pid)
            res["download_bytes"] += cat[pid]["download_bytes"]
        else:
            res["index_pairs"].append((a, b))
    res["ready"] = not res["missing"] and not res["index_pairs"]
    # Chang en<->vi dang chay bang goi Argos: goi y VinAI (do that tot hon).
    for a, b in route:
        vid = f"vinai_{a}_{b}"
        if f"{a}_{b}" in om.VINAI_DIRS and not om.find_vinai(a, b) and vid not in res["missing"]:
            res["optional"].append(vid)
    m2m_key = f"{s}_{d}"
    if m2m_key in om.M2M_FIRST and not om.find_m2m():
        res["optional"].append("m2m100")
    return res


# ------------------------------------------------------------------ chuyen mo hinh cu (khong xoa)
def migrate_legacy():
    """Mo hinh dong goi trong ban cu (_internal/offline_models cua v1.6.6, ban
    .old sau swap ZIP...) -> CHEP sang thu muc du lieu neu o do chua co ban
    dung. Nguon KHONG bi xoa/sua. Tra danh sach dong log."""
    log = []
    root = models_root()
    for pkg in catalog():
        dest = os.path.join(root, pkg["dirname"])
        if _dir_state(pkg, dest) == "installed":
            continue
        for d in _legacy_dirs():
            src = os.path.join(d, pkg["dirname"])
            if _dir_state(pkg, src) != "installed":
                continue
            staging = os.path.join(root, f".{pkg['id']}.migrate")
            try:
                shutil.rmtree(staging, ignore_errors=True)
                shutil.copytree(src, staging)
                if os.path.isdir(dest):  # ban hong o dich: de lai canh, khong xoa
                    os.replace(dest, dest + f".bad-{int(time.time())}")
                _install_dir(staging, pkg, f"migrated:{src}")
                log.append(f"{pkg['id']}: {src} -> {dest}")
                om._log("INFO", f"Đã giữ mô hình cũ {pkg['id']} ({src} -> {dest})")
                break
            except Exception as e:
                shutil.rmtree(staging, ignore_errors=True)
                log.append(f"{pkg['id']}: lỗi chép {src}: {str(e)[:120]}")
    return log


# ------------------------------------------------------------------ manifest kho cong khai
def fetch_manifest(timeout=20):
    """Tai models-manifest.json tu Release models-v1 (cong khai, khong khoa)."""
    import requests

    try:
        r = requests.get(
            MODELS_BASE_URL + model_pins.MANIFEST_NAME,
            timeout=timeout,
            headers={"User-Agent": om.user_agent()},
        )
    except Exception as e:
        raise NoNetworkError(f"Không tải được manifest: {type(e).__name__}") from e
    if r.status_code != 200:
        raise ModelStoreError(f"Manifest HTTP {r.status_code}", status=r.status_code)
    data = r.json()
    if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
        raise IntegrityError("Manifest sai định dạng")
    return data


def check_manifest(manifest):
    """Doi chieu manifest voi ghim BIEN DICH trong app. Manifest KHONG BAO GIO
    them/doi ghim - chi bao: {id: 'ok'|'mismatch'|'unpinned'|'absent'}."""
    by_id = {a.get("id"): a for a in manifest.get("assets", []) if isinstance(a, dict)}
    out = {}
    for pid, pin in model_pins.PINS.items():
        a = by_id.get(pid)
        if not a:
            out[pid] = "absent"
        elif not pin.get("sha256"):
            out[pid] = "unpinned"
        elif a.get("sha256") == pin["sha256"] and int(a.get("size") or 0) == int(pin["size"]):
            out[pid] = "ok"
        else:
            out[pid] = "mismatch"
            om._log("WARNING", f"Manifest kho mô hình lệch ghim ở {pid} - không dùng asset này")
    return out
