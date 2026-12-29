"""Move interrupted sessions into the worker's infrastructure archive before resuming.
Run only with all workers stopped and a pause marker. Do not re-run sealed submissions."""
import json,time
from .progress import progress, OUT
from .audit import interruptions
def archive():
    total,_,workers,_=progress()
    assert workers==0 and (OUT/'PAUSE').is_file()
    candidates=[]
    for path in OUT.glob('*/tasks/*'):
        if path.suffix or path.with_suffix('.ok').is_file():continue
        suite=path.parent.parent
        tag=path.name
        if suite.name=='pilot':
            folder=suite/'sessions'/tag
            if not folder.exists():continue
            events=list(map(json.loads,(folder/'log.jsonl').read_text().splitlines()))
            assert events[-1]['kind']=='infrastructure' and not (folder/'result.tmp').exists()
            assert not (suite/'runs'/(tag+'.json')).exists()
            target=suite/'infrastructure'/(tag+'-'+str(time.time_ns()))
        else:
            d=suite/'raw'/tag[:2]/tag[3:]
            entries=[f for f in d.glob('*/trace.json') if json.loads(f.read_text())['status']=='error']
            if not entries:continue
            assert len(entries)==1
            folder=entries[0].parent
            target=suite/'infrastructure'/tag[:2]/tag[3:]/(folder.name+'-'+str(time.time_ns()))
        assert len(interruptions(folder))==1 and not target.exists()
        candidates.append((folder,target))
    for folder,target in candidates:
        target.parent.mkdir(exist_ok=True,parents=True)
        folder.rename(target)
    now,_,workers,bad=progress()
    assert workers==0 and not bad and all(total[k]==now[k] for k in ('done','completed_sessions','input','output','cached','total'))
    print(len(candidates),'unsealed sessions archived, usage preserved',now['total'],now['interrupted'])
if __name__=='__main__':archive()
