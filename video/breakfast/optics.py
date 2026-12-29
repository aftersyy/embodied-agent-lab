# Model sensor low-pass filtering at the recorded resolution.
S.render.use_compositing=True;S.render.compositor_device='GPU'
S.eevee.shadow_ray_count=2
S.eevee.shadow_step_count=6
tr=B.node_groups.new('Lens and sensor','CompositorNodeTree');S.compositing_node_group=tr
tr.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
out=tr.nodes.new('NodeGroupOutput');out.location=(440,0)
v=tr.nodes.new('CompositorNodeRLayers');v.location=(-600,0)
dn=tr.nodes.new('CompositorNodeBilateralblur');dn.location=(-330,0)
dn.inputs['Size'].default_value=1;dn.inputs['Threshold'].default_value=.036
tr.links.new(v.outputs['Image'],dn.inputs['Image']);tr.links.new(v.outputs['Image'],dn.inputs['Determinator'])
blur=tr.nodes.new('CompositorNodeBlur');blur.inputs['Size'].default_value=(1.17,1.17);blur.location=(-75,0)
tr.links.new(dn.outputs['Image'],blur.inputs['Image'])
tr.links.new(blur.outputs[0],out.inputs[0])
# Low-amplitude exposure adaptation estimated from neutral zones on the tabletop.
expo=tr.nodes.new('CompositorNodeExposure');expo.location=(177,0)
tr.links.new(blur.outputs[0],expo.inputs['Image']);tr.links.new(expo.outputs[0],out.inputs[0])
for i,k in [(0,-.012),(42,.04),(64,.097),(92,.025),(121,-.04),(166,.013),(183,.072),(213,.025),(250,.01),(290,.017),(346,0),(386,.0),(429,-.043),(504,-.052),(569,.01),(610,.105),(650,.111),(730,.082),(775,.0),(895,.004),(945,-.025),(972,-.004),(1010,.012),(1060,-.02),(1100,-.015),(1142,.003)]:
 expo.inputs['Exposure'].default_value=k;expo.inputs['Exposure'].keyframe_insert(data_path='default_value',frame=i+1)
