from gripfit import *
import sys
g,A,ang,new,F,f,d=traj()
work=np.arange(421,866)
arm=prep('left')
prior=json.load(open('original.json'))
left=prior['left']
q0=np.array(left['q'])
q=q0.copy()
lo,hi=arm[-1]
I=np.eye(7)
vmax=np.array([float(et.parse(rob/'gino_v1_1.urdf').find(f"joint[@name='left_joint{i}']/limit").get('velocity')) for i in range(1,8)])
def solve(q):
 q=q[work].copy()
 anchor=q0[work]
 mtx=F[work];fw=f[work]
 for k in range(95):
  p,m,pts,ax=fk(arm,q)
  eRot=R.from_matrix(mtx@m.transpose(0,2,1)).as_rotvec()
  err=fw-p
  J=np.concatenate([np.cross(ax,p[:,None]-pts),.18*ax],axis=2)
  b=np.hstack((err,.18*eRot))
  smooth=gaussian_filter1d(q,sigma=3 if k<20 else 2.4,axis=0,mode='nearest')
  w=.048 if k<45 else .025
  reg=.004 if k<35 else .0015
  H=J@J.transpose(0,2,1)+I*(reg**2+w**2+(.045 if k<24 else .013)**2)
  h=np.einsum('nij,nj->ni',J,b)+reg**2*(anchor-q)+w**2*(smooth-q)
  step=np.linalg.solve(H,h[...,None])[...,0]
  for _ in range(4):
   hit=(q+step<lo)|(q+step>hi)
   if not hit.any():break
   H+=hit[:,None,:]*I
   h+=hit*(np.clip(q+step,lo,hi)-q)
   step=np.linalg.solve(H,h[...,None])[...,0]
  q=np.clip(q+step/np.maximum(1,np.abs(step).max(1)/.26)[:,None],lo,hi)
 return q
q[work]=solve(q)
a=smooth(T,421,449)*(1-smooth(T,837,865))
q=q0+(q-q0)*a[:,None]
q=(1-a[:,None])*q+a[:,None]*gaussian_filter1d(q,1.5,axis=0)
def speed(q):
 return abs(np.diff(q,axis=0)*30)/vmax
print('before',np.round(speed(q).max(0),2),np.argmax(speed(q),0))
for i in range(180):
 v=speed(q)
 idx=np.flatnonzero(v.max(axis=1)>.975)
 if len(idx)==0:break
 c=np.zeros(len(T));c[idx]=1;c[idx+1]=1
 c=gaussian_filter1d(c,2.2)
 q+=c[:,None]*(gaussian_filter1d(q,1.6,axis=0)-q)
print('after',np.round(speed(q).max(0),2),np.argmax(speed(q),0))
# Refine the complete 6D constraint where the carafe base is on or close to the table.
# This moves both the fingers and the vessel. No relative displacement is introduced.
for it in range(4):
 p,m,pts,ax=fk(arm,q)
 mRot=m@Cgrip.T
 gp=(p+m[:,:,2]*reach_at(d)[:,None])/scale-mRot@H
 clearance=seat(gp.copy(),mRot)[:,2]-gp[:,2]
 adj=clearance*smooth(T,513,523)*(1-smooth(T,784,790))
 J=np.concatenate((np.cross(ax,p[:,None]-pts),.16*ax),axis=2)
 vec=np.zeros((1143,6));vec[:,2]=adj*scale
 qr=np.linalg.solve(J@J.transpose(0,2,1)+I*.000002,(J@vec[:,:,None]))[:,:,0]
 q+=qr
assert np.max(speed(q))<1 and (q>=lo).all() and (q<=hi).all()
p,m,pts,ax=fk(arm,q)
end=p+reach_at(d)[:,None]*m[:,:,2]
# The carafe travels in the mechanical jaws' own frame after closure, including IK residuals.
Ah=m@Cgrip.T
gh=end/scale-Ah@H
a=smooth(T,521,524)*(1-smooth(T,784,787))
Ar=R.from_rotvec(R.from_matrix(Ah@A.transpose(0,2,1)).as_rotvec()*a[:,None]).as_matrix()@A
gr=g*(1-a[:,None])+gh*a[:,None]
air=gr[:,2].copy();gr=seat(gr,Ar)
gr[524:785]=gh[524:785]
de=np.linalg.norm(gh-g,axis=1)*1000
angle=R.from_matrix(Ah@A.transpose(0,2,1)).magnitude()*180/np.pi
print('angle,dist maxima',np.round([angle[524:785].max(),de[524:785].max()],1),np.argmax(angle[524:785])+524,np.argmax(de[524:785])+524)
print('height difference',np.round((gr[:,2]-air).max()*1000,4),np.argmax(gr[:,2]-air))
for t in [503,511,520,527,540,548,560,590,620,660,700,716,732,763,784,801]:
 print(t,round(de[t],1),round(angle[t],1),'px',project(gr[t],Ar[t]).round().astype(int).ravel(),'arm',np.round(uv(*(p[t]/scale)),0),'q',q[t].round(2))
left.update(q=q.tolist(),drive=d.tolist(),xyz_error_mm=(1000*np.linalg.norm(end-new,axis=1)).tolist(),angle_error_deg=angle.tolist())
json.dump(prior,open('fit.json','w'))
s={k:v.tolist() if hasattr(v,'tolist') else v for k,v in dict(start=524,end=784,pos=gr,rot=Ar,handle=H,yaw=yawGrip,width=handleWidth,drive=dr,contact_R=Cgrip,reach=reach_at(dr)).items()}
json.dump(s,open('grasp.json','w'))
