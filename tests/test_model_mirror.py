"""OCRV (coordinator 2026-11-26) - nguon tai DU PHONG cho mo hinh OCR "Ky nhat".

Chay:  python tests/test_model_mirror.py      (khong can mang that - may chu HTTP cuc bo)

  A. App (model_store): nguon 1 = release models-v1 cua kho cong khai, nguon 2 =
     Hugging Face ghim commit; CUNG kich thuoc + SHA-256 (app/ocr_vlm.MODELS).
     A1 nguon 1 tra file HONG (SHA sai) -> bo, tu dung nguon 2 -> cai xong
     A2 nguon 1 tot, nguon 2 404 -> cai tu nguon 1, khong goi nguon 2
     A3 nguon 1 404 -> nguon 2 (ca LightOn va Paddle)
     A4 ca 2 nguon sai SHA -> tu choi, khong cai, khong thu muc do dang
  M. scripts/mirror_ocr_models.py (publish-models.yml):
     M1 danh sach = 4 GGUF, ten/kich thuoc/SHA lay tu ocr_vlm.MODELS, URL HF ghim commit
     M2 tai + kiem SHA -> OK, ghi SHA256SUMS.txt; tai dut giua chung -> tai tiep (Range)
     M3 SHA sai -> exit 1, xoa file (khong phat hanh)
     M4 file >= 2e9 B -> exit 1 (khong dang asset vuot gioi han)
     M5 verify-release: du 4 file dung kich thuoc -> 0; thieu / sai kich thuoc -> 1
  W. publish-models.yml co buoc mirror + upload *.gguf + verify-release.
"""

import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import io  # noqa: E402
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402

import mirror_ocr_models as MM  # noqa: E402

from app import model_store, ocr_vlm  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:400]}")


for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)

