/*
  Daily CPU, memory, and process activity per host.

  The question this exists to answer is not "is anything broken" — Zabbix
  already covers that — but "is this machine doing any work". A VM can be
  allocated, idle and still look healthy to monitoring.

  Grain drops from hourly to daily deliberately: utilisation questions are
  asked in days and weeks, and daily aggregates make the idle detection in
  gold_idle_hosts stable against a single busy hour.

  p95 rather than max for CPU: a max is one spike, which every machine has.
  The 95th percentile of hourly averages describes what the host actually
  sustains, which is what right-sizing decisions need.

  Memory range (peak minus trough within the day) is carried as a second
  activity signal. CPU alone mislabels machines that hold work in memory
  without burning cycles — a host running services, or one with an open
  session and applications loaded. Memory that moves during the day means
  something happened; memory pinned flat means nothing did.
*/

with hourly as (

    select
        host,
        hostid,
        day,
        hour_ts,
        metric_family,
        value_avg,
        value_min,
        value_max
    from {{ ref('silver_metric_hours') }}
    where not is_zabbix_internal
      and metric_family in ('system.cpu.util', 'vm.memory.util', 'proc.num')

),

cpu as (

    select
        host,
        hostid,
        day,
        avg(value_avg)                                          as cpu_avg,
        percentile_cont(0.95) within group (order by value_avg)  as cpu_p95,
        max(value_max)                                          as cpu_peak,
        -- An hour counts as "busy" if sustained CPU cleared a floor. Idle
        -- Windows hosts still burn a fraction of a percent on background
        -- work, so the floor sits above that rather than at zero.
        count_if(value_avg >= {{ var('busy_cpu_pct', 3) }})     as busy_hours,
        count(*)                                                as cpu_hours_observed
    from hourly
    where metric_family = 'system.cpu.util'
    group by host, hostid, day

),

memory as (

    select
        host,
        hostid,
        day,
        avg(value_avg)                                          as mem_used_pct_avg,
        percentile_cont(0.95) within group (order by value_avg)  as mem_used_pct_p95,
        max(value_max)                                          as mem_used_pct_peak,
        min(value_min)                                          as mem_used_pct_min,
        count(*)                                                as mem_hours_observed
    from hourly
    where metric_family = 'vm.memory.util'
    group by host, hostid, day

),

processes as (

    select
        host,
        hostid,
        day,
        avg(value_avg)                                          as proc_count_avg,
        max(value_max)                                          as proc_count_peak,
        max(value_max) - min(value_min)                         as proc_count_range
    from hourly
    where metric_family = 'proc.num'
    group by host, hostid, day

)

select
    coalesce(c.host, m.host, p.host)                            as host,
    coalesce(c.hostid, m.hostid, p.hostid)                      as hostid,
    coalesce(c.day, m.day, p.day)                               as day,

    round(c.cpu_avg, 2)                                         as cpu_pct_avg,
    round(c.cpu_p95, 2)                                         as cpu_pct_p95,
    round(c.cpu_peak, 2)                                        as cpu_pct_peak,
    c.busy_hours,
    c.cpu_hours_observed,

    round(m.mem_used_pct_avg, 2)                                as mem_pct_avg,
    round(m.mem_used_pct_p95, 2)                                as mem_pct_p95,
    round(m.mem_used_pct_peak, 2)                               as mem_pct_peak,
    round(m.mem_used_pct_min, 2)                                as mem_pct_min,
    round(m.mem_used_pct_peak - m.mem_used_pct_min, 2)          as mem_pct_range,
    m.mem_hours_observed,

    round(p.proc_count_avg, 0)                                  as proc_count_avg,
    p.proc_count_peak,
    p.proc_count_range,

    -- Whether this host reports CPU at all. Some hosts may not,
    -- and without this flag their absent CPU is indistinguishable from zero
    -- CPU — which would report a working machine as dormant.
    c.cpu_hours_observed is not null                            as has_cpu_metric,

    /*
      A day is active on either of two independent signals:

        CPU   sustained load for enough hours. Catches compute work.
        Memory  the working set moved by more than a trivial amount.
                Catches interactive sessions and service hosts, which can
                run all day at 1% CPU while plainly in use.

      Either alone is enough. Requiring both would miss compute hosts
      with steady memory, and requiring CPU only misses everything the
      second signal exists to catch.
    */
    coalesce(c.busy_hours, 0) >= {{ var('busy_hours_for_active_day', 2) }}
        or coalesce(m.mem_used_pct_peak - m.mem_used_pct_min, 0)
             >= {{ var('active_mem_range_pct', 5) }}
                                                                as is_active_day,

    -- Kept separate so calibration can see which signal fired.
    coalesce(c.busy_hours, 0) >= {{ var('busy_hours_for_active_day', 2) }}
                                                                as is_active_by_cpu,
    coalesce(m.mem_used_pct_peak - m.mem_used_pct_min, 0)
        >= {{ var('active_mem_range_pct', 5) }}                 as is_active_by_memory

-- Full outer joins because coverage differs by metric: vm.memory.util may
-- be present on hosts that lack system.cpu.util or proc.num. Inner
-- joining would silently drop the hosts that differ, which are exactly the
-- ones worth noticing.
from cpu c
full outer join memory m on c.host = m.host and c.day = m.day
full outer join processes p on coalesce(c.host, m.host) = p.host
                           and coalesce(c.day, m.day) = p.day
