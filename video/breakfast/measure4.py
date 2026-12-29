"""Visible pin centre, not object position. Manual read-off from 960x768 RGB. Index starts at 0."""
from follow import *
import csv
obs={470:(127.5,234.5),490:(142,218),510:(147,202),530:(103,175),550:(70,114),585:(173,73),610:(228,90),645:(265.5,75),680:(282,81.5),710:(261,68),735:(157.8,95.7),760:(136,179.5),780:(135.5,185.5),800:(148,197.5),820:(120,234)}
def read_pin(fn):
 j=json.load(open(fn));s=j['left']
 assert np.allclose(j['body'],body) and j['scale']==scale
 q=np.array(s['q'])
 p,m,pts,ax=fk(prep('left'),q)
 tip=np.array([screws(d)[3] for d in s['drive']])
 return uvm((p+np.einsum('ijk,ik->ij',m,tip))/scale)
if __name__=='__main__':
 times=list(obs.keys());gt=np.array(list(obs.values()))
 old,new=[read_pin(k)[times] for k in ['original.json','fit.json']]
 err=np.column_stack([np.linalg.norm(a-gt,axis=1) for a in (old,new)])
 table=np.column_stack([times,gt,old,new,err]).round(2)
 with open('pivots.csv','w',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['frame','ref_x','ref_y','before_x','before_y','after_x','after_y','before_px','after_px']);w.writerows(table)
 print(table.round().astype(int));print('Mean',err.mean(0),'Median',np.median(err,axis=0),'Max',err.max(0))
