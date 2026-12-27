"""Cubism Core bridge: evaluate actual MOC3 geometry, with no game process."""
import ctypes as c
import os
import sys
from pathlib import Path
class V2(c.Structure): _fields_=[('x',c.c_float),('y',c.c_float)]
class V4(c.Structure): _fields_=[('x',c.c_float),('y',c.c_float),('z',c.c_float),('w',c.c_float)]
P=c.POINTER

def folders():
 """Where files that are not part of the source may lie: beside the code, in the user's data folder, in the installed app."""
 from storage_paths import user_data_root
 return [Path(__file__).resolve().parent/'native',user_data_root()/'native',*(folder/'standalone/native' for folder in Path(sys.executable).resolve().parents[:4])]

def library(game=None):
 """Where Cubism Core is on this computer, or None. It is licensed separately and never part of the public source.

 STUDIO_CUBISM_CORE names the file itself. Windows takes the game's own copy; a Mac app carries one, which an online
 update leaves behind in the installed app, and a copy in the user's data folder works for every version."""
 chosen=os.environ.get('STUDIO_CUBISM_CORE')
 if chosen:
  path=Path(chosen).expanduser();return path if path.is_file() else None
 if sys.platform=='win32':
  places=[Path(game)/'StudentAge_Data/Plugins/x86_64/Live2DCubismCore.dll'] if game else []
  name='Live2DCubismCore.dll'
 else:places,name=[],'libLive2DCubismCore.dylib'
 places+=[folder/name for folder in folders()]
 return next((path for path in places if path.is_file()),None)

def renderer(game=None):
 """The Metal helper that draws the still pictures on a Mac, or None: the portable renderer then does it, only slower."""
 if sys.platform!='darwin':return None
 core=library(game);places=[folder/'PortraitMetal' for folder in [*folders(),*([core.parent] if core else [])]]
 return next((path for path in places if path.is_file()),None)

class Model:
 def __init__(self,moc,game=None):
  path=library(game)
  if not path:raise ValueError('未找到动态立绘的运行库')
  self.lib=c.CDLL(str(path))
  fn=self.bind
  fn('ReviveMocInPlace',c.c_void_p,[c.c_void_p,c.c_uint]);fn('GetSizeofModel',c.c_uint);fn('InitializeModelInPlace',c.c_void_p,[c.c_void_p,c.c_void_p,c.c_uint]);fn('UpdateModel',None)
  raw=bytes(moc);self.mocbuf=c.create_string_buffer(len(raw)+64);ptr=(c.addressof(self.mocbuf)+63)&~63;c.memmove(ptr,raw,len(raw));self.moc=self.ReviveMocInPlace(ptr,len(raw))
  if not self.moc:raise ValueError('人物模型格式不受支持')
  size=self.GetSizeofModel(self.moc);self.modelbuf=c.create_string_buffer(size+16);ptr=(c.addressof(self.modelbuf)+15)&~15;self.model=self.InitializeModelInPlace(self.moc,ptr,size)
  if not self.model:raise ValueError('无法初始化人物模型')
  fn('GetParameterCount',c.c_int);fn('GetParameterIds',P(c.c_char_p));fn('GetParameterValues',P(c.c_float));fn('GetParameterDefaultValues',P(c.c_float))
  self.names=[self.GetParameterIds(self.model)[i].decode() for i in range(self.GetParameterCount(self.model))];self.defaults=list(self.GetParameterDefaultValues(self.model)[:len(self.names)])
  fn('GetPartCount',c.c_int);fn('GetPartIds',P(c.c_char_p));fn('GetPartOpacities',P(c.c_float))
  fn('GetDrawableCount',c.c_int)
  for name,typ in [('Ids',c.c_char_p),('ConstantFlags',c.c_ubyte),('DynamicFlags',c.c_ubyte),('TextureIndices',c.c_int),('RenderOrders',c.c_int),('Opacities',c.c_float),('MaskCounts',c.c_int),('Masks',P(c.c_int)),('VertexCounts',c.c_int),('VertexPositions',P(V2)),('VertexUvs',P(V2)),('IndexCounts',c.c_int),('Indices',P(c.c_ushort)),('MultiplyColors',V4),('ScreenColors',V4)]:fn('GetDrawable'+name,P(typ))
 def bind(self,name,result,args=[c.c_void_p]):
  f=getattr(self.lib,'csm'+name);f.restype=result;f.argtypes=args;setattr(self,name,f);return f
 def evaluate(self,parameters):
  values=self.GetParameterValues(self.model)
  for i,name in enumerate(self.names):values[i]=parameters.get(name,self.defaults[i])
  self.UpdateModel(self.model);n=self.GetDrawableCount(self.model)
  arrays={name:getattr(self,'GetDrawable'+name)(self.model) for name in ['Ids','ConstantFlags','DynamicFlags','TextureIndices','RenderOrders','Opacities','MaskCounts','Masks','VertexCounts','VertexPositions','VertexUvs','IndexCounts','Indices','MultiplyColors','ScreenColors']}
  rows=[]
  for i in range(n):
   nv=arrays['VertexCounts'][i];verts=arrays['VertexPositions'][i];uv=arrays['VertexUvs'][i];mul=arrays['MultiplyColors'][i];scr=arrays['ScreenColors'][i]
   rows.append(dict(id=arrays['Ids'][i].decode(),flags=arrays['ConstantFlags'][i],visible=bool(arrays['DynamicFlags'][i]&1),texture=arrays['TextureIndices'][i],order=arrays['RenderOrders'][i],opacity=arrays['Opacities'][i],masks=list(arrays['Masks'][i][:arrays['MaskCounts'][i]]),vertices=[[verts[j].x,verts[j].y,uv[j].x,uv[j].y] for j in range(nv)],indices=list(arrays['Indices'][i][:arrays['IndexCounts'][i]]),multiply=[mul.x,mul.y,mul.z,mul.w],screen=[scr.x,scr.y,scr.z,scr.w]))
  return rows

