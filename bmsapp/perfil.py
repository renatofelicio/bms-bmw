"""Perfis (JSON) com os DIDs a ler e o motor de descodificação + indicadores derivados.

Item de perfil:
  {"id": "soh", "nome": "SoH", "ecu": "SME", "did": "DDxx", "tipo": "u16",
   "pos": 0, "fator": 0.01, "offset": 0, "unid": "%", "grupo": "saude",
   "n": 96 (só tipos array_*), "passo": 2 (bytes por elemento, opcional), "confianca": "confirmado|provavel|a testar"}
Tipos: u8 u16 u24 u32 s8 s16 s32 ascii hex bits  e  array_u8 array_u16 array_s8 array_s16
"""
import glob
import json
import os
import statistics

from .caminhos import MODELOS, PERFIS as PASTA

TAM = {"u8": 1, "s8": 1, "u16": 2, "s16": 2, "u24": 3, "u32": 4, "s32": 4}


def base_modelos():
    """Base de dados de BMW elétricos: {"modelos": [...], "fotos": {id: créditos}}."""
    global _BASE
    if _BASE is None:
        with open(os.path.join(MODELOS, "modelos.json"), encoding="utf-8") as fh:
            _BASE = json.load(fh)
    return _BASE


_BASE = None


def foto_do_modelo(nome):
    """{id, credito, pagina} da fotografia ilustrativa do modelo, ou None."""
    b = base_modelos()
    for m in b["modelos"]:
        if nome and (m["nome"] == nome or nome in m.get("aliases", [])) and m.get("foto"):
            f = b["fotos"][m["foto"]]
            return dict(tipo="modelo", url=f"/api/foto-modelo/{m['foto']}", pagina=f["pagina"],
                        credito=f"{f['autor']} · {f['licenca']} · Wikimedia Commons")
    return None


def carregar_todos():
    out = {}
    for f in sorted(glob.glob(os.path.join(PASTA, "*.json"))):
        with open(f, encoding="utf-8") as fh:
            p = json.load(fh)
        p["_ficheiro"] = os.path.basename(f)
        p["modelos"] = base_modelos()["modelos"]
        out[p["id"]] = p
    return out


def _int(b, tipo):
    return int.from_bytes(b, "big", signed=tipo.startswith("s"))


def descodificar_item(item, bruto: bytes, ja=None):
    tipo = item["tipo"]
    pos = item.get("pos", 0)
    f, o = item.get("fator", 1), item.get("offset", 0)
    d = bruto[pos:]
    vs = item.get("valido_se")  # o carro diz noutro byte se este valor presta
    if vs and bruto[vs["pos"]] != vs["valor"]:
        return None
    if tipo == "ascii":
        return d[: item.get("n", len(d))].decode("ascii", "replace").strip("\x00 ")
    if tipo == "hex":
        return d[: item.get("n", len(d))].hex().upper()
    if tipo == "bits":
        v = _int(d[: item.get("n", 1)], "u")
        return {nome: bool(v >> int(b) & 1) for b, nome in item.get("mapa", {}).items()}
    if tipo.startswith("array_"):
        base = tipo[6:]
        passo = item.get("passo", TAM[base])
        n = item.get("n") or len(d) // passo
        if item.get("n_de") and isinstance((ja or {}).get(item["n_de"]), list):
            n = len(ja[item["n_de"]])  # ex.: SoH por célula tem tantas entradas quantas as tensões
        vals = []
        for i in range(n):
            pedaco = d[i * passo: i * passo + TAM[base]]
            if len(pedaco) < TAM[base]:
                break
            raw = _int(pedaco, base)
            if raw in item.get("invalidos", []):
                vals.append(None)
            else:
                vals.append(round(raw * f + o, 6))
        if item.get("parar_em_invalido"):  # o fim da lista é enchimento (ex.: FFFF depois da última célula);
            while vals and vals[-1] is None:  # um inválido no meio (sensor avariado) fica, para não perder os seguintes
                vals.pop()
        return vals
    if len(d) < TAM[tipo]:
        raise ValueError("resposta mais curta que o esperado")
    raw = _int(d[: TAM[tipo]], tipo)
    if raw in item.get("invalidos", []):
        return None
    if "mapa" in item:
        return item["mapa"].get(str(raw), raw)
    return round(raw * f + o, 6)


