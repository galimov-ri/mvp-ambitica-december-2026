import os
from uuid import uuid4

from sqlalchemy import create_engine, event, insert, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.compiler import compiles

from modules.data.schema_v1 import active, chats, offers, revisions, snapshots, turns
from modules.data.schema_v2 import completed


@compiles(postgresql.JSONB, "sqlite")
def sqlite_json(element, compiler, **kwargs):
    return "JSON"


def make_engine(url):
    db = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if db.dialect.name == "sqlite":

        @event.listens_for(db, "connect")
        def foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

    return db


if not os.getenv("DATABASE_URL"):
    raise RuntimeError(
        "Для локального запуска выполните uv run --frozen -m tools.local gigachat "
        "или uv run --frozen -m tools.local для демо. Для сервера задайте DATABASE_URL."
    )
engine = make_engine(os.environ["DATABASE_URL"])
upsert = sqlite.insert if engine.dialect.name == "sqlite" else postgresql.insert


class Conflict(Exception):
    pass


class Missing(Exception):
    pass


def uid():
    return uuid4().hex


def activate(conn, sid):
    conn.execute(
        upsert(active)
        .values(id="catalog", snapshot=sid)
        .on_conflict_do_update(index_elements=["id"], set_={"snapshot": sid})
    )


def publish(report, rows, cases):
    sid = report["snapshot"]
    with engine.begin() as conn:
        added = conn.scalar(
            upsert(snapshots)
            .values(id=sid, report=report, cases=cases)
            .on_conflict_do_nothing()
            .returning(snapshots.c.id)
        )
        if added:
            conn.execute(insert(offers), rows)
        activate(conn, sid)


def catalog(sid=None):
    with engine.connect() as conn:
        sid = sid or conn.scalar(select(active.c.snapshot))
        row = conn.execute(select(snapshots).where(snapshots.c.id == sid)).mappings().first()
        if not row:
            raise Missing("Сначала загрузите каталог.")
        return row


def search(sid, brief):
    stmt = select(offers.c.facts).where(offers.c.snapshot == sid)
    if brief.geo and "Россия" not in brief.geo:
        stmt = stmt.where(or_(offers.c.city.in_(brief.geo), offers.c.region.in_(brief.geo)))
    if brief.formats:
        stmt = stmt.where(offers.c.kind.in_(brief.formats))
    if brief.categories:
        stmt = stmt.where(offers.c.category.in_(brief.categories))
    with engine.connect() as conn:
        return list(conn.scalars(stmt.order_by(offers.c.position)))


def create(owner, request, title):
    with engine.begin() as conn:
        conn.execute(
            upsert(chats)
            .values(id=uid(), owner=owner, request=request, title=title, version=0, state={})
            .on_conflict_do_nothing()
        )
        row = conn.execute(
            select(chats).where(chats.c.owner == owner, chats.c.request == request)
        ).one()
        if row.title != title:
            raise Conflict()
        return row.id


def history(owner):
    with engine.connect() as conn:
        stmt = select(chats.c.id, chats.c.title, chats.c.created, chats.c.version).where(
            chats.c.owner == owner
        )
        return conn.execute(stmt.order_by(chats.c.created.desc())).mappings().all()


def conversation(owner, cid):
    with engine.connect() as conn:
        row = (
            conn.execute(select(chats).where(chats.c.owner == owner, chats.c.id == cid))
            .mappings()
            .first()
        )
        if not row:
            raise Missing("Диалог недоступен.")
        log = (
            conn.execute(
                select(turns)
                .where(turns.c.chat == cid, turns.c.seq <= row.version)
                .order_by(turns.c.seq)
            )
            .mappings()
            .all()
        )
        return row, log


def revision(owner, rid):
    with engine.connect() as conn:
        plan = conn.scalar(
            select(revisions.c.plan)
            .join(chats)
            .where(chats.c.owner == owner, revisions.c.id == rid)
        )
        if not plan:
            raise Missing("Редакция недоступна.")
        return plan


def save(row, request, digest, state, result, plan):
    # Compare-and-swap after model I/O. The losing transaction can only replay the same request.
    seq = row.version + 1
    with engine.begin() as conn:
        changed = conn.scalar(
            update(chats)
            .where(chats.c.id == row.id, chats.c.version == row.version)
            .values(state=state, version=seq)
            .returning(chats.c.id)
        )
        if not changed:
            duplicate = conn.execute(
                select(turns).where(turns.c.chat == row.id, turns.c.request == request)
            ).first()
            if duplicate and duplicate.digest == digest:
                return duplicate.result
            raise Conflict()
        if plan:
            conn.execute(
                insert(revisions).values(
                    id=plan["id"], snapshot=plan["snapshot"], plan=plan, chat=row.id
                )
            )
        conn.execute(
            insert(turns).values(
                chat=row.id, request=request, digest=digest, seq=seq, result=result
            )
        )
    return result


def complete(owner, rid):
    """Фиксируем одну выполненную редакцию на диалог, синхронно с правками."""
    with engine.begin() as conn:
        cid = conn.scalar(
            select(revisions.c.chat)
            .join(chats)
            .where(chats.c.owner == owner, revisions.c.id == rid)
        )
        if not cid:
            raise Missing("Редакция недоступна.")
        # Получаем блокировку записи и на SQLite, где FOR UPDATE не поддержан.
        state = conn.scalar(
            update(chats)
            .where(chats.c.id == cid, chats.c.owner == owner)
            .values(version=chats.c.version)
            .returning(chats.c.state)
        )
        if state.get("revision") != rid:
            raise Conflict()
        plan = conn.scalar(select(revisions.c.plan).where(revisions.c.id == rid))
        lines = plan["lines"]
        if not lines:
            raise ValueError("Пустую смету нельзя отметить выполненной.")
        brief = plan["brief"]
        cities = sorted({x["city"] for x in lines})
        kinds = sorted({x["kind"] for x in lines})
        data = {
            "id": "order-" + rid,
            "source": f"Выполненный заказ · редакция {plan['number']} · {rid}",
            "geo": ", ".join(cities),
            "locations": cities,
            "budget": brief["budget"],
            "formats": kinds,
            "parameters": brief,
            "categories": sorted({x["category"] for x in lines}),
            "offer_ids": [x["id"] for x in lines],
            "summary": "Выполнено размещение · "
            + ", ".join(dict.fromkeys(x["format"] for x in lines)),
        }
        conn.execute(
            upsert(completed)
            .values(chat=cid, revision=rid, parameters=data)
            .on_conflict_do_update(
                index_elements=["chat"], set_={"revision": rid, "parameters": data}
            )
        )
        return data["id"]


def completed_cases(owner, exclude):
    with engine.connect() as conn:
        return list(
            conn.scalars(
                select(completed.c.parameters)
                .join(chats)
                .where(chats.c.owner == owner, completed.c.chat != exclude)
                .order_by(completed.c.created.desc(), completed.c.revision)
            )
        )


def completed_revision(owner, cid):
    with engine.connect() as conn:
        return conn.scalar(
            select(completed.c.revision)
            .join(chats)
            .where(chats.c.owner == owner, completed.c.chat == cid)
        )
