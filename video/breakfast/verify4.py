"""Check CTAG support meshes against the carafe, in zero-based video frames and physical mm."""
import sys
sys.dont_write_bytecode=True
from gripmesh import shapes
import kin as k
import numpy as np,json
from scipy.spatial.transform import Rotation as R
from pathlib import Path
root=Path(__file__).resolve().parent
def load(file):return json.loads((root/file).read_text())
G=load('grasp.json');D=load('fit.json')
k.body=D['body'];sc=D['scale']
T=np.arange(418,866);start=G.get('start',511);end=G.get('end',789)
hold=(T>=start)&(T<=end)
d=np.array(D['left']['drive'])[T]
pos,m,*_=k.fk(k.prep('left'),np.array(D['left']['q'])[T])
A=np.array(G['rot'])[T]
F=A.transpose(0,2,1)@m
P=np.einsum('ijk,ij->ik',A,pos/sc-np.array(G['pos'])[T])*1000
def fourbar(d):return np.column_stack((np.cos(d),np.sin(d),np.ones_like(d)))
ds=[G['drive'],0,-.38]
links=[dict(shapes(v)) for v in ds]
H=np.array(G['handle'])*1000;W=G['width']*1000
Q=R.from_euler('z',G['yaw'],degrees=True).as_matrix()
def support(side):
 name=side+'_Support_Link'
 ref=links[0][name]
 delta=np.array([o[name][0]-ref[0] for o in links])
 assert all(np.max(abs(o[name]-ref-a))<1e-9 for o,a in zip(links,delta))
 offs=fourbar(d)@np.linalg.solve(fourbar(ds),delta)
 base=P+np.einsum('ijk,ik->ij',F,offs)*1000/sc
 return ref*1000,base
