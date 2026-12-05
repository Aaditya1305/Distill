import typer

from distill.cli import evals, init, model, service, takeover, tasks, train

app = typer.Typer(
    no_args_is_help=True, add_completion=False, help="Distill a big model into a small local one."
)
app.command("init")(init.run)
app.command("start")(service.start)
app.command("stop")(service.stop)
app.command("status")(tasks.status)
app.command("train")(train.cmd)
app.command("eval")(evals.cmd)
app.command("approve")(takeover.approve)
app.command("rollback")(takeover.rollback)
app.command("run")(takeover.run)
app.command("export")(takeover.export)
app.command("proxy", hidden=True)(service.run_proxy)
app.add_typer(model.app, name="model")
app.add_typer(tasks.app, name="tasks")


def main() -> None:
    app()
