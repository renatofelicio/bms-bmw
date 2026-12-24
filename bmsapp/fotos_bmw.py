"""Imagens do configurador online da BMW (opcional: sem internet ficam as fotos incluídas).

Para fora vai só o código do modelo (4 caracteres do VIN, iguais em todos os carros dessa versão),
uma data genérica e a cor escolhida — nunca o VIN. Não é um serviço oficial para programas externos:
pode mudar ou deixar de responder. A chave de acesso é a que a própria página publica para o browser;
é lida em cada sessão e nunca é gravada. As imagens (© BMW AG) ficam em dados/fotos_bmw deste PC.

Usa o curl do Windows (com os certificados do sistema): o Python só conhece as raízes que o Windows
já descarregou e recusava o certificado, válido, do servidor de imagens.
"""
import json
import os
import re
import subprocess
import threading
import time
from urllib.parse import urlencode

from . import perfil as P
from .caminhos import DADOS

PASTA = os.path.join(DADOS, "fotos_bmw")
PAGINA = "https://configure.bmw.de/de_DE/"
CURL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
DATAS = ("2023-06-01", "2021-06-01", "2025-06-01", "2019-06-01", "2017-06-01", "2015-06-01",
         "2024-06-01", "2022-06-01", "2026-09-15", "2026-12-20")
MINIMO = 60_000  # (PNG) um código desconhecido dá um "carro" aos quadrados com ~30 KB; os verdadeiros têm > 100 KB
ESPERA = 120     # segundos sem voltar a tentar depois de uma falha de ligação
COR = r"P0[0-9A-Z]{3}"

_tranca = threading.Lock()
_def = None
_falhou = 0.0
_sem = set()  # (código, cor) para os quais a BMW não tem imagem, nesta sessão


class SemLigacao(RuntimeError):
    pass


def codigo(vin):
    """Código do modelo (caracteres 4 a 7 do VIN; aceita também só o código), só para BMW elétricos.
    Volta na variante de volante à esquerda (72AW → 71AW), que é a que está guardada."""
    vin = vin or ""
    c = vin if len(vin) == 4 else vin[3:7] if re.fullmatch(r"WB[A-Z0-9][0-9][0-9A-Z]{13}", vin) else ""
    if not re.fullmatch(r"[0-9][0-9A-Z]{3}", c):
        return None
    for m in P.base_modelos()["modelos"]:
        if re.match(m["vin_regex"], "WBY" + c):
            return next((k for k in m["codigos"] if k[0] == c[0] and k[2:] == c[2:]), None) or \
                next((k for k in m["codigos"] if k[:3] == c[:3]), c)
    return c if any(c[2:] in m["familia"] for m in P.base_modelos()["modelos"]) else None


def _ficheiro(cod, cor, ext="webp"):
    return os.path.join(PASTA, f"{cod}_{cor or 'padrao'}.{ext}")


def em_cache(vin, cor=None):
    cod = codigo(vin)
    return next((f for f in (_ficheiro(cod, cor), _ficheiro(cod, cor, "png")) if os.path.exists(f)), None) if cod else None


def foto_do_modelo(nome):
    """Imagem para um modelo do catálogo: a da BMW, se já estiver no PC, ou a fotografia livre incluída."""
    for m in P.base_modelos()["modelos"]:
        if nome and (m["nome"] == nome or nome in m.get("aliases", [])):
            for c in m["codigos"]:
                if em_cache(c):
                    return dict(tipo="bmw", url=f"/api/foto-bmw/{c}?cor=")
    return P.foto_do_modelo(nome)


