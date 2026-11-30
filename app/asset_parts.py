"""Chia / ghep tai san lon (> 2 GB) cho kho mo hinh cong khai (N6, 2026-11-24).

Quy tac N6 cua user (23:10, vinh vien): dung luong KHONG BAO GIO duoc gioi han
chat luong. GitHub Release chi nhan moi asset < 2 GiB, nen file lon hon duoc
CHIA thanh phan (moi phan < PART_LIMIT byte) kem manifest ghim SHA-256 tung
phan + SHA-256 ca file. App tai tung phan (tai tiep duoc, kiem tung phan), roi
GHEP: doc lan luot -> tinh SHA-256 tung phan va ca file trong 1 luot -> fsync
-> chi khi khop het moi doi ten nguyen tu (os.replace) sang ten that. Sai bat
ky dau -> xoa file tam, bao dung phan hong (de tai lai rieng phan do), KHONG
BAO GIO de lai file ghep nua voi o ten that.

Dinh dang manifest (JSON, khoa "parts" trung voi app/model_pins.PINS):
{
  "format": "sachdich-asset-parts/1",
  "name": "<ten asset goc>",
  "size": <tong byte>,
  "sha256": "<sha256 ca file>",
  "part_size": <byte moi phan, tru phan cuoi>,
  "parts": [{"name": "<asset>.part01", "size": ..., "sha256": "..."}, ...]
}

Dung o dau:
  * workflow publish (runner):  python -m app.asset_parts split <file> <outdir>
    (hoac scripts/split_asset.py) -> cac phan + <asset>.parts.json
  * app (model_store, n5):      assemble(paths, dest, size=, sha256=, parts=)
    hoac assemble_manifest(manifest, parts_dir, dest)
  * kiem tai tiep:              check_parts(manifest, parts_dir) -> phan con thieu/hong

Chi dung thu vien chuan (hashlib/json/os) - dong goi PyInstaller khong can gi them.
"""

import hashlib
import json
import os
import re
import shutil
import sys

FORMAT = "sachdich-asset-parts/1"
# GitHub: "each file included in a release must be under 2 GiB". De du an toan
# ta giu moi phan < 2e9 byte (thap hon 2 GiB = 2,147,483,648 B) va mac dinh
# 1.9e9 (trung PART_LIMIT cua app/model_store.py).
MAX_PART_BYTES = 2_000_000_000 - 1
DEFAULT_PART_SIZE = 1_900_000_000
MAX_PARTS = 999
CHUNK = 1 << 20
# Du tru dia khi ghep: file ghep + 64 MB (phan da tai van nam tren dia cho
# den khi ghep xong va kiem khop).
DISK_MARGIN = 64 * 1024 * 1024

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._+-]+$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class AssetPartsError(Exception):
    """Loi chia/ghep. part_index (0-based) = phan hong de tai lai, neu biet."""

    def __init__(self, msg, part_index=None):
        super().__init__(msg)
        self.part_index = part_index


def part_names(asset_name, count):
    """Ten cac phan: <asset>.part01 .. (rong toi thieu 2 chu so)."""
    width = max(2, len(str(count)))
    return [f"{asset_name}.part{i:0{width}d}" for i in range(1, count + 1)]


def needs_split(size, part_size=DEFAULT_PART_SIZE):
    return int(size) > int(part_size)