from scipy.spatial import ConvexHull
from math import sin,cos,pi
import ast,textwrap
from types import SimpleNamespace
def handle_loops():
 # Execute only the ring-coordinate expressions from the local mesh builder.
 # This also follows changes in neck length, side angle and crown curvature.
 source=(root/'handle.py').read_text()
 rr_src=next(n for n in ast.parse((root/'kitchen.py').read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='rr')
 namespace=dict(h=SimpleNamespace(x=H[0]/1000,y=H[1]/1000,z=H[2]/1000),w=W/1000,
     a=np.radians(G['yaw']),lock=G,Vector=np.array,pi=pi,sin=sin,cos=cos,
     Matrix=SimpleNamespace(Rotation=lambda a,n,ax:R.from_euler(ax,a).as_matrix()))
 exec(ast.unparse(rr_src),namespace)
 ring_code=source[source.index(' rows='):source.index(' o=mesh(')]
 exec(textwrap.dedent(ring_code),namespace)
 return np.asarray(namespace['vs']).reshape(-1,namespace['n'],3)*1000
def lathe(points,n):
 phi=np.arange(n)*2*pi/n
 return np.vstack([np.array([x+r*np.cos(phi),y+r*np.sin(phi),z+0*phi]).T for x,y,z,r in points])
def box(p,s):
 return np.array(np.meshgrid(*[[i-j/2,i+j/2] for i,j in zip(p,s)])).reshape(3,8).T
def vessel():
 # Straight walls use the mesh's exact 96-gon, including the varying centre line.
 # For bevels and the thin torus we use outer enclosures, never inner proxies.
 shell=[(44,2),(47,6),(49,13),(54,159),(53,171),(50,180)]
 out=[('body',lathe([(18-35*z/185,-13+29*z/185,z,r) for r,z in shell],96))]
 for name,zc,rad,h,n in [('collar',178,55.3,25,48),('cap',193,56.9,9,48),('lip',192,57.3/cos(pi/90),1.4,90)]:
  out.append((name,lathe([(-16,21,zc+i*h/2,rad) for i in (-1,1)],n)))
 out.extend([('lever',box((-6,18,201.4),(94,23,9))),('spout',box((41,21,190),(26,28,12)))])
 loops=handle_loops()
 for j,(a,b) in enumerate(zip(loops,loops[1:])):
  name='foot'+str(j) if j<3 else ('grip' if j==3 else 'crown'+str(j))
  out.append((name,np.vstack([a,b])))
 return out
def reduce_planes(pts):
 hull=ConvexHull(pts)
 normals=hull.equations[:,:3]
 normals=normals[np.unique(normals.round(9),axis=0,return_index=True)[1]]
 return normals
def clearance(V,part):
 # A positive projected gap is a rigorous lower bound to Euclidean clearance,
 # valid for whole triangles, not just their vertices. A negative value bounds
 # penetration, and is exact when the extreme point lies on a flat pad face.
 n=reduce_planes(part)
 extra=np.vstack((np.eye(3),Q.T))
 n=np.vstack((extra,-extra,n))
 radius=(part@n.T).max(0)
 M=len(V);out=np.empty(M);ids=np.empty(M,dtype=int);q=np.arange(M)
 for lo in range(0,M,16):
  v=V[lo:lo+16]
  d=(v@n.T).min(1)-radius
  ids[lo:lo+16]=d.argmax(1)
  out[lo:lo+16]=d.max(1)
 normal=n[ids]
 j=np.einsum('ijk,ik->ij',V,normal).argmin(1)
 return out*sc,normal,V[q,j]
from itertools import combinations
from functools import lru_cache
@lru_cache(maxsize=64)
def triples(n):
 return np.array(list(combinations(range(n),3)))
def triangle_minimum(D):
 # Minimise maximum signed face distance over all barycentric combinations
 # of the three STL vertices. Keep adding violated half-spaces until exact.
 # The constraints are 2-D barycentric coordinates and one scalar depth.
 active=[int(D.min(axis=0).argmax())]
 for _ in range(12):
  d=D[:,active]
  M=np.vstack((np.column_stack(((d[1:]-d[0]).T,-np.ones(len(active)))),[[-1,0,0],[0,-1,0],[1,1,0]]))
  b=np.r_[-d[0],0,0,1]
  ix=triples(len(b));mat=M[ix];rhs=b[ix]
  use=np.abs(np.linalg.det(mat))>1e-13
  trial=np.linalg.solve(mat[use],rhs[use,...,None])[...,0]
  trial=trial[(trial@M.T-b).max(1)<1e-8]
  if not len(trial):break
  u,v,r=trial[trial[:,2].argmin()];bary=np.array([1-u-v,u,v])
  residual=bary@D;worst=int(residual.argmax())
  if residual[worst]<r+1e-8:return bary
  if worst in active:break
  active.append(worst)
 from scipy.optimize import linprog
 lp=linprog([0.,0.,0.,1.],A_ub=np.column_stack((D.T,-np.ones(D.shape[1]))),b_ub=np.zeros(D.shape[1]),A_eq=[[1.,1.,1.,0.]],b_eq=[1.],bounds=[(0,1)]*3+[(None,None)],method='highs')
 if not lp.success:raise RuntimeError(lp.message)
 return lp.x[:3]
def narrow_phase(vertices,B,idx,parts,planes):
 # Split a support back into all original STL triangles close to contact.
 # Remote parts need no refinement because separation has been proved.
 verts,rev=np.unique(vertices,axis=0,return_inverse=True)
 tri=rev.ravel().reshape(-1,3)
 for name,c in parts:
  gap,norm,where=planes[name]
  near=np.flatnonzero(gap<.075)
  if not len(near):continue
  n=reduce_planes(c)
  bias=(c@n.T).max(0)
  for u in near:
   j=idx[u]
   points=(verts/sc)@F[j].T+B[j]
   d=(points@n.T-bias)*sc
   single=d.max(1);k=int(single.argmin());best=single[k]
   witness=points[k];direction=n[d[k].argmax()]
   if gap[u]<best-1e-8:
    # A triangle cannot beat the best result if even its closest point
    # along a single face normal is farther than that best result.
    lo=np.minimum(np.minimum(d[tri[:,0]],d[tri[:,1]]),d[tri[:,2]]).max(1)
    candidates=np.flatnonzero(lo<best-1e-8)
    for k in candidates[np.argsort(lo[candidates])]:
     if lo[k]>=best-1e-8:break
     ids=tri[k];bary=triangle_minimum(d[ids]);signed=bary@d[ids]
     if signed.max()<best:
      best=signed.max();witness=bary@points[ids];direction=n[signed.argmax()]
   gap[u]=best;norm[u]=direction;where[u]=witness
def pad_witness(side,vertices,B):
 # Track specific material points chosen on the first closed frame, not
 # repeated nearest points. Ray-hit the actual STL for the pad centre.
 sign=-1 if side=='Left' else 1
 j=np.flatnonzero(hold)[0]
 pt=((vertices/sc)@F[j].T+B[j]-H)@Q
 margin=sign*pt[:,0]-W/2
 mask=(abs(pt[:,1])<=9-3.55)&(pt[:,2]+H[2]>=91)&(pt[:,2]+H[2]<=155)
 if not mask.any():raise RuntimeError('No inner-pad vertex above the handle flats')
 i=np.argmin(np.where(mask,margin,np.inf))
 tri=pt.reshape(-1,3,3);a=tri[:,:,1:]
 s=a[:,[1,2,0],0]*a[:,[2,0,1],1]-a[:,[1,2,0],1]*a[:,[2,0,1],0]
 mask=((s.max(1)<=1e-9)|(s.min(1)>=-1e-9))&(abs(s.sum(1))>1e-8)
 w=s[mask]/s[mask].sum(1)[:,None]
 x=np.sum(w*tri[mask,:,0],axis=1)*sign
 if not len(x):raise RuntimeError('Grip centre ray missed the jaw')
 centre=np.sum(vertices.reshape(-1,3,3)[mask][x.argmin()]*w[x.argmin(),:,None],0)
 out={};traces=[]
 for tag,v in [('edge',vertices[i]),('centre',centre)]:
  jug=F@(v/sc)+B
  local=(jug-H)@Q
  gap=(sign*local[:,0]-W/2)*sc
  slide=np.linalg.norm(local[:,1:]-local[j,1:],axis=1)*sc
  out[tag]=dict(jug_xyz_mm=jug[j].tolist(),gap_min_mm=float(min(gap[hold])),gap_max_mm=float(max(gap[hold])),max_tangential_slip_mm=float(max(slide[hold])),max_3d_drift_mm=float(max(np.linalg.norm(jug[hold]-jug[j],axis=1))*sc))
  traces.extend((gap,slide))
 return out,traces
def audit(side,parts):
 vertices,B=support(side)
 hull=vertices[ConvexHull(vertices).vertices]
 # A rigid hold may have hundreds of positions with identical gripper-to-jug transforms.
 _,idx,rev=np.unique(np.c_[F.reshape(len(F),-1),B].round(10),axis=0,return_index=True,return_inverse=True)
 rev=rev.ravel()
 U=(hull/sc)@F[idx].transpose(0,2,1)+B[idx,None,:]
 categories={'body':['body'],'lid':['collar','cap','lip','lever','spout'],'handle':[n for n,_ in parts[6:]],'grip':['grip'],'crown':[n for n,_ in parts if n.startswith('crown')],'foot':[n for n,_ in parts if n.startswith('foot')]}
 planes={n:clearance(U,c) for n,c in parts}
 narrow_phase(vertices,B,idx,parts,planes)
 summary={};traces=[]
 for name,fields in categories.items():
  d=np.array([planes[c][0] for c in fields])
  gap=d.min(0)[rev];j=int(np.argmin(gap));u=rev[j];part=fields[d[:,u].argmin()]
  _,ns,vs=planes[part];direction=ns[u];v=vs[u]
  rem=(v-B[j])@F[j]*sc
  item=dict(closest_bound_mm=float(gap[j]),max_intrusion_bound_mm=float(max(0,-gap[j])),frame=int(T[j]),component=part,jug_xyz_mm=v.tolist(),outward_in_jug=direction.tolist(),support_xyz_at_reference_drive_mm=rem.tolist(),hold_bound_mm=float(gap[hold].min()),count_over_1um=int((gap<-.001).sum()))
  summary[name]=item;traces.append(gap)
  print(f'{side:5s} {name:7s} {gap[j]:10.6f} mm at {T[j]} ({part})  jug {v.round(4)}  n {direction.round(5)}')
 contact,pt=pad_witness(side,vertices,B)
 print(side,'edge and centre signed gaps',*[f"{c['gap_min_mm']:.8f}" for c in contact.values()],'max slide',max(c['max_tangential_slip_mm'] for c in contact.values()))
 penetration=np.maximum(0,-np.asarray(traces[:3]))
 frame_data=np.array([T,*traces,*penetration,*pt]).T
 frame_data[~hold,-4:]=np.nan
 data=[[int(row[0]),*(round(float(x),10) if np.isfinite(x) else None for x in row[1:])] for row in frame_data]
 return dict(summary=summary,pad=contact,per_frame=data)
def main():
 parts=vessel()
 results=dict(handle=G['handle'],yaw=G['yaw'],scale=sc,width_mm=W*sc,frame_index='0-based, inclusive',frames=[int(T[0]),int(T[-1])],hold=[start,end],units='Distances in physical mm. Jug XYZ are local mm before the table scale of '+str(sc)+'.',scope='CTAG support STL meshes of the left robotic arm vs the closed vessel, collar, lid, spout, control and all paired handle sections including the crown. No water, seam decals or droplets.',method='Signed separating-plane lower bounds on whole triangles, using enclosing convex hulls of each pair of handle rings, exact outer vessel mesh and unrounded lid envelopes. Positive values certify separation. Within 0.075 mm, signed max-plane distance is minimized over full STL triangles (1e-8 mm objective tolerance). Negative magnitudes are upper bounds, not evidence of collision unless witnessed on the actual flat. Pad witnesses are fixed mesh points, tracked in the handle frame. Contact centre uses the first triangle hit of the handle-normal ray. Pose deduplication at 1e-10 in local mm and rotation entries.',columns=['frame','body_bound','lid_bound','handle_bound','grip_bound','crown_bound','foot_bound','body_max_intrusion','lid_max_intrusion','handle_max_intrusion','edge_gap','edge_slip','centre_gap','centre_slip'])
 for side in ['Left','Right']:results[side+'_Support_Link']=audit(side,parts)
 results['max_intrusion_bound_mm']=max(p['max_intrusion_bound_mm'] for side in ('Left','Right') for p in results[side+'_Support_Link']['summary'].values())
 results['max_pad_slip_mm']=max(p['max_tangential_slip_mm'] for side in ('Left','Right') for p in results[side+'_Support_Link']['pad'].values())
 print('Max intrusion bound (mm):',results['max_intrusion_bound_mm'],'  max tangential slip (mm):',results['max_pad_slip_mm'])
 (root/'contact4.json').write_text(json.dumps(results,ensure_ascii=False,allow_nan=False,indent=None,separators=(',',':')))
if __name__=='__main__':main()
