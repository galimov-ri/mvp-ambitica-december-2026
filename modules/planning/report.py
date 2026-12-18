"""Одна редакция для текста и Excel. Никаких запросов к каталогу или модели."""

from decimal import Decimal


def formats(kinds):
    return " и ".join("статика" if k == "static" else "digital" for k in kinds)


def budget_mode(b):
    return {"hard": "Лимит", "approx": "Ориентир", "unknown": "Бюджет"}[b.mode]


def analogy(case):
    period = ""
    if case.parameters:
        b = case.parameters
        period = " ".join(str(x) for x in [b.period, b.year] if x)
    return " · ".join(
        x
        for x in [
            case.geo,
            formats(case.formats),
            case.budget + " ₽",
            period,
            ", ".join(case.categories),
            case.summary,
            case.source,
        ]
        if x
    )


def report(plan):
    b = plan.brief
    if not plan.lines:
        return f"Редакция {plan.number}. В плане нет выбранных позиций. Проверьте бюджет и доступные варианты.\n{plan.summary}"
    headline = f"Редакция {plan.number} · черновик"
    if plan.missing == len(plan.lines):
        headline += ". Уточните цены всех позиций для расчёта бюджета."
    else:
        headline += f" · {plan.total} ₽"
        if plan.missing:
            headline += " по известным ценам"
        else:
            delta = b.budget - Decimal(plan.total)
            if delta > 0:
                headline += f" · остаток {delta} ₽"
            elif not delta:
                headline += " · бюджет использован полностью"
    blocks = [
        headline,
        f"{', '.join(b.geo)} · {b.period} {b.year} · {formats(b.formats)}\n{budget_mode(b)} {b.budget} ₽",
    ]
    if b.categories:
        blocks.append("Типы площадок — " + ", ".join(b.categories))
    if b.details:
        blocks.append("Пожелания — " + b.details)
    if plan.parent:
        blocks.append(plan.diff)
    for x in plan.lines:
        cost = x.cost + " ₽" if x.cost else "цена по запросу"
        blocks.append(f"{x.id} · {x.name} · {cost}\n{x.reason} {x.source}")
    if plan.contacts is not None:
        blocks.append(
            f"Прогноз контактов — {plan.contacts}" + (f" · CPM {plan.cpm} ₽" if plan.cpm else "")
        )
    if plan.cases:
        blocks.append("Похожие заказы\n" + "\n".join(f"{c.id} · {analogy(c)}" for c in plan.cases))
    else:
        blocks.append("Похожих заказов в доступной базе нет.")
    blocks.append("Что проверить\n" + plan.summary)
    return "\n\n".join(blocks)
