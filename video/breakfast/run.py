import bpy,os,sys,time
from pathlib import Path
root=Path(__file__).resolve().parent
def execpart(fn):
 if (root/fn).exists():exec(compile((root/fn).read_text(),str(root/fn),'exec'),globals())
execpart('kitchen.py');execpart('pieces.py');execpart('robot.py');execpart('motion.py');execpart('eevee.py');execpart('optics.py')
execpart('handle.py');execpart('crystal.py');execpart('housing.py');execpart('finish_metal.py');execpart('camera4.py')
for s in bpy.data.screens:
 for a in s.areas:
  if a.type=='VIEW_3D':
   a.spaces.active.region_3d.view_perspective='CAMERA'
   a.spaces.active.region_3d.view_camera_zoom=12
   a.spaces.active.overlay.show_overlays=False
   a.spaces.active.shading.color_type='MATERIAL'
   a.spaces.active.shading.light='STUDIO'
bpy.ops.object.select_all(action='DESELECT')
S.frame_set(387)
prefix=os.environ.get("TAG","base")
S.render.filepath='//frames/';S.render.use_persistent_data=True
S.render.use_file_extension=True;S.render.image_settings.color_mode='RGB'
S.cycles.use_adaptive_sampling=True
if os.environ.get('SAVE','0')=='1':
 C.preferences.filepaths.save_version=0
 bpy.ops.wm.save_as_mainfile(filepath=str(dest/(prefix+'.blend')),compress=True)
for n in os.environ.get('HIDE','').split(','):
 if not n:continue
 for col in B.collections:
  if col.name.startswith(n):col.hide_render=True
for k in os.environ.get('FRAMES','0').split():
 if not k:continue
 S.camera=witness if k.startswith('b') else hero;S.frame_set(1+int(k.strip('b')))
 S.render.filepath=str(dest/(prefix+'_'+k+'.png'))
 bpy.ops.render.render(write_still=True)
