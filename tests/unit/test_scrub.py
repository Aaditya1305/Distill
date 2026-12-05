import pytest

from distill.scrub import Scrubber

# One fake secret per format; each must come out redacted. They're split up
# so secret scanners (GitHub push protection) don't flag this file.
SECRETS = {
    "aws": "AKIA" + "Z7XQ2PLM4NBV8KWD",
    "github": "ghp" + "_aB3dEfGh1jKlMn0pQrStUvWxYz0123456789",
    "anthropic": "sk-ant-" + "api03-" + "aB3_x-9" * 13 + "zzAA",
    "slack": "xo" + "xb-123456789012-1234567890123-abcdefghijABCDEFGHIJklmn",
    "stripe": "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc",
    "private_key": "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAx7Lq9Zp2Vb8Rk3Jd0Wm5Ty1Hs4Gf6Ne2Qa9Cu"
    "\nKp3Lm8Zr5Xw2Bv7Nq4Jt1Hy6Gd9Fs0Ae3Rc5Ub8Ok2Wi7Pe4Mn1Lv6\n-----END RSA PRIVATE KEY-----",
    "airtable": "patAbCdEfGh123456." + "a1b2c3d4" * 8,
    "password": "hunter2!x",
}


@pytest.mark.parametrize("kind", SECRETS)
def test_redacts(kind):
    sec = SECRETS[kind]
    text = f"key: {sec}" if kind != "password" else f"DB_PASSWORD={sec}"
    out = Scrubber()(text)
    assert sec not in out
    assert "<SECRET_1>" in out


def test_nested_and_consistent():
    gh = SECRETS["github"]
    obj = {"messages": [{"content": f"token {gh}"}, {"content": [f"again {gh}", 3]}], "n": 1}
    out = Scrubber()(obj)
    assert out == {
        "messages": [{"content": "token <SECRET_1>"}, {"content": ["again <SECRET_1>", 3]}],
        "n": 1,
    }


def test_leaves_plain_text():
    text = "def add(a, b):\n    return a + b  # fix the commit message"
    assert Scrubber()(text) == text


@pytest.mark.parametrize(
    ("given", "want"),
    [
        ({"password": "hunter2!x", "user": "bob"}, {"password": "<SECRET_1>", "user": "bob"}),
        ({"password": "hello world 123!"}, {"password": "<SECRET_1>"}),
        ('password = "a\\"b c d"', 'password = "<SECRET_1>"'),
    ],
)
def test_password_values(given, want):
    assert Scrubber()(given) == want


def test_path_only_allowlist_does_not_apply():
    # gitleaks allows this generic-key match only inside BitBake files; we have no path
    tok = "Zk8q2Lm9Xw3Vb7Np4Rt1Hy6Gd0Fs5Ae"
    assert tok not in Scrubber()(f'LICENSE = "MIT"; api_key = "{tok}"')


def test_same_secret_same_tag_across_request_and_response():
    gh = SECRETS["github"]
    req, resp = Scrubber()({"q": gh}, {"a": f"use {gh}"})
    assert req == {"q": "<SECRET_1>"}
    assert resp == {"a": "use <SECRET_1>"}


@pytest.mark.parametrize(
    "code",
    [
        "password = get_password()",
        "if not password:\n    raise ValueError",
        'key = "AKIAIOSFODNN7EXAMPLE"',  # allowlisted by gitleaks
        "pwd = os.getcwd()",
        "PWD=$(pwd)",
        "PASSWORD=get_password()",
        'PASSWORD=os.environ["PASSWORD"]',
    ],
)
def test_benign_code_untouched(code):
    assert Scrubber()(code) == code
