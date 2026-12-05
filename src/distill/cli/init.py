import typer
from rich.console import Console
from rich.prompt import Confirm, IntPrompt, Prompt

from distill import config, hw, models
from distill.cli.model import Prec, table

out = Console()

TOS = (
    "Note: some providers' terms limit training other models on their outputs. "
    "Check your provider's terms before approving a student."
)


def download(repo: str) -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(repo)


def pick_model(mem_gb: float, prec: str, default: str) -> str:
    out.print("\nWhich small model do you want to train?")
    out.print(table(mem_gb, prec))
    n = len(models.CATALOG)
    ok = [str(i) for i, m in enumerate(models.CATALOG, 1) if models.fits(m, prec, mem_gb)]
    i = IntPrompt.ask(
        "Choose", default=[m.key for m in models.CATALOG].index(default) + 1, choices=ok + [str(n + 1)]
    )
    if i == n + 1:
        return Prompt.ask("Hugging Face repo id (org/name)")
    return models.CATALOG[i - 1].key


def run(
    model: str = typer.Option(None, help="Catalog key or Hugging Face repo id"),
    precision: Prec = typer.Option(None),
    capture: list[str] = typer.Option(None, help="claude-code, codex, api (repeatable)"),
    notify: str = typer.Option(None, help="macos, none, or slack://<webhook>"),
    no_download: bool = typer.Option(False, "--no-download", help="Skip the model download"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Accept defaults for anything not given"),
) -> None:
    """Detect hardware, pick a model, and write the config."""
    out.print("Checking your machine…")
    m = hw.detect()
    out.print(f"  {m.label()}")
    if m.engine is None:
        out.print("[red]No supported training engine here (need Apple Silicon or an NVIDIA GPU).[/red]")
        raise typer.Exit(1)
    out.print(f"  Training engine: {m.engine}")

    if config.path().exists() and not yes and not Confirm.ask("Config exists. Overwrite?", default=False):
        raise typer.Exit(0)

    prec = precision or (
        "4bit" if yes else Prompt.ask("\nPrecision", choices=["4bit", "8bit"], default="4bit")
    )
    if not model:
        fit = models.best(prec, m.mem_gb)
        if fit is None:
            out.print(
                f"[red]No catalog model fits in {m.mem_gb:.0f} GB at {prec}. Pass --model org/repo.[/red]"
            )
            raise typer.Exit(1)
    key = model or (fit if yes else pick_model(m.mem_gb, prec, fit))

    if capture:
        srcs = capture
    elif yes:
        srcs = ["claude-code", "codex"]
    else:
        srcs = [s for s in config.SOURCES if Confirm.ask(f"Capture {s}?", default=s != "api")]

    if notify is None:
        notify = "macos" if yes else Prompt.ask("Notify via", default="macos")

    cfg = config.Config(model=key, precision=prec, engine=m.engine, capture=srcs, notify=notify)
    try:
        cfg.check()
        repo = models.repo(key, prec, m.mem_gb)
    except (ValueError, KeyError) as e:
        out.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from None

    if not no_download:
        out.print(f"Downloading {repo}…")
        download(repo)
        out.print("done")

    p = config.save(cfg)
    out.print(f"Config saved to {p}")
    out.print(f"[dim]{TOS}[/dim]")
    out.print("Next: distill start")
