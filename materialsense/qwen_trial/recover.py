"""Preserve already sealed submissions if the post-submit HTTP request failed.

Run offline, with the provider queue paused. An unsealed episode is never graded
by this module. All original transport, timing and terminal events are retained.
"""
import os,json,hashlib,shutil
from pathlib import Path
from .progress import OUT
from materials_v2.judge import assess
from materials_v2.spec import make
def read(path):
    return json.loads(path.read_bytes())
def save(path,row):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=json.dumps(row,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    tmp=path.with_name('.'+path.name+'.pending')
    tmp.write_bytes(data)
    tmp.replace(path)
def base():
    ref=OUT/'base/raw/L3/D1-04/2'
    raw=ref/'trace.interrupted.json'
    view=ref/'trace.json'
    digest='768484e21bdea19ee935403451eba9af76f5960bd8039cf4c5e65c425c23896c'
    if not raw.is_file():
        assert hashlib.sha256(view.read_bytes()).hexdigest()==digest
        shutil.copy2(view,raw)
    assert hashlib.sha256(raw.read_bytes()).hexdigest()==digest
    t=read(raw)
    assert t['status']=='error' and t['grade'] is None and t['events'][-1]['reason']=='provider HTTP 400'
    assert t['steps'][-1]['reply']['status']=='sealed'
    assert t['events'][-1]['t']>=t['steps'][-1]['end']
    usage=list(map(json.loads,(ref/'usage.jsonl').read_text().splitlines()))
    checks=list(map(json.loads,(ref/'context-checks.jsonl').read_text().splitlines()))
    assert [c['own_steps'] for c in checks]==[0,1,2,3,4] and len(usage)==4
    for k,key in [('total','totalTokens'),('input','inputTokens'),('output','outputTokens'),('cached','cachedInputTokens')]:
        assert t['runtime']['tokens'][key]==sum(v[k] for v in usage)
    t['runtime']['requests']=usage
    t['status']='done'
    t['duration']=t['steps'][-1]['end']
    t['grade']=assess(make()['D1-04'],t['steps'])
    assert t['grade']['correct'] and not read(ref.parent/'1'/'trace.json')['grade']['correct']
    t['recovery']={'source':'trace.interrupted.json','source_sha256':digest,'reason':'provider HTTP 400 after sealed','time_basis':'last_step_end','usage_basis':'receipts_only'}
    if read(view)!=t:
        assert view.read_bytes()==raw.read_bytes()
        save(view,t)
    (OUT/'base/tasks/L3-D1-04.ok').touch(exist_ok=True)
    print('L3/D1-04/2',t['grade']['reason'],t['duration'],t['runtime']['tokens']['totalTokens'])
def business():
    from .recover_business import recover
    for slot in ['V4-0791','V4-0800']:
        r,w=recover(slot)
        assert r['sealed'] and r['slot']==slot and r['family']=='qwen'
        assert len(r['usage'])==1 and len(r['steps'])==1 and r['transcript'][-1]['reply']['status']=='sealed'
        for file,row in [(OUT/'pilot/recovery'/(slot+'.json'),w),(OUT/'pilot/runs'/(slot+'.json'),r)]:
            if file.is_file():assert read(file)==row
            else:save(file,row)
        (OUT/'pilot/tasks'/(slot+'.ok')).touch(exist_ok=True)
        print(slot,r['grade']['quality'],r['cost'])
if __name__=='__main__':
    import sys
    os.umask(0o077)
    assert (OUT/'PAUSE').is_file()
    base()
    if '--base' not in sys.argv:business()
