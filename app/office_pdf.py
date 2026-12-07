"""v1.6.8.1 (R0): file Office da dich (.docx/.xlsx/.pptx) -> xuat THEM 1 ban PDF bang chinh
Word / Excel / PowerPoint dang cai tren may (ExportAsFixedFormat / SaveAs PDF qua COM).

Nguoi dung 2026-12-07 09:28 "Ảnh vs tất cả các cái khác xuất pdf và chính nó": file Office ra
CUNG dinh dang (nhu cu) + them PDF. Hieu ro truoc (v1681/UNDERSTAND.md muc "OFFICE -> PDF"):
  * PDF do Office ve -> giong het file khi mo bang Office (font, xuong dong, ngat trang that);
    app KHONG tu ve lai (se lech). Khong co Office -> KHONG co PDF (khong co cach tu do nao ve
    dung Word); bao 1 dong ro rang, dot dich KHONG loi, file Office van giao.
  * Chay bang PowerShell an (khong can goi them thu vien vao ban dong goi): tao 1 phien Office
    RIENG, an (Visible=false, tat hop thoai, tat macro), mo file CHI DOC, xuat, dong, thoat.
    PowerPoint chi co 1 phien tren may: neu user DANG mo PowerPoint thi dung chung nhung KHONG
    thoat / khong giet (chi dong dung file cua app).
  * Het thoi gian -> chi giet DUNG tien trinh Office app vua tao (PID ghi ra file khi tao; PID co
    tu truoc thi khong bao gio giet) + tien trinh PowerShell cua app.
  * Ghi vao file tam canh dich roi doi ten; KHONG BAO GIO ghi de file da co (ten (2), (3)...),
    tru khi nguoi goi truyen overwrite=True (nang cap online ghi lai dung PDF app da xuat).
  * Kiem PDF ra: bat dau "%PDF", mo duoc, >= 1 trang; khong dat -> xoa, bao loi.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import uuid

TIMEOUT_S = 240
_PROGID = {".docx": "Word.Application", ".xlsx": "Excel.Application", ".pptx": "PowerPoint.Application"}
_PROC = {".docx": "WINWORD", ".xlsx": "EXCEL", ".pptx": "POWERPNT"}

_PS = r"""
param([string]$kind, [string]$src, [string]$dst, [string]$pidfile)
$ErrorActionPreference = 'Stop'
$procName = @{ docx = 'WINWORD'; xlsx = 'EXCEL'; pptx = 'POWERPNT' }[$kind]
$before = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null; $own = $true
function Mark() {
  $after = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $new = @($after | Where-Object { $before -notcontains $_ })
  if ($new.Count -eq 1) { [string]$new[0] | Out-File -Encoding ascii $pidfile }
}
try {
  if ($kind -eq 'docx') {
    $app = New-Object -ComObject Word.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = 0
    try { $app.AutomationSecurity = 3 } catch {}
    $d = $app.Documents.Open($src, $false, $true, $false)
    if ($env:SD_OPDF_TEST_STALL) { Start-Sleep -Seconds 90 }  # chi bo test (kiem duong het thoi gian)
    $d.ExportAsFixedFormat($dst, 17)
    $d.Close([ref]0)
  } elseif ($kind -eq 'xlsx') {
    $app = New-Object -ComObject Excel.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = $false
    try { $app.AutomationSecurity = 3 } catch {}
    $b = $app.Workbooks.Open($src, 0, $true)
    $b.ExportAsFixedFormat(0, $dst)
    $b.Close($false)
  } else {
    $own = ($before.Count -eq 0)
    $app = New-Object -ComObject PowerPoint.Application
    if ($own) { Mark }
    try { $app.AutomationSecurity = 3 } catch {}
    $p = $app.Presentations.Open($src, -1, 0, 0)
    $p.SaveAs($dst, 32)
    $p.Close()
  }
  'SD_OK'
} catch {
  'SD_ERR ' + $_.Exception.GetType().Name
  exit 3
} finally {
  if ($app -ne $null -and $own) { try { $app.Quit() } catch {} }
  if ($app -ne $null) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
}
"""


def supported_ext(path) -> bool:
    return os.path.splitext(str(path or ""))[1].lower() in _PROGID


def office_installed(path) -> bool:
    """Office tuong ung (Word/Excel/PowerPoint) co dang ky COM tren may khong."""
    if sys.platform != "win32":
        return False
    prog = _PROGID.get(os.path.splitext(str(path))[1].lower())
    if not prog:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + "\\CLSID"):
            return True
    except OSError:
        return False


def _valid_pdf(p) -> bool:
    try:
        with open(p, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                return False
        import fitz

        with fitz.open(p) as d:
            return d.page_count >= 1
    except Exception:  # noqa: BLE001
        return False


def _kill(pid):
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(pid))], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=30)
    except Exception:  # noqa: BLE001
        pass


def export_pdf(office_path, pdf_dst, timeout=TIMEOUT_S, overwrite=False):
    """Xuat PDF tu file Office bang Office tren may.
    Tra ve (status, path_or_reason): ("ok", duong_pdf) | ("no_office", "") | ("failed", ly_do)
    | ("unsupported", ""). Khong bao gio raise."""
    try:
        ext = os.path.splitext(str(office_path))[1].lower()
        if ext not in _PROGID or sys.platform != "win32":
            return "unsupported", ""
        if not office_installed(office_path):
            return "no_office", ""
        if not os.path.isfile(office_path):
            return "failed", "src_missing"
        dst_dir = os.path.dirname(os.path.abspath(pdf_dst)) or "."
        os.makedirs(dst_dir, exist_ok=True)
        tag = uuid.uuid4().hex[:10]
        tmp_pdf = os.path.join(dst_dir, f"~sdpdf_{tag}.pdf")
        work = tempfile.mkdtemp(prefix="sd_officepdf_")
        ps1 = os.path.join(work, "x.ps1")
        pidf = os.path.join(work, "pid.txt")
        with open(ps1, "w", encoding="utf-8-sig") as fh:
            fh.write(_PS)
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-WindowStyle", "Hidden", "-File", ps1, ext[1:], os.path.abspath(office_path), tmp_pdf, pidf]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            out, _err = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            try:
                own = open(pidf, encoding="ascii").read().strip()
            except OSError:
                own = ""
            _kill(proc.pid)
            if own.isdigit():
                _kill(own)  # CHI phien Office app vua tao (PID co tu truoc khong bao gio vao file nay)
            try:
                proc.communicate(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            rc, out = -1, b"timeout"
        text = (out or b"").decode("utf-8", "replace")
        try:
            import shutil

            shutil.rmtree(work, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
        if rc != 0 or "SD_OK" not in text or not _valid_pdf(tmp_pdf):
            try:
                if os.path.exists(tmp_pdf):
                    os.remove(tmp_pdf)
            except OSError:
                pass
            why = "timeout" if rc == -1 else (text.strip().splitlines()[-1][:80] if text.strip() else f"rc={rc}")
            return "failed", why
        final = pdf_dst
        if os.path.exists(final) and not overwrite:
            from . import save_open

            final = save_open.unique_path(final, reserve=False)
        for _i in range(10):
            try:
                os.replace(tmp_pdf, final)
                break
            except PermissionError:
                time.sleep(0.5)
        else:
            try:
                os.remove(tmp_pdf)
            except OSError:
                pass
            return "failed", "locked"
        return "ok", final
    except Exception as e:  # noqa: BLE001
        return "failed", type(e).__name__
