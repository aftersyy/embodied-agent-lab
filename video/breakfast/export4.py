"""Stream each completed frame exactly once. Preserve display timestamps on the test1 comparison."""
import os,sys,shutil,time,subprocess,cv2 as cv,numpy as np
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from sensor4 import Sensor
from panels import font
from sync.mapping import rows
p=Path(__file__).resolve().parent
out=Path(os.environ.get('OUT4',p/'Output'));out.mkdir(exist_ok=True,parents=True)
class Movie:
 def __init__(self,name,w,h,fps=30,q=16):
  self.name=name;self.tmp=p/(name+'_writing.mp4');self.w=w;self.h=h
  self.proc=subprocess.Popen([os.environ.get('FF','ffmpeg'),'-loglevel','error','-y','-f','rawvideo','-pixel_format','bgr24','-video_size',f'{w}x{h}','-framerate',str(fps),'-i','-','-an','-vcodec','libx264','-threads','3','-preset','veryfast','-crf',str(q),'-g','15','-pix_fmt','yuv420p','-movflags','+faststart',str(self.tmp)],stdin=subprocess.PIPE)
 def send(self,fr):
  assert fr.shape==(self.h,self.w,3) and fr.dtype==np.uint8
  self.proc.stdin.write(fr.tobytes())
 def close(self):
  self.proc.stdin.close()
  assert self.proc.wait()==0
  shutil.move(self.tmp,out/(self.name+'.mp4'))
def read4(folder,k):
 end=849 if folder=='reverse' else 1142
 file=p/folder/f'{k+1:04d}.png';later=file.with_name(f'{k+2:04d}.png')
 log=p/('side.log' if folder=='reverse' else folder+'.log')
 for _ in range(2400):
  if file.exists() and (later.exists() or k==end and (not log.exists() or 'END ' in log.read_text())):
   f=cv.imread(str(file))
   if f is not None:return f
  time.sleep(.125)
 raise RuntimeError(file)
def series(folder):
 prev=now=read4(folder,0)
 sensor=Sensor('real' if folder=='orig' else 'bakery')
 for k in range(1143):
  after=read4(folder,k+1) if k<1142 else now
  yield sensor(now.copy(),k,prev,after)
  prev,now=now,after
def openvideo(env):
 v=cv.VideoCapture(os.environ[env]);assert v.isOpened();return v
def quad():
 # A true 3D reverse angle is synced with the original camera and the previous reconstruction.
 body=Image.new('RGB',(1304,1176),'#101c21');d=ImageDraw.Draw(body)
 for y,name,ink,desc,x in [(0,'真机原片','#F6FAFB','',8),(0,'新版还原','#94E4C9','原片机位',656),(562,'上一版还原','#B4C3CD','原片机位',8),(562,'壶柄背面','#F5C183','新版辅助机位',656)]:
  d.rounded_rectangle((x+5,y+15,x+10,y+37),2,fill=ink)
  d.text((x+23,y+25),name,font=font(25),fill=ink,anchor='lm')
  d.text((x+626,y+25),desc,font=font(19),fill='#97ACB6',anchor='rm')
 d.text((22,1149),'左手抓壶    /    0.5× 慢放',font=font(21),fill='#C5D5DA',anchor='lm')
 phases=[(420,'靠近水壶'),(466,'内侧夹指伸入'),(519,'两指合拢'),(524,'夹住壶柄'),(543,'提壶'),(570,'倾倒'),(711,'回正'),(750,'放回桌面'),(785,'松开壶柄'),(803,'退出')]
 sheets=[]
 for n,label in phases:
  im=body.copy();dr=ImageDraw.Draw(im)
  dr.text((634,25),label,font=font(22),fill='#A9DCCA',anchor='rm')
  sheets.append(np.asarray(im)[:,:,::-1].copy())
 sensor=Sensor('reverse',512,640)
 def crop(a):return cv.resize(a[:365,:456],(640,512),interpolation=cv.INTER_CUBIC)
 def draw(raw,old,new,k):
  a=next(s for s,(t,l) in reversed(list(zip(sheets,phases))) if k>=t).copy()
  a[50:562,8:648]=crop(raw);a[50:562,656:1296]=crop(new)
  a[612:1124,8:648]=crop(old);a[612:1124,656:1296]=sensor(read4('reverse',k),k)
  cv.line(a,(306,1150),(960,1150),(71,78,60),4,cv.LINE_AA)
  cv.line(a,(306,1150),(306+int((k-420)*654/429),1150),(180,221,107),4,cv.LINE_AA)
  cv.putText(a,'F%04d    %05.2f s'%(k,k/30),(1020,1157),cv.FONT_HERSHEY_DUPLEX,.78,(213,230,231),1,cv.LINE_AA)
  return a
 return draw
def original():
 raw=openvideo('RAW');old=openvideo('OLDREAL')
 assert raw.get(7)==old.get(7)==1143
 solo=Movie('原场景',960,768)
 draw=quad()
 for k,fr in enumerate(series('orig')):
  solo.send(fr)
  if k==420:
   raw.set(1,k);old.set(1,k);q=Movie('抓取慢放',1304,1176,15,16)
  if 420<=k<=849:
   frame=draw(raw.read()[1],old.read()[1],fr,k);q.send(frame)
   if k in (490,525,620,790):cv.imwrite(f'quad{k}.jpg',frame,[1,96])
   if k==849:q.close()
  if k%100==0:print('original',k,flush=True)
 solo.close()
def bakery():
 from panels import compose,W,H
 raw=openvideo('RAW');model=openvideo('MODEL')
 assert raw.get(7)==1143 and model.get(7)==1170
 code=Movie('面包店',960,768);tri=Movie('三路对比',W,H,30,17)
 film=series('mapleframes');last=-1
 for row in rows():
  k=row['output_frame']
  if k<1143:b=next(film);code.send(b);a=raw.read()[1]
  if last!=row['model_index']:
   assert last+1==row['model_index']
   fg=model.read()[1];assert fg.shape==(858,1072,3)
   c=cv.resize(fg,(960,768),interpolation=cv.INTER_AREA);last+=1
  panel=compose(a,b,c,k);tri.send(panel)
  if k in (525,620,1080,1172):cv.imwrite(f'all{k}.jpg',cv.resize(panel,(1758,552),interpolation=cv.INTER_AREA),[1,95])
  if k%100==0:print('bakery',k,flush=True)
 assert last==1169 and not raw.read()[0] and not model.read()[0]
 code.close();tri.close()
if __name__=='__main__':
 if sys.argv[1]=='orig':
  shutil.copyfile(os.environ['RAW'],out/'真机原片.mp4')
  original()
 else:bakery()
 print('OK')
