"""Create an actual warm-lit Blender variant without changing geometry or motion."""
import bpy
import json, hashlib, sys, argparse
from pathlib import Path
from datetime import datetime, timezone

BASE=Path(__file__).resolve().parents[1]
OUT=BASE/'warm_light'
SOURCE=BASE/'scene_replay.blend'


def digest_file(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def capture_state():
    s=bpy.context.scene
    meshes={m.name:{'verts':len(m.vertices),'faces':len(m.polygons)} for m in bpy.data.meshes}
    mh=hashlib.sha256()
    import array
    for mesh in sorted(bpy.data.meshes,key=lambda m:m.name):
        values=array.array('f',[0.]*(len(mesh.vertices)*3))
        mesh.vertices.foreach_get('co',values)
        mh.update(mesh.name.encode());mh.update(values.tobytes())
    materials={}
    for mat in bpy.data.materials:
        nodes=[]
        if mat.node_tree:
            for n in mat.node_tree.nodes:
                inputs={}
                for inp in n.inputs:
                    if hasattr(inp,'default_value'):
                        val=inp.default_value
                        inputs[inp.name]=list(val) if hasattr(val,'__len__') else val
                nodes.append({'name':n.name,'type':n.type,'inputs':inputs})
        materials[mat.name]=nodes
    tracked=[o for o in bpy.data.objects if o.type not in {'LIGHT'}]
    ph=hashlib.sha256()
    old=s.frame_current
    for f in range(s.frame_start,s.frame_end+1):
        s.frame_set(f);bpy.context.view_layer.update()
        for o in sorted(tracked,key=lambda o:o.name):
            ph.update(o.name.encode());ph.update(array.array('f',[v for row in o.matrix_world for v in row]).tobytes())
    s.frame_set(old)
    cams={c.name:{'lens':c.data.lens,'sensor_width':c.data.sensor_width,'shift_x':c.data.shift_x,'shift_y':c.data.shift_y,'width':c.get('width'),'height':c.get('height')} for c in bpy.data.objects if c.type=='CAMERA'}
    return {'mesh_coordinates_sha256':mh.hexdigest(),'non_light_poses_all_frames_sha256':ph.hexdigest(),
            'material_nodes_sha256':hashlib.sha256(json.dumps(materials,sort_keys=True,default=str).encode()).hexdigest(),
            'mesh_count':len(meshes),'object_count_without_lights':len(tracked),'cameras':cams,
            'frames':[s.frame_start,s.frame_end],'fps':s.render.fps,
            'view_transform':s.view_settings.view_transform,'look':s.view_settings.look,'exposure':s.view_settings.exposure,'gamma':s.view_settings.gamma}


def light_state(o):
    d=o.data
    return {'name':o.name,'color_linear':list(d.color),'power_W':d.energy,
            'use_temperature':d.use_temperature,'temperature_K':d.temperature,
            'temperature_color_linear':list(d.temperature_color),'size_m':d.size,
            'matrix':[list(r) for r in o.matrix_world]}


def main():
    p=argparse.ArgumentParser();p.add_argument('--preview',action='store_true')
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    (OUT/'data').mkdir(parents=True,exist_ok=True)
    source_hash=digest_file(SOURCE)
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    s=bpy.context.scene
    original=capture_state()
    lights=[]
    for name,temp in [('broad room ceiling',3200.),('left room fill',3500.)]:
        o=bpy.data.objects[name];before=light_state(o)
        o.data.color=(1,1,1)
        o.data.use_temperature=True
        o.data.temperature=temp
        lights.append({'before':before,'after':light_state(o)})
    bg=s.world.node_tree.nodes['Background']
    world_before={'color_linear':list(bg.inputs['Color'].default_value),'strength':bg.inputs['Strength'].default_value}
    # Use Blender's native Planckian-light conversion for the ambient color too.
    probe=bpy.data.lights.new('temporary temperature reference','AREA')
    probe.use_temperature=True;probe.temperature=3300.
    color=list(probe.temperature_color)
    bpy.data.lights.remove(probe)
    weights=[.2126,.7152,.0722]
    old_luma=sum(v*w for v,w in zip(world_before['color_linear'][:3],weights))
    warm_luma=sum(v*w for v,w in zip(color,weights))
    color=[v*old_luma/warm_luma for v in color]
    bg.inputs['Color'].default_value=(*color,1)
    world_after={'temperature_K':3300,'color_linear':list(bg.inputs['Color'].default_value),'strength':bg.inputs['Strength'].default_value,
                 'luminance_normalization':'same Rec.709 linear luminance as baseline ambient color'}
    after=capture_state()
    assert original==after,'Something other than lights or world illumination changed'
    s['lighting_variant']='warm_3200K_key_3500K_fill_3300K_ambient'
    s.camera=bpy.data.objects['head'];s.frame_set(1)
    s.render.resolution_x=960;s.render.resolution_y=768
    s.render.engine='BLENDER_EEVEE';s.eevee.use_raytracing=True;s.eevee.taa_render_samples=96
    s.render.filepath=str(OUT/'frames/head/000000.png')
    path=OUT/'scene_replay_warm.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    report={'created_utc':datetime.now(timezone.utc).isoformat(),'source_blend':str(SOURCE),'source_blend_sha256':source_hash,
            'warm_blend':str(path),'warm_blend_sha256':digest_file(path),'lights':lights,
            'world_before':world_before,'world_after':world_after,'nonlighting_state_before':original,'nonlighting_state_after':after,
            'only_lighting_changed':True,'renderer':'Blender 5.2 EEVEE / ray tracing / 96 samples',
            'description_zh':'主灯 3200 K，补光 3500 K，环境光 3300 K；修改实际光源及世界照明。保留灯位、功率、柔光尺寸、材质、相机、动画、曝光和色彩变换。'}
    (OUT/'data/lighting_variant.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('WARM_SCENE_SAVED',str(path),json.dumps(world_after),flush=True)
    if args.preview:
        for name in ['head','left_wrist','right_wrist']:
            c=bpy.data.objects[name];s.camera=c;s.render.resolution_x=c['width'];s.render.resolution_y=c['height']
            folder=OUT/'previews';folder.mkdir(exist_ok=True)
            s.render.filepath=str(folder/f'{name}_000000.png')
            bpy.ops.render.render(write_still=True)
    assert digest_file(SOURCE)==source_hash,'Source blend changed during variant creation'


if __name__=='__main__':main()
