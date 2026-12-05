"""Training and generation with mlx-lm (Apple Silicon).

Training runs `mlx_lm lora` in a subprocess so its memory is released when it ends.
"""

import functools
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

# progress rows look like "    20    3.389 ▼   81   0.7k" or "   369    val 1.872"
THINK = re.compile(r"^\s*<think>\s*</think>\s*")
PROGRESS = re.compile(r"^\s*\d+\s+(?:val\s+)?\d+\.\d+|^Trainable")

# LoRA settings sized for a 4B model at 4-bit on a 16 GB Mac
LORA = {
    "--batch-size": "1",
    "--grad-accumulation-steps": "4",
    "--num-layers": "8",
    "--max-seq-length": "2048",
    "--learning-rate": "1e-4",
    "--steps-per-report": "10",
}


def train(repo: str, data: Path, out: Path, iters: int, log: Callable[[str], None] = print) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "mlx_lm", "lora", "--model", repo, "--train", "--data", str(data)]
    cmd += ["--adapter-path", str(out), "--iters", str(iters), "--mask-prompt", "--grad-checkpoint"]
    cmd += ["--steps-per-eval", str(iters)]  # one validation pass, at the end
    for k, v in LORA.items():
        cmd += [k, v]
    with (
        open(out / "train.log", "w") as f,
        subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1"},  # live, plain progress
        ) as p,
    ):
        for line in p.stdout:
            f.write(line)
            if PROGRESS.match(line):
                log(line.rstrip())
    if p.returncode:
        raise RuntimeError(f"training failed (exit {p.returncode}); see {out / 'train.log'}")


def fuse(repo: str, adapter: Path, out: Path) -> None:
    """Bake the adapter into the base model: a plain mlx-lm model directory."""
    cmd = [sys.executable, "-m", "mlx_lm", "fuse", "--model", repo]
    cmd += ["--adapter-path", str(adapter), "--save-path", str(out)]
    p = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if p.returncode:
        last = p.stderr.strip().splitlines()[-1:] or [f"exit {p.returncode}"]
        raise RuntimeError(f"export failed: {last[0]}")


@functools.cache
def tokenizer(repo: str):
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")  # hides "PyTorch was not found"
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(repo)


_loaded: dict = {}


def generate(repo: str, adapter: Path | None, messages: list[dict], max_tokens: int = 512) -> str:
    from mlx_lm import generate as gen
    from mlx_lm import load

    k = (repo, str(adapter))
    if k not in _loaded:
        _loaded.clear()  # one model in memory at a time
        _loaded[k] = load(repo, adapter_path=str(adapter) if adapter else None)
    model, tok = _loaded[k]
    text = tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
    out = gen(model, tok, prompt=text, max_tokens=max_tokens)
    # some chat templates (Qwen3) wrap answers in an empty think block in training data
    return THINK.sub("", out).strip()
