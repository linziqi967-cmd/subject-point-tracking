Option Explicit
Dim shell, files, entry
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
entry = files.BuildPath(files.GetParentFolderName(WScript.ScriptFullName), "desktop_app.py")
shell.Run "py -3.12 """ & entry & """", 0, False
