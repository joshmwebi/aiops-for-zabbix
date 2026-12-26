# Zabbix template for published capacity forecasts

`pipeline/publish_capacity.py` sends each host's C: drive forecast back to
Zabbix. Zabbix discards values that have no matching item, so create the items
once, in a template, and link it to the hosts.

In **Data collection -> Templates**, create a template with three items of
type **Zabbix trapper**:

| Key | Type of information | Meaning |
|---|---|---|
| `aiops.capacity.days_to_full` | Numeric (float) | projected days until full; `99999` means not filling |
| `aiops.capacity.pct_per_day` | Numeric (float) | growth in percentage points per day |
| `aiops.capacity.status` | Character | `ok`, `trending`, `warning` or `critical` |

Preview, then send:

```bash
python pipeline/publish_capacity.py --dry-run
python pipeline/publish_capacity.py
```

The sender uses TCP 10051 on the Zabbix server. Set `ZABBIX_SERVER_HOST` or
`ZABBIX_TRAPPER_PORT` if they differ from the API host and the default port. A
non-zero `failed` count usually means the template is not linked to a host.
Trapper items accept unauthenticated values, so set **Allowed hosts** on each
item to the machine that publishes.
