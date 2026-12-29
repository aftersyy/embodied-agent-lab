"""Build only the current partial reading page. Never label a partial ranking as a final comparison."""
from .reading import convert,OUT,CSS
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import json
from playwright.sync_api import sync_playwright
import tempfile
def preview():
    src=OUT/'阶段结果-新版D5.md'
    text=src.read_text()
    summary=convert(text).replace('<img alt=', '<img style="width:100%; height:auto" alt=')
    links=' · '.join(f'<a href="radar-D5-{l}.png">{l} 雷达图</a>' for l in ('L1','L2','L3'))
    html='''<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>MaterialSense · 新版 D5 与阶段进度</title><style>'''+CSS+'''</style><body><main><nav><b>MaterialSense　/　阶段结果</b><a href="index.html">四模型回放</a>
    <a href="四模型逐组明细.csv">逐组记录</a><a href="四模型新版D5六维诊断.csv">六维诊断</a></nav>'''+summary+'<p>'+links+'</p></main></body></html>'
    name='阶段报告.html'
    (OUT/name).write_text(html)
    archive=OUT/'MaterialSense-四模型阶段结果.zip'
    with ZipFile(archive,'a',compression=ZIP_DEFLATED) as z:
        sub='MaterialSense-Qwen/'+name
        if sub not in z.namelist():z.writestr(sub,html.encode())
        else:assert z.read(sub)==html.encode()
    with tempfile.TemporaryDirectory() as folder:
        with ZipFile(archive) as z:
            assert not z.testzip()
            z.extractall(folder)
        root=Path(folder)/'MaterialSense-Qwen'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(offline=True,viewport={'width':1200,'height':930})
            errors=[]
            page.on('pageerror',lambda x:errors.append(str(x)))
            page.goto((root/name).as_uri())
            assert page.locator('img').evaluate('(img)=>img.naturalWidth')>0
            page.screenshot(path='/tmp/qwen-partial-overview.png')
            assert all((root/x).is_file() for x in page.locator('a').evaluate_all('(els)=>els.map(e=>e.getAttribute("href").split("#")[0])') if not x.startswith('https://'))
            page.goto((root/'index.html').as_uri())
            assert page.evaluate('window.D5.rows.filter(r=>r.recovered_after_seal).length')==3
            assert page.evaluate('window.D5.rows.filter(r=>r.family==="qwen"&&r.variant==="new").length')==54
            for link,needle in [('new/qwen/L1/G03/2','1.45'),('new/qwen/L2/G03/2','G03'),('base/qwen/L3/D1-04/try2/1','离线复核'),('base/qwen/L3/D6-01/try3/1','33.3'),('assembly/qwen/B/dev-30','未提交')]:
                page.goto((root/'index.html').as_uri()+'#'+link)
                page.wait_for_function('(n)=>document.getElementById("detail").innerText.includes(n)',arg=needle,timeout=3500)
                page.wait_for_timeout(80)
            assert not errors,errors
            print('offline verification OK')
            browser.close()
if __name__=='__main__':preview()
