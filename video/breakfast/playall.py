import bpy,os,time
from pathlib import Path
pr=Path(__file__).resolve().parent
scene=bpy.context.scene
scene.render.filepath=str(pr/os.environ.get('FOLDER','frame'))+'/'
scene.render.image_settings.file_format="PNG"
scene.render.image_settings.compression=4
scene.render.use_persistent_data=True
scene.frame_step=1
scene.render.use_overwrite=True
scene.frame_start=int(os.environ.get('FIRST4','1'));scene.frame_end=int(os.environ.get('LAST4','1143'))
print('START',time.time(),flush=True)
bpy.ops.render.render(animation=True)
print('END',time.time(),flush=True)
