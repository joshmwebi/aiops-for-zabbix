# reporting

Weekly utilisation digest, grouped by manager, posted to Teams.

## Why pushed and not hosted

The goal is people managing their own footprint without being chased. A
dashboard requires them to remember to visit it. A message with your team's
machines in it gets read.

## Usage

Needs the gold models built in Snowflake (see [`dbt/`](../dbt/)).

```bash
python reporting/digest.py --dry-run    # print the markdown, send nothing
python reporting/digest.py              # post to the channel
```

Set `TEAMS_WEBHOOK_URL` in `.env` before the second one. It is a Teams
Workflows "when a webhook request is received" endpoint.

## What it reports

One section per manager, machines sorted worst-first so the rows needing a
decision are read before the healthy ones. Two cross-cutting sections follow:

- **Registry out of date**: machines the registry marks free that telemetry
  shows in use.
- **Monitoring gaps**: machines whose telemetry cannot support a verdict.

Hosts with `partial_metrics`, `no_data`, or `insufficient_history` are
*excluded* from the manager sections and the reclaim count. A machine whose
sensor died is not an idle machine, and asking someone to justify a VM on the
strength of broken telemetry spends credibility that is hard to earn back.

After any monitoring outage, preview with `--dry-run` first: usage is
understated until the 30-day window refills with good data.

## Scheduling

Weekly rather than daily: the marts use a 30-day window, so daily sends would
repeat nearly the same content.

```powershell
# from an elevated PowerShell, in the repo root
$py  = "$PWD\.venv\Scripts\python.exe"
$arg = '/c ""{0}" "{1}\reporting\digest.py" >> "{1}\logs\digest.log" 2>&1"' -f $py, $PWD
Register-ScheduledTask -TaskName "aiops-weekly-digest" `
  -Action (New-ScheduledTaskAction -Execute "cmd.exe" -Argument $arg -WorkingDirectory $PWD) `
  -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 08:00) `
  -Principal (New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest) `
  -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable) -Force
```

Monday morning, after the 06:00 warehouse refresh has run.
