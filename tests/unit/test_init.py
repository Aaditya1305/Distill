import pytest
from typer.testing import CliRunner

from distill import config, hw, models
from distill.cli import app, init

run = CliRunner().invoke


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DISTILL_HOME", str(tmp_path))
    mac = hw.Machine(chip="Apple M3", mem_gb=16, disk_gb=200, engine="mlx")
    monkeypatch.setattr(hw, "detect", lambda *a: mac)
    got = []
    monkeypatch.setattr(init, "download", got.append)
    return got


def test_init_defaults(env):
    r = run(app, ["init", "--yes"])
    assert r.exit_code == 0, r.output
    cfg = config.load()
    assert cfg.model == "qwen3-4b"
    assert cfg.engine == "mlx"
    assert env == ["mlx-community/Qwen3-4B-Instruct-2507-4bit"]


def test_init_flags(env):
    r = run(
        app,
        [
            "init",
            "-y",
            "--model",
            "qwen2.5-coder-3b",
            "--precision",
            "8bit",
            "--capture",
            "codex",
            "--notify",
            "none",
        ],
    )
    assert r.exit_code == 0, r.output
    cfg = config.load()
    assert (cfg.model, cfg.precision, cfg.capture, cfg.notify) == (
        "qwen2.5-coder-3b",
        "8bit",
        ["codex"],
        "none",
    )
    assert env == ["mlx-community/Qwen2.5-Coder-3B-Instruct-8bit"]


def test_init_custom_repo(env):
    r = run(app, ["init", "-y", "--model", "someorg/tiny-4bit", "--no-download"])
    assert r.exit_code == 0, r.output
    assert config.load().model == "someorg/tiny-4bit"
    assert env == []


def test_init_bad_model_writes_nothing(env):
    r = run(app, ["init", "-y", "--model", "gpt-9"])
    assert r.exit_code == 2
    assert not config.path().exists()
    assert env == []


def test_init_no_engine(env, monkeypatch):
    monkeypatch.setattr(hw, "detect", lambda *a: hw.Machine("Intel", 16, 100, None))
    r = run(app, ["init", "-y"])
    assert r.exit_code == 1
    assert not config.path().exists()


def test_model_set(env):
    run(app, ["init", "-y", "--no-download"])
    r = run(app, ["model", "set", "qwen2.5-coder-3b"])
    assert r.exit_code == 0, r.output
    assert config.load().model == "qwen2.5-coder-3b"
    assert run(app, ["model", "set", "nonsense"]).exit_code != 0
    assert config.load().model == "qwen2.5-coder-3b"


def test_fits():
    small, big = models.get("qwen2.5-coder-1.5b"), models.get("qwen2.5-coder-7b")
    assert models.fits(small, "4bit", 8)
    assert not models.fits(big, "8bit", 16)
    assert models.fits(big, "8bit", 32)


def small_mac(monkeypatch, gb):
    monkeypatch.setattr(hw, "detect", lambda *a: hw.Machine("Apple M1", gb, 100, "mlx"))


def test_init_picks_model_that_fits(env, monkeypatch):
    small_mac(monkeypatch, 8)
    r = run(app, ["init", "-y"])
    assert r.exit_code == 0, r.output
    assert config.load().model == "qwen2.5-coder-1.5b"


def test_init_rejects_too_big(env, monkeypatch):
    small_mac(monkeypatch, 8)
    r = run(app, ["init", "-y", "--model", "qwen2.5-coder-7b"])
    assert r.exit_code == 2
    assert not config.path().exists()


def test_init_nothing_fits(env, monkeypatch):
    small_mac(monkeypatch, 4)
    assert run(app, ["init", "-y"]).exit_code == 1
    assert run(app, ["init", "-y", "--model", "org/tiny", "--no-download"]).exit_code == 0


def test_bad_precision(env):
    r = run(app, ["init", "-y", "--precision", "3bit"])
    assert r.exit_code == 2
    assert "3bit" in r.output
    assert run(app, ["model", "list", "--precision", "3bit"]).exit_code == 2


def test_model_set_too_big(env, monkeypatch):
    run(app, ["init", "-y", "--no-download"])
    small_mac(monkeypatch, 8)
    assert run(app, ["model", "set", "qwen2.5-coder-7b"]).exit_code == 2
    assert config.load().model == "qwen3-4b"
