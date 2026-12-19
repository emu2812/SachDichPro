"""1.6.8.8 lane B GUI synthetic: nut that A1/R3-1, dong ngan sach R2-3,
bang chan (2) 3 trang thai, kiem tra nhanh (3), uu tien, chuong.
0 Google/Lens that (mang bi chan boi _isolate)."""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import os  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


import fitz  # noqa: E402
from app.gui import App, _enable_windows_dpi_awareness  # noqa: E402

_enable_windows_dpi_awareness()
ROOT = _isolate.ROOT
book = os.path.join(ROOT, "SachTongHop.pdf")
doc = fitz.open()
for i in range(30):
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300),
                      f"Synthetic page {i + 1} for interface testing.",
                      fontsize=12)
doc.set_toc([[1, "Chuong mot", 1], [1, "Chuong hai", 11],
             [1, "Chuong ba", 21]])
doc.save(book)
doc.close()

app = App()
app.geometry("1536x864")
app.update_idletasks()
app.update()

for attr, label in (("btn_today", "Dịch tiếp hôm nay"),
                    ("btn_preflight", "Kiểm tra nhanh"),
                    ("btn_backup_now", "Sao lưu ngay"),
                    ("btn_restore_backup", "Khôi phục sao lưu…"),
                    ("btn_cleanup_cache", "Dọn đệm an toàn…"),
                    ("btn_rollback_update", "Quay lại bản trước cập nhật…")):
    w = getattr(app, attr, None)
    check(f"A1/R3 nut that {label}", w is not None
          and w.cget("text") == label, str(w))

n = app.add_paths([book])
app.update_idletasks()
app.update()
check("them file tong hop", n == 1 and app.files == [book])
app._refresh_budget_line()
check("R2-3 dong ngan sach man chinh",
      "Google hôm nay" in app.budget_label.cget("text")
      and "dự kiến xong" in app.budget_label.cget("text"),
      app.budget_label.cget("text"))

# priority via real method
app._set_queue_priority(book, 10)
check("A1 uu tien hang doi luu + hien tren dong",
      app.settings["file_priorities"][os.path.abspath(book)] == 10
      and "Ưu tiên cao" in app._queue_detail_text(book))
app._set_queue_priority(book, 0)

# chapters + export riêng chương (mock export to capture only_pages)
chs = app._chapter_list(book)
check("R2-2 danh sach chuong GUI", len(chs) == 3 and chs[1][1] == 11, str(chs))
captured = {}
app._export_chapter_run = lambda path, title, a, b: captured.update(
    path=path, title=title, a=a, b=b) or True


class _LB:
    def curselection(self):
        return (1,)


class _Win:
    def destroy(self):
        pass


app._chapter_export(book, chs, _LB(), _Win())
check("R2-2 xuat rieng chuong 2 dung trang 11-20",
      captured.get("a") == 11 and captured.get("b") == 20
      and captured.get("path") == book, str(captured))
del app._export_chapter_run

# (2) wait panel 3 states simulated
app.progress.configure(maximum=30, value=12)
for reason, verify_open, want_kind, btn_visible in (
        ("verification", True, "verify", True),
        ("blocked", False, "blocked", False),
        ("network", False, "network", False)):
    app._waiting_online = (reason, time.time() + 1800)
    app._verify_dialog = object() if verify_open else None
    if verify_open:
        app._verify_dialog_open = lambda: True
    else:
        app._verify_dialog_open = lambda: False
    app._sync_wait_panel()
    app.update_idletasks()
    txt = app._wait_panel_msg.cget("text")
    check(f"(2) bang chan {want_kind} hien + dem nguoc + nut dung",
          app._wait_panel.winfo_manager() != ""
          and getattr(app, "_wait_panel_kind", "") == want_kind
          and "trang 12/30" in txt and "30 phút" in txt
          and bool(app.btn_wait_verify.winfo_manager()) is btn_visible,
          txt)
if "_verify_dialog_open" in app.__dict__:
    del app._verify_dialog_open
app._waiting_online = None
app._budget_notice = None
app._sync_wait_panel()
check("(2) het cho thi bang an", app._wait_panel.winfo_manager() == "")

# (3) preflight dialog one place
data = app._show_preflight()
app.update_idletasks()
app.update()
check("(3) man kiem tra nhanh du muc + mo duoc",
      len(data["rows"]) == 6 and app._preflight_win.winfo_exists(),
      str(data["rows"]))
labels = [r[0] for r in data["rows"]]
check("(3) du file/khoang/dinh dang/thu muc/ngan sach/o dia",
      labels == ["File", "Khoảng trang", "Định dạng xuất", "Thư mục lưu",
                 "Ngân sách Google hôm nay", "Ổ đĩa còn trống"], str(labels))
app._preflight_win.destroy()

# today plan fits budget (simulate used via ledger override is app-global;
# here just plan shape with fresh ledger)
path, plan = app._today_plan()
check("R3-1 ke hoach hom nay chon trang ke tiep",
      path == book and plan["pages"] and plan["pages"][0] == 0, str(plan))

# 125%-ish layout: new elements inside window, not clipped right
app.geometry("1536x864")
app.update_idletasks()
app.update()
win_right = app.winfo_rootx() + app.winfo_width()
for attr in ("btn_today", "btn_preflight", "budget_label"):
    w = getattr(app, attr)
    check(f"GUI 125% {attr} khong tran mep phai",
          w.winfo_rootx() + w.winfo_width() <= win_right + 2,
          f"right={w.winfo_rootx() + w.winfo_width()} win={win_right}")
# screenshot for eye-read on PC gate
try:
    from PIL import ImageGrab
    ev = os.environ.get("SD_EVIDENCE") or os.path.join(
        os.path.dirname(__file__), "..", "evidence1688")
    os.makedirs(ev, exist_ok=True)
    app.lift()
    app.update()
    time.sleep(0.5)
    img = ImageGrab.grab(bbox=(app.winfo_rootx(), app.winfo_rooty(),
                               app.winfo_rootx() + app.winfo_width(),
                               app.winfo_rooty() + app.winfo_height()))
    shot = os.path.join(ev, "main_1688B.png")
    img.save(shot)
    print("SHOT", shot, img.size, flush=True)
except Exception as e:  # noqa: BLE001
    print("SHOT_FAIL", repr(e), flush=True)

app.destroy()
print(f"\nTOTAL {len(passed)}/{len(passed) + len(failed)} failed={failed}")
sys.exit(1 if failed else 0)
