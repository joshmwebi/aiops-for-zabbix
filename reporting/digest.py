"""Weekly utilisation digest, grouped by manager, posted to Teams.

    python reporting/digest.py --dry-run     # print, send nothing
    python reporting/digest.py               # post to the channel

Reads gold_allocation_usage and posts one message with a section per
manager: their team's machines, who holds each, and how much it has been
used. Pushed rather than hosted, so nobody has to remember to visit a
dashboard.

Deliberately excludes hosts whose telemetry is not trustworthy yet. A
reclaim conversation opened on bad data costs more credibility than it
saves compute, so partial_metrics and no_data hosts are reported as a
separate "needs attention" line rather than folded in as idle.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pipeline.warehouse import get_warehouse  # noqa: E402

QUERY = """
select
    coalesce(manager, '(no manager listed)')    as manager,
    asset_user,
    host,
    purpose,
    usage_status,
    active_day_pct,
    days_since_active,
    reconciliation
from {db}.{schema}.gold_allocation_usage
where asset_type in ('Virtual Machine', 'Physical')
  and purpose is not null
order by manager nulls last, asset_user
"""

# How each status is presented. Ordered worst-first within a manager's
# section so the rows that need a decision are read first.
STATUS_ORDER = {
    "dormant": 0,
    "idle": 1,
    "lightly_used": 2,
    "in_use": 3,
    "partial_metrics": 4,
    "no_data": 5,
    "insufficient_history": 6,
}

STATUS_LABEL = {
    "dormant": "not used at all",
    "idle": "idle",
    "lightly_used": "lightly used",
    "in_use": "in use",
    "partial_metrics": "monitoring incomplete",
    "no_data": "not reporting",
    "insufficient_history": "too new to judge",
}

# Statuses where the machine, not the person, is the problem. These are
# reported separately so nobody is asked about a VM whose telemetry is
# broken.
UNTRUSTWORTHY = {"partial_metrics", "no_data", "insufficient_history"}


def build_sections(rows: list[tuple]) -> tuple[dict, list, list]:
    """Group rows by manager, and pull out the two cross-cutting lists."""
    by_manager: dict[str, list] = defaultdict(list)
    needs_attention: list = []
    registry_drift: list = []

    for (manager, user, host, purpose, status, pct, days_idle, recon) in rows:
        # The query coalesces this, but don't depend on that — a null key
        # makes the section sort blow up, and a digest that crashes on an
        # unassigned machine is worse than one that labels it.
        manager = manager or "(no manager listed)"
        record = {
            "user": user or "unassigned",
            "host": host,
            "purpose": purpose,
            "status": status,
            "pct": pct,
            "days_idle": days_idle,
        }

        if status in UNTRUSTWORTHY:
            needs_attention.append(record)
        else:
            by_manager[manager].append(record)

        if recon == "registry_stale_marked_free":
            registry_drift.append(record)

    for records in by_manager.values():
        records.sort(key=lambda r: (STATUS_ORDER.get(r["status"], 9), -(r["pct"] or 0)))

    return by_manager, needs_attention, registry_drift


def render_markdown(by_manager: dict, needs_attention: list, drift: list) -> str:
    """Teams renders a useful subset of markdown; tables and bold work."""
    out: list[str] = [f"## Fleet utilisation — week of {date.today():%d %B %Y}", ""]

    reclaim = sum(
        1
        for records in by_manager.values()
        for r in records
        if r["status"] in ("dormant", "idle")
    )
    total = sum(len(v) for v in by_manager.values())
    out.append(
        f"{total} machines with usable telemetry. "
        f"**{reclaim}** have seen little or no use in the last 30 days."
    )
    out.append("")

    for manager in sorted(by_manager):
        records = by_manager[manager]
        out.append(f"### {manager}")
        out.append("")
        out.append("| Machine | Assigned to | Usage | Last active |")
        out.append("| --- | --- | --- | --- |")
        for r in records:
            usage = STATUS_LABEL.get(r["status"], r["status"])
            if r["pct"] is not None:
                usage += f" ({r['pct']:.0f}% of days)"
            last = (
                "never"
                if r["days_idle"] is None
                else "today"
                if r["days_idle"] == 0
                else f"{r['days_idle']}d ago"
            )
            out.append(f"| {r['host']} | {r['user']} | {usage} | {last} |")
        out.append("")

    if drift:
        out.append("### Registry out of date")
        out.append("")
        out.append(
            "Marked as free in the asset registry, but telemetry "
            "shows them in use:"
        )
        out.append("")
        for r in drift:
            out.append(f"- **{r['host']}** ({r['purpose']}) — {r['pct']:.0f}% of days active")
        out.append("")

    if needs_attention:
        out.append("### Monitoring gaps")
        out.append("")
        out.append(
            "Usage cannot be judged for these — the telemetry is incomplete, "
            "so they are excluded from the counts above:"
        )
        out.append("")
        for r in needs_attention:
            out.append(
                f"- **{r['host']}** ({r['user']}) — {STATUS_LABEL.get(r['status'], r['status'])}"
            )
        out.append("")

    out.append("---")
    out.append(
        "_Usage is measured from CPU and memory telemetry: a day counts as "
        "active if the machine sustained real load or its memory working set "
        "moved. Numbers cover the last 30 days._"
    )
    return "\n".join(out)


def post_to_teams(markdown: str, webhook: str) -> None:
    """Adaptive Card, so the message renders as a card rather than raw text."""
    card = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "type": "AdaptiveCard",
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "version": "1.4",
                    "body": [
                        {
                            "type": "TextBlock",
                            "text": markdown,
                            "wrap": True,
                        }
                    ],
                },
            }
        ],
    }
    response = requests.post(webhook, json=card, timeout=30)
    response.raise_for_status()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print, do not post")
    args = parser.parse_args()

    load_dotenv(REPO_ROOT / ".env")

    db = os.environ.get("SNOWFLAKE_DATABASE")
    schema = os.environ.get("SNOWFLAKE_SCHEMA", "TELEMETRY")

    with get_warehouse() as wh:
        rows = wh.fetch_all(QUERY.format(db=db, schema=schema))

    if not rows:
        print("gold_allocation_usage returned nothing — has dbt run?")
        return 1

    by_manager, needs_attention, drift = build_sections(rows)
    markdown = render_markdown(by_manager, needs_attention, drift)

    if args.dry_run:
        print(markdown)
        return 0

    webhook = os.environ.get("TEAMS_WEBHOOK_URL")
    if not webhook:
        print("No TEAMS_WEBHOOK_URL in .env. Use --dry-run to preview instead.")
        return 1

    post_to_teams(markdown, webhook)
    print(f"posted digest — {len(by_manager)} managers, {len(rows)} machines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
