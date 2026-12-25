# The rest of her face. Left means her own left, which is +x.
from collections import deque,defaultdict
def G(a,w): return np.exp(-(a/w)**2)
def step(a,lo_,hi_): t=np.clip((a-lo_)/(hi_-lo_),0,1); return t*t*(3-2*t)
def half(P,s): return step(s*P[:,0],-.010,.010)
def put(k,m,part="body"): R[part+":"+k]=m
def zero(P): return np.zeros_like(P)
front=step(-y,.045,.075)
# --- lips
lipin=G(z-SEAM,.0055)*(np.abs(x)<.05)*(y<-.075)          # the edges that touch
def lips(dz_up=0,dz_lo=0,dy_up=0,dy_lo=0,h=.011,shape=None):
    b=bow if shape is None else shape; g=np.exp(-((z-SEAM)/h)**2)*(y<-.07)*(np.abs(x)<.055); m=zero(V); m[:,2]=(dz_up*up+dz_lo*lo)*b*g; m[:,1]=(dy_up*up+dy_lo*lo)*b*g; return m
soft=np.clip(1-(np.abs(x)/.048)**2,0,1)**.7
put("mouthRollLower",lips(dz_lo=.0040,dy_lo=.0065,shape=soft)); put("mouthRollUpper",lips(dz_up=-.0030,dy_up=.0050,shape=soft))
put("mouthShrugLower",lips(dz_lo=.0035,dz_up=.0030,dy_lo=-.0025,h=.018,shape=soft)); put("mouthShrugUpper",lips(dz_up=.0035,dy_up=-.0015,h=.016,shape=soft))
def corners(out,rise,wide=.020,tall=.019,drop=0):
    """Pulls one corner of the mouth along the cheek."""
    ax=np.abs(x); g=G(ax-CORNER,wide)*G(z-SEAM,tall)*front; ramp=step(ax,.004,.036)*(1-step(ax,.052,.085))*G(z-SEAM,.016)*front; g=np.maximum(g,ramp)
    m=zero(V); m[:,0]=np.sign(x)*out*g; m[:,2]=rise*g-drop*G(x,.02)*G(z-SEAM,.012)*front; m[:,1]=(prof(ax+out*g)-prof(ax))*G(z-SEAM,.05)*g**.5; return m
cheek=lambda s:G(s*x-.062,.024)*G(z-1.385,.020)*front
for n_,s_ in (("Left",1),("Right",-1)):
    h=half(V,s_)[:,None]
    put("mouthStretch"+n_,corners(.0085,-.0010)*h)
    m=corners(.0085,.0100,drop=.0015); c_=cheek(s_); m=m*h; m[:,2]+=.0045*c_; m[:,1]-=.0035*c_; put("mouthSmile"+n_,m)
    put("mouthFrown"+n_,corners(.0010,-.0085,drop=-.0015)*h)
    put("mouthDimple"+n_,corners(.0040,.0015,wide=.013,tall=.013)*h)
    put("mouthPress"+n_,lips(dz_up=-.0014,dz_lo=.0016,dy_up=.0026,dy_lo=.0026,shape=soft)*h)
    put("mouthLowerDown"+n_,lips(dz_lo=-.0070,dy_lo=.0005,h=.016)*h)
    m=lips(dz_up=.0062,h=.015); w_=G(s_*x-.022,.018)*G(z-1.362,.012)*front*(1-T); m=m*h; m[:,2]+=.0018*w_; put("mouthUpperUp"+n_,m)
    c_=cheek(s_); m=zero(V); m[:,2]=.0055*c_; m[:,1]=-.0040*c_; put("cheekSquint"+n_,m)
    g=G(s_*x-.019,.012)*G(z-1.376,.011)*front; m=zero(V); m[:,2]=.0042*g+.0022*G(s_*x-.02,.016)*G(z-1.356,.009)*front*up; m[:,0]=s_*.0012*g; put("noseSneer"+n_,m)