def descodificar(perfil, brutos):
    """brutos: {"SME:DD6C": "hex"}  ->  {item_id: valor} (+ erros)."""
    vals, erros = {}, {}
    for it in ativos(perfil):
        chave = f'{it["ecu"]}:{it["did"].upper()}'
        b = brutos.get(chave)
        if b is None or isinstance(b, dict):
            erros[it["id"]] = (b or {}).get("erro", "não lido") if isinstance(b, dict) else "não lido"
            continue
        try:
            vals[it["id"]] = descodificar_item(it, bytes.fromhex(b), vals)
        except Exception as e:  # dados mais curtos que o esperado, etc.
            erros[it["id"]] = f"descodificação: {e}"
    for it in ativos(perfil):  # valor em falta: usa a 2.ª fonte indicada no perfil
        r = it.get("recurso")
        if r and vals.get(it["id"]) is None and vals.get(r) is not None:
            vals[it["id"]] = vals[r]
            erros.pop(it["id"], None)
    return vals, erros


def _estat(lista):
    v = [x for x in (lista or []) if isinstance(x, (int, float))]
    if not v:
        return None
    return dict(n=len(v), min=min(v), max=max(v), media=round(statistics.fmean(v), 4),
                delta=round(max(v) - min(v), 4), desvio=round(statistics.pstdev(v), 4),
                i_min=lista.index(min(v)) + 1, i_max=lista.index(max(v)) + 1)


def ficha(vals, modelo):
    """Ficha do modelo; o que faltar é calculado a partir do próprio carro
    (Ah de origem que o carro guarda × nº de células × 3,67 V). Serve para o i4/iX sem ficha."""
    esp = dict(modelo or {})
    n_cel = len([x for x in (vals.get("cel_tensoes") or []) if x is not None])
    ah = vals.get("capacidade_nominal_ah")
    estimados = []
    if not esp.get("celulas_serie") and n_cel:
        esp["celulas_serie"] = n_cel
    if not esp.get("ah_nominal") and isinstance(ah, (int, float)):
        esp["ah_nominal"] = ah
        estimados.append("ah_nominal")
    if not esp.get("v_nominal") and n_cel:
        esp["v_nominal"] = round(n_cel * 3.67, 1)
        estimados.append("v_nominal")
    if not esp.get("kwh_bruto") and esp.get("ah_nominal") and esp.get("v_nominal"):
        esp["kwh_bruto"] = round(esp["ah_nominal"] * esp["v_nominal"] / 1000, 1)
        estimados.append("kwh_bruto")
    if not esp.get("kwh_liquido") and esp.get("kwh_bruto"):
        esp["kwh_liquido"] = round(esp["kwh_bruto"] * 0.925, 1)  # reserva típica BMW Gen5 (~7,5 %)
        estimados.append("kwh_liquido")
    if not esp.get("nome"):
        esp["nome"] = "BMW elétrico (ficha calculada pelo carro)"
    if estimados:
        esp["estimados"] = estimados
        esp["fonte"] = (esp.get("fonte", "") + " Valores calculados a partir dos dados do carro: "
                        + ", ".join(estimados) + ".").strip()
    return esp


