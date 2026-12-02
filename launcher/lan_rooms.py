"""Salas do online na rede local / Radmin, achadas pelo launcher com o jogo FECHADO (T-530 06/11: online sem F3).

Faz o mesmo que o 'Procurar salas' do jogo (sysNet.c, T-397/T-392):
- um socket UDP na porta do beacon (3658 + vport 1002 = 4660), em todas as interfaces;
- a cada 1 s, o "knock" de 8 bytes (PS3RKNCK) por broadcast (255.255.255.255 e o de cada rede: 26.255.255.255 no Radmin);
- o jogo de quem criou a sala aprende quem bateu e manda o beacon da sala para ele por unicast (resposta a um broadcast:
  o firewall do Windows deixa entrar por 3 s);
- cada beacon vira uma sala (nome, jogadores/maximo), valida por 6 s.

Pare a busca (stop) ANTES de abrir o jogo neste PC: o socket do launcher na 4660 tomaria os beacons do jogo.
Teste sem jogo: python launcher/test_lan_rooms.py. A mao: python launcher/lan_rooms.py [--bind IP] [--to IP,...] [--secs N]
"""
import socket
import threading
import time

BEACON_PORT = 3658 + 1002
KNOCK = b"PS3RKNCK"
TTL_S = 6.0


def parse_beacon(b):
    """O beacon de sala do transporte LAN (igual ao lan_parse_beacon do sysNet.c): cabecalho de 8 bytes (4 zeros + chave),
    tipo 0, ..., jogadores u16 em 21, maximo u16 em 23, depois um fluxo de bits (MSB primeiro): 1 bit de flag,
    6 bits de tamanho do nome (com o NUL) e 8 bits por letra. dict ou None."""
    if len(b) < 26 or any(b[:4]) or b[8] != 0:
        return None
    key = int.from_bytes(b[4:8], "big")
    players = int.from_bytes(b[21:23], "big")
    maxp = int.from_bytes(b[23:25], "big")
    if not 1 <= maxp <= 8 or players > maxp:     # o pacote de busca (0/0) e outro trafego tipo 0 nao sao salas
        return None
    bit, total = 25 * 8 + 1, len(b) * 8

    def bits(n):
        nonlocal bit
        v = 0
        for _ in range(n):
            v = (v << 1) | ((b[bit >> 3] >> (7 - (bit & 7))) & 1)
            bit += 1
        return v
    if bit + 6 > total:
        return None
    ln = bits(6)
    if not ln or bit + ln * 8 > total:
        return None
    name = []
    for _ in range(ln):
        c = bits(8)
        if not c:
            break
        name.append(chr(c) if 32 <= c < 127 else "?")
    name = "".join(name)
    return {"name": name, "players": players, "max": maxp, "key": key} if name else None


def make_beacon(name, players=1, maxp=4, key=0xD96821CB):
    """O contrario do parse_beacon (testes e o host falso do teste)."""
    head = bytes(4) + key.to_bytes(4, "big") + bytes([0]) + bytes(12) + players.to_bytes(2, "big") + maxp.to_bytes(2, "big")
    raw = name.encode("ascii") + b"\0"
    bitstr = "1" + format(len(raw), "06b") + "".join(format(c, "08b") for c in raw)
    bitstr += "0" * (-len(bitstr) % 8)
    return head + int(bitstr, 2).to_bytes(len(bitstr) // 8, "big")


def local_ipv4s():
    try:
        return sorted({i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
    except OSError:
        return []


def bcast_dsts(addrs):
    """255.255.255.255 e o broadcast de cada rede deste PC (26.x = Radmin, /8; o resto como /24, igual ao sysNet)."""
    out = ["255.255.255.255"]
    for a in addrs:
        p = a.split(".")
        if len(p) != 4 or p[0] in ("127", "0") or a.startswith("169.254."):
            continue
        d = "26.255.255.255" if p[0] == "26" else ".".join(p[:3] + ["255"])
        if d not in out:
            out.append(d)
    return out


class RoomFinder:
    """Busca em segundo plano. rooms() devolve as salas vistas nos ultimos TTL_S segundos; error diz por que nao busca."""

    def __init__(self, bind_ip="0.0.0.0", port=BEACON_PORT, targets=(), period=1.0, addrs=None, share=False):
        self.bind_ip, self.port, self.targets, self.period = bind_ip, port, list(targets), period
        self.addrs, self.share = addrs, share
        self.error = ""
        self._rooms = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._sock = None

    def start(self):
        if self._thread:
            return self
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if self.share:                             # so no teste com o jogo no mesmo PC (IP proprio, 127.0.0.x):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # sem ele, jogo aberto = bind falha, nunca rouba
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((self.bind_ip, self.port))
            s.settimeout(0.2)
        except OSError as e:
            if s:
                s.close()
            self.error = f"porta {self.port}: {e}"
            return self
        self._sock, self.error = s, ""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="lan-rooms", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        t, self._thread = self._thread, None
        if t:
            t.join(2)
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _knock(self):
        dsts = bcast_dsts(self.addrs if self.addrs is not None else local_ipv4s()) + self.targets
        for d in dsts:
            try:
                self._sock.sendto(KNOCK, (d, self.port))
            except OSError:
                pass                                   # interface sem rota / broadcast recusado: segue com as outras

    def _run(self):
        last = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last >= self.period:
                last = now
                self._knock()
            try:
                data, (ip, _port) = self._sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:                            # 10054 (porta fechada do outro lado) e afins: ignora
                if self._stop.is_set():
                    break
                continue
            r = parse_beacon(data)
            if r:
                r["ip"], r["seen"] = ip, time.monotonic()
                with self._lock:
                    self._rooms[(ip, r["key"], r["name"])] = r

    def rooms(self):
        """Salas vivas, por nome. A sala 0/N (quem criou ainda nao sentou) nao entra: entrar nela tomava o P1 (T-397)."""
        now = time.monotonic()
        with self._lock:
            for k in [k for k, r in self._rooms.items() if now - r["seen"] > TTL_S]:
                del self._rooms[k]
            out = [dict(r) for r in self._rooms.values() if r["players"] >= 1]
        return sorted(out, key=lambda r: (r["name"].lower(), r["ip"]))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Lista as salas do online na rede (T-530)")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--to", default="", help="IPs extra para bater por unicast (ex. o do anfitriao num teste local)")
    ap.add_argument("--secs", type=float, default=5)
    ap.add_argument("--share", action="store_true", help="divide a porta com um jogo aberto (teste no mesmo PC)")
    a = ap.parse_args(argv)
    f = RoomFinder(a.bind, targets=[x for x in a.to.split(",") if x], share=a.share).start()
    if f.error:
        print("sem busca:", f.error)
        return 2
    time.sleep(a.secs)
    rs = f.rooms()
    f.stop()
    for r in rs:
        print(f"{r['name']}\t{r['ip']}\t{r['players']}/{r['max']}")
    print(f"{len(rs)} sala(s)")
    return 0 if rs else 1


if __name__ == "__main__":
    raise SystemExit(main())
