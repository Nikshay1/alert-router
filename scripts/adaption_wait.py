"""Wait for an AutoScientist run, then download and unpack its best checkpoint.

usage: adaption_wait.py RUN_ID
env: ADAPTION_API_KEY. Adapter lands in runs/<RUN_ID>/adapter/.
"""

import pathlib
import sys
import tarfile
import time

from adaption import Adaption

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    run_id = sys.argv[1]
    client = Adaption()
    while True:
        run = client.autoscientist.get(run_id)
        print(f"{time.strftime('%H:%M:%S')} {run.status} iter={run.iterations_completed} "
              f"best_win_rate={run.best_win_rate}", flush=True)
        if run.status in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(60)
    print(run, flush=True)
    if run.status != "succeeded" or not run.download_available:
        sys.exit(1)

    out = ROOT / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "best-checkpoint.tgz"
    if not archive.exists():
        # write to .part first: an interrupted download must not look like a finished one
        partial = archive.with_suffix(".part")
        with client.autoscientist.with_streaming_response.download(run_id) as resp:
            resp.stream_to_file(partial)
        partial.rename(archive)
    # Adaption sends gzip or zstd under the same .tgz name; "r:*" detects either
    with tarfile.open(archive, "r:*") as tar:
        tar.extractall(out / "adapter", filter="data")
    print(f"unpacked to {out / 'adapter'}:", sorted(p.name for p in (out / "adapter").rglob("*")), flush=True)


if __name__ == "__main__":
    main()
