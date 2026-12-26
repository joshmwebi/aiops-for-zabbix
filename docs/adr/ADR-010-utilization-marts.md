# ADR-010: Utilisation marts, and what they can and cannot claim

**Status:** accepted · **Date:** 2026-09-01

## Context
The platform answers "what is broken" and "what will fill up". It does not
answer "is this machine being used", which is the question behind reclaiming
unused machines and letting machine owners manage their own footprint.

Coverage differs by metric: `vm.memory.util` can be present on hosts that
lack `system.cpu.util`, `proc.num` or `vm.memory.size`, and the standard
Windows template does not expose core count as a plain numeric item.

## Decisions

**Daily grain, p95 not max.** Utilisation is judged over days; a maximum is a
single spike that every machine has. The 95th percentile of hourly averages
describes sustained load, which is what a sizing decision needs.

**A two-part definition of activity.** An hour is busy above a CPU floor; a
day is active given enough busy hours. Both are dbt variables. A floor is
needed because idle Windows hosts burn a few percent continuously; a
multi-hour requirement is needed because a nightly AV scan would otherwise
make a dormant VM look used.

**Missing data is its own status.** `no_data` is distinct from `dormant`.
Silence is absence of evidence, not evidence of absence — a host whose agent
died may be working hard and invisible. Hosts that report memory but
not CPU get their own status for the same reason.

**Full outer joins across metrics.** Coverage differs between memory and CPU;
inner joining would silently drop exactly the hosts whose gaps are worth
noticing.

**Memory-only right-sizing.** Allocated RAM is knowable from
`vm.memory.size[total]`. Allocated vCPU is not — it lives in the hypervisor, not in
Zabbix telemetry. The model therefore makes no allocation claim about CPU and
reports utilisation as context. Inferring a core count would produce
confident wrong numbers in a model whose purpose is resource decisions.

**Conservative recommendations.** Peak, not average, drives the memory
verdict, and only large sustained gaps are flagged. Reclaiming RAM from a
compute host that turns out to need it costs more than leaving it
over-provisioned.

## Consequences
- Idle and over-provisioned hosts become a queryable list rather than
  something inferred by hand.
- CPU right-sizing stays out of reach until a hypervisor source is added. That
  extract would slot in as a second bronze source under ADR-001.
- Thresholds are conventions, not truths, and will need one tuning pass
  against hosts whose real usage is known.
- Nothing new is collected; these are transformations over telemetry the
  daily refresh already loads.
