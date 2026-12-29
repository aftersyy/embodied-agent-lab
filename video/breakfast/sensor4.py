"""Camera response and sensor simulation. Only Blender frames enter this pass.
Intensity knots estimated by hand from dark, midtone and highlight patches in the RGB reference."""
import numpy as np,cv2 as c
from optical import reflect
c.setNumThreads(1)
def field(h,w):
 y,x=np.mgrid[0:h,0:w].astype('f');x=x*(960/w);y=y*(768/h)
 def pool(px,py,rx,ry):return np.exp(-.5*(((x-px)/rx)**2+((y-py)/ry)**2))
 rng=np.random.default_rng(801)
 def variation(hh,ww):return c.resize(rng.standard_normal((hh,ww),dtype='f'),(w,h),interpolation=c.INTER_CUBIC)
 illum=1.1*variation(13,25)+.75*variation(55,63)+.43*variation(322,411)
 # Gradual fall-off at the edge of the sensor, diffuse fill in the lower left of the worktop.
 illum+=-5*((x-479)**2/490**2+(y-340)**2/475**2)+3.4
 illum+=5*pool(401,112,222,49)-4*pool(253,372,139,81)+7*pool(89,605,194,136)+3*pool(730,668,125,134)
 illum+=.49*variation(h,1)+.24*variation(h,w)
 # Calibrated response of the two dark-grey articulated arms. The tip and housing receive direct specular light.
 return illum.astype('f')
def lookup(mode):
 kn=[0,11,23,34,43,54,67,93,116,148,165,180,192,204,220,240,255]
 to=[6,11,18,27,37,52,66,94,119,148,166,179,192,209,226,245,253]
 if mode=='bakery':to=[5,11,18,27,37,52,66,94,118,148,166,180,193,209,226,245,253]
 return np.stack([np.interp(np.arange(256),kn,np.array(to)+d).clip(0,255) for d in (.35,.93,-1.26)],1).round().astype('uint8')[None,:,:]
class Sensor:
 def __init__(self,mode='real',h=768,w=960):
  self.bakery=mode=='bakery';self.mode=mode
  self.illum=field(h,w)*(.58 if self.bakery else 1.);self.h=h;self.w=w;self.lut=lookup(mode)
  self.exposure=np.interp(np.arange(1143),[0,160,315,386,434,468,524,546,580,620,697,766,800,846,940,1142],[-.3,1.1,.3,-1.5,-2.3,-3.,-3.,-1.,1.,2.,1.7,-1.,-1.6,-1.4,1,0])
 def __call__(self,f,k,prev=None,after=None):
  h,w=self.h,self.w
  rng=np.random.default_rng(k+1034)
  g=c.cvtColor(f,c.COLOR_BGR2GRAY)
  if prev is not None and after is not None:
   # Average unchanging areas. Preserve moving fingertips, edges of the falling tea, and opening jaw.
   t=c.addWeighted(prev,.5,after,.5,0)
   diff=c.cvtColor(c.absdiff(t,f),c.COLOR_BGR2GRAY)
   ok=c.compare(c.blur(diff,(5,5)),7,c.CMP_LT)
   c.copyTo(c.addWeighted(f,.56,t,.44,0),ok,f)
  # One-pixel low pass and a weak optical glow/flare. A little detail at the scale of the original video remains.
  if self.mode!="reverse": f=reflect(f,k)
  mild=c.GaussianBlur(f,(5,5),.76)
  small=c.resize(mild,(w//4,h//4),interpolation=c.INTER_AREA)
  bloom=c.resize(c.GaussianBlur(small,(9,9),1.6),(w,h),interpolation=c.INTER_LINEAR)
  f=c.addWeighted(mild,.85,f,.15,0)
  f=c.LUT(f,self.lut)
  f=c.addWeighted(f,.961,bloom,.039,0)
  soft=c.GaussianBlur(f,(7,7),1.5);f=c.addWeighted(f,1.15,soft,-.15,0)
  # Camera chroma MTF, image field and low-amplitude read noise.
  chrom=c.cvtColor(f,c.COLOR_BGR2YCrCb)
  y,cr,cb=c.split(chrom)
  light=self.illum+self.exposure[k]+rng.standard_normal((h,w),dtype='f')*1.13
  if self.mode=='real':
   # Thin light-grey dielectrics get a little more bounced light, with a gentler base shadow.
   yy,xx=slice(425,712),slice(375,687)
   if not hasattr(self,'rim'):
    j,i=np.mgrid[425:712,375:687].astype('f')
    r=((j-540)/118)**2+((i-535)/113)**2
    self.rim=9.4*np.exp(-((r-1.15)/.31)**2)*np.clip((j-480)/155,0,1)
   light[yy,xx]+=self.rim*np.clip((y[yy,xx].astype('f')-81)*.019,0,1)
  y=c.add(y,light,dtype=c.CV_8U)
  def cc(a):
   base=c.resize(a,(w//2,h//2),interpolation=c.INTER_AREA)
   base=c.GaussianBlur(base,(3,3),.53)
   return c.resize(base,(w,h),interpolation=c.INTER_LINEAR)
  return c.cvtColor(c.merge((y,cc(cr),cc(cb))),c.COLOR_YCrCb2BGR)
if __name__=='__main__':
 import sys
 for k in [386,490,525,620,685,790]:
  fr=c.imread(f'real_{k}.png')
  res=Sensor()(fr.copy(),k)
  c.imwrite(f'cam{k}.png',res)
  ref=c.imread(f'raw{k}.png')
  if k==525:t=np.hstack([x[:340,:340] for x in [ref,fr,res]])
  if k==620:t=np.vstack((t,np.hstack([x[:340,:340] for x in [ref,fr,res]])))
 c.imwrite('lens.jpg',t,[1,96])
