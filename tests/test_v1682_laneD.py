"""1.6.8.2 lan D (vong 2 phan 2). Ham THAT cua app; chi thay MANG / bo dich (gia) / tien trinh con.
  D-G6  may dich LAP 1 cau (>=5 tu) ma ban goc khong lap -> TO VANG 'dup' + dong Can soat (PDF + Office); ban dich
        dung / ban goc tu lap -> KHONG vang (do tren 956 cap Google that: 0 bao nham).
  D-D10 trang scan: chu goc con hien duoi dong da dich chua vang -> INV-08 + vang + Can soat (khong can dap an)
  D-C0  Word: anh hinh hut nhan hep / khong cat ngang chu Word; C0 khong dem gach noi ngat dong.
  D-D2  L8 lam lai trang do: khoi da dich lay tu bo nho dich, 0 yeu cau Google (ban tat TM -> gui lai).
  D-N8  Nhuong may <-> Toan luc doi NGAY do uu tien tien trinh may chu (do THAT bang psutil, chi Windows).
Chay: OMP_THREAD_LIMIT=1 python tests/test_v1682_laneD.py ; SD_SRC=<cay cu / cay hong> -> FAIL."""
import os
import subprocess
import sys
import threading
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")

R = []
TMP = _isolate.ROOT


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


def safe(fn, default=None):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return ("EXC", f"{type(e).__name__}: {e}") if default is None else default


# =================================================================== D-G6
print("== D-G6 ==", flush=True)
S1 = "The patient received the first dose of the vaccine in the morning."
S2 = "Antibody levels were measured two weeks after the injection was given."
S3 = "No serious adverse reactions were observed during the follow-up period."
T1 = "Bệnh nhân được tiêm liều vắc xin đầu tiên vào buổi sáng."
T2 = "Nồng độ kháng thể được đo hai tuần sau khi tiêm."
T3 = "Không ghi nhận phản ứng bất lợi nghiêm trọng nào trong thời gian theo dõi."
PARA = " ".join([S1, S2, S3])
GOOD = " ".join([T1, T2, T3])
DUP = " ".join([T1, T2, T2, T3])


def _ds(a, b):
    from app.quality import dup_sentences

    return dup_sentences(a, b)


check("G6a cau lap trong ban dich -> phat hien", safe(lambda: bool(_ds(PARA, DUP)), False) is True, safe(lambda: _ds(PARA, DUP)))
check("G6b ban dich dung -> khong bao", safe(lambda: _ds(PARA, GOOD)) == [], safe(lambda: _ds(PARA, GOOD)))
check("G6c ban goc TU lap cau -> khong bao (khong phai loi dich)",
      safe(lambda: _ds(" ".join([S1, S2, S2]), " ".join([T1, T2, T2]))) == [])
check("G6d cau ngan (<5 tu) lap -> khong bao (Co. Co. / Đúng. Đúng.)",
      safe(lambda: _ds("Yes. Yes. It works.", "Có. Có. Nó hoạt động.")) == [])
check("G6e viet tat / so thap phan khong lam tach cau sai",
      safe(lambda: _ds("See Fig. 2.5 for the dose of 2.5 mg per kg body weight.",
                       "Xem Hình 2.5 về liều 2.5 mg mỗi kg cân nặng cơ thể.")) == [])

import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402


class _Tr:
    def __init__(self, out):
        self.out = out

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.out if "vaccine" in text else "Bản dịch đoạn khác của trang."

    translate_text = translate_paragraph


def _pdf_run(out_text, tag):
    src = os.path.join(TMP, f"g6_src_{tag}.pdf")
    d = fitz.open()
    p = d.new_page()
    p.insert_textbox(fitz.Rect(60, 80, 540, 300), PARA, fontsize=10)
    d.save(src)
    out = os.path.join(TMP, f"g6_out_{tag}.pdf")
    rep = PT.translate_pdf_layout(src, out, _Tr(out_text), {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                                           "glossary": {}, "ocr_dpi": 200})
    dd = fitz.open(out)
    pg = dd[0]
    anns = [a.info.get("content", "") for a in (pg.annots() or [])]
    txt = " ".join(pg.get_text().split())
    dd.close()
    return rep, anns, txt


rep, anns, txt = _pdf_run(DUP, "dup")
check("G6f PDF: khoi co cau lap -> ghi chu vang 'lap lai'", any("lặp lại" in a for a in anns), anns)
check("G6g PDF: dong Can soat 'cau bi lap lai'", any("bị lặp lại" in str(w) for w in rep.get("warnings") or []),
      rep.get("warnings"))
