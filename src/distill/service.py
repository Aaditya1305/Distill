"""Background service (launchd) and the shell / Codex config hooks."""

import os
import plistlib
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from distill import config

LABEL = "dev.distill.proxy"
TRAINER = "dev.distill.train"
MARK = "# added by distill"


def plist_path(label: str = LABEL) -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{label}.plist"


def python() -> str:
    """This Python, through Homebrew's opt link when installed by brew, so the
    jobs keep working after `brew upgrade` removes the old Cellar folder."""
    return re.sub(r"/Cellar/distill/[^/]+/", "/opt/distill/", sys.executable)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _load(label: str, args: list[str], log: str, **extra) -> Path:
    job = {
        "Label": label,
        "ProgramArguments": [python(), "-m", "distill", *args],
        "EnvironmentVariables": {"DISTILL_HOME": str(config.home())},
        "StandardOutPath": str(config.home() / log),
        "StandardErrorPath": str(config.home() / log),
        **extra,
    }
    p = plist_path(label)
    p.parent.mkdir(parents=True, exist_ok=True)
    config.home().mkdir(parents=True, exist_ok=True)
    p.write_bytes(plistlib.dumps(job))
    unload(label, quiet=True)
    subprocess.run(["launchctl", "bootstrap", _domain(), str(p)], check=True)
    return p


def install(port: int) -> Path:
    """The proxy: always running."""
    return _load(LABEL, ["proxy", "--port", str(port)], "proxy.log", RunAtLoad=True, KeepAlive=True)


def install_trainer() -> Path:
    """Hourly check; `train --auto` itself decides whether training is due."""
    return _load(
        TRAINER,
        ["train", "--auto"],
        "train.log",
        StartInterval=3600,
        ProcessType="Background",
        LowPriorityIO=True,
        Nice=10,
    )


def unload(label: str = LABEL, quiet: bool = False) -> None:
    r = subprocess.run(
        ["launchctl", "bootout", f"{_domain()}/{label}"], capture_output=True, text=True, check=False
    )
    if r.returncode and not quiet:
        raise RuntimeError(r.stderr.strip() or "service not running")


def uninstall(label: str = LABEL) -> None:
    """Stop the job and remove the plist so it doesn't come back at login."""
    try:
        unload(label)
    finally:
        plist_path(label).unlink(missing_ok=True)


# shell profile


def profile() -> Path:
    sh = os.path.basename(os.environ.get("SHELL", "zsh"))
    return Path.home() / (".bashrc" if sh == "bash" else ".zshrc")


def add_env(p: Path, port: int) -> bool:
    """Append ANTHROPIC_BASE_URL to the profile. Returns False if already there."""
    line = f"export ANTHROPIC_BASE_URL=http://localhost:{port}  {MARK}"
    text = p.read_text() if p.exists() else ""
    if line in text:
        return False
    text = strip_marked(text)
    p.write_text(text + ("" if not text or text.endswith("\n") else "\n") + line + "\n")
    return True


def strip_marked(text: str) -> str:
    return "".join(ln for ln in text.splitlines(keepends=True) if MARK not in ln)


def remove_env(p: Path) -> bool:
    if not p.exists():
        return False
    text = p.read_text()
    new = strip_marked(text)
    if new != text:
        p.write_text(new)
    return new != text


# codex: openai_base_url is a top-level key in ~/.codex/config.toml


def codex_path() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"


KEY = re.compile(r"""^[ \t]*["']?openai_base_url["']?[ \t]*=.*$""", re.MULTILINE)
TABLE = re.compile(r"^[ \t]*\[", re.MULTILINE)


def _split(text: str) -> tuple[str, str]:
    """Root section (before the first [table]) and the rest."""
    m = TABLE.search(text)
    i = m.start() if m else len(text)
    return text[:i], text[i:]


def _backup(p: Path) -> Path:
    return p.with_name(p.name + ".distill-bak")


def set_codex(p: Path, port: int) -> Path | None:
    """Point Codex at the proxy. Returns the backup path if one was made.

    The backup is only taken from a file we haven't touched yet, so changing
    the port later doesn't overwrite the user's original.
    """
    url = f"http://localhost:{port}/openai/v1"
    line = f'openai_base_url = "{url}"  {MARK}'
    text = p.read_text() if p.exists() else ""
    if line in text:
        return None
    root, rest = _split(strip_marked(text))
    if KEY.search(root):
        root = KEY.sub(line, root, count=1)
    else:
        root = line + "\n" + root
    new = root + rest
    if tomllib.loads(new).get("openai_base_url") != url:
        raise ValueError(f'couldn\'t safely edit {p}; set openai_base_url = "{url}" by hand')

    bak = None
    if p.exists() and MARK not in text:
        bak = _backup(p)
        shutil.copy2(p, bak)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new)
    return bak


def unset_codex(p: Path) -> bool:
    """Drop our line, and put back the root openai_base_url we replaced, if any.

    Doesn't restore the whole backup, so edits made since `start` survive.
    """
    if not remove_env(p):
        return False
    bak = _backup(p)
    old = KEY.search(_split(bak.read_text())[0]) if bak.exists() else None
    if old and MARK not in old.group(0) and not KEY.search(_split(p.read_text())[0]):
        p.write_text(old.group(0).strip() + "\n" + p.read_text())
    return True
