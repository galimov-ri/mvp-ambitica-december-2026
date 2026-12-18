"""Map a complete, normalized workbook to immutable catalog facts."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

HEADER = ["ID", "Город", "Площадка", "Формат"]
FIELDS = ["Регион", "Тип", "Адрес", "Единица", "Контакты", "Дата проверки", "Условия"]
CASE_FIELDS = ["ID", "География", "Бюджет", "Форматы", "Описание", "Выборка"]
CASE_EXTRA = ["Год", "Период", "Единица", "Количество", "Типы", "Аудитория и пожелания"]
UNITS = ("месяц", "неделя")
FORMATS = {
    "Экран": "digital",
    "Лайтбокс": "static",
    "Постер": "static",
    "Статика": "static",
    "Digital": "digital",
}


def safe_archive(raw):
    with ZipFile(BytesIO(raw)) as z:
        files = z.infolist()
        if len(files) > 1000 or sum(i.file_size for i in files) > 40_000_000:
            raise ValueError("Архив превышает лимит.")
        if any("vbaproject" in n.lower() or "/externallinks/" in n.lower() for n in z.namelist()):
            raise ValueError("Макросы и внешние книги запрещены.")


def money(value):
    try:
        amount = Decimal(str(value).replace(" ", "").replace(",", "."))
        if (
            not amount.is_finite()
            or amount <= 0
            or amount > 10**10
            or amount != amount.quantize(Decimal(".01"))
        ):
            raise ValueError()
        return str(amount.quantize(Decimal(".01")))
    except (ValueError, InvalidOperation):
        raise ValueError("Проверьте сумму в рублях.") from None


def read_rows(sheet):
    if (sheet.max_row or 0) > 30001 or (sheet.max_column or 0) > 50:
        raise ValueError("Превышен размер листа.")
    for line in sheet.rows:
        if any(c.data_type in ("f", "e") for c in line):
            raise ValueError("Требуется выгрузка значений без формул и ошибок.")
        yield [c.value.strip() if isinstance(c.value, str) else c.value for c in line]


def parse_catalog(raw):
    safe_archive(raw)
    book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
    sid = sha256(b"map-v2" + raw).hexdigest()
    source = read_rows(book["Каталог"])
    names = next(source, [])
    years = names[4 : -len(FIELDS)]
    if (
        names[:4] != HEADER
        or names[-len(FIELDS) :] != FIELDS
        or not years
        or len(set(years)) != len(years)
        or not all(re.fullmatch("Цена RUB 20[0-9]{2}", str(y)) for y in years)
    ):
        raise ValueError("Нужна карта каталога v1 с однозначными годовыми ценами.")
    seen = set()
    rows = []
    gaps = 0
    for n, line in enumerate(source, 2):
        try:
            code, city, name, fmt = line[:4]
            region, category, address, unit, contacts, verified, terms = line[-len(FIELDS) :]
            if (
                not all(
                    isinstance(s, str) and 0 < len(s) <= 200
                    for s in (code, city, name, region, category)
                )
                or not re.fullmatch("[A-Za-z0-9_-]{1,40}", code)
                or code in seen
                or fmt not in FORMATS
                or unit not in UNITS
            ):
                raise ValueError("Проверьте ID, географию, тип, формат и единицу.")
            seen.add(code)
            if isinstance(verified, datetime):
                verified = verified.date()
            checked = date.fromisoformat(str(verified)).isoformat() if verified else None
            if contacts is not None and (type(contacts) != int or contacts < 0):
                raise ValueError("Проверьте прогноз контактов.")
            rates = {}
            for i, y in enumerate(years, 4):
                value = line[i]
                gaps += int(value is None)
                rates[y[-4:]] = {
                    "price": money(value) if value is not None else None,
                    "cell": f"{get_column_letter(i + 1)}{n}",
                }
            facts = {
                "id": code,
                "city": city,
                "region": region,
                "name": name,
                "category": category,
                "format": fmt,
                "kind": FORMATS[fmt],
                "address": str(address or ""),
                "unit": unit,
                "contacts": contacts,
                "verified": checked,
                "terms": str(terms or ""),
                "rates": rates,
                "row": n,
            }
            rows.append(
                {
                    "id": code,
                    "snapshot": sid,
                    "city": city,
                    "category": category,
                    "region": region,
                    "kind": FORMATS[fmt],
                    "position": n,
                    "facts": facts,
                }
            )
        except ValueError as e:
            raise ValueError(f"Каталог, строка {n}. {e}") from None
    if not rows:
        raise ValueError("Пустой каталог.")
    cases = []
    if "Кейсы" in book.sheetnames:
        records = read_rows(book["Кейсы"])
        header = next(records, [])
        if header not in (CASE_FIELDS, CASE_FIELDS + CASE_EXTRA):
            raise ValueError("Неверная карта кейсов.")
        keys = set()
        for n, record in enumerate(records, 2):
            key, geo, budget, formats, description, split, *extra = record
            if split == "контроль":
                continue
            if (
                split != "поиск"
                or not all(isinstance(x, str) and x for x in (key, geo, formats, description))
                or key in keys
                or key.startswith("order-")
                or len(key) > 80
            ):
                raise ValueError(f"Кейсы, строка {n}. Проверьте ID, поля и выборку.")
            keys.add(key)
            kinds = list(dict.fromkeys(formats.lower().split()))
            locations = [x.strip() for x in geo.split(",") if x.strip()]
            if not locations or not kinds or set(kinds) - {"static", "digital"}:
                raise ValueError(f"Кейсы, строка {n}. Проверьте географию и форматы.")
            amount = money(budget)
            year, period, unit, quantity, types, details = extra or [None] * 6
            if (
                (year is not None and (type(year) != int or not 2000 <= year <= 2099))
                or (unit is not None and unit not in UNITS)
                or (quantity is not None and (type(quantity) != int or not 1 <= quantity <= 52))
                or ((quantity is None) != (unit is None))
                or any(x is not None and not isinstance(x, str) for x in (types, period, details))
                or len(details or "") > 500
            ):
                raise ValueError(f"Кейсы, строка {n}. Проверьте параметры заказа.")
            categories = [x.strip() for x in (types or "").split(",") if x.strip()]
            cases.append(
                {
                    "id": key,
                    "geo": geo,
                    "locations": locations,
                    "budget": amount,
                    "formats": kinds,
                    "categories": categories,
                    "parameters": {
                        "geo": locations,
                        "budget": amount,
                        "formats": kinds,
                        "categories": categories,
                        "year": year,
                        "period": period or "",
                        "quantity": quantity,
                        "unit": unit,
                        "details": details or "",
                    },
                    "summary": description,
                    "source": f"Кейсы!A{n}:" + ("L" if extra else "E") + str(n),
                }
            )
    book.close()
    report = {
        "snapshot": sid,
        "offers": len(rows),
        "venues": len({(r["city"], r["facts"]["name"]) for r in rows}),
        "gaps": gaps,
        "cases": len(cases),
        "years": [y[-4:] for y in years],
        "geography": sorted({r[k] for r in rows for k in ("city", "region")}),
        "categories": sorted({r["category"] for r in rows}),
    }
    return report, rows, cases
