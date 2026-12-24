"""Abre um .exe já feito e corre um teste completo com o carro simulado:
python testes/executavel.py "caminho\\BMS BMW.exe" """
import json
import os
import subprocess
import sys
import time
import urllib.request as U

exe = os.path.abspath(sys.argv[1])
pasta = os.path.dirname(exe)
# sem Python à vista: o programa tem de trazer tudo dentro
amb = {k: v for k, v in os.environ.items() if "PYTHON" not in k.upper()}
amb["PATH"] = os.path.expandvars(r"%SystemRoot%\System32;%SystemRoot%")
p = subprocess.Popen([exe], cwd=pasta, env=amb)
base = None


def pede(caminho, corpo=None):
    d = None if corpo is None else json.dumps(corpo).encode()
    with U.urlopen(U.Request(base + caminho, data=d), timeout=20) as r:
        return json.load(r)


def espera(tid):
    fim = time.time() + 120
    while time.time() < fim:
        t = pede("/api/tarefa/" + tid)
        if t["estado"] != "a_correr":
            assert t["estado"] == "feito", t.get("erro")
            return t
        time.sleep(.3)
    raise SystemExit("demorou demais")


try:
    for _ in range(60):
        time.sleep(1)
        for porta in range(8765, 8770):
            base = f"http://127.0.0.1:{porta}"
            try:
                if os.path.normcase(pasta) in os.path.normcase(pede("/api/estado")["pasta"]):
                    break
            except Exception:
                pass
        else:
            continue
        break
    else:
        raise SystemExit("o programa não respondeu")
    print("OK   abre em", base)
    time.sleep(5)
    print("OK   janela própria" if os.path.isdir(os.path.join(pasta, "dados", "janela", "Default")) else "AVISO sem janela própria (sem Edge nem Chrome?)")
    print("OK  ", len(pede("/api/modelos")), "modelos")
    pede("/api/simulador", {})
    print("OK   identifica", espera(pede("/api/identificar", {"ip": "127.0.0.1"})["tarefa"])["resultado"]["modelo"])
    espera(pede("/api/ler", {"ip": "127.0.0.1"})["tarefa"])
    assert pede("/api/veiculos")[0]["n"] == 1
    print("OK   teste completo e guardado")
finally:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    alvo = os.path.join(pasta, "dados", "janela")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process | ? { $_.Name -in 'msedge.exe','chrome.exe' -and $_.CommandLine -and "
                    "$_.CommandLine.Contains($env:ALVO) } | % { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                   env={**os.environ, "ALVO": alvo}, capture_output=True)
