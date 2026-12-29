"""Render all cameras at the exact observed frame times from one Blender scene."""
import bpy
import sys, json, argparse, time, hashlib
from pathlib import Path

OUT=Path(__file__).resolve().parents[1]


def configure_materials():
    # Clear PET is rendered by path tracing, with original-video label textures.
    for name in ['Bottle_PET_bluegrey','Bottle_PET_moulded_edge']:
        p=bpy.data.materials[name].node_tree.nodes['BOTTLE_BSDF']
        p.inputs['Alpha'].default_value=1
        p.inputs['Transmission Weight'].default_value=1
        p.inputs['Metallic'].default_value=0
        p.inputs['Base Color'].default_value=(.83,.88,.95,1)
        p.inputs['Roughness'].default_value=.075
        p.inputs['IOR'].default_value=1.40
    for name in ['Bottle_back_label_original_frame85','Bottle_front_label_original_frame42']:
        p=bpy.data.materials[name].node_tree.nodes['BOTTLE_BSDF']
        p.inputs['Roughness'].default_value=.22


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--device',choices=['CPU','METAL'],default='CPU')
    p.add_argument('--engine',choices=['EEVEE','CYCLES'],default='EEVEE')
    p.add_argument('--camera',default='all')
    p.add_argument('--frames',default='all')
    p.add_argument('--samples',type=int,default=96)
    p.add_argument('--preview',action='store_true')
    p.add_argument('--save',action='store_true')
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    if args.device=='METAL' and args.engine=='CYCLES':
        print('METAL_DISCOVERY_START',flush=True)
        prefs=bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type='METAL'
        prefs.get_devices()
        for d in prefs.devices:d.use=d.type=='METAL'
        print('METAL_DISCOVERY_DONE',[(d.name,d.use) for d in prefs.devices],flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(OUT/'scene_replay.blend'))
    s=bpy.context.scene
    configure_materials()
    if args.engine=='CYCLES':
        s.render.engine='CYCLES';s.cycles.device='GPU' if args.device=='METAL' else 'CPU'
        s.cycles.samples=args.samples;s.cycles.use_denoising=True
        s.cycles.max_bounces=8;s.cycles.transmission_bounces=6;s.cycles.transparent_max_bounces=8
    else:
        s.render.engine='BLENDER_EEVEE'
        s.eevee.use_raytracing=True
        s.eevee.taa_render_samples=args.samples
    s.render.use_persistent_data=True
    s.render.image_settings.file_format='PNG'
    s.view_settings.exposure=0
    s.render.fps=30
    cameras=['head','left_wrist','right_wrist'] if args.camera=='all' else [args.camera]
    frames=list(range(s.frame_end)) if args.frames=='all' else [int(v) for v in args.frames.split(',')]
    if args.save:
        s.camera=bpy.data.objects['head'];s.frame_set(1)
        bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'scene_replay.blend'))
    fingerprint=hashlib.sha256((OUT/'scene_replay.blend').read_bytes()+str(args.samples).encode()+args.device.encode()+args.engine.encode()+Path(__file__).read_bytes()).hexdigest()
    stamp=OUT/'data/render_fingerprint.json'
    resume=stamp.exists() and json.loads(stamp.read_text()).get('fingerprint')==fingerprint
    if not args.preview:stamp.write_text(json.dumps({'fingerprint':fingerprint,'samples':args.samples,'device':args.device,'engine':args.engine}))
    start=time.monotonic();records=[]
    for i in frames:
        s.frame_set(i+1)
        for name in cameras:
            cam=bpy.data.objects[name];s.camera=cam
            s.render.resolution_x=cam['width'];s.render.resolution_y=cam['height']
            s.render.resolution_percentage=100
            s.render.pixel_aspect_x=1;s.render.pixel_aspect_y=cam['fx']/cam['fy']
            folder=OUT/('previews_cycles' if args.preview else 'frames')/name
            folder.mkdir(parents=True,exist_ok=True)
            path=folder/f'{i:06d}.png'
            if path.exists() and not args.preview and resume:
                print('SKIP',name,i,flush=True)
                continue
            s.render.filepath=str(path)
            t=time.monotonic();bpy.ops.render.render(write_still=True)
            seconds=time.monotonic()-t
            records.append({'camera':name,'source_frame_index':i,'blender_frame':i+1,'timestamp':i/30,'seconds':seconds,
                            'T_torso_from_camera_blender':[list(v) for v in cam.matrix_world]})
            print('FRAME_DONE',name,i,'seconds',round(seconds,3),'elapsed',round(time.monotonic()-start,1),flush=True)
        (OUT/'render_progress.json').write_text(json.dumps({'last_frame':i,'cameras':cameras,'elapsed_seconds':time.monotonic()-start,'device':args.device,'engine':args.engine,'samples':args.samples,'records':records},indent=2))
    print('RENDER_FINISHED',time.monotonic()-start,flush=True)


if __name__=='__main__':main()
