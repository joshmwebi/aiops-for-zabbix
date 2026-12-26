# Architecture

The root README has the component diagram. This page covers the two data
flows that exist today. Reasons for each choice are in [`adr/`](adr/).

## Alert triage

`poll.py` (interval) or `app.py` (webhook) -> `context.py` fetches active
problems and groups them into incidents -> `enrich.py` asks an LLM for one
summary per incident -> `deliver.py` posts to Teams and/or Zabbix.

- **State:** `logs/seen_events.json` stops an ongoing problem being re-sent.
- **If the LLM reply is unusable:** the incident is still reported, marked low
  confidence, with the raw text kept in the log.
- **If a delivery target is down:** the others still run, and the console and
  `logs/enriched-alerts.jsonl` always get the result.

## Warehouse

`extract.py` loads hourly trends into bronze -> dbt builds silver and gold ->
`publish_capacity.py` sends disk forecasts back to Zabbix. `scripts/refresh.py`
runs all three in order and stops at the first failure. `reporting/digest.py`
reads the gold layer separately.

- **State:** a watermark in `pipeline_state`, so a missed run catches up.
- **Duplicates:** the boundary hour can load twice; silver removes it.
- **Backends:** bronze loads into Postgres or Snowflake; the dbt models need
  Snowflake.
