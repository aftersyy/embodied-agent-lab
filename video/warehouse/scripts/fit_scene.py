"""Estimate image camera and scene geometry; preserve provenance for all estimates."""
from pathlib import Path
import json, math
import numpy as np
import cv2
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares

OUT=Path(__file__).resolve().parents[1]
TRAJ=json.load(open(OUT/'data/trajectory.json'))['frames']
KEY=json.load(open(OUT/'data/video_keypoints.json'))['keypoints']


def fit_head():
    observations=[]
    for k in KEY:
        i=k['frame_index']
        for side,names in [('right',['right_fixed_pivot_lower_left','right_fixed_pivot_upper_right']),('left',['left_fixed_pivot_image_left','left_fixed_pivot_image_right'])]:
            # Repeated static left observations retain matching camera-time constraints.
            for sign,key in zip([1,-1],names):
                if k[key] is not None:
                    observations.append((i,side,sign,np.array(k[key]),k['estimated_precision_px']))
    def points(local):
        return np.array([(np.array(TRAJ[i]['link_poses_torso'][side+'_end_effector_link'])@np.array([sgn*local[0],local[1],local[2],1]))[:3] for i,side,sgn,uv,s in observations])
    obs=np.array([o[3] for o in observations])
    p=points([.030141,.009,.10415])
    K=np.array([[650.,0,480],[0,650.,384],[0,0,1.]])
    ok,r,t=cv2.solvePnP(p,obs,K,None,flags=cv2.SOLVEPNP_SQPNP)
    x0=np.r_[r.ravel(),t.ravel(),np.log(650),.048,.03,.126]
    def project(x):
        K=np.array([[np.exp(x[6]),0,480],[0,np.exp(x[6]),384],[0,0,1.]])
        uv=cv2.projectPoints(points(x[7:10]),x[:3],x[3:6],K,None)[0][:,0]
        return uv
    def fun(x):
        errors=(project(x)-obs).ravel()
        return np.r_[errors, (x[8]-.009)*20,(x[9]-.10415)*20]
    lo=np.r_[[-np.inf]*6,np.log(250),.02,-.08,.04];hi=np.r_[[np.inf]*6,np.log(1800),.13,.08,.25]
    fit=least_squares(fun,x0,bounds=(lo,hi),loss='soft_l1',f_scale=3,max_nfev=1000)
    x=fit.x;R=Rotation.from_rotvec(x[:3]).as_matrix()
    T=np.eye(4);T[:3,:3]=R.T;T[:3,3]=-R.T@x[3:6]
    B=T@np.diag([1,-1,-1,1])
    K=np.array([[np.exp(x[6]),0,480],[0,np.exp(x[6]),384],[0,0,1.]])
    pred=project(x);err=np.linalg.norm(pred-obs,axis=1)
    report={'method':'robust joint-trajectory-to-manual-pivot reprojection fit, estimated pinhole camera',
            'status':'estimated, not supplied calibration', 'K':K.tolist(),'T_torso_from_camera_cv':T.tolist(),
            'T_torso_from_camera_blender':B.tolist(),'pivot_local_estimate':x[7:10].tolist(),
            'point_correspondence_limitation':'CAD and recorded gripper differ; common pivot position jointly estimated with camera, so reprojection fit is not independent calibration.',
            'reprojection_rms_px':float(np.sqrt(np.mean(err**2))),'reprojection_median_px':float(np.median(err)),
            'max_px':float(max(err)), 'observations':[
                {'frame':a[0],'side':a[1],'sign':a[2],'observed':a[3].tolist(),'projected':b.tolist(),'error_px':float(e)}
                for a,b,e in zip(observations,pred,err)]}
    json.dump(report,open(OUT/'data/head_camera_fit.json','w'),indent=2)
    print('HEAD CAMERA',K,'center',T[:3,3],'RMS',report['reprojection_rms_px'],'pivot',x[7:10])
    for idx in [0,40,80,114]:
        cap=cv2.VideoCapture(str(OUT.parent/'原始视频/头部视角episode_000000.mp4'));cap.set(0 if False else cv2.CAP_PROP_POS_FRAMES,idx);ok,im=cap.read();cap.release()
        for a,b,e in zip(observations,pred,err):
            if a[0]!=idx:continue
            cv2.circle(im,tuple(np.round(a[3]).astype(int)),5,(0,255,0),1)
            cv2.drawMarker(im,tuple(np.round(b).astype(int)),(0,0,255),cv2.MARKER_CROSS,15,2)
        cv2.imwrite(str(OUT/'reference'/f'camera_fit_{idx:04d}.jpg'),im)
    return report


