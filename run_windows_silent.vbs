Option Explicit

Dim shell, fso, scriptDir, localPythonw, command
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
localPythonw = scriptDir & "\.venv\Scripts\pythonw.exe"

If fso.FileExists(localPythonw) Then
    command = """" & localPythonw & """ """ & scriptDir & "\main.py"""
Else
    command = "pyw -3 """ & scriptDir & "\main.py"""
End If

shell.CurrentDirectory = scriptDir
shell.Run command, 0, False
