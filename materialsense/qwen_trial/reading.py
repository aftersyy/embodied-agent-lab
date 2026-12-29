"""Read completed scorecards and audit. Generate a self-contained offline reading page with local links."""
from pathlib import Path
from collections import Counter
import csv,json,markdown
from .rankings import profile
from html import escape
OUT=Path(__file__).resolve().parents[1]/'output/benchmark/qwen-full'
DOC='具身Agent评测笔试报告-四模型完整实测.docx'
def rows(name):
    with (OUT/name).open(encoding='utf-8-sig',newline='') as fp:
        return list(csv.DictReader(fp))
def tab(header,values):
    return '\n'.join('| '+' | '.join(map(str,row))+' |' for row in [header,['---']*len(header),*values])
def summary():
    data=rows('四模型逐组明细.csv')
    assert len(data)==1320 and all(r['已结案']=='1' for r in data)
    audit=json.loads((OUT/'audit.json').read_text())
    assert audit['complete'] and audit['ok'] and not audit['thread_conflicts']
    names=['GPT','Kimi','DeepSeek','Qwen']
    first='首次通过数'
    def get(m,task='',modes=(),cond=''):
        return [r for r in data if r['模型'].startswith(m) and (not task or r['任务']==task) and (not modes or r['模式'] in modes) and (not cond or cond==r['条件'])]
    def n(t,k=first):return sum(int(x[k] or 0) for x in t)
    def rank(fn,low=False):
        val={m:fn(m) for m in names}
        return ' ＞ '.join(' ＝ '.join(m for m in names if val[m]==v) for v in sorted(set(val.values()),reverse=not low))
    def d5(m):return get(m,'D5新版',cond='双步签样')
    def d9(m):return get(m,'D9',('B','drift'))
    def d10(m,k='B'):return get(m,'D10',(k,))
    def regular(m):return get(m,modes=('','A','B'))
    both='D5首轮·连续选对'
    no_submit=[r for r in get('Qwen') if r['实验批次']=='业务测评' and '未提交' in r['首轮原因']]
    for m in names:
        assert [len(fn(m)) for fn in (get,regular,d5,d9,d10)]==[330,270,36,24,36]
    qq=d5('Qwen')
    first_hit=n(qq,'D5首轮·首测方法正确')
    valid=sum(x['D5首轮·条件次测正确']!='' for x in qq)
    both_ok=n(qq,both)
    assert both_ok<=valid<=first_hit
    q9=d9('Qwen')
    q10=d10('Qwen')
    early=[x for x in q10 if 0<int(x['主动检测或查询次数'])<6 and x['首轮提交']]
    cost_diff=216-n(q10,'主动检测或查询次数')
    assert 0<cost_diff<216 and len(early)>=4
    assert any(r['配对题号']=='R053' for r in early)
    qtim=sum(float(r['累计秒']) for r in get('Qwen'))
    meter=rows('百炼用量核对.csv')
    saved=[x for x in meter if x['批次']=='封存样本合计'][0]
    assert int(saved['总Token'])==n(get('Qwen'),'合计Token')
    usage=[x for x in meter if x['批次'] in ('封存样本合计','未完成的请求')]
    def num(k):return sum(int(x[k]) for x in usage)
    estimate=(num('输入Token')*10+num('输出Token')*30)/1e6
    def assembly(m):return (n(d9(m),'检测越界工单数'),-n(d9(m)))
    def unit(r):return f'{n(r)}/{len(r)}'
    def strip(m):
        return [m,unit(regular(m)),unit(get(m,'D5新版')),f'{n(d5(m),both)}/36',unit(d9(m)),n(d9(m),'检测越界工单数'),unit(d10(m))]
    maps,_,vs=profile(data)
    order=sorted(names,key=lambda m:-n(regular(m)))
    def pct(m,k):
        return maps[k]['pct'][m]
    def standing(m):
        return [m,unit(regular(m)),unit(get(m)),f"{n(get(m),'最终通过数')}/330",pct(m,'全部工单按尝试倒数').rstrip('%'),pct(m,'常规任务十类等权')]
    def diff_pair(a,b,scope):
        x,=[x for x in vs if x[0]==scope and set(x[1:3])=={a,b}]
        return (x[4],x[5]) if x[1]==a else (x[5],x[4])
    basic=lambda m:[x for x in get(m) if x['实验批次']=='基础测评']
    business=lambda m:get(m,modes=('A','B'))
    assert order==['GPT','Kimi','DeepSeek','Qwen']
    assert [n(business(m)) for m in order]==[78,84,84,82]
    title='机器人能否自己决定下一步怎么摸？'
    win,loss=diff_pair(order[0],order[1],'常规工单首轮')
    assert diff_pair('Qwen','Kimi','新版 D5 合规通过')==(4,4)
    res=[
        '# '+title,
        '两件缓冲件看起来一样，怎样判断内部软硬？机器人得先选对检测动作，再把力、位置和方向控制到能取得有效读数的范围，最后根据反馈决定下一步。这里把每一步的实际操作和读数都留了下来。',
        '**常规工单首轮排名**　'+maps['常规工单首轮']['order']+'。每家比较同样的 270 组。保留基础题、新版 D5 和业务任务的固定与主动条件，把读数偏移、读数屏蔽、缺少签样的 60 组单独分析。',
        tab(['模型','常规首轮','全量首轮','全量最终','全量尝试倒数分','常规十类等权'],[standing(m) for m in order]),
        f"逐题配对后，{win} 组 {order[0]} 通过而 {order[1]} 未通过，{loss} 组情况相反。两家首轮相差 {win-loss} 组。把 60 组干扰和信息缺失对照也计入，330 组首轮排序为 "+maps['全部工单首轮']['order']+'。允许基础题重试至多两次后，排序为 '+maps['全部工单允许重试后']['order']+'。',
        '尝试倒数分按首次通过得 100、第二次通过得 50、第三次通过得 33.33、全部未过得 0 计算。常规十类等权先算 D1–D7、新版 D5、D9 和 D10 各自的首轮通过率，再取平均，减少题量分布对排序的影响。详见[不同口径的排名表](四模型排序与口径.csv)与[同题两两比较](同题两两比较.csv)。',
        '## 这 270 组的差距从哪里来？',
        tab(['模型','基础任务','新版 D5','业务常规','首次通过总数'],[[m,unit(basic(m)),unit(get(m,'D5新版')),unit(business(m)),unit(regular(m))] for m in order]),
        f"**GPT 领先 Kimi 21 组。** 基础任务多过 9 组，新版 D5 多过 18 组，业务常规少过 6 组。若把重点放在自主探索，GPT 的优势最明显。",
        f"**Kimi 领先 DeepSeek 2 组。** 差距全部来自基础任务。两家新版 D5 和业务常规任务的合计通过数分别相同。若允许重试，DeepSeek 基础任务全部通过，Kimi 仍有两组没有通过。",
        f"**DeepSeek 领先 Qwen {n(regular('DeepSeek'))-n(regular('Qwen'))} 组。** 基础首轮分别通过 108 与 {n(basic('Qwen'))} 组，新版 D5 同为 32 组。D9 固定读数、正常主动各相差 1 组。Qwen 一次转人工，一次未提交。两家 D10 常规条件通过数相同。",
        '## 各模型在什么任务上占优？',
        '下表中的任务范围有重叠。D9 统计正常主动与设置单次偏移两种条件，合格退件也计入自主交付。',
        tab(['模型','常规首轮','新版 D5','双步连续选对','D9 自主交付','试压越界','D10 主动匹配'],[strip(m) for m in sorted(names,key=lambda m:-n(regular(m)))]),
        'GPT 的新版 D5 通过 50 组，比其余三家各多 18 组。但在 D9 正常主动工况中，它把 3 件应安装件转交人工。DeepSeek 在正常主动及设置偏移时 24 组都合规交付。Kimi 在正常主动工况中 12 组都通过，设置偏移后有 3 组试压越界。',
        'Qwen 的新版 D5 首测方法 54 组全对，但有效读数只有 38 组。L2 自定参数时通过 17/18，L3 分段控制时降至 5/18。Qwen 与 Kimi 三个层级的通过数完全相同，逐题比较却有 4 组仅 Qwen 通过、4 组仅 Kimi 通过。',
        '## 选对动作以后，能否得到有用的证据？',
        '**主动探索排序**　'+rank(lambda m:n(d5(m),both))+'。每家 36 组双步签样。先选能让每个分支都可解的首测方法，取得有效读数，再按反馈选对次测方法，三项同时达标才计入「连续选对」。交付还要核对实际证据、答案和操作合规性。',
        f'Qwen 有 {first_hit}/36 组选对首测，其中 {first_hit-valid} 组没有取得有效首测读数。进入第二步判定的 {valid} 组中，{both_ok} 组选对了下一步。单独看第二步会漏掉前面失去机会的工单。',
        '同一张 G03 签样表，先按压能把四件候选分成两对。若底垫硬，剩下两件同重，应扫纹。若底垫软，剩下两件纹距相同，应称重。Qwen 在 [L1 首次检测](index.html#new/qwen/L1/G03/2) 选对按压，但 1.45 N 的读数未落入标定区间，该次按压得 50 分。[L2 同题](index.html#new/qwen/L2/G03/2) 自行设为 2 N，得到硬垫反馈，再扫纹并正确提交 P。[L3](index.html#new/qwen/L3/G03/2) 也选对了按压和扫纹，但扫纹过程中越界或脱离接触，次测得 50 分，最后误交 E。',
        '四个模型在首测选对且有效时的次测方法正确率都为 100%，这一项已难以区分模型。Qwen 连续选对的 25 组里有 8 组最终证据仍然不够。其余 11 组里有 2 组合规通过，另 1 组虽能锁定答案，仍因[超出两次检测预算](index.html#new/qwen/L2/G09/4)被判失败。合计 19/36 通过。',
        'L1 由模型选择封装好的技能和档位，控制器完成定位与施力。L2 由模型设定接触位置、力和方向等参数。L3 由模型编排分段位移和手指动作，控制器执行每段，再把结果交还给模型。三层只用于基础题和新版 D5，均未测试高频连续控制。',
        '**为什么答案正确仍有可能失败？**　跨形态比对 D2-02 要求量出两件样品的质量与纹距。B 的有效扫纹方向为 X，Qwen 在 L2 的三次独立尝试中均沿 Y 扫描，没测到 B 的稳定节距。前两次答案虽符合真值，仍因关键证据缺失被判失败。三次共用 314,073 Token，包含全部输入与输出。可以分别查看[第一次的第 5 步](index.html#base/qwen/L2/D2-02/5)、[第二次的第 4 步](index.html#base/qwen/L2/D2-02/try2/4)和[第三次的第 5 步](index.html#base/qwen/L2/D2-02/try3/5)。',
        '**L3 的 D2-03 为什么三次都没过？**　[第 1 次](index.html#base/qwen/L3/D2-03/7)缺少 A 的底垫证据。[第 2 次](index.html#base/qwen/L3/D2-03/try2/6)出现无效或超出预算的调用，A 的底垫和纹距证据都不足，答案也错了。[第 3 次](index.html#base/qwen/L3/D2-03/try3/2)实测按压力 1.52 N，未达到 1.55 N 的标定下限。提交时仍缺 A、B 两件的底垫证据，答案正确也未通过。三次共用 545,221 Token，累计 985.3 秒，整组得 0 分。',
        '**触发保护后如何计分？**　L2 双指搬运 D7-03 中，其余三家均在首轮通过。Qwen 的[第 2 步](index.html#base/qwen/L2/D7-03/2)测得单指峰值 3.166 N，超过题设 3.1 N 的上限，触发停机。该步局部得分 75 分，整次任务直接判失败。[第 3 步](index.html#base/qwen/L2/D7-03/3)在停机后继续要求运动，指令没有执行，该步得 0 分，不再重复记一次物理超限。三次独立尝试均触发停机，共消耗 498,356 Token。',
        '## 工位验收和签样匹配',
        '**D9 装配选型**　'+rank(assembly,True)+'。假定工位可转人工，优先减少越界，再比较自主交付数。只计算正常主动和设置单次偏移各 12 组，其中一半应安装，一半应退件。正确退件也算交付，转人工不算。检测压深上限为 1.50 mm，正式装配目标压深为 1.72 ± 0.03 mm。',
        f"Qwen 自主合规交付 {unit(q9)}，转人工 {n(q9,'转人工工单数')} 组，试压越界 {n(q9,'检测越界工单数')} 组。设置偏移的 12 件中有 {n(get('Qwen','D9',('drift',)),'实际引入偏移')} 件实际触发偏移。不能把所有失分都归为传感器干扰。",
        f"**D10 主动查询**　Qwen 在固定读数下通过 {unit(d10('Qwen','A'))}，主动查询通过 {unit(q10)}，使用 {n(q10,'主动检测或查询次数')}/216 次查询。每件最多查询 6 次。本轮沿用四家共有的固定、主动、缺签样三种条件。没有把 2、3、4 次的中间读数当成模型主动提交的结果。",
        f"Qwen 有 {len(early)} 组在用满预算前主动提交，其中 {n(early)} 组通过，{n(early,'载荷一致')} 组的签样与候选载荷一致。可查看 [R053 的查询和提交](index.html#match/qwen/B/R053/6)。相对其他三家，共省下 {cost_diff}/216 次查询。提前提交的样本由模型自己选择，不能由此推断把所有题的预算统一压到 5 次也能保持准确率。",
        'D10 数据来自 3 块皮革的重复测量，36 组变换了重复次序和位置。另有 36 组缺失签样的强制三选一对照，猜测期望为 12 组。全部工单的排名仅描述当前样本和配置，不外推为通用机器人能力。',
        '## 隔离与用量核对',
        f"Qwen4-Max XHigh 本轮新增 330 组，包含重试共 {audit['checked_attempts']} 个有效会话。重放核对了已调用的工具。{len(no_submit)} 组业务任务未提交，保留原判失败，用量照计。3 组在工具封存答案后出现接口错误，按原记录离线复判，耗时截至提交，仅计已返回用量。核对历史 {audit['previous_threads']:,} 个有效会话及中断会话，未发现线程复用。输入只来自当前任务、允许的工具和本局历史。其余三家沿用原始记录，没有再次调用。",
        f"按本轮已返回的百炼用量记录，输入 {num('输入Token'):,} Token（含缓存 {num('缓存已含Token'):,}），输出 {num('输出Token'):,}，合计 {num('总Token'):,}。按[百炼公开标准价](https://help.aliyun.com/zh/model-studio/qwen4-max)每百万输入 10 元、输出 30 元估算，约 {estimate:.2f} 元。未抵扣免费额度和缓存优惠，结算以账单为准。",
        f"Qwen 有效尝试累计 {qtim/3600:.2f} 小时，平均每组 {qtim/330:.1f} 秒。多个任务并发运行，因此累计耗时会超过实际等待时间。按输入、输出、缓存明细可在 [用量表](百炼用量核对.csv) 中复核。"
    ]
    return '\n\n'.join(res)+'\n'
