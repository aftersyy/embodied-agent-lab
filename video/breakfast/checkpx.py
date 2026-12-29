import cv2 as cv,csv,numpy as np,os
L=list(csv.reader(open('pivots.csv',encoding='utf-8-sig')))[1:]
v=cv.VideoCapture(os.environ['RAW']);o=cv.VideoCapture(os.environ['OLDREAL'])
pr=[]
for line in L:
 i=int(float(line[0]))
 vv=[v,o]
 if os.path.exists('orig/%04d.png'%(i+1)):vv+=[None]
 row=[]
 for z,m in enumerate(vv):
  if m is not None:m.set(1,i);im=m.read()[1]
  else:im=cv.imread('orig/%04d.png'%(i+1))
  x,y=map(lambda a:round(float(a)),line[1+2*z:3+2*z])
  s=im[y-24:y+24,x-24:x+24].copy()
  s=cv.resize(s,(84,84),interpolation=cv.INTER_CUBIC);cv.circle(s,(43,43),12,(36,193,220),1,cv.LINE_AA)
  if not z:cv.putText(s,str(i),(0,13),cv.FONT_HERSHEY_PLAIN,.8,(245,255,230))
  row.append(s)
 pr.append(np.hstack(row))
for j in range(len(pr)):
 pr[j]=pr[j][:,:min(im.shape[1] for im in pr)]
cv.imwrite('vpoint.png',np.vstack([np.hstack(pr[i:i+5]) for i in range(0,15,5)]))
