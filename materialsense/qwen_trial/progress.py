"""Read-only usage aggregation and self-refreshing local run monitor."""
import json
import csv
import os
from pathlib import Path
from collections import Counter
from datetime import datetime
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/benchmark/qwen-full'
SECTIONS={'base':('D1–D7　基础评测',120),'goals':('新版 D5　自主探索',54),'assembly':('D9　装配验收',48),'match':('D10　签样匹配',108)}
with (OUT.parent/'v4/plan/pilot.csv').open(encoding='utf-8-sig') as src:
    SLOT={r['slot']:r['task'] for r in csv.DictReader(src)}

def progress():
    totals={k:Counter() for k in SECTIONS}
    total=Counter()
    bad=[]
    for k in ['base','goals','pilot']:
        for f in (OUT/k/'tasks').glob('*.ok'):
            s=SLOT[f.stem] if k=='pilot' else k
            totals[s]['done']+=1
        for f in (OUT/k).rglob('usage.jsonl'):
            p=f.relative_to(OUT/k).parts
            s=SLOT[p[1][:7]] if k=='pilot' else k
            for l in f.read_text().splitlines():
                try:q=json.loads(l)
                except ValueError:continue
                assert q['model']=='qwen4-max' and q['effort']=='xhigh'
                c=totals[s]
                c['calls']+=1
                for field in ('input','output','cached','total'):
                    c[field]+=q[field]
                if p[0]=='infrastructure':c['interrupted']+=q['total']
        for f in (OUT/k/'raw').glob('*/*/*/trace.json'):
            try:t=json.loads(f.read_text())
            except ValueError:continue
            if t['status']=='error':bad.append(f.relative_to(OUT).as_posix())
            if t['status']=='done':totals[k]['completed_sessions']+=1
    for s,c in totals.items():
        if s in ('match','assembly'):c['completed_sessions']=c['done']
        total+=c
    logs=(OUT/'launch.log').read_text()
    workers=logs.count('worker started')-logs.count('worker exited')
    return total,totals,workers,bad

def price(c):
    return (10*c['input']+30*c['output'])/1000000

def snapshot():
    total,totals,workers,bad=progress()
    timestamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(timestamp, [c['done'] for c in totals.values()],total['done'],total['completed_sessions'],'workers',workers,'tokens',total['total'],'list',round(price(total),2),'bad',bad[:4],flush=True)
    ended=(OUT/'COMPLETE').is_file() or (OUT/'RELEASE').is_file()
    header='' if ended else '<meta http-equiv="refresh" content="15">'
    txt='已运行完毕' if total['done']==330 else ('等待恢复' if not workers else '运行中')
    body=''.join(f"""<section><div><b>{label}</b><span>{totals[s]['done']} / {n}</span></div><progress max="{n}" value="{totals[s]['done']}"></progress>
    <small>{totals[s]['calls']:,} 次模型调用　{totals[s]['total']:,} Token</small></section>""" for s,(label,n) in SECTIONS.items())
    link='　<a href="index.html">查看四模型对照</a>' if (OUT/'index.html').is_file() else ''
    content=f"""<!doctype html><html lang="zh-CN"><meta charset="UTF-8">{header}<meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Qwen 全量测试进度</title><style>
    body{{background:#f3f7f7;margin:0;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;color:#142f38;font-variant-numeric:tabular-nums}}
    main{{max-width:820px;padding:30px;margin:auto}}header{{color:#00736a;font-weight:600;letter-spacing:.07em}}h1{{margin:6px 0 16px;line-height:1.4;font-size:29px}}
    .grid{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}section{{background:white;border-radius:12px;border:1px solid #dce4e5;padding:18px;margin-bottom:2px}}
    div:not(.grid){{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:9px}}
    progress{{width:100%;height:12px;accent-color:#007c70;display:block;margin:12px 0}}strong{{font-size:35px}}small,p{{font-size:14px;color:#516c77}}a{{color:#006c67}}
    @media(max-width:620px){{main{{padding:17px}}.grid{{grid-template-columns:1fr}}h1{{font-size:23px}}}} </style>
    <main><header>MaterialSense　/　Qwen4-Max XHigh</header><h1>机器人材料质检全量测试</h1>
    <section><div><strong>{total['done']} / 330 组</strong><b>{txt}</b></div><progress max="330" value="{total['done']}"></progress>
    <small>已完成 {total['completed_sessions']} 次尝试，含基础任务重试。每次独立启动会话。</small></section>
    <p>上次更新 {timestamp}　{('' if ended else '每 15 秒自动刷新')}{link}</p><div class="grid">{body}</div>
    <section style="margin-top:16px"><b>已收到用量回执　{total['total']:,} Token</b><p>输入 {total['input']:,}，其中缓存 {total['cached']:,}。输出 {total['output']:,}。包含尚未完成的局中已经结算的请求。</p>
    <small>按北京标准价估算约 ¥{price(total):.2f}，未减免费额度、缓存折扣和其他优惠。实际费用以百炼账单为准。</small></section></main></html>"""
    target=OUT/'progress.html'
    tmp=target.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(content)
    tmp.replace(target)
    return ended

if __name__=='__main__':
    while not snapshot() and '--watch' in sys.argv:
        time.sleep(12)
