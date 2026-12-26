"""Runs the real silver_items.sql on made-up items. No Snowflake needed.

    python -m pytest dbt/ -v

sqlglot translates the Snowflake SQL and DuckDB runs it in memory.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import jinja2
import pytest
import sqlglot

MODEL = Path(__file__).resolve().parent / "models" / "silver" / "silver_items.sql"

KEYS = {
    "disk": "vfs.fs.dependent.size[C:,pused]",
    "cpu": "system.cpu.util",
    "cache": "zabbix[wcache,history,pused]",
    "queue": "zabbix[queue]",
    # Looks similar, but describes a monitored host.
    "agent": "zabbix.agent.version",
}


@pytest.fixture(scope="module")
def items() -> dict[str, dict]:
    sql = jinja2.Template(MODEL.read_text(encoding="utf-8")).render(source=lambda _schema, table: table)
    db = duckdb.connect()
    db.execute(
        "create table bronze_items (itemid bigint, hostid bigint, host varchar, name varchar,"
        " key_ varchar, units varchar, value_type integer, delay varchar)"
    )
    db.executemany(
        "insert into bronze_items values (?, 1, 'sim-node-01', ?, ?, '', 0, '1m')",
        [(i, name, key) for i, (name, key) in enumerate(KEYS.items())],
    )
    result = db.execute(sqlglot.transpile(sql, read="snowflake", write="duckdb")[0])
    columns = [c[0] for c in result.description]
    return {row["name"]: row for row in (dict(zip(columns, r)) for r in result.fetchall())}


def test_filesystem_key_is_split_into_parts(items):
    disk = items["disk"]
    assert (disk["metric_family"], disk["filesystem"], disk["measurement_mode"]) == (
        "vfs.fs.dependent.size",
        "C:",
        "pused",
    )


@pytest.mark.parametrize("name", ["cache", "queue"])
def test_zabbix_own_metrics_are_flagged(items, name):
    assert items[name]["is_zabbix_internal"] is True


@pytest.mark.parametrize("name", ["disk", "cpu", "agent"])
def test_host_metrics_are_not_flagged(items, name):
    assert items[name]["is_zabbix_internal"] is False
