"""Replace the room with a compact warehouse while preserving the replay.

Blender --background --factory-startup --python this_file -- --preview
All new geometry is built in the existing estimated workbench coordinate frame.
"""
import argparse
import array
import hashlib
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / 'warehouse'
SOURCE = BASE / 'warm_light/scene_replay_warm.blend'
sys.path.insert(0, str(BASE / 'scripts'))
from build_scene import box, empty, mat
from make_warm_variant import light_state


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture_task(names):
    """Hash actual geometry, materials and every evaluated task pose."""
    objects = [bpy.data.objects[name] for name in sorted(names)]
    scene = bpy.context.scene
    gh, ph = hashlib.sha256(), hashlib.sha256()
    material_state = {}
    for obj in objects:
        gh.update(obj.name.encode())
        gh.update(str(obj.parent.name if obj.parent else None).encode())
        if obj.type == 'MESH':
            values = array.array('f', [0.] * (len(obj.data.vertices) * 3))
            obj.data.vertices.foreach_get('co', values)
            gh.update(values.tobytes())
            for face in obj.data.polygons:
                gh.update(array.array('i', [*face.vertices, face.material_index]).tobytes())
        for material in getattr(obj.data, 'materials', []):
            if material is None or material.name in material_state:
                continue
            nodes, links = [], []
            if material.node_tree:
                for node in material.node_tree.nodes:
                    inputs = {}
                    for socket in node.inputs:
                        if hasattr(socket, 'default_value'):
                            v = socket.default_value
                            inputs[socket.identifier] = list(v) if hasattr(v, '__len__') else v
                    nodes.append({'name': node.name, 'type': node.type, 'inputs': inputs,
                                  'image': getattr(getattr(node, 'image', None), 'name', None)})
                links = sorted((l.from_node.name, l.from_socket.identifier,
                                l.to_node.name, l.to_socket.identifier) for l in material.node_tree.links)
            material_state[material.name] = {'nodes': nodes, 'links': links}
    old = scene.frame_current
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        for obj in objects:
            ph.update(obj.name.encode())
            ph.update(array.array('f', [v for row in obj.matrix_world for v in row]).tobytes())
    scene.frame_set(old)
    cameras = {}
    for obj in objects:
        if obj.type == 'CAMERA':
            cameras[obj.name] = {k: getattr(obj.data, k) for k in
                                ('lens', 'sensor_fit', 'sensor_width', 'shift_x', 'shift_y',
                                 'clip_start', 'clip_end')}
            cameras[obj.name].update({k: obj.get(k) for k in ('width', 'height', 'fx', 'fy')})
    return {'object_count': len(objects), 'object_names': sorted(names),
            'geometry_sha256': gh.hexdigest(), 'all_frame_world_poses_sha256': ph.hexdigest(),
            'materials_sha256': hashlib.sha256(json.dumps(material_state, sort_keys=True,
                                                         default=str).encode()).hexdigest(),
            'cameras': cameras, 'frames': [scene.frame_start, scene.frame_end],
            'fps': scene.render.fps, 'fps_base': scene.render.fps_base}


def lighting_state():
    s = bpy.context.scene
    bg = s.world.node_tree.nodes['Background']
    return {'lights': [light_state(o) for o in sorted(bpy.data.objects, key=lambda o: o.name)
                       if o.type == 'LIGHT'],
            'world_color': list(bg.inputs['Color'].default_value),
            'world_strength': bg.inputs['Strength'].default_value,
            'view_transform': s.view_settings.view_transform, 'look': s.view_settings.look,
            'exposure': s.view_settings.exposure, 'gamma': s.view_settings.gamma}


