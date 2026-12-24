import subprocess,sys,time,json,urllib.request as U,urllib.error,threading,os
PY=sys.executable
def ini(t,porta=8790,extra=""):
    return subprocess.Popen([PY,"-X","utf8","-c",f"from bmsapp import web;{extra}\nweb.main(abrir=False,porta={porta})"],cwd=t,stdout=open(f"{t}/log.txt","a"),stderr=subprocess.STDOUT)
def req(porta,m,p,b=None,h=None,cru=False):
    d=b if isinstance(b,bytes) else (json.dumps(b).encode() if b is not None else (b"" if m=="POST" else None))
    try:
        with U.urlopen(U.Request(f"http://127.0.0.1:{porta}{p}",data=d,method=m,headers=h or {}),timeout=20) as r: s,x=r.status,r.read()
    except urllib.error.HTTPError as e: s,x=e.code,e.read()
    return s,(x if cru else json.loads(x))
def ok(n,c,x=""): print("OK  " if c else "FALHA",n,x)
def espera(porta,tid,ate=None):
    while True:
        t=req(porta,"GET","/api/tarefa/"+tid)[1]
        if t["estado"]!="a_correr" or (ate and t["pct"]>=ate): return t
        time.sleep(.05)
ps=[]
try:
    a=ini("t1");ps.append(a);time.sleep(1.2);b=ini("t2");ps.append(b);c=ini("t1");ps.append(c);time.sleep(2.5)
    ea,eb=req(8790,"GET","/api/estado")[1],req(8791,"GET","/api/estado")[1]
    ok("duas cópias, portas e dados diferentes",ea["pasta"]!=eb["pasta"],(ea["pasta"][-9:],eb["pasta"][-9:]))
    ok("mesma cópia 2.ª vez termina sozinha",c.poll()==0)
    ok("Host estranho recusado",req(8790,"GET","/api/veiculos",h={"Host":"mau.exemplo"})[0]==403)
    ok("Origin estranha recusada",req(8790,"POST","/api/simulador",{},{"Origin":"http://mau.exemplo"})[0]==403)
    ok("Origin da própria cópia 2 (porta 8791)",req(8791,"POST","/api/fechar/x",b"",{"Origin":"http://127.0.0.1:8791"})[0]==200)
    req(8790,"POST","/api/simulador",{})
    ip={"ip":"127.0.0.1"}
    r=espera(8790,req(8790,"POST","/api/identificar",ip)[1]["tarefa"]);x=r["resultado"]
    ok("identificar",x and x["modelo"]=="iX3 (G08)" and x["foto"]["tipo"]=="modelo",x and x["foto"])
    # parar
    t=req(8790,"POST","/api/ler",ip)[1]["tarefa"];espera(8790,t,20)
    s,o=req(8790,"POST","/api/ler",ip);ok("2.º teste simultâneo recusado",s==409,o)
    req(8790,"POST",f"/api/tarefa/{t}/parar",{});r=espera(8790,t);ok("Parar",r["estado"]=="erro",r.get("erro"))
    ok("nada gravado ao parar",req(8790,"GET","/api/veiculos")[1]==[])
    # completo
    t0=time.time();t=req(8790,"POST","/api/ler",ip)[1]["tarefa"];r=espera(8790,t);ok("teste completo",r["estado"]=="feito",(r.get("erro"),r["pct"],round(time.time()-t0,1),"s"))
    lid=r["resultado"];lid=lid if isinstance(lid,int) else (lid.get("id") or lid.get("leitura"))
    l=req(8790,"GET",f"/api/leitura/{lid}")[1];v=l["valores"];V=v["valores"];D=v["derivados"]
    ok("valores",len(V["cel_tensoes"])==94==len(V["cel_soh"]) and len(V["cel_temperaturas"])==20 and len(V["mod_soh"])==10 and l["km"]==41237,(V["soh"],V["soc"],V["b12_tensao"],D["avaliacao"],"sem resposta:",len(v["ecus_sem_resposta"]),"erros:",v["erros"]))
    vin=x["vin"]
    csv=req(8790,"GET",f"/api/exportar/{vin}.csv",cru=True)[1].decode("utf-8-sig");ok("CSV com vírgula","94," in csv or "95," in csv)
    ok("foto inválida recusada",req(8790,"POST","/api/foto/"+vin,b"<svg onload=1>")[0]==400)
    foto=open("t1/bmsapp/modelos/fotos/i4.jpg","rb").read()
    ok("foto própria",req(8790,"POST","/api/foto/"+vin,foto)[0]==200 and req(8790,"GET","/api/veiculos")[1][0]["foto"]["tipo"]=="propria" and req(8790,"GET","/api/foto/"+vin,cru=True)[1]==foto)
    ok("volta à do modelo",req(8790,"DELETE","/api/foto/"+vin)[0]==200 and req(8790,"GET","/api/veiculos")[1][0]["foto"]["tipo"]=="modelo")
    ms=req(8790,"GET","/api/modelos")[1];ok("catálogo",all(req(8790,"GET",m["foto"]["url"],cru=True)[0]==200 for m in ms if m["foto"]),(len(ms),[m["nome"] for m in ms if not m["foto"]]))
    p=req(8790,"GET","/api/perfil/bmw_ev")[1];req(8790,"PUT","/api/perfil/bmw_ev",{"perfil":p,"redescodificar":True})
    g=json.load(open("t1/bmsapp/perfis/bmw_ev.json",encoding="utf-8"));ok("perfil gravado sem modelos","modelos" not in g and "_ficheiro" not in g)
finally:
    for p in ps:
        if p.poll() is None: p.kill();p.wait()
# cabo desligado a meio: o carro é outro processo
carro=subprocess.Popen([PY,"-X","utf8","-m","bmsapp.simulador"],cwd="t2");a=ini("t1");time.sleep(2)
try:
    n0=len(req(8790,"GET",f"/api/veiculo/{vin}/leituras")[1])
    t=req(8790,"POST","/api/ler",ip)[1]["tarefa"];espera(8790,t,30);carro.kill();carro.wait();t0=time.time();r=espera(8790,t)
    ok("cabo desligado a meio",r["estado"]=="erro" and len(req(8790,"GET",f"/api/veiculo/{vin}/leituras")[1])==n0,(r.get("erro"),round(time.time()-t0,1),"s"))
finally:
    for p in (carro,a):
        if p.poll() is None: p.kill();p.wait()
# vida da app: janela fechada -> termina; antes disso mantém-se
a=ini("t2",8790,"import threading,os;threading.Thread(target=web.vigiar_vida,args=(lambda:os._exit(7),),daemon=True).start()");time.sleep(1.5)
req(8790,"GET","/api/vivo/j1");req(8790,"GET","/api/vivo/j2");time.sleep(1);req(8790,"POST","/api/fechar/j1",b"");time.sleep(11)
ok("uma janela aberta e calada: continua",a.poll() is None);req(8790,"POST","/api/fechar/j2",b"");time.sleep(12.5)
ok("última janela fechada: termina",a.poll()==7)
if a.poll() is None: a.kill()
