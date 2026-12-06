import json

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


@pytest.mark.parametrize(
    "obj",
    [
        {"password": 123456},
        {"password": "abc"},
        {"headers": {"Authorization": "Bearer abcdef0123456789"}},
        {"config": {"api_key": "k1k1k1k1"}, "note": "uses k1k1k1k1 elsewhere"},
    ],
)
def test_credential_fields_redacted_whatever_the_value(obj):
    out = json.dumps(Scrubber()(obj))
    for bad in ("123456", '"abc"', "abcdef0123456789", "k1k1k1k1"):
        assert bad not in out
    assert "<SECRET_1>" in out


def test_authorization_header_in_text():
    out = Scrubber()("curl -H 'Authorization: Bearer abcdef0123456789xyz' https://x")
    assert "abcdef0123456789xyz" not in out


def test_token_counts_and_schemas_untouched():
    obj = {
        "max_tokens": 512,
        "usage": {"input_tokens": 10},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "x", "schema": {"properties": {"password": {"type": "string"}}}},
        },
    }
    assert Scrubber()(obj) == obj


def test_short_credential_only_redacted_in_its_field():
    out = Scrubber()({"password": "abc", "code": "def abc(): pass"})
    assert out == {"password": "<SECRET_1>", "code": "def abc(): pass"}


@pytest.mark.parametrize(
    "obj, bad",
    [
        ({"password": ["abc", "xyz"]}, ["abc", "xyz"]),
        ({"api_key": {"value": "k1k1k1"}}, ["k1k1k1"]),
        (
            {"type": "function_call", "arguments": json.dumps({"password": "abc", "api_key": "k1k1k1"})},
            ["abc", "k1k1k1"],
        ),
    ],
)
def test_credentials_in_containers_and_encoded_arguments(obj, bad):
    out = json.dumps(Scrubber()(obj))
    for b in bad:
        assert b not in out


@pytest.mark.parametrize("pw", ["abcd", "abcde"])
def test_short_password_found_by_pattern_leaves_other_code_alone(pw):
    out = Scrubber()({"password": pw, "code": f"def {pw}(): pass", "env": f"DB_PASSWORD={pw}"})
    assert out["code"] == f"def {pw}(): pass"
    assert pw not in out["password"] and pw not in out["env"]


@pytest.mark.parametrize(
    "obj, bad",
    [
        ({"arguments": ' {"api_key": "abc"}'}, ["abc"]),
        ({"password": '{"token": "abc", "value": "xyz"}'}, ["abc", "xyz"]),
    ],
)
def test_encoded_json_edge_cases(obj, bad):
    out = json.dumps(Scrubber()(obj))
    for b in bad:
        assert b not in out


def test_short_secret_replaced_only_at_its_own_spot():
    out = Scrubber()('password = "pass"')
    assert out.startswith("password = ") and '"pass"' not in out


def test_tags_are_never_rewritten():
    obj = {"api_key": "SECRET", "auth_token": "abcdefgh", "text": "SECRET and abcdefgh"}
    out = Scrubber()(obj)
    assert out["text"] == f"{out['api_key']} and {out['auth_token']}"


@pytest.mark.parametrize("depth", [1100, 10_000])
def test_json_too_deep_to_check_is_dropped(depth):
    text = '{"\\u0070assword":"abc","noise":' + "[" * depth + "0" + "]" * depth + "}"
    with pytest.raises(RecursionError):  # the proxy drops the capture
        Scrubber()({"content": text})


def test_password_in_single_quotes_and_suffixed_keys():
    assert "pass'" not in Scrubber()("password = 'pass'")
    out = Scrubber()({"db_password": "abcd", "OPENAI_API_KEY": "k"})
    assert "abcd" not in json.dumps(out) and out["OPENAI_API_KEY"] != "k"


def test_too_deep_to_scrub_raises_instead_of_leaking():
    obj = {"password": "abc"}
    for _ in range(995):
        obj = [obj]
    with pytest.raises(RecursionError):  # the proxy drops the capture
        Scrubber()(obj)


def test_short_multiline_password_from_serialized_scan():
    assert "ab\ncd" not in Scrubber()("export PASSWORD='ab\ncd'")


def test_whole_credential_wins_over_a_short_hit_inside_it():
    v = "prefix password='abcd' suffix"
    out = Scrubber()({"password": v, "text": v})
    assert (
        out["text"].startswith(out["password"]) and "prefix" not in out["text"] and "abcd" not in out["text"]
    )


