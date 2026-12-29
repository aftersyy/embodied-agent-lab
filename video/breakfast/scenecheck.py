"""Check keyframes and relative transforms from a freshly loaded .blend, not the requested IK values."""
from pathlib import Path
import bpy,json,math,numpy as np
from mathutils import Matrix,Vector
p=Path(__file__).resolve().parent
s=bpy.context.scene
scene='maple' if 'bakery' in s.name.lower() else 'real'
dat=json.loads((p/'fit.json').read_text());gr=json.loads((p/'grasp.json').read_text())
O=bpy.data.objects
assert (s.frame_start,s.frame_end,s.render.fps)==(1,1143,30)
assert len([a for a in s.objects if 'CAD' in a])==32
assert not any(ob.type=='IMAGE' for ob in s.objects)
left=O['left_gripper_base_link'];jug=O['Measuring jug'];sc=dat['scale']
pads=[O['left_gripper_'+u+'_Support_Link / CAD'] for u in ['Left','Right']]
ctrl={(side,j):O[side+'_link'+str(j)] for side in ['left','right'] for j in range(1,8)}
maxangle=0.;maxerr=0.;maxrel=0.;maxrot=0.;matrices=[]
for i in range(1143):
 s.frame_set(i+1)
 for (side,j),ob in ctrl.items():
  maxangle=max(maxangle,abs(ob.rotation_euler.z*ob['axis_z']-dat[side]['q'][i][j-1]))
 for side in ('left','right'):
  for part,k in [('Left_1_Link',1),('Right_1_Link',-1),('Left_2_Link',1),('Right_2_Link',-1),('Left_Support_Link',-1),('Right_Support_Link',-1)]:
   obj=O[side+'_gripper_'+part]
   maxangle=max(maxangle,abs(obj.rotation_euler.z*obj['axis_z']-dat[side]['drive'][i]*k))
 if 418<=i<=865:
  matrices.append([np.array(o.matrix_world) for o in (jug,left,*pads)])
 if not gr['start']<=i<=gr['end']:continue
 origin=left.matrix_world@Vector((0,0,gr['reach']))
 target=jug.matrix_world@Vector(gr['handle'])
 maxerr=max(maxerr,(origin-target).length*1000)
 a=np.linalg.inv(np.array(jug.matrix_world))
 current=np.stack([a@np.array(x.matrix_world) for x in pads])
 if i==gr['start']:ref=current
 maxrel=max(maxrel,np.max(np.linalg.norm((current-ref)[:,:3,3],axis=1))*1000*sc)
 maxrot=max(maxrot,np.max(np.abs((current-ref)[:,:3,:3]))*sc)
r={'scene':scene,'source_frames':[0,1142],'fps':30,'resolution':[s.render.resolution_x,s.render.resolution_y],'model_visuals':32,'lock_range':[gr['start'],gr['end']],'max_fk_vs_baked_joint_rad':maxangle,'max_handle_centre_vs_tool_mm':maxerr,'max_support_origin_drift_in_handle_frame_mm':float(maxrel),'max_rotation_element_change':float(maxrot)}
if scene=='real':np.save(p/'initial_matrices.npy',np.array(matrices))
else:r['max_matrix_change_after_bakery_swap']=float(np.max(np.abs(np.load(p/'initial_matrices.npy')-matrices)))
(p/(scene+'_audit.json')).write_text(json.dumps(r,indent=2))
print('SAVED MOTION',r)
assert maxrel<.01 and maxerr<.01 and maxangle<.00001 and r.get('max_matrix_change_after_bakery_swap',0)<1e-5
