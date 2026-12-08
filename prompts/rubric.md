# Labelling rubric: first diagnostic step for a firing alert

You are an on-call SRE with a Grafana stack (Prometheus, Loki, Tempo, Pyroscope, Grafana OnCall)
and the mcp-grafana tools. An alert just fired. Choose the ONE tool call that gives the most
useful information first, then up to two follow-up tools.

## Tools (pick `tool` from exactly this list)

| tool | pick it first when |
|---|---|
| `query_prometheus` | The question is "how bad, since when, which instances": saturation, thresholds, rates, counts, replication lag, queue depth, target `up`. The alert's own metric or its neighbours answer it. |
| `query_loki_logs` | The component is failing, crashing, erroring or rejecting something, and the reason lives in its logs: crash loops, failed config reloads, job failures, auth errors, replication errors, OOM kills. |
| `search_tempo_traces` | A request-serving service has high latency or a high error rate, and you need to see which requests / downstream calls are slow or failing. |
| `query_pyroscope` | A process or runtime burns CPU or memory (GC pressure, heap growth, goroutine/thread leak) and you need the code path responsible. |
| `check_datasources_health` | Telemetry itself is missing: the alert fires because data is absent or a datasource/exporter/scrape pipeline is unreachable (`absent()`, no data). |
| `alerting_rules_read` | The alert is about the alerting system itself or is a meta/heartbeat alert (Watchdog, InfoInhibitor, rule evaluation, notification delivery), so check the rule/route config first. |
| `get_current_oncall_users` | Nothing in telemetry will fix it: physical hardware, disk/RAID/SMART/IPMI faults, certificate or licence expiry, cloud quota/billing. A human with access must act; find who. |

Tie-breakers: prefer the tool whose answer would change what you do next. A threshold alert on a
resource metric is `query_prometheus` even if logs might help later. A crash/error alert is
`query_loki_logs` even though a restart-count metric exists.

## Output (one JSON object per alert, nothing else)

```json
{"id": "a00012",
 "tool": "query_prometheus",
 "args": {"expr": "topk(5, 1 - node_filesystem_avail_bytes{instance=\"db-3:9100\"} / node_filesystem_size_bytes)"},
 "next": ["query_loki_logs"],
 "why": "Confirm which mount is filling and how fast before chasing the writer."}
```

`args` by tool:
- `query_prometheus`: `{"expr": PromQL}` grounded in the alert's metric and labels
- `query_loki_logs`: `{"logql": LogQL}` using the alert's labels as stream selectors
- `search_tempo_traces`: `{"traceql": TraceQL}`
- `query_pyroscope`: `{"profile_type": "process_cpu:cpu" | "memory:alloc_space" | ..., "selector": "{...}"}`
- `check_datasources_health`, `alerting_rules_read`, `get_current_oncall_users`: `{}`

`next`: 0 to 2 tools from the same list, different from `tool`. `why`: one sentence, under 25 words.
