"""Procedural laminated hard-maple texture in metric table space. No photographic sources."""
import numpy as np
def maple(w=2250,h=1400):
 rng=np.random.default_rng(74102)
 # Chosen plank boundaries run along the grain of the counter.
 edges=np.array([-.3405,-.313,-.2765,-.235,-.196,-.157,-.121,-.084,-.0485,-.014,.020,.054,.088,.123,.157,.191,.226,.262,.299,.337,.375])
 shade=np.array([.90,1.01,.89,1.02,.96,.77,1.04,.86,1.10,.92,.98,.96,1.09,.98,1.03,.92,1.07,.99,1.04,.96])
 uvx=np.linspace(-0.54,.626,w,dtype='f')
 uvy=np.linspace(-.3405,.375,h,dtype='f')
 tex=np.zeros((h,w,4),dtype='f')
 def noise(h,w,ny,nx):
  s=rng.normal(size=(ny,nx))
  s1=np.array([np.interp(np.linspace(0,nx-1,w),np.arange(nx),row) for row in s])
  f=np.linspace(0,ny-1.00001,h);i=np.floor(f).astype(int)
  return s1[i]+(s1[i+1]-s1[i])*(f-i)[:,None]
 for k,(lo,hi) in enumerate(zip(edges,edges[1:])):
  ids=np.flatnonzero((uvy>=lo)&(uvy<hi+1e-8))
  m=len(ids);x=uvx[None,:];y=uvy[ids,None]
  t=(y-lo)/(hi-lo)
  rev=rng.choice([-1,1])
  z=t if rev==1 else 1-t
  back=rng.uniform(-.8,1.45)
  # Fine wavy fibres superposed on cathedral and quarter-sawn cuts.
  warp=.035*np.sin(x*19+rng.uniform(-3,3))+.018*noise(m,w,3,14)+.0055*noise(m,w,5,55)
  q=z+warp
  if k in [1,2,5,7,9,12,15,17]:
   c=[0,-.11,-.23,0,0,-.095,0,-.074,0,.12,0,0,.27,0,0,-.19,0,.21][k]
   d=(x-c)*(5.4+rng.random()*1.45)
   phase=3.25*np.sqrt((q+1.13)**2+(d+.13*q)**2)+.26*noise(m,w,3,7)+.145*noise(m,w,4,23)+.41*np.cos(x*17+back)
   amplitude=1.18 if k in (5,7) else .77
  else:
   phase=(q*5.8+rng.uniform(-1,1)*x*8+back+.35*np.sin(10*x+1.2*back)+.18*noise(m,w,3,11))
   amplitude=rng.uniform(.24,.72)
  # Differing amounts of latewood at each annual ring.
  for j in range(rng.integers(1,4)):
   a,b=rng.uniform(-.49,.61),rng.random()
   rr=((x-a)/.022)**2+((t-b)*6)**2
   phase+=.62*np.exp(-rr*.65)
  ring=np.exp((np.cos(phase*6.283)-1)*3.6)
  multi=np.cos(phase*13.7+noise(m,w,2,80)*.22)
  fibres=noise(m,w,max(3,m//2),42)
  tint=shade[k]*(1+(.074-.33*ring+.052*multi+.057*np.sin(phase*6.283-1.2))*amplitude+.043*fibres+.036*noise(m,w,7,9)+.029*noise(m,w,13,115)+.023*rng.normal(size=(m,w)))
  tint*=1-.105*np.exp(-np.minimum(t,1-t)**2*4900)
  # Individual end joints, cut on different boards.
  for jj in np.arange(rng.uniform(-.48,.015),.52,rng.uniform(.45,.81)):
   tint*=1+rng.uniform(-.1,.095)*(x>jj)-.23*np.exp(-((x-jj)/.00062)**2)
  u,v=uv(x,y,0)
  def g(a,b,sx,sy):return np.exp(-.5*(((u-a)/sx)**2+((v-b)/sy)**2))
  # Soft occlusion at fixed appliance and plate contacts. EEVEE handles moving shadows.
  tint*=1.-.27*g(600,326,67,19)-.25*g(395,247,23,15)-.17*g(784,277,82,10)-.22*g(550,639,91,35)-.058*g(284,566,240,53)+.103*g(340,294,274,95)
  rgb=np.array([.570,.326,.168])*np.array([1,rng.uniform(.962,1.04),rng.uniform(.93,1.063)])
  c=tint[:,:,None]**np.array([.92,1.11,1.25])*rgb
  c+=((.078*g(334,305,181,61)+.048*g(745,317,190,61)+.065*g(274,645,160,39))*(1+noise(m,w,10,105)*.21))[:,:,None]
  # Gradual light falloff toward the front and brighter rear reflection.
  row=np.interp(v,[125,157,208,250,302,372,420,544,629,655,697,733],[1.37,1.4,1.31,1.1,.935,.84,.766,.78,.741,.783,.754,.756])
  row=row*(1-.21*g(595,365,62,52)-.20*g(265,319,36,52)-.14*g(411,288,29,39)+.106*g(394,327,85,57)-.145*g(230,700,33,86)-.12*g(679,645,57,110)+.073*g(36,463,86,103))
  tex[ids,:,:3]=c*np.array([.946,1.028,1.024])*row[:,:,None]
 tex[:,:,3]=1.
 tex[-1]=tex[-2];tex[0]=tex[1]
 return np.clip(tex,0,1)
def surface_material():
 tex=maple()
 h,w=tex.shape[:2]
 im=B.images.new('Maple • continuous grain | generated',width=w,height=h,alpha=False,float_buffer=False,is_data=True)
 im.pixels.foreach_set(tex.ravel());im.update();im.pack()
 m=mat('Maple · clear satin coat',(.57,.33,.17),.52)
 nodes=m.node_tree.nodes;link=m.node_tree.links.new
 b=nodes['Principled BSDF'];b.inputs['Specular IOR Level'].default_value=.29
 b.inputs['Coat Weight'].default_value=.058;b.inputs['Coat Roughness'].default_value=.31
 coords=nodes.new('ShaderNodeTexCoord');coords.location=(-900,150)
 t=nodes.new('ShaderNodeTexImage');t.image=im;t.location=(-700,150);t.extension='EXTEND'
 link(coords.outputs['Generated'],t.inputs['Vector'])
 mix=nodes.new('ShaderNodeMixRGB');mix.location=(-340,180);mix.blend_type='MULTIPLY';mix.inputs[0].default_value=1;mix.inputs[2].default_value=(*GAIN,1)
 link(t.outputs[0],mix.inputs[1]);link(mix.outputs[0],b.inputs['Base Color'])
 bump=nodes.new('ShaderNodeBump');bump.location=(-360,-160);bump.inputs['Strength'].default_value=.12;bump.inputs['Distance'].default_value=.00064
 link(t.outputs[0],bump.inputs['Height']);link(bump.outputs[0],b.inputs['Normal'])
 return m
