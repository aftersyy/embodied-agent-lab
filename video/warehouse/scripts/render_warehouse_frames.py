"""Render all three warehouse cameras with source-aligned frame indices."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import bpy

OUT = Path(__file__).resolve().parents[1] / 'warehouse'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--frames', default='all')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    blend = OUT / 'scene_replay_warehouse.blend'
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.eevee.use_raytracing = True
    scene.eevee.taa_render_samples = 96
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.render.fps_base = 1
    frames = list(range(scene.frame_end)) if args.frames == 'all' else [int(v) for v in args.frames.split(',')]
    assert all(0 <= f < scene.frame_end for f in frames)
    stamp = OUT / 'data/render_fingerprint.json'
    fingerprint = hashlib.sha256(blend.read_bytes()+Path(__file__).read_bytes()).hexdigest()
    old = json.loads(stamp.read_text()) if stamp.exists() else {}
    resume = old.get('fingerprint') == fingerprint
    progress = OUT / 'render_progress.json'
    records = json.loads(progress.read_text()).get('records', []) if resume and progress.exists() else []
    indexed = {(r['camera'], r['source_frame_index']): r for r in records}
    stamp.write_text(json.dumps({'fingerprint': fingerprint,
                                'blend_sha256': hashlib.sha256(blend.read_bytes()).hexdigest(),
                                'engine': 'EEVEE', 'samples': 96, 'environment_variant': 'warehouse'}, indent=2))
    start = time.monotonic()
    for name in ('head', 'left_wrist', 'right_wrist'):
        cam = bpy.data.objects[name]
        scene.camera = cam
        scene.render.resolution_x, scene.render.resolution_y = cam['width'], cam['height']
        scene.render.pixel_aspect_x = 1
        scene.render.pixel_aspect_y = cam['fx']/cam['fy']
        folder = OUT / 'frames' / name
        folder.mkdir(parents=True, exist_ok=True)
        for i in frames:
            path = folder / f'{i:06d}.png'
            if resume and path.exists() and (name, i) in indexed:
                continue
            scene.frame_set(i+1)
            bpy.context.view_layer.update()
            scene.render.filepath = str(path)
            frame_start = time.monotonic()
            bpy.ops.render.render(write_still=True)
            record = {'camera': name, 'source_frame_index': i, 'blender_frame': i+1,
                      'timestamp': i/30, 'seconds': time.monotonic()-frame_start,
                      'T_torso_from_camera_blender': [list(row) for row in cam.matrix_world]}
            indexed[name, i] = record
            progress.write_text(json.dumps({'current_camera': name, 'last_frame': i,
                'completed_renders': len(indexed), 'total_renders': scene.frame_end*3,
                'elapsed_seconds': time.monotonic()-start, 'engine': 'EEVEE', 'samples': 96,
                'records': list(indexed.values())}, indent=2))
            print('WAREHOUSE_FRAME_DONE', name, i, 'seconds', round(record['seconds'], 3),
                  'completed', len(indexed), 'elapsed', round(time.monotonic()-start, 1), flush=True)
    print('WAREHOUSE_RENDER_FINISHED', len(indexed), round(time.monotonic()-start, 3), flush=True)


if __name__ == '__main__':
    main()
