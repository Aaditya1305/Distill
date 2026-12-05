import typer

from distill.cli import init, model, service

app = typer.Typer(
    no_args_is_help=True, add_completion=False, help="Distill a big model into a small local one."
)
app.command("init")(init.run)
app.command("start")(service.start)
app.command("stop")(service.stop)
app.command("proxy", hidden=True)(service.run_proxy)
app.add_typer(model.app, name="model")


def main() -> None:
    app()
