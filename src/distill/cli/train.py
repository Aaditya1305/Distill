import contextlib
import fcntl

import typer
from rich.console import Console

from distill import config, sched, store, tasks, train

out = Console()


def cmd(
    task: str = typer.Argument(None, help="Task name (default: every task with enough examples)"),
    force: bool = typer.Option(False, "--force", help="Train even below min_examples"),
    auto: bool = typer.Option(False, "--auto", hidden=True, help="Scheduled run: only if due"),
) -> None:
    """Train now instead of waiting for the schedule."""
    cfg = config.load()
    with lock() as ok:
        if not ok:
            out.print("training is already running")
            return
        _train(cfg, task, force, auto)


@contextlib.contextmanager
def lock():
    """One training at a time; the OS drops the lock if the process dies."""
    config.home().mkdir(parents=True, exist_ok=True)
    with open(config.home() / "train.lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _train(cfg, task, force, auto) -> None:
    db = store.connect()
    try:
        if auto:
            ok, why = sched.due(db, cfg)
            if not ok:
                print(f"not training: {why}")
                return
            train.auto(db, cfg)
            return
        tasks.group(db, cfg.holdout_fraction)
        if task:
            row = db.execute("select id, key from tasks where name = ?", (task,)).fetchone()
            if not row:
                out.print(f"[red]no task named {task!r}; see `distill status`[/red]")
                raise typer.Exit(2)
            if row["key"] == "complex":
                out.print("[red]'other' is multi-step agent work and is never trained[/red]")
                raise typer.Exit(2)
            ids = [row["id"]]
        else:
            ids = [t["id"] for t in train.trainable(db)]
        try:
            for tid in ids:
                train.run(db, cfg, tid, force=force, log=out.print)
        except RuntimeError as e:
            out.print(f"[red]{e}[/red]")
            raise typer.Exit(1) from None
    finally:
        db.close()
