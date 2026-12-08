"""Turn alert rules into firing-alert notifications: data/instances.jsonl.

Each rule gets concrete label values (deterministic per alert id) and its
summary/description templates rendered, the way Alertmanager would show them.
"""

import json
import pathlib
import random
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

POOLS = {
    "instance": ["10.0.3.17:9100", "db-3:9100", "web-12.prod:9113", "172.16.4.9:9187", "cache-2:9121", "ip-10-1-2-44:9100"],
    "job": ["node", "postgres", "kubernetes-pods", "redis", "nginx", "kafka", "blackbox"],
    "namespace": ["payments", "checkout", "monitoring", "search", "auth", "data-platform"],
    "pod": ["api-7c9f8d6b5-x2kqp", "worker-5d4f9b7c8-mn4tz", "ingest-0", "kafka-2", "postgres-1", "frontend-66b8c-zz9lp"],
    "container": ["api", "worker", "ingest", "kafka", "postgres", "frontend"],
    "node": ["ip-10-1-2-44", "gke-prod-pool-a-3f2c", "worker-07", "node-12"],
    "service": ["checkout-api", "payments", "search", "user-profile"],
    "device": ["sda", "nvme0n1", "dm-0"],
    "mountpoint": ["/", "/var/lib/postgresql", "/data"],
    "persistentvolumeclaim": ["data-postgres-1", "kafka-logs-kafka-2"],
    "deployment": ["api", "worker", "frontend"],
    "statefulset": ["postgres", "kafka", "redis"],
    "daemonset": ["node-exporter", "fluent-bit"],
    "cluster": ["prod-eu-1", "prod-us-2"],
    "topic": ["orders", "payments.events", "clickstream"],
    "queue": ["emails", "billing-retry", "ingest"],
    "datname": ["orders", "users"],
    "database": ["orders", "users"],
    "host": ["db-3", "web-12", "lb-1"],
    "target": ["https://api.example.com/health", "tcp://db-3:5432"],
}

TEMPLATE = re.compile(r"{{(.*?)}}", re.S)
LABEL_REF = re.compile(r"\$labels\.([A-Za-z_][A-Za-z0-9_]*)")
BY_CLAUSE = re.compile(r"\b(?:by|on|without)\s*\(([^)]*)\)")
MATCHER = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"([^"*|.\\]+)"')
THRESHOLD = re.compile(r"(>=|<=|==|!=|>|<)\s*(-?[0-9][0-9.e+]*)\s*(?:\)|$|\b(?:and|or|unless)\b)")


def firing_value(expr, rng):
    """A value that actually breaks the rule's final threshold."""
    found = THRESHOLD.findall(expr.strip())
    if not found:
        return rng.choice(["1", "3", "17"])
    op, num = found[-1]
    n = float(num)
    if op in (">", ">="):
        v = n * rng.uniform(1.1, 1.8) if n > 0 else rng.choice([1, 2, 5])
    elif op in ("<", "<="):
        v = n * rng.uniform(0.2, 0.8) if n > 0 else -1
    elif op == "==":
        v = n
    else:
        v = n + rng.choice([1, 2])
    return f"{v:.4g}"


def label_value(name, rng):
    pool = POOLS.get(name)
    return rng.choice(pool) if pool else f"{name.replace('_', '-')}-{rng.randint(1, 9)}"


def render(text, labels, value):
    if not text:
        return text

    def repl(match):
        inner = match.group(1)
        ref = LABEL_REF.search(inner)
        if ref:
            return labels.get(ref.group(1), "")
        if "$value" in inner:
            return value
        return ""

    return re.sub(r"\s+", " ", TEMPLATE.sub(repl, text)).strip()


def main():
    rows = [json.loads(line) for line in (ROOT / "data" / "alerts.jsonl").open()]
    out = (ROOT / "data" / "instances.jsonl").open("w")
    for alert in rows:
        rng = random.Random(alert["id"])
        names = set()
        for field in ("summary", "description"):
            names.update(LABEL_REF.findall(alert.get(field) or ""))
        for clause in BY_CLAUSE.findall(alert["expr"]):
            names.update(n.strip() for n in clause.split(",") if n.strip())
        names.discard("le")
        labels = {"alertname": alert["alertname"], "severity": alert["severity"] or "warning"}
        fixed = dict(MATCHER.findall(alert["expr"]))
        fixed.pop("__name__", None)
        names.update({"instance", "job"} if alert["source"] == "awesome-prometheus-alerts" else set())
        labels.update({n: fixed.get(n) or label_value(n, rng) for n in sorted(names)})
        value = firing_value(re.sub(r"#.*", "", alert["expr"]), rng)

        alert_text = "\n".join(
            line
            for line in [
                f"[FIRING:1] {alert['alertname']}",
                "Labels: " + ", ".join(f"{k}={v}" for k, v in labels.items()),
                f"Summary: {render(alert['summary'], labels, value)}",
                f"Description: {render(alert['description'], labels, value)}" if alert["description"] else None,
                f"Rule query: {re.sub(r'#.*', '', alert['expr']).strip()}",
                f"For: {alert['for']}" if alert["for"] else None,
                f"Value: {value}",
            ]
            if line
        )
        out.write(json.dumps({**alert, "labels": labels, "value": value, "alert_text": alert_text}) + "\n")
    out.close()
    print(f"rendered {len(rows)} alerts")


if __name__ == "__main__":
    main()
