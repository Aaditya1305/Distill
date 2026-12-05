"""Replace secrets with <SECRET_n> placeholders before anything is stored.

Rules and allowlists come from gitleaks' default config (vendored in gitleaks.toml).
"""

import json
import math
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

POSIX = {"[:alnum:]": "a-zA-Z0-9"}


@dataclass
class Allow:
    rxs: list[re.Pattern] = field(default_factory=list)
    words: tuple[str, ...] = ()
    target: str = "secret"  # secret | match | line
    all: bool = False  # condition = AND
    paths: bool = False  # we never have a file path, so a path check never passes

    def hit(self, sec: str, match: str, line: str) -> bool:
        text = {"secret": sec, "match": match, "line": line}[self.target]
        checks = [False] if self.paths else []
        if self.rxs:
            checks.append(any(r.search(text) for r in self.rxs))
        if self.words:
            checks.append(any(w in sec.lower() for w in self.words))
        return bool(checks) and (all(checks) if self.all else any(checks))


@dataclass
class Rule:
    id: str
    rx: re.Pattern
    keys: tuple[str, ...]
    entropy: float = 0.0
    group: int | None = None
    allows: list[Allow] = field(default_factory=list)


def to_py(rx: str) -> str:
    """Translate the bits of Go regex syntax Python lacks."""
    for k, v in POSIX.items():
        rx = rx.replace(k, v)
    rx = re.sub(r"(?<!\\)((?:\\\\)*)\\z", r"\1\\Z", rx)  # Go's \z is Python's \Z (\z only exists in 3.14+)
    if "(?i)" in rx:
        # Go scopes a mid-pattern (?i) to its group; Python only allows it up front.
        # Applying it to the whole pattern can only over-redact, never miss.
        rx = "(?i)" + rx.replace("(?i)", "")
    return rx


def _allow(a: dict) -> Allow:
    return Allow(
        rxs=[re.compile(to_py(x)) for x in a.get("regexes", [])],
        words=tuple(w.lower() for w in a.get("stopwords", [])),
        target=a.get("regexTarget", "secret"),
        all=a.get("condition") == "AND",
        paths=bool(a.get("paths")),
    )


@cache
def config() -> tuple[list[Rule], Allow]:
    raw = tomllib.loads((Path(__file__).parent / "gitleaks.toml").read_text())
    out = []
    for r in raw["rules"]:
        if "regex" not in r:
            continue
        out.append(
            Rule(
                r["id"],
                re.compile(to_py(r["regex"])),
                tuple(k.lower() for k in r.get("keywords", [])),
                r.get("entropy", 0.0),
                r.get("secretGroup"),
                [_allow(a) for a in r.get("allowlists", [])],
            )
        )
    # gitleaks skips passwords on purpose (too noisy in code). We only take the
    # clear cases: a quoted literal, or an env-style assignment.
    key = r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd)["']?\s*[:=]\s*"""
    for q in ('"', "'"):
        lit = q + r"((?:[^" + q + r"\\\n]|\\.){4,}?)" + q
        out.append(Rule("password", re.compile(key + lit), ("pass", "pwd"), group=1))
    # unquoted env style; skips $VARS, $(cmd), calls and indexing
    env = r"""(?<![A-Za-z0-9])[A-Z_]*(?:PASSWORD|PASSWD|PWD)=(?![$])([^\s"'()\[\]]{4,})(?=\s|$)"""
    out.append(Rule("env-password", re.compile(env), ("pass", "pwd"), group=1))
    return out, _allow(raw["allowlist"])


def entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def _secret(m: re.Match, r: Rule) -> str:
    if r.group is not None:
        return m.group(r.group) or ""
    return m.group(1) if m.re.groups and m.group(1) else m.group(0)


def _line(text: str, m: re.Match) -> str:
    a = text.rfind("\n", 0, m.start()) + 1
    b = text.find("\n", m.end())
    return text[a : b if b >= 0 else len(text)]


def find(text: str) -> set[str]:
    rules, glob = config()
    low = text.lower()
    found = set()
    for r in rules:
        if r.keys and not any(k in low for k in r.keys):
            continue
        for m in r.rx.finditer(text):
            s = _secret(m, r)
            if not s or entropy(s) < r.entropy or glob.hit(s, s, s):
                continue
            if any(a.hit(s, m.group(0), _line(text, m)) for a in r.allows):
                continue
            found.add(s)
    return found


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for x in obj:
            yield from _strings(x)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _strings(v)


def _unescape(s: str) -> str:
    try:
        return json.loads(f'"{s}"')
    except ValueError:
        return s


class Scrubber:
    """Finds secrets across a whole capture, then replaces them everywhere.

    Scanning the serialized JSON catches secrets that only show up with their
    key next to them ({"password": "..."}); scanning each string catches ones
    that JSON escaping would hide (multi-line private keys).
    """

    def __init__(self):
        self.seen: dict[str, str] = {}

    def _collect(self, obj) -> None:
        secs = {_unescape(s) for s in find(json.dumps(obj, ensure_ascii=False))}
        for s in _strings(obj):
            secs |= find(s)
        for s in sorted(secs, key=len, reverse=True):
            self.seen.setdefault(s, f"<SECRET_{len(self.seen) + 1}>")

    def _sub(self, obj):
        if isinstance(obj, str):
            for s, tag in sorted(self.seen.items(), key=lambda x: len(x[0]), reverse=True):
                obj = obj.replace(s, tag)
            return obj
        if isinstance(obj, list):
            return [self._sub(x) for x in obj]
        if isinstance(obj, dict):
            return {self._sub(k): self._sub(v) for k, v in obj.items()}
        return obj

    def __call__(self, *objs):
        for o in objs:
            self._collect(o)
        out = [self._sub(o) for o in objs]
        return out[0] if len(out) == 1 else out
