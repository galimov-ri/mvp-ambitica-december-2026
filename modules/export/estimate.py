from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from modules.data.catalog import safe_archive
from modules.planning.report import analogy, budget_mode, formats

HEAD = [
    "ID",
    "Город",
    "Площадка",
    "Адрес",
    "Формат",
    "Ставка, ₽",
    "Единица",
    "Количество",
    "Сумма, ₽",
    "Контакты",
    "Проверить",
    "Источник",
    "Дата проверки",
    "Почему выбрано",
]
TABS = {
    "Статика": HEAD + ["Монтаж / условия"],
    "Digital": HEAD + ["Показ / условия"],
    "Сводка": ["Параметр", "Значение"],
}


def template():
    wb = Workbook()
    wb.remove(wb.active)
    for name, cols in TABS.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
        for i, c in enumerate(ws[1], 1):
            ws.column_dimensions[get_column_letter(i)].width = (
                65 if name == "Сводка" and i == 2 else 36 if i in (3, 4, 11, 14, 15) else 21
            )
            c.font = Font(name="Calibri", bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="5041C6")
        ws.freeze_panes = "B2"
        ws.sheet_view.showGridLines = False
        ws.row_dimensions[1].height = 28
    return wb


def write(ws, values, alert=False):
    n = ws.max_row + 1
    ws.row_dimensions[n].height = min(
        405, max(42, 16 * max(len(str(v)) // 32 + str(v).count("\n") + 1 for v in values))
    )
    for i, value in enumerate(values, 1):
        cell = ws.cell(n, i, value)
        if isinstance(value, str):
            cell.data_type = "s"
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        if isinstance(value, Decimal):
            cell.number_format = "#,##0.00"
        if alert and i in (6, 9, 11) or n % 2 == 0:
            cell.fill = PatternFill(
                "solid", fgColor="FFF0CC" if alert and i in (6, 9, 11) else "F4F4FC"
            )
        if alert and i == 11:
            cell.font = Font(bold=True, color="975200")


def export(plan, path=None):
    wb = template()
    if path:
        try:
            raw = Path(path).read_bytes()
            safe_archive(raw)
            wb = load_workbook(BytesIO(raw), keep_links=False)
            if wb.sheetnames != list(TABS) or any(
                ws.sheet_state != "visible"
                or ws.max_row != 1
                or next(ws.values) != tuple(TABS[ws.title])
                for ws in wb
            ):
                raise ValueError()
        except Exception:  # noqa: BLE001 - hide third-party parser details at the document boundary
            raise ValueError("Шаблон несовместим с картой экспорта v1.") from None
    b = plan.brief
    for x in plan.lines:
        write(
            wb["Digital" if x.kind == "digital" else "Статика"],
            [
                x.id,
                x.city,
                x.name,
                x.address,
                x.format,
                Decimal(x.price) if x.price else None,
                b.unit,
                b.quantity,
                Decimal(x.cost) if x.cost else None,
                x.contacts,
                "; ".join(x.warnings) or "Проверить доступность",
                x.source,
                x.verified,
                x.reason,
                x.terms,
            ],
            bool(x.warnings),
        )
    summary = wb["Сводка"]
    for name, value in [
        ("Черновик", f"Редакция {plan.number} · {plan.id}"),
        ("Срез", plan.snapshot),
        ("Период", f"{b.period} · {b.year}"),
        ("Бюджет, ₽", b.budget),
        (
            "Известная сумма, ₽",
            Decimal(plan.total) if plan.missing < len(plan.lines) else "Требует уточнения",
        ),
        ("Без цены", plan.missing),
        ("Проверить", plan.summary),
        ("Изменения", plan.diff),
        ("География", ", ".join(b.geo)),
        ("Форматы", formats(b.formats)),
        ("Типы площадок", ", ".join(b.categories) or "Без ограничения"),
        ("Аудитория и пожелания", b.details or "Не указаны"),
        ("Условие бюджета", budget_mode(b)),
        ("Использовано, %", plan.percent if not plan.missing else "Неполный расчёт"),
        ("Прогноз контактов", plan.contacts if plan.contacts is not None else "Нет полных данных"),
        ("CPM, ₽", Decimal(plan.cpm) if plan.cpm else "Нет полных данных"),
        ("Аналоги", "Для сравнения. Цены взяты из каталога." if plan.cases else "Совпадений нет"),
    ]:
        write(summary, [name, value])
    for case in plan.cases:
        write(summary, [f"Аналог {case.id}", analogy(case)])
    for sheet in (wb["Статика"], wb["Digital"]):
        sheet.auto_filter.ref = sheet.dimensions
    wb.active = 2
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
