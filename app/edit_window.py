"""Cua so sua ban dich trong app (thiet ke EDIT_TRANSLATION_DESIGN.md).

Mo tu nut "Cho vang", the hoan thanh, chuot phai file da dich. Sua tay
luu vao user_edits.db, het vang ngay, xuat lai file -da-sua 0 luot
Google/Lens. Lech so/lieu chi nhac thong tin, khong chan luu.
"""
from __future__ import annotations

import os
import re
import queue
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import edit_preview as EP
from . import user_edits as UE

FILTERS = [
    ("yellow", "Chỗ vàng"),
    ("focus", "Tập trung (vàng + kề)"),
    ("kept_original", "Giữ nguyên gốc"),
    ("near_match", "Gần khớp"),
    ("not_fit", "Không vừa khung"),
    ("number_mismatch", "Lệch số/liều"),
    ("picture_text", "Chữ trong hình"),
    ("labels", "Nhãn ngắn"),
    ("edited", "Đã sửa"),
    ("unreviewed", "Chưa soát"),
    ("bookmarked", "Đã đánh dấu trang"),
    ("all", "Tất cả đoạn"),
]
YELLOW_STATUSES = {"yellow", "kept_original", "near_match", "not_fit",
                   "number_mismatch"}


def segment_matches(seg, filt, query="", page_from=None, page_to=None):
    if page_from is not None and seg["page"] < page_from:
        return False
    if page_to is not None and seg["page"] > page_to:
        return False
    st = seg.get("status") or ""
    if filt == "yellow" and st not in YELLOW_STATUSES:
        return False
    if filt == "picture_text" and seg.get("role") != "picture_text" \
            and st != "picture_text":
        return False
    if filt == "edited" and not seg.get("edited"):
        return False
    if filt == "unreviewed" and (seg.get("reviewed") or seg.get("edited")):
        return False
    if filt == "labels" and not seg.get("is_label"):
        return False
    if filt == "bookmarked" and not seg.get("bookmarked"):
        return False
    if filt not in ("all", "yellow", "focus", "picture_text", "edited",
                    "unreviewed", "labels", "bookmarked") and st != filt:
        return False
    if query:
        q = query.lower()
        if q not in (seg.get("orig") or "").lower() \
                and q not in (seg.get("trans") or "").lower():
            return False
    return True


ROLE_ORDER = {"body": 0, "caption": 1, "heading": 2, "table_cell": 3,
              "header_footer": 4, "picture_text": 5}


def body_first(segments):
    """Than bai/chu thich/tieu de truoc, nhan ngan sau (trong tung trang);
    nhan van toi duoc bang bo loc 'Nhan ngan' / cuon xuong."""
    return sorted(segments or [], key=lambda s: (
        int(s.get("page") or 0), 1 if s.get("is_label") else 0,
        ROLE_ORDER.get(s.get("role") or "body", 6), str(s.get("seg_id"))))


def group_label_rows(segments):
    """Gop nhan ngan giong het (cung chu + trang thai) thanh 1 dong dem
    so cho; doan than bai khong bao gio gop. Tra [(seg, so_cho)]."""
    rows, seen = [], {}
    for seg in segments or []:
        if seg.get("is_label"):
            key = (seg.get("orig"), seg.get("status"))
            if key in seen:
                rows[seen[key]] = (rows[seen[key]][0],
                                   rows[seen[key]][1] + 1)
                continue
            seen[key] = len(rows)
        rows.append((seg, 1))
    return rows


