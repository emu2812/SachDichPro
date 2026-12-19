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
from . import edit_review as ER
from . import review1694 as R1694
from . import user_edits as UE

FILTERS = [
    ("yellow", "Chỗ vàng"),
    ("real_yellow", "Vàng thân bài (soát thật)"),
    ("label_yellow", "Vàng nhãn ngắn"),
    ("missing_sentence", "Nghi thiếu câu"),
    ("no_translate", "Không cần dịch"),
    ("focus", "Tập trung (vàng + kề)"),
    ("kept_original", "Giữ nguyên gốc"),
    ("near_match", "Gần khớp"),
    ("not_fit", "Không vừa khung"),
    ("number_mismatch", "Lệch số/liều"),
    ("drug_dose", "Thuốc/liều (soát riêng)"),
    ("picture_text", "Chữ trong hình"),
    ("labels", "Nhãn ngắn"),
    ("edited", "Đã sửa"),
    ("unreviewed", "Chưa soát"),
    ("bookmarked", "Đã đánh dấu trang"),
    ("hard", "Đoạn khó"),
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
    if filt == "real_yellow" and not (
            st in YELLOW_STATUSES and not ER.is_label_segment(seg)):
        return False
    if filt == "label_yellow" and not (
            st in YELLOW_STATUSES and ER.is_label_segment(seg)):
        return False
    if filt == "missing_sentence" and "missing_sentence" not in \
            (seg.get("flags") or []):
        return False
    if filt == "drug_dose" and not R1694.is_drug_dose_segment(seg):
        return False
    if filt == "no_translate" and st != "no_translate":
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
    if filt == "hard" and not seg.get("hard"):
        return False
    if filt not in ("all", "yellow", "focus", "picture_text", "edited",
                    "unreviewed", "labels", "bookmarked", "hard",
                    "real_yellow",
                    "label_yellow", "missing_sentence", "drug_dose",
                    "no_translate") and st != filt:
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
    def __init__(self, app, src_path, prev_out=None,
                 initial_filter="yellow", partial_pages=None,
                 initial_page=None, initial_seg_key=None):
        super().__init__(app)
        self.app = app
        self.src_path = src_path
        self.prev_out = prev_out
        self.store = app.translator.edit_store()
        self.book_id = app.translator.set_book_context(src_path)
        self.segments = []
        self.shown = []
        # P1: sua phan da dich khi dang dich/tam dung/bi chan.
        self.partial_pages = sorted({int(p) for p in
                                     (partial_pages or []) if int(p) >= 1}) \
            or None
        self.initial_page = initial_page
        self.initial_seg_key = initial_seg_key
        self._catalog_loading = True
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
        self._drug_cache = None  # (segments_ref, rows) 1.6.9.4 lane B
        self._gloss_sugg = []
        self._gloss_after = None
        # Phien soát/sua: toc do that cho uoc luong thoi gian + hoan
        # tac ca phien (ghi ben trong store, dong/mo lai van hoan tac
        # duoc phien truoc).
        import time as _time
        import uuid as _uuid
        self._session_id = _uuid.uuid4().hex[:12]
        self._session_started = _time.time()
        self._session_actions = 0
        self._preexport_ack = False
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
        self.bind("<Control-g>", lambda _e: self.jump_dialog())
        # C1 soát mot tay: Alt+J/K vang tiep/truoc, Alt+L da soát +
        # tiep, Alt+; luu + tiep, Alt+' hoan tac. Phim don j/k/l khi
        # khong dang go trong o chu (tranh nuot chu tieng Viet).
        self.bind("<Alt-j>", lambda _e: self.next_yellow())
        self.bind("<Alt-k>", lambda _e: self.prev_yellow())
        self.bind("<Alt-l>", lambda _e: self.reviewed_and_next())
        self.bind("<Alt-semicolon>", lambda _e: self.save_and_next())
        self.bind("<Alt-apostrophe>", lambda _e: self.undo_current())
        self.bind("<KeyPress-j>", self._one_hand_key)
        self.bind("<KeyPress-k>", self._one_hand_key)
        self.bind("<KeyPress-l>", self._one_hand_key)
        self.protocol("WM_DELETE_WINDOW", self._close)
        # B4: trang xem truoc dau tien hien ngay, danh muc dung o nen.
        if self._preview_pdf:
            self.after(10, lambda: self.preview_goto(
                int(self.initial_page or 1)))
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
            top, textvariable=self.filter_var, state="readonly", width=24,
            values=[label for _k, label in FILTERS])
        self.filter_combo.pack(side="left")
        self.filter_combo.bind("<<ComboboxSelected>>",
                               lambda _e: self.refresh_list())
        ttk.Label(top, text="Tìm:").pack(side="left", padx=(10, 2))
        self.search_var = tk.StringVar()
        ent = ttk.Entry(top, textvariable=self.search_var, width=24)
        ent.pack(side="left")
        ent.bind("<Return>", lambda _e: self.refresh_list())
        ttk.Label(top, text="Trang:").pack(side="left", padx=(10, 2))
        self.page_from_var = tk.StringVar()
        self.page_to_var = tk.StringVar()
        _pf = ttk.Entry(top, textvariable=self.page_from_var, width=6)
        _pf.pack(side="left")
        _pf.bind("<Return>", lambda _e: self.refresh_list())
        ttk.Label(top, text="–").pack(side="left")
        _pt = ttk.Entry(top, textvariable=self.page_to_var, width=6)
        _pt.pack(side="left")
        _pt.bind("<Return>", lambda _e: self.refresh_list())
        # 1.6.9.0 don giao dien: bo nut "Loc" - doi bo loc tu loc,
        # Enter o Tim/trang tu/trang den deu loc (khong mat duong).
        self.count_lbl = ttk.Label(top, text="")
        self.count_lbl.pack(side="right")

        # (1) Thanh trang thai tung trang: xanh da dich, vang con
        # vang, xam chua dich; bam o trang nao nhay/mo sua trang do.
        strip_row = ttk.Frame(self)
        strip_row.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Label(strip_row, text="Trang:").pack(side="left", padx=(0, 4))
        self.page_strip = tk.Canvas(strip_row, height=16,
                                    highlightthickness=0)
        strip_sb = ttk.Scrollbar(strip_row, orient="horizontal",
                                 command=self.page_strip.xview)
        self.page_strip.configure(xscrollcommand=strip_sb.set)
        self.page_strip.pack(side="left", fill="x", expand=True)
        strip_sb.pack(side="right", fill="y")
        self.page_strip.bind("<Button-1>", self._page_strip_click)
        self._strip_cell = 6
        self._strip_pages = []
        self.strip_lbl = ttk.Label(strip_row, text="")
        self.strip_lbl.pack(side="right", padx=(6, 0))

        body = ttk.PanedWindow(self, orient="horizontal")
        self._body = body
        body.pack(fill="both", expand=True, padx=8, pady=4)
        self._body_frame = body
        left = ttk.Frame(body)
        self.tree = ttk.Treeview(
            left, columns=("page", "status", "text"), show="headings",
            selectmode="browse")
        self.tree.heading("page", text="Trang")
        self.tree.heading("status", text="Trạng thái")
        self.tree.heading("text", text="Đoạn")
        # A4: cot Trang 52px o 125% cat thanh "Tran"; rong hon + min.
        self.tree.column("page", width=68, minwidth=68, stretch=False)
        self.tree.column("status", width=124, minwidth=110, stretch=False)
        self.tree.column("text", width=260, minwidth=160)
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
        self.orig_text = tk.Text(right, height=3, width=44, wrap="word",
                                 state="disabled")
        self.orig_text.pack(fill="both", expand=True)
        ttk.Label(right, text="Bản dịch (sửa tại đây):").pack(
            anchor="w", pady=(6, 0))
        self.trans_text = tk.Text(right, height=4, width=44, wrap="word", undo=True)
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
        # 1.6.9.4 lane B: goi y tu dien cuon tai cho vang - chi hien
        # khi thuat ngu khop chu goc, bam moi chen/thay (khong tu sua).
        self._gloss_frame = ttk.Frame(right)
        self._gloss_lbl = ttk.Label(
            self._gloss_frame, wraplength=440, justify="left",
            text="Gợi ý từ điển cuốn (bấm để chèn/thay, không tự sửa):")
        self._gloss_lbl.pack(anchor="w")
        self._gloss_btns = ttk.Frame(self._gloss_frame)
        self._gloss_btns.pack(fill="x", pady=(2, 0))
        scope = ttk.Frame(right)
        self._gloss_before = scope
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
        self.apply_lbl.grid(row=2, column=0, columnspan=3, sticky="w")
        # 1.6.8.7: radio dau trang o HANG RIENG - ban cu cung hang 3 radio
        # + nhan dem cho -> tran mep phai panel o 1520/1536/1280 (125%).
        self.hf_radio = ttk.Radiobutton(
            scope, text="Đầu trang theo mẫu (mọi số trang)",
            variable=self.scope_var, value="header_pattern")
        self.hf_radio.grid(row=1, column=0, columnspan=3, sticky="w",
                           pady=(2, 0))
        note_row = ttk.Frame(right)
        note_row.pack(fill="x", pady=(6, 0))
        note_row.columnconfigure(1, weight=1)
        ttk.Label(note_row, text="Ghi chú:").grid(row=0, column=0)
        self.note_var = tk.StringVar()
        note_ent = ttk.Entry(note_row, textvariable=self.note_var)
        note_ent.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        note_ent.bind("<Return>", lambda _e: self.save_note())
        # 1.6.9.4 don giao dien: bo nut "Luu chu" trung Enter; roi o
        # ghi chu (doi doan/bam cho khac) tu luu neu chu da doi. Nut
        # Dau trang len CUNG hang ghi chu (hang rieng bi day xuong
        # duoi mep khi thanh goi y tu dien hien - doc mat gate PC).
        note_ent.bind("<FocusOut>",
                      lambda _e: self._save_note_if_changed())
        ttk.Button(note_row, text="Dấu trang",
                   command=self.toggle_bookmark).grid(
                       row=0, column=2, padx=(4, 0))
        body.add(right, weight=3)

        self.status_lbl = ttk.Label(self, text="", wraplength=1140,
                                    justify="left")
        self.status_lbl.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.bind("<Configure>", lambda _e: self.winfo_width() > 200
                  and self.status_lbl.configure(
                      wraplength=max(200, self.winfo_width() - 20)),
                  add="+")
        btns = ttk.Frame(self)
        # A4: 2 hang nut hanh dong - 1 hang tran mep o 1280/125%.
        _brow1 = ttk.Frame(btns)
        _brow1.pack(fill="x")
        _brow2 = ttk.Frame(btns)
        _brow2.pack(fill="x", pady=(3, 0))
        self.btn_save = ttk.Button(_brow1, text="Lưu sửa (Ctrl+S)",
                                   command=self.save_current)
        self.btn_save.pack(side="left")
        ttk.Button(_brow1, text="Hoàn tác sửa",
                   command=self.undo_current).pack(side="left", padx=(6, 0))
        ttk.Button(_brow1, text="Đã soát, tiếp (Alt+L)",
                   command=self.reviewed_and_next).pack(
                       side="left", padx=(6, 0))
        ttk.Button(_brow1, text="Chỗ vàng tiếp (F3)",
                   command=self.next_yellow).pack(side="left", padx=(6, 0))
        # Gon giao dien 1.6.8.9: "Them vao tu dien cuon / Lich su sua /
        # Sua chua gan duoc" vao menu nhom ben duoi (it dung, trung
        # duong voi hop sua tren trang + goi y thuat ngu); hang nay chi
        # con hanh dong cot loi + xuat lai.
        ttk.Button(_brow2, text="Không cần dịch",
                   command=self.toggle_no_translate).pack(side="left")
        self.btn_hard = ttk.Button(
            _brow2, text="Đoạn khó", command=self.toggle_hard)
        self.btn_hard.pack(side="left", padx=(6, 0))
        self.btn_export = ttk.Button(_brow2, text="Xuất lại bản đã sửa",
                                     command=self.reexport)
        self.btn_export.pack(side="right")
        tools = ttk.Frame(self)
        tools.pack(side="bottom", fill="x", padx=8, pady=(0, 2))
        btns.pack(side="bottom", fill="x", padx=8, pady=(4, 4))
        self._tools_frame = tools
        # Gon giao dien 1.6.8.9 (user: bo thua/lap): 21 nut cong cu
        # 3 hang -> 5 nut menu nhom 1 hang. Khong bo tinh nang nao;
        # tinh nang moi (goi y thuat ngu / doan kho) vao dung nhom,
        # khong them hang nut. Duong cot loi (luu/vang/xuat lai) o
        # hang tren khong doi.
        self._tool_groups = (
            ("Thuật ngữ ▾", (
                ("Gợi ý từ sửa tay…", self.learned_dialog),
                ("Kiểm nhất quán thuật ngữ…", self.consistency_dialog),
                ("Tìm–thay toàn cuốn…", self.bulk_replace_dialog),
                ("Thêm đoạn đang chọn vào từ điển cuốn",
                 self.add_glossary),
                ("Dọn khoảng trắng/dấu câu/viết hoa…",
                 self.cleanup_dialog),
                ("Danh sách viết tắt…", self.abbreviations_dialog),
                ("Tên riêng giữ nguyên…", self.proper_names_dialog),
                ("Bảng thuật ngữ…", self.terminology_dialog),
                ("Từ điển chung…", self.shared_glossary_dialog))),
            ("Danh sách ▾", (
                ("Nhảy tới trang in / chương… (Ctrl+G)",
                 self.jump_dialog),
                ("Bảng/công thức/cấu trúc/Anh sót/phủ định/link…",
                 self.core1691_dialog),
                ("Thuốc/liều soát riêng…", self.drug_dose_dialog),
                ("Danh sách vàng…", self.yellow_list_dialog),
                ("Nhãn hình còn thiếu…", self.figure_labels_dialog),
                ("Mục lục cá nhân…", self.personal_toc_dialog),
                ("Soát trước + thời gian còn lại…",
                 self.review_first_dialog),
                ("Soát chương…", self.chapters_dialog),
                ("Nhãn giống…", self.label_groups_dialog),
                ("Lịch sử sửa…", self.show_history),
                ("Sửa chưa gắn được…", self.show_unattached),
                ("Hoàn tác cả phiên sửa…", self.undo_session_dialog))),
            ("Cấu trúc đoạn ▾", (
                ("Gộp đoạn sau", self.merge_with_next),
                ("Tách đoạn…", self.split_dialog),
                ("Đảo khối sau", self.reorder_with_next),
                ("Hoàn tác gộp/tách", self.undo_segment_op))),
            ("Xuất & so ▾", (
                ("Kiểm trước xuất (dấu/font/tràn khung)…",
                 self.preexport_dialog),
                ("So hai bản xuất…", self.compare_dialog),
                ("Đọc điện thoại…", self.phone_export),
                ("Nén PDF…", self.compress_dialog))),
            ("Hiển thị ▾", (
                ("Song ngữ cạnh nhau", self.toggle_bilingual),
                ("Chế độ tối", self.toggle_dark),
                ("Chữ nhỏ hơn (A−)", lambda: self.font_scale(0.9)),
                ("Chữ lớn hơn (A+)", lambda: self.font_scale(1.1)),
                ("Trợ giúp (F1)", self.show_help))))
        _trow = ttk.Frame(tools)
        _trow.pack(fill="x", pady=(0, 2))
        for group_label, items in self._tool_groups:
            mb = ttk.Menubutton(_trow, text=group_label)
            menu = tk.Menu(mb, tearoff=0)
            for label, cmd in items:
                menu.add_command(label=label, command=cmd)
            mb.configure(menu=menu)
            mb.pack(side="left", padx=(0, 4))
        # Cua so thap: hang nut duoi duoc cap truoc, than giua co lai
        # (khong de nut cong cu bi day ra ngoai day cua so).
        try:
            self._body_frame.pack_forget()
            self._body_frame.pack(fill="both", expand=True, padx=8, pady=4)
        except Exception:
            pass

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
        # Doc tuy chon o luong chinh: luong nen doc bien Tk se loi
        # "main thread is not in main loop" khi cua so chua vao
        # mainloop / dang ban.
        try:
            _opts_main = self.app._current_options()
        except Exception:
            _opts_main = {}

        def work():
            try:
                opts = _opts_main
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
                        if self.partial_pages:
                            # P1: chi trang da dich xong cua phan xuat.
                            UE.catalog_from_pdf(
                                self.store, self.book_id, self.src_path,
                                self.app.translator, opts, progress=_prog,
                                prev_out=self.prev_out,
                                pages=self.partial_pages)
                        else:
                            # B4: 24 trang dau truoc de sua duoc ngay,
                            # phan con lai dung tiep o nen theo cum.
                            import fitz as _fitz
                            with _fitz.open(self.src_path) as _d:
                                _total = len(_d)
                            _first = list(range(1, min(24, _total) + 1))
                            UE.catalog_from_pdf(
                                self.store, self.book_id, self.src_path,
                                self.app.translator, opts,
                                prev_out=self.prev_out, pages=_first)
                            self._ui_queue.put(lambda: self._catalog_done(
                                self.store.list_segments(self.book_id),
                                partial_catalog=_total > 24))
                            for _a in range(25, _total + 1, 40):
                                UE.catalog_from_pdf(
                                    self.store, self.book_id,
                                    self.src_path, self.app.translator,
                                    opts, progress=_prog,
                                    prev_out=self.prev_out,
                                    pages=list(range(
                                        _a, min(_total, _a + 39) + 1)))
                                self._ui_queue.put(
                                    lambda: self._catalog_done(
                                        self.store.list_segments(
                                            self.book_id),
                                        partial_catalog=True))
                            segs = self.store.list_segments(self.book_id)
                            self._ui_queue.put(
                                lambda: self._catalog_done(segs))
                            return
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
                # A3: doi chieu chu thich vang file xuat, khong de
                # trang nao bao thieu vang trong danh muc.
                if self.prev_out and str(self.prev_out).lower() \
                        .endswith(".pdf"):
                    try:
                        self.store.reconcile_annotations(
                            self.book_id, self.prev_out)
                        segs = self.store.list_segments(self.book_id)
                    except Exception:
                        pass
                if self.partial_pages:
                    _done = set(self.partial_pages)
                    segs = [x for x in segs if int(x["page"]) in _done]
                self._ui_queue.put(lambda: self._catalog_done(segs))
            except Exception as e:  # noqa: BLE001
                self._ui_queue.put(lambda e=e: self.set_status(
                    f"Không dựng được danh mục đoạn: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _catalog_done(self, segs, partial_catalog=False):
        # B4: cum nen sau khong duoc rut ngan danh muc dang hien.
        if len(segs) >= len(self.segments) or not self.segments:
            self.segments = segs
        self._catalog_loading = partial_catalog
        stats = UE.reviewed_stats(self.segments)
        _partial_note = ""
        if self.partial_pages:
            _partial_note = (
                f" Đang sửa phần đã dịch (trang "
                f"{self.partial_pages[0]}–{self.partial_pages[-1]}); "
                "bản sửa lưu vào cuốn, dịch tiếp không mất và đoạn đã "
                "sửa không gửi Google.")
        self.set_status(
            f"Danh mục {stats['total']} đoạn · "
            f"{stats['real_yellow']} vàng thân bài · "
            f"{stats['label_yellow']} vàng nhãn ngắn · "
            f"{stats['no_translate']} không cần dịch · "
            f"đã soát {stats['reviewed']}/{stats['total']} "
            f"({stats['percent']}%)."
            + (" Đang dựng tiếp phần còn lại ở nền…" if partial_catalog
               else " Sửa xong lưu là hết vàng; xuất lại không gọi "
                    "Google/Lens.")
            + _partial_note)
        self._draw_page_strip()
        # Phien soát: mo lai tiep dung doan/chuong-trang/loc/tim lan
        # truoc (chi khi khong co dich nhay tu ngoai truyen vao).
        state = self.store.editor_state(self.book_id, "position", {}) or {}
        if not self.initial_seg_key and not self.initial_page:
            if state.get("filter"):
                self.filter_var.set(state["filter"])
            if state.get("search"):
                self.search_var.set(state["search"])
            if state.get("page_from"):
                self.page_from_var.set(str(state["page_from"]))
            if state.get("page_to"):
                self.page_to_var.set(str(state["page_to"]))
            if state.get("seg_key"):
                self.set_status(
                    self.status_lbl.cget("text")
                    + f" Tiếp tục phiên soát trước: trang "
                      f"{state.get('page') or '?'}"
                      + (f", chương/trang {state['page_from']}–"
                         f"{state['page_to']}"
                         if state.get("page_from") else "")
                      + f", lọc “{state.get('filter') or 'Chỗ vàng'}”.")
        self._dark = bool(self.store.editor_state(
            self.book_id, "dark", False))
        if self._dark:
            self._apply_dark()
        scale = self.store.editor_state(self.book_id, "font_scale", 1.0)
        if scale and abs(float(scale) - 1.0) > 0.01:
            self._font_scale = float(scale)
            self._apply_font_scale()
        self.refresh_list(keep_key=self.initial_seg_key
                          or state.get("seg_key"))
        if self.initial_page and not self.current:
            self.goto_page(int(self.initial_page))
        if self._preview_pdf:
            page = int(self.current["page"]) if self.current else \
                int(state.get("page") or 1)
            self.preview_goto(page, seg=self.current)
        self.after(600, self.maybe_backup_reminder)

    def _save_session_state(self):
        """Luu phien soát: doan dang chon, trang, khoang chuong/trang,
        bo loc, chu tim - mo lai tiep dung cho."""
        try:
            self.store.set_editor_state(
                self.book_id, "position",
                {"seg_key": self.current["seg_key"]
                 if self.current else None,
                 "page": int(self.current["page"])
                 if self.current else self._preview_page,
                 "filter": self.filter_var.get(),
                 "search": self.search_var.get(),
                 "page_from": self.page_from_var.get().strip(),
                 "page_to": self.page_to_var.get().strip()})
        except Exception:
            pass

    def _record_session(self, edit_ids):
        ids = [i for i in (edit_ids or []) if i]
        if ids:
            try:
                self.store.record_session_edits(
                    self.book_id, self._session_id, ids)
            except Exception:
                pass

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
        if filt == "drug_dose":
            _keys = {r["seg_key"] for r in self._drug_rows()}
            shown = [s for s in pool if s["seg_key"] in _keys
                     and segment_matches(s, "all", "", pf, pt)]
        else:
            shown = [s for s in pool
                     if segment_matches(s, filt, "", pf, pt)]
        if query:
            shown = UE.search_segments(shown, query)
        # Mac dinh danh sach soát theo muc quan trong: so/lieu/don vi
        # > sot cau > giu goc > thuat ngu/nhat quan > vang khac >
        # nhan ngan. Bo loc khac giu thu tu trang de doc lien mach.
        if filt == "drug_dose":
            # 1.6.9.4: thuoc/lieu lech nang truoc (don vi de nham dau
            # tien), doan khop xep sau theo trang.
            _rank = {r["seg_key"]: r["rank"] for r in self._drug_rows()}
            self.shown = sorted(shown, key=lambda s: (
                _rank.get(s["seg_key"], 9), int(s.get("page") or 0),
                str(s.get("seg_id") or "")))
        elif filt in ("yellow", "real_yellow", "label_yellow",
                      "focus", "missing_sentence", "number_mismatch",
                      "kept_original", "near_match", "not_fit"):
            bad = UE.inconsistent_terms(self.segments)
            self.shown = UE.priority_order(shown, bad)
        else:
            self.shown = body_first(shown)
        self._display_rows = group_label_rows(self.shown)
        self.tree.delete(*self.tree.get_children())
        status_vi = {"yellow": "Vàng", "kept_original": "Giữ gốc",
                     "near_match": "Gần khớp", "not_fit": "Không vừa",
                     "number_mismatch": "Lệch số", "edited": "Đã sửa",
                     "translated": "Đã dịch", "picture_text": "Chữ hình",
                     "no_translate": "Không cần dịch"}
        _drug_bad = {r["seg_key"] for r in self._drug_rows()
                     if r["mismatch"]}
        for i, (seg, count) in enumerate(self._display_rows):
            preview = " ".join((seg["orig"] or "").split())[:90]
            if count > 1:
                preview += f"  (×{count} chỗ giống hệt)"
            if seg.get("bookmarked"):
                preview = "🔖 " + preview
            if seg.get("hard"):
                preview = "📌 " + preview
            _st = status_vi.get(seg["status"], seg["status"])
            if seg["seg_key"] in _drug_bad:
                # Lech thuoc/lieu = vang soat rieng ke ca khi trang
                # thai goc chua vang (khong doi file xuat, chi danh
                # dau trong danh sach soat).
                _st = "⚠ Thuốc/liều"
                preview = "⚠ " + preview
            self.tree.insert("", "end", iid=str(i),
                             values=(seg["page"], _st, preview))
        stats = UE.reviewed_stats(self.segments)
        n_hard = sum(1 for s in self.segments if s.get("hard"))
        self.count_lbl.configure(
            text=f"{len(self.shown)} đoạn · vàng thân bài "
                 f"{stats['real_yellow']} · nhãn {stats['label_yellow']} "
                 + (f"· ⚠ thuốc/liều lệch {len(_drug_bad)} "
                    if _drug_bad else "")
                 + (f"· 📌 khó {n_hard} " if n_hard else "")
                 + f"· đã soát {stats['percent']}%")
        self._draw_page_strip()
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
                 + (" · đã soát" if seg.get("reviewed") else "")
                 + (" · 📌 đoạn khó" if seg.get("hard") else ""))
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
        self.note_var.set(seg.get("hard_note") or seg.get("note") or "")
        try:
            self.btn_hard.configure(
                text="Bỏ ghim khó" if seg.get("hard")
                else "Đoạn khó")
        except Exception:
            pass
        self._show_crop(seg)
        self._save_session_state()
        self._refresh_glossary_suggestions()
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
            # Goi y tu dien doi theo chu dang go (tre 600ms, khong
            # dung lai nut moi phim).
            if self._gloss_after is not None:
                try:
                    self.after_cancel(self._gloss_after)
                except tk.TclError:
                    pass
            self._gloss_after = self.after(
                600, self._refresh_glossary_suggestions)

    def _update_note(self):
        if not self.current:
            self.note_lbl.configure(text="")
            return
        edited = self.trans_text.get("1.0", "end-1c")
        note = UE.number_mismatch(self.current["orig"], edited)
        # 1.6.9.4: lech thuoc/lieu/duong/tan suat cua chu DANG SUA
        # nhac ngay tai cho (chi nhac, van luu duoc - sua tay thang).
        _row = R1694.analyse_segment(
            {**self.current, "trans": edited})
        if _row and _row["issues"]:
            _drug = "⚠ Thuốc/liều: " + "; ".join(_row["issues"])
            note = (note + " · " + _drug) if note else _drug
        self.note_lbl.configure(
            text=(note + " (chỉ nhắc, vẫn lưu được)") if note else "")

    # -- 1.6.9.4 lane B: thuoc/lieu rieng + goi y tu dien tai cho vang --
    def _drug_rows(self):
        cache = self._drug_cache
        if cache is not None and cache[0] is self.segments:
            return cache[1]
        src, dst = self._opts_src_dst() \
            if hasattr(self, "app") else ("en", "vi")
        if src in ("auto", "", None):
            src = "en"
        rows = R1694.drug_dose_rows(self.segments, src, dst or "vi")
        self._drug_cache = (self.segments, rows)
        return rows

    def drug_dose_dialog(self):
        """Danh sach soat rieng thuoc/lieu: lech vang xep dau, goc/
        dich tung doan, bam dup nhay toi doan trong danh muc."""
        rows = self._drug_rows()
        if not rows:
            return self._list_dialog(
                "Thuốc/liều soát riêng",
                ["Không có đoạn nào chứa tên thuốc, liều/đơn vị, "
                 "đường dùng hay tần suất trong danh mục hiện tại."])
        lines = [R1694.summary_vi(rows)
                 + " — bấm đúp dòng để nhảy tới đoạn sửa."]
        lines += [R1694.row_line(r) for r in rows]

        def pick(idx):
            if 1 <= idx <= len(rows):
                self.filter_var.set("Thuốc/liều (soát riêng)")
                self.refresh_list(keep_key=rows[idx - 1]["seg_key"])
        return self._list_dialog(
            f"Thuốc/liều soát riêng — {len(rows)} đoạn "
            "(lệch xếp trước, bấm đúp để nhảy tới đoạn)",
            lines, on_pick=pick)

    def _refresh_glossary_suggestions(self):
        self._gloss_after = None
        frame = getattr(self, "_gloss_frame", None)
        if frame is None:
            return
        for w in self._gloss_btns.winfo_children():
            w.destroy()
        self._gloss_sugg = []
        if not self.current:
            frame.pack_forget()
            return
        sugg = R1694.glossary_suggestions(
            self.current["orig"],
            self.trans_text.get("1.0", "end-1c"),
            self._glossary_now())
        self._gloss_sugg = sugg
        todo = [s for s in sugg if s["state"] != "present"][:4]
        done = [s for s in sugg if s["state"] == "present"]
        if not todo and not done:
            frame.pack_forget()
            return
        if not frame.winfo_manager():
            frame.pack(fill="x", pady=(4, 0),
                       before=self._gloss_before)
        self._gloss_lbl.configure(text=(
            "Gợi ý từ điển cuốn (bấm để chèn/thay, không tự sửa):"
            if todo else "Từ điển cuốn: đã đúng cách dịch —")
            + ((" đã có: " + ", ".join(
                f"{s['term']} → {s['trans']}" for s in done[:3]))
               if done else ""))
        for s in todo:
            ttk.Button(
                self._gloss_btns,
                text=f"{s['term']} → {s['trans']}",
                command=lambda s=s: self._apply_glossary_suggestion(s),
            ).pack(side="left", padx=(0, 4), pady=(0, 2))

    def _apply_glossary_suggestion(self, sugg):
        """Bam goi y: chen/thay vao chu dang sua, CHUA luu (Ctrl+S
        moi luu; sua tay cua nguoi dung luon thang)."""
        if not self.current:
            return
        text = self.trans_text.get("1.0", "end-1c")
        try:
            cursor = len(self.trans_text.get("1.0", "insert"))
        except tk.TclError:
            cursor = None
        new = R1694.apply_suggestion(
            text, sugg["term"], sugg["trans"], cursor=cursor)
        if new == text:
            self.set_status(
                f"“{sugg['trans']}” đã có trong bản dịch — giữ nguyên "
                "bản sửa của bạn.")
            return
        self._set_text(self.trans_text, new)
        self._dirty = True
        self.trans_text.focus_set()
        self._refresh_glossary_suggestions()
        self._update_note()
        self.set_status(
            f"Đã {'thay chữ gốc còn sót bằng' if sugg['state'] == 'leftover' else 'chèn'} "
            f"“{sugg['trans']}” (từ điển cuốn: {sugg['term']}) — chưa "
            "lưu, Ctrl+S để lưu; bạn sửa tiếp tuỳ ý.")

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
            edited = trans.get("1.0", "end-1c")
            msg = UE.number_mismatch(seg["orig"], edited)
            _row = R1694.analyse_segment({**seg, "trans": edited})
            if _row and _row["issues"]:
                _drug = "⚠ Thuốc/liều: " + "; ".join(_row["issues"])
                msg = (msg + " · " + _drug) if msg else _drug
            note.configure(
                text=(msg + " (chỉ nhắc, vẫn lưu được)") if msg else "")
        trans.bind("<<Modified>>", lambda _e: (
            trans.edit_modified(False), _note()))
        _note()
        # 1.6.9.4: goi y tu dien cuon ngay trong hop sua tren trang,
        # bam moi chen/thay, khong tu sua, chua luu cho den Ctrl+S.
        _sugg = [s for s in R1694.glossary_suggestions(
            seg["orig"], trans.get("1.0", "end-1c"),
            self._glossary_now()) if s["state"] != "present"][:4]
        if _sugg:
            _grow = ttk.Frame(win)
            _grow.pack(fill="x", padx=10, pady=(4, 0))
            ttk.Label(_grow, text="Từ điển cuốn (bấm để chèn/thay):"
                      ).grid(row=0, column=0, columnspan=2, sticky="w")

            def _apply_popup(s):
                text = trans.get("1.0", "end-1c")
                try:
                    cursor = len(trans.get("1.0", "insert"))
                except tk.TclError:
                    cursor = None
                new = R1694.apply_suggestion(
                    text, s["term"], s["trans"], cursor=cursor)
                if new != text:
                    trans.delete("1.0", "end")
                    trans.insert("1.0", new)
                    _note()
                trans.focus_set()
            for _i, s in enumerate(_sugg):
                # 2 nut/hang: 1 hang tran mep phai hop sua o 125%
                # (doc mat gate PC: nut thu hai bi cat chu).
                ttk.Button(
                    _grow, text=f"{s['term']} → {s['trans']}",
                    command=lambda s=s: _apply_popup(s)).grid(
                        row=1 + _i // 2, column=_i % 2, sticky="w",
                        padx=(0, 4), pady=(2, 0))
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
        if self.store.page_locked(self.book_id, seg.get("page")):
            self.set_status(
                "Chương chứa trang này đã khoá soát xong — mở khoá ở "
                "“Soát chương” trước khi sửa tiếp.")
            return None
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
        self._record_session([edit_id])
        self._session_actions += 1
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
        yellows = UE.priority_order(
            [s for s in self.segments
             if s["status"] in YELLOW_STATUSES],
            UE.inconsistent_terms(self.segments))
        if not yellows:
            self.set_status("Không còn chỗ vàng nào.")
            return
        cur = self.current["seg_key"] if self.current else None
        nxt = yellows[0]
        if cur:
            keys = [s["seg_key"] for s in yellows]
            pos = keys.index(cur) if cur in keys else -1
            nxt = yellows[pos + 1] if 0 <= pos + 1 < len(yellows) \
                else yellows[0]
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
        yellows = UE.priority_order(
            [s for s in self.segments
             if s["status"] in YELLOW_STATUSES],
            UE.inconsistent_terms(self.segments))
        if not yellows:
            self.set_status("Không còn chỗ vàng nào.")
            return
        cur = self.current["seg_key"] if self.current else None
        keys = [s["seg_key"] for s in yellows]
        pos = keys.index(cur) if cur in keys else 0
        nxt = yellows[pos - 1] if pos > 0 else yellows[-1]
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
            self._session_actions += 1
            self._reload_segments()
        self.next_yellow()
        stats = UE.reviewed_stats(self.segments)
        self.set_status(f"Đã soát {stats['reviewed']}/{stats['total']} "
                        f"({stats['percent']}%) — chỗ vàng tiếp theo.")

    def _save_note_if_changed(self):
        """Roi o ghi chu: tu luu neu chu khac ban da luu (thay nut
        'Luu chu' da bo - don giao dien 1.6.9.4)."""
        if not self.current:
            return
        saved = (self.current.get("hard_note")
                 or self.current.get("note") or "").strip()
        if self.note_var.get().strip() != saved:
            self.save_note()

    def save_note(self):
        if not self.current:
            return
        note = self.note_var.get().strip()
        self.store.set_note(self.book_id, self.current["seg_key"], note)
        if self.current.get("hard"):
            self.store.set_hard(
                self.book_id,
                self.current.get("hard_seg_key")
                or self.current["seg_key"],
                self.current["page"], self.current["orig"], note,
                on=True)
        self._reload_segments()
        self.set_status("Đã lưu ghi chú cá nhân cho đoạn (xuất riêng, "
                        "không vào file dịch).")

    def toggle_hard(self):
        """Ghim/bo ghim doan kho kem ghi chu dang go o o Ghi chu.
        Danh sach rieng: bo loc 'Đoạn khó' + menu Danh sách ▾."""
        if not self.current:
            return
        seg = self.current
        note = self.note_var.get().strip()
        if seg.get("hard"):
            self.store.set_hard(
                self.book_id, seg.get("hard_seg_key") or seg["seg_key"],
                seg["page"], seg["orig"], "", on=False)
            msg = "Đã bỏ ghim đoạn khó."
        else:
            self.store.set_hard(self.book_id, seg["seg_key"],
                                seg["page"], seg["orig"], note, on=True)
            if note:
                self.store.set_note(self.book_id, seg["seg_key"], note)
            msg = ("Đã ghim đoạn khó — xem ở bộ lọc “Đoạn khó” hoặc "
                   "menu Danh sách ▾ → Đoạn khó.")
        self._reload_segments()
        self.set_status(msg)
        self.refresh_list(keep_key=seg["seg_key"])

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
        self._record_session(ids)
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
        # 1.6.9.4: dong dai (goc/dich thuoc-lieu) cuon ngang duoc,
        # khong bi cat mat phan dich o mep phai (doc mat gate PC).
        # Luoi co dinh hang cuon/nut: pack expand ep mat thanh cuon.
        _xsb = ttk.Scrollbar(win, orient="horizontal",
                             command=lb.xview)
        lb.configure(xscrollcommand=_xsb.set)
        win.rowconfigure(0, weight=1)
        win.columnconfigure(0, weight=1)
        lb.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 0))
        _xsb.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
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
                       command=pick).grid(row=2, column=0,
                                          pady=(0, 8))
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
        """Nhat quan thuat ngu toan cuon: cung thuat ngu goc dich
        nhieu cach (dem + trang, ca trong doan dai), chon cach dung,
        xem truoc so doan se doi, ap ca lo + hoan tac ca lo, 0 Google.
        Doan sua tay khong bi ghi de; doan chua ro cach dich khong tu
        sua (khong doan)."""
        issues = UE.term_consistency_issues(
            self.segments, glossary=self._glossary_now())
        seg_issues = [i for i in UE.consistency_issues(self.segments)
                      if len(i["orig"].split()) > 5]
        if not issues and not seg_issues:
            messagebox.showinfo(
                "Kiểm nhất quán",
                "Không có thuật ngữ/đoạn gốc nào bị dịch thành nhiều "
                "cách khác nhau.", parent=self)
            return
        lines, flat = [], []
        for issue in issues[:60]:
            lines.append(
                f"Thuật ngữ: {issue['term']} — {issue['total_segments']} "
                f"đoạn chứa"
                + (f", {issue['missing']} đoạn chưa rõ cách dịch "
                   f"(trang {', '.join(map(str, issue['missing_pages'][:6]))})"
                   if issue["missing"] else ""))
            flat.append(None)
            for v in issue["variants"]:
                pages = sorted(set(v["pages"]) | set(v["context_pages"]))
                lines.append(
                    f"    → {v['trans'][:90]}  ({v['total']} chỗ: "
                    f"{v['count']} đứng riêng + {v['in_context']} trong "
                    f"đoạn dài, trang {', '.join(map(str, pages[:6]))})")
                flat.append(("term", issue, v["trans"]))
        for issue in seg_issues[:20]:
            lines.append(f"Đoạn gốc: {issue['orig'][:100]}")
            flat.append(None)
            for v in issue["variants"]:
                lines.append(f"    → {v['trans'][:90]}  ({v['count']} "
                             f"chỗ, trang "
                             f"{', '.join(map(str, v['pages'][:6]))})")
                flat.append(("segment", issue, v["trans"]))

        def pick(idx):
            if idx >= len(flat) or not flat[idx]:
                return
            kind, issue, chosen = flat[idx]
            src, dst = self._opts_src_dst()
            if kind == "segment":
                n_same = sum(1 for s in self.segments
                             if s["orig"] == issue["orig"]
                             and s["trans"] != chosen
                             and not s.get("edited"))
                if not messagebox.askyesno(
                        "Kiểm nhất quán",
                        f"Chốt “{chosen[:80]}” cho mọi chỗ giống hệt "
                        f"({n_same} chỗ chưa sửa tay sẽ đổi, 0 lượt "
                        "Google)?", parent=self):
                    return
                edit_id = UE.consistency_resolve(
                    self.store, self.book_id, self.segments,
                    issue["orig"], chosen, src=src, dst=dst)
                self._record_session([edit_id])
                self._reload_segments()
                self.refresh_list()
                self.set_status("Đã chốt một bản dịch cho mọi chỗ "
                                "giống hệt.")
                return
            variants = [v["trans"] for v in issue["variants"]]
            prev = UE.consistency_preview(
                self.segments, issue["term"], chosen, variants)
            if not messagebox.askyesno(
                    "Kiểm nhất quán thuật ngữ",
                    f"Chốt “{issue['term']}” → “{chosen}” toàn sách?\n\n"
                    f"Sẽ đổi {prev['affected']} đoạn (trang "
                    f"{', '.join(map(str, prev['pages'][:10]))}), "
                    f"bỏ qua {prev['skipped_edited']} đoạn đã sửa tay, "
                    f"{prev['missing']} đoạn chưa rõ cách dịch giữ "
                    "nguyên để bạn soát tay. 0 lượt Google, hoàn tác "
                    "cả lô được.", parent=self):
                return
            self.store.backup_rotate()
            rep = UE.consistency_apply(
                self.store, self.book_id, self.segments,
                issue["term"], chosen, variants, src=src, dst=dst)
            self._record_session(rep["edit_ids"])
            self._reload_segments()
            self.refresh_list()
            self._offer_undo_batch(
                "Đã chốt thuật ngữ",
                f"Đã chốt “{issue['term']}” → “{chosen}”: đổi "
                f"{rep['occurrences']} chỗ trong {rep['segments']} "
                f"đoạn (0 lượt Google); {rep['missing']} đoạn chưa rõ "
                "giữ nguyên để soát tay.",
                rep["edit_ids"])
        self._list_dialog(
            f"Kiểm nhất quán — {len(issues)} thuật ngữ + "
            f"{len(seg_issues)} đoạn gốc dịch nhiều cách "
            "(bấm đúp cách muốn chốt)", lines, on_pick=pick)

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

    def figure_labels_dialog(self):
        """1.6.9.0 (4): nhan hinh con thieu (giu goc + vang) kem
        trang/khung; bam dup dong co trang -> nhay xem truoc trang do
        de bam dung cho vang sua tay."""
        from . import core1690_b as _c1690

        reps = _c1690.figure_reports()
        missing = _c1690.missing_figure_labels()
        rows = []  # (trang hoac None, dong chu)
        for rep in reps:
            rows.append((rep.get("page"), rep.get("summary_vi") or ""))
        for it in missing:
            pg = it.get("page")
            bb = it.get("bbox") or [0, 0, 0, 0]
            rows.append((pg,
                         f"THIẾU nhãn: “{it.get('text') or ''}”"
                         + (f" ở trang {pg}" if pg else "")
                         + f" (khung {bb[0]:.0f},{bb[1]:.0f}–"
                           f"{bb[2]:.0f},{bb[3]:.0f} trên hình) — "
                         + str(it.get("reason_vi") or "")))
        if not rows:
            rows = [(None, "Chưa có hình nào được kiểm nhãn trong phiên "
                           "này. Nhãn chưa dịch được sẽ hiện ở đây "
                           "(giữ gốc + tô vàng).")]

        def pick(idx):
            if idx < len(rows) and rows[idx][0]:
                self.preview_goto(int(rows[idx][0]))
                self.set_status(
                    f"Đã nhảy tới trang {rows[idx][0]} — bấm chỗ vàng "
                    "trên hình để sửa nhãn.")
        total = sum(int(r.get("total") or 0) for r in reps)
        done = sum(int(r.get("translated") or 0) for r in reps)
        return self._list_dialog(
            f"Nhãn hình còn thiếu — đã dịch {done}/{total}, "
            f"còn {len(missing)} (bấm đúp để nhảy tới trang)",
            [line for _pg, line in rows],
            on_pick=pick if any(pg for pg, _l in rows) else None)

    def core1691_dialog(self):
        """1.6.9.1 + 1.6.9.4 + 1.6.9.5 (cung mot muc menu, khong
        them dieu khien): bang dung o / cong thuc-Hy Lap-chi so /
        chu thich+so hinh + chu Anh sot / phu dinh-dieu kien-pham
        vi / ngoac-don vi + cau truc sach (loai trang, bang/chu
        thich/hop noi trang, dich link/muc luc PDF sau xuat).
        Bam dup dong -> nhay doan/trang sua."""
        from .core1691_a import summary_vi as _sum1691
        from .core1694_a import summary_vi as _sum1694
        from .core1695_b import summary_vi as _sum1695b

        issues1691 = ER.core1691_issues(self.segments)
        issues1694 = ER.core1694_issues(self.segments)
        issues1695 = ER.core1695_issues(self.segments)
        issues = issues1691 + issues1694 + issues1695
        types = ER.page_type_report(self.segments)
        links = ER.check_export_links(self.src_path, self.prev_out)
        link_issues = links.get("issues") or []
        rows = []  # (dong chu, seg_key, trang)
        rows.append((_sum1691(issues1691), "", None))
        rows.append((_sum1694(issues1694), "", None))
        rows.append((_sum1695b(issues1695), "", None))
        if types.get("summary_vi"):
            rows.append((types["summary_vi"], "", None))
        for r in types.get("rows") or []:
            if r.get("type") != "body":
                rows.append((
                    f"Trang {r['page']} · {r['type_vi']} — "
                    f"{r['action_vi']} ({r['reason_vi']})",
                    "", r["page"]))
        if links.get("summary_vi"):
            rows.append((links["summary_vi"], "", None))
        for it in issues:
            rows.append((
                f"Trang {it.get('page') or '?'} · "
                + str(it.get("reason_vi") or it.get("kind") or "")
                + (f" — {it['detail']}" if it.get("detail") else ""),
                it.get("seg_key") or "", it.get("page")))
        for it in link_issues:
            rows.append((
                f"Trang {it.get('from_page') or '?'} · "
                + str(it.get("reason_vi") or it.get("kind") or ""),
                "", it.get("from_page")))
        if not issues and not link_issues:
            rows.append((
                "Không phát hiện lỗi bảng đúng ô, công thức/ký hiệu "
                "Hy Lạp/chỉ số, chú thích và số hình, chữ Anh sót, "
                "lệch phủ định/điều kiện/phạm vi, lệch ngoặc/đơn vị, "
                "bảng/chú thích/hộp nối trang, hay đích link/mục lục "
                "hỏng trong danh mục hiện tại.", "", None))

        def pick(idx):
            if 0 <= idx < len(rows):
                _line, key, page = rows[idx]
                if key:
                    self.filter_var.set("Tất cả đoạn")
                    self.refresh_list(keep_key=key)
                elif page:
                    self.preview_goto(int(page))
        return self._list_dialog(
            f"Bảng/công thức/cấu trúc/Anh sót/phủ định/link — "
            f"{len(issues) + len(link_issues)} chỗ cần soát "
            f"(bấm đúp để nhảy tới đoạn/trang)",
            [line for line, _k, _p in rows], on_pick=pick)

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

    # -- thanh trang thai trang / nhay trang -------------------------------
    def _draw_page_strip(self):
        if not hasattr(self, "page_strip"):
            return
        try:
            total = self._preview_total or (
                max((int(s["page"]) for s in self.segments), default=0))
            rows = ER.page_status(
                self.segments, total_pages=total or None,
                done_pages=set(self.partial_pages)
                if self.partial_pages else None)
            self._strip_pages = rows
            cv = self.page_strip
            cv.delete("all")
            cell = 6
            self._strip_cell = cell
            colors = {"done": "#3d9970", "yellow": "#e8b400",
                      "todo": "#b9bec6", "empty": "#e3e6ea"}
            for i, r in enumerate(rows):
                x0 = i * cell
                outline = "#d40000" if r["page"] == self._preview_page else ""
                cv.create_rectangle(
                    x0, 1, x0 + cell - 1, 15,
                    fill=colors.get(r["state"], "#b9bec6"),
                    outline=outline, width=1 if outline else 0)
            cv.configure(scrollregion=(0, 0, max(1, len(rows) * cell), 16))
            n_done = sum(1 for r in rows if r["state"] == "done")
            n_yel = sum(1 for r in rows if r["state"] == "yellow")
            n_todo = sum(1 for r in rows if r["state"] == "todo")
            self.strip_lbl.configure(
                text=f"đã dịch {n_done} · còn vàng {n_yel} · "
                     f"chưa dịch {n_todo} trang")
        except tk.TclError:
            pass

    def _page_strip_click(self, event):
        x = self.page_strip.canvasx(event.x)
        idx = int(x // max(1, self._strip_cell))
        if 0 <= idx < len(self._strip_pages):
            self.goto_page(self._strip_pages[idx]["page"])

    def goto_page(self, page):
        """Nhay toi trang: xem truoc dung trang + chon doan vang dau
        tien cua trang (khong co vang thi doan dau trang)."""
        page = int(page)
        segs = [s for s in self.segments if int(s["page"]) == page]
        target = next((s for s in segs
                       if s.get("status") in YELLOW_STATUSES),
                      segs[0] if segs else None)
        if target is not None:
            self.filter_var.set("Tất cả đoạn")
            self.page_from_var.set(str(page))
            self.page_to_var.set(str(page))
            self.refresh_list(keep_key=target["seg_key"])
        if self._preview_pdf:
            self.preview_goto(page, seg=target)
        self.set_status(f"Trang {page}" + (
            f": {sum(1 for s in segs if s.get('status') in YELLOW_STATUSES)}"
            " chỗ vàng." if segs else ": chưa có đoạn trong danh mục "
            "(chưa dịch hoặc đang dựng nền)."))

    def goto_segment(self, seg_key):
        seg = next((s for s in self.segments
                    if s["seg_key"] == seg_key), None)
        if seg is None:
            return False
        self.filter_var.set("Tất cả đoạn")
        self.page_from_var.set("")
        self.page_to_var.set("")
        self.refresh_list(keep_key=seg_key)
        if self._preview_pdf:
            self.preview_goto(int(seg["page"]), seg=seg)
        return True

    # -- soát mot tay --------------------------------------------------------
    def _one_hand_key(self, event):
        focus = self.focus_get()
        if isinstance(focus, (tk.Text, tk.Entry, ttk.Entry,
                              ttk.Combobox)):
            return None  # dang go chu: phim thuoc ve o chu
        if event.keysym == "j":
            self.next_yellow()
        elif event.keysym == "k":
            self.prev_yellow()
        elif event.keysym == "l":
            self.reviewed_and_next()
        return "break"

    def save_and_next(self):
        if self.current:
            self.save_current()
        self.next_yellow()

    # -- khong can dich ------------------------------------------------------
    def toggle_no_translate(self):
        if not self.current:
            return
        seg = self.current
        if seg.get("status") == "no_translate" or \
                self.store.is_no_translate(self.book_id, seg["orig"]):
            self.store.unmark_no_translate(self.book_id, seg["orig"])
            msg = "Đã bỏ đánh dấu không cần dịch — đoạn trở lại bình thường."
        else:
            self.store.mark_no_translate(self.book_id, seg["orig"])
            n = sum(1 for s in self.segments if s["orig"] == seg["orig"])
            msg = (f"Đã đánh dấu không cần dịch, áp cho {n} chỗ giống "
                   "hệt toàn sách: giữ nguyên, không tô vàng, không "
                   "gửi Google.")
        self._reload_segments()
        self.set_status(msg)
        self.refresh_list(keep_key=seg["seg_key"])

    # -- gop / tach / dao khoi ----------------------------------------------
    def _next_shown_seg(self):
        if not self.current:
            return None
        keys = [r[0]["seg_key"] for r in self._display_rows]
        if self.current["seg_key"] in keys:
            i = keys.index(self.current["seg_key"])
            if i + 1 < len(self._display_rows):
                return self._display_rows[i + 1][0]
        page_segs = [s for s in self.segments
                     if int(s["page"]) == int(self.current["page"])]
        for i, s in enumerate(page_segs):
            if s["seg_key"] == self.current["seg_key"] and \
                    i + 1 < len(page_segs):
                return page_segs[i + 1]
        return None

    def merge_with_next(self):
        nxt = self._next_shown_seg()
        if not self.current or nxt is None:
            self.set_status("Không có đoạn sau trên cùng trang để gộp.")
            return
        if not messagebox.askyesno(
                "Gộp đoạn",
                "Gộp đoạn đang chọn với đoạn ngay sau thành một đoạn?\n"
                "Bản dịch gộp nối hai bản dịch hiện có; hoàn tác được "
                "bằng “Hoàn tác gộp/tách”.", parent=self):
            return
        try:
            self.store.merge_segments(
                self.book_id,
                [self.current["seg_key"], nxt["seg_key"]])
        except ValueError as e:
            self.set_status(str(e))
            return
        keep = self.current["seg_key"]
        self._reload_segments()
        self.set_status("Đã gộp hai đoạn — xuất lại ra đúng bản gộp, "
                        "không gửi Google.")
        self.refresh_list(keep_key=keep)

    def split_dialog(self):
        if not self.current:
            return
        seg = self.current
        win = tk.Toplevel(self)
        win.title(f"Tách đoạn — trang {seg['page']}")
        win.transient(self)
        win.geometry("640x560")
        ttk.Label(win, wraplength=610, justify="left",
                  text="Chia bản gốc và bản dịch thành 2 phần. Xuất "
                       "lại đặt hai phần vào đúng khung đoạn; hoàn "
                       "tác được.").pack(fill="x", padx=10, pady=(10, 4))
        boxes = []
        orig_words = seg["orig"].split()
        trans_words = str(seg["trans"] or "").split()
        for label, words in (("Phần 1", orig_words), ("Phần 2", orig_words)):
            ttk.Label(win, text=f"Bản gốc {label.lower()}:").pack(
                anchor="w", padx=10)
            box = tk.Text(win, height=4, wrap="word")
            half = len(words) // 2
            box.insert("1.0", " ".join(
                words[:half] if label == "Phần 1" else words[half:]))
            box.pack(fill="both", expand=True, padx=10)
            boxes.append(box)
        tboxes = []
        for label in ("Phần 1", "Phần 2"):
            ttk.Label(win, text=f"Bản dịch {label.lower()}:").pack(
                anchor="w", padx=10, pady=(6, 0))
            box = tk.Text(win, height=4, wrap="word")
            half = len(trans_words) // 2
            box.insert("1.0", " ".join(
                trans_words[:half] if label == "Phần 1"
                else trans_words[half:]))
            box.pack(fill="both", expand=True, padx=10)
            tboxes.append(box)

        def do_split():
            parts = [(boxes[i].get("1.0", "end-1c").strip(),
                      tboxes[i].get("1.0", "end-1c").strip())
                     for i in range(2)]
            try:
                self.store.split_segment(self.book_id, seg["seg_key"],
                                         parts)
            except ValueError as e:
                self.set_status(str(e))
                return
            win.destroy()
            self._reload_segments()
            self.set_status("Đã tách đoạn thành 2 phần — xuất lại "
                            "đúng thứ tự, không gửi Google.")
            self.refresh_list(keep_key=seg["seg_key"])

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=10, pady=10)
        ttk.Button(bar, text="Tách đoạn", command=do_split).pack(
            side="left")
        ttk.Button(bar, text="Huỷ", command=win.destroy).pack(
            side="left", padx=(6, 0))

    def reorder_with_next(self):
        nxt = self._next_shown_seg()
        if not self.current or nxt is None:
            self.set_status("Không có khối sau trên cùng trang để đảo.")
            return
        try:
            self.store.reorder_segments(
                self.book_id, self.current["seg_key"], nxt["seg_key"])
        except ValueError as e:
            self.set_status(str(e))
            return
        keep = self.current["seg_key"]
        self._reload_segments()
        self.set_status("Đã đảo thứ tự hai khối — bản dịch đổi chỗ "
                        "theo, xuất lại đúng thứ tự mới.")
        self.refresh_list(keep_key=keep)

    def undo_segment_op(self):
        if self.store.undo_segment_op(self.book_id):
            self._reload_segments()
            self.set_status("Đã hoàn tác thao tác gộp/tách/đảo gần nhất.")
            self.refresh_list()
        else:
            self.set_status("Chưa có thao tác gộp/tách/đảo nào để "
                            "hoàn tác.")

    # -- trang can soát truoc / chuong / nhan --------------------------------
    def review_first_dialog(self):
        import time as _t
        eta = UE.review_eta(
            self.segments, self._session_actions,
            _t.time() - self._session_started)
        chapters, _total = self._chapters()
        prio = [c for c in UE.chapter_priority(self.segments, chapters)
                if c["score"] > 0]
        head = []
        if eta["remaining"] == 0:
            head.append("Không còn chỗ vàng chưa soát.")
        elif eta["eta_minutes"] is not None:
            head.append(
                f"Còn {eta['remaining']} chỗ vàng chưa soát · tốc độ "
                f"phiên này {eta['per_hour']} đoạn/giờ "
                f"({eta['actions']} đoạn trong "
                f"{eta['elapsed_sec'] // 60} phút) · ước lượng còn "
                f"~{eta['eta_minutes']} phút "
                f"(khoảng {eta['eta_low']}–{eta['eta_high']} phút).")
        else:
            head.append(
                f"Còn {eta['remaining']} chỗ vàng chưa soát · chưa đủ "
                f"dữ liệu tốc độ phiên này ({eta['actions']} đoạn đã "
                "soát/sửa) để ước lượng thời gian — soát từ 3 đoạn "
                "trở lên rồi mở lại hộp này.")
        if prio:
            head.append("Chương nên soát trước (nhiều vàng/lệch số/"
                        "sót câu trước):")
            for c in prio[:8]:
                head.append(
                    f"  {c['title']} (trang {c['page_from']}–"
                    f"{c['page_to']}): {c['yellow']} vàng · "
                    f"{c['num_mismatch']} lệch số · {c['missing']} "
                    f"nghi thiếu câu · {c['english']} còn gốc")
            head.append("")
        rows = ER.review_first_pages(
            self.segments, done_pages=set(self.partial_pages)
            if self.partial_pages else None,
            ocr_pages=getattr(self.app, "_ocr_pages", None))
        lines = list(head)
        for r in rows:
            parts = []
            if r["real_yellow"]:
                parts.append(f"{r['real_yellow']} vàng thân bài")
            if r["english"]:
                parts.append(f"{r['english']} còn nguyên gốc")
            if r["num_mismatch"]:
                parts.append(f"{r['num_mismatch']} lệch số")
            if r["missing"]:
                parts.append(f"{r['missing']} nghi thiếu câu")
            if r["label_yellow"]:
                parts.append(f"{r['label_yellow']} nhãn vàng")
            lines.append(f"Trang {r['page']}: " + " · ".join(parts))
        if not lines:
            lines = ["Không còn trang nào cần soát trước."]

        def pick(idx):
            idx -= len(head)
            if 0 <= idx < len(rows):
                self.goto_page(rows[idx]["page"])
        self._list_dialog(
            "Soát trước + thời gian còn lại (bấm trang để sửa)",
            lines, on_pick=pick)

    def chapters_dialog(self):
        chapters, total = self._chapters()
        locks = self.store.chapter_locks(self.book_id)
        stats = ER.chapter_stats(self.segments, chapters,
                                 locked={k: True for k in locks})
        win = tk.Toplevel(self)
        win.title("Soát chương")
        win.transient(self)
        win.geometry("820x480")
        lb = tk.Listbox(win, width=110, height=20)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for c in stats:
            lb.insert("end",
                      f"{'🔒 ' if c['locked'] else ''}{c['title']} — "
                      f"trang {c['page_from']}–{c['page_to']} · "
                      f"đã soát {c['reviewed']}/{c['total']} "
                      f"({c['percent']}%) · còn {c['yellow']} vàng"
                      + (" · đã soát xong" if c["finished"] else ""))

        def pick(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            c = stats[sel[0]]
            win.destroy()
            self.goto_chapter((c["title"], c["page_from"],
                               c["page_to"]))

        def toggle_lock():
            sel = lb.curselection()
            if not sel:
                return
            c = stats[sel[0]]
            self.store.set_chapter_lock(
                self.book_id, c["title"], c["page_from"], c["page_to"],
                locked=not c["locked"])
            self.set_status(
                ("Đã mở khoá chương " if c["locked"] else
                 "Đã khoá chương soát xong ") + c["title"]
                + (" — sửa lại được." if c["locked"] else
                   " — bản sửa trong chương được bảo vệ, không sửa "
                   "nhầm được."))
            win.destroy()
            self.chapters_dialog()

        lb.bind("<Double-Button-1>", pick)
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="Soát chương đã chọn",
                   command=pick).pack(side="left")
        ttk.Button(bar, text="Khoá / mở khoá chương",
                   command=toggle_lock).pack(side="left", padx=(6, 0))

    def label_groups_dialog(self):
        groups = [g for g in ER.label_groups(self.segments)
                  if g["count"] > 1 or g["yellow"]]
        lines = [f"{g['orig']} — {g['count']} chỗ (trang "
                 f"{', '.join(map(str, g['pages'][:8]))}) · "
                 f"{g['yellow']} vàng · hiện: {g['trans']}"
                 for g in groups] or ["Không có nhãn ngắn lặp lại."]

        def pick(idx):
            if idx < len(groups) and groups[idx]["seg_keys"]:
                self.goto_segment(groups[idx]["seg_keys"][0])
                self.set_status(
                    "Sửa nhãn này rồi lưu “Mọi chỗ giống hệt” để áp "
                    f"cho cả {groups[idx]['count']} chỗ.")
        self._list_dialog("Nhãn ngắn giống nhau — soát một lần, áp mọi chỗ",
                          lines, on_pick=pick)

    # -- goi y thuat ngu / nhat quan / doan kho (1.6.8.9 lane A) ----------
    def _glossary_now(self):
        try:
            return dict(self.app._current_options().get("glossary")
                        or {})
        except Exception:
            return {}

    def _opts_src_dst(self):
        opts = self.app._current_options()
        return (opts.get("src_lang", "auto"),
                opts.get("dst_lang", "vi"))

    def _offer_undo_batch(self, title, msg, edit_ids, extra=""):
        if edit_ids and messagebox.askyesno(
                title, msg + " Hoàn tác toàn bộ lô này?" + extra,
                parent=self):
            undone = UE.bulk_replace_undo(self.store, edit_ids)
            self._reload_segments()
            self.refresh_list()
            self.set_status(f"Đã hoàn tác {undone} đoạn của lô vừa rồi "
                            "(lịch sử vẫn giữ).")
            return True
        self.set_status(msg)
        return False

    def learned_dialog(self):
        threshold = int(self.store.editor_state(
            self.book_id, "learn_threshold", 2) or 2)
        sugg = UE.learned_term_suggestions(
            self.store, self.book_id, self.segments,
            glossary=self._glossary_now(), threshold=threshold)
        win = tk.Toplevel(self)
        win.title("Gợi ý thuật ngữ từ sửa tay")
        win.geometry("920x520")
        win.transient(self)
        ttk.Label(
            win, wraplength=880, justify="left",
            text=(f"Thuật ngữ/cụm bạn đã sửa tay giống nhau từ "
                  f"{threshold} lần trở lên. Duyệt một lần: thêm vào "
                  "từ điển cuốn (đoạn dịch sau này tự áp, đoạn đã sửa "
                  "không gửi Google) và áp cho các đoạn chưa sửa tay "
                  "theo số xem trước. Không ghi đè bản sửa tay.")).pack(
                      anchor="w", padx=8, pady=(8, 4))
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8)
        ttk.Label(bar, text="Ngưỡng số lần sửa:").pack(side="left")
        thr_var = tk.StringVar(value=str(threshold))
        thr = ttk.Combobox(bar, textvariable=thr_var, state="readonly",
                           width=5, values=["2", "3", "4", "5"])
        thr.pack(side="left", padx=(4, 0))

        def _thr_changed(_e=None):
            self.store.set_editor_state(
                self.book_id, "learn_threshold", int(thr_var.get()))
            win.destroy()
            self.learned_dialog()
        thr.bind("<<ComboboxSelected>>", _thr_changed)
        lb = tk.Listbox(win, width=125, height=16)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for s in sugg:
            lb.insert(
                "end",
                f"“{s['term'] or '(chưa rõ thuật ngữ gốc)'}” → "
                f"“{s['trans']}” · sửa tay {s['times']} lần "
                f"(trang {', '.join(map(str, s['pages'][:6]))})"
                + (f" · cụm cũ: {', '.join(s['old_phrases'][:3])}"
                   if s["old_phrases"] else "")
                + f" · sẽ áp {s['preview']} đoạn"
                + (f" (trang {', '.join(map(str, s['preview_pages'][:6]))})"
                   if s["preview_pages"] else "")
                + (f" · đã đúng {s['already_ok']}" if s["already_ok"]
                   else "")
                + (f" · bỏ qua {s['skipped_edited']} đoạn đã sửa tay"
                   if s["skipped_edited"] else ""))
        if not sugg:
            lb.insert("end", "Chưa có thuật ngữ nào được sửa tay lặp "
                             "lại đủ ngưỡng. Sửa tay như thường, app "
                             "sẽ gợi ý khi đủ số lần.")
        ttk.Label(win, text="Thuật ngữ gốc (sửa lại được trước khi duyệt):"
                  ).pack(anchor="w", padx=8)
        term_var = tk.StringVar()
        ttk.Entry(win, textvariable=term_var, width=60).pack(
            anchor="w", padx=8, pady=(2, 4))

        def _on_pick(_e=None):
            sel = lb.curselection()
            if sel and sel[0] < len(sugg):
                term_var.set(sugg[sel[0]]["term"])
        lb.bind("<<ListboxSelect>>", _on_pick)
        if sugg:
            lb.selection_set(0)
            _on_pick()

        def approve():
            sel = lb.curselection()
            if not sel or sel[0] >= len(sugg):
                return
            s = sugg[sel[0]]
            term = term_var.get().strip()
            if not term:
                messagebox.showinfo(
                    "Gợi ý thuật ngữ",
                    "Hãy điền thuật ngữ gốc trước khi duyệt (để vào "
                    "từ điển cuốn và áp cho đoạn dịch sau này).",
                    parent=win)
                return
            src, dst = self._opts_src_dst()
            self.app.add_book_glossary_term(self.src_path, term,
                                            s["trans"])
            rep = UE.apply_learned_term(
                self.store, self.book_id, self.segments, term,
                s["trans"], s["old_phrases"], src=src, dst=dst)
            self._record_session(rep["edit_ids"])
            self._reload_segments()
            self.refresh_list()
            win.destroy()
            self._offer_undo_batch(
                "Đã duyệt thuật ngữ",
                f"Đã thêm “{term}” → “{s['trans']}” vào từ điển cuốn "
                f"và áp {rep['occurrences']} chỗ trong "
                f"{rep['segments']} đoạn chưa sửa tay (0 lượt Google)"
                + (f"; bỏ qua {rep['skipped_edited']} đoạn đã sửa tay"
                   if rep["skipped_edited"] else "")
                + (f"; {rep['skipped_locked']} đoạn thuộc chương khoá"
                   if rep["skipped_locked"] else "") + ".",
                rep["edit_ids"],
                extra=" (Thuật ngữ vẫn ở trong từ điển cuốn.)")

        def dismiss():
            sel = lb.curselection()
            if not sel or sel[0] >= len(sugg):
                return
            s = sugg[sel[0]]
            self.store.set_learned_decision(
                self.book_id, term_var.get().strip() or s["term"],
                s["trans"], "dismissed",
                old_phrase="; ".join(s["old_phrases"]))
            win.destroy()
            self.set_status("Đã bỏ qua gợi ý này — không gợi ý lại "
                            "cùng thuật ngữ.")
            self.learned_dialog()

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btns, text="Duyệt + áp theo xem trước",
                   command=approve).pack(side="left")
        ttk.Button(btns, text="Bỏ qua gợi ý này",
                   command=dismiss).pack(side="left", padx=(6, 0))
        ttk.Button(btns, text="Đóng",
                   command=win.destroy).pack(side="right")

    def hard_dialog(self):
        rows = self.store.hard_list(self.book_id, self.segments)
        lines = []
        for s in rows:
            lines.append(
                f"📌 Trang {s['page']}"
                + (f" · {s['hard_note']}" if s.get("hard_note") else "")
                + " · " + (" ".join(str(s.get("orig") or "").split())[:80]
                           or "(đoạn không còn trong danh mục)"))

        def pick(idx):
            if idx < len(rows) and not rows[idx].get("orphan"):
                self.filter_var.set("Đoạn khó")
                self.page_from_var.set("")
                self.page_to_var.set("")
                self.refresh_list(keep_key=rows[idx]["seg_key"])
        win = self._list_dialog(
            f"Đoạn khó ({len(rows)} đoạn — bấm đúp để nhảy tới sửa)",
            lines or ["Chưa ghim đoạn khó nào. Chọn đoạn, gõ ghi chú "
                      "rồi bấm 📌 Đoạn khó."],
            on_pick=pick if rows else None)
        bar = ttk.Frame(win)
        bar.pack(pady=(0, 8))

        def export(fmt, ext, types):
            path = filedialog.asksaveasfilename(
                parent=win, defaultextension=ext, filetypes=types,
                initialfile=f"danh-sach-doan-kho{ext}")
            if path:
                n = UE.export_hard_list(self.store, self.book_id,
                                        self.segments, path, fmt)
                self.set_status(f"Đã xuất danh sách {n} đoạn khó: {path}")
        ttk.Button(bar, text="Xuất danh sách đoạn khó (txt)",
                   command=lambda: export(
                       "txt", ".txt", [("Văn bản", "*.txt")])).pack(
                           side="left")
        ttk.Button(bar, text="Xuất CSV",
                   command=lambda: export(
                       "csv", ".csv", [("CSV", "*.csv")])).pack(
                           side="left", padx=(6, 0))
        ttk.Button(bar, text="Lọc Đoạn khó",
                   command=lambda: (win.destroy(),
                                    self.filter_var.set("Đoạn khó"),
                                    self.refresh_list())).pack(
                                        side="left", padx=(6, 0))

    # -- nhay trang in / chuong ---------------------------------------------
    def _chapters(self):
        total = self._preview_total or max(
            (int(s["page"]) for s in self.segments), default=1)
        toc = []
        try:
            import fitz
            with fitz.open(self.src_path) as doc:
                toc = doc.get_toc()
                total = len(doc)
        except Exception:
            pass
        return ER.chapters_from_toc(toc, total), total

    def goto_chapter(self, chapter):
        _title, a, b = chapter
        self.page_from_var.set(str(a))
        self.page_to_var.set(str(b))
        self.filter_var.set("Chỗ vàng")
        in_ch = [s for s in self.segments if a <= int(s["page"]) <= b]
        target = next((s for s in UE.priority_order(
            in_ch, UE.inconsistent_terms(self.segments))
            if s.get("status") in YELLOW_STATUSES),
            in_ch[0] if in_ch else None)
        self.refresh_list(keep_key=target["seg_key"] if target else None)
        if self._preview_pdf:
            self.preview_goto(int(target["page"]) if target else a,
                              seg=target)
        self._save_session_state()
        self.set_status(
            f"Chương “{_title}” (trang PDF {a}–{b}): "
            f"{sum(1 for s in in_ch if s.get('status') in YELLOW_STATUSES)}"
            " chỗ vàng, đã xếp theo mức quan trọng.")

    def jump_dialog(self):
        chapters, total = self._chapters()
        pmap = UE.printed_page_map(self.segments)
        win = tk.Toplevel(self)
        win.title("Nhảy tới trang in / chương")
        win.geometry("760x520")
        win.transient(self)
        if pmap["offset"] is not None:
            note = (f"Số trang in lệch trang PDF {pmap['offset']:+d} "
                    f"(đối chiếu {pmap['votes']} đầu/chân trang). "
                    "Gõ số trang in trên sách giấy:")
        else:
            note = ("Chưa đối chiếu được số trang in từ đầu/chân trang "
                    "(thiếu bằng chứng — không đoán). Gõ trang PDF:")
        ttk.Label(win, text=note, wraplength=720,
                  justify="left").pack(anchor="w", padx=8, pady=(8, 4))
        row = ttk.Frame(win)
        row.pack(fill="x", padx=8)
        page_var = tk.StringVar()
        ent = ttk.Entry(row, textvariable=page_var, width=10)
        ent.pack(side="left")
        ttk.Label(row, text=f"  (sách {total} trang PDF)").pack(
            side="left")

        def go_printed():
            try:
                n = int(page_var.get().strip())
            except ValueError:
                return
            pdf_page = pmap["map"].get(n) if pmap["offset"] is not None \
                else n
            if pdf_page is None or not 1 <= pdf_page <= total:
                messagebox.showinfo(
                    "Nhảy trang",
                    f"Không có trang in {n} trong sách này.",
                    parent=win)
                return
            win.destroy()
            self.goto_page(pdf_page)
            if pmap["offset"] is not None:
                self.set_status(
                    f"Trang in {n} = trang PDF {pdf_page}. "
                    + self.status_lbl.cget("text"))
        ttk.Button(row, text="Nhảy tới trang",
                   command=go_printed).pack(side="left", padx=(8, 0))
        ent.bind("<Return>", lambda _e: go_printed())
        ttk.Label(win, text="Hoặc chọn chương theo mục lục (bấm đúp):"
                  ).pack(anchor="w", padx=8, pady=(10, 2))
        lb = tk.Listbox(win, width=100, height=16)
        lb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        for title, a, b in chapters:
            printed = ""
            if pmap["offset"] is not None:
                printed = f" · trang in {a - pmap['offset']}–" \
                          f"{b - pmap['offset']}"
            lb.insert("end", f"{title} — trang PDF {a}–{b}{printed}")

        def pick(_e=None):
            sel = lb.curselection()
            if sel:
                win.destroy()
                self.goto_chapter(chapters[sel[0]])
        lb.bind("<Double-Button-1>", pick)
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="Soát chương đã chọn",
                   command=pick).pack(side="left")
        ttk.Button(bar, text="Đóng",
                   command=win.destroy).pack(side="right")
        ent.focus_set()

    # -- kiem truoc xuat / don dep / viet tat / ten rieng --------------------
    def preexport_issues(self):
        return (UE.vi_text_issues(self.segments),
                UE.overflow_risks(self.segments))

    def preexport_dialog(self):
        vi, over = self.preexport_issues()
        rows = [("vi", i) for i in vi] + [("over", r) for r in over]
        lines = []
        for kind, i in rows:
            if kind == "vi":
                lines.append(f"Trang {i['page']} · {i['detail']} · "
                             f"{i['snippet']}")
            else:
                lines.append(
                    f"Trang {i['page']} · Dịch dài gấp {i['ratio']} lần "
                    f"gốc ({i['trans_chars']}/{i['orig_chars']} ký tự) "
                    f"nguy cơ tràn khung · {i['suggestion']} · "
                    f"{i['snippet']}")

        def pick(idx):
            if idx < len(rows) and rows[idx][1].get("seg_key"):
                self.goto_segment(rows[idx][1]["seg_key"])
        self._list_dialog(
            f"Kiểm trước xuất — {len(vi)} chỗ dấu/font, {len(over)} "
            "đoạn dài nguy cơ tràn khung (bấm đúp để sửa; app không "
            "tự sửa/tự cắt)",
            lines or ["Không thấy lỗi dấu/font hay đoạn dài bất "
                      "thường. Vẫn nên đọc mắt bản xuất."],
            on_pick=pick if rows else None)
        return vi, over

    def cleanup_dialog(self):
        preview = UE.cleanup_preview(self.segments)
        win = tk.Toplevel(self)
        win.title("Dọn khoảng trắng / dấu câu / viết hoa toàn sách")
        win.geometry("920x540")
        win.transient(self)
        ttk.Label(
            win, wraplength=880, justify="left",
            text=("Chỉ dọn khoảng trắng, dấu câu lặp và hoa chữ đầu "
                  "câu. Tuyệt đối không đổi số/liều/đơn vị/tên thuốc "
                  "(đoạn nào đổi số sẽ bị bỏ qua), không đoán chữ, "
                  "không ghi đè đoạn đã sửa tay"
                  + (f" (bỏ qua {preview['skipped_edited']} đoạn đã "
                     "sửa tay có chỗ dọn được)."
                     if preview["skipped_edited"] else ".")
                  + " Sao lưu trước khi áp, hoàn tác cả loạt được.")).pack(
                      anchor="w", padx=8, pady=(8, 4))
        vars_ = {}
        for kind, r in preview["types"].items():
            var = tk.BooleanVar(value=r["count"] > 0)
            vars_[kind] = var
            ttk.Checkbutton(
                win, variable=var,
                text=(f"{r['label']}: {r['count']} chỗ trong "
                      f"{r['segments']} đoạn"
                      + (f" (trang {', '.join(map(str, r['pages'][:8]))})"
                         if r["pages"] else ""))).pack(
                             anchor="w", padx=8)
            for ex in r["examples"][:2]:
                ttk.Label(
                    win, wraplength=860, justify="left",
                    text=f"    Trang {ex['page']}: “{ex['before']}” → "
                         f"“{ex['after']}”").pack(anchor="w", padx=8)

        def apply():
            types = [k for k, v in vars_.items() if v.get()]
            if not types:
                return
            src, dst = self._opts_src_dst()
            rep = UE.cleanup_apply(self.store, self.book_id,
                                   self.segments, types,
                                   src=src, dst=dst)
            self._record_session(rep["edit_ids"])
            self._reload_segments()
            self.refresh_list()
            win.destroy()
            self._offer_undo_batch(
                "Đã dọn toàn sách",
                f"Đã dọn {rep['occurrences']} chỗ trong "
                f"{rep['segments']} đoạn (0 lượt Google, số/liều "
                "không đổi)"
                + (f"; bỏ qua {rep['skipped_locked']} đoạn chương khoá"
                   if rep["skipped_locked"] else "") + ".",
                rep["edit_ids"])
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(10, 8))
        ttk.Button(bar, text="Áp các loại đã chọn",
                   command=apply).pack(side="left")
        ttk.Button(bar, text="Đóng",
                   command=win.destroy).pack(side="right")

    def abbreviations_dialog(self):
        abbrs = UE.abbreviation_list(self.segments)
        win = tk.Toplevel(self)
        win.title(f"Danh sách viết tắt toàn sách ({len(abbrs)})")
        win.geometry("920x520")
        win.transient(self)
        ttk.Label(
            win, wraplength=880, justify="left",
            text=("Viết tắt lấy từ bản gốc; giải thích là cụm kèm theo "
                  "ở lần đầu xuất hiện nếu sách có ghi. Bấm đúp để "
                  "nhảy tới lần đầu. Thêm vào từ điển cuốn để các "
                  "đoạn dịch sau giữ đúng.")).pack(
                      anchor="w", padx=8, pady=(8, 4))
        lb = tk.Listbox(win, width=125, height=18)
        lb.pack(fill="both", expand=True, padx=8, pady=4)
        for a in abbrs:
            lb.insert(
                "end",
                f"{a['abbr']} — {a['count']} lần, trang "
                f"{', '.join(map(str, a['pages'][:8]))}, đầu tiên "
                f"trang {a['first_page']}"
                + (f" · {a['expansion']}" if a["expansion"]
                   else " · (sách không ghi giải thích kèm theo)"))
        if not abbrs:
            lb.insert("end", "Không thấy viết tắt nào trong bản gốc.")
        ttk.Label(win, text="Bản dịch/giữ nguyên cho viết tắt đã chọn:"
                  ).pack(anchor="w", padx=8)
        trans_var = tk.StringVar()
        ttk.Entry(win, textvariable=trans_var, width=60).pack(
            anchor="w", padx=8, pady=(2, 4))

        def _on_pick(_e=None):
            sel = lb.curselection()
            if sel and sel[0] < len(abbrs):
                a = abbrs[sel[0]]
                trans_var.set(a["expansion"] or a["abbr"])
        lb.bind("<<ListboxSelect>>", _on_pick)
        if abbrs:
            lb.selection_set(0)
            _on_pick()

        def jump(_e=None):
            sel = lb.curselection()
            if sel and sel[0] < len(abbrs) and \
                    abbrs[sel[0]]["first_seg_key"]:
                win.destroy()
                self.goto_segment(abbrs[sel[0]]["first_seg_key"])
        lb.bind("<Double-Button-1>", jump)

        def add_gloss():
            sel = lb.curselection()
            if not sel or sel[0] >= len(abbrs):
                return
            a = abbrs[sel[0]]
            trans = trans_var.get().strip()
            if not trans:
                return
            self.app.add_book_glossary_term(self.src_path, a["abbr"],
                                            trans)
            self.set_status(f"Đã thêm vào từ điển cuốn: “{a['abbr']}” "
                            f"→ “{trans}”.")
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="Nhảy tới lần đầu xuất hiện",
                   command=jump).pack(side="left")
        ttk.Button(bar, text="Thêm vào từ điển cuốn",
                   command=add_gloss).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Đóng",
                   command=win.destroy).pack(side="right")

    def proper_names_dialog(self):
        win = tk.Toplevel(self)
        win.title("Tên riêng giữ nguyên toàn sách")
        win.geometry("820x500")
        win.transient(self)
        ttk.Label(
            win, wraplength=780, justify="left",
            text=("Tên riêng/công thức/mã trong danh sách này được giữ "
                  "nguyên mọi chỗ giống hệt toàn sách, không tô vàng, "
                  "không gửi Google (cùng cơ chế “Không cần dịch”)."
                  )).pack(anchor="w", padx=8, pady=(8, 4))
        lb = tk.Listbox(win, width=110, height=16)
        lb.pack(fill="both", expand=True, padx=8, pady=4)
        names = []

        def reload_list():
            names.clear()
            names.extend(self.store.list_no_translate(self.book_id))
            lb.delete(0, "end")
            for name in names:
                n = sum(1 for s in self.segments
                        if UE.norm_text(s["orig"])
                        == UE.norm_text(name))
                lb.insert("end", f"{name} — {n} chỗ trong danh mục")
            if not names:
                lb.insert("end", "Chưa có tên riêng nào. Gõ tên bên "
                                 "dưới hoặc chọn đoạn rồi bấm "
                                 "“Không cần dịch”.")
        reload_list()
        row = ttk.Frame(win)
        row.pack(fill="x", padx=8)
        name_var = tk.StringVar(
            value=" ".join((self.current or {}).get("orig", "").split())
            if self.current else "")
        ttk.Entry(row, textvariable=name_var, width=50).pack(side="left")

        def add_name():
            name = name_var.get().strip()
            if not name:
                return
            self.store.mark_no_translate(self.book_id, name)
            self._reload_segments()
            self.refresh_list()
            reload_list()
            n = sum(1 for s in self.segments
                    if s.get("status") == "no_translate"
                    and UE.norm_text(s["orig"]) == UE.norm_text(name))
            self.set_status(
                f"Đã giữ nguyên “{name}” cho {n} chỗ toàn sách: "
                "không vàng, không gửi Google.")

        def remove_name():
            sel = lb.curselection()
            if not sel or sel[0] >= len(names):
                return
            name = names[sel[0]]
            self.store.unmark_no_translate(self.book_id, name)
            self._reload_segments()
            self.refresh_list()
            reload_list()
            self.set_status(f"Đã xoá “{name}” khỏi danh sách giữ "
                            "nguyên — các chỗ đó dịch bình thường.")
        ttk.Button(row, text="Thêm giữ nguyên",
                   command=add_name).pack(side="left", padx=(6, 0))
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(8, 8))
        ttk.Button(bar, text="Xoá tên đã chọn",
                   command=remove_name).pack(side="left")
        ttk.Button(bar, text="Đóng",
                   command=win.destroy).pack(side="right")

    # -- phien sua / sao luu ---------------------------------------------------
    def undo_session_dialog(self):
        sessions = self.store.edit_sessions(self.book_id)
        total = sum(len(s.get("edit_ids") or []) for s in sessions)
        if not total:
            messagebox.showinfo(
                "Hoàn tác cả phiên sửa",
                "Chưa có phiên sửa nào được ghi để hoàn tác.",
                parent=self)
            return
        last = sessions[-1]
        import time as _t
        when = _t.strftime("%d/%m %H:%M",
                           _t.localtime(last.get("ts") or _t.time()))
        if not messagebox.askyesno(
                "Hoàn tác cả phiên sửa",
                f"Hoàn tác toàn bộ {len(last.get('edit_ids') or [])} "
                f"bản sửa của phiên gần nhất (bắt đầu {when})?\n\n"
                "App sao lưu xoay vòng trước khi hoàn tác; lịch sử "
                "sửa vẫn giữ để khôi phục lại được.", parent=self):
            return
        n = self.store.undo_edit_session(self.book_id)
        self._reload_segments()
        self.refresh_list()
        self.set_status(f"Đã hoàn tác cả phiên: {n} bản sửa "
                        "(đã sao lưu trước khi hoàn tác).")

    def maybe_backup_reminder(self):
        """Nhac sao luu 1 lan/phien khi >=50 ban sua chua sao luu ra
        file; co nut sao luu ngay va tat nhac."""
        if getattr(self, "_backup_reminded", False):
            return
        state = UE.backup_reminder_state(self.store, self.book_id)
        if not state["should_remind"]:
            return
        self._backup_reminded = True
        win = tk.Toplevel(self)
        win.title("Nhắc sao lưu bản sửa")
        win.transient(self)
        ttk.Label(
            win, wraplength=520, justify="left",
            text=(f"Cuốn này đã có {state['pending']} bản sửa kể từ "
                  f"lần sao lưu ra file gần nhất (ngưỡng nhắc: "
                  f"{state['threshold']}). Sao lưu ra file JSON để "
                  "giữ công sửa khi đổi máy/cài lại.")).pack(
                      padx=10, pady=(10, 6))
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=10, pady=(0, 10))

        def backup_now():
            path = filedialog.asksaveasfilename(
                parent=win, defaultextension=".json",
                filetypes=[("JSON", "*.json")],
                initialfile="lich-su-sua.json")
            if path:
                self.store.export_json(self.book_id, path)
                self.store.set_editor_state(
                    self.book_id, "last_backup_edit_count",
                    state["total_edits"])
                self.set_status(f"Đã sao lưu bản sửa: {path}")
            win.destroy()

        def turn_off():
            self.store.set_editor_state(
                self.book_id, "backup_remind_off", True)
            self.set_status("Đã tắt nhắc sao lưu cho cuốn này.")
            win.destroy()
        ttk.Button(bar, text="Sao lưu ngay",
                   command=backup_now).pack(side="left")
        ttk.Button(bar, text="Để sau",
                   command=win.destroy).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Tắt nhắc",
                   command=turn_off).pack(side="left", padx=(6, 0))

    def show_help(self):
        self._list_dialog("Trợ giúp trình sửa bản dịch (tiếng Việt)", [
            "Ctrl+S — lưu sửa đoạn đang chọn (hết vàng ngay).",
            "F3 / Shift+F3 — chỗ vàng tiếp / trước.",
            "Ctrl+Enter — đánh dấu đã soát rồi sang chỗ vàng tiếp.",
            "Alt+↓ / Alt+↑ — đoạn tiếp / trước trong danh sách.",
            "F1 — trợ giúp này. Esc — huỷ hộp sửa trên trang.",
            "Soát một tay: Alt+J/K chỗ vàng tiếp/trước, Alt+L đã "
            "soát rồi tiếp, Alt+; lưu rồi tiếp, Alt+' hoàn tác "
            "(j/k/l khi không đang gõ chữ).",
            "Thanh trang trên cùng: xanh đã dịch, vàng còn vàng, "
            "xám chưa dịch — bấm ô trang để nhảy tới sửa trang đó.",
            "Không cần dịch: tên riêng/công thức/mã giữ nguyên, "
            "không vàng, áp mọi chỗ giống hệt, bỏ đánh dấu được.",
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
            "Danh sách soát xếp theo mức quan trọng: số/liều/đơn vị "
            "trước, rồi sót câu, giữ gốc, thuật ngữ/nhất quán, nhãn "
            "ngắn cuối. F3 đi theo thứ tự này.",
            "Ctrl+G — nhảy tới số trang in / chương theo mục lục. "
            "Mở lại trình sửa tiếp đúng đoạn/chương/lọc phiên trước.",
            "📌 Đoạn khó — ghim đoạn khó kèm ghi chú; lọc riêng, xuất "
            "danh sách được (menu Danh sách ▾).",
            "Menu Thuật ngữ ▾ — gợi ý từ sửa tay lặp lại, kiểm nhất "
            "quán, dọn khoảng trắng/dấu câu/viết hoa, viết tắt, tên "
            "riêng giữ nguyên. Mọi lô đều xem trước + hoàn tác cả lô, "
            "0 lượt Google, không ghi đè bản sửa tay.",
            "Xuất lại có kiểm dấu/font/tràn khung trước; app chỉ "
            "liệt kê để bạn sửa, không tự sửa/tự cắt chữ.",
            "Ghi chú/dấu trang là của riêng bạn, xuất riêng, không vào "
            "file dịch. Ghi chú tự lưu khi Enter hoặc rời ô. Vị trí "
            "sửa được nhớ cho lần mở sau.",
            "Bộ lọc Thuốc/liều (soát riêng) + menu Danh sách ▾ → "
            "Thuốc/liều soát riêng: đoạn có thuốc/liều/đường dùng/tần "
            "suất xếp riêng, lệch (đơn vị dễ nhầm mg/mcg trước) xếp "
            "đầu kèm gốc/dịch, bấm đúp nhảy tới đoạn.",
            "Gợi ý từ điển cuốn hiện ngay dưới ô sửa khi thuật ngữ "
            "khớp bản gốc: bấm mới chèn/thay vào chữ đang sửa, app "
            "không tự sửa và chưa lưu cho đến Ctrl+S.",
            "Xuất lại bản đã sửa dùng bản dịch đã lưu, 0 lượt "
            "Google/Lens; đoạn chưa dịch giữ gốc + vàng + đếm rõ.",
        ])


    def reexport(self):
        if not self._preexport_ack and self.segments:
            vi, over = self.preexport_issues()
            if vi or over:
                choice = messagebox.askyesnocancel(
                    "Kiểm trước xuất",
                    f"Thấy {len(vi)} chỗ dấu/font và {len(over)} đoạn "
                    "dịch dài nguy cơ tràn khung.\n\n"
                    "Có = xem danh sách để sửa trước.\n"
                    "Không = vẫn xuất lại như hiện tại.\n"
                    "Huỷ = dừng xuất.",
                    parent=self)
                if choice is None:
                    return
                if choice:
                    self.preexport_dialog()
                    return
                self._preexport_ack = True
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
        self._save_session_state()
        self._stash_draft()
        if self._preview_tmp:
            import shutil
            shutil.rmtree(self._preview_tmp, ignore_errors=True)
        self.destroy()
