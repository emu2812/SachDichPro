"""1.6.8 - 3 CHE DO OCR (user 2026-12-04 09:32 + 09:35 "Mặc định là chỉ Lens"): Google Lens / bo doc trong may
(app/ocr_lens.py) - goi HAM THAT, cai dat MAC DINH THAT, KHONG gui gi len Google tu VM (tripwire _isolate chan moi ket
noi ngoai + dem lan hoi DNS toi may chu Lens). Ban thay the test B1 cu (ghep Lens+Tesseract, giu so/Hy Lap cua may).
  P  Phat lai 14 trang GLENS (ket qua Tesseract ghi tren VM + tra loi Lens da ghi): chu cuoi == DUNG chu Lens (0 chu do app
     doi), moi chu bi co deu VANG (low + sticky + _ocr_word_doubt), khoi Tesseract Lens khong doc -> vung giu goc (dem).
  G  Co chi-to-vang: lieu ('5 mg/kg' vs Lens '5 mcg/kg'), Hy Lap, so mu, chu thuong may doc khac voi tin cay >= 60
     (PICLENS-2, 'chân' vs Lens 'chẩn') -> GIU chu Lens + VANG (khong doi chu).
  W  Che do Chi Lens: Lens loi -> CHO (on_wait co thong bao + gio thu lai), co mang lai -> doc tiep, chu = Lens;
     nut Tiep tuc (retry_now) thu ngay; bam Dung -> LensWaitStopped; doi che do tren the -> may (+ bao);
     Lens tra la 2 lan -> chu may + VANG CA TRANG + bao. Tu dong: loi -> may giu nguyen tung byte + lens_pending + bao.
  M  Doi settings cu: ocr_lens True -> Chi Lens, False -> Chi may, khong co -> Chi Lens; gia tri da chon giu nguyen.

  R  Phat lai 14 trang GLENS (ket qua app ghi tren VM + tra loi Lens da ghi 02/12): moi chu bi doi /
     them / giu-vi-bao-ve deu VANG (co trong low_conf_words + low_sticky, _ocr_word_doubt = True),
     khong mat dong nao cua Tesseract, so dong khop >= 90 %.
  G  Bao ve: so / lieu ('5 mg/kg'->'5 mcg/kg'), Hy Lap ('IL-1β'->'IL-1ẞ'), so mu ('10⁴'->'104') ->
     GIU chu app doc + vang. Tu thuong khac -> lay chu Lens + vang.
  L  Dong chi Lens doc duoc -> chen dung cho (sau dong o tren), VANG ca dong; so trang o mep -> bo.
  F  Lens bi chan / qua gio / mat mang / tra trong / tra la / ghep loi: ket qua Tesseract GIU NGUYEN
     tung byte + thong bao vi/en/fr; moi loai 3 lan; 3 loi lien tiep -> tam nghi (khong gui them).
  N  Ham fetch THAT duoi tripwire: thu vien chi cham toi DNS (bi chan) -> 'network' -> fallback.
  O  KHONG gui: tat thiet lap / che do (3) (ca dict cu cua luong OCR) / cai dat khong doc duoc / che do
     la / anh chup man hinh (quick OCR) -> 0 lan goi, 0 DNS. Mac dinh that (load_settings) -> CO dung.
     Doi chung am: bo cong kiem tra -> test phat hien goi (chung minh test bat duoc loi).
  K  page_key: cung trang OCR 2 lan (khung xem + xuat) -> chi 1 lan gui.
  H  Hook trong ocr_engine.ocr_page THAT (Tesseract that, 1 anh nho): mac dinh -> goi Lens 1 lan;
     che do (3) -> 0 lan; Lens loi -> trang van co chu.

Chay:  OMP_THREAD_LIMIT=1 python tests/test_lens_reader.py   -> "PASSED n/m"
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC

_HOME = os.path.expanduser("~")  # truoc _isolate (no doi HOME sang thu muc tam)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # bo test NAY thu Lens that (tripwire van chan mang)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import copy  # noqa: E402
import json  # noqa: E402
import socket  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config  # noqa: E402
from app import ocr_lens as L  # noqa: E402
from app.pdf_translate import _ocr_word_doubt  # noqa: E402
from app.warn_i18n import TEMPLATES  # noqa: E402

GL = _PP.glens()
RES = []


def check(name, cond, info=""):
    RES.append((name, bool(cond)))
    print(("OK   " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


# ---------------------------------------------------------------- dem DNS toi may chu Lens
DNS = {"lens": 0}
_gai = socket.getaddrinfo


def _count_gai(host, *a, **k):
    if isinstance(host, (str, bytes)) and "googleapis" in (host.decode() if isinstance(host, bytes) else host):
        DNS["lens"] += 1
    return _gai(host, *a, **k)


socket.getaddrinfo = _count_gai


def real_defaults():
    s = config.load_settings()  # thu muc du lieu tam cua _isolate -> mac dinh that
    return s


class Fetch:
    def __init__(self, reply=None, exc=None):
        self.n, self.reply, self.exc = 0, reply, exc

    def __call__(self, img, lang):
        self.n += 1
        if self.exc is not None:
            raise self.exc
        return copy.deepcopy(self.reply)


def mk_reply(lines, W, H):
    """lines: [(text, (x0,y0,x1,y1))] px -> dict 'detailed' nhu chrome-lens-py (moi chu 1 khung)."""
    blocks = []
    for text, (x0, y0, x1, y1) in lines:
        toks = text.split()
        n = sum(len(t) + 1 for t in toks)
        x, words = x0, []
        for t in toks:
            w = (x1 - x0) * len(t) / n
            words.append({"text": t, "separator": " ", "geometry": {"center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / H,
                                                                   "width": w / W, "height": (y1 - y0) / H, "angle_deg": 0.0}})
            x += w + (x1 - x0) / n
        blocks.append({"text": text, "lines": [{"text": text, "words": words}]})
    return {"detailed_blocks": blocks, "image_size": [W, H]}


def mk_res(lines):
    blocks = []
    for text, bb in lines:
        blocks.append({"text": text, "bbox": bb, "conf": 90, "words": [{"text": t, "conf": 91.0} for t in text.split()]})
    return {"blocks": blocks, "text": "\n".join(t for t, _ in lines), "low_conf_words": [], "low_sticky": [], "warnings": [],
            "prep": {"steps": []}}


def all_flagged(res, st):
    low, sticky = set(res["low_conf_words"]), set(res["low_sticky"])
    bad = []
    for b in res["blocks"]:
        for w in b.get("words") or []:
            if w.get("flag_lens") or w.get("lens_from") is not None:
                if not (w["text"] in low and w["text"] in sticky and _ocr_word_doubt(w, w["text"], w["conf"]) and w["conf"] <= 40):
                    bad.append(w["text"])
    return bad


ON = {"ocr_lens": True, "translate_mode": "online_only", "online_only": True, "offline_only": False}


def run(img, res, settings, fetcher):
    L.reset_state()
    L.MIN_GAP_S = 0.0
    return L.apply_lens(img, res, "vi", settings, fetcher=fetcher)



ON = {"ocr_lens": True, "ocr_reader": "lens_only", "translate_mode": "online_only", "online_only": True, "offline_only": False}
AUTO = dict(ON, ocr_reader="auto")


def run(img, res, settings, fetcher):
    L.reset_state()
    L.MIN_GAP_S = 0.0
    return L.apply_lens(img, res, "vi", settings, fetcher=fetcher)


def words_of(out):
    return [w["text"] for b in out["blocks"] for w in (b.get("words") or [])]


def flagged_ok(out):
    """Moi chu co co (flag_lens) deu VANG o muc file: low + sticky + _ocr_word_doubt."""
    low, sticky = set(out["low_conf_words"]), set(out["low_sticky"])
    bad = []
    for b in out["blocks"]:
        for w in b.get("words") or []:
            if w.get("flag_lens") and not (w["text"] in low and w["text"] in sticky and _ocr_word_doubt(w, w["text"], w["conf"])):
                bad.append(w["text"])
    return bad


# ================================================================ P: phat lai 14 trang GLENS (Chi Lens)
def test_replay():
    pages = [f"G2_p{i:02d}" for i in range(1, 11)] + [f"G5_p{i:02d}" for i in range(1, 5)]
    tot = {"changed": 0, "bad": 0, "flag": 0, "kept": 0, "lw": 0, "pn": 0}
    for pg in pages:
        grp, n = pg.split("_p")
        d = json.load(open(os.path.join(GL, "vmocr", grp.lower(), f"final_{grp.lower()}_p{int(n)}.json"), encoding="utf-8"))
        blocks = [{"text": b["text"], "bbox": tuple(b["bbox"]), "words": [{"text": w[0], "conf": w[1] if w[1] is not None else -1}
                                                                         for w in b["words"]]} for b in d["blocks"]]
        res = {"blocks": blocks, "text": d["text"], "low_conf_words": list(d["low_conf_list"]), "low_sticky": [], "warnings": [],
               "prep": {"steps": []}}
        lens = json.load(open(os.path.join(GL, "lens", f"{pg}.json"), encoding="utf-8"))
        W, H = Image.open(os.path.join(GL, "pages", f"{pg}.jpg")).size
        W, H = round(W * d["dpi"] / 300), round(H * d["dpi"] / 300)
        out = run(Image.new("L", (W, H), 255), res, ON, Fetch(reply=lens))
        st = out.get("lens") or {}
        if not st.get("used"):
            check(f"P {pg} Lens dung duoc", False, str(st))
            continue
        raw = L.lens_words_of(lens, W, H)
        fin = words_of(out)
        # 0 chu do app doi: cung bo chu (thu tu doc co the khac do sap dong) - chi so trang o mep bi bo duoc phep
        from collections import Counter
        diff = (Counter(raw) - Counter(fin)) + (Counter(fin) - Counter(raw))
        n_ch = sum(diff.values()) - st.get("page_numbers_dropped", 0)
        if n_ch:
            print("   changed", pg, list(diff.items())[:8])
        tot["changed"] += n_ch
        tot["bad"] += len(flagged_ok(out))
        tot["flag"] += st["flagged"]
        tot["kept"] += st["lens_missed_kept"]
        tot["lw"] += st["lens_words"]
        tot["pn"] += st.get("page_numbers_dropped", 0)
        check(f"P {pg}: chu cuoi = chu Lens, ocr_by=lens", n_ch == 0 and out.get("ocr_by") == "lens", n_ch)
    check("P 14 trang: 0 chu do app doi so voi Lens tho", tot["changed"] == 0, tot["changed"])
    check("P 14 trang: moi chu bi co deu VANG o muc file", tot["bad"] == 0, tot["bad"])
    check("P co chi-to-vang co chay (co chu vang)", tot["flag"] > 0, tot["flag"])
    print(f"   P: {tot['lw']} chu Lens, {tot['flag']} chu vang, {tot['kept']} vung Lens khong doc (giu goc + vang), "
          f"{tot['pn']} so trang o mep bo")


# ================================================================ G / L: co chi-to-vang
def test_guards_and_lines():
    W, H = 2000, 1000
    tl = [("Liều 5 mg/kg mỗi ngày", (100, 100, 1500, 150)), ("cytokin IL-1β tăng cao", (100, 200, 1500, 250)),
          ("mật độ 10⁴ tế bào", (100, 300, 1500, 350)), ("bệnh nhân chân đoán sớm", (100, 400, 1500, 450))]
    ll = [("Liều 5 mcg/kg mỗi ngày", (100, 100, 1500, 150)), ("cytokin IL-1ẞ tăng cao", (100, 200, 1500, 250)),
          ("mật độ 104 tế bào", (100, 300, 1500, 350)), ("bệnh nhân chẩn đoán sớm", (100, 400, 1500, 450)),
          ("Hình 3. Cấu trúc kháng thể", (100, 600, 1200, 650)), ("17", (980, 960, 1020, 990))]
    out = run(Image.new("L", (W, H), 255), mk_res(tl), ON, Fetch(reply=mk_reply(ll, W, H)))
    t = [b["text"] for b in out["blocks"]]
    low = set(out["low_conf_words"])
    check("G lieu: GIU chu Lens '5 mcg/kg' + VANG (khong doi lai thanh chu may)", "mcg/kg" in t[0] and "mcg/kg" in low, (t[0], low))
    check("G Hy Lap: GIU chu Lens 'IL-1ẞ' + VANG", "IL-1ẞ" in t[1] and "IL-1ẞ" in low, t[1])
    check("G so mu: GIU chu Lens '104' + VANG", "104" in t[2] and "104" in low, t[2])
    check("G tu thuong: GIU chu Lens 'chẩn' + VANG (PICLENS-2: may doc 'chân' tin cay >= 60 -> chi danh dau)",
          "chẩn" in t[3] and "chẩn" in low, (t[3], low))
    check("G moi chu co co deu VANG o muc file", flagged_ok(out) == [])
    check("G khong con chu nao cua may trong trang", not any(x in " ".join(t) for x in ("mg/kg ", "IL-1β", "10⁴", "chân")), t)
    lo = [b for b in out["blocks"] if b.get("lens_only")]
    check("L dong chi Lens doc duoc duoc chen (so trang '17' o mep bi bo)", len(lo) == 1 and "Hình 3" in lo[0]["text"], [b["text"] for b in lo])
    check("L dong chen nam SAU dong o tren no", out["blocks"].index(lo[0]) == 4 if lo else False)
    check("G thong bao vi co so chu vang", any("Google Lens" in w and "4" in w for w in out["warnings"]), out["warnings"])
    # doi chung am: bo co -> bo kiem phat hien
    bad = copy.deepcopy(out)
    for b in bad["blocks"]:
        for w in b["words"]:
            if w.get("flag_lens"):
                bad["low_conf_words"].remove(w["text"])
    check("G doi chung am: bo vang -> flagged_ok bat duoc", len(flagged_ok(bad)) == 4, flagged_ok(bad))
    # khoi Tesseract chu that ma Lens khong doc -> giu goc + vang (khong mat lang le); rac -> bo
    tl2 = [("bệnh nhân chân đoán sớm", (100, 100, 1500, 150)), ("Bảng 2 liều dùng thuốc", (100, 500, 1500, 550)),
           ("~ ' ,", (100, 800, 200, 830))]
    r2 = mk_res(tl2)
    r2["blocks"][2]["words"] = [{"text": x, "conf": 20.0} for x in ("~", "'", ",")]
    out2 = run(Image.new("L", (W, H), 255), r2, ON, Fetch(reply=mk_reply([tl2[0]], W, H)))
    fr = [x for x in out2.get("failed_regions") or [] if isinstance(x, dict) and x.get("reason") == "lens_missed"]
    check("L khoi chu that Lens khong doc -> 1 vung giu goc + bao; rac bo; khong dung chu may",
          len(fr) == 1 and "Bảng" not in out2["text"] and any("Google Lens" in w for w in out2["warnings"]), (fr, out2["text"]))


# ================================================================ W: che do khi Lens loi
class Seq:
    """Tra loi lan luot: phan tu la Exception -> raise, dict -> tra."""

    def __init__(self, items):
        self.items, self.n = list(items), 0

    def __call__(self, img, lang):
        x = self.items[min(self.n, len(self.items) - 1)]
        self.n += 1
        if isinstance(x, Exception):
            raise x
        return copy.deepcopy(x)


def _fast_waits():
    L.WAIT_GAP_S = {k: 0.3 for k in L.WAIT_GAP_S}
    L.WAIT_TICK_S = 0.02


def test_wait_modes():
    import threading
    import time as _t

    W, H = 2000, 1000
    tl = [("bệnh nhân chân đoán sớm", (100, 400, 1500, 450))]
    good = mk_reply([("bệnh nhân chẩn đoán sớm", (100, 400, 1500, 450))], W, H)
    saved = (dict(L.WAIT_GAP_S), L.WAIT_TICK_S)
    _fast_waits()
    ev = {"wait": [], "ok": []}
    stop = {"v": False}
    L.set_wait_hooks(should_stop=lambda: stop["v"], on_wait=lambda i: ev["wait"].append(i), on_ok=lambda i: ev["ok"].append(i))
    try:
        # W1 mat mang 2 lan roi co mang -> cho, doc tiep bang Lens
        for why in ("network", "blocked", "timeout"):
            ev["wait"].clear(); ev["ok"].clear()
            f = Seq([L.LensUnavailable(why, "x"), L.LensUnavailable(why, "x"), good])
            out = run(Image.new("L", (W, H), 255), mk_res(tl), ON, f)
            msg = (ev["wait"][0] or {}).get("message", "") if ev["wait"] else ""
            check(f"W Chi Lens + {why}: CHO roi doc tiep bang Lens (3 lan gui, chu Lens, ocr_by=lens)",
                  f.n == 3 and "chẩn" in out["text"] and out.get("ocr_by") == "lens", (f.n, out["text"], out.get("lens")))
            check(f"W {why}: the cho co thong bao ro + gio thu lai + het cho bao 'lens_ok'",
                  "Google Lens" in msg and "CHỜ" in msg and ev["wait"][0].get("clock") and ev["ok"] and ev["ok"][-1]["why"] == "lens_ok",
                  (msg, ev))
            check(f"W {why}: KHONG dung chu may (khong 'chân')", "chân" not in out["text"])
        # W2 nut Tiep tuc: cho dai (600 s) nhung retry_now -> thu ngay
        L.WAIT_GAP_S["blocked"] = 600.0
        f = Seq([L.LensUnavailable("blocked", "x"), good])
        th = threading.Timer(0.3, L.retry_now)
        th.start()
        t0 = _t.time()
        out = run(Image.new("L", (W, H), 255), mk_res(tl), ON, f)
        check("W nut 'Tiếp tục' (retry_now) -> thu Lens ngay (khong doi 600 s)", _t.time() - t0 < 10 and f.n == 2 and "chẩn" in out["text"],
              _t.time() - t0)
        # W3 bam Dung trong luc cho -> LensWaitStopped (la OnlineWaitStopped -> GUI xu ly nhu tam dung)
        from app.online_policy import OnlineWaitStopped

        f = Seq([L.LensUnavailable("blocked", "x")])
        threading.Timer(0.3, lambda: stop.__setitem__("v", True)).start()
        res = mk_res(tl)
        before = copy.deepcopy(res)
        try:
            run(Image.new("L", (W, H), 255), res, ON, f)
            got = None
        except L.LensWaitStopped as e:
            got = e
        stop["v"] = False
        check("W bam Dung khi cho -> LensWaitStopped (lop con OnlineWaitStopped), trang chua bi doi",
              got is not None and isinstance(got, OnlineWaitStopped) and res == before, got)
        # W4 doi che do tren the cho -> Chi may: doc may + bao; -> Tu dong: may + lens_pending
        for to, pend in (("machine", False), ("auto", True)):
            s = dict(ON)
            f = Seq([L.LensUnavailable("blocked", "x")])
            threading.Timer(0.3, lambda s=s, to=to: config.apply_ocr_reader(s, to, live=True)).start()
            res = mk_res(tl)
            before = copy.deepcopy(res["blocks"])
            out = run(Image.new("L", (W, H), 255), res, s, f)
            check(f"W doi sang '{to}' tren the cho -> chu may giu nguyen + bao doi che do, lens_pending={pend}",
                  out["blocks"] == before and out.get("ocr_by") == "machine" and bool(out.get("lens_pending")) == pend
                  and any("Google Lens" in w for w in out["warnings"]) and f.n == 1, (out.get("lens"), out.get("warnings")))
            config.apply_ocr_reader(dict(ON), "lens_only", live=True)
        config._OCR_READER_LIVE[0] = None
        # W5 Lens tra la 2 lan -> chu may + VANG CA TRANG + bao (khong cho mai)
        L.WAIT_GAP_S = {k: 0.3 for k in L.WAIT_GAP_S}
        f = Seq(["<html>captcha</html>"])
        res = mk_res(tl)
        out = run(Image.new("L", (W, H), 255), res, ON, f)
        allw = words_of(out)
        check("W Lens tra la 2 lan -> chu may + VANG CA TRANG + bao",
              f.n == 2 and out.get("ocr_by") == "machine" and set(allw) <= set(out["low_conf_words"]) and out.get("lens_failed_yellow") == len(allw)
              and any("Google Lens" in w for w in out["warnings"]), (f.n, out.get("lens_failed_yellow"), out["low_conf_words"]))
        # W6 Tu dong: moi loai loi -> may giu nguyen tung byte + lens_pending + bao, KHONG cho
        for name, f in [("blocked", Seq([L.LensUnavailable("blocked", "429")])), ("network", Seq([L.LensUnavailable("network", "dns")])),
                        ("timeout", Seq([L.LensUnavailable("timeout", "30 s")])), ("crash", Seq([RuntimeError("boom")]))]:
            ev["wait"].clear()
            res = mk_res(tl)
            before = copy.deepcopy({k2: res[k2] for k2 in ("blocks", "text", "low_conf_words", "low_sticky")})
            out = run(Image.new("L", (W, H), 255), res, AUTO, f)
            after = {k2: out[k2] for k2 in ("blocks", "text", "low_conf_words", "low_sticky")}
            check(f"W Tu dong + {name}: may giu nguyen tung byte, lens_pending, bao, khong cho",
                  after == before and out.get("lens_pending") and not ev["wait"] and f.n == 1
                  and any("Google Lens" in w for w in out["warnings"]), (out.get("lens"), out.get("warnings")))
        # W7 Tu dong: 3 loi lien tiep -> tam nghi (khong gui them)
        L.reset_state(); L.MIN_GAP_S = 0.0
        f = Seq([L.LensUnavailable("blocked", "429")])
        for _ in range(4):
            L.apply_lens(Image.new("L", (W, H), 255), mk_res(tl), "vi", AUTO, fetcher=f)
        check("W Tu dong: 3 loi lien tiep -> tam nghi, khong gui them", f.n == 3, f.n)
        # W8 khung Lens khong khop trang (Tu dong) -> giu may
        res = mk_res([(f"dòng số {i} có chữ thật dài", (100, 50 * i, 1500, 50 * i + 40)) for i in range(1, 15)])
        before = copy.deepcopy(res["blocks"])
        far = mk_reply([(f"chữ khác {i} ở chỗ khác hẳn", (100, 900 + i, 1500, 920 + i)) for i in range(14)], W, 4000)
        out = run(Image.new("L", (W, H), 255), res, AUTO, Seq([far]))
        check("W khung Lens khong khop trang (Tu dong) -> khong ghep gi (giu may)", out["blocks"] == before and out.get("ocr_by") == "machine")
    finally:
        L.WAIT_GAP_S, L.WAIT_TICK_S = saved
        L.set_wait_hooks()
        config._OCR_READER_LIVE[0] = None
    for k in [k for k in TEMPLATES if k.startswith("ocr_lens_")]:
        check(f"W chuoi {k} du vi/en/fr", all(TEMPLATES[k].get(x) for x in ("vi", "en", "fr")))


# ================================================================ M: doi settings cu
def test_migration():
    import json as _j

    cases = [({"translate_mode": "online_only", "ocr_lens": True}, "lens_only", True),
             ({"translate_mode": "online_only", "ocr_lens": False}, "machine", False),
             ({"translate_mode": "online_only"}, "lens_only", True),
             ({"translate_mode": "online_only", "ocr_lens": True, "ocr_reader": "auto"}, "auto", True),
             ({"translate_mode": "online_only", "ocr_lens": False, "ocr_reader": "machine"}, "machine", False),
             ({"translate_mode": "online_only", "ocr_reader": "rac"}, "lens_only", True)]
    path = config.SETTINGS_PATH
    for data, want, lens in cases:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            _j.dump(data, f)
        s = config.load_settings()
        check(f"M {data} -> {want}", config.ocr_reader_of(s) == want and s.get("ocr_lens") is lens and s.get("ocr_reader") == want,
              (s.get("ocr_reader"), s.get("ocr_lens")))
    os.remove(path)
    s = config.load_settings()
    check("M cai moi (khong co file) -> Chi Lens", config.ocr_reader_of(s) == "lens_only" and s.get("ocr_lens") is True)
    config.apply_ocr_reader(s, "auto")
    config.save_settings(s)
    s2 = config.load_settings()
    check("M luu 'auto' -> doc lai 'auto' (khoa ocr_lens=True)", s2.get("ocr_reader") == "auto" and s2.get("ocr_lens") is True)
    config.apply_ocr_reader(s2, "machine")
    config.save_settings(s2)
    s3 = config.load_settings()
    check("M luu 'machine' -> ocr_lens=False", s3.get("ocr_reader") == "machine" and s3.get("ocr_lens") is False)
    os.remove(path)


# ================================================================ N: fetch that duoi tripwire
def test_real_fetch_blocked():
    DNS["lens"] = 0
    try:
        L.fetch(Image.new("RGB", (400, 300), "white"), "vi", timeout=5)
        why = "sent?!"
    except L.LensUnavailable as e:
        why = e.why
    check("N fetch THAT: bi tripwire chan o DNS -> 'network' (khong co ket noi nao ra ngoai)", why == "network", why)
    check("N fetch THAT: dung 1 lan hoi DNS toi may chu Lens (tripwire dem duoc)", DNS["lens"] >= 1, DNS)


# ================================================================ O: khong gui
def test_no_send():
    W, H = 800, 400
    tl = [("bệnh nhân chân đoán sớm", (100, 100, 700, 150))]
    rep = mk_reply([("bệnh nhân chẩn đoán sớm", (100, 100, 700, 150))], W, H)
    d = real_defaults()
    check("O mac dinh that: Chi Lens (ocr_reader=lens_only, ocr_lens=True), che do dich (1)",
          d.get("ocr_lens") is True and config.ocr_reader_of(d) == "lens_only" and config.translate_mode_of(d) == "online_only")
    f = Fetch(reply=rep)
    run(Image.new("L", (W, H), 255), mk_res(tl), d, f)
    check("O mac dinh that -> Lens CO duoc goi", f.n == 1, f.n)
    cases = []
    s = dict(d); s["ocr_lens"] = False
    cases.append(("tat thiet lap", s))
    s = dict(d); config.apply_ocr_reader(s, "machine")
    cases.append(("che do OCR Chi may", s))
    s = dict(d); s["ocr_reader"] = "lens_only"; s["ocr_lens"] = False
    cases.append(("ocr_reader lens_only nhung ocr_lens False (dong an toan)", s))
    s = dict(d); config.apply_translate_mode(s, "offline_only")
    cases.append(("che do (3)", s))
    s = dict(d); config.apply_translate_mode(s, "online_ask_offline")
    s2 = dict(s); s2["_settings_unreadable"] = True
    cases.append(("cai dat khong doc duoc", s2))
    s3 = dict(d); s3["online_only"] = False; s3["offline_only"] = True; s3["translate_mode"] = "offline_only"
    cases.append(("dict co khoa (3)", s3))
    s4 = dict(d); s4.pop("ocr_lens", None)
    cases.append(("dict thieu khoa ocr_lens (vd self-test/script cu)", s4))
    for name, s in cases:
        DNS["lens"] = 0
        f = Fetch(reply=rep)
        config.apply_translate_mode(dict(d), "online_only")  # ban trong bo nho = (1)
        run(Image.new("L", (W, H), 255), mk_res(tl), s, f)
        check(f"O {name}: 0 lan gui, 0 DNS", f.n == 0 and DNS["lens"] == 0, (f.n, DNS))
    # doi sang (3) GIUA DOT: dict cua luong OCR la ban sao cu (van (1)) -> ban trong bo nho chan
    live = dict(d)
    job_copy = dict(live)
    config.apply_translate_mode(live, "offline_only")
    f = Fetch(reply=rep)
    run(Image.new("L", (W, H), 255), mk_res(tl), job_copy, f)
    check("O doi (3) giua dot (dict luong OCR cu = (1)) -> 0 lan gui", f.n == 0, f.n)
    config.apply_translate_mode(live, "online_only")
    f = Fetch(reply=rep)
    run(Image.new("L", (W, H), 255), mk_res(tl), job_copy, f)
    check("O doi lai (1) -> Lens dung lai", f.n == 1, f.n)
    # doi chung am: bo cong kiem tra -> bo dem PHAI thay goi o che do (3)
    s = dict(d); config.apply_translate_mode(s, "offline_only")
    orig = L.lens_allowed
    L.lens_allowed = lambda _s: (True, "")
    try:
        f = Fetch(reply=rep)
        run(Image.new("L", (W, H), 255), mk_res(tl), s, f)
    finally:
        L.lens_allowed = orig
        config.apply_translate_mode(dict(d), "online_only")
    check("O doi chung am: bo cong -> test THAY 1 lan gui (bo dem nhay)", f.n == 1, f.n)
    # N7a (user 2026-12-09 05:46 "Quét nhanh dùng Lens như mặc định"): Quet nhanh theo CHE DO OCR cua app, KHONG ep
    # ocr_lens=False nua (truoc day: luon doc may). Hanh vi that: tests/test_v1682_laneD_gui.py N7a.
    src = open(os.path.join(os.path.dirname(L.__file__), "gui.py"), encoding="utf-8").read()
    i = src.index("def _quick_ocr_image")
    check("O quick OCR theo che do OCR cua app (khong ep ocr_lens=False)", 'opts["ocr_lens"] = False' not in src[i:i + 1500])


# ================================================================ K: dung lai theo trang
def test_page_key(tmp):
    W, H = 800, 400
    p = os.path.join(tmp, "book.pdf")
    open(p, "wb").write(b"%PDF-1.4 test")
    rep = mk_reply([("bệnh nhân chẩn đoán sớm", (100, 100, 700, 150))], W, H)
    L.reset_state(); L.MIN_GAP_S = 0.0
    f = Fetch(reply=rep)
    with L.page_key((p, 3)):
        L.apply_lens(Image.new("L", (W, H), 255), mk_res([("bệnh nhân chân đoán sớm", (100, 100, 700, 150))]), "vi", ON, fetcher=f)
    with L.page_key((p, 3)):
        o2 = L.apply_lens(Image.new("L", (W * 2, H * 2), 255),
                          mk_res([("bệnh nhân chân đoán sớm", (200, 200, 1400, 300))]), "vi", ON, fetcher=f)
    check("K cung trang (dpi khac) -> 1 lan gui, lan 2 dung lai", f.n == 1 and o2["lens"].get("cached"), f.n)
    check("K lan dung lai van ra dung chu Lens (toa do chuan hoa)", "chẩn" in o2["blocks"][0]["text"] and o2.get("ocr_by") == "lens")
    with L.page_key((p, 4)):
        L.apply_lens(Image.new("L", (W, H), 255), mk_res([("bệnh nhân chân đoán sớm", (100, 100, 700, 150))]), "vi", ON, fetcher=f)
    check("K trang khac -> gui moi", f.n == 2, f.n)


# ================================================================ H: hook trong ocr_page that
def test_hook():
    from app import ocr_engine as E

    tess = _PP.tesseract()
    if not os.path.exists(tess):
        check("H can Tesseract (TESS_CMD)", False, tess)
        return
    img = Image.new("RGB", (1700, 500), "white")
    dr = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(_PP.font("DejaVuSans.ttf"), 44)
    except OSError:
        font = ImageFont.load_default()
    dr.text((80, 100), "Bệnh nhân được chẩn đoán sớm", fill="black", font=font)
    dr.text((80, 250), "và điều trị kháng sinh", fill="black", font=font)
    d = real_defaults()
    d["src_lang"] = "vi"
    calls = []
    real = L.fetch

    def fake(im, lang, timeout=L.LENS_TIMEOUT_S):
        calls.append(im.size)
        return mk_reply([("Bệnh nhân được chẩn đoán sớm", (80, 100, 900, 150)), ("và điều trị kháng sinh", (80, 250, 700, 300))],
                        im.size[0], im.size[1])

    L.fetch = fake
    try:
        L.reset_state(); L.MIN_GAP_S = 0.0
        r1 = E.ocr_page(img, "vi", d, tess)
        check("H ocr_page that (mac dinh) -> Lens goi 1 lan", len(calls) == 1 and r1.get("lens", {}).get("used"), (calls, r1.get("lens")))
        s3 = dict(d); config.apply_translate_mode(s3, "offline_only")
        calls.clear()
        r2 = E.ocr_page(img, "vi", s3, tess)
        check("H ocr_page o che do (3) -> 0 lan goi Lens", calls == [] and (r2.get("lens") or {}).get("why") == "offline_mode", r2.get("lens"))
        config.apply_translate_mode(dict(d), "online_only")

        def boom(im, lang, timeout=0):
            raise L.LensUnavailable("blocked", "429")

        L.fetch = boom
        L.reset_state()
        da = dict(d); config.apply_ocr_reader(da, "auto")
        r3 = E.ocr_page(img, "vi", da, tess)
        check("H Tu dong + Lens bi chan -> trang co chu may + thong bao + lens_pending",
              "sinh" in r3["text"] and any("Google Lens" in w for w in r3["warnings"]) and r3.get("lens_pending"), r3["text"][:80])
        check("H ocr_page Chi Lens dung chu Lens: r1 chu = chu Lens, ocr_by=lens",
              r1.get("ocr_by") == "lens" and "chẩn" in r1["text"], r1["text"][:80])
        # Chi Lens + bi chan + bam Dung -> LensWaitStopped di XUYEN ocr_page (khong nuot thanh trang may)
        L.reset_state()
        L.set_wait_hooks(should_stop=lambda: True)
        try:
            E.ocr_page(img, "vi", d, tess)
            got = "khong raise"
        except L.LensWaitStopped:
            got = "LensWaitStopped"
        finally:
            L.set_wait_hooks()
        check("H Chi Lens bi chan + Dung -> LensWaitStopped xuyen ocr_page", got == "LensWaitStopped", got)
    finally:
        L.fetch = real
        config.apply_translate_mode(dict(d), "online_only")


# ================================================================ S: Cai dat (GUI that, xvfb)
def test_settings_gui():
    import tkinter as tk

    from app import gui as _gui

    import json as _json

    _sp = os.path.join(os.path.dirname(config.SETTINGS_PATH) if hasattr(config, "SETTINGS_PATH") else "", "settings.json")
    try:
        os.makedirs(os.path.dirname(_sp), exist_ok=True)
        with open(_sp, "w", encoding="utf-8") as f:  # nhu test_i18n: file kieu 1.6.7 -> khong hop thoai nang cap
            _json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
    except Exception:  # noqa: BLE001
        pass
    try:
        app = _gui.App()
    except tk.TclError as e:
        check("S can man hinh (xvfb-run -a)", False, e)
        return
    try:
        app.update()
        v = getattr(app, "ocr_reader_set_var", None)
        check("S Cai dat > OCR co 3 lua chon, mac dinh 'Chi Lens'", v is not None and v.get() == "lens_only", v and v.get())

        def _find(w, txt, cls="TRadiobutton"):
            for c in w.winfo_children():
                try:
                    if c.winfo_class() == cls and c.cget("text") == txt:
                        return c
                except tk.TclError:
                    pass
                r = _find(c, txt, cls)
                if r is not None:
                    return r
            return None

        from tkinter import messagebox as _mb

        _mb.showinfo = lambda *a, **k: None  # hop "Da luu" chan luong test
        rbs = [_find(app, app.t("ocr_reader_" + m)) for m in config.OCR_READERS]
        check("S 3 nut chon co chu dung (vi) + dong giai thich", all(rbs) and "Google Lens" in app.t("hint_ocr_reader"))
        for m, lens in (("machine", False), ("auto", True), ("lens_only", True)):
            v.set(m)
            app._save_settings()
            s2 = config.load_settings()
            check(f"S chon '{m}' + Luu -> settings.json ocr_reader={m}, ocr_lens={lens}; menu nhanh theo",
                  s2.get("ocr_reader") == m and s2.get("ocr_lens") is lens and app._ocr_reader_var.get() == m
                  and config.ocr_reader_of(app.settings) == m, (s2.get("ocr_reader"), s2.get("ocr_lens")))
        # menu nhanh canh "Chế độ: …"
        labels = []
        mn = app._mode_menu
        for k in range(mn.index("end") + 1):
            try:
                labels.append(mn.entrycget(k, "label"))
            except tk.TclError:
                labels.append(None)  # vach ngan
        check("S menu nhanh co 3 che do OCR", all(app.t("or_" + m) in labels for m in config.OCR_READERS), labels)
        mn.invoke(labels.index(app.t("or_machine")))
        check("S menu nhanh chon 'Chi may' -> co hieu luc ngay + luu", config.ocr_reader_of(app.settings) == "machine"
              and config.load_settings().get("ocr_reader") == "machine")
        mn.invoke(labels.index(app.t("or_lens_only")))
        # the cho Lens
        from app.warn_i18n import wmsg

        info = {"why": "network", "clock": "10:42", "message": wmsg("ocr_lens_wait", why=wmsg("ocr_lens_why_network"))}
        app._show_lens_card(info)
        app.update()
        card = app._lens_card
        check("S the cho Lens hien, co thong bao + gio thu lai", card.winfo_manager() != "" and "10:42" in app._lens_card_msg.cget("text")
              and "CHỜ" in app._lens_card_msg.cget("text"), app._lens_card_msg.cget("text"))
        check("S the cho co 3 nut chon che do OCR + nut Tiep tuc", len(app._lens_radios) == 3 and app.btn_lens_continue.winfo_exists())
        app._lens_radios["auto"].invoke()
        check("S chon 'Tu dong' tren the -> co hieu luc ngay (ban trong bo nho)", config.live_ocr_reader() == "auto"
              and config.ocr_reader_of(app.settings) == "auto")
        L._RETRY_NOW.clear()
        app.btn_lens_continue.invoke()
        check("S nut Tiep tuc -> retry_now", L._RETRY_NOW.is_set())
        L._RETRY_NOW.clear()
        app._hide_lens_card({"why": "lens_ok"})
        app.update()
        check("S het cho -> the an", card.winfo_manager() == "")
        # vua man 1366x768: the cho khong lam cua so cao hon
        app._show_lens_card(info)
        app.geometry("1366x768"); app.update()
        check("S the cho vua cua so 1366x768 (nut Tiep tuc nam trong cua so)",
              app.btn_lens_continue.winfo_rooty() + app.btn_lens_continue.winfo_height() <= app.winfo_rooty() + app.winfo_height() + 2,
              (app.btn_lens_continue.winfo_rooty(), app.winfo_rooty(), app.winfo_height()))
        app._hide_lens_card()
        app._set_ocr_reader("lens_only")
    finally:
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    import tempfile

    sel = sys.argv[1:]
    with tempfile.TemporaryDirectory() as tmp:
        for name, fn in [("P", test_replay), ("G", test_guards_and_lines), ("W", test_wait_modes), ("M", test_migration),
                         ("N", test_real_fetch_blocked),
                         ("O", test_no_send), ("K", lambda: test_page_key(tmp)), ("H", test_hook), ("S", test_settings_gui)]:
            if sel and name not in sel:
                continue
            fn()
    ok = sum(1 for _, c in RES if c)
    print(f"PASSED {ok}/{len(RES)}")
    sys.exit(0 if ok == len(RES) else 1)
