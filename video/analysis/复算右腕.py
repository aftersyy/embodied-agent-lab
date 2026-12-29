"""从附件中的五段 MP4 复算。依赖 opencv-python 与 numpy。输出逐帧明细和区间均值。"""
from pathlib import Path
import io,sys,csv,cv2,numpy as np
directory=Path(__file__).resolve().parent
root=directory.parent
videos={
 '原片':root/'01_输入/真机视频/右腕部episode_000000.mp4',
 '代码':root/'03_输出/A_代码生成/sim_rgb_right_wrist_warehouse.mp4',
 '视觉':root/'03_输出/B_视觉模型/右侧腕部.mp4',
 '暖光':directory/'暖光室内对照/sim_rgb_right_wrist_warm.mp4',
 '回填':root/'03_输出/补充_前景回填/右腕部_仓库背景.mp4'}
caps={k:cv2.VideoCapture(str(p)) for k,p in videos.items()}
pairs=[('代码','原片'),('视觉','原片'),('暖光','原片'),('代码','暖光'),('回填','原片')]
rows=[]
for i in range(115):
    pics={}
    for k,cap in caps.items():
        ok,f=cap.read()
        assert ok and abs(cap.get(cv2.CAP_PROP_FPS)-30)<1e-5,k
        if k=='视觉':
            assert f.shape[:2]==(832,1104)
            f=cv2.resize(f,(640,480),interpolation=cv2.INTER_AREA)
        assert f.shape==(480,640,3)
        pics[k]=f
    m=cv2.imread(str(directory/'遮罩_右腕'/f'{i:06d}.png'),cv2.IMREAD_GRAYSCALE)
    assert m is not None and m.shape==(480,640)
    if m.min()==255:
        rows.append([i,i/30]+[np.abs(pics[a].astype(np.int16)-pics[b].astype(np.int16)).mean() for a,b in pairs])
for cap in caps.values():cap.release()
assert [r[0] for r in rows]==list(range(34,57))
avg=np.mean(np.array(rows)[:,2:],axis=0)
with open(directory/'右腕23帧差异.csv','w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(['帧号','显示时间_秒']+[a+'与'+b+'_8位RGB平均绝对差' for a,b in pairs])
    w.writerows(rows)
    w.writerow(['均值','']+list(avg))
print(cv2.__version__,len(rows),'frames')
for (a,b),v in zip(pairs,avg):print(a,b,round(float(v),5))
