"""Compact, source-textured PET bottle asset for Blender 5.x / EEVEE.

Usage: root = create_bottle('bottle_01', length=.20, width=.063, depth=.038)
Root is at cap centre; local +Z points from cap toward bottle base. The detailed
rear label faces local -Y, front pink brand label faces +Y. Length is total bottle
length; the cap extends below root by half its height. This is an appearance
reconstruction; the normalized gripper signal is not physical aperture data.

Run standalone via Blender --background --python bottle_asset.py for preview.
"""
from pathlib import Path
from math import pi, sin, cos, copysign, sqrt
import bpy
from mathutils import Vector

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def _material(name, color, metallic=0.0, roughness=.25, transmission=0.0, alpha=1.0):
    material = bpy.data.materials.get(name)
    if material:
        return material
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.node_tree.nodes.clear()
    bsdf = material.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.name = "BOTTLE_BSDF"
    output = material.node_tree.nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["IOR"].default_value = 1.46
    bsdf.inputs["Transmission Weight"].default_value = transmission
    bsdf.inputs["Alpha"].default_value = alpha
    bsdf.inputs["Coat Weight"].default_value = .35
    bsdf.inputs["Coat Roughness"].default_value = .12
    if alpha < 1:
        material.surface_render_method = "DITHERED"
    material.diffuse_color = (*color, alpha)
    return material


def _label_material(name, filename, metallic=.16):
    material = bpy.data.materials.get(name)
    if material:
        return material
    material = _material(name, (.67,.40,.48), metallic, .29)
    nodes = material.node_tree.nodes
    shader = nodes.get("BOTTLE_BSDF")
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = bpy.data.images.load(str(ASSETS / filename), check_existing=True)
    texture.image.pack()
    texture.interpolation = "Linear"
    material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    material.node_tree.links.new(texture.outputs["Alpha"], shader.inputs["Alpha"])
    material.surface_render_method = "DITHERED"
    shader.inputs["Coat Weight"].default_value = .52
    shader.inputs["Coat Roughness"].default_value = .09
    # Retain measured rainbow colors; subtle view-dependent sheen supplements them.
    shader.inputs["Thin Film IOR"].default_value = 1.32
    shader.inputs["Thin Film Thickness"].default_value = 230
    return material


def _mesh(name, vertices, faces, root, material, uv=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = root
    for poly in mesh.polygons:
        poly.use_smooth = True
    if uv:
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index]
    return obj


def _rings(name, profile, segments, root, material, exponent=1.0, rib=0):
    verts=[]
    for z, rx, ry in profile:
        for i in range(segments):
            a=2*pi*i/segments
            k=1+rib*(1 if i%2==0 else -1)
            verts.append((rx*copysign(abs(cos(a))**exponent,cos(a))*k,
                          ry*copysign(abs(sin(a))**exponent,sin(a))*k,z))
    faces=[]
    for j in range(len(profile)-1):
        for i in range(segments):
            k=j*segments+i;n=j*segments+(i+1)%segments
            faces.append((k,n,n+segments,k+segments))
    faces.append(tuple(range(segments-1,-1,-1)))
    faces.append(tuple((len(profile)-1)*segments+i for i in range(segments)))
    return _mesh(name,verts,faces,root,material)


def _label(name, root, material, width, depth, low, high, side=-1, fraction=.78):
    # A curved grid follows the real broad PET face. It is not a scene billboard.
    nx,nz=20,32
    verts=[];uv=[];faces=[]
    a=width/2;b=depth/2
    for j in range(nz+1):
        v=j/nz
        z=low+(high-low)*v
        for i in range(nx+1):
            u=i/nx;x=(u-.5)*width*fraction
            yy=b*(max(0.01,1-(abs(x)/a)**3.2))**(1/3.2)
            verts.append((x,side*(yy+.00026),z))
            uv.append((u if side==-1 else 1-u,v))
    for j in range(nz):
        for i in range(nx):
            k=j*(nx+1)+i
            face=(k,k+1,k+nx+2,k+nx+1)
            faces.append(face if side==-1 else tuple(reversed(face)))
    return _mesh(name,verts,faces,root,material,uv)


