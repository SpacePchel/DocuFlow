import json
from pathlib import Path

PRICE = json.loads(Path(__file__).with_name("R1.json").read_text(encoding="utf-8"))
LABELS = {
    "number": "Номер",
    "vendor": "Поставщик",
    "currency": "Валюта",
    "date": "Дата",
    "total": "Итог",
    "code": "Код",
    "name": "Название",
    "qty": "Количество",
    "price": "Цена",
    "amount": "Сумма",
}
STATES = {"missing": "отсутствует", "unreadable": "не читается", "unparsed": "не удалось извлечь"}
HEAD = ("vendor", "number", "date", "currency", "total")


def rub(n):
    return f"{n // 100:,}".replace(",", " ") + (f",{n % 100:02d}" if n % 100 else "") + " ₽"


def field(doc, path):
    if path in HEAD:
        return doc[path]
    _, i, key = path.split(".")
    return doc["lines"][int(i)][key]


def natural_key(doc):
    vals = [doc[k]["value"] for k in HEAD[:3]]
    if any(v is None for v in vals):
        return None
    return json.dumps(
        ["".join(v.split()).casefold().replace("ё", "е") for v in vals], ensure_ascii=False
    )


def check(doc, tariff=PRICE):
    issues = []

    def issue(path, reason, actual=None, expected=None):
        issues.append(
            dict(
                path=path,
                reason=reason,
                actual=actual,
                expected=expected,
                delta=actual - expected
                if isinstance(expected, int) and isinstance(actual, int)
                else None,
            )
        )

    for warning in doc["warnings"]:
        issue("total", warning)
    for k in HEAD:
        if doc[k]["value"] is None:
            issue(k, LABELS[k] + " · " + STATES[doc[k]["state"]])
    if doc["currency"]["value"] not in (None, "RUB"):
        issue("currency", "Поддерживаются только рубли", doc["currency"]["value"], "RUB")
    if not doc["lines"]:
        issue("total", "Позиции не найдены")
    vendor = doc["vendor"]["value"]
    supplier_prices: dict[str, int] = next(
        (v for n, v in tariff["vendors"].items() if n.casefold() == str(vendor).casefold()), {}
    )
    sums = []
    prices = []
    for i, line in enumerate(doc["lines"]):
        prefix = f"lines.{i}."
        for k, f in line.items():
            if f["value"] is None:
                issue(prefix + k, f"Строка {i + 1} · {LABELS[k]} · " + STATES[f["state"]])
        code, name, qty, price, amount = (
            line[k]["value"] for k in ("code", "name", "qty", "price", "amount")
        )
        expected = supplier_prices.get(code)
        prices.append(expected)
        if amount is not None:
            sums.append(amount)
        if qty is not None and qty <= 0:
            issue(prefix + "qty", "Количество должно быть положительным")
        if None not in (price, amount, qty) and qty * price != amount:
            issue(prefix + "amount", f"Строка {i + 1} · неверное произведение", amount, price * qty)
        if code and expected is None:
            issue(prefix + "price", f"{name or code} · нет согласованной цены", price)
        elif expected is not None and price is not None and price != expected:
            change = "дороже" if price > expected else "дешевле"
            issue(
                prefix + "price",
                f"{name or code} {change} прайса на {rub(abs(price - expected))}",
                price,
                expected,
            )
    calculated = sum(sums) if sums and len(sums) == len(doc["lines"]) else None
    total = doc["total"]["value"]
    if calculated is not None and total is not None and total != calculated:
        change = "больше" if total > calculated else "меньше"
        issue(
            "total", f"Итог {change} суммы строк на {rub(abs(total - calculated))}", total, calculated
        )
    return dict(issues=issues, calculated=calculated, prices=prices, tariff=tariff["version"])
