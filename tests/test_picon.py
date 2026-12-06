"""PICON (1.6.8; user 2026-12-04 07:42 "Tôi đã bảo mọi chữ đều nhận diện đủ cơ mà", 07:46 "Cả PowerPoint nữa chứ"):
chu trong anh LUON dich (picture_text_redraw MAC DINH BAT) - Word / PowerPoint / PDF. HAM THAT: office.translate_office,
picture_text.redraw (Tesseract that), Translator that (chi lop mang thay bang "Google gia").
- PPTX: anh tren trang chieu, anh trong NHOM hinh, anh tren BO CUC (slideLayout), anh lam NEN HINH (blipFill cua sp)
  -> deu duoc ve ban dich; ban dich qua dai -> anh giu nguyen + hop chu VANG duoi/tren anh, trong trang, KHONG cham
  hinh khac; khong con cho -> ghi chu trang chieu (to vang) + canh bao.
- Nhan tieng Viet khi dich sang tieng Viet -> GIU NGUYEN tung pixel (khong goi dich); dich vi->en -> ve ban dich.
- Anh co 1 dong Anh + 1 dong Viet, dich sang Viet -> chi dong Anh doi, vung dong Viet giu nguyen.
- Ban dich trung goc (co tu that) -> net chu goc giu nguyen + nen VANG; bo dich loi -> anh giu nguyen + chu goc
  to vang (docx) + canh bao (khong im lang). Canh bao moi co ban en/fr.
Chay: OMP_THREAD_LIMIT=1 python tests/test_picon.py ; SD_SRC=<cay truoc PICON> -> phai FAIL."""
import io
import os
import sys
import tempfile
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import office as O  # noqa: E402
from app import translator as T  # noqa: E402

R = []
TMP = tempfile.mkdtemp(prefix="picon_")
EYE = os.environ.get("PICON_EYE")



def only_highlight(b0, b1):
    """PICON: anh GIU NGUYEN (khong ve lai) + chu goc to vang: R,G moi pixel y het goc; pixel doi chi co B = 0; co doi."""
    import numpy as _np
    from PIL import Image as _I

    def _w(b):  # ghep len nen trang (anh trong suot) - nhu khi hien trong Word/PowerPoint
        im = _I.open(io.BytesIO(b)).convert("RGBA")
        bg = _I.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return _np.asarray(bg).astype(int)

    a0, a1 = _w(b0), _w(b1)
    if a0.shape != a1.shape:
        return False
    ch = (a0 != a1).any(axis=2)
    return bool(ch.any()) and bool((a0[..., :2] == a1[..., :2]).all()) and bool((a1[ch][:, 2] == 0).all())

def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


def font(px):
    for f in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def label_png(lines, size=(900, 260), transparent=False):
    im = Image.new("RGBA" if transparent else "RGB", size, (0, 0, 0, 0) if transparent else "white")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 20, 200, 200], outline=(0, 90, 160, 255), width=6)
    y = 50
    for t in ([lines] if isinstance(lines, str) else lines):
        d.text((240, y), t, font=font(44), fill=(0, 0, 0, 255))
        y += 90
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


MAP = {"Lymphocyte activation": "Hoạt hóa lympho", "Bone marrow": "Tủy xương", "Antigen receptor": "Thụ thể kháng nguyên",
       "Spleen tissue": "Mô lách", "Thymus gland": "Tuyến ức", "Mast cell": "Tế bào mast",
       "Tủy sống chủ động": "Active spinal cord", "Bệnh thận nguyên phát": "Primary kidney disease"}
LONG = {"Mast cell"}  # ban dich qua dai -> khong vua khung -> fallback
CALLS, RAISE, ECHO = [], set(), set()


def make_tr():
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
          "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
          "offline_only": False, "offline_fallback_policy": "wait", "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        k = text.strip()
        CALLS.append(k)
        if k in ECHO:
            return k
        if k in MAP:
            return MAP[k] + (" rất rất dài thêm nhiều chữ nữa cho tràn khung hình" * 4 if k in LONG else "")
        return ("[en] " if dst == "en" else "[vi] ") + text

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    orig = tr.translate_paragraph

    def tp(text, src, dst, glossary=None, specialty="general"):
        if text.strip() in RAISE:
            raise RuntimeError("Google: mất mạng (giả)")
        return orig(text, src, dst, glossary, specialty)

    tr.translate_paragraph = tp
    return tr


