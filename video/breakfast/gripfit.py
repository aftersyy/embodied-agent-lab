from modelmath import pp
from checkgrip import *
from scipy.optimize import least_squares
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Slerp
from scipy.ndimage import gaussian_filter1d
T=np.arange(1143)
# Dimensions are in the table reference system before scale. Both jaws flank the neck of the vertical handle.
H=np.array([-.095,.010,.132]);yawGrip=-6
Cgrip=R.from_euler('ZX',[yawGrip,-18.5],degrees=True).as_matrix()@U
def reach_at(d):
 return .10415+np.hypot(.040359,.037365)*np.sin(np.arctan2(.037365,.040359)-d)+.0465
handleWidth=2*gapd(dr)/scale
features=np.array([[-.016,.021,.193],[.018,-.013,.006],[.053,.021,.19],H,H-Cgrip[:,2]*.108/scale])
def M(angles):return R.from_euler('ZYX',angles,degrees=True).as_matrix()
def project(p,A):
 xyz=p+features@A.T
 return np.stack(uv(*xyz.T),1)
# t, lid centre, near base, spout, handle pinch, wrist face, estimated reference elevation, approximate tilt, yaw
target=[
 (515,183,120,270,265,253,105,114,176,14,247,.0,0,17),
 (521,174,121,267,267,246,106,104,175,10,245,.001,-1,12),
 (526,141,112,245,264,203,99,79,150,9,239,.012,-8,6),
 (537,143,108,245,261,207,99,80,146,7,242,.016,-7,4),
 (543,135,97,214,248,203,94,55,123,4,231,.023,0,1),
 (548,137,64,188,214,208,79,53,83,4,199,.058,13,-5),
 (552,155,48,168,193,230,76,71,52,32,174,.075,24,-7),
 (560,203,38,151,169,284,91,94,38,54,124,.103,39,-7),
 (573,240,30,157,165,316,82,129,23,94,118,.126,46,-6),
 (590,268,49,160,141,339,104,162,12,123,111,.138,56,-6),
 (604,309,63,160,128,363,125,206,8,167,114,.155,64,-5),
 (620,312,74,160,112,362,127,209,8,166,116,.160,69,-3),
 (634,333,73,161,89,385,123,229,1,185,109,.180,75,-6),
 (650,343,73,153,83,383,126,240,0,198,97,.185,79,-6),
 (671,344,77,155,74,387,133,248,-4,205,97,.191,83,-8),
 (687,346,78,158,68,384,135,249,-2,208,97,.195,86,-9),
 (700,348,72,156,60,380,128,257,-2,217,94,.201,87,-11),
 (707,346,69,166,73,384,124,240,-6,198,99,.192,82,-8),
 (714,327,64,184,106,385,119,213,-6,158,91,.16,65,-5),
 (720,312,52,246,170,378,95,224,18,166,98,.119,42,-5),
 (728,266,36,249,191,332,60,179,43,127,134,.084,21,1),
 (733,221,39,233,203,297,56,145,54,91,159,.071,14,2),
 (742,183,75,250,236,253,84,106,95,48,211,.038,0,4),
 (750,149,102,253,254,213,90,86,133,36,225,.019,-5,8),
 (758,137,110,240,264,208,100,77,148,23,246,.008,-6,7),
 (766,160,119,257,267,232,107,100,155,23,244,.003,-4,10),
 (777,176,119,264,264,244,106,108,164,25,247,.001,-2,14),
 (789,183,120,270,266,253,105,118,175,29,251,0,0,16)]

# Left distal pair, right distal pair, embossed manufacturer's mark
OBS={
526:[(30,163),(58,155),(94,160),(105,175),(19,216)],
537:[(31,165),(56,156),(94,162),(105,175),(18,216)],
560:[(28,47),(58,41),(105,63),(121,89),(53,137)],
573:[(62,24),(83,21),(142,49),(162,77),(116,125)],
590:[(116,28),(138,26),(184,59),(198,87),(142,119)],
604:[(158,29),(179,26),(210,58),(221,87),(185,120)],
620:[(179,29),(199,26),(224,57),(232,86),(198,122)],
650:[(228,20),(247,21),(272,55),(279,84),(228,115)],
671:[(246,19),(261,19),(274,53),(279,82),(248,116)],
687:[(250,18),(266,20),(277,52),(282,80),(249,115)],
700:[(258,14),(275,18),(282,50),(288,79),(252,104)],
750:[(61,154),(84,148),(120,154),(131,169),(53,206)],
758:[(62,171),(86,160),(122,164),(134,177),(63,220)],
777:[(67,180),(90,168),(126,172),(136,187),(68,232)],
789:[(69,182),(94,170),(130,174),(143,189),(68,234)]}

