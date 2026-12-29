"""Reference 30 fps mapping for the raw, Blender and test1 breakfast videos.

Generate with python3 mapping.py RAW.mp4 test1.mp4 [--ffmpeg /path/to/ffmpeg].
The Blender file is assumed to reproduce 1143 frames at 30 fps, starting at zero.
Import mapping.rows() to use the packaged CSV without ffmpeg. Source indices are
zero-based in *presentation* order. Only first/last-frame holds and natural PTS
holds are used. No interpolation, time stretching, audio mixing or content edits.
"""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import csv,json,os,re,subprocess

BASE=Path(__file__).resolve().parent
FPS=30
FIELDS=('output_frame','time_s','raw_index','code_index','model_index','raw_pts_s','code_pts_s',
        'model_pts_s','raw_state','code_state','model_state','raw_pts_tick','model_pts_tick','model_pts_after_rebase_s')

def probe(ffmpeg,filename):
    # Verify packet PTS (stored in decode order) independently against decoded
    # frame PTS before any output sync or conversion to constant frame rate.
    cmd=[ffmpeg,'-nostdin','-hide_banner','-copyts','-threads','3','-i',str(filename),'-map','0:v:0','-an']
    packets=subprocess.run(cmd+['-c:v','copy','-fps_mode','passthrough','-f','framecrc','-'],check=True,capture_output=True,text=True).stdout
    show=subprocess.run(cmd+['-vf','showinfo=checksum=0','-fps_mode','passthrough','-f','null','-'],check=True,capture_output=True,text=True).stderr
    timebase=F(re.search(r'config in time_base: (\d+/\d+)',show)[1])
    assert timebase==F(re.search(r'#tb 0: (\d+/\d+)',packets)[1])
    frames=[tuple(map(int,item)) for item in re.findall(r'\bn:\s*(\d+) pts:\s*(-?\d+) pts_time:[^ ]+\s+duration:\s*(\d+)',show)]
    pts=tuple(t for i,t,d in frames)
    assert tuple(range(len(pts)))==tuple(i for i,t,d in frames)
    assert all(b>a for a,b in zip(pts,pts[1:]))
    assert tuple(sorted(int(s.split(',')[2]) for s in packets.splitlines() if s.startswith('0,')))==pts
    return (timebase,pts,frames[-1][-1])

def read_audio(ffmpeg,filename):
    cmd=[ffmpeg,'-nostdin','-hide_banner','-copyts','-i',str(filename),'-map','0:a:0?','-vn','-c:a','copy','-f','framecrc','-']
    meta=subprocess.run(cmd,capture_output=True,text=True)
    if meta.returncode: return None
    stamp=F(re.search(r'#tb 0: (\d+/\d+)',meta.stdout)[1])
    ends=[sum(int(k) for k in row.split(',')[2:4])*stamp for row in meta.stdout.splitlines() if row.startswith('0,')]
    return float(max(ends)) if ends else None

def sample(clock,t,first=True):
    tb,pts,lastdur=clock
    at=t/tb+(0 if first else pts[0])
    j=bisect_right(pts,at)-1
    if j<0:return 0,'pre_first'
    if at>=pts[-1]+lastdur:return len(pts)-1,'tail_hold'
    if at-pts[j]>=1/F(FPS)/tb:return j,'pts_hold'
    return j,'source'

def sync(raw,model,mode='container'):
    # container: preserve the leading audio-only offset (preload first image).
    # first_picture: rebase each visual stream at its own first image only.
    assert mode in ('container','first_picture')
    keep_start=(mode=='container')
    def end(c):
        return (c[1][-1]+c[2]-(0 if keep_start else c[1][0]))*c[0]
    from math import ceil
    n=ceil(FPS*max(end(raw),end(model)))
    for k in range(n):
        t=F(k,FPS)
        r,sr=sample(raw,t,keep_start);m,sm=sample(model,t,keep_start)
        rp=raw[1][r]*raw[0];mp=model[1][m]*model[0]
        sec=lambda d:f'{float(d):.9f}'
        yield dict(zip(FIELDS,(k,sec(t),r,r,m,sec(rp),sec(rp),sec(mp),sr,sr,sm,raw[1][r],model[1][m],sec(mp-model[1][0]*model[0]))))

def rows(path=BASE/'mapping.csv'):
    """Yield rows with integer indices and floating-point seconds."""
    with Path(path).open(encoding='utf-8-sig',newline='') as fh:
        for row in csv.DictReader(fh):
            yield {k:(float(v) if k.endswith('_s') else v if k.endswith('_state') else int(v)) for k,v in row.items()}

def summary(c):
    tb,pts,lastdur=c
    return dict(frames=len(pts),time_base=str(tb),first_pts_s=float(pts[0]*tb),
        last_pts_s=float(pts[-1]*tb),video_end_s=float((pts[-1]+lastdur)*tb),
        span_from_first_to_end_s=float((pts[-1]-pts[0]+lastdur)*tb),
        nonstandard_steps=[{'arriving_index':i,'delta_ticks':pts[i]-pts[i-1],
        'extra_ms':float(1000*((pts[i]-pts[i-1])*tb-F(1,FPS)))}
        for i in range(1,len(pts)) if (pts[i]-pts[i-1])*tb!=F(1,FPS)])

def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('real',type=Path)
    ap.add_argument('test1',type=Path)
    ap.add_argument('--ffmpeg',default=os.environ.get('FF','ffmpeg'))
    ap.add_argument('--out',type=Path,default=BASE)
    args=ap.parse_args()
    raw,model=[probe(args.ffmpeg,p) for p in [args.real,args.test1]]
    assert len(raw[1])==1143 and all(t*raw[0]==F(i,30) for i,t in enumerate(raw[1]))
    info={'raw':summary(raw),'test1':summary(model),'test1_audio_end_s':read_audio(args.ffmpeg,args.test1),
          'event_pts_delta_s_F1093_vs_F1076':float(model[1][1093]*model[0]-raw[1][1076]*raw[0]),
          'fps':FPS,'assumption':'Code frames have raw times and count. Labels and event metrics refer to original source video PTS.'}
    args.out.mkdir(exist_ok=True,parents=True)
    for mode,name in [('container','mapping.csv'),('first_picture','mapping_first_picture.csv')]:
        mapping=list(sync(raw,model,mode))
        with (args.out/name).open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(mapping)
        check=list(rows(args.out/name))
        for col,cnt in (('raw',len(raw[1])),('model',len(model[1])),('code',len(raw[1]))):
            assert [r[col+'_index'] for r in check if r[col+'_state']=='source']==list(range(cnt))
        info[mode]=dict(csv=name,output_frames=len(mapping),output_s=len(mapping)/FPS,raw_tail_hold_start=next(r['output_frame'] for r in mapping if r['raw_state']=='tail_hold'),
            raw_counts=dict(Counter(r['raw_state'] for r in mapping)),model_counts=dict(Counter(r['model_state'] for r in mapping)),
            non_source_model=[{k:r[k] for k in ['output_frame','time_s','model_index','model_state']} for r in mapping if r['model_state']!='source'])
    (args.out/'mapping.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(info,indent=2))
if __name__=='__main__':main()
