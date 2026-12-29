"""Static D5 & D1–7 panels. Standalone exports, scored on the same tasks per model."""
import csv
import math
import json
from pathlib import Path
from html import escape
from playwright.sync_api import sync_playwright

OUT=Path(__file__).resolve().parents[1]/'output/benchmark/qwen-full'
FAMS=['astra','deepseek','kimi','qwen']
LABELS=['GPT','DeepSeek','Kimi','Qwen']
COLS=['#2459b5','#007667','#b15114','#7a42b2']
DASH=['','2 6','9 7','14 5 3 5']
INK='#132d3b'
DIM='#516879'
W,H=1520,890
def numbers(level):
    with (OUT/'四模型新版D5六维诊断.csv').open(encoding='utf-8-sig') as f:
        raw=[r for r in csv.DictReader(f) if r['版本'].startswith('新') and r['任务范围']=='两步签样' and r['层级']==level]
    order=['首测方法正确','首测读数有效','条件次测正确','连续选对','证据唯一','合规通过']
    calc={}
    for i,name in enumerate(LABELS):
        row,=[r for r in raw if r['模型'].startswith(name)]
        if row['有效交卷']!=row['计划组数']:continue
        counts=[(int(row[k+'数']),int(row[k+'分母'])) for k in order]
        calc[i]=[(a*100/b if b else None,f'{a}/{b}' if b else '—') for a,b in counts]
    return calc

def axes_scores(level):
    src=json.loads((OUT/'process.json').read_text())
    return {i:[(src['scores'][f][level]['axes'][key],'') for key in 'SPXACFE'] for i,f in enumerate(FAMS)}
