group('12 | Contact inspection')
witness=cam('03 · Contact | opposing view',(-.145,.224,.190),(-.105,.0,.136))
witness.data.lens=49
witness.parent=jug
witness.data.clip_start=.003
S.camera=hero
# Secondary camera looks into the throat, from behind the handle. It follows the carafe's orientation.
witness.location=(-.161,.24,.175)
witness.rotation_euler=(Vector((-.116,.004,.133))-witness.location).to_track_quat('-Z','Y').to_euler()
witness.data.lens=45
S.render.image_settings.compression=6
S['Grip']='Source frame 524 to 784 | rigid hold on 12.6 mm grip | motion estimated from single-camera footage'
for i,n in [(462,'Entry | near finger'),(519,'Close'),(524,'Contact'),(544,'Lift off'),(784,'Last hold'),(787,'Release'),(817,'Withdrawal')]:S.timeline_markers.new(n,frame=i+1)
for k,fac,wide in [('Long softbox left',1.24,1.4),('Ceiling reflection',1.08,1.0),('Front fill',.85,1.05),('Right strip',.82,1.34)]:
 d=B.objects[k].data;d.energy*=fac;d.size*=wide
# The cap on the reference has a low curved lip, a recessed right end and a narrow paddle.
for obj in jug.children:
 if obj.name=='Lid control':obj.scale=(1.11,1.34,1.16);obj.location.z+=.0008
 if obj.name in ['Blue release','Release groove']:obj.location.z+=.0016
 if obj.name=='Pour spout':obj.scale=(1.,1.28,.8)
for matx in [cupwhite,edgewhite]:
 bs=matx.node_tree.nodes['Principled BSDF']
 bs.inputs['Coat Weight'].default_value=.4
 bs.inputs['Coat Roughness'].default_value=.15
bs=cupwhite.node_tree.nodes['Principled BSDF'];bs.inputs['Base Color'].default_value=(.54,.566,.59,1)
for j in (-1,1):
 wire('Lid | slider channel',[(-.053,j*.014+.018,.205),(-.017,j*.014+.018,.205),(.031,j*.014+.018,.205)],.00032,edgewhite,jug)
wire('Lip | raised return',[(.031,.005,.193),(.049,.006,.194),(.053,.008,.197),(.054,.033,.197),(.05,.037,.195),(.032,.038,.193)],.00124,edgewhite,jug,False,True)
# Very fine tooling marks, moisture and worn laminate on the working surface.
coll=B.collections['01 | Original work surface']
scar=mat('Fine surface abrasion',(.227,.221,.218),.58)
glint=mat('Counter moisture',(.55,.567,.55),.11,.16)
def tabletop(n,pts,w,m):
 o=wire(n,[pp(x,y,.00032) for x,y in pts],w,m,table,False,True);o.visible_shadow=False
 return o
tabletop('Hairline',[(144,375),(145,367),(170,363),(183,349),(181,341),(190,338),(192,324)],.00023,scar)
tabletop('Hairline',[(186,344),(192,347),(196,343),(193,338),(185,340)],.00018,scar)
rng=random.Random(497)
for i in range(36):
 x,y=rng.choice([(313,266),(436,288),(172,343),(373,216),(613,612),(394,559),(183,269),(738,365)])
 x+=rng.gauss(0,16);y+=rng.gauss(0,12);w=rng.uniform(.5,4.4);h=w*rng.uniform(.45,1.07)
 if i%4:
  o=tabletop('Moisture edge',[(x+cos(a/5)*w,y+sin(a/5)*h) for a in range(1,28,3)],.00012,scar)
  tabletop('Moisture glimmer',[(x-w,y),(x-w*.77,y-h*.62),(x,y-h)],.00022,glint)
 else:tabletop('Fine wear',[(x-3*w,y),(x-w,y+h),(x,y+h*.8)],.00021,scar)
# Gentle low-frequency changes across the top, including the trailing shadow of the raised carafe.
for i in range(2):
 m=B.materials['Laminate '+str(i)];b=m.node_tree.nodes['Principled BSDF'];n=m.node_tree.nodes;lk=m.node_tree.links.new
 c=n.new('ShaderNodeTexCoord');ns=n.new('ShaderNodeTexNoise');ns.inputs['Scale'].default_value=9.1;ns.inputs['Detail'].default_value=5.
 lk(c.outputs['Object'],ns.inputs[0]);mix=n.new('ShaderNodeMixRGB');mix.blend_type='MULTIPLY';mix.inputs[0].default_value=.14
 lk(b.inputs['Base Color'].links[0].from_socket,mix.inputs[1]);lk(ns.outputs[0],mix.inputs[2])
 hi=n.new('ShaderNodeVectorMath');hi.operation='SCALE';hi.inputs['Scale'].default_value=1.075;lk(mix.outputs[0],hi.inputs[0]);lk(hi.outputs[0],b.inputs['Base Color'])
 b.inputs['Roughness'].default_value=.48
