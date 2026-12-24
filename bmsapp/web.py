"""Servidor local da app (só em 127.0.0.1). Abre o browser em http://127.0.0.1:8765"""
import csv
import io
import json
import os
import threading
import time
import traceback
import subprocess
import sys
import uuid
import re
import socket
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, unquote

from . import db, fotos_bmw, leitor, perfil as P, simulador
from .hsfz import descobrir, ligar_auto

PORTA = 8765
from .caminhos import DADOS, ESTATICO, MODELOS
TAREFAS = {}
SIM = {"ativo": False}


class Ocupado(RuntimeError):
    pass


_TRANCA = threading.Lock()


def tarefa(fn, *a, **k):
    """Corre fn em segundo plano; a interface consulta /api/tarefa/<id>. Todas as tarefas falam com
    o carro, por isso só corre uma de cada vez. fn recebe também parar() (botão "Parar")."""
    with _TRANCA:
        if any(x["estado"] == "a_correr" for x in TAREFAS.values()):
            raise Ocupado("já há um teste ou uma procura a decorrer com o carro; espere que termine")
        return _tarefa(fn, *a, **k)


def _tarefa(fn, *a, **k):
    tid = uuid.uuid4().hex[:8]
    t = TAREFAS[tid] = dict(estado="a_correr", mensagens=[], resultado=None, inicio=time.time(), parar=False, pct=0)

    def prog(m, pct=None):
        if pct is not None:
            t["pct"] = pct
        t["mensagens"].append(f"{time.strftime('%H:%M:%S')} {m}")
        del t["mensagens"][:-300]

    def correr():
        try:
            t["resultado"] = fn(*a, progresso=prog, parar=lambda: t["parar"], **k)
            t["estado"] = "feito"
            t["pct"] = 100
        except Exception as e:
            t["estado"] = "erro"
            t["erro"] = str(e)
            prog("ERRO: " + str(e))
            traceback.print_exc()
    threading.Thread(target=correr, daemon=True).start()
    return tid


def _ecus(ip, progresso, parar):
    with ligar_auto(ip, timeout=1.0) as lig:
        return lig.procurar_ecus(progresso=progresso)


