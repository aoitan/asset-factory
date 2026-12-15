# ログイン時に受付を自動で起動する設定を追加する。消すとき: Unregister-ScheduledTask AssetFactory
$root = $PSScriptRoot
$a = New-ScheduledTaskAction -Execute "$root\.venv\Scripts\pythonw.exe" -Argument '-X utf8 server.py run' -WorkingDirectory $root
$t = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
$p = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName AssetFactory -Action $a -Trigger $t -Settings $s -Principal $p -Description 'Asset factory HTTP API / MCP (127.0.0.1:8200)' | Select-Object TaskName, State
