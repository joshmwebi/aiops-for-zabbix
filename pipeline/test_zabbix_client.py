"""Tests for the Zabbix client. No server needed.

    python -m pytest pipeline/ -v
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.zabbix_client import ZabbixClient  # noqa: E402

HOST_ITEM = {"itemid": "1", "key_": "system.cpu.util", "hosts": [{"hostid": "10", "host": "sim-node-01"}]}
TEMPLATE_ITEM = {"itemid": "2", "key_": "system.cpu.util", "hosts": [{"hostid": "20", "host": "Simulated template"}]}


class FakeZabbix(ZabbixClient):
    """Answers item.get as Zabbix 7.0 does: template items are included unless templated is false."""

    def __init__(self):
        super().__init__("http://localhost", "unused")

    def call(self, method, params=None):
        assert method == "item.get"
        choices = {None: [HOST_ITEM, TEMPLATE_ITEM], False: [HOST_ITEM], True: [TEMPLATE_ITEM]}
        return choices[params.get("templated")]


def test_template_items_are_not_extracted():
    """Every host has its own copy, so a template's items are not fleet telemetry."""
    assert FakeZabbix().get_all_items() == [HOST_ITEM]