R["body:BASE"]=.45*(R["body:mouthPressLeft"]+R["body:mouthPressRight"])+.42*(R["body:mouthFrownLeft"]+R["body:mouthFrownRight"])   # she was made with parted lips and a slight smile: close them and level the mouth, so every mood starts from neutral
m=zero(V); g=fall(ell(.075,.040,.050)); m[:,0]=.009*g; m[:,1]=(prof(x+.009*g)-prof(x))*g; put("mouthLeft",m); m=m.copy(); m[:,0]=-.009*g; m[:,1]=(prof(x-.009*g)-prof(x))*g; put("mouthRight",m)
c_=(G(x-.056,.022)+G(x+.056,.022))*G(z-1.348,.022)*front; m=zero(V); m[:,0]=np.sign(x)*.007*c_; m[:,1]=-.007*c_; put("cheekPuff",m)
# --- brows: the same movement for the skin and for the brow itself
def brows(P):
    px,py,pz=P.T; ax=np.abs(px); f=step(-py,.02,.06)*np.where(pz>1.476,G(pz-1.476,.034),G(pz-1.476,.0135)); o={}
    inner=1-step(ax,.022,.066); outer=step(ax,.036,.078)*(1-step(ax,.090,.115)); allb=1-step(ax,.080,.108)
    for n_,s_ in (("Left",1),("Right",-1)):
        h=half(P,s_); m=zero(P); m[:,2]=-(.0035+.0095*inner)*f*allb*h; m[:,0]=-s_*.0050*f*inner*h; m[:,1]=-.0012*f*allb*h; o["browDown"+n_]=m
        m=zero(P); m[:,2]=.0085*f*outer*h; o["browOuterUp"+n_]=m
    m=zero(P); m[:,2]=.0105*f*inner; o["browInnerUp"]=m; return o
for part,P in (("body",V),("eyebrow",d["eyebrow"])):
    for k,m in brows(P).items(): put(k,m,part)
# --- eyelids: every ring of points rolls around the eyeball
EYE=np.array([.0561,-.0850,1.4294]); BALL=.0254; N=defaultdict(list)
for a_,b_ in E: N[a_].append(b_); N[b_].append(a_)
rim=np.load(HOME+"extra.npz")["edge"]; EDGE=3; LAST=11
def polar(P,c): return np.arctan2(P[:,2]-c[2],-(P[:,1]-c[1])),np.hypot(P[:,1]-c[1],P[:,2]-c[2])
def lids(s):
    c=EYE*[s,1,1]; ring={i:0 for i in np.where(rim)[0] if np.linalg.norm(V[i]-c)<.045}; par={i:i for i in ring}; Q=deque(ring)
    while Q:
        i=Q.popleft()
        if ring[i]>=LAST: continue
        for j in N[i]:
            if j not in ring: ring[j]=ring[i]+1; par[j]=i; Q.append(j)
    I=np.array(list(ring)); K=np.array([ring[i] for i in I]); root={}
    for i in I:                                    # the point on the visible lid edge that each one belongs to
        j=i
        while ring[j]>EDGE: j=par[j]
        root[i]=j
    inner={root[i]:i for i in I if ring[i]==EDGE}
    for i in I:
        if ring[i]<EDGE: root[i]=min((j for j in I[K==EDGE]),key=lambda j:np.linalg.norm(V[j]-V[i]))
    e=I[K==EDGE]; ph,_=polar(V[e],c); q=s*(V[e,0]-c[0]); L_,R_=q.min(),q.max(); a0,a1=ph[q.argmin()],ph[q.argmax()]; line=lambda t:a0+(a1-a0)*(t-L_)/(R_-L_); top=ph>line(q)
    o=np.argsort(q); tq,tp=q[o][top[o]],ph[o][top[o]]; bq,bp=q[o][~top[o]],ph[o][~top[o]]
    tq,tp=np.r_[L_,tq,R_],np.r_[a0,tp,a1]; bq,bp=np.r_[L_,bq,R_],np.r_[a0,bp,a1]; k_=np.r_[True,np.diff(tq)>1e-6]; tq,tp=tq[k_],tp[k_]; k_=np.r_[True,np.diff(bq)>1e-6]; bq,bp=bq[k_],bp[k_]
    return dict(c=c,I=I,K=K,root=np.array([root[i] for i in I]),top=dict(zip(e,top)),hi=lambda t:np.interp(t,tq,tp),lo=lambda t:np.interp(t,bq,bp),s=s)
