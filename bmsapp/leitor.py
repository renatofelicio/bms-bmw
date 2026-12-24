"""Sessão de leitura completa: liga, identifica o VIN, lê os DIDs do perfil, grava."""
import os
import re
import time

from . import db, fotos_bmw, perfil as P
from .caminhos import DADOS
from .perfil import ativos
from .hsfz import ErroUDS, descobrir, ligar_auto

DID_VIN = 0xF190


def _ecu(perfil, nome):
    v = perfil["ecus"][nome]
    return int(v, 16) if isinstance(v, str) else v


def ler_vin(lig, perfil=None):
    """VIN pelo DID F190 do gateway (ou BDC). Não usa a identificação HSFZ por TCP:
    o iX3 G08 não a aceita nessa ligação e fecha-a (visto a 12/12/2026)."""
    for ecu in ([_ecu(perfil, "GW")] if perfil and "GW" in perfil["ecus"] else []) + [0x10, 0x40]:
        try:
            vin = lig.ler_did(ecu, DID_VIN).decode("ascii", "replace").strip("\x00 ").upper()
        except Exception:
            continue
        if re.fullmatch(r"[A-Z0-9]{17}", vin):  # só aceita um VIN a sério (há módulos com FF…)
            return vin, {}
    return None, {}


def modelo_do_veiculo(c, vin, perf):
    """Modelo escolhido à mão para este VIN (tem prioridade) ou adivinhado pelo VIN."""
    r = c.execute("SELECT modelo FROM veiculos WHERE vin=?", (vin,)).fetchone()
    nomes = {n: m for m in perf.get("modelos", []) for n in [m["nome"], *m.get("aliases", [])]}
    if r and r["modelo"] in nomes:
        return nomes[r["modelo"]]
    for m in perf.get("modelos", []):
        if re.match(m.get("vin_regex", "^$"), vin):
            return m
    return None


def foto_do_veiculo(vin, modelo=None, cor=None):
    """Foto a mostrar: a própria do carro (dados/fotos/<VIN>) a imagem da BMW já guardada
    neste PC, ou a ilustrativa do modelo/família. "bmw" é o endereço que a vai buscar à internet."""
    for ext in ("jpg", "png", "webp"):
        f = os.path.join(DADOS, "fotos", f"{vin}.{ext}")
        if os.path.exists(f):
            return dict(tipo="propria", url=f"/api/foto/{vin}?v={int(os.path.getmtime(f))}")
    bmw = f"/api/foto-bmw/{vin}?cor={cor or ''}" if fotos_bmw.codigo(vin) else None
    if bmw and fotos_bmw.em_cache(vin, cor):
        return dict(tipo="bmw", url=bmw)
    if not modelo:  # versão desconhecida, mas as letras 6-7 do VIN dizem a família (AW = i4, CF = iX…)
        modelo = next((m["nome"] for m in P.base_modelos()["modelos"] if vin[5:7] in m["familia"]), None)
    f = fotos_bmw.foto_do_modelo(modelo)
    if not bmw or (f and f["tipo"] == "bmw"):
        return f
    return dict(f, bmw=bmw) if f else dict(tipo="bmw", url=bmw)


class Parado(RuntimeError):
    pass


def _prog(progresso, msg, pct=None):
    if progresso is print:
        print(msg)
    else:
        progresso(msg, pct)


def _ler_did_teimoso(lig, ecu, did):
    """Lê um DID; se a centralina responder "ocupada" (NRC 0x21) espera e repete."""
    for i in range(3):
        try:
            return lig.ler_did(ecu, did).hex()
        except ErroUDS as e:
            if e.nrc != 0x21 or i == 2:
                raise
            time.sleep(0.3)


def sme_acordado(lig, perf):
    """O módulo da bateria responde? (adormece se a ignição desligar)."""
    t0 = lig.timeout
    lig.timeout = 2.0
    try:
        lig.ler_did(_ecu(perf, "SME"), 0xF18C)
        return True
    except ErroUDS:
        return True  # respondeu, mesmo que com recusa
    except Exception:
        return False
    finally:
        lig.timeout = t0


def _parece_i3(lig, perf):
    """VIN desconhecido: a bateria recusa os códigos do iX3 (E545) e aceita os do i3 (DFA0)?"""
    def responde(did):
        try:
            return bool(lig.ler_did(_ecu(perf, "SME"), did))
        except Exception:
            return False
    return not responde(0xE545) and responde(0xDFA0)


