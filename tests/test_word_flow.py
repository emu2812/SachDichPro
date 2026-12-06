"""0b PREP-9: bo dung Word chay (app/word_flow.py) - kiem C0-C7 tren ban ghi + PDF that, chung minh 2 chieu.

Dung: python tests/test_word_flow.py <thu_muc_ws>   (moi thu muc con: <ten>.pdf + <ten>.sdstruct.json, do
translate_pdf_layout that sinh voi word_struct_dir). Khong co thu muc -> tu sinh 1 trang tong hop nho.
Chieu PHAI HONG: tung ban sua co y (lap doan, bo doan, them anh troi, bo ghi chu vang, doi so, them w:sym) -> check FAIL.
Mac dinh cai dat word_flow_export = False (kiem bang config that).
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import glob
import os
import re
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import word_flow as W  # noqa: E402

FAIL = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {str(info)[:300]}"))
    if not ok:
        FAIL.append(name)


def _rewrite(src, dst, fn):
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            data = zi.read(it.filename)
            if it.filename == "word/document.xml":
                data = fn(data.decode("utf-8")).encode("utf-8")
            if it.filename == "word/comments.xml" and getattr(fn, "drop_comment", False):
                data = re.sub(r"<w:comment .*?</w:comment>", "", data.decode("utf-8"), count=1, flags=re.S).encode()
            zo.writestr(it, data)


def _heading_text(path, level):
    from docx import Document  # noqa: PLC0415
    return " | ".join(p.text for p in Document(path).paragraphs if p.style.name == f"Heading {level}")


def main():
    from app import config as C  # noqa: PLC0415
    check("mac dinh word_flow_export = off (V168-NEXT-2: gan giao dien, mac dinh chi PDF)",
          C.DEFAULT_SETTINGS.get("word_flow_export") == "off", C.DEFAULT_SETTINGS.get("word_flow_export"))
    ws = sys.argv[1] if len(sys.argv) > 1 else None
    dirs = sorted(d for d in glob.glob(os.path.join(ws, "*")) if glob.glob(os.path.join(d, "*.sdstruct.json"))) \
        if ws else []
    check("co trang de kiem", bool(dirs), ws)
    tmp = tempfile.mkdtemp(prefix="wf_", dir=os.environ.get("WF_TMP") or None)
    first = None
    first_box_needed = [any("G1_p8" in d for d in dirs)]  # chon trang co hop de chung minh C9 bat loi
    for d in dirs:
        js = glob.glob(os.path.join(d, "*.sdstruct.json"))[0]
        pdf = js.replace(".sdstruct.json", ".pdf")
        name = os.path.basename(d)
        out = os.path.join(tmp, name + ".docx")
        rep = W.build_docx(js, pdf, out)
        check(f"{name} dung xong khong loi", rep["ok"], rep["errors"][:3])
        if not rep["ok"]:
            continue
        res = W.check_docx(js, out, pdf_path=pdf)
        for k in sorted(res):
            check(f"{name} {k}", res[k][0], res[k][1])
        if name.startswith("G4_p4"):  # PREP-10: thu tu doc G4 p4 - hinh/de muc cot phai TRUOC hop Case 9.7 cuoi trang
            got = W.dump_text(out)
            # V168-NEXT-1 (d): tren PC ban dich hop "Case 9.7" la tieng Viet ("Trường hợp 9.7"/"Ca 9.7") -> tim ca 2 dang
            ib = next((i for i, t in enumerate(got) if re.search(r"(?i)\b(case|trường hợp|ca bệnh|ca)\s*9\.7\b", t)), None)
            ih = next((i for i, t in enumerate(got) if t.strip().startswith("9.8.2")), None)
            check("G4 p4 de muc 9.8.2 truoc hop Case 9.7", ib is not None and ih is not None and ih < ib, (ih, ib, [t[:60] for t in got if "9.7" in t][:4]))
            check("G4 p4 9.8.2 la Heading 3", "9.8.2" in _heading_text(out, 3), _heading_text(out, 3)[:200])
        if name.startswith("G1_p6"):
            pl = W.plan(__import__("json").load(open(js, encoding="utf-8")))
            bx = [it for it in pl["items"] if it["kind"] == "box"]
            check("G1 p6 hop Milestone co hinh ben trong (khong mat hinh M2.1)",
                  bool(bx) and any(p["kind"] == "image" for p in bx[0]["paras"]), [p["kind"] for b in bx for p in b["paras"]])
        if first is None and any(sp["where"] == "text" for sp in rep["spots"]) and (
                not first_box_needed[0] or W.check_docx(js, out).get("C9", (0, {}))[1].get("boxes")):
            first = (js, pdf, out)
    if first:  # chieu PHAI HONG
        js, pdf, out = first
        import json  # noqa: PLC0415
        st = json.load(open(js, encoding="utf-8"))
        texts = W.expected(st)["texts"]
        long_t = max(texts, key=len)

        def esc(t):
            return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        def dup(x):
            i = x.index("<w:body>") + len("<w:body>")
            return x[:i] + f"<w:p><w:r><w:t>{esc(long_t)}</w:t></w:r></w:p>" + x[i:]

        def drop(x):  # bo doan dau tien co chu dai
            ps = re.findall(r"<w:p[ >].*?</w:p>", x, flags=re.S)
            for p in ps:
                t = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))
                if len(t) > 60:
                    return x.replace(p, "", 1)
            return x

        def anchor(x):
            return x.replace("<wp:inline", "<wp:anchor", 1).replace("</wp:inline>", "</wp:anchor>", 1)

        def numchg(x):  # doi 1 chu so trong doan chu dai (khong phai dau [Trang N])
            for m in re.finditer(r"<w:t[^>]*>([^<]{30,})</w:t>", x):
                t = m.group(1)
                d = re.search(r"\d", t)
                if d:
                    t2 = t[:d.start()] + str((int(d.group()) + 1) % 10) + t[d.end():]
                    return x[:m.start(1)] + t2 + x[m.end(1):]
            return x

        def sym(x):
            return x.replace("</w:body>", '<w:p><w:r><w:sym w:font="Symbol" w:char="F062"/></w:r></w:p></w:body>')

        def nohl(x):
            return x.replace('<w:highlight w:val="yellow"/>', "")

        def keep(x):
            return x
        keep.drop_comment = True
        def noshade(x):
            return re.sub(r"<w:shd [^>]*/>", "", x)
        cases = [("bo nen hop chu", noshade, "C9")] if W.check_docx(js, out).get("C9", (0, {}))[1].get("boxes") else []
        cases += [("lap doan", dup, "C2"), ("mat doan", drop, "C1"), ("anh troi", anchor, "C3"),
                 ("doi so", numchg, "C7"), ("w:sym", sym, "C5"), ("bo to vang", nohl, "C6"),
                 ("bo ghi chu vang", keep, "C6")]
        for nm, fn, ck in cases:
            bad = os.path.join(tmp, "bad.docx")
            _rewrite(out, bad, fn)
            r = W.check_docx(js, bad)
            check(f"hong co y '{nm}' -> {ck} FAIL", not r[ck][0], r[ck][1])
        # C0 phai bat chu PDF khong noi nao giu: xoa 1 doan khoi ban ghi
        st2 = json.loads(json.dumps(st))
        for pg in st2["pages"].values():
            recs = [r for r in pg["records"] if r.get("role") == "body" and len(r.get("trans_text") or "") > 80]
            if recs:
                pg["records"].remove(recs[0])
                break
        cov = W.pdf_coverage(st2, pdf)
        check("hong co y 'ban ghi thieu doan' -> C0 FAIL", cov["unaccounted"] > 0, cov)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'TAT CA DAT' if not FAIL else str(len(FAIL)) + ' SAI'}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
