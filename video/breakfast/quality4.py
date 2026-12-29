"""Decode, count frames and check content and sync against the uncompressed render timeline."""
import cv2 as cv,numpy as np,os,json,time,sys
from pathlib import Path
from sensor4 import Sensor
from sync.mapping import rows
cv.setNumThreads(2)
out=Path(os.environ['OUT4'])
specs={'抓取慢放':(1304,1176,430,15),'原场景':(960,768,1143,30),'面包店':(960,768,1143,30),'真机原片':(960,768,1143,30),'三路对比':(2928,920,1173,30)}
mapping=list(rows())
def verify(n):
 path=out/(n+'.mp4');w,h,N,F=specs[n];v=cv.VideoCapture(str(path));assert v.isOpened()
 data=[v.get(3),v.get(4),v.get(7),v.get(5)];assert np.allclose(data,specs[n]),(n,data,specs[n])
 sensor=Sensor('real' if n!='面包店' else 'bakery')
 raw=cv.VideoCapture(os.environ['RAW']);old=cv.VideoCapture(os.environ['OLDREAL']);model=cv.VideoCapture(os.environ['MODEL'])
 last=-1
 def img(v,k):
  nonlocal last
  if v is model:
   assert k>=last
   while last<k:
    assert model.grab()
    last+=1
   return model.retrieve()[1]
  v.set(1,k);ok,im=v.read();assert ok;return im
 def render(folder,k):
  return cv.imread(str(Path(folder)/f'{k+1:04d}.png'))
 def crop(a):
  return cv.resize(a[:365,:456],(640,512),interpolation=cv.INTER_CUBIC)
 def mae(a,b):
  return float(round(cv.absdiff(a,b).mean(),3))
 metrics={};test={0,65,89,160,300,386,420,490,518,520,522,524,525,537,550,620,680,710,735,750,760,781,784,785,790,800,820,849,942,1080,1142,1143,1172}
 nonflat=10000
 for k in range(N):
  ok,f=v.read();assert ok and f.shape==(h,w,3),(n,k)
  nonflat=min(nonflat,np.std(f[::24,::24,1]))
  s=k+420 if n=='抓取慢放' else k
  if s not in test:continue
  if n=='抓取慢放':
   errs=[mae(f[50:562,8:648],crop(img(raw,s))),mae(f[50:562,656:1296],crop(sensor(render('orig',s),s))),mae(f[612:1124,8:648],crop(img(old,s))),mae(f[612:1124,656:1296],Sensor('reverse',512,640)(render('reverse',s),s))]
  elif n=='三路对比':
   t=min(s,1142)
   errs=[mae(f[80:848,12:972],img(raw,t)),mae(f[80:848,984:1944],Sensor('bakery')(render('mapleframes',t),t)),mae(f[80:848,1956:2916],cv.resize(img(model,mapping[s]['model_index']),(960,768),interpolation=cv.INTER_AREA))]
  elif n=='真机原片':errs=[mae(f,img(raw,s))]
  else:errs=[mae(f,sensor(render('orig' if n=='原场景' else 'mapleframes',s),s))]
  assert max(errs)<5.0,(k,errs)
  metrics[s]=errs
 assert nonflat>12 and not v.read()[0]
 for vid in [v,raw,model,old]:vid.release()
 result=dict(file=path.name,width=w,height=h,fps=F,decoded_frames=N,seconds=N/F,mean_abs_8bit_error_vs_sources_by_frame=metrics,minimum_sampled_green_std=float(nonflat))
 print(n,N,len(metrics),'checks',np.array(list(metrics.values())).max(axis=0),flush=True)
 return result
if __name__=='__main__':
 names=sys.argv[1:] or list(specs)
 for name in names:
  m=verify(name)
  Path('inspection_'+name+'.json').write_text(json.dumps(m,ensure_ascii=False,indent=1))
