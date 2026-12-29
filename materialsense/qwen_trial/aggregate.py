"""Run only after the benchmark. Reproduce the original rubric and compare all four models."""
import csv
import json
from collections import Counter,defaultdict
from statistics import mean
from pathlib import Path
from math import isclose
from .progress import OUT,progress,price
from .summary import FAMILIES,SHORT
from trio.compare import aggregate,collect,CASES,TASK_NAMES,LEVELS,SOURCES,score,episode
from trio.plan import OUTPUT

def score_base(hist=False):
    families={k:v for k,v in FAMILIES.items() if k!='qwen' or not hist}
    roots={**SOURCES,'qwen':OUT/'base'/'raw'}
    data=collect(CASES,False,score_attempt=episode,sources={k:roots[k] for k in families},titles=families,names={key:TASK_NAMES[key[:2]] for key in CASES})
    scores={}
    for fam,title in families.items():
        blocks=data['score'][fam]
        for level,rec in blocks.items():
            rec['noCostProcess']=sum(score.AXES[k][1]*v for k,v in rec['axes'].items() if k not in 'ER') / sum(score.AXES[k][1] for k in rec['axes'] if k not in 'ER')
        all_groups=aggregate(list(blocks.values()))
        all_groups['noCostProcess']=mean(x['noCostProcess'] for x in blocks.values())
        scores[fam]={'全部':all_groups,**blocks}
    assert len(data['units'])==120*len(families)
    if hist:
        old=json.loads((OUTPUT/'comparison.json').read_text())
        for f in families:
            for k in ['process','total','decision','noCostProcess','first','attempts','tokens','seconds']:
                assert isclose(old['averages'][f][k],scores[f]['全部'][k],abs_tol=.00001),(f,k)
        print('Reproduced three-model historical scoring')
    return scores

def save_table(file,headers,rows):
    path=OUT/file
    with path.with_suffix('.new').open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.writer(handle)
        writer.writerow(headers)
        for row in rows:
            assert len(row)==len(headers)
            writer.writerow([round(x,5) if isinstance(x,float) else x for x in row])
    path.with_suffix('.new').replace(path)

def compare():
    old=score_base(True)
    scores=score_base()
    data=[]
    for fam,row in scores.items():
        for level,g in row.items():
            if fam in old:
                for k in ['first','ok','attempts','tokens','seconds','noCostProcess','decision']:
                    assert isclose(g[k],old[fam][level][k],abs_tol=.00001)
            data.append([FAMILIES[fam],level,*[g[k] for k in ['first','ok','n','attempts','process','noCostProcess','total','decision','rate','unsafe','tokens','input','cached','output','seconds']],*[g['axes'].get(k) for k in score.AXES]])
    save_table('基础任务过程分.csv',['模型','层级','首轮通过数','最终通过数','任务组数','有效尝试数','过程分','剔除资源效率后的过程分','综合分','仅决策','平均尝试倒数分','停机次数','总Token','输入Token','含在输入中的缓存Token','输出Token','累计秒',*[v[0] for v in score.AXES.values()]],data)
    rules=json.loads((OUTPUT/'comparison.json').read_text())['rules']
    save_table('基础任务评分规则.csv',['代码','维度','维度权重','子项','适用条件','规则'],[[k,*score.AXES[k[0]],*r] for k,r in rules.items()])
    (OUT/'process.json').write_text(json.dumps({'scores':scores,'axes':score.AXES,'rule':rules},ensure_ascii=False,indent=1))
    for f,a in scores.items():
        x=a['全部']
        print(f,*(round(x[k],3) for k in ('process','noCostProcess','decision','total')))
    return scores

def meter():
    with (OUT/'四模型逐组明细.csv').open(encoding='utf-8-sig') as fp:
        rows=[x for x in csv.DictReader(fp) if x['模型']==FAMILIES['qwen']]
    assert len(rows)==330 and all(int(r['已结案'])==1 for r in rows)
    total,by,_,bad=progress()
    assert not bad and total['done']==330
    for name,field in [('input','输入Token'),('output','输出Token'),('total','合计Token'),('cached','缓存输入Token')]:
        assert total[name]==sum(int(r[field]) for r in rows)+sum(json.loads(l)[name] for f in OUT.glob('*/infrastructure/**/usage.jsonl') for l in f.read_text().splitlines())
    buckets=defaultdict(list)
    for row in rows:
        k=row['任务']
        buckets[(k,row['层级'] or row['条件'])].append(row)
    process=[]
    def make(label,mode,rs):
        i,o,c,n,s,t=[sum(float(r[k]) for r in rs) for k in ['输入Token','输出Token','缓存输入Token','合计Token','累计秒','有效尝试次数']]
        return [label,mode,len(rs),int(t),int(i),int(c),int(o),int(n),round(s,3),round((i*10+o*30)/1e6,6)]
    for (k,m),rs in buckets.items():process.append(make(k,m,rs))
    process.append(make('封存样本合计','含有效重试',rows))
    if total['interrupted']:
        p=process[-1]
        process.append(['未完成的请求','单独列示有回执部分',0,0,total['input']-p[4],total['cached']-p[5],total['output']-p[6],total['interrupted'],None,price(total)-p[9]])
    save_table('百炼用量核对.csv',['批次','条件','组数','有效尝试数','输入Token','缓存已含Token','输出Token','总Token','试验累计秒','按未折扣价估算元'],process)
    return total

if __name__=='__main__':
    import sys
    if '--historical' in sys.argv:
        score_base(True)
    else:
        compare()
        print('meter',meter())
