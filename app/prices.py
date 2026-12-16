"""An import always produces a preview. Applying it affects new uploads only."""

import re
from io import BytesIO
from zipfile import ZipFile

import openpyxl
import xlsxwriter

from .extract import normalize
from .money import cents

HEAD = ["Поставщик", "Код", "Наименование", "Цена, ₽"]
SHEET = "Прайс"
MAX = 1000


def flat(data):
    return [
        [v, k, data["names"].get(k, k), n]
        for v, prices in data["vendors"].items()
        for k, n in prices.items()
    ]


def template(data):
    buffer = BytesIO()
    book = xlsxwriter.Workbook(
        buffer, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    add_sheet(book, data)
    book.close()
    return buffer.getvalue()


def add_sheet(book, data):
    sheet = book.add_worksheet(SHEET)
    header = book.add_format(
        {"bg_color": "#065F50", "font_color": "white", "bold": True, "valign": "vcenter"}
    )
    sheet.write_row(0, 0, HEAD, header)
    sheet.set_row(0, 26)
    sheet.freeze_panes(1, 1)
    sheet.hide_gridlines(2)
    for i, w in enumerate([32, 16, 45, 19]):
        sheet.set_column(i, i, w)
    money = book.add_format({"num_format": "#,##0.00"})
    rows = flat(data)
    for index, (vendor, code, name, value) in enumerate(rows, 1):
        sheet.write_row(index, 0, [vendor, code, name])
        sheet.write_number(index, 3, value / 100, money)
    sheet.autofilter(0, 0, len(rows), 3)


def spreadsheet(raw):
    if len(raw) > 2_000_000:
        raise ValueError("Максимальный размер прайса — 2 МБ")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            parts = archive.infolist()
            if (
                len(parts) > 150
                or sum(p.file_size for p in parts) > 10_000_000
                or any(
                    "vbaproject" in p.filename.lower() or "externallinks" in p.filename.lower()
                    for p in parts
                )
            ):
                raise ValueError
        book = openpyxl.load_workbook(BytesIO(raw), data_only=False, keep_links=False, read_only=True)
        try:
            sheet = book[SHEET]
            if (sheet.max_row or 0) > MAX + 1 or (sheet.max_column or 0) > 4:
                raise ValueError
            result = []
            for row in sheet.iter_rows(max_col=4, max_row=MAX + 2):
                if any(c.data_type in ("f", "e") for c in row):
                    raise ArithmeticError
                result.append([c.value for c in row])
            return result
        finally:
            book.close()
    except ArithmeticError as exc:
        raise ValueError("Замените формулы и ошибки ячеек в прайсе на значения") from exc
    except Exception as exc:
        raise ValueError(
            "Нужен XLSX с листом «Прайс» до 1 000 позиций и четырьмя колонками. Скачайте шаблон."
        ) from exc


def canonical(rows):
    if not rows or rows[0] != HEAD:
        raise ValueError("Заголовки должны совпадать с шаблоном «Прайс»")
    vendors: dict[str, dict[str, int]] = {}
    names: dict[str, str] = {}
    spelling: dict[str, str] = {}
    for i, row in enumerate(rows[1:], 2):
        if not any(x is not None and x != "" for x in row):
            continue
        if (
            i > MAX + 1
            or len(row) != 4
            or not all(
                isinstance(s, str) and 0 < len(s.strip()) <= 120 and not s.strip().startswith("=")
                for s in row[:3]
            )
        ):
            raise ValueError(f"Строка {i} · проверьте поставщика, код и название. Лимит 1 000 позиций.")
        vendor, code, name = [" ".join(s.split()) for s in row[:3]]
        if any("\x00" in value for value in (vendor, code, name)) or "$" in code:
            raise ValueError(f"Строка {i} · проверьте текстовые значения")
        code = normalize("code", code)
        if not re.fullmatch(r"[A-ZА-ЯЁ0-9._-]{1,32}", code):
            raise ValueError(f"Строка {i} · проверьте код позиции")
        if spelling.setdefault(vendor.casefold(), vendor) != vendor or code in vendors.setdefault(
            vendor, {}
        ):
            raise ValueError(f"Строка {i} · повтор поставщика и кода или разный регистр поставщика")
        if names.setdefault(code, name) != name:
            raise ValueError(f"Строка {i} · у одного кода разные названия")
        try:
            amount = cents(str(row[3]))
            if amount <= 0:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"Строка {i} · нужна положительная цена в рублях до копейки") from exc
        vendors[vendor][code] = amount
    if not vendors:
        raise ValueError("Нет позиций для сверки")
    return {"vendors": vendors, "names": names}


def changes(old, new):
    a, b = ({(v, c): (name, n) for v, c, name, n in flat(data)} for data in (old, new))
    return [
        {
            "vendor": v,
            "code": c,
            "name": (b.get((v, c)) or a[(v, c)])[0],
            "oldName": a.get((v, c), (None, None))[0],
            "before": a.get((v, c), (None, None))[1],
            "after": b.get((v, c), (None, None))[1],
        }
        for v, c in sorted(a.keys() | b.keys())
        if a.get((v, c)) != b.get((v, c))
    ]
