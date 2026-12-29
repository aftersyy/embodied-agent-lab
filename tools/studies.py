"""Read the published trials, keep the matched denominators and create the task viewer."""
from collections import defaultdict
from pathlib import Path
import csv
import json
from media_check import playback_time

ROOT=Path(__file__).resolve().parents[1]
DOCS=ROOT/'docs'
TRIALS=ROOT/'materialsense/data'
DEMOS=DOCS/'media/tasks'
# The keys identify actual first attempts, not the best attempts.
EXAMPLES=[
    ('d1','D1','L1/D1-01',0),('d2','D2','L2/D2-02',0),('d3','D3','L2/D3-06',2),
    ('d4','D4','L1/D4-01',0),('d5','D5','L1/D5-01',0),('d6','D6','L1/D6-01',0),
    ('d7','D7','L3/D7-03',2),('goals','D5新版','L2/G03',0),
    ('d9','D9','V4-0695',2),('d10','D10','V4-0213',3)]
ARTIFACT=DOCS/'data/workbench.js'
CONTROLS={'单次偏移','屏蔽读数','缺失签样'}


def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def motion(h):
    return DOCS/'motion'/h[:2]/(h+'.mp4')


def records():
    text=(DOCS/'reports/logs.html').read_text(encoding='utf-8')
    return json.loads(text.split('id="data">',1)[1].split('</script>',1)[0])


def value_label(v,a):
    status=v['status']
    state=v.get('state',{})
    if status=='sealed':
        if 'decision' in a:
            return ('转交人工',f"剩余 {v['remaining']} 次检测") if a['decision']=='refer' else ('决定装配',f"{a['set_N']} N  ·  另报 2.60 N 下 {a['pred_mm']} mm")
        return ('提交',str(v.get('answer') or a.get('slot')))
    if status=='prior_recorded':
        return ('外观初判','轻 · L' if v['prediction']=='L' else '重 · W')
    if 'slot' in v:
        return (v['slot']+' · '+v['axis']+' 向',f"阻力比 {v['ratio']:.2f}")
    if 'pitch_mm' in v:
        return ('横扫验纹',f"纹距 {v['pitch_mm']:g} mm")
    if 'force_N' in v:
        return (f"试压 {v['force_N']:.2f} N",f"压入 {v['depth_mm']:.3f} mm")
    if v.get('mode')=='press':
        return (f"{v['site']} · 按压",f"{v['hold_N']:g} N  ·  {v['depth_mm']:.3f} mm")
    if v.get('mode')=='scan':
        distance=v.get('interval_mm')
        return (v['site']+' · 扫纹',f"纹距 {distance:.2f} mm" if distance is not None else '未取得有效纹距')
    if v.get('mass_g') is not None:
        return (v.get('site','托盘')+' · 称重',f"{v['mass_g']:g} g")
    if status=='safety_stop':
        return ('超力停机', f"峰值 {state['peak_N']:.3f} N")
    if status=='delivered':
        return ('放置并撤回',f"误差 {v['error_mm']:g} mm · 峰值 {state['peak_N']:g} N")
    if status=='observed':
        obj=state['object_xyz_mm']
        return ('搬运至目标上方' if obj[0]<-35 and obj[2]>15 else '放低并松开' if obj[0]<-35 else '提起' if obj[2]>15 else '收指夹持',
                f"离台 {abs(obj[2]):.2f} mm · 峰值 {state['peak_N']:g} N")
    raise ValueError((v,a))


