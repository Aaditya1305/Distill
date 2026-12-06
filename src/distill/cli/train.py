import contextlib
import fcntl

import typer
from rich.console import Console

from distill import config, evals, sched, store, tasks, train
from distill.cli.tube import busy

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
        train.clean_data()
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
            if ok:
                train.auto(db, cfg)
            else:
                print(f"not training: {why}")
            # test every untested run, including ones a crash or earlier error left behind
            todo = evals.pending(db)
            if todo and cfg.train_schedule != "manual" and (ok or sched.free(cfg)[0]):
                for tid in todo:
                    try:
                        evals.evaluate(db, cfg, tid)
                    except (RuntimeError, OSError, ValueError) as e:  # one bad task shouldn't stop the rest
                        print(f"eval failed for task {tid}: {e}")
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
                with busy(out, "Training…"):
                    ok = train.run(db, cfg, tid, force=force, log=out.print)
                if ok:
                    with busy(out, "Testing on held-out examples…"):
                        evals.evaluate(db, cfg, tid, log=out.print)
        except RuntimeError as e:
            out.print(f"[red]{e}[/red]")
            raise typer.Exit(1) from None
    finally:
        db.close()
