group('01 | Original work surface')
import numpy as np
table=null('Table · white joined top')
def illum(m,o,values,name='Illumination'):
 attr=o.data.color_attributes.new(name=name,type='FLOAT_COLOR',domain='POINT')
 values=np.asarray(values)
 if values.ndim==1:values=np.repeat(values[:,None],3,axis=1)
 attr.data.foreach_set('color',np.column_stack([values,np.ones(len(values))]).astype('f').ravel())
 nodes=m.node_tree.nodes;link=m.node_tree.links.new
 vc=nodes.new('ShaderNodeVertexColor');vc.layer_name=name;vc.location=(-370,420)
 link(vc.outputs['Color'],nodes['Principled BSDF'].inputs['Base Color'])
# Estimated low-frequency illumination profile and contact occlusion, all in table coordinates.
def workstation(m,y0,y1):
 nx,ny=241,200
 X,Y=np.meshgrid(np.linspace(-.543,.558,nx),np.linspace(y0,y1,ny))
 x=X.ravel();y=Y.ravel()
 u,v=uv(x,y,0)
 def g(a,b,sx,sy):return np.exp(-.5*(((u-a)/sx)**2+((v-b)/sy)**2))
 tone=np.interp(v,[-200,0,105,170,235,291,320,380,401,427,500,560,589,649,686,739,766,1000],[168,170,183,195,194,198,191,174,165,172,164,169,169,154,159,146,141,142])
 tone+=8*g(553,17,111,52)-5*g(802,340,188,192)-13*g(220,22,114,64)
 tone+=8*g(367,246,86,65)+6*g(460,243,126,163)+6*g(140,310,114,52)
 tone-=8*g(500,419,142,95)+23*g(520,770,167,57)+6*g(552,689,139,72)
 tone-=16*g(578,330,53,13)+13*g(570,345,61,23)+23*g(398,238,26,7)+9*g(391,251,30,20)
 tone-=8*g(525,654,88,30)+5*g(529,575,128,126)+9*g(423,604,7,15)
 tone-=9*g(797,271,76,11)+11*g(798,200,68,45)+6*g(781,209,125,24)
 tone+=2*np.sin(.109*v)+.9*np.cos(.217*v)+.5*np.cos(.89*v)
 tone-=7*g(903,340,58,44)
 f0=.535*np.clip(tone/187.,.38,1.18)**2.46
 tone3=f0[:,None]*[1.018,1.013,1.012]
 V=np.column_stack((x,y,x*0))
 k=np.arange(nx*ny).reshape(ny,nx)[:-1,:-1].ravel()
 F=np.column_stack((k,k+1,k+nx+1,k+nx))
 o=mesh('Laminate panel',V.tolist(),F.tolist(),m,table)
 illum(m,o,tone3)
 box('Bench edge',(.0075,(y1+y0)/2,-.018),(1.101,y1-y0,.034),mback,.0011,table)
mback=mat('Table thickness',(.34,.35,.36),.57)
for i,a in enumerate([(-.733,.1825),(.184,1.1)]):workstation(mat('Laminate '+str(i),(.5,.51,.52),.59),*a)
box('Join',(.0075,.1833,-.001), (1.101,.002,.0015),mat('Seam | putty',(.187,.194,.182),.55),0,table)
box('Studio floor',(0,0,-.78),(6,7,.05),floor)
# Edge of the adjoining workstation, seen only in the upper corners.
hull=mat('Side desk',(.066,.061,.056),.51)
box('Adjacent worktable',(-.771,.448,-.032),(.45,.76,.038),hull,.002)
box('Adjacent worktable',(.762,.497,-.031),(.4,.65,.044),hull,.002)
keycap=mat('PC keys',(.034,.035,.037),.47)
desk=null('Edge of keyboard',(-.622,.315,.006));desk.rotation_euler.z=-.28
box('Keyboard base',(0,0,-.015),(.143,.112,.014),keycap,.005,desk)
for i in range(7):
 for j in range(6):
  box('Key cap',(.063-.016*i,.043-.0165*j,-.006),(.014,.014,.005),iron,.001,desk)
wire('Monitor lead',[(-.78,.591,.001),(-.67,.532,.0),(-.584,.563,.0),(-.546,.559,.0)],.0015,dark,table,False,True)
for k,(x,y) in enumerate([(.428,.308),(.442,.066)]):
 cyl('Cable port',(x,y,.0003),.032,.00055,iron,.00016,table)
 ring('Chrome flange',(x,y,.0013),.0315,.00135,steel,table)
 ring('Port wall',(x,y,.001),.029,.0013,iron,table)
 if k:
  cyl('Port lid',(x,y,.0016),.028,.0007,mat('Port translucent rubber',(.198,.196,.176),.45,.35),.0002,table)
  cyl('Port aperture',(x-.008,y-.009,.0021),.0158,.0003,mat('Port shadow',(.041,.046,.05),.46),0,table)
  ring('Port trim',(x-.008,y-.009,.0022),.015,.00043,iron,table)
  ring('Socket light',(x-.006,y-.01,.0025),.0026,.00032,steel,table)
 else:cyl('Dark inside',(x,y,.001),.0255,.00065,dark,.0002,table)
wire('Power cable',[(.116,.303,.008),(.195,.301,.006),(.27,.319,.007),(.346,.324,.008),(.389,.329,.006),(.404,.319,.006),(.428,.299,.002)],.0038,dark,table,False,True)
for k in range(5):box('Edge marker',(.555,.38+k*.09,.0002),(.004,.04,.0004),mat('Amber',(.52,.36,.08),.6),0)
# Specular glints in small droplets near the tumbler and carafe.
droplet=mat('Water | tabletop',(.55,.545,.542),.064,.26,.0,1.33)
glints=mat('Ceiling | reflected in water',(.83,.85,.85),.039,.08)
prism=glints.node_tree.nodes['Principled BSDF'];prism.inputs['Emission Color'].default_value=(1,1,.96,1);prism.inputs['Emission Strength'].default_value=4.25
for n,(a,b,l,h,ph) in enumerate([(445,266,.009,.0038,.27),(453,267,.0044,.002,-.23),(460,260,.0038,.002,.2),(468,258,.0019,.0012,.3),(350,266,.003,.0021,.19),(429,275,.0014,.0012,.47),(424,282,.002,.001,.4)]):
 p=Vector(pp(a,b,.0007));o=ball('Water on worktop',p,(l,h,.00062),droplet,table,16);o.rotation_euler.z=ph
 wire('Wet highlight',[(p.x-l*.84,p.y-.0035*h/.0038,.0011),(p.x-l*.46,p.y+h*.29,.0015),(p.x+l*.63,p.y+h*.4,.00115)],.00062 if n==0 else .00034,glints,table,False,True)