def pivots(d):
 x=.02565+.0063;z=reach_at(d)-.0465
 return np.array([[x,.010,z],[x-.014141,.010,z+.01685],[-x+.014141,.010,z+.01685],[-x,.010,z],[0,.022,.061]])
WR={526:(-50,374),537:(-48,387),543:(-60,350),548:(-40,327),552:(-16,292),560:(21,302),573:(63,320),590:(98,358),604:(122,379),620:(130,376),634:(137,388),650:(134,389),671:(127,380),687:(124,370),700:(124,357),707:(132,357),714:(119,351),720:(81,350),728:(44,347),733:(7,365),742:(-23,405),750:(-14,424),758:(-15,439),766:(-8,455)}
def solve_obj():
 poses=[]
 for t,*vals in target:
  ref=np.array(vals[:10]).reshape(5,2)
  z,tilt,yaw=vals[10:]
  prior=np.array([yaw,tilt,0])
  org=pp(*ref[1],z)-M(prior)@features[1]
  def obj(x):
   e=(project(x[:3],M(x[3:]))-ref)/np.array([3,7,4,9,9])[:,None]
   kps=[]
   if t in OBS:
    c=x[:3]+(H+(pivots(dr)-[0,0,reach_at(dr)])@Cgrip.T/scale)@M(x[3:]).T
    kps=((np.stack(uv(*c.T),1)-OBS[t])/np.array([5,5,5,5,10])[:,None]).flatten()
    e[-2:]*=.18
   arm=[]
   if t in WR:
    w=x[:3]+M(x[3:])@(H-Cgrip[:,2]*(reach_at(dr)+.095)/scale)
    arm=(np.array(uv(*w))-WR[t])/[11,23]
   return np.r_[e.flatten(),kps,arm,(x[3:]-prior)/[12,7,12],(x[2]-z)/.018, min(0,x[2]-.047*abs(np.sin(np.radians(x[4]))))/.001]
  q=least_squares(obj,np.r_[org,prior]).x
  if t<=521:q=np.array([-.286,.162,0,11,0,0])
  if t>=777:q=np.array([-.288,.162,0,12,0,0])
  poses.append([t,*q])
 a=np.array(poses)
 x=PchipInterpolator(a[:,0],a[:,1:])(np.clip(T,515,789))
 x=gaussian_filter1d(x,1.25,axis=0,mode='nearest')
 return x[:,:3],M(x[:,3:]),x[:,3:]
def seat(g,A):
 # lowest actual base rim must not cross table
 r= np.array([[.018-.035*zz/.185,-.013+.029*zz/.185,zz,rr] for zz,rr in [(0,.042),(.002,.044),(.006,.047),(.013,.049)]])
 m=A[:,2,:]@r[:,:3].T-np.linalg.norm(A[:,2,:2],axis=1)[:,None]*r[:,3]
 g[:,2]=np.maximum(g[:,2],-m.min(1))
 return g
def smooth(t,a,b):
 x=np.clip((t-a)/(b-a),0,1)
 return (3-2*x)*x*x
def traj():
 g,A,ang=solve_obj()
 g=seat(g,A)
 a=(smooth(T,427,461)*(1-smooth(T,827,856)))[:,None]
 goal,ori,drive,reach,_,_=targets('left')
 def param(times,values):return PchipInterpolator(times,values)(np.clip(T,min(times),max(times)))
 width=param([409,431,460,480,502,518,520,522,524,784,787,793,812,828,851],[89,88,89,86,87,86,78,40,12.6,12.6,34,36,36,41,89])*.001
 theta=np.arccos((width/2-.030141+.02565)/np.hypot(.040359,.037365))
 dv=np.clip(np.arctan2(.037365,.040359)-theta,-.91,0)
 dv[(T>=524)&(T<=784)]=dr
 # The near pad enters the handle first and stays alongside its inner face while the other finger closes.
 extra=np.maximum(0,(width-.0126)*.5)
 off=np.zeros_like(g)
 off[:,0]= -extra + param([430,452,465,482,500,517,524,784,789,802,819,842],[.011,.008,.004,.00155,.00068,.00070,0,0,.00125,.00135,.002,.004])
 off[:,2]=param([424,438,452,462,480,500,515,524,784,791,799,815,826,840],[.149,.107,.068,.047,.027,.003,0,0,0,0,.004,.029,.055,.116])
 rot=A@Cgrip
 new=(g+A@H)*scale-np.einsum('ijk,ik->ij',rot,off)
 vec=R.from_matrix(rot@ori.transpose(0,2,1)).as_rotvec()
 F=R.from_rotvec(a*vec).as_matrix()@ori
 oldf=goal-reach[:,None]*ori[:,:,2]
 newf=new-reach_at(dv)[:,None]*rot[:,:,2]
 f=oldf*(1-a)+newf*a
 d=drive*(1-a[:,0])+dv*a[:,0]
 return g,A,ang,new,F,f,d