def roll(P,c,ang,clear=1.035):
    """Turn points around the eyeball by an angle each, never letting them sink into it."""
    p,rho=polar(P,c); p=p+ang; o=P.copy(); o[:,1]=c[1]-rho*np.cos(p); o[:,2]=c[2]+rho*np.sin(p); q=o-c; D_=np.linalg.norm(q,axis=1); D0=np.linalg.norm(P-c,axis=1); need=np.minimum(np.maximum(D0,clear*BALL),1e9); near=(D_<need)&(D0<1.3*BALL)&(D0>.93*BALL); q[near]*=(need/D_)[near][:,None]; return c+q
eyes_={}
for n_,s_ in (("Left",1),("Right",-1)):
    Z=lids(s_); eyes_[n_]=Z; c,I,K,root=Z["c"],Z["I"],Z["K"],Z["root"]; t=s_*(V[root,0]-c[0]); hi,lo_=Z["hi"](t),Z["lo"](t); gap=hi-lo_; isup=np.array([Z["top"][j] for j in root])
    w=np.where(K<=EDGE,1,1-step(K,EDGE,LAST)); wl=np.where(K<=EDGE,1,1-step(K,EDGE,LAST-1)); L=d["eyelashes"]; mine=L[:,0]*s_>0; tl=s_*(L[:,0]-c[0]); gl=np.maximum(0,Z["hi"](tl)-Z["lo"](tl))
    def lid(name,upper,lower,both_=False):
        """upper and lower: how much of the opening each lid covers. Below zero opens wider."""
        def at(f):
            a=np.where(isup,-upper*f*gap*w,lower*f*gap*wl); m=zero(V); m[I]=roll(V[I],c,a)-V[I]; l=zero(L); l[mine]=(roll(L,c,-upper*f*gl,1.045)-L)[mine]; return m,l
        m,l=at(1); put(name,m); put(name,l,"eyelashes")
        if both_:                                  # halfway positions, because a straight line from open to shut would cut through the eyeball
            a_,b_=at(.5); put(name+"_half",a_-m/2); put(name+"_half",b_-l/2,"eyelashes")
    lid("eyeBlink"+n_,.86,.14,True); lid("eyeSquint"+n_,.16,.24); lid("eyeWide"+n_,-.22,-.05)
    # mood lids: the upper lid comes down more at the inner corner (anger) or the outer corner (sadness), and the lower lid rises (a smile, suspicion)
    out_=step(t,-.016,.018); outl=step(tl,-.016,.018)
    for nm,ub,ul,low in (("lidInner",.52*(1-out_)+.06*out_,.52*(1-outl)+.06*outl,0),("lidOuter",.06*(1-out_)+.52*out_,.06*(1-outl)+.52*outl,0),("lidLower",0*out_,0*outl,.34)):
        ang=np.where(isup,-ub*gap*w,low*gap*wl); m=zero(V); m[I]=roll(V[I],c,ang)-V[I]; l=zero(L); l[mine]=(roll(L,c,-ul*gl,1.045)-L)[mine]; put(nm+n_,m); put(nm+n_,l,"eyelashes")
    # looking around: the eyeball turns, up to 28 degrees
    for part in ("eyeball","cornea"):
        P=d[part]; m_=P[:,0]*s_>0
        for look,(ax_,deg) in dict(eyeLookUp=(0,26),eyeLookDown=(0,-26),eyeLookOut=(2,s_*28),eyeLookIn=(2,-s_*28)).items():
            a=np.radians(deg); q=P-c; o=q.copy()
            if ax_==0: o[:,1]=q[:,1]*np.cos(-a)-q[:,2]*np.sin(-a); o[:,2]=q[:,1]*np.sin(-a)+q[:,2]*np.cos(-a)
            else: o[:,0]=q[:,0]*np.cos(a)-q[:,1]*np.sin(a); o[:,1]=q[:,0]*np.sin(a)+q[:,1]*np.cos(a)
            m=zero(P); m[m_]=(o-q)[m_]; put(look+n_,m,part)