class EditWindow(tk.Toplevel):
    def __init__(self, app, src_path, prev_out=None, initial_filter="yellow"):
        super().__init__(app)
        self.app = app
        self.src_path = src_path
        self.prev_out = prev_out
        self.store = app.translator.edit_store()
        self.book_id = app.translator.set_book_context(src_path)
        self.segments = []
        self.shown = []
        self.current = None
        self._dirty = False
        self._ui_queue = queue.Queue()
        # Xem truoc trang PDF + bam sua tren cho vang
        self._preview_pdf = prev_out if prev_out and \
            str(prev_out).lower().endswith(".pdf") and os.path.exists(prev_out) \
            else (src_path if str(src_path).lower().endswith(".pdf") else None)
        self._preview_single = None  # (page, path) trang dung lai 1 trang
        self._preview_page = 1
        self._preview_total = 0
        self._preview_scale = None  # None = vua be ngang
        self._preview_img = None
        self._preview_size_pt = (0.0, 0.0)
        self._preview_scale_used = 1.0
        self._preview_rotation = 0
        self._preview_mediabox = (0.0, 0.0)
        self._preview_tmp = None
        self._popup = None
        self._syncing_preview = False
        self._display_rows = []
        self._dark = False
        self._default_bg = None
        self._font_scale = 1.0
        self._bilingual = False
        self._src_img = None
        self._crop_img = None
        self._last_bulk_edit_ids = []
        self.title(f"Sửa bản dịch — {os.path.basename(src_path)}")
        self.transient(app)
        self._build(initial_filter)
        # 1.6.8.7 (MAJOR 1): kich thuoc mac dinh theo noi dung that nhung
        # khong vuot man hinh - ban cu co dinh 1520x760 trong khi noi dung
        # can ~1656 o 125% -> radio "Dau trang..." + nut cuoi hang bi cut
        # ngay o cua so mac dinh/1536. Cua so hep hon thi cac hang tu
        # xuong dong (scope/tools/thanh xem truoc) de nut van bam duoc.
        try:
            _sw, _sh = self.winfo_screenwidth(), self.winfo_screenheight()
        except tk.TclError:
            _sw, _sh = 1920, 1080
        _want_w = 1520 if self._preview_pdf else 1180
        _want_h = 760 if self._preview_pdf else 720
        self.update_idletasks()
        _w = min(max(_want_w, self.winfo_reqwidth() + 8), max(640, _sw - 32))
        _h = min(max(_want_h, self.winfo_reqheight() + 44), max(480, _sh - 90))
        self.geometry(f"{_w}x{_h}")
        self.minsize(min(900, _w), min(560, _h))
        self.bind("<Control-s>", lambda _e: self.save_current())
        self.bind("<F3>", lambda _e: self.next_yellow())
        self.bind("<Shift-F3>", lambda _e: self.prev_yellow())
        self.bind("<Control-Return>", lambda _e: self.reviewed_and_next())
        self.bind("<Alt-Down>", lambda _e: self.step_shown(1))
        self.bind("<Alt-Up>", lambda _e: self.step_shown(-1))
        self.bind("<F1>", lambda _e: self.show_help())
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(50, self.load_catalog)
        self.after(80, self._poll_ui)

    def _poll_ui(self):
        try:
            while True:
                fn = self._ui_queue.get_nowait()
                fn()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            self.after(80, self._poll_ui)
        except tk.TclError:
            pass

    # -- giao dien ---------------------------------------------------------
    def _build(self, initial_filter):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=(8, 4))
        self.filter_var = tk.StringVar(
            value=dict(FILTERS).get(initial_filter, "Chỗ vàng"))
        self.filter_combo = ttk.Combobox(
            top, textvariable=self.filter_var, state="readonly", width=18,
            values=[label for _k, label in FILTERS])
        self.filter_combo.pack(side="left")
        self.filter_combo.bind("<<ComboboxSelected>>",
                               lambda _e: self.refresh_list())
        ttk.Label(top, text="Tìm:").pack(side="left", padx=(10, 2))
        self.search_var = tk.StringVar()
        ent = ttk.Entry(top, textvariable=self.search_var, width=30)
        ent.pack(side="left")
        ent.bind("<Return>", lambda _e: self.refresh_list())
        ttk.Label(top, text="Trang:").pack(side="left", padx=(10, 2))
        self.page_from_var = tk.StringVar()
        self.page_to_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.page_from_var, width=6).pack(side="left")
        ttk.Label(top, text="–").pack(side="left")
        ttk.Entry(top, textvariable=self.page_to_var, width=6).pack(side="left")
        ttk.Button(top, text="Lọc", command=self.refresh_list).pack(
            side="left", padx=(6, 0))
        self.count_lbl = ttk.Label(top, text="")
        self.count_lbl.pack(side="right")

        body = ttk.PanedWindow(self, orient="horizontal")
        self._body = body
        body.pack(fill="both", expand=True, padx=8, pady=4)
        left = ttk.Frame(body)
        self.tree = ttk.Treeview(
            left, columns=("page", "status", "text"), show="headings",
            selectmode="browse")
        self.tree.heading("page", text="Trang")
        self.tree.heading("status", text="Trạng thái")
        self.tree.heading("text", text="Đoạn")
        self.tree.column("page", width=52, stretch=False)
        self.tree.column("status", width=110, stretch=False)
        self.tree.column("text", width=260)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        body.add(left, weight=2)

        if self._preview_pdf:
            mid = ttk.Frame(body)
            bar = ttk.Frame(mid)
            bar.pack(fill="x", pady=(0, 4))
            self._preview_bar = bar
            _bar_l = ttk.Frame(bar)
            _bar_l.pack(side="left")
            self._preview_bar_l = _bar_l
            ttk.Button(_bar_l, text="◀ Trang trước", width=12,
                       command=lambda: self.preview_goto(
                           self._preview_page - 1)).pack(side="left")
            self.preview_page_var = tk.StringVar(value="1")
            ent = ttk.Entry(_bar_l, textvariable=self.preview_page_var,
                            width=6)
            ent.pack(side="left", padx=(4, 2))
            ent.bind("<Return>", lambda _e: self._preview_page_entry())
            self.preview_total_lbl = ttk.Label(_bar_l, text="/ ?")
            self.preview_total_lbl.pack(side="left")
            ttk.Button(_bar_l, text="Trang sau ▶", width=12,
                       command=lambda: self.preview_goto(
                           self._preview_page + 1)).pack(side="left",
                                                         padx=(4, 0))
            _bar_r = ttk.Frame(bar)
            _bar_r.pack(side="right")
            self._preview_bar_r = _bar_r
            self._preview_bar_wrapped = False
            ttk.Button(_bar_r, text="Vừa ngang", width=10,
                       command=lambda: self.preview_zoom(None)).pack(
                           side="left")
            ttk.Button(_bar_r, text="+", width=3,
                       command=lambda: self.preview_zoom(1.25)).pack(
                           side="left", padx=(4, 0))
            ttk.Button(_bar_r, text="−", width=3,
                       command=lambda: self.preview_zoom(0.8)).pack(
                           side="left", padx=(4, 0))
            bar.bind("<Configure>",
                     lambda _e: self._fit_preview_bar(), add="+")
            wrap = ttk.Frame(mid)
            wrap.pack(fill="both", expand=True)
            self.preview_canvas = tk.Canvas(wrap, bg="#666666", width=440,
                                            highlightthickness=0)
            vsb = ttk.Scrollbar(wrap, orient="vertical",
                                command=self.preview_canvas.yview)
            hsb = ttk.Scrollbar(wrap, orient="horizontal",
                                command=self.preview_canvas.xview)
            self._preview_vsb = vsb
            self.preview_canvas.configure(yscrollcommand=vsb.set,
                                          xscrollcommand=hsb.set)
            self.preview_canvas.grid(row=0, column=0, sticky="nsew")
            vsb.grid(row=0, column=1, sticky="ns")
            hsb.grid(row=1, column=0, sticky="ew")
            wrap.rowconfigure(0, weight=1)
            wrap.columnconfigure(0, weight=1)
            self.preview_canvas.bind("<Button-1>", self._preview_click)
            self.preview_canvas.bind("<Configure>",
                                     self._preview_configure)
            self.preview_canvas.bind(
                "<MouseWheel>",
                lambda e: self.preview_canvas.yview_scroll(
                    -1 if e.delta > 0 else 1, "units"))
            self.preview_note = ttk.Label(mid, text="", wraplength=400,
                                          justify="left")
            mid.bind("<Configure>", lambda _e: mid.winfo_width() > 100
                     and self.preview_note.configure(
                         wraplength=max(160, mid.winfo_width() - 4)),
                     add="+")
            self.preview_note.pack(fill="x", pady=(4, 0))
            body.add(mid, weight=4)

        right = ttk.Frame(body)
        self._right_pane = right
        self.meta_lbl = ttk.Label(right, text="", wraplength=440,
                                  justify="left")
        self.meta_lbl.pack(fill="x", pady=(0, 4))
        self.crop_lbl = ttk.Label(right, text="", wraplength=440,
                                  justify="left")
        self.crop_lbl.pack(fill="x", pady=(0, 4))
        ttk.Label(right, text="Bản gốc:").pack(anchor="w")
        self.orig_text = tk.Text(right, height=8, width=44, wrap="word",
                                 state="disabled")
        self.orig_text.pack(fill="both", expand=True)
        ttk.Label(right, text="Bản dịch (sửa tại đây):").pack(
            anchor="w", pady=(6, 0))
        self.trans_text = tk.Text(right, height=9, width=44, wrap="word", undo=True)
        self.trans_text.pack(fill="both", expand=True)
        self.trans_text.bind("<<Modified>>", self._on_modified)
        self.note_lbl = ttk.Label(right, text="", wraplength=440,
                                  justify="left", foreground="#8a5a00")
        right.bind("<Configure>", lambda _e: right.winfo_width() > 100
                   and [w.configure(
                       wraplength=max(160, right.winfo_width() - 4))
                       for w in (self.meta_lbl, self.note_lbl,
                                 self.crop_lbl)], add="+")
        self.note_lbl.pack(fill="x", pady=(4, 0))
        scope = ttk.Frame(right)
        scope.pack(fill="x", pady=(6, 0))
        self.scope_var = tk.StringVar(value="identical")
        ttk.Radiobutton(scope, text="Mọi chỗ giống hệt",
                        variable=self.scope_var,
                        value="identical").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(scope, text="Chỉ chỗ này",
                        variable=self.scope_var,
                        value="occurrence").grid(row=0, column=1,
                                                 sticky="w", padx=(8, 0))
        self.apply_lbl = ttk.Label(scope, text="", wraplength=180,
                                   justify="left")
        self.apply_lbl.grid(row=0, column=2, sticky="w", padx=(8, 0))
        # 1.6.8.7: radio dau trang o HANG RIENG - ban cu cung hang 3 radio
        # + nhan dem cho -> tran mep phai panel o 1520/1536/1280 (125%).
        self.hf_radio = ttk.Radiobutton(
            scope, text="Đầu trang theo mẫu (mọi số trang)",
            variable=self.scope_var, value="header_pattern")
        self.hf_radio.grid(row=1, column=0, columnspan=3, sticky="w",
                           pady=(2, 0))
        note_row = ttk.Frame(right)
        note_row.pack(fill="x", pady=(6, 0))
        ttk.Label(note_row, text="Ghi chú:").pack(side="left")
        self.note_var = tk.StringVar()
        note_ent = ttk.Entry(note_row, textvariable=self.note_var, width=10)
        note_ent.pack(side="left", fill="x", expand=True, padx=(4, 4))
        note_ent.bind("<Return>", lambda _e: self.save_note())
        ttk.Button(note_row, text="Lưu ghi chú", width=12,
                   command=self.save_note).pack(side="left")
        ttk.Button(note_row, text="🔖 Dấu trang", width=13,
                   command=self.toggle_bookmark).pack(side="left", padx=(4, 0))
        body.add(right, weight=3)

        self.status_lbl = ttk.Label(self, text="", wraplength=1140,
                                    justify="left")
        self.status_lbl.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.bind("<Configure>", lambda _e: self.winfo_width() > 200
                  and self.status_lbl.configure(
                      wraplength=max(200, self.winfo_width() - 20)),
                  add="+")
        btns = ttk.Frame(self)
        btns.pack(side="bottom", fill="x", padx=8, pady=(4, 4))
        self.btn_save = ttk.Button(btns, text="Lưu sửa (Ctrl+S)",
                                   command=self.save_current)
        self.btn_save.pack(side="left")
        ttk.Button(btns, text="Hoàn tác sửa",
                   command=self.undo_current).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Đánh dấu đã soát",
                   command=self.mark_reviewed).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Chỗ vàng tiếp (F3)",
                   command=self.next_yellow).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Thêm vào từ điển cuốn",
                   command=self.add_glossary).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Lịch sử sửa",
                   command=self.show_history).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Sửa chưa gắn được",
                   command=self.show_unattached).pack(side="left", padx=(6, 0))
        self.btn_export = ttk.Button(btns, text="Xuất lại bản đã sửa",
                                     command=self.reexport)
        self.btn_export.pack(side="right")
        tools = ttk.Frame(self)
        tools.pack(side="bottom", fill="x", padx=8, pady=(0, 2))
        self._tools_frame = tools
        _tool_defs = (
                ("Tìm–thay toàn cuốn", self.bulk_replace_dialog),
                ("Bảng thuật ngữ", self.terminology_dialog),
                ("Kiểm nhất quán", self.consistency_dialog),
                ("Danh sách vàng", self.yellow_list_dialog),
                ("Mục lục cá nhân", self.personal_toc_dialog),
                ("So hai bản xuất", self.compare_dialog),
                ("Đọc điện thoại", self.phone_export),
                ("Nén PDF", self.compress_dialog),
                ("Từ điển chung", self.shared_glossary_dialog),
                ("Song ngữ cạnh nhau", self.toggle_bilingual),
                ("Chế độ tối", self.toggle_dark),
                ("A−", lambda: self.font_scale(0.9)),
                ("A+", lambda: self.font_scale(1.1)),
                ("Trợ giúp (F1)", self.show_help))
        # 1.6.8.7: 14 nut cong cu chia 2 hang - ban cu 1 hang tran mep
        # phai o cua so 1520/1536/1280 (nut Tro giup/A+ bi cut, 125%).
        _half = (len(_tool_defs) + 1) // 2
        for _row_defs in (_tool_defs[:_half], _tool_defs[_half:]):
            _trow = ttk.Frame(tools)
            _trow.pack(fill="x", pady=(0, 2))
            for label, cmd in _row_defs:
                ttk.Button(_trow, text=label, command=cmd).pack(
                    side="left", padx=(0, 4))

    def set_status(self, text):
        self.status_lbl.configure(text=text)

    def _fit_preview_bar(self):
        """Thanh xem truoc hep (cua so 1280 o 125%): cum nut phong to
        xuong hang 2 thay vi bi ep/cut o mep phai; du rong ve lai 1 hang."""
        bar = getattr(self, "_preview_bar", None)
        if bar is None:
            return
        try:
            w = bar.winfo_width()
            if w <= 1:
                return
            need = (self._preview_bar_l.winfo_reqwidth()
                    + self._preview_bar_r.winfo_reqwidth() + 8)
            wrap = need > w
            if wrap == self._preview_bar_wrapped:
                return
            self._preview_bar_wrapped = wrap
            self._preview_bar_r.pack_forget()
            self._preview_bar_l.pack_forget()
            if wrap:
                self._preview_bar_l.pack(side="top", anchor="w")
                self._preview_bar_r.pack(side="top", anchor="e",
                                         pady=(2, 0))
            else:
                self._preview_bar_l.pack(side="left")
                self._preview_bar_r.pack(side="right")
        except tk.TclError:
            pass

    # -- danh muc ------------------------------------------------------------
    def load_catalog(self):
        self.set_status("Đang dựng danh mục đoạn từ bản dịch đã lưu "
                        "(không gọi Google/Lens)…")

        def work():
            try:
                opts = self.app._current_options()
                fingerprint = UE.catalog_fingerprint(
                    self.book_id, self.src_path, opts, self.prev_out)
                segs = self.store.list_segments(self.book_id)
                meta = self.store.catalog_meta(self.book_id) or {}
                stale = self.store.catalog_stale(self.book_id, fingerprint)
                # So pha ghi cua dot xuat moi la chuan: khong dung lai de
                # len no bang danh muc lop chu thieu lop vang.
                if stale and meta.get("source") == "write_ledger" and segs \
                        and int(meta.get("version") or 0) == UE.CATALOG_VERSION:
                    stale = False
                if stale or not segs:
                    pages = getattr(self.app, "pages", None) or []
                    ext = os.path.splitext(self.src_path)[1].lower()
                    if pages and not self.prev_out and ext == ".pdf":
                        # Dot dang chay chua co file xuat: danh muc tu
                        # pages cua dot (nhanh, dung ban dich dang co);
                        # co file xuat thi dung lai PDF de lay lop vang
                        # chu thich/chu hinh/khong-vua.
                        UE.catalog_from_pages(self.store, self.book_id,
                                              pages, self.src_path)
                        self.store.set_catalog_meta(
                            self.book_id, fingerprint, "pages")
                    elif ext == ".pdf":
                        def _prog(done, total):
                            self._ui_queue.put(lambda d=done, t=total:
                                self.set_status(
                                    f"Đang dựng danh mục trang {d}/{t} "
                                    "(cache-only, 0 lượt Google/Lens)…"))
                        UE.catalog_from_pdf(
                            self.store, self.book_id, self.src_path,
                            self.app.translator, opts, progress=_prog,
                            prev_out=self.prev_out)
                    elif ext in (".docx", ".xlsx", ".pptx"):
                        UE.catalog_from_office(
                            self.store, self.book_id, self.src_path,
                            self.app.translator, opts)
                    elif pages:
                        UE.catalog_from_pages(self.store, self.book_id,
                                              pages, self.src_path)
                    else:
                        UE.catalog_from_image(
                            self.store, self.book_id, self.src_path,
                            self.app.translator, opts)
                    segs = self.store.list_segments(self.book_id)
                self._ui_queue.put(lambda: self._catalog_done(segs))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self.set_status(
                    f"Không dựng được danh mục đoạn: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _catalog_done(self, segs):
        self.segments = segs
        stats = UE.reviewed_stats(segs)
        self.set_status(
            f"Danh mục {stats['total']} đoạn · {stats['yellow']} chỗ vàng · "
            f"đã soát {stats['reviewed']}/{stats['total']} "
            f"({stats['percent']}%). Sửa xong lưu là hết vàng; "
            "xuất lại không gọi Google/Lens.")
        # Nho vi tri doc/sua + bo loc + che do toi/co chu lan truoc
        state = self.store.editor_state(self.book_id, "position", {}) or {}
        if state.get("filter"):
            self.filter_var.set(state["filter"])
        self._dark = bool(self.store.editor_state(
            self.book_id, "dark", False))
        if self._dark:
            self._apply_dark()
        scale = self.store.editor_state(self.book_id, "font_scale", 1.0)
        if scale and abs(float(scale) - 1.0) > 0.01:
            self._font_scale = float(scale)
            self._apply_font_scale()
        self.refresh_list(keep_key=state.get("seg_key"))
        if self._preview_pdf:
            page = int(self.current["page"]) if self.current else \
                int(state.get("page") or 1)
            self.preview_goto(page, seg=self.current)

    def _reload_segments(self):
        """Nap lai danh muc tu store; khong bao gio nhan danh muc bi rut
        ngan hon danh muc dang co (luong dung lai trang xem truoc o nen
        ghi de danh muc 1 trang trong luc chay - 1.6.8.7)."""
        fresh = self.store.list_segments(self.book_id)
        if len(fresh) >= len(self.segments):
            self.segments = fresh
        return self.segments

    def _filter_key(self):
        label = self.filter_var.get()
        for k, lab in FILTERS:
            if lab == label:
                return k
        return "yellow"

    def _page_bound(self, var):
        try:
            return int(var.get().strip()) if var.get().strip() else None
        except ValueError:
            return None

    def refresh_list(self, keep_key=None):
        filt = self._filter_key()
        query = self.search_var.get().strip()
        pf, pt = self._page_bound(self.page_from_var), \
            self._page_bound(self.page_to_var)
        if filt == "focus":
            keep = set()
            for i, seg in enumerate(self.segments):
                if seg.get("status") in YELLOW_STATUSES:
                    keep.add(seg["seg_key"])
                    for j in (i - 1, i + 1):
                        if 0 <= j < len(self.segments) and \
                                self.segments[j]["page"] == seg["page"]:
                            keep.add(self.segments[j]["seg_key"])
            pool = [s for s in self.segments if s["seg_key"] in keep]
        else:
            pool = self.segments
        shown = [s for s in pool
                 if segment_matches(s, filt, "", pf, pt)]
        if query:
            shown = UE.search_segments(shown, query)
        self.shown = body_first(shown)
        self._display_rows = group_label_rows(self.shown)
        self.tree.delete(*self.tree.get_children())
        status_vi = {"yellow": "Vàng", "kept_original": "Giữ gốc",
                     "near_match": "Gần khớp", "not_fit": "Không vừa",
                     "number_mismatch": "Lệch số", "edited": "Đã sửa",
                     "translated": "Đã dịch", "picture_text": "Chữ hình"}
        for i, (seg, count) in enumerate(self._display_rows):
            preview = " ".join((seg["orig"] or "").split())[:90]
            if count > 1:
                preview += f"  (×{count} chỗ giống hệt)"
            if seg.get("bookmarked"):
                preview = "🔖 " + preview
            self.tree.insert("", "end", iid=str(i),
                             values=(seg["page"],
                                     status_vi.get(seg["status"],
                                                   seg["status"]),
                                     preview))
        stats = UE.reviewed_stats(self.segments)
        self.count_lbl.configure(
            text=f"{len(self.shown)} đoạn · đã soát {stats['percent']}%")
        if self._display_rows:
            idx = 0
            if keep_key:
                for i, (seg, _c) in enumerate(self._display_rows):
                    if seg["seg_key"] == keep_key:
                        idx = i
                        break
            self.tree.selection_set(str(idx))
            self.tree.see(str(idx))
            self._show_segment(self._display_rows[idx][0])
            if not self._syncing_preview:
                self.select_segment(self._display_rows[idx][0])
        else:
            self.current = None
            self._set_text(self.orig_text, "")
            self._set_text(self.trans_text, "")
            self.meta_lbl.configure(text="Không có đoạn nào khớp bộ lọc.")

    # -- doan dang chon -------------------------------------------------------
    def _set_text(self, widget, text):
        state = widget.cget("state")
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text or "")
        widget.edit_modified(False)
        widget.configure(state=state)

    def _show_segment(self, seg):
        self.current = seg
        draft = self.store.get_draft(self.book_id, seg["seg_key"])
        reason = UE.reason_vi(seg.get("reason_code"))
        role_vi = {"body": "thân bài", "heading": "tiêu đề",
                   "header_footer": "đầu/chân trang", "caption": "chú thích",
                   "table_cell": "ô bảng", "picture_text": "chữ trong hình"}
        self.meta_lbl.configure(
            text=f"Trang {seg['page']} · {role_vi.get(seg.get('role'), seg.get('role') or '')}"
                 + (f" · {reason}" if reason else "")
                 + (" · đã sửa tay" if seg.get("edited") else "")
                 + (" · đã soát" if seg.get("reviewed") else ""))
        self._set_text(self.orig_text, seg["orig"])
        self._set_text(self.trans_text,
                       draft if draft is not None else seg["trans"])
        self._dirty = draft is not None
        n_same = sum(1 for s in self.segments if s["orig"] == seg["orig"])
        n_hf = sum(1 for s in self.segments
                   if s.get("role") == "header_footer"
                   and UE.hf_pattern_key(s["orig"]) ==
                   UE.hf_pattern_key(seg["orig"]))
        if seg.get("role") == "header_footer":
            self.hf_radio.configure(state="normal")
            self.apply_lbl.configure(
                text=f"(giống hệt {n_same} chỗ · theo mẫu đầu trang "
                     f"{n_hf} chỗ)")
        else:
            self.hf_radio.configure(state="disabled")
            if self.scope_var.get() == "header_pattern":
                self.scope_var.set("identical")
            self.apply_lbl.configure(
                text=f"(sẽ áp cho {n_same} chỗ giống hệt)"
                if n_same > 1 else "")
        self.note_var.set(seg.get("note") or "")
        self._show_crop(seg)
        try:
            self.store.set_editor_state(
                self.book_id, "position",
                {"seg_key": seg["seg_key"], "page": seg["page"],
                 "filter": self.filter_var.get()})
        except Exception:
            pass
        self._update_note()

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        try:
            _idx = int(sel[0])
        except (TypeError, ValueError):
            _idx = -1
        if self.current and 0 <= _idx < len(self._display_rows) and \
                self._display_rows[_idx][0].get("seg_key") == \
                self.current.get("seg_key"):
            if not self._syncing_preview and \
                    int(self.current.get("page") or 0) != \
                    self._preview_page:
                self.select_segment(self.current)
            return  # su kien xep hang sau luu: giu lop phu ban sua
        self._stash_draft()
        idx = int(sel[0])
        if 0 <= idx < len(self._display_rows):
            self._show_segment(self._display_rows[idx][0])
            if not self._syncing_preview:
                self.select_segment(self._display_rows[idx][0])

    def _on_modified(self, _event=None):
        if self.trans_text.edit_modified():
            self._dirty = True
            self.trans_text.edit_modified(False)
            self._update_note()

    def _update_note(self):
        if not self.current:
            self.note_lbl.configure(text="")
            return
        edited = self.trans_text.get("1.0", "end-1c")
        note = UE.number_mismatch(self.current["orig"], edited)
        self.note_lbl.configure(
            text=(note + " (chỉ nhắc, vẫn lưu được)") if note else "")

    def _stash_draft(self):
        if self.current and self._dirty:
            self.store.save_draft(
                self.book_id, self.current["seg_key"],
                self.trans_text.get("1.0", "end-1c"))

    # -- xem truoc trang PDF: bam sua ngay tren cho vang -------------------
    def _preview_configure(self, event):
        if self._preview_scale is not None or not self._preview_total:
            return
        if abs(event.width - getattr(self, "_preview_w", 0)) < 40:
            return
        self._preview_w = event.width
        self.after(120, self._render_preview)

    def _preview_page_entry(self):
        try:
            self.preview_goto(int(self.preview_page_var.get().strip()))
        except ValueError:
            self.preview_page_var.set(str(self._preview_page))

    def preview_zoom(self, factor):
        if factor is None:
            self._preview_scale = None
        else:
            cur = self._preview_scale or self._fit_scale()
            self._preview_scale = max(0.35, min(3.0, cur * factor))
        self._render_preview()

    def _fit_scale(self):
        w = self.preview_canvas.winfo_width() if hasattr(
            self, "preview_canvas") else 0
        pw = self._preview_size_pt[0]
        return EP.fit_scale(pw, max(200, w - 24)) if pw else 1.0

    def preview_goto(self, page, seg=None):
        if not self._preview_pdf:
            return
        page = max(1, int(page or 1))
        if self._preview_total:
            page = min(page, self._preview_total)
        self._preview_page = page
        if hasattr(self, "preview_page_var"):
            self.preview_page_var.set(str(page))
        # Gan toa do doan trang nay neu danh muc chua co (chi doc 1 trang)
        try:
            if str(self.src_path).lower().endswith(".pdf"):
                UE.attach_page_geometry(self.store, self.book_id,
                                        self.src_path, page)
                _fresh = self.store.list_segments(self.book_id)
                # 1.6.8.7: khong nap danh muc bi rut ngan (luong dung lai
                # trang xem truoc o nen co the ghi de danh muc 1 trang
                # trong luc dang chay) - giu danh muc day du dang co.
                if len(_fresh) >= len(self.segments):
                    self.segments = _fresh
                if self.current:
                    fresh = next((s for s in self.segments
                                  if s["seg_key"] ==
                                  self.current["seg_key"]), None)
                    if fresh:
                        self.current = fresh
                        seg = seg or fresh
        except Exception:
            pass
        self._render_preview(scroll_seg=seg)
        self._render_src_page()

    def _page_segments(self, page=None):
        page = page or self._preview_page
        return [s for s in self.segments if int(s.get("page") or 0) == page]

    def _render_preview(self, scroll_seg=None, overlay_seg=None):
        if not self._preview_pdf or not hasattr(self, "preview_canvas"):
            return
        scale = self._preview_scale or self._fit_scale()
        try:
            src_pdf, src_page = self._preview_pdf, self._preview_page
            if self._preview_single and \
                    self._preview_single[0] == self._preview_page:
                src_pdf, src_page = self._preview_single[1], 1
            _r = EP.render_page_png_rot(src_pdf, src_page, scale)
            png, pw, ph, total = _r[0], _r[1], _r[2], _r[3]
            self._preview_rotation = _r[4]
            self._preview_mediabox = (_r[5], _r[6])
            if src_pdf != self._preview_pdf:
                total = self._preview_total or total
        except Exception as e:  # noqa: BLE001
            self.preview_note.configure(
                text=f"Không xem trước được trang PDF: {e}. "
                     "Vẫn sửa được ở danh sách bên trái.")
            return
        self._preview_total = total
        self._preview_size_pt = (pw, ph)
        self._preview_scale_used = scale
        self.preview_total_lbl.configure(text=f"/ {total}")
        self._preview_img = tk.PhotoImage(data=png)
        cv = self.preview_canvas
        cv.delete("all")
        cv.create_image(0, 0, anchor="nw", image=self._preview_img)
        cv.configure(scrollregion=(0, 0, pw * scale, ph * scale))
        segs = self._page_segments()
        no_geo = 0
        for s in segs:
            bb = EP.display_bbox(
                s.get("bbox"), self._preview_mediabox[0],
                self._preview_mediabox[1],
                getattr(self, "_preview_rotation", 0))
            if not bb:
                no_geo += 1
                continue
            x0, y0, x1, y1 = (v * scale for v in bb)
            cur = self.current and s["seg_key"] == self.current["seg_key"]
            if s.get("edited"):
                outline, width, stipple = "#1a8a1a", 2, ""
            elif s["status"] in YELLOW_STATUSES:
                outline, width, stipple = "#e07b00", 2, "gray50"
            else:
                outline, width, stipple = "#9db8d2", 1, ""
            if cur:
                outline, width = "#d40000", 3
            cv.create_rectangle(
                x0, y0, x1, y1, outline=outline, width=width,
                fill="#ffe600" if s["status"] in YELLOW_STATUSES else "",
                stipple=stipple, tags=("seg", s["seg_key"]))
        if overlay_seg is not None:
            self._preview_overlay(overlay_seg)
        note = "Bấm vào đoạn trên trang để sửa ngay tại chỗ."
        if no_geo:
            note += (f" {no_geo} đoạn trang này chưa có vị trí trên trang "
                     "(chữ trong hình/scan) — sửa ở danh sách bên trái.")
        self.preview_note.configure(text=note)
        target = scroll_seg or self.current
        if target and int(target.get("page") or 0) == self._preview_page:
            bb = EP.display_bbox(
                target.get("bbox"), self._preview_mediabox[0],
                self._preview_mediabox[1],
                getattr(self, "_preview_rotation", 0))
            if bb and ph:
                frac = max(0.0, min(1.0, (bb[1] - 40) / ph))
                cv.yview_moveto(frac)

    def _preview_overlay(self, seg):
        """Phu ban sua len dung khung doan ngay sau khi luu (xem truoc
        tuc thi); trang dung lai chinh xac thay the khi xong o nen."""
        bb = EP.display_bbox(
            seg.get("bbox"),
            getattr(self, "_preview_mediabox", (0, 0))[0],
            getattr(self, "_preview_mediabox", (0, 0))[1],
            getattr(self, "_preview_rotation", 0))
        if not bb:
            return
        scale = getattr(self, "_preview_scale_used", 1.0)
        x0, y0, x1, y1 = (v * scale for v in bb)
        cv = self.preview_canvas
        cv.create_rectangle(x0, y0, x1, y1, fill="white",
                            outline="#1a8a1a", width=2, tags="overlay")
        # Co chu vua khung: thu co dan theo do dai ban sua
        text = seg.get("trans") or ""
        size = 11
        while size > 6 and len(text) * size * 0.52 > \
                max(40, (x1 - x0)) * max(1.0, (y1 - y0) / (size * 1.35)):
            size -= 1
        cv.create_text(x0 + 3, y0 + 3, anchor="nw", text=text,
                       width=max(40, x1 - x0 - 6),
                       font=("TkDefaultFont", size), tags="overlay")

    def _preview_click(self, event):
        if self._syncing_preview:
            return
        scale = getattr(self, "_preview_scale_used", None) or 1.0
        x_pt = self.preview_canvas.canvasx(event.x) / scale
        y_pt = self.preview_canvas.canvasy(event.y) / scale
        # Trang xoay: diem bam o he hien thi -> he goc cua bbox danh muc
        mw, mh = getattr(self, "_preview_mediabox", (0, 0))
        if mw and getattr(self, "_preview_rotation", 0):
            x_pt, y_pt = EP.rotate_point(
                x_pt, y_pt, mw, mh, self._preview_rotation)
        seg = EP.segment_at_point(self._page_segments(), x_pt, y_pt)
        if seg is None:
            self.set_status("Chỗ bấm không thuộc đoạn nào trong danh mục "
                            "trang này.")
            return
        self._stash_draft()
        self._syncing_preview = True
        try:
            shown_keys = [r[0]["seg_key"] for r in self._display_rows]
            if seg["seg_key"] in shown_keys:
                idx = shown_keys.index(seg["seg_key"])
                self.tree.selection_set(str(idx))
                self.tree.see(str(idx))
            self._show_segment(seg)
        finally:
            self._syncing_preview = False
        # 1.6.8.7: KHONG reset _display_rows/_dark/_font_scale/_bilingual/anh/_last_bulk_edit_ids o day - ban cu xoa
        # sach sau luu/bam trang lam bam dong + Alt+mui ten chet toi khi loc lai (MAJOR 4 retest 1.6.8.6).
        self._render_preview(scroll_seg=seg)
        self.open_edit_popup(seg, event.x_root, event.y_root)

    def select_segment(self, seg):
        """Chon doan tu danh sach -> xem truoc nhay dung trang/doan."""
        if self._preview_pdf and int(seg.get("page") or 0) != \
                self._preview_page:
            self.preview_goto(int(seg["page"]), seg=seg)
        elif self._preview_pdf:
            self._render_preview(scroll_seg=seg)

    def open_edit_popup(self, seg, x_root, y_root):
        if self._popup is not None:
            try:
                self._popup.destroy()
            except tk.TclError:
                pass
        win = tk.Toplevel(self)
        self._popup = win
        win.title(f"Sửa đoạn — trang {seg['page']}")
        win.transient(self)
        w, h = 560, 520
        x, y = EP.clamp_popup(x_root + 16, y_root + 10, w, h,
                              self.winfo_screenwidth(),
                              self.winfo_screenheight())
        win.geometry(f"{w}x{h}+{x}+{y}")
        reason = UE.reason_vi(seg.get("reason_code"))
        ttk.Label(win, wraplength=w - 24, justify="left",
                  text=f"Trang {seg['page']}"
                       + (f" · {reason}" if reason else "")
                       + " · Ctrl+S lưu · Esc huỷ · Enter xuống dòng"
                  ).pack(fill="x", padx=10, pady=(10, 4))
        scope_var = tk.StringVar(value=self.scope_var.get())
        gloss_var = tk.BooleanVar(value=False)
        btns = ttk.Frame(win)
        ttk.Button(btns, text="Lưu sửa (Ctrl+S)",
                   command=lambda: self._popup_save(
                       win, seg, trans, scope_var, gloss_var)
                   ).pack(side="left")
        ttk.Button(btns, text="Huỷ (Esc)",
                   command=lambda: self._popup_cancel(win)).pack(
                       side="left", padx=(6, 0))
        btns.pack(side="bottom", fill="x", padx=10, pady=10)
        ttk.Label(win, text="Bản gốc:").pack(anchor="w", padx=10)
        orig = tk.Text(win, height=3, wrap="word")
        orig.insert("1.0", seg["orig"])
        orig.configure(state="disabled")
        orig.pack(fill="both", expand=True, padx=10)
        ttk.Label(win, text="Bản dịch (sửa tại đây):").pack(
            anchor="w", padx=10, pady=(6, 0))
        trans = tk.Text(win, height=5, wrap="word", undo=True)
        draft = self.store.get_draft(self.book_id, seg["seg_key"])
        trans.insert("1.0", draft if draft is not None else seg["trans"])
        trans.pack(fill="both", expand=True, padx=10)
        note = ttk.Label(win, text="", wraplength=w - 24,
                         foreground="#8a5a00", justify="left")
        note.pack(fill="x", padx=10, pady=(4, 0))

        def _note(_e=None):
            msg = UE.number_mismatch(seg["orig"],
                                     trans.get("1.0", "end-1c"))
            note.configure(
                text=(msg + " (chỉ nhắc, vẫn lưu được)") if msg else "")
        trans.bind("<<Modified>>", lambda _e: (
            trans.edit_modified(False), _note()))
        _note()
        n_same = sum(1 for s in self.segments if s["orig"] == seg["orig"])
        row = ttk.Frame(win)
        row.pack(fill="x", padx=10, pady=(6, 0))
        ttk.Radiobutton(row, text="Mọi chỗ giống hệt",
                        variable=scope_var, value="identical").pack(side="left")
        ttk.Radiobutton(row, text="Chỉ chỗ này", variable=scope_var,
                        value="occurrence").pack(side="left", padx=(8, 0))
        if n_same > 1:
            ttk.Label(row, text=f"(áp cho {n_same} chỗ)").pack(
                side="left", padx=(8, 0))
        short = len(" ".join(seg["orig"].split()).split()) <= 8
        if short:
            ttk.Checkbutton(row, text="Thêm vào từ điển cuốn",
                            variable=gloss_var).pack(side="left", padx=(10, 0))

        win.bind("<Control-s>", lambda _e: self._popup_save(
            win, seg, trans, scope_var, gloss_var))
        win.bind("<Escape>", lambda _e: self._popup_cancel(win))
        win.protocol("WM_DELETE_WINDOW", lambda: self._popup_cancel(win))
        trans.focus_set()
        return win

    def _popup_save(self, win, seg, trans, scope_var, gloss_var):
        self._save_segment(seg, trans.get("1.0", "end-1c"),
                           scope_var.get(),
                           add_glossary=bool(gloss_var.get()))
        win.destroy()
        self._popup = None
        return "break"

    def _popup_cancel(self, win):
        win.destroy()
        self._popup = None
        return "break"

    def _save_segment(self, seg, edited, scope, add_glossary=False):
        n_same = sum(1 for s in self.segments if s["orig"] == seg["orig"])
        opts = self.app._current_options()
        edit_id = self.store.save_edit(
            self.book_id, seg["orig"], edited, scope=scope,
            src=opts.get("src_lang", "auto"), dst=opts.get("dst_lang", "vi"),
            prev_trans=seg["trans"], reason_code=seg.get("reason_code") or "",
            page=seg["page"], seg_id=seg["seg_id"], role=seg.get("role") or "",
            bbox=seg.get("bbox"))
        self.store.clear_draft(self.book_id, seg["seg_key"])
        self.store.mark_reviewed(self.book_id, seg["seg_key"], True)
        if add_glossary:
            orig = " ".join(seg["orig"].split())
            self.app.add_book_glossary_term(
                self.src_path, orig, " ".join(str(edited).split()))
        self._dirty = False
        self._reload_segments()
        note = UE.number_mismatch(seg["orig"], edited)
        self.set_status(
            "Đã lưu sửa — đoạn hết vàng"
            + (f", áp cho {n_same} chỗ giống hệt" if scope == "identical"
               and n_same > 1 else "")
            + (f". {note} (chỉ nhắc, đã lưu)." if note else "."))
        self._syncing_preview = True
        try:
            self.refresh_list(keep_key=seg["seg_key"])
        finally:
            self._syncing_preview = False
        # 1.6.8.7: KHONG reset _display_rows/_dark/_font_scale/_bilingual/anh/_last_bulk_edit_ids o day - ban cu xoa
        # sach sau luu/bam trang lam bam dong + Alt+mui ten chet toi khi loc lai (MAJOR 4 retest 1.6.8.6).
        saved = next((s for s in self.segments
                      if s["seg_key"] == seg["seg_key"]), seg)
        if self._preview_pdf:
            if int(saved.get("page") or 0) != self._preview_page:
                self.preview_goto(int(saved["page"]), seg=saved)
            self._render_preview(scroll_seg=saved, overlay_seg=saved)
            self._rebuild_preview_page_async(int(saved["page"]))
        return edit_id

    def _rebuild_preview_page_async(self, page):
        """Dung lai dung trang da sua o nen (cache-only) roi thay anh
        xem truoc bang trang chinh xac; loi thi giu lop phu + bao ro."""
        if not str(self.src_path).lower().endswith(".pdf"):
            return
        self.set_status(
            f"Đã lưu sửa trang {page} — đang dựng lại trang để xem "
            "trước chính xác (0 lượt Google/Lens)…")
        # 1.6.8.7: chup danh muc truoc khi dung lai 1 trang - pha ghi
        # cua trang don co the ghi de danh muc ca cuon thanh 1 trang
        # (do that: 4 doan -> 1 doan sau 2 lan luu, dieu huong chet).
        _snap = list(self.segments)
        try:
            _meta = self.store.catalog_meta(self.book_id) or {}
        except Exception:  # noqa: BLE001
            _meta = {}

        def work():
            try:
                if self._preview_tmp is None:
                    self._preview_tmp = tempfile.mkdtemp(
                        prefix="sachdich_edit_preview_")
                dst = os.path.join(self._preview_tmp,
                                   f"preview_p{page}.pdf")
                opts = self.app._current_options()
                tesseract = None
                try:
                    tesseract = self.app._tesseract_cmd()
                except Exception:
                    pass
                UE.render_edited_page_pdf(
                    self.src_path, self._preview_pdf, dst,
                    self.app.translator, opts, page,
                    tesseract_cmd=tesseract)
                try:
                    _now = self.store.list_segments(self.book_id)
                    if _snap and len(_now) < len(_snap):
                        self.store.replace_segments(
                            self.book_id, _snap,
                            fingerprint=_meta.get("fingerprint"),
                            source=_meta.get("source") or "")
                except Exception:  # noqa: BLE001
                    pass
                self._ui_queue.put(lambda: self._preview_rebuilt(dst, page))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self.set_status(
                    f"Đã lưu sửa; dựng lại trang xem trước chưa được: {e}. "
                    "Xuất lại bản đã sửa vẫn dùng bản sửa đã lưu."))

        threading.Thread(target=work, daemon=True).start()

    def _preview_rebuilt(self, dst, page):
        self._preview_single = (page, dst)
        self._preview_page = page
        self._render_preview()
        self.set_status(
            f"Trang {page} đã dựng lại với bản sửa — hết vàng ở đoạn "
            "đã sửa. Xuất lại bản đã sửa để ra file -da-sua.")

    # -- hanh dong --------------------------------------------------------------
    def save_current(self):
        if not self.current:
            return None
        return self._save_segment(
            self.current, self.trans_text.get("1.0", "end-1c"),
            self.scope_var.get())

    def undo_current(self):
        if not self.current:
            return
        if self.store.undo_last(self.book_id, self.current["orig"]):
            self._reload_segments()
            self.set_status("Đã hoàn tác lần sửa gần nhất của đoạn này "
                            "(lịch sử vẫn giữ).")
            self.refresh_list(keep_key=self.current["seg_key"])
        else:
            self.set_status("Đoạn này chưa có bản sửa để hoàn tác.")

    def mark_reviewed(self):
        if not self.current:
            return
        self.store.mark_reviewed(self.book_id, self.current["seg_key"], True)
        self._reload_segments()
        self.set_status("Đã đánh dấu đoạn là đã soát.")
        self.refresh_list(keep_key=self.current["seg_key"])

    def next_yellow(self):
        yellows = [s for s in self.segments
                   if s["status"] in YELLOW_STATUSES]
        if not yellows:
            self.set_status("Không còn chỗ vàng nào.")
            return
        cur = self.current["seg_key"] if self.current else None
        nxt = yellows[0]
        if cur:
            keys = [s["seg_key"] for s in self.segments]
            pos = keys.index(cur) if cur in keys else -1
            after = [s for s in yellows
                     if keys.index(s["seg_key"]) > pos]
            nxt = after[0] if after else yellows[0]
        self.filter_var.set("Chỗ vàng")
        self.refresh_list(keep_key=nxt["seg_key"])

    def add_glossary(self):
        if not self.current:
            return
        orig = " ".join(self.current["orig"].split())
        edited = " ".join(self.trans_text.get("1.0", "end-1c").split())
        if not orig or not edited or len(orig.split()) > 8:
            self.set_status("Chỉ thêm thuật ngữ ngắn (tối đa 8 từ) vào "
                            "từ điển cuốn; đoạn dài hãy lưu sửa như thường.")
            return
        self.app.add_book_glossary_term(self.src_path, orig, edited)
        self.set_status(f"Đã thêm vào từ điển riêng của cuốn: "
                        f"“{orig}” → “{edited}”.")

    def show_history(self):
        hist = self.store.history(self.book_id)
        win = tk.Toplevel(self)
        win.title("Lịch sử sửa của cuốn")
        win.geometry("860x480")
        win.transient(self)
        lb = tk.Listbox(win, width=120, height=22)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        import time as _t
        for h in hist:
            when = _t.strftime("%d/%m %H:%M", _t.localtime(h["ts"]))
            lb.insert("end", f"{when} · {h['action']} · "
                             f"{' '.join((h['orig_text'] or '').split())[:50]} → "
                             f"{' '.join((h['edited_trans'] or '').split())[:60]}")
        if not hist:
            lb.insert("end", "Chưa có lần sửa nào.")

        def restore():
            sel = lb.curselection()
            if not sel or not hist:
                return
            self.store.backup_rotate()
            self.store.restore_history(hist[sel[0]]["id"])
            self._reload_segments()
            self.set_status("Đã khôi phục bản sửa từ lịch sử.")
            self.refresh_list()
            win.destroy()

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="Khôi phục bản đã chọn",
                   command=restore).pack(side="left")
        ttk.Button(bar, text="Sao lưu lịch sử (JSON)",
                   command=self._export_history).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Nạp lịch sử (JSON)",
                   command=self._import_history).pack(side="left", padx=(6, 0))

    def _export_history(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="lich-su-sua.json")
        if path:
            self.store.export_json(self.book_id, path)
            self.set_status(f"Đã sao lưu lịch sử sửa: {path}")

    def _import_history(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("JSON", "*.json")])
        if path:
            n = self.store.import_json(path, self.book_id)
            self._reload_segments()
            self.set_status(f"Đã nạp {n} bản sửa từ {path} "
                            "(đã sao lưu xoay vòng trước khi nạp).")
            self.refresh_list()

    def show_unattached(self):
        rows = self.store.unattached_edits(self.book_id)
        win = tk.Toplevel(self)
        win.title("Sửa chưa gắn được")
        win.geometry("860x420")
        win.transient(self)
        lb = tk.Listbox(win, width=120, height=20)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for e in rows:
            lb.insert("end", f"Trang {e['page'] or '?'} · "
                             f"{' '.join((e['orig_text'] or '').split())[:60]} → "
                             f"{' '.join((e['edited_trans'] or '').split())[:60]}")
        if not rows:
            lb.insert("end", "Mọi bản sửa đều gắn được vào đoạn hiện tại. "
                             "Nếu phân đoạn thay đổi, bản sửa lệch sẽ hiện "
                             "ở đây để gắn lại, không mất.")
        ttk.Label(win, text="Các bản sửa này không khớp đoạn nào trong "
                            "danh mục hiện tại (phân đoạn đã đổi). Chúng "
                            "vẫn được giữ và tự gắn lại khi đoạn khớp "
                            "xuất hiện.").pack(padx=8, pady=(0, 8))

    # -- duyet bang ban phim / ghi chu / dau trang -------------------------
    def prev_yellow(self):
        yellows = [s for s in self.segments
                   if s["status"] in YELLOW_STATUSES]
        if not yellows:
            self.set_status("Không còn chỗ vàng nào.")
            return
        cur = self.current["seg_key"] if self.current else None
        keys = [s["seg_key"] for s in self.segments]
        pos = keys.index(cur) if cur in keys else len(keys)
        before = [s for s in yellows if keys.index(s["seg_key"]) < pos]
        nxt = before[-1] if before else yellows[-1]
        self.filter_var.set("Chỗ vàng")
        self.refresh_list(keep_key=nxt["seg_key"])

    def step_shown(self, delta):
        if not self._display_rows:
            return
        sel = self.tree.selection()
        idx = int(sel[0]) if sel else 0
        idx = max(0, min(len(self._display_rows) - 1, idx + delta))
        self.tree.selection_set(str(idx))
        self.tree.see(str(idx))
        self._stash_draft()
        seg = self._display_rows[idx][0]
        self._show_segment(seg)
        self.select_segment(seg)

    def reviewed_and_next(self):
        if self.current:
            self.store.mark_reviewed(self.book_id,
                                     self.current["seg_key"], True)
            self._reload_segments()
        self.next_yellow()
        stats = UE.reviewed_stats(self.segments)
        self.set_status(f"Đã soát {stats['reviewed']}/{stats['total']} "
                        f"({stats['percent']}%) — chỗ vàng tiếp theo.")

    def save_note(self):
        if not self.current:
            return
        self.store.set_note(self.book_id, self.current["seg_key"],
                            self.note_var.get().strip())
        self._reload_segments()
        self.set_status("Đã lưu ghi chú cá nhân cho đoạn (xuất riêng, "
                        "không vào file dịch).")

    def toggle_bookmark(self):
        if not self.current:
            return
        seg = self.current
        title = " ".join((seg.get("trans") or seg.get("orig") or "")
                         .split())[:90]
        self.store.set_bookmark(self.book_id, seg["seg_key"], seg["page"],
                                title, on=not seg.get("bookmarked"))
        self._reload_segments()
        self.set_status("Đã bỏ dấu trang." if seg.get("bookmarked")
                        else "Đã đánh dấu trang — xem ở Mục lục cá nhân.")
        self.refresh_list(keep_key=seg["seg_key"])

    def _show_crop(self, seg):
        """Anh cat quanh doan canh ban goc/dich (chu hinh/khong vua)."""
        try:
            if not self._preview_pdf or not seg.get("bbox"):
                self.crop_lbl.configure(image="", text="")
                return
            png = EP.crop_png(self._preview_pdf, int(seg["page"]),
                              seg["bbox"], scale=1.6)
            if not png:
                self.crop_lbl.configure(image="", text="")
                return
            img = tk.PhotoImage(data=png)
            # thu nho neu qua rong cho cot phai (1.6.8.7: cot phai o
            # cua so 1280 chi ~411px, anh 520 bi cut mep phai)
            while img.width() > 400 and img.width() > 2:
                img = img.subsample(2, 2)
            self._crop_img = img
            self.crop_lbl.configure(image=img, text="")
        except Exception:
            self.crop_lbl.configure(image="", text="")

    # -- hop thoai cong cu ---------------------------------------------------
    def _ask_two(self, title, label_a, label_b):
        win = tk.Toplevel(self)
        win.title(title)
        win.transient(self)
        win.grab_set()
        va, vb = tk.StringVar(), tk.StringVar()
        ttk.Label(win, text=label_a).pack(anchor="w", padx=10, pady=(10, 2))
        ea = ttk.Entry(win, textvariable=va, width=52)
        ea.pack(padx=10)
        ttk.Label(win, text=label_b).pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Entry(win, textvariable=vb, width=52).pack(padx=10)
        result = {}
        bar = ttk.Frame(win)
        bar.pack(pady=10)

        def ok():
            result["a"], result["b"] = va.get(), vb.get()
            win.destroy()
        ttk.Button(bar, text="Xem trước / Thực hiện", command=ok).pack(
            side="left")
        ttk.Button(bar, text="Huỷ", command=win.destroy).pack(
            side="left", padx=(6, 0))
        ea.focus_set()
        self.wait_window(win)
        return (result.get("a"), result.get("b")) if result else (None, None)

    def bulk_replace_dialog(self):
        find, replace = self._ask_two(
            "Tìm–thay thuật ngữ toàn cuốn",
            "Tìm trong bản dịch:", "Thay bằng:")
        if not find:
            return
        preview = UE.bulk_replace_preview(self.segments, find, replace)
        if not preview["segments"]:
            messagebox.showinfo("Tìm–thay", "Không tìm thấy chỗ nào.",
                                parent=self)
            return
        sample = "\n".join(
            f"Trang {h['page']} ({h['count']} chỗ): {h['after'][:90]}"
            for h in preview["hits"][:8])
        if not messagebox.askyesno(
                "Tìm–thay toàn cuốn",
                f"Sẽ thay {preview['occurrences']} chỗ trong "
                f"{preview['segments']} đoạn.\n\n{sample}\n\n"
                "Mỗi đoạn thành một bản sửa tay, hoàn tác được. Tiếp tục?",
                parent=self):
            return
        opts = self.app._current_options()
        n_seg, n_occ, ids = UE.bulk_replace_apply(
            self.store, self.book_id, self.segments, find, replace,
            src=opts.get("src_lang", "auto"),
            dst=opts.get("dst_lang", "vi"))
        self._last_bulk_edit_ids = ids
        self._reload_segments()
        self.refresh_list()
        if messagebox.askyesno(
                "Tìm–thay xong",
                f"Đã thay {n_occ} chỗ trong {n_seg} đoạn. "
                "Hoàn tác toàn bộ lần thay này?", parent=self):
            undone = UE.bulk_replace_undo(self.store, ids)
            self._reload_segments()
            self.refresh_list()
            self.set_status(f"Đã hoàn tác {undone} đoạn của lần tìm–thay.")
        else:
            self.set_status(f"Đã thay {n_occ} chỗ trong {n_seg} đoạn "
                            "(lịch sử giữ đầy đủ).")

    def _list_dialog(self, title, lines, on_pick=None):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("900x480")
        win.transient(self)
        lb = tk.Listbox(win, width=130, height=24)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for line in lines or ["(trống)"]:
            lb.insert("end", line)
        if on_pick:
            def pick(_e=None):
                sel = lb.curselection()
                if sel:
                    on_pick(sel[0])
                    win.destroy()
            lb.bind("<Double-Button-1>", pick)
            ttk.Button(win, text="Đi tới / Chọn mục đã chọn",
                       command=pick).pack(pady=(0, 8))
        return win

    def terminology_dialog(self):
        glossary = {}
        try:
            glossary = dict(self.app._current_options().get("glossary")
                            or {})
        except Exception:
            pass
        rows = UE.terminology_table(self.segments, glossary)
        self._list_dialog(
            f"Bảng thuật ngữ Anh–Việt ({len(rows)} thuật ngữ)",
            [f"{o}  →  {t}" + (f"  ({n} lần)" if n else "")
             for o, t, n in rows])
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="bang-thuat-ngu.csv")
        if path:
            n = UE.export_terminology(self.segments, path, glossary)
            self.set_status(f"Đã xuất bảng thuật ngữ {n} dòng: {path}")

    def consistency_dialog(self):
        issues = UE.consistency_issues(self.segments)
        if not issues:
            messagebox.showinfo(
                "Kiểm nhất quán",
                "Không có đoạn gốc nào bị dịch thành nhiều bản khác nhau.",
                parent=self)
            return
        lines = []
        flat = []
        for issue in issues[:60]:
            lines.append(f"Gốc: {issue['orig'][:100]}")
            flat.append(None)
            for v in issue["variants"]:
                lines.append(f"    → {v['trans'][:90]}  ({v['count']} chỗ, "
                             f"trang {', '.join(map(str, v['pages'][:6]))})")
                flat.append((issue["orig"], v["trans"]))

        def pick(idx):
            if idx < len(flat) and flat[idx]:
                orig, chosen = flat[idx]
                opts = self.app._current_options()
                UE.consistency_resolve(
                    self.store, self.book_id, self.segments, orig, chosen,
                    src=opts.get("src_lang", "auto"),
                    dst=opts.get("dst_lang", "vi"))
                self._reload_segments()
                self.refresh_list()
                self.set_status("Đã chốt một bản dịch cho mọi chỗ giống hệt.")
        self._list_dialog(
            f"Kiểm nhất quán — {len(issues)} gốc có nhiều bản dịch "
            "(bấm đúp bản muốn chốt)", lines, on_pick=pick)

    def yellow_list_dialog(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".html",
            filetypes=[("HTML in được", "*.html"), ("Văn bản", "*.txt"),
                       ("CSV", "*.csv")],
            initialfile="danh-sach-cho-vang.html")
        if not path:
            return
        fmt = "html" if path.lower().endswith(".html") else (
            "csv" if path.lower().endswith(".csv") else "txt")
        n = UE.export_yellow_list(self.segments, path, fmt)
        self.set_status(f"Đã xuất danh sách {n} chỗ vàng: {path}")

    def personal_toc_dialog(self):
        toc = UE.personal_toc(self.store, self.book_id, self.segments)
        notes_n = len(self.store.notes(self.book_id))

        def pick(idx):
            if idx < len(toc):
                self.filter_var.set("Tất cả đoạn")
                self.refresh_list(keep_key=toc[idx]["seg_key"])
        self._list_dialog(
            f"Mục lục cá nhân ({len(toc)} dấu trang · {notes_n} ghi chú)",
            [f"Trang {t['page']} · {t['title']}" for t in toc] or
            ["Chưa có dấu trang. Chọn đoạn rồi bấm 🔖 Dấu trang."],
            on_pick=pick if toc else None)
        if notes_n and messagebox.askyesno(
                "Ghi chú cá nhân",
                f"Xuất {notes_n} ghi chú ra file riêng?", parent=self):
            path = filedialog.asksaveasfilename(
                parent=self, defaultextension=".txt",
                filetypes=[("Văn bản", "*.txt")],
                initialfile="ghi-chu-ca-nhan.txt")
            if path:
                n = UE.export_notes(self.store, self.book_id,
                                    self.segments, path)
                self.set_status(f"Đã xuất {n} ghi chú: {path}")

    def compare_dialog(self):
        a = filedialog.askopenfilename(
            parent=self, title="Bản xuất thứ nhất (PDF)",
            filetypes=[("PDF", "*.pdf")])
        if not a:
            return
        b = filedialog.askopenfilename(
            parent=self, title="Bản xuất thứ hai (PDF)",
            filetypes=[("PDF", "*.pdf")])
        if not b:
            return
        self.set_status("Đang so hai bản xuất theo đoạn…")

        def work():
            try:
                rep = UE.compare_exports(a, b)
                lines = [f"Bản A {rep['pages_a']} trang · Bản B "
                         f"{rep['pages_b']} trang · "
                         f"{rep['diff_blocks']} khối khác nhau"]
                lines += [f"Trang {d['page']} · chỉ ở {d['side']}: "
                          f"{d['text']}" for d in rep["diffs"]]
                self._ui_queue.put(lambda: self._list_dialog(
                    "So hai bản xuất theo đoạn", lines))
                self._ui_queue.put(lambda: self.set_status(
                    f"So xong: {rep['diff_blocks']} khối khác nhau giữa "
                    "hai bản xuất."))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self.set_status(
                    f"So hai bản chưa được: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def phone_export(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".html",
            filetypes=[("HTML đọc điện thoại", "*.html")],
            initialfile="doc-dien-thoai.html")
        if not path:
            return
        n = UE.export_phone_html(
            self.segments, path,
            title=f"Bản dịch — {os.path.basename(self.src_path)}")
        self.set_status(f"Đã xuất bản đọc điện thoại {n} đoạn: {path} "
                        "(mở bằng trình duyệt điện thoại, một cột chữ to).")

    def compress_dialog(self):
        src = self.prev_out if self.prev_out and \
            str(self.prev_out).lower().endswith(".pdf") else None
        if not src:
            src = filedialog.askopenfilename(
                parent=self, title="PDF cần nén (dựng lại không mất chất lượng)",
                filetypes=[("PDF", "*.pdf")])
            if not src:
                return
        dst = filedialog.asksaveasfilename(
            parent=self, defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile=os.path.splitext(os.path.basename(src))[0]
            + "-nen.pdf")
        if not dst:
            return
        self.set_status("Đang nén PDF (garbage=3, deflate) và kiểm render…")

        def work():
            try:
                rep = UE.compress_pdf(src, dst, garbage=3, deflate=True)
                self._ui_queue.put(lambda: self.set_status(
                    f"Đã nén: {rep['size_before']:,} → "
                    f"{rep['size_after']:,} byte "
                    f"(giảm {rep['saved_percent']}%) trong "
                    f"{rep['seconds']} giây · {rep['pages']} trang · "
                    "render mẫu giống hệt: "
                    f"{'có' if rep['render_identical_sample'] else 'KHÔNG'}"
                    f" · {dst}"))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self.set_status(
                    f"Nén PDF chưa được: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def shared_glossary_dialog(self):
        opts = self.app._current_options()
        specialty = opts.get("specialty", "general")
        shared = self.store.shared_glossary(specialty)
        book_glossary = dict(opts.get("glossary") or {})
        lines = [f"Chuyên ngành: {specialty} · từ điển chung đã có "
                 f"{len(shared)} thuật ngữ · từ điển cuốn hiện tại "
                 f"{len(book_glossary)} thuật ngữ.",
                 "Chia sẻ = đưa từ điển cuốn vào kho chung cùng chuyên "
                 "ngành (chỉ khi bạn chọn).",
                 "Nạp chung = gộp kho chung vào từ điển cuốn này."]
        lines += [f"{k} → {v}" for k, v in sorted(shared.items())[:80]]
        win = self._list_dialog("Từ điển dùng chung cùng chuyên ngành",
                                lines)
        bar = ttk.Frame(win)
        bar.pack(pady=(0, 8))

        def share():
            n = self.store.share_glossary(specialty, book_glossary)
            self.set_status(f"Đã chia sẻ {n} thuật ngữ vào kho chung "
                            f"chuyên ngành {specialty}.")
            win.destroy()

        def load_shared():
            merged = dict(shared)
            merged.update(book_glossary)
            try:
                self.app.set_book_glossary(self.src_path, merged)
            except Exception:
                for term, trans in shared.items():
                    if term not in book_glossary:
                        self.app.add_book_glossary_term(
                            self.src_path, term, trans)
            self.set_status(f"Đã nạp {len(shared)} thuật ngữ chung vào "
                            "cuốn này (từ điển cuốn thắng khi trùng).")
            win.destroy()

        def export_g():
            path = filedialog.asksaveasfilename(
                parent=win, defaultextension=".json",
                filetypes=[("JSON", "*.json")],
                initialfile="tu-dien.json")
            if path:
                n = UE.export_glossary_json(book_glossary, path, specialty)
                self.set_status(f"Đã xuất từ điển {n} thuật ngữ: {path}")

        def import_g():
            path = filedialog.askopenfilename(
                parent=win, filetypes=[("JSON", "*.json")])
            if path:
                _spec, terms = UE.import_glossary_json(path)
                for term, trans in terms.items():
                    self.app.add_book_glossary_term(
                        self.src_path, term, trans)
                self.set_status(f"Đã nạp từ điển {len(terms)} thuật ngữ "
                                f"từ {path}.")
                win.destroy()
        ttk.Button(bar, text="Chia sẻ từ điển cuốn", command=share).pack(
            side="left")
        ttk.Button(bar, text="Nạp kho chung vào cuốn",
                   command=load_shared).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Xuất từ điển", command=export_g).pack(
            side="left", padx=(6, 0))
        ttk.Button(bar, text="Nạp từ điển", command=import_g).pack(
            side="left", padx=(6, 0))

    # -- song ngu / toi / phong chu / tro giup -------------------------------
    def toggle_bilingual(self):
        if not self._preview_pdf or not str(
                self.src_path).lower().endswith(".pdf"):
            self.set_status("Song ngữ cạnh nhau cần file gốc PDF và bản "
                            "xuất PDF để đặt hai trang cạnh nhau.")
            return
        self._bilingual = not self._bilingual
        if self._bilingual and not hasattr(self, "src_canvas"):
            mid = self.preview_canvas.master.master
            wrap = ttk.Frame(mid)
            wrap.pack(fill="both", expand=True, pady=(6, 0))
            ttk.Label(wrap, text="Bản gốc (cuộn đồng bộ với bản dịch):"
                      ).pack(anchor="w")
            self.src_canvas = tk.Canvas(wrap, bg="#444444", height=300,
                                        highlightthickness=0)
            vsb = ttk.Scrollbar(wrap, orient="vertical",
                                command=self._bilingual_scroll)
            self.src_canvas.configure(yscrollcommand=vsb.set)
            self.src_canvas.pack(side="left", fill="both", expand=True)
            vsb.pack(side="right", fill="y")
            self.src_canvas.bind(
                "<MouseWheel>",
                lambda e: self._bilingual_wheel(e))
            self.preview_canvas.configure(
                yscrollcommand=self._preview_yscroll)
        if hasattr(self, "src_canvas"):
            self.src_canvas.master.pack(fill="both", expand=True,
                                        pady=(6, 0)) if self._bilingual \
                else self.src_canvas.master.pack_forget()
        if self._bilingual:
            self._render_src_page()
        self.set_status("Song ngữ cạnh nhau: bản gốc dưới bản dịch, "
                        "cuộn đồng bộ." if self._bilingual
                        else "Đã tắt song ngữ cạnh nhau.")

    def _bilingual_scroll(self, *args):
        self.src_canvas.yview(*args)
        self.preview_canvas.yview_moveto(self.src_canvas.yview()[0])

    def _preview_yscroll(self, first, last):
        if getattr(self, "_preview_vsb", None) is not None:
            self._preview_vsb.set(first, last)
        if getattr(self, "_bilingual", False) and \
                hasattr(self, "src_canvas"):
            try:
                self.src_canvas.yview_moveto(float(first))
            except Exception:
                pass

    def _bilingual_wheel(self, event):
        self.src_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        self.preview_canvas.yview_moveto(self.src_canvas.yview()[0])

    def _render_src_page(self):
        if not getattr(self, "_bilingual", False) or \
                not hasattr(self, "src_canvas"):
            return
        try:
            scale = getattr(self, "_preview_scale_used", 1.0)
            png, pw, ph, _total = EP.render_page_png(
                self.src_path, self._preview_page, scale)
            self._src_img = tk.PhotoImage(data=png)
            self.src_canvas.delete("all")
            self.src_canvas.create_image(0, 0, anchor="nw",
                                         image=self._src_img)
            self.src_canvas.configure(
                scrollregion=(0, 0, pw * scale, ph * scale))
            self.src_canvas.yview_moveto(self.preview_canvas.yview()[0])
        except Exception as e:  # noqa: BLE001
            self.set_status(f"Không hiện được trang gốc song ngữ: {e}")

    def toggle_dark(self):
        self._dark = not self._dark
        self._apply_dark()
        self.store.set_editor_state(self.book_id, "dark", self._dark)

    def _apply_dark(self):
        bg = "#1e1e1e" if self._dark else "white"
        fg = "#eeeeee" if self._dark else "black"
        for widget in (getattr(self, "orig_text", None),
                       getattr(self, "trans_text", None)):
            if widget is not None:
                widget.configure(bg=bg, fg=fg,
                                 insertbackground=fg)
        if hasattr(self, "preview_canvas"):
            self.preview_canvas.configure(
                bg="#222222" if self._dark else "#666666")
        if self._default_bg is None:
            self._default_bg = self.cget("bg")
        self.configure(bg="#2b2b2b" if self._dark else self._default_bg)
        self.set_status("Chế độ tối trình sửa: "
                        + ("bật." if self._dark else "tắt."))

    def font_scale(self, factor):
        self._font_scale = max(0.7, min(1.8, self._font_scale * factor))
        self._apply_font_scale()
        self.store.set_editor_state(self.book_id, "font_scale",
                                    self._font_scale)

    def _apply_font_scale(self):
        size = max(8, round(11 * self._font_scale))
        for widget in (getattr(self, "orig_text", None),
                       getattr(self, "trans_text", None)):
            if widget is not None:
                widget.configure(font=("TkDefaultFont", size))
        style = ttk.Style(self)
        style.configure("Treeview", font=("TkDefaultFont", size),
                        rowheight=round(size * 1.9))
        self.set_status(f"Cỡ chữ giao diện trình sửa: {size}pt.")

    def show_help(self):
        self._list_dialog("Trợ giúp trình sửa bản dịch (tiếng Việt)", [
            "Ctrl+S — lưu sửa đoạn đang chọn (hết vàng ngay).",
            "F3 / Shift+F3 — chỗ vàng tiếp / trước.",
            "Ctrl+Enter — đánh dấu đã soát rồi sang chỗ vàng tiếp.",
            "Alt+↓ / Alt+↑ — đoạn tiếp / trước trong danh sách.",
            "F1 — trợ giúp này. Esc — huỷ hộp sửa trên trang.",
            "Bấm vào đoạn trên trang xem trước để sửa ngay tại chỗ "
            "(trang xoay cũng bấm đúng đoạn).",
            "Mọi chỗ giống hệt — sửa một chỗ áp mọi chỗ trùng hệt; "
            "Chỉ chỗ này — chỉ trang/đoạn này (kể cả chữ trong hình); "
            "Đầu trang theo mẫu — áp mọi đầu trang chỉ khác số trang, "
            "số trang tự thay đúng từng trang.",
            "Bộ lọc Tập trung — chỉ chỗ vàng và đoạn kề; Nhãn ngắn — "
            "nhãn hình/bảng (danh sách chính xếp thân bài trước).",
            "Tìm: gõ tiếng Anh hoặc tiếng Việt, có dấu hay không dấu "
            "đều tìm được trong toàn cuốn.",
            "Tìm–thay toàn cuốn có xem trước số chỗ và hoàn tác.",
            "Ghi chú/dấu trang là của riêng bạn, xuất riêng, không vào "
            "file dịch. Vị trí sửa được nhớ cho lần mở sau.",
            "Xuất lại bản đã sửa dùng bản dịch đã lưu, 0 lượt "
            "Google/Lens; đoạn chưa dịch giữ gốc + vàng + đếm rõ.",
        ])


    def reexport(self):
        self._stash_draft()
        if self._dirty and self.current:
            if messagebox.askyesno(
                    "Sửa bản dịch",
                    "Đoạn đang sửa chưa lưu. Lưu rồi xuất lại?",
                    parent=self):
                self.save_current()
        self.btn_export.configure(state="disabled")
        self.set_status("Đang xuất lại bản đã sửa (0 lượt Google/Lens)…")

        def work():
            try:
                out, rep = self.app.reexport_edited(
                    self.src_path, self.prev_out, self.book_id)
                self._ui_queue.put(lambda: self._reexport_done(out, rep))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self._reexport_failed(e))

        threading.Thread(target=work, daemon=True).start()

    def _reexport_done(self, out, rep):
        self.btn_export.configure(state="normal")
        self.prev_out = out
        pages = (rep or {}).get("edited_pages") or []
        self.set_status(
            f"Đã xuất bản đã sửa: {out}"
            + (f" · dựng lại trang {', '.join(map(str, pages))}, "
               "trang khác chép nguyên" if pages else "")
            + " · 0 lượt Google/Lens.")
        self._reload_segments()
        self.refresh_list()

    def _reexport_failed(self, e):
        self.btn_export.configure(state="normal")
        self.set_status(f"Xuất lại chưa được: {e}. Bản sửa vẫn đã lưu, "
                        "không mất.")

    def _close(self):
        self._stash_draft()
        if self._preview_tmp:
            import shutil
            shutil.rmtree(self._preview_tmp, ignore_errors=True)
        self.destroy()
