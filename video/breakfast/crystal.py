"""EEVEE carafe pass. The tea fill is solved from the actual animated carafe.
Horizontal free surface; optical absorption, glints and spray are approximations."""
def refine_drink():
 import numpy as np
 import random as _rnd
 from mathutils import Vector
 rng=_rnd.Random(62514)
 group('11 | Optics • reservoir and falling stream')
 # Reconstruct the inner vessel from its actual circular sections.
 xyz=np.array([tuple(v.co) for v in liquid.data.vertices])
 rings=[]
 for z in np.unique(xyz[:,2]):
  ring=xyz[np.abs(xyz[:,2]-z)<1e-6]
  center=ring.mean(axis=0);radius=np.mean(np.linalg.norm(ring-center,axis=1))
  if radius>.001:rings.append((*center,radius))
 xs,ys,zs,rs=np.asarray(rings).T
 dz=(zs[-1]-zs[0])/196
 z=zs[0]+(np.arange(196)+.5)*dz
 xx,yy,r=[np.interp(z,zs,a) for a in [xs,ys,rs]]
 def fraction_upright(height):
  return float(np.sum(r*r*np.clip((height-z)/dz+.5,0.,1.)))
 start=fraction_upright(.049)
 end=fraction_upright(.035)
 def resolve(m,t):
  # Integrate the circular segment of each slice lying below the world water plane.
  h=m[2,3]+xx*m[2,0]+yy*m[2,1]+z*m[2,2]
  rd=np.maximum(r*np.hypot(m[2,0],m[2,1]),.00035)
  f=float(np.clip((t-563)/149,0,1)); f=f*f*(3-2*f)
  target=start+(end-start)*f
  low=(h-rd).min();high=(h+rd).max()
  for _ in range(18):
   mid=(low+high)*.5
   u=np.clip((mid-h)/rd,-1.,1.)
   val=np.sum(r*r*(np.arccos(-u)+u*np.sqrt(np.maximum(0.,1-u*u))))/np.pi
   if val>target:high=mid
   else:low=mid
  return float((low+high)*.5)
 saved=S.frame_current
 level.animation_data_clear();flow.data.animation_data_clear()
 depth=max(v.co.z for v in level.data.vertices)
 nozzle=Vector((.053,.021,.19))
 points=flow.data.splines[0].points
 anchors=sorted(set([0,1142,*range(0,1143,48),*range(482,827,3),*range(552,719)]))
 positions={}
 # Sample before inserting, so curve evaluation never perturbs the IK bake.
 for i in anchors:
  S.frame_set(i+1)
  m=kroot.matrix_world.inverted()@jug.matrix_world
  positions[i]=(m.copy(),kroot.matrix_world.inverted()@cup.matrix_world)
 for i in anchors:
  m,cm=positions[i];height=resolve(np.asarray(m),i)
  level.location=(m.translation.x,m.translation.y,height-depth)
  level.keyframe_insert(data_path='location',frame=i+1)
  if not 552<=i<=718:continue
  nozzle_pos=m@nozzle
  # The path begins at the moving spout and curves down under gravity.
  ramp=min(1.,max(0.,(i-554)/8.),max(0.,(715-i)/10.))
  strength=.55+.45*(min(1.,max(0.,(i-578)/65.)))
  target=cm@Vector((.001+.003*sin(i*.104),.0007+.004*cos(i*.08),.050+.004*sin(i*.29)))
  for j,p in enumerate(points):
   a=j/(len(points)-1);wiggle=a*(1.-a)
   q=nozzle_pos.lerp(target,a)
   vertical=max(.018,nozzle_pos.z-target.z)
   q.z+=wiggle*vertical*.72
   q.x+=wiggle*.0028*sin(13*a-i*.82)
   q.y+=wiggle*.0025*cos(8*a-i*.73)
   p.co=(*q,1)
   p.radius=(1.16-.44*a)*(.94+.12*sin(14*a-i*.89)+.07*sin(28*a-i*.63))
   for attr in ('co','radius'):p.keyframe_insert(data_path=attr,frame=i+1)
  flow.data.bevel_depth=.00218*ramp*strength
  flow.data.keyframe_insert(data_path='bevel_depth',frame=i+1)
 S.frame_set(saved)
 # Shallow supported meniscus, faint highlights and amber optical thickness.
 clear=mat('Carafe | brewed amber',(.37,.233,.072),.165,.01,0,1.333)
 clear.surface_render_method='BLENDED';clear.use_backface_culling=True
 clear.use_transparency_overlap=False
 liquid.data.materials.clear();liquid.data.materials.append(clear)
 liquid.visible_shadow=False
 nt=clear.node_tree;nodes=nt.nodes;link=nt.links.new
 b=nodes['Principled BSDF']
 b.inputs['Alpha'].default_value=.962
 b.inputs['Coat Weight'].default_value=.29
 b.inputs['Coat Roughness'].default_value=.055
 b.inputs['Specular IOR Level'].default_value=.43
 def nd(kind,x,y):
  a=nodes.new('ShaderNode'+kind);a.location=(x,y);return a
 def calc(op,u,v,x=-530,y=0):
  a=nd('Math',x,y);a.operation=op
  for i,p in enumerate([u,v]):
   if isinstance(p,(int,float)):a.inputs[i].default_value=p
   else:link(p,a.inputs[i])
  return a.outputs[0]
 def rampnode(src,palette,x=-370,y=380):
  c=nd('ValToRGB',x,y);link(src,c.inputs[0])
  for e,(v,color) in zip(c.color_ramp.elements,[palette[0],palette[-1]]):
   e.position=v;e.color=(*color,1.)
  for v,color in palette[1:-1]:c.color_ramp.elements.new(v).color=(*color,1.)
  return c.outputs[0]
 top=nd('TexCoord',-1350,350);top.object=level
 sep=nd('SeparateXYZ',-1140,350);link(top.outputs['Object'],sep.inputs[0])
 h=calc('MULTIPLY',calc('SUBTRACT',depth,sep.outputs['Z'],-960,360),22,-780,360)
 col=rampnode(h,[(0,(.402,.198,.057)),(.03,(.393,.23,.073)),(.20,(.419,.242,.079)),(.62,(.466,.30,.123)),(1,(.389,.262,.127))],-520,370)
 # Nearer, thinner layers transmit bright ochre light. The opposite side reflects the room.
 front=calc('MULTIPLY',calc('SUBTRACT',.036,sep.outputs['Y'],-960,680),11,-780,680)
 surface_tint=rampnode(front,[(0,(.121,.109,.089)),(.23,(.117,.092,.065)),(.52,(.112,.081,.042)),(.83,(.142,.091,.03)),(1,(.173,.102,.033))],-560,700)
 join=nd('MixRGB',-230,390)
 mixdepth=calc('MULTIPLY',h,28.,-400,180);mixdepth.node.use_clamp=True
 link(mixdepth,join.inputs[0]);link(surface_tint,join.inputs[1]);link(col,join.inputs[2])
 tex=nd('TexCoord',-1680,1200);tex.object=jug
 proj=nd('SeparateXYZ',-1460,1200);link(tex.outputs['Object'],proj.inputs[0])
 hx=calc('ADD',proj.outputs['X'],calc('MULTIPLY',proj.outputs['Z'],.189,-1290,1350),-1100,1390)
 hx=calc('SUBTRACT',hx,.018,-940,1380)
 hy=calc('SUBTRACT',proj.outputs['Y'],calc('MULTIPLY',proj.outputs['Z'],.157,-1290,1110),-1100,1080)
 hy=calc('ADD',hy,.013,-940,1060)
 r2=calc('ADD',calc('MULTIPLY',hx,hx,-750,1310),calc('MULTIPLY',hy,hy,-750,1090),-570,1160)
 radial=calc('MULTIPLY',r2,438,-400,980)
 glint=rampnode(radial,[(0,(0,0,0)),(.70,(0,0,0)),(.86,(.018,.018,.015)),(.922,(.235,.201,.165)),(.953,(.01,.009,.007)),(1,(0,0,0))],-180,920)
 shine=nd('MixRGB',35,700);shine.blend_type='ADD'
 cut=calc('SUBTRACT',1.,calc('MULTIPLY',h,32,-590,105),-350,60);cut.node.use_clamp=True
 back=calc('SUBTRACT',.92,front,-330,1440);back.node.use_clamp=True
 tremor=nd('TexNoise',-190,1740);link(top.outputs['Object'],tremor.inputs[0]);tremor.inputs['Scale'].default_value=127;tremor.inputs['Detail'].default_value=1.
 gl=calc('MULTIPLY',cut,back,80,1160)
 sparkle=calc('MULTIPLY',gl,calc('MULTIPLY',tremor.outputs['Fac'],2.1,40,1390),165,1380)
 link(sparkle,shine.inputs[0]);link(join.outputs[0],shine.inputs[1]);link(glint,shine.inputs[2])
 link(join.outputs[0],b.inputs['Base Color']);link(shine.outputs[0],b.inputs['Emission Color'])
 b.location=(330,420);nodes['Material Output'].location=(690,460)
 b.inputs['Emission Strength'].default_value=.54
 # Emulate transmitted light when the carafe is lifted clear of the table.
 for i,powr in [(0,.39),(525,.39),(555,.78),(590,1.82),(625,2.48),(700,3.35),(731,.72),(757,.25)]:
  b.inputs['Emission Strength'].default_value=powr
  b.inputs['Emission Strength'].keyframe_insert(data_path='default_value',frame=i+1)
 grain=nd('TexNoise',-890,-120);link(top.outputs['Object'],grain.inputs[0]);grain.inputs['Scale'].default_value=72;grain.inputs['Detail'].default_value=1.5
 bump=nd('Bump',-370,-120);bump.inputs['Strength'].default_value=.075;bump.inputs['Distance'].default_value=.0011
 link(grain.outputs['Fac'],bump.inputs['Height']);link(bump.outputs['Normal'],b.inputs['Normal'])
 # Use restrained transparency for the separate thread of liquid.
 stream=mat('Pour | thin refractive thread',(.47,.31,.081),.13,.06,0,1.333)
 stream.surface_render_method='BLENDED';stream.use_transparency_overlap=False
 sb=stream.node_tree.nodes['Principled BSDF']
 sb.inputs['Alpha'].default_value=.29
 sb.inputs['Emission Color'].default_value=(.71,.518,.199,1)
 sb.inputs['Emission Strength'].default_value=.72
 for i,a in [(554,.08),(570,.20),(596,.24),(607,.15),(619,.23),(634,.26),(653,.39),(670,.56),(700,.66),(713,.21)]:
  sb.inputs['Alpha'].default_value=a;sb.inputs['Alpha'].keyframe_insert(data_path='default_value',frame=i+1)
 # A sparse sheen carried along the liquid thread, without opaque geometry.
 sn=stream.node_tree.nodes;lk=stream.node_tree.links.new
 micro=sn.new('ShaderNodeTexNoise');micro.noise_dimensions='4D';micro.location=(-755,80)
 micro.inputs['Scale'].default_value=11;micro.inputs['Detail'].default_value=1.5
 for tick,phase in [(555,0.),(715,12.)]:
  micro.inputs['W'].default_value=phase;micro.inputs['W'].keyframe_insert(data_path='default_value',frame=tick+1)
 sr=sn.new('ShaderNodeValToRGB');sr.location=(-490,270)
 sr.color_ramp.elements[0].color=(.65,.49,.188,1)
 sr.color_ramp.elements[0].position=.575
 sr.color_ramp.elements[1].color=(3.9,3.3,2.7,1)
 sr.color_ramp.elements[1].position=.726
 lk(micro.outputs['Fac'],sr.inputs['Fac']);lk(sr.outputs[0],sb.inputs['Emission Color'])
 flow.data.materials.clear();flow.data.materials.append(stream)
 flow.visible_shadow=False
 # Molded glass. Thin faces remain transparent; viewing at a grazing angle deepens the edges.
 gb=glass.node_tree.nodes['Principled BSDF']
 gb.inputs['Base Color'].default_value=(.358,.393,.43,1)
 gb.inputs['Roughness'].default_value=.071
 gb.inputs['Coat Weight'].default_value=.58
 gb.inputs['Coat Roughness'].default_value=.053
 for node in glass.node_tree.nodes:
  if node.type=='VALTORGB':
   node.color_ramp.elements[0].color=(.042,.042,.042,1)
   node.color_ramp.elements[1].color=(.45,.45,.45,1)
 for child in jug.children:
  if child.name.startswith('Clear vessel'):child.visible_shadow=False
 # Thin graduated markings; condensed droplets have both a darker lower rim and a small bright return.
 ink=mat('Measuring lines',(.12,.127,.139),.44);ink.surface_render_method='BLENDED';ink.node_tree.nodes['Principled BSDF'].inputs['Alpha'].default_value=.28
 for o in jug.children:
  if o.name.startswith('Volume tick'):
   o.data.materials.clear();o.data.materials.append(ink)
 if 'Drop reflections' in B.materials:
  drop=B.materials['Drop reflections'];drop.surface_render_method='BLENDED'
  db=drop.node_tree.nodes['Principled BSDF'];db.inputs['Alpha'].default_value=.68
  db.inputs['Roughness'].default_value=.11;db.inputs['Metallic'].default_value=.18
  db.inputs['Base Color'].default_value=(.123,.137,.148,1)
 # Lateral moulding seam and paired partly-polarised reflections, attached to the moving bottle.
 pearl=mat('Luminous | glass stripe',(.51,.51,.51),.12,.1)
 pearl.surface_render_method='BLENDED'
 pg=pearl.node_tree.nodes['Principled BSDF']
 pg.inputs['Alpha'].default_value=.35
 pg.inputs['Emission Color'].default_value=(1.,1.,1.,1.)
 pg.inputs['Emission Strength'].default_value=2.55
 for theta,h0,h1,radius in [(-2.81,.029,.115,.00045),(-2.85,.073,.127,.00029),(-.53,.088,.142,.00033),(-.475,.050,.074,.00040)]:
  seq=[]
  for k in range(9):
   zz=h0+(h1-h0)*k/8;rr=.049+.005*(zz-.013)/.146
   seq.append(shift(zz)+Vector((rr*cos(theta),rr*sin(theta),zz)))
  ln=wire('Skimming reflection',seq,radius,pearl,jug)
  for k,a in enumerate(ln.data.splines[0].points):a.radius=.06+.87*sin(pi*k/8)**.6
 for h0,ang,width in [(.013,-1.5,1.29),(.154,-1.3,.62),(.035,-1.68,.33)]:
  rr=.049+.005*(h0-.013)/.146
  seq=[shift(h0)+Vector((rr*cos(ang+width*(k/24-.5)),rr*sin(ang+width*(k/24-.5)),h0)) for k in range(25)]
  ln=wire('Carafe • internal caustic',seq,.00037,pearl,jug)
  for k,a in enumerate(ln.data.splines[0].points):a.radius=.05+.94*sin(pi*k/24)**.52
 # Highlights on droplets are integrated into the mesh to avoid additional shadow passes.
 bright=mat('Wet surface | white points',(.56,.55,.5),.105)
 bsh=bright.node_tree.nodes['Principled BSDF']
 bsh.inputs['Emission Color'].default_value=(1,1,.95,1)
 bsh.inputs['Emission Strength'].default_value=2.8
 darkdrop=mat('Wet surface | refractive rim',(.14,.13,.128),.08)
 darkdrop.surface_render_method='BLENDED'
 darkdrop.node_tree.nodes['Principled BSDF'].inputs['Alpha'].default_value=.51
 vsd=[];fsd=[];slot=[]
 for k in range(124):
  angle=rng.uniform(-pi-.13,.4)
  zz=rng.uniform(.053,.160);rr=.049+.005*(zz-.013)/.146
  if k<47:angle=rng.gauss(-.36,.30)
  base=shift(zz)+Vector((rr*cos(angle),rr*sin(angle),zz))
  outward=Vector((cos(angle),sin(angle),0))
  tangent=Vector((-sin(angle),cos(angle),0))
  size=.00023+.00128*rng.random()**2
  n0=len(vsd)
  vsd.append(base+outward*.72*size)
  for j in range(7):
   a=j*tau/7
   vsd.append(base+outward*.00023+tangent*(size*cos(a))+Vector((0,0,1.17*size*sin(a))))
   fsd.append((n0,n0+j+1,n0+(j+1)%7+1));slot.append(int(j==2 and k%3))
 beadobj=mesh('Moisture | scattered beads',vsd,fsd,darkdrop,jug,smooth=True)
 beadobj.data.materials.append(bright)
 for f,ix in zip(beadobj.data.polygons,slot):f.material_index=ix
 beadobj.visible_shadow=False
refine_drink()
