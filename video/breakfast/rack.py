group('03 | Wire toast rack')
rack=null('Rack',(.329,.192,0))
def build_rack(parent):
 # Fit a tubular frame to the unobstructed arches in the head camera.
 # Depth estimates (mm) are independent of pixel positions in each knot.
 metal=mat('Rack | mirror-polished nickel',(.12,.127,.136),.205,.88)
 graphite=mat('Rack | vinyl sleeves',(.25,.255,.247),.56,.08)
 gbs=graphite.node_tree.nodes['Principled BSDF'];gbs.inputs['Emission Color'].default_value=(.95,.95,.94,1.);gbs.inputs['Emission Strength'].default_value=.195
 br=metal.node_tree.nodes['Principled BSDF']
 tint=metal.node_tree.nodes.new('ShaderNodeAttribute');tint.attribute_name='Glint';tint.location=(-380,110)
 metal.node_tree.links.new(tint.outputs['Fac'],br.inputs['Emission Strength'])
 br.inputs['Emission Color'].default_value=(1.,.987,.958,1.)
 def align(v):return Vector(pp(v[0],v[1],.001*v[2]))-parent.location
 camo=Vector((0,-D*co,D*si))-parent.location
 def rod(name,path,r,grey=.18,shine=.17,facets=16):
  # Knots define a curved centreline. Each cross section is a true circle.
  # A narrow softbox reflection is fitted to each bend (its apparent width changes with curvature).
  vs=[];fs=[];gl=[];nn=len(path)
  for j,(pt,L) in enumerate(path):
   axis=(path[min(j+1,nn-1)][0]-path[max(j-1,0)][0]).normalized()
   eye=(camo-pt).normalized()
   side=axis.cross(eye).normalized();front=side.cross(axis).normalized()
   for k in range(facets):
    a=tau*k/facets;ss=sin(a);cc=cos(a);vs.append(pt+(ss*side+cc*front)*r)
    gl.append(grey*(.56+.44*max(cc,0)**2)+(L+shine)*max(0,cos(a-.08))**9)
    if j:
     i=(j-1)*facets;t=(k+1)%facets
     fs.append((i+k,i+t,i+t+facets,i+k+facets))
  o=mesh(name,vs,fs,metal,parent,smooth=True)
  attr=o.data.attributes.new('Glint','FLOAT','POINT')
  attr.data.foreach_set('value',gl)
  return o
 def straight(name,pa,pb,r,grey=.16,shine=.25):
  rod(name,[(align(pa),0.),(align(pb),0.)],r,grey,shine)
 # Loop tops vary slightly with perspective and the measured bends of the wire.
 left=[(724,213.6,12),(730.7,205.5,27),(738.7,193.2,48),(743.8,185.8,60),(747.4,183.8,67),(751.9,184.9,73),(755.8,191.1,78),(757.5,201.7,79),(757.1,210.2,75),(755.5,220.6,66),(752.4,231,53),(747.1,239.2,41),(740.5,248.2,26),(735,258.7,12)]
 right=[(841,212,12),(850.5,202,27),(864.2,188.8,48),(870.5,182.1,60),(874.9,180,67),(880.3,181.2,73),(886.1,187.3,78),(889.3,197.8,79),(889,206.1,75),(886.6,216.7,66),(881.6,227,53),(874.3,235.1,41),(865.4,244.4,26),(852.7,256.4,12)]
 for index in range(5):
  w=index/4
  knots=[align((a[0]*(1-w)+w*b[0]+bias,a[1]*(1-w)+w*b[1]+.3,a[2])) for a,b,bias in zip(left,right,[1.5,.9,.7,.4,.5,.35,.24,.03,.34,.6,.91,.85,.93,1.1])]
  curve=[]
  for j in range(13):
   p,q=knots[j:j+2];m=(q-knots[j-1])*.5 if j else q-p;n=(knots[j+2]-p)*.5 if j<12 else q-p
   for k in range(12):
    u=k/12.;pnt=p*(2*u**3-3*u*u+1)+m*(u**3-2*u*u+u)+q*(-2*u**3+3*u*u)+n*(u**3-u*u)
    t=j+u;g=10.5*exp(-((t-6.42)/.106)**2)+25.*exp(-((t-7.81)/.161)**2)
    curve.append((pnt,g))
  curve.append((knots[-1],0.))
  rod('Polished divider %d'%(index+1),curve,.00116,.257,.081)
 # Back, front, then the end braces tying them together.
 for i,(a,b,c,d,e,f0) in enumerate([
 ((713,208.6,19),(856,205.4,19),(708.2,214.3,10),(851,211.8,10),(706,221.5,2),(846.5,218.5,2)),
 ((723,256,19),(872.5,253.1,19),(719.5,261.7,10),(867.7,258.9,10),(715.1,266.1,2),(861.5,263.6,2))]):
  straight('Upper rail',a,b,.00136,.137,.59)
  straight('Lower rail',c,d,.00112,.113,.43)
  for k,m,n in [(a,c,e),(b,d,f0)]:
   straight('Bent leg',k,n,.00129,.195,.31)
   p=align(m);q=align(n)
   wire('Short sleeve',[p.lerp(q,.16),q],.00298,graphite,parent)
   ball('End cap',q,(.0031,.0031,.0024),graphite,parent,16)
 for a,b in [((727.5,214.1,11),(736.1,259.4,12)),((838,212,11),(852,256.1,12))]:
  straight('Cross brace',a,b,.00181,.081,4.55)
 # Faint paired contact reflections on the laminate, from the two straight rails.
 contact=mat('Rack | diffuse occlusion',(.007,.007,.007),.67)
 contact.surface_render_method='BLENDED'
 b=contact.node_tree.nodes['Principled BSDF']
 attr=contact.node_tree.nodes.new('ShaderNodeAttribute');attr.attribute_name='Penumbra';attr.location=(-470,100)
 contact.node_tree.links.new(attr.outputs['Fac'],b.inputs['Alpha'])
 def pen(a,b,w,value):
  p=align((*a,.22));q=align((*b,.22));vec=(q-p).normalized();normal=Vector((-vec.y,vec.x,0.));vs=[];fs=[];alph=[]
  for j,(x,m) in enumerate([(p-vec*w*2,0.),(p,.77),(p+vec*w,1.),(q-vec*w,1.),(q,.77),(q+vec*w*2,0.)]):
   for k,(d,l) in enumerate([(-1,0),(-.44,.85),(0,1),(.44,.85),(1,0)]):
    vs.append(x+w*d*normal);alph.append(m*l*value*3.5);u=j*5+k
    if j and k:fs.append((u-6,u-1,u,u-5))
  o=mesh('Rail penumbra',vs,fs,contact,parent)
  o.visible_shadow=False
  o.data.attributes.new('Penumbra','FLOAT','POINT').data.foreach_set('value',alph)
 for a,b,w,alpha in [((710,228),(845,225),.0035,.17),((710,233),(845,230),.0036,.125),((718,275),(859,272.5),.0042,.16),((718,280),(859,277.6),.0043,.136),((707,218),(846,215),.0047,.115),((717,265),(864,262),.0045,.095)]:
  pen(a,b,w,alpha)
build_rack(rack)
