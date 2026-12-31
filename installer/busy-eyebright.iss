; Built by package.ps1. Installs for the current user, without administrator rights. .NET and Python are inside.
; Exit codes of our own: 20 - installed silently, but the move from the old board is not finished. Nothing is lost, run it again.
#ifndef Icon
#define Icon "..\src\BusyEyebright\app.ico"
#endif
[Setup]
AppId={{6E1D4C52-9A37-4B0F-8D26-73C5E0B1F9A4}
AppName={cm:Name}
AppVersion={#Version}
AppVerName={cm:Name} {#Version}
AppPublisher=IavnFGV
VersionInfoDescription=Busy Eyebright – the board of agents
DefaultDirName={localappdata}\Programs\BusyEyebright
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName={cm:Name}
PrivilegesRequired=lowest
; This guard passes to all that Setup starts: the new program and every chat begun from it would not open folders that are links,
; and Claude would keep no log. Setup has no rights to protect here.
RedirectionGuard=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=BusyEyebright-{#Version}-win-x64-setup
#ifdef Trial
Compression=lzma2/fast
#else
Compression=lzma2/max
#endif
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\app\BusyEyebright.exe
UninstallDisplayName={cm:Title}
SetupLogging=yes
; Windows' own "close the applications" would also offer to close an editor or a browser.
CloseApplications=no
RestartApplications=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
; The name together with what it does: the same words as Title.
ru.SetupWindowTitle=Очанка – доска агентов
en.SetupWindowTitle=Busy Eyebright – the board of agents

[CustomMessages]
ru.Name=Очанка
en.Name=Busy Eyebright
ru.Title=Очанка – доска агентов
en.Title=Busy Eyebright – the board of agents
ru.Autostart=Запускать Очанку вместе с Windows
en.Autostart=Start Busy Eyebright with Windows
ru.Show=Открыть Очанку
en.Show=Open Busy Eyebright
ru.CannotTell=Не удалось проверить, запущена ли Очанка. Закройте её и повторите.
en.CannotTell=Could not find out whether Busy Eyebright is running. Close it and try again.
ru.StillRuns=Очанка ещё работает. Закройте её и повторите. Файлы не изменены.
en.StillRuns=Busy Eyebright is still running. Close it and try again. No files were changed.
ru.RunsNow=Сейчас работает:
en.RunsNow=Running now:
ru.CloseIt=Закрыть и продолжить?
en.CloseIt=Close and continue?
ru.LeadsWork=Архитекторы ещё работают
en.LeadsWork=Architects are still at work
ru.LeadsAbout=Их начала прежняя версия, и если продолжить сейчас, они останутся без инструментов посреди дела. Лучше подождать, пока они закончат, или завершить их чаты на доске.
en.LeadsAbout=An older version has begun them. If you go on now, they lose their tools in the middle of the work. Better wait until they finish, or end their chats on the board.
ru.LeadsLater=«Отмена» откроет прежнюю Очанку, обновить её можно позже.
en.LeadsLater=Cancel opens the version you had. You can update it later.
ru.LeadsBeside=Вместе с ними закроется:
en.LeadsBeside=This will be closed too:
ru.LeadsAgain=Подождать и проверить снова
en.LeadsAgain=Wait and check again
ru.LeadsStop=Остановить их и продолжить
en.LeadsStop=Stop them and go on
ru.Source=В этой папке лежит исходный код. Выберите другую.
en.Source=This folder holds the source code. Choose another one.
ru.Moving=Переношу данные прежней доски...
en.Moving=Moving the data of the old board...
ru.NotMoved=Очанка установлена, но переезд с прежней доски не закончен.%n%nНичего не потеряно: старые файлы остались на месте, в папке .claude\support-kit. Запустите этот установщик ещё раз.
en.NotMoved=Busy Eyebright is installed, but the move from the old board is not finished.%n%nNothing is lost: the old files are still in the folder .claude\support-kit. Run this installer again.
ru.Remark=Очанка установлена. На что обратить внимание:
en.Remark=Busy Eyebright is installed. Please note:
ru.NotReleased=Не удалось убрать навык board из папок .claude\skills и .codex\skills. Очанка всё равно будет удалена. Ссылку board в этих папках можно удалить вручную.
en.NotReleased=Could not remove the board skill from the folders .claude\skills and .codex\skills. Busy Eyebright will still be uninstalled. You can delete the link named board there by hand.
ru.Reason=Причина:
en.Reason=Reason:

[Tasks]
; Asked once. Later it is changed in the settings of the program, and an update must not undo that.
; Off by the rules of the family, but whoever had the old board start with Windows keeps that.
Name: "autostart"; Description: "{cm:Autostart}"; Flags: unchecked; Check: FirstTime and not OldBoard
Name: "keepstart"; Description: "{cm:Autostart}"; Check: FirstTime and OldBoard

[InstallDelete]
; Files that the new version no longer has, such as the key for feedback, must not stay.
Type: filesandordirs; Name: "{app}\app"

[UninstallDelete]
; What Python has compiled next to the program.
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "processes.ps1"; Flags: dontcopy
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{cm:Name}"; Filename: "{app}\app\BusyEyebright.exe"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BusyEyebright"; ValueData: """{app}\app\BusyEyebright.exe"""; Tasks: autostart keepstart

[Run]
Filename: "{app}\app\BusyEyebright.exe"; Description: "{cm:Show}"; Flags: postinstall nowait skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  NotMovedCode = 20;

var
  HadOldBoard, NotMoved: Boolean;

function FirstTime: Boolean;
begin
  Result := not RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E1D4C52-9A37-4B0F-8D26-73C5E0B1F9A4}_is1');
end;

function OldBoard: Boolean;
begin
  Result := HadOldBoard;
end;

function InitializeSetup(): Boolean;
var
  Code: Integer;
begin
  { The old board was started by the Task Scheduler. The move removes that task, so it is looked for now. }
  HadOldBoard := Exec(ExpandConstant('{sys}\schtasks.exe'), '/Query /TN claude-board', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  Result := True;
end;

{ Started by the update window of the program: a person is there, although Setup is silent. }
function Relaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

function PowerShell(Script, Arguments: String; var Code: Integer): Boolean;
begin
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + Script + '" ' + Arguments, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ ---------------------------------------------------------------- the running program }
function Processes(Script, Arguments: String; var Code: Integer): Boolean;
begin
  Result := PowerShell(Script, '-Root "' + ExpandConstant('{app}') + '" -Snapshot "' + ExpandConstant('{tmp}\running.txt') + '"' + Arguments, Code);
end;

{ Architects are never stopped without a word: the person waits for them, stops them or puts it off. Updating is True when the program has started Setup and is closed meanwhile. }
function AskAboutLeads(Leads: TArrayOfString; Names: String; Updating: Boolean): Integer;
var
  Line: Integer;
  Text: String;
begin
  Text := '';
  for Line := 0 to GetArrayLength(Leads) - 1 do Text := Text + '– ' + Leads[Line] + #13#10;
  Text := Text + #13#10 + CustomMessage('LeadsAbout');
  if Updating then Text := Text + #13#10#13#10 + CustomMessage('LeadsLater');
  if Names <> '' then Text := Text + #13#10#13#10 + CustomMessage('LeadsBeside') + #13#10 + Names;
  Result := TaskDialogMsgBox(CustomMessage('LeadsWork'), Text, mbConfirmation, MB_YESNOCANCEL, [CustomMessage('LeadsAgain'), CustomMessage('LeadsStop')], 0);
end;

{ Empty when nothing from the folder is running any more, otherwise the reason to stop. }
function Free(Script: String; Silent, Updating: Boolean): String;
var
  Code, Answer: Integer;
  Names: AnsiString;
  Leads: TArrayOfString;
begin
  Result := '';
  if not DirExists(ExpandConstant('{app}')) then exit;
  Result := CustomMessage('CannotTell');
  repeat
    if not Processes(Script, '', Code) then exit;
    if Code = 0 then begin
      Result := '';
      exit;
    end;
    if Code <> 64 then exit;
    Names := '';
    LoadStringFromFile(ExpandConstant('{tmp}\running.txt.names'), Names);
    if not LoadStringsFromFile(ExpandConstant('{tmp}\running.txt.leads'), Leads) then SetArrayLength(Leads, 0);
    Log(Format('Running: %s, architects: %d', [String(Names), GetArrayLength(Leads)]));
    Answer := IDCANCEL; { Nobody was asked, so nothing may be stopped. }
    if (GetArrayLength(Leads) > 0) and (Updating or not Silent) then
      Answer := AskAboutLeads(Leads, String(Names), Updating)
    else if not Silent and (MsgBox(CustomMessage('RunsNow') + #13#10#13#10 + String(Names) + #13#10 + CustomMessage('CloseIt'),
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then Answer := IDNO;
  until Answer <> IDYES; { Yes is to look again. }
  Result := CustomMessage('StillRuns');
  if Answer <> IDNO then exit;
  if Processes(Script, ' -Stop', Code) and (Code = 0) then Result := '';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  { In a work tree .git is a file. }
  if DirExists(ExpandConstant('{app}\.git')) or FileExists(ExpandConstant('{app}\.git')) then begin
    Result := CustomMessage('Source');
    exit;
  end;
  { The new script, also when an older version is being replaced. }
  ExtractTemporaryFile('processes.ps1');
  Result := Free(ExpandConstant('{tmp}\processes.ps1'), WizardSilent, Relaunch);
end;

{ ---------------------------------------------------------------- the old board, the skill and the data }
{ The same folder as the program itself uses: the test of the installer gives its own one. }
function DataFolder: String;
begin
  Result := GetEnv('LOCALAPPDATA');
  if Result = '' then Result := ExpandConstant('{localappdata}');
  Result := AddBackslash(Result) + 'busy-eyebright';
end;

{ Action is adopt or release. Reason holds the words of the board: why it could not, or a remark although it could. }
function Board(Action: String; var Reason: String): Boolean;
var
  Code, Line: Integer;
  Answer: String;
  Lines: TArrayOfString;
begin
  Reason := '';
  Answer := ExpandConstant('{tmp}\') + Action + '.txt';
  Result := PowerShell(ExpandConstant('{app}\installer\adopt.ps1'), '-Do ' + Action + ' -Program "' + ExpandConstant('{app}\app') +
    '" -Data "' + DataFolder + '" -Answer "' + Answer + '" -Lang ' + ActiveLanguage, Code) and (Code = 0);
  if LoadStringsFromFile(Answer, Lines) then begin
    for Line := 0 to GetArrayLength(Lines) - 1 do Log(Action + ': ' + Lines[Line]);
    if GetArrayLength(Lines) > 1 then Reason := Lines[1];
  end;
end;

function Why(Reason: String): String;
begin
  Result := '';
  if Reason <> '' then Result := #13#10#13#10 + CustomMessage('Reason') + ' ' + Reason;
end;

procedure CurStepChanged(Step: TSetupStep);
var
  Reason, Arguments: String;
  Code: Integer;
begin
  if Step <> ssPostInstall then exit;
  WizardForm.StatusLabel.Caption := CustomMessage('Moving');
  NotMoved := not Board('adopt', Reason);
  { MsgBox on purpose: /SUPPRESSMSGBOXES of the update window must not hide this. }
  if NotMoved and (Relaunch or not WizardSilent) then MsgBox(CustomMessage('NotMoved') + Why(Reason), mbError, MB_OK)
  { For example, a folder of the person is where the skill belongs. Told once, not at every update. }
  else if (Reason <> '') and not WizardSilent then MsgBox(CustomMessage('Remark') + #13#10#13#10 + Reason, mbInformation, MB_OK);
  { Here and not in [Run]: the program must not start before its data is in place. }
  if not Relaunch then exit;
  Arguments := '--updated';
  if ExpandConstant('{param:DEMO|0}') = '1' then Arguments := Arguments + ' --demo';
  if not Exec(ExpandConstant('{app}\app\BusyEyebright.exe'), Arguments, '', SW_SHOWNORMAL, ewNoWait, Code) then Log('The program did not start');
end;

{ The move comes first, so opening the program is not offered. }
procedure CurPageChanged(Page: Integer);
var
  Item: Integer;
begin
  if (Page <> wpFinished) or not NotMoved then exit;
  for Item := 0 to WizardForm.RunList.Items.Count - 1 do WizardForm.RunList.Checked[Item] := False;
  WizardForm.RunList.Visible := False;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if NotMoved and WizardSilent and not Relaunch then Result := NotMovedCode;
end;

function InitializeUninstall(): Boolean;
var
  Reason: String;
begin
  Reason := Free(ExpandConstant('{app}\installer\processes.ps1'), UninstallSilent, False);
  Result := Reason = '';
  if not Result and not UninstallSilent then MsgBox(Reason, mbError, MB_OK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Command, Reason: String;
begin
  if Step <> usUninstall then exit;
  if not Board('release', Reason) and not UninstallSilent then MsgBox(CustomMessage('NotReleased') + Why(Reason), mbError, MB_OK);
  { Another copy of the program may have its own line there. }
  if RegQueryStringValue(HKCU, RunKey, 'BusyEyebright', Command) and
    (CompareText(Command, '"' + ExpandConstant('{app}\app\BusyEyebright.exe') + '"') = 0) then
    RegDeleteValue(HKCU, RunKey, 'BusyEyebright');
end;

#include "..\busy-garden\installer\progress.iss"