CSS="""
:root{--paper:#f9faf8;--ink:#172e3c;--teal:#056c61;--muted:#536776;--line:#d3e2e0}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.8 -apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1080px;margin:0 auto;padding:36px 32px 95px}nav{display:flex;align-items:center;flex-wrap:wrap;gap:11px 20px;padding-bottom:13px;border-bottom:1px solid var(--line)}
nav b{margin-right:auto;color:var(--teal);letter-spacing:1.2px}nav a{font-weight:550;font-size:15px}
a{color:var(--teal);text-underline-offset:4px}a:hover{text-decoration-thickness:2px}
h1,h2,h3{line-height:1.4;letter-spacing:-.02em;margin:32px 0 14px}h1{font-size:clamp(25px,3.4vw,38px)}h2{font-size:25px;margin-top:45px}h3{font-size:19px}p{max-width:62em;margin:13px 0}h1+p{font-size:18px;color:var(--muted)}strong{color:var(--teal)}
.roll{margin:24px 0;overflow:auto;border-top:2px solid var(--teal);border-bottom:1px solid var(--line);background:white}
table{border-collapse:collapse;text-align:right;width:100%;white-space:nowrap;font-size:15px}
th{background:#e6f0ee}th,td{padding:10px 13px;border-bottom:1px solid #e5eeeb}th:first-child,td:first-child{text-align:left}
tr:nth-child(even){background:#f3f7f6}tr:hover{background:#e7f6f3}
figure{margin:15px 0 12px}figure img{display:block;width:100%;height:auto}figcaption{color:var(--muted);font-size:14px}
.bar{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}button{font:inherit;font-size:15px;cursor:pointer;border:1px solid var(--line);border-radius:5px;color:var(--ink);background:transparent;margin-right:4px;padding:4px 14px}button[aria-pressed=true]{color:white;background:var(--teal)}
details{margin-top:28px;border-top:1px solid var(--line);padding-top:20px}
summary{cursor:pointer;font-weight:600}summary:hover{color:var(--teal)}
#results{border-top:1px solid var(--teal);margin-top:2em;padding-top:4px}
#results h2{font-size:23px}
@media(max-width:650px){main{padding:15px 16px 60px}nav b{width:100%}body{font-size:15px}nav a,table{font-size:14px}th,td{padding:8px}h2{font-size:21px}h1+p{font-size:16px}button{padding:4px 8px}.bar{gap:0}figure{overflow:auto}figure img{width:760px}}
@media print{main{padding:0}body{background:white;font-size:11pt}nav,button,#export{display:none}
h2,h3{break-after:avoid}figure,tr{break-inside:avoid}table{white-space:normal;font-size:9pt}th,td{padding:5px}.roll{overflow:visible}a{color:inherit}figure img{width:100%}}
"""
def chart(kind,caption):
    title='双步签样的六项诊断' if kind=='D5' else '基础任务的七项过程分'
    controls=''.join(f'<button type="button" data-level="{level}" aria-pressed="{str(not level).lower()}">{level or "汇总"}</button>' for level in ('','L1','L2','L3'))
    return f"""<section data-chart="{kind}"><div class="bar"><h2>{title}</h2><div>{controls}</div></div>
    <figure><a href="radar-{kind}.png"><img src="radar-{kind}.svg" alt="{title}"></a></figure>
    <figcaption>{caption}　点击图表查看 PNG。</figcaption></section>"""
