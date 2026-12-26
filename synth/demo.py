"""One-command demo: 40 alerts go in, one plain-English summary comes out.

    docker compose up -d
    python synth/demo.py            # no API key needed; uses a saved sample reply
    python synth/demo.py --live     # asks the LLM configured in .env instead
    python synth/demo.py --resolve  # clear the storm

Everything except the saved reply is real: the hosts, triggers and problems
exist in the sandbox Zabbix, and the grouping is the same code poll.py runs.

This script creates hosts and raises alerts, so it only ever talks to the
sandbox on localhost. It ignores ZABBIX_API_URL in .env on purpose.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests
from anthropic import AnthropicError, APIStatusError
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "alert-enrichment"))

import context  # noqa: E402
import enrich  # noqa: E402

from pipeline.zabbix_client import ZabbixClient  # noqa: E402
from pipeline.zabbix_sender import Metric, send  # noqa: E402

API_URL = "http://localhost:8080/api_jsonrpc.php"
TRAPPER_HOST = "localhost"
# Zabbix's own defaults, valid only for the throwaway sandbox.
SANDBOX_USER, SANDBOX_PASSWORD = "Admin", "zabbix"

HOST_COUNT = 40
HOSTS = [f"sim-node-{i:02d}" for i in range(1, HOST_COUNT + 1)]
GROUP = "Simulated fleet"
TEMPLATE_GROUP = "Simulated templates"
TEMPLATE = "Simulated SQL host"
ITEM_KEY = "sim.mssql.auth_failed"
TRIGGER = "MSSQL: Windows authentication is failing"

SAMPLE_REPLY = Path(__file__).with_name("sample_reply.json")


class LiveCallError(Exception):
    """The --live request to the LLM failed."""


def wait_for(what: str, check, timeout: int):
    """Call check() until it returns something truthy, or give up."""
    print(f"  waiting for {what} ...", flush=True)
    deadline = time.time() + timeout
    while True:
        result = check()
        if result:
            return result
        if time.time() > deadline:
            raise TimeoutError(f"gave up after {timeout}s waiting for {what}")
        time.sleep(3)


def login() -> str | None:
    """Session token for the sandbox, or None while it is still starting."""
    body = {
        "jsonrpc": "2.0",
        "method": "user.login",
        "params": {"username": SANDBOX_USER, "password": SANDBOX_PASSWORD},
        "id": 1,
    }
    try:
        reply = requests.post(API_URL, json=body, timeout=10).json()
    except (requests.RequestException, ValueError):
        return None
    if "incorrect" in str(reply.get("error", "")).lower():
        raise RuntimeError("the sandbox rejected Admin/zabbix; the demo needs the default sandbox login")
    return reply.get("result")


def get_or_create(zbx: ZabbixClient, kind: str, name: str, id_field: str, params: dict, name_field: str = "name") -> str:
    found = zbx.call(f"{kind}.get", {"output": [id_field], "filter": {name_field: [name]}})
    if found:
        return found[0][id_field]
    return zbx.call(f"{kind}.create", {name_field: name, **params})[f"{id_field}s"][0]


def seed(zbx: ZabbixClient) -> None:
    """Create the simulated fleet. Safe to run again: existing objects are kept."""
    groupid = get_or_create(zbx, "hostgroup", GROUP, "groupid", {})
    tgroupid = get_or_create(zbx, "templategroup", TEMPLATE_GROUP, "groupid", {})
    templateid = get_or_create(
        zbx, "template", TEMPLATE, "templateid", {"groups": [{"groupid": tgroupid}]}, name_field="host"
    )

    if not zbx.call("item.get", {"templateids": templateid, "filter": {"key_": ITEM_KEY}}):
        zbx.call(
            "item.create",
            {
                "hostid": templateid,
                "name": "SQL Server: Windows authentication failing",
                "key_": ITEM_KEY,
                "type": 2,  # trapper: values are pushed in, no agent needed
                "value_type": 3,
            },
        )
    if not zbx.call("trigger.get", {"templateids": templateid, "filter": {"description": TRIGGER}}):
        zbx.call(
            "trigger.create",
            {
                "description": TRIGGER,
                "expression": f"last(/{TEMPLATE}/{ITEM_KEY})=1",
                "priority": 4,
                "tags": [{"tag": "service", "value": "mssql"}, {"tag": "component", "value": "authentication"}],
            },
        )

    existing = {h["host"] for h in zbx.call("host.get", {"output": ["host"], "filter": {"host": HOSTS}})}
    missing = [h for h in HOSTS if h not in existing]
    if missing:
        zbx.call(
            "host.create",
            [{"host": h, "groups": [{"groupid": groupid}], "templates": [{"templateid": templateid}]} for h in missing],
        )

    # The stock "Zabbix server" host expects an agent the sandbox does not run,
    # so it raises an unrelated alert. Disable it to keep the demo to one story.
    for h in zbx.call("host.get", {"output": ["hostid"], "filter": {"host": ["Zabbix server"], "status": 0}}):
        zbx.call("host.update", {"hostid": h["hostid"], "status": 1})


def push(value: int) -> bool:
    """Send one value to every host. False until the server knows them all."""
    try:
        result = send([Metric(h, ITEM_KEY, value) for h in HOSTS], server=TRAPPER_HOST)
    except (OSError, RuntimeError):
        return False
    return result.get("processed") == HOST_COUNT


def storm_problems(zbx: ZabbixClient) -> list[dict]:
    return [p for p in context.get_active_problems(zbx) if p["name"] == TRIGGER]


def live_triage(ctx: dict) -> dict:
    """Ask the LLM, turning an API failure into one readable line."""
    try:
        return enrich.enrich_incident(ctx)
    except AnthropicError as exc:
        # A status error's message repeats the whole response; the body holds the readable part.
        body = exc.body if isinstance(exc, APIStatusError) and isinstance(exc.body, dict) else {}
        error = body.get("error")
        detail = error.get("message") if isinstance(error, dict) else None
        raise LiveCallError(f"the LLM call failed: {detail or exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="ask the LLM configured in .env")
    parser.add_argument("--resolve", action="store_true", help="clear the storm and exit")
    args = parser.parse_args()

    if args.live:
        load_dotenv(REPO_ROOT / ".env")
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("--live needs ANTHROPIC_API_KEY in .env. Run without --live to use the saved reply.")
            return 1

    print("[1/4] Sandbox")
    zbx = ZabbixClient(API_URL, wait_for("Zabbix (the first start takes a minute or two)", login, timeout=300))

    print(f"[2/4] Simulated fleet: {HOST_COUNT} hosts")
    seed(zbx)
    # Clearing first means a repeat run raises a fresh storm.
    wait_for("the server to load the hosts", lambda: push(0), timeout=180)
    wait_for("old alerts to clear", lambda: not storm_problems(zbx), timeout=120)
    if args.resolve:
        print("Storm cleared.")
        return 0

    print("[3/4] One shared service fails")
    push(1)
    wait_for(f"all {HOST_COUNT} alerts", lambda: len(storm_problems(zbx)) == HOST_COUNT, timeout=120)
    problems = storm_problems(zbx)

    print(f"\nWhat Zabbix shows: {len(problems)} separate alerts\n")
    for p in sorted(problems, key=lambda p: p["_host"])[:5]:
        print(f"  [{p['_severity_label']}] {p['_host']}  {p['name']}")
    print(f"  ... and {len(problems) - 5} more\n")

    incidents = context.group_into_incidents(problems)
    print(f"[4/4] Grouped into {len(incidents)} incident(s)")
    for incident in incidents:
        ctx = context.build_incident_context(zbx, incident)
        if args.live:
            triage = live_triage(ctx)
        else:
            print("(Saved sample reply, no LLM called. Use --live for a real one.)")
            triage = json.loads(SAMPLE_REPLY.read_text(encoding="utf-8"))
        print()
        print(enrich.format_for_console(ctx, triage))

    print("See the raw alerts at http://localhost:8080 (Admin / zabbix) under Monitoring -> Problems.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except LiveCallError as exc:
        print(f"\nDemo stopped: {exc}")
        print("Check the key, model and credit for the account in .env, or run without --live.")
        sys.exit(1)
    except (TimeoutError, RuntimeError) as exc:
        print(f"\nDemo stopped: {exc}")
        print("Is the sandbox up? Check with: docker compose ps")
        sys.exit(1)
