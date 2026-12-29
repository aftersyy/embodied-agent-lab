"""Encode and independently decode-check the three synchronized RGB streams."""
from pathlib import Path
import json,csv,subprocess,hashlib
import cv2
import numpy as np
import imageio_ffmpeg

OUT=Path(__file__).resolve().parents[1]
ROOT=OUT.parent
VIDEOS=OUT/'videos'
SOURCES={'head':'头部视角episode_000000.mp4','left_wrist':'左腕部episode_000000.mp4','right_wrist':'右腕部episode_000000.mp4'}
FFMPEG=imageio_ffmpeg.get_ffmpeg_exe()


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def decode_check(path,expected_count,dimensions,fps):
    cap=cv2.VideoCapture(str(path));reported_fps=cap.get(cv2.CAP_PROP_FPS)
    count=0;means=[];stds=[];times=[]
    while True:
        ok,im=cap.read()
        if not ok:break
        assert (im.shape[1],im.shape[0])==tuple(dimensions),(path,im.shape,dimensions)
        count+=1;means.append(float(im.mean()));stds.append(float(im.std()));times.append(cap.get(cv2.CAP_PROP_POS_MSEC)/1000)
    cap.release()
    assert count==expected_count,(path,count,expected_count)
    assert abs(reported_fps-fps)<1e-6,(path,reported_fps)
    assert min(stds)>1.0 and min(means)>1 and max(means)<254,(path,'blank frames')
    timing_error=float(np.max(np.abs(np.array(times)-np.arange(count)/fps)))
    assert timing_error<1e-5,(path,timing_error)
    return {'frame_count':count,'fps':reported_fps,'resolution':list(dimensions),
            'duration_s':count/fps,'first_pts_s':times[0],'last_pts_s':times[-1],
            'max_pts_error_s':timing_error,'minimum_frame_std':min(stds),'sha256':digest(path)}


