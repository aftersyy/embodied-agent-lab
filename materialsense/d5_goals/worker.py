"""One process per model worker. Each item has a single new ephemeral conversation."""
import fcntl
import hashlib
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

from kimi_trial.client import provider
from kimi_trial.isolation import Failure, check_pins
from kimi_trial.run import execute, simulator
from materials_v2 import run
from pilot_v4.resilient import metered
from trio.plan import HOSTS, MODELS, ROOT
from . import LEVELS, bank
from .adapter import episode

OUT=ROOT/"output/benchmark/d5-goals"

def restrict(own):
    block=OUT.parent.resolve()
    own=own.resolve()
    def guard(event,args):
        if event=='open' and isinstance(args[0], (bytes,str)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(block) and not p.is_relative_to(own):
                raise Failure("history access blocked")
    sys.addaudithook(guard)

def one(folder,f,level,c,send):
    raw=folder/'raw'
    pending=raw/level/c['source_id']/'1'
    if pending.exists():
        tr=run.read(pending/'trace.json')
        if tr['status']=='done':
            assert tr['runtime']['model']==MODELS[f][0]
            return
        # Never replace a submitted result on an infrastructure incident.
        if any(x.get('reply',{}).get('status')=='sealed' for x in tr['steps']):
            raise Failure('sealed / inspect first')
        dst=folder/'infrastructure'/level/c['source_id']
        dst.mkdir(exist_ok=True,parents=True)
        pending.rename(dst/str(time.time_ns()))
    with simulator() as rig:
        t=episode(raw,c,level,rig)
        t.engine=MODELS[f]
        print('START',f,level,c['source_id'],flush=True)
        try:
            if f=='astra':
                run.execute(t)
            else:
                execute(t,send)
            check_pins(t)
            assert (t.runtime["model"],t.runtime["effort"])==MODELS[f][:2]
            if f=='astra':
                turn=next(x for x in map(json.loads,(t.path/'wire.jsonl').read_text().splitlines()) if x['type']=='turn/start')
                t.runtime['thread_sha256']=hashlib.sha256(turn['data']['threadId'].encode()).hexdigest()
                run.write_json(t.path/'trace.json',dict(run.read(t.path/'trace.json'),runtime=t.runtime))
            else:
                receipts=list(map(json.loads,(t.path/'context-checks.jsonl').read_text().splitlines()))
                assert receipts and len(receipts)==len(t.metrics)
                assert all(x['accepted'] and x['thread_sha256']==t.runtime['thread_sha256'] and x['model']==t.engine[0] and x['effort']==t.engine[1] for x in receipts)
        except BaseException as exc:
            if t.status!='done':
                t.status='error'
                t.record('infrastructure',reason=type(exc).__name__)
                t.save()
            issue=getattr(t,'issue',None)
            if issue or isinstance(exc,Failure):
                print('REASON',issue or str(exc)[:120],flush=True)
            raise
        print('DONE',f,level,c['source_id'],t.result['correct'],t.runtime['tokens']['totalTokens'],t.elapsed(),flush=True)

def main():
    os.umask(0o077)
    f,site=sys.argv[1:]
    assert f in MODELS
    r=OUT/f
    restrict(r)
    tasks=r/'tasks'
    tasks.mkdir(exist_ok=True,parents=True)
    send=None
    if f!='astra':
        assert site in HOSTS and (f=='deepseek')==(site=='ds')
        send=metered(provider(HOSTS[site],sys.stdin.readline().strip()))
        sys.stdin.close()
    cases=bank()
    jobs=[(l,k) for k in cases for l in LEVELS]
    random.Random(57263).shuffle(jobs)
    for l,k in jobs:
        if (r/'STOP').exists() or (r/'PAUSE').exists():break
        tag=l+'-'+k
        done=tasks/(tag+'.ok')
        if done.exists():continue
        with (tasks/tag).open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            if done.exists():continue
            one(r,f,l,cases[k],send)
            done.touch()
    if len(list(tasks.glob('*.ok')))==len(jobs):
        (r/'COMPLETE').touch()
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('STOP',type(exc).__name__,[(Path(a.filename).name,a.lineno) for a in traceback.extract_tb(exc.__traceback__)][-8:],flush=True)
        sys.exit(1)
