#define AppVersion "0.4.0"
#ifndef Stage
  #error Supply /DStage
#endif
#ifndef Output
  #error Supply /DOutput
#endif

[Setup]
AppId=ModuReader.xuecaihe
AppName=墨读
AppVersion={#AppVersion}
AppPublisher=Modu Reader
AppPublisherURL=https://github.com/xuecaihe/modu-reader
DefaultDirName={code:DefaultModuDirectory}
DefaultGroupName=墨读
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\desktop-bin\Modu.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Output}
OutputBaseFilename=Modu-Setup-{#AppVersion}-x64
SetupIconFile={#Stage}\payload\web\modu.ico
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Files]
Source: "{#Stage}\MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "{#Stage}\payload\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Tasks]
Name: desktopicon; Description: "创建桌面快捷方式"; Flags: unchecked

[Icons]
Name: "{group}\墨读"; Filename: "{app}\desktop-bin\Modu.exe"
Name: "{autodesktop}\墨读"; Filename: "{app}\desktop-bin\Modu.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\desktop-bin\Modu.exe"; Description: "打开墨读"; Flags: postinstall nowait skipifsilent

[Code]
const WebViewKey = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function DefaultModuDirectory(Param: String): String;
begin
  if DirExists('D:\') then Result := 'D:\墨读'
  else Result := 'D:\墨读';
end;

function VersionPresent(RootKey: Integer): Boolean;
var Version: String;
begin
  Result := RegQueryStringValue(RootKey, WebViewKey, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

function HasWebView: Boolean;
begin
  Result := VersionPresent(HKLM32) or VersionPresent(HKLM64) or VersionPresent(HKCU);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var ExitCode: Integer;
begin
  Result := '';
  if (CompareText(Copy(ExpandConstant('{app}'), 1, 3), 'D:\') <> 0) or
     (CompareText(Copy(ExpandConstant('{tmp}'), 1, 3), 'D:\') <> 0) then begin
    Result := '安装目录和临时目录必须位于 D 盘。'; Exit;
  end;
  if HasWebView then Exit;
  if not WizardSilent then
    MsgBox('墨读需要 Microsoft WebView2。现在将打开微软安装程序，请保持网络连接。', mbInformation, MB_OK);
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  if not Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/install', '', SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) or not HasWebView then
    Result := 'WebView2 安装尚未完成。请联网安装 Microsoft Edge WebView2 Runtime 后再运行墨读安装包。';
end;

procedure CurStepChanged(Step: TSetupStep);
var Code: Integer;
    WorkTmp: String;
begin
  if Step <> ssPostInstall then Exit;
  WorkTmp := ExpandConstant('{app}\temp');
  ForceDirectories(WorkTmp);
  if not Exec(ExpandConstant('{app}\python\python.exe'),
    '-B -X utf8 tools\prepare.py pdf', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    RaiseException('PDF 组件准备失败。请检查网络后重新运行安装包。');
end;
