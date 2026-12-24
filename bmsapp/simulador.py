"""Carro falso HSFZ (TCP 6801 + UDP 6811) para testar a app sem o carro.

python -m bmsapp.simulador     (escuta em 127.0.0.1)
Os DIDs "escondidos" (DE10, DE20, ...) simulam valores que só a Varredura encontra.
"""
import random
import socket
import socketserver
import struct
import threading
import time

import os

I3 = os.environ.get("BMS_SIMULA") == "i3"  # i3 de 120 Ah, com os valores publicados pelo projeto OVMS
VIN = "WBY8P210000S99999" if I3 else "WBY41DU000S999999"
ATRASO = 0.05  # segundos por resposta, para o progresso se ver
random.seed(3)
CELULAS = [round(3.95 + random.gauss(0, 0.004), 3) for _ in range(94)]
CELULAS[57] = 3.912  # uma célula mais fraca
SOH = [round(94.8 + random.gauss(0, 0.3), 2) for _ in range(94)]
SOH[57] = 92.1
T20 = [21 + random.randint(-10, 20) / 10 for _ in range(20)]
FIM = b"\xff\xff" * 14  # o iX3 enche o resto da lista com FFFF
TEMPS = [21 + random.randint(-1, 2) for _ in range(10)]


def u16(v):
    return struct.pack(">H", int(round(v)) & 0xFFFF)


def s16(v):
    return struct.pack(">h", int(round(v)))


def dados_i3(ecu, did):
    if did == 0xF190:
        return VIN.encode() if ecu in (0x10, 0x40) else None
    dfa0 = [12041, 12214, 12124, 39219, 39250, 39230, 2101, 2201, 2181, 65535, 65535, 10655, 7347, 7461, 7402, 39220, 39250, 39235, 10655]
    s = dict(DFA0=b"".join(u16(x) for x in dfa0), DD68=u16(37661), DD69=struct.pack(">i", -35), DDBC=u16(780) + u16(950) + u16(60),
             DDBF=u16(3922) + u16(3925), DDC0=s16(2100) + s16(2200) + s16(2180), DDC4=u16(7402) + b"\x01",
             DD6A=u16(9000) + u16(8500) + u16(65535) + b"\x01\x01\x00", DF71=u16(96) + bytes([12, 8, 4]), DDB7=bytes([99]),
             D681=bytes([99, 98, 99, 97, 99, 98, 99, 99, 255, 255, 255, 255]), DDB6=u16(1065),
             D6CF=bytes([21, 22] * 4 + [22, 21] * 4 + [127] * 8), DD6C=s16(1950), DDC8=u16(114) * 5,
             E50D=u16(310) + u16(90) + struct.pack(">III", 5200, 1500, 165000), F18C=b"SMEI3SIMULADO", D6CE=bytes(300))
    s["6335"] = struct.pack(">I", 99)
    return {0x07: s, 0x1A: dict(DDF6=u16(1412) + s16(85)), 0x60: dict(D10D=struct.pack(">II", 48211, 48210))}.get(ecu, {}).get(f"{did:04X}")


