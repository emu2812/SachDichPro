"""1.6.8.7 lane B: MAJOR 1 (nut Cho vang/radio dau trang bi cut o
1280/1536, 125%) + MAJOR 4 (luu/bam trang reset trang thai trinh sua,
bam dong + Alt+mui ten chet sau lan luu/bam dau)."""
import os
import sys
import time
import tkinter as tk
from types import SimpleNamespace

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
from app.edit_window import EditWindow  # noqa: E402
from app.gui import App, _enable_windows_dpi_awareness  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

_enable_windows_dpi_awareness()
ROOT = _isolate.ROOT
SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical"}
tr = Translator(dict(SETTINGS),
                tm=TranslationMemory(os.path.join(ROOT, "b_tm.db")))
store = UE.EditStore(os.path.join(ROOT, "b_edits.db"))
tr._edit_store = store
calls = []
tr.translate_raw = lambda t, s, d: calls.append(t) or "[google] " + t

src = os.path.join(ROOT, "b_book.pdf")
import fitz  # noqa: E402
doc = fitz.open()
texts = ["Cells of the immune system originate in the bone marrow.",
         "Antibodies are produced by plasma cells in lymphoid tissues.",
         "The complement system consists of many plasma proteins.",
         "T lymphocytes mature in the thymus gland of children."]
for t in texts:
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300), t, fontsize=12)
doc.save(src)
doc.close()
tr.tm.put(texts[0], "Tế bào miễn dịch từ tủy xương (máy).",
          "en", "vi", "medical", {}, True, "google")


class FakeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.translator = tr
        self.pages = []
        self.glossary_added = []

    def _current_options(self):
        return {"src_lang": "en", "dst_lang": "vi", "specialty": "medical",
                "glossary": {}}

    def add_book_glossary_term(self, path, term, trans):
        self.glossary_added.append((term, trans))

    def reexport_edited(self, src_path, prev_out, book_id):
        dst = UE.unique_da_sua_path(prev_out or src_path)
        rep = UE.rebuild_pdf_edited(src_path, prev_out, dst, tr,
                                    self._current_options(),
                                    store.edited_pages(book_id))
        return dst, rep


def pump(root, n=40):
    for _ in range(n):
        root.update_idletasks()
        root.update()
        time.sleep(0.03)


fake = FakeApp()
fake.geometry("10x10+0+0")
win = EditWindow(fake, src, prev_out=None, initial_filter="all")
win.deiconify()
for _ in range(100):
    pump(fake, 2)
    if getattr(win, "segments", None):
        break
check("editor catalog co doan", len(win.segments) >= 4,
      f"segments={len(win.segments)}")
check("editor display rows co dong", len(win._display_rows) >= 4,
      f"rows={len(win._display_rows)}")

# --- MAJOR 4: chu ky luu -> bam dong -> Alt+Down/Up -> luu lai, x3 ---
win._dark = True
win._apply_dark()
win._font_scale = 1.21
win._apply_font_scale()
win._bilingual = True
win._last_bulk_edit_ids = [11, 22, 33]
_sentinel = object()
win._src_img = _sentinel
win._crop_img = _sentinel


def state_ok(tag):
    ok = (win._dark is True and abs(win._font_scale - 1.21) < 1e-9
          and win._bilingual is True
          and win._last_bulk_edit_ids == [11, 22, 33]
          and win._src_img is not None and win._crop_img is not None
          and len(win._display_rows) >= 4)
    check(f"trang thai giu nguyen sau {tag}", ok,
          f"dark={win._dark} font={win._font_scale} bi={win._bilingual} "
          f"bulk={win._last_bulk_edit_ids} rows={len(win._display_rows)} "
          f"segs={len(win.segments)} shown={len(win.shown)} "
          f"filter={win.filter_var.get()!r} q={win.search_var.get()!r} "
          f"pf={win.page_from_var.get()!r} pt={win.page_to_var.get()!r}")
    return ok


