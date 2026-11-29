"""H11 (fix45, pkg): mo hinh dich offline nam o dau trong 3 kieu cai, va en<->vi
dich duoc NGAY khong can tai, cap nhat khong xoa mo hinh da tai.

Gia lap tren Linux 3 cay thu muc THAT cua ban Windows (PyInstaller onedir:
sys._MEIPASS = <thu muc exe>/_internal):
  portable : <bat ky>/SachDichPro-Windows-portable/SachDichPro.exe (khong install-info.ini)
  user     : %LOCALAPPDATA%/Programs/SachDichPro/ + install-info.ini Mode=user
  all      : Program Files/SachDichPro/ + install-info.ini Mode=all
Moi kieu chay 1 tien trinh con: sys.frozen=True, sys.executable/_MEIPASS tro vao
cay gia, CHAN MANG (socket.connect toi dia chi ngoai 127.0.0.1 -> loi), code app
CHEP sang thu muc tam (khong co offline_models canh repo -> khong "an gian").

Mo hinh: goi Argos en_vi/vi_en THAT (offline_models/ cua repo) + VinAI THAT neu
co (SACHDICH_VINAI_DIR, mac dinh ~/workspace/v166-gate/fix45/heavy/models/
vinai_ct2) - lien ket (symlink) vao _internal/offline_models nhu spec dong goi.
Khong co mo hinh that -> SKIP (khong bao dat gia).

Chay: python tests/test_h11_model_layout.py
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
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
passed, failed, skipped = [], [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def skip(name, why):
    skipped.append(name)
    print(f"[SKIP] {name} - {why}")


ARGOS = {p: os.path.join(ROOT, "offline_models", p) for p in ("en_vi", "vi_en")}
# CI: scripts/fetch_vinai.py ghi offline_models/vinai_* canh repo -> dung luon.
VINAI_SRC = os.environ.get("SACHDICH_VINAI_DIR") or (
    os.path.join(ROOT, "offline_models")
    if os.path.isdir(os.path.join(ROOT, "offline_models", "vinai_en_vi"))
    else _isolate.real_path("~/workspace/v166-gate/fix45/heavy/models/vinai_ct2")
)
VINAI = {"vinai_en_vi": os.path.join(VINAI_SRC, "en2vi"), "vinai_vi_en": os.path.join(VINAI_SRC, "vi2en")}
# Cho phep thu muc da dat ten dung (vinai_en_vi) thay cho en2vi.
for k in list(VINAI):
    if not os.path.isdir(VINAI[k]) and os.path.isdir(os.path.join(VINAI_SRC, k)):
        VINAI[k] = os.path.join(VINAI_SRC, k)

CHILD = r'''
import json, os, socket, sys
a = json.loads(sys.argv[1])
_real_connect = socket.socket.connect
net = []
def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "::1", "localhost"):
        net.append(str(addr))
        raise OSError("H11 test: mang bi chan")
    return _real_connect(self, addr)
socket.socket.connect = _guard
socket.create_connection = lambda addr, *k, **kw: (_ for _ in ()).throw(OSError("H11 test: mang bi chan"))
sys.frozen = True
sys.executable = a["exe"]
sys._MEIPASS = a["meipass"]
os.environ["LOCALAPPDATA"] = a["localappdata"]
os.environ.pop("SACHDICH_OFFLINE_MODELS", None)
os.environ.pop("SACHDICH_DATA_DIR", None)  # realfix C: kiem logic app_dir THAT cua exe
sys.path.insert(0, a["code"])
from app import config, offline_mt as om
res = {"base_dir": config.BASE_DIR, "install_dir": config.INSTALL_DIR,
       "user_models_dir": om.user_models_dir(), "search_dirs": om._search_dirs(),
       "installed_pairs": om.installed_pairs(), "libs": om.libraries_available(),
       "vinai_en_vi": om.find_vinai("en", "vi"), "vinai_vi_en": om.find_vinai("vi", "en"),
       "plans_en_vi": [str(p) for p in om._plans("en", "vi")], "m2m": om.find_m2m()}
out = {}
for s, d, text in (("en", "vi", "The patient takes amoxicillin 500 mg twice daily."),
                   ("vi", "en", "Bệnh nhân uống 2 viên mỗi ngày.")):
    try:
        out[f"{s}_{d}"] = om.translate(text, s, d, allow_download=False)
    except Exception as e:
        out[f"{s}_{d}"] = "LOI " + type(e).__name__ + ": " + str(e)[:200]
res["translations"] = out
res["net_attempts"] = net
print("H11JSON" + json.dumps(res, ensure_ascii=False))
'''


def make_layout(base, kind, with_vinai):
    if kind == "portable":
        app = os.path.join(base, "Tải về", "SachDichPro-Windows-portable")
    elif kind == "user":
        app = os.path.join(base, "LocalAppData", "Programs", "SachDichPro")
    else:
        app = os.path.join(base, "Program Files", "SachDichPro")
    om_dir = os.path.join(app, "_internal", "offline_models")
    os.makedirs(om_dir)
    with open(os.path.join(app, "SachDichPro.exe"), "wb") as f:
        f.write(b"MZ")
    for pair, src in ARGOS.items():
        os.symlink(src, os.path.join(om_dir, pair))
    if with_vinai:
        for name, src in VINAI.items():
            os.symlink(src, os.path.join(om_dir, name))
    if kind in ("user", "all"):
        with open(os.path.join(app, "install-info.ini"), "w", encoding="utf-8") as f:
            f.write(f"[Install]\nMode={kind}\nVersion=1.6.7\n")
    if kind == "all":
        os.chmod(app, 0o555)  # Program Files: user thuong khong ghi duoc
    return app


def run_child(app, local, code):
    arg = json.dumps({"exe": os.path.join(app, "SachDichPro.exe"), "meipass": os.path.join(app, "_internal"),
                      "localappdata": local, "code": code})
    env = dict(os.environ, PYTHONIOENCODING="utf-8", OMP_THREAD_LIMIT="1")
    env.pop("SACHDICH_OFFLINE_MODELS", None)
    env.pop("SACHDICH_DATA_DIR", None)  # realfix C: bien test se che logic exe dong lanh
    p = subprocess.run([sys.executable, "-c", CHILD, arg], capture_output=True, text=True, env=env,
                       timeout=900, cwd=code)
    for line in p.stdout.splitlines():
        if line.startswith("H11JSON"):
            return json.loads(line[len("H11JSON"):]), p
    return None, p


def under(path, root):
    # normpath, KHONG realpath: mo hinh trong cay gia la symlink toi mo hinh that.
    path, root = os.path.normpath(path), os.path.normpath(root)
    return path == root or path.startswith(root + os.sep)


def main():
    have_argos = all(os.path.isfile(os.path.join(p, "model", "model.bin")) for p in ARGOS.values())
    have_vinai = all(os.path.isfile(os.path.join(p, "model.bin")) for p in VINAI.values())
    if not have_argos:
        skip("H11 toan bo", f"thieu goi Argos that trong {ROOT}/offline_models (python scripts/fetch_offline_models.py)")
        return
    if not have_vinai:
        skip("H11 VinAI", f"thieu VinAI CT2 that o {VINAI_SRC} - chi kiem Argos")
    tmp = tempfile.mkdtemp(prefix="sdp_h11_", dir=os.environ.get("SACHDICH_H11_TMP"))
    try:
        code = os.path.join(tmp, "code")
        shutil.copytree(os.path.join(ROOT, "app"), os.path.join(code, "app"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        check("code chep KHONG co offline_models canh code", not os.path.exists(os.path.join(code, "offline_models")))
        for kind in ("portable", "user", "all"):
            base = os.path.join(tmp, kind)
            local = os.path.join(base, "LocalAppData")
            os.makedirs(local, exist_ok=True)
            app = make_layout(base, kind, have_vinai)
            res, p = run_child(app, local, code)
            if res is None:
                check(f"{kind}: tien trinh con chay xong", False, (p.stdout[-800:] + p.stderr[-1500:]))
                continue
            with open(os.path.join(tmp, f"h11_{kind}.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            print(f"   {kind}: {json.dumps(res, ensure_ascii=False)[:900]}")
            want_data = os.path.join(local, "SachDichPro", "data") if kind == "all" else app
            check(f"{kind}: du lieu (BASE_DIR) dung cho", os.path.realpath(res["base_dir"]) == os.path.realpath(want_data),
                  res["base_dir"])
            check(f"{kind}: mo hinh tai them -> <du lieu>/offline_models",
                  os.path.realpath(res["user_models_dir"]) == os.path.realpath(os.path.join(want_data, "offline_models")),
                  res["user_models_dir"])
            check(f"{kind}: tim mo hinh dong goi trong _internal/offline_models",
                  any(under(d, os.path.join(app, "_internal", "offline_models")) for d in res["search_dirs"]),
                  str(res["search_dirs"]))
            check(f"{kind}: en_vi + vi_en dong goi duoc nhan", {"en_vi", "vi_en"} <= set(res["installed_pairs"]),
                  str(res["installed_pairs"]))
            if have_vinai:
                check(f"{kind}: VinAI en->vi + vi->en tim thay", bool(res["vinai_en_vi"]) and bool(res["vinai_vi_en"])
                      and under(res["vinai_en_vi"], app), f"{res['vinai_en_vi']} | {res['vinai_vi_en']}")
                check(f"{kind}: en->vi dung VinAI truoc", (res["plans_en_vi"] or [""])[0] == "vinai", str(res["plans_en_vi"]))
            tr = res["translations"]
            for pair in ("en_vi", "vi_en"):
                ok = bool(tr.get(pair)) and not tr[pair].startswith("LOI")
                check(f"{kind}: dich {pair} THAT khong can mang", ok, repr(tr.get(pair)))
            check(f"{kind}: en->vi giu dung lieu 500 mg", "500 mg" in (tr.get("en_vi") or ""), repr(tr.get("en_vi")))
            check(f"{kind}: 0 lan ket noi mang ra ngoai", not res["net_attempts"], str(res["net_attempts"]))

            # --- cap nhat KHONG xoa mo hinh da tai (dung ngu nghia that cua tung kieu)
            dl = os.path.join(want_data, "offline_models", "m2m100_1.2b")
            os.makedirs(dl, exist_ok=True)
            sys.path.insert(0, code)
            from app import offline_mt as om_local  # chi doc hang so M2M_FILES
            for name, (size, _sha) in om_local.M2M_FILES.items():
                with open(os.path.join(dl, name), "wb") as f:
                    f.truncate(size)  # file thua (sparse) dung kich thuoc - find_m2m chi kiem kich thuoc
            sys.path.remove(code)
            mark = os.path.join(dl, "README.md")
            if kind == "portable":
                # Updater ZIP v1.6.7: thu muc moi vao cho, CHEP du lieu (muc chua co trong
                # ban moi) tu ban cu sang - dung chinh SWAP script cua app/update.py qua pwsh
                # o test_installer/test_apply_packaging; o day kiem ngu nghia: offline_models
                # nam o goc (canh exe), KHONG trong _internal -> nam trong danh sach carry.
                check("portable: mo hinh tai them nam NGOAI _internal (updater thay _internal)",
                      not under(dl, os.path.join(app, "_internal")), dl)
            else:
                # Setup.exe cai de: [InstallDelete] {app}\_internal roi chep dist (Excludes \offline_models).
                if kind == "all":
                    os.chmod(app, 0o755)
                shutil.rmtree(os.path.join(app, "_internal"))
                om_dir = os.path.join(app, "_internal", "offline_models")
                os.makedirs(om_dir)
                for pair, src in {**ARGOS, **(VINAI if have_vinai else {})}.items():
                    os.symlink(src, os.path.join(om_dir, pair))
                if kind == "all":
                    os.chmod(app, 0o555)
            res2, p2 = run_child(app, local, code)
            check(f"{kind}: sau cap nhat mo hinh da tai con nguyen", os.path.isfile(mark), mark)
            check(f"{kind}: sau cap nhat app van thay mo hinh da tai",
                  bool(res2) and bool(res2.get("m2m")) and under(res2["m2m"], want_data),
                  str((res2 or {}).get("m2m")) + ("" if res2 else p2.stderr[-500:]))
            if kind == "all":
                os.chmod(app, 0o755)
    finally:
        for dp, dn, _fn in os.walk(tmp):
            for d in dn:
                try:
                    os.chmod(os.path.join(dp, d), 0o755)
                except OSError:
                    pass
        keep = os.environ.get("SACHDICH_H11_KEEP")
        if keep:
            print(f"giu thu muc: {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def static_checks():
    sys.path.insert(0, ROOT)
    from app import offline_mt as om
    from app import update as upd
    spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
    check("checklist VinAI = offline_mt.VINAI_DIRS/VINAI_FILES",
          sorted(upd.VINAI_PAYLOAD_DIRS) == sorted(om.VINAI_DIRS.values())
          and tuple(upd.VINAI_PAYLOAD_FILES) == tuple(om.VINAI_FILES))
    # N5 (user 2026-11-24 23:07): mo hinh dich offline KHONG dong goi nua - thay
    # check cu "spec dong goi 2 thu muc VinAI" bang: spec khong dua offline_models
    # vao datas, chi dua 2 file nho app/model_data (dung chung cho VinAI tai ve).
    check("N5: spec KHONG dong goi mo hinh dich offline",
          "offline_models" not in spec and not any(f'"{d}"' in spec for d in upd.VINAI_PAYLOAD_DIRS))
    check("N5: spec dong goi app/model_data (vinai_config + vinai_shared_vocabulary)",
          all(f'"{f}"' in spec for f in ("vinai_config.json", "vinai_shared_vocabulary.json")))
    # CI wintest #1: sentencepiece (Windows) khong mo duoc duong dan co dau qua model_file=
    # -> moi cho nap phai qua offline_mt._spm_load (doc bytes, model_proto=).
    src_om = open(os.path.join(ROOT, "app", "offline_mt.py"), encoding="utf-8").read()
    check("sentencepiece: khong con nap bang model_file= (Windows hong voi duong dan co dau)",
          "model_file=" not in src_om and src_om.count("_spm_load(") >= 5, src_om.count("_spm_load("))
    _spm_src = os.path.join(ROOT, "offline_models", "en_vi", "sentencepiece.model")
    if os.path.isfile(_spm_src):
        _vn = os.path.join(tempfile.mkdtemp(prefix="spm "), "Tải về", "Mô hình Đặng")
        os.makedirs(_vn)
        shutil.copyfile(_spm_src, os.path.join(_vn, "sentencepiece.model"))
        _sp = om._spm_load(os.path.join(_vn, "sentencepiece.model"))
        import sentencepiece as _spmod

        with open(_spm_src, "rb") as _fh:
            _ref = _spmod.SentencePieceProcessor(model_proto=_fh.read())
        _t = "Furosemide 40 mg IV twice daily."
        check("sentencepiece: nap THAT tu thu muc co dau (Tải về/Mô hình Đặng), tach tu giong het",
              _sp.encode(_t, out_type=str) == _ref.encode(_t, out_type=str) and _sp.get_piece_size() > 1000)
    else:
        skipped.append("spm nap duong dan co dau (khong co offline_models/en_vi)")
    sys.path.remove(ROOT)
    iss = open(os.path.join(ROOT, "installer", "SachDichPro.iss"), encoding="utf-8-sig").read()
    check("Setup: KHONG chep de offline_models da tai (Excludes \\offline_models)", "\\offline_models" in iss)
    check("Setup: cai de chi xoa {app}\\_internal (mo hinh da tai o {app}\\offline_models con)",
          'Type: filesandordirs; Name: "{app}\\_internal"' in iss and 'Name: "{app}\\offline_models"' not in iss)
    check("Setup: nhap mo hinh da tai tu ban ZIP cu", "ImportItem(Src, Dst, 'offline_models')" in iss)
    check("Setup: go cai dat chi xoa mo hinh khi user chon xoa du lieu",
          "DelTree(AddBackslash(Dir) + 'offline_models'" in iss and "PurgeData" in iss)


if __name__ == "__main__":
    static_checks()
    main()
    print(f"\n{len(passed)}/{len(passed) + len(failed)} dat, {len(skipped)} bo qua")
    sys.exit(1 if failed else 0)
