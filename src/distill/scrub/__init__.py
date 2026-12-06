"""Replace secrets with <SECRET_n> placeholders before anything is stored.

Rules and allowlists come from gitleaks' default config (vendored in gitleaks.toml).
"""

import json
import math
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from functools import cache, lru_cache
from pathlib import Path

POSIX = {"[:alnum:]": "a-zA-Z0-9"}
# a value stored under one of these keys is a secret, whatever it looks like
CRED_KEYS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "clientsecret",
    "apikey",
    "authtoken",  # not bare "token": OpenAI logprobs use it for ordinary words
    "accesstoken",
    "refreshtoken",
    "authorization",
    "privatekey",
)


SHORT = 6  # secrets shorter than this are only replaced where they were found


FLAGS = {"is", "has", "use", "show", "require", "enable"}  # is_secret, hasPassword: booleans


def _cred(key) -> bool:
    """password, db_password, OPENAI_API_KEY, x-auth-token, ... but not flags like is_secret."""
    if not isinstance(key, str):
        return False
    words = re.split(r"[-_ ]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).lower())
    return "".join(words).endswith(CRED_KEYS) and not (len(words) > 1 and words[0] in FLAGS)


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
    # clear cases: a quoted literal, an env-style assignment, a YAML value, a CLI flag.
    key = r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd)["']?\s*[:=]\s*"""
    for q in ('"', "'"):
        lit = q + r"((?:[^" + q + r"\\\n]|\\.)+?)" + q
        out.append(Rule("password", re.compile(key + lit), ("pass", "pwd"), group=1))
    # unquoted env style; skips $VARS, $(cmd), calls and indexing
    env = r"""(?<![A-Za-z0-9])[A-Z_]*(?:PASSWORD|PASSWD|PWD)=(?![$])([^\s"'()\[\]]+)(?=\s|$)"""
    out.append(Rule("env-password", re.compile(env), ("pass", "pwd"), group=1))
    # YAML: skip references and block scalars (code-like values are dropped in hits());
    # a comment needs a space before #
    yaml = (
        r"""(?im)^\s*[\w.-]*(?:password|passwd)\s*:[ \t]+(?!["'|>&*!{\[]|\$\{)"""
        r"""(\S(?:[^\n]*?\S)?)(?:[ \t]+#[^\n]*)?[ \t]*$"""
    )
    out.append(Rule("yaml-password", re.compile(yaml), ("pass",), group=1))
    flag = r"""(?i)(?<![\w-])--?(?:password|passwd|pwd)[= ]"""
    out.append(Rule("flag-password", re.compile(flag + r"""(?![$-])([^\s"']+)"""), ("pass", "pwd"), group=1))
    for q in ('"', "'"):
        quoted = re.compile(flag + q + r"((?:[^" + q + r"\\\n]|\\.)+)" + q)
        out.append(Rule("flag-password", quoted, ("pass", "pwd"), group=1))
    return out, _allow(raw["allowlist"])


def entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def _group(m: re.Match, r: Rule) -> int:
    if r.group is not None:
        return r.group
    return 1 if m.re.groups and m.group(1) else 0


def _secret(m: re.Match, r: Rule) -> str:
    return m.group(_group(m, r)) or ""


def _line(text: str, m: re.Match) -> str:
    a = text.rfind("\n", 0, m.start()) + 1
    b = text.find("\n", m.end())
    return text[a : b if b >= 0 else len(text)]


TYPE_WORDS = {
    "str",
    "string",
    "int",
    "integer",
    "float",
    "number",
    "bool",
    "boolean",
    "bytes",
    "any",
    "none",
    "null",
    "undefined",
    "optional",
    "secretstr",
    "list",
    "dict",
    "union",
    "unknown",
    "char",
    "text",
    "varchar",
    "field",
    "column",
    "true",
    "false",
}


def _codelike(v: str) -> bool:
    """A type annotation or expression, not a YAML value: `str`, `string | null;`,
    `Optional[str] = None`, `process.env.X`, `getPassword()`, `password,` (a JS property).
    SHORTCUT: a YAML password ending in , or ; or shaped like a.b is treated as code and kept.
    Parse the surrounding text as YAML if real configs show that shape."""
    v = re.sub(r"\s+//.*$", "", v)  # a trailing JS/TS comment
    if v.endswith((",", ";")) or " = " in v:
        return True
    if re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\(.*\)|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", v):
        return True  # a call or a dotted path
    words = [w for w in re.split(r"[\s|\[\](),=<>?:]+", v.lower()) if w]
    return any(w in TYPE_WORDS for w in words) and all(w in TYPE_WORDS or w.isdigit() for w in words)


def hits(text: str) -> set[tuple[str, int]]:
    """(secret, where it starts in text) for every hit."""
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
            if r.id == "yaml-password" and _codelike(s):
                continue
            found.add((s, m.start(_group(m, r))))
    return found


def find(text: str) -> set[str]:
    return {s for s, _ in hits(text)}


def _strings(obj):
    """Every string, including those inside JSON encoded in a string."""
    if isinstance(obj, str):
        yield obj
        if (p := _parsed(obj)) is not None:
            yield from _strings(p)
    elif isinstance(obj, list):
        for x in obj:
            yield from _strings(x)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _strings(v)


@lru_cache(maxsize=256)
def _parsed(s: str):
    """A JSON object or array encoded in a string, like tool-call arguments. Read-only: it's cached."""
    if s.lstrip()[:1] not in ("{", "["):
        return None
    try:
        v = json.loads(s)
    except ValueError:
        return None
    return v if isinstance(v, dict | list) else None


# A field named "password" in a tool's JSON schema describes an argument; it isn't one.
# Schemas sit under these keys inside a request's tool or output-format specs.
SPECS = {"tools", "functions", "response_format", "format"}
SCHEMAS = {"input_schema", "parameters", "schema"}


JSON_TYPES = {"string", "number", "integer", "boolean", "object", "array", "null"}


def _schema(k, spec: bool) -> bool:
    return spec and k in SCHEMAS


def _holds(k, v) -> bool:
    """Does key k hold a credential value? A schema document's {"password": {"type": "string"}} doesn't."""
    if not (_cred(k) and isinstance(v, dict)):
        return _cred(k)
    t = v.get("type")
    types = t if isinstance(t, list) else [t]
    return not (types and all(isinstance(x, str) and x in JSON_TYPES for x in types))


def _cred_values(obj, inside: bool = False, spec: bool = False):
    """Every value stored under a credential key, at any depth, outside tool schemas."""
    if isinstance(obj, str):
        if inside:
            if obj:
                yield obj  # the whole value, even if it holds JSON
        elif (p := _parsed(obj)) is not None:
            yield from _cred_values(p)
    elif isinstance(obj, int | float) and not isinstance(obj, bool):
        if inside:
            yield str(obj)
    elif isinstance(obj, list):
        for x in obj:
            yield from _cred_values(x, inside, spec)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if not _schema(k, spec):
                yield from _cred_values(v, inside or _holds(k, v), spec or k in SPECS)


def _all(text: str, s: str):
    """Every start of s in text, overlapping ones included."""
    i = text.find(s)
    while i >= 0:
        yield i
        i = text.find(s, i + 1)


def _unescape(s: str) -> str:
    try:
        return json.loads(f'"{s}"')
    except ValueError:
        return s


def _drop_logprobs(obj):
    """Per-token logprobs repeat the answer in pieces too small to scrub; distill never uses them."""
    if isinstance(obj, dict):
        return {k: _drop_logprobs(v) for k, v in obj.items() if k not in ("logprobs", "top_logprobs")}
    if isinstance(obj, list):
        return [_drop_logprobs(v) for v in obj]
    return obj


class Scrubber:
    """Finds secrets across a whole capture, then replaces them everywhere.

    Scanning the serialized JSON catches secrets that only show up with their
    key next to them ({"password": "..."}); scanning each string catches ones
    that JSON escaping would hide (multi-line private keys). Short secrets are
    only replaced where they were found, so "abcd" doesn't wipe unrelated code.
    """

    def __init__(self):
        self.seen: dict[str, str] = {}  # replaced wherever they appear
        self.field: dict[str, str] = {}  # short credential values: replaced only in their own field

    def _collect(self, obj) -> None:
        secs = {_unescape(s) for s in find(json.dumps(obj, ensure_ascii=False))}
        for s in _strings(obj):
            secs |= find(s)
        secs |= set(_cred_values(obj))
        for s in sorted(secs, key=len, reverse=True):
            # Short ones are tagged only where found (_replace, _tag), so "abcd" doesn't wipe code.
            # One with whitespace can't be an identifier, and the per-string patterns can miss it.
            if len(s) >= SHORT or re.search(r"\s", s):
                self.seen.setdefault(s, f"<SECRET_{self._n()}>")

    def _replace(self, text: str) -> str:
        """Every known long secret, plus short ones at the spot a pattern found them. Spans come
        from the original text and are applied once, so no tag is ever matched again."""
        spans = [(i, i + len(s), tag) for s, tag in self.seen.items() for i in _all(text, s)]
        spans += [
            (i, i + len(s), self._tag(s)) for s, i in hits(text) if len(s) < SHORT and s not in self.seen
        ]
        out, at, tags = [], 0, []
        for a, b, tag in sorted(spans):
            if a >= at:  # a new run of covered text
                out += ["".join(tags), text[at:a]]
                tags = []
            if tag not in tags:
                tags.append(tag)
            at = max(at, b)  # overlapping spans merge, so no part of any secret survives
        return "".join([*out, "".join(tags), text[at:]])

    def _replace_all(self, obj):
        """Pattern-found and known secrets only: no structural redaction."""
        if isinstance(obj, str):
            return self._replace(obj)
        if isinstance(obj, list):
            return [self._replace_all(x) for x in obj]
        if isinstance(obj, dict):
            return {self._replace_all(k): self._replace_all(v) for k, v in obj.items()}
        return obj

    def _n(self) -> int:
        return len(self.seen) + len(self.field) + 1

    def _tag(self, v) -> str:
        v = str(v)
        return self.seen.get(v) or self.field.setdefault(v, f"<SECRET_{self._n()}>")

    def _sub(self, obj, inside: bool = False, spec: bool = False):
        if isinstance(obj, str):
            if inside and obj:
                return self._tag(obj)
            if (p := _parsed(obj)) is not None:
                # scrub decoded JSON so escaping can't hide anything; re-encode only if it changed
                new = self._sub(p)
                if new != p:
                    return json.dumps(new, ensure_ascii=False)
                # decoding can drop text (a duplicate key keeps only the last), so check the raw bytes too
            return self._replace(obj)
        if isinstance(obj, int | float) and not isinstance(obj, bool):
            return self._tag(obj) if inside or str(obj) in self.seen else obj
        if isinstance(obj, list):
            return [self._sub(x, inside, spec) for x in obj]
        if isinstance(obj, dict):
            return {
                self._sub(k): self._replace_all(v)
                if _schema(k, spec)
                else self._sub(v, inside or _holds(k, v), spec or k in SPECS)
                for k, v in obj.items()
            }
        return obj

    def __call__(self, *objs):
        # JSON nested near the recursion limit, even inside a string, raises RecursionError
        # here; the proxy then drops the capture rather than storing it unscrubbed.
        objs = [_drop_logprobs(o) for o in objs]
        for o in objs:
            self._collect(o)
        out = [self._sub(o) for o in objs]
        return out[0] if len(out) == 1 else out