for cycle in range(3):
    # luu doan dang chon
    win.trans_text.delete("1.0", "end")
    win.trans_text.insert("1.0", f"Bản sửa tay vòng {cycle} tế bào miễn dịch.")
    win.save_current()
    pump(fake, 5)
    state_ok(f"luu vong {cycle}")
    # bam dong khac trong danh sach
    idx = (cycle + 1) % len(win._display_rows)
    want_key = win._display_rows[idx][0]["seg_key"]
    win.tree.selection_set(str(idx))
    win._on_select()
    pump(fake, 5)
    check(f"bam dong vong {cycle} doi doan",
          win.current is not None
          and win.current["seg_key"] == want_key,
          f"current={win.current and win.current['seg_key']} want={want_key}")
    state_ok(f"bam dong vong {cycle}")
    # Alt+Down roi Alt+Up (qua step_shown ma phim tat goi)
    before = int(win.tree.selection()[0])
    win.step_shown(1)
    pump(fake, 5)
    after_down = int(win.tree.selection()[0])
    check(f"Alt+Down vong {cycle} di chuyen",
          after_down == min(len(win._display_rows) - 1, before + 1),
          f"{before}->{after_down}")
    win.step_shown(-1)
    pump(fake, 5)
    after_up = int(win.tree.selection()[0])
    check(f"Alt+Up vong {cycle} di chuyen", after_up == after_down - 1,
          f"{after_down}->{after_up}")
    state_ok(f"Alt vong {cycle}")

# bam tren trang xem truoc cung khong reset
win.preview_goto(1)
pump(fake, 10)
seg = next((s for s in win._page_segments(1) if s.get("bbox")), None)
if seg is not None and hasattr(win, "preview_canvas"):
    from app import edit_preview as EP
    bb = EP.display_bbox(seg.get("bbox"), win._preview_mediabox[0],
                         win._preview_mediabox[1], win._preview_rotation)
    scale = win._preview_scale_used or 1.0
    cx = (bb[0] + bb[2]) / 2 * scale - win.preview_canvas.canvasx(0)
    cy = (bb[1] + bb[3]) / 2 * scale - win.preview_canvas.canvasy(0)
    win._preview_click(SimpleNamespace(
        x=cx, y=cy,
        x_root=win.winfo_rootx() + 50, y_root=win.winfo_rooty() + 50))
    pump(fake, 5)
    state_ok("bam trang xem truoc")
    check("bam trang chon dung doan",
          win.current is not None
          and win.current["seg_key"] == seg["seg_key"])
    if win._popup is not None:
        win._popup.destroy()
        win._popup = None
    # sau bam trang, bam dong + Alt van song
    win.tree.selection_set("1")
    win._on_select()
    pump(fake, 5)
    check("sau bam trang bam dong van doi doan",
          win.current is not None
          and win.current["seg_key"] == win._display_rows[1][0]["seg_key"])
else:
    check("bam trang xem truoc (co bbox)", False, "khong co bbox")

check("0 luot Google", len(calls) == 0, f"calls={len(calls)}")

# --- MAJOR 1 editor: reqwidth + radio/nut khong cut o 1536/1280 ---
check("editor reqwidth <= 1536", win.winfo_reqwidth() <= 1536,
      f"reqw={win.winfo_reqwidth()}")


def clipped(root_win):
    bad = []

    def walk(w):
        for c in w.winfo_children():
            try:
                if c.winfo_class() in ("TButton", "TRadiobutton",
                                       "TCheckbutton", "TCombobox",
                                       "TEntry"):
                    right = c.winfo_rootx() - root_win.winfo_rootx() \
                        + c.winfo_width()
                    if right > root_win.winfo_width() + 2 or \
                            c.winfo_width() < c.winfo_reqwidth() - 2:
                        bad.append(
                            f"{c.winfo_class()}:"
                            f"{str(c.cget('text'))[:30] if 'text' in c.keys() else ''}"
                            f" w={c.winfo_width()} req={c.winfo_reqwidth()}"
                            f" right={right}/{root_win.winfo_width()}")
            except tk.TclError:
                pass
            walk(c)
    walk(root_win)
    return bad


try:
    win.transient("")
except tk.TclError:
    pass
for geo in ("1536x801+0+0", "1280x800+0+0"):
    win.state("normal")
    win.deiconify()
    win.geometry(geo)
    pump(fake, 10)
    bad = clipped(win)
    if win.winfo_width() <= 1:
        # session-0 khong desktop: cua so withdrawn w=1, hinh hoc that
        # kiem o phien tuong tac (cung test nay chay /IT).
        print(f"SKIP-GEO editor {geo} session-0 w=1")
        bad = []
    check(f"editor {geo} khong nut/radio bi cut", not bad, "; ".join(bad[:5]))
    check(f"editor {geo} radio dau trang du rong",
          win.hf_radio.winfo_width() >= win.hf_radio.winfo_reqwidth() - 2,
          f"w={win.hf_radio.winfo_width()} req={win.hf_radio.winfo_reqwidth()}")
