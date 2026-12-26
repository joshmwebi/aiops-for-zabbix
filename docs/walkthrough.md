# Two-minute walkthrough

A script for showing the demo live or recording it.

## Before you start

```bash
docker compose up -d
python synth/demo.py --resolve   # creates the hosts, leaves no alerts
```

Open http://localhost:8080 (Admin / zabbix) at **Monitoring -> Problems**, with
a terminal beside it.

## Script

**0:00 - The problem.** *Show the empty Problems page.*

> "This is Zabbix watching 40 simulated servers. All quiet. When one shared
> service fails, every server that depends on it raises its own alert, and
> someone has to work out that it's really one problem."

**0:20 - The storm.** *Run `python synth/demo.py`, then refresh Zabbix.*

> "I've just broken Windows sign-in to SQL Server on all of them. Forty alerts,
> all at once, all saying the same thing."

**0:45 - The summary.** *Switch to the terminal.*

> "The tool reads the same alerts and groups them into one incident. It says
> what's probably wrong, what's affected, and what to check first. It also says
> how confident it is."

Say which mode you are in:

- Default: "This text is a saved sample, so the demo runs without an API key.
  The alerts and the grouping are real."
- With `--live`: "This was just written by the model."

**1:15 - Why it's built this way.**

> "The grouping is ordinary, tested code. The model only explains an incident;
> it doesn't decide what counts as one. It never queries Zabbix itself, so I can
> see exactly what it was shown. And one incident means one model call, not
> forty."

**1:40 - What's next.**

> "The same telemetry can load into a warehouse to answer slower questions:
> which disks will fill, which machines sit unused. That part is built but needs
> Snowflake today. Running it on synthetic data is the next step."

## Afterwards

```bash
python synth/demo.py --resolve   # clear the storm
docker compose down -v           # or remove the sandbox entirely
```
