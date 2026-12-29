group('07 | Two slices')
def makebread(i):
 t=null('Slice '+str(i))
 curve=[(-.042,-.063),(.041,-.063),(.048,-.061),(.05,-.058),(.0505,-.03),(.050,.015),(.052,.027),(.055,.032),(.054,.042),(.051,.048),(.044,.054),(.032,.058),(.023,.060),(.01,.061),(.0,.062),(-.014,.061),(-.029,.059),(-.038,.056),(-.044,.052),(-.051,.045),(-.054,.038),(-.054,.029),(-.051,.022),(-.050,.016),(-.051,-.027),(-.051,-.056),(-.049,-.060)]
 def slab(n,x,w,scale,a,be):
  vs=[(x+k*w/2,y*scale,z*scale) for k in (-1,1) for y,z in curve]
  L=len(curve);fs=[tuple(reversed(range(L))),tuple(range(L,L*2))]+[(l,(l+1)%L,L+(l+1)%L,L+l) for l in range(L)]
  return mesh(n,vs,fs,a,t,be=be)
 slab('Golden edges',0,.0159,1,crust,.0021)
 slab('Soft centre',0,.0167,.964,bread,.001)
 return t
for a,c1,c2,fac in [(bread,(.42,.361,.285),(.695,.614,.496),109),(crust,(.062,.023,.011),(.266,.115,.055),54)]:
 n=a.node_tree.nodes
 cr=next(nd for nd in n if nd.type=='VALTORGB').color_ramp
 cr.elements[0].color=(*c1,1);cr.elements[1].color=(*c2,1)
 next(nd for nd in n if nd.type=='TEX_NOISE').inputs['Scale'].default_value=fac
 next(nd for nd in n if nd.type=='BUMP').inputs['Strength'].default_value=.15
b1=makebread(1);b2=makebread(2)
