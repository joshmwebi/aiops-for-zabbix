/*
  Memory right-sizing: how much RAM a host has versus how much it uses.

  Scoped to memory deliberately. Zabbix carries vm.memory.size[total] for
  each host, so allocated RAM is known. Allocated vCPU is not:
  the Windows template
  exposes core count only through a WMI item, not a plain numeric one. That
  figure lives in the hypervisor, so CPU right-sizing needs an extract this
  platform does not yet have. Rather than infer a number that would be
  wrong, this model reports CPU utilisation as context and makes no
  allocation claim about it.

  Peak rather than average drives the recommendation: RAM has to cover the
  worst moment, not the typical one. A host averaging 20% but peaking at 90%
  during a batch run is correctly sized, and averaging would have flagged
  it for a reduction that would break the run.

  ALLOCATION IS READ AS OF THE LAST OBSERVATION, NOT AS THE WINDOW MAXIMUM.
  An earlier version took max(total) across the window and combined it with
  a peak percentage from the same window. When a VM is resized mid-window
  those two come from different configurations — old total, new percentage —
  and the arithmetic produces impossible results (a peak above 100% of a
  host's own memory). Hosts whose total changed during the window
  are flagged rather than silently averaged over, because a recommendation
  built on a stale allocation is worse than no recommendation.
*/

{% set window_days = 30 %}

with memory_totals as (

    select
        host,
        hostid,
        hour_ts,
        value_max                                       as total_bytes
    from {{ ref('silver_metric_hours') }}
    where metric_family = 'vm.memory.size'
      and parameters = 'total'
      and hour_ts >= dateadd(day, -{{ window_days }}, current_timestamp())
      and not is_zabbix_internal

),

allocated as (

    select
        host,
        hostid,

        -- Current allocation: what the machine has now, which is what any
        -- resize decision must be made against.
        max_by(total_bytes, hour_ts)                    as mem_total_bytes,
        max(hour_ts)                                    as total_last_seen,

        -- Did the allocation change during the window? Compared in whole
        -- MB to ignore the small reporting jitter Windows produces.
        count(distinct round(total_bytes / 1048576))    as distinct_total_sizes,
        min(total_bytes)                                as min_total_bytes,
        max(total_bytes)                                as max_total_bytes

    from memory_totals
    group by host, hostid

),

used as (

    select
        host,
        max(mem_pct_peak)                               as mem_pct_peak,
        avg(mem_pct_p95)                                as mem_pct_p95_avg,
        avg(cpu_pct_p95)                                as cpu_pct_p95_avg,
        max(cpu_pct_peak)                               as cpu_pct_peak,
        count(*)                                        as days_observed
    from {{ ref('gold_host_utilization_daily') }}
    where day >= dateadd(day, -{{ window_days }}, current_date())
    group by host

),

joined as (

    select
        a.host,
        a.hostid,
        a.mem_total_bytes,
        a.mem_total_bytes / power(1024, 3)              as mem_total_gb,
        a.distinct_total_sizes > 1                      as allocation_changed,
        (a.max_total_bytes - a.min_total_bytes) / power(1024, 3)
                                                        as allocation_change_gb,
        u.mem_pct_peak,
        u.mem_pct_p95_avg,
        u.cpu_pct_p95_avg,
        u.cpu_pct_peak,
        u.days_observed,

        a.mem_total_bytes * u.mem_pct_peak / 100 / power(1024, 3)
                                                        as mem_peak_used_gb
    from allocated a
    join used u on a.host = u.host

)

select
    host,
    hostid,
    days_observed,

    round(mem_total_gb, 1)                              as mem_allocated_gb,
    round(mem_peak_used_gb, 1)                          as mem_peak_used_gb,
    round(mem_total_gb - mem_peak_used_gb, 1)           as mem_never_used_gb,
    round(mem_pct_peak, 1)                              as mem_pct_peak,
    round(mem_pct_p95_avg, 1)                           as mem_pct_p95_avg,

    round(cpu_pct_p95_avg, 1)                           as cpu_pct_p95_avg,
    round(cpu_pct_peak, 1)                              as cpu_pct_peak,

    allocation_changed,
    round(allocation_change_gb, 1)                      as allocation_change_gb,

    /*
      A suggested size with roughly 30% headroom above the highest usage
      observed. Deliberately not the peak itself — a machine sized to its
      own high-water mark has no room for a heavier month.

      Suppressed where the allocation changed mid-window: the percentages
      behind it come from a mix of configurations, and a confident wrong
      number is worse here than a blank.
    */
    case
        when allocation_changed then null
        when days_observed < 14 then null
        else greatest(round(mem_peak_used_gb * 1.3), 8)
    end                                                 as suggested_gb,

    /*
      Recommendations are conservative on purpose. Reclaiming RAM from a
      compute host that turns out to need it costs far more than leaving
      it over-provisioned, so only sustained, large gaps are flagged, and
      only where there is enough history to trust the peak.
    */
    case
        when allocation_changed                         then 'recently_resized'
        when days_observed < 14                         then 'insufficient_history'
        when mem_pct_peak >= 90                         then 'undersized'
        when mem_pct_peak >= 70                         then 'right_sized'
        when mem_pct_peak >= 40                         then 'lightly_used'
        else 'oversized'
    end                                                 as memory_verdict

from joined