class Figure(Model):
 """The same model read in place as numpy arrays: setting every parameter and reading every vertex takes well under a millisecond."""
 def __init__(self,moc,game=None):
  import numpy as np
  super().__init__(moc,game);fn=self.bind
  for name in ('MinimumValues','MaximumValues'):fn('GetParameter'+name,P(c.c_float))
  fn('ResetDrawableDynamicFlags',None)
  array=lambda pointer,count:np.ctypeslib.as_array(pointer(self.model),shape=(count,)) if count else np.zeros(0)
  count=len(self.names);self.index={name:i for i,name in enumerate(self.names)};self.values=array(self.GetParameterValues,count)
  self.low,self.high,self.rest=(array(f,count).copy() for f in (self.GetParameterMinimumValues,self.GetParameterMaximumValues,self.GetParameterDefaultValues))
  n=self.count=self.GetDrawableCount(self.model);self.ids=[self.GetDrawableIds(self.model)[i].decode() for i in range(n)]
  self.flags,self.texture,self.sizes=(array(f,n).copy() for f in (self.GetDrawableConstantFlags,self.GetDrawableTextureIndices,self.GetDrawableVertexCounts))
  self.dynamic,self.order,self.opacity=(array(f,n) for f in (self.GetDrawableDynamicFlags,self.GetDrawableRenderOrders,self.GetDrawableOpacities))
  counts,lists=self.GetDrawableMaskCounts(self.model),self.GetDrawableMasks(self.model);self.masks=[tuple(lists[i][:counts[i]]) for i in range(n)]
  counts,lists=self.GetDrawableIndexCounts(self.model),self.GetDrawableIndices(self.model);self.triangles=[np.ctypeslib.as_array(lists[i],shape=(counts[i],)).copy() if counts[i] else np.zeros(0,np.uint16) for i in range(n)]
  uvs=self.GetDrawableVertexUvs(self.model);self.uvs=[np.array([(uvs[i][j].x,uvs[i][j].y) for j in range(self.sizes[i])],np.float32).reshape(-1,2) for i in range(n)]
  # Core keeps all positions inside the block of memory handed to it, so one view of that block reaches every vertex.
  start=c.addressof(self.modelbuf);self.memory=np.frombuffer(self.modelbuf,np.float32,len(self.modelbuf)//4);points=self.GetDrawableVertexPositions(self.model);self.places=[]
  for i in range(n):
   offset=c.addressof(points[i].contents)-start if self.sizes[i] else 0
   if offset<0 or offset%4 or offset+8*int(self.sizes[i])>len(self.modelbuf):raise ValueError('人物模型的数据布局不受支持')
   self.places.append(offset//4)
 def pose(self,values):self.values[:]=values;self.ResetDrawableDynamicFlags(self.model);self.UpdateModel(self.model)
 def shown(self):return ((self.dynamic&1)>0)&(self.opacity>.001)&(self.sizes>0)
 def where(self,drawables):
  """Positions of the numbers x0 y0 x1 y1 … of these drawables in memory."""
  import numpy as np
  return np.concatenate([np.arange(self.places[d],self.places[d]+2*int(self.sizes[d])) for d in drawables]) if len(drawables) else np.zeros(0,int)
