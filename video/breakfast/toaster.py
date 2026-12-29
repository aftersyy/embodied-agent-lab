# Stainless two-slot toaster. Distances are in the unscaled worktop frame.
# The shell follows a rolled cross section. A procedural brushed reflection field
# models the broad ceiling strip and two narrower highlights on its curved apron.
group('02 | Toaster')
toast=null('Toaster · two slots',(.101,.210,0))
def _build_toaster():
 import numpy as np
 # fixed profile tone mapping for the scene's AgX view transform
 codes=np.array([0,1,2,3,5,10,16,24,35,49,66,88,114,140,165,186,202,217,228,238,246,253,255])
 values=.003*1.51**np.arange(len(codes))
 def metal(n,level,rough=.27,metallic=.61):
  a=mat('Toaster | '+n,(.005,.005,.0052),rough,metallic)
  nt=a.node_tree;b=nt.nodes['Principled BSDF']
  b.inputs['Specular IOR Level'].default_value=.042
  b.inputs['Emission Strength'].default_value=1.
  if level is None:
   at=nt.nodes.new('ShaderNodeAttribute');at.attribute_name='Rolled finish';at.location=(-260,-30)
   nt.links.new(at.outputs['Color'],b.inputs['Emission Color'])
  else:
   q=float(np.interp(level,codes,values))
   b.inputs['Emission Color'].default_value=(q*.993,q,q*1.022,1)
  return a
 finishMat=metal('rolled stainless steel',None,.33,.42)
 flat=metal('side panel',84)
 inset=metal('charcoal coating',27,.52,.06)
 deep=metal('slot shadow',19,.55,.07)
 outer=metal('bright chrome',145,.19,.6)
 wiremat=metal('nichrome',77,.25,.44)
 low=metal('dial track',44)
 black=metal('matte polymer',20,.48,.13)
 edge=metal('machined trim',109)
 def surface(n,xyz,level,close=False,sidecaps=False):
  ny,nx=xyz.shape[:2];vs=xyz.reshape(-1,3).copy();vs[:,0]-=.101;vs[:,1]-=.210
  rows=ny if close else ny-1
  faces=[(j*nx+i,j*nx+i+1,((j+1)%ny)*nx+i+1,((j+1)%ny)*nx+i) for j in range(rows) for i in range(nx-1)]
  if sidecaps:faces.extend([tuple(k*nx for k in range(ny)),tuple(k*nx+nx-1 for k in reversed(range(ny)))])
  obj=mesh(n,vs.tolist(),faces,finishMat,toast,smooth=True)
  if sidecaps:
   obj.data.materials.append(flat)
   for p in obj.data.polygons[-2:]:p.use_smooth=False;p.material_index=1
  ca=obj.data.color_attributes.new(name='Rolled finish',type='FLOAT_COLOR',domain='POINT')
  c=np.interp(level.reshape(-1),codes,values)
  cc=np.stack((c*.99,c,c*1.015,np.ones_like(c)),axis=-1).astype('f')
  ca.data.foreach_set('color',cc.ravel())
  return obj
 def smoothstep(t):
  t=np.clip(t,0,1);return t*t*(3-2*t)
 def bell(q,w):return np.exp(-.5*(q/w)**2)
 def sheet(t,y,z):
  # very mild taper, softened vertical edges
  x=.1025+.006*(y-.083)+(.0731+.00835*smoothstep(z/.130))*t-.0116*np.clip((.13-z)/.124,0,1)
  # outer corners ease into the rear and lower rims
  x-=t*(.0045*smoothstep((y-.33)/.010)+.002*smoothstep((.014-z)/.009))
  y1=y+.004*t*.26-.0011*smoothstep((.022-z)/.018)
  return np.stack((x,y1,z),axis=-1)
 def brushed(t,y,z):
  # coordinate along the rolled front profile, stable in object space
  arc=(.117-y)*780+(.160-z)*733
  s=arc
  light=92+12*(.17-y)*8-5*t
  light+=6*bell(y-.126,.023)
  light+=157*bell(y-.3239,.00145)
  light+=40*bell(y-.321,.0055)*bell(t+.93,.31)
  light-=55*bell(y-.336,.002)
  light-=25*bell(y-.223,.048)*bell(t+.83,.31)
  light+=8*bell(y-.221,.059)*bell(t-.86,.36)
  light+=13*bell(y-.324,.015)
  top=light
  big=-5.8+8.4*(t-.28)**2
  sm=2.25+4.0*(t-.46)**2
  apron=69+4*t**2-22*smoothstep((s-27)/10)+6*bell(s-36,2)+5*bell(s-44,2)
  apron+=16*bell(s-26,2.2)+18*bell(s-37,.6)+10*bell(s-43,.8)
  apron+=188*bell(s-27.68,.676)
  light=top*(1-smoothstep((s-11)/7))+apron*smoothstep((s-11)/7)
  light+=(237-light)*smoothstep((s-big+1.35)/2.5)*(1-smoothstep((s-7.4)/7.0))
  light+=14*bell(s-big-.67,.57)
  light-=68*bell(s-sm,.88)
  light-=8*bell(s-9,2.4)
  light+=13*bell(s-10.5,1.56)*bell(t+.18,.85)
  # Front wall reflects a darker table band and a diffused shadow near the lever.
  face=115+9*t+8*(.080-z)*12-26*bell(t+.077,.18)*bell(z-.082,.040)
  face-=11*bell(z-.114,.008)+8*bell(t+.76,.14)*bell(z-.05,.02)
  light=light+(face-light)*smoothstep((.126-z)/.004)
  light+=6*np.sin(66*t+180*z)*bell(z-.046,.021)*bell(t+.75,.12)
  light-=7*bell(np.sqrt((t+.710)**2+((z-.084)*9)**2)-.284,.024)*bell(t+.710,.36)*(z<.121)
  light-=12*bell(t+.712,.055)*bell(z-.083,.011)
  light+=10*bell(t+.653,.044)*bell(z-.066,.019)
  light-=11*bell(t+.288,.063)*bell(z-.104,.021)
  light+=4*np.sin(6*t+4*z)*(z<.122)
  # softly turning side cheeks
  light+=35*bell(np.abs(t)-.953,.010)*(1-smoothstep((.128-z)/.055))
  light-=41*bell(np.abs(t)-.998,.021)
  return np.clip(light,16,254)
 front=.083;back=.340;top=.160
 # A continuous full-depth shell, with the areas beneath each slot cut down
 # to the internal base rather than a decal on a solid lid.
 samples=[]
 def line(ya,za,yb,zb,k):
  samples.extend((ya+(yb-ya)*t/k,za+(zb-za)*t/k) for t in range(k))
 line(front,.006,front,.126,80)
 for i in range(120):
  a=i*pi/240;samples.append((.117-.034*cos(a),.126+.034*sin(a)))
 line(.117,top,.334,top,245)
 for i in range(22):
  a=i*pi/44;samples.append((.334+.006*sin(a),.154+.006*cos(a)))
 line(back,.154,back,.006,5);line(back,.006,front,.006,4)
 y,z=np.array(samples).T
 t=np.linspace(-1,1,101);t=np.sort(np.r_[t,-.991,.991,-.972,.972,-.95,.95])
 y,t=np.meshgrid(y,t,indexing='ij');z=np.broadcast_to(z[:,None],y.shape)
 # Recess the top centre. The dim lower liner extends below both slots.
 depth=.091*smoothstep((.702-np.abs(t))/.028)*smoothstep((y-.131)/.003)*smoothstep((.319-y)/.003)*(z>.159)
 u=smoothstep((np.abs(t)-.94)/.06)
 yedge=y+.0022*u*(1-smoothstep((y-.085)/.032));zedge=z-.00145*u*smoothstep((z-.128)/.032)-depth
 xyz=sheet(t,yedge,zedge)
 shell=surface('Rolled stainless housing',xyz,brushed(t,y,z)*(1-smoothstep(depth/.02)*.86),True,True)
 # Local helpers accept worktop coordinates before moving into the toaster hierarchy.
 def loc(x,y,z):return x-.101,y-.210,z
 def bx(n,p,sz,a,be=.0005):
  return box(n,loc(*p),sz,a,be,toast)
 def cy(n,p,r,h,a,be=.0005):
  return cyl(n,loc(*p),r,h,a,be,toast,(pi/2,0,0))
 def ln(n,pts,r,a,loop=False):
  return wire(n,[loc(*p) for p in pts],r,a,toast,loop)
 # rounded lip, brushed rim, real wells and narrow roll-over edges
 def ringmesh(n,x,y,sections):
  rings=[];levels=[]
  for w,h,r,z,tone in sections:
   outline=rr(x,y,z,w,h,r)
   coords=[];val=[]
   for (x1,y1,z1),(x2,y2,z2) in zip(outline,outline[1:]+outline[:1]):
    # fixed segment counts preserve topology along the rolled section
    steps=(40 if abs(y2-y1)>.012 else 24 if abs(x2-x1)>.012 else 1)
    for j in range(steps):
     a=x1+(x2-x1)*j/steps;b=y1+(y2-y1)*j/steps
     coords.append((a+.0020+.002*(b-.21),b+.012*(a-.101),z))
     t=(a-x)/(w/2);v=(b-y)/(h/2)
     # Dark gasket under the lip. Increment the far-rim reflection at the grazing angle.
     shine=tone*(.78+.23*(1-t**2)+.18*abs(v)**5)+28*math.exp(-((v+.98)*10)**2)*max(0,1-abs(t)**3)
     if n.startswith('Turned'):
      shine*=1.08
      if tone==201:shine*=.81
     if n.startswith('Black') and v>.75: shine*=1.16
     val.append(shine)
   rings.append(coords);levels.append(val)
  surface(n,np.array(rings),np.array(levels))
 ringmesh('Black gasket around removable insert',.101,.223,[
   (.126,.202,.014,.1596,70),(.124,.2,.014,.1614,125),(.122,.198,.014,.1607,22),
   (.115,.191,.011,.1605,23),(.108,.178,.008,.1605,21),(.107,.177,.007,.148,23)])
 ringmesh('Turned top bezel',.101,.224,[
   (.114,.179,.011,.159,20),(.114,.18,.010,.164,46),(.112,.179,.009,.166,201),
   (.109,.178,.008,.167,82),(.106,.176,.008,.167,66),(.103,.174,.007,.1665,54)])
 bx('Centre channel',(.103,.224,.1639),(.014,.175,.0043),wiremat,.001)
 for sign in (-1,1):
  x=.101+.0258*sign
  ringmesh('Radiused slot collar',x,.224,[
    (.052,.174,.007,.16642,74),(.044,.167,.006,.1665,68),
    (.0426,.166,.006,.1667,170),(.041,.165,.005,.1655,54),
    (.0404,.167,.005,.160,35),(.0404,.167,.005,.073,32)])
  x+=.002
  bx('Charcoal well',(x,.223,.077),(.044,.18,.004),deep)
  bx('Lift bed',(x,.223,.122),(.038,.164,.002),inset)
  for side in (-1,1):
   xx=x+side*.0142
   ln('Guide rod',[(xx,.14,.156),(xx,.301,.156)],.00047,wiremat)
   for j in range(6):
    y=.147+j*.0275
    ln('Heat cage',[(xx+side*.004,y,.16),(xx,y,.156),(xx,y,.151)],.00071,wiremat)
  ln('Tray claw',[(x-.017,.291,.161),(x-.010,.291,.161),(x-.006,.288,.161),(x+.006,.288,.161),(x+.011,.291,.161),(x+.018,.291,.161)],.00055,edge)
  bx('Slot mechanism',(x,.28,.162),(.016,.0018,.0018),edge)
  for side in (-1,1):
   bx('Stopper',(x+side*.011,.262,.157),(.009,.003,.005),low)
   bx('Retractor',(x+side*.011,.257,.154),(.009,.003,.005),black)
 # three push switches with fine faceplate index marks
 for j in range(3):
  z=.0175+.018*j
  cy('Button bezel',(.051+.002*j,.0815,z),.008,.0023,low)
  cy('Button core',(.051+.002*j,.0806,z),.0054,.0030,edge)
  for k in range((3,4,2)[j]):
   bx('Button marking',(.038+.002*j-.0039*k,.081,z),(.0022,.001,.0016),low,.00025)
 bx('Slider track',(.0985,.082,.079),(.0085,.002,.083),inset,.001)
 for x in (.0936,.1033):bx('Track border',(x,.081,.080),(.0012,.0015,.084),outer)
 for v in (.038,.12):cy('Track end',(.0985,.082,v),.004,.002,black)
 bx('Lever surround',(.099,.079,.107),(.041,.009,.019),low,.002)
 bx('Lever surround tab',(.076,.082,.109),(.003,.002,.007),wiremat)
 bx('Lever surround tab',(.076,.082,.12),(.004,.002,.003),inset)
 bx('Lever surround chrome',(.099,.070,.109),(.037,.012,.010),outer,.003)
 bx('Lever surround collar',(.099,.066,.110),(.034,.012,.011),black,.002)
 for s in (-1,1):
  bx('Lever surround rail',(.099+s*.0179,.064,.107),(.0020,.018,.014),outer,.001)
 bx('Lift lever',(.099,.059,.107),(.034,.026,.012),black,.0018)
 bx('Lift lever top',(.099,.059,.113),(.031,.020,.0012),inset)
 cy('Timer seat',(.093,.081,.022),.016,.003,low)
 cy('Timer',(.093,.074,.022),.014,.014,edge)
 cy('Timer face',(.093,.067,.022),.0129,.003,low)
 for k in range(-11,12):
  a=.105*k
  v=127+52*cos(4*a+.6)
  tone=outer if v>143 else edge if v>108 else wiremat
  box('Dial collar facet',loc(.093+.01388*sin(a),.074,.022+.01388*cos(a)),(.0015,.014,.00038),tone,.00008,toast,(0,a,0))
 bx('Timer centre indicator',(.093,.073,.036),(.0045,.014,.002),inset)
 for k in range(-5,6,2):
  a=k*.345
  box('Dial graduation',loc(.093+.0195*sin(a),.0816,.022+.0195*cos(a)),(.00063,.001,.002),low,.0001,toast,(0,a,0))
 for i in range(10):
  bx('Control legend',(.125+i*.003,.082,.022),(.002,.001,.0014),wiremat,.00022)
 bx('Dark lower trim',(.091,.207,.003),(.126,.252,.006),low,.0028)
 for x in (.038,.151):
  for y in (.10,.31):cyl('Feet',loc(x,y,.002),.008,.004,black,.001,toast)
_build_toaster()
