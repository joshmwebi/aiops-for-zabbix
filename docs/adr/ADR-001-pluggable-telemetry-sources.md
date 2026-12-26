# ADR-001: Zabbix-first ingestion behind a source-agnostic bronze schema

**Status:** accepted · **Date:** 2026-07-22

## Context
The platform needs fleet telemetry. Zabbix 7.0 is widely deployed and
stores history behind a stable API, so it is the richest and
cheapest source available. The wider observability ecosystem, however, is
converging on OpenTelemetry, which argues for not
hard-coupling the platform to one monitoring product.

## Decision
Ingest from Zabbix first, via its JSON-RPC API (not direct DB reads), and land
all telemetry in a source-agnostic bronze schema keyed on
(source, host, metric, timestamp, value). Additional sources — an OTel
Collector pipeline is the first roadmap candidate — implement the same
extractor interface and write to the same schema.

## Consequences
- Production-shaped data from day one: the sandbox runs the real product.
- API-based extraction survives Zabbix schema changes between versions and
  works identically against the Docker sandbox and a real fleet.
- Slightly more modeling work up front to keep bronze generic.
- Not there yet: today's bronze tables are keyed on Zabbix item ids. A second
  source would need the generic key above first.
- With that key in place, dbt models and everything downstream need not know
  which product produced a metric.
