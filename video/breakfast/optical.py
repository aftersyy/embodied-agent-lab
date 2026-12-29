"""Camera-space approximation to acrylic sidewall reflection, refracted light and contact shadow.
No reference pixels. Projection and surface gradients come from the moving 3D carafe."""
from pathlib import Path
from modelmath import *
import cv2 as cv,numpy as np,json
data=json.loads((Path(__file__).resolve().parent/'grasp.json').read_text())
P=np.array(data['pos']);R=np.array(data['rot'])
O=np.array((0,-D*co,D*si))
def sat(x):return np.clip(x,0,1)
def reflect(im,k):
 A=R[k];p=P[k];o=(O-p)@A
 ends=p+np.array([[.018,-.013,.003],[-.012,.013,.164]])@A.T
 uu,vv=uv(*ends.T)
 y0=max(0,int(min(vv))-112);y1=min(768,int(max(vv))+113)
 x0=max(0,int(min(uu))-118);x1=min(960,int(max(uu))+103)
 Y,X=np.mgrid[y0:y1,x0:x1].astype('f')
 u=(X-cx)/f;v=(cy-Y)/f
 vx,vy,vz=[a*u+b*(co+si*v)+c*(co*v-si) for a,b,c in A.T.astype('f')]
 ax=.035/.185;ay=-.029/.185;taper=.005/.146
 x=o[0]-.018+ax*o[2];y=o[1]+.013+ay*o[2]
 rx=vx+ax*vz;ry=vy+ay*vz;rz=taper*vz
 rad=.049+taper*(o[2]-.013)
 val=np.maximum(.0000001,rx**2+ry**2-rz**2)
 cross=rx*x+ry*y-rz*rad
 disc=cross**2-val*(x*x+y*y-rad**2)
 d=(-cross-np.sqrt(np.maximum(disc,0)))/val
 z=o[2]+vz*d;nx=(x+d*rx)/.051;ny=(y+d*ry)/.051
 facing=sat(np.sqrt(np.maximum(0,disc))/.053)
 side=(disc>0)*sat((.165-z)*670)*sat((z-.003)*550)
 ph=np.arctan2(ny,nx)
 gl=np.exp(-((nx-.68)/.059)**2)+.4*np.exp(-((nx-.572)/.023)**2)+.44*np.exp(-((nx+.557)/.065)**2)
 gl*=.45+.55*np.sin(23*z+ph)**2
 base=im[y0:y1,x0:x1].astype('f')
 g=cv.cvtColor(base,cv.COLOR_BGR2GRAY)
 # Occlusion gate keeps the dark metal, cap and bright hard edges intact.
 tea=sat((base[:,:,2]-base[:,:,0]-21)/31)*sat((158-g)/48)
 acrylic=sat((g-90)/67)*sat((236-g)/33)
 body=side*sat(acrylic+tea)
 glaze=gl*(7+9*acrylic)-5.0*(1-facing)**.8+1.6*np.sin(18*ph+4*z)
 phase=112*z+3*np.sin(7*ph)+np.sin(2*ph+117*z)
 haze=np.sin(84*ph+72*z)*np.sin(78*ph+53*z+3)+np.sin(7*ph+11*z)
 lum=body*(glaze+haze+tea*(2.2*np.sin(phase)+1.3*np.sin(5*ph+phase*.2)))
 # Transmission through the drink and caustic on the work surface.
 ux,uy=uu[0],vv[0]
 above=sat(1.-ends[0,2]*8.)
 rho=((X-ux+1)/56.)**2+((Y-uy-1)/46.)**2
 footprint=np.exp(-rho*.64)
 shadow=above*sat((g-90)/66)*(-19*footprint-6*np.exp(-((rho-.76)/.49)**2))
 lum+=shadow
 base+=lum[:,:,None]
 base[:,:,0]-=footprint*5*above
 base[:,:,2]+=footprint*2.3*above
 # A shallow glow near the liquid surface and an irregular reflection of the ceiling strip.
 # Determine the local upper amber boundary from the render, with a soft gate.
 upright=sat((A[2,2]-.73)*5)
 if upright:
  a=cv.GaussianBlur(tea,(9,9),2.)
  edge=sat((a-np.roll(a,5,axis=0))*.83)
  edge[:6]=0
  w=sat((Y-uy+96)/15)*sat((uy-Y-9)/14)
  wave=3.7*np.sin(.164*X+.52*np.sin(.088*k)+.061*Y)+2.8*np.sin(.48*X+.15*Y)
  xx=np.exp(-((X-ux+17)/22)**2)
  hot=(19+39*xx)*(1+.29*np.sin(3*wave))
  base+=(((edge*hot+7*xx*tea)*sat((1.35-rho)*1.7))*w*upright)[:,:,None]
  base[:,:,0]+=(tea*7*w*upright)
 # A small imperfect reflection band across the clear wall, sensitive to rotation.
 line=(np.abs(nx+.18)<.55)*np.exp(-((z-.157-.004*np.cos(5*ph))/.0015)**2)
 base+=(line*19*body)[:,:,None]
 im[y0:y1,x0:x1]=np.clip(base,0,255).astype('uint8')
 return im
