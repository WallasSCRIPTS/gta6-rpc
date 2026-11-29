' Starts GTA VI Rich Presence hidden and then opens the launcher in the
' parent folder. Installed as <launcher>\gta6-rpc\start-with-rpc.vbs.
Option Explicit

Dim fso, shell, here, root, rpc, launchers, i, exe

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
rpc = fso.BuildPath(here, "gta6-rpc.exe")
launchers = Array("AconteseNvidia.exe", "ScarlettPort.exe")

For i = 0 To UBound(launchers)
    exe = fso.BuildPath(root, launchers(i))
    If fso.FileExists(exe) Then
        If fso.FileExists(rpc) Then
            shell.Run """" & rpc & """", 0, False
        End If
        shell.Run """" & exe & """", 1, False
        WScript.Quit 0
    End If
Next

MsgBox "Launcher not found in " & root & "." & vbCrLf & vbCrLf & _
       "Keep this folder inside the launcher folder (the one with " & _
       "AconteseNvidia.exe or ScarlettPort.exe).", 48, "GTA VI Rich Presence"
