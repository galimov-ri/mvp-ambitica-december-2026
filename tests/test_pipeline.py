"""SPEC-003 AC9, SPEC-004 AC6, SPEC-006. Синтетика и имитация GigaChat."""

import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from apps.api.main import app
from apps.telegram.bot import send_estimate
from modules.ai import provider
from modules.ai.brief import Brief, similar
from modules.data import store
from modules.data.catalog import parse_catalog
from modules.planning.plan import shortlist

PROMPT = "Казань, январь 2027, до 100 000 рублей, статика и digital"


def start(api):
    cid = api.post("/v1/conversations", json={"request_id": uuid4().hex}).json()["id"]
    return "/v1/conversations/" + cid


def submit(api, path, text=PROMPT, rid=None):
    return (
        api.post(
            path + "/messages",
            json={"text": text, "request_id": uuid4().hex, "base_revision_id": rid},
        )
        .raise_for_status()
        .json()
    )


def completion(rid):
    return f"/v1/revisions/{rid}/complete"


def workbook(wb):
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()


def test_completed_reuse_and_isolation(client, raw):
    path = start(client)
    turn = submit(client, path)
    rid = turn["revision"]
    assert turn["has_estimate"]
    assert "Каталог!F4" in turn["answer"] and "Кейсы!A2" in turn["answer"]
    assert not client.get(path).json()["completed_revision"]
    assert TestClient(app).post(completion(rid)).status_code == 404
    for _ in range(2):
        result = client.post(completion(rid)).raise_for_status().json()
        assert result["case_id"] == "order-" + rid
    assert client.get(path).json()["completed_revision"] == rid
    later = submit(client, path, "До 105 000 ₽", rid)
    assert all(c["id"] != "order-" + rid for c in client.get(path).json()["plan"]["cases"])
    assert client.post(completion(rid)).status_code == 409
    latest = later["revision"]
    client.post(completion(latest)).raise_for_status()
    new = load_workbook(BytesIO(raw))
    del new["Кейсы"]
    new.active["F4"] = 38000
    store.publish(*parse_catalog(workbook(new)))
    fresh = start(client)
    submit(client, fresh)
    plan = client.get(fresh).json()["plan"]
    assert len(plan["cases"]) == 1
    case = plan["cases"][0]
    assert case["id"] == "order-" + latest and case["offer_ids"] == ["A1", "B1"]
    assert case["parameters"]["budget"] == "105000" and case["parameters"]["period"] == "январь"
    assert plan["total"] == "98000.00"
    assert client.get(f"/v1/revisions/{rid}").json()["total"] == "100000.00"
    other = TestClient(app)
    path2 = start(other)
    submit(other, path2)
    assert other.get(path2).json()["plan"]["cases"] == []
    empty = submit(other, path2, "до 1 ₽", other.get(path2).json()["plan"]["id"])
    assert not empty["has_estimate"]
    assert other.post(completion(empty["revision"])).status_code == 422


def test_catalog_cases_legacy_and_filters(raw):
    book = load_workbook(BytesIO(raw))
    sheet = book["Кейсы"]
    case = parse_catalog(raw)[2][0]
    assert case["parameters"]["quantity"] == 1
    brief = Brief(geo=["Татарстан"], formats=["static"], budget=100000, categories=["ТЦ"])
    options = [
        case,
        dict(case, id="other", budget="150000.01"),
        dict(case, id="screen", formats=["digital"]),
        dict(case, id="type", categories=["БЦ"]),
        dict(case, id="other town", locations=["Москва"]),
    ]
    assert similar(brief, options, {"Казань": "Татарстан"}) == [case]
    sheet.delete_cols(7, 6)
    assert parse_catalog(workbook(book))[2][0]["parameters"]["year"] is None
    sheet["A3"] = "K1"
    with pytest.raises(ValueError, match="Кейсы"):
        parse_catalog(workbook(book))


def test_shortlist_before_ai_limit(raw):
    fact = parse_catalog(raw)[1][0]["facts"]
    brief = Brief(year=2027, quantity=2, budget=120000, details="спортивная аудитория")
    rows = [dict(fact, id=str(i)) for i in range(50)]
    rows[-1]["terms"] = "Спортивная аудитория"
    assert shortlist(brief, rows)[0]["id"] == "49"
    brief.budget -= 1
    assert not shortlist(brief, rows)


