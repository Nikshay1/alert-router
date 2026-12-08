"""Hand-written keyword router: the non-ML baseline the model has to beat.

writes preds/keyword.jsonl
"""

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

RULES = [
    ("alerting_rules_read", r"watchdog|inhibitor|alertmanager.*(notif|route|receiver)|rule.*(evaluat|fail)"),
    ("check_datasources_health", r"absent\(|missing|no data|scrape|exporter.*down|datasource"),
    ("get_current_oncall_users", r"raid|smart|ipmi|hardware|fan|temperature|certificate|cert.*expir|ssl|licen[cs]e|quota|billing"),
    ("query_pyroscope", r"\bgc\b|garbage|heap|goroutine|thread|jvm|cpu.*(process|app)|memory leak"),
    ("search_tempo_traces", r"latency|slow|p9[59]|duration|5xx|http.*error|error rate"),
    ("query_loki_logs", r"crash|fail|error|reload|restart|oom|panic|reject|unhealthy|denied"),
]


def route(alert):
    text = " ".join(str(alert.get(k) or "") for k in ("alertname", "summary", "description", "expr")).lower()
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    for tool, pattern in RULES:
        if re.search(pattern, text):
            return tool
    return "query_prometheus"


def main():
    out = (ROOT / "preds").joinpath("keyword.jsonl")
    out.parent.mkdir(exist_ok=True)
    with out.open("w") as f:
        for row in map(json.loads, (ROOT / "data" / "test.jsonl").open()):
            f.write(json.dumps({"id": row["id"], "raw": json.dumps({"tool": route(row["alert"])})}) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
