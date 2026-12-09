"""Run a Hugging Face model (optionally + LoRA adapter) over data/test.jsonl.

usage: predict_local.py --model Qwen/Qwen3.5-0.8B [--adapter path] [--rubric] --out preds/base.jsonl
--rubric prepends the full labelling rubric (the "prompted base model" baseline).
"""

import argparse
import json
import pathlib

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--adapter")
    ap.add_argument("--rubric", action="store_true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-new-tokens", type=int, default=256)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--test", default="data/test.jsonl")
    ap.add_argument("--4bit", dest="four_bit", action="store_true", help="load in 4-bit to fit a 4 GB GPU")
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.model)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    quant = None
    if args.four_bit:
        from transformers import BitsAndBytesConfig

        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16)
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        device_map=device,
        quantization_config=quant,
    )
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
        loaded = sum(p.abs().sum().item() for n, p in model.named_parameters() if "lora_B" in n)
        if loaded == 0:
            raise SystemExit(f"adapter {args.adapter} matched no trained weights (module names differ?)")
    model.eval()

    rubric = (ROOT / "prompts" / "rubric.md").read_text() if args.rubric else ""
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(exist_ok=True)
    done = {json.loads(l)["id"] for l in out_path.open()} if out_path.exists() else set()
    rows = [r for r in map(json.loads, (ROOT / args.test).open()) if r["id"] not in done][: args.limit]

    with out_path.open("a") as out:
        for i, row in enumerate(rows):
            content = f"{rubric}\n\n{row['prompt']}" if rubric else row["prompt"]
            inputs = tok.apply_chat_template(
                [{"role": "user", "content": content}],
                add_generation_prompt=True,
                return_tensors="pt",
                return_dict=True,
                enable_thinking=False,
            ).to(device)
            with torch.no_grad():
                gen = model.generate(**inputs, max_new_tokens=args.max_new_tokens, do_sample=False)
            raw = tok.decode(gen[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
            out.write(json.dumps({"id": row["id"], "raw": raw}) + "\n")
            out.flush()
            if i % 20 == 0:
                print(f"{i}/{len(rows)}", flush=True)


if __name__ == "__main__":
    main()
