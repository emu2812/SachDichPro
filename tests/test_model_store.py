"""N5 (user 2026-11-24 23:07): kho mo hinh dich offline TAI KHI CAN (app/model_store.py).

Moi lan tai di qua MAY CHU HTTP THAT tren 127.0.0.1 (khong mock requests), goi
mo hinh GIA nho (model.bin 3 MB ngau nhien) dong goi bang CHINH
scripts/package_models.py (nhu workflow publish-models.yml) va ghim bang
scripts/pin_models.validate. Kiem:
  A. danh muc + trang thai: missing / downloading(pct) / installed / corrupt / legacy
  B. chua ghim SHA-256 -> KHONG tai tu kho (0 request), roi ve nguon khac
  C. dut mang giua chung -> giu phan da tai; lan sau gui Range dung byte -> tai TIEP
  D. SHA-256 sai -> tu choi, khong cai, khong de file hong; goi khac khong bi dong
  E. hong (corrupt) -> tai lai, thay nguyen tu
  F. huy (cancel) -> DownloadCancelled, giu phan da tai, tai tiep duoc
  G. xoa -> chi thu muc du lieu; ban cu (legacy) khong bi dong
  H. song qua cap nhat: thay toan bo _internal -> mo hinh van con
  I. chuyen mo hinh ban cu (legacy _internal/offline_models) -> CHEP, nguon nguyen
  J. khong mang -> NoNetworkError (i18n model_dl_no_network), mo hinh da co nguyen
  K. asset chia phan (> part-limit) -> tai tung phan + ghep kiem SHA
  L. manifest: ok / mismatch / unpinned / absent; manifest khong them ghim
  M. ensure_model_for (N3): ready / missing + so byte / optional VinAI / pivot qua en
  N. updater: chi tag "v<so>" - release mo hinh "models-v1" khong bao gio la ban cap nhat
  O. dong goi: khong mo hinh dich trong checklist, offline_models bi CAM, script swap
     ZIP chuyen mo hinh ban cu sang thu muc du lieu
  P. disk day -> DiskSpaceError; dang tai -> AlreadyDownloading
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import hashlib
import http.server
import json
import os
import random
import shutil
import sys
import tempfile
import threading
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import package_models  # noqa: E402
import pin_models  # noqa: E402

from app import (
    config,  # noqa: E402
    model_pins,  # noqa: E402
)
from app import model_store as ms  # noqa: E402
from app import offline_mt as om  # noqa: E402
from app import update as upd  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


rnd = random.Random(5)


def make_pkg(d, seed):
    r = random.Random(seed)
    os.makedirs(os.path.join(d, "model"), exist_ok=True)
    with open(os.path.join(d, "model", "model.bin"), "wb") as f:
        f.write(bytes(r.getrandbits(8) for _ in range(3_000_000)))
    with open(os.path.join(d, "model", "shared_vocabulary.json"), "w", encoding="utf-8") as f:
        json.dump(["<s>", "</s>"] + [f"t{i}" for i in range(200)], f)
    with open(os.path.join(d, "model", "config.json"), "w", encoding="utf-8") as f:
        f.write('{"add_source_bos": false}')
    with open(os.path.join(d, "sentencepiece.model"), "wb") as f:
        f.write(bytes(r.getrandbits(8) for _ in range(50_000)))
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write("# test package CC-BY 4.0\n")


_n5 = _isolate.real_path("~/workspace/v166-gate/fix45/n5")
# realpc2: duong dan dev Linux khong co tren Windows -> dung TEMP da cach ly
tmp = tempfile.mkdtemp(prefix="ms_test_", dir=_n5 if os.path.isdir(_n5) else None)
SRC = os.path.join(tmp, "src_models")
REL = os.path.join(tmp, "release")
REL_PARTS = os.path.join(tmp, "release_parts")
make_pkg(os.path.join(SRC, "en_vi"), 1)
make_pkg(os.path.join(SRC, "vi_en"), 2)
for out, extra in ((REL, []), (REL_PARTS, ["--part-limit", "1000000"])):
    rc = package_models.main(["--models-dir", SRC, "--out", out, "--only", "argos_en_vi,argos_vi_en"] + extra)
    check(f"package_models.py ({os.path.basename(out)}) rc=0", rc == 0)
MAN = json.load(open(os.path.join(REL, "models-manifest.json"), encoding="utf-8"))
MAN_P = json.load(open(os.path.join(REL_PARTS, "models-manifest.json"), encoding="utf-8"))

STATE = {"mode": "ok", "dir": REL, "reqs": [], "cut": 1_300_000}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/octet-stream", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        rng = self.headers.get("Range", "")
        STATE["reqs"].append((self.path, rng))
        if self.path.startswith("/api/"):
            return self._api()
        name = self.path.rsplit("/", 1)[-1]
        fp = os.path.join(STATE["dir"], name)
        if not self.path.startswith("/rel/") or not os.path.isfile(fp):
            return self._send(404, b"not found")
        body = open(fp, "rb").read()
        if STATE["mode"] == "badsha" and name.endswith((".zip", ".zip.part01")):
            body = bytes(len(body))
        start = 0
        if rng.startswith("bytes="):
            start = int(rng[6:].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        else:
            self.send_response(200)
        part = body[start:]
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        if STATE["mode"] == "cut" and name.endswith(".zip"):
            self.wfile.write(part[: STATE["cut"]])
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        self.wfile.write(part)

    def _api(self):
        api = STATE.get("api") or {}
        if self.path in api:
            code, obj = api[self.path]
            return self._send(code, json.dumps(obj).encode(), "application/json")
        return self._send(404, b"{}", "application/json")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
BASE = f"http://127.0.0.1:{PORT}"

DATA = os.path.join(tmp, "data")
APP = os.path.join(tmp, "SachDichPro")  # ban cai (co _internal) - mo hinh KHONG duoc o day
LEGACY = os.path.join(APP + ".old", "_internal", "offline_models")
os.makedirs(DATA)
os.makedirs(os.path.join(APP, "_internal", "app"))
orig = {
    "base": config.BASE_DIR,
    "bundle": om._bundle_dirs,
    "legacy": ms._legacy_dirs,
    "minbin": om._MIN_MODEL_BIN_BYTES,
    "url": ms.MODELS_BASE_URL,
    "pins": {k: dict(v) for k, v in model_pins.PINS.items()},
}
config.BASE_DIR = DATA
om._bundle_dirs = lambda: []
ms._legacy_dirs = lambda: [LEGACY]
om._MIN_MODEL_BIN_BYTES = 1000
ms.MODELS_BASE_URL = BASE + "/rel/"


def pin_from(man, pid):
    e = next(a for a in man["assets"] if a["id"] == pid)
    return {"asset": e["asset"], "size": e["size"], "sha256": e["sha256"], "parts": e["parts"],
            "files": e["files"]}


def no_legacy_net(*a, **k):
    raise om.DownloadSourceError("ConnectionError: test - nguon Argos bi chan trong test")


def leftovers():
    return sorted(n for n in os.listdir(ms.models_root()) if n.startswith("."))


try:
    with mock.patch.object(om, "download_pair", no_legacy_net):
        # ---------------------------------------------------------------- A
        ids = [p["id"] for p in ms.list_pairs()]
        check("A danh muc du goi (VinAI 2, Argos 2, M2M, OPUS 8)",
              ids[:5] == ["vinai_en_vi", "vinai_vi_en", "argos_en_vi", "argos_vi_en", "m2m100"]
              and sum(i.startswith("opus_") for i in ids) == 8, str(ids))
        st = ms.get("argos_en_vi")
        keys = {"id", "src", "dst", "kind", "name", "licence", "size_bytes", "status", "pct", "path",
                "location", "resumable_bytes"}
        check("A get(): du truong cho GUI", keys <= set(st), str(sorted(st)))
        check("A ban dau: missing, path None", st["status"] == "missing" and st["path"] is None)
        check("A thu muc mo hinh = <du lieu>/offline_models (khong trong _internal)",
              os.path.realpath(ms.models_root()) == os.path.realpath(os.path.join(DATA, "offline_models"))
              and "_internal" not in ms.models_root())
        try:
            ms.get("khong_co")
            check("A id la -> ModelStoreError", False)
        except ms.ModelStoreError as e:
            check("A id la -> ModelStoreError (model_unknown)", e.i18n_key == "model_unknown")

        # ---------------------------------------------------------------- B
        model_pins.PINS["argos_en_vi"] = dict(orig["pins"]["argos_en_vi"])  # chua ghim
        STATE["reqs"].clear()
        try:
            ms.download("argos_en_vi")
            check("B chua ghim -> khong cai", False)
        except ms.NoNetworkError as e:
            check("B chua ghim: 0 request toi kho, roi ve nguon khac (bi chan -> NoNetworkError)",
                  not [r for r in STATE["reqs"] if r[0].startswith("/rel/")] and e.i18n_key == "model_dl_no_network",
                  str(STATE["reqs"]))
        model_pins.PINS["argos_en_vi"] = pin_from(MAN, "argos_en_vi")
        model_pins.PINS["argos_vi_en"] = pin_from(MAN, "argos_vi_en")
        check("B ghim tu manifest -> catalog size = kich thuoc asset",
              ms.get("argos_en_vi")["size_bytes"] == MAN["assets"][0]["size"])

        # ---------------------------------------------------------------- C
        STATE.update(mode="cut")
        STATE["reqs"].clear()
        try:
            ms.download("argos_en_vi")
            check("C dut mang -> loi", False)
        except ms.ModelStoreError as e:
            check("C dut mang giua chung -> ModelStoreError co i18n_key", bool(e.i18n_key), type(e).__name__)
        st = ms.get("argos_en_vi")
        check("C sau dut: missing + resumable_bytes > 0", st["status"] == "missing" and st["resumable_bytes"] > 0,
              str(st["resumable_bytes"]))
        have = st["resumable_bytes"]
        STATE.update(mode="ok")
        STATE["reqs"].clear()
        seen = []

        def prog(done, total):
            if not seen:
                seen.append(ms.get("argos_en_vi"))

        path = ms.download("argos_en_vi", on_progress=prog)
        rng = [r[1] for r in STATE["reqs"] if r[0].endswith(".zip")]
        check("C lan 2 gui Range dung byte da co -> tai TIEP", rng == [f"bytes={have}-"], str(rng))
        check("A trong luc tai: status downloading + pct",
              bool(seen) and seen[0]["status"] == "downloading" and seen[0]["pct"] is not None,
              str(seen[:1] and {k: seen[0][k] for k in ("status", "pct")}))
        st = ms.get("argos_en_vi")
        check("C cai xong: installed, location user, path dung",
              st["status"] == "installed" and st["location"] == "user"
              and path == os.path.join(ms.models_root(), "en_vi"), str(st))
        ok, probs = ms.verify("argos_en_vi")
        check("C verify SHA-256 tung file = True", ok, str(probs))
        check("C noi dung trung goc (model.bin)",
              sha(os.path.join(path, "model", "model.bin")) == sha(os.path.join(SRC, "en_vi", "model", "model.bin")))
        check("C khong de lai thu muc tam (.download/.staging)", leftovers() == [], str(leftovers()))
        rec = json.load(open(os.path.join(path, ms.RECEIPT), encoding="utf-8"))
        check("C bien lai sdp-model.json ghi nguon + file", rec["id"] == "argos_en_vi"
              and rec["source"].endswith(".zip") and "model/model.bin" in rec["files"])
        check("C om.find_model thay goi vua cai", om.find_model("en", "vi") == path)

        # ---------------------------------------------------------------- D
        STATE.update(mode="badsha")
        try:
            ms.download("argos_vi_en")
            check("D SHA sai -> tu choi", False)
        except ms.ModelStoreError as e:
            check("D SHA sai -> tu choi (IntegrityError/ModelStoreError)", True, type(e).__name__)
        st = ms.get("argos_vi_en")
        check("D SHA sai: khong cai, khong giu file hong de tai tiep",
              st["status"] == "missing" and st["resumable_bytes"] == 0, str(st["resumable_bytes"]))
        check("D goi khac (argos_en_vi) van nguyen", ms.verify("argos_en_vi")[0])
        STATE.update(mode="ok")

        # ---------------------------------------------------------------- E
        mb = os.path.join(path, "model", "model.bin")
        with open(mb, "r+b") as f:
            f.truncate(2000)
        check("E file bi cat -> status corrupt", ms.get("argos_en_vi")["status"] == "corrupt")
        ms.download("argos_en_vi")
        check("E tai lai -> installed + verify dung",
              ms.get("argos_en_vi")["status"] == "installed" and ms.verify("argos_en_vi")[0])
        with open(mb, "r+b") as f:
            f.seek(100)
            f.write(b"\0" * 64)  # dung kich thuoc, sai noi dung
        ok, probs = ms.verify("argos_en_vi")
        check("E sai noi dung cung kich thuoc -> verify bat (SHA-256)", not ok and any("SHA" in p for p in probs),
              str(probs))
        shutil.rmtree(path)
        ms.download("argos_en_vi")

        # ---------------------------------------------------------------- F
        ev = threading.Event()
        try:
            ms.download("argos_vi_en", on_progress=lambda d, t: ev.set(), cancel=ev)
            check("F huy -> DownloadCancelled", False)
        except om.DownloadCancelled:
            check("F huy -> DownloadCancelled", True)
        st = ms.get("argos_vi_en")
        check("F huy: missing + giu phan da tai", st["status"] == "missing" and st["resumable_bytes"] > 0,
              str(st["resumable_bytes"]))
        p2 = ms.download("argos_vi_en")
        check("F tai tiep sau huy -> installed", ms.get("argos_vi_en")["status"] == "installed"
              and ms.verify("argos_vi_en")[0], p2)

        # ---------------------------------------------------------------- G + I (legacy)
        os.makedirs(LEGACY)
        shutil.copytree(os.path.join(SRC, "vi_en"), os.path.join(LEGACY, "vi_en"))
        legacy_sha = sha(os.path.join(LEGACY, "vi_en", "model", "model.bin"))
        check("G xoa -> True", ms.delete("argos_vi_en") is True)
        st = ms.get("argos_vi_en")
        check("G sau xoa: van thay ban cu (legacy) - xoa khong dong toi ban cu",
              st["status"] == "installed" and st["location"] == "legacy"
              and os.path.isdir(os.path.join(LEGACY, "vi_en")), str(st["location"]))
        check("G xoa lan 2 (khong con gi trong thu muc du lieu) -> False", ms.delete("argos_vi_en") is False)
        log = ms.migrate_legacy()
        st = ms.get("argos_vi_en")
        check("I migrate_legacy: CHEP sang thu muc du lieu", st["location"] == "user"
              and any("argos_vi_en" in x for x in log), str(log))
        check("I nguon ban cu KHONG bi xoa/sua",
              sha(os.path.join(LEGACY, "vi_en", "model", "model.bin")) == legacy_sha)
        check("I migrate lan 2 khong lam gi", ms.migrate_legacy() == [])

        # ---------------------------------------------------------------- H
        shutil.rmtree(os.path.join(APP, "_internal"))
        os.makedirs(os.path.join(APP, "_internal", "app"))
        shutil.rmtree(APP + ".old")  # ban cu da don
        check("H thay toan bo _internal + xoa .old -> 2 goi van installed",
              ms.get("argos_en_vi")["status"] == "installed" and ms.get("argos_vi_en")["status"] == "installed"
              and ms.verify("argos_vi_en")[0])

        # ---------------------------------------------------------------- J
        srv.shutdown()
        srv.server_close()
        ms.delete("argos_en_vi")
        try:
            ms.download("argos_en_vi")
            check("J khong mang -> NoNetworkError", False)
        except ms.NoNetworkError as e:
            check("J khong mang -> NoNetworkError (model_dl_no_network)", e.i18n_key == "model_dl_no_network",
                  str(e)[:120])
        check("J khong mang: mo hinh da co (argos_vi_en) nguyen", ms.verify("argos_vi_en")[0])
        check("J khong mang: khong de thu muc tam rac", [x for x in leftovers() if "staging" in x] == [])
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        # ---------------------------------------------------------------- K
        pp = pin_from(MAN_P, "argos_en_vi")
        check("K package_models chia phan (part-limit 1e6)", len(pp["parts"]) >= 3
              and all(p["size"] <= 1_000_000 for p in pp["parts"])
              and not os.path.exists(os.path.join(REL_PARTS, pp["asset"])), str(len(pp["parts"])))
        model_pins.PINS["argos_en_vi"] = pp
        STATE.update(dir=REL_PARTS)
        STATE["reqs"].clear()
        ms.download("argos_en_vi")
        got = sorted(r[0].rsplit("/", 1)[-1] for r in STATE["reqs"])
        check("K tai tung phan + ghep kiem SHA -> installed",
              ms.verify("argos_en_vi")[0] and got == sorted(p["name"] for p in pp["parts"]), str(got))
        check("K noi dung ghep = goc", sha(os.path.join(ms.models_root(), "en_vi", "model", "model.bin"))
              == sha(os.path.join(SRC, "en_vi", "model", "model.bin")))

        # ---------------------------------------------------------------- L
        shutil.copy(os.path.join(REL, "models-manifest.json"), os.path.join(REL_PARTS, "models-manifest.json"))
        model_pins.PINS["argos_en_vi"] = pin_from(MAN, "argos_en_vi")
        m = ms.fetch_manifest(timeout=5)
        res = ms.check_manifest(m)
        check("L manifest: argos ok, vinai unpinned/absent",
              res["argos_en_vi"] == "ok" and res["argos_vi_en"] == "ok" and res["vinai_en_vi"] == "absent", str(res))
        m["assets"][0]["sha256"] = "0" * 64
        m["assets"].append({"id": "vinai_en_vi", "sha256": "1" * 64, "size": 5})
        res = ms.check_manifest(m)
        check("L manifest lech -> mismatch; ghim KHONG doi; id chua ghim -> unpinned",
              res["argos_en_vi"] == "mismatch" and res["vinai_en_vi"] == "unpinned"
              and model_pins.PINS["argos_en_vi"]["sha256"] == MAN["assets"][0]["sha256"]
              and not model_pins.PINS["vinai_en_vi"].get("sha256"), str(res))
        STATE.update(dir=REL)

        # pin_models: kiem manifest truoc khi ghi
        errs, _seen = pin_models.validate(MAN)
        check("L pin_models.validate manifest that -> 0 loi", errs == [], str(errs))
        bad = json.loads(json.dumps(MAN))
        bad["assets"][0]["size"] = 0
        bad["tag"] = "v1.6.7"
        errs, _seen = pin_models.validate(bad)
        check("L pin_models.validate bat size 0 + tag la", len(errs) >= 2, str(errs))
        fake_v = {"id": "vinai_en_vi", "asset": model_pins.PINS["vinai_en_vi"]["asset"], "size": 10,
                  "sha256": "a" * 64, "parts": [], "files": {"model.bin": [5, "b" * 64]}}
        errs, _seen = pin_models.validate({"schema": 1, "tag": "models-v1", "assets": [fake_v]})
        check("L pin_models.validate: VinAI khac ban goc da kiem chung -> loi",
              any("model.bin" in e for e in errs), str(errs[:2]))
        text = pin_models.render({"argos_en_vi": pin_from(MAN, "argos_en_vi")},
                                 "https://github.com/o/r/releases/download/models-v1/")
        ns = {}
        exec(compile(text, "model_pins_render", "exec"), ns)  # noqa: S102 - van ban do chinh script sinh
        check("L pin_models.render -> Python hop le, base + ghim dung",
              ns["MODELS_RELEASE_BASE"] == "https://github.com/o/r/releases/download/models-v1/"
              and ns["PINS"]["argos_en_vi"]["sha256"] == MAN["assets"][0]["sha256"])

        # ---------------------------------------------------------------- M
        ms.delete("argos_en_vi")
        r = ms.ensure_model_for("en", "vi")
        check("M en->vi chua co gi: missing [vinai_en_vi] + so byte",
              r["ready"] is False and r["missing"] == ["vinai_en_vi"] and r["download_bytes"] > 300_000_000, str(r))
        ms.download("argos_en_vi")
        r = ms.ensure_model_for("en", "vi")
        check("M en->vi co Argos: ready + goi y VinAI (optional)",
              r["ready"] and "vinai_en_vi" in r["optional"], str(r))
        r = ms.ensure_model_for("ja", "vi")
        check("M ja->vi: vong qua en, thieu opus_ja_en", r["route"] == [("ja", "en"), ("en", "vi")]
              and "opus_ja_en" in r["missing"], str(r))
        check("M ensure_model_for KHONG tai gi", leftovers() == [] and not ms.get("opus_ja_en")["resumable_bytes"])

        # ---------------------------------------------------------------- P
        with mock.patch.object(ms, "_free_bytes", lambda p: 10):
            ms.delete("argos_vi_en")
            try:
                ms.download("argos_vi_en")
                check("P o day -> DiskSpaceError", False)
            except ms.DiskSpaceError as e:
                check("P o day -> DiskSpaceError (model_dl_disk_space)", e.i18n_key == "model_dl_disk_space")
        with ms._LOCK:
            ms._ACTIVE["argos_vi_en"] = {"done": 1, "total": 2}
        try:
            ms.download("argos_vi_en")
            check("P dang tai -> AlreadyDownloading", False)
        except ms.AlreadyDownloading as e:
            check("P dang tai -> AlreadyDownloading (model_dl_busy)", e.i18n_key == "model_dl_busy")
        finally:
            with ms._LOCK:
                ms._ACTIVE.pop("argos_vi_en", None)

        # ---------------------------------------------------------------- legacy dirs that
        ms._legacy_dirs = orig["legacy"]
        with mock.patch.object(config, "INSTALL_DIR", APP, create=True):
            ld = [os.path.normpath(d) for d in ms._legacy_dirs()]
        check("I _legacy_dirs gom _internal/offline_models cua ban dang chay + ban .old",
              os.path.normpath(os.path.join(APP, "_internal", "offline_models")) in ld
              and os.path.normpath(os.path.join(APP + ".old", "_internal", "offline_models")) in ld, str(ld))
        ms._legacy_dirs = lambda: [LEGACY]

    # -------------------------------------------------------------------- N updater
    api = "/api/repos/o/r/releases"
    rel = lambda tag, pre=False, draft=False: {  # noqa: E731
        "tag_name": tag, "prerelease": pre, "draft": draft,
        "assets": [{"name": upd.WINDOWS_ASSET, "browser_download_url": f"{BASE}/dl/{tag}.zip", "size": 9}]}
    os.environ[upd.API_ENV_VAR] = BASE + api + "/latest"
    STATE["api"] = {
        api + "/latest": (200, rel("models-v1")),
        api + "?per_page=30": (200, [rel("models-v1"), rel("v9.9.9", pre=True), rel("v9.9.8", draft=True),
                                     rel("v1.7.1"), rel("v1.7.0"), rel("nightly")]),
    }
    r = upd.latest_release("1.6.7")
    check("N danh sach co models-v1 + prerelease/draft -> chon v1.7.1", r is not None and r.tag == "v1.7.1",
          str(r))
    STATE["api"][api + "?per_page=30"] = (500, {})
    r = upd.latest_release("1.6.7")
    check("N danh sach loi + /latest = models-v1 -> KHONG coi la ban cap nhat", r is None, str(r))
    STATE["api"][api + "/latest"] = (200, rel("v1.7.2"))
    r = upd.latest_release("1.6.7")
    check("N danh sach loi + /latest = v1.7.2 -> van tim thay", r is not None and r.tag == "v1.7.2", str(r))
    check("N is_app_tag: v1.6.7 dung; models-v1 / 1.6.7 / nightly sai",
          upd.is_app_tag("v1.6.7") and not upd.is_app_tag("models-v1") and not upd.is_app_tag("1.6.7")
          and not upd.is_app_tag("nightly"))
    os.environ.pop(upd.API_ENV_VAR, None)

    # -------------------------------------------------------------------- O dong goi
    ents = upd.build_payload_entries()
    check("O checklist dong goi: 0 mo hinh dich offline, co app/model_data",
          not [e for e in ents if "offline_models" in e or e.endswith("model.bin")]
          and "_internal/app/model_data/vinai_config.json" in ents)
    check("O FORBIDDEN_PAYLOAD cam _internal/offline_models", "_internal/offline_models" in upd.FORBIDDEN_PAYLOAD)
    src_upd = open(os.path.join(ROOT, "app", "update.py"), encoding="utf-8").read()
    check("O script swap ZIP chuyen .old\\_internal\\offline_models -> thu muc du lieu",
          'Join-Path $Backup "_internal\\offline_models"' in src_upd
          and 'Join-Path $Install "offline_models"' in src_upd)
    iss = open(os.path.join(ROOT, "installer", "SachDichPro.iss"), encoding="utf-8-sig").read()
    check("O Setup giu mo hinh ban cu TRUOC [InstallDelete] (PrepareToInstall -> KeepBundledModels)",
          "function PrepareToInstall" in iss and "KeepBundledModels(" in iss)
    check("O model_pins: base 1 hang so, tag models-v1 (khong phai tag app)",
          model_pins.MODELS_TAG == "models-v1" and not upd.is_app_tag(model_pins.MODELS_TAG)
          and model_pins.MODELS_RELEASE_BASE.endswith("/releases/download/models-v1/"))
    model_pins.PINS.clear()
    model_pins.PINS.update({k: dict(v) for k, v in orig["pins"].items()})
    check("O ban phat hanh: ghim kho chua dien -> _repo_pin None (KHONG tai asset chua ghim)",
          all(ms._repo_pin(k) is None for k, v in orig["pins"].items() if not v.get("sha256"))
          and any(not v.get("sha256") for v in orig["pins"].values()))
finally:
    try:
        srv.shutdown()
    except Exception:
        pass
    config.BASE_DIR = orig["base"]
    om._bundle_dirs = orig["bundle"]
    ms._legacy_dirs = orig["legacy"]
    om._MIN_MODEL_BIN_BYTES = orig["minbin"]
    ms.MODELS_BASE_URL = orig["url"]
    model_pins.PINS.clear()
    model_pins.PINS.update(orig["pins"])
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(passed)}/{len(passed) + len(failed)} dat, 0 bo qua")
sys.exit(1 if failed else 0)
