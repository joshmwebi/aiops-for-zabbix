"""Tests for the weekly digest. Pure logic over rows: no warehouse needed.

    python -m pytest reporting/ -v
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import digest  # noqa: E402

# manager, user, host, purpose, usage_status, active_day_pct, days_since_active, reconciliation
ROWS = [
    ("Manager A", "User 1", "SIM-NODE-01", "Simulation", "in_use", 90.0, 0, "consistent"),
    ("Manager A", "User 2", "SIM-NODE-02", "Simulation", "dormant", 0.0, None, "allocated_but_unused"),
    (None, None, "SIM-NODE-03", "Spare", "in_use", 60.0, 1, "registry_stale_marked_free"),
    ("Manager B", "User 3", "SIM-SQL-01", "Database", "no_data", None, None, "agent_down"),
]


def test_worst_machine_is_listed_first():
    by_manager, _, _ = digest.build_sections(ROWS)
    assert [r["host"] for r in by_manager["Manager A"]] == ["SIM-NODE-02", "SIM-NODE-01"]


def test_broken_telemetry_is_never_counted_as_idle():
    by_manager, needs_attention, _ = digest.build_sections(ROWS)
    assert "Manager B" not in by_manager
    assert [r["host"] for r in needs_attention] == ["SIM-SQL-01"]


def test_unassigned_machine_does_not_crash_and_drift_is_reported():
    by_manager, _, drift = digest.build_sections(ROWS)
    assert "(no manager listed)" in by_manager
    assert [r["host"] for r in drift] == ["SIM-NODE-03"]


def test_rendered_digest_has_counts_and_all_sections():
    text = digest.render_markdown(*digest.build_sections(ROWS))
    assert "3 machines with usable telemetry. **1** have seen little or no use" in text
    assert "| SIM-NODE-02 | User 2 | not used at all (0% of days) | never |" in text
    assert "### Registry out of date" in text
    assert "### Monitoring gaps" in text
