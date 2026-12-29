"""Usage: python static_roi.py 真机原片.mp4 面包店.mp4 test1.mp4 test2.mp4 test3.mp4 mapping.csv
Requires Python 3, NumPy and opencv-python. Mapping is the three-video timestamp
table from this experiment. Test 1, 2 and 3 share the same verified PTS table. Coordinates and PTS are specific to these files.
Output is written to the current working directory. Frame numbers start at zero.
"""
import csv
import sys
from pathlib import Path
import cv2
import numpy as np

names = ('真机原片', '代码换景', '视觉模型 Test 1', '视觉模型 Test 2', '视觉模型 Test 3')
boxes = [(288, 507, 383, 627), (288, 507, 383, 627)] + [(322, 566, 428, 700)]*3
anchors = (6, 19, 30, 37)


def measure(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float64)
    dx = np.abs(np.diff(gray, axis=1)).mean()
    dy = np.abs(np.diff(gray, axis=0)).mean()
    return (dx + dy) / 2, gray.std()


def main(raw, code, model1, model2, model3, mapping):
    with Path(mapping).open(encoding='utf-8-sig') as f:
        times = {int(row['model_index']):float(row['model_pts_s']) for row in csv.DictReader(f)}
    detail = [['来源','帧号','原始显示时间戳_s','相邻像素平均灰度差','灰度标准差']]
    summary = [['来源','中心_s','窗口起点_含_s','窗口终点_不含_s','中心时刻在播帧','在播帧时间戳_s','窗口首帧','窗口末帧','窗口帧数','相邻像素平均灰度差_中位数','相对6秒倍数','灰度标准差_中位数']]
    for j, path in enumerate((raw, code, model1, model2, model3)):
        cap = cv2.VideoCapture(path)
        x0, y0, x1, y1 = boxes[j]
        stats = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            assert frame.shape[:2] == ((768, 960) if j < 2 else (858, 1072))
            i = len(stats)
            t = i/30 if j < 2 else times[i]
            g, std = measure(frame[y0:y1, x0:x1])
            detail.append([names[j], i, f'{t:.9f}', f'{g:.7f}', f'{std:.7f}'])
            stats.append((t,g,std))
        cap.release()
        assert len(stats)==(1143 if j < 2 else 1170)
        t, gray_diff, std = np.asarray(stats).T
        for s in anchors:
            idx = np.flatnonzero((t>=s-0.5) & (t<s+0.5))
            k = np.flatnonzero(t<=s)[-1]
            mid = np.median(gray_diff[idx])
            if s == anchors[0]:
                ref = mid
            summary.append([names[j], s, s-.5, s+.5, k, f'{t[k]:.9f}', idx[0], idx[-1], len(idx), f'{mid:.7f}', f'{mid/ref:.7f}', f'{np.median(std[idx]):.7f}'])
    for name, records in [('roi_frames.csv', detail), ('roi_windows.csv', summary)]:
        with Path(name).open('w', encoding='utf-8-sig',newline='') as stream:
            csv.writer(stream).writerows(records)


if __name__ == '__main__':
    main(*sys.argv[1:])
