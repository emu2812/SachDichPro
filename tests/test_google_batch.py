# B-section ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on 2026-11-24
# (source: tests/test_google_batching.py).
"""fix45 - gop lo Google ca trang (port VI-Translate translate_many /
RequestPace / BatchMismatchError, commit 92235db, AGPL-3.0).

  B  GoogleBatcher (cac test cua VI tests/test_google_batching.py, chuyen
     sang transport ``send`` cua SachDich)
  S  sentinel: lo bi gop / tach dong / dao dong -> KHONG bao gio gan nham
  T  Translator: so request moi trang truoc/sau, TM khong gui, 429 ->
     cho xac minh trong cua so -> dich tiep, het 600s -> cooldown + chuyen
     dich vu (khong doi lan 2), loi mang giua lo -> duong tung dong,
     ket qua GIONG HET duong tung dong
  P  trang PDF that (tests/real/real_book.pdf): ket qua giong het + so request

Chay: python tests/test_google_batch.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile
from urllib.parse import quote_plus

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from app import config as _cfg  # noqa: E402
from app import google_batch as GBt  # noqa: E402
from app import google_browser as GB  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {detail}")


NOPACE = GBt.RequestPace(sleep=lambda _s: None)


def line_by_line(text):
    """Nhu Google: dich tung dong rieng, giu xuong dong."""
    return "\n".join(f"vi:{ln}" if ln.strip() else ln for ln in text.split("\n"))


class Fake:
    def __init__(self, answer):
        self.answer = answer
        self.sent = []

    def __call__(self, text):
        self.sent.append(text)
        return self.answer(text)


def batcher(answer):
    f = Fake(answer)
    return GBt.GoogleBatcher(send=f, pace=NOPACE), f


# ---------------------------------------------------------------- B
b, g = batcher(line_by_line)
segs = [f"Paragraph {n} of the page." for n in range(30)]
check("B1 30 doan 1 trang = 1 request", b.translate_many(segs) == [f"vi:{s}" for s in segs] and len(g.sent) == 1,
      f"{len(g.sent)} req")

b, g = batcher(line_by_line)
segs = [f"Sentence {n} " + "word " * 150 for n in range(40)]
ans = b.translate_many(segs)
check("B2 khong request nao vuot 5000 byte URL", len(g.sent) > 1
      and all(len(quote_plus(q)) <= GBt.GoogleBatcher.BATCH_QUERY_BYTES for q in g.sent)
      and ans == [f"vi:{s.strip()}" for s in segs], f"{len(g.sent)} req")

b, g = batcher(line_by_line)
_vi = [f"Đoạn {n}: " + "rủi ro thanh khoản " * 110 for n in range(4)]
_groups = list(b._batches(_vi))
_ans = b.translate_many(_vi)
check("B3 tieng Viet do theo byte da ma hoa URL (4 doan ~3900 byte -> 4 nhom rieng; moi doan "
      "di duong tung dong = 4 request nhu VI)", len(_groups) == 4 and all(a is None for a in _ans)
      and g.sent == [], f"groups={len(_groups)} sent={len(g.sent)} bytes={len(quote_plus(_vi[0]))}")

b, g = batcher(line_by_line)
ans = b.translate_many(["First.", "Broken\nline", "Last."])
# FIXT-4 (4 file Office that cua user): doan nhieu dong (chi "\n", khong dong trong) DI CHUNG lo -
# Google dich tung dong va giu xuong dong, nen doan k dong lay dung k dong tra loi.
check("B4 doan co xuong dong -> di chung lo, dung so dong (FIXT-4), ca 3 doan 1 request",
      ans[1] == "vi:Broken\nvi:line" and ans[0] == "vi:First." and ans[2] == "vi:Last." and len(g.sent) == 1, f"{ans} {len(g.sent)}")
b, g = batcher(line_by_line)
ans = b.translate_many(["First.", "Broken\r\nline", "Last."])
check("B4b xuong dong kieu khac (\\r) -> van de duong tung dong (None)",
      ans[1] is None and ans[0] == "vi:First." and ans[2] == "vi:Last." and len(g.sent) == 1, f"{ans} {len(g.sent)}")

b, g = batcher(line_by_line)
ans = b.translate_many(["Header", "Body", "Body", "Header"])
check("B5 doan lap chi gui 1 lan", ans == ["vi:Header", "vi:Body", "vi:Body", "vi:Header"]
      and g.sent == ["Header\n\nBody"], repr(g.sent))


def merge_run_on(text):
    return line_by_line(text).replace("vi:Run on\n\n", "vi:Run on ")


b, g = batcher(merge_run_on)
segs = [f"Sentence {n}." for n in range(32)]
segs[20] = "Run on"
ans = b.translate_many(segs)
wrong = [(a, s) for a, s in zip(ans, segs) if a is not None and a != f"vi:{s}"]
check("B6 1 doan dinh dong sau -> chi hong nua lo cua no, khong gan nham, < 16 request",
      wrong == [] and len(g.sent) < 16 and ans[20] is None, f"wrong={wrong[:2]} req={len(g.sent)}")

b, g = batcher(lambda t: " ".join(f"vi:{ln}" for ln in t.split("\n") if ln))
segs = [f"Sentence {n}." for n in range(40)]
ans = b.translate_many(segs)
check("B7 dich vu mat xuong dong -> ngung gop sau 3 lo hong, phan con lai de duong tung dong",
      all(a is None for a in ans) and len(g.sent) == GBt.GoogleBatcher.BATCH_MISSES_ALLOWED, f"{len(g.sent)} req")


def big_fail(text):
    tr = line_by_line(text)
    if len(text.split("\n\n")) > 8:
        tr = tr.replace("\n", " ")
    return tr


b, g = batcher(big_fail)
ok = True
for page in range(4):
    segs = [f"Page {page}, sentence {n}." for n in range(16)]
    ok = ok and b.translate_many(segs) == [f"vi:{s}" for s in segs]
check("B8 1 lo hong cuc bo khong tat cac lo sau", ok and len(g.sent) == 12, f"{len(g.sent)} req")

state = {"n": 0}


def block_second(text):
    state["n"] += 1
    if state["n"] == 1:
        return line_by_line(text)
    raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")


b, g = batcher(block_second)
segs = [f"Sentence {n} " + "word " * 150 for n in range(40)]
ans = b.translate_many(segs)
ok_t = [a for a in ans if isinstance(a, str)]
refused = [a for a in ans if isinstance(a, T.RateLimitedError)]
check("B9 bi chan giua chung -> dung gui ngay, phan con lai mang loi (de duong tung dong)",
      ok_t and len(ok_t) + len(refused) == 40 and len(g.sent) == 2, f"{len(ok_t)}+{len(refused)} req={len(g.sent)}")

check("B10 result_lines bo dong trong + ky tu dieu khien",
      GBt.result_lines("vi:One\n\n\x07vi:Two\n  \nvi:Three") == ["vi:One", "vi:Two", "vi:Three"])

p = GBt.RequestPace(clock=lambda: 0.0, sleep=lambda s: slept.append(s))
slept = []
with p.turn():
    pass
with p.turn():
    pass
check("B11 RequestPace: request thu 2 doi GAP=5 s sau request truoc", slept == [5.0], repr(slept))

# ---------------------------------------------------------------- S (sentinel)


def swap_2_3(text):
    lines = line_by_line(text).split("\n\n")
    if len(lines) >= 4:
        lines[2], lines[3] = lines[3], lines[2]
    return "\n\n".join(lines)


b, g = batcher(swap_2_3)
segs = [f"Dose {n * 5 + 5} mg twice daily." for n in range(8)]
ans = b.translate_many(segs)
wrong = [(a, s) for a, s in zip(ans, segs) if a is not None and a != f"vi:{s}"]
check("S1 Google dao 2 dong (cung so dong) co so lieu -> phat hien, KHONG gan nham", wrong == [], repr(wrong[:2]))


def merge_and_split(text):
    lines = line_by_line(text).split("\n\n")
    if len(lines) >= 4:
        lines[1] = lines[1] + " " + lines[2]           # gop 1+2
        lines[2] = "vi:Extra 99 line"                   # tach ra 1 dong la
    return "\n\n".join(lines)


b, g = batcher(merge_and_split)
segs = [f"Step {n}: give {n + 1} tablets." for n in range(6)]
ans = b.translate_many(segs)
wrong = [(a, s) for a, s in zip(ans, segs) if a is not None and a != f"vi:{s}"]
check("S2 gop+tach trong cung lo (so dong khong doi) -> chu so lech -> chia doi, KHONG gan nham",
      wrong == [], repr(wrong[:2]))

b, g = batcher(line_by_line)
segs = ["Giá 1,000 đồng.", "Liều 2.5 mg."]
g.answer = lambda t: t.replace("1,000", "1.000").replace("2.5", "2,5").replace("Giá", "vi:Giá").replace("Liều", "vi:Liều")
ans = b.translate_many(segs)
check("S3 dinh dang so theo ngon ngu (1,000 -> 1.000; 2.5 -> 2,5) KHONG bi coi la lech", ans[0] and ans[1]
      and "1.000" in ans[0] and "2,5" in ans[1], repr(ans))

# ---------------------------------------------------------------- T (Translator)


class Worker:
    calls = []
    mode = "ok"

    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        Worker.calls.append(text)
        if Worker.mode == "verify_then_ok" and len(Worker.calls) == 1:
            Worker.verified = True  # cua so hien CAPTCHA, user tich, roi tra ket qua
        if Worker.mode == "timeout" and "\n\n" in text:
            raise GB.GoogleBrowserTimeoutError("het 600s")
        if Worker.mode == "net_batch" and "\n\n" in text:
            raise RuntimeError("Google trả HTTP 503")
        return line_by_line(text)

    def is_open(self):
        return self.alive

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk(batch=True):
    st = {"translate_delay": 0, "google_batch": batch, "translate_provider": "google"}
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                      browser_client_factory=Worker)
    tr._browser_unavailable = False
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=NOPACE)
    return tr


PAGE = [f"The patient received {n + 1} doses of the drug on day {n + 2}." for n in range(30)]


def run_page(tr, paras):
    T.Translator.prefetch_google(tr, paras, "en", "vi")
    return [tr.translate_paragraph(p, "en", "vi") for p in paras]


Worker.calls, Worker.mode = [], "ok"
base_out = run_page(mk(batch=False), PAGE)
n_line = len(Worker.calls)
Worker.calls = []
batch_out = run_page(mk(batch=True), PAGE)
n_batch = len(Worker.calls)
check("T1 so request 1 trang 30 dong: tung dong 30 -> gop lo 1; ket qua GIONG HET",
      n_line == 30 and n_batch == 1 and batch_out == base_out, f"{n_line} -> {n_batch}")

tr = mk()
tr.tm.put(PAGE[0], "DA CO", "en", "vi", "general", None, False, "google")
Worker.calls = []
out = run_page(tr, PAGE[:5])
check("T2 dong da co trong TM khong gui lai", out[0] == "DA CO" and len(Worker.calls) == 1
      and PAGE[0] not in Worker.calls[0], f"{len(Worker.calls)}")

Worker.calls, Worker.mode, Worker.verified = [], "verify_then_ok", False
out = run_page(mk(), PAGE)
check("T3 Google doi xac minh trong lo -> user tich -> dich tiep CA TRANG, khong request thua",
      Worker.verified and len(Worker.calls) == 1 and out == base_out, f"{len(Worker.calls)}")

# N4 (2026-11-24): MyMemory bo han. UIC: LibreTranslate da AN HOAN TOAN (online
# chi Google) -> dich vu ke tiep = Dich offline o che do (2) "Online, dich offline
# khi Google loi" + chinh sach "offline" (gia lap bo dich; Libre bi tripwire).
_orig_lb, _orig_ag, _orig_av = T._libre_translate, T._argos_translate, T.Translator.__dict__["_argos_available"]


def _libre_trip(*a, **k):
    raise AssertionError("TRIPWIRE: LibreTranslate da an - khong duoc goi")


T._libre_translate = _libre_trip
T._argos_translate = lambda text, src, dst, terms=None: "MM " + text
T.Translator._argos_available = staticmethod(lambda: True)
_prev_oo = _cfg._ONLINE_ONLY[0]
try:
    Worker.calls, Worker.mode = [], "timeout"
    tr = mk()
    tr.settings["libretranslate_url"] = "https://libre.tu-host.local"
    _cfg.apply_translate_mode(tr.settings, "online_ask_offline")
    tr.settings["offline_fallback_policy"] = "offline"
    out = run_page(tr, PAGE[:6])
    check("T4 het 600s cho xac minh trong lo -> chan Google (trong bo nho phien trinh duyet, KHONG ghi dia - VI NetworkBlock rieng), KHONG doi them, chuyen dich vu ke tiep (offline)",
          len(Worker.calls) == 1 and tr.browser_block.is_blocked("google") and not tr.cooldown.is_blocked("google")
          and all(o.startswith("MM ") for o in out),
          f"calls={len(Worker.calls)} out0={out[0][:20]!r}")
    check("T4b nguoi dung duoc bao het thoi gian cho (errors)",
          any("hết thời gian chờ xác minh" in e for e in tr.stats["errors"]), repr(tr.stats["errors"][:2]))
finally:
    T._libre_translate, T._argos_translate, T.Translator._argos_available = _orig_lb, _orig_ag, _orig_av
    _cfg.set_online_only(_prev_oo)

Worker.calls, Worker.mode = [], "net_batch"
out = run_page(mk(), PAGE[:6])
check("T5 loi mang/503 o lo -> duong tung dong dich du, ket qua giong het",
      out == base_out[:6] and len(Worker.calls) == 1 + 6, f"calls={len(Worker.calls)}")

Worker.calls, Worker.mode = [], "ok"
tr = mk()
tr.verification_deferred = True
T.Translator.prefetch_google(tr, PAGE, "en", "vi")
check("T6 user da bam 'De sau' -> khong gop lo Google (khong goi)", Worker.calls == [] and not tr._google_prefetch)

tr = mk()
tr.cooldown.mark_blocked("google")
T.Translator.prefetch_google(tr, PAGE, "en", "vi")
check("T7 Google dang cooldown -> khong gop lo (duong tung dong tu thu 1 lan nhu cu)", Worker.calls == [])

tr = mk()
tr.settings["offline_only"] = True
tr._argos_available = lambda: True
T.Translator.prefetch_google(tr, PAGE, "en", "vi")
check("T8 che do chi offline -> khong goi Google", Worker.calls == [])

Worker.calls = []
tr = mk()
tr.settings["medical_glossary"] = True
paras = ["Give 5 mg of warfarin daily.", "Check blood pressure in mmHg."]
o_b = run_page(tr, paras)
Worker.calls = []
tr2 = mk(batch=False)
tr2.settings["medical_glossary"] = True
o_l = run_page(tr2, paras)
check("T9 bao ve thuat ngu y khoa: text gui trong lo = text duong tung dong, ket qua giong het", o_b == o_l, repr(o_b))

# ---------------------------------------------------------------- P (trang PDF that)
try:
    import fitz

    from app import pdf_translate as P

    src_pdf = os.path.join(os.path.dirname(__file__), "real", "real_book.pdf")
    res = {}
    for mode in (False, True):
        Worker.calls, Worker.mode = [], "ok"
        tr = mk(batch=mode)
        out_pdf = os.path.join(tempfile.mkdtemp(), "o.pdf")
        P.translate_pdf_layout(src_pdf, out_pdf, tr, {"src_lang": "en", "dst_lang": "vi", "overwrite": True},
                               tesseract_cmd="tesseract")
        d = fitz.open(out_pdf)
        res[mode] = ([pg.get_text("text") for pg in d], len(Worker.calls))
    check("P1 real_book.pdf: noi dung PDF xuat ra GIONG HET duong tung dong",
          res[True][0] == res[False][0], "")
    check("P2 real_book.pdf: so request Google giam (tung dong -> gop lo)",
          res[True][1] < res[False][1], f"{res[False][1]} -> {res[True][1]}")
    print(f"   real_book.pdf requests: per-line {res[False][1]} -> batched {res[True][1]}")
except Exception as e:  # noqa: BLE001
    check("P1/P2 real_book.pdf chay duoc", False, f"{type(e).__name__}: {e}")

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}" if not failed else f"\nFAILED {len(failed)}: {failed}")
sys.exit(1 if failed else 0)
