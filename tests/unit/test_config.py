import pytest

from distill import config


def test_roundtrip(tmp_path):
    p = tmp_path / "c.yaml"
    cfg = config.Config(model="phi-4-mini", precision="8bit", capture=["codex"])
    cfg.ready.match_score = 0.8
    config.save(cfg, p)
    got = config.load(p)
    assert got.model == "phi-4-mini"
    assert got.precision == "8bit"
    assert got.capture == ["codex"]
    assert got.ready.match_score == 0.8


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        config.load(tmp_path / "nope.yaml")


def test_unknown_key(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("model: x\nmodle: typo\n")
    with pytest.raises(ValueError, match="modle"):
        config.load(p)


@pytest.mark.parametrize(
    "body",
    [
        "precision: 3bit",
        "engine: cuda",
        "capture: [cursor]",
        "notify: email",
        "proxy_port: 0",
        "holdout_fraction: 1.0",
        "min_examples: 0",
        "ready: {match_score: 1.5}",
        "train_schedule: hourly",
        "judge: human",
        "train_when: sometimes",
    ],
)
def test_bad_values(tmp_path, body):
    p = tmp_path / "c.yaml"
    p.write_text(body + "\n")
    with pytest.raises(ValueError):
        config.load(p)


def test_slack_notify_ok(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("notify: slack://hooks.slack.com/x\n")
    assert config.load(p).notify.startswith("slack://")
