"""Robot cosmetics in local coordinates. Original metric CAD geometry, axes, drive curves and fingertips are unchanged."""
def wrist_finish():
 group('11 | Wrist fittings and paint')
 def paint(name,col,rough,metal,ambient=.044,spec=.28,grain=False):
  m=mat(name,col,rough,metal)
  b=m.node_tree.nodes['Principled BSDF']
  b.inputs['Specular IOR Level'].default_value=spec
  # Small neutral fill for the diffuse bounce missing from the real-time renderer.
  b.inputs['Emission Color'].default_value=(.945,.96,.974,1)
  b.inputs['Emission Strength'].default_value=ambient
  if grain:noise(m,tuple(c*.79 for c in col),tuple(c*1.21 for c in col),560,.027,.00017)
  return m
 carbon=paint('Fine charcoal enamel',(.022,.023,.025),.62,.18,.068,.24,True)
 wrist=paint('Satin hub coating',(.018,.020,.020),.55,.19,.072,.21,True)
 black=paint('Anodised aluminium links',(.018,.018,.019),.54,.26,.060,.24)
 cable=paint('Flexible cable sheath',(.017,.018,.020),.64,.04,.043)
 trim=paint('Anthracite collar',(.011,.011,.012),.61,.19,.035)
 cool=paint('Light grey moulding',(.235,.24,.24),.62,.06)
 ivory=paint('Ivory boot',(.36,.366,.359),.65,.08)
 pin=paint('Socket steel',(.51,.487,.437),.27,.53,.064,.45)
 mark=paint('Recessed factory lettering',(.21,.212,.211),.61,.07,.085)
 red=paint('Connector seal',(.135,.007,.012),.54,.08,.012)
 for o in list(S.objects):
  if o.name.startswith('Cap screw'):o.data.materials[0]=pin
  if o.type=='MESH' and 'CAD' in o and o.data.materials:
   if '_gripper_' in o.name:o.data.materials[0]=carbon if 'base_link' in o.name else black
   elif o.data.materials[0]==cover:o.data.materials[0]=wrist
 # The recesses are modeled in the supplied CTAG STL. Colour their floors only.
 md=B.objects['left_gripper_base_link / CAD'].data
 ix=len(md.materials);md.materials.append(mark)
 for p in md.polygons:
  c=p.center
  if abs(abs(c.y)-.0223)<.000002 and abs(p.normal.y)>.99 and abs(c.x)<.015 and .078<c.z<.098:p.material_index=ix
 print('Native CTAG inlay faces',sum(p.material_index==ix for p in md.polygons))
 rx=(0,pi/2,0);ry=(pi/2,0,0)
 for side in ('left','right'):
  g=B.objects[side+'_gripper_base_link']
  a=B.objects[side+' / wrist sensor • visual only']
  hub=B.objects.get(side+'_link7')
  if side=='right':a.location=(0,.011,-.017)
  else:a.location=(-.002,.004,-.079);a.rotation_euler.y=.32
  for obj in tuple(a.children):
   if obj.name.startswith('Connector'):obj.location.y-=.008
   if obj.name.startswith('Sensor bezel'):obj.scale=(1.16,1.10,1.07)
  box('Wrist stand',(0,.039,.012),(.042,.038,.025),wrist,.0025,a)
  for sign in (1,-1):
   outline=[(-.0175,.0504),(.0175,.0504),(.0175,.0942),(.0199,.1020),(.0118,.1114),(-.0118,.1114),(-.0199,.1020),(-.0175,.0942)]
   wire('Cover gasket',[(x,sign*.02252,z) for x,z in outline],.000215,trim,g,True)
  if hub:
   ring('Hub reveal',(0,0,.0525),.0231,.00047,trim,hub)
   if side=='right':
    wire('Fine topcoat wear',[(-.014,.010,.05258),(-.009,.007,.05258),(-.005,.003,.05258),(.003,-.002,.05258),(.011,-.009,.05258)],.00026,cool,hub)
  for o in tuple(g.children):
   if o.name.startswith('Sensor retainer'):
    xx=copysign(.027,o.location.x);o.location=(xx,.0219,.09);o.data.materials[0]=pin
    cyl('Recess socket',(xx,.0227,.09),.00132,.00018,trim,0,g,ry,res=6)
  for arm in ('Left','Right'):
   link=B.objects[side+'_gripper_'+arm+'_1_Link']
   inner=B.objects[side+'_gripper_'+arm+'_2_Link']
   cyl('Flush blind insert',(.01758,.01629,0),.00410,.0194,black,.00018,inner,res=18)
   cyl("Fulcrum core",(.01758,.01629,0),.00396,.014,black,.00016,link,res=16)
   for k in (-1,1):
    xx=.01758;yy=.01629
    cyl('Fulcrum shaft',(xx,yy,k*.008),.00386,.0048,pin,.00038,link,res=20)
    cyl('Socket inset',(xx,yy,k*.01045),.0015,.00022,trim,0,link,res=6)
    for u,v in [(0,0),(xx,yy),(.040359,.037365)]:
     ring('Pivot rim',(u,v,k*.01013),.00343,.00041,pin,link)
  for o in tuple(a.children):
   if o.name.startswith('Wrist camera cable'):o.hide_render=True;o.hide_viewport=True
   elif o.name.startswith('Sensor bezel'):o.data.materials[0]=cool
   elif o.name.startswith(('Camera bracket','Wrist camera')):o.data.materials[0]=carbon
   elif o.name.startswith('Wrist sensor lead'):
    o.data.materials[0]=cable
    if side=='left':
     o.hide_render=True;o.hide_viewport=True
   elif o.name.startswith('Connector'):o.data.materials[0]=trim
  box('Rear cover gasket',(0,.055,.0265),(.070,.033,.0012),trim,.00046,a)
  for i in (-1,1):
   cyl('Rear screw well',(i*.012,.060,.02115),.0025,.00085,trim,.00025,a,res=18)
   cyl('Rear screw drive',(i*.012,.060,.0207),.00122,.0002,rub,0,a,res=6)
  for y,r,l,m,n in [(.031,.0064,.009,pin,20),(.036,.007,.004,pin,6),(.0405,.0058,.003,trim,20),(.043,.0056,.003,pin,24),(.045,.0058,.0012,trim,24),(.047,.0056,.003,pin,24),(.049,.0041,.002,red,24)]:
   cyl('Bulkhead connector',(0,y,-.026),r,l,m,.00023,a,ry,res=n)
  for i in range(4):cyl('Cable gland',(.022,.054,.021-i*.0023),.0034-i*.00021,.0014,trim,.00022,a,res=18)
  if side=='left':
   for x,r,l,m,n in [(.032,.0067,.005,pin,6),(.036,.0054,.004,pin,20),(.039,.0059,.002,pin,22),(.044,.0041,.008,trim,20),(.102,.0045,.011,ivory,16)]:
    cyl('Gripper barrel plug',(x,0,.074),r,l,m,.0004,g,rx,res=n)
   wire('Light lead',[(.046,0,.074),(.072,0,.074),(.102,0,.074)],.0029,ivory,g,False,True)
   wire('Return lead',[(.104,0,.074),(.111,.004,.072),(.095,.017,.054),(.058,.035,-.003),(.008,.054,-.077),(-.009,.048,-.102)],.0028,cable,g,False,True)
   wire('Wrist lead | tied',[(.02,.04,-.066),(.054,.038,-.061),(.055,.018,-.083),(.037,-.014,-.095),(.007,-.026,-.093),(-.012,-.026,-.063)],.00225,cable,g,False,True)
  else:
   wire('Gripper lead',[(-.0315,0,.074),(-.042,0,.074),(-.055,.012,.060),(-.055,.035,.036),(-.056,.072,.014)],.0025,ivory,g,False,True)
   cyl('Gripper plug',(-.037,0,.074),.0058,.012,pin,.00036,g,rx,res=8)
   wire('Light lead',[(-.031,.057,.034),(-.047,.059,.034),(-.059,.062,.029)],.0026,ivory,a,False,True)
   cyl('Plug end',(-.057,.062,.03),.0045,.010,ivory,.0006,a,(0,1.2,0),res=16)
   wire('Return lead',[(-.059,.062,.029),(-.063,.064,.026),(-.048,.073,.002),(-.011,.067,-.021),(0,.048,-.026)],.0031,cable,a,False,True)
wrist_finish()
