"""Re-render training alerts with fresh label values, oversampling rare first tools.

Each variant keeps the rule and its label but draws new values for the free labels
(the ones not pinned by the rule's own matchers), and rewrites those values inside
the completion's queries, so the model learns to copy labels from the alert it sees.
Only training families are touched; data/test.jsonl is never read or changed.

writes data/train_variants.jsonl (prompt, completion) = originals + variants
"""

import json
import pathlib
import random
import re

from build_splits import SYSTEM, completion
from render_alerts import MATCHER, label_value, render

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EXTRA = {"query_prometheus": 0, "query_loki_logs": 1}
EXTRA_RARE = 4


def rewrite(text, old, new):
    for key, old_value in old.items():
        new_value = new.get(key)
        if not old_value or new_value == old_value or len(old_value) < 3:
            continue
        text = re.sub(rf"(?<![\w.-]){re.escape(old_value)}(?![\w.-])", new_value, text)
    return text


def main():
    instances = {o["id"]: o for o in map(json.loads, (DATA / "instances.jsonl").open())}
    labels = {o["id"]: o for o in map(json.loads, (DATA / "labels_claude.jsonl").open())}
    train_ids = [r["id"] for r in map(json.loads, (DATA / "train.jsonl").open())]

    rows = [json.loads(l) for l in (DATA / "train.jsonl").open()]
    for aid in train_ids:
        alert, label = instances[aid], labels[aid]
        pinned = dict(MATCHER.findall(alert["expr"]))
        for k in range(EXTRA.get(label["tool"], EXTRA_RARE)):
            rng = random.Random(f"{aid}-variant-{k}")
            new_labels = {
                n: (v if n in ("alertname", "severity") or n in pinned else label_value(n, rng))
                for n, v in alert["labels"].items()
            }
            text = alert["alert_text"]
            text = text.replace(
                "Labels: " + ", ".join(f"{n}={v}" for n, v in alert["labels"].items()),
                "Labels: " + ", ".join(f"{n}={v}" for n, v in new_labels.items()),
            )
            for field in ("summary", "description"):
                if alert.get(field):
                    old_line = render(alert[field], alert["labels"], alert["value"])
                    new_line = render(alert[field], new_labels, alert["value"])
                    text = text.replace(old_line, new_line)
            new_completion = rewrite(completion(label), alert["labels"], new_labels)
            rows.append({"id": f"{aid}-v{k}", "prompt": f"{SYSTEM}\n\nAlert:\n{text}", "completion": new_completion})

    with (DATA / "train_variants.jsonl").open("w") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    tools = {}
    for r in rows:
        t = json.loads(r["completion"])["tool"]
        tools[t] = tools.get(t, 0) + 1
    print(len(rows), "rows", sorted(tools.items(), key=lambda x: -x[1]))


if __name__ == "__main__":
    main()
