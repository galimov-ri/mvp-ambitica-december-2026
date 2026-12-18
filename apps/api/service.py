import os
import re
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from modules.ai import provider
from modules.ai.brief import Brief, parse_local, similar
from modules.data import store
from modules.planning.plan import Plan, make_plan, shortlist
from modules.planning.report import report


class Start(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="Новый бриф", min_length=1, max_length=100)


class Message(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    base_revision_id: str | None = None
    text: str = Field(default="", max_length=12000)
    add: list[str] = Field(default_factory=list, max_length=30)
    remove: list[str] = Field(default_factory=list, max_length=30)


class Turn(BaseModel):
    text: str
    answer: str
    status: Literal["draft", "needs_input", "no_matches"]
    revision: str | None = None
    has_estimate: bool = False


class Chat(BaseModel):
    id: str
    title: str
    messages: list[Turn]
    plan: Plan | None
    brief: Brief
    completed_revision: str | None = None


def detail(owner, cid):
    row, log = store.conversation(owner, cid)
    rid = row.state.get("revision")
    return Chat(
        id=cid,
        title=row.title,
        completed_revision=store.completed_revision(owner, cid),
        messages=[x.result for x in log],
        brief=Brief(**row.state.get("brief", {})),
        plan=store.revision(owner, rid) if rid else None,
    )


def candidates(sid, b):
    return [f for f in store.search(sid, b) if f["unit"] == b.unit]


def resolve(text, current, pool):
    remove = bool(re.search("убер|исключ|удал|сними", text.lower()))
    add = bool(re.search("добав|верни|включи", text.lower()))
    if not remove and not add:
        return [], [], ""
    options = current if remove else pool
    tokens = set(re.findall(r"[\w-]+", text.lower()))
    found = [x["id"] for x in options if x["id"].lower() in tokens]
    if not found:
        found = [
            x["id"]
            for x in options
            if x["name"].lower() in tokens
            or any(t in text.lower() for t in re.findall("«([^»]+)»", x["name"].lower()))
        ]
    if len(found) != 1 or (remove and add):
        return (
            [],
            [],
            "Уточните действие и ID одного формата, например «убери A2». ID указан в карточке площадки.",
        )
    return ([] if remove else found, found if remove else [], "")


def process(owner, cid, msg):
    # Telegram assigns the same update ID across retries even after the plan advanced.
    ignored = {"base_revision_id"} if owner.startswith("tg/") else set()
    digest = sha256(msg.model_dump_json(exclude=ignored).encode()).hexdigest()
    row, log = store.conversation(owner, cid)
    for turn in log:
        if turn.request == msg.request_id:
            if turn.digest != digest:
                raise store.Conflict()
            return turn.result
    state = dict(row.state)
    base = state.get("revision")
    if base != msg.base_revision_id:
        raise store.Conflict()
    previous = store.revision(owner, base) if base else None
    current = previous["lines"] if previous else []
    snap = store.catalog(state.get("snapshot"))
    b = Brief(**state.get("brief", {}))
    text = msg.text.strip()
    add, remove = msg.add, msg.remove
    clarification = ""
    live = os.getenv("AMBITICA_AI", "local") == "gigachat"

    def finish(answer, status="needs_input", plan=None):
        result = Turn(
            text=text,
            answer=answer,
            status=status,
            revision=plan.id if plan else None,
            has_estimate=bool(plan and plan.lines),
        )
        return store.save(
            row,
            msg.request_id,
            digest,
            state,
            result.model_dump(),
            plan.model_dump(mode="json") if plan else None,
        )

    if add or remove:
        if not previous or text:
            raise ValueError("Выберите текущую редакцию.")
        text = " · ".join(
            ([f"Добавить {', '.join(add)}"] if add else [])
            + ([f"Убрать {', '.join(remove)}"] if remove else [])
        )
    else:
        if not text or "\x00" in text:
            raise ValueError("Введите текст запроса.")
        if live:
            intent = provider.extract(
                text,
                b,
                [{"id": x["id"], "name": x["name"]} for x in current],
                snap.report["categories"],
            )
            clarification = intent.question
            patch = intent.patch.model_dump(exclude_unset=True, exclude_none=True)
            patch = {k: v for k, v in patch.items() if v not in ([], "", "unknown")}
            add, remove = intent.add, intent.remove
            explicit = parse_local(text, snap.report)
            if b.budget and "budget" not in explicit:
                patch.pop("mode", None)
            for field in ("budget", "year", "quantity"):
                value = patch.get(field)
                if field in explicit:
                    if value is not None and Decimal(value) != Decimal(explicit[field]):
                        return finish(
                            "Проверьте распознанную сумму и период. Повторите их цифрами с единицами."
                        )
                    patch[field] = explicit[field]
                elif value is not None and Decimal(value) != getattr(b, field):
                    return finish("Напишите бюджет в рублях, длительность и год цифрами.")
            # Локальная проверка не заменяет понимание пожеланий моделью.
            for field in ("geo", "unit", "mode", "period", "formats", "categories"):
                if field in explicit:
                    patch[field] = explicit[field]
            if patch.get("categories") and set(patch["categories"]) - set(
                snap.report["categories"]
            ):
                return finish(
                    "Уточните тип площадки. В каталоге есть "
                    + ", ".join(snap.report["categories"])
                    + "."
                )
            if (add or remove) and any(getattr(b, k) != v for k, v in patch.items()):
                return finish(
                    "Сначала измените параметры брифа, затем укажите правку состава по ID."
                )
            if clarification and (base or add or remove):
                return finish(clarification)
            if (add or remove) and (
                not base
                or any(
                    not re.search(
                        r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", text, re.IGNORECASE
                    )
                    for key in add + remove
                )
            ):
                return finish("Уточните ID формата из карточки площадки.")
        else:
            add, remove, question = (
                resolve(text, current, candidates(snap.id, b)) if base else ([], [], "")
            )
            if question:
                return finish(question)
            patch = {} if add or remove else parse_local(text, snap.report)
        if not patch and not add and not remove and base:
            return finish(
                "Уточните пожелание. Можно изменить бюджет, город, формат или указать ID площадки."
            )
        try:
            b = Brief.model_validate({**b.model_dump(), **patch})
        except ValidationError:
            raise ValueError("Проверьте период и сумму бюджета.") from None
    if question := b.question() or clarification:
        state["brief"] = b.model_dump(mode="json")
        return finish(question)
    pool = candidates(snap.id, b)
    if not pool:
        if not previous:
            state["brief"] = b.model_dump(mode="json")
        return finish(
            "Подходящих предложений нет. Измените город, формат или единицу периода (неделя или месяц).",
            "no_matches",
        )
    if live and (set(add) - {x["id"] for x in pool} or set(remove) - {x["id"] for x in current}):
        return finish("Позиция не найдена в текущей подборке. Проверьте ID.")
    manual = bool(add or remove)
    excluded = set(previous["excluded"] if previous else [])
    matches = shortlist(b, pool, (excluded | set(remove)) - set(add))
    if manual and previous:
        cases = previous["cases"]
        ranking = previous.get("ranked_ids", [])
        explanations = {}
    else:
        cases = similar(
            b,
            snap.cases + store.completed_cases(owner, cid),
            {x["city"]: x["region"] for x in pool},
        )
        ranking, explanations = provider.analyze(b, matches, cases) if live else ([], {})
    plan = make_plan(
        store.uid(), snap.id, b, pool, previous, add, remove, cases, ranking, explanations, matches
    )
    state.update(brief=b.model_dump(mode="json"), revision=plan.id, snapshot=snap.id)
    return finish(report(plan), "draft", plan)
