# synth

A simulated fleet and alert storm for the local sandbox.

```bash
docker compose up -d
python synth/demo.py            # 40 alerts in, one summary out; no API key needed
python synth/demo.py --live     # real LLM reply, using the key in .env
python synth/demo.py --resolve  # clear the storm
```

**What is real:** the 40 hosts, their triggers and alerts in Zabbix, and the
grouping code. **What is not:** without `--live`, the summary text is a saved
sample (`sample_reply.json`) written for this demo.

The script only talks to `localhost`, whatever `.env` says, because it creates
hosts and raises alerts. It also disables the sandbox's stock "Zabbix server"
host, which would otherwise raise an unrelated alert.

Synthetic history for the warehouse is planned, not built.
