# Run in Blender on the downloaded model. Adds the shapes, skeleton, clothes and colours, then saves margaret.glb.
import bpy,bmesh,json,os,numpy as np
from mathutils import Matrix,Vector
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),"")
Q=np.load(D+"shapes.npz"); K=json.load(open(D+"skeleton.json"))["bones"]; ob=lambda n:bpy.data.objects["GEO-"+n]
for o in list(bpy.data.objects):
    if o.type!="MESH" or o.name=="GEO-underwear": bpy.data.objects.remove(o); continue
    o.animation_data_clear(); o.data.animation_data_clear(); o.modifiers.clear()
co=ob("cornea"); co.data.transform(co.matrix_world); co.matrix_world=Matrix.Identity(4)
def step(a,l,h): t=np.clip((a-l)/(h-l),0,1); return t*t*(3-2*t)
def pts(m): v=np.empty(len(m.vertices)*3); m.vertices.foreach_get("co",v); return v.reshape(-1,3)
def setpts(m,v): m.vertices.foreach_set("co",v.astype(np.float32).ravel()); m.update()
# only the top half is ever seen
B=ob("body"); V=pts(B.data); keep=(V[:,2]>.93)&(np.abs(V[:,0])<.42)
def crop(o,keep):
    b=bmesh.new(); b.from_mesh(o.data); b.verts.ensure_lookup_table(); bmesh.ops.delete(b,geom=[v for v,k in zip(b.verts,keep) if not k],context="VERTS"); b.to_mesh(o.data); b.free()
B0=B.copy(); B0.data=B.data.copy(); bpy.context.collection.objects.link(B0); exec(open(D+"outfit.py").read()); bpy.data.objects.remove(B0)
crop(B,keep)
def base(name,m):
    k=name+":BASE"
    if k in Q.files: d=Q[k]; d=d[keep] if name=="body" else d; setpts(m,pts(m)+d)
def keys(name):
    o=ob(name); base(name,o.data); L=[k for k in Q.files if k.startswith(name+":") and not k.endswith(":BASE")]
    if not L: return
    v=pts(o.data); o.shape_key_add(name="Basis")
    for k in L: d=Q[k]; d=d[keep] if name=="body" else d; o.shape_key_add(name=k.split(":")[1],from_mix=False).data.foreach_set("co",(v+d).astype(np.float32).ravel())
for n in ("body","eyeball","cornea","eyebrow","eyelashes","lower_teeth","upper_teeth","tongue"): keys(n)
# --- skeleton: the sample's layout and directions, at her positions
P=dict(Hips=(0,.03,.90),Spine=(0,.035,.98),Spine1=(0,.045,1.05),Spine2=(0,.055,1.13),Neck=(0,.055,1.25),Head=(0,.030,1.325),LeftEye=(.0561,-.085,1.4294),LeftShoulder=(.035,.065,1.205),LeftArm=(.160,.065,1.185),LeftForeArm=(.42,.052,1.075),LeftHand=(.62,.025,.990))
P.update({k.replace("Left","Right"):(-v[0],v[1],v[2]) for k,v in P.items() if k.startswith("Left")})
inv=Matrix(((1,0,0,0),(0,0,-1,0),(0,1,0,0),(0,0,0,1))); rest={n:inv@Matrix(np.array(b["m"]).reshape(4,4).T.tolist()) for n,b in K.items()}
order=[]; 
def add(n):
    if n in order: return
    p=K[n]["p"]
    if p in K: add(p)
    order.append(n)
for n in K: add(n)
new={}
for n in order:
    M=rest[n].copy(); q=M.to_quaternion(); side=next((s for s in("Left","Right") if n.startswith(s)),None); arm=side and any(t in n for t in("Arm","Hand"))
    if arm:
        a,b=Vector(P[side+"Arm"]),Vector(P[side+"Hand"]); q=(q@Vector((0,1,0))).rotation_difference((b-a).normalized())@q
    if n in P: h=Vector(P[n])
    else: p=K[n]["p"]; h=(new[p].translation+new[p].to_quaternion()@(rest[p].inverted()@rest[n]).translation*.85) if p in new else M.translation
    new[n]=Matrix.LocRotScale(h,q,None)
