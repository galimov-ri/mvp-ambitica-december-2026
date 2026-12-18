"""SPEC-005. Only synthetic settings and isolated storage."""

import sys

import pytest

from tools import local


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local.LOCAL.mkdir()
    local.configure()
    return local.LOCAL / "gigachat.env"


def test_config_repeat(config, capsys):
    config.write_text(
        "GIGACHAT_CREDENTIALS=Key:YWJjZA==\nWEB_TOKEN=test-only\n", encoding="utf-8-sig"
    )
    local.configure()
    values = local.settings()
    local.web_password(values)
    assert values["GIGACHAT_SCOPE"] == "GIGACHAT_API_B2B"
    assert values["GIGACHAT_CREDENTIALS"] == "YWJjZA=="
    output = capsys.readouterr().out
    assert "YWJjZA" not in output and "test-only" not in output


@pytest.mark.parametrize("bad", ["*", "Key:", "Basic secret", "secret***", "bad\nwrong"])
def test_config_invalid(config, bad):
    config.write_text("GIGACHAT_CREDENTIALS=" + bad)
    with pytest.raises(SystemExit) as err:
        local.settings()
    assert "secret" not in str(err.value)


def test_config_password_and_ca(config):
    config.write_text("GIGACHAT_CREDENTIALS=YWJjZA==\nWEB_TOKEN=YWJjZA==")
    with pytest.raises(SystemExit, match="WEB_TOKEN"):
        local.web_password(local.settings())
    config.write_text("GIGACHAT_CREDENTIALS=YWJjZA==\nGIGACHAT_CA=../outside.pem")
    with pytest.raises(SystemExit, match="сертификат"):
        local.settings()


def test_test_mode_ignores_credentials(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["tools.local", "test"])
    monkeypatch.setattr(
        local.os, "environ", {"DATABASE_URL": "other", "GIGACHAT_CREDENTIALS": "private"}
    )
    calls = []
    monkeypatch.setattr(local.subprocess, "run", lambda args, check: calls.append(args))
    monkeypatch.setattr(local, "prepare_web", lambda test: calls.append(test))
    local.main()
    assert local.os.environ["DATABASE_URL"] == "sqlite://"
    assert local.os.environ["AMBITICA_AI"] == "local"
    assert "GIGACHAT_CREDENTIALS" not in local.os.environ
    assert calls == [
        [sys.executable, "-m", "pytest", "-q"],
        [sys.executable, "-m", "tools.evaluate"],
        True,
    ]


def test_prompt_retries_empty_settings_without_saving(config, monkeypatch, capsys):
    before = config.read_bytes()
    answers = iter(["bad!", "Basic YWJjZA==", "", "YWJjZA==", "only-web"])
    monkeypatch.setattr(local.getpass, "getpass", lambda prompt: next(answers))
    values = local.settings(interactive=True)
    local.web_password(values, interactive=True)
    assert values["WEB_TOKEN"] == "only-web"
    assert values["GIGACHAT_CREDENTIALS"] == "YWJjZA=="
    assert config.read_bytes() == before
    output = capsys.readouterr().out
    assert "YWJjZA" not in output and "only-web" not in output


def test_prompt_keep_or_bypass(config, monkeypatch):
    config.write_text("GIGACHAT_CREDENTIALS=YWJjZA==\nWEB_TOKEN=test-only")
    monkeypatch.setattr(local.getpass, "getpass", lambda prompt: "")
    assert local.settings(True)["GIGACHAT_CREDENTIALS"] == "YWJjZA=="
    config.write_text("malformed")
    monkeypatch.setattr(local.getpass, "getpass", lambda prompt: '"Key: YWJjZA=="')
    assert local.settings(True, True)["GIGACHAT_CREDENTIALS"] == "YWJjZA=="


def test_cancel_hidden(monkeypatch):
    def cancel(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr(local.getpass, "getpass", cancel)
    with pytest.raises(SystemExit, match="отменён"):
        local.hidden("Тест")


def test_unpadded_authorization_key():
    assert local.credential('Key: "YWJjOmQ"') == "YWJjOmQ="
    assert not local.credential("Basic secret")
