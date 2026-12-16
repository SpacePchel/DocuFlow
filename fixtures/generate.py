"""Synthetic originals. Independent from application imports."""

import os
import random
import shutil
import sys
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdf
from PIL import Image, ImageOps
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

OUT = Path(__file__).parent / "examples"
FONTS = Path(os.environ["WINDIR"]) / "Fonts"
pdfmetrics.registerFont(TTFont("Body", str(FONTS / "arial.ttf")))
pdfmetrics.registerFont(TTFont("Strong", str(FONTS / "arialbd.ttf")))
W, H = 600, 760
NAMES = dict(S="Экран на сутки", D="Доставка", M="Монтаж", C="Кабель", L="Светильник")
P = {
    "Линия": dict(S=350000, D=180000, M=250000, C=12550),
    "Смена": dict(S=400000, D=170000, M=280000, L=120000),
}
MAIN = [("S", 2), ("D", 1), ("M", 1)]
# format, layout, vendor, number, date, lines, printed total
INPUTS = [
    ("pdf", 1, "Линия", "041", "20.01.2027", [("S", 1), ("D", 1)], 530000),
    ("scan", 1, "Линия", "042", "21.01.2027", MAIN, 1130000),
    ("pdf", 1, "Линия", "043", "22.01.2027", [("S", 2), ("D", 1, 230000), ("M", 1)], 1180000),
    ("rotate", 2, "Линия", "044", "23.01.2027", [("S", 1), ("C", 3)], 387650),
    ("pdf", 2, "Линия", "045", "24.01.2027", MAIN, 1180000),
    ("png", 1, "Линия", "", "25.01.2027", [("M", 1), ("D", 1)], 430000),
    ("scan", 2, "Линия", "047", "26.01.2027", [("S", 2)], None),
    ("jpg", 2, "Линия", "048", "", [("D", 1), ("C", 2)], 205100),
    ("copy",),
    ("jpg", 1, "Линия", "042", "21.01.2027", MAIN, 1130000),
    ("pdf", 2, "Смена", "042", "21.01.2027", MAIN, 1250000),
    ("scan", 2, "Смена", "052", "29.01.2027", [("S", 1), ("L", 1)], 520000),
]


def amount(n):
    return f"{n // 100:,}".replace(",", " ") + f",{n % 100:02d}"


def draw(layout, vendor, number, date, lines, total, split=False):
    data = BytesIO()
    c = Canvas(data, pagesize=(W, H), invariant=1)
    ink, gray = "#171b24", "#555b63"

    def text(x, y, s, size=14, strong=False, right=False, color=ink):
        c.setFont("Strong" if strong else "Body", size)
        c.setFillColor(HexColor(color))
        (c.drawRightString if right else c.drawString)(x, H - y, str(s))

    def rect(x, y, w, h, color):
        c.setFillColor(HexColor(color))
        c.rect(x, H - y - h, w, h, fill=True, stroke=False)

    def rule(y, h=0.8, color="#b8bec5"):
        rect(40, y, 520, h, color)

    groups = [lines[:1], lines[1:]] if split else [lines]
    for page, rows in enumerate(groups, 1):
        for i in range(3):
            rect(40 + i * 8, 34 + (2 - i) * 6, 5, 11 + 6 * i, ink)
        text(72, 56, vendor.upper(), 18, True)
        text(560, 54, "ДЕМО", 12, True, True, gray)
        rule(76, 1.3, ink)
        text(40, 120, "Счёт на оплату", 26, True)
        text(405, 119, "Номер", 14, color=gray)
        text(560, 120, number, 20, True, True)
        fields = [("Поставщик", vendor), ("Дата", date), ("Валюта", "RUB")]
        if layout == 2:
            fields = fields[1:] + fields[:1]
        for (x, y), (label, value) in zip([(40, 161), (40, 191), (370, 191)], fields, strict=True):
            text(x, y, label, 13, color=gray)
            if value:
                text(x + 112, y, value, 15, True)
            else:
                rect(x + 105, y - 16, 108, 20, ink)
        rule(223, 1, ink)
        rect(40, 224, 520, 34, "#eff1f3")
        heads = ["Код", "Наименование", "Кол-во", "Цена", "Сумма"]
        order = [0, 1, 2, 3, 4] if layout == 1 else [0, 1, 3, 2, 4]
        xs = [50, 109, 325, 430, 550] if layout == 1 else [50, 109, 340, 425, 550]
        for i, col in enumerate(order):
            text(xs[i], 246, heads[col], 12, True, i >= 2)
        for j, (code, qty, *alt) in enumerate(rows):
            unit = alt[0] if alt else P[vendor][code]
            values = [code, NAMES[code], qty, amount(unit), amount(qty * unit)]
            for i, col in enumerate(order):
                text(xs[i], 286 + 42 * j, values[col], 14, i == 0, i >= 2)
            rule(300 + 42 * j)
        end = 258 + 42 * len(rows)
        if page == len(groups):
            rule(end, 1.2, ink)
            if layout == 1:
                text(295, end + 41, "Итого", 16, True)
                if total is not None:
                    text(550, end + 42, amount(total), 21, True, True)
            else:
                rect(40, end + 34, 520, 66, "#eff1f3")
                text(59, end + 75, "Итого", 17, True)
                if total is not None:
                    text(537, end + 76, amount(total), 21, True, True)
        else:
            text(40, end + 35, "Продолжение на следующей странице", 12, color=gray)
        text(40, 572, "Основание", 12, color=gray)
        text(152, 572, "Аренда оборудования", 13)
        text(40, 601, "Условия", 12, color=gray)
        text(152, 601, "Без НДС", 13)
        rule(692)
        text(40, 717, "Учебный документ", 11, color=gray)
        text(560, 717, f"{page} / {len(groups)}", 11, False, True, gray)
        c.showPage()
    c.save()
    return data.getvalue()


