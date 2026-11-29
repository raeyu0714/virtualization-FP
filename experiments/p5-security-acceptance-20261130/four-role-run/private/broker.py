import socket,threading
p="/broker.sock"
def relay(c):
 s=socket.socket(socket.AF_UNIX); s.connect(p)
 def cp(a,b):
  try:
   while True:
    d=a.recv(65536)
    if not d: break
    b.sendall(d)
  except OSError: pass
  try: b.shutdown(socket.SHUT_WR)
  except OSError: pass
 t=threading.Thread(target=cp,args=(c,s)); t.start(); cp(s,c); t.join(); c.close(); s.close()
l=socket.socket(); l.bind(("127.0.0.1",1455)); l.listen(8)
while True:
 c,_=l.accept(); threading.Thread(target=relay,args=(c,),daemon=True).start()
