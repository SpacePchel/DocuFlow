"""Independent failure, browser and concurrency acceptance checks."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import jsonschema
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, text

from app.config import LOCAL, ROOT, url
from fixtures.generate import make
from tests.pilot import ready, sample
from tests.support import fresh, serve
from tests.verify import send

REPORT = ROOT / "docs/resilience.json"


def record(data):
    REPORT.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(list(data)[-1], str(list(data.values())[-1])[:150], flush=True)


def post(api, did, version, action="approve", **kw):
    return api.post(f"/api/documents/{did}/action", json=dict(version=version, action=action, **kw))


def isolated_worker():
    from fastapi.testclient import TestClient

    from app.config import DB
    from app.db import engine, query
    from app.main import app
    from app.worker import claim, finish, process, run_parser

    assert DB.startswith("docuflow_fail_")
    with patch("app.main.loop", return_value=None), TestClient(app) as api:
        f = sample(2)
        did = api.post("/api/documents?training=true", files={"file": (f.name, f.read_bytes())}).json()[
            "id"
        ]
        stale = claim()

        def tiny(path):
            return run_parser(path, timeout=0.001)

        with patch("app.worker.run_parser", side_effect=tiny):
            process(stale)
            second = claim()
            assert second["attempt"] == 2
            process(second)
        r = ready(api, did)
        assert r["processing"] == "failed" and r["attempt"] == 2
        assert (
            sum(
                e["action"] == "Ошибка обработки" and "время" in e["detail"]["reason"]
                for e in r["events"]
            )
            == 2
        )
        assert post(api, did, r["version"], "retry").is_success
        subprocess.run(
            [sys.executable, "-c", "from app.worker import claim; assert claim()['attempt']==3"],
            check=True,
        )
        with engine.connect() as db:
            third = query(db, "SELECT * FROM documents WHERE id=:id", id=did).one()
        assert third["attempt"] == 3
        # A dead process cannot commit. Advance its lease on this test DB only.
        with engine.begin() as db:
            query(db, "UPDATE documents SET lease=now()-interval '1 second' WHERE id=:id", id=did)
        engine.dispose()
        resumed = claim()
        assert resumed["attempt"] == 4
        process(resumed)
        row = ready(api, did)
        assert row["processing"] == "ready" and row["total"] == 1180000
        assert any(e["action"] == "Прервана обработка" for e in row["events"])
        edit = post(
            api, did, row["version"], "edit", path="total", value="11300", reason="На оригинале 11 300"
        )
        assert edit.is_success
        assert not finish(third, raw=row["doc"])
        changed = ready(api, did)
        assert changed["total"] == 1130000
        assert post(api, did, changed["version"]).is_success
        assert not finish(stale, raw=row["doc"])
        assert ready(api, did)["decision"] == "approved"


def btn(page, title):
    return page.get_by_role("button", name=title, exact=True)


def marker(page, n):
    point = page.locator(".marker")
    expect(point).to_be_in_viewport()
    # Independent reference from layout II geometry and the printed glyph area.
    coords = point.evaluate("""marker=>{
      const c=document.querySelector('canvas'),s=c.getBoundingClientRect(),m=marker.getBoundingClientRect()
      const a=[(m.x-s.x)/s.width,(m.y-s.y)/s.height,m.width/s.width,m.height/s.height]
      const pix=c.getContext('2d').getImageData(a[0]*c.width,a[1]*c.height,a[2]*c.width,a[3]*c.height).data
      return [...a,pix.filter((v,i)=>i%4===0&&v<100).length/(pix.length/4)]
    }""")
    x, y, w, h, ink = coords
    assert (
        0.69 < x < 0.81
        and 0.87 < x + w < 0.91
        and 0.50 < y < 0.56
        and 0.012 < h < 0.045
        and 0.07 < ink < 0.7
    ), (n, coords)
    point.click()
    expect(page.locator('[data-path="total"]')).to_be_focused()
    return [round(x, 4) for x in coords]


def windows(base, api, did, report):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        a, b = [browser.new_page(viewport={"width": 1440, "height": 900}) for _ in range(2)]
        for p in (a, b):
            p.set_default_timeout(12000)
            p.goto(base + "/#" + did)
            expect(btn(p, "Подтвердить")).to_be_enabled()
        btn(a, "Подтвердить").click()
        expect(a.locator(".success")).to_contain_text("добавлен")
        with b.expect_response(lambda r: r.url.endswith("/action")) as old:
            btn(b, "Подтвердить").click()
        assert old.value.status == 409
        report["two_windows"] = [200, 409]
        record(report)

        f = sample(2)
        scan = api.post(
            "/api/documents?training=true", files={"file": (f.name, f.read_bytes())}
        ).json()["id"]
        r = ready(api, scan)
        assert (
            post(api, scan, r["version"], "edit", path="total", value="11300", reason="   ").status_code
            == 422
        )
        b.goto(base + "/#" + scan)
        btn(b, "Исправить").click()
        b.get_by_label("Значение на оригинале").fill("11 300")
        b.get_by_label("Причина").fill("Проверил лист")
        assert post(
            api, scan, r["version"], "edit", path="total", value="11300", reason="Виден итог"
        ).is_success
        btn(b, "Сохранить правку").click()
        expect(b.get_by_role("dialog").get_by_role("alert")).to_contain_text("Версия изменилась")
        expect(b.get_by_label("Причина")).to_have_value("Проверил лист")
        b.reload()
        btn(b, "Открыть черновик").click()
        expect(b.get_by_label("Причина")).to_have_value("Проверил лист")
        report["stale_draft"] = "409, restored after reload"
        record(report)
        b.close()

        a.goto(base + "/#inbox")
        damaged = LOCAL / ("error-" + uuid4().hex + ".pdf")
        damaged.write_bytes(b"%PDF-1.6\nbroken")
        with a.expect_file_chooser() as picker:
            btn(a, "Загрузить").click()
        picker.value.set_files([sample(4), damaged, sample(11)])
        a.get_by_text(damaged.name, exact=True).wait_for()
        for _ in range(100):
            batch = api.get("/api/documents").json()
            if len(batch) == 5 and all(r["processing"] in ("failed", "ready") for r in batch):
                break
            time.sleep(0.35)
        assert len(batch) == 5
        bad = next(r for r in batch if r["filename"] == damaged.name)
        assert bad["processing"] == "failed"
        a.locator('[data-id="' + bad["id"] + '"]').click()
        btn(a, "Повторить").click()
        expect(a.locator(".empty p")).to_contain_text("Попытка 2")
        report["damaged_batch"] = "1 failed, 2 ready, failed retried"
        record(report)
        for n in (4, 11):
            target = next(r for r in batch if r["filename"] == sample(n).name)
            row = ready(api, target["id"])
            assert row["processing"] == "ready" and not row["issues"]
            a.goto(base + "/#" + target["id"])
            a.locator("canvas:visible").wait_for()
            if n == 11:
                a.get_by_title("Предыдущий лист").click()
                expect(a.locator(".pages")).to_contain_text("1 / 2")
                assert row["doc"]["total"]["page"] == 2
            else:
                assert row["doc"]["pages"][0]["rotation"] == 270
            a.locator('[data-path="total"]').focus()
            a.keyboard.press("Enter")
            a.locator("canvas:visible").wait_for()
            report["D" + str(n).zfill(2) + "_marker_xywh_ink"] = marker(a, n)
            if n == 4:
                a.get_by_title("Повернуть").click()
                a.locator("canvas:visible").wait_for()
                expect(a.locator(".marker")).to_be_in_viewport()
            a.screenshot(path=LOCAL / f"geometry-{n}.png")
            record(report)
        a.context.set_offline(True)
        expect(a.get_by_role("status")).to_contain_text("Нет связи", timeout=8000)
        a.context.set_offline(False)
        expect(a.get_by_role("status")).to_have_count(0, timeout=9000)
        report["offline"] = "reconnected"
        browser.close()


def run():
    report = {"command": "python -m tests.resilience"}
    db = fresh("parallel")
    start = time.perf_counter()
    with serve(db) as (base, api):
        schema = api.get("/openapi.json").json()
        assert schema["openapi"].startswith("3.")
        assert "/api/documents/{did}/action" in schema["paths"]
        for spec in schema["components"]["schemas"].values():
            jsonschema.Draft202012Validator.check_schema(spec)
        report["openapi"] = schema["openapi"]
        with ThreadPoolExecutor(max_workers=20) as pool:
            responses = list(pool.map(lambda _: send(api, 1), range(20)))
        assert len({r["id"] for r in responses}) == 1
        assert sum(r["duplicate"] for r in responses) == 19
        did = responses[0]["id"]
        r = ready(api, did)
        assert r["attempt"] == 1 and len(list((LOCAL / db).glob("*.bin"))) == 1
        report["parallel"] = {"requests": 20, "exact": 19, "original": 1, "attempts": r["attempt"]}
        record(report)
        windows(base, api, did, report)
        with create_engine(url(db)).connect() as con:
            assert con.execute(text("SELECT count(*) FROM registry")).scalar_one() == 1
        f = LOCAL / (uuid4().hex + ".pdf")
        make(f, "pdf", 1, "Линия", "00987", "11.02.2027", [("S", 4), ("M", 2)], 1900000)
        unique = ready(
            api,
            api.post("/api/documents", files={"file": ("Я" * 125 + f.name, f.read_bytes())}).json()[
                "id"
            ],
        )
        assert not unique["issues"] and unique["number"] == "00987" and unique["total"] == 1900000
        assert unique["doc"]["lines"][0]["qty"]["value"] == 4
        report["extra"] = "00987 · 4 screens + 2 installations · 19000"
        make(f, "pdf", 1, "Линия", "041", "20.01.2027", [("M", 2)], 500000)
        alt = ready(
            api, api.post("/api/documents", files={"file": (f.name, f.read_bytes())}).json()["id"]
        )
        assert alt["other"]["id"] == did and post(api, alt["id"], alt["version"]).status_code == 409
        report["changed_lines"] = "linked to approved invoice, blocked"
        # Confirm both error paths with a real request and freshly extracted values.
        from io import BytesIO

        from reportlab.pdfgen.canvas import Canvas

        from fixtures.generate import draw

        for num, total, wrong in [("00988", 350001, False), ("00989", 350000, True)]:
            if wrong:
                from fixtures import generate

                with patch.object(generate, "amount", side_effect=["3 500,00", "3 500,01", "3 500,01"]):
                    payload = draw(1, "Линия", num, "12.02.2027", [("S", 1)], 350001)
            else:
                payload = draw(1, "Линия", num, "12.02.2027", [("S", 1)], total)
            bad = ready(api, api.post("/api/documents", files={"file": (f.name, payload)}).json()["id"])
            [issue] = bad["issues"]
            assert issue["delta"] == 1 and issue["path"] == ("lines.0.amount" if wrong else "total")
            assert post(api, bad["id"], bad["version"]).status_code == 409
        report["kopeck"] = "HTTP 409 for a one-kopeck total and a one-kopeck line error"

        def pdf_bytes(password, count):
            buf = BytesIO()
            c = Canvas(buf, encrypt=password)
            for _ in range(count):
                c.drawString(10, 20, "DEMO")
                c.showPage()
            c.save()
            return buf.getvalue()

        for content in [b"nope", pdf_bytes("temporary", 1), pdf_bytes(None, 7)]:
            failed = ready(
                api, api.post("/api/documents", files={"file": ("test.pdf", content)}).json()["id"]
            )
            assert failed["processing"] == "failed" and failed["error"]
        assert (
            api.post(
                "/api/documents", files={"file": ("huge.pdf", b"x" * (12 * 1024 * 1024 + 1))}
            ).status_code
            == 413
        )
        report["limits"] = "unsupported, password, 7 pages, 12 MiB + 1 rejected"
        record(report)
    with serve(fresh("reverse")) as (_, api):
        jpeg = send(api, 10)["id"]
        pdf = send(api, 9)["id"]
        assert send(api, 2)["id"] == pdf
        other = ready(api, pdf)
        assert other["other"]["id"] == jpeg
        assert post(api, pdf, other["version"]).status_code == 409
        report["reverse"] = "JPEG before PDF, blocked"
        record(report)
    subprocess.run(
        [sys.executable, "-m", "tests.resilience", "worker"],
        env=dict(os.environ, DF_DB=fresh("fail")),
        check=True,
    )
    report["timeout"] = (
        "2 timeouts, manual retry, expired lease, attempt 4 OK, stale completions ignored"
    )
    report["seconds"] = round(time.perf_counter() - start, 2)
    record(report)


if __name__ == "__main__":
    if "worker" in sys.argv:
        isolated_worker()
    else:
        run()
