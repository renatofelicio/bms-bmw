"""Pastas da app, a correr como script ou como .exe (PyInstaller).

No .exe: a interface vem de dentro do executável; os perfis (editáveis) e os dados
ficam numa pasta ao lado do .exe, para sobreviverem a atualizações do programa.
"""
import json
import os
import shutil
import sys
import time

CONGELADO = getattr(sys, "frozen", False)
PACOTE = os.path.join(sys._MEIPASS, "bmsapp") if CONGELADO else os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(sys.executable) if CONGELADO else os.path.dirname(PACOTE)

ESTATICO = os.path.join(PACOTE, "estatico")
MODELOS = os.path.join(PACOTE, "modelos")  # base de dados de BMW elétricos (vem sempre com o programa)
DADOS = os.path.join(BASE, "dados")
PERFIS = os.path.join(BASE, "perfis") if CONGELADO else os.path.join(PACOTE, "perfis")
# .exe posto na pasta do projeto (C:\bms): usa o mesmo perfil que o código-fonte
_PERFIS_PROJETO = os.path.join(BASE, "bmsapp", "perfis")
if CONGELADO and os.path.isdir(_PERFIS_PROJETO):
    PERFIS = _PERFIS_PROJETO

if CONGELADO and PERFIS != _PERFIS_PROJETO:
    # primeira execução: copia os perfis de origem. Programa novo com um perfil mais recente:
    # atualiza-o, guardando o anterior como .bak (senão um .exe novo continuava com códigos antigos)
    def _versao(f):
        try:
            with open(f, encoding="utf-8") as fh:
                return tuple(int(x) for x in str(json.load(fh).get("versao", "0")).split("."))
        except (OSError, ValueError):
            return (0,)
    os.makedirs(PERFIS, exist_ok=True)
    origem = os.path.join(PACOTE, "perfis")
    for f in os.listdir(origem):
        destino = os.path.join(PERFIS, f)
        if os.path.exists(destino):
            if _versao(destino) >= _versao(os.path.join(origem, f)):
                continue
            os.replace(destino, destino + time.strftime(".%Y%m%d-%H%M%S.bak"))
        shutil.copy2(os.path.join(origem, f), destino)