def derivar(vals, modelo):
    """Indicadores calculados a partir dos valores lidos e da ficha do modelo."""
    d = {}
    esp = ficha(vals, modelo)
    d["ficha"] = esp
    cel = vals.get("cel_tensoes")
    if cel:
        e = _estat(cel)
        d["cel_tensoes"] = e
        if e:
            # células fora do normal: > 3 desvios ou > 20 mV da média
            lim = max(3 * e["desvio"], 0.020)
            d["cel_suspeitas"] = [dict(celula=i + 1, v=v, dif_mv=round((v - e["media"]) * 1000, 1))
                                  for i, v in enumerate(cel)
                                  if isinstance(v, (int, float)) and abs(v - e["media"]) > lim]
    elif isinstance(vals.get("cel_v_min"), (int, float)) and isinstance(vals.get("cel_v_max"), (int, float)):
        d["cel_tensoes"] = dict(min=vals["cel_v_min"], max=vals["cel_v_max"], media=vals.get("cel_v_media"),
                                delta=round(vals["cel_v_max"] - vals["cel_v_min"], 4))
    temps = vals.get("cel_temperaturas")
    if not temps and isinstance(vals.get("temp_min"), (int, float)) and isinstance(vals.get("temp_max"), (int, float)):
        d["cel_temperaturas"] = dict(min=vals["temp_min"], max=vals["temp_max"], media=vals.get("temp_media"),
                                     delta=round(vals["temp_max"] - vals["temp_min"], 2))
    if temps:
        d["cel_temperaturas"] = _estat(temps)

    for chave in ("cel_soh", "cel_soc", "mod_soh"):
        if vals.get(chave):
            d[chave] = _estat(vals[chave])
    if d.get("cel_soh"):
        e = d["cel_soh"]
        d["cel_soh_fracas"] = [dict(celula=i + 1, soh=v, dif=round(v - e["media"], 2))
                               for i, v in enumerate(vals["cel_soh"])
                               if isinstance(v, (int, float)) and v < e["media"] - max(2 * e["desvio"], 1.0)]
    soh = vals.get("soh")
    bruta, liquida = esp.get("kwh_bruto"), esp.get("kwh_liquido")
    if isinstance(soh, (int, float)):
        if bruta:
            d["kwh_bruto_atual"] = round(bruta * soh / 100, 2)
            d["kwh_bruto_perdido"] = max(0.0, round(bruta - d["kwh_bruto_atual"], 2))
        if liquida:
            d["kwh_liquido_atual"] = round(liquida * soh / 100, 2)
            d["kwh_liquido_perdido"] = max(0.0, round(liquida - d["kwh_liquido_atual"], 2))
        if esp.get("ah_nominal"):
            d["ah_estimado"] = round(esp["ah_nominal"] * soh / 100, 1)
    cap = vals.get("capacidade_ah")
    if isinstance(cap, (int, float)) and esp.get("ah_nominal"):
        d["soh_por_capacidade"] = round(100 * cap / esp["ah_nominal"], 2)
        if esp.get("v_nominal"):
            d["kwh_bruto_pela_capacidade"] = round(cap * esp["v_nominal"] / 1000, 2)
    if isinstance(vals.get("hv_tensao"), (int, float)) and isinstance(vals.get("hv_corrente"), (int, float)):
        d["hv_potencia_kw"] = round(vals["hv_tensao"] * vals["hv_corrente"] / 1000, 2)
    # 12 V
    if isinstance(vals.get("b12_tensao"), (int, float)):
        v = vals["b12_tensao"]
        d["b12_avaliacao"] = ("fraca" if v < 12.4 else "ok" if v <= 14.9 else "a carregar/alta")
    d["avaliacao"] = avaliar(vals, d)
    d["analise"] = analisar(vals, d, esp)
    return d


def _n(x, c=2):
    return f"{x:.{c}f}".replace(".", ",")


