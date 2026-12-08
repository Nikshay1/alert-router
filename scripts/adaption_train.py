"""Launch an AutoScientist run on the uploaded training set.

usage: adaption_train.py --model Qwen/Qwen3.5-2B [--iterations 1] [--lr 2e-4] [--epochs 2]
env: ADAPTION_API_KEY. Appends the run to runs/adaption.json.
"""

import argparse
import json
import pathlib
import uuid

from adaption import Adaption

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATE = ROOT / "runs" / "adaption.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3.5-2B")
    ap.add_argument("--iterations", type=int, default=1)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--dataset")
    args = ap.parse_args()

    state = json.loads(STATE.read_text())
    dataset_id = args.dataset or state["train_dataset_id"]
    client = Adaption()
    run = client.autoscientist.create(
        dataset_id=dataset_id,
        model=args.model,
        training_method="instruction",
        max_iterations=args.iterations,
        idempotency_key=str(uuid.uuid4()),
        hyperparams={
            "training_type": "lora",
            "n_epochs": args.epochs,
            "learning_rate": args.lr,
            "batch_size": "max",
            "lora_r": 16,
            "lora_alpha": 32,
            "lora_dropout": 0.0,
            "lora_trainable_modules": "all-linear",
            "lr_scheduler_type": "cosine",
            "warmup_ratio": 0.05,
            "max_grad_norm": 1.0,
            "weight_decay": 0.01,
            "train_on_inputs": False,
        },
    )
    print(run)
    state.setdefault("runs", []).append(
        {"id": run.id, "model": args.model, "dataset_id": dataset_id, "iterations": args.iterations,
         "lr": args.lr, "epochs": args.epochs}
    )
    STATE.write_text(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