def raw_encoder(path,width,height,fps,count):
    return subprocess.Popen([FFMPEG,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{width}x{height}','-framerate',str(fps),'-i','-','-frames:v',str(count),'-c:v','libx264','-preset','medium','-crf','19','-pix_fmt','yuv420p','-movflags','+faststart',str(path)],stdin=subprocess.PIPE)


def montage_row(frames,n,label):
    row=np.full((424,1504,3),24,np.uint8)
    x=0
    for key,w in [('head',480),('left_wrist',512),('right_wrist',512)]:
        im=cv2.resize(frames[key],(w,384),interpolation=cv2.INTER_AREA)
        row[40:424,x:x+w]=im
        title=f'{label}  {key.upper()}  |  frame {n:03d} / 114'
        cv2.putText(row,title,(x+14,26),cv2.FONT_HERSHEY_SIMPLEX,.54,(235,235,235),1,cv2.LINE_AA)
        x+=w
    return row


def main():
    traj=json.load(open(OUT/'data/trajectory.json'));config=json.load(open(OUT/'data/scene_config.json'))
    N=traj['frame_count'];fps=traj['fps'];VIDEOS.mkdir(exist_ok=True)
    report={'status':'FRAME_AND_ENCODING_CHECKS_PASS','frame_count':N,'fps':fps,'time_alignment':'source i = parquet i = Blender i+1 = decoded sim i',
            'source_files':{},'videos':{},'limitations':config['assumptions']}
    for key,filename in SOURCES.items():
        sequence=sorted((OUT/'frames'/key).glob('*.png'))
        assert [f.name for f in sequence]==[f'{i:06d}.png' for i in range(N)],(key,'frame sequence has gaps or extra frames')
        target=VIDEOS/f'sim_rgb_{key}.mp4'
        subprocess.run([FFMPEG,'-hide_banner','-loglevel','error','-y','-framerate',str(fps),'-start_number','0','-i',str(OUT/'frames'/key/'%06d.png'),'-frames:v',str(N),'-c:v','libx264','-preset','medium','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart','-an',str(target)],check=True)
        dims=config['cameras'][key]['resolution']
        report['videos'][key]=decode_check(target,N,dims,fps)
        report['source_files'][key]=decode_check(ROOT/'原始视频'/filename,N,dims,fps)
        print('VERIFIED',key,N,dims,flush=True)
    with (OUT/'data/frame_alignment.csv').open('w',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['source_frame_index','blender_frame','timestamp_parquet_s','timestamp_video_s','head_sim_frame','left_wrist_sim_frame','right_wrist_sim_frame'])
        for f in traj['frames']:
            i=f['frame_index'];writer.writerow([i,i+1,f['timestamp'],i/fps,i,i,i])
    extrinsics=[]
    for f in traj['frames']:
        cameras={}
        for key,c in config['cameras'].items():
            T=np.array(c['T_parent_from_camera_blender'])
            if c.get('parent_link'):T=np.array(f['link_poses_torso'][c['parent_link']])@T
            cameras[key]={'K':c['K'],'T_torso_from_camera_blender':T.tolist(),'T_torso_from_camera_cv':(T@np.diag([1,-1,-1,1])).tolist()}
        extrinsics.append({'frame_index':f['frame_index'],'timestamp':f['timestamp'],'cameras':cameras})
    (OUT/'data/camera_poses_per_frame.json').write_text(json.dumps(extrinsics,indent=2))
    actual=json.load(open(OUT/'render_progress.json'))
    if len(actual['records'])==3*N:
        camera_errors=[]
        for r in actual['records']:
            expected=extrinsics[r['source_frame_index']]['cameras'][r['camera']]['T_torso_from_camera_blender']
            camera_errors.append(float(np.max(np.abs(np.array(r['T_torso_from_camera_blender'])-np.array(expected)))))
        assert max(camera_errors)<1e-5,('rendered camera pose mismatch',max(camera_errors))
        report['blender_camera_pose_check']={'checked_renders':len(camera_errors),'maximum_matrix_element_error':max(camera_errors)}
    else:
        report['blender_camera_pose_check']={'status':'not complete in current log (resumed render); exported poses calculated from saved trajectory'}
    caps={k:cv2.VideoCapture(str(ROOT/'原始视频'/n)) for k,n in SOURCES.items()}
    preview=raw_encoder(VIDEOS/'sim_rgb_three_views.mp4',1504,424,fps,N)
    comparison=raw_encoder(VIDEOS/'comparison_source_vs_sim.mp4',1504,848,fps,N)
    for i in range(N):
        sim={k:cv2.imread(str(OUT/'frames'/k/f'{i:06d}.png')) for k in SOURCES}
        raw={}
        for key,cap in caps.items():
            ok,im=cap.read();assert ok;raw[key]=im
        row=montage_row(sim,i,'SIM RGB');original=montage_row(raw,i,'SOURCE')
        preview.stdin.write(row.tobytes());comparison.stdin.write(np.vstack([original,row]).tobytes())
        if i in [0,46,85]:cv2.imwrite(str(OUT/f'comparison_{i:03d}.jpg'),np.vstack([original,row]))
    preview.stdin.close();comparison.stdin.close()
    assert preview.wait()==0 and comparison.wait()==0
    for cap in caps.values():cap.release()
    report['preview']=decode_check(VIDEOS/'sim_rgb_three_views.mp4',N,[1504,424],fps)
    report['comparison']=decode_check(VIDEOS/'comparison_source_vs_sim.mp4',N,[1504,848],fps)
    report['parquet_sha256']=digest(ROOT/'原始视频/episode_000000.parquet')
    report['blend_sha256']=digest(OUT/'scene_replay.blend')
    report['render']=json.load(open(OUT/'data/render_fingerprint.json'))
    report['camera_fit_reprojection_rms_px']=json.load(open(OUT/'data/head_camera_fit.json'))['reprojection_rms_px']
    (OUT/'data/verification.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print('ALL_VIDEOS_VERIFIED',flush=True)


if __name__=='__main__':main()
