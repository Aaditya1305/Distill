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

## Commands

| Command | What it does |
|---|---|
| `distill init` | Detect hardware, pick a model, download it, write config |
| `distill model list` | Show models and whether they fit this machine |
| `distill model set <key>` | Switch model (catalog key or `org/repo`) |

Set `DISTILL_HOME` to keep config and data somewhere other than `~/.distill`.

## License

Apache-2.0