def analisar(vals, d, esp):
    """Explicações em linguagem simples: [{titulo, texto, nivel: ok|atencao|problema}]."""
    out = []
    cs = d.get("cel_soh")
    if cs and vals.get("cel_soh"):
        i, mn, med = cs["i_min"], cs["min"], cs["media"]
        dif = med - mn
        cap_med, cap_min = vals.get("capacidade_ah"), vals.get("capacidade_min_ah")
        custo = ""
        if isinstance(cap_med, (int, float)) and isinstance(cap_min, (int, float)) and cap_med:
            perda = (cap_med - cap_min) / cap_med * 100
            custo = (f" Como as células estão em série, a mais fraca limita o conjunto: a bateria comporta-se "
                     f"como se tivesse {_n(cap_min, 1)} Ah em vez de {_n(cap_med, 1)} Ah (−{_n(perda, 1)} %).")
            if esp.get("v_nominal"):
                custo += f" Em energia: ≈ {_n(cap_min * esp['v_nominal'] / 1000, 1)} kWh brutos aproveitáveis."
        tensao = ""
        ct = vals.get("cel_tensoes")
        if ct and i - 1 < len(ct) and isinstance(ct[i - 1], (int, float)) and d.get("cel_tensoes"):
            dv = (ct[i - 1] - d["cel_tensoes"]["media"]) * 1000
            tensao = f" A tensão dela está {_n(abs(dv), 1)} mV {'abaixo' if dv < 0 else 'acima'} da média."
        if dif < 3:
            nivel, juizo = "ok", "Diferença normal para a idade da bateria; não é relevante."
        elif dif < 6:
            nivel, juizo = "atencao", "Diferença a vigiar: comparar nas próximas leituras se aumenta."
        else:
            nivel, juizo = "problema", "Diferença grande: a célula está a degradar mais depressa que as outras."
        out.append(dict(titulo=f"Célula mais fraca: nº {i}", nivel=nivel,
                        texto=f"Saúde {_n(mn)} %, {_n(dif)} pontos abaixo da média ({_n(med)} %); "
                              f"a melhor é a nº {cs['i_max']} com {_n(cs['max'])} %." + tensao + custo + " " + juizo +
                              " Ver com a bateria baixa (10–20 %) e logo após carregar a 100 %, onde as células fracas se notam mais."))
    cap_med, cap_min = vals.get("capacidade_ah"), vals.get("capacidade_min_ah")
    if not vals.get("cel_soh") and isinstance(cap_med, (int, float)) and isinstance(cap_min, (int, float)) and cap_med:
        # i3: o carro diz a capacidade da célula mais fraca, mas não qual é
        perda = (cap_med - cap_min) / cap_med * 100
        mods = [x for x in vals.get("mod_soh") or [] if isinstance(x, (int, float))]
        onde = ""
        if mods and min(mods) < max(mods):
            pior = [str(i + 1) for i, x in enumerate(vals["mod_soh"]) if x == min(mods)]
            onde = f" Capacidade mais baixa no módulo {', '.join(pior)} ({_n(min(mods), 0)} %)."
        out.append(dict(titulo="Célula mais fraca", nivel="ok" if perda < 3 else "atencao" if perda < 6 else "problema",
                        texto=f"Tem {_n(cap_min, 1)} Ah, {_n(perda, 1)} % abaixo da média ({_n(cap_med, 1)} Ah). As células estão em "
                              f"série, por isso é ela que limita a bateria.{onde} Neste modelo o carro não diz o número da célula. "
                              + ("Diferença normal; não é relevante." if perda < 3 else
                                 "Diferença a vigiar: comparar nas próximas leituras se aumenta." if perda < 6 else
                                 "Diferença grande: convém verificar numa oficina.")))
    e = d.get("cel_tensoes")
    if e and e.get("delta") is not None:
        mv = e["delta"] * 1000
        nivel = "ok" if mv <= 20 else "atencao" if mv <= 50 else "problema"
        out.append(dict(titulo="Equilíbrio das células", nivel=nivel,
                        texto=f"Diferença entre a célula mais alta e a mais baixa: {_n(mv, 0)} mV "
                              f"({_n(e['min'], 3)}–{_n(e['max'], 3)} V). "
                              + ("Muito bem equilibradas." if mv <= 20 else
                                 "Algum desequilíbrio; o carro equilibra-as ao carregar." if mv <= 50 else
                                 "Desequilíbrio elevado; convém verificar numa oficina.")))
    t = d.get("cel_temperaturas")
    if t and t.get("delta") is not None:
        nivel = "ok" if t["delta"] <= 5 else "atencao"
        out.append(dict(titulo="Temperaturas", nivel=nivel,
                        texto=f"{_n(t['min'], 1)}–{_n(t['max'], 1)} °C (diferença {_n(t['delta'], 1)} °C). "
                              + ("Uniformes: a refrigeração está a funcionar bem." if t["delta"] <= 5 else
                                 "Diferença notória entre zonas da bateria.")))
    soh = vals.get("soh")
    if isinstance(soh, (int, float)):
        txt = f"Saúde global {_n(soh)} %."
        if d.get("kwh_bruto_atual") is not None and esp.get("kwh_bruto"):
            txt += (f" Energia bruta ≈ {_n(d['kwh_bruto_atual'], 1)} de {_n(esp['kwh_bruto'], 0)} kWh "
                    f"(perdeu ≈ {_n(d['kwh_bruto_perdido'], 1)} kWh)")
        if d.get("kwh_liquido_atual") is not None and esp.get("kwh_liquido"):
            txt += (f"; útil ≈ {_n(d['kwh_liquido_atual'], 1)} de {_n(esp['kwh_liquido'], 0)} kWh "
                    f"(perdeu ≈ {_n(d['kwh_liquido_perdido'], 1)} kWh).")
        txt += (" A garantia BMW do i3 cobre até 70 % durante 8 anos; o limite de km depende do ano (confirmar na BMW)."
                if esp.get("geracao") == "i3" else " A garantia BMW cobre até 70 % (8 anos / 160 000 km).")
        out.append(dict(titulo="Capacidade", nivel="ok" if soh >= 85 else "atencao" if soh >= 70 else "problema", texto=txt))
    out += notas_tecnicas(vals, d, esp)
    return out


