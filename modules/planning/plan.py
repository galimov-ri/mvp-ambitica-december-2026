from decimal import Decimal

from pydantic import BaseModel

from modules.ai.brief import Brief


class Line(BaseModel):
    id: str
    name: str
    address: str
    city: str
    category: str
    format: str
    kind: str
    terms: str
    verified: str | None
    price: str | None
    cost: str | None
    contacts: int | None
    source: str
    warnings: list[str]
    reason: str


class Case(BaseModel):
    id: str
    geo: str
    summary: str
    source: str
    budget: str
    formats: list[str]


class Plan(BaseModel):
    id: str
    parent: str | None
    number: int
    snapshot: str
    brief: Brief
    lines: list[Line]
    alternatives: list[Line]
    cases: list[Case]
    excluded: list[str]
    total: str
    contacts: int | None
    cpm: str | None
    percent: int
    missing: int
    summary: str
    diff: str


def line(f, b):
    rate = f["rates"].get(str(b.year))
    price = rate["price"] if rate else None
    warnings = []
    if price is None:
        warnings.append(f"Нет цены на {b.year} год")
    if not f["verified"]:
        warnings.append("Нет даты проверки")
    elif int(f["verified"][:4]) < b.year - 1:
        warnings.append("Данные могут устареть")
    source = "Каталог!" + (rate["cell"] if rate else f"A{f['row']} (нет столбца за {b.year})")
    common = {
        k: f[k]
        for k in (
            "id",
            "name",
            "address",
            "city",
            "category",
            "format",
            "kind",
            "terms",
            "verified",
        )
    }
    return Line(
        **common,
        price=price,
        cost=str(Decimal(price) * b.quantity) if price else None,
        contacts=f["contacts"] * b.quantity if f["contacts"] is not None else None,
        warnings=warnings,
        source=source,
        reason=f"{f['city']} · {f['category']} · {f['format']}. Совпадают география, формат и единица тарифа.",
    )


def make_plan(rid, sid, b, pool, previous, add, remove, cases, ranking):
    index = {key: i for i, key in enumerate(ranking)}
    ordered = sorted(
        pool,
        key=lambda f: (
            f["rates"].get(str(b.year), {}).get("price") is None,
            index.get(f["id"], len(index)),
        ),
    )
    # Give each geography and format an opportunity before filling the remaining slots.
    first = {}
    for f in ordered:
        first.setdefault((f["city"], f["kind"]), f)
    rows = {f["id"]: line(f, b) for f in [*first.values(), *ordered]}
    old = [x["id"] for x in previous["lines"]] if previous else []
    excluded = (set(previous["excluded"] if previous else []) | set(remove)) - set(add)
    manual = bool(add or remove)
    if manual and (set(add) - rows.keys() or set(remove) - set(old) or set(add) & set(remove)):
        raise ValueError("Проверьте ID и совместимость позиции с брифом.")
    targets = list(dict.fromkeys(old + add)) if manual else list(rows)
    selected = {}
    total = Decimal("0.00")
    rejected = []
    priced = any(x.price and x.id not in excluded for x in rows.values())
    for key in targets:
        if key in excluded or key not in rows:
            continue
        x = rows[key]
        if not manual and (len(selected) >= 6 or (priced and not x.cost)):
            continue
        cost = Decimal(x.cost or "0")
        above = total + cost > b.budget
        if above and (
            b.mode != "approx"
            or (not manual and selected and total + cost - b.budget >= b.budget - total)
        ):
            if key in add:
                rejected.append(f"{key} сверх лимита на {total + cost - b.budget} ₽")
            continue
        total += cost
        selected[key] = x
    missing = sum(x.cost is None for x in selected.values())
    hits = (
        sum(x.contacts or 0 for x in selected.values())
        if selected and all(x.contacts is not None for x in selected.values())
        else None
    )
    warnings = [f"{x.id} — {', '.join(x.warnings)}" for x in selected.values() if x.warnings]
    if missing:
        warnings.append("Итог неполный, бюджет требует проверки")
    if total > b.budget:
        warnings.append(f"Выше ориентира на {total - b.budget} ₽")
    if b.details:
        warnings.append("Проверьте соответствие дополнительным пожеланиям")
    coverage = {s for f in pool if f["id"] in selected for s in (f["region"], f["city"])}
    missing_geo = sorted(set(b.geo) - coverage - {"Россия"})
    if missing_geo:
        warnings.append("Без размещения — " + ", ".join(missing_geo))
    if "Россия" in b.geo:
        warnings.append(
            f"Федеральный запрос. Городов в подборке — {len({x.city for x in selected.values()})}. Сверьте охват."
        )
    for kind in b.formats:
        if all(x.kind != kind for x in selected.values()):
            warnings.append(
                "Нет выбранных позиций формата " + ("статика" if kind == "static" else "digital")
            )
    if selected:
        warnings.append("Подтвердите цены, доступность и условия у площадок.")
    else:
        warnings.append("Состав пуст. Проверьте лимит и фильтры или добавьте позиции.")
    inserted = [x for x in selected if x not in old]
    deleted = [x for x in old if x not in selected]
    diff = " · ".join(
        ([f"Добавлены {', '.join(inserted)}"] if inserted else [])
        + ([f"Убраны {', '.join(deleted)}"] if deleted else [])
        + rejected
    )
    return Plan(
        id=rid,
        parent=previous["id"] if previous else None,
        number=previous["number"] + 1 if previous else 1,
        snapshot=sid,
        brief=b,
        lines=list(selected.values()),
        alternatives=[x for k, x in rows.items() if k not in selected][:100],
        total=str(total),
        missing=missing,
        contacts=hits,
        cpm=str(round(total * 1000 / hits, 2)) if hits and not missing else None,
        percent=round(total * 100 / b.budget),
        excluded=sorted(excluded),
        summary="\n".join(warnings),
        diff=diff or "Состав сохранён",
        cases=cases,
    )