def media(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if "/media/" in n}


def ocr_text(b):
    import pytesseract

    from app import imageprep

    # PICLENS-2: doc lai qua anh NHI PHAN (nen vang (255,255,0) cua dong nghi ngo -> trang; net chu -> den) - Tesseract
    # tra rong tren o vang dac (V3: ca 2 dong deu vang sau PICLENS vi 'Tuy'/'phát' bi bo phieu ha tin cay)
    # -> doc CA anh goc lan anh nhi phan, ghep 2 ket qua (khong bot chu nao so voi truoc)
    rgb = imageprep.load_image(io.BytesIO(b))
    g = rgb.convert("L").point(lambda v: 255 if v > 128 else 0)
    return pytesseract.image_to_string(rgb, lang="vie+eng") + "\n" + pytesseract.image_to_string(g, lang="vie+eng")


def opts(dst="vi", src="en", **kw):
    o = {"src_lang": src, "dst_lang": dst, "glossary": {}, "specialty": "general"}
    o.update(kw)
    return o


check("P0 DEFAULT_SETTINGS picture_text_redraw = True", C.DEFAULT_SETTINGS.get("picture_text_redraw") is True)

# ============================================================== PPTX
from pptx import Presentation  # noqa: E402
from pptx.util import Emu, Inches, Pt  # noqa: E402

PNG = {k: label_png(k) for k in ("Lymphocyte activation", "Bone marrow", "Antigen receptor", "Spleen tissue",
                                 "Thymus gland", "Mast cell")}


