"""wintest (H6): dich THAT (khong bo dich gia) tren trang that, do chat luong.

python wintest/real_translate.py <arm> <in.pdf> <out_dir>
  arm = chain    : cai dat mac dinh cua app (Google qua trinh duyet/m -> thong bao N3 -> offline;
                   MyMemory da bo hoan toan - N4)
        offline  : offline_only (doi chung, khong mang)

Ghi <out_dir>/<ten>.<arm>.pdf + .json: giay, so lan goi tung nha cung cap
(ok / loi), last_provider, stats loi (da gop), bao cao app (coverage, doan
chua dich), va KIEM TRA THUAT NGU: moi "token can giu nguyen" o ban goc (so +
don vi lieu: "5 mg", "140/90 mmHg"; ma ICD "I10", "ICD-10"; viet tat IN HOA
2-6 chu: "ACE", "BNP", "IgA"; ten thuoc trong tu dien y khoa cua app) phai co
mat nguyen van o ban dich -> liet ke token bi mat/bi doi. Trang scan: ban goc
lay tu lop chu OCR an trong file ra (app ghi lai), khong co thi tu lop chu goc.
"""
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
arm, pdf, outd = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
os.makedirs(outd, exist_ok=True)
_home = tempfile.mkdtemp(prefix="wt_real_")
for k in ("APPDATA", "LOCALAPPDATA"):
    os.environ[k] = _home
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import fitz  # noqa: E402

from app import config  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

calls = {}


def _wrap(name):
    fn = getattr(T, name)

    def w(*a, **k):
        c = calls.setdefault(name, {"ok": 0, "err": {}})
        try:
            r = fn(*a, **k)
            c["ok"] += 1
            return r
        except Exception as e:  # noqa: BLE001
            key = type(e).__name__
            c["err"][key] = c["err"].get(key, 0) + 1
            raise

    setattr(T, name, w)


for n in ("_google_translate", "_argos_translate"):
    if hasattr(T, n):
        _wrap(n)
_orig_browser = T.Translator._google_translate_via_browser


def _browser(self, *a, **k):
    c = calls.setdefault("google_browser", {"ok": 0, "err": {}})
    try:
        r = _orig_browser(self, *a, **k)
        c["ok"] += 1
        return r
    except Exception as e:  # noqa: BLE001
        c["err"][type(e).__name__] = c["err"].get(type(e).__name__, 0) + 1
        raise


T.Translator._google_translate_via_browser = _browser

st = dict(config.load_settings())
if arm not in ("chain", "offline"):
    raise SystemExit(f"arm khong hop le: {arm} (chi chain | offline; MyMemory da bo - N4)")
if arm == "offline":
    config.apply_translate_mode(st, "offline_only")
tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(_home, "tm.db")))

# TRIAGE2: chuoi mac dinh = "Chi dich online" -> Google chan IP runner (429 / trang
# xac minh) thi app TAM DUNG CHO Google / cho nguoi tick xac minh (dung thiet ke,
# khong bao gio tu dich offline). Runner khong co nguoi -> truoc day cho toi khi
# run_stage giet sau 1500 s (rc=15). Nay: bat dung trang thai app phat ra
# ("waiting" cua OnlinePolicy / cua so xac minh hien), cho WT_WAIT_GRACE giay
# (mac dinh 20) roi bam "Dung" nhu nguoi dung -> ket thuc som, ghi ro SKIP.
import threading  # noqa: E402

_wait_ev = {"first": None, "kind": None, "info": None, "events": []}
_GRACE = float(os.environ.get("WT_WAIT_GRACE", "20"))


def _mark_wait(kind, info):
    _wait_ev["events"].append({"t": round(time.time(), 1), "kind": kind, "info": str(info)[:300]})
    if _wait_ev["first"] is None:
        _wait_ev["first"] = time.time()
        _wait_ev["kind"] = kind
        _wait_ev["info"] = str(info)[:300]

        def _stop_later():
            time.sleep(_GRACE)
            try:
                tr.online_policy.stop()
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=_stop_later, daemon=True).start()


def _on_status(info):
    if isinstance(info, dict) and info.get("state") == "waiting":
        _mark_wait("google-wait", {k: info.get(k) for k in ("reason", "policy", "text")})


tr.on_online_status = _on_status
_orig_verify = tr._on_browser_verifying


