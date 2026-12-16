"""Adapters only receive the approved fields. Never include a key or a response body in errors."""

import json
import re
from collections import Counter
from datetime import date
from hashlib import sha256
from urllib.parse import urlsplit

import httpx
import win32crypt
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials

from .rules import natural_key

TITLES = {
    "Реестр": ["ID счёта", "Поставщик", "Номер", "Дата", "Итого, ₽", "Валюта", "Прайс"],
    "Позиции": ["ID счёта", "Код", "Наименование", "Кол-во", "Цена, ₽", "Сумма, ₽"],
}


class Problem(Exception):
    """Safe message. Never retry a conflict automatically."""


class Temporary(Problem):
    pass


def seal(config):
    return win32crypt.CryptProtectData(json.dumps(config).encode(), None, None, None, None, 1)


def unseal(data):
    return json.loads(win32crypt.CryptUnprotectData(bytes(data), None, None, None, 1)[1])


def payload(row):
    d = row["snapshot"]

    def value(key):
        return d[key]["value"]

    return {
        "schema": "docuflow.invoice.v1",
        "id": str(row["id"]),
        "key": sha256(natural_key(d).encode()).hexdigest(),
        "supplier": value("vendor"),
        "number": value("number"),
        "date": value("date"),
        "currency": value("currency"),
        "total_kopecks": value("total"),
        "tariff": row["tariff"],
        "lines": [
            {
                dst: line[src]["value"]
                for src, dst in (
                    ("code", "code"),
                    ("name", "name"),
                    ("qty", "quantity"),
                    ("price", "price_kopecks"),
                    ("amount", "amount_kopecks"),
                )
            }
            for line in d["lines"]
        ],
    }


def configuration(kind, location, username, password, key):
    location = location.strip().rstrip("/")
    if kind == "sheets":
        match = re.fullmatch(
            r"(?:https://docs\.google\.com/spreadsheets/d/)?([-\w]{20,128})(?:/edit[?#]?.*)?",
            location,
            re.ASCII,
        )
        if not match:
            raise Problem("Укажите ссылку на Google Таблицу или её ID")
        try:
            info = json.loads(key)
            if info.get("type") != "service_account" or not info["client_email"].endswith(
                ".gserviceaccount.com"
            ):
                raise ValueError
            # Rebuild from a minimal allowlist. The file cannot redirect the token exchange.
            info = {k: info[k] for k in ("client_email", "private_key", "private_key_id")}
            info["token_uri"] = "https://oauth2.googleapis.com/token"
        except Exception as exc:
            raise Problem("Нужен JSON-ключ сервисного аккаунта Google") from exc
        return {"id": match[1], "info": info}
    try:
        parts = urlsplit(location)
        if (
            not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
            or "\\" in location
            or any(c.isspace() for c in location)
            or not (
                parts.scheme == "https" or (parts.scheme == "http" and parts.hostname == "127.0.0.1")
            )
            or not username
            or not password
            or ":" in username
        ):
            raise ValueError
    except ValueError as exc:
        raise Problem(
            "Нужны HTTPS-адрес сервиса 1С, логин и пароль. HTTP разрешён только на 127.0.0.1."
        ) from exc
    return {"url": location, "username": username, "password": password}


def call(client, path="", *, method="GET", **kwargs):
    try:
        with client.stream(method, path, **kwargs) as result:
            status = result.status_code
            if status in {408, 425, 429} or status >= 500:
                raise Temporary(f"Сервис временно недоступен · HTTP {status}")
            if status in {401, 403}:
                raise Problem("Нет доступа. Проверьте права и ключ подключения.")
            if status == 409:
                raise Problem("Конфликт данных. Сверьте счёт с получателем.")
            if not 200 <= status < 300:
                raise Problem(f"Проверьте адрес и формат обмена · HTTP {status}")
            body = bytearray()
            for chunk in result.iter_bytes():
                body.extend(chunk)
                if len(body) > 12_000_000:
                    raise Problem("Ответ превышает 12 МБ. Разделите реестр.")
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError
            return data
    except httpx.TransportError as exc:
        raise Temporary("Нет ответа от сервиса. Проверьте соединение.") from exc
    except ValueError as exc:
        raise Problem("Сервис не вернул ожидаемый JSON") from exc


def google_token(info):
    try:
        creds = Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        request = Request()
        with request.session:
            request.session.trust_env = False
            creds.refresh(
                lambda **kwargs: request(**{**kwargs, "timeout": 10, "allow_redirects": False})
            )
        return creds.token
    except Exception as exc:
        if getattr(exc, "retryable", False):
            raise Temporary("Сервис авторизации Google временно недоступен") from exc
        raise Problem(
            "Google не принял ключ. Проверьте время Windows, сеть и JSON сервисного аккаунта."
        ) from exc