def test_model_analysis_to_report_and_excel(client, monkeypatch):
    path = start(client)
    monkeypatch.setenv("AMBITICA_AI", "gigachat")
    calls = []

    def mock(instruction, payload, schema):
        calls.append(payload)
        if schema is provider.Intent:
            if len(calls) == 1:
                return schema(patch={"geo": ["Казань"], "budget": 100000}, question="Какой формат?")
            assert payload["previous"]["geo"] == ["Казань"]
            return schema(patch={"details": "Семьи с детьми"})
        assert payload["candidates"][0]["budget_percent"] == "60.0"
        assert list(payload["cases"]) == ["C1"]
        assert {f["id"] for f in payload["candidates"]} == {"A1", "B1", "D1"}
        assert all("rates" not in f and "contacts" not in f for f in payload["candidates"])
        return schema(
            ids=["A1", "B1"],
            evidence=[
                {"id": "A1", "focus": "case", "case_id": "C1"},
                {"id": "B1", "focus": "terms", "check": "schedule"},
            ],
        )

    monkeypatch.setattr(provider, "ask", mock)
    partial = submit(client, path, "Казань, до 100000 ₽")
    assert partial["status"] == "needs_input" and not partial["has_estimate"]
    turn = submit(client, path, "Январь 2027, оба формата, для семей с детьми")
    assert len(calls) == 3
    plan = client.get(path).json()["plan"]
    assert set(plan["matched_ids"]) == {"A1", "B1", "D1"} and plan["ranked_ids"] == ["A1", "B1"]
    assert "В аналоге K1" in turn["answer"]
    assert "Семьи с детьми" in turn["answer"]
    url = f"/v1/revisions/{turn['revision']}/estimate.xlsx"
    book = load_workbook(BytesIO(client.get(url).content))
    assert "В аналоге K1" in book["Статика"]["N2"].value
    assert "частоту выходов" in turn["answer"]
    assert "Подтвердить монтаж" in book["Digital"]["N2"].value
    summary = dict(book["Сводка"].values)
    assert summary["Известная сумма, ₽"] == 100000
    assert summary["Аудитория и пожелания"] == "Семьи с детьми"
    assert "Кейсы!A2" in summary["Аналог K1"]
    assert len(calls) == 3


def test_invented_case_rejected(raw, monkeypatch):
    _, rows, cases = parse_catalog(raw)
    monkeypatch.setattr(
        provider,
        "ask",
        lambda *_: provider.Ranking(
            ids=["A1"], evidence=[{"id": "A1", "focus": "case", "case_id": "C9"}]
        ),
    )
    with pytest.raises(provider.ProviderError):
        provider.analyze(Brief(), [rows[0]["facts"]], cases)


def test_telegram_retry_without_regeneration():
    m = SimpleNamespace(answer=AsyncMock(), answer_document=AsyncMock())
    api = SimpleNamespace(get=AsyncMock(side_effect=httpx.ReadTimeout("timeout")))
    asyncio.run(send_estimate(m, api, "rid", 4))
    assert "/excel_4" in m.answer.call_args.args[0]
    m.answer_document.assert_not_called()


def test_budget_reserved_for_both_formats(client, monkeypatch):
    path = start(client)
    monkeypatch.setenv("AMBITICA_AI", "gigachat")
    monkeypatch.setattr(provider, "extract", lambda *args: provider.Intent(patch=Brief()))
    monkeypatch.setattr(provider, "analyze", lambda *args: (["D1", "B1", "A1"], {}))
    submit(client, path)
    plan = client.get(path).json()["plan"]
    assert {x["id"] for x in plan["lines"]} == {"A1", "B1"}
    assert plan["total"] == "100000.00"


def test_month_range_and_numeric_reply(client):
    path = start(client)
    turn = submit(client, path, "Казань, январь–март 2027, статика")
    assert "бюджет" in turn["answer"]
    submit(client, path, "180 000")
    plan = client.get(path).json()["plan"]
    assert plan["brief"]["quantity"] == 3
    assert plan["total"] == "180000.00"
