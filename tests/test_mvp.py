import asyncio
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from apps.api import main
from apps.api.service import Message, process
from apps.telegram.bot import active, handle, receive
from modules.ai import provider
from modules.ai.brief import Brief, parse_local
from modules.data import store
from modules.data.catalog import parse_catalog
from modules.export.estimate import template
from tools.evaluate import substantial

BASE = "/v1/conversations"
BRIEF = "Казань, январь 2027, до 100 000 рублей, нужны статика и digital"


def create(api):
    req = {"request_id": uuid4().hex}
    cid = api.post(BASE, json=req).json()["id"]
    assert api.post(BASE, json=req).json()["id"] == cid
    return BASE + "/" + cid


def send(api, path, text, base=None, **more):
    result = api.post(
        path + "/messages",
        json={"text": text, "request_id": uuid4().hex, "base_revision_id": base, **more},
    )
    return result.raise_for_status().json()


def current(api, path):
    return api.get(path).raise_for_status().json()["plan"]


def book_bytes(wb):
    data = BytesIO()
    wb.save(data)
    return data.getvalue()


def test_dialog_restart_and_ownership(client, monkeypatch):
    path = create(client)
    rev = send(client, path, BRIEF)["revision"]
    store.engine.dispose()
    again = TestClient(main.app)
    again.cookies.update(client.cookies)
    assert current(again, path)["id"] == rev
    other = TestClient(main.app)
    assert other.get(BASE).json() == []
    for url in (path, "/v1/revisions/" + rev, "/v1/revisions/" + rev + "/estimate.xlsx"):
        assert other.get(url).status_code == 404
    monkeypatch.setattr(main, "demo", False)
    assert client.get(path).status_code == 401


def test_import_versions(client, raw):
    s1 = store.catalog().id
    store.publish(*parse_catalog(raw))
    assert store.catalog().id == s1
    wb = load_workbook(BytesIO(raw))
    wb.active["F1"] = "Цена RUB 2026"
    with pytest.raises(ValueError):
        parse_catalog(book_bytes(wb))
    assert store.catalog().id == s1
    report, rows, cases = parse_catalog(raw)
    assert [c["id"] for c in cases] == ["K1", "K2"]
    assert len(rows) == 41 and report["gaps"] == 4
    assert rows[1]["facts"]["rates"]["2027"] == {"price": None, "cell": "F3"}


def test_multi_turn(client):
    path = create(client)
    question = send(client, path, "Казань, около 100 тысяч")
    assert question["status"] == "needs_input" and "форматы" in question["answer"]
    send(client, path, "Январь 2027, оба формата")
    p = current(client, path)
    assert p["brief"]["mode"] == "approx" and p["cases"][0]["id"] == "K1"
    assert [x["id"] for x in p["lines"]] == ["A1", "B1"]
    assert p["lines"][1]["source"] == "Каталог!F4"
    assert "Нет даты" in p["summary"]
    assert p["total"] == "100000.00"
    assert send(client, path, "Омск, неделя 2027", p["id"])["status"] == "no_matches"
    assert current(client, path)["id"] == p["id"]


def test_edits(client):
    path = create(client)
    v1 = send(client, path, BRIEF)["revision"]
    added = send(client, path, "добавь A2", v1, request_id="retry")
    assert send(client, path, "добавь A2", v1, request_id="retry") == added
    v2 = added["revision"]
    p = current(client, path)
    assert p["total"] == "100000.00" and p["missing"] == 1 and "неполный" in p["summary"]
    assert send(client, path, "убери один формат А", v2)["status"] == "needs_input"
    assert (
        client.post(
            path + "/edits", json={"remove": ["A2"], "request_id": "new", "base_revision_id": v1}
        ).status_code
        == 409
    )
    v3 = send(client, path, "", v2, remove=["B1", "A2"])["revision"]
    assert current(client, path)["total"] == "60000.00"
    send(client, path, "добавь D1", v3)
    assert "5000" in current(client, path)["diff"] and current(client, path)["total"] == "60000.00"
    send(client, path, "Все форматы", current(client, path)["id"])
    assert "B1" in current(client, path)["excluded"]


def test_race(client):
    cid = store.create("owner", uuid4().hex, "Test")
    first = process("owner", cid, Message(request_id="initial", text=BRIEF))

    def race(key):
        try:
            process(
                "owner",
                cid,
                Message(request_id=key, base_revision_id=first["revision"], remove=[key]),
            )
            return "ok"
        except store.Conflict:
            return "conflict"

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(race, ["B1", "A1"])) == ["conflict", "ok"]


def test_old_export_and_injection(client, raw, monkeypatch):
    path = create(client)
    rev = send(client, path, BRIEF)["revision"]
    url = "/v1/revisions/" + rev + "/estimate.xlsx"
    new = load_workbook(BytesIO(raw))
    new.active["F4"] = 100
    new.active["C4"] = "=1+1"
    new.active["C4"].data_type = "s"
    del new["Кейсы"]
    store.publish(*parse_catalog(book_bytes(new)))
    old = load_workbook(BytesIO(client.get(url).content))
    assert old["Digital"]["I2"].value == 40000 and old["Статика"]["I2"].value == 60000
    assert "Нет даты" in old["Digital"]["K2"].value
    assert old["Сводка"]["B6"].value == 100000
    fresh = create(client)
    v = send(client, fresh, BRIEF)["revision"]
    assert not current(client, fresh)["cases"]
    wb = load_workbook(BytesIO(client.get("/v1/revisions/" + v + "/estimate.xlsx").content))
    assert wb["Digital"]["C2"].data_type == "s" and wb["Digital"]["C2"].value == "=1+1"
    monkeypatch.setenv("ESTIMATE_TEMPLATE", "missing.xlsx")
    assert client.get(url).status_code == 422
    assert template()["Статика"]["O1"].value != template()["Digital"]["O1"].value


