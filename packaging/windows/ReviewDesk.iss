#ifndef AppBuildPath
  #define AppBuildPath "..\..\dist\windows-app\ReviewDesk"
#endif
#ifndef AppIconPath
  #define AppIconPath "ReviewDesk.ico"
#endif
#ifndef AppVersion
  #define AppVersion "0.0.1"
#endif

[Setup]
AppId={{3854C77C-70C5-456F-B93F-650D579318B8}
AppName=ReviewDesk
AppVersion={#AppVersion}
AppPublisher=ReviewDesk
VersionInfoVersion={#AppVersion}
VersionInfoProductName=ReviewDesk
VersionInfoDescription=ReviewDesk Desktop Installer
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultGroupName=ReviewDesk
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile={#AppIconPath}
UninstallDisplayIcon={app}\ReviewDesk.exe
CloseApplications=yes
RestartApplications=no
Compression=lzma2
SolidCompression=yes
OutputDir=..\..\dist\windows-install
#ifdef TestInstall
DefaultDirName={tmp}\ReviewDeskInstallerSmoke
UsePreviousAppDir=no
UsePreviousGroup=no
CreateUninstallRegKey=no
OutputBaseFilename=ReviewDesk-Setup-Smoke
#else
DefaultDirName={localappdata}\Programs\ReviewDesk
OutputBaseFilename=ReviewDesk-Setup
#endif

[Files]
Source: "{#AppBuildPath}\ReviewDesk.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppBuildPath}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#AppBuildPath}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppBuildPath}\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs

#ifndef TestInstall
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Icons]
Name: "{group}\ReviewDesk"; Filename: "{app}\ReviewDesk.exe"; WorkingDir: "{app}"
Name: "{group}\ReviewDesk - 选择稿件库"; Filename: "{app}\ReviewDesk.exe"; Parameters: "--choose-workspace"; WorkingDir: "{app}"
Name: "{autodesktop}\ReviewDesk"; Filename: "{app}\ReviewDesk.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\ReviewDesk.exe"; Description: "启动 ReviewDesk"; Flags: nowait postinstall skipifsilent unchecked
#endif
