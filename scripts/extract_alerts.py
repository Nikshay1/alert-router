"""Normalise public alert rules into one JSONL file: data/alerts.jsonl.

Sources:
  awesome-prometheus-alerts  (data/raw/apa_rules.yml)
  kube-prometheus manifests   (data/raw/kube-prometheus/manifests/*prometheusRule.yaml)
  prometheus-operator runbooks (data/raw/runbooks/content/runbooks/**.md), joined by alert name
"""

import json
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"


def camel(name):
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", name) if w)


def load_runbooks():
    books = {}
    for path in (RAW / "runbooks" / "content" / "runbooks").rglob("*.md"):
        if path.name.startswith("_"):
            continue
        text = path.read_text()
        diagnosis = re.search(r"## Diagnosis\s*\n(.*?)(?=\n## |\Z)", text, re.S)
        books[path.stem] = {
            "runbook_component": path.parent.name,
            "runbook_diagnosis": diagnosis.group(1).strip() if diagnosis else None,
        }
    return books


def awesome_prometheus_alerts():
    data = yaml.safe_load((RAW / "apa_rules.yml").read_text())
    for group in data["groups"]:
        for service in group["services"]:
            for exporter in service.get("exporters") or []:
                for rule in exporter.get("rules") or []:
                    yield {
                        "source": "awesome-prometheus-alerts",
                        "family": f"apa/{service['name']}",
                        "category": group["name"],
                        "service": service["name"],
                        "alertname": camel(rule["name"]),
                        "expr": rule["query"],
                        "severity": rule.get("severity"),
                        "for": rule.get("for"),
                        "summary": rule["name"],
                        "description": rule.get("description"),
                        "notes": rule.get("comments"),
                    }


def kube_prometheus():
    for path in sorted((RAW / "kube-prometheus" / "manifests").glob("*prometheusRule.yaml")):
        doc = yaml.safe_load(path.read_text())
        component = path.name.removesuffix("-prometheusRule.yaml")
        for group in doc["spec"]["groups"]:
            for rule in group["rules"]:
                if "alert" not in rule:
                    continue
                ann = rule.get("annotations", {})
                yield {
                    "source": "kube-prometheus",
                    "family": f"kp/{group['name']}",
                    "category": "Kubernetes",
                    "service": component,
                    "alertname": rule["alert"],
                    "expr": rule["expr"].strip(),
                    "severity": rule.get("labels", {}).get("severity"),
                    "for": rule.get("for"),
                    "summary": ann.get("summary"),
                    "description": ann.get("description"),
                    "notes": None,
                }


def main():
    books = load_runbooks()
    seen = set()
    rows = []
    for alert in [*kube_prometheus(), *awesome_prometheus_alerts()]:
        key = (alert["source"], alert["alertname"], alert["expr"])
        if key in seen:
            continue
        seen.add(key)
        alert.update(books.get(alert["alertname"], {"runbook_component": None, "runbook_diagnosis": None}))
        alert["id"] = f"a{len(rows):05d}"
        rows.append(alert)

    out = ROOT / "data" / "alerts.jsonl"
    with out.open("w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    with_runbook = sum(r["runbook_diagnosis"] is not None for r in rows)
    families = len({r["family"] for r in rows})
    print(f"{len(rows)} alerts, {families} families, {with_runbook} with a runbook diagnosis -> {out}")


if __name__ == "__main__":
    main()