def test_short_tag_not_rewritten_by_long_pass():
    out = Scrubber()({"api_key": "SECRET", "text": "password = 'pass'"})
    assert "<<" not in out["text"] and "pass'" not in out["text"]


@pytest.mark.parametrize("key", ["is_secret", "max_tokens", "cwd", "has_password"])
def test_flag_like_keys_untouched(key):
    assert Scrubber()({key: 1}) == {key: 1}


def test_overlapping_secrets_leave_nothing_behind():
    out = Scrubber()({"api_key": "cd' TOPSECRET", "text": "password='abcd' TOPSECRET"})
    assert "TOPSECRET" not in out["text"] and "abcd" not in out["text"]
    out = Scrubber()({"api_key": "abcdef", "secret": "defghij", "text": "abcdefghij"})
    assert not any(c in out["text"] for c in "abcdefghij".replace("ab", ""))


def test_word_prefixes_are_not_flags():
    out = Scrubber()(
        {"user_password": "abc", "user_api_key": "k1k1k1", "issuer_secret": "abc", "isSecret": True}
    )
    assert out["user_password"] != "abc" and out["user_api_key"] != "k1k1k1" and out["issuer_secret"] != "abc"
    assert out["isSecret"] is True


def test_deep_encoded_json_with_a_credential_is_dropped():
    args = '{"password":"abc","noise":' + "[" * 1100 + "0" + "]" * 1100 + "}"
    with pytest.raises(RecursionError):
        Scrubber()({"arguments": args})


def test_properties_holding_values_are_scrubbed():
    out = Scrubber()({"properties": {"password": "abc", "api_key": "k1k1k1"}})
    assert "abc" not in json.dumps(out) and "k1k1k1" not in json.dumps(out)


def test_properties_container_with_a_value_is_scrubbed():
    out = Scrubber()({"properties": {"api_key": {"description": "production", "value": "k1k1k1"}}})
    assert "k1k1k1" not in json.dumps(out)


def test_numeric_copy_of_a_credential():
    out = Scrubber()({"password": 123456, "echo": 123456})
    assert out["echo"] == out["password"] != 123456


def test_tool_schema_with_password_field_is_untouched():
    tool = {
        "name": "login",
        "input_schema": {
            "type": "object",
            "properties": {"password": {"type": "string", "format": "password", "writeOnly": True}},
            "required": ["password"],
        },
    }
    assert Scrubber()({"tools": [tool]}) == {"tools": [tool]}


def test_escaped_copy_inside_encoded_arguments():
    out = Scrubber()({"password": 'blue"sky42', "arguments": json.dumps({"cmd": 'echo blue"sky42'})})
    assert "sky42" not in out["arguments"]


@pytest.mark.parametrize("text", ["DB_PASSWORD=abc\n", 'password = "abc"\n'])
def test_short_passwords_in_tool_output(text):
    assert "abc" not in Scrubber()({"type": "tool_result", "content": text})["content"]


def test_any_tool_schema_is_untouched():
    schema = {"password": {"type": "string", "$anchor": "password", "unevaluatedProperties": False}}
    tools = [{"name": "t", "input_schema": {"properties": schema, "required": ["password"]}}]
    assert Scrubber()({"tools": tools}) == {"tools": tools}


def test_tool_use_input_with_parameters_is_scrubbed():
    out = Scrubber()({"type": "tool_use", "input": {"parameters": {"password": "abc", "api_key": "k1k1k1"}}})
    assert "abc" not in json.dumps(out) and "k1k1k1" not in json.dumps(out)


def test_mcp_tool_authorization_is_scrubbed():
    tool = {"type": "mcp", "server_url": "https://x", "authorization": "oauth-access-7p2Z9q6W4r8N1x5M"}
    assert "7p2Z9q6W4r8N1x5M" not in json.dumps(Scrubber()({"tools": [tool]}))


def test_password_inside_encoded_shell_command():
    out = Scrubber()({"arguments": json.dumps({"cmd": """echo 'password = "abc"'"""})})
    assert "abc" not in json.loads(out["arguments"])["cmd"]


def test_known_secret_in_ascii_escaped_arguments():
    out = Scrubber()({"password": "bluéSky42", "arguments": json.dumps({"cmd": "echo bluéSky42"})})
    assert "Sky42" not in out["arguments"]