SRV = tempfile.mkdtemp(prefix="mirror srv ")
STATE = {"mode": {}, "reqs": [], "cut": set()}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        STATE["reqs"].append(self.path)
        parts = self.path.strip("/").split("/")
        src, name = parts[0], parts[-1]
        fp = os.path.join(SRV, src, name)
        if STATE["mode"].get(src) == "404" or not os.path.isfile(fp):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = open(fp, "rb").read()
        if STATE["mode"].get(src) == "corrupt":
            data = data[:-1] + bytes([data[-1] ^ 0xFF])
        start = 0
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            start = int(rng[6:].split("-")[0])
        body = data[start:]
        key = (src, name)
        if key in STATE["cut"] and not start:
            STATE["cut"].discard(key)
            body = body[: len(body) // 2]  # dut giua chung (gui thieu)
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/"

# Mo hinh gia (nho) - giu nguyen cau truc MODELS
blobs = {}
for key in ocr_vlm.MODELS:
    for part in ("model", "mmproj"):
        blobs[f"{key}.{part}.gguf"] = os.urandom(150_000 + len(blobs) * 1000)
for src in ("a", "b"):
    os.makedirs(os.path.join(SRV, src))
    for n, b in blobs.items():
        open(os.path.join(SRV, src, n), "wb").write(b)

_models_bak = json.loads(json.dumps(ocr_vlm.MODELS))
_url_bak = model_store.MODELS_BASE_URL
_cat_bak = model_store.ocr_catalog
try:
    # ---------------------------------------------------------------- M1 (MODELS that, truoc khi gia lap)
    real = MM.wanted()
    check("M1 danh sach = 4 GGUF (2 goi x model + mmproj)", len(real) == 4
          and {i["pkg"] for i in real} == {"ocr_vlm_lighton1b", "ocr_vlm_paddle"}, real)
    check("M1 ten/kich thuoc/SHA dung ocr_vlm.MODELS, URL HF ghim commit (resolve/<commit>)",
          all(any((i["name"], i["size"], i["sha256"]) == tuple(m[p]) for m in _models_bak.values()
                  for p in ("model", "mmproj")) for i in real)
          and all(f"/resolve/{m['hf_commit']}/" in i["url"] for i in real for m in _models_bak.values()
                  if m["pkg"] == i["pkg"]), real)
    check("M1 LightOn mirror tu prithivMLmods ghim ff5c331", any(
        "prithivMLmods/LightOnOCR-3-1B-GGUF/resolve/ff5c331ec2cfee9de1c8054c21ccf88b8c5b0faa/" in i["url"] for i in real))
    check("M1 --only loc theo goi", {i["pkg"] for i in MM.wanted("ocr_vlm_paddle")} == {"ocr_vlm_paddle"}
          and MM.wanted("vinai_en_vi") == [])

    for key, m in ocr_vlm.MODELS.items():
        for part in ("model", "mmproj"):
            n = f"{key}.{part}.gguf"
            m[part] = (n, len(blobs[n]), hashlib.sha256(blobs[n]).hexdigest())
    model_store.MODELS_BASE_URL = BASE + "a/"

    def _cat():
        out = _cat_bak()
        for p in out:
            p["hf_base"] = BASE + "b/"
        return out

    model_store.ocr_catalog = _cat

    def _dl(pkg):
        try:
            return model_store.download(pkg), None
        except Exception as e:  # noqa: BLE001
            return None, e

    def _reset(pkg):
        try:
            model_store.delete(pkg)
        except Exception:
            pass
        STATE["reqs"].clear()

    # ---------------------------------------------------------------- A
    for pkg in ("ocr_vlm_lighton1b", "ocr_vlm_paddle"):
        _reset(pkg)
        STATE["mode"] = {"a": "corrupt"}
        _p, err = _dl(pkg)
        st = model_store.get(pkg)
        check(f"A1 [{pkg}] nguon 1 file HONG (SHA sai) -> tu dung nguon 2, cai xong",
              err is None and st["status"] == "installed" and any(r.startswith("/a/") for r in STATE["reqs"])
              and any(r.startswith("/b/") for r in STATE["reqs"]), (err, st["status"], STATE["reqs"]))
        mp = [f for f in os.listdir(st["path"]) if f.endswith(".gguf")]
        check(f"A1 [{pkg}] file da cai dung SHA ghim (khong phai ban hong)", all(
            hashlib.sha256(open(os.path.join(st["path"], f), "rb").read()).hexdigest()
            == hashlib.sha256(blobs[f]).hexdigest() for f in mp) and len(mp) == 2, mp)
        _reset(pkg)
        STATE["mode"] = {"b": "404"}
        _p, err = _dl(pkg)
        check(f"A2 [{pkg}] nguon 1 tot, nguon 2 404 -> cai tu nguon 1, khong goi nguon 2",
              err is None and model_store.get(pkg)["status"] == "installed"
              and not any(r.startswith("/b/") for r in STATE["reqs"]), (err, STATE["reqs"]))
        _reset(pkg)
        STATE["mode"] = {"a": "404"}
        _p, err = _dl(pkg)
        check(f"A3 [{pkg}] nguon 1 404 -> nguon 2, cai xong", err is None
              and model_store.get(pkg)["status"] == "installed", err)
        _reset(pkg)
        STATE["mode"] = {"a": "corrupt", "b": "corrupt"}
        _p, err = _dl(pkg)
        final = os.path.join(model_store.models_root(), pkg)
        check(f"A4 [{pkg}] ca 2 nguon sai SHA -> tu choi, khong cai, khong thu muc do dang",
              err is not None and model_store.get(pkg)["status"] == "missing" and not os.path.exists(final),
              (type(err).__name__, str(err)[:200]))
        check(f"A4 [{pkg}] loi bao ro sai ma kiem tra (IntegrityError)", type(err).__name__ == "IntegrityError",
              type(err).__name__)
        _reset(pkg)
    STATE["mode"] = {}

    # ---------------------------------------------------------------- M2-M4 (may chu cuc bo)
    def _local_wanted(only=""):
        out = []
        for key, m in ocr_vlm.MODELS.items():
            for name, size, sha in (m["model"], m["mmproj"]):
                out.append({"pkg": m["pkg"], "name": name, "size": size, "sha256": sha, "url": BASE + "b/" + name})
        return out

    _w_bak = MM.wanted
    MM.wanted = _local_wanted
    D = tempfile.mkdtemp(prefix="mirror dst ")
    first = next(iter(blobs))
    STATE["cut"] = {("b", first)}
    o, e = io.StringIO(), io.StringIO()
    with redirect_stdout(o), redirect_stderr(e):
        rc = MM.fetch(D, sleep=0)
    sums = open(os.path.join(D, "SHA256SUMS.txt")).read() if os.path.exists(os.path.join(D, "SHA256SUMS.txt")) else ""
    check("M2 tai + kiem SHA 4 file -> exit 0, SHA256SUMS.txt du 4 dong", rc == 0 and sums.count("  ") == 4
          and all(hashlib.sha256(blobs[n]).hexdigest() in sums for n in blobs), (rc, e.getvalue()))
    check("M2 tai dut giua chung -> tai tiep bang Range (file cuoi dung SHA)",
          hashlib.sha256(open(os.path.join(D, first), "rb").read()).hexdigest()
          == hashlib.sha256(blobs[first]).hexdigest() and not [f for f in os.listdir(D) if f.endswith(".part")])
    D2 = tempfile.mkdtemp(prefix="mirror bad ")
    STATE["mode"] = {"b": "corrupt"}
    e = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(e):
        rc = MM.fetch(D2, sleep=0)
    STATE["mode"] = {}
    check("M3 SHA sai -> exit 1, file bi xoa (khong phat hanh)", rc == 1 and "SHA-256" in e.getvalue()
          and not [f for f in os.listdir(D2) if f.endswith(".gguf")], (rc, e.getvalue(), os.listdir(D2)))
    MM.wanted = lambda only="": [{"pkg": "x", "name": "big.gguf", "size": 2_000_000_000, "sha256": "0" * 64,
                                  "url": BASE + "b/big.gguf"}]
    e = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(e):
        rc = MM.fetch(tempfile.mkdtemp(prefix="mirror big "), sleep=0)
    check("M4 file >= 2e9 B -> exit 1 truoc khi tai", rc == 1 and "2e9" in e.getvalue(), e.getvalue())
    MM.wanted = _w_bak

    # ---------------------------------------------------------------- M5
    full = {"assets": [{"name": i["name"], "size": i["size"]} for i in MM.wanted()] + [{"name": "x.zip", "size": 1}]}
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        r_ok = MM.verify_release("o/r", "models-v1", fetch_json=lambda u: full)
        r_miss = MM.verify_release("o/r", "models-v1", fetch_json=lambda u: {"assets": full["assets"][1:]})
        r_size = MM.verify_release("o/r", "models-v1", fetch_json=lambda u: {"assets": [
            dict(a, size=a["size"] - 1) if i == 0 else a for i, a in enumerate(full["assets"])]})
    check("M5 verify-release: du 4 GGUF dung kich thuoc -> 0", r_ok == 0)
    check("M5 verify-release: thieu 1 file -> 1", r_miss == 1)
    check("M5 verify-release: sai kich thuoc -> 1", r_size == 1)
finally:
    srv.shutdown()
    ocr_vlm.MODELS.clear()
    ocr_vlm.MODELS.update({k: dict(v, model=tuple(v["model"]), mmproj=tuple(v["mmproj"]))
                           for k, v in _models_bak.items()})
    model_store.MODELS_BASE_URL = _url_bak
    model_store.ocr_catalog = _cat_bak

# ---------------------------------------------------------------- W
WF = os.environ.get("SACHDICH_STAGE_WF") or os.path.join(ROOT, "..", "gh_chunks165", "stage_public_workflows",
                                                         ".github", "workflows")
if not os.path.isdir(WF):
    WF = os.path.join(ROOT, ".github", "workflows")
pm = os.path.join(WF, "publish-models.yml")
if os.path.isfile(pm):
    t = open(pm, encoding="utf-8").read()
    i_f, i_r, i_v = (t.find("mirror_ocr_models.py fetch"), t.find("softprops/action-gh-release"),
                     t.find("mirror_ocr_models.py verify-release"))
    check("W1 publish-models: mirror (fetch) TRUOC phat hanh, verify-release SAU", 0 < i_f < i_r < i_v, (i_f, i_r, i_v))
    check("W2 publish-models: upload dist_models/*.gguf", "dist_models/*.gguf" in t)
else:
    print(f"[BO QUA] W: khong co {pm}")
check("W3 app thu models-v1 TRUOC, HF SAU cho goi OCR",
      [h for _l, h in model_store._sources({"kind": "ocr_vlm", "id": "ocr_vlm_lighton1b"})] == ["ocr_repo", "ocr_hf"])

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
