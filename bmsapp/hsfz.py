"""Transporte HSFZ (BMW ENET, TCP 6801 / UDP 6811) + UDS só de leitura.

Formato da trama HSFZ:
  [comprimento 4 bytes BE][controlo 2 bytes BE][dados]
  controlo 0x0001 = mensagem de diagnóstico: dados = origem(1) + destino(1) + UDS
  controlo 0x0002 = eco/ack da mensagem enviada
  controlo 0x0011 = identificação do veículo (resposta ASCII com DIAGADR/MAC/VIN)
  controlo 0x0012 = alive check
"""
import re
import socket
import struct
import time

PORTA_DIAG = 6801
PORTA_IDENT = 6811
TESTER = 0xF4

CTRL_DIAG = 0x0001
CTRL_ACK = 0x0002
CTRL_IDENT = 0x0011
CTRL_ALIVE = 0x0012

# Serviços UDS permitidos. Esta ferramenta NUNCA escreve, apaga erros,
# corre rotinas nem faz reset: qualquer outro serviço é recusado aqui.
SERVICOS_PERMITIDOS = {0x22, 0x19, 0x3E, 0x10}
SESSOES_PERMITIDAS = {0x01, 0x03}  # default e extended (só para leituras)

NRC = {
    0x10: "rejeição geral", 0x11: "serviço não suportado", 0x12: "subfunção não suportada",
    0x13: "comprimento errado", 0x14: "resposta demasiado longa", 0x22: "condições não cumpridas",
    0x31: "fora do intervalo (DID inexistente)", 0x33: "acesso de segurança negado",
    0x7E: "subfunção não suportada nesta sessão", 0x7F: "serviço não suportado nesta sessão",
}


class ErroUDS(Exception):
    def __init__(self, servico, nrc):
        self.servico, self.nrc = servico, nrc
        super().__init__(f"NRC 0x{nrc:02X} ({NRC.get(nrc, '?')}) ao serviço 0x{servico:02X}")


def _e_desta(pedido, resp):
    """Resposta a 0x22: tem de trazer o mesmo DID do pedido (senão é uma resposta atrasada)."""
    return pedido[0] != 0x22 or resp[1:3] == pedido[1:3]


