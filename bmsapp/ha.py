"""Envia o resumo de uma leitura para o Home Assistant (API REST, /api/states).
Configuração em dados/ha.json: {"url": "https://IP:8123", "token": "<token de longa duração>"}
(ou variáveis de ambiente HA_URL / HA_TOKEN). O token nunca é mostrado nem gravado noutro sítio."""
import json
import os
import ssl
import urllib.request

from . import db
from .caminhos import DADOS


def config():
    c = {}
    f = os.path.join(DADOS, "ha.json")
    if os.path.exists(f):
        c = json.load(open(f, encoding="utf-8"))
    c.setdefault("url", os.environ.get("HA_URL", ""))
    c.setdefault("token", os.environ.get("HA_TOKEN", ""))
    return c if c["url"] and c["token"] else None


def _post(cfg, entidade, estado, atributos):
    req = urllib.request.Request(
        cfg["url"].rstrip("/") + f"/api/states/{entidade}",
        data=json.dumps({"state": estado, "attributes": atributos}).encode(),
        headers={"Authorization": "Bearer " + cfg["token"], "Content-Type": "application/json"},
        method="POST")
    ctx = ssl._create_unverified_context()  # HA local com certificado próprio
    return urllib.request.urlopen(req, context=ctx, timeout=10).status


def _sensores(l):
    v = l["valores"]["valores"]
    d = l["valores"].get("derivados", {})
    est = lambda k: d.get(k) or {}
    return [  # (sufixo, nome, valor, unidade, device_class, ícone)
        ("soh", "Saúde da bateria (SoH)", v.get("soh"), "%", None, "mdi:battery-heart-variant"),
        ("soh_celula_min", "SoH da célula mais fraca", v.get("soh_min"), "%", None, "mdi:battery-alert"),
        ("celula_mais_fraca", "Célula mais fraca (nº)", est("cel_soh").get("i_min"), None, None, "mdi:numeric"),
        ("capacidade", "Capacidade atual", v.get("capacidade_ah"), "Ah", None, "mdi:battery"),
        ("energia_bruta", "Energia bruta atual", d.get("kwh_bruto_atual"), "kWh", "energy_storage", None),
        ("energia_util", "Energia útil atual", d.get("kwh_liquido_atual"), "kWh", "energy_storage", None),
        ("energia_perdida", "Energia perdida (desgaste)", d.get("kwh_bruto_perdido"), "kWh", "energy_storage", "mdi:battery-minus"),
        ("soc_real", "Carga real (BMS)", v.get("soc"), "%", "battery", None),
        ("tensao_pack", "Tensão do pack", v.get("hv_tensao"), "V", "voltage", None),
        ("delta_celulas", "Desequilíbrio entre células", round(est("cel_tensoes").get("delta", 0) * 1000) if est("cel_tensoes") else None, "mV", "voltage", "mdi:scale-unbalanced"),
        ("temp_media", "Temperatura média da bateria", v.get("temp_media"), "°C", "temperature", None),
        ("bateria_12v", "Tensão da bateria 12 V", v.get("b12_tensao"), "V", "voltage", "mdi:car-battery"),
        ("km_ultima_leitura", "Km na última leitura", l.get("km"), "km", "distance", "mdi:counter"),
    ]


def enviar(lid=None, vin=None):
    """Envia a leitura `lid` (ou a última do VIN / a última de todas). Devolve lista de entidades."""
    cfg = config()
    if not cfg:
        raise RuntimeError("Home Assistant não configurado (dados/ha.json com url e token).")
    c = db.ligar()
    if lid is None:
        q = "SELECT id FROM leituras" + (" WHERE vin=?" if vin else "") + " ORDER BY data DESC LIMIT 1"
        lid = c.execute(q, (vin,) if vin else ()).fetchone()["id"]
    l = db.leitura(c, lid)
    ve = c.execute("SELECT alcunha, matricula, modelo FROM veiculos WHERE vin=?", (l["vin"],)).fetchone()
    base = "sensor.bms_" + (ve["matricula"] or l["vin"][-6:]).lower().replace("-", "_")
    nome_carro = f'{ve["alcunha"] or ve["modelo"]} {ve["matricula"] or ""}'.strip()
    import time
    comum = dict(vin=l["vin"], leitura_id=lid,
                 data_leitura=time.strftime("%Y-%m-%d %H:%M", time.localtime(l["data"])),
                 fonte="BMS BMW (ENET)")
    feitas = []
    for suf, nome, val, uni, dc, ico in _sensores(l):
        if val is None:
            continue
        at = dict(comum, friendly_name=f"{nome_carro} {nome}")
        if uni:
            at["unit_of_measurement"] = uni
            at["state_class"] = "measurement"
        if dc:
            at["device_class"] = dc
        if ico:
            at["icon"] = ico
        if suf == "soh":
            at["avaliacao"] = (l["valores"].get("derivados", {}).get("avaliacao") or {}).get("nivel")
        _post(cfg, f"{base}_{suf}", round(val, 2) if isinstance(val, float) else val, at)
        feitas.append(f"{base}_{suf}")
    return feitas


def exportar_testes(vin, destino=None):
    """Histórico de testes do carro para a página do tablet (/config/www/bms/…json).
    Sem VIN nem matrícula: o /local do HA é servido sem autenticação."""
    c = db.ligar()
    out = []
    for r in c.execute("SELECT id FROM leituras WHERE vin=? ORDER BY data", (vin,)).fetchall():
        l = db.leitura(c, r["id"])
        v = l["valores"]["valores"]
        d = l["valores"].get("derivados", {})
        m = l["valores"].get("modelo") or {}
        if not v.get("cel_tensoes"):
            continue
        out.append(dict(
            id=l["id"], data=l["data"], km=l.get("km"), modelo=m.get("nome"),
            kwh_bruto_origem=m.get("kwh_bruto"), kwh_util_origem=m.get("kwh_liquido"),
            soh=v.get("soh"), soh_min=v.get("soh_min"), soh_max=v.get("soh_max"),
            cap=v.get("capacidade_ah"), cap_origem=v.get("capacidade_nominal_ah"), cap_min=v.get("capacidade_min_ah"),
            kwh_bruto=d.get("kwh_bruto_atual"), kwh_util=d.get("kwh_liquido_atual"),
            kwh_perdido=d.get("kwh_bruto_perdido"), soc=v.get("soc"), v_pack=v.get("hv_tensao"),
            t_min=v.get("temp_min"), t_max=v.get("temp_max"), t_media=v.get("temp_media"), v12=v.get("b12_tensao"),
            cel_v=v.get("cel_tensoes"), cel_soh=v.get("cel_soh") or [], cel_soc=v.get("cel_soc") or [],
            temps=v.get("cel_temperaturas"), mod_soh=v.get("mod_soh"),
            fracas=d.get("cel_soh_fracas"),
            nivel=((d.get("avaliacao") or {}).get("nivel") or "").replace("ç", "c").replace("ã", "a"),
            analise=[a for a in (d.get("analise") or []) if a.get("nivel") != "info"],
            avarias={k: len(x) for k, x in (l.get("dtcs") or {}).items() if isinstance(x, list) and x},
        ))
    destino = destino or os.path.join(DADOS, "ha_testes.json")
    json.dump(dict(gerado=__import__("time").time(), testes=out), open(destino, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    return destino, len(out)
