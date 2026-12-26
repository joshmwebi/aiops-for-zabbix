# ADR-011: Allocation reconciliation via a registry seed

**Status:** accepted · **Date:** 2026-09-01

## Context
"Who is using what" needs two sources: an allocation record (who each
machine belongs to) and a usage record (whether anything happens on it).
Telemetry alone answers only the second. The allocation record usually
exists already as a hand-maintained list or wiki page mapping each asset to
a user, manager, node, and purpose.

Per-user session attribution was considered and rejected: who logs in
does not establish who a machine is assigned to. The registry answers that
directly: "who" here means assignment, not authentication.

## Decision
Mirror the registry into a dbt seed (`asset_registry`) and join it
to the utilisation marts in `gold_allocation_usage`, whose central column
is a reconciliation verdict: `consistent`, `allocated_but_unused`,
`registry_stale_marked_free`, `agent_down`, or `not_monitored`.

A seed rather than an API extractor: a seed suits an inventory
that changes infrequently.

The seed is **gitignored**, because a real registry carries people's names.
A synthetic example (`dbt/examples/asset_registry.csv`) documents the shape
and is copied into place on a fresh clone.

The join is a left join **from the registry**, so machines Zabbix has
never heard of surface as `not_monitored` findings rather than silently
disappearing.

## Consequences
- "Who has what and is it used" becomes one query, grouped by manager or
  purpose — the shape a self-policing report needs.
- Registry drift becomes detectable instead of anecdotal: telemetry
  showing work on a machine marked free means the registry needs an edit.
- The seed is a manual mirror and can lag its source; the reconciliation
  column is also the drift detector, which bounds how long a lag matters.
- A fresh clone must copy the example seed before dbt will parse.
  Documented; accepted as the price of keeping names out of the repo.
- If edit frequency ever grows, an API extractor replaces
  the seed as another bronze source under ADR-001.
