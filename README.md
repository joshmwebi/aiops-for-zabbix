# aiops-for-zabbix

When one shared service fails, monitoring sends an alert for every machine
that depends on it. This project groups those alerts into one incident and has
an LLM explain it in plain English: likely cause, what is affected, and what
to check first.

It also loads the same Zabbix telemetry into a warehouse to answer slower
questions: which disks will fill up, which machines sit unused, and which
sensors have quietly frozen.

**Before:** one failed service, 40 alerts in Zabbix.

![Zabbix Problems page filled with identical high-severity alerts from simulated hosts](docs/images/alert-storm.png)

**After:** one summary. This is the demo's output; its summary text is a saved
sample, and `--live` gets a real one.

![Terminal output grouping 40 alerts into one incident with cause, impact and first action](docs/images/one-summary.png)

Try it with the [quickstart](#quickstart-local-sandbox), or follow the
[two-minute walkthrough](docs/walkthrough.md).

## Status

| Part | State | What that means |
|---|---|---|
| [`alert-enrichment/`](alert-enrichment/) | Working | Groups alerts, summarises incidents, delivers to Teams or Zabbix. Grouping and reply parsing are unit-tested |
| [`pipeline/`](pipeline/) | Built, lightly tested | Loads hourly Zabbix trends into Postgres or Snowflake; sends disk forecasts back to Zabbix |
| [`dbt/`](dbt/) | Built, needs Snowflake | Cleaned (silver) and reporting (gold) models with data tests. The item-parsing model is also tested without Snowflake |
| [`reporting/`](reporting/) | Built, needs Snowflake | Weekly usage digest for Teams. Digest logic is unit-tested |
| [`synth/`](synth/) | Working | One-command demo: simulated fleet, alert storm, one summary |

Planned work is in the [roadmap](#roadmap).

## Architecture

Solid lines exist today. Dotted lines are planned.

```mermaid
flowchart LR
    Z[Zabbix 7.0] --> A[Alert enrichment]
    A --> L[LLM]
    L --> T[Teams / Zabbix / log]
    Z --> X[Extractor]
    X --> B[(Bronze - raw)]
    B --> S[(Silver - cleaned)]
    S --> G[(Gold - reporting)]
    G --> R[Weekly digest]
    G --> P[Disk forecasts back to Zabbix]
    O[OpenTelemetry] -.-> X
    G -.-> D[Dashboard]
    G -.-> M[Anomaly detection]
    Z -.-> MCP[MCP server]
```

## Quickstart (local sandbox)

Requires Docker and Python 3.11+. No API key needed.

```bash
git clone https://github.com/joshmwebi/aiops-for-zabbix.git && cd aiops-for-zabbix
docker compose up -d              # Zabbix at http://localhost:8080 (Admin / zabbix)
pip install -r requirements.txt
python synth/demo.py
```

The demo creates 40 simulated hosts, breaks a shared service, and prints the 40
alerts followed by one summary. The alerts and the grouping are real; the
summary text is a saved sample unless you add `--live`. See [`synth/`](synth/).

The sandbox uses Zabbix's default login, so run it only on a machine and
network you trust.

`docker compose down -v` removes the sandbox and its data.

## Connect your own Zabbix

```bash
cp .env.example .env              # add the API URL and a read-only API token
python pipeline/zabbix_client.py  # lists the hosts the API can see
```

## Alert enrichment

```bash
python alert-enrichment/poll.py --once --dry-run   # show what would be sent; no LLM call
python alert-enrichment/poll.py --once             # summarise what is broken now
```

The second command needs an API key in `.env`. `ANTHROPIC_BASE_URL` can point
at an internal gateway, so telemetry stays on approved infrastructure.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest alert-enrichment/ dbt/ pipeline/ reporting/ synth/
```

No Zabbix server, warehouse or API key needed.

## Roadmap

1. Warehouse demo on synthetic data without a Snowflake account
2. Dashboard: capacity and usage views
3. MCP server: let LLM agents query fleet telemetry
4. Anomaly detection and better capacity forecasting

## Design notes

Decisions are recorded in [`docs/adr/`](docs/adr/), and data flows and failure
handling in [`docs/architecture.md`](docs/architecture.md).

This is an independent project, not affiliated with or endorsed by Zabbix.
Zabbix is a registered trademark of Zabbix LLC.
