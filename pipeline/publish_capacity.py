"""Publish warehouse-derived capacity forecasts back into Zabbix.

    python pipeline/publish_capacity.py            # send
    python pipeline/publish_capacity.py --dry-run  # show what would be sent

Zabbix can tell you a volume is over 85%. It cannot tell you that a volume
at 84% is gaining four points a day and fails on Thursday, because it has no
concept of a trend across days. The warehouse computes exactly that — this
closes the loop by sending the answer back to the tool people actually watch.

Values land on trapper items (see docs/zabbix-capacity-template.md for the
one-time template setup). From there they are ordinary Zabbix metrics:
graphable, alertable, and visible on the host like anything else.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pipeline.warehouse import get_warehouse  # noqa: E402
from pipeline.zabbix_sender import Metric, send  # noqa: E402

# Only C: is published for now. Multi-volume hosts would need per-filesystem
# item keys, which means low-level discovery on the Zabbix side — worth doing
# once this proves useful, not before.
QUERY = """
select
    host,
    filesystem,
    pct_used_current,
    pct_per_day,
    days_to_full,
    status
from {db}.{schema}.gold_host_headroom
where filesystem = 'C:'
  and status != 'stale'
order by days_to_full nulls last
"""

# Zabbix has no null. A volume that is flat or shrinking has no meaningful
# depletion date, and sending 0 would read as "full today" — the opposite of
# the truth. A large sentinel keeps the item numeric while staying far
# outside any threshold anyone would alert on.
NO_DEPLETION = 99999


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print, do not send")
    args = parser.parse_args()

    load_dotenv(REPO_ROOT / ".env")

    # The sender speaks to the Zabbix *server* on 10051, not the API on 80,
    # so derive the host from the API URL and use the trapper port.
    api_url = os.environ.get("ZABBIX_API_URL")
    if not api_url:
        print("Missing ZABBIX_API_URL — check .env")
        return 1
    server = os.environ.get("ZABBIX_SERVER_HOST") or urlparse(api_url).hostname
    port = int(os.environ.get("ZABBIX_TRAPPER_PORT", "10051"))

    db = os.environ.get("SNOWFLAKE_DATABASE")
    schema = os.environ.get("SNOWFLAKE_SCHEMA", "TELEMETRY")

    with get_warehouse() as wh:
        rows = wh.fetch_all(QUERY.format(db=db, schema=schema))

    if not rows:
        print("gold_host_headroom returned no rows — has dbt run?")
        return 1

    metrics: list[Metric] = []
    for host, _fs, pct_used, pct_per_day, days_to_full, status in rows:
        metrics.extend(
            [
                Metric(host, "aiops.capacity.days_to_full",
                       round(days_to_full, 1) if days_to_full is not None else NO_DEPLETION),
                Metric(host, "aiops.capacity.pct_per_day", round(pct_per_day or 0, 4)),
                Metric(host, "aiops.capacity.status", status),
            ]
        )

    if args.dry_run:
        print(f"{len(rows)} host(s), {len(metrics)} values -> {server}:{port}\n")
        for host, _fs, pct_used, pct_per_day, days_to_full, status in rows:
            dtf = f"{days_to_full:>7.1f}d" if days_to_full is not None else "      —"
            print(f"  {host:<12} {pct_used:>6.2f}%  {pct_per_day:>+8.4f}/d  {dtf}  {status}")
        return 0

    result = send(metrics, server=server, port=port)
    failed = int(result.get("failed", 0))
    print(
        f"sent {len(metrics)} values for {len(rows)} host(s) -> "
        f"processed {int(result.get('processed', 0))}, failed {failed}"
    )

    if failed:
        # Zabbix discards values whose (host, key) has no matching trapper
        # item, so a failure count is almost always a missing template rather
        # than a transport problem.
        print(
            "\nFailures usually mean the trapper items do not exist on those hosts.\n"
            "See docs/zabbix-capacity-template.md for the one-time setup."
        )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
