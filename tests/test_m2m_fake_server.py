"""Tai mo hinh M2M100 (app/offline_mt.download_m2m) qua MAY CHU HTTP THAT tren
127.0.0.1 (khong mock requests) - fix45/pkg.

Kiem: (1) dut ket noi giua file -> loi co ma i18n, KHONG cai, .part giu lai;
(2) lan sau gui Range, nhan 206 -> tai TIEP (khong tai lai tu dau), du SHA ->
doi ten nguyen tu vao m2m100_1.2b; (3) may chu tra noi dung sai SHA -> tu choi,
khong cai, .part bi xoa (khong tai tiep tu file hong); (4) may chu bo qua Range
(200) -> tai lai tu dau, van dung; (5) tien do bao qua progress_hook tang dan,
toi tong byte; (6) mo hinh da co khong bi dong khi tai loi.
File mo hinh GIA nho (M2M_FILES thay tam bang bang file nho, SHA tinh that) -
URL/commit/SHA that duoc test_offline_m2m kiem rieng.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import hashlib
import http.server
import os
import shutil
import sys
import tempfile
import threading
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app import config  # noqa: E402
from app import offline_mt as om  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


rnd = __import__("random").Random(7)
BLOBS = {
    "config.json": b'{"a": 1}',
    "README.md": b"# m2m test\n" * 10,
    "sentencepiece.bpe.model": bytes(rnd.getrandbits(8) for _ in range(150_000)),
    "shared_vocabulary.json": b'["' + b"x" * 120_000 + b'"]',
    "model.bin": bytes(rnd.getrandbits(8) for _ in range(3_000_000)),
}
FILES = {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in BLOBS.items()}
STATE = {"mode": "ok", "requests": [], "cut_after": 2_200_000}  # > 2 chunk 1 MiB cua _fetch


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        name = self.path.rsplit("/", 1)[-1]
        rng = self.headers.get("Range", "")
        STATE["requests"].append((name, rng, self.headers.get("User-Agent", "")))
        body = BLOBS.get(name)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        if STATE["mode"] == "badsha" and name == "model.bin":
            body = bytes(len(body))  # dung kich thuoc, sai noi dung
        start = 0
        if rng.startswith("bytes=") and STATE["mode"] != "norange":
            start = int(rng[6:].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        else:
            self.send_response(200)
        part = body[start:]
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        if STATE["mode"] == "cut" and name == "model.bin":
            self.wfile.write(part[: STATE["cut_after"]])
            self.wfile.flush()
            self.connection.shutdown(2)  # dut ket noi giua chung
            return
        self.wfile.write(part)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/jncraton/m2m/resolve/{'0' * 40}/"

tmp = tempfile.mkdtemp(prefix="sdp_m2m_srv_")
notes = []
try:
    with (
        mock.patch.object(config, "BASE_DIR", tmp),
        mock.patch.object(om, "_bundle_dirs", return_value=[]),
        mock.patch.object(om, "M2M_FILES", FILES),
        mock.patch.object(om, "M2M_TOTAL_BYTES", sum(v[0] for v in FILES.values())),
        mock.patch.object(om, "M2M_BASE_URL", BASE),
        mock.patch.object(om, "progress_hook", lambda p, g, t: notes.append((p, g, t))),
    ):
        root = om.user_models_dir()
        staging = os.path.join(root, f".{om.M2M_DIRNAME}-download")
        final = os.path.join(root, om.M2M_DIRNAME)
        # (6) mot cap da co (gia) - tai M2M loi khong duoc dong toi
        os.makedirs(os.path.join(root, "fr_en"), exist_ok=True)
        with open(os.path.join(root, "fr_en", "keep.txt"), "w") as f:
            f.write("giu")

        # (1) dut ket noi giua model.bin
        STATE["mode"] = "cut"
        err = None
        try:
            om.download_m2m(timeout=(5, 5))
        except om.OfflineUnavailableError as e:
            err = e
        check("dut mang -> OfflineUnavailableError", err is not None, repr(err))
        check("loi co ma i18n offline_m2m_dl_failed (GUI bao user)", getattr(err, "i18n_key", "") == "offline_m2m_dl_failed")
        check("dut mang -> CHUA cai (find_m2m None)", om.find_m2m() is None and not os.path.isdir(final))
        part = os.path.join(staging, "model.bin.part")
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        check("giu .part nua chung de tai tiep", 0 < have < FILES["model.bin"][0], f"{have} B")
        check("file nho da tai xong giu nguyen trong staging",
              all(os.path.isfile(os.path.join(staging, n)) for n in FILES if n != "model.bin"))

        # (2) tai tiep bang Range
        STATE["mode"] = "ok"
        STATE["requests"].clear()
        notes.clear()
        path = om.download_m2m(timeout=(5, 5))
        req = STATE["requests"]
        check("lan 2 chi tai lai model.bin (file nho khong tai lai)", [r[0] for r in req] == ["model.bin"], str(req))
        check("lan 2 gui Range: bytes=<da co>-", bool(req) and req[0][1] == f"bytes={have}-", str(req[:1]))
        check("User-Agent that (khong rong)", bool(req) and bool(req[0][2]))
        check("tai tiep xong -> cai vao m2m100_1.2b", path == final and om.find_m2m() == final, str(path))
        check("noi dung model.bin dung tung byte",
              open(os.path.join(final, "model.bin"), "rb").read() == BLOBS["model.bin"])
        check("staging + .part da don (doi ten nguyen tu)",
              not os.path.exists(staging) and not any(n.endswith(".part") for n in os.listdir(final)))
        check("metadata.json ghi nguon + giay phep", '"license": "MIT"' in open(os.path.join(final, "metadata.json")).read())
        gots = [g for _p, g, _t in notes if g >= 0]
        check("tien do tang dan, toi tong byte", gots == sorted(gots) and bool(gots) and notes[-1][1] >= notes[-1][2] - 1,
              str(notes[-3:]))
        check("cap da co khong bi dong", open(os.path.join(root, "fr_en", "keep.txt")).read() == "giu")

        # (3) sai SHA -> tu choi, khong cai, .part bi xoa
        shutil.rmtree(final)
        STATE["mode"] = "badsha"
        err = None
        try:
            om.download_m2m(timeout=(5, 5))
        except om.OfflineUnavailableError as e:
            err = e
        check("sai SHA-256 -> loi, khong cai", err is not None and om.find_m2m() is None, repr(err)[:200])
        check("sai SHA -> .part bi xoa (khong tai tiep tu file hong)",
              not os.path.exists(os.path.join(staging, "model.bin.part"))
              and not os.path.exists(os.path.join(staging, "model.bin")))

        # (4) may chu bo qua Range -> tai lai tu dau, van dung
        STATE["mode"] = "cut"
        try:
            om.download_m2m(timeout=(5, 5))
        except om.OfflineUnavailableError:
            pass
        STATE["mode"] = "norange"
        STATE["requests"].clear()
        path = om.download_m2m(timeout=(5, 5))
        check("may chu khong ho tro Range (200) -> van cai dung",
              path == final and open(os.path.join(final, "model.bin"), "rb").read() == BLOBS["model.bin"],
              str(STATE["requests"]))
finally:
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(passed)}/{len(passed) + len(failed)} dat, 0 bo qua")
sys.exit(1 if failed else 0)
