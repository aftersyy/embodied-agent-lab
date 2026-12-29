from gripmesh import *
from scipy.optimize import brentq
def gapd(d):
 v=dict(shapes(d))['Left_Support_Link']
 return v[:,0].min()
dr=brentq(lambda d:gapd(d)-.0063,-.91,0)
dims=dict(shapes(dr))
A=dims['Left_Support_Link'];amin=A[A[:,0]<A[:,0].min()+.0002]
scale=kitchen_scale
U=np.array([[-1,0,0],[0,0,1],[0,1,0]])
if __name__=='__main__':
 for ang in [-8,-17,-24,-30]:
  for reach in [.199,.208,.212]:
   H=np.array([-.098,.01,.137])
   F=R.from_euler('ZX',[ang,-8],degrees=True).as_matrix()@U
   x=((dims['Right_Support_Link']-np.array([0,0,reach]))@F.T)/scale+H
   j=x[:,2];r=np.hypot(x[:,0]-(.018-.035*np.minimum(j/.185,1)),x[:,1]-(-.013+.029*np.minimum(j/.185,1)))
   print(ang,reach,'nearest',round((r-.054).min()*1000,1),'point',x[np.argmin(r)].round(3))
