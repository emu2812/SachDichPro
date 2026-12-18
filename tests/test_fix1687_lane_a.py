"""Hoi quy 1.6.8.7 lane A (MAJOR 2/3/5 cua kiem tra lai 1.6.8.6):
sua doan giu-goc khoi gop nhieu gach khong mat/thoai lui khi xuat lai,
luu sua het vang trong FILE, so pha ghi khong lam mo coi ban sua,
don vi con dai nhan ban sua o duong dung lai du phong. Fixture tong
hop, chay tren PC, 0 Google/Lens."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import user_edits as UE  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical",
            "picture_text_redraw": True}
ROOT = _isolate.ROOT
OPTS = dict(SETTINGS, src_lang="en", dst_lang="vi", specialty="medical",
            glossary={}, overwrite=True)


def make_tr():
    fd, path = tempfile.mkstemp(prefix="fix1687_tm_", suffix=".db", dir=ROOT)
    os.close(fd)
    os.unlink(path)
    tr = Translator(dict(SETTINGS), tm=TranslationMemory(path))
    calls = []
    tr.translate_raw = lambda text, src, dst: \
        calls.append(text) or "[google] " + text
    return tr, calls


def put(tr, orig, trans):
    tr.tm.put(orig, trans, "en", "vi", "medical", {}, True, "google")


# Ba gach dau dong dai: khoi danh muc gop ca ba, pha ghi tach tung gach
# (moi gach <40% khoi) - dung hinh loi Roitt p88.
BULLETS = [
    "Alpha cells patrol the peripheral tissues and report invading "
    "microbes to the local lymph node through soluble mediator signals.",
    "Beta cells mature inside the bone marrow and then migrate to the "
    "spleen where they wait for antigen arriving through the blood stream.",
    "Gamma cells remember earlier encounters and expand rapidly when the "
    "same antigen appears again during a later secondary immune response.",
]
BULLETS_VI = [
    "Te bao alpha tuan tra mo ngoai vi va bao cao vi khuan xam nhap.",
    "Te bao beta truong thanh trong tuy xuong roi di chuyen den lach.",
    "Te bao gamma ghi nho cac lan gap truoc va tang sinh nhanh chong.",
]
BLOCK = " ".join(BULLETS)
EDIT = "[BAN-SUA-TAY] Te bao alpha, beta va gamma phoi hop bao ve co the."

import fitz  # noqa: E402

# --- 1. Va tai cho tren file da giao: sua xuat hien, het vang, ke nguyen ---
src_pdf = os.path.join(ROOT, "fix1687_src.pdf")
prev_pdf = os.path.join(ROOT, "fix1687_prev.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(320, 80, 545, 400), BLOCK, fontsize=11)
pg.insert_textbox(fitz.Rect(50, 80, 300, 200),
                  "Neighbour column text that must stay untouched.",
                  fontsize=11)
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(50, 80, 545, 200),
                  "Second page body text for the neighbour check.",
                  fontsize=11)
doc.save(src_pdf)
doc.close()

doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(320, 80, 545, 400), "\n".join(BULLETS_VI),
                  fontsize=11)
pg.insert_textbox(fitz.Rect(50, 80, 300, 200),
                  "Cot ke phai giu nguyen khong doi.", fontsize=11)
a = pg.add_highlight_annot(fitz.Rect(320, 80, 545, 400))
a.set_info(title="SachDich Pro",
           content="SachDich: giu nguyen ban goc (chua dich) - can xem lai")
a.update()
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(50, 80, 545, 200),
                  "Trang hai giu nguyen.", fontsize=11)
doc.save(prev_pdf)
doc.close()

tr, calls = make_tr()
store = UE.EditStore(os.path.join(ROOT, "fix1687_edits.db"))
tr._edit_store = store
book = tr.set_book_context(src_pdf)
store.replace_segments(book, [
    {"page": 1, "seg_id": "p0001-b001", "role": "body",
     "bbox": [320, 80, 545, 400], "orig": BLOCK,
     "trans": BLOCK, "status": "kept_original",
     "reason_code": "kept_original"},
    {"page": 1, "seg_id": "p0001-b002", "role": "body",
     "bbox": [50, 80, 300, 200],
     "orig": "Neighbour column text that must stay untouched.",
     "trans": "Cot ke phai giu nguyen khong doi.",
     "status": "translated", "reason_code": ""},
    {"page": 2, "seg_id": "p0002-b001", "role": "body",
     "bbox": [50, 80, 545, 200],
     "orig": "Second page body text for the neighbour check.",
     "trans": "Trang hai giu nguyen.", "status": "translated",
     "reason_code": ""},
])
store.save_edit(book, BLOCK, EDIT, scope="occurrence", src="en", dst="vi",
                prev_trans=BLOCK, reason_code="kept_original", page=1,
                seg_id="p0001-b001", role="body", bbox=[320, 80, 545, 400])
dst_pdf = os.path.join(ROOT, "fix1687_out.pdf")
rep = UE.rebuild_pdf_edited(src_pdf, prev_pdf, dst_pdf, tr, dict(OPTS),
                            store.edited_pages(book))
check("va tai cho dung doan da sua (khong dung lai trang)",
      rep.get("patch_mode") == "in_place"
      and rep.get("patched_segments") == 1, str(rep))
with fitz.open(prev_pdf) as a_doc, fitz.open(dst_pdf) as b_doc:
    t_prev = [a_doc[i].get_text() for i in range(len(a_doc))]
    t_new = [b_doc[i].get_text() for i in range(len(b_doc))]
    annots_new = len(list(b_doc[0].annots() or []))
check("ban sua xuat hien dung 1 lan trong file",
      t_new[0].count("[BAN-SUA-TAY]") == 1, t_new[0][:200])
check("luu sua het chu thich vang trong file", annots_new == 0,
      str(annots_new))
check("cot ke va trang ke giong het ban truoc",
      "Cot ke phai giu nguyen khong doi." in t_new[0]
      and t_prev[1] == t_new[1])
check("khong thoai lui ve tieng Anh cua khoi da sua",
      "Alpha cells patrol" not in t_new[0])
segs_after = store.list_segments(book)
check("danh muc khong bi ghi de: 3 doan, 1 edited, 0 mo coi",
      len(segs_after) == 3
      and sum(1 for s in segs_after if s["edited"]) == 1
      and store.unattached_edits(book) == [],
      f"{len(segs_after)} {store.unattached_edits(book)}")
check("va tai cho 0 Google", calls == [], str(calls))

# --- 2. Duong dung lai du phong: don vi con dai khong bi de trong ---
tr2, calls2 = make_tr()
store2 = UE.EditStore(os.path.join(ROOT, "fix1687_edits2.db"))
tr2._edit_store = store2
book2 = tr2.set_book_context(src_pdf)
for o, v in zip(BULLETS, BULLETS_VI):
    put(tr2, o, v)
store2.save_edit(book2, BLOCK, EDIT, scope="occurrence", page=1,
                 seg_id="p0001-b001")
outs = []
for i, b in enumerate(BULLETS):
    with tr2.segment_context(page=1, seg_id=f"p0001-b00{i + 3}"):
        outs.append(tr2.translate_paragraph(b, "en", "vi", {}, "medical"))
check("don vi con dai dau tien nhan ban sua ca khoi",
      outs[0] == EDIT, repr(outs[0][:80]))
check("don vi con dai con lai dich thuong, khong de trong/tieng Anh",
      outs[1] == BULLETS_VI[1] and outs[2] == BULLETS_VI[2],
      repr(outs[1:]))
check("containment 0 Google", calls2 == [], str(calls2))

# Ban sua DAI ca khoi: chia lat theo ti le don vi con, khong mat.
tr2b, calls2b = make_tr()
store2b = UE.EditStore(os.path.join(ROOT, "fix1687_edits2b.db"))
tr2b._edit_store = store2b
book2b = tr2b.set_book_context(src_pdf)
LONG_EDIT = ("[BAN-SUA-DAI] " + " ".join(
    f"cau sua thu {i} mo ta co che mien dich chi tiet." for i in range(30)))
store2b.save_edit(book2b, BLOCK, LONG_EDIT, scope="occurrence", page=1,
                  seg_id="p0001-b001")
chunks = []
for i, b in enumerate(BULLETS):
    with tr2b.segment_context(page=1, seg_id=f"p0001-b00{i + 3}"):
        chunks.append(tr2b.translate_paragraph(b, "en", "vi", {},
                                               "medical"))
check("ban sua dai chia lat: lat dau co dau, ghep lai du ban sua",
      chunks[0].startswith("[BAN-SUA-DAI]")
      and " ".join(chunks).split() == LONG_EDIT.split()[:len(
          " ".join(chunks).split())]
      and len(" ".join(chunks)) >= 0.8 * len(LONG_EDIT),
      repr([c[:40] for c in chunks]))
check("ban sua dai 0 Google", calls2b == [], str(calls2b))

# --- 3. So pha ghi phan doan khac khong lam mo coi ban sua ---
report = {"para_records": {1: [
    {"id": f"p0001-b00{i + 3}", "role": "body",
     "bbox": [320, 80 + i * 100, 545, 170 + i * 100],
     "src_text": BULLETS[i], "trans_text": BULLETS_VI[i],
     "status": "translated", "flags": []} for i in range(3)]},
    "pic_lines": []}
UE.persist_write_ledger(store, book, report, src_pdf, dict(OPTS),
                        merge=True)
segs3 = store.list_segments(book)
check("so pha ghi giu doan edited (khong mo coi)",
      any(s["edited"] and s["trans"] == EDIT for s in segs3)
      and store.unattached_edits(book) == [],
      f"{[(s['seg_id'], s['status']) for s in segs3]}")

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
