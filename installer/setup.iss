; Inno Setup 6 installer for OzonScroller
#define AppName "Ozon Scroller"
#define AppVersion "1.0.0"
#define AppPublisher "Redhead Studio"

[Setup]
AppId={{D12A3C8F-2D2D-4A8C-B5E8-8AAE8E7E2A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\OzonScroller.exe
PrivilegesRequired=lowest
OutputDir=..\dist-installer
OutputBaseFilename=OzonScroller-Setup-1.0.0
Compression=lzma
SolidCompression=yes
SetupIconFile=..\icon.ico

[Files]
Source: "..\dist\OzonScroller\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\OzonScroller.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\OzonScroller.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"
Name: "removedata"; Description: "Удалить настройки, журналы и профили браузеров"; Flags: unchecked

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and IsTaskSelected('removedata') then
  begin
    DataDir := ExpandConstant('{localappdata}') + '\OzonScroller';
    if DirExists(DataDir) then
      DelTree(DataDir, True, True, True);
  end;
end;
