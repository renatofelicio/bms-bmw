"""Corre todos os testes sem carro nem internet:  python testes/testar.py
Trabalha em cópias temporárias; não toca na pasta dados/."""
import os
import shutil
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)


def main():
    falhou = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for t in ("t1", "t2", "t5"):
            shutil.copytree(os.path.join(RAIZ, "bmsapp"), os.path.join(tmp, t, "bmsapp"),
                            ignore=shutil.ignore_patterns("__pycache__"))
        ps = []
        for ficheiro, pasta, extra in (("app.py", tmp, {}), ("i3.py", os.path.join(tmp, "t5"), {"BMS_SIMULA": "i3"})):
            ps.append((ficheiro, subprocess.Popen(  # ao mesmo tempo: usam endereços diferentes
                [sys.executable, "-X", "utf8", os.path.join(AQUI, ficheiro)], cwd=pasta,
                env={**os.environ, "PYTHONIOENCODING": "utf-8", **extra},
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")))
        for ficheiro, p in ps:
            texto = p.communicate()[0]
            print("==", ficheiro)
            print(texto, flush=True)
            falhou |= p.returncode != 0 or "FALHA" in texto
    print("HÁ FALHAS" if falhou else "TUDO OK")
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
