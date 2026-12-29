"""Blender scene construction from measured URDF poses and documented estimates.

Run with Blender --background --python this_file -- [--preview].
All scene coordinates are in the measured torso frame, in metres.
"""
import bpy
import json
import math
import sys
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path
from mathutils import Matrix, Vector, Euler, Quaternion

OUT = Path(__file__).resolve().parents[1]
ROOT = OUT.parent
ROBOT = ROOT / '原始视频/gino_mujoco-master@f41b68dc149/robot'
sys.path.insert(0, str(OUT / 'scripts'))


def mat(name, rgb, rough=.4, metal=0., transmission=0.):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)
    m.use_nodes = True
    p = m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value = (*rgb, 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Transmission Weight'].default_value = transmission
    return m


def empty(name):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.empty_display_size = .03
    return o


def pose(o, matrix, frame=None):
    o.rotation_mode = 'QUATERNION'
    M = Matrix(matrix)
    o.location = M.to_translation()
    q = M.to_quaternion()
    if frame is not None and o.rotation_quaternion.dot(q) < 0:
        q.negate()
    o.rotation_quaternion = q
    if frame is not None:
        o.keyframe_insert('location', frame=frame)
        o.keyframe_insert('rotation_quaternion', frame=frame)


def box(name, loc, dims, material, bevel=0., parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if material:
        o.data.materials.append(material)
    if bevel:
        m = o.modifiers.new('rounded manufacturing edges', 'BEVEL')
        m.width = bevel
        m.segments = 3
        o.modifiers.new('weighted normals', 'WEIGHTED_NORMAL')
    if parent:
        o.parent = parent
    return o


def cylinder(name, loc, radius, depth, material, rotation=None, parent=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth, location=loc)
    o = bpy.context.object
    o.name = name
    if rotation:
        o.rotation_euler = rotation
    if material:
        o.data.materials.append(material)
    for p in o.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    if parent:
        o.parent = parent
    return o


def curve(name, points, radius, material):
    c = bpy.data.curves.new(name, 'CURVE')
    c.dimensions = '3D'
    c.bevel_depth = radius
    c.bevel_resolution = 2
    s = c.splines.new('BEZIER')
    s.bezier_points.add(len(points)-1)
    for p, v in zip(s.bezier_points, points):
        p.co = v
        p.handle_left_type = p.handle_right_type = 'AUTO'
    o = bpy.data.objects.new(name, c)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def parse_transform(element):
    if element is None:
        return Matrix.Identity(4)
    xyz = [float(v) for v in element.get('xyz', '0 0 0').split()]
    rpy = [float(v) for v in element.get('rpy', '0 0 0').split()]
    m = Euler(rpy, 'XYZ').to_matrix().to_4x4()
    m.translation = xyz
    return m


MESH_CACHE = {}


def stl(name, path, material, parent, origin=None):
    path = Path(path)
    if str(path) in MESH_CACHE:
        o = bpy.data.objects.new(name, MESH_CACHE[str(path)])
        bpy.context.collection.objects.link(o)
    else:
        bpy.ops.wm.stl_import(filepath=str(path))
        o = bpy.context.object
        o.name = name
        # Reuse imported CAD geometry for repeated gripper parts.
        for p in o.data.polygons:
            p.use_smooth = False
        o.modifiers.new('CAD weighted normals','WEIGHTED_NORMAL')
        MESH_CACHE[str(path)] = o.data
    o.name = name
    o.parent = parent
    o.matrix_basis = origin or Matrix.Identity(4)
    if not o.data.materials:
        o.data.materials.append(material)
    return o


def build_robot(trajectory, materials):
    urdf = ET.parse(ROBOT / 'gino_v1_1.urdf').getroot()
    links = {}
    for el in urdf.findall('link'):
        name = el.get('name')
        o = empty(name)
        o['source'] = 'URDF / observation.state.joint'
        links[name] = o
        for idx, visual in enumerate(el.findall('visual')):
            if 'end_effector' in name or not name.startswith(('left_','right_','armleft','armright')):
                continue  # URDF TCP marker is a diagnostic glyph.
            mesh = visual.find('geometry/mesh')
            color = materials['white']
            if any(name.endswith('link'+str(i)) for i in (1,3,6,7)) or 'base_link' in name and name.startswith(('left','right')):
                color = materials['black']
            if mesh is not None:
                path = ROBOT / mesh.get('filename')
                if path.exists():
                    stl(name+'_visual_'+str(idx), path, color, o, parse_transform(visual.find('origin')))
    for f in trajectory['frames']:
        for name, matrix in f['link_poses_torso'].items():
            if name in links:
                pose(links[name], matrix, f['blender_frame'])
    grippers = {}
    gripper_xml = ET.parse(ROBOT / 'ctag2f90d_gripper.urdf').getroot()
    joint_xml = list(gripper_xml.findall('joint'))
    for side, gi in [('left',0), ('right',1)]:
        root = links[side+'_end_effector_link']
        parts = {'base': root}
        for link in gripper_xml.findall('link'):
            n = link.get('name')
            if n == 'base':
                continue
            o = empty(side+'_gripper_'+n)
            parts[n] = o
            for idx, visual in enumerate(link.findall('visual')):
                filename = visual.find('geometry/mesh').get('filename').split('/')[-1]
                v=stl(side+'_gripper_'+n+'_visual', ROBOT/'meshes'/filename, materials['black'], o, parse_transform(visual.find('origin')))
                if n=='base_link':
                    v.scale.z=.70
                    v.location.z=.038
                    cylinder(side+'_white_wrist_camera_band',(0,0,.025),.041,.016,materials['white'],parent=o)
        for j in joint_xml:
            parts[j.find('child').get('link')].parent = parts[j.find('parent').get('link')]
        for f in trajectory['frames']:
            # Width fraction is recorded; the linkage conversion is an estimate.
            normalized = f['gripper'][gi]
            drive = -.91 * (1.0-normalized)
            for j in joint_xml:
                q = drive if j.get('name') == 'Left_1_Joint' else 0.
                mimic = j.find('mimic')
                if mimic is not None:
                    q = drive * float(mimic.get('multiplier','1')) + float(mimic.get('offset','0'))
                M = parse_transform(j.find('origin'))
                if j.get('type') == 'revolute':
                    axis = Vector([float(v) for v in j.find('axis').get('xyz').split()])
                    M = M @ Quaternion(axis,q).to_matrix().to_4x4()
                pose(parts[j.find('child').get('link')], M, f['blender_frame'])
        grippers[side] = parts
        # Gold screw heads provide visual structure matching the recorded gripper.
        for x in [-.030141,.030141]:
            for y in [-.010,.010]:
                cylinder(side+'_fixed_hinge', (x,y,.10415), .0042, .004, materials['screw'], (math.pi/2,0,0), parts['base_link'])
    return links, grippers


def round_ring(dx,dy,r,z):
    points=[]
    for x,y,a in [(dx/2-r,dy/2-r,0),(-dx/2+r,dy/2-r,90),(-dx/2+r,-dy/2+r,180),(dx/2-r,-dy/2+r,270)]:
        for i in range(7):
            t=math.radians(a+i*90/6)
            points.append((x+r*math.cos(t),y+r*math.sin(t),z))
    return points


def build_crate(name, center, dims, materials):
    dx,dy,h = dims
    root=empty(name)
    root.location=center
    rings=[round_ring(dx-.055,dy-.055,.025,0), round_ring(dx,dy,.027,h),
           round_ring(dx-.014,dy-.014,.023,h), round_ring(dx-.069,dy-.069,.020,.008)]
    N=len(rings[0]); vertices=sum(rings,[]); faces=[]
    for a,b in [(0,1),(1,2),(2,3)]:
        for i in range(N):
            k=(i+1)%N
            faces.append((a*N+i,a*N+k,b*N+k,b*N+i))
    faces.append(tuple(range(3*N,4*N)))
    faces.append(tuple(reversed(range(N))))
    m=bpy.data.meshes.new(name+'_open_shell');m.from_pydata(vertices,[],faces);m.update()
    o=bpy.data.objects.new(name+'_open_shell',m);bpy.context.collection.objects.link(o);o.parent=root
    o.data.materials.append(materials['crate']);o.data.materials.append(materials['rim'])
    for i,p in enumerate(o.data.polygons):
        if N<=i<2*N:p.material_index=1
    bev=o.modifiers.new('moulded edges','BEVEL');bev.width=.002;bev.segments=2
    o.modifiers.new('plastic normals','WEIGHTED_NORMAL')
    # Thick rolled rim, modeled as curved closed rounded rectangle.
    points=round_ring(dx,dy,.027,h)
    c=bpy.data.curves.new(name+'_rim','CURVE');c.dimensions='3D';c.bevel_depth=.0045;c.bevel_resolution=3
    sp=c.splines.new('POLY');sp.points.add(len(points)-1)
    for p,v in zip(sp.points,points):p.co=(*v,1)
    sp.use_cyclic_u=True
    rim=bpy.data.objects.new(name+'_rim',c);bpy.context.collection.objects.link(rim);rim.parent=root;c.materials.append(materials['rim'])
    return root


def build_environment(config, materials):
    scene_cfg=config['scene']
    table_z=scene_cfg['table_z']
    table_center=scene_cfg.get('table_center',[.65,0])
    green=materials['green']
    # Subtle scratches and mottling on the worn green work surface.
    nodes=green.node_tree.nodes;links=green.node_tree.links;p=nodes.get('Principled BSDF')
    tex=nodes.new('ShaderNodeTexNoise');tex.inputs['Scale'].default_value=46;tex.inputs['Detail'].default_value=3
    ramp=nodes.new('ShaderNodeValToRGB');ramp.color_ramp.elements[0].color=(.012,.13,.055,1);ramp.color_ramp.elements[1].color=(.055,.33,.135,1)
    links.new(tex.outputs['Fac'],ramp.inputs[0]);links.new(ramp.outputs[0],p.inputs['Base Color'])
    box('green worktable',(table_center[0],table_center[1],table_z-.025),(.87,1.4,.05),green,.008)
    floor_z=-1.13428
    floor=box('grey speckled floor',(.7,0,floor_z-.02),(5,5,.04),materials['floor'])
    nd=materials['floor'].node_tree.nodes;lk=materials['floor'].node_tree.links
    tx=nd.new('ShaderNodeTexNoise');tx.inputs['Scale'].default_value=650;tx.inputs['Detail'].default_value=1
    ramp=nd.new('ShaderNodeValToRGB');ramp.color_ramp.elements[0].color=(.095,.095,.085,1);ramp.color_ramp.elements[1].color=(.3,.31,.29,1)
    lk.new(tx.outputs['Fac'],ramp.inputs[0]);lk.new(ramp.outputs[0],nd.get('Principled BSDF').inputs['Base Color'])
    for x in [.08,.86]:
        for y in [-.62,.62]:box('table leg',(x,y,(table_z+floor_z)/2),(.04,.04,table_z-floor_z),materials['aluminum'],.003)
    # White partition wall, silver framing, and one return panel.
    wall_x=scene_cfg.get('wall_x',1.32)
    wall_y=scene_cfg.get('wall_y',.0)
    wall_bottom=floor_z+.03;wall_top=1.35
    box('rear partition panel',(wall_x,wall_y,(wall_bottom+wall_top)/2),(.035,3.,wall_top-wall_bottom),materials['wall'],.002)
    for y in scene_cfg.get('panel_posts_y',[-1.25,-.45,.48,1.3]):
        box('aluminum partition upright',(wall_x-.028,y,(wall_bottom+wall_top)/2),(.024,.027,wall_top-wall_bottom),materials['aluminum'],.002)
    for z in [floor_z+.03,.29,1.34]:
        box('aluminum partition rail',(wall_x-.028,0,z),(.024,3,.025),materials['aluminum'],.002)
    box('partition return',(wall_x-.55,1.1,.04),(1.1,.03,2.3),materials['wall'],.003)
    for x in [wall_x-1.07,wall_x-.52,wall_x-.02]:
        box('return partition upright',(x,1.075,.04),(.025,.026,2.3),materials['aluminum'],.002)
    crate=build_crate('source_bin',scene_cfg['bin_center'],scene_cfg['bin_dims'],materials)
    # Lower-right second tote and tabletop controls visible in the reference.
    secondary=build_crate('secondary_bin',[.17,-.78,table_z+.004],[.46,.51,.26],materials)
    secondary.rotation_euler.z=-.22
    control=box('tabletop robot controller',[.30,0,table_z+.04],[.18,.28,.08],materials['black'],.007)
    box('controller top',[.30,.03,table_z+.083],[.15,.20,.006],materials['black'],.002)
    box('controller face',[.21,0,table_z+.042],[.009,.265,.08],materials['white'],.003)
    box('emergency switch plate',[.285,-.115,table_z+.085],[.075,.046,.012],materials['white'],.001)
    cylinder('red emergency stop',[.285,-.115,table_z+.102],.013,.013,materials['red'])
    for x in [.23,.37]:
        for y in [-.06,.10]:cylinder('controller bolt',[x,y,table_z+.091],.004,.003,materials['aluminum'])
    box('white power strip',[.40,-.57,table_z+.017],[.07,.20,.032],materials['white'],.004)
    for k in range(3):box('power socket',[.40,-.51-.058*k,table_z+.034],[.029,.026,.003],materials['black'],.002)
    curve('black cable',[([.14,.06,table_z+.02]),[.07,.24,table_z+.008],[.31,.44,table_z+.008],[.64,.6,table_z+.01]],.003,materials['black'])
    curve('white power cable',[[.42,-.60,table_z+.025],[.61,-.57,table_z+.007],[.75,-.67,table_z+.007],[.86,-.52,table_z+.007]],.0024,materials['white'])
    return crate


def camera(name, K, matrix, dims):
    data=bpy.data.cameras.new(name);o=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(o)
    w,h=dims
    data.type='PERSP';data.sensor_fit='HORIZONTAL';data.sensor_width=36
    data.lens=float(K[0][0])*36/w
    data.shift_x=-(float(K[0][2])-w/2)/w
    data.shift_y=(float(K[1][2])-h/2)/w
    data.clip_start=.007;data.clip_end=25
    o.matrix_world=Matrix(matrix)
    o['width']=w;o['height']=h;o['fx']=K[0][0];o['fy']=K[1][1]
    return o


def build_cameras(config, links):
    cameras={}
    for name,cfg in config['cameras'].items():
        c=camera(name,cfg['K'],cfg['T_parent_from_camera_blender'],cfg['resolution'])
        if cfg.get('parent_link'):
            c.parent=links[cfg['parent_link']]
            c.matrix_basis=Matrix(cfg['T_parent_from_camera_blender'])
        c['calibration_status']=cfg['status']
        cameras[name]=c
    return cameras


def light(name,loc,energy,size,color,target):
    d=bpy.data.lights.new(name,'AREA');o=bpy.data.objects.new(name,d);bpy.context.collection.objects.link(o)
    o.location=loc;d.energy=energy;d.shape='DISK';d.size=size;d.color=color
    o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
    return o


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preview',action='store_true');parser.add_argument('--config',default=str(OUT/'data/scene_config.json'))
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    config=json.load(open(args.config));trajectory=json.load(open(OUT/'data/trajectory.json'))
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    materials={
        'white':mat('robot warm white',(.74,.77,.76),.29,.08),
        'black':mat('robot black polymer',(.012,.016,.017),.48,.04),
        'screw':mat('brass fasteners',(.48,.38,.17),.26,.75),
        'green':mat('worn green worktable',(.04,.27,.10),.68),
        'crate':mat('grey white polypropylene',(.48,.57,.57),.38,0,.03),
        'rim':mat('pale polypropylene rim',(.75,.81,.80),.28),
        'wall':mat('off white partition',(.63,.64,.61),.85),
        'aluminum':mat('anodized aluminum',(.39,.45,.44),.45,.52),
        'floor':mat('floor',(.2,.2,.2),.95),
        'red':mat('emergency red',(.52,.025,.018),.4),
    }
    links,grippers=build_robot(trajectory,materials)
    before=set(bpy.data.objects)
    build_environment(config,materials)
    new=set(bpy.data.objects)-before
    work=empty('workbench frame estimated from box rim')
    work.matrix_world=Matrix(config['scene']['T_torso_from_workbench'])
    for o in new:
        if o.parent is None:o.parent=work
    from bottle_asset import create_bottle
    object_cfg=config['objects']
    for i,item in enumerate(object_cfg['static_bottles']):
        o=create_bottle('bottle_%02d'%i,**object_cfg['bottle_dimensions'])
        pose(o,item['T_torso_from_bottle'])
    target=create_bottle('grasped_bottle',**object_cfg['bottle_dimensions'])
    poses=object_cfg['target_poses']
    for frame,M in enumerate(poses,1):pose(target,M,frame)
    target['trajectory_source']='estimated initial pose and grasp constraint; measured right flange trajectory'
    cameras=build_cameras(config,links)
    W=Matrix(config['scene']['T_torso_from_workbench'])
    light('broad room ceiling',W@Vector((.30,.3,1.5)),100,2.5,(1,.965,.92),W@Vector((.65,0,0)))
    light('left room fill',W@Vector((.2,1.4,.9)),30,1.8,(.93,.97,1),W@Vector((.6,0,.1)))
    s=bpy.context.scene;s.render.engine='BLENDER_EEVEE'
    s.eevee.taa_render_samples=64
    s.render.fps=30;s.render.fps_base=1;s.frame_start=1;s.frame_end=trajectory['frame_count']
    s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGB';s.render.image_settings.color_depth='8'
    s.render.film_transparent=False;s.render.resolution_percentage=100
    s.world.use_nodes=True;s.world.node_tree.nodes['Background'].inputs[0].default_value=(.55,.60,.62,1);s.world.node_tree.nodes['Background'].inputs[1].default_value=.32
    s.view_settings.view_transform='AgX';s.view_settings.look='AgX - Medium High Contrast';s.view_settings.exposure=0.0
    s.camera=cameras['head'];s.render.resolution_x=960;s.render.resolution_y=768
    s['source_frame_index_offset']=-1;s['replay_mode']='measured observation joint kinematics'
    s['scene_estimates']=json.dumps(config.get('assumptions',[]),ensure_ascii=False)
    s.frame_set(1)
    # Keep the saved project easy to inspect from the head camera.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'scene_replay.blend'))
    if args.preview:
        dest=OUT/'previews';dest.mkdir(exist_ok=True)
        for name,c in cameras.items():
            for frame in [0,46,85]:
                s.frame_set(frame+1);s.camera=c;s.render.resolution_x=c['width'];s.render.resolution_y=c['height']
                s.render.filepath=str(dest/('%s_%04d.png'%(name,frame)))
                bpy.ops.render.render(write_still=True)
    print('SCENE_READY',str(OUT/'scene_replay.blend'),flush=True)


if __name__=='__main__':main()
