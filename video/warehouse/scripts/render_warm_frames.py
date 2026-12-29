"""Render the warm-light copy, retaining exact source frame indices and cameras."""
import bpy
import json,hashlib,time,sys,argparse
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
OUT=BASE/'warm_light'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--frames',default='all')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    blend=OUT/'scene_replay_warm.blend'
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    s=bpy.context.scene
    s.render.engine='BLENDER_EEVEE';s.eevee.use_raytracing=True;s.eevee.taa_render_samples=96
    s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGB';s.render.image_settings.color_depth='8'
    s.render.resolution_percentage=100;s.render.fps=30;s.render.fps_base=1
    frames=list(range(s.frame_end)) if args.frames=='all' else [int(v) for v in args.frames.split(',')]
    stamp=OUT/'data/render_fingerprint.json'
    fp=hashlib.sha256(blend.read_bytes()+Path(__file__).read_bytes()).hexdigest()
    old=json.loads(stamp.read_text()) if stamp.exists() else {}
    resume=old.get('fingerprint')==fp
    progress=OUT/'render_progress.json'
    records=json.loads(progress.read_text()).get('records',[]) if resume and progress.exists() else []
    records_map={(r['camera'],r['source_frame_index']):r for r in records}
    stamp.write_text(json.dumps({'fingerprint':fp,'blend_sha256':hashlib.sha256(blend.read_bytes()).hexdigest(),'engine':'EEVEE','samples':96,'lighting_variant':'warm'},indent=2))
    start=time.monotonic()
    # Batch by camera so the renderer can keep its resolution and GPU buffers.
    for name in ['head','left_wrist','right_wrist']:
        cam=bpy.data.objects[name];s.camera=cam
        s.render.resolution_x=cam['width'];s.render.resolution_y=cam['height']
        s.render.pixel_aspect_x=1;s.render.pixel_aspect_y=cam['fx']/cam['fy']
        folder=OUT/'frames'/name;folder.mkdir(parents=True,exist_ok=True)
        for i in frames:
            path=folder/f'{i:06d}.png'
            if resume and path.exists() and (name,i) in records_map:continue
            s.frame_set(i+1);bpy.context.view_layer.update()
            s.render.filepath=str(path)
            t=time.monotonic();bpy.ops.render.render(write_still=True)
            rec={'camera':name,'source_frame_index':i,'blender_frame':i+1,'timestamp':i/30,'seconds':time.monotonic()-t,
                 'T_torso_from_camera_blender':[list(v) for v in cam.matrix_world]}
            records_map[name,i]=rec
            progress.write_text(json.dumps({'current_camera':name,'last_frame':i,'completed_renders':len(records_map),'total_renders':s.frame_end*3,
                'elapsed_seconds':time.monotonic()-start,'engine':'EEVEE','samples':96,'records':list(records_map.values())},indent=2))
            print('WARM_FRAME_DONE',name,i,'seconds',round(rec['seconds'],3),'completed',len(records_map),'elapsed',round(time.monotonic()-start,1),flush=True)
    print('WARM_RENDER_FINISHED',len(records_map),round(time.monotonic()-start,3),flush=True)


if __name__=='__main__':main()
