import sys

from playwright.sync_api import sync_playwright

from tests.pilot import sample


def screenshot(port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: print("ERROR", str(e)[:160]))
        page.on(
            "console", lambda msg: print(msg.text[:110]) if msg.type in ("error", "warning") else None
        )
        page.goto(f"http://127.0.0.1:{port}")
        page.get_by_text("Учебный пример · ошибка OCR", exact=True).click()
        page.locator("input[type=file]").set_input_files(sample(2))
        page.locator("canvas:visible").wait_for(timeout=90000)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=".local/desktop.png")
        print(
            page.locator(".marker").bounding_box(),
            page.locator(".reviewScroll").evaluate("e=>e.scrollHeight-e.clientHeight"),
        )
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=".local/mobile.png")
        page.get_by_test_id("actual").click()
        page.locator(".marker:visible").wait_for()
        page.screenshot(path=".local/zoom.png")
        browser.close()


if __name__ == "__main__":
    screenshot(int(sys.argv[1]))
