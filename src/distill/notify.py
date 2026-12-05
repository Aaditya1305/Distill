"""macOS popups and Slack webhooks. Failures are logged, never raised."""

import json
import logging
import subprocess

import httpx

log = logging.getLogger("distill.notify")


def send(target: str, text: str) -> bool:
    try:
        if target == "macos":
            script = f'display notification {json.dumps(text, ensure_ascii=False)} with title "distill"'
            subprocess.run(["osascript", "-e", script], check=True, capture_output=True, timeout=10)
        elif target.startswith("slack://"):
            url = "https://" + target.removeprefix("slack://")
            httpx.post(url, json={"text": text}, timeout=10).raise_for_status()
        else:
            return False
        return True
    except (subprocess.SubprocessError, OSError, httpx.HTTPError) as e:
        log.warning("notification failed: %s", e)
        return False
