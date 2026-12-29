"""Standalone page acceptance test, run with system Python and Chromium."""

from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1] / "output/benchmark/v3"
with sync_playwright() as pl:
    browser = pl.chromium.launch(channel="chrome", headless=True)
    for w in [1300, 390]:
        p = browser.new_page(viewport={"width": w, "height": 930})
        p.set_default_timeout(2800)
        issues = []
        p.on("pageerror", lambda e, issues=issues: issues.append(str(e)))
        p.on("requestfailed", lambda e, issues=issues: issues.append(e.url))
        p.goto((root / "index.html").as_uri())

        def validate(tag, issues=issues, p=p):
            assert not issues, issues
            assert p.evaluate(
                "document.documentElement.scrollWidth<=window.innerWidth"
            ), tag
            assert len(p.locator("#body").inner_text()) > 100

        validate("home")
        if w > 400:
            p.screenshot(path="/tmp/ms3-ui.png")
        p.select_option("#curve", "D8")
        assert "第 3 次" in p.locator("#numbers").inner_text()
        p.select_option("#metric", "certified")
        p.select_option("#split", "transfer")
        p.select_option("#level", "L3")
        p.click("#route")
        validate("steps")
        p.click("#compare")
        assert "多用 0.5" in p.locator("#body").inner_text()
        p.click("#mistake")
        assert "机会保留 0/100" in p.locator("#body").inner_text()
        p.select_option("#arm", "DROP")
        p.select_option("#case", "D2-01")
        validate("gain")
        p.click('[data-index="2"]')
        p.click('[data-case="both-10"]')
        validate("carry")
        p.click('[data-index="3"]')
        for l in ["L1", "L2", "L3"]:
            p.select_option("#v2L", l)
            validate("history")
            assert "NaN" not in p.locator("#body").inner_html()
        p.click('[data-index="4"]')
        assert p.locator(".ref").count() == 15
        p.select_option("#ref", "3")
        assert p.locator(".ref").count() == 1
        validate("ref")
        print("Pass", w, flush=True)
        p.close()
    browser.close()
