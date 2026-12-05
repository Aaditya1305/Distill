import contextlib
import platform
import sqlite3
import time

import httpx
import typer
from rich.console import Console
from rich.prompt import Confirm

from distill import config, proxy, service, store

out = Console()


def wait_up(port: int, secs: float = 30) -> bool:
    end = time.monotonic() + secs
    while time.monotonic() < end:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/distill/health", timeout=1).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    return False


def start(
    foreground: bool = typer.Option(False, "--foreground", help="Run in this terminal instead of launchd"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Update shell and Codex config without asking"),
) -> None:
    """Start the capture proxy in the background."""
    cfg = config.load()
    port = cfg.proxy_port
    if foreground:
        run_proxy(port)
        return
    if platform.system() != "Darwin":
        out.print(
            "Background mode uses launchd (macOS). On Linux run `distill proxy` under systemd or Docker."
        )
        raise typer.Exit(1)

    service.install(port)
    if not wait_up(port):
        out.print(f"[red]proxy didn't come up; see {config.home() / 'proxy.log'}[/red]")
        raise typer.Exit(1)
    out.print(f"capture proxy running on http://localhost:{port}")
    if cfg.train_schedule != "manual":
        service.install_trainer()
        out.print(f"training scheduled {cfg.train_schedule} ({cfg.train_when.replace('_', ' ')})")

    if "claude-code" in cfg.capture:
        p = service.profile()
        if yes or Confirm.ask(f"Add ANTHROPIC_BASE_URL to {p}?", default=True):
            if service.add_env(p, port):
                out.print(f"  added to {p}; open a new shell (or `source {p}`)")
            else:
                out.print(f"  already in {p}")
    if "codex" in cfg.capture:
        p = service.codex_path()
        if yes or Confirm.ask(f"Point Codex at the proxy ({p})?", default=True):
            try:
                bak = service.set_codex(p, port)
            except ValueError as e:
                out.print(f"  [red]{e}[/red]")
            else:
                out.print(f"  Codex config updated{f' (backup: {bak})' if bak else ''}")
                out.print("  [dim]Codex only routes through the proxy with API-key login.[/dim]")


def stop(
    keep_config: bool = typer.Option(
        False, "--keep-config", help="Leave shell and Codex config pointing here"
    ),
) -> None:
    """Stop the proxy and point Claude Code / Codex back at the provider."""
    try:
        service.uninstall()
        out.print("proxy stopped")
    except RuntimeError as e:
        out.print(f"proxy: {e}")
    with contextlib.suppress(RuntimeError):
        service.uninstall(service.TRAINER)
    if keep_config:
        return
    if service.remove_env(service.profile()):
        out.print(f"  removed ANTHROPIC_BASE_URL from {service.profile()}; open a new shell")
    if service.unset_codex(service.codex_path()):
        out.print("  Codex config restored")


def run_proxy(port: int = typer.Option(None, help="Default: proxy_port from config")) -> None:
    """Run the proxy in the foreground (used by launchd)."""
    cfg = config.load()
    try:
        db = store.connect()
        n = store.prune(db, cfg.retention_days)
        db.close()
        if n:
            print(f"pruned {n} captures older than {cfg.retention_days} days")
    except sqlite3.Error as e:
        # forwarding matters more than capture; keep going without pruning
        print(f"store unavailable ({e}); proxy will forward but captures may fail")
    proxy.serve(port or cfg.proxy_port)
