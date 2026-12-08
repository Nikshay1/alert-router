"""Rename an Adaption Qwen 3.5 adapter for the text-only model.

Adaption trains Qwen 3.5 as Qwen3_5ForConditionalGeneration, so LoRA keys read
`model.language_model.layers...`. AutoModelForCausalLM loads Qwen3_5ForCausalLM,
whose modules are `model.layers...`. Unrenamed, PEFT attaches the adapter to nothing.

usage: remap_adapter.py SRC_DIR DST_DIR
"""

import json
import pathlib
import shutil
import sys

from safetensors.torch import load_file, save_file


def main():
    src, dst = map(pathlib.Path, sys.argv[1:3])
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        if f.is_file() and f.name != "adapter_model.safetensors":
            shutil.copy(f, dst / f.name)
    weights = load_file(src / "adapter_model.safetensors")
    renamed = {k.replace("model.language_model.", "model."): v for k, v in weights.items()}
    save_file(renamed, dst / "adapter_model.safetensors")
    cfg = json.loads((dst / "adapter_config.json").read_text())
    cfg["base_model_name_or_path"] = "Qwen/Qwen3.5-2B"
    (dst / "adapter_config.json").write_text(json.dumps(cfg, indent=2))
    print(f"{len(renamed)} tensors -> {dst}")


if __name__ == "__main__":
    main()
