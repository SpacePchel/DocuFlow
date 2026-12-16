"""Independent browser pilot and one-invoice demonstration."""

import json
import os
import sys
from time import perf_counter

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from app.config import LOCAL, ROOT
from tests.pilot import sample
from tests.support import fresh, serve

REASON = "На скане цифра 3, распознана как 8"
MEDIA = ROOT / "docs/media"
VIDEO = "--record" in sys.argv
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(LOCAL / "browsers")


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def pause(page, seconds):
    page.wait_for_timeout(int(seconds * 1000) if VIDEO else 80)


def upload(page, n, demo=False):
    before = page.url
    if demo:
        button(page, "Учебный пример · ошибка OCR").click()
    elif n != 9:
        with page.expect_file_chooser() as wait:
            button(page, "Загрузить").click()
        wait.value.set_files(sample(n))
    if demo:
        page.locator("input[type=file]").set_input_files(sample(n))
    if n == 9:
        with page.expect_file_chooser() as wait:
            button(page, "Загрузить").click()
        wait.value.set_files(
            {"name": "повтор.pdf", "mimeType": "application/pdf", "buffer": sample(2).read_bytes()}
        )
    page.wait_for_function("prior=>location.href!==prior", arg=before)
    page.locator("canvas:visible").wait_for(timeout=90000)
    page.evaluate("document.fonts.ready")
    return page.url.split("#")[-1]


def download(page, dest, number, total, count):
    button(page, "Реестр").click()
    with page.expect_download() as xl:
        page.get_by_role("link", name="Скачать Excel · 1").click()
    xl.value.save_as(dest)
    book = load_workbook(dest)
    a, b = book.worksheets
    assert a.max_row == 2 and b.max_row == count + 1
    assert a["C2"].value == number and a["D2"].is_date and a["E2"].value == total
    assert sum(r[5].value for r in list(b.rows)[1:]) == total
    assert all(r[0].value == a["A2"].value for r in list(b.rows)[1:])
    book.close()


def shot(page, name):
    page.screenshot(path=MEDIA / (name + ".png"))


