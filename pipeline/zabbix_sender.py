"""Send values to Zabbix trapper items.

Implements the Zabbix sender protocol directly rather than shelling out to
zabbix_sender.exe, so there is no external binary to install or keep in step
with the server version.

Why trapper items rather than the API: a trapper accepts data matched on
(host, key) over TCP 10051 with no authentication and no API token. That
means publishing capacity forecasts needs no write credential at all — the
read-only service account stays read-only.

Protocol: a 13-byte header ("ZBXD", version byte, 8-byte little-endian
payload length) followed by a JSON body.
"""

from __future__ import annotations

import json
import socket
import struct
from dataclasses import dataclass

HEADER = b"ZBXD\x01"


@dataclass
class Metric:
    """One value destined for a trapper item."""

    host: str  # must match the Zabbix *technical* host name exactly
    key: str  # must match an existing trapper item key on that host
    value: str | float | int
    clock: int | None = None  # unix seconds; server time is used when omitted


class SenderError(RuntimeError):
    pass


def send(
    metrics: list[Metric],
    server: str,
    port: int = 10051,
    timeout: int = 15,
) -> dict:
    """Push metrics and return the server's processing summary.

    The summary reports processed/failed counts. A non-zero `failed` almost
    always means the (host, key) pair does not exist as a trapper item —
    Zabbix silently discards values it cannot match, so this count is the
    only signal that the template was never applied.
    """
    if not metrics:
        return {"processed": 0, "failed": 0, "total": 0}

    payload = {
        "request": "sender data",
        "data": [
            {
                k: v
                for k, v in (
                    ("host", m.host),
                    ("key", m.key),
                    ("value", str(m.value)),
                    ("clock", m.clock),
                )
                if v is not None
            }
            for m in metrics
        ],
    }

    body = json.dumps(payload).encode("utf-8")
    packet = HEADER + struct.pack("<Q", len(body)) + body

    with socket.create_connection((server, port), timeout=timeout) as sock:
        sock.sendall(packet)

        header = _recv_exact(sock, 13)
        if not header.startswith(b"ZBXD"):
            raise SenderError(f"unexpected response header: {header!r}")

        (length,) = struct.unpack("<Q", header[5:13])
        response = json.loads(_recv_exact(sock, length).decode("utf-8"))

    if response.get("response") != "success":
        raise SenderError(f"server rejected the batch: {response}")

    return _parse_info(response.get("info", ""))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes; a short read means the server closed early."""
    chunks = []
    remaining = n
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise SenderError(f"connection closed with {remaining} bytes outstanding")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _parse_info(info: str) -> dict:
    """Turn 'processed: 12; failed: 0; total: 12; seconds spent: 0.001' into a dict."""
    out: dict[str, float] = {}
    for part in info.split(";"):
        if ":" not in part:
            continue
        key, _, value = part.partition(":")
        key = key.strip().replace(" ", "_")
        try:
            out[key] = float(value.strip())
        except ValueError:
            pass
    return out