def _ips_locais():
    """IPv4 das placas de rede deste PC (o cabo ENET costuma ter 169.254.x.x)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ips, key=lambda x: not x.startswith("169.254."))  # APIPA primeiro


def descobrir(timeout=2.0):
    """Procura carros por UDP 6811, enviando por CADA placa de rede (com o Wi-Fi ligado
    o pedido podia sair pela placa errada). Devolve [{ip, vin, diagadr, mac, bruto, placa}]."""
    pedido = struct.pack(">IH", 0, CTRL_IDENT)
    socks = []
    for local in _ips_locais() + ["0.0.0.0"]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((local, 0))
            s.setblocking(False)
            for destino in ("255.255.255.255", "169.254.255.255"):
                try:
                    s.sendto(pedido, (destino, PORTA_IDENT))
                except OSError:
                    pass
            socks.append((local, s))
        except OSError:
            continue
    encontrados = {}
    fim = time.time() + timeout
    while time.time() < fim:
        for local, s in socks:
            try:
                dados, (ip, _) = s.recvfrom(1024)
            except (BlockingIOError, OSError):
                continue
            if ip not in encontrados:
                encontrados[ip] = dict(ip=ip, placa=local, **interpretar_ident(dados[6:] if len(dados) > 6 else dados))
        time.sleep(0.05)
    for _, s in socks:
        s.close()
    return list(encontrados.values())


def interpretar_ident(dados):
    txt = dados.decode("ascii", "replace")
    vin = re.search(r"BMWVIN([A-Z0-9]{17})", txt)
    mac = re.search(r"BMWMAC([0-9A-F]{12})", txt)
    adr = re.search(r"DIAGADR(\d+)", txt)
    return dict(vin=vin.group(1) if vin else None, mac=mac.group(1) if mac else None,
                diagadr=adr.group(1) if adr else None, bruto=txt)


class LigacaoHSFZ:
    def __init__(self, ip, porta=PORTA_DIAG, tester=TESTER, timeout=3.0, registo=None):
        self.ip, self.porta, self.tester, self.timeout = ip, porta, tester, timeout
        self.sock = None
        self.registo = registo  # função(str) para o log de tramas
        self._ultimo_tp = 0.0

    # ---------------- ligação ----------------
    def abrir(self):
        self.sock = socket.create_connection((self.ip, self.porta), timeout=self.timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return self

    def fechar(self):
        if self.sock:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def __enter__(self):
        return self.abrir()

    def __exit__(self, *a):
        self.fechar()

    def _log(self, msg):
        if self.registo:
            self.registo(msg)

    def _enviar(self, ctrl, dados):
        self.sock.sendall(struct.pack(">IH", len(dados), ctrl) + dados)

    def _ler_exato(self, n, limite):
        buf = b""
        while len(buf) < n:
            resto = limite - time.time()
            if resto <= 0:
                raise TimeoutError("sem resposta do carro")
            self.sock.settimeout(resto)
            pedaco = self.sock.recv(n - len(buf))
            if not pedaco:
                raise ConnectionError("o carro fechou a ligação")
            buf += pedaco
        return buf

    def _ler_trama(self, limite):
        comp, ctrl = struct.unpack(">IH", self._ler_exato(6, limite))
        return ctrl, self._ler_exato(comp, limite) if comp else b""

    def ident(self):
        """Identificação pela própria ligação TCP (alternativa ao UDP)."""
        self._enviar(CTRL_IDENT, b"")
        limite = time.time() + self.timeout
        while True:
            ctrl, dados = self._ler_trama(limite)
            if ctrl == CTRL_IDENT:
                return interpretar_ident(dados)

    # ---------------- UDS ----------------
    def uds(self, ecu, pedido: bytes, timeout=None):
        sid = pedido[0]
        if sid not in SERVICOS_PERMITIDOS:
            raise PermissionError(f"serviço 0x{sid:02X} bloqueado (ferramenta só de leitura)")
        if sid == 0x10 and pedido[1] & 0x7F not in SESSOES_PERMITIDAS:
            raise PermissionError("sessão de diagnóstico não permitida")
        self._enviar(CTRL_DIAG, bytes([self.tester, ecu]) + pedido)
        self._log(f">> {ecu:02X} {pedido.hex(' ').upper()}")
        limite = time.time() + (timeout or self.timeout)
        while True:
            ctrl, dados = self._ler_trama(limite)
            if ctrl == CTRL_ACK or ctrl == CTRL_ALIVE:
                continue
            if ctrl != CTRL_DIAG or len(dados) < 3:
                continue
            origem, destino, resp = dados[0], dados[1], dados[2:]
            if origem != ecu:
                continue
            self._log(f"<< {ecu:02X} {resp.hex(' ').upper()}")
            if resp[0] == 0x7F and len(resp) >= 3 and resp[1] == sid:
                if resp[2] == 0x78:  # resposta pendente: esperar mais
                    limite = time.time() + 5.0
                    continue
                raise ErroUDS(sid, resp[2])
            if resp[0] == sid + 0x40 and _e_desta(pedido, resp):
                return resp
            # outra resposta (ex.: atrasada, de um pedido que já expirou): ignora

    def ler_did(self, ecu, did):
        """0x22 ReadDataByIdentifier. Devolve só os bytes do valor."""
        r = self.uds(ecu, bytes([0x22, did >> 8, did & 0xFF]))
        if len(r) < 3 or (r[1] << 8 | r[2]) != did:
            raise ValueError(f"resposta inesperada ao DID {did:04X}: {r.hex()}")
        return r[3:]

    def sessao(self, ecu, tipo=0x03):
        return self.uds(ecu, bytes([0x10, tipo]))

    def tester_present(self, ecu=0xDF):
        """Mantém a ligação viva (0xDF = endereço funcional/broadcast)."""
        if time.time() - self._ultimo_tp < 2.0:
            return
        self._ultimo_tp = time.time()
        try:
            self._enviar(CTRL_DIAG, bytes([self.tester, ecu, 0x3E, 0x80]))
        except OSError:
            pass

    def procurar_ecus(self, enderecos=range(0x01, 0xF0), progresso=None):
        """Mapa das centralinas: pergunta o VIN (F190) e o nº de peça (F187) a cada endereço."""
        achadas = {}
        t0 = self.timeout
        self.timeout = 0.6
        try:
            for a in enderecos:
                self.tester_present()
                for did in (0xF190, 0xF18C, 0xF187):
                    try:
                        achadas[f"{a:02X}"] = {f"{did:04X}": self.ler_did(a, did).hex()}
                        break
                    except ErroUDS:
                        achadas[f"{a:02X}"] = {"responde": True}
                        continue
                    except (TimeoutError, ValueError):
                        break
                if progresso and a % 16 == 0:
                    progresso(f"endereço {a:02X}: {len(achadas)} centralinas")
        finally:
            self.timeout = t0
        return achadas

    def ler_dtcs(self, ecu, timeout=6):
        """0x19 02 FF: erros com o seu estado. Devolve [(codigo_hex, estado)]."""
        r = self.uds(ecu, bytes([0x19, 0x02, 0xFF]), timeout=timeout)
        lista = []
        for i in range(3, len(r) - 3, 4):
            estado = r[i + 3]
            # só erros reais: falhou agora (bit0), pendente (bit2), confirmado (bit3)
            # ou falhou desde a última limpeza (bit5). Os outros são só "teste por concluir".
            if estado & 0x2D:
                lista.append((r[i:i + 3].hex().upper(), estado))
        return lista


# ---------------------------------------------------------------------------
# DoIP (ISO 13400, TCP 13400): alternativa usada por alguns gateways BMW recentes.
# Mesmos métodos que LigacaoHSFZ; os endereços de ECU de 1 byte passam a 0x00xx.
# ---------------------------------------------------------------------------
PORTA_DOIP = 13400
DOIP_TESTER = 0x0EF3


class LigacaoDoIP(LigacaoHSFZ):
    def __init__(self, ip, porta=PORTA_DOIP, tester=DOIP_TESTER, timeout=3.0, registo=None, versao=0x02):
        super().__init__(ip, porta, tester, timeout, registo)
        self.versao = versao

    def _enviar_doip(self, tipo, dados):
        self.sock.sendall(struct.pack(">BBHI", self.versao, self.versao ^ 0xFF, tipo, len(dados)) + dados)

    def _ler_doip(self, limite):
        _, _, tipo, comp = struct.unpack(">BBHI", self._ler_exato(8, limite))
        return tipo, self._ler_exato(comp, limite) if comp else b""

    def abrir(self):
        super().abrir()
        self._enviar_doip(0x0005, struct.pack(">HB4x", self.tester, 0x00))
        limite = time.time() + self.timeout
        while True:
            tipo, dados = self._ler_doip(limite)
            if tipo == 0x0006:
                if len(dados) >= 5 and dados[4] not in (0x10, 0x11):
                    raise ConnectionError(f"ativação de encaminhamento DoIP recusada (0x{dados[4]:02X})")
                return self

    def ident(self):
        raise NotImplementedError

    def uds(self, ecu, pedido: bytes, timeout=None):
        sid = pedido[0]
        if sid not in SERVICOS_PERMITIDOS:
            raise PermissionError(f"serviço 0x{sid:02X} bloqueado (ferramenta só de leitura)")
        if sid == 0x10 and pedido[1] & 0x7F not in SESSOES_PERMITIDAS:
            raise PermissionError("sessão de diagnóstico não permitida")
        self._enviar_doip(0x8001, struct.pack(">HH", self.tester, ecu) + pedido)
        self._log(f">> {ecu:04X} {pedido.hex(' ').upper()}")
        limite = time.time() + (timeout or self.timeout)
        while True:
            tipo, dados = self._ler_doip(limite)
            if tipo == 0x8003:
                # centralina inexistente/inacessível: a ligação continua boa, é como não responder
                raise TimeoutError(f"DoIP NACK 0x{dados[4]:02X}" if len(dados) > 4 else "DoIP NACK")
            if tipo == 0x0007:  # o carro pergunta se ainda cá estamos
                self._enviar_doip(0x0008, struct.pack(">H", self.tester))
                continue
            if tipo != 0x8001 or len(dados) < 5:
                continue
            origem = struct.unpack(">H", dados[:2])[0]
            resp = dados[4:]
            if origem != ecu:
                continue
            self._log(f"<< {ecu:04X} {resp.hex(' ').upper()}")
            if resp[0] == 0x7F and len(resp) >= 3 and resp[1] == sid:
                if resp[2] == 0x78:
                    limite = time.time() + 5.0
                    continue
                raise ErroUDS(sid, resp[2])
            if resp[0] == sid + 0x40 and _e_desta(pedido, resp):
                return resp

    def tester_present(self, ecu=0xE400):
        if time.time() - self._ultimo_tp < 2.0:
            return
        self._ultimo_tp = time.time()
        try:
            self._enviar_doip(0x8001, struct.pack(">HH", self.tester, ecu) + b"\x3E\x80")
        except OSError:
            pass


def ligar_auto(ip, registo=None, timeout=3.0):
    """Tenta HSFZ (6801) e depois DoIP (13400). Devolve a ligação aberta."""
    erros = []
    for cls in (LigacaoHSFZ, LigacaoDoIP):
        lig = cls(ip, registo=registo, timeout=timeout)
        try:
            return lig.abrir()
        except Exception as e:
            lig.fechar()
            erros.append(f"{cls.__name__}: {e}")
    raise ConnectionError("; ".join(erros))
