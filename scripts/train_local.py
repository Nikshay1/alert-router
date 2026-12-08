"""Local LoRA dry run (sanity check only; the submitted model is trained on Adaption).

Answers one question before spending credits: does data/train.jsonl teach a small
model the task? Loss is on the completion tokens only.

usage: train_local.py --model Qwen/Qwen3.5-0.8B --out runs/local-0.8b [--epochs 2]
"""

import argparse
import json
import pathlib
import random

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = pathlib.Path(__file__).resolve().parent.parent


def encode(tok, row, max_len):
    prompt_ids = tok.apply_chat_template(
        [{"role": "user", "content": row["prompt"]}], add_generation_prompt=True, enable_thinking=False, tokenize=True
    )
    if not isinstance(prompt_ids, list):
        prompt_ids = prompt_ids["input_ids"]
    target_ids = tok(row["completion"] + tok.eos_token, add_special_tokens=False)["input_ids"]
    ids = (prompt_ids + target_ids)[:max_len]
    labels = ([-100] * len(prompt_ids) + target_ids)[:max_len]
    return ids, labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--max-len", type=int, default=768)
    ap.add_argument("--grad-accum", type=int, default=8)
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=torch.bfloat16, device_map="cuda")
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = get_peft_model(
        model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM")
    )
    model.print_trainable_parameters()

    rows = [json.loads(l) for l in (ROOT / "data" / "train.jsonl").open()]
    examples = [encode(tok, r, args.max_len) for r in rows]
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr)
    total = args.epochs * len(examples) // args.grad_accum
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: max(0.0, 1 - s / max(total, 1)))

    model.train()
    step = 0
    for epoch in range(args.epochs):
        random.Random(epoch).shuffle(examples)
        running = 0.0
        for i, (ids, labels) in enumerate(examples):
            # score only the completion: full-vocab logits over the whole prompt don't fit in 4 GB
            n_target = sum(l != -100 for l in labels)
            logits = model(input_ids=torch.tensor([ids], device="cuda"), logits_to_keep=n_target + 1).logits
            target = torch.tensor([labels[-n_target:]], device="cuda")
            loss = torch.nn.functional.cross_entropy(logits[0, :-1].float(), target[0])
            (loss / args.grad_accum).backward()
            running += loss.item()
            if (i + 1) % args.grad_accum == 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                sched.step()
                opt.zero_grad()
                step += 1
                if step % 20 == 0:
                    print(f"epoch {epoch} step {step}/{total} loss {running / (20 * args.grad_accum):.4f}", flush=True)
                    running = 0.0
    model.save_pretrained(args.out)
    print(f"saved adapter to {args.out}")


if __name__ == "__main__":
    main()
