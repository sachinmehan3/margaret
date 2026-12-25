# Her clothes and glasses, matched to the drawings: cream blouse with a round collar, open purple cardigan, thin round glasses.
# Cloth is cut from a copy of her own surface, so it always fits.
import math
def top_half():
    o=B0.copy(); o.data=B0.data.copy(); bpy.context.collection.objects.link(o); x,y,z=pts(o.data).T
    t=(z-1.255)+.35*(.03-y); crop(o,(z>.93)&(z<1.31)&(np.abs(x)<.42)&(t<.055)); return o
def baked(o,kind,**k):
    m=o.modifiers.new("m",kind)
    for a,b in k.items(): setattr(m,a,b)
    e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()); n=bpy.data.meshes.new_from_object(e); o.modifiers.clear(); o.data=n; return o
def cut(o,field):
    """Keep the part where the field is above zero, with a smooth edge exactly along zero."""
    b=bmesh.new(); b.from_mesh(o.data); f={v:field(v.co) for v in b.verts}; new=[]
    for e in list(b.edges):
        p,q=e.verts; fp,fq=f[p],f[q]
        if (fp>0)!=(fq>0) and abs(fp-fq)>1e-9: _,v=bmesh.utils.edge_split(e,p,min(.98,max(.02,fp/(fp-fq)))); f[v]=0; new.append(v)
    bmesh.ops.connect_verts(b,verts=new); s=set(new); bmesh.ops.delete(b,geom=[v for v in b.verts if v not in s and f[v]<=0],context="VERTS"); bmesh.ops.triangulate(b,faces=[g for g in b.faces if len(g.verts)>4]); b.normal_update(); b.to_mesh(o.data); b.free(); return o
def puff(o,by):
    v=pts(o.data); n=np.empty(len(v)*3); o.data.vertices.foreach_get("normal",n); setpts(o.data,v+n.reshape(-1,3)*(by(v)[:,None] if callable(by) else by)); return o
AX=.045; rho=lambda c:math.hypot(c.x,c.y-AX)
S1=baked(top_half(),"SUBSURF",levels=1,render_levels=1); S2=baked(top_half(),"SUBSURF",levels=2,render_levels=2)
def copy(o,name): c=o.copy(); c.data=o.data.copy(); c.name=name; bpy.context.collection.objects.link(c); return c
blouse=puff(cut(copy(S1,"blouse"),lambda c:rho(c)-.064),.005)
P2=pts(S2.data); r2=np.hypot(P2[:,0],P2[:,1]-AX); necks=P2[(np.abs(r2-.064)<.004)&(P2[:,2]>1.18)]; an=np.arctan2(necks[:,0],necks[:,1]-AX); G_=np.linspace(-np.pi,np.pi,361)[:-1]
kw=np.exp(-((np.angle(np.exp(1j*(G_[:,None]-an[None]))))/.16)**2); necks=(kw@necks)/kw.sum(1,keepdims=True); near=lambda c:float(np.sqrt(((necks-np.array(c))**2).sum(1).min()))
def lobes(c): return min(rho(c)-.0635,.040-near(c)-(max(0,(.034-abs(c.x))/.034)**2*.036 if c.y<AX else 0)) if c.z>1.10 else -1
collar=cut(copy(S2,"collar"),lobes); collar=puff(collar,lambda v:.008+.011*step(np.hypot(v[:,0],v[:,1]-AX),.066,.092)); baked(collar,"SOLIDIFY",thickness=.0028,offset=1)
xo=lambda z:.020+.064*max(0,min(1,(z-1.05)/.20))**1.15
opening=lambda c:(abs(c.x)-xo(c.z)) if c.y<AX else rho(c)-.092
cardi=puff(cut(copy(S1,"cardigan"),opening),.0105); baked(cardi,"SOLIDIFY",thickness=.0045,offset=1)
band=puff(cut(copy(S2,"band"),lambda c:min(opening(c),.014-opening(c))),.0125); baked(band,"SOLIDIFY",thickness=.0050,offset=1)
for o in (S1,S2): bpy.data.objects.remove(o)
def solid(name,parts):
    """A mesh from tubes (list of points, radius, closed) and discs."""
    V_,F_=[],[]
    for P,r,closed in parts:
        P=[Vector(p) for p in P]; n=len(P); k=10; s0=len(V_)
        for i in range(n):
            t=((P[(i+1)%n]-P[i-1]) if closed else (P[min(n-1,i+1)]-P[max(0,i-1)])).normalized(); a=t.cross(Vector((0,1,0) if closed else (.03,.02,1))).normalized(); c=t.cross(a)
            for j in range(k): q=2*math.pi*j/k; V_.append(P[i]+r*(math.cos(q)*a+math.sin(q)*c))
        for i in range(n if closed else n-1):
            for j in range(k): F_.append((s0+i*k+j,s0+i*k+(j+1)%k,s0+(i+1)%n*k+(j+1)%k,s0+(i+1)%n*k+j))
        if not closed: F_.append(tuple(s0+j for j in range(k))[::-1]); F_.append(tuple(s0+(n-1)*k+j for j in range(k)))
    m=bpy.data.meshes.new(name); m.from_pydata(V_,[],F_); b=bmesh.new(); b.from_mesh(m); bmesh.ops.recalc_face_normals(b,faces=b.faces); b.to_mesh(m); b.free(); o=bpy.data.objects.new(name,m); bpy.context.collection.objects.link(o); return o
