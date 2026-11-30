"""Kiem tra OCR THAT tren ban dong goi (dung trong CI Windows).

Chay toan bo pipeline ocr_page() cua app voi CHINH tesseract.exe da gom
vao goi (dist/SachDichPro/tesseract) tren trang sach ve san, roi do CER
(ty le ky tu sai) cho tung ngon ngu. Vuot nguong -> exit 1: ban exe co
OCR hong / thieu ngon ngu KHONG duoc phat hanh.

Hai chuan (deu bat buoc):
  1. Font in sach thong dung: CER <= --max-cer (mac dinh 0%: dung tuyet
     doi tung ky tu).
  2. MOI font (ke ca font kho, danh dau 'duong_dan@flag'): KHONG co tu
     nao doc sai ma khong bi to vang - loi nao cung phai den mat nguoi doc.

Chay:
  python scripts/ci_ocr_check.py --tesseract <tesseract.exe> \
      --font <arial.ttf> --font <times.ttf> --font <cour.ttf>@flag \
      [--langs en,vi,fr] [--max-cer 0.0]
  Trung/Nhat/Han (engine RapidOCR goi kem, so ky tu sau khi bo khoang trang):
  python scripts/ci_ocr_check.py --tesseract <tesseract.exe> --langs zh,ja,ko \\
      --cjk-font zh=<msyh.ttc>#0 --cjk-font ja=<YuGothM.ttc>#0 \\
      --cjk-font ko=<malgun.ttf>
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Console Windows (cp1252) khong in duoc chu Viet -> ep UTF-8 (nhu run #23).
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
# Doan van mau (chu in sach y khoa) cho tung ngon ngu kiem tra.
SAMPLES = {
    "en": (
        "Heart failure affects over 64 million people worldwide. The usual "
        "starting dose of amoxicillin is 500 mg three times daily for seven days."
    ),
    "vi": (
        "Suy tim ảnh hưởng đến hơn 64 triệu người trên thế giới. Liều khởi đầu "
        "thường dùng của amoxicillin là 500 mg, ngày uống ba lần trong bảy ngày."
    ),
    "fr": (
        "L'insuffisance cardiaque touche plus de 64 millions de personnes dans le "
        "monde. La dose initiale d'amoxicilline est de 500 mg trois fois par jour."
    ),
    # CJK (v1.6.6): cung noi dung y khoa + so lieu (lieu thuoc, huyet ap).
    "zh": (
        "心力衰竭影响全球超过六千四百万人。阿莫西林的常用起始剂量为每次500毫克，"
        "每日三次，连续七天。高血压患者应定期测量血压，目标值低于130/80毫米汞柱。"
    ),
    "ja": (
        "心不全は世界で六千四百万人以上に影響を及ぼしています。アモキシシリンの通常の"
        "開始用量は500mgを1日3回、7日間です。高血圧の患者は定期的に血圧を測定し、"
        "目標値は130/80mmHg未満とします。"
    ),
    "ko": (
        "심부전은 전 세계적으로 6400만 명 이상에게 영향을 미칩니다. 아목시실린의 일반적인 "
        "시작 용량은 500mg을 하루 세 번, 7일 동안입니다. 고혈압 환자는 정기적으로 혈압을 "
        "측정해야 하며, 목표치는 130/80mmHg 미만입니다."
    ),
}
CJK_LANGS = ("zh", "ja", "ko")
# Ky tu KHONG duoc dung dau dong (quy tac ngat dong kinsoku cua sach in
# Trung/Nhat that: dau cau dinh vao chu truoc, khong bao gio dung le loi
# dau dong). Ve trang mau theo dung quy tac nay de giong trang sach that.
_NO_LINE_START = set(
    "。、，．,.！？!?」』）)〕】〉》：；:;…ー・々ゝゞヽヾ"
    "ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ%"
)


def render_page(text, font_path, font_size=40, width=2480, height=1400, lang="en", font_index=0):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, font_size, index=font_index)
    max_w = width - 240
    lines, cur = [], ""
    if lang in ("zh", "ja"):
        # Trung/Nhat: ngat theo ky tu + kinsoku (dau cau khong dung dau dong).
        for ch in text:
            if cur and draw.textlength(cur + ch, font=font) > max_w and ch not in _NO_LINE_START:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
    else:
        # Latin + Han: ngat theo khoang trang (sach tieng Han ngat o dau cach).
        for w in text.split(" "):
            trial = f"{cur} {w}".strip() if cur else w
            if draw.textlength(trial, font=font) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = w
    if cur:
        lines.append(cur)
    y = 220
    for line in lines:
        draw.text((120, y), line, font=font, fill=0)
        y += int(font_size * 1.6)
    return img.convert("RGB")


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(ref, hyp):
    ref = " ".join(ref.split())
    hyp = " ".join(re.sub(r"\s+", " ", hyp).split())
    return _lev(ref, hyp) / max(1, len(ref))


def cer_cjk(ref, hyp):
    """CER cho Trung/Nhat/Han: bo moi khoang trang roi so tung ky tu."""
    ref = "".join(ref.split())
    hyp = "".join(hyp.split())
    return _lev(ref, hyp) / max(1, len(ref))


def silent_errors_cjk(ref, res, min_conf):
    """Ky tu doc SAI ma KHONG bi to vang (Trung/Nhat/Han, khong co dau cach).

    Dung lai chuoi ky tu tu cac block/words cua ocr_page, moi ky tu mang co
    "to vang" cua don vi chua no (tin cay < min_conf - dung luat GUI to
    vang). So voi chuoi mau bang difflib: ky tu thua/sai phai nam trong
    don vi to vang; ky tu bi THIEU chi tinh la co bao khi ky tu ngay
    canh cho thieu bi to vang.
    """
    import difflib

    chars, flags = [], []
    for b in res.get("blocks") or []:
        for w in b.get("words") or []:
            fl = 0 < float(w.get("conf", 0)) < min_conf
            for ch in str(w.get("text", "")):
                if not ch.isspace():
                    chars.append(ch)
                    flags.append(fl)
    want = "".join(ref.split())
    got = "".join(chars)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, want, got, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        if j2 > j1:
            if not all(flags[j1:j2]):
                out.append(f"{want[i1:i2]!r}->{got[j1:j2]!r}")
        else:
            near = flags[max(0, j1 - 1) : j1 + 1]
            if not any(near):
                out.append(f"{want[i1:i2]!r}->(mat)")
    return out


def silent_errors(ref, res):
    """Tu doc SAI ma KHONG bi to vang (khong nam trong low_conf_words).

    Day la loi nguy hiem that: nguoi doc khong duoc bao de soat lai.
    So tu-voi-tu khi so tu bang nhau; lech so tu -> moi tu sai deu tinh.
    """
    got = res["text"].split()
    want = ref.split()
    flagged = list(res.get("low_conf_words") or [])
    if len(got) != len(want):
        return [f"(so tu {len(got)} != {len(want)})"]
    out = []
    for g, w in zip(got, want):
        if g != w:
            if g in flagged:
                flagged.remove(g)
            else:
                out.append(f"{w!r}->{g!r}")
    return out


def font_name_info(path, index=0):
    """Doc bang 'name' cua font (khong can fontTools): ten ho, ban (version),
    ma dinh danh + kich thuoc/sha256 file -> log CI chi ro font Windows nao."""
    import hashlib
    import struct

    out = {}
    try:
        data = open(path, "rb").read()
        out["size"] = len(data)
        out["sha256"] = hashlib.sha256(data).hexdigest()
        off = 0
        if data[:4] == b"ttcf":
            n = struct.unpack(">I", data[8:12])[0]
            if index < n:
                off = struct.unpack(">I", data[12 + 4 * index : 16 + 4 * index])[0]
        num = struct.unpack(">H", data[off + 4 : off + 6])[0]
        for i in range(num):
            rec = data[off + 12 + 16 * i : off + 28 + 16 * i]
            tag, _cs, toff, _ln = struct.unpack(">4sIII", rec)
            if tag != b"name":
                continue
            _fmt, count, soff = struct.unpack(">HHH", data[toff : toff + 6])
            for j in range(count):
                pid, eid, _lid, nid, ln, so = struct.unpack(
                    ">HHHHHH", data[toff + 6 + 12 * j : toff + 18 + 12 * j]
                )
                if nid not in (1, 3, 4, 5) or str(nid) in out:
                    continue
                raw = data[toff + soff + so : toff + soff + so + ln]
                if pid == 3 or (pid == 0):
                    s = raw.decode("utf-16-be", "replace")
                else:
                    s = raw.decode("latin-1", "replace")
                out[str(nid)] = s
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    return {
        "ten": out.get("4") or out.get("1"),
        "ban": out.get("5"),
        "ma": out.get("3"),
        "kich_thuoc": out.get("size"),
        "sha256": out.get("sha256"),
        **({"loi": out["error"]} if "error" in out else {}),
    }


def _fold(t):
    import unicodedata

    s = unicodedata.normalize("NFD", t or "")
    return "".join(ch for ch in s if ch.isalnum() and not unicodedata.combining(ch)).casefold()


def diagnose_cell_cjk(img, ref, lang, res):
    """CJK: in khung det + chu + tin cay THO cua RapidOCR (tung ky tu, toa do)
    quanh cho sai, va ket qua cuoi (to vang hay khong) -> tai hien duoc."""
    import difflib

    import numpy as np

    from app import ocr_engine as E

    tl = {"zh-CN": "chi_sim", "ja": "jpn", "ko": "kor"}.get(lang, lang)
    plan = E.rapid_plan_for(tl)
    if plan is None:
        print(f"   [chan doan] khong co ke hoach RapidOCR cho {lang}")
        return
    arr = np.array(img.convert("RGB"))
    r = E._rapid_engine(plan[0])(
        arr, use_det=True, use_cls=False, use_rec=True, return_word_box=True
    )
    want = "".join(ref.split())
    print(f"   [chan doan] RapidOCR tho ({plan[0]}): {len(r.txts or [])} dong")
    for li, (t, b, s) in enumerate(zip(r.txts or [], r.boxes, r.scores or [])):
        tt = "".join((t or "").split())
        box = [[int(p[0]), int(p[1])] for p in b]
        ok = tt in want
        print(f"     dong {li}: {'khop' if ok else 'LECH'} score={float(s):.3f} box={box} {t!r}")
        if ok:
            continue
        m = difflib.SequenceMatcher(None, want, tt, autojunk=False)
        bad = set()
        for tag, _i1, _i2, j1, j2 in m.get_opcodes():
            if tag != "equal":
                bad.update(range(max(0, j1 - 3), min(len(tt), max(j2, j1 + 1) + 3)))
        wr = r.word_results[li] if r.word_results and li < len(r.word_results) else ()
        for k, it in enumerate(wr):
            if k in bad:
                try:
                    xs = [int(p[0]) for p in it[2]]
                    print(
                        f"       ky tu {k}: {it[0]!r} score={float(it[1]):.3f} x={min(xs)}-{max(xs)}"
                    )
                except Exception:  # noqa: BLE001
                    print(f"       ky tu {k}: {it!r}")
    got = []
    for b in res.get("blocks") or []:
        for w in b.get("words") or []:
            got.append((str(w.get("text", "")), w.get("conf")))
    s_got = "".join(t for t, _ in got)
    m = difflib.SequenceMatcher(None, want, "".join(s_got.split()), autojunk=False)
    for tag, i1, i2, j1, j2 in m.get_opcodes():
        if tag != "equal":
            print(f"   [chan doan] ket qua cuoi: {tag} mau {want[i1:i2]!r} -> doc {s_got[j1:j2]!r}")
    pos = 0
    for t, c in got:
        n = len("".join(t.split()))
        for tag, _i1, _i2, j1, j2 in m.get_opcodes():
            if tag != "equal" and pos <= max(j2, j1 + 1) + 2 and pos + n >= j1 - 2:
                print(f"     don vi {t!r} conf={c}")
                break
        pos += n


def diagnose_cell(img, ref, lang, opts, tesseract, res):
    """Cell OCR truot -> in du lieu de TAI HIEN y het ma khong phai sua
    workflow: (a) tung cach doc (chinh, xam+tot, nhi phan+tot, xam+nhanh,
    doc lai tu cat) cua moi tu sai kem do tin cay; (b) bang chung net muc
    dau tieng Viet; (c) anh trang mau PNG base64 (giua 2 dong danh dau)."""
    from app import ocr_engine as E

    if lang in ("zh-CN", "ja", "ko"):
        # CJK khong qua bo phieu Tesseract (vote_words) -> in du lieu RapidOCR
        try:
            diagnose_cell_cjk(img, ref, lang, res)
        except Exception as exc:  # noqa: BLE001
            print(f"   [chan doan] CJK loi: {type(exc).__name__}: {exc}")
        try:
            import numpy as np

            ink = np.asarray(img.convert("L")) < 128
            print(f"   [chan doan] anh {img.size[0]}x{img.size[1]}, muc {int(ink.sum())} diem")
        except Exception:  # noqa: BLE001
            pass
        _dump_image(img)
        return

    got = res["text"].split()
    want = ref.split()
    wrong = []
    if len(got) == len(want):
        wrong = [(w, g) for w, g in zip(want, got) if g != w]
    else:
        wrong = [(w, None) for w in want if w not in got]
    keys = {_fold(w) for w, _ in wrong} | {_fold(g) for _, g in wrong if g}
    rec = {"views": []}
    orig_vote, orig_crop = E.vote_words, E._crop_reread

    def vote(primary, views, flag_conf=E.CROSSCHECK_FLAG_CONF, weights=None):
        rec["views"].append((primary, list(views), list(weights or [])))
        return orig_vote(primary, views, flag_conf, weights)

    def crop(*a, **k):
        v = orig_crop(*a, **k)
        rec["crop"] = v
        return v

    E.vote_words, E._crop_reread = vote, crop
    try:
        res2 = E.ocr_page(img, lang, opts, tesseract)
    except Exception as exc:  # noqa: BLE001
        print(f"   [chan doan] doc lai loi: {type(exc).__name__}: {exc}")
        res2 = None
    finally:
        E.vote_words, E._crop_reread = orig_vote, orig_crop
    if res2 is not None and res2["text"] != res["text"]:
        print("   [chan doan] CANH BAO: doc lai ra ket qua KHAC lan dau")
    names = ["xam+tot", "nhiphan+tot", "xam+nhanh", "doc_lai_tu_cat"]
    for w, g in wrong:
        print(f"   [chan doan] tu sai: {w!r} -> {g!r}")
    for k, (primary, views, weights) in enumerate(rec["views"]):
        tag = "vong 1" if k == 0 else "vong 2 (co doc lai tu cat)"
        for x in primary:
            if _fold(x["text"]) in keys:
                print(
                    f"     {tag} chinh(nhiphan+nhanh): {x['text']!r} conf={x['conf']} bbox={x['bbox']}"
                )
        for vi, v in enumerate(views):
            nm = names[vi] if vi < len(names) else f"view{vi}"
            wt = weights[vi] if vi < len(weights) else "?"
            for x in v:
                if _fold(x["text"]) in keys:
                    print(
                        f"     {tag} {nm} (trong so {wt}): {x['text']!r} conf={x['conf']} bbox={x['bbox']}"
                    )
    try:
        import numpy as np

        ink = np.asarray(img.convert("L")) < 128
        for b in (res2 or res).get("blocks") or []:
            for wd in b.get("words") or []:
                if _fold(wd.get("text")) in keys:
                    print(f"     ket qua: {wd.get('text')!r} conf={wd.get('conf')}")
        print(f"   [chan doan] anh {img.size[0]}x{img.size[1]}, muc {int(ink.sum())} diem")
    except Exception:  # noqa: BLE001
        pass
    _dump_image(img)


def _dump_image(img):
    """Anh trang mau PNG xam base64 giua 2 dong danh dau (giai ma bang
    decode_ci_image.py -> tai hien dung tung diem anh)."""
    import base64
    import io

    buf = io.BytesIO()
    img.convert("L").save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    print(f"   ===BAT DAU ANH PNG BASE64 ({len(buf.getvalue())} byte)===")
    for i in range(0, len(b64), 100):
        print(b64[i : i + 100])
    print("   ===HET ANH PNG BASE64===")


def _parse_font(spec):
    """'duong_dan[#chi_so_ttc][@flag]' -> (duong_dan, chi_so, mode)."""
    path, _, mode = spec.rpartition("@") if spec.endswith("@flag") else (spec, "", "")
    idx = 0
    if "#" in os.path.basename(path):
        path, _, i = path.rpartition("#")
        idx = int(i)
    return path, idx, mode


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tesseract", required=True)
    ap.add_argument(
        "--font",
        action="append",
        default=[],
        help="Font Latin (en/vi/fr); lap lai de thu nhieu font. Dang 'duong_dan' "
        "(phai dung CER <= --max-cer) hoac 'duong_dan@flag' (chi bat buoc "
        "moi tu sai phai duoc to vang - font kho nhu Courier).",
    )
    ap.add_argument(
        "--cjk-font",
        action="append",
        default=[],
        help="Font Trung/Nhat/Han: 'zh=duong_dan[#chi_so_ttc][@flag]' "
        "(vd zh=C:\\Windows\\Fonts\\msyh.ttc#0). Lap lai cho moi ngon ngu/font.",
    )
    ap.add_argument("--langs", default="en,vi,fr")
    ap.add_argument("--max-cer", type=float, default=0.0)
    ap.add_argument(
        "--cjk-engine",
        default="rapidocr",
        help="Engine BAT BUOC cho Trung/Nhat/Han (mac dinh rapidocr - dam bao "
        "ban dong goi dung engine CJK goi kem, khong lang le roi ve Tesseract).",
    )
    a = ap.parse_args(argv)

    if not os.path.isfile(a.tesseract):
        print(f"FAIL: khong co {a.tesseract}")
        return 1

    from app import config
    from app.ocr_engine import available_engines, best_tessdata_dir, ocr_page

    avail = available_engines(a.tesseract)
    if "tesseract" not in avail:
        print(f"FAIL: app khong dung duoc {a.tesseract}")
        return 1
    langs = [x.strip() for x in a.langs.split(",") if x.strip()]
    latin = [x for x in langs if x not in CJK_LANGS]
    cjk = [x for x in langs if x in CJK_LANGS]
    tl = {"en": "eng", "vi": "vie", "fr": "fra"}
    for lang in latin:
        d = best_tessdata_dir(tl[lang], a.tesseract)
        print(f"Kiem cheo 2 mo hinh ({lang}): {'CO - ' + d if d else 'KHONG'}")
        if not d:
            print(f"FAIL: thieu tessdata_best cho {lang} - mat lop kiem cheo")
            return 1
    if latin and not a.font:
        print("FAIL: thieu --font cho ngon ngu Latin")
        return 1
    if cjk:
        if a.cjk_engine and a.cjk_engine not in avail:
            print(f"FAIL: engine CJK {a.cjk_engine} khong dung duoc (co: {', '.join(avail)})")
            return 1
        print(f"Engine CJK: {a.cjk_engine or 'tu chon'} (engine co tren may: {', '.join(avail)})")
    from PIL import ImageFont

    jobs = []  # (lang, path, idx, mode)
    for spec in a.font:
        path, idx, mode = _parse_font(spec)
        jobs += [(lang, path, idx, mode) for lang in latin]
    cjk_fonts = {}
    for spec in a.cjk_font:
        lang, _, rest = spec.partition("=")
        cjk_fonts.setdefault(lang.strip(), []).append(_parse_font(rest))
    for lang in cjk:
        if not cjk_fonts.get(lang):
            print(f"FAIL: thieu --cjk-font {lang}=... cho {lang}")
            return 1
        jobs += [(lang, p, i, m) for p, i, m in cjk_fonts[lang]]
    opts_latin = dict(config.DEFAULT_SETTINGS)
    opts_latin["ocr_engine"] = "tesseract"
    opts_cjk = dict(config.DEFAULT_SETTINGS)
    opts_cjk["ocr_engine"] = a.cjk_engine or "auto"
    min_conf = float(opts_cjk.get("ocr_min_conf", 60))
    code = {"zh": "zh-CN", "ja": "ja", "ko": "ko"}
    bad = []
    for lang, path, idx, mode in jobs:
        if not os.path.isfile(path):
            print(f"FAIL: khong co font {path}")
            return 1
        name = os.path.basename(path) + (f"#{idx}" if idx else "")
        ref = SAMPLES[lang]
        is_cjk = lang in CJK_LANGS
        try:
            # Ten ho font tai dung chi so ttc -> log CI chung minh da chon
            # dung mat chu (vd msyh.ttc#0 = "Microsoft YaHei").
            fam = " ".join(ImageFont.truetype(path, 20, index=idx).getname())
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL: khong mo duoc font {path}#{idx}: {exc}")
            return 1
        tag = f"{lang}/{name}" + (f" ({fam})" if is_cjk else "")
        try:
            img = render_page(ref, path, lang=lang, font_index=idx)
            res = ocr_page(
                img, code.get(lang, lang), opts_cjk if is_cjk else opts_latin, a.tesseract
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] OCR {tag}: loi khi doc - {type(exc).__name__}: {exc}")
            bad.append(tag)
            continue
        if is_cjk:
            c = cer_cjk(ref, res["text"])
            silent = silent_errors_cjk(ref, res, min_conf)
            eng_ok = not a.cjk_engine or res.get("engine") == a.cjk_engine
        else:
            c = cer(ref, res["text"])
            silent = silent_errors(ref, res)
            eng_ok = True
        # fix44: lop OCR nang cao bi loi (E-OCR-02 - tessdata_best sai duong
        # dan tren Windows lam hong IM LANG moi lop doc lai) = KHONG DAT.
        degraded = int(res.get("degraded_layers") or 0)
        if degraded:
            print(f"   {degraded} lop OCR nang cao loi (E-OCR-02): {res.get('layer_error')}")
        ok = eng_ok and not silent and not degraded and (mode == "flag" or c <= a.max_cer)
        print(
            f"[{'OK' if ok else 'FAIL'}] OCR {tag}: CER {c * 100:.2f}% "
            f"(nguong {'chi can to vang' if mode == 'flag' else f'{a.max_cer * 100:.1f}%'}), "
            f"{'ky tu' if is_cjk else 'tu'} sai khong bi to vang: {len(silent)}, "
            f"tu to vang: {len(res.get('low_conf_words') or [])}"
            + (f", engine {res.get('engine')}" if is_cjk else "")
        )
        if not eng_ok:
            print(f"   engine dung {res.get('engine')} != {a.cjk_engine} (bat buoc)")
        if silent:
            print("   sai im lang: " + ", ".join(silent))
        if not ok:
            print(f"   doc ra: {res['text'][:200]!r}")
            bad.append(tag)
            try:
                print(f"   [chan doan] font: {font_name_info(path, idx)}")
                diagnose_cell(
                    img,
                    ref,
                    code.get(lang, lang),
                    opts_cjk if is_cjk else opts_latin,
                    a.tesseract,
                    res,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"   [chan doan] loi: {type(exc).__name__}: {exc}")
    if bad:
        print("FAIL: OCR khong dat o: " + ", ".join(bad))
        return 1
    print("OCR ban dong goi dat chuan: 0 ky tu sai + 0 loi khong bi to vang")
    return 0


if __name__ == "__main__":
    sys.exit(main())