A=bpy.data.armatures.new("Armature"); R=bpy.data.objects.new("Armature",A); bpy.context.collection.objects.link(R); bpy.context.view_layer.objects.active=R; bpy.ops.object.mode_set(mode="EDIT")
for n in order: e=A.edit_bones.new(n); e.head=(0,0,0); e.tail=(0,.05,0); e.matrix=new[n]; e.length=.05
for n in order:
    if K[n]["p"] in K: A.edit_bones[n].parent=A.edit_bones[K[n]["p"]]
bpy.ops.object.mode_set(mode="OBJECT")
def bind(o,W):
    o.parent=R; o.modifiers.new("Armature","ARMATURE").object=R
    for n,w in W.items():
        g=o.vertex_groups.new(name=n)
        if np.isscalar(w): g.add(range(len(o.data.vertices)),w,"REPLACE")
        else:
            for i in np.where(w>.004)[0]: g.add([int(i)],float(w[i]),"REPLACE")
def skin(o):
    x,y,z=pts(o.data).T; ax=np.abs(x); t=(z-1.255)+.35*(.03-y); far=step(ax,.12,.17)*(z<1.27); head=step(t,.010,.070)*(1-far); neck=(1-head)*step(t,-.045,.005)*(1-step(ax,.07,.12)); left=1-head-neck
    fore=step(ax,.38,.46); arm=step(ax,.125,.20)*np.where(z<1.02,step(ax,.17,.20),1); sh=step(ax,.05,.12)*step(z,1.10,1.19)*.7; W=dict(Head=head,Neck=neck); trunk=left*(1-arm); s2=step(z,1.04,1.12); W["Spine2"]=trunk*(1-sh)*s2; W["Spine1"]=trunk*(1-sh)*(1-s2)
    for s,h in(("Left",x>=0),("Right",x<0)): W[s+"Shoulder"]=trunk*sh*h; W[s+"Arm"]=left*arm*(1-fore)*h; W[s+"ForeArm"]=left*arm*fore*h
    return W
bind(B,skin(B))
for o in (blouse,collar,cardi,band,buttons): bind(o,skin(o))
for o in (glasses,lens): bind(o,{"Head":1.0})
for n in ("eyeball","cornea","eyebrow","eyelashes","lower_teeth","upper_teeth","tongue","hair"): bind(ob(n),{"Head":1.0})
# TalkingHead stands the lowest point on the floor, and she has no legs, so mark where her feet would be
f=bpy.data.meshes.new("floor"); f.from_pydata([(-.1,0,0),(.1,0,0),(0,.001,0)],[],[(0,1,2)]); F=bpy.data.objects.new("floor",f); bpy.context.collection.objects.link(F); bind(F,{"Hips":1.0})
# --- plain materials that a web page can draw
def mat(name,color=(1,1,1),rough=.6,tex=None,normal=None,alpha=1,strength=1):
    m=bpy.data.materials.new(name); m.use_nodes=True; t=m.node_tree; p=next(n for n in t.nodes if n.type=="BSDF_PRINCIPLED"); p.inputs["Base Color"].default_value=(*color,1); p.inputs["Roughness"].default_value=rough; p.inputs["Metallic"].default_value=0
    def pic(f,data=False,size=None):
        i=t.nodes.new("ShaderNodeTexImage"); i.image=bpy.data.images.load(f) if isinstance(f,str) else f
        if data: i.image.colorspace_settings.name="Non-Color"
        if size and i.image.size[0]>size: i.image.scale(size,size)
        return i.outputs[0]
    if tex: t.links.new(pic(tex),p.inputs["Base Color"])
    if normal: n=t.nodes.new("ShaderNodeNormalMap"); n.inputs[0].default_value=strength; t.links.new(pic(*normal),n.inputs["Color"]); t.links.new(n.outputs[0],p.inputs["Normal"])
    if alpha<1: p.inputs["Alpha"].default_value=alpha; m.surface_render_method="BLENDED"
    return m