def _check_part_size(part_size):
    part_size = int(part_size)
    if part_size <= 0 or part_size > MAX_PART_BYTES:
        raise AssetPartsError(f"part_size {part_size} phải trong (0, {MAX_PART_BYTES}]")
    return part_size


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def split_file(path, out_dir, part_size=DEFAULT_PART_SIZE, asset_name=None, force_parts=False):
    """Chia file thanh cac phan <= part_size byte + ghi manifest.

    Tra manifest (dict) va ghi <out_dir>/<asset>.parts.json. File nho hon
    part_size: mac dinh KHONG chia (tra manifest 0 phan, asset dung nguyen);
    force_parts=True -> van tao 1 phan (dong nhat duong ghep).
    1 luot doc: SHA-256 ca file va tung phan tinh cung luc."""
    part_size = _check_part_size(part_size)
    asset_name = asset_name or os.path.basename(path)
    if not _SAFE_NAME.match(asset_name):
        raise AssetPartsError(f"tên asset không an toàn: {asset_name!r}")
    size = os.path.getsize(path)
    os.makedirs(out_dir, exist_ok=True)
    count = max(1, -(-size // part_size))
    if count > MAX_PARTS:
        raise AssetPartsError(f"quá nhiều phần ({count} > {MAX_PARTS}); tăng part_size")
    full = hashlib.sha256()
    parts = []
    if size <= part_size and not force_parts:
        full_sha = _sha_file(path)
        man = {"format": FORMAT, "name": asset_name, "size": size, "sha256": full_sha,
               "part_size": part_size, "parts": []}
    else:
        names = part_names(asset_name, count)
        with open(path, "rb") as fi:
            for name in names:
                ph = hashlib.sha256()
                n = 0
                tmp = os.path.join(out_dir, name + ".tmp")
                with open(tmp, "wb") as fo:
                    while n < part_size:
                        b = fi.read(min(CHUNK, part_size - n))
                        if not b:
                            break
                        fo.write(b)
                        ph.update(b)
                        full.update(b)
                        n += len(b)
                    fo.flush()
                    os.fsync(fo.fileno())
                if n == 0 and size > 0:
                    os.remove(tmp)
                    break
                os.replace(tmp, os.path.join(out_dir, name))
                parts.append({"name": name, "size": n, "sha256": ph.hexdigest()})
            if fi.read(1):
                raise AssetPartsError("file thay đổi trong khi chia")
        man = {"format": FORMAT, "name": asset_name, "size": size, "sha256": full.hexdigest(),
               "part_size": part_size, "parts": parts}
    validate_manifest(man)
    mpath = os.path.join(out_dir, asset_name + ".parts.json")
    with open(mpath + ".tmp", "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1, ensure_ascii=False)
    os.replace(mpath + ".tmp", mpath)
    return man


def validate_manifest(man):
    """Kiem cau truc manifest TRUOC khi tai/ghep (phong ngua): ten an toan, so
    byte khop tong, sha dang hex64, moi phan < 2e9. Loi -> AssetPartsError."""
    if not isinstance(man, dict):
        raise AssetPartsError("manifest không phải object")
    if man.get("format", FORMAT) != FORMAT:
        raise AssetPartsError(f"định dạng manifest lạ: {man.get('format')!r}")
    name = man.get("name")
    if not isinstance(name, str) or not _SAFE_NAME.match(name):
        raise AssetPartsError(f"tên asset không an toàn: {name!r}")
    size, sha = man.get("size"), man.get("sha256")
    if not isinstance(size, int) or size < 0:
        raise AssetPartsError("size không hợp lệ")
    if not isinstance(sha, str) or not _HEX64.match(sha):
        raise AssetPartsError("sha256 (cả file) không hợp lệ")
    parts = man.get("parts") or []
    if len(parts) > MAX_PARTS:
        raise AssetPartsError("quá nhiều phần")
    total = 0
    seen = set()
    for i, p in enumerate(parts):
        pn, ps, ph = p.get("name"), p.get("size"), p.get("sha256")
        if not isinstance(pn, str) or not _SAFE_NAME.match(pn) or pn in seen:
            raise AssetPartsError(f"tên phần {i + 1} không hợp lệ/trùng: {pn!r}", i)
        seen.add(pn)
        if not isinstance(ps, int) or ps <= 0 or ps > MAX_PART_BYTES:
            raise AssetPartsError(f"phần {pn}: size {ps!r} ngoài (0, {MAX_PART_BYTES}]", i)
        if not isinstance(ph, str) or not _HEX64.match(ph):
            raise AssetPartsError(f"phần {pn}: sha256 không hợp lệ", i)
        total += ps
    if parts and total != size:
        raise AssetPartsError(f"tổng các phần {total} ≠ size {size}")
    return True


def load_manifest(path):
    with open(path, encoding="utf-8") as f:
        man = json.load(f)
    validate_manifest(man)
    return man


def check_parts(man, parts_dir, deep=True):
    """Tra danh sach chi so (0-based) cac phan CON THIEU hoac HONG trong
    parts_dir (de tai tiep chi phan do). deep=False chi kiem kich thuoc."""
    validate_manifest(man)
    bad = []
    for i, p in enumerate(man.get("parts") or []):
        fp = os.path.join(parts_dir, p["name"])
        if not os.path.isfile(fp) or os.path.getsize(fp) != p["size"]:
            bad.append(i)
        elif deep and _sha_file(fp) != p["sha256"]:
            bad.append(i)
    return bad


def _free_bytes(path):
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def assemble(part_paths, dest, size, sha256, parts=None, progress=None, cancel=None,
             remove_parts=False):
    """GHEP cac file phan theo thu tu -> dest, an toan:

    * kiem dia trong TRUOC (size + DISK_MARGIN) - thieu thi bao ngay, chua ghi gi;
    * doc tung phan 1 lan, dong thoi tinh SHA-256 phan (neu co `parts` meta) va
      SHA-256 ca file; phan sai -> AssetPartsError(part_index=i);
    * ghi vao dest + '.assembling' cung thu muc, fsync, kiem tong byte + SHA
      ca file, roi os.replace (nguyen tu) - dest khong bao gio la file do dang;
    * progress(done_bytes, total) neu co; cancel() True -> dung, xoa file tam.
    remove_parts=True: xoa cac phan sau khi ghep THANH CONG.
    Tra dest."""
    size = int(size)
    if not isinstance(sha256, str) or not _HEX64.match(sha256):
        raise AssetPartsError("sha256 (cả file) chưa ghim/không hợp lệ - từ chối ghép")
    if parts is not None and len(parts) != len(part_paths):
        raise AssetPartsError("số phần không khớp manifest")
    ddir = os.path.dirname(os.path.abspath(dest)) or "."
    os.makedirs(ddir, exist_ok=True)
    have = 0
    for i, pp in enumerate(part_paths):
        if not os.path.isfile(pp):
            raise AssetPartsError(f"thiếu phần {i + 1}: {os.path.basename(pp)}", i)
        ps = os.path.getsize(pp)
        if parts is not None and ps != int(parts[i]["size"]):
            raise AssetPartsError(f"phần {i + 1} sai kích thước ({ps} ≠ {parts[i]['size']})", i)
        have += ps
    if have != size:
        raise AssetPartsError(f"tổng các phần {have} ≠ {size} byte")
    free = _free_bytes(ddir)
    if free is not None and free < size + DISK_MARGIN:
        raise AssetPartsError(f"ổ đĩa thiếu chỗ: cần {size + DISK_MARGIN} byte, còn {free}")
    tmp = dest + ".assembling"
    full = hashlib.sha256()
    done = 0
    try:
        with open(tmp, "wb") as fo:
            for i, pp in enumerate(part_paths):
                ph = hashlib.sha256()
                with open(pp, "rb") as fi:
                    for b in iter(lambda: fi.read(CHUNK), b""):
                        if cancel is not None and cancel():
                            raise AssetPartsError("đã huỷ")
                        fo.write(b)
                        ph.update(b)
                        full.update(b)
                        done += len(b)
                        if progress is not None:
                            progress(done, size)
                if parts is not None and ph.hexdigest() != parts[i]["sha256"]:
                    raise AssetPartsError(f"phần {i + 1} sai SHA-256 - cần tải lại phần này", i)
            fo.flush()
            os.fsync(fo.fileno())
        if done != size:
            raise AssetPartsError(f"đã ghép {done} ≠ {size} byte")
        if full.hexdigest() != sha256:
            raise AssetPartsError("file ghép sai SHA-256 cả file")
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    if remove_parts:
        for pp in part_paths:
            try:
                os.remove(pp)
            except OSError:
                pass
    return dest


def assemble_manifest(man, parts_dir, dest, progress=None, cancel=None, remove_parts=False):
    """Ghep theo manifest (dict hoac duong dan .parts.json). Manifest 0 phan
    (file nho, khong chia) -> chi kiem file <parts_dir>/<name> roi chep nguyen tu."""
    if isinstance(man, str):
        man = load_manifest(man)
    validate_manifest(man)
    parts = man.get("parts") or []
    if not parts:
        src = os.path.join(parts_dir, man["name"])
        return assemble([src], dest, man["size"], man["sha256"], None, progress, cancel, remove_parts)
    paths = [os.path.join(parts_dir, p["name"]) for p in parts]
    return assemble(paths, dest, man["size"], man["sha256"], parts, progress, cancel, remove_parts)


def _main(argv):
    import argparse

    ap = argparse.ArgumentParser(prog="python -m app.asset_parts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split")
    s.add_argument("file")
    s.add_argument("out_dir")
    s.add_argument("--part-size", type=int, default=DEFAULT_PART_SIZE)
    s.add_argument("--name")
    s.add_argument("--force-parts", action="store_true")
    j = sub.add_parser("join")
    j.add_argument("manifest")
    j.add_argument("dest")
    j.add_argument("--parts-dir")
    c = sub.add_parser("check")
    c.add_argument("manifest")
    c.add_argument("--parts-dir")
    a = ap.parse_args(argv)
    if a.cmd == "split":
        man = split_file(a.file, a.out_dir, a.part_size, a.name, a.force_parts)
        print(json.dumps({"name": man["name"], "size": man["size"], "sha256": man["sha256"],
                          "parts": len(man["parts"])}))
        return 0
    pdir = a.parts_dir or os.path.dirname(os.path.abspath(a.manifest))
    man = load_manifest(a.manifest)
    if a.cmd == "check":
        bad = check_parts(man, pdir)
        print(json.dumps({"bad_parts": bad}))
        return 1 if bad else 0
    assemble_manifest(man, pdir, a.dest)
    print(json.dumps({"assembled": a.dest, "sha256": man["sha256"]}))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