def test_unchanged_encoded_json_keeps_its_bytes():
    args = '{"cmd":  "ls -la"}'
    assert Scrubber()({"arguments": args}) == {"arguments": args}


def test_duplicate_json_keys_cannot_hide_a_secret():
    out = Scrubber()({"type": "tool_result", "content": '{"env":{"DB_PASSWORD":"blueSky42!"},"env":{}}'})
    assert "blueSky42" not in out["content"]


@pytest.mark.parametrize(
    "text",
    [
        "database:\n  password: blueSky42!\n",
        "mysql --user=app --password=blueSky42! app_db",
        "psql -p 5432 --password blueSky42!",
    ],
)
def test_unquoted_yaml_and_cli_passwords(text):
    assert "blueSky42" not in Scrubber()({"type": "tool_result", "content": text})["content"]


@pytest.mark.parametrize(
    "text", ["password: ${DB_PASSWORD}\n", "password: |\n", "--password-file /run/secret"]
)
def test_password_references_left_alone(text):
    assert Scrubber()(text) == text


def test_schema_document_in_tool_output_is_untouched():
    doc = '{"$schema": "x", "properties": {"password": {"type": "string"}, "username": {"type": "string"}}}'
    assert Scrubber()({"type": "tool_result", "content": doc}) == {"type": "tool_result", "content": doc}


@pytest.mark.parametrize(
    "text",
    [
        "docker login r.example.org --username deploy --password 'blueSky42!'",
        'docker login r.example.org --password "blueSky42!"',
        "password: blueSky42#prod\n",
    ],
)
def test_quoted_flags_and_hash_in_yaml(text):
    assert "blueSky42" not in Scrubber()(text) and "prod" not in Scrubber()(text)


@pytest.mark.parametrize(
    "code",
    [
        "def login(password: str) -> None:\n",
        "interface U {\n  username: string;\n  password: string;\n}\n",
        "const cfg = {\n  password: process.env.DB_PASSWORD,\n}\n",
    ],
)
def test_yaml_rule_leaves_code_alone(code):
    assert Scrubber()(code) == code


def test_nullable_schema_type():
    doc = '{"properties":{"password":{"type":["string","null"]}}}'
    assert Scrubber()({"content": doc}) == {"content": doc}


def test_escaped_quote_in_quoted_flag():
    assert "Sky42" not in Scrubber()('docker login r --password "blue\\"Sky42!"')


@pytest.mark.parametrize(
    "code",
    [
        "interface U {\n  password: string | null;\n}\n",
        "class M(BaseModel):\n    password: Optional[str] = None\n",
    ],
)
def test_type_annotations_untouched(code):
    assert Scrubber()(code) == code


@pytest.mark.parametrize("pw", ["Summer2026", "blueSky42", "MyDBpass123"])
def test_bare_yaml_passwords(pw):
    text = f"production:\n  adapter: postgresql\n  username: app\n  password: {pw}\n"
    assert pw not in Scrubber()({"type": "tool_result", "content": text})["content"]


def test_numeric_yaml_password():
    assert "73918462" not in Scrubber()("production:\n  password: 73918462\n")


@pytest.mark.parametrize(
    "code",
    [
        "const o = {\n  password: password,\n}\n",
        "const o = {\n  password: getPassword(),\n}\n",
        "class M(BaseModel):\n    password: str = Field(min_length=8)\n",
    ],
)
def test_more_code_untouched(code):
    assert Scrubber()(code) == code


@pytest.mark.parametrize(
    "code",
    [
        "const o = {\n  password: password, // from caller\n}\n",
        "interface U {\n  password: string; // user password\n}\n",
    ],
)
def test_code_with_trailing_comments_untouched(code):
    assert Scrubber()(code) == code


def test_token_fragments_cant_rebuild_a_secret():
    gh = SECRETS["github"]
    toks = [gh[i : i + 3] for i in range(0, len(gh), 3)]
    lp = {"content": [{"token": t, "bytes": list(t.encode()), "top_logprobs": [{"token": t}]} for t in toks]}
    resp = {
        "choices": [{"message": {"content": f"use {gh}"}, "logprobs": lp}],
        "output": [{"content": [{"type": "output_text", "text": f"use {gh}", "logprobs": lp["content"]}]}],
    }
    out = json.dumps(Scrubber()(resp))
    assert gh not in out and all(t not in out for t in toks[1:-1])
