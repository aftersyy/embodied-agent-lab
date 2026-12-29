"""One-piece moulded D grip fitted to the contact patches, in the carafe reference frame."""
import json
lock=json.loads((root/'grasp.json').read_text())
def make_handle():
 h=Vector(lock['handle']);w=lock['width'];a=radians(lock['yaw'])
 old=B.objects.get('Handle')
 if old: B.objects.remove(old,do_unlink=True)
 # Smooth, round-cornered injection moulded handle. The two parallel faces sit flush in the pads.
 rows=[(h.x,h.y,.085,.42),(h.x,h.y,.0865,.72),(h.x,h.y,.089,.94),(h.x,h.y,.091,1),(h.x,h.y,.155,1),(h.x,h.y,.162,1.03)]
 for i in range(1,13):
  th=i*pi/24
  rows.append((h.x+.015*(1-cos(th)),h.y+.002*sin(th),.162+.015*sin(th),1.03+.12*(1-cos(th))))
 rows.extend([(-.072,.014,.177,1.2),(-.063,.016,.177,1.31),(-.055,.017,.177,1.37)])
 vs=[];fs=[];n=36
 for j,(x,y,z,r) in enumerate(rows):
  phi=min(pi/2,max(0,(j-5)*pi/24))
  Q=Matrix.Rotation(phi,3,'Y')@Matrix.Rotation(a*(1-phi/(pi/2)),3,'Z')
  for v in rr(0,0,0,w*r,.018*r,.00355*r):vs.append(Vector((x,y,z))+Q@Vector(v))
  if j:
   for k in range(n):
    p=(j-1)*n+k;q=(j-1)*n+(k+1)%n
    fs.append((p,q,q+n,p+n))
 fs.extend([tuple(reversed(range(n))),tuple(range(len(vs)-n,len(vs)))])
 o=mesh('Handle | moulded parallel faces',vs,fs,cupwhite,jug,smooth=True)
 # A fine tooling seam follows only the exposed face, away from both pad contacts.
 path=[]
 for x,y,z,r in rows[2:-1]:
  path.append((x+.009*sin(a)*r,y-.009*cos(a)*r,z))
 wire('Handle | mould seam',path,.00017,edgewhite,jug,False,True)
 o['handle_width_m']=float(w)*kroot.scale.x
 o['contact_frames_source']='524-784'
make_handle()
jug.animation_data_clear()
jug.rotation_mode='QUATERNION'
for i,(pos,att) in enumerate(zip(lock['pos'],lock['rot'])):
 jug.location=pos
 q0=Matrix(att).to_quaternion();q0.make_compatible(jug.rotation_quaternion);jug.rotation_quaternion=q0
 jug.keyframe_insert(data_path='location',frame=i+1)
 jug.keyframe_insert(data_path='rotation_quaternion',frame=i+1)
S.frame_set(526)