def run():
    MEDIA.mkdir(exist_ok=True, parents=True)
    started = perf_counter()
    report = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        report["chrome"] = browser.version

        def desktop(**kwargs):
            p = browser.new_page(viewport={"width": 1440, "height": 900}, **kwargs)
            p.set_default_timeout(12000)
            p.on("pageerror", lambda e: print("Browser error", str(e)[:150]))
            return p

        if "--only-story" not in sys.argv:
            with serve(fresh("d01")) as (base, http):
                p = desktop()
                p.goto(base)
                expect(p.get_by_text("Загрузите первый счёт")).to_be_visible()
                upload(p, 1)
                button(p, "Подтвердить").click()
                expect(p.get_by_text("Счёт добавлен в реестр", exact=False)).to_be_visible()
                download(p, LOCAL / "D01.xlsx", "041", 5300, 2)
                report["D01"] = "041, 5300, 2 lines"
                p.close()
                print(report, flush=True)
        name = fresh("story")
        with serve(name) as (base, http):
            p = desktop()
            p.goto(base)
            did = upload(p, 2, True)
            path = "/api/documents/" + did
            raw = http.get(path + "/raw").json()
            assert raw["total"]["value"] == 1130000 and raw["total"]["method"] == "ocr"
            expected = http.get(path).json()
            assert expected["total"] == 1180000 and expected["issues"][0]["delta"] == 50000
            denied = http.post(
                path + "/action", json={"version": expected["version"], "action": "approve"}
            )
            assert denied.status_code == 409
            report["D02"] = {"id": did, "raw": 1130000, "candidate": 1180000, "blocked": 409}
            assert p.locator(".reviewScroll").evaluate("e=>e.scrollHeight-e.clientHeight") <= 2
            shot(p, "review")
            p.set_viewport_size({"width": 390, "height": 844})
            assert p.evaluate("document.documentElement.scrollWidth") == 390
            shot(p, "mobile")
            p.get_by_test_id("actual").click()
            expect(p.locator(".marker")).to_be_in_viewport()
            p.locator(".marker").click()
            expect(p.locator('[data-path="total"]')).to_be_focused()
            p.close()
            args = (
                {
                    "record_video_dir": str(LOCAL / "video"),
                    "record_video_size": {"width": 1440, "height": 900},
                }
                if VIDEO
                else {}
            )
            p = desktop(**args)
            p.goto(base + "/#" + did)
            p.locator("canvas:visible").wait_for()
            p.evaluate("document.fonts.ready")
            begin = perf_counter()
            pause(p, 4)
            p.get_by_test_id("actual").click()
            expect(p.get_by_title("Сбросить масштаб")).to_have_text("155%")
            expect(p.locator(".marker")).to_be_in_viewport()
            pause(p, 3)
            p.locator(".marker").click()
            expect(p.locator('[data-path="total"]')).to_be_focused()
            button(p, "Исправить").click()
            p.get_by_label("Значение на оригинале").fill("11 300")
            expect(button(p, "Сохранить правку")).to_be_disabled()
            pause(p, 1)
            p.get_by_label("Причина").press_sequentially(REASON, delay=65 if VIDEO else 0)
            pause(p, 1)
            button(p, "Сохранить правку").click()
            expect(button(p, "Подтвердить")).to_be_enabled()
            pause(p, 2)
            button(p, "Подтвердить").click()
            expect(p.locator(".success")).to_contain_text("Счёт добавлен в реестр")
            pause(p, 1.3)
            p.get_by_title("История").click()
            expect(p.get_by_role("dialog").get_by_text(REASON, exact=True)).to_be_visible()
            pause(p, 2.2)
            button(p, "Закрыть").click()
            p.get_by_title("Сбросить масштаб").click()
            second = upload(p, 3)
            expect(p.locator(".problemTitle")).to_contain_text("Доставка дороже прайса на 500")
            assert second != did
            expect(p.locator(".marker")).to_have_attribute("aria-label", "На листе · Цена")
            shot(p, "delivery")
            pause(p, 4)
            p.get_by_test_id("actual").click()
            pause(p, 2.3)
            button(p, "Запросить уточнение").click()
            draft = p.get_by_label("Текст запроса").input_value()
            assert "043" in draft and "500" in draft
            pause(p, 3.8)
            button(p, "Сохранить решение").click()
            expect(p.locator(".badge")).to_have_text("На уточнении")
            pause(p, 1.6)
            button(p, "Входящие").click()
            p.locator(".entry[data-id]").first.wait_for()
            pause(p, 1.5)
            assert upload(p, 9) == did
            expect(p.locator(".notice")).to_contain_text("Точный повтор")
            pause(p, 2.5)
            p.get_by_title("Скрыть").click()
            download(p, MEDIA / "DocuFlow.xlsx", "042", 11300, 3)
            shot(p, "registry")
            pause(p, 2.5)
            duration = perf_counter() - begin
            video = p.video
            p.close()
            if video:
                video.save_as(LOCAL / "story.webm")
                print("Recorded", duration, flush=True)
            report["D03"] = {
                "decision": http.get("/api/documents/" + second).json()["decision"],
                "reason": draft,
            }
            assert report["D03"]["decision"] == "clarify"
        with serve(name) as (base, http):
            r = http.get(path).json()
            assert len(http.get("/api/documents").json()) == 2
            assert http.get(path + "/source").content == sample(2).read_bytes()
            assert r["decision"] == "approved" and r["total"] == 1130000
            assert http.get(path + "/raw").json() == raw
            assert any(
                e["detail"].get("reason") == REASON
                and e["detail"]["old"] == 1180000
                and e["detail"]["new"] == 1130000
                for e in r["events"]
            )
            assert any("Точный повтор" in e["action"] for e in r["events"])
            report.update(restart=True, exact_duplicate=True, registry=1, lines=3, total=1130000)
        browser.close()
    report["seconds"] = round(perf_counter() - started, 2)
    (ROOT / "docs/story.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("Story OK", report["seconds"])


if __name__ == "__main__":
    run()