def extract(check=True):
    trials=rows(TRIALS/'四模型逐组明细.csv')
    rec,pool,models,_=records()
    assert len(trials)==len(rec)==1320
    examples=[]
    for slug,task,code,initial in EXAMPLES:
        selected=[(i,r) for i,r in enumerate(rec) if r['code']==code]
        assert [r['m'] for _,r in selected]==list(range(4))
        assert all(r['t']==task for _,r in selected)
        sample=selected[0][1]
        demo=dict(id=slug,code=code,qid=sample['qid'],task=task,name=sample['name'],initial=initial,models=[])
        prompt=json.loads(pool[sample['steps'][0]['input']])['prompt']
        demo['prompt']=json.loads(prompt)['task'] if task in ('D9','D10') else prompt
        for index,trial in selected:
            elapsed=0
            events=[]
            diagram=task in ('D9','D10')
            for step in trial['steps']:
                if step['tr']!=1 or step['tool']=='observe':
                    continue
                v=json.loads(pool[step['receipt']])
                a=json.loads(step['arg'])
                label,value=value_label(v,a)
                event=dict(n=step['n'],label=label,value=value,why=step['why'],at=round(elapsed,3),
                           score=round(step['score'],1) if step['score'] is not None else None)
                if 'clip' in step:
                    event['clip']=step['clip']
                    elapsed+=playback_time(motion(step['clip']))
                elif diagram:
                    event['reading']={k:v[k] for k in ['slot','axis','ratio','force_N','depth_mm','pitch_mm'] if k in v}
                    elapsed+=1.8
                elif step['tool']=='submit':
                    event['at']=round(elapsed-.12,3)
                elif step['tool']=='prior':
                    event['at']=0
                else:
                    raise ValueError((code,step['n']))
                events.append(event)
            if task=='D3':
                # First show the prior prediction before moving to the single weighing.
                events[1]['at']=.65
            video=slug+'-'+str(trial['m'])
            demo['models'].append(dict(idx=index,ok=trial['first'],video=video,
                duration=round(elapsed,3),events=events,reason=trials[index]['首轮原因']))
            if check:
                assert abs(playback_time(DEMOS/(video+'.mp4'))-elapsed)<.06,video
                assert (DEMOS/(video+'.jpg')).stat().st_size>1000
        examples.append(demo)
    def total(group,col='首次通过数'):
        return sum(int(row[col]) for row in group)
    by_model=[]
    per_task=defaultdict(list)
    for model in models:
        group=[r for r in trials if r['模型']==model]
        regular=[r for r in group if r['条件'] not in CONTROLS]
        assert len(regular)==270
        for slug,task,code,initial in EXAMPLES:
            g=[r for r in regular if r['任务']==task]
            per_task[slug].append([total(g),len(g)])
        mode=[]
        for key in ['固定读数','正常主动','单次偏移','屏蔽读数','固定读数','主动查询','缺失签样']:
            mod='D9' if len(mode)<4 else 'D10'
            rr=[r for r in group if r['任务']==mod and r['条件']==key]
            mode.append([total(rr),len(rr),total(rr,'主动检测或查询次数')])
        d5=[r for r in regular if r['任务']=='D5新版']
        double=[r for r in d5 if r['条件']=='双步签样']
        working=[r for r in double if int(r['D5首轮·首测方法正确']) and int(r['D5首轮·首测读数有效'])]
        passage=[total(d5,'D5首轮·首测方法正确'),total(d5,'D5首轮·首测读数有效'),
                 total(working,'D5首轮·条件次测正确'),len(working),total(double)]
        by_model.append(dict(phase=passage,mode=mode,control=total(group)-total(regular),
                             d9Refer=total([r for r in regular if r['任务']=='D9'],'转人工工单数')))
    assert [x['phase'] for x in by_model]==[[54,49,32,32,33],[45,41,20,20,19],[53,36,23,23,20],[54,38,25,25,19]]
    assert [x['mode'][1][2] for x in by_model]==[25,28,30,29]
    assert [x['mode'][5][2] for x in by_model]==[216,216,216,212]
    assert [x['d9Refer'] for x in by_model]==[8,0,0,1]
    for demo in examples:
        demo['counts']=per_task[demo['id']]
    # Feedback is evaluated only on the same 17 two-action tasks.
    groups=defaultdict(list)
    for i,row in enumerate(trials):
        if row['任务']=='D5新版' and row['条件']=='双步签样':
            groups[row['工单']].append(row)
    common=[g for g in groups.values() if total(g,'D5首轮·首测方法正确')==total(g,'D5首轮·首测读数有效')==4]
    assert len(common)==17
    outcomes=[sum(int(g[m]['首次通过数']) for g in common) for m in range(4)]
    assert outcomes==[17,11,12,12]
    regular_by_model=[{r['工单']: int(r['首次通过数']) for r in trials
                       if r['模型']==model and r['条件'] not in CONTROLS} for model in models]
    pairs=[]
    for left in regular_by_model:
        series=[]
        for right in regular_by_model:
            assert left.keys()==right.keys() and len(left)==270
            counts=[0,0,0,0]  # both, only left, only right, neither
            for code,a in left.items():
                counts[3-2*a-right[code]]+=1
            series.append(counts)
        pairs.append(series)
    assert pairs[0][1]==[207,40,19,4] and pairs[1][2]==[212,14,12,32]
    orders=[]
    for start in range(0,len(rec),4):
        chunk=rec[start:start+4]
        assert all(c['m']==i and c['code']==chunk[0]['code'] for i,c in enumerate(chunk))
        if chunk[0]['cond'] not in CONTROLS:
            key=chunk[0]['t']+' · '+chunk[0]['code'] if start<696 else chunk[0]['t']+' · '+chunk[0]['qid']+' · '+chunk[0]['cond']
            orders.append([start,key,*[c['first'] for c in chunk]])
    assert len(orders)==270
    return dict(examples=examples,models=by_model,feedback=outcomes,pairs=pairs,orders=orders)


def verify_studies(write=False):
    assert all((DEMOS/f"input-{i}.jpg").is_file() for i in range(8))
    content='window.workbench = '+json.dumps(extract(),ensure_ascii=False,separators=(',',':'))+';\n'
    if write:
        ARTIFACT.write_text(content,encoding='utf-8')
    assert ARTIFACT.read_text(encoding='utf-8')==content
    print('RUA    10 task families / 40 first-attempt examples, matched events and video lengths')


if __name__=='__main__':
    import sys
    verify_studies('--write' in sys.argv)
