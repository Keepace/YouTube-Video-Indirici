[Setup]
AppName=YouTube Video Indirici
AppVersion=1.0
DefaultDirName={autopf}\YouTube Video Indirici
DefaultGroupName=YouTube Video Indirici
OutputDir=KurulumPaketi
OutputBaseFilename=YouTubeIndirici_Kurulum
SetupIconFile=app.ico
Compression=lzma2
SolidCompression=yes
LicenseFile=lisans.txt
PrivilegesRequired=lowest

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\YouTubeIndirici.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\YouTube Video Indirici"; Filename: "{app}\YouTubeIndirici.exe"
Name: "{autodesktop}\YouTube Video Indirici"; Filename: "{app}\YouTubeIndirici.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\YouTubeIndirici.exe"; Description: "{cm:LaunchProgram,YouTube Video Indirici}"; Flags: nowait postinstall skipifsilent
