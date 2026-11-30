# CI: kiem tra THAT file cai SachDichPro-Setup.exe tren Windows (v1.6.7).
#   powershell -ExecutionPolicy Bypass -File scripts\ci_installer_smoke.ps1 -Setup SachDichPro-Setup.exe
# Cac buoc (moi buoc sai -> exit 1, in ly do + log Setup):
#  1. Cai im lang cho RIENG user (/CURRENTUSER, khong UAC) vao thu muc mac dinh
#     %LOCALAPPDATA%\Programs\SachDichPro + /IMPORTFROM 1 ban portable gia:
#     exe, install-info.ini Mode=user, du lieu duoc chep sang, shortcut Start
#     menu, khoa go cai dat HKCU co DisplayVersion/Publisher/DisplayIcon.
#  2. Exe DA CAI: --paths-json (du lieu canh exe, kind=user, Tesseract goi kem
#     duoc dung khi may KHONG co Tesseract rieng), --offline-selftest, OCR vi.
#  3. App dang mo + chay Setup im lang: KHONG duoc hong ban cai (mutex).
#  4. Nang cap de len: du lieu giu nguyen, _internal cu bi thay sach.
#  5. Go cai dat im lang: chuong trinh + shortcut + khoa go bi xoa, du lieu GIU.
#  6. Cai lai -> du lieu cu duoc dung lai; go voi /PURGEDATA=1 -> xoa het.
#  7. Cai cho MOI user (/ALLUSERS, Program Files): du lieu o
#     %LOCALAPPDATA%\SachDichPro\data, Tesseract goi kem van tim thay; go.
param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [string]$Version = ""
)
$ErrorActionPreference = "Stop"
$AppId = "{02A604E6-1AE8-4197-B27E-C64E50503B2E}"
$UninstKey = "Software\Microsoft\Windows\CurrentVersion\Uninstall\${AppId}_is1"
$Setup = (Resolve-Path $Setup).Path
$work = Join-Path $env:RUNNER_TEMP "installer_smoke"
if (-not $env:RUNNER_TEMP) { $work = Join-Path $env:TEMP "installer_smoke" }
New-Item -ItemType Directory -Force -Path $work | Out-Null
$script:step = 0
$script:failed = $false

if (-not $Version) {
    $cfg = Get-Content "app\config.py" -Raw -Encoding utf8
    $Version = [regex]::Match($cfg, '(?m)^VERSION\s*=\s*"([^"]+)"').Groups[1].Value
}

function Fail([string]$msg) {
    Write-Host "[FAIL] $msg"
    Get-ChildItem $work -Filter "setup_*.log" -ErrorAction SilentlyContinue | ForEach-Object {
        Write-Host "----- $($_.Name) (cuoi) -----"
        Get-Content $_.FullName -Tail 60 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    }
    throw $msg
}

function Ok([string]$msg) { Write-Host "[OK] $msg" }

function Invoke-Setup([string[]]$extra, [string]$tag) {
    $log = Join-Path $work "setup_$tag.log"
    $argv = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/LOG=`"$log`"") + $extra
    Write-Host ">> Setup $($argv -join ' ')"
    $p = Start-Process -FilePath $Setup -ArgumentList $argv -PassThru
    if (-not $p.WaitForExit(600000)) {
        try { $p.Kill() } catch { }
        Fail "Setup ($tag) treo qua 600 s"
    }
    return $p.ExitCode
}

function Wait-Gone([string]$path, [int]$seconds) {
    for ($i = 0; $i -lt $seconds; $i++) {
        if (-not (Test-Path -LiteralPath $path)) { return $true }
        Start-Sleep -Seconds 1
    }
    return -not (Test-Path -LiteralPath $path)
}