def _perfil_publico(p):
    return dict(id=p["id"], nome=p["nome"], versao=p.get("versao"), modelos=[m["nome"] for m in p.get("modelos", [])])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, codigo=200):
        b = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _ficheiro(self, caminho, tipo):
        with open(caminho, "rb") as f:
            b = f.read()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _origem_ok(self):
        # protege a API de páginas de outros sites (só aceita pedidos da própria app)
        o = self.headers.get("Origin")
        return o is None or o in [f"http://{h}" for h in self._anfitrioes()]

    def _anfitrioes(self):
        porta = self.server.server_address[1]
        return f"127.0.0.1:{porta}", f"localhost:{porta}"

    def do_GET(self):
        if self.headers.get("Host") not in self._anfitrioes():
            return self._json({"erro": "anfitrião recusado"}, 403)
        try:
            self._get(urlparse(self.path).path)
        except Exception as e:
            traceback.print_exc()
            self._json({"erro": str(e)}, 500)

    def do_POST(self):
        self._mutar("POST")

    def do_PUT(self):
        self._mutar("PUT")

    def do_DELETE(self):
        self._mutar("DELETE")

    def _mutar(self, metodo):
        if not self._origem_ok() or self.headers.get("Host") not in self._anfitrioes():
            return self._json({"erro": "origem recusada"}, 403)
        p = urlparse(self.path).path
        try:
            if p.startswith("/api/fechar/"):
                JANELAS.pop(p.rsplit("/", 1)[1], None)
                return self._json({"ok": True})
            if p.startswith("/api/foto/"):
                return self._foto(metodo, unquote(p[len("/api/foto/"):]))
            self._alterar(metodo, urlparse(self.path).path, self._corpo() if metodo != "DELETE" else {})
        except Ocupado as e:
            self._json({"erro": str(e)}, 409)
        except Exception as e:
            traceback.print_exc()
            self._json({"erro": str(e)}, 500)

    def _foto(self, metodo, vin):
        """Foto própria do carro: POST com os bytes da imagem, DELETE para voltar à do modelo."""
        if not re.fullmatch(r"[A-Z0-9]{17}", vin):
            return self._json({"erro": "VIN inválido"}, 400)
        novo = None
        if metodo == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 15_000_000:
                self.close_connection = True
                return self._json({"erro": "a imagem tem de ter menos de 15 MB"}, 400)
            b = self.rfile.read(n)
            novo = (".jpg" if b[:3] == b"\xff\xd8\xff" else ".png" if b[:8] == b"\x89PNG\r\n\x1a\n" else
                    ".webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else None)
            if not novo:
                return self._json({"erro": "use uma imagem JPG, PNG ou WebP"}, 400)
        pasta = os.path.join(DADOS, "fotos")
        os.makedirs(pasta, exist_ok=True)
        for ext in (".jpg", ".png", ".webp"):
            f = os.path.join(pasta, vin + ext)
            if os.path.exists(f):
                os.remove(f)
        if novo:
            with open(os.path.join(pasta, vin + novo), "wb") as f:
                f.write(b)
        return self._json({"ok": True})

    # ---------------- leituras ----------------
    def _get(self, p):
        if p in ("/", "/index.html"):
            return self._ficheiro(os.path.join(ESTATICO, "index.html"), "text/html; charset=utf-8")
        if p.startswith("/estatico/"):
            nome = os.path.basename(p)
            tipos = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
            return self._ficheiro(os.path.join(ESTATICO, nome), tipos.get(os.path.splitext(nome)[1], "application/octet-stream"))
        if p.startswith("/api/vivo/"):
            JANELAS[p.rsplit("/", 1)[1]] = time.time()
            HOUVE_JANELA[0] = True
            return self._json({"ok": True})
        if p.startswith("/api/foto-modelo/"):
            f = os.path.join(MODELOS, "fotos", os.path.basename(p) + ".jpg")
            return self._ficheiro(f, "image/jpeg") if os.path.exists(f) else self._json({"erro": "sem foto"}, 404)
        if p == "/api/modelos":
            return self._json([dict(m, foto=fotos_bmw.foto_do_modelo(m["nome"])) for m in P.base_modelos()["modelos"]])
        c = db.ligar()
        if p == "/api/estado":
            return self._json(dict(pasta=DADOS, simulador=SIM["ativo"], perfis=[_perfil_publico(x) for x in P.carregar_todos().values()]))
        if p == "/api/descobrir":
            achados = descobrir()
            if SIM["ativo"]:
                achados.append(dict(ip="127.0.0.1", vin=simulador.VIN, simulador=True))
            return self._json(achados)
        if p.startswith("/api/tarefa/"):
            t = TAREFAS.get(p.rsplit("/", 1)[1])
            return self._json(t or {"estado": "desconhecida"}, 200 if t else 404)
        if p.startswith("/api/foto/"):
            vin = os.path.basename(unquote(p[len("/api/foto/"):]))
            for ext, tipo in ((".jpg", "image/jpeg"), (".png", "image/png"), (".webp", "image/webp")):
                f = os.path.join(DADOS, "fotos", vin + ext)
                if vin and os.path.exists(f):
                    return self._ficheiro(f, tipo)
            return self._json({"erro": "sem foto"}, 404)
        if p.startswith("/api/foto-bmw/"):
            cor = parse_qs(urlparse(self.path).query).get("cor", [None])[0]
            f = fotos_bmw.obter(p.rsplit("/", 1)[1], cor)
            return self._ficheiro(f, "image/webp" if f.endswith(".webp") else "image/png") if f else self._json({"erro": "sem imagem"}, 404)
        if p.startswith("/api/cores/"):
            return self._json(fotos_bmw.cores(p.rsplit("/", 1)[1]))
        if p == "/api/veiculos":
            return self._json([dict(v, foto=leitor.foto_do_veiculo(v["vin"], v["modelo"], v["cor"])) for v in db.veiculos(c)])
        if p.startswith("/api/veiculo/") and p.endswith("/leituras"):
            vin = p.split("/")[3]
            ls = db.leituras(c, vin)
            for l in ls:
                l.pop("brutos", None)
            return self._json(ls)
        if p.startswith("/api/leitura/"):
            l = db.leitura(c, int(p.rsplit("/", 1)[1]))
            if not l:
                return self._json({"erro": "não existe"}, 404)
            perf = P.carregar_todos().get(l["perfil"]) or {}
            l["itens"] = perf.get("itens", [])
            return self._json(l)
        if p.startswith("/api/perfil/"):
            perf = P.carregar_todos().get(p.rsplit("/", 1)[1])
            return self._json(perf or {"erro": "não existe"}, 200 if perf else 404)
        if p.startswith("/api/exportar/"):
            vin = p.rsplit("/", 1)[1].replace(".csv", "")
            ls = db.leituras(c, vin)
            chaves = sorted({k for l in ls for k, v in l["valores"]["valores"].items() if not isinstance(v, (list, dict))})
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(["data", "km", "origem"] + chaves + ["avaliacao"])
            for l in ls:
                vv = l["valores"]["valores"]
                w.writerow([time.strftime("%Y-%m-%d %H:%M", time.localtime(l["data"])), l["km"], l["origem"]]
                           + [str(x).replace(".", ",") if isinstance(x, float) else x  # Excel em português
                              for x in (vv.get(k, "") for k in chaves)]
                           + [l["valores"]["derivados"].get("avaliacao", {}).get("nivel", "")])
            b = ("﻿" + buf.getvalue()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{vin}.csv"')
            self.end_headers()
            return self.wfile.write(b)
        self._json({"erro": "não encontrado"}, 404)

    # ---------------- ações ----------------
    def _alterar(self, m, p, b):
        c = db.ligar()
        if p == "/api/simulador" and m == "POST":
            if not SIM["ativo"]:
                simulador.iniciar()
                SIM["ativo"] = True
            return self._json({"ok": True})
        if p == "/api/ler" and m == "POST":
            ip = b.get("ip") or ""
            origem = "simulador" if ip.startswith("127.") else "carro"
            km = int(b["km"]) if str(b.get("km") or "").strip().isdigit() else None
            return self._json({"tarefa": tarefa(leitor.ler_tudo, ip, b.get("perfil"), km, b.get("notas"), origem=origem,
                                                vin_esperado=b.get("vin"))})
        if p == "/api/identificar" and m == "POST":
            return self._json({"tarefa": tarefa(leitor.identificar, b["ip"])})
        if p == "/api/ecus" and m == "POST":
            return self._json({"tarefa": tarefa(_ecus, b["ip"])})
        if p == "/api/varrer" and m == "POST":
            return self._json({"tarefa": tarefa(leitor.varrer, b["ip"], int(str(b["ecu"]), 16),
                                                int(str(b["inicio"]), 16), int(str(b["fim"]), 16))})
        if p.startswith("/api/tarefa/") and p.endswith("/parar"):
            t = TAREFAS.get(p.split("/")[3])
            if t:
                t["parar"] = True
            return self._json({"ok": bool(t)})
        if p.startswith("/api/veiculo/") and m == "POST":
            vin = p.split("/")[3]
            antes = c.execute("SELECT modelo FROM veiculos WHERE vin=?", (vin,)).fetchone()
            db.editar_veiculo(c, vin, **b)
            if "modelo" in b and (not antes or antes["modelo"] != b["modelo"]):
                for l in db.leituras(c, vin):
                    leitor.redescodificar(l["id"])
            return self._json({"ok": True})
        if p.startswith("/api/leitura/"):
            partes = p.split("/")
            lid = int(partes[3])
            if m == "DELETE":
                db.apagar_leitura(c, lid)
                return self._json({"ok": True})
            if len(partes) > 4 and partes[4] == "redescodificar":
                return self._json(leitor.redescodificar(lid))
            if len(partes) > 4 and partes[4] == "notas":
                c.execute("UPDATE leituras SET notas=?, km=COALESCE(?, km) WHERE id=?",
                          (b.get("notas"), b.get("km"), lid))
                c.commit()
                return self._json({"ok": True})
        if p.startswith("/api/perfil/") and m == "PUT":
            pid = p.rsplit("/", 1)[1]
            perf = b.get("perfil")
            if not isinstance(perf, dict) or perf.get("id") != pid or not isinstance(perf.get("itens"), list):
                return self._json({"erro": "perfil inválido (precisa de id igual e lista 'itens')"}, 400)
            destino = os.path.join(P.PASTA, f"{pid}.json")
            for k in ("modelos", "_ficheiro"):  # acrescentados ao carregar; não pertencem ao perfil
                perf.pop(k, None)
            if os.path.exists(destino):  # cópia de segurança antes de gravar
                os.replace(destino, destino + time.strftime(".%Y%m%d-%H%M%S.bak"))
            with open(destino, "w", encoding="utf-8") as f:
                json.dump(perf, f, ensure_ascii=False, indent=2)
            n = 0
            if b.get("redescodificar"):
                for v in db.veiculos(c):
                    for l in db.leituras(c, v["vin"]):
                        if l["perfil"] == pid:
                            leitor.redescodificar(l["id"])
                            n += 1
            return self._json({"ok": True, "redescodificadas": n})
        self._json({"erro": "não encontrado"}, 404)


def _navegador_app():
    """Edge (vem com o Windows) ou Chrome, para abrir a app numa janela própria."""
    for c in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
              r"%LocalAppData%\Google\Chrome\Application\chrome.exe"):
        c = os.path.expandvars(c)
        if os.path.exists(c):
            return c
    return None


def abrir_janela(url, ao_fechar):
    """Janela de app (sem barra de endereços nem separadores). Quando é fechada, a app termina.
    Usa um perfil próprio para que a janela seja um processo nosso e saibamos quando fecha."""
    if ao_fechar:
        threading.Thread(target=vigiar_vida, args=(ao_fechar,), daemon=True).start()
    nav = _navegador_app()
    if not nav:
        webbrowser.open(url)
        return
    perfil_janela = os.path.join(DADOS, "janela")
    os.makedirs(perfil_janela, exist_ok=True)
    subprocess.Popen([nav, f"--app={url}", f"--user-data-dir={perfil_janela}",
                      "--window-size=1320,900", "--no-first-run", "--no-default-browser-check",
                      "--disable-features=Translate", "--disable-background-mode"])
    # Não se espera pelo processo do Edge: se já houver um Edge com este perfil, o novo processo
    # passa a janela ao antigo e termina logo — antes isso desligava a app ("não consigo abrir 127.0.0.1").
    # A app fica ligada enquanto houver janelas (/api/vivo e /api/fechar); ver vigiar_vida().


JANELAS = {}  # id da janela -> hora do último sinal
HOUVE_JANELA = [False]


def vigiar_vida(ao_fechar, arranque=120, esquecida=600, espera=8):
    """Desliga a app `espera` s depois de fechada a última janela. A janela avisa quando fecha;
    `esquecida` só serve se o navegador morrer sem avisar. É longo de propósito: com a janela
    minimizada ou a imprimir, o Edge atrasa os sinais, e com o PC suspenso não há sinais nenhuns."""
    inicio = anterior = time.time()
    vazia = None
    while True:
        time.sleep(2)
        agora = time.time()
        if agora - anterior > 30:  # o PC esteve suspenso: recomeça a contar
            inicio = agora
            for k in list(JANELAS):
                JANELAS[k] = agora
        anterior = agora
        for k, t in list(JANELAS.items()):
            if agora - t > esquecida:
                JANELAS.pop(k, None)
        ocupada = any(t["estado"] == "a_correr" for t in list(TAREFAS.values()))
        if JANELAS or ocupada:
            vazia = None
        elif not HOUVE_JANELA[0]:
            if agora - inicio > arranque:
                break
        else:
            vazia = vazia or agora
            if agora - vazia > espera:
                break
    ao_fechar()


class Servidor(ThreadingHTTPServer):
    # No Windows, SO_REUSEADDR (ligado por omissão no HTTPServer) deixa DUAS cópias da app na mesma
    # porta, e a janela podia ir parar à outra (garagem vazia). Aqui a porta é exclusiva.
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _e_esta_app(porta):
    """O que está nesta porta é esta mesma app, com esta mesma pasta de dados?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/estado", timeout=3) as r:
            return json.load(r).get("pasta") == DADOS
    except Exception:
        return False


def main(abrir=True, porta=PORTA):
    if sys.stdout is None:  # .exe sem consola: guarda as mensagens num ficheiro
        os.makedirs(DADOS, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(DADOS, "registo.txt"), "a", encoding="utf-8", buffering=1)
    for porta in range(porta, porta + 20):
        try:
            srv = Servidor(("127.0.0.1", porta), H)
            break
        except OSError:
            if _e_esta_app(porta):  # já está aberta: só mostra outra janela
                if abrir:
                    abrir_janela(f"http://127.0.0.1:{porta}", None)
                return
            # outra cópia da app (outra pasta) ou outro programa: usa a porta seguinte
    else:
        raise RuntimeError("não há nenhuma porta livre para a app")
    url = f"http://127.0.0.1:{porta}"
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} BMS BMW a correr em {url}")
    if abrir:
        threading.Timer(0.3, abrir_janela, args=(url, lambda: threading.Thread(target=srv.shutdown).start())).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
