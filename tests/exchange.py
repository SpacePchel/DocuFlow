"""Roundtrip against a local, deliberately unreliable stand-in for the 1C HTTP service."""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from threading import Thread

from openpyxl import load_workbook

from tests.pilot import pilot, ready, sample
from tests.support import fresh, serve

BASE = "/api/exchange"


class Receiver(BaseHTTPRequestHandler):
    attempts = 0
    data: dict = {}

    def log_message(self, *args):
        pass

    def reply(self, code, content):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(content).encode())

    def do_GET(self):
        if self.path == "/hs/docuflow/health":
            self.reply(200, {"schema": "docuflow.invoice.v1"})
        elif self.path == "/hs/docuflow/prices":
            self.reply(
                200,
                {
                    "rows": [
                        ["Поставщик", "Код", "Наименование", "Цена, ₽"],
                        ["Линия", "D", "Доставка", 1500],
                    ]
                },
            )
        else:
            self.reply(404, {})

    def do_PUT(self):
        cls = type(self)
        cls.attempts += 1
        doc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        uid = doc["id"]
        assert self.path == "/hs/docuflow/invoices/" + uid and self.headers.get(
            "Authorization", ""
        ).startswith("Basic ")
        if cls.attempts == 1:
            return self.reply(429, {})
        assert cls.data.setdefault(uid, doc) == doc
        if cls.attempts == 2:
            self.close_connection = True
            return
        self.reply(200, {"id": uid})


def run(url, http, host):
    def get():
        res = http.get(BASE)
        res.raise_for_status()
        return res.json()

    def link(k):
        return next(v for v in get()["links"] if v["kind"] == k)

    def change(k, action):
        r = http.post(
            BASE + "/links/" + k, json={"action": action, "generation": link(k)["generation"]}
        )
        assert r.status_code == 200, r.text[:200]

    assert get()["version"] == "R1" and get()["count"] == 7
    cfg = {
        "location": "http://127.0.0.1:" + str(host.server_port) + "/hs/docuflow",
        "username": "pilot",
        "password": "unique_fake_secret",
    }
    r = http.post(BASE + "/connect/onec", data=cfg)
    assert r.is_success and cfg["password"] not in str(get()), r.text[:150]
    change("excel", "enable")
    change("onec", "enable")
    pilot(http, 1)
    f = sample(2)
    did = http.post("/api/documents", files={"file": (f.name, f.read_bytes())}).json()["id"]
    assert ready(http, did)["tariff"] == "R1"
    assert len(http.get(BASE + "/onec.json").json()["invoices"]) == 1
    book = load_workbook(BytesIO(http.get(BASE + "/prices.xlsx").content))

    def compare():
        b = BytesIO()
        book.save(b)
        return http.post(BASE + "/preview/excel", files={"file": ("test.xlsx", b.getvalue())})

    assert compare().json()["changes"] == []
    sheet = book.active
    cell = next(r[3] for r in list(sheet.rows)[1:] if r[0].value == "Линия" and r[1].value == "D")
    cell.value = "=1+1"
    assert compare().status_code == 422
    cell.value = 1800.01
    a, b = compare().json(), compare().json()
    assert len(a["changes"]) == 1 and a["changes"][0]["after"] == 180001

    def apply(t):
        return http.post(BASE + "/apply/" + t["token"])

    assert (
        apply(a).json()["version"] == "R2"
        and apply(b).status_code == 409
        and apply(a).status_code == 409
    )
    assert ready(http, did)["tariff"] == "R1" and not ready(http, did)["issues"]
    f = sample(4)
    other = http.post("/api/documents", files={"file": (f.name, f.read_bytes())}).json()["id"]
    assert ready(http, other)["tariff"] == "R2"
    diff = http.post(BASE + "/preview/onec", data={"generation": link("onec")["generation"]}).json()
    assert sum(r["after"] is None for r in diff["changes"]) == 6
    change("onec", "send")
    change("excel", "send")
    for _ in range(120):
        if all(x["done"] == 1 for x in get()["links"]):
            break
        time.sleep(0.25)
    state = get()
    assert (
        state["approved"] == 1
        and len(state["jobs"]) == 2
        and all(j["state"] == "done" for j in state["jobs"])
    ), state
    assert Receiver.attempts == 3 and len(Receiver.data) == 1
    item = next(iter(Receiver.data.values()))
    assert item["number"] == "041" and item["total_kopecks"] == 530000 == sum(
        x["amount_kopecks"] for x in item["lines"]
    )
    assert http.get(BASE + "/onec.json").json()["invoices"] == [item]
    book = load_workbook(BytesIO(http.get(BASE + "/book.xlsx").content))
    assert book.worksheets[0]["C2"].value == "041" and book.worksheets[1].max_row == 3
    change("onec", "send")
    assert link("onec")["pending"] == 0 and Receiver.attempts == 3
    old = link("onec")["generation"]
    change("onec", "disconnect")
    assert (
        http.post(BASE + "/links/onec", json={"generation": old, "action": "send"}).status_code == 409
    )
    print("Excel / HTTP 1C stand-in: 429 + lost response, 3 requests, 1 row. R1 -> R2 OK", flush=True)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as host:
        Thread(target=host.serve_forever, daemon=True).start()
        try:
            with serve(fresh("exchange")) as args:
                run(*args, host)
        finally:
            host.shutdown()
