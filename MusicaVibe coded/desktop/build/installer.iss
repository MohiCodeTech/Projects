; MUSICA 2.0 Windows Installer Script (Inno Setup 6)
#define MyAppName "MUSICA"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Musicavibe"
#define MyAppURL "https://github.com/MohiCodeTech/Projects"
#define MyAppExeName "MUSICA.exe"
#define WebView2BootstrapperUrl "https://go.microsoft.com/fwlink/p/?LinkId=2124703"

[Setup]
AppId={{7A9B4C21-5F32-4E8B-91D4-6C8A2F019D20}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\..\releases
OutputBaseFilename=MUSICA-Setup
SetupIconFile=..\..\desktop\assets\musica.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\MUSICA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\musica.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\musica.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2RuntimeClientId = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function IsWebView2RuntimeInstalled: Boolean;
var
  Version: String;
  KeyPath: String;
begin
  KeyPath := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + WebView2RuntimeClientId;
  Result :=
    (RegQueryStringValue(HKLM, KeyPath, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, KeyPath, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + WebView2RuntimeClientId, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + WebView2RuntimeClientId, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  BootstrapperPath: String;
  ResultCode: Integer;
begin
  Result := '';
  if IsWebView2RuntimeInstalled then
    Exit;

  BootstrapperPath := ExpandConstant('{tmp}\MicrosoftEdgeWebView2Setup.exe');
  try
    DownloadTemporaryFile('{#WebView2BootstrapperUrl}', 'MicrosoftEdgeWebView2Setup.exe', '', nil);
  except
    Result := 'MUSICA requires the Microsoft Edge WebView2 Runtime, but its installer could not be downloaded.' +
      Chr(13) + Chr(10) + Chr(13) + Chr(10) + GetExceptionMessage +
      Chr(13) + Chr(10) + Chr(13) + Chr(10) + 'Connect to the internet and retry, or install the runtime manually from https://developer.microsoft.com/microsoft-edge/webview2/.';
    Exit;
  end;

  if not Exec(BootstrapperPath, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    Result := 'The WebView2 Runtime installer could not be started. Install it manually from https://developer.microsoft.com/microsoft-edge/webview2/.';
    Exit;
  end;

  if not IsWebView2RuntimeInstalled then
    Result := 'The WebView2 Runtime installation did not complete successfully (exit code ' +
      IntToStr(ResultCode) + '). Install it manually from https://developer.microsoft.com/microsoft-edge/webview2/.';
end;
