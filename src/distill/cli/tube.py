"""A little bubbling test tube for anything slow."""

from rich.console import Console
from rich.spinner import SPINNERS
from rich.status import Status

SPINNERS["tube"] = {
    "interval": 160,
    "frames": ["🧪    ", "🧪 .  ", "🧪 .o ", "🧪 .oO", "🧪  oO", "🧪   O", "🧪    "],
}


def busy(out: Console, text: str) -> Status:
    """Spinner line under the normal output; plain output when not a terminal."""
    return out.status(text, spinner="tube")