function Invoke-Uninstall([string]$dir, [string[]]$extra, [string]$tag) {
    $unins = Join-Path $dir "unins000.exe"
    if (-not (Test-Path $unins)) { Fail "Thieu trinh go cai dat $unins" }
    $log = Join-Path $work "setup_uninst_$tag.log"
    $argv = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$log`"") + $extra
    Write-Host ">> Uninstall $($argv -join ' ')"
    $p = Start-Process -FilePath $unins -ArgumentList $argv -PassThru -Wait
    # Trinh go cai dat Inno tu chep minh ra %TEMP% roi chay lai ban chep
    # -> tien trinh dau thoat ngay; cho den khi exe + unins000 bien mat.
    if (-not (Wait-Gone (Join-Path $dir "SachDichPro.exe") 180)) { Fail "Go cai dat: SachDichPro.exe van con sau 180 s" }
    if (-not (Wait-Gone $unins 120)) { Fail "Go cai dat: unins000.exe van con sau 120 s" }
    Start-Sleep -Seconds 2
    return $p.ExitCode
}

function Get-Paths([string]$exe, [string]$tag) {
    $out = Join-Path $work "paths_$tag.json"
    Remove-Item $out -Force -ErrorAction SilentlyContinue
    $p = Start-Process -FilePath $exe -ArgumentList "--paths-json", "`"$out`"" -PassThru -Wait
    if ($p.ExitCode -ne 0 -or -not (Test-Path $out)) { Fail "$exe --paths-json loi (exit $($p.ExitCode))" }
    $raw = Get-Content $out -Raw -Encoding utf8
    Write-Host "paths[$tag] = $raw"
    return ($raw | ConvertFrom-Json)
}

function Test-UninstallKey([Microsoft.Win32.RegistryKey]$hive, [bool]$expected, [string]$tag) {
    $k = $hive.OpenSubKey($UninstKey)
    if ($expected) {
        if (-not $k) { Fail "[$tag] thieu khoa go cai dat $($hive.Name)\$UninstKey" }
        $dv = $k.GetValue("DisplayVersion"); $pub = $k.GetValue("Publisher")
        $icon = $k.GetValue("DisplayIcon"); $name = $k.GetValue("DisplayName")
        $k.Close()
        Write-Host "[$tag] Apps & Features: '$name' v$dv, Publisher='$pub', Icon='$icon'"
        if ($dv -ne $Version) { Fail "[$tag] DisplayVersion '$dv' khac VERSION '$Version'" }
        if (-not $pub) { Fail "[$tag] thieu Publisher" }
        if (-not $icon -or $icon -notlike "*SachDichPro.exe*") { Fail "[$tag] DisplayIcon sai: '$icon'" }
        if ($name -ne "SachDich Pro") { Fail "[$tag] DisplayName sai: '$name'" }
    } else {
        if ($k) { $k.Close(); Fail "[$tag] khoa go cai dat VAN CON sau khi go" }
    }
}

function Read-Mode([string]$dir) {
    $ini = Join-Path $dir "install-info.ini"
    if (-not (Test-Path $ini)) { return "" }
    $line = Get-Content $ini | Where-Object { $_ -match '^\s*Mode\s*=' } | Select-Object -First 1
    if (-not $line) { return "" }
    return ($line -split '=', 2)[1].Trim()
}

# Gia lap may NGUOI DUNG: khong co Tesseract cai rieng -> app phai dung ban
# goi kem trong thu muc cai. Runner co Tesseract (choco) -> doi ten tam thoi.
$hiddenTess = @()
function Hide-SystemTesseract {
    foreach ($d in @("$env:ProgramFiles\Tesseract-OCR", "${env:ProgramFiles(x86)}\Tesseract-OCR")) {
        if ($d -and (Test-Path $d)) {
            $to = "$d.ci-hidden"
            Rename-Item -LiteralPath $d -NewName (Split-Path $to -Leaf)
            $script:hiddenTess += , @($to, $d)
            Write-Host "Tam an Tesseract he thong: $d"
        }
    }
    $env:PATH = (($env:PATH -split ';') | Where-Object { $_ -and $_ -notmatch 'Tesseract' }) -join ';'
    Remove-Item Env:TESSDATA_PREFIX -ErrorAction SilentlyContinue
    Remove-Item Env:SACHDICH_TESSDATA_BEST -ErrorAction SilentlyContinue
}
function Restore-SystemTesseract {
    foreach ($pair in $script:hiddenTess) {
        if (Test-Path $pair[0]) { Rename-Item -LiteralPath $pair[0] -NewName (Split-Path $pair[1] -Leaf) }
    }
}

# TRIAGE4 (wintest #6): chep bo model offline da cache o goc repo vao thu
# muc model cua nguoi dung (<BASE_DIR>\offline_models). Xem ghi chu o
# Test-InstalledExe.
function Copy-OfflineModels([string]$destBase) {
    $src = Join-Path (Split-Path $PSScriptRoot -Parent) "offline_models"
    if (-not (Test-Path $src)) { Fail "Thieu $src - chay scripts/fetch_offline_models.py truoc khi smoke test" }
    $dst = Join-Path $destBase "offline_models"
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item -Recurse -Force (Join-Path $src "*") $dst
    Write-Host "Da chep model offline $src -> $dst"
}

