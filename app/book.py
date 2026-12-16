from datetime import date
from io import BytesIO

import xlsxwriter

from . import prices


def export(records, price_sheet=None):
    buf = BytesIO()
    book = xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    header = book.add_format(
        {"bg_color": "#20354C", "font_color": "white", "bold": True, "valign": "vcenter"}
    )
    money = book.add_format({"num_format": "#,##0.00", "font_size": 10})
    day = book.add_format({"num_format": "dd.mm.yyyy", "font_size": 10})
    text = book.add_format({"font_size": 10})
    invoices = book.add_worksheet("Реестр")
    lines = book.add_worksheet("Позиции")
    count = 0
    for i, (ident, doc, version) in enumerate(records, 1):

        def get(k, doc=doc):
            return doc[k]["value"]

        invoices.write_row(i, 0, [str(ident), get("vendor"), get("number")], text)
        invoices.write_datetime(i, 3, date.fromisoformat(get("date")), day)
        invoices.write_number(i, 4, get("total") / 100, money)
        invoices.write_row(i, 5, [get("currency"), version], text)
        for line in doc["lines"]:
            count += 1
            lines.write_row(
                count,
                0,
                [str(ident), line["code"]["value"], line["name"]["value"], line["qty"]["value"]],
                text,
            )
            for col, k in ((4, "price"), (5, "amount")):
                lines.write_number(count, col, line[k]["value"] / 100, money)
    for sheet, titles, widths, n in [
        (
            invoices,
            ["ID счёта", "Поставщик", "Номер", "Дата", "Итого, ₽", "Валюта", "Прайс"],
            [40, 24, 16, 16, 19, 14, 13],
            len(records),
        ),
        (
            lines,
            ["ID счёта", "Код", "Наименование", "Кол-во", "Цена, ₽", "Сумма, ₽"],
            [40, 12, 30, 12, 17, 19],
            count,
        ),
    ]:
        sheet.write_row(0, 0, titles, header)
        for j, width in enumerate(widths):
            sheet.set_column(j, j, width)
        sheet.set_row(0, 25)
        sheet.set_default_row(19)
        sheet.freeze_panes(1, 1)
        sheet.autofilter(0, 0, n, len(titles) - 1)
        sheet.hide_gridlines(2)
        sheet.fit_to_pages(1, 0)
        sheet.repeat_rows(0)
    if price_sheet is not None:
        prices.add_sheet(book, price_sheet)
    book.close()
    return buf.getvalue()
