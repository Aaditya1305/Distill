# distill

Watch the work a big model does for you, train a small local model to copy it on
tasks you repeat, and switch over once it's good enough.

Everything runs on your machine: captures, training and the model.

## Quick start (Apple Silicon Mac)

Needs Python 3.12+.

```bash
pipx install 'distill[mlx] @ git+https://github.com/modelpath-dev/Distill'
distill init
```

`distill init` checks your machine, lets you pick a small model and precision,
downloads it from Hugging Face and writes `~/.distill/config.yaml`.

```bash
distill start
```

This runs a capture proxy on `http://localhost:7777` (a launchd job) and offers to
point Claude Code (`ANTHROPIC_BASE_URL` in your shell profile) and Codex
(`openai_base_url` in `~/.codex/config.toml`, backed up first) at it. Then use
them as usual. Replies stream through untouched; each request and reply is
scrubbed of secrets and saved to `~/.distill/distill.db`.

Codex only goes through the proxy when it's logged in with an API key.

`distill stop` stops the proxy and undoes both config changes.

```bash
distill status
```

Groups what's been captured into task types and shows how many examples each
has. Common chores (commit messages, PR descriptions, docstrings, unit tests,
lint fixes, explanations) are detected directly; everything else is clustered by
a small local embedding model and shows up as `cluster-N` until you name it with
`distill tasks rename cluster-N <name>`. Steps of multi-step agent sessions are
grouped as `other` and never trained on.

```bash
distill train commit-message
```

Trains a LoRA adapter for one task on the small model (with
[mlx-lm](https://github.com/ml-explore/mlx-lm) on Apple Silicon). The student
only sees the instruction, not the teacher's long system prompt and tool list.
15% of each task's examples are held out and never trained on, so they can be
used for testing. Adapters are saved in `~/.distill/adapters/`.

Without a task name it trains every task with at least `min_examples` examples.
`distill start` also schedules this (`train_schedule`: weekly, nightly or manual).
By default scheduled training only runs when the Mac is idle and plugged in.

On an M-series Mac, training Qwen3 4B (4-bit) on ~120 examples takes about
5 minutes and peaks under 5 GB of memory.

## Commands

| Command | What it does |
|---|---|
| `distill init` | Detect hardware, pick a model, download it, write config |
| `distill model list` | Show models and whether they fit this machine |
| `distill model set <key>` | Switch model (catalog key or `org/repo`) |
| `distill start` | Start the capture proxy and hook up Claude Code / Codex |
| `distill stop` | Stop the proxy and restore their config |
| `distill status` | Task types, example counts, readiness |
| `distill tasks rename <old> <new>` | Name a task type |
| `distill train [task]` | Train now instead of waiting for the schedule |

Set `DISTILL_HOME` to keep config and data somewhere other than `~/.distill`.

## Privacy

Secrets are replaced with `<SECRET_n>` before anything is written, using the
[gitleaks](https://github.com/gitleaks/gitleaks) rule set (MIT). Raw captures
are deleted after `retention_days` (90 by default).

## License

Apache-2.0