function Test-InstalledExe([string]$dir, [string]$tag, [string]$expectBase) {    $exe = Join-Path $dir "SachDichPro.exe"
    $paths = Get-Paths $exe $tag
    if ($paths.version -ne $Version) { Fail "[$tag] exe bao version $($paths.version), can $Version" }
    if ([System.IO.Path]::GetFullPath($paths.base_dir).TrimEnd('\') -ne [System.IO.Path]::GetFullPath($expectBase).TrimEnd('\')) {
        Fail "[$tag] du lieu o '$($paths.base_dir)', can '$expectBase'"
    }
    if (-not $paths.tesseract -or -not ([System.IO.Path]::GetFullPath($paths.tesseract).StartsWith([System.IO.Path]::GetFullPath($dir), [System.StringComparison]::OrdinalIgnoreCase))) {
        Fail "[$tag] khong dung Tesseract goi kem trong thu muc cai (tim thay: '$($paths.tesseract)')"
    }
    Ok "[$tag] du lieu o $($paths.base_dir); Tesseract goi kem $($paths.tesseract)"
    # TRIAGE4 (wintest #6): N5 - mo hinh dich offline la download-on-demand,
    # Setup KHONG dong goi offline_models (.iss Excludes) nen exe vua cai that
    # su KHONG co model -> --offline-selftest dung la ok=false (khong phai
    # loi dong goi). De kiem THAT dich offline o ban da cai, gia lap nguoi
    # dung da tai model trong app: chep bo model da cache o goc repo vao thu
    # muc model cua nguoi dung (<BASE_DIR>\offline_models = user_models_dir)
    # TRUOC khi selftest. (.iss giu thu muc nay khi nang cap, chi xoa khi go
    # kem /PURGEDATA=1 - dung nhu du lieu nguoi dung.)
    Copy-OfflineModels $expectBase
    $out = Join-Path $work "offline_$tag.json"
    Remove-Item $out -Force -ErrorAction SilentlyContinue
    $p = Start-Process -FilePath $exe -ArgumentList "--offline-selftest", "`"$out`"" -PassThru -Wait
    if ($p.ExitCode -ne 0 -or -not (Test-Path $out)) { Fail "[$tag] --offline-selftest loi (exit $($p.ExitCode))" }
    $j = Get-Content $out -Raw -Encoding utf8 | ConvertFrom-Json
    if (-not $j.ok) { Fail "[$tag] dich offline trong exe da cai: ok=false" }
    Ok "[$tag] dich offline trong exe da cai: OK"
    python scripts/ci_exe_ocr_selftest.py --exe $exe --workdir (Join-Path $work "ocr_$tag") --case "vi=C:\Windows\Fonts\arial.ttf" --case "ja=C:\Windows\Fonts\YuGothM.ttc#0"
    if ($LASTEXITCODE -ne 0) { Fail "[$tag] OCR trong exe da cai KHONG dat" }
    Ok "[$tag] OCR vi (Tesseract goi kem) + ja (RapidOCR) trong exe da cai: dat"
}

$userDir = Join-Path $env:LOCALAPPDATA "Programs\SachDichPro"
$userLnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\SachDich Pro.lnk"
$allDir = Join-Path $env:ProgramFiles "SachDichPro"
$allLnk = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\SachDich Pro.lnk"
$allData = Join-Path $env:LOCALAPPDATA "SachDichPro\data"
$hkcu = [Microsoft.Win32.Registry]::CurrentUser
$hklm = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)

try {
    Hide-SystemTesseract
    $size = (Get-Item $Setup).Length
    Write-Host ("Setup: {0} ({1:N2} MB), version can {2}" -f $Setup, ($size / 1MB), $Version)
    if (Test-Path $userDir) { Fail "Runner da co $userDir truoc khi test - khong sach" }

    # --- 1. Cai rieng cho user + nhap du lieu tu ban portable gia ---------
    $portable = Join-Path $work "OldPortable\SachDichPro"
    New-Item -ItemType Directory -Force -Path (Join-Path $portable "projects\demo") | Out-Null
    Copy-Item "dist\SachDichPro\SachDichPro.exe" (Join-Path $portable "SachDichPro.exe")
    '{"ui_language": "vi", "ci_marker": "portable-import-ok"}' | Out-File (Join-Path $portable "settings.json") -Encoding utf8
    "du an cu" | Out-File (Join-Path $portable "projects\demo\note.txt") -Encoding utf8
    '{"until": 9999999999}' | Out-File (Join-Path $portable "provider_cooldown.json") -Encoding utf8
    $rc = Invoke-Setup @("/CURRENTUSER", "/IMPORTFROM=`"$portable`"") "user1"
    if ($rc -ne 0) { Fail "Cai rieng cho user: Setup exit $rc" }
    if (-not (Test-Path "$userDir\SachDichPro.exe")) { Fail "Khong co $userDir\SachDichPro.exe sau khi cai" }
    if ((Read-Mode $userDir) -ne "user") { Fail "install-info.ini Mode='$(Read-Mode $userDir)', can 'user'" }
    if (-not (Test-Path "$userDir\_internal")) { Fail "Thieu $userDir\_internal" }
    if (-not (Test-Path "$userDir\tesseract\tesseract.exe")) { Fail "Thieu Tesseract goi kem trong ban cai" }
    if (-not (Test-Path "$userDir\LICENSE.txt")) { Fail "Thieu LICENSE.txt (AGPL-3.0) trong ban cai" }
    $st = Get-Content "$userDir\settings.json" -Raw -ErrorAction SilentlyContinue
    if ($st -notmatch "portable-import-ok") { Fail "Khong nhap settings.json tu ban portable" }
    if (-not (Test-Path "$userDir\projects\demo\note.txt")) { Fail "Khong nhap projects\ tu ban portable" }
    if (Test-Path "$userDir\provider_cooldown.json") { Fail "Nhap nham provider_cooldown.json (khong duoc mang loi cu sang)" }
    if (-not (Test-Path "$portable\settings.json")) { Fail "Ban portable bi dong toi (phai giu nguyen)" }
    if (-not (Test-Path $userLnk)) { Fail "Thieu shortcut Start menu $userLnk" }
    Test-UninstallKey $hkcu $true "user"
    Ok "1. Cai rieng cho user (khong UAC) vao $userDir + nhap du lieu portable + Start menu + Apps & Features"

    # --- 2. Exe da cai chay that ------------------------------------------
    Test-InstalledExe $userDir "user" $userDir
    Ok "2. Exe da cai: du lieu canh exe, Tesseract goi kem, dich offline, OCR"

    # --- 3. App dang mo + Setup im lang -----------------------------------
    Remove-Item "$userDir\.sachdich_started" -Force -ErrorAction SilentlyContinue
    $app = Start-Process -FilePath "$userDir\SachDichPro.exe" -PassThru
    $up = $false
    for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Seconds 2; if (Test-Path "$userDir\.sachdich_started") { $up = $true; break }; if ($app.HasExited) { break } }
    if (-not $up) { try { Stop-Process -Id $app.Id -Force } catch { }; Fail "App da cai khong mo duoc GUI (khong co .sachdich_started)" }
    $rcBusy = Invoke-Setup @("/CURRENTUSER") "busy"
    $stillUp = -not $app.HasExited
    Write-Host "Setup im lang khi app dang mo: exit $rcBusy; app van chay: $stillUp"
    try { Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue } catch { }
    Start-Sleep -Seconds 3
    Remove-Item "$userDir\.sachdich_started" -Force -ErrorAction SilentlyContinue
    if ($rcBusy -eq 0 -and $stillUp) {
        # Setup bao thanh cong trong khi app van mo: chi chap nhan neu ban cai
        # van nguyen ven (Restart Manager da xu ly); kiem lai exe.
        Write-Host "Setup bao thanh cong khi app mo - kiem lai ban cai"
    }
    $p2 = Get-Paths "$userDir\SachDichPro.exe" "after_busy"
    if ($p2.version -ne $Version) { Fail "Ban cai hong sau khi chay Setup luc app dang mo" }
    Ok "3. Setup chay khi app dang mo: exit $rcBusy, ban cai van nguyen ven"

    # --- 4. Nang cap de len: du lieu giu, _internal cu thay sach ----------
    "giu toi" | Out-File "$userDir\projects\demo\keep.txt" -Encoding utf8
    "rac ban cu" | Out-File "$userDir\_internal\ci_stale_file.txt" -Encoding utf8
    $rc = Invoke-Setup @("/CURRENTUSER") "upgrade"
    if ($rc -ne 0) { Fail "Nang cap de len: Setup exit $rc" }
    if (-not (Test-Path "$userDir\projects\demo\keep.txt")) { Fail "Nang cap lam MAT du lieu projects\" }
    if ((Get-Content "$userDir\settings.json" -Raw) -notmatch "portable-import-ok") { Fail "Nang cap lam mat/ghi de settings.json" }
    if (Test-Path "$userDir\_internal\ci_stale_file.txt") { Fail "Nang cap khong xoa _internal cu" }
    $keys = @($hkcu.OpenSubKey("Software\Microsoft\Windows\CurrentVersion\Uninstall").GetSubKeyNames() | Where-Object { $_ -like "*02A604E6*" })
    if ($keys.Count -ne 1) { Fail "Sau nang cap co $($keys.Count) dong go cai dat (can 1)" }
    Ok "4. Nang cap de len: du lieu giu nguyen, _internal cu thay sach, 1 dong Apps & Features"

    # --- 5. Go cai dat im lang: giu du lieu -------------------------------
    $rc = Invoke-Uninstall $userDir @() "keep"
    Write-Host "Go cai dat (giu du lieu): exit $rc"
    if (-not (Test-Path "$userDir\settings.json")) { Fail "Go cai dat XOA settings.json (phai giu)" }
    if (-not (Test-Path "$userDir\projects\demo\keep.txt")) { Fail "Go cai dat XOA projects\ (phai giu)" }
    if (Test-Path "$userDir\_internal") { Fail "Go cai dat con sot _internal" }
    if (Test-Path "$userDir\install-info.ini") { Fail "Go cai dat con sot install-info.ini" }
    if (Test-Path $userLnk) { Fail "Go cai dat con sot shortcut Start menu" }
    Test-UninstallKey $hkcu $false "user-uninstalled"
    Ok "5. Go cai dat: chuong trinh + shortcut + Apps & Features da xoa, du lieu nguoi dung GIU nguyen"

    # --- 6. Cai lai dung lai du lieu; go /PURGEDATA=1 xoa het -------------
    $rc = Invoke-Setup @("/CURRENTUSER") "reinstall"
    if ($rc -ne 0) { Fail "Cai lai: Setup exit $rc" }
    if ((Get-Content "$userDir\settings.json" -Raw) -notmatch "portable-import-ok") { Fail "Cai lai khong dung lai du lieu cu" }
    $rc = Invoke-Uninstall $userDir @("/PURGEDATA=1") "purge"
    if (-not (Wait-Gone $userDir 30)) { Fail "/PURGEDATA=1: $userDir van con: $((Get-ChildItem $userDir -Recurse -Name) -join ', ')" }
    if (Test-Path (Join-Path $env:LOCALAPPDATA "SachDichPro")) { Fail "/PURGEDATA=1: %LOCALAPPDATA%\SachDichPro van con" }
    Test-UninstallKey $hkcu $false "user-purged"
    Ok "6. Cai lai dung lai du lieu cu; go /PURGEDATA=1 xoa sach"

    # --- 7. Cai cho moi user (Program Files) ------------------------------
    $rc = Invoke-Setup @("/ALLUSERS") "all"
    if ($rc -ne 0) { Fail "Cai cho moi user: Setup exit $rc" }
    if (-not (Test-Path "$allDir\SachDichPro.exe")) { Fail "Khong co $allDir\SachDichPro.exe" }
    if ((Read-Mode $allDir) -ne "all") { Fail "install-info.ini Mode='$(Read-Mode $allDir)', can 'all'" }
    if (-not (Test-Path $allLnk)) { Fail "Thieu shortcut Start menu chung $allLnk" }
    Test-UninstallKey $hklm $true "all"
    Test-InstalledExe $allDir "all" $allData
    if (Test-Path "$allDir\settings.json") { Fail "Ban cai moi user ghi du lieu vao Program Files" }
    $rc = Invoke-Uninstall $allDir @() "all"
    if (Test-Path "$allDir\SachDichPro.exe") { Fail "Go ban moi user: exe van con" }
    Test-UninstallKey $hklm $false "all-uninstalled"
    if (-not (Test-Path $allData)) { Fail "Go ban moi user XOA du lieu %LOCALAPPDATA% (phai giu)" }
    Ok "7. Cai cho moi user: Program Files, du lieu o $allData, Tesseract goi kem, go giu du lieu"
}
catch {
    $script:failed = $true
    Write-Host "LOI: $($_.Exception.Message)"
}
finally {
    Restore-SystemTesseract
}
if ($script:failed) { exit 1 }
Write-Host "DAT: file cai SachDichPro-Setup.exe $Version qua 7 buoc kiem tra that tren Windows"
exit 0