def notas_tecnicas(vals, d, esp):
    """Explicações fixas preenchidas com os números desta leitura (nível 'info')."""
    n = []
    soh = vals.get("soh")
    bruta, liquida = esp.get("kwh_bruto"), esp.get("kwh_liquido")
    if isinstance(soh, (int, float)) and bruta and liquida:
        frac = liquida / bruta
        n.append(dict(nivel="info", titulo="Reserva da bateria e energia útil",
                      texto=f"De origem: {_n(bruta, 0)} kWh brutos, {_n(liquida, 0)} kWh úteis — a BMW reserva "
                            f"≈ {_n((1 - frac) * 100, 1)} % repartidos em baixo e em cima para proteger as células. "
                            f"Essa reserva é uma percentagem, não uma quantidade fixa: quando a capacidade baixa, a "
                            f"energia útil baixa na mesma proporção. Com {_n(soh)} % de saúde, os ≈ {_n(bruta * soh / 100, 1)} kWh "
                            f"brutos dão ≈ {_n(bruta * soh / 100 * frac, 1)} kWh úteis (não {_n(liquida, 0)}). A BMW não usa a "
                            f"reserva para esconder o desgaste: a capacidade em Ah que o carro guarda já é a real."))
    if vals.get("capacidade_min_ah") is not None:
        n.append(dict(nivel="info", titulo="Porque a célula mais fraca conta",
                      texto="As células estão ligadas em série (cada \"célula\" pode ser um grupo de 2 ou 3 em paralelo). A descarga "
                            "tem de parar quando a mais fraca chega ao fim e a carga quando a mais cheia chega ao "
                            "máximo, por isso a capacidade aproveitável é a da célula mais fraca, não a média."))
    if isinstance(vals.get("soc"), (int, float)):
        n.append(dict(nivel="info", titulo="Carga real e carga do painel",
                      texto=f"A carga real das células é {_n(vals['soc'])} %. O painel e a app BMW mostram a carga dentro "
                            "da janela útil (sem as reservas), por isso o valor é diferente "
                            + (f"(neste momento {_n(vals['soc_painel'], 1)} % no painel)." if isinstance(vals.get("soc_painel"), (int, float))
                               else "(tipicamente alguns pontos mais baixo no painel).")))
    n.append(dict(nivel="info", titulo="SoH do carro e SoH da BMW",
                  texto="O SoH deste relatório é o que o gestor da bateria calcula e guarda (capacidade atual ÷ capacidade "
                        "de origem). A BMW pela nuvem (CarData/BavarianData) pode mostrar \"learning\" durante meses. "
                        "Para reclamações de garantia a BMW só aceita o teste do ISTA na oficina."))
    n.append(dict(nivel="info", titulo="Como confirmar a energia útil com uma medição",
                  texto="Fazer uma leitura com a bateria baixa (≈ 10 %), carregar até 100 % anotando os kWh que entraram "
                        "(carregador ou Home Assistant) e fazer nova leitura logo a seguir. A diferença de carga real entre "
                        "as duas leituras e os kWh entrados (menos ≈ 7–10 % de perdas de carregamento AC) dão a energia "
                        "real da janela útil. Estas duas situações também mostram melhor as células fracas."))
    return n


