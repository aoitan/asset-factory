# ログイン時に受付を自動で起動する設定を追加する。消すとき: Unregister-ScheduledTask <名前>
# staging では: .\install.ps1 -Name AssetFactoryStaging -Deploy   （5分ごとに deploy.py を動かすタスクも足す）
param([string]$Name = 'AssetFactory', [switch]$Deploy)
$root = $PSScriptRoot
$user = "$env:USERDOMAIN\$env:USERNAME"
$p = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$a = New-ScheduledTaskAction -Execute "$root\.venv\Scripts\pythonw.exe" -Argument '-X utf8 server.py run' -WorkingDirectory $root
$t = New-ScheduledTaskTrigger -AtLogOn -User $user
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $Name -Action $a -Trigger $t -Settings $s -Principal $p -Description "Asset factory HTTP API / MCP ($root)" | Select-Object TaskName, State
if ($Deploy) {
    $a = New-ScheduledTaskAction -Execute "$root\.venv\Scripts\pythonw.exe" -Argument "-X utf8 deploy.py --task $Name" -WorkingDirectory $root
    $t = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName "${Name}Deploy" -Action $a -Trigger $t -Settings $s -Principal $p -Description "Follow the staging branch ($root\deploy.py)" | Select-Object TaskName, State
}
