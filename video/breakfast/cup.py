group('05 | Glass tumbler')
def make_amber_cup():
 # Rounded, drafted walls derived from the reference silhouette, local dimensions in metres.
 import numpy as np
 origin=null('Glass · embossed',(-.1195,.2185,0))
 glass_tint=mat('Olive glass | pressed dimples',(.139,.11,.052),.315,.0,.0,1.49)
 nt=glass_tint.node_tree;b=nt.nodes['Principled BSDF']
 b.inputs['Specular IOR Level'].default_value=.26
 b.inputs['Coat Weight'].default_value=.075
 b.inputs['Coat Roughness'].default_value=.135
 glass_tint.surface_render_method='BLENDED'
 glass_tint.use_backface_culling=True
 glass_tint.use_transparency_overlap=False
 b.inputs['Alpha'].default_value=.986
 attr=nt.nodes.new('ShaderNodeAttribute');attr.attribute_name='PressedTint';attr.location=(-440,250)
 nt.links.new(attr.outputs['Color'],b.inputs['Base Color'])
 nt.links.new(attr.outputs['Color'],b.inputs['Emission Color'])
 b.inputs['Emission Strength'].default_value=.69
 # Staggered dot pattern impressed into the wall. Colour and relief vary with the mould.
 nv=46*8;nh=141
 ts=np.arange(nv)*2*np.pi/nv
 def wall(inner):
  zs=np.linspace(.002,.0928,nh)
  z=zs[:,None]
  radii=np.interp(z,[.002,.006,.013,.028,.049,.067,.080,.092],[.0228,.0240,.0255,.0291,.0329,.0352,.0359,.0359])
  ys=np.interp(z,[.002,.0928],[.0006,-.0006])
  xs=np.interp(z,[.002,.0928],[.0015,-.00265])
  stretch=np.interp(z,[.002,.0928],[1.01,1.099])
  axial=(z-.003)/.00352
  a=(ts[None,:]+.016)*46/tau
  # Small mould irregularities break up perfectly repetitive highlights.
  a=a+.089*np.sin(4.3*axial+1.4*np.cos(2.4*a))+ .078*np.sin(a*1.21+axial*.45)
  axial=axial+.09*np.cos(a*2.0+axial*.82)
  edge=np.sin(ts[None,:]+.136)**2
  relief=(np.cos(pi*axial)*np.cos(tau*a)+1)*.5
  dot=relief**2.1
  dot=dot*(1.+.03*np.sin(3*axial+np.sin(a)*3.5))
  fade=np.clip((z-.008)/(.03 if inner else .053),0.,1.)*np.clip((.092-z)/.005,0.,1.)
  r=radii- (.00148 if inner else 0)+(.00053 if inner else .00028)*(dot-.2)*fade
  xyz=np.stack((xs+r*np.cos(ts),ys+stretch*r*np.sin(ts),np.broadcast_to(z,r.shape)),axis=-1)
  if inner:
   col=np.array([.433,.414,.265]);v=(1-.93*dot*fade*(.80+.20*edge))*(.71+.29*edge)
  else:
   col=np.array([.296,.254,.138]);v=(1-.59*dot*fade)*(.82+.04*z/.092)*(.935+.065*edge)
  rng=np.random.default_rng(88 if inner else 89)
  v=v*(1+np.clip(rng.normal(0,.075,size=v.shape),-.15,.15))
  colors=np.concatenate((col*v[:,:,None],np.ones((*v.shape,1))),axis=-1)
  return xyz,colors
 out,c1=wall(False);inside,c2=wall(True)
 vs=np.concatenate((out,inside[::-1]),axis=0)
 cols=np.concatenate((c1,c2[::-1]),axis=0)
 fs=[(j*nv+k,j*nv+(k+1)%nv,(j+1)*nv+(k+1)%nv,(j+1)*nv+k) for j in range(2*nh-1) for k in range(nv)]
 surface=mesh('Glass | honeycomb relief',vs.reshape(-1,3).tolist(),fs,glass_tint,origin,smooth=True)
 ca=surface.data.color_attributes.new(name='PressedTint',type='FLOAT_COLOR',domain='POINT')
 ca.data.foreach_set('color',cols.flatten().astype('f'))
 # Increasing amber absorption below the lip as the liquid rises.
 mix=nt.nodes.new('ShaderNodeMixRGB');mix.blend_type='MULTIPLY';mix.location=(-230,-155)
 mix.inputs[2].default_value=(.66,.63,.66,1)
 nt.links.new(attr.outputs['Color'],mix.inputs[1])
 mask=surface.data.attributes.new(name="Attenuation",type='FLOAT',domain='POINT')
 vals=np.clip((.097-vs[:,:,2])/.021,.47,1.)
 vals[nh:]*=.24
 mask.data.foreach_set('value',vals.flatten().astype('f'))
 m=nt.nodes.new('ShaderNodeAttribute');m.attribute_name='Attenuation';m.location=(-600,-245)
 gain=nt.nodes.new('ShaderNodeMath');gain.operation='MULTIPLY';gain.location=(-420,-228)
 nt.links.new(m.outputs['Fac'],gain.inputs[0]);nt.links.new(gain.outputs[0],mix.inputs[0])
 for _f,_v in [(565,0.),(710,1.)]:
  gain.inputs[1].default_value=_v;gain.inputs[1].keyframe_insert(data_path='default_value',frame=_f)
 nt.links.new(mix.outputs['Color'],b.inputs['Base Color'])
 nt.links.new(mix.outputs['Color'],b.inputs['Emission Color'])
 tint=mat('Amber glass | foot',(.086,.067,.031),.31,.02)
 cyl('Amber glass base',(.0015,.0006,.0025),.0223,.00475,tint,.0017,origin)
 lip=mat('Amber glass | rolled lip',(.033,.027,.016),.26,.19)
 wire('Fine rolled edge',[(-.00265+.03545*cos(a),-.0006+.0391*sin(a),.0928) for a in ts[::3]],.00092,lip,origin,True)
 # Thin feathered occlusion on the tabletop beneath the thick tinted foot.
 contact=mat('Amber base | contact tint',(.125,.039,.001),.95)
 contact.surface_render_method='BLENDED'
 contact.use_transparency_overlap=False
 n=contact.node_tree.nodes;l=contact.node_tree.links.new
 b=n['Principled BSDF']
 at=n.new('ShaderNodeAttribute');at.attribute_name='AmberAO';at.location=(-420,150)
 l(at.outputs['Fac'],b.inputs['Alpha'])
 steps=72
 p=[]
 alphas=[]
 for rad,a in [(0.00001,.49),(.0205,.49),(.025,.40),(.032,.29),(.043,.13),(.061,.02),(.076,0.)]:
  for i in range(steps):
   t=tau*i/steps;p.append((.0017+rad*cos(t),-.004+rad*.90*sin(t),.000095));alphas.append(a)
 fcs=[(j*steps+i,(j+1)*steps+i,(j+1)*steps+(i+1)%steps,j*steps+(i+1)%steps) for j in range(6) for i in range(steps)]
 o=mesh('Amber glass | contact penumbra',p,fcs,contact,origin)
 ac=o.data.attributes.new(name='AmberAO',type='FLOAT',domain='POINT')
 ac.data.foreach_set('value',np.array(alphas,dtype='f'))
 o.visible_shadow=False
 return origin
cup=make_amber_cup()

def add_tea_cup(cup):
 tea=mat('Brew · in embossed cup',(.174,.126,.064),.48)
 n=lathe('Tea in glass',[(.0001,.0001),(.017,.0001),(.023,.029),(.0001,.029)],tea,cup)
 n.location=(.0008,.0006,.004)
 return n
def update_tea_cup(teacup,drinkpct):
 s0=min(1.,.04+drinkpct*5.)
 teacup.scale=(s0,s0,.002+drinkpct);key(teacup,'scale')