check("G6h PDF: khong sua chu (ca 2 lan cau van tren trang = dung ban may dich)", txt.count(" ".join(T2.split())) == 2, txt[:300])
rep2, anns2, txt2 = _pdf_run(GOOD, "good")
check("G6i PDF: ban dich dung -> khong co ghi chu 'lap lai' / dong Can soat", not any("lặp lại" in a for a in anns2)
      and not any("bị lặp lại" in str(w) for w in rep2.get("warnings") or []), (anns2, rep2.get("warnings")))

from app import office as OF  # noqa: E402


def _office(out_text):
    sink = {}
    o = {"src_lang": "en", "dst_lang": "vi", "_g_sink": sink, "specialty": "general", "glossary": {}}
    r = OF._translate_para_text(PARA, _Tr(out_text), o)
    return r, sink


r, sink = safe(lambda: _office(DUP), (None, {}))
check("G6j Office: cau lap -> doan vang (review) + muc Can soat", sink.get("_last_flag") == "review"
      and any("lặp" in str(x.get("symbols")) for x in sink.get("review_items") or []), sink)
r2, sink2 = safe(lambda: _office(GOOD), (None, {}))
check("G6k Office: ban dich dung -> khong vang", sink2.get("_last_flag") is None and not sink2.get("review_items"), sink2)

# =================================================================== D-D10
print("== D-D10 ==", flush=True)
import io  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

