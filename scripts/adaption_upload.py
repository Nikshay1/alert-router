"""Upload data/train.jsonl to Adaption as a raw prompt/completion dataset.

Free (no credits). Records the dataset id in runs/adaption.json.
env: ADAPTION_API_KEY
"""

import json
import pathlib

from adaption import Adaption

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATE = ROOT / "runs" / "adaption.json"


def main():
    client = Adaption()
    upload = ROOT / "runs" / "train_upload.jsonl"
    upload.parent.mkdir(exist_ok=True)
    with upload.open("w") as f:
        for row in map(json.loads, (ROOT / "data" / "train.jsonl").open()):
            f.write(json.dumps({"prompt": row["prompt"], "completion": row["completion"]}) + "\n")

    res = client.datasets.upload_file(
        upload,
        name="alert-router-train-v1",
        processing_mode="raw",
        column_mapping={"prompt": "prompt", "completion": "completion"},
    )
    print(res)
    dataset_id = getattr(res, "dataset_id", None) or getattr(res, "id", None)
    status = client.datasets.wait_for_completion(dataset_id)
    print(status)

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state["train_dataset_id"] = dataset_id
    STATE.write_text(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
