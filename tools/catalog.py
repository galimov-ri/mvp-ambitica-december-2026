import json
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from modules.data import store
from modules.data.catalog import CASE_EXTRA, CASE_FIELDS, FIELDS, HEADER, parse_catalog


def sample(scale=False):
    wb = Workbook()
    ws = wb.active
    ws.title = "Каталог"
    ws.append(HEADER + ["Цена RUB 2026", "Цена RUB 2027"] + FIELDS)
    for code, place, fmt, old, current in [
        ("A1", "А", "Постер", 55000, 60000),
        ("A2", "А", "Экран", 35000, None),
        ("B1", "Б", "Экран", None, 40000),
        ("C1", "В", "Экран", None, 10000),
        ("D1", "Г", "Экран", None, 45000),
    ]:
        omsk = code == "C1"
        ws.append(
            [
                code,
                "Омск" if omsk else "Казань",
                place,
                fmt,
                old,
                current,
                "Омская область" if omsk else "Татарстан",
                "ТЦ",
                "",
                "месяц",
                None,
                None if code == "B1" else "2026-12-15",
                "Подтвердить монтаж",
            ]
        )
    cities = ["Санкт-Петербург", "Москва", "Казань"]
    for c, venues in enumerate(
        json.loads(Path(__file__).with_name("demo.json").read_text(encoding="utf-8"))
    ):
        for i, (name, address, fmt, price, hits, *stale) in enumerate(venues):
            prefix = ["SPB", "MSK", "KZN"][c]
            category = ["ТЦ", "БЦ", "Фитнес", "Кинотеатр"][i % 4]
            ws.append(
                [
                    f"{prefix}-{i + 1:02}",
                    cities[c],
                    f"{category} «{name}»",
                    ["Экран", "Лайтбокс", "Постер"][fmt],
                    price,
                    price,
                    ["Санкт-Петербург", "Москва", "Татарстан"][c],
                    category,
                    address,
                    "неделя",
                    hits,
                    None if stale else "2026-12-10",
                    "Запросить технические требования у площадки",
                ]
            )
    if scale:
        for i in range(1450):
            for j in range(3 + i % 13):
                ws.append(
                    [
                        f"BIG{i}-{j}",
                        "Пермь",
                        f"ТЦ {i}",
                        "Постер",
                        None,
                        1000 + j,
                        "Пермский край",
                        "ТЦ",
                        "",
                        "месяц",
                        None,
                        None,
                        "",
                    ]
                )
    cases = wb.create_sheet("Кейсы")
    cases.append(CASE_FIELDS + CASE_EXTRA)
    cases.append(
        [
            "K1",
            "Казань",
            100000,
            "static digital",
            "Размещение двух форматов на площадке А",
            "поиск",
            2026,
            "январь",
            "месяц",
            1,
            "ТЦ",
            "Семьи с детьми",
        ]
    )
    cases.append(
        [
            "K2",
            "Санкт-Петербург",
            500000,
            "static digital",
            "Запуск коллекции в ТЦ и фитнес-клубах",
            "поиск",
            2026,
            "февраль",
            "неделя",
            4,
            "ТЦ, Фитнес",
            "Спортивная одежда",
        ]
    )
    cases.append(["K3", "Казань", 100000, "static", "Эталон", "контроль"])
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def local_path(name):
    path = Path(name).resolve()
    if not path.is_relative_to(Path.cwd()):
        raise ValueError("Выберите файл внутри проекта.")
    return path


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--file")
    parser.add_argument("--sample")
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--restore")
    args = parser.parse_args()
    if args.restore:
        report = store.catalog(args.restore).report
        if args.activate:
            with store.engine.begin() as conn:
                store.activate(conn, args.restore)
    else:
        raw = local_path(args.file).read_bytes() if args.file else sample(args.large)
        if args.sample:
            with local_path(args.sample).open("xb") as f:
                f.write(raw)
        report, rows, cases = parse_catalog(raw)
        if args.activate:
            store.publish(report, rows, cases)
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in ("categories", "geography")},
            ensure_ascii=False,
        )
    )
