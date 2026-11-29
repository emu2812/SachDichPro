"""OCRV (v1.6.7): muc OCR "Kỹ nhất" - app/ocr_vlm.py + noi vao ocr_engine/model_store/config/i18n.

Dac ta: ~/workspace/v166-gate/ocr_vlm/REPORT.md muc 9 (+ 0, 3, 6, 7, 8).
Fixture: tests/fixtures/ocr_vlm/pages.json.gz = chu + conf tung tu cua OCR hien
tai, chu VLM THAT (LightOnOCR-3 1B / PaddleOCR-VL da chay that), chu dung (ref)
- KHONG co anh (tests chay nhanh, khong can mo hinh 2 GB).

  A. Luat S BANG CODE TRONG APP (merge_into_result) tren 23 trang + 9 trang moi:
     dung so do lai (23 trang 5 sai/0 ngam, 9 trang 23/0); moi chu thay deu vang;
     khong bao gio bo chu; PaddleOCR-VL (luat C) khong thay chu nao.
  B. 3 loi ngam cua A ("04-25", "4.1)", "x"->"×") vang o CA muc Chuẩn va Kỹ nhất.
  C. Khong thay chu CJK (zh/ja/ko) - chi to vang.
  D. Gia lap RAM: <2,9 GB -> lui Chuẩn + DUNG 1 cau; 2,9-3,3 -> Paddle chi to vang
     + 1 cau; giua chung <0,6 GB -> dung bo doc lai, cac trang sau Chuẩn.
  E. llama-server (gia, tien trinh THAT) tat sau Tam dung / Dung / dong app.
  F. Chay lai khong doc lai trang da xong (cache theo noi dung anh).
  G. model_store: goi ocr_vlm_* rieng danh muc dich; tai 2 nguon, SHA sai -> khong
     cai, khong file do; che do chi-dich-online khong anh huong.
  H. config + i18n: ocr_read_mode mac dinh "standard", nho qua khoi dong lai; du
     chuoi vi/en/fr.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import gzip  # noqa: E402
import hashlib  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import unicodedata  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from app import (  # noqa: E402
    config,
    i18n,
    model_store,
    ocr_engine,  # noqa: E402
    ocr_vlm,
)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


with gzip.open(os.path.join(ROOT, "tests", "fixtures", "ocr_vlm", "pages.json.gz"), "rt", encoding="utf-8") as _f:
    FX = json.load(_f)

LABELS = ["Antigen", "B cell", "Plasma cell", "IgM"]


def fig_filter(pid, vlm):
    """Quy uoc cham cua scripts/plans.py: trang syn_figure bo dong nhan hinh."""
    if pid != "syn_figure" or vlm is None:
        return vlm
    keep = []
    words = " ".join(LABELS).split()
    for ln in vlm.split("\n"):
        s = ln.strip()
        if s in LABELS or (s and all(w in words for w in s.split()) and len(s.split()) <= 7):
            continue
        keep.append(ln)
    return "\n".join(keep)


def mk_res(p):
    blocks = [{"text": t, "words": [{"text": w, "conf": c} for w, c in ws]} for t, ws in p["blocks"]]
    low = [w["text"] for b in blocks for w in b["words"] if 0 < w["conf"] < p["min_conf"]]
    return {"text": p["text"], "blocks": blocks, "low_conf_words": low, "warnings": []}


def score(p, rule, model):
    """(sai, ngam, vang, thay, res_moi). Cham nhu plans.py: can tung khoi voi ref."""
    res = mk_res(p)
    ocr_vlm.flag_standard(res["blocks"], p["lang"])
    vlm = p.get("vlm_" + model) if rule != "standard" else None
    vlm = fig_filter(p["id"], ocr_vlm.vlm_clean(vlm)) if vlm is not None else None
    eff = rule if vlm is not None else "standard"
    new, st = ocr_vlm.merge_into_result(res, vlm if vlm is not None else "", p["lang"], p["min_conf"], eff) \
        if eff != "standard" else ocr_vlm.merge_into_result(res, None, p["lang"], p["min_conf"], "standard")
    lang = ocr_vlm.lang_family(p["lang"])
    refu = ocr_vlm.units(lang, unicodedata.normalize("NFC", p["ref"]).replace("\u2212", "-"))
    lines_old, _ = ocr_vlm.build_lines(res, lang)
    lines_new, _ = ocr_vlm.build_lines(new, lang)
    # vang THEO TUNG TU (nhu plans.py) = quyet dinh cua decide_tokens trong app
    dec = ocr_vlm.decide_tokens(lines_old, vlm if eff != "standard" else None, lang, p["min_conf"], eff)
    flag_of = {(li, i): fl for li, i, _t, _f, fl, _o, _a in dec}
    lowset = set(new["low_conf_words"])
    err = silent = flags = 0
    for li, (lo, ln) in enumerate(zip(lines_old, lines_new)):
        toks = [t for t, *_ in lo]
        if p["id"] == "syn_figure" and " ".join(toks) in LABELS + ["Antigen B cell Plasma cell"]:
            continue
        gt = ocr_vlm.window_align(toks, refu)
        for i, (t_new, _c, ref, _x) in enumerate(ln):
            fl = flag_of[(li, i)]
            # tu da vang THEO TUNG TU thi chu cua no PHAI co trong low_conf_words (GUI to theo chu)
            assert not fl or (t_new if lang not in ocr_vlm.CJK_LANGS else
                              str(new["blocks"][ref[0]]["words"][ref[1]]["text"])) in lowset, (p["id"], t_new)
            wrong = gt[i] is not None and t_new != gt[i]
            err += wrong
            silent += wrong and not fl
            flags += fl
    return err, silent, flags, len(st["replaced"]), new, res


# ---------------------------------------------------------------- FIXR: Ky nhat KHONG BAO GIO thay
# (LUAT USER 28/11 21:46-21:47): tren CA 32 trang x 2 bo doc x luat S/C: 0 thay, chu trang giu
# nguyen, moi cho bo doc lan hai doc khac -> chu GOC vang; loi ngam khong tang (S/C set23 0, ho9 0).
_tot = {}
for _set in ("set23", "ho9"):
    for _rule in ("S", "C"):
        for _model in ("lighton1b", "paddle"):
            _sil = 0
            for _p in FX[_set]:
                if _p.get("vlm_" + _model) is None:
                    continue
                _e, _s, _f, _nrep, _new, _res = score(_p, _rule, _model)
                _sil += _s
                _r2 = mk_res(_p)
                ocr_vlm.flag_standard(_r2["blocks"], _p["lang"])
                _n2, _st2 = ocr_vlm.merge_into_result(_r2, fig_filter(_p["id"], ocr_vlm.vlm_clean(_p["vlm_" + _model])),
                                                      _p["lang"], _p["min_conf"], _rule)
                check(f"FIXR Ky nhat 0 thay {_set}/{_p['id']} {_rule}/{_model}",
                      _nrep == 0 and not _st2["replaced"] and _n2["text"] == _r2["text"]
                      and all(x["from"] in _n2["low_conf_words"] for x in _st2.get("suggested") or []),
                      f"thay={_st2['replaced'][:3]}")
            _tot[(_set, _rule, _model)] = _sil
check("FIXR Ky nhat: loi ngam S/C = 0 tren ca 32 trang (lighton1b)",
      all(v == 0 for (st_, r_, m_), v in _tot.items() if m_ == "lighton1b"), f"{_tot}")
print("FIXR ngam theo bo:", _tot)


# ---------------------------------------------------------------- A + C
# FIXA 2026-11-26 (G3b BLOCKER-1/V1/MINOR-4): luat S chi thay khi do giong >= 0,5,
# khong CJK, KHONG CO CHU SO. Do lai that (FIXA/logs/measure_rule_s_after.log):
# truoc 5/0/15 + 23/0/37; sau 6/0/14 + 31/0/29 - 9 lan thay DUNG bi mat, CA 9 do
# luat "khong thay token co so" ('1'->'to'; '0-1:'/'3-5:'/'5—10%,' -> gach '–'),
# luat do giong chan 0 lan thay dung; loi NGAM van 0 o ca hai bo (cac token nay van vang).
# FIXF-S 2026-11-27 (G3e-M1, don vi ghep): ho9 31/0/29 -> 33/0/27. Dung 2 lan thay
# bi mat, CA 2 la 'mÌ/kg' -> 'ml/kg' (ho_vi_blur_heavy_200 + ho_vi_faint_200, ref
# 'ml/kg'): token co phan don vi 'kg' -> luat S khong bao gio thay, chi to vang.
# Loi NGAM van 0 (2 token nay vang). set23 khong doi.
# FIXG-S 2026-11-27 (NGUYEN TAC CHUNG cua parent: chi thay khi chu OCR goc KHONG phai
# tu hop le + cam thay ky hieu toan Sm): set23 6/0/14 -> 14/0/0, ho9 33/0/27 -> 38/0/0.
# Mat 27 lan thay DUNG (24 doi dau tieng Viet: chuyến/thế x5/mới/dân/phối x13/cần x2/kiếu;
# Clinique->clinique; '='->'-'; 'x'->'×'), go 14 lan thay SAI (tống x2, Cần, phổi x5,
# thùy x3, lẫn x3). Loi NGAM van 0: moi token do van VANG. Chi tiet tung lan:
# ~/workspace/v166-gate/fix45/final/FIXG/S/REPORT_FIXG_S.md muc 4.
for setname, exp in (("set23", (14, 0, 0)), ("ho9", (38, 0, 0))):
    E = S = R = 0
    never_silent_replace = True
    no_drop = True
    cjk_same = True
    for p in FX[setname]:
        e, s, _f, r, new, old = score(p, "S", "lighton1b")
        E += e
        S += s
        R += r
        low = set(new["low_conf_words"])
        for b in new["blocks"]:
            for w in b["words"]:
                if w.get("vlm_replaced_from") is not None and w["text"] not in low:
                    never_silent_replace = False
        nw_old = sum(1 for b in old["blocks"] for w in b["words"] if str(w["text"]).strip())
        nw_new = sum(1 for b in new["blocks"] for w in b["words"] if str(w["text"]).strip())
        if nw_old != nw_new or len(new["text"].split()) != len(old["text"].split()):
            no_drop = False
        if ocr_vlm.lang_family(p["lang"]) in ocr_vlm.CJK_LANGS and (
                new["text"] != old["text"] or [w["text"] for b in new["blocks"] for w in b["words"]]
                != [w["text"] for b in old["blocks"] for w in b["words"]]):
            cjk_same = False
    check(f"A [{setname}] luat S trong app: {exp[0]} sai / {exp[1]} ngam / {exp[2]} lan thay",
          (E, S, R) == exp, f"(do: {E}/{S}, thay {R})")
    check(f"A [{setname}] moi chu bi thay deu VANG (khong bao gio thay im lang)", never_silent_replace)
    check(f"A [{setname}] khong bo / them chu nao (so tu khoi + chu trang giu nguyen)", no_drop)
    check(f"C [{setname}] trang CJK: chu khong doi (chi to vang)", cjk_same)

# FIXJ-S2 (coordinator quyet dinh 1): decide_tokens to vang tu conf <= 0 nhu
# flag_standard -> ho9 C 38/3 -> 38/1 (het 'jg'/'jpg' = µg conf 0 im lang; con 'phối').
# FIXQ: luat (6) 'phối' (phổi doc nham, conf 96,9) -> vang => ho9 C 38/1 -> 38/0.
for setname, exp in (("set23", (14, 0)), ("ho9", (38, 0))):
    E = S = R = 0
    for p in FX[setname]:
        e, s, _f, r, _n, _o = score(p, "C", "paddle")
        E, S, R = E + e, S + s, R + r
    check(f"A [{setname}] PaddleOCR-VL luat C: {exp[0]} sai / {exp[1]} ngam, 0 lan thay chu",
          (E, S) == exp and R == 0, f"(do: {E}/{S}, thay {R})")

# muc Chuan (khong VLM): 23 trang 14/0 (Q90 + 'x' -> 0 ngam), 9 trang 38/3
# (FIXJ-S2: 38/5 -> 38/3, conf 0 'jg'/'jpg' nay vang; con 'phối,' 'phối' '3-5:')
# FIXQ: 'phối,' 'phối' nay vang (luat (6)) -> 38/3 -> 38/1 (con '3-5:' = gach noi thay gach ngang, cung nghia).
for setname, exp in (("set23", (14, 0)), ("ho9", (38, 1))):
    E = S = 0
    for p in FX[setname]:
        e, s, _f, _r, _n, _o = score(p, "standard", None)
        E, S = E + e, S + s
    check(f"B [{setname}] muc Chuẩn (Q90 + luat x): {exp[0]} sai / {exp[1]} ngam", (E, S) == exp, f"(do: {E}/{S})")

# C tong hop: CJK chu nhieu muc tin cay thap + VLM doc khac -> khong thay
res_c = {"text": "免疫球蛋白", "blocks": [{"text": "免疫球蛋白", "words": [{"text": "免疫球蛋白", "conf": 20.0}]}],
         "low_conf_words": ["免疫球蛋白"]}
new_c, st_c = ocr_vlm.merge_into_result(res_c, "免疫球蛋自", "zh-CN", 60, "S")
check("C CJK conf 20 + VLM doc khac 1 chu -> KHONG thay, van vang",
      new_c["text"] == "免疫球蛋白" and not st_c["replaced"] and "免疫球蛋白" in new_c["low_conf_words"])

# ---------------------------------------------------------------- B: 3 loi ngam cua A
sil = {p["id"]: p for p in FX["silent_a"]}
targets = {"syn_table": ["04-25"], "syn_formula": ["4.1)", "x"]}
for pid, toks in targets.items():
    p = sil[pid]
    words = [{"text": w, "conf": c} for w, c in p["words"]]
    extra = ocr_vlm.flag_standard([{"words": words}], "en")
    for t in toks:
        ws = [w for w in words if w["text"] == t]
        own = [w for w in ws if 0 < w["conf"] < p["min_conf"]]
        rest = [w for w in ws if w not in own]
        check(f"B muc Chuẩn: moi '{t}' ({pid}, conf {[round(w['conf'], 1) for w in ws]}) duoc to vang",
              rest and t in extra and all(w.get("flag_q90") or w.get("flag_x") for w in rest))
    # Ky nhat: dung OCR theo dong (moi dong 1 khoi), chu VLM that cua trang
    lines = p["text"].split("\n")
    it = iter(words)
    blocks = []
    for ln in lines:
        n = len(ln.split())
        blocks.append({"text": ln, "words": [next(it) for _ in range(n)]})
    res = {"text": p["text"], "blocks": blocks,
           "low_conf_words": [w["text"] for w in words if 0 < w["conf"] < p["min_conf"]]}
    res["low_conf_words"] += [x for x in ocr_vlm.flag_standard(blocks, "en") if x not in res["low_conf_words"]]
    vlm = next(q for q in FX["set23"] if q["id"] == pid)["vlm_lighton1b"]
    new, st = ocr_vlm.merge_into_result(res, ocr_vlm.vlm_clean(vlm), "en", p["min_conf"], "S")
    for t in toks:
        fixed = [r["to"] for r in st["replaced"] if r["from"] == t]
        shown = fixed[0] if fixed else t
        check(f"B muc Kỹ nhất: '{t}' ({pid}) vang" + (f" (da thay -> '{shown}', van vang)" if fixed else ""),
              shown in new["low_conf_words"])

# ---------------------------------------------------------------- D/E/F: Manager + llama-server gia
TMP = tempfile.mkdtemp(prefix="ocrv_")
FAKE = os.path.join(ROOT, "tests", "fake_llama_server.py")
os.environ["SACHDICH_LLAMA_SERVER"] = FAKE
LOG = os.path.join(TMP, "req.log")
os.environ["FAKE_LLAMA_LOG"] = LOG
page_fx = next(q for q in FX["set23"] if q["id"] == "syn_formula")
TXT = os.path.join(TMP, "vlm.txt")
with open(TXT, "w", encoding="utf-8") as f:
    f.write(page_fx["vlm_lighton1b"])
os.environ["FAKE_LLAMA_TEXT"] = TXT

MDIR = os.path.join(TMP, "models")
INSTALLED = {"lighton1b": True, "paddle": True}
_orig = {"is_installed": ocr_vlm.is_installed, "model_paths": ocr_vlm.model_paths, "cache_dir": ocr_vlm.cache_dir}


def _fake_paths(key):
    d = os.path.join(MDIR, key)
    os.makedirs(d, exist_ok=True)
    out = []
    for n in ("m.gguf", "p.gguf"):
        fp = os.path.join(d, n)
        if not os.path.exists(fp):
            open(fp, "wb").close()
        out.append(fp)
    return tuple(out)


ocr_vlm.is_installed = lambda k: INSTALLED.get(k, False)
ocr_vlm.model_paths = _fake_paths
ocr_vlm.cache_dir = lambda k: os.path.join(TMP, "cache", k)


def n_req():
    try:
        with open(LOG, encoding="utf-8") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def img_for(i):
    im = Image.new("RGB", (400, 560), "white")
    im.putpixel((i % 400, 5), (0, 0, 0))  # anh khac nhau -> trang khac nhau
    return im


def run_page(i, settings=None):
    s = {"ocr_read_mode": "best", "ocr_min_conf": 60}
    s.update(settings or {})
    ocr_vlm.set_page(str(i + 1))
    return ocr_vlm.second_read(img_for(i), mk_res(page_fx), "en", s)


def live():
    return [x for x in ocr_vlm.live_servers()]


got = []
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
r0 = run_page(0)
check("D RAM 8 GB -> LightOn-1B doc that (1 request, luat S, thay chu + vang), khong cau bao lui",
      n_req() == 1 and (r0.get("ocr_vlm") or {}).get("model") == "lighton1b"
      and not any(k.startswith("ocr_vlm_fb") for k, _ in got), f"{got}")
with open(LOG, encoding="utf-8") as f:
    a0 = json.loads(f.readline())
check("D tham so server: -c 4096 --cache-ram 0; max_tokens >= 600", a0["ctx"] == "4096" and a0["cache_ram"] == "0"
      and int(a0["max_tokens"]) >= 600, f"{a0}")
check("D server van song giua 2 trang trong dot (khong nap lai moi trang)", len(live()) == 1)
# F: chay lai cung trang -> cache, khong request moi
r0b = run_page(0)
check("F doc lai cung trang -> lay cache, 0 request moi, ket qua giong het",
      n_req() == 1 and r0b["text"] == r0["text"] and r0b["ocr_vlm"]["cached"] is True)
ocr_vlm.end_job()
check("E ket thuc dot -> llama-server da tat", not live())
# F: khoi dong lai app (Manager moi) -> van khong doc lai
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(None)
r0c = run_page(0)
check("F 'khoi dong lai app' (Manager moi) -> trang da xong KHONG doc lai, khong mo server",
      n_req() == 1 and r0c["text"] == r0["text"] and not live())
ocr_vlm.end_job()

# D: <2,9 GB -> Chuẩn + dung 1 cau cho ca dot
got.clear()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "2.5"
outs = [run_page(i) for i in (10, 11, 12)]
fb = [k for k, _ in got if k.startswith("ocr_vlm_fb")]
check("D RAM 2,5 GB -> 3 trang deu OCR Chuẩn, khong mo server, DUNG 1 cau 'ocr_vlm_fb_standard'",
      fb == ["ocr_vlm_fb_standard"] and all("ocr_vlm" not in o for o in outs) and not live()
      and n_req() == 1, f"{got}")
check("D cau bao (vi/en/fr) dung nguyen van REPORT muc 6",
      i18n.STRINGS["vi"]["ocr_vlm_fb_standard"].startswith("Máy đang thiếu RAM trống nên lần này chỉ dùng OCR Chuẩn")
      and i18n.STRINGS["en"]["ocr_vlm_fb_standard"].startswith("Low free memory, so this run uses Standard OCR only")
      and i18n.STRINGS["fr"]["ocr_vlm_fb_paddle"].startswith("Mémoire libre insuffisante : le mode Maximal utilise"))
ocr_vlm.end_job()

# D: 2,9-3,3 GB -> Paddle luat C (chi to vang)
got.clear()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "3.0"
outs = [run_page(i) for i in (20, 21)]
check("D RAM 3,0 GB -> PaddleOCR-VL luat C: 0 chu bi thay, DUNG 1 cau 'ocr_vlm_fb_paddle'",
      [k for k, _ in got if k.startswith("ocr_vlm_fb")] == ["ocr_vlm_fb_paddle"]
      and all((o.get("ocr_vlm") or {}).get("model") == "paddle" and not o["ocr_vlm"]["replaced"] for o in outs)
      and all(o["text"] == page_fx["text"] for o in outs), f"{got}")
ocr_vlm.end_job()
check("E sau dot Paddle -> server da tat", not live())

# D: giua chung tut < 0,6 GB -> dung bo doc lai
got.clear()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
run_page(30)
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "0.5"
o31 = run_page(31)
o32 = run_page(32)
check("D giua chung RAM 0,5 GB -> dung bo doc lai (tat server) + 1 cau 'ocr_vlm_lowram_stop'; trang sau Chuẩn",
      [k for k, _ in got].count("ocr_vlm_lowram_stop") == 1 and not live()
      and "ocr_vlm" not in o31 and "ocr_vlm" not in o32, f"{[k for k, _ in got]}")
# Tiep tuc sau khi giai phong RAM -> bat lai Ky nhat
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
ocr_vlm.clear_pause()
o33 = run_page(33)
check("D bam Tiep tuc (RAM da du) -> Kỹ nhất bat lai", (o33.get("ocr_vlm") or {}).get("model") == "lighton1b")
ocr_vlm.end_job()

# D: RAM tut GIUA 1 request (luong theo doi 2 s) -> cat request ngay
os.environ["FAKE_LLAMA_MODE"] = "slow"
got.clear()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
holder = {}
n_before = n_req()
th = threading.Thread(target=lambda: holder.update(r=run_page(40)))
th.start()
t_wait = time.time()
while n_req() == n_before and time.time() - t_wait < 30:
    time.sleep(0.05)
time.sleep(1.0)
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "0.4"
t0 = time.time()
th.join(30)
check("D RAM tut giua 1 trang -> cat request trong <= 4 s, giu ket qua Chuẩn, tat server",
      not th.is_alive() and time.time() - t0 <= 4.5 and "ocr_vlm" not in holder.get("r", {"ocr_vlm": 1})
      and not live() and "ocr_vlm_lowram_stop" in [k for k, _ in got], f"{time.time() - t0:.1f}s {got}")
ocr_vlm.end_job()

# E: Tam dung giua trang -> doc xong trang roi tat server
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
ocr_vlm.begin_job(None)
holder = {}
n_before = n_req()
th = threading.Thread(target=lambda: holder.update(r=run_page(50)))
th.start()
while n_req() == n_before and th.is_alive():
    time.sleep(0.05)
ocr_vlm.request_pause()
alive_during = bool(live())
th.join(60)
check("E Tam dung giua trang: trang dang doc DUOC doc xong (co ket qua VLM), roi server tat",
      alive_during and (holder.get("r") or {}).get("ocr_vlm") is not None and not live())
ocr_vlm.clear_pause()
ocr_vlm.end_job()

# E: Dung giua trang -> cat ngay, trang danh dau chua xong
ocr_vlm.begin_job(None)
holder = {}
n_before = n_req()
th = threading.Thread(target=lambda: holder.update(r=run_page(60)))
th.start()
while n_req() == n_before and th.is_alive():
    time.sleep(0.05)
time.sleep(0.5)
pids = [s.proc.pid for s in live() if s.proc]
t0 = time.time()
ocr_vlm.cancel()
th.join(15)
dt = time.time() - t0
check("E Dung giua trang: cat request + tat server <= 3 s; trang co co 'ocr_vlm_incomplete'",
      not th.is_alive() and dt <= 3 and not live() and (holder.get("r") or {}).get("ocr_vlm_incomplete") is True,
      f"{dt:.1f}s")
ocr_vlm.end_job()
# F: trang bi Dung -> lan sau doc lai (khong co cache do)
os.environ["FAKE_LLAMA_MODE"] = "normal"
ocr_vlm.begin_job(None)
n_before = n_req()
r60 = run_page(60)
check("F trang bi Dung giua chung -> lan chay lai DOC LAI (khong lay cache do dang)",
      n_req() == n_before + 1 and (r60.get("ocr_vlm") or {}).get("cached") is False)
ocr_vlm.end_job()

# E: dong app (shutdown_all) khi server dang song ngoai dot
ocr_vlm.MANAGER = ocr_vlm.Manager()
os.environ["FAKE_LLAMA_MODE"] = "normal"
run_page(70)  # ngoai dot: server cho 120 s ranh roi moi tat
procs = [s.proc for s in live() if s.proc]
ocr_vlm.shutdown_all()
time.sleep(0.3)
check("E dong app -> shutdown_all tat moi llama-server (tien trinh thoat that)",
      procs and all(p.poll() is not None for p in procs) and not live())

# loi trang: vong lap / rong / length -> giu Chuan + cau bao theo trang
for mode, why in (("loop", "loop"), ("empty", "empty"), ("length", "length")):
    os.environ["FAKE_LLAMA_MODE"] = mode
    got.clear()
    ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
    rr = run_page(80 + len(mode))
    check(f"E loi '{mode}' -> giu ket qua Chuẩn + cau 'ocr_vlm_page_fail' (why={why}), khong cache",
          "ocr_vlm" not in rr and any(k == "ocr_vlm_page_fail" and kw.get("why") == why for k, kw in got)
          and not os.path.exists(os.path.join(TMP, "cache", "lighton1b", hashlib.sha256(
              ocr_vlm.page_image_png(img_for(80 + len(mode)))[0]).hexdigest() + ".json")), f"{got}")
    ocr_vlm.end_job()
os.environ["FAKE_LLAMA_MODE"] = "normal"
check("E sau moi loi -> khong con llama-server nao", not live())

# chua tai mo hinh nao -> Chuan + 1 cau
INSTALLED.update(lighton1b=False, paddle=False)
got.clear()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
run_page(90)
run_page(91)
check("D chua tai mo hinh -> Chuẩn + DUNG 1 cau 'ocr_vlm_no_model'", [k for k, _ in got] == ["ocr_vlm_no_model"])
ocr_vlm.end_job()
INSTALLED.update(lighton1b=True, paddle=True)

# ocr_engine.ocr_page: loi trong lop ocr_vlm KHONG bao gio lam mat trang
_sr = ocr_vlm.second_read
ocr_vlm.second_read = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    _impl = ocr_engine._ocr_page_impl
    ocr_engine._ocr_page_impl = lambda img, lang, s, t=None, p=None: mk_res(page_fx) | {"avg_conf": 80}
    rr = ocr_engine.ocr_page(img_for(1), "en", {"ocr_read_mode": "best"})
    check("ocr_page: ocr_vlm nem loi -> giu ket qua Chuẩn (+ degraded_layers), khong mat trang",
          rr["text"] == page_fx["text"] and rr["degraded_layers"] >= 1)
    ocr_vlm.second_read = _sr
    rr = ocr_engine.ocr_page(img_for(1), "en", {"ocr_read_mode": "standard"})
    check("ocr_page muc Chuẩn: Q90/x them vao low_conf_words, khong doi chu",
          rr["text"] == page_fx["text"] and "x" in rr["low_conf_words"] and rr.get("ocr_read_mode") == "standard")
finally:
    ocr_engine._ocr_page_impl = _impl
    ocr_vlm.second_read = _sr

# ---------------------------------------------------------------- J. FIXA (G3b vong 2)
def mkb(blocks, min_conf=60):
    bl = [{"text": " ".join(w for w, _ in ws), "words": [{"text": w, "conf": c} for w, c in ws]} for ws in blocks]
    low = [w["text"] for b in bl for w in b["words"] if 0 < w["conf"] < min_conf]
    return {"text": "\n".join(b["text"] for b in bl), "blocks": bl, "low_conf_words": low, "warnings": []}


def s_rule(blocks, vlm, lang):
    res = mkb(blocks)
    res["low_conf_words"] += [x for x in ocr_vlm.flag_standard(res["blocks"], lang) if x not in res["low_conf_words"]]
    new, st = ocr_vlm.merge_into_result(res, ocr_vlm.vlm_clean(vlm), lang, 60, "S")
    return new, [(r["from"], r["to"]) for r in st["replaced"]]


# BLOCKER-1: VLM bo sot khoi chu thich / tra trang khac -> KHONG thay chu khong lien quan
body = [("Heparin", 96), ("is", 97), ("given", 96), ("as", 97), ("a", 97), ("bolus", 95), ("of", 97), ("80", 96),
        ("units/kg", 93), ("followed", 95), ("by", 97), ("an", 96), ("infusion", 95)]
caption = [("Figure", 95), ("2.", 95), ("Warfarin", 55), ("overlap", 52), ("of", 96), ("therapy", 58)]
new, rp = s_rule([body, caption], "Heparin is given as a bolus of 80 units/kg followed by an infusion", "en")
check("J BLOCKER-1 VLM bo chu thich hinh: 'Warfarin' KHONG bi thay ('given'), van vang",
      rp == [] and "Warfarin" in new["blocks"][1]["text"] and "Warfarin" in new["low_conf_words"], f"{rp}")
new, rp = s_rule([[("The", 96), ("patient", 95), ("received", 55), ("the", 97), ("dose", 50), ("of", 96),
                   ("heparin", 52)]], "The weather of the city is warm and the market of fish opened today", "en")
check("J BLOCKER-1 VLM trang khac (en): 'dose'->'city', 'received'->'of' KHONG thay; chu goc giu + vang",
      rp == [] and new["text"] == "The patient received the dose of heparin"
      and {"received", "dose", "heparin"} <= set(new["low_conf_words"]), f"{rp}")
new, rp = s_rule([[("Bệnh", 96), ("nhân", 96), ("được", 55), ("dùng", 52), ("thuốc", 96), ("lợi", 50), ("tiểu", 96)]],
                 "Hôm nay trời mưa và chợ cá bán thuốc lá rất đắt", "vi")
check("J BLOCKER-1 VLM trang khac (vi): 'được'->'mưa', 'lợi'->'lá' KHONG thay; van vang",
      rp == [] and new["text"] == "Bệnh nhân được dùng thuốc lợi tiểu" and {"được", "lợi"} <= set(new["low_conf_words"]),
      f"{rp}")
new, rp = s_rule([[("Give", 95), ("2", 95), ("tabIets", 50), ("daily", 95)]], "Give 2 tablets daily", "en")
# FIXR (LUAT USER 28/11): Ky nhat KHONG BAO GIO thay -> chi GOI Y, chu goc giu nguyen + vang.
check("J luat S KHONG thay loi OCR that 'tabIets' (chi goi y 'tablets'), chu goc giu + vang",
      rp == [] and new["text"] == "Give 2 tabIets daily" and "tabIets" in new["low_conf_words"]
      and new["blocks"][0]["words"][2].get("vlm_suggest") == "tablets", f"{rp}")
new, rp = s_rule([[("Bệnh", 96), ("nhân", 96), ("đuợc", 50), ("dùng", 96)]], "Bệnh nhân được dùng", "vi")
check("J luat S KHONG thay dau tieng Viet 'đuợc' (chi goi y 'được'), chu goc vang",
      rp == [] and new["text"] == "Bệnh nhân đuợc dùng" and "đuợc" in new["low_conf_words"], f"{rp}")

# MAJOR-V1: KHONG BAO GIO thay chu CJK, bat ke ngon ngu trang
for lang in ("en", "vi", "fr", "auto", ""):
    new, rp = s_rule([[("Drug", 95), ("name:", 95), ("黄芪甲苷", 45), ("(astragaloside)", 92), ("dose", 95)]],
                     "Drug name: 黄芪皂苷 (astragaloside) dose", lang)
    check(f"J V1 trang lang='{lang}': '黄芪甲苷' KHONG bi thay (VLM '黄芪皂苷'), van vang",
          rp == [] and "黄芪甲苷" in new["text"] and "黄芪甲苷" in new["low_conf_words"], f"{rp}")
new, rp = s_rule([[("患者应每日服用", 50), ("两次", 95)]], "患者应每日服药 两次", "auto")
check("J V1 sach Trung src=auto (chua nhan dien): khong thay", rp == [] and new["text"].startswith("患者应每日服用"), f"{rp}")
new, rp = s_rule([[("Take", 95), ("tabIets", 50), ("daily", 95)]], "Take tablets daily", "auto")
check("J V1 ngon ngu 'auto' (chua nhan dien) -> luat S KHONG thay chu nao (chi vang)", rp == [], f"{rp}")
check("J V1 replace_ok chan CJK/kana/hangul o moi ngon ngu",
      not any(ocr_vlm.replace_ok(a, b, "en") for a, b in (("服用", "服药"), ("ワルファリン", "ワルファリソ"),
                                                          ("환자", "환지"), ("abc", "ab字"))))

# MINOR-4: token co CHU SO khong bao gio bi thay - chi vang
new, rp = s_rule([[("Dose", 95), ("25mg", 55), ("daily", 95)]], "Dose 2.5mg daily", "en")
check("J MINOR-4 lieu '25mg' (VLM '2.5mg') KHONG bi thay, van vang",
      rp == [] and new["text"] == "Dose 25mg daily" and "25mg" in new["low_conf_words"], f"{rp}")
new, rp = s_rule([[("Range", 95), ("0-1:", 50), ("normal", 95)]], "Range 0–1: normal", "en")
check("J MINOR-4 '0-1:' (VLM '0–1:') khong thay (token co so), van vang", rp == [] and "0-1:" in new["low_conf_words"])

# MINOR-3: 'x' dinh lien giua 2 so trong 1 tu -> vang o CA HAI muc
def std_flags(toks):
    ws = [{"text": t, "conf": 95} for t in toks]
    return ocr_vlm.flag_standard([{"words": ws}], "en")


check("J MINOR-3 muc Chuẩn: '5x10^9/L', '2x10', '(3x4)' vang",
      std_flags(["WBC", "5x10^9/L"]) == ["5x10^9/L"] and std_flags(["2x10", "mg"]) == ["2x10"]
      and std_flags(["area", "(3x4)", "cm"]) == ["(3x4)"])
check("J MINOR-3 khong to nham: 'Xa', 'factor X', 'x2', '10x', 'Xylene', 'max'",
      std_flags(["Xa", "inhibitor"]) == [] and std_flags(["factor", "X", "deficiency"]) == []
      and std_flags(["dose", "x2"]) == [] and std_flags(["10x", "magnification"]) == []
      and std_flags(["Xylene", "max"]) == [])
check("J MINOR-3 van giu luat cu: '5 x 10^9/L' (x dung rieng) vang", std_flags(["5", "x", "10^9/L"]) == ["x"])
new, rp = s_rule([[("WBC", 95), ("5x10^9/L", 95)]], "WBC 5×10^9/L", "en")
check("J MINOR-3 muc Kỹ nhất: '5x10^9/L' vang, khong thay (co so)", rp == [] and "5x10^9/L" in new["low_conf_words"])

# ---- vong doi (fake llama-server, tien trinh THAT)
starts = []
_orig_start = ocr_vlm.LlamaServer.start


def _count_start(self, *a, **k):
    starts.append(time.time())
    return _orig_start(self, *a, **k)


ocr_vlm.LlamaServer.start = _count_start


def cache_file(i):
    return os.path.join(TMP, "cache", "lighton1b",
                        hashlib.sha256(ocr_vlm.page_image_png(img_for(i))[0]).hexdigest() + ".json")


os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
# MAJOR-V2: server chet giua stream / stream khong finish_reason / ban doc ngan -> KHONG dung, KHONG cache
for mode, whys, pg in (("die", ("cut", "conn"), 100), ("nostop", ("cut",), 101), ("short", ("short",), 102)):
    os.environ["FAKE_LLAMA_MODE"] = mode
    got.clear()
    ocr_vlm.MANAGER = ocr_vlm.Manager()
    ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
    rr = run_page(pg)
    check(f"J V2 '{mode}' -> giu Chuẩn, cau 'ocr_vlm_page_fail' why={'/'.join(whys)}, KHONG ghi cache, khong bao 'da sua'",
          "ocr_vlm" not in rr and any(k == "ocr_vlm_page_fail" and kw.get("why") in whys for k, kw in got)
          and not any(k in ("ocr_vlm_fixed", "ocr_vlm_flagged") for k, _ in got) and not os.path.exists(cache_file(pg)), f"{got}")
    ocr_vlm.end_job()
os.environ["FAKE_LLAMA_MODE"] = "normal"
# ban ghi cache CU bi cat cut (finish None) -> bo, doc lai
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(None)
run_page(103)
with open(cache_file(103), encoding="utf-8") as f:
    rec = json.load(f)
rec["finish"] = None
rec["vlm_raw"] = rec["vlm_raw"][:80]
with open(cache_file(103), "w", encoding="utf-8") as f:
    json.dump(rec, f)
nb = n_req()
r103 = run_page(103)
with open(cache_file(103), encoding="utf-8") as f:
    rec2 = json.load(f)
check("J V2 cache cu bi cat cut (finish=None) -> bi bo, DOC LAI (1 request), ghi lai ban day du",
      n_req() == nb + 1 and (r103.get("ocr_vlm") or {}).get("cached") is False and rec2.get("finish") == "stop")
ocr_vlm.end_job()

# MAJOR-V5: ngat mach - server chet o MOI trang
os.environ["FAKE_LLAMA_MODE"] = "die"
got.clear()
starts.clear()
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
outs = [run_page(110 + i) for i in range(6)]
keys = [k for k, _ in got]
check("J V5 server chet o moi trang: 6 trang -> nap <= 3 lan, DUNG 1 cau 'ocr_vlm_circuit', 6 trang giu Chuẩn",
      len(starts) <= 3 and keys.count("ocr_vlm_circuit") == 1 and all("ocr_vlm" not in o for o in outs)
      and not live(), f"nap {len(starts)} | {keys}")
os.environ["FAKE_LLAMA_MODE"] = "normal"
ocr_vlm.clear_pause()
r116 = run_page(116)
check("J V5 bam Tiep tuc -> bo doc lan hai bat lai (nap lai, doc duoc)",
      (r116.get("ocr_vlm") or {}).get("model") == "lighton1b" and len(starts) == 4, f"nap {len(starts)}")
ocr_vlm.end_job()
check("J V5 cau 'ocr_vlm_circuit' co trong giao dien vi/en/fr (en/fr khong dau tieng Viet)",
      all(i18n.STRINGS[lg].get("ocr_vlm_circuit") for lg in ("vi", "en", "fr"))
      and all(i18n.STRINGS[lg].get("ocr_vlm_why_cut") and i18n.STRINGS[lg].get("ocr_vlm_why_short")
              for lg in ("vi", "en", "fr"))
      and not any(ch in "ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
                  for lg in ("en", "fr") for k in ("ocr_vlm_circuit", "ocr_vlm_why_cut", "ocr_vlm_why_short")
                  for ch in i18n.STRINGS[lg][k].lower()))
check("J V5 i18n.get(en, ocr_vlm_circuit) dien du tham so",
      "3 pages" in i18n.get("en", "ocr_vlm_circuit", n=3, p="12") and "12" in i18n.get("fr", "ocr_vlm_circuit", n=3, p="12"))

# MAJOR-V4: Dung khi server CHUA tra header (dang xu ly anh)
os.environ["FAKE_LLAMA_MODE"] = "hang"
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(None)
holder = {}
th = threading.Thread(target=lambda: holder.update(r=run_page(120)))
th.start()
threading.Timer(3.0, ocr_vlm.cancel).start()
t0 = time.time()
th.join(30)
dt = time.time() - t0
check("J V4 Dung 3 s sau khi gui (server treo, chua co header) -> tra ve <= 5 s, trang 'ocr_vlm_incomplete', server tat",
      not th.is_alive() and dt <= 5.0 and (holder.get("r") or {}).get("ocr_vlm_incomplete") is True and not live(),
      f"{dt:.1f}s")
ocr_vlm.end_job()
check("J V4 trang bi Dung khong co cache (lan sau doc lai)", not os.path.exists(cache_file(120)))
# Tam dung khi server chua tra header -> cat sau 2 s an han, trang chua xong
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(None)
holder = {}
th = threading.Thread(target=lambda: holder.update(r=run_page(122)))
th.start()
threading.Timer(3.0, ocr_vlm.request_pause).start()
t0 = time.time()
th.join(30)
dt = time.time() - t0
check("J V4 Tam dung 3 s sau khi gui (server treo, chua co header) -> tra ve <= 6,5 s, 'ocr_vlm_incomplete', server tat",
      not th.is_alive() and dt <= 6.5 and (holder.get("r") or {}).get("ocr_vlm_incomplete") is True and not live(),
      f"{dt:.1f}s")
ocr_vlm.clear_pause()
ocr_vlm.end_job()
# het han trang khi server treo: cat ngay khi het han (khong + 30 s timeout socket)
_defs = ocr_vlm.LlamaServer.read_page.__defaults__
ocr_vlm.LlamaServer.read_page.__defaults__ = (None, None, 3, None)
got.clear()
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
t0 = time.time()
r121 = run_page(121)
dt = time.time() - t0
ocr_vlm.LlamaServer.read_page.__defaults__ = _defs
check("J V4 server treo + han trang 3 s -> het han cat sau <= 6 s (truoc: ~33 s), why=timeout, server tat",
      dt <= 6.0 and "ocr_vlm" not in r121 and any(kw.get("why") == "timeout" for k, kw in got) and not live(),
      f"{dt:.1f}s")
ocr_vlm.end_job()
os.environ["FAKE_LLAMA_MODE"] = "normal"

# MAJOR-V3: moc RAM = sau khi nap; dung khi < 0,6 VA tut them >= 0,5, hoac < 0,25
_frb = ocr_vlm.free_ram_bytes
os.environ.pop("SACHDICH_FAKE_FREE_RAM_GB", None)
RAMS = {"pre": 3.35, "post": 0.45}


def _ram():
    srv_ = ocr_vlm.MANAGER.server
    return int((RAMS["post"] if srv_ is not None and srv_.alive() else RAMS["pre"]) * ocr_vlm.GIB)


ocr_vlm.free_ram_bytes = _ram
os.environ["FAKE_LLAMA_MODE"] = "slow"
got.clear()
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
o1 = run_page(130)
o2 = run_page(131)
check("J V3 3,35 GiB truoc nap -> LightOn; sau nap con 0,45 GiB (< 0,6 cu) -> KHONG tu huy, 2 trang doc duoc",
      (o1.get("ocr_vlm") or {}).get("model") == "lighton1b" and (o2.get("ocr_vlm") or {}).get("model") == "lighton1b"
      and "ocr_vlm_lowram_stop" not in [k for k, _ in got], f"{[k for k, _ in got]}")
rl = [w for _t, w, _f in ocr_vlm.MANAGER.ram_log]
check("J V3 ghi RAM trong truoc nap / sau nap / moi trang (+ file ram.log)",
      rl[:3] == ["before_load", "after_load", "page 131"] and rl[3:4] == ["page 132"]
      and os.path.isfile(os.path.join(TMP, "cache", "lighton1b", "ram.log")), f"{rl}")
# tut THAT giua chung (chuong trinh khac an RAM): 0,45 -> 0,2 (< san 0,25) -> dung + cau bao
RAMS["post"] = 0.2
o3 = run_page(132)
check("J V3 RAM tut duoi san 0,25 GiB -> dung bo doc lan hai + 1 cau 'ocr_vlm_lowram_stop', trang Chuẩn",
      "ocr_vlm" not in o3 and [k for k, _ in got].count("ocr_vlm_lowram_stop") == 1 and not live())
ocr_vlm.end_job()
# moc 1,5 GiB sau nap: 0,9 (tut 0,6 nhung >= 0,6) -> chay tiep; 0,55 (< 0,6, tut 0,95) -> dung
RAMS.update(pre=5.0, post=1.5)
got.clear()
ocr_vlm.MANAGER = ocr_vlm.Manager()
ocr_vlm.begin_job(lambda k, kw: got.append((k, kw)))
run_page(133)
RAMS["post"] = 0.9
o4 = run_page(134)
RAMS["post"] = 0.7
holder = {}
th = threading.Thread(target=lambda: holder.update(r=run_page(135)))
th.start()
time.sleep(1.5)
RAMS["post"] = 0.55
t0 = time.time()
th.join(30)
check("J V3 moc 1,5 GiB: 0,9 GiB chay tiep; tut con 0,55 GiB GIUA trang -> cat trong <= 3 s + cau bao",
      (o4.get("ocr_vlm") or {}).get("model") == "lighton1b" and not th.is_alive() and time.time() - t0 <= 3.5
      and "ocr_vlm" not in (holder.get("r") or {"ocr_vlm": 1})
      and [k for k, _ in got].count("ocr_vlm_lowram_stop") == 1, f"{time.time() - t0:.1f}s {[k for k, _ in got]}")
ocr_vlm.end_job()
check("J V3 ram_too_low: luat dung",
      not ocr_vlm.ram_too_low(int(0.45 * ocr_vlm.GIB), int(0.45 * ocr_vlm.GIB))
      and ocr_vlm.ram_too_low(int(0.2 * ocr_vlm.GIB), None)
      and ocr_vlm.ram_too_low(int(0.5 * ocr_vlm.GIB), int(1.2 * ocr_vlm.GIB))
      and not ocr_vlm.ram_too_low(int(0.5 * ocr_vlm.GIB), int(0.8 * ocr_vlm.GIB))
      and not ocr_vlm.ram_too_low(None, None))
ocr_vlm.free_ram_bytes = _frb
os.environ["FAKE_LLAMA_MODE"] = "normal"
os.environ["SACHDICH_FAKE_FREE_RAM_GB"] = "8"
ocr_vlm.LlamaServer.start = _orig_start

# MINOR-8: trang ja/zh/ko khi RapidOCR thieu/hong -> cau bao ro nguyen nhan + cach sua
from app import warn_i18n  # noqa: E402

_tess, _rav = ocr_engine.ocr_tesseract, ocr_engine.rapidocr_available
ocr_engine.ocr_tesseract = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Failed loading language 'jpn'"))
ocr_engine.rapidocr_available = lambda: False
_env_r = os.environ.get("SACHDICH_RAPIDOCR_MODELS")
os.environ["SACHDICH_RAPIDOCR_MODELS"] = os.path.join(TMP, "khong_co_rapidocr")
err = None
try:
    im = Image.new("RGB", (900, 300), "white")
    from PIL import ImageDraw  # noqa: E402

    ImageDraw.Draw(im).rectangle((100, 120, 800, 160), fill="black")
    ocr_engine.ocr_page(im, "ja", dict(config.DEFAULT_SETTINGS, ocr_engine="auto", ocr_read_mode="standard"))
except Exception as e:  # noqa: BLE001
    err = e
finally:
    ocr_engine.ocr_tesseract, ocr_engine.rapidocr_available = _tess, _rav
    if _env_r is None:
        os.environ.pop("SACHDICH_RAPIDOCR_MODELS", None)
    else:
        os.environ["SACHDICH_RAPIDOCR_MODELS"] = _env_r
msg = str(err) if err is not None else ""
en, fr = warn_i18n.for_user(msg, "en"), warn_i18n.for_user(msg, "fr")
check("J MINOR-8 ja + RapidOCR thieu -> OcrModelMissing: cau ro nguyen nhan + cach sua (vi/en/fr), khong ma/duong dan",
      isinstance(err, ocr_engine.OcrModelMissing) and "RapidOCR" in msg and "cài lại" in msg
      and "reinstall" in en and "réinstallez" in fr and TMP not in msg and "E-" not in en,
      f"{type(err).__name__}: {en[:120]}")

ocr_vlm.is_installed = _orig["is_installed"]
ocr_vlm.model_paths = _orig["model_paths"]
ocr_vlm.cache_dir = _orig["cache_dir"]
os.environ.pop("SACHDICH_FAKE_FREE_RAM_GB", None)

# ---------------------------------------------------------------- G: model_store
cat_ids = [p["id"] for p in model_store.catalog()]
ocr_ids = [p["id"] for p in model_store.ocr_catalog()]
check("G goi OCR rieng danh muc dich (Cai dat > Dich offline khong hien goi OCR)",
      ocr_ids == ["ocr_vlm_lighton1b", "ocr_vlm_paddle"] and not set(ocr_ids) & set(cat_ids))
lo = model_store.get("ocr_vlm_lighton1b")
check("G LightOn-1B: 2 file ghim SHA-256 + kich thuoc that (1198178944 + 828905728 byte)",
      lo["size_bytes"] == 1198178944 + 828905728 and lo["status"] == "missing")

SRV_DIR = os.path.join(TMP, "srv")
os.makedirs(os.path.join(SRV_DIR, "a"))
os.makedirs(os.path.join(SRV_DIR, "b"))
blobs = {"t.gguf": os.urandom(300_000), "t.mmproj.gguf": os.urandom(200_000)}
for n, b in blobs.items():
    with open(os.path.join(SRV_DIR, "b", n), "wb") as f:
        f.write(b)
STATE = {"a": "404", "reqs": []}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        STATE["reqs"].append(self.path)
        parts = self.path.strip("/").split("/")
        src, name = parts[0], parts[-1]
        fp = os.path.join(SRV_DIR, src, name)
        if src == "a" and STATE["a"] == "404" or not os.path.isfile(fp):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = open(fp, "rb").read()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}/"
_models_bak = json.loads(json.dumps(ocr_vlm.MODELS))
_url_bak = model_store.MODELS_BASE_URL
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)
try:
    m = ocr_vlm.MODELS["paddle"]
    m["model"] = ("t.gguf", len(blobs["t.gguf"]), hashlib.sha256(blobs["t.gguf"]).hexdigest())
    m["mmproj"] = ("t.mmproj.gguf", len(blobs["t.mmproj.gguf"]), hashlib.sha256(blobs["t.mmproj.gguf"]).hexdigest())
    m["hf_repo"] = "x/y"
    model_store.MODELS_BASE_URL = base + "a/"
    _hb = model_store.ocr_catalog

    def _cat():
        out = _hb()
        for p in out:
            p["hf_base"] = base + "b/"
        return out

    model_store.ocr_catalog = _cat
    config.set_online_only(True) if hasattr(config, "set_online_only") else None
    path = model_store.download("ocr_vlm_paddle")
    st = model_store.get("ocr_vlm_paddle")
    check("G nguon 1 (release models-v1) loi 404 -> tu tai nguon 2 (HF ghim commit), cai xong",
          st["status"] == "installed" and any(r.startswith("/a/") for r in STATE["reqs"])
          and any(r.startswith("/b/") for r in STATE["reqs"]))
    check("G che do chi-dich-online KHONG chan tai mo hinh OCR (OCR khong phai dich)", st["status"] == "installed")
    check("G is_installed('paddle') dung theo model_store", ocr_vlm.is_installed("paddle"))
    mp, pp = ocr_vlm.model_paths("paddle")
    check("G file nam trong thu muc du lieu mo hinh (song qua cap nhat)",
          os.path.isfile(mp) and os.path.isfile(pp) and mp.startswith(model_store.models_root()))
    model_store.delete("ocr_vlm_paddle")
    check("G Xoa -> het goi", model_store.get("ocr_vlm_paddle")["status"] == "missing")
    # SHA sai -> khong cai, khong file do trong thu muc cai
    m["model"] = ("t.gguf", len(blobs["t.gguf"]), "0" * 64)
    err = None
    try:
        model_store.download("ocr_vlm_paddle")
    except Exception as e:  # noqa: BLE001
        err = e
    final = os.path.join(model_store.models_root(), "ocr_vlm_paddle")
    check("G SHA-256 sai -> tu choi, KHONG cai, khong co thu muc cai do dang",
          err is not None and not os.path.exists(final) and model_store.get("ocr_vlm_paddle")["status"] == "missing",
          f"{type(err).__name__}")
finally:
    srv.shutdown()
    ocr_vlm.MODELS.clear()
    ocr_vlm.MODELS.update({k: dict(v, model=tuple(v["model"]), mmproj=tuple(v["mmproj"]))
                           for k, v in _models_bak.items()})
    model_store.MODELS_BASE_URL = _url_bak
    model_store.ocr_catalog = _hb
    if hasattr(config, "set_online_only"):
        config.set_online_only(False)

# ---------------------------------------------------------------- H: config + i18n
check("H mac dinh ocr_read_mode = 'standard'", config.DEFAULT_SETTINGS.get("ocr_read_mode") == "standard")
s = config.load_settings()
s["ocr_read_mode"] = "best"
config.save_settings(s)
check("H luu 'best' -> mo lai van 'best'", config.load_settings().get("ocr_read_mode") == "best")
s["ocr_read_mode"] = "xyz"
config.save_settings(s)
check("H gia tri la -> 'standard'", config.load_settings().get("ocr_read_mode") == "standard")
KEYS = [k for k in i18n.STRINGS["vi"] if k.startswith(("ocr_vlm_", "ocr_mode_", "ocr_model_", "set_sec_ocr",
                                                         "hint_ocr_best", "lbl_ocr_read_mode", "stage_ocr_vlm"))]
check("H du chuoi vi/en/fr cho moi khoa OCRV", len(KEYS) >= 30 and all(
    k in i18n.STRINGS[lg] and i18n.STRINGS[lg][k] for lg in ("en", "fr") for k in KEYS), f"{len(KEYS)} khoa")
check("H chuoi 'Kỹ nhất' dung nguyen van REPORT muc 9",
      i18n.STRINGS["vi"]["ocr_mode_best"] == ("Kỹ nhất — đọc lại cả trang bằng AI, chậm hơn nhiều (~5 phút/trang) "
                                             "nhưng bắt được cả lỗi khó thấy")
      and i18n.STRINGS["vi"]["hint_ocr_best"].startswith("Cần tải mô hình LightOnOCR-3 1B (~1,9 GB) 1 lần"))
# FIXG-S: trang syn_formula (r0) KHONG con lan thay nao ('='->'-', 'x'->'×' bi cam theo
# luat ky hieu toan) -> kiem them tren 1 lan thay that cua luat S ('tabIets' -> 'tablets').
_rh = {"text": "Two tabIets daily", "blocks": [{"text": "Two tabIets daily", "words": [
    {"text": "Two", "conf": 96}, {"text": "tabIets", "conf": 41.5}, {"text": "daily", "conf": 96}]}],
    "low_conf_words": ["tabIets"], "warnings": []}
_nh, _sh = ocr_vlm.merge_into_result(_rh, "Two tablets daily", "en", 60, "S")
_wh = _nh["blocks"][0]["words"][1]
check("H khong bao gio hien do tin cay 100% gia: chu thay giu nguyen conf goc",
      all(w.get("conf") != 100 for b in r0["blocks"] for w in b["words"] if w.get("vlm_replaced_from") is not None)
      and _wh.get("vlm_suggest") == "tablets" and _wh["text"] == "tabIets" and _wh["conf"] == 41.5
      and not _sh["replaced"] and "tabIets" in _nh["low_conf_words"],
      f"{_wh}")

# ---------------------------------------------------------------- I. dong goi llama-server
import subprocess  # noqa: E402
import zipfile  # noqa: E402

FL = os.path.join(ROOT, "scripts", "fetch_llama_server.py")
bad_zip = os.path.join(TMP, "bad.zip")
with zipfile.ZipFile(bad_zip, "w") as z:
    z.writestr("llama-server.exe", b"not the pinned file")
dest_bad = os.path.join(TMP, "llama_bad")
r = subprocess.run([sys.executable, FL, "--zip", bad_zip, "--dest", dest_bad], capture_output=True, text=True)
check("I ZIP llama sai SHA-256 -> exit 1, KHONG tao thu muc llama", r.returncode == 1 and not os.path.exists(dest_bad),
      r.stderr.strip()[-120:])
r = subprocess.run([sys.executable, FL, "--verify", "--dest", os.path.join(TMP, "khong_co")], capture_output=True)
check("I --verify thu muc thieu -> exit 1", r.returncode == 1)
spec = open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read()
check("I spec gom llama/ vao _internal/llama", "_llama_datas" in spec and '"llama")' in spec
      and "+ _llama_datas" in spec)
notices = open(os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), encoding="utf-8").read()
check("I THIRD_PARTY_NOTICES: llama.cpp MIT + LLVM OpenMP + 2 mo hinh Apache-2.0",
      all(x in notices for x in ("llama.cpp", "b12722", "LLVM OpenMP", "LightOnOCR-3 1B", "PaddleOCR-VL 1.6",
                                 ocr_vlm.MODELS["lighton1b"]["hf_commit"], ocr_vlm.MODELS["paddle"]["hf_commit"])))
ocr_vlm.end_job()
a0 = ocr_vlm.job_active()
ocr_vlm.begin_job(None)
a1 = ocr_vlm.job_active()
ocr_vlm.end_job()
check("I job_active() (OCR lai 1 trang ngoai dot tu mo/dong vong doi)", a0 is False and a1 is True
      and ocr_vlm.job_active() is False)

# ---------------------------------------------------------------- J. FIXJ-S2
# J1: conf <= 0 trong decide_tokens (ca 3 luat) -> vang, khong thay.
for _rule in ("standard", "C", "S"):
    for _c0 in (0, 0.0, -1, None, "", "x"):
        _lines = [[("jg", float(_c0) if isinstance(_c0, (int, float)) else 0.0, (0, 0), False)]]
        _d = ocr_vlm.decide_tokens(_lines, "µg" if _rule != "standard" else None, "fr", 60, _rule)
        check(f"J1 decide_tokens {_rule} conf={_c0!r}: 'jg' vang, khong thay", _d[0][4] and _d[0][3] == "jg", f"{_d}")
_rj = {"text": "5 jg/kg", "blocks": [{"text": "5 jg/kg", "words": [{"text": "5", "conf": 96}, {"text": "jg/kg", "conf": 0}]}],
       "low_conf_words": [], "warnings": []}
_nj, _sj = ocr_vlm.merge_into_result(_rj, "5 µg/kg", "fr", 60, "S")
check("J1 merge S: 'jg/kg' conf 0 -> vang, giu chu goc, 0 lan thay",
      _nj["blocks"][0]["words"][1]["text"] == "jg/kg" and not _sj["replaced"] and "jg/kg" in _nj["low_conf_words"])
# J2: chu Hy Lap ASCII hoa (do that Tesseract eng: TNF-a 95.6, y-GT 92.6, B-blocker 89.1)
_GA = ("TNF-a", "IL-1B", "y-GT", "B-blocker", "NF-kB", "IFN-y", "TGF-B1", "HIF-1a", "a-amylase",
       "B-lactam", "a1-antitrypsin", "B2-agonist", "b-HCG", "ß-blocker", "B-bloquants", "(TNF-a),",
       "al-antitrypsin,", "f2-agonist")  # 2 ca cuoi: Tesseract that, Times New Roman
for _t in _GA:
    _ws = [{"text": "of", "conf": 96}, {"text": _t, "conf": 96}]
    _ex = ocr_vlm.flag_standard([{"words": _ws}], "en")
    check(f"J2 Chuẩn '{_t}' conf 96 -> vang (flag_greek)", _t in _ex and _ws[1].get("flag_greek"), f"{_ex}")
    for _rule in ("C", "S"):
        _d = ocr_vlm.decide_tokens([[(_t, 96.0, (0, 0), False)]], _t, "en", 60, _rule)
        check(f"J2 Kỹ nhất {_rule} '{_t}' conf 96 (VLM doc giong) -> vang", _d[0][4] and _d[0][3] == _t)
    _d = ocr_vlm.decide_tokens([[(_t, 40.0, (0, 0), False)]], _t.replace("a", "\u03b1"), "en", 60, "S")
    check(f"J2 Kỹ nhất S '{_t}' conf 40 + VLM khac -> KHONG thay", _d[0][3] == _t and _d[0][4])
check("J2 replace_ok 'TNF-a'<->'TNF-α' / 'B-blocker'->'β-blocker' = False",
      not ocr_vlm.replace_ok("TNF-a", "TNF-\u03b1", "en") and not ocr_vlm.replace_ok("B-blocker", "\u03b2-blocker", "en")
      and not ocr_vlm.replace_ok("y-GT", "\u03b3-GT", "en"))
for _t in ("B-cell", "T-cell", "D-dimer", "L-dopa", "C-reactive", "X-ray", "IL-17B", "IL-6", "IL-18", "PDGF-B", "beta-blocker"):
    _ws = [{"text": _t, "conf": 96}]
    _ex = ocr_vlm.flag_standard([{"words": _ws}], "en")
    check(f"J2 '{_t}' (thuat ngu ASCII that) conf 96 -> KHONG vang", _ex == [] and not _ws[0].get("flag_greek"), f"{_ex}")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