def create_bottle(name, length=.20, width=.063, depth=.038):
    if min(length,width,depth)<=0:
        raise ValueError("Bottle dimensions must be positive")
    root=bpy.data.objects.new(name,None)
    bpy.context.collection.objects.link(root)
    root.empty_display_type="PLAIN_AXES"
    root.empty_display_size=width*.30
    root["asset_type"]="source-textured flattened PET bottle"
    root["root_definition"]="cap centre; local +Z points toward base"
    root["back_label_normal_local"]=[0.,-1.,0.]
    root["dimensions_m"]=[width,depth,length]
    cap_h=length*.115;cap_r=width*.255
    base=length-cap_h/2
    pet=_material("Bottle_PET_bluegrey",(.095,.14,.21),.20,.17,.12,.90)
    pet_edge=_material("Bottle_PET_moulded_edge",(.07,.105,.16),.23,.16,.10,.95)
    cap_mat=_material("Bottle_white_PP_cap",(.91,.92,.91),0,.30)
    silver=_material("Bottle_cap_holographic_band",(.64,.70,.73),.73,.19)
    # Shoulder, broad almost-flat body and rounded heel are actual closed geometry.
    profile=[(cap_h*.42,cap_r*.70,cap_r*.70),
             (cap_h*.93,cap_r*.77,cap_r*.77),
             (length*.16,width*.34,depth*.37),
             (length*.205,width*.465,depth*.47),
             (length*.25,width*.5,depth*.5),
             (base-length*.10,width*.5,depth*.5),
             (base-length*.04,width*.485,depth*.48),
             (base-length*.009,width*.44,depth*.42),
             (base,width*.375,depth*.355)]
    body=_rings(name+"_PET_body",profile,48,root,pet,2/3.2)
    body["surface_type"]="closed rounded superellipse PET silhouette"
    _rings(name+"_heel",[(base-.006,width*.458,depth*.43),
                         (base-.0018,width*.430,depth*.402),
                         (base,width*.375,depth*.355)],48,root,pet_edge,2/3.2)
    _rings(name+"_neck",[(cap_h*.28,cap_r*.74,cap_r*.74),
                         (cap_h*.92,cap_r*.77,cap_r*.77)],40,root,pet_edge)
    _rings(name+"_white_cap",[(-cap_h*.50,cap_r*.90,cap_r*.90),
                              (-cap_h*.43,cap_r,cap_r),
                              (cap_h*.41,cap_r,cap_r),
                              (cap_h*.47,cap_r*.96,cap_r*.96)],96,root,cap_mat,1,.007)
    _rings(name+"_cap_band",[(cap_h*.08,cap_r*1.006,cap_r*1.006),
                             (cap_h*.18,cap_r*1.006,cap_r*1.006)],64,root,silver)
    # Physical label panels, independent of bottle body transparency.
    back_mat=_label_material("Bottle_back_label_original_frame85","bottle_label.png",.19)
    front_mat=_label_material("Bottle_front_label_original_frame42","bottle_label_front.png",.08)
    _label(name+"_back_label",root,back_mat,width,depth,length*.26,base-length*.07,-1,.79)
    _label(name+"_front_label",root,front_mat,width,depth,length*.30,base-length*.16,1,.77)
    root["mesh_faces"]=sum(len(o.data.polygons) for o in root.children if o.type=="MESH")
    return root


def preview():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene
    scene.render.engine="BLENDER_EEVEE"
    scene.render.resolution_x=720;scene.render.resolution_y=800
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG"
    scene.render.film_transparent=False
    scene.world.color=(.18,.18,.18)
    scene.view_settings.view_transform="AgX"
    a=create_bottle("bottle_preview_back")
    a.location.x=-.042
    a.rotation_euler.z=-.16
    b=create_bottle("bottle_preview_front")
    b.location.x=.047
    b.rotation_euler.z=pi+.14
    floor=_material("Bottle_preview_floor",(.14,.18,.20),0,.55)
    bpy.ops.mesh.primitive_plane_add(size=20, location=(0,0,-.012))
    bpy.context.object.data.materials.append(floor)
    def aim(obj,target):
        obj.rotation_euler=(Vector(target)-obj.location).to_track_quat("-Z","Y").to_euler()
    for name,loc,power,size in [("Softbox_left",(-.32,-.28,.42),8,.35),
                                ("Softbox_right",(.28,.04,.30),6.2,.28),
                                ("Rim",(0,.28,.30),5.5,.30)]:
        d=bpy.data.lights.new(name,"AREA");d.energy=power;d.shape="RECTANGLE";d.size=size;d.size_y=.5
        o=bpy.data.objects.new(name,d);scene.collection.objects.link(o);o.location=loc;aim(o,(0,0,.08))
    d=bpy.data.cameras.new("Bottle_preview_camera");cam=bpy.data.objects.new("Bottle_preview_camera",d)
    scene.collection.objects.link(cam);cam.location=(.035,-.46,.265);aim(cam,(0,0,.095))
    cam.data.type="ORTHO";cam.data.ortho_scale=.25;scene.camera=cam
    ASSETS.mkdir(parents=True,exist_ok=True)
    scene.render.filepath=str(ASSETS / "bottle_preview.png")
    bpy.ops.wm.save_as_mainfile(filepath=str(ASSETS / "bottle_preview.blend"))
    bpy.ops.render.render(write_still=True)
    print("BOTTLE_ASSET_QA",a["mesh_faces"],"faces/bottle",scene.render.filepath)


if __name__=="__main__":
    preview()
