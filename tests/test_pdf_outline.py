"""AE (v1.6.7): MUC LUC (bookmarks/outline) ban dich PDF + link named.

Chay: python tests/test_pdf_outline.py   (in "PASSED n/m")
Do that truoc khi sua (AE/logs/outline_before.log): goc 8 muc -> ban dich 0 muc;
link noi bo 2 -> 1 (link NAMED roi im lang).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402

from app import pdf_outline  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402
from app.warn_i18n import render  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# ---- tripwire mang: dem MOI ket noi khong phai loopback (ke ca bi _isolate chan)
NET_HITS = []
_orig_connect = socket.socket.connect


def _spy_connect(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "::1", "localhost"):
        NET_HITS.append(host)
    return _orig_connect(self, addr)


socket.socket.connect = _spy_connect

TMP = tempfile.mkdtemp()
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "medical", "glossary": {"stroke": "đột quỵ"}}
VI = {
    "Chapter 1. Cardiovascular system": "Chương 1. Hệ tim mạch",
    "1.1 The heart": "1.1 Tim",
    "1.1.1 Heart valves": "1.1.1 Van tim",
    "1.1.2 Coronary arteries": "1.1.2 Động mạch vành",
    "1.2 Blood pressure": "1.2 Huyết áp",
    "Chapter 2. Respiratory system": "Chương 2. Hệ hô hấp",
    "2.1 The lungs": "2.1 Phổi",
    "Index": "Chỉ mục",
    "Stroke": "Đột quỵ",
}
TITLES = [
    (1, "Chapter 1. Cardiovascular system", 1, 72),
    (2, "1.1 The heart", 1, 300),
    (3, "1.1.1 Heart valves", 2, 120),
    (3, "1.1.2 Coronary arteries", 2, 420),
    (2, "1.2 Blood pressure", 3, 200),
    (1, "Chapter 2. Respiratory system", 4, 72),
    (2, "2.1 The lungs", 4, 350),
    (1, "Index", 5, 72),
]


class MapTr:
    """Translator gia: ghi lai moi cuoc goi (text, glossary, specialty)."""

    def __init__(self, fail=(), stop_after=None):
        self.calls = []
        self.fail = set(fail)
        self.stop_after = stop_after

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.calls.append((text, dict(glossary or {}), specialty))
        if self.stop_after is not None and len(self.calls) > self.stop_after:
            raise JobStopped()
        if text in self.fail:
            raise RuntimeError("E-TR-01: provider loi")
        return VI.get(text.strip(), "[VI] " + text)

    translate_text = translate_paragraph


class JobStopped(Exception):
    pass


class OfflineTr(MapTr):
    """Gia lap che do (3) chi offline: moi doan tang offline_count."""

    offline_count = 0

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        out = super().translate_paragraph(text, src, dst, glossary, specialty)
        self.offline_count += 1
        return out


def make_pdf(path, rotate_p4=0, extra_titles=()):
    doc = fitz.open()
    for i in range(5):
        p = doc.new_page(width=595, height=842)
        p.insert_text((60, 80), f"Page {i + 1} heading text", fontsize=14, fontname="helv")
        p.insert_text((60, 120), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
    if rotate_p4:
        doc[3].set_rotation(rotate_p4)
    toc = [[lv, t, pg, {"kind": fitz.LINK_GOTO, "page": pg - 1, "to": fitz.Point(50, y), "zoom": 0}]
           for lv, t, pg, y in TITLES]
    toc += [list(e) for e in extra_titles]
    toc[0][3].update({"bold": True, "color": (0.8, 0.0, 0.0)})
    toc[5][3].update({"italic": True, "collapse": True})
    doc.set_toc(toc)
    cat = doc.pdf_catalog()
    dx = doc.get_new_xref()
    doc.update_object(dx, f"<< /sec_lungs [{doc[3].xref} 0 R /XYZ 50 492 0] >>")
    doc.xref_set_key(cat, "Dests", f"{dx} 0 R")
    olx = doc.get_outline_xrefs()
    doc.xref_set_key(olx[6], "Dest", "/sec_lungs")
    doc.xref_set_key(olx[6], "A", "null")
    p1 = doc[0]
    p1.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(60, 400, 200, 415), "page": 2, "to": fitz.Point(50, 200)})
    p1.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(60, 430, 200, 445), "page": 0, "to": fitz.Point(0, 0)})
    p1 = doc.reload_page(p1)
    ax = p1.get_links()[1]["xref"]
    doc.xref_set_key(ax, "A", "null")
    doc.xref_set_key(ax, "Dest", "/sec_lungs")
    doc.save(path)
    doc.close()
    return path


_XYZ = re.compile(r"\[\s*(\d+)\s+0\s+R\s*/XYZ\s+([-\d.]+)\s+([-\d.]+)")


def raw_target(doc, xref):
    """(trang 0-based, x, y) THO cua dich 1 muc outline / link (giai ca named)."""
    t, v = doc.xref_get_key(xref, "A/D")
    if t == "null":
        t, v = doc.xref_get_key(xref, "Dest")
    if t == "name":
        dx = doc.xref_get_key(doc.pdf_catalog(), "Dests")[1].split()[0]
        v = doc.xref_get_key(int(dx), v.lstrip("/"))[1]
    m = _XYZ.search(v or "")
    if not m:
        return None
    pxref = int(m.group(1))
    pno = next(i for i in range(len(doc)) if doc[i].xref == pxref)
    return (pno, round(float(m.group(2)), 1), round(float(m.group(3)), 1))


def summary(path):
    d = fitz.open(path)
    toc = []
    for e in d.get_toc(simple=False):
        dd = e[3]
        toc.append({"lvl": e[0], "title": e[1], "page": e[2], "raw": raw_target(d, dd["xref"]),
                    "bold": bool(dd.get("bold")), "italic": bool(dd.get("italic")),
                    "collapse": bool(dd.get("collapse")),
                    "color": [round(c, 2) for c in dd["color"]] if dd.get("color") else None})
    links = []
    for pno in range(len(d)):
        for lk in d[pno].get_links():
            links.append({"p": pno, "kind": lk["kind"], "raw": raw_target(d, lk["xref"]),
                          "from": [round(v, 1) for v in lk["from"]]})
    d.close()
    return {"toc": toc, "links": links}


def run_case(name, tr, opts=None, rotate_p4=0, extra_titles=()):
    src = make_pdf(os.path.join(TMP, f"{name}.pdf"), rotate_p4, extra_titles)
    dst = os.path.join(TMP, f"{name}-vi.pdf")
    rep = translate_pdf_layout(src, dst, tr, dict(opts or OPTS))
    return src, dst, rep, summary(src), summary(dst)


# ================================================================== 1. giu cau truc
print("== 1: giu cau truc + dich tieu de ==")
tr = MapTr()
src, dst, rep, S, D = run_case("base", tr)
check("so muc giu nguyen (8 -> 8)", len(S["toc"]) == len(D["toc"]) == 8, f"{len(S['toc'])}->{len(D['toc'])}")
check("cap + thu tu giu nguyen", [e["lvl"] for e in S["toc"]] == [e["lvl"] for e in D["toc"]])
check("so trang dich giu nguyen", [e["page"] for e in S["toc"]] == [e["page"] for e in D["toc"]])
check("toa do dich THO giong het goc (ca muc named)", [e["raw"] for e in S["toc"]] == [e["raw"] for e in D["toc"]],
      json.dumps([e["raw"] for e in D["toc"]]))
check("tieu de da dich dung", [e["title"] for e in D["toc"]] == [VI[t] for _l, t, _p, _y in TITLES])
check("dam/nghieng/mau/thu gon giu nguyen",
      [(e["bold"], e["italic"], e["collapse"], e["color"]) for e in S["toc"]]
      == [(e["bold"], e["italic"], e["collapse"], e["color"]) for e in D["toc"]])
check("muc named -> GOTO tuong minh dung dich (trang 4, y tho 492)", D["toc"][6]["raw"] == (3, 50.0, 492.0))
check("bao cao outline: 8 dich, 0 giu goc, 1 named", (rep["outline"]["translated"], rep["outline"]["kept"],
                                                      rep["outline"]["named_fixed"]) == (8, 0, 1), str(rep["outline"]))
check("link noi bo: 2 -> 2 (truoc sua: 2 -> 1)", len(S["links"]) == len(D["links"]) == 2)
check("link named van dung dich (trang/toa do tho)", [lk["raw"] for lk in S["links"]] == [lk["raw"] for lk in D["links"]],
      json.dumps([lk["raw"] for lk in D["links"]]))
check("vung bam link giu nguyen", [lk["from"] for lk in S["links"]] == [lk["from"] for lk in D["links"]])
check("tieu de di qua translate_paragraph voi glossary + specialty cua job",
      all(g == OPTS["glossary"] and sp == "medical" for _t, g, sp in tr.calls) and len(tr.calls) >= 8)
check("khong co canh bao muc luc khi dich du", not any("Mục lục" in w for w in rep["warnings"]))

# ================================================================== 2. trang xoay
print("== 2: trang dich /Rotate 90 ==")
_s, _d, rep2, S2, D2 = run_case("rot", MapTr(), rotate_p4=90)
check("xoay: toa do tho giong goc (GOTO + named)", [e["raw"] for e in S2["toc"]] == [e["raw"] for e in D2["toc"]],
      json.dumps([e["raw"] for e in D2["toc"]][5:7]))
check("xoay: link named dung dich", [lk["raw"] for lk in S2["links"]] == [lk["raw"] for lk in D2["links"]],
      json.dumps([lk["raw"] for lk in D2["links"]]))

# ================================================================== 3. tieu de loi -> giu goc + bao
print("== 3: tieu de khong dich duoc ==")
_s, _d, rep3, S3, D3 = run_case("fail", MapTr(fail={"1.2 Blood pressure", "Index"}))
t3 = [e["title"] for e in D3["toc"]]
check("tieu de loi giu nguyen goc", t3[4] == "1.2 Blood pressure" and t3[7] == "Index", str(t3))
check("tieu de khac van dich", t3[0] == VI["Chapter 1. Cardiovascular system"])
check("cau truc van du 8 muc", len(D3["toc"]) == 8 and [e["raw"] for e in S3["toc"]] == [e["raw"] for e in D3["toc"]])
w3 = [w for w in rep3["warnings"] if w.startswith("Mục lục")]
check("co canh bao outline_kept (vi)", len(w3) == 1 and "2 tiêu đề" in w3[0], str(w3))
_en, _fr = render(w3[0], "en") if w3 else "", render(w3[0], "fr") if w3 else ""
_vi_re = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
check("canh bao hien dung en/fr (khong con chu Viet)", _en.startswith("Bookmarks: 2 title") and _fr.startswith("Signets : 2")
      and not _vi_re.search(_en) and not _vi_re.search(_fr), f"{_en} | {_fr}")
check("tieu de loi dem vao loi_dich (de Google dich lai sau)", rep3["failure_reasons"].get("loi_dich", 0) >= 2)

# ================================================================== 4. che do (3) chi offline
print("== 4: che do chi offline ==")
otr = OfflineTr()
_s, _d, rep4, _S4, D4 = run_case("offline", otr)
check("offline: van dich tieu de", D4["toc"][0]["title"] == VI["Chapter 1. Cardiovascular system"])
check("offline: dem tieu de dich offline", rep4["outline"]["offline"] == 8, str(rep4["outline"]["offline"]))
check("offline: canh bao outline_offline", any(w.startswith("Mục lục: 8 tiêu đề được dịch bằng bộ dịch offline")
                                               for w in rep4["warnings"]))

# ================================================================== 5. user bam Dung giua chung
print("== 5: Dung giua muc luc ==")
# 10 doan than trang + vai tieu de: dung sau 12 cuoc goi
str_ = MapTr(stop_after=12)
_s, _d, rep5, _S5, D5 = run_case("stop", str_)
calls_after = len(str_.calls)
check("Dung: khong gui them request sau JobStopped", calls_after == 13, str(calls_after))
check("Dung: van ghi du 8 muc (tieu de chua dich giu goc)", len(D5["toc"]) == 8 and rep5["outline"]["stopped"])

# ================================================================== 6. tieu de chi so + trung lap
print("== 6: tieu de chi so / trung lap ==")
extra = ([1, "2.3.4", 5, {"kind": fitz.LINK_GOTO, "page": 4, "to": fitz.Point(50, 500)}],
         [1, "Index", 5, {"kind": fitz.LINK_GOTO, "page": 4, "to": fitz.Point(50, 600)}])
t6 = MapTr()
_s, _d, rep6, _S6, D6 = run_case("dup", t6, extra_titles=extra)
titles_called = [c[0] for c in t6.calls]
check("tieu de chi so khong gui dich, giu nguyen", "2.3.4" not in titles_called and D6["toc"][8]["title"] == "2.3.4")
check("tieu de trung chi dich 1 lan", titles_called.count("Index") == 1 and D6["toc"][9]["title"] == "Chỉ mục")

# ================================================================== 7. PDF khong co muc luc (scan)
print("== 7: PDF khong muc luc ==")
d = fitz.open()
d.new_page().insert_text((60, 80), "The heart pumps blood.", fontsize=11)
p7 = os.path.join(TMP, "notoc.pdf")
d.save(p7)
d.close()
rep7 = translate_pdf_layout(p7, os.path.join(TMP, "notoc-vi.pdf"), MapTr(), dict(OPTS))
check("khong muc luc: 0 muc, khong canh bao", rep7["outline"]["entries"] == 0
      and not any(w.startswith("Mục lục") for w in rep7["warnings"]))

# ================================================================== 8. trang dich khong co trong file dich
print("== 8: muc tro toi trang ngoai file dich ==")
srcd = fitz.open(src)
outd = fitz.open()
outd.insert_pdf(srcd, from_page=0, to_page=2)  # chi 3 trang dau
r8 = {"warnings": [], "failure_reasons": {}}
s8 = pdf_outline.carry_outline(srcd, outd, MapTr(), dict(OPTS), r8)
toc8 = outd.get_toc()
check("ngoai file: van giu + DICH tieu de", len(toc8) == 8 and toc8[5][1] == VI["Chapter 2. Respiratory system"], str(toc8[5]))
check("ngoai file: muc tro trang thieu -> khong lien ket (-1), dem + bao",
      s8["dest_dropped"] == 3 and toc8[5][2] == -1 and any("không có trong bản dịch" in w for w in r8["warnings"]))
check("ngoai file: muc trong file van dung trang", [e[2] for e in toc8[:5]] == [1, 1, 2, 2, 3])
srcd.close()
outd.close()

# ================================================================== 9. ban song ngu dung tieu de da dich
print("== 9: ban song ngu ==")
src9 = make_pdf(os.path.join(TMP, "dual.pdf"))
dst9 = os.path.join(TMP, "dual-vi.pdf")
rep9 = translate_pdf_layout(src9, dst9, MapTr(), dict(OPTS, bilingual=True, bilingual_style="side-by-side"))
bp = (rep9.get("bilingual") or {}).get("path")
dual_toc = fitz.open(bp).get_toc() if bp and os.path.exists(bp) else []
# Ban song ngu giu tieu de GOC (hanh vi cu, khoa boi test_export_layout G8-G10c) - chi kiem cau truc.
check("song ngu: van du 8 muc, dung trang", len(dual_toc) == 8 and [e[2] for e in dual_toc] == [p for _l, _t, p, _y in TITLES],
      str(dual_toc[:1]))

# ================================================================== 11. Translator THAT theo che do dich
print("== 11: Translator that - che do (1) chi online / (3) chi offline ==")
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402
from app import translator as T  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)


class World:
    def __init__(self):
        self.google_sent, self.argos_sent = [], []

    def google(self, text, src, dst):
        self.google_sent.append(text)
        return "Bản dịch Google: " + text

    def argos(self, text, src, dst, terms=None):
        self.argos_sent.append(text)
        return "[OFF] " + text


def real_tr(mode, tag):
    s = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
         "medical_glossary": True, "specialty": "medical", "libretranslate_url": ""}
    config.apply_translate_mode(s, mode)
    return T.Translator(settings=s, tm=T.TranslationMemory(os.path.join(TMP, f"tm_{tag}.db")))


MED = [1, "Metformin 500 mg twice daily", 5, {"kind": fitz.LINK_GOTO, "page": 4, "to": fitz.Point(50, 650)}]
for mode in ("offline_only", "online_only"):
    w = World()
    ps = [patch.object(T, "_google_translate", side_effect=w.google),
          patch.object(T, "_argos_translate", side_effect=w.argos),
          patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
          patch.object(T.Translator, "_use_browser", lambda self: False),
          patch.object(T.time, "sleep", lambda s: None)]
    for p in ps:
        p.start()
    try:
        _s, _d, r11, _S11, D11 = run_case(f"real_{mode}", real_tr(mode, mode), extra_titles=(MED,))
    finally:
        for p in ps:
            p.stop()
    t11 = [e["title"] for e in D11["toc"]]
    title_in_google = any("Cardiovascular" in x for x in w.google_sent)
    title_in_argos = any("Cardiovascular" in x for x in w.argos_sent)
    med = t11[8]
    if mode == "offline_only":
        check("(3) chi offline: KHONG gui tieu de nao len Google (0 request Google)", not w.google_sent, str(w.google_sent[:2]))
        check("(3) chi offline: tieu de dich bang bo offline", title_in_argos and t11[0].startswith("[OFF]"), t11[0])
        check("(3) chi offline: dem offline trong bao cao muc luc", r11["outline"]["offline"] >= 8, str(r11["outline"]))
    else:
        check("(1) chi online: tieu de di Google, khong goi offline", title_in_google and not title_in_argos, t11[0])
        print("   gui Google (tieu de y khoa):", [x for x in w.google_sent if "twice" in x or "Cardio" in x])
    check(f"{mode}: tieu de y khoa giu nguyen ten thuoc + lieu", "Metformin" in med and "500 mg" in med, med)
    check(f"{mode}: cau truc 9 muc, trang dich dung", len(D11["toc"]) == 9 and [e["page"] for e in D11["toc"]][:8]
          == [p for _l, _t, p, _y in TITLES])

# ================================================================== 10. khong mang + lap lai giong het
print("== 10: khong mang, ket qua lap lai giong het ==")
check("tripwire: 0 ket noi ra ngoai", not NET_HITS, str(NET_HITS))
digests = []
for k in range(3):
    _s, _d, _r, _S, Dk = run_case(f"rep{k}", MapTr())
    digests.append(hashlib.sha256(json.dumps(Dk, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16])
check("3 lan chay: muc luc + link giong het", len(set(digests)) == 1, str(digests))

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
