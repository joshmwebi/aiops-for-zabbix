/*
  Items that have stopped varying.

  Zabbix cannot see this class of failure. A calculated item whose source
  agent items die keeps computing from last(), which returns the same stale
  input forever — so the item reports successfully, sixty samples an hour,
  is never marked unsupported, and every value is byte-identical. The host
  stays green while its numbers are fiction.

  THE BASELINE IS ANCHORED TO WHEN THE ITEM LAST WORKED, not to a fixed
  calendar window. An earlier version compared "the last 3 days" against
  "4 to 30 days ago", which fails the moment a freeze is older than a few
  days: the frozen period leaks into the baseline, drags the varied-ratio
  below the threshold, and the item is dismissed as one that never varied
  much. That made the detector progressively blinder the longer something
  had been broken — precisely backwards, since a long-running freeze has
  been lying for longer.

  Anchoring instead to `last_varied_at` means the baseline is always the
  period when the item was demonstrably healthy, however far back that is.
*/

{% set lookback_days     = 60 %}
{% set min_stuck_hours   = 48 %}
{% set min_samples       = 2 %}

{#
  Fraction of its healthy period the item must have spent varying. Set high
  on purpose: "varied at least once" is cleared by any service state that
  flipped during a reboot or any memory total that changed on a resize, and
  those flood the result. A continuously measured metric varies in nearly
  every hour it is collected.
#}
{% set healthy_varied_ratio = 0.8 %}

with hourly as (

    select
        itemid,
        host,
        item_name,
        metric_family,
        hour_ts,
        sample_count,
        value_min,
        value_max,
        case
            when sample_count >= {{ min_samples }} and value_min = value_max
            then true else false
        end                                             as hour_is_flat,
        case
            when sample_count >= {{ min_samples }} and value_min <> value_max
            then true else false
        end                                             as hour_varied
    from {{ ref('silver_metric_hours') }}
    where not is_zabbix_internal
      and hour_ts >= dateadd(day, -{{ lookback_days }}, current_timestamp())

),

last_good as (

    select
        itemid,
        max(case when hour_varied then hour_ts end)     as last_varied_at,
        max(hour_ts)                                    as last_reported_at,
        count(*)                                        as total_hours
    from hourly
    group by itemid

),

-- How the item behaved while it was still working: everything up to and
-- including the last hour it varied.
healthy_period as (

    select
        h.itemid,
        count(*)                                        as healthy_hours,
        count_if(h.hour_varied)                         as healthy_varied_hours,
        count_if(h.hour_varied) / nullif(count(*), 0)   as healthy_varied_ratio
    from hourly h
    join last_good g on h.itemid = g.itemid
    where g.last_varied_at is not null
      and h.hour_ts <= g.last_varied_at
    group by h.itemid

),

-- How it has behaved since. Every hour flat, and still collecting.
stuck_period as (

    select
        h.itemid,
        count(*)                                        as stuck_hours,
        count_if(h.hour_is_flat)                        as stuck_flat_hours,
        count_if(h.hour_varied)                         as stuck_varied_hours,
        avg(h.sample_count)                             as stuck_avg_samples,
        max(h.value_max)                                as stuck_at_value
    from hourly h
    join last_good g on h.itemid = g.itemid
    where g.last_varied_at is not null
      and h.hour_ts > g.last_varied_at
    group by h.itemid

),

meta as (
    select distinct itemid, host, item_name, metric_family from hourly
)

select
    m.host,
    m.itemid,
    m.item_name,
    m.metric_family,

    g.last_varied_at,
    g.last_reported_at,
    datediff(hour, g.last_varied_at, current_timestamp())    as hours_since_variation,
    datediff(hour, g.last_reported_at, current_timestamp())  as hours_since_report,

    s.stuck_hours,
    round(s.stuck_avg_samples, 1)                       as avg_samples_per_hour,
    round(s.stuck_at_value, 6)                          as stuck_at_value,

    p.healthy_hours,
    round(100 * p.healthy_varied_ratio, 1)              as healthy_varied_pct

from last_good g
join meta m         on g.itemid = m.itemid
join healthy_period p on g.itemid = p.itemid
join stuck_period  s  on g.itemid = s.itemid

where
    -- Nothing has varied since it went flat.
    s.stuck_varied_hours = 0

    -- Long enough to rule out a genuinely quiet couple of hours.
    and s.stuck_hours >= {{ min_stuck_hours }}

    -- Still collecting. An item that stopped arriving is a different
    -- failure with a different fix, and conflating them sends you to the
    -- wrong place.
    and s.stuck_avg_samples >= {{ min_samples }}

    -- And it varied continuously while healthy. This is what separates a
    -- broken sensor from a value that is legitimately constant, and it is
    -- measured over the item's own working period rather than an arbitrary
    -- window that a long freeze would have contaminated.
    and p.healthy_varied_ratio >= {{ healthy_varied_ratio }}
    and p.healthy_hours >= 24
