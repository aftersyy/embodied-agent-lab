"""从四条原 MP4 复算对比度和右夹爪穿过画面中部的时间。依赖 opencv-python 与 numpy。
为兼容不同解码器，直接使用同目录中由视频显示时间戳生成的逐帧时间表。帧编号从 0 开始。
"""
from pathlib import Path
import csv,cv2,numpy as np
d=Path(__file__).resolve().parent
p=d.parent
sources=[p/'01_输入/原始数据-烤面包-38s.mp4']+[p/f'03_输出/早餐泛化/test{j}.mp4' for j in (1,2,3)]
with (d/'早餐四画面时间戳.csv').open(encoding='utf-8-sig') as f:
    times=list(csv.reader(f))[1:]
def write(name,data):
    with (d/name).open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows(data)
results=[['文件名','帧号','显示时间_秒','分段','灰度标准差','检测带暗像素比例']]
summary=[['文件名','帧数','台面左上x','台面左上y','台面右下x不含','台面右下y不含','前段中位数','中段中位数','后段中位数','第二片经过检测带首帧','首帧时间_秒','相对原片时间差_秒']]
for i,src in enumerate(sources):
    cap=cv2.VideoCapture(str(src))
    assert cap.isOpened(),src
    offset=4 if i else 2
    tm={int(r[offset]):float(r[offset+1]) for r in times if r[offset]!='无'}
    n=1170 if i else 1143
    assert len(tm)==n
    vals=[];hit=[]
    for idx in range(n):
        ok,m=cap.read();assert ok
        h,w=m.shape[:2]
        x0,x1=round(322*w/1072),round(428*w/1072)
        y0,y1=round(566*h/858),round(700*h/858)
        std=float(cv2.cvtColor(m[y0:y1,x0:x1],cv2.COLOR_BGR2GRAY).std())
        vals.append(std)
        # 先等比例缩放，固定同一检测带，按三个颜色通道的均值判断深色像素。
        patch=cv2.resize(m,(300,240),interpolation=cv2.INTER_AREA)[118:122,186:227]
        ratio=float((patch.mean(axis=-1)<62).mean())
        results.append([src.name,idx,tm[idx],1+idx//(n//3),round(std,6),round(ratio,6)])
        if 35<=tm[idx]<=37 and ratio>.2:hit.append(idx)
    cap.release()
    first=next(k for k in hit if k+1 in hit)
    if i==0:t0=tm[first]
    row=[src.name,n,x0,y0,x1,y1]+[round(float(np.median(s)),3) for s in np.array_split(vals,3)]+[first,tm[first],round(tm[first]-t0,6)]
    print(row);summary.append(row)
write('早餐逐帧记录.csv',results)
write('早餐分段与过线时刻.csv',summary)