def build_pptx(path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank, title_only = prs.slide_layouts[6], prs.slide_layouts[5]
    # s1: anh thuong + chu van ban
    s1 = prs.slides.add_slide(blank)
    tb = s1.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(8), Inches(0.8))
    tb.text_frame.text = "The figure shows the cell."
    s1.shapes.add_picture(io.BytesIO(PNG["Lymphocyte activation"]), Inches(1), Inches(1.5), Inches(6))
    # s2: anh trong NHOM hinh (nhom bi co/dich)
    s2 = prs.slides.add_slide(blank)
    g = s2.shapes.add_group_shape()
    g.shapes.add_picture(io.BytesIO(PNG["Bone marrow"]), Inches(1), Inches(1), Inches(5))
    g.shapes.add_shape(1, Inches(7), Inches(1), Inches(2), Inches(1))
    # s3: ban dich qua dai -> hop vang duoi anh; co 1 hinh khac ben phai (khong duoc cham)
    s3 = prs.slides.add_slide(blank)
    s3.shapes.add_picture(io.BytesIO(PNG["Mast cell"]), Inches(1), Inches(0.8), Inches(6))
    other = s3.shapes.add_textbox(Inches(8), Inches(0.8), Inches(4), Inches(1))
    other.text_frame.text = "Side note text"
    # s4: khong con cho: tieu de (o giu cho KE THUA vi tri tu bo cuc) o tren, anh kin phan duoi -> ghi chu
    s4 = prs.slides.add_slide(title_only)
    s4.shapes.title.text = "Mast cells in tissue"
    tt = title_only.placeholders[0]
    top = int(tt.top + tt.height) + Inches(0.02)
    s4.shapes.add_picture(io.BytesIO(PNG["Mast cell"]), Inches(0), top, prs.slide_width, prs.slide_height - top)
    # s5: anh lam NEN hinh (blipFill cua p:sp)
    s5 = prs.slides.add_slide(blank)
    box = s5.shapes.add_shape(1, Inches(1), Inches(1), Inches(6), Inches(1.75))
    pic_tmp = s5.shapes.add_picture(io.BytesIO(PNG["Spleen tissue"]), Inches(8), Inches(5), Inches(1))
    rid = pic_tmp._element.blipFill.blip.rEmbed if hasattr(pic_tmp._element.blipFill, "blip") else None
    rid = pic_tmp._element.xpath(".//a:blip/@r:embed")[0]
    pic_tmp._element.getparent().remove(pic_tmp._element)
    from lxml import etree

    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    Rn = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    spPr = box._element.spPr
    for f in spPr.findall(f"{{{A}}}solidFill"):
        spPr.remove(f)
    bf = etree.Element(f"{{{A}}}blipFill")
    etree.SubElement(bf, f"{{{A}}}blip").set(f"{{{Rn}}}embed", rid)
    etree.SubElement(etree.SubElement(bf, f"{{{A}}}stretch"), f"{{{A}}}fillRect")
    geom = spPr.find(f"{{{A}}}prstGeom")
    geom.addnext(bf)
    # s6: anh tren BO CUC (slideLayout) - lap o moi trang dung bo cuc nay
    lay = prs.slide_layouts[1]
    tmp_s = prs.slides.add_slide(lay)
    lp = tmp_s.shapes.add_picture(io.BytesIO(PNG["Thymus gland"]), Inches(9), Inches(6), Inches(3))
    img_part = tmp_s.part.related_part(lp._element.xpath(".//a:blip/@r:embed")[0])
    lrid = lay.part.relate_to(img_part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image")
    lp._element.xpath(".//a:blip")[0].set(f"{{{Rn}}}embed", lrid)
    lay.shapes._spTree.append(lp._element)
    tmp_s.shapes.title.text = "Slide using layout with picture"
    prs.save(path)


pp = os.path.join(TMP, "deck.pptx")
build_pptx(pp)
CALLS.clear()
pd = os.path.join(TMP, "deck-vi.pptx")
rep = O.translate_office(pp, pd, make_tr(), opts())
ms, md = media(pp), media(pd)
print("  media:", {k: (len(v), md.get(k) != v) for k, v in ms.items()}, "| redrawn", rep.get("pictures_redrawn"),
      "| captions", rep.get("picture_captions"))


def media_of(label):
    for k, v in ms.items():
        if v == PNG[label]:
            return k
    return None


for lab, tag in (("Lymphocyte activation", "P1 anh thuong tren trang chieu"), ("Bone marrow", "P2 anh trong NHOM hinh"),
                 ("Spleen tissue", "P3 anh lam NEN hinh (blipFill)"), ("Thymus gland", "P4 anh tren BO CUC (slideLayout)")):
    k = media_of(lab)
    ok = k is not None and md.get(k) and md[k] != ms[k]
    txt = ocr_text(md[k]) if ok else ""
    vi = MAP[lab].split()[0]
    check(f"{tag}: anh da ve ban dich ('{vi}' doc lai duoc, khong con '{lab.split()[0]}')",
          ok and vi.lower() in txt.lower() and lab.split()[0] not in txt, (k, txt[:100]))
    if ok and EYE:
        for t_, b_ in (("goc", ms[k]), ("vi", md[k])):
            Image.open(io.BytesIO(b_)).save(os.path.join(EYE, f"pptx_{lab.split()[0]}_{t_}.png"))
    if ok:
        a0, a1 = Image.open(io.BytesIO(ms[k])), Image.open(io.BytesIO(md[k]))
        check(f"{tag}: cung kich thuoc anh", a0.size == a1.size, (a0.size, a1.size))
k = media_of("Mast cell")
check("P5 ban dich qua dai -> anh 'Mast cell' KHONG ve lai, chi chu goc to vang", k is not None and only_highlight(ms[k], md[k]))
prs2 = Presentation(pd)
SW, SH = prs2.slide_width, prs2.slide_height


def boxes(slide):
    out = []
    for sh in slide.shapes:
        out.append((sh.name, sh.left, sh.top, sh.left + sh.width, sh.top + sh.height, sh))
    return out


s3 = prs2.slides[2]
cap = [b for b in boxes(s3) if b[0].startswith("SachDich")]
check("P6 trang 3: co 1 hop chu ban dich (ten SachDich...)", len(cap) == 1, [b[0] for b in boxes(s3)])
if cap:
    c = cap[0]
    sh = c[5]
    check("P7 hop chu chua ban dich 'Tế bào mast'", "Tế bào mast" in sh.text_frame.text, sh.text_frame.text[:80])
    fill = sh._element.xpath(".//p:spPr/a:solidFill/a:srgbClr/@val")
    check("P8 hop chu NEN VANG (FFFF00)", fill == ["FFFF00"], fill)
    check("P9 hop chu nam TRONG trang chieu", c[1] >= 0 and c[2] >= 0 and c[3] <= SW and c[4] <= SH, c[1:5])
    pic = [b for b in boxes(s3) if b[5].shape_type == 13][0]
    others = [b for b in boxes(s3) if b[0] != c[0]]
    ov = [b[0] for b in others if not (c[3] <= b[1] or c[1] >= b[3] or c[4] <= b[2] or c[2] >= b[4])]
    check("P10 hop chu KHONG cham hinh nao khac (anh, hop chu ben phai)", not ov, ov)
    check("P11 hop chu ngay DUOI anh (cach < 0.2 in)", 0 <= c[2] - pic[4] < Inches(0.2), (c[2], pic[4]))
    # chu phai vua hop: uoc luong bang PIL voi phong Arial/DejaVu cung co
    szs = sh._element.xpath(".//a:rPr/@sz")
    fs = int(szs[0]) / 100 if szs else 12
    f = font(int(fs * 4))  # 4 px / pt
    wpx = (c[3] - c[1] - Emu(91440)) / 12700 * 4
    lines, cur = 0, ""
    for para in sh.text_frame.text.split("\n"):
        lines += 1
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if f.getlength(t) > wpx:
                lines += 1
                cur = w
            else:
                cur = t
    need = lines * fs * 1.2 * 12700 + 45720
    check("P12 chu trong hop KHONG tran (so dong do bang phong that <= chieu cao hop)", need <= (c[4] - c[2]),
          (lines, need, c[4] - c[2]))
s4 = prs2.slides[3]
check("P13 trang 4 (khong con cho): KHONG them hop chu len trang", not [b for b in boxes(s4) if b[0].startswith("SachDich")],
      [b[0] for b in boxes(s4)])
nt = s4.notes_slide.notes_text_frame.text if s4.has_notes_slide else ""
check("P14 trang 4: ban dich vao GHI CHU trang chieu", "Tế bào mast" in nt, nt[:100])
hl = s4.notes_slide.notes_text_frame._txBody.xpath(".//a:highlight") if s4.has_notes_slide else []
check("P15 ghi chu TO VANG (a:highlight)", bool(hl))
ws = rep.get("warnings") or []
w4 = [w for w in ws if "ghi chú của trang chiếu" in w]
check("P16 canh bao 'ghi chu trang chieu 4' cho nguoi dung", w4 and "4" in w4[0], ws)
from app import warn_i18n as W  # noqa: E402

if w4:
    check("P17 canh bao ghi chu co ban en / fr", "slide notes" in W.for_user(w4[0], "en")
          and "notes de la diapositive" in W.for_user(w4[0], "fr"), (W.for_user(w4[0], "en"), W.for_user(w4[0], "fr")))
check("P18 dem 'Đã vẽ bản dịch lên N hình' co trong canh bao", any("Đã vẽ bản dịch lên" in w for w in ws), ws)
with zipfile.ZipFile(pd) as z:
    bad = z.testzip()
check("P19 file pptx dich mo lai duoc (zip + python-pptx)", bad is None and len(prs2.slides) == 6)
# van ban thuong van duoc dich
check("P20 chu van ban trang 1 van duoc dich", any("[vi]" in (sh.text_frame.text if sh.has_text_frame else "")
                                                  for sh in prs2.slides[0].shapes))
if EYE:
    import shutil

    shutil.copy(pd, os.path.join(EYE, "deck-vi.pptx"))
    shutil.copy(pp, os.path.join(EYE, "deck_src.pptx"))

# ============================================================== Tieng Viet trong anh
from docx import Document  # noqa: E402
from docx.shared import Inches as DIn  # noqa: E402


def make_docx(path, pngs, text="Đoạn văn bản."):
    d = Document()
    d.add_paragraph(text)
    for p in pngs:
        d.add_picture(io.BytesIO(p), width=DIn(4))
    d.add_paragraph("Hết.")
    d.save(path)


VI_PNG = label_png(["Tủy sống chủ động", "Bệnh thận nguyên phát"])
dv = os.path.join(TMP, "vi.docx")
make_docx(dv, [VI_PNG])
CALLS.clear()
o = os.path.join(TMP, "vi-vi.docx")
rep = O.translate_office(dv, o, make_tr(), opts(dst="vi", src="auto"))
check("V1 nhan tieng Viet, dich sang tieng Viet -> anh GIU NGUYEN BYTE", media(dv) == media(o), rep.get("pictures_redrawn"))
check("V2 ... va KHONG goi dich chu trong anh", not any(c in ("Tủy sống chủ động", "Bệnh thận nguyên phát") or "Tủy" in c
                                                      for c in CALLS), CALLS)
CALLS.clear()
o = os.path.join(TMP, "vi-en.docx")
rep = O.translate_office(dv, o, make_tr(), opts(dst="en", src="vi"))
m0, m1 = media(dv), media(o)
k = next(iter(m0))
txt = ocr_text(m1[k]) if m1.get(k) != m0[k] else ""
check("V3 nhan tieng Viet, dich vi->en -> anh doi, doc lai thay 'spinal'/'kidney'",
      m1.get(k) != m0[k] and ("spinal" in txt.lower() or "kidney" in txt.lower()), (rep.get("pictures_redrawn"), txt[:120]))
if EYE and m1.get(k) != m0[k]:
    Image.open(io.BytesIO(m1[k])).save(os.path.join(EYE, "vi_en.png"))

# anh tron: 1 dong Anh + 1 dong Viet, dich sang Viet -> chi dong Anh doi
MIX = label_png(["Antigen receptor", "Tủy sống chủ động"])
dm = os.path.join(TMP, "mix.docx")
make_docx(dm, [MIX], "The text.")
o = os.path.join(TMP, "mix-vi.docx")
CALLS.clear()
rep = O.translate_office(dm, o, make_tr(), opts())
m0, m1 = media(dm), media(o)
k = next(iter(m0))
changed = m1.get(k) != m0[k]
if changed:
    a0 = np.asarray(Image.open(io.BytesIO(m0[k])).convert("RGB")).astype(int)
    a1 = np.asarray(Image.open(io.BytesIO(m1[k])).convert("RGB")).astype(int)
    top = np.abs(a1[30:120] - a0[30:120]).sum()
    bot = np.abs(a1[130:250] - a0[130:250]).sum()
    check("M1 anh tron: dong Anh (tren) DOI", top > 0, top)
    check("M2 anh tron: dong Viet (duoi) GIU NGUYEN tung pixel", bot == 0, bot)
    if EYE:
        Image.open(io.BytesIO(m1[k])).save(os.path.join(EYE, "mix_vi.png"))
else:
    check("M1 anh tron: dong Anh (tren) DOI", False, rep.get("warnings"))

# ============================================================== ban dich trung goc / bo dich loi
ECHO.add("Thymus gland")
de = os.path.join(TMP, "echo.docx")
make_docx(de, [label_png("Thymus gland")], "The text.")
o = os.path.join(TMP, "echo-vi.docx")
rep = O.translate_office(de, o, make_tr(), opts())
m0, m1 = media(de), media(o)
k = next(iter(m0))
if m1.get(k) != m0[k]:
    a1 = np.asarray(Image.open(io.BytesIO(m1[k])).convert("RGB")).astype(int)
    a0 = np.asarray(Image.open(io.BytesIO(m0[k])).convert("RGB")).astype(int)
    dk = np.argwhere(a0[:, 230:].sum(axis=2) < 200)
    y0_, x0_ = dk.min(axis=0)
    y1_, x1_ = dk.max(axis=0)
    reg1, reg0 = a1[y0_:y1_ + 1, 230 + x0_:230 + x1_ + 1], a0[y0_:y1_ + 1, 230 + x0_:230 + x1_ + 1]
    # V168-NEXT-1 (d): PC Windows (Arial) - vien chu khu rang cua (pha muc den + nen vang, vd (207,207,0)) truoc day
    # khong tinh la vang cung khong la muc (nguong < 200) -> 0.927 du nen vang PHU KIN (soat mat echo_cmp.png).
    # Tinh "phu vang" = pixel to vang HOAC pha muc tren nen vang (B < 30, R ~ G); va nen vang thuan phai >= 50 % khung.
    pure = ((reg1[..., 0] > 230) & (reg1[..., 1] > 230) & (reg1[..., 2] < 30)).mean()
    tint = ((reg1[..., 2] < 30) & (np.abs(reg1[..., 0] - reg1[..., 1]) < 25)).mean()
    yel = tint if pure >= 0.5 else pure
    dark0 = reg0.sum(axis=2) < 200
    keep = (np.abs(reg1[..., :2] - reg0[..., :2]).sum(axis=2) == 0)[dark0].mean() if dark0.any() else 0
    check("E1 ban dich trung goc -> nen VANG dac sau dong chu (nen vang + net chu >= 95% khung chu)", yel >= 0.95, round(float(yel), 3))
    check("E2 ... net chu goc giu nguyen (kenh R,G khong doi tai net chu)", keep >= 0.99, keep)
    check("E3 khong cham phan hinh ve (vong tron trai giu nguyen)", np.abs(a1[:, :230] - a0[:, :230]).sum() == 0)
else:
    check("E1 ban dich trung goc -> nen VANG dac", False, rep.get("warnings"))
ECHO.clear()

RAISE.add("Antigen receptor")
dr = os.path.join(TMP, "raise.docx")
make_docx(dr, [label_png("Antigen receptor")], "The text.")
o = os.path.join(TMP, "raise-vi.docx")
rep = O.translate_office(dr, o, make_tr(), opts())
check("X1 bo dich loi -> anh KHONG ve lai, chu goc to vang", all(only_highlight(media(dr)[n], media(o)[n]) for n in media(dr)))
paras = Document(o).paragraphs
capv = [p for p in paras if "Antigen" in p.text and any(r.font.highlight_color is not None for r in p.runs)]
check("X2 ... chu goc trong anh thanh doan TO VANG ngay sau anh", bool(capv), [p.text for p in paras])
wx = [w for w in rep.get("warnings") or [] if "chưa dịch được" in w]
check("X3 ... canh bao 'chua dich duoc' (khong im lang)", bool(wx), rep.get("warnings"))
if wx:
    check("X4 canh bao co ban en / fr", "could not be translated" in W.for_user(wx[0], "en")
          and "n'a pas pu être traduit" in W.for_user(wx[0], "fr"), (W.for_user(wx[0], "en"), W.for_user(wx[0], "fr")))
RAISE.clear()

# ============================================================== loi bat ngo trong buoc ve -> file van dung, co canh bao
import app.picture_text as _PXm

_orig_redraw = _PXm.redraw


def _boom(*a, **k):
    raise RuntimeError("boom")


_PXm.redraw = _boom
try:
    db = os.path.join(TMP, "boom.docx")
    make_docx(db, [label_png("Thymus gland")], "The text.")
    o = os.path.join(TMP, "boom-vi.docx")
    rep = O.translate_office(db, o, make_tr(), opts())
    ok_open = True
    try:
        Document(o)
    except Exception:  # noqa: BLE001
        ok_open = False
    check("B1 loi bat ngo khi ve -> file dich van tao + mo duoc, anh giu nguyen byte", ok_open and media(o) == media(db))
    wb = [w for w in rep.get("warnings") or [] if "CHƯA được dịch" in w]
    check("B2 ... co canh bao 'chu trong anh CHUA duoc dich' (khong im lang)", bool(wb), rep.get("warnings"))
finally:
    _PXm.redraw = _orig_redraw

bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
