"""GINO and CTAG. Import unchanged metric STL and build local axis hierarchy straight from URDF."""
import xml.etree.ElementTree as ET,json,numpy as np
EXTRACT=False
left,right='left','right'
data=json.loads((root/'fit.json').read_text())
rob=Path(os.environ.get('ROB',root/'robot'))
group('08 | Table reference frame')
kroot=null('Table scale | estimated from video')
kroot.scale=(data['scale'],)*3
for o in list(S.objects):
 if o==kroot or o.parent:continue
 o.parent=kroot
 if o.type=='LIGHT':o.data.energy*=data['scale']**2
S['Source']='Breakfast RGB 30 fps. Frame 1 corresponds to original frame index 0.'
S['Motion']='Estimated 14 joints from video and URDF IK. No measured breakfast proprioception.'
S['Files']='gino_v1_1.urdf + ctag2f90d_gripper.urdf'
S['Scale_note']='Scale is applied to the complete kitchen and camera. All arm and gripper STL geometry in metres unchanged.'
def v3(el,k):
 return tuple(float(x) for x in el.get(k,'0 0 0').split()) if el is not None else (0.,0.,0.)
def set_origin(o,el):
 o.location=v3(el,'xyz');o.rotation_mode='XYZ';o.rotation_euler=v3(el,'rpy')
def importcad(path,n,par,matl):
 if path not in cached:
  bpy.ops.wm.stl_import(filepath=str(path))
  o=C.object
  o.data.name=path.name;cached[path]=o.data
  o.data.materials.append(matl)
 else:
  o=B.objects.new(n,cached[path]);coll.objects.link(o)
 to(o);o.name=n;o.parent=par;o['CAD']=path.parent.name+'/'+path.name
 return o
cached={}
def animate(j_parent,n,arr):
 x=null(n,par=j_parent);x.rotation_mode='XYZ'
 if os.environ.get('ONE'):
  x.rotation_euler.z=arr[int(os.environ['ONE'])]
 else:
  a=B.actions.new(n+' / RGB estimate')
  x.animation_data_create();x.animation_data.action=a
  curve=a.fcurve_ensure_for_datablock(x,'rotation_euler',index=2)
  curve.keyframe_points.add(len(arr))
  curve.keyframe_points.foreach_set('co',np.column_stack((np.arange(1,len(arr)+1),arr)).astype('f').ravel())
  # Linear interpolation between the 30 Hz samples
  curve.keyframe_points.foreach_set('interpolation',np.ones(len(arr),dtype=np.int32))
  curve.update()
 return x
def robot_side(side,base):
 group('09 | GINO '+side+' • 7 joints')
 q=np.array(data[side]['q']);gd=np.array(data[side]['drive'])
 for file,grip in [('gino_v1_1.urdf',False),('ctag2f90d_gripper.urdf',True)]:
  tree=ET.parse(rob/file).getroot()
  pref=side+'_gripper_' if grip else ''
  joints={j.get('name'):j for j in tree.findall('joint')}
  links={z.get('name'):z for z in tree.findall('link')}
  if grip:
   states={'base':states[side+'_end_effector_link']};jn=list(joints)
  else:
   states={'bodyj4_Link':base}
   jn=['arm'+side+'_base_joint',side+'_shoulder_joint']+[side+'_joint'+str(i) for i in range(1,8)]+[side+'_end_effector_joint']
  for name in jn:
   j=joints[name];parent=j.find('parent').get('link');child=j.find('child').get('link')
   mount=null(pref+name+' | origin',par=states[parent]);set_origin(mount,j.find('origin'));mount['URDF']=file;mount['joint']=name
   if j.get('type') in ('revolute','continuous'):
    a=v3(j.find('axis'),'xyz');assert a[:2]==(0,0) and abs(a[2])==1
    if grip:
     mimic=j.find('mimic')
     if mimic is not None:
      assert mimic.get('joint')=='Left_1_Joint'
      val=gd*float(mimic.get('multiplier',1))+float(mimic.get('offset',0))
     else:val=gd
    else:
     val=q[:,int(name[-1])-1]
     limits=j.find('limit')
     assert val.min()>=float(limits.get('lower'))-1e-7 and val.max()<=float(limits.get('upper'))+1e-7
    link=animate(mount,pref+child,val*a[2])
    link['axis_z']=a[2];link['joint_name']=name
   else:link=null(pref+child,par=mount)
   states[child]=link
   for v in links[child].findall('visual'):
    meshdata=v.find('geometry/mesh')
    if meshdata is None:continue
    filename=meshdata.get('filename')
    path=rob/('meshes/'+filename.split('/')[-1] if grip else filename)
    matl=poly if (not grip and (child.endswith(('link2','link4','link5')) or child.startswith('arm'))) else cover
    o=importcad(path,pref+child+' / CAD',link,matl)
    set_origin(o,v.find('origin'))
   if not grip and child.endswith('_link7'):
    for k in range(4):
     an=k*pi/2+.66
     cyl('Wrist cover fastener',(.027*cos(an),.027*sin(an),.0525),.0027,.00065,iron,.00015,link,res=24)
     cyl('Wrist cover socket',(.027*cos(an),.027*sin(an),.05287),.0014,.00012,rub,0,link,res=6)
   if grip and child.endswith(('1_Link','2_Link')):
    for d in ([(0,0),(.040359,.037365)] if child.endswith('1_Link') else [(.040359,.037365)]):
     for k in [-1,1]:
      cyl('Cap screw',(d[0],d[1],k*.0096),.0033,.0012,brass,.00028,link,res=20)
      cyl('Hex socket',(d[0],d[1],k*.01032),.00142,.0002,iron,0,link,res=6)
  if grip:
   # Wrist sensor and lead are separate appearance details, outside the URDF kinematic chain.
   g=states['base_link']
   a=null(side+' / wrist sensor • visual only',par=g)
   if side=='left':a.location=(.012,0,-.047);a.scale=(.86,.89,.96)
   else:a.location=(0,0,-.006)
   box('Camera bracket',(0,.043,.017),(.048,.036,.023),cover,.004,a)
   box('Wrist camera',(0,.055,.034),(.071,.034,.025),cover,.005,a)
   box('Sensor bezel',(.004,.056,.049),(.081,.035,.012),poly,.005,a)
   for xo in (-.023,.0,.024):cyl('Lens',(xo,.056,.056),.008,.003,rub,.0008,a)
   wire('Wrist camera cable',[(-.031,.057,.034),(-.079,.067,.035),(-.041,.044,-.019),(0,.037,-.025)],.0024,cover,a,False,True)
   wire('Wrist sensor lead',[(.021,.053,.034),(.028,.056,-.006),(.063,.024,-.047),(.066,-.002,-.041),(.032,-.01,.0)],.0018,cover,a,False,True)
   cyl('Connector',(0,.038,-.026),.006,.014,steel,.0009,a,(pi/2,0,0))
   for i in [-1,1]:cyl('Sensor retainer',(i*.024,.023,.069),.0025,.0015,steel,.0005,g,(pi/2,0,0))
cover=mat('GINO graphite',(.044,.046,.049),.52,.18)
poly=mat('GINO pearl',(.443,.452,.463),.42,.18)
brass=mat('Pin cap',(.68,.61,.495),.21,.49)
group('09 | GINO • torso datum')
bas=null('bodyj4_Link',data['body']);bas.rotation_euler.z=pi/2
robot_side('right',bas);robot_side('left',bas)
