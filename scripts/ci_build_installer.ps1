# Build SachDichPro-Setup.exe tu dist\SachDichPro bang Inno Setup 6 (mien phi).
# Dung tren CI (.github/workflows/build-windows.yml) va build tay tren Windows:
#   powershell -ExecutionPolicy Bypass -File scripts\ci_build_installer.ps1
# Ket qua: SachDichPro-Setup.exe + SachDichPro-Setup.exe.sha256 o goc repo.
param(
    [string]$Dist = "dist\SachDichPro",
    [string]$Output = "SachDichPro-Setup.exe"
)
$ErrorActionPreference = "Stop"

function Find-Iscc {
    $cands = @()
    if ($env:ISCC) { $cands += $env:ISCC }
    $cands += "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    $cands += "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    $cands += "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

$iscc = Find-Iscc
if (-not $iscc) {
    Write-Host "Chua co Inno Setup 6 -> cai bang Chocolatey (mien phi)"
    choco install innosetup -y --no-progress
    if ($LASTEXITCODE -ne 0) { throw "choco install innosetup that bai (exit $LASTEXITCODE)" }
    $iscc = Find-Iscc
}
if (-not $iscc) { throw "Khong tim thay ISCC.exe sau khi cai Inno Setup" }

# D11 (realpc 2026-11-25): ISCC.exe 6.7.3 THAT (ky so Pyrsys B.V., goi NuGet
# Tools.InnoSetup) co VersionInfo = 0.0.0.0 -> ban cu doc ProductVersion va
# throw "Can Inno Setup 6.3+" du dung ban. Hoi CHINH trinh bien dich: dich 1
# script toi thieu tu stdin (/O- khong tao file, OutputDir trong thu muc tam)
# -> ISPP in "SACHDICH_ISVER=<DecodeVer(Ver)>" va ISCC in "Compiler engine
# version: Inno Setup x.y.z". Chi khi ca 2 khong co moi dung VersionInfo
# (bo qua 0.0.0.0). Regex nam o $IsVerPatterns (tests/test_d11_iscc_version.py
# doc lai dung cac regex nay).
$IsVerPatterns = @(
    'SACHDICH_ISVER=(\d+)\.(\d+)\.(\d+)',
    'Compiler engine version:\s*Inno Setup\s+(\d+)\.(\d+)(?:\.(\d+))?'
)
function Get-IsccVersion([string]$Exe) {
    $probeDir = Join-Path ([System.IO.Path]::GetTempPath()) ("sachdich_isver_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $probeDir | Out-Null
    $script = @(
        '#pragma message "SACHDICH_ISVER=" + DecodeVer(Ver)',
        '[Setup]',
        'AppName=v',
        'AppVersion=1',
        'DefaultDirName=v',
        "OutputDir=$probeDir"
    ) -join "`r`n"
    $text = ""
    $oldEap = $ErrorActionPreference
    Push-Location $probeDir
    try {
        # stderr cua ISCC khong duoc thanh loi dung script (PowerShell 5.1)
        $ErrorActionPreference = "Continue"
        $text = ($script | & $Exe /O- - 2>&1 | ForEach-Object { "$_" }) -join "`n"
    } catch {
        $text = "$_"
    } finally {
        $ErrorActionPreference = $oldEap
        Pop-Location
        Remove-Item -Recurse -Force $probeDir -ErrorAction SilentlyContinue
    }
    foreach ($p in $IsVerPatterns) {
        $m = [regex]::Match($text, $p)
        if ($m.Success) {
            $b = if ($m.Groups[3].Success) { [int]$m.Groups[3].Value } else { 0 }
            return [pscustomobject]@{ Major = [int]$m.Groups[1].Value; Minor = [int]$m.Groups[2].Value; Build = $b; Source = "ISCC: $($m.Value)" }
        }
    }
    foreach ($v in @((Get-Item $Exe).VersionInfo.FileVersion, (Get-Item $Exe).VersionInfo.ProductVersion)) {
        $m = [regex]::Match([string]$v, '^\s*(\d+)\.(\d+)(?:\.(\d+))?')
        if ($m.Success -and -not ($m.Groups[1].Value -eq "0" -and $m.Groups[2].Value -eq "0")) {
            $b = if ($m.Groups[3].Success) { [int]$m.Groups[3].Value } else { 0 }
            return [pscustomobject]@{ Major = [int]$m.Groups[1].Value; Minor = [int]$m.Groups[2].Value; Build = $b; Source = "VersionInfo: $v" }
        }
    }
    $tail = if ($text.Length -gt 600) { $text.Substring($text.Length - 600) } else { $text }
    throw "Khong xac dinh duoc phien ban Inno Setup cua $Exe (ISCC khong in phien ban, VersionInfo 0.0.0.0). Dau ra: $tail"
}

$iv = Get-IsccVersion $iscc
$ver = "{0}.{1}.{2}" -f $iv.Major, $iv.Minor, $iv.Build
Write-Host "ISCC: $iscc (phien ban $ver, nguon $($iv.Source))"
# .iss/.isl UTF-8 + 'x64compatible' can Inno Setup >= 6.3; Inno 7 chua kiem.
if ($iv.Major -ne 6 -or $iv.Minor -lt 3) { throw "Can Inno Setup 6.3+ (6.x), dang co $ver ($iscc)" }

# Version: MOT nguon duy nhat app/config.py VERSION.
$cfg = Get-Content "app\config.py" -Raw -Encoding utf8
$vm = [regex]::Match($cfg, '(?m)^VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?)"')
if (-not $vm.Success) { throw "Khong doc duoc VERSION trong app\config.py" }
$appVersion = $vm.Groups[1].Value
Write-Host "Phien ban app: $appVersion"

if (-not (Test-Path "$Dist\SachDichPro.exe")) { throw "Thieu $Dist\SachDichPro.exe - build PyInstaller truoc" }
foreach ($f in @("installer\SachDichPro.iss", "installer\Languages\Vietnamese.isl", "LICENSE")) {
    if (-not (Test-Path $f)) { throw "Thieu $f" }
}
# Khong bao gio dong du lieu cua may build vao Setup (Excludes trong .iss la
# lop thu 2) - bao loi ro neu con sot.
foreach ($f in @("settings.json", "translate_cache.db", "vocab.db", "install-info.ini")) {
    if (Test-Path "$Dist\$f") { throw "dist con sot $f - chay buoc don file chay thu truoc" }
}

$src = (Resolve-Path $Dist).Path
$outDir = (Get-Location).Path
$base = [System.IO.Path]::GetFileNameWithoutExtension($Output)
& $iscc "/DAppVersion=$appVersion" "/DSourceDir=$src" "/O$outDir" "/F$base" "installer\SachDichPro.iss"
if ($LASTEXITCODE -ne 0) { throw "ISCC loi (exit $LASTEXITCODE)" }
if (-not (Test-Path $Output)) { throw "ISCC khong tao $Output" }

$bytes = [System.IO.File]::ReadAllBytes((Resolve-Path $Output).Path)
if ($bytes.Length -lt 50MB) { throw "$Output nho bat thuong ($($bytes.Length) byte) - thieu payload?" }
if ($bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) { throw "$Output khong phai file PE (thieu MZ)" }
# TRIAGE4 (wintest #6): Get-FileHash KHONG NHAN RA trong phien powershell 5.1
# cua buoc nay (CommandNotFoundException) du cung lenh chay duoc duoi pwsh 7
# (buoc [2]) va cac cmdlet Utility khac chay duoc duoi 5.1 o buoc [4b]/smoke.
# Co che da biet: pwsh 7 -> python (run_stage.py) -> powershell 5.1 thua huong
# PSModulePath cua pwsh 7, 5.1 nap nham ban Microsoft.PowerShell.Utility 7.0.0.0
# (powershellfaqs: "PowerShell 7 PSModulePath breaks Windows PowerShell 5.1").
# Tinh SHA-256 bang .NET (khong phu thuoc bat ky cmdlet nao) + ghi chan doan
# de lan chay sau chung minh/co bac co che nay.
$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $hash = ([System.BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "").ToLower()
} finally {
    $sha.Dispose()
    $bytes = $null
}
$gfh = Get-Command Get-FileHash -ErrorAction SilentlyContinue
$diag = "PSModulePath=$env:PSModulePath; Get-FileHash=$($gfh.Source)"
Write-Host "Chan doan TRIAGE4: $diag"
"$hash  $Output" | Out-File -FilePath "$Output.sha256" -Encoding ascii
$size = (Get-Item $Output).Length
Write-Host ("Setup: {0} ({1:N0} byte = {2:N2} MB), SHA-256 {3}" -f $Output, $size, ($size / 1MB), $hash)
exit 0
