"""Page geometry is always normalized to the upright page, top left origin."""

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Literal

import pypdfium2 as pdf
from PIL import Image, ImageOps

from .config import ROOT
from .money import cents
from .schema import FieldValue, Invoice, Line, Page

Image.MAX_IMAGE_PIXELS = 16_000_000
MAX_PAGES = 6


@dataclass
class Word:
    text: str
    x: float
    y: float
    r: float
    b: float

    @property
    def mid(self):
        return (self.y + self.b) / 2


def pdf_words(page):
    text = page.get_textpage()
    n = text.count_chars()
    if n > 30000:
        raise ValueError("Слишком много текста на листе")
    w, h = page.get_size()
    words: list[Word] = []
    start = True
    for i in range(n):
        char = text.get_text_range(i, 1)
        if not char.strip():
            start = True
            continue
        x, y, r, b = text.get_charbox(i)
        x, y, r, b = x / w, 1 - b / h, r / w, 1 - y / h
        if not 0 <= x < r <= 1 or not 0 <= y < b <= 1:
            continue
        if (
            not start
            and words
            and abs(words[-1].r - x) < 0.011
            and abs(words[-1].mid - (b + y) / 2) < 0.016
        ):
            last = words[-1]
            last.text += char
            last.r = max(r, last.r)
            last.y = min(y, last.y)
            last.b = max(b, last.b)
        else:
            words.append(Word(char, x, y, r, b))
        start = False
    text.close()
    return words


def ocr(im):
    im = ImageOps.grayscale(im)
    im.thumbnail((2250, 2600))
    angles = [90, 270, 0, 180] if im.width > im.height else [0, 180, 90, 270]
    with tempfile.TemporaryDirectory() as temp:
        images = []
        for a in angles:
            name = Path(temp) / f"p{a}.png"
            im.rotate(a, expand=True).save(name, compress_level=1)
            images.append(name)
        run = subprocess.run(
            ["node", "app/ocr.cjs", temp, *images],
            cwd=ROOT,
            check=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        trials = [json.loads(line) for line in run.stdout.splitlines()]
        idx = max(
            range(len(trials)),
            key=lambda i: sum(
                bool(re.search("номер|валют|поставщи|дата|итого|сумма|цена", a[0], re.I))
                for a in trials[i]
            ),
        )
        angle = angles[idx]
        upright = im.rotate(angle, expand=True)
        w, h = upright.size
        words = [Word(t, x / w, y / h, (x + a) / w, (y + b) / h) for t, x, y, a, b in trials[idx]]
        return (
            words,
            Page(width=w, height=h, rotation=(-angle) % 360, engine="Tesseract.js · rus+eng"),
            upright,
        )


def read(path):
    with path.open("rb") as f:
        start = f.read(8)
    if start.startswith(b"%PDF-"):
        try:
            doc = pdf.PdfDocument(path)
        except pdf.PdfiumError as exc:
            raise ValueError("PDF повреждён или защищён паролем") from exc
        with doc:
            if not 1 <= len(doc) <= MAX_PAGES:
                raise ValueError("Допустимо от 1 до 6 страниц")
            for page in doc:
                w, h = page.get_size()
                if min(w, h) < 50 or max(w, h) > 2400 or w * h > 2_500_000:
                    raise ValueError("Недопустимый размер листа")
                words = pdf_words(page)
                layer = " ".join(a.text for a in words)
                if (
                    len(words) >= 8
                    and len(re.findall(r"номер|валюта|поставщик|дата|итого|цена|сумма", layer, re.I))
                    >= 2
                ):
                    yield (
                        words,
                        Page(width=round(w), height=round(h), rotation=0, engine="PDFium · текст"),
                        None,
                    )
                else:
                    yield ocr(page.render(scale=min(3, 2400 / max(w, h))).to_pil())
                page.close()
    elif start.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        try:
            with Image.open(path, formats=["PNG", "JPEG"]) as im:
                if (
                    im.width * im.height > 16_000_000
                    or max(im.size) > 8000
                    or getattr(im, "n_frames", 1) != 1
                ):
                    raise ValueError("Лимит изображения — 16 Мп, один кадр")
                im.load()
                yield ocr(ImageOps.exif_transpose(im))
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Повреждённое или слишком большое изображение") from exc
    else:
        raise ValueError("Поддерживаются только PDF, JPEG и PNG")


def grouped(words):
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda a: a.mid):
        if not rows or abs(median(t.mid for t in rows[-1]) - word.mid) > 0.013:
            rows.append([])
        rows[-1].append(word)
    return [sorted(r, key=lambda a: a.x) for r in rows]


def normalize(key, raw):
    text = " ".join(raw.split())
    if not text or len(text) > 160:
        raise ValueError
    if key in ("price", "amount", "total"):
        return cents(text)
    if key == "date":
        return datetime.strptime(text, "%d.%m.%Y").date().isoformat()
    if key == "qty":
        if not re.fullmatch(r"[1-9]\d{0,5}", text):
            raise ValueError
        return int(text)
    if key == "code":
        return text.upper().translate(str.maketrans("СМКВЕОНРТХ$", "CMKBEOHPTXS"))
    if key == "currency":
        return {"РУБ": "RUB", "₽": "RUB", "РУБ.": "RUB"}.get(text.upper(), text.upper())
    return text


