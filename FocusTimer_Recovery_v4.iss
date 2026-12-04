#define MyAppName "Focus Timer Recovery"
#define MyAppVersion "4.0"
#define MyAppPublisher "MEGU612168"
#define MyAppExeName "FocusTimer_Recovery.exe"

[Setup]
AppId={{5D2C7CB1-9D74-49C9-9D9C-62D7D3440604}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\FocusTimerRecovery
DefaultGroupName=Focus Timer Recovery
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=FocusTimer_Recovery_Setup_v4
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
CloseApplications=no
SetupLogging=yes

[Files]
Source: "dist\FocusTimer_Recovery\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Focus Timer Recovery"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Focus Timerの履歴を復元してv44.0.6へ移行する"; Flags: postinstall waituntilterminated skipifsilent
