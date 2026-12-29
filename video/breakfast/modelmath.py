import math
from math import *
f=856;D=.895;cx=504;cy=384;angle=radians(59)
co=cos(angle);si=sin(angle)
def uv(x,y,z):
 d=D+y*co-z*si
 return (cx+x*f/d,cy-f*(y*si+z*co)/d)
def pp(u,v,z=0):
 t=(cy-v)/f
 y=(t*(D-z*si)-z*co)/(si-t*co)
 x=(u-cx)*(D+co*y-z*si)/f
 return [x,y,z]
if __name__=='__main__':
 for u,v,z in [(612,219,.18),(600,44,.18),(538,542,.01),(406,219,0),(393,168,.128),(265,271,0),(169,125,.21),(851,170,0),(908,336,0),(126,0,0),(895,0,0),(825,260,0),(696,219,.18),(525,219,.18),(529,43,.18),(678,43,.18),(739,252,0),(842,252,0)]:
  x,y,z=pp(u,v,z);print(u,v,round(x,4),round(y,4),z,'foot',*map(lambda a:round(a,1),uv(x,y,0)),'scale',round(f/(D+co*y-si*z)))