def _get(url, cabecalhos=None):
    if not re.fullmatch(r'https://[^\s"\\]+', url):
        raise SemLigacao("endereço inesperado")
    # por stdin, para a chave não aparecer na linha de comandos do processo
    cfg = "".join(f'header = "{k}: {v}"\n' for k, v in (cabecalhos or {}).items()) + f'url = "{url}"\n'
    try:
        r = subprocess.run([CURL, "-q", "-sS", "--proto", "=https", "--compressed", "--connect-timeout", "5",
                            "--max-time", "20", "-w", "\n%{http_code}", "-K", "-"], input=cfg.encode(),
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SemLigacao(str(e)) from None
    corpo, _, estado = r.stdout.rpartition(b"\n")
    if r.returncode or not estado.isdigit():
        raise SemLigacao(r.stderr.decode("utf-8", "replace").strip()[:200] or "sem resposta")
    return int(estado), corpo


def _definicoes():
    global _def
    if _def is None:
        s, b = _get(PAGINA + "model-ranges")
        m = re.search(rb"settings\.[0-9a-f]{6,}\.json", b) if s == 200 else None
        if not m:
            raise SemLigacao(f"a página da BMW mudou ({s})")
        s, b = _get(PAGINA + m.group(0).decode())
        if s != 200:
            raise SemLigacao(f"definições da BMW: {s}")
        _def = json.loads(b)["APP"]["backend"]
    return _def


def _com_ligacao(fn, *a):
    """Uma tentativa de cada vez; depois de uma falha espera um pouco, para a app não ficar lenta sem internet."""
    global _falhou, _def
    with _tranca:
        if time.time() - _falhou < ESPERA:
            return None
        try:
            return fn(*a)
        except (SemLigacao, KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration) as e:
            print("fotos BMW:", type(e).__name__, e)
            _falhou, _def = time.time(), None
            return None


def _procurar(cod, cor, datas=DATAS):
    ja = em_cache(cod, cor)
    if ja:  # outro pedido acabou de a trazer
        return ja
    oficial = any(cod in m["codigos"] for m in P.base_modelos()["modelos"])
    f = _ficheiro(cod, cor, "webp" if oficial else "png")  # em PNG distingue-se o carro falso pelo tamanho
    if (cod, cor) in _sem:
        return None
    c = _definicoes()["settingsCosy"]
    marcas = ("bmwi", "bmwCar") if cod[1] in "ZP" else ("bmwCar", "bmwi")  # i3 I01: 1Z.., 7Z.., 8P..
    for data in datas:
        for marca in marcas:
            q = urlencode([("options", cor or ""), ("effectdate", data.replace("-", "")), ("hub", c.get("hub") or ""),
                           ("imagetype", "WEBP" if oficial else "PNG"), ("background", "TRANSPARENT")])
            s, b = _get(f"{c['baseUrl'].rstrip('/')}/image-urls/dynamic-images/mandators/{c['mandator']}"
                        f"/collections/walkaround-360/brands/{marca}/models/{cod}?{q}", c.get("headers"))
            if s in (401, 403, 429) or s >= 500:
                raise SemLigacao(f"o serviço de imagens respondeu {s}")
            if s != 200:
                continue
            vistas = json.loads(b)["walkaround-360"]
            imgs = sorted((vistas.get("mobile") or next(iter(vistas.values())))["images"], key=lambda i: i.get("displayOrder", 0))
            s, b = _get(imgs[4]["viewImage"])  # 5.ª das 36 posições: três quartos de frente
            if s == 200 and (b[8:12] == b"WEBP" if oficial else b[:4] == b"\x89PNG" and len(b) > MINIMO):
                os.makedirs(PASTA, exist_ok=True)
                with open(f + ".tmp", "wb") as fh:
                    fh.write(b)
                os.replace(f + ".tmp", f)
                return f
    _sem.add((cod, cor))
    return None


def obter(vin, cor=None):
    """Ficheiro com a imagem (do PC ou, se faltar, da BMW); None se não houver."""
    cod = codigo(vin)
    if not cod or (cor and not re.fullmatch(COR, cor)):
        return None
    return em_cache(vin, cor) or _com_ligacao(_procurar, cod, cor)


def _procurar_cores(cod, datas=DATAS):
    n = _definicoes()["settingsLocalisation"]
    for data in datas:
        s, b = _get(f"{n['baseUrl'].rstrip('/')}/localisations/overridden-vehicle-data/sources/{n['source']}"
                    f"/brands/{n['brand']}/countries/pt/effect-dates/{data}/order-dates/{data}"
                    f"/applications/{n['application']}/models/{cod}/options/languages/pt", n.get("headers"))
        if s != 200:
            continue
        cores = {k: " ".join(v["phrases"]["longDescription"].split()) for k, v in json.loads(b).items()
                 if v.get("optionType") == "paint" and re.fullmatch(COR, k) and k != "P0490"  # Individual: não é uma cor
                 and (v.get("phrases") or {}).get("longDescription")}
        if cores:
            return [dict(codigo=k, nome=v) for k, v in sorted(cores.items(), key=lambda x: x[1])]
    return []


def cores(vin):
    """Cores de catálogo desta versão: [{codigo, nome}] (guardadas no PC depois da primeira vez)."""
    cod = codigo(vin)
    if not cod:
        return []
    f = os.path.join(PASTA, f"{cod}_cores.json")
    try:
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        pass
    r = _com_ligacao(_procurar_cores, cod) or []
    if r:
        os.makedirs(PASTA, exist_ok=True)
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(r, fh, ensure_ascii=False)
    return r


def descarregar_tudo(progresso=print):
    """Guarda as imagens de todos os elétricos, em todas as cores, para a app não precisar de internet."""
    from concurrent.futures import ThreadPoolExecutor
    _definicoes()
    os.makedirs(PASTA, exist_ok=True)
    cods = [c for m in P.base_modelos()["modelos"] for c in m["codigos"]]

    def tenta(fn, *a):
        for i in range(3):
            try:
                return fn(*a)
            except SemLigacao as e:
                erro = e
                time.sleep(2 * (i + 1))
        progresso(f"falhou {a}: {erro}")

    with ThreadPoolExecutor(6) as p:
        onde = {}  # (código, cor) -> datas em que existe
        nomes = {c: {} for c in cods}
        pares = [(c, d) for c in cods for d in DATAS]
        for (c, d), r in zip(pares, p.map(lambda x: tenta(_procurar_cores, x[0], (x[1],)), pares)):
            for q in r or []:
                nomes[c].setdefault(q["codigo"], q["nome"])
                onde.setdefault((c, q["codigo"]), []).append(d)
        pedidos = [(c, None, DATAS) for c in cods] + [(c, k, ds) for (c, k), ds in onde.items()]
        fs = list(p.map(lambda x: tenta(_procurar, *x), pedidos))
    for c in cods:  # só ficam na lista as cores que têm imagem
        cs = [dict(codigo=k, nome=v) for k, v in sorted(nomes[c].items(), key=lambda x: x[1]) if em_cache(c, k)]
        if cs or em_cache(c):
            with open(os.path.join(PASTA, f"{c}_cores.json"), "w", encoding="utf-8") as fh:
                json.dump(cs, fh, ensure_ascii=False)
    progresso(f"{sum(map(bool, fs))} de {len(fs)} imagens")
    progresso("sem imagem: " + (", ".join(f"{c}/{k or 'padrão'}" for (c, k, _), f in zip(pedidos, fs) if not f) or "nenhuma"))


if __name__ == "__main__":  # python -m bmsapp.fotos_bmw
    descarregar_tudo()
