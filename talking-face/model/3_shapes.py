# Works out her face shapes as point movements. Units are metres. Front of the face is -y.
import os,numpy as np
HOME=os.path.join(os.path.dirname(os.path.abspath(__file__)),"")
from scipy.sparse import coo_matrix,diags
from scipy.sparse.linalg import spsolve
from scipy.sparse.csgraph import dijkstra
d=np.load(HOME+"mesh.npz"); V=d["body"]; E=d["body_e"]; n=len(V); L=np.linalg.norm(V[E[:,0]]-V[E[:,1]],axis=1)
G=coo_matrix((np.r_[L,L],(np.r_[E[:,0],E[:,1]],np.r_[E[:,1],E[:,0]])),(n,n)).tocsr(); x,y,z=V.T
near=lambda p:int(np.argmin(((V-p)**2).sum(1)))
chin,lip=near((0,-.122,1.32)),near((0,-.124,1.362)); D=dijkstra(G,indices=[chin,lip],limit=.3); lower=D[0]<D[1]
SEAM=1.3455; CORNER=.0395; FRONT=y<-.085
lipstrip=lower&(np.abs(x)<.0392)&(y<-.088)&(z>1.3325)&(z<1.352)      # the lower lip itself hangs in a curve from corner to corner
hangs=np.clip(1-(x/.0398)**2,0,1)**.62
one=(lower&(np.abs(x)<.030)&FRONT&(z>1.288)&(z<1.322))|lipstrip
zero=(~lower&(np.abs(x)<.05)&(z>1.345)&(y<-.02))|(z>1.395)|(z<1.225)|(y>.045)
w=1/np.maximum(L,1e-4); A=coo_matrix((np.r_[w,w],(np.r_[E[:,0],E[:,1]],np.r_[E[:,1],E[:,0]])),(n,n)).tocsr(); Lap=diags(np.asarray(A.sum(1)).ravel())-A
B=Lap; fix=one|zero; W=np.where(lipstrip,hangs,np.where(one,1.,0.)); f=~fix; W[f]=spsolve(B[f][:,f].tocsc(),-B[f][:,fix]@W[fix])
S=diags(1/np.asarray(A.sum(1)).ravel())@A
lipzone=(np.abs(z-SEAM)<.012)&(np.abs(x)<.034)&FRONT      # keep the two lips cleanly apart
for _ in range(12): q=S@W; W=np.where(lipzone|lipstrip,W,.5*W+.5*q)
W=np.clip(W,0,1); T=lower.astype(float)       # T: which lip a point belongs to, softened away from the mouth itself
for _ in range(12): q=S@T; T=np.where((np.abs(z-SEAM)<.012)&(np.abs(x)<.0385)&FRONT,T,.5*T+.5*q)
def spin(P,w,deg,c=(.02,1.395)):
    a=np.radians(deg)*w; dy,dz=P[:,1]-c[0],P[:,2]-c[1]; o=P.copy(); o[:,1]=c[0]+dy*np.cos(a)-dz*np.sin(a); o[:,2]=c[1]+dy*np.sin(a)+dz*np.cos(a); return o-P
JAW=20
def ell(ax,up,dn,cz=SEAM): dz=z-cz; return np.sqrt((x/ax)**2+(np.where(dz>0,dz/up,dz/dn))**2)
inside=y>-.03
def fall(e): return np.where(inside,0,np.exp(-(np.maximum(0,e-.35)*1.75)**2))
lo,up=T,1-T; hump=np.clip(1-(x/CORNER)**2,0,1); bow=hump**.6; edge=np.exp(-((z-SEAM)/.011)**2)
def jawOpen():
    m=spin(V,W,JAW); m[:,2]+=.004*up*hump*np.exp(-((z-SEAM)/.012)**2)*(y<-.09); corner=np.exp(-(((np.abs(x)-CORNER)/.016)**2+((z-SEAM)/.016)**2))*(y<-.06); m[:,0]-=np.sign(x)*.005*corner; return m
# How far forward the lips sit at each distance from the middle. A narrowing mouth slides along this curve, around the teeth.
_l=(np.abs(z-SEAM)<.007)&(np.abs(x)<.075)&(y<np.interp(np.abs(x),[0,.04,.075],[-.121,-.094,-.05])); _q=np.polyfit(x[_l]**2,y[_l],3); prof=lambda t:np.polyval(_q,np.minimum(np.abs(t),.075)**2)
def narrow(amount,push,wide,g):
    m=np.zeros_like(V); m[:,0]=-amount*x*g; m[:,1]=(prof(x+m[:,0])-prof(x))*np.exp(-((z-SEAM)/.045)**2)-push*np.exp(-(x/wide)**2)*g; return m
def pucker():
    g=fall(ell(.080,.030,.045)); m=narrow(.56,.013,.05,g); m[:,2]=(z-SEAM)*1.0*np.exp(-((z-SEAM)/.013)**2)*bow*g; m[:,1]-=.0045*np.exp(-((np.abs(z-SEAM)-.004)/.005)**2)*hump*g; return m
def funnel():
    g=fall(ell(.080,.030,.045)); m=narrow(.40,.012,.05,g); m[:,2]=(.0048*up-.0075*lo)*bow*np.exp(-((z-SEAM)/.02)**2)*g; return m
R={}
# Where the teeth sit at rest. In real talking you mostly see the edge of the top teeth, and hardly any of the bottom ones.
for t,dy,dz,k in (("upper_teeth",.0040,.0030,.94),("lower_teeth",.0085,-.0135,.78),("tongue",.0040,-.0080,.92)):
    P=d[t]; R[t+":BASE"]=np.c_[(k-1)*P[:,0],np.full(len(P),dy),np.full(len(P),dz)]
for k,f_ in (("jawOpen",jawOpen),("mouthPucker",pucker),("mouthFunnel",funnel)): R["body:"+k]=f_()
for t in ("lower_teeth","tongue"): P=d[t]; R[t+":jawOpen"]=spin(P,np.ones(len(P))*(1 if t=="lower_teeth" else .85),JAW)
for t in ("lower_teeth","upper_teeth","tongue"):   # the teeth shrink back a touch behind pursed lips
    P=d[t]; q=np.zeros_like(P); q[:,1]=.0045; q[:,0]=-.10*P[:,0]; q[:,2]=.0055 if t=="upper_teeth" else 0; R[t+":mouthPucker"]=q; R[t+":mouthFunnel"]=q*.7
exec(open(HOME+"more_shapes.py").read())
np.savez(HOME+"shapes.npz",W=W,**R)
if __name__=="__main__":
    print("lip curve, mm:",[(k,round(1000*float(prof(k/1000)))) for k in (0,10,20,30,40,55)])
    print("lower points",int(one.sum()),"held still",int(fix.sum()-one.sum())); c=near((CORNER,-.10,SEAM)); print("corner",V[c].round(4),"pull",W[c].round(2)); m=R["body:jawOpen"]
    for nme,p in (("lower lip",(0,-.124,1.341)),("chin",(0,-.12,1.30)),("upper lip",(0,-.126,1.352)),("cheek",(.08,-.05,1.36)),("under chin",(0,-.07,1.29)),("neck",(0,-.02,1.25))): i=near(p); print(f"{nme:11} pull {W[i]:.2f} moves {np.linalg.norm(m[i])*1000:.0f} mm")