def render(level,kind='D5',preview=False):
    dual=kind=='D5'
    cells=numbers(level) if dual else axes_scores(level)
    if not preview:assert len(cells)==4
    labels=['首测选对','首测有效','次测选对 *','连续选对','证据唯一','合规通过'] if dual else ['感知理解','任务规划','主动探索','动作决策','执行控制','反馈纠错','资源效率']
    N=len(labels)
    slots=36 if level=='全部' else 12
    n=slots if dual else 120 if level=='全部' else 40
    lname={'全部':'L1–L3 汇总','L1':'L1　技能选择','L2':'L2　参数设定','L3':'L3　分段运动'}[level]
    title='机器人能否选对第一步，并根据反馈调整下一步？' if dual else '从任务规划到执行，差距出现在哪一步？'
    buf=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="#f1f5f5"/><g font-family="PingFang SC,Hiragino Sans GB,Arial,sans-serif" fill="{INK}">']
    def text(x,y,s,size=18,wt=400,co=INK,a='start'):
        buf.append(f'<text x="{x:.2f}" y="{y:.2f}" font-weight="{wt}" font-size="{size}" fill="{co}" text-anchor="{a}">{escape(str(s))}</text>')
    def line(x,y,x2,y2,col='#dbe5e7',w=1,dash='none'):
        buf.append(f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{w}" stroke-dasharray="{dash or "none"}" stroke-linecap="round"/>')
    def poly(points,color,w,fill='none',alpha=1,dash='none'):
        xy=' '.join(f'{x:.2f},{y:.2f}' for x,y in points)
        buf.append(f'<polygon points="{xy}" stroke="{color}" stroke-width="{w}" fill="{fill}" fill-opacity="{alpha}" stroke-linejoin="round" stroke-dasharray="{dash or "none"}"/>')
    def dot(i,x,y):
        c=COLS[i]
        if i==0:buf.append(f'<circle cx="{x}" cy="{y}" r="9.2" fill="white" stroke="{c}" stroke-width="3.6"/>')
        if i==1:poly([(x,y-8),(x+8,y),(x,y+8),(x-8,y)],c,2.6,'white')
        if i==2:buf.append(f'<rect x="{x-5.15}" y="{y-5.15}" width="10.3" height="10.3" fill="white" stroke="{c}" stroke-width="2.7"/>')
        if i==3:poly([(x,y-5.9),(x+5.5,y+4),(x-5.5,y+4)],c,1,c)
    text(53,50,'MaterialSense     /     '+('D5    自主触觉探索' if dual else 'D1–D7    基础任务')+'     /     '+lname,20,630,'#007667')
    text(50,105,title,34,650)
    text(1468,51,'预览，仅展示已测齐模型' if preview else f'每模型 {n} 组　'+('双步签样任务' if dual else '基础测试'),18,500,DIM,'end')
    for i,x in enumerate([920,1048,1216,1352]):
        if i not in cells:continue
        line(x,94,x+42,94,COLS[i],3.2,DASH[i]);dot(i,x+21,94)
        text(x+53,101,LABELS[i],19,650,COLS[i])
    buf.append('<rect x="35" y="143" width="1450" height="608" rx="18" stroke="#dbe6e8" fill="white"/>')
    cx,cy,r=372,452,224
    def pt(i,val):
        theta=i*2*math.pi/N
        return (cx+r*(val/100)*math.sin(theta),cy-r*(val/100)*math.cos(theta))
    for v in [100,75,50,25]:
        poly([pt(i,v) for i in range(N)],'#c4d5dc',1.4,'#f5f9fa' if v in [100,50] else 'white')
        if v<100:text(cx+7,cy-r*v/100+6,v,15,400,'#66808e')
    for i,lbl in enumerate(labels):
        x,y=pt(i,100);line(cx,cy,x,y,'#c4d5dc')
        a='middle' if abs(x-cx)<2 else 'start' if x>cx else 'end'
        x += 0 if a=='middle' else (18 if a=='start' else -18)
        text(x,y+(-23 if i==0 else 40 if a=='middle' else 8),lbl,20,590,INK,a)
    for i,ls in cells.items():
        if all(a is not None for a,_ in ls):poly([pt(j,a) for j,(a,_) in enumerate(ls)],COLS[i],3.3,COLS[i],.035,DASH[i])
    for i,ls in cells.items():
        for j,(a,_) in enumerate(ls):
            if a is not None:dot(i,*pt(j,a))
    line(701,180,701,714,'#e1eaed')
    buf.append('<rect x="727" y="181" width="725" height="51" rx="8" fill="#eef4f5"/>')
    text(745,214,'指标',18,590,DIM)
    for i in cells:text(943+141*i,214,LABELS[i],19,650,COLS[i],'middle')
    for j,k in enumerate(labels):
        dy=79 if dual else 67
        yy=276+dy*j
        text(745,yy+6,k,19,540)
        if j+1<len(labels):line(737,yy+dy/2+2,1445,yy+dy/2+2,'#dfebee')
        for i,vs in cells.items():
            a,d=vs[j]
            label='—' if a is None else f'{a:.1f}%' if dual else f'{a:.2f}'
            text(943+141*i,yy-1 if dual else yy+7,label,21,640,COLS[i],'middle')
            if d:text(943+141*i,yy+22,d,16,450,DIM,'middle')
    if dual:
        foot=['* 次测选对只统计首测方法正确、读数有效的工单。连续选对按全部双步工单计算，还要求次测动作符合首测反馈。','各轴范围为 0–100%。图中为同一套无策略提示的双步任务，表格同时列出命中数和适用组数。']
    else:
        foot=['各轴范围为 0–100 分。沿用原评测规则，过程分按适用项归一化。最终任务结果另计，不加入过程分。','资源效率以四个模型在同题成功时的最低累计用量和耗时为参照，计入重试成本。不同模型的 Token 计量方式可能不同。']
    text(48,805,foot[0],20,490)
    text(48,846,foot[1],19,400,DIM)
    return ''.join(buf)+'</g></svg>'
def main():
    import sys
    preview='--preview' in sys.argv
    with sync_playwright() as p:
        b=p.chromium.launch(channel='chrome',headless=True)
        t=b.new_page(viewport={'width':W,'height':H},device_scale_factor=1.2)
        for k in (['D5'] if preview else ['D5','base']):
            for l in (['全部'] if preview else ['全部','L1','L2','L3']):
                svg=render(l,k,preview)
                stem=(Path('/tmp') if preview else OUT)/('radar-'+k+('' if l=='全部' else '-'+l))
                stem.with_suffix('.svg').write_text(svg)
                t.set_content('<html><meta charset="utf-8"><body style="margin:0">'+svg+'</body></html>')
                t.screenshot(path=str(stem.with_suffix('.png')))
        b.close()
if __name__=='__main__':main()
