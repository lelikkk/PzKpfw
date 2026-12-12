; PzKpfw installer (Inno Setup 6.3+). Built by installer/build_release.py, which passes:
;   AppVersion, StageDir, OutputDir, RuntimeId, RuntimeFile, RuntimeUrl, RuntimeSha256, RuntimeSizeMB, RuntimeDownloadMB
; The Python runtime is not inside the installer: it is downloaded once (SHA-256 checked)
; and reused by later updates while RuntimeId stays the same.

#ifndef AppVersion
  #error AppVersion is not defined: build with installer/build_release.py
#endif

#define AppName "PzKpfw"
#define AppGuid "4F2B7E61-9C3A-4D8E-B5A1-6E0C2F9D7A34"
#define AppId "{{" + AppGuid + "}"
#define AppUrl "https://github.com/mcwkrsk/PzKpfw"
#define AppUserModelId "PzKpfw.Editor"
#define ProgId "PzKpfw.Project"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=PzKpfw contributors
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}/issues
AppUpdatesURL={#AppUrl}/releases
VersionInfoVersion={#AppVersion}
; Per-user install: no administrator rights, works on university PCs.
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DefaultGroupName={#AppName}
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; tar.exe (used to unpack the runtime) ships with Windows 10 1803+.
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=PzKpfw-Setup-{#AppVersion}
SetupIconFile={#StageDir}\pzkpfw.ico
UninstallDisplayIcon={app}\pzkpfw.ico
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes
ExtraDiskSpaceRequired={#RuntimeSizeMB}000000

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[CustomMessages]
AssociateTask=Open .is2 files with PzKpfw
FileTypeName=IS-2 project
DownloadingRuntime=Downloading the PzKpfw runtime (about {#RuntimeDownloadMB} MB)…
UnpackingRuntime=Unpacking the PzKpfw runtime…
RuntimeFailed=The PzKpfw runtime could not be installed:%n%n%1%n%nCheck the internet connection and run the installer again.
RuntimeLocked=The previous PzKpfw runtime is in use. Close PzKpfw and run the installer again.
RemoveUserData=Also remove PzKpfw modules, settings and logs of this user?
SameInstalled=PzKpfw %1 is already installed.%n%nReinstall it?
OlderInstalled=PzKpfw %1 is installed.%n%nUpdate it to version %2? Projects, modules and settings are kept.
NewerInstalled=A newer PzKpfw %1 is installed.%n%nReplace it with the older version %2?
russian.AssociateTask=Открывать файлы .is2 в PzKpfw
russian.FileTypeName=Проект ИС-2
russian.DownloadingRuntime=Загрузка среды выполнения PzKpfw (около {#RuntimeDownloadMB} МБ)…
russian.UnpackingRuntime=Распаковка среды выполнения PzKpfw…
russian.RuntimeFailed=Не удалось установить среду выполнения PzKpfw:%n%n%1%n%nПроверьте подключение к интернету и запустите установщик ещё раз.
russian.RuntimeLocked=Предыдущая среда PzKpfw занята. Закройте PzKpfw и запустите установщик ещё раз.
russian.RemoveUserData=Удалить также модули, настройки и журналы PzKpfw этого пользователя?
russian.SameInstalled=PzKpfw %1 уже установлена.%n%nПереустановить её?
russian.OlderInstalled=Установлена PzKpfw %1.%n%nОбновить до версии %2? Проекты, модули и настройки сохранятся.
russian.NewerInstalled=Установлена более новая PzKpfw %1.%n%nЗаменить её старой версией %2?
ukrainian.AssociateTask=Відкривати файли .is2 у PzKpfw
ukrainian.FileTypeName=Проєкт ІС-2
ukrainian.DownloadingRuntime=Завантаження середовища PzKpfw (близько {#RuntimeDownloadMB} МБ)…
ukrainian.UnpackingRuntime=Розпакування середовища PzKpfw…
ukrainian.RuntimeFailed=Не вдалося встановити середовище PzKpfw:%n%n%1%n%nПеревірте підключення до інтернету й запустіть інсталятор ще раз.
ukrainian.RuntimeLocked=Попереднє середовище PzKpfw зайняте. Закрийте PzKpfw і запустіть інсталятор ще раз.
ukrainian.RemoveUserData=Видалити також модулі, налаштування й журнали PzKpfw цього користувача?
ukrainian.SameInstalled=PzKpfw %1 уже встановлено.%n%nПеревстановити?
ukrainian.OlderInstalled=Встановлено PzKpfw %1.%n%nОновити до версії %2? Проєкти, модулі й налаштування збережуться.
ukrainian.NewerInstalled=Встановлено новішу PzKpfw %1.%n%nЗамінити її старішою версією %2?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "associate"; Description: "{cm:AssociateTask}"

[InstallDelete]
; Program files are replaced as a whole so that removed source files do not linger.
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "{#StageDir}\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#StageDir}\pzkpfw.pyw"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\pzkpfw.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\pzkpfw-install.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\pzkpfw.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\pzkpfw.ico"; AppUserModelID: "{#AppUserModelId}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\pzkpfw.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\pzkpfw.ico"; AppUserModelID: "{#AppUserModelId}"; Tasks: desktopicon

[Registry]
; HKA = HKEY_CURRENT_USER for a per-user install.
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueName: ""; ValueData: "{cm:FileTypeName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\pzkpfw.ico"
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\runtime\pythonw.exe"" ""{app}\pzkpfw.pyw"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.is2\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.is2"; ValueType: string; ValueName: ""; ValueData: "{#ProgId}"; Flags: uninsdeletevalue; Tasks: associate

[Run]
; Also runs after a silent update, so the program starts again; /NOLAUNCH turns it off (CI tests).
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\pzkpfw.pyw"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall; Check: ShouldLaunch

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.new"
Type: filesandordirs; Name: "{app}\app"

[Code]
var
  DownloadPage: TDownloadWizardPage;
  RuntimeZip: String;

function HasParam(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

function ShouldLaunch: Boolean;
begin
  Result := not HasParam('/NOLAUNCH');
end;

{ Version of an existing installation, from its uninstall entry ('' if there is none). }
function InstalledVersion: String;
var
  Key: String;
begin
  Result := '';
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + '{' + '{#AppGuid}' + '}_is1';
  if not RegQueryStringValue(HKCU, Key, 'DisplayVersion', Result) then
    if not RegQueryStringValue(HKLM, Key, 'DisplayVersion', Result) then
      Result := '';
  Result := Trim(Result);
end;

{ Takes the leading number of S up to the next dot (1.3.1bugfix -> 1, 3, 1) and removes it from S. }
function NextVersionNumber(var S: String): Integer;
var
  Digits: String;
  P: Integer;
begin
  P := Pos('.', S);
  if P = 0 then
  begin
    Digits := S;
    S := '';
  end
  else
  begin
    Digits := Copy(S, 1, P - 1);
    S := Copy(S, P + 1, Length(S));
  end;
  Result := 0;
  for P := 1 to Length(Digits) do
  begin
    if (Digits[P] < '0') or (Digits[P] > '9') then
      Break;
    Result := Result * 10 + Ord(Digits[P]) - Ord('0');
  end;
end;

{ -1, 0 or 1 like A compared with B, by up to four dotted numbers. }
function CompareVersions(A, B: String): Integer;
var
  I, X, Y: Integer;
begin
  Result := 0;
  for I := 1 to 4 do
  begin
    X := NextVersionNumber(A);
    Y := NextVersionNumber(B);
    if X < Y then
    begin
      Result := -1;
      Exit;
    end;
    if X > Y then
    begin
      Result := 1;
      Exit;
    end;
  end;
end;

{ Interactive install over an existing one: say which version is there and ask.
  Silent runs (the program's own updates, CI) are never asked. }
function InitializeSetup: Boolean;
var
  Installed: String;
  Order: Integer;
begin
  Result := True;
  if WizardSilent then
    Exit;
  Installed := InstalledVersion;
  if Installed = '' then
    Exit;
  Order := CompareVersions(Installed, '{#AppVersion}');
  if Order = 0 then
    Result := MsgBox(FmtMessage(CustomMessage('SameInstalled'), [Installed]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES
  else if Order < 0 then
    Result := MsgBox(FmtMessage(CustomMessage('OlderInstalled'), [Installed, '{#AppVersion}']), mbConfirmation, MB_YESNO) = IDYES
  else
    Result := MsgBox(FmtMessage(CustomMessage('NewerInstalled'), [Installed, '{#AppVersion}']), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

function RuntimeDir: String;
begin
  Result := ExpandConstant('{app}\runtime');
end;

{ True when the runtime of this version is already installed: nothing to download. }
function RuntimeIsCurrent: Boolean;
var
  Id: AnsiString;
begin
  Result := FileExists(RuntimeDir + '\pythonw.exe')
    and LoadStringFromFile(RuntimeDir + '\pzkpfw-runtime.id', Id)
    and (Trim(String(Id)) = '{#RuntimeId}');
end;

{ A runtime archive placed next to the installer is used instead of downloading
  (CI tests, slow connections). It must have the expected SHA-256 as well. }
function LocalRuntimeZip: String;
begin
  Result := ExpandConstant('{src}\{#RuntimeFile}');
  if not FileExists(Result) then
    Result := ''
  else if CompareText(GetSHA256OfFile(Result), '{#RuntimeSha256}') <> 0 then
    Result := '';
end;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), CustomMessage('DownloadingRuntime'), @OnDownloadProgress);
  RuntimeZip := '';
end;

{ Interactive install: download on a progress page after «Ready». }
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and not RuntimeIsCurrent then
  begin
    RuntimeZip := LocalRuntimeZip;
    if RuntimeZip <> '' then
      Exit;
    DownloadPage.Clear;
    DownloadPage.Add('{#RuntimeUrl}', '{#RuntimeFile}', '{#RuntimeSha256}');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
        RuntimeZip := ExpandConstant('{tmp}\{#RuntimeFile}');
      except
        if not DownloadPage.AbortedByUser then
          SuppressibleMsgBox(FmtMessage(CustomMessage('RuntimeFailed'), [GetExceptionMessage]), mbCriticalError, MB_OK, IDOK);
        Result := False;
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

function Unpack(const ZipFile, Target: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\tar.exe'), '-xf "' + ZipFile + '" -C "' + Target + '"', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  if not Result then
    Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''' + ZipFile + ''' -DestinationPath ''' + Target + ''' -Force"',
      '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ Runs in interactive and silent mode before any file is copied, so a failure
  leaves the previous installation untouched. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  NewDir: String;
begin
  Result := '';
  if RuntimeIsCurrent then
    Exit;
  if RuntimeZip = '' then
    RuntimeZip := LocalRuntimeZip;
  if RuntimeZip = '' then
  begin
    { Silent update: no wizard pages, download directly. }
    try
      DownloadTemporaryFile('{#RuntimeUrl}', '{#RuntimeFile}', '{#RuntimeSha256}', @OnDownloadProgress);
      RuntimeZip := ExpandConstant('{tmp}\{#RuntimeFile}');
    except
      Result := FmtMessage(CustomMessage('RuntimeFailed'), [GetExceptionMessage]);
      Exit;
    end;
  end;
  WizardForm.PreparingLabel.Caption := CustomMessage('UnpackingRuntime');
  NewDir := ExpandConstant('{app}\runtime.new');
  DelTree(NewDir, True, True, True);
  if not ForceDirectories(NewDir) or not Unpack(RuntimeZip, NewDir) or not FileExists(NewDir + '\pythonw.exe') then
  begin
    DelTree(NewDir, True, True, True);
    Result := FmtMessage(CustomMessage('RuntimeFailed'), [RuntimeZip]);
    Exit;
  end;
  if DirExists(RuntimeDir) and not DelTree(RuntimeDir, True, True, True) then
  begin
    DelTree(NewDir, True, True, True);
    Result := CustomMessage('RuntimeLocked');
    Exit;
  end;
  if not RenameFile(NewDir, RuntimeDir) then
    Result := CustomMessage('RuntimeLocked');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    if MsgBox(CustomMessage('RemoveUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{localappdata}\PzKpfw'), True, True, True);
      DelTree(ExpandConstant('{userappdata}\PzKpfw'), True, True, True);
    end;
end;
