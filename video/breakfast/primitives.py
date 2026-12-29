def group(n):
 global coll
 coll=B.collections.new(n);S.collection.children.link(coll);return coll
def to(o):
 for g in list(o.users_collection):g.objects.unlink(o)
 coll.objects.link(o)
 return o
def mat(n,c,r=.4,m=0,tr=0,ior=1.45):
 a=B.materials.new(n);a.use_nodes=True; a.diffuse_color=(*c,1)
 b=a.node_tree.nodes['Principled BSDF']
 for k,v in [('Base Color',(*c,1)),('Roughness',r),('Metallic',m),('Transmission Weight',tr),('IOR',ior)]:b.inputs[k].default_value=v
 return a
def noise(a,col1,col2,sc,strength=.14,dist=.0006):
 n=a.node_tree.nodes;lk=a.node_tree.links.new
 b=n['Principled BSDF'];t=n.new('ShaderNodeTexNoise');t.location=(-630,30);tc=n.new('ShaderNodeTexCoord');tc.location=(-850,20)
 t.inputs['Scale'].default_value=sc;t.inputs['Detail'].default_value=3;t.inputs['Roughness'].default_value=.66;lk(tc.outputs['Object'],t.inputs[0])
 cr=n.new('ShaderNodeValToRGB');cr.location=(-390,120)
 for h,x,c in zip(cr.color_ramp.elements,[.26,.71],[col1,col2]):h.position=x;h.color=(*c,1)
 lk(t.outputs['Fac'],cr.inputs[0]);lk(cr.outputs[0],b.inputs['Base Color'])
 bb=n.new('ShaderNodeBump');bb.location=(-310,-210);bb.inputs['Strength'].default_value=strength;bb.inputs['Distance'].default_value=dist
 lk(t.outputs['Fac'],bb.inputs['Height']);lk(bb.outputs['Normal'],b.inputs['Normal'])
def finish(o,n,a=None,p=None,par=None,be=0,rot=None,smooth=False):
 to(o);o.name=n
 if a:o.data.materials.append(a)
 if par:o.parent=par
 if p is not None:o.location=p
 if rot is not None:o.rotation_euler=rot
 if smooth:
  for q in o.data.polygons:q.use_smooth=True
 if be:
  md=o.modifiers.new('Soft edge','BEVEL');md.width=be;md.segments=4;md.harden_normals=True;md.limit_method='ANGLE'
  w=o.modifiers.new('Weighted highlights','WEIGHTED_NORMAL');w.keep_sharp=True
 return o
def null(n,p=(0,0,0),par=None):
 o=B.objects.new(n,None);coll.objects.link(o);o.empty_display_type='PLAIN_AXES';o.empty_display_size=.038
 if par:o.parent=par
 o.location=p;return o
def box(n,p,s,a,be=.001,par=None,rot=None):
 bpy.ops.mesh.primitive_cube_add(size=1)
 o=C.object;o.data.transform(Matrix.Diagonal(Vector((*s,1))))
 return finish(o,n,a,p,par,be,rot)
def cyl(n,p,r,h,a,be=.0005,par=None,rot=None,res=48):
 bpy.ops.mesh.primitive_cylinder_add(vertices=res,radius=r,depth=h)
 return finish(C.object,n,a,p,par,be,rot,True)
def ball(n,p,scale,a,par=None,res=24):
 bpy.ops.mesh.primitive_uv_sphere_add(segments=res,ring_count=16,radius=1)
 o=finish(C.object,n,a,p,par,0,None,True);o.scale=scale;return o
def wire(n,pts,r,a,par=None,loop=False,bez=False):
 d=B.curves.new(n,'CURVE');d.dimensions='3D';d.bevel_depth=r;d.bevel_resolution=3;d.resolution_u=10;d.use_fill_caps=True
 s=d.splines.new('BEZIER' if bez else 'POLY')
 l=s.bezier_points if bez else s.points;l.add(len(pts)-1)
 for q,v in zip(l,pts):
  q.co=v if bez else (*v,1)
  if bez:q.handle_left_type=q.handle_right_type='AUTO'
 s.use_cyclic_u=loop
 o=B.objects.new(n,d);coll.objects.link(o);o.data.materials.append(a)
 if par:o.parent=par
 return o
def ring(n,p,r,w,a,par=None):
 return wire(n,[(p[0]+r*cos(t*pi/45),p[1]+r*sin(t*pi/45),p[2]) for t in range(90)],w,a,par,True)
def mesh(n,vs,fs,a,par=None,p=None,be=0,smooth=False):
 me=B.meshes.new(n);me.from_pydata(vs,[],fs);me.update()
 o=B.objects.new(n,me);return finish(o,n,a,p,par,be=be,smooth=smooth)
def lathe(n,rings,a,par=None,p=None,nv=96):
 vs=[(r*cos(t*tau/nv),r*sin(t*tau/nv),z) for r,z in rings for t in range(nv)]
 fs=[(j*nv+k,j*nv+(k+1)%nv,(j+1)*nv+(k+1)%nv,(j+1)*nv+k) for j in range(len(rings)-1) for k in range(nv)]
 return mesh(n,vs,fs,a,par,p,smooth=True)
def rr(x,y,z,w,h,r):
 return [(x+i*(w/2-r)+r*cos(t),y+j*(h/2-r)+r*sin(t),z) for u,(i,j) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]) for t in [(u+k/8)*pi/2 for k in range(9)]]
