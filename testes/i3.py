import sys,os,json
sys.path.insert(0,os.path.abspath("."))
from bmsapp import simulador as S,leitor as L,db,perfil as P
S.iniciar("127.0.0.2");S.ATRASO=0.01
def ok(n,c,x=""): print("OK  " if c else "FALHA",n,x)
q=lambda *a:None
x=L.identificar("127.0.0.2",q);ok("identificar i3",x["modelo"]=="i3 120 Ah (I01)" and x["bateria_responde"],x["aviso_modelo"])
r=L.ler_tudo("127.0.0.2",progresso=q);l=db.leitura(db.ligar(),r["id"]);v=l["valores"];V=v["valores"];D=v["derivados"]
ok("perfil i3 escolhido",l["perfil"]=="bmw_i3")
e=dict(soh=99,soc=74.02,soc_painel=78.0,hv_tensao=376.61,hv_corrente=-.35,capacidade_ah=121.24,capacidade_min_ah=120.41,cel_v_min=3.9219,cel_v_max=3.925,cel_v_media=3.923,temp_min=21,temp_max=22,temp_media=21.8,isolamento_kohm=8500,b12_tensao=14.12,resistencia_fator=1.0655,energia_total_kwh=16500,n_celulas=96,n_modulos=8,km=48211)
ok("valores",all(V.get(k)==y for k,y in e.items()) and l["km"]==48211,{k:(V.get(k),y) for k,y in e.items() if V.get(k)!=y})
ok("temperaturas e módulos",len(V["cel_temperaturas"])==16 and len(V["mod_soh"])==8)
print("   em falta:",v["erros"]);print("   avaliação:",D["avaliacao"],D["kwh_bruto_atual"],D["kwh_liquido_atual"])
for a in D["analise"]: print("   -",a["nivel"],a["titulo"],"|",a["texto"][:230])
ok("recalcular",L.redescodificar(r["id"])["valores"]==V)
# falta a principal: usa as 2.ªs fontes; e isolamento sem validade não conta
b=dict(l["brutos"]);
for k in("SME:6335","SME:DFA0","SME:DD68","SME:DDC0"): b[k]={"erro":"x"}
b["SME:DD6A"]=b["SME:DD6A"][:12]+"000000"
p=P.carregar_todos()["bmw_i3"];W,_=P.descodificar(p,b);d=P.derivar(W,v["modelo"]);ok("sem DFA0/6335/DD68/DDC0 ainda avalia",W["soh"]==99 and W["cel_v_min"]==3.922 and W["soc"]==74.02 and W["isolamento_kohm"] is None and d["avaliacao"]["nivel"]=="bom",d["avaliacao"])
W,_=P.descodificar(p,{});ok("nada lido: sem avaliação, sem erro",P.derivar(W,v["modelo"])["avaliacao"]["nivel"] is None)
b=dict(l["brutos"]);b["SME:DD68"]="4e20";W,_=P.descodificar(p,b);ok("valores impossíveis: sem avaliação",P.derivar(W,v["modelo"])["avaliacao"]["nivel"] is None)
S.VIN="WBY9Z910000S99998";r=L.ler_tudo("127.0.0.2",progresso=q);l=db.leitura(db.ligar(),r["id"]);ok("i3 com VIN desconhecido",l["perfil"]=="bmw_i3" and l["valores"]["valores"]["soh"]==99)
