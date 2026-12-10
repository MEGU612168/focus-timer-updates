#define AppName "Focus Timer ULTIMATE PRO"
#define AppVersion "44.0.13"
#define AppPublisher "MEGU612168"
#define LauncherName "FocusTimerLauncher.exe"

[Setup]
AppId={{6B63D4C0-6D2E-4A77-9A27-1EFC3EF11A08}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\FocusTimerUltimatePro
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=FocusTimer_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
CloseApplications=no
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64
SetupLogging=yes

[Files]
Source: "FocusTimerApp\dist\FocusTimer.exe"; DestDir: "{app}\versions\{#AppVersion}"; DestName: "FocusTimer.exe"; Flags: ignoreversion
Source: "FocusTimerApp\dist\VERSION.txt"; DestDir: "{app}\versions\{#AppVersion}"; Flags: ignoreversion
Source: "FocusTimerApp\dist\FocusTimerLauncher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "FocusTimerApp\dist\FocusTimerUpdater.exe"; DestDir: "{app}\updater"; Flags: ignoreversion
Source: "FocusTimerApp\dist\current.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#LauncherName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#LauncherName}"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#LauncherName}"; WorkingDir: "{app}"; Description: "Focus Timerを起動"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Intentionally do not delete %LOCALAPPDATA%\FocusTimerUltimatePro.
; Timer history, settings, backups and Independent Alarm presets live there.
