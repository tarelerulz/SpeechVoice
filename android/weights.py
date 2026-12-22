from pathlib import Path as P
import struct,math,shutil
assets=P('assets')
f=open('heart-nano-f32.gguf','rb')
def num(fmt):return struct.unpack('<'+fmt,f.read(struct.calcsize('<'+fmt)))[0]
def string():return f.read(num('Q'))
def val(t):
 if t==8:return string()
 if t==9:
  sub=num('I');return [val(sub) for _ in range(num('Q'))]
 return num(['B','b','H','h','I','i','f','?',None,None,'Q','q','d'][t])
assert f.read(4)==b'GGUF' and num('I')==3
n=num('Q');m=num('Q')
metadata={}
for _ in range(m):
 key=string();metadata[key]=val(num('I'))
items=[]
for _ in range(n):
 name=string();size=math.prod(num('Q') for _ in range(num('I')))
 assert num('I')==0
 items.append((name,size,num('Q')))
a=metadata.get(b'general.alignment',32)
base=(f.tell()+a-1)//a*a
with open(assets/'nano.bin','wb') as out:
 out.write(struct.pack('<I',n))
 for name,size,offset in items:
  f.seek(base+offset);b=f.read(size*4);assert len(b)==size*4
  out.write(struct.pack('<II',len(name),size));out.write(name);out.write(b)
print(n,sum(i[1] for i in items))