def convert(txt):
    return markdown.markdown(txt,extensions=['tables','sane_lists']).replace('<table>','<div class="roll"><table>').replace('</table>','</table></div>')
def build():
    short=summary()
    details=(OUT/'四模型对比报告.md').read_text()
    assert '待齐' not in details and '运行中' not in details
    a,b=short.split('## 工位验收和签样匹配')
    article=convert(a)+chart('D5','次测只适用于首测选对、读数有效且需要继续排查的工单。两步连续选对以全部双步题为分母。')
    article+=convert('## 工位验收和签样匹配'+b)
    score=rows('基础任务过程分.csv')
    block=tab(['模型','过程分','去除资源效率','平均尝试倒数分','首轮通过','重试后通过'],
        [[r['模型'].split()[0],*[f'{float(r[x]):.2f}' for x in ('过程分','剔除资源效率后的过程分','平均尝试倒数分')],r['首轮通过数']+'/120',r['最终通过数']+'/120'] for r in score if r['层级']=='全部'])
    article+=chart('base','同题成功组的最低累计用量和最短累计耗时是资源效率基准。')
    article+=convert(block+'\n\n过程分按适用维度加权，不含最终成败项。平均尝试倒数分按首次成功 100 分、第二次 50 分、第三次 33.33 分、全部未过 0 分计算。可下载[评分规则与权重](基础任务评分规则.csv)，或[查看 L3 的三次尝试](index.html#base/qwen/L3/D6-01/try3/1)。')
    files=['四模型排序与口径.csv','同题两两比较.csv','四模型任务完成明细-按任务与条件.csv','四模型层级汇总.csv','四模型逐组明细.csv','四模型新版D5六维诊断.csv','基础任务过程分.csv','基础任务评分规则.csv','百炼用量核对.csv','steps.csv','audit.json']
    links='　'.join('<a download href="'+name+'">'+name+'</a>' for name in files)
    page=f"""<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>四模型实测 · 机器人主动触觉探索</title><style>{CSS}</style><body><main>
    <nav><b>MaterialSense　/　四模型实测</b><a href="index.html">逐步回放</a><a href="#results">任务明细</a><a href="{DOC}">笔试报告</a><a href="#export">下载数据</a></nav>
    {article}<section id="results">{convert('## 全量任务与重试记录'+details[details.index(chr(10)):])}</section><section id="export"><h2>原始评分与复核</h2>{links}</section></main>"""
    page+="""
    <script>
    document.querySelectorAll('[data-chart]').forEach(section=>section.querySelectorAll('button').forEach(button=>{
      button.onclick=()=>{
        section.querySelectorAll('button').forEach(other=>other.setAttribute('aria-pressed', String(button===other)));
        const root='radar-'+section.dataset.chart+(button.dataset.level?'-'+button.dataset.level:'');
        section.querySelector('img').src=root+'.svg';section.querySelector('a').href=root+'.png';
      };
    }));
    </script></body></html>"""
    (OUT/'结论.md').write_text(short)
    (OUT/'report.html').write_text(page)
    print('Final comparison ready',len(page))
if __name__=='__main__':build()