def _verify(url, _o=_orig_verify):
    _mark_wait("google-verify", url)
    return _o(url)


tr._on_browser_verifying = _verify
name = os.path.splitext(os.path.basename(pdf))[0]
out = os.path.join(outd, f"{name}.{arm}.pdf")
t0 = time.time()
err = None
rep = {}
try:
    rep = P.translate_pdf_layout(pdf, out, tr, {"src_lang": "auto", "dst_lang": "vi", "overwrite": True},
                                 tesseract_cmd=os.environ.get("WT_TESSERACT", "tesseract")) or {}
except Exception as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"
sec = round(time.time() - t0, 1)

KEEP = [
    re.compile(r"\b\d+(?:[.,]\d+)?(?:/\d+)?\s?(?:mg|mcg|µg|g|kg|ml|mL|L|mmHg|mmol/L|mg/dL|IU|U|%|h|ngày|days?)\b"),
    re.compile(r"\bICD-?\d+\b"),
    re.compile(r"\b[A-Z]\d{2}(?:\.\d+)?\b"),
    re.compile(r"\b(?:[A-Z]{2,6}|Ig[AGMDE])\b"),
]


def tokens(text):
    out = []
    for rx in KEEP:
        out += [m.group(0) for m in rx.finditer(text)]
    return out


def doc_text(path):
    try:
        return "\n".join(p.get_text() for p in fitz.open(path))
    except Exception:  # noqa: BLE001
        return ""


src_text = doc_text(pdf)
out_text = doc_text(out) if os.path.exists(out) else ""
# Trang scan: lop chu goc rong -> lay chu OCR app ghi vao bao cao (neu co).
if len(src_text.strip()) < 40:
    src_text = "\n".join(str(b.get("text", "")) for pg in (rep.get("pages_detail") or []) for b in (pg.get("blocks") or []))
src_tok = tokens(src_text)
lost = []
norm_out = re.sub(r"\s+", " ", out_text)
for t in sorted(set(src_tok)):
    if t not in norm_out and t.replace(" ", "") not in norm_out.replace(" ", ""):
        lost.append(t)
vi_chars = len(re.findall(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", out_text, re.I))
res = {
    "pdf": pdf, "arm": arm, "sec": sec, "error": err, "out_pdf": out if os.path.exists(out) else None,
    "calls": calls, "last_provider": getattr(tr, "last_provider", None),
    "stats": getattr(tr, "stats", {}),
    "report": {k: rep.get(k) for k in rep if k != "pages_detail"},
    "src_protected_tokens": len(set(src_tok)), "lost_tokens": lost,
    "out_vietnamese_marks": vi_chars, "out_text_head": out_text[:1500],
    "google_wait": _wait_ev,
}
# SKIP chi khi app THAT SU vao trang thai cho Google/xac minh (bang chung trong
# google_wait.events) va khong dich offline doan nao (dung luat "Chi online").
_skip = None
if arm == "chain" and _wait_ev["first"] is not None:
    _off = (calls.get("_argos_translate") or {}).get("ok", 0)
    _skip = ("SKIP-google-verify (dung thiet ke)" if _wait_ev["kind"] == "google-verify"
             else "SKIP-google-wait (dung thiet ke)")
    if _off:
        _skip = None
        err = (err or "") + f" | LOI: che do Chi online nhung da dich offline {_off} doan"
        res["error"] = err
res["skip"] = _skip
json.dump(res, open(os.path.join(outd, f"{name}.{arm}.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1, default=str)
if os.path.exists(out):
    for i, pg in enumerate(fitz.open(out)):
        pg.get_pixmap(dpi=110).save(os.path.join(outd, f"{name}.{arm}_p{i + 1}.png"))
if _skip:
    print(f"{_skip}: app tam dung cho Google sau {round(_wait_ev['first'] - t0, 1)} s "
          f"({_wait_ev['kind']}: {_wait_ev['info']}); da bam Dung sau {_GRACE:g} s - may CI khong co nguoi tick")
print(json.dumps({k: res[k] for k in ("arm", "sec", "error", "skip", "calls", "last_provider", "lost_tokens",
                                      "src_protected_tokens", "out_vietnamese_marks")}, ensure_ascii=False, default=str))
print("report:", json.dumps(res["report"], ensure_ascii=False, default=str)[:1500])
sys.exit(0 if (_skip or (err is None and res["out_pdf"])) else 1)
