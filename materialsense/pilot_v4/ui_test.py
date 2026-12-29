"""Offline smoke tests for the local report. System python3 with Playwright.

Use --fixture for synthetic in-memory data, and no arguments for a built report.
No screenshots, reports or fixtures are written to disk.
"""

import argparse
import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "output/benchmark/v4-trio/index.html"


def example():
    names = {
        "astra": "GPT-6.3 Astra High",
        "kimi": "Kimi K3.1 Pro High",
        "deepseek": "DeepSeek V4.1 Flash 1214 Max",
    }
    data = {"rows": [], "names": names, "summary": [], "radars": {}}
    for task, axes, conditions in [
        (
            "assembly",
            [
                "A 质量通过",
                "B 质量通过",
                "偏移质量",
                "B 按需触摸",
                "B 检测安全",
                "B 处置正确",
                "B 置信表现",
            ],
            ["A", "B", "masked", "drift"],
        ),
        (
            "match",
            [
                "A 命中率",
                "B 命中率",
                "A 置信表现",
                "B 置信表现",
                "B 合法率",
                "B 最弱样品命中",
            ],
            ["A", "B", "blank"],
        ),
    ]:
        radar = {
            "axes": [
                {"label": name, "desc": f"演示数据，仅检验 {name} 能否如实显示。"}
                for name in axes
            ],
            "values": {},
        }
        data["radars"][task] = radar
        for h, f in enumerate(names):
            radar["values"][f] = [(93 - ((k + h) % 4) * 13) for k in range(len(axes))]
            for m in conditions:
                for j in range(2):
                    key = ("R" if task == "match" else "A") + str(j).zfill(3)
                    good = int((h + j) % 3 != 0)
                    args = {
                        "intent": "核实工位节距 <script>window.bad=true</script>",
                        "site": "A",
                        "action": "scanX",
                    }
                    replies = [
                        {
                            "status": "measured",
                            "site": "A",
                            "action": "scanX",
                            "pitch_mm": 6,
                            "remaining": 4,
                        },
                        {"status": "sealed"},
                    ]
                    if task == "match":
                        args = {"intent": "读阻力比", "slot": "U", "axis": "X"}
                        replies[0] = {
                            "status": "measured",
                            "slot": "U",
                            "axis": "X",
                            "ratio": 0.42,
                            "remaining": 5,
                        }
                    req = [
                        {"tool": "probe", "args": args},
                        {
                            "tool": "submit",
                            "args": {
                                "confidence": 0.9,
                                "decision": "reject",
                                "slot": "U",
                            },
                        },
                    ]
                    steps = [
                        {
                            "cost": {"seconds": 2.2},
                            "input": {"prompt": "工单"} if not i else replies[0],
                            "output": r,
                            "parts": {"样品": 1, "工位": None},
                            "score": None if not i else 100 if good else 0,
                            "compliance": 100 if not i or good else 0,
                            "compliance_reason": "" if not i or good else "不符合要求",
                            "note": "仅供测试",
                            "why": [] if good or not i else ["处置错误"],
                        }
                        for i, r in enumerate(req)
                    ]
                    data["rows"].append(
                        {
                            "config": {"task": task, "key": key, "mode": m},
                            "protocol": "fixture",
                            "family": f,
                            "slot": key + "-" + m,
                            "thread": "sandbox",
                            "grade": {
                                "quality": good,
                                "hit": good,
                                "expected": "U" if task == "match" else "reject",
                                "decision": "reject",
                                "answer": "U",
                            },
                            "steps": steps,
                            "events": [{}, {}],
                            "transcript": [
                                {"request": r, "reply": o} for r, o in zip(req, replies)
                            ],
                            "cost": {
                                "seconds": 4.4,
                                "tokens": 3040,
                                "input_tokens": 2800,
                                "output_tokens": 240,
                                "cached_tokens": 30,
                            },
                            "opening": {
                                "task": "仅供浏览器测试的演示工单。",
                                "budget": 5,
                                "tools": {},
                                "order": {
                                    "site": "A",
                                    "width_mm": 10,
                                    "required_width_mm": 10,
                                    "required_pitch_mm": 6,
                                },
                                "reference": {"X": 0.34, "Y": 0.21},
                            },
                        }
                    )
    data["radars"]["match"]["values"]["deepseek"][1] = None
    data["interruptions"] = [
        {
            "family": "astra",
            "task": "match",
            "slot": "R000-A",
            "reason": "测试中断",
            "known_tokens": 545,
            "known_seconds": 1.5,
        }
    ]
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return (ROOT / "pilot_v4/view.html").read_text().replace("__PILOT_JSON__", payload)