def sheet_rows(inv):
    uid = inv["id"]
    serial = (date.fromisoformat(inv["date"]) - date(1899, 12, 30)).days
    return [
        [
            [
                uid,
                inv["supplier"],
                inv["number"],
                serial,
                inv["total_kopecks"] / 100,
                "RUB",
                inv["tariff"],
            ]
        ],
        [
            [
                uid,
                item["code"],
                item["name"],
                item["quantity"],
                item["price_kopecks"] / 100,
                item["amount_kopecks"] / 100,
            ]
            for item in inv["lines"]
        ],
    ]


def cell(value, title, col):
    fmt = None
    if title == "Реестр" and col == 3:
        fmt = {"type": "DATE", "pattern": "dd.mm.yyyy"}
    elif col == 4 or title == "Позиции" and col == 5:
        fmt = {"type": "NUMBER", "pattern": "#,##0.00"}
    return {
        "userEnteredValue": {"stringValue" if isinstance(value, str) else "numberValue": value},
        "userEnteredFormat": {"numberFormat": fmt} if fmt else {},
    }


def sheets(client, mode, inv):
    if mode == "prices":
        return call(client, "values/Прайс!A:D", params={"valueRenderOption": "FORMULA"}).get(
            "values", []
        )
    info = call(client, params={"fields": "properties(title),sheets(properties(sheetId,title))"})
    ids = {s["properties"]["title"]: s["properties"]["sheetId"] for s in info["sheets"]}
    if not ids.keys() >= set(TITLES):
        raise Problem("Нужны листы «Реестр» и «Позиции» из шаблона DocuFlow")
    ranges = ["Реестр!A:G", "Позиции!A:F"] if mode == "send" else ["Реестр!A1:G1", "Позиции!A1:F1"]
    values = call(client, "values:batchGet", params={"ranges": ranges, "valueRenderOption": "FORMULA"})[
        "valueRanges"
    ]
    tables = [part.get("values", []) for part in values]
    if [v[0] if v else [] for v in tables] != list(TITLES.values()):
        raise Problem("Заголовки реестра отличаются от шаблона. Проверьте обе вкладки.")
    if mode == "check":
        return info["properties"]["title"][:90]
    expected = sheet_rows(inv)

    def norm(row):
        return ["".join(str(v).split()).casefold().replace("ё", "е") for v in row[1:4]]

    if any(
        len(r) >= 4 and r[0] != inv["id"] and norm(r) == norm(expected[0][0]) for r in tables[0][1:]
    ):
        raise Problem("В таблице есть счёт с теми же реквизитами и другим ID")
    found = [[r for r in part[1:] if r and r[0] == inv["id"]] for part in tables]
    if any(found):
        if all(
            Counter(map(tuple, a)) == Counter(map(tuple, b))
            for a, b in zip(found, expected, strict=True)
        ):
            return
        raise Problem("Строки по ID отличаются. Проверьте оба листа, перезапись отключена.")
    # A unique named range makes the two appends and the deduplication marker atomic,
    # even if a timed-out request and its retry arrive in reverse order.
    requests: list[dict] = [
        {
            "addNamedRange": {
                "namedRange": {
                    "name": "DF_" + inv["key"],
                    "range": {
                        "sheetId": ids["Реестр"],
                        "startRowIndex": 0,
                        "endRowIndex": 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": 1,
                    },
                }
            }
        }
    ]
    for title, rows in zip(TITLES, expected, strict=True):
        requests.append(
            {
                "appendCells": {
                    "sheetId": ids[title],
                    "rows": [{"values": [cell(v, title, i) for i, v in enumerate(r)]} for r in rows],
                    "fields": "userEnteredValue,userEnteredFormat.numberFormat",
                }
            }
        )
    call(client, ":batchUpdate", method="POST", json={"requests": requests})


def exchange(kind, config, mode, invoice=None, transport=None):
    options: dict = {"timeout": 15, "trust_env": False, "transport": transport}
    if kind == "sheets":
        base = "https://sheets.googleapis.com/v4/spreadsheets/" + config["id"]
        options["headers"] = {"Authorization": "Bearer " + google_token(config["info"])}
        # httpx appends a slash to base_url. Use explicit absolute request URLs.
        with httpx.Client(**options) as http:

            class Google:
                def stream(self, method, path, **kwargs):
                    return http.stream(
                        method,
                        base + ("" if not path or path.startswith(":") else "/") + path,
                        **kwargs,
                    )

            return sheets(Google(), mode, invoice)
    with httpx.Client(
        base_url=config["url"], auth=(config["username"], config["password"]), **options
    ) as client:
        if mode == "send":
            result = call(client, "invoices/" + invoice["id"], method="PUT", json=invoice)
            if result.get("id") != invoice["id"]:
                raise Problem("1С не подтвердила ID счёта. Проверьте журнал.")
            return
        if mode == "prices":
            return call(client, "prices")["rows"]
        if call(client, "health").get("schema") != "docuflow.invoice.v1":
            raise Problem("Сервис 1С не поддерживает формат DocuFlow v1")
        return urlsplit(config["url"]).hostname
