"""Checks on the demo that need no sandbox.

    python -m pytest synth/ -v
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import anthropic  # noqa: E402
import demo  # noqa: E402
import pytest  # noqa: E402


def test_demo_only_targets_localhost():
    """It creates hosts and raises alerts, so it must never reach a real server."""
    assert urlparse(demo.API_URL).hostname == "localhost"
    assert demo.TRAPPER_HOST == "localhost"


def test_sample_reply_matches_what_the_llm_is_asked_for():
    reply = json.loads(demo.SAMPLE_REPLY.read_text(encoding="utf-8"))
    assert set(reply) == {"headline", "probable_cause", "blast_radius", "first_action", "confidence"}
    assert len(reply["headline"]) < 100
    assert str(demo.HOST_COUNT) in reply["headline"]


def test_live_api_failure_gives_the_reason_not_a_traceback(monkeypatch):
    def refuse(_ctx):
        response = SimpleNamespace(status_code=400, request=None, headers={})
        body = {"type": "error", "error": {"message": "Your credit balance is too low"}}
        raise anthropic.BadRequestError("raw response dump", response=response, body=body)

    monkeypatch.setattr(demo.enrich, "enrich_incident", refuse)
    with pytest.raises(demo.LiveCallError, match="credit balance is too low"):
        demo.live_triage({})
