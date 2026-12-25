# Paler skin and white hair. Run with the downloaded model's textures folder as the argument.
import sys,os,numpy as np
from PIL import Image
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),"")
Image.MAX_IMAGE_PIXELS=None
def tone(name,size,sat,gamma,mix,to,out):
    a=np.asarray(Image.open(os.path.join(sys.argv[1],name)).convert("RGB").resize((size,size),Image.LANCZOS),float)/255; g=a@np.array([.3,.6,.1])
    a=np.clip(g[...,None]+(a-g[...,None])*sat,0,1)**gamma; Image.fromarray((np.clip(a*(1-mix)+np.array(to)*mix,0,1)*255).astype("uint8")).save(D+out,quality=90)
tone("old_female_body_mat_BaseColor.png",2048,.68,.88,.10,(.93,.78,.69),"skin.jpg")
tone("old_female_hair_mat_BaseColor.png",1024,.25,.50,.45,(.97,.95,.91),"hair.jpg")
