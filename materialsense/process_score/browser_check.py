"""Local visual export and UI regression. Run with the system Python + Playwright."""

from pathlib import Path

from playwright.sync_api import sync_playwright

DEST = (
    Path(__file__).resolve().parent.parent
    / "output"
    / "benchmark"
    / "v2-process-scores"
)
URL = (DEST / "index.html").as_uri()
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(
        viewport={"width": 1330, "height": 960}, device_scale_factor=1.5
    )
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console", lambda e: errors.append(e.text[:200]) if e.type == "error" else None
    )
    page.goto(URL)
    assert page.locator(".stat").count() == 3
    assert page.locator(".matrix tbody tr").count() == 8
    style = page.add_style_tag(
        content="""
    #hero{padding:6px 24px 24px}#hero .top .tools,#hero .switch{display:none}
    #hero .top{padding-top:17px}
    #hero .top:after{content:'MaterialSense  /  过程评价 1.0';letter-spacing:.5px;color:#52697c;font-size:15px}
    """
    )
    for v, fn in [("score", "radar.png"), ("loss", "loss-radar.png")]:
        page.evaluate("""v=>{view=v;overview("main")}""", v)
        page.locator("#hero").screenshot(path=DEST / fn)
    style.evaluate("el=>el.remove()")
    page.locator('[data-view="score"]').click()
    page.locator("#group").select_option("D2")
    page.wait_for_selector("#hero h1")
    page.wait_for_function('()=>currentGroup=="D2"')
    assert "97.82" in page.locator(".matrix").inner_text()
    page.locator("#groupLoss").click()
    page.wait_for_selector("#ledger-body table")
    assert page.locator("#ledger-body tbody tr").count() == 26
    page.locator("#reset").click()
    assert page.locator("#ledger-body tbody tr").count() == 106
    page.locator('[data-filter="level"]').select_option("L3")
    page.locator('[data-filter="domain"]').select_option("D7")
    assert page.locator("#ledger-body tbody tr").count() == 9
    page.locator('[data-filter="code"]').select_option("A1")
    assert page.locator("#ledger-body tbody tr").count() == 1
    page.locator("#ledger-body tbody tr a").first.click()
    page.wait_for_selector("article .marks")
    assert "1150 mm" in page.locator("article .marks").inner_text()
    page.locator("#next").click()
    page.wait_for_selector("article video")
    page.wait_for_function('()=>document.querySelector("video").readyState>=2')
    assert "3.219" in page.locator("article .marks").inner_text()
    assert page.locator("article video").evaluate("v=>v.videoWidth") == 624
    assert page.locator("article img").count() == 2
    page.wait_for_function("()=>Array.from(document.images).every(i=>i.naturalWidth>0)")
    page.locator("#attempt").select_option("L3/D7-03/3")
    page.wait_for_function('()=>lastRef=="L3/D7-03/3"')
    assert page.locator(".node").count() == 8
    page.locator(".node").last.click()
    page.wait_for_function('()=>lastStep=="cost"')
    assert page.locator("article tbody tr").count() == 3
    page.locator("#domain").select_option("T5")
    page.wait_for_function('()=>lastRef.startsWith("stress/")')
    page.locator("#key").select_option("T5-08")
    page.wait_for_function('()=>lastRef=="stress/L3/T5-08/1"')
    assert "历史为空" in page.locator("article").inner_text()
    page.locator('[data-level="L2"]').click()
    page.wait_for_function('()=>lastRef=="stress/L2/T5-08/1"')
    page.locator("#nav-rules").click()
    page.wait_for_selector(".rule")
    assert page.locator(".rule").count() == 19
    page.locator("#rule-P1 .rulelink").click()
    page.wait_for_selector("#ledger-body")
    assert page.locator("#ledger-body tbody tr").count() == 36
    # Render every timeline and resource card; check step data behind screen.
    report = page.evaluate("""()=>{
        let checks=0,steps=0;
        for(const [ref,e] of Object.entries(episodes)){
            const u=units.find(x=>x.refs.includes(ref))
            for(const s of e.steps){
                const html=detail(e,u,s)
                if(!html.includes(round(s.score))||!html.includes(esc(s.args.basis))||!html.includes(esc(s.args.intent)))throw Error(ref)
                for(const m of s.marks){if(!html.includes(esc(m.why))) throw Error(m.code);checks++}
                steps++
            }
        }
        return [steps,checks]
    }""")
    assert report == [519, 1619], report
    for g in ["main", "D1", "D2", "D3", "D4", "D5", "D6", "D7", "T5"]:
        page.evaluate("g=>overview(g)", g)
        assert page.locator(".matrix tbody tr").count() == 8
        assert page.locator(".chart svg circle").count() >= 15
    page.set_viewport_size({"width": 390, "height": 844})
    for fragment in [
        "#overview/main",
        "#step/L2/D2-03/1/2",
        "#step/stress/L3/T5-01/1/4",
        "#rules",
        "#loss",
    ]:
        page.goto(URL + fragment)
        page.wait_for_function("()=>document.readyState=='complete'")
        page.wait_for_timeout(120)
        assert page.evaluate(
            "()=>document.documentElement.scrollWidth<=window.innerWidth"
        ), fragment
    assert not errors, errors
    print(
        "UI validated • 519 steps • 1619 step metrics • 9 radar views • offline playback • mobile width"
    )
    browser.close()
