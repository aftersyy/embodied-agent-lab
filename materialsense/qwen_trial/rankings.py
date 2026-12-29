"""Compute alternative descriptive rankings from paired cases, with no extra model calls."""
import csv
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from collections import defaultdict
from statistics import mean
OUT=Path(__file__).resolve().parents[1]/'output/benchmark/qwen-full'
M=('GPT','DeepSeek','Kimi','Qwen')
def profile(data):
    by={m:[r for r in data if r['模型'].startswith(m)] for m in M}
    assert all(len(s)==330 and all(x['已结案']=='1' for x in s) for s in by.values())
    def regular(r):return r['模式'] in ('','A','B')
    def sel(m,cond):
        rows={(x['实验批次'],x['工单']):x for x in by[m] if cond(x)}
        assert len(rows)==sum(map(cond,by[m]))
        return rows
    options=[
        ('常规工单首轮',regular,'首次通过数',270),
        ('全部工单首轮',lambda r: True,'首次通过数',330),
        ('全部工单允许重试后',lambda r: True,'最终通过数',330),
        ('全部工单按尝试倒数',lambda r:True,'倒数',330),
        ('常规任务十类等权',regular,'等权',270),
        ('基础首轮',lambda r:r['实验批次']=='基础测评','首次通过数',120),
        ('新版 D5 合规通过',lambda r:r['任务']=='D5新版','首次通过数',54),
        ('新版 D5 连续选对',lambda r:r['任务']=='D5新版' and r['条件']=='双步签样','D5首轮·连续选对',36),
        ('D9 主动及偏移自主交付',lambda r:r['任务']=='D9' and r['模式'] in ('B','drift'),'首次通过数',24),
        ('D10 主动匹配',lambda r:r['任务']=='D10' and r['模式']=='B','首次通过数',36)]
    def val(r,col):
        if col=='倒数':
            return Fraction(int(r['最终通过数']),int(r['有效尝试次数']))
        return int(r[col])
    all_values=[];pairs=[];readable={}
    for key,fn,col,count in options:
        blocks={m:sel(m,fn) for m in M}
        nums={}
        for m,block in blocks.items():
            assert len(block)==count
            if col=='等权':
                pools=defaultdict(list)
                for x in block.values():pools[x['任务']].append(int(x['首次通过数']))
                assert set(pools)=={'D1','D2','D3','D4','D5','D6','D7','D5新版','D9','D10'}
                nums[m]=sum(Fraction(sum(s),len(s)) for s in pools.values())/10
            else:nums[m]=Fraction(sum(val(x,col) for x in block.values()),count)
        ranking=' ＞ '.join(' ＝ '.join(m for m in M if nums[m]==v) for v in sorted(set(nums.values()),reverse=True))
        for m in M:
            num=nums[m]
            records=[key,by[m][0]['模型'],count,1+sum(int(num<n) for n in nums.values()),round(float(100*num),3),int(num*count) if col not in ('等权','倒数') else '',ranking]
            all_values.append(records)
        readable[key]={'order':ranking,'pct':{m:f'{float(nums[m]*100):.1f}%' for m in M}}
        if col in ('等权','倒数'):continue
        for a,b in combinations(M,2):
            x,y=blocks[a],blocks[b]
            assert set(x)==set(y)
            p=q=u=v=0
            for k in x:
                ma,mb=val(x[k],col),val(y[k],col)
                p+=ma and not mb;q+=mb and not ma;u+=ma and mb;v+=not ma and not mb
            assert p+q+u+v==count and p-q==(nums[a]-nums[b])*count
            pairs.append([key,a,b,count,p,q,u,v,p-q])
    return readable,all_values,pairs

def publish():
    with (OUT/'四模型逐组明细.csv').open(encoding='utf-8-sig') as f:
        readable,values,pairs=profile(list(csv.DictReader(f)))
    for name,header,rows in [('四模型排序与口径.csv',['统计范围','模型','组数','名次','得分（百分制）','通过或命中组数','排序'],values),('同题两两比较.csv',['统计范围','模型甲','模型乙','配对组数','仅甲通过或命中','仅乙通过或命中','双方达标','双方未达标','甲净胜组数'],pairs)]:
        with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(header);w.writerows(rows)
    for k,v in readable.items():print(k,v['order'],v['pct'])
if __name__=='__main__':publish()