def identificar(ip, progresso=print, parar=None):
    """Passo 1 do teste: lê o VIN, adivinha o modelo e vê se a bateria responde. Não grava nada."""
    perf = P.carregar_todos()["bmw_ev"]
    _prog(progresso, "a ligar ao carro…", 10)
    with ligar_auto(ip) as lig:
        vin, _ = ler_vin(lig, perf)
        if not vin:
            raise RuntimeError("não consegui ler o VIN (ignição ligada? cabo ENET bem ligado?)")
        _prog(progresso, f"VIN {vin}", 60)
        acordado = sme_acordado(lig, perf)
    c = db.ligar()
    modelo = modelo_do_veiculo(c, vin, perf)
    da_familia = [m for m in perf["modelos"] if any(vin[5:7] == k[2:] for k in m["codigos"]) or m is modelo]
    ordem = da_familia + [m for m in perf["modelos"] if m not in da_familia]
    r = c.execute("SELECT alcunha, matricula, cor FROM veiculos WHERE vin=?", (vin,)).fetchone()
    _prog(progresso, "identificado", 100)
    return dict(vin=vin, ip=ip, modelo=modelo["nome"] if modelo else None,
                modelos=[m["nome"] for m in ordem], provaveis=[m["nome"] for m in da_familia],
                foto=foto_do_veiculo(vin, modelo["nome"] if modelo else None, r["cor"] if r else None),
                aviso_modelo=modelo.get("aviso") if modelo else None,
                conhecido=bool(r), alcunha=r["alcunha"] if r else None, matricula=r["matricula"] if r else None,
                bateria_responde=acordado)


def ler_tudo(ip, perfil_id=None, km=None, notas=None, progresso=print, origem="carro", vin_esperado=None,
             parar=lambda: False):
    perfis = P.carregar_todos()
    registo = []
    _prog(progresso, "a ligar ao carro…", 2)
    lig = ligar_auto(ip, registo=registo.append)
    try:
        vin, ident = ler_vin(lig)
        if not vin:
            raise RuntimeError("não consegui ler o VIN (ignição ligada? cabo ENET bem ligado?)")
        if vin_esperado and vin != vin_esperado:
            raise RuntimeError(f"o carro ligado ({vin}) não é o confirmado ({vin_esperado})")
        _prog(progresso, f"VIN {vin}", 5)
        perf = perfis["bmw_ev"]
        modelo = modelo_do_veiculo(db.ligar(), vin, perf)
        perf = perfis.get(perfil_id or P.perfil_do_modelo(modelo)) or perf
        _prog(progresso, f"modelo {modelo['nome'] if modelo else 'a calcular pelo carro'}", 8)
        if not sme_acordado(lig, perf):
            raise RuntimeError("o módulo da bateria não responde: o carro desligou a ignição? "
                               "Carregue em START sem pisar o travão e repita.")
        if not modelo and not perfil_id and "bmw_i3" in perfis and _parece_i3(lig, perf):
            perf = perfis["bmw_i3"]

        brutos = {}
        pedidos = sorted({(it["ecu"], it["did"].upper()) for it in ativos(perf)})
        sessoes_feitas = set()
        calados = 0  # respostas em falta seguidas
        for n, (ecu_nome, did) in enumerate(pedidos, 1):
            if parar():
                raise Parado("teste parado; nada foi guardado")
            ecu = _ecu(perf, ecu_nome)
            chave = f"{ecu_nome}:{did}"
            try:
                lig.tester_present()
                try:
                    brutos[chave] = _ler_did_teimoso(lig, ecu, int(did, 16))
                except OSError as e:
                    if isinstance(e, TimeoutError):
                        raise
                    # a ligação caiu (gateway a adormecer?): volta a ligar uma vez
                    _prog(progresso, f"ligação perdida ({e}); a voltar a ligar…")
                    lig.fechar()
                    try:
                        lig = ligar_auto(ip, registo=registo.append)
                    except OSError:
                        raise Parado("perdi a ligação ao carro a meio do teste (cabo ou ignição). "
                                     "Nada foi guardado: volte a ligar e repita.")
                    sessoes_feitas.clear()
                    brutos[chave] = _ler_did_teimoso(lig, ecu, int(did, 16))
                calados = 0
            except Parado:
                raise
            except ErroUDS as e:
                calados = 0
                # alguns DIDs só respondem na sessão estendida: tenta uma vez por ECU
                if e.nrc in (0x31, 0x7F, 0x22, 0x33) and ecu not in sessoes_feitas:
                    sessoes_feitas.add(ecu)
                    try:
                        lig.sessao(ecu, 0x03)
                        brutos[chave] = lig.ler_did(ecu, int(did, 16)).hex()
                    except Exception as e2:
                        brutos[chave] = {"erro": str(e2)}
                else:
                    brutos[chave] = {"erro": str(e)}
            except TimeoutError as e:
                brutos[chave] = {"erro": str(e)}
                calados += 1
                if calados >= 3 and not sme_acordado(lig, perf):
                    raise Parado("o módulo da bateria deixou de responder a meio do teste (a ignição desligou?). "
                                 "Nada foi guardado: carregue em START sem pisar o travão e repita.")
            except Exception as e:
                brutos[chave] = {"erro": str(e)}
            _prog(progresso, f"{n}/{len(pedidos)} {chave}", 10 + int(45 * n / len(pedidos)))

        _prog(progresso, "a ler os registos de avarias…", 56)
        dtcs = {}
        for ecu_nome in perf.get("ler_dtcs", []):
            try:
                dtcs[ecu_nome] = lig.ler_dtcs(_ecu(perf, ecu_nome))
            except Exception as e:
                dtcs[ecu_nome] = {"erro": str(e)}
        # avarias reais de todas as centralinas conhecidas (só leitura; nada é apagado)
        lista = [e for e in perf.get("ecus_avarias", []) if e.upper() not in {str(v).upper() for v in perf["ecus"].values()}
                 or e.upper() not in {str(perf["ecus"][n]).upper() for n in perf.get("ler_dtcs", [])}]
        sem_resposta = []
        for i, e in enumerate(lista):
            if parar():
                raise Parado("teste parado; nada foi guardado")
            _prog(progresso, f"avarias da centralina {e}", 58 + int(38 * i / max(1, len(lista))))
            try:
                lig.tester_present()
                # 2 s: centralina que não existe neste carro não faz esperar
                d = lig.ler_dtcs(int(e, 16), timeout=2)
                if d:
                    dtcs[f"0x{e.upper()}"] = d
            except (TimeoutError, ErroUDS):
                sem_resposta.append(e.upper())
            except OSError:
                sem_resposta.append(e.upper())
                lig.fechar()
                try:
                    lig = ligar_auto(ip, registo=registo.append)
                except OSError:  # a bateria já está lida: guarda-se o que há
                    sem_resposta += [x.upper() for x in lista[i + 1:]]
                    break

        vals, erros = P.descodificar(perf, brutos)
        if km is None and isinstance(vals.get("km"), (int, float)):
            km = int(vals["km"])
        _prog(progresso, "a calcular e a guardar…", 96)
        der = P.derivar(vals, modelo)
        valores = dict(valores=vals, erros=erros, derivados=der, modelo=der.get("ficha") or modelo, ident=ident,
                       ecus_sem_resposta=sem_resposta)
        c = db.ligar()
        db.gravar_veiculo(c, vin, modelo["nome"] if modelo else None, perf["id"])
        lid = db.gravar_leitura(c, vin, km, perf["id"], perf.get("versao"), brutos, valores, dtcs,
                                origem, notas)
        c.execute("UPDATE leituras SET notas=COALESCE(notas,'') WHERE id=?", (lid,))
        c.commit()
        _prog(progresso, "terminado — resultados guardados", 100)
        return dict(id=lid, vin=vin, trafego=registo[-400:])
    finally:
        lig.fechar()


