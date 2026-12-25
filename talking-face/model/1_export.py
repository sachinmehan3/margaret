# Run in Blender on the downloaded model. Saves her points so the shapes can be worked out without Blender.
import bpy,bmesh,os,numpy as np
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),"")
o={}
for n in ("body","eyeball","cornea","eyebrow","eyelashes","hair","lower_teeth","upper_teeth","tongue"):
    b=bpy.data.objects["GEO-"+n]; m=b.data; v=np.empty(len(m.vertices)*3); m.vertices.foreach_get("co",v); M=np.array(b.matrix_world); o[n]=v.reshape(-1,3)@M[:3,:3].T+M[:3,3]
    e=np.empty(len(m.edges)*2,int); m.edges.foreach_get("vertices",e); o[n+"_e"]=e.reshape(-1,2)
np.savez(D+"mesh.npz",**o)
b=bmesh.new(); b.from_mesh(bpy.data.objects["GEO-body"].data); np.savez(D+"extra.npz",edge=np.array([v.is_boundary for v in b.verts]))
