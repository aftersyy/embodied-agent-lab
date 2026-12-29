"""Check the public ZIP, arithmetic, local links, charts and replay from a clean, offline folder."""
import csv,hashlib,io,json,tempfile,zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote,urlsplit
from playwright.sync_api import sync_playwright
from math import isclose
from .reading import OUT,DOC
def verify(p):
    def rows(file):
        with (p/file).open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
    audit=json.loads((p/'audit.json').read_text())
    assert audit['complete'] and audit['ok'] and audit['verified']==330 and not audit['errors']
    assert audit['checked_attempts']==audit['distinct_threads'] and not audit['thread_conflicts']
    cases=rows('四模型逐组明细.csv')
    steps=rows('steps.csv')
    runs=[json.loads(r) for r in (p/'events.jsonl').read_text().splitlines()]
    assert len(runs)==1019+audit['checked_attempts']==sum(int(r['有效尝试次数']) for r in cases)
    assert len(cases)==1320
    assert len(steps)==sum(max(len(t['steps']),1) for t in runs)
    for f in ('astra','kimi','deepseek','qwen'):
        group=[r for r in runs if r['family']==f]
        rr=[r for r in group if r['attempt']==1]
        assert Counter(r['variant'] for r in rr)=={'base':120,'new':54,'assembly':48,'match':108}
        q=[r for r in cases if r['模型'].lower().startswith('gpt' if f=='astra' else f)]
        assert sum(r['passed'] for r in group)==sum(int(r['最终通过数']) for r in q)
        assert sum(r['passed'] for r in rr)==sum(int(r['首次通过数']) for r in q)
        assert sum(r['tokens'] for r in group)==sum(int(r['合计Token']) for r in q)
        assert isclose(sum(r['seconds'] for r in group),sum(float(r['累计秒']) for r in q),abs_tol=.2)
        for r in q:
            expected=100*int(r['最终通过数'])/int(r['有效尝试次数'])
            assert abs(float(r['平均尝试倒数分'])-expected)<.006
    assert len(rows('四模型任务完成明细-按任务与条件.csv'))==64
    assert len(rows('四模型层级汇总.csv'))==208
    assert len(rows('四模型新版D5六维诊断.csv'))==112
    zero=[s for s in steps if s['步骤']=='0']
    assert len(zero)==sum(not r['steps'] for r in runs)
    assert all(s['本步新增公开输入'] and not s['单步分'] for s in zero)
    print('Matches',len(cases),'runs',len(runs),'actions',len(steps)-len(zero),'no actions',len(zero))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        ctx=browser.new_context(viewport={'width':1250,'height':850},offline=True)
        page=ctx.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('requestfailed',lambda req:errors.append(req.url) if req.resource_type in ['image','script','stylesheet','document'] else None)
        page.goto((p/'report.html').as_uri())
        for href in page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.getAttribute("href"))'):
            url=urlsplit(href)
            if not url.scheme and url.path:assert (p/unquote(url.path)).is_file(),href
        for w in [1250,390]:
            page.set_viewport_size({'width':w,'height':860})
            assert page.evaluate('document.body.scrollWidth<=window.innerWidth+1')
            page.screenshot(path=f'/tmp/ms-4-report-{w}.png')
        for chart in ['base','D5']:
            section=page.locator(f'[data-chart="{chart}"]')
            for button in section.locator('button').all():
                button.click()
                section.locator('img').evaluate('(img)=>img.decode()')
                assert section.locator('img').evaluate('(img)=>img.naturalWidth')>0
        page.set_viewport_size({'width':1250,'height':850})
        page.goto((p/'index.html').as_uri())
        assert page.evaluate('window.D5.rows.length')==len(runs)
        page.screenshot(path='/tmp/ms-4-dashboard.png')
        for link,snippet in [('new/qwen/L1/G03/1','G03'),('new/qwen/L2/G03/1','G03'),('base/qwen/L3/D6-01/try3/1','33.3'),('assembly/qwen/B/dev-30','未提交'),('assembly/qwen/drift/shift-31','未提交')]:
            page.goto((p/'index.html').as_uri()+'#'+link)
            page.wait_for_function('(s)=>document.getElementById("detail").innerText.includes(s)',arg=snippet,timeout=4000)
            page.wait_for_timeout(130)
        assert not errors, errors[:3]
        browser.close()
    print('Offline browser OK')
def main():
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(OUT/'MaterialSense-Qwen.zip') as f:f.extractall(tmp)
        p=Path(tmp)/'MaterialSense-Qwen'
        lines=(p/'SHA256SUMS.txt').read_text().splitlines()
        for line in lines:
            digest,name=line.split('  ',1)
            assert hashlib.sha256((p/name).read_bytes()).hexdigest()==digest,name
        assert (p/DOC).read_bytes()==(OUT/DOC).read_bytes()
        verify(p)
        print('Digests verified',len(lines))
if __name__=='__main__':main()
