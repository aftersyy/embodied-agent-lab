# Procedural anisotropic highlights on the toaster, glazed porcelain light lobes.
# All fields below are computed in millimetres in local object coordinates.
def _finish_breakfast():
 import numpy as np
 import os
 warm=bool(os.environ.get('BAKERY'))
 rng=np.random.default_rng(804)
 def G(q,s):return np.exp(-.5*(q/s)**2)
 def sat(q):return np.clip(q,0,1)
 def noise(h,w):
  a=rng.standard_normal((h,w)).astype('f')
  iy=np.arange(H)*h/H;ix=np.arange(W)*w/W
  j=iy.astype(int);k=ix.astype(int);fy=(iy-j)[:,None];fx=ix-k
  b=a[:,k]*(1-fx)+a[:,(k+1)%w]*fx
  return b[j]*(1-fy)+b[(j+1)%h]*fy
 def tex(mat,label,rgb,anchor):
  im=B.images.new(label,width=W,height=H,alpha=True,float_buffer=True)
  im.colorspace_settings.name='Non-Color'
  arr=np.empty((H,W,4),dtype='f');arr[:,:,:3]=rgb;arr[:,:,3]=1
  im.pixels.foreach_set(arr.ravel());im.update();im.pack()
  nt=mat.node_tree;new=nt.nodes.new;link=nt.links.new
  ref=new('ShaderNodeTexCoord');ref.object=anchor;ref.location=(-1540,-150)
  mm=new('ShaderNodeVectorMath');mm.operation='MULTIPLY_ADD';mm.location=(-1330,-150)
  link(ref.outputs['Object'],mm.inputs[0])
  if anchor==toast:
   mm.inputs[1].default_value=(1000/210,1000/440,1000/440)
   mm.inputs[2].default_value=(101/210,140/440,0)
   dot=new('ShaderNodeVectorMath');dot.operation='DOT_PRODUCT';dot.location=(-1120,-280)
   dot.inputs[1].default_value=(0,1,1);link(mm.outputs[0],dot.inputs[0])
   sep=new('ShaderNodeSeparateXYZ');sep.location=(-1120,-120);link(mm.outputs[0],sep.inputs[0])
   cc=new('ShaderNodeCombineXYZ');cc.location=(-940,-160)
   link(sep.outputs[0],cc.inputs[0]);link(dot.outputs['Value'],cc.inputs[1]);pos=cc.outputs[0]
  else:
   mm.inputs[1].default_value=(1000/220,1000/220,0)
   mm.inputs[2].default_value=(.5,.5,0);pos=mm.outputs[0]
  t=new('ShaderNodeTexImage');t.image=im;t.extension='EXTEND';t.location=(-740,-150)
  link(pos,t.inputs[0]);return t.outputs[0]
 def mix(nt,one,two,op='MULTIPLY',x=-310,y=-180):
  node=nt.nodes.new('ShaderNodeMixRGB');node.blend_type=op;node.inputs[0].default_value=1;node.location=(x,y)
  for i,q in enumerate((one,two),1):
   if isinstance(q,tuple):node.inputs[i].default_value=q
   else:nt.links.new(q,node.inputs[i])
  return node.outputs[0]
 def influence(nt,ob,near,far,col,y):
  # Kinematic proximity changes reflected colour as the hand passes and slices lower.
  new=nt.nodes.new;link=nt.links.new
  ref=new('ShaderNodeTexCoord');ref.object=ob;ref.location=(-1490,y)
  length=new('ShaderNodeVectorMath');length.operation='LENGTH';length.location=(-1290,y);link(ref.outputs['Object'],length.inputs[0])
  mr=new('ShaderNodeMapRange');mr.interpolation_type='SMOOTHERSTEP';mr.location=(-1090,y)
  link(length.outputs['Value'],mr.inputs[0]);mr.inputs[1].default_value=near;mr.inputs[2].default_value=far
  mc=new('ShaderNodeMixRGB');mc.location=(-880,y);link(mr.outputs[0],mc.inputs[0]);mc.inputs[1].default_value=(*col,1);mc.inputs[2].default_value=(1,1,1,1)
  return mc.outputs[0]
 m=B.materials['Toaster | rolled stainless steel'];nt=m.node_tree;bs=nt.nodes['Principled BSDF']
 H,W=1100,525
 X,Y=np.meshgrid((np.arange(W,dtype='f')+.5)*210/W,(np.arange(H,dtype='f')+.5)*440/H-90)
 face=sat((52-Y)/9);top=sat((Y-97)/17)
 fine=noise(980,14)*.087+noise(390,6)*.046+noise(780,490)*.048
 fine+=noise(305,3)*.026
 smudge=noise(86,43)*.059+noise(32,16)*.075
 ring=np.hypot(X-43,(Y-7)*.82)
 smudge-=face*(.16*G(ring-18,1.3)+.14*G(ring-22,.51)+.32*G(ring-12,3)*G(X-36,9))
 smudge+=.075*G(X-43,14)*G(Y-14,19)*np.cos(ring*4.7)
 shade=(1+fine+smudge*(.52-.04*face))
 # Narrow reflected worklights at flanges and rounded wall edges
 shade+=top*sat((Y-129)/11)*sat((321-Y)/13)*(3.6*G(abs(X-103)-58,.91)+1.34*G(abs(X-103)-55,.59)+2.1*G(Y-316,1.45)*G(X-104,44))
 # Raised highlights on the folded flange; fade at the tight corners.
 shade+=G(X-28,1.6)*G(Y-298,42)*2.6
 shade+=G(X-30,.45)*G(Y-198,108)*1.14
 shade+=1.35*G(Y-314.9,.79)*G(X-118,41)+1.96*G(Y-314.3,.74)*G(X-82,23)
 shade+=1.69*G(X-162,1.7)*G(Y-292,24)+.75*G(X-157,1)*G(Y-230,71)
 shade+=G(Y-142,2.3)*G(X-99,31)*1.26+G(Y-132,.75)*G(X-88,46)*1.23
 shade-=G(X-152,2.3)*G(Y-242,37)*.53
 shade+=G(X-49,.56)*G(Y-248,70)*2.6+.89*G(X-55,.52)*G(Y-250,50)
 shade+=1.97*G(Y-310,.62)*G(X-128,11)
 shade+=.29*G(Y-71,18)+.29*G(Y-52,4)+.80*G(Y-121,1.3)
 shade+=.31*G(Y-103,7)*G(X-76,45)-.13*G(Y-95,13)*G(X-144,42)
 shade+=.6*G(Y-77,1.12)+1.1*G(Y-331,1.5)*G(X-48,34)
 shade+=G(Y-121,2.5)*(1.5+.48*noise(45,26))*G(X-91,46)
 shade+=G(Y-332,3)*G(X-159,22)*.36
 shade+=1.63*G(X-24,1.6)*G(Y-203,97)+.53*G(X-27,1.4)*G(Y-171,93)
 shade+=G(Y-74,1.2)*.57+G(Y-68,.61)*.65
 shade-=.14*G(Y-42,6)*G(X-101,29)+.145*G(Y-19,28)*G(X-91,13)
 # Broad reflection of the warm cup and worktop
 amber=G(X-35,20)*G(Y-183,86)
 oak=face*.75+.24+top*G(abs(X-103)-58,14)*.49
 tint=np.stack([1+.065*amber,1+.006*amber,1-.068*amber],axis=-1)
 if warm:
  shade*=1-.27*face+.037*noise(74,6)*face
  tint+=oak[:,:,None]*np.array([.192,-.024,-.233])
 out=tex(m,'Anisotropic steel · formed surface',np.clip(shade,.13,4)[:,:,None]*tint,toast)
 for k,(ob,a,b,c) in enumerate([(B.objects.get('right_end_effector_link'),.094,.297,(.67,.675,.68)),(b1,.022,.101,(1.26,.965,.83)),(b2,.022,.101,(1.26,.965,.83))]):
  if ob:out=mix(nt,out,influence(nt,ob,a,b,c,-550-k*360),x=-595+k*167,y=-570-k*125)
 inp=bs.inputs['Emission Color'];nt.links.new(mix(nt,inp.links[0].from_socket,out),inp)
 for name in ['nichrome','machined trim','bright chrome','matte polymer','dial track']:
  mm=B.materials['Toaster | '+name];bt=mm.node_tree.nodes['Principled BSDF']
  bt.inputs['Specular IOR Level'].default_value=.20 if name=='matte polymer' else .4
  bt.inputs['Roughness'].default_value=.28 if name=='matte polymer' else .19
  bt.inputs['Metallic'].default_value=.069 if name=='matte polymer' else .43
  bt.inputs['Base Color'].default_value=(.023,.023,.025,1)
 # Porcelain: soft fill, interrupted highlights of long rectangular diffusers.
 H=W=660
 X,Y=np.meshgrid((np.arange(W,dtype='f')+.5)/3-110,(np.arange(H,dtype='f')+.5)/3-110)
 def stamp(x,y,w,h,sl=0):return G(X-x,w)*G(Y-y+(X-x)*sl,h)
 def line(pts,rad):
  a,b=np.array(pts).T
  sx=X[0];t=np.interp(sx,a,b)
  t=np.convolve(np.pad(t,9,mode='edge'),np.ones(19)/19.,'valid')[None,:]
  mask=sat((X-a[0])/2)*sat((a[-1]-X)/2)
  return G(Y-t+noise(34,37)*.24,rad)*mask
 mist=noise(13,12)*.011+noise(150,150)*.005
 l=line([(-79,42),(-62,57),(-48,66),(-35,73),(-23,77),(-11,79.5),(1,80),(16,77.6),(30,72.6),(48,62),(74,39),(90,24),(96,19),(99,19)],.405)
 l*=1-.83*stamp(-22,72,8,12)-.62*stamp(31,72,4,11)-.99*stamp(86,29,3,10)
 l+=line([(-70,-46),(-60,-54),(-45,-65),(-30,-73),(-17,-77),(-4,-79),(8,-78.6),(26,-74.4),(39,-68),(60,-54),(84,-33),(99,-15)],.413)*np.maximum(.015,(.83-1.0*stamp(-37,-70,7,11)-.67*stamp(82,-32,2,12)))
 l+=.115*line([(-34,-84),(-17,-89),(0,-90),(20,-88),(39,-83),(59,-74),(77,-61)],.72)
 l+=.90*stamp(39,89,4.3,1.59,.47)+.46*stamp(40,92,4.3,.45,.47)+.18*stamp(2,98,2.6,1)
 fill=.028+mist+.05*stamp(34,85,40,17)+.018*stamp(-34,0,54,77)
 for x,y,r in [(-60,70,2),(-52,66,1),(-23,71,1.2),(-12,73,1.7),(54,78,1),(-1,-58,.6)]:
  fill-=.20*stamp(x,y,r,r*1.35)
 l+=.29*stamp(94,29,.55,2,.5)+.24*stamp(75,-65,2,.53,-.89)+.16*stamp(62,-77,2.5,.44,-.59)
 pm=cer;bt=pm.node_tree.nodes['Principled BSDF']
 for a,v in [('Roughness',.138),('Coat Weight',.045),('Coat Roughness',.117),('Specular IOR Level',.085),('Emission Strength',1)]:bt.inputs[a].default_value=v
 pm.node_tree.links.new(tex(pm,'Porcelain · reflected luminaires',(fill+l*6.9)[:,:,None]*np.array([1,1.01,1.07]),plate),bt.inputs['Emission Color'])
_finish_breakfast()
