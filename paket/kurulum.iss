; Aktenak Kağan kurulumu. derle.py çağırır. Yönetici izni istemez; kullanıcı klasörüne kurar.
; Kaldırınca %LOCALAPPDATA%\Aktenak Kagan (ayarlar, sohbet kaydı, modeller) bilerek silinmez.
[Setup]
AppId={{6E0B7C52-3B0D-4D55-9C0E-7A4C1F0E8B21}
AppName=Aktenak Kağan
AppVersion={#Surum}
AppPublisher=Aktenak
DefaultDirName={localappdata}\Programs\Aktenak Kagan
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=AktenakKaganUygulama,AktenakKaganTerminal
ChangesEnvironment=yes
LicenseFile=LISANS.txt
SetupIconFile=cikti\kagan.ico
UninstallDisplayIcon={app}\Aktenak Kagan.exe
OutputDir=cikti
OutputBaseFilename=AktenakKagan-{#Surum}-kurulum
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "masaustu"; Description: "{cm:CreateDesktopIcon}"
Name: "terminal"; Description: "Terminalde ""kagan"" komutunu kullan (kullanıcı PATH'ine eklenir)"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

; Programlar en son yazılır: kurulum bitmeden açılabilecek yarım bir Kağan olmaz (bkz. PrepareToInstall).
[Files]
Source: "cikti\uygulama\Aktenak Kagan\*"; DestDir: "{app}"; Excludes: "\*.exe"; Flags: ignoreversion recursesubdirs
Source: "cikti\uygulama\Aktenak Kagan\*.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Aktenak Kağan"; Filename: "{app}\Aktenak Kagan.exe"; AppUserModelID: "Aktenak.Kagan"
Name: "{autodesktop}\Aktenak Kağan"; Filename: "{app}\Aktenak Kagan.exe"; Tasks: masaustu; AppUserModelID: "Aktenak.Kagan"

[Run]
Filename: "{app}\Aktenak Kagan.exe"; Description: "{cm:LaunchProgram,Aktenak Kağan}"; Flags: nowait postinstall skipifsilent

[Code]
{ Kullanıcı PATH'inde yalnız bu programın klasörü eklenir ya da çıkarılır; öbür öğelere ve sıralarına dokunulmaz. }
procedure PathAyarla(Ekle: Boolean);
var
  Eski, Yeni, Kalan, Oge, Klasor: String;
  N: Integer;
begin
  Klasor := ExpandConstant('{app}');
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Eski) then begin
    if RegValueExists(HKCU, 'Environment', 'Path') then
      Exit;  // okunamayan PATH'in üstüne yazma
    Eski := '';
  end;
  Yeni := '';
  Kalan := Eski;
  while Kalan <> '' do begin
    N := Pos(';', Kalan);
    if N = 0 then
      N := Length(Kalan) + 1;
    Oge := Copy(Kalan, 1, N - 1);
    Delete(Kalan, 1, N);
    if (Oge <> '') and (CompareText(RemoveBackslashUnlessRoot(Oge), Klasor) <> 0) then
      Yeni := Yeni + Oge + ';';
  end;
  if Ekle then
    Yeni := Yeni + Klasor + ';';
  if (CompareText(Yeni, Eski) <> 0) and (CompareText(Yeni, Eski + ';') <> 0) then
    if not RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Yeni) then
      Log('PATH yazılamadı');
end;

function Sil(Ad: String): Boolean;
begin
  Ad := ExpandConstant('{app}\') + Ad;
  Result := not FileExists(Ad) or DeleteFile(Ad);
end;

{ _internal silinmeden önce eski programlar kalkar. Açık ya da açılmakta olan program silinemez; o zaman kurulum başlamaz. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CheckForMutexes('{#SetupSetting("AppMutex")}') or not Sil('Aktenak Kagan.exe') or not Sil('kagan.exe') then
    Result := 'Kağan şu an açık. Kağan pencerelerini ve terminaldeki kagan komutunu kapatıp kurulumu yeniden başlatın.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    PathAyarla(WizardIsTaskSelected('terminal'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    PathAyarla(False);
end;