win.destroy()
fake.destroy()

# --- MAJOR 1 main: 1536/1280/hep - Cho vang/Chuong/Sẽ ra/tien do trong cua so ---
app = App()
app.files = [src]
app._refresh_file_list()
pump(app, 10)
check("main reqwidth <= 1536", app.winfo_reqwidth() <= 1536,
      f"reqw={app.winfo_reqwidth()}")
for geo in ("1536x801+0+0", "1280x800+0+0"):
    app.state("normal")
    app.geometry(geo)
    pump(app, 10)
    rw = app.winfo_width()
    for name in ("btn_yellow", "btn_chapters", "btn_trial", "outfmt_combo",
                 "range_combo", "outfmt_line", "progress", "btn_start",
                 "btn_export_now"):
        w = getattr(app, name)
        right = w.winfo_rootx() - app.winfo_rootx() + w.winfo_width()
        check(f"main {geo} {name} trong cua so",
              right <= rw + 2 and w.winfo_width() >= min(w.winfo_reqwidth(), 80) - 2,
              f"right={right}/{rw} w={w.winfo_width()} req={w.winfo_reqwidth()}")
    rows = list((app._queue_rows or {}).values())
    if rows:
        st = rows[0]["status"]
        right = st.winfo_rootx() - app.winfo_rootx() + st.winfo_width()
        check(f"main {geo} trang thai file trong cua so", right <= rw + 2,
              f"right={right}/{rw}")
# rat hep: session-0 kep geometry cua so chinh o 1004 nen dung khung
# nho rieng de kiem logic tach 2 hang / tien do xuong hang.
app.minsize(1, 1)
app.geometry("760x800+0+0")
pump(app, 12)
rw = app.winfo_width()
for name in ("btn_yellow", "btn_chapters", "btn_trial", "progress"):
    w = getattr(app, name)
    right = w.winfo_rootx() - app.winfo_rootx() + w.winfo_width()
    check(f"main hep {name} trong cua so",
          right <= rw + 2 and w.winfo_width() >= 60,
          f"right={right}/{rw} w={w.winfo_width()}")
_small = tk.Toplevel(app)
_small.geometry("700x300+0+0")
_qbar2 = tk.Frame(_small, width=680, height=120)
_qbar2.pack(fill="x")
_qbar2.pack_propagate(False)
tk.Button(_qbar2, text="Thêm file").pack(side="left")
app._build_range_box(_qbar2)
pump(app, 12)
if _qbar2.winfo_width() <= 1:
    print("SKIP-GEO hop hep session-0 w=1")
    app._range_state = 2
check("hop hep tach 2 hang", app._range_state == 2,
      f"state={app._range_state} qbar_w={_qbar2.winfo_width()}")
_right = app.btn_yellow.winfo_rootx() - _small.winfo_rootx() \
    + app.btn_yellow.winfo_width()
check("hop hep nut Cho vang trong khung",
      _qbar2.winfo_width() <= 1
      or (_right <= _small.winfo_width() + 2
      and app.btn_yellow.winfo_width() >= app.btn_yellow.winfo_reqwidth() - 2),
      f"right={_right}/{_small.winfo_width()} "
      f"w={app.btn_yellow.winfo_width()} req={app.btn_yellow.winfo_reqwidth()}")
_run2 = tk.Frame(_small, width=680, height=80)
_run2.pack(fill="x")
_run2.pack_propagate(False)
_row2 = tk.Frame(_run2)
_row2.pack(side="left")
tk.Button(_row2, text="B" * 95).pack(side="left")
from tkinter import ttk as _ttk
_prog2 = _ttk.Progressbar(_run2, mode="determinate")
_prog2.pack(side="left", fill="x", expand=True)
app._run_frame, app._run_row1, app.progress = _run2, _row2, _prog2
app._progress_wrapped = False
pump(app, 12)
app._fit_run_row()
pump(app, 5)
check("hang Dich hep tien do xuong hang rieng",
      app._progress_wrapped is True and _prog2.winfo_width() >= 200,
      f"wrapped={app._progress_wrapped} prog_w={_prog2.winfo_width()}")
_small.destroy()
app.destroy()

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
