"""Independent metric proxy of the original kitchen. Blender 5.x, command-line or text editor.
No source image or video is loaded by this script. Position estimates use a single view."""
import bpy, math, sys, os, random, time
from math import *
from mathutils import Vector, Matrix, Quaternion, Euler
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from modelmath import *
random.seed(126)
C=bpy.context; B=bpy.data
bpy.ops.wm.read_factory_settings(use_empty=True)
S=C.scene;S.name='Toast | original tabletop'
dest=Path(os.environ.get('WORK',root))
S.unit_settings.system='METRIC'
S.render.resolution_x=960; S.render.resolution_y=768;S.render.resolution_percentage=int(os.environ.get('SCALE',100))
S.render.fps=30; S.frame_start=1; S.frame_end=1143;S.render.image_settings.file_format='PNG'
S.render.engine='CYCLES';S.cycles.samples=int(os.environ.get('SAMPLES',12));S.cycles.use_denoising=True
S.cycles.max_bounces=7;S.cycles.transmission_bounces=6;S.cycles.diffuse_bounces=2; S.cycles.glossy_bounces=4
S.cycles.sample_clamp_indirect=3
try:
 prefs=C.preferences.addons['cycles'].preferences;prefs.compute_device_type='METAL';prefs.get_devices()
 for dv in prefs.devices:dv.use=dv.type=='METAL'
 if any(d.use for d in prefs.devices):S.cycles.device='GPU'
except:pass
S.view_settings.view_transform='AgX'
S.view_settings.look='AgX - Medium High Contrast'
S.world=B.worlds.new('Studio ambient');S.world.use_nodes=True
S.world.node_tree.nodes['Background'].inputs[0].default_value=(.24,.25,.27,1)
S.world.node_tree.nodes['Background'].inputs[1].default_value=.53
def group(n):
 global coll
 coll=B.collections.new(n);S.collection.children.link(coll);return coll
def to(o):
 for g in list(o.users_collection):g.objects.unlink(o)
 coll.objects.link(o)
 return o
def mat(n,c,r=.4,m=0,tr=0,ior=1.45):
 a=B.materials.new(n);a.use_nodes=True; a.diffuse_color=(*c,1)
 b=a.node_tree.nodes['Principled BSDF']
 for k,v in [('Base Color',(*c,1)),('Roughness',r),('Metallic',m),('Transmission Weight',tr),('IOR',ior)]:b.inputs[k].default_value=v
 return a
def noise(a,col1,col2,sc,strength=.14,dist=.0006):
 n=a.node_tree.nodes;lk=a.node_tree.links.new
 b=n['Principled BSDF'];t=n.new('ShaderNodeTexNoise');t.location=(-630,30);tc=n.new('ShaderNodeTexCoord');tc.location=(-850,20)
 t.inputs['Scale'].default_value=sc;t.inputs['Detail'].default_value=3;t.inputs['Roughness'].default_value=.66;lk(tc.outputs['Object'],t.inputs[0])
 cr=n.new('ShaderNodeValToRGB');cr.location=(-390,120)
 for h,x,c in zip(cr.color_ramp.elements,[.26,.71],[col1,col2]):h.position=x;h.color=(*c,1)
 lk(t.outputs['Fac'],cr.inputs[0]);lk(cr.outputs[0],b.inputs['Base Color'])
 bb=n.new('ShaderNodeBump');bb.location=(-310,-210);bb.inputs['Strength'].default_value=strength;bb.inputs['Distance'].default_value=dist
 lk(t.outputs['Fac'],bb.inputs['Height']);lk(bb.outputs['Normal'],b.inputs['Normal'])
def finish(o,n,a=None,p=None,par=None,be=0,rot=None,smooth=False):
 to(o);o.name=n
 if a:o.data.materials.append(a)
 if par:o.parent=par
 if p is not None:o.location=p
 if rot is not None:o.rotation_euler=rot
 if smooth:
  for q in o.data.polygons:q.use_smooth=True
 if be:
  md=o.modifiers.new('Soft edge','BEVEL');md.width=be;md.segments=4;md.harden_normals=True;md.limit_method='ANGLE'
  w=o.modifiers.new('Weighted highlights','WEIGHTED_NORMAL');w.keep_sharp=True
 return o