_FONT = next((f for f in (r"C:\Windows\Fonts\times.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                          "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf") if os.path.exists(f)), None)
_W, _H = 1240, 1754
_img = Image.new("RGB", (_W, _H), "white")
_d = ImageDraw.Draw(_img)
_f = ImageFont.truetype(_FONT, 36)
_LN = ["The immune system protects the body from infection.", "Antibodies are produced by plasma cells in the marrow.",
       "Complement proteins help to destroy invading bacteria."]
_TR = ["Hệ miễn dịch bảo vệ cơ thể khỏi nhiễm trùng.", "Kháng thể do tương bào trong tủy xương tạo ra.",
       "Các protein bổ thể giúp tiêu diệt vi khuẩn xâm nhập."]
for _i, _t in enumerate(_LN):
    _d.text((100, 200 + _i * 80), _t, font=_f, fill="black")


def _d10(uncovered=(), pre_flag=(), overlay=(), same=()):
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    b = io.BytesIO()
    _img.save(b, "PNG")
    pg.insert_image(pg.rect, stream=b.getvalue())
    sx, sy = 595 / _W, 842 / _H
    ents = []
    rep = {"warnings": []}
    for i, t in enumerate(_LN):
        bb = _d.textbbox((100, 200 + i * 80), t, font=_f)
        r = fitz.Rect(bb[0] * sx, bb[1] * sy, bb[2] * sx, bb[3] * sy)
        if i in overlay:  # khong che nhung VE DE ban dich len chu goc
            pg.insert_textbox(r + (0, -2, 40, 4), _TR[i], fontsize=9)
        elif i in same:  # ban dich GIONG goc, ve lai dung cho tren nen goc (vd so / ten)
            pass
        elif i not in uncovered:
            pg.draw_rect(r + (-1, -1, 1, 1), color=(1, 1, 1), fill=(1, 1, 1))
            pg.insert_textbox(r + (0, -2, 40, 4), _TR[i], fontsize=9)
        if i in pre_flag:
            PT._flag_add(rep, 0, tuple(r), "kept")
        ents.append({"id": f"L{i}", "trans": (t if i in same else _TR[i]), "src": t, "region": tuple(r)})
    rep["_inv"] = {0: ents}
    PT._scan_showthrough(pg, _img, rep, 0, sx, sy)
    doc.close()
    return rep


_has_st = hasattr(PT, "_scan_showthrough")
r0 = _d10() if _has_st else {}
check("D10a moi dong da che + ve ban dich -> 0 bao", _has_st and not r0.get("inv_violations"), r0.get("inv_violations"))
r1 = _d10(uncovered=(1,)) if _has_st else {}
check("D10b 1 dong khong che (chu goc con hien) -> INV-08 dung dong do + vang + Can soat",
      [v["ref"] for v in r1.get("inv_violations") or []] == ["L1"]
      and any(m[1] == "inv" for m in (r1.get("_flag_marks") or {}).get(0, []))
      and any("chữ gốc vẫn còn hiện" in w for w in r1.get("warnings") or []), r1)
r2 = _d10(uncovered=(1,), pre_flag=(1,)) if _has_st else {}
check("D10c dong giu goc DA vang -> khong bao them", _has_st and not r2.get("inv_violations"), r2.get("inv_violations"))
r3 = _d10(uncovered=(0, 1, 2)) if _has_st else {}
check("D10d ca 3 dong khong che -> bat ca 3", sorted(v["ref"] for v in r3.get("inv_violations") or []) == ["L0", "L1", "L2"],
      r3.get("inv_violations"))

r4 = _d10(overlay=(2,)) if _has_st else {}
check("D10e dong khong che ma ban dich ve DE LEN chu goc -> van bat (INV-08 L2)",
      [v["ref"] for v in r4.get("inv_violations") or []] == ["L2"], r4.get("inv_violations"))
r5 = _d10(same=(0,)) if _has_st else {}
check("D10f ban dich GIONG HET goc ve dung cho -> KHONG bao (khong phai lo chu goc)",
      _has_st and not r5.get("inv_violations"), r5.get("inv_violations"))

# =================================================================== D-D2
print("== D-D2 (L8: lam lai trang do sau khi tat app -> khoi da dich KHONG gui lai Google) ==", flush=True)


def _d2(tm_off=False):
    from unittest.mock import patch

    from app import translator as T

    paras = ["Antibodies bind antigens with high affinity in the serum.",
             "Complement proteins form a cascade on the bacterial surface.",
             "Macrophages engulf the opsonised bacteria very quickly."]
    src = os.path.join(TMP, "d2_src_%d.pdf" % tm_off)  # Windows: file luot 1 con bi app giu -> ten rieng
    d = fitz.open()
    pg = d.new_page()
    for i, t in enumerate(paras):
        pg.insert_textbox(fitz.Rect(60, 80 + i * 90, 540, 150 + i * 90), t, fontsize=11)
    d.save(src)
    d.close()
    db = os.path.join(TMP, "d2_tm_%d.db" % tm_off)
    if os.path.exists(db):
        os.remove(db)
    sent = []

    def _g(text, s_, d_, *a, **k):
        sent.append(text)
        return "\n\n".join("VI: " + x if x.strip() else x for x in text.split("\n\n"))

    st = {"src_lang": "en", "dst_lang": "vi", "translate_provider": "google", "google_batch": False,
          "translate_delay": 0, "medical_glossary": False, "specialty": "general"}
    from app import config as _cf

    _cf.apply_translate_mode(st, "online_only")
    with patch.object(T, "_google_translate_once", side_effect=_g), \
            patch.object(T.Translator, "_use_browser", lambda self: False):
        tr1 = T.Translator(dict(st), tm=T.TranslationMemory(db))
        for t in paras[:2]:  # 2/3 khoi da dich roi thi app bi tat giua trang
            tr1.translate_paragraph(t, "en", "vi")
        tr1.tm.close()
        n_before = len(sent)
        tm2 = T.TranslationMemory(db)
        if tm_off:
            tm2.get = lambda *a, **k: None
        tr2 = T.Translator(dict(st), tm=tm2)  # mo lai app: lam lai CA trang theo che do hien tai
        out = os.path.join(TMP, "d2_out_%d.pdf" % tm_off)
        PT.translate_pdf_layout(src, out, tr2, {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                                "glossary": {}, "ocr_dpi": 200})
        tm2.close()
    redo = " ".join(sent[n_before:])
    dd = fitz.open(out)
    txt = " ".join(dd[0].get_text().split())
    dd.close()
    return n_before, redo, txt


try:
    n0, redo, txt = _d2(False)
except Exception as _e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    n0, redo, txt = 0, "EXC " + repr(_e), ""
check("D2a lam lai trang do: chi khoi CHUA dich duoc gui Google (2 khoi da dich = 0 yeu cau)",
      n0 >= 2 and "Macrophages" in redo and "Antibodies" not in redo and "Complement" not in redo, (n0, redo[:300]))
check("D2b trang lam lai van du 3 khoi ban dich (lay tu bo nho dich)", txt.count("VI:") >= 3, txt[:300])
try:
    n0b, redo_b, _ = _d2(True)
except Exception as _e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    n0b, redo_b = 0, "EXC " + repr(_e)
check("D2c (ban hong: tat bo nho dich) -> 2 khoi da dich BI GUI LAI (kiem tra phan biet duoc)",
      "Antibodies" in redo_b and "Complement" in redo_b, redo_b[:300])

# =================================================================== D-N8
print("== D-N8 ==", flush=True)
# =================================================================== D-C0
print("== D-C0 (Word: anh hinh khong cat ngang chu Word; C0 dem dung) ==", flush=True)
import json as _json  # noqa: E402

import fitz  # noqa: E402

from app import word_flow as _W  # noqa: E402


def _rec(i, bb, t, role="body", o=0):
    return {"id": f"r{i}", "key": f"k{i}", "role": role, "bbox": list(bb), "style": {"size": 9}, "flags": [],
            "status": "translated", "src_text": t, "trans_text": t, "order": o}


def _c0_struct():
    # hinh 100..300 x 100..300 (chu GIA LAP, khong lay tu sach); nhan trai HEP 4 dong 68 ky tu chong 60 % (C5 tr.8), nhan duoi ngan chong 25 %,
    # so truc sat mep duoi (chi le 2 pt cham), doan than bai rong ben duoi
    lab1 = "Nhãn hình thử nghiệm dài nằm hẹp bên trái hình gồm bốn dòng chữ / ví dụ giả lập số một"
    recs = [_rec(0, (70, 150, 130, 200), lab1, o=1), _rec(1, (150, 295, 230, 315), "Nhãn dưới hình ngắn", o=2),
            _rec(2, (120, 301, 130, 309), "10", "number", o=3),
            _rec(3, (60, 316.5, 540, 380), "Đoạn thân bài dài bình thường nằm dưới hình, không thuộc hình. " * 2, o=4)]
    return {"pages": {"1": {"size": [595, 842], "records": recs, "graphics": [],
                            "objects": [{"kind": "image", "bbox": [100, 100, 300, 300], "order": 0}]}}}


_st = _c0_struct()
_pl = safe(lambda: _W.plan(_json.loads(_json.dumps(_st))), {"items": []})
_img = [it for it in _pl.get("items", []) if it.get("kind") == "image"]
_par = [" ".join(r["trans_text"] for r in it["recs"]) for it in _pl.get("items", []) if it.get("kind") == "para"]
check("C0a nhan HEP dai 68 ky tu chong 60 % -> vao anh hinh (khong thanh doan Word lap)",
      _img and _img[0]["bbox"][0] <= 70 and not any("Nhãn hình thử" in t for t in _par), (_img and _img[0]["bbox"], _par))
check("C0b nhan ngan chong 25 % -> vao anh hinh", _img and _img[0]["bbox"][3] >= 315
      and not any("Nhãn dưới" in t for t in _par), (_img and _img[0]["bbox"], _par))
check("C0c doan than bai rong KHONG bi hut vao hinh", any("Đoạn thân bài" in t for t in _par), _par)
_c = _img[0].get("crop") if _img else None
check("C0d khung cat anh khong cham chu Word ben duoi (le dung truoc doan than bai)",
      bool(_c) and _c[3] < 316.5 and _c[1] <= _img[0]["bbox"][1], (_c, _img and _img[0]["bbox"]))


def _hy_pdf(path):
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_text((72, 100), "Antibodies called immuno-", fontsize=10)
    pg.insert_text((72, 114), "globulins bind antigen.", fontsize=10)
    d.save(path)
    d.close()


_hp = os.path.join(TMP, "ld_c0_hy.pdf")
_hy_pdf(_hp)
_hs = {"pages": {"1": {"size": [595, 842], "graphics": [], "objects": [],
                       "records": [_rec(0, (70, 90, 300, 120), "Antibodies called immunoglobulins bind antigen.")]}}}
_cov = safe(lambda: _W.pdf_coverage(_json.loads(_json.dumps(_hs)), _hp), {})
check("C0e gach noi NGAT DONG cua dan trang PDF khong tinh la chu thua (C0 = 0)",
      isinstance(_cov, dict) and _cov.get("unaccounted") == 0, _cov)
_hs2 = _json.loads(_json.dumps(_hs))
_hs2["pages"]["1"]["records"][0]["trans_text"] = "Antibodies called immunoglobulins."
_cov2 = safe(lambda: _W.pdf_coverage(_hs2, _hp), {})
check("C0f Word thieu chu that -> C0 van bao (> 0)", isinstance(_cov2, dict) and (_cov2.get("unaccounted") or 0) > 0,
      _cov2)

if sys.platform.startswith("win"):
    import psutil

    from app import ocr_vlm as OV
    from app import perf_policy as PP

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=0x08000000)
    try:
        class _S:
            proc = child

            def alive(self):
                return child.poll() is None

        _orig = OV.live_servers
        OV.live_servers = lambda: [_S()]
        try:
            PP._state["yield"] = None
            PP.set_yield(True)
            n1 = psutil.Process(child.pid).nice()
            PP.set_yield(False)
            n2 = psutil.Process(child.pid).nice()
            PP.set_yield(True)
            n3 = psutil.Process(child.pid).nice()
        finally:
            OV.live_servers = _orig
            PP._state["yield"] = None
        check("N8a Nhuong may -> may chu BELOW_NORMAL ngay", n1 == psutil.BELOW_NORMAL_PRIORITY_CLASS, hex(n1))
        check("N8b Toan luc -> may chu NORMAL ngay", n2 == psutil.NORMAL_PRIORITY_CLASS, hex(n2))
        check("N8c doi lai Nhuong may -> BELOW_NORMAL ngay", n3 == psutil.BELOW_NORMAL_PRIORITY_CLASS, hex(n3))
    finally:
        child.kill()
else:
    print("(D-N8 chi chay tren Windows - bo qua)", flush=True)

# =================================================================== tong
bad = [n for n, ok in R if not ok]
print(f"TONG: {len(R) - len(bad)}/{len(R)} OK", flush=True)
sys.exit(1 if bad else 0)
