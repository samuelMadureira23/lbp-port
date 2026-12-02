"""A sala do ANFITRIAO do LBP na rede do Radmin (T-160, lbp-online 02/12): o mesmo beacon que o 'Procurar salas' do F2
procura (sysNet.c lan_parse_beacon; launcher/lan_rooms.py), mandado pelo processo dos servidores e nao pelo jogo (o LBP
joga por NP Matching2 no psnr/Refresh do anfitriao e nao tem transporte LAN proprio como o All-Stars).

- Escuta a UDP 4660 (3658 + 1002) SO no IP 26.x deste PC (nunca 0.0.0.0) e responde a cada knock 'PS3RKNCK' com o
  beacon por unicast a quem bateu (resposta a um envio dele: o firewall de quem procura deixa entrar).
- A cada 2 s tambem manda o beacon por broadcast ao 26.255.255.255 (quem procura sem knock).
- Nome da sala = apelido do anfitriao com a grafia dele: e o que o amigo grava em [online] join (o JoinFriend do jogo
  compara com strncmp). Nenhuma regra de firewall.

Uso: start(ip, nick) / stop() (servidor do launcher) ou
     python launcher/sala_beacon.py --ip 26.x.x.x --nick Ps3Player [--enquanto-pid N] [--segundos S]
"""
import argparse
import os
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lan_rooms  # noqa: E402

PORTA = lan_rooms.BEACON_PORT       # 4660
KNOCK = lan_rooms.KNOCK
MAXIMO = 4                          # LBP1: 4 no mesmo Pod
BROADCAST_S = 2.0


def broadcast_de(ip):
    p = ip.split(".")
    return "26.255.255.255" if p[0] == "26" else ".".join(p[:3] + ["255"])


class Sala:
    """O anuncio da sala; log(msg) recebe uma linha por evento (quem bateu, erros)."""

    def __init__(self, ip, nick, jogadores=1, maximo=MAXIMO, porta=PORTA, log=print, ignora_proprio=True):
        if ip.startswith("0.") or ip == "0.0.0.0":
            raise ValueError("a sala nunca escuta em 0.0.0.0: passe o IP 26.x do Radmin")
        self.ip, self.nick, self.porta, self.log = ip, nick, porta, log
        self.ignora_proprio = ignora_proprio      # o teste bate deste mesmo PC
        self.beacon = lan_rooms.make_beacon(nick, jogadores, maximo)
        self.vistos = {}
        self._stop = threading.Event()
        self._t = None
        self._s = None

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind((self.ip, self.porta))                  # erro aqui sobe para quem chamou (porta ocupada etc.)
        s.settimeout(0.5)
        self._s = s
        self._t = threading.Thread(target=self._roda, name="sala-beacon", daemon=True)
        self._t.start()
        self.log(f"sala '{self.nick}' anunciada em {self.ip}:{self.porta} (knock + broadcast {broadcast_de(self.ip)})")
        return self

    def _roda(self):
        prox = 0.0
        dst = (broadcast_de(self.ip), self.porta)
        while not self._stop.is_set():
            agora = time.monotonic()
            if agora >= prox:
                prox = agora + BROADCAST_S
                try:
                    self._s.sendto(self.beacon, dst)
                except OSError as e:
                    self.log(f"broadcast falhou: {e}")
            try:
                b, a = self._s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                continue
            if b[:8] != KNOCK or (self.ignora_proprio and a[0] == self.ip):
                continue
            try:
                self._s.sendto(self.beacon, a)
            except OSError as e:
                self.log(f"resposta a {a[0]} falhou: {e}")
                continue
            if a[0] not in self.vistos:
                self.log(f"{a[0]} procurou salas: respondi com '{self.nick}'")
            self.vistos[a[0]] = time.time()

    def stop(self):
        self._stop.set()
        if self._s:
            try:
                self._s.close()
            except OSError:
                pass
        if self._t:
            self._t.join(2)


_atual = None


def start(ip, nick, log=print):
    """Liga a sala deste PC (troca a anterior)."""
    global _atual
    stop()
    _atual = Sala(ip, nick, log=log).start()
    return _atual


def stop():
    global _atual
    if _atual:
        _atual.stop()
        _atual = None


def _vivo(pid):
    if not pid:
        return True
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259                            # STILL_ACTIVE
    except (AttributeError, OSError):
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="anuncia a sala do anfitriao do LBP na rede do Radmin")
    ap.add_argument("--ip", required=True)
    ap.add_argument("--nick", required=True)
    ap.add_argument("--enquanto-pid", type=int, default=0, help="para quando este processo (o online_host) acabar")
    ap.add_argument("--segundos", type=float, default=0)
    a = ap.parse_args(argv)
    def log(m):
        print(time.strftime("%H:%M:%S"), m, flush=True)
    try:
        sala = Sala(a.ip, a.nick, log=log).start()
    except (OSError, ValueError) as e:
        log(f"nao deu para anunciar a sala: {e}")
        return 1
    t0 = time.monotonic()
    try:
        while _vivo(a.enquanto_pid) and not (a.segundos and time.monotonic() - t0 >= a.segundos):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    sala.stop()
    log("sala fechada")
    return 0


if __name__ == "__main__":
    sys.exit(main())