def null(n,p=(0,0,0),par=None):
 o=B.objects.new(n,None);coll.objects.link(o);o.empty_display_type='PLAIN_AXES';o.empty_display_size=.038
 if par:o.parent=par
 o.location=p;return o
def box(n,p,s,a,be=.001,par=None,rot=None):
 bpy.ops.mesh.primitive_cube_add(size=1)
 o=C.object;o.data.transform(Matrix.Diagonal(Vector((*s,1))))
 return finish(o,n,a,p,par,be,rot)
def cyl(n,p,r,h,a,be=.0005,par=None,rot=None,res=48):
 bpy.ops.mesh.primitive_cylinder_add(vertices=res,radius=r,depth=h)
 return finish(C.object,n,a,p,par,be,rot,True)
def ball(n,p,scale,a,par=None,res=24):
 bpy.ops.mesh.primitive_uv_sphere_add(segments=res,ring_count=16,radius=1)
 o=finish(C.object,n,a,p,par,0,None,True);o.scale=scale;return o
def wire(n,pts,r,a,par=None,loop=False,bez=False):
 d=B.curves.new(n,'CURVE');d.dimensions='3D';d.bevel_depth=r;d.bevel_resolution=3;d.resolution_u=10;d.use_fill_caps=True
 s=d.splines.new('BEZIER' if bez else 'POLY')
 l=s.bezier_points if bez else s.points;l.add(len(pts)-1)
 for q,v in zip(l,pts):
  q.co=v if bez else (*v,1)
  if bez:q.handle_left_type=q.handle_right_type='AUTO'
 s.use_cyclic_u=loop
 o=B.objects.new(n,d);coll.objects.link(o);o.data.materials.append(a)
 if par:o.parent=par
 return o
def ring(n,p,r,w,a,par=None):
 return wire(n,[(p[0]+r*cos(t*pi/45),p[1]+r*sin(t*pi/45),p[2]) for t in range(90)],w,a,par,True)
def mesh(n,vs,fs,a,par=None,p=None,be=0,smooth=False):
 me=B.meshes.new(n);me.from_pydata(vs,[],fs);me.update()
 o=B.objects.new(n,me);return finish(o,n,a,p,par,be=be,smooth=smooth)
def lathe(n,rings,a,par=None,p=None,nv=96):
 vs=[(r*cos(t*tau/nv),r*sin(t*tau/nv),z) for r,z in rings for t in range(nv)]
 fs=[(j*nv+k,j*nv+(k+1)%nv,(j+1)*nv+(k+1)%nv,(j+1)*nv+k) for j in range(len(rings)-1) for k in range(nv)]
 return mesh(n,vs,fs,a,par,p,smooth=True)
def rr(x,y,z,w,h,r):
 return [(x+i*(w/2-r)+r*cos(t),y+j*(h/2-r)+r*sin(t),z) for u,(i,j) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]) for t in [(u+k/8)*pi/2 for k in range(9)]]
def lamp(n,p,target,w,h,power,col=(1,1,1)):
 a=B.lights.new(n,'AREA');a.shape='RECTANGLE';a.size=w;a.size_y=h;a.energy=power;a.color=col
 o=B.objects.new(n,a);coll.objects.link(o);o.location=p;o.rotation_euler=(Vector(target)-Vector(p)).to_track_quat('-Z','Y').to_euler();return o
def cam(n,p,tgt=None):
 d=B.cameras.new(n);d.sensor_width=36;d.lens=f*36/960;d.clip_start=.01
 o=B.objects.new(n,d);coll.objects.link(o);o.location=p
 if tgt is not None:o.rotation_euler=(Vector(tgt)-Vector(p)).to_track_quat('-Z','Y').to_euler()
 return o
