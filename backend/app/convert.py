"""Convert a Whisper checkpoint in safetensors format to CTranslate2.

The converter that ships with CTranslate2 needs PyTorch and Transformers (more
than 1 GB of downloads). The format is simple enough to do the same with numpy.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np


def convert_whisper(source: Path, target: Path, quantization: str = "float16") -> None:
    from ctranslate2.converters import utils
    from ctranslate2.specs import common_spec, whisper_spec
    from safetensors import safe_open

    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    generation = json.loads((source / "generation_config.json").read_text(encoding="utf-8"))

    spec = whisper_spec.WhisperSpec(
        config["encoder_layers"],
        config["encoder_attention_heads"],
        config["decoder_layers"],
        config["decoder_attention_heads"],
    )

    with safe_open(str(source / "model.safetensors"), framework="numpy") as weights:
        names = set(weights.keys())

        def get(name: str) -> np.ndarray:
            return weights.get_tensor(name).astype(np.float32)

        def linear(target_spec, prefix: str) -> None:
            target_spec.weight = get(f"{prefix}.weight")
            if f"{prefix}.bias" in names:
                target_spec.bias = get(f"{prefix}.bias")

        def norm(target_spec, prefix: str) -> None:
            target_spec.gamma = get(f"{prefix}.weight")
            target_spec.beta = get(f"{prefix}.bias")

        def attention(target_spec, prefix: str, self_attention: bool) -> None:
            split = [common_spec.LinearSpec() for _ in range(3)]
            for part, name in zip(split, ("q_proj", "k_proj", "v_proj")):
                linear(part, f"{prefix}.{name}")
                if not hasattr(part, "bias") or part.bias is None:  # k_proj has no bias in Whisper
                    part.bias = np.zeros(part.weight.shape[0], dtype=np.float32)
            if self_attention:
                utils.fuse_linear(target_spec.linear[0], split)
            else:
                utils.fuse_linear(target_spec.linear[0], split[:1])
                utils.fuse_linear(target_spec.linear[1], split[1:])
            linear(target_spec.linear[-1], f"{prefix}.out_proj")

        def layers(part_spec, side: str) -> None:
            for index, layer in enumerate(part_spec.layer):
                prefix = f"model.{side}.layers.{index}"
                attention(layer.self_attention, f"{prefix}.self_attn", True)
                norm(layer.self_attention.layer_norm, f"{prefix}.self_attn_layer_norm")
                if side == "decoder":
                    attention(layer.attention, f"{prefix}.encoder_attn", False)
                    norm(layer.attention.layer_norm, f"{prefix}.encoder_attn_layer_norm")
                linear(layer.ffn.linear_0, f"{prefix}.fc1")
                linear(layer.ffn.linear_1, f"{prefix}.fc2")
                norm(layer.ffn.layer_norm, f"{prefix}.final_layer_norm")
            part_spec.position_encodings.encodings = get(f"model.{side}.embed_positions.weight")
            norm(part_spec.layer_norm, f"model.{side}.layer_norm")

        for name in ("conv1", "conv2"):
            conv = getattr(spec.encoder, name)
            conv.weight = get(f"model.encoder.{name}.weight")
            conv.bias = get(f"model.encoder.{name}.bias")
        layers(spec.encoder, "encoder")

        embeddings = get("model.decoder.embed_tokens.weight")
        spec.decoder.embeddings.weight = embeddings
        spec.decoder.scale_embeddings = False
        layers(spec.decoder, "decoder")
        spec.decoder.projection.weight = (
            get("proj_out.weight") if "proj_out.weight" in names else embeddings
        )

    spec.config.suppress_ids = generation["suppress_tokens"]
    spec.config.suppress_ids_begin = generation["begin_suppress_tokens"]
    spec.config.alignment_heads = generation["alignment_heads"]
    spec.config.lang_ids = sorted(generation["lang_to_id"].values())
    spec.register_vocabulary(_vocabulary(source / "tokenizer.json", config["vocab_size"]))

    spec.validate()
    spec.optimize(quantization=quantization)
    target.mkdir(parents=True, exist_ok=True)
    spec.save(str(target))
    shutil.copyfile(source / "tokenizer.json", target / "tokenizer.json")


def _vocabulary(tokenizer_file: Path, size: int) -> list[str]:
    data = json.loads(tokenizer_file.read_text(encoding="utf-8"))
    by_id = {index: token for token, index in data["model"]["vocab"].items()}
    by_id.update({item["id"]: item["content"] for item in data["added_tokens"]})
    tokens = [by_id[i] for i in range(min(len(by_id), size))]
    tokens.extend(f"<|{i * 0.02:.2f}|>" for i in range(size - len(tokens)))
    return tokens


if __name__ == "__main__":  # python -m app.convert <source folder> <target folder>
    convert_whisper(Path(sys.argv[1]), Path(sys.argv[2]))
