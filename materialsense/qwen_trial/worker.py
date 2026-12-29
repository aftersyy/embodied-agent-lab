"""Full MaterialSense replication. Each attempt has a fresh temporary Codex profile."""
import fcntl
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path
from kimi_trial.isolation import Failure,ReplayGate,check_pins
from kimi_trial.run import execute,simulator,trial
from materials_v2 import run
from d5_goals import bank
from d5_goals.adapter import episode
from pilot_v4 import protocol as proto, worker as pilot
from pilot_v4.resilient import metered
from trio.plan import ROOT,TASKS,PINS,LEVELS
from .transport import ENGINE,provide
OUT=ROOT/"output/benchmark/qwen-full"
GOALS=bank()
def restrict():
    root=OUT.parent.resolve()
    allowed={(proto.V4/k).resolve() for k in ('plan/pilot.csv','assembly/board.jpg','assembly/observations.json','leather/records.json')}
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(root) and not any(p.is_relative_to(OUT/k) for k in ('goals','base','pilot')) and p not in allowed:
                raise Failure('External history is blocked')
    sys.addaudithook(guard)

def save_error(t,e):
    reason=getattr(t,'issue',None) or (str(e) if isinstance(e,Failure) else type(e).__name__)
    t.record("infrastructure",reason=reason)
    print("HOLD",reason,len(t.steps),len(getattr(t,'metrics',[])),flush=True)
    if reason=='HTTP authorization':(OUT/'RELEASE').touch()

def physical(section,lev,key,send):
    r=OUT/section
    for num in range(1,4 if section=='base' else 2):
        path=r/'raw'/lev/key/str(num)
        if path.exists():
            obj=run.read(path/'trace.json') if (path/'trace.json').exists() else {}
            if obj.get('status')=='done':
                assert obj['runtime']['model']==ENGINE[0] and obj['runtime']['effort']==ENGINE[1]
                if obj['grade']['correct']:return
                continue
            if any(s['reply']['status']=='sealed' for s in obj.get('steps',[])):raise Failure('sealed; inspect')
            archive=r/'infrastructure'/lev/key
            archive.mkdir(parents=True,exist_ok=True)
            path.rename(archive/(str(num)+'-'+str(time.time_ns())))
        with simulator() as rig:
            if section=='base':
                t=trial(r/'raw',lev,key,num,rig)
                t.protocol_path=PINS
            else:
                t=episode(r/'raw',GOALS[key],lev,rig)
            t.engine=ENGINE
            t.gate_type=ReplayGate
            print('START',section,lev,key,num,flush=True)
            try:
                execute(t,send)
                check_pins(t)
                checks=[json.loads(line) for line in (path/'context-checks.jsonl').read_text().splitlines()]
                assert len(checks)==len(t.metrics)>0 and all(v['accepted'] and v['thread_sha256']==t.runtime['thread_sha256'] and v['model']==ENGINE[0] and v['effort']==ENGINE[1] for v in checks)
            except Exception as e:
                save_error(t,e)
                if t.status!='done':t.status='error';t.save()
                raise
            print('DONE',section,lev,key,num,t.result['correct'],len(t.steps),t.runtime['tokens']['totalTokens'],t.elapsed(),flush=True)
            if t.result['correct']:return

def business(row,send):
    root=OUT/'pilot'
    slot=row['slot']
    path=root/'sessions'/slot
    dest=root/'runs'/(slot+'.json')
    if dest.exists():return
    if path.exists():
        if (path/'result.tmp').exists():
            obj=run.read(path/'result.tmp')
            assert obj['runtime']['model']==ENGINE[0] and obj['slot']==slot and obj['runtime']['effort']==ENGINE[1]
            (path/'result.tmp').rename(dest)
            return
        events=(path/'log.jsonl').read_text().splitlines() if (path/'log.jsonl').exists() else []
        if any(json.loads(s).get('reply',{}).get('status')=='sealed' for s in events):raise Failure('sealed; inspect')
        archive=root/'infrastructure'
        archive.mkdir(exist_ok=True)
        path.rename(archive/(slot+'-'+str(time.time_ns())))
    path.mkdir()
    pilot.MODELS['qwen']=ENGINE
    t=pilot.Episode(path,row,'qwen')
    t.gate_type=pilot.ReplayGate
    print('START pilot',slot,row['task'],row['mode'],flush=True)
    try:pilot.play(t,send)
    except Exception as e:
        save_error(t,e)
        raise
    (path/'result.tmp').rename(dest)
    print('DONE pilot',slot,len(t.steps),sum(i['total'] for i in t.metrics),flush=True)

def jobs():
    a=list(TASKS)
    random.Random(3417).shuffle(a)
    a.remove(('L1','D1-01'))
    a.insert(0,('L1','D1-01'))
    g=[(l,k) for k in GOALS for l in LEVELS]
    random.Random(57263).shuffle(g)
    g.remove(('L2','G03'))
    g.insert(0,('L2','G03'))
    return [('goals',l+'-'+k,(l,k)) for l,k in g]+[('base',l+'-'+k,(l,k)) for l,k in a]+[('pilot',row['slot'],row) for row in proto.jobs()]

def main():
    os.umask(0o077)
    mode=sys.argv[1]
    for path in ['goals/tasks','base/tasks','pilot/tasks','pilot/runs','pilot/sessions']:
        (OUT/path).mkdir(parents=True,exist_ok=True)
    work=jobs()
    assert len(set((k,s) for k,s,_ in work))==len(work)==330
    if mode=='check':return
    restrict()
    send=metered(provide(sys.stdin.readline().strip()))
    sys.stdin.close()
    if mode=='first':work=work[:1]
    if mode in ('goals','base','pilot'):
        work=sorted(work,key=lambda r:r[0]!=mode)
    for section,tag,job in work:
        if any((OUT/f).exists() for f in ('STOP','PAUSE','RELEASE')):break
        lockpath=OUT/section/'tasks'/tag
        done=lockpath.parent/(tag+'.ok')
        if done.exists():continue
        with lockpath.open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            if done.exists():continue
            if section=='pilot':business(job,send)
            else:physical(section,*job,send)
            done.touch()
    # The launcher writes the batch marker outside the isolated trial directories.

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('STOP',type(e).__name__,str(e)[:100] if isinstance(e,Failure) else '',[(Path(a.filename).name,a.lineno) for a in traceback.extract_tb(e.__traceback__)][-8:],flush=True)
        sys.exit(1)
