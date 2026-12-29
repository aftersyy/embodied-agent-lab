"""Render the data-driven report for offline reading with a local Chrome installation."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def render(root):
    d = root.resolve()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport=dict(width=1520, height=920), device_scale_factor=1.5
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((d / "index.html").as_uri())
        page.wait_for_selector(".plot")
        page.evaluate("""() => {
          document.querySelector('#switch').outerHTML='<div class="sub">成功率取三题均值　·　Token 与耗时取三题合计</div>';
          document.querySelector('header').remove();
          document.querySelector('#summary').insertAdjacentHTML('afterbegin','<div class="mono" style="color:#205486;font-weight:650;letter-spacing:1.7px;margin-bottom:6px">MATERIALSENSE　 /　 ROBOTIC TOUCH</div>');
          document.querySelector('main>.panelhead').innerHTML='<h2>逐任务数据</h2><small>每类 3 题　/　每层 21 题</small>';
          document.querySelector('#footer').remove();
          document.querySelector('#findings').remove();
          document.querySelector('main>.note').innerText='折算成功率按首次成功的尝试序号取倒数，三次均未通过计零。总 Token 包含缓存输入。耗时为各题实测时长之和，含通信、推理和仿真。';
          document.querySelectorAll('#matrix .btnlink').forEach(b=>{b.textContent=b.textContent.slice(1).trim()});
        }""")
        page.add_style_tag(
            content="""main{padding-bottom:18px}#summary{padding-bottom:18px}main>.panelhead{margin-top:2px}
        #summary .line.hero{margin-bottom:18px}.plot .caption{font-size:13px}.mono{font-size:12px}
        tbody .btnlink{color:#162c42}#matrix th,#matrix td{padding:7px 15px;font-size:14px}
        .sub,small{font-size:13px}main>.note{font-size:14px;margin-top:12px}"""
        )
        page.evaluate("document.fonts.ready")
        bottom = page.locator("#summary").bounding_box()
        page.screenshot(
            path=str(d / "radar.png"),
            clip={
                "x": 0,
                "y": 0,
                "width": 1520,
                "height": int(bottom["y"] + bottom["height"]),
            },
        )
        page.screenshot(path=str(d / "radar-tasks.png"), full_page=True)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    render(Path(sys.argv[1] if len(sys.argv) > 1 else "output/benchmark/astra-high"))
