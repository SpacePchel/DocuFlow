"""Independent transcription in kopecks, never imported from app."""

SCREEN = ("S", "Экран на сутки", 1, 350000, 350000)
TWO = ("S", "Экран на сутки", 2, 350000, 700000)
SHIP = ("D", "Доставка", 1, 180000, 180000)
BUILD = ("M", "Монтаж", 1, 250000, 250000)
BASE = [TWO, SHIP, BUILD]
EXPECTED = {
    1: ("Линия", "041", "2027-01-20", 530000, [SCREEN, SHIP]),
    2: ("Линия", "042", "2027-01-21", 1130000, BASE),
    3: ("Линия", "043", "2027-01-22", 1180000, [TWO, ("D", "Доставка", 1, 230000, 230000), BUILD]),
    4: ("Линия", "044", "2027-01-23", 387650, [SCREEN, ("C", "Кабель", 3, 12550, 37650)]),
    5: ("Линия", "045", "2027-01-24", 1180000, BASE),
    6: ("Линия", None, "2027-01-25", 430000, [BUILD, SHIP]),
    7: ("Линия", "047", "2027-01-26", None, [TWO]),
    8: ("Линия", "048", None, 205100, [SHIP, ("C", "Кабель", 2, 12550, 25100)]),
    9: ("Линия", "042", "2027-01-21", 1130000, BASE),
    10: ("Линия", "042", "2027-01-21", 1130000, BASE),
    11: (
        "Смена",
        "042",
        "2027-01-21",
        1250000,
        [
            ("S", "Экран на сутки", 2, 400000, 800000),
            ("D", "Доставка", 1, 170000, 170000),
            ("M", "Монтаж", 1, 280000, 280000),
        ],
    ),
    12: (
        "Смена",
        "052",
        "2027-01-29",
        520000,
        [("S", "Экран на сутки", 1, 400000, 400000), ("L", "Светильник", 1, 120000, 120000)],
    ),
}
HEAD = ("vendor", "number", "date", "total")
COLUMNS = ("code", "name", "qty", "price", "amount")
APPROVE = (1, 2, 4, 11)
PROBLEMS = {3: "lines.1.price", 5: "total", 6: "number", 7: "total", 8: "date", 12: "lines.1.price"}


def golden(n):
    v, number, d, total, lines = EXPECTED[n]

    def make(x):
        return {"value": x, "state": "ok" if x is not None else "missing"}

    return dict(
        vendor=make(v),
        number=make(number),
        date=make(d),
        total=make(total),
        currency=make("RUB"),
        lines=[{k: make(val) for k, val in zip(COLUMNS, line, strict=True)} for line in lines],
        warnings=[],
    )
