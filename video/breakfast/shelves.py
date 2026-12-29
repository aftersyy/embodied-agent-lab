group('12 | Timber and iron bread display')
def timber(name,colors,stretch,base=10):
 m=mat(name,colors[0],.64)
 noise(m,*colors,base,.06,.0004)
 n=m.node_tree.nodes;link=m.node_tree.links.new
 v=n.new('ShaderNodeVectorMath');v.operation='MULTIPLY';v.inputs[1].default_value=stretch;v.location=(-899,-120)
 link(next(i for i in n if i.type=='TEX_COORD').outputs['Object'],v.inputs[0])
 link(v.outputs[0],next(i for i in n if i.type=='TEX_NOISE').inputs[0])
 return m
panel=timber('Bakery | vertical walnut slats',((.114,.064,.037),(.218,.134,.078)),(4,1,.26),10)
post=mat('Frame | dark bronze',(.062,.043,.029),.42,.43)
edge=timber('Bakery | edge profile',((.12,.058,.026),(.27,.136,.058)),(.38,4,6),10)
tint=timber('Bakery | maple boards',((.52,.27,.092),(.88,.481,.21)),(.52,8,4),11)
box('Walnut wall',(0,.665,-.08),(3.4,.027,1.7),panel,.003)
for xx in [-1.0,-.61,-.153,.072,.37,.59,.84]:
 box('Recessed seam',(xx,.651,-.112),(.0018,.0011,1.29),post,.0002)
for x1,x2,z,y in [(-.559,-.117,0,.456),(.2,.682,0,.456),(-.792,-.6,-.12,.455),(-.792,-.6,0,.448)]:
 size=(x2-x1,.651-y,.017)
 box('Bakery | shelf',((x1+x2)/2,(y+.651)/2,z-.0195),size,edge,.003)
 box('Shelf | rail',((x1+x2)/2,y,z-.030),(x2-x1+.002,.014,.011),post,.0012)
 for x in (x1,x2):
  if z==0:
   for w in [y,.625]:box('Iron upright',(x,w,-.083),(.012,.013,1.34),post,.0016)
  box('Support',(x,(y+.65)/2,z-.032),(.011,.652-y,.012),post,.0013)
for x1,x2,y,z in [(-.549,-.369,.462,0),(-.368,-.254,.465,0),(-.252,-.123,.465,0),(.207,.308,.455,0),(.309,.401,.455,0),(.402,.504,.455,0),(.505,.673,.455,0),(-.783,-.605,.459,-.12),(-.783,-.605,.46,0)]:
 size=(x2-x1,.164,.012)
 box('Maple pastry board',((x1+x2)/2,y+.082,z-.006),size,tint,.0058)

for m,add in ((panel,1.31),(edge,.48),(tint,.48)):
 n=m.node_tree.nodes
 m.node_tree.links.new(next(j for j in n if j.type=='VALTORGB').outputs[0],n['Principled BSDF'].inputs['Emission Color'])
 n['Principled BSDF'].inputs['Emission Strength'].default_value=add
