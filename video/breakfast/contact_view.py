# Render the same animation from the handle inspection camera at native review resolution.
import bpy,os,time
from pathlib import Path
root=Path(__file__).resolve().parent
S=bpy.context.scene
S.camera=next(obj for obj in S.objects if obj.name.startswith("03 · Contact"))
S.eevee.taa_render_samples=4
S.render.image_settings.compression=5
S.render.resolution_x=640;S.render.resolution_y=512
S.render.resolution_percentage=100
S.frame_start=421;S.frame_end=850
S.render.use_persistent_data=True
S.render.filepath=str(root/'reverse')+'/'
print('START',time.time(),flush=True)
bpy.ops.render.render(animation=True)
print('END',time.time(),flush=True)
