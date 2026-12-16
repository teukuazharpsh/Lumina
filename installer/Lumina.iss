; ============================================================
; Inno Setup script — Lumina (instalasi per-user + update in-place)
;
; Build (dari folder root proyek):
;   iscc /DMyAppVersion=1.0.0 /DMyBuild=lite installer\Lumina.iss
;   iscc /DMyAppVersion=1.0.0 /DMyBuild=full installer\Lumina.iss
;
; Data user TIDAK disimpan di folder aplikasi, melainkan di:
;   %APPDATA%\Lumina   (settings.json, token.json, news_feeds.json, credentials.json)
; sehingga aman saat installer memperbarui/menghapus isi folder aplikasi.
; ============================================================

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef MyBuild
  #define MyBuild "lite"
#endif

[Setup]
AppId={{8E9F1C7A-3B6D-4E2A-9F5C-2D7B4A1E6C93}
AppName=Lumina
AppVersion={#MyAppVersion}
AppVerName=Lumina v{#MyAppVersion}
AppPublisher=Azhar X Antigravity
DefaultDirName={localappdata}\Programs\Lumina
DefaultGroupName=Lumina
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
AppMutex=LuminaAppMutex
UninstallDisplayIcon={app}\Lumina.exe
UninstallDisplayName=Lumina
OutputDir=..\dist_installer
OutputBaseFilename=Lumina-Setup-v{#MyAppVersion}-{#MyBuild}
SetupIconFile=..\logo.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Lumina\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Bersihkan file versi lama di folder aplikasi (data user ada di %APPDATA%\Lumina)
Type: filesandordirs; Name: "{app}\*"

[Icons]
Name: "{autoprograms}\Lumina"; Filename: "{app}\Lumina.exe"
Name: "{autodesktop}\Lumina"; Filename: "{app}\Lumina.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Lumina.exe"; Description: "{cm:LaunchProgram,Lumina}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
