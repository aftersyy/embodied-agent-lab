"""Fit the breakfast video to the two 7-axis arms. All angles are estimates."""
import os,json,math,xml.etree.ElementTree as et,numpy as np
from pathlib import Path
from scipy.spatial.transform import Rotation as R
from scipy.ndimage import gaussian_filter1d
from modelmath import uv
here=Path(__file__).resolve().parent
rob=Path(os.environ.get('ROB',here/'robot'))
def vals(e,name,d):return np.fromstring(e.get(name,d),sep=' ') if e is not None else np.array([0.,0.,0.])
def parse(filename):
 t=et.parse(rob/filename).getroot()
 d={}
 for j in t.findall('joint'):
  s=j.find('origin');lim=j.find('limit')
  d[j.get('name')]=dict(name=j.get('name'),child=j.find('child').get('link'),parent=j.find('parent').get('link'),p=vals(s,'xyz','0 0 0'),r=R.from_euler('xyz',vals(s,'rpy','0 0 0')).as_matrix(),axis=vals(j.find('axis'),'xyz','0 0 1'),bounds=[float(lim.get(k)) if lim is not None else 0 for k in ('lower','upper')])
 return d
arm=parse('gino_v1_1.urdf')
kitchen_scale=float(os.environ.get("K_SCALE",".812"))
body=[0.,float(os.environ.get('BODY_Y','-.439')),float(os.environ.get('BODY_Z','.154'))]
root_R=R.from_euler('Z',90,degrees=True).as_matrix()
def prep(side):
 chain=[arm[n] for n in ['arm'+side+'_base_joint',side+'_shoulder_joint']+[side+'_joint'+str(i) for i in range(1,8)]+[side+'_end_effector_joint']]
 base,R0=np.array(body),root_R
 for j in chain[:2]:
  base=base+R0@j['p'];R0=R0@j['r']
 return base,R0,chain[2:],np.array([j['bounds'] for j in chain[2:9]]).T
def rotz(ang):
 s=np.sin(ang);c=np.cos(ang);m=np.zeros((len(ang),3,3))
 m[:,0,0]=m[:,1,1]=c;m[:,0,1]=-s;m[:,1,0]=s;m[:,2,2]=1
 return m
def fk(data,q):
 base,R0,chain,limits=data
 n=len(q)
 m=np.broadcast_to(R0,(n,3,3));p=np.broadcast_to(base,(n,3));points=[];axes=[]
 for i,j in enumerate(chain):
  p=p+m@j['p'];m=m@j['r']
  if i==7:break
  points.append(p);axes.append(m@j['axis'])
  m=m@rotz(q[:,i]*j['axis'][2])
 return p,m,np.stack(points,axis=1),np.stack(axes,axis=1)
def targets(side):
 raw=json.loads((here/'targets.json').read_text())[side]
 goal=np.array([v[1] for v in raw])*kitchen_scale
 ori=np.array([v[2] for v in raw])@np.array([[-1,0,0],[0,0,1],[0,1,0]])
 from adjustments import refine
 goal,ori=refine(side,goal,ori,kitchen_scale)
 gap=np.clip(np.array([v[3] for v in raw])*.001,.002,.0897)
 gap*=np.interp(gap,[.002,.012,.018,.022,.04,.09],[.9,.85,.81,.85,.98,1.])
 # fingertip span from paired CTAG four-bar mechanisms
 L=np.hypot(.040359,.037365)
 theta=np.arccos((gap/2-.030141+.02565)/L)
 drive=np.clip(np.arctan2(.037365,.040359)-theta,-.91,0)
 reach=.10415+L*np.sin(theta)+.043
 flange=goal-ori[:,:,2]*reach[:,None]
 wrist=flange-.095*ori[:,:,2]
 return goal,ori,drive,reach,flange,wrist
if __name__=='__main__':
 for side in ('right','left'):
  data=prep(side)
  goal,ori,drive,reach,flange,wrist=targets(side)
  p,m,points,axes=fk(data,np.zeros((1,7)))
  shoulder=points[0,0];dis=np.linalg.norm(wrist-shoulder,axis=1)
  print(side,shoulder,dis.min(),dis.max(),np.argmax(dis));print('out of reach',sum(dis>.602),'neg',min(wrist[:,2]))
  ts=[0,90,161,240,318,386,475,620,867,904,921,936,967,1094,1142] if side=='right' else [0,48,161,318,386,442,522,580,620,705,756,871]
  for t in ts:print(t,'goal',np.round(goal[t],2),'wrist',np.round(wrist[t],2),'proj',np.round(uv(*(wrist[t]/kitchen_scale))),np.round(dis[t],3))
