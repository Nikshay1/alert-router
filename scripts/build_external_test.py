"""Second test set from Grafana's own Loki/Tempo/Mimir mixins (data/raw/grafana-mixins).

Never used for training. Drops any alert whose name, or name without its product
prefix, already appears anywhere in data/alerts.jsonl, so nothing near-duplicates
what the model was trained on.

writes data/external_instances.jsonl (same schema as data/instances.jsonl, ids e0000...)
"""

import json
import pathlib
import random
import re

import yaml

from render_alerts import BY_CLAUSE, LABEL_REF, MATCHER, firing_value, label_value, render

ROOT = pathlib.Path(__file__).resolve().parent.parent
PREFIX = re.compile(r"^(Mimir|Cortex|Loki|Tempo|Thanos|Prometheus|Grafana)")


def core(name):
    return PREFIX.sub("", name).lower()


def main():
    seen = {json.loads(l)["alertname"] for l in (ROOT / "data" / "alerts.jsonl").open()}
    seen_core = {core(n) for n in seen}
    out, skipped = [], 0
    for product in ("loki", "tempo", "mimir"):
        doc = yaml.safe_load((ROOT / "data" / "raw" / "grafana-mixins" / f"{product}.yaml").read_text())
        for group in doc["groups"]:
            for rule in group["rules"]:
                name = rule.get("alert")
                if not name:
                    continue
                if name in seen or core(name) in seen_core:
                    skipped += 1
                    continue
                seen.add(name)
                seen_core.add(core(name))
                ann = rule.get("annotations", {})
                expr = rule["expr"].strip()
                summary = ann.get("summary") or ann.get("message") or name
                description = ann.get("description") or (ann.get("message") if ann.get("summary") else None)

                aid = f"e{len(out):04d}"
                rng = random.Random(aid)
                names = set(LABEL_REF.findall(summary or "")) | set(LABEL_REF.findall(description or ""))
                for clause in BY_CLAUSE.findall(expr):
                    names.update(n.strip() for n in clause.split(",") if n.strip())
                names.discard("le")
                pinned = dict(MATCHER.findall(expr))
                pinned.pop("__name__", None)
                severity = rule.get("labels", {}).get("severity", "warning")
                labels = {"alertname": name, "severity": severity}
                labels.update({n: pinned.get(n) or label_value(n, rng) for n in sorted(names)})
                value = firing_value(re.sub(r"#.*", "", expr), rng)
                alert_text = "\n".join(
                    line
                    for line in [
                        f"[FIRING:1] {name}",
                        "Labels: " + ", ".join(f"{k}={v}" for k, v in labels.items()),
                        f"Summary: {render(summary, labels, value)}",
                        f"Description: {render(description, labels, value)}" if description else None,
                        f"Rule query: {re.sub(r'#.*', '', expr).strip()}",
                        f"For: {rule['for']}" if rule.get("for") else None,
                        f"Value: {value}",
                    ]
                    if line
                )
                out.append({
                    "id": aid, "source": f"grafana-{product}-mixin", "family": f"ext/{product}/{group['name']}",
                    "alertname": name, "expr": expr, "severity": severity, "summary": summary,
                    "description": description, "labels": labels, "value": value, "alert_text": alert_text,
                })
    path = ROOT / "data" / "external_instances.jsonl"
    with path.open("w") as f:
        f.writelines(json.dumps(r) + "\n" for r in out)
    print(f"{len(out)} new alerts, {skipped} skipped as already seen -> {path}")


if __name__ == "__main__":
    main()
