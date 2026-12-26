# Makes the copy visitors download: rounds the numbers inside margaret.glb to finer than the eye can see, then compresses it.
import gzip,json,os,struct,sys,numpy as np
HERE=os.path.dirname(os.path.abspath(__file__)); src=os.path.join(HERE,"..","margaret.glb"); out=os.path.join(HERE,"..","..","static","margaret","margaret.glb.gz")
b=bytearray(open(src,"rb").read()); n=struct.unpack("<I",b[12:16])[0]; g=json.loads(b[20:20+n]); base=28+n
STEP={"POSITION":2**-17,"NORMAL":2**-8,"TEXCOORD_0":2**-13,"WEIGHTS_0":2**-8}  # positions are in metres, so under a hundredth of a millimetre
SIZE={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}; done=set()
def tidy(view,offset,count,kind,step):
    if (view,offset) in done: return
    done.add((view,offset)); v=g["bufferViews"][view]; assert "byteStride" not in v; at=base+v.get("byteOffset",0)+offset; m=count*SIZE[kind]*4
    x=np.frombuffer(bytes(b[at:at+m]),np.float32); b[at:at+m]=(np.round(x/step)*step+0.0).astype(np.float32).tobytes()
def accessor(i,name):
    a=g["accessors"][i]
    if a["componentType"]!=5126 or name not in STEP: return
    if "bufferView" in a: tidy(a["bufferView"],a.get("byteOffset",0),a["count"],a["type"],STEP[name])
    if "sparse" in a: s=a["sparse"]; tidy(s["values"]["bufferView"],s["values"].get("byteOffset",0),s["count"],a["type"],STEP[name])
for m in g["meshes"]:
    for p in m["primitives"]:
        for name,i in p["attributes"].items(): accessor(i,name)
        for t in p.get("targets",[]):
            for name,i in t.items(): accessor(i,name)
small=gzip.compress(bytes(b),9,mtime=0); open(out,"wb").write(small); print(len(b),"->",len(small),"bytes")
