; Windows installer for Waves (Inno Setup 6.3 or newer).
;
; Compiled by .github/workflows/release.yml:
;   ISCC /DAppVersion=1.2.3 /DSourceDir=<abs path to dist\Waves> /DOutputDir=<abs path> packaging\windows\waves.iss
;
; Installs per user, without admin rights, on purpose: the in-app updater
; swaps the whole install folder by renaming it, which Program Files refuses.

#ifndef AppVersion
  #error AppVersion is not defined (pass /DAppVersion=X.Y.Z)
#endif
#ifndef SourceDir
  #error SourceDir is not defined (pass /DSourceDir=<the built Waves folder>)
#endif
#ifndef OutputDir
  #define OutputDir SourcePath + "..\..\dist"
#endif

; Emits one delete line per top-level item of the build, and nothing else, so a
; file the user put in the install folder is never touched.
#define FindHandle
#define FindResult
#define ItemName
#sub EmitBuildItem
  #expr ItemName = FindGetFileName(FindHandle)
  #if ItemName != "." && ItemName != ".."
Type: filesandordirs; Name: "{app}\{#ItemName}"
  #endif
#endsub
#sub EmitBuildItems
  #for {FindHandle = FindResult = FindFirst(SourceDir + "\*", faDirectory); FindResult; FindResult = FindNext(FindHandle)} EmitBuildItem
  #if FindHandle
    #expr FindClose(FindHandle)
  #endif
#endsub

[Setup]
; Never change AppId: it is how a newer installer finds the existing install.
AppId={{F2B0B0B5-6F0C-4E0B-9E53-7C1D5E1B8A94}
AppName=Waves
; AppVerName without AppVersion leaves the version out of Windows' installed
; apps list. The in-app updater does not rewrite that entry, so a number there
; would be wrong after the first update.
AppVerName=Waves {#AppVersion}
AppPublisher=soundtrackgeek
AppPublisherURL=https://github.com/soundtrackgeek/Waves_JT
AppSupportURL=https://github.com/soundtrackgeek/Waves_JT
AppUpdatesURL=https://github.com/soundtrackgeek/Waves_JT/releases
VersionInfoVersion={#AppVersion}
UninstallDisplayName=Waves
UninstallDisplayIcon={app}\Waves.exe
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Waves
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
; Qt 6.11 needs Windows 10 1809.
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\..\waves\ui\icon.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir={#OutputDir}
; "_setup", with an underscore: the in-app updater must keep choosing the .zip.
; See _select_asset in waves/waves_ui/updater.py.
OutputBaseFilename=waves_windows-x64_setup

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Clear the previous build first, so no stale library is left beside a new one.
#expr EmitBuildItems

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Same AppUserModelID as waves/waves_ui/app.py, so a pinned shortcut and the
; running window share one taskbar button.
Name: "{autoprograms}\Waves"; Filename: "{app}\Waves.exe"; WorkingDir: "{app}"; AppUserModelID: "Waves.Waves"
Name: "{autodesktop}\Waves"; Filename: "{app}\Waves.exe"; WorkingDir: "{app}"; AppUserModelID: "Waves.Waves"; Tasks: desktopicon

[Run]
Filename: "{app}\Waves.exe"; Description: "{cm:LaunchProgram,Waves}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; An in-app update adds files the uninstaller's own log does not know about.
#expr EmitBuildItems
