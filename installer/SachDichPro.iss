; SachDich Pro - file cai dat Windows (Inno Setup 6.3+, mien phi).
;
; Build (CI .github/workflows/build-windows.yml, hoac tay tren Windows):
;   ISCC.exe /DAppVersion=1.6.7 /DSourceDir=..\dist\SachDichPro /O.. installer\SachDichPro.iss
; -> SachDichPro-Setup.exe
;
; Thiet ke:
; - Mac dinh cai RIENG cho user, KHONG can quyen quan tri:
;   %LOCALAPPDATA%\Programs\SachDichPro ({autopf} o che do "lowest"). Updater
;   trong app ghi duoc vao day nen tu cap nhat im lang.
;   Hop thoai dau tien cho chon "cai cho moi user" (Program Files, can UAC) -
;   khi do app de du lieu o %LOCALAPPDATA%\SachDichPro\data (app/config.py).
; - Ghi {app}\install-info.ini ([Install] Mode=user|all): app doc file nay
;   (app/update.py install_kind) de biet la ban cai -> cap nhat bang Setup moi
;   (/VERYSILENT) thay vi doi thu muc nhu ban ZIP portable.
; - Go cai dat GIU du lieu nguoi dung (cai dat, bo nho dich, tu vung, du an,
;   file da dich, mo hinh offline da tai) tru khi user chon xoa (hoi, mac dinh
;   "Khong"); go im lang thi luon giu, tru khi co /PURGEDATA=1.
; - Cai de len ban cu (cung AppId): giu nguyen du lieu, chi thay file chuong
;   trinh (xoa {app}\_internal cu truoc de khong lan DLL/module cu).
; - App dang mo: AppMutex (run.py giu mutex) -> Setup bao dong app truoc.
; - Khong co chung chi ky so (ton tien) -> SmartScreen se hoi lan dau
;   ("More info" -> "Run anyway") - ghi ro trong README + ghi chu phat hanh.

#define AppName "SachDich Pro"
#define AppExeName "SachDichPro.exe"
; PHAI khop app/update.py APP_MUTEX_NAME (tests/test_installer.py kiem tra).
#define AppMutexName "SachDichPro_AppMutex"

#ifndef AppVersion
  #error Thieu /DAppVersion=x.y.z (lay tu VERSION trong app/config.py)
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\SachDichPro"
#endif

