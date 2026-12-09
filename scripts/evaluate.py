"""Score prediction files against the held-out test set.

usage: evaluate.py [--test data/test.jsonl] preds/keyword.jsonl preds/base.jsonl ...
Each prediction line: {"id": ..., "raw": "<model output text>"}

Metrics
  valid_json      output parses as a JSON object with a known tool
  tool_acc        first tool matches the gold label (both labelers agreed on it)
  macro_f1        tool F1 averaged over the 7 tools, so the majority class can't carry it
  grounded_query  of predicted query_prometheus/query_loki_logs calls, share whose query
                  uses a metric name (PromQL) or label value (LogQL) from the alert itself
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = [
    "query_prometheus", "query_loki_logs", "search_tempo_traces", "query_pyroscope",
    "check_datasources_health", "alerting_rules_read", "get_current_oncall_users",
]
METRIC = re.compile(r"\b([a-zA-Z_:][a-zA-Z0-9_:]{3,})\s*(?:\{|\[|\)|$|\s)")
PROMQL_WORDS = {"sum", "rate", "irate", "increase", "count", "avg", "max", "min", "topk", "bottomk", "by",
                "without", "on", "ignoring", "group_left", "group_right", "and", "or", "unless", "offset",
                "absent", "changes", "delta", "deriv", "histogram_quantile", "label_replace", "time",
                "max_over_time", "min_over_time", "avg_over_time", "sum_over_time", "count_over_time",
                "predict_linear", "clamp_min", "clamp_max", "abs", "vector", "scalar", "count_values", "bool"}


def parse(raw):
    match = re.search(r"\{.*\}", raw or "", re.S)
    if not match:
        return None
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) and obj.get("tool") in TOOLS else None


def grounded(pred, alert):
    args = pred.get("args")
    # any argument value counts, so a model isn't penalised for naming the key "query" instead of "expr"
    text = " ".join(map(str, args.values())) if isinstance(args, dict) else str(args or "")
    if pred["tool"] == "query_prometheus":
        metrics = {m for m in METRIC.findall(alert["expr"]) if m not in PROMQL_WORDS}
        return any(m in text for m in metrics)
    if pred["tool"] == "query_loki_logs":
        values = {v for k, v in alert["labels"].items() if k not in ("alertname", "severity")}
        return any(v in text for v in values)
    return None


def score(test, preds):
    n = len(test)
    parsed = {i: parse(preds.get(i)) for i in test}
    valid = sum(p is not None for p in parsed.values())
    correct = sum(p is not None and p["tool"] == test[i]["gold"]["tool"] for i, p in parsed.items())

    f1s = []
    for tool in TOOLS:
        tp = sum(p is not None and p["tool"] == tool and test[i]["gold"]["tool"] == tool for i, p in parsed.items())
        fp = sum(p is not None and p["tool"] == tool and test[i]["gold"]["tool"] != tool for i, p in parsed.items())
        fn = sum(test[i]["gold"]["tool"] == tool and (p is None or p["tool"] != tool) for i, p in parsed.items())
        if tp + fp + fn:
            f1s.append(2 * tp / (2 * tp + fp + fn))

    checks = [g for i, p in parsed.items() if p is not None and (g := grounded(p, test[i]["alert"])) is not None]
    return {
        "n": n,
        "valid_json": round(valid / n, 3),
        "tool_acc": round(correct / n, 3),
        "macro_f1": round(sum(f1s) / len(f1s), 3),
        "grounded_query": round(sum(checks) / len(checks), 3) if checks else None,
    }


def main():
    args = sys.argv[1:]
    test_path = ROOT / "data" / "test.jsonl"
    if args[:1] == ["--test"]:
        test_path, args = ROOT / args[1], args[2:]
    test = {r["id"]: r for r in map(json.loads, test_path.open())}
    results = {}
    for path in args:
        preds = {r["id"]: r["raw"] for r in map(json.loads, open(path))}
        results[pathlib.Path(path).stem] = score(test, preds)
    width = max(map(len, results)) + 2
    print("model".ljust(width) + "  valid_json  tool_acc  macro_f1  grounded_query")
    for name, m in results.items():
        print(name.ljust(width) + f"  {m['valid_json']:>10}  {m['tool_acc']:>8}  {m['macro_f1']:>8}  {str(m['grounded_query']):>14}")
    (ROOT / f"results_{test_path.stem}.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
