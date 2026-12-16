from io import BytesIO

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

from app.config import LOCAL, ROOT
from tests.pilot import pilot
from tests.support import fresh, serve


def check(page, base):
    page.goto(base)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    button("Обмен").click()
    button("Вставить прайс").click()
    page.locator("textarea").fill(
        "Поставщик\tКод\tНаименование\tЦена, ₽\nСмена\tS\tЭкран на сутки\t4 000,00"
    )
    button("Сравнить цены").click()
    page.get_by_text("Удаление", exact=True).first.wait_for()
    button("Отмена").click()
    button("Собрать · 1").click()
    wait = page.get_by_role("link", name="Книга", exact=True)
    wait.wait_for(timeout=12000)
    with page.expect_download() as book:
        wait.click()
    assert load_workbook(BytesIO(book.value.path().read_bytes())).worksheets[0]["C2"].value == "041"
    page.evaluate("document.fonts.ready")
    page.screenshot(path=ROOT / "docs/media/exchange.png")
    with page.expect_download() as downloaded:
        page.get_by_role("link", name="Скачать прайс").click()
    x = load_workbook(BytesIO(downloaded.value.path().read_bytes()))
    x.active["D2"] = 99.01
    x.active.delete_rows(3)
    path = LOCAL / "price-test.xlsx"
    x.save(path)
    page.locator(".exchange input[type=file]").set_input_files(path)
    page.get_by_text("Удаление", exact=True).wait_for()
    page.screenshot(path=LOCAL / "exchange-preview.png")
    button("Применить прайс").click()
    expect(page.get_by_role("heading", name="Прайс R2")).to_be_visible()
    for w in [1024, 760, 390, 320]:
        page.set_viewport_size({"width": w, "height": 844})
        assert page.evaluate(
            "()=>[document.documentElement,document.querySelector('.queue'),document.querySelector('header')].every(e=>e.scrollWidth<=e.clientWidth+1)"
        ), w
        if w == 390:
            page.screenshot(path=LOCAL / "exchange-mobile.png")
            button("Подключить").first.click()
            page.get_by_text("Ключ сервисного аккаунта Google").wait_for()
            page.screenshot(path=LOCAL / "exchange-connect.png")
            page.keyboard.press("Escape")
    switch = page.get_by_role("switch")
    switch.click()
    button("Включить").click()
    expect(switch).to_be_checked()
    switch.click()
    expect(switch).not_to_be_checked()
    print("Exchange page: 1440,1024,760,390,320, Excel, price update, auto toggle OK", flush=True)


if __name__ == "__main__":
    with serve(fresh("exchangeui")) as (base, http), sync_playwright() as pw:
        pilot(http, 1)
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(6500)
        check(page, base)
        browser.close()
