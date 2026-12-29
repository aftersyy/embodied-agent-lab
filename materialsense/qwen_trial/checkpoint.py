"""Offline, recoverable checkpoint. Never sends requests or guesses unresolved outcomes."""
from .bundle import collect,DISALLOWED,checksum,SUB,FILES
from .progress import OUT,progress,price
import zipfile,json,csv,io
from collections import Counter
def write():
    audit=json.loads((OUT/'audit.json').read_text())
    assert audit['ok'] and audit['totals']['goals']['verified']==54
    full,totals,workers,bad=progress()
    assert workers==0 and full['done']==audit['verified']<330
    with (OUT/'四模型逐组明细.csv').open(encoding='utf-8-sig') as f:rr=list(csv.DictReader(f))
    q=[r for r in rr if r['模型'].startswith('Qwen')]
    complete=[r for r in q if r['已结案']=='1']
    assert len(complete)==full['done']
    remain=[r for r in q if r['已结案']!='1']
    group=['L1','L2','L3','D5新版','D9','D10']
    check=io.StringIO(newline='')
    w=csv.writer(check)
    w.writerow(['任务批次','已结案','计划','首轮通过数（仅已结案）','最终通过数（仅已结案）','已结案用量Token','已结案累计秒','剩余组数','未结案编号'])
    for k in group:
        rs=[x for x in q if (x['层级'] if x['实验批次']=='基础测评' else x['任务'])==k]
        yes=[x for x in rs if x['已结案']=='1']
        w.writerow([('基础 '+k if k[0]=='L' else k),len(yes),len(rs),sum(int(x['首次通过数']) for x in yes),sum(int(x['最终通过数']) for x in yes),sum(int(x['合计Token']) for x in yes),round(sum(float(x['累计秒']) for x in yes),3),len(rs)-len(yes),'、'.join(x['工单'] for x in rs if x['已结案']!='1')])
    fname='中断检查点-待续测.csv'
    (OUT/fname).write_text(check.getvalue(),encoding='utf-8-sig')
    services,media=collect(False)
    assert len(services['events.jsonl'].splitlines())==audit['checked_attempts']+1019
    assert len(complete)+len(remain)==330
    for file in [*FILES,'audit.json',fname,'四模型对比报告.md',*[p.name for p in OUT.glob('radar-D5*.png')]]:
        f=OUT/file
        b=f.read_bytes()
        if f.suffix!='.png':assert not DISALLOWED.search(b)
        services[f.name]=b
    name='阶段结果-新版D5.md'
    text=f"""# 机器人主动触觉探索 · 四模型阶段记录

Qwen4-Max XHigh 本轮已结案 {len(complete)}/330 组。百炼因账户欠费暂停服务，保留已结案记录，剩余 {len(remain)} 组暂不判分。当前不能给出四模型全量排名。前三款模型沿用此前封存记录。核对 {audit['checked_attempts']} 个 Qwen 有效尝试的隔离与计量，与历史 {audit['previous_threads']} 个有效会话未发生线程复用。

[四模型逐步回放](index.html) · [任务完成明细](四模型任务完成明细-按任务与条件.csv) · [剩余工单]({fname}) · [完整步骤](steps.csv)

## 哪些动作是模型自己选出来的？

新版 D5 已全部完成。每家有 18 组单步题、36 组双步签样题。模型只看目标、工具说明和本局反馈，自己决定称重、按压还是扫纹。双步题需要先选能保证全部分支可解的方法，取得有效首测读数，再根据反馈选对次测。按这三项同时达标的组数排序，GPT 32/36 ＞ Qwen 25/36 ＞ DeepSeek 23/36 ＞ Kimi 20/36。

![四模型双步签样雷达图](radar-D5.png)

| 模型 | L1 选技能 | L2 定参数 | L3 编排分段动作 | 新版 D5 合规通过 | 累计 Token | 累计秒 |
|---|---:|---:|---:|---:|---:|---:|
"""
    for m in ['GPT','Qwen','DeepSeek','Kimi']:
        g=[r for r in rr if r['模型'].startswith(m) and r['任务']=='D5新版']
        assert len(g)==54 and all(r['已结案']=='1' for r in g)
        values=[str(sum(int(x['首次通过数']) for x in g if x['层级']==k))+'/18' for k in group[:3]]
        text+='| '+ ' | '.join([g[0]['模型'],*values,str(sum(int(x['首次通过数']) for x in g))+'/54',f"{sum(int(x['合计Token']) for x in g):,}",f"{sum(float(x['累计秒']) for x in g):,.2f}"])+' |\n'
    text+=f"""
Qwen 54 组的首测方法全选对，仅 38 组拿到有效首测读数。L2 通过 17/18，L3 通过 5/18。四家在首测方法正确且有效之后的次测方法正确率均为 100%，该条件比例已经无法拉开差距。

以 G03 为例，[L1 选对了按压](index.html#new/qwen/L1/G03/2)，1.45 N 未落入标定区间。[L2 设定 2 N](index.html#new/qwen/L2/G03/2)，检测出硬垫后扫纹，正确提交 P。[L3 两次方法都对](index.html#new/qwen/L3/G03/2)，但扫纹越界或脱离接触，最后误交 E。

## 用量与状态

百炼已有回执的用量为 {full['total']:,} Token，含输入 {full['input']:,}（其中缓存 {full['cached']:,}）和输出 {full['output']:,}。其中，已结案工单共 {sum(int(r['合计Token']) for r in complete):,}，待重试工单中已结束的有效尝试共 {sum(int(r['合计Token'] or 0) for r in remain):,}，未提交即中断的请求共 {full['interrupted']:,}。按北京站每百万输入 10 元、输出 30 元的[公开标准价](https://help.aliyun.com/zh/model-studio/qwen4-max)估算约 {price(full):.2f} 元，免费额度、折扣及实际结算以账号账单为准。不能按步骤重复加总整局用量。

D9 两张工单 V4-0333 和 V4-0343 中模型正常结束回合但未调用工具或提交，维持失败和原始用量，在步骤表标作步骤 0。服务中断导致的未完成会话与此分开处理，不计作模型失败。

L3/D1-04 第二次、V4-0791、V4-0800 的答案在接口报错前已经由工具封存。保留提交原件，以原裁判离线复核。上述 3 次的耗时统计到提交，Token 只取已返回的用量回执。

压缩包应完整解压，双击 index.html 可回放，四模型未齐的部分仅作进度核对。每局 JSON 记录位于 events.jsonl，不含密钥和内部推理。
"""
    (OUT/name).write_text(text)
    services[name]=text.encode()
    dest=OUT/'MaterialSense-四模型阶段结果.zip'
    with zipfile.ZipFile(dest.with_suffix('.tmp'),'w',compression=zipfile.ZIP_DEFLATED) as z:
        for k,b in services.items():z.writestr(SUB+k,b)
        for k,p in media.items():z.write(p,SUB+k,compress_type=zipfile.ZIP_STORED)
    with zipfile.ZipFile(dest.with_suffix('.tmp')) as z:assert not z.testzip()
    dest.with_suffix('.tmp').replace(dest)
    print('verified',len(rr),len(complete),len(remain),full['total'],price(full),dest.stat().st_size)
if __name__=='__main__':write()
