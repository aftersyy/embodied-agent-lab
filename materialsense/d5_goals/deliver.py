"""Create the offline reading copy and verify the public-only bundle. Run after report and plate."""

import csv
import hashlib
import json
import re
import zipfile
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1] / "output/benchmark/d5-goals"


def reading():
    body = markdown.markdown(
        (BASE / "report.md").read_text(), extensions=["tables", "sane_lists"]
    )
    body = body.replace("<table>", '<div class="scroll"><table>').replace(
        "</table>", "</table></div>"
    )
    src = """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>D5 主动触觉探索实测 | MaterialSense</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#152f3a;background:#f3f7f8;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
header{background:#133440;color:#f7fffe;font-size:14px;font-weight:650;letter-spacing:.07em}header div{margin:auto;max-width:1160px;padding:15px 24px;display:flex;justify-content:space-between;align-items:center}header a{color:#9be8d6}
main{max-width:1160px;background:white;margin:24px auto 64px;padding:28px 46px 56px;border:1px solid #d9e5e6;border-radius:14px}h1{margin:0;letter-spacing:.01em;font-size:32px}h2{margin:46px 0 17px;border-top:1px solid #cfdfe1;padding-top:24px;font-size:24px;line-height:1.4}h3{font-size:19px;margin:32px 0 6px}p{margin:12px 0}a{color:#01685d;text-underline-offset:.24em}strong{font-weight:650;color:#0c544e}img{width:100%;display:block;max-width:100%;border-radius:12px}table{font-size:14px;width:100%;border-collapse:collapse;line-height:1.62}td,th{padding:10px 12px;text-align:left!important;vertical-align:middle}td{border-bottom:1px solid #dfebed}th{color:#285260;background:#e6f1f2}td:first-child,th:first-child{white-space:nowrap;font-weight:600}td{white-space:nowrap}tbody tr:nth-child(even){background:#f8fafb}tbody tr:hover{background:#eff8f6}.scroll{overflow:auto;margin:14px 0 22px}blockquote{margin:18px 0;padding:7px 20px;border-left:4px solid #027c6a;background:#f1f8f5}h1+p{font-size:14px}
@media(max-width:700px){main{padding:18px 16px;border:0;margin:0;border-radius:0}h1{font-size:25px}h2{font-size:21px}body{font-size:15px}header div{font-size:12px;letter-spacing:0;padding:13px 16px}td,th{padding:8px}}
@media print{body,main{background:white;margin:0;padding:0;font-size:11pt}header{display:none}main{border:none}h2,h3{break-after:avoid}img,table,tr{break-inside:avoid}.scroll{overflow:visible}td,th{padding:4px;white-space:normal;font-size:8pt}a{text-decoration:none}}
</style><header><div><span>MaterialSense　/　D5</span><a href="index.html">雷达图与逐步回放 ↗</a></div></header><main>"""
    (BASE / "report.html").write_text(src + body + "</main></html>")


def check_ui():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        tab = b.new_page(viewport={"width": 1430, "height": 990})
        err = []
        tab.on("pageerror", lambda e: err.append(str(e)))
        tab.goto((BASE / "report.html").as_uri())
        assert tab.locator("table").count() >= 8
        assert tab.locator("img").first.evaluate("el=>el.naturalWidth>1000")
        for path in tab.locator("a").evaluate_all(
            'nodes=>nodes.map(x=>x.getAttribute("href"))'
        ):
            assert (BASE / path.split("#")[0]).is_file(), path
        for h in (
            "new/astra/L1/G03",
            "new/kimi/L2/G07",
            "new/deepseek/L3/G07/3",
            "old/astra/L3/D5-10/2",
        ):
            tab.goto("about:blank")
            tab.goto((BASE / "index.html").as_uri() + "#" + h)
            tab.wait_for_selector("#stepCount")
            assert h.split("/")[3] in tab.locator("#detail .case-title").inner_text()
            assert tab.evaluate("window.D5.rows.length") == 270
            assert tab.locator("#detail img").first.evaluate("e=>e.naturalWidth>0")
            if h == "new/astra/L1/G03":
                tab.locator("#next").click()
                assert "第 2" in tab.locator("#stepCount").inner_text()
                tab.locator("#prev").click()
                assert "第 1" in tab.locator("#stepCount").inner_text()
            print(h, tab.locator("#stepCount").inner_text())
        assert not err, err
        b.close()


def package():
    paths = {
        "report.md",
        "report.html",
        "index.html",
        "episodes.csv",
        "summary.csv",
        "cases.csv",
        "steps.csv",
        "events.jsonl",
        "branches.csv",
        "diagnosis.csv",
        "audit.json",
        "threads.json",
    }
    paths.update(
        "radar" + k + "." + e for k in ("", "-L1", "-L2", "-L3") for e in ("svg", "png")
    )
    rows = [json.loads(l) for l in (BASE / "events.jsonl").read_text().splitlines()]
    assert (
        len(rows)
        == len({(r["family"], r["variant"], r["level"], r["case"]) for r in rows})
        == 270
    )
    audit = json.loads((BASE / "audit.json").read_text())
    assert audit["complete"] and audit["replay"] and not audit["errors"]
    for name, n in {
        "episodes": len(rows),
        "cases": 90,
        "summary": 84,
        "steps": sum(len(x["steps"]) for x in rows),
        "branches": 54,
        "diagnosis": 270,
    }.items():
        with (BASE / (name + ".csv")).open(encoding="utf-8-sig", newline="") as fh:
            t = csv.reader(fh)
            head = next(t)
            data = list(t)
            assert len(data) == n and all(len(r) == len(head) for r in data), (
                name,
                len(data),
            )
    for r in rows:
        paths.add(r["board"])
        for s in r["steps"]:
            for k in ("image", "video"):
                if s[k]:
                    paths.add(s[k])
            assert s["why"] and s["score"] in (None, 0, 50, 100)
        assert r["tokens"] == r["input_tokens"] + r["output_tokens"]
    z = BASE / "MaterialSense-D5.zip"
    hashes = []
    with zipfile.ZipFile(
        z.with_suffix(".tmp"), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5
    ) as archive:
        for path in sorted(paths):
            data = (BASE / path).read_bytes()
            assert data and (BASE / path).resolve().is_relative_to(BASE)
            digest = hashlib.sha256(data).hexdigest()
            if "/" in path:
                assert re.fullmatch("media/" + digest[:24] + r"\.(?:mp4|jpg)", path)
            elif not path.endswith(".png"):
                assert not re.search(
                    rb"(?i)bearer [0-9a-z_-]{12,}|sk-[A-Za-z0-9_-]{20,}|/Users/|reasoning_content|encrypted_content",
                    data,
                ), path
            hashes.append(digest + "  " + path)
            archive.writestr("MaterialSense-D5/" + path, data)
        archive.writestr("MaterialSense-D5/SHA256SUMS.txt", "\n".join(hashes) + "\n")
    with zipfile.ZipFile(z.with_suffix(".tmp")) as archive:
        assert archive.testzip() is None
    z.with_suffix(".tmp").replace(z)
    print(
        "zip",
        len(paths),
        z.stat().st_size,
        "media",
        sum(x.startswith("media/") for x in paths),
    )


if __name__ == "__main__":
    reading()
    check_ui()
    package()