CX,CZ,RR=.0575,1.4225,.0375; lens_y=lambda x:-.1285+(abs(x)-.0195)*.21
def bez(a,b,c,n=10): a,b,c=map(Vector,(a,b,c)); return [a*(1-t)**2+b*2*t*(1-t)+c*t*t for t in (i/(n-1) for i in range(n))]
parts=[]
for s in (1,-1):
    ring=[(s*(CX+RR*math.cos(q)),lens_y(CX+RR*math.cos(q)),CZ+RR*math.sin(q)) for q in (2*math.pi*i/56 for i in range(56))]; parts.append((ring,.00165,True))
    h=(s*(CX+RR*.965),lens_y(CX+RR*.965),CZ+RR*.26); parts.append((bez(h,(s*.104,lens_y(.104)-.001,CZ+.0105),(s*.108,-.095,1.4335),8)+bez((s*.108,-.090,1.434),(s*.116,-.03,1.4395),(s*.128,.030,1.442),12)[1:],.0015,False))
i_=CX-RR*.97; parts.append((bez((i_,lens_y(i_),CZ+RR*.24),(0,-.1385,CZ+RR*.24+.017),(-i_,lens_y(i_),CZ+RR*.24),14),.0016,False)); glasses=solid("glasses",parts)
def disc(name,L):
    V_,F_=[],[]
    for c,r,f in L:
        s0=len(V_); V_.append(f(*c)); V_+= [f(c[0]+r*math.cos(2*math.pi*i/28),c[1]+r*math.sin(2*math.pi*i/28)) for i in range(28)]; F_+=[(s0,s0+1+(i+1)%28,s0+1+i) for i in range(28)]
    m=bpy.data.meshes.new(name); m.from_pydata(V_,[],F_); b=bmesh.new(); b.from_mesh(m); bmesh.ops.recalc_face_normals(b,faces=b.faces); b.to_mesh(m); b.free(); o=bpy.data.objects.new(name,m); bpy.context.collection.objects.link(o); return o
lens=disc("lens",[((s*CX,CZ),RR-.0008,lambda a,b:(a,lens_y(a),b)) for s in (1,-1)])
def chest(z): q=(np.abs(V[:,0])<.012)&(np.abs(V[:,2]-z)<.012)&(V[:,1]<.03); return V[q,1].min()
bb=bmesh.new()
for z in (1.185,1.13,1.075): bmesh.ops.create_uvsphere(bb,u_segments=20,v_segments=12,radius=1,matrix=Matrix.LocRotScale(Vector((0,chest(z)-.0065,z)),Matrix.Rotation(math.radians(22),3,"X"),Vector((.0060,.0026,.0060))))
me=bpy.data.meshes.new("buttons"); bb.to_mesh(me); bb.free(); buttons=bpy.data.objects.new("buttons",me); bpy.context.collection.objects.link(buttons)
# --- knitting: a small tile of V stitches, repeated over the cardigan
n=192; u,w=np.meshgrid(np.arange(n)/n,np.arange(n)/n); a=np.abs((u*4)%1-.5)*2; b_=(w*6+a*.55)%1; hgt=np.sqrt(np.clip(1-(2*a-1)**2,0,1))*(.45+.55*np.sin(np.pi*b_))
gx=np.roll(hgt,-1,1)-np.roll(hgt,1,1); gy=np.roll(hgt,-1,0)-np.roll(hgt,1,0); N_=np.dstack([-gx*3.2,-gy*3.2,np.ones_like(hgt)]); N_/=np.linalg.norm(N_,axis=2,keepdims=True)
knit=bpy.data.images.new("knit",n,n,is_data=True); knit.pixels.foreach_set(np.dstack([N_*.5+.5,np.ones_like(hgt)]).astype(np.float32).ravel()); knit.pack()
def flat_uv(o,size):
    for l in list(o.data.uv_layers): o.data.uv_layers.remove(l)
    l=o.data.uv_layers.new(name="uv"); v=pts(o.data); ix=np.empty(len(o.data.loops),int); o.data.loops.foreach_get("vertex_index",ix); l.data.foreach_set("uv",np.c_[v[ix,0]/size,(v[ix,2]-.35*v[ix,1])/size].astype(np.float32).ravel())
flat_uv(cardi,.034); flat_uv(band,.026)
