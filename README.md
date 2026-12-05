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

## Commands

| Command | What it does |
|---|---|
| `distill init` | Detect hardware, pick a model, download it, write config |
| `distill model list` | Show models and whether they fit this machine |
| `distill model set <key>` | Switch model (catalog key or `org/repo`) |
| `distill start` | Start the capture proxy and hook up Claude Code / Codex |
| `distill stop` | Stop the proxy and restore their config |

Set `DISTILL_HOME` to keep config and data somewhere other than `~/.distill`.

## Privacy

Secrets are replaced with `<SECRET_n>` before anything is written, using the
[gitleaks](https://github.com/gitleaks/gitleaks) rule set (MIT). Raw captures
are deleted after `retention_days` (90 by default).

## License

Apache-2.0
