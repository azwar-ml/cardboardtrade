param([Parameter(Mandatory)][int]$ListenerId, [switch]$Frontend)
$ErrorActionPreference = 'Stop'
$port = if ($Frontend) { 3000 } else { 8000 }
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $port -State Listen
if ($listener.OwningProcess -ne $ListenerId) { throw "Port $port listener changed." }
$child = Get-CimInstance Win32_Process -Filter "ProcessId=$ListenerId"
$allowed = @($PID,$ListenerId)
if ($Frontend) {
    if ($child.Name -ne 'node.exe' -or $child.CommandLine -notmatch 'node_modules[/\\]next[/\\]dist[/\\]bin[/\\]next"? start (-p 3000 -H 127\.0\.0\.1|--hostname 127\.0\.0\.1 --port 3000)') {
        throw 'Listener is not the expected local Next.js frontend.'
    }
} else {
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($child.ParentProcessId)"
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($parent.ParentProcessId)"
    $expected = Join-Path (Split-Path $PSScriptRoot -Parent) 'backend\.venv\Scripts\python.exe'
    if ($parent.ExecutablePath -ne $expected -or $child.CommandLine -notmatch 'uvicorn main:app|backend[\\/]run\.py') {
        throw 'Listener is not a verified project backend.'
    }
    $allowed += $parent.ProcessId
    if ($owner.Name -in @('powershell.exe','pwsh.exe')) { $allowed += $owner.ProcessId }
}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class BackendConsole {
    [DllImport("kernel32", SetLastError=true)] public static extern bool FreeConsole();
    [DllImport("kernel32", SetLastError=true)] public static extern bool AttachConsole(uint id);
    [DllImport("kernel32", SetLastError=true)] public static extern uint GetConsoleProcessList(uint[] ids,uint length);
    [DllImport("kernel32", SetLastError=true)] public static extern bool SetConsoleCtrlHandler(IntPtr handler,bool add);
    [DllImport("kernel32", SetLastError=true)] public static extern bool GenerateConsoleCtrlEvent(uint signal,uint group);
}
'@
[void][BackendConsole]::FreeConsole()
if (![BackendConsole]::AttachConsole($ListenerId)) { throw 'Backend has no attachable console.' }
try {
    $members = New-Object 'uint32[]' 64
    $count = [BackendConsole]::GetConsoleProcessList($members, $members.Length)
    if ($count -lt 2 -or $count -gt $members.Length) { throw 'Cannot verify the backend console membership.' }
    foreach ($member in $members[0..($count-1)]) {
        if ($member -notin $allowed) {
            throw "Shared console includes PID $member. Stop the backend from its owning terminal."
        }
    }
    if (![BackendConsole]::SetConsoleCtrlHandler([IntPtr]::Zero,$true)) { throw 'Cannot set console handler.' }
    $target = Get-Process -Id $ListenerId
    if (![BackendConsole]::GenerateConsoleCtrlEvent(0,0)) { throw 'Cannot signal backend console.' }
    if (!$target.WaitForExit(20000)) { throw "Port $port listener did not stop within 20 seconds." }
} finally {
    [void][BackendConsole]::FreeConsole()
}
