# One-time setup: monthly tasks for the XP Monthly Account Review (PC local time).
#   Build:  batch 1 on the 5th, batch 2 on the 10th, batch 3 on the 15th, 1:10 AM  -> hand-off for Claude (outbox)
#   Claude: the scheduled Claude task publishes the batch (sheets + hub) at 9:10 AM ET and marks it published
#   Slack:  12:10 PM and 3:40 PM the same day the XP Performance Bot posts the batch once it is published (runs once)
# Each task wakes the PC and runs as soon as possible if the PC was off at that time.
# Run in PowerShell as the user who owns C:\XP:
#   powershell -ExecutionPolicy Bypass -File C:\XP\xp_monthly_review\register_tasks.ps1
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 8) -MultipleInstances IgnoreNew
$svc = New-Object -ComObject "Schedule.Service"; $svc.Connect(); $root = $svc.GetFolder("\")

function Add-MonthlyTask($name, $runArgs, $day, $times, $desc) {
  $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$here\run_review.bat`" $runArgs" -WorkingDirectory $here
  Register-ScheduledTask -TaskName $name -Action $action -Trigger (New-ScheduledTaskTrigger -Daily -At 4:10am) -Settings $settings -Description $desc -Force | Out-Null
  $def = $root.GetTask($name).Definition
  $def.Triggers.Clear()
  foreach ($t in $times) {
    $tr = $def.Triggers.Create(4)                  # 4 = monthly
    $tr.DaysOfMonth = [math]::Pow(2, $day - 1)
    $tr.MonthsOfYear = 4095
    $tr.StartBoundary = (Get-Date -Hour $t[0] -Minute $t[1] -Second 0).ToString("yyyy-MM-dd'T'HH:mm:ss")
  }
  $root.RegisterTaskDefinition($name, $def, 6, $null, $null, 3) | Out-Null
  Write-Host "Registered: $name (day $day)"
}

foreach ($b in @(@{n=1; d=5}, @{n=2; d=10}, @{n=3; d=15})) {
  Add-MonthlyTask "XP Monthly Review batch $($b.n) build" "--batch $($b.n)" $b.d @(,@(1,10)) "XP Monthly Account Review batch $($b.n): MerchantSpring + Amazon Ads pulls, pages, bulk files, data-sheet workbooks, hand-off for Claude"
  Add-MonthlyTask "XP Monthly Review batch $($b.n) Slack" "--batch $($b.n) --notify" $b.d @(@(12,10), @(15,40)) "XP Monthly Account Review batch $($b.n): XP Performance Bot posts once Claude has published the batch"
}
Get-ScheduledTask -TaskName "XP Monthly Review batch*" | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
