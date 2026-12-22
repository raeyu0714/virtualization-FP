import ctypes as c,sys,time
from ctypes import wintypes as w
from pathlib import Path
from PIL import Image
u=c.windll.user32
g=c.windll.gdi32
u.SetProcessDpiAwarenessContext(-4)
u.SetThreadDpiAwarenessContext(-4)
cls="CASCADIA_HOSTING_WINDOW_CLASS"
h=u.FindWindowW(cls,sys.argv[1])
assert h
r=w.RECT()
u.GetWindowRect(h,c.byref(r))
W,H=r.right-r.left,r.bottom-r.top
f=w.RECT()
assert c.windll.dwmapi.DwmGetWindowAttribute(h,9,c.byref(f),16)==0
scale=u.GetDpiForWindow(h)/96 if f.right-f.left>W else 1
W,H=round(W*scale),round(H*scale)
left=f.left-round(r.left*scale)
top=f.top-round(r.top*scale)
crop=(left,top,left+(f.right-f.left)//2*2,top+(f.bottom-f.top)//2*2)
print(h,W,H,r.left,r.top,flush=True)
dc=u.GetWindowDC(h)
mem=g.CreateCompatibleDC(dc)
bmp=g.CreateCompatibleBitmap(dc,W,H)
old=g.SelectObject(mem,bmp)
info=(c.c_int*11)(40,W,-H,1+(32<<16))
buf=c.create_string_buffer(W*H*4)
def snap():
    assert u.FindWindowW(cls,sys.argv[1])==h
    assert u.PrintWindow(h,mem,2)
    assert g.GetDIBits(mem,bmp,0,H,buf,info,0)==H
    return Image.frombytes('RGB',(W,H),buf.raw,'raw','BGRX').crop(crop)
if __name__=="__main__":
    snap().save(Path(__file__).with_name("probe.png"))