def avaliar(vals, d):
    """Semáforo simples com os motivos. Informativo, não é um teste oficial BMW."""
    motivos, nivel = [], 0
    soh = vals.get("soh")
    if isinstance(soh, (int, float)):
        if soh < 70:
            nivel, _ = 2, motivos.append(f"SoH {soh}% abaixo de 70% (limite da garantia BMW)")
        elif soh < 85:
            nivel = max(nivel, 1)
            motivos.append(f"SoH {soh}% (desgaste visível)")
    e = d.get("cel_tensoes")
    if not isinstance(soh, (int, float)) and not e:
        return dict(nivel=None, motivos=["O carro não devolveu a saúde nem as tensões das células: sem avaliação."])
    # valores impossíveis = o código significa outra coisa neste modelo: nunca dar "bom estado"
    estranho = []
    if isinstance(soh, (int, float)) and not 30 <= soh <= 105:
        estranho.append(f"SoH de {_n(soh, 1)} % não é possível")
    if e and not (2.0 <= e["min"] and e["max"] <= 4.5):
        estranho.append(f"tensões das células fora do possível ({_n(e['min'], 2)}–{_n(e['max'], 2)} V)")
    v_pack = vals.get("hv_tensao")
    if e and isinstance(v_pack, (int, float)) and v_pack > 0:
        n = len([x for x in vals.get("cel_tensoes") or [] if isinstance(x, (int, float))])
        if not n:  # i3: só há mínimo, média e máximo
            n = (d.get("ficha") or {}).get("celulas_serie") or 0
        soma = (e["media"] if e.get("media") is not None else (e["min"] + e["max"]) / 2) * n
        if n and abs(soma - v_pack) > 0.05 * v_pack:
            estranho.append(f"a soma das células ({_n(soma, 0)} V) não bate com a tensão da bateria ({_n(v_pack, 0)} V)")
    if estranho:
        return dict(nivel=None, motivos=[x[0].upper() + x[1:] for x in estranho] + [
            "Os códigos deste modelo podem ser diferentes dos esperados: não use estes valores para avaliar a bateria."])
    if e:
        if e["delta"] > 0.100:
            nivel = 2
            motivos.append(f"diferença entre células {e['delta']*1000:.0f} mV (> 100 mV)")
        elif e["delta"] > 0.040:
            nivel = max(nivel, 1)
            motivos.append(f"diferença entre células {e['delta']*1000:.0f} mV (> 40 mV)")
    t = d.get("cel_temperaturas")
    if t and t["delta"] > 8:
        nivel = max(nivel, 1)
        motivos.append(f"diferença de temperaturas {t['delta']:.1f} °C (> 8 °C)")
    iso = vals.get("isolamento_kohm")
    if isinstance(iso, (int, float)) and iso < 500:
        nivel = 2
        motivos.append(f"isolamento {iso} kΩ baixo (< 500 kΩ)")
    if d.get("b12_avaliacao") == "fraca":
        nivel = max(nivel, 1)
        motivos.append("bateria 12 V com tensão baixa")
    soh12 = vals.get("b12_soh")
    if isinstance(soh12, (int, float)) and soh12 < 60:
        nivel = max(nivel, 1)
        motivos.append(f"saúde da 12 V {soh12}%")
    return dict(nivel=["bom", "atenção", "problema"][nivel], motivos=motivos)


def perfil_do_modelo(modelo):
    """O i3 antigo (I01) usa outros códigos; todos os outros elétricos partem dos do iX3."""
    return "bmw_i3" if (modelo or {}).get("geracao") == "i3" else "bmw_ev"


def ativos(perfil):
    """Itens com DID preenchido e não desligados ("ativo": false)."""
    return [it for it in perfil["itens"] if it.get("did") and it.get("ativo", True)]
