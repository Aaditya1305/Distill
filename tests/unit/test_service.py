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
