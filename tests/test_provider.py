"""SPEC-003 AC6–AC7. Synthetic OAuth and completions only."""

import json
import time

import httpx
import pytest

from modules.ai import provider
from modules.ai.brief import Brief


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "synthetic-secret")
    monkeypatch.setenv("GIGACHAT_SCOPE", "GIGACHAT_API_B2B")
    monkeypatch.delenv("GIGACHAT_CA", raising=False)
    monkeypatch.setattr(provider, "_expiry", 0)
    monkeypatch.setattr(provider, "_token", "")
    requests = []
    replies = [
        (200, {"access_token": "synthetic-token", "expires_at": int(time.time() + 600) * 1000})
    ]

    def post(self, url, **kwargs):
        requests.append(kwargs)
        status, body = replies.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", post)
    return replies, requests


def completion(text, reason="stop"):
    return 200, {"choices": [{"message": {"content": text}, "finish_reason": reason}]}


def extract():
    return provider.extract("private-brief", Brief(), [])


@pytest.mark.parametrize("wrapper", ["{}", "```json\n{}\n```", " \r\n```\r\n{}\r\n``` "])
def test_valid_response(fake, wrapper):
    replies, requests = fake
    replies.append(completion(wrapper.format('{"patch":{"geo":["Казань"]}}')))
    assert extract().patch.geo == ["Казань"]
    assert len(requests) == 2
    assert requests[0]["data"] == {"scope": "GIGACHAT_API_B2B"}
    assert requests[0]["headers"]["Authorization"] == "Basic synthetic-secret"
    assert requests[1]["headers"]["Authorization"] == "Bearer synthetic-token"
    assert "synthetic" not in json.dumps(requests[1]["json"])


def test_missing_key(fake, monkeypatch):
    monkeypatch.delenv("GIGACHAT_CREDENTIALS")
    with pytest.raises(provider.ProviderError, match="GIGACHAT_CREDENTIALS"):
        extract()
    assert not fake[1]


@pytest.mark.parametrize(
    "response, hint",
    [
        ((400, {"message": "private-data"}), "GIGACHAT_SCOPE"),
        ((200, {"access_token": "private-token"}), "ответ OAuth"),
        ((200, {"access_token": "", "expires_at": 9999999999999}), "ответ OAuth"),
    ],
)
def test_auth_error(fake, response, hint):
    fake[0][0] = response
    with pytest.raises(provider.ProviderError, match=hint) as err:
        extract()
    assert "private" not in str(err.value)
    assert provider._token == ""
    assert len(fake[1]) == 1


@pytest.mark.parametrize(
    "response, hint",
    [
        ((403, {"error": "private-data"}), "HTTP 403"),
        ((200, {"choices": []}), "ответ API"),
        (completion(None), "content"),
        (completion('{"patch":{}}', "length"), "лимит"),
        (completion("private-data", "blacklist"), "фильтр"),
        (completion('Текст\n```json\n{"patch":{}}\n```'), "JSON"),
        (completion('{"patch":{}} {"patch":{}}'), "JSON"),
        (completion('{"patch":{"formats":["private-data"]}}'), "patch.formats"),
        (completion('{"patch":{},"private-data":1}'), "схем"),
    ],
)
def test_invalid_completion(fake, response, hint):
    fake[0].append(response)
    with pytest.raises(provider.ProviderError, match=hint) as err:
        extract()
    assert "бриф" in str(err.value)
    assert "private" not in str(err.value)
    assert len(fake[1]) == 2


@pytest.mark.parametrize(
    "text, error",
    [
        ('{"ids":["A1"]}', None),
        ('{"ids":["A2"]}', "непроверяемые"),
        ('{"ids":["A1","A1"]}', "непроверяемые"),
        ('{"ids":["A1"],"reason":"private-data"}', "ранжирование"),
    ],
)
def test_ranking(fake, text, error):
    fake[0].append(completion(f"```JSON\n{text}\n```"))
    pool = [{"id": "A1", "city": "Казань", "category": "", "format": "static", "terms": ""}]
    if error:
        with pytest.raises(provider.ProviderError, match=error):
            provider.rank(Brief(), pool)
    else:
        assert provider.rank(Brief(), pool) == ["A1"]
