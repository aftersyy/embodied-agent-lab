from gripfit import *
def screws(d):
 x=gap(d)+.02565;z=reach_at(d)-.0465
 return np.array([[x,.010,z],[x-.014141,.010,z+.01685],[-x+.014141,.010,z+.01685],[-x,.010,z],[-.030141,.010,.10415],[-x+.013,.010,z+.0465],[0,.022,.061]])
def gap(d):
 return .030141-.02565+np.hypot(.040359,.037365)*np.cos(np.arctan2(.037365,.040359)-d)
def uvm(p):return np.stack(uv(*p.T),1)
if __name__=='__main__':
 s=json.load(open('grasp.json'));g=np.array(s['pos']);A=np.array(s['rot'])
 ss=json.load(open('fit.json'))['left'];d=np.array(ss['drive']);p,m,*_=fk(prep('left'),np.array(ss['q']))
 for i in [460,480,500,511,518,526,546,560,590,620,665,700,755,774,791,817]:
  u=uvm((p[i]+screws(d[i])@m[i].T)/scale)
  print(i,round(gap(d[i])*2000,1),u.round().astype(int).ravel(),project(g[i],A[i]).astype(int).ravel()[:4])