def mottled(material, low, high, scale, bump_strength=0., bump_distance=.004):
    nt = material.node_tree
    p = nt.nodes.get('Principled BSDF')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = scale
    noise.inputs['Detail'].default_value = 2.
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (*low, 1)
    ramp.color_ramp.elements[1].color = (*high, 1)
    nt.links.new(noise.outputs['Fac'], ramp.inputs[0])
    nt.links.new(ramp.outputs['Color'], p.inputs['Base Color'])
    if bump_strength:
        bump = nt.nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value = bump_strength
        bump.inputs['Distance'].default_value = bump_distance
        nt.links.new(noise.outputs['Fac'], bump.inputs['Height'])
        nt.links.new(bump.outputs['Normal'], p.inputs['Normal'])


def build_warehouse(work, floor_z, table_z):
    collection = bpy.data.collections.new('WAREHOUSE | racks, cartons and factory shell')
    bpy.context.scene.collection.children.link(collection)
    root = empty('warehouse environment | workbench coordinates')
    root.parent = work
    created = []

    def own(obj, parent=None):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        collection.objects.link(obj)
        obj.parent = parent if parent is not None else root
        obj['environment_variant'] = 'warehouse'
        created.append(obj)
        return obj

    own(root, work)

    def block(name, pos, dims, material, bevel=.002, parent=None):
        return own(box(name, pos, dims, material, bevel), parent)

    def bar(name, a, b, width, material):
        a, b = Vector(a), Vector(b)
        obj = block(name, (a + b) / 2, (width, width, (b - a).length), material, .001)
        obj.rotation_euler = (b - a).to_track_quat('Z', 'Y').to_euler()
        return obj

    def front_text(name, body, pos, size, material):
        # Text plane faces -X, along the warehouse aisle toward the robot.
        data = bpy.data.curves.new(name, 'FONT')
        data.body = body
        data.size = size
        data.align_x = 'CENTER'
        data.align_y = 'CENTER'
        data.extrude = .00015
        data.materials.append(material)
        obj = bpy.data.objects.new(name, data)
        collection.objects.link(obj)
        obj.location = pos
        obj.rotation_euler = (math.pi / 2, 0, -math.pi / 2)
        return own(obj)

    m = {
        'concrete': mat('WH concrete satin grey', (.26, .28, .29), .88),
        'wall': mat('WH grey wall cladding', (.40, .44, .47), .8, .12),
        'steel': mat('WH graphite powder coated steel', (.040, .055, .071), .48, .56),
        'blue': mat('WH blue rack uprights', (.025, .12, .32), .4, .35),
        'orange': mat('WH orange rack crossbeams', (.75, .145, .024), .43, .18),
        'deck': mat('WH galvanized shelf decking', (.27, .31, .33), .52, .65),
        'wood': mat('WH unfinished pallet timber', (.35, .20, .095), .82),
        'yellow': mat('WH safety yellow', (.87, .55, .035), .63),
        'black': mat('WH stencil and rubber', (.017, .021, .024), .78),
        'paper': mat('WH shipping labels', (.82, .79, .67), .87),
        'tape': mat('WH carton sealing tape', (.51, .32, .13), .5),
    }
    cartons = [mat('WH kraft carton shade %d' % i, c, .84) for i, c in enumerate(
        [(.44, .29, .15), (.56, .39, .22), (.36, .235, .115), (.63, .46, .27)])]
    mottled(m['concrete'], (.19, .205, .22), (.31, .325, .34), 58, .15, .002)
    mottled(m['steel'], (.024, .034, .044), (.061, .073, .086), 95, .07, .0003)
    mottled(m['wood'], (.23, .12, .05), (.45, .29, .14), 9, .1, .001)
    for material in cartons:
        rgb = list(material.diffuse_color)[:3]
        mottled(material, [v*.85 for v in rgb], [v*1.1 for v in rgb], 38, .07, .0003)

    block('WH concrete floor slab', (1.1, 0, floor_z - .055), (9, 8, .11), m['concrete'], 0)
    for x in [-2, 0, 2, 4]:
        block('WH floor expansion joint', (x, 0, floor_z + .0001), (.006, 8, .001), m['deck'], 0)
    for y in [-3, -1, 1, 3]:
        block('WH floor expansion joint', (1, y, floor_z + .0001), (9, .006, .001), m['deck'], 0)
    for x in [1.03, 1.31]:
        block('WH yellow cross aisle line', (x, 0, floor_z + .0012), (.045, 6.1, .002), m['yellow'], 0)
    for y in [-1.1, 1.1]:
        block('WH yellow workstation boundary', (-.03, y, floor_z + .0012), (2.1, .045, .002), m['yellow'], 0)
    # Background room shell is wider and deeper than the original partitions.
    block('WH rear concrete wall', (4.3, 0, .41), (.12, 8, 3.1), m['wall'], .005)
    for y in [-3.8, 3.8]:
        block('WH side cladding', (1.15, y, .41), (6.3, .08, 3.1), m['wall'], .005)
    for y in [-3.6 + i * .3 for i in range(25)]:
        block('WH rear cladding seam', (4.23, y, .45), (.015, .018, 3.1), m['deck'], .001)
    for y in [-3.2, 3.2]:
        block('WH structural column', (3.95, y, .55), (.18, .18, 3.4), m['steel'], .007)
    block('WH overhead factory beam', (3.95, 0, 2.16), (.22, 6.55, .20), m['steel'], .008)
    # A segmented loading door visible between rack structures from oblique views.
    block('WH shutter dark recess', (4.20, -2.65, .15), (.055, 1.55, 2.4), m['steel'], .004)
    for k in range(12):
        block('WH roller shutter slat', (4.16, -2.65, floor_z + .14 + k*.195),
              (.025, 1.42, .183), m['deck'], .003)
    front_text('WH loading dock sign', 'LOADING 01', (4.12, -2.65, 1.58), .12, m['paper'])

    def pallet(name, x, y, z, dx=.66, dy=1.06):
        for px in [-dx*.34, 0, dx*.34]:
            block(name + ' runner', (x+px, y, z+.045), (.075, dy, .09), m['wood'], .003)
        for k in range(5):
            block(name + ' deck plank', (x, y-dy/2+(k+.5)*dy/5, z+.107),
                  (dx, dy/5-.012, .035), m['wood'], .002)
        return z+.125

    rng = random.Random(917)

    def carton(name, x, y, z, dx, dy, h, shade=0, label=True):
        block(name, (x, y, z+h/2), (dx, dy, h), cartons[shade % len(cartons)], .005)
        block(name + ' tape top', (x, y, z+h+.0008), (dx+.001, .055, .0015), m['tape'], .0003)
        block(name + ' tape front', (x-dx/2-.0008, y, z+h/2), (.0015, .055, h), m['tape'], .0003)
        if label:
            ly, lz = y+dy*.2, z+h*.53
            block(name + ' label', (x-dx/2-.002, ly, lz), (.001, dy*.31, h*.29), m['paper'], .001)
            for i in range(7):
                block(name + ' barcode', (x-dx/2-.003, ly-dy*.11+i*dy*.035, lz-h*.025),
                      (.001, dy*(.009 if i%3 else .016), h*.13), m['black'], 0)

    # Three bays with open backs, bracing, shelf decks, labels and packed cartons.
    for bay, cy in enumerate([-1.48, 0, 1.48]):
        for x in [1.52, 2.16]:
            for y in [cy-.68, cy+.68]:
                block('WH rack %d blue upright' % bay, (x, y, floor_z+1.29),
                      (.062, .066, 2.58), m['blue'], .003)
                block('WH rack footplate', (x, y, floor_z+.015), (.14, .13, .03), m['steel'], .003)
        for side_y in [cy-.68, cy+.68]:
            bar('WH rack diagonal brace', (1.52, side_y, floor_z+.21),
                (2.16, side_y, floor_z+1.25), .024, m['deck'])
            bar('WH rack diagonal brace', (2.16, side_y, floor_z+1.25),
                (1.52, side_y, floor_z+2.42), .024, m['deck'])
        for level, height in enumerate([.19, .87, 1.55, 2.23]):
            sz = floor_z + height
            for x in [1.52, 2.16]:
                block('WH rack orange load beam', (x, cy, sz), (.066, 1.40, .083), m['orange'], .003)
            block('WH rack galvanized shelf', (1.84, cy, sz+.025), (.64, 1.34, .035), m['deck'], .002)
            block('WH rack location label', (1.484, cy, sz), (.003, .22, .063), m['paper'], .001)
            front_text('WH rack location ID', 'A%d-%02d' % (bay+1, level+1),
                       (1.481, cy, sz), .036, m['black'])
            for j, yy in enumerate([cy-.43, cy, cy+.44]):
                if (bay, level, j) in {(0, 2, 1), (2, 1, 2), (1, 3, 2)}:
                    continue
                dx, dy = rng.uniform(.40, .53), rng.uniform(.32, .39)
                h = rng.uniform(.30, .48)
                carton('WH carton %d-%d-%d' % (bay, level, j), 1.81+rng.uniform(-.025, .025),
                       yy, sz+.044, dx, dy, h, bay+level+j)

    pz = pallet('WH staged pallet', 2.8, -2.6, floor_z, .8, 1.15)
    for k in range(2):
        for j in range(2):
            carton('WH pallet shipping carton', 2.8, -2.88+j*.54, pz+k*.41,
                   .69, .48, .40, k+j)
    # Rack-end bollards keep the aisle readable without entering the robot workspace.
    for y in [-2.27, 2.27]:
        block('WH yellow rack end guard', (1.48, y, floor_z+.24), (.10, .12, .48), m['yellow'], .012)
        for z in [floor_z+.16, floor_z+.33]:
            block('WH guard black band', (1.425, y, z), (.003, .121, .065), m['black'], .001)

    # Replace only the work surface material; task geometry stays at the same height.
    table = bpy.data.objects['green worktable']
    table.name = 'warehouse dark metal worktable'
    table.data.materials.clear()
    table.data.materials.append(m['steel'])
    # The thin aprons and braces sit below the existing surface and away from tools.
    for y in [-.67, .67]:
        block('WH bench steel apron', (.47, y, table_z-.08), (.85, .025, .10), m['steel'], .003)
    for x in [.07, .87]:
        block('WH bench steel apron', (x, 0, table_z-.08), (.025, 1.34, .10), m['steel'], .003)
        block('WH bench low cross brace', (x, 0, floor_z+.20), (.032, 1.28, .04), m['steel'], .002)
    # Non-emitting fixture housing above the retained warm area light.
    block('WH ceiling fixture housing', (.30, .30, 1.57), (1.35, .45, .065), m['steel'], .01)
    block('WH ceiling fixture diffuser', (.30, .30, 1.531), (1.26, .38, .009), m['paper'], .003)
    return {'new_object_count': len(created), 'new_collection': collection.name,
            'rack_bays': 3, 'levels_per_bay': 4,
            'nearest_rack_front_x_workbench_m': 1.481,
            'floor_z_workbench_m': floor_z,
            'worktable_material': m['steel'].name}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    (OUT/'data').mkdir(parents=True, exist_ok=True)
    source_hash = digest(SOURCE)
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    s = bpy.context.scene
    config = json.loads((BASE/'data/scene_config.json').read_text())
    prefixes = ('grey speckled floor', 'rear partition panel', 'aluminum partition upright',
                'aluminum partition rail', 'partition return', 'return partition upright')
    removed_names = sorted(o.name for o in bpy.data.objects if o.name.startswith(prefixes))
    protected_names = sorted(o.name for o in bpy.data.objects
                             if o.name not in removed_names and o.name != 'green worktable'
                             and o.type != 'LIGHT')
    before = capture_task(protected_names)
    light_before = lighting_state()
    old_table = bpy.data.objects['green worktable']
    table_before = {'matrix': [list(r) for r in old_table.matrix_world], 'dimensions': list(old_table.dimensions)}
    for name in removed_names:
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
    work = bpy.data.objects['workbench frame estimated from box rim']
    geometry = build_warehouse(work, -1.13428, config['scene']['table_z'])
    after = capture_task(protected_names)
    light_after = lighting_state()
    assert before == after, 'Robot, props, cameras or their evaluated poses changed'
    assert light_before == light_after, 'Warm lights or color management changed'
    table = bpy.data.objects['warehouse dark metal worktable']
    table_after = {'matrix': [list(r) for r in table.matrix_world], 'dimensions': list(table.dimensions)}
    assert table_before == table_after, 'Table location or size changed'
    # Check the whole 115-frame task stays in front of the new shelving.
    inv_work = work.matrix_world.inverted()
    maximum_x = -float('inf')
    for frame in range(s.frame_start, s.frame_end+1):
        s.frame_set(frame)
        bpy.context.view_layer.update()
        for name in protected_names:
            obj = bpy.data.objects[name]
            if obj.type == 'MESH':
                M = inv_work @ obj.matrix_world
                maximum_x = max(maximum_x, *(float((M @ Vector(v)).x) for v in obj.bound_box))
    assert maximum_x < 1.4, ('Task geometry reaches new rack', maximum_x)
    geometry['maximum_task_bounding_box_x_all_frames_m'] = maximum_x
    geometry['task_to_rack_x_separation_m'] = geometry['nearest_rack_front_x_workbench_m'] - maximum_x
    s['environment_variant'] = 'simplified warehouse factory / warm illumination'
    s['environment_description'] = 'Blue-orange storage racks, kraft cartons, pallets, concrete floor, safety lines, dark metal workbench'
    s.camera = bpy.data.objects['head']
    s.frame_set(1)
    s.render.resolution_x, s.render.resolution_y = 960, 768
    s.render.pixel_aspect_x = s.render.pixel_aspect_y = 1
    s.render.engine = 'BLENDER_EEVEE'
    s.eevee.use_raytracing = True
    s.eevee.taa_render_samples = 96
    s.render.filepath = str(OUT/'frames/head/000000.png')
    blend = OUT/'scene_replay_warehouse.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    report = {
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'source_blend': str(SOURCE), 'source_blend_sha256': source_hash,
        'warehouse_blend': str(blend), 'warehouse_blend_sha256': digest(blend),
        'preserved_task_state_before': before, 'preserved_task_state_after': after,
        'task_state_preserved': True, 'lighting_before': light_before, 'lighting_after': light_after,
        'lighting_preserved': True, 'worktable_before': table_before, 'worktable_after': table_after,
        'removed_environment_objects': removed_names, 'warehouse_geometry': geometry,
        'renderer': 'Blender 5.2.1 EEVEE / ray tracing / 96 samples',
        'description_zh': '替换为简化仓储工厂：蓝橙货架、纸箱、托盘、混凝土地面、黄色通道线与深色金属台面。沿用暖光，保留全部机器人、料箱、瓶体、控制器及相机轨迹。',
        'variant_limitations': ['仓储布局为新建合成场景，并非原视频场地实测重建。',
                                '机器人和操作物体继续使用既有运动学重放；相机标定与瓶体接触仍沿用原工程的估计。']}
    (OUT/'data/environment_variant.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print('WAREHOUSE_SCENE_SAVED', str(blend), 'new_objects', geometry['new_object_count'], flush=True)
    print('TASK_AND_LIGHTS_PRESERVED', 'rack clearance', geometry['task_to_rack_x_separation_m'], flush=True)
    if args.preview:
        (OUT/'previews').mkdir(exist_ok=True)
        for name in ('head', 'left_wrist', 'right_wrist'):
            c = bpy.data.objects[name]
            s.camera = c
            s.render.resolution_x, s.render.resolution_y = c['width'], c['height']
            s.render.pixel_aspect_y = c['fx']/c['fy']
            for frame in (0, 46, 85):
                s.frame_set(frame+1)
                s.render.filepath = str(OUT/'previews'/f'{name}_{frame:06d}.png')
                bpy.ops.render.render(write_still=True)
    assert source_hash == digest(SOURCE), 'Warm source changed'


if __name__ == '__main__':
    main()
