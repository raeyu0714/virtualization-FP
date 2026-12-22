import os,pty,subprocess,time,sys
def command(s,hold):
    print('\033[H\033[2J$ '+s,flush=True)
    time.sleep(.7)
    subprocess.run(['bash','-o','pipefail','-c',s],check=True)
    time.sleep(hold)
def run():
    command('ls -d demo.py runtime/ scripts/ tests/ results/\n'+'python3 demo.py doctor | head -n 2',3)
    command("sed -n '98,104p' demo.py",4)
    command('python3 demo.py handoff',3)
    command('python3 demo.py run --policy cache-aware --workload ABAB --cache warm',1)
pid,fd=pty.fork()
if not pid:
    run()
    sys.exit(0)
while True:
    try: b=os.read(fd,8192)
    except OSError: break
    if not b: break
    os.write(1,b)
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))
