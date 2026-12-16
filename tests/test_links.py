import json
from uuid import uuid4

import httpx
import pytest

from app import connectors as c
from app import prices
from app.rules import PRICE


def test_prices():
    rows = prices.spreadsheet(prices.template(PRICE))
    assert prices.changes(PRICE, prices.canonical(rows)) == []
    assert prices.canonical([prices.HEAD, ["Линия", "С", "Кабель", 125.5]])["vendors"]["Линия"] == {
        "C": 12550
    }
    for bad in [
        rows + [rows[1]],
        rows + [["A", "0", "Лампа", "1.111"]],
        rows + [["A", 10, "Лампа", 1]],
        rows + [["A", "0", "Лампа", "=12"]],
    ]:
        with pytest.raises(ValueError):
            prices.canonical(bad)


def test_credentials():
    for url in ["http://example.test/hs/", "https://fake@example.test", "https://example.test?x=1"]:
        with pytest.raises(c.Problem):
            c.configuration("onec", url, "pilot", "demo", None)
    info = {
        "private_key": "test-key",
        "private_key_id": "test-id",
        "type": "service_account",
        "client_email": "abc@project.iam.gserviceaccount.com",
        "token_uri": "https://untrusted.invalid",
    }
    cfg = c.configuration(
        "sheets",
        "https://docs.google.com/spreadsheets/d/" + "z" * 31 + "/edit?gid=42",
        "",
        "",
        json.dumps(info),
    )
    assert cfg["info"]["token_uri"] == "https://oauth2.googleapis.com/token"
    assert c.unseal(c.seal(cfg)) == cfg


def test_google_retry(monkeypatch):
    cfg = {"id": "y" * 30, "info": {}}
    monkeypatch.setattr(c, "google_token", lambda info: "local")
    uid = str(uuid4())
    inv = {
        "id": uid,
        "key": "3" * 64,
        "number": "042",
        "supplier": "Линия",
        "date": "2027-01-21",
        "total_kopecks": 12550,
        "tariff": "R1",
        "lines": [
            {
                "code": "C",
                "name": "=текст",
                "quantity": 1,
                "price_kopecks": 12550,
                "amount_kopecks": 12550,
            }
        ],
    }
    tables = [[headers] for headers in c.TITLES.values()]
    batches = []

    def respond(request):
        assert (
            request.headers["authorization"] == "Bearer local"
            and request.url.host == "sheets.googleapis.com"
        )
        path = request.url.path.removeprefix("/v4/spreadsheets/" + cfg["id"])

        def ok(data):
            return httpx.Response(200, json=data)

        if path == "":
            return ok(
                {
                    "sheets": [
                        {"properties": {"title": t, "sheetId": n}} for n, t in enumerate(c.TITLES)
                    ],
                    "properties": {"title": "Пилот"},
                }
            )
        if path == "/values:batchGet":
            assert request.url.params["valueRenderOption"] == "FORMULA"
            return ok({"valueRanges": [{"values": t} for t in tables]})
        if path == "/values/Прайс!A:D":
            return ok({"values": [prices.HEAD, ["Линия", "C", "Кабель", 125.5]]})
        assert path == ":batchUpdate" and request.method == "POST"
        requests = json.loads(request.content)["requests"]
        batches.append(requests)
        assert (
            len(requests) == 3
            and requests[0]["addNamedRange"]["namedRange"]["name"] == "DF_" + inv["key"]
        )
        for req in requests[1:]:
            append = req["appendCells"]
            for row in append["rows"]:
                vals = [v["userEnteredValue"] for v in row["values"]]
                assert all("formulaValue" not in v for v in vals)
                tables[append["sheetId"]].append([next(iter(v.values())) for v in vals])
        raise httpx.ReadTimeout("lost response")

    def run(mode="send"):
        return c.exchange("sheets", cfg, mode, inv, transport=httpx.MockTransport(respond))

    assert run("check") == "Пилот"
    assert prices.canonical(run("prices"))["vendors"]["Линия"]["C"] == 12550
    with pytest.raises(c.Temporary):
        run()
    run()
    assert (
        len(batches) == 1 and tables[0][1][2:5] == ["042", 46408, 125.5] and tables[1][1][2] == "=текст"
    )
    tables[1][1][5] = 1
    with pytest.raises(c.Problem, match="отличаются"):
        run()
    tables[0][1][0] = str(uuid4())
    with pytest.raises(c.Problem, match="другим ID"):
        run()
    assert len(batches) == 1


def test_onec_missing_ack():
    cfg = {"url": "https://example.test/base", "username": "pilot", "password": "demo"}
    with pytest.raises(c.Problem, match="подтвердила"):
        c.exchange(
            "onec",
            cfg,
            "send",
            {"id": "123"},
            httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "789"})),
        )
