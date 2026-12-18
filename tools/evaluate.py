"""Offline controls, or explicitly enabled educational GigaChat run."""

import json
import os
from decimal import Decimal

from modules.ai import provider
from modules.ai.brief import Brief, parse_local, similar
from modules.data.catalog import parse_catalog
from modules.planning.plan import make_plan, shortlist
from tools.catalog import sample


def substantial(fraction, critical):
    return fraction > Decimal("0.20") or critical


def evaluate(live=False):
    report, rows, cases = parse_catalog(sample())
    probes = [
        ("Казань, январь 2027, до 100 тысяч рублей, статика и digital", {"A1", "B1"}),
        ("Омск, 1 месяц 2027, до 15000 ₽, digital", {"C1"}),
        ("Казань, январь 2027, до 60000 ₽, статика", {"A1"}),
    ]
    correct = linked = total = 0
    for i, (text, expected) in enumerate(probes):
        brief = (
            provider.extract(text, Brief(), []).patch
            if live
            else Brief(**parse_local(text, report))
        )
        pool = [
            r["facts"]
            for r in rows
            if r["city"] in brief.geo
            and r["kind"] in brief.formats
            and r["facts"]["unit"] == brief.unit
        ]
        if brief.question():
            continue
        analogs = similar(brief, cases)
        matches = shortlist(brief, pool)
        ranks, evidence = provider.analyze(brief, matches, analogs) if live else ([], {})
        p = make_plan(
            str(i), report["snapshot"], brief, pool, None, [], [], analogs, ranks, evidence, matches
        )
        correct += int({x.id for x in p.lines} == expected)
        for x in p.lines:
            total += 1
            linked += int(
                any(
                    x.id == f["id"]
                    and x.source == "Каталог!" + f["rates"]["2027"]["cell"]
                    and x.price == f["rates"]["2027"]["price"]
                    for f in pool
                )
            )
    print(
        json.dumps(
            {
                "model": os.getenv("GIGACHAT_MODEL", "GigaChat") if live else "local",
                "suite": "synthetic-v2",
                "exact_plans": [correct, len(probes)],
                "sources": [linked, total],
            }
        )
    )
    return correct == len(probes) and total > 0 and linked == total


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    raise SystemExit(0 if evaluate(parser.parse_args().live) else 1)