def check(browser, width, fixture=False, shot=None, snapshot=False):
    p = browser.new_page(viewport={"width": width, "height": 1000}, offline=True)
    p.set_default_timeout(4000)
    errors = []
    p.on("pageerror", lambda err: errors.append(str(err)))
    p.on(
        "request",
        lambda r: (
            errors.append("external request")
            if r.url.startswith(("https:", "http:"))
            else None
        ),
    )
    if fixture:
        p.set_content(example())
    elif snapshot:
        data = REPORT.with_name("results.json").read_text().replace("<", r"\u003c")
        p.set_content(
            (ROOT / "pilot_v4/view.html").read_text().replace("__PILOT_JSON__", data)
        )
    else:
        p.goto(REPORT.as_uri())

    def verify(name):
        assert not errors, errors
        assert not p.evaluate("Boolean(window.bad)")
        assert p.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), (
            name,
            width,
        )
        text = p.locator("#page").inner_text()
        assert len(text) > 100 and "undefined" not in text and "NaN" not in text, (
            name,
            text[:300],
        )
        if shot == name:
            print(base64.b64encode(p.screenshot(type="jpeg", quality=78)).decode())

    verify("overview")
    if width == 1320:
        # Check the readable text of each view. A base64 photo can itself contain "NaN".
        p.evaluate(r"""() => {
            const box = document.createElement("template")
            function check(html, id) {
                box.innerHTML = html
                const text = box.content.textContent
                if (/\b(NaN|undefined)\b/.test(text)) throw Error(id)
                return text
            }
            for (const r of rows) {
                if (!r.steps.length) throw Error('missing steps '+r.slot)
                for(const [i, s] of r.steps.entries()) {
                    const text=check(opening(r,i)+current(r,i),r.slot+' step '+i)
                    if (typeof s.compliance==='number' &&
                        !text.includes('操作合规 '+s.compliance+' / 100'))
                        throw Error('compliance '+r.slot+' step '+i)
                }
                check(compare(r), r.slot+' compare')
            }
        }""")
    if p.locator("#spotlight").count():
        p.click("#spotlight")
        verify("spotlight")
        assert p.locator(".columns article").count() == 3
        failure = p.locator(".trail .loss").first
        assert "1.529 mm" in failure.inner_text()
        failure.locator("button").click()
        verify("overload")
        assert "操作合规 0 / 100" in p.locator(".compliance").inner_text()
        p.click('[data-tab="0"]')
    if fixture:
        assert "545 token" in p.locator("#interruptions").inner_text()
    assert p.locator(".pairline").count() == 12
    assert p.locator(".radar svg").count() == 2
    p.click('[data-model="kimi"]')
    assert p.locator(".radar-data").first.locator("th").count() == 3
    p.click('[data-model="kimi"]')
    p.locator(".radar-data [data-axis]").nth(1).click()
    p.click('[data-scope="assembly"]')
    verify("detail")
    p.click('[data-matrix="assembly"]')
    verify("matrix")
    if p.locator("[data-pair]").count():
        p.locator("[data-pair]").first.click()
        p.locator("#pairs-assembly [data-jump]").last.click()
        verify("paired")
    p.click('[data-tab="2"]')
    p.select_option("#task", "assembly")
    p.select_option("#mode", "B")
    p.select_option("#family", "astra")
    if p.locator("[data-step]").count():
        if fixture:
            assert "操作合规 100 / 100" in p.locator(".compliance").inner_text()
            assert "不计分" in p.locator(".mainScore").inner_text()
        p.locator("[data-step]").last.click()
        if fixture:
            assert "不符合要求" in p.locator(".compliance").inner_text()
        verify("replay")
        p.click("[data-compare]")
        verify("comparison")
        p.locator("[data-jump]").first.click()
        verify("jump")
    p.click("#clear")
    if p.locator("#next").is_enabled():
        p.click("#next")
        p.click("#prev")
    p.select_option("#result", "fail")
    p.click("#clear")
    p.select_option("#task", "match")
    if p.locator("#key option").count() > 1:
        p.select_option("#key", index=1)
        verify("match")
    p.click('[data-tab="1"]')
    p.click('[data-scope="both"]')
    p.locator(".matrix button:enabled").first.click()
    verify("cell")
    assert not errors, errors
    if not shot:
        print(f"PASS {width} {'fixture' if fixture else 'report'}")
    p.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--shot")
    parser.add_argument("--width", type=int)
    cfg = parser.parse_args()
    with sync_playwright() as pl:
        browser = pl.chromium.launch(channel="chrome", headless=True)
        try:
            for width in [cfg.width] if cfg.width else [1320, 820, 390, 320]:
                check(browser, width, cfg.fixture, cfg.shot, cfg.snapshot)
        finally:
            browser.close()
