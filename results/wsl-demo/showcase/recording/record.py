"""Capture only the titled Windows Terminal HWND and encode 27 seconds of video."""
from grab import snap
import subprocess, time, sys
from pathlib import Path
here=Path(__file__).resolve().parent
ff=next(Path('demo-runs/media-deps/imageio_ffmpeg/binaries').glob('*.exe'))
first=snap()
first.save(here/'initial.png')
w,h=first.size
print(w,h,flush=True)
p=subprocess.Popen([str(ff),'-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','10','-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','13','-pix_fmt','yuv420p','-movflags','+faststart',str(here/'terminal.mp4')],stdin=subprocess.PIPE)
(here/'start.flag').touch(exist_ok=False)
start=time.perf_counter()
for i in range(270):
    time.sleep(max(0,start+i/10-time.perf_counter()))
    frame=snap()
    if i in (46,82,146,180,210,249,269):frame.save(here/f'frame{i}.png')
    p.stdin.write(frame.tobytes())
p.stdin.close()
print(time.perf_counter()-start,p.wait())
