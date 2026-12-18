"""1.6.8.6 lane B: loi thuc te + gioi han/de xuat backend.

- Tran ngay: Tiep tuc tay vuot tran co gioi han 1 phien, dung lai + bao
  so lieu; tu day khong dat quyen vuot; snapshot/restore cung ngay.
- CAPTCHA chua tich: verification_timeout, khong tang chuoi chan, cho
  600 s; 429 that van blocked + leo lich.
- Tien do xuat theo khoang (144 khong phai 578) + ETA tu toc do that.
- Xuat lai cache-only tai dung trang da dung (van tay S6), bao cao giong
  ban dung lai, nhanh hon; doi trang thai ban dich -> khong tai dung.
Chay PC, Google/Lens gia, 0 mang that.
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


from app import online_policy as OP  # noqa: E402
from app import volume_budget as vb  # noqa: E402

T0 = 1_800_000_000.0
tmp = tempfile.mkdtemp(prefix="lane_b_")
vb._path_override = os.path.join(tmp, "google_volume.jsonl")

# ---------------------------------------------------------- tran ngay
gate = vb.BudgetGate({}, clock=lambda: T0)
dec = gate.after_page(80, 578, session_chars=260_000, day_chars=260_000)
check("B2 cham tran ngay -> kind day", dec and dec["kind"] == "day", str(dec))
check("B2 Tiep tuc tay duoc", gate.user_continue() is True)
ov = gate.last_override or {}
check("B2 vuot tran co so lieu day du",
      ov.get("day_chars") == 260_000 and ov.get("day_budget") == 250_000
      and ov.get("until_chars") == 360_000, str(ov))
check("B2 trong muc vuot 1 phien -> di tiep",
      gate.after_page(90, 578, session_chars=300_000,
                      day_chars=300_000) is None)
dec2 = gate.after_page(110, 578, session_chars=365_000, day_chars=365_000)
check("B2 het muc vuot -> dung lai o tran ngay (khong vuot ca ngay)",
      dec2 and dec2["kind"] == "day", str(dec2))
# Tu day: khong dat quyen vuot, lan kiem sau dung lai tran ngay.
check("B2 tu day duoc", gate.auto_continue() is True)
check("B2 tu day khong dat vuot tran", gate.last_override is None)
dec3 = gate.after_page(111, 578, session_chars=366_000, day_chars=366_000)
check("B2 sau tu day van vuot tran -> dung lai ngay",
      dec3 and dec3["kind"] == "day", str(dec3))
# Phien cham nhung ngay thuc te da vuot -> cung la vuot tran ro rang.
gate2 = vb.BudgetGate({}, clock=lambda: T0)
d = gate2.after_page(31, 578, session_chars=100_500, day_chars=100_500)
gate2.user_continue()
check("B2 phien cham, ngay chua vuot -> khong vuot tran",
      d and d["kind"] == "session" and gate2.last_override is None)
# Snapshot/restore cung ngay; khac ngay khong mang quyen vuot sang.
vb.reset_session(now=T0)
vb.record_request(12345, now=T0)
snap = gate.snapshot()
gate3 = vb.BudgetGate({}, clock=lambda: T0)
check("B2 restore cung ngay", gate3.restore(snap) is True
      and vb.session_totals()["chars"] >= 12345)
gate4 = vb.BudgetGate({}, clock=lambda: T0 + 3 * 86400)
check("B2 restore khac ngay bi tu choi", gate4.restore(snap) is False)

# ---------------------------------------------------------- CAPTCHA chua tich
class _Block:
    def __init__(self):
        self.rem = 0.0

    def is_blocked(self, p):
        return self.rem > 0

    def remaining(self, p):
        return self.rem

    def clear(self, p):
        self.rem = 0.0


class StubTr:
    def __init__(self):
        self.settings = {"online_only": True,
                         "offline_fallback_policy": "wait"}
        self.verification_deferred = False
        self.verification_timed_out = False
        self.browser_verification_active = False
        self.cooldown = _Block()
        self.browser_block = _Block()
        self.provider_notices = {}
        self.statuses = []
        self.on_online_status = lambda info: self.statuses.append(dict(info))
        self._net_fail_exc = False
        self.should_stop = lambda: False

    def _provider_chain(self):
        return ["google", "argos"]

    def clear_verification_defer(self):
        self.verification_deferred = False
        return True

    def google_window_state(self):
        return None


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def mk():
    tr = StubTr()
    pol = OP.OnlinePolicy(tr)
    clock = Clock()
    pol.now, pol.sleep = clock.now, clock.sleep
    return tr, pol, clock


tr, pol, clock = mk()
tr.verification_timed_out = True
tr.browser_block.rem = 600.0
r = pol.classify(["google: hết thời gian chờ xác minh"])
check("B3 het gio chua tich -> verification_timeout",
      r == "verification_timeout", r)
txt = pol.notice("verification_timeout", clock.t + 600)
check("B3 cau bao dung su that (chua tich, khong phai chan them)",
      "chưa được tích" in txt and "không phải Google chặn thêm" in txt, txt)
check("B3 khoang cho = khoa cua so 600s, khong leo lich",
      600.0 <= pol.next_probe_gap("verification_timeout") <= 601.0,
      str(pol.next_probe_gap("verification_timeout")))
# Gate: 3 lan het gio chua tich lien tiep, chuoi chan khong tang.
calls = {"n": 0}


def probe_timeout():
    calls["n"] += 1
    if calls["n"] <= 2:
        tr.browser_block.rem = 600.0
        raise RuntimeError("Google hết thời gian chờ xác minh (600s)")
    tr.verification_timed_out = False
    tr.browser_block.rem = 0.0
    return "Bản dịch"


t0 = clock.t
verdict, out = pol.gate("The heart pumps blood.", "en", "vi",
                        ["google: hết thời gian chờ xác minh"],
                        probe_timeout)
waits = [s for s in tr.statuses if s["state"] == "waiting"]
check("B3 gate dich tiep sau khi tich", verdict == "online"
      and out == "Bản dịch", f"{verdict} {out!r}")
check("B3 moi lan cho deu verification_timeout",
      waits and all(w["reason"] == "verification_timeout" for w in waits),
      str([w["reason"] for w in waits]))
check("B3 chuoi chan khong tang vi o chua tich",
      pol._blocked_streak == 0 and pol.blocked_waits == 0,
      f"streak={pol._blocked_streak} waits={pol.blocked_waits}")
print(f"INFO B3 waits={len(waits)} elapsed={clock.t - t0:.0f}s")
# 429 that kem theo -> blocked, chuoi tang.
tr, pol, clock = mk()
tr.verification_timed_out = True
tr.cooldown.rem = 600.0
r = pol.classify(["google: HTTP 429"])
check("B3 429 that -> blocked", r == "blocked", r)
check("B3 lich chan that van 1800s dau",
      pol.next_probe_gap("blocked") == 1800.0)

# ---------------------------------------------------------- tien do + ETA
from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402

app = object.__new__(G.App)
app._lang = "vi"
app.t = lambda key, **kw: i18n.get("vi", key, **kw)
st = {"page": (0, 0), "sel": list(range(144))}
txt = app._export_progress_text("sach-vi.pdf", 50, 578, None, st)
check("B1 mau so tien do = khoang xuat 144, khong phai 578",
      "/144" in txt and "578" not in txt, txt)
st2 = {"page": (0, 0), "sel": list(range(144)),
       "eta_t0": time.monotonic() - 20, "eta_d0": 0}
txt2 = app._export_progress_text("sach-vi.pdf", 10, 578, None, st2)
check("B1 ETA hien tu toc do that (10 trang/20s -> con ~4 phut)",
      "còn khoảng" in txt2, txt2)
st3 = {"page": (0, 0), "sel": list(range(144))}
txt3 = app._export_progress_text("sach-vi.pdf", 1, 578, None, st3)
check("B1 chua du du lieu thi khong doan ETA", "còn khoảng" not in txt3, txt3)

# ---------------------------------------------------------- tai dung trang
try:
    import pymupdf as fitz
except ImportError:
    import fitz
from app import config  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

src = os.path.join(tmp, "book.pdf")
doc = fitz.open()
for i in range(12):
    pg = doc.new_page(width=595, height=842)
    for j in range(16):
        pg.insert_text(
            (60, 80 + j * 40),
            f"Page {i + 1} line {j + 1} immunology dose 500 mg every "
            f"8 hours in patients with severe infection today.",
            fontsize=11)
    pg.draw_rect(fitz.Rect(60, 760, 260, 810), color=(0, 0, 1), width=1.5)
doc.save(src)
doc.close()


class FakeTr:
    settings = {"online_only": True}
    _book_id = "bk-test-lane-b"

    def __init__(self):
        self.calls = 0

    def translate_paragraph(self, text, src_, dst, glossary=None,
                            specialty="general"):
        self.calls += 1
        return "[VI] " + text

    def translate_text(self, text, src_, dst, glossary=None,
                       specialty="general"):
        return self.translate_paragraph(text, src_, dst, glossary, specialty)


opts = {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
        "glossary": {}, "ocr_dpi": 150, "_cache_only": True,
        "picture_text_redraw": False, "page_range": "1-12"}
tr1 = FakeTr()
t_start = time.time()
rep1 = translate_pdf_layout(src, os.path.join(tmp, "out1.pdf"), tr1,
                            dict(opts), os.environ.get("SD_TESS"))
t1 = time.time() - t_start
tr2 = FakeTr()
t_start = time.time()
rep2 = translate_pdf_layout(src, os.path.join(tmp, "out2.pdf"), tr2,
                            dict(opts), os.environ.get("SD_TESS"))
t2 = time.time() - t_start
print(f"INFO B1 export1={t1:.2f}s reused={rep1.get('pages_reused')} "
      f"export2={t2:.2f}s reused={rep2.get('pages_reused')} "
      f"calls1={tr1.calls} calls2={tr2.calls}")
check("B1 xuat lai tai dung du 12 trang da dung",
      rep2.get("pages_reused") == 12, str(rep2.get("pages_reused")))
check("B1 xuat lai 0 lan goi dich", tr2.calls == 0, str(tr2.calls))
check("B1 bao cao trang tai dung giong ban dung lai",
      rep1.get("translated_blocks") == rep2.get("translated_blocks")
      and rep1.get("flag_marks", 0) == rep2.get("flag_marks", 0)
      and len(rep1.get("warnings") or []) == len(rep2.get("warnings") or []),
      f"{rep1.get('translated_blocks')}/{rep2.get('translated_blocks')} "
      f"flag {rep1.get('flag_marks')}/{rep2.get('flag_marks')} "
      f"warn {len(rep1.get('warnings') or [])}/"
      f"{len(rep2.get('warnings') or [])}")
d1, d2 = fitz.open(os.path.join(tmp, "out1.pdf")), \
    fitz.open(os.path.join(tmp, "out2.pdf"))
check("B1 noi dung 2 ban xuat giong nhau",
      len(d1) == len(d2) == 12
      and all(d1[i].get_text("text") == d2[i].get_text("text")
              for i in range(12)))
ann1 = sum(len(list(d1[i].annots() or [])) for i in range(12))
ann2 = sum(len(list(d2[i].annots() or [])) for i in range(12))
check("B1 chu thich vang giu nguyen khi tai dung", ann1 == ann2,
      f"{ann1}/{ann2}")
d1.close()
d2.close()
check("B1 xuat lai nhanh hon dung lai", t2 < t1, f"{t1:.2f} -> {t2:.2f}")
# 1.6.8.7: khoa tai dung KHONG con theo trang thai TM/edits toan cuc
# (mtime/size doi moi lan luu lam vo nho moi trang -> xuat-ngay lan dau
# dung lai ca khoang ~800 s). Ghi rac vao file DB khong doi ban dich
# nao thi trang nho van dung: tai dung du 12, 0 lan goi. Ban sua tay
# moi/xoa va doan giu goc nay co ban dich duoc kiem tung doan khi tai
# dung (_pbc_delta_valid, hoi quy test_fix1687_lane_a + cong Roitt
# p36/p88), khong phuc vu trang cu o cac truong hop do.
with open(config.CACHE_DB, "ab") as fh:
    fh.write(b"x")
tr3 = FakeTr()
rep3 = translate_pdf_layout(src, os.path.join(tmp, "out3.pdf"), tr3,
                            dict(opts), os.environ.get("SD_TESS"))
check("B1 trang thai DB toan cuc doi khong vo nho trang (1.6.8.7)",
      rep3.get("pages_reused") == 12 and tr3.calls == 0,
      f"reused={rep3.get('pages_reused')} calls={tr3.calls}")

# ---- Mo rong 1.6.8.6: S3/S5/S7/S8/S9/S11 + gioi han + de xuat + dong bang
import shutil

from app import lane_b_extras as LX
from app import slow_pace as SP

check("S11 mac dinh than trong 12/10",
      SP.level_of({}) == "careful" and SP.LEVELS["careful"] == (12.0, 10.0))
check("S11 nhanh hon chi khi chon 8/7",
      SP.level_of({"slow_pace_level": "faster"}) == "faster"
      and SP.LEVELS["faster"] == (8.0, 7.0))
check("S11 muc la -> than trong", SP.level_of({"slow_pace_level": "x"}) == "careful")

# S3: prepare chay trong luc cho nhip, khong keo dai khoang cho
from app.google_batch import RequestPace

_now = [0.0]
_pace = RequestPace(clock=lambda: _now[0],
                    sleep=lambda s: _now.__setitem__(0, _now[0] + s))
_pace.set_gap(5.0)
_prepped = []
_pace.prepare = lambda: _prepped.append(1)
with _pace.turn():
    pass
with _pace.turn():
    pass
import time as _time

_time.sleep(0.3)
check("S3 chuan bi trang ke trong luc cho nhip", len(_prepped) == 1,
      str(_prepped))
from app.pdf_tools import pdf_page_text, prepare_page

_t0 = _time.time()
prepare_page(src, 1)
_a = pdf_page_text(src, 1)
_t1 = _time.time()
_b = pdf_page_text(src, 1)
check("S3 nho dem doc trang dung ket qua", _a == _b and bool(_a),
      f"prep+doc {_t1 - _t0:.3f}s")

# S5: nho dem cat hinh Word + chuan bi song song
from app import word_flow as WF

_doc = fitz.open(src)
_c1 = WF._crop_png(_doc, 1, [50, 50, 300, 200], dpi=100)
_h0 = WF.crop_cache_stats["hit"]
_c2 = WF._crop_png(_doc, 1, [50, 50, 300, 200], dpi=100)
check("S5 cat hinh lan 2 tu nho dem, giong het",
      _c1 == _c2 and WF.crop_cache_stats["hit"] == _h0 + 1)
_doc.close()
_items = [{"kind": "image", "page": i + 1, "bbox": [50, 50, 300, 200]}
          for i in range(4)]
_t0 = _time.time()
_npre = WF.prefetch_crops(src, None, _items, dpi=100)
check("S5 chuan bi song song 4 hinh", _npre == 4,
      f"{_npre} trong {_time.time() - _t0:.2f}s")

# S7: kiem font re hon - chu moi trang, pixel mau <=16
from app.exporter import subset_fonts_file

_sub = os.path.join(tmp, "subset.pdf")
shutil.copyfile(src, _sub)
_t0 = _time.time()
_res = subset_fonts_file(_sub)
check("S7 subset font khong hong file",
      _res["status"] in ("ok", "khong_can", "khong_nho_hon"),
      f"{_res} {_time.time() - _t0:.2f}s")
check("S7 pixel mau <=16 trang",
      _res.get("pixel_verified_pages", 0) <= 16, str(_res))

# S8: dai anh bia ghep 1 nhom (duong ghi PDF da co B3) - do nhom
from app.pdf_translate import _pic_strip_groups

_strip = os.path.join(tmp, "strip.pdf")
_d = fitz.open()
_pg = _d.new_page(width=595, height=842)
for _i in range(14):
    _pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 40))
    _pix.clear_with(180 + _i)  # moi dai 1 anh rieng nhu bia that
    _pg.insert_image(fitz.Rect(0, _i * 60, 595, _i * 60 + 60),
                     pixmap=_pix)
_d.save(_strip)
_d.close()
_d = fitz.open(_strip)
_groups = _pic_strip_groups(_d[0], _d[0].get_images(full=True))
check("S8 14 dai anh bia ghep 1 nhom", len(_groups) == 1
      and len(_groups[0]) == 14, str([len(g) for g in _groups]))
_d.close()

# S9: tu dong hop chi khi xac nhan da qua tich
from app.gui import App

check("S9 result/loading -> tu dong",
      App._verify_auto_close_ready("result")
      and App._verify_auto_close_ready("loading"))
check("S9 captcha/khong biet -> giu hop",
      not App._verify_auto_close_ready("captcha")
      and not App._verify_auto_close_ready(None))

# Tu dien Sach 1 / Sach 2 tach khoa; chuong cung cuon chung khoa
check("Gioi han Sach 1 khac Sach 2",
      App._book_key("Sach 1.pdf") != App._book_key("Sach 2.pdf"),
      f"{App._book_key('Sach 1.pdf')} / {App._book_key('Sach 2.pdf')}")
check("Chuong cung cuon chung khoa",
      App._book_key("Roitt chuong 1.pdf") == App._book_key("Roitt - Chapter 2.pdf"))

# Caption sat hinh
_cap_items = [
    {"kind": "image", "page": 1, "bbox": [0, 0, 10, 10]},
    {"kind": "para", "page": 1, "recs": [{"trans_text": "KT specific"}]},
    {"kind": "para", "page": 1,
     "recs": [{"trans_text": "Hình 2.19. Chú thích hình."}]},
]
from collections import Counter

_st = Counter()
WF._caption_adjacency(_cap_items, _st)
check("Word caption ngay sau hinh",
      _cap_items[1]["recs"][0]["trans_text"].startswith("Hình")
      and _st["caption_adjacency"] == 1)

# Font doan nhieu dau: ty le muc lon hon -> co uoc nho hon (khong 1,3x)
from app.pdf_translate import _src_line_pt, _text_ink_extent

_top, _bot = _text_ink_extent("miễn dịch học ứng dụng")
check("Font nhieu dau ty le muc >=0.9 em", _top + _bot >= 0.9,
      f"{_top}+{_bot}")

# Uoc luong truoc dot + lich nhieu ngay + bao cao phien
_est = LX.estimate_job(pages=578, slow_pace=True, day_used=200000)
check("Uoc luong trang/ky tu/luot/ngay",
      _est["pages"] == 578 and _est["chars"] > 1900000
      and _est["calls"] > 500 and _est["days"] >= 8, str(_est))
check("Uoc luong canh bao vuot ngan sach ngay con lai",
      _est["exceeds_day_remaining"] and _est["day_remaining"] == 50000)
check("Lich nhieu ngay tu dich tiep",
      len(_est["schedule"]) == _est["days"]
      and all(s["auto_continue"] for s in _est["schedule"]))
_sr = LX.session_report(_est, done_pages=144, total_pages=578)
check("Bao cao phien", _sr["done_pages"] == 144)

# Office uoc luong trang + nghi trong file
import zipfile as _zf

_docx = os.path.join(tmp, "big.docx")
with _zf.ZipFile(_docx, "w") as _z:
    _z.writestr("word/document.xml",
                "<w:document>" + "<w:p><w:r><w:t>x</w:t></w:r></w:p>" * 800
                + "</w:document>")
check("Office uoc luong trang docx 800 doan = 20 trang",
      LX.estimate_office_pages(_docx) == 20,
      str(LX.estimate_office_pages(_docx)))

# Preflight: hong/xoay/mat khau
_bad = os.path.join(tmp, "bad.pdf")
open(_bad, "wb").write(b"not a pdf")
check("Preflight file hong", LX.preflight(_bad)["damaged"])
_rot = os.path.join(tmp, "rot.pdf")
_d = fitz.open()
_p = _d.new_page()
_p.insert_text((72, 72), "Hello rotated page text here for testing.")
_p.set_rotation(90)
_d.save(_rot)
_d.close()
check("Preflight trang xoay", LX.preflight(_rot)["rotated_pages"] == 1,
      str(LX.preflight(_rot)))

# Sao luu xoay vong + khoi phuc mot cham
import sqlite3 as _sq

_bdir = os.path.join(tmp, "appdata")
os.makedirs(_bdir)
for _name in LX.BACKUP_FILES:
    _con = _sq.connect(os.path.join(_bdir, _name))
    _con.execute("CREATE TABLE t (x TEXT)")
    _con.execute("INSERT INTO t VALUES ('v1')")
    _con.commit()
    _con.close()
_bk = LX.backup_databases(_bdir, today="2026-12-17")
check("Sao luu TM+ban sua", _bk["created"] and len(_bk["files"]) == 2,
      str(_bk))
_bk2 = LX.backup_databases(_bdir, today="2026-12-17")
check("Sao luu cung ngay khong lam lai", not _bk2["created"])
_con = _sq.connect(os.path.join(_bdir, "translate_cache.db"))
_con.execute("UPDATE t SET x='v2'")
_con.commit()
_con.close()
_restored = LX.restore_backup(_bdir, _bk["dir"])
_con = _sq.connect(os.path.join(_bdir, "translate_cache.db"))
_val = _con.execute("SELECT x FROM t").fetchone()[0]
_con.close()
check("Khoi phuc mot cham ve ban sao luu",
      len(_restored) == 2 and _val == "v1", f"{_restored} {_val}")

# Bao cao chat luong / preset / hang doi / nho cai dat / changelog
_qr = LX.quality_report(pages=[{"failed_paras": 2, "needs_review": 1,
                                "low_words": ["a"], "warnings": ["w1"]}],
                        calls={"google": 10}, phase_times={"write": 3.5})
check("Bao cao chat luong 1 trang",
      _qr["kept_original_segments"] == 2 and _qr["calls"]["google"] == 10)
_pre = LX.apply_preset({"slow_pace_long_book": False, "keep": 1}, "medical")
check("Preset y khoa", _pre["specialty"] == "medical"
      and _pre["slow_pace_long_book"] and _pre["keep"] == 1)
check("Hang doi uu tien on dinh",
      LX.order_queue(["a", "b", "c"], {"c": 5, "a": 5}) == ["a", "c", "b"])
_store = LX.remember_file_settings({}, src, {"src_lang": "en",
                                             "dst_lang": "vi"})
check("Nho cai dat theo file",
      LX.recall_file_settings(_store, src).get("src_lang") == "en")
check("Changelog ban moi 1 lan",
      bool(LX.changelog_for("1.6.8.6", "1.6.8.5"))
      and not LX.changelog_for("1.6.8.6", "1.6.8.6"))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
