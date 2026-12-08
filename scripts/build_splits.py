"""Join labels, split by alert family, and write training/eval files.

Test set: whole alert families held out (no near-duplicate leakage), and only
alerts where the two independent labelers (Claude, Codex) chose the same first tool.
Train set: every other family, using Claude's label (agreement not required).

writes:
  data/test.jsonl    id, prompt, gold (Claude label), gold_alt (Codex label)
  data/train.jsonl   prompt, completion   (Adaption raw upload: prompt/completion columns)
  data/split_stats.json
"""

import collections
import json
import pathlib
import random

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TEST_FAMILY_SHARE = 0.2
SEED = 7

SYSTEM = (
    "You route Grafana alerts. Given a firing alert, reply with one JSON object: "
    '{"tool", "args", "next", "why"}. tool is one of query_prometheus, query_loki_logs, '
    "search_tempo_traces, query_pyroscope, check_datasources_health, alerting_rules_read, "
    "get_current_oncall_users."
)


def load(name):
    path = DATA / name
    return {o["id"]: o for o in map(json.loads, path.open())} if path.exists() else {}


def prompt(alert):
    return f"{SYSTEM}\n\nAlert:\n{alert['alert_text']}"


def completion(label):
    return json.dumps({k: label[k] for k in ("tool", "args", "next", "why") if k in label})


def main():
    alerts = load("instances.jsonl")
    claude, codex = load("labels_claude.jsonl"), load("labels_codex.jsonl")

    families = sorted({a["family"] for a in alerts.values()})
    rng = random.Random(SEED)
    rng.shuffle(families)
    test_families = set(families[: round(len(families) * TEST_FAMILY_SHARE)])

    train, test, disagreed = [], [], 0
    for aid, alert in alerts.items():
        if aid not in claude:
            continue
        if alert["family"] in test_families:
            if aid in codex and codex[aid]["tool"] == claude[aid]["tool"]:
                test.append({"id": aid, "family": alert["family"], "prompt": prompt(alert),
                             "alert": alert, "gold": claude[aid], "gold_alt": codex[aid]})
            elif aid in codex:
                disagreed += 1
        else:
            train.append({"id": aid, "prompt": prompt(alert), "completion": completion(claude[aid])})

    for name, rows in (("train.jsonl", train), ("test.jsonl", test)):
        with (DATA / name).open("w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    both = [a for a in claude if a in codex]
    stats = {
        "alerts": len(alerts),
        "labeled_claude": len(claude),
        "labeled_codex": len(codex),
        "labeler_agreement": round(sum(claude[a]["tool"] == codex[a]["tool"] for a in both) / max(len(both), 1), 3),
        "test_families": len(test_families),
        "train_rows": len(train),
        "test_rows": len(test),
        "test_dropped_disagreement": disagreed,
        "train_tools": collections.Counter(json.loads(r["completion"])["tool"] for r in train).most_common(),
        "test_tools": collections.Counter(r["gold"]["tool"] for r in test).most_common(),
    }
    (DATA / "split_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
