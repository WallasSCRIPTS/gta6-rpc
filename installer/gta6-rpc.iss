; Inno Setup script for GTA VI Rich Presence.
;
; Installs into <launcher>\gta6-rpc. Backs up the original launcher binary
; and puts a native wrapper in its place. No shortcuts or startup entries.
;
; Build the app first (build-exe.bat), then compile with ISCC.exe.

#define AppName "GTA VI Rich Presence"
#define AppVersion "1.0.2"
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
english.SelectDirLabel3=Setup will back up the launcher executable and install a wrapper that starts Rich Presence automatically.
brazilianportuguese.SelectDirDesc=Selecione a pasta onde o AconteseNvidia.exe ou o ScarlettPort.exe esta instalado.
brazilianportuguese.SelectDirLabel3=O instalador vai guardar o executavel original e instalar um iniciador que abre o Rich Presence automaticamente.

[CustomMessages]
english.LauncherNotFound=The selected folder must contain AconteseNvidia.exe or ScarlettPort.exe.
brazilianportuguese.LauncherNotFound=A pasta selecionada precisa conter AconteseNvidia.exe ou ScarlettPort.exe.

[Files]
Source: "..\dist\gta6-rpc\*"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "config.dist.json"; DestDir: "{app}\gta6-rpc"; DestName: "config.json"; Flags: onlyifdoesntexist
Source: "..\dist\launcher-wrapper.exe"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion
Source: "..\dist\launcher-wrapper.exe"; DestDir: "{app}"; DestName: "{code:LauncherExeName}"; Flags: ignoreversion uninsneveruninstall
Source: "..\README.md"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}\gta6-rpc"; Flags: ignoreversion

[UninstallDelete]
Type: filesandordirs; Name: "{app}\gta6-rpc"

[Code]
var
  FoundLauncherDir: String;
  LauncherName: String;
  NewBackup: Boolean;
  InstallFinished: Boolean;

function LauncherExeName(Param: String): String;
begin
  Result := LauncherName;
end;

function BackupPath(const Dir, Name: String): String;
begin
  Result := AddBackslash(Dir) + ChangeFileExt(Name, '') +
            '.gta6-rpc-original.exe';
end;

function IsOurWrapper(const Dir, Name: String): Boolean;
var
  Exe, Marker: String;
begin
  Exe := AddBackslash(Dir) + Name;
  Marker := AddBackslash(Dir) + 'gta6-rpc\launcher-wrapper.exe';
  Result := FileExists(Exe) and FileExists(Marker) and
            (GetSHA256OfFile(Exe) = GetSHA256OfFile(Marker));
end;

function ChooseLauncher(const Dir: String): String;
begin
  Result := '';
  if FileExists(AddBackslash(Dir) + 'AconteseNvidia.exe') then
    Result := 'AconteseNvidia.exe'
  else if FileExists(AddBackslash(Dir) + 'ScarlettPort.exe') then
    Result := 'ScarlettPort.exe';
end;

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

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Dir, Exe, Backup: String;
begin
  Result := '';
  Dir := ExpandConstant('{app}');
  LauncherName := ChooseLauncher(Dir);
  if LauncherName = '' then
  begin
    Result := CustomMessage('LauncherNotFound');
    Exit;
  end;
  Exe := AddBackslash(Dir) + LauncherName;
  Backup := BackupPath(Dir, LauncherName);
  StopRunningCopy;
  if FileExists(Backup) then
  begin
    if not IsOurWrapper(Dir, LauncherName) then
      Result := 'A launcher backup exists, but the launcher EXE is not our ' +
                'wrapper. Nothing was changed. Restore/remove the old ' +
                'installation before trying again: ' + Backup;
    Exit;
  end;
  if not RenameFile(Exe, Backup) then
  begin
    Result := 'Could not back up the launcher. Close the launcher and ' +
              'try again: ' + Exe;
    Exit;
  end;
  NewBackup := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Dir: String;
begin
  if CurStep = ssDone then
  begin
    InstallFinished := True;
    Dir := ExpandConstant('{app}');
    { Remove shortcuts left by the pre-wrapper installer. }
    DeleteFile(AddBackslash(Dir) + 'Play GTA VI (Rich Presence).lnk');
    DeleteFile(AddBackslash(Dir) + 'Jogar GTA VI (Rich Presence).lnk');
    DeleteFile(AddBackslash(Dir) + 'gta6-rpc\start-with-rpc.vbs');
  end;
end;

procedure DeinitializeSetup;
var
  Dir, Exe, Backup: String;
begin
  if not NewBackup or InstallFinished then
    Exit;
  Dir := ExpandConstant('{app}');
  Exe := AddBackslash(Dir) + LauncherName;
  Backup := BackupPath(Dir, LauncherName);
  if IsOurWrapper(Dir, LauncherName) then
    DeleteFile(Exe);
  if not FileExists(Exe) and FileExists(Backup) then
    RenameFile(Backup, Exe);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dir, Name, Backup, Exe: String;
  I: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    StopRunningCopy;
    Dir := ExpandConstant('{app}');
    for I := 0 to 1 do
    begin
      if I = 0 then Name := 'AconteseNvidia.exe'
      else Name := 'ScarlettPort.exe';
      Backup := BackupPath(Dir, Name);
      Exe := AddBackslash(Dir) + Name;
      if FileExists(Backup) then
      begin
        if IsOurWrapper(Dir, Name) then
        begin
          { Copy first: even if the original EXE is in use, never leave the
            launcher path missing on a failed restoration. }
          if CopyFile(Backup, Exe, False) and
             (GetSHA256OfFile(Exe) = GetSHA256OfFile(Backup)) then
          begin
            if not DeleteFile(Backup) then
            begin
              Log('Launcher restored; backup could not be removed: ' + Backup);
              MsgBox('The launcher was restored, but its running backup ' +
                     'could not be removed. Close the launcher, then remove ' +
                     'the duplicate file: ' + Backup, mbInformation, MB_OK);
            end;
          end
          else
            MsgBox('Could not restore the original launcher. The backup was ' +
                   'kept at: ' + Backup, mbError, MB_OK);
        end
        else
          MsgBox('The launcher has changed since installation. Its current ' +
                 'EXE was kept, and the old original remains at: ' + Backup,
                 mbInformation, MB_OK);
      end;
    end;
    DeleteFile(AddBackslash(Dir) + 'Play GTA VI (Rich Presence).lnk');
    DeleteFile(AddBackslash(Dir) + 'Jogar GTA VI (Rich Presence).lnk');
  end;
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
    if not DirHasLauncher(WizardForm.DirEdit.Text) then
    begin
      MsgBox(CustomMessage('LauncherNotFound'), mbError, MB_OK);
      Result := False;
    end;
end;
