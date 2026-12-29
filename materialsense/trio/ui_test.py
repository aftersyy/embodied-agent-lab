"""Check all interactive views and export the current measured radar charts."""

import csv
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "output/benchmark/trio-full"


def run():
    data = json.loads((OUT / "comparison.json").read_text())
    families = list(data["families"])

    def rows(f):
        with (OUT / f).open(encoding="utf-8-sig") as stream:
            return list(csv.DictReader(stream))

    assert len(rows("steps.csv")) == sum(len(e["steps"]) for e in data["eps"].values())
    assert len(rows("isolation.csv")) == len(rows("attempts.csv")) == len(data["eps"])
    assert len(rows("domains.csv")) == 21 * len(families)
    assert len(rows("behavior.csv")) == len(families)
    assert len(rows("cases.csv")) == 120 * len(families)
    assert all(
        r["扣分说明"] not in ("无", "")
        for r in rows("steps.csv")
        if float(r["扣分"]) > 0
    )
    assert len(rows("ledger.csv")) == sum(
        len(s["marks"]) for e in data["eps"].values() for s in e["steps"]
    ) + 2 * len(data["units"])
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": 1460, "height": 1024}, device_scale_factor=1.5
        )
        page.set_default_timeout(5800)
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.on(
            "console",
            lambda e: errors.append(e.text[:120]) if e.type == "error" else None,
        )
        entry = (OUT / "index.html").as_uri()
        page.goto(entry)
        assert not errors, errors
        assert page.locator("#charts svg").count() == 3
        assert page.locator("#scores tbody tr").count() == len(families) * 120
        assert page.locator("#groups tbody tr").count() == len(families) * 7
        for mode in ["axes", "domains"]:
            page.select_option("#mode", mode)
            for chart in ["score", "loss"]:
                page.locator("#" + chart).click()
                assert page.locator("#charts svg polygon").count() == 3 * (
                    5 + len(families)
                )
                name = ("radar" if mode == "axes" else "tasks") + (
                    "-loss" if chart == "loss" else ""
                )
                style = page.add_style_tag(
                    content="#overview{padding:0 22px 22px}#overview .buttons{display:none}"
                )
                page.locator("#overview").screenshot(path=OUT / (name + ".png"))
                style.evaluate("el=>el.remove()")
        page.select_option("#state", "risk")
        assert page.locator("#scores tbody tr").count() == sum(
            bool(u["unsafe"]) for u in data["units"]
        )
        page.select_option("#state", "blocked")
        assert page.locator("#scores tbody tr").count() == sum(
            any(
                data["eps"][r]["answerCorrect"] and not data["eps"][r]["ok"]
                for r in u["refs"]
            )
            for u in data["units"]
        )
        page.select_option("#state", "")
        page.select_option("#dl", "D5")
        assert page.locator("#scores tbody tr").count() == 36 * len(families)
        page.goto(entry + "#astra/L3/D7-03/2/3")
        page.wait_for_function("()=>ui.astra.step===3 && ui.case==='D7-03'")
        assert "1150" in page.locator("#astra").inner_text()
        page.locator('#astra [data-i="4"]').click()
        assert "3.219" in page.locator("#astra").inner_text()
        page.wait_for_function(
            "()=>document.querySelector('#astra video').readyState>0"
        )
        for f in families:
            page.locator("#" + f + ' [data-i="0"]').click()
            assert "资源结算" in page.locator("#" + f).inner_text()
            page.locator("#" + f + ' [data-i="1"]').click()
        if data["complete"]:
            page.goto(entry + "#deepseek/L2/D7-02/1/3")
            page.wait_for_function("()=>ui.deepseek.step===3 && ui.case==='D7-02'")
            assert "继续发出运动请求不会执行" in page.locator("#deepseek").inner_text()
            assert "请求 3" in page.locator("#deepseek").inner_text()
            page.goto(entry + "#kimi/L2/D2-02/3/1")
            page.wait_for_function("()=>ui.kimi.ref==='kimi/L2/D2-02/3'")
            assert "B·节距" in page.locator("#kimi").inner_text()
            page.goto(entry + "#astra/L3/D5-10/1/1")
            page.wait_for_function("()=>ui.case==='D5-10' && ui.kimi.step===1")
            assert "1.248" in page.locator("#kimi").inner_text()
            assert "1.437" in page.locator("#deepseek").inner_text()
            page.locator("#detail").screenshot(path=OUT / "case-D5-10.png")
        page.goto(entry + "#astra/L2/D2-03/1/2")
        page.wait_for_function("()=>ui.astra.step===2 && ui.case==='D2-03'")
        assert "164.98" in page.locator("#astra").inner_text()
        assert page.locator("#astra img").count() == 2
        page.locator("#detail").screenshot(path=OUT / "sample-steps.png")
        page.set_viewport_size({"width": 390, "height": 850})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
            page.evaluate("document.documentElement.scrollWidth")
        )
        assert not errors, errors
        browser.close()
    print(
        "Verified",
        len(families),
        "models",
        len(data["units"]),
        "pairs",
        len(rows("steps.csv")),
        "steps",
    )


if __name__ == "__main__":
    run()
