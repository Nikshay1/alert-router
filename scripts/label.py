"""Label firing alerts with a frontier model, in batches, resumable.

usage: label.py claude|codex [--limit N] [--batch 25] [--jobs 4]
writes data/labels_<labeler>.jsonl (one JSON object per alert id)
"""

import argparse
import concurrent.futures as cf
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUBRIC = (ROOT / "prompts" / "rubric.md").read_text()
TOOLS = {
    "query_prometheus", "query_loki_logs", "search_tempo_traces", "query_pyroscope",
    "check_datasources_health", "alerting_rules_read", "get_current_oncall_users",
}


def prompt_for(batch):
    alerts = "\n\n".join(f"### id={a['id']}\n{a['alert_text']}" for a in batch)
    return (
        f"{RUBRIC}\n\n## Alerts\n\n{alerts}\n\n"
        f"Return exactly {len(batch)} lines of JSON (JSONL), one per alert id above, in order. "
        "No prose, no code fences."
    )


def run_model(labeler, prompt):
    if labeler == "claude":
        cmd = ["claude", "-p", "--model", "sonnet", "--output-format", "text"]
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=900)
    else:
        cmd = ["codex", "exec", "-m", "gpt-6.2-sol", "-c", "model_reasoning_effort=medium",
               "--skip-git-repo-check", "-s", "read-only", prompt]
        res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    if res.returncode:
        raise RuntimeError(res.stderr[-500:])
    return res.stdout


def parse(text, ids):
    got = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("id") in ids and obj.get("tool") in TOOLS:
            got[obj["id"]] = obj
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labeler", choices=["claude", "codex"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--batch", type=int, default=25)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--input", default="instances.jsonl", help="file under data/ to label")
    ap.add_argument("--tag", default="", help="suffix for the output file, e.g. _external")
    args = ap.parse_args()

    out_path = ROOT / "data" / f"labels_{args.labeler}{args.tag}.jsonl"
    done = {json.loads(l)["id"] for l in out_path.open()} if out_path.exists() else set()
    todo = [json.loads(l) for l in (ROOT / "data" / args.input).open()]
    todo = [a for a in todo if a["id"] not in done][: args.limit]
    batches = [todo[i : i + args.batch] for i in range(0, len(todo), args.batch)]
    print(f"{args.labeler}: {len(done)} done, {len(todo)} to label in {len(batches)} batches", flush=True)

    def work(batch):
        return parse(run_model(args.labeler, prompt_for(batch)), {a["id"] for a in batch})

    with out_path.open("a") as out, cf.ThreadPoolExecutor(args.jobs) as pool:
        for fut in cf.as_completed([pool.submit(work, b) for b in batches]):
            try:
                labels = fut.result()
            except Exception as exc:  # a failed batch is retried on the next run
                print(f"batch failed: {exc}", flush=True)
                continue
            for obj in labels.values():
                out.write(json.dumps(obj) + "\n")
            out.flush()
            print(f"+{len(labels)}", flush=True)


if __name__ == "__main__":
    main()