def dados_did(ecu, did):
    if I3:
        return dados_i3(ecu, did)
    if did == 0xF190:
        return VIN.encode()
    if ecu == 0x07:
        cv = CELULAS
        return {
            0xF18C: b"SME7Q123456789", 0xF187: b"5A3B4C5-01", 0xF189: bytes.fromhex("0A1B0C"),
            0xDDBC: u16(763),                                  # 76,3 %
            0xDD68: u16(37120),                                # 371,20 V
            0xDD69: b"\x00\x00" + s16(1250),                   # -12,50 A
            0xDDC0: s16(min(T20) * 100) + s16(max(T20) * 100) + s16(sum(T20) * 5),
            # códigos lidos no iX3 G08 de 2022
            0xE54A: u16(sum(cv) * 100), 0xE54D: u16(sum(cv) * 100 - 5),
            0xE5CE: u16(7630) + u16(7580) + u16(7660),
            0xE545: b"".join(u16(x * 100) for x in (232, min(SOH), sum(SOH) / len(SOH), max(SOH), 2.32 * min(SOH), 2.32 * sum(SOH) / len(SOH), 2.32 * max(SOH))),
            0xE554: b"".join(u16(v * 1000) for v in cv) + FIM,
            0xE553: u16(min(cv) * 1000) + u16(max(cv) * 1000),
            0xE5D0: u16(9480) + b"".join(u16(x * 100) for x in SOH) + FIM,
            0xE548: b"\x00\x5f" + bytes([95] * 10) + b"\xff" * 4,
            0xE59A: b"".join(u16(7630 + (v - 3.95) * 9000) for v in cv) + FIM,
            0xE5CA: b"".join(s16(t * 100) for t in T20) + b"\x7f\xff" * 4,
            0xE5C9: b"".join(s16(t * 100) for t in (20.5, 21, 22.5, 19, 20, 24)) + b"\x7f\xff" * 2,
            0xE57D: b"".join(u16(500 + i % 7) for i in range(94)),
            0x2540: struct.pack(">I", 41237)[1:],
            0xDDBF: u16(min(cv) * 1000) + u16(max(cv) * 1000) + u16(sum(cv) / len(cv) * 1000),
            0x6335: u16(94),
            0xDE10: b"".join(u16(v * 1000) for v in cv),       # tensões de células
            0xDE20: bytes(t & 0xFF for t in TEMPS),            # temperaturas de módulos
            0xDE30: u16(2165),                                 # 216,5 Ah
            0xDE31: u16(5402),                                 # isolamento kΩ
            0xDE40: struct.pack(">I", 186543),                 # 18654,3 kWh carregados
        }.get(did)
    if ecu == 0x40:
        return {0xF187: b"BDC-5A1", 0xE371: u16(14550) + b"\x00" * 4 + u16(66), 0xD001: struct.pack(">I", 41237)[1:],  # km
                0xD010: u16(12480), 0xD011: s16(-85), 0xD012: bytes([82]), 0xD013: bytes([88]),
                0xD014: bytes([19]), 0xD015: bytes([70])}.get(did)
    if ecu == 0x10:
        return {0xF187: b"ZGW-01"}.get(did)
    return None


def responder(ecu, pedido):
    sid = pedido[0]
    if ecu not in ((0x07, 0x10, 0x40, 0x1A, 0x60) if I3 else (0x07, 0x10, 0x40)):
        return None
    if sid == 0x10:
        return bytes([0x50, pedido[1], 0, 0x32, 0x01, 0xF4])
    time.sleep(ATRASO)
    if sid == 0x3E:
        return None if len(pedido) > 1 and pedido[1] & 0x80 else b"\x7E\x00"
    if sid == 0x22:
        did = pedido[1] << 8 | pedido[2]
        d = dados_did(ecu, did)
        return b"\x7F\x22\x31" if d is None else bytes([0x62, pedido[1], pedido[2]]) + d
    if sid == 0x19 and ecu == 0x07:
        return bytes([0x59, 0x02, 0xFF]) + bytes.fromhex("21F0EE") + b"\x08"
    return bytes([0x7F, sid, 0x11])


IDENT = f"DIAGADR10BMWMAC001A37C0FFEEBMWVIN{VIN}".encode()


class Diag(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request
        buf = b""
        while True:
            try:
                d = s.recv(4096)
            except OSError:
                return
            if not d:
                return
            buf += d
            while len(buf) >= 6:
                comp, ctrl = struct.unpack(">IH", buf[:6])
                if len(buf) < 6 + comp:
                    break
                carga, buf = buf[6:6 + comp], buf[6 + comp:]
                if ctrl == 0x0011:
                    s.sendall(struct.pack(">IH", len(IDENT), 0x0011) + IDENT)
                elif ctrl == 0x0001:
                    src, ecu, pedido = carga[0], carga[1], carga[2:]
                    s.sendall(struct.pack(">IH", len(carga), 0x0002) + carga)  # eco
                    r = responder(ecu, pedido)
                    if r is not None:
                        pl = bytes([ecu, src]) + r
                        s.sendall(struct.pack(">IH", len(pl), 0x0001) + pl)


def udp(host):
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        u.bind((host, 6811))
    except OSError:
        return
    while True:
        d, a = u.recvfrom(1024)
        if d[4:6] == b"\x00\x11":
            u.sendto(struct.pack(">IH", len(IDENT), 0x0011) + IDENT, a)


def iniciar(host="127.0.0.1"):
    srv = socketserver.ThreadingTCPServer((host, 6801), Diag)  # porta exclusiva: sem allow_reuse_address
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=udp, args=(host,), daemon=True).start()
    return srv


if __name__ == "__main__":
    iniciar()
    print(f"Carro simulado {VIN} em 127.0.0.1:6801 (Ctrl+C para sair)")
    threading.Event().wait()
