; Inno Setup script for GTA VI Rich Presence.
;
; Installs into <launcher>\gta6-rpc and adds one shortcut inside the launcher
; folder that starts the Rich Presence hidden and then the launcher.
; No desktop shortcut and no Windows startup entry.
;
; Build the app first (build-exe.bat), then compile with ISCC.exe.

#define AppName "GTA VI Rich Presence"
#define AppVersion "1.0.1"
#define AppPublisher "GTA VI Rich Presence contributors"
#define AppExe "gta6-rpc.exe"
#define AppId "{{01DF51C2-C0E3-473F-905C-5F86C39E95C2}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={code:GetDefaultLauncherDir}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\release
OutputBaseFilename=GTA6-RPC-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\gta6-rpc\{#AppExe}
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
english.SelectDirDesc=Select the folder where AconteseNvidia.exe or ScarlettPort.exe is installed.
english.SelectDirLabel3=Setup will add the Rich Presence files to a "gta6-rpc" subfolder of the launcher folder below.
brazilianportuguese.SelectDirDesc=Selecione a pasta onde o AconteseNvidia.exe ou o ScarlettPort.exe esta instalado.
brazilianportuguese.SelectDirLabel3=O instalador vai adicionar os arquivos do Rich Presence na subpasta "gta6-rpc" da pasta do launcher abaixo.

[CustomMessages]
english.PlayShortcut=Play GTA VI (Rich Presence)
english.LauncherNotFound=The selected folder does not contain AconteseNvidia.exe or ScarlettPort.exe. The shortcut will not be able to start the launcher automatically.%n%nContinue anyway?
brazilianportuguese.PlayShortcut=Jogar GTA VI (Rich Presence)
brazilianportuguese.LauncherNotFound=A pasta selecionada nao contem AconteseNvidia.exe nem ScarlettPort.exe. O atalho nao conseguira iniciar o launcher automaticamente.%n%nContinuar mesmo assim?

[Files]
Source: "..\dist\gta6-rpc\*"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "config.dist.json"; DestDir: "{app}\gta6-rpc"; DestName: "config.json"; Flags: onlyifdoesntexist
Source: "start-with-rpc.vbs"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion

[Icons]
Name: "{app}\{cm:PlayShortcut}"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\gta6-rpc\start-with-rpc.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\gta6-rpc\{#AppExe}"; Comment: "{cm:PlayShortcut}"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\gta6-rpc"

[Code]
var
  FoundLauncherDir: String;

procedure StopRunningCopy;
var
  Exe: String;
  ResultCode: Integer;
begin
  Exe := ExpandConstant('{app}\gta6-rpc\{#AppExe}');
  if FileExists(Exe) then
    Exec(Exe, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
  else
    ResultCode := 1;
  { Older builds do not understand --stop. }
  if ResultCode <> 0 then
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM {#AppExe} /F', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    StopRunningCopy;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopRunningCopy;
end;

function DirHasLauncher(const Dir: String): Boolean;
begin
  Result := FileExists(AddBackslash(Dir) + 'AconteseNvidia.exe') or
            FileExists(AddBackslash(Dir) + 'ScarlettPort.exe');
end;

function FindLauncher(const Dir: String; Depth: Integer): String;
var
  FindRec: TFindRec;
  SubDir, Found: String;
begin
  Result := '';
  if (Depth < 0) or (not DirExists(Dir)) then
    Exit;
  if DirHasLauncher(Dir) then
  begin
    Result := Dir;
    Exit;
  end;
  if FindFirst(AddBackslash(Dir) + '*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
        begin
          if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
          begin
            SubDir := AddBackslash(Dir) + FindRec.Name;
            Found := FindLauncher(SubDir, Depth - 1);
            if Found <> '' then
            begin
              Result := Found;
              Exit;
            end;
          end;
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

function GetDefaultLauncherDir(Param: String): String;
var
  Roots: array of String;
  Depths: array of Integer;
  I: Integer;
  Found: String;
begin
  if FoundLauncherDir <> '' then
  begin
    Result := FoundLauncherDir;
    Exit;
  end;

  SetArrayLength(Roots, 6);
  SetArrayLength(Depths, 6);
  Roots[0] := ExpandConstant('{%USERPROFILE}\Downloads'); Depths[0] := 3;
  Roots[1] := ExpandConstant('{userdesktop}');          Depths[1] := 3;
  Roots[2] := ExpandConstant('{userdocs}');             Depths[2] := 3;
  Roots[3] := ExpandConstant('{%USERPROFILE}');          Depths[3] := 1;
  Roots[4] := 'C:\Games';                               Depths[4] := 3;
  Roots[5] := ExpandConstant('{sd}\Games');             Depths[5] := 3;

  for I := 0 to GetArrayLength(Roots) - 1 do
  begin
    Found := FindLauncher(Roots[I], Depths[I]);
    if Found <> '' then
    begin
      FoundLauncherDir := Found;
      Result := Found;
      Exit;
    end;
  end;

  FoundLauncherDir := ExpandConstant('{%USERPROFILE}\Downloads\AconteseNvidia');
  Result := FoundLauncherDir;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    if not DirHasLauncher(WizardForm.DirEdit.Text) then
      Result := MsgBox(CustomMessage('LauncherNotFound'),
                       mbConfirmation, MB_YESNO) = IDYES;
  end;
end;
