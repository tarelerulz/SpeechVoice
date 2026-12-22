[Setup]
AppId=SpeechVoice.OidoHeart.Web
AppName=SpeechVoice Web
AppVersion=1.2.0
DefaultDirName={localappdata}\Programs\SpeechVoice-Web
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
DisableProgramGroupPage=yes
OutputDir=build
OutputBaseFilename=SpeechVoice-Web-1.2.0
WizardStyle=modern
UninstallDisplayIcon={app}\SpeechVoice.exe
CloseApplications=no
InfoBeforeFile=DOWNLOADS-NOTICE.txt
Uninstallable=not ExtractOnly
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "build\Fetch.exe"; Flags: dontcopy
Source: "downloads.txt"; Flags: dontcopy
Source: "build\app\SpeechVoice.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\app\oido.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\app\engine\finish.exe"; DestDir: "{app}\engine"; Flags: ignoreversion
Source: "build\app\engine\punct.exe"; DestDir: "{app}\engine"; Flags: ignoreversion
Source: "src\voice\config.json"; DestDir: "{app}\voice"; Flags: ignoreversion
Source: "{tmp}\payload\*"; DestDir: "{app}"; Flags: external recursesubdirs ignoreversion; ExternalSize: 270000000
Source: "src\*"; DestDir: "{app}\source\src"; Flags: recursesubdirs ignoreversion
Source: "notices\*"; DestDir: "{app}\source\notices"; Flags: recursesubdirs ignoreversion
Source: "LICENSE"; DestDir: "{app}\source"
Source: "README.md"; DestDir: "{app}\source"
Source: "Fetch.cs"; DestDir: "{app}\source"
Source: "build.cmd"; DestDir: "{app}\source"
Source: "downloads.txt"; DestDir: "{app}\source"
Source: "DOWNLOADS-NOTICE.txt"; DestDir: "{app}\source"
Source: "web.iss"; DestDir: "{app}\source"
Source: "build\app\oido-fast2.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\app\engine\voice.exe"; DestDir: "{app}\engine"; Flags: ignoreversion
[Icons]
Name: "{userprograms}\SpeechVoice Web"; Filename: "{app}\SpeechVoice.exe"; WorkingDir: "{app}"; Check: not ExtractOnly
Name: "{userdesktop}\SpeechVoice Web"; Filename: "{app}\SpeechVoice.exe"; WorkingDir: "{app}"; Tasks: desktopicon; Check: not ExtractOnly
[Run]
Filename: "{app}\SpeechVoice.exe"; Description: "Open SpeechVoice"; Flags: nowait postinstall skipifsilent
[Code]
function ExtractOnly: Boolean;
begin
 Result := ExpandConstant('{param:EXTRACTONLY|0}') = '1';
end;
function InitializeSetup: Boolean;
var Code: Integer;
begin
 Result := IsDotNetInstalled(net48, 0);
 if not Result then
  if MsgBox('Install Microsoft .NET Framework 4.8 first, then rerun setup. Open Microsoft download page?', mbConfirmation, MB_YESNO)=IDYES then
   ShellExec('open','https://dotnet.microsoft.com/en-us/download/dotnet-framework/net48','','',SW_SHOW,ewNoWait,Code);
end;
function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer; Details: AnsiString;
begin
 Result := '';
 ExtractTemporaryFile('Fetch.exe');
 ExtractTemporaryFile('downloads.txt');
 if not Exec(ExpandConstant('{tmp}\Fetch.exe'),'',ExpandConstant('{tmp}'),SW_SHOW,ewWaitUntilTerminated,Code) or (Code<>0) then begin
  Result := 'Setup could not prepare the required files. Check your connection and retry.';
  if LoadStringFromFile(ExpandConstant('{tmp}\failure.txt'), Details) then Result:=Result+' '+String(Details);
 end;
end;