def parse(pages):
    fields: dict[str, FieldValue] = {}
    lines = []
    infos = []
    warnings = []
    for pn, (words, info, image) in enumerate(pages, 1):
        infos.append(info)
        method: Literal["ocr", "text"] = "ocr" if image is not None else "text"

        def cell(key, items, state="unparsed", method=method, pn=pn, image=image):
            raw = " ".join(w.text for w in items)
            box = None
            if items:
                box = tuple(
                    round(n, 6)
                    for n in (
                        min(a.x for a in items),
                        min(a.y for a in items),
                        max(a.r for a in items),
                        max(a.b for a in items),
                    )
                )
            try:
                value = normalize(key, raw)

                state = "ok"
            except ValueError:
                value = None
                if image is not None and box and state == "unparsed":
                    tile = image.crop(
                        tuple(round(v * size) for v, size in zip(box, image.size * 2, strict=True))
                    )
                    if (
                        tile.width
                        and tile.height
                        and sum(tile.histogram()[:75]) / (tile.width * tile.height) > 0.78
                    ):
                        state = "unreadable"
            return FieldValue(
                raw=raw, value=value, method=method, page=pn, box=box, state=state, review=value is None
            )

        columns = {}
        for row in grouped(words):
            labels = [re.sub(r"[^a-zа-яё]", "", a.text.lower()) for a in row]
            if "ценa" in labels:
                labels[labels.index("ценa")] = "цена"
            if "цена" in labels and "сумма" in labels:
                mapped = {
                    "kon": "code",
                    "код": "code",
                    "наименование": "name",
                    "колво": "qty",
                    "цена": "price",
                    "сумма": "amount",
                }
                columns = {mapped[s]: a for s, a in zip(labels, row, strict=True) if s in mapped}
                if len(columns) != 5:
                    warnings.append("Проверьте структуру таблицы")
                continue
            if any(s in labels for s in ("скидка", "акциз")) or (
                "ндс" in labels and "без" not in labels
            ):
                warnings.append("Доплаты, налоги и скидки не поддерживаются")
            keys = {
                "дата": "date",
                "поставщик": "vendor",
                "номер": "number",
                "валюта": "currency",
                "итого": "total",
            }
            labels_at = [(i, keys[label]) for i, label in enumerate(labels) if label in keys]
            if labels_at:
                for j, (i, key) in enumerate(labels_at):
                    end = labels_at[j + 1][0] if j + 1 < len(labels_at) else len(row)
                    items = row[i + 1 : end]
                    state = "unparsed" if items else "missing"
                    if not items and image is not None:
                        # Look for a large opaque mark after the label before calling the slot blank.
                        start = row[i].r + 0.01
                        stop = row[end].x if end < len(row) else 0.99
                        if stop > start:
                            band = image.crop(
                                (
                                    start * image.width,
                                    (row[i].mid - 0.01) * image.height,
                                    stop * image.width,
                                    (row[i].mid + 0.01) * image.height,
                                )
                            )
                            ink = band.point(lambda p: 255 if p < 70 else 0).getbbox()
                            if ink:
                                state = (
                                    "unreadable" if ink[2] - ink[0] > 0.09 * image.width else "unparsed"
                                )
                    f = cell(key, items, state)
                    if key in fields and fields[key].value != f.value:
                        warnings.append("Различаются реквизиты на страницах")
                    fields[key] = f
                    if key == "total":
                        columns = {}
                continue
            if "продолжение" in labels:
                columns = {}
            if len(columns) == 5:
                if not any(any(c.isdigit() for c in w.text) for w in row):
                    if "продолжение" not in labels:
                        warnings.append("Не удалось разобрать строку")
                    continue
                bins: dict[str, list[Word]] = {key: [] for key in columns}
                for w in row:

                    def distance(k, w=w, columns=columns):
                        # Text columns align left, numeric columns right.
                        return (
                            abs(w.x - columns[k].x)
                            if k in ("name", "code")
                            else abs(w.r - columns[k].r)
                        )

                    col = min(columns, key=distance)
                    bins[col].append(w)
                lines.append(Line(**{key: cell(key, v) for key, v in bins.items()}))
        for k in ("number", "vendor", "date", "currency", "total"):
            if k not in fields and (k != "total" or pn == len(pages)):
                fields[k] = cell(k, [])
    return Invoice.model_validate(
        {**fields, "pages": infos, "lines": lines, "warnings": list(dict.fromkeys(warnings))}
    )


def extract(path):
    pages = list(read(path))
    invoice = parse(pages)
    # A mixed alphabet in a service name merits a second independent pass on the same ink.
    attempts = 0
    for line in invoice.lines:
        f = line.name
        if attempts >= 4 or f.method != "ocr" or not f.box or not re.search("[A-Za-z]", f.raw):
            continue
        attempts += 1
        im = pages[f.page - 1][2]
        x, y, r, b = f.box
        crop = im.crop(
            (
                int(x * im.width) - 10,
                int(y * im.height) - 10,
                int(r * im.width) + 11,
                int(b * im.height) + 11,
            )
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "word.png"
            crop.save(path)
            run = subprocess.run(
                ["node", "app/ocr.cjs", temp, "--line", path],
                cwd=ROOT,
                check=True,
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            f.second_read = " ".join(word[0] for word in json.loads(run.stdout))
            if re.fullmatch(r"[А-Яа-яЁё -]+", f.second_read) and len(f.second_read) == len(f.raw):
                f.value = f.second_read
    return invoice


if __name__ == "__main__":
    try:
        print(extract(Path(sys.argv[1])).model_dump_json())
    except ValueError as exc:
        print(json.dumps({"error": str(exc)[:180]}))
