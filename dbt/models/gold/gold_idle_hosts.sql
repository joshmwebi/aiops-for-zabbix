/*
  Which hosts are allocated but not being used.

  This is the mart machine owners and managers act on: one row per host,
  describing how much of the recent window it did real work, and how long
  since it last did any.

  Two separate signals are kept apart on purpose:

    active_days         how often the host works
    days_since_active   how long since it last worked

  A host active 2 days out of 30 is lightly used. A host with 0 active days
  is dormant. They look similar in an average and need different
  conversations, so the status column distinguishes them.

  Missing evidence is never reported as absence of work. Two distinct cases:
  a host that stopped reporting entirely (no_data), and a host that reports
  memory but no CPU (partial_metrics). Treating absent CPU as
  zero would file a working machine as dormant.
*/

{% set window_days = 30 %}

with daily as (

    select
        host,
        hostid,
        day,
        cpu_pct_p95,
        mem_pct_p95,
        mem_pct_range,
        has_cpu_metric,
        is_active_day,
        is_active_by_cpu,
        is_active_by_memory
    from {{ ref('gold_host_utilization_daily') }}
    where day >= dateadd(day, -{{ window_days }}, current_date())

),

summarised as (

    select
        host,
        hostid,

        count(*)                                        as days_observed,
        count_if(is_active_day)                         as active_days,
        count_if(is_active_by_cpu)                      as active_days_by_cpu,
        count_if(is_active_by_memory)                   as active_days_by_memory,
        count_if(has_cpu_metric)                        as days_with_cpu_metric,

        max(day)                                        as last_report_day,
        max(case when is_active_day then day end)       as last_active_day,

        avg(cpu_pct_p95)                                as cpu_p95_avg,
        max(cpu_pct_p95)                                as cpu_p95_max,
        avg(mem_pct_p95)                                as mem_p95_avg,
        max(mem_pct_p95)                                as mem_p95_max,
        avg(mem_pct_range)                              as mem_range_avg

    from daily
    group by host, hostid

),

scored as (

    select
        *,
        datediff(day, last_report_day, current_date())  as days_since_report,
        datediff(day, last_active_day, current_date())  as days_since_active,
        round(100.0 * active_days / nullif(days_observed, 0), 1) as active_day_pct
    from summarised

)

select
    host,
    hostid,
    days_observed,
    active_days,
    active_day_pct,
    active_days_by_cpu,
    active_days_by_memory,
    days_with_cpu_metric,
    last_report_day,
    last_active_day,
    days_since_report,
    days_since_active,

    round(cpu_p95_avg, 2)                               as cpu_p95_avg,
    round(cpu_p95_max, 2)                               as cpu_p95_max,
    round(mem_p95_avg, 2)                               as mem_p95_avg,
    round(mem_p95_max, 2)                               as mem_p95_max,
    round(mem_range_avg, 2)                             as mem_range_avg,

    /*
      Ordered so that missing data can never be mistaken for idleness.
      partial_metrics sits above the usage verdicts on purpose: a host with
      no CPU telemetry has a memory-only view, and that deserves a caveat on
      the row rather than a confident verdict derived from half the picture.
    */
    case
        when days_since_report >= 2                     then 'no_data'
        when days_observed < 7                          then 'insufficient_history'
        when days_with_cpu_metric = 0
             and active_days = 0                        then 'partial_metrics'
        when active_days = 0                            then 'dormant'
        when days_since_active >= 14                    then 'idle'
        when active_day_pct < 20                        then 'lightly_used'
        else 'in_use'
    end                                                 as usage_status

from scored
