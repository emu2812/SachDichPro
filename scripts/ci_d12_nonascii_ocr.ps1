# D12 (realfix A): chung minh OCR cua EXE dong goi chay o thu muc co CHU CO DAU
# khi Windows TAT ten 8.3 va KHONG co tesseract nao khac tren may.
# Loi that tren may user (8.3 tat): exe trong "...\Tai ve\SachDichPro-Windows (5)\"
# -> tesseract khong tim thay tessdata -> khong OCR. Truoc day buoc CI "thu muc
# co dau" van dat vi (a) runner co 8.3 va/hoac (b) tesseract choco o
# C:\Program Files\Tesseract-OCR (ASCII) duoc app dung thay ban goi kem.
#
# Script nay BAO DAM (va KIEM, khong gia dinh):
#   1. tat tao ten 8.3 tren o dia chua thu muc thu (fsutil 8dot3name set <o> 1,
#      bo qua khi -NoSystemChange), tao thu muc MOI ten co dau SAU do, roi
#      fsutil 8dot3name strip; sau cung GetShortPathNameW(thu muc) PHAI tra lai
#      chinh duong dan co dau (= khong co ten 8.3) - neu con ten 8.3 -> FAIL.
#   2. bo moi thu muc co tesseract.exe khoi PATH; tam doi ten
#      C:\Program Files\Tesseract-OCR (va x86) trong luc chay (tra lai o finally);
#      where.exe tesseract PHAI khong thay gi.
#   3. chay SachDichPro.exe --ocr-selftest (en, vi bang tesseract goi kem; zh
#      bang RapidOCR - mo hinh ONNX o duong dan co dau) qua
#      scripts/ci_exe_ocr_selftest.py; JSON PHAI cho thay tesseract + tessdata
#      nam TRONG thu muc co dau, degraded_layers = 0; sachdich.log khong co
#      "Error opening data file" / "couldn't load any languages".
# File ASCII (Windows PowerShell 5.1 doc file khong BOM theo ANSI): chu co dau
# tao bang [char].
param(
    [string]$Dist = "dist\SachDichPro",
    [string]$Base = "",
    [string]$OutDir = "",
    [switch]$NoSystemChange
)
# Continue: native exe (where/fsutil/python) ghi stderr khong duoc thanh loi
# dung script trong PowerShell 5.1; moi dieu kien deu kiem tuong minh.
$ErrorActionPreference = "Continue"
if (-not $Base) { $Base = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { (Get-Location).Path } }
if (-not $OutDir) { $OutDir = Join-Path $Base "d12_out" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$fail = @()
function Fail($m) { Write-Host "[FAIL] $m"; $script:fail += $m }
function Ok($m) { Write-Host "[OK] $m" }

$Dist = (Resolve-Path $Dist -ErrorAction Stop).Path
if (-not (Test-Path (Join-Path $Dist "SachDichPro.exe"))) { throw "Thieu $Dist\SachDichPro.exe" }
if (-not (Test-Path (Join-Path $Dist "tesseract\tesseract.exe"))) { throw "Thieu tesseract goi kem trong $Dist\tesseract" }

$drive = (Split-Path -Qualifier (Resolve-Path $Base).Path)
if (-not $NoSystemChange) {
    Write-Host "fsutil 8dot3name set $drive 1"
    fsutil 8dot3name set $drive 1
}
Write-Host ((fsutil 8dot3name query $drive) -join " / ")

# "Tai ve 8dot3off" voi chu co dau that: T + a-hook-below(U+1EA3) + i v + e-circumflex-grave(U+1EC1)
$vi = "T" + [char]0x1EA3 + "i v" + [char]0x1EC1 + " 8dot3off"
$parent = Join-Path $Base $vi
$dst = Join-Path $parent "SachDichPro-Windows (5)"
if (Test-Path $parent) { Remove-Item $parent -Recurse -Force }
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Copy-Item -Recurse -Force (Join-Path $Dist "*") $dst
try { fsutil 8dot3name strip /s /f "$parent" | Out-Null } catch { Write-Host "fsutil strip: $_" }

Add-Type -Namespace D12 -Name K -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
public static extern uint GetShortPathNameW(string lpszLongPath, System.Text.StringBuilder lpszShortPath, uint cchBuffer);
'@
$sb = New-Object System.Text.StringBuilder 1024
$n = [D12.K]::GetShortPathNameW($dst, $sb, 1024)
$short = $sb.ToString()
Write-Host "GetShortPathNameW = $short (n=$n)"
if ($n -gt 0 -and $short -ne $dst -and $short -match '^[\x00-\x7F]*$') {
    Fail "thu muc thu van co ten 8.3 ($short) - khong tai hien duoc may tat 8.3"
} else { Ok "thu muc co dau KHONG co ten 8.3: $dst" }

# --- PATH: bo moi tesseract khac
# R2 (realpc2): Join-Path lam hong muc PATH dang "\\?\C:\..." (vo ca script).
# Muc "\\?\" va muc khong hop le bi BO khoi PATH (an toan: chi bot cho tim
# tesseract khac) va in ra; muc thuong kiem bang -LiteralPath + Path.Combine.
$env:Path = (($env:Path -split ";") | Where-Object {
    $e = $_.Trim().Trim('"')
    if (-not $e) { return $false }
    if ($e.StartsWith('\\?\')) { Write-Host "PATH: bo muc \\?\ $e"; return $false }
    try { $cand = [System.IO.Path]::Combine($e, "tesseract.exe") } catch { Write-Host "PATH: bo muc khong hop le $e"; return $false }
    -not (Test-Path -LiteralPath $cand -PathType Leaf -ErrorAction SilentlyContinue)
}) -join ";"
Remove-Item Env:TESSDATA_PREFIX, Env:SACHDICH_TESSDATA_BEST, Env:TESSERACT_CMD -ErrorAction SilentlyContinue
$renamed = @()
$exe = Join-Path $dst "SachDichPro.exe"
try {
    foreach ($pf in @("$env:ProgramFiles\Tesseract-OCR", "${env:ProgramFiles(x86)}\Tesseract-OCR")) {
        if ($pf -and (Test-Path $pf)) {
            $to = "$pf.d12-hidden"
            Rename-Item -Path $pf -NewName (Split-Path $to -Leaf) -ErrorAction Stop
            $renamed += ,@($to, $pf)
            Write-Host "tam an $pf"
        }
    }
    $w = (& where.exe tesseract 2>&1 | ForEach-Object { "$_" }) -join " "
    $wrc = $LASTEXITCODE
    $gc = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($wrc -eq 0 -or $gc) { Fail "where tesseract van thay: $w $($gc.Source)" } else { Ok "where tesseract: khong co tesseract nao tren PATH ($w)" }

    $wd = Join-Path $OutDir "selftest"
    New-Item -ItemType Directory -Force -Path $wd | Out-Null
    $oldEap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    python scripts/ci_exe_ocr_selftest.py --exe "$exe" --workdir "$wd" --case "en=C:\Windows\Fonts\arial.ttf" --case "vi=C:\Windows\Fonts\arial.ttf" --case "zh=C:\Windows\Fonts\msyh.ttc#0" 2>&1 | Tee-Object -FilePath (Join-Path $OutDir "ci_exe_ocr_selftest.log")
    $rc = $LASTEXITCODE
    $ErrorActionPreference = $oldEap
    if ($rc -ne 0) { Fail "ci_exe_ocr_selftest rc=$rc" } else { Ok "ci_exe_ocr_selftest en/vi/zh rc=0 trong thu muc co dau" }
    $wantTd = Join-Path $dst "tesseract\tessdata"
    foreach ($lg in @("en", "vi")) {
        $j = Join-Path $wd "selftest_$lg.json"
        if (-not (Test-Path $j)) { Fail "${lg}: khong co $j"; continue }
        $o = Get-Content $j -Raw -Encoding utf8 | ConvertFrom-Json
        Write-Host "$lg engine=$($o.engine) tesseract=$($o.tesseract) tessdata=$($o.tessdata) degraded=$($o.degraded_layers) layer_error=$($o.layer_error)"
        if (-not ([string]$o.tesseract).StartsWith($dst)) { Fail "${lg}: app dung tesseract NGOAI goi kem: $($o.tesseract)" }
        if ([string]$o.tessdata -ne $wantTd) { Fail "${lg}: tessdata=$($o.tessdata), can $wantTd" }
        if ($o.degraded_layers -ne 0) { Fail "${lg}: degraded_layers=$($o.degraded_layers) ($($o.layer_error))" }
    }
    $log = Join-Path $dst "sachdich.log"
    if (Test-Path $log) {
        Copy-Item $log (Join-Path $OutDir "sachdich.log")
        $bad = Select-String -Path $log -Pattern "Error opening data file|load any languages" | Measure-Object
        if ($bad.Count -gt 0) { Fail "sachdich.log co $($bad.Count) dong 'Error opening data file'" } else { Ok "sachdich.log khong co loi tessdata" }
    }
} finally {
    foreach ($r in $renamed) { Rename-Item -Path $r[0] -NewName (Split-Path $r[1] -Leaf); Write-Host "tra lai $($r[1])" }
}
@{ dir = $dst; short = $short; failures = $fail } | ConvertTo-Json | Out-File (Join-Path $OutDir "d12_result.json") -Encoding utf8
if ($fail.Count -gt 0) { Write-Host "D12: $($fail.Count) loi"; exit 1 }
Write-Host "D12: DAT - OCR goi kem chay o thu muc co dau, 8.3 tat, khong tesseract nao khac"
exit 0
