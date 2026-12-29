"""Smoke tests for interactive data views. Uses system Chrome with Playwright."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def check(browser, width):
    root = Path(__file__).resolve().parents[1] / "output/benchmark/v4"
    p = browser.new_page(viewport={"width": width, "height": 940})
    p.set_default_timeout(3000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("requestfailed", lambda e: errors.append(e.url))

    def verify(name):
        assert not errors, errors
        assert p.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), (
            name
        )
        text = p.locator("#page").inner_text()
        assert len(text) > 120 and "undefined" not in text and "NaN" not in text, (
            name,
            text[:240],
        )
        if width > 500:
            p.screenshot(path="/tmp/ms4-" + name + ".png")

    def tab(i):
        p.locator(f'[data-tab="{i}"]').click()

    p.goto((root / "index.html").as_uri())
    verify("home")
    p.select_option("#split", "shift")
    p.select_option("#compare", "B-left")
    p.click("#inspect")
    verify("steps")
    p.click("#check")
    assert "通过" in p.locator(".tiles").inner_text()
    p.click("#base")
    p.select_option("#variant", "A-guided")
    tab(2)
    p.click('[data-read="UX"]')
    p.click('[data-read="VY"]')
    assert "2 / 6" in p.locator("#page").inner_text()
    verify("match")
    p.click('[data-answer="U"]')
    p.select_option("#subset", "matched")
    p.click("#another")
    assert "0 / 6" in p.locator("#page").inner_text()
    tab(3)
    verify("tempo")
    assert "松开" in p.locator("#feedback").inner_text()
    p.select_option("#sensor", "stream40")
    p.select_option("#fault", "late_return")
    p.select_option("#object", "D7-04")
    p.locator("#cursor").press("Home")
    assert "0 ms" in p.locator("#feedback").inner_text()
    tab(4)
    p.select_option("#field", "strict")
    verify("need")
    tab(0)
    p.click("#damage")
    assert "未通过" in p.locator(".tiles").inner_text()
    print("Passed", width)
    p.close()


if __name__ == "__main__":
    with sync_playwright() as pl:
        b = pl.chromium.launch(channel="chrome", headless=True)
        for width in (1320, 390):
            check(b, width)
        b.close()
