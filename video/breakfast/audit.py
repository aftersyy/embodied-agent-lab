import os,numpy as np
from pathlib import Path
rob=Path(os.environ.get('ROB',Path(__file__).resolve().parent/'robot'))
def read(file):
 return np.fromfile(file,offset=84,dtype=[('n','3f'),('v','9f'),('a','u2')])['v'].reshape(-1,3)
if __name__=='__main__':
 for p in [*rob.glob('mesh/right*'),*rob.glob('meshes/*')]:
  a=read(p)
  print(p.name,*(np.round(v*1000,2) for v in (a.min(axis=0),a.max(axis=0))))
  if p.name in ('base_link_with_camera.STL','Left_Support_Link.STL','right_link7.stl'):
   for z in range(-90,111,10):
    b=a[(a[:,2]>=z*.001)&(a[:,2]<(z+10)*.001)]
    if len(b):print(z,*[np.round(v[:2]*1000,1) for v in (b.min(axis=0),b.max(axis=0))])