def make(path, fmt, *spec, split=False):
    data = draw(*spec, split=split)
    if fmt == "pdf":
        path.write_bytes(data)
        return
    with pdf.PdfDocument(data) as document:
        img = document[0].render(scale=2.5 if fmt == "jpg" else 3).to_pil().convert("L")
    if fmt == "scan":
        output = BytesIO()
        c = Canvas(output, pagesize=(W, H), invariant=1)
        c.drawImage(ImageReader(img), 0, 0, width=W, height=H)
        c.showPage()
        c.save()
        path.write_bytes(output.getvalue())
        with pdf.PdfDocument(output.getvalue()) as check:
            assert not check[0].get_textpage().count_chars()
    else:
        if fmt == "rotate":
            img = img.transpose(Image.Transpose.ROTATE_270)
        img.save(path, quality=88 if fmt == "jpg" else 94)


def generate(limit=12):
    OUT.mkdir(exist_ok=True)
    rng = random.Random(116)
    files = []
    sheet = Image.new("RGB", (4 * 410, ((limit + int(limit >= 11) + 3) // 4) * 368), "#dadcde")
    index = 0
    for i, source in enumerate(INPUTS[:limit], 1):
        ext = {"rotate": "jpg", "scan": "pdf", "copy": "pdf"}.get(source[0], source[0])
        path = OUT / f"{rng.getrandbits(44):011x}.{ext}"
        if source[0] == "copy":
            shutil.copyfile(files[1], path)
        else:
            make(path, *source, split=i == 11)
        files.append(path)
        if ext == "pdf":
            with pdf.PdfDocument(path.read_bytes()) as doc:
                images = [page.render(scale=1.5).to_pil().copy() for page in doc]
        else:
            images = [Image.open(path)]
        for im in images:
            if im.width > im.height:
                im = im.transpose(Image.Transpose.ROTATE_90)
            crop = im.crop((0, 0, im.width, int(im.height * 0.70)))
            sheet.paste(ImageOps.contain(crop, (404, 362)), (410 * (index % 4), 368 * (index // 4)))
            index += 1
    Path(".local").mkdir(exist_ok=True)
    sheet.save(".local/originals.png")
    (OUT.parent / "index.txt").write_text(
        "".join(f"D{i:02} {p.name}\n" for i, p in enumerate(files, 1))
    )
    return files


if __name__ == "__main__":
    generate(int(sys.argv[1]) if len(sys.argv) > 1 else 12)
