# One-time setup: three monthly tasks for the XP Monthly Account Review (PC local time).
#   Batch 1 on the 5th, batch 2 on the 10th, batch 3 on the 15th, 6:10 AM. Each runs with the PC awake;
#   if the PC was off at that time, it runs as soon as it is back on (StartWhenAvailable).
# Run in PowerShell as the user who owns C:\XP:
#   powershell -ExecutionPolicy Bypass -File C:\XP\xp_monthly_review\register_tasks.ps1
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 8) -MultipleInstances IgnoreNew
foreach ($b in @(@{n=1; d=5}, @{n=2; d=10}, @{n=3; d=15})) {
  $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$here\run_review.bat`" --batch $($b.n)" -WorkingDirectory $here
  # Task Scheduler's monthly trigger is only exposed through COM/XML; build it from a daily trigger and patch the schedule.
  $trigger = New-ScheduledTaskTrigger -Daily -At 6:10am
  $task = Register-ScheduledTask -TaskName "XP Monthly Review batch $($b.n)" -Action $action -Trigger $trigger -Settings $settings `
          -Description "XP Monthly Account Review, batch $($b.n) (day $($b.d) of each month): build, data sheet, hub publish, Slack" -Force
  $svc = New-Object -ComObject "Schedule.Service"; $svc.Connect()
  $folder = $svc.GetFolder("\"); $def = $folder.GetTask("XP Monthly Review batch $($b.n)").Definition
  $def.Triggers.Clear()
  $t = $def.Triggers.Create(4)            # 4 = TASK_TRIGGER_MONTHLY
  $t.DaysOfMonth = [math]::Pow(2, $b.d - 1)
  $t.MonthsOfYear = 4095                  # every month
  $t.StartBoundary = (Get-Date -Hour 6 -Minute 10 -Second 0).ToString("yyyy-MM-dd'T'HH:mm:ss")
  $folder.RegisterTaskDefinition("XP Monthly Review batch $($b.n)", $def, 6, $null, $null, 3) | Out-Null   # 6 = create or update, 3 = interactive token
  Write-Host "Registered: XP Monthly Review batch $($b.n), day $($b.d) of every month, 6:10 AM"
}
Get-ScheduledTask -TaskName "XP Monthly Review batch*" | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
