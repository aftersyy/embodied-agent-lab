group('13 | Bakery bread')
def bake_display():
    """Individual scored batards and boules, in the original camera's table coordinates."""
    from math import sin, cos, pi, exp, sqrt, tanh
    import random as _random
    seed=_random.Random(7468)
    clamp=lambda v: min(1.,max(0.,v))
    shade=mat('Bakery | malt, crumb and flour',(.43,.16,.034),.52,.025)
    bs=shade.node_tree.nodes['Principled BSDF']
    bs.inputs['Specular IOR Level'].default_value=.28
    paint=shade.node_tree.nodes.new('ShaderNodeAttribute')
    paint.attribute_name='Crust';paint.location=(-360,180)
    # Object-space flour grain on a hand-scored, baked surface.
    nn=shade.node_tree.nodes;ln=shade.node_tree.links.new
    dustmask=nn.new('ShaderNodeAttribute');dustmask.attribute_name='Dust';dustmask.location=(-650,-230)
    tc=nn.new('ShaderNodeTexCoord');tc.location=(-1210,-450)
    tex=nn.new('ShaderNodeTexNoise');tex.location=(-1020,-450)
    tex.inputs['Scale'].default_value=289.
    tex.inputs['Detail'].default_value=2.
    tex.inputs['Roughness'].default_value=.63
    ln(tc.outputs['Object'],tex.inputs['Vector'])
    ramp=nn.new('ShaderNodeMapRange');ramp.location=(-780,-460)
    ramp.inputs['From Min'].default_value=.354;ramp.inputs['From Max'].default_value=.621
    ln(tex.outputs['Fac'],ramp.inputs['Value'])
    mul=nn.new('ShaderNodeMath');mul.operation='MULTIPLY';mul.location=(-420,-110)
    ln(dustmask.outputs['Fac'],mul.inputs[0]);ln(ramp.outputs[0],mul.inputs[1])
    mix=nn.new('ShaderNodeMixRGB');mix.location=(-200,110)
    ln(mul.outputs[0],mix.inputs[0]);ln(paint.outputs['Color'],mix.inputs[1])
    mix.inputs[2].default_value=(1.2,1.085,.992,1)
    ln(mix.outputs['Color'],bs.inputs['Base Color']);ln(mix.outputs['Color'],bs.inputs['Emission Color'])
    bs.inputs['Emission Strength'].default_value=.17
    # x, y, shelf z, transverse and longitudinal radii, height, yaw, score, crust shade, flour
    bread_rows=[
        (-.508,.520,0,.025,.057,.047,-.246,'slashes',1.22,.05),
        (-.460,.521,0,.024,.060,.049,-.206,'slashes',.99,.09),
        (-.409,.520,0,.024,.054,.047,-.164,'slashes',1.13,.107),
        (-.343,.524,0,.024,.054,.047,-.100,'slash',.84,.55),
        (-.291,.525,0,.025,.054,.048,.049,'slash',.88,.56),
        (-.192,.521,0,.055,.053,.054,-.075,'cross',.94,.88),
        (.270,.523,0,.041,.061,.057,.09,'leaf',.74,.223),
        (.352,.521,0,.042,.061,.057,.09,'cross',.74,.014),
        (.447,.521,0,.044,.061,.057,.083,'slashes',.79,.06),
        (.558,.521,0,.034,.062,.055,.096,'slash',1.21,.089),
        (.626,.521,0,.033,.059,.049,.064,'slash',1.10,.139),
        (-.701,.531,-.120,.033,.053,.051,-.012,'slash',.67,.39),
        (-.638,.531,-.120,.032,.053,.049,-.005,'slash',.71,.45),
        (-.656,.557,0,.036,.054,.050,-.12,'slash',.8,.45),
        ]
    for idx,(px,py,pz,rx,ry,h,yaw,pat,tone,dust) in enumerate(bread_rows):
        phase=seed.uniform(0,6.28);nu=50;nv=69
        vs=[];fs=[];cs=[];dm=[]
        for j in range(nv+1):
            t=sin((j/nv-.5)*3.128)
            length=(max(.0001,1.-abs(t)**(2.2 if rx<.04 else 2.03)))**(.345 if rx<.04 else .435)
            for k in range(nu):
                a=k*2*pi/nu;x=sin(a)*length;z=cos(a)*length
                jitter=.014*sin(17*x+8*t+phase)+.016*seed.uniform(-1,1)
                if pat=='cross':
                    d=min(abs(x+.14*t+jitter)-(.124-.10*t*t),abs(t-.115+.06*x+jitter)-(.103-.078*x*x))
                elif pat=='leaf':
                    d=min(abs(x-.04*sin(t*4)+jitter)-.054,min(abs(t+.31*abs(x)-s+jitter) for s in (-.48,-.13,.22,.56))-.043)
                else:
                    cuts=(-.54,-.17,.2,.55) if pat=='slashes' else (-.31,.23)
                    slope=.18 if idx<6 else -.19
                    d=min(abs(t+slope*x+.055*x*x-cut+jitter) for cut in cuts)-(.074 if pat=='slashes' else .101)*(1.0-.53*x*x)
                exposed=clamp((.027-d)/.064)*clamp((z-.085)/.23)
                lip=exp(-((d-.045)/.052)**2)*clamp(z*4.)
                shrink=1.-.136*exposed+.051*lip
                irregular=.012*sin(a*3+phase+3*t)+.011*sin(13*x+phase)*cos(12*t)+.008*seed.uniform(-1,1)
                w=x*rx*(1+irregular)*shrink+.026*rx*sin(t*3+phase)
                ly=t*ry*(1+.012*sin(5*x+phase))
                base=h*(.394+.607*z*shrink+irregular*.65)
                if base<h*.057:base=max(0,h*.057*exp((base/h-.057)*14)-.0014)
                vs.append((w,ly,base))
                fmask=dust*clamp(z*1.75)*(.77+.28*seed.random())
                fmask*=clamp(1.10-.33*sin(x*13+4*t+phase)-.16*sin(9*t+phase-x*5))*clamp((d-.01)/.06)
                u=seed.uniform(.83,1.10)*(.88+.19*z+.06*sin(9*t+phase))*tone
                crustc=(.418*u,.115*u,.027*u)
                bright=seed.uniform(.86,1.21)
                crumb=(1.22*bright,.558*bright,.118*bright)
                dm.append(clamp(fmask))
                color=tuple(p*(1-exposed)*(1.-lip*.42)+c*exposed for p,c in zip(crustc,crumb))
                cs.extend((*color,1.))
                if j:
                    i=(j-1)*nu+k;m=(j-1)*nu+(k+1)%nu
                    fs.append((i,m,m+nu,i+nu))
        fs.append(tuple(reversed(range(nu))));fs.append(tuple(range(nu*nv,nu*(nv+1))))
        o=mesh('Bakery • %02d / %s'%(idx+1,pat),vs,fs,shade,p=(px,py,pz),smooth=True)
        o.rotation_euler.z=yaw
        attr=o.data.color_attributes.new(name='Crust',type='FLOAT_COLOR',domain='POINT')
        attr.data.foreach_set('color',cs)
        o.data.attributes.new('Dust','FLOAT','POINT').data.foreach_set('value',dm)
bake_display()