group('00 | Cameras and light')
hero=cam('01 · Source view',(0,-D*co,D*si),(0,0,0));hero.data.shift_x=(480-cx)/960
S.camera=hero
alt=cam('02 · Geometry inspection',(-.93,-1.19,1.27),(0,.045,.08));alt.data.lens=52
lamp('Long softbox left',(-.79,.21,1.65),(0,0,0),.25,1.65,38,(1,.995,.98))
lamp('Front fill',(.42,-1.18,1.65),(0,.24,0),1.6,.72,34,(.96,.98,1))
lamp('Ceiling reflection',(.2,1.25,1.6),(0,.2,0),1.8,.14,37,(1,.99,.97))
lamp('Right strip',(1.1,-.02,1.42),(0,0,0),.21,1.65,32)
dark=mat('Motor | satin black',(.019,.021,.024),.39,.16)
rub=mat('Black silicone',(.008,.009,.012),.61)
matte=mat('Anodized black',(.029,.032,.037),.36,.58)
silver=mat('Polished steel',(.54,.547,.56),.155,.98)
steel=mat('Brushed aluminium',(.56,.57,.575),.20,.91)
trim=mat('Polished trim',(.79,.796,.8),.108,.97)
white=mat('Warm polymer',(.665,.67,.695),.32)
pale=mat('Light grey shell',(.48,.5,.52),.37,.2)
iron=mat('Dark steel',(.086,.093,.11),.38,.72)
wood=mat('Off-white laminate',(.58,.585,.59),.49)
noise(wood,(.49,.495,.505),(.6,.612,.615),185,.013,.00018)
floor=mat('Graphite floor',(.068,.069,.07),.65)
cer=mat('Glazed white porcelain',(.545,.56,.575),.087)
cer.node_tree.nodes['Principled BSDF'].inputs['Coat Weight'].default_value=.32
glass=mat('Pitcher | clear plastic',(.97,.992,1),.026,0,1.0,1.465)
drink=mat('Amber tea',(.19,.077,.009),.2,0,.18,1.333)
weave=mat('Tumbler | tinted glass',(.24,.21,.107),.12,.08,.70,1.51)
emb=mat('Tumbler | amber ridges',(.216,.186,.108),.28,.47,.12)
bread=mat('Milk bread',(.84,.715,.51),.84);noise(bread,(.52,.395,.234),(.95,.854,.653),446,.46,.0016)
crust=mat('Honey crust',(.40,.132,.046),.66);noise(crust,(.19,.052,.015),(.49,.216,.066),190,.31,.0015)
crumb=mat('Air pockets',(.46,.352,.205),.92)
execpart('surface.py')
group('01B | Reflection panels')
for loc,size in [((0,-1.12,.70),(2.4,.03,1.43)),((0,1.33,.90),(2.65,.03,1.7)),((0,.02,2.05),(2.9,2.84,.03)),((-1.04,.1,.66),(.03,1.7,1.43)),((1.09,.1,.66),(.03,1.7,1.43))]:
 o=box('Dark flag',loc,size,dark,0);o.visible_camera=False;o.visible_shadow=False;o.visible_diffuse=False
execpart('toaster.py')
execpart('rack.py')
execpart('dish.py')
execpart('cup.py')
execpart('pourer.py')
if os.environ.get('CPU'):S.cycles.device='CPU'

S.view_settings.exposure=-.98
S.view_settings.exposure=-1.15
# softer reflectance
glass.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.054




for q in list(toast.children):
 if q.name.startswith('Lift lever') or q.name.startswith('Lever surround'):pass
if os.environ.get("EE"):
 for a,val in [(steel,.18),(trim,.66),(silver,.54),(iron,.58),(matte,.35)]:a.node_tree.nodes['Principled BSDF'].inputs['Metallic'].default_value=val
 S.view_settings.exposure=-1.32

if os.environ.get('EE'):
 # keep distinct, subtle wall and bottom catchlights even in the faster preview renderer
 v=B.materials['Pitcher | clear plastic'];n=v.node_tree.nodes;bs=n['Principled BSDF'];lk=v.node_tree.links.new
 layer=n.new('ShaderNodeLayerWeight');layer.location=(-600,-80)
 cr=n.new('ShaderNodeValToRGB');cr.location=(-375,-175)
 cr.color_ramp.elements[0].position=.25;cr.color_ramp.elements[0].color=(.075,.075,.075,1)
 cr.color_ramp.elements[1].position=.92;cr.color_ramp.elements[1].color=(.48,.48,.48,1)
 lk(layer.outputs['Facing'],cr.inputs[0]);lk(cr.outputs[0],bs.inputs['Alpha'])
 bs.inputs['Base Color'].default_value=(.34,.36,.38,1)
 bs.inputs['Roughness'].default_value=.205
 drink.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.37,.17,.025,1)
 drink.node_tree.nodes['Principled BSDF'].inputs['Transmission Weight'].default_value=.15