def ray_at(uv,z,head):
    K=np.array(head['K']);T=np.array(head['T_torso_from_camera_cv'])
    d=T[:3,:3]@np.linalg.inv(K)@np.r_[uv,1]
    return T[:3,3]+d*(z-T[2,3])/d[2]


def project(p,head):
    T=np.linalg.inv(np.array(head['T_torso_from_camera_cv']));v=T@np.r_[p,1];u=np.array(head['K'])@v[:3]
    return u[:2]/u[2]


def make_config(head):
    # Torso pitch was not recorded: recover the tabletop orientation from the rim.
    corners=np.array([[237,221],[777,216],[812,605],[205,595]],float)
    K=np.array(head['K']);C=np.array(head['T_torso_from_camera_cv'])
    def rectangle(depth):return np.array([[depth/2,.30,0],[depth/2,-.30,0],[-depth/2,-.30,0],[-depth/2,.30,0]])
    _,rv,tv=cv2.solvePnP(rectangle(.4),corners,K,None,flags=cv2.SOLVEPNP_IPPE)
    def rectuv(v):return cv2.projectPoints(rectangle(v[6]),v[:3],v[3:6],K,None)[0][:,0]
    result=least_squares(lambda v:(rectuv(v)-corners).ravel(),np.r_[rv.ravel(),tv.ravel(),.4],bounds=(np.r_[[-np.inf]*6,.25],np.r_[[np.inf]*6,.65]))
    T=np.eye(4);T[:3,:3]=Rotation.from_rotvec(result.x[:3]).as_matrix();T[:3,3]=result.x[3:6]
    bench=C@T
    def at_plane(uv,local_z,B):
        d=C[:3,:3]@np.linalg.inv(K)@np.r_[uv,1];o=C[:3,3];n=B[:3,2];p=B[:3,3]+local_z*n
        return o+d*np.dot(p-o,n)/np.dot(d,n)
    attach=50
    grasp=np.array(TRAJ[attach]['link_poses_torso']['right_end_effector_link'])
    grasp_cap=(grasp@np.array([0,0,.172,1]))[:3]
    def scaled_bench(scale):
        T1=T.copy();T1[:3,3]*=scale;return C@T1
    def scale_res(v):
        B=scaled_bench(v[0]);cap=at_plane([596,449],-v[1]+.05,B)
        return np.r_[(cap-grasp_cap)*100,(v[1]-.18)*15]
    sh=least_squares(scale_res,[1,.18],bounds=([.65,.10],[1.5,.26])).x
    scale,h=sh;bench=scaled_bench(scale);dx=result.x[6]*scale;dy=.6*scale
    target_z=-h+.05
    cap3=at_plane([596,449],target_z,bench);bottom3=at_plane([521,342],target_z+.01,bench)
    # Bottle cap and base image endpoints define the initial target pose.
    # The rigid carried transform is fitted at the first fully closed grasp sample.
    # Grasp is near the cap end. The bottle is oblique across the bin before lifting.
    length=np.linalg.norm(bottom3-cap3)+.014
    direction=(bottom3-cap3)/np.linalg.norm(bottom3-cap3)
    cam=np.array(head['T_torso_from_camera_cv'])[:3,3]
    facing=(cap3+bottom3)/2-cam;facing-=direction*np.dot(facing,direction);facing/=np.linalg.norm(facing)
    ex=np.cross(facing,direction);ex/=np.linalg.norm(ex)
    R=np.column_stack([ex,facing,direction])
    initial=np.eye(4);initial[:3,:3]=R;initial[:3,3]=cap3
    relative=np.linalg.inv(grasp)@initial
    target_poses=[]
    for i,f in enumerate(TRAJ):
        target_poses.append((initial if i<attach else np.array(f['link_poses_torso']['right_end_effector_link'])@relative).tolist())
    print('BIN dims',dx,dy,h,'rms',np.sqrt(np.mean((rectuv(result.x)-corners)**2)),'workbench',bench)
    print('BOTTLE length',length,'cap',cap3,'relative cap',relative[:3,3])
    # Bottle endpoints hand-read from the first head view; layer height is estimated.
    # Entries are cap pixel, base pixel, layer index. Target excluded.
    layout=[([445,325],[329,335],0),([561,303],[448,322],1),([665,321],[573,324],0),
            ([444,359],[328,373],0),([581,373],[462,363],0),
            ([328,409],[422,388],1),([602,407],[478,402],0),
            ([641,458],[621,345],0),([683,460],[662,347],0),
            ([456,443],[319,450],0),([480,440],[576,464],1),
            ([317,486],[437,469],1),([459,496],[568,511],1),
            ([477,529],[330,526],0),([586,531],[507,505],0),
            ([640,505],[603,456],0),([682,487],[699,401],0),
            ([326,452],[342,360],0),([616,433],[561,442],0)]
    statics=[]
    for cap,base,layer in layout:
        z=-h+.022+layer*.030
        a=at_plane(cap,z,bench);b=at_plane(base,z,bench)
        d=b-a;d/=np.linalg.norm(d)
        ey=bench[:3,2].copy()
        if len(statics)%3:ey=-ey
        ex=np.cross(ey,d);ex/=np.linalg.norm(ex);ey=np.cross(d,ex)
        M=np.eye(4);M[:3,:3]=np.column_stack([ex,ey,d]);M[:3,3]=a
        statics.append({'T_torso_from_bottle':M.tolist()})
    # Wrist initial optical pose from the CAD lens aperture; refined independently.
    rx=Rotation.from_euler('y',math.pi).as_matrix()
    W=np.eye(4);W[:3,:3]=rx;W[:3,3]=[0,.113,-.10]
    work=bench.copy();work[:3,3]-=bench[:3,:3]@np.array([.65,0,0])
    config={'cameras':{
      'head':{'K':head['K'],'T_parent_from_camera_blender':head['T_torso_from_camera_blender'],'resolution':[960,768],'status':'image-fitted, estimated'},
      'left_wrist':{'K':[[550,0,340],[0,550,240],[0,0,1]],'T_parent_from_camera_blender':W.tolist(),'parent_link':'left_end_effector_link','resolution':[640,480],'status':'image/CAD estimated mount, not a hand-eye calibration'},
      'right_wrist':{'K':[[550,0,340],[0,550,240],[0,0,1]],'T_parent_from_camera_blender':W.tolist(),'parent_link':'right_end_effector_link','resolution':[640,480],'status':'image/CAD estimated mount, not a hand-eye calibration'}},
      'scene':{'table_z':-h-.008,'table_center':[.47,0], 'bin_center':[.65,0,-h],'bin_dims':[dx,dy,h],'wall_x':1.65,'panel_posts_y':[-1.05,-.25,.70,1.3], 'T_torso_from_workbench':work.tolist()},
      'objects':{'bottle_dimensions':{'length':float(length)*1.1,'width':.062,'depth':.034},'attachment_frame':attach,'static_bottles':statics,'target_poses':target_poses},
      'assumptions':['Scene geometry and camera intrinsics/extrinsics estimated from RGB and CAD; not measured calibration.',
        'Robot mesh and per-frame poses use supplied URDF and observation, without action lead.',
        'Bottle meshes reconstructed; object motion after grasp constrained to measured gripper pose.',
        'Torso and neck were not recorded; scene uses the measured torso frame and fitted fixed head camera.',
        'No release occurs in this episode. No dynamics validation is claimed.']}
    path=OUT/'data/wrist_camera_fit.json'
    if path.exists():
        wr=json.load(open(path))
        for side in ['left_wrist','right_wrist']:
            if side in wr:
                config['cameras'][side].update(wr[side])
    json.dump(config,open(OUT/'data/scene_config.json','w'),indent=2)
    json.dump({'rim_corner_pixels':corners.tolist(),'estimated_fit_pixels':rectuv(result.x).tolist(),'bin_dimensions':[dx,dy,h],'T_torso_from_bin_rim':bench.tolist(),'grasp_cap_residual_m':float(np.linalg.norm(cap3-grasp_cap))},open(OUT/'data/bin_fit.json','w'),indent=2)
    return config


if __name__=='__main__':make_config(fit_head())
