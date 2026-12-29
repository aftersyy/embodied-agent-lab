"""Verify the standalone comparison and export a static chart. Use macOS Python with Playwright."""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "output/benchmark/kimi-pilot"


def check(folder):
    data = json.loads((folder / "comparison.json").read_text())
    entry = (folder / "index.html").as_uri()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": 1380, "height": 1024}, device_scale_factor=1.5
        )
        page.on("pageerror", lambda e: errors.append(str(e)[:120]))
        page.on(
            "console",
            lambda e: errors.append(e.text[:120]) if e.type == "error" else None,
        )
        page.set_default_timeout(4500)
        page.goto(entry)
        assert page.locator("#charts svg").count() == 3
        assert page.locator("#scores tbody tr").count() == len(data["cases"]) * 6
        style = page.add_style_tag(
            content="""
        #overview{padding:0 25px 22px}#overview .buttons{display:none}
        #overview header:after{content:'MaterialSense    /    同题试评';font-size:15px;color:#52697c}
        """
        )
        page.locator("#overview").screenshot(path=folder / "radar.png")
        style.evaluate("el=>el.remove()")
        page.locator("#loss").click()
        assert "失分" in page.locator("#loss").inner_text()
        assert "中心" in page.locator("#axislabel").inner_text()
        page.locator("#score").click()
        page.goto(entry + "#astra/L2/D2-03/1/2")
        page.wait_for_function(
            "()=>ui.level=='L2' && ui.case=='D2-03' && ui.astra.step==2"
        )
        assert "164.98" in page.locator("#astra").inner_text()
        assert page.locator("#astra img").count() == 2
        page.wait_for_function(
            "()=>document.querySelector('#astra video').readyState>0"
        )
        page.locator('#kimi .timeline [data-i="5"]').click()
        assert "可追溯" in page.locator("#kimi").inner_text()
        assert "73.33" in page.locator("#kimi").inner_text()
        page.locator('#kimi .timeline [data-i="0"]').click()
        assert "资源结算" in page.locator("#kimi").inner_text()
        if "D7-03" in data["cases"]:
            page.locator("#case").select_option("D7-03")
            page.locator("#level").select_option("L3")
            page.locator("#astra select").select_option("astra/L3/D7-03/2")
            page.locator('#astra .timeline [data-i="4"]').click()
            assert "3.219" in page.locator("#astra").inner_text()
            assert len(data["units"]) == 18
        rendered = page.evaluate("""()=>{
            let n=0
            for(let [ref,e] of Object.entries(d.eps)){
                for(const s of e.steps){
                    const html=single(e,s,'media/'+ref+'/')
                    for(let m of s.marks)if(!html.includes(esc(m.why)))throw Error(m.code)
                    if(!html.includes(esc(s.args.basis))||!html.includes(esc(s.args.intent)))throw Error(ref)
                    n++
                }
            }return n
        }""")
        assert rendered == sum(len(e["steps"]) for e in data["eps"].values())
        page.set_viewport_size({"width": 390, "height": 850})
        assert page.evaluate(
            "()=>document.documentElement.scrollWidth<=window.innerWidth"
        )
        assert not errors, errors
        print(
            "UI passed",
            len(data["cases"]) * 6,
            "items,",
            rendered,
            "steps, chart and mobile",
        )
        browser.close()


if __name__ == "__main__":
    check(
        Path((ROOT / ".preview-path").read_text()) if "--preview" in sys.argv else ROOT
    )
