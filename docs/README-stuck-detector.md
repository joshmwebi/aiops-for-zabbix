# Stuck item detector

## What it catches

An item that reports on schedule, is never marked unsupported, and returns
the same value every time.

This happens when a Zabbix **calculated** item computes from source items
that have stopped reporting. `last()` on a dead item does not error; it
returns the last value it ever received. So the calculation keeps running,
produces the same answer, and Zabbix sees a healthy item while the host shows
green.

## How it decides

The model looks back 60 days and finds the last hour each item varied. That
moment splits its history in two:

| Period | Question |
|---|---|
| up to the last variation | did it vary in at least 80% of hours? |
| since the last variation | has it been flat for 48+ hours while still collecting? |

Both must be true. Testing for a **change in behaviour** rather than for
constancy means the model needs no exclusion list.

**Why the split is anchored to the last variation.** An earlier version
compared fixed calendar windows. Once a freeze was older than a few days it
leaked into the baseline and hid itself, so the detector got worse the longer
something was broken.

**Why 80%.** Asking only whether an item had varied *at all* flooded the
result with service states, memory totals and disk totals, which change once
or twice a month. A continuously measured metric varies in nearly every hour.

**Why at least two samples an hour.** One sample cannot show variation, and an
item that stopped arriving is a different failure with a different fix.

## Running it

```bash
python scripts/dbt.py build --select gold_stuck_items
```

```sql
select host, item_name, hours_since_variation, stuck_at_value, avg_samples_per_hour
from gold_stuck_items
order by host, item_name;
```

Empty is the healthy state.

## The fix when it fires

On an affected Windows host, in an elevated PowerShell:

```powershell
lodctr /R
Restart-Service "Zabbix Agent 2"
```

`lodctr /R` rebuilds the Windows performance counter index, which the agent
reads CPU and memory from. Give it an hour, re-run the refresh, and confirm
the item no longer appears.

## Worth knowing

A newly stuck item takes two days to appear. That is deliberate: a shorter
threshold would flag idle machines on a quiet weekend. To trade more false
positives for speed, lower `min_stuck_hours` in the model.
