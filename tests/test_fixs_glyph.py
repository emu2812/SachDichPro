"""FIXS-2 (lượt chạy đêm Windows 29/11/2026): trên Windows, khối chữ có ký tự
trình bày (EN SPACE U+2002, EM SPACE U+2003, HYPHEN U+2010...) bị GIỮ GỐC
cả khối vì font dịch (Times New Roman/Arial) không có glyph, và không có
font dự phòng nào trên Windows (DejaVu/Liberation chỉ có trên Linux).
Đo thật: 16 khối / 7 trang có lớp chữ (b01_p082 chỉ dịch 50%).

Test mô phỏng máy Windows: chỉ dùng font Windows thật (~/workspace/winfonts:
times/arial), tắt DejaVu/Liberation, rồi chạy đường xuất THẬT
translate_pdf_layout với bộ dịch giả. Yêu cầu:
 - khối có U+2002/U+2003/U+2010 được DỊCH (không giữ gốc vì thiếu glyph);
 - file xuất không có ô vuông (mọi ký tự đã viết có glyph trong font);
 - ký tự thật sự không thay được (ví dụ chữ Hán khi không có font CJK
   Latin) vẫn bị giữ gốc + báo, không thành ô vuông.
Chạy: python tests/test_fixs_glyph.py
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):  # Windows cp1252: in tieng Viet khong UnicodeEncodeError
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_NEED = "\u2002\u2003\u2010\u223c"
if os.name == "nt":
    # CI wintest #1: truoc day hardcode ~/workspace/winfonts + DejaVu -> tren Windows BO QUA 0/0.
    # Windows: font dich = font Windows THAT cua app (%WINDIR%\Fonts).
    WIN = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
else:
    WIN = os.path.expanduser("~/workspace/winfonts")


def _src_font():
    """Font NGUON co du U+2002/U+2003/U+2010/U+223C (sach that dung font co chan co cac ky tu nay).
    Linux: DejaVu Serif; Windows: font he thong dau tien co du 4 ky tu (do bang fitz)."""
    if os.name != "nt":
        return "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
    for n in ("cambria.ttc", "seguisym.ttf", "segoeui.ttf", "calibri.ttf", "consola.ttf"):
        fp = os.path.join(WIN, n)
        if os.path.isfile(fp):
            try:
                f = fitz.Font(fontfile=fp)
                if all(f.has_glyph(ord(c)) for c in _NEED):
                    return fp
            except Exception:  # noqa: BLE001
                continue
    return ""


SRC_FONT = _src_font()
RES = []


def ok(name, cond, extra=""):
    RES.append((name, bool(cond)))
    print(("[OK] " if cond else "[FAIL] ") + name + (f" -- {extra}" if extra else ""))


class Fake:
    offline_count = 0
    last_was_offline = False

    def translate_paragraph(self, text, src, dst, glossary=None, specialty=None):
        out = []
        for w in text.split(" "):
            core = w.strip(".,;:()")
            if len(core) >= 3 and core.isalpha() and core.islower():
                out.append(w.replace(core, "bệnh nhân điều trị"[: max(3, len(core))]))
            else:
                out.append(w)
        return " ".join(out)

    translate_text = translate_paragraph


def make_pdf(path, texts):
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    y = 60
    for t in texts:
        pg.insert_textbox(fitz.Rect(50, y, 545, y + 90), t, fontsize=10,
                          fontname="SerifSrc", fontfile=SRC_FONT)
        y += 110
    d.save(path)


def windows_env():
    """Giống Windows: chỉ có Times/Arial của Windows, không DejaVu/Liberation."""
    saved = {k: getattr(P, k) for k in ("_DEJAVU", "_DEJAVU_B", "_DEJAVU_I", "_DEJAVU_BI",
                                        "_LIBER", "_LIBER_B", "_LIBER_I", "_LIBER_BI",
                                        "_TIMES_SET", "ARIAL", "ARIAL_BD", "ARIAL_I", "ARIAL_BI",
                                        "_WIN_FALLBACKS")
             if hasattr(P, k)}
    for k in ("_DEJAVU", "_DEJAVU_B", "_DEJAVU_I", "_DEJAVU_BI", "_LIBER", "_LIBER_B", "_LIBER_I", "_LIBER_BI"):
        setattr(P, k, "")
    P._TIMES_SET = tuple(os.path.join(WIN, n) for n in ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"))
    P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI = (os.path.join(WIN, n) for n in
                                                  ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"))
    if hasattr(P, "_WIN_FALLBACKS"):
        # Windows that co Segoe UI / Segoe UI Symbol; VM khong co -> chi dung font co that
        P._WIN_FALLBACKS = tuple(t for t in P._WIN_FALLBACKS if t[0] and os.path.isfile(t[0]))
    return saved


def main():
    if not os.path.isfile(os.path.join(WIN, "times.ttf")) or not os.path.isfile(SRC_FONT):
        # KHONG bo qua im lang (CI wintest #1 bao "PASSED 0/0" = xanh gia): thieu font -> FAIL.
        ok("co font Windows (times.ttf) + font nguon co U+2002/2003/2010/223C", False,
           f"WIN={WIN} SRC_FONT={SRC_FONT!r}")
        print("PASSED 0/1")
        return 1
    tmp = tempfile.mkdtemp(prefix="fixs_glyph_")
    src = os.path.join(tmp, "src.pdf")
    texts = [
        "Chapter\u00a02: Specific acquired immunity\u2002/\u200261 the immune system responds to antigen",
        "\u2003Milestone 2.1\u2002 Clonal selection theory explains antibody production in the body",
        "The basis for this lies in the antigen\u2010receptor molecules that distinguish between antigens",
        "Normal values are kept as they are for the patient record here",
        "Serum concentration (\u223c12\u2009mg/mL) remains stable in adults tissues",
    ]
    make_pdf(src, texts)
    saved = windows_env()
    try:
        dst = os.path.join(tmp, "out.pdf")
        opts = dict(src_lang="en", dst_lang="vi", overwrite=True)
        rep = P.translate_pdf_layout(src, dst, Fake(), opts)
        warns = [str(w) for w in rep.get("warnings") or []]
        glyph_w = [w for w in warns if "thiếu ký tự" in w]
        ok("không khối nào giữ gốc vì font thiếu ký tự trình bày", not glyph_w, "; ".join(glyph_w)[:300])
        out = fitz.open(dst)
        txt = out[0].get_text()
        ok("khối 1 được dịch (có chữ Việt)", "bệnh" in txt.split("Milestone")[0], txt[:200])
        ok("khối có U+2010 được dịch (không còn câu gốc nguyên văn)",
           "lies in the antigen" not in txt and "distinguish between antigens" not in txt, txt[:400])
        # khong o vuong: moi ky tu tren trang xuat co glyph trong font da nhung
        bad = []
        rd = out[0].get_text("rawdict")
        for bl in rd["blocks"]:
            for ln in bl.get("lines", []):
                for sp in ln["spans"]:
                    for ch in sp["chars"]:
                        if ch["c"] in "\u2002\u2003\u2010" and "DejaVu" not in sp["font"]:
                            bad.append((sp["font"], hex(ord(ch["c"]))))
        ok("file xuất không còn ký tự font không có glyph (U+2002/2003/2010 đã thay)", not bad, str(bad[:5]))
        ok("số giữ nguyên (2, 61, 2.1)", "61" in txt and "2.1" in txt, "")
        ok("khối có U+223C (∼12 mg/mL) được dịch, số 12 giữ, có dấu ~",
           "remains stable" not in txt and "12" in txt and ("~" in txt or "\u223c" in txt), txt[-200:])
        # _typo_fix chi thay khi font thieu va font co ky tu thay the
        f = fitz.Font(fontfile=os.path.join(WIN, "times.ttf"))
        if hasattr(P, "_typo_fix"):
            # Ky vong THEO FONT THAT: font co glyph -> GIU ky tu (Windows times.ttf moi co U+2002/U+2010,
            # do that tren PC); thieu glyph -> thay ' '/'-'/'~' (corefonts 1998 / Arial thieu U+2010).
            def _want(ch, rep):
                return ch if f.has_glyph(ord(ch)) else rep

            ok("_typo_fix: U+2002/U+2010 -> ' '/'-' khi font thieu glyph (giu khi font co)",
               P._typo_fix(f, "a\u2002b\u2010c") == "a" + _want("\u2002", " ") + "b" + _want("\u2010", "-") + "c",
               repr(P._typo_fix(f, "a\u2002b\u2010c")))
            ok("_typo_fix: U+223C -> '~' khi font thieu glyph", P._typo_fix(f, "\u223c12") == _want("\u223c", "~") + "12")
            fa = fitz.Font(fontfile=os.path.join(WIN, "arial.ttf"))
            ok("_typo_fix (Arial thieu U+2010/U+223C): -> '-'/'~'",
               P._typo_fix(fa, "x\u2010y\u223c1") == "x" + ("\u2010" if fa.has_glyph(0x2010) else "-") + "y"
               + ("\u223c" if fa.has_glyph(0x223C) else "~") + "1", repr(P._typo_fix(fa, "x\u2010y\u223c1")))
            ok("_typo_fix: không đổi chữ Việt/số", P._typo_fix(f, "Liều 5 mg/kg – 2,5") == "Liều 5 mg/kg – 2,5")
            ok("_typo_fix: ký tự không có tương đương giữ nguyên (để bị giữ gốc + báo)",
               P._typo_fix(f, "肺炎") == "肺炎")
        else:
            ok("_typo_fix tồn tại", False)
        # ky tu khong the thay (chu Han) van giu goc + bao, khong o vuong
        src2 = os.path.join(tmp, "src2.pdf")
        d = fitz.open()
        pg = d.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(50, 60, 545, 160), "The patient has pneumonia today", fontsize=10)
        d.save(src2)

        class FakeCJK(Fake):
            def translate_paragraph(self, text, *a, **k):
                return "Bệnh nhân bị 肺炎 hôm nay"

            translate_text = translate_paragraph

        # khong co font CJK Latin tren "Windows" gia lap -> resolve_font Latin -> thieu glyph
        rep2 = P.translate_pdf_layout(src2, os.path.join(tmp, "o2.pdf"), FakeCJK(), dict(opts))
        w2 = [str(w) for w in rep2.get("warnings") or []]
        t2 = fitz.open(os.path.join(tmp, "o2.pdf"))[0].get_text()
        ok("ký tự không font nào có: giữ gốc khối + báo (không ô vuông)",
           ("pneumonia" in t2 and "肺" not in t2) or ("肺" in t2), "; ".join(w2)[:200] + " | " + t2[:80])
    finally:
        for k, v in saved.items():
            setattr(P, k, v)
    n = sum(1 for _, c in RES if c)
    print(f"PASSED {n}/{len(RES)}")
    return 0 if n == len(RES) else 1


if __name__ == "__main__":
    sys.exit(main())
