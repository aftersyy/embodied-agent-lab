from kin import *
from audit import read
def shapes(dr):
 vals=np.array([dr])
 a={'base':(np.zeros(3),np.eye(3))}
 xml=et.parse(rob/'ctag2f90d_gripper.urdf').getroot()
 for name,j in parse('ctag2f90d_gripper.urdf').items():
  p,m=a[j['parent']]
  p=p+m@j['p'];m=m@j['r']
  node=xml.find(f"joint[@name='{name}']/mimic")
  if j['axis'][2]:
   m=m@rotz(vals*j['axis'][2]*(float(node.get('multiplier')) if node is not None else 1))[0]
  a[j['child']]=(p,m)
  vis=xml.find('link[@name="'+j['child']+'"]/visual/origin')
  rv=R.from_euler('xyz',globals()['vals'](vis,'rpy','0 0 0')).as_matrix()
  vs=(read(rob/'meshes'/(j['child']+'.STL'))@rv.T+globals()['vals'](vis,'xyz','0 0 0'))@m.T+p
  yield j['child'],vs
if __name__=='__main__':
 for dr in [-.81,-.7,-.64,0.]:
  for name,v in shapes(dr):
   v*=1000
   if dr==-.81 or name=='Left_Support_Link':print(dr,name,np.round(v.min(0),3),np.round(v.max(0),3))
   if dr==-.81 and name=='Left_Support_Link':
    for z in range(144,230,5):
     c=v[(v[:,2]>=z)&(v[:,2]<z+5)]
     if len(c):print(z,c.min(0).round(3),c.max(0).round(3))