def redescodificar(lid):
    """Volta a descodificar uma leitura antiga com a versão atual do perfil."""
    c = db.ligar()
    l = db.leitura(c, lid)
    perfis = P.carregar_todos()
    perf = perfis.get(l["perfil"]) or perfis["bmw_ev"]
    modelo = modelo_do_veiculo(c, l["vin"], perf)
    vals, erros = P.descodificar(perf, l["brutos"])
    der = P.derivar(vals, modelo)
    novos = dict(l["valores"], valores=vals, erros=erros, derivados=der, modelo=der.get("ficha") or modelo)
    db.atualizar_valores(c, lid, novos, perf.get("versao"))
    return novos


def varrer(ip, ecu, inicio, fim, progresso=print, parar=lambda: False):
    """Descoberta: tenta 0x22 em cada DID do intervalo e devolve os que respondem.
    Só leitura (0x22), seguro. Útil para encontrar/confirmar DIDs no próprio carro."""
    achados = {}
    with ligar_auto(ip, timeout=1.5) as lig:
        try:
            lig.sessao(ecu, 0x03)
        except Exception:
            pass
        for did in range(inicio, fim + 1):
            if parar():
                break
            lig.tester_present()
            try:
                achados[f"{did:04X}"] = lig.ler_did(ecu, did).hex()
            except (ErroUDS, TimeoutError, ValueError):
                pass
            if did % 32 == 0:
                progresso(f"{did:04X} ({len(achados)} encontrados)")
    return achados


__all__ = ["ler_tudo", "redescodificar", "varrer", "descobrir"]
