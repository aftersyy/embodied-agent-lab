group('06 | Carafe')
jug=null('Measuring jug',(-.275,.154,0))
jug.rotation_euler[2]=.31
cupwhite=mat('Cool polymer',(.422,.441,.48),.32)
edgewhite=mat('Silvery cap reveal',(.6,.61,.64),.21,.28)
# Tapered carafe with a slightly offset lip and a translucent double wall.
def shift(z):
 f=min(1,max(0,z/.185))
 return Vector((.018-.035*f,-.013+.029*f,0))
def mold(o):
 for v in o.data.vertices:v.co+=shift(v.co.z)
 return o
mold(lathe('Clear vessel',[(.0001,.002),(.044,.002),(.047,.006),(.049,.013),(.054,.159),(.053,.171),(.05,.18),(.049,.178),(.051,.166),(.048,.016),(.045,.007),(.0001,.006)],glass,jug))
amber=mat('Tea through clear wall',(.27,.122,.033),.084,.05,.14,1.333)
an=amber.node_tree.nodes;al=amber.node_tree.links.new
tc=an.new('ShaderNodeTexCoord');sep=an.new('ShaderNodeSeparateXYZ')
al(tc.outputs['Object'],sep.inputs[0])
mx=an.new('ShaderNodeMath');mx.operation='MULTIPLY';mx.inputs[1].default_value=14;al(sep.outputs['Z'],mx.inputs[0])
ramp=an.new('ShaderNodeValToRGB')
cr=ramp.color_ramp;cr.elements[0].color=(.66,.417,.185,1);cr.elements[1].color=(.095,.063,.048,1)
cr.elements.new(.52).color=(.184,.119,.074,1);al(mx.outputs[0],ramp.inputs[0]);al(ramp.outputs[0],an['Principled BSDF'].inputs['Base Color'])
al(ramp.outputs[0],an['Principled BSDF'].inputs['Emission Color']);an['Principled BSDF'].inputs['Emission Strength'].default_value=.44
lathe('Tea volume',[(.0001,.008),(.046,.008),(.047,.012),(.048,.071),(.046,.072),(.0001,.071)],amber,jug)
cyl('White collar',(-.016,.021,.178),.0553,.025,cupwhite,.003,jug)
cyl('Lid',(-.016,.021,.193),.0569,.009,cupwhite,.004,jug)
ring('Rim | kettle',(-.016,.021,.192),.0566,.0007,edgewhite,jug)
box('Lid control',(-.006,.018,.201),(.094,.023,.008),cupwhite,.0037,jug)
box('Blue release',(-.004,.015,.205),(.007,.012,.0011),mat('Blue',(.04,.054,.134),.31),.0004,jug)
box('Release groove',(-.003,.016,.20565),(.0018,.007,.0004),edgewhite,.00014,jug)
wire('Handle',[(-.059,.017,.177),(-.078,.014,.177),(-.086,.011,.166),(-.085,.010,.125),(-.085,.01,.09),(-.083,.008,.088)],.0074,cupwhite,jug,False,True)
box('Pour spout',(.041,.021,.19),(.026,.028,.012),cupwhite,.004,jug)
for j in range(10):
 v=.044+j*.0118
 wire('Volume tick',[Vector((-.021,-.044,v))+shift(v),Vector((-.012+(j%2)*.005,-.047,v))+shift(v)],.00021,glass,jug)
# Fine condensation, seeded so it moves rigidly with the carafe.
rng=random.Random(195)
bead=mat('Drop reflections',(.45,.462,.455),.11,.35)
a=[]
for j in range(120):
 polar=rng.uniform(-pi,0);z=rng.uniform(.071,.156);r=.049+.005*z/.16
 size=rng.uniform(.0002,.00098)
 a.append((Vector((r*cos(polar),r*sin(polar),z))+shift(z),size))
vs=[];fs=[]
for p,siz in a:
 idx=len(vs);vs.extend([p+Vector((x*siz,y*siz,z*siz)) for x,y,z in ((1,0,0),(0,1,0),(-1,0,0),(0,-1,0),(0,0,1.3),(0,0,-1.3))]);fs.extend([(idx+i,idx+(i+1)%4,idx+4) for i in range(4)]+[(idx+(i+1)%4,idx+i,idx+5) for i in range(4)])
mesh('Condensation beads',vs,fs,bead,jug,smooth=True)
# Faint gloss at the upper lip and mould seam.
glaze=mat('Glint on the pitcher',(.51,.544,.59),.135,.26)
glaze.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value=(.95,.966,1,1)
glaze.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value=.66
wire('Moulded cover lip',[(-.016+.0567*cos(a*.10),.021+.0567*sin(a*.10),.1927) for a in range(35,51)],.00045,glaze,jug)
# Edge of water visible where the liquid meets the wall.
a_bs=amber.node_tree.nodes['Principled BSDF']
a_bs.inputs['Coat Weight'].default_value=.62;a_bs.inputs['Coat Roughness'].default_value=.028
