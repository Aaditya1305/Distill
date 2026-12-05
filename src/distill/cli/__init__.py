import typer

from distill.cli import init, model

app = typer.Typer(
    no_args_is_help=True, add_completion=False, help="Distill a big model into a small local one."
)
app.command("init")(init.run)
app.add_typer(model.app, name="model")


def main() -> None:
    app()
