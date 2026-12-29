from PIL import Image,ImageDraw,ImageFont
import cv2,numpy as np,os
fontfile=os.environ["FONT"]
def font(sz):return ImageFont.truetype(fontfile,sz,index=7)
marks=[(12,'真机原片','原始工作台','#F0F4F6'),(984,'代码生成','面包店  /  Blender','#9FE5CF'),(1956,'视频模型生成','面包店  /  test1','#FFCF92')]
W,H=2928,920
base='#11262D'
def banner(final=0):
 pic=Image.new('RGB',(W,80),base);d=ImageDraw.Draw(pic)
 for j,(x,l,r,c) in enumerate(marks):
  d.rounded_rectangle((x+4,22,x+10,58),radius=3,fill=c)
  d.text((x+27,39),l,font=font(38),fill=c,anchor='lm')
  d.text((x+935,39),'已结束 · 末帧停留' if final and j<2 else r,font=font(29),fill='#F4C479' if final and j<2 else '#B6C6C9',anchor='rm')
 return np.array(pic)[:,:,::-1].copy()
heads=[banner(),banner(1)]
sheet=np.array(Image.new('RGB',(W,H),base))[:,:,::-1].copy()
def strip():
 pic=Image.new('RGB',(W,72),base);d=ImageDraw.Draw(pic)
 d.text((25,34),'早餐场景     /     同一播放时刻',font=font(28),fill='#CCDBDF',anchor='lm')
 return np.array(pic)[:,:,::-1].copy()
bottom=strip()
def compose(a,b,c,k):
 sheet[:80]=heads[int(k>=1143)]
 for (x,l,r,z),img in zip(marks,[a,b,c]):sheet[80:848,x:x+960]=img
 sheet[848:]=bottom
 cv2.putText(sheet,'%.2f / 39.10 s'%(k/30),(W-322,895),cv2.FONT_HERSHEY_DUPLEX,1.07,(224,235,238),2,cv2.LINE_AA)
 cv2.line(sheet,(490,885),(W-365,885),(76,80,68),6,cv2.LINE_AA)
 pos=round(490+(W-855)*k/1172)
 cv2.line(sheet,(490,885),(pos,885),(181,214,112),6,cv2.LINE_AA)
 cv2.circle(sheet,(pos,885),8,(190,237,156),-1,cv2.LINE_AA)
 return sheet
