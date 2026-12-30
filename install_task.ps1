# Runs run_daily.ps1 every morning, even when nobody is logged in. Use an administrator PowerShell, opened from the same
# Windows account that signed in to Claude and ran send.py --setup:
#   powershell -ExecutionPolicy Bypass -File install_task.ps1 [-At 4:30am]
param([string]$At = '4:30am')
$ErrorActionPreference = 'Stop'
if (Get-ScheduledTask -TaskName 'The Brief' -ErrorAction SilentlyContinue) { throw 'A task named "The Brief" already exists.' }
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $PSScriptRoot `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\run_daily.ps1`""
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName 'The Brief' -Action $action -Trigger $trigger -Settings $settings -Principal $principal | Out-Null
Get-ScheduledTaskInfo -TaskName 'The Brief' | Format-List TaskName, NextRunTime
"It will run as $($principal.UserId)."