def test_documents(client):
    doc = Document()
    doc.add_paragraph(BRIEF)
    wb = Workbook()
    wb.active.append([BRIEF, "=1+1"])
    for ext, raw in [("txt", BRIEF.encode()), ("docx", book_bytes(doc)), ("xlsx", book_bytes(wb))]:
        result = client.post("/v1/documents", files={"file": ("brief." + ext, raw)})
        assert result.json()["text"] == BRIEF
    bomb = BytesIO()
    with ZipFile(bomb, "w", ZIP_DEFLATED) as z:
        z.writestr("big", bytes(40_000_001))
    for name, raw in [("bad.xlsx", bomb.getvalue()), ("voice.ogg", b"audio"), ("scan.pdf", b"")]:
        assert client.post("/v1/documents", files={"file": (name, raw)}).status_code == 422


def test_provider(client, monkeypatch):
    path = create(client)
    monkeypatch.setenv("AMBITICA_AI", "gigachat")
    monkeypatch.setattr(provider, "token", lambda client: "test")

    def reply(data):
        def mock(self, url, **kwargs):
            req = httpx.Request("POST", url)
            if data == "timeout":
                raise httpx.TimeoutException("timeout")
            if data == 429:
                return httpx.Response(429, request=req)
            content = data if isinstance(data, str) else next(data)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}, request=req
            )

        monkeypatch.setattr(httpx.Client, "post", mock)

    intent = provider.Intent(
        patch=Brief(**parse_local(BRIEF, store.catalog().report))
    ).model_dump_json()
    for response in ("timeout", 429, "bad", iter([intent, '{"ids":["fake"]}'])):
        reply(response)
        result = client.request(
            "POST", path + "/messages", json={"text": BRIEF, "request_id": "retry"}
        )
        assert result.status_code == 503
        assert not current(client, path)
    reply(iter([intent, '{"ids":["A1","B1"]}']))
    assert client.request(
        "POST", path + "/messages", json={"text": BRIEF, "request_id": "retry"}
    ).json()["revision"]


def test_telegram(client, monkeypatch):
    active.clear()
    monkeypatch.setenv("TELEGRAM_USERS", "123")
    monkeypatch.setenv("BOT_API_SECRET", "local")
    m = SimpleNamespace(
        chat=SimpleNamespace(id=123, type="private"),
        bot=SimpleNamespace(id=1),
        document=None,
        answer=AsyncMock(),
        answer_document=AsyncMock(),
        text="Казань, до 100 тыс.",
    )

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test/v1/",
            headers={"Authorization": "Bearer local", "X-Telegram-Id": "123"},
        ) as api:
            await handle(m, 10, api)
            assert "Уточните" in m.answer.call_args.args[0]
            m.answer_document.assert_not_awaited()
            m.text = "январь 2027, оба формата"
            await handle(m, 11, api)
            assert "100000.00" in m.answer.call_args.args[0]
            m.answer_document.assert_awaited_once()
            assert m.answer_document.call_args.args[0].filename == "Ambitica-v1.xlsx"
            m.text = "Убери B1"
            await handle(m, 12, api)
            assert "60000.00" in m.answer.call_args.args[0]
            await handle(m, 12, api)
            assert "Редакция 2" in m.answer.call_args.args[0]
            for i, cmd in enumerate(("/history", "/open_" + active[123], "/versions", "/excel_1")):
                m.text = cmd
                await handle(m, 20 + i, api)
            wb = load_workbook(BytesIO(m.answer_document.call_args.args[0].data))
            assert wb["Сводка"]["B6"].value == 100000
            m.text = "/complete"
            await handle(m, 30, api)
            m.text = "/done_" + m.answer.call_args.args[0].split("/done_")[1]
            await handle(m, 31, api)
            assert "добавлен в кейсы" in m.answer.call_args.args[0]
            m.chat.type = "group"
            m.answer.reset_mock()
            await receive(m, SimpleNamespace(update_id=30))
            m.answer.assert_not_called()

    asyncio.run(scenario())


def test_severity():
    assert not substantial(Decimal("0.20"), False)
    assert substantial(Decimal("0.21"), False)
    assert substantial(Decimal(0), True)


def test_limits_and_unknown_prices(client):
    path = create(client)
    v1 = send(client, path, BRIEF.replace("100 000", "99 999,99"))["revision"]
    assert current(client, path)["total"] == "60000.00"
    v2 = send(client, path, "Убери A1", v1)["revision"]
    assert current(client, path)["lines"] == []
    assert client.get("/v1/revisions/" + v2 + "/estimate.xlsx").status_code == 422
    other = create(client)
    result = send(client, other, BRIEF.replace("2027", "2029"))
    assert "Уточните цены" in result["answer"]
    plan = current(client, other)
    assert plan["missing"] == len(plan["lines"]) > 0
    assert all(x["cost"] is None for x in plan["lines"])


def test_region_and_federal(client):
    path = create(client)
    v1 = send(client, path, BRIEF.replace("Казань", "Татарстан"))["revision"]
    assert current(client, path)["brief"]["geo"] == ["Татарстан"]
    send(client, path, "Федеральная программа, до 500 тысяч", v1)
    p = current(client, path)
    assert {x["city"] for x in p["lines"]} == {"Казань", "Омск"}
    assert "Сверьте охват" in p["summary"]
