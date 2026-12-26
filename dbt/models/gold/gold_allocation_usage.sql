/*
  Allocation versus reality: the asset registry joined to observed usage.

  The registry (a hand-maintained list, mirrored into the
  asset_registry seed) says who each machine belongs to and whether it is
  considered in use. Telemetry says whether anything actually happened on
  it. Neither is trustworthy alone — registries go stale and agents die —
  so this model's real product is the reconciliation column: where the two
  sources agree, and the specific way they disagree when they don't.

  One row per compute asset in the registry, including the ones Zabbix has
  never heard of. That is a left join from the registry on purpose: an
  unmonitored machine is a finding, not a row to drop.
*/

with registry as (

    select
        upper(host)                                     as host,
        ip_address,
        upper(registry_in_use)                          as registry_in_use,
        node,
        asset_type,
        purpose,
        asset_user,
        manager
    from {{ ref('asset_registry') }}
    -- Gateways and network hardware have no utilisation to measure.
    where asset_type in ('Virtual Machine', 'Physical')

),

usage as (

    select
        upper(host)                                     as host,
        usage_status,
        active_days,
        active_day_pct,
        days_since_active,
        days_since_report,
        last_report_day,
        cpu_p95_avg,
        mem_p95_avg
    from {{ ref('gold_idle_hosts') }}

),

memory as (

    select
        upper(host)                                     as host,
        mem_allocated_gb,
        mem_pct_peak,
        memory_verdict
    from {{ ref('gold_memory_rightsizing') }}

)

select
    r.host,
    r.ip_address,
    r.node,
    r.asset_type,
    r.purpose,
    r.asset_user,
    r.manager,
    r.registry_in_use,

    u.usage_status,
    u.active_days,
    u.active_day_pct,
    u.days_since_active,
    u.days_since_report,
    u.last_report_day,
    u.cpu_p95_avg,
    u.mem_p95_avg,

    m.mem_allocated_gb,
    m.mem_pct_peak,
    m.memory_verdict,

    /*
      The reconciliation, in decreasing order of certainty:

      not_monitored              in the registry, absent from telemetry
                                 entirely — Zabbix has no agent here.
      agent_down                 monitored, but nothing has reported
                                 recently. Says nothing about usage.
      registry_stale_marked_free registry says NO, telemetry shows work.
                                 The registry is wrong; someone took the
                                 machine without the registry being updated.
      allocated_but_unused       registry says YES, telemetry shows a
                                 dormant or long-idle machine. The reclaim
                                 conversation.
      consistent                 the two sources agree.
    */
    case
        when u.host is null                             then 'not_monitored'
        when u.usage_status = 'no_data'                 then 'agent_down'
        when r.registry_in_use = 'NO'
             and u.usage_status in ('in_use', 'lightly_used')
                                                        then 'registry_stale_marked_free'
        when r.registry_in_use = 'YES'
             and u.usage_status in ('dormant', 'idle')  then 'allocated_but_unused'
        else 'consistent'
    end                                                 as reconciliation

from registry r
left join usage u on r.host = u.host
left join memory m on r.host = m.host
