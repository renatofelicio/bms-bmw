"""Base de dados SQLite: um histórico de leituras por VIN.

Guarda SEMPRE os bytes brutos de cada DID lido, para que uma leitura antiga
possa ser descodificada de novo quando o perfil (fatores/offsets) for corrigido.
"""
import json
import os
import sqlite3
import time

from .caminhos import DADOS
CAMINHO = os.path.join(DADOS, "bms.sqlite")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS veiculos (
  vin TEXT PRIMARY KEY, modelo TEXT, perfil TEXT, alcunha TEXT, matricula TEXT,
  criado REAL, notas TEXT
);
CREATE TABLE IF NOT EXISTS leituras (
  id INTEGER PRIMARY KEY AUTOINCREMENT, vin TEXT NOT NULL REFERENCES veiculos(vin),
  data REAL NOT NULL, km INTEGER, perfil TEXT, versao_perfil TEXT,
  brutos TEXT NOT NULL,      -- {"SME:DD6C": "hex" | {"erro": "..."}}
  valores TEXT NOT NULL,     -- resultado descodificado (json)
  dtcs TEXT, notas TEXT, origem TEXT  -- origem: carro | simulador
);
CREATE INDEX IF NOT EXISTS ix_leituras_vin ON leituras(vin, data);
"""


def ligar():
    os.makedirs(os.path.dirname(CAMINHO), exist_ok=True)
    c = sqlite3.connect(CAMINHO)
    c.row_factory = sqlite3.Row
    c.executescript(ESQUEMA)
    if "cor" not in [r[1] for r in c.execute("PRAGMA table_info(veiculos)")]:
        try:
            c.execute("ALTER TABLE veiculos ADD COLUMN cor TEXT")  # código BMW da cor, para a imagem
        except sqlite3.OperationalError:
            pass  # outro pedido acabou de a criar
    return c


def gravar_veiculo(c, vin, modelo=None, perfil=None):
    c.execute("""INSERT INTO veiculos(vin, modelo, perfil, criado) VALUES(?,?,?,?)
                 ON CONFLICT(vin) DO UPDATE SET modelo=COALESCE(excluded.modelo, modelo),
                 perfil=COALESCE(excluded.perfil, perfil)""", (vin, modelo, perfil, time.time()))
    c.commit()


def editar_veiculo(c, vin, **campos):
    ok = {k: v for k, v in campos.items() if k in ("alcunha", "matricula", "notas", "modelo", "cor")}
    if ok:
        c.execute(f"UPDATE veiculos SET {', '.join(k + '=?' for k in ok)} WHERE vin=?", (*ok.values(), vin))
        c.commit()


def gravar_leitura(c, vin, km, perfil, versao, brutos, valores, dtcs, origem, notas=None):
    cur = c.execute("""INSERT INTO leituras(vin, data, km, perfil, versao_perfil, brutos, valores, dtcs, origem, notas)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (vin, time.time(), km, perfil, versao, json.dumps(brutos), json.dumps(valores),
                     json.dumps(dtcs), origem, notas))
    c.commit()
    return cur.lastrowid


def veiculos(c):
    return [dict(r) for r in c.execute("""
      SELECT v.*, COUNT(l.id) n, MAX(l.data) ultima FROM veiculos v
      LEFT JOIN leituras l ON l.vin=v.vin GROUP BY v.vin ORDER BY ultima DESC""")]


def leituras(c, vin):
    out = []
    for r in c.execute("SELECT * FROM leituras WHERE vin=? ORDER BY data", (vin,)):
        d = dict(r)
        for k in ("brutos", "valores", "dtcs"):
            d[k] = json.loads(d[k]) if d[k] else None
        out.append(d)
    return out


def leitura(c, lid):
    r = c.execute("SELECT * FROM leituras WHERE id=?", (lid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    for k in ("brutos", "valores", "dtcs"):
        d[k] = json.loads(d[k]) if d[k] else None
    return d


def atualizar_valores(c, lid, valores, versao):
    c.execute("UPDATE leituras SET valores=?, versao_perfil=? WHERE id=?", (json.dumps(valores), versao, lid))
    c.commit()


def apagar_leitura(c, lid):
    c.execute("DELETE FROM leituras WHERE id=?", (lid,))
    c.commit()