[Setup]
; AppId KHONG BAO GIO doi: Windows nhan ban cai cu/moi la cung 1 ung dung
; (nang cap de len, 1 dong trong Apps & Features).
AppId={{02A604E6-1AE8-4197-B27E-C64E50503B2E}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SachDich Pro (nhl00000000)
AppPublisherURL=https://github.com/nhl00000000/SachDichPro
AppSupportURL=https://github.com/nhl00000000/SachDichPro/issues
AppUpdatesURL=https://github.com/nhl00000000/SachDichPro/releases
AppCopyright=SachDich Pro - AGPL-3.0
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup
DefaultDirName={autopf}\SachDichPro
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputDir=..
OutputBaseFilename=SachDichPro-Setup
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
ShowLanguageDialog=yes
LanguageDetectionMethod=none
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
AppMutex={#AppMutexName},Global\{#AppMutexName}
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
#if FileExists(SourcePath + "..\assets\icon.ico")
SetupIconFile=..\assets\icon.ico
#endif

[Languages]
; Tieng Viet dung dau = ngon ngu chon san. Vietnamese.isl: ban dich khong
; chinh thuc tu kho jrsoftware/issrc (Files/Languages/Unofficial, giay phep
; Inno Setup - xem Languages\INNO-SETUP-LICENSE.txt). Default.isl dat truoc
; de neu thieu chuoi nao thi dung chuoi tieng Anh, khong loi build.
Name: "vi"; MessagesFile: "compiler:Default.isl,Languages\Vietnamese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
vi.RemoveDataQuestion=Xóa luôn dữ liệu của bạn?%n%nGồm: cài đặt, bộ nhớ dịch, từ vựng, dự án, các file đã dịch trong thư mục exports và mô hình dịch offline đã tải (có thể hơn 1 GB).%n%nChọn "No/Không" để giữ lại - cài lại sau là dùng tiếp ngay.
en.RemoveDataQuestion=Also delete your data?%n%nThis includes settings, translation memory, vocabulary, projects, translated files in the exports folder and downloaded offline translation models (may be over 1 GB).%n%nChoose "No" to keep them - reinstalling later picks them up again.
fr.RemoveDataQuestion=Supprimer aussi vos données ?%n%nCela comprend les paramètres, la mémoire de traduction, le vocabulaire, les projets, les fichiers traduits du dossier exports et les modèles de traduction hors ligne téléchargés (parfois plus de 1 Go).%n%nChoisissez « Non » pour les garder - une réinstallation les retrouve.
vi.ImportQuestion=Tìm thấy bản SachDich Pro dạng thư mục (giải nén ZIP) cũ tại:%n%1%n%nChép cài đặt, bộ nhớ dịch, từ vựng, dự án, các file đã dịch (exports) và mô hình offline đã tải sang bản cài đặt mới?%nBản cũ được giữ nguyên, không bị xóa.
en.ImportQuestion=An older folder (ZIP) copy of SachDich Pro was found at:%n%1%n%nCopy its settings, translation memory, vocabulary, projects, translated files (exports) and downloaded offline models into the new installation?%nThe old copy is left untouched.
fr.ImportQuestion=Une ancienne copie dossier (ZIP) de SachDich Pro a été trouvée dans :%n%1%n%nCopier ses paramètres, sa mémoire de traduction, son vocabulaire, ses projets, ses fichiers traduits (exports) et ses modèles hors ligne dans la nouvelle installation ?%nL'ancienne copie n'est pas modifiée.
vi.ImportStatus=Đang chép dữ liệu từ bản cũ...
en.ImportStatus=Copying data from the old copy...
fr.ImportStatus=Copie des données de l'ancienne copie...
vi.StaleStagingDisarmed=Bản ZIP cũ tại:%n%1%ncó một bản cập nhật đã tải sẵn nhưng chưa cài. Trình cập nhật của bản cũ có thể XÓA dữ liệu nằm cạnh file exe khi cài bản đó, nên Setup đã vô hiệu hóa nó (chỉ đổi tên thành%n%2%n- không xóa gì).%n%nTừ nay hãy cập nhật bằng SachDichPro-Setup.exe.
en.StaleStagingDisarmed=The old ZIP copy at:%n%1%nhas an update that was downloaded but not installed. The old copy's updater can DELETE the data next to the exe when it installs that update, so Setup disabled it (renamed only, to%n%2%n- nothing was deleted).%n%nPlease update with SachDichPro-Setup.exe from now on.
fr.StaleStagingDisarmed=L'ancienne copie ZIP dans :%n%1%ncontient une mise à jour téléchargée mais pas installée. Le programme de mise à jour de l'ancienne copie peut SUPPRIMER les données situées à côté de l'exe en l'installant ; Setup l'a donc désactivée (simplement renommée en%n%2%n- rien n'a été supprimé).%n%nMettez désormais à jour avec SachDichPro-Setup.exe.
vi.StaleStagingFailed=Bản ZIP cũ tại:%n%1%ncó một bản cập nhật đã tải sẵn nhưng Setup KHÔNG vô hiệu hóa được (thư mục đang bị khóa).%n%nĐỪNG bấm nút "đã tải bản mới, bấm để cài" trong bản cũ: trình cập nhật cũ có thể xóa dữ liệu nằm cạnh file exe. Dữ liệu của bạn đã được chép sang bản cài đặt này.
en.StaleStagingFailed=The old ZIP copy at:%n%1%nhas a downloaded update that Setup could NOT disable (the folder is locked).%n%nDo NOT click "update downloaded, click to install" in the old copy: its old updater can delete the data next to the exe. Your data has been copied into this installation.
fr.StaleStagingFailed=L'ancienne copie ZIP dans :%n%1%ncontient une mise à jour téléchargée que Setup n'a PAS pu désactiver (dossier verrouillé).%n%nNe cliquez PAS sur « mise à jour téléchargée, cliquer pour installer » dans l'ancienne copie : son ancien programme de mise à jour peut supprimer les données à côté de l'exe. Vos données ont été copiées dans cette installation.
vi.OldBackupRecovered=Tìm thấy dữ liệu trong thư mục sao lưu do trình cập nhật cũ để lại:%n%1%n%nĐã chép sang bản cài đặt (không ghi đè dữ liệu đang có). File trùng tên được để riêng ở:%n%2%nThư mục sao lưu được giữ nguyên.
en.OldBackupRecovered=Data was found in a backup folder left by the old updater:%n%1%n%nIt was copied into the installation (existing data was not overwritten). Files with the same name were put aside in:%n%2%nThe backup folder is left untouched.
fr.OldBackupRecovered=Des données ont été trouvées dans un dossier de sauvegarde laissé par l'ancien programme de mise à jour :%n%1%n%nElles ont été copiées dans l'installation (les données existantes ne sont pas écrasées). Les fichiers de même nom sont mis à part dans :%n%2%nLe dossier de sauvegarde n'est pas modifié.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Nang cap: bo thu vien cua ban cu truoc khi chep ban moi (PyInstaller
; _internal: module/DLL cu con sot lai co the bi nap nham). Du lieu nguoi
; dung KHONG nam trong _internal nen khong bi dong toi.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; Toan bo ban dong goi PyInstaller (exe + _internal + tesseract + mo hinh).
; Excludes (bat dau bang "\" = chi o goc dist): file lam viec ma smoke
; test CI co the tao canh exe - khong bao gio dong goi du lieu cua may build.
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "\exports,\projects,\translate_cache.db,\vocab.db,\settings.json,\sachdich.log,\.sachdich_started,\.sachdich_error,\install-info.ini,\provider_cooldown.json,\google-browser,\offline_models"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[INI]
Filename: "{app}\install-info.ini"; Section: "Install"; Key: "Mode"; String: "{code:GetInstallMode}"
Filename: "{app}\install-info.ini"; Section: "Install"; Key: "Version"; String: "{#AppVersion}"

[UninstallDelete]
Type: files; Name: "{app}\install-info.ini"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  PurgeData: Boolean;
  { H8: thu muc .old cua updater ZIP cu da duoc chep (rong = khong co). }
  OldBackupUsed: String;

{ /TEN=gia tri tren dong lenh (khong phan biet hoa thuong, bo dau ngoac kep).
  Tu viet thay vi hang so param: de dung duoc ca trong trinh go cai dat. }
function CmdParam(const Name: String): String;
var
  I: Integer;
  P, Prefix: String;
begin
  Result := '';
  Prefix := '/' + Uppercase(Name) + '=';
  for I := 1 to ParamCount do
  begin
    P := ParamStr(I);
    if Pos(Prefix, Uppercase(P)) = 1 then
    begin
      Result := Copy(P, Length(Prefix) + 1, Length(P));
      if (Length(Result) >= 2) and (Result[1] = '"') then
        Result := Copy(Result, 2, Length(Result) - 2);
      Exit;
    end;
  end;
end;

function GetInstallMode(Param: String): String;
begin
  if IsAdminInstallMode then
    Result := 'all'
  else
    Result := 'user';
end;

{ Thu muc du lieu ma app se dung - khop app/config.py app_dir(). }
function DataDir: String;
begin
  if IsAdminInstallMode then
    Result := ExpandConstant('{localappdata}\SachDichPro\data')
  else
    Result := ExpandConstant('{app}');
end;

function SameDir(const A, B: String): Boolean;
begin
  Result := CompareText(RemoveBackslashUnlessRoot(A), RemoveBackslashUnlessRoot(B)) = 0;
end;

{ H8: thu muc phu do updater cua ban ZIP cu tao canh thu muc X:
  X.update (ban moi da tai san - staging) va X.old (ban sao luu khi doi cho).
  Updater v1.6.5 doi X -> X.old, dat ban staged vao X roi XOA X.old (ca du
  lieu nguoi dung) -> Setup v1.6.7 vo hieu hoa staging cu + cuu du lieu .old. }
function EndsWithText(const S, Suffix: String): Boolean;
begin
  Result := (Length(S) >= Length(Suffix))
    and (CompareText(Copy(S, Length(S) - Length(Suffix) + 1, Length(Suffix)), Suffix) = 0);
end;

function IsUpdaterSideDir(const Name: String): Boolean;
begin
  Result := EndsWithText(Name, '.old') or (Pos('.update', Lowercase(Name)) > 0);
end;

function StripOldSuffix(const Dir: String): String;
begin
  Result := RemoveBackslashUnlessRoot(Dir);
  if EndsWithText(Result, '.old') then
    Result := Copy(Result, 1, Length(Result) - 4);
end;

function HasUserData(const Dir: String): Boolean;
begin
  Result := FileExists(AddBackslash(Dir) + 'settings.json')
    or FileExists(AddBackslash(Dir) + 'translate_cache.db')
    or FileExists(AddBackslash(Dir) + 'vocab.db')
    or DirExists(AddBackslash(Dir) + 'projects')
    or DirExists(AddBackslash(Dir) + 'exports');
end;

{ Ban portable cu = thu muc co exe + settings.json, KHONG phai ban cai. }
function IsPortableCopy(const Dir: String): Boolean;
begin
  Result := (Dir <> '') and DirExists(Dir)
    and FileExists(AddBackslash(Dir) + '{#AppExeName}')
    and FileExists(AddBackslash(Dir) + 'settings.json')
    and (not FileExists(AddBackslash(Dir) + 'install-info.ini'))
    and (not SameDir(Dir, ExpandConstant('{app}')));
end;

{ H8: Old = thu muc X.old do updater cu de lai -> Old neu con du lieu nguoi dung
  (va khong phai ban cai), nguoc lai rong. }
function ResolvePortableOld(const Old: String): String;
begin
  Result := '';
  if DirExists(Old) and HasUserData(Old)
    and (not FileExists(AddBackslash(Old) + 'install-info.ini'))
    and (not SameDir(Old, ExpandConstant('{app}'))) then
    Result := RemoveBackslashUnlessRoot(Old);
end;

{ Tim thu muc con ten SachDichPro* trong Parent (vd "SachDichPro-Windows (5)"
  - ten Windows tu dat khi giai nen ZIP tai nhieu lan). }
function FindPortableIn(const Parent: String): String;
var
  FR: TFindRec;
  Dir: String;
begin
  Result := '';
  if FindFirst(AddBackslash(Parent) + 'SachDichPro*', FR) then
  begin
    try
      repeat
        { X.old / X.update duoc xu ly qua thu muc chinh X (ResolvePortable); X.old
          chi tu dung khi X khong con (updater cu lan lai hong giua chung). }
        Dir := AddBackslash(Parent) + FR.Name;
        if ((FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) and EndsWithText(FR.Name, '.old')
          and (not DirExists(StripOldSuffix(Dir))) and (ResolvePortableOld(Dir) <> '') then
          Result := Dir
        else if ((FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) and (not IsUpdaterSideDir(FR.Name)) then
        begin
          if IsPortableCopy(Dir) or (ResolvePortableOld(Dir + '.old') <> '') then
            Result := Dir
          else if IsPortableCopy(AddBackslash(Dir) + 'SachDichPro') then
            Result := AddBackslash(Dir) + 'SachDichPro';
        end;
      until (Result <> '') or (not FindNext(FR));
    finally
      FindClose(FR);
    end;
  end;
end;

function FindPortableCopy: String;
var
  Cands: array of String;
  I: Integer;
begin
  Result := '';
  { H8: v1.6.7+ ZIP ten "SachDichPro-Windows-portable.zip" -> Windows
    "Extract All" giai nen vao thu muc "SachDichPro-Windows-portable". }
  SetArrayLength(Cands, 8);
  Cands[0] := ExpandConstant('{%USERPROFILE}\SachDichPro');
  Cands[1] := ExpandConstant('{userdesktop}\SachDichPro');
  Cands[2] := ExpandConstant('{userdesktop}\SachDichPro-Windows');
  Cands[3] := ExpandConstant('{%USERPROFILE}\Downloads\SachDichPro');
  Cands[4] := ExpandConstant('{%USERPROFILE}\Downloads\SachDichPro-Windows');
  Cands[5] := ExpandConstant('{userdocs}\SachDichPro');
  Cands[6] := ExpandConstant('{userdesktop}\SachDichPro-Windows-portable');
  Cands[7] := ExpandConstant('{%USERPROFILE}\Downloads\SachDichPro-Windows-portable');
  for I := 0 to GetArrayLength(Cands) - 1 do
    if IsPortableCopy(Cands[I]) or (ResolvePortableOld(Cands[I] + '.old') <> '') then
    begin
      Result := Cands[I];
      Exit;
    end;
  Result := FindPortableIn(ExpandConstant('{%USERPROFILE}\Downloads'));
  if Result = '' then
    Result := FindPortableIn(ExpandConstant('{userdesktop}'));
  if Result = '' then
    Result := FindPortableIn(ExpandConstant('{%USERPROFILE}'));
end;

{ Chep cay thu muc, KHONG ghi de file da co o dich. }
procedure CopyTree(const Src, Dst: String);
var
  FR: TFindRec;
  S, D: String;
  Ok: Boolean;
begin
  ForceDirectories(Dst);
  if FindFirst(AddBackslash(Src) + '*', FR) then
  begin
    try
      repeat
        if (FR.Name <> '.') and (FR.Name <> '..') then
        begin
          S := AddBackslash(Src) + FR.Name;
          D := AddBackslash(Dst) + FR.Name;
          if (FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
            CopyTree(S, D)
          else if not FileExists(D) then
          begin
            Ok := FileCopy(S, D, True);
            if not Ok then
              Log('Import: khong chep duoc ' + S);
          end;
        end;
      until not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;

procedure ImportItem(const Src, Dst, Name: String);
var
  S, D: String;
  Ok: Boolean;
begin
  S := AddBackslash(Src) + Name;
  D := AddBackslash(Dst) + Name;
  if DirExists(S) then
    CopyTree(S, D)
  else if FileExists(S) and (not FileExists(D)) then
  begin
    Ok := FileCopy(S, D, True);
    if not Ok then
      Log('Import: khong chep duoc ' + S);
  end;
end;

{ N5 (v1.6.7): mo hinh dich offline KHONG con dong goi. Ban cu (v1.6.6) co goi
  en_vi/vi_en nam trong <ban cu>\_internal\offline_models - [InstallDelete] xoa
  thu muc _internal cua ban cai nen PHAI giu chung truoc: tung thu muc mo hinh chua co o
  <du lieu>\offline_models thi CHUYEN (cung o dia) hoac CHEP sang. Mo hinh da
  co o dich KHONG bi ghi de. MoveAllowed=False (nhap tu ban ZIP cu): chi CHEP,
  ban cu giu nguyen. }
procedure KeepBundledModels(const OldRoot, Dst: String; MoveAllowed: Boolean);
var
  FR: TFindRec;
  Src, S, D: String;
begin
  Src := AddBackslash(OldRoot) + '_internal\offline_models';
  if not DirExists(Src) then
    Exit;
  ForceDirectories(AddBackslash(Dst) + 'offline_models');
  if FindFirst(AddBackslash(Src) + '*', FR) then
  begin
    try
      repeat
        if (FR.Name <> '.') and (FR.Name <> '..') and
           ((FR.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) then
        begin
          S := AddBackslash(Src) + FR.Name;
          D := AddBackslash(Dst) + 'offline_models\' + FR.Name;
          if DirExists(D) then
            Log('N5: giu mo hinh da co ' + D + ' (khong ghi de)')
          else if MoveAllowed and RenameFile(S, D) then
            Log('N5: da chuyen mo hinh cu ' + S + ' -> ' + D)
          else
          begin
            CopyTree(S, D);
            Log('N5: da chep mo hinh cu ' + S + ' -> ' + D);
          end;
        end;
      until not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;

{ Chay TRUOC [InstallDelete] (xoa thu muc _internal): giu mo hinh dong goi cu. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  KeepBundledModels(ExpandConstant('{app}'), DataDir, True);
end;

{ H8: thu muc X (hoac chinh X.old) -> ban portable dung de nhap, rong = khong co.
  X khong con day du (updater cu lan lai that bai) ma X.old con du lieu -> X.old. }
function ResolvePortable(const Src: String): String;
var
  Old: String;
begin
  Result := '';
  if IsPortableCopy(Src) then
  begin
    Result := RemoveBackslashUnlessRoot(Src);
    Exit;
  end;
  Old := ResolvePortableOld(StripOldSuffix(Src) + '.old');
  if Old <> '' then
  begin
    Log('H8: ' + Src + ' khong phai ban portable day du; dung thu muc sao luu ' + Old);
    Result := Old;
  end;
end;

{ H8: vo hieu hoa ban cap nhat da tai san canh ban ZIP cu (X.update): updater
  CU (v1.6.5) cai no bang cach xoa X.old = xoa du lieu nguoi dung. Chi DOI TEN
  (khong xoa): thu muc -> X.update.disabled-by-setup; khoa thu muc thi doi ten
  file dau staged-version.txt. Tra ve: 0 = khong co staging, 1 = da vo hieu
  hoa, 2 = KHONG vo hieu hoa duoc. }
function DisarmStaleStaging(const PortableDir: String; var Target: String): Integer;
var
  Staging, Marker: String;
begin
  Result := 0;
  Staging := StripOldSuffix(PortableDir) + '.update';
  Target := '';
  if not DirExists(Staging) then
    Exit;
  Target := Staging + '.disabled-by-setup';
  if DirExists(Target) or FileExists(Target) then
    Target := Target + '-' + GetDateTimeString('yyyymmddhhnnss', #0, #0);
  if RenameFile(Staging, Target) then
  begin
    Log('H8: da vo hieu hoa ban cap nhat cu da tai san: ' + Staging + ' -> ' + Target);
    Result := 1;
    Exit;
  end;
  Marker := AddBackslash(Staging) + 'staged-version.txt';
  Target := Marker + '.disabled-by-setup';
  if (not FileExists(Marker)) or RenameFile(Marker, Target) then
  begin
    Log('H8: khong doi ten duoc ' + Staging + '; da doi ten file dau -> ' + Target);
    Result := 1;
    Exit;
  end;
  Log('H8: KHONG vo hieu hoa duoc ban cap nhat cu da tai san: ' + Staging);
  Target := Staging;
  Result := 2;
end;

{ H8: chep du lieu tu X.old (updater cu de lai) - KHONG ghi de du lieu dang co:
  file trung ten (settings/bo nho dich/tu vung) de rieng o Dst\recovered-from-old,
  thu muc (projects/exports/...) chi them file chua co. }
procedure ImportBackupFile(const Old, Dst, Name: String);
var
  S, D, R: String;
begin
  S := AddBackslash(Old) + Name;
  if not FileExists(S) then
    Exit;
  D := AddBackslash(Dst) + Name;
  if not FileExists(D) then
  begin
    if not FileCopy(S, D, True) then
      Log('Import .old: khong chep duoc ' + S);
    Exit;
  end;
  R := AddBackslash(Dst) + 'recovered-from-old';
  ForceDirectories(R);
  if not FileExists(AddBackslash(R) + Name) then
    if not FileCopy(S, AddBackslash(R) + Name, True) then
      Log('Import .old: khong chep duoc ' + S);
end;

procedure ImportBackup(const Old, Dst: String);
begin
  Log('H8: chep them du lieu tu thu muc sao luu cua updater cu: ' + Old + ' -> ' + Dst);
  OldBackupUsed := Old;
  ImportBackupFile(Old, Dst, 'settings.json');
  ImportBackupFile(Old, Dst, 'translate_cache.db');
  ImportBackupFile(Old, Dst, 'vocab.db');
  ImportItem(Old, Dst, 'projects');
  ImportItem(Old, Dst, 'exports');
  ImportItem(Old, Dst, 'offline_models');
  ImportItem(Old, Dst, 'fonts');
end;

{ Chi chep du lieu NGUOI DUNG. Khong chep file chan nha cung cap (cooldown),
  ho so trinh duyet, log - de ban moi bat dau sach, khong mang loi cu sang. }
procedure DoImport(const Src, Dst: String);
begin
  Log('Import du lieu tu ban portable: ' + Src + ' -> ' + Dst);
  if not WizardSilent then
    WizardForm.StatusLabel.Caption := CustomMessage('ImportStatus');
  ForceDirectories(Dst);
  ImportItem(Src, Dst, 'settings.json');
  ImportItem(Src, Dst, 'translate_cache.db');
  ImportItem(Src, Dst, 'vocab.db');
  ImportItem(Src, Dst, 'projects');
  { H8: ca file da dich (exports) - nguoi dung ban ZIP cu len bang Setup
    khong duoc thieu thu gi; chep khong ghi de file da co. }
  ImportItem(Src, Dst, 'exports');
  ImportItem(Src, Dst, 'offline_models');
  { N5: goi en_vi/vi_en dong goi trong _internal cua ban ZIP cu (v1.6.6). }
  KeepBundledModels(Src, Dst, False);
  ImportItem(Src, Dst, 'fonts');
  { H8: updater cu doi cho do dang / lan lai hong -> du lieu con trong X.old. }
  if (not EndsWithText(Src, '.old')) and DirExists(Src + '.old') and HasUserData(Src + '.old') then
    ImportBackup(Src + '.old', Dst);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Src, Given, Dst, Disabled: String;
  HasData: Boolean;
  Disarm: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  Dst := DataDir;
  OldBackupUsed := '';
  { Da co du lieu (nang cap / cai lai) -> khong nhap de len, nhung VAN vo hieu
    hoa ban cap nhat cu da tai san canh ban ZIP cu (H8). }
  HasData := FileExists(AddBackslash(Dst) + 'settings.json');
  Given := CmdParam('IMPORTFROM');
  Src := Given;
  if (Src = '') and (not WizardSilent) then
    Src := FindPortableCopy;
  if Src = '' then
    Exit;
  Src := ResolvePortable(Src);
  if Src = '' then
  begin
    Log('IMPORTFROM khong phai ban portable SachDich Pro: ' + Given);
    Exit;
  end;
  if not HasData then
  begin
    if Given <> '' then
      DoImport(Src, Dst)
    else if MsgBox(FmtMessage(CustomMessage('ImportQuestion'), [Src]), mbConfirmation, MB_YESNO) = IDYES then
      DoImport(Src, Dst);
  end;
  { Vo hieu hoa SAU khi da chep du lieu (du ban chon khong nhap). }
  Disarm := DisarmStaleStaging(Src, Disabled);
  if WizardSilent then
    Exit;
  if Disarm = 1 then
    MsgBox(FmtMessage(CustomMessage('StaleStagingDisarmed'), [StripOldSuffix(Src), Disabled]), mbInformation, MB_OK)
  else if Disarm = 2 then
    MsgBox(FmtMessage(CustomMessage('StaleStagingFailed'), [StripOldSuffix(Src)]), mbError, MB_OK);
  if OldBackupUsed <> '' then
    MsgBox(FmtMessage(CustomMessage('OldBackupRecovered'), [OldBackupUsed, AddBackslash(Dst) + 'recovered-from-old']), mbInformation, MB_OK);
end;

function InitializeUninstall: Boolean;
begin
  Result := True;
  PurgeData := CmdParam('PURGEDATA') = '1';
end;

procedure DeleteKnownData(const Dir: String);
begin
  DeleteFile(AddBackslash(Dir) + 'settings.json');
  DeleteFile(AddBackslash(Dir) + 'translate_cache.db');
  DeleteFile(AddBackslash(Dir) + 'vocab.db');
  DeleteFile(AddBackslash(Dir) + 'sachdich.log');
  DelTree(AddBackslash(Dir) + 'projects', True, True, True);
  DelTree(AddBackslash(Dir) + 'exports', True, True, True);
  DelTree(AddBackslash(Dir) + 'offline_models', True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppDir: String;
begin
  { (D) tu dich tiep: go dang ky mo lai sau khoi dong lai (HKCU Run, ten PHAI khop
    app/auto_resume.py RUN_VALUE) - go ca khi giu du lieu. Khong co san -> bo qua. }
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'SachDichProResume');
  if (CurUninstallStep = usUninstall) and (not PurgeData) and (not UninstallSilent) then
    PurgeData := MsgBox(CustomMessage('RemoveDataQuestion'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
  if (CurUninstallStep = usPostUninstall) and PurgeData then
  begin
    AppDir := ExpandConstant('{app}');
    { Chi xoa ca thu muc khi ten dung la SachDichPro (user co the da chon cai
      vao 1 thu muc chung) - con lai chi xoa dung cac muc du lieu cua app. }
    if CompareText(ExtractFileName(RemoveBackslashUnlessRoot(AppDir)), 'SachDichPro') = 0 then
      DelTree(AppDir, True, True, True)
    else
      DeleteKnownData(AppDir);
    DelTree(ExpandConstant('{localappdata}\SachDichPro'), True, True, True);
  end;
end;
