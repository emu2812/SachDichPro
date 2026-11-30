"""Do OCR tieng Trung/Nhat tren TRANG SCAN THAT co van ban dung (XFUND).

Nguon du lieu: XFUND v1.0 (Microsoft, https://github.com/doc-analysis/XFUND,
giay phep CC BY-NC-SA 4.0) - bieu mau in that duoc scan, moi doan chu co
khung + van ban dung do nguoi gan nhan. Co zh + ja (KHONG co tieng Han).
Du lieu KHONG kem trong repo (giay phep phi thuong mai + 100 MB): tai
{zh,ja}.val.json + {zh,ja}.val.zip tu trang Release v1.0 roi giai nen.

Cach do: cat TUNG doan co gan nhan tu anh scan goc (noi rong 12 px), cho
qua ocr_page() (dung pipeline cua app), so voi van ban dung sau khi bo
khoang trang. Ghi CER tren tong ky tu, so ky tu sai, so loi KHONG bi to
vang, va nguyen van tung doan doc ra (JSONL).

Ngoai so tho, script ghi THEM cot "NFKC": chuan hoa NFKC ca van ban dung
lan chu may doc truoc khi so (vd "（"=="(", "２"=="2", "①"=="1"). Ly do:
nhan XFUND tu no khong nhat quan do rong dau cau (cung 1 ngoac in tren
giay, nhan khi ghi "(" khi ghi "（"). Cot tho van giu nguyen de khong
giau loi that; bao cao phai in CA HAI.

Phan loai doan (cot "kind"):
  mark    - doan co NET VIET TAY de len chu in (dau tick, khoanh tron,
            cham den) - xac dinh bang mat tren 3 anh, danh sach HAND_MARK
            ben duoi kem ly do. Chu in bi net tay che -> loi do anh, khong
            phai do in.
  printed - con lai (moi chu dien vao bieu mau XFUND ja deu la chu IN/go
            may, khong co chu viet tay that).

Che do (--mode):
  crop (mac dinh) - nhu tren. Han che: khung nhan XFUND co cho chong nhau
            vai px va le 12 px lam lot 1 phan dong ke ben vao anh cat -> may
            doc them manh dong ke ben (chu bi cat cut) -> tinh la loi chen.
  page    - doc CA TRANG 1 lan qua ocr_page() (dung nhu app dung that).
            1 "tu" may doc co the trum NHIEU khung nhan (vd may doc ca hang
            "手机：15845878995" la 1 tu, nhan chia "手机:" | "15845878995")
            -> cac khung nhan bi CUNG 1 tu trum duoc GOP thanh 1 nhom (van
            ban dung noi theo thu tu trai->phai), moi tu may doc gan vao
            nhom cua khung no trum nhieu nhat, roi cham theo NHOM. Khong co
            lot dong ke ben. Tu may doc khong trum khung nao bi bo qua (ghi
            so luong vao summary: "page_unassigned_chars").
  Bao cao in CA HAI che do.

Chay:
  python scripts/ocr_benchmark_xfund.py --data <thu_muc_xfund> --lang ja \
      --docs 4 --engine rapidocr --tesseract /usr/bin/tesseract --out x.jsonl
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

APP_CODE = {"zh": "zh-CN", "ja": "ja"}

# (anh, id doan) -> ly do. Xac dinh bang mat tren anh goc (xem bao cao).
HAND_MARK = {
    ("ja_val_0.jpg", 253): "khoanh tron tay quanh 昭 (che 2 dau ・)",
    ("ja_val_0.jpg", 360): "khoanh tron tay quanh 昭 (che 2 dau ・)",
    ("ja_val_0.jpg", 278): "dau tick tay de len o vuong ☑",
    ("ja_val_1.jpg", 195): "khoanh tron tay quanh 平",
    ("ja_val_0.jpg", 816): "dau tick tay de len ①",
    ("ja_val_1.jpg", 451): "cham den to tay len o vuong ●",
    ("ja_val_2.jpg", 446): "dau tick tay de len o vuong ご所属先",
    ("ja_val_2.jpg", 484): "dau tick tay (√) trong ngoac",
    ("ja_val_2.jpg", 587): "khoanh tron tay quanh 参加する(10,000円)",
    ("ja_val_2.jpg", 661): "dau tick tay de len o vuong 同意する",
}


def _nfkc(t):
    import unicodedata

    return unicodedata.normalize("NFKC", t)


def _nfkc_res(res):
    out = {"blocks": []}
    for b in res.get("blocks") or []:
        out["blocks"].append(
            {"words": [dict(w, text=_nfkc(str(w.get("text", "")))) for w in b.get("words") or []]}
        )
    return out


def _page_words(res):
    """Moi tu may doc tren ca trang: (bbox, text_khong_khoang_trang, conf, thu_tu)."""
    out = []
    for b in res.get("blocks") or []:
        for w in b.get("words") or []:
            t = "".join(str(w.get("text", "")).split())
            bb = w.get("bbox") or b.get("bbox")
            if t and bb:
                out.append((tuple(float(v) for v in bb), t, w.get("conf", 0), len(out)))
    return out


def _inter(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _page_groups(words, segs):
    """Gop khung nhan bi cung 1 tu trum (>= 30% dien tich khung nhan nam
    trong tu, hoac >= 30% tu nam trong khung). Tra ve (groups, gan, bo_qua):
    groups = list cac list chi so doan; gan[g] = list tu cua nhom g."""
    n = len(segs)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    def area(r):
        return max(1.0, (r[2] - r[0]) * (r[3] - r[1]))

    hits = []
    for wb, _t, _c, _o in words:
        hs = []
        for k, sg in enumerate(segs):
            it = _inter(wb, sg["box"])
            if it and (it / area(sg["box"]) >= 0.3 or it / area(wb) >= 0.3):
                hs.append((it, k))
        hits.append(hs)
        for _it, k in hs[1:]:
            par[find(k)] = find(hs[0][1])
    gid = {}
    groups = []
    for k in range(n):
        r = find(k)
        if r not in gid:
            gid[r] = len(groups)
            groups.append([])
        groups[gid[r]].append(k)
    assigned = [[] for _ in groups]
    skipped = 0
    for w, hs in zip(words, hits):
        if not hs:
            skipped += len(w[1])
            continue
        assigned[gid[find(max(hs)[1])]].append(w)
    return groups, assigned, skipped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--lang", required=True, choices=sorted(APP_CODE))
    ap.add_argument("--docs", type=int, default=4)
    ap.add_argument("--engine", required=True, choices=["tesseract", "rapidocr"])
    ap.add_argument("--tesseract", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-segs", type=int, default=0, help="0 = tat ca doan cua cac trang")
    ap.add_argument("--mode", choices=["crop", "page"], default="crop")
    a = ap.parse_args(argv)

    from PIL import Image

    from app import config
    from app.ocr_engine import ocr_page
    from scripts.ci_ocr_check import silent_errors_cjk
    from scripts.ocr_benchmark import _lev

    meta = json.load(open(os.path.join(a.data, f"{a.lang}.val.json"), encoding="utf-8"))
    opts = dict(config.DEFAULT_SETTINGS)
    opts["ocr_engine"] = a.engine
    min_conf = float(opts.get("ocr_min_conf", 60))
    tot_err = tot_chars = tot_silent = n_seg = 0
    engines = {}
    by_kind = {}
    page_unassigned = 0
    t0 = time.time()
    with open(a.out, "w", encoding="utf-8") as out:
        for doc in meta["documents"][: a.docs]:
            img = Image.open(os.path.join(a.data, a.lang, doc["img"]["fname"])).convert("RGB")
            page_chars = None
            if a.mode == "page":
                try:
                    pres = ocr_page(img, APP_CODE[a.lang], opts, a.tesseract)
                    page_err = None
                except Exception as e:  # noqa: BLE001
                    pres = {"blocks": [], "engine": None}
                    page_err = f"{type(e).__name__}: {e}"
                segs_ok = [g for g in doc["document"] if "".join(g["text"].split())]
                pw = _page_words(pres)
                groups, assigned, skipped = _page_groups(pw, segs_ok)
                page_unassigned += skipped
                page_chars = []
                for gi, grp in enumerate(groups):
                    members = sorted((segs_ok[k] for k in grp), key=lambda g: g["box"][0])
                    xs = [m["box"] for m in members]
                    ws = sorted(assigned[gi], key=lambda w: w[3])
                    page_chars.append(
                        (
                            {
                                "id": "+".join(str(m["id"]) for m in members),
                                "text": "".join(m["text"] for m in members),
                                "label": "+".join(str(m.get("label")) for m in members),
                                "box": [
                                    min(x[0] for x in xs),
                                    min(x[1] for x in xs),
                                    max(x[2] for x in xs),
                                    max(x[3] for x in xs),
                                ],
                                "_members": [m["id"] for m in members],
                            },
                            {
                                "text": "".join(w[1] for w in ws),
                                "blocks": [{"words": [{"text": w[1], "conf": w[2]} for w in ws]}]
                                if ws
                                else [],
                                "engine": pres.get("engine"),
                            },
                        )
                    )
            for seg, pre in (
                page_chars if page_chars is not None else ((g, None) for g in doc["document"])
            ):
                if a.max_segs and n_seg >= a.max_segs:
                    break
                ref = "".join(seg["text"].split())
                if not ref:
                    continue
                x0, y0, x1, y1 = seg["box"]
                crop = img.crop(
                    (
                        max(0, x0 - 12),
                        max(0, y0 - 12),
                        min(img.width, x1 + 12),
                        min(img.height, y1 + 12),
                    )
                )
                if pre is not None:
                    res = pre
                    err = page_err
                else:
                    try:
                        res = ocr_page(crop, APP_CODE[a.lang], opts, a.tesseract)
                        err = None
                    except Exception as e:  # noqa: BLE001
                        res = {"text": "", "blocks": [], "engine": None}
                        err = f"{type(e).__name__}: {e}"
                got = "".join(res["text"].split())
                e = _lev(ref, got)
                silent = silent_errors_cjk(ref, res, min_conf)
                ref_n, got_n = _nfkc(ref), _nfkc(got)
                e_n = _lev(ref_n, got_n)
                silent_n = silent_errors_cjk(ref_n, _nfkc_res(res), min_conf)
                kind = (
                    "mark"
                    if any(
                        (doc["img"]["fname"], i_) in HAND_MARK
                        for i_ in seg.get("_members", [seg["id"]])
                    )
                    else "printed"
                )
                for k_, (ee, ss, cc) in {
                    "raw": (e, len(silent), len(ref)),
                    "nfkc": (e_n, len(silent_n), len(ref_n)),
                }.items():
                    agg = by_kind.setdefault(f"{kind}/{k_}", [0, 0, 0])
                    agg[0] += ee
                    agg[1] += ss
                    agg[2] += cc
                tot_err += e
                tot_chars += len(ref)
                tot_silent += len(silent)
                n_seg += 1
                engines[res.get("engine")] = engines.get(res.get("engine"), 0) + 1
                out.write(
                    json.dumps(
                        {
                            "doc": doc["img"]["fname"],
                            "id": seg["id"],
                            "ref": ref,
                            "got": got,
                            "errors": e,
                            "silent": len(silent),
                            "silent_detail": silent,
                            "errors_nfkc": e_n,
                            "silent_nfkc": len(silent_n),
                            "silent_nfkc_detail": silent_n,
                            "label": seg.get("label"),
                            "kind": kind,
                            "box": seg["box"],
                            "engine": res.get("engine"),
                            "error": err,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                out.flush()
    summary = {
        "lang": a.lang,
        "engine_setting": a.engine,
        "mode": a.mode,
        "docs": a.docs,
        "segments": n_seg,
        "chars": tot_chars,
        "char_errors": tot_err,
        "cer": tot_err / max(1, tot_chars),
        "silent_errors": tot_silent,
        "engines_used": engines,
        "by_kind": {
            k: {"char_errors": v[0], "silent": v[1], "chars": v[2]} for k, v in by_kind.items()
        },
        "seconds": round(time.time() - t0, 1),
        "page_unassigned_chars": page_unassigned if a.mode == "page" else None,
    }
    print(json.dumps(summary, ensure_ascii=False))
    with open(a.out + ".summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