I=bpy.data.images; S={"body":mat("skin",rough=.62,tex=D+"skin.jpg",normal=(I["old_female_body_mat_Normal.png"],True,2048)),"hair":mat("hair",rough=.55,tex=D+"hair.jpg",normal=(I["old_female_hair_mat_Normal.png"],True,1024)),"eyebrow":mat("brow",(.20,.185,.17),.8),"eyelashes":mat("lash",(.035,.028,.026),.7),
"eyeball":mat("eye",rough=.35,tex=I["eyeball_BaseColor.png"]),"cornea":mat("cornea",(0,0,0),.06,alpha=.02),"tongue":mat("tongue",(.27,.055,.05),.75)}; te=mat("teeth",rough=.35,tex=I["teeth_mat_BaseColor.png"]); S["lower_teeth"]=S["upper_teeth"]=te
for n,m in S.items(): o=ob(n); o.data.materials.clear(); o.data.materials.append(m); o.name=n; o.data.name=n
for o,m in ((blouse,mat("cotton",(.74,.63,.43),.9)),(collar,mat("collar",(.82,.73,.54),.9)),(cardi,mat("wool",(.078,.017,.058),.95,normal=(knit,True,None),strength=.9)),(band,mat("rib",(.055,.012,.041),.95,normal=(knit,True,None),strength=.9)),(glasses,mat("brass",(.33,.20,.07),.3)),(lens,mat("glass",(1,1,1),.1,alpha=.05)),(buttons,mat("button",(.55,.42,.25),.4))): o.data.materials.clear(); o.data.materials.append(m)
for o in bpy.data.objects:
    if o.type=="MESH": o.data.polygons.foreach_set("material_index",np.zeros(len(o.data.polygons),int)); o.data.polygons.foreach_set("use_smooth",np.ones(len(o.data.polygons),bool)); print(o.name,len(o.data.vertices),"points",len(o.data.shape_keys.key_blocks)-1 if o.data.shape_keys else 0,"shapes")
# A web page draws no shadows inside her mouth, so darken it here: the deeper, the darker
def shade(o,k):
    for a in list(o.data.color_attributes): o.data.color_attributes.remove(a)
    c=o.data.color_attributes.new("shade","FLOAT_COLOR","POINT"); k=np.asarray(k,float); c.data.foreach_set("color",np.c_[k,k,k,np.ones(len(k))].astype(np.float32).ravel()); o.data.color_attributes.active_color=c; o.data.color_attributes.render_color_index=0
for o in bpy.data.objects:
    if o.type=="MESH":
        for a in list(o.data.color_attributes): o.data.color_attributes.remove(a)
lipcurve=lambda t:np.interp(np.abs(t),[0,.01,.02,.03,.04,.055],[-.127,-.125,-.119,-.111,-.102,-.091])
x,y,z=pts(B.data).T; deep=y-lipcurve(x); inside=(np.abs(x)<.045)&(z>1.318)&(z<1.39)&(y<.015); shade(B,np.where(inside,1-.72*step(deep,.009,.036),1))
for n,far,a,b in (("upper_teeth",.12,.012,.040),("lower_teeth",.10,.010,.036),("tongue",.45,.006,.060)): x,y,z=pts(ob(n).data if "GEO-"+n in bpy.data.objects else bpy.data.objects[n].data).T; shade(bpy.data.objects[n],1-(1-far)*step(y-lipcurve(x),a,b))
bpy.ops.export_scene.gltf(export_vertex_color="ACTIVE",filepath=D+"margaret.glb",export_format="GLB",export_yup=True,export_apply=False,export_animations=False,export_morph=True,export_morph_normal=True,export_skins=True,export_image_format="JPEG",export_jpeg_quality=85,export_try_sparse_sk=True,export_cameras=False,export_lights=False)
