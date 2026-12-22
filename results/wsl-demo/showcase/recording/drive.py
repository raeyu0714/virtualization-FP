"""Feed commands to an interactive WSL Bash inside a dedicated Windows Terminal."""
import os, pty, sys, termios, time, threading, signal
from pathlib import Path

here=Path(__file__).resolve().parent
size=termios.tcgetwinsize(1)
pid,fd=pty.fork()
if pid==0:
    termios.tcsetwinsize(1,size)
    os.environ.update(PS1=r'\[\e[1;32m\]\W\[\e[0m\] \$ ',HISTFILE='/dev/null',TERM='xterm-256color')
    os.execvp('bash',['bash','--noprofile','--norc','-i'])

def feed():
    while not (here/'start.flag').exists():
        time.sleep(.04)
    start=time.monotonic()
    for at,command in [
        (.28,'ls -d demo.py runtime/ tests/ results/'),
        (1.6,'python3 demo.py doctor | head -n 2'),
        (5.3,"sed -n '98,104p' demo.py"),
        (10.3,'python3 demo.py handoff'),
        (19.4,'python3 demo.py run --policy cache-aware --workload ABAB --cache warm')]:
        time.sleep(max(0,start+at-time.monotonic()))
        if at>5:os.write(fd,b'\x0c')
        for char in command.encode():
            os.write(fd,bytes([char]))
            time.sleep(.019)
        time.sleep(.23)
        os.write(fd,b'\r')

threading.Thread(target=feed,daemon=True).start()
with (here/'console.log').open('wb',buffering=0) as log:
    while True:
        try:data=os.read(fd,32768)
        except OSError:break
        if not data:break
        log.write(data)
        os.write(1,data)
        if b"'timeout': 0}" in data and b"'passed': 4" in data:
            time.sleep(2)
            os.write(fd,b'exit\r')
os.waitpid(pid,0)
