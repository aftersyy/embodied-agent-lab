"""Open the approved scene and replace only the surroundings. No footage or image imports."""
import bpy, math, os,sys,random,time
from math import *
from mathutils import Vector, Matrix, Quaternion, Euler
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from modelmath import *
def execpart(fn):exec(compile((root/fn).read_text(),str(root/fn),'exec'),globals())
B=bpy.data;S=bpy.context.scene;C=bpy.context
C.preferences.view.use_translate_new_dataname=False
assert S.frame_end==1143 and len([o for o in S.objects if 'CAD' in o])==32
S.name='Breakfast | bakery counter'
kroot=B.objects['Table scale | estimated from video']
# Keep the working plug, lead and water on the surface. The lab furniture is removed.
for o in list(B.collections['01 | Original work surface'].objects):
 if o.name.startswith(('Power cable','Cable port','Chrome flange','Port wall','Dark inside','Water on worktop','Wet highlight','Table · white')) and not (o.name.endswith('.001') and o.name.startswith(('Cable port','Chrome flange','Port wall'))):continue
 B.objects.remove(o,do_unlink=True)
B.collections['01 | Original work surface'].name='01 | Power lead and droplets'
B.objects['Table · white joined top'].name='Table | existing details'
orig=set(S.objects)
execpart('primitives.py')
group('11 | Maple bakery interior')
GAIN=[float(a) for a in os.environ.get('GAIN','1 1 1').split()]
execpart('maple.py')
top=surface_material()
box('Butcher block · quarter-sawn maple',(.043,.01725,-.018),(1.166,.7155,.036),top,.0036)
floor=mat('Terrazzo | basalt',(.1,.09,.086),.73)
noise(floor,(.107,.097,.086),(.455,.439,.388),59,.062,.00036)
fbs=next(n for n in floor.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
nfc=next(n for n in floor.node_tree.nodes if n.type=='VALTORGB')
nfc.color_ramp.elements[0].position=.425;nfc.color_ramp.elements[1].position=.646
floor.node_tree.links.new(nfc.outputs[0],fbs.inputs['Emission Color']);fbs.inputs['Emission Strength'].default_value=1.37
box('Terrazzo floor',(0,0,-.81),(4,4,.05),floor,.002)
for x in [-.486,.595]:
 for y in [-.306,.334]:
  box('Trestle',(x,y,-.405),(.038,.038,.745),B.materials['Motor | satin black'],.002)
# A few baked crumbs and droplets among the grain. Seeded and fixed to the counter.
crumbs=mat('Counter | golden crumbs',(.097,.039,.009),.75)
rng=random.Random(8437)
for k in range(32):
 a,b=rng.choice([(160,350),(183,430),(319,601),(458,364),(696,566),(781,361)])
 p=pp(a+rng.gauss(0,34),b+rng.gauss(0,21),.00049)
 w=rng.uniform(.00048,.00165)
 o=ball('Crumb',p,(w,w*rng.uniform(.5,1.6),w*.48),crumbs,res=8)
execpart('shelves.py')
execpart('loaves.py')
for ob in list(S.objects):
 if ob not in orig and not ob.parent:
  ob.parent=kroot
  if ob.name.startswith('Bakery •') and ob.location.z>=-.001:ob.location.y+=.008
S['Environment']='Maple bakery worktop with procedurally cut boards and a bread display. Lighting and animated work objects retained.'
S.frame_set(387)
S.render.use_persistent_data=True;S.render.image_settings.color_mode='RGB'
S.render.filepath='//bakery_frames/'
if os.environ.get('SAVE'):
 C.preferences.filepaths.save_version=0
 bpy.ops.wm.save_as_mainfile(filepath=str(root/'bakery.blend'),compress=True)
for k in os.environ.get('FRAMES','0').split():
 S.frame_set(int(k)+1);S.render.filepath=str(root/(os.environ.get('TAG','a')+'_'+k+'.png'))
 bpy.ops.render.render(write_still=True)
