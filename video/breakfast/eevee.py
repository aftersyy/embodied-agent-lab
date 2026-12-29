if os.environ.get('EE'):
 S.render.engine='CYCLES'
 S.render.engine='BLENDER_EEVEE'
 S.eevee.taa_render_samples=int(os.environ.get('EE',8))
 for a in [glass,weave]:
  a.surface_render_method='BLENDED'
  b=a.node_tree.nodes['Principled BSDF']
  b.inputs['Alpha'].default_value=.14 if a==glass else .32
  b.inputs['Transmission Weight'].default_value=.0
if os.environ.get('EE'):
 # Visual response of the jug to overhead lights
 j_bs=glass.node_tree.nodes['Principled BSDF']
 j_bs.inputs['Base Color'].default_value=(.46,.47,.48,1)
 j_bs.inputs['Roughness'].default_value=.13
 for nd in glass.node_tree.nodes:
  if nd.type=='VALTORGB':
   nd.color_ramp.elements[0].color=(.037,.037,.037,1)
   nd.color_ramp.elements[1].color=(.31,.31,.31,1)
