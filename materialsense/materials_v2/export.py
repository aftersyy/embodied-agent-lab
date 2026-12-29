"""Render offline figures and exercise the dashboard in desktop Chrome, then a mobile viewport."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def run(root):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport=dict(width=1512, height=1050), device_scale_factor=1.5
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "requestfailed",
            lambda r: (
                errors.append((r.url, r.failure))
                if r.failure != "net::ERR_ABORTED"
                else None
            ),
        )
        page.goto((root / "index.html").as_uri())
        page.wait_for_selector(".radar")
        page.evaluate("document.fonts.ready")
        assert page.locator(".radar").count() == 3
        assert page.locator("#dataTable tbody tr").count() == 7
        assert page.locator("#pick button").count() == 3
        assert page.locator("#traceGrid .plot").count() == 1
        page.locator("#pick button").nth(2).click()
        assert "2.84" in page.locator("#verdict").inner_text()
        page.locator("#stageNav button").nth(0).click()
        assert page.locator("#traceGrid img").count() == 1
        page.get_by_text("▶ 连播整局").click()
        page.wait_for_function('document.querySelector("video")?.currentTime>0.02')
        page.evaluate('document.querySelector("video").playbackRate=10')
        page.wait_for_function("curStep===1")
        page.locator("#modes button").last.click()
        assert "每类" in page.locator("#charts").inner_text()
        page.locator(".axis").nth(4).click()
        assert page.locator("#case option").count() == 12
        page.select_option("#filter", "T5")
        assert page.locator("#case option").count() == 8
        page.select_option("#case", "T5-05")
        assert "T5-05" in page.locator("#viewerTitle").inner_text()
        page.evaluate("""async () => {
          for(const q of DATA.questions) {
            for(const trial of all(q.case,q.level)){
              selectCase(q.case,q.level,trial.attempt,false);
              if(!document.querySelector('#viewerTitle').innerText.includes(q.case))throw Error(q.case);
              const trace=DATA.traces[trial.path];
              await Promise.all([...document.images].map(i=>i.decode()));
              const video=document.querySelector('video');
              if(video&&video.readyState===0)await new Promise((resolve,reject)=>{video.onloadedmetadata=resolve;video.onerror=reject});
              if(document.querySelectorAll('#stageNav button').length!==trace.steps.length+2)throw Error('nav')
            }
          }
        }""")
        page.reload()
        page.wait_for_selector("#dataTable tbody")
        page.evaluate("document.fonts.ready")
        page.evaluate("""() => {
          document.querySelector('header').remove();
          document.querySelector('.kicker').innerText='MATERIALSENSE 02　 /　 GPT-6.3 ASTRA　 ·　 HIGH　 /　 MUJOCO';
          document.querySelector('#modes').outerHTML='<span class="sub">成本取每题平均值</span>';
          document.querySelector('#caption').innerText='七类等权分为各任务折算成功率的均值。重叠点用同心圆表示。成本按题数平均，计入重试。Token 含缓存输入，耗时为单局实测时间。';
          document.querySelector('#matrix small').textContent='分项 Token 和耗时取各类总和，含重试';
          document.querySelectorAll('#dataTable button').forEach(b=>b.style.color='#1b374a');
          window.scrollTo(0,0)
        }""")
        page.add_style_tag(
            content="#overview{padding-top:1px}#matrix{padding-bottom:18px}#stress{margin-top:16px}figure .sub,.note,small{font-size:14px}td,th{padding:8px 14px}"
        )
        for suffix, last in [("radar", "#overview"), ("radar-tasks", "#stress")]:
            bounds = page.locator(last).bounding_box()
            page.screenshot(
                full_page=True,
                path=str(root / (suffix + ".png")),
                clip=dict(
                    x=0,
                    y=0,
                    width=1512,
                    height=int(
                        bounds["y"]
                        + bounds["height"]
                        + (18 if suffix == "radar-tasks" else 12)
                    ),
                ),
            )
        page.set_viewport_size(dict(width=390, height=844))
        page.reload()
        page.wait_for_selector(".radar")
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        page.select_option("#filter", "D3")
        page.locator("#stageNav button").nth(1).click()
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        print("UI tests", len(errors), "errors", errors[:3])
        assert not errors, errors[:3]
        browser.close()


if __name__ == "__main__":
    run(
        Path(
            sys.argv[1] if len(sys.argv) > 1 else "output/benchmark/v2-astra-high"
        ).resolve()
    )
