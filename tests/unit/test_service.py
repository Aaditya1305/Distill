import json

import pytest

from distill import service


def test_profile_add_remove(tmp_path):
    p = tmp_path / ".zshrc"
    p.write_text("alias ll='ls -l'")
    assert service.add_env(p, 7777)
    assert not service.add_env(p, 7777)
    assert p.read_text().count("ANTHROPIC_BASE_URL") == 1
    service.add_env(p, 8888)  # port change replaces, doesn't stack
    assert p.read_text().count("ANTHROPIC_BASE_URL") == 1
    assert "8888" in p.read_text()
    assert service.remove_env(p)
    assert p.read_text() == "alias ll='ls -l'\n"
    assert not service.remove_env(p)


def test_codex_new_file(tmp_path):
    p = tmp_path / "config.toml"
    assert service.set_codex(p, 7777) is None
    assert p.read_text().startswith('openai_base_url = "http://localhost:7777/openai/v1"')
    assert service.unset_codex(p)
    assert "openai_base_url" not in p.read_text()


def test_codex_key_goes_before_tables(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('model = "gpt-5"\n\n[profiles.fast]\nmodel = "x"\n')
    bak = service.set_codex(p, 7777)
    assert bak.read_text() == 'model = "gpt-5"\n\n[profiles.fast]\nmodel = "x"\n'
    text = p.read_text()
    assert text.index("openai_base_url") < text.index("[profiles.fast]")


def test_codex_restores_replaced_url_and_keeps_later_edits(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('openai_base_url = "https://eu.api.openai.com/v1"\nmodel = "a"\n')
    service.set_codex(p, 7777)
    assert p.read_text().count("openai_base_url") == 1
    p.write_text(p.read_text().replace('model = "a"', 'model = "b"'))  # user edit after start
    assert service.unset_codex(p)
    text = p.read_text()
    assert 'openai_base_url = "https://eu.api.openai.com/v1"' in text
    assert 'model = "b"' in text
    assert "localhost" not in text


def test_codex_port_change_keeps_original(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('openai_base_url = "https://eu.api.openai.com/v1"\n')
    service.set_codex(p, 7777)
    assert service.set_codex(p, 8888) is None  # no second backup over the first
    assert "8888" in p.read_text() and "7777" not in p.read_text()
    service.unset_codex(p)
    assert p.read_text() == 'openai_base_url = "https://eu.api.openai.com/v1"\n'


def test_codex_table_key_left_alone(tmp_path):
    p = tmp_path / "config.toml"
    orig = '[model_providers.x]\nopenai_base_url = "http://other"\n'
    p.write_text(orig)
    service.set_codex(p, 7777)
    service.unset_codex(p)
    assert p.read_text() == orig


def test_codex_quoted_root_key_replaced(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('"openai_base_url" = "https://x/v1"\n')
    service.set_codex(p, 7777)
    assert p.read_text().count("openai_base_url") == 1


def test_codex_refuses_bad_edit(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('x = """\nopenai_base_url = 1\n"""\n')  # key-looking line inside a string
    orig = p.read_text()
    try:
        service.set_codex(p, 7777)
    except ValueError:
        pass
    assert p.read_text() in (
        orig,
        'openai_base_url = "http://localhost:7777/openai/v1"  # added by distill\n' + orig,
    )


def test_proxy_starts_when_store_broken(tmp_path, monkeypatch):
    import sqlite3

    from distill import config, store
    from distill.cli import service as cli

    monkeypatch.setenv("DISTILL_HOME", str(tmp_path))
    config.save(config.Config())

    def broken(*a, **k):
        raise sqlite3.OperationalError("unable to open database file")

    served = []
    monkeypatch.setattr(store, "connect", broken)
    monkeypatch.setattr(cli.proxy, "serve", served.append)
    cli.run_proxy(port=None)
    assert served == [7777]


def test_jobs_use_brews_opt_link(monkeypatch):
    monkeypatch.setattr(service.sys, "executable", "/opt/homebrew/Cellar/distill/0.1.0/libexec/bin/python")
    assert service.python() == "/opt/homebrew/opt/distill/libexec/bin/python"
    monkeypatch.setattr(service.sys, "executable", "/Users/me/.venv/bin/python")
    assert service.python() == "/Users/me/.venv/bin/python"


@pytest.fixture
def claude(tmp_path, monkeypatch):
    monkeypatch.setenv("DISTILL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    return service.claude_path()


def test_claude_settings_set_and_restore(claude):
    claude.parent.mkdir()
    claude.write_text(json.dumps({"model": "opus", "env": {"FOO": "1"}}))
    assert service.set_claude(claude, 7777)
    assert not service.set_claude(claude, 7777)  # already there
    data = json.loads(claude.read_text())
    assert data == {"model": "opus", "env": {"FOO": "1", "ANTHROPIC_BASE_URL": "http://localhost:7777"}}
    assert service.set_claude(claude, 8888)  # port change: our own value, replaced
    assert service.unset_claude(claude)
    assert json.loads(claude.read_text()) == {"model": "opus", "env": {"FOO": "1"}}
    assert not service.unset_claude(claude)


def test_claude_settings_created_and_removed_cleanly(claude):
    assert service.set_claude(claude, 7777)  # no file yet
    service.unset_claude(claude)
    assert json.loads(claude.read_text()) == {}


def test_claude_settings_leave_other_urls_alone(claude):
    claude.parent.mkdir()
    claude.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://gateway.corp"}}))
    with pytest.raises(ValueError, match="already sets"):
        service.set_claude(claude, 7777)
    claude.write_text("{not json")
    with pytest.raises(ValueError, match="valid JSON"):
        service.set_claude(claude, 7777)
    assert claude.read_text() == "{not json"


def test_claude_settings_stop_keeps_a_url_the_user_changed(claude):
    service.set_claude(claude, 7777)
    claude.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://gateway.corp"}}))
    assert not service.unset_claude(claude)
    assert json.loads(claude.read_text())["env"]["ANTHROPIC_BASE_URL"] == "https://gateway.corp"


@pytest.fixture
def mocked_start(claude, tmp_path, monkeypatch):
    from distill.cli import service as cli

    rc = tmp_path / ".zshrc"
    monkeypatch.setattr(service, "profile", lambda: rc)
    monkeypatch.setattr(service, "codex_path", lambda: tmp_path / "codex.toml")
    monkeypatch.setattr(cli.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(service, "install", lambda port: None)
    monkeypatch.setattr(service, "uninstall", lambda *a: None)
    monkeypatch.setattr(cli, "wait_up", lambda port: True)
    return rc


def test_start_covers_claude_code_in_every_app(claude, mocked_start):
    from typer.testing import CliRunner

    from distill import config
    from distill.cli import app

    config.save(config.Config(apps=["terminal", "t3", "cursor"], train_schedule="manual"))
    rc = mocked_start

    r = CliRunner().invoke(app, ["start", "--yes"])
    assert r.exit_code == 0, r.output
    assert json.loads(claude.read_text())["env"]["ANTHROPIC_BASE_URL"] == "http://localhost:7777"
    assert not rc.exists()  # Claude Code no longer depends on the shell profile
    out = " ".join(r.output.split())
    assert "T3 Code: Claude chats" in out and "Cursor: its own chat" in out

    r = CliRunner().invoke(app, ["stop"])
    assert r.exit_code == 0, r.output
    assert json.loads(claude.read_text()) == {}


def test_settings_permissions_kept(claude):
    claude.parent.mkdir()
    claude.write_text("{}")
    claude.chmod(0o640)
    service.set_claude(claude, 7777)
    assert claude.stat().st_mode & 0o777 == 0o640
    service.unset_claude(claude)
    assert claude.stat().st_mode & 0o777 == 0o640


def test_new_settings_file_is_private(claude):
    service.set_claude(claude, 7777)
    assert claude.stat().st_mode & 0o777 == 0o600


def test_settings_edit_redone_when_claude_code_writes_meanwhile(claude, monkeypatch):
    claude.parent.mkdir()
    claude.write_text("{}")
    real, hits = service.tempfile.mkstemp, []

    def racing(**k):  # Claude Code saves a permission rule while we're mid-edit
        if not hits:
            hits.append(1)
            claude.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}))
        return real(**k)

    monkeypatch.setattr(service.tempfile, "mkstemp", racing)
    assert service.set_claude(claude, 7777)
    data = json.loads(claude.read_text())
    assert data["permissions"] == {"allow": ["Bash(ls)"]}
    assert data["env"]["ANTHROPIC_BASE_URL"] == "http://localhost:7777"
    assert [f for f in claude.parent.iterdir() if f.name != "settings.json"] == []  # no temp files left


def test_notes_follow_what_got_set_up():
    from distill.cli.service import notes

    apps = ["terminal", "t3", "cursor", "jetbrains"]
    assert not any("Claude chats" in n or "JetBrains" in n for n in notes(apps, claude=False, codex=True))
    only_claude = " ".join(notes(apps, claude=True, codex=False))
    assert "Codex" not in only_claude and "T3 Code: Claude chats" in only_claude
    assert notes(["terminal"], claude=False, codex=False) == []
    assert any("can't be captured" in n for n in notes(["cursor"], claude=False, codex=False))


def test_start_refused_gateway_claims_nothing(claude, mocked_start):
    from typer.testing import CliRunner

    from distill import config
    from distill.cli import app

    config.save(config.Config(capture=["claude-code"], apps=["terminal", "t3"], train_schedule="manual"))
    claude.parent.mkdir()
    claude.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://gateway.corp"}}))
    r = CliRunner().invoke(app, ["start", "--yes"])
    out = " ".join(r.output.split())
    assert "already sets" in out and "captured" not in out


def test_start_asks_apps_for_old_configs_and_stop_cleans_old_shell_line(claude, mocked_start):
    from typer.testing import CliRunner

    from distill import config
    from distill.cli import app

    config.path().parent.mkdir(parents=True, exist_ok=True)
    config.path().write_text("model: qwen3-4b\ncapture: [claude-code]\ntrain_schedule: manual\n")  # v0.1.0
    rc = mocked_start
    service.add_env(rc, 7777)  # v0.1.0 put Claude Code in the shell profile
    # VS Code / Cursor / JetBrains / T3, then "point Claude Code at the proxy?"
    r = CliRunner().invoke(app, ["start"], input="n\nn\nn\ny\ny\n")
    assert r.exit_code == 0, r.output
    assert config.load().apps == ["terminal", "t3"]
    assert CliRunner().invoke(app, ["stop"]).exit_code == 0
    assert "ANTHROPIC_BASE_URL" not in rc.read_text()
