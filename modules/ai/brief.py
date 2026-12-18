import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    geo: list[str] = []
    budget: Decimal | None = Field(None, gt=0, max_digits=13, decimal_places=2)
    mode: Literal["hard", "approx", "unknown"] = "unknown"
    formats: list[Literal["static", "digital"]] = []
    categories: list[str] = []
    year: int | None = Field(None, ge=2000, le=2099)
    period: str = ""
    unit: Literal["неделя", "месяц"] | None = None
    quantity: int | None = Field(None, ge=1, le=52)
    details: str = Field("", max_length=500)

    def question(self):
        missing = []
        if not self.geo:
            missing.append("город или регион")
        if not self.budget:
            missing.append("бюджет в рублях")
        if not self.formats:
            missing.append("форматы (статика, digital или оба)")
        if not self.year:
            missing.append("год")
        if not self.unit or not self.quantity:
            missing.append("период в неделях или месяцах")
        return "Уточните " + ", ".join(missing) + "." if missing else ""


def match_geo(text, report):
    aliases = {
        "Москва": r"москв[аеуы]|мск",
        "Казань": r"казан[ьи]",
        "Санкт-Петербург": r"санкт[- ]петербург[ае]?|спб|питер[ае]?",
        "Омск": "омск[ае]?",
    }
    if re.search("росси[яию]|федеральн", text):
        return ["Россия"]
    return [
        name
        for name in report["geography"]
        if re.search(r"\b(?:" + aliases.get(name, re.escape(name.lower())) + r")\b", text)
    ]


def parse_local(text, report):
    s = text.lower().replace("ё", "е").replace("\xa0", " ")
    patch = {}
    geo = match_geo(s, report)
    if geo:
        patch["geo"] = geo
    amount = re.search(
        r"(?<![\d-])(\d+(?:[ ]\d{3})*(?:[.,]\d{1,2})?)\s*(млн|миллион\w*|тыс\w*|[кk]\b|руб\w*|₽|р\b)",
        s,
    )
    if not amount:
        amount = re.search(
            r"(?:бюджет\w*|лимит|до)\s*[:=]?\s*(?:до\s*)?(\d+(?:[ ]\d{3})*(?:[.,]\d{1,2})?)()", s
        )
    if amount:
        unit = amount[2]
        scale = (
            1000000 if unit.startswith("м") else 1000 if unit.startswith(("тыс", "к", "k")) else 1
        )
        patch.update(
            budget=str(Decimal(amount[1].replace(" ", "").replace(",", ".")) * scale),
            mode="approx" if re.search("около|примерно|ориентир|порядка|~", s) else "hard",
        )
    year = re.search(r"\b(20\d\d)\b", s)
    if year:
        patch["year"] = int(year[1])
    month = re.search(
        r"\b(?:январ|феврал|март|апрел|ма[йея]|июн|июл|август|сентябр|октябр|ноябр|декабр)\w*", s
    )
    duration = re.search(r"\b(\d+|один|одна|две|два|три|четыре)\s*(нед\w*|мес\w*)", s)
    if duration:
        qty = (
            int(duration[1])
            if duration[1].isdigit()
            else {"один": 1, "одна": 1, "две": 2, "два": 2, "три": 3, "четыре": 4}[duration[1]]
        )
        label = month[0] + " · " + duration[0] if month else duration[0]
        patch.update(
            quantity=qty, unit="неделя" if duration[2].startswith("нед") else "месяц", period=label
        )
    elif re.search(r"\bнедел[яюи]\b", s):
        patch.update(quantity=1, unit="неделя", period="1 неделя")
    elif month or re.search(r"\bмесяц\b", s):
        patch.update(quantity=1, unit="месяц", period=month[0] if month else "1 месяц")
    kinds = []
    if re.search("стати[кч]|постер|лайтбокс|static", s):
        kinds.append("static")
    if re.search("digital|диджит|цифров|экран", s):
        kinds.append("digital")
    if re.search(r"(все|оба|любые) формат|\bоба\b", s):
        kinds = ["static", "digital"]
    if kinds:
        patch["formats"] = kinds
    categories = [
        c for c in report["categories"] if re.search(r"\b" + re.escape(c.lower()) + r"\w*\b", s)
    ]
    if "все типы" in s:
        patch["categories"] = []
    elif categories:
        patch["categories"] = (
            [c for c in report["categories"] if c not in categories] if "без " in s else categories
        )
    if re.search(r"\b(ца|аудитори\w*|бренд\w*|для)\b", s):
        patch["details"] = text[:500]
    return patch


def similar(brief, cases):
    matches = []
    for case in cases:
        if case["geo"] not in brief.geo and "Россия" not in brief.geo:
            continue
        common = set(brief.formats).intersection(case["formats"])
        if not common:
            continue
        delta = abs(Decimal(case["budget"]) - brief.budget) / brief.budget
        if delta > Decimal("0.5"):
            continue
        overlap = len(set(brief.details.lower().split()) & set(case["summary"].lower().split()))
        matches.append((delta, -len(common), -overlap, case))
    return [x[-1] for x in sorted(matches, key=lambda x: x[:3])[:3]]
