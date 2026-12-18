"""Private-chat adapter. Run with python -m apps.telegram.bot."""

import asyncio
import os
from io import BytesIO

import httpx
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile, Message, Update

dp = Dispatcher()
# Volatile cursor only. Conversations and revisions belong to the API.
active: dict[int, str] = {}
HELP = """Отправьте текст брифа или документ TXT, DOCX, XLSX, PDF.
Например, «Казань, январь 2027, до 100 000 ₽, оба формата».
Для правки напишите «убери B1» или «добавь A2».
/new — новый бриф
/history — мои диалоги
/versions — редакции
/list — варианты
/excel — смета текущей версии\n/complete — отметить выполненный заказ для будущих подборов"""


def summary(plan):
    amount = (
        "нужны цены"
        if plan["missing"] and plan["missing"] == len(plan["lines"])
        else f"известная сумма {plan['total']} ₽"
    )
    lines = [
        f"Редакция {plan['number']} · {amount}",
        plan["summary"],
        plan["diff"],
        f"Срез {plan['snapshot'][:12]}",
    ]
    for x in plan["lines"]:
        price = x["cost"] + " ₽" if x["cost"] else "нужна цена"
        lines.append(
            f"{x['id']} · {x['name']} · {x['format']} · {price} · {x['source']}\n{x['reason']}"
        )
    for case in plan["cases"]:
        lines.append(f"Аналог {case['id']} · {case['summary']} · {case['source']}")
    return "\n".join(lines)


async def answer(m, text):
    for i in range(0, len(text), 1900):
        await m.answer(text[i : i + 1900])


async def send_estimate(m, api, rid, number):
    try:
        data = (await api.get(f"revisions/{rid}/estimate.xlsx")).raise_for_status().content
        await m.answer_document(BufferedInputFile(data, filename=f"Ambitica-v{number}.xlsx"))
    except (httpx.HTTPError, TelegramAPIError):
        await answer(m, f"Не удалось отправить смету. План сохранён. Повторите /excel_{number}.")


async def handle(m, update_id, api):
    uid = m.chat.id
    text = (m.text or "").strip()
    key = f"tg-{m.bot.id}-{update_id}"
    if text in ("/start", "/help"):
        return await answer(m, HELP)
    if text == "/history":
        history = (await api.get("conversations")).raise_for_status().json()
        return await answer(
            m, "\n".join(f"{h['title']} /open_{h['id']}" for h in history) or "Диалогов пока нет."
        )
    if text == "/new":
        active.pop(uid, None)
        return await answer(m, "Пришлите новый бриф.")
    if text.startswith("/open_"):
        cid = text[6:]
        if len(cid) != 32 or not cid.isalnum():
            return await answer(m, "Выберите диалог из /history.")
        chat = (await api.get("conversations/" + cid)).raise_for_status().json()
        active[uid] = cid
        log = "\n".join(f"Вы · {t['text']}\n{t['answer']}" for t in chat["messages"])
        return await answer(m, log or HELP)
    if m.document:
        doc = m.document
        if not doc.file_size or doc.file_size > 4_000_000:
            return await answer(m, "Допустимый размер до 4 МБ.")
        buffer = BytesIO()
        await m.bot.download(doc, destination=buffer)
        text = (
            (
                await api.post(
                    "documents", files={"file": (doc.file_name or "brief", buffer.getvalue())}
                )
            )
            .raise_for_status()
            .json()["text"]
        )
    if not text:
        return await answer(m, HELP)
    if uid not in active:
        if text.startswith("/"):
            return await answer(m, "Откройте диалог в /history.")
        active[uid] = (
            (await api.post("conversations", json={"title": text[:60], "request_id": key}))
            .raise_for_status()
            .json()["id"]
        )
    path = "conversations/" + active[uid]
    chat = (await api.get(path)).raise_for_status().json()
    plan = chat["plan"]
    if text.startswith("/"):
        ids = [t["revision"] for t in chat["messages"] if t["revision"]]
        if not plan:
            return await answer(m, "Сначала дополните бриф.")
        if text == "/complete":
            if not plan["lines"]:
                return await answer(m, "Пустую смету нельзя отметить выполненной.")
            return await answer(
                m,
                f"Заказ выполнен? Чтобы сохранить редакцию {plan['number']} как кейс вместо предыдущей, подтвердите /done_{plan['id']}",
            )
        if text.startswith("/done_"):
            if text[6:] != plan["id"] or not plan["lines"]:
                return await answer(
                    m, "Редакция изменилась. Проверьте /show и повторите /complete."
                )
            (await api.post(f"revisions/{plan['id']}/complete")).raise_for_status()
            return await answer(m, "Выполненный заказ добавлен в кейсы.")
        if text == "/versions":
            return await answer(
                m, "\n".join(f"Версия {i}  /show_{i}  /excel_{i}" for i in range(1, len(ids) + 1))
            )
        if text == "/list":
            return await answer(
                m,
                "\n".join(
                    f"{x['id']} · {x['name']} · {x['format']} · {x['cost'] or 'Уточнить'}"
                    for x in plan["alternatives"]
                )
                or "Других вариантов по брифу нет.",
            )
        command, _, number = text.partition("_")
        if command not in ("/show", "/excel"):
            return await answer(m, HELP)
        if number and (
            len(number) > 6 or not number.isdecimal() or not 1 <= int(number) <= len(ids)
        ):
            return await answer(m, "Проверьте номер в /versions.")
        rid = ids[int(number) - 1] if number else ids[-1]
        if command == "/show":
            return await answer(
                m, summary((await api.get("revisions/" + rid)).raise_for_status().json())
            )
        return await send_estimate(m, api, rid, number or len(ids))
    turn = (
        (
            await api.post(
                path + "/messages",
                json={
                    "text": text,
                    "request_id": key,
                    "base_revision_id": plan["id"] if plan else None,
                },
            )
        )
        .raise_for_status()
        .json()
    )
    await answer(m, turn["answer"])
    if turn["revision"] and turn["has_estimate"]:
        plan = (await api.get("revisions/" + turn["revision"])).raise_for_status().json()
        await send_estimate(m, api, plan["id"], plan["number"])


@dp.message()
async def receive(message: Message, event_update: Update):
    uid = str(message.chat.id)
    if message.chat.type != "private" or uid not in os.environ["TELEGRAM_USERS"].split(","):
        return
    headers = {"Authorization": "Bearer " + os.environ["BOT_API_SECRET"], "X-Telegram-Id": uid}
    async with httpx.AsyncClient(
        base_url=os.environ.get("API_URL", "http://127.0.0.1:8000/v1/"), headers=headers, timeout=65
    ) as api:
        try:
            await handle(message, event_update.update_id, api)
        except httpx.HTTPStatusError as error:
            if error.response.headers.get("content-type", "").startswith("application/json"):
                await message.answer(str(error.response.json().get("detail", "Проверьте запрос.")))
            else:
                await message.answer("Не удалось выполнить запрос. Проверьте /history.")
        except httpx.HTTPError:
            await message.answer("Сервис недоступен. Проверьте /history перед повтором.")


async def main():
    await dp.start_polling(Bot(os.environ["TELEGRAM_TOKEN"]), handle_as_tasks=False)


if __name__ == "__main__":
    asyncio.run(main())
